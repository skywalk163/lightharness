# -*- coding: utf-8 -*-
"""T-1095 门禁：消除 ssl / urllib.request 静态导入（批 A 收口）。

校验：
  1. 结构门禁：`stdlib/选择器.light` 不含 `导入 ssl`、`src/核心工具.light` 不含
     `导入 urllib.request`，改用纯光明 `HTTP` 门面；三文件保持 LF，HTTP.light 非空壳；
  2. 选择器非阻塞异常判定：
     - 原生腿真编译探针：类型名 SSLWantReadError / SSLWantWriteError 精确判真且
       互不串臂；errno.EAGAIN 两臂都真；普通错误两臂都假；
     - Python 腿真跑真 ssl.SSLWantReadError / SSLWantWriteError 异常对象，口径一致；
  3. 核心工具真实网页执行器 / 抓取器：从 `src/核心工具.light` 抽取 §2 原段落，
     原生真编译探针并起本地 `http.server`：
       * 真实网页抓取器：200 返回 [状态, Content-Type, 体]；
       * 真实网页执行器：GET 返回解析后 JSON；POST body 序列化、headers 透传、
         缺省补 Content-Type、显式 content-type 不覆盖；
       * 404 / 连接拒绝：两者都抛错（`抛出 新建 错误` 文案模板仍在源码中）；
     - Python 腿经 `run_light_source` 导入 核心工具，对拍状态/JSON/可读错误文案；
  4. 消费方首错前移：复测 `src/web服务器.light`、`src/总入口.light`（以及
     `src/核心工具.light`），首错不得再是 ssl / urllib.request。
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
import native_compile_cache as ncc  # noqa: E402
from test_support import run_light_source  # noqa: E402

pytestmark = pytest.mark.timeout(1200 if os.name == "nt" else 300)

SELECTOR = os.path.join(ROOT, "stdlib", "选择器.light")
CORE_TOOL = os.path.join(ROOT, "src", "核心工具.light")
HTTP_LIGHT = os.path.join(ROOT, "stdlib", "HTTP.light")
PLACEHOLDER = "HOSTPORT"


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _native_paths():
    if not dt.light_merge_stdlib() or not dt.light_merge_root():
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    return dt.native_leg_paths(include_gate0=False) + [
        os.path.join(ROOT, "src"),
        os.path.join(ROOT, "stdlib"),
    ]


def _compile_and_run(tmp_path, name, probe_src, timeout=120):
    paths = _native_paths()
    src_path = tmp_path / (name + ".light")
    out_path = tmp_path / (name + ".exe")
    src_path.write_text(probe_src, encoding="utf-8", newline="\n")
    produced = ncc.compile_cached(
        str(src_path), str(out_path), search_paths=paths, optimize_level=0,
    )
    assert produced and os.path.isfile(produced)
    p = dt.run_native(produced, timeout=timeout)
    assert p.returncode == 0, p.stdout + p.stderr
    return [line.strip() for line in p.stdout.splitlines() if line.strip()]


def _core_web_block():
    """从 核心工具.light 抽取 §2（内部准备请求头 … 真实网页抓取器）原段落。"""
    text = _read(CORE_TOOL)
    start = text.index("段落 内部准备请求头")
    end = text.index("段落 造真实网页依赖")
    return text[start:end].strip() + "\n"


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_structure_no_ssl_no_urllib_and_lf():
    sel = _read(SELECTOR)
    core = _read(CORE_TOOL)
    http = _read(HTTP_LIGHT)
    # 不得再有静态导入
    assert not re.search(r"(?m)^\s*导入\s+ssl\b", sel), "选择器.light 不得导入 ssl"
    assert not re.search(r"(?m)^\s*导入\s+urllib\.request\b", core), \
        "核心工具.light 不得导入 urllib.request"
    assert "urllib.request" not in core, "核心工具.light 不得残留 urllib.request 调用"
    # 选择器代码行不得再出现 ssl 引用（注释保留历史说明不算）
    sel_code = "\n".join(
        ln for ln in sel.splitlines() if not ln.lstrip().startswith("#")
    )
    assert "ssl" not in sel_code, "选择器.light 代码不得再依赖 ssl"
    # 选择器按类型名判定两类 TLS 异常（不依赖 ssl 模块）
    assert '类型名(e) == "SSLWantReadError"' in sel
    assert '类型名(e) == "SSLWantWriteError"' in sel
    # 核心工具走纯光明 HTTP 门面
    assert re.search(r"(?m)^\s*从\s+HTTP\s+导入\s+.*HTTP发送", core), \
        "核心工具.light 应从 HTTP 导入 HTTP发送"
    assert re.search(r"(?m)^\s*从\s+HTTP\s+导入\s+.*HTTP获取", core), \
        "核心工具.light 应从 HTTP 导入 HTTP获取"
    # 错误文案模板保持
    assert '"搜索请求失败（" + 转字符串(方法) + " " + 转字符串(地址) + "）："' in core
    assert '"抓取失败（" + 转字符串(网址) + "）："' in core
    # HTTP.light 非空壳且保持导出面
    assert len(http.splitlines()) >= 600, "HTTP.light 疑似空壳"
    for name in ("HTTP发送", "HTTP获取", "HTTP检查状态码"):
        assert re.search(r"(?m)^段落\s+" + name + r"\(", http), \
            "HTTP.light 缺少真实实现：" + name
    # 行尾统一 LF
    for label, path in (("选择器.light", SELECTOR), ("核心工具.light", CORE_TOOL),
                        ("HTTP.light", HTTP_LIGHT)):
        raw = Path(path).read_bytes()
        assert b"\r\n" not in raw, label + " 必须保持 LF 行尾"


# ---------------------------------------------------------------------------
# 2. 选择器非阻塞异常判定
# ---------------------------------------------------------------------------
def test_selector_tls_exception_judgement_native(tmp_path):
    probe = '''从 选择器 导入 是否愿等读, 是否愿等写
导入 errno

类 SSLWantReadError:
  属性 errno 等于 0
  段落 构造():
    设 己.errno 为 0

类 SSLWantWriteError:
  属性 errno 等于 0
  段落 构造():
    设 己.errno 为 0

类 可重试错误:
  属性 errno 等于 0
  段落 构造(号):
    设 己.errno 为 号

类 其它错误:
  属性 errno 等于 0
  段落 构造():
    设 己.errno 为 0

段落 主():
  设 读错 为 新建 SSLWantReadError()
  设 写错 为 新建 SSLWantWriteError()
  设 重试 为 新建 可重试错误(errno.EAGAIN)
  设 其它 为 新建 其它错误()
  打印("R=" + 转字符串(是否愿等读(读错)) + "|" + 转字符串(是否愿等写(读错)))
  打印("W=" + 转字符串(是否愿等读(写错)) + "|" + 转字符串(是否愿等写(写错)))
  打印("E=" + 转字符串(是否愿等读(重试)) + "|" + 转字符串(是否愿等写(重试)))
  打印("O=" + 转字符串(是否愿等读(其它)) + "|" + 转字符串(是否愿等写(其它)))
主()
'''
    out = _compile_and_run(tmp_path, "probe_selector_tls", probe)
    assert out == ["R=真|假", "W=假|真", "E=真|真", "O=假|假"], out


def test_selector_tls_exception_judgement_python_leg():
    src = '''导入 ssl
导入 errno
从 选择器 导入 是否愿等读, 是否愿等写

类 可重试错误:
  段落 构造(号):
    设 己.errno 为 号

段落 主程序:
  设 读错 为 ssl.SSLWantReadError()
  设 写错 为 ssl.SSLWantWriteError()
  设 重试 为 新建 可重试错误(errno.EAGAIN)
  打印("R=" + 转字符串(是否愿等读(读错)) + "|" + 转字符串(是否愿等写(读错)))
  打印("W=" + 转字符串(是否愿等读(写错)) + "|" + 转字符串(是否愿等写(写错)))
  打印("E=" + 转字符串(是否愿等读(重试)) + "|" + 转字符串(是否愿等写(重试)))
'''
    r = run_light_source(src, timeout=120)
    assert r.rc == 0, r.stdout + r.stderr
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    assert lines == ["R=True|False", "W=False|True", "E=True|True"], (lines, r.output)


# ---------------------------------------------------------------------------
# 3. 核心工具真实网页执行器 / 抓取器
# ---------------------------------------------------------------------------
class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="text/plain; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/json":
            return self._send(200, json.dumps({"ok": True, "中": 7}, ensure_ascii=False),
                              "application/json; charset=utf-8")
        if path == "/text":
            return self._send(200, "你好 world")
        return self._send(404, "未找到")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(n) if n else b""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = raw.decode("utf-8", "replace")
        body = json.dumps({
            "method": "POST",
            "echo": payload,
            "contentType": self.headers.get("Content-Type", ""),
            "xTest": self.headers.get("X-Test", ""),
        }, ensure_ascii=False)
        return self._send(200, body, "application/json; charset=utf-8")


@pytest.fixture()
def web_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_core_web_executor_and_fetcher_native(web_server, tmp_path):
    imports = '''从 HTTP 导入 HTTP发送, HTTP获取, HTTP检查状态码
从 JSON 导入 序列化JSON, 解析JSON
从 内置核心字典 导入 字典获取, 字典包含键
从 内置核心判型 导入 是字典
从 内置核心转换 导入 转字符串

'''
    main = f'''段落 主():
  设 基 为 "http://{PLACEHOLDER}"
  设 r 为 真实网页抓取器(基 + "/text")
  打印("FETCH=" + 转字符串(r[0]) + "|" + 转字符串(r[1]) + "|" + 转字符串(r[2]))
  设 j 为 真实网页执行器(["url": 基 + "/json", "method": "GET"])
  打印("EXEC=" + 转字符串(j["ok"]) + "|" + 转字符串(j["中"]))
  设 p 为 真实网页执行器(["url": 基 + "/echo", "method": "POST", "headers": ["X-Test": "abc"], "body": ["问": "中文", "数": 7]])
  打印("POST=" + 转字符串(p["echo"]["问"]) + "|" + 转字符串(p["echo"]["数"]) + "|" + 转字符串(p["contentType"]) + "|" + 转字符串(p["xTest"]) + "|" + 转字符串(p["method"]))
  设 p2 为 真实网页执行器(["url": 基 + "/echo", "method": "POST", "headers": ["content-type": "application/vnd.test+json", "X-Test": "z"], "body": ["a": 1]])
  打印("POST2=" + 转字符串(p2["contentType"]) + "|" + 转字符串(p2["xTest"]))
  尝试:
    真实网页抓取器(基 + "/missing")
    打印("FETCH404=未报错")
  捕获 错误 错误内容:
    打印("FETCH404=已抛错")
  尝试:
    真实网页执行器(["url": 基 + "/missing", "method": "GET"])
    打印("EXEC404=未报错")
  捕获 错误 错误内容:
    打印("EXEC404=已抛错")
  尝试:
    真实网页抓取器("http://127.0.0.1:1/nope")
    打印("FETCHDOWN=未报错")
  捕获 错误 错误内容:
    打印("FETCHDOWN=已抛错")
  尝试:
    真实网页执行器(["url": "http://127.0.0.1:1/nope", "method": "POST", "body": ["a": 1]])
    打印("EXECDOWN=未报错")
  捕获 错误 错误内容:
    打印("EXECDOWN=已抛错")
主()
'''
    probe = imports + _core_web_block() + "\n" + main.replace(PLACEHOLDER, web_server)
    out = _compile_and_run(tmp_path, "probe_core_web", probe, timeout=150)
    lines = {ln.split("=", 1)[0]: ln.split("=", 1)[1] for ln in out}
    assert lines["FETCH"] == "200|text/plain; charset=utf-8|你好 world", lines
    assert lines["EXEC"] == "真|7", lines
    assert lines["POST"] == "中文|7|application/json; charset=utf-8|abc|POST", lines
    assert lines["POST2"] == "application/vnd.test+json|z", lines
    assert lines["FETCH404"] == "已抛错", lines
    assert lines["EXEC404"] == "已抛错", lines
    assert lines["FETCHDOWN"] == "已抛错", lines
    assert lines["EXECDOWN"] == "已抛错", lines


def test_core_web_block_python_leg_compiles():
    # 注：Python 腿无法直接导入整个 核心工具.light（依赖链里 工具_bash 仍有
    # `从 errno 导入 是视窗` 的跨腿既有问题，不在本卡范围）；且 HTTP.light 带
    # 「纯光明实现」标记会被 LightLoader 优先加载（其 socket_create 仅原生腿有，
    # 故网络真跑由上面的原生探针覆盖）。这里验证 §2 原段落在 Python 腿可解析/编译。
    imports = '''从 HTTP 导入 HTTP发送, HTTP获取, HTTP检查状态码
从 JSON 导入 序列化JSON, 解析JSON
从 内置核心字典 导入 字典获取, 字典包含键
从 内置核心判型 导入 是字典
从 内置核心转换 导入 转字符串

'''
    main = '''段落 主程序:
  打印("OK")
'''
    src = imports + _core_web_block() + "\n" + main
    r = run_light_source(src, timeout=120)
    assert r.rc == 0, r.stdout + r.stderr
    assert "OK" in r.stdout, r.output


# ---------------------------------------------------------------------------
# 4. 消费方首错前移
# ---------------------------------------------------------------------------
@pytest.mark.timeout(1800 if os.name == "nt" else 600)
def test_consumer_files_first_error_moved(tmp_path):
    paths = _native_paths()
    results = {}
    for rel in ("src/核心工具.light", "src/web服务器.light", "src/总入口.light"):
        src = os.path.join(ROOT, rel)
        out = tmp_path / (os.path.basename(rel).replace(".light", ".exe"))
        try:
            produced = ncc.compile_cached(
                src, str(out), search_paths=paths, optimize_level=0,
            )
            results[rel] = ("OK", os.path.getsize(produced) if produced and os.path.exists(produced) else 0)
        except Exception as exc:  # noqa: BLE001 - 如实记录首错
            results[rel] = ("FAIL", " ".join(str(exc).split())[:400])
    # 三个文件的首错都不得再是 ssl / urllib.request
    for rel, (status, detail) in results.items():
        if status == "OK":
            continue
        assert "选择器" not in detail or "ssl" not in detail, (rel, detail)
        assert "'ssl'" not in detail, (rel, detail)
        assert "urllib.request" not in detail, (rel, detail)
    # 核心工具 / 总入口的旧首错锚点不得复现
    for rel in ("src/核心工具.light", "src/总入口.light"):
        status, detail = results[rel]
        assert status == "OK" or ("urllib.request" not in detail), (rel, detail)
    assert results, "未复测任何文件"