# -*- coding: utf-8 -*-
"""T-0740：队列区折叠（对标 dsh QueueDock）—— 一份队列、一个列表、默认可收。

判据：
  a. 空队列 → #queue-bar 与 #dock-list 都 hidden；
  b. 1 条 → 无计数头、直接显示那一行；
  c. 3 条 → 默认收起：#dock-list hidden、计数头含「排队 3 条」、aria-expanded=false；
  d. 点计数头 → 展开、aria-expanded=true，且**节点数仍是 3**（一条队列项只一个 li）；
  e. 同形态再渲染两次 → 节点数仍是 3（复用不累积）；
  f. 反跑：删掉 hidden 逻辑 → c 立红；把节点池翻倍（模拟第二份渲染）→ d 立红；
  g. 静态：计数头是 button + aria-expanded、qb-list 已删、dock-list 限高。
"""
import os

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
INDEX_HTML = os.path.join(ROOT, 'webui', 'index.html')
STYLE_CSS = os.path.join(ROOT, 'webui', 'style.css')

HIDDEN_ANCHOR = '    列表.hidden = 条数 >= 2 && !dockExpanded;'
POOL_ANCHOR = '    while (dockItems.length < rows.length) {'
POOL_SHRINK_ANCHOR = '    while (dockItems.length > rows.length) {'


def test_g_静态_唯一列表与可点键盘头():
    app = open(APP_JS, 'r', encoding='utf-8').read()
    html = open(INDEX_HTML, 'r', encoding='utf-8').read()
    css = open(STYLE_CSS, 'r', encoding='utf-8').read()
    assert 'id="queue-bar-list"' not in html, 'index.html 仍保留第二份列表容器'
    assert 'qb-item' not in app, 'app.js 仍在渲染 qb-item（同一队列两份 DOM）'
    assert '<button' in html and 'id="queue-bar-head"' in html and 'aria-expanded="false"' in html, \
        '计数头不是可点、键盘可达的 button'
    assert 'aria-controls="dock-list"' in html, '计数头没指向唯一列表'
    assert '.dock-list' in css and 'max-height: 180px' in css and 'overflow-y: auto' in css, \
        '展开后的列表没有限高滚动'
    assert 'list.hidden = 条数 >= 2' not in app  # 防写成无空格的假锚点
    assert HIDDEN_ANCHOR in app, 'hidden 切换锚点丢失'
    # 停止入口仍在；T-0811 起「插入」「停止任务」两个重复按钮删除
    assert 'id="queue-bar-stop"' in html, '禁止删除 #queue-bar-stop'
    for dom in ('steer-btn', 'task-stop-btn'):
        assert 'id="%s"' % dom not in html, 'T-0811 起应删除 #%s' % dom


_CASES_JS = r'''
function assert(cond, msg) { if (!cond) throw new Error(msg); }
function head() { return document.getElementById('queue-bar-head'); }
function list() { return document.getElementById('dock-list'); }
function bar() { return document.getElementById('queue-bar'); }
function text(el) {
  let s = String(el.textContent || '');
  for (const c of (el.children || [])) s += ' ' + text(c);
  return s;
}
// 桩按 id 平铺（#dock-list 不是 #queue-bar 的子节点），直接数唯一列表里的行；
// 同时用 document.getElementById('queue-bar-list') === null 钉死没有第二份 DOM。
function itemsInBar() {
  return (list().children || []).filter(c => String(c.className).indexOf('dock-item') >= 0);
}
function snap(n) {
  const todo = [];
  for (let i = 1; i <= n; i++) {
    todo.push({ '编号': i, '文本': '排队消息 ' + i, '状态': '排队中', '已等秒': i * 3 });
  }
  return { '忙': true, '占用秒': 7, '超时秒': 600,
    '执行': { '步号': 2, '工具': 'bash', '阶段': '执行中', '心跳年龄秒': 1 },
    '待办': todo };
}

const CASES = {
  // a. 空队列：什么都不画
  async emptyQueueHidden() {
    T.renderQueueBar({ '忙': false, '执行': null, '待办': [] });
    assert(bar().hidden === true, '空队列时活动条没隐藏');
    assert(list().hidden === true, '空队列时列表没隐藏');
    assert(head().hidden === true, '空队列时计数头没隐藏');
  },

  // b. 1 条：不画头，直接显示那一行
  async oneItemNoHead() {
    T.renderQueueBar(snap(1));
    assert(bar().hidden === false, '1 条时活动条应可见');
    assert(head().hidden === true, '1 条时不该画计数头');
    assert(list().hidden === false, '1 条时该直接显示行');
    assert(list().children.length === 1, '1 条时应只有 1 个 li: ' + list().children.length);
    assert(text(list()).indexOf('排队消息 1') >= 0, '行文本丢失: ' + text(list()));
  },

  // c. 3 条：默认收起，只留计数头
  async threeItemsCollapsedByDefault() {
    T.renderQueueBar(snap(3));
    assert(bar().hidden === false, '3 条时活动条应可见');
    assert(head().hidden === false, '3 条时计数头该出现');
    assert(head().textContent.indexOf('排队 3 条') >= 0, '计数头没写清条数: ' + head().textContent);
    assert(head().getAttribute('aria-expanded') === 'false', '默认应收起（aria-expanded=false）');
    assert(list().hidden === true, '3 条默认应收起列表');
    // 收起状态下节点仍在（展开不用重建）
    assert(list().children.length === 3, '收起不该删节点: ' + list().children.length);
    assert(itemsInBar().length === 3, '队列项在 DOM 里出现了 ' + itemsInBar().length + ' 次（应为 3）');
  },

  // d. 点计数头展开：一条队列项只一个 li
  async clickHeadExpands() {
    T.renderQueueBar(snap(3));
    head().click();
    assert(list().hidden === false, '点计数头后列表没展开');
    assert(head().getAttribute('aria-expanded') === 'true', '展开后 aria-expanded 应为 true');
    assert(head().textContent.indexOf('▴') >= 0, '展开后箭头没变: ' + head().textContent);
    assert(list().children.length === 3, '展开后应仍是 3 个 li: ' + list().children.length);
    assert(itemsInBar().length === 3, '展开后出现重复 li: ' + itemsInBar().length);
    head().click();
    assert(list().hidden === true && head().getAttribute('aria-expanded') === 'false',
      '再点一次应收起');
  },

  // e. 同形态重复渲染：节点复用不累积
  async rerenderReusesNodes() {
    T.renderQueueBar(snap(3));
    T.renderQueueBar(snap(3));
    T.renderDock({ '忙': true, '项': [] });   // dock 空 → 仍按 /queue 待办兜底
    assert(list().children.length === 3, '重复渲染累积节点: ' + list().children.length);
    assert(itemsInBar().length === 3, '重复渲染后队列项重复: ' + itemsInBar().length);
  },

  // 展开后目标与状态仍可见（服务端字段照抄，三态语义不变）
  async targetAndStateVisible() {
    const dock = { '忙': true, '项': [
      { '编号': 1, '文本': '转到下一步', '目标': 'next-step', '目标文案': '下一步',
        '状态': '排队中', '状态文案': '等待中', '可转移': false },
      { '编号': 2, '文本': '等下一轮', '目标': 'next-turn', '目标文案': '下一轮',
        '状态': '未生效', '状态文案': '未生效', '可转移': false }
    ] };
    T.renderDock(dock);
    head().click();
    const t = text(list());
    assert(t.indexOf('下一步') >= 0 && t.indexOf('下一轮') >= 0, '目标不可见: ' + t);
    assert(t.indexOf('等待中') >= 0 && t.indexOf('未生效') >= 0, '状态不可见: ' + t);
    assert(list().children.length === 2, 'dock 两项应只有两个 li: ' + list().children.length);
  }
};
'''


def _run(tmp_path, case, app_src=None, tag='t0739'):
    return run_case(tmp_path, _CASES_JS, case, app_src=app_src, tag=tag)


def _ok(tmp_path, case):
    rc, out, err = _run(tmp_path, case)
    assert rc == 0, (case, out[-900:], err[-900:])
    assert 'CASE_OK' in out, (case, out, err)


def test_a_空队列隐藏(tmp_path):
    _ok(tmp_path, 'emptyQueueHidden')


def test_b_一条不画头(tmp_path):
    _ok(tmp_path, 'oneItemNoHead')


def test_c_三条默认收起(tmp_path):
    _ok(tmp_path, 'threeItemsCollapsedByDefault')


def test_d_点头展开且一条一项(tmp_path):
    _ok(tmp_path, 'clickHeadExpands')


def test_e_重复渲染不累积(tmp_path):
    _ok(tmp_path, 'rerenderReusesNodes')


def test_g_展开后目标状态仍可见(tmp_path):
    _ok(tmp_path, 'targetAndStateVisible')


def test_f1_反跑_删hidden逻辑则c立红(tmp_path):
    original = open(APP_JS, 'r', encoding='utf-8').read()
    assert original.count(HIDDEN_ANCHOR) == 1, '反跑锚点丢失'
    mutated = original.replace(HIDDEN_ANCHOR, '    列表.hidden = false;  // T-0740 反跑', 1)
    rc, out, err = _run(tmp_path, 'threeItemsCollapsedByDefault', app_src=mutated, tag='t0739mutA')
    assert rc != 0, ('反跑失败：删掉 hidden 逻辑后 c 仍绿', out[-600:], err[-600:])


def test_f2_反跑_再渲染一份则d立红(tmp_path):
    original = open(APP_JS, 'r', encoding='utf-8').read()
    assert original.count(POOL_ANCHOR) == 1, '反跑锚点丢失'
    mutated = original.replace(POOL_ANCHOR,
                               '    while (dockItems.length < rows.length * 2) {  // T-0740 反跑：第二份渲染', 1)
    assert mutated.count(POOL_SHRINK_ANCHOR) == 1, '收缩锚点丢失'
    mutated = mutated.replace(POOL_SHRINK_ANCHOR,
                              '    while (dockItems.length > rows.length * 2) {', 1)
    rc, out, err = _run(tmp_path, 'clickHeadExpands', app_src=mutated, tag='t0739mutB')
    assert rc != 0, ('反跑失败：节点翻倍后 d 仍绿', out[-600:], err[-600:])
