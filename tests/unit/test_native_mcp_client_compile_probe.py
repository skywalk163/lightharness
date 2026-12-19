# -*- coding: utf-8 -*-
"""T-1084：mcp客户端.light「未定义的段落：造资源请求」排查与修复。

## 根因（实测证据）
- `造资源请求` 在 src/mcp客户端.light:623 顶层定义，唯一调用在 :674，位于
  嵌套段落 `绑定资源调用`(:669) 内的 `调用函数`(:670) 里。
- 光照编译器（light: src/llvm/codegen_typed.py）在生成**嵌套段**体时把
  `_current_module` 丢为 `None`，而段注册表按 (模块名, 裸名) 隔离：
  `造资源请求` 注册在 `('mcp客户端', '造资源请求')`。嵌套段内直呼时
  `_lookup_nested_seg` 回落到 `_local_seg_key('造资源请求')` = `(None,'造资源请求')`
  → 查不到 → `_reject_unknown_call` 报「未定义的段落：造资源请求」。
- 诊断铁证（monkeypatch _reject_unknown_call / _lookup_nested_seg）：
  `total segments=406 unique raw=402`、`has 造资源请求 raw=True`、
  `('mcp客户端','造资源请求') in _segments`、`_seg_lookup[(None,'造资源请求')]
  = ('mcp客户端','造资源请求')`，但报错时 `cur_seg=__nested_1__调用函数`、
  `cur_mod=None`、`local_key=造资源请求`(未带模块) → 查找失败。

## 修复（lightharness 源码侧小改，规避编译器缺陷）
- 在 `绑定资源调用` 父段（模块上下文正确）把 `造资源请求` 与 `渲染资源结果`
  先封成一等函数值 `造请求值`/`渲染值`；嵌套段 `调用函数` 改经捕获的函数值
  调用 `造请求值(名, 参数)` / `渲染值(服务器, 结果)`。语义与原直呼完全一致
  （走 dv_call_value），不动 light 仓。

## 测试
- 根因相关的最小复现片段（嵌套段直呼顶层段 vs 函数值捕获）真编译对照；
- 修复后 `src/mcp客户端.light` 真编译通过 + 产物字节数断言（核心断言，不 skip）；
- 闭包行为探针：绑定→调用→请求构造→结果渲染 全链真跑。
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
MCP_CLIENT = os.path.join(ROOT, "src", "mcp客户端.light")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402


def _light_repo_candidates():
    cands = []
    env_lm = os.environ.get("LIGHT_MERGE", "")
    if env_lm:
        cands.append(env_lm)
    for up in (Path(ROOT).parent, Path(ROOT).parent.parent, Path(ROOT).parent.parent.parent):
        cands.extend([str(up / "light"), str(up / "light-merge"),
                      str(up / "hive-wt" / "T-1082")])
    cands.extend([r"C:\dswork\light", r"C:\dswork\hive-wt\T-1082"])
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
    import glob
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


def _compile(src: Path, exe: Path, timeout=300):
    """真编译，返回 (rc, stdout, stderr)。"""
    env = _env()
    code = (
        "import sys,os;"
        "sys.path.insert(0,%r);import dual_track as dt;"
        "exe=dt.compile_native_light(%r,%r,search_paths=%r,optimize_level=0);"
        "print('OK',os.path.getsize(exe))" % (NATIVE_STUBS, str(src), str(exe), _search_paths())
    )
    return subprocess.run([sys.executable, "-c", code], capture_output=True,
                          timeout=timeout, env=env, cwd=ROOT)


def _write_probe(d: Path, name: str, text: str) -> Path:
    p = d / name
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return p


@pytest.fixture
def ascii_tmp():
    import tempfile
    with tempfile.TemporaryDirectory(prefix="_t1084_") as d:
        yield Path(d)


def test_structure_source_has_workaround():
    """源码门禁：造资源请求 定义仍在，嵌套调用已改经捕获的函数值。"""
    text = Path(MCP_CLIENT).read_text(encoding="utf-8")
    assert "段落 造资源请求(名, 参数):" in text
    assert "段落 绑定资源调用(执行请求, 名):" in text
    assert "段落 调用函数(参数):" in text
    assert "设 造请求值 为 造资源请求" in text
    assert "设 渲染值 为 渲染资源结果" in text
    assert "造请求值(名, 参数)" in text
    assert "渲染值(服务器, 结果)" in text
    # 不再有嵌套段内直呼顶层段的原写法
    assert "执行请求(服务器, 造资源请求(名, 参数))" not in text
    # LF
    raw = Path(MCP_CLIENT).read_bytes()
    if b"\r\n" in raw:
        rel = Path(MCP_CLIENT).resolve().relative_to(Path(ROOT).resolve()).as_posix()
        blob = subprocess.run(["git", "-C", ROOT, "show", "HEAD:" + rel],
                              capture_output=True).stdout
        assert blob and b"\r\n" not in blob
    else:
        assert b"\r\n" not in raw


def test_minimal_repro_direct_nested_call_fails(ascii_tmp):
    """最小复现：带导入（建立模块上下文）+ 嵌套段直呼顶层段，在当前 light
    编译器下报「未定义段落：造资源请求」。

    触发条件（实测缩小）：必须有 `从 X 导入 Y` 让段注册到 (模块名, 裸名)；
    无导入时段以裸字符串注册，嵌套段 _current_module=None 恰好也能命中，故
    不触发。这正是卡面所说「普通嵌套段调用外层模块段可编译」的例外边界。

    这是根因证据（编译器缺陷在 light 仓、不在本卡 paths），故断言「可复现该
    报错」，不 skip/xfail、不伪装绿色。待 light 修复后本断言需翻转（见 summary）。"""
    probe = '''从 内置核心列表 导入 列表追加
段落 造资源请求(名, 参数):
  返回 ["method": 名]
段落 绑定(执行请求, 名):
  段落 调用函数(参数):
    设 结果 为 执行请求(造资源请求(名, 参数))
    返回 结果
  返回 调用函数
段落 主:
  设 f 为 绑定(空处理, "x")
  输出("unused")
段落 空处理(s, r):
  返回 r
'''
    src = _write_probe(ascii_tmp, "repro.light", probe)
    exe = ascii_tmp / "repro.exe"
    proc = _compile(src, exe)
    assert proc.returncode != 0, "最小复现未复现失败（light 编译器可能已修，需翻转断言）"
    err = (proc.stderr.decode("utf-8", "replace") +
           proc.stdout.decode("utf-8", "replace"))
    assert "未定义的段落：造资源请求" in err, err[:600]


def test_minimal_repro_function_value_capture_works(ascii_tmp):
    """对照：同样结构（含导入）改经函数值捕获后，编译通过（证明修复方向正确）。"""
    probe = '''从 内置核心列表 导入 列表追加
段落 造资源请求(名, 参数):
  返回 ["method": 名]
段落 绑定(执行请求, 名):
  设 造请求值 为 造资源请求
  段落 调用函数(参数):
    设 结果 为 执行请求(造请求值(名, 参数))
    返回 结果
  返回 调用函数
段落 空处理(s, r):
  返回 r
段落 主:
  设 f 为 绑定(空处理, "x")
  输出("ok")
'''
    src = _write_probe(ascii_tmp, "fixed.light", probe)
    exe = ascii_tmp / "fixed.exe"
    proc = _compile(src, exe)
    assert proc.returncode == 0, (
        "函数值捕获方案编译失败:\n%s\n%s"
        % (proc.stdout.decode("utf-8", "replace")[:800],
           proc.stderr.decode("utf-8", "replace")[:800]))


def test_mcp_client_compiles_ok(ascii_tmp):
    """核心断言：修复后 src/mcp客户端.light 真编译通过且给出产物字节数。"""
    exe = ascii_tmp / "mcp_client.exe"
    proc = _compile(Path(MCP_CLIENT), exe)
    assert proc.returncode == 0, (
        "mcp客户端.light 编译失败:\n%s\n%s"
        % (proc.stdout.decode("utf-8", "replace")[:1200],
           proc.stderr.decode("utf-8", "replace")[:1200])
    )
    assert exe.exists(), "未产出可执行文件"
    size = exe.stat().st_size
    assert size > 100000, "产物字节数异常: %d" % size
    out = proc.stdout.decode("utf-8", "replace")
    assert "OK" in out and str(size) in out, out[:300]


def test_closure_behavior_native(ascii_tmp):
    """闭包行为真跑：绑定→调用→请求构造→结果渲染 全链，验证修复语义等价。"""
    probe = '''段落 造资源请求(名, 参数):
  返回 ["method": 名, "uri": 参数["uri"]]
段落 渲染资源结果(服务器, 结果):
  返回 服务器 加上 ":" 加上 结果["method"]
段落 绑定资源调用(执行请求, 名):
  设 造请求值 为 造资源请求
  设 渲染值 为 渲染资源结果
  段落 调用函数(参数):
    设 服务器 为 "sv"
    设 结果 为 执行请求(服务器, 造请求值(名, 参数))
    返回 渲染值(服务器, 结果)
  返回 调用函数
段落 桩执行(s, req):
  返回 req
段落 主:
  设 f 为 绑定资源调用(桩执行, "resources/read")
  输出(f({"uri": "file.txt"}))
'''
    src = _write_probe(ascii_tmp, "beh.light", probe)
    exe = ascii_tmp / "beh.exe"
    proc = _compile(src, exe)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")[:800]
    run = subprocess.run([str(exe)], capture_output=True, timeout=60, env=_env(), cwd=ROOT)
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")[:800]
    out = [ln.rstrip("\r") for ln in run.stdout.decode("utf-8", "replace").strip().split("\n")]
    assert "sv:resources/read" in out, out
