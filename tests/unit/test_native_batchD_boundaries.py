# -*- coding: utf-8 -*-
"""T-0937 门禁：批 D 边界验证文档与 0 桩验证维度自检。"""
from __future__ import annotations

import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DOC = os.path.join(ROOT, "docs", "native_batchD_verification.md")


def _doc():
    assert os.path.isfile(DOC), DOC
    with open(DOC, encoding="utf-8") as f:
        return f.read()


def test_batchD_doc_covers_six_verification_dimensions_and_batches():
    doc = _doc()
    for dim in ("接口同形", "降级行为", "开关", "审计字段", "能力清单", "health"):
        assert dim in doc, f"缺少验证维度：{dim}"
    for batch in ("批 A", "批 B1", "批 B2", "批 B3", "批 C"):
        assert batch in doc, f"缺少批次：{batch}"
    # 分批判定表覆盖五个批次且每行有列
    rows = [ln for ln in doc.splitlines() if ln.startswith("| 批 ")]
    assert len(rows) == 5, f"分批判定表应有 5 行，实际 {len(rows)}"
    for r in rows:
        cols = [c.strip() for c in r.strip().strip("|").split("|")]
        assert len(cols) == 9, r
        assert all(cols), f"判定表存在空列：{r}"


def test_batchD_doc_records_honest_status_not_fake_green():
    doc = _doc()
    assert "11/30 通过，19/30 阻塞" in doc
    assert "部分通过" in doc
    assert "契约在，原生阻断未解除" in doc
    assert "真实 API key 未设置" in doc
    assert "待 T-0938 打包与总入口接线" in doc
    for status in ("blocked", "pending"):
        assert status in doc
    assert "不得" in doc and "伪报" in doc
    assert "0 桩" in doc and "legacy_stub" in doc


def test_batchD_doc_records_policy_decisions_and_audit_fields():
    doc = _doc()
    for term in ("D1 路线 B", "Nuitka", "D2a", "D2b", "Schannel",
                 "mbedTLS", "OpenSSL", "asyncio",
                 "--unsafe-allow-tools", "时间", "工具", "降级原因", "是否人工确认",
                 "GET /api/health", "OPENAI_API_KEY", "LIGHTHARNESS_API_KEY"):
        assert term in doc, f"缺少口径/证据要素：{term}"


def test_batchD_doc_evidence_paths_exist():
    for rel in (
        "docs/原生编译_门面适配规范.md",
        "tests/fixtures/native_phase0/inventory_55.json",
        "native_stubs/gate0/最小复现_类内生成.light",
        "tests/unit/test_native_batchD_boundaries.py",
    ):
        assert os.path.exists(os.path.join(ROOT, rel)), f"引用的证据路径不存在：{rel}"