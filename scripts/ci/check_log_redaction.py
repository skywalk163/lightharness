#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-0939 日志脱敏检查脚本。

用法：
    python scripts/ci/check_log_redaction.py --text "<文本>"
    python scripts/ci/check_log_redaction.py --file <路径> [--file ...]
    python scripts/ci/check_log_redaction.py --redact --file <路径>
    python scripts/ci/check_log_redaction.py --self-test

退出码：0 未发现敏感信息；1 发现疑似泄露；2 参数/读取错误。
输出 JSON 只报告文件、行号、命中类型，不打印命中的密钥明文。
"""
from __future__ import annotations

import argparse
import json
import re
import sys

REPLACEMENT = "[REDACTED]"

PATTERNS = [
    ("openai_key", re.compile(r"sk-(?!ant-)[A-Za-z0-9_-]{20,}")),
    ("anthropic_key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{16,}=*")),
    ("env_assignment", re.compile(
        r"(?m)\b(OPENAI_API_KEY|ANTHROPIC_API_KEY|LIGHTHARNESS_API_KEY|GITHUB_TOKEN|GITCODE_TOKEN)"
        r"\s*[=:]\s*['\"]?[^\s'\"`]+"
    )),
    ("api_key_header", re.compile(r"(?i)x-api-key\s*[:=]\s*['\"]?[A-Za-z0-9._-]{12,}")),
]


def redact(text: str) -> str:
    out = text
    for _, pat in PATTERNS:
        if pat.groups:
            # 保留变量名，只替换赋值内容
            def _sub(m):
                whole = m.group(0)
                name = whole.split("=", 1)[0].split(":", 1)[0].strip()
                return f"{name}={REPLACEMENT}"
            out = pat.sub(_sub, out)
        else:
            out = pat.sub(REPLACEMENT, out)
    return out


def scan_text(text: str, source: str = "<text>") -> list[dict]:
    findings = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for kind, pat in PATTERNS:
            if pat.search(line):
                findings.append({"source": source, "line": lineno, "kind": kind})
    return findings


def self_test() -> bool:
    samples = [
        ("sk-" + "A" * 30, "openai_key"),
        ("sk-ant-" + "B" * 30, "anthropic_key"),
        ("ghp_" + "C" * 24, "github_token"),
        ("Authorization: Bearer " + "D" * 24, "bearer_token"),
        ("OPENAI_API_KEY=secretvalue123", "env_assignment"),
        ("x-api-key: abcdef1234567890", "api_key_header"),
    ]
    ok = True
    for sample, kind in samples:
        kinds = {f["kind"] for f in scan_text(sample)}
        if kind not in kinds:
            ok = False
        if "secretvalue123" in redact(sample) or "A" * 20 in redact(sample):
            ok = False
    if scan_text("hello world, no secrets here"):
        ok = False
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="日志脱敏检查")
    parser.add_argument("--text", default=None, help="直接检查一段文本")
    parser.add_argument("--file", action="append", default=[], help="待检查文件，可重复")
    parser.add_argument("--redact", action="store_true", help="输出脱敏后的内容")
    parser.add_argument("--self-test", action="store_true", help="运行内置自检")
    args = parser.parse_args(argv)
    if args.self_test:
        ok = self_test()
        print("OK" if ok else "FAIL")
        return 0 if ok else 1
    texts: list[tuple[str, str]] = []
    if args.text is not None:
        texts.append(("<text>", args.text))
    for path in args.file:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                texts.append((path, f.read()))
        except OSError as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
            return 2
    if args.redact:
        for _, text in texts:
            sys.stdout.write(redact(text))
        return 0
    findings = []
    for source, text in texts:
        findings.extend(scan_text(text, source))
    print(json.dumps({"ok": not findings, "findings": findings}, ensure_ascii=False, indent=2))
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())