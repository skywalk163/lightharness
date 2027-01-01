# -*- coding: utf-8 -*-
"""T-1826 判据：Profile/Patch 分层配置设计文档 + proposed Note（只设计不实现，静态校验）。

校验函数 check_design(doc_text) / check_note(note_text) 为纯函数，便于临时字符串反证：
  - 设计文档存在、非空，含四个必需小节（叠加模型 / 顺序即语义 / patch 重述整行 / 迁移路径）；
  - 含「本轮不实现」，并落到现有 .env / plugins.json / installed.json 映射、四种运行模式
    profile 草图与开工触发条件；
  - Note 位于 .agents/notes/proposed/config/0004-patch必须重述整行.md，front matter 元数据
    class/status/date/owner 齐全且 class=config、status=proposed，正文首个二级标题为
    `## Problem` 且有正文内容；
  - 反证：删任一小节 / 删「本轮不实现」/ 删 Note 元数据任一项 / 首标题改成非 Problem 均判红。
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(ROOT, 'docs', '功能对标', 'Profile-Patch分层配置-设计.md')
NOTE = os.path.join(ROOT, '.agents', 'notes', 'proposed', 'config', '0004-patch必须重述整行.md')

REQUIRED_SECTIONS = ('叠加模型', '顺序即语义', 'patch 重述整行', '迁移路径')
META_KEYS = ('class', 'status', 'date', 'owner')
DOC_KEYWORDS = (
    '本轮不实现',
    'profile',
    'bundles',
    'patch',
    '.env',
    'plugins.json',
    'installed.json',
    'profiles/web',
    '开工触发条件',
    'standard',
    'cordis',
    'ptc',
    'minimal',
)


def _read(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def parse_front_matter(text):
    """解析 YAML 风格 front matter；返回 (meta, body)，非法返回 (None, None)。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != '---':
        return None, None
    for i in range(1, len(lines)):
        if lines[i].strip() == '---':
            meta = {}
            for line in lines[1:i]:
                if ':' in line:
                    k, v = line.split(':', 1)
                    meta[k.strip()] = v.strip()
            body = '\n'.join(lines[i + 1:])
            return meta, body
    return None, None


def _has_section(doc_text, name):
    """存在包含该小节名的 markdown 标题（1~4 级）。"""
    pattern = r'(?m)^#{1,4}\s+.*' + re.escape(name)
    return re.search(pattern, doc_text) is not None


def check_design(doc_text):
    problems = []
    if not doc_text or not doc_text.strip():
        return ['设计文档为空']
    for sec in REQUIRED_SECTIONS:
        if not _has_section(doc_text, sec):
            problems.append('设计文档缺必需小节标题：%s' % sec)
    for kw in DOC_KEYWORDS:
        if kw not in doc_text:
            problems.append('设计文档缺关键词：%s' % kw)
    return problems


def check_note(note_text):
    problems = []
    if not note_text or not note_text.strip():
        return ['Note 为空']
    meta, body = parse_front_matter(note_text)
    if meta is None:
        return ['Note 缺 front matter']
    for key in META_KEYS:
        if not meta.get(key, '').strip():
            problems.append('Note front matter 缺元数据：%s' % key)
    if meta.get('class', '').strip() and meta.get('class', '').strip() != 'config':
        problems.append('Note class 应为 config，实为 %s' % meta.get('class'))
    if meta.get('status', '').strip() and meta.get('status', '').strip() != 'proposed':
        problems.append('Note status 应为 proposed，实为 %s' % meta.get('status'))
    if body is None:
        return problems + ['Note 正文缺失']
    first_h2 = None
    for line in body.splitlines():
        if line.startswith('## '):
            first_h2 = line.strip()
            break
    if first_h2 != '## Problem':
        problems.append('Note 正文首个二级标题应为 ## Problem，实为 %r' % first_h2)
    content = [ln for ln in body.splitlines() if ln.strip() and not ln.lstrip().startswith('#')]
    if not content:
        problems.append('Note 正文无内容')
    return problems


def test_设计文档与Note存在且合规():
    assert os.path.isfile(DOC), '缺设计文档：%s' % DOC
    assert os.path.isfile(NOTE), '缺 proposed Note：%s' % NOTE
    dp = check_design(_read(DOC))
    assert not dp, '设计文档校验失败：%r' % dp
    np_ = check_note(_read(NOTE))
    assert not np_, 'Note 校验失败：%r' % np_


def test_反证_删小节判红():
    doc = _read(DOC)
    assert not check_design(doc)
    for sec in REQUIRED_SECTIONS:
        bad = '\n'.join(ln for ln in doc.splitlines() if not (ln.startswith('#') and sec in ln))
        problems = check_design(bad)
        assert any(sec in p for p in problems), (sec, problems)


def test_反证_删本轮不实现判红():
    doc = _read(DOC)
    bad = doc.replace('本轮不实现', '')
    problems = check_design(bad)
    assert any('本轮不实现' in p for p in problems), problems


def test_反证_删映射与草图关键词判红():
    doc = _read(DOC)
    for kw in ('plugins.json', 'installed.json', '.env', 'minimal', '开工触发条件'):
        bad = doc.replace(kw, '')
        problems = check_design(bad)
        assert any(kw in p for p in problems), (kw, problems)


def test_反证_Note元数据缺失判红():
    note = _read(NOTE)
    assert not check_note(note)
    for key in META_KEYS:
        bad = re.sub(r'(?m)^' + re.escape(key) + r':.*$', '', note)
        problems = check_note(bad)
        assert any(key in p for p in problems), (key, problems)


def test_反证_Note首标题非Problem判红():
    note = _read(NOTE)
    bad = note.replace('## Problem', '## Background', 1)
    problems = check_note(bad)
    assert any('Problem' in p for p in problems), problems
    bad2 = note.replace('status: proposed', 'status: implemented', 1)
    problems2 = check_note(bad2)
    assert any('proposed' in p for p in problems2), problems2


def test_反证_Note缺front_matter判红():
    note = _read(NOTE)
    lines = note.splitlines()
    end = lines.index('---', 1)
    body = '\n'.join(lines[end + 1:])
    problems = check_note(body)
    assert any('front matter' in p for p in problems), problems
