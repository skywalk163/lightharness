# -*- coding: utf-8 -*-
"""T-1120 门禁：lightharness 原生内建补齐 `创建临时目录`（纯光明实现）。

背景：
  T-1119 后 总入口/web服务器 首错 `未定义的段落：创建临时目录`。
  `src/文件.light:87` 与 `src/工具_作业.light:255` 调用它；Python 腿有
  stdlib/builtins.py 全局内建，原生腿需要 stdlib/临时文件.light 真实实现。
  T-1121 修复了 native runtime `dv_makedirs` 的 Windows 盘符绝对路径/UTF-8 目录名 bug。

覆盖：
  1. 结构/LF 门禁；
  2. 原生探针真编译真跑：创建临时目录() 与 创建临时目录("作业")，两路径不同、
     目录真实存在、位于指定 TEMP 根下、第二个以「作业」结尾；
  3. 原生编译 文件.light / 工具_作业.light 不再报 `创建临时目录`；
  4. 总入口 / web服务器 不再报 `创建临时目录`（允许首错前移，如实记录）；
  5. Python 腿探针回归。
"""
from __future__ import annotations

import os
import shutil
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

TMP_MOD = os.path.join(ROOT, "stdlib", "临时文件.light")
FILE_LIGHT = os.path.join(ROOT, "src", "文件.light")
JOB_LIGHT = os.path.join(ROOT, "src", "工具_作业.light")
ENTRY_LIGHT = os.path.join(ROOT, "src", "总入口.light")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")
OLD_ERROR = "未定义的段落：创建临时目录"

_PROBE = '''从 临时文件 导入 创建临时目录

段落 主:
  设 甲 为 创建临时目录()
  设 乙 为 创建临时目录("作业")
  打印("A=" + 甲)
  打印("B=" + 乙)
  打印("D=" + 转字符串(目录存在(甲)) + ":" + 转字符串(目录存在(乙)))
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
        return
    assert b"\r\n" not in raw, "文件应保持 LF: " + str(path)


def _compile(path, out):
    return dt.compile_native_light(
        path, out, search_paths=_native_paths(), optimize_level=0,
    )


def test_structure_impl_imports_and_lf():
    mod = Path(TMP_MOD).read_text(encoding="utf-8")
    assert "段落 获取临时目录(" in mod
    assert "段落 创建临时目录(" in mod
    assert "从 内置核心转换 导入 转字符串" in mod
    for p in (FILE_LIGHT, JOB_LIGHT):
        text = Path(p).read_text(encoding="utf-8")
        lines = [ln.strip() for ln in text.splitlines()
                 if ln.strip().startswith("从 临时文件 导入")]
        assert any("创建临时目录" in ln for ln in lines), (
            "%s 缺少 `从 临时文件 导入 创建临时目录`" % Path(p).name
        )
    for p in (TMP_MOD, FILE_LIGHT, JOB_LIGHT, __file__):
        _assert_lf(p)


def test_native_temp_dir_true_compile_and_run(tmp_path):
    tmp_root = tmp_path / "troot"
    tmp_root.mkdir(parents=True, exist_ok=True)
    src = tmp_path / "probe_tempdir.light"
    src.write_text(_PROBE, encoding="utf-8", newline="\n")
    exe = _compile(str(src), str(tmp_path / "probe_tempdir.exe"))
    assert exe and os.path.isfile(exe)
    p = subprocess.run(
        [exe], capture_output=True, timeout=120,
        env=_env({"TEMP": str(tmp_root), "TMP": str(tmp_root)}),
    )
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    assert p.returncode == 0, "rc=%d OUT=%s ERR=%s" % (p.returncode, out[-1500:], err[-1500:])
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    a_line = next((ln for ln in lines if ln.startswith("A=")), None)
    b_line = next((ln for ln in lines if ln.startswith("B=")), None)
    d_line = next((ln for ln in lines if ln.startswith("D=")), None)
    assert a_line and b_line and d_line, lines
    a_path, b_path = a_line[2:], b_line[2:]
    try:
        assert a_path != b_path, (a_path, b_path)
        assert os.path.isdir(a_path), "A 目录不存在: " + a_path
        assert os.path.isdir(b_path), "B 目录不存在: " + b_path
        assert b_path.endswith("作业"), b_path
        root_res = tmp_root.resolve()
        assert Path(a_path).resolve().is_relative_to(root_res), a_path
        assert Path(b_path).resolve().is_relative_to(root_res), b_path
        assert d_line == "D=真:真", d_line
    finally:
        for x in (a_path, b_path):
            shutil.rmtree(x, ignore_errors=True)


@pytest.mark.parametrize("src_path", [FILE_LIGHT, JOB_LIGHT],
                         ids=["文件", "工具_作业"])
def test_native_compile_callers_no_temp_dir_error(tmp_path, src_path):
    out = str(tmp_path / (Path(src_path).stem + ".exe"))
    try:
        produced = _compile(src_path, out)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        assert OLD_ERROR not in msg, (
            "%s 仍报 创建临时目录 未定义：%s" % (Path(src_path).name, msg[-800:])
        )
        assert msg.strip()
    else:
        assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 100000


@pytest.mark.parametrize("src_path", [ENTRY_LIGHT, WEB_LIGHT],
                         ids=["总入口", "web服务器"])
def test_native_compile_consumers_no_temp_dir_error(tmp_path, src_path):
    out = str(tmp_path / (Path(src_path).stem + ".exe"))
    try:
        produced = _compile(src_path, out)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        assert OLD_ERROR not in msg, (
            "%s 仍报 创建临时目录 未定义：%s" % (Path(src_path).name, msg[-800:])
        )
        assert msg.strip()
    else:
        assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 100000


def test_python_leg_temp_dir_probe(tmp_path):
    tmp_root = tmp_path / "py_troot"
    tmp_root.mkdir(parents=True, exist_ok=True)
    probe = tmp_path / "probe_tempdir_py.light"
    probe.write_text(_PROBE, encoding="utf-8", newline="\n")
    env = _env({"TEMP": str(tmp_root), "TMP": str(tmp_root)})
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "运行.py"), str(probe)],
        capture_output=True, timeout=240, cwd=str(tmp_path), env=env,
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    a = [ln.strip()[2:] for ln in out.splitlines() if ln.strip().startswith("A=")]
    b = [ln.strip()[2:] for ln in out.splitlines() if ln.strip().startswith("B=")]
    assert a and b, out[-1200:]
    try:
        assert a[0] != b[0]
        assert os.path.isdir(a[0]) and os.path.isdir(b[0])
        assert b[0].endswith("作业")
    finally:
        for x in a + b:
            shutil.rmtree(x, ignore_errors=True)