# -*- coding: utf-8 -*-
"""T-1305 判据：dsh-v0.4.0-alpha.1 增量甄别清单。

只读文档断言（不跑 .light、零依赖）：
  - 文档存在且 >= 3KB；
  - 必含锚点：tag、长任务包名、lightharness 现状与落点；
  - 四个小节齐全（增量分类总表 / 长任务深读 / 明确不吸收 / 本轮落地映射）；
  - 总表数据行 >= 12（不是空壳）。
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC_REL = os.path.join('docs', '功能对标', '0.4.0-alpha.1增量清单.md')

ANCHORS = (
    'dsh-v0.4.0-alpha.1',
    'goal-round-driver',
    'session-auto-resume',
    '会话续跑',
    '自动续跑',
    'HARNESS_AUTO_CONTINUE_ROUNDS',
    'max-steps',
    '续续跑决策',
    '96',
    'T-1306',
    'T-1307',
)

SECTIONS = (
    '增量分类总表',
    '长任务深读',
    '明确不吸收',
    '本轮落地映射',
)


def _text():
    with open(os.path.join(ROOT, DOC_REL), encoding='utf-8') as fh:
        return fh.read()


def test_文档存在且够长():
    path = os.path.join(ROOT, DOC_REL)
    assert os.path.isfile(path), '缺增量清单：%s' % DOC_REL
    assert os.path.getsize(path) >= 3000, '清单过短：%d 字节' % os.path.getsize(path)


def test_关键锚点齐全():
    text = _text()
    missing = [a for a in ANCHORS if a not in text]
    assert not missing, '清单缺关键锚点：%r' % missing


def test_四个小节齐全():
    text = _text()
    missing = [s for s in SECTIONS if ('## ' not in text or s not in text)]
    assert not missing, '清单缺小节：%r' % missing


def test_总表数据行不少于12():
    text = _text()
    start = text.find('增量分类总表')
    assert start >= 0, '缺增量分类总表'
    end = text.find('## 2', start)
    assert end > start, '缺第 2 节边界'
    rows = [ln.strip() for ln in text[start:end].splitlines() if ln.strip().startswith('|')]
    # 表头 + 分隔行 + 数据行
    assert len(rows) >= 14, '总表数据行不足 12（实际总行 %d）' % len(rows)