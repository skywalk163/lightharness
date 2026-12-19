# -*- coding: utf-8 -*-
"""T-1107 门禁：stdlib/流式.light 去掉 codecs 静态导入（UTF-8 增量解码改纯光明）。

## 改动
- 删除 `导入 codecs`，改 `从 UTF8增量解码器 导入 UTF8增量解码器`；
- 两处 `codecs.getincrementaldecoder("utf-8")()`（按行读取 / 协程按行读取）改为
  `新建 UTF8增量解码器()`，并显式 `错误 为 "strict"` 对齐原 codecs 默认 strict 口径；
- 喂入前用 `块.decode("latin-1")` 把 bytes 桥接成「码点 0-255 的字节串」
  （与 大模型客户端.light 既有用法一致）。

## 覆盖
1. 结构门禁：无 codecs 静态导入、LF、导出面不缩水、两处解码器均替换、无空壳；
2. 原生真编译：`流式.light` / `大模型客户端.light` COMPILE_OK；`代理运行时.light`
   不再因 codecs 报错（首错前移如实断言）；
3. Python 腿行为对拍（本地 TCP 回放服务器）：
   - 中文多字节字符被 chunk 边界切开 + ASCII + 流末残留字节：`按行读取` 输出与
     原 `codecs.getincrementaldecoder("utf-8")()` 逐行一致，无 U+FFFD；
   - 非法 UTF-8 字节：与原 strict 口径一致，抛 `UTF8解码错误`（不静默替换吞掉）。
"""
from __future__ import annotations

import codecs
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import dual_track as dt  # noqa: E402
from test_support import run_light_source  # noqa: E402

STREAM = os.path.join(ROOT, "stdlib", "流式.light")
AGENT_RUNTIME = os.path.join(ROOT, "stdlib", "代理运行时.light")
LLM_CLIENT = os.path.join(ROOT, "stdlib", "大模型客户端.light")

EXPORTS = ("HTTP客户端", "连接错误", "读取错误", "HTTP错误")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _export_names(text):
    names = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("导出 "):
            names.extend(tok for tok in s[len("导出 "):].replace("。", " ").split())
    return names


def _native_paths():
    return dt.native_leg_paths(include_gate0=False) + [
        os.path.join(ROOT, "src"),
        os.path.join(ROOT, "stdlib"),
    ]


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_structure_no_codecs_import_lf_and_exports():
    stream = _read(STREAM)
    raw = Path(STREAM).read_bytes()
    assert b"\r\n" not in raw, "stdlib/流式.light 必须保持 LF 行尾"
    # 只看代码，不看注释：不得有 codecs 静态导入/调用
    assert "导入 codecs" not in stream and "import codecs" not in stream, \
        "流式.light 仍残留 codecs 静态导入"
    assert not re.search(r"(?m)^\s*codecs\.", stream), "流式.light 仍残留 codecs.* 调用"
    assert "getincrementaldecoder" not in stream, "流式.light 仍残留 codecs 增量解码器调用"
    assert "从 UTF8增量解码器 导入 UTF8增量解码器" in stream, "缺少纯光明解码器导入"
    # 两处解码点都被替换（按行读取 + 协程按行读取）
    assert stream.count("新建 UTF8增量解码器()") == 2, "两处解码器未全部替换"
    assert stream.count('块.decode("latin-1")') == 2, "两处喂入未做 bytes→字节串 桥接"
    assert stream.count('解码器.错误 为 "strict"') == 2, "两处未显式对齐 strict 口径"
    # 导出面不缩水，且不是空壳
    assert len(stream.splitlines()) >= 400, "流式.light 行数骤减，疑似空壳"
    names = _export_names(stream)
    for name in EXPORTS:
        assert name in names, "流式.light 导出面缩水：" + name
    assert "类 HTTP客户端:" in stream, "HTTP客户端 实现丢失"
    assert "升级TLS连接(s, 目标, 己.校验证书, 己.证书列表)" in stream, \
        "流式.light 的 升级TLS 未委托 流式TLS.升级TLS连接"
    assert b"\r\n" not in Path(__file__).read_bytes()


# ---------------------------------------------------------------------------
# 2. 原生真编译
# ---------------------------------------------------------------------------
def test_native_streaming_and_llm_client_compile(tmp_path):
    paths = _native_paths()
    for path, out_name in ((STREAM, "流式.exe"), (LLM_CLIENT, "大模型客户端.exe")):
        out = tmp_path / out_name
        produced = dt.compile_native_light(
            path, str(out), search_paths=paths, optimize_level=0,
        )
        assert produced and os.path.isfile(produced), os.path.basename(path) + " 应 COMPILE_OK"
        assert os.path.getsize(produced) > 100 * 1024, os.path.basename(path) + " 可执行体过小"


def test_native_agent_runtime_first_error_is_not_codecs(tmp_path):
    """代理运行时首错不再归因 codecs（当前前移到下一处内建缺口，待后续卡）。"""
    out = tmp_path / "代理运行时.exe"
    try:
        produced = dt.compile_native_light(
            AGENT_RUNTIME, str(out), search_paths=_native_paths(), optimize_level=0,
        )
    except Exception as exc:  # noqa: BLE001 - 如实断言新首错
        msg = str(exc)
        assert "codecs" not in msg.lower(), "代理运行时 仍因 codecs 报错：" + msg[-800:]
        assert "流式" not in msg or "codecs" not in msg.lower(), msg[-800:]
        assert ("未定义的段落" in msg or type(exc).__name__ in ("NativeImportError",)), msg[-800:]
    else:
        assert produced and os.path.getsize(produced) > 100 * 1024


# ---------------------------------------------------------------------------
# 3. Python 腿增量解码行为对拍
# ---------------------------------------------------------------------------
class _OneShotHTTP(threading.Thread):
    """单连接 HTTP/1.1 回放服务器：先发响应头，再按 parts 分多次发送响应体。"""

    def __init__(self, parts):
        super().__init__(daemon=True)
        self.parts = [bytes(p) for p in parts]
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        self.srv.listen(4)
        self.error = None
        self.served = 0

    def run(self):
        conn = None
        try:
            conn, _ = self.srv.accept()
            try:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            req = b""
            while b"\r\n\r\n" not in req:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                req += chunk
            total = sum(len(p) for p in self.parts)
            head = (
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: text/plain; charset=utf-8\r\n"
                b"Content-Length: " + str(total).encode("ascii") + b"\r\n\r\n"
            )
            conn.sendall(head)
            for p in self.parts:
                conn.sendall(p)
                time.sleep(0.08)
            self.served += 1
        except Exception as exc:  # noqa: BLE001 - 失败留给断言
            self.error = exc
        finally:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
            try:
                self.srv.close()
            except OSError:
                pass

    def close(self):
        try:
            self.srv.close()
        except OSError:
            pass


def _body_parts():
    """中文/emoji 多字节被 chunk 边界切开 + ASCII + 流末残留字节。"""
    body = "第一行\n中文\nemoji😀\n".encode("utf-8") + b"\xe4"
    return [body[:7], body[7:14], body[14:]]


def _ref_lines(parts):
    """原实现参考：codecs 增量解码器（strict、从不 final）逐块解码后再按行切。"""
    dec = codecs.getincrementaldecoder("utf-8")()
    text = "".join(dec.decode(p, False) for p in parts)
    return text.splitlines()


def test_python_leg_incremental_decode_matches_codecs(tmp_path):
    parts = _body_parts()
    expected = _ref_lines(parts)
    assert expected == ["第一行", "中文", "emoji😀"], expected
    srv = _OneShotHTTP(parts)
    srv.start()
    try:
        src = f'''从 流式 导入 HTTP客户端

段落 主程序:
  设 c 为 新建 HTTP客户端("127.0.0.1", {srv.port})
  设 h 为 c.发送("GET", "/", [], "")
  打印("STATUS=" + 转字符串(h[0]))
  遍历 行 之 c.按行读取():
    打印("LINE=" + 行)
'''
        r = run_light_source(src, timeout=120)
        assert r.rc == 0, r.output
        lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
        assert lines[0] == "STATUS=200", lines
        got = [ln[len("LINE="):] for ln in lines[1:]]
        assert got == expected, (got, expected, r.output)
        assert "\ufffd" not in r.output, "合法 UTF-8 不得出现替换字符"
        srv.join(timeout=5)
        assert srv.error is None, repr(srv.error)
        assert srv.served == 1
    finally:
        srv.close()


def test_python_leg_invalid_utf8_raises_like_strict_codecs(tmp_path):
    parts = [b"OK\n", b"\xff", b"\n"]
    srv = _OneShotHTTP(parts)
    srv.start()
    try:
        src = f'''从 流式 导入 HTTP客户端

段落 主程序:
  设 c 为 新建 HTTP客户端("127.0.0.1", {srv.port})
  c.发送("GET", "/", [], "")
  尝试:
    遍历 行 之 c.按行读取():
      打印("LINE=" + 行)
    打印("ERR=未抛错")
  捕获 异常 e:
    打印("ERR=" + 类型名(e) + "|" + 转字符串(e))
'''
        r = run_light_source(src, timeout=120)
        assert r.rc == 0, r.output
        assert "未抛错" not in r.output, "非法 UTF-8 不得静默替换吞掉：" + r.output
        err = [ln for ln in r.stdout.splitlines() if ln.startswith("ERR=")]
        assert err, r.output
        assert "UTF8解码错误" in err[0], "应以 UTF8解码错误 抛出（strict 口径）：" + err[0]
        srv.join(timeout=5)
        assert srv.error is None, repr(srv.error)
    finally:
        srv.close()


def test_python_leg_async_line_reader_matches_codecs(tmp_path):
    """协程按行读取 与同步路径逐行一致（两处解码器同批替换）。"""
    parts = _body_parts()
    expected = _ref_lines(parts)
    srv = _OneShotHTTP(parts)
    srv.start()
    try:
        src = f'''从 流式 导入 HTTP客户端

异步 段落 主测试:
  设 c 为 新建 HTTP客户端("127.0.0.1", {srv.port})
  设 h 为 c.发送("GET", "/", [], "")
  打印("STATUS=" + 转字符串(h[0]))
  异步 遍历 行 之 c.协程按行读取():
    打印("LINE=" + 行)

异步 运行 主测试()
'''
        r = run_light_source(src, timeout=120)
        assert r.rc == 0, r.output
        lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
        assert lines[0] == "STATUS=200", lines
        got = [ln[len("LINE="):] for ln in lines[1:]]
        assert got == expected, (got, expected, r.output)
        assert "\ufffd" not in r.output, "合法 UTF-8 不得出现替换字符"
        srv.join(timeout=5)
        assert srv.error is None, repr(srv.error)
        assert srv.served == 1
    finally:
        srv.close()
