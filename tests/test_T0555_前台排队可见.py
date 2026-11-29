# -*- coding: utf-8 -*-
"""T-0555：前台排队可见判据（202 不吞消息 / 常驻活动条 / 轮询不 60s 自杀）。

对齐 hive/tasks/T-0555.md 判据：
  1. node --check webui/app.js、webui/messages.js 全绿；
  2. 静态锚点：202 分支不再调用 rollbackTurn；活动条元素/渲染函数/轮询函数存在，
     且不再有 QUEUE_POLL_MAX_MS 的 60 秒收口；
  3. 行为：stub fetch 喂 202 → 用户气泡仍在、带「排队中 · 第 N 位」徽标、输入框为空；
  4. 行为：喂 /queue 忙+执行(步号/工具/心跳)+待办[2] → 活动条含「第 N 步」、两条待办
     摘要与「已等」；再喂空闲 → 活动条隐藏、轮询停止；重复渲染不累积节点；
  5. 行为：刷新页面语义（重新初始化后据 lh.session 恢复会话并拉 /queue 忙）→ 活动条
     自动出现；
  6. 反跑：把 202 分支改回 rollbackTurn → 用例 3 立红；删掉「加载即探测」→ 用例 5 立红。

实现说明（零依赖红线，照 T-0454/T-0490 的做法）：
  - DOM/存储/fetch 桩由本文件在运行时写进 tmp（`t0555_harness.js`），不引 jsdom；
  - 行为用例走真链路：eval 真实 messages.js + app.js，经 window.__lhTest 钩子驱动；
  - app.js 的测试钩子只在 window.__LH_TEST__ 为真时挂载（生产零暴露）。
"""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI = os.path.join(ROOT, 'webui')
APP_JS = os.path.join(WEBUI, 'app.js')
MESSAGES_JS = os.path.join(WEBUI, 'messages.js')
INDEX_HTML = os.path.join(WEBUI, 'index.html')
STYLE_CSS = os.path.join(WEBUI, 'style.css')
NODE_TIMEOUT = 90

# 反跑锚点（判据 6）
QUEUED_MARK_ANCHOR = 'markUserBubbleQueued(userBubble, 位置, text);'
LOAD_PROBE_ANCHOR = 'pollQueueOnce(id);                              // 立即探一次（切会话/202/刷新后马上可见）'
# 202 分支的起止（静态判据 2 在这里面找 rollbackTurn）
BRANCH_202_HEAD = 'if (resp.status === 202) {'
BRANCH_202_TAIL = 'startQueuedPoll(qsid);'


def _run_node(args, timeout=NODE_TIMEOUT):
    env = dict(os.environ)
    env['NODE_OPTIONS'] = ''
    proc = subprocess.run(['node'] + args, capture_output=True, timeout=timeout, env=env)
    return (proc.returncode,
            proc.stdout.decode('utf-8', errors='replace'),
            proc.stderr.decode('utf-8', errors='replace'))


# ---------------------------------------------------------------------
# 判据 1：语法
# ---------------------------------------------------------------------
def test_node语法检查():
    for path in (APP_JS, MESSAGES_JS):
        rc, out, err = _run_node(['--check', path])
        assert rc == 0, ('语法检查失败', path, out, err)


# ---------------------------------------------------------------------
# 判据 2：静态锚点
# ---------------------------------------------------------------------
def test_静态契约():
    src = open(APP_JS, 'r', encoding='utf-8').read()
    html = open(INDEX_HTML, 'r', encoding='utf-8').read()
    css = open(STYLE_CSS, 'r', encoding='utf-8').read()

    # 202 分支：不再回滚（吞消息的根因），改挂受理徽标 + 起轮询
    i = src.index(BRANCH_202_HEAD)
    j = src.index(BRANCH_202_TAIL, i)
    branch = src[i:j]
    assert 'rollbackTurn' not in branch, '202 分支仍在回滚用户气泡（吞消息）'
    assert 'markUserBubbleQueued' in branch, '202 分支缺「排队中 · 第 N 位」徽标'
    assert '排队中 · 第 ' in src, '缺受理徽标文案'

    # 活动条：DOM 在 index.html 建一次，渲染函数在 app.js
    for dom in ('queue-bar', 'queue-bar-run', 'queue-bar-run-text', 'queue-bar-stop',
                'queue-bar-head', 'queue-bar-list'):
        assert 'id="%s"' % dom in html, 'index.html 缺 #%s' % dom
    for fn in ('renderQueueBar', 'pollQueueOnce', 'startQueuedPoll', 'hideQueueBar'):
        assert 'function %s(' % fn in src, 'app.js 缺 %s' % fn
    for cls in ('.queue-bar', '.qb-item', '.qb-run', '.queued-badge'):
        assert cls in css, 'style.css 缺 %s' % cls

    # 轮询不许再有 60 秒寿命，也不许再拿 addSystem 当进度条刷屏
    assert 'QUEUE_POLL_MAX_MS' not in src, '轮询仍带 60s 上限（到点判死是误报）'
    assert '排队轮次仍在执行中' not in src, '仍在用 addSystem 刷「仍在执行中」这类无信息量提示'
    assert '超过 60 秒未返回结果' not in src, '仍保留「超过 60 秒」的假失败文案'
    # 待办/运行/停滞三段文案
    for token in ('运行中 ', '第 ', ' 步', '最近活动 ', '疑似卡住：', '无活动',
                  '已等 ', '剩余 ', '排队 '):
        assert token in src, ('缺活动条文案片段', token)


# ---------------------------------------------------------------------
# 行为测试 harness（判据 3/4/5/6）：node + DOM 桩 + 真文件
# ---------------------------------------------------------------------
_HARNESS_JS = r'''/* T-0555 行为 harness：手写最小 DOM 桩，跑真实 messages.js + app.js。 */
'use strict';
const fs = require('fs');
const path = require('path');

const appJsPath = process.argv[2];
const caseName = process.argv[3];

// ---------- DOM 桩 ----------
function makeClassList() {
  const set = new Set();
  return {
    add(c) { set.add(c); },
    remove(c) { set.delete(c); },
    toggle(c, force) {
      if (force === undefined) { set.has(c) ? set.delete(c) : set.add(c); }
      else if (force) set.add(c); else set.delete(c);
    },
    contains(c) { return set.has(c); }
  };
}

function makeEl(tag) {
  const handlers = {};
  const children = [];
  const el = {
    tagName: (tag || 'div').toUpperCase(),
    children: children,
    style: {},
    dataset: {},
    attrs: {},
    textContent: '',
    innerHTML: '',
    value: '',
    hidden: false,
    disabled: false,
    title: '',
    type: '',
    className: '',
    classList: makeClassList(),
    appendChild(c) { children.push(c); return c; },
    removeChild(c) { const i = children.indexOf(c); if (i >= 0) children.splice(i, 1); return c; },
    insertBefore(c) { children.push(c); return c; },
    remove() {},
    addEventListener(type, fn) { (handlers[type] = handlers[type] || []).push(fn); },
    removeEventListener() {},
    click() { (handlers.click || []).forEach(fn => fn({ target: el, stopPropagation() {}, preventDefault() {} })); },
    focus() {},
    select() {},
    setAttribute(k, v) { el.attrs[k] = v; },
    getAttribute(k) { return el.attrs[k] !== undefined ? el.attrs[k] : null; },
    removeAttribute() {},
    closest() { return null; },
    querySelector(sel) {
      const cls = String(sel || '').replace(/^\./, '');
      const stack = children.slice();
      while (stack.length) {
        const cur = stack.pop();
        if (cls && String(cur.className).indexOf(cls) >= 0) return cur;
        for (const x of (cur.children || [])) stack.push(x);
      }
      return null;
    },
    querySelectorAll() { return []; },
    contains() { return false; },
    scrollIntoView() {}
  };
  return el;
}

const elCache = new Map();
global.document = {
  getElementById(id) {
    if (!elCache.has(id)) elCache.set(id, makeEl('div'));
    return elCache.get(id);
  },
  createElement(tag) { return makeEl(tag); },
  createTextNode(t) { return { textContent: String(t) }; },
  addEventListener() {},
  removeEventListener() {},
  body: makeEl('body'),
  documentElement: makeEl('html'),
  querySelector() { return null; },
  querySelectorAll() { return []; }
};

Object.defineProperty(global, 'navigator', {
  value: { userAgent: 't0555-stub' }, configurable: true, writable: true
});
Object.defineProperty(global, 'location', {
  value: { search: '', protocol: 'http:', host: 'localhost:0', pathname: '/' },
  configurable: true, writable: true
});
global.localStorage = {
  _m: {},
  getItem(k) { return this._m[k] !== undefined ? this._m[k] : null; },
  setItem(k, v) { this._m[k] = String(v); },
  removeItem(k) { delete this._m[k]; }
};
global.window = global;
global.confirm = function () { return true; };
global.alert = function () {};
global.requestAnimationFrame = function (fn) { return setTimeout(fn, 0); };
global.matchMedia = function () { return { matches: false, addEventListener() {}, removeEventListener() {} }; };

// 判据 5：刷新页面语义——eval 之前就把「上次会话」写进存储
if (caseName === 'bootRestoresBusySession') global.localStorage.setItem('lh.session', 't0555-boot');

// fetch 桩
let fetchImpl = function () { return new Promise(function () {}); };
global.__lhSetFetcher = function (fn) { fetchImpl = fn; };
global.fetch = function (url, opts) { return fetchImpl(url, opts); };
global.__lhRequests = [];

function detail(msgs) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ '消息': msgs || [] }) });
}
function snapshot(obj) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(obj) });
}
global.__lhDetail = detail;
global.__lhSnapshot = snapshot;

const BUSY_SNAP = {
  '深度': 2, '消息数': 4, '忙': true, '占用秒': 137, '上限': 8, '超时秒': 600,
  '执行': { '编号': 1, '文本': '第一轮', '开始时刻': 0, '心跳时刻': 0,
    '心跳年龄秒': 3, '阶段': '工具执行', '步号': 7, '工具': 'bash', '状态': '执行中' },
  '待办': [
    { '编号': 2, '文本': '第一条排队消息：把 server 的队列接口补齐并回归', '状态': '排队中', '已等秒': 12 },
    { '编号': 3, '文本': '第二条排队消息', '状态': '排队中', '已等秒': 5 }
  ]
};

const IDLE_SNAP = {
  '深度': 0, '消息数': 4, '忙': false, '占用秒': 0, '上限': 8, '超时秒': 600,
  '执行': null, '待办': []
};

// 判据 5 的真实时序：页面一加载就要发请求，所以桩必须在 eval 之前就位
if (caseName === 'bootRestoresBusySession') {
  fetchImpl = function (url) {
    const u = String(url);
    if (u.indexOf('/api/sessions/') === 0 && u.indexOf('/queue') >= 0) return snapshot(BUSY_SNAP);
    if (u.indexOf('/api/sessions/') === 0) return detail([{ '角色': 'user', '内容': '跑一下' }]);
    return new Promise(function () {});
  };
}

global.__LH_TEST__ = true;
eval(fs.readFileSync(path.join(path.dirname(appJsPath), 'messages.js'), 'utf-8'));
eval(fs.readFileSync(appJsPath, 'utf-8'));
const T = global.__lhTest;
if (!T) { console.error('app.js 未挂载 __lhTest 钩子'); process.exit(1); }

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

function msgsRoot() { return document.getElementById('messages'); }
function rowsByClass(cls) {
  const out = [];
  (function walk(el) {
    for (const c of (el.children || [])) {
      if (String(c.className).indexOf(cls) >= 0) out.push(c);
      walk(c);
    }
  })(msgsRoot());
  return out;
}
function textOf(el) {
  let s = String(el.textContent || '') + ' ' + String(el.innerHTML || '');
  for (const c of (el.children || [])) s += ' ' + textOf(c);
  return s;
}
function allText() { return textOf(msgsRoot()).replace(/\s+/g, ' '); }
// 活动条在真实页面里是 #queue-bar 的子节点；DOM 桩按 id 平铺，这里按 id 拼回同一段文本
function barText() {
  return ['queue-bar-run-text', 'queue-bar-stop', 'queue-bar-head', 'queue-bar-list']
    .map(id => textOf(document.getElementById(id))).join(' ').replace(/\s+/g, ' ');
}

// ---------- 场景 ----------
const CASES = {
  // 判据 3：202 不再吞消息
  async queued202KeepsBubble() {
    global.__lhSetFetcher(function (url, opts) {
      const u = String(url);
      if (u.indexOf('/api/sessions/') === 0 && u.indexOf('/queue') >= 0) return snapshot(BUSY_SNAP);
      if (u.indexOf('/api/sessions/') === 0) return detail([]);
      return Promise.resolve({
        ok: true, status: 202,
        json: () => Promise.resolve({ '状态': '排队', '位置': 2, '会话': 't0555-q' })
      });
    });
    document.getElementById('input').value = 'echo hi';
    await T.sendMessage();
    await sleep(30);
    const users = rowsByClass('mrow user');
    if (!users.length) throw new Error('202 后用户气泡被抹掉了（又回到吞消息）');
    const t = textOf(users[0]);
    if (t.indexOf('echo hi') < 0) throw new Error('用户气泡里没有原文: ' + t);
    if (t.indexOf('排队中 · 第 2 位') < 0) throw new Error('缺「排队中 · 第 N 位」徽标: ' + t);
    if (document.getElementById('input').value !== '') {
      throw new Error('202 又把原文回填进输入框了: ' + document.getElementById('input').value);
    }
    if (T.state().streaming !== false) throw new Error('202 收口后 streaming 应为 false');
    if (allText().indexOf('服务不可达') >= 0) throw new Error('202 被当成失败处理了');
    T.stopQueuedPoll();
  },

  // 判据 4：活动条（运行段 + 队列段 + 空闲收口 + 不累积节点）
  async activityBar() {
    let snap = BUSY_SNAP;
    global.__lhSetFetcher(function (url) {
      const u = String(url);
      if (u.indexOf('/api/sessions/') === 0 && u.indexOf('/queue') >= 0) return snapshot(snap);
      if (u.indexOf('/api/sessions/') === 0) {
        return detail([{ '角色': 'user', '内容': '跑一下' }, { '角色': 'assistant', '内容': '好' }]);
      }
      return new Promise(function () {});
    });
    T.selectSession('t0555-bar');
    await sleep(80);

    const bar = document.getElementById('queue-bar');
    if (bar.hidden !== false) throw new Error('忙时活动条仍是隐藏的');
    let bt = barText();
    for (const token of ['运行中 137s', '第 7 步', 'bash', '最近活动 3s 前',
                         '排队 2 条', '已等 12s', '已等 5s', '剩余 588s']) {
      if (bt.indexOf(token) < 0) throw new Error('活动条缺「' + token + '」: ' + bt);
    }
    if (bt.indexOf('第一条排队消息：把 server 的队列接口补齐并回归'.slice(0, 20)) < 0) {
      throw new Error('待办只显示了位置没有文本摘要: ' + bt);
    }
    const list = document.getElementById('queue-bar-list');
    if (list.children.length !== 2) throw new Error('待办列表条数不对: ' + list.children.length);

    // 同一形态再渲染两次 → 节点复用，不累积
    T.renderQueueBar(BUSY_SNAP);
    T.renderQueueBar(BUSY_SNAP);
    if (list.children.length !== 2) {
      throw new Error('重复渲染累积了节点: ' + list.children.length);
    }
    if (String(list.children[0].textContent).indexOf('已等 12s') < 0) {
      throw new Error('复用节点没有更新文本: ' + list.children[0].textContent);
    }

    // 心跳停太久 → 红字 + 停止本轮
    const stale = JSON.parse(JSON.stringify(BUSY_SNAP));
    stale['执行']['心跳年龄秒'] = 90;
    T.renderQueueBar(stale);
    bt = barText();
    if (bt.indexOf('疑似卡住：90s 无活动') < 0) throw new Error('停滞没有红字提示: ' + bt);
    const stopBtn = document.getElementById('queue-bar-stop');
    if (stopBtn.hidden !== false) throw new Error('停滞时没有露出「停止本轮」');

    // 空闲 → 隐藏 + 轮询停止（连着两拍才算收口）
    snap = IDLE_SNAP;
    T.renderQueueBar(IDLE_SNAP);
    if (bar.hidden !== true) throw new Error('空闲时活动条没有隐藏');
    T.probeQueue('t0555-bar');
    await sleep(40);
    T.probeQueue('t0555-bar');
    await sleep(40);
    const ps = T.pollState();
    if (ps.id !== '' || ps.timer) throw new Error('空闲后轮询没停: ' + JSON.stringify(ps));
  },

  // 判据 5：刷新页面（重新初始化）→ 自动恢复会话并拉 /queue → 活动条出现
  async bootRestoresBusySession() {
    global.__lhSetFetcher(function (url) {
      const u = String(url);
      if (u.indexOf('/api/sessions/') === 0 && u.indexOf('/queue') >= 0) return snapshot(BUSY_SNAP);
      if (u.indexOf('/api/sessions/') === 0) {
        return detail([{ '角色': 'user', '内容': '跑一下' }]);
      }
      return new Promise(function () {});
    });
    await sleep(120);
    if (T.state().sessionId !== 't0555-boot') {
      throw new Error('刷新后没有恢复上次会话: ' + JSON.stringify(T.state()));
    }
    const bar = document.getElementById('queue-bar');
    if (bar.hidden !== false) throw new Error('刷新后服务端还在跑，活动条却没有出现');
    const bt = barText();
    if (bt.indexOf('第 7 步') < 0) throw new Error('刷新后活动条没有运行进度: ' + bt);
    T.stopQueuedPoll();
  },

  // 判据 4（历史回放）：排队回执画成 .sys，不进助手正文，也不进发给模型的历史
  async systemReplay() {
    const list = [
      { '角色': 'user', '内容': '[排队#3@1764000000] echo hi' },
      { '角色': 'system', '内容': '[排队中] echo hi' },
      { '角色': 'system', '内容': '[开始] echo hi' },
      { '角色': 'assistant', '内容': '好的，开始处理' }
    ];
    T.renderSessionHistory(list);
    const sysText = rowsByClass('sys').map(r => textOf(r)).join(' | ');
    if (sysText.indexOf('[排队中] echo hi') < 0 || sysText.indexOf('[开始] echo hi') < 0) {
      throw new Error('系统回执没有渲染成 .sys: ' + sysText);
    }
    const assistants = rowsByClass('mrow assistant');
    if (assistants.length !== 1) throw new Error('助手气泡数不对（回执混进正文了）: ' + assistants.length);
    if (textOf(assistants[0]).indexOf('排队') >= 0) throw new Error('回执混进了助手气泡: ' + textOf(assistants[0]));
    const users = rowsByClass('mrow user');
    if (users.length !== 1) throw new Error('用户气泡数不对: ' + users.length);
    const ut = textOf(users[0]);
    if (ut.indexOf('echo hi') < 0) throw new Error('用户原文丢了: ' + ut);
    if (ut.indexOf('[排队#3@') >= 0) throw new Error('排队标记没从用户气泡剥离: ' + ut);

    const hist = T.buildApiHistory(list);
    const roles = hist.map(h => h.role).join(',');
    if (roles !== 'user,assistant') throw new Error('对话历史混进了 system 回执: ' + roles);
    if (hist[0].content !== 'echo hi') throw new Error('回传历史的用户原文没去标记: ' + hist[0].content);
  }
};

(async function () {
  const fn = CASES[caseName];
  if (!fn) { console.error('未知场景: ' + caseName); process.exit(2); }
  try {
    await fn();
    console.log('CASE_OK ' + caseName);
    process.exit(0);
  } catch (e) {
    console.error('CASE_FAIL ' + caseName + ': ' + (e && e.message ? e.message : e));
    process.exit(1);
  }
})();
'''


def _run_case(tmp_path, case, app_src=None, tag='t0555'):
    src = app_src if app_src is not None else open(APP_JS, 'r', encoding='utf-8').read()
    app_copy = tmp_path / ('%s_%s_app.js' % (tag, case))
    app_copy.write_text(src, encoding='utf-8')
    (tmp_path / 'messages.js').write_text(
        open(MESSAGES_JS, 'r', encoding='utf-8').read(), encoding='utf-8')
    harness = tmp_path / ('%s_%s_harness.js' % (tag, case))
    harness.write_text(_HARNESS_JS, encoding='utf-8')
    return _run_node([str(harness), str(app_copy), case])


def _assert_case_ok(rc, out, err, case):
    assert rc == 0, ('行为用例失败', case, out[-800:], err[-800:])


# ---------------------------------------------------------------------
# 判据 3/4/5：行为
# ---------------------------------------------------------------------
def test_202不吞消息_气泡带排队徽标(tmp_path):
    rc, out, err = _run_case(tmp_path, 'queued202KeepsBubble')
    _assert_case_ok(rc, out, err, 'queued202KeepsBubble')
    assert 'CASE_OK' in out, out


def test_活动条显示运行进度与待办(tmp_path):
    rc, out, err = _run_case(tmp_path, 'activityBar')
    _assert_case_ok(rc, out, err, 'activityBar')
    assert 'CASE_OK' in out, out


def test_刷新页面后活动条自动出现(tmp_path):
    rc, out, err = _run_case(tmp_path, 'bootRestoresBusySession')
    _assert_case_ok(rc, out, err, 'bootRestoresBusySession')
    assert 'CASE_OK' in out, out


def test_历史回执渲染为系统提示(tmp_path):
    rc, out, err = _run_case(tmp_path, 'systemReplay')
    _assert_case_ok(rc, out, err, 'systemReplay')
    assert 'CASE_OK' in out, out


# ---------------------------------------------------------------------
# 判据 6：反跑（src 原文件不动，只喂变异副本）
# ---------------------------------------------------------------------
def test_反跑_202改回rollback_用例3立红(tmp_path):
    original = open(APP_JS, 'r', encoding='utf-8').read()
    assert original.count(QUEUED_MARK_ANCHOR) == 1, ('反跑锚点丢失或多处', QUEUED_MARK_ANCHOR)
    mutated = original.replace(
        QUEUED_MARK_ANCHOR,
        'rollbackTurn(isCommand ? "" : text); /* T-0555 反跑：改回吞消息 */', 1)
    rc, out, err = _run_case(tmp_path, 'queued202KeepsBubble', app_src=mutated, tag='t0555mutA')
    assert rc != 0, ('反跑失败：改回 rollbackTurn 后用例 3 仍通过（判据假绿！）', out[-800:], err[-800:])
    assert 'CASE_FAIL queued202KeepsBubble' in (out + err), (out, err)
    assert open(APP_JS, 'r', encoding='utf-8').read() == original, 'webui/app.js 被反跑污染'


def test_反跑_删掉加载即探测_用例5立红(tmp_path):
    original = open(APP_JS, 'r', encoding='utf-8').read()
    assert original.count(LOAD_PROBE_ANCHOR) == 1, ('反跑锚点丢失或多处', LOAD_PROBE_ANCHOR)
    mutated = original.replace(
        LOAD_PROBE_ANCHOR,
        '/* T-0555 反跑：加载即探测已删除 */', 1)
    rc, out, err = _run_case(tmp_path, 'bootRestoresBusySession', app_src=mutated, tag='t0555mutB')
    assert rc != 0, ('反跑失败：删掉加载即探测后用例 5 仍通过（判据假绿！）', out[-800:], err[-800:])
    assert 'CASE_FAIL bootRestoresBusySession' in (out + err), (out, err)
    assert open(APP_JS, 'r', encoding='utf-8').read() == original, 'webui/app.js 被反跑污染'
