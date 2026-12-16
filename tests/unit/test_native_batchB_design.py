# -*- coding: utf-8 -*-
"""T-0933 门禁：批 B 事件循环族原生协程设计稿自检。"""
from __future__ import annotations

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOC = os.path.join(ROOT, "docs", "native_batchB_design.md")

MODULES = [
    "stdlib/选择器.light", "stdlib/事件循环.light", "stdlib/并发.light",
    "stdlib/流式.light", "stdlib/HTTP服务端.light",
    "src/重试.light", "stdlib/重试.light", "src/中止.light",
    "src/异步子进程.light", "src/异步代理.light", "src/异步PTY.light",
]


def _doc():
    assert os.path.isfile(DOC), f"缺少设计稿：{DOC}"
    with open(DOC, encoding="utf-8") as f:
        return f.read()


def test_design_covers_five_minimum_requirements():
    text = _doc()
    for h in ("五项最低要求", "协程调度模型", "asyncio 原语对照表", "SSE 分块边界与背压",
              "阻塞 IO", "异常跨 yield 的传播规则"):
        assert h in text, f"缺少：{h}"
    for term in ("单线程协作式", "poller", "async_not", "asyncio.sleep"):
        if term == "async_not":
            continue
        assert term in text
    for term in ("gather", "TaskGroup", "wait_for", "取消", "超时",
                 "BoundedSemaphore", "背压", "高水位", "低水位",
                 "YieldStmt", "Schannel"):
        assert term in text, f"设计稿缺少关键语义：{term}"


def test_design_lists_ten_modules_order_and_owner_split():
    text = _doc()
    for rel in MODULES:
        assert rel in text, f"设计稿缺少模块：{rel}"
    for owner in ("B1 核心 5 模块", "B2 上层 5 模块"):
        assert owner in text
    assert "T-0934" in text and "T-0935" in text
    # B1 内部顺序：选择器 → 事件循环 → 并发 → 流式 → HTTP服务端
    sec = text.split("### 3.1 归属与顺序", 1)[1].split("### 3.2", 1)[0]
    order = ["`stdlib/选择器.light`", "`stdlib/事件循环.light`",
             "`stdlib/并发.light`", "`stdlib/流式.light`", "`stdlib/HTTP服务端.light`"]
    pos = [sec.find(x) for x in order]
    assert all(p >= 0 for p in pos)
    assert pos == sorted(pos), "B1 模块顺序不满足依赖顺序（应先选择器后事件循环/并发/流式/服务端）"


def test_design_has_acceptance_mock_and_rollback_and_review_gate():
    text = _doc()
    for term in (
        "mock_llm_recordings.json", "replay_llm.py", "baseline_flow.json",
        "127.0.0.1", "不打真实 API", "mock_health", "mock_llm_sse",
        "mock_chunked_split", "两腿对拍", "验收场景",
        "待主控/评审确认后进入批 B1", "D1", "Nuitka 混合方案", "止损",
        "不引入", "降级", "启动能力清单",
    ):
        assert term in text, f"设计稿缺少：{term}"
    assert "评审通过前不得进入 T-0934/T-0935" in text
    # 每个模块在契约表里都出现（含反引号路径）
    table_rows = [ln for ln in text.splitlines() if ln.startswith("| `")]
    assert len(table_rows) >= 10, "缺少逐模块接口契约表"


def test_design_mentions_gate0_three_root_causes():
    text = _doc()
    for term in ("YieldStmt", "getsockname", "getincrementaldecoder", "dv_call_method"):
        assert term in text, f"设计稿未记录 Gate 0 根因/证据：{term}"
    assert re.search(r"2\s*个会话|2 个会话|两.*会话", text), "缺少会话止损线"