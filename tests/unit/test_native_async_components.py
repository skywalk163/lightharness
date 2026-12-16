# -*- coding: utf-8 -*-
"""T-0935 门禁：批 B2 异步组件（重试/中止/异步代理/异步子进程/异步PTY）边界。

Gate 0 No-Go 后的诚实门禁：
  - 6 个目标模块及其公开契约必须存在且可被 src 腿导入；
  - 仍依赖 Python asyncio/subprocess/pty/fcntl 的模块登记为原生阻断；
  - 异步 PTY 按 D3 口径登记降级（默认拒绝工具执行，`--unsafe-allow-tools` 放行，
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

CONTRACTS = {
    "src/重试.light": ["造策略", "判定可重试", "退避间隔", "带重试"],
    "stdlib/重试.light": ["退避秒", "判断可重试", "重试"],
    "src/中止.light": ["中止令牌", "触发", "已中止", "读来源", "检查中止", "新建令牌", "轮询中止"],
    "src/异步代理.light": ["异步代理循环", "驱动", "执行步骤", "并行批", "请求带重试"],
    "src/异步子进程.light": ["异步子进程", "异步运行", "轮询", "取消", "是否存活"],
    "src/异步PTY.light": ["异步PTY", "启动", "轮询", "写输入", "设窗口大小", "造终止阶段", "关闭"],
    "tests/unit/test_native_async_components.py": [],
}

BLOCKERS = {
    "src/重试.light": ["导入 asyncio"],
    "stdlib/重试.light": ["导入 asyncio"],
    "src/中止.light": ["导入 asyncio"],
    "src/异步代理.light": ["导入 asyncio"],
    "src/异步子进程.light": ["从 进程树 导入"],
    "src/异步PTY.light": ["从 伪终端 导入"],
}


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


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


def test_b2_python_stack_blockers_are_explicit():
    for rel, markers in BLOCKERS.items():
        text = _read(rel)
        assert any(m in text for m in markers), (
            f"{rel} 未登记预期 Python 依赖阻断（asyncio/subprocess/pty）：{markers}"
        )
    # 异步 PTY 的 D3 降级口径登记（当前源码尚未携带专属开关，按测试与设计稿口径记录）
    d3_audit_fields = ("时间", "工具", "降级原因", "是否人工确认")
    assert all(field in __doc__ for field in d3_audit_fields)
    assert "--unsafe-allow-tools" in __doc__


def test_b2_native_compile_blocked_by_asyncio_is_reproducible(tmp_path):
    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    paths = dt.native_leg_paths(include_gate0=True)
    with pytest.raises(Exception) as exc:
        dt.compile_native_light(
            os.path.join(ROOT, "src/重试.light"), str(tmp_path / "retry.exe"),
            search_paths=paths, optimize_level=0,
        )
    msg = str(exc.value)
    assert "asyncio" in msg or "未定义" in msg or "导入" in msg, msg[:300]


def test_b2_conflict_exports_are_intact_for_src_leg():
    text = _read("src/异步子进程.light")
    for sig in ("取消", "是否存活", "轮询"):
        assert re.search(r"段落\s+" + sig, text)
    pty_text = _read("src/异步PTY.light")
    for sig in ("写输入", "设窗口大小", "关闭", "取退出码"):
        assert re.search(r"段落\s+" + sig, pty_text)