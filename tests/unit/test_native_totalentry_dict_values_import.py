# -*- coding: utf-8 -*-
"""T-1116 门禁：总入口.light 补齐 内置核心字典.字典值列表 导入。

## 背景
批 A 复跑（2026-12-19 晚间）中 `src/总入口.light` 原生编译失败：
`未定义的段落：字典值列表`。`stdlib/内置核心字典.light:32` 已有实现并导出，
但 `src/总入口.light:63` 的 `从 内置核心字典 导入 ...` 漏了 `字典值列表`；
`src/代理团队.light:188` 等调用方因此原生腿找不到名字（Python 腿靠
`stdlib/builtins.py:904` 全局内建兜底）。

## 修复
`src/总入口.light:63` 导入列表补上 `字典值列表`（最小改动，保持单行风格）。
代理团队.light 未改（实测总入口原生首错已前移，无需给代理团队补导入）。

## 覆盖
1. 结构门禁：总入口 导入行含 字典值列表 且原导入名不缩水；内置核心字典
   仍导出/实现 字典值列表；保持 LF；
2. 原生编译 总入口.light：不再出现 `未定义的段落：字典值列表`；当前首错
   如实前移到 `未定义的段落：字符串对齐右`（新缺口，待后续卡），若日后编译
   通过则断言产物体积；
3. Python 腿回归：运行.py 探针经 内置核心字典.字典值列表 求和；导入钩子下
   内置核心字典 仍走 .light 本源；src/总入口.py 不存在（Python 腿走 .light）；
4. 原生探针：`从 内置核心字典 导入 字典值列表` 名字解析 + 原生编译通过
   + 运行期返回真实值（T-1340 修掉 字典值列表 的 list()/.values() 原生缺口后，
   LEN=2、SUM=3 与 Python 腿一致）；
5. 消费方复测：`src/web服务器.light` 不再报 字典值列表（T-1115 已补 读取行，
   复测结果如实断言当前状态）。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
for _p in (NATIVE_STUBS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import dual_track as dt  # noqa: E402
import native_compile_cache as ncc  # noqa: E402

pytestmark = pytest.mark.timeout(1200 if os.name == "nt" else 300)

ENTRY_LIGHT = os.path.join(ROOT, "src", "总入口.light")
TEAM_LIGHT = os.path.join(ROOT, "src", "代理团队.light")
DICT_LIGHT = os.path.join(ROOT, "stdlib", "内置核心字典.light")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")

# 2026-12-19 实测：字典值列表 消除后，总入口 原生首错前移到下一缺口（待后续卡）
NEW_FIRST_ERROR = "未定义的段落：字符串对齐右"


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
    else:
        assert b"\r\n" not in raw


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_structure_import_exports_and_lf():
    entry = Path(ENTRY_LIGHT).read_text(encoding="utf-8")
    import_lines = [ln.strip() for ln in entry.splitlines()
                    if ln.strip().startswith("从 内置核心字典 导入")]
    assert len(import_lines) == 1, import_lines
    imp = import_lines[0]
    names = [x.strip() for x in imp.split("导入", 1)[1].rstrip("。").split(",")]
    assert "字典值列表" in names, "总入口.light 导入行缺少 字典值列表: " + imp
    # 原导入名不得缩水
    for keep in ("字典键列表", "字典包含键", "字典获取"):
        assert keep in names, "总入口.light 导入面缩水，缺 " + keep
    # 导入面不缩水：总入口 为入口模块（无 导出 行），保持全部 38 条导入声明
    n_imports = sum(1 for ln in entry.splitlines()
                    if ln.strip().startswith("从 ") or ln.strip().startswith("导入 "))
    assert n_imports >= 38, "总入口.light 导入声明异常缩水: %d" % n_imports

    d = Path(DICT_LIGHT).read_text(encoding="utf-8")
    export_line = [ln for ln in d.splitlines() if ln.strip().startswith("导出 ")]
    assert export_line and "字典值列表" in export_line[0], "内置核心字典 导出缺 字典值列表"
    assert "段落 字典值列表(" in d, "内置核心字典 缺 字典值列表 实现段落"
    impl_start = d.find("段落 字典值列表(")
    impl_end = d.find("段落 字典项列表(")
    assert impl_end > impl_start
    impl = d[impl_start:impl_end]
    assert "遍历 键 之 映射:" in impl and "结果.追加(映射[键])" in impl, (
        "字典值列表 应为遍历键构造的纯光明实现（T-1340）：" + impl
    )
    assert "list(" not in impl and "values()" not in impl, (
        "字典值列表 不得回退到原生 list()/.values() 缺口：" + impl
    )

    for p in (ENTRY_LIGHT, DICT_LIGHT, __file__):
        _assert_lf(p)


# ---------------------------------------------------------------------------
# 2. 原生编译 总入口.light：旧首错消除、新首错如实钉住
# ---------------------------------------------------------------------------
def test_native_compile_totalentry_dict_values_gap_closed(tmp_path):
    out = str(tmp_path / "总入口.exe")
    try:
        produced = ncc.compile_cached(
            ENTRY_LIGHT, out, search_paths=_native_paths(), optimize_level=0,
        )
    except Exception as exc:  # noqa: BLE001 - 如实断言首错前移
        msg = str(exc)
        assert "未定义的段落：字典值列表" not in msg, (
            "总入口 仍报 字典值列表 未定义：" + msg[-800:]
        )
        assert NEW_FIRST_ERROR in msg, (
            "总入口 首错不在预期（字典值列表已消除；预期新首错 %s）：%s"
            % (NEW_FIRST_ERROR, msg[-800:])
        )
        assert type(exc).__name__ == "NotImplementedError", type(exc).__name__
    else:
        assert os.path.isfile(produced) and os.path.getsize(produced) > 100000


# ---------------------------------------------------------------------------
# 3. Python 腿回归
# ---------------------------------------------------------------------------
_PROBE = '''从 内置核心字典 导入 字典值列表

段落 主:
  设 表 为 {"a": 1, "b": 2}
  设 值 为 字典值列表(表)
  设 和 为 0
  遍历 项 之 值:
    设 和 为 和 + 项
  打印("LEN=" + 转字符串(长(值)))
  打印("SUM=" + 转字符串(和))
'''


def test_python_leg_dict_values_still_works(tmp_path):
    # 总入口 无同名 .py（Python 腿走 .light 本源）
    assert not os.path.exists(os.path.join(ROOT, "src", "总入口.py"))
    assert os.path.isfile(ENTRY_LIGHT)

    probe = tmp_path / "probe_dict_values.light"
    probe.write_text(_PROBE, encoding="utf-8", newline="\n")
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "运行.py"), str(probe)],
        capture_output=True, timeout=240, cwd=str(tmp_path), env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    # 运行.py 的 stdout 可能带额外日志，按 key=value 行宽松解析
    kv = {}
    for ln in out.splitlines():
        if "=" in ln and not ln.startswith(" "):
            k, v = ln.split("=", 1)
            kv[k.strip()] = v.strip()
    assert kv.get("LEN") == "2", out[-1200:]
    assert kv.get("SUM") == "3", out[-1200:]


def test_python_leg_hook_resolves_core_dict_light():
    lm = dt.light_merge_root()
    code = (
        "import os, sys\n"
        "root = %r\n"
        "lm = %r\n"
        "if lm:\n"
        "    sys.path.insert(0, os.path.join(lm, 'src'))\n"
        "    sys.path.insert(0, os.path.join(lm, 'antlrparser'))\n"
        "sys.path.insert(0, os.path.join(root, 'stdlib'))\n"
        "sys.path.insert(0, os.path.join(root, 'src'))\n"
        "sys.path.insert(0, os.path.join(root, 'native_stubs'))\n"
        "import _light_import_hook as h\n"
        "h.install([os.path.join(root, 'src'), os.path.join(root, 'stdlib')])\n"
        "import 内置核心字典\n"
        "print('FILE=' + 内置核心字典.__file__)\n"
        "print('N=' + str(len(内置核心字典.字典值列表({'a': 1, 'b': 2}))))\n"
    ) % (ROOT, lm)
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, timeout=120, env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    file_line = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("FILE=")]
    assert file_line and file_line[0].endswith("内置核心字典.light"), (
        "Python 腿 内置核心字典 应走 .light 本源，实际：" + (file_line[0] if file_line else out[-500:])
    )
    assert "N=2" in out, out[-800:]


# ---------------------------------------------------------------------------
# 4. 原生探针：`从 内置核心字典 导入 字典值列表` 名字解析 + 编译通过
#    （只验导入链可编译；运行期语义如实记录，不强求：见 docstring）
# ---------------------------------------------------------------------------
def test_native_probe_dict_values_import_compiles(tmp_path):
    """T-1116 可选小探针：编译 `从 内置核心字典 导入 字典值列表` 并调用。

    历史（2026-12-19）运行期 `字典值列表({"a":1,"b":2})` 返回 `[null]`（LEN=1），
    根因是 `list(...)` 与原生 `表.values()` 缺口；T-1340 改为遍历键构造后，
    原生运行期应返回真实值：LEN=2、SUM=3，与 Python 腿一致。
    """
    src = tmp_path / "probe_dict_values.light"
    src.write_text(_PROBE, encoding="utf-8", newline="\n")
    exe = ncc.compile_cached(
        str(src), str(tmp_path / "probe_dict_values.exe"),
        search_paths=_native_paths(), optimize_level=0,
    )
    assert os.path.isfile(exe) and os.path.getsize(exe) > 0
    proc = dt.run_native(exe, timeout=120)
    out = (proc.stdout or "") + (proc.stderr or "")
    assert proc.returncode == 0, out[-1200:]
    kv = {}
    for ln in out.splitlines():
        if "=" in ln and not ln.startswith(" "):
            k, v = ln.split("=", 1)
            kv[k.strip()] = v.strip()
    assert kv.get("LEN") == "2", out[-1200:]
    assert kv.get("SUM") == "3", out[-1200:]


# ---------------------------------------------------------------------------
# 5. 消费方复测：web服务器.light
# ---------------------------------------------------------------------------
def test_native_compile_web_server_no_dict_values_error(tmp_path):
    out = str(tmp_path / "web服务器.exe")
    try:
        produced = ncc.compile_cached(
            WEB_LIGHT, out, search_paths=_native_paths(), optimize_level=0,
        )
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        assert "未定义的段落：字典值列表" not in msg, msg[-800:]
        assert "未定义的段落：读取行" not in msg, (
            "T-1115 已补 读取行，web服务器 不应再报 读取行：" + msg[-800:]
        )
        # 旧首错（字典值列表/读取行）均已消除，当前如实前移到 字符串对齐右
        assert NEW_FIRST_ERROR in msg, msg[-800:]
    else:
        assert os.path.isfile(produced) and os.path.getsize(produced) > 100000