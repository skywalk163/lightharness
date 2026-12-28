# -*- coding: utf-8 -*-
"""T-0621：前端行为测试共用 DOM 桩 harness（零依赖）。

背景
----
T-0454 / T-0490 原先各自在测试文件里内嵌一份手写 node DOM 桩；桩与 app.js
逐步脱节（缺 window.addEventListener、statusbar-format.js 未加载等），行为测试
假死。本模块把「DOM 桩 + 最小浏览器 API 面 + 假时钟 + fetch/SSE 桩 + 加载顺序」
抽成单一实现，`test_T0454`、`test_T0490` 与后续新卡复用，禁止再各写一份。

红线（对齐任务卡）：
  - 零依赖：不引 jsdom / playwright / happy-dom，不 npm install；
  - 不用 try/catch 吞 eval 异常换绿；桩缺什么补什么；
  - `Element.closest` 保持返回 null，不伪造 DOM 树；
  - 桩能报告「app.js 用到了但桩没实现」的 API 名（见 `__lhMissing` 注册表
    与自检反跑用例）。

用法（测试文件）::

    from tests.webui_harness import run_case, WEBUI_DIR

    cases_js = r'''
    const CASES = { async myCase() { ... } };
    '''
    rc, out, err = run_case(tmp_path, cases_js, 'myCase')

T-0744 增补（性能判据用，默认不生效）::

    · `document.createDocumentFragment()`（真实 API，桩此前没有）；
    · 桩的 `innerHTML` 赋值按 DOM 语义**替换**子节点（清屏不再留旧行）；
    · `__lhPerfEnable(el, perNode)` 打开「强制布局成本模型」：读活树 scrollHeight/clientHeight
      记一次布局并按其节点数计费，布局未失效不重复计费；`__lhPerfReset()`/`__lhPerf.inserts`
      给出活树插入次数与强制布局次数（纯结构计数，与被测代码等价性无关）。
"""
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI_DIR = os.path.join(ROOT, 'webui')

APP_JS = os.path.join(WEBUI_DIR, 'app.js')
MESSAGES_JS = os.path.join(WEBUI_DIR, 'messages.js')
TOOL_CARD_JS = os.path.join(WEBUI_DIR, 'tool-card.js')
STATUSBAR_FORMAT_JS = os.path.join(WEBUI_DIR, 'statusbar-format.js')

NODE_TIMEOUT = 60

# 真实浏览器里存在、桩需要补齐的最小 API 面（卡面点名清单）。
# 每项在 prelude 里以 `__lhApi('<name>')` 登记，自检可据此反跑定位缺哪个 API。
_KNOWN_APIS = (
    'window.addEventListener', 'window.removeEventListener', 'window.scrollTo',
    'ResizeObserver', 'IntersectionObserver', 'getComputedStyle', 'performance.now',
    'window.history.replaceState', 'window.innerWidth', 'window.innerHeight',
    'FileReader',
)


def _prelude_js(omit_apis=()):
    """生成共用桩 JS 前奏。

    :param omit_apis: 要从桩里移除的 API 名（自检反跑用）；移除后 app.js 调用
        到对应位置会抛原生 TypeError，错误信息里带 API 名，便于定位。
    """
    omit = set(omit_apis)
    has = lambda name: name not in omit

    listener_block = ''
    if has('window.addEventListener') and has('window.removeEventListener'):
        listener_block = """
global.addEventListener = function (type, fn) {
  (global.__lhWinHandlers = global.__lhWinHandlers || {})[type] =
    ((global.__lhWinHandlers[type] || []).concat([fn]));
};
global.removeEventListener = function () {};
"""
    elif has('window.addEventListener'):
        listener_block = """
global.addEventListener = function () {};
"""

    history_block = ''
    if has('window.history.replaceState'):
        history_block = """
global.history = { replaceState: function () {}, pushState: function () {} };
"""

    inner_size_block = ''
    if has('window.innerWidth') and has('window.innerHeight'):
        inner_size_block = """
global.innerWidth = 1024;
global.innerHeight = 768;
"""

    scrollto_block = ''
    if has('window.scrollTo'):
        scrollto_block = 'global.scrollTo = function () {};'

    observer_classes = ''
    if has('ResizeObserver'):
        observer_classes += """
global.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
"""
    if has('IntersectionObserver'):
        observer_classes += """
global.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} };
"""

    computed_style_block = ''
    if has('getComputedStyle'):
        computed_style_block = """
global.getComputedStyle = function () {
  return { getPropertyValue: function () { return ''; }, cssText: '' };
};
"""

    performance_block = ''
    if has('performance.now'):
        performance_block = """
global.performance = { now: function () { return Date.now(); } };
"""

    filereader_block = ''
    if has('FileReader'):
        filereader_block = """
global.FileReader = class {
  readAsDataURL() { if (this.onload) this.onload({ target: { result: '' } }); }
  readAsText() { if (this.onload) this.onload({ target: { result: '' } }); }
};
"""

    return r'''/* T-0621 共用桩前奏：假时钟 + DOM 桩 + 最小浏览器 API 面 + fetch/SSE 桩。 */
'use strict';
const fs = require('fs');
const path = require('path');

// ---------- 缺桩 API 注册表：app.js 用到而桩没实现的名字记到这里 ----------
global.__lhMissing = [];
global.__lhApi = function (name) { global.__lhMissing.push(name); };

// ---------- 假时钟 ----------
let __lhNow = 1000000;
global.Date.now = function () { return __lhNow; };
global.__lhAdvance = function (ms) { __lhNow += ms; };

// ---------- 控制台捕获：自检据此判定有无「未加载」类告警 ----------
global.__lhConsoleErrors = [];
(function () {
  function wrap(orig, level) {
    return function () {
      const msg = Array.prototype.map.call(arguments, function (a) {
        return (a && a.message) ? a.message : String(a);
      }).join(' ');
      global.__lhConsoleErrors.push({ level: level, msg: msg });
      if (orig && orig.apply) orig.apply(console, arguments);
    };
  }
  console.error = wrap(console.error, 'error');
  console.warn = wrap(console.warn, 'warn');
})();

// ---------- DOM 桩 ----------
function makeClassList(el) {
  const set = new Set();
  return {
    add(c) { set.add(c); },
    remove(c) { set.delete(c); },
    toggle(c, force) {
      if (force === undefined) { set.has(c) ? set.delete(c) : set.add(c); }
      else if (force) set.add(c); else set.delete(c);
    },
    contains(c) { return set.has(c); },
    _set: set
  };
}

function _selMatches(c, sel) {
  if (!sel) return false;
  if (sel[0] === '.') { return String(c.className || '').indexOf(sel.slice(1)) >= 0; }
  return String(c.tagName || '').toLowerCase() === String(sel).toLowerCase();
}
function _findDescendant(el, sel, all) {
  const out = [];
  const stack = (el.children || []).slice();
  while (stack.length) {
    const c = stack.pop();
    if (_selMatches(c, sel)) {
      if (!all) return c;
      out.push(c);
    }
    (c.children || []).forEach(function (x) { stack.push(x); });
  }
  return all ? out : null;
}

function makeEl(tag) {
  const handlers = {};
  const children = [];
  const el = {
    tagName: (tag || 'div').toUpperCase(),
    nodeType: 1,
    nodeValue: null,
    parentNode: null,
    children: children,
    style: {},
    dataset: {},
    attrs: {},
    _text: '',
    _html: '',
    value: '',
    hidden: false,
    disabled: false,
    title: '',
    type: '',
    className: '',
    files: [],
    _scrollTop: 0,
    _scrollHeight: 0,
    _clientHeight: 0,
    classList: null,
    handlers: handlers,
    appendChild(c) {
      // T-0744：DocumentFragment 语义 —— 插入时把子节点搬进活树（浏览器行为），
      //   并且只算「一次插入」（性能判据的活树插入计数据此区分批处理与逐条）。
      if (c && c.__lhFragment) {
        (c.children || []).forEach(function (x) {
          children.push(x);
          x.parentNode = el;
          if (el.__lhOwner) x.__lhOwner = el.__lhOwner;
        });
        if (el.__lhOwner && el.__lhOwner.on) { el.__lhOwner.inserts += 1; el.__lhOwner.dirty = true; }
        return c;
      }
      children.push(c);
      if (c && typeof c === 'object') c.parentNode = el;
      if (el.__lhOwner) {
        c.__lhOwner = el.__lhOwner;
        if (el.__lhOwner.on) { el.__lhOwner.inserts += 1; el.__lhOwner.dirty = true; }
      }
      return c;
    },
    removeChild(c) { const i = children.indexOf(c); if (i >= 0) { children.splice(i, 1); if (c) c.parentNode = null; } __lhTouch(el); return c; },
    insertBefore(c) { children.push(c); if (c && typeof c === 'object') c.parentNode = el; if (el.__lhOwner) c.__lhOwner = el.__lhOwner; __lhTouch(el); return c; },
    remove() {},
    addEventListener(type, fn) { (handlers[type] = handlers[type] || []).push(fn); },
    removeEventListener() {},
    // T-0841：键盘类行为测试要能派发事件（桩此前只实现了 click；keydown 无从触发）
    dispatch(type, evt) {
      const e = Object.assign({}, evt || {});
      e.target = e.target || el;
      e.defaultPrevented = !!e.defaultPrevented;
      if (!e.preventDefault) e.preventDefault = function () { e.defaultPrevented = true; };
      if (!e.stopPropagation) e.stopPropagation = function () {};
      (handlers[type] || []).forEach(function (fn) { fn(e); });
      return e;
    },
    click() { (handlers.click || []).forEach(fn => fn({ target: el, stopPropagation() {}, preventDefault() {} })); },
    focus() {},
    select() {},
    setAttribute(k, v) { el.attrs[k] = v; },
    getAttribute(k) { return el.attrs[k] !== undefined ? el.attrs[k] : null; },
    // 卡面要求：closest 保持返回 null，不伪造 DOM 树。
    closest() { return null; },
    querySelector(sel) { return _findDescendant(this, sel, false); },
    querySelectorAll(sel) { return _findDescendant(this, sel, true); },
    contains(node) {
      let cur = node;
      let guard = 0;
      while (cur && guard < 256) {
        if (cur === el) return true;
        cur = cur.parentNode || cur.parentElement || null;
        guard++;
      }
      return false;
    },
    scrollIntoView() {},
    scrollTo() {},
    // T-0840/T-0841：浮层定位与输入框历史召回要读几何信息（真实浏览器有，桩此前没有）
    getBoundingClientRect() {
      return { left: 0, top: 0, width: 320, height: 40, bottom: 40, right: 320, x: 0, y: 0 };
    },
    removeAttribute() {}
  };
  // 文本/HTML/滚动度量改成访问器：① 赋值要让活树「布局失效」（真实浏览器行为）；
  // ② 读 scrollHeight/clientHeight 要能触发强制布局成本（见 __lhLayoutTick）。
  Object.defineProperty(el, 'textContent', {
    get() { return el._text; },
    set(v) { el._text = String(v == null ? '' : v); __lhTouch(el); },
    configurable: true, enumerable: true
  });
  Object.defineProperty(el, 'innerHTML', {
    get() { return el._html; },
    set(v) {
      // 真实 DOM 语义：赋值 innerHTML 会**替换**既有子节点（clear() 靠这个清屏）。
      //   桩历来只存字符串、不清子节点，既有用例（T-0740 等）在「清屏后旧行还在」这个
      //   前提上写着断言，所以这里做成**显式开关**：`__lhStrictDom = true` 才按浏览器语义清。
      //   T-0744 的性能/DOM 节点判据必须打开它，否则上一轮的行会留在树里污染计数。
      if (global.__lhStrictDom) children.length = 0;
      el._html = String(v == null ? '' : v);
      __lhTouch(el);
    },
    configurable: true, enumerable: true
  });
  Object.defineProperty(el, 'scrollTop', {
    get() { return el._scrollTop; },
    set(v) { el._scrollTop = v; },
    configurable: true, enumerable: true
  });
  Object.defineProperty(el, 'scrollHeight', {
    get() { __lhLayoutTick(el); return el._scrollHeight; },
    set(v) { el._scrollHeight = v; },
    configurable: true, enumerable: true
  });
  Object.defineProperty(el, 'clientHeight', {
    get() { __lhLayoutTick(el); return el._clientHeight; },
    set(v) { el._clientHeight = v; },
    configurable: true, enumerable: true
  });
  el.classList = makeClassList(el);
  return el;
}

const elCache = new Map();
const __lhDocHandlers = {};
global.document = {
  getElementById(id) {
    if (!elCache.has(id)) elCache.set(id, makeEl('div'));
    return elCache.get(id);
  },
  createElement(tag) { return makeEl(tag); },
  createTextNode(t) {
    return { nodeType: 3, nodeValue: String(t), textContent: String(t), parentNode: null };
  },
  // T-0744：回放批处理要用 DocumentFragment（真实浏览器 API，桩此前没有 → 补齐）
  createDocumentFragment() {
    const f = makeEl('#fragment');
    f.__lhFragment = true;
    return f;
  },
  // T-1369：Range/Selection 最小面 + document 事件派发（选区操作条行为测试需要）
  createRange() {
    const r = {
      startContainer: null, startOffset: 0, endContainer: null, endOffset: 0,
      collapsed: true,
      setStart(n, o) { r.startContainer = n; r.startOffset = o; r.collapsed = (r.startContainer === r.endContainer && r.startOffset === r.endOffset); },
      setEnd(n, o) { r.endContainer = n; r.endOffset = o; r.collapsed = (r.startContainer === r.endContainer && r.startOffset === r.endOffset); },
      selectNodeContents(n) { r.startContainer = n; r.startOffset = 0; r.endContainer = n; r.endOffset = (n && ((n.childNodes || n.children || []).length)) || 0; r.collapsed = false; },
      getBoundingClientRect() { return { left: 120, top: 80, width: 140, height: 20, right: 260, bottom: 100, x: 120, y: 80 }; },
      toString() { return r._text || ''; }
    };
    return r;
  },
  addEventListener(type, fn) { (__lhDocHandlers[type] = __lhDocHandlers[type] || []).push(fn); },
  removeEventListener(type, fn) {
    const arr = __lhDocHandlers[type] || [];
    const i = arr.indexOf(fn);
    if (i >= 0) arr.splice(i, 1);
  },
  dispatch(type, evt) {
    const e = Object.assign({}, evt || {});
    if (!e.preventDefault) e.preventDefault = function () { e.defaultPrevented = true; };
    if (!e.stopPropagation) e.stopPropagation = function () {};
    (__lhDocHandlers[type] || []).forEach(function (fn) { fn(e); });
    return e;
  },
  execCommand() { return false; },
  body: makeEl('body'),
  documentElement: makeEl('html'),
  querySelector() { return null; },
  querySelectorAll() { return []; }
};
(() => {
  let __lhRange = null;
  global.__lhSelection = {
    get rangeCount() { return __lhRange ? 1 : 0; },
    getRangeAt(i) { return i === 0 ? __lhRange : null; },
    removeAllRanges() { __lhRange = null; },
    toString() { return __lhRange && __lhRange.toString ? __lhRange.toString() : ''; }
  };
  global.__lhSetSelection = function (r) { __lhRange = r || null; return __lhRange; };
  global.getSelection = function () { return global.__lhSelection; };
})();

// ---------- T-0744：强制布局成本模型 + 活树插入计数 ----------
// 为什么要建模：真实浏览器读 scrollHeight/clientHeight 会**同步强制一次布局**，
//   成本与活树节点数成正比。旧回放路径每条消息都贴底一次（读一次 scrollHeight）⇒ O(n²)；
//   桩里没有排版，直接测时间会得出「优化前后一样快」的假象。
// 口径（可用 __lhPerfEnable 打开，默认关闭，不影响既有用例）：
//   · 只对显式指定的目标（#messages）计费，成本 = 该树节点数 × perNode 次空转；
//   · 布局未失效（dirty=false）时不计费 —— 浏览器同样复用未失效的布局；
//   · inserts 数「插进活树的操作次数」（fragment 整体插入算 1 次），是纯结构计数，
//     不依赖成本模型，可直接当判据。
global.__lhPerf = { on: false, target: null, perNode: 100, layoutReads: 0, inserts: 0, dirty: true };
global.__lhPerfSink = 0;

function __lhTouch(el) {
  if (el && el.__lhOwner) el.__lhOwner.dirty = true;
}

function __lhDomNodes(el) {
  if (!el) return 0;
  var n = 1;
  var kids = el.children || [];
  for (var i = 0; i < kids.length; i++) n += __lhDomNodes(kids[i]);
  return n;
}

function __lhLayoutTick(el) {
  var o = global.__lhPerf;
  if (!o || !o.on || el !== o.target) return;
  if (!o.dirty) return;
  o.dirty = false;
  o.layoutReads += 1;
  var n = __lhDomNodes(el) * o.perNode;
  var acc = 0;
  for (var i = 0; i < n; i++) acc = (acc + (i & 7)) | 0;
  global.__lhPerfSink = acc;
}

global.__lhPerfEnable = function (el, perNode) {
  global.__lhPerf.on = true;
  global.__lhPerf.target = el;
  global.__lhPerf.perNode = perNode || 100;
  global.__lhPerf.dirty = true;
  global.__lhPerf.layoutReads = 0;
  global.__lhPerf.inserts = 0;
  el.__lhOwner = global.__lhPerf;
  return global.__lhPerf;
};
global.__lhPerfDisable = function () { global.__lhPerf.on = false; global.__lhPerf.target = null; };
global.__lhPerfReset = function () {
  global.__lhPerf.layoutReads = 0;
  global.__lhPerf.inserts = 0;
  global.__lhPerf.dirty = true;
};
global.__lhDomNodes = __lhDomNodes;
global.__lhNowHr = function () { return Number(process.hrtime.bigint()) / 1e6; };

// node 21+ 的 global.navigator 是只读 getter，须用 defineProperty 注入
Object.defineProperty(global, 'navigator', {
  value: { userAgent: 'lh-stub', platform: 'win32' }, configurable: true, writable: true
});
Object.defineProperty(global, 'location', {
  value: { search: '', protocol: 'http:', host: 'localhost:0', pathname: '/', origin: 'http://localhost:0', href: 'http://localhost:0/' },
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
// T-0744：DOM 严格模式（默认关，保持既有用例语义）。
//   开启后 `innerHTML` 赋值按浏览器语义替换子节点 —— 性能/DOM 节点数判据必须开，
//   否则「清屏后旧行还在」的桩假象会把节点数算多、把两轮渲染叠在同一棵树上。
global.__lhStrictDom = false;
global.requestAnimationFrame = function (fn) { return setTimeout(fn, 0); };
global.matchMedia = function () { return { matches: false, addEventListener() {}, removeEventListener() {} }; };

__LISTENER_BLOCK__
__HISTORY_BLOCK__
__INNER_SIZE_BLOCK__
__SCROLLTO_BLOCK__
__OBSERVER_CLASSES__
__COMPUTED_STYLE_BLOCK__
__PERFORMANCE_BLOCK__
__FILEREADER_BLOCK__

// fetch 桩：默认永不 resolve；测试用 __lhSetFetcher 注入场景。
let fetchImpl = function () { return new Promise(function () {}); };
global.__lhSetFetcher = function (fn) { fetchImpl = fn; };
global.fetch = function (url, opts) { return fetchImpl(url, opts); };

// ---------- SSE 假流（语义对齐真实 ReadableStream） ----------
function makeSseStream(chunks) {
  const queue = (chunks || []).slice();
  const enc = new TextEncoder();
  let pending = null;
  function tryDeliver() {
    if (!pending || !queue.length) return;
    const r = pending;
    pending = null;
    r(queue.shift());
  }
  return {
    chunks: queue,
    push(sse) { queue.push({ done: false, value: enc.encode(sse) }); tryDeliver(); },
    end() { queue.push({ done: true }); tryDeliver(); },
    body: {
      getReader() {
        return {
          read() {
            if (queue.length) return Promise.resolve(queue.shift());
            return new Promise(function (resolve) { pending = resolve; });
          }
        };
      }
    }
  };
}
function sseFrame(obj) { return 'data: ' + JSON.stringify(obj) + '\n\n'; }
const DONE_CHUNK = 'data: [DONE]\n\n';
global.__lhMakeSseStream = makeSseStream;
global.__lhSseFrame = sseFrame;
global.__lhDONE = DONE_CHUNK;
// T-0490 历史别名，兼容既有场景脚本。
global.__lhMakeStream = function () { const s = makeSseStream([]); return s; };
global.__lhSse = sseFrame;
global.__lhRequests = [];
''' \
        .replace('__LISTENER_BLOCK__', listener_block) \
        .replace('__HISTORY_BLOCK__', history_block) \
        .replace('__INNER_SIZE_BLOCK__', inner_size_block) \
        .replace('__SCROLLTO_BLOCK__', scrollto_block) \
        .replace('__OBSERVER_CLASSES__', observer_classes) \
        .replace('__COMPUTED_STYLE_BLOCK__', computed_style_block) \
        .replace('__PERFORMANCE_BLOCK__', performance_block) \
        .replace('__FILEREADER_BLOCK__', filereader_block)


def _load_scripts_js():
    """按依赖顺序加载真实 JS：statusbar-format → messages → tool-card → app.js。

    前三份库从 webui 真实目录读；app.js 允许被场景脚本替换成变异副本
    （反跑用），路径由 process.argv[2] 传入。
    """
    lib_dir = WEBUI_DIR.replace('\\', '/')
    return r'''
// ---------- 加载真实文件（固定依赖顺序） ----------
global.__LH_TEST__ = true;
function __lhLoad(rel) {
  eval(fs.readFileSync(path.join(%r, rel), 'utf-8'));
}
__lhLoad('statusbar-format.js');
__lhLoad('messages.js');
__lhLoad('tool-card.js');
eval(fs.readFileSync(process.argv[2], 'utf-8'));

const T = global.__lhTest;
if (!T) { console.error('app.js 未挂载 __lhTest 测试钩子'); process.exit(1); }
''' % lib_dir


def compose_harness(cases_js, omit_apis=(), pre_case_js=''):
    """拼装完整 harness JS：共用桩前奏 + 用例前置 + 加载真实脚本 + 场景脚本 + 运行器。

    :param pre_case_js: 需要在 **app.js 加载之前**生效的用例前置（例如「刷新页面」语义要先写
        `lh.session`、或启动即探 `/queue` 的用例要先装 fetch 桩）。空串表示不需要。
    """
    prelude = _prelude_js(omit_apis=omit_apis)
    runner = r'''
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

(async function () {
  const fn = CASES[process.argv[3]];
  if (!fn) { console.error('未知场景: ' + process.argv[3]); process.exit(2); }
  try {
    await fn();
    console.log('CASE_OK ' + process.argv[3]);
    process.exit(0);
  } catch (e) {
    console.error('CASE_FAIL ' + process.argv[3] + ': ' + (e && e.message ? e.message : e));
    process.exit(1);
  }
})();
'''
    parts = [prelude]
    if pre_case_js and pre_case_js.strip():
        parts.append('// ---------- 用例前置（app.js 加载前）----------\n' + pre_case_js.strip())
    parts.extend([_load_scripts_js(), cases_js, runner])
    return '\n'.join(parts)


def run_case(tmp_path, cases_js, case_name, app_src=None, tag='lh',
             timeout=NODE_TIMEOUT, omit_apis=(), pre_case_js=''):
    """写 harness 到 tmp 并用 node 跑指定场景。

    :return: (returncode, stdout, stderr)
    """
    app_copy = tmp_path / ('%s_%s_app.js' % (tag, case_name))
    if app_src is None:
        app_copy.write_text(open(APP_JS, 'r', encoding='utf-8').read(), encoding='utf-8')
    else:
        app_copy.write_text(app_src, encoding='utf-8')
    harness = tmp_path / ('%s_%s_harness.js' % (tag, case_name))
    harness.write_text(compose_harness(cases_js, omit_apis=omit_apis,
                                       pre_case_js=pre_case_js), encoding='utf-8')

    env = dict(os.environ)
    env['NODE_OPTIONS'] = ''
    proc = subprocess.run(['node', str(harness), str(app_copy), case_name],
                          capture_output=True, timeout=timeout, env=env)
    out = proc.stdout.decode('utf-8', errors='replace')
    err = proc.stderr.decode('utf-8', errors='replace')
    return proc.returncode, out, err
