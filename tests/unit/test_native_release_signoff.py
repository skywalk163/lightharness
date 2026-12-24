# -*- coding: utf-8 -*-
"""T-1252/T-1260 门禁：四平台发布签核状态、产物清单与发布文档一致性。

校验 docs/native_release_notes.md 的机器可读签核区块与各平台构建验收文档
（linux/windows/macos）中的字节数/sha256 一致；同时校验 blocked/pending/未发布
状态不得被写成已发布或已签名，且不包含真实密钥形态的字符串。
"""
from __future__ import annotations

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DOCS = os.path.join(ROOT, "docs")

NOTES = os.path.join(DOCS, "native_release_notes.md")
STATUS = os.path.join(DOCS, "独立EXE发布现状.md")
CHECKLIST = os.path.join(DOCS, "native_release_checklist.md")
LINUX = os.path.join(DOCS, "native_build_linux.md")
WINDOWS = os.path.join(DOCS, "native_build_windows.md")
MACOS = os.path.join(DOCS, "native_build_macos.md")

SHA_RE = re.compile(r"^[0-9a-f]{64}$")
SECRET_RE = re.compile(r"(sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,})")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _signoff():
    text = _read(NOTES)
    start = text.find("<!-- NATIVE_RELEASE_SIGNOFF_BEGIN -->")
    end = text.find("<!-- NATIVE_RELEASE_SIGNOFF_END -->")
    assert start != -1 and end != -1 and end > start, "发布说明缺少签核 JSON 区块"
    block = text[start:end]
    match = re.search(r"```json\s*(\{.*?\})\s*```", block, re.S)
    assert match, "签核区块缺少 json 代码围栏"
    return json.loads(match.group(1))


def _linux_fingerprint():
    text = _read(LINUX)
    size = re.search(r"字节数：\*\*(\d+)\*\*", text)
    sha = re.search(r"sha256：\*\*([0-9a-f]{64})\*\*", text)
    assert size and sha, "Linux 构建文档缺少字节数/sha256"
    return int(size.group(1)), sha.group(1)


def _windows_fingerprint():
    text = _read(WINDOWS)
    size = re.search(r"字节数：\*\*(\d+)\*\*", text)
    sha = re.search(r"sha256：\*\*([0-9a-f]{64})\*\*", text)
    assert size and sha, "Windows 构建文档缺少字节数/sha256"
    return int(size.group(1)), sha.group(1)


def _macos_fingerprints():
    text = _read(MACOS)
    start = text.find("<!-- NATIVE_MACOS_EVIDENCE_BEGIN -->")
    end = text.find("<!-- NATIVE_MACOS_EVIDENCE_END -->")
    assert start != -1 and end != -1 and end > start, "macOS 证据区块缺失"
    block = text[start:end]
    match = re.search(r"```json\s*(\{.*?\})\s*```", block, re.S)
    assert match, "macOS 证据区块缺少 json"
    data = json.loads(match.group(1))
    return {
        "darwin-x64": (int(data["darwin-x64"]["bytes"]), data["darwin-x64"]["sha256"]),
        "darwin-arm64": (int(data["darwin-arm64"]["bytes"]), data["darwin-arm64"]["sha256"]),
    }


def test_signoff_manifest_matches_platform_build_documents():
    signoff = _signoff()
    platforms = signoff["platforms"]
    assert set(platforms) == {
        "linux-x64", "windows-x64", "darwin-x64", "darwin-arm64",
    }
    expected = {
        "linux-x64": _linux_fingerprint(),
        "windows-x64": _windows_fingerprint(),
    }
    expected.update(_macos_fingerprints())

    notes_text = _read(NOTES)
    for name, (size, sha) in expected.items():
        item = platforms[name]
        assert SHA_RE.match(sha), "%s 平台文档 sha256 非法" % name
        assert item["bytes"] == size, "%s 字节数与平台文档不一致" % name
        assert item["sha256"] == sha, "%s sha256 与平台文档不一致" % name
        assert str(size) in notes_text and sha in notes_text
        assert item["artifact"] in notes_text

    assert signoff["schema"] == "lightharness-native-release-signoff/1"
    assert signoff["date"] == "2026-12-24"
    assert signoff["version"] == "0.1.5-lh"


def test_signoff_does_not_overclaim_release_signing_or_api():
    signoff = _signoff()
    assert signoff["published"] is False
    assert signoff["signed"] is False
    assert signoff["notarized"] is False
    assert signoff["real_llm_api"] == "pending"
    assert signoff["real_llm_api_reason"]

    for name, item in signoff["platforms"].items():
        assert item["build"] == "built", "%s 应为 built" % name
        assert item["release"] == "blocked", "%s 发布状态应为 blocked" % name
        assert item["smoke"]["web_e2e"] in ("pass", "blocked", "pending"), name

    assert signoff["platforms"]["linux-x64"]["signing"] == "pending"
    assert signoff["platforms"]["linux-x64"]["smoke"]["web_e2e"] == "pass"
    assert signoff["platforms"]["windows-x64"]["signing"] == "blocked"
    assert signoff["platforms"]["windows-x64"]["smoke"]["web_e2e"] == "pass"
    for name in ("darwin-x64", "darwin-arm64"):
        assert signoff["platforms"][name]["signing"] == "blocked"
        assert signoff["platforms"][name]["notarization"] == "blocked"
    assert signoff["platforms"]["darwin-x64"]["smoke"]["web_e2e"] == "pass"
    assert signoff["platforms"]["darwin-arm64"]["smoke"]["web_e2e"] == "pending"

    notes = _read(NOTES)
    for token in (
        "blocked", "pending", "未签名", "未公证", "未发布", "不伪造",
        "DEEPSEEK_API_KEY", "HARNESS_API_KEY", "OPENAI_API_KEY",
        "0 valid identities found", "T-1253", "T-1260", "T-1274", "T-1279", "SIGSEGV",
    ):
        assert token in notes, "发布说明缺少如实状态要素：%s" % token


def test_status_and_checklist_docs_keep_blocked_signoff_truthful():
    status = _read(STATUS)
    for token in (
        "2026-12-24", "blocked", "pending", "built", "未签名", "未公证", "未发布",
        "0 valid identities found", "T-1253", "linux-x64", "windows-x64",
        "darwin-x64", "darwin-arm64", "DEEPSEEK_API_KEY", "HARNESS_API_KEY",
        "OPENAI_API_KEY", "不提供", "T-1260", "T-1274", "T-1279", "SIGSEGV",
    ):
        assert token in status, "独立 EXE 发布现状缺少要素：%s" % token

    checklist = _read(CHECKLIST)
    for token in (
        "## 6.", "2026-12-24", "blocked", "pending", "未发布", "未签名", "未公证",
        "Authenticode", "codesign", "notarytool", "stapler", "GPG", "SHA-256",
        "0 valid identities found", "DEEPSEEK_API_KEY", "HARNESS_API_KEY",
        "OPENAI_API_KEY", "不伪造", "T-1253", "T-1260", "T-1274", "T-1279", "SIGSEGV",
    ):
        assert token in checklist, "发布检查清单缺少签核要素：%s" % token

    # 发布清单/说明不得把 blocked/pending 的平台写成“已发布”或“已签名”
    for text in (status, checklist, _read(NOTES)):
        assert "当前未发布" in text or "未发布" in text
        assert not SECRET_RE.search(text), "发布文档中疑似包含真实密钥"


def test_platform_docs_exist_and_match_signoff_scope():
    signoff = _signoff()
    for name, doc in (
        ("linux-x64", "native_build_linux.md"),
        ("windows-x64", "native_build_windows.md"),
        ("darwin-x64", "native_build_macos.md"),
        ("darwin-arm64", "native_build_macos.md"),
    ):
        assert os.path.isfile(os.path.join(DOCS, doc)), doc
        assert name in _read(os.path.join(DOCS, doc)), name
    for name in signoff["platforms"]:
        assert name in _read(NOTES)