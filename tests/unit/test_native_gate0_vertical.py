# -*- coding: utf-8 -*-
"""T-0929 门禁：原生编译 Gate 0 模块级竖切（选择器 + 流式 + HTTP服务端
+ 最小驱动 + Gate0 专用 ssl/codecs 最小桩），并固化 Go/No-Go 证据。

当前结论：**No-Go**（止损根因已定位到 light-merge 原生后端，不在 T-0929 允许修改路径内）。
判据：
  1. Gate0 专用 ssl/codecs 最小桩纯光明（零 py-import）且逐模块原生真编译；
  2. 显式搜索路径只含 Gate0 三模块 + 直接依赖 + light-merge/stdlib 门面 + Gate0 桩，
     不引入 沙箱统一 / 批0 / 批A 模块；
  3. 选择器 / HTTP服务端 可原生编译；流式 在类内 `生成`（YieldStmt）处被原生后端
     拒绝（NotImplementedError），最小复现与最小驱动均命中同一根因；
  4. 报告 docs/native_gate0_report.md 落盘 No-Go 结论、命令、输出与止损根因。
"""
from __future__ import annotations

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
GATE0_DIR = os.path.join(NATIVE_STUBS, "gate0")
STANDARD_STDLIB = os.path.join(ROOT, "stdlib")
REPORT = os.path.join(ROOT, "docs", "native_gate0_report.md")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402


def _gate0_paths():
    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    return [GATE0_DIR, STANDARD_STDLIB, lm]


def _compile_outcome(src, out):
    try:
        produced = dt.compile_native_light(
            src, str(out), search_paths=_gate0_paths(), optimize_level=0,
        )
        return True, produced, ""
    except Exception as exc:  # noqa: BLE001 - 需要把原生后端错误原文留作证据
        return False, "", f"{type(exc).__name__}: {exc}"


@pytest.mark.parametrize("stub_name", ["ssl", "codecs"])
def test_gate0_stub_pure_light_and_compiles(stub_name, tmp_path):
    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    path = os.path.join(GATE0_DIR, stub_name + ".light")
    assert os.path.isfile(path), f"缺少 Gate0 最小桩：{path}"
    imports = dt.read_imports(path)
    assert imports == [], f"Gate0 桩必须零导入纯光明，实际：{imports}"
    assert not any(dt._is_python_ecosystem(i) for i in imports)
    out = tmp_path / (stub_name + ".exe")
    produced = dt.compile_native_light(
        path, str(out), search_paths=[GATE0_DIR, lm], optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0


def test_gate0_search_paths_isolated_from_batch0():
    paths = [os.path.abspath(p) for p in _gate0_paths()]
    assert paths[0] == os.path.abspath(GATE0_DIR)
    assert os.path.abspath(NATIVE_STUBS) not in paths
    allowed_imports = {
        "stdlib/选择器.light": {"selectors", "ssl", "errno", "time"},
        "stdlib/流式.light": {"socket", "ssl", "sys", "codecs", "time", "选择器"},
        "stdlib/HTTP服务端.light": {"socket", "sys", "time", "选择器"},
        "native_stubs/gate0/最小驱动.light": {
            "socket", "sys", "time", "选择器", "HTTP服务端", "流式",
        },
    }
    batch0 = set(dt.BATCH0_MODULES)
    for rel, expected in allowed_imports.items():
        imports = set(dt.read_imports(os.path.join(ROOT, rel)))
        assert imports <= expected, (rel, imports - expected)
        assert not (imports & batch0), (rel, imports & batch0)
    # 原生解析只落到 gate0/项目 stdlib/light-merge stdlib
    for name in ("ssl", "codecs", "选择器"):
        resolved = dt.resolve_import(name, _gate0_paths())
        assert resolved.startswith(("native_stubs/gate0/", "stdlib/", "light-merge/stdlib/")), (
            name, resolved)


def test_gate0_compile_matrix_and_stop_loss_root_cause(tmp_path):
    matrix = {}
    for rel, label in (
        ("stdlib/选择器.light", "选择器"),
        ("stdlib/HTTP服务端.light", "HTTP服务端"),
        ("stdlib/流式.light", "流式"),
        ("native_stubs/gate0/最小复现_类内生成.light", "最小复现"),
        ("native_stubs/gate0/最小驱动.light", "最小驱动"),
    ):
        ok, produced, err = _compile_outcome(
            os.path.join(ROOT, rel), tmp_path / (label + ".exe"))
        matrix[label] = {"ok": ok, "produced": produced, "error": err}

    # 选择器 + HTTP服务端 两个模块当前可原生编译（门面/生成器以外的竖切面）
    assert matrix["选择器"]["ok"], matrix["选择器"]["error"]
    assert matrix["HTTP服务端"]["ok"], matrix["HTTP服务端"]["error"]
    assert os.path.isfile(matrix["选择器"]["produced"])
    assert os.path.isfile(matrix["HTTP服务端"]["produced"])

    # 止损根因：stdlib/流式.light 类内生成方法（YieldStmt）被原生后端拒绝
    stream = matrix["流式"]
    assert stream["ok"] is False, "流式 意外可编：需按 Go 路径更新最小驱动与报告"
    err = stream["error"]
    assert "YieldStmt" in err, err
    assert "生成" in err, err
    assert "原生后端暂不支持" in err, err
    # 最小复现必须命中同一根因
    repro = matrix["最小复现"]
    assert repro["ok"] is False
    assert "YieldStmt" in repro["error"] and "生成" in repro["error"]
    # 最小驱动依赖 流式 → 同样阻塞
    driver = matrix["最小驱动"]
    assert driver["ok"] is False
    assert "YieldStmt" in driver["error"] and "生成" in driver["error"]


def test_gate0_ssl_codecs_stub_runtime_smoke(tmp_path):
    src = tmp_path / "gate0_stub_smoke.light"
    src.write_text(
        "从 codecs 导入 增量解码器\n"
        "导入 ssl\n"
        "段落 主():\n"
        "  设 解码器 为 新建 增量解码器()\n"
        "  打印(\"DEC=\" + 解码器.decode(b\"hi\", 假))\n"
        "  设 上下文 为 ssl.create_default_context()\n"
        "  打印(\"CTX=\" + 转字符串(上下文 != 空))\n"
        "  返回 0\n",
        encoding="utf-8",
    )
    out = tmp_path / "gate0_stub_smoke.exe"
    produced = dt.compile_native_light(
        str(src), str(out), search_paths=_gate0_paths(), optimize_level=0,
    )
    assert os.path.isfile(produced)
    p = dt.run_native(produced, cwd=str(tmp_path))
    assert p.returncode == 0, p.stdout + p.stderr
    assert "DEC=hi" in p.stdout
    assert "CTX=真" in p.stdout
    assert "TLS不支持错误" not in p.stdout + p.stderr


def test_gate0_report_exists_and_declares_no_go():
    assert os.path.isfile(REPORT), "缺少 Gate0 报告 docs/native_gate0_report.md"
    text = open(REPORT, encoding="utf-8").read()
    assert "No-Go" in text
    assert "YieldStmt" in text and "生成" in text
    assert "最小复现" in text
    assert "ssl.light" in text and "codecs.light" in text
    assert "选择器" in text and "流式" in text and "HTTP服务端" in text
    assert "最小驱动" in text