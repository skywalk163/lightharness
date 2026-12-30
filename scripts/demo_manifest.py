#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可演示 demo 的 demo.json 清单校验（T-1440，纯标准库）。

支持 v1（name/description/cmd/smoke/timeout_s）与可选 v2 扩展字段
（schema_version/params/fixtures/expected_files/screenshot）；老 v1 manifest
没有 ``schema_version`` 时默认视为 1，完全向后兼容。

用法：

    python scripts/demo_manifest.py <demo_dir|demo.json> [--json] [--strict]

输出 ``{"ok": bool, "schema_version": N, "errors": [...]}``；非法时 exit 1。
``--strict``（T-1520）：在既有 v1 必填字段校验之上，额外要求
``expected_files`` 或 ``screenshot`` 至少有一项（验收留痕元信息）；不加时
行为与 v0.4 完全一致。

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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="demo.json schema v1/v2 清单校验")
    p.add_argument("target", help="demo 目录或 demo.json 路径")
    p.add_argument("--json", action="store_true", help="stdout 输出纯 JSON")
    p.add_argument("--strict", action="store_true",
                   help="严格口径：额外要求 expected_files 或 screenshot 至少一项")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    args = build_parser().parse_args(argv)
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
