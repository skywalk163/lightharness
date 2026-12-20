# -*- coding: utf-8 -*-
"""T-1114 门禁：lightharness stdlib/环境.light 不再是 decl 0 空壳。

## 背景
`src/web服务器.light` 在 T-1109 + fix/native-followup7 后首错前移到
`模块 '环境' ... 是 decl 0 空壳`：stdlib/环境.light 此前只有注释骨架 + 20 条导出声明，
Python 腿用同名 环境.py（214 行）。原生链（实时流 / 沙箱_*）只导入 `获取环境变量`。

## 实现（纯光明，原生腿专用）
- 前两行不写「纯光明实现」魔数 → Python 腿继续用 环境.py，行为零变化；
- 实现 6 个导出：获取环境变量（缺失→默认值；空值变量→""，空值≠缺失）、设置环境变量
  （段名与内建同名，故走内建别名 setenv 防自递归）、环境变量存在、获取所有环境变量
  （dict）、PATH列表（Windows 按 `;`，其余 `:`）、用户目录（内建 主目录）；
- 其余导出未实现且未列入导出（不再空壳声明假装实现），明细见文件头。

## 覆盖
1. 结构门禁：真实段落、导出与实现一致、LF、前两行无魔数、无 Python 生态静态导入；
2. 原生真编译 + 真跑：设置/读取/存在/缺失默认值/空值区分、环境变量全表、PATH 列表、
   用户目录；与 Python 腿（环境.py）逐项对拍；
3. Python 腿回归：钩子装好后 `import 环境` 的后备文件必须是 `.py`，.py 独有的
   `系统信息()` 可用；
4. 消费方复测：web服务器 不再报 环境 空壳；系统接口/日期时间两张前序门禁不回归。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import dual_track as dt  # noqa: E402
import native_compile_cache as ncc  # noqa: E402

pytestmark = pytest.mark.timeout(1200 if os.name == "nt" else 300)

ENV_LIGHT = os.path.join(ROOT, "stdlib", "环境.light")

EXPORTED = ("获取环境变量", "设置环境变量", "环境变量存在",
            "获取所有环境变量", "PATH列表", "用户目录")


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


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_structure_real_impl_exports_lf():
    text = Path(ENV_LIGHT).read_text(encoding="utf-8")
    raw = Path(ENV_LIGHT).read_bytes()
    assert b"\r\n" not in raw, "stdlib/环境.light 必须保持 LF 行尾"
    assert text.count("段落 ") >= 6, "环境.light 仍是空壳/段落过少"
    for name in EXPORTED:
        assert name in text, "缺少实现/导出：" + name
        assert ("段落 " + name + "(") in text, "缺少真实段落（疑似空壳）：" + name
    head = "\n".join(text.splitlines()[:2])
    assert "纯光明实现" not in head, "前两行不得含纯光明实现魔数（会遮蔽 .py 真实现）"
    for bad in ("导入 os", "import os", "导入 sys", "import sys",
                "导入 platform", "import platform"):
        assert bad not in text, "不得静态导入 Python 生态模块：" + bad
    assert b"\r\n" not in Path(__file__).read_bytes()


# ---------------------------------------------------------------------------
# 2. 原生真编译 + 真跑
# ---------------------------------------------------------------------------
_PROBE = '''从 环境 导入 获取环境变量, 设置环境变量, 环境变量存在, 获取所有环境变量, PATH列表, 用户目录

段落 主:
  设置环境变量("LH_T1114_X", "v1")
  设置环境变量("LH_T1114_EMPTY", "")
  如果 获取环境变量("LH_T1114_X", "缺省") == "v1":
    打印("G1=OK")
  否则:
    打印("G1=FAIL")
  如果 获取环境变量("LH_T1114_EMPTY", "缺省") == "":
    打印("G2=OK")
  否则:
    打印("G2=FAIL")
  如果 获取环境变量("LH_T1114_MISSING", "缺省") == "缺省":
    打印("G3=OK")
  否则:
    打印("G3=FAIL")
  如果 环境变量存在("LH_T1114_X"):
    打印("E1=Y")
  否则:
    打印("E1=N")
  如果 环境变量存在("LH_T1114_EMPTY"):
    打印("E2=Y")
  否则:
    打印("E2=N")
  如果 环境变量存在("LH_T1114_MISSING"):
    打印("E3=Y")
  否则:
    打印("E3=N")
  设 全部 为 获取所有环境变量()
  如果 全部["LH_T1114_X"] == "v1":
    打印("A1=OK")
  否则:
    打印("A1=FAIL")
  打印("A2=" + 转字符串(长(全部)))
  设 路径 为 PATH列表()
  打印("P1=" + 转字符串(长(路径)))
  打印("U1=" + 用户目录())
'''


def test_native_env_module(tmp_path):
    produced = ncc.compile_cached(
        ENV_LIGHT, str(tmp_path / "环境.exe"),
        search_paths=_native_paths(), optimize_level=0,
    )
    assert produced and os.path.isfile(produced)

    src = tmp_path / "probe_env.light"
    src.write_text(_PROBE, encoding="utf-8", newline="\n")
    exe = ncc.compile_cached(
        str(src), str(tmp_path / "probe_env.exe"),
        search_paths=_native_paths(), optimize_level=0,
    )
    proc = dt.run_native(exe, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    kv = dict(
        ln.split("=", 1) for ln in proc.stdout.splitlines() if "=" in ln
    )
    assert kv.get("G1") == "OK" and kv.get("G2") == "OK" and kv.get("G3") == "OK", kv
    assert kv.get("E1") == "Y" and kv.get("E2") == "Y" and kv.get("E3") == "N", kv
    assert kv.get("A1") == "OK", kv
    # 环境变量全表：至少覆盖继承环境 + 本探针新增的 2 个
    assert int(kv["A2"]) >= len(os.environ) + 2, kv
    # PATH 列表切分与 Python os.pathsep 一致
    assert int(kv["P1"]) == len(os.environ.get("PATH", "").split(os.pathsep)), kv
    # 用户目录与 os.path.expanduser("~") 一致
    assert kv.get("U1") == os.path.expanduser("~"), kv


# ---------------------------------------------------------------------------
# 3. Python 腿回归：环境 必须仍由 .py 提供
# ---------------------------------------------------------------------------
def test_python_leg_backing_module_is_py():
    code = (
        "import os, sys\n"
        "root = %r\n"
        "sys.path.insert(0, os.path.join(root, 'stdlib'))\n"
        "sys.path.insert(0, os.path.join(root, 'src'))\n"
        "sys.path.insert(0, os.path.join(root, 'native_stubs'))\n"
        "import _light_import_hook as h\n"
        "h.install([os.path.join(root, 'src'), os.path.join(root, 'stdlib')])\n"
        "import 环境\n"
        "print('FILE=' + 环境.__file__)\n"
        "print('SYSINFO=' + str(len(环境.系统信息()) > 0))\n"
    ) % ROOT
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, timeout=120, env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    file_line = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("FILE=")]
    assert file_line and file_line[0].endswith("环境.py"), (
        "Python 腿 环境 必须由 .py 提供真实现，实际：" + (file_line[0] if file_line else out[-500:]))
    assert "SYSINFO=True" in out, out[-800:]


# ---------------------------------------------------------------------------
# 4. 消费方复测
# ---------------------------------------------------------------------------
def test_web_server_no_longer_blocked_by_env_shell(tmp_path):
    out = tmp_path / "web服务器.exe"
    try:
        produced = ncc.compile_cached(
            os.path.join(ROOT, "src", "web服务器.light"), str(out),
            search_paths=_native_paths(), optimize_level=0,
        )
    except Exception as exc:  # noqa: BLE001 - 如实断言首错前移
        msg = str(exc)
        assert "环境" not in msg, "web服务器 仍卡 环境 空壳：" + msg[-800:]
        assert ("decl 0 空壳" in msg or "未定义的段落" in msg
                or type(exc).__name__ == "NativeImportError"), msg[-800:]
    else:
        assert produced and os.path.getsize(produced) > 100 * 1024
