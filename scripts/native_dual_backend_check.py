#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lightharness 总入口原生编译双后端一致验收（T-1789，只读源码 + 产物落临时目录）。

流程：
  1. 用仓内既有原生编译探针 ``tools/native_entry_compile_probe.py`` 真编译
     ``src/总入口.light``（LLVM typed 后端，optimize_level=0），记录实际命令、退出码、耗时；
     编译失败/产物缺失 → 结论 ``blocked``（如实记录失败摘要，不伪造成功）。
  2. 编译成功时，用同一组冒烟输入分别运行 src 后端（``python 运行.py src/总入口.light``）
     与 native 可执行档，逐条对拍退出码与关键输出（stdout 归一化后全等），记录差异。
  3. 结论三态：``consistent``（全部对拍一致）/ ``mismatch``（任一不一致）/ ``blocked``（编译失败或阻塞）。

不改 ``src/`` 业务代码、不修改既有测试、不写 token/密钥；产物仅写 ``--out-dir``（默认系统临时目录）。
退出码：0=consistent；1=mismatch；2=blocked 或参数错误。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

SCHEMA = "lightharness.native_dual_backend_check.v1"
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENTRY = "src/总入口.light"
PROBE_REL = "tools/native_entry_compile_probe.py"

DEFAULT_SMOKE_INPUTS = [
    {"name": "help", "description": "CLI 用法表（HARNESS_CMD=help）", "env": {"HARNESS_CMD": "help"}},
    {"name": "version", "description": "版本号（HARNESS_CMD=version）", "env": {"HARNESS_CMD": "version"}},
]

_BOM = "\ufeff"


def normalize_output(text: str | bytes | None) -> str:
    """归一化进程输出：bytes→utf-8、去 BOM、CRLF/CR→LF、逐行去行尾空白、去首尾空行。"""
    if text is None:
        return ""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    text = str(text).replace(_BOM, "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.rstrip() for ln in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _summary(text: str, limit: int = 2000) -> str:
    text = normalize_output(text)
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...[truncated {len(text) - limit} chars]"


def compare_smoke(src_result: dict, native_result: dict, input_name: str = "") -> dict:
    """对拍单条冒烟输入：退出码一致 + 关键输出（归一化 stdout）一致 → consistent，否则 mismatch。"""
    src_rc = src_result.get("returncode")
    nat_rc = native_result.get("returncode")
    src_out = normalize_output(src_result.get("stdout", ""))
    nat_out = normalize_output(native_result.get("stdout", ""))
    exit_code_match = src_rc == nat_rc
    output_match = src_out == nat_out
    consistent = bool(exit_code_match and output_match)
    differences: list[str] = []
    if not exit_code_match:
        differences.append(f"exit_code: src={src_rc} native={nat_rc}")
    if not output_match:
        src_lines = src_out.split("\n") if src_out else []
        nat_lines = nat_out.split("\n") if nat_out else []
        if not src_lines and not nat_lines:
            differences.append("stdout 归一化后均为空但逐字符判等失败（异常）")
        else:
            max_lines = max(len(src_lines), len(nat_lines))
            shown = 0
            for idx in range(max_lines):
                a = src_lines[idx] if idx < len(src_lines) else "<缺少>"
                b = nat_lines[idx] if idx < len(nat_lines) else "<缺少>"
                if a != b:
                    differences.append(f"stdout 第{idx + 1}行: src={a!r} native={b!r}")
                    shown += 1
                    if shown >= 8:
                        differences.append("...（仅列前 8 处差异）")
                        break
            if not differences:
                differences.append("stdout 长度或换行结构不同")
    return {
        "input": input_name,
        "consistent": consistent,
        "status": "consistent" if consistent else "mismatch",
        "exit_code_match": exit_code_match,
        "output_match": output_match,
        "src_exit_code": src_rc,
        "native_exit_code": nat_rc,
        "src_output_summary": _summary(src_out),
        "native_output_summary": _summary(nat_out),
        "src_stderr_summary": _summary(src_result.get("stderr", "")),
        "native_stderr_summary": _summary(native_result.get("stderr", "")),
        "differences": differences,
    }


def decide_conclusion(compile_record: dict | None, comparisons: list[dict] | None) -> dict:
    """三态结论：编译失败 → blocked；任一对拍不一致 → mismatch；全部一致 → consistent。"""
    compile_record = compile_record or {}
    comparisons = comparisons or []
    if not compile_record.get("ok"):
        reason = compile_record.get("error_summary") or "原生编译失败或产物缺失"
        return {"conclusion": "blocked", "reasons": [f"编译阻塞: {reason}"]}
    if not comparisons:
        return {"conclusion": "blocked", "reasons": ["编译成功但无冒烟对拍结果"]}
    bad = [c for c in comparisons if not c.get("consistent")]
    if bad:
        reasons = []
        for c in bad:
            name = c.get("input") or "(unnamed)"
            diffs = "; ".join(c.get("differences") or []) or "输出不一致"
            reasons.append(f"{name}: {diffs}")
        return {"conclusion": "mismatch", "reasons": reasons}
    return {
        "conclusion": "consistent",
        "reasons": [f"编译成功且 {len(comparisons)} 条冒烟输入 src/native 退出码与关键输出一致"],
    }


def _git_head(root: Path) -> str:
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=15)
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:  # noqa: BLE001
        pass
    return "unknown"


def _clang_info() -> dict:
    clang = os.environ.get("LIGHT_CLANG") or shutil.which("clang") or ""
    version = ""
    if clang:
        try:
            p = subprocess.run([clang, "--version"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=20)
            lines = (p.stdout or "").splitlines()
            version = lines[0].strip() if lines else ""
        except Exception as e:  # noqa: BLE001
            version = f"error: {e}"
    return {"bin": clang, "version": version}


def _command_text(cmd: list[str]) -> str:
    out = []
    for c in cmd:
        if any(ch.isspace() for ch in str(c)) or "\\" in str(c):
            out.append('"' + str(c).replace('"', '\\"') + '"')
        else:
            out.append(str(c))
    return " ".join(out)


def _write_output(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def compile_native(root: Path, entry_rel: str, out_dir: Path, timeout: int,
                   optimize_level: int = 0) -> dict:
    """调仓内既有原生探针真编译入口，记录命令、退出码、耗时与失败摘要。"""
    probe = root / PROBE_REL
    rec: dict = {
        "ok": False,
        "command": [],
        "command_text": "",
        "exit_code": None,
        "elapsed_seconds": 0.0,
        "probe_json": None,
        "artifact": "",
        "artifact_bytes": 0,
        "error_summary": "",
    }
    if not probe.is_file():
        rec["error_summary"] = f"原生编译探针不存在: {probe}"
        return rec
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(probe), "--entry", entry_rel, "--out-dir", str(out_dir),
           "--optimize-level", str(optimize_level), "--json"]
    rec["command"] = cmd
    rec["command_text"] = _command_text(cmd)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    t0 = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, env=env)
        rec["elapsed_seconds"] = round(time.monotonic() - t0, 2)
        rec["exit_code"] = proc.returncode
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        probe_json = None
        try:
            probe_json = json.loads(out) if out else None
        except Exception:  # noqa: BLE001
            probe_json = None
        rec["probe_json"] = probe_json
        entry_rec = {}
        if isinstance(probe_json, dict):
            entries = probe_json.get("entries") or []
            if entries and isinstance(entries[0], dict):
                entry_rec = entries[0]
        artifact = str(entry_rec.get("artifact") or "")
        if artifact and os.path.isfile(artifact) and os.path.getsize(artifact) > 0:
            rec["artifact"] = artifact
            rec["artifact_bytes"] = os.path.getsize(artifact)
        ok = (proc.returncode == 0 and isinstance(probe_json, dict)
              and probe_json.get("all_ok") is True and bool(entry_rec.get("ok"))
              and rec["artifact_bytes"] > 0)
        rec["ok"] = ok
        if not ok:
            parts = []
            if proc.returncode != 0:
                parts.append(f"probe exit_code={proc.returncode}")
            if entry_rec.get("error"):
                parts.append(str(entry_rec.get("error"))[:1200])
            if err:
                parts.append("stderr: " + err[-1200:])
            if not parts and out:
                parts.append("stdout: " + out[-1200:])
            rec["error_summary"] = " | ".join(parts) or "原生编译失败或产物缺失"
    except subprocess.TimeoutExpired:
        rec["elapsed_seconds"] = round(time.monotonic() - t0, 2)
        rec["exit_code"] = -1
        rec["error_summary"] = f"原生编译超时（{timeout}s）"
    except Exception as e:  # noqa: BLE001
        rec["elapsed_seconds"] = round(time.monotonic() - t0, 2)
        rec["exit_code"] = -1
        rec["error_summary"] = f"原生编译调用异常: {type(e).__name__}: {e}"
    return rec


def _run_process(cmd: list[str], root: Path, env_overrides: dict, timeout: int) -> dict:
    env = dict(os.environ)
    env.pop("HARNESS_CMD", None)
    env.pop("HARNESS_MSG", None)
    env.pop("HARNESS_REPL", None)
    env.update(env_overrides or {})
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("HARNESS_WEB_NO_OPEN", "1")
    rec = {"command": cmd, "command_text": _command_text(cmd), "returncode": None,
           "stdout": "", "stderr": "", "elapsed_seconds": 0.0, "timeout": False}
    t0 = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, env=env)
        rec["returncode"] = proc.returncode
        rec["stdout"] = proc.stdout or ""
        rec["stderr"] = proc.stderr or ""
    except subprocess.TimeoutExpired as e:
        rec["returncode"] = -1
        rec["timeout"] = True
        rec["stdout"] = (e.stdout or "") if isinstance(e.stdout, str) else ""
        rec["stderr"] = f"超时（{timeout}s）"
    except Exception as e:  # noqa: BLE001
        rec["returncode"] = -1
        rec["stderr"] = f"调用异常: {type(e).__name__}: {e}"
    rec["elapsed_seconds"] = round(time.monotonic() - t0, 2)
    return rec


def run_check(*, root: Path | str | None = None, entry: str = DEFAULT_ENTRY,
              out_dir: Path | str | None = None, optimize_level: int = 0,
              compile_timeout: int = 1200, smoke_timeout: int = 120,
              smoke_inputs: list[dict] | None = None) -> dict:
    """执行完整双后端验收（只读源码；编译产物写 out_dir）。"""
    root_path = Path(root).resolve() if root else REPO_ROOT
    entry_rel = entry.replace("\\", "/")
    entry_path = root_path / entry_rel
    out_path = Path(out_dir).resolve() if out_dir else Path(tempfile.mkdtemp(prefix="lh_native_dual_"))
    smoke_inputs = smoke_inputs or [dict(x) for x in DEFAULT_SMOKE_INPUTS]
    now = _dt.datetime.now().astimezone()
    report: dict = {
        "schema": SCHEMA,
        "generated_at": now.isoformat(timespec="seconds"),
        "commit": _git_head(root_path),
        "root": str(root_path),
        "platform": {
            "system": platform.system(),
            "machine": platform.machine(),
            "platform": platform.platform(),
            "python": sys.version.split()[0],
        },
        "clang": _clang_info(),
        "light_merge": os.environ.get("LIGHT_MERGE")
        or str(root_path.parent / "light-merge"),
        "entry": entry_rel,
        "out_dir": str(out_path),
        "optimize_level": optimize_level,
        "compile": {},
        "smoke": [],
        "conclusion": "blocked",
        "conclusion_reasons": [],
        "honesty": {
            "read_only_source": True,
            "compile_verified": False,
            "offline_dialog_tested": False,
            "not_tested": ["最小离线对话（需真实/模拟模型网关与密钥，本验收只覆盖 help/version 无网烟测）"],
        },
    }
    if not entry_path.is_file():
        report["compile"] = {
            "ok": False, "command": [], "command_text": "",
            "exit_code": None, "elapsed_seconds": 0.0,
            "artifact": "", "artifact_bytes": 0,
            "error_summary": f"入口文件不存在: {entry_path}",
        }
        verdict = decide_conclusion(report["compile"], [])
        report["conclusion"] = verdict["conclusion"]
        report["conclusion_reasons"] = verdict["reasons"]
        return report

    compile_rec = compile_native(root_path, entry_rel, out_path, compile_timeout,
                                 optimize_level=optimize_level)
    report["compile"] = compile_rec
    if isinstance(compile_rec.get("probe_json"), dict) and compile_rec["probe_json"].get("light_merge"):
        report["light_merge"] = compile_rec["probe_json"].get("light_merge")
    if not compile_rec.get("ok"):
        verdict = decide_conclusion(compile_rec, [])
        report["conclusion"] = verdict["conclusion"]
        report["conclusion_reasons"] = verdict["reasons"]
        return report

    report["honesty"]["compile_verified"] = True
    artifact = compile_rec["artifact"]
    comparisons = []
    for case in smoke_inputs:
        name = case.get("name") or "case"
        env_over = dict(case.get("env") or {})
        src_cmd = [sys.executable, str(root_path / "运行.py"), entry_rel]
        native_cmd = [artifact]
        src_run = _run_process(src_cmd, root_path, env_over, smoke_timeout)
        nat_run = _run_process(native_cmd, root_path, env_over, smoke_timeout)
        comp = compare_smoke(src_run, nat_run, input_name=name)
        comp["description"] = case.get("description", "")
        comp["env"] = env_over
        comp["src"] = {
            "command_text": src_run["command_text"],
            "returncode": src_run["returncode"],
            "elapsed_seconds": src_run["elapsed_seconds"],
            "timeout": src_run["timeout"],
            "stdout_chars": len(normalize_output(src_run["stdout"])),
        }
        comp["native"] = {
            "command_text": nat_run["command_text"],
            "returncode": nat_run["returncode"],
            "elapsed_seconds": nat_run["elapsed_seconds"],
            "timeout": nat_run["timeout"],
            "stdout_chars": len(normalize_output(nat_run["stdout"])),
        }
        comparisons.append(comp)
        report["smoke"].append({"input": name, "env": env_over, "comparison": comp})
    verdict = decide_conclusion(compile_rec, comparisons)
    report["conclusion"] = verdict["conclusion"]
    report["conclusion_reasons"] = verdict["reasons"]
    return report


def render_text(report: dict) -> str:
    c = report.get("compile") or {}
    lines = [
        f"lightharness 总入口双后端一致验收（{report.get('generated_at')}）",
        f"entry={report.get('entry')} commit={report.get('commit')}",
        f"原生编译: ok={c.get('ok')} exit_code={c.get('exit_code')} "
        f"elapsed={c.get('elapsed_seconds')}s artifact={c.get('artifact') or '(无)'} "
        f"bytes={c.get('artifact_bytes', 0)}",
    ]
    if not c.get("ok"):
        lines.append(f"阻塞原因: {c.get('error_summary')}")
    for item in report.get("smoke") or []:
        comp = item.get("comparison") or {}
        lines.append(
            f"[{item.get('input')}] {comp.get('status')}: "
            f"src_rc={comp.get('src_exit_code')} native_rc={comp.get('native_exit_code')} "
            f"exit_match={comp.get('exit_code_match')} output_match={comp.get('output_match')}")
        for d in comp.get("differences") or []:
            lines.append(f"  - {d}")
    lines.append(f"结论: {report.get('conclusion')}")
    for r in report.get("conclusion_reasons") or []:
        lines.append(f"  - {r}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="总入口原生编译双后端一致验收（三态：consistent/mismatch/blocked）")
    ap.add_argument("--root", default="", help="lightharness 仓根（默认脚本所在仓）")
    ap.add_argument("--entry", default=DEFAULT_ENTRY, help="入口 .light 相对路径（默认 src/总入口.light）")
    ap.add_argument("--out-dir", default="", help="编译产物输出目录（默认系统临时目录）")
    ap.add_argument("--optimize-level", type=int, default=0, help="优化级别（默认 0）")
    ap.add_argument("--compile-timeout", type=int, default=1200, help="编译超时秒（默认 1200）")
    ap.add_argument("--smoke-timeout", type=int, default=120, help="单条冒烟超时秒（默认 120）")
    ap.add_argument("--json", action="store_true", help="stdout 输出 JSON 结论文档")
    ap.add_argument("--json-out", default="", help="把 JSON 结论文档另写到指定文件")
    args = ap.parse_args(argv)
    try:
        report = run_check(root=args.root or None, entry=args.entry,
                           out_dir=args.out_dir or None,
                           optimize_level=args.optimize_level,
                           compile_timeout=args.compile_timeout,
                           smoke_timeout=args.smoke_timeout)
    except Exception as e:  # noqa: BLE001
        if args.json:
            print(json.dumps({"schema": SCHEMA, "conclusion": "blocked",
                              "conclusion_reasons": [f"检查脚本异常: {type(e).__name__}: {e}"],
                              "traceback": traceback.format_exc()}, ensure_ascii=False, indent=2))
        else:
            print(f"检查脚本异常: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if args.json_out:
        _write_output(Path(args.json_out), json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_text(report))
    concl = report.get("conclusion")
    if concl == "consistent":
        return 0
    if concl == "mismatch":
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
