# -*- coding: utf-8 -*-
"""T-0934 门禁：批 B1 事件循环族核心 5 模块原生重写状态与可编译边界。

本卡处于 Gate 0（T-0929）No-Go 之后、T-0933 设计稿评审门之后：
  - `stdlib/选择器.light`、`stdlib/HTTP服务端.light` 已可原生编译（Gate 0 已验证）；
  - `stdlib/流式.light` 仍受类方法内 `生成`（YieldStmt）阻断；
  - `stdlib/事件循环.light`/`stdlib/并发.light` 仍依赖 Python 生态模块与对象式 API；
  - 因此本卡不能伪报 5 模块原生重写完成，测试固化：
      1) 5 模块文件与既有导出契约存在且未被破坏；
      2) 可编译的两模块逐模块真编译通过；
      3) 已知阻断项（YieldStmt/asyncio/对象式 socket/selectors）有显式登记，
         不把失败伪装为通过。
"""
from __future__ import annotations

import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
GATE0_DIR = os.path.join(NATIVE_STUBS, "gate0")
STDLIB = os.path.join(ROOT, "stdlib")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402

TARGETS = {
    "stdlib/选择器.light": ["新建选择器", "注册", "注销", "等待", "等待就绪", "关闭选择器"],
    "stdlib/事件循环.light": ["事件循环"],
    "stdlib/流式.light": ["HTTP客户端", "连接错误", "读取错误", "HTTP错误"],
    "stdlib/HTTP服务端.light": [
        "HTTP服务端", "处理循环", "处理连接", "默认处理器",
        "构造流响应头", "构造分块", "构造终止块",
    ],
    "stdlib/并发.light": [
        "异步信号量", "信号量获取", "信号量释放", "等待令牌",
        "任务池", "全或无等待", "超时运行", "有界队列类",
    ],
}

BLOCKER_MARKERS = {
    "stdlib/流式.light": ["生成"],
    "stdlib/事件循环.light": ["导入 heapq", "导入 queue", "导入 selectors", "导入 sys"],
    "stdlib/并发.light": ["导入 asyncio"],
}


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def test_b1_modules_exist_and_preserve_export_contract():
    for rel, exports in TARGETS.items():
        assert os.path.isfile(os.path.join(ROOT, rel)), rel
        text = _read(rel)
        for name in exports:
            assert re.search(r"^\s*(导出|异步\s+段落|段落|类)\s+" + re.escape(name), text, re.M), (
                f"{rel} 缺少既有契约：{name}"
            )


def _gate0_paths():
    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    return [GATE0_DIR, STDLIB, lm]


def test_b1_selectors_and_http_server_compile_natively(tmp_path):
    paths = _gate0_paths()
    for rel in ("stdlib/选择器.light", "stdlib/HTTP服务端.light"):
        out = tmp_path / (os.path.basename(rel).replace(".light", ".exe"))
        produced = dt.compile_native_light(
            os.path.join(ROOT, rel), str(out), search_paths=paths, optimize_level=0,
        )
        assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0


def test_b1_gate0_minimal_repro_compiles_after_fix(tmp_path):
    """T-1134 对齐：Gate 0 已修复类内生成阻断，历史阻断标记保留，最小复现改为正向编译断言。"""
    for rel, markers in BLOCKER_MARKERS.items():
        text = _read(rel)
        for marker in markers:
            assert marker in text, f"{rel} 未保留历史阻断标记 {marker}（如已重写请同步本门禁）"
    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    minimal = os.path.join(GATE0_DIR, "最小复现_类内生成.light")
    assert os.path.isfile(minimal)
    produced = dt.compile_native_light(
        minimal, str(tmp_path / "min.exe"),
        search_paths=[GATE0_DIR, STDLIB, lm], optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0


def test_b1_gate0_loopback_driver_compiles_and_runs(tmp_path):
    """T-1134 对齐：Gate 0 根因解除后，最小驱动可原生编译并回环真跑。"""
    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    driver = os.path.join(GATE0_DIR, "最小驱动.light")
    assert os.path.isfile(driver)
    produced = dt.compile_native_light(
        driver, str(tmp_path / "driver.exe"),
        search_paths=[GATE0_DIR, STDLIB, lm], optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0
    run = dt.run_native(produced, cwd=str(tmp_path), timeout=20)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "ECHO_COUNT=4" in run.stdout, run.stdout + run.stderr