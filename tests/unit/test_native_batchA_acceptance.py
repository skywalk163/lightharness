# -*- coding: utf-8 -*-
"""T-1071 门禁：批 A 逐文件原生编译验收报告 ↔ 实测 JSON 一致性。

本文件不再锁死任何「通过数 / 失败数」的历史数字（T-0932 的 11/30、112 处残留都已过期）：
只锁定「报告 = JSON = 清单」三者对账。任何一次复跑后数字变了也不会把测试改红，
数字自身矛盾（漏文件 / 重复 / 计数不符 / 报告与 JSON 打架）才会红。

覆盖：
  1. JSON 出自 `tools/native_batchA_recompile.py`，当前清单全部批 A 文件全覆盖、无遗漏、无重复、计数自洽；
  2. 每条记录字段完整（OK 有产物字节数，FAIL 有异常类型 + 首错摘要 + 归类）；
  3. 残留扫描字段存在，且与按 T-0930 §3.2 口径现场重算的结果一致；
  4. `docs/native_batchA_acceptance.md` 的逐文件状态表与 JSON 逐行一致，计数与残留总数一致，
     并保留「历史（T-0932：11/30）」小节；
  5. 编译入口在本机可用时抽一个批 A 文件真编译（仅工具链缺失才 skip，核心断言永不 skip）。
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
RESULT = os.path.join(ROOT, "tests", "fixtures", "native_phase0", "batchA_recompile_latest.json")
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
TOOLS = os.path.join(ROOT, "tools")
for p in (NATIVE_STUBS, TOOLS):
    if p not in sys.path:
        sys.path.insert(0, p)

import native_batchA_recompile as nb  # noqa: E402

KEY_FIELDS = ("path", "status", "residue")
ROW_RE = re.compile(
    r"^\|\s*(\d+)\s*\|\s*`([^`]+)`\s*\|\s*(通过|失败)\s*\|(.*)\|\s*([^|]*)\|\s*(\d+)\s*\|\s*$"
)


def _inventory_paths():
    with open(INVENTORY, encoding="utf-8") as f:
        inv = json.load(f)
    return [x["path"] for x in inv["files"] if x.get("batch") == "批A"]


def _result():
    assert os.path.isfile(RESULT), f"缺少实测结果 JSON：{RESULT}（先跑 tools/native_batchA_recompile.py）"
    with open(RESULT, encoding="utf-8") as f:
        return json.load(f)


def _doc():
    assert os.path.isfile(DOC), f"缺少验收报告：{DOC}"
    with open(DOC, encoding="utf-8") as f:
        return f.read()


def test_result_json_covers_all_batch_a_files_exactly_once():
    data = _result()
    expected = _inventory_paths()
    assert expected, "inventory 批 A 文件列表为空"
    files = data["files"]
    paths = [e["path"] for e in files]
    dup = sorted({p for p in paths if paths.count(p) > 1})
    assert not dup, f"结果 JSON 存在重复文件：{dup}"
    assert set(paths) == set(expected), (
        f"文件集合不一致：缺 {sorted(set(expected) - set(paths))}；多 {sorted(set(paths) - set(expected))}"
    )
    assert paths == expected, "结果 JSON 应保持 inventory 的批 A 顺序，便于逐行对账"


def test_result_json_counts_and_entry_fields_are_self_consistent():
    data = _result()
    files = data["files"]
    counts = data["counts"]
    ok = [e for e in files if e["status"] == "OK"]
    fail = [e for e in files if e["status"] == "FAIL"]
    assert counts["total"] == len(files) == len(_inventory_paths())
    assert counts["ok"] == len(ok), f"计数与逐文件状态不符：ok={counts['ok']} 实际 {len(ok)}"
    assert counts["fail"] == len(fail), f"计数与逐文件状态不符：fail={counts['fail']} 实际 {len(fail)}"
    assert counts["ok"] + counts["fail"] + counts.get("skipped", 0) == counts["total"]
    for e in files:
        for k in KEY_FIELDS:
            assert k in e, f"记录缺少字段 {k}：{e}"
        assert e["status"] in ("OK", "FAIL"), f"非法状态：{e}"
        assert isinstance(e["residue"], int) and e["residue"] >= 0
        if e["status"] == "OK":
            assert isinstance(e.get("bytes"), int) and e["bytes"] > 0, f"OK 记录缺少产物字节数：{e}"
        else:
            assert e.get("error_type"), f"FAIL 记录缺少异常类型：{e}"
            assert e.get("error"), f"FAIL 记录缺少首错摘要：{e}"
            assert e.get("category") in ("缺内建", "缺门面", "语法不兼容", "其他"), f"未归类：{e}"
    base = data["baseline"]
    for k in ("lightharness_commit", "light_commit", "platform", "python"):
        assert base.get(k), f"基线缺少 {k}"
    assert "compile_native_light" in data["compile_entry"]
    assert "compile_native_light" in _doc()


def test_residue_scan_matches_fresh_recompute():
    data = _result()
    assert data["residue_rule"] == nb.RESIDUE_PATTERN.pattern, (
        "JSON 里的残留扫描正则必须与脚本当前口径一致（改口径请重跑脚本）"
    )
    fresh = {e["path"]: len(nb.scan_residue(e["path"])) for e in data["files"]}
    recorded = {e["path"]: e["residue"] for e in data["files"]}
    diff = {k: (recorded[k], fresh[k]) for k in recorded if recorded[k] != fresh.get(k)}
    assert recorded == fresh, f"残留命中数与现场重算不一致：{diff}"
    assert data["residue_total"] == sum(fresh.values()), "残留总数应等于逐文件之和"


def test_doc_table_matches_result_json_line_by_line():
    data = _result()
    rows = [ROW_RE.match(line) for line in _doc().splitlines()]
    rows = [m for m in rows if m]
    files = data["files"]
    total = len(_inventory_paths())
    assert len(rows) == len(files) == total, f"报告逐文件表应 {total} 行，实际 {len(rows)}"
    for idx, (m, entry) in enumerate(zip(rows, files), 1):
        no, path, status, detail, category, residue = m.groups()
        assert int(no) == idx, f"表行序号错位：{no} != {idx}"
        assert path == entry["path"], f"第 {idx} 行文件不符：报告 {path} / JSON {entry['path']}"
        want = "通过" if entry["status"] == "OK" else "失败"
        assert status == want, f"{path} 状态不符：报告 {status} / JSON {entry['status']}"
        assert int(residue) == entry["residue"], f"{path} 残留数不符：{residue} / {entry['residue']}"
        if entry["status"] == "OK":
            assert f"{entry['bytes']} bytes" in detail, f"{path} 报告缺产物字节数：{detail}"
        else:
            assert entry["error_type"] in detail, f"{path} 报告缺异常类型：{detail}"
            assert category.strip() == entry["category"], f"{path} 归类不符：{category} / {entry['category']}"


def test_doc_counts_residue_and_history_are_consistent():
    data = _result()
    doc = _doc()
    c = data["counts"]
    total = c["total"]
    assert f"通过 {c['ok']}/{total}" in doc, f"报告未写实测通过数 {c['ok']}/{total}"
    assert f"失败 {c['fail']}/{total}" in doc, f"报告未写实测失败数 {c['fail']}/{total}"
    assert f"{data['residue_total']} 处" in doc, f"报告未写残留命中数 {data['residue_total']} 处"
    for h in ("新基线", "逐文件原生编译结果表", "失败原因 Top 清单",
              "属性式残留扫描", "历史（T-0932：11/30）", "复现与验证"):
        assert h in doc, f"报告缺少章节：{h}"
    # 沿革不得丢失，且必须标明是旧数值而非当前结论
    assert "11/30" in doc and "112" in doc and "旧" in doc
    if c["ok"] < total:
        assert f"{total}/{total} 仍未达成" in doc, f"通过数不足 {total} 时报告必须显式写明未达成，不得伪报"
    assert "native_batchA_recompile.py" in doc
    assert "darwin" in doc or "Windows 平台本次未真跑" in doc


def test_compile_entry_still_works_on_a_batch_a_file(tmp_path):
    from dual_track import compile_native_light, light_merge_stdlib, native_leg_paths

    if not light_merge_stdlib():
        pytest.skip("light-merge/stdlib 不存在，无法原生编译（本机未配 light 编译器）")
    src = os.path.join(ROOT, "src", "权限.light")
    assert os.path.isfile(src), f"缺少源文件：{src}"
    produced = compile_native_light(
        src, str(tmp_path / "权限.exe"), search_paths=native_leg_paths(include_gate0=False),
        optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0