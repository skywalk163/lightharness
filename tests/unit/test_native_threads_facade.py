# -*- coding: utf-8 -*-
"""T-1073 门禁：stdlib/线程.light 纯光明原生线程门面。

覆盖：
  1. 结构门禁：10 个导出保留、每项有真实实现（非 decl 0 空壳）、段落数下限、
     LF 行尾、零 Python 生态导入；线程原语用 文件监控线程/等待线程/睡眠秒。
  2. 原生编译 + 真跑（dual_track.compile_native_light + subprocess）：
     - 互斥锁：可重入锁深度计数、非可重入检查-置位/阻塞假/超时/解锁/幂等释放；
     - 事件 / 信号量：设置/清除/等待超时、获取/释放/超时/负初值报错；
     - 线程：新建 线程(段函数, 实参) → 开始 → 轮询 是否完成 至真 → 获取结果；
       真实 OS 线程并发（目标睡眠 0.04s，主线程非阻塞轮询并计时）；
       等待/join、是否存活、二次启动报错、目标抛错经 获取结果 重抛（保留消息）、
       获取异常、超时等待与未启动 获取结果(超时) 超时；
     - 创建线程（目标函数 + 实参，消费方 `创建线程(目标, 己, 守护线程=真)` 用法）；
     - 线程休眠真睡眠、当前线程标识/名称/活跃线程数近似口径；
  3. 线程池：未启动/已关闭拒绝、启动/提交/等待完成/关闭，任务真实写文件可校验。

诚实边界（与 stdlib/线程.light 文件头一致，测试按当前能力断言、不放宽）：
  - 互斥锁非原子（字段检查-置位 + 1ms 轮询），无 pthread_mutex；可重入锁只做深度计数，
    多线程下不具互斥性（测试按单线程语义断言）。
  - 守护线程/daemon 无 OS 语义；当前线程标识=进程号近似、名称恒 MainThread；
    活跃线程数=主线程 + 已启动未完成线程数。
  - 原生 codegen 对跨模块函数关键字实参不按形参名绑定（按位置追加），
    创建线程(..., 守护线程=真) 仍可正确执行少参目标（多余实参被原生段忽略），
    但不会更新守护字段；本测试只断言功能结果，不伪造字段值。
  - 线程池为批处理近似（提交只入队，等待完成时按批起真实线程执行并 join）。
  - Windows 原生真跑需 clang + UCRT/MSVC 头；测试内自动定位本机 llvm-mingw 或
    MSVC/Windows SDK，不依赖外部环境变量；核心断言不 skip。
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
FACADE = os.path.join(ROOT, "stdlib", "线程.light")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402

EXPECTED_EXPORTS = [
    "线程", "互斥锁", "事件", "信号量", "线程池", "创建线程",
    "当前线程标识", "活跃线程数", "当前线程名称", "线程休眠",
]


# ---------------------------------------------------------------------------
# 工具链/编译环境（本机无 MSVC 时用 llvm-mingw；不 skip 核心断言）
# ---------------------------------------------------------------------------
def _light_repo_candidates():
    here = Path(ROOT)
    cands = []
    env_lm = os.environ.get("LIGHT_MERGE", "")
    if env_lm:
        cands.append(env_lm)
    for up in (here.parent, here.parent.parent, here.parent.parent.parent):
        cands.append(str(up / "light"))
        cands.append(str(up / "light-merge"))
        cands.append(str(up / "duan-light-merge" / "light-merge"))
    cands.extend([
        r"C:\dswork\light", r"C:\dswork\light-merge",
        r"G:\dswork\duan-light-merge\light-merge",
        "/home/skywalk/dswork/duan-light-merge/light-merge",
    ])
    return cands


def _ensure_light_merge():
    if os.environ.get("LIGHT_MERGE") and os.path.isfile(
            os.path.join(os.environ["LIGHT_MERGE"], "src", "llvm", "compiler.py")):
        return
    for cand in _light_repo_candidates():
        if cand and os.path.isfile(os.path.join(cand, "src", "llvm", "compiler.py")):
            os.environ["LIGHT_MERGE"] = os.path.normpath(cand)
            return
    raise AssertionError("找不到包含 src/llvm/compiler.py 的 light/light-merge 仓库")


def _find_msvc_env():
    if os.name != "nt":
        return None, None
    vs_bases = [r"C:\Program Files\Microsoft Visual Studio", r"C:\Program Files (x86)\Microsoft Visual Studio"]
    kits_base = r"C:\Program Files (x86)\Windows Kits\10"
    msvc_inc = msvc_lib = None
    for vs_base in vs_bases:
        if not os.path.isdir(vs_base):
            continue
        for year in sorted(os.listdir(vs_base), reverse=True):
            tools = os.path.join(vs_base, year)
            for edition in ("BuildTools", "Community", "Professional", "Enterprise"):
                inc_root = os.path.join(tools, edition, "VC", "Tools", "MSVC")
                if not os.path.isdir(inc_root):
                    continue
                for ver in sorted(os.listdir(inc_root), reverse=True):
                    cand_inc = os.path.join(inc_root, ver, "include")
                    cand_lib = os.path.join(inc_root, ver, "lib", "x64")
                    if os.path.isdir(cand_inc) and os.path.isdir(cand_lib):
                        msvc_inc, msvc_lib = cand_inc, cand_lib
                        break
                if msvc_inc:
                    break
            if msvc_inc:
                break
        if msvc_inc:
            break
    sdk_inc = sdk_lib = None
    if os.path.isdir(kits_base):
        inc_root = os.path.join(kits_base, "Include")
        if os.path.isdir(inc_root):
            for ver in sorted(os.listdir(inc_root), reverse=True):
                parts = [os.path.join(inc_root, ver, x) for x in ("ucrt", "shared", "um")]
                if all(os.path.isdir(p) for p in parts):
                    sdk_inc = parts
                    sdk_lib = [os.path.join(kits_base, "Lib", ver, x, "x64") for x in ("ucrt", "um")]
                    break
    include = ";".join([msvc_inc] + sdk_inc) if (msvc_inc and sdk_inc) else None
    lib = ";".join([msvc_lib] + sdk_lib) if (msvc_lib and sdk_lib) else None
    return include, lib


def _find_llvm_mingw():
    cands = []
    lc = os.environ.get("LIGHT_CLANG", "")
    if lc:
        p = Path(lc)
        if p.name.lower().startswith("clang"):
            cands.append(p.parent.parent)
    for base in (r"C:\traework\duan", r"C:\llvm-mingw", r"C:\tools"):
        cands.extend(Path(d) for d in glob.glob(os.path.join(base, "llvm-mingw*")))
    for root in cands:
        clang = root / "bin" / "clang.exe"
        inc = root / "include"
        if clang.is_file() and inc.is_dir():
            return root, clang, inc
    return None, None, None


def _ensure_toolchain_env():
    _ensure_light_merge()
    if os.name == "nt" and not os.environ.get("INCLUDE"):
        root, clang, inc = _find_llvm_mingw()
        if root is not None:
            os.environ.setdefault("LIGHT_CLANG", str(clang))
            os.environ["INCLUDE"] = str(inc)
        else:
            inc, lib = _find_msvc_env()
            if inc:
                os.environ["INCLUDE"] = inc
            if lib:
                os.environ["LIB"] = lib


def _compile_and_run(probe_src: Path, exe: Path, timeout=90):
    _ensure_toolchain_env()
    search_paths = dt.native_leg_paths(include_gate0=False) + [
        os.path.join(ROOT, "src"), os.path.join(ROOT, "stdlib")]
    produced = dt.compile_native_light(
        str(probe_src), str(exe), search_paths=search_paths, optimize_level=0)
    exe_path = produced or str(exe)
    assert os.path.exists(exe_path), "原生编译未产出可执行文件: %r" % (exe_path,)
    proc = subprocess.run([exe_path], capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=timeout, env=dict(os.environ))
    assert proc.returncode == 0, (
        "原生探针运行失败 rc=%s\nSTDOUT:\n%s\nSTDERR:\n%s"
        % (proc.returncode, proc.stdout[-2000:], proc.stderr[:3000]))
    return proc.stdout.replace("\r\n", "\n")


def _kv(out: str):
    d = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip()
    return d


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_facade_structure_and_exports():
    raw = Path(FACADE).read_bytes()
    assert b"\r\n" not in raw, "stdlib/线程.light 必须保持 LF"
    text = raw.decode("utf-8")
    code_lines = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        code_lines.append(ln)
    code = "\n".join(code_lines)

    exports = re.findall(r"^导出\s+([^。.\s]+)", code, re.M)
    assert len(exports) == 10, "导出面必须保留 10 条，实际 %r" % (exports,)
    assert sorted(exports) == sorted(EXPECTED_EXPORTS)

    # 段落数下限（真实实现体，不是 10 行导出空壳）
    paras = re.findall(r"^\s*段落\s+([^\s(：:]+)\s*\(", code, re.M)
    assert len(paras) >= 30, "段落数过少（疑似空壳）: %d" % len(paras)

    # 每个导出都要有真实实现：类导出要有类+方法，函数导出要有同名段落
    for cls_name, methods in {
        "线程": ["构造", "开始", "是否完成", "是否存活", "等待", "join", "获取结果", "获取异常"],
        "互斥锁": ["构造", "加锁", "解锁", "释放", "已锁定"],
        "事件": ["构造", "设置", "清除", "是否设置", "是否已设置", "等待"],
        "信号量": ["构造", "获取", "释放"],
        "线程池": ["构造", "启动", "提交", "等待完成", "关闭"],
    }.items():
        cls_m = re.search(r"^类\s+%s\s*:" % re.escape(cls_name), code, re.M)
        assert cls_m, "缺少类实现: %s" % cls_name
        block = code[cls_m.end():]
        nxt = re.search(r"^(类|段落)\s+", block, re.M)
        if nxt:
            block = block[:nxt.start()]
        for mn in methods:
            assert re.search(r"^\s*段落\s+%s\s*\(" % re.escape(mn), block, re.M), \
                "类 %s 缺少真实方法段落: %s" % (cls_name, mn)
    for fn in ["创建线程", "当前线程标识", "活跃线程数", "当前线程名称", "线程休眠"]:
        assert re.search(r"^段落\s+%s\s*\(" % re.escape(fn), code, re.M), \
            "缺少函数实现段落: %s" % fn

    # 纯光明、不导入 Python 生态模块
    assert not re.search(r"^\s*(?:导入|从)\s+", code, re.M), "线程.light 不得导入任何模块"
    for bad in ("import threading", "import time", "import queue", "import os", "import sys"):
        assert bad not in code, "出现 Python 生态导入: %s" % bad
    # 基于原生线程原语与真睡眠实现
    assert "文件监控线程(" in code and "等待线程(" in code and "睡眠秒(" in code
    assert "_线程入口" in code and "_任务表" in code and "_状态表" in code
    # 诚实边界声明存在
    assert "诚实边界" in text and "非原子" in text and "非 TLS" in text


def test_facade_no_import_closure_python_ecosystem():
    """确认结构门禁：线程.light 不依赖 线程.py，也不作为 decl 0 空壳。"""
    text = Path(FACADE).read_text(encoding="utf-8")
    assert "线程.py" not in "\n".join(
        ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#"))
    assert len(re.findall(r"^导出\s+", text, re.M)) == 10
    assert "段落 主" not in text


# ---------------------------------------------------------------------------
# 2. 原生编译真跑：同步原语 + 线程生命周期/并发/异常/超时
# ---------------------------------------------------------------------------
_PROBE_LIFECYCLE = r'''从 线程 导入 线程, 互斥锁, 事件, 信号量, 创建线程, 当前线程标识, 活跃线程数, 当前线程名称, 线程休眠

段落 慢加(a, b):
  线程休眠(0.04)
  返回 a + b

段落 等久(x):
  线程休眠(x)
  返回 x

段落 炸裂():
  线程休眠(0.02)
  抛出 运行时错误("炸了-1073")

段落 主:
  设 rl 为 新建 互斥锁(真)
  设 lr1 为 rl.加锁()
  设 lr2 为 rl.加锁()
  设 lr3 为 rl.已锁定()
  rl.解锁()
  设 lr4 为 rl.已锁定()
  rl.解锁()
  设 lr5 为 rl.已锁定()
  rl.释放()
  设 lr6 为 rl.已锁定()
  设 ml 为 新建 互斥锁()
  设 ml1 为 ml.加锁()
  设 ml2 为 ml.加锁(假)
  设 ml3 为 ml.加锁(真, 0.02)
  ml.解锁()
  设 ml4 为 ml.已锁定()
  输出("LOCK=" + 转文本(lr1) + 转文本(lr2) + 转文本(lr3) + 转文本(lr4) + 转文本(lr5) + 转文本(lr6) + "|" + 转文本(ml1) + 转文本(ml2) + 转文本(ml3) + 转文本(ml4))

  设 ev 为 新建 事件()
  输出("EV0=" + 转文本(ev.是否设置()) + "," + 转文本(ev.等待(0.01) == 假))
  ev.设置()
  输出("EV1=" + 转文本(ev.是否设置()) + "," + 转文本(ev.是否已设置()) + "," + 转文本(ev.等待(0.01)))
  ev.清除()
  输出("EV2=" + 转文本(ev.是否设置()) + "," + 转文本(ev.等待(0.0) == 假))

  设 se 为 新建 信号量(1)
  输出("SEM1=" + 转文本(se.获取(假)))
  输出("SEM2=" + 转文本(se.获取(假)))
  se.释放()
  输出("SEM3=" + 转文本(se.获取(真, 0.02)))
  设 se0 为 新建 信号量(0)
  输出("SEM4=" + 转文本(se0.获取(真, 0.02) == 假))
  se0.释放()
  输出("SEM5=" + 转文本(se0.获取(假)))
  尝试:
    设 坏信号 为 新建 信号量(-1)
    输出("SEM6=不该")
  捕获 异常 es:
    输出("SEM6=" + 转文本(es))

  设 开始 为 _clock()
  设 t 为 新建 线程(慢加, 20, 22)
  t.开始()
  输出("T完成初=" + 转文本(t.是否完成()))
  设 轮 为 0
  当 t.是否完成() == 假:
    睡眠秒(0.002)
    设 轮 为 轮 + 1
  设 耗时 为 _clock() - 开始
  设 ok 为 t.等待()
  t.join(0.1)
  设 r 为 t.获取结果()
  输出("T结果=" + 转文本(r))
  输出("T并发=" + 转文本(耗时 >= 0.03) + "," + 转文本(轮 > 0) + "," + 转文本(ok) + "," + 转文本(t.是否存活()))
  尝试:
    t.开始()
  捕获 异常 e0:
    输出("T二次=" + 转文本(e0))

  设 te 为 新建 线程(炸裂)
  te.开始()
  当 te.是否完成() == 假:
    睡眠秒(0.002)
  设 忽略 = te.等待()
  尝试:
    设 坏 为 te.获取结果()
    输出("TE不该=" + 转文本(坏))
  捕获 异常 ee:
    输出("TE异常=" + 转文本(ee))
  输出("TE寻得=" + 转文本(te.获取异常() != 空))

  设 t2 为 新建 线程(等久, 0.3)
  t2.开始()
  睡眠秒(0.02)
  输出("T2超时=" + 转文本(t2.等待(0.01) == 假) + ",存活=" + 转文本(t2.是否存活()))
  输出("T2等=" + 转文本(t2.等待()) + ",结果=" + 转文本(t2.获取结果()))
  设 tu 为 新建 线程(慢加, 1, 2)
  尝试:
    设 未 为 tu.获取结果(0.01)
    输出("TU不该=" + 转文本(未))
  捕获 异常 eu:
    输出("TU超时=" + 转文本(eu))
  设 tc 为 创建线程(慢加, 7, 8, 守护线程=真)
  输出("TC=" + 转文本(tc.获取结果()))

  设 开始休眠 为 _clock()
  线程休眠(0.04)
  设 休眠耗时 为 _clock() - 开始休眠
  输出("睡眠=" + 转文本(休眠耗时 >= 0.03) + "," + 转文本(休眠耗时 < 1.0))
  输出("信息=" + 转文本(当前线程标识() > 0) + "," + 当前线程名称() + "," + 转文本(活跃线程数()))
'''


def test_native_lifecycle_sync_and_errors(tmp_path):
    probe = tmp_path / "lifecycle_probe.light"
    probe.write_text(_PROBE_LIFECYCLE, encoding="utf-8", newline="\n")
    out = _compile_and_run(probe, tmp_path / "lifecycle_probe.exe")
    kv = _kv(out)

    assert kv["LOCK"] == "真真真真假假|真假假假"
    assert kv["EV0"] == "假,真"
    assert kv["EV1"] == "真,真,真"
    assert kv["EV2"] == "假,真"
    assert kv["SEM1"] == "真" and kv["SEM2"] == "假" and kv["SEM3"] == "真"
    assert kv["SEM4"] == "真" and kv["SEM5"] == "真"
    assert "semaphore initial value must be >= 0" in kv["SEM6"]

    assert kv["T完成初"] == "假"
    assert kv["T结果"] == "42"
    assert kv["T并发"] == "真,真,真,假"
    assert kv["T二次"] == "线程已启动"
    assert kv["TE异常"] == "炸了-1073"
    assert kv["TE寻得"] == "真"
    assert kv["T2超时"] == "真,存活=真"
    assert kv["T2等"] == "真,结果=0.3"
    assert kv["TU超时"] == "线程执行超时"
    assert kv["TC"] == "15"
    assert kv["睡眠"] == "真,真"
    assert kv["信息"] == "真,MainThread,1"
    assert "TU不该" not in kv and "TE不该" not in kv and "SEM6" in kv and kv["SEM6"] != "不该"


# ---------------------------------------------------------------------------
# 3. 原生编译真跑：线程池 启动/提交/等待完成/关闭
# ---------------------------------------------------------------------------
_PROBE_POOL = r'''从 线程 导入 线程池, 线程休眠, 活跃线程数

段落 写标(路径, 内容):
  线程休眠(0.01)
  写入文件(路径, 内容)
  返回 真

段落 主:
  设 d 为 "__DIR__"
  设 p 为 新建 线程池(1)
  尝试:
    p.提交(写标, d + "/x.txt", "x")
    输出("P未启动=不该")
  捕获 异常 ep0:
    输出("P未启动=" + 转文本(ep0))
  p.启动()
  p.提交(写标, d + "/a.txt", "A")
  p.提交(写标, d + "/b.txt", "B")
  p.提交(写标, d + "/c.txt", "C")
  p.等待完成()
  输出("P文件=" + 读取文件(d + "/a.txt") + "|" + 读取文件(d + "/b.txt") + "|" + 读取文件(d + "/c.txt"))
  p.关闭()
  尝试:
    p.提交(写标, d + "/d.txt", "D")
    输出("P关闭=不该")
  捕获 异常 ep1:
    输出("P关闭=" + 转文本(ep1))
  输出("P活跃=" + 转文本(活跃线程数()))
'''


def test_native_thread_pool_facade(tmp_path):
    outdir = tmp_path / "pool_out"
    outdir.mkdir()
    d = outdir.as_posix()
    probe = tmp_path / "pool_probe.light"
    probe.write_text(_PROBE_POOL.replace("__DIR__", d), encoding="utf-8", newline="\n")
    out = _compile_and_run(probe, tmp_path / "pool_probe.exe")
    kv = _kv(out)
    assert kv["P未启动"] == "线程池未启动"
    assert kv["P文件"] == "A|B|C"
    assert kv["P关闭"] == "线程池已关闭"
    assert kv["P活跃"] == "1"
    assert not (outdir / "x.txt").exists(), "未启动时提交不应执行任务"
    assert not (outdir / "d.txt").exists(), "关闭后提交不应执行任务"
