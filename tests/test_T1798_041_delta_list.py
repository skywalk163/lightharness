# -*- coding: utf-8 -*-
"""T-1798 判据：dsh-v0.4.1-alpha.1 增量甄别清单（静态校验，不跑 .light、零依赖）。

校验函数为纯函数，便于用临时字符串做反证：
  - 文档存在且够长；
  - 基线事实串齐全（上游 tag、上轮 tag、356/4081/+67,125/−27,675、lightharness 基线）；
  - upgrade-guide 17 篇指南名逐篇出现且带适用性（本轮/暂缓/登记/拒绝）；
  - 关键增量条目与处置齐全（transcriptView / performanceUsage / failure-copy 失败轮 /
    collapseTiming / foldedReplies）；
  - 必备小节 §0..§5 齐全；
  - 至少 2 个真实存在于 lightharness 仓的文件路径；
  - 未核实标注约定存在；
  - 反证：删除任一指南名、删除关键条目、去掉基线 tag 时校验函数判红。
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC_REL = os.path.join('docs', '功能对标', '0.4.1-alpha.1增量清单.md')

BASE_ANCHORS = (
    'dsh-v0.4.1-alpha.1',
    'dsh-v0.4.0-rc.1',
    '356',
    '4081',
    '+67,125',
    '−27,675',
    'be6dfca',
    '0.7.1-rc1',
)

GUIDES = (
    'agent-preset-select',
    'auto-review-response-review',
    'browser-binary-results',
    'cordis-bail-result',
    'cordis-fiber-error',
    'cordis-fiber-liveness',
    'cordis-fiber-signal',
    'cua-preset-tools',
    'deepseek-credential-sources',
    'file-creation-mode',
    'inbox-admitting-projection',
    'local-shell-providers',
    'pi-ai-1-12-model-catalog',
    'schedule-cleanup',
    'session-modes',
    'sidebar-text-preview',
    'workspace-installation-directory',
)

SECTIONS = ('## 0', '## 1', '## 2', '## 3', '## 4', '## 5')

SUITABILITY = ('本轮', '暂缓', '登记', '拒绝')

KEY_ITEMS = {
    'transcriptView': ('transcriptView', 'T-1796'),
    'performanceUsage': ('performanceUsage', 'T-1797'),
    '失败轮文案': ('failure-copy', '失败轮', 'T-1799'),
    'collapseTiming': ('collapseTiming', '登记'),
    'foldedReplies': ('foldedReplies', '登记'),
}

REAL_FILES = (
    'src/设置页.light',
    'src/设置生效.light',
    'webui/settings.js',
    'webui/messages.js',
    'webui/app.js',
    'webui/index.html',
    'src/模型目录.light',
)

DISPOSAL_WORDS = ('本轮', '登记', '暂缓', '拒绝')


def _read_doc():
    with open(os.path.join(ROOT, DOC_REL), encoding='utf-8') as fh:
        return fh.read()


def check_doc(text):
    """纯校验：返回问题列表（空表示通过）。"""
    problems = []
    if len(text.encode('utf-8')) < 8000:
        problems.append('文档过短')
    for s in SECTIONS:
        if s not in text:
            problems.append('缺章节 %s' % s)
    for a in BASE_ANCHORS:
        if a not in text:
            problems.append('缺基线事实串 %s' % a)
    if '17 篇' not in text and '共 17' not in text:
        problems.append('缺 17 篇指南总数')
    # §1 段落内逐篇指南名 + 适用性
    s1 = text.find('## 1')
    s2 = text.find('## 2', s1 + 1)
    if s1 < 0 or s2 <= s1:
        problems.append('缺 ## 1 指南登记边界')
        sec1 = ''
    else:
        sec1 = text[s1:s2]
    for g in GUIDES:
        if g not in sec1:
            problems.append('§1 缺指南 %s' % g)
        else:
            line = next((ln for ln in sec1.splitlines() if g in ln), '')
            if not any(w in line for w in SUITABILITY):
                problems.append('指南 %s 未标适用性' % g)
    # §2 关键条目及处置
    s3 = text.find('## 3', s2 + 1)
    sec2 = text[s2:s3] if s2 >= 0 and s3 > s2 else ''
    for name, needles in KEY_ITEMS.items():
        for n in needles:
            if n not in sec2:
                problems.append('§2 缺关键条目/处置 %s(%s)' % (name, n))
    if '未落地能力' not in text and '降级' not in text:
        problems.append('缺降级口径')
    if '未核实' not in text or '未核实（' not in text:
        problems.append('缺「未核实（原因）」标注约定')
    # 至少 2 个真实文件路径
    real = [p for p in REAL_FILES if p in text and os.path.isfile(os.path.join(ROOT, p))]
    if len(real) < 2:
        problems.append('真实 lightharness 文件路径不足 2 个：%r' % real)
    # §5 本轮落地映射含实现卡
    s5 = text.find('## 5')
    sec5 = text[s5:] if s5 >= 0 else ''
    for card in ('T-1796', 'T-1797', 'T-1799'):
        if card not in sec5:
            problems.append('§5 缺落地卡 %s' % card)
    for w in DISPOSAL_WORDS:
        if w not in text:
            problems.append('缺处置词 %s' % w)
    return problems


def test_文档存在且够长():
    path = os.path.join(ROOT, DOC_REL)
    assert os.path.isfile(path), '缺增量清单：%s' % DOC_REL
    assert os.path.getsize(path) >= 8000, '清单过短：%d 字节' % os.path.getsize(path)


def test_静态校验全绿():
    problems = check_doc(_read_doc())
    assert not problems, '文档校验失败：%r' % problems


def test_十七篇指南逐篇登记():
    text = _read_doc()
    s1, s2 = text.find('## 1'), text.find('## 2')
    sec1 = text[s1:s2]
    missing = [g for g in GUIDES if g not in sec1]
    assert not missing, '缺指南：%r' % missing
    assert len(GUIDES) == 17


def test_关键条目与处置齐全():
    text = _read_doc()
    sec2 = text[text.find('## 2'):text.find('## 3')]
    for name, needles in KEY_ITEMS.items():
        for n in needles:
            assert n in sec2, '%s 缺 %s' % (name, n)


def test_真实文件路径存在():
    text = _read_doc()
    real = [p for p in REAL_FILES if p in text and os.path.isfile(os.path.join(ROOT, p))]
    assert len(real) >= 2, '真实路径不足：%r' % real


def test_反证_删除指南名判红():
    text = _read_doc()
    assert not check_doc(text)
    bad = text.replace('cordis-fiber-signal', '')
    problems = check_doc(bad)
    assert any('cordis-fiber-signal' in p for p in problems), problems


def test_反证_删除关键条目判红():
    text = _read_doc()
    bad = text.replace('collapseTiming', '').replace('foldedReplies', '')
    problems = check_doc(bad)
    assert any('collapseTiming' in p or 'foldedReplies' in p for p in problems), problems
    bad2 = text.replace('failure-copy', '').replace('失败轮', '')
    assert any('失败轮文案' in p for p in check_doc(bad2))


def test_反证_去掉基线tag判红():
    text = _read_doc()
    bad = text.replace('dsh-v0.4.1-alpha.1', '').replace('dsh-v0.4.0-rc.1', '')
    problems = check_doc(bad)
    assert any('dsh-v0.4.1-alpha.1' in p for p in problems), problems
    assert any('dsh-v0.4.0-rc.1' in p for p in problems), problems


def test_反证_删除章节判红():
    text = _read_doc()
    bad = text.replace('## 3 深读与落点', '## X 深读')
    bad = bad.replace('### 3.', '### X.')
    assert any('## 3' in p for p in check_doc(bad))
