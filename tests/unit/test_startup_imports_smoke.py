# -*- coding: utf-8 -*-
"""T-1130：新手首跑启动链路导入修复验收。

覆盖三处真实启动阻塞：
1. stdlib/信号.py 补 发送组信号（POSIX killpg / Windows 明确 RuntimeError）；
2. stdlib/外部命令.light 去除 time.sleep_ms 等宿主专属导入，改走 时间管理；
3. src/总入口.light 去除 errno.是视窗 旧导入，改走 sys.platform。

并做真实端到端冒烟：导入任务控制/总入口/工具_bash、冒烟示例、Web 服务器启动
（HTTP 200）、CLI 无密钥友好退出。所有用例不 skip/xfail。
"""
from __future__ import annotations

import importlib.util
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_RUN = _REPO / "运行.py"


def _light_merge_env():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    if not env.get("LIGHT_MERGE"):
        candidates = [
            _REPO.parent / "light-merge",
            _REPO.parents[3] / "light-merge" if len(_REPO.parents) > 3 else None,
        ]
        for c in candidates:
            if c is not None and (c / "src").is_dir():
                env["LIGHT_MERGE"] = str(c)
                break
    return env


def _run(cmd, timeout=120, extra_env=None, cwd=None):
    env = _light_merge_env()
    if extra_env:
        env.update(extra_env)
        for k, v in list(env.items()):
            if v is None:
                env.pop(k, None)
    return subprocess.run(
        cmd,
        cwd=str(cwd or _REPO),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _load_signal_py():
    path = _REPO / "stdlib" / "信号.py"
    spec = importlib.util.spec_from_file_location("_t1130_信号", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, path


def test_signal_py_has_send_group_signal_and_platform_semantics(monkeypatch):
    mod, path = _load_signal_py()
    assert path.is_file()
    assert hasattr(mod, "发送组信号"), "信号.py 缺 发送组信号"
    assert "发送组信号" in mod.__all__

    if os.name == "nt":
        with pytest.raises(RuntimeError) as ei:
            mod.发送组信号(1, 15)
        msg = str(ei.value)
        assert "killpg" in msg or "不支持" in msg or "不可用" in msg
    else:
        calls = []

        def fake_killpg(pgid, sig):
            calls.append((pgid, sig))

        monkeypatch.setattr(mod.os if hasattr(mod, "os") else os, "killpg", fake_killpg, raising=False)
        # 函数内部 `import os` 取的是 sys.modules['os']，直接 patch os.killpg 即可
        monkeypatch.setattr(os, "killpg", fake_killpg, raising=False)
        mod.发送组信号(12345, 15)
        assert calls == [(12345, 15)]

    # 错误分支在 POSIX 上也要转为明确 RuntimeError（不存在/无权限）
    if os.name != "nt":
        def raise_lookup(pgid, sig):
            raise ProcessLookupError()

        monkeypatch.setattr(os, "killpg", raise_lookup, raising=False)
        with pytest.raises(RuntimeError):
            mod.发送组信号(999999, 15)


def test_python_leg_startup_imports_and_time_facade():
    code = r'''
import sys
import 运行
运行._setup_paths()
import 任务控制
import 总入口
import 工具_bash
import 信号
import 外部命令
from 时间管理 import 睡眠毫秒, 性能计数器
assert hasattr(信号, "发送组信号")
assert "发送组信号" in getattr(信号, "__all__", [])
睡眠毫秒(1)
assert 性能计数器() >= 0
print("IMPORT_OK")
'''
    r = _run([sys.executable, "-c", code], timeout=150)
    assert r.returncode == 0, f"stdout={r.stdout}\nstderr={r.stderr}"
    assert "IMPORT_OK" in r.stdout
    assert "导入错误" not in (r.stdout + r.stderr)
    assert "Traceback" not in r.stderr


def test_external_command_module_import_and_basic_api():
    code = r'''
import 运行
运行._setup_paths()
import 外部命令
r = 外部命令.命令存在("definitely-not-a-real-command-t1130")
assert r in (True, False)
print("EXT_OK", r)
'''
    r = _run([sys.executable, "-c", code], timeout=90)
    assert r.returncode == 0, f"stdout={r.stdout}\nstderr={r.stderr}"
    assert "EXT_OK" in r.stdout
    assert "导入错误" not in (r.stdout + r.stderr)


def test_smoke_example_runs():
    r = _run([sys.executable, str(_RUN), str(_REPO / "examples" / "冒烟.light")], timeout=120)
    assert r.returncode == 0, f"stdout={r.stdout[-3000:]}\nstderr={r.stderr[-3000:]}"
    out = r.stdout + r.stderr
    assert out.strip()
    assert "导入错误" not in out
    assert "Traceback" not in out


def test_web_server_example_starts_http_200():
    env = _light_merge_env()
    with tempfile.TemporaryDirectory(prefix="_t1130_web_") as td:
        port_file = Path(td) / "port.txt"
        env.update({
            "HARNESS_WEB_MOCK": "1",
            "HARNESS_WEB_NO_OPEN": "1",
            "HARNESS_PORT_FILE": str(port_file),
        })
        proc = subprocess.Popen(
            [sys.executable, str(_RUN), str(_REPO / "examples" / "运行Web服务器.light")],
            cwd=str(_REPO),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        q: "queue.Queue[str]" = queue.Queue()

        def reader():
            try:
                for ln in proc.stdout:
                    q.put(ln)
            finally:
                q.put("")

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        lines = []
        url = None
        deadline = time.time() + 100
        try:
            while time.time() < deadline:
                try:
                    ln = q.get(timeout=0.5)
                except queue.Empty:
                    if proc.poll() is not None:
                        break
                    continue
                if ln == "":
                    break
                lines.append(ln)
                m = re.search(r"http://127\.0\.0\.1:\d+/\?token=[^\s]+", ln)
                if m:
                    url = m.group(0).rstrip("。，,;")
                    break
                if proc.poll() is not None:
                    break
            joined = "".join(lines)
            assert url, f"未等到 web 地址，exit={proc.poll()}\nLOG:\n{joined}"
            assert "导入错误" not in joined
            assert "Traceback" not in joined
            with urllib.request.urlopen(url, timeout=15) as resp:
                body = resp.read()
                assert resp.status == 200
                assert len(body) > 500
                assert b"<!DOCTYPE html>" in body[:200] or b"<html" in body[:500]
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass


def test_cli_example_without_api_key_exits_friendly():
    with tempfile.TemporaryDirectory(prefix="_t1130_cli_") as td:
        extra = {
            "HARNESS_MSG": "你好",
            "HARNESS_HOME": td,
            "HARNESS_ROOT": td,
            "DEEPSEEK_API_KEY": None,
            "HARNESS_API_KEY": None,
            "OPENAI_API_KEY": None,
        }
        r = _run([sys.executable, str(_RUN), str(_REPO / "examples" / "运行CLI.light")], timeout=120, extra_env=extra)
        out = r.stdout + r.stderr
        assert r.returncode == 0, f"stdout={r.stdout[-3000:]}\nstderr={r.stderr[-3000:]}"
        assert "API 密钥" in out or "密钥" in out
        assert "导入错误" not in out
        assert "Traceback" not in out