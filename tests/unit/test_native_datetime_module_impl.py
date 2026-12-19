# -*- coding: utf-8 -*-
"""T-1109 门禁：lightharness stdlib/日期时间.light 补真实纯光明实现。

## 背景
`stdlib/日期时间.light` 此前是 294 行注释骨架 + 导出声明，没有任何 `段落/类`
→ 原生编译器判 `decl 0 空壳`，`src/web服务器.light` 首错卡在
`模块 '日期时间' ... 是 decl 0 空壳`。

## 实现
- 只实现「Unix 时间戳 → 本地时间字符串」这一片：
  `时间戳转字符串` / `时间戳转字符串友好` / `时间戳转ISO8601` / `格式化时间戳` /
  `判断闰年` / `获取月份天数` / `当前时间戳`；其余 100+ 导出未实现且未列入导出
  （不再用空壳声明假装实现，明细见文件头与回报）。
- 本地时区经 `从 time 导入 time, localtime`（原生腿=light 纯光明 time.light，
  底层 dv_format_time 本地时区；Python 腿=CPython time）。
- **前两行不含「纯光明实现」魔数**：导入钩子在同名 .py 存在时让位，Python 腿继续用
  1600 行的 `日期时间.py`，能力零缩水（本测试用 .py 独有函数 + `__file__` 钉住）。

## 覆盖
1. 结构门禁：真实段落、导出名、LF、无 Python 生态静态导入、前两行无魔数；
2. 原生真编译 + 真跑：时间戳矩阵（0 / 1700000000 / 闰年边界 / -1 / 小数秒）×
   格式矩阵（`%Y-%m-%d %H:%M:%S`、`%H:%M:%S`、中文、`%y %j %w %I %p %f`、`%%`）
   与 `datetime.datetime.fromtimestamp(ts).strftime(fmt)` 逐条对拍；友好字符串、
   ISO8601、判断闰年 / 获取月份天数 对拍；未知指令按文档原样保留；
3. Python 腿回归：`import 日期时间` 的后备文件必须是 `.py`，.py 独有函数可用。
"""
from __future__ import annotations

import datetime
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

DT_LIGHT = os.path.join(ROOT, "stdlib", "日期时间.light")

EXPORTED = (
    "时间戳转字符串", "时间戳转字符串友好", "时间戳转ISO8601", "格式化时间戳",
    "判断闰年", "获取月份天数", "当前时间戳",
)


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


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


def _run_native_probe(probe_text, tmp_path):
    src = tmp_path / "probe_dt.light"
    src.write_text(probe_text, encoding="utf-8", newline="\n")
    exe = tmp_path / "probe_dt.exe"
    produced = dt.compile_native_light(
        str(src), str(exe), search_paths=_native_paths(), optimize_level=0,
    )
    assert produced and os.path.isfile(produced)
    proc = dt.run_native(produced, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_structure_real_impl_exports_lf_no_python_import():
    text = _read(DT_LIGHT)
    raw = Path(DT_LIGHT).read_bytes()
    assert b"\r\n" not in raw, "stdlib/日期时间.light 必须保持 LF 行尾"
    # 不是 decl 0 空壳：有真实段落实现
    assert text.count("段落 ") >= 8, "日期时间.light 仍是空壳/段落过少"
    for name in EXPORTED:
        assert name in text, "缺少实现/导出：" + name
        assert ("段落 " + name + "(") in text, "缺少真实段落（疑似空壳）：" + name
    # Python 腿口径：前两行不得出现「纯光明实现」魔数（否则会遮蔽 日期时间.py）
    head = "\n".join(text.splitlines()[:2])
    assert "纯光明实现" not in head, "前两行不得含纯光明实现魔数（会遮蔽 .py 真实现）"
    # 零 Python 生态静态导入：只允许从纯光明 time 门面取 time/localtime
    assert "从 time 导入 time, localtime" in text
    for bad in ("导入 datetime", "import datetime", "导入 os", "import os",
                "导入 sys", "import sys", "from datetime"):
        assert bad not in text, "不得静态导入 Python 生态模块：" + bad
    assert b"\r\n" not in Path(__file__).read_bytes()


# ---------------------------------------------------------------------------
# 2. 原生真跑 vs Python datetime
# ---------------------------------------------------------------------------
_FMT_CASES = [
    (0, "%Y-%m-%d %H:%M:%S"),
    (1700000000, "%Y-%m-%d %H:%M:%S"),
    (1709164800, "%Y-%m-%d %H:%M:%S"),          # 2024-02-29 闰年边界
    (-1, "%Y-%m-%d %H:%M:%S"),
    (1700000000, "%H:%M:%S"),
    (1700000000, "%Y年%m月%d日 %H:%M:%S"),
    (1700000000, "%Y/%m/%d %y %j %w %I %p %f"),
    (1700000000.25, "%Y-%m-%d %H:%M:%S %f"),
    (0.5, "%H:%M:%S"),
    (1700000000, "100%%"),
]

_ISO_CASES = [0, 1700000000, 1709164800, -1, 1700000000.25, 0.5, 1700000000.9999999]

_FRIENDLY_CASES = [0, 1700000000, 1709164800, -1]


def _py_local_dt(ts):
    """本地时区 datetime；Windows 的 fromtimestamp 不支持负时间戳，按 ts=0 的本地偏移外推。"""
    try:
        return datetime.datetime.fromtimestamp(ts)
    except (OSError, OverflowError):
        epoch = datetime.datetime(1970, 1, 1)
        offset = datetime.datetime.fromtimestamp(0) - epoch
        return epoch + datetime.timedelta(seconds=ts) + offset


def _py_strftime(ts, fmt):
    return _py_local_dt(ts).strftime(fmt)


def test_native_timestamp_to_string_matches_python(tmp_path):
    lines = []
    expected = {}
    for i, (ts, fmt) in enumerate(_FMT_CASES):
        key = "K%d" % i
        lines.append('  打印("%s=" + 时间戳转字符串(%r, "%s"))' % (key, ts, fmt))
        expected[key] = "K%d=%s" % (i, _py_strftime(ts, fmt))
    for i, ts in enumerate(_ISO_CASES):
        key = "I%d" % i
        lines.append('  打印("%s=" + 时间戳转ISO8601(%r))' % (key, ts))
        expected[key] = "I%d=%s" % (i, _py_local_dt(ts).isoformat())
    for i, ts in enumerate(_FRIENDLY_CASES):
        key = "F%d" % i
        lines.append('  打印("%s=" + 时间戳转字符串友好(%r))' % (key, ts))
        expected[key] = "F%d=%s" % (i, _py_strftime(ts, "%Y年%m月%d日 %H:%M:%S"))
        key2 = "N%d" % i
        lines.append('  打印("%s=" + 时间戳转字符串友好(%r, 假))' % (key2, ts))
        expected[key2] = "N%d=%s" % (i, _py_strftime(ts, "%Y年%m月%d日"))
    lines.append('  打印("Y1=" + 转字符串(判断闰年(2024)) + "|" + 转字符串(判断闰年(2023)))')
    expected["Y1"] = "Y1=真|假"
    lines.append('  打印("Y2=" + 转字符串(获取月份天数(2024, 2)) + "|" + 转字符串(获取月份天数(2023, 2)))')
    expected["Y2"] = "Y2=29|28"
    lines.append('  打印("Y3=" + 格式化时间戳(1700000000, "%d/%m/%Y"))')
    expected["Y3"] = "Y3=" + _py_strftime(1700000000, "%d/%m/%Y")
    # 未知指令：文档约定原样保留（不依赖平台 strftime 差异）
    lines.append('  打印("Y4=" + 时间戳转字符串(1700000000, "%Q"))')
    expected["Y4"] = "Y4=%Q"

    probe = (
        "从 日期时间 导入 时间戳转字符串, 时间戳转字符串友好, 时间戳转ISO8601, "
        "格式化时间戳, 判断闰年, 获取月份天数\n\n段落 主:\n"
        + "\n".join(lines) + "\n\n主()\n"
    )
    got = _run_native_probe(probe, tmp_path)
    assert len(got) == len(expected), got
    for line in got:
        key = line.split("=", 1)[0]
        assert key in expected, line
        assert line == expected[key], "对拍不一致：%r != %r" % (line, expected[key])


# ---------------------------------------------------------------------------
# 3. Python 腿回归：日期时间 必须仍由 .py 提供
# ---------------------------------------------------------------------------
def test_python_leg_backing_module_is_py_not_lightharness_facade():
    code = (
        "import os, sys\n"
        "root = %r\n"
        "sys.path.insert(0, os.path.join(root, 'stdlib'))\n"
        "sys.path.insert(0, os.path.join(root, 'src'))\n"
        "sys.path.insert(0, os.path.join(root, 'native_stubs'))\n"
        "import _light_import_hook as h\n"
        "h.install([os.path.join(root, 'src'), os.path.join(root, 'stdlib')])\n"
        "import 日期时间\n"
        "print('FILE=' + 日期时间.__file__)\n"
        "print('ISO=' + 日期时间.解析ISO8601('2023-11-15T06:13:20').格式化('%%Y-%%m-%%d'))\n"
    ) % ROOT
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, timeout=120, env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    file_line = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("FILE=")]
    assert file_line and file_line[0].endswith("日期时间.py"), (
        "Python 腿 日期时间 必须由 .py 提供真实现，实际：" + (file_line[0] if file_line else out[-500:]))
    assert "ISO=2023-11-15" in out, ".py 独有能力（解析ISO8601）不回归：" + out[-800:]
