# -*- coding: utf-8 -*-
"""T-1521 验收：demo_smoke.py --all 的 --filter / --retries / --timeout。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_smoke.py"
PY = sys.executable


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_env(), timeout=120,
    )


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


def _flaky_script(marker: Path) -> list[str]:
    """首次运行失败并落标记文件，之后成功（验证重试后成功）。"""
    code = (
        "import pathlib, sys\n"
        f"m = pathlib.Path({str(marker)!r})\n"
        "if not m.exists():\n"
        "    m.write_text('1', encoding='utf-8')\n"
        "    print('FIRST_FAIL')\n"
        "    sys.exit(1)\n"
        "print('DEMO_OK')\n"
    )
    return [PY, "-c", code]


# --------------------------------------------------------------------------- #
# --filter
# --------------------------------------------------------------------------- #

def test_filter_matches_name_or_dir_and_case_insensitive(tmp_path: Path):
    _make_demo(tmp_path, "examples/alpha", "alpha-demo",
               [PY, "-c", "print('DEMO_OK')"])
    _make_demo(tmp_path, "examples/beta", "beta-demo",
               [PY, "-c", "print('DEMO_OK')"])
    _make_demo(tmp_path, "other/gamma", "gamma-demo",
               [PY, "-c", "print('DEMO_OK')"])

    # 按 demo 名过滤（大小写不敏感）
    proc = run_cli("--all", "--root", tmp_path, "--json", "--filter", "ALPHA")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert (data["total"], data["passed"], data["failed"]) == (1, 1, 0)
    assert [r["dir"] for r in data["results"]] == ["examples/alpha"]
    assert data["filter"] == "ALPHA"
    assert data["filtered_out"] == 2
    assert data["filter_no_match"] is False
    assert data["attempts"] == {"examples/alpha": 1}
    assert set(data["durations"]) == {"total_s", "demos"}
    assert list(data["durations"]["demos"]) == ["examples/alpha"]

    # 按目录过滤
    proc = run_cli("--all", "--root", tmp_path, "--json", "--filter", "other/gamma")
    data = json.loads(proc.stdout)
    assert [r["dir"] for r in data["results"]] == ["other/gamma"]
    assert data["filtered_out"] == 2


def test_filter_no_match_is_ok_total_zero(tmp_path: Path):
    _make_demo(tmp_path, "alpha", "alpha-demo", [PY, "-c", "print('DEMO_OK')"])
    proc = run_cli("--all", "--root", tmp_path, "--json", "--filter", "不存在的demo")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["schema"] == "demo.smoke.all/v1"
    assert data["ok"] is True
    assert (data["total"], data["passed"], data["failed"]) == (0, 0, 0)
    assert data["results"] == []
    assert data["filter"] == "不存在的demo"
    assert data["filtered_out"] == 1
    assert data["filter_no_match"] is True
    assert data["durations"]["total_s"] >= 0
    assert data["durations"]["demos"] == {}
    assert data["attempts"] == {}


def test_default_summary_has_no_v05_fields(tmp_path: Path):
    _make_demo(tmp_path, "alpha", "alpha-demo", [PY, "-c", "print('DEMO_OK')"])
    proc = run_cli("--all", "--root", tmp_path, "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert set(data) == {"schema", "ok", "total", "passed", "failed", "results"}
    assert "attempts" not in data["results"][0]


# --------------------------------------------------------------------------- #
# --retries
# --------------------------------------------------------------------------- #

def test_retries_recovers_flaky_demo_and_records_attempts(tmp_path: Path):
    marker = tmp_path / "state" / "marker.txt"
    marker.parent.mkdir()
    _make_demo(tmp_path, "flaky", "flaky-demo", _flaky_script(marker))
    _make_demo(tmp_path, "stable", "stable-demo", [PY, "-c", "print('DEMO_OK')"])

    # 不重试：首次失败即判失败，reason=exit_code
    proc = run_cli("--all", "--root", tmp_path, "--json")
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    flaky = next(r for r in data["results"] if r["dir"] == "flaky")
    assert flaky["ok"] is False and flaky["reason"] == "exit_code"
    assert "attempts" not in flaky

    # 重试 1 次：第二次成功，attempts=2
    marker.unlink()
    proc = run_cli("--all", "--root", tmp_path, "--json", "--retries", "1")
    assert proc.returncode == 0, proc.stdout
    data = json.loads(proc.stdout)
    assert (data["ok"], data["total"], data["passed"], data["failed"]) == (
        True, 2, 2, 0)
    assert data["attempts"] == {"flaky": 2, "stable": 1}
    flaky = next(r for r in data["results"] if r["dir"] == "flaky")
    assert flaky["ok"] is True and flaky["attempts"] == 2
    stable = next(r for r in data["results"] if r["dir"] == "stable")
    assert stable["attempts"] == 1
    assert set(data["durations"]["demos"]) == {"flaky", "stable"}
    assert all(v >= 0 for v in data["durations"]["demos"].values())


def test_retries_exhausted_still_failed_and_junit_failure(tmp_path: Path):
    counter = tmp_path / "counter.txt"
    code = (
        "import pathlib, sys\n"
        f"p = pathlib.Path({str(counter)!r})\n"
        "n = int(p.read_text()) if p.exists() else 0\n"
        "n += 1\n"
        "p.write_text(str(n))\n"
        "print('TRY', n)\n"
        "sys.exit(5)\n"
    )
    _make_demo(tmp_path, "always_bad", "always-bad-demo", [PY, "-c", code])
    xml_path = tmp_path / "junit.xml"
    proc = run_cli("--all", "--root", tmp_path, "--json", "--retries", "2",
                   "--junit-xml", xml_path)
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert (data["total"], data["passed"], data["failed"]) == (1, 0, 1)
    bad = data["results"][0]
    assert bad["ok"] is False and bad["attempts"] == 3
    assert bad["reason"] == "exit_code"
    assert data["attempts"] == {"always_bad": 3}
    assert counter.read_text() == "3"

    suite = ET.parse(xml_path).getroot().find("testsuite")
    assert suite.get("tests") == "1" and suite.get("failures") == "1"
    case = suite.find("testcase")
    assert case.get("name") == "always-bad-demo"
    failure = case.find("failure")
    assert failure is not None and failure.get("message") == "exit_code"


def test_retries_with_jobs_and_retry_success_has_no_junit_failure(tmp_path: Path):
    marker = tmp_path / "m.txt"
    _make_demo(tmp_path, "flaky", "flaky-demo", _flaky_script(marker))
    _make_demo(tmp_path, "ok1", "ok-demo-1", [PY, "-c", "print('DEMO_OK')"])
    xml_path = tmp_path / "junit.xml"
    proc = run_cli("--all", "--root", tmp_path, "--json", "--jobs", "2",
                   "--retries", "1", "--junit-xml", xml_path)
    assert proc.returncode == 0, proc.stdout
    data = json.loads(proc.stdout)
    assert [r["dir"] for r in data["results"]] == ["flaky", "ok1"]
    assert data["ok"] is True and data["attempts"] == {"flaky": 2, "ok1": 1}
    suite = ET.parse(xml_path).getroot().find("testsuite")
    assert suite.get("failures") == "0"
    assert not suite.findall(".//failure")


# --------------------------------------------------------------------------- #
# --timeout 与参数校验
# --------------------------------------------------------------------------- #

def test_timeout_marks_demo_failed_with_reason_timeout(tmp_path: Path):
    _make_demo(tmp_path, "slow", "slow-demo",
               [PY, "-u", "-c", "import time; print('start', flush=True); time.sleep(30)"],
               timeout_s=30)
    _make_demo(tmp_path, "fast", "fast-demo", [PY, "-c", "print('DEMO_OK')"])
    proc = run_cli("--all", "--root", tmp_path, "--json", "--timeout", "1")
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert (data["total"], data["passed"], data["failed"]) == (2, 1, 1)
    slow = next(r for r in data["results"] if r["dir"] == "slow")
    assert slow["ok"] is False and slow["reason"] == "timeout"
    assert slow["attempts"] == 1
    assert data["durations"]["demos"]["slow"] < 15


def test_invalid_timeout_and_retries_exit_2(tmp_path: Path):
    _make_demo(tmp_path, "ok", "ok-demo", [PY, "-c", "print('DEMO_OK')"])
    for bad_timeout in ("0", "-1"):
        proc = run_cli("--all", "--root", tmp_path, "--timeout", bad_timeout)
        assert proc.returncode == 2, proc.stderr
        assert "--timeout" in proc.stderr
    proc = run_cli("--all", "--root", tmp_path, "--retries", "-1")
    assert proc.returncode == 2
    assert "--retries" in proc.stderr
    # v0.5 选项只在 --all 批量模式有效
    demo = tmp_path / "ok"
    for opt, val in (("--filter", "ok"), ("--retries", "1"), ("--timeout", "1")):
        proc = run_cli(demo, "--json", opt, val)
        assert proc.returncode == 2
        assert opt in proc.stderr