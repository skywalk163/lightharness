# -*- coding: utf-8 -*-
"""T-0816 判据：工具调用批折叠（同批指令默认一条，点击展开细节）。

对齐卡面：
  a. 连续 3 次工具调用只占 1 个 `.mrow.tool` 批次行，批次内 3 张卡，默认折叠；
     点头部展开、再点收起，aria-expanded 同步；
  b. 中间插入助手正文 → 2 个批次，各含本批卡片；
  c. 并行结果晚到 → 回填原批次，不串到新批次；
  d. 失败 → 批次自动展开且状态 ✗；
  e. 回放路径与实时路径同口径；
  f. 静态锚点：默认折叠赋值、时间线先展开批次、批次样式存在。
"""
import os

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MESSAGES_JS = os.path.join(ROOT, 'webui', 'messages.js')
TOOL_CARD_JS = os.path.join(ROOT, 'webui', 'tool-card.js')
STYLE_CSS = os.path.join(ROOT, 'webui', 'style.css')

_CASES_JS = r'''
// 桩默认「innerHTML 只存串不清子节点」；本卡要按浏览器语义清屏
global.__lhStrictDom = true;

function assert(cond, msg) { if (!cond) throw new Error(msg); }

function msgRows() {
  return document.getElementById('messages').children;
}

function rowsWith(cls) {
  return msgRows().filter(function (r) {
    return String(r.className || '').indexOf(cls) >= 0;
  });
}

function addCall(id, name, params) {
  Messages.addToolCard({
    '种类': '工具调用', '工具名': name || 'bash',
    '参数': params || ('echo ' + id), '调用id': id, '轮次': 1
  });
}

function addResult(id, text, isError) {
  Messages.applyToolResult({
    '种类': '工具结果', '工具名': 'bash', '结果': text || ('ok ' + id),
    '错误': isError ? 'boom' : '', '是否错误': !!isError, '调用id': id
  });
}

function onlyGroup() {
  var groups = rowsWith('tool-group-row');
  assert(groups.length === 1, '应只有 1 个批次行，实际 ' + groups.length);
  return groups[0];
}

const CASES = {};

// a. 连续 3 次 → 1 行；默认折叠；点击展开/收起
CASES.threeCallsCollapseToOneRow = async function () {
  Messages.clear();
  addCall('c1'); addCall('c2'); addCall('c3');
  addResult('c1'); addResult('c2'); addResult('c3');

  var group = onlyGroup();
  var cards = group.querySelectorAll('.tool-card');
  assert(cards.length === 3, '批次内应有 3 张卡，实际 ' + cards.length);

  var body = group.querySelector('.tool-group-body');
  assert(body, '批次缺少 body');
  assert(body.hidden === true, '批次必须默认折叠（body.hidden=true）');

  var title = group.querySelector('.tool-group-title');
  assert(title && String(title.textContent).indexOf('执行了命令并已调用工具') >= 0,
    '批次头文案不对: ' + (title && title.textContent));
  var meta = group.querySelector('.tool-group-meta');
  assert(meta && String(meta.textContent).indexOf('3 条') >= 0,
    '批次头条数不对: ' + (meta && meta.textContent));

  var head = group.querySelector('.tool-group-head');
  assert(head && head.getAttribute('aria-expanded') === 'false', '初始 aria-expanded 应为 false');
  head.click();
  assert(body.hidden === false, '点击批次头后应展开');
  assert(head.getAttribute('aria-expanded') === 'true', '展开后 aria-expanded 应为 true');
  head.click();
  assert(body.hidden === true, '再点应收回');
  assert(head.getAttribute('aria-expanded') === 'false', '收回后 aria-expanded 应为 false');

  // 批次占一行：消息区只有 1 个 mrow
  assert(msgRows().length === 1, '3 次工具调用应只占 1 行，实际 ' + msgRows().length);
};

// b. 助手正文插入 → 两个批次各管各的
CASES.textBreaksTheBatch = async function () {
  Messages.clear();
  addCall('b1'); addResult('b1');

  var ar = Messages.beginAssistant();
  Messages.setAssistant(ar, '这一批已经跑完，下一批继续。');
  Messages.endAssistant(ar);

  addCall('b2'); addCall('b3'); addResult('b2'); addResult('b3');

  var groups = rowsWith('tool-group-row');
  assert(groups.length === 2, '正文后应另起一批，实际 ' + groups.length + ' 批');
  assert(groups[0].querySelectorAll('.tool-card').length === 1, '第一批应只有 1 张卡');
  assert(groups[1].querySelectorAll('.tool-card').length === 2, '第二批应有 2 张卡');
};

// c. 并行结果晚到：回填原批次，不串批
CASES.lateResultBackfillsOldGroup = async function () {
  Messages.clear();
  addCall('p1'); addCall('p2'); addResult('p1');   // p2 还挂着
  Messages.addUser('下一轮');
  addCall('p3'); addResult('p3');
  addResult('p2');                                  // 晚到的旧批次结果

  var groups = rowsWith('tool-group-row');
  assert(groups.length === 2, '应有两个批次，实际 ' + groups.length);
  var g1 = groups[0], g2 = groups[1];
  assert(String(g1.querySelector('.tool-group-meta').textContent).indexOf('2 条') >= 0,
    '第一批条数应为 2');
  assert(String(g2.querySelector('.tool-group-meta').textContent).indexOf('1 条') >= 0,
    '第二批条数应为 1');
  var g1glyph = g1.querySelector('.state-icon');
  assert(g1glyph && g1glyph.hidden === false && String(g1glyph.textContent) === '✓',
    '晚到结果必须把第一批收口为 ✓');
  var g1spin = g1.querySelector('.spinner');
  assert(g1spin && g1spin.hidden === true, '第一批已无运行中工具，spinner 应收起');
};

// d. 失败 → 批次自动展开 + ✗
CASES.errorAutoExpandsGroup = async function () {
  Messages.clear();
  addCall('e1'); addCall('e2');
  addResult('e1');
  addResult('e2', '命令失败', true);

  var group = onlyGroup();
  var body = group.querySelector('.tool-group-body');
  assert(body.hidden === false, '有失败时批次必须自动展开');
  var glyph = group.querySelector('.state-icon');
  assert(glyph && String(glyph.textContent) === '✗', '失败批次状态应为 ✗');
  var errCard = group.querySelectorAll('.tool-card').filter(function (c) {
    return c.dataset.callId === 'e2';
  })[0];
  assert(errCard && errCard.querySelector('.tool-body').hidden === false,
    '失败单卡自身也应展开（原契约）');
};

// e. 回放路径同口径
CASES.replayAlsoGroups = async function () {
  Messages.clear();
  Messages.renderHistory([
    { '角色': 'tool-call', '内容': JSON.stringify({ '工具名': 'bash', '参数': 'a', '调用id': 'r1' }) },
    { '角色': 'tool-result', '内容': JSON.stringify({ '工具名': 'bash', '结果': 'ok a', '调用id': 'r1', '是否错误': false }) },
    { '角色': 'tool-call', '内容': JSON.stringify({ '工具名': 'bash', '参数': 'b', '调用id': 'r2' }) },
    { '角色': 'tool-result', '内容': JSON.stringify({ '工具名': 'bash', '结果': 'ok b', '调用id': 'r2', '是否错误': false }) },
    { '角色': 'assistant', '内容': '两批命令都完成了。' }
  ]);

  var groups = rowsWith('tool-group-row');
  assert(groups.length === 1, '回放里连续 2 次工具应合成 1 批，实际 ' + groups.length);
  assert(groups[0].querySelectorAll('.tool-card').length === 2, '回放批次内应有 2 张卡');
  assert(groups[0].querySelector('.tool-group-body').hidden === true, '回放批次也应默认折叠');
  var assistants = rowsWith('assistant');
  assert(assistants.length === 1, '助手正文必须保留');
  // 桩的 innerHTML 只存串、不生成 textContent；按浏览器语义检查正文节点渲染串
  var mtext = assistants[0].querySelector('.mtext');
  assert(mtext && String(mtext.innerHTML).indexOf('两批命令都完成了') >= 0, '助手正文内容丢失');
};
'''


def _run(tmp_path, case):
    return run_case(tmp_path, _CASES_JS, case, tag='t0816group')


def test_三连工具合成一行且默认折叠(tmp_path):
    rc, out, err = _run(tmp_path, 'threeCallsCollapseToOneRow')
    assert rc == 0, ('三连工具未合成一行/默认折叠失效', out[-1600:], err[-1600:])


def test_正文插入后另起一批(tmp_path):
    rc, out, err = _run(tmp_path, 'textBreaksTheBatch')
    assert rc == 0, ('批次边界不对（正文后未另起一批）', out[-1600:], err[-1600:])


def test_晚到结果回填原批次(tmp_path):
    rc, out, err = _run(tmp_path, 'lateResultBackfillsOldGroup')
    assert rc == 0, ('晚到结果串批或未收口', out[-1600:], err[-1600:])


def test_失败自动展开(tmp_path):
    rc, out, err = _run(tmp_path, 'errorAutoExpandsGroup')
    assert rc == 0, ('失败批次未自动展开/状态不对', out[-1600:], err[-1600:])


def test_回放路径同样批折叠(tmp_path):
    rc, out, err = _run(tmp_path, 'replayAlsoGroups')
    assert rc == 0, ('回放路径未批折叠', out[-1600:], err[-1600:])


# ---------------------------------------------------------------------
# f. 静态锚点：默认折叠 + 时间线先展开 + 样式落点
# ---------------------------------------------------------------------
def test_静态_默认折叠与时间线展开锚点():
    messages = open(MESSAGES_JS, 'r', encoding='utf-8').read()
    tool_card = open(TOOL_CARD_JS, 'r', encoding='utf-8').read()
    css = open(STYLE_CSS, 'r', encoding='utf-8').read()

    assert '执行了命令并已调用工具' in messages, '批次头文案丢失'
    assert 'body.hidden = true;                       // 默认只露一行' in messages, \
        '批次必须默认折叠（反跑锚点：把这里改成 false 即应立红）'
    assert '__lhGroupItem' in messages, '晚到结果需要卡片上的批次归属引用'
    assert 'if (errors > 0 && group.body.hidden) setToolGroupOpen(group, true);' in messages, \
        '失败自动展开锚点丢失'

    assert '__lhOpenGroup' in tool_card, '时间线点击必须先展开批次'
    # 注释里也提到 scrollIntoView，按真实调用行比顺序
    call_open = tool_card.index('if (typeof el.__lhOpenGroup === "function") el.__lhOpenGroup();')
    call_scroll = tool_card.index('el.scrollIntoView({ behavior: "smooth", block: "center" });')
    assert call_open < call_scroll, '必须先展开批次再 scrollIntoView'

    for sel in ('.tool-group', '.tool-group-head', '.tool-group-body[hidden]',
                '.tool-group-list', '.tool-group.has-error'):
        assert sel in css, '缺少批次样式: ' + sel
