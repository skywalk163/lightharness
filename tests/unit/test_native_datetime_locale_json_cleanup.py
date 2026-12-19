# -*- coding: utf-8 -*-
"""T-1094：消除 datetime / locale / json 三个 Python 生态导入（换实现不换语义）。

覆盖：
  1. 结构门禁：查询工具 无 `导入 datetime`/`datetime.`；代理工具集 无
     `导入 locale`/`locale.`；大模型客户端 无 `导入 json`/`json.` 与
     `导入 urllib.parse`/`urllib.`；四文件 LF。
  2. 原生真编译 + 真跑：
     - 日期时间轻量.格式化UTC时间（纯整数 civil_from_days）与 Python
       `datetime.datetime.fromtimestamp(ms/1000, timezone.utc)` 逐条对拍
       （0/1/999/1000/负毫秒/闰年 2 月 29/月末 12-31 23:59:59.999）；
     - 查询工具.格式化时间 探针（真实消费方）同批对拍（COMPILE_OK）；
     - 代理工具集.探测编码 实际源码块抽出探针：Windows → "cp936"、POSIX → "utf-8"，
       返回值非空且与声明口径一致；
     - JSON 门面 解析JSON/序列化JSON 原生 round-trip；大模型客户端.解析地址
       纯光明 URL 拆解与 Python urllib.parse 对拍（scheme/hostname/port/path）。
  3. 首错前移报告（如实断言，不伪造编译成功）：
     - 查询工具 COMPILE_OK；
     - 代理工具集 首错不再是 locale（应为路径护栏缺 二进制 或 T-1093 落地后的 低级打开）；
     - 大模型客户端 / 代理运行时 首错不再是 json/urllib.parse（当前为 流式 的 ssl/codecs/
       socket；若后续已解决则允许 COMPILE_OK）。

口径说明：
  - 日期时间轻量 原实现用 `datetime.fromtimestamp`（时区无关 UTC 输出）；新实现用纯整数
    Howard Hinnant civil_from_days，负数毫秒显式校正 C 截断除法为 Python 向下取整口径
    （实测原生腿 // 与 % 为截断语义：-1 // 1000 == 0, -1 % 1000 == -1）。
    仅支持 YYYY 四位年份（0..9999），与原 ISO 8601 输出用途一致。
  - 探测编码 口径：Windows → "cp936"（中文 Windows CPython 默认编码，UTF-8 解码失败后的
    GBK 回退）；POSIX → "utf-8"。调用点 尝试解码 先试 UTF-8 失败才回落，UTF-8 环境不受影响；
    原生腿 dv_bytes_decode 本就不做码表转换。非中文 Windows 的 cp1252 文件会以 UTF-8 replace
    处理，属已登记口径差异。
  - 大模型客户端 顺手去了 `导入 urllib.parse`（纯光明 解析地址），同卡 paths 内且语义等价；
    `导入 os` 仍保留（light-merge/stdlib/os.light 门面可解析，原生 OK）。
"""
from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
QUERY_TOOL = os.path.join(ROOT, "src", "查询工具.light")
AGENT_TOOLS = os.path.join(ROOT, "stdlib", "代理工具集.light")
LLM_CLIENT = os.path.join(ROOT, "stdlib", "大模型客户端.light")
DT_LIGHT = os.path.join(ROOT, "stdlib", "日期时间轻量.light")
AGENT_RUNTIME = os.path.join(ROOT, "stdlib", "代理运行时.light")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402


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


def _compile(src: Path, exe: Path, timeout=420):
    env = _env()
    proc = subprocess.run(
        [sys.executable, "-c",
         "import sys,os;"
         "sys.path.insert(0,%r);import dual_track as dt;"
         "exe=dt.compile_native_light(%r,%r,search_paths=%r,optimize_level=0);"
         "print('OK',os.path.getsize(exe))" % (
             NATIVE_STUBS, str(src), str(exe), _search_paths())],
        capture_output=True, timeout=timeout, env=env, cwd=ROOT,
    )
    assert proc.returncode == 0, (
        "原生编译失败 rc=%d\nSTDOUT:\n%s\nSTDERR:\n%s"
        % (proc.returncode, proc.stdout.decode("utf-8", "replace")[:1500],
           proc.stderr.decode("utf-8", "replace")[:3000])
    )
    assert exe.exists(), "未产出可执行文件"


def _compile_expect(src_path: str, out_dir: Path, timeout=420):
    """编译仓库内 .light 文件，返回 (kind, text)；kind ∈ OK/ERR/CRASH。"""
    exe = out_dir / (Path(src_path).stem + "_probe.exe")
    env = _env()
    code = "\n".join([
        "import sys, os",
        "sys.path.insert(0, %r)" % NATIVE_STUBS,
        "import dual_track as dt",
        "try:",
        "    e = dt.compile_native_light(%r, %r, search_paths=%r, optimize_level=0)" % (
            str(src_path), str(exe), _search_paths()),
        "    print('OK', os.path.getsize(e))",
        "except Exception as ex:",
        "    print('ERR', type(ex).__name__, str(ex).replace('\\n', ' '))",
    ])
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True,
                          timeout=timeout, env=env, cwd=ROOT)
    out = proc.stdout.decode("utf-8", "replace").strip()
    err = proc.stderr.decode("utf-8", "replace")
    if proc.returncode != 0:
        return "CRASH", (out + "\n" + err)[-2500:]
    last = out.splitlines()[-1] if out else ""
    return ("OK", out) if last.startswith("OK ") else ("ERR", out)


def _run(exe: Path, timeout=60):
    proc = subprocess.run([str(exe)], capture_output=True, timeout=timeout,
                          env=_env(), cwd=ROOT)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")[:2000]
    return [ln.rstrip("\r") for ln in proc.stdout.decode("utf-8", "replace").strip().split("\n")]


def _write_probe(d: Path, name: str, text: str) -> Path:
    p = d / name
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return p


def _code_only(text):
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def _py_iso(ms):
    t = datetime.fromtimestamp(ms / 1000, timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S") + "." + t.strftime("%f")[:3] + "Z"


@pytest.fixture
def ascii_tmp():
    with tempfile.TemporaryDirectory(prefix="_t1094_") as d:
        yield Path(d)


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
def test_structure_imports_removed_and_lf():
    qt = _code_only(Path(QUERY_TOOL).read_text(encoding="utf-8"))
    assert "导入 datetime" not in qt and "datetime." not in qt
    assert "from datetime" not in qt
    assert "从 日期时间轻量 导入 格式化UTC时间" in qt
    assert "返回 格式化UTC时间(值)" in qt

    at = _code_only(Path(AGENT_TOOLS).read_text(encoding="utf-8"))
    assert "导入 locale" not in at and "locale." not in at
    assert "段落 探测编码:" in at and '返回 "cp936"' in at and '返回 "utf-8"' in at

    llm = _code_only(Path(LLM_CLIENT).read_text(encoding="utf-8"))
    assert "导入 json" not in llm and "json." not in llm
    assert "导入 urllib.parse" not in llm and "urllib." not in llm
    assert "从 JSON 导入 解析JSON, 序列化JSON" in llm
    assert "解析JSON(" in llm and "序列化JSON(" in llm and "解析地址(" in llm

    dtl = _code_only(Path(DT_LIGHT).read_text(encoding="utf-8"))
    assert "段落 格式化UTC时间(值):" in dtl
    assert "导出 两个数字 格式化UTC时间。" in dtl

    for p in (QUERY_TOOL, AGENT_TOOLS, LLM_CLIENT, DT_LIGHT, __file__):
        _assert_lf(p)


# ---------------------------------------------------------------------------
# 2. 原生真编译 + 真跑
# ---------------------------------------------------------------------------
_MS_CASES = [0, 1, 999, 1000, 1700000000000, 1709164800000,
             1735689599999, 951782400000, 1583020799999, -1, -1001]


def test_utc_format_native_matches_python_datetime(ascii_tmp):
    lines = ["从 日期时间轻量 导入 格式化UTC时间", "段落 主:"]
    for ms in _MS_CASES:
        lines.append('  输出(格式化UTC时间(%d))' % ms)
    src = _write_probe(ascii_tmp, "utc_fmt.light", "\n".join(lines) + "\n")
    exe = ascii_tmp / "utc_fmt.exe"
    _compile(src, exe)
    out = _run(exe)
    expect = [_py_iso(ms) for ms in _MS_CASES]
    assert out == expect, "UTC 格式化对拍不符:\n%s\n!= %s" % (out, expect)
    # 额外硬断言边界：闰年 2 月 29、月末 23:59:59.999、负毫秒
    assert "2024-02-29T00:00:00.000Z" in out
    assert "2024-12-31T23:59:59.999Z" in out
    assert "1969-12-31T23:59:59.999Z" in out


def test_query_tool_formatted_time_consumer_native(ascii_tmp):
    lines = ["从 查询工具 导入 格式化时间", "段落 主:"]
    for ms in _MS_CASES:
        lines.append('  输出(格式化时间(%d))' % ms)
    src = _write_probe(ascii_tmp, "query_fmt_time.light", "\n".join(lines) + "\n")
    exe = ascii_tmp / "query_fmt_time.exe"
    _compile(src, exe)
    out = _run(exe)
    assert out == [_py_iso(ms) for ms in _MS_CASES], out


def _extract_segment(src_text, name):
    """抽取顶层 `段落 name...:` 到下一个顶层定义之前的完整源码块。"""
    lines = src_text.splitlines()
    start = None
    for i, ln in enumerate(lines):
        if ln.startswith("段落 " + name) and ln.rstrip().endswith(":"):
            start = i
            break
    assert start is not None, "找不到段落 " + name
    end = len(lines)
    for j in range(start + 1, len(lines)):
        ln = lines[j]
        if ln and not ln.startswith(" ") and not ln.startswith("#"):
            end = j
            break
    return "\n".join(lines[start:end])


def test_probe_encoding_platform_contract_native(ascii_tmp):
    text = Path(AGENT_TOOLS).read_text(encoding="utf-8")
    block = _extract_segment(text, "探测编码")
    # 两条否定/肯定分支分别用桩 是视窗() 确定性验证（不依赖 native 连接路径分隔符口径）
    for ret, expect_enc in (("真", "cp936"), ("假", "utf-8")):
        probe = ("段落 是视窗:\n  返回 %s\n" % ret + block +
                 '\n段落 主:\n  输出(探测编码())\n  输出("非空=" 加上 转文本(长(探测编码()) > 0))\n')
        src = _write_probe(ascii_tmp, "probe_encoding_%s.light" % ret, probe)
        exe = ascii_tmp / ("probe_encoding_%s.exe" % ret)
        _compile(src, exe)
        out = _run(exe)
        assert out[0] == expect_enc, (ret, out)
        assert out[1] in ("非空=True", "非空=真"), out
    # 真实依赖 操作系统.是视窗：返回值必须非空且属已声明口径集（Windows→cp936 / 其它→utf-8）
    probe = ("从《操作系统》导入《是视窗》\n" + block +
             '\n段落 主:\n  输出(探测编码())\n  输出("非空=" 加上 转文本(长(探测编码()) > 0))\n')
    src = _write_probe(ascii_tmp, "probe_encoding_real.light", probe)
    exe = ascii_tmp / "probe_encoding_real.exe"
    _compile(src, exe)
    out = _run(exe)
    assert out[0] in ("cp936", "utf-8"), out
    assert out[1] in ("非空=True", "非空=真"), out


def test_json_facade_roundtrip_native(ascii_tmp):
    probe = '''从 JSON 导入 解析JSON, 序列化JSON
段落 主:
  设 组 为 ["a": [1, 2, ["中": "文"]], "n": 7]
  设 串 为 序列化JSON(组)
  设 回 为 解析JSON(串)
  输出("文=" 加上 转文本(回["a"][2]["中"]))
  输出("数=" 加上 转字符串(回["a"][0]))
  输出("回数=" 加上 转字符串(回["n"]))
  设 直 为 解析JSON("{\\"a\\": 1, \\"中\\": \\"文\\"}")
  输出("直中=" 加上 转文本(直["中"]))
  输出("直数=" 加上 转字符串(直["a"]))
'''
    src = _write_probe(ascii_tmp, "json_rt.light", probe)
    exe = ascii_tmp / "json_rt.exe"
    _compile(src, exe)
    out = _run(exe)
    assert out == ["文=文", "数=1", "回数=7", "直中=文", "直数=1"], out
    # 与 Python json 语义对拍（序列化后能还原同样结构）
    assert json.loads(json.dumps({"a": [1, 2, {"中": "文"}], "n": 7}, ensure_ascii=False)) == {
        "a": [1, 2, {"中": "文"}], "n": 7}


def test_llm_client_url_parser_matches_urllib_parse(ascii_tmp):
    text = Path(LLM_CLIENT).read_text(encoding="utf-8")
    block = _extract_segment(text, "解析地址")
    urls = [
        "http://127.0.0.1:8080/v1",
        "https://api.example.com/v1/",
        "https://api.example.com",
        "http://user@host:9000/a?x=1#frag",
    ]
    lines = [block, "段落 主:"]
    for u in urls:
        lines.append('  设 信息 为 解析地址("%s")' % u)
        lines.append('  设 端口文 为 "空"')
        lines.append('  如果 信息["端口"] != 空:')
        lines.append('    设 端口文 为 转字符串(信息["端口"])')
        lines.append('  输出(信息["协议"] 加上 "|" 加上 信息["主机名"] 加上 "|" 加上 端口文 加上 "|" 加上 信息["路径"])')
    src = _write_probe(ascii_tmp, "url_parse.light", "\n".join(lines) + "\n")
    exe = ascii_tmp / "url_parse.exe"
    _compile(src, exe)
    out = _run(exe)
    expect = []
    for u in urls:
        p = urllib.parse.urlparse(u)
        expect.append("%s|%s|%s|%s" % (p.scheme, p.hostname, "空" if p.port is None else p.port, p.path))
    assert out == expect, "解析地址对拍不符:\n%s\n!= %s" % (out, expect)


def test_first_error_moved_reports(ascii_tmp):
    """如实复测三个批A文件的首错前移（允许 COMPILE_OK；不得仍卡在被消除的导入上）。"""
    # 查询工具：已 COMPILE_OK
    kind, text = _compile_expect(QUERY_TOOL, ascii_tmp)
    assert kind == "OK", text[-1500:]

    # 代理工具集：不再卡 locale；下游 路径护栏 缺 二进制（T-1093 落地后前移到 低级打开）
    kind, text = _compile_expect(AGENT_TOOLS, ascii_tmp)
    if kind != "OK":
        assert "'locale'" not in text and "locale" not in text, text[-1500:]
        assert ("未定义的段落：二进制" in text or "未定义的段落：低级打开" in text), text[-1500:]

    # 大模型客户端 / 代理运行时：不再卡 json / urllib.parse
    for path in (LLM_CLIENT, AGENT_RUNTIME):
        kind, text = _compile_expect(path, ascii_tmp)
        if kind == "OK":
            continue
        low = text.lower()
        assert "'json'" not in low and "urllib" not in low, text[-1500:]
        assert ("流式" in text and ("ssl" in low or "codecs" in low or "socket" in low)), text[-1500:]