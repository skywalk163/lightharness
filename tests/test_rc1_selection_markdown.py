# -*- coding: utf-8 -*-
"""T-1369：聊天选区 → Markdown（引用块 / 围栏代码 / 行内格式 / 列表 / 表格 / 跳过操作按钮 / 跨轮限域）+ 选区操作条。"""
import os
import subprocess

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI = os.path.join(ROOT, 'webui')
MESSAGES_JS = os.path.join(WEBUI, 'messages.js')
APP_JS = os.path.join(WEBUI, 'app.js')
STYLE_CSS = os.path.join(WEBUI, 'style.css')


def _node_check(path):
    proc = subprocess.run(['node', '--check', path], capture_output=True, timeout=60)
    return proc.returncode, proc.stdout.decode('utf-8', 'replace'), proc.stderr.decode('utf-8', 'replace')


def test_node语法检查():
    for path in (MESSAGES_JS, APP_JS):
        rc, out, err = _node_check(path)
        assert rc == 0, ('语法检查失败', path, out, err)


def test_静态契约():
    msg = open(MESSAGES_JS, 'r', encoding='utf-8').read()
    for token in ('selectionToMarkdown', 'sameTurnScope', 'clampToTurn', 'selectionToMarkdown: selectionToMarkdown'):
        assert token in msg, ('messages.js 缺选区转 Markdown 契约', token)
    app = open(APP_JS, 'r', encoding='utf-8').read()
    for token in ('selectionchange', '复制为 Markdown', '引用', 'selection-actions', 'selectionToMarkdown'):
        assert token in app, ('app.js 缺选区操作条契约', token)
    css = open(STYLE_CSS, 'r', encoding='utf-8').read()
    for token in ('.selection-actions', 'user-select: none', '-webkit-user-select: none'):
        assert token in css, ('style.css 缺选区操作条/不可选中样式契约', token)


_CASES_JS = r'''
function E(tag, cls, children, attrs) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (attrs) {
    for (const k in attrs) {
      if (k === 'href' || k === 'class' || k === 'data-lang' || k === 'alt' || k === 'src' || k === 'aria-level') {
        if (k === 'class') el.className = attrs[k];
        else el.setAttribute(k, attrs[k]);
      }
    }
  }
  (children || []).forEach(function (c) {
    if (typeof c === 'string') el.appendChild(document.createTextNode(c));
    else if (c) el.appendChild(c);
  });
  return el;
}
function mkRange(startNode, startOffset, endNode, endOffset, text) {
  const r = document.createRange();
  r.setStart(startNode, startOffset);
  r.setEnd(endNode, endOffset);
  r._text = text || '';
  r.toString = function () { return r._text; };
  return r;
}
function mkRootRange(rootEl, text) {
  const r = document.createRange();
  r.setStart(rootEl, 0);
  r.setEnd(rootEl, rootEl.children.length);
  r._text = text || '';
  r.toString = function () { return r._text; };
  return r;
}

const CASES = {
  // 1. 段落 + 行内格式还原
  async inlineFormat() {
    const p = E('p', '', [
      'Hello ',
      E('strong', '', ['bold']),
      ' and ',
      E('em', '', ['italic']),
      ' plus ',
      E('del', '', ['gone']),
      ' code ',
      E('code', '', ['x=1']),
      ' link ',
      E('a', '', ['site'], { href: 'https://example.com' })
    ]);
    const mrow = E('div', 'mrow assistant', [
      E('div', 'mbubble', [E('div', 'mtext', [p])])
    ]);
    const r = mkRootRange(p, 'Hello bold and italic plus gone code x=1 link site');
    const md = Messages.selectionToMarkdown(mrow, r);
    const want = 'Hello **bold** and *italic* plus ~~gone~~ code `x=1` link [site](https://example.com)';
    if (md !== want) throw new Error('inline md mismatch:\n' + md + '\nwant:\n' + want);
  },

  // 2. 选区只落在代码块第一行 → 提升为整块围栏代码，带语言且不含“复制”按钮
  async fencePromotion() {
    const code = E('code', 'language-python', ['print(1)\nprint(2)']);
    const cb = E('div', 'codeblock', [
      E('div', 'codeblock-head', [
        E('span', 'codeblock-lang', ['python']),
        E('button', 'code-copy', ['复制'])
      ]),
      E('pre', '', [code])
    ]);
    const mrow = E('div', 'mrow assistant', [
      E('div', 'mbubble', [E('div', 'mtext', [cb])])
    ]);
    const textNode = code.children[0];
    const r = mkRange(textNode, 0, textNode, 8, 'print(1)');
    const md = Messages.selectionToMarkdown(mrow, r);
    const want = '```python\nprint(1)\nprint(2)\n```';
    if (md !== want) throw new Error('fence mismatch:\n' + md + '\nwant:\n' + want);
    if (md.indexOf('复制') >= 0) throw new Error('代码块按钮文本不应进入 Markdown');
  },

  // 3. 列表 / 引用 / 表格（含 | 转义与表头分隔行）
  async listQuoteTable() {
    const ul = E('ul', '', [E('li', '', ['one']), E('li', '', ['two'])]);
    const ol = E('ol', '', [E('li', '', ['a']), E('li', '', ['b'])]);
    const quote = E('blockquote', '', [E('p', '', ['q1'])]);
    const table = E('table', 'md-table', [
      E('thead', '', [E('tr', '', [E('th', '', ['名称']), E('th', '', ['值'])])]),
      E('tbody', '', [E('tr', '', [E('td', '', ['a|b']), E('td', '', ['1'])])])
    ]);
    const mtext = E('div', 'mtext', [ul, ol, quote, table]);
    const mrow = E('div', 'mrow assistant', [E('div', 'mbubble', [mtext])]);
    const r = mkRootRange(mtext, 'onetwoa bq1名称值a|b1');
    const md = Messages.selectionToMarkdown(mrow, r);
    const want = '- one\n- two\n\n1. a\n2. b\n\n> q1\n\n| 名称 | 值 |\n| --- | --- |\n| a\\|b | 1 |';
    if (md !== want) throw new Error('block md mismatch:\n' + md + '\nwant:\n' + want);
  },

  // 4. 跳过 .msg-actions 操作按钮与 .msg-time 时间
  async skipActions() {
    const p = E('p', '', ['hello']);
    const mrow = E('div', 'mrow assistant', [
      E('div', 'mbubble', [
        E('div', 'mtext', [p]),
        E('div', 'msg-time', ['12:00']),
        E('div', 'msg-actions', [
          E('button', 'msg-act msg-copy', ['复制']),
          E('button', 'msg-act msg-regen', ['重新生成'])
        ])
      ])
    ]);
    const r = mkRootRange(mrow, 'hell');
    const md = Messages.selectionToMarkdown(mrow, r);
    if (md !== 'hello') throw new Error('actions leaked: ' + JSON.stringify(md));
  },

  // 5. 跨两轮助手消息：只输出起点所在轮，sameTurnScope 返回首轮
  async crossTurnClamp() {
    const root = E('div', '', []);
    const p1 = E('p', '', ['第一轮内容']);
    const p2 = E('p', '', ['第二轮内容']);
    const t1 = E('div', 'mrow assistant', [E('div', 'mbubble', [E('div', 'mtext', [p1])])]);
    const t2 = E('div', 'mrow assistant', [E('div', 'mbubble', [E('div', 'mtext', [p2])])]);
    root.appendChild(t1);
    root.appendChild(t2);
    const r = mkRange(p1.children[0], 0, p2.children[0], 2, '第一轮内容第二轮');
    const scope = Messages.sameTurnScope(r, root);
    if (scope !== t1) throw new Error('sameTurnScope 应取起点所在首轮');
    const md = Messages.clampToTurn(r, root);
    if (md !== '第一轮内容') throw new Error('跨轮应只取首轮: ' + JSON.stringify(md));
    const md2 = Messages.selectionToMarkdown(root, r);
    if (md2 !== '第一轮内容') throw new Error('selectionToMarkdown 跨轮应只取首轮: ' + JSON.stringify(md2));
  },

  // 6. 行为：选区 → 操作条出现 → 复制 Markdown / 引用入草稿（不发送）→ Esc / 点击外部 / 清空隐藏
  async selectionActionsBehavior() {
    const messages = document.getElementById('messages');
    messages.children.length = 0;
    const p = E('p', '', ['回答正文']);
    const mrow = E('div', 'mrow assistant', [
      E('div', 'mbubble', [
        E('div', 'mtext', [p]),
        E('div', 'msg-actions', [E('button', 'msg-act msg-copy', ['复制'])])
      ])
    ]);
    messages.appendChild(mrow);
    const input = document.getElementById('input');
    input.value = '';

    let copied = null;
    navigator.clipboard = {
      writeText: function (t) { copied = t; return Promise.resolve(); }
    };
    let fetchCount = 0;
    global.__lhSetFetcher(function () { fetchCount++; return Promise.reject(new Error('no')); });

    const textNode = p.children[0];
    const r = mkRange(textNode, 0, textNode, 4, '回答正文');
    global.__lhSetSelection(r);
    document.dispatch('selectionchange');
    const bar = T.selectionActions();
    if (!bar) throw new Error('操作条未创建');
    if (bar.hidden !== false) throw new Error('选区非空时操作条应显示');
    if (T.selectionMarkdown() !== '回答正文') throw new Error('缓存 Markdown 不对: ' + T.selectionMarkdown());
    const copyBtn = bar.querySelector('.selection-copy');
    const quoteBtn = bar.querySelector('.selection-quote');
    if (!copyBtn || !quoteBtn) throw new Error('操作条按钮缺失');
    if (copyBtn.textContent !== '复制为 Markdown') throw new Error('复制按钮文案不对: ' + copyBtn.textContent);
    if (quoteBtn.textContent !== '引用') throw new Error('引用按钮文案不对: ' + quoteBtn.textContent);

    // 复制为 Markdown
    copyBtn.click();
    await sleep(10);
    if (copied !== '回答正文') throw new Error('剪贴板内容不对: ' + JSON.stringify(copied));
    if (copyBtn.textContent !== '已复制') throw new Error('复制反馈文案不对: ' + copyBtn.textContent);

    // 引用：已有草稿 → 空行后追加逐行 "> "
    input.value = '已有草稿';
    document.dispatch('selectionchange');
    if (bar.hidden !== false) throw new Error('重新选区后操作条应显示');
    quoteBtn.click();
    const want = '已有草稿\n\n> 回答正文';
    if (input.value !== want) throw new Error('引用草稿不对: ' + JSON.stringify(input.value));
    if (fetchCount !== 0) throw new Error('引用不应触发发送请求');
    if (!bar.hidden) throw new Error('引用后操作条应隐藏');

    // Esc 隐藏
    global.__lhSetSelection(r);
    document.dispatch('selectionchange');
    if (bar.hidden) throw new Error('Esc 前操作条应显示');
    document.dispatch('keydown', { key: 'Escape' });
    if (!bar.hidden) throw new Error('Esc 后操作条应隐藏');

    // 点击外部隐藏
    global.__lhSetSelection(r);
    document.dispatch('selectionchange');
    if (bar.hidden) throw new Error('点击外部前操作条应显示');
    document.dispatch('mousedown', { target: document.createElement('div') });
    if (!bar.hidden) throw new Error('点击外部后操作条应隐藏');

    // 清空选区隐藏
    global.__lhSetSelection(r);
    document.dispatch('selectionchange');
    if (bar.hidden) throw new Error('清空前操作条应显示');
    global.__lhSetSelection(null);
    document.dispatch('selectionchange');
    if (!bar.hidden) throw new Error('清空选区后操作条应隐藏');
  }
};
'''


def _run(tmp_path, case):
    return run_case(tmp_path, _CASES_JS, case, tag='rc1sel')


def _assert_case(tmp_path, case):
    rc, out, err = _run(tmp_path, case)
    assert rc == 0, (out[-1200:], err[-1200:])
    assert 'CASE_OK' in out, out


def test_行内格式还原(tmp_path):
    _assert_case(tmp_path, 'inlineFormat')


def test_代码块提升围栏(tmp_path):
    _assert_case(tmp_path, 'fencePromotion')


def test_列表引用表格(tmp_path):
    _assert_case(tmp_path, 'listQuoteTable')


def test_跳过操作按钮(tmp_path):
    _assert_case(tmp_path, 'skipActions')


def test_跨轮限域(tmp_path):
    _assert_case(tmp_path, 'crossTurnClamp')


def test_选区操作条行为(tmp_path):
    _assert_case(tmp_path, 'selectionActionsBehavior')
