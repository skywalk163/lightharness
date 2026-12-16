# -*- coding: utf-8 -*-
"""T-0940 门禁二：原生编译 + 执行最小全链路冒烟。

真实调用光明编译器生成原生 EXE 并执行，验证：
  - 原生腿 search_paths 隔离可用；
  - 编译产物存在、可执行、退出码 0；
  - 输出文本符合预期（纯 Light 最小程序）。
"""
from __future__ import annotations

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402


def _write_hello(tmp_path):
    src = tmp_path / "native_smoke_hello.light"
    src.write_text('打印("native-smoke-ok")\n', encoding="utf-8", newline="\n")
    return src


def test_native_compile_and_run_minimal_light_program(tmp_path):
    if not dt.light_merge_stdlib():
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    src = _write_hello(tmp_path)
    exe = tmp_path / "native_smoke_hello.exe"
    produced = dt.compile_native_light(
        str(src), str(exe),
        search_paths=dt.native_leg_paths(include_gate0=True),
        optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0
    run = dt.run_native(str(produced), timeout=30)
    assert run.returncode == 0, f"stdout={run.stdout!r} stderr={run.stderr!r}"
    assert "native-smoke-ok" in (run.stdout or "")


def test_native_compile_is_deterministic_for_same_source(tmp_path):
    if not dt.light_merge_stdlib():
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    src = _write_hello(tmp_path)
    paths = dt.native_leg_paths(include_gate0=True)
    a = dt.compile_native_light(str(src), str(tmp_path / "a.exe"), search_paths=paths, optimize_level=0)
    b = dt.compile_native_light(str(src), str(tmp_path / "b.exe"), search_paths=paths, optimize_level=0)
    assert os.path.isfile(a) and os.path.isfile(b)
    ra = dt.run_native(a, timeout=30)
    rb = dt.run_native(b, timeout=30)
    assert ra.returncode == rb.returncode == 0
    assert "native-smoke-ok" in ra.stdout and ra.stdout == rb.stdout


def test_mock_llm_replay_contract_from_phase0_fixtures():
    fixture_dir = os.path.join(ROOT, "tests", "fixtures", "native_phase0")
    assert os.path.isdir(fixture_dir)
    assert os.listdir(fixture_dir), "Phase 0 mock 回放 fixture 为空"