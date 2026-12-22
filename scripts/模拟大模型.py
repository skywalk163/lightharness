#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lightharness 本地模拟大模型（不消耗真实 token 的 UI / 任务交互测试）。

启动：
    python scripts/模拟大模型.py [--host 127.0.0.1] [--port 18099]
                                 [--delay-ms 80] [--error-status 429]

设计约束：
  * 仅使用 Python 标准库、单文件、可直接运行，零第三方依赖；
  * 仅允许绑定本机回环地址（127.0.0.1 / localhost / ::1），拒绝非回环 host；
  * 不发起任何外网请求，不读取、不打印、不落盘任何真实 API 密钥；
  * 请求头里的鉴权信息一律忽略，不记录、不回显；
  * 日志只写请求行 / 模型名 / 状态码。

端点（OpenAI Chat Completions 兼容）：
  * GET  /healthz
  * GET  /models, /v1/models     模型发现列表（供灯台网关兜底 preflight 使用）
  * POST /chat/completions
  * POST /v1/chat/completions

模型 id 决定场景：
  mock-chat   确定性中文短回复，引用用户最后一条消息开头几个字
  mock-long   确定性长回复（标题 / 列表 / 表格 / 缩进代码块 / 长段落）
  mock-tool   两轮工具调用（首轮读文件，第二轮给最终总结）
  mock-slow   同 mock-chat，但流式分块之间按 --delay-ms 休眠
  mock-error  按 --error-status 返回错误 JSON（默认 429，带 Retry-After）
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

SERVICE_NAME = "lightharness-mock-llm"
DEFAULT_MODEL = "mock-chat"
MODELS = ["mock-chat", "mock-long", "mock-tool", "mock-slow", "mock-error"]
ALLOWED_ERROR_STATUS = (401, 429, 500)
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
CHUNK_CHARS = 12
CREATED = 1700000000
TOOL_NAME = "读文件"
TOOL_CALL_ID = "mock_call_1"
TOOL_ARGUMENTS = json.dumps({"路径": "README.md"}, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------------
# 文本构造（全部确定性，不依赖随机数或当前时间）
# ---------------------------------------------------------------------
def message_text(msg):
    """取一条消息的纯文本内容（兼容 content 为字符串或分段列表）。"""
    if not isinstance(msg, dict):
        return ""
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return ""


def last_user_snippet(messages, limit=12):
    """用户最后一条消息的开头几个字，用于确认请求文本确实透传到了模型。"""
    if isinstance(messages, list):
        for msg in reversed(messages):
            if isinstance(msg, dict) and msg.get("role") == "user":
                text = message_text(msg).strip()
                if text:
                    return text[:limit]
    return "（无用户消息）"


def build_chat_reply(messages):
    snippet = last_user_snippet(messages)
    return (
        "你好，我是本地模拟模型（mock-chat）。\n\n"
        "已收到你的消息：「" + snippet + "」\n\n"
        "- 本次回复完全在本机生成，不访问真实模型，也不消耗真实 token。\n"
        "- 可继续验证 **Markdown**、`行内代码` 与代码块渲染。\n\n"
        "```text\n"
        "mock-chat ok\n"
        "```"
    )


def build_long_reply():
    """长回复：约 1800–2300 字，含标题 / 列表 / 表格 / 缩进代码块 / 长段落。"""
    lines = [
        "# 本地模拟长回复（mock-long）",
        "",
        "## 一、概述",
        "",
        "这是用于测试滚动、自动换行、表格与代码块渲染的确定性长回复。"
        "整段内容全部在本机生成，不访问任何外部服务，也不会消耗真实模型的 token；"
        "每次请求返回的内容完全一致，便于对比前后两次的界面布局。",
        "",
        "## 二、要点清单",
        "",
        "- 第一条：中文段落要能自然换行，不出现横向滚动条。",
        "- 第二条：**加粗**、`行内代码` 与普通文本混排时基线对齐。",
        "- 第三条：列表缩进层次清晰，换行后仍保持项目符号对齐。",
        "- 第四条：表格单元格内的长文本按列宽折行，表头不抖动。",
        "- 第五条：代码块保持等宽字体，缩进与空行不被吞掉。",
        "",
        "## 三、渲染对照表",
        "",
        "| 项目 | 说明 | 状态 |",
        "| --- | --- | --- |",
        "| 标题 | 一级到三级标题层级清晰 | 通过 |",
        "| 列表 | 无序列表连续多行不丢项 | 通过 |",
        "| 表格 | 三列表格边框与对齐稳定 | 通过 |",
        "| 代码块 | 四空格缩进代码块保留缩进 | 通过 |",
        "| 长文本 | 段落超过多屏时可平滑滚动 | 通过 |",
        "",
        "## 四、缩进代码块",
        "",
        "    def 模拟处理器(请求):",
        '        模型 = 请求.get("model", "mock-chat")',
        '        return {"ok": True, "model": 模型}',
        "",
        "## 五、长段落",
        "",
    ]
    sentences = [
        "本地模拟模型只负责把预先写好的内容按协议送回界面，便于检查排版、滚动与交互细节。",
        "由于没有真实网络往返，测试时不需要等待远端推理，也不会因为额度或限流中断验证流程。",
        "如果界面在渲染长表格或代码块时出现抖动，可以反复发送本模型并对比前后两次的布局结果。",
        "段落中故意混入标点、英文单词 mock-long 与数字 1234567890，用来观察中英文混排的换行效果。",
        "为了覆盖多屏滚动场景，下面的内容会按固定顺序重复若干遍，但每次请求得到的结果完全相同。",
        "若需要截断测试，可以在请求里传入较小的 max_tokens，此时结束原因会变成 length。",
    ]
    index = 0
    while len("\n".join(lines)) < 1900:
        first = sentences[index % len(sentences)]
        second = sentences[(index + 1) % len(sentences)]
        lines.append("第 %d 段：%s%s" % (index + 1, first, second))
        lines.append("")
        index += 1
    return "\n".join(lines).rstrip() + "\n"


def tool_names_of(body):
    """从 OpenAI tools 列表里取 function.name（兼容直接写 name 的形状）。"""
    names = []
    tools = body.get("tools")
    if isinstance(tools, list):
        for item in tools:
            if not isinstance(item, dict):
                continue
            fn = item.get("function")
            name = fn.get("name") if isinstance(fn, dict) else item.get("name")
            if isinstance(name, str) and name:
                names.append(name)
    return names


def build_tool_reply(body):
    """mock-tool 两轮工具调用；返回 {content, finish_reason, tool_calls}。"""
    messages = body.get("messages")
    messages = messages if isinstance(messages, list) else []
    has_tool_result = any(
        isinstance(msg, dict) and msg.get("role") == "tool" for msg in messages
    )
    if has_tool_result:
        return {
            "content": "已收到「读文件」的模拟结果，这是 mock-tool 的最终总结："
                       "两轮工具调用链路已验证完成，未访问真实模型。",
            "finish_reason": "stop",
            "tool_calls": None,
        }
    tools_present = "tools" in body and body.get("tools") is not None
    if tools_present and TOOL_NAME not in tool_names_of(body):
        return {
            "content": "当前请求的 tools 列表里没有提供「读文件」工具，mock-tool 已降级为普通文本回复，"
                       "避免界面一直停在工具调用轮。",
            "finish_reason": "stop",
            "tool_calls": None,
        }
    return {
        "content": None,
        "finish_reason": "tool_calls",
        "tool_calls": [{
            "id": TOOL_CALL_ID,
            "type": "function",
            "function": {"name": TOOL_NAME, "arguments": TOOL_ARGUMENTS},
        }],
    }


def apply_max_tokens(content, max_tokens):
    """按 max_tokens 近似截断（中文场景 1 字 ≈ 1 token）；返回 (文本, 是否截断)。"""
    if content is None:
        return None, False
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, (int, float)):
        return content, False
    limit = int(max_tokens)
    if limit < 0:
        return content, False
    if len(content) > limit:
        return content[:limit], True
    return content, False


def token_usage(messages, content, tool_calls):
    prompt_chars = 0
    if isinstance(messages, list):
        for msg in messages:
            prompt_chars += len(message_text(msg))
    prompt_tokens = max(1, prompt_chars)
    if tool_calls:
        completion_chars = sum(
            len(json.dumps(call, ensure_ascii=False)) for call in tool_calls
        )
    else:
        completion_chars = len(content or "")
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_chars,
        "total_tokens": prompt_tokens + completion_chars,
    }


def build_scenario(model, body):
    """按模型 id 生成标准化的回复：{content, finish_reason, tool_calls, usage}。"""
    messages = body.get("messages")
    messages = messages if isinstance(messages, list) else []
    tool_calls = None
    if model == "mock-long":
        content = build_long_reply()
        finish_reason = "stop"
    elif model == "mock-tool":
        result = build_tool_reply(body)
        content = result["content"]
        finish_reason = result["finish_reason"]
        tool_calls = result["tool_calls"]
    elif model in ("mock-chat", "mock-slow"):
        content = build_chat_reply(messages)
        finish_reason = "stop"
    else:  # 未知模型按 mock-chat 处理，保证界面可用
        content = build_chat_reply(messages)
        finish_reason = "stop"
    content, truncated = apply_max_tokens(content, body.get("max_tokens"))
    if truncated and finish_reason == "stop":
        finish_reason = "length"
    usage = token_usage(messages, content, tool_calls)
    return {
        "content": content,
        "finish_reason": finish_reason,
        "tool_calls": tool_calls,
        "usage": usage,
    }


# ---------------------------------------------------------------------
# 响应体构造
# ---------------------------------------------------------------------
def error_body(status):
    table = {
        401: ("认证失败（模拟 401）：请检查 API 密钥是否为 mock-key。", "authentication_error", "mock_invalid_api_key"),
        429: ("请求过多（模拟 429）：请稍后重试。", "rate_limit_error", "mock_rate_limit"),
        500: ("服务内部错误（模拟 500）：请稍后重试。", "server_error", "mock_internal_error"),
    }
    message, kind, code = table.get(
        status, ("模拟错误（HTTP %d）。" % status, "api_error", "mock_error")
    )
    return {"error": {"message": message, "type": kind, "code": code}}


def models_payload():
    """OpenAI 兼容的模型发现列表；与 /healthz 的 models 字段同源。"""
    return {
        "object": "list",
        "data": [
            {
                "id": model,
                "object": "model",
                "created": 0,
                "owned_by": "lightharness-mock",
            }
            for model in MODELS
        ],
    }


def completion_payload(model, scenario):
    message = {"role": "assistant", "content": scenario["content"]}
    if scenario["tool_calls"]:
        message["tool_calls"] = scenario["tool_calls"]
    return {
        "id": "chatcmpl-mock-0001",
        "object": "chat.completion",
        "created": CREATED,
        "model": model,
        "choices": [{
            "index": 0,
            "message": message,
            "finish_reason": scenario["finish_reason"],
        }],
        "usage": scenario["usage"],
    }


def chunk_payload(model, delta, finish_reason=None):
    payload = {
        "id": "chatcmpl-mock-0001",
        "object": "chat.completion.chunk",
        "created": CREATED,
        "model": model,
        "choices": [{
            "index": 0,
            "delta": delta,
            "finish_reason": finish_reason,
        }],
    }
    return payload


def sse_frames(model, scenario):
    """生成 SSE JSON 帧文本列表（不含末尾 [DONE]）。"""
    frames = []
    frames.append(chunk_payload(model, {"role": "assistant"}))
    content = scenario["content"]
    if content:
        for start in range(0, len(content), CHUNK_CHARS):
            piece = content[start:start + CHUNK_CHARS]
            frames.append(chunk_payload(model, {"content": piece}))
    tool_calls = scenario["tool_calls"]
    if tool_calls:
        for call in tool_calls:
            fn = call.get("function") or {}
            frames.append(chunk_payload(model, {"tool_calls": [{
                "index": 0,
                "id": call.get("id", TOOL_CALL_ID),
                "type": call.get("type", "function"),
                "function": {"name": fn.get("name", ""), "arguments": ""},
            }]}))
            frames.append(chunk_payload(model, {"tool_calls": [{
                "index": 0,
                "function": {"arguments": fn.get("arguments", "")},
            }]}))
    final = chunk_payload(model, {}, scenario["finish_reason"])
    final["usage"] = scenario["usage"]
    frames.append(final)
    return [json.dumps(frame, ensure_ascii=False) for frame in frames]


# ---------------------------------------------------------------------
# HTTP 服务
# ---------------------------------------------------------------------
class MockConfig:
    delay_ms = 80
    error_status = 429


class MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "lightharness-mock-llm/1.0"

    # 屏蔽默认 access log（含地址等），统一走 _log（只写请求行 / 模型 / 状态）
    def log_message(self, fmt, *args):  # noqa: A003
        return

    @property
    def config(self):
        return getattr(self.server, "mock_config", MockConfig)

    def _log(self, status, model=""):
        line = "[mock-llm] %s %s -> %s" % (self.command, self.path, status)
        if model:
            line += " model=%s" % model
        sys.stderr.write(line + "\n")
        sys.stderr.flush()

    def _send_json(self, status, payload, extra_headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _send_sse(self, frames, delay_ms):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            for index, frame in enumerate(frames):
                if index > 0 and delay_ms > 0:
                    time.sleep(delay_ms / 1000.0)
                self.wfile.write(("data: " + frame + "\n\n").encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return None
        raw = self.rfile.read(length)
        if not raw:
            return None
        return json.loads(raw.decode("utf-8"))

    def _path(self):
        return urlsplit(self.path).path.rstrip("/") or "/"

    def do_GET(self):  # noqa: N802
        path = self._path()
        if path == "/healthz":
            self._send_json(200, {
                "ok": True,
                "service": SERVICE_NAME,
                "models": list(MODELS),
            })
            self._log(200)
            return
        if path in ("/models", "/v1/models"):
            self._send_json(200, models_payload())
            self._log(200)
            return
        self._send_json(404, {"error": {"message": "未知路径：%s" % path,
                                        "type": "invalid_request_error",
                                        "code": "not_found"}})
        self._log(404)

    def do_POST(self):  # noqa: N802
        path = self._path()
        if path not in ("/chat/completions", "/v1/chat/completions"):
            self._send_json(404, {"error": {"message": "未知路径：%s" % path,
                                            "type": "invalid_request_error",
                                            "code": "not_found"}})
            self._log(404)
            return
        try:
            body = self._read_body()
        except (ValueError, UnicodeDecodeError):
            self._send_json(400, {"error": {"message": "请求体不是合法 JSON。",
                                            "type": "invalid_request_error",
                                            "code": "invalid_json"}})
            self._log(400)
            return
        if not isinstance(body, dict):
            self._send_json(400, {"error": {"message": "请求体必须是 JSON 对象。",
                                            "type": "invalid_request_error",
                                            "code": "invalid_request"}})
            self._log(400)
            return

        raw_model = body.get("model")
        model = str(raw_model).strip() if isinstance(raw_model, str) else ""
        if not model:
            model = DEFAULT_MODEL
        scenario_model = model if model in MODELS else model.rsplit("/", 1)[-1]
        if scenario_model not in MODELS:
            scenario_model = DEFAULT_MODEL

        if scenario_model == "mock-error":
            status = int(self.config.error_status)
            headers = {"Retry-After": "1"} if status == 429 else {}
            self._send_json(status, error_body(status), headers)
            self._log(status, model)
            return

        scenario = build_scenario(scenario_model, body)
        if body.get("stream") is True or str(body.get("stream")).lower() == "true":
            delay = int(self.config.delay_ms) if scenario_model == "mock-slow" else 0
            self._send_sse(sse_frames(model, scenario), delay)
        else:
            self._send_json(200, completion_payload(model, scenario))
        self._log(200, model)


def normalize_host(host):
    """只允许本机回环地址；返回可绑定 host 或 None（非回环）。"""
    text = str(host or "").strip().lower()
    if text == "localhost":
        return "127.0.0.1"
    if text in LOOPBACK_HOSTS:
        return text
    return None


class MockServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, handler, config):
        import socket
        if ":" in addr[0]:
            self.address_family = socket.AF_INET6
        self.mock_config = config
        super().__init__(addr, handler)


def make_server(host, port, config):
    bound_host = normalize_host(host)
    if bound_host is None:
        raise ValueError(
            "模拟大模型仅限本机使用，只允许监听回环地址（127.0.0.1 / localhost / ::1），"
            "拒绝非回环 host：%s" % host
        )
    return MockServer((bound_host, int(port)), MockHandler, config)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="lightharness 本地模拟大模型（仅本机回环，不消耗真实 token）"
    )
    parser.add_argument("--host", default="127.0.0.1",
                        help="监听地址，仅允许 127.0.0.1 / localhost / ::1（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=18099,
                        help="监听端口；0 表示由内核分配（默认 18099）")
    parser.add_argument("--delay-ms", type=int, default=80,
                        help="mock-slow 流式分块之间的休眠毫秒数（默认 80）")
    parser.add_argument("--error-status", type=int, default=429,
                        choices=list(ALLOWED_ERROR_STATUS),
                        help="mock-error 返回的 HTTP 状态码：401 / 429 / 500（默认 429）")
    args = parser.parse_args(argv)
    if args.delay_ms < 0:
        parser.error("--delay-ms 不能为负数")
    if args.port < 0 or args.port > 65535:
        parser.error("--port 必须在 0..65535 之间")
    return args


def main(argv=None):
    args = parse_args(argv)
    if normalize_host(args.host) is None:
        sys.stderr.write(
            "错误：模拟大模型仅限本机使用，只允许监听回环地址"
            "（127.0.0.1 / localhost / ::1），拒绝非回环 host：%s\n" % args.host
        )
        return 2
    config = MockConfig()
    config.delay_ms = args.delay_ms
    config.error_status = args.error_status
    try:
        server = make_server(args.host, args.port, config)
    except OSError as exc:
        sys.stderr.write("错误：无法监听 %s:%s：%s\n" % (args.host, args.port, exc))
        return 1
    host, port = server.server_address[0], server.server_address[1]
    shown_host = "[%s]" % host if ":" in host else host
    sys.stdout.write("MOCK_LLM_LISTENING http://%s:%d\n" % (shown_host, port))
    sys.stdout.flush()
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())