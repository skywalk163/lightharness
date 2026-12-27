# -*- coding: utf-8 -*-
"""T-1346：lightharness 供应商增删链路 7 项缺陷回归判据。

覆盖：
1. 真实模型页 renderModelHtml 输出 + 点击分派可发 DELETE（删除中禁用态 + 行内错误）；
2. 统一保留路由表（deepseek-account / deepseek-official 添加/编辑 400）；
   deepseek-account 历史残留允许清理；
3. 显式当前 provider 路由（空模型列表设为当前、编辑当前后删除都能回退内置）；
4. 内置回退端点带 /chat/completions；
5. baseURL 尾斜杠规范化（无 //chat/completions）；
6. apiKey / 模型 ID / 显示名换行与控制字符 400 拒绝，历史 .env 注入残留清理；
测试不写真实密钥、不发外部网络请求。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")
SETTINGS_JS = os.path.join(ROOT, "webui", "settings.js")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")
CATALOG_LIGHT = os.path.join(ROOT, "src", "模型目录.light")

pytestmark = pytest.mark.timeout(240)


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------------------
# 静态契约
# ---------------------------------------------------------------------
def test_静态_统一保留路由与服务端修复点():
    src = _read(WEB_LIGHT)
    needles = [
        '设 内置回退端点 为 "https://api.deepseek.com/chat/completions"',
        "段落 规范化端点(基址):",
        "模型目录.取保留路由表()",
        "模型目录.是保留路由(路由)",
        "current-provider.json",
        "段落 是当前提供商(根, 行, 配置):",
        "API 密钥不得包含换行或控制字符",
        "模型 ID 不得包含换行或控制字符",
        "显示名称不得包含换行或控制字符",
        "已切换内置",
    ]
    for needle in needles:
        assert needle in src, "服务端缺修复点: " + needle
    cat = _read(CATALOG_LIGHT)
    assert '设 保留路由表 为 ["deepseek-official", "deepseek-account"]' in cat
    assert "段落 是保留路由(route):" in cat
    assert "段落 取保留路由表():" in cat
    assert "可清理残留" in cat, "模型目录缺 deepseek-account 历史残留清理策略"


def test_静态_真实模型页复用提供商行且分派兼容两套类名():
    src = _read(SETTINGS_JS)
    assert "h += 渲染提供商行(p, true);" in src, "renderModelHtml 未复用 渲染提供商行"
    assert "settings-provider-del settings-model-del-btn" in src, "删除按钮缺统一类名"
    assert 't.closest(".settings-provider-del, .settings-model-del-btn")' in src
    assert 't.closest(".settings-provider-row, .settings-model-provider")' in src
    assert '模型集[0] || "deepseek-flash"' in src, "前端空模型回退模型口径未对齐"
    assert 'res["当前模型"]' in src, "前端未消费后端实际切换模型名"


# ---------------------------------------------------------------------
# 行为：真服务 + 真实 HTTP
# ---------------------------------------------------------------------
_LIGHT = r'''
从 web服务器 导入 全局服务
从 HTTP服务端 导入 处理循环
从 真实HTTP客户端 导入 真实GET, 真实POST, 真实请求
从 总入口 导入 组装注册表
从 文件系统 导入 路径连接, 读取文件, 文件存在, 写入文件
从 JSON 导入 解析JSON, 序列化JSON
从 os 导入 _exit

类 模拟客户端:
  属性 模型名 等于 "deepseek-chat"
  段落 对话响应(消息表, 选项表, 工具表):
    返回 []

段落 断言真(条件, 标签):
  如果 条件 == 假:
    抛出 新建 错误("断言失败[" + 标签 + "]")

段落 断言相等(实际, 期望, 标签):
  如果 实际 != 期望:
    抛出 新建 错误("断言失败[" + 标签 + "]：实际=" + 转字符串(实际) + " 期望=" + 转字符串(期望))

异步 段落 请求(方法, 路径, 体文本):
  设 端口 为 全局服务.端口()
  如果 方法 == "POST":
    返回 等待 真实POST("127.0.0.1", 端口, 路径, 体文本, "", 8.0)
  如果 方法 == "DELETE":
    返回 等待 真实请求("DELETE", "127.0.0.1", 端口, 路径, "", "", 8.0)
  返回 等待 真实GET("127.0.0.1", 端口, 路径, "", 8.0)

异步 段落 起服务(根, 基, 元数据):
  全局服务.配置(新建 模拟客户端(), 组装注册表(), 根, 5.0, "", 元数据, 路径连接(基, "t1346.env"))
  设 忽略任务 为 创建任务(处理循环(全局服务.服务端))

异步 段落 主测试:
  设 基 为 当前目录()
  设 根 为 路径连接(基, "t1346_root")
  设 环境路径 为 路径连接(基, "t1346.env")
  设 内置端点 为 "https://api.deepseek.com/chat/completions"
  设 元数据 为 ["configured": 0, "mock": 0, "model": "deepseek-flash", "endpoint": 内置端点, "has_key": 0]
  等待 起服务(根, 基, 元数据)

  # 1. 统一保留路由：deepseek-account / deepseek-official 添加/编辑均 400 逐字
  设 账号体 为 '{"provider":"deepseek-account","baseURL":"http://127.0.0.1:9/v1","apiKey":"sk-x","models":["m"]}'
  设 r账号 为 等待 请求("POST", "/api/settings/providers", 账号体)
  断言相等(r账号["状态"], 400, "账号添加400")
  断言真(r账号["体"].find("内置提供商不可删除") >= 0, "账号添加逐字")
  设 官方体 为 '{"provider":"deepseek-official","baseURL":"http://127.0.0.1:9/v1"}'
  设 r官方 为 等待 请求("POST", "/api/settings/providers", 官方体)
  断言相等(r官方["状态"], 400, "官方添加400")
  断言真(r官方["体"].find("内置提供商不可删除") >= 0, "官方添加逐字")
  设 账号编辑体 为 '{"provider":"deepseek-account","baseURL":"http://127.0.0.1:9/v1","编辑":true,"models":["m"]}'
  设 r账号编辑 为 等待 请求("POST", "/api/settings/providers", 账号编辑体)
  断言相等(r账号编辑["状态"], 400, "账号编辑400")
  断言真(r账号编辑["体"].find("内置提供商不可删除") >= 0, "账号编辑逐字")
  设 d账号 为 等待 请求("DELETE", "/api/settings/providers/deepseek-account", "")
  断言相等(d账号["状态"], 400, "账号无残留删除400")
  断言真(d账号["体"].find("内置提供商不可删除") >= 0, "账号无残留删除逐字")

  # 2. baseURL 尾斜杠规范化 + 显式当前 provider 路由记录
  设 斜杠体 为 '{"provider":"slash-route","baseURL":"http://127.0.0.1:9/v1/","api":"openai-completions","apiKey":"sk-slash","显示名":"斜杠路由","models":["slash-model"],"设为当前":true}'
  设 r斜杠 为 等待 请求("POST", "/api/settings/providers", 斜杠体)
  断言相等(r斜杠["状态"], 200, "斜杠_200")
  设 r斜杠体 为 解析JSON(r斜杠["体"])
  断言相等(r斜杠体["当前模型"], "slash-model", "斜杠当前模型")
  设 cfg1响应 为 等待 请求("GET", "/api/config", "")
  设 cfg1 为 解析JSON(cfg1响应["体"])
  断言相等(cfg1["endpoint"], "http://127.0.0.1:9/v1/chat/completions", "斜杠端点规范化")
  设 环境1 为 读取文件(环境路径)
  断言真(环境1.find("//chat/completions") < 0, ".env 不得出现双斜杠")
  断言真(环境1.find("OPENAI_BASE_URL=http://127.0.0.1:9/v1/chat/completions") >= 0, ".env 端点")
  设 当前1 为 解析JSON(读取文件(路径连接(根, "current-provider.json")))
  断言相等(当前1["provider"], "slash-route", "显式当前路由已记")
  断言相等(当前1["model"], "slash-model", "显式当前模型已记")
  打印("SLASH_OK=" + r斜杠["体"])

  # 3. 空模型列表设为当前 → 删除按显式路由回退内置
  设 空模型体 为 '{"provider":"empty-model-route","baseURL":"http://127.0.0.1:10/v2","api":"openai-completions","apiKey":"sk-empty","显示名":"空模型","models":[],"设为当前":true}'
  设 r空 为 等待 请求("POST", "/api/settings/providers", 空模型体)
  断言相等(r空["状态"], 200, "空模型_200")
  设 r空体 为 解析JSON(r空["体"])
  断言相等(r空体["当前模型"], "deepseek-flash", "空模型回退默认模型")
  设 cfg空响应 为 等待 请求("GET", "/api/config", "")
  设 cfg空 为 解析JSON(cfg空响应["体"])
  断言相等(cfg空["model"], "deepseek-flash", "空模型当前模型")
  断言相等(cfg空["endpoint"], "http://127.0.0.1:10/v2/chat/completions", "空模型端点")
  设 d空 为 等待 请求("DELETE", "/api/settings/providers/empty-model-route", "")
  断言相等(d空["状态"], 200, "空模型删除200")
  设 d空体 为 解析JSON(d空["体"])
  断言真(d空体["已切换内置"] != 假, "空模型删除已切换内置")
  设 cfg空后响应 为 等待 请求("GET", "/api/config", "")
  设 cfg空后 为 解析JSON(cfg空后响应["体"])
  断言相等(cfg空后["model"], "deepseek-flash", "空模型回退模型")
  断言相等(cfg空后["endpoint"], 内置端点, "空模型回退端点")
  设 环境空 为 读取文件(环境路径)
  断言真(环境空.find("OPENAI_BASE_URL=" + 内置端点) >= 0, "回退 .env 端点")
  断言真(环境空.find("OPENAI_API_KEY=") < 0, "回退清主密钥行")
  设 当前空 为 解析JSON(读取文件(路径连接(根, "current-provider.json")))
  断言相等(当前空["provider"], "", "回退清显式路由")
  打印("EMPTY_DELETE=" + d空["体"])

  # 4. 编辑当前供应商（改端点/模型/密钥）同步 .env/客户端/keys/显式路由；随后删除仍回退
  设 编辑添加体 为 '{"provider":"edit-route","baseURL":"http://127.0.0.1:9/v3","api":"openai-completions","apiKey":"sk-edit","显示名":"改前","models":["old-model"],"设为当前":true}'
  设 r改前 为 等待 请求("POST", "/api/settings/providers", 编辑添加体)
  断言相等(r改前["状态"], 200, "改前添加200")
  设 编辑体 为 '{"provider":"edit-route","baseURL":"http://127.0.0.1:9/v4/","api":"openai-completions","apiKey":"sk-edit2","显示名":"改后","models":["new-model"],"设为当前":false,"编辑":true}'
  设 r编辑 为 等待 请求("POST", "/api/settings/providers", 编辑体)
  断言相等(r编辑["状态"], 200, "编辑当前200")
  设 cfg改响应 为 等待 请求("GET", "/api/config", "")
  设 cfg改 为 解析JSON(cfg改响应["体"])
  断言相等(cfg改["endpoint"], "http://127.0.0.1:9/v4/chat/completions", "编辑当前端点")
  断言相等(cfg改["model"], "new-model", "编辑当前模型")
  设 环境改 为 读取文件(环境路径)
  断言真(环境改.find("OPENAI_API_KEY=sk-edit2") >= 0, "编辑当前同步密钥")
  断言真(环境改.find("OPENAI_BASE_URL=http://127.0.0.1:9/v4/chat/completions") >= 0, "编辑当前同步端点")
  断言真(环境改.find("OPENAI_MODEL=new-model") >= 0, "编辑当前同步模型")
  设 密钥改 为 解析JSON(读取文件(路径连接(根, "provider-keys.json")))
  断言相等(密钥改["EDIT_ROUTE_API_KEY"], "sk-edit2", "编辑当前同步 provider-keys")
  设 当前改 为 解析JSON(读取文件(路径连接(根, "current-provider.json")))
  断言相等(当前改["provider"], "edit-route", "编辑后显式路由不变")
  断言相等(当前改["model"], "new-model", "编辑后显式模型同步")
  设 d改 为 等待 请求("DELETE", "/api/settings/providers/edit-route", "")
  断言相等(d改["状态"], 200, "编辑后删除200")
  设 d改体 为 解析JSON(d改["体"])
  断言真(d改体["已切换内置"] != 假, "编辑后删除已切换内置")
  设 cfg改后响应 为 等待 请求("GET", "/api/config", "")
  设 cfg改后 为 解析JSON(cfg改后响应["体"])
  断言相等(cfg改后["model"], "deepseek-flash", "编辑后删除回退模型")
  断言相等(cfg改后["endpoint"], 内置端点, "编辑后删除回退端点")
  断言真(读取文件(路径连接(根, "provider-keys.json")).find("EDIT_ROUTE_API_KEY") < 0, "删除清 provider-keys")
  打印("EDIT_DELETE=" + d改["体"])

  # 5. 换行/控制字符注入入口 400 拒绝（逐字文案，不改盘）
  设 目录快照 为 读取文件(路径连接(根, "providers.json"))
  设 环境快照 为 读取文件(环境路径)
  设 坏密钥载荷 为 ["provider": "bad-key-route", "baseURL": "http://127.0.0.1:9/v1", "apiKey": "sk-bad" + "\n" + "EVIL=1", "models": ["m"]]
  设 rb1 为 等待 请求("POST", "/api/settings/providers", 序列化JSON(坏密钥载荷))
  断言相等(rb1["状态"], 400, "坏密钥400")
  断言真(rb1["体"].find("API 密钥不得包含换行或控制字符") >= 0, "坏密钥逐字")
  设 坏密钥载荷2 为 ["provider": "bad-key-route2", "baseURL": "http://127.0.0.1:9/v1", "apiKey": "sk-bad" + "\t" + "tab", "models": ["m"]]
  设 rb1b 为 等待 请求("POST", "/api/settings/providers", 序列化JSON(坏密钥载荷2))
  断言相等(rb1b["状态"], 400, "控制字符密钥400")
  断言真(rb1b["体"].find("API 密钥不得包含换行或控制字符") >= 0, "控制字符密钥逐字")
  设 坏模型载荷 为 ["provider": "bad-model-route", "baseURL": "http://127.0.0.1:9/v1", "apiKey": "sk-ok", "models": ["good" + "\n" + "EVIL=1"]]
  设 rb2 为 等待 请求("POST", "/api/settings/providers", 序列化JSON(坏模型载荷))
  断言相等(rb2["状态"], 400, "坏模型400")
  断言真(rb2["体"].find("模型 ID 不得包含换行或控制字符") >= 0, "坏模型逐字")
  设 坏显示载荷 为 ["provider": "bad-name-route", "baseURL": "http://127.0.0.1:9/v1", "apiKey": "sk-ok", "显示名": "好" + "\r" + "坏", "models": ["m"]]
  设 rb3 为 等待 请求("POST", "/api/settings/providers", 序列化JSON(坏显示载荷))
  断言相等(rb3["状态"], 400, "坏显示名400")
  断言真(rb3["体"].find("显示名称不得包含换行或控制字符") >= 0, "坏显示名逐字")
  断言相等(读取文件(路径连接(根, "providers.json")), 目录快照, "400 不得改 providers.json")
  断言相等(读取文件(环境路径), 环境快照, "400 不得改 .env")
  打印("INJECT_400=ok")

  # 6. deepseek-account 历史残留：GET 可删除=真；DELETE 允许清理；.env 注入残留清理
  设 残留JSON 为 '{"提供商":[{"provider":"deepseek-account","显示名":"历史残留","baseURL":"http://127.0.0.1:9/old","api":"openai-completions","凭据引用":"DEEPSEEK_ACCOUNT_API_KEY","模型":["legacy-model"]}]}'
  写入文件(路径连接(根, "providers.json"), 残留JSON)
  设 注入环境 为 "OPENAI_API_KEY=sk-good\nOPENAI_BASE_URL=http://old//chat/completions\nOPENAI_BASE_URL=http://injected\nOPENAI_MODEL=good-model\nOPENAI_MODEL=injected\nDEEPSEEK_ACCOUNT_API_KEY=legacy-key\nBAD\tLINE=1\nKEEP_ME=keep\n"
  写入文件(环境路径, 注入环境)
  设 g残留 为 等待 请求("GET", "/api/settings/providers", "")
  断言相等(g残留["状态"], 200, "残留GET200")
  设 残留页 为 解析JSON(g残留["体"])
  设 账号可删 为 假
  设 官方可删 为 真
  遍历 行 之 残留页["提供商行"]:
    如果 行["provider"] == "deepseek-account":
      设 账号可删 为 行["可删除"]
    如果 行["provider"] == "deepseek-official":
      设 官方可删 为 行["可删除"]
  断言相等(官方可删, 假, "官方内置不可删")
  断言相等(账号可删, 真, "历史账号残留标记可删")
  打印("RESIDUAL_PAGE=" + g残留["体"])
  设 d残留 为 等待 请求("DELETE", "/api/settings/providers/deepseek-account", "")
  断言相等(d残留["状态"], 200, "残留删除200")
  断言真(读取文件(路径连接(根, "providers.json")).find("deepseek-account") < 0, "残留已移除")
  设 环境后 为 读取文件(环境路径)
  打印("ENV_CLEANED=" + 环境后)
  断言真(环境后.find("DEEPSEEK_ACCOUNT_API_KEY=") < 0, "残留凭据行已删")
  断言真(环境后.find("KEEP_ME=keep") >= 0, "无关行保留")
  断言真(环境后.find("BAD") < 0, "控制字符脏行已清")
  断言真(环境后.find("OPENAI_BASE_URL=http://injected") >= 0, "保留最后端点行")
  断言真(环境后.find("http://old//chat/completions") < 0, "重复端点旧行已清")
  断言真(环境后.find("OPENAI_MODEL=injected") >= 0, "保留最后模型行")
  断言真(环境后.find("OPENAI_MODEL=good-model") < 0, "重复模型旧行已清")
  打印("ENV_CLEANED=" + 环境后)
  打印("T1346_BEHAVIOR_PASS")
  全局服务.停止()
  _exit(0)

异步 运行 主测试()
'''


def _run_behavior():
    wd = tempfile.mkdtemp(prefix="t1346_")
    lf = os.path.join(wd, "t1346_behavior.light")
    with open(lf, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_LIGHT)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["HARNESS_PY"] = sys.executable
    env["HARNESS_WEB_NO_OPEN"] = "1"
    for key in ("OPENAI_API_KEY", "EDIT_ROUTE_API_KEY", "EMPTY_MODEL_ROUTE_API_KEY",
                "SLASH_ROUTE_API_KEY", "DEEPSEEK_ACCOUNT_API_KEY"):
        env.pop(key, None)
    try:
        p = subprocess.run([sys.executable, RUNNER, lf], cwd=wd, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=230)
        return p.returncode, (p.stdout or "") + (p.stderr or ""), wd
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) \
            else (exc.stdout or "")
        err = (exc.stderr or b"").decode("utf-8", "replace") if isinstance(exc.stderr, bytes) \
            else (exc.stderr or "")
        return -1, out + err + "\nTIMEOUT", wd


@pytest.fixture(scope="module")
def behavior():
    rc, out, wd = _run_behavior()
    try:
        assert rc == 0 and "T1346_BEHAVIOR_PASS" in out, \
            "真服务行为失败 rc=%s\n%s" % (rc, out[-6000:])
        yield out, wd
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def test_行为_全链路修复(behavior):
    out, wd = behavior
    assert "SLASH_OK=" in out
    assert "EMPTY_DELETE=" in out
    assert "EDIT_DELETE=" in out
    assert "INJECT_400=ok" in out
    assert "RESIDUAL_PAGE=" in out
    assert "ENV_CLEANED=" in out
    # 测试密钥不得进 providers.json / stdout
    providers = _read(os.path.join(wd, "t1346_root", "providers.json"))
    for secret in ("sk-slash", "sk-empty", "sk-edit", "sk-edit2"):
        assert secret not in providers, "providers.json 出现密钥明文: " + secret
        assert secret not in out, "stdout 出现密钥明文: " + secret


# ---------------------------------------------------------------------
# 前端：真实 renderModelHtml + 真实点击分派 → DELETE（含删除中态与行内错误）
# ---------------------------------------------------------------------
_NODE_SCRIPT = r'''
const fs = require('fs');
const vm = require('vm');
globalThis.window = globalThis;
globalThis.confirm = () => true;
globalThis.Messages = { addSystem: () => {} };
let calls = [];
let mode = 'pending';
globalThis.fetch = function (url, init) {
  calls.push({ url: String(url), method: (init && init.method) || 'GET' });
  if (mode === 'pending') return new Promise(function () {});
  if (mode === 'fail') {
    return Promise.resolve({ ok: false, status: 500,
      text: function () { return Promise.resolve(JSON.stringify({ "错误": "删除失败演示" })); } });
  }
  var body = {};
  var u = String(url);
  if (u.indexOf('/api/settings/providers') >= 0) body = { "提供商行": [] };
  else if (u.indexOf('/api/settings') === 0) {
    body = { "页签": ["通用设置", "模型", "内置插件", "Agent预设"],
      "页签标识": ["general", "models", "builtin-plugins", "agent-presets"],
      "模型": { "说明": "", "协议选项": [], "模型行": [], "提供商行": [] } };
  }
  return Promise.resolve({ ok: true, status: 200,
    text: function () { return Promise.resolve(JSON.stringify(body)); } });
};
vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8'), { filename: 'settings.js' });
const SA = globalThis.SettingsApply;
const LS = globalThis.LightSettings;
if (!SA || typeof SA.渲染模型页 !== 'function' || typeof SA.点击分派 !== 'function')
  throw new Error('SettingsApply 缺少 渲染模型页 / 点击分派');
const row = { provider: 'ui-del-route', 显示名: 'UI删除', 凭据: { configured: true },
  可删除: true, 已声明: true, baseURL: 'http://127.0.0.1:9/v1', api: 'openai-completions', 模型: ['m'] };
LS._state.providers = { "提供商行": [row] };
const model = { 说明: '', 协议选项: [], 模型行: [], 提供商行: [row] };
const html = SA.渲染模型页(model, 'ok');
if (html.indexOf('settings-provider-row') < 0) throw new Error('真实模型页行缺 settings-provider-row');
if (html.indexOf('settings-provider-del') < 0) throw new Error('真实模型页删除按钮缺 settings-provider-del');
if (html.indexOf('settings-model-del-btn') < 0) throw new Error('真实模型页删除按钮缺 settings-model-del-btn');
if (html.indexOf('data-provider="ui-del-route"') < 0) throw new Error('真实模型页行缺 data-provider');
function makeEl(classes, attrs, parent) {
  var el = { classes: classes, attrs: attrs || {}, parent: parent || null };
  el.getAttribute = function (k) { return el.attrs[k] != null ? el.attrs[k] : null; };
  el.closest = function (sel) {
    var parts = sel.split(',').map(function (s) { return s.trim(); });
    var cur = el;
    while (cur) {
      for (var i = 0; i < parts.length; i++) {
        var p = parts[i];
        if (p.charAt(0) === '.' && cur.classes.indexOf(p.slice(1)) >= 0) return cur;
      }
      cur = cur.parent;
    }
    return null;
  };
  return el;
}
const rowEl = makeEl(['settings-model-provider', 'settings-provider-row'], { 'data-provider': 'ui-del-route' });
const btn = makeEl(['settings-sc-btn', 'settings-provider-del', 'settings-model-del-btn'], {}, rowEl);
mode = 'pending';
SA.点击分派({ target: btn });
if (!calls.length || calls[0].method !== 'DELETE' ||
    calls[0].url !== '/api/settings/providers/ui-del-route')
  throw new Error('点击真实模型页删除按钮未发 DELETE: ' + JSON.stringify(calls));
const htmlBusy = SA.渲染模型页(model, 'ok');
if (htmlBusy.indexOf('删除中…') < 0 || htmlBusy.indexOf('disabled') < 0)
  throw new Error('删除中禁用态缺失');
LS._state.providersView['删除中'] = '';
calls = [];
mode = 'fail';
SA.点击分派({ target: btn });
setTimeout(function () {
  try {
    var htmlErr = SA.渲染模型页(model, 'ok');
    if (htmlErr.indexOf('删除失败演示') < 0) throw new Error('行内错误未渲染: ' + htmlErr);
    if (htmlErr.indexOf('settings-provider-error') < 0) throw new Error('行内错误容器缺失');
    if (LS._state.providersView['删除中']) throw new Error('失败后删除中状态未清');
    console.log('NODE_UI_PASS');
  } catch (err) {
    console.error(err && err.stack ? err.stack : err);
    process.exit(1);
  }
}, 30);
'''


def test_前端_真实模型页删除按钮可发DELETE并渲染状态():
    p = subprocess.run(["node", "-e", _NODE_SCRIPT, SETTINGS_JS],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    out = (p.stdout or "") + (p.stderr or "")
    assert p.returncode == 0 and "NODE_UI_PASS" in out, "node 前端判据失败\n" + out[-3000:]