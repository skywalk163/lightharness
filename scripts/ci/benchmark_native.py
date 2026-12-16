#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-0942 原生性能基准脚本（CPython / Nuitka / 原生 EXE 对照）。

用法：
    python scripts/ci/benchmark_native.py --thresholds
    python scripts/ci/benchmark_native.py --bench-command "python -c pass" --label cpython
    python scripts/ci/benchmark_native.py --bench-command <exe> --label native --json

SLO 阈值：
    cold_start_ms < 1000
    ttfb_ms <= python_ttfb_ms（不劣于 CPython）
    concurrency >= 200
    idle_rss_mb <= 30
    e2e_ms <= nuitka_e2e_ms（端到端不劣于 Nuitka）
无原生产物时只校验阈值表与报告字段，不伪报测点。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

SLO = {
    "cold_start_ms": {"op": "<", "value": 1000, "note": "冷启动 < 1s"},
    "ttfb_ms": {"op": "<=", "ref": "python_ttfb_ms", "note": "TTFB 不劣于 CPython"},
    "concurrency": {"op": ">=", "value": 200, "note": "并发连接 >= 200"},
    "idle_rss_mb": {"op": "<=", "value": 30, "note": "空载 RSS <= 30MB"},
    "e2e_ms": {"op": "<=", "ref": "nuitka_e2e_ms", "note": "端到端不劣于 Nuitka"},
}

REPORT_FIELDS = [
    "label", "command", "returncode", "cold_start_ms", "idle_rss_mb",
    "ttfb_ms", "concurrency", "e2e_ms", "measured_at", "artifact_present",
]


def thresholds() -> dict:
    return {"slo": SLO, "report_fields": REPORT_FIELDS}


def _measure_rss_mb(pid: int) -> float | None:
    try:
        import psutil  # type: ignore
    except Exception:
        return None
    try:
        proc = psutil.Process(pid)
        return round(proc.memory_info().rss / (1024 * 1024), 3)
    except Exception:
        return None


def bench_command(command: str, label: str, timeout: float = 30.0) -> dict:
    """测量一次子进程冷启动；不传参启动命令作为最小冒烟。"""
    t0 = time.perf_counter()
    proc = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    rss = None
    # 短命令可能立即退出；尽力采样一次 RSS
    try:
        rss = _measure_rss_mb(proc.pid)
    except Exception:
        rss = None
    try:
        out, err = proc.communicate(timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        timed_out = True
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return {
        "label": label,
        "command": command,
        "returncode": proc.returncode,
        "timed_out": timed_out,
        "cold_start_ms": elapsed_ms,
        "idle_rss_mb": rss,
        "ttfb_ms": None,
        "concurrency": None,
        "e2e_ms": None,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "artifact_present": label != "native" or os.path.exists(command.split()[0].strip('"')),
    }


def evaluate(metrics: dict) -> dict:
    """按 SLO 阈值评估指标；缺失指标标 skip，不判通过。"""
    results = {}
    for key, rule in SLO.items():
        val = metrics.get(key)
        if val is None:
            results[key] = "skip"
            continue
        target = rule.get("value")
        if "ref" in rule:
            target = metrics.get(rule["ref"])
            if target is None:
                results[key] = "skip"
                continue
        if rule["op"] == "<":
            ok = val < target
        elif rule["op"] == "<=":
            ok = val <= target
        else:
            ok = val >= target
        results[key] = "pass" if ok else "fail"
    overall = "pass" if all(v in ("pass", "skip") for v in results.values()) and any(
        v == "pass" for v in results.values()) else "fail"
    return {"overall": overall, "details": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="lightharness 原生性能基准")
    parser.add_argument("--thresholds", action="store_true", help="输出 SLO 阈值表 JSON")
    parser.add_argument("--bench-command", default=None, help="待测命令（冷启动冒烟）")
    parser.add_argument("--label", default="cpython", help="测点标签：cpython/nuitka/native")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)
    if args.thresholds:
        print(json.dumps(thresholds(), ensure_ascii=False, indent=2))
        return 0
    if args.bench_command:
        data = bench_command(args.bench_command, args.label, timeout=args.timeout)
        data["evaluation"] = evaluate(data)
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0 if data["returncode"] == 0 and not data["timed_out"] else 1
    print(json.dumps({"slo": SLO, "status": "no_artifact_skipped",
                      "note": "无原生产物时跳过重测，仅校验阈值表与报告字段"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())