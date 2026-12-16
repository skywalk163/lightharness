# -*- coding: utf-8 -*-
"""T-0941 门禁：D3 安全降级策略、审计字段与密钥脱敏。"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REDACT = os.path.join(ROOT, "scripts", "ci", "check_log_redaction.py")
DOC = os.path.join(ROOT, "docs", "native_phase4_diagnostics.md")


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def test_d3_permission_source_declares_default_deny_and_audit_fields():
    src = _read("src/权限.light")
    for token in ("HARNESS_NATIVE_DEGRADED", "--unsafe-allow-tools", "HARNESS_UNSAFE_ALLOW_TOOLS",
                  "只读放行", "默认拒绝", "是只读工具名", "是危险工具名",
                  "降级分类", "写降级审计", "degraded_audit.jsonl"):
        assert token in src, f"src/权限.light 缺少 D3 要素：{token}"
    for field in ('"时间"', '"工具"', '"降级原因"', '"是否人工确认"'):
        assert field in src, f"审计记录缺少字段：{field}"
    assert "分类拒绝" in src and "分类放行" in src


def test_degradation_stub_capabilities_and_health_contract():
    stub = _read("native_stubs/降级能力.light")
    for token in ("能力清单()", "启动能力清单()", "健康响应()", "健康响应JSON()",
                  "默认拒绝", "--unsafe-allow-tools", "deny_unless_unsafe_allow_tools",
                  "audit_fields", "时间", "工具", "降级原因", "是否人工确认"):
        assert token in stub, f"降级能力桩缺少契约：{token}"


def test_no_hardcoded_real_keys_in_business_sources():
    """业务源码中不得出现真实形态 API key（占位符/文档示例除外）。"""
    key_patterns = [
        re.compile(r"sk-(?!ant-)[A-Za-z0-9_-]{24,}"),
        re.compile(r"sk-ant-[A-Za-z0-9_-]{24,}"),
        re.compile(r"ghp_[A-Za-z0-9]{24,}"),
    ]
    offenders = []
    for sub in ("src", "stdlib"):
        root = os.path.join(ROOT, sub)
        if not os.path.isdir(root):
            continue
        for name in os.listdir(root):
            if not name.endswith(".light"):
                continue
            text = open(os.path.join(root, name), encoding="utf-8", errors="replace").read()
            for pat in key_patterns:
                if pat.search(text):
                    offenders.append(f"{sub}/{name}")
    assert not offenders, f"业务源码疑似硬编码密钥：{offenders}"


def test_redaction_script_self_test_and_diag_doc_pending_section():
    proc = subprocess.run([sys.executable, REDACT, "--self-test"],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0 and proc.stdout.strip() == "OK", proc.stdout + proc.stderr
    doc = _read("docs/native_phase4_diagnostics.md")
    for token in ("D3", "deny_unless_unsafe_allow_tools", "真实 API 发布验收口径", "pending",
                  "mock 对拍只使用 Phase 0", "test_native_security_gate.py"):
        assert token in doc, f"诊断文档缺少要素：{token}"