# -*- coding: utf-8 -*-
"""T-0942 门禁：原生性能基准脚本、SLO 阈值表与报告字段。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(ROOT, "scripts", "ci", "benchmark_native.py")
DOC = os.path.join(ROOT, "docs", "native_benchmark_report.md")

spec = importlib.util.spec_from_file_location("benchmark_native", SCRIPT)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def test_benchmark_threshold_table_matches_contract():
    data = bench.thresholds()
    slo = data["slo"]
    assert slo["cold_start_ms"]["op"] == "<" and slo["cold_start_ms"]["value"] == 1000
    assert slo["ttfb_ms"]["op"] == "<=" and slo["ttfb_ms"]["ref"] == "python_ttfb_ms"
    assert slo["concurrency"]["op"] == ">=" and slo["concurrency"]["value"] == 200
    assert slo["idle_rss_mb"]["op"] == "<=" and slo["idle_rss_mb"]["value"] == 30
    assert slo["e2e_ms"]["op"] == "<=" and slo["e2e_ms"]["ref"] == "nuitka_e2e_ms"
    for f in ("label", "cold_start_ms", "idle_rss_mb", "ttfb_ms", "concurrency",
              "e2e_ms", "artifact_present"):
        assert f in data["report_fields"]


def test_benchmark_evaluate_marks_missing_as_skip_and_checks_slo():
    full_pass = bench.evaluate({
        "cold_start_ms": 500, "ttfb_ms": 10, "python_ttfb_ms": 20,
        "concurrency": 250, "idle_rss_mb": 20, "e2e_ms": 100, "nuitka_e2e_ms": 120,
    })
    assert full_pass["overall"] == "pass"
    assert all(v == "pass" for v in full_pass["details"].values())
    failed = bench.evaluate({
        "cold_start_ms": 1500, "ttfb_ms": 30, "python_ttfb_ms": 20,
        "concurrency": 100, "idle_rss_mb": 64, "e2e_ms": 200, "nuitka_e2e_ms": 120,
    })
    assert failed["overall"] == "fail"
    assert failed["details"]["cold_start_ms"] == "fail"
    assert failed["details"]["concurrency"] == "fail"
    empty = bench.evaluate({})
    assert empty["overall"] == "fail" or all(v == "skip" for v in empty["details"].values())


def test_benchmark_script_cli_thresholds_and_no_artifact_skip():
    proc = subprocess.run([sys.executable, SCRIPT, "--thresholds"],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["slo"]["cold_start_ms"]["value"] == 1000
    proc = subprocess.run([sys.executable, SCRIPT],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["status"] == "no_artifact_skipped"


def test_benchmark_script_runs_minimal_cpython_probe():
    proc = subprocess.run(
        [sys.executable, SCRIPT, "--bench-command", f'"{sys.executable}" -c "pass"', "--label", "cpython"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    assert data["label"] == "cpython"
    assert data["returncode"] == 0
    assert isinstance(data["cold_start_ms"], (int, float)) and data["cold_start_ms"] >= 0
    assert data["evaluation"]["details"]["concurrency"] == "skip"


def test_benchmark_report_doc_fields_and_honest_skip():
    doc = open(DOC, encoding="utf-8").read()
    for token in ("cold_start_ms", "< 1000", "ttfb_ms", "CPython", "concurrency",
                  ">= 200", "idle_rss_mb", "<= 30", "e2e_ms", "Nuitka", "8.2MB",
                  "artifact_present", "skipped", "blocked", "no_artifact_skipped",
                  "不伪报", "benchmark_native.py"):
        assert token in doc, f"基准报告缺少要素：{token}"