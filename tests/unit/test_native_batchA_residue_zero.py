# -*- coding: utf-8 -*-
"""T-1127 门禁：lightharness 批 A 属性式残留清零（四文件 16 处 → 0）且四系统可用。

覆盖：
  1. 四文件 + 本测试文件均为 LF（工作区 CRLF 检出时校验 HEAD blob）；
  2. `tools/native_batchA_recompile.scan_residue` 对四文件 0 命中；
  3. 四文件原生真编译全部成功（light main 含 T-1126 新内建）；
  4. Python 腿行为冒烟：会话存储 replace/getpid、事件总线错误隔离写 stderr、
     套接字常量/TCP/UDP/socketpair 收发/选项读回、工具_bash 解析cd目标相对/绝对/../规范化；
  5. 原生真编译运行综合探针：经 lightharness stdlib/套接字.light 工厂跑 TCP 回环 +
     UDP + socketpair + 选项读回，并经 工具_bash 解析cd目标/检查cd目标安全 跑 CD 规范化与越界拒绝。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for _p in (HERE, os.path.join(ROOT, "native_stubs"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import dual_track as dt  # noqa: E402
import native_batchA_recompile as nb  # noqa: E402
from test_support import assert_success, run_light_source  # noqa: E402

FILES = [
    "src/会话存储.light",
    "src/工具_bash.light",
    "stdlib/事件总线.light",
    "stdlib/套接字.light",
]


@pytest.fixture
def workdir():
    base = r"G:\t" if os.path.isdir(r"G:\t") else None
    d = tempfile.mkdtemp(prefix="_t1127_", dir=base)
    try:
        yield Path(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _assert_lf(rel: str) -> None:
    path = Path(ROOT) / rel
    raw = path.read_bytes()
    if b"\r\n" in raw or b"\r" in raw:
        blob = subprocess.run(
            ["git", "-C", ROOT, "show", "HEAD:" + rel],
            capture_output=True,
        ).stdout
        assert blob, f"HEAD 缺少文件，无法做 LF 校验: {rel}"
        assert b"\r\n" not in blob and b"\r" not in blob, f"仓库 blob 应为 LF: {rel}"


def _native_paths():
    return dt.native_leg_paths(include_gate0=False) + [
        os.path.join(ROOT, "src"),
        os.path.join(ROOT, "stdlib"),
    ]


def _compile(src: Path, exe: Path) -> Path:
    out = dt.compile_native_light(
        str(src), str(exe), search_paths=_native_paths(), optimize_level=0
    )
    out = Path(out)
    assert out.is_file() and out.stat().st_size > 0, f"原生编译产物为空: {out}"
    return out


def test_residue_zero_and_structure_lf():
    for rel in FILES + ["tests/unit/test_native_batchA_residue_zero.py"]:
        _assert_lf(rel)
    for rel in FILES:
        hits = nb.scan_residue(os.path.join(ROOT, rel))
        assert hits == [], f"{rel} 仍有属性式残留: {hits}"

    sess = (Path(ROOT) / "src/会话存储.light").read_text(encoding="utf-8")
    bash = (Path(ROOT) / "src/工具_bash.light").read_text(encoding="utf-8")
    bus = (Path(ROOT) / "stdlib/事件总线.light").read_text(encoding="utf-8")
    sock = (Path(ROOT) / "stdlib/套接字.light").read_text(encoding="utf-8")

    assert "从 os 导入 replace, getpid" in sess
    sess_code = "\n".join(
        ln for ln in sess.splitlines() if not ln.lstrip().startswith("#")
    )
    assert "os.replace(" not in sess_code and "os.getpid(" not in sess_code
    assert "写入错误(" in bus and "sys.stderr" not in bus
    assert "导入 os" not in bash and "os.path" not in bash
    assert 'getattr(sys, "platform", "") == "win32"' in bash
    assert "段落 取属性值(候选):" in sock
    assert '取属性值(getattr(socket, "AF_INET", 空))' in sock
    assert '取属性值(getattr(socket, "AF_UNIX", 空))' in sock
    assert '设 造套接字 为 getattr(socket, "socket")' in sock
    assert '设 造套接字对 为 getattr(socket, "socketpair")' in sock
    assert '取属性值(getattr(sys, "platform", "")) == "win32"' in sock


@pytest.mark.parametrize("rel", FILES)
def test_four_files_native_compile(rel, workdir):
    stem = Path(rel).stem
    exe = _compile(Path(ROOT) / rel, workdir / f"{stem}.exe")
    assert exe.is_file()


def test_python_leg_smoke_session_event_socket():
    src = r'''
从 套接字 导入 新建TCP套接字, 新建UDP套接字, 新建套接字对, AF_INET, AF_INET6, AF_UNIX, SOCK_STREAM, SOCK_DGRAM, SOL_SOCKET, SO_REUSEADDR, SO_RCVBUF, SO_SNDBUF, TCP_NODELAY, IPPROTO_TCP, 套接字对可用族, 平台是否Windows
从 会话存储 导入 保存索引替换
从 事件总线 导入 事件总线
从 文件系统 导入 写入文件, 文件存在
段落 坏处理(名, 载):
  抛出 "boom"
段落 主程序:
  打印("WIN=" + 转字符串(平台是否Windows()))
  打印("CONST=" + 转字符串(AF_INET) + "," + 转字符串(AF_INET6) + "," + 转字符串(SOCK_STREAM) + "," + 转字符串(SOCK_DGRAM) + "," + 转字符串(SOL_SOCKET) + "," + 转字符串(SO_REUSEADDR) + "," + 转字符串(SO_RCVBUF) + "," + 转字符串(SO_SNDBUF) + "," + 转字符串(TCP_NODELAY) + "," + 转字符串(IPPROTO_TCP) + ",unix=" + 转字符串(AF_UNIX))
  设 对族 为 套接字对可用族(空)
  打印("PAIRFAM=" + 转字符串(对族 != 空))
  设 s 为 新建TCP套接字()
  s.设置选项(SOL_SOCKET, SO_REUSEADDR, 1)
  s.设置选项(SOL_SOCKET, SO_RCVBUF, 65536)
  s.设置选项(SOL_SOCKET, SO_SNDBUF, 65536)
  s.设置选项(IPPROTO_TCP, TCP_NODELAY, 1)
  设 读回 为 s.读取选项(SOL_SOCKET, SO_REUSEADDR) == 1
  如果 s.读取选项(SOL_SOCKET, SO_RCVBUF) > 0:
    如果 s.读取选项(SOL_SOCKET, SO_SNDBUF) > 0:
      如果 s.读取选项(IPPROTO_TCP, TCP_NODELAY) == 1:
        设 读回 为 读回 且 真
      否则:
        设 读回 为 假
  打印("OPT=" + 转字符串(读回))
  s.绑定("127.0.0.1", 0)
  s.监听(4)
  设 端口 为 s.本地地址()[1]
  设 c 为 新建TCP套接字()
  c.设置超时(2.0)
  c.连接("127.0.0.1", 端口)
  设 接受 为 s.接受()
  设 peer 为 接受[0]
  c.发送全部(b"py-ping")
  设 got 为 peer.接收(32)
  打印("TCP=" + 转字符串(got == b"py-ping"))
  peer.关闭()
  c.关闭()
  s.关闭()
  设 u1 为 新建UDP套接字()
  u1.绑定("127.0.0.1", 0)
  设 up 为 u1.本地地址()[1]
  设 u2 为 新建UDP套接字()
  u2.发送到(b"udp-ok", "127.0.0.1", up)
  设 ur 为 u1.接收自(32)
  打印("UDP=" + 转字符串(ur[0] == b"udp-ok"))
  u1.关闭()
  u2.关闭()
  设 对 为 新建套接字对(空, 假)
  对[0].发送全部(b"pair-ok")
  设 pg 为 对[1].接收(32)
  打印("PAIR=" + 转字符串(pg == b"pair-ok"))
  对[0].关闭()
  对[1].关闭()
  写入文件("idx_tmp.json", "{}")
  设 ok 为 保存索引替换("idx_tmp.json", "idx_tgt.json")
  打印("REPLACE=" + 转字符串(ok == 真) + "," + 转字符串(文件存在("idx_tgt.json")))
  设 总 为 新建 事件总线()
  总.订阅("坏", 坏处理)
  设 结果 为 总.发布("坏", {})
  打印("ERRCOUNT=" + 转字符串(长(结果.错误表)))
主程序()
'''
    env = {"LIGHT_MERGE": dt.light_merge_root()}
    r = run_light_source(src, timeout=120, env=env)
    assert_success(r, "Python 腿会话/事件/套接字冒烟")
    out = r.stdout
    assert "WIN=True" in out or "WIN=False" in out, r.output
    m_unix = re.search(r"unix=([^,\s]+)", out)
    assert m_unix is not None, r.output
    if "WIN=True" in out:
        assert m_unix.group(1) == "None", r.output
    else:
        assert m_unix.group(1).isdigit(), r.output
    assert "PAIRFAM=True" in out, r.output
    assert "OPT=True" in out, r.output
    assert "TCP=True" in out, r.output
    assert "UDP=True" in out, r.output
    assert "PAIR=True" in out, r.output
    assert "REPLACE=True,True" in out, r.output
    assert "ERRCOUNT=1" in out, r.output
    assert "[事件总线]" in r.stderr and "boom" in r.stderr, r.output


def _extract_light_segment(source: str, name: str) -> str:
    lines = source.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.startswith(f"段落 {name}("):
            start = i
            break
    assert start is not None, f"找不到段落 {name}"
    out = [lines[start]]
    for line in lines[start + 1:]:
        if line and not line[0].isspace():
            break
        out.append(line)
    return "\n".join(out)


def test_python_leg_cd_target_function():
    """从 工具_bash.light 实时抽取函数体跑 Python 腿（整模块导入被既有 外部命令.light 的宿主不兼容阻断）。"""
    bash = (Path(ROOT) / "src/工具_bash.light").read_text(encoding="utf-8")
    fn_tilde = _extract_light_segment(bash, "展开波浪号")
    fn_cd = _extract_light_segment(bash, "解析cd目标")
    abs_target = "C:/proj/work" if os.name == "nt" else "/tmp/proj/work"
    src = (
        "从 路径运算 导入 是绝对\n"
        "导入 sys\n"
        "段落 展开变量(文本, 变量表, 可展):\n"
        '  返回 ["ok": 真, "值": 文本, "理由": ""]\n'
        f"{fn_tilde}\n\n{fn_cd}\n\n"
        "段落 主程序:\n"
        '  设 基 为 绝对路径(".")\n'
        '  设 当前 为 连接路径(连接路径(基, "proj"), "work")\n'
        f'  设 r1 为 解析cd目标("子目录", 真, {{}}, 当前)\n'
        '  设 期望1 为 绝对路径(连接路径(当前, "子目录"))\n'
        '  打印("CD1=" + 转字符串(r1["ok"]) + "," + 转字符串(r1["路径"] == 期望1))\n'
        '  设 r2 为 解析cd目标("..", 真, {}, 当前)\n'
        '  设 期望2 为 绝对路径(连接路径(当前, ".."))\n'
        '  打印("CD2=" + 转字符串(r2["ok"]) + "," + 转字符串(r2["路径"] == 期望2))\n'
        '  设 r3 为 解析cd目标("../../../逃逸", 真, {}, 当前)\n'
        '  设 期望3 为 连接路径(绝对路径(连接路径(连接路径(连接路径(当前, ".."), ".."), "..")), "逃逸")\n'
        '  打印("CD3=" + 转字符串(r3["ok"]) + "," + 转字符串(r3["路径"] == 期望3))\n'
        f'  设 r4 为 解析cd目标("{abs_target}", 假, {{}}, 当前)\n'
        f'  设 期望4 为 绝对路径("{abs_target}")\n'
        '  打印("CD4=" + 转字符串(r4["ok"]) + "," + 转字符串(r4["路径"] == 期望4))\n'
        '  设 r5 为 解析cd目标("", 真, {}, 当前)\n'
        '  设 r6 为 解析cd目标("-", 真, {}, 当前)\n'
        '  打印("REJECT=" + 转字符串(r5["ok"]) + "," + 转字符串(r6["ok"]))\n'
        "主程序()\n"
    )
    env = {"LIGHT_MERGE": dt.light_merge_root()}
    r = run_light_source(src, timeout=120, env=env)
    assert_success(r, "Python 腿 解析cd目标")
    out = r.stdout
    assert "CD1=True,True" in out, r.output
    assert "CD2=True,True" in out, r.output
    assert "CD3=True,True" in out, r.output
    assert "CD4=True,True" in out, r.output
    assert "REJECT=False,False" in out, r.output


_NATIVE_PROBE = r'''
从 套接字 导入 新建TCP套接字, 新建UDP套接字, 新建套接字对, SOL_SOCKET, SO_REUSEADDR, SO_RCVBUF, SO_SNDBUF, IPPROTO_TCP, TCP_NODELAY
从 工具_bash 导入 解析cd目标, 检查cd目标安全

段落 主():
  设 s 为 新建TCP套接字()
  s.设置选项(SOL_SOCKET, SO_REUSEADDR, 1)
  s.设置选项(SOL_SOCKET, SO_RCVBUF, 65536)
  s.设置选项(SOL_SOCKET, SO_SNDBUF, 65536)
  s.设置选项(IPPROTO_TCP, TCP_NODELAY, 1)
  如果 s.读取选项(SOL_SOCKET, SO_REUSEADDR) == 1:
    如果 s.读取选项(SOL_SOCKET, SO_RCVBUF) > 0:
      如果 s.读取选项(SOL_SOCKET, SO_SNDBUF) > 0:
        如果 s.读取选项(IPPROTO_TCP, TCP_NODELAY) == 1:
          打印("OPT=OK")
        否则:
          打印("OPT=NODELAY_BAD")
      否则:
        打印("OPT=SNDBUF_BAD")
    否则:
      打印("OPT=RCVBUF_BAD")
  否则:
    打印("OPT=REUSE_BAD")
  s.绑定("127.0.0.1", 0)
  s.监听(4)
  设 端口 为 s.本地地址()[1]
  设 c 为 新建TCP套接字()
  c.连接限时("127.0.0.1", 端口, 2.0)
  设 接受 为 s.接受()
  设 peer 为 接受[0]
  peer.设置超时(2.0)
  c.发送全部(b"native-ping")
  设 got 为 peer.接收(64)
  如果 got == b"native-ping":
    打印("TCP=OK")
  否则:
    打印("TCP=BAD")
  peer.关闭()
  c.关闭()
  s.关闭()
  设 u1 为 新建UDP套接字()
  u1.设置超时(2.0)
  u1.绑定("127.0.0.1", 0)
  设 up 为 u1.本地地址()[1]
  设 u2 为 新建UDP套接字()
  u2.发送到(b"u-ok", "127.0.0.1", up)
  设 ur 为 u1.接收自(64)
  如果 ur[0] == b"u-ok":
    打印("UDP=OK")
  否则:
    打印("UDP=BAD")
  u1.关闭()
  u2.关闭()
  设 对 为 新建套接字对(空, 假)
  对[0].发送全部(b"pair-ok")
  对[1].设置超时(2.0)
  设 pg 为 对[1].接收(64)
  如果 pg == b"pair-ok":
    打印("PAIR=OK")
  否则:
    打印("PAIR=BAD")
  对[0].关闭()
  对[1].关闭()
  设 基 为 绝对路径(".")
  设 当前 为 连接路径(连接路径(基, "proj"), "work")
  设 r1 为 解析cd目标("子目录", 真, {}, 当前)
  设 路径1 为 r1["路径"] + ""
  设 期望拼1 为 连接路径(当前, "子目录")
  设 期望 为 绝对路径(期望拼1)
  如果 r1["ok"] == 真:
    如果 路径1 == 期望:
      打印("CD1=OK")
    否则:
      打印("CD1=BAD:" + 路径1)
  否则:
    打印("CD1=FAIL")
  设 r2 为 解析cd目标("..", 真, {}, 当前)
  设 路径2 为 r2["路径"] + ""
  设 期望拼2 为 连接路径(当前, "..")
  设 期望2 为 绝对路径(期望拼2)
  如果 r2["ok"] == 真:
    如果 路径2 == 期望2:
      如果 路径2.查找("..") < 0:
        打印("CD2=OK")
      否则:
        打印("CD2=BADNORM:" + 路径2)
    否则:
      打印("CD2=BAD:" + 路径2)
  否则:
    打印("CD2=FAIL")
  设 abs路径 为 "__ABSPATH__"
  设 r4 为 解析cd目标(abs路径, 假, {}, 当前)
  设 路径4 为 r4["路径"] + ""
  设 期望4 为 绝对路径(abs路径)
  如果 r4["ok"] == 真:
    如果 路径4 == 期望4:
      打印("CD4=OK")
    否则:
      打印("CD4=BAD:" + 路径4)
  否则:
    打印("CD4=FAIL")
  设 r3 为 解析cd目标("../../../逃逸", 真, {}, 当前)
  设 路径3 为 r3["路径"] + ""
  如果 r3["ok"] == 真:
    如果 路径3.查找("..") < 0:
      打印("CD3=OK")
    否则:
      打印("CD3=BADNORM:" + 路径3)
  否则:
    打印("CD3=FAIL")
  设 安1 为 检查cd目标安全(路径1, 基, 当前)
  设 安2 为 检查cd目标安全(路径3, 基, 当前)
  如果 安1["ok"] == 真:
    如果 安2["ok"] == 假:
      打印("SAFE=OK")
    否则:
      打印("SAFE=BAD2")
  否则:
    打印("SAFE=BAD1")
主()
'''

def test_native_probe_socket_and_cd(workdir):
    abs_target = "C:/proj/work" if os.name == "nt" else "/tmp/proj/work"
    probe_src = _NATIVE_PROBE.replace("__ABSPATH__", abs_target)
    src = workdir / "probe_t1127.light"
    src.write_text(probe_src, encoding="utf-8", newline="\n")
    exe = _compile(src, workdir / "probe_t1127.exe")
    r = dt.run_native(exe, timeout=60)
    assert r.returncode == 0, (
        f"原生探针失败 rc={r.returncode}\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}"
    )
    lines = [ln.strip() for ln in r.stdout.replace("\r", "").splitlines() if ln.strip()]
    for want in ("OPT=OK", "TCP=OK", "UDP=OK", "PAIR=OK", "CD1=OK", "CD2=OK", "CD3=OK", "CD4=OK", "SAFE=OK"):
        assert want in lines, f"原生探针缺少 {want}:\n{r.stdout}\n{r.stderr}"