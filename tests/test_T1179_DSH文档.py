# -*- coding: utf-8 -*-
"""T-1179 静态文档判据：DSH 插件直用桥文档与入口锚点（不启动服务）。"""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOC = ROOT / 'docs' / 'DSH插件直用.md'
GUIDE = ROOT / 'docs' / '插件开发指南.md'
README = ROOT / 'README.md'


def _read(p):
    return p.read_text(encoding='utf-8')


def test_DSH插件直用文档存在且含关键锚点():
    assert DOC.is_file(), '缺少 docs/DSH插件直用.md'
    text = _read(DOC)
    for anchor in ('mcp__dsh__', 'host.mjs', 'dsh-bridge.json', 'DSH桥同步',
                   'missing_service', '不翻译', 'profiles/web'):
        assert anchor in text, 'docs/DSH插件直用.md 缺少关键锚点: %s' % anchor


def test_插件开发指南旧结论已纠偏并指向新文档():
    text = _read(GUIDE)
    assert 'DSH插件直用.md' in text, 'docs/插件开发指南.md 未指向 DSH插件直用.md'
    assert '没有 Node/Cordis 加载器' not in text, (
        'docs/插件开发指南.md 仍保留过时旧句：没有 Node/Cordis 加载器')
    assert 'mcp__dsh__' in text, 'docs/插件开发指南.md 应说明 MCP 暴露为 mcp__dsh__*'


def test_README有DSH插件直用入口():
    text = _read(README)
    assert 'docs/DSH插件直用.md' in text, 'README.md 缺少 docs/DSH插件直用.md 入口'