# -*- coding: utf-8 -*-
"""T-0939 门禁：发布检查清单、运行时边界与日志脱敏脚本。"""
from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REDACT = os.path.join(ROOT, "scripts", "ci", "check_log_redaction.py")
SELF = os.path.join(ROOT, "tests", "unit", "test_native_release_compat.py")


def _run_script(*args, input_text=None):
    return subprocess.run(
        [sys.executable, REDACT, *args],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", input=input_text,
    )


def test_release_checklist_and_runtime_boundaries_docs():
    checklist = open(os.path.join(ROOT, "docs", "native_release_checklist.md"), encoding="utf-8").read()
    for token in ("codesign", "notarytool", "stapler", "SHA-256", "ABI", "version",
                  "迁移", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LIGHTHARNESS_API_KEY",
                  "check_log_redaction.py", "未签名", "不伪报"):
        assert token in checklist, f"发布清单缺少要素：{token}"
    boundaries = open(os.path.join(ROOT, "docs", "native_runtime_boundaries.md"), encoding="utf-8").read()
    for token in ("Schannel", "D2a", "D2b", "mbedTLS", "OpenSSL", "asyncio",
                  "--unsafe-allow-tools", "时间", "工具", "降级原因", "是否人工确认",
                  "pty_mode", "D1", "Nuitka", "GET /api/health"):
        assert token in boundaries, f"运行时边界文档缺少要素：{token}"


def test_redaction_script_self_test_and_detection(tmp_path):
    assert os.path.isfile(REDACT)
    proc = _run_script("--self-test")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "OK"


def test_redaction_script_detects_and_redacts_file(tmp_path):
    log = tmp_path / "leak.log"
    log.write_text(
        "first line ok\n"
        "token=sk-" + "A" * 28 + "\n"
        "Authorization: Bearer " + "B" * 24 + "\n"
        "OPENAI_API_KEY=mysecretvalue\n",
        encoding="utf-8",
    )
    proc = _run_script("--file", str(log))
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert data["ok"] is False
    kinds = {f["kind"] for f in data["findings"]}
    assert {"openai_key", "bearer_token", "env_assignment"}.issubset(kinds)
    assert "A" * 20 not in proc.stdout and "mysecretvalue" not in proc.stdout
    red = _run_script("--redact", "--file", str(log))
    assert red.returncode == 0
    assert "[REDACTED]" in red.stdout
    assert "A" * 20 not in red.stdout and "mysecretvalue" not in red.stdout
    clean = tmp_path / "clean.log"
    clean.write_text("hello\nnothing sensitive\n", encoding="utf-8")
    ok = _run_script("--file", str(clean))
    assert ok.returncode == 0
    assert json.loads(ok.stdout)["ok"] is True


def test_release_scripts_and_ci_gates_are_present():
    for rel in (
        "scripts/ci/check_log_redaction.py",
        "scripts/build_native_release.py",
        "docs/native_phase3_distribution.md",
        "docs/native_release_checklist.md",
        "docs/native_runtime_boundaries.md",
        "tests/unit/test_native_batchD_boundaries.py",
    ):
        assert os.path.isfile(os.path.join(ROOT, rel)), rel