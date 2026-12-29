# -*- coding: utf-8 -*-
"""T-1476 验收：Demo v0.4 文档更新（hub / --index / --jobs / --junit-xml）静态守卫。"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "可演示Demo约定.md"
README = ROOT / "examples" / "fde_demo" / "README.md"

EXTERNAL_URL_RE = re.compile(
    r"https?://(?!(?:127\.0\.0\.1|localhost|\[::1\])(?::|/|$))[\w.-]+")
REAL_KEY_RE = re.compile(
    r"sk-[A-Za-z0-9]{8,}|api[_-]?key\s*[:=]\s*['\"]?[A-Za-z0-9._-]{12,}", re.I)


def test_docs_v04_section_keywords():
    assert DOC.is_file(), "缺 docs/可演示Demo约定.md"
    text = DOC.read_text(encoding="utf-8")
    for needle in ("v0.4", "demo_hub", "--index", "--jobs", "--junit-xml",
                   "demo.hub/v1", "demo.smoke.all/v1", "<testsuites>",
                   "<testsuite", "<testcase", "<failure", "转义", "回环", "离线"):
        assert needle in text, f"约定文档缺少 v0.4 关键词：{needle}"
    # 既有 v1/v2 manifest 约定保持不变
    for needle in ("schema_version", "params", "fixtures", "expected_files", "screenshot"):
        assert needle in text, f"约定文档丢失既有 manifest 约定：{needle}"


def test_readme_v04_examples():
    assert README.is_file(), "缺 examples/fde_demo/README.md"
    text = README.read_text(encoding="utf-8")
    for needle in ("demo_hub.py", "--index", "--jobs", "--junit-xml"):
        assert needle in text, f"README 缺少 v0.4 示例：{needle}"


def test_docs_no_real_secrets_or_external_urls():
    for path in (DOC, README):
        text = path.read_text(encoding="utf-8")
        assert not EXTERNAL_URL_RE.search(text), f"{path.name} 含外网 URL"
        assert not REAL_KEY_RE.search(text), f"{path.name} 含疑似真实密钥"
        assert "sk-" not in text, f"{path.name} 含疑似 sk- 密钥"
