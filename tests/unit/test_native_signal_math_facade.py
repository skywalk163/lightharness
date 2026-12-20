# -*- coding: utf-8 -*-
"""T-1083：signal / math 两个 Python 生态导入消除（纯光明门面 + 消费方改造）。

覆盖：
  1. 结构门禁：stdlib/信号.light 保留 9 导出且每项有真实段落（非空壳）、
     零 Python 生态导入、LF 行尾；任务控制.light/查询工具.light 不含
     `导入 signal`/`导入 math`/`os.`/`math.` 残留；新增 发送组信号 导出。
  2. 原生编译 + 真跑（dual_track.compile_native_light + subprocess）：
     - 信号编号/信号名称/可用信号 纯函数断言（Windows 口径：SIGSTOP/SIGCONT 为 空）；
     - 发送信号/发送组信号 对无效 pid/信号明确报错（不静默成功）；
     - 注册/恢复/忽略/超时 处理器 原生腿抛明确 运行时错误；
     - math.nextafter 的纯光明 ULP 等价实现（内联同形探针）与 Python 对拍。
  3. 4 个消费方文件复测：任务控制 转 COMPILE_OK；查询工具/工具_bash/总入口
     首错前移（math→datetime、任务控制 signal→主目录/urllib.request）。

诚实边界：
  - 信号常量表用 POSIX 口径（CPython Linux/BSD 取值），Windows 缺失项由
    _windows缺失 表排除（实测 CPython Windows 口径），SIGABRT 等个别值 Windows
    与 POSIX 不同（Windows SIGABRT=22，本表 POSIX=6），已写清口径。
  - 进程内信号处理器/定时器原生腿无 C 内建，显式抛错；Python 腿仍走 信号.py。
  - 发送信号/发送组信号 POSIX 经 system() 执行 kill，Windows 抛明确错误；
    真发信号会杀进程，测试只用无效 pid 验证报错分支，不真发。
  - nextafter 只覆盖正整数毫秒场景（时段语义），非正/±inf 边界不在范围。
  - Windows 原生真跑需 clang + UCRT 头；测试内自动定位 llvm-mingw，不 skip 核心断言。
"""
from __future__ import annotations

import glob
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
SIG_FACADE = os.path.join(ROOT, "stdlib", "信号.light")
TASK_CTRL = os.path.join(ROOT, "src", "任务控制.light")
QUERY_TOOL = os.path.join(ROOT, "src", "查询工具.light")

for _p in (NATIVE_STUBS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import dual_track as dt  # noqa: E402
import native_compile_cache as ncc  # noqa: E402

pytestmark = pytest.mark.timeout(1200 if os.name == "nt" else 300)

EXPECTED_EXPORTS = [
    "注册信号处理器", "恢复信号处理器", "忽略信号", "发送信号",
    "信号名称", "信号编号", "可用信号", "设置超时信号", "取消超时信号",
]
RESIDUE_PATTERN = re.compile(r"(os|signal|math)\.")


# ---------------------------------------------------------------------------
# 工具链
# ---------------------------------------------------------------------------
def _light_repo_candidates():
    cands = []
    env_lm = os.environ.get("LIGHT_MERGE", "")
    if env_lm:
        cands.append(env_lm)
    for up in (Path(ROOT).parent, Path(ROOT).parent.parent, Path(ROOT).parent.parent.parent):
        cands.append(str(up / "light"))
        cands.append(str(up / "light-merge"))
    cands.extend([r"C:\dswork\light", r"C:\dswork\light-merge",
                  r"G:\dswork\duan-light-merge\light-merge"])
    return cands


def _setup_light():
    for cand in _light_repo_candidates():
        if cand and os.path.isdir(os.path.join(cand, "src", "llvm")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
            return cand
    pytest.skip("找不到 light 仓库（需 LIGHT_MERGE 或同目录 light/）")


def _env():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    lm = _setup_light()
    env["LIGHT_MERGE"] = lm
    # 平台标记：信号门面用 环境变量("OS") 判 win32/posix。hive verify 的干净
    # 环境可能不含 OS，导致门面误判 posix、SIGKILL 从 空 变 9；这里显式注入
    # 与 os.name 一致的标记，保证被测程序与测试断言同口径（不伪造业务结果）。
    if os.name == "nt":
        env.setdefault("OS", "Windows_NT")
    if os.name == "nt" and not env.get("INCLUDE"):
        cands = []
        lc = env.get("LIGHT_CLANG", "")
        if lc:
            p = Path(lc)
            if p.name.lower() in ("clang.exe", "clang"):
                cands.append(p.parent.parent)
        for base in (r"C:\traework\duan", r"C:\llvm-mingw", r"C:\tools"):
            cands.extend(Path(d) for d in glob.glob(os.path.join(base, "llvm-mingw*")))
        for root in cands:
            clang, inc = root / "bin" / "clang.exe", root / "include"
            if clang.is_file() and inc.is_dir():
                env.setdefault("LIGHT_CLANG", str(clang))
                env["INCLUDE"] = str(inc)
                break
    return env


def _search_paths():
    return dt.native_leg_paths(include_gate0=False) + [
        os.path.join(ROOT, "src"), os.path.join(ROOT, "stdlib")]


def _compile(src: Path, exe: Path, timeout=900 if os.name == "nt" else 300):
    env = _env()
    proc = subprocess.run(
        [sys.executable, "-c",
         "import sys,os;"
         "sys.path.insert(0,%r);sys.path.insert(0,%r);"
         "import native_compile_cache as ncc;"
         "exe=ncc.compile_cached(%r,%r,search_paths=%r,optimize_level=0);"
         "print('OK',os.path.getsize(exe))" % (NATIVE_STUBS, HERE, str(src), str(exe), _search_paths())],
        capture_output=True, timeout=timeout, env=env, cwd=ROOT,
    )
    assert proc.returncode == 0, (
        "原生编译失败 rc=%d\nSTDOUT:\n%s\nSTDERR:\n%s"
        % (proc.returncode, proc.stdout.decode("utf-8", "replace")[:1500],
           proc.stderr.decode("utf-8", "replace")[:2500])
    )
    assert exe.exists(), "未产出可执行文件"


def _run(exe: Path, timeout=60):
    proc = subprocess.run([str(exe)], capture_output=True, timeout=timeout,
                          env=_env(), cwd=ROOT)
    return proc


def _lines(proc):
    return [ln.rstrip("\r") for ln in proc.stdout.decode("utf-8", "replace").strip().split("\n")]


def _write_probe(d: Path, name: str, text: str) -> Path:
    p = d / name
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return p


@pytest.fixture
def ascii_tmp():
    import tempfile
    with tempfile.TemporaryDirectory(prefix="_t1083_") as d:
        yield Path(d)


# ---------------------------------------------------------------------------
# 1. 结构门禁
# ---------------------------------------------------------------------------
def test_structure_signal_facade():
    text = Path(SIG_FACADE).read_text(encoding="utf-8")
    exports = re.findall(r"^导出\s+(.+?)。$", text, re.M)
    flat = []
    for e in exports:
        flat.extend(x.strip() for x in e.split(","))
    for name in EXPECTED_EXPORTS:
        assert name in flat, "缺导出 " + name
    assert "发送组信号" in flat
    # 9 导出每个都有真实段落（非空壳）
    for name in EXPECTED_EXPORTS + ["发送组信号"]:
        assert re.search(r"^段落\s+" + re.escape(name) + r"\s*[\(:]", text, re.M), \
            "缺段落实现 " + name
    # 零 Python 生态导入（跳过注释行，与 scan 工具同口径）
    code_lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    code = "\n".join(code_lines)
    for bad in ("import signal", "导入 signal", "import os", "import math", "os.", "signal."):
        assert bad not in code, "信号门面残留 " + bad
    # LF
    raw = Path(SIG_FACADE).read_bytes()
    if b"\r\n" in raw:
        rel = Path(SIG_FACADE).resolve().relative_to(Path(ROOT).resolve()).as_posix()
        blob = subprocess.run(["git", "-C", ROOT, "show", "HEAD:" + rel],
                              capture_output=True).stdout
        assert blob and b"\r\n" not in blob
    else:
        assert b"\r\n" not in raw


def _code_only(text):
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def test_structure_consumers_no_python_ecosystem():
    tc = _code_only(Path(TASK_CTRL).read_text(encoding="utf-8"))
    qt = _code_only(Path(QUERY_TOOL).read_text(encoding="utf-8"))
    for bad in ("导入 signal", "导入 os", "os.", "signal."):
        assert bad not in tc, "任务控制残留 " + bad
    for bad in ("导入 math", "math.", 'float("inf")', 'float("-inf")'):
        assert bad not in qt, "查询工具残留 " + bad
    assert "从 信号 导入" in tc and "发送组信号" in tc
    assert "_相邻上" in qt and "_相邻下" in qt and "对数2" in qt


# ---------------------------------------------------------------------------
# 2. 原生编译 + 真跑
# ---------------------------------------------------------------------------
def test_signal_pure_functions_native(ascii_tmp):
    probe = '''从 信号 导入 信号编号, 信号名称, 可用信号
段落 主:
  输出("KILL=" 加上 转文本(信号编号("SIGKILL")))
  输出("INT=" 加上 转文本(信号编号("INT")))
  输出("NAME9=" 加上 转文本(信号名称(9)))
  输出("AVAIL=" 加上 转文本(长(可用信号())))
'''
    src = _write_probe(ascii_tmp, "sig.light", probe)
    exe = ascii_tmp / "sig.exe"
    _compile(src, exe)
    out = _lines(_run(exe))
    is_win = os.name == "nt"
    if is_win:
        assert "KILL=空" in out, "Windows 下 SIGKILL 应为 空: %s" % out
    else:
        assert "KILL=9" in out, out
    assert "INT=2" in out
    assert "NAME9=SIGKILL" in out
    # 可用信号非空
    avail = [ln for ln in out if ln.startswith("AVAIL=")][0]
    assert int(avail.split("=")[1]) > 0


def test_signal_send_invalid_native(ascii_tmp):
    """发送信号/发送组信号 对无效 pid 明确报错（真发信号会杀进程，只测报错分支）。"""
    probe = '''从 信号 导入 发送信号, 发送组信号
段落 主:
  尝试:
    发送信号(-999, 9)
    输出("SEND=no-throw")
  捕获 错误:
    输出("SEND=throw")
  结束。
  尝试:
    发送组信号(-999, 9)
    输出("GROUP=no-throw")
  捕获 错误:
    输出("GROUP=throw")
  结束。
'''
    src = _write_probe(ascii_tmp, "sigsend.light", probe)
    exe = ascii_tmp / "sigsend.exe"
    _compile(src, exe)
    out = _lines(_run(exe))
    assert "SEND=throw" in out, "发送信号无效 pid 未报错: %s" % out
    assert "GROUP=throw" in out, "发送组信号无效 pid 未报错: %s" % out


def test_signal_handlers_explicit_error_native(ascii_tmp):
    """注册/恢复/忽略/超时 处理器原生腿抛明确 运行时错误。"""
    probe = '''从 信号 导入 注册信号处理器, 恢复信号处理器, 忽略信号, 设置超时信号, 取消超时信号
段落 空处理器(x, y):
  返回 空。
段落 主:
  尝试:
    注册信号处理器(2, 空处理器)
    输出("REG=no-throw")
  捕获 错误:
    输出("REG=throw")
  结束。
  尝试:
    恢复信号处理器(2)
    输出("RESTORE=no-throw")
  捕获 错误:
    输出("RESTORE=throw")
  结束。
  尝试:
    忽略信号(2)
    输出("IGNORE=no-throw")
  捕获 错误:
    输出("IGNORE=throw")
  结束。
  尝试:
    设置超时信号(1)
    输出("TIMEOUT=no-throw")
  捕获 错误:
    输出("TIMEOUT=throw")
  结束。
  尝试:
    取消超时信号()
    输出("CANCEL=no-throw")
  捕获 错误:
    输出("CANCEL=throw")
  结束。
'''
    src = _write_probe(ascii_tmp, "sighandler.light", probe)
    exe = ascii_tmp / "sighandler.exe"
    _compile(src, exe)
    out = _lines(_run(exe))
    for k in ("REG", "RESTORE", "IGNORE", "TIMEOUT", "CANCEL"):
        assert k + "=throw" in out, "%s 未抛错: %s" % (k, out)


def test_nextafter_pure_light_matches_python(ascii_tmp):
    """内联 查询工具.light 的 _相邻上/_相邻下 同形探针，与 Python math.nextafter 对拍。"""
    probe = '''段落 _相邻上(x):
  如果 x <= 0:
    返回 x
  设 e 为 向下取整(对数2(x))。
  设 ulp 为 幂(2, e - 52)。
  返回 x + ulp。
段落 _相邻下(x):
  如果 x <= 0:
    返回 x
  设 e 为 向下取整(对数2(x))。
  设 ulp 为 幂(2, e - 52)。
  设 是幂 为 (幂(2, e) == x)。
  如果 是幂:
    返回 x - ulp / 2。
  返回 x - ulp。
段落 主:
  输出("U1=" 加上 转文本(_相邻上(1700000000000) > 1700000000000))
  输出("D1=" 加上 转文本(_相邻下(1700000000001) < 1700000000001))
  输出("U2=" 加上 转文本(_相邻上(1000) > 1000))
  输出("D2=" 加上 转文本(_相邻下(2) < 2))
  输出("dU1=" 加上 转文本(_相邻上(1700000000000) - 1700000000000))
  输出("dD2=" 加上 转文本(2 - _相邻下(2)))
'''
    src = _write_probe(ascii_tmp, "ulp.light", probe)
    exe = ascii_tmp / "ulp.exe"
    _compile(src, exe)
    out = _lines(_run(exe))
    assert "U1=真" in out and "D1=真" in out and "U2=真" in out and "D2=真" in out, out
    # 数值对拍（显示精度内）
    du1 = float([x for x in out if x.startswith("dU1=")][0].split("=")[1])
    dd2 = float([x for x in out if x.startswith("dD2=")][0].split("=")[1])
    assert abs(du1 - (math.nextafter(1700000000000.0, math.inf) - 1700000000000)) < 1e-9
    assert abs(dd2 - (2 - math.nextafter(2.0, -math.inf))) < 1e-18


def test_nextafter_python_reference():
    """Python 侧口径：整数毫秒场景下 ULP 公式与 math.nextafter 逐值一致。"""
    for x in (0, 1, 2, 1000, 1700000000000, 1700000000001, 253402300799999):
        if x <= 0:
            continue
        e = math.floor(math.log2(x))
        ulp = 2.0 ** (e - 52)
        assert x + ulp == math.nextafter(float(x), math.inf), x
        is_pow = (x & (x - 1)) == 0
        down = x - (ulp / 2 if is_pow else ulp)
        assert down == math.nextafter(float(x), -math.inf), x


# ---------------------------------------------------------------------------
# 3. 4 个消费方文件复测
# ---------------------------------------------------------------------------
@pytest.mark.timeout(1800 if os.name == "nt" else 600)
def test_consumer_files_recompile_first_error_moved(ascii_tmp):
    _setup_light()
    results = {}
    for f in ("src/任务控制.light", "src/查询工具.light",
              "src/工具_bash.light", "src/总入口.light"):
        src = Path(ROOT) / f
        exe = ascii_tmp / (os.path.basename(f).replace(".light", ".exe"))
        try:
            produced = ncc.compile_cached(
                str(src), str(exe), search_paths=_search_paths(), optimize_level=0,
            )
            size = exe.stat().st_size if exe.exists() else 0
            results[f] = ("OK", str(size))
            assert produced
        except Exception as exc:  # noqa: BLE001 - 如实记录首错
            results[f] = ("FAIL", " ".join(str(exc).split())[:400])
    # 任务控制：signal 导入已消除 → 转通过
    assert results["src/任务控制.light"][0] == "OK", results["src/任务控制.light"]
    # 其余三个：若仍失败，首错不得再是 signal/math（前移）；若已通过也接受
    for f in ("src/查询工具.light", "src/工具_bash.light", "src/总入口.light"):
        st, detail = results[f]
        if st == "OK":
            continue
        assert "'math'" not in detail and "'signal'" not in detail, \
            "%s 首错仍是 signal/math: %s" % (f, detail)
