# -*- coding: utf-8 -*-
"""T-1580 验收：scripts/demo_report.py compare --before/--after。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "scripts" / "demo_report.py"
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


def _write_smoke(path: Path, results: list[dict]) -> Path:
    data = {
        "schema": "demo.smoke.all/v1",
        "ok": all(r.get("ok") for r in results),
        "total": len(results),
        "passed": sum(1 for r in results if r.get("ok")),
        "failed": sum(1 for r in results if not r.get("ok")),
        "results": results,
    }
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def _before_results() -> list[dict]:
    return [
        {"demo": "keep-ok", "dir": "keep_ok", "ok": True, "reason": "ok"},
        {"demo": "regressed", "dir": "regressed", "ok": True, "reason": "ok"},
        {"demo": "will-fix", "dir": "will_fix", "ok": False, "reason": "exit_code"},
        {"demo": "gone", "dir": "gone", "ok": True, "reason": "ok"},
    ]


def _after_results() -> list[dict]:
    return [
        {"demo": "keep-ok", "dir": "keep_ok", "ok": True, "reason": "ok"},
        {"demo": "regressed", "dir": "regressed", "ok": False, "reason": "exit_code"},
        {"demo": "will-fix", "dir": "will_fix", "ok": True, "reason": "ok"},
        {"demo": "brand-new", "dir": "brand_new", "ok": True, "reason": "ok"},
    ]


def test_compare_default_md_stdout(tmp_path: Path):
    before = _write_smoke(tmp_path / "before.json", _before_results())
    after = _write_smoke(tmp_path / "after.json", _after_results())
    proc = run_cli(REPORT, "compare", "--before", before, "--after", after)
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout
    assert "# Demo 报告对比" in out
    assert "schema: demo.report.compare/v1" in out
    # 总数变化：before 4/3/1 → after 4/3/1
    assert "| 总数 | 4 | 4 | 0 |" in out
    assert "| 通过 | 3 | 3 | 0 |" in out
    assert "| 失败 | 1 | 1 | 0 |" in out
    # 新增失败 / 修复 / 新增 / 移除
    assert "## 新增失败（1）" in out and "- regressed" in out
    assert "## 修复（1）" in out and "- will-fix" in out
    assert "## 新增 demo（1）" in out and "- brand-new" in out
    assert "## 移除 demo（1）" in out and "- gone" in out
    assert "发现 1 个新增失败" in out


def test_compare_json_payload_and_out_file(tmp_path: Path):
    before = _write_smoke(tmp_path / "before.json", _before_results())
    after = _write_smoke(tmp_path / "after.json", _after_results())
    out = tmp_path / "nested" / "diff.md"
    proc = run_cli(REPORT, "compare", "--before", before, "--after", after,
                   "--out", out, "--json")
    assert proc.returncode == 0, proc.stderr
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["schema"] == "demo.report.compare/v1"
    assert payload["before"] == {"total": 4, "passed": 3, "failed": 1}
    assert payload["after"] == {"total": 4, "passed": 3, "failed": 1}
    assert payload["delta"] == {"total": 0, "passed": 0, "failed": 0}
    assert payload["new_failures"] == ["regressed"]
    assert payload["fixed"] == ["will-fix"]
    assert payload["added"] == ["brand-new"]
    assert payload["removed"] == ["gone"]
    assert payload["has_regression"] is True
    assert payload["out"] == str(out)
    text = out.read_bytes().decode("utf-8")
    assert "\r\n" not in text
    assert "Demo 报告对比" in text and "- regressed" in text


def test_compare_no_regression_and_empty_sections(tmp_path: Path):
    results = [{"demo": "stable", "dir": "stable", "ok": True, "reason": "ok"}]
    before = _write_smoke(tmp_path / "b.json", results)
    after = _write_smoke(tmp_path / "a.json", results)
    proc = run_cli(REPORT, "compare", "--before", before, "--after", after, "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout.strip())
    assert payload["new_failures"] == []
    assert payload["fixed"] == []
    assert payload["added"] == []
    assert payload["removed"] == []
    assert payload["delta"] == {"total": 0, "passed": 0, "failed": 0}
    assert payload["has_regression"] is False
    proc_md = run_cli(REPORT, "compare", "--before", before, "--after", after)
    assert proc_md.returncode == 0
    assert "无新增失败" in proc_md.stdout
    assert "## 新增失败（0）" in proc_md.stdout


def test_compare_detects_failure_from_new_demo(tmp_path: Path):
    before = _write_smoke(tmp_path / "b.json", [
        {"demo": "ok1", "dir": "ok1", "ok": True}])
    after = _write_smoke(tmp_path / "a.json", [
        {"demo": "ok1", "dir": "ok1", "ok": True},
        {"demo": "new-bad", "dir": "new_bad", "ok": False}])
    proc = run_cli(REPORT, "compare", "--before", before, "--after", after, "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout.strip())
    # 新增 demo 本身失败不算「新增失败」（新增失败指原有 demo 由 ok 变失败）
    assert payload["new_failures"] == []
    assert payload["added"] == ["new-bad"]
    assert payload["delta"] == {"total": 1, "passed": 0, "failed": 1}


def test_compare_html_offline_and_escaped(tmp_path: Path):
    before = _write_smoke(tmp_path / "b.json", [
        {"demo": 'bad|<script>alert(1)</script>', "dir": "x", "ok": True},
        {"demo": "<img src=x onerror=1>", "dir": "y", "ok": True},
    ])
    after = _write_smoke(tmp_path / "a.json", [
        {"demo": 'bad|<script>alert(1)</script>', "dir": "x", "ok": False,
         "reason": "https://evil.example/a"},
        {"demo": "<img src=x onerror=1>", "dir": "y", "ok": False},
    ])
    out = tmp_path / "diff.html"
    proc = run_cli(REPORT, "compare", "--before", before, "--after", after,
                   "--format", "html", "--out", out)
    assert proc.returncode == 0, proc.stderr
    html = out.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>")
    assert "<style>" in html
    assert not re.search(r"<script", html, re.IGNORECASE)
    assert "<link" not in html
    assert not TAG_ATTR_RE.search(html)
    assert "http://" not in html and "https://" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;img src=x onerror=1&gt;" in html
    assert "新增失败（2）" in html
    assert "发现 2 个新增失败" in html


def test_compare_md_escapes_pipes_and_newlines(tmp_path: Path):
    before = _write_smoke(tmp_path / "b.json", [
        {"demo": "a|b", "dir": "x", "ok": True},
        {"demo": "line1\nline2", "dir": "y", "ok": True},
    ])
    after = _write_smoke(tmp_path / "a.json", [
        {"demo": "a|b", "dir": "x", "ok": False},
        {"demo": "line1\nline2", "dir": "y", "ok": False},
    ])
    proc = run_cli(REPORT, "compare", "--before", before, "--after", after)
    assert proc.returncode == 0, proc.stderr
    assert r"- a\|b" in proc.stdout
    assert "- line1 line2" in proc.stdout
    assert "新增失败（2）" in proc.stdout


def test_compare_single_result_shape_supported(tmp_path: Path):
    before = tmp_path / "b.json"
    after = tmp_path / "a.json"
    before.write_text(json.dumps({"demo": "solo", "ok": True}), encoding="utf-8")
    after.write_text(json.dumps({"demo": "solo", "ok": False}), encoding="utf-8")
    proc = run_cli(REPORT, "compare", "--before", before, "--after", after, "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout.strip())
    assert payload["new_failures"] == ["solo"]


def test_compare_bad_inputs_exit_2(tmp_path: Path):
    good = _write_smoke(tmp_path / "good.json", _before_results())
    out = tmp_path / "out.md"
    # 缺文件
    proc = run_cli(REPORT, "compare", "--before", tmp_path / "nope.json",
                   "--after", good)
    assert proc.returncode == 2 and proc.stderr.strip()
    # 坏 JSON
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    proc = run_cli(REPORT, "compare", "--before", good, "--after", bad)
    assert proc.returncode == 2 and proc.stderr.strip()
    # 顶层不是对象
    arr = tmp_path / "arr.json"
    arr.write_text("[1,2]", encoding="utf-8")
    proc = run_cli(REPORT, "compare", "--before", good, "--after", arr)
    assert proc.returncode == 2 and proc.stderr.strip()
    # 形态不对
    shape = tmp_path / "shape.json"
    shape.write_text('{"schema":"demo.smoke.all/v1"}', encoding="utf-8")
    proc = run_cli(REPORT, "compare", "--before", good, "--after", shape)
    assert proc.returncode == 2 and proc.stderr.strip()
    # 缺必填参数 / 非法 format
    proc = run_cli(REPORT, "compare", "--after", good)
    assert proc.returncode == 2
    proc = run_cli(REPORT, "compare", "--before", good, "--after", good,
                   "--format", "xml", "--out", out)
    assert proc.returncode == 2
    assert not out.exists()


def test_legacy_report_cli_still_works(tmp_path: Path):
    smoke = _write_smoke(tmp_path / "smoke.json", _before_results())
    out = tmp_path / "report.html"
    proc = run_cli(REPORT, "--smoke", smoke, "--out", out, "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout.strip())
    assert payload["schema"] == "demo.report/v1"
    assert payload["total"] == 4
    assert out.is_file()