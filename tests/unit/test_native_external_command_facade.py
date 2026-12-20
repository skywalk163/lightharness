# -*- coding: utf-8 -*-
"""T-1031 门禁：stdlib/外部命令.light 纯光明实现。

覆盖：
  1. 非 decl 0 空壳：导出面完整、实现体存在、LF 换行；
  2. 原生编译探针：执行命令 / 执行命令并获取输出 / 命令是否成功 / 命令存在 /
     工作目录 / 环境变量 / 超时 / 后台执行+等待进程 / 管道执行 / 缺失命令 /
     空管道，与 stdlib/外部命令.py 语义对齐；
  3. 超时/后台超时真的终止子进程且错误语义可读。
"""
from __future__ import annotations

import importlib.util
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
FACADE_LIGHT = os.path.join(ROOT, "stdlib", "外部命令.light")
FACADE_PY = os.path.join(ROOT, "stdlib", "外部命令.py")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402

PROBE = r'''从 外部命令 导入 执行命令, 执行命令并获取输出, 命令是否成功, 管道执行, 后台执行, 等待进程, 命令存在
段落 主():
  设 r 为 执行命令("printf 'hi'; exit 3")
  打印("A|" + 转字符串(r.返回码) + "|" + r.标准输出 + "|" + 转字符串(r.是否成功))
  设 r2 为 执行命令(["sh", "-c", "echo err 1>&2; exit 2"])
  打印("B|" + 转字符串(r2.返回码) + "|" + r2.标准错误.去除空白() + "|" + 转字符串(r2.是否成功))
  打印("C|[" + 执行命令并获取输出("printf '  out  '") + "]")
  打印("D|" + 转字符串(命令是否成功("true")) + "|" + 转字符串(命令是否成功("false")))
  打印("E|" + 转字符串(命令存在("sh")) + "|" + 转字符串(命令存在("__no_such_cmd_xyz__")))
  设 r3 为 执行命令(["pwd"], 真, "/")
  打印("F|" + r3.标准输出.去除空白())
  设 r4 为 执行命令("echo $MYVAR", 真, 空, {"MYVAR": "hello"}, 空)
  打印("G|" + r4.标准输出.去除空白())
  设 r5 为 执行命令("sleep 2", 真, 空, 空, 0.3)
  打印("H|" + 转字符串(r5.返回码) + "|" + 转字符串(r5.标准错误.查找("命令超时被终止") >= 0))
  设 p 为 后台执行("echo bg; exit 4")
  设 r6 为 等待进程(p, 5)
  打印("I|" + 转字符串(r6.返回码) + "|" + r6.标准输出.去除空白())
  设 r8 为 管道执行([["sh", "-c", "printf 'abc'"], ["tr", "a-z", "A-Z"]])
  打印("J|" + 转字符串(r8.返回码) + "|" + r8.标准输出.去除空白())
  设 r9 为 执行命令(["__no_such_cmd_xyz__"], 真)
  打印("K|" + 转字符串(r9.返回码) + "|" + r9.标准错误)
  设 p2 为 后台执行("sleep 2; echo late")
  设 r10 为 等待进程(p2, 0.3)
  打印("L|" + 转字符串(r10.返回码) + "|" + r10.标准错误)
  设 r11 为 管道执行([])
  打印("M|" + 转字符串(r11.返回码) + "|" + r11.标准错误)
  返回 0
主()
'''


def _load_py_facade():
    spec = importlib.util.spec_from_file_location("external_command_py_leg", FACADE_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_light_is_pure_implementation():
    with open(FACADE_LIGHT, encoding="utf-8") as f:
        text = f.read()
    assert "\r\n" not in text, "stdlib/外部命令.light 必须保持 LF"
    lines = [ln.strip() for ln in text.splitlines()]
    impl = [ln for ln in lines if ln.startswith("段落 ") and ln.endswith("):")
            or (ln.startswith("段落 ") and "(" in ln and "):" in ln)]
    assert len(impl) >= 10, f"疑似空壳/声明式文件，仅 {len(impl)} 个段落"
    for name in [
        "执行命令", "执行命令并获取输出", "命令是否成功", "管道执行",
        "后台执行", "等待进程", "命令存在",
    ]:
        assert any(ln.startswith(f"段落 {name}(") for ln in lines), f"缺少实现段落：{name}"
    assert "system(" in text, "应基于原生 system 内建实现进程执行"
    assert "导出 命令结果" in text


def test_native_probe_matches_python_semantics(tmp_path):
    if not dt.light_merge_stdlib():
        pytest.skip("未配置 LIGHT_MERGE（light-merge stdlib 不可用）")
    probe = tmp_path / "probe.light"
    exe = tmp_path / "probe.exe"
    probe.write_text(PROBE, encoding="utf-8", newline="\n")
    search_paths = dt.native_leg_paths(include_gate0=False)
    out = dt.compile_native_light(str(probe), str(exe), search_paths=search_paths,
                                  optimize_level=0)
    started = time.monotonic()
    result = dt.run_native(out, timeout=60)
    elapsed = time.monotonic() - started
    assert result.returncode == 0, (
        f"原生探针异常 rc={result.returncode} stderr={result.stderr[:400]!r}"
    )
    assert elapsed < 20, f"超时/后台探针应快速返回并终止子进程，实际耗时 {elapsed:.1f}s"
    rows = {}
    for line in result.stdout.splitlines():
        for prefix in "ABCDEFGHIJKLM":
            if line.startswith(prefix + "|"):
                rows[prefix] = line
                break

    py = _load_py_facade()
    if os.name == "nt":
        # 原生门面的文档边界：仅支持 POSIX /bin/sh；Windows 返回 -1 + 明确错误，
        # 不得崩溃或假成功；Python 腿在 Windows 仍按 subprocess/cmd 语义工作。
        assert rows["A"] == "A|-1||假", rows["A"]
        assert rows["B"] == "B|-1|原生外部命令门面仅支持 POSIX /bin/sh 环境|假", rows["B"]
        assert rows["C"] == "C|[]", rows["C"]
        assert rows["D"] == "D|假|假", rows["D"]
        assert rows["E"] == "E|假|假", rows["E"]
        assert rows["F"] == "F|", rows["F"]
        assert rows["G"] == "G|", rows["G"]
        assert rows["H"] == "H|-1|假", rows["H"]
        assert rows["I"] == "I|-1|", rows["I"]
        assert rows["J"] == "J|-1|", rows["J"]
        assert rows["K"] == "K|-1|原生外部命令门面仅支持 POSIX /bin/sh 环境", rows["K"]
        assert rows["L"] == "L|-1|原生外部命令门面仅支持 POSIX /bin/sh 环境", rows["L"]
        assert rows["M"] == "M|-1|命令列表为空", rows["M"]
        rw = py.执行命令(["cmd", "/c", "exit 3"])
        assert rw.返回码 == 3 and not rw.是否成功, rw
        return
    r = py.执行命令("printf 'hi'; exit 3")
    assert rows["A"] == f"A|{r.返回码}|{r.标准输出}|{py_bool(r.是否成功)}"
    r2 = py.执行命令(["sh", "-c", "echo err 1>&2; exit 2"])
    assert rows["B"] == f"B|{r2.返回码}|{r2.标准错误.strip()}|{py_bool(r2.是否成功)}"
    c_out = py.执行命令并获取输出("printf '  out  '")
    assert rows["C"] == f"C|[{c_out}]"
    assert rows["D"] == (
        f"D|{py_bool(py.命令是否成功('true'))}|{py_bool(py.命令是否成功('false'))}"
    )
    assert rows["E"] == (
        f"E|{py_bool(py.命令存在('sh'))}|"
        f"{py_bool(py.命令存在('__no_such_cmd_xyz__'))}"
    )
    r3 = py.执行命令(["pwd"], True, "/")
    assert rows["F"] == f"F|{r3.标准输出.strip()}"
    r4 = py.执行命令("echo $MYVAR", True, None, {"MYVAR": "hello"}, None)
    assert rows["G"] == f"G|{r4.标准输出.strip()}"
    assert rows["H"] == "H|-1|真"
    p = py.后台执行("echo bg; exit 4")
    r6 = py.等待进程(p, 5)
    assert rows["I"] == f"I|{r6.返回码}|{r6.标准输出.strip()}"
    r8 = py.管道执行([["sh", "-c", "printf 'abc'"], ["tr", "a-z", "A-Z"]])
    assert rows["J"] == f"J|{r8.返回码}|{r8.标准输出.strip()}"
    r9 = py.执行命令(["__no_such_cmd_xyz__"], True)
    assert rows["K"] == f"K|{r9.返回码}|{r9.标准错误}"
    assert rows["L"] == "L|-1|进程超时（0.3秒）"
    r11 = py.管道执行([])
    assert rows["M"] == f"M|{r11.返回码}|{r11.标准错误}"


def py_bool(value):
    return "真" if value else "假"
