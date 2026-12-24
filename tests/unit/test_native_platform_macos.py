# -*- coding: utf-8 -*-
"""T-1253 门禁：macOS x64/arm64 原生独立产物构建与验收记录。

仓库不提交二进制，本门禁不依赖构建机的 /tmp 产物；它校验
`docs/native_build_macos.md` 中两架构指纹、构建命令、原始冒烟输出、
已知阻断与未完成项齐全且不把失败写成通过、不把 x64 冒充 arm64。
"""
from __future__ import annotations

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DOC = os.path.join(ROOT, "docs", "native_build_macos.md")

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

EVIDENCE_BEGIN = "<!-- NATIVE_MACOS_EVIDENCE_BEGIN -->"
EVIDENCE_END = "<!-- NATIVE_MACOS_EVIDENCE_END -->"


def _doc():
    assert os.path.isfile(DOC), "缺少 docs/native_build_macos.md"
    with open(DOC, encoding="utf-8") as f:
        return f.read()


def _evidence():
    text = _doc()
    start = text.find(EVIDENCE_BEGIN)
    end = text.find(EVIDENCE_END)
    assert start != -1 and end != -1 and end > start, "缺少证据 JSON 区块标记"
    block = text[start:end]
    match = re.search(r"```json\s*(\{.*?\})\s*```", block, re.S)
    assert match, "证据区块缺少 json 代码围栏"
    return json.loads(match.group(1))


def test_macos_doc_records_toolchain_commands_and_both_arch_artifacts():
    text = _doc()
    for token in (
        "macOS 12.7.6",
        "Darwin 21.6.0",
        "x86_64",
        "Apple clang version 14.0.0",
        "clang version 15.0.7",
        "/usr/local/opt/llvm-wasm/bin/clang",
        "LIGHT_MERGE",
        "LIGHT_CLANG",
        "--platform darwin-x64",
        "--platform darwin-arm64",
        "--out-dir",
        "examples/运行Web服务器.light",
        "native-release-manifest.json",
        "secrets_bundled",
        "sessions",
        "data",
        "lightharness-darwin-x64",
        "lightharness-darwin-arm64",
        "Mach-O 64-bit executable x86_64",
        "Mach-O 64-bit executable arm64",
    ):
        assert token in text, "macOS 构建文档缺少要素：%s" % token


def test_macos_doc_records_smoke_outputs_and_known_blockers_honestly():
    text = _doc()
    for token in (
        "--help",
        "0.1.5-lh",
        "otool -L",
        "/usr/lib/libSystem.B.dylib",
        "libpython",
        "/api/health",
        "status",
        "version",
        "native_backend",
        "loop_backend",
        "tls_backend",
        "pty_mode",
        "capabilities",
        "stub_mode",
        "real_llm_api",
        "webui",
        "mock",
        "流式",
        "能力清单",
        "artifact_dir",
        "RC=-10",
        "SIGBUS",
        "PORT_FILE_EXISTS=False",
        "_seg_f159",
        "当前目录",
        "生产挂载",
        "_动态加载",
        "Illegal instruction: 4",
        "待 arm64 实机",
        "未签名",
        "未公证",
        "未完成项",
        "T-1253",
        "获取脚本路径",
        "errno",
        "EAGAIN",
        "HARNESS_WEB_LIFETIME",
        "全局服务",
        "值语义",
        "串行",
        "创建任务",
        "HARNESS_WEB_MOCK",
        "NATIVE-MOCK-OK-1253",
        "HEALTH_STATUS 200",
        "STREAM_STATUS 200",
        "NONSTREAM_STATUS 200",
        "NATURAL_EXIT True RC 0",
        "SECRET_LEAK False",
        "Web 冒烟通过",
        "passed_web_e2e",
        "RESULT=PASS",
    ):
        assert token in text, "macOS 验收文档缺少如实记录要素：%s" % token
    # T-1253 已修复阻断：必须如实记录通过，同时保留 T-1251 历史失败记录
    assert "RESULT=PASS" in text
    assert "Web 冒烟通过" in text
    assert "Web 冒烟未通过" in text
    assert "待实机" in text or "待 arm64 实机" in text


def test_macos_evidence_json_has_real_fingerprints_for_both_arches():
    evidence = _evidence()
    for key in ("darwin-x64", "darwin-arm64"):
        assert key in evidence, "证据缺少架构：%s" % key
        item = evidence[key]
        assert item["artifact"] in (
            "lightharness-darwin-x64",
            "lightharness-darwin-arm64",
        )
        assert SHA256_RE.match(item["sha256"]), "%s sha256 非法" % key
        assert isinstance(item["bytes"], int) and item["bytes"] > 1_000_000
        assert "Mach-O 64-bit executable" in item["file"]
        assert item["otool_l"], "%s 缺少 otool -L 记录" % key
        assert all("libpython" not in lib for lib in item["otool_l"])
        assert any("libSystem.B.dylib" in lib for lib in item["otool_l"])
        assert item["smoke_status"] in (
            "failed_startup_sigbus",
            "passed_web_e2e",
            "pending_arm64_hardware",
        )

    x64 = evidence["darwin-x64"]
    arm64 = evidence["darwin-arm64"]
    assert x64["artifact"] == "lightharness-darwin-x64"
    assert arm64["artifact"] == "lightharness-darwin-arm64"
    assert "x86_64" in x64["file"] and "arm64" not in x64["file"]
    assert "arm64" in arm64["file"] and "x86_64" not in arm64["file"]
    assert x64["sha256"] != arm64["sha256"]
    assert x64["smoke_status"] == "passed_web_e2e"
    assert arm64["smoke_status"] == "pending_arm64_hardware"

    text = _doc()
    assert x64["sha256"] in text and arm64["sha256"] in text
    assert str(x64["bytes"]) in text and str(arm64["bytes"]) in text


def test_macos_doc_does_not_claim_signing_or_cross_arch_substitution():
    text = _doc()
    # 显式声明未做签名/公证，且 arm64 运行验收挂起而不是冒称通过
    assert "本记录未执行 codesign" in text or "未执行 codesign" in text
    assert "不把 x64 产物冒充 arm64" in text or "不把 x64 冒充 arm64" in text
    assert "不伪造签名" in text or "不伪造" in text
    # 构建脚本矩阵中的两个 macOS 平台名与产物名在文档和脚本中一致
    script = open(
        os.path.join(ROOT, "scripts", "build_native_release.py"),
        encoding="utf-8",
    ).read()
    for token in (
        "darwin-x64",
        "darwin-arm64",
        "lightharness-darwin-x64",
        "lightharness-darwin-arm64",
    ):
        assert token in text and token in script