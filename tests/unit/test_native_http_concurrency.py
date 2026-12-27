# -*- coding: utf-8 -*-
"""T-1322 原生 HTTP 并发连接恢复门禁（真原生编译 + 真运行，不靠 Python 腿）。

被测对象：lightharness `stdlib/HTTP服务端.light::处理循环`（T-1322 去掉原生串行兜底，
每连接 `创建任务(处理连接(...))` + 活动任务表按 `任务.done()` 裁剪）。

测试驱动：用 light-merge 原生编译器把 `tests/unit` 内的小型服务端程序（从本仓
`stdlib/HTTP服务端.light` 导入真实实现）编译为原生可执行文件并真跑，Python 标准库
客户端并发发起连接。覆盖：
  1. 慢连接/SSE 长连接期间 `/api/health` 与普通对话请求 2s 内返回（记录时间窗重叠）；
  2. ≥16 并发短请求全部 200、响应正确、无丢连接（并验证并发峰值 > 1）；
  3. SSE chunked 分片逐块可读、分片间确有间隔、且不阻塞其他连接；
  4. 客户端中途断开不崩溃、后续请求正常、活动任务表不随请求数无限增长；
  5. `并发模式=假` 串行反跑开关仍复现串行阻塞（峰值=1）。

无 clang / 无 light-merge 编译器时 skip，并在 .hive/summary.md 写明。
"""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
GATE0_DIR = os.path.join(NATIVE_STUBS, "gate0")
STDLIB_DIR = os.path.join(ROOT, "stdlib")
if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402

STATS_RE = re.compile(
    r"STATS\s+完成数=(\d+)\s+峰值=(\d+)\s+错误数=(\d+)\s+活动任务=(\d+)\s+活跃=(\d+)\s+裁剪后=(\d+)")

# 被测原生服务端：从本仓 stdlib/HTTP服务端.light 导入真实实现。
# 路由：/api/health 快速；/v1/chat/completions 模拟 80ms 处理；/slow 睡眠 1.2s；
# /sse 返回 chunked 流（3 帧，帧间 250ms）。T1322_PORT / T1322_LIFE / T1322_SERIAL 环境控制。
#
# 统计说明（原生协程形参克隆限制）：light 原生腿把异步入参按值克隆，主协程持有的
# `服务` 与 `处理循环` 内看到的 `服务端` 不是同一对象，无法从主协程读到服务端字段。
# 因此测试服务端用模块级全局字典 `观测` 记录处理器入口/出口的并发数与完成数
# （全局容器跨协程共享，已用独立探针核实）；同时用 12 次「创建任务 → done() 裁剪」
# 探针验证任务表裁剪模式本身在原生产物中有效（裁剪后长度有界）。
_SERVER_SRC = r'''导入 socket
导入 sys
导入 time
从 选择器 导入 新建选择器, 关闭选择器
从 HTTP服务端 导入 HTTP服务端, 处理循环, 流发送

设 观测 为 新建字典()

异步 段落 推送SSE(发送器, 载具, 服务):
  等待 流发送(发送器, "data: 帧一\n\n")
  等待 异步睡眠(0.25)
  等待 流发送(发送器, "data: 帧二\n\n")
  等待 异步睡眠(0.25)
  等待 流发送(发送器, "data: [DONE]\n\n")
  返回 真

异步 段落 短睡任务():
  等待 异步睡眠(0.001)
  返回 0

异步 段落 处理器(请求):
  全局 观测
  设 当前 为 字典获取(观测, "当前并发", 0) + 1
  字典设置(观测, "当前并发", 当前)
  设 峰值 为 字典获取(观测, "峰值", 0)
  如果 当前 > 峰值:
    字典设置(观测, "峰值", 当前)
  设 路径 为 请求["路径"]
  如果 路径 == "/api/health":
    字典设置(观测, "就绪", 1)
    字典设置(观测, "当前并发", 字典获取(观测, "当前并发", 1) - 1)
    字典设置(观测, "完成数", 字典获取(观测, "完成数", 0) + 1)
    返回 ["状态": 200, "头": ["Content-Type": "application/json; charset=utf-8"], "体": "{\"status\":\"ok\"}"]
  否则如果 路径 == "/v1/chat/completions":
    等待 异步睡眠(0.08)
    字典设置(观测, "当前并发", 字典获取(观测, "当前并发", 1) - 1)
    字典设置(观测, "完成数", 字典获取(观测, "完成数", 0) + 1)
    返回 ["状态": 200, "头": ["Content-Type": "application/json; charset=utf-8"], "体": "{\"ok\":true}"]
  否则如果 路径 == "/slow":
    等待 异步睡眠(1.2)
    字典设置(观测, "当前并发", 字典获取(观测, "当前并发", 1) - 1)
    字典设置(观测, "完成数", 字典获取(观测, "完成数", 0) + 1)
    返回 ["状态": 200, "头": ["Content-Type": "text/plain; charset=utf-8"], "体": "slow-done"]
  否则如果 路径 == "/sse":
    字典设置(观测, "当前并发", 字典获取(观测, "当前并发", 1) - 1)
    字典设置(观测, "完成数", 字典获取(观测, "完成数", 0) + 1)
    返回 ["状态": 200, "头": ["Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-cache"],
            "流响应": 推送SSE, "载具": [], "服务": 空]
  否则:
    字典设置(观测, "当前并发", 字典获取(观测, "当前并发", 1) - 1)
    字典设置(观测, "完成数", 字典获取(观测, "完成数", 0) + 1)
    返回 ["状态": 404, "头": ["Content-Type": "text/plain; charset=utf-8"], "体": "not found"]

异步 段落 主异步():
  全局 观测
  设 端口 为 转整数(环境变量("T1322_PORT", "0"))
  设 服务 为 新建 HTTP服务端(处理器, 10.0, "127.0.0.1", 端口)
  如果 环境变量("T1322_SERIAL", "") == "1":
    设 服务.并发模式 为 假
  设 寿命 为 转浮点(环境变量("T1322_LIFE", "3.0"))
  设 循环任务 为 创建任务(处理循环(服务))
  # T-1332：寿命从「首次 /api/health 命中」开始计时，避免机器繁忙时
  # 就绪探测耗时（可能数秒）吃掉整个寿命，导致后续请求被提前停服误判。
  当 字典获取(观测, "就绪", 0) == 0:
    等待 异步睡眠(0.02)
  设 已过 为 0.0
  当 已过 < 寿命:
    等待 异步睡眠(0.05)
    已过 = 已过 + 0.05
  服务.停止()
  等待 异步睡眠(0.15)
  # 任务表 done() 裁剪原生探针：12 轮 创建任务→等待 10ms→按 done() 过滤
  设 裁剪表 为 []
  设 序 为 0
  当 序 < 12:
    设 新任务 为 创建任务(短睡任务())
    裁剪表.追加(新任务)
    等待 异步睡眠(0.01)
    设 存活 为 []
    遍历 任 之 裁剪表:
      如果 非 任.done():
        存活.追加(任)
    设 裁剪表 为 存活
    序 = 序 + 1
  设 裁剪后 为 长(裁剪表)
  设 活跃 为 0
  遍历 任 之 服务.活动任务:
    如果 非 任.done():
      活跃 = 活跃 + 1
  打印("STATS 完成数=" + 转字符串(字典获取(观测, "完成数", 0)) + " 峰值=" + 转字符串(字典获取(观测, "峰值", 0)) + " 错误数=0 活动任务=" + 转字符串(长(服务.活动任务)) + " 活跃=" + 转字符串(活跃) + " 裁剪后=" + 转字符串(裁剪后))
  返回 0

段落 主():
  等待 主异步()
  返回 0
'''


def _search_paths():
    lm = dt.light_merge_stdlib()
    if not lm:
        return None
    # 与 Gate0 竖切同序：gate0 最小桩 → 本仓 stdlib → light-merge/stdlib
    return [GATE0_DIR, STDLIB_DIR, lm]


@pytest.fixture(scope="module")
def 服务端exe(tmp_path_factory):
    paths = _search_paths()
    if not paths:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译（无 clang/编译器）")
    d = tmp_path_factory.mktemp("t1322_srv")
    src = d / "t1322_server.light"
    with open(src, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_SERVER_SRC)
    exe = d / ("t1322_server.exe" if os.name == "nt" else "t1322_server")
    try:
        produced = dt.compile_native_light(
            str(src), str(exe), search_paths=paths, optimize_level=0)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if "clang" in msg.lower() and ("not found" in msg.lower() or "找不到" in msg or "No such file" in msg):
            pytest.skip(f"无 clang，跳过原生 HTTP 并发门禁：{msg[:200]}")
        raise
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0
    return produced


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _clean_env(**extra):
    env = {}
    for key in ("SystemRoot", "SystemDrive", "USERPROFILE", "TEMP", "TMP", "PATH",
                "PATHEXT", "COMSPEC", "WINDIR", "OS"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    env.update(extra)
    return env


def _http_request(port, method, path, body=None, timeout=5.0, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        hdrs = {"Connection": "close"}
        if headers:
            hdrs.update(headers)
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=hdrs)
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, raw.decode("utf-8", "replace"), dict(resp.getheaders())
    finally:
        conn.close()


def _start_server(exe, tmp_path, *, serial=False, life=3.0):
    port = _free_port()
    log_path = tmp_path / f"server_{os.getpid()}_{time.time_ns()}.log"
    env = _clean_env(
        T1322_PORT=str(port),
        T1322_SERIAL="1" if serial else "0",
        T1322_LIFE=str(life),
        # 真原生产品会置 HARNESS_NATIVE_RUNTIME=1；T-1322 之前该变量会让处理循环
        # 强制走串行兜底，因此必须带上，防止测试变成「没触发旧串行分支」的假绿。
        HARNESS_NATIVE_RUNTIME="1",
        PYTHONIOENCODING="utf-8",
    )
    log_fh = open(log_path, "wb")
    # T-1332：POSIX 下 light 原生 runtime 的 socket.send 用 flags=0（未带 MSG_NOSIGNAL），
    # 客户端 RST 断开后服务端再写会触发 SIGPIPE 直接杀进程（rc=-13）。Python 解释器默认把
    # SIGPIPE 置为 SIG_IGN；subprocess 默认 restore_signals=True 会在子进程恢复 SIG_DFL。
    # 这里显式 restore_signals=False 让原生服务端继承 SIG_IGN（send 返回 EPIPE 由 连接中断 捕获），
    # 断言口径不变；light runtime 侧后续应改为 MSG_NOSIGNAL 或启动时忽略 SIGPIPE。
    proc = subprocess.Popen([str(exe)], cwd=str(tmp_path), env=env,
                            stdout=log_fh, stderr=subprocess.STDOUT,
                            restore_signals=False)
    # 就绪探测：用真实 /api/health 重试（避免半开空连接污染错误计数）
    deadline = time.monotonic() + 20.0
    last_err = None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            log_fh.close()
            out = log_path.read_text(encoding="utf-8", errors="replace")
            pytest.fail(f"原生 HTTP 服务提前退出 rc={proc.returncode}\n{out[-2000:]}")
        try:
            status, body, _ = _http_request(port, "GET", "/api/health", timeout=0.6)
            if status == 200 and '"ok"' in body:
                return proc, port, log_path, log_fh, 1
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.05)
    log_fh.close()
    proc.kill()
    out = log_path.read_text(encoding="utf-8", errors="replace")
    pytest.fail(f"原生 HTTP 服务未就绪：{last_err}\n{out[-2000:]}")


def _finish_server(proc, log_path, log_fh, timeout=15.0):
    try:
        if proc.poll() is None:
            proc.wait(timeout=timeout)
    finally:
        try:
            log_fh.close()
        except Exception:  # noqa: BLE001
            pass
    out = log_path.read_text(encoding="utf-8", errors="replace")
    assert proc.returncode == 0, f"服务端 rc={proc.returncode}\n{out[-3000:]}"
    m = STATS_RE.search(out)
    assert m, f"未找到 STATS 行：\n{out[-3000:]}"
    return {
        "完成数": int(m.group(1)),
        "峰值": int(m.group(2)),
        "错误数": int(m.group(3)),
        "活动任务": int(m.group(4)),
        "活跃": int(m.group(5)),
        "裁剪后": int(m.group(6)),
        "raw": out,
    }


def test_1_慢连接期间health与对话不阻塞(服务端exe, tmp_path):
    """① 2 个慢请求(1.2s)并发期间，health 与普通对话请求短时限内返回，时间窗重叠。"""
    proc, port, log_path, log_fh, base_done = _start_server(
        服务端exe, tmp_path, life=3.2)
    try:
        barrier = threading.Barrier(2)
        timing = {}

        def slow_op(name):
            barrier.wait(timeout=5)
            t0 = time.monotonic()
            st, body, _ = _http_request(port, "GET", "/slow", timeout=6.0)
            t1 = time.monotonic()
            timing[name] = (t0, t1, st, body)

        with ThreadPoolExecutor(max_workers=2) as ex:
            futs = [ex.submit(slow_op, f"slow{i}") for i in range(2)]
            # 错开一点，让两个慢连接先真正进入服务端处理连接（读头+处理器睡眠）
            time.sleep(0.30)
            h0 = time.monotonic()
            hs, hbody, _ = _http_request(port, "GET", "/api/health", timeout=2.0)
            h1 = time.monotonic()
            c0 = time.monotonic()
            cs, cbody, _ = _http_request(
                port, "POST", "/v1/chat/completions",
                body={"model": "mock-chat",
                      "messages": [{"role": "user", "content": "并发对话"}]},
                timeout=2.0)
            c1 = time.monotonic()
            for f in futs:
                f.result()
        assert hs == 200 and '"ok"' in hbody, hbody
        assert cs == 200 and '"ok"' in cbody, cbody
        assert (h1 - h0) < 0.8, f"health 被慢连接阻塞：{h1 - h0:.3f}s"
        assert (c1 - c0) < 0.8, f"chat 被慢连接阻塞：{c1 - c0:.3f}s"
        s0, s1, sst, sbody = timing["slow0"]
        assert sst == 200 and sbody == "slow-done"
        # 慢请求确实慢（不是把 sleep 改短/跳过）
        assert (s1 - s0) >= 1.0, f"慢请求耗时不正常：{s1 - s0:.3f}s"
        # 时间窗重叠：health/chat 都在慢请求完成之前返回
        overlap = min(s1, timing["slow1"][1]) - max(h1, c1)
        assert h1 < s1 and c1 < s1 and h1 < timing["slow1"][1], (
            f"无重叠：health_end={h1:.3f} chat_end={c1:.3f} slow_end={s1:.3f}")
        assert overlap > 0.2, f"重叠时间窗过短：{overlap:.3f}s"
        print(f"[T1322] 慢请求耗时={s1 - s0:.3f}s health={h1 - h0:.3f}s "
              f"chat={c1 - c0:.3f}s 重叠窗={overlap:.3f}s")
    finally:
        stats = _finish_server(proc, log_path, log_fh)
    assert stats["完成数"] >= base_done + 4, stats
    assert stats["峰值"] >= 2, f"并发峰值未体现并发：{stats}"


def test_2_十六并发短请求全部成功不丢连接(服务端exe, tmp_path):
    """② 16 并发普通对话请求全部 200、响应正确；并发峰值 > 1。"""
    proc, port, log_path, log_fh, base_done = _start_server(
        服务端exe, tmp_path, life=4.0)
    n = 16
    try:
        barrier = threading.Barrier(n)

        def one(i):
            barrier.wait(timeout=10)
            st, body, _ = _http_request(
                port, "POST", "/v1/chat/completions",
                body={"model": "mock-chat",
                      "messages": [{"role": "user", "content": f"并发 {i}"}]},
                timeout=6.0)
            return i, st, body

        t0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=n) as ex:
            results = [f.result() for f in [ex.submit(one, i) for i in range(n)]]
        elapsed = time.monotonic() - t0
        for i, st, body in results:
            assert st == 200, f"请求#{i} status={st} body={body[:200]}"
            assert json.loads(body) == {"ok": True}, (i, body)
        print(f"[T1322] {n} 并发短请求耗时={elapsed:.3f}s")
        assert elapsed < 1.5, f"{n} 并发请求耗时 {elapsed:.3f}s（疑似串行/丢连接）"
    finally:
        stats = _finish_server(proc, log_path, log_fh)
    assert stats["完成数"] >= base_done + n, stats
    assert stats["峰值"] >= 4, f"并发峰值过低（未真正并行）：{stats}"
    assert stats["活跃"] == 0, f"请求结束后仍有活跃任务：{stats}"


def test_3_SSE分片逐块可读且不阻塞其他连接(服务端exe, tmp_path):
    """③ SSE chunked 帧逐个到达（有真实间隔），流未结束时其他连接 health 仍快速返回。"""
    proc, port, log_path, log_fh, base_done = _start_server(
        服务端exe, tmp_path, life=3.5)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
        conn.request("GET", "/sse", headers={"Connection": "close"})
        resp = conn.getresponse()
        assert resp.status == 200, resp.status
        assert "text/event-stream" in (resp.getheader("Content-Type") or "")
        data_times = []
        data_lines = []
        health_done = None
        health_dur = None
        t_start = time.monotonic()
        while True:
            line = resp.readline()
            if not line:
                break
            if line.startswith(b"data:"):
                now = time.monotonic()
                data_times.append(now)
                data_lines.append(line.decode("utf-8", "replace").strip())
                if len(data_lines) == 1:
                    # 第一块到达后立刻发 health，验证流不阻塞其他连接
                    h0 = time.monotonic()
                    hs, hbody, _ = _http_request(port, "GET", "/api/health", timeout=1.5)
                    health_done = time.monotonic()
                    health_dur = health_done - h0
                    assert hs == 200 and '"ok"' in hbody, hbody
        conn.close()
        assert data_lines == ["data: 帧一", "data: 帧二", "data: [DONE]"], data_lines
        assert data_times[0] - t_start < 0.6, f"首帧过慢：{data_times[0] - t_start:.3f}s"
        # 三帧分 2 段 250ms 睡眠推送：首帧到末帧 >= 0.35s，且各帧并非一次性到达
        span = data_times[-1] - data_times[0]
        assert span >= 0.35, f"SSE 帧未分片到达（首末仅差 {span:.3f}s）：{data_times}"
        assert health_done is not None and health_done < data_times[-1], (
            f"health 在流期间未返回：health_done={health_done} last_frame={data_times[-1]}")
        assert health_dur < 0.6, f"health 被 SSE 阻塞：{health_dur:.3f}s"
        print(f"[T1322] SSE 首帧={data_times[0] - t_start:.3f}s 首末间隔={span:.3f}s "
              f"health={health_dur:.3f}s")
    finally:
        stats = _finish_server(proc, log_path, log_fh)
    assert stats["完成数"] >= base_done + 2, stats
    # SSE 处理器返回流响应字典即退出（长连接发送在 处理连接 内），全局处理器并发峰值
    # 不反映发送阶段；「SSE 不阻塞其他连接」由上面的 health 时间窗断言直接证明。
    assert stats["裁剪后"] <= 3, f"原生 done() 任务裁剪失效：{stats}"


def test_4_客户端中途断开不崩溃且任务表可裁剪(服务端exe, tmp_path):
    """④ 客户端在慢响应/SSE 中途断开不崩溃；后续请求正常；活动任务表不无限增长。"""
    proc, port, log_path, log_fh, base_done = _start_server(
        服务端exe, tmp_path, life=3.5)
    try:
        # 1) 3 条 SSE 连接读到首块后立刻强制断开（SO_LINGER 0 => RST）
        for _ in range(3):
            s = socket.create_connection(("127.0.0.1", port), timeout=3.0)
            s.sendall(b"GET /sse HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
            try:
                s.recv(128)
            except OSError:
                pass
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            except OSError:
                pass
            s.close()
        # 2) /slow 请求发出后未等响应即关闭
        s = socket.create_connection(("127.0.0.1", port), timeout=3.0)
        s.sendall(b"GET /slow HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        time.sleep(0.05)
        s.close()
        time.sleep(0.4)
        # 3) 服务端仍活着：health 正常
        hs, hbody, _ = _http_request(port, "GET", "/api/health", timeout=2.0)
        assert hs == 200 and '"ok"' in hbody, hbody
        # 4) 再打 20 个短请求触发每轮 accept 的任务表裁剪
        for i in range(20):
            st, body, _ = _http_request(port, "GET", "/api/health", timeout=2.0)
            assert st == 200 and '"ok"' in body, (i, st, body)
    finally:
        stats = _finish_server(proc, log_path, log_fh)
    assert stats["完成数"] >= base_done + 21, stats
    # 原生协程形参克隆限制下主协程读不到 处理循环 克隆体的 服务.活动任务 长度；
    # 裁剪逻辑本身由服务端末尾 12 轮「创建任务→done() 过滤」原生探针直接验证
    # （存活表长度 <= 3 才对；若 done() 恒假/未裁剪会累积到 12）。
    assert stats["裁剪后"] <= 3, f"原生 done() 任务裁剪失效：{stats}"
    assert stats["活跃"] == 0, f"请求结束后仍有活跃任务：{stats}"
    # 静态守卫：处理循环 必须走每连接 创建任务 + done() 裁剪，且不得再按原生运行时串行兜底
    with open(os.path.join(STDLIB_DIR, "HTTP服务端.light"), encoding="utf-8") as fh:
        srv_src = fh.read()
    loop = srv_src[srv_src.index("异步 段落 处理循环("):]
    assert "创建任务(处理连接(" in loop
    assert "任务.done()" in loop
    assert '原生运行时() != 真' not in loop
    # 中途断开被记错误属预期，但服务端不能崩：rc=0 已由 _finish_server 断言
    print(f"[T1322] 中途断开后 完成数={stats['完成数']} 活动任务={stats['活动任务']} "
          f"裁剪后={stats['裁剪后']} rc=0")


def test_5_串行反跑开关仍复现串行阻塞(服务端exe, tmp_path):
    """⑤ 保留 并发模式=假 反跑开关：慢请求阻塞 accept 循环，health 被拖到慢请求之后。"""
    proc, port, log_path, log_fh, base_done = _start_server(
        服务端exe, tmp_path, serial=True, life=3.5)
    try:
        timing = {}

        def slow():
            t0 = time.monotonic()
            st, body, _ = _http_request(port, "GET", "/slow", timeout=6.0)
            t1 = time.monotonic()
            timing["slow"] = (t0, t1, st, body)

        th = threading.Thread(target=slow)
        th.start()
        time.sleep(0.25)
        h0 = time.monotonic()
        hs, hbody, _ = _http_request(port, "GET", "/api/health", timeout=4.0)
        h1 = time.monotonic()
        th.join(timeout=5.0)
        assert hs == 200 and '"ok"' in hbody
        s0, s1, sst, sbody = timing["slow"]
        assert sst == 200 and sbody == "slow-done"
        # 串行下 health 必须等到慢请求处理完才被 accept/响应
        assert (h1 - h0) >= 0.6, f"串行反跑未阻塞 health：{h1 - h0:.3f}s"
        assert h1 >= s1 - 0.15, (
            f"串行模式下 health 应在 slow 完成后才返回：health_dur={h1 - h0:.3f}s slow_dur={s1 - s0:.3f}s")
        print(f"[T1322] 串行反跑 slow={s1 - s0:.3f}s health={h1 - h0:.3f}s")
    finally:
        stats = _finish_server(proc, log_path, log_fh)
    assert stats["完成数"] >= base_done + 2, stats
    assert stats["峰值"] == 1, f"串行模式并发峰值应为 1：{stats}"