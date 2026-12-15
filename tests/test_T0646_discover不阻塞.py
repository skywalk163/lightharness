# -*- coding: utf-8 -*-
"""T-0646：discover 同步 HTTP 阻塞主线程 10s 的并发时刻判据。

背景：T-0638 给 POST /api/settings/providers/discover 接了真实 HTTP，但对不可达地址
同步 `HTTP获取(地址, 10, 头)` 会把整个 Web 事件循环堵 10s——期间 /health、/api/task/stop
全部被推迟。本判据钉死三件事：

  a. 起真服务，对不可达地址发起 discover（预期 10s 后 400）；
  b. 在它等待期间发 GET /api/health → 必须 1s 内 200；
  c. 并发时刻证据：t_health < t_discover_end（health 响应时刻先于 discover 完成时刻）。

反跑：把异步包法改回同步 HTTP获取 → b 立红（health 等 10s 才回；t_health ≥ t_discover_end）。
红线：discover 不写配置、apiKey 不回显；不许 skip/xfail/放宽断言；超时预算保持 10s。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")

pytestmark = pytest.mark.timeout(180)

SECRET = "sk-t0646-secret"
# 不可达地址：TEST-NET-1 保留网段 + 丢弃端口，连不上（10s HTTP 超时）
UNREACHABLE = "http://10.255.255.1:9/v1"


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------------------
# 静态契约：包法必须是「线程 HTTP + 异步轮询」，超时预算仍是 10s
# ---------------------------------------------------------------------
def _server_contract(src):
    if "段落 发现HTTP工作线程" not in src:
        return False, "缺 discover HTTP 工作线程（同步 HTTP获取 仍在事件循环？）"
    if "异步 段落 发现路由" not in src:
        return False, "缺 discover 异步信封（协程侧轮询）"
    if "等待 发现路由(服务, 请求)" not in src:
        return False, "discover 路由未走异步信封"
    if "HTTP获取(地址, 10, 头)" not in src:
        return False, "discover 超时预算被改（必须是 10s）"
    if "等待 异步睡眠(0.02)" not in src:
        return False, "discover 异步信封缺非阻塞轮询让步"
    # 反跑保护：同步 handler 里不得保留直接 HTTP获取（那会重新堵死事件循环）
    handler = src[src.find("段落 处理发现模型(请求)"):src.find("# ---- jet-hub", src.find("段落 处理发现模型(请求)"))]
    if "HTTP获取(" in handler:
        return False, "同步 handler 里仍有 HTTP获取（会阻塞事件循环）"
    return True, ""


def test_静态契约_discover走线程加异步轮询():
    ok, why = _server_contract(_read(WEB_LIGHT))
    assert ok, why


def test_反跑_同步HTTP获取静态契约立红():
    src = _read(WEB_LIGHT)
    # 把异步信封换成同步直调（T-0638 旧写法）→ 静态契约必须立红
    mutated = src.replace("等待 发现路由(服务, 请求)", "服务.处理发现模型(请求)", 1)
    assert mutated != src, "反跑未生效：找不到异步路由调用"
    ok, why = _server_contract(mutated)
    assert not ok, "反跑失败：同步直调下静态契约仍绿（判据假绿）\n" + why


# ---------------------------------------------------------------------
# 行为：真服务 + 不可达 discover + 同时 health/stop + 并发时刻证据
# ---------------------------------------------------------------------
_LIGHT = r'''
从 web服务器 导入 全局服务, 路由处理器, 错误JSON400
从 HTTP服务端 导入 处理循环
从 真实HTTP客户端 导入 真实GET, 真实POST
从 总入口 导入 组装注册表
从 文件系统 导入 路径连接, 文件存在, 写入文件
从 JSON 导入 序列化JSON
从 认证 导入 初始化认证
从 os 导入 _exit

类 模拟客户端:
  属性 模型名 等于 "deepseek-chat"
  段落 对话响应(消息表, 选项表, 工具表):
    返回 []

段落 断言真(条件, 标签):
  如果 条件 == 假:
    抛出 新建 错误("断言失败[" + 标签 + "]")

段落 断言相等(实际, 期望, 标签):
  如果 实际 != 期望:
    抛出 新建 错误("断言失败[" + 标签 + "]：实际=" + 转字符串(实际) + " 期望=" + 转字符串(期望))

异步 段落 请求(方法, 路径, 体文本):
  设 端口 为 全局服务.端口()
  如果 方法 == "POST":
    # T-0884 后认证恒开：不带令牌时 /api/task/stop 会 401，先判令牌再判并发就测不到阻塞。
    返回 等待 真实POST("127.0.0.1", 端口, 路径, 体文本, "t0646-token", 15.0)
  返回 等待 真实GET("127.0.0.1", 端口, 路径, "t0646-token", 15.0)

异步 段落 起服务(根, 基):
  初始化认证("t0646-token")
  全局服务.配置(新建 模拟客户端(), 组装注册表(), 根, 5.0, "", [], 路径连接(基, "t0646.env"))
  设 忽略任务 为 创建任务(处理循环(全局服务.服务端))

# 并发编排：discover（不可达，10s）与 health/stop 同时发出；记录三个时刻。
异步 段落 主测试:
  设 基 为 当前目录()
  设 根 为 路径连接(基, "t0646_root")
  等待 起服务(根, 基)

  设 发现体 为 "{\"baseURL\":\"" + 环境变量("LH_T0646_BASE_URL", "") + "\",\"api\":\"openai-completions\",\"apiKey\":\"sk-t0646-secret\"}"
  设 发现任务 为 创建任务(请求("POST", "/api/settings/providers/discover", 发现体))
  # 让 discover 先进入线程等待（异步让出一拍，确保 HTTP 已发出）
  等待 异步睡眠(0.3)
  设 起针健康 为 单调时钟()
  设 健康响应 为 等待 请求("GET", "/health", "")
  设 健康耗时 为 单调时钟() - 起针健康
  设 健康时刻 为 单调时钟()
  # 同场景顺带实测 /api/task/stop 的即时性（不单独立判据）
  设 停请求 为 '{"session_id":"no-such-session"}'
  设 起针停 为 单调时钟()
  设 停响应 为 等待 请求("POST", "/api/task/stop", 停请求)
  设 停耗时 为 单调时钟() - 起针停
  设 发现响应 为 等待 发现任务
  设 发现时刻 为 单调时钟()
  设 发现总耗时 为 发现时刻 - 起针健康

  # a. discover 失败 400 + 逐字原因 + 总耗时
  断言相等(发现响应["状态"], 400, "discover_400")
  断言真(发现响应["体"].查找("获取可用模型失败:") >= 0, "discover失败逐字原因")
  # b. health 必须在 1s 内 200
  断言相等(健康响应["状态"], 200, "health_200")
  断言真(健康耗时 < 1.0, "health 响应必须 <1s，实际=" + 转字符串(健康耗时))
  断言相等(停响应["状态"], 200, "stop_200")
  断言真(停耗时 < 1.0, "stop 响应必须 <1s，实际=" + 转字符串(停耗时))
  # c. 并发时刻证据：health 先于 discover 完成
  断言真(健康时刻 < 发现时刻, "并发证据：health 响应时刻必须早于 discover 完成时刻")
  # 红线：不写配置、无密钥明文
  断言真(发现响应["体"].查找("sk-t0646-secret") < 0, "discover 响应不得含密钥明文")
  断言真(文件存在(路径连接(根, "providers.json")) == 假, "discover 不得写 providers.json")
  设 证据 为 ["发现总耗时": 发现总耗时, "健康耗时": 健康耗时, "停止耗时": 停耗时, "健康先于发现": 健康时刻 < 发现时刻, "发现状态": 发现响应["状态"], "健康状态": 健康响应["状态"], "停止状态": 停响应["状态"], "发现体": 发现响应["体"]]
  写入文件(路径连接(基, "t0646_evidence.json"), 序列化JSON(证据))
  打印("EVIDENCE|discover_total=%s|health=%s|stop=%s|health_before_discover=%s" % (转字符串(发现总耗时), 转字符串(健康耗时), 转字符串(停耗时), 转字符串(健康时刻 < 发现时刻)))
  打印("DISCOVER_BODY=" + 转字符串(发现响应["体"]))

  全局服务.停止()
  打印("T0646_NONBLOCK_PASS")
  _exit(0)

异步 运行 主测试()
'''


def _run_light(base_url):
    wd = tempfile.mkdtemp(prefix="t0646_")
    lf = os.path.join(wd, "t0646_behavior.light")
    with open(lf, "w", encoding="utf-8") as fh:
        fh.write(_LIGHT)
    env = dict(os.environ)
    env["LH_T0646_BASE_URL"] = base_url
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["HARNESS_PY"] = sys.executable
    env["HARNESS_WEB_NO_OPEN"] = "1"
    env.pop("OPENAI_API_KEY", None)
    try:
        p = subprocess.run([sys.executable, RUNNER, lf], cwd=wd, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=150)
        return p.returncode, (p.stdout or "") + (p.stderr or ""), wd
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) \
            else (exc.stdout or "")
        err = (exc.stderr or b"").decode("utf-8", "replace") if isinstance(exc.stderr, bytes) \
            else (exc.stderr or "")
        return -1, out + err + "\nTIMEOUT", wd


@pytest.fixture
def unreachable_url():
    return UNREACHABLE


def test_行为_不可达discover期间health和stop即时响应(unreachable_url):
    rc, out, wd = _run_light(unreachable_url)
    try:
        assert rc == 0 and "T0646_NONBLOCK_PASS" in out, \
            "并发判据失败 rc=%s\n%s" % (rc, out[-5000:])
        ev_path = os.path.join(wd, "t0646_evidence.json")
        assert os.path.exists(ev_path), "缺并发时刻证据文件\n" + out[-3000:]
        with open(ev_path, "r", encoding="utf-8") as fh:
            ev = json.load(fh)
        total = float(ev["发现总耗时"])
        health = float(ev["健康耗时"])
        stop = float(ev["停止耗时"])
        # 超时预算：discover 总耗时不能小于 8s（不许把 10s 改成 1s 蒙混）
        assert total >= 8.0, "discover 总耗时 %ss <8s，疑似超时预算被改小" % total
        assert health < 1.0, "health 耗时 %ss ≥1s，事件循环仍被阻塞" % health
        assert stop < 1.0, "stop 耗时 %ss ≥1s，停止按钮仍被卡住" % stop
        assert ev["健康先于发现"] is True, "health 响应时刻未早于 discover 完成时刻（无并发证据）"
        assert ev["发现状态"] == 400 and ev["健康状态"] == 200 and ev["停止状态"] == 200
        assert "获取可用模型失败:" in ev["发现体"], "discover 失败缺逐字原因"
        # 红线：无密钥明文，不写配置
        assert SECRET not in out, "stdout/stderr 出现密钥明文"
        assert SECRET not in ev["发现体"], "discover 响应出现密钥明文"
        assert not os.path.exists(os.path.join(wd, "t0646_root", "providers.json"))
    finally:
        shutil.rmtree(wd, ignore_errors=True)
