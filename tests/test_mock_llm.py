# -*- coding: utf-8 -*-
"""T-1162：本地模拟大模型脚本 scripts/模拟大模型.py 的离线判据。

全部走真实子进程 + 真实 HTTP（127.0.0.1 随机端口），不访问外网、不消耗真实 token：
  1. /healthz 200 且 models 含五个模型；
  2. mock-chat 非流式 JSON 形状、usage 存在、未知字段不报错；
  3. mock-chat 流式 SSE：content-type、data: JSON 帧、末尾 [DONE]、finish/usage 帧；
  4. mock-long 含标题/列表/表格/缩进代码块标记且长度足够，可被 max_tokens 截断；
  5. mock-tool 首轮返回 tool_calls（读文件 / README.md），带 role=tool 的第二轮返回最终文本；
     带 tools 但缺「读文件」时降级为普通文本；流式 tool_calls 帧也能拼出完整参数；
  6. mock-error 默认 429（带 Retry-After）及 --error-status 500 / 401 返回非 200 + JSON 错误体；
  7. 非回环 host 被拒绝（退出码非 0）；
  8. 静态检查：只 import 标准库、无外网 URL、不读取环境变量里的真实 key；
     运行日志不含请求头里的鉴权原值，只含请求行 / 模型名 / 状态码；
  9. GET /models 与 /v1/models：200、object=list、五个 id 与 /healthz 逐项一致；
     灯台（beacon）probe_llm_gateway 真调用判 ok、model_found=True；
     缺失 /models 的 404 服务上同一探针判红（反证判据有效）。
"""
from __future__ import annotations

import ast
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

pytestmark = pytest.mark.timeout(120)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "模拟大模型.py")
MODELS = ["mock-chat", "mock-long", "mock-tool", "mock-slow", "mock-error"]


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------------------
# 子进程模拟服务 + HTTP 客户端
# ---------------------------------------------------------------------
class MockProcess:
    def __init__(self, extra_args=()):
        cmd = [sys.executable, "-u", SCRIPT, "--port", "0"] + list(extra_args)
        self.proc = subprocess.Popen(
            cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
        self.lines = []
        self._queue = queue.Queue()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        self.url = self._wait_listening()

    def _read_loop(self):
        try:
            for line in self.proc.stdout:
                self.lines.append(line)
                self._queue.put(line)
        except Exception:  # noqa: BLE001 进程退出时管道关闭，忽略
            pass

    def _wait_listening(self, timeout=20):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise AssertionError("模拟服务提前退出：\n" + "".join(self.lines)[-2000:])
            try:
                line = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if line.startswith("MOCK_LLM_LISTENING "):
                return line.strip().split(" ", 1)[1]
        raise AssertionError("等待 MOCK_LLM_LISTENING 超时：\n" + "".join(self.lines)[-2000:])

    def stop(self):
        if self.proc.poll() is None:
            # 测试进程直接 kill（无状态、无需优雅退出）；部分受限环境会继承 SIGTERM 忽略
            self.proc.kill()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        try:
            self.proc.stdout.close()
        except Exception:  # noqa: BLE001
            pass


@pytest.fixture(scope="module")
def mock_server():
    svc = MockProcess(["--delay-ms", "5"])
    try:
        yield svc
    finally:
        svc.stop()


@pytest.fixture(scope="module")
def mock_error_500():
    svc = MockProcess(["--error-status", "500"])
    try:
        yield svc
    finally:
        svc.stop()


@pytest.fixture(scope="module")
def mock_error_401():
    svc = MockProcess(["--error-status", "401"])
    try:
        yield svc
    finally:
        svc.stop()


def http_call(url, payload=None, method="POST", headers=None, timeout=20):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json"}
    req_headers.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.headers, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read().decode("utf-8")


def sse_frames(text):
    frames = []
    for block in text.split("\n\n"):
        line = block.strip()
        if line.startswith("data: "):
            frames.append(line[len("data: "):])
    return frames


def chat(svc, payload, path="/chat/completions", headers=None):
    return http_call(svc.url + path, payload, headers=headers)


def parse_error(raw):
    data = json.loads(raw)
    assert isinstance(data.get("error"), dict), raw[:500]
    err = data["error"]
    assert isinstance(err.get("message"), str) and err["message"], raw[:500]
    assert isinstance(err.get("type"), str) and err["type"], raw[:500]
    assert isinstance(err.get("code"), str) and err["code"], raw[:500]
    return err


# ---------------------------------------------------------------------
# 1. /healthz
# ---------------------------------------------------------------------
def test_healthz_200_且列出五个模型(mock_server):
    status, headers, raw = http_call(mock_server.url + "/healthz", method="GET")
    assert status == 200
    assert "application/json" in headers.get("Content-Type", "")
    data = json.loads(raw)
    assert data.get("ok") is True
    assert data.get("service") == "lightharness-mock-llm"
    models = data.get("models")
    assert isinstance(models, list)
    for name in MODELS:
        assert name in models, "healthz models 缺 " + name
    assert len(models) == len(MODELS)


# ---------------------------------------------------------------------
# 2. mock-chat 非流式
# ---------------------------------------------------------------------
def test_mock_chat_非流式形状与未知字段(mock_server):
    payload = {
        "model": "mock-chat",
        "messages": [{"role": "user", "content": "请确认这段透传文本"}],
        "temperature": 0.2,
        "unknown_field": {"nested": [1, 2, 3]},
    }
    status, headers, raw = chat(mock_server, payload)
    assert status == 200
    assert "application/json" in headers.get("Content-Type", "")
    data = json.loads(raw)
    assert data.get("object") == "chat.completion"
    assert isinstance(data.get("id"), str) and data["id"]
    assert isinstance(data.get("created"), int)
    assert data.get("model") == "mock-chat"
    choice = data["choices"][0]
    message = choice["message"]
    assert message.get("role") == "assistant"
    content = message.get("content")
    assert isinstance(content, str) and "请确认这段透传" in content
    assert choice.get("finish_reason") == "stop"
    usage = data.get("usage")
    assert isinstance(usage, dict)
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        assert isinstance(usage.get(key), int), "usage 缺 " + key
    assert usage["completion_tokens"] > 0
    assert usage["total_tokens"] == usage["prompt_tokens"] + usage["completion_tokens"]

    # 兼容 /v1/chat/completions 路径
    status2, _, raw2 = chat(mock_server, payload, path="/v1/chat/completions")
    assert status2 == 200
    assert json.loads(raw2)["choices"][0]["message"]["content"] == content


# ---------------------------------------------------------------------
# 3. mock-chat 流式 SSE
# ---------------------------------------------------------------------
def test_mock_chat_流式SSE帧(mock_server):
    status, headers, non_stream_raw = chat(mock_server, {
        "model": "mock-chat",
        "messages": [{"role": "user", "content": "流式透传确认"}],
    })
    assert status == 200
    expected = json.loads(non_stream_raw)["choices"][0]["message"]["content"]

    status2, headers2, raw = chat(mock_server, {
        "model": "mock-chat",
        "stream": True,
        "messages": [{"role": "user", "content": "流式透传确认"}],
    })
    assert status2 == 200
    assert "text/event-stream" in headers2.get("Content-Type", "")
    assert raw.rstrip().endswith("data: [DONE]")
    frames = sse_frames(raw)
    assert frames[-1] == "[DONE]"
    json_frames = [json.loads(frame) for frame in frames[:-1]]
    assert len(json_frames) >= 3, "流式帧太少"
    first = json_frames[0]
    assert first["object"] == "chat.completion.chunk"
    assert first["choices"][0]["delta"].get("role") == "assistant"
    pieces = []
    for frame in json_frames:
        delta = frame["choices"][0].get("delta") or {}
        if delta.get("content"):
            pieces.append(delta["content"])
    assert "".join(pieces) == expected
    last = json_frames[-1]
    assert last["choices"][0].get("finish_reason") == "stop"
    usage = last.get("usage")
    assert isinstance(usage, dict) and usage.get("completion_tokens", 0) > 0


# ---------------------------------------------------------------------
# 4. mock-long 与 max_tokens 截断
# ---------------------------------------------------------------------
def test_mock_long_长回复含表格代码块且可截断(mock_server):
    status, _, raw = chat(mock_server, {
        "model": "mock-long",
        "messages": [{"role": "user", "content": "来一段长回复"}],
    })
    assert status == 200
    data = json.loads(raw)
    choice = data["choices"][0]
    assert choice["finish_reason"] == "stop"
    content = choice["message"]["content"]
    assert 1500 <= len(content) <= 2500, "mock-long 长度应在 1500–2500 字，实际 %d" % len(content)
    assert content.startswith("# "), "缺一级标题"
    assert "\n## " in content, "缺二级标题"
    assert "\n- " in content, "缺无序列表"
    assert "| --- |" in content, "缺表格分隔行"
    assert "\n    def " in content, "缺四空格缩进代码块"

    # max_tokens 截断 → finish_reason=length，内容变短
    status2, _, raw2 = chat(mock_server, {
        "model": "mock-long",
        "max_tokens": 120,
        "messages": [{"role": "user", "content": "截断测试"}],
    })
    assert status2 == 200
    choice2 = json.loads(raw2)["choices"][0]
    assert choice2["finish_reason"] == "length"
    truncated = choice2["message"]["content"]
    assert 0 < len(truncated) <= 120
    assert len(truncated) < len(content)


# ---------------------------------------------------------------------
# 5. mock-tool 两轮工具调用 + 降级 + 流式
# ---------------------------------------------------------------------
TOOLS_WITH_READ = [{
    "type": "function",
    "function": {
        "name": "读文件",
        "description": "读取文件内容",
        "parameters": {"type": "object", "properties": {"路径": {"type": "string"}}},
    },
}]


def test_mock_tool_两轮工具调用(mock_server):
    # 第一轮：无 role=tool → 返回 tool_calls
    status, _, raw = chat(mock_server, {
        "model": "mock-tool",
        "tools": TOOLS_WITH_READ,
        "messages": [{"role": "user", "content": "读一下 README.md"}],
    })
    assert status == 200
    choice = json.loads(raw)["choices"][0]
    assert choice["finish_reason"] == "tool_calls"
    message = choice["message"]
    tool_calls = message.get("tool_calls")
    assert isinstance(tool_calls, list) and len(tool_calls) == 1
    call = tool_calls[0]
    assert call.get("id") == "mock_call_1"
    assert call.get("type") == "function"
    assert call["function"].get("name") == "读文件"
    args = json.loads(call["function"].get("arguments"))
    assert args == {"路径": "README.md"}

    # 第二轮：已有 role=tool 结果 → 最终总结文本，不再带 tool_calls
    status2, _, raw2 = chat(mock_server, {
        "model": "mock-tool",
        "tools": TOOLS_WITH_READ,
        "messages": [
            {"role": "user", "content": "读一下 README.md"},
            {"role": "assistant", "content": None, "tool_calls": tool_calls},
            {"role": "tool", "tool_call_id": "mock_call_1", "content": "# README.md"},
        ],
    })
    assert status2 == 200
    choice2 = json.loads(raw2)["choices"][0]
    assert choice2["finish_reason"] == "stop"
    msg2 = choice2["message"]
    assert isinstance(msg2.get("content"), str) and msg2["content"].strip()
    assert not msg2.get("tool_calls")


def test_mock_tool_缺工具时降级为普通文本(mock_server):
    status, _, raw = chat(mock_server, {
        "model": "mock-tool",
        "tools": [{"type": "function", "function": {"name": "别的工具"}}],
        "messages": [{"role": "user", "content": "读文件"}],
    })
    assert status == 200
    choice = json.loads(raw)["choices"][0]
    assert choice["finish_reason"] == "stop"
    message = choice["message"]
    assert not message.get("tool_calls")
    content = message.get("content")
    assert isinstance(content, str) and "读文件" in content and "降级" in content


def test_mock_tool_流式工具调用帧(mock_server):
    status, headers, raw = chat(mock_server, {
        "model": "mock-tool",
        "stream": True,
        "tools": TOOLS_WITH_READ,
        "messages": [{"role": "user", "content": "读一下 README.md"}],
    })
    assert status == 200
    assert "text/event-stream" in headers.get("Content-Type", "")
    frames = sse_frames(raw)
    assert frames[-1] == "[DONE]"
    json_frames = [json.loads(frame) for frame in frames[:-1]]
    assert json_frames[-1]["choices"][0].get("finish_reason") == "tool_calls"
    call_id = ""
    name = ""
    arguments = ""
    for frame in json_frames:
        delta = frame["choices"][0].get("delta") or {}
        for tc in delta.get("tool_calls", []) or []:
            if tc.get("id"):
                call_id = tc["id"]
            fn = tc.get("function") or {}
            if fn.get("name"):
                name = fn["name"]
            if fn.get("arguments"):
                arguments += fn["arguments"]
    assert call_id == "mock_call_1"
    assert name == "读文件"
    assert json.loads(arguments) == {"路径": "README.md"}


def test_mock_slow_流式可用(mock_server):
    status, headers, raw = chat(mock_server, {
        "model": "mock-slow",
        "stream": True,
        "messages": [{"role": "user", "content": "慢速流式"}],
    })
    assert status == 200
    assert "text/event-stream" in headers.get("Content-Type", "")
    assert raw.rstrip().endswith("data: [DONE]")


# ---------------------------------------------------------------------
# 6. mock-error
# ---------------------------------------------------------------------
def test_mock_error_默认429带RetryAfter(mock_server):
    status, headers, raw = chat(mock_server, {
        "model": "mock-error",
        "stream": True,
        "messages": [{"role": "user", "content": "触发 429"}],
    })
    assert status == 429
    assert "application/json" in headers.get("Content-Type", "")
    assert "text/event-stream" not in headers.get("Content-Type", "")
    assert headers.get("Retry-After"), "429 缺 Retry-After"
    parse_error(raw)


def test_mock_error_500与401(mock_error_500, mock_error_401):
    for svc, expected in ((mock_error_500, 500), (mock_error_401, 401)):
        status, headers, raw = chat(svc, {
            "model": "mock-error",
            "messages": [{"role": "user", "content": "错误场景"}],
        })
        assert status == expected
        assert "application/json" in headers.get("Content-Type", "")
        parse_error(raw)


# ---------------------------------------------------------------------
# 7. 非回环 host 拒绝
# ---------------------------------------------------------------------
@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10"])
def test_非回环host被拒绝(host):
    proc = subprocess.run(
        [sys.executable, SCRIPT, "--host", host, "--port", "0"],
        cwd=ROOT, capture_output=True, text=True, timeout=20,
    )
    assert proc.returncode != 0, "非回环 host 应被拒绝，实际退出码 0"
    assert "本机" in proc.stderr or "回环" in proc.stderr, proc.stderr[-500:]
    assert "MOCK_LLM_LISTENING" not in proc.stdout


# ---------------------------------------------------------------------
# 8. 静态检查与日志脱敏
# ---------------------------------------------------------------------
def test_静态_仅标准库无外网地址不读环境变量():
    src = _read(SCRIPT)
    tree = ast.parse(src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imported.add(node.module.split(".")[0])
    non_std = sorted(name for name in imported if name not in sys.stdlib_module_names)
    assert not non_std, "脚本引入了非标准库模块：" + ", ".join(non_std)
    # 不引入任何外网 HTTP 客户端
    for forbidden in ("requests", "httpx", "aiohttp", "urllib3"):
        assert forbidden not in imported, "脚本引入了外网客户端库：" + forbidden
    assert "urllib.request" not in src and "http.client" not in src

    # 无外网 URL（字面量里只允许本机回环；带 %s 的格式模板在运行时只填回环 host）
    urls = re.findall(r"https?://[^\s\"'<>）)]+", src)
    for url in urls:
        if "%s" in url:
            continue
        assert ("127.0.0.1" in url or "localhost" in url or "[::1]" in url), "出现非本机 URL：" + url

    # 不读取环境变量（因此不可能读到真实 API key）
    assert "os.environ" not in src
    assert "getenv" not in src
    # 不读取/输出请求头里的鉴权字段
    assert "Authorization" not in src
    assert "Bearer " not in src


def test_日志只含请求行模型状态且不泄露鉴权原值(mock_server):
    secret = "sk-t1162-should-never-appear-in-logs"
    before = len(mock_server.lines)
    status, _, _ = chat(mock_server, {
        "model": "mock-chat",
        "messages": [{"role": "user", "content": "日志脱敏检查"}],
    }, headers={"Authorization": "Bearer " + secret})
    assert status == 200

    deadline = time.time() + 5
    new_lines = []
    while time.time() < deadline:
        new_lines = mock_server.lines[before:]
        if any("model=mock-chat" in line and "200" in line for line in new_lines):
            break
        time.sleep(0.05)
    joined_all = "".join(mock_server.lines)
    assert secret not in joined_all, "日志泄露了请求头里的鉴权原值"
    assert "Bearer" not in joined_all
    new_joined = "".join(new_lines)
    assert "POST /chat/completions" in new_joined
    assert "200" in new_joined
    assert "model=mock-chat" in new_joined


# ---------------------------------------------------------------------
# 9. /models（OpenAI 兼容模型发现）与灯台网关兜底 preflight 探针
# ---------------------------------------------------------------------
def test_models_200且五个模型与healthz一致(mock_server):
    status_h, _, raw_h = http_call(mock_server.url + "/healthz", method="GET")
    assert status_h == 200
    healthz_models = json.loads(raw_h).get("models")
    assert healthz_models == MODELS

    for path in ("/models", "/v1/models"):
        status, headers, raw = http_call(mock_server.url + path, method="GET")
        assert status == 200, path
        assert "application/json" in headers.get("Content-Type", "")
        data = json.loads(raw)
        assert data.get("object") == "list", path
        items = data.get("data")
        assert isinstance(items, list), path
        ids = [item.get("id") for item in items]
        assert ids == MODELS == healthz_models, path
        for item in items:
            assert item.get("object") == "model"
            assert item.get("created") == 0
            assert item.get("owned_by") == "lightharness-mock"

    deadline = time.time() + 5
    while time.time() < deadline:
        if any("GET /models -> 200" in line for line in mock_server.lines):
            break
        time.sleep(0.05)
    assert any("GET /models -> 200" in line for line in mock_server.lines)


def _find_beacon_root():
    """定位灯台（beacon）仓根：环境变量 > 本机常见路径 > 逐级上级兄弟目录 > hive 绑定。"""
    candidates = []
    for key in ("BEACON_ROOT", "BEACON_REPO", "BEACON_PATH"):
        value = os.environ.get(key)
        if value:
            candidates.append(value)
    home = os.path.expanduser("~")
    candidates.extend([
        os.path.join(home, "dswork", "beacon"),
        "G:/dswork/beacon",
        "G:/dswork/duan-light-merge/beacon",
        "D:/dswork/beacon",
    ])
    parent = ROOT
    for _ in range(5):
        parent = os.path.dirname(parent)
        if not parent or parent == os.path.dirname(parent):
            break
        candidates.append(os.path.join(parent, "beacon"))
    bindings = os.path.join(home, ".hive", "repo-bindings.json")
    try:
        with open(bindings, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        for host_info in (data.get("hosts") or {}).values():
            entry = (host_info or {}).get("beacon")
            if isinstance(entry, dict) and entry.get("path"):
                candidates.append(str(entry["path"]))
    except (OSError, ValueError):
        pass
    for candidate in candidates:
        root = os.path.abspath(os.path.expanduser(str(candidate)))
        if os.path.isfile(os.path.join(root, "beacon", "preflight.py")):
            return root
    return None


def _load_beacon_probe():
    root = _find_beacon_root()
    if not root:
        pytest.skip("本机未找到灯台（beacon）仓，跳过 probe_llm_gateway 真调用用例")
    if root not in sys.path:
        sys.path.insert(0, root)
    from beacon import preflight  # type: ignore
    return preflight


def _gateway_env(url):
    return {
        "BEACON_LLM_URL": url,
        "BEACON_LLM_MODEL": "mock-chat",
        "BEACON_LLM_KEY": "mock-key",
    }


def test_beacon探针_直连模拟服务_ok且model_found(mock_server):
    preflight = _load_beacon_probe()
    env = _gateway_env(mock_server.url + "/v1")
    probe = preflight.probe_llm_gateway({}, env=env)
    assert probe["name"] == "llm_gateway"
    assert probe["ok"] is True, probe
    assert probe["reachable"] is True
    assert probe["status"] == 200
    assert probe["model"] == "mock-chat"
    assert probe["model_found"] is True
    assert probe["models_count"] == len(MODELS)
    assert "mock-key" not in json.dumps(probe, ensure_ascii=False)


class _NoModelsHandler(BaseHTTPRequestHandler):
    """模拟「删掉 /models 之后」的服务：任意 GET 都返回 404。"""

    def log_message(self, fmt, *args):  # noqa: A003
        return

    def do_GET(self):  # noqa: N802
        body = b'{"error":{"message":"not found","type":"invalid_request_error","code":"not_found"}}'
        self.send_response(404)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_beacon探针_缺失models端点判红():
    preflight = _load_beacon_probe()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _NoModelsHandler)
    thread = threading.Thread(target=server.serve_forever,
                              kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        url = "http://127.0.0.1:%d/v1" % server.server_address[1]
        probe = preflight.probe_llm_gateway({}, env=_gateway_env(url))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert probe["ok"] is False
    assert probe["reachable"] is False
    assert probe["model_found"] is None
    assert "http_404" in probe["error"]