#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可演示 demo 冒烟校验（T-1411 / T-1443 / T-1475，纯标准库、离线、超时、JSON 结果）。

配套约定：`docs/可演示Demo约定.md`（T-1410）。给一个 demo 目录或 `demo.json`，
按 manifest 在 demo 目录下执行 `smoke`（默认）或 `cmd` 命令，给出可机读结论：

    python scripts/demo_smoke.py <demo_dir|demo.json> [--json] [--timeout-s N] [--out FILE]
    python scripts/demo_smoke.py --all --root <dir> [--json] [--out FILE] [--timeout-s N]
        [--max-depth N] [--jobs N] [--junit-xml FILE]
        [--filter SUBSTR] [--retries N] [--timeout S]
        [--fail-fast] [--shard i/n]

判定规则：
  * 读 `<demo_dir>/demo.json`：`name / description / cmd / smoke / timeout_s` 缺字段 /
    坏 JSON → 报 `manifest_error`，进程非零退出；
  * 子进程 `cwd=demo 目录`；命令支持字符串（走 shell）或字符串列表（直接 argv）；
  * 超时取 `--timeout-s`（显式覆盖）→ manifest 的 `timeout_s` → 默认 60s；
    超时终止整个子进程树，结果 `ok:false, reason:"timeout"`；
  * `ok:true` 条件：退出码 0，且若存在 `expected.txt`（或 manifest 可选 `expected` 标记），
    输出（stdout+stderr）包含全部固定标记行；
  * 结果 JSON：
    `{demo, command, ok, exit_code, duration_ms, reason, stdout_tail, stderr_tail}`
    （尾部截断 + 脱敏）；
  * 不发任何网络请求；`--json` 时 stdout 只有纯 JSON；`ok:false` 时进程 exit 1；
  * `--all` 支持 `--jobs N`（默认 1）并行并可把批量结果写成标准 JUnit XML
    （`--junit-xml FILE`）；并行结果仍按扫描顺序排序，退出码规则不变。
  * `--all` v0.5（T-1521）：
    - `--filter SUBSTR`：只跑 demo 名 / 目录 / demo id 含 SUBSTR（不区分大小写）
      的 demo；无命中时 total=0、ok=true、exit 0，JSON 标 `filter` /
      `filtered_out` / `filter_no_match`；
    - `--retries N`（N>=0）：失败后重试至多 N 次（共 N+1 次尝试），逐条结果与
      汇总 `attempts` 记录实际尝试次数；重试后仍失败才写 JUnit `<failure>`；
    - `--timeout S`：单 demo 超时上限（秒，S<=0 exit 2），超时判失败
      `reason:"timeout"`；
    - 使用上述任一选项时，汇总 JSON 额外附 `durations`（`total_s` 批处理总耗时
      秒 + `demos` 逐 demo 耗时秒）与 `attempts`（逐 demo 尝试次数）；不带这些
      选项时汇总结构与 v0.4 完全一致（老卡零迁移）。
  * `--all` v0.6（T-1581）：
    - `--fail-fast`：首个失败（含重试后仍失败）后停止执行剩余 demo，汇总 JSON
      附 `stopped_early`（真提前停为 true，全跑完为 false）；
    - `--shard i/n`：1-based 分片，按扫描稳定顺序（相对路径排序）取
      `idx % n == i-1` 的 demo；`i/n` 非法或越界 → stderr 报错 exit 2；
      与 `--jobs` / `--junit-xml` / `--filter` / `--retries` / `--timeout` 兼容。

边界：只做本地子进程冒烟，不修改 demo 文件本身，不引第三方依赖。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DEFAULT_TIMEOUT_S = 60.0
TAIL_CHARS = 2000
REQUIRED_FIELDS = ("name", "description", "cmd", "smoke", "timeout_s")
RESULT_FIELDS = (
    "demo", "command", "ok", "exit_code", "duration_ms", "reason",
    "stdout_tail", "stderr_tail",
)
DEFAULT_MAX_DEPTH = 4
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}


class ManifestError(ValueError):
    """manifest 不存在 / 坏 JSON / 字段不合法。"""


_SECRET_PATTERNS = (
    # OpenAI 风格 sk-... 密钥
    (re.compile(r"sk-[A-Za-z0-9_-]{6,}"), "sk-[已脱敏]"),
    # Authorization: Bearer xxx / authorization=xxx
    (re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?)([^\s\"']+)"), r"\1[已脱敏]"),
    # api_key=... / token: ... / secret=... / password=...
    (re.compile(
        r"(?i)((?:api[_-]?key|access[_-]?token|token|secret|password)\s*[:=]\s*[\"']?)"
        r"([^\s\"',;]+)"), r"\1[已脱敏]"),
)


def _redact(text: str) -> str:
    out = text or ""
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _tail(text: str, limit: int = TAIL_CHARS) -> str:
    """脱敏后只保留尾部 limit 个字符（超出时前置省略号）。"""
    out = _redact(text or "")
    if len(out) <= limit:
        return out
    return "…" + out[-limit:]


def _empty_result(demo: str, command=None, reason: str = "") -> dict:
    return {
        "demo": demo,
        "command": command,
        "ok": False,
        "exit_code": None,
        "duration_ms": 0,
        "reason": reason,
        "stdout_tail": "",
        "stderr_tail": "",
    }


def _validate_command(value, field: str):
    if isinstance(value, str):
        if not value.strip():
            raise ManifestError(f"{field} 不能为空字符串")
        return value
    if isinstance(value, list):
        if not value:
            raise ManifestError(f"{field} 不能是空列表")
        if not all(isinstance(x, str) and x.strip() for x in value):
            raise ManifestError(f"{field} 列表里的每一项都必须是非空字符串")
        return list(value)
    raise ManifestError(f"{field} 必须是字符串或字符串列表")


def _validate_manifest(data) -> dict:
    if not isinstance(data, dict):
        raise ManifestError("manifest 顶层必须是 JSON 对象")
    for key in REQUIRED_FIELDS:
        if key not in data:
            raise ManifestError(f"manifest 缺少字段：{key}")
    for key in ("name", "description"):
        val = data.get(key)
        if not isinstance(val, str) or not val.strip():
            raise ManifestError(f"{key} 必须是非空字符串")
    cmd = _validate_command(data.get("cmd"), "cmd")
    smoke = _validate_command(data.get("smoke"), "smoke")
    timeout_s = data.get("timeout_s")
    if (isinstance(timeout_s, bool)
            or not isinstance(timeout_s, (int, float))
            or not math.isfinite(float(timeout_s))
            or float(timeout_s) <= 0):
        raise ManifestError("timeout_s 必须是 > 0 的数字")
    expected = data.get("expected")
    if expected is not None:
        if isinstance(expected, str):
            if not expected.strip():
                raise ManifestError("expected 不能为空字符串")
            expected = [expected.strip()]
        elif isinstance(expected, list):
            if not all(isinstance(x, str) and x.strip() for x in expected):
                raise ManifestError("expected 列表每一项都必须是非空字符串")
            expected = [x.strip() for x in expected]
        else:
            raise ManifestError("expected 必须是字符串或字符串列表")
    manifest = dict(data)
    manifest["cmd"] = cmd
    manifest["smoke"] = smoke
    manifest["timeout_s"] = float(timeout_s)
    manifest["expected"] = expected or []
    return manifest


def resolve_target(target: str | os.PathLike) -> tuple[Path, Path]:
    """把 <demo_dir|demo.json> 解析成 (demo 目录, manifest 路径)。"""
    p = Path(target).expanduser()
    if p.is_dir():
        demo_dir, manifest = p, p / "demo.json"
    elif p.is_file():
        manifest, demo_dir = p, p.parent
    else:
        raise ManifestError(f"路径不存在：{p}")
    if not manifest.is_file():
        raise ManifestError(f"缺 manifest：{manifest}")
    return demo_dir.resolve(), manifest


def load_manifest(manifest_path: Path) -> dict:
    try:
        raw = manifest_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ManifestError(f"读取 manifest 失败：{exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ManifestError(f"manifest 不是合法 JSON：{exc}") from exc
    return _validate_manifest(data)


def _collect_markers(demo_dir: Path, manifest: dict) -> list[str]:
    markers: list[str] = []
    seen: set[str] = set()

    def _add(marker: str) -> None:
        m = marker.strip()
        if m and m not in seen:
            seen.add(m)
            markers.append(m)

    exp_file = demo_dir / "expected.txt"
    if exp_file.is_file():
        try:
            text = exp_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        for line in text.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                _add(line)
    for item in manifest.get("expected") or []:
        _add(item)
    return markers


def _kill_tree(proc: subprocess.Popen) -> None:
    """超时后终止整个子进程树（Windows: taskkill /T；POSIX: killpg）。"""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=10, check=False,
            )
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
    except Exception:  # noqa: BLE001 - 兜底保证走 proc.kill()
        pass
    try:
        if proc.poll() is None:
            proc.kill()
    except Exception:  # noqa: BLE001
        pass


def run_smoke(target: str | os.PathLike, timeout_s: float | None = None,
              use_cmd: bool = False) -> dict:
    """按 manifest 跑一次冒烟，返回结果字典（永不抛异常，失败进 reason）。"""
    label = Path(target).name or str(target)
    if label == "demo.json":
        label = Path(target).parent.name or label
    try:
        demo_dir, manifest_path = resolve_target(target)
        manifest = load_manifest(manifest_path)
    except ManifestError as exc:
        return _empty_result(label, reason=f"manifest_error: {exc}")

    command = manifest["cmd"] if use_cmd else manifest["smoke"]
    effective_timeout = (float(timeout_s) if timeout_s is not None
                         else float(manifest["timeout_s"]))
    markers = _collect_markers(demo_dir, manifest)
    result = _empty_result(manifest["name"], command=command)

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    is_str = isinstance(command, str)
    popen_kwargs: dict = {
        "cwd": str(demo_dir),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "env": env,
        "shell": is_str,
    }
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True

    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            command if is_str else list(command), **popen_kwargs)
    except (OSError, ValueError) as exc:
        result["duration_ms"] = int(round((time.monotonic() - started) * 1000))
        result["reason"] = f"spawn_error: {exc}"
        return result

    timed_out = False
    out = ""
    err = ""
    try:
        out, err = proc.communicate(timeout=effective_timeout)
        exit_code = proc.returncode
    except subprocess.TimeoutExpired as timeout_exc:
        timed_out = True
        # 超时前已读到的输出保存在 exc.output / exc.stderr；FreeBSD 上
        # 杀掉进程组后再次 communicate() 可能返回空串，先留底避免丢失尾部。
        pre_out = timeout_exc.output or b""
        pre_err = timeout_exc.stderr or b""
        if isinstance(pre_out, bytes):
            pre_out = pre_out.decode("utf-8", errors="replace")
        if isinstance(pre_err, bytes):
            pre_err = pre_err.decode("utf-8", errors="replace")
        _kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
            try:
                out, err = proc.communicate(timeout=5)
            except Exception:  # noqa: BLE001
                out, err = "", ""
        exit_code = proc.returncode
        out = (pre_out + (out or "")) if pre_out in (out or "") else (out or "") + pre_out
        err = (pre_err + (err or "")) if pre_err in (err or "") else (err or "") + pre_err

    result["duration_ms"] = int(round((time.monotonic() - started) * 1000))
    result["exit_code"] = exit_code
    result["stdout_tail"] = _tail(out)
    result["stderr_tail"] = _tail(err)

    if timed_out:
        result["reason"] = "timeout"
        return result
    if exit_code != 0:
        result["reason"] = "exit_code"
        return result
    combined = (out or "") + "\n" + (err or "")
    missing = [m for m in markers if m not in combined]
    if missing:
        result["reason"] = "missing_marker"
        return result
    result["ok"] = True
    result["reason"] = "ok"
    return result


def _emit(result: dict, as_json: bool, out_file: str = "") -> int:
    """输出结果并返回进程退出码（ok -> 0，否则 1）。"""
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if out_file:
        out_path = Path(out_file).expanduser()
        if out_path.parent and str(out_path.parent) not in ("", "."):
            out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    if as_json:
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    else:
        cmd = result.get("command")
        if isinstance(cmd, list):
            cmd_text = " ".join(str(x) for x in cmd)
        else:
            cmd_text = str(cmd)
        print(f"[demo_smoke] demo={result['demo']}")
        print(f"  command : {cmd_text}")
        print(f"  ok      : {result['ok']}")
        print(f"  reason  : {result['reason']}")
        print(f"  exit    : {result['exit_code']}")
        print(f"  duration: {result['duration_ms']} ms")
        if result.get("stdout_tail"):
            print("  stdout_tail:")
            for line in result["stdout_tail"].splitlines():
                print(f"    {line}")
        if result.get("stderr_tail"):
            print("  stderr_tail:")
            for line in result["stderr_tail"].splitlines():
                print(f"    {line}")
    sys.stdout.flush()
    return 0 if result.get("ok") else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="可演示 demo 冒烟校验（离线、超时、JSON 结果）")
    p.add_argument("target", nargs="?", default=None, help="demo 目录或 demo.json")
    p.add_argument("--all", action="store_true",
                   help="批量冒烟：递归扫描 --root 下所有 demo.json")
    p.add_argument("--root", default="", help="批量模式扫描根目录")
    p.add_argument("--max-depth", type=int, default=DEFAULT_MAX_DEPTH,
                   help=f"批量模式最大递归深度（默认 {DEFAULT_MAX_DEPTH}）")
    p.add_argument("--jobs", type=int, default=1,
                   help="--all 并行执行线程数（默认 1，须 >= 1；单 demo 模式忽略）")
    p.add_argument("--junit-xml", default="",
                   help="--all 时把批量结果写标准 JUnit XML 到指定文件")
    p.add_argument("--json", action="store_true",
                   help="stdout 输出纯 JSON（结果可机读）")
    p.add_argument("--timeout-s", type=float, default=None,
                   help="覆盖超时秒数（默认取 manifest.timeout_s，再默认 60s）")
    p.add_argument("--out", default="", help="把 JSON 结果写到指定文件")
    p.add_argument("--cmd", action="store_true",
                   help="执行 manifest 的 cmd（完整演示）而不是 smoke（默认）")
    p.add_argument("--filter", default=None,
                   help="--all 只跑 demo 名/目录/id 含 SUBSTR 的（不区分大小写）")
    p.add_argument("--retries", type=int, default=None,
                   help="--all 失败后重试次数（默认 0，须 >= 0）")
    p.add_argument("--timeout", type=float, default=None,
                   help="--all 单 demo 超时秒数（覆盖 manifest.timeout_s，须 > 0）")
    p.add_argument("--fail-fast", action="store_true",
                   help="--all 首个失败后停止执行剩余 demo（汇总 stopped_early）")
    p.add_argument("--shard", default=None,
                   help="--all 1-based 稳定排序分片 i/n（如 1/3）")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    args = build_parser().parse_args(argv)
    if args.jobs < 1:
        print("bad_args: --jobs 必须 >= 1", file=sys.stderr)
        return 2
    if args.junit_xml and not args.all:
        print("bad_args: --junit-xml 仅用于 --all 批量模式", file=sys.stderr)
        return 2
    if not args.all:
        for opt, given in (("--filter", args.filter is not None),
                           ("--retries", args.retries is not None),
                           ("--timeout", args.timeout is not None),
                           ("--fail-fast", bool(args.fail_fast)),
                           ("--shard", args.shard is not None)):
            if given:
                print(f"bad_args: {opt} 仅用于 --all 批量模式", file=sys.stderr)
                return 2
    if args.all:
        return _main_all(args)
    if not args.target:
        build_parser().error("缺少 target（批量模式请加 --all --root <dir>）")
    if args.timeout_s is not None and (
            not math.isfinite(args.timeout_s) or args.timeout_s <= 0):
        label = Path(args.target).name or args.target
        if label == "demo.json":
            label = Path(args.target).parent.name or label
        result = _empty_result(label, reason="bad_args: --timeout-s 必须 > 0")
        return _emit(result, args.json, args.out)
    result = run_smoke(args.target, timeout_s=args.timeout_s, use_cmd=args.cmd)
    return _emit(result, args.json, args.out)


def _scan_demo_manifests(root: Path, max_depth: int) -> list[Path]:
    """递归查找精确文件名 demo.json；跳过 SKIP_DIRS，按相对路径排序。"""
    root_abs = root.resolve()
    found: list[Path] = []
    root_depth = len(root_abs.parts)

    def _walk(directory: Path, depth: int) -> None:
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for entry in entries:
            if entry.is_dir():
                if entry.name in SKIP_DIRS:
                    continue
                if depth < max_depth:
                    _walk(entry, depth + 1)
            elif entry.is_file() and entry.name == "demo.json":
                found.append(entry)

    _walk(root_abs, 0)
    found.sort(key=lambda p: p.relative_to(root_abs).as_posix())
    return found


def _run_one_manifest(manifest: Path, root_abs: Path, timeout_s,
                      use_cmd: bool) -> dict:
    """执行单个 demo.json 对应的冒烟，异常/坏 manifest 收敛为失败项。"""
    demo_dir = manifest.parent
    rel_dir = demo_dir.relative_to(root_abs).as_posix()
    label = demo_dir.name
    try:
        loaded = load_manifest(manifest)
    except ManifestError as exc:
        item = _empty_result(label or rel_dir, reason=f"manifest_error: {exc}")
    except Exception as exc:  # noqa: BLE001 - 单 demo 异常不得拖垮批量
        item = _empty_result(label or rel_dir, reason=f"exception: {exc}")
    else:
        try:
            item = run_smoke(demo_dir, timeout_s=timeout_s, use_cmd=use_cmd)
        except Exception as exc:  # noqa: BLE001 - 单 demo 异常不得拖垮批量
            item = _empty_result(label or rel_dir, reason=f"exception: {exc}")
        else:
            loaded_name = loaded.get("name")
            if isinstance(loaded_name, str) and loaded_name.strip():
                item["demo"] = loaded_name
    item["dir"] = rel_dir
    return item


def _manifest_matches(manifest: Path, root_abs: Path, needle: str) -> bool:
    """--filter 匹配：demo 名 / 相对目录 / 目录名（含 manifest 读不出时）含 needle。"""
    key = needle.lower()
    rel_dir = manifest.parent.relative_to(root_abs).as_posix()
    hay = [rel_dir, manifest.parent.name]
    try:
        loaded = load_manifest(manifest)
    except Exception:  # noqa: BLE001 - 坏 manifest 仍按目录名匹配，不中断批量
        loaded = {}
    name = loaded.get("name") if isinstance(loaded, dict) else None
    if isinstance(name, str) and name:
        hay.append(name)
    return any(key in str(x).lower() for x in hay)


def _attempt_demo(manifest: Path, root_abs: Path, timeout_s, use_cmd: bool,
                  retries: int) -> tuple[dict, dict]:
    """跑单个 demo（失败后按 retries 重试），返回 (结果项, 附加信息)。

    附加信息：``seconds``（全部尝试累计耗时秒）、``attempts``（实际尝试次数）。
    结果项本身保持 v0.4 字段不变（attempts 由调用方在 v0.5 选项下再补）。
    """
    rel_dir = manifest.parent.relative_to(root_abs).as_posix()
    max_attempts = 1 + max(0, int(retries))
    started = time.monotonic()
    attempts = 0
    item = None
    while attempts < max_attempts:
        attempts += 1
        try:
            item = _run_one_manifest(manifest, root_abs, timeout_s, use_cmd)
        except Exception as exc:  # noqa: BLE001 - 兜底，不中断其他 demo
            item = _empty_result(manifest.parent.name or rel_dir,
                                 reason=f"exception: {exc}")
            item["dir"] = rel_dir
        if item.get("ok"):
            break
    return item, {"seconds": time.monotonic() - started, "attempts": attempts}


def _run_all_manifests(manifests: list[Path], root_abs: Path, timeout_s,
                       use_cmd: bool, jobs: int, retries: int = 0
                       ) -> tuple[list[dict], dict, dict]:
    """按扫描顺序执行全部 manifest；jobs > 1 时用线程池并发执行。

    返回 (结果列表[按扫描顺序], {dir: 累计耗时秒}, {dir: 尝试次数})。
    """
    if jobs > 1 and len(manifests) > 1:
        def _task(pair: tuple[int, Path]) -> tuple[int, dict, dict]:
            idx, manifest = pair
            item, meta = _attempt_demo(manifest, root_abs, timeout_s, use_cmd, retries)
            return idx, item, meta

        with ThreadPoolExecutor(max_workers=jobs,
                                thread_name_prefix="demo-smoke") as pool:
            triples = list(pool.map(_task, list(enumerate(manifests))))
        triples.sort(key=lambda t: t[0])
        results = [item for _, item, _ in triples]
        secs = {item["dir"]: meta["seconds"] for _, item, meta in triples}
        attempts = {item["dir"]: meta["attempts"] for _, item, meta in triples}
        return results, secs, attempts

    results: list[dict] = []
    secs: dict = {}
    attempts_map: dict = {}
    for manifest in manifests:
        item, meta = _attempt_demo(manifest, root_abs, timeout_s, use_cmd, retries)
        results.append(item)
        secs[item["dir"]] = meta["seconds"]
        attempts_map[item["dir"]] = meta["attempts"]
    return results, secs, attempts_map


def _parse_shard(spec) -> tuple[int, int]:
    """解析 `--shard i/n`（1-based）；非法抛 ValueError。"""
    text = "" if spec is None else str(spec)
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", text)
    if not m:
        raise ValueError(f"--shard 格式必须是 i/n（1-based）：{spec!r}")
    i, n = int(m.group(1)), int(m.group(2))
    if n < 1:
        raise ValueError(f"--shard 的 n 必须 >= 1：{spec!r}")
    if i < 1 or i > n:
        raise ValueError(f"--shard 的 i 必须在 1..{n} 之间：{spec!r}")
    return i, n


def _select_shard(manifests: list[Path], root_abs: Path,
                  shard: tuple[int, int] | None) -> list[Path]:
    """稳定排序（相对路径）后按 1-based 分片取 `idx % n == i-1`。"""
    if shard is None:
        return manifests
    i, n = shard
    ordered = sorted(
        manifests, key=lambda p: p.relative_to(root_abs).as_posix())
    return [m for idx, m in enumerate(ordered) if idx % n == (i - 1)]


def _run_all_manifests_fail_fast(manifests: list[Path], root_abs: Path,
                                 timeout_s, use_cmd: bool, jobs: int,
                                 retries: int = 0
                                 ) -> tuple[list[dict], dict, dict, bool]:
    """--fail-fast：首个失败后停止执行剩余 demo。

    返回 (结果列表[按扫描顺序], {dir: 秒}, {dir: 尝试次数}, stopped_early)。
    jobs > 1 时按批次并发（每批最多 jobs 个），逐批按顺序检查失败后停止调度
    后续批次，已执行结果顺序保持稳定。
    """
    results: list[dict] = []
    secs: dict = {}
    attempts_map: dict = {}

    def _record(item: dict, meta: dict) -> None:
        results.append(item)
        secs[item["dir"]] = meta["seconds"]
        attempts_map[item["dir"]] = meta["attempts"]

    if jobs > 1 and len(manifests) > 1:
        batch_size = jobs
        for start in range(0, len(manifests), batch_size):
            batch = manifests[start:start + batch_size]

            def _task(manifest: Path) -> tuple[dict, dict]:
                return _attempt_demo(
                    manifest, root_abs, timeout_s, use_cmd, retries)

            with ThreadPoolExecutor(
                    max_workers=jobs,
                    thread_name_prefix="demo-smoke") as pool:
                pairs = list(pool.map(_task, batch))
            for item, meta in pairs:
                _record(item, meta)
                if not item.get("ok"):
                    stopped_early = len(results) < len(manifests)
                    return results, secs, attempts_map, stopped_early
        return results, secs, attempts_map, False

    for manifest in manifests:
        item, meta = _attempt_demo(manifest, root_abs, timeout_s, use_cmd, retries)
        _record(item, meta)
        if not item.get("ok"):
            stopped_early = len(results) < len(manifests)
            return results, secs, attempts_map, stopped_early
    return results, secs, attempts_map, False


def _xml_safe(value) -> str:
    """过滤 XML 1.0 不允许的控制字符 / 代理项，交给 ElementTree 负责转义。"""
    text = str(value)
    out = []
    for ch in text:
        code = ord(ch)
        if ch in "\t\n\r" or 0x20 <= code <= 0xD7FF or 0xE000 <= code <= 0xFFFD \
                or code >= 0x10000:
            out.append(ch)
    return "".join(out)


def _secs_of(ms) -> float:
    try:
        return float(ms or 0) / 1000.0
    except (TypeError, ValueError):
        return 0.0


def render_junit(summary: dict) -> str:
    """把 demo.smoke.all/v1 汇总渲染为标准 JUnit XML 字符串。"""
    results = summary.get("results") or []
    total_s = sum(_secs_of(r.get("duration_ms")) for r in results)
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", {
        "name": "demo-smoke",
        "tests": str(summary.get("total", len(results))),
        "failures": str(summary.get("failed", sum(1 for r in results if not r.get("ok")))),
        "errors": "0",
        "time": f"{total_s:.3f}",
    })
    for r in results:
        testcase = ET.SubElement(suite, "testcase", {
            "classname": _xml_safe(r.get("dir", "")),
            "name": _xml_safe(r.get("demo", "")),
            "time": f"{_secs_of(r.get('duration_ms')):.3f}",
        })
        if not r.get("ok"):
            reason = str(r.get("reason") or "failed")
            failure = ET.SubElement(testcase, "failure",
                                    {"message": _xml_safe(reason)})
            chunks = []
            if r.get("stdout_tail"):
                chunks.append("stdout:\n" + str(r["stdout_tail"]))
            if r.get("stderr_tail"):
                chunks.append("stderr:\n" + str(r["stderr_tail"]))
            failure.text = _xml_safe("\n".join(chunks) if chunks else reason)
    try:
        ET.indent(root, space="  ")
    except AttributeError:  # pragma: no cover - Python < 3.9
        pass
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            + ET.tostring(root, encoding="unicode") + "\n")


def _write_text_file(path_text: str, text: str) -> None:
    out_path = Path(path_text).expanduser()
    if out_path.parent and str(out_path.parent) not in ("", "."):
        out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")


def _main_all(args: argparse.Namespace) -> int:
    if args.max_depth < 0:
        print("bad_args: --max-depth 不能为负", file=sys.stderr)
        return 2
    if not args.root:
        print("bad_args: --all 需要 --root <dir>", file=sys.stderr)
        return 2
    if args.timeout_s is not None and (
            not math.isfinite(args.timeout_s) or args.timeout_s <= 0):
        print("bad_args: --timeout-s 必须 > 0", file=sys.stderr)
        return 2
    jobs = getattr(args, "jobs", 1)
    if jobs < 1:
        print("bad_args: --jobs 必须 >= 1", file=sys.stderr)
        return 2
    retries_arg = getattr(args, "retries", None)
    if retries_arg is not None and retries_arg < 0:
        print("bad_args: --retries 必须 >= 0", file=sys.stderr)
        return 2
    retries = int(retries_arg or 0)
    filter_raw = getattr(args, "filter", None)
    timeout_arg = getattr(args, "timeout", None)
    if timeout_arg is not None and (
            not math.isfinite(timeout_arg) or timeout_arg <= 0):
        print("bad_args: --timeout 必须 > 0", file=sys.stderr)
        return 2
    v05_mode = (filter_raw is not None) or (retries_arg is not None) \
        or (timeout_arg is not None)
    fail_fast = bool(getattr(args, "fail_fast", False))
    shard_raw = getattr(args, "shard", None)
    shard = None
    if shard_raw is not None:
        try:
            shard = _parse_shard(shard_raw)
        except ValueError as exc:
            print(f"bad_args: {exc}", file=sys.stderr)
            return 2
    root = Path(args.root).expanduser()
    if not root.is_dir():
        print(f"bad_args: --root 不存在或不是目录：{root}", file=sys.stderr)
        return 2
    root_abs = root.resolve()

    all_manifests = _scan_demo_manifests(root_abs, args.max_depth)
    manifests = all_manifests
    filtered_out = 0
    if filter_raw is not None and str(filter_raw) != "":
        needle = str(filter_raw)
        manifests = [m for m in all_manifests
                     if _manifest_matches(m, root_abs, needle)]
        filtered_out = len(all_manifests) - len(manifests)
    if shard is not None:
        total_after_filter = len(manifests)
        manifests = _select_shard(manifests, root_abs, shard)
        shard_total_before = total_after_filter
    else:
        shard_total_before = len(manifests)
    effective_timeout = timeout_arg if timeout_arg is not None else args.timeout_s

    batch_started = time.monotonic()
    stopped_early = False
    if fail_fast:
        results, secs, attempts_map, stopped_early = _run_all_manifests_fail_fast(
            manifests, root_abs, effective_timeout, args.cmd, jobs, retries)
    else:
        results, secs, attempts_map = _run_all_manifests(
            manifests, root_abs, effective_timeout, args.cmd, jobs, retries)
    batch_seconds = time.monotonic() - batch_started

    passed = sum(1 for r in results if r["ok"])
    failed = len(results) - passed
    summary = {
        "schema": "demo.smoke.all/v1",
        "ok": failed == 0,
        "total": len(results),
        "passed": passed,
        "failed": failed,
        "results": results,
    }
    if fail_fast:
        summary["stopped_early"] = bool(stopped_early)
    if shard is not None:
        summary["shard"] = {"index": shard[0], "total": shard[1]}
        summary["shard_spec"] = f"{shard[0]}/{shard[1]}"
        if filter_raw is not None:
            summary["filtered_out"] = filtered_out
            summary["filter_no_match"] = (shard_total_before == 0)
    if v05_mode:
        for r in results:
            r["attempts"] = int(attempts_map.get(r["dir"], 1))
        summary["durations"] = {
            "total_s": round(batch_seconds, 3),
            "demos": {r["dir"]: round(float(secs.get(r["dir"], 0.0)), 3)
                      for r in results},
        }
        summary["attempts"] = {r["dir"]: r["attempts"] for r in results}
        if filter_raw is not None:
            summary["filter"] = str(filter_raw)
            summary["filtered_out"] = filtered_out
            summary["filter_no_match"] = (shard_total_before == 0)
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.out:
        _write_text_file(args.out, text + "\n")
    if getattr(args, "junit_xml", ""):
        _write_text_file(args.junit_xml, render_junit(summary))
    if args.json:
        sys.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
    else:
        print(f"[demo_smoke --all] ok={summary['ok']} total={summary['total']} "
              f"passed={summary['passed']} failed={summary['failed']}")
        for r in results:
            print(f"  - {r['demo']} ({r['dir']}): ok={r['ok']} "
                  f"reason={r['reason']} duration={r['duration_ms']}ms "
                  f"exit={r['exit_code']}")
    sys.stdout.flush()
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
