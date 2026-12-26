# -*- coding: utf-8 -*-
"""T-1342 门禁：代理/会话跨对象引用共享（会话事件不丢失）。

背景（T-1341 定位、T-1342 本仓侧修复）：
  原生腿旧运行时把对象存进字段/集合时按“值拷贝”，代理循环 构造时
  `设 己.会话对象 为 会话对象` 存下的是副本；之后对原会话对象 记录事件，
  代理侧读回仍是旧副本（事件 0 条）。light 仓 T-1341 在编译器运行时层修复了
  可变值引用共享（cell + REF 解引用 + 字典 REF 写透）。

本仓修复（src/会话.light + src/代理.light）：
  - 会话.light 新增显式会话注册表（模块级 字典：会话id → 会话对象）：
    注册会话对象 / 取注册会话对象 / 注销会话对象；
  - 代理.light 的 代理循环 构造即把会话登记进注册表（己.会话标识），
    新增 保存会话对象 / 取会话对象 统一入口；类内所有 己.会话对象 读写
    改为 `设 当前会话 为 己.取会话对象()`（己.会话对象 仅留作兜底快照与
    外部 代理句柄.会话对象 的兼容读取面）。

判实方式（真编译 + 真运行，不伪 PASS）：
  1) Python 腿（tests/unit/test_support.run_light_source）真跑司机：
     构造 代理循环 → 对原会话追加 2 条事件 → 经 代理.取会话对象() 读回 2；
     再 保存会话对象(新会话s2) → s2 追加 1 条 → 读回 s2=1、s1 仍=2；
     注销 s2 后回落字段快照仍=1。
  2) 原生腿：用 light 编译器（LIGHT_MERGE 指定；缺省 ../light-merge）真编译
     司机（从 src/会话.light 导入注表 API）。先跑共享探针：
       探针确认当前编译器运行时具备对象引用共享（light T-1341）才真跑断言；
       探针不通（旧运行时）→ pytest.skip 写明原因，绝不伪 PASS；
       探针通过而司机断言行不符 → 真红。
     注：原生编译器当前对 代理.light 的传递依赖（代理团队→字典值列表）尚不支持，
     故原生腿只编译 会话.light 的注册表契约；代理.light 的集成行为由 Python 腿
     司机 + 结构守卫覆盖（回退代理改动 → Python 腿司机红）。
  3) 结构守卫：代理循环 类内除 构造/保存会话对象/取会话对象 外，不得直接
     读写 己.会话对象（防局部回退成隐藏副本）。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402
import test_support as ts  # noqa: E402

PROXY_LIGHT = os.path.join(ROOT, "src", "代理.light")
SESSION_LIGHT = os.path.join(ROOT, "src", "会话.light")

# ---------------------------------------------------------------- Python 腿司机
PY_DRIVER = """
从 代理 导入 代理循环
从 会话 导入 新建会话, 取注册会话对象, 注销会话对象
从 工具 导入 工具注册表

段落 主程序:
  设 原会话 为 新建会话("s1", ".")
  设 代 为 新建 代理循环(原会话, 空, 新建 工具注册表(), [])
  原会话.记录事件("user/message", 空)
  原会话.记录事件("turn/start", 空)
  设 读回 为 代.取会话对象()
  输出("READ1=" + 转字符串(长度(读回.查询事件("", 0, 0))))
  输出("FIELD1=" + 转字符串(长度(代.会话对象.查询事件("", 0, 0))))
  输出("REG1=" + 转字符串(长度(取注册会话对象("s1").查询事件("", 0, 0))))
  设 新会话 为 新建会话("s2", ".")
  设 标 为 代.保存会话对象(新会话)
  输出("BIND=" + 标)
  新会话.记录事件("turn/start", 空)
  输出("READ2=" + 转字符串(长度(代.取会话对象().查询事件("", 0, 0))))
  输出("FIELD2=" + 转字符串(长度(代.会话对象.查询事件("", 0, 0))))
  输出("S1=" + 转字符串(长度(取注册会话对象("s1").查询事件("", 0, 0))))
  输出("UNREG=" + 转字符串(注销会话对象("s2")))
  输出("AFTER=" + 转字符串(长度(代.取会话对象().查询事件("", 0, 0))))
"""

PY_EXPECT = [
    "READ1=2", "FIELD1=2", "REG1=2",
    "BIND=s2", "READ2=1", "FIELD2=1", "S1=2",
    "UNREG=True", "AFTER=1",
]

# ---------------------------------------------------------------- 原生腿探针
# 只验证“当前 light 编译器运行时是否做到：对象存进字典后、对原对象改状态，字典读回可见”。
PROBE_SRC = """
类 匣:
  属性 表 等于 空
  段落 构造():
    设 己.表 为 []
  段落 加():
    己.表.追加(1)
  段落 取数():
    返回 长度(己.表)

段落 主程序:
  设 表 为 {}
  设 原 为 新建 匣()
  字典设置(表, "k", 原)
  原.加()
  设 回 为 字典获取(表, "k", 空)
  如果 回 == 空:
    输出("SHARE=空")
  否则:
    输出("SHARE=" + 转字符串(回.取数()))
"""

# ---------------------------------------------------------------- 原生腿司机
NATIVE_DRIVER = """
从 会话 导入 新建会话, 注册会话对象, 取注册会话对象, 注销会话对象

段落 主程序:
  设 甲 为 新建会话("s1", ".")
  注册会话对象(甲)
  甲.记录事件("user/message", 空)
  甲.记录事件("turn/start", 空)
  设 读回 为 取注册会话对象("s1")
  输出("READ1=" + 转字符串(长度(读回.查询事件("", 0, 0))))
  输出("TOTAL=" + 转字符串(读回.事件数()))
  设 乙 为 新建会话("s2", ".")
  注册会话对象(乙)
  乙.记录事件("turn/start", 空)
  输出("S1=" + 转字符串(长度(取注册会话对象("s1").查询事件("", 0, 0))))
  输出("S2=" + 转字符串(长度(取注册会话对象("s2").查询事件("", 0, 0))))
  设 注销结果 为 注销会话对象("s2")
  如果 注销结果 == 真:
    输出("UNREG=1")
  否则:
    输出("UNREG=0")
  设 空结 为 取注册会话对象("s2")
  如果 空结 == 空:
    输出("GONE=1")
  否则:
    输出("GONE=0")
"""

NATIVE_EXPECT = [
    "READ1=2", "TOTAL=2", "S1=2", "S2=1", "UNREG=1", "GONE=1",
]


def _run_py(driver: str):
    r = ts.run_light_source(driver, timeout=120)
    return r.rc, [line.strip() for line in r.output.splitlines() if line.strip()], r


def test_proxy_session_sharing_python_leg():
    """Python 腿：代理循环构造即登记会话；原对象追加事件经代理入口即时可见；多会话不串号。"""
    rc, out, r = _run_py(PY_DRIVER)
    assert rc == 0, "Python 腿司机 rc=%s\n输出=%s\nstderr=%s" % (rc, out, r.stderr[-800:])
    assert out == PY_EXPECT, "Python 腿输出不符：got=%s want=%s" % (out, PY_EXPECT)


def _compile_and_run(src_text: str, tmp_path, name: str, timeout: int = 60):
    from dual_track import compile_native_light, native_leg_paths

    src = tmp_path / (name + ".light")
    src.write_text(src_text, encoding="utf-8")
    exe = tmp_path / (name + ".bin")
    produced = compile_native_light(
        str(src), str(exe),
        search_paths=native_leg_paths(include_gate0=False) + [os.path.join(ROOT, "src")],
        optimize_level=0,
    )
    proc = subprocess.run(
        [str(produced)], capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=timeout, cwd=str(tmp_path),
    )
    return proc.returncode, [line.strip() for line in proc.stdout.splitlines() if line.strip()], proc.stderr


def test_session_registry_native_leg(tmp_path):
    """原生腿：真编译 会话.light + 注册表司机，断言登记/读回共享/多会话隔离/注销。"""
    if not dt.light_merge_root():
        pytest.skip("未找到 light 编译器（light-merge 不存在；可用 LIGHT_MERGE 指定），跳过原生腿")
    try:
        p_rc, p_out, p_err = _compile_and_run(PROBE_SRC, tmp_path, "probe")
    except Exception as e:  # 编译工具链缺失/不可用按仓内约定 skip 并写明
        pytest.skip("原生编译环境不可用（%s: %s），跳过原生腿" % (type(e).__name__, str(e)[:200]))
    if p_rc != 0 or p_out != ["SHARE=1"]:
        pytest.skip(
            "当前 light 编译器运行时未含对象引用共享修复（light T-1341；探针 rc=%s 输出=%s）；"
            "请把 LIGHT_MERGE 指向含 T-1341 的 light 仓后重跑。light_root=%s"
            % (p_rc, p_out, dt.light_merge_root())
        )
    rc, out, err = _compile_and_run(NATIVE_DRIVER, tmp_path, "registry")
    assert rc == 0, "原生腿司机 rc=%s 输出=%s stderr=%s" % (rc, out, err[-800:])
    assert out == NATIVE_EXPECT, "原生腿输出不符：got=%s want=%s" % (out, NATIVE_EXPECT)


def test_proxy_session_access_goes_through_registry():
    """结构守卫：代理循环 内除 构造/保存会话对象/取会话对象 外不得直接读写 己.会话对象。"""
    with open(PROXY_LIGHT, encoding="utf-8") as f:
        src = f.read()
    assert "从 会话 导入 注册会话对象, 取注册会话对象" in src
    cls = src[src.index("类 代理循环:"):]
    lines = cls.splitlines()
    allowed = {"构造", "保存会话对象", "取会话对象"}
    cur = None
    offenders = []
    for ln in lines:
        m = re.match(r"^  (?:异步 )?段落 ([^\s(]+)\(", ln)
        if m:
            cur = m.group(1)
            continue
        if "己.会话对象" in ln and cur not in allowed:
            offenders.append((cur, ln.strip()))
    assert not offenders, "以下方法绕过注册表直读 己.会话对象：%s" % offenders[:8]
    assert "保存会话对象" in cls and "取会话对象" in cls


def test_session_registry_functions_exist():
    """会话.light 暴露显式注册表入口（原生腿/集成共用契约）。"""
    with open(SESSION_LIGHT, encoding="utf-8") as f:
        src = f.read()
    for name in ("注册会话对象", "取注册会话对象", "注销会话对象", "会话注册表"):
        assert name in src, "会话.light 缺少注册表成员：%s" % name