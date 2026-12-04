# -*- coding: utf-8 -*-
"""T-0627：两份文档的护栏。

文档的用处是"下轮别再各修各的"，所以这里钉死三件事：
1) 对标清单必须点名 dsh 的四处路径 + 每条差距都有卡号（含后续卡），不许留白；
2) 五症状验收必须逐条给「复现/期望/证据/测试名」，且"已修复"必须带测试名或提交号；
3) 判定为部分/本期不修的，必须写明原因与后续卡号。
"""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DSH = os.path.join(ROOT, "docs", "webui-对标dsh.md")
ACC = os.path.join(ROOT, "docs", "webui-五症状验收.md")

SYMPTOMS = ["30 秒", "停止", "插入的 prompt", "切到别的会话", "借鉴"]


def _read(path):
    assert os.path.exists(path), "缺文档: " + path
    return open(path, encoding="utf-8").read()


def test_对标文档_覆盖dsh五处做法与卡号():
    doc = _read(DSH)
    # dsh 侧必须写**相对 harness 仓的路径**（不许写本机绝对路径）
    for rel in (
        "packages/client/ui-chat/src/client/model/steering-history.ts",
        "apps/web/tests/steering.e2e.ts",
        "apps/web/tests/interrupted-turn.e2e.ts",
    ):
        assert rel in doc, "对标文档缺 dsh 路径: " + rel
    for token in ("agent/inbox/spliced", "user/message"):
        assert token in doc, "对标文档缺事件溯源口径: " + token
    assert "/home/skywalk" not in doc, "dsh 路径必须是相对 harness 仓的相对路径，不许写本机绝对路径"
    # 五个主题小节
    for title in ("两级 inbox", "QueueDock", "事件溯源", "中断", "两阶段"):
        assert title in doc, "对标文档缺小节: " + title
    # 每条差距都要有卡号：已修的 T-0621..T-0626/T-0631，未修的 T-0634/T-0635
    #   （T-0628..T-0630 号段已被 macOS / LightPrism 卡占用，文档里只保留"原计划号"说明，不作后续卡）
    for card in ("T-0621", "T-0622", "T-0623", "T-0624", "T-0625", "T-0626",
                 "T-0631", "T-0634", "T-0635"):
        assert card in doc, "对标文档缺卡号: " + card
    # 差不能留白：不许只写"有差距"三个字
    assert doc.count("差距") >= 5, "每个主题都要写清差距，不是一句总结"


def test_五症状文档_逐条四要素与证据():
    doc = _read(ACC)
    for kw in SYMPTOMS:
        assert kw in doc, "验收文档缺用户原话关键词: " + kw
    # 每条症状都要有四要素
    for kw in ("复现步骤", "期望", "实测证据", "对应测试"):
        assert doc.count(kw) >= 5, "五条症状每条都要有「%s」" % kw
    # 证据必须指到真正的落盘文件，且测试名必须是真的文件
    assert "reports/webui-smoke-" in doc, "证据必须指向 reports/ 下的真机日志"
    named = set(m.rstrip("，。、）)") for m in re.findall(r"tests/test_[^\s`，。]+\.py", doc))
    assert named, "文档里没有点名任何测试文件"
    for rel in named:
        assert os.path.exists(os.path.join(ROOT, rel)), "文档点名的测试文件不存在: " + rel
    # "已修复"必须带提交号
    commits = re.findall(r"\b[0-9a-f]{7}\b", doc)
    assert len(commits) >= 5, "五条症状的修复都要带提交号（T-0621..T-0626）"
    for sha in commits:
        assert re.fullmatch(r"[0-9a-f]{7}", sha)


def test_未通过的必须写原因与后续卡():
    doc = _read(ACC)
    assert "⚠️" in doc, "症状 3 的缺口必须显式标成部分通过"
    # 缺口说明要落在同一节里：定位症状 3 小节，断言闭环卡号与遗留卡号都在
    idx = doc.index("## 症状 3")
    nxt = doc.index("## 症状 4")
    section = doc[idx:nxt]
    assert "T-0631" in section, "症状 3 的消息层闭环必须挂 T-0631"
    assert "原因" in section, "症状 3 必须写清本期不修的原因"
    assert "消息层" in section, "症状 3 的缺口要说清是哪一层（消息层）"
    assert "steer_in_session_store" in section, "缺口要有可复核的字段依据"


def test_回归矩阵_基线与现状都有数():
    doc = _read(ACC)
    idx = doc.index("## 回归矩阵")
    section = doc[idx:]
    assert "be62854" in section, "回归矩阵必须点名基线提交"
    assert re.search(r"14 红", section), "基线红数要写实（14 红）"
    assert re.search(r"10 红", section), "现状红数要写实（10 红）"
    assert "node --check" in section, "缺 node --check 一行"
    assert "45 passed" in section, "缺 T-0621..T-0626 自己的测试结论"
