# -*- coding: utf-8 -*-
"""T-1523 验收：Demo v0.5 文档更新（约定文档 + 示例 README）静态守卫。"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "可演示Demo约定.md"
README = ROOT / "examples" / "fde_demo" / "README.md"
SCRIPTS = ROOT / "scripts"

EXTERNAL_URL_RE = re.compile(
    r"https?://(?!(?:127\.0\.0\.1|localhost|\[::1\])(?::|/|$))[\w.-]+")
REAL_KEY_RE = re.compile(
    r"sk-[A-Za-z0-9]{8,}|api[_-]?key\s*[:=]\s*['\"]?[A-Za-z0-9._-]{12,}", re.I)

DOC_V05_NEEDLES = (
    "v0.5",
    "统计条", "ok", "failed", "unknown", "筛选", "搜索",
    "--title", "demo.hub/v1", "stats",
    "--strict", "expected_files", "screenshot",
    "--format csv", "name,dir,manifest,description,ok",
    "--filter", "--retries", "--timeout",
    "durations", "attempts", "timeout", "exit 2",
    "demo_report.py", "demo.report/v1", "单文件", "无外链", "转义",
    "--smoke", "--junit-xml", "--json",
)

README_V05_NEEDLES = (
    "v0.5",
    "demo_hub.py", "--title",
    "demo_manifest.py", "--strict",
    "demo_index.py", "--format csv",
    "demo_smoke.py", "--filter", "--retries", "--timeout",
    "demo_report.py", "--smoke", "--junit-xml", "--json",
)


def test_doc_v05_section_keywords():
    assert DOC.is_file(), "缺 docs/可演示Demo约定.md"
    text = DOC.read_text(encoding="utf-8")
    for needle in DOC_V05_NEEDLES:
        assert needle in text, f"约定文档缺少 v0.5 关键词：{needle}"
    # v0.4 与 v1/v2 manifest 约定仍在（不破坏既有章节）
    for needle in ("v0.4", "demo.hub/v1", "demo.smoke.all/v1", "schema_version",
                   "expected_files", "screenshot", "demo_smoke.py"):
        assert needle in text, f"约定文档丢失既有约定：{needle}"


def test_doc_v05_commands_reference_existing_scripts():
    text = DOC.read_text(encoding="utf-8")
    for script in ("demo_hub.py", "demo_manifest.py", "demo_index.py",
                   "demo_smoke.py", "demo_report.py"):
        assert script in text, f"约定文档缺少脚本说明：{script}"
        assert (SCRIPTS / script).is_file(), f"约定文档引用的脚本不存在：{script}"
    # 关键命令形态出现在文档里
    assert "python scripts/demo_hub.py" in text
    assert "python scripts/demo_manifest.py" in text
    assert "python scripts/demo_index.py" in text
    assert "python scripts/demo_smoke.py --all" in text
    assert "python scripts/demo_report.py --smoke" in text


def test_readme_v05_examples():
    assert README.is_file(), "缺 examples/fde_demo/README.md"
    text = README.read_text(encoding="utf-8")
    for needle in README_V05_NEEDLES:
        assert needle in text, f"README 缺少 v0.5 示例：{needle}"
    # v0.4 示例仍在
    for needle in ("demo_hub.py", "--index", "--jobs", "--junit-xml"):
        assert needle in text, f"README 丢失 v0.4 示例：{needle}"


def test_docs_v05_no_real_secrets_or_external_urls():
    for path in (DOC, README):
        text = path.read_text(encoding="utf-8")
        assert not EXTERNAL_URL_RE.search(text), f"{path.name} 含外网 URL"
        assert not REAL_KEY_RE.search(text), f"{path.name} 含疑似真实密钥"
        assert "sk-" not in text, f"{path.name} 含疑似 sk- 密钥"