# -*- coding: utf-8 -*-
"""T-1868（ADR-3C2b）：lightharness TLS 门面原生适配 + 健康字段 + 边界文档验证。

覆盖：
1. 结构/依赖：流式TLS.light LF、仅 `导入 socket`、无静态 ssl 加载、Python 腿语义保留、
   原生腿调用 3C2a 原语且缺 TLS runtime 时显式报错（不静默明文/不返回原 fd）。
2. 健康字段：tls_backend 枚举 mbedtls|schannel|gateway|none；解析规则与 health 接线。
3. Python 腿：源码腿 是否支持TLS=True / 取SSL模块非空 / 原生TLS可用=False。
4. 文档：native_runtime_boundaries.md D9 取代 D2a/D2b；ADR-3C2b 记录实测/未验证边界。
5. 原生本地 TLS（若环境有 3C2a 接线 + mbedTLS 静态产物 + clang）：自签 CA 正例回显、
   无 CA 失败、主机名不匹配失败、显式关闭校验成功且打安全告警。环境缺 3C2a/资产时
   明确 xfail（未验证，不冒充通过）。
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NATIVE_STUBS = ROOT / "native_stubs"
UNIT_TESTS = ROOT / "tests" / "unit"
for _p in (str(ROOT), str(NATIVE_STUBS), str(UNIT_TESTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import dual_track as dt  # noqa: E402

TLS_LIGHT = ROOT / "stdlib" / "流式TLS.light"
BOUNDARIES = ROOT / "docs" / "native_runtime_boundaries.md"
ADR = ROOT / "docs" / "独立化" / "ADR-3C2b-lightharness-TLS门面.md"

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


def _tls_text():
    return TLS_LIGHT.read_text(encoding="utf-8")


def _exports(text):
    out = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("导出 "):
            out.extend(x.strip() for x in s[3:].split(",") if x.strip())
    return out


def _source_probe(src, env=None):
    """用解释后端（--backend src）跑 .light 片段。

    3C2a 所在树的 CLI 默认 run 走 llvm-typed（D7）；本测试要验证 Python 源码腿与
    health 推导逻辑，必须显式 --backend src（与 test_support.run_light_source 的
    默认调用在 D7 前语义一致）。
    """
    import tempfile
    wd = tempfile.mkdtemp(prefix="lh_3c2b_")
    lf = Path(wd) / "_unit_3c2b.light"
    lf.write_text(src, encoding="utf-8")
    full_env = dict(os.environ)
    full_env.setdefault("HARNESS_PY", sys.executable)
    if env:
        full_env.update(env)
    try:
        p = subprocess.run(
            [sys.executable, str(ROOT / "运行.py"), str(lf), "--backend", "src"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60, cwd=wd, env=full_env,
        )
    finally:
        shutil.rmtree(wd, ignore_errors=True)
    assert p.returncode == 0, (
        f"rc={p.returncode}\nstdout={(p.stdout or '')[-1200:]}\nstderr={(p.stderr or '')[-1200:]}"
    )
    return p.stdout or ""


def _kv(stdout):
    d = {}
    for line in stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip()
    return d


# ---------------------------------------------------------------------------
# 1. 结构门禁与原生适配契约
# ---------------------------------------------------------------------------
def test_structure_adapter_contract_and_no_static_ssl():
    raw = TLS_LIGHT.read_bytes()
    assert b"\r" not in raw, "流式TLS.light 必须 LF"
    text = raw.decode("utf-8")

    # 无静态 ssl 加载（也不得靠注释骗门禁）
    assert not re.search(r"(?m)^\s*导入\s+ssl\b", text)
    assert not re.search(r"(?m)^\s*(?:import|from)\s+ssl\b", text)
    assert "导入 ssl" not in text and "import ssl" not in text
    import_lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("导入 ")]
    assert import_lines == ["导入 socket"], import_lines

    names = _exports(text)
    for n in ("TLS不可用错误", "取SSL模块", "是否支持TLS", "升级TLS连接",
              "TLS握手错误", "原生TLS可用", "原生TLS发送", "原生TLS接收",
              "原生TLS设阻塞", "原生TLS关闭", "原生TLS描述符"):
        assert n in names, f"缺少导出 {n}"
        assert re.search(r"(?m)^(?:类|段落)\s+" + re.escape(n) + r"\b", text), n

    # Python 腿兼容语义
    for needle in ('getattr(socket, "__builtins__", 空)', '命名空间["__import__"]',
                   '导入器("ssl")', "create_default_context", "check_hostname 为 假",
                   "CERT_NONE", "load_verify_locations",
                   "wrap_socket(s, server_hostname=目标)"):
        assert needle in text, f"Python 腿语义丢失: {needle}"

    # 原生腿：调用 3C2a 生产 TLS 原语，且缺 TLS runtime 时显式报错
    for needle in ("tls_wrap(", "tls_set_verify(", "tls_add_trusted_cert(",
                   "tls_handshake(", "tls_want_event(", "tls_send_n(",
                   "tls_recv(", "tls_recv_status(", "tls_free(", "tls_last_error(",
                   "poller_create()", "poller_register(", "poller_wait(",
                   "socket_set_nonblocking("):
        assert needle in text, f"原生腿缺少 3C2a 原语调用: {needle}"
    assert "抛出 新建 TLS不可用错误" in text
    assert "原生腿当前不提供 TLS 握手" in text
    assert not re.search(r"(?m)^\s*返回\s+s\s*$", text), "原生失败不得直接返回原 socket"
    assert "回退明文" not in text or "绝不静默退回明文" in text
    # 关键适配陷阱已记录/规避
    assert "列表" in text and "REF" in text
    assert "tls_wrap(0, \"light-tls-probe.invalid\")" in text


# ---------------------------------------------------------------------------
# 2. 健康字段与边界文档
# ---------------------------------------------------------------------------
def test_health_tls_backend_enum_and_auto_detection():
    src = '''从 web服务器 导入 解析TLS后端, 产物能力清单
从 原生入口 导入 TLS后端枚举, 产物入口摘要
从 JSON 导入 序列化JSON
段落 主程序:
  打印("ENUM=" 加上 序列化JSON(TLS后端枚举))
  打印("E1=" 加上 解析TLS后端("mbedtls", "python-source"))
  打印("E2=" 加上 解析TLS后端("schannel", "light-native"))
  打印("E3=" 加上 解析TLS后端("gateway", "light-native"))
  打印("E4=" 加上 解析TLS后端("none", "light-native"))
  打印("BAD=" 加上 解析TLS后端("bogus", "light-native"))
  打印("SRC=" 加上 解析TLS后端("", "python-source"))
  打印("POSIX=" 加上 解析TLS后端("", "light-native"))
  打印("SUM=" 加上 序列化JSON(产物入口摘要()["tls_backends"]))
  打印("HEALTH=" 加上 转字符串(产物能力清单()["tls_backend"]))
主程序()
'''
    out = _source_probe(src, env={"OS": "", "HARNESS_NATIVE_BACKEND": "light-native",
                                  "HARNESS_TLS_BACKEND": ""})
    kv = _kv(out)
    assert kv["ENUM"] == '["mbedtls", "schannel", "gateway", "none"]'
    assert kv["SUM"] == '["mbedtls", "schannel", "gateway", "none"]'
    assert kv["E1"] == "mbedtls" and kv["E2"] == "schannel"
    assert kv["E3"] == "gateway" and kv["E4"] == "none"
    assert kv["BAD"] == "none"  # 非法覆盖不得回显任意串
    assert kv["SRC"] == "none"
    assert kv["POSIX"] == "mbedtls"
    assert kv["HEALTH"] == "mbedtls"

    # Windows 平台自动推断 schannel
    out_win = _source_probe(
        '''从 web服务器 导入 产物能力清单
段落 主程序:
  打印("HEALTH=" 加上 转字符串(产物能力清单()["tls_backend"]))
主程序()
''', env={"OS": "Windows_NT", "HARNESS_NATIVE_BACKEND": "light-native",
          "HARNESS_TLS_BACKEND": ""})
    assert _kv(out_win)["HEALTH"] == "schannel"

    # 显式 gateway 覆盖优先
    out_gw = _source_probe(
        '''从 web服务器 导入 产物能力清单
段落 主程序:
  打印("HEALTH=" 加上 转字符串(产物能力清单()["tls_backend"]))
主程序()
''', env={"OS": "", "HARNESS_NATIVE_BACKEND": "light-native",
          "HARNESS_TLS_BACKEND": "gateway"})
    assert _kv(out_gw)["HEALTH"] == "gateway"


def test_python_leg_semantics_preserved():
    src = '''从 流式TLS 导入 是否支持TLS, 取SSL模块, 原生TLS可用
段落 主程序:
  打印("SUP=" 加上 转字符串(是否支持TLS()))
  打印("MOD=" 加上 转字符串(取SSL模块() != 空))
  打印("NAT=" 加上 转字符串(原生TLS可用()))
主程序()
'''
    kv = _kv(_source_probe(src))
    assert kv["SUP"] in ("True", "真")
    assert kv["MOD"] in ("True", "真")
    assert kv["NAT"] in ("False", "假")


def test_boundaries_and_adr_revised_to_d9():
    b = BOUNDARIES.read_text(encoding="utf-8")
    for needle in ("D9", "mbedtls", "schannel", "gateway", "none", "3.6.7",
                   "D2a", "D2b", "取代", "禁止静默降级为明文",
                   '"tls_backend": "mbedtls|schannel|gateway|none"'):
        assert needle in b, f"boundaries 缺少: {needle}"
    # 旧口径“不引原生 TLS 库”必须被移除
    assert "不引原生 TLS 库" not in b
    assert "不引 mbedTLS / OpenSSL 原生库" not in b

    a = ADR.read_text(encoding="utf-8")
    for needle in ("ADR-3C2b", "T-1867", "mbedtls", "schannel", "flag", "xfail",
                   "未验证", "flags=0x00000008", "flags=0x00000004",
                   "TLS 证书校验已被显式关闭", "TLS不可用错误", "列表"):
        assert needle in a, f"ADR 缺少: {needle}"


# ---------------------------------------------------------------------------
# 3. 原生本地 TLS 正反例（需要 3C2a 接线 + mbedTLS 静态库 + clang）
# ---------------------------------------------------------------------------
def _light_merge_root():
    lm = dt.light_merge_root()
    return Path(lm).resolve() if lm else None


def _has_3c2a(lm: Path) -> bool:
    cp = lm / "src" / "llvm" / "compiler.py"
    rt = lm / "src" / "llvm" / "runtime_typed.c"
    if not cp.is_file() or not rt.is_file():
        return False
    ct = cp.read_text(encoding="utf-8", errors="replace")
    rtxt = rt.read_text(encoding="utf-8", errors="replace")
    return ("resolve_posix_tls_assets" in ct and "LIGHT_TLS_MBEDTLS" in ct
            and "LIGHT_TLS_MBEDTLS" in rtxt)


def _prepare_clang(tmp_path: Path):
    """找可用 clang；若 IR 需要 -mllvm -opaque-pointers 则造仅 IR 追加的包装脚本。"""
    cands = []
    env_c = (os.environ.get("LIGHT_CLANG") or "").strip()
    if env_c:
        cands.append(env_c)
    cands += ["/usr/local/opt/llvm-wasm/bin/clang", "/usr/bin/clang",
              shutil.which("clang") or ""]
    sample = tmp_path / "ptr_sample.ll"
    sample.write_text(
        'target triple = "x86_64-apple-macosx12.0.0"\n'
        "define ptr @f(ptr %p) {\nentry:\n  ret ptr %p\n}\n", encoding="utf-8")
    obj = tmp_path / "ptr_sample.o"
    seen = set()
    for c in cands:
        if not c or c in seen or not os.path.exists(c):
            continue
        seen.add(c)
        r = subprocess.run([c, "-c", "-x", "ir", str(sample), "-o", str(obj)],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return c
        wrap = tmp_path / f"clang_ir_wrap_{len(seen)}.sh"
        wrap.write_text(
            '#!/bin/sh\nfor a in "$@"; do\n'
            '  if [ "$a" = "ir" ]; then\n'
            f'    exec {c} -mllvm -opaque-pointers "$@"\n'
            '  fi\ndone\n'
            f'exec {c} "$@"\n', encoding="utf-8")
        wrap.chmod(0o755)
        r2 = subprocess.run([str(wrap), "-c", "-x", "ir", str(sample), "-o", str(obj)],
                            capture_output=True, text=True)
        if r2.returncode == 0:
            return str(wrap)
    return None


class _OnceTLSServer:
    def __init__(self, cert: Path, key: Path):
        self.cert = cert
        self.key = key
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.srv.settimeout(10)
        self.port = self.srv.getsockname()[1]
        self.result = {}
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(self.cert), str(self.key))
        try:
            c, _ = self.srv.accept()
            c.settimeout(8)
            try:
                sc = ctx.wrap_socket(c, server_side=True)
                data = sc.recv(32)
                self.result["data"] = data
                sc.sendall(b"ECHO:" + data)
                sc.close()
                self.result["ok"] = True
            except Exception as e:  # noqa: BLE001
                self.result["err"] = f"{type(e).__name__}:{str(e)[:120]}"
                try:
                    c.close()
                except OSError:
                    pass
        except Exception as e:  # noqa: BLE001
            self.result["accept_err"] = f"{type(e).__name__}:{str(e)[:120]}"
        finally:
            try:
                self.srv.close()
            except OSError:
                pass

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.thread.join(timeout=8)


def test_native_local_tls_positive_and_negative(tmp_path):
    lm = _light_merge_root()
    if not lm or not _has_3c2a(lm):
        # 缺 3C2a 接线：明确 xfail（未验证，不冒充通过）
        pytest.xfail(
            f"未验证原生 TLS 运行态：当前 LIGHT_MERGE={lm} 未含 ADR-3C2a（T-1867）接线；"
            "结构与健康/源码腿测试已通过，运行态实测见 ADR-3C2b（本机已用 origin/task/T-1867 树实测通过）"
        )
    if sys.platform.startswith("win"):
        pytest.xfail("未验证原生 TLS 运行态：Windows Schannel 未在当前环境实机运行")

    # 检查 mbedTLS 3C2a 静态产物（缺产物明确 xfail，不 skip 当通过）
    if str(lm) not in sys.path:
        sys.path.insert(0, str(lm))
    from src.llvm import compiler as lm_compiler  # noqa: E402
    try:
        assets = lm_compiler.resolve_posix_tls_assets()
    except Exception as e:  # noqa: BLE001
        pytest.xfail(f"未验证原生 TLS 运行态：mbedTLS 静态产物缺失/不可解析（{type(e).__name__}: {e}）")
    assert assets and Path(assets["libdir"]).is_dir()

    clang = _prepare_clang(tmp_path)
    if not clang:
        pytest.xfail("未验证原生 TLS 运行态：缺 clang（含 opaque-pointer IR 兼容包装）")
    os.environ["LIGHT_CLANG"] = clang

    ca = tmp_path / "ca.pem"
    cert = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    ca.write_text(TEST_CA_PEM, encoding="utf-8")
    cert.write_text(TEST_CERT_PEM, encoding="utf-8")
    key.write_text(TEST_KEY_PEM, encoding="utf-8")

    probe_src = '''从 流式TLS 导入 是否支持TLS, 升级TLS连接, 原生TLS发送, 原生TLS接收, 原生TLS关闭
段落 主():
  打印("SUP=" + 转字符串(是否支持TLS()))
  设 端口 为 转整数(环境变量("TLS_PORT", "0"))
  设 主机 为 环境变量("TLS_HOST", "localhost")
  设 校验证书 为 真
  如果 环境变量("TLS_VERIFY", "1") == "0":
    设 校验证书 为 假
  设 证书路径 为 环境变量("TLS_CA", "")
  设 fd 为 socket_create(2, 1)
  设 rc 为 socket_connect(fd, "127.0.0.1", 端口)
  如果 rc < 0:
    打印("CONNFAIL")
    socket_close(fd)
    返回
  尝试:
    设 信任锚 为 []
    如果 证书路径 != "":
      信任锚.追加(证书路径)
    设 连接 为 升级TLS连接(fd, 主机, 校验证书, 信任锚)
    打印("HS=OK")
    原生TLS发送(连接, "HELLO")
    设 回 为 原生TLS接收(连接, 1024)
    打印("RECV=" + 回)
    原生TLS关闭(连接)
  捕获 异常 e:
    打印("ERR=" + 类型名(e) + "|" + 转字符串(e))
    socket_close(fd)
主()
'''
    probe = tmp_path / "probe_3c2b.light"
    probe.write_text(probe_src, encoding="utf-8", newline="\n")
    exe = tmp_path / "probe_3c2b.exe"
    paths = dt.native_leg_paths(include_gate0=False) + [
        str(ROOT / "src"), str(ROOT / "stdlib"),
    ]
    dt.compile_native_light(str(probe), str(exe), search_paths=paths, optimize_level=0)

    def run_case(verify_ca: bool, host: str, verify: bool):
        with _OnceTLSServer(cert, key) as srv:
            env = {
                "TLS_PORT": str(srv.port), "TLS_HOST": host,
                "TLS_VERIFY": "1" if verify else "0",
                "TLS_CA": str(ca) if verify_ca else "",
            }
            r = dt.run_native(str(exe), timeout=40, env=env)
        assert r.returncode == 0, f"rc={r.returncode}\nstdout={r.stdout}\nstderr={r.stderr[-1000:]}"
        return r, _kv(r.stdout), srv.result

    # 正例：自签 CA 显式信任锚 + localhost 主机名 -> 真握手 + 密文回显
    r, kv, sres = run_case(True, "localhost", True)
    assert kv.get("SUP") == "真"
    assert kv.get("HS") == "OK" and "ERR" not in kv, r.stdout
    assert kv.get("RECV") == "ECHO:HELLO"
    assert sres.get("ok") is True and sres.get("data") == b"HELLO"

    # 反例 1：未提供 CA（verify=1）-> 握手失败，明确非受信 CA，未发明文
    r, kv, sres = run_case(False, "localhost", True)
    assert kv.get("SUP") == "真"
    assert "HS" not in kv and not sres.get("ok")
    err = kv.get("ERR", "")
    assert err.startswith("TLS握手错误|"), err
    assert "flags=0x00000008" in err and "not correctly signed" in err, err

    # 反例 2：主机名不匹配（verify=1）-> 失败，CN 不匹配 flags 0x4
    r, kv, sres = run_case(True, "wrong.example", True)
    assert "HS" not in kv and not sres.get("ok")
    err = kv.get("ERR", "")
    assert err.startswith("TLS握手错误|"), err
    assert "flags=0x00000004" in err and "Common Name" in err, err

    # 反例 3：显式关闭校验 -> 成功回显，但 runtime 必须打安全告警
    r, kv, sres = run_case(False, "localhost", False)
    assert kv.get("HS") == "OK" and kv.get("RECV") == "ECHO:HELLO"
    assert sres.get("ok") is True
    assert "安全告警" in r.stderr and "TLS 证书校验已被显式关闭" in r.stderr, r.stderr
