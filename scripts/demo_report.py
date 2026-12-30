#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Demo 冒烟结果 HTML 汇总报告（T-1522，纯标准库、离线、单文件无外链）。

把 `scripts/demo_smoke.py --all --json/--out` 产出的 `demo.smoke.all/v1`
汇总 JSON（可选再叠加 `--junit-xml` 产出的 JUnit XML）渲染成一页可离线打开
的单文件 HTML 报告：内联 CSS、无外部脚本 / 外链、所有动态文本 HTML 转义；
含总数 / 通过 / 失败与逐 demo 行（耗时、退出码、失败原因、JUnit 失败信息）。

用法：

    python scripts/demo_report.py --smoke summary.json [--junit-xml junit.xml]
        --out report.html [--json]

* ``--smoke``：smoke 汇总 JSON（缺失 / 坏 JSON / 形态不对 → stderr 报错 exit 2）；
* ``--junit-xml``：可选 JUnit XML（缺失 / 坏 XML → 报错 exit 2）；
* ``--out``：HTML 报告输出文件（父目录不存在会自动创建）；
* ``--json``：stdout 只输出 ``{"schema":"demo.report/v1","out":...,"total":...,
  "passed":...,"failed":...}``。

对比两次冒烟结果（T-1580）：

    python scripts/demo_report.py compare --before old.json --after new.json
        [--format md|html] [--out FILE] [--json]

输出新增失败 / 修复 / 新增 / 移除 demo 与总数变化，JSON 契约
``schema: demo.report.compare/v1``；坏输入 stderr 报错 exit 2；
HTML 复用离线单文件样式（内联 CSS、无外链 / 无脚本）。
"""

from __future__ import annotations

import argparse
import html
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SCHEMA = "demo.report/v1"
COMPARE_SCHEMA = "demo.report.compare/v1"

_STYLE = (
    "body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:1080px;"
    "padding:0 1rem;color:#1f2328;line-height:1.5}"
    "h1{font-size:1.6rem}"
    "h2{font-size:1.15rem;margin-top:1.5rem}"
    ".meta{color:#57606a}"
    ".stats{display:flex;gap:.75rem;flex-wrap:wrap;margin:.75rem 0 1.25rem}"
    ".stat{border:1px solid #d0d7de;border-radius:6px;padding:.5rem .9rem;min-width:5rem}"
    ".stat b{display:block;font-size:1.4rem}"
    ".stat-ok{border-color:#1a7f37;color:#1a7f37}"
    ".stat-failed{border-color:#cf222e;color:#cf222e}"
    "table{border-collapse:collapse;width:100%;font-size:.92rem}"
    "th,td{border:1px solid #d0d7de;padding:.4rem .55rem;text-align:left;vertical-align:top}"
    "th{background:#f6f8fa}"
    "tr.bad td{background:#fff8f8}"
    ".ok{color:#1a7f37;font-weight:600}"
    ".bad{color:#cf222e;font-weight:600}"
    "code{background:#f6f8fa;padding:0 .25rem;border-radius:3px}"
    "pre{margin:.25rem 0 0;white-space:pre-wrap;word-break:break-all;font-size:.85rem}"
    "details{margin-top:.25rem}"
)


def _esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _float_or_none(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def _format_seconds(value) -> str:
    num = _float_or_none(value)
    if num is None:
        return "-"
    return f"{num:.3f}s"


def parse_smoke(data) -> list[dict]:
    """把 smoke JSON 归一化为逐 demo 结果列表；形态不对抛 ValueError。"""
    if not isinstance(data, dict):
        raise ValueError("smoke JSON 顶层必须是对象")
    if isinstance(data.get("results"), list):
        results = data["results"]
    elif "demo" in data and "ok" in data:
        results = [data]
    else:
        raise ValueError("smoke JSON 缺少 results 列表（也不是单 demo 结果）")
    out: list[dict] = []
    for item in results:
        if not isinstance(item, dict):
            raise ValueError("smoke JSON 的 results 项必须是对象")
        out.append(item)
    return out


def load_junit(path: str | Path) -> dict:
    """解析 JUnit XML，返回 {"suite": {...}, "cases": [...], "by_key": {...}}。

    缺失 / 不可读 / 坏 XML / 根节点不是 testsuites|testsuite → 抛 ValueError。
    """
    p = Path(path).expanduser()
    if not p.is_file():
        raise ValueError(f"JUnit 文件不存在：{p}")
    try:
        root = ET.parse(p).getroot()
    except (ET.ParseError, OSError) as exc:
        raise ValueError(f"JUnit XML 解析失败：{exc}") from exc
    if root.tag not in ("testsuites", "testsuite"):
        raise ValueError(f"JUnit 根节点不是 testsuites/testsuite：{root.tag}")
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    cases: list[dict] = []
    if suite is not None:
        for case in suite.findall("testcase"):
            failure = case.find("failure")
            cases.append({
                "classname": case.get("classname", ""),
                "name": case.get("name", ""),
                "time": case.get("time", ""),
                "failure_message": (failure.get("message", "")
                                    if failure is not None else ""),
                "failure_text": ((failure.text or "")
                                 if failure is not None else ""),
            })
    by_key = {(c["classname"], c["name"]): c for c in cases}
    return {
        "suite": (dict(suite.attrib) if suite is not None else {}),
        "cases": cases,
        "by_key": by_key,
    }


def summarize(results: list[dict]) -> dict:
    total = len(results)
    passed = sum(1 for r in results if r.get("ok") is True)
    return {"total": total, "passed": passed, "failed": total - passed}


def render_report(smoke: dict, junit: dict | None = None,
                  smoke_name: str = "") -> str:
    """把 smoke 汇总（及可选 JUnit）渲染为单文件离线 HTML 报告。"""
    results = parse_smoke(smoke)
    stats = summarize(results)
    out = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        "<head>",
        '<meta charset="utf-8">',
        "<title>Demo 冒烟报告</title>",
        f"<style>{_STYLE}</style>",
        "</head>",
        "<body>",
        "<h1>Demo 冒烟报告</h1>",
    ]
    meta_bits = [f"schema: {_esc(smoke.get('schema', '-'))}"]
    if smoke_name:
        meta_bits.append(f"smoke: {_esc(smoke_name)}")
    if isinstance(smoke.get("filter"), str):
        meta_bits.append(f"filter: {_esc(smoke['filter'])}")
    durations = smoke.get("durations")
    if isinstance(durations, dict) and durations.get("total_s") is not None:
        meta_bits.append(f"总耗时: {_esc(_format_seconds(durations['total_s']))}")
    out.append(f'<p class="meta">{" · ".join(meta_bits)}</p>')

    out.append(
        '<div class="stats">'
        f'<div class="stat" data-stat="total"><b>{stats["total"]}</b>总数</div>'
        f'<div class="stat stat-ok" data-stat="passed"><b>{stats["passed"]}</b>通过</div>'
        f'<div class="stat stat-failed" data-stat="failed"><b>{stats["failed"]}</b>失败</div>'
        "</div>"
    )

    if not results:
        out.append('<p class="empty">没有 demo 结果</p>')

    if results:
        out.append("<table>")
        out.append(
            "<thead><tr><th>#</th><th>demo</th><th>dir</th><th>状态</th>"
            "<th>耗时</th><th>退出码</th><th>原因</th></tr></thead>"
        )
        out.append("<tbody>")
        demo_secs = {}
        if isinstance(durations, dict) and isinstance(durations.get("demos"), dict):
            demo_secs = durations["demos"]
        for idx, item in enumerate(results, 1):
            ok = item.get("ok") is True
            row_cls = "" if ok else ' class="bad"'
            status_cls = "ok" if ok else "bad"
            status_text = "ok" if ok else "failed"
            demo = item.get("demo") or item.get("dir") or "(未命名)"
            dir_rel = item.get("dir", "")
            duration = item.get("duration_ms")
            if isinstance(durations, dict) and dir_rel in demo_secs:
                duration_text = _format_seconds(demo_secs[dir_rel])
            elif duration is not None:
                secs = _float_or_none(duration)
                duration_text = (f"{secs / 1000.0:.3f}s"
                                 if secs is not None else "-")
            else:
                duration_text = "-"
            reason = item.get("reason", "")
            exit_code = item.get("exit_code")
            reason_cells = [f'<span class="{status_cls}">{_esc(reason)}</span>']
            if item.get("attempts") is not None:
                reason_cells.append(f'<div class="meta">尝试 {_esc(item["attempts"])} 次</div>')
            jcase = None
            if junit is not None:
                jcase = junit["by_key"].get((str(dir_rel), str(demo)))
                if jcase is None:
                    jcase = next(
                        (c for c in junit["cases"]
                         if c["classname"] == str(dir_rel) or c["name"] == str(demo)),
                        None,
                    )
            if jcase and jcase.get("failure_message"):
                reason_cells.append(
                    f'<div>JUnit failure: {_esc(jcase["failure_message"])}</div>')
            if jcase and (jcase.get("failure_text") or "").strip():
                reason_cells.append(
                    '<details><summary>失败输出</summary>'
                    f'<pre>{_esc(jcase["failure_text"])}</pre></details>')
            elif not ok and (item.get("stdout_tail") or item.get("stderr_tail")):
                chunks = []
                if item.get("stdout_tail"):
                    chunks.append("stdout:\n" + str(item["stdout_tail"]))
                if item.get("stderr_tail"):
                    chunks.append("stderr:\n" + str(item["stderr_tail"]))
                reason_cells.append(
                    '<details><summary>尾部输出</summary>'
                    f'<pre>{_esc(chr(10).join(chunks))}</pre></details>')
            out.append(
                f"<tr{row_cls}>"
                f"<td>{idx}</td>"
                f"<td>{_esc(demo)}</td>"
                f"<td><code>{_esc(dir_rel)}</code></td>"
                f"<td><span class=\"{status_cls}\">{status_text}</span></td>"
                f"<td>{_esc(duration_text)}</td>"
                f"<td>{_esc(exit_code if exit_code is not None else '-')}</td>"
                f"<td>{''.join(reason_cells)}</td>"
                "</tr>"
            )
        out.append("</tbody>")
        out.append("</table>")

    if junit is not None:
        suite = junit.get("suite") or {}
        out.append("<h2>JUnit 摘要</h2>")
        out.append(
            '<p class="meta">'
            f"name: {_esc(suite.get('name', '-'))} · "
            f"tests: {_esc(suite.get('tests', len(junit['cases'])))} · "
            f"failures: {_esc(suite.get('failures', '-'))} · "
            f"errors: {_esc(suite.get('errors', '-'))} · "
            f"time: {_esc(suite.get('time', '-'))}"
            "</p>"
        )
        failed_cases = [c for c in junit["cases"] if c.get("failure_message")]
        if failed_cases:
            out.append("<ul>")
            for c in failed_cases:
                out.append(
                    f"<li><code>{_esc(c['classname'])}</code> / "
                    f"{_esc(c['name'])}: {_esc(c['failure_message'])}</li>"
                )
            out.append("</ul>")
        else:
            out.append('<p class="meta">JUnit 无失败用例</p>')

    out.extend(["</body>", "</html>", ""])
    return "\n".join(out)


def _demo_key(item: dict, idx: int) -> str:
    demo = item.get("demo")
    if isinstance(demo, str) and demo.strip():
        return demo
    dir_rel = item.get("dir")
    if isinstance(dir_rel, str) and dir_rel.strip():
        return dir_rel
    return f"#{idx}"


def _index_results(results: list[dict]) -> dict[str, dict]:
    indexed: dict[str, dict] = {}
    for idx, item in enumerate(results):
        key = _demo_key(item, idx)
        if key in indexed:
            base = key
            n = 2
            while f"{base}#{n}" in indexed:
                n += 1
            key = f"{base}#{n}"
        indexed[key] = item
    return indexed


def compare_smokes(before: dict, after: dict) -> dict:
    """对比两次 smoke 汇总，返回 demo.report.compare/v1 数据对象。"""
    b_results = parse_smoke(before)
    a_results = parse_smoke(after)
    b_stats = summarize(b_results)
    a_stats = summarize(a_results)
    b_map = _index_results(b_results)
    a_map = _index_results(a_results)

    new_failures: list[str] = []
    fixed: list[str] = []
    added: list[str] = []
    removed: list[str] = []
    for key in a_map:
        if key not in b_map:
            added.append(key)
            continue
        was_ok = b_map[key].get("ok") is True
        now_ok = a_map[key].get("ok") is True
        if was_ok and not now_ok:
            new_failures.append(key)
        elif not was_ok and now_ok:
            fixed.append(key)
    for key in b_map:
        if key not in a_map:
            removed.append(key)

    delta = {
        "total": a_stats["total"] - b_stats["total"],
        "passed": a_stats["passed"] - b_stats["passed"],
        "failed": a_stats["failed"] - b_stats["failed"],
    }
    return {
        "schema": COMPARE_SCHEMA,
        "before": b_stats,
        "after": a_stats,
        "delta": delta,
        "new_failures": new_failures,
        "fixed": fixed,
        "added": added,
        "removed": removed,
        "has_regression": bool(new_failures),
    }


def _md_cell(value) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = " ".join(text.split("\n"))
    return text.replace("|", "\\|")


def _render_compare_md(diff: dict) -> str:
    lines = [
        "# Demo 报告对比",
        "",
        f"schema: {diff['schema']}",
        "",
        "| 指标 | before | after | 变化 |",
        "| --- | ---: | ---: | ---: |",
    ]
    labels = (("total", "总数"), ("passed", "通过"), ("failed", "失败"))
    for field, label in labels:
        b_val = diff["before"][field]
        a_val = diff["after"][field]
        d_val = diff["delta"][field]
        sign = "+" if d_val > 0 else ""
        lines.append(f"| {label} | {b_val} | {a_val} | {sign}{d_val} |")
    lines.append("")
    if diff["has_regression"]:
        lines.append(f"结论：发现 {len(diff['new_failures'])} 个新增失败")
    else:
        lines.append("结论：无新增失败")
    lines.append("")

    def section(title: str, items: list[str], empty: str) -> None:
        lines.append(f"## {title}（{len(items)}）")
        lines.append("")
        if items:
            for item in items:
                lines.append(f"- {_md_cell(item)}")
        else:
            lines.append(empty)
        lines.append("")

    section("新增失败", diff["new_failures"], "无")
    section("修复", diff["fixed"], "无")
    section("新增 demo", diff["added"], "无")
    section("移除 demo", diff["removed"], "无")
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"


def _render_compare_html(diff: dict) -> str:
    out = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        "<head>",
        '<meta charset="utf-8">',
        "<title>Demo 报告对比</title>",
        f"<style>{_STYLE}</style>",
        "</head>",
        "<body>",
        "<h1>Demo 报告对比</h1>",
        f'<p class="meta">schema: {_esc(diff["schema"])}</p>',
        '<div class="stats">',
    ]
    b = diff["before"]
    a = diff["after"]
    d = diff["delta"]
    out.append(
        f'<div class="stat" data-stat="before-total"><b>{_esc(b["total"])}</b>before 总数</div>'
        f'<div class="stat" data-stat="after-total"><b>{_esc(a["total"])}</b>after 总数</div>'
    )
    out.append("</div>")

    out.append("<table>")
    out.append("<thead><tr><th>指标</th><th>before</th><th>after</th><th>变化</th></tr></thead>")
    out.append("<tbody>")
    for field, label in (("total", "总数"), ("passed", "通过"), ("failed", "失败")):
        delta = d[field]
        sign = "+" if delta > 0 else ""
        out.append(
            f"<tr><td>{label}</td><td>{_esc(b[field])}</td><td>{_esc(a[field])}</td>"
            f"<td>{sign}{_esc(delta)}</td></tr>"
        )
    out.append("</tbody>")
    out.append("</table>")

    if diff["has_regression"]:
        out.append(
            f'<p class="bad" data-result="regression">发现 '
            f'{len(diff["new_failures"])} 个新增失败</p>'
        )
    else:
        out.append('<p class="ok" data-result="clean">无新增失败</p>')

    for title, field, empty in (
        ("新增失败", "new_failures", "无"),
        ("修复", "fixed", "无"),
        ("新增 demo", "added", "无"),
        ("移除 demo", "removed", "无"),
    ):
        items = diff[field]
        out.append(f"<h2>{title}（{len(items)}）</h2>")
        if items:
            out.append("<ul>")
            for item in items:
                out.append(f"<li>{_esc(item)}</li>")
            out.append("</ul>")
        else:
            out.append(f'<p class="meta">{empty}</p>')

    out.extend(["</body>", "</html>", ""])
    return "\n".join(out)


def render_compare(diff: dict, fmt: str = "md") -> str:
    if fmt == "html":
        return _render_compare_html(diff)
    if fmt == "md":
        return _render_compare_md(diff)
    raise ValueError(f"不支持的输出格式：{fmt}")


def build_compare_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="demo_report.py compare",
        description="对比两次 Demo 冒烟结果，输出回归与修复",
    )
    p.add_argument("--before", required=True, help="变更前 smoke 汇总 JSON")
    p.add_argument("--after", required=True, help="变更后 smoke 汇总 JSON")
    p.add_argument("--format", choices=("md", "html"), default="md",
                   help="输出格式：md（默认）或 html")
    p.add_argument("--out", default="", help="输出文件（缺省打印到 stdout）")
    p.add_argument("--json", action="store_true",
                   help='stdout 输出 {"schema":"demo.report.compare/v1",...} JSON')
    return p


def run_compare(argv: list[str]) -> int:
    try:
        args = build_compare_parser().parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return code
    try:
        before = load_smoke(args.before)
        after = load_smoke(args.after)
        diff = compare_smokes(before, after)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    try:
        rendered = render_compare(diff, args.format)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    out_path = Path(args.out).expanduser() if args.out else None
    if out_path is not None:
        try:
            if out_path.parent and str(out_path.parent) not in ("", "."):
                out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(rendered)
        except OSError as exc:
            print(f"错误：写对比报告失败：{exc}", file=sys.stderr)
            return 2

    payload = {
        "schema": COMPARE_SCHEMA,
        "format": args.format,
        "out": str(out_path) if out_path is not None else None,
        "before": diff["before"],
        "after": diff["after"],
        "delta": diff["delta"],
        "new_failures": diff["new_failures"],
        "fixed": diff["fixed"],
        "added": diff["added"],
        "removed": diff["removed"],
        "has_regression": diff["has_regression"],
    }
    if args.json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    elif out_path is not None:
        print(f"[demo_report] compare new_failures={len(diff['new_failures'])} "
              f"fixed={len(diff['fixed'])} added={len(diff['added'])} "
              f"removed={len(diff['removed'])} out={out_path}")
    else:
        sys.stdout.write(rendered)
    sys.stdout.flush()
    return 0


def load_smoke(path: str | Path) -> dict:
    """读取 smoke 汇总 JSON；缺失 / 不可读 / 坏 JSON / 非对象 → ValueError。"""
    p = Path(path).expanduser()
    if not p.is_file():
        raise ValueError(f"smoke 文件不存在：{p}")
    try:
        raw = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"smoke 文件读取失败：{p}：{exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"smoke 不是合法 JSON：{p}：{exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"smoke JSON 顶层必须是对象：{p}")
    return data


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Demo 冒烟结果 HTML 汇总报告（离线单文件）")
    p.add_argument("--smoke", required=True, help="smoke 汇总 JSON 文件路径")
    p.add_argument("--junit-xml", default="", help="可选 JUnit XML 文件路径")
    p.add_argument("--out", required=True, help="HTML 报告输出文件")
    p.add_argument("--json", action="store_true",
                   help='stdout 输出 {"schema":"demo.report/v1",...} JSON')
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    argv_list = list(sys.argv[1:] if argv is None else argv)
    if argv_list and argv_list[0] == "compare":
        return run_compare(argv_list[1:])
    try:
        args = build_parser().parse_args(argv_list)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return code
    try:
        smoke = load_smoke(args.smoke)
        results = parse_smoke(smoke)
        junit = load_junit(args.junit_xml) if args.junit_xml else None
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    report_html = render_report(smoke, junit=junit,
                                smoke_name=Path(args.smoke).name)
    out_path = Path(args.out).expanduser()
    try:
        if out_path.parent and str(out_path.parent) not in ("", "."):
            out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_html, encoding="utf-8")
    except OSError as exc:
        print(f"错误：写报告失败：{exc}", file=sys.stderr)
        return 2

    stats = summarize(results)
    payload = {
        "schema": SCHEMA,
        "out": str(out_path),
        "total": stats["total"],
        "passed": stats["passed"],
        "failed": stats["failed"],
    }
    if args.json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    else:
        print(f"[demo_report] total={stats['total']} passed={stats['passed']} "
              f"failed={stats['failed']} out={out_path}")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())