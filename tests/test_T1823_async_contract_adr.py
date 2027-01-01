# -*- coding: utf-8 -*-
"""T-1823：异步三契约 ADR 与 Note 0001 契约锁定测试。"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADR_PATH = os.path.join(ROOT, "docs", "功能对标", "异步三契约-ADR.md")
NOTE_PATH = os.path.join(
    ROOT, ".agents", "notes", "implemented", "architecture",
    "0001-异步工具契约.md",
)
SECTION_TITLES = ("## 任务模型统一", "## 事件模型", "## 停止状态机")
FORBIDDEN_MARKERS = ("待定", "TODO", "TBD")


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _sections(text):
    """按二级标题切分，返回 {标题: 正文}（不含标题行本身）。"""
    parts = re.split(r"(?m)^(## .+)$", text)
    result = {}
    for i in range(1, len(parts), 2):
        title = parts[i].strip()
        body = parts[i + 1] if i + 1 < len(parts) else ""
        result[title] = body.strip()
    return result


def test_adr_exists():
    assert os.path.isfile(ADR_PATH), "缺少 ADR：docs/功能对标/异步三契约-ADR.md"
    assert _read(ADR_PATH).strip(), "ADR 不能为空"


def test_adr_has_three_nonempty_sections():
    text = _read(ADR_PATH)
    sections = _sections(text)
    for title in SECTION_TITLES:
        assert title in sections, f"ADR 缺少章节：{title}"
        assert len(sections[title]) >= 20, f"章节内容为空或过短：{title}"


def test_adr_has_no_pending_markers():
    text = _read(ADR_PATH)
    for marker in FORBIDDEN_MARKERS:
        assert marker not in text, f"ADR 全文不得出现「{marker}」"


def _split_front_matter(text):
    assert text.startswith("---\n"), "Note 缺少 front matter"
    end = text.index("\n---", 4)
    front = text[4:end]
    body = text[end + 4:].lstrip("\n")
    return front, body


def test_note_exists_and_metadata_complete():
    assert os.path.isfile(NOTE_PATH), "缺少 Note：.agents/notes/implemented/architecture/0001-异步工具契约.md"
    front, _ = _split_front_matter(_read(NOTE_PATH))
    meta = {}
    for line in front.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    for key in ("class", "status", "date", "owner"):
        assert meta.get(key), f"Note 元数据缺少 {key}"


def test_note_body_starts_with_problem():
    _, body = _split_front_matter(_read(NOTE_PATH))
    assert body.startswith("## Problem"), "Note 正文必须以 ## Problem 开头"
