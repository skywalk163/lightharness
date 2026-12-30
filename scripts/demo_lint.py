#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Demo 清单批量体检（T-1582，纯标准库、离线）。

用法：

    python scripts/demo_lint.py --root examples [--strict] [--json]

递归扫描 ``--root`` 下所有 ``demo.json``（跳过 .git/node_modules/__pycache__/
.venv），逐个检查：

* 清单字段合法性（复用 ``demo_manifest.validate_manifest``）→ error ``manifest_invalid``；
* 路径穿越（``expected_files`` / ``fixtures`` / 本地 ``screenshot`` 绝对路径、
  盘符、``..`` 或解析后逃出 demo 目录）→ error ``path_traversal``；
* 外链（清单字符串值中出现 http:// / https://）→ warn ``external_link``；
* 缺 README（demo 目录下没有 README.md，大小写不敏感）→ error ``missing_readme``；
* ``expected_files`` 声明的文件在 demo 目录下缺失 → error ``expected_file_missing``。

输出 JSON（``--json`` 或默认都按人读/机读区分：``--json`` 输出纯 JSON）：

    {"schema": "demo.lint/v1", "ok": bool, "checked": N,
     "issues": [{"demo": ..., "level": "error"|"warn",
                 "code": ..., "detail": ...}]}

``ok``：无 error 即 true；``--strict`` 时任一 warn 也算不 ok（exit 1）。
坏参数 / --root 不存在：stderr 报错 exit 2。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import demo_manifest  # noqa: E402

SCHEMA = "demo.lint/v1"
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}
_PATH_FIELDS = ("fixtures", "expected_files")
_URL_RE = re.compile(r"https?://", re.IGNORECASE)
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _scan_manifests(root: Path) -> list[Path]:
    found: list[Path] = []

    def _walk(directory: Path) -> None:
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for entry in entries:
            if entry.is_dir():
                if entry.name in SKIP_DIRS:
                    continue
                _walk(entry)
            elif entry.is_file() and entry.name == "demo.json":
                found.append(entry)

    _walk(root.resolve())
    found.sort(key=lambda p: p.relative_to(root.resolve()).as_posix())
    return found


def _is_unsafe_path(raw: str, demo_dir: Path) -> bool:
    s = str(raw).strip()
    if not s:
        return False
    normalized = s.replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("//") or _DRIVE_RE.match(normalized):
        return True
    if ".." in normalized.split("/"):
        return True
    try:
        resolved = (demo_dir / normalized).resolve()
        base = demo_dir.resolve()
        resolved.relative_to(base)
    except (ValueError, OSError):
        return True
    return False


def _scan_links(value, key: str, out: list[tuple[str, str]]) -> None:
    if isinstance(value, str):
        if _URL_RE.search(value):
            out.append((key, value))
    elif isinstance(value, dict):
        for k, v in value.items():
            _scan_links(v, f"{key}.{k}" if key else str(k), out)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _scan_links(item, f"{key}[{idx}]", out)


def _expected_targets(entry: str) -> bool:
    return any(ch in entry for ch in "*?[")


def lint_manifest(manifest_path: Path, root_abs: Path) -> tuple[str, list[dict]]:
    """检查单个 demo.json，返回 (demo 标识, issues)。"""
    demo_dir = manifest_path.parent
    rel_dir = demo_dir.relative_to(root_abs).as_posix()
    issues: list[dict] = []
    try:
        raw = manifest_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        issues.append({
            "demo": rel_dir or demo_dir.name,
            "level": "error",
            "code": "manifest_invalid",
            "detail": f"读取/解析 demo.json 失败：{exc}",
        })
        return rel_dir or demo_dir.name, issues

    if not isinstance(data, dict):
        issues.append({
            "demo": rel_dir or demo_dir.name,
            "level": "error",
            "code": "manifest_invalid",
            "detail": "manifest 顶层必须是 JSON 对象",
        })
        return rel_dir or demo_dir.name, issues

    demo = rel_dir or demo_dir.name
    name = data.get("name")
    if isinstance(name, str) and name.strip():
        demo = name.strip()

    for err in demo_manifest.validate_manifest(data):
        issues.append({
            "demo": demo,
            "level": "error",
            "code": "manifest_invalid",
            "detail": err,
        })

    # 路径字段：路径穿越
    path_entries: list[str] = []
    for field in _PATH_FIELDS:
        value = data.get(field)
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str) and item.strip():
                    path_entries.append(item.strip())
                    if _is_unsafe_path(item, demo_dir):
                        issues.append({
                            "demo": demo,
                            "level": "error",
                            "code": "path_traversal",
                            "detail": f"{field} 含不安全路径：{item!r}",
                        })
        elif isinstance(value, str) and value.strip():
            path_entries.append(value.strip())
            if _is_unsafe_path(value, demo_dir):
                issues.append({
                    "demo": demo,
                    "level": "error",
                    "code": "path_traversal",
                    "detail": f"{field} 含不安全路径：{value!r}",
                })

    screenshot = data.get("screenshot")
    if isinstance(screenshot, str) and screenshot.strip():
        shot = screenshot.strip()
        if not _URL_RE.search(shot) and not _is_unsafe_path(shot, demo_dir):
            path_entries.append(shot)
        elif not _URL_RE.search(shot) and _is_unsafe_path(shot, demo_dir):
            issues.append({
                "demo": demo,
                "level": "error",
                "code": "path_traversal",
                "detail": f"screenshot 含不安全路径：{shot!r}",
            })

    # 外链扫描（warn）
    links: list[tuple[str, str]] = []
    _scan_links(data, "", links)
    seen_links: set[tuple[str, str]] = set()
    for key, val in links:
        if (key, val) in seen_links:
            continue
        seen_links.add((key, val))
        issues.append({
            "demo": demo,
            "level": "warn",
            "code": "external_link",
            "detail": f"{key or '(root)'} 含外链：{val}",
        })

    # README 存在性
    has_readme = False
    try:
        has_readme = any(
            entry.is_file() and entry.name.lower() == "readme.md"
            for entry in demo_dir.iterdir()
        )
    except OSError:
        has_readme = False
    if not has_readme:
        issues.append({
            "demo": demo,
            "level": "error",
            "code": "missing_readme",
            "detail": f"{rel_dir or '.'} 缺少 README.md",
        })

    # expected_files 实际存在性
    expected_files = data.get("expected_files")
    if isinstance(expected_files, list):
        for item in expected_files:
            if not isinstance(item, str) or not item.strip():
                continue
            entry = item.strip()
            if _is_unsafe_path(entry, demo_dir):
                continue  # 已报 path_traversal，不再查文件
            if _expected_targets(entry):
                matches = list(demo_dir.glob(entry))
                missing = len(matches) == 0
            else:
                missing = not (demo_dir / entry).exists()
            if missing:
                issues.append({
                    "demo": demo,
                    "level": "error",
                    "code": "expected_file_missing",
                    "detail": f"expected_files 声明文件不存在：{entry}",
                })

    return demo, issues


def lint_root(root: str | Path, strict: bool = False) -> dict:
    root_path = Path(root).expanduser()
    if not root_path.is_dir():
        raise FileNotFoundError(f"--root 不存在或不是目录：{root_path}")
    root_abs = root_path.resolve()
    manifests = _scan_manifests(root_abs)
    issues: list[dict] = []
    for manifest in manifests:
        _demo, demo_issues = lint_manifest(manifest, root_abs)
        issues.extend(demo_issues)
    has_error = any(i["level"] == "error" for i in issues)
    has_warn = any(i["level"] == "warn" for i in issues)
    ok = not has_error and not (strict and has_warn)
    return {
        "schema": SCHEMA,
        "ok": ok,
        "checked": len(manifests),
        "issues": issues,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Demo 清单批量体检（离线）")
    p.add_argument("--root", default="examples", help="扫描根目录（默认 examples）")
    p.add_argument("--strict", action="store_true",
                   help="严格模式：任一 warn 也 exit 1")
    p.add_argument("--json", action="store_true", help="stdout 输出纯 JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        result = lint_root(args.root, strict=args.strict)
    except FileNotFoundError as exc:
        print(f"bad_args: {exc}", file=sys.stderr)
        return 2
    if args.json:
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    else:
        errs = sum(1 for i in result["issues"] if i["level"] == "error")
        warns = sum(1 for i in result["issues"] if i["level"] == "warn")
        print(f"[demo_lint] ok={result['ok']} checked={result['checked']} "
              f"errors={errs} warnings={warns}")
        for issue in result["issues"]:
            print(f"  {issue['level'].upper()} [{issue['code']}] "
                  f"{issue['demo']}: {issue['detail']}")
    sys.stdout.flush()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())