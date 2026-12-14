# -*- coding: utf-8 -*-
"""T-0880：自定义供应商的模型要能出现在会话模型选择器，并且选中后真的按供应商路由。

钉死：
1. GET /api/models 追加 providers.json 的模型（来源=自定义，提供商=route）；
2. 不勾「设为当前」也把密钥落到 <根>/provider-keys.json，GET providers 已配置=真；
3. 选中自定义模型发一轮请求 → 真打到该供应商的 /chat/completions（mock 上游收到 model）；
4. 非 openai-completions / 缺密钥 → 400 明确说明，不静默走错端点；
5. 选择器打开时重拉目录（app.js）。
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")
WEB_ENTRY = os.path.join(ROOT, "examples", "运行Web服务器.light")
APP_JS = os.path.join(ROOT, "webui", "app.js")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")
TOKEN = "t0880"
SECRET = "sk-t0880-secret"
MARK = "CUSTOM-UPSTREAM-OK"
pytestmark = pytest.mark.timeout(240)


# ---------------------------------------------------------------------
# 1. 静态契约
# ---------------------------------------------------------------------
def _open_contract(src):
    start = src.find("function openModelPopover()")
    assert start >= 0, "缺 openModelPopover"
    end = src.find("\n  }", start)
    block = src[start:end]
    if 'loadModels(sessionId || "")' not in block:
        return False, "打开模型选择器没有重拉 /api/models"
    return True, ""


def test_静态_选择器打开时刷新():
    ok, why = _open_contract(open(APP_JS, encoding="utf-8").read())
    assert ok, why


def test_反跑_去掉刷新契约立红():
    src = open(APP_JS, encoding="utf-8").read()
    line = '    loadModels(sessionId || "");\n'
    assert line in src, "反跑未生效"
    ok, why = _open_contract(src.replace(line, "", 1))
    assert not ok, "反跑失败：去掉刷新后契约仍绿\n" + why


def test_静态_服务端聚合与路由():
    src = open(WEB_LIGHT, encoding="utf-8").read()
    for needle in ('字典设置(行, "来源", "自定义")',
                   "段落 匹配模型提供商(根, 模型标识)",
                   "段落 取提供商密钥(根, 行)",
                   '"provider-keys.json"',
                   "暂不支持该提供商协议",
                   "未配置 API 密钥"):
        assert needle in src, "服务端缺 " + needle


# ---------------------------------------------------------------------
# 2. 真服务 + mock 上游
# ---------------------------------------------------------------------
class _Upstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    hits = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            _Upstream.hits.append(json.loads(raw.decode("utf-8")))
        except Exception:
            _Upstream.hits.append({})
        frames = [
            {"choices": [{"index": 0, "delta": {"role": "assistant"}}]},
            {"choices": [{"index": 0, "delta": {"content": MARK}}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
        ]
        body = "".join("data: " + json.dumps(f, ensure_ascii=False) + "\n\n" for f in frames)
        body = (body + "data: [DONE]\n\n").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _wait_port_file(path, proc, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            raise AssertionError("服务提前退出：\n" + out[-2000:])
        if os.path.exists(path):
            txt = open(path, "r", encoding="utf-8").read().strip()
            if txt.isdigit():
                return int(txt)
        time.sleep(0.2)
    raise AssertionError("等待端口文件超时：" + path)


def _req(port, path, obj=None):
    url = "http://127.0.0.1:%d%s%stoken=%s" % (port, path, "&" if "?" in path else "?", TOKEN)
    data = None if obj is None else json.dumps(obj, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=("GET" if obj is None else "POST"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def _delete(port, path):
    url = "http://127.0.0.1:%d%s%stoken=%s" % (port, path, "&" if "?" in path else "?", TOKEN)
    req = urllib.request.Request(url, method="DELETE")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def test_自定义模型可选且按供应商路由(tmp_path):
    _Upstream.hits = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Upstream)
    srv.daemon_threads = True
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    upstream_port = srv.server_address[1]
    port_file = tmp_path / "port.txt"
    env = dict(os.environ)
    env.update({
        "HARNESS_WEB_MOCK": "1",
        "HARNESS_WEB_NO_OPEN": "1",
        "HARNESS_WEB_TOKEN": TOKEN,
        "HARNESS_ROOT": str(tmp_path),
        "HARNESS_PORT_FILE": str(port_file),
    })
    proc = subprocess.Popen([sys.executable, RUNNER, WEB_ENTRY], cwd=str(tmp_path), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        port = _wait_port_file(port_file, proc)
        base = "http://127.0.0.1:%d/v1" % upstream_port
        add = {"provider": "my-custom", "baseURL": base, "api": "openai-completions",
               "apiKey": SECRET, "显示名": "T0880 供应商",
               "models": ["custom-model"], "设为当前": False}
        status, body = _req(port, "/api/settings/providers", add)
        assert status == 200, body

        status, body = _req(port, "/api/models")
        assert status == 200
        page = json.loads(body)
        rows = [r for r in page["模型"] if r.get("id") == "custom-model"]
        assert rows, "选择器目录没有自定义模型：" + body
        assert rows[0]["来源"] == "自定义", rows[0]
        assert rows[0]["提供商"] == "my-custom", rows[0]

        status, body = _req(port, "/api/settings/providers")
        prov = {r["provider"]: r for r in json.loads(body)["提供商行"]}["my-custom"]
        assert prov["已配置"] is True, "密钥没有落到 provider-keys.json：" + str(prov)

        keys_path = tmp_path / "provider-keys.json"
        assert keys_path.exists(), "provider-keys.json 没生成"
        keys = json.loads(keys_path.read_text(encoding="utf-8"))
        assert keys.get("MY_CUSTOM_API_KEY") == SECRET

        status, body = _req(port, "/v1/chat/completions", {
            "model": "custom-model",
            "messages": [{"role": "user", "content": "你好"}],
            "stream": False,
        })
        assert status == 200, body[-2000:]
        assert MARK in body, "回复里没有 mock 上游标记：" + body[-1000:]
        assert _Upstream.hits and _Upstream.hits[-1].get("model") == "custom-model", \
            "mock 上游没收到自定义模型请求：" + str(_Upstream.hits[-1:])

        # 未填密钥 → 明确 400，不静默走全局端点
        add2 = {"provider": "no-key", "baseURL": base, "api": "openai-completions",
                "models": ["nokey-model"], "设为当前": False}
        status, body = _req(port, "/api/settings/providers", add2)
        assert status == 200, body
        status, body = _req(port, "/v1/chat/completions", {
            "model": "nokey-model", "messages": [{"role": "user", "content": "hi"}], "stream": False,
        })
        assert status == 400 and "未配置 API 密钥" in body, body[-1000:]

        # 非 openai-completions → 明确 400
        add3 = {"provider": "anth", "baseURL": base, "api": "anthropic-messages",
                "apiKey": SECRET, "models": ["anth-model"], "设为当前": False}
        status, body = _req(port, "/api/settings/providers", add3)
        assert status == 200, body
        status, body = _req(port, "/v1/chat/completions", {
            "model": "anth-model", "messages": [{"role": "user", "content": "hi"}], "stream": False,
        })
        assert status == 400 and "暂不支持该提供商协议" in body, body[-1000:]

        # 删除 provider → provider-keys.json 里对应凭据同步清掉
        status, body = _delete(port, "/api/settings/providers/my-custom")
        assert status == 200, body
        keys = json.loads(keys_path.read_text(encoding="utf-8"))
        assert "MY_CUSTOM_API_KEY" not in keys, "删除后密钥仍留在 provider-keys.json：" + str(keys)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        srv.shutdown()
        srv.server_close()
        th.join(timeout=3)
