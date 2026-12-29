# -*- coding: utf-8 -*-
"""T-1361 判据：dsh-v0.4.0-rc.1 增量甄别清单。

只读文档断言（不跑 .light、零依赖）：
  - 文档存在且够长；
  - 必备章节 ## 0..## 4 齐全；
  - 关键事实串齐全（tag、sha、freebsd tag、增量数字、提交号、默认值等）；
  - 分类总表的「处置」列只出现允许值，且五类处置都至少出现一次；
  - 四块落点与对应系列卡角色说明齐全；
  - 含「未核实」标注约定；
  - 本轮落地映射用系列角色命名，不写死任务号。
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC_REL = os.path.join('docs', '功能对标', '0.4.0-rc.1增量清单.md')

ANCHORS = (
    'dsh-v0.4.0-rc.1',
    'a27af8b2726eccfcbdbffc1c79b5100248bb81bc',
    'freebsd-0.4.0rc1',
    '281',
    '2709',
    '50f5a763a4',
    '2988ca215f',
    '087f4e1764',
    '0e637d5766',
    '0.9',
    '32768',
    '65536',
    'queryWaitMs',
    'FORK_REQUIRES_ACTIVE_STEP',
)

SECTIONS = ('## 0', '## 1', '## 2', '## 3', '## 4')

ALLOWED_DISPOSALS = ('移植', '登记', '暂缓', '拒绝', '本轮核心新增')

LANDING_NAMES = (
    '系列 main：会话全文搜索核心',
    '系列 followup：侧栏搜索 UI',
    '系列 main：压缩阈值对齐',
    '系列 main：会话永久删除级联',
    '系列 followup：聊天选区 → Markdown',
)

FOCUS_WORDS = ('会话全文搜索', '压缩', '永久删除', '选区')


def _text():
    with open(os.path.join(ROOT, DOC_REL), encoding='utf-8') as fh:
        return fh.read()


def _table_rows(text):
    start = text.find('## 1')
    end = text.find('## 2', start + 1)
    assert start >= 0 and end > start, '缺 ## 1 增量分类总表边界'
    rows = [ln.strip() for ln in text[start:end].splitlines()
            if ln.strip().startswith('|')]
    return rows


def test_文档存在且够长():
    path = os.path.join(ROOT, DOC_REL)
    assert os.path.isfile(path), '缺增量清单：%s' % DOC_REL
    size = os.path.getsize(path)
    assert size >= 5000, '清单过短：%d 字节' % size


def test_必备章节齐全():
    text = _text()
    missing = [s for s in SECTIONS if s not in text]
    assert not missing, '清单缺章节：%r' % missing


def test_关键事实串齐全():
    text = _text()
    missing = [a for a in ANCHORS if a not in text]
    assert not missing, '清单缺关键事实串：%r' % missing


def test_总表处置列只出现允许值且五类齐全():
    rows = _table_rows(_text())
    assert len(rows) >= 15, '总表行数不足（实际 %d）' % len(rows)
    header = [c.strip() for c in rows[0].strip('|').split('|')]
    assert '处置' in header, '总表缺「处置」列：%r' % header
    idx = header.index('处置')
    seen = set()
    for row in rows[2:]:
        cells = [c.strip() for c in row.strip('|').split('|')]
        assert len(cells) == len(header), '总表列数不一致：%r' % row
        val = cells[idx]
        assert val in ALLOWED_DISPOSALS, '非法处置值：%r（行 %r）' % (val, row)
        seen.add(val)
    missing = [v for v in ALLOWED_DISPOSALS if v not in seen]
    assert not missing, '五类处置未全覆盖，缺：%r' % missing


def test_四块落点与系列卡角色说明齐全():
    text = _text()
    for w in FOCUS_WORDS:
        assert w in text, '缺落点关键词：%s' % w
    for name in LANDING_NAMES:
        assert name in text, '缺系列卡角色说明：%s' % name


def test_未核实标注约定():
    text = _text()
    assert '未核实' in text, '缺「未核实」标注'
    assert '未核实（' in text or '未核实：' in text, \
        '缺「未核实」具体标注约定'


def test_落地映射不写死任务号且用系列角色命名():
    text = _text()
    start = text.find('## 4')
    assert start >= 0
    sec4 = text[start:]
    assert not re.search(r'T-\d{4}', sec4), \
        '本轮落地映射不应写死任务号（应用系列角色命名）'
    for name in LANDING_NAMES:
        assert name in sec4, '落地映射缺系列卡：%s' % name