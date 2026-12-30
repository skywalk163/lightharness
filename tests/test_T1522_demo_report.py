# -*- coding: utf-8 -*-
"""T-1522 验收：scripts/demo_report.py（smoke 汇总 JSON → 单文件离线 HTML 报告）。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "scripts" / "demo_report.py"
SMOKE = ROOT / "scripts" / "demo_smoke.py"
PY = sys.executable
TAG_ATTR_RE = re.compile(r"<[a-zA-Z][^>]*\s(?:href|src)\s*=", re.IGNORECASE)


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_env(), timeout=120,
    )


def _run_report(*args) -> subprocess.CompletedProcess:
    return run_cli(REPORT, *args)


def _make_demo(base: Path, rel: str, name: str, smoke, *,
               timeout_s: float = 10, expected: str = "DEMO_OK") -> Path:
    d = base / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "demo.json").write_text(json.dumps({
        "name": name,
        "description": f"{name} 测试用演示件",
        "cmd": [PY, "-c", "print('CMD_OK')"],
        "smoke": smoke,
        "timeout_s": timeout_s,
    }, ensure_ascii=False), encoding="utf-8")
    if expected:
        (d / "expected.txt").write_text(expected + "\n", encoding="utf-8")
    return d


def _write_smoke(tmp_path: Path, results: list[dict], **extra) -> Path:
    data = {
        "schema": "demo.smoke.all/v1",
        "ok": all(r.get("ok") for r in results),
        "total": len(results),
        "passed": sum(1 for r in results if r.get("ok")),
        "failed": sum(1 for r in results if not r.get("ok")),
        "results": results,
    }
    data.update(extra)
    p = tmp_path / "smoke.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def _sample_results() -> list[dict]:
    return [
        {"demo": "alpha-demo", "dir": "alpha", "ok": True, "exit_code": 0,
         "duration_ms": 120, "reason": "ok", "command": ["x"],
         "stdout_tail": "DEMO_OK", "stderr_tail": ""},
        {"demo": "beta-demo", "dir": "beta", "ok": False, "exit_code": 4,
         "duration_ms": 1500, "reason": "exit_code", "command": ["x"],
         "stdout_tail": "FAIL_OUT", "stderr_tail": "boom"},
    ]


def test_render_html_contains_stats_rows_duration_reason(tmp_path: Path):
    smoke = _write_smoke(tmp_path, _sample_results(),
                         durations={"total_s": 1.62, "demos": {"alpha": 0.12, "beta": 1.5}})
    out = tmp_path / "reports" / "demo-report.html"
    proc = _run_report("--smoke", smoke, "--out", out)
    assert proc.returncode == 0, proc.stderr
    html = out.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>")
    # 总数 / 通过 / 失败
    assert 'data-stat="total"><b>2</b>' in html
    assert 'data-stat="passed"><b>1</b>' in html
    assert 'data-stat="failed"><b>1</b>' in html
    # 逐 demo 行、耗时、退出码、失败原因
    assert "alpha-demo" in html and "beta-demo" in html
    assert "0.120s" in html and "1.500s" in html
    assert "总耗时: 1.620s" in html
    assert "exit_code" in html
    assert '<span class="bad">failed</span>' in html
    assert '<span class="ok">ok</span>' in html
    # 单文件离线：内联样式、无外链 / 无脚本 / 无图片外链
    assert "<style>" in html
    assert not re.search(r"<script", html, re.IGNORECASE)
    assert "<link" not in html
    assert not TAG_ATTR_RE.search(html)
    assert "http://" not in html and "https://" not in html


def test_html_escapes_injection(tmp_path: Path):
    results = [{
        "demo": "<script>alert(1)</script>",
        "dir": 'd"/<b>',
        "ok": False,
        "exit_code": 3,
        "duration_ms": 10,
        "reason": 'exit_code <img src=x onerror="alert(1)">',
        "command": ["x"],
        "stdout_tail": '<iframe src="javascript:alert(2)"></iframe>',
        "stderr_tail": "",
    }]
    smoke = _write_smoke(tmp_path, results)
    out = tmp_path / "r.html"
    proc = _run_report("--smoke", smoke, "--out", out)
    assert proc.returncode == 0, proc.stderr
    html = out.read_text(encoding="utf-8")
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in html
    assert '<img src=x' not in html
    assert "&lt;iframe" in html
    assert "<iframe" not in html
    assert "javascript:alert" in html  # 仅作为转义文本出现，不构成链接/脚本
    assert not TAG_ATTR_RE.search(html)


def test_json_output_and_file_written(tmp_path: Path):
    smoke = _write_smoke(tmp_path, _sample_results())
    out = tmp_path / "out" / "report.html"
    proc = _run_report("--smoke", smoke, "--out", out, "--json")
    assert proc.returncode == 0, proc.stderr
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload == {
        "schema": "demo.report/v1",
        "out": str(out),
        "total": 2,
        "passed": 1,
        "failed": 1,
    }
    assert out.is_file() and "Demo 冒烟报告" in out.read_text(encoding="utf-8")


def test_missing_smoke_file_and_bad_json_exit_2(tmp_path: Path):
    out = tmp_path / "r.html"
    proc = _run_report("--smoke", tmp_path / "nope.json", "--out", out)
    assert proc.returncode == 2
    assert proc.stderr.strip()
    assert not out.exists()

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    proc = _run_report("--smoke", bad, "--out", out)
    assert proc.returncode == 2
    assert proc.stderr.strip()

    not_obj = tmp_path / "list.json"
    not_obj.write_text("[1, 2, 3]", encoding="utf-8")
    proc = _run_report("--smoke", not_obj, "--out", out)
    assert proc.returncode == 2
    assert proc.stderr.strip()

    wrong_shape = tmp_path / "shape.json"
    wrong_shape.write_text('{"schema": "demo.smoke.all/v1"}', encoding="utf-8")
    proc = _run_report("--smoke", wrong_shape, "--out", out)
    assert proc.returncode == 2
    assert proc.stderr.strip()


def test_missing_required_args_exit_2(tmp_path: Path):
    proc = _run_report("--out", tmp_path / "r.html")
    assert proc.returncode == 2
    smoke = _write_smoke(tmp_path, _sample_results())
    proc = _run_report("--smoke", smoke)
    assert proc.returncode == 2


def test_smoke_real_pipeline_with_junit(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "alpha", "alpha-demo", [PY, "-c", "print('DEMO_OK')"])
    _make_demo(root, "beta", "beta-demo",
               [PY, "-c", "print('FAIL_OUT <bad>&\"'); import sys; sys.exit(4)"])
    smoke_json = tmp_path / "summary.json"
    junit_xml = tmp_path / "junit.xml"
    proc = run_cli(SMOKE, "--all", "--root", root, "--json", "--out", smoke_json,
                   "--junit-xml", junit_xml)
    assert proc.returncode == 1  # 有失败 demo

    out = tmp_path / "report.html"
    proc = _run_report("--smoke", smoke_json, "--junit-xml", junit_xml,
                       "--out", out, "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert (payload["total"], payload["passed"], payload["failed"]) == (2, 1, 1)
    html = out.read_text(encoding="utf-8")
    assert "JUnit 摘要" in html
    assert "JUnit failure: exit_code" in html
    assert "失败输出" in html
    assert "FAIL_OUT &lt;bad&gt;&amp;&quot;" in html
    assert "<bad>" not in html
    assert not TAG_ATTR_RE.search(html)
    assert not re.search(r"<script", html, re.IGNORECASE)

    # 坏 JUnit / 缺失 JUnit → exit 2
    bad_xml = tmp_path / "bad.xml"
    bad_xml.write_text("<testsuites><broken", encoding="utf-8")
    proc = _run_report("--smoke", smoke_json, "--junit-xml", bad_xml, "--out", out)
    assert proc.returncode == 2 and proc.stderr.strip()
    proc = _run_report("--smoke", smoke_json, "--junit-xml",
                       tmp_path / "missing.xml", "--out", out)
    assert proc.returncode == 2 and proc.stderr.strip()


def test_empty_results_and_single_demo_shape(tmp_path: Path):
    empty = _write_smoke(tmp_path, [], filter="nomatch", filtered_out=2,
                         filter_no_match=True)
    out = tmp_path / "empty.html"
    proc = _run_report("--smoke", empty, "--out", out, "--json")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["total"] == 0
    html = out.read_text(encoding="utf-8")
    assert "没有 demo 结果" in html
    assert "filter: nomatch" in html

    single = tmp_path / "single.json"
    single.write_text(json.dumps({
        "demo": "solo", "command": ["x"], "ok": True, "exit_code": 0,
        "duration_ms": 50, "reason": "ok", "stdout_tail": "", "stderr_tail": "",
    }, ensure_ascii=False), encoding="utf-8")
    out2 = tmp_path / "solo.html"
    proc = _run_report("--smoke", single, "--out", out2, "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert (payload["total"], payload["passed"], payload["failed"]) == (1, 1, 0)
    assert "solo" in out2.read_text(encoding="utf-8")