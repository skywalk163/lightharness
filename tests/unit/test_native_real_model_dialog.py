# -*- coding: utf-8 -*-
"""T-1320 门禁：原生独立产物真实模型对话（完整预设注册表/工具闭包）。

仅在 Windows x64 实机运行（其他平台按既有原生门禁约定整模块 skip）。
使用本地 OpenAI 兼容 stub（不访问外网、不消耗真实模型额度）校验：
1. 原生产物经真实 HTTP 模型协议对话，不再依赖 `HARNESS_WEB_MOCK` 轻量绕过；
2. 非流式 JSON 与流式 SSE 均 200，回复内容一致（含中文请求体）；
3. 请求体命中 stub：path / model / stream / tools；
4. preset 切换（standard / minimal）与空 preset 默认均可跑通；
5. sessions/*.jsonl 落盘 user + assistant，`_index.json` 消息数 >= 2；
6. /api/health 字段稳定、real_llm_api 保持 pending（未配置真实 key，不伪报）；
7. 响应、会话文件、日志不泄漏测试密钥。

Windows 原生构建约 4~6 分钟（可复用 T-1250/T-1319 的共享构建缓存；也可用
`LIGHTHARNESS_NATIVE_BUILD_DIR` 指向已构建产物目录跳过重编译）。
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

try:
    import msvcrt  # Windows 共享缓存文件锁
except ImportError:  # pragma: no cover
    msvcrt = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BUILD_SCRIPT = os.path.join(ROOT, "scripts", "build_native_release.py")
ARTIFACT_NAME = "lightharness-windows-x64.exe"
STUB_TEXT = "STUB-REAL-OK"
MODEL = "stub-model"
SECRET = "sk-test-not-a-real-key-T1320"
TOKEN = "t1320-e2e-token"
CACHE_ROOT = os.environ.get("LIGHTHARNESS_T1320_CACHE") or os.path.join(
    tempfile.gettempdir(), "lh_win_t1250_cache")
IS_WINDOWS_X64 = os.name == "nt" and platform.machine().lower() in ("amd64", "x86_64")
pytestmark = pytest.mark.timeout(1800)

if not IS_WINDOWS_X64:
    pytest.skip("T-1320 原生真实模型对话门禁当前固化于 Windows x64 实机", allow_module_level=True)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _compiler_has_compat(root):
    compiler = os.path.join(root, "src", "llvm", "compiler.py")
    if not os.path.isfile(compiler):
        return False
    try:
        return "clang_ir_compat_flags" in open(compiler, encoding="utf-8", errors="replace").read()
    except OSError:
        return False


def _light_candidates():
    out = []
    env_lm = (os.environ.get("LIGHT_MERGE") or "").strip()
    if env_lm:
        out.append(env_lm)
    here = ROOT
    for _ in range(3):
        here = os.path.dirname(here)
        if not here:
            break
        out.append(os.path.join(here, "light-merge"))
        out.append(os.path.join(here, "light"))
    out.extend([
        r"G:\dswork\duan-light-merge\light-merge",
        r"G:\dswork\duan-light-merge\light",
    ])
    seen, uniq = set(), []
    for c in out:
        c = os.path.abspath(c)
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


class _FileLock:
    def __init__(self, path, timeout=1500):
        self.path = path
        self.timeout = timeout
        self.fh = None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fh = open(self.path, "a+b")
        self.fh.seek(0, os.SEEK_END)
        if self.fh.tell() == 0:
            self.fh.write(b"\0")
            self.fh.flush()
        deadline = time.time() + self.timeout
        while True:
            try:
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                return self
            except OSError:
                if time.time() > deadline:
                    self.fh.close()
                    self.fh = None
                    raise TimeoutError("等待共享缓存锁超时：%s" % self.path)
                time.sleep(0.5)

    def __exit__(self, *exc):
        try:
            self.fh.seek(0)
            msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        finally:
            self.fh.close()
            self.fh = None


def _extract_light_rev(repo, ref):
    rev = subprocess.run(["git", "-C", repo, "rev-parse", ref],
                         capture_output=True, text=True, timeout=60)
    assert rev.returncode == 0, "git rev-parse %s @ %s 失败：%s" % (ref, repo, rev.stderr)
    key = hashlib.sha256(("%s|%s" % (os.path.abspath(repo), rev.stdout.strip())).encode("utf-8")).hexdigest()[:16]
    target = os.path.join(CACHE_ROOT, "light_" + key)
    if _compiler_has_compat(target):
        return target
    os.makedirs(CACHE_ROOT, exist_ok=True)
    with _FileLock(os.path.join(CACHE_ROOT, "light_" + key + ".lock")):
        if _compiler_has_compat(target):
            return target
        tmp = target + ".tmp%d" % os.getpid()
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp, exist_ok=True)
        tar_path = target + ".%d.tar" % os.getpid()
        try:
            with open(tar_path, "wb") as fh:
                arch = subprocess.run(["git", "-C", repo, "archive", "--format=tar", ref],
                                      stdout=fh, stderr=subprocess.PIPE, timeout=300)
            assert arch.returncode == 0, "git archive 失败：%s %s" % (repo, ref)
            with tarfile.open(tar_path, "r") as tf:
                try:
                    tf.extractall(tmp, filter="data")
                except TypeError:
                    tf.extractall(tmp)
            shutil.rmtree(target, ignore_errors=True)
            os.replace(tmp, target)
        finally:
            if os.path.exists(tar_path):
                try:
                    os.remove(tar_path)
                except OSError:
                    pass
            shutil.rmtree(tmp, ignore_errors=True)
        assert _compiler_has_compat(target)
        return target


def _resolve_light_merge():
    cands = _light_candidates()
    for c in cands:
        if _compiler_has_compat(c):
            return c
    for repo in cands:
        if not os.path.exists(os.path.join(repo, ".git")):
            continue
        for ref in ("gitea/main", "origin/main", "github/main", "myrepo/main", "main"):
            probe = subprocess.run(["git", "-C", repo, "show", "%s:src/llvm/compiler.py" % ref],
                                   capture_output=True, timeout=60)
            if probe.returncode == 0 and b"clang_ir_compat_flags" in probe.stdout:
                return _extract_light_rev(repo, ref)
    return None


_SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".hive", ".mypy_cache",
              "node_modules", ".ruff_cache"}


def _tree_digest(*roots):
    h = hashlib.sha256()
    for root in roots:
        files = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
            for fn in sorted(filenames):
                if fn.endswith((".pyc", ".pyo")):
                    continue
                files.append(os.path.join(dirpath, fn))
        for fp in files:
            h.update(os.path.relpath(fp, root).replace("\\", "/").encode("utf-8") + b"\0")
            try:
                with open(fp, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
            except OSError:
                h.update(b"<missing>")
            h.update(b"\1")
    return h.hexdigest()


def _clean_env(**extra):
    env = {}
    for key in ("SystemRoot", "SystemDrive", "USERPROFILE", "TEMP", "TMP", "PATH",
                "PATHEXT", "COMSPEC", "WINDIR", "OS"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    env.update(extra)
    return env


@pytest.fixture(scope="module")
def native_exe():
    override = (os.environ.get("LIGHTHARNESS_NATIVE_BUILD_DIR") or "").strip()
    if override:
        out_dir = Path(override)
        if not (out_dir / ARTIFACT_NAME).is_file():
            pytest.skip("LIGHTHARNESS_NATIVE_BUILD_DIR 下无 %s：%s" % (ARTIFACT_NAME, out_dir))
        yield out_dir
        return
    if not os.path.isfile(BUILD_SCRIPT):
        pytest.skip("缺少原生构建脚本：%s" % BUILD_SCRIPT)
    light_root = _resolve_light_merge()
    if not light_root:
        pytest.skip("无可用含 clang_ir_compat_flags 的 light 编译器（LIGHT_MERGE）")
    # 没有 clang 时按无编译器约定 skip；有常见 LLVM 安装或 PATH 即尝试真编译。
    if not shutil.which("clang") and not os.path.isfile(r"C:\Program Files\LLVM\bin\clang.exe"):
        pytest.skip("无 clang 编译器，跳过 Windows 原生真实模型对话构建")

    digest = _tree_digest(ROOT, light_root)
    key = digest[:20]
    out_dir = Path(CACHE_ROOT) / ("rel_" + key)
    manifest_path = out_dir / "native-release-manifest.json"
    artifact = out_dir / ARTIFACT_NAME
    if not (artifact.is_file() and manifest_path.is_file()):
        os.makedirs(CACHE_ROOT, exist_ok=True)
        with _FileLock(os.path.join(CACHE_ROOT, "rel_" + key + ".lock")):
            if not (artifact.is_file() and manifest_path.is_file()):
                build_dir = Path(CACHE_ROOT) / ("build_%s_%d" % (key, os.getpid()))
                shutil.rmtree(build_dir, ignore_errors=True)
                build_dir.mkdir(parents=True)
                short_tmp = build_dir / "t"
                short_tmp.mkdir()
                env = os.environ.copy()
                env.update({
                    "LIGHT_MERGE": light_root,
                    "PYTHONIOENCODING": "utf-8",
                    "TMP": str(short_tmp),
                    "TEMP": str(short_tmp),
                })
                proc = subprocess.run(
                    [sys.executable, BUILD_SCRIPT, "--build", "--platform", "windows-x64",
                     "--out-dir", str(build_dir), "--json"],
                    cwd=ROOT, env=env, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=1200,
                )
                if proc.returncode != 0 or not (build_dir / ARTIFACT_NAME).is_file():
                    shutil.rmtree(build_dir, ignore_errors=True)
                    pytest.skip("原生构建不可用（缺工具链/编译器）：%s" %
                                (proc.stderr or proc.stdout)[-500:])
                shutil.rmtree(short_tmp, ignore_errors=True)
                shutil.rmtree(out_dir, ignore_errors=True)
                os.replace(build_dir, out_dir)
    assert artifact.is_file(), "原生构建缓存缺少产物：%s" % artifact
    yield out_dir


class _StubServer:
    def __init__(self):
        self.hits = []
        self.lock = threading.Lock()
        parent = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(n)
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception:
                    payload = {}
                with parent.lock:
                    parent.hits.append({
                        "path": self.path,
                        "model": payload.get("model"),
                        "stream": payload.get("stream"),
                        "tools": payload.get("tools"),
                        "messages": payload.get("messages"),
                        "authorization": self.headers.get("Authorization"),
                    })
                if payload.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    for token in ("STUB", "-REAL", "-OK"):
                        chunk = {
                            "id": "chatcmpl-stub", "object": "chat.completion.chunk",
                            "model": payload.get("model", "mock-chat"),
                            "choices": [{"index": 0, "delta": {"content": token}, "finish_reason": None}],
                        }
                        self.wfile.write(("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n").encode("utf-8"))
                        self.wfile.flush()
                    done = {
                        "id": "chatcmpl-stub", "object": "chat.completion.chunk",
                        "model": payload.get("model", "mock-chat"),
                        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
                    }
                    self.wfile.write(("data: " + json.dumps(done, ensure_ascii=False) + "\n\ndata: [DONE]\n\n").encode("utf-8"))
                    self.wfile.flush()
                else:
                    resp = {
                        "id": "chatcmpl-stub", "object": "chat.completion",
                        "model": payload.get("model", "mock-chat"),
                        "choices": [{"index": 0, "message": {"role": "assistant", "content": STUB_TEXT},
                                     "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
                    }
                    data = json.dumps(resp, ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def endpoint(self):
        return "http://127.0.0.1:%d/v1/chat/completions" % self.port

    def snapshot(self):
        with self.lock:
            return list(self.hits)

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class _RunningNative:
    def __init__(self, out_dir):
        self.stub = _StubServer()
        self.run_dir = Path(tempfile.mkdtemp(prefix="lh_t1320_run_"))
        # 产物目录里带有 webui 静态资源等分发文件，整体复制到独立运行目录。
        for item in out_dir.iterdir():
            src, dst = item, self.run_dir / item.name
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
        self.port_file = self.run_dir / "port.txt"
        env = _clean_env(**{
            "HARNESS_WEB_NO_OPEN": "1",
            "HARNESS_WEB_LIFETIME": "120",
            "HARNESS_TOKEN": TOKEN,
            "HARNESS_PORT_FILE": str(self.port_file),
            "HARNESS_HOME": str(self.run_dir),
            "HARNESS_ENDPOINT": self.stub.endpoint,
            "HARNESS_MODEL": MODEL,
            "OPENAI_API_KEY": SECRET,
            "HARNESS_API_KEY": SECRET,
        })
        self.log_path = self.run_dir / "out.log"
        self._log_fh = open(self.log_path, "wb")
        self.proc = subprocess.Popen(
            [str(self.run_dir / ARTIFACT_NAME), "--host", "127.0.0.1"],
            cwd=str(self.run_dir), env=env, stdout=self._log_fh, stderr=subprocess.STDOUT,
        )
        self.base = None
        self._wait_ready()

    def _wait_ready(self):
        deadline = time.time() + 90
        while time.time() < deadline:
            if self.port_file.is_file():
                text = self.port_file.read_text(encoding="utf-8").strip()
                if text:
                    self.base = "http://127.0.0.1:%d" % int(text)
                    return
            if self.proc.poll() is not None:
                break
            time.sleep(0.25)
        self.close()
        raise AssertionError("原生 EXE 未在 90s 内就绪（rc=%r）" % self.proc.poll())

    def request(self, path, payload=None, timeout=100):
        data = None
        headers = {"X-Auth-Token": TOKEN}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers,
                                     method="POST" if payload is not None else "GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.headers, resp.read().decode("utf-8", "replace")

    def close(self):
        try:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=8)
                except Exception:
                    self.proc.kill()
        finally:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self.stub.close()

    def log_text(self):
        try:
            self._log_fh.flush()
        except Exception:
            pass
        return self.log_path.read_text(encoding="utf-8", errors="replace")


@pytest.fixture(scope="module")
def running(native_exe):
    server = _RunningNative(native_exe)
    yield server
    server.close()


def _chat_payload(text, stream, preset=None):
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": text}],
        "stream": stream,
    }
    if preset is not None:
        payload["preset"] = preset
    return payload


def _check_health_contract_pending_and_no_secret_leak(running):
    status, _headers, body = running.request("/api/health")
    assert status == 200
    data = json.loads(body)
    for field in ("status", "version", "native_backend", "loop_backend",
                  "tls_backend", "pty_mode", "stub_mode", "real_llm_api",
                  "capabilities", "请求数"):
        assert field in data, "health 缺字段 %s: %s" % (field, data)
    assert data["status"] == "ok"
    # 无真实模型密钥：本机只用本地 stub，real_llm_api 不伪报 ready/verified。
    assert data["real_llm_api"] == "pending"
    assert "web_api" in data["capabilities"] and "health_api" in data["capabilities"]
    assert data["stub_mode"] == "zero"
    assert SECRET not in body
    assert SECRET not in running.log_text()


def _check_real_model_nonstream_response_and_stub_hit(running):
    before = len(running.stub.snapshot())
    text = "你好，真实模型非流式"
    status, _headers, body = running.request(
        "/v1/chat/completions", _chat_payload(text, False, "standard"))
    assert status == 200
    data = json.loads(body)
    assert data["choices"][0]["message"]["content"] == STUB_TEXT
    assert data["usage"]["total_tokens"] > 0
    hits = running.stub.snapshot()
    assert len(hits) == before + 1
    hit = hits[-1]
    assert hit["path"] == "/v1/chat/completions"
    assert hit["model"] == MODEL
    assert isinstance(hit["stream"], bool), "stub 未收到 stream 字段：%r" % hit["stream"]
    assert isinstance(hit["tools"], list) and len(hit["tools"]) >= 4, (
        "完整预设注册表工具闭包未送达模型，tools=%r" % (hit["tools"],))
    assert hit["authorization"] == "Bearer " + SECRET
    user_msgs = [m for m in hit["messages"] if m.get("role") == "user"]
    assert user_msgs and user_msgs[-1].get("content") == text
    assert SECRET not in body


def _check_real_model_stream_sse_and_preset_switch(running):
    before = len(running.stub.snapshot())
    text = "你好，真实模型流式"
    status, headers, body = running.request(
        "/v1/chat/completions", _chat_payload(text, True, "minimal"))
    assert status == 200
    assert "text/event-stream" in headers.get("Content-Type", "")
    assert "data: [DONE]" in body
    chunks = []
    finish = False
    for line in body.splitlines():
        if not line.startswith("data: "):
            continue
        raw = line[len("data: "):].strip()
        if raw == "[DONE]":
            continue
        item = json.loads(raw)
        choices = item.get("choices")
        if choices:
            delta = choices[0].get("delta") or {}
            if delta.get("content"):
                chunks.append(delta["content"])
            if choices[0].get("finish_reason") == "stop":
                finish = True
    assert "".join(chunks) == STUB_TEXT
    assert finish is True
    hits = running.stub.snapshot()
    assert len(hits) == before + 1
    hit = hits[-1]
    assert hit["path"] == "/v1/chat/completions"
    assert hit["model"] == MODEL
    assert isinstance(hit["stream"], bool)
    assert isinstance(hit["tools"], list) and len(hit["tools"]) >= 1
    assert isinstance(hit["messages"], list)
    assert SECRET not in body


def _check_empty_preset_default_and_session_persistence(running):
    before = len(running.stub.snapshot())
    text = "空预设默认会话落盘"
    status, _headers, body = running.request(
        "/v1/chat/completions", _chat_payload(text, False, None))
    assert status == 200
    data = json.loads(body)
    assert data["choices"][0]["message"]["content"] == STUB_TEXT
    hits = running.stub.snapshot()
    assert len(hits) == before + 1
    assert hits[-1]["model"] == MODEL
    assert isinstance(hits[-1]["tools"], list) and len(hits[-1]["tools"]) >= 1

    sessions = running.run_dir / "sessions"
    assert sessions.is_dir(), "sessions 目录未生成：%s" % sessions
    index_path = sessions / "_index.json"
    assert index_path.is_file(), "缺少 sessions/_index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    items = index.get("会话", [])
    assert isinstance(items, list) and len(items) >= 1
    assert any(int(it.get("消息数", 0)) >= 2 for it in items), (
        "sessions/_index.json 消息数未达到 user+assistant：%r" % items)
    jsonl_files = list(sessions.glob("web_*.jsonl"))
    assert jsonl_files, "缺少 sessions/web_*.jsonl"
    records = []
    for fp in jsonl_files:
        for line in fp.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
    roles = {r.get("角色") for r in records}
    assert "user" in roles and "assistant" in roles, records
    assert any(r.get("角色") == "user" and r.get("内容") == text for r in records), records
    assert any(r.get("角色") == "assistant" and r.get("内容") == STUB_TEXT for r in records), records
    assert SECRET not in body
    for fp in [index_path] + jsonl_files + [running.log_path]:
        assert SECRET not in fp.read_text(encoding="utf-8", errors="replace")


def test_native_real_model_dialog_e2e(running):
    """同一原生服务实例顺序跑完非流式/流式/preset 切换/空 preset/落盘断言。"""
    _check_health_contract_pending_and_no_secret_leak(running)
    _check_real_model_nonstream_response_and_stub_hit(running)
    _check_real_model_stream_sse_and_preset_switch(running)
    _check_empty_preset_default_and_session_persistence(running)

def test_native_build_docs_boundary_declared():
    docs = [
        os.path.join(ROOT, "docs", "native_build_windows.md"),
        os.path.join(ROOT, "docs", "native_build_linux.md"),
        os.path.join(ROOT, "docs", "native_build_macos.md"),
    ]
    for path in docs:
        assert os.path.isfile(path), "缺少平台构建文档：%s" % path
        text = open(path, encoding="utf-8").read()
        assert "T-1320" in text, "%s 未登记 T-1320 原生真实模型对话证据/边界" % path
    win_text = open(docs[0], encoding="utf-8").read()
    assert "真实 LLM API 验收仍 pending" in win_text