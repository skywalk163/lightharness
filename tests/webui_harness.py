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
    files: [],
    scrollTop: 0,
    scrollHeight: 0,
    clientHeight: 0,
    classList: null,
    handlers: handlers,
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
    // 卡面要求：closest 保持返回 null，不伪造 DOM 树。
    closest() { return null; },
    querySelector(sel) { return _findDescendant(this, sel, false); },
    querySelectorAll(sel) { return _findDescendant(this, sel, true); },
    contains() { return false; },
    scrollIntoView() {},
    scrollTo() {},
    removeAttribute() {}
  };
  el.classList = makeClassList(el);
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
  execCommand() { return false; },
  body: makeEl('body'),
  documentElement: makeEl('html'),
  querySelector() { return null; },
  querySelectorAll() { return []; }
};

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
