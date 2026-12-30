# -*- coding: utf-8 -*-
"""T-1709：lightharness 版本号 +0.0.1（0.7.0rc1 → 0.7.1rc1，展示 0.7.1-rc1）一致性守卫。"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PEP440 = "0.7.1rc1"
DISPLAY = "0.7.1-rc1"


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_pyproject_version_pep440():
    text = _read("pyproject.toml")
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert m, "pyproject.toml 缺 version 字段"
    assert m.group(1) == PEP440
    assert PEP440 in text.splitlines()[7], "version 上方注释应与 PEP 440 写法同步"


def test_guide_welcome_and_version_function():
    text = _read("src/设置引导.light")
    assert f"目前的 {DISPLAY} 版本仍处于预览阶段" in text
    assert f'返回 "{DISPLAY}"' in text
    assert "0.7.0-rc1 版本仍处于预览阶段" not in text


def test_settings_page_repo_version():
    text = _read("src/设置页.light")
    assert f'设 本仓版本 为 "{DISPLAY}"' in text


def test_example_guide_test_expectations():
    text = _read("examples/test_设置引导.light")
    assert f"目前的 {DISPLAY} 版本仍处于预览阶段" in text
    assert f'断言相等(引导版本(), "{DISPLAY}", "5a 版本常量")' in text


def test_changelog_top_release_entry_and_history_preserved():
    text = _read("CHANGELOG.md")
    m = re.search(r"^## \[v([^\]]+)\]\s+—\s+(\d{4}-\d{2}-\d{2})（(.+?)）", text, re.MULTILINE)
    assert m, "CHANGELOG 找不到正式发布条目"
    assert m.group(1) == DISPLAY
    assert m.group(2) == "2026-12-30"
    assert "FDE v0.8" in m.group(3)
    # 历史 v0.7.0-rc1 段落保留不改
    assert text.count("## [v0.7.0-rc1] — 2026-11-19（发布收口）") == 1
    assert text.count("## [v0.7.0-rc1] — 2026-11-17") == 1
