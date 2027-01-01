# -*- coding: utf-8 -*-
"""T-1827 判据：长期方向记录（投机执行与多信道交互，只记录不排期，静态校验）。

校验函数 check_longterm(doc_text) 为纯函数，便于临时字符串反证：
  - 文档存在、非空，含两节标题（投机执行 / 多信道交互）；
  - 含 speculate_start / speculate_check 与 hypothesis / deliveryCriterion / signal；
  - 含前置条件（异步全双工 + Watchdog + HMR）与「不排期」「不写代码」；
  - 含结果判定管线、独立执行上下文、信道抽象层、输出适配器；
  - 反证：删任一节标题 / 删工具名 / 删参数名 / 删前置条件 / 删「不排期」均判红。
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(ROOT, 'docs', '功能对标', '长期方向.md')

SECTION_KEYWORDS = ('投机执行', '多信道交互')
REQUIRED_KEYWORDS = (
    'speculate_start',
    'speculate_check',
    'hypothesis',
    'deliveryCriterion',
    'signal',
    '前置条件',
    '不排期',
    '不写代码',
    '异步全双工',
    'Watchdog',
    'HMR',
    '结果判定管线',
    '独立执行上下文',
    '信道抽象层',
    '输出适配器',
)


def _read(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def _has_section(doc_text, name):
    """存在包含该小节名的 markdown 二级标题。"""
    return re.search(r'(?m)^##\s+.*' + re.escape(name), doc_text) is not None


def check_longterm(doc_text):
    problems = []
    if not doc_text or not doc_text.strip():
        return ['长期方向文档为空']
    for sec in SECTION_KEYWORDS:
        if not _has_section(doc_text, sec):
            problems.append('文档缺小节标题：%s' % sec)
    for kw in REQUIRED_KEYWORDS:
        if kw not in doc_text:
            problems.append('文档缺关键词：%s' % kw)
    return problems


def test_长期方向文档存在且合规():
    assert os.path.isfile(DOC), '缺长期方向文档：%s' % DOC
    problems = check_longterm(_read(DOC))
    assert not problems, '长期方向文档校验失败：%r' % problems


def test_反证_删节标题判红():
    doc = _read(DOC)
    assert not check_longterm(doc)
    for sec in SECTION_KEYWORDS:
        bad = '\n'.join(ln for ln in doc.splitlines()
                        if not (ln.startswith('## ') and sec in ln))
        problems = check_longterm(bad)
        assert any(sec in p for p in problems), (sec, problems)


def test_反证_删工具名判红():
    doc = _read(DOC)
    for kw in ('speculate_start', 'speculate_check'):
        bad = doc.replace(kw, '')
        problems = check_longterm(bad)
        assert any(kw in p for p in problems), (kw, problems)


def test_反证_删参数名判红():
    doc = _read(DOC)
    for kw in ('hypothesis', 'deliveryCriterion', 'signal'):
        bad = doc.replace(kw, '')
        problems = check_longterm(bad)
        assert any(kw in p for p in problems), (kw, problems)


def test_反证_删前置条件与不排期判红():
    doc = _read(DOC)
    for kw in ('前置条件', '不排期', '不写代码', '异步全双工', 'Watchdog', 'HMR'):
        bad = doc.replace(kw, '')
        problems = check_longterm(bad)
        assert any(kw in p for p in problems), (kw, problems)


def test_反证_删机制关键词判红():
    doc = _read(DOC)
    for kw in ('结果判定管线', '独立执行上下文', '信道抽象层', '输出适配器'):
        bad = doc.replace(kw, '')
        problems = check_longterm(bad)
        assert any(kw in p for p in problems), (kw, problems)
