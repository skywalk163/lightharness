#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FDE 业务视图离线演示入口（T-1410）。

一条命令跑通整条离线链路（不连外网、不读真实 API key、不消耗真实 token）：
  1. 启动本仓 `scripts/模拟大模型.py`（只绑回环，`--port 0` 由内核选空闲端口）；
  2. 读 stdout 首行拿到 `MOCK_LLM_LISTENING http://127.0.0.1:<port>` 并 GET /healthz 确认；
  3. 以占位密钥 + 回环端点跑 `python 运行.py examples/fde_demo/business_view_demo.light`
     （真实 lightharness 代理循环 + .light 脚本，后端是模拟大模型）；
  4. 校验 .light 输出含固定标记 `DEMO_OK fde_business_view_demo`；
  5. 清理模拟大模型子进程，打印固定标记并以退出码 0 / 非 0 给出可判定结论。

用法：
    python examples/fde_demo/run_demo.py            # 完整演示
    python examples/fde_demo/run_demo.py --smoke    # 冒烟（同样流程，输出更简洁）
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MOCK = ROOT / "scripts" / "模拟大模型.py"
RUNNER = ROOT / "运行.py"
LIGHT_DEMO = HERE / "business_view_demo.light"
MOCK_MARKER = "MOCK_LLM_LISTENING"
FIXED_MARKER = "DEMO_OK fde_business_view_demo"
TOTAL_TIMEOUT_S = 38
RUNNER_TIMEOUT_S = 32
FAKE_KEY = "mock-key"  # 纯占位；模拟大模型忽略鉴权头，不是真实凭据


def _fail(msg: str) -> int:
    print(f"DEMO_FAIL fde_business_view_demo: {msg}", file=sys.stderr)
    return 1


def _read_first_line(proc, timeout_s: float = 10.0) -> str:
    q: queue.Queue = queue.Queue()

    def _reader():
        try:
            q.put(proc.stdout.readline())
        except Exception as exc:  # noqa: BLE001
            q.put(f"__ERR__ {exc}")

    th = threading.Thread(target=_reader, daemon=True)
    th.start()
    try:
        return q.get(timeout=timeout_s).strip()
    except queue.Empty:
        return ""


def _wait_healthz(base: str, timeout_s: float = 8.0) -> dict:
    deadline = time.time() + timeout_s
    last_err = ""
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=2) as resp:  # noqa: S310 - 仅回环
                data = json.loads(resp.read().decode("utf-8"))
            if data.get("ok") is True:
                return data
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
            time.sleep(0.2)
    raise RuntimeError(f"模拟大模型 /healthz 未就绪：{last_err}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FDE 业务视图离线演示（模拟大模型，不烧 token）")
    parser.add_argument("--smoke", action="store_true", help="冒烟模式（输出更简洁）")
    args = parser.parse_args(argv)
    started = time.time()

    if not MOCK.is_file():
        return _fail(f"缺模拟大模型：{MOCK}")
    if not RUNNER.is_file():
        return _fail(f"缺运行器：{RUNNER}")
    if not LIGHT_DEMO.is_file():
        return _fail(f"缺演示脚本：{LIGHT_DEMO}")

    mock_proc = subprocess.Popen(
        [sys.executable, "-u", str(MOCK), "--port", "0"],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    try:
        line = _read_first_line(mock_proc)
        if MOCK_MARKER not in line:
            return _fail(f"模拟大模型未输出监听地址：{line!r}")
        url_idx = line.find("http://")
        if url_idx < 0:
            return _fail(f"模拟大模型监听行不含 http 地址：{line!r}")
        base = line[url_idx:].split()[0].rstrip("/")
        if not (base.startswith("http://127.0.0.1:") or base.startswith("http://localhost:")):
            return _fail(f"模拟大模型未绑定回环地址：{base}")

        health = _wait_healthz(base)
        models = health.get("models") or []
        if "mock-chat" not in models:
            return _fail(f"模拟大模型缺 mock-chat（models={models!r}）")

        if not args.smoke:
            print(f"[fde_demo] 模拟大模型已就绪：{base}（models={','.join(models)}）")

        env = dict(os.environ)
        # 覆盖真实凭据变量：占位 key，仅回环端点
        env.update({
            "DEEPSEEK_API_KEY": FAKE_KEY,
            "HARNESS_API_KEY": FAKE_KEY,
            "OPENAI_API_KEY": FAKE_KEY,
            "HARNESS_ENDPOINT": base + "/chat/completions",
            "HARNESS_MODEL": "mock-chat",
            "PYTHONIOENCODING": "utf-8",
        })
        try:
            proc = subprocess.run(
                [sys.executable, str(RUNNER), str(LIGHT_DEMO)],
                cwd=str(ROOT), env=env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=RUNNER_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            return _fail(f"运行.py 超时（>{RUNNER_TIMEOUT_S}s）")

        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if proc.returncode != 0:
            tail = "\n".join(out.strip().splitlines()[-8:])
            return _fail(f"运行.py 退出码 {proc.returncode}；输出尾部：\n{tail}")
        if FIXED_MARKER not in out:
            tail = "\n".join(out.strip().splitlines()[-8:])
            return _fail(f"运行.py 输出未含固定标记 {FIXED_MARKER!r}；输出尾部：\n{tail}")

        if not args.smoke:
            for row in out.splitlines():
                if row.startswith("发送消息:") or row.startswith("轮次结束:"):
                    print(f"[fde_demo] {row}")
            print(f"[fde_demo] 离线链路完成：模拟大模型（{base}）→ 运行.py → "
                  f"business_view_demo.light，用时 {time.time() - started:.1f}s")
        print("模拟大模型：本机回环，离线确定性回复，不消耗真实 token")
        print(FIXED_MARKER)
        return 0
    except Exception as exc:  # noqa: BLE001
        return _fail(str(exc))
    finally:
        try:
            if mock_proc.poll() is None:
                mock_proc.terminate()
                try:
                    mock_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    mock_proc.kill()
                    mock_proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    sys.exit(main())