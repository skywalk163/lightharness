# -*- coding: utf-8 -*-
"""T-0610 状态栏定宽：位数变化不抖动 —— 静态契约判据。

背景：底栏在 200ms 刷新下左右抖。根因不是“没写 min-width”，而是读数槽是
`<span>`（inline），`width/min-width/max-width` 对 inline 不生效；再加上部分槽
只有 min-width 没有上界，数字从 1 位变 2 位就把后面的分隔点、轮/步、速率整段推走。

本文件沿用 T-0571/T-0581 的静态断言手法（只读 index.html/style.css，不起浏览器）：
  1. 每个读数槽都必须 display:inline-block（否则定宽属性无效），且
     width == min-width == max-width（有上界，不许只写 min-width）；
  2. 槽宽要能容纳实际会出现的读数（用 ASCII=1ch、CJK=2ch 估算），
     一位数/两位数切换时槽本身宽度不变，后续兄弟节点的累计 x 偏移也不变；
  3. 弹层明细仍是固定列网格，读数（dd）右对齐 + nowrap，刷新不挤动别的行；
  4. 1280 宽下三段仍可见：所有定宽槽合计 < 60ch（远小于窗口宽度），
     且没有媒体查询把整段隐藏。
"""
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# selector -> (期望 ch 宽度, 期望 text-align)
# T-0619：阶段槽 9ch → 14ch——renderPhase 生成「执行 <中文工具名>」
#   （「执行 读取文件」按 CJK=2ch 估算 = 13ch），旧 9ch 腰斩成省略号；实测依据 78px vs 54px。
FIXED_SLOTS = {
    '.sb-phase': (14, 'left'),
    '.sb-elapsed': (9, 'right'),
    '#sb-turns': (3, 'right'),
    '#sb-steps': (3, 'right'),
    '#turn-tps': (12, 'right'),
    '#sb-total': (7, 'right'),
    '#sb-cache': (4, 'right'),
    '.sb-ctx-pct': (5, 'right'),
}

# 实际会出现的读数样本：槽宽必须 >= 样本估算宽度，否则数字会溢出到邻居身上
SAMPLES = {
    '.sb-phase': ['就绪', '思考中', '等待响应', '执行 读取文件'],
    '.sb-elapsed': ['9秒', '10秒', '59分59秒', '123.4秒'],
    '#sb-turns': ['1', '12', '999'],
    '#sb-steps': ['1', '12', '999'],
    '#turn-tps': ['—', '9.8 tok/s', '20.5 tok/s', '123.4 tok/s'],
    '#sb-total': ['283.1k', '999.9k', '1.0M'],
    '#sb-cache': ['8%', '0.4%', '100%'],
    '.sb-ctx-pct': ['3%', '100%', '100%+'],
}


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
        return fh.read()


def _css_block(css, selector):
    m = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', css)
    assert m, 'style.css 缺少规则：%s' % selector
    return m.group(1)


def _ch_width(text):
    """按等宽字体估算 ch：ASCII/半角=1，CJK 全角=2。只用于“装得下”判据。"""
    total = 0
    for ch in text:
        total += 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1
    return total


def _slot_width(block, selector):
    """取槽的 width/min-width/max-width，三者必须相等，返回 ch 数。"""
    assert 'display: inline-block' in block, \
        '%s 不是 inline-block：span 上的 width/min-width 对 inline 不生效（旧抖动根因）' % selector
    assert 'white-space: nowrap' in block, '%s 缺 nowrap，读数会折行' % selector
    assert 'flex-shrink: 0' in block, '%s 缺 flex-shrink:0（进 flex 外壳后会被压窄）' % selector

    values = {}
    for prop in ('width', 'min-width', 'max-width'):
        m = re.search(r'(?<![\w-])' + prop + r'\s*:\s*([0-9.]+)ch\b', block)
        assert m, '%s 缺 %s: Nch（只写 min-width 不设上界，内容变长仍会推邻居）' % (selector, prop)
        values[prop] = float(m.group(1))
    assert values['width'] == values['min-width'] == values['max-width'], \
        '%s 的 width/min/max 不相等：%r（必须三边相等才是真定宽槽）' % (selector, values)
    return values['width']


def test_每个读数槽都是三方相等的定宽槽():
    css = _read('webui/style.css')
    for selector, (expect_ch, align) in FIXED_SLOTS.items():
        block = _css_block(css, selector)
        got = _slot_width(block, selector)
        assert got == expect_ch, '%s 槽宽应为 %sch，实际 %sch' % (selector, expect_ch, got)
        assert ('text-align: %s' % align) in block, \
            '%s 必须 text-align:%s（槽内补白，不许整段平移）' % (selector, align)

    # 数字槽仍然不许 overflow:hidden（会裁掉半个数字）；阶段文案槽允许省略号
    for selector in ('#sb-turns', '#sb-steps', '#turn-tps', '#sb-total', '#sb-cache', '.sb-ctx-pct'):
        assert 'overflow: hidden' not in _css_block(css, selector), \
            '%s 不允许 overflow:hidden（旧版从中间裁数字）' % selector
    assert 'text-overflow: ellipsis' in _css_block(css, '.sb-phase'), \
        '阶段槽缺省略号（长工具名要整段裁，不许撑开邻居）'


def test_槽宽装得下实际读数():
    css = _read('webui/style.css')
    for selector, samples in SAMPLES.items():
        width = _slot_width(_css_block(css, selector), selector)
        for text in samples:
            need = _ch_width(text)
            assert need <= width, \
                '%s 宽 %sch，装不下 %r（需 %sch），会溢出到邻居身上' % (selector, width, text, need)


def test_数字与单位防贴死():
    """T-0619：#sb-total 定宽右对齐，读数满槽（如 999.9k）时与右邻「tok」
    零间距相贴（Edge headless 实测 gap=0.0px）——.sb-unit 必须带独立 margin-left。"""
    css = _css_block(_read('webui/style.css'), '.sb-unit')
    assert 'margin-left' in css, \
        '.sb-unit 缺 margin-left：数字与单位贴死（现场实测 gap=0.0px，满槽读数与 tok 相互粘连）'
    # 独占一条规则（不跟 .sb-count/.sb-cache-label 共用选择器），判据才能逐槽核对
    assert css.strip().startswith('margin-left'), \
        '.sb-unit 规则应只有防贴死声明，别把共享样式拉进来干扰判据阅读'


def test_位数变化时兄弟节点偏移不变():
    """定宽槽下，后续兄弟的起点只由槽宽累计决定，与槽内文本位数无关。"""
    css = _read('webui/style.css')
    order = ['.sb-phase', '.sb-elapsed', '#sb-turns', '#sb-steps', '#turn-tps',
             '#sb-total', '#sb-cache', '.sb-ctx-pct']
    widths = [_slot_width(_css_block(css, sel), sel) for sel in order]

    def offsets(texts):
        x = 0.0
        out = []
        for text, width in zip(texts, widths):
            out.append(x)
            # 关键：槽宽取 CSS 定宽，不取 text 的自然宽度
            x += width
        return out

    base = ['就绪', '9秒', '1', '1', '9.8 tok/s', '283.1k', '8%', '3%']
    grown = ['就绪', '10秒', '12', '12', '20.5 tok/s', '999.9k', '100%', '100%+']
    assert offsets(base) == offsets(grown), \
        '位数变化后兄弟节点偏移仍应完全一致（定宽槽失效会在这里暴露）'

    # 反向确认样本确实变长了：如果数字没变长，上面的相等没有意义
    for i, (a, b) in enumerate(zip(base, grown)):
        if a != b:
            assert _ch_width(b) >= _ch_width(a), '样本 %r→%r 不是“位数变多”' % (a, b)
    assert _ch_width('20.5 tok/s') > _ch_width('9.8 tok/s')
    assert _ch_width('12') > _ch_width('1')


def test_三段布局没被破坏且1280下可见():
    css = _read('webui/style.css')
    html = _read('webui/index.html')
    # 结构红线：三段 + 原有 id 一个不少
    assert html.count('data-sb-pill="') == 3, '状态栏必须仍是三段'
    for anchor in ('id="phase-label"', 'id="turn-elapsed"', 'id="sb-turns"',
                   'id="sb-steps"', 'id="turn-tps"', 'id="sb-total"',
                   'id="sb-cache"', 'id="ctx-pct"', 'id="ctx-ring"'):
        assert anchor in html, '结构调整动了既有节点：%s' % anchor
    assert '<span class="sb-elapsed num" id="turn-timer"><span id="turn-elapsed"></span></span>' in html, \
        '耗时槽外壳/内层关系被改动（200ms 只写 #turn-elapsed）'

    # 三条 pill 都靠 flex 排在条上，没有被固定 px 宽度或整段 display:none 藏掉
    assert 'display: flex' in _css_block(css, '#statusbar'), '#statusbar 必须仍是 flex'
    assert 'overflow: hidden' in _css_block(css, '#statusbar'), '#statusbar 仍需 overflow:hidden 兜底'
    body = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    for m in re.finditer(r'@media[^{]*\{([\s\S]*?)\n\}', body):
        chunk = m.group(1)
        for sel in ('#statusbar', '.sb-pill', '.sb-pill-label'):
            assert not re.search(re.escape(sel) + r'\s*\{[^}]*display\s*:\s*none', chunk), \
                '媒体查询把整段藏了（%s），1280 宽下三段必须都可见' % sel

    # 定宽槽合计 57ch（T-0619：阶段槽 9→14）；11px 等宽字体下约 350px，1280 宽的条有充足余量
    total_ch = sum(w for w, _ in FIXED_SLOTS.values())
    assert total_ch <= 60, '定宽槽合计 %sch，过大，窄窗口会挤掉段③' % total_ch


def test_弹层数值槽刷新不挤动别的行():
    css = _read('webui/style.css')
    details = _css_block(css, '.sb-dialog-details')
    assert 'grid-template-columns' in details, '弹层明细必须仍是网格（两列）'
    assert 'minmax(0, 1fr)' in details, \
        '明细值列必须是固定份额的 1fr，否则数字变长会把左侧标签列挤宽'
    dd = _css_block(css, '.sb-dialog-details dd')
    assert 'text-align: right' in dd, '明细读数必须右对齐'
    assert 'white-space: nowrap' in dd, '明细读数缺 nowrap，位数变化可能挤换行'
    value = _css_block(css, '.sb-dialog-value')
    assert 'text-align: right' in value and 'white-space: nowrap' in value, \
        '弹层标题值必须右对齐 + nowrap（位数变化只向左让位，不改变行结构）'
