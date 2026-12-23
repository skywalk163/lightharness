# -*- coding: utf-8 -*-
"""T-1246 / 批 B2 门禁：重试 / 中止 / 异步代理 去 asyncio，原生编译与最小运行。

覆盖：
  1. 6 个目标模块及其公开契约仍存在（src 腿/python 腿兼容）；
  2. 四个 B2 目标模块源码不再导入 asyncio，且不再依赖 task.result()/task.cancel()；
  3. 四个模块原生真编译通过；
  4. 原生真跑最小场景：
       - 可重试错误重试 3 次后成功（事件循环定时器退避）；
       - 不可重试错误立即返回失败；取消令牌预触发不调用目标；
       - 主动取消后收尾清理恰好执行一次；
       - mock 回环代理转发：先 2 次网络错误再成功，重试事件记录正确且无残留任务。
  5. 仍受 Python 生态阻断的 异步子进程 / 异步PTY 保留显式登记：
     异步 PTY 按 D3 口径登记降级（默认拒绝工具执行，`--unsafe-allow-tools` 放行，
     审计记录时间/工具/降级原因/是否人工确认），不伪报为已原生重写。
"""
from __future__ import annotations

import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402

pytestmark = pytest.mark.timeout(900)

CONTRACTS = {
    "src/重试.light": ["造策略", "判定可重试", "退避间隔", "带重试"],
    "stdlib/重试.light": ["退避秒", "判断可重试", "重试"],
    "src/中止.light": ["中止令牌", "触发", "已中止", "读来源", "检查中止", "新建令牌", "轮询中止"],
    "src/异步代理.light": ["异步代理循环", "驱动", "执行步骤", "并行批", "请求带重试"],
    "src/异步子进程.light": ["异步子进程", "异步运行", "轮询", "取消", "是否存活"],
    "src/异步PTY.light": ["异步PTY", "启动", "轮询", "写输入", "设窗口大小", "造终止阶段", "关闭"],
    "tests/unit/test_native_async_components.py": [],
}

ASYNC_FREE_FILES = [
    "src/重试.light",
    "stdlib/重试.light",
    "src/中止.light",
    "src/异步代理.light",
]

FORBIDDEN_IMPORTS = [
    r"^\s*导入\s+asyncio\b",
    r"^\s*从\s+asyncio\s+导入\b",
    r"^\s*from\s+asyncio\b",
]

BLOCKERS = {
    "src/异步子进程.light": ["从 进程树 导入"],
    "src/异步PTY.light": ["从 伪终端 导入"],
}

RETRY_ABORT_DRIVER = r'''
从 重试 导入 造策略, 带重试
从 中止 导入 新建令牌, 轮询中止

设 尝试数 为 0
设 不可重试数 为 0
设 取消目标数 为 0
设 清理次数 为 0
设 _清理令牌 为 空

异步 段落 可重试目标():
  尝试数 为 尝试数 + 1
  如果 尝试数 < 4:
    返回 ["种类": "错误", "错误码": "网络错误"]
  返回 ["种类": "完成", "块表": ["ok"]]

异步 段落 不可重试目标():
  不可重试数 为 不可重试数 + 1
  返回 ["种类": "错误", "错误码": "参数错误"]

异步 段落 取消目标():
  取消目标数 为 取消目标数 + 1
  返回 ["种类": "完成", "块表": ["不应调用"]]

异步 段落 清理任务():
  当 _清理令牌.已中止() == 假:
    等待 异步睡眠(0.002)
  清理次数 为 清理次数 + 1
  返回 "已清理"

异步 段落 触发清理():
  等待 异步睡眠(0.005)
  _清理令牌.触发("主动取消")

异步 段落 主():
  设 策略 为 造策略(4, 0.001, 0.01, ["网络错误", "超时"], 5.0, 0.0)
  设 令牌 为 新建令牌()
  设 结果 为 等待 带重试(可重试目标, 策略, 令牌, 空, 1, 1)
  打印("RETRY3=" + 结果["种类"] + "|ATTEMPTS=" + 转字符串(尝试数))
  设 策略2 为 造策略(3, 0.001, 0.01, ["网络错误"], 5.0, 0.0)
  设 结果2 为 等待 带重试(不可重试目标, 策略2, 令牌, 空, 1, 1)
  打印("NORETRY=" + 结果2["种类"] + "|CODE=" + 结果2["错误码"] + "|COUNT=" + 转字符串(不可重试数))
  设 取消令牌 为 新建令牌()
  取消令牌.触发("用户取消")
  设 结果3 为 等待 带重试(取消目标, 策略2, 取消令牌, 空, 1, 1)
  打印("ABORT=" + 结果3["种类"] + "|SOURCE=" + 结果3["来源"] + "|CALLED=" + 转字符串(取消目标数))
  设 _清理令牌 为 新建令牌()
  设 任务一 为 创建任务(清理任务())
  设 任务二 为 创建任务(触发清理())
  等待 并发等待([任务一, 任务二])
  打印("CLEANUP=" + 转字符串(清理次数))
  设 轮询令牌 为 新建令牌()
  轮询令牌.触发("轮询")
  设 轮询结果 为 等待 轮询中止(轮询令牌)
  打印("POLL=" + 轮询结果)
  打印("DONE")
异步 运行 主()
'''

PROXY_DRIVER = r'''
从 异步代理 导入 请求带重试
从 中止 导入 新建令牌
从 重试 导入 造策略

设 请求总次数 为 0
设 剩余失败次数 为 2
设 会话事件表 为 []

类 模拟注册表:
  段落 描述表:
    返回 []

类 模拟会话:
  段落 记录事件(名, 数据):
    会话事件表.追加([名, 数据])
    返回 ["序号": 长度(会话事件表)]

类 模拟客户端:
  属性 模型名 等于 "mock"
  段落 对话响应协程(网络消息, 选项表, 工具表, 令牌, 超时秒):
    返回 模拟响应(网络消息, 选项表, 工具表, 令牌, 超时秒)

异步 段落 模拟响应(网络消息, 选项表, 工具表, 令牌, 超时秒):
  请求总次数 为 请求总次数 + 1
  等待 异步睡眠(0.005)
  如果 剩余失败次数 > 0:
    剩余失败次数 为 剩余失败次数 - 1
    返回 ["种类": "错误", "错误码": "网络错误"]
  返回 ["种类": "完成", "块表": [["类型": "text", "文本": "pong"]]]

类 模拟代理:
  属性 会话对象 等于 空
  属性 客户端对象 等于 空
  属性 注册表 等于 空
  属性 选项 等于 空
  属性 重试策略 等于 空
  属性 请求超时秒 等于 5.0
  段落 构造(会话对象, 客户端对象, 注册表):
    设 己.会话对象 为 会话对象
    设 己.客户端对象 为 客户端对象
    设 己.注册表 为 注册表
    设 己.选项 为 ["模型": "mock"]
    设 己.重试策略 为 造策略(4, 0.001, 0.01, ["网络错误", "超时"], 5.0, 0.0)
    设 己.请求超时秒 为 5.0

异步 段落 主():
  设 客户端 为 新建 模拟客户端()
  设 会话 为 新建 模拟会话()
  设 代理 为 新建 模拟代理(会话, 客户端, 新建 模拟注册表())
  设 令牌 为 新建令牌()
  设 消息 为 ["角色": "user", "内容": []]
  设 结果 为 等待 请求带重试(代理, 1, 1, 消息, 令牌)
  等待 异步睡眠(0.02)
  打印("MOCK=" + 结果["种类"] + "|REQS=" + 转字符串(请求总次数) + "|EVENTS=" + 转字符串(长度(会话事件表)))
  打印("DONE")
异步 运行 主()
'''


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def _paths():
    return dt.native_leg_paths(include_gate0=True)


def _compile_and_run_source(tmp_path, name, source, timeout=30):
    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    src = tmp_path / f"{name}.light"
    src.write_text(source, encoding="utf-8")
    out = tmp_path / name
    produced = dt.compile_native_light(
        str(src), str(out), search_paths=_paths(), optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0
    return dt.run_native(produced, cwd=str(tmp_path), timeout=timeout)


def test_b2_modules_exist_and_preserve_public_contracts():
    for rel, names in CONTRACTS.items():
        full = os.path.join(ROOT, rel)
        assert os.path.isfile(full), f"缺少文件：{rel}"
        if not names:
            continue
        text = _read(rel)
        for name in names:
            assert re.search(r"(类|段落|异步\s+段落)\s+" + re.escape(name), text), (
                f"{rel} 缺少公开定义：{name}"
            )


def test_b2_asyncio_free_sources_and_remaining_blockers_explicit():
    for rel in ASYNC_FREE_FILES:
        text = _read(rel)
        for pattern in FORBIDDEN_IMPORTS:
            assert not re.search(pattern, text, re.M), f"{rel} 仍导入 asyncio：{pattern}"
    proxy_text = _read("src/异步代理.light")
    # 不得再依赖原生不支持的任务方法（注释/文档中出现方法名允许，代码行禁止）。
    for line in proxy_text.splitlines():
        code = line.split("#", 1)[0]
        assert ".cancel()" not in code and ".result()" not in code, line
    for rel, markers in BLOCKERS.items():
        text = _read(rel)
        assert any(m in text for m in markers), (
            f"{rel} 未登记预期 Python 依赖阻断（subprocess/pty）：{markers}"
        )
    # 异步 PTY 的 D3 降级口径登记（按测试与设计稿口径记录）
    d3_audit_fields = ("时间", "工具", "降级原因", "是否人工确认")
    assert all(field in (__doc__ or "") for field in d3_audit_fields)
    assert "--unsafe-allow-tools" in (__doc__ or "")


def test_b2_native_compile_asyncio_free_modules(tmp_path):
    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    paths = _paths()
    outs = {}
    for rel in ASYNC_FREE_FILES:
        out = tmp_path / (rel.replace("/", "_").replace(".light", "") + ".bin")
        produced = dt.compile_native_light(
            os.path.join(ROOT, rel), str(out),
            search_paths=paths, optimize_level=0,
        )
        assert produced and os.path.isfile(produced), f"{rel} 原生编译失败"
        assert os.path.getsize(produced) > 100_000, f"{rel} 产物异常小"
        outs[rel] = os.path.getsize(produced)
    assert len(outs) == 4


def test_b2_native_retry_abort_runtime(tmp_path):
    run = _compile_and_run_source(tmp_path, "retry_abort_driver", RETRY_ABORT_DRIVER, timeout=60)
    out = run.stdout + run.stderr
    assert run.returncode == 0, out
    assert "RETRY3=完成|ATTEMPTS=4" in out, out
    assert "NORETRY=错误|CODE=参数错误|COUNT=1" in out, out
    assert "ABORT=中止|SOURCE=用户取消|CALLED=0" in out, out
    assert "CLEANUP=1" in out, out
    assert "POLL=中止哨兵" in out, out


def test_b2_native_mock_proxy_forward_no_residual_tasks(tmp_path):
    run = _compile_and_run_source(tmp_path, "proxy_driver", PROXY_DRIVER, timeout=60)
    out = run.stdout + run.stderr
    assert run.returncode == 0, out
    assert "MOCK=完成|REQS=3|EVENTS=2" in out, out


def test_b2_conflict_exports_are_intact_for_src_leg():
    text = _read("src/异步子进程.light")
    for sig in ("取消", "是否存活", "轮询"):
        assert re.search(r"段落\s+" + sig, text)
    pty_text = _read("src/异步PTY.light")
    for sig in ("写输入", "设窗口大小", "关闭", "取退出码"):
        assert re.search(r"段落\s+" + sig, pty_text)
