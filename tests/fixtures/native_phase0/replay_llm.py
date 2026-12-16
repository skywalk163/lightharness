# -*- coding: utf-8 -*-
"""Phase 0c：录制-回放 LLM mock（OpenAI 兼容本地入口）。

用途：
  * 测试侧：`ReplayLLM().replay(body)` 直接按请求匹配回放固定响应（含工具调用）；
  * 原生产物侧：`ReplayServer(...).start()` 或命令行 `python replay_llm.py` 起一个
    仅绑定 127.0.0.1 的本地 OpenAI 兼容 `/v1/chat/completions` 端点，把
    `HARNESS_ENDPOINT` 指过来即可离线回放，不访问外网、不消耗真实 token。

数据脱敏：`mock_llm_recordings.json` 只含模型响应与请求匹配规则；不含 API key、
Authorization 头、Bearer 令牌或真实账号信息。本模块也绝不打印请求头明文。
"""

from __future__ import annotations

import argparse
import io
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FIX_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RECORDINGS = os.path.join(FIX_DIR, "mock_llm_recordings.json")


class ReplayLLM:
    def __init__(self, recordings_path=None):
        self.recordings_path = recordings_path or DEFAULT_RECORDINGS
        with io.open(self.recordings_path, encoding="utf-8") as fh:
            self.data = json.load(fh)
        self.recordings = self.data.get("recordings") or []
        self.calls = []

    @staticmethod
    def has_tool_role(body):
        msgs = body.get("messages") if isinstance(body, dict) else None
        if not isinstance(msgs, list):
            return False
        return any(isinstance(m, dict) and m.get("role") == "tool" for m in msgs)

    def match(self, body):
        for rec in self.recordings:
            rule = rec.get("match") or {}
            ok = True
            if "has_tool_role" in rule:
                if self.has_tool_role(body) != bool(rule["has_tool_role"]):
                    ok = False
            if ok:
                return rec
        raise LookupError("没有匹配的录制响应（request has_tool_role=%s）" % self.has_tool_role(body))

    def replay(self, body):
        rec = self.match(body)
        self.calls.append(rec.get("id"))
        return rec

    def events(self, body):
        rec = self.replay(body)
        return list(rec["response"].get("chunks") or []), rec["response"]

    @staticmethod
    def sse_bytes(events):
        buf = bytearray()
        for ev in events:
            buf.extend(("data: " + json.dumps(ev, ensure_ascii=False) + "\n\n").encode("utf-8"))
        buf.extend(b"data: [DONE]\n\n")
        return bytes(buf)

    @staticmethod
    def nonstream_object(events, resp):
        """把流式 chunks 合并为 OpenAI 非流式响应。"""
        content = []
        tool_calls = []
        finish = None
        for ev in events:
            for ch in ev.get("choices") or []:
                delta = ch.get("delta") or {}
                if delta.get("content"):
                    content.append(delta["content"])
                for tc in delta.get("tool_calls") or []:
                    tool_calls.append(tc)
                if ch.get("finish_reason"):
                    finish = ch["finish_reason"]
        msg = {"role": "assistant", "content": "".join(content) or None}
        if tool_calls:
            msg["tool_calls"] = tool_calls
        return {
            "id": events[0].get("id") if events else "chatcmpl-replay",
            "object": "chat.completion",
            "created": events[0].get("created", 0) if events else 0,
            "model": resp.get("model", "fixture-model"),
            "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
        }


def make_handler(llm):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            # 静默；不打印请求头/密钥
            return

        def _write(self, status, body, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if not self.path.rstrip("/").endswith("/chat/completions"):
                self._write(404, b'{"error":"not found"}', "application/json; charset=utf-8")
                return
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except Exception:
                self._write(400, b'{"error":"bad json"}', "application/json; charset=utf-8")
                return
            try:
                events, resp = llm.events(body)
            except LookupError as exc:
                self._write(404, json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8"),
                            "application/json; charset=utf-8")
                return
            if body.get("stream", True):
                self._write(200, llm.sse_bytes(events), resp.get("content_type", "text/event-stream; charset=utf-8"))
            else:
                obj = llm.nonstream_object(events, resp)
                self._write(200, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                            "application/json; charset=utf-8")

    return Handler


class ReplayServer:
    """仅绑定 127.0.0.1 的本地回放服务器。"""

    def __init__(self, llm=None, host="127.0.0.1", port=0):
        self.llm = llm or ReplayLLM()
        self.host = host
        self.port = port
        self.httpd = None
        self.thread = None

    def start(self):
        self.httpd = ThreadingHTTPServer((self.host, self.port), make_handler(self.llm))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    @property
    def endpoint(self):
        return "http://127.0.0.1:%d/v1/chat/completions" % self.port

    def stop(self):
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Phase 0c 录制-回放 LLM mock 本地服务器（OpenAI 兼容）")
    ap.add_argument("--recordings", default=DEFAULT_RECORDINGS)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--port-file", default="")
    args = ap.parse_args(argv)
    srv = ReplayServer(ReplayLLM(args.recordings), port=args.port).start()
    if args.port_file:
        with io.open(args.port_file, "w", encoding="utf-8") as fh:
            fh.write(str(srv.port))
    print("REPLAY_LLM_READY %s" % srv.endpoint, flush=True)
    try:
        while True:
            threading.Event().wait(3600)
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())