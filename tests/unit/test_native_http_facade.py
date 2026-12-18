# -*- coding: utf-8 -*-
"""T-1070 门禁：stdlib/HTTP.light 纯光明实现（原生 TCP HTTP/1.1 客户端门面）。

校验：
  1. 非 decl 0 空壳：15 个导出全部有真实段落、保持 LF 行尾；
  2. 纯函数接口（HTTP解析URL / HTTP编码URL / HTTP解码URL / HTTP构建查询参数 /
     HTTP拼接URL / HTTP检查状态码）原生编译后与 `stdlib/HTTP.py` 源码腿逐行对拍；
  3. 网络链路：进程内 `http.server` + `threading` 起本地服务，原生编译的探针
     真跑 GET/POST/JSON 回环/chunked/PUT/DELETE/下载/SSE 流式/404；
  4. 边界：`https://` 明确拒绝（不得伪装成功）、连接拒绝报错（不得永久挂起）。
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
HTTP_LIGHT = os.path.join(ROOT, "stdlib", "HTTP.light")
HTTP_PY = os.path.join(ROOT, "stdlib", "HTTP.py")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402

EXPORTS = (
    "HTTP获取", "HTTP获取JSON", "HTTP发送", "HTTP发送JSON", "HTTPPost", "HTTPPost流式",
    "HTTPPut", "HTTPDelete", "HTTP下载文件", "HTTP检查状态码", "HTTP构建查询参数",
    "HTTP拼接URL", "HTTP解析URL", "HTTP编码URL", "HTTP解码URL",
)

PLACEHOLDER = "HOSTPORT"


def _read_light():
    with open(HTTP_LIGHT, encoding="utf-8") as f:
        return f.read()


def _paragraph_names(text):
    return re.findall(r"(?m)^\s*段落\s+([^\s(:]+)", text)


def _export_names(text):
    names = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("导出 "):
            names.extend(tok for tok in s[len("导出 "):].replace("。", " ").split())
    return names


def _load_python_leg():
    spec = importlib.util.spec_from_file_location("HTTP_源码腿", HTTP_PY)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _native_paths():
    if not dt.light_merge_stdlib() or not dt.light_merge_root():
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    return dt.native_leg_paths(include_gate0=False) + [os.path.join(ROOT, "src"), os.path.join(ROOT, "stdlib")]


def _compile_and_run(tmp_path, name, probe_src, timeout=60):
    paths = _native_paths()
    src_path = tmp_path / (name + ".light")
    out_path = tmp_path / (name + ".exe")
    src_path.write_text(probe_src, encoding="utf-8", newline="\n")
    produced = dt.compile_native_light(
        str(src_path), str(out_path), search_paths=paths, optimize_level=0,
    )
    assert produced and os.path.isfile(produced)
    p = dt.run_native(produced, timeout=timeout)
    assert p.returncode == 0, p.stdout + p.stderr
    return [line for line in p.stdout.splitlines()]


def test_http_light_is_real_implementation_not_decl_shell():
    text = _read_light()
    names = _paragraph_names(text)
    exports = _export_names(text)
    assert len(exports) == 15, f"导出面应保持 15 项，实际 {len(exports)}: {exports}"
    for name in EXPORTS:
        assert name in exports, f"不得静默删除导出：{name}"
        assert name in names, f"导出缺少纯光明实现（疑似 decl 0 空壳）：{name}"
    assert len(names) >= 40, f"HTTP.light 段落数过少（疑似空壳）：{len(names)}"
    assert "\r\n" not in text, "HTTP.light 必须保持 LF 行尾"
    # 内部段落统一“内部”前缀，避免与调用方模块级变量撞名
    internal = [n for n in names if n.startswith("内部")]
    assert len(internal) >= 20, f"内部段落过少：{len(internal)}"


def test_pure_helpers_match_python_leg(tmp_path):
    py = _load_python_leg()
    url = "http://127.0.0.1:18080/a/b;v=1?x=1&y=2#frag"
    keys = ("协议", "域名", "路径", "参数", "查询", "片段")
    cases = [
        (
            '列表到字符串([转字符串(HTTP解析URL("' + url + '")["协议"]), '
            '转字符串(HTTP解析URL("' + url + '")["域名"]), '
            '转字符串(HTTP解析URL("' + url + '")["路径"]), '
            '转字符串(HTTP解析URL("' + url + '")["参数"]), '
            '转字符串(HTTP解析URL("' + url + '")["查询"]), '
            '转字符串(HTTP解析URL("' + url + '")["片段"])], "|")',
            "|".join(py.HTTP解析URL(url)[k] for k in keys),
        ),
        (
            '列表到字符串([转字符串(HTTP解析URL("http://h")["域名"]), '
            '转字符串(HTTP解析URL("http://h")["路径"])], "|")',
            "|".join([py.HTTP解析URL("http://h")["域名"], py.HTTP解析URL("http://h")["路径"]]),
        ),
        ('HTTP编码URL("a b/中~")', py.HTTP编码URL("a b/中~")),
        ('HTTP解码URL("a%20b/%E4%B8%AD~")', py.HTTP解码URL("a%20b/%E4%B8%AD~")),
        (
            'HTTP构建查询参数(["a": "1 2", "b": "中"])',
            py.HTTP构建查询参数({"a": "1 2", "b": "中"}),
        ),
        (
            'HTTP拼接URL("http://h/a/b", "c") + "|" + HTTP拼接URL("http://h/a/b", "/c")',
            py.HTTP拼接URL("http://h/a/b", "c") + "|" + py.HTTP拼接URL("http://h/a/b", "/c"),
        ),
        (
            'HTTP检查状态码(200) + "|" + HTTP检查状态码(404) + "|" + HTTP检查状态码(418)',
            py.HTTP检查状态码(200) + "|" + py.HTTP检查状态码(404) + "|" + py.HTTP检查状态码(418),
        ),
    ]
    probe = (
        "从 HTTP 导入 HTTP解析URL, HTTP编码URL, HTTP解码URL, HTTP构建查询参数, HTTP拼接URL, HTTP检查状态码\n"
        "从 字符串处理 导入 列表到字符串\n"
        "段落 主():\n"
        + "".join(f"  打印({expr})\n" for expr, _ in cases)
        + "  返回 0\n主()\n"
    )
    actual = [line for line in _compile_and_run(tmp_path, "probe_http_pure", probe) if line.strip()]
    expected = [exp for _, exp in cases]
    assert len(actual) == len(expected), (actual, expected)
    for i, (a, e) in enumerate(zip(actual, expected)):
        assert a.strip() == e, f"第 {i + 1} 行两腿不一致：native={a!r} python={e!r}"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # 静音
        pass

    def _send(self, code, body, ctype="text/plain; charset=utf-8", extra=None):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _sse(self):
        data = b"data: one\n\ndata: two\n\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/get":
            return self._send(200, "GET:hello")
        if path == "/chunked":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for piece in ("chunk-中-ok",):
                raw = piece.encode("utf-8")
                self.wfile.write(("%x\r\n" % len(raw)).encode("ascii") + raw + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
            return None
        if path == "/file":
            return self._send(200, "file-content")
        if path == "/auth":
            return self._send(200, (self.headers.get("Authorization") or "MISSING"))
        if path == "/404":
            return self._send(404, "未找到")
        if path == "/slow":
            import time
            time.sleep(3)
            return self._send(200, "slow")
        return self._send(404, "未找到")

    def do_POST(self):
        path = self.path.split("?")[0]
        if path == "/sse":
            return self._sse()
        n = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(n) if n else b""
        if path == "/post":
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                payload = raw.decode("utf-8", "replace")
            return self._send(200, json.dumps({"echo": payload, "方法": "POST"}, ensure_ascii=False),
                              ctype="application/json; charset=utf-8")
        if path == "/auth":
            return self._send(200, (self.headers.get("Authorization") or "MISSING"))
        return self._send(200, "POST:" + raw.decode("utf-8", "replace"))

    def do_PUT(self):
        n = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(n) if n else b""
        return self._send(200, "PUT:" + raw.decode("utf-8", "replace"))

    def do_DELETE(self):
        return self._send(200, "DELETE:ok")


@pytest.fixture()
def http_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_native_network_roundtrip(http_server, tmp_path):
    dl_path = tmp_path / "downloaded.txt"
    # .light 源码字符串把反斜杠当转义（Windows 的 `\t` 会变 TAB），统一用正斜杠嵌入；
    # Windows CRT 与 light 运行时都接受正斜杠路径，HTTP下载文件 原样返回 保存路径。
    dl_str = dl_path.as_posix()
    probe = f'''从 HTTP 导入 HTTP获取, HTTPPost, HTTP发送JSON, HTTPPut, HTTPDelete, HTTP下载文件, HTTPPost流式, HTTP检查状态码

设 收帧表 为 新建列表()

段落 收帧(载荷):
  追加(收帧表, 载荷)
  返回 真

段落 主():
  设 基 为 "http://{PLACEHOLDER}"
  设 r 为 HTTP获取(基 + "/get")
  打印("GET " + 转字符串(r["状态码"]) + "|" + r["响应体"])
  设 j 为 HTTPPost(基 + "/post", ["名字": "中", "值": 7])
  打印("POST " + 转字符串(j["状态码"]) + "|" + j["响应体"])
  设 s 为 HTTP发送JSON(基 + "/post", "POST", ["a": 1])
  打印("JSON " + 转字符串(s["echo"]["a"]))
  设 h 为 HTTP获取(基 + "/auth", 30, ["Authorization": "Bearer tok"])
  打印("HDR " + h["响应体"])
  设 c 为 HTTP获取(基 + "/chunked")
  打印("CHUNK " + 转字符串(c["状态码"]) + "|" + c["响应体"])
  设 n 为 HTTP获取(基 + "/404")
  打印("404 " + 转字符串(n["状态码"]) + "|" + 转字符串(HTTP检查状态码(n["状态码"])))
  设 p 为 HTTPPut(基 + "/post", ["v": "put"])
  打印("PUT " + 转字符串(p["状态码"]) + "|" + p["响应体"])
  设 d 为 HTTPDelete(基 + "/del")
  打印("DEL " + 转字符串(d["状态码"]) + "|" + d["响应体"])
  设 下载路径 为 HTTP下载文件(基 + "/file", "{dl_str}")
  打印("DL " + 下载路径)
  设 流 为 HTTPPost流式(基 + "/sse", ["x": 1], 30, 空, 收帧)
  打印("SSE " + 转字符串(流["帧数"]) + "|" + 转字符串(长(收帧表)))
  设 号 为 0
  当 号 < 长(收帧表):
    打印("  帧" + 转字符串(号) + "=" + 收帧表[号])
    设 号 为 号 加上 1
  返回 0

主()
'''
    out = _compile_and_run(
        tmp_path, "probe_http_net", probe.replace(PLACEHOLDER, http_server), timeout=90,
    )
    out = [line for line in out if line.strip()]
    assert out[0] == "GET 200|GET:hello", out
    assert out[1].startswith("POST 200|"), out
    echo = json.loads(out[1][len("POST 200|"):])
    assert echo["echo"] == {"名字": "中", "值": 7}, echo
    assert echo["方法"] == "POST"
    assert out[2] == "JSON 1", out
    assert out[3] == "HDR Bearer tok", out
    assert out[4] == "CHUNK 200|chunk-中-ok", out
    assert out[5] == "404 404|未找到", out
    assert out[6].startswith("PUT 200|"), out
    assert "put" in out[6]
    assert out[7] == "DEL 200|DELETE:ok", out
    assert out[8] == "DL " + dl_str, out
    assert dl_path.read_bytes() == b"file-content", dl_path.read_bytes()
    assert out[9] == "SSE 2|2", out
    assert out[10] == "  帧0=one", out
    assert out[11] == "  帧1=two", out


def test_native_boundaries_https_and_refused(http_server, tmp_path):
    probe = f'''从 HTTP 导入 HTTP获取

段落 主():
  尝试:
    HTTP获取("https://example.com/")
    打印("TLS 未报错")
  捕获 错误:
    打印("TLS " + 转字符串(错误))
  尝试:
    HTTP获取("http://127.0.0.1:1/get", 2)
    打印("REFUSED 未报错")
  捕获 错误:
    打印("REFUSED " + 转字符串(错误))
  尝试:
    HTTP获取("http://{PLACEHOLDER}/404")
    打印("404 未抛错")
  捕获 错误:
    打印("404 抛错")
  返回 0

主()
'''
    out = _compile_and_run(
        tmp_path, "probe_http_bounds", probe.replace(PLACEHOLDER, http_server), timeout=90,
    )
    out = [line for line in out if line.strip()]
    assert len(out) == 3, out
    assert out[0].startswith("TLS 原生 HTTP 门面暂不支持 TLS（https）"), out
    assert out[1].startswith("REFUSED 原生 HTTP 门面：连接 127.0.0.1:1 失败"), out
    # 非 2xx 不抛错（与 Python 腿不同，已在 HTTP.light 头部声明），404 靠状态码断言
    assert out[2] == "404 未抛错", out