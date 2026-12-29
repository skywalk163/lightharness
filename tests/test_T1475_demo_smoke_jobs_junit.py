# -*- coding: utf-8 -*-
"""T-1475 验收：demo_smoke.py --all 并行 --jobs 与 --junit-xml。"""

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
    (d / "expected.txt").write_text(expected + "\n", encoding="utf-8")
    return d


def _make_three(base: Path) -> None:
    _make_demo(base, "alpha", "alpha-demo", [PY, "-c", "print('DEMO_OK')"])
    _make_demo(base, "beta", "beta-demo",
               [PY, "-c", "print('FAIL_OUT <bad>&\"'); import sys; sys.exit(4)"])
    _make_demo(base, "gamma", "gamma-demo", [PY, "-c", "print('DEMO_OK')"])


def _projection(data: dict) -> list[tuple]:
    return [
        (r["dir"], r["demo"], r["ok"], r["reason"], r["exit_code"])
        for r in data["results"]
    ]


def test_parallel_results_match_serial_and_order(tmp_path: Path):
    _make_three(tmp_path)
    serial = run_cli("--all", "--root", tmp_path, "--json")
    parallel = run_cli("--all", "--root", tmp_path, "--json", "--jobs", "2")
    assert serial.returncode == 1 and parallel.returncode == 1
    sdata = json.loads(serial.stdout)
    pdata = json.loads(parallel.stdout)
    for data in (sdata, pdata):
        assert data["schema"] == "demo.smoke.all/v1"
        assert (data["ok"], data["total"], data["passed"], data["failed"]) == (
            False, 3, 2, 1)
        assert [r["dir"] for r in data["results"]] == ["alpha", "beta", "gamma"]
    assert _projection(sdata) == _projection(pdata)
    beta = pdata["results"][1]
    assert beta["reason"] == "exit_code" and beta["exit_code"] == 4
    assert "FAIL_OUT" in beta["stdout_tail"]


def test_junit_xml_structure_and_json_stdout(tmp_path: Path):
    root = tmp_path / "scan"
    root.mkdir()
    _make_demo(root, "alpha", "alpha-demo", [PY, "-c", "print('DEMO_OK')"])
    _make_demo(root, "beta", "beta-demo",
               [PY, "-c", "print('FAIL_OUT <bad>&\"'); import sys; sys.exit(4)"])
    _make_demo(root, "gamma", "gamma-demo", [PY, "-c", "print('DEMO_OK')"])
    xml_path = tmp_path / "reports" / "junit.xml"
    out_path = tmp_path / "summary.json"
    proc = run_cli("--all", "--root", root, "--json", "--jobs", "2",
                   "--junit-xml", xml_path, "--out", out_path)
    assert proc.returncode == 1
    assert proc.stdout.count("\n") == 1  # --json stdout 仍只有纯 JSON
    data = json.loads(proc.stdout)
    assert data == json.loads(out_path.read_text(encoding="utf-8"))
    assert (data["total"], data["passed"], data["failed"]) == (3, 2, 1)

    raw = xml_path.read_text(encoding="utf-8")
    assert raw.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    tree = ET.parse(xml_path)
    xml_root = tree.getroot()
    assert xml_root.tag == "testsuites"
    suites = xml_root.findall("testsuite")
    assert len(suites) == 1
    suite = suites[0]
    assert suite.get("name") == "demo-smoke"
    assert suite.get("tests") == "3"
    assert suite.get("failures") == "1"
    assert suite.get("errors") == "0"
    assert float(suite.get("time")) >= 0
    cases = suite.findall("testcase")
    assert len(cases) == 3
    assert [c.get("classname") for c in cases] == ["alpha", "beta", "gamma"]
    assert [c.get("name") for c in cases] == [
        "alpha-demo", "beta-demo", "gamma-demo"]
    failures = [c for c in cases if c.find("failure") is not None]
    assert len(failures) == 1
    failed = failures[0]
    assert failed.get("classname") == "beta"
    failure = failed.find("failure")
    assert failure.get("message") == "exit_code"
    assert "FAIL_OUT <bad>&\"" in (failure.text or "")
    assert "&lt;bad&gt;" in raw


def test_junit_all_success_failures_zero(tmp_path: Path):
    root = tmp_path / "ok"
    root.mkdir()
    _make_demo(root, "one", "one-demo", [PY, "-c", "print('DEMO_OK')"])
    _make_demo(root, "two", "two-demo", [PY, "-c", "print('DEMO_OK')"])
    xml_path = tmp_path / "junit.xml"
    proc = run_cli("--all", "--root", root, "--json", "--jobs", "2",
                   "--junit-xml", xml_path)
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert (data["ok"], data["total"], data["passed"], data["failed"]) == (
        True, 2, 2, 0)
    suite = ET.parse(xml_path).getroot().find("testsuite")
    assert suite.get("tests") == "2" and suite.get("failures") == "0"
    assert suite.findall("testcase") and not suite.findall(".//failure")


def test_jobs_zero_rejected(tmp_path: Path):
    root = tmp_path / "empty"
    root.mkdir()
    for jobs in ("0", "-1"):
        proc = run_cli("--all", "--root", root, "--jobs", jobs)
        assert proc.returncode != 0
        assert "--jobs" in proc.stderr


def test_single_demo_unchanged(tmp_path: Path):
    demo = _make_demo(tmp_path, "solo", "solo-demo",
                      [PY, "-c", "print('DEMO_OK')"])
    proc = run_cli(demo, "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True and data["reason"] == "ok"
    assert data["demo"] == "solo-demo"
    assert "dir" not in data
