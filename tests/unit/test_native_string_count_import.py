# -*- coding: utf-8 -*-
"""T-1119 门禁：补齐 lightharness 字符串计数导入缺口（e2b配套/应用补丁/路径规则）。

## 背景
T-1117 之后，总入口/web服务器 原生编译首错前移到 `未定义的段落：字符串计数`。
内置核心字符串 已实现/导出 字符串计数，但 3 个调用方缺显式导入：
  - src/e2b配套.light:417,418,469
  - src/应用补丁.light:61
  - src/路径规则.light:322,329
同时补齐同文件实测缺导入：e2b配套 `替换字符串次数`；应用补丁 `截取`、`去除右侧空白`。

## 覆盖
1. 结构/LF 门禁；
2. 原生探针真编译真跑 `字符串计数`；
3. 3 个调用方原生编译通过；
4. 总入口/web服务器消费方复测不再报 `字符串计数`（允许首错前移，如实记录）；
5. Python 腿运行.py 探针回归。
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
TARGETS = [
    os.path.join(ROOT, "src", "e2b配套.light"),
    os.path.join(ROOT, "src", "应用补丁.light"),
    os.path.join(ROOT, "src", "路径规则.light"),
]
ENTRY_LIGHT = os.path.join(ROOT, "src", "总入口.light")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")
OLD_ERROR = "未定义的段落：字符串计数"

_PROBE = '''从 内置核心字符串 导入 字符串计数
从 内置核心转换 导入 转字符串

段落 主:
  打印("A=" + 转字符串(字符串计数("a\\nb\\nc\\n", "\\n")))
  打印("B=" + 转字符串(字符串计数("aaaa", "aa")))
  打印("C=" + 转字符串(字符串计数("abc", "z")))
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


def test_structure_imports_and_lf():
    for p in TARGETS:
        text = Path(p).read_text(encoding="utf-8")
        lines = [ln.strip() for ln in text.splitlines()
                 if ln.strip().startswith("从 内置核心字符串 导入")]
        assert any("字符串计数" in ln for ln in lines), (
            "%s 缺少 `从 内置核心字符串 导入 ... 字符串计数`" % Path(p).name
        )
        assert "字符串计数(" in text
    core = Path(CORE_STR_LIGHT).read_text(encoding="utf-8")
    assert any(ln.strip().startswith("导出 ") and "字符串计数" in ln
               for ln in core.splitlines())
    assert "段落 字符串计数(" in core
    for p in TARGETS + [CORE_STR_LIGHT, __file__]:
        _assert_lf(p)


def test_native_probe_string_count_true_compile_and_run(tmp_path):
    src = tmp_path / "probe_count.light"
    src.write_text(_PROBE, encoding="utf-8", newline="\n")
    exe = _compile(str(src), str(tmp_path / "probe_count.exe"))
    assert exe and os.path.isfile(exe)
    proc = dt.run_native(exe, timeout=120)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-1500:]
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    assert lines == ["A=3", "B=2", "C=0"], lines


@pytest.mark.parametrize("src_path", TARGETS, ids=lambda p: Path(p).stem)
def test_native_compile_targets_pass(tmp_path, src_path):
    out = str(tmp_path / (Path(src_path).stem + ".exe"))
    produced = _compile(src_path, out)
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 100000


@pytest.mark.parametrize("src_path", [ENTRY_LIGHT, WEB_LIGHT],
                         ids=["总入口", "web服务器"])
def test_native_compile_consumers_no_string_count_error(tmp_path, src_path):
    out = str(tmp_path / (Path(src_path).stem + ".exe"))
    try:
        produced = _compile(src_path, out)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        assert OLD_ERROR not in msg, (
            "%s 仍报 字符串计数 未定义：%s" % (Path(src_path).name, msg[-800:])
        )
        assert msg.strip()
    else:
        assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 100000


def test_python_leg_string_count_probe(tmp_path):
    probe = tmp_path / "probe_count_py.light"
    probe.write_text(_PROBE, encoding="utf-8", newline="\n")
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "运行.py"), str(probe)],
        capture_output=True, timeout=240, cwd=str(tmp_path), env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    assert "A=3" in out and "B=2" in out and "C=0" in out, out[-1200:]