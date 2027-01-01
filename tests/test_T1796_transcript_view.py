# -*- coding: utf-8 -*-
"""T-1796 判据：工作步骤展示（transcriptView）设置生效 + 默认「标准」四模式消费。

对齐卡面：
  a. 设置页默认：src/设置页.light transcriptView 默认 "standard"，四选项不变；
  b. 生效参数：未落地能力 == []（T-1797 收口后终态）；生效参数输出含「工作步骤展示」，
     白名单归一化（合法四值原样，缺省/非法回落 standard）；GET /api/settings/effective 真端点
     返回 工作步骤展示=standard 且 降级项 == []（T-1797 清空降级项后终态）；
  c. settings.js：applyEffective 消费 工作步骤展示 → documentElement data-transcript-view，
     SettingsApply 暴露查询函数；非法值回落 standard；写属性后通知 Messages.applyTranscriptView；
  d. 四模式实跑（webui_harness/node，实时与回放）：
       compact ：分组折叠，卡头参数摘要隐藏，推理首行预览隐藏；出错仍自动展开；
       standard：分组折叠，卡头参数摘要可见，推理首行预览可见；出错仍自动展开；
       detailed：最新/运行中轮次平铺（卡体默认折叠、无批次行），历史轮次（新用户轮/回放）按组折叠；
       verbose ：不分组折叠（组头隐藏、全部展开），卡体默认展开且可手动点收起；
       模式切换即时重应用（免刷新）；非法模式回落 standard；
  e. 反证：变异源码（默认退回 detailed / 前端不消费模式）后断言必须判红（仅临时副本，不提交坏改动）。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pytest

from tests.webui_harness import compose_harness, run_case, WEBUI_DIR

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")
SETTINGS_PAGE_LIGHT = os.path.join(ROOT, "src", "设置页.light")
EFFECTIVE_LIGHT = os.path.join(ROOT, "src", "设置生效.light")
SETTINGS_JS = os.path.join(ROOT, "webui", "settings.js")
MESSAGES_JS = os.path.join(ROOT, "webui", "messages.js")
STYLE_CSS = os.path.join(ROOT, "webui", "style.css")

pytestmark = pytest.mark.timeout(240)


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------------------
# 纯校验函数（反证用：在临时字符串上删改后必须判假）
# ---------------------------------------------------------------------
def _check_page_default(src):
    m = re.search(r'造下拉行\("transcriptView",[^\n]*\)', src)
    if not m:
        return False
    line = m.group(0)
    return ('"standard")' in line) and ('"detailed")' not in line)
    # 注：末参即默认值；含 "detailed" 说明退回旧默认


def _check_effective_module(src):
    m = re.search(r"^设 未落地能力 为 (\[[^\n]*\])\s*$", src, re.M)
    if not m:
        return False
    if m.group(1).replace(" ", "") != '[]':
        return False
    return '"工作步骤展示": 工作步骤展示' in src and '段落 解析工作步骤展示(值)' in src


# ---------------------------------------------------------------------
# a. 静态：设置页默认 standard + 选项集合不变
# ---------------------------------------------------------------------
def test_a_设置页默认标准且四选项不变():
    src = _read(SETTINGS_PAGE_LIGHT)
    assert _check_page_default(src), "transcriptView 默认值应为 standard"
    line = re.search(r'造下拉行\("transcriptView",[^\n]*\)', src).group(0)
    assert '"标准"' in src and '"简洁"' in src and '"详细"' in src and '"完全展开"' in src
    assert line.count('造下拉行') == 1


def test_b_未落地能力与生效参数源码口径():
    src = _read(EFFECTIVE_LIGHT)
    assert _check_effective_module(src), "未落地能力 应为 []（T-1797 终态）且输出「工作步骤展示」键"


# ---------------------------------------------------------------------
# 真端点 + 生效参数实跑（light 原生/直译跑真模块）
# ---------------------------------------------------------------------
_PROBE = r'''
从 web服务器 导入 全局服务, 路由处理器
从 总入口 导入 组装注册表
从 文件系统 导入 路径连接
从 字符串处理 导入 编码
从 设置生效 导入 生效参数, 解析工作步骤展示

异步 段落 主测试:
  设 基 为 当前目录()
  全局服务.配置(空, 组装注册表(), 路径连接(基, "t1796_root"), 5.0, "", [])
  设 请求 为 ["方法": "GET", "路径": "/api/settings/effective", "头": {}, "体": 编码("")]
  设 响应 为 等待 路由处理器(请求)
  打印("EFF_STATUS=" + 转字符串(响应["状态"]))
  打印("EFF_BODY=" + 转字符串(响应["体"]))
  全局服务.停止()
  设 存详细 为 {"transcriptView": "detailed"}
  设 出详细 为 生效参数(存详细, "light", 空)
  打印("TV_DETAILED=" + 转字符串(出详细["工作步骤展示"]))
  打印("DEG_DETAILED=" + 转字符串(出详细["降级项"]))
  设 存脏 为 {"transcriptView": "bogus-old"}
  设 出脏 为 生效参数(存脏, "light", 空)
  打印("TV_BOGUS=" + 转字符串(出脏["工作步骤展示"]))
  设 存空 为 {}
  设 出空 为 生效参数(存空, "light", 空)
  打印("TV_MISSING=" + 转字符串(出空["工作步骤展示"]))
  打印("PARSE_COMPACT=" + 转字符串(解析工作步骤展示("compact")))
  打印("PARSE_NONE=" + 转字符串(解析工作步骤展示(空)))
异步 运行 主测试()
'''


def _run_probe():
    wd = tempfile.mkdtemp(prefix="t1796_")
    lf = os.path.join(wd, "t1796_probe.light")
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


def test_c_真端点返回工作步骤展示默认标准():
    rc, out = _run_probe()
    assert rc == 0, "探针失败 rc=%s\n%s" % (rc, out[-3000:])
    kv = {}
    for ln in out.splitlines():
        if "=" in ln:
            k, v = ln.split("=", 1)
            kv[k.strip()] = v.strip()
    assert kv.get("EFF_STATUS") == "200", "端点状态不对: " + out[-1500:]
    eff = json.loads(kv["EFF_BODY"])
    assert eff.get("工作步骤展示") == "standard", "端点未返回 工作步骤展示=standard: " + str(eff)
    assert eff.get("降级项") == [], "降级项应为 []（T-1797 终态）: " + str(eff.get("降级项"))
    # 既有七键原名原语义仍在
    for k in ("主题", "字号", "语言", "链接目标", "权限档位", "权限预设", "降级项"):
        assert k in eff, "既有键丢失: " + k
    assert kv.get("TV_DETAILED") == "detailed", "已存详细值应保持原样: " + str(kv.get("TV_DETAILED"))
    assert kv.get("TV_BOGUS") == "standard", "非法值应回落 standard: " + str(kv.get("TV_BOGUS"))
    assert kv.get("TV_MISSING") == "standard", "缺省应回落 standard: " + str(kv.get("TV_MISSING"))
    assert kv.get("PARSE_COMPACT") == "compact"
    assert kv.get("PARSE_NONE") == "standard"


# ---------------------------------------------------------------------
# settings.js 生效通道（node 实跑，最小 DOM 桩）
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
if (typeof S.当前工作步骤展示 !== 'function') throw new Error('SettingsApply.当前工作步骤展示 未导出');
const calls = [];
global.Messages = { applyTranscriptView: function (m) { calls.push(m); return m; } };
S.应用生效({ '主题': 'light', '工作步骤展示': 'compact', '降级项': ['性能与用量'] });
const a1 = document.documentElement.getAttribute('data-transcript-view');
const q1 = S.当前工作步骤展示();
S.应用生效({ '主题': 'dark', '工作步骤展示': 'verbose' });
const a2 = document.documentElement.getAttribute('data-transcript-view');
S.应用生效({ '主题': 'light', '工作步骤展示': 'bogus' });
const a3 = document.documentElement.getAttribute('data-transcript-view');
S.应用生效({ '主题': 'light' }); // 缺省
const a4 = document.documentElement.getAttribute('data-transcript-view');
console.log('A1=' + a1 + ' Q1=' + q1 + ' A2=' + a2 + ' A3=' + a3 + ' A4=' + a4 + ' CALLS=' + calls.join(','));
const tip = S.降级提示({ '降级项': ['性能与用量'] });
console.log('TIP=' + tip);
'''


def _run_settings_js(script_text=None, settings_path=None):
    wd = tempfile.mkdtemp(prefix="t1796js_")
    sp = os.path.join(wd, "probe.js")
    with open(sp, "w", encoding="utf-8") as fh:
        fh.write(script_text or _SETTINGS_JS_SCRIPT)
    try:
        p = subprocess.run(["node", sp, settings_path or SETTINGS_JS], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def test_d_settings_js消费工作步骤展示():
    rc, out = _run_settings_js()
    assert rc == 0, "settings.js 实跑失败\n" + out[-2000:]
    line = next((ln for ln in out.splitlines() if ln.startswith("A1=")), "")
    assert "A1=compact" in line, "compact 未落到 data-transcript-view: " + line
    assert "Q1=compact" in line, "当前工作步骤展示() 查询不对: " + line
    assert "A2=verbose" in line, "verbose 未生效: " + line
    assert "A3=standard" in line, "非法值应回落 standard: " + line
    assert "A4=standard" in line, "缺省应回落 standard: " + line
    assert "CALLS=compact,verbose,standard,standard" in line, \
        "applyEffective 未通知 Messages.applyTranscriptView: " + line
    tip = next((ln for ln in out.splitlines() if ln.startswith("TIP=")), "")
    assert "工具调用细节" not in tip and "性能与用量" in tip, "降级提示仍在报工作步骤展示: " + tip


# ---------------------------------------------------------------------
# 四模式 webui_harness 实跑
# ---------------------------------------------------------------------
_CASES_JS = r'''
global.__lhStrictDom = true;
function assert(cond, msg) { if (!cond) throw new Error(msg); }
function msgRoot() { return document.getElementById('messages'); }
function msgRows() { return msgRoot().children; }
function rowsWith(cls) {
  return msgRows().filter(function (r) { return String(r.className || '').indexOf(cls) >= 0; });
}
function setMode(m) { return Messages.applyTranscriptView(m); }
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
function cardSummary(card) { return card.querySelector('.tool-summary'); }
function cardBody(card) { return card.querySelector('.tool-body'); }
function thinkOnce() {
  Messages.beginThinking();
  Messages.appendThinking('先检查仓库状态并确认分支');
  Messages.appendThinking('\n第二行不应成为首行预览');
  Messages.endThinking();
  return msgRoot().querySelector('.think-preview');
}
const CASES = {};

// 1. compact：分组折叠 + 卡头摘要隐藏 + 推理预览隐藏
CASES.compactLive = async function () {
  setMode('compact');
  Messages.clear();
  addCall('c1'); addCall('c2'); addCall('c3');
  addResult('c1'); addResult('c2'); addResult('c3');
  var groups = rowsWith('tool-group-row');
  assert(groups.length === 1, 'compact 应收成 1 个批次行，实际 ' + groups.length);
  var g = groups[0];
  assert(g.querySelector('.tool-group-body').hidden === true, 'compact 批次应默认折叠');
  var cards = g.querySelectorAll('.tool-card');
  assert(cards.length === 3, '批次内应 3 张卡');
  for (var i = 0; i < cards.length; i++) {
    assert(cardSummary(cards[i]).hidden === true, 'compact 应隐藏卡头参数摘要');
    assert(cardBody(cards[i]).hidden === true, 'compact 卡体默认隐藏');
  }
  var pv = thinkOnce();
  assert(pv && pv.hidden === true, 'compact 应隐藏推理首行预览');
};

// 2. standard：分组折叠 + 卡头摘要可见 + 推理首行预览可见
CASES.standardLive = async function () {
  setMode('standard');
  Messages.clear();
  addCall('s1'); addCall('s2'); addCall('s3');
  addResult('s1'); addResult('s2'); addResult('s3');
  var groups = rowsWith('tool-group-row');
  assert(groups.length === 1, 'standard 应收成 1 个批次行');
  var g = groups[0];
  assert(g.querySelector('.tool-group-body').hidden === true, 'standard 批次应默认折叠');
  var cards = g.querySelectorAll('.tool-card');
  for (var i = 0; i < cards.length; i++) {
    assert(cardSummary(cards[i]).hidden === false, 'standard 卡头应显示参数摘要');
    assert(cardBody(cards[i]).hidden === true, 'standard 卡体默认隐藏');
  }
  var pv = thinkOnce();
  assert(pv && pv.hidden === false, 'standard 应显示推理首行预览');
  assert(String(pv.textContent).indexOf('先检查仓库状态并确认分支') === 0,
    '推理首行预览内容不对: ' + pv.textContent);
};

// 3. compact 出错仍自动展开（组与单卡）
CASES.compactErrorStillExpands = async function () {
  setMode('compact');
  Messages.clear();
  addCall('e1'); addCall('e2');
  addResult('e1');
  addResult('e2', '命令失败', true);
  var g = rowsWith('tool-group-row')[0];
  assert(g && g.querySelector('.tool-group-body').hidden === false, 'compact 出错批次必须自动展开');
  var errCard = g.querySelectorAll('.tool-card').filter(function (c) { return c.dataset.callId === 'e2'; })[0];
  assert(errCard && cardBody(errCard).hidden === false, '出错单卡必须自动展开');
};

// 4. detailed：实时轮次平铺（卡体折叠）→ 新用户轮变历史按组折叠 → 新轮继续平铺
CASES.detailedLiveFlatThenHistoryGroup = async function () {
  setMode('detailed');
  Messages.clear();
  addCall('d1'); addResult('d1'); addCall('d2'); addResult('d2');
  assert(rowsWith('tool-group-row').length === 0, 'detailed 实时轮次不应出批次行');
  var flats = rowsWith('tool-flat-row');
  assert(flats.length === 2, 'detailed 实时轮次应平铺 2 行，实际 ' + flats.length);
  for (var i = 0; i < flats.length; i++) {
    var card = flats[i].querySelector('.tool-card');
    assert(card, '平铺行缺工具卡');
    assert(cardBody(card).hidden === true, 'detailed 卡体应默认折叠');
    assert(cardSummary(card).hidden === false, 'detailed 卡头应显示参数摘要');
  }
  Messages.addUser('下一轮');
  assert(rowsWith('tool-flat-row').length === 0, '新用户轮后旧平铺行应并入组');
  var groups = rowsWith('tool-group-row');
  assert(groups.length === 1, '历史轮次应按组展示，实际 ' + groups.length);
  assert(groups[0].querySelectorAll('.tool-card').length === 2, '历史组应含 2 张卡');
  assert(groups[0].querySelector('.tool-group-body').hidden === true, '历史组应折叠');
  addCall('d3'); addResult('d3');
  assert(rowsWith('tool-flat-row').length === 1, '新轮工具应继续平铺');
};

// 5. detailed 回放：历史轮次按组展示
CASES.detailedReplayGrouped = async function () {
  setMode('detailed');
  Messages.clear();
  Messages.renderHistory([
    { '角色': 'tool-call', '内容': JSON.stringify({ '工具名': 'bash', '参数': 'a', '调用id': 'r1' }) },
    { '角色': 'tool-result', '内容': JSON.stringify({ '工具名': 'bash', '结果': 'ok a', '调用id': 'r1', '是否错误': false }) },
    { '角色': 'tool-call', '内容': JSON.stringify({ '工具名': 'bash', '参数': 'b', '调用id': 'r2' }) },
    { '角色': 'tool-result', '内容': JSON.stringify({ '工具名': 'bash', '结果': 'ok b', '调用id': 'r2', '是否错误': false }) },
    { '角色': 'assistant', '内容': '两批命令都完成了。' }
  ]);
  var groups = rowsWith('tool-group-row');
  assert(groups.length === 1, 'detailed 回放应按组展示，实际 ' + groups.length);
  assert(groups[0].querySelectorAll('.tool-card').length === 2, '回放组应含 2 张卡');
  assert(groups[0].querySelector('.tool-group-body').hidden === true, '回放组应折叠');
  assert(rowsWith('tool-flat-row').length === 0, '回放不应出现实时平铺行');
};

// 6. verbose：不分组折叠（组头隐藏、全部展开），卡体默认展开且可手动收起
CASES.verboseUngroupedExpanded = async function () {
  setMode('verbose');
  Messages.clear();
  addCall('v1'); addResult('v1'); addCall('v2'); addResult('v2');
  var groups = rowsWith('tool-group-row');
  assert(groups.length === 1, 'verbose 仍应有批次容器，实际 ' + groups.length);
  var g = groups[0];
  assert(g.querySelector('.tool-group-head').hidden === true, 'verbose 组头应隐藏');
  assert(g.querySelector('.tool-group-body').hidden === false, 'verbose 批次应展开');
  var cards = g.querySelectorAll('.tool-card');
  assert(cards.length === 2, 'verbose 应 2 张卡');
  for (var i = 0; i < cards.length; i++) {
    assert(cardBody(cards[i]).hidden === false, 'verbose 卡体应默认展开');
    assert(cardSummary(cards[i]).hidden === false, 'verbose 参数摘要应可见');
  }
  cards[0].querySelector('.tool-head').click();
  assert(cardBody(cards[0]).hidden === true, 'verbose 仍应可手动点收起');
};

// 7. verbose 回放同口径
CASES.verboseReplayUngrouped = async function () {
  setMode('verbose');
  Messages.clear();
  Messages.renderHistory([
    { '角色': 'tool-call', '内容': JSON.stringify({ '工具名': 'bash', '参数': 'a', '调用id': 'vr1' }) },
    { '角色': 'tool-result', '内容': JSON.stringify({ '工具名': 'bash', '结果': 'ok a', '调用id': 'vr1', '是否错误': false }) }
  ]);
  var g = rowsWith('tool-group-row')[0];
  assert(g && g.querySelector('.tool-group-head').hidden === true, 'verbose 回放组头应隐藏');
  assert(g.querySelector('.tool-group-body').hidden === false, 'verbose 回放应展开');
  assert(cardBody(g.querySelector('.tool-card')).hidden === false, 'verbose 回放卡体应展开');
};

// 8. 模式切换即时重应用已渲染消息（免刷新）+ 非法值回落
CASES.switchModeImmediate = async function () {
  setMode('standard');
  Messages.clear();
  addCall('m1'); addResult('m1'); addCall('m2'); addResult('m2');
  var g = rowsWith('tool-group-row')[0];
  var cards = g.querySelectorAll('.tool-card');
  assert(g.querySelector('.tool-group-body').hidden === true, 'standard 初始应折叠');
  Messages.applyTranscriptView('verbose');
  assert(g.querySelector('.tool-group-head').hidden === true, '切 verbose 后组头应隐藏');
  assert(g.querySelector('.tool-group-body').hidden === false, '切 verbose 后批次应展开');
  assert(cardBody(cards[0]).hidden === false, '切 verbose 后卡体应展开');
  Messages.applyTranscriptView('compact');
  assert(g.querySelector('.tool-group-head').hidden === false, '切 compact 后组头应恢复');
  assert(g.querySelector('.tool-group-body').hidden === true, '切 compact 后批次应收起');
  assert(cardBody(cards[0]).hidden === true, '切 compact 后卡体应折叠');
  assert(cardSummary(cards[0]).hidden === true, '切 compact 后摘要应隐藏');
  Messages.applyTranscriptView('detailed');
  assert(cardSummary(cards[0]).hidden === false, '切 detailed 后摘要应恢复');
  var ret = Messages.applyTranscriptView('not-a-mode');
  assert(ret === 'standard', '非法模式应回落 standard，实际 ' + ret);
  assert(document.documentElement.getAttribute('data-transcript-view') === 'standard',
    '非法模式应把根属性回落 standard');
  assert(cardSummary(cards[0]).hidden === false, '回落 standard 后摘要应可见');
};

// 9. detailed 平铺中切到 standard：平铺行并回组并折叠
CASES.detailedSwitchToStandardConvertsFlat = async function () {
  setMode('detailed');
  Messages.clear();
  addCall('x1'); addResult('x1'); addCall('x2'); addResult('x2');
  assert(rowsWith('tool-flat-row').length === 2, 'detailed 应有 2 个平铺行');
  Messages.applyTranscriptView('standard');
  assert(rowsWith('tool-flat-row').length === 0, '切 standard 后平铺行应并回组');
  var groups = rowsWith('tool-group-row');
  assert(groups.length === 1, '切 standard 后应有 1 个组');
  assert(groups[0].querySelectorAll('.tool-card').length === 2, '并组后应保留 2 张卡');
  assert(groups[0].querySelector('.tool-group-body').hidden === true, '无错组应折叠');
  var cards = groups[0].querySelectorAll('.tool-card');
  assert(cardBody(cards[0]).hidden === true, '切 standard 后卡体应折叠');
};

// 10. 推理预览随模式切换即时显隐
CASES.thinkingPreviewFollowsMode = async function () {
  setMode('standard');
  Messages.clear();
  var pv = thinkOnce();
  assert(pv.hidden === false, 'standard 应显示推理预览');
  Messages.applyTranscriptView('compact');
  assert(pv.hidden === true, '切 compact 后推理预览应隐藏');
  Messages.applyTranscriptView('detailed');
  assert(pv.hidden === false, '切 detailed 后推理预览应恢复');
};

// 11. detailed 实时出错：卡自动展开，转历史后组自动展开
CASES.detailedErrorExpands = async function () {
  setMode('detailed');
  Messages.clear();
  addCall('f1'); addResult('f1'); addCall('f2'); addResult('f2', '失败', true);
  var errFlat = rowsWith('tool-flat-row')[1];
  var errCard = errFlat.querySelector('.tool-card');
  assert(cardBody(errCard).hidden === false, 'detailed 出错单卡应自动展开');
  Messages.addUser('下一轮');
  var g = rowsWith('tool-group-row')[0];
  assert(g && g.querySelector('.tool-group-body').hidden === false, '错误历史组应自动展开');
};
'''


def test_四模式实跑(tmp_path):
    cases = [
        "compactLive", "standardLive", "compactErrorStillExpands",
        "detailedLiveFlatThenHistoryGroup", "detailedReplayGrouped",
        "verboseUngroupedExpanded", "verboseReplayUngrouped",
        "switchModeImmediate", "detailedSwitchToStandardConvertsFlat",
        "thinkingPreviewFollowsMode", "detailedErrorExpands",
    ]
    for case in cases:
        rc, out, err = run_case(tmp_path, _CASES_JS, case, tag='t1796tv')
        assert rc == 0, ("场景失败: " + case, out[-1500:], err[-1500:])


def test_静态_根属性消费与样式锚点():
    messages = _read(MESSAGES_JS)
    css = _read(STYLE_CSS)
    assert "data-transcript-view" in messages, "messages.js 未从 data-transcript-view 读模式"
    assert "applyTranscriptView" in messages, "messages.js 未导出 applyTranscriptView"
    assert 'html[data-transcript-view="compact"] .tool-summary' in css, "缺 compact 摘要隐藏样式"
    assert 'html[data-transcript-view="compact"] .think-preview' in css, "缺 compact 推理预览隐藏样式"
    assert '.tool-group.tv-ungrouped .tool-group-head' in css, "缺 verbose 去分组样式结构"


# ---------------------------------------------------------------------
# 反证：变异副本必须判红
# ---------------------------------------------------------------------
def test_反证_默认退回detailed静态必判红():
    src = _read(SETTINGS_PAGE_LIGHT)
    assert _check_page_default(src) is True
    mutated = src.replace(
        '造下拉行("transcriptView", "工作步骤展示", "选择希望看到多少工具调用细节", 步骤选项, "standard")',
        '造下拉行("transcriptView", "工作步骤展示", "选择希望看到多少工具调用细节", 步骤选项, "detailed")', 1)
    assert mutated != src, "反证未生效：找不到默认行"
    assert _check_page_default(mutated) is False, "默认退回 detailed 静态判据仍绿（假绿）"


def test_反证_生效参数不输出工作步骤展示必判红():
    src = _read(EFFECTIVE_LIGHT)
    assert _check_effective_module(src) is True
    mutated = src.replace('"工作步骤展示": 工作步骤展示, ', '', 1)
    assert mutated != src, "反证未生效：找不到输出键"
    assert _check_effective_module(mutated) is False, "不输出工作步骤展示时判据仍绿（假绿）"


def test_反证_settings不消费模式节点必判红(tmp_path):
    src = _read(SETTINGS_JS)
    mutated = src.replace(
        'if (s === "compact" || s === "standard" || s === "detailed" || s === "verbose") return s;',
        'return "standard";', 1)
    assert mutated != src, "反证未生效：找不到归一化实现"
    assert 'if (s === "compact"' not in mutated
    mp = tmp_path / "settings_mutated.js"
    mp.write_text(mutated, encoding="utf-8")
    rc, out = _run_settings_js(settings_path=str(mp))
    assert rc == 0, "变异副本应能加载\n" + out[-1500:]
    line = next((ln for ln in out.splitlines() if ln.startswith("A1=")), "")
    # 变异体把 compact 归一成 standard → 生产断言 A1=compact 必然判红
    assert "A1=standard" in line, "变异未改变消费行为: " + line


def test_反证_messages不消费模式必判红(tmp_path):
    src = _read(MESSAGES_JS)
    mutated = src.replace('return TRANSCRIPT_VIEWS.indexOf(s) >= 0 ? s : "standard";',
                          'return "standard";', 1)
    assert mutated != src, "反证未生效：找不到模式归一化实现"
    wd = tempfile.mkdtemp(prefix="t1796mut2_")
    try:
        webui_copy = os.path.join(wd, "webui")
        shutil.copytree(WEBUI_DIR, webui_copy)
        with open(os.path.join(webui_copy, "messages.js"), "w", encoding="utf-8") as fh:
            fh.write(mutated)
        cases = r'''
function assert(c, m) { if (!c) throw new Error(m); }
const CASES = { compactProbe: async function () {
  Messages.applyTranscriptView('compact');
  Messages.clear();
  Messages.addToolCard({ '种类': '工具调用', '工具名': 'bash', '参数': 'echo x', '调用id': 'm1', '轮次': 1 });
  var card = document.getElementById('messages').querySelector('.tool-card');
  assert(card.querySelector('.tool-summary').hidden === true, 'compact 应隐藏摘要');
} };
'''
        harness = compose_harness(cases)
        harness = harness.replace(repr(WEBUI_DIR.replace("\\", "/")), repr(webui_copy.replace("\\", "/")))
        hp = os.path.join(wd, "h.js")
        with open(hp, "w", encoding="utf-8") as fh:
            fh.write(harness)
        p = subprocess.run(["node", hp, os.path.join(webui_copy, "app.js"), "compactProbe"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        assert p.returncode != 0, "messages 忽略模式设置时仍绿（假绿）\n" + (p.stdout or "")
    finally:
        shutil.rmtree(wd, ignore_errors=True)
