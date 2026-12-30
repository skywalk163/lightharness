#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可演示 demo 的 demo.json 清单校验（T-1440，纯标准库）。

支持 v1（name/description/cmd/smoke/timeout_s）与可选 v2 扩展字段
（schema_version/params/fixtures/expected_files/screenshot）；老 v1 manifest
没有 ``schema_version`` 时默认视为 1，完全向后兼容。

用法：

    python scripts/demo_manifest.py <demo_dir|demo.json> [--json] [--strict]
    python scripts/demo_manifest.py --migrate-v1 <demo.json> [--out FILE]
        [--dry-run] [--json]

输出 ``{"ok": bool, "schema_version": N, "errors": [...]}``；非法时 exit 1。
``--strict``（T-1520）：在既有 v1 必填字段校验之上，额外要求
``expected_files`` 或 ``screenshot`` 至少有一项（验收留痕元信息）；不加时
行为与 v0.4 完全一致。

迁移（T-1583）：``--migrate-v1 <demo.json>`` 把 v1 清单升级为
``schema_version: 2``，并据 demo 目录实际文件补 ``expected_files``（不伪造
``screenshot``）；写前调用 ``validate_manifest`` 校验合法；已是 v2 则幂等
不改写；``--dry-run`` 不写任何文件；``--out FILE`` 写到指定文件（缺省原地
覆盖，UTF-8 LF）。坏输入/缺文件 -> stderr 报错 exit 2，迁移结果不合法
exit 1。

供 `scripts/demo_index.py` / `scripts/demo_smoke.py` 复用，不做任何子进程执行。
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSIONS = (1, 2)
MAX_TIMEOUT_S = 3600
REQUIRED_V1_FIELDS = ("name", "description", "cmd", "smoke", "timeout_s")
V2_FIELDS = ("params", "fixtures", "expected_files", "screenshot")


class ManifestError(ValueError):
    """manifest 缺文件 / 坏 JSON / 路径不可读。"""


def resolve_target(target: str | Path) -> tuple[Path, Path]:
    """把 `<demo_dir|demo.json>` 解析成 (demo 目录, manifest 路径)。

    路径不存在或目录里没有 demo.json 时抛 ManifestError。
    """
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


def load_manifest(path: str | Path) -> dict:
    """读 `<demo_dir>/demo.json` 或直接 `demo.json` 并解析为 dict。

    坏 JSON / 缺文件 / 顶层不是 JSON 对象时抛 ManifestError；
    字段合法性请调用 ``validate_manifest``。
    """
    _, manifest = resolve_target(path)
    try:
        raw = manifest.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ManifestError(f"读取 manifest 失败：{manifest}：{exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ManifestError(f"manifest 不是合法 JSON：{manifest}：{exc}") from exc
    if not isinstance(data, dict):
        raise ManifestError(f"manifest 顶层必须是 JSON 对象：{manifest}")
    return data


def _check_command(value: Any, field: str, errors: list[str]) -> None:
    if isinstance(value, str):
        if not value.strip():
            errors.append(f"{field} 不能为空字符串")
        return
    if isinstance(value, list):
        if not value:
            errors.append(f"{field} 不能是空列表")
            return
        if not all(isinstance(x, str) and x.strip() for x in value):
            errors.append(f"{field} 列表里的每一项都必须是非空字符串")
        return
    errors.append(f"{field} 必须是非空字符串或非空字符串列表")


def _check_str_list(value: Any, field: str, errors: list[str]) -> None:
    if not isinstance(value, list):
        errors.append(f"{field} 必须是字符串列表")
        return
    if not all(isinstance(x, str) and x.strip() for x in value):
        errors.append(f"{field} 列表里的每一项都必须是非空字符串")


def _check_screenshot(value: Any, errors: list[str]) -> None:
    field = "screenshot"
    if not isinstance(value, str):
        errors.append(f"{field} 必须是字符串（路径或 http(s) URL）")
        return
    s = value.strip()
    if not s:
        errors.append(f"{field} 不能为空字符串")
        return
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in s):
        errors.append(f"{field} 不能包含控制字符")
        return
    if "://" in s:
        if not re.match(r"^https?://[^\s/]+", s, re.IGNORECASE):
            errors.append(f"{field} 仅支持 http(s) URL 或本地路径")
        return
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", s):
        errors.append(f"{field} 仅支持 http(s) URL 或本地路径")


def has_trace_meta(data: Any) -> bool:
    """是否带验收留痕元信息：非空 ``expected_files`` 列表或非空 ``screenshot``。"""
    if not isinstance(data, dict):
        return False
    expected_files = data.get("expected_files")
    if (isinstance(expected_files, list)
            and any(isinstance(x, str) and x.strip() for x in expected_files)):
        return True
    screenshot = data.get("screenshot")
    return isinstance(screenshot, str) and bool(screenshot.strip())


def validate_manifest(data: Any, strict: bool = False) -> list[str]:
    """校验 demo.json 内容，返回错误字符串列表（空列表 = 合法）。

    必填 v1 字段：name、description、cmd、smoke、timeout_s；
    可选字段：schema_version（缺省 1，只能 1 或 2）、params、fixtures、
    expected_files、screenshot。未知字段不报错，以便后续扩展。
    ``strict=True``（T-1520）时额外要求 expected_files 或 screenshot 至少一项。
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["manifest 顶层必须是 JSON 对象"]

    for key in REQUIRED_V1_FIELDS:
        if key not in data:
            errors.append(f"manifest 缺少字段：{key}")

    for key in ("name", "description"):
        if key in data:
            val = data[key]
            if not isinstance(val, str) or not val.strip():
                errors.append(f"{key} 必须是非空字符串")

    if "cmd" in data:
        _check_command(data["cmd"], "cmd", errors)
    if "smoke" in data:
        _check_command(data["smoke"], "smoke", errors)

    if "timeout_s" in data:
        timeout_s = data["timeout_s"]
        if (isinstance(timeout_s, bool)
                or not isinstance(timeout_s, (int, float))
                or not math.isfinite(float(timeout_s))
                or float(timeout_s) <= 0
                or float(timeout_s) > MAX_TIMEOUT_S):
            errors.append(f"timeout_s 必须是 > 0 且 ≤ {MAX_TIMEOUT_S} 的数字")

    if "schema_version" in data:
        sv = data["schema_version"]
        if isinstance(sv, bool) or not isinstance(sv, int) or sv not in SCHEMA_VERSIONS:
            errors.append("schema_version 只能是 1 或 2")

    if "params" in data:
        if not isinstance(data["params"], (dict, list)):
            errors.append("params 必须是对象（dict）或数组（list）")

    if "fixtures" in data:
        _check_str_list(data["fixtures"], "fixtures", errors)
    if "expected_files" in data:
        _check_str_list(data["expected_files"], "expected_files", errors)
    if "screenshot" in data:
        _check_screenshot(data["screenshot"], errors)

    if strict and not has_trace_meta(data):
        errors.append("strict 模式要求 expected_files 或 screenshot 至少有一项（验收留痕元信息）")

    return errors


def schema_version_of(data: Any) -> int:
    """读取 schema_version（缺省 1）；非法时回落 1 供错误输出使用。"""
    if isinstance(data, dict):
        sv = data.get("schema_version", 1)
        if not isinstance(sv, bool) and isinstance(sv, int) and sv in SCHEMA_VERSIONS:
            return sv
    return 1


def check_path(path: str | Path, strict: bool = False) -> dict:
    """读取并校验一个 demo 目录或 demo.json，返回 CLI 结构。"""
    try:
        data = load_manifest(path)
    except ManifestError as exc:
        return {"ok": False, "schema_version": 1, "errors": [str(exc)]}
    errors = validate_manifest(data, strict=strict)
    return {
        "ok": not errors,
        "schema_version": schema_version_of(data),
        "errors": errors,
    }


MIGRATE_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}


def discover_expected_files(demo_dir: Path) -> list[str]:
    """据 demo 目录实际文件列出可声明的 expected_files（相对 POSIX 路径）。

    跳过隐藏文件/目录、MIGRATE_SKIP_DIRS、demo.json 本身与 README.md；
    结果按字典序稳定排序。只收真实存在的文件，不伪造 screenshot。
    """
    base = demo_dir.resolve()
    found: list[str] = []

    def _walk(directory: Path) -> None:
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                if entry.name in MIGRATE_SKIP_DIRS:
                    continue
                _walk(entry)
            elif entry.is_file():
                if entry.parent == base:
                    if entry.name == "demo.json":
                        continue
                    if entry.name.lower() == "readme.md":
                        continue
                found.append(entry.relative_to(base).as_posix())

    _walk(base)
    found.sort()
    return found


def migrate_v1(path: str | Path, out: str | Path | None = None,
               dry_run: bool = False) -> tuple[int, dict]:
    """把 v1 demo.json 迁移到 v2；返回 (exit_code, payload dict)。"""
    try:
        demo_dir, manifest_path = resolve_target(path)
        data = load_manifest(manifest_path)
    except ManifestError as exc:
        return 2, {
            "ok": False,
            "schema_version": 1,
            "migrated": False,
            "dry_run": bool(dry_run),
            "errors": [str(exc)],
        }

    errors = validate_manifest(data)
    if errors:
        return 2, {
            "ok": False,
            "schema_version": schema_version_of(data),
            "migrated": False,
            "dry_run": bool(dry_run),
            "errors": errors,
        }

    current_version = schema_version_of(data)
    new_data = dict(data)
    migrated = False
    if current_version == 1:
        existing = data.get("expected_files")
        merged: list[str] = []
        if isinstance(existing, list):
            for item in existing:
                if isinstance(item, str) and item.strip():
                    val = item.strip()
                    if val not in merged:
                        merged.append(val)
        for rel in discover_expected_files(demo_dir):
            if rel not in merged:
                merged.append(rel)
        new_data["schema_version"] = 2
        new_data["expected_files"] = merged
        # 不伪造 screenshot：仅当 v1 原本已有才保留
        post_errors = validate_manifest(new_data)
        if post_errors:
            return 1, {
                "ok": False,
                "schema_version": 2,
                "migrated": False,
                "dry_run": bool(dry_run),
                "errors": post_errors,
            }
        migrated = True

    out_path = Path(out).expanduser() if out else manifest_path
    written = False
    if not dry_run:
        need_write = migrated or out_path != manifest_path
        if need_write:
            try:
                if out_path.parent and str(out_path.parent) not in ("", "."):
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                text = json.dumps(new_data, ensure_ascii=False, indent=2) + "\n"
                with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(text)
                written = True
            except OSError as exc:
                return 2, {
                    "ok": False,
                    "schema_version": 2,
                    "migrated": migrated,
                    "dry_run": False,
                    "out": str(out_path),
                    "written": False,
                    "errors": [f"写迁移结果失败：{exc}"],
                }

    expected = new_data.get("expected_files")
    if not isinstance(expected, list):
        expected = []
    payload = {
        "ok": True,
        "schema_version": 2 if migrated or current_version == 2 else current_version,
        "migrated": migrated,
        "changed": migrated,
        "dry_run": bool(dry_run),
        "out": str(out_path),
        "written": written,
        "expected_files": expected,
        "errors": [],
    }
    return 0, payload


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="demo.json schema v1/v2 清单校验与迁移")
    p.add_argument("target", nargs="?", default=None,
                   help="demo 目录或 demo.json 路径")
    p.add_argument("--json", action="store_true", help="stdout 输出纯 JSON")
    p.add_argument("--strict", action="store_true",
                   help="严格口径：额外要求 expected_files 或 screenshot 至少一项")
    p.add_argument("--migrate-v1", metavar="DEMO_JSON", default=None,
                   help="把 v1 demo.json 迁移到 v2（补 expected_files）")
    p.add_argument("--out", default="", help="--migrate-v1 输出文件（缺省原地覆盖）")
    p.add_argument("--dry-run", action="store_true",
                   help="--migrate-v1 只演练不改文件")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    args = build_parser().parse_args(argv)
    if args.migrate_v1 is not None:
        if args.target:
            print("bad_args: --migrate-v1 不能与位置参数 target 同时给", file=sys.stderr)
            return 2
        if args.strict:
            print("bad_args: --strict 不能与 --migrate-v1 同用", file=sys.stderr)
            return 2
        code, payload = migrate_v1(
            args.migrate_v1, out=args.out or None, dry_run=args.dry_run)
        if not payload.get("ok"):
            for err in payload.get("errors", []):
                print(f"错误：{err}", file=sys.stderr)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            if payload.get("ok"):
                print(f"[demo_manifest] migrate ok=True schema_version=2 "
                      f"migrated={payload['migrated']} dry_run={payload['dry_run']} "
                      f"written={payload['written']} out={payload['out']}")
                if payload.get("expected_files"):
                    print("  expected_files: " + ", ".join(payload["expected_files"]))
            else:
                print(f"[demo_manifest] migrate ok=False dry_run={payload['dry_run']}")
                for err in payload.get("errors", []):
                    print(f"  ERROR: {err}")
        sys.stdout.flush()
        return code
    if args.out or args.dry_run:
        print("bad_args: --out/--dry-run 仅用于 --migrate-v1", file=sys.stderr)
        return 2
    if not args.target:
        print("bad_args: 需要 target（或 --migrate-v1 <demo.json>）", file=sys.stderr)
        return 2
    result = check_path(args.target, strict=args.strict)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"[demo_manifest] ok={result['ok']} schema_version={result['schema_version']}")
        for err in result["errors"]:
            print(f"  ERROR: {err}")
    sys.stdout.flush()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
