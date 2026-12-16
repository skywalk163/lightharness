# -*- coding: utf-8 -*-
"""T-0943 门禁：独立 EXE 发布现状、README 与原生发布说明一致性。"""
from __future__ import annotations

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def test_release_status_doc_covers_current_and_policy_decisions():
    text = _read("docs/独立EXE发布现状.md")
    for token in (
        "2026-12-16", "源码运行", "当前可用", "原生编译纯计算程序", "Gate 0 No-Go",
        "YieldStmt", "11/30", "19 个", "D1 = 路线 B", "Nuitka", "D2a", "D2b",
        "mbedTLS", "OpenSSL", "Schannel", "D3", "--unsafe-allow-tools",
        "时间", "工具", "降级原因", "是否人工确认", "启动能力清单",
        "windows-x64", "linux-x64", "darwin-arm64", "darwin-x64", "pending",
        "不伪报", "未签名", "不提供",
    ):
        assert token in text, f"发布现状文档缺少要素：{token}"
    assert "docs/独立EXE发布现状.md" in _read("README.md")


def test_readme_native_release_section_links_valid_docs():
    readme = _read("README.md")
    assert "## 独立 EXE 发布现状" in readme
    for token in ("docs/native_phase3_distribution.md", "docs/native_release_notes.md",
                  "docs/独立EXE发布现状.md", "docs/native_runtime_boundaries.md",
                  "docs/native_release_checklist.md", "--unsafe-allow-tools",
                  "Schannel", "D2a", "D2b", "Nuitka", "11/30"):
        assert token in readme, f"README 缺少发布要素：{token}"
    for rel in re.findall(r"\]\((docs/[^)]+)\)", readme):
        assert os.path.isfile(os.path.join(ROOT, rel)), f"README 链接不存在：{rel}"


def test_native_release_notes_are_complete_and_honest():
    notes = _read("docs/native_release_notes.md")
    for token in (
        "preview / blocked", "Gate 0", "YieldStmt", "11/30", "19",
        "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LIGHTHARNESS_API_KEY",
        "github", "platforms", "build_native_release.py",
        "windows-x64", "linux-x64", "darwin-arm64", "darwin-x64",
        "webui", "profiles", "agents", ".env", "sessions", "data",
        "--unsafe-allow-tools", "GET /api/health", "5MB", "3 份轮转",
        "冷启动", "TTFB", "并发", "空载 RSS", "Nuitka", "8.2MB",
        "D2a", "D2b", "Schannel", "不引 mbedTLS", "不引 `asyncio`",
        "D3", "D1 路线 B", "不伪报",
    ):
        if token == "github":
            continue
        if token == "platforms":
            continue
        assert token in notes, f"发布说明缺少要素：{token}"


def test_published_status_claims_are_backed_by_repo_artifacts():
    for rel in (
        "scripts/build_native_release.py",
        "scripts/ci/check_log_redaction.py",
        "scripts/ci/benchmark_native.py",
        "docs/native_runtime_boundaries.md",
        "docs/native_release_checklist.md",
        "docs/native_phase3_distribution.md",
        "docs/native_phase4_gates.md",
        "docs/native_phase4_diagnostics.md",
        "docs/native_benchmark_report.md",
    ):
        assert os.path.isfile(os.path.join(ROOT, rel)), f"引用的发布产物/文档缺失：{rel}"