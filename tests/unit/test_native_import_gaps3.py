# -*- coding: utf-8 -*-
"""T-1124 门禁：补齐缺失导入 + 消除 文件.light 重复段落。

背景（T-1123 后）：
  - `子进程.light` / `外壳环境.light` 调 `字典项列表` 未导入；
  - `共享协议.light` / `目标续跑.light` 调 `字符串全数字` 未导入；
  - `文件.light` 有两个同名 `段落 原子写文本`，原生 codegen 生成重复
    `_seg_f24`，clang 报 invalid redefinition of function。

覆盖：
  1. 结构门禁：各导入行在位；`文件.light` 中 `段落 原子写文本` 恰出现 1 次；LF；
  2. 原生真编译：文件/子进程/外壳环境/共享协议/目标续跑/工具_作业 均产出可执行文件。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.timeout(600)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
for _p in (NATIVE_STUBS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import dual_track as dt  # noqa: E402

SRC = os.path.join(ROOT, "src")
FILES = [
    ("src/文件.light", "文件.light"),
    ("src/子进程.light", "子进程.light"),
    ("src/外壳环境.light", "外壳环境.light"),
    ("src/共享协议.light", "共享协议.light"),
    ("src/目标续跑.light", "目标续跑.light"),
    ("src/工具_作业.light", "工具_作业.light"),
]


def _native_paths():
    return dt.native_leg_paths(include_gate0=False) + [
        os.path.join(ROOT, "src"),
        os.path.join(ROOT, "stdlib"),
    ]


def _assert_lf(path):
    raw = Path(path).read_bytes()
    if b"\r\n" in raw:
        rel = Path(path).resolve().relative_to(Path(ROOT).resolve()).as_posix()
        blob = subprocess.run(["git", "-C", ROOT, "show", "HEAD:" + rel],
                              capture_output=True).stdout
        assert blob and b"\r\n" not in blob, "仓库 blob 应为 LF: " + rel
        return
    assert b"\r\n" not in raw, "文件应保持 LF: " + str(path)


def test_structure_imports_dedup_and_lf():
    text = Path(os.path.join(SRC, "子进程.light")).read_text(encoding="utf-8")
    assert "从 内置核心字典 导入 字典项列表" in text
    text = Path(os.path.join(SRC, "外壳环境.light")).read_text(encoding="utf-8")
    assert "从 内置核心字典 导入 字典项列表" in text
    text = Path(os.path.join(SRC, "共享协议.light")).read_text(encoding="utf-8")
    assert "从 内置核心判型 导入 字符串全数字" in text
    text = Path(os.path.join(SRC, "目标续跑.light")).read_text(encoding="utf-8")
    assert "从 内置核心判型 导入 字符串全数字" in text
    text = Path(os.path.join(SRC, "文件.light")).read_text(encoding="utf-8")
    assert text.count("段落 原子写文本") == 1, "文件.light 只能保留一个 原子写文本 段落"
    for rel, _ in FILES:
        _assert_lf(os.path.join(ROOT, rel))
    _assert_lf(__file__)


@pytest.mark.parametrize("rel,name", FILES)
def test_native_compile_succeeds(tmp_path, rel, name):
    out = tmp_path / (name.replace(".light", ".exe"))
    exe = dt.compile_native_light(
        os.path.join(ROOT, rel), str(out),
        search_paths=_native_paths(), optimize_level=0,
    )
    assert exe and os.path.isfile(exe), "原生编译未产出可执行文件: " + rel
    assert os.path.getsize(exe) > 0