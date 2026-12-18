# -*- coding: utf-8 -*-
"""T-0932 门禁：批 A 收口验收报告与编译清单自检。

当前基线如实记录“未通过（11/30 通过，19 阻塞）”，测试锁定：
  - 报告覆盖 inventory 中全部批 A 30 文件且无遗漏/重复；
  - 状态与阻塞证据、属性式残留、抽检清单、遗留问题字段完整；
  - 可复现编译入口在已知通过文件上真实可用（`src/权限.light`）；
  - 与 T-0931 子卡清单、T-0930 规范交叉引用一致。
"""
from __future__ import annotations

import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DOC = os.path.join(ROOT, "docs", "native_batchA_acceptance.md")
INVENTORY = os.path.join(ROOT, "tests", "fixtures", "native_phase0", "inventory_55.json")
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)


def _batch_a():
    with open(INVENTORY, encoding="utf-8") as f:
        inv = json.load(f)
    return [x["path"] for x in inv["files"] if x.get("batch") == "批A"]


def _doc():
    assert os.path.isfile(DOC), f"缺少验收文档：{DOC}"
    with open(DOC, encoding="utf-8") as f:
        return f.read()


def test_acceptance_report_covers_all_batch_a_files_with_status_and_evidence():
    doc = _doc()
    expected = _batch_a()
    assert len(expected) == 30
    for rel in expected:
        assert f"`{rel}`" in doc, f"报告缺少批 A 文件：{rel}"
    # 30 行结果表：每行序号 + 文件 + 通过/失败
    rows = [ln for ln in doc.splitlines() if re.match(r"^\|\s*\d+\s+\|\s*`[^`]+`\s*\|", ln)]
    assert len(rows) == 30, f"结果表行数应为 30，实际 {len(rows)}"
    passed = sum("| 通过 |" in r for r in rows)
    failed = sum("| 失败 |" in r for r in rows)
    assert passed + failed == 30
    assert doc.count("11/30") >= 1 and "19" in doc
    assert "尚未通过" in doc, "当前未满足 DoD 时必须如实记录未通过，不得伪报通过"
    assert "112" in doc and "属性式残留" in doc
    for h in ("逐文件原生编译结果表", "门面规范一致性抽检", "两腿对拍抽检",
              "遗留问题与最小复现", "子卡完成状态表"):
        assert h in doc, f"报告缺少章节：{h}"
    for token in ("未发布", "未执行", "不静默改大批业务文件", "T-0931", "T-0930"):
        assert token in doc, f"报告缺少口径说明：{token}"


def test_acceptance_reports_blocking_reasons_and_repro_commands():
    doc = _doc()
    for term in ("HTTP.light", "decl 0 空壳", "subprocess", "threading", "signal",
                 "随机整数", "查找子串", "最后索引", "路径护栏错误",
                 "src/权限.light", "tests/unit/test_native_batchA_acceptance.py",
                 "native_leg_paths(include_gate0=False)"):
        assert term in doc, f"报告缺少阻塞证据/复现要素：{term}"


def test_compile_helper_works_on_known_good_batch_a_file(tmp_path):
    from dual_track import compile_native_light, light_merge_stdlib, native_leg_paths

    lm = light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    src = os.path.join(ROOT, "src", "权限.light")
    out = tmp_path / "权限.exe"
    produced = compile_native_light(
        src, str(out), search_paths=native_leg_paths(include_gate0=False),
        optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0


def test_package_manifest_native_compiles_with_latest_light(tmp_path):
    """T-1037：用最新 light 原生编译器复测 `src/包清单.light`。

    历史 T-0990 使用旧副本曾报 `未定义的段落：最后索引`；T-0971 修复后
    T-1037 复测又暴露 `未定义的段落：截取到末尾`（T-1057 已修）。本用例锁定
    `src/包清单.light` 在当前 light 主线上可完整原生编译，防止旧账回流。
    """
    from dual_track import compile_native_light, light_merge_stdlib, native_leg_paths

    lm = light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    src = os.path.join(ROOT, "src", "包清单.light")
    assert os.path.isfile(src), f"缺少包清单源文件：{src}"
    out = tmp_path / "包清单.exe"
    produced = compile_native_light(
        src, str(out), search_paths=native_leg_paths(include_gate0=False),
        optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0


def test_acceptance_cross_checks_manifest_and_spec():
    manifest = os.path.join(ROOT, "tests", "unit", "test_native_batchA_cards_manifest.py")
    spec = os.path.join(ROOT, "docs", "原生编译_门面适配规范.md")
    cards_index = os.path.join(ROOT, "docs", "native_batchA_cards.md")
    for p in (manifest, spec, cards_index):
        assert os.path.isfile(p), f"缺少交叉引用文件：{p}"
    doc = _doc()
    assert "native_batchA_cards.md" in doc
    assert "原生编译_门面适配规范.md" in doc
    # 结果表每行的属性式残留列是整数，便于收口复跑对比
    for ln in doc.splitlines():
        if re.match(r"^\|\s*\d+\s+\|\s*`[^`]+`\s*\|", ln):
            cols = [c.strip() for c in ln.strip().strip("|").split("|")]
            assert len(cols) == 5, ln
            assert cols[4].isdigit(), f"属性式残留列应为整数：{ln}"