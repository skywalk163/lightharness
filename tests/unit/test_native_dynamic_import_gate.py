# -*- coding: utf-8 -*-
"""T-1106 门禁：解耦「模块 '_动态加载' 在原生腿不可用」。

## 方案（实测选择）
新增纯光明门面 `src/_动态加载.light`，只导出 `加载为模块`：
- Python 腿：**同名 .py 优先**。`stdlib/_light_import_hook.py` 的 LightFinder 规则是
  「同名 .py 存在且 .light 未在前两行声明『纯光明实现』时让位给 .py」，因此门面在
  Python 腿不参与导入，`加载为模块` 仍由 `src/_动态加载.py` 真实现，
  插件启停 / 生产挂载门面的真加载行为零变化（本测试用探针 + 后备文件断言钉住）。
- 原生腿：编译器「.light 优先于 .py」解析到门面；原生运行时无嵌入编译器，做不到
  运行时编译任意 .light，门面明确抛 `运行时错误`（不返回空模块、不假装成功）。

## 覆盖
1. 结构门禁：门面非空壳、导出 加载为模块、前两行不得含「纯光明实现」、LF；
2. 原生真编译：门面自身、导入门面的探针、插件启停、生产挂载 → COMPILE_OK；
   总入口 / web服务器 不再因 `_动态加载` 报 NativeImportError（首错前移如实断言）；
3. Python 腿：`运行.py` 探针经 `从 _动态加载 导入 加载为模块` 真加载临时 .light；
   钩子安装后 `import _动态加载` 的后备文件必须是 `.py`（防门面遮蔽真实现）。
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
TOOLS = os.path.join(ROOT, "tools")
for _p in (NATIVE_STUBS, TOOLS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import dual_track as dt  # noqa: E402
import native_compile_cache as ncc  # noqa: E402

pytestmark = pytest.mark.timeout(1200 if os.name == "nt" else 300)

FACADE = os.path.join(ROOT, "src", "_动态加载.light")
PLUGIN_TOGGLE = os.path.join(ROOT, "src", "插件启停.light")
PRODUCTION_MOUNT = os.path.join(ROOT, "src", "生产挂载.light")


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
    return ncc.compile_cached(
        src, out, search_paths=_native_paths(), optimize_level=0,
    )


def _compile_rel(rel, tmp_path):
    out = os.path.join(str(tmp_path), os.path.basename(rel).replace(".light", ".exe"))
    try:
        produced = _compile(os.path.join(ROOT, rel), out)
    except Exception as exc:  # noqa: BLE001 - 需要按类型/文案断言首错
        return "COMPILE_FAIL", exc
    return "COMPILE_OK", produced


# ---------------------------------------------------------------- 1. 结构门禁
def test_structure_facade_is_real_and_not_shadowing():
    assert os.path.isfile(FACADE), "缺少纯光明门面 src/_动态加载.light"
    raw = Path(FACADE).read_bytes()
    assert b"\r\n" not in raw, "src/_动态加载.light 必须保持 LF 行尾"
    text = raw.decode("utf-8")
    # 非空壳：真实段落 + 导出 + 明确不可用错误
    assert "段落 加载为模块(light_path):" in text, "门面缺 加载为模块 实现（疑似空壳）"
    assert "导出 加载为模块" in text
    assert "运行时错误(" in text and "原生腿" in text, "原生腿必须明确抛可读错误"
    assert "返回 空" not in text, "不得退化成静默返回空模块"
    # 红线：前两行不得含「纯光明实现」，否则 Python 腿会被门面遮蔽（钩子规则）
    head = "\n".join(text.splitlines()[:2])
    assert "纯光明实现" not in head, "门面前两行不得出现「纯光明实现」魔数"
    # 零 Python 生态静态导入
    for bad in ("导入 os", "导入 sys", "导入 importlib", "import os", "import sys", "import importlib"):
        assert bad not in text, "门面不得静态导入 Python 生态模块：" + bad
    # 消费方仍从 _动态加载 导入 加载为模块
    for path in (PLUGIN_TOGGLE, PRODUCTION_MOUNT):
        src = Path(path).read_text(encoding="utf-8")
        assert "从 _动态加载 导入 加载为模块" in src, path + " 导入关系被改动"
    assert b"\r\n" not in Path(__file__).read_bytes()


# ---------------------------------------------------------------- 2. 原生真编译
def test_native_facade_and_probe_compile(tmp_path):
    produced = _compile(FACADE, str(tmp_path / "dyn_facade.exe"))
    assert produced and os.path.isfile(produced)
    assert os.path.getsize(produced) > 100 * 1024, "门面原生可执行体过小，疑似空壳"

    probe = tmp_path / "probe_dyn_import.light"
    probe.write_text(
        '从 _动态加载 导入 加载为模块\n'
        '段落 主():\n'
        '  打印("PROBE_OK")\n'
        '主()\n',
        encoding="utf-8", newline="\n",
    )
    produced = _compile(str(probe), str(tmp_path / "probe_dyn_import.exe"))
    assert produced and os.path.isfile(produced), "导入 _动态加载 的探针应原生编译通过"


def test_native_plugin_toggle_and_production_mount_compile(tmp_path):
    for rel, exe in ((PLUGIN_TOGGLE, "插件启停.exe"), (PRODUCTION_MOUNT, "生产挂载.exe")):
        kind, got = _compile_rel(rel, tmp_path)
        assert kind == "COMPILE_OK", "%s 原生编译失败：%s" % (rel, got)
        assert os.path.getsize(got) > 100 * 1024, rel + " 原生可执行体过小"


@pytest.mark.timeout(1800 if os.name == "nt" else 600)
def test_native_entries_no_longer_blocked_by_dynamic_import(tmp_path):
    for rel in ("src/总入口.light", "src/web服务器.light"):
        kind, got = _compile_rel(rel, tmp_path)
        if kind == "COMPILE_OK":
            assert os.path.getsize(got) > 100000, rel + " 原生可执行体过小"
            continue
        msg = str(got)
        assert type(got).__name__ != "NativeImportError" or "动态加载" not in msg, (
            rel + " 仍因 _动态加载 报 NativeImportError：" + msg[-800:]
        )
        assert "_动态加载" not in msg, (
            rel + " 首错仍归因 _动态加载：" + msg[-800:]
        )
        # 如实记录（不 skip/xfail）：首错已前移到下一处导入/内建缺口。
        assert ("未定义的段落" in msg or "NativeImportError" in type(got).__name__
                or "decl 0 空壳" in msg), rel + " 新首错类型意外：" + msg[-800:]


# ---------------------------------------------------------------- 3. Python 腿真加载
_PROBE_LOAD = '''从 _动态加载 导入 加载为模块

段落 主():
  设 模块 为 加载为模块("{mod_path}")
  打印 "OK=" + 转字符串(模块 != 空)
  打印 "VAL=" + 转字符串(模块.取值())
'''


def test_python_leg_dynamic_load_still_works(tmp_path):
    mod = tmp_path / "临时模块.light"
    mod.write_text(
        '段落 取值():\n'
        '  返回 42\n'
        '导出 取值\n',
        encoding="utf-8", newline="\n",
    )
    probe = tmp_path / "probe_load.light"
    probe.write_text(
        _PROBE_LOAD.format(mod_path=mod.as_posix()), encoding="utf-8", newline="\n")
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "运行.py"), str(probe)],
        capture_output=True, timeout=240, cwd=str(tmp_path), env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    assert "OK=True" in out, out[-1200:]
    assert "VAL=42" in out, out[-1200:]


def test_python_leg_backing_module_is_py_not_facade():
    """钩子装好后 import _动态加载 必须仍命中 .py（门面不遮蔽真实现）。"""
    code = (
        "import os, sys\n"
        "root = %r\n"
        "sys.path.insert(0, os.path.join(root, 'stdlib'))\n"
        "sys.path.insert(0, os.path.join(root, 'src'))\n"
        "import _light_import_hook as h\n"
        "h.install([os.path.join(root, 'src'), os.path.join(root, 'stdlib')])\n"
        "import _动态加载\n"
        "print('FILE=' + _动态加载.__file__)\n"
        "print('CALLABLE=' + str(callable(_动态加载.加载为模块)))\n"
    ) % ROOT
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, timeout=120, env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-2000:]
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    file_line = [ln for ln in lines if ln.startswith("FILE=")]
    assert file_line, out[-1200:]
    assert file_line[0].endswith("_动态加载.py"), (
        "Python 腿 _动态加载 必须由 .py 提供真实现，实际：" + file_line[0])
    assert "CALLABLE=True" in lines, out[-1200:]
