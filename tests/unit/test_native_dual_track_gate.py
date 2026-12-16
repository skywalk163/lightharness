# -*- coding: utf-8 -*-
"""T-0940 门禁一：双轨隔离与两腿对拍门禁。

红线：
  - src 腿解析路径绝不包含 `native_stubs`；
  - 原生腿解析路径以 `native_stubs` 前置，可按需加 Gate0 桩；
  - 业务 `.light`（src/stdlib）不得导入 native_stubs；
  - CI 必须执行本门禁与原生 smoke 门禁，且不得把缺失编译器伪装成 skip 绿灯。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402


def test_src_leg_paths_never_include_native_stubs():
    paths = dt.src_leg_paths()
    assert paths
    for p in paths:
        assert "native_stubs" not in p.replace("\\", "/"), f"src 腿混入桩路径：{p}"


def test_native_leg_paths_put_native_stubs_first_and_gate0_optional():
    base = dt.native_leg_paths(include_gate0=False)
    assert os.path.normpath(base[0]) == os.path.normpath(os.path.join(ROOT, "native_stubs"))
    assert not any("gate0" in p for p in base)
    with_gate0 = dt.native_leg_paths(include_gate0=True)
    assert any(p.replace("\\", "/").endswith("native_stubs/gate0") for p in with_gate0)


def test_business_light_sources_do_not_import_native_stubs():
    offenders = []
    for sub in ("src", "stdlib"):
        root = os.path.join(ROOT, sub)
        if not os.path.isdir(root):
            continue
        for name in os.listdir(root):
            if not name.endswith(".light"):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            for line in text.splitlines():
                stripped = line.strip()
                if stripped.startswith(("导入 ", "从 ")) and "native_stubs" in stripped:
                    offenders.append(f"{os.path.join(sub, name)}: {stripped}")
    assert not offenders, f"业务源码依赖测试桩，违反双轨隔离：{offenders}"


def test_dual_track_diff_api_is_available_for_import_resolution_snapshots():
    for fn in ("dual_track_maps", "dual_track_diff", "collect_import_resolution", "read_imports"):
        assert callable(getattr(dt, fn, None)), f"dual_track 缺少门禁接口：{fn}"
    imports = dt.read_imports(os.path.join(ROOT, "src", "权限.light"))
    assert isinstance(imports, (list, tuple, set))


def test_ci_workflow_integrates_native_gates_and_docs_exist():
    ci = open(os.path.join(ROOT, ".github", "workflows", "ci.yml"), encoding="utf-8").read()
    for token in (
        "test_native_dual_track_gate.py",
        "test_native_native_smoke.py",
        "test_native_crash_diagnostics.py",
        "test_native_security_gate.py",
        "scripts/ci/check_log_redaction.py",
    ):
        assert token in ci, f"CI 未接入原生门禁：{token}"
    docs = open(os.path.join(ROOT, "docs", "native_phase4_gates.md"), encoding="utf-8").read()
    for token in ("双轨隔离门禁", "两腿对拍门禁", "原生 mock 全链路冒烟", "可执行性矩阵", "CI 接入"):
        assert token in docs, f"阶段四门禁文档缺少章节：{token}"


def test_touched_light_and_python_sources_use_lf():
    for rel in (
        "tests/unit/test_native_dual_track_gate.py",
        "tests/unit/test_native_native_smoke.py",
        "scripts/build_native_release.py",
        "scripts/ci/check_log_redaction.py",
    ):
        raw = open(os.path.join(ROOT, rel), "rb").read()
        assert b"\r\n" not in raw, f"{rel} 含 CRLF 行尾（应为 LF）"