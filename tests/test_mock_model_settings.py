# -*- coding: utf-8 -*-
"""T-1162：设置-模型页「本地模拟模型」预设入口的离线判据。

只读文件 + node 纯断言，不起服务、不联网：
  1. 存在「使用本地模拟模型（不消耗 token）」入口与提示文案；
  2. 预设值准确包含 mock-local / http://127.0.0.1:18099 / openai-completions /
     五个模型 id / mock-key；
  3. 点击只预填表单、不自动保存；用户点原有「添加」仍走
     POST /api/settings/providers 保存链路（不新增后端接口）；
  4. 占位密钥不回显到渲染 HTML、不进视图状态；
  5. 不新增外部脚本 / 前端框架 / CDN 依赖。

带回放（反跑）用例：删入口 / 删预设值 / 在预填里偷偷自动保存时判据必须变红。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess

import pytest

pytestmark = pytest.mark.timeout(120)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS_JS = os.path.join(ROOT, "webui", "settings.js")
SETTINGS_CSS = os.path.join(ROOT, "webui", "settings.css")

ENTRY_TEXT = "使用本地模拟模型（不消耗 token）"
HINT_SCRIPT = "先运行 python scripts/模拟大模型.py"
HINT_LOOPBACK = "全程仅本机回环"
MODEL_LIST = "mock-chat,mock-long,mock-tool,mock-slow,mock-error"
PRESET_VALUES = [
    '"mock-local"',
    '"本地模拟模型（不消耗 token）"',
    '"openai-completions"',
    '"http://127.0.0.1:18099"',
    '"%s"' % MODEL_LIST,
    '"mock-key"',
]


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _block(src, start_marker, end_marker):
    start = src.find(start_marker)
    assert start >= 0, "找不到块起点: " + start_marker
    end = src.find(end_marker, start)
    assert end > start, "找不到块终点: " + end_marker
    return src[start:end]


# ---------------------------------------------------------------------
# 1. 静态契约
# ---------------------------------------------------------------------
def _settings_contract(src):
    """返回 (ok, 原因)；反跑用例复用同一判据。"""
    form = _block(src, "function 渲染添加表单", "function 渲染候选弹窗")
    if 'class="settings-sc-btn settings-provider-mock"' not in form:
        return False, "添加表单缺模拟模型入口按钮（settings-provider-mock）"
    if ENTRY_TEXT not in form:
        return False, "入口按钮文案不是「%s」" % ENTRY_TEXT
    if "settings-provider-mock-hint" not in form:
        return False, "添加表单缺本机模拟提示行"
    if HINT_SCRIPT not in src:
        return False, "提示缺启动命令「%s」" % HINT_SCRIPT
    if HINT_LOOPBACK not in src or "不消耗真实 token" not in src:
        return False, "提示缺「仅本机回环 / 不消耗真实 token」说明"
    if 'data-field="models"' not in form:
        return False, "添加表单缺模型列表输入框（data-field=models）"

    preset = _block(src, "var 模拟模型预设 = {", "function 取模拟模型预设")
    for needle in PRESET_VALUES:
        if needle not in preset:
            return False, "模拟模型预设缺值: " + needle

    handler = _block(src, "function onProviderMockPreset(btn)", "// T-0644：删除模型提供商")
    for needle in ('ST.providersView["校验"] = { route: 预设.route',
                   'ST.providersView["baseURL"] = 预设.baseURL',
                   'ST.providersView["显示名"] = 预设.显示名',
                   'ST.providersView["api"] = 预设.api',
                   'ST.providersView["模型列表"] = 预设.模型列表',
                   "暂存密钥 = 预设.apiKey",
                   "renderContent()"):
        if needle not in handler:
            return False, "预填实现缺: " + needle
    # 只预填、不自动保存：handler 里不得直接发请求或调用提交链路
    for forbidden in ('api("POST"', 'api("GET"', "提交提供商(表单", "onProviderSubmit("):
        if forbidden in handler:
            return False, "点击预设不应自动保存，但实现里出现: " + forbidden
    if 'ST.providersView["apiKey"]' in src or 'ST.providersView["密钥"]' in src:
        return False, "占位密钥被写进前端视图状态（应只走瞬态槽与密码框）"

    click = _block(src, "function onContentClick(e)", "function onObClick(e)")
    if ".settings-provider-mock" not in click or "onProviderMockPreset(" not in click:
        return False, "onContentClick 缺 .settings-provider-mock 入口分支"

    submit_btn = _block(src, "function onProviderSubmit(btn)", "function onProviderMockPreset(btn)")
    if "解析模型列表(表单.模型列表)" not in submit_btn:
        return False, "onProviderSubmit 未读取预填的模型列表"
    if "提交提供商(表单, 模型表)" not in submit_btn:
        return False, "onProviderSubmit 未把模型表交给既有提交链路"

    submit_fn = _block(src, "function 提交提供商(表单, 模型表)", "function onProviderSubmit(btn)")
    if 'api("POST", "/api/settings/providers", 载荷)' not in submit_fn:
        return False, "保存未走既有 POST /api/settings/providers 链路"

    if "模拟模型预设: 取模拟模型预设" not in src:
        return False, "预设纯函数未导出（node 判据驱不动）"
    return True, ""


def test_静态_本地模拟模型预设入口与保存链路():
    ok, why = _settings_contract(_read(SETTINGS_JS))
    assert ok, why


def test_静态_不新增外部脚本或前端框架():
    js = _read(SETTINGS_JS)
    css = _read(SETTINGS_CSS)
    for text, label in ((js, "settings.js"), (css, "settings.css")):
        lower = text.lower()
        for bad in ("cdn.", "unpkg.com", "jsdelivr", "cdnjs", "googleapis"):
            assert bad not in lower, label + " 出现外部 CDN 依赖: " + bad
        for url in re.findall(r"https?://[^\s\"'<>)]+", text):
            assert "127.0.0.1" in url or "localhost" in url, \
                label + " 出现非本机 URL: " + url
    assert not re.search(r"<script[^>]+src=", js, re.I), "settings.js 注入了外链脚本"
    assert not re.search(r"import\s+.*from\s+['\"]", js), "settings.js 引入了外部模块"
    # 新样式仅用既有 CSS 变量，不引外部字体/图片
    preset_css = _block(css, ".settings-provider-preset", ".settings-provider-mock-hint")
    assert "url(" not in preset_css
    assert "@import" not in preset_css


# ---------------------------------------------------------------------
# 2. 反跑：判据必须能抓出退化
# ---------------------------------------------------------------------
def test_反跑_删掉入口按钮判据立红():
    src = _read(SETTINGS_JS)
    needle = 'class="settings-sc-btn settings-provider-mock">\' +'
    assert needle in src, "反跑未生效：找不到入口按钮"
    mutated = src.replace(needle, 'class="settings-sc-btn settings-noop">\' +', 1)
    ok, why = _settings_contract(mutated)
    assert not ok, "反跑失败：删掉入口按钮后契约仍绿\n" + why


def test_反跑_预设值被改判据立红():
    src = _read(SETTINGS_JS)
    line = '    route: "mock-local",\n'
    assert line in src, "反跑未生效：找不到预设 route 行"
    mutated = src.replace(line, '    route: "",\n', 1)
    ok, why = _settings_contract(mutated)
    assert not ok, "反跑失败：改坏预设 route 后契约仍绿\n" + why


def test_反跑_预填时偷偷自动保存判据立红():
    src = _read(SETTINGS_JS)
    line = "    暂存密钥 = 预设.apiKey;\n    renderContent();\n"
    assert line in src, "反跑未生效：找不到预填 handler 插入点"
    mutated = src.replace(
        line,
        '    暂存密钥 = 预设.apiKey;\n    api("POST", "/api/settings/providers", {});\n    renderContent();\n',
        1,
    )
    ok, why = _settings_contract(mutated)
    assert not ok, "反跑失败：预填时自动保存后契约仍绿\n" + why


def test_反跑_删掉点击分支判据立红():
    src = _read(SETTINGS_JS)
    line = '    if (t.closest(".settings-provider-mock")) { onProviderMockPreset(t.closest(".settings-provider-mock")); return; }\n'
    assert line in src, "反跑未生效：找不到入口点击分支"
    ok, why = _settings_contract(src.replace(line, "", 1))
    assert not ok, "反跑失败：删掉入口分支后契约仍绿\n" + why


# ---------------------------------------------------------------------
# 3. node：纯函数与渲染纯断言（无 DOM 环境）
# ---------------------------------------------------------------------
NODE_SCRIPT = r'''
"use strict";
require("./webui/settings.js");
var A = globalThis.SettingsApply || {};
var failed = 0, passed = 0;
function eq(actual, expected, label) {
  if (String(actual) === String(expected)) { passed++; }
  else { failed++; console.error("FAIL " + label + ": expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual)); }
}
function has(text, needle, label) {
  if (String(text).indexOf(needle) >= 0) { passed++; }
  else { failed++; console.error("FAIL " + label + "：缺少 " + JSON.stringify(needle)); }
}
function lacks(text, needle, label) {
  if (String(text).indexOf(needle) < 0) { passed++; }
  else { failed++; console.error("FAIL " + label + "：不应出现 " + JSON.stringify(needle)); }
}

if (typeof A.模拟模型预设 !== "function") {
  console.error("FAIL 缺少 SettingsApply.模拟模型预设（node 导出点）");
  process.exit(1);
}
if (typeof A.解析模型列表 !== "function") {
  console.error("FAIL 缺少 SettingsApply.解析模型列表（node 导出点）");
  process.exit(1);
}
if (typeof A.渲染添加表单 !== "function") {
  console.error("FAIL 缺少 SettingsApply.渲染添加表单");
  process.exit(1);
}

var P = A.模拟模型预设();
eq(P.route, "mock-local", "预设 route");
eq(P["显示名"], "本地模拟模型（不消耗 token）", "预设显示名");
eq(P.api, "openai-completions", "预设协议");
eq(P.baseURL, "http://127.0.0.1:18099", "预设 baseURL");
eq(P["模型列表"], "mock-chat,mock-long,mock-tool,mock-slow,mock-error", "预设模型列表");
eq(P.apiKey, "mock-key", "预设占位密钥");

var 模型 = A.解析模型列表(P["模型列表"]);
eq(模型.length, 5, "解析出 5 个模型");
eq(模型.join("|"), "mock-chat|mock-long|mock-tool|mock-slow|mock-error", "模型顺序保持");
eq(A.解析模型列表(" a , b ，a\nc ").join("|"), "a|b|c", "逗号/换行分隔并去重");

// 空视图：入口按钮与提示行存在；密码框 value 恒空、HTML 不回显 mock-key
var form0 = A.渲染添加表单([], {});
has(form0, "settings-provider-mock", "添加表单含入口按钮");
has(form0, "使用本地模拟模型（不消耗 token）", "添加表单含入口文案");
has(form0, "python scripts/模拟大模型.py", "添加表单含启动命令提示");
has(form0, "全程仅本机回环", "添加表单含仅本机回环提示");
has(form0, "不消耗真实 token", "添加表单含不消耗 token 提示");
has(form0, 'data-field="models"', "添加表单含模型列表输入框");
lacks(form0, "mock-key", "渲染 HTML 不暴露占位密钥");

// 预填后视图：四个字段 + 模型列表被渲染进表单
var form1 = A.渲染添加表单([], {
  "校验": { route: P.route, "消息": "" },
  baseURL: P.baseURL,
  "显示名": P["显示名"],
  api: P.api,
  "模型列表": P["模型列表"]
});
has(form1, 'value="mock-local"', "预填 Provider ID");
has(form1, 'value="http://127.0.0.1:18099"', "预填 API 地址");
has(form1, 'value="本地模拟模型（不消耗 token）"', "预填显示名称");
has(form1, 'value="openai-completions" selected', "预填协议选中 openai-completions");
has(form1, 'value="mock-chat,mock-long,mock-tool,mock-slow,mock-error"', "预填模型列表");
lacks(form1, "mock-key", "预填视图 HTML 不回显占位密钥");
lacks(form1, " checked", "预设默认不勾选「设为当前」");

// 与既有保存链路同形：组装提供商载荷 → POST /api/settings/providers
var 载荷 = A.组装提供商载荷({
  route: P.route, base: P.baseURL, key: P.apiKey,
  display: P["显示名"], api: P.api, "设当前": false
}, 模型);
eq(载荷.provider, "mock-local", "载荷 provider");
eq(载荷.baseURL, "http://127.0.0.1:18099", "载荷 baseURL");
eq(载荷.api, "openai-completions", "载荷 api");
eq(载荷.apiKey, "mock-key", "载荷 apiKey（仅占位）");
eq(载荷["显示名"], "本地模拟模型（不消耗 token）", "载荷显示名");
eq(载荷.models.length, 5, "载荷带 5 个模型");
eq(载荷.models[4], "mock-error", "载荷模型顺序");
eq(载荷["设为当前"], false, "载荷默认不切换当前模型");

if (failed) {
  console.error("FAILED " + failed + " / " + (failed + passed));
  process.exit(1);
}
console.log("OK " + passed + " assertions");
'''


@pytest.mark.skipif(shutil.which("node") is None, reason="需要 node 驱动前端纯函数断言")
def test_node_预设值与渲染纯断言():
    proc = subprocess.run(
        ["node", "-e", NODE_SCRIPT], cwd=ROOT, capture_output=True,
        text=True, encoding="utf-8", timeout=60,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    assert proc.returncode == 0, out[-3000:]
    assert "OK " in out, out[-1000:]


@pytest.mark.skipif(shutil.which("node") is None, reason="需要 node 检查 JS 语法")
def test_node语法():
    proc = subprocess.run(
        ["node", "--check", SETTINGS_JS], cwd=ROOT, capture_output=True,
        text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-2000:]