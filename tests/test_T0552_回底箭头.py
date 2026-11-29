# -*- coding: utf-8 -*-
"""T-0552 消息区「回到底部」浮动箭头 —— 静态契约判据。

前端无浏览器测试环境，沿用 T-0454 的静态断言手法：
  - index.html：按钮存在、初始 hidden、aria-hidden 配合；
  - style.css：绝对定位在消息区右下、hidden 真 display:none、窄屏不压输入框；
  - messages.js：粘性阈值 80 不被改动、离底 120 才显示、scroll 监听、点击回底。
关键反证（旧实现必红）：全仓没有 to-bottom 控件，也没有 120px 显示/红点提示。
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
        return fh.read()


def test_index_有回底按钮且初始隐藏():
    h = _read('webui/index.html')
    assert 'id="to-bottom"' in h, '消息区没有回底按钮'
    assert 'class="to-bottom"' in h, '回底按钮缺少样式钩子'
    assert 'hidden' in h[h.index('id="to-bottom"') - 120:h.index('id="to-bottom"') + 220], \
        '回底按钮必须初始 hidden'
    assert 'aria-hidden="true"' in h[h.index('id="to-bottom"'):h.index('id="to-bottom"') + 220], \
        '隐藏按钮要配 aria-hidden，避免读屏读到'
    assert 'to-bottom-dot' in h, '按钮上缺少未读红点'


def test_style_绝对定位且隐藏态不挡点击():
    c = _read('webui/style.css')
    start = c.index('.to-bottom {')
    block = c[start:c.index('}', start) + 1]
    assert 'position: absolute' in block, '回底按钮必须绝对定位在消息区右下'
    assert 'z-index' in block, '需要高于消息但低于输入框/弹层的层级'
    assert '.to-bottom[hidden]' in c and 'display: none' in c, 'hidden 必须真的 display:none'
    assert 'scroll-behavior: smooth' in c, '不许去掉消息区平滑滚动'
    # 窄屏断点内要收小/贴边，避免压输入框
    mobile = c[c.index('@media (max-width: 640px)'):]
    assert '.to-bottom' in mobile, '窄屏没有适配回底按钮'


def test_messages_粘性阈值不变且接上显示与点击():
    s = _read('webui/messages.js')
    assert 'function stickToBottom' in s, '原有粘性滚动入口被删了'
    assert 'function updateToBottomBtn' in s, '缺少离底距离驱动的显示/隐藏'
    assert 'max - 80' in s, '原有 80px 粘性阈值被改动'
    assert 'TO_BOTTOM_SHOW_GAP = 120' in s, '离底超过 120px 才显示的判据缺失'
    assert 'addEventListener("scroll"' in s and 'passive: true' in s, \
        '没有 passive scroll 监听'
    assert 'markUnreadWhileUp' in s, '上翻不跟随时没有红点提示'
    assert 'scrollHeight' in s and 'scrollTo' in s, '点击按钮没有回到底部'
    assert 'resetScrollHint' in s, '切会话/清空时没有重置回底箭头'
