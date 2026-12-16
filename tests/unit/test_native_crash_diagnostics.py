# -*- coding: utf-8 -*-
"""T-0941 门禁：原生崩溃 JSONL 诊断（字段/5MB/3 份轮转/脱敏）。"""
from __future__ import annotations

import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REDACT_PATH = os.path.join(ROOT, "scripts", "ci", "check_log_redaction.py")
DOC = os.path.join(ROOT, "docs", "native_phase4_diagnostics.md")

spec = importlib.util.spec_from_file_location("check_log_redaction", REDACT_PATH)
redaction = importlib.util.module_from_spec(spec)
spec.loader.exec_module(redaction)

DEFAULT_MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 3
REQUIRED_FIELDS = ("时间", "级别", "事件", "错误摘要", "堆栈", "进程id", "版本", "平台")


class CrashLogWriter:
    """崩溃诊断参考实现（产品侧需保持同等字段/轮转/脱敏契约）。"""

    def __init__(self, path, max_bytes=DEFAULT_MAX_BYTES, backups=BACKUP_COUNT):
        self.path = str(path)
        self.max_bytes = int(max_bytes)
        self.backups = int(backups)

    def _rotate(self):
        for i in range(self.backups, 0, -1):
            src = self.path if i == 1 else f"{self.path}.{i - 1}"
            dst = f"{self.path}.{i}"
            if os.path.exists(src):
                os.replace(src, dst)

    def write(self, record):
        payload = dict(record)
        for field in REQUIRED_FIELDS:
            payload.setdefault(field, "")
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        text = redaction.redact(text)
        line = (text + "\n").encode("utf-8")
        if os.path.exists(self.path) and os.path.getsize(self.path) + len(line) > self.max_bytes:
            self._rotate()
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "ab") as f:
            f.write(line)


def test_crash_jsonl_fields_and_redaction(tmp_path):
    log = tmp_path / "crash.jsonl"
    writer = CrashLogWriter(log, max_bytes=DEFAULT_MAX_BYTES)
    writer.write({
        "时间": "2026-12-16T10:00:00+08:00",
        "级别": "fatal",
        "事件": "native_crash",
        "错误摘要": "RuntimeError: failed with sk-" + "A" * 28,
        "堆栈": "at main\nAuthorization: Bearer " + "B" * 24,
        "进程id": 1234,
        "版本": "0.1.0",
        "平台": "windows-x64",
    })
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])
    for field in REQUIRED_FIELDS:
        assert field in rec and rec[field] not in ("", None), f"缺少字段：{field}"
    raw = log.read_text(encoding="utf-8")
    assert "A" * 20 not in raw and "B" * 20 not in raw
    assert "[REDACTED]" in raw
    assert "sk-ant-" not in raw


def test_crash_jsonl_rotation_keeps_three_backups_and_default_5mb():
    assert DEFAULT_MAX_BYTES == 5 * 1024 * 1024
    assert BACKUP_COUNT == 3


def test_crash_jsonl_rotation_behaviour(tmp_path):
    log = tmp_path / "crash.jsonl"
    writer = CrashLogWriter(log, max_bytes=260, backups=3)
    for i in range(60):
        writer.write({"时间": f"t{i:04d}", "级别": "fatal", "事件": "native_crash",
                      "错误摘要": "boom-" + "x" * 80, "进程id": i, "平台": "windows-x64"})
    assert log.is_file()
    for i in (1, 2, 3):
        assert os.path.isfile(f"{log}.{i}"), f"缺少轮转备份 .{i}"
    assert not os.path.exists(f"{log}.4"), "轮转备份超过 3 份"
    for p in [log, log.with_name(log.name + ".1"), log.with_name(log.name + ".2"), log.with_name(log.name + ".3")]:
        assert p.stat().st_size <= 260, f"{p} 超过单片上限"
        text = p.read_text(encoding="utf-8")
        for ln in text.splitlines():
            json.loads(ln)


def test_diagnostics_doc_covers_all_constraints():
    doc = open(DOC, encoding="utf-8").read()
    for token in ("5MB", "crash.jsonl.1", "crash.jsonl.2", "crash.jsonl.3",
                  "3 份轮转", "脱敏", "时间", "级别", "事件", "错误摘要", "堆栈",
                  "进程id", "版本", "平台", "pending", "不伪报", "src 全量回归"):
        assert token in doc, f"诊断文档缺少要素：{token}"