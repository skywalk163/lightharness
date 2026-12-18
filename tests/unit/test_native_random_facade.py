# -*- coding: utf-8 -*-
"""T-1029 门禁：stdlib/随机.light 纯光明实现（解除传递空壳阻塞）。

校验：
  1. `stdlib/随机.light` 含真实段落实现（非 decl 0 空壳），导出面包含消费方
     （T-0987 `src/会话存储.light` 的 `安全随机令牌`、`src/遥测.light` 的
     `随机整数`）实际使用的接口；
  2. 原生编译 + 运行最小探针：`随机种子`/`随机整数` 与 `.py` 源码腿同种子逐位一致，
     `安全随机令牌` 返回消费方需要形态（默认 32 字节 -> 64 位十六进制）；
  3. 复测 `src/会话存储.light` 原生编译，确认 `随机` 空壳阻塞已解除（后续若命中
     其他门面空壳，如 `线程`，由对应收口卡处理，不再归因 `随机`）。
"""
from __future__ import annotations

import os
import random
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
RANDOM_LIGHT = os.path.join(ROOT, "stdlib", "随机.light")
SESSION_STORE = os.path.join(ROOT, "src", "会话存储.light")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402


def _read_light():
    with open(RANDOM_LIGHT, encoding="utf-8") as f:
        return f.read()


def _paragraph_names(text):
    return re.findall(r"(?m)^\s*段落\s+([^\s(:]+)", text)


def test_random_light_is_real_implementation_not_decl_shell():
    text = _read_light()
    names = _paragraph_names(text)
    assert len(names) >= 16, f"随机.light 段落数过少（疑似仍为空壳）：{names}"
    assert re.search(r"(?m)^\s*导出\s+.*随机整数", text)
    assert re.search(r"(?m)^\s*导出\s+.*安全随机令牌", text)
    for required in ("随机整数", "随机种子", "安全随机令牌", "随机浮点", "随机选择", "随机洗牌"):
        assert required in names, f"缺少纯光明段落：{required}"
    # 所有导出名都应有对应段落实现（随机位为内部段落、不导出）
    exports = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("导出 "):
            exports.extend(tok for tok in s[len("导出 "):].replace("。", " ").split())
    missing = [name for name in exports if name not in names]
    assert not missing, f"导出但未实现的接口：{missing}"
    assert "\r\n" not in text, "随机.light 必须保持 LF 行尾"


def _native_paths():
    lm = dt.light_merge_stdlib()
    if not lm or not dt.light_merge_root():
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    return dt.native_leg_paths(include_gate0=False)


def pytest_skip(reason):
    pytest.skip(reason)


def test_random_light_native_probe_matches_python_leg(tmp_path):
    paths = _native_paths()
    probe_src = """从 随机 导入 随机种子, 随机整数, 随机浮点, 安全随机令牌
段落 主():
  随机种子(12345)
  设 a 为 随机整数(1, 100)
  设 b 为 随机整数(1, 100)
  设 c 为 随机整数(1, 100)
  随机种子(7)
  设 f 为 随机浮点(0.0, 1.0)
  设 t 为 安全随机令牌()
  设 t8 为 安全随机令牌(8)
  打印(转字符串(a) 加上 "," 加上 转字符串(b) 加上 "," 加上 转字符串(c))
  打印(转字符串(f))
  打印(转字符串(长(t)) 加上 "," 加上 转字符串(长(t8)))
  返回 0
主()
"""
    src_path = tmp_path / "probe_random.light"
    out_path = tmp_path / "probe_random.exe"
    src_path.write_text(probe_src, encoding="utf-8", newline="\n")
    produced = dt.compile_native_light(
        str(src_path), str(out_path), search_paths=paths, optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0
    p = dt.run_native(produced, timeout=30)
    assert p.returncode == 0, p.stdout + p.stderr
    lines = [line.strip() for line in p.stdout.strip().splitlines() if line.strip()]
    assert len(lines) == 3, lines

    # 源码腿（.py）同种子对拍
    random.seed(12345)
    expected_ints = ",".join(str(random.randint(1, 100)) for _ in range(3))
    assert lines[0] == expected_ints, (lines[0], expected_ints)
    random.seed(7)
    expected_float = repr(random.uniform(0.0, 1.0))
    assert abs(float(lines[1]) - float(expected_float)) < 1e-6, (lines[1], expected_float)
    # 安全随机令牌：默认 32 字节 -> 64 位十六进制；8 字节 -> 16 位
    assert lines[2] == "64,16", lines[2]


def test_session_store_native_compile_no_longer_blocked_by_random_shell(tmp_path):
    paths = _native_paths()
    try:
        produced = dt.compile_native_light(
            SESSION_STORE, str(tmp_path / "session_store.exe"),
            search_paths=paths, optimize_level=0,
        )
        assert produced and os.path.isfile(produced)
        return
    except Exception as exc:  # noqa: BLE001 - 复测需保留真实报错
        msg = str(exc)
    assert "decl 0 空壳" not in msg or "模块 '随机'" not in msg, (
        f"随机 空壳阻塞仍存在：{msg[:500]}"
    )
    # 随机 解析到本仓纯光明实现，而非空壳/同名 .py
    resolved = dt.resolve_import("随机", paths)
    assert resolved == "stdlib/随机.light", resolved