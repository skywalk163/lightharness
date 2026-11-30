# -*- coding: utf-8 -*-
"""T-0581 状态栏 v2：三段 pill + 点击弹层（照 deepseek-harness）—— 静态契约判据。

现场病灶（用户截图，1280 宽）：一条 27px 的条里塞了 10 个读数 + 压缩按钮，
`13.5 tok` 缺了 `/s`（右端被裁）、`0.29146` 缺了 `$`（左端被裁）——
固定 px 列 + 两端 overflow:hidden，把数字裁在中间；详情只能靠 hover 的 title。

本卡判据（前端无浏览器环境，沿用 T-0552 / T-0571 的静态断言手法）：
  1. 结构：`#statusbar` 里恰好三个 `<button data-sb-pill>`，各带 aria-haspopup /
     aria-expanded；压缩按钮不在条上（进第三段弹层）；唯一一个 `#sb-dialog[role=dialog]`；
  2. 布局：`#statusbar` 是 flex、没有固定 px 列宽；只有文案尾部可省略；
     数字槽上不许出现 overflow:hidden（那就是"裁半个数字"的来源）；
  3. 交互：点开/再点关、Esc 关闭、点外部关闭、同刻只开一个；只有被截断才挂 title；
  4. 取数：段① 速率读 `输出速度`（解码时段口径），段② 命中率读 `累计缓存命中率`，
     段③ 三桶读 `系统提示词token / 工具定义token / 对话消息token`；缺键时整行不显示。

反证（旧实现必红）：改造前 `#statusbar` 是 `grid-template-columns: 230px ...`，
压缩按钮在条里，`#sb-dialog` 不存在，`fmtStatusNum` 规则内联在 app.js。
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PILL_KINDS = ('activity', 'usage', 'context')

# 九个既有读数槽：T-0572 / T-0575 都在按 id 断言，改名等于把老判据一起废掉
LEGACY_SLOTS = ('phase-label', 'turn-elapsed', 'sb-turns', 'sb-steps',
                'sb-total', 'sb-cache', 'ctx-pct', 'ctx-ring', 'turn-tps')

NUMERIC_SLOTS = ('#turn-tps', '#sb-total', '#sb-cache', '#sb-turns', '#sb-steps', '.sb-ctx-pct')


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
        return fh.read()


def _slice(text, start_marker, end_marker):
    assert start_marker in text, '缺少锚点：%s' % start_marker
    start = text.index(start_marker)
    assert end_marker in text[start:], '缺少结束锚点：%s' % end_marker
    end = text.index(end_marker, start)
    return text[start:end]


def _css_block(css, selector):
    m = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', css)
    assert m, 'style.css 缺少规则：%s' % selector
    return m.group(1)


# ---------------------------------------------------------------------
# 1. 结构：三个按钮 + 一个弹层
# ---------------------------------------------------------------------

def test_状态栏恰好三个可点段():
    html = _read('webui/index.html')
    bar = _slice(html, '<div id="statusbar"', '<div id="sb-dialog"')
    assert bar.count('data-sb-pill="') == 3, '状态栏应为三段，实际 %d 段' % bar.count('data-sb-pill="')
    for kind in PILL_KINDS:
        m = re.search(r'<button[^>]*data-sb-pill="%s"[^>]*>' % kind, bar)
        assert m, '缺少第 %s 段的按钮' % kind
        tag = m.group(0)
        assert 'type="button"' in tag, '%s 段必须是 button（键盘可开，不是 div 模拟）' % kind
        assert 'aria-haspopup="dialog"' in tag, '%s 段缺 aria-haspopup' % kind
        assert 'aria-expanded="false"' in tag, '%s 段初态 aria-expanded 应为 false' % kind
        assert 'class="sb-pill' in tag, '%s 段没有 sb-pill 外壳' % kind
    for slot in LEGACY_SLOTS:
        assert 'id="%s"' % slot in bar, '状态栏缺少既有读数槽 #%s（老判据按它找节点）' % slot


def test_弹层唯一且压缩按钮不在条上():
    html = _read('webui/index.html')
    assert html.count('id="sb-dialog"') == 1, '弹层节点必须唯一（同一时刻只开一个）'
    dialog = _slice(html, '<div id="sb-dialog"', '<div id="model-popover"')
    assert 'role="dialog"' in dialog, '弹层缺 role="dialog"'
    assert 'hidden' in dialog.split('>')[0], '弹层初始必须 hidden'
    assert 'id="sb-dialog-details"' in dialog and 'id="sb-dialog-value"' in dialog, \
        '弹层缺标题值/明细表节点'
    # 压缩按钮：在弹层里，不在条上（条上每多一个控件就多一次硬裁）
    assert 'id="compact-btn"' in dialog, '压缩按钮没有进第三段弹层'
    bar = _slice(html, '<div id="statusbar"', '<div id="sb-dialog"')
    assert 'id="compact-btn"' not in bar, '压缩按钮还挂在状态栏条上'
    assert 'id="sb-cost"' not in html, '花费还在条上（应移进 Token 用量弹层）'


# ---------------------------------------------------------------------
# 2. 布局：flex + 只裁文案 + 数字槽不裁
# ---------------------------------------------------------------------

def test_状态栏是弹性布局且没有固定列宽():
    css = _read('webui/style.css')
    block = _css_block(css, '#statusbar')
    assert 'display: flex' in block, '状态栏必须 flex（固定 px 列宽是硬裁的根）'
    assert 'grid-template-columns' not in block, '状态栏仍是 grid 固定列宽'
    assert '230px' not in css and '250px' not in css, '还留着旧的定宽列（230/250px）'
    assert 'height: 28px' in block, '状态栏高度必须 28px（28 是 dsh 同款单行高）'
    for kind, sel in (('activity', '.sb-pill'), ('usage', '.sb-pill-label')):
        assert _css_block(css, sel)


def test_只有文案尾部可省略且数字槽不被裁():
    css = _read('webui/style.css')
    label = _css_block(css, '.sb-pill-label')
    assert 'text-overflow: ellipsis' in label, '段内文案没有省略号（旧版裁掉半截也没提示）'
    assert 'min-width: 0' in label, '.sb-pill-label 缺 min-width:0，flex 下无法收缩'
    assert 'white-space: nowrap' in label, '段内必须单行'
    pill = _css_block(css, '.sb-pill')
    assert 'min-width: 0' in pill and 'flex: 0 1 auto' in pill, \
        '.sb-pill 必须可收缩（min-width:0 + flex:0 1 auto）'
    # 数字槽：定宽、右对齐、绝不 overflow:hidden（那就会裁在数字中间）
    for sel in NUMERIC_SLOTS:
        block = _css_block(css, sel)
        assert 'overflow: hidden' not in block, '%s 上有 overflow:hidden，会裁掉半个数字' % sel
        assert 'min-width' in block, '%s 缺 ch 定宽（宽度随位数变会推着邻居跳）' % sel
    assert '.sb-tail' not in css, '旧的 .sb-tail（右对齐+hidden，从左裁掉 $）还在'


def test_窄屏是整项让位而不是裁切():
    css = _read('webui/style.css')
    assert '@media (max-width: 1100px)' in css, '缺 1100px 降级断点'
    assert '@media (max-width: 900px)' in css, '缺 900px 降级断点'
    narrow = css[css.index('@media (max-width: 900px)'):]
    assert '.sb-tps' in narrow and 'display: none' in narrow, \
        '900px 以下速率没有整项让位（会挤成半个数字）'
    assert '.sb-cache-wrap' in narrow, '900px 以下缓存命中没有整项让位'


# ---------------------------------------------------------------------
# 3. 交互：点开/关闭/只开一个/截断才出 title
# ---------------------------------------------------------------------

def test_弹层开合与唯一性():
    js = _read('webui/app.js')
    assert 'function openStatDialog(' in js, '缺少 openStatDialog(kind)'
    assert 'function closeStatDialog(' in js, '缺少 closeStatDialog()'
    assert 'function initStatDialog(' in js, '缺少 initStatDialog（事件绑定入口）'
    assert 'initStatDialog();' in js, 'initStatDialog 没有被调用（弹层永远打不开）'
    assert "document.addEventListener(\"pointerdown\"" in js, '缺"点外部关闭"'
    assert 'Escape' in js, '缺 Esc 关闭'
    # 同刻只开一个：打开新段先收起旧段
    assert 'aria-expanded", "false"' in js, '开新段时没有收起旧段的 aria-expanded'
    # 截断才挂 title
    assert 'function setClippedTip(' in js, '缺少"只截断才挂 title"的判断函数'
    assert 'scrollWidth > el.clientWidth' in js, 'title 判断没按实际截断来'
    # 滚动/resize 后关闭，但弹层内部滚动不算
    assert 'sb-dialog' in _slice(js, 'function initStatDialog(', '\n  }\n'), \
        '滚动/resize 关闭逻辑没有排除弹层内部滚动'


def test_渲染入口与三桶取数():
    js = _read('webui/app.js')
    assert 'function renderStatusbar(' in js, '缺少 renderStatusbar(stats)'
    assert 'renderStatusbar(s);' in js, '统计帧没有走 renderStatusbar'
    assert 'function renderStatDialog(' in js, '缺少弹层正文渲染'
    assert 'STAT_DIALOG_KINDS' in js, '段名/标题没有集中定义'
    # 段① 速率走"输出速度"（T-0582 的解码时段口径），不许再只读"速率"
    assert '["输出速度", "速率"]' in js, '段① 没有优先读 输出速度'
    assert '["累计缓存命中率", "缓存命中率"]' in js, '段② 没有优先读 累计缓存命中率'
    for key in ('累计步数', '模型用时秒', '工具用时秒', '首token秒',
                '系统提示词token', '工具定义token', '对话消息token'):
        assert key in js, '弹层没消费统计帧字段 %s' % key
    # 缺键整行不显示：行构造函数对空值必须 return（不是塞 — 占位行）
    row = _slice(js, 'function sbDialogRow(', 'function sbDialogRowNum(')
    assert 'return' in row and 'appendChild' in row, 'sbDialogRow 没有"空值不建行"的逻辑'
    # 花费带 $ 与四位小数（规则在 statusbar-format.js）
    fmt = _read('webui/statusbar-format.js')
    assert '"$" + n.toFixed(4)' in fmt, '花费没有 $ 前缀 + 四位小数'
    assert 'fmtTps' in fmt and 'tok/s' in fmt, '速率格式缺单位'
