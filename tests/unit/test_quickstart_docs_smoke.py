# -*- coding: utf-8 -*-
"""T-1132：新手指南 + 示例全链路验收。

- 手册（README.md / docs/快速开始.md）引用的所有 `python 运行.py examples/*.light`
  示例文件必须真实存在；
- `examples/你好.light` 无密钥：明确中文指引、退出码 0、无导入/语法/Traceback；
- `examples/你好.light` 离线 mock 端到端：本地 OpenAI 兼容 SSE 服务收到请求，
  示例正常完成一轮并输出 `轮次结束: completed`；
- `examples/冒烟.light` / 无密钥 `examples/运行CLI.light` 新手入口冒烟。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "运行.py"


def _base_env(extra=None, clear=()):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    if os.name == "nt" and not env.get("LIGHT_MERGE"):
        parent = ROOT.parent
        candidates = [
            parent / "light-merge",
            parent / "light",
            parent.parent / "light-merge" if parent.parent else None,
        ]
        for c in candidates:
            if c is not None and (c / "src").is_dir():
                env["LIGHT_MERGE"] = str(c)
                break
    for k in clear:
        env.pop(k, None)
    if extra:
        for k, v in extra.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = str(v)
    return env


def _run_example(rel_or_abs, cwd, env_extra=None, clear_keys=True, timeout=150, msg=None):
    extra = dict(env_extra or {})
    if msg is not None:
        extra["HARNESS_MSG"] = msg
    clear = ()
    if clear_keys:
        clear = ("DEEPSEEK_API_KEY", "HARNESS_API_KEY", "OPENAI_API_KEY")
    env = _base_env(extra, clear=clear)
    path = Path(rel_or_abs)
    if not path.is_absolute():
        path = ROOT / path
    return subprocess.run(
        [sys.executable, str(RUN), str(path)],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def test_docs_referenced_examples_exist_and_hello_matches_doc():
    docs = {
        "README.md": ROOT / "README.md",
        "docs/快速开始.md": ROOT / "docs" / "快速开始.md",
    }
    refs = set()
    for name, p in docs.items():
        text = p.read_text(encoding="utf-8")
        for m in re.finditer(r"python\s+运行\.py\s+([^\s`\"'）)]*examples[/\\][^\s`\"'）)]+\.light)", text):
            rel = m.group(1).replace("\\", "/").strip("'\"")
            refs.add(rel)
    required = {
        "examples/冒烟.light",
        "examples/运行CLI.light",
        "examples/运行Web服务器.light",
        "examples/你好.light",
    }
    assert required <= refs, f"手册缺少示例引用: {sorted(required - refs)}"
    missing = [r for r in sorted(refs) if not (ROOT / r).is_file()]
    assert not missing, f"手册引用了不存在的示例: {missing}"
    assert (ROOT / "examples" / "你好.light").is_file()
    quick = (ROOT / "docs" / "快速开始.md").read_text(encoding="utf-8")
    assert "examples/你好.light" in quick
    assert "新建 代理循环(会话对象, 客户端对象, 注册表, {})" in quick
    assert "HARNESS_ENDPOINT" in quick
    assert "HARNESS_MODEL" in quick
    assert "Linux / macOS / FreeBSD" in quick


def test_hello_example_without_api_key_is_friendly(tmp_path):
    env_extra = {
        "HARNESS_HOME": tmp_path / "home",
        "HARNESS_ROOT": tmp_path / "root",
    }
    (tmp_path / "home").mkdir()
    (tmp_path / "root").mkdir()
    r = _run_example("examples/你好.light", tmp_path, env_extra=env_extra, clear_keys=True, timeout=150)
    out = r.stdout + r.stderr
    assert r.returncode == 0, f"rc={r.returncode}\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}"
    assert "API 密钥" in out
    assert "DEEPSEEK_API_KEY" in out
    for bad in ("导入错误", "Traceback", "SyntaxError", "NameError", "TypeError"):
        assert bad not in out, f"无密钥路径出现 {bad}:\n{out}"


def test_hello_example_mock_sse_end_to_end(tmp_path):
    records = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(n)
            body = None
            try:
                body = json.loads(raw.decode("utf-8", "replace"))
            except Exception:
                body = None
            records.append({
                "path": self.path,
                "body": body,
                "auth": self.headers.get("Authorization", ""),
            })
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()

            def emit(obj):
                self.wfile.write(("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode("utf-8"))
                self.wfile.flush()

            emit({"choices": [{"index": 0, "delta": {"role": "assistant", "content": "光明是一门面向中文用户的编程语言。"}, "finish_reason": None}]})
            emit({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
            emit({"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 8, "total_tokens": 19}})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    port = srv.server_address[1]
    try:
        home = tmp_path / "home"
        root = tmp_path / "root"
        home.mkdir()
        root.mkdir()
        env_extra = {
            "DEEPSEEK_API_KEY": "sk-test-t1132",
            "HARNESS_ENDPOINT": f"http://127.0.0.1:{port}/chat/completions",
            "HARNESS_MODEL": "mock-model",
            "HARNESS_HOME": home,
            "HARNESS_ROOT": root,
        }
        r = _run_example("examples/你好.light", tmp_path, env_extra=env_extra, clear_keys=False, timeout=150)
        out = r.stdout + r.stderr
        assert r.returncode == 0, f"rc={r.returncode}\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}"
        assert "轮次结束: completed" in out, f"未得到 completed 轮次:\n{out}"
        for bad in ("导入错误", "Traceback", "SyntaxError"):
            assert bad not in out, f"端到端输出出现 {bad}:\n{out}"
        assert records, "mock 服务未收到请求"
        first = records[0]
        assert first["path"].startswith("/chat/completions"), first
        assert first["auth"] == "Bearer sk-test-t1132", first
        body = first["body"] or {}
        assert body.get("model") == "mock-model", body
        assert body.get("stream") is True, body
        msgs = body.get("messages") or []
        assert any("用一句话介绍光明语言" in str(m.get("content", "")) for m in msgs if isinstance(m, dict)), msgs
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)


def test_smoke_example_runs_without_api_key(tmp_path):
    home = tmp_path / "home"
    root = tmp_path / "root"
    home.mkdir()
    root.mkdir()
    env_extra = {"HARNESS_HOME": home, "HARNESS_ROOT": root}
    r = _run_example("examples/冒烟.light", tmp_path, env_extra=env_extra, clear_keys=True, timeout=120)
    out = r.stdout + r.stderr
    assert r.returncode == 0, f"rc={r.returncode}\n{out}"
    assert "自包含 stdlib 冒烟测试通过" in out, out
    for bad in ("导入错误", "Traceback", "SyntaxError"):
        assert bad not in out, f"冒烟示例出现 {bad}:\n{out}"


def test_cli_example_without_api_key_is_friendly(tmp_path):
    home = tmp_path / "home"
    root = tmp_path / "root"
    home.mkdir()
    root.mkdir()
    env_extra = {"HARNESS_HOME": home, "HARNESS_ROOT": root}
    r = _run_example("examples/运行CLI.light", tmp_path, env_extra=env_extra, clear_keys=True, timeout=150, msg="你好")
    out = r.stdout + r.stderr
    assert r.returncode == 0, f"rc={r.returncode}\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}"
    assert "API 密钥" in out or "密钥" in out, out
    for bad in ("导入错误", "Traceback", "SyntaxError", "NameError", "TypeError"):
        assert bad not in out, f"CLI 无密钥路径出现 {bad}:\n{out}"