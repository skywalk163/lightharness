# -*- coding: utf-8 -*-
"""T-1585 验收：Demo v0.6 文档更新 + 静态测试守卫。"""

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

DOC_V06_NEEDLES = (
    "v0.6",
    "compare", "--before", "--after", "demo.report.compare/v1",
    "--format md", "--format html",
    "--fail-fast", "stopped_early", "--shard i/n", "1-based",
    "demo_lint.py", "demo.lint/v1", "path_traversal", "external_link",
    "missing_readme", "expected_file_missing", "--strict",
    "--migrate-v1", "--dry-run", "schema_version", "expected_files",
    "screenshot", "demo_index.py", "<br>", "UTF-8 LF", "exit 2",
)

README_V06_NEEDLES = (
    "v0.6",
    "demo_report.py compare", "--before", "--after",
    "--fail-fast", "--shard",
    "demo_lint.py", "--strict",
    "demo_manifest.py --migrate-v1", "--dry-run",
    "demo_index.py", "--format md",
)


def test_doc_v06_section_keywords():
    assert DOC.is_file(), "缺 docs/可演示Demo约定.md"
    text = DOC.read_text(encoding="utf-8")
    for needle in DOC_V06_NEEDLES:
        assert needle in text, f"约定文档缺少 v0.6 关键词：{needle}"
    # 既有 v0.4 / v0.5 与 v1/v2 manifest 约定仍在
    for needle in ("v0.4", "v0.5", "demo.hub/v1", "demo.report/v1",
                   "demo.smoke.all/v1", "schema_version", "expected_files",
                   "screenshot", "demo_smoke.py"):
        assert needle in text, f"约定文档丢失既有约定：{needle}"


def test_doc_v06_scripts_and_commands_exist():
    text = DOC.read_text(encoding="utf-8")
    for script in ("demo_report.py", "demo_smoke.py", "demo_lint.py",
                   "demo_manifest.py", "demo_index.py"):
        assert script in text, f"约定文档缺少脚本说明：{script}"
        assert (SCRIPTS / script).is_file(), f"约定文档引用的脚本不存在：{script}"
    assert "python scripts/demo_report.py compare" in text
    assert "python scripts/demo_lint.py --root examples" in text
    assert "python scripts/demo_manifest.py --migrate-v1" in text
    assert "python scripts/demo_index.py --root <目录> --format md" in text


def test_doc_v06_describes_implemented_flags():
    report_src = (SCRIPTS / "demo_report.py").read_text(encoding="utf-8")
    for token in ("compare", "--before", "--after", "demo.report.compare/v1",
                  "--format", "html", "md"):
        assert token in report_src, f"demo_report.py 未实现 {token}"
    smoke_src = (SCRIPTS / "demo_smoke.py").read_text(encoding="utf-8")
    for token in ("--fail-fast", "--shard", "stopped_early", "_parse_shard"):
        assert token in smoke_src, f"demo_smoke.py 未实现 {token}"
    lint_src = (SCRIPTS / "demo_lint.py").read_text(encoding="utf-8")
    for token in ("demo.lint/v1", "path_traversal", "external_link",
                  "missing_readme", "expected_file_missing", "--strict"):
        assert token in lint_src, f"demo_lint.py 未实现 {token}"
    manifest_src = (SCRIPTS / "demo_manifest.py").read_text(encoding="utf-8")
    for token in ("--migrate-v1", "--dry-run", "--out", "schema_version"):
        assert token in manifest_src, f"demo_manifest.py 未实现 {token}"
    index_src = (SCRIPTS / "demo_index.py").read_text(encoding="utf-8")
    for token in ('"md"', "render_md", "<br>", "newline=\"\\n\""):
        assert token in index_src, f"demo_index.py 未实现 {token}"


def test_readme_v06_examples():
    assert README.is_file(), "缺 examples/fde_demo/README.md"
    text = README.read_text(encoding="utf-8")
    for needle in README_V06_NEEDLES:
        assert needle in text, f"README 缺少 v0.6 示例：{needle}"
    # v0.4 / v0.5 示例仍在
    for needle in ("v0.4", "v0.5", "demo_hub.py", "--index", "--jobs",
                   "--junit-xml", "--format csv", "demo_report.py --smoke"):
        assert needle in text, f"README 丢失既有示例：{needle}"


def test_docs_v06_no_real_secrets_or_external_urls():
    for path in (DOC, README):
        text = path.read_text(encoding="utf-8")
        assert not EXTERNAL_URL_RE.search(text), f"{path.name} 含外网 URL"
        assert not REAL_KEY_RE.search(text), f"{path.name} 含疑似真实密钥"
        assert "sk-" not in text, f"{path.name} 含疑似 sk- 密钥"