# -*- coding: utf-8 -*-
"""T-0638：「添加模型提供商」链路打通的判据。

用户报「以前能添加成功」，实测这条链路从来没接通：前端按钮无 handler，
服务端无写入端点，GET 又把可配置目录写死成 []。本文件钉死四件事：

1. 静态契约：settings.js 有 onProviderSubmit 且 onContentClick 有 submit 分支；
   web服务器.light 有 POST /api/settings/providers 路由与 handler；
2. 行为：起真服务（内核分配端口 + 处理循环 + 真实 HTTP 客户端，模型端 mock），
   POST 合法体 → 200；GET 多出该行；同一份 providers.json 重启后仍在；
3. 负例：route 大写 / 空 baseURL / 重复 route / 非法协议 → 400 且响应体含逐字消息；
4. 红线：apiKey 明文不进 providers.json、不进任何响应、不进 stdout；
   discover 未注入响应时走服务端真实 HTTP（成功出候选、失败 400 带逐字原因）。

反跑：删掉 onContentClick 的 submit 分支 → 静态契约立红（不许假绿）。
"""
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")
SETTINGS_JS = os.path.join(ROOT, "webui", "settings.js")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")
CATALOG_LIGHT = os.path.join(ROOT, "src", "模型目录.light")

pytestmark = pytest.mark.timeout(180)

SECRET = "sk-t0638-secret"


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------------------
# 静态契约（纯文本，快）
# ---------------------------------------------------------------------
def _frontend_contract(src):
    """返回 (ok, 原因)；反跑用例复用同一判据，保证不是写死的假断言。"""
    if "function onProviderSubmit(btn)" not in src:
        return False, "缺 onProviderSubmit(btn)"
    start = src.find("function onContentClick(e)")
    end = src.find("function onObClick(e)", start)
    if start < 0 or end < 0:
        return False, "找不到 onContentClick 块"
    block = src[start:end]
    if ".settings-provider-submit" not in block or "onProviderSubmit(" not in block:
        return False, "onContentClick 缺 .settings-provider-submit 分支"
    if 'POST", "/api/settings/providers"' not in src:
        return False, "前端未 POST /api/settings/providers"
    if 'api("GET", "/api/settings/providers")' not in block and \
            'api("GET", "/api/settings/providers")' not in src[src.find("function onProviderSubmit"):
                                                                src.find("function onProviderSubmit") + 4000]:
        return False, "成功后未重拉 GET /api/settings/providers"
    # 删除按钮保持现状：只弹 confirm，不真删（本卡不许顺手改删除）
    if ".settings-provider-del" not in block or 'window.confirm("删除 " + prov + "？")' not in block:
        return False, "删除分支被改动了（本卡要求保持现状）"
    if "settings-provider-submit-err" not in src:
        return False, "缺提交错误回显位"
    if 'esc(提交中 ? "保存中…" : "添加")' not in src:
        return False, "提交中按钮未显示「保存中…」"
    return True, ""


def _server_contract(src):
    if "段落 处理保存提供商(请求)" not in src:
        return False, "缺 POST 写入 handler"
    if '方法 == "POST" 且 路径 == "/api/settings/providers"' not in src:
        return False, "缺 POST 路由分派"
    if "段落 错误JSON400(消息)" not in src:
        return False, "缺逐字 400 JSON 出口"
    for needle in ('"providers.json"', "模型目录.校验收据路由", "模型目录.派生凭据引用",
                   "模型目录.渲染提供商目录(已注册, 可配置, 命名空间表)"):
        if needle not in src:
            return False, "服务端缺 " + needle
    if "HTTP获取(地址, 10, 头)" not in src:
        return False, "discover 未走服务端真实 HTTP（10s 超时）"
    return True, ""


def test_静态契约_前端submit分支存在():
    ok, why = _frontend_contract(_read(SETTINGS_JS))
    assert ok, why


def test_静态契约_服务端写入端点存在():
    ok, why = _server_contract(_read(WEB_LIGHT))
    assert ok, why


def test_静态契约_模型目录纯函数签名未改():
    src = _read(CATALOG_LIGHT)
    for needle in ("段落 校验收据路由(route, 既有路由表):",
                   "段落 派生凭据引用(route):",
                   "段落 合并提供商目录(已注册表, 可配置表):",
                   "段落 渲染提供商目录(已注册表, 可配置表, 命名空间表):"):
        assert needle in src, "模型目录既有纯函数签名被改了: " + needle


def test_反跑_删掉submit分支静态契约立红():
    src = _read(SETTINGS_JS)
    branch = '    if (t.closest(".settings-provider-submit")) { onProviderSubmit(t.closest(".settings-provider-submit")); return; }\n'
    assert branch in src, "反跑未生效：找不到预期的 submit 分支"
    mutated = src.replace(branch, "", 1)
    ok, why = _frontend_contract(mutated)
    assert not ok, "反跑失败：删掉 submit 分支后静态契约仍绿（判据假绿）\n" + why


# ---------------------------------------------------------------------
# 行为：真服务 + 真实 HTTP（模型端由 pytest 内的 mock HTTP 服务承担）
# ---------------------------------------------------------------------
class _ModelsHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"data": [{"id": "mock-model-1", "name": "Mock Model 1"}]},
                          ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def models_server():
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _ModelsHandler)
    srv.daemon_threads = True
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        yield "http://127.0.0.1:%d/v1" % srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)


_LIGHT = r'''
从 web服务器 导入 全局服务, 路由处理器
从 HTTP服务端 导入 处理循环
从 真实HTTP客户端 导入 真实GET, 真实POST
从 总入口 导入 组装注册表
从 文件系统 导入 路径连接, 读取文件, 文件存在
从 字符串处理 导入 编码
从 JSON 导入 解析JSON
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
  返回 等待 真实GET("127.0.0.1", 端口, 路径, "", 8.0)

异步 段落 起服务(根, 基):
  全局服务.配置(新建 模拟客户端(), 组装注册表(), 根, 5.0, "", [], 路径连接(基, "t0638.env"))
  设 忽略任务 为 创建任务(处理循环(全局服务.服务端))

异步 段落 主测试:
  设 基 为 当前目录()
  设 根 为 路径连接(基, "t0638_root")
  等待 起服务(根, 基)

  # ① 合法登记（不带「设为当前」）：只写 providers.json，不动 .env
  设 体 为 '{"provider":"my-route","baseURL":"http://127.0.0.1:9/v1","api":"openai-completions","apiKey":"sk-t0638-secret","显示名":"我的模型","models":["m1"]}'
  设 r 为 等待 请求("POST", "/api/settings/providers", 体)
  断言相等(r["状态"], 200, "POST_200")
  断言真(r["体"].查找("MY_ROUTE_API_KEY") >= 0, "响应含凭据引用名")
  断言真(r["体"].查找("sk-t0638-secret") < 0, "响应不得含密钥明文")
  打印("POST_OK=" + 转字符串(r["体"]))

  # ② GET 立刻多出该行
  设 g 为 等待 请求("GET", "/api/settings/providers", "")
  断言相等(g["状态"], 200, "GET_200")
  断言真(g["体"].查找("my-route") >= 0, "GET 列表含新提供商")
  断言真(g["体"].查找("我的模型") >= 0, "GET 列表含显示名")
  打印("GET1=" + 转字符串(g["体"]))

  # ③ 负例：400 文案逐字可读
  设 大写 为 等待 请求("POST", "/api/settings/providers", '{"provider":"Bad-Route","baseURL":"http://x"}')
  断言相等(大写["状态"], 400, "大写route_400")
  断言真(大写["体"].查找("需以小写字母开头，之后可用小写字母、数字和短横线。") >= 0, "大写route逐字消息")
  打印("BAD_ROUTE=" + 转字符串(大写["体"]))
  设 空地址 为 等待 请求("POST", "/api/settings/providers", '{"provider":"empty-base","baseURL":""}')
  断言相等(空地址["状态"], 400, "空baseURL_400")
  断言真(空地址["体"].查找("请先填写 API 地址，再添加。") >= 0, "空地址逐字消息")
  打印("BAD_BASE=" + 转字符串(空地址["体"]))
  设 重复 为 等待 请求("POST", "/api/settings/providers", '{"provider":"my-route","baseURL":"http://x"}')
  断言相等(重复["状态"], 400, "重复route_400")
  断言真(重复["体"].查找("已有提供商使用了这个 ID。") >= 0, "重复route逐字消息")
  打印("DUP_ROUTE=" + 转字符串(重复["体"]))
  设 坏协议 为 等待 请求("POST", "/api/settings/providers", '{"provider":"bad-proto","baseURL":"http://x","api":"bogus"}')
  断言相等(坏协议["状态"], 400, "非法协议_400")
  断言真(坏协议["体"].查找("API 协议须为 anthropic-messages / openai-completions / openai-responses 之一。") >= 0, "协议逐字消息")
  打印("BAD_API=" + 转字符串(坏协议["体"]))

  # ④ discover：未注入「响应」→ 服务端真实 HTTP 拉 mock /models
  设 模拟基址 为 环境变量("LH_T0638_BASE_URL", "")
  断言真(模拟基址 != "", "mock 基址已注入")
  设 发现体 为 "{\"baseURL\":\"" + 模拟基址 + "\",\"api\":\"openai-completions\",\"apiKey\":\"sk-discover-secret\"}"
  设 d 为 等待 请求("POST", "/api/settings/providers/discover", 发现体)
  断言相等(d["状态"], 200, "discover_200")
  断言真(d["体"].查找("mock-model-1") >= 0, "discover 返回真实候选")
  断言真(d["体"].查找("sk-discover-secret") < 0, "discover 响应不得含密钥")
  打印("DISCOVER_OK=" + 转字符串(d["体"]))
  设 失败体 为 '{"baseURL":"http://127.0.0.1:9/v1","api":"openai-completions","apiKey":""}'
  设 df 为 等待 请求("POST", "/api/settings/providers/discover", 失败体)
  断言相等(df["状态"], 400, "discover失败_400")
  断言真(df["体"].查找("获取可用模型失败:") >= 0, "discover失败逐字原因")
  打印("DISCOVER_FAIL=" + 转字符串(df["体"]))

  # ⑤ 设为当前：写 .env（密钥只进这里）+ 热更新客户端
  设 当前体 为 '{"provider":"current-route","baseURL":"http://127.0.0.1:9/v1","api":"openai-completions","apiKey":"sk-t0638-secret","显示名":"当前模型","models":["chosen-model"],"设为当前":true}'
  设 c 为 等待 请求("POST", "/api/settings/providers", 当前体)
  断言相等(c["状态"], 200, "设为当前_200")
  断言相等(全局服务.配置元数据["model"], "chosen-model", "当前模型已热更新")
  设 环境路径 为 路径连接(基, "t0638.env")
  断言真(文件存在(环境路径), ".env 已写")
  设 环境文本 为 读取文件(环境路径)
  断言真(字符串包含(环境文本, "OPENAI_API_KEY=sk-t0638-secret"), "密钥进 .env")
  断言真(字符串包含(环境文本, "/chat/completions"), ".env 端点已补全")
  打印("SET_CURRENT=" + 转字符串(c["体"]))

  # ⑥ 重启（同一份 providers.json）→ 两行仍在
  全局服务.停止()
  等待 起服务(根, 基)
  设 g2 为 等待 请求("GET", "/api/settings/providers", "")
  断言相等(g2["状态"], 200, "重启后GET_200")
  断言真(g2["体"].查找("my-route") >= 0, "重启后 my-route 仍在")
  断言真(g2["体"].查找("current-route") >= 0, "重启后 current-route 仍在")
  打印("GET2=" + 转字符串(g2["体"]))

  # ⑦ providers.json 快照（无密钥，只有凭据引用名）
  设 目录文件 为 路径连接(根, "providers.json")
  断言真(文件存在(目录文件), "providers.json 已落盘")
  设 目录文本 为 读取文件(目录文件)
  断言真(字符串包含(目录文本, "MY_ROUTE_API_KEY"), "providers.json 存凭据引用名")
  断言真(字符串包含(目录文本, "CURRENT_ROUTE_API_KEY"), "providers.json 存第二行凭据引用名")
  断言真(字符串包含(目录文本, "sk-t0638-secret") == 假, "providers.json 不得含密钥明文")
  打印("PROVIDERS_JSON=" + 转字符串(目录文本))

  全局服务.停止()
  打印("T0638_BEHAVIOR_PASS")
  _exit(0)

异步 运行 主测试()
'''


def _run_light(models_base_url):
    """在独立临时目录跑真服务；保留 workdir 到断言结束（清理由本函数负责）。"""
    wd = tempfile.mkdtemp(prefix="t0638_")
    lf = os.path.join(wd, "t0638_behavior.light")
    with open(lf, "w", encoding="utf-8") as fh:
        fh.write(_LIGHT)
    env = dict(os.environ)
    env["LH_T0638_BASE_URL"] = models_base_url
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["HARNESS_PY"] = sys.executable
    env["HARNESS_WEB_NO_OPEN"] = "1"
    env.pop("OPENAI_API_KEY", None)
    env.pop("MY_ROUTE_API_KEY", None)
    env.pop("CURRENT_ROUTE_API_KEY", None)
    try:
        p = subprocess.run([sys.executable, RUNNER, lf], cwd=wd, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=170)
        return p.returncode, (p.stdout or "") + (p.stderr or ""), wd
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) \
            else (exc.stdout or "")
        err = (exc.stderr or b"").decode("utf-8", "replace") if isinstance(exc.stderr, bytes) \
            else (exc.stderr or "")
        return -1, out + err + "\nTIMEOUT", wd


def test_行为_真服务写入持久化负例与发现(models_server):
    rc, out, wd = _run_light(models_server)
    try:
        assert rc == 0 and "T0638_BEHAVIOR_PASS" in out, \
            "真服务行为失败 rc=%s\n%s" % (rc, out[-4000:])
        # 逐字消息都进响应体
        for needle in ("需以小写字母开头，之后可用小写字母、数字和短横线。",
                       "请先填写 API 地址，再添加。", "已有提供商使用了这个 ID。",
                       "API 协议须为 anthropic-messages / openai-completions / openai-responses 之一。",
                       "获取可用模型失败:"):
            assert needle in out, "响应体缺逐字消息: " + needle
        # 红线：密钥明文不进 providers.json / 响应 / 日志
        providers = _read(os.path.join(wd, "t0638_root", "providers.json"))
        assert SECRET not in providers, "providers.json 出现密钥明文"
        assert "sk-discover-secret" not in providers
        assert SECRET not in out, "stdout/stderr 出现密钥明文"
        assert "sk-discover-secret" not in out
        payload = json.loads(providers)
        rows = payload["提供商"]
        assert {r["provider"] for r in rows} == {"my-route", "current-route"}
        for row in rows:
            assert set(row.keys()) == {"provider", "显示名", "baseURL", "api", "凭据引用", "模型"}, \
                "provider 行形状不符契约: " + str(sorted(row.keys()))
            assert "apiKey" not in row and "密钥" not in row, "provider 行出现密钥字段"
    finally:
        shutil.rmtree(wd, ignore_errors=True)
