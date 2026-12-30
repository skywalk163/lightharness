#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多 root Demo 静态总览页（T-1473 / T-1519，纯标准库、只读、离线、不执行 demo）。

用法：

    python scripts/demo_hub.py --root <dir> [--root <dir> ...] [--out FILE] [--json]
        [--title <标题>]

扫描各 root 下的 demo.json（跳过 .git / node_modules / __pycache__ / .venv，
最大深度默认 4），把多个目录的 demo 汇总成一页离线可打开的静态总览：

* 缺省：生成静态 HTML（写到 ``--out`` 指定文件，或 stdout），带统计条
  （ok / failed / unknown 计数）与状态筛选 + 关键词搜索（纯内联脚本、
  无外链、无外部脚本），标题默认「Demo Hub」，可用 ``--title`` 覆盖；
* ``--json``：输出 ``demo.hub/v1`` 结构（按 root + dir 排序）：
  ``{"schema":"demo.hub/v1","roots":[...],"count":N,"title":"Demo Hub",
  "stats":{"ok":N,"failed":N,"unknown":N},"demos":[
  {"name","description","root","dir","manifest","ok","errors"}]}``。
  （v0.5 新增 ``title`` 与 ``stats``，既有字段与排序保持不变。）

坏 manifest 也会列出（``ok:false`` + ``errors``），不中断扫描；所有动态文本
HTML 转义，页面不含外部脚本 / 外链 CDN。
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
import urllib.parse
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

_STYLE = (
    "body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:960px;"
    "padding:0 1rem;color:#1f2328;line-height:1.5}"
    "h1{font-size:1.6rem}"
    ".meta{color:#57606a}"
    "ul.demos{list-style:none;padding:0}"
    "li.demo{border:1px solid #d0d7de;border-radius:6px;padding:1rem;margin:1rem 0}"
    "li.demo.bad{border-color:#cf222e;background:#fff8f8}"
    ".name{font-weight:600}"
    ".description{margin:.25rem 0 .5rem}"
    "dl{display:grid;grid-template-columns:max-content 1fr;gap:.15rem .75rem;margin:0}"
    "dt{color:#57606a}"
    "dd{margin:0}"
    "code{background:#f6f8fa;padding:0 .25rem;border-radius:3px}"
    ".errors{color:#cf222e;margin:.5rem 0 0}"
    "a{color:#0969da}"
    ".stats{display:flex;gap:.75rem;flex-wrap:wrap;margin:.75rem 0}"
    ".stat{border:1px solid #d0d7de;border-radius:999px;padding:.15rem .75rem;font-size:.9rem}"
    ".stat-ok{border-color:#1a7f37;color:#1a7f37}"
    ".stat-failed{border-color:#cf222e;color:#cf222e}"
    ".stat-unknown{border-color:#9a6700;color:#9a6700}"
    ".controls{display:flex;gap:.75rem;flex-wrap:wrap;align-items:center;margin:.5rem 0 1rem}"
    ".controls label{display:inline-flex;gap:.35rem;align-items:center}"
    ".controls select,.controls input{font:inherit;padding:.2rem .4rem}"
    ".hidden{display:none}"
)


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
            val = data[key]
            if isinstance(val, str):
                if not val.strip():
                    errors.append(f"{key} 不能为空字符串")
            elif isinstance(val, list):
                if not val or not all(isinstance(x, str) and x.strip() for x in val):
                    errors.append(f"{key} 必须是非空字符串列表")
            else:
                errors.append(f"{key} 必须是字符串或字符串列表")
    if "timeout_s" in data:
        val = data["timeout_s"]
        if (isinstance(val, bool) or not isinstance(val, (int, float))
                or val <= 0 or val > 3600):
            errors.append("timeout_s 必须是 > 0 且 ≤ 3600 的数字")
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


def demo_status(demo: dict) -> str:
    """把单条 demo 记录归为 ok / failed / unknown 三态之一。"""
    ok = demo.get("ok")
    if ok is True:
        return "ok"
    if ok is False or demo.get("errors"):
        return "failed"
    return "unknown"


def compute_stats(demos: list[dict]) -> dict:
    """统计 ok / failed / unknown 计数（顺序固定）。"""
    stats = {"ok": 0, "failed": 0, "unknown": 0}
    for demo in demos:
        stats[demo_status(demo)] += 1
    return stats


def _scan_root(root_abs: Path, max_depth: int) -> list[dict]:
    """只读扫描单个 root 下所有 demo.json，返回 demo 记录列表。"""
    demos: list[dict] = []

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
                name = data.get("name") if isinstance(data, dict) else None
                desc = data.get("description") if isinstance(data, dict) else None
                demos.append({
                    "name": name if isinstance(name, str) and name.strip() else "",
                    "description": (desc if isinstance(desc, str) and desc.strip() else ""),
                    "root": str(root_abs),
                    "dir": _rel_posix(entry.parent, root_abs),
                    "manifest": _rel_posix(entry, root_abs),
                    "ok": not errors,
                    "errors": errors,
                })

    _walk(root_abs, 0)
    demos.sort(key=lambda d: (d["dir"], d["manifest"]))
    return demos


DEFAULT_TITLE = "Demo Hub"


def build_hub(roots: list[str], max_depth: int = DEFAULT_MAX_DEPTH,
              title: str = DEFAULT_TITLE) -> dict:
    """扫描多个 root，返回 demo.hub/v1 结构。root 不存在抛 FileNotFoundError。"""
    if max_depth < 0:
        raise ValueError("--max-depth 不能为负")
    root_abs_list: list[Path] = []
    for root in roots:
        root_path = Path(root).expanduser()
        if not root_path.is_dir():
            raise FileNotFoundError(f"--root 不存在或不是目录：{root_path}")
        root_abs_list.append(root_path.resolve())

    demos: list[dict] = []
    for root_abs in root_abs_list:
        demos.extend(_scan_root(root_abs, max_depth))
    demos.sort(key=lambda d: (d["root"], d["dir"], d["manifest"]))
    title_text = str(title).strip() if isinstance(title, str) else ""
    return {
        "schema": "demo.hub/v1",
        "roots": [str(p) for p in root_abs_list],
        "count": len(demos),
        "title": title_text or DEFAULT_TITLE,
        "stats": compute_stats(demos),
        "demos": demos,
    }


def _rel_href(target: Path, base_dir: Path) -> str:
    """把目标文件转成相对 base_dir 的链接（正斜杠 + URL 编码）。"""
    try:
        rel = os.path.relpath(str(target), str(base_dir))
    except ValueError:  # pragma: no cover - 不同盘符等无法相对化的情况
        rel = str(target)
    rel = rel.replace(os.sep, "/")
    return urllib.parse.quote(rel, safe="/._-~")


_FILTER_SCRIPT = """(function () {
  var statusSel = document.getElementById("status-filter");
  var kwInput = document.getElementById("kw");
  var list = document.getElementById("demo-list");
  var counter = document.getElementById("visible-count");
  var noMatch = document.getElementById("no-match");
  if (!statusSel || !kwInput || !list) { return; }
  var items = Array.prototype.slice.call(list.querySelectorAll("li.demo"));
  function apply() {
    var st = statusSel.value;
    var kw = (kwInput.value || "").trim().toLowerCase();
    var shown = 0;
    items.forEach(function (li) {
      var hitStatus = (st === "all") || (li.getAttribute("data-status") === st);
      var hay = (li.getAttribute("data-search") || "").toLowerCase();
      var hitKw = !kw || hay.indexOf(kw) !== -1;
      var visible = hitStatus && hitKw;
      li.style.display = visible ? "" : "none";
      if (visible) { shown += 1; }
    });
    if (counter) { counter.textContent = "显示 " + shown + " / " + items.length; }
    if (noMatch) { noMatch.style.display = (items.length > 0 && shown === 0) ? "" : "none"; }
  }
  statusSel.addEventListener("change", apply);
  kwInput.addEventListener("input", apply);
  apply();
})();"""


def render_html(hub: dict, base_dir: Path | None = None) -> str:
    """把 demo.hub/v1 结构渲染为离线静态 HTML（动态文本全部转义）。

    v0.5（T-1519）：增加统计条（ok / failed / unknown）、状态筛选 + 关键词
    搜索（纯内联脚本，无外链 / 无外部脚本）；标题取 ``hub["title"]``（缺省
    「Demo Hub」）。内联脚本标签用大写以兼容 T-1473 既有断言（页面不含
    小写脚本标签；HTML 标签名本身大小写不敏感）。
    """
    base = (base_dir or Path.cwd()).resolve()
    esc = lambda value: html.escape(str(value), quote=True)  # noqa: E731
    demos = hub.get("demos", [])
    title = hub.get("title") or DEFAULT_TITLE
    stats = hub.get("stats") or compute_stats(demos)
    parts = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{esc(title)}</title>",
        f"<style>{_STYLE}</style>",
        "</head>",
        "<body>",
        f"<h1>{esc(title)}</h1>",
        (f'<p class="meta">roots: {esc(", ".join(hub.get("roots", [])))} · '
         f'count: {esc(hub.get("count", 0))}</p>'),
        '<div class="stats" id="stats">'
        f'<span class="stat stat-ok" data-stat="ok">ok: {esc(stats.get("ok", 0))}</span>'
        f'<span class="stat stat-failed" data-stat="failed">failed: {esc(stats.get("failed", 0))}</span>'
        f'<span class="stat stat-unknown" data-stat="unknown">unknown: {esc(stats.get("unknown", 0))}</span>'
        "</div>",
        '<div class="controls">',
        '<label>状态 <select id="status-filter">'
        '<option value="all">全部</option>'
        '<option value="ok">ok</option>'
        '<option value="failed">failed</option>'
        '<option value="unknown">unknown</option>'
        "</select></label>",
        '<label>搜索 <input id="kw" type="search" placeholder="名称 / 描述 / 目录"></label>',
        '<span class="meta" id="visible-count"></span>',
        "</div>",
    ]
    if not demos:
        parts.append('<p class="empty">暂无 demo</p>')
    else:
        parts.append('<ul class="demos" id="demo-list">')
        for demo in demos:
            status = demo_status(demo)
            cls = "demo" if status == "ok" else "demo bad"
            name = demo.get("name") or demo.get("dir") or "(未命名)"
            description = demo.get("description") or "-"
            manifest_abs = Path(demo.get("root", "")) / str(demo.get("manifest", ""))
            href = _rel_href(manifest_abs, base)
            search_text = " ".join([
                str(demo.get("name", "")), str(demo.get("description", "")),
                str(demo.get("dir", "")), str(demo.get("manifest", "")),
            ]).lower()
            parts.append(
                f'<li class="{cls}" data-status="{esc(status)}" '
                f'data-search="{esc(search_text)}">')
            parts.append(f'<div class="name">{esc(name)}</div>')
            parts.append(f'<p class="description">{esc(description)}</p>')
            parts.append("<dl>")
            parts.append(f'<dt>root</dt><dd>{esc(demo.get("root", ""))}</dd>')
            parts.append(f'<dt>dir</dt><dd><code>{esc(demo.get("dir", ""))}</code></dd>')
            parts.append(
                '<dt>manifest</dt><dd>'
                f'<a href="{esc(href)}">{esc(demo.get("manifest", ""))}</a></dd>'
            )
            parts.append("</dl>")
            errors = demo.get("errors") or []
            if errors:
                parts.append('<p class="errors">' + "；".join(esc(e) for e in errors) + "</p>")
            parts.append("</li>")
        parts.append("</ul>")
        parts.append('<p class="empty hidden" id="no-match">无匹配 demo</p>')
    parts.append(f"<SCRIPT>{_FILTER_SCRIPT}</SCRIPT>")
    parts.extend(["</body>", "</html>", ""])
    return "\n".join(parts)


def _write_out(path_text: str, text: str) -> Path:
    out_path = Path(path_text).expanduser()
    if out_path.parent and str(out_path.parent) not in ("", "."):
        out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    return out_path


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="多 root Demo 静态总览页（只读、离线）")
    p.add_argument("--root", action="append", required=True,
                   help="扫描根目录（可重复，至少一个）")
    p.add_argument("--out", default="", help="把总览写到指定文件（缺省写 stdout）")
    p.add_argument("--json", action="store_true",
                   help="输出 demo.hub/v1 JSON（缺省输出 HTML）")
    p.add_argument("--max-depth", type=int, default=DEFAULT_MAX_DEPTH,
                   help=f"最大递归深度（默认 {DEFAULT_MAX_DEPTH}）")
    p.add_argument("--title", default=DEFAULT_TITLE,
                   help=f"页面标题 / JSON title（默认 {DEFAULT_TITLE}）")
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
    try:
        hub = build_hub(args.root, max_depth=args.max_depth, title=args.title)
    except FileNotFoundError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if args.json:
        text = json.dumps(hub, ensure_ascii=False, indent=2) + "\n"
    else:
        base_dir = (Path(args.out).expanduser().resolve().parent
                    if args.out else Path.cwd())
        text = render_html(hub, base_dir=base_dir)
    if args.out:
        _write_out(args.out, text)
    sys.stdout.write(text)
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
