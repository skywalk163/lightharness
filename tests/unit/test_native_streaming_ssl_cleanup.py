# -*- coding: utf-8 -*-
"""T-1104 门禁：stdlib/流式.light 去 ssl 静态导入（保 Python 腿 TLS 语义）。

校验：
  1. 结构门禁：`stdlib/流式.light` 与 `stdlib/流式TLS.light` 均无 ssl 静态导入、
     保持 LF；流式导出面不缩水、升级TLS 委托 流式TLS；流式TLS 非空壳，有真实
     Python 腿 ssl 调用（create_default_context / wrap_socket / CERT_NONE /
     load_verify_locations）与原生腿明确可读错误。
  2. 原生真编译：
     - `stdlib/流式TLS.light` 编译通过（COMPILE_OK）并跑探针：是否支持TLS 为 假，
       升级TLS连接 抛 TLS不可用错误，文案含「原生腿」；
     - `stdlib/流式.light` 首错已从 ssl 前移到 codecs（如实断言，待后续卡提供
       codecs 纯光明门面/降级桩），不得再报 ssl；`代理运行时.light` /
       `大模型客户端.light` 同样复测首错为 codecs 而非 ssl。
  3. Python 腿回归：
     - 运行时注入点取到真实 ssl（是否支持TLS 为真）；
     - 本地临时 TLS 服务真握手：自签 CA + SNI 覆盖成功、读体正常；
       不带 CA 校验失败抛 连接错误("TLS 握手失败: ...")；
       校验证书=假 握手成功且 stderr 打既有中间人风险告警。
"""
from __future__ import annotations

import os
import re
import socket
import ssl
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
STREAM_TLS = os.path.join(ROOT, "stdlib", "流式TLS.light")
AGENT_RUNTIME = os.path.join(ROOT, "stdlib", "代理运行时.light")
LLM_CLIENT = os.path.join(ROOT, "stdlib", "大模型客户端.light")

EXPORTS = ("HTTP客户端", "连接错误", "读取错误", "HTTP错误")

# 测试专用自签 CA / 服务器证书（SAN: localhost, 127.0.0.1；有效期 2025-2045）。
# 仅本测试使用，嵌入以避免依赖 cryptography / openssl 外部工具生成证书。
TEST_CA_PEM = """-----BEGIN CERTIFICATE-----
MIIBzjCCAXWgAwIBAgIUTsAurZZtdu6K13eO2ctp0Eq97pAwCgYIKoZIzj0EAwIw
NTEaMBgGA1UECgwRbGlnaHRoYXJuZXNzIHRlc3QxFzAVBgNVBAMMDlQtMTEwNCBU
ZXN0IENBMB4XDTI1MDEwMTAwMDAwMFoXDTQ1MDEwMTAwMDAwMFowNTEaMBgGA1UE
CgwRbGlnaHRoYXJuZXNzIHRlc3QxFzAVBgNVBAMMDlQtMTEwNCBUZXN0IENBMFkw
EwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEVsDFiKRtAcRrKzYGS6M+29rGOUl5nOfr
qwHm4VYl1vY5hSx70MaaDSwHx1MBpjZJMs/7MZ1VJSvFjVnljczPZqNjMGEwDwYD
VR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8EBAMCAYYwHQYDVR0OBBYEFPI58Pa2mHvm
oMunsPh2/Zll/AvrMB8GA1UdIwQYMBaAFPI58Pa2mHvmoMunsPh2/Zll/AvrMAoG
CCqGSM49BAMCA0cAMEQCIBIJjXpHuLCjntuQ7AJCIbiCs71li4x9bpSEMRs3fwyi
AiBLskEwnVX/OSZ4IT9fxI96FpyMBdlLDo6+8ldPSsTNcQ==
-----END CERTIFICATE-----
"""

TEST_CERT_PEM = """-----BEGIN CERTIFICATE-----
MIIB0DCCAXagAwIBAgIUOzuGJtu/6SQWTtm8kYt+DczkJN0wCgYIKoZIzj0EAwIw
NTEaMBgGA1UECgwRbGlnaHRoYXJuZXNzIHRlc3QxFzAVBgNVBAMMDlQtMTEwNCBU
ZXN0IENBMB4XDTI1MDEwMTAwMDAwMFoXDTQ1MDEwMTAwMDAwMFowFDESMBAGA1UE
AwwJbG9jYWxob3N0MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEpV5aMXwPIg2e
JkkDtqKGClKHsWuZQn/c2nb2u196CL+T2M/38YkZXzsIGmCv5GrNPLqUX145GgII
VtT34f9K9aOBhDCBgTAaBgNVHREEEzARgglsb2NhbGhvc3SHBH8AAAEwDgYDVR0P
AQH/BAQDAgWgMBMGA1UdJQQMMAoGCCsGAQUFBwMBMB8GA1UdIwQYMBaAFPI58Pa2
mHvmoMunsPh2/Zll/AvrMB0GA1UdDgQWBBRWSsOsSlw3hWm1cMVwP7A06mKI8TAK
BggqhkjOPQQDAgNIADBFAiEAwdrtCAJ17YmJWkGIejFq8zDNG8J8RJ8VtgMSPzeV
tcgCIB6YHJVUquZ7BYljDfaVpKQEWzgUlH3trwpPF7wgBKXs
-----END CERTIFICATE-----
"""

TEST_KEY_PEM = """-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgy56n6oD5iqXADrms
+GXUKfC2iL603dPHwgBfAKLUeYahRANCAASlXloxfA8iDZ4mSQO2ooYKUoexa5lC
f9zadva7X3oIv5PYz/fxiRlfOwgaYK/kas08upRfXjkaAghW1Pfh/0r1
-----END PRIVATE KEY-----
"""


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
    if not dt.light_merge_stdlib() or not dt.light_merge_root():
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    return dt.native_leg_paths(include_gate0=False) + [
        os.path.join(ROOT, "src"),
        os.path.join(ROOT, "stdlib"),
    ]


def _compile_error(path, tmp_path):
    out = tmp_path / (os.path.basename(path) + ".exe")
    try:
        dt.compile_native_light(
            path, str(out), search_paths=_native_paths(), optimize_level=0,
        )
    except Exception as exc:  # noqa: BLE001 - 断言具体错误类型与文案
        return exc
    raise AssertionError("期望原生编译失败（首错前移），实际 COMPILE_OK：" + path)


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_structure_no_ssl_import_lf_and_exports():
    stream = _read(STREAM)
    tls = _read(STREAM_TLS)
    for label, text in (("流式.light", stream), ("流式TLS.light", tls)):
        # 无任何静态 ssl 导入（含顶层与缩进写法），也不得以注释掉的导入骗门禁
        assert not re.search(r"(?m)^\s*导入\s+ssl\b", text), label + " 仍含 导入 ssl"
        assert not re.search(r"(?m)^\s*(?:import|from)\s+ssl\b", text), label + " 仍含 import/from ssl"
        assert "导入 ssl" not in text and "import ssl" not in text, label + " 仍残留 ssl 静态导入字样"
        # 行尾统一 LF
        raw = Path(os.path.join(ROOT, "stdlib", "流式.light" if label == "流式.light" else "流式TLS.light")).read_bytes()
        assert b"\r" not in raw, label + " 必须保持 LF 行尾"

    # 流式.light 导出面不缩水，且不是空壳
    assert len(stream.splitlines()) >= 400, "流式.light 行数骤减，疑似空壳"
    names = _export_names(stream)
    for name in EXPORTS:
        assert name in names, "流式.light 导出面缩水：" + name
    assert re.search(r"(?m)^类\s+HTTP客户端\s*:", stream), "HTTP客户端 实现丢失"
    assert "升级TLS连接(s, 目标, 己.校验证书, 己.证书列表)" in stream, \
        "流式.light 的 升级TLS 未委托 流式TLS.升级TLS连接"
    assert "TLS 握手失败: " in stream, "TLS 失败包装文案丢失"

    # 流式TLS.light 是真实边界实现而非 decl 0 空壳
    assert len(tls.splitlines()) >= 40, "流式TLS.light 疑似空壳"
    tls_exports = _export_names(tls)
    for name in ("TLS不可用错误", "取SSL模块", "是否支持TLS", "升级TLS连接"):
        assert name in tls_exports, "流式TLS.light 缺少导出：" + name
        assert re.search(r"(?m)^(?:类|段落)\s+" + re.escape(name) + r"\b", tls), \
            "流式TLS.light 缺少真实实现（疑似 decl 0）：" + name
    # 运行时注入点：从 socket 命名空间取 __import__，原生腿取不到返回 空
    assert 'getattr(socket, "__builtins__", 空)' in tls, "缺少 Python 腿运行时注入点"
    assert '命名空间["__import__"]' in tls and '导入器("ssl")' in tls, "运行时注入 ssl 逻辑丢失"
    # Python 腿真实 TLS 语义（不是恒返回原 socket 的 stub）
    for needle in ("create_default_context", "check_hostname 为 假", "CERT_NONE",
                   "load_verify_locations", "wrap_socket(s, server_hostname=目标)"):
        assert needle in tls, "流式TLS.light 缺少真实 TLS 行为：" + needle
    # 原生腿明确可读错误，不伪装成功
    assert "抛出 新建 TLS不可用错误" in tls, "原生腿缺少明确 TLS 不可用错误"
    assert "原生腿当前不提供 TLS 握手" in tls, "原生腿错误文案缺少明确说明"
    assert not re.search(r"(?m)^\s*返回\s+s\s*$", tls), "升级TLS 不得退化成恒返回原 socket"


# ---------------------------------------------------------------------------
# 2. 原生真编译
# ---------------------------------------------------------------------------
def test_native_tls_boundary_compiles_and_reports_explicit_error(tmp_path):
    paths = _native_paths()
    out = tmp_path / "流式TLS.exe"
    produced = dt.compile_native_light(
        STREAM_TLS, str(out), search_paths=paths, optimize_level=0,
    )
    assert produced and os.path.isfile(produced), "流式TLS.light 原生编译应 COMPILE_OK"
    assert os.path.getsize(produced) > 100 * 1024, "流式TLS.light 原生可执行体过小，疑似空壳"

    probe = '''从 流式TLS 导入 是否支持TLS, 升级TLS连接

段落 主():
  打印("SUP=" + 转字符串(是否支持TLS()))
  尝试:
    设 w 为 升级TLS连接(空, "example.com", 真, 空)
    打印("BAD=未抛错")
  捕获 异常 e:
    打印("TLSERR=" + 类型名(e) + "|" + 转字符串(e))
主()
'''
    src_path = tmp_path / "probe_tls_boundary.light"
    src_path.write_text(probe, encoding="utf-8", newline="\n")
    exe = tmp_path / "probe_tls_boundary.exe"
    produced = dt.compile_native_light(
        str(src_path), str(exe), search_paths=paths, optimize_level=0,
    )
    assert produced and os.path.isfile(produced)
    p = dt.run_native(produced, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
    lines = [ln.strip() for ln in p.stdout.splitlines() if ln.strip()]
    assert lines[0] == "SUP=假", lines
    assert lines[1].startswith("TLSERR=TLS不可用错误|"), lines
    assert "原生腿" in lines[1] and "TLS 握手" in lines[1], lines


def test_native_streaming_first_error_is_codecs_not_ssl(tmp_path):
    """流式.light 原生首错已从 ssl 前移到 codecs（如实断言，待后续卡提供纯光明 codecs）。"""
    for path in (STREAM, AGENT_RUNTIME, LLM_CLIENT):
        exc = _compile_error(path, tmp_path)
        msg = str(exc)
        label = os.path.basename(path)
        assert type(exc).__name__ == "NativeImportError", (
            label + " 首错类型变化：" + type(exc).__name__ + " " + msg[:400]
        )
        assert "'codecs'" in msg or "codecs" in msg, (
            label + " 首错应前移到 codecs，实际：" + msg[:400]
        )
        assert "流式" in msg, label + " 首错应归因到 流式 的 codecs 导入：" + msg[:400]
        assert "ssl" not in msg.lower(), (
            label + " 不得再因 ssl 报 NativeImportError：" + msg[:400]
        )


# ---------------------------------------------------------------------------
# 3. Python 腿回归
# ---------------------------------------------------------------------------
def _write_certs(tmp_path):
    ca = tmp_path / "ca.pem"
    cert = tmp_path / "server.crt"
    key = tmp_path / "server.key"
    ca.write_text(TEST_CA_PEM, encoding="utf-8", newline="\n")
    cert.write_text(TEST_CERT_PEM, encoding="utf-8", newline="\n")
    key.write_text(TEST_KEY_PEM, encoding="utf-8", newline="\n")
    return str(ca), str(cert), str(key)


class _LocalTLSServer(threading.Thread):
    """单连接本地 TLS 回放服务器（只监听 127.0.0.1 随机端口）。"""

    def __init__(self, certfile, keyfile):
        super().__init__(daemon=True)
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(certfile, keyfile)
        self.sni = []
        self.ctx.set_servername_callback(
            lambda _sock, name, _ctx: self.sni.append(name)
        )
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        self.srv.listen(4)
        self.error = None
        self.served = 0

    def run(self):
        try:
            conn, _ = self.srv.accept()
        except OSError:
            return
        tls_conn = None
        try:
            tls_conn = self.ctx.wrap_socket(conn, server_side=True)
            req = b""
            while b"\r\n\r\n" not in req:
                chunk = tls_conn.recv(4096)
                if not chunk:
                    break
                req += chunk
            body = b"TLS-OK\n"
            head = (
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: text/plain; charset=utf-8\r\n"
                b"Content-Length: " + str(len(body)).encode("ascii") + b"\r\n\r\n"
            )
            tls_conn.sendall(head + body)
            self.served += 1
        except Exception as exc:  # noqa: BLE001 - 失败握手记录给断言
            self.error = exc
        finally:
            if tls_conn is not None:
                try:
                    tls_conn.close()
                except OSError:
                    pass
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


def _forward(path):
    return path.replace("\\", "/")


def test_python_leg_injection_imports_real_ssl():
    src = '''从 流式TLS 导入 是否支持TLS
从 流式 导入 HTTP客户端, 连接错误, 读取错误, HTTP错误

段落 主程序:
  打印("SUP=" + 转字符串(是否支持TLS()))
  设 c 为 新建 HTTP客户端("127.0.0.1", 1)
  打印("CLIENT=" + 转字符串(c != 空))
'''
    r = run_light_source(src, timeout=120)
    assert r.rc == 0, r.output
    assert "SUP=True" in r.stdout, r.output
    assert "CLIENT=True" in r.stdout, r.output


def test_python_leg_tls_ca_and_sni_success(tmp_path):
    ca, cert, key = _write_certs(tmp_path)
    srv = _LocalTLSServer(cert, key)
    srv.start()
    try:
        src = f'''从 流式 导入 HTTP客户端

段落 主程序:
  设 c 为 新建 HTTP客户端("127.0.0.1", {srv.port})
  c.配置TLS(真, 真, "{_forward(ca)}", "localhost")
  设 h 为 c.发送("GET", "/", [], "")
  打印("STATUS=" + 转字符串(h[0]))
  设 体 为 ""
  遍历 块 之 c.read_body():
    设 体 为 体 加上 字符串(块, "utf-8")
  打印("BODY=" + 体.去除空白())
'''
        r = run_light_source(src, timeout=120)
        assert r.rc == 0, r.output
        assert "STATUS=200" in r.stdout, r.output
        assert "BODY=TLS-OK" in r.stdout, r.output
        srv.join(timeout=5)
        assert srv.error is None, repr(srv.error)
        assert srv.served == 1
        assert "localhost" in srv.sni, srv.sni
    finally:
        srv.close()


def test_python_leg_tls_without_ca_fails_with_connection_error(tmp_path):
    _, cert, key = _write_certs(tmp_path)
    srv = _LocalTLSServer(cert, key)
    srv.start()
    try:
        src = f'''从 流式 导入 HTTP客户端, 连接错误

段落 主程序:
  设 c 为 新建 HTTP客户端("127.0.0.1", {srv.port})
  c.配置TLS(真, 真, 空, 空)
  尝试:
    c.发送("GET", "/", [], "")
    打印("BAD=未抛错")
  捕获 异常 e:
    设 信息 为 转字符串(e)
    打印("ERR=" + 类型名(e) + "|" + 转字符串(信息.查找("TLS 握手失败") >= 0) + "|" + 转字符串(信息.查找("TLS") >= 0))
'''
        r = run_light_source(src, timeout=120)
        assert r.rc == 0, r.output
        assert "ERR=连接错误|True|True" in r.stdout, r.output
        assert "BAD=" not in r.stdout, r.output
        srv.join(timeout=5)
    finally:
        srv.close()


def test_python_leg_tls_verify_disabled_warns_and_succeeds(tmp_path):
    _, cert, key = _write_certs(tmp_path)
    srv = _LocalTLSServer(cert, key)
    srv.start()
    try:
        src = f'''从 流式 导入 HTTP客户端

段落 主程序:
  设 c 为 新建 HTTP客户端("127.0.0.1", {srv.port})
  c.配置TLS(真, 假, 空, 空)
  设 h 为 c.发送("GET", "/", [], "")
  打印("STATUS=" + 转字符串(h[0]))
'''
        r = run_light_source(src, timeout=120)
        assert r.rc == 0, r.output
        assert "STATUS=200" in r.stdout, r.output
        assert "警告: TLS 校验证书已关闭（校验证书=假），存在中间人风险！" in r.output, r.output
        srv.join(timeout=5)
        assert srv.error is None, repr(srv.error)
        assert srv.served == 1
    finally:
        srv.close()