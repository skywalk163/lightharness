# -*- coding: utf-8 -*-
"""T-1103：解耦 总入口 / web服务器 对 lightplugin「生产挂载」的静态依赖。

## 实测路线
- 方案 A（把 lightplugin 路径加进原生编译搜索路径）：`生产挂载.light` 本身可编译
  （约 80s / 10.3MB），但 `总入口.light` 随即首错前移到 `_动态加载`（插件启停.light:24
  导入的 src/_动态加载.py，Python 文件原生腿不可用）；且改 native_leg_paths 默认值会
  进一步扰动 dual_track 导入快照。本卡不采用。
- 方案 B（落地）：新增 lightharness 自有门面 `src/生产挂载.light`：
  - Python 腿：导入钩子搜索路径中 src 先于 lightplugin，`生产挂载` 命中门面；
    门面按 `LIGHTPLUGIN/集成/生产挂载.light` 用 `_动态加载.加载为模块` 真加载并
    委托真实实现（首次缓存），69 插件挂载结果不变（探针：空 工具注册表 挂出 149 个
    去重工具名，含 待办添加/创建会话/注册工作区）；lightplugin 缺失时响亮抛错，
    文案保留「生产挂载 / 模块未找到 / 导入失败」以兼容既有 skip 探测。
  - 原生腿：`总入口.light` 与 `web服务器.light` 的
    `NativeImportError: 模块 '生产挂载' 未找到` 消失；当前首错前移到
    `模块 '_动态加载' 在原生腿不可用`（宿主后续卡需补纯光明动态加载/门面），本测试
    如实钉住这一状态，待后续卡推进后按新状态更新。

说明：本测试的 Python 腿探针直接走 运行.py → src/生产挂载.light → 真实
lightplugin/集成/生产挂载.light；不经过 总入口，避免被与本卡无关的既有导入链
（任务控制.light → 信号）干扰。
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


def _sibling(key, leaf):
    cands = []
    if os.environ.get(key):
        cands.append(os.environ[key])
    p = Path(ROOT).resolve()
    for _ in range(6):
        cands.append(p / leaf)
        cands.append(p / "duan-light-merge" / leaf)
        cands.append(p.parent / leaf)
        cands.append(p.parent / "duan-light-merge" / leaf)
        if p.parent == p:
            break
        p = p.parent
    cands += [
        r"G:\dswork\duan-light-merge" + "\\" + leaf,
        "/home/skywalk/dswork/" + leaf,
    ]
    for c in cands:
        if c and os.path.isdir(os.path.join(c, "src")):
            return os.path.normpath(c)
    return None


def _find_lightplugin():
    cands = []
    if os.environ.get("LIGHTPLUGIN"):
        cands.append(os.environ["LIGHTPLUGIN"])
    p = Path(ROOT).resolve()
    for _ in range(6):
        cands.append(p / "lightplugin")
        cands.append(p / "duan-light-merge" / "lightplugin")
        cands.append(p.parent / "lightplugin")
        cands.append(p.parent / "duan-light-merge" / "lightplugin")
        if p.parent == p:
            break
        p = p.parent
    cands += [r"G:\dswork\duan-light-merge\lightplugin", "/home/skywalk/dswork/lightplugin"]
    for c in cands:
        if c and os.path.isdir(os.path.join(c, "集成")):
            return os.path.normpath(c)
    return None


def _env(extra=None):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    lm = _sibling("LIGHT_MERGE", "light-merge")
    if lm:
        env["LIGHT_MERGE"] = lm
    lp = _find_lightplugin()
    if lp:
        env["LIGHTPLUGIN"] = lp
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


def _compile_rel(rel, tmp_path):
    lm = _sibling("LIGHT_MERGE", "light-merge")
    if lm:
        os.environ.setdefault("LIGHT_MERGE", lm)
    src = os.path.join(ROOT, rel)
    out = os.path.join(str(tmp_path), os.path.basename(rel).replace(".light", ".exe"))
    try:
        produced = ncc.compile_cached(
            src, out, search_paths=_native_paths(), optimize_level=0,
        )
    except Exception as exc:  # noqa: BLE001
        return "COMPILE_FAIL", exc, ""
    return "COMPILE_OK", None, produced


# ---------------------------------------------------------------- 结构 / 搜索路径
def test_structure_decouple_and_lf():
    shim = os.path.join(ROOT, "src", "生产挂载.light")
    assert os.path.isfile(shim), "缺少宿主门面 src/生产挂载.light"
    text = Path(shim).read_text(encoding="utf-8")
    for token in (
        "从 _动态加载 导入 加载为模块",
        '环境变量("LIGHTPLUGIN", "")',
        "加载为模块(文件)",
        "抛出 新建 错误(",
        "返回 真模块.挂载全部插件(注册表)",
    ):
        assert token in text, token
    # 不是空壳：不许出现「忽略注册表直接返回」的假实现
    assert "返回 注册表" not in text
    zk = Path(os.path.join(ROOT, "src", "总入口.light")).read_text(encoding="utf-8")
    assert "从 生产挂载 导入 挂载全部插件" in zk
    # 双轨路径口径：原生腿默认路径不含 lightplugin，生产挂载 解析到仓库内门面
    base = dt.native_leg_paths(include_gate0=False)
    assert os.path.normpath(base[0]) == os.path.normpath(NATIVE_STUBS)
    assert not any("lightplugin" in p.replace("\\", "/") for p in base), base
    assert dt.resolve_import("生产挂载", base) == "src/生产挂载.light", dt.resolve_import("生产挂载", base)
    import native_batchA_recompile as nb
    sp = nb.search_paths()
    assert any(p.replace("\\", "/").rstrip("/").endswith("/src") for p in sp), sp
    assert not any("lightplugin" in p.replace("\\", "/") for p in sp), sp
    assert dt.resolve_import("生产挂载", sp) == "src/生产挂载.light"
    # 触及文件保持 LF
    for rel in ("src/生产挂载.light", "src/总入口.light"):
        raw = open(os.path.join(ROOT, rel), "rb").read()
        assert b"\r\n" not in raw, rel + " 含 CRLF"
    assert b"\r\n" not in Path(__file__).read_bytes()


# ---------------------------------------------------------------- 原生探针：不再卡 生产挂载
def test_native_probe_no_longer_blocked_by_production_mount(tmp_path):
    probe = tmp_path / "probe_t1103.light"
    probe.write_text(
        '从 生产挂载 导入 挂载全部插件\n'
        '段落 主():\n'
        '  设 注册表 为 空\n'
        '  挂载全部插件(注册表)\n',
        encoding="utf-8", newline="\n",
    )
    lm = _sibling("LIGHT_MERGE", "light-merge")
    if lm:
        os.environ.setdefault("LIGHT_MERGE", lm)
    out = str(tmp_path / "probe_t1103.exe")
    try:
        produced = ncc.compile_cached(
            str(probe), out, search_paths=_native_paths(), optimize_level=0,
        )
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        # 核心：不再报 生产挂载 未找到；当前首错如实为 _动态加载（待后续卡）
        assert "生产挂载" not in msg, msg[-800:]
        assert type(exc).__name__ == "NativeImportError", type(exc).__name__
        assert "_动态加载" in msg and "原生腿不可用" in msg, msg[-800:]
    else:
        assert os.path.isfile(produced) and os.path.getsize(produced) > 0


def _assert_entry_progress(rel, tmp_path):
    kind, exc, produced = _compile_rel(rel, tmp_path)
    if kind == "COMPILE_OK":
        assert os.path.getsize(produced) > 100000, produced
        return
    msg = str(exc)
    assert "模块 '生产挂载' 未找到" not in msg, msg[-800:]
    assert "生产挂载" not in msg, msg[-800:]
    # 当前实测首错：_动态加载（宿主后续卡补齐后再更新本断言）
    assert type(exc).__name__ == "NativeImportError", type(exc).__name__
    assert "'_动态加载'" in msg and "原生腿不可用" in msg, msg[-800:]


def test_native_compile_entry_production_mount_decoupled(tmp_path):
    _assert_entry_progress("src/总入口.light", tmp_path)


def test_native_compile_web_server_production_mount_decoupled(tmp_path):
    _assert_entry_progress("src/web服务器.light", tmp_path)


@pytest.mark.timeout(1800 if os.name == "nt" else 600)
def test_batchA_script_paths_compile_entry_progress(tmp_path):
    import native_batchA_recompile as nb
    lm = _sibling("LIGHT_MERGE", "light-merge")
    if lm:
        os.environ.setdefault("LIGHT_MERGE", lm)
    orig_compile = nb.dt.compile_native_light

    def _cached(src, out, search_paths=None, optimize_level=0):
        return ncc.compile_cached(
            src, out, search_paths=search_paths or nb.search_paths(),
            optimize_level=optimize_level, compile_fn=orig_compile,
        )

    nb.dt.compile_native_light = _cached
    try:
        entry = nb.compile_one("src/总入口.light", str(tmp_path), nb.search_paths())
    finally:
        nb.dt.compile_native_light = orig_compile
    if entry["status"] == "OK":
        assert entry["bytes"] > 100000
    else:
        err = entry.get("error") or ""
        assert "生产挂载" not in err, err
        assert "_动态加载" in err and "原生腿不可用" in err, err


# ---------------------------------------------------------------- Python 腿回归
_PROBE_MOUNT = '''从 工具 导入 工具注册表
从 生产挂载 导入 挂载全部插件
段落 主():
  设 表 为 新建 工具注册表()
  设 回来 为 挂载全部插件(表)
  设 名 为 表.名单()
  打印 "工具数=" + 转字符串(长度(名))
  打印 "回表同=" + 转字符串(回来 == 表)
  打印 "有待办=" + 转字符串(列表包含(名, "待办添加"))
  打印 "有会话=" + 转字符串(列表包含(名, "创建会话"))
  打印 "有工作区=" + 转字符串(列表包含(名, "注册工作区"))
'''


def _run_source(probe_path, cwd, env):
    runner = os.path.join(ROOT, "运行.py")
    return subprocess.run(
        [sys.executable, runner, str(probe_path)],
        capture_output=True, timeout=240, cwd=str(cwd), env=env,
    )


def test_python_leg_still_mounts_real_plugins_via_shim(tmp_path):
    lp = _find_lightplugin()
    if lp is None:
        pytest.skip("缺少 lightplugin 兄弟仓（Python 腿 69 插件挂载无法验证）")
    probe = tmp_path / "probe_mount.light"
    probe.write_text(_PROBE_MOUNT, encoding="utf-8", newline="\n")
    proc = _run_source(probe, tmp_path, _env({"LIGHTPLUGIN": lp}))
    out = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
    assert proc.returncode == 0, out[-2000:]
    kv = {}
    for line in out.splitlines():
        if "=" in line and not line.startswith(" "):
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    # 149 = 既有内置+生产挂载插件工具面；T-1280/T-1288 起 lightplugin 生产挂载再并入
    # JEPA 视觉向量 4 工具（jepa_health/jepa_embed_image/jepa_similarity/jepa_search_similar）→ 153
    assert kv.get("工具数") == "153", out[-1500:]
    assert kv.get("回表同") == "True", kv
    assert kv.get("有待办") == "True" and kv.get("有会话") == "True" and kv.get("有工作区") == "True", kv


_PROBE_MISSING = '''从 工具 导入 工具注册表
从 生产挂载 导入 挂载全部插件
段落 主():
  设 表 为 新建 工具注册表()
  尝试:
    挂载全部插件(表)
    打印 "结果=未抛错"
  捕获 错误 e:
    打印 "结果=" + 转字符串(e)
'''


def test_python_leg_missing_lightplugin_raises_with_legacy_markers(tmp_path):
    probe = tmp_path / "probe_missing.light"
    probe.write_text(_PROBE_MISSING, encoding="utf-8", newline="\n")
    bad = str(tmp_path / "__no_such_lightplugin_t1103__")
    proc = _run_source(probe, tmp_path, _env({"LIGHTPLUGIN": bad}))
    out = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
    assert proc.returncode == 0, out[-2000:]
    assert "未抛错" not in out, out[-1200:]
    for token in ("生产挂载", "模块未找到", "导入失败"):
        assert token in out, (token, out[-1200:])