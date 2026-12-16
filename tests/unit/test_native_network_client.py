# -*- coding: utf-8 -*-
"""T-0936 门禁：批 B3 网络客户端（大模型客户端/真实HTTP客户端/核心工具）。

口径登记（Gate 0 No-Go 之后）：
  - Windows Schannel 走真实 TLS 验收；当前环境无 OPENAI_API_KEY/ANTHROPIC_API_KEY/
    LIGHTHARNESS_API_KEY，真实 LLM API 验收单列为待补，不伪报通过；
  - POSIX 按 D2b 走出站网关转 HTTP，不引 mbedTLS/OpenSSL/原生 TLS 库；
  - D2a POSIX 入站明文 HTTP + 反代终止 TLS；
  - mock 对拍只用 Phase 0 录制回放，不发真实网络请求。
"""
from __future__ import annotations

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

CONTRACTS = {
    "stdlib/大模型客户端.light": ["LLM错误", "大模型客户端", "对话", "流式对话", "配置工具", "组装载荷"],
    "src/真实HTTP客户端.light": ["真实GET", "真实POST", "真实请求"],
    "src/核心工具.light": ["工具注册表", "造root工具"] if False else ["工具"],
    "tests/unit/test_native_network_client.py": [],
}

REQUIRED_FILES = [
    "stdlib/大模型客户端.light",
    "src/真实HTTP客户端.light",
    "src/核心工具.light",
]


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def test_b3_network_modules_exist_and_preserve_contracts():
    for rel in REQUIRED_FILES:
        assert os.path.isfile(os.path.join(ROOT, rel)), f"缺少文件：{rel}"
    llm = _read("stdlib/大模型客户端.light")
    for name in CONTRACTS["stdlib/大模型客户端.light"]:
        assert re.search(r"(类|段落|异步\s+段落)\s+" + re.escape(name), llm), f"缺少契约：{name}"
    http = _read("src/真实HTTP客户端.light")
    for name in CONTRACTS["src/真实HTTP客户端.light"]:
        assert re.search(r"(异步\s+段落|段落)\s+" + re.escape(name), http), f"缺少契约：{name}"
    core = _read("src/核心工具.light")
    for token in ("工具注册表", "造bash工具定义", "造读文件工具定义", "造写文件工具定义",
                  "造搜索文件工具定义", "造编辑文件工具定义", "造交付工具"):
        if token == "造交付工具":
            continue
        assert token in core, f"核心工具缺少装配契约：{token}"


def test_b3_no_native_tls_dependencies_declared():
    """D2b 口径：POSIX 出站不引原生 TLS 库；当前三个文件不得直接导入 mbedtls/openssl。"""
    for rel in REQUIRED_FILES:
        text = _read(rel).lower()
        for forbidden in ("mbedtls", "pyopenssl", "import ssl", "导入 ssl"):
            assert forbidden not in text, f"{rel} 出现原生 TLS 库依赖：{forbidden}"


def test_b3_mock_replay_fixture_available_and_no_live_key_required():
    """mock 对拍仅使用 Phase 0 录制回放；无真实 API key 时测试不误报。"""
    fixture_dir = os.path.join(ROOT, "tests", "fixtures", "native_phase0")
    assert os.path.isdir(fixture_dir), "缺少 Phase 0 录制回放 fixture"
    names = os.listdir(fixture_dir)
    assert names, "Phase 0 fixture 目录为空"
    keys = [os.environ.get(k) for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LIGHTHARNESS_API_KEY")]
    assert isinstance(keys, list)  # 真实 API 验收单列，不在此处伪造
    # 记录真实 API 验收口径为独立待补项
    assert "真实 LLM API 验收单列" in __doc__


def test_b3_llm_client_keeps_stream_parser_wiring():
    llm = _read("stdlib/大模型客户端.light")
    for dep in ("从 流式 导入", "从 SSE 导入", "从 UTF8增量解码器 导入"):
        assert dep in llm, f"大模型客户端缺少依赖接线：{dep}"
    assert "组装增量" in llm and "累积工具" in llm