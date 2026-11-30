# -*- coding: utf-8 -*-
"""T-0571 状态栏：顶栏定宽稳态化 + 底部三段计量条 —— 静态契约判据。

前端无浏览器测试环境，沿用 T-0552 / T-0454 的静态断言手法（只读 index.html /
style.css / app.js，不起 DOM）：
  1. 顶栏瘦身：`#topbar` 内不再有 turn-timer / turn-tps / phase-chip / stats；
  2. 定宽稳态：`#topbar` nowrap + overflow hidden + height 44px，右区控件定宽；
  3. 状态栏：`#statusbar` 在 composer-foot 之后、恰好三段（三个 pill 按钮）+ 上下文圆环节点，
     flex 弹性布局（无固定 px 列宽）、高 28px、数字槽 ch 定宽；
  4. 读数唯一化：`#ctx-usage` 已离开 composer-foot（并入状态栏第三段），
     压缩按钮进第三段弹层（不再占条上位置）；
  5. 渲染契约：app.js 有 renderStatusbar、k/M 压缩格式与 `—` 占位，
     200ms 计时只写状态栏（updateTurnTimer 内不再引用 turn-timer），
     旧的 #stats 写入分支已删除。

反证（旧实现必红）：改造前的 index.html 里 `#topbar` 同时含 stats / phase-chip /
turn-timer，且 composer-foot 里含 ctx-usage。
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 顶栏里必须消失的四个读数节点（T-0571 需求 1）
TOPBAR_BANNED = ('id="turn-timer"', 'id="turn-tps"', 'id="phase-chip"', 'id="stats"')


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
        return fh.read()


def _slice(text, start_marker, end_marker):
    """取 [start_marker, end_marker) 之间的原文；缺任一锚点直接判失败。"""
    assert start_marker in text, '缺少锚点：%s' % start_marker
    start = text.index(start_marker)
    assert end_marker in text[start:], '缺少结束锚点：%s' % end_marker
    end = text.index(end_marker, start)
    return text[start:end]


def _css_block(css, selector):
    """取某条 CSS 声明的块体（selector { ... }），找不到即失败。"""
    m = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', css)
    assert m, 'style.css 缺少规则：%s' % selector
    return m.group(1)


# ---------------------------------------------------------------------
# 1. 顶栏瘦身：读数节点不得留在 #topbar 内
# ---------------------------------------------------------------------

def test_顶栏不再含读数节点():
    html = _read('webui/index.html')
    topbar = _slice(html, '<header id="topbar">', '</header>')
    for banned in TOPBAR_BANNED:
        assert banned not in topbar, '顶栏仍在渲染读数节点 %s（读数必须下移状态栏）' % banned
    # 顶栏要留的「变化慢」部件
    for keep in ('id="subtitle"', 'id="session-title"', 'id="model-badge"', 'id="status"'):
        assert keep in topbar, '顶栏少了必须保留的部件 %s' % keep
    # 计划角标收进会话标题 chip 作前缀图标，不再单独占位（chip 区 = 标题 chip 到模型徽标之间）
    chip = _slice(topbar, '<span class="session-title-chip"', 'id="model-badge"')
    assert 'id="plan-chip"' in chip, '计划中角标没有收进会话标题 chip 作前缀'
    assert 'id="session-title-text"' in chip, '会话标题缺少正文槽（ellipsis 要落在正文上）'


def test_顶栏布局硬约束():
    css = _read('webui/style.css')
    block = _css_block(css, '#topbar')
    assert 'flex-wrap: nowrap' in block, '顶栏必须 nowrap（挤不下就换行是位移的根因）'
    assert 'overflow: hidden' in block, '顶栏必须 overflow:hidden，溢出裁掉而不是撑开'
    assert 'height: 44px' in block, '顶栏高度必须固定 44px'
    right = _css_block(css, '.topbar-right')
    assert 'margin-left: auto' in right, '右区必须 margin-left:auto 顶到最右'
    assert 'flex: 0 0 auto' in right, '右区容器不许被压缩'
    # 右区五件套 + 连接状态点的定宽槽
    assert 'min-width: 92px' in _css_block(css, '.status'), '连接状态槽要 min-width:92px'
    for sel, width in (('#perm-preset', '96px'), ('#sandbox-mode', '120px'),
                       ('#approvals-btn', '78px'), ('#settings-btn', '78px'),
                       ('#rp-toggle', '78px')):
        block = _css_block(css, sel)
        assert ('width: %s' % width) in block, '%s 缺固定 width:%s' % (sel, width)
        assert 'flex: 0 0' in block.replace('0 0 auto', '0 0'), '%s 必须 flex:0 0 固定' % sel


# ---------------------------------------------------------------------
# 2. 底部状态栏：位置、三段、圆环、定宽网格
# ---------------------------------------------------------------------

def test_状态栏位置在三段之后且挂在输入区底部():
    html = _read('webui/index.html')
    composer = _slice(html, '<footer id="composer">', '</footer>')
    assert 'id="statusbar"' in composer, '状态栏必须挂在 #composer 内'
    assert composer.index('class="composer-foot"') < composer.index('id="statusbar"'), \
        '状态栏必须在 composer-foot 之后（输入区最底部）'
    # T-0581 段式骨架：恰好三段（三个 pill 按钮，data-sb-pill 定位）+ 上下文圆环节点
    assert html.count('data-sb-pill="') == 3, \
        '状态栏应为三段计量条，实际 %d 段' % html.count('data-sb-pill="')
    for kind in ('activity', 'usage', 'context'):
        assert 'data-sb-pill="%s"' % kind in html, '缺少第 %s 段' % kind
    assert 'id="ctx-ring"' in html, '缺少上下文圆环节点'
    assert 'id="ctx-pct"' in html, '缺少上下文百分比节点'
    for anchor in ('id="phase-label"', 'id="turn-elapsed"', 'id="sb-turns"',
                   'id="sb-steps"', 'id="sb-total"', 'id="sb-cache"'):
        assert anchor in html, '状态栏缺少读数槽 %s' % anchor


def test_状态栏弹性布局与等宽数字():
    css = _read('webui/style.css')
    block = _css_block(css, '#statusbar')
    assert 'display: flex' in block, '状态栏必须 flex 布局（不许固定 px 列宽）'
    assert 'grid-template-columns' not in block, '状态栏退回 grid 固定列宽会按像素硬裁'
    assert '230px' not in css, '还有旧的 230px 定宽列（窗口一窄就裁数字）'
    assert 'height: 28px' in block, '状态栏高度必须 28px'
    assert 'border-top: 1px' in block, '状态栏要有 1px 上边框'
    # 段：能缩、能省略、不撑开邻居（旧 .sb-tail 那种右对齐+隐藏会从左侧裁掉 $）
    seg = _css_block(css, '.sb-pill')
    assert 'min-width: 0' in seg, '.sb-pill 必须 min-width:0，否则不允许收缩'
    assert 'white-space: nowrap' in seg, '状态栏段内必须单行'
    label = _css_block(css, '.sb-pill-label')
    assert 'text-overflow: ellipsis' in label and 'min-width: 0' in label, \
        '.sb-pill-label 必须能省略（只允许整段文案被裁，不许裁半个数字）'
    assert '.sb-tail' not in css, '旧的 .sb-tail（右对齐+overflow:hidden）还在，会从左侧裁 $'
    # .num 等宽数字：tabular-nums + 数字槽 ch 定宽
    num = _css_block(css, '.num')
    assert 'tabular-nums' in num, '.num 必须 font-variant-numeric: tabular-nums'
    assert '@media (max-width: 1200px)' in css, '缺 <1200px 断点（服务地址/模型名让位）'
    assert '@media (max-width: 1100px)' in css, '缺 <1100px 降级断点（让位轮/步）'


# ---------------------------------------------------------------------
# 3. 读数唯一化：ctx-usage 离开 composer-foot，压缩按钮并入状态栏
# ---------------------------------------------------------------------

def test_上下文用量与压缩按钮已并入状态栏():
    html = _read('webui/index.html')
    # composer-foot 到 statusbar 之间（旧位置）不得再出现用量/压缩
    foot = _slice(html, '<div class="composer-foot">', '<div id="statusbar"')
    assert 'id="ctx-usage"' not in foot, '#ctx-usage 仍在 composer-foot（读数重复未消除）'
    assert 'id="compact-btn"' not in foot, '压缩按钮仍在 composer-foot'
    # 两者都在状态栏（上下文在第三段按钮里，压缩在第三段的弹层里）
    bar = _slice(html, '<div id="statusbar"', '<div id="model-popover"')
    assert 'id="ctx-usage"' in bar, '#ctx-usage 没有并入状态栏'
    dialog = _slice(html, '<div id="sb-dialog"', '<div id="model-popover"')
    assert 'id="compact-btn"' in dialog, '压缩按钮没有并入上下文档的弹层'
    assert 'id="compact-btn"' not in _slice(html, '<div id="statusbar"', '<div id="sb-dialog"'), \
        '压缩按钮又回到状态栏条上了（会重新挤掉读数）'
    # 右侧「统计」明细表是对账用的，一张都不许删
    assert 'id="rp-stats"' in html and '<h4>统计</h4>' in html, \
        '右侧工具面板的「统计」明细表被删了（那是对账用的，不是重复展示）'


# ---------------------------------------------------------------------
# 4. 渲染契约：renderStatusbar / 占位 / 200ms 只写状态栏
# ---------------------------------------------------------------------

def test_app_有renderStatusbar且缺字段显占位():
    js = _read('webui/app.js')
    fmt = _read('webui/statusbar-format.js')
    assert 'function renderStatusbar(' in js, '缺少 renderStatusbar(stats)'
    assert 'renderStatusbar(s);' in js, '统计帧没有走 renderStatusbar'
    # T-0581：格式规则搬到 statusbar-format.js（node 可单测），app.js 里只留同名薄包装
    assert 'LHStatusFormat' in js, 'app.js 没有接上 statusbar-format.js'
    assert '.toFixed(1)' in fmt and '"k"' in fmt, '≥1e3 没有按 k（1 位小数）压缩'
    assert '.toFixed(1)' in fmt and '"M"' in fmt, '≥1e6 没有按 M（1 位小数）压缩'
    assert 'SB_PLACEHOLDER' in js and 'SB_PLACEHOLDER = "—"' in js, '缺字段没有 — 占位常量'
    # 取数口径：轮次数/步数/速率/累计四桶/缓存命中率/上下文使用率/花费 + T-0582 的时序与三桶
    for key in ('轮次数', '步数', '速率', '累计输入', '累计输出', '缓存命中率', '上下文使用率', '花费',
                '输出速度', '累计缓存命中率', '累计步数', '模型用时秒', '工具用时秒', '首token秒',
                '系统提示词token', '工具定义token', '对话消息token'):
        assert key in js, '状态栏没消费统计帧字段 %s' % key
    # 旧的顶栏统计串写入分支必须删除
    assert 'statsEl' not in js, '仍有写顶栏 #stats 的旧分支（读数应只在状态栏）'


def test_200ms计时与阶段只写状态栏槽():
    js = _read('webui/app.js')
    m = re.search(r'function updateTurnTimer\(\)\s*\{.*?\n  \}', js, re.S)
    assert m, '找不到 updateTurnTimer 函数体'
    body = m.group(0)
    assert 'turn-timer' not in body, '200ms 计时仍在引用顶栏 #turn-timer 节点'
    assert 'turnElapsedEl' in body, '200ms 计时没有写状态栏秒数槽'
    assert 'setInterval(updateTurnTimer, 200)' in js, '200ms 计时周期被改动'
    # 阶段渲染只写定宽槽，不再拼「阶段 + 秒数」的可变长文案到顶栏
    phase = re.search(r'function renderPhase\(\)\s*\{.*?\n  \}', js, re.S)
    assert phase, '找不到 renderPhase 函数体'
    pbody = phase.group(0)
    assert 'phaseChipEl' not in pbody, 'renderPhase 仍在写顶栏 #phase-chip'
    assert 'phaseLabelEl' in pbody and 'sbPillActivityEl' in pbody, \
        'renderPhase 没有写状态栏阶段槽 / stale 判色'
    # 空闲态：段① 显「就绪」（不隐藏整段）
    assert '"就绪"' in js, '空闲态没有「就绪」文案'
    # 不许用 setInterval 重建 DOM：计时回调里不得出现 innerHTML/appendChild
    for fn in (body, pbody):
        assert 'innerHTML' not in fn and 'appendChild' not in fn, \
            '计时/阶段回调在重建 DOM（只许改文本与 classList）'


def test_零依赖静态资源未被破坏():
    html = _read('webui/index.html')
    assert '<script src="http' not in html and 'cdn' not in html.lower(), \
        'index.html 引了外部脚本（零依赖红线）'
    assert 'fonts.googleapis' not in html, '引了外部字体（零依赖红线）'