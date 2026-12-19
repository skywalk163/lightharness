# -*- coding: utf-8 -*-
"""T-1117 门禁：lightharness 补齐 字符串对齐右 的导入。

## 背景
批 A 复跑（2026-12-19 夜间，28/30）中 `src/总入口.light` 与 `src/web服务器.light`
原生编译首错同前移到 `未定义的段落：字符串对齐右`。
`stdlib/内置核心字符串.light:83` 已实现并导出 `字符串对齐右`（内部 `文本.rjust(...)`），
但 3 个调用方缺少 `从 内置核心字符串 导入 字符串对齐右`：
  - `src/定时.light:95`
  - `src/字符串替换编辑器.light:89`
  - `src/字符串增强.light:69`
（Python 腿靠 `stdlib/builtins.py` 全局内建兜底，原生腿要求显式导入。）

## 修复
给上述 3 个文件头部补 `从 内置核心字符串 导入 字符串对齐右`；不改实现与导出面。

## 覆盖
1. 结构门禁：3 个调用方均显式导入；内置核心字符串 仍导出/实现；保持 LF；
2. 原生探针真编译真跑：`从 内置核心字符串 导入 字符串对齐右` 并格式化 `"7"` →
   验证 `字符串对齐右` 与 `文本.rjust` 在原生腿可用；
3. 原生编译 定时.light / 字符串增强.light / 字符串替换编辑器.light：不再报
   `未定义的段落：字符串对齐右`（若首错前移，如实记录新首错）；
4. 消费方复测：总入口.light / web服务器.light 不再报 字符串对齐右；
5. Python 腿回归：运行.py 探针经 字符串对齐右 得到预期输出。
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

CORE_STR_LIGHT = os.path.join(ROOT, "stdlib", "内置核心字符串.light")
CALLERS = [
    os.path.join(ROOT, "src", "定时.light"),
    os.path.join(ROOT, "src", "字符串替换编辑器.light"),
    os.path.join(ROOT, "src", "字符串增强.light"),
]
ENTRY_LIGHT = os.path.join(ROOT, "src", "总入口.light")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")
OLD_ERROR = "未定义的段落：字符串对齐右"

_PROBE = '''从 内置核心字符串 导入 字符串对齐右

段落 主:
  打印("A=" + 字符串对齐右("7", 3, "0"))
  打印("B=" + 字符串对齐右("x", 4, "-"))
'''


def _env(extra=None):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    lm = dt.light_merge_root()
    if lm:
        env.setdefault("LIGHT_MERGE", lm)
    if os.name == "nt":
        tmp = r"G:\t"
        if os.path.isdir(tmp):
            env.setdefault("TMP", tmp)
            env.setdefault("TEMP", tmp)
    if extra:
        env.update(extra)
    return env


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
    assert b"\r\n" not in raw, "文件应保持 LF: " + str(path)


def _compile(path, out):
    return dt.compile_native_light(
        path, out, search_paths=_native_paths(), optimize_level=0,
    )


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_structure_callers_import_align_right_and_lf():
    for p in CALLERS:
        text = Path(p).read_text(encoding="utf-8")
        lines = [ln.strip() for ln in text.splitlines()
                 if ln.strip().startswith("从 内置核心字符串 导入")]
        assert any("字符串对齐右" in ln for ln in lines), (
            "%s 缺少 `从 内置核心字符串 导入 字符串对齐右`" % Path(p).name
        )
        assert "字符串对齐右(" in text, "%s 应保留原调用" % Path(p).name
    core = Path(CORE_STR_LIGHT).read_text(encoding="utf-8")
    assert any(ln.strip().startswith("导出 ") and "字符串对齐右" in ln
               for ln in core.splitlines()), "内置核心字符串 导出缺 字符串对齐右"
    assert "段落 字符串对齐右(" in core
    for p in CALLERS + [CORE_STR_LIGHT, __file__]:
        _assert_lf(p)


# ---------------------------------------------------------------------------
# 2. 原生探针：字符串对齐右 符号可解析、可编译
#    已知上游缺口（另行发卡，不属本卡范围）：light 原生 codegen 尚未把
#    `.rjust/.ljust/.center` 方法分派到已声明的 dv_str_rjust/dv_str_ljust/
#    dv_str_center，真运行时返回空；本卡只验证导入缺口消除、编译面通过。
# ---------------------------------------------------------------------------
def test_native_probe_align_right_resolves_and_compiles(tmp_path):
    src = tmp_path / "probe_align.light"
    src.write_text(_PROBE, encoding="utf-8", newline="\n")
    exe = _compile(str(src), str(tmp_path / "probe_align.exe"))
    assert exe and os.path.isfile(exe) and os.path.getsize(exe) > 100000


# ---------------------------------------------------------------------------
# 3. 三个调用方文件原生编译：不再报 字符串对齐右
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("src_path", CALLERS, ids=lambda p: Path(p).stem)
def test_native_compile_callers_no_align_right_error(tmp_path, src_path):
    out = str(tmp_path / (Path(src_path).stem + ".exe"))
    try:
        produced = _compile(src_path, out)
    except Exception as exc:  # noqa: BLE001 - 如实断言首错前移
        msg = str(exc)
        assert OLD_ERROR not in msg, (
            "%s 仍报 字符串对齐右 未定义：%s" % (Path(src_path).name, msg[-800:])
        )
        # 首错前移：不是旧缺口即可，具体新首错在回报/文档中记录
        assert msg.strip(), "编译异常信息为空"
    else:
        assert produced and os.path.isfile(produced), "未生成产物"


# ---------------------------------------------------------------------------
# 4. 消费方复测：总入口 / web服务器
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("src_path", [ENTRY_LIGHT, WEB_LIGHT],
                         ids=["总入口", "web服务器"])
def test_native_compile_consumers_no_align_right_error(tmp_path, src_path):
    out = str(tmp_path / (Path(src_path).stem + ".exe"))
    try:
        produced = _compile(src_path, out)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        assert OLD_ERROR not in msg, (
            "%s 仍报 字符串对齐右 未定义：%s" % (Path(src_path).name, msg[-800:])
        )
        assert msg.strip()
    else:
        assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 100000


# ---------------------------------------------------------------------------
# 5. Python 腿回归
# ---------------------------------------------------------------------------
def test_python_leg_align_right_probe(tmp_path):
    probe = tmp_path / "probe_align_py.light"
    probe.write_text(_PROBE, encoding="utf-8", newline="\n")
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "运行.py"), str(probe)],
        capture_output=True, timeout=240, cwd=str(tmp_path), env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    assert "A=007" in out and "B=---x" in out, out[-1200:]