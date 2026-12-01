# -*- coding: utf-8 -*-
"""T-0581 状态栏 v2：行为判据（真 app.js + 最小 DOM 桩，零依赖）。

静态断言只能证明"壳子对"，证明不了"点开真的有数、数字没有被裁成半截"。
这里沿用 T-0454 / T-0555 的做法：手写一个最小 DOM 桩，eval 真实的
statusbar-format.js + messages.js + app.js，用 window.__lhTest 钩子驱动
renderStatusbar / 三段按钮，断言：

  1. 条上读数：283.1k tok · 缓存命中 8% · 166.2 tok/s · 1轮 18步 ——
     每个数字都带完整单位（"13.5 tok" 这种缺 /s 的旧症状必须不出现）；
  2. 点第一段：弹层开、标题行「1轮 18步」、明细有模型用时/工具用时/首token/输出速度/本轮耗时；
  3. 点第二段：标题行「277,106 tok」，明细有缓存四桶 + 花费 $0.0291（带 $、四位小数）；
  4. 点第三段：标题行「3% · ≈31k / 960k」，明细含剩余可用与三桶 ≈ 值，压缩按钮可见；
  5. 只开一个：开第二段时第一段 aria-expanded 变 false；再点同一段 → 关闭；
  6. Esc 关闭、点外部关闭；
  7. 缺键不造假：只给最少字段时，明细里不出现"模型用时"这类空行。
"""
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE_TIMEOUT = 120

_HARNESS_JS = r'''/* T-0581 行为 harness：最小 DOM 桩 + 真实 app.js */
'use strict';
const fs = require('fs');
const path = require('path');

const root = process.argv[2];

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
    style: { setProperty() {} },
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
    scrollWidth: 0,
    clientWidth: 0,
    offsetWidth: 320,
    offsetHeight: 200,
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
    setAttribute(k, v) { el.attrs[k] = String(v); },
    getAttribute(k) { return el.attrs[k] !== undefined ? el.attrs[k] : null; },
    removeAttribute(k) { delete el.attrs[k]; },
    closest() { return null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    contains() { return false; },
    scrollIntoView() {},
    getBoundingClientRect() { return { left: 100, top: 700, right: 220, bottom: 722, width: 120, height: 22 }; }
  };
  Object.defineProperty(el, 'firstChild', { get() { return children.length ? children[0] : null; } });
  return el;
}

const elCache = new Map();
const docHandlers = {};
global.document = {
  getElementById(id) {
    if (!elCache.has(id)) elCache.set(id, makeEl('div'));
    return elCache.get(id);
  },
  createElement(tag) { return makeEl(tag); },
  createTextNode(t) { return { textContent: String(t) }; },
  addEventListener(type, fn) { (docHandlers[type] = docHandlers[type] || []).push(fn); },
  removeEventListener() {},
  body: makeEl('body'),
  documentElement: makeEl('html'),
  querySelector() { return null; },
  querySelectorAll() { return []; },
  dispatch(type, ev) { (docHandlers[type] || []).forEach(fn => fn(ev)); }
};

Object.defineProperty(global, 'navigator', { value: { userAgent: 't0581-stub' }, configurable: true, writable: true });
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
global.window.addEventListener = function () {};
global.confirm = function () { return true; };
global.alert = function () {};
global.requestAnimationFrame = function (fn) { return setTimeout(fn, 0); };
global.matchMedia = function () { return { matches: false, addEventListener() {}, removeEventListener() {} }; };
global.fetch = function () { return new Promise(function () {}); };
global.AbortController = function () { this.abort = function () {}; this.signal = {}; };

global.__LH_TEST__ = true;
eval(fs.readFileSync(path.join(root, 'webui/statusbar-format.js'), 'utf-8'));
eval(fs.readFileSync(path.join(root, 'webui/messages.js'), 'utf-8'));
eval(fs.readFileSync(path.join(root, 'webui/app.js'), 'utf-8'));

const T = global.__lhTest;
if (!T) { console.error('app.js 未挂载 __lhTest 钩子'); process.exit(1); }

// ---------- 断言小工具 ----------
let failed = 0, passed = 0;
function check(cond, label, extra) {
  if (cond) { passed++; return; }
  failed++;
  console.error('FAIL ' + label + (extra === undefined ? '' : ': ' + extra));
}
function el(id) { return document.getElementById(id); }
function txt(id) { return String(el(id).textContent || ''); }
function detailMap() {
  const dl = el('sb-dialog-details');
  const out = {};
  for (let i = 0; i + 1 < dl.children.length; i += 2) {
    out[String(dl.children[i].textContent)] = String(dl.children[i + 1].textContent);
  }
  return out;
}
function openCount() { return el('sb-dialog').hidden === false ? 1 : 0; }

// ---------- 样本统计帧（字段名以服务端为准；含 T-0582 的新键） ----------
const STATS = {
  '轮次数': 1, '步数': 18, '累计步数': 18,
  '速率': 13.5, '输出速度': 166.2,
  '模型用时秒': 1100, '工具用时秒': 709, '首token秒': 8,
  '耗时秒': 500.5,
  '累计输入': 216303, '累计输出': 60803,
  '累计缓存读': 6144, '累计缓存写': 0,
  '缓存命中率': 8.4, '累计缓存命中率': 8.4,
  '花费': 0.029146,
  '上下文使用率': 3, '上下文占用': 31000, '上下文窗口': 960000,
  '窗口来源': 'sanitized', '占用口径': 'prompt_tokens',
  '系统提示词token': 4200, '工具定义token': 11800, '对话消息token': 15000,
  '结束原因': 'stop'
};

// ---------- 用例 ----------
// 1. 条上读数：每个数字都带完整单位
T.renderStatusbar(STATS);
check(txt('sb-total') === '277.1k', '段② 累计 token', txt('sb-total'));
check(txt('sb-cache') === '8%', '段② 缓存命中', txt('sb-cache'));
check(txt('turn-tps') === '166.2 tok/s', '段① 速率带完整单位', txt('turn-tps'));
check(txt('sb-turns') === '1' && txt('sb-steps') === '18', '段① 轮/步',
  txt('sb-turns') + '/' + txt('sb-steps'));
check(txt('ctx-pct') === '3%', '段③ 上下文百分比', txt('ctx-pct'));
check(/tok\/s$/.test(txt('turn-tps')), '速率结尾不许被裁成 "tok"', txt('turn-tps'));

// 2. 第一段：会话统计
el('sb-pill-activity').click();
check(openCount() === 1, '点第一段弹层应打开');
check(el('sb-pill-activity').getAttribute('aria-expanded') === 'true', 'aria-expanded 应变 true');
check(el('sb-dialog-name').textContent === '会话统计', '弹层标题', el('sb-dialog-name').textContent);
check(el('sb-dialog-value').textContent === '1轮 18步', '标题行总计', el('sb-dialog-value').textContent);
let rows = detailMap();
check(rows['模型用时'] === '18分20秒', '模型用时', rows['模型用时']);
check(rows['工具调用用时'] === '11分49秒', '工具调用用时', rows['工具调用用时']);
check(rows['首 token 平均'] === '8秒', '首 token 平均', rows['首 token 平均']);
check(rows['输出速度'] === '166.2 tok/s', '输出速度', rows['输出速度']);
check(rows['本轮耗时'] === '8分21秒', '本轮耗时', rows['本轮耗时']);
check(rows['结束原因'] === 'stop', '结束原因', rows['结束原因']);

// 3. 第二段：Token 用量（切换时第一段要收起）
el('sb-pill-usage').click();
check(el('sb-pill-activity').getAttribute('aria-expanded') === 'false', '开新段要收起旧段');
check(openCount() === 1, '同一时刻只允许一个弹层');
check(el('sb-dialog-name').textContent === 'Token 用量', '第二段标题', el('sb-dialog-name').textContent);
// T-0583：头行=未缓存输入+输出；有缓存读取时补「含缓存」合计，才能与明细四行对得上
check(el('sb-dialog-value').textContent === '277,106 tok · 含缓存 283.3k', '第二段总计（精确数）', el('sb-dialog-value').textContent);
rows = detailMap();
check(rows['缓存命中'] === '8%', '缓存命中行', rows['缓存命中']);
check(rows['未缓存输入'] === '216,303', '未缓存输入', rows['未缓存输入']);
check(rows['缓存读取'] === '6,144', '缓存读取', rows['缓存读取']);
check(rows['缓存写入'] === '0', '缓存写入', rows['缓存写入']);
check(rows['输出'] === '60,803', '输出', rows['输出']);
check(rows['花费'] === '$0.0291', '花费带 $ 与四位小数', rows['花费']);

// 4. 第三段：上下文（含三桶与压缩按钮）
el('ctx-usage').click();
check(el('sb-dialog-name').textContent === '上下文', '第三段标题', el('sb-dialog-name').textContent);
check(el('sb-dialog-value').textContent === '3% · ≈31k / 960k', '第三段总计',
  el('sb-dialog-value').textContent);
rows = detailMap();
check(rows['上下文占用'] === '31,000', '上下文占用', rows['上下文占用']);
check(rows['上下文窗口'] === '960,000', '上下文窗口', rows['上下文窗口']);
check(rows['剩余可用'] === '929,000', '剩余可用', rows['剩余可用']);
check(rows['系统提示词'] === '≈4,200', '系统提示词（估算）', rows['系统提示词']);
check(rows['工具定义'] === '≈11,800', '工具定义（估算）', rows['工具定义']);
check(rows['对话消息'] === '≈15,000', '对话消息（估算）', rows['对话消息']);
check(el('sb-dialog-actions').hidden === false, '第三段才显示压缩按钮');
check(el('sb-pill-usage').getAttribute('aria-expanded') === 'false', '切到第三段时第二段收起');

// 5. 再点同一段 = 关闭
el('ctx-usage').click();
check(openCount() === 0, '再点同一段应关闭');
check(el('ctx-usage').getAttribute('aria-expanded') === 'false', '关闭后 aria-expanded=false');

// 6. Esc 关闭 + 点外部关闭
el('sb-pill-usage').click();
check(openCount() === 1, 'Esc 用例前置：弹层已开');
document.dispatch('keydown', { key: 'Escape', stopPropagation() {} });
check(openCount() === 0, 'Esc 应关闭弹层');
el('sb-pill-usage').click();
document.dispatch('pointerdown', { target: { closest() { return null; } } });
check(openCount() === 0, '点弹层外部应关闭');

// 7. 缺键不造假：只给轮次数/累计 token，弹层里不该出现时序行
T.renderStatusbar({ '轮次数': 2, '累计输入': 1000, '累计输出': 500 });
el('sb-pill-activity').click();
rows = detailMap();
check(!('模型用时' in rows), '缺 模型用时秒 时不许造一行', JSON.stringify(rows));
check(!('首 token 平均' in rows), '缺 首token秒 时不许造一行');
el('sb-pill-activity').click();
check(txt('turn-tps') === '—', '缺速率显示 —', txt('turn-tps'));

console.log('statusbar-behavior: ' + passed + ' passed, ' + failed + ' failed');
process.exit(failed ? 1 : 0);
'''


def _run_harness(tmpdir):
    harness = os.path.join(tmpdir, 't0581_harness.js')
    with open(harness, 'w', encoding='utf-8') as fh:
        fh.write(_HARNESS_JS)
    env = dict(os.environ)
    env['NODE_OPTIONS'] = ''
    proc = subprocess.run(['node', harness, ROOT], capture_output=True,
                          timeout=NODE_TIMEOUT, env=env)
    out = proc.stdout.decode('utf-8', errors='replace')
    err = proc.stderr.decode('utf-8', errors='replace')
    return proc.returncode, out, err


def test_状态栏行为():
    with tempfile.TemporaryDirectory() as tmp:
        rc, out, err = _run_harness(tmp)
    assert rc == 0, '行为用例失败：\n%s\n%s' % (out, err)
    assert '0 failed' in out, out
