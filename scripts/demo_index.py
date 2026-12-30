#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""演示件索引扫描（T-1441，纯标准库、只读、不执行 demo）。

递归扫描 `--root` 下的 `demo.json`，做轻量校验并输出稳定排序的清单：

    python scripts/demo_index.py --root <dir> [--json] [--format markdown|json|csv]
        [--out FILE] [--max-depth N]

缺省格式：Markdown（``--json`` 时为 JSON）。``--format csv``（T-1520）输出
UTF-8 CSV，列为 ``name,dir,manifest,description,ok``（含逗号/引号/换行按
RFC 4180 正确转义），交给表格工具直接处理。``--format md``（T-1584）输出
紧凑 Markdown 表格（name/dir/description/ok），正确转义 ``|`` 与换行；
``--out`` 统一写 UTF-8 LF。

输出 JSON：

    {"schema":"demo.index/v1","root":"…","count":N,"demos":[
      {"name":"…","description":"…","dir":"相对路径","manifest":"相对路径",
       "ok":true,"errors":[]}]}
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from demo_manifest import load_manifest, validate_manifest  # noqa: E402
except ImportError:  # pragma: no cover - 独立拷贝时降级为内置最小检查
    load_manifest = None  # type: ignore[assignment]
    validate_manifest = None  # type: ignore[assignment]

DEFAULT_MAX_DEPTH = 4
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}

REQUIRED_V1_FIELDS = ("name", "description", "cmd", "smoke", "timeout_s")
V2_FIELDS = ("schema_version", "params", "fixtures", "expected_files", "screenshot")


def _minimal_validate(data: Any) -> list[str]:
    """demo_manifest 不可用时的内置最小字段检查。"""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["manifest 顶层必须是 JSON 对象"]
    for key in REQUIRED_V1_FIELDS:
        if key not in data:
            errors.append(f"manifest 缺少字段：{key}")
    for key in ("name", "description"):
        if key in data and (not isinstance(data[key], str) or not data[key].strip()):
            errors.append(f"{key} 必须是非空字符串")
    for key in ("cmd", "smoke"):
        if key in data:
            v = data[key]
            if isinstance(v, str):
                if not v.strip():
                    errors.append(f"{key} 不能为空字符串")
            elif isinstance(v, list):
                if not v or not all(isinstance(x, str) and x.strip() for x in v):
                    errors.append(f"{key} 必须是非空字符串列表")
            else:
                errors.append(f"{key} 必须是字符串或字符串列表")
    if "timeout_s" in data:
        v = data["timeout_s"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 or v > 3600:
            errors.append("timeout_s 必须是 > 0 且 ≤ 3600 的数字")
    if "schema_version" in data and (isinstance(data["schema_version"], bool)
                                     or data["schema_version"] not in (1, 2)):
        errors.append("schema_version 只能是 1 或 2")
    for key in ("fixtures", "expected_files"):
        if key in data and (not isinstance(data[key], list)
                            or not all(isinstance(x, str) and x.strip() for x in data[key])):
            errors.append(f"{key} 必须是非空字符串列表")
    if "params" in data and not isinstance(data["params"], (dict, list)):
        errors.append("params 必须是对象或数组")
    if "screenshot" in data and (not isinstance(data["screenshot"], str)
                                 or not data["screenshot"].strip()):
        errors.append("screenshot 必须是非空字符串")
    return errors


def _check_manifest(path: Path) -> tuple[dict, list[str]]:
    """轻量校验单个 demo.json，返回 (data, errors)，不中断扫描。"""
    try:
        if load_manifest is not None:
            data = load_manifest(path)
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("manifest 顶层必须是 JSON 对象")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return {}, [f"manifest 读取失败：{exc}"]
    errors = (validate_manifest(data) if validate_manifest is not None
              else _minimal_validate(data))
    return data, errors


def _rel_posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def scan(root: str | Path, max_depth: int = DEFAULT_MAX_DEPTH) -> dict:
    """只读扫描 root 下所有 demo.json，返回 demo.index/v1 结构。"""
    root_path = Path(root).expanduser()
    if not root_path.is_dir():
        raise FileNotFoundError(f"--root 不存在或不是目录：{root_path}")
    root_abs = root_path.resolve()
    assert max_depth >= 0, "--max-depth 不能为负"

    demos: list[dict] = []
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
                data, errors = _check_manifest(entry)
                demos.append({
                    "name": (data.get("name") if isinstance(data.get("name"), str)
                             and data.get("name").strip() else ""),
                    "description": (data.get("description")
                                    if isinstance(data.get("description"), str)
                                    and data.get("description").strip() else ""),
                    "dir": _rel_posix(entry.parent, root_abs),
                    "manifest": _rel_posix(entry, root_abs),
                    "ok": not errors,
                    "errors": errors,
                })

    _walk(root_abs, 0)
    demos.sort(key=lambda d: (d["dir"], d["manifest"]))
    return {
        "schema": "demo.index/v1",
        "root": str(root_abs),
        "count": len(demos),
        "demos": demos,
    }


def _md_cell(value, placeholder: str = "-") -> str:
    """Markdown 表格单元格转义：`|` → `\\|`，换行 → `<br>`。"""
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("|", "\\|")
    text = text.replace("\n", "<br>")
    return text if text.strip() else placeholder


def render_md(index: dict) -> str:
    """紧凑 Markdown 表格（T-1584）：列为 name/dir/description/ok。"""
    lines = [
        "| name | dir | description | ok |",
        "|---|---|---|---|",
    ]
    for d in index.get("demos", []):
        name = _md_cell(d.get("name", ""))
        dir_rel = _md_cell(d.get("dir", ""))
        desc = _md_cell(d.get("description", ""))
        ok_text = "true" if d.get("ok") else "false"
        lines.append(f"| {name} | {dir_rel} | {desc} | {ok_text} |")
    return "\n".join(lines) + "\n"


def render_markdown(index: dict) -> str:
    lines = [
        "# 演示件索引（demo.index/v1）",
        "",
        f"root: `{index['root']}`  count: {index['count']}",
        "",
        "| name | description | dir | manifest | ok | errors |",
        "|---|---|---|---|---|---|",
    ]
    for d in index["demos"]:
        name = _md_cell(d["name"])
        desc = _md_cell(d["description"])
        err = _md_cell("; ".join(d["errors"]))
        lines.append(
            f"| {name} | {desc} | `{d['dir']}` | "
            f"`{d['manifest']}` | {'true' if d['ok'] else 'false'} | {err} |"
        )
    return "\n".join(lines) + "\n"


CSV_COLUMNS = ("name", "dir", "manifest", "description", "ok")


def render_csv(index: dict) -> str:
    """把 demo.index/v1 渲染为 UTF-8 CSV（列：name,dir,manifest,description,ok）。"""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for d in index.get("demos", []):
        writer.writerow([
            d.get("name", ""),
            d.get("dir", ""),
            d.get("manifest", ""),
            d.get("description", ""),
            "true" if d.get("ok") else "false",
        ])
    return buf.getvalue()


def _render_format(index: dict, fmt: str) -> str:
    if fmt == "json":
        return json.dumps(index, ensure_ascii=False, indent=2) + "\n"
    if fmt == "csv":
        return render_csv(index)
    if fmt == "md":
        return render_md(index)
    return render_markdown(index)


def _emit(index: dict, as_json: bool, out_file: str = "", fmt: str = "") -> int:
    effective = fmt or ("json" if as_json else "markdown")
    text = _render_format(index, effective)
    if out_file:
        out_path = Path(out_file).expanduser()
        if out_path.parent and str(out_path.parent) not in ("", "."):
            out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    sys.stdout.write(text)
    sys.stdout.flush()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="演示件索引扫描（只读、离线）")
    p.add_argument("--root", required=True, help="扫描根目录")
    p.add_argument("--json", action="store_true", help="stdout 输出纯 JSON")
    p.add_argument("--format", choices=("markdown", "md", "json", "csv"), default="",
                   help="输出格式（缺省 markdown；md 紧凑表；csv 导出给表格工具）")
    p.add_argument("--out", default="", help="把清单写到指定文件（与 stdout 同格式）")
    p.add_argument("--max-depth", type=int, default=DEFAULT_MAX_DEPTH,
                   help=f"最大递归深度（默认 {DEFAULT_MAX_DEPTH}）")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    args = build_parser().parse_args(argv)
    if args.max_depth < 0:
        print("错误：--max-depth 不能为负", file=sys.stderr)
        return 2
    if args.json and args.format and args.format != "json":
        print("错误：--json 与 --format " + args.format + " 冲突", file=sys.stderr)
        return 2
    try:
        index = scan(args.root, max_depth=args.max_depth)
    except FileNotFoundError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    return _emit(index, args.json, args.out, fmt=args.format)


if __name__ == "__main__":
    sys.exit(main())
