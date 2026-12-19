# -*- coding: utf-8 -*-
"""遗留收口：lightharness stdlib/系统接口.light 不再是 decl 0 空壳。

## 背景
`src/web服务器.light` 在 T-1109 后首错前移到
`模块 '系统接口' ... 是 decl 0 空壳`：stdlib/系统接口.light 此前只有注释骨架与
导出声明（0 段落/0 类），Python 腿用同名 系统接口.py（437 行）。
web服务器 只从该模块导入 `切换工作目录, 是绝对路径`。

## 实现（纯光明，原生腿专用）
- 前两行不写「纯光明实现」魔数 → Python 腿继续用 系统接口.py，行为零变化；
- 实现 `切换工作目录`（委托原生内建 切换目录）与 `是绝对路径`（`/`、`\\` 前缀
  或 `X:` 盘符，对齐 os.path.isabs 常见形态）；
- 其余 60+ 导出未实现且未列入导出（不再空壳声明假装实现），明细见文件头。

## 覆盖
1. 结构门禁：真实段落、导出、LF、前两行无魔数；
2. 原生真编译+真跑：切换工作目录后 当前目录() 等于 realpath(目标) 并可还原；
   是绝对路径 对 `/tmp`、`tmp/x`、空串、`C:/x`；
3. Python 腿：钩子装好后 `import 系统接口` 的后备文件必须是 `.py`，.py 独有能力可用；
4. 消费方复测：代理工具集/代理运行时 COMPILE_OK；web服务器 不再报 系统接口 空壳。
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

SYSIF = os.path.join(ROOT, "stdlib", "系统接口.light")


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


def _compile(src, out):
    return dt.compile_native_light(
        src, out, search_paths=_native_paths(), optimize_level=0,
    )


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_structure_real_impl_exports_lf():
    text = Path(SYSIF).read_text(encoding="utf-8")
    raw = Path(SYSIF).read_bytes()
    assert b"\r\n" not in raw, "stdlib/系统接口.light 必须保持 LF 行尾"
    assert text.count("段落 ") >= 2, "系统接口.light 仍是空壳"
    assert "导出 切换工作目录 是绝对路径" in text
    assert "段落 切换工作目录(路径):" in text and "切换目录(路径)" in text
    assert "段落 是绝对路径(路径):" in text
    head = "\n".join(text.splitlines()[:2])
    assert "纯光明实现" not in head, "前两行不得含纯光明实现魔数（会遮蔽 .py 真实现）"
    for bad in ("导入 os", "import os", "导入 sys", "import sys"):
        assert bad not in text
    assert b"\r\n" not in Path(__file__).read_bytes()


# ---------------------------------------------------------------------------
# 2. 原生真编译 + 真跑
# ---------------------------------------------------------------------------
def test_native_system_interface_facade(tmp_path):
    produced = _compile(SYSIF, str(tmp_path / "系统接口.exe"))
    assert produced and os.path.isfile(produced)

    target = tmp_path / "sysif_dir"
    target.mkdir()
    real = os.path.realpath(str(target))
    # 嵌入 .light 字符串字面量：Windows 路径含反斜杠，需转义（否则 \t 等被当转义序列）
    real_src = real.replace("\\", "\\\\")
    probe = tmp_path / "probe_sysif.light"
    probe.write_text(
        '从 系统接口 导入 切换工作目录, 是绝对路径\n\n'
        '段落 主:\n'
        '  打印("A1=" + 转字符串(是绝对路径("/tmp")))\n'
        '  打印("A2=" + 转字符串(是绝对路径("tmp/x")))\n'
        '  打印("A3=" + 转字符串(是绝对路径("")))\n'
        '  打印("A4=" + 转字符串(是绝对路径("C:/x")))\n'
        '  设 原 为 当前目录()\n'
        '  切换工作目录("%s")\n'
        '  打印("C1=" + 转字符串(当前目录() == "%s"))\n'
        '  切换工作目录(原)\n'
        '  打印("C2=" + 转字符串(当前目录() == 原))\n\n'
        '主()\n' % (real_src, real_src),
        encoding="utf-8", newline="\n",
    )
    exe = _compile(str(probe), str(tmp_path / "probe_sysif.exe"))
    proc = dt.run_native(exe, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    assert lines == ["A1=真", "A2=假", "A3=假", "A4=真", "C1=真", "C2=真"], lines
    # POSIX 三例与 os.path.isabs 对拍（`C:/x` 的平台差异见文件头说明）
    if os.name != "nt":
        assert os.path.isabs("/tmp") is True
        assert os.path.isabs("tmp/x") is False
        assert os.path.isabs("") is False
    else:
        assert os.path.isabs("C:/x") is True
        assert os.path.isabs("tmp/x") is False


# ---------------------------------------------------------------------------
# 3. Python 腿回归：系统接口 必须仍由 .py 提供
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
        "import 系统接口\n"
        "print('FILE=' + 系统接口.__file__)\n"
        "print('ENV=' + str(len(系统接口.获取环境变量('PATH')) > 0))\n"
    ) % ROOT
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, timeout=120, env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    file_line = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("FILE=")]
    assert file_line and file_line[0].endswith("系统接口.py"), (
        "Python 腿 系统接口 必须由 .py 提供真实现，实际：" + (file_line[0] if file_line else out[-500:]))
    assert "ENV=True" in out, out[-800:]


# ---------------------------------------------------------------------------
# 4. 消费方复测
# ---------------------------------------------------------------------------
# T-1114：环境/日期时间门面落地后原生链编译更深（web服务器 经 环境→…），
# 本用例串行编译 3 个大文件会超过 pytest.ini 的 60s 全局硬超时（实测 ~65s），
# 这里单独放宽到 180s；不改变任何断言口径。
@pytest.mark.timeout(180)
def test_consumers_compile_past_known_gaps(tmp_path):
    for rel, min_size in (("stdlib/代理工具集.light", 100 * 1024),
                          ("stdlib/代理运行时.light", 100 * 1024)):
        out = tmp_path / (os.path.basename(rel) + ".exe")
        produced = _compile(os.path.join(ROOT, rel), str(out))
        assert produced and os.path.getsize(produced) > min_size, rel

    out = tmp_path / "web服务器.exe"
    try:
        produced = _compile(os.path.join(ROOT, "src", "web服务器.light"), str(out))
    except Exception as exc:  # noqa: BLE001 - 如实断言首错前移
        msg = str(exc)
        assert "系统接口" not in msg, "web服务器 仍卡 系统接口 空壳：" + msg[-800:]
        assert ("decl 0 空壳" in msg or "未定义的段落" in msg
                or type(exc).__name__ == "NativeImportError"), msg[-800:]
    else:
        assert produced and os.path.getsize(produced) > 100 * 1024
