# -*- coding: utf-8 -*-
"""T-1797 判据：性能与用量（performanceUsage）设置生效 + compact/detailed 展示分层。

对齐卡面：
  a. 设置页：performanceUsage 默认仍为 "detailed"，选项两值（简洁/详细）不变；
  b. 生效参数：未落地能力 == []；生效参数输出九键（含「性能与用量」，默认 detailed，
     compact/detailed 原样、缺省/非法回落 detailed）；GET /api/settings/effective 真端点
     返回 性能与用量=detailed 且 默认 降级项 == []；语言/权限回落降级项仍工作；
  c. settings.js：applyEffective 消费 性能与用量 → data-performance-usage + 通知 app.js
     展示钩子；非法/缺省回落 detailed；降级提示对空降级项返回 ""（旧「暂无效果」文案移除）；
  d. app.js 实跑（真 statusbar-format.js + messages.js + app.js，最小 DOM 桩）：
       detailed：状态栏三段读数/弹层交互保留，Token 用量弹层展示每轮 token 用量
                 （本轮输入/本轮输出），本轮耗时仍在会话统计明细；
       compact ：保留输出速度（#turn-tps）与缓存命中率（#sb-cache）；隐藏统计交互弹层入口
                 （三段点不开、aria-disabled）、会话累计 token/轮次步数/上下文段与每轮用量；
                 缺数据仍显 — 不伪造 0；
       模式切换即时重渲染（免刷新），切 compact 时已开弹层自动关闭；
       两种模式「已完成轮次」都不回显耗时（原 !streaming 回填 #turn-elapsed 已去掉），
       运行中 200ms 计时函数保留；统计帧对象不被改写（只影响展示，不改记账/事件/API）；
  e. 反证：变异副本（清单不清空 / app 忽略模式 / settings 不消费）必须判红。
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")
SETTINGS_PAGE_LIGHT = os.path.join(ROOT, "src", "设置页.light")
EFFECTIVE_LIGHT = os.path.join(ROOT, "src", "设置生效.light")
SETTINGS_JS = os.path.join(ROOT, "webui", "settings.js")
APP_JS = os.path.join(ROOT, "webui", "app.js")
STYLE_CSS = os.path.join(ROOT, "webui", "style.css")

pytestmark = pytest.mark.timeout(240)


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _check_page_default(src):
    m = re.search(r'造下拉行\("performanceUsage",[^\n]*\)', src)
    return bool(m) and '"detailed")' in m.group(0) and '"compact")' not in m.group(0)


def _check_unlanded_empty(src):
    m = re.search(r"^设 未落地能力 为 (\[[^\n]*\])\s*$", src, re.M)
    if not m:
        return False
    return ast.literal_eval(m.group(1)) == []


# ---------------------------------------------------------------------
# a. 设置页默认 detailed + 两选项不变
# ---------------------------------------------------------------------
def test_a_设置页默认详细且选项不变():
    src = _read(SETTINGS_PAGE_LIGHT)
    assert _check_page_default(src), "performanceUsage 默认值应保持 detailed"
    line = re.search(r'造下拉行\("performanceUsage",[^\n]*\)', src).group(0)
    assert "用量选项" in line, "performanceUsage 选项集被改: " + line
    m = re.search(r"设 用量选项 为 \[(.*?)\]", src, re.S)
    assert m, "找不到 用量选项 定义"
    opts = m.group(1)
    assert '"简洁"' in opts and '"详细"' in opts, "选项两值被改: " + opts
    assert line.count("造下拉行") == 1


def test_b_未落地能力清空且输出性能与用量源码口径():
    src = _read(EFFECTIVE_LIGHT)
    assert _check_unlanded_empty(src), "未落地能力 应为 []（全部三项均已生效）"
    assert "段落 解析性能与用量(值)" in src
    assert '"性能与用量": 性能与用量' in src


# ---------------------------------------------------------------------
# 真端点 + 生效参数实跑
# ---------------------------------------------------------------------
_PROBE = r'''
从 web服务器 导入 全局服务, 路由处理器
从 总入口 导入 组装注册表
从 文件系统 导入 路径连接
从 字符串处理 导入 编码
从 设置生效 导入 生效参数, 解析性能与用量

异步 段落 主测试:
  设 基 为 当前目录()
  全局服务.配置(空, 组装注册表(), 路径连接(基, "t1797_root"), 5.0, "", [])
  设 请求 为 ["方法": "GET", "路径": "/api/settings/effective", "头": {}, "体": 编码("")]
  设 响应 为 等待 路由处理器(请求)
  打印("EFF_STATUS=" + 转字符串(响应["状态"]))
  打印("EFF_BODY=" + 转字符串(响应["体"]))
  全局服务.停止()
  设 存简洁 为 {"performanceUsage": "compact"}
  设 出简洁 为 生效参数(存简洁, "light", 空)
  打印("PU_COMPACT=" + 转字符串(出简洁["性能与用量"]))
  设 存脏 为 {"performanceUsage": "bogus-old"}
  设 出脏 为 生效参数(存脏, "light", 空)
  打印("PU_BOGUS=" + 转字符串(出脏["性能与用量"]))
  设 存空 为 {}
  设 出空 为 生效参数(存空, "light", 空)
  打印("PU_MISSING=" + 转字符串(出空["性能与用量"]))
  打印("DEG_DEFAULT=" + 转字符串(出空["降级项"]))
  设 存英 为 {"language": "en"}
  设 出英 为 生效参数(存英, "light", 空)
  打印("DEG_EN=" + 转字符串(出英["降级项"]))
  设 存自定义 为 {"permission": "readOnly"}
  设 出自定义 为 生效参数(存自定义, "light", "自定义")
  打印("DEG_CUSTOM=" + 转字符串(出自定义["降级项"]))
  打印("PARSE_COMPACT=" + 转字符串(解析性能与用量("compact")))
  打印("PARSE_DETAILED=" + 转字符串(解析性能与用量("detailed")))
  打印("PARSE_BOGUS=" + 转字符串(解析性能与用量("bogus")))
  打印("PARSE_NONE=" + 转字符串(解析性能与用量(空)))
异步 运行 主测试()
'''


def _run_probe():
    wd = tempfile.mkdtemp(prefix="t1797_")
    lf = os.path.join(wd, "t1797_probe.light")
    with open(lf, "w", encoding="utf-8") as fh:
        fh.write(_PROBE)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["HARNESS_PY"] = sys.executable
    try:
        p = subprocess.run([sys.executable, RUNNER, lf], cwd=wd, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=170)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def test_c_真端点与生效参数实跑():
    rc, out = _run_probe()
    assert rc == 0, "探针失败 rc=%s\n%s" % (rc, out[-3000:])
    kv = {}
    for ln in out.splitlines():
        if "=" in ln:
            k, v = ln.split("=", 1)
            kv[k.strip()] = v.strip()
    assert kv.get("EFF_STATUS") == "200", "端点状态不对: " + out[-1500:]
    eff = json.loads(kv["EFF_BODY"])
    assert eff.get("性能与用量") == "detailed", "端点未返回 性能与用量=detailed: " + str(eff)
    assert eff.get("工作步骤展示") == "standard", "既有 工作步骤展示 键丢失: " + str(eff)
    assert eff.get("降级项") == [], "默认降级项应为空数组: " + str(eff.get("降级项"))
    for k in ("主题", "字号", "语言", "链接目标", "权限档位", "权限预设", "降级项"):
        assert k in eff, "既有键丢失: " + k
    assert kv.get("PU_COMPACT") == "compact", "已存 compact 应保持: " + str(kv.get("PU_COMPACT"))
    assert kv.get("PU_BOGUS") == "detailed", "非法值应回落 detailed: " + str(kv.get("PU_BOGUS"))
    assert kv.get("PU_MISSING") == "detailed", "缺省应回落 detailed: " + str(kv.get("PU_MISSING"))
    assert kv.get("PARSE_COMPACT") == "compact"
    assert kv.get("PARSE_DETAILED") == "detailed"
    assert kv.get("PARSE_BOGUS") == "detailed"
    assert kv.get("PARSE_NONE") == "detailed"
    assert "语言" in kv.get("DEG_EN", ""), "英语降级项丢了: " + kv.get("DEG_EN", "")
    assert "权限" in kv.get("DEG_CUSTOM", ""), "自定义权限回落项丢了: " + kv.get("DEG_CUSTOM", "")


# ---------------------------------------------------------------------
# settings.js 消费通道（node 最小 DOM 桩）
# ---------------------------------------------------------------------
_SETTINGS_JS_SCRIPT = r'''
const fs = require('fs');
const vm = require('vm');
function makeEl(tag) {
  const attrs = {};
  return { tagName: tag, attrs: attrs, style: {}, dataset: {}, hidden: false,
    setAttribute(k, v) { attrs[k] = String(v); }, getAttribute(k) { return attrs[k] !== undefined ? attrs[k] : null; },
    addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; },
    appendChild(c) { return c; }, removeChild() {}, children: [],
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } } };
}
global.document = {
  readyState: 'complete', documentElement: makeEl('html'),
  getElementById() { return null; }, createElement(t) { return makeEl(t); },
  addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; }
};
global.window = global;
const src = fs.readFileSync(process.argv[2], 'utf8');
vm.runInThisContext(src, { filename: 'settings.js' });
const S = global.SettingsApply;
if (!S || typeof S.应用生效 !== 'function') throw new Error('SettingsApply.应用生效 未导出');
if (typeof S.当前性能与用量 !== 'function') throw new Error('SettingsApply.当前性能与用量 未导出');
const calls = [];
global.LHPerformanceUsage = { apply: function (m) { calls.push(m); } };
global.Messages = { applyTranscriptView: function () {} };
S.应用生效({ '主题': 'light', '工作步骤展示': 'standard', '性能与用量': 'compact', '降级项': [] });
const p1 = document.documentElement.getAttribute('data-performance-usage');
const q1 = S.当前性能与用量();
S.应用生效({ '主题': 'light', '工作步骤展示': 'standard', '性能与用量': 'detailed', '降级项': [] });
const p2 = document.documentElement.getAttribute('data-performance-usage');
S.应用生效({ '主题': 'light', '工作步骤展示': 'standard', '性能与用量': 'bogus', '降级项': [] });
const p3 = document.documentElement.getAttribute('data-performance-usage');
S.应用生效({ '主题': 'light', '工作步骤展示': 'standard', '降级项': [] });
const p4 = document.documentElement.getAttribute('data-performance-usage');
console.log('P1=' + p1 + ' Q1=' + q1 + ' P2=' + p2 + ' P3=' + p3 + ' P4=' + p4 + ' CALLS=' + calls.join(','));
console.log('TIP_EMPTY=' + S.降级提示({ '降级项': [] }));
console.log('TIP_DEGRADE=' + S.降级提示(null));
'''


def _run_settings_js(settings_path=None):
    wd = tempfile.mkdtemp(prefix="t1797js_")
    sp = os.path.join(wd, "probe.js")
    with open(sp, "w", encoding="utf-8") as fh:
        fh.write(_SETTINGS_JS_SCRIPT)
    try:
        p = subprocess.run(["node", sp, settings_path or SETTINGS_JS], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def test_d_settings_js消费性能与用量():
    rc, out = _run_settings_js()
    assert rc == 0, "settings.js 实跑失败\n" + out[-2000:]
    line = next((ln for ln in out.splitlines() if ln.startswith("P1=")), "")
    assert "P1=compact" in line, "compact 未落到 data-performance-usage: " + line
    assert "Q1=compact" in line, "当前性能与用量() 查询不对: " + line
    assert "P2=detailed" in line, "detailed 未生效: " + line
    assert "P3=detailed" in line, "非法值应回落 detailed: " + line
    assert "P4=detailed" in line, "缺省应回落 detailed: " + line
    assert "CALLS=compact,detailed,detailed,detailed" in line, \
        "applyEffective 未通知 LHPerformanceUsage.apply: " + line
    tip_lines = [ln for ln in out.splitlines() if ln.startswith("TIP_EMPTY=")]
    assert tip_lines and tip_lines[0] == "TIP_EMPTY=", '空降级项应返回空提示: ' + out[-500:]
    deg_lines = [ln for ln in out.splitlines() if ln.startswith("TIP_DEGRADE=")]
    assert deg_lines and deg_lines[0] == "TIP_DEGRADE=", '缺降级项应返回空提示: ' + out[-500:]


# ---------------------------------------------------------------------
# app.js 展示分层行为实跑（真 app.js + 最小 DOM 桩，沿用 T-0581 行为测试手法）
# ---------------------------------------------------------------------
_APP_HARNESS_JS = r'''/* T-1797 行为 harness：最小 DOM 桩 + 真实 statusbar-format.js/messages.js/app.js */
'use strict';
const fs = require('fs');
const path = require('path');

const root = process.argv[2];

function makeClassList() {
  const set = new Set();
  return {
    add(c) { set.add(c); }, remove(c) { set.delete(c); },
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
    tagName: (tag || 'div').toUpperCase(), children: children,
    style: { setProperty() {} }, dataset: {}, attrs: {}, textContent: '', innerHTML: '',
    value: '', hidden: false, disabled: false, title: '', type: '', className: '',
    scrollWidth: 0, clientWidth: 0, offsetWidth: 320, offsetHeight: 200,
    classList: makeClassList(),
    appendChild(c) { children.push(c); return c; },
    removeChild(c) { const i = children.indexOf(c); if (i >= 0) children.splice(i, 1); return c; },
    insertBefore(c) { children.push(c); return c; },
    remove() {},
    addEventListener(type, fn) { (handlers[type] = handlers[type] || []).push(fn); },
    removeEventListener() {},
    click() { (handlers.click || []).forEach(fn => fn({ target: el, stopPropagation() {}, preventDefault() {} })); },
    focus() {}, select() {},
    setAttribute(k, v) { el.attrs[k] = String(v); },
    getAttribute(k) { return el.attrs[k] !== undefined ? el.attrs[k] : null; },
    removeAttribute(k) { delete el.attrs[k]; },
    closest() { return null; }, querySelector() { return null; }, querySelectorAll() { return []; },
    contains() { return false; }, scrollIntoView() {},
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
  querySelector() { return null; }, querySelectorAll() { return []; },
  dispatch(type, ev) { (docHandlers[type] || []).forEach(fn => fn(ev)); }
};
Object.defineProperty(global, 'navigator', { value: { userAgent: 't1797-stub' }, configurable: true, writable: true });
Object.defineProperty(global, 'location', {
  value: { search: '', protocol: 'http:', host: 'localhost:0', pathname: '/' }, configurable: true, writable: true
});
global.localStorage = { _m: {}, getItem(k) { return this._m[k] !== undefined ? this._m[k] : null; },
  setItem(k, v) { this._m[k] = String(v); }, removeItem(k) { delete this._m[k]; } };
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
if (typeof T.applyPerformanceUsage !== 'function') { console.error('未导出 applyPerformanceUsage'); process.exit(1); }
if (!global.LHPerformanceUsage || typeof global.LHPerformanceUsage.apply !== 'function') {
  console.error('未暴露 window.LHPerformanceUsage.apply'); process.exit(1);
}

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

const STATS = {
  '轮次数': 1, '步数': 18, '累计步数': 18,
  '速率': 13.5, '输出速度': 166.2,
  '模型用时秒': 1100, '工具用时秒': 709, '首token秒': 8,
  '耗时秒': 500.5,
  '累计输入': 216303, '累计输出': 60803,
  '本轮输入': 1234, '本轮输出': 567,
  '累计缓存读': 6144, '累计缓存写': 0,
  '缓存命中率': 8.4, '累计缓存命中率': 8.4,
  '花费': 0.029146,
  '上下文使用率': 3, '上下文占用': 31000, '上下文窗口': 960000,
  '窗口来源': 'sanitized', '占用口径': 'prompt_tokens',
  '系统提示词token': 4200, '工具定义token': 11800, '对话消息token': 15000,
  '结束原因': 'stop'
};
const STATS_SNAPSHOT = JSON.stringify(STATS);

// 1. 默认 detailed：完整统计展示 + 每轮 token 用量 + 已完成耗时不再回填
check(T.currentPerformanceUsage() === 'detailed', '默认模式应为 detailed', T.currentPerformanceUsage());
T.renderStatusbar(STATS);
check(txt('turn-tps') === '166.2 tok/s', 'detailed 输出速度', txt('turn-tps'));
check(txt('sb-cache') === '8%', 'detailed 缓存命中', txt('sb-cache'));
check(txt('sb-total') === '277.1k', 'detailed 会话累计 token', txt('sb-total'));
check(el('sb-total').hidden === false && el('sb-turns').hidden === false &&
      el('sb-steps').hidden === false && el('ctx-usage').hidden === false,
      'detailed 会话统计读数应可见');
check(txt('turn-elapsed') === '', '两种模式已完成轮次不回显耗时', txt('turn-elapsed'));
el('sb-pill-usage').click();
check(openCount() === 1, 'detailed 点用量段应打开弹层');
check(el('sb-pill-usage').getAttribute('aria-disabled') === 'false',
      'detailed 入口不应 aria-disabled', el('sb-pill-usage').getAttribute('aria-disabled'));
let rows = detailMap();
check(rows['本轮输入'] === '1,234', 'detailed 每轮输入 token 用量', rows['本轮输入']);
check(rows['本轮输出'] === '567', 'detailed 每轮输出 token 用量', rows['本轮输出']);
check(rows['缓存命中'] === '8%', 'detailed 弹层缓存命中', rows['缓存命中']);
el('sb-pill-usage').click(); // 关闭
el('sb-pill-activity').click();
rows = detailMap();
check(rows['本轮耗时'] === '8分21秒', 'detailed 会话统计仍保留本轮耗时明细', rows['本轮耗时']);
check(rows['输出速度'] === '166.2 tok/s', 'detailed 会话统计输出速度', rows['输出速度']);
el('sb-pill-activity').click(); // 关闭
check(openCount() === 0, '用例前置：弹层已关闭');

// 2. 切 compact：只保留速度/缓存命中；隐藏统计交互入口与会话统计读数
el('sb-pill-usage').click(); // 先开一个弹层，验证切 compact 会自动关
check(openCount() === 1, '切 compact 前弹层已开');
const applied = T.applyPerformanceUsage('compact');
check(applied === 'compact', 'applyPerformanceUsage 返回 compact', applied);
check(document.documentElement.getAttribute('data-performance-usage') === 'compact', '根属性落盘 compact');
check(T.currentPerformanceUsage() === 'compact', 'currentPerformanceUsage 应读回 compact');
check(openCount() === 0, '切 compact 应自动关闭已开弹层');
check(el('sb-pill-activity').getAttribute('aria-disabled') === 'true', 'compact 会话统计入口禁用');
check(el('sb-pill-usage').getAttribute('aria-disabled') === 'true', 'compact Token 用量入口禁用');
check(el('ctx-usage').getAttribute('aria-disabled') === 'true', 'compact 上下文入口禁用');
check(el('sb-total').hidden === true, 'compact 隐藏会话累计 token');
check(el('sb-turns').hidden === true && el('sb-steps').hidden === true, 'compact 隐藏轮次/步数统计');
check(el('ctx-usage').hidden === true && el('ctx-pct').hidden === true, 'compact 隐藏上下文段');
check(el('turn-tps').hidden === false && el('sb-cache').hidden === false, 'compact 保留速度与缓存命中槽');
check(document.getElementById('messages') && true, 'sanity');

// 3. compact 下每个统计帧仍只显示速度/缓存命中，弹层入口点不开
T.renderStatusbar(STATS);
check(txt('turn-tps') === '166.2 tok/s', 'compact 输出速度仍显示', txt('turn-tps'));
check(txt('sb-cache') === '8%', 'compact 缓存命中仍显示', txt('sb-cache'));
el('sb-pill-activity').click();
check(openCount() === 0, 'compact 点会话统计不应打开弹层');
el('sb-pill-usage').click();
check(openCount() === 0, 'compact 点 Token 用量不应打开弹层（每轮用量不展示）');
el('ctx-usage').click();
check(openCount() === 0, 'compact 点上下文不应打开弹层');
check(el('sb-pill-usage').getAttribute('aria-expanded') !== 'true', 'compact 入口不应标 expanded');

// 4. compact 缺数据显既有占位 —，不伪造 0
T.renderStatusbar({});
check(txt('turn-tps') === '—', 'compact 缺速率显 —', txt('turn-tps'));
check(txt('sb-cache') === '—', 'compact 缺缓存命中显 —', txt('sb-cache'));
T.renderStatusbar({ '输出速度': 0, '累计缓存命中率': 0 });
check(txt('turn-tps') === '—', 'compact 速率 0 视为测不到显 —', txt('turn-tps'));
check(txt('sb-cache') === '0%', 'compact 缓存命中 0 是真实读数', txt('sb-cache'));

// 5. 切回 detailed：即时重渲染上次统计帧（免刷新），弹层与每轮用量恢复
T.renderStatusbar(STATS);
T.applyPerformanceUsage('detailed');
check(document.documentElement.getAttribute('data-performance-usage') === 'detailed', '根属性回落 detailed');
check(el('sb-total').hidden === false, '切回 detailed 累计 token 立即可见（即时重渲染）');
check(el('sb-turns').hidden === false && el('sb-steps').hidden === false, '切回 detailed 轮/步可见');
check(el('ctx-usage').hidden === false && el('ctx-pct').hidden === false, '切回 detailed 上下文可见');
check(el('sb-pill-usage').getAttribute('aria-disabled') === 'false', '切回 detailed 入口恢复可用');
el('sb-pill-usage').click();
check(openCount() === 1, '切回 detailed 弹层可打开');
rows = detailMap();
check(rows['本轮输入'] === '1,234' && rows['本轮输出'] === '567', '切回 detailed 每轮用量恢复', JSON.stringify(rows));
el('sb-pill-usage').click();

// 6. 非法模式回落 detailed（根属性与展示一致）
const bad = T.applyPerformanceUsage('not-a-mode');
check(bad === 'detailed', '非法模式应回落 detailed', bad);
check(document.documentElement.getAttribute('data-performance-usage') === 'detailed', '非法模式根属性回落 detailed');

// 7. 实时/回放同口径：同一帧在 compact 隐藏、在 detailed 显示；统计帧对象未被改写
T.applyPerformanceUsage('compact');
T.renderStatusbar(STATS);
el('sb-pill-usage').click();
check(openCount() === 0, '回放同帧 compact 下弹层仍不可开');
check(JSON.stringify(STATS) === STATS_SNAPSHOT, '统计帧对象被改写了（只许影响展示）');
T.applyPerformanceUsage('detailed');

console.log('performance-usage-behavior: ' + passed + ' passed, ' + failed + ' failed');
process.exit(failed ? 1 : 0);
'''


def _run_app_harness(tmpdir, harness_js=None):
    hp = os.path.join(tmpdir, 't1797_harness.js')
    with open(hp, 'w', encoding='utf-8') as fh:
        fh.write(harness_js or _APP_HARNESS_JS)
    env = dict(os.environ)
    env['NODE_OPTIONS'] = ''
    p = subprocess.run(['node', hp, ROOT], capture_output=True, timeout=120, env=env)
    return p.returncode, p.stdout.decode('utf-8', 'replace'), p.stderr.decode('utf-8', 'replace')


def test_e_app_展示分层行为实跑():
    with tempfile.TemporaryDirectory() as tmp:
        rc, out, err = _run_app_harness(tmp)
    assert rc == 0, '性能与用量行为用例失败：\n%s\n%s' % (out, err)
    assert '0 failed' in out, out


def test_f_静态锚点与耗时口径():
    app = _read(APP_JS)
    css = _read(STYLE_CSS)
    assert 'data-performance-usage' in app, 'app.js 未从 data-performance-usage 读模式'
    assert 'LHPerformanceUsage' in app, 'app.js 未暴露 LHPerformanceUsage 展示钩子'
    assert '本轮输入' in app and '本轮输出' in app, 'app.js 未展示每轮 token 用量'
    # 已完成轮次的耗时回填已去掉（运行中 updateTurnTimer 保留）
    m = re.search(r'function renderStatusbar\(stats\)\s*\{.*?\n  \}', app, re.S)
    assert m, '找不到 renderStatusbar 函数体'
    body = m.group(0)
    assert 'turnElapsedEl.textContent = FMT.fmtDuration(durOnly)' not in body, \
        '已完成轮次仍在回填耗时'
    assert '耗时秒' in body or '本轮耗时' in app
    assert 'function updateTurnTimer()' in app and 'turnStartedAt' in app, '运行中计时被删'
    assert 'html[data-performance-usage="compact"] #sb-total' in css, '缺 compact 隐藏累计 token 样式'
    assert 'html[data-performance-usage="compact"] #ctx-usage' in css, '缺 compact 隐藏上下文段样式'


# ---------------------------------------------------------------------
# 反证
# ---------------------------------------------------------------------
def test_反证_未落地能力不清空必判红():
    src = _read(EFFECTIVE_LIGHT)
    assert _check_unlanded_empty(src) is True
    mutated = src.replace('设 未落地能力 为 []', '设 未落地能力 为 ["性能与用量"]', 1)
    assert mutated != src, "反证未生效"
    assert _check_unlanded_empty(mutated) is False, "未落地能力残留时判据仍绿（假绿）"


def test_反证_settings不消费性能与用量必判红(tmp_path):
    src = _read(SETTINGS_JS)
    mutated = src.replace(
        'return s === "compact" ? "compact" : "detailed";',
        'return "detailed";', 1)
    assert mutated != src, "反证未生效：找不到性能与用量归一化实现"
    mp = tmp_path / "settings_mutated.js"
    mp.write_text(mutated, encoding="utf-8")
    rc, out = _run_settings_js(settings_path=str(mp))
    assert rc == 0, "变异副本应能加载\n" + out[-1500:]
    line = next((ln for ln in out.splitlines() if ln.startswith("P1=")), "")
    assert "P1=detailed" in line, "变异未改变消费行为: " + line


def test_反证_app忽略模式必判红():
    src = _read(APP_JS)
    mutated = src.replace(
        'return s === "compact" ? "compact" : "detailed";',
        'return "detailed";', 1)
    assert mutated != src, "反证未生效：找不到 app.js 模式归一化实现"
    # 在临时副本里替换 app.js 并跑同一 harness（根目录参数指向临时根）
    wd = tempfile.mkdtemp(prefix="t1797mut_")
    try:
        for sub in ("webui",):
            shutil.copytree(os.path.join(ROOT, sub), os.path.join(wd, sub))
        with open(os.path.join(wd, "webui", "app.js"), "w", encoding="utf-8") as fh:
            fh.write(mutated)
        hp = os.path.join(wd, "t1797_harness.js")
        with open(hp, "w", encoding="utf-8") as fh:
            fh.write(_APP_HARNESS_JS)
        p = subprocess.run(["node", hp, wd], capture_output=True, timeout=120)
        out = p.stdout.decode("utf-8", "replace")
        err = p.stderr.decode("utf-8", "replace")
        assert p.returncode != 0 or "FAIL " in err, "app 忽略模式时仍绿（假绿）\n" + out + err
        assert "FAIL " in err or "FAIL" in out, "变异未触发任何判据失败: " + out + err
    finally:
        shutil.rmtree(wd, ignore_errors=True)
