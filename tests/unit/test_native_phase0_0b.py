# -*- coding: utf-8 -*-
"""T-0925 / Phase 0b：闭包差集、分类计数、阈值判定与能力缺口。"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CI_DIR = os.path.join(ROOT, "scripts", "ci")
if CI_DIR not in sys.path:
    sys.path.insert(0, CI_DIR)

import llvm_stdlib_readiness as rdy  # noqa: E402
import native_closure_diff as ncd  # noqa: E402


def _doc_json():
    with open(os.path.join(ROOT, "docs", "native_phase0_0b.md"), encoding="utf-8") as fh:
        text = fh.read()
    for b in reversed(re.findall(r"```json\s*\n(.*?)\n```", text, re.S)):
        if '"threshold"' in b and '"closure"' in b:
            return text, json.loads(b)
    raise AssertionError("0b 报告缺少机器可读 JSON 附录")


def test_闭包计算可复现():
    _, doc = _doc_json()
    live = ncd.build(ROOT)
    c_live, c_doc = live["closure"], doc["closure"]
    for k in ("total_modules", "in_project_count", "external_facade_count",
              "must_pure_light_count", "downgrade_stub_count", "native_ok_count"):
        assert c_live[k] == c_doc[k], k
    for label in ("总入口", "运行Web服务器"):
        assert live["entries"][label]["counts"] == doc["entries"][label]["counts"]
    # 入口 A 约 120 模块；关键模块必须在闭包内
    assert live["entries"]["总入口"]["counts"]["total"] > 100
    names = {m["name"] for m in c_live["modules"]}
    for must in ("沙箱统一", "沙箱探测", "进程树", "审批", "权限", "总入口", "web服务器"):
        assert must in names, must
    assert "web服务器" in names
    assert live["threshold"] == doc["threshold"]


def test_闭包三分类计数自洽():
    _, doc = _doc_json()
    c = doc["closure"]
    assert c["total_modules"] == len(c["modules"])
    assert c["total_modules"] == c["in_project_count"] + c["external_facade_count"]
    must = c["must_pure_light"]
    down = c["downgrade_stubs"]
    native = c["native_ok"]
    assert c["must_pure_light_count"] == len(must)
    assert c["downgrade_stub_count"] == len(down)
    assert c["native_ok_count"] == len(native)
    assert c["must_pure_light_count"] + c["downgrade_stub_count"] + c["native_ok_count"] == c["total_modules"]
    for x in c["modules"]:
        assert x["category"] in ("已原生可编", "必须纯光明化", "需降级桩替入")
        if x["category"] == "需降级桩替入":
            assert x["batch"] in ("批0", "批D")
            assert x["python_imports"]
        if x["category"] == "必须纯光明化":
            assert x["python_imports"] or "其它错误" in x["basis"]
            assert x["batch"] in ("批A", "批B", "批C")
        if x["category"] == "已原生可编" and x["kind"] == "in_project":
            assert not x["python_imports"] or "0a" in x["basis"]
    down_names = {x["name"] for x in down}
    for n in ("沙箱统一", "沙箱探测", "进程树", "沙箱_bwrap", "沙箱_freebsd", "沙箱_seatbelt", "沙箱_windows"):
        assert n in down_names
    assert "路径护栏" not in down_names  # 未在闭包内也应不误分类


def test_阈值判定逻辑正确():
    def trig(must, stmt):
        return ncd.judge_threshold(must, stmt)["triggered"]
    assert trig(70, 30) is False
    assert trig(71, 0) is True
    assert trig(0, 31) is True
    assert trig(19, 0) is False
    r71 = ncd.judge_threshold(71, 0)
    assert r71["triggered"] and "必须纯光明化" in r71["reasons"][0]
    r31 = ncd.judge_threshold(0, 31)
    assert r31["triggered"] and "语句/类型" in r31["reasons"][0]
    _, doc = _doc_json()
    th = doc["threshold"]
    assert th["must_pure_light_count"] == doc["closure"]["must_pure_light_count"]
    assert th["statement_type_other_error_count"] == doc["other_errors"]["statement_type_count"]
    assert th["triggered"] is False
    assert "未触发复议" in th["verdict"]


def test_其它错误根因归类统计():
    _, doc = _doc_json()
    oe = doc["other_errors"]
    assert set(oe["by_category"]) == {"语句层", "类型层", "同名段冲突", "搜索路径", "其它"}
    assert oe["total"] == sum(oe["by_category"].values())
    assert oe["statement_type_count"] == oe["by_category"]["语句层"] + oe["by_category"]["类型层"]
    assert oe["statement_type_count"] <= 30
    assert set(oe["samples"]) == set(oe["by_category"])


def test_能力缺口清单():
    _, doc = _doc_json()
    gaps = doc["capability_gaps"]
    miss = {x["module"] for x in gaps["missing_facades"]}
    for n in ("ssl", "asyncio", "subprocess", "threading", "ctypes", "traceback",
              "locale", "tempfile", "shutil", "signal", "queue", "math", "datetime",
              "codecs", "urllib.parse", "urllib.request"):
        assert n in miss, n
    # 已有门面不得误报缺失
    for n in ("os", "sys", "time", "re", "socket", "selectors", "errno", "inspect"):
        assert n not in miss, n
    for x in gaps["missing_facades"]:
        assert x["used_by_count"] >= 1
        assert x["used_by"]
    syms = gaps["missing_builtin_runtime_symbols"]
    assert any(x["symbol"] == "路径护栏错误" and "路径护栏" in x["seen_in"] for x in syms)


def test_重估与批次建议覆盖五批():
    _, doc = _doc_json()
    re_ = doc["reestimate"]
    bc = re_["batch_counts"]
    assert set(bc) == {"批0", "批A", "批B", "批C", "批D"}
    assert sum(bc.values()) == 55
    assert all(v > 0 for v in bc.values())
    ss = re_["suggested_sessions"]
    assert ss["合计"] == sum(ss[k] for k in ("批0", "批A", "批B", "批C", "批D"))
    assert ss["批B"] == 3
    assert "批A" in re_["critical_path_note"]


def test_报告明确写出四项结论():
    text, doc = _doc_json()
    c = doc["closure"]
    th = doc["threshold"]
    assert "闭包模块总数 = %d" % c["total_modules"] in text
    assert "必须纯光明化 = %d" % c["must_pure_light_count"] in text
    assert "需降级桩替入闭包 = %d" % c["downgrade_stub_count"] in text
    assert "语句层 / 类型层类失败 = %d 处" % doc["other_errors"]["statement_type_count"] in text
    assert "未触发复议" in text
    assert "关键路径重估结论" in text
    assert th["triggered"] is False