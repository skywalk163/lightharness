# -*- coding: utf-8 -*-
"""T-0929/T-0958 门禁：原生编译 Gate 0 模块级竖切复跑（选择器 + 流式 + HTTP服务端
+ 最小驱动 + Gate0 专用 ssl/codecs 最小桩），并固化复跑后的 Go/No-Go 证据。

最新复跑结论（T-0958，2026-12-17）：**No-Go（阻塞已收敛到编译器单点）**。
四项编译器修复卡（T-0954 类内生成器 / T-0955 socket/selectors 对象式方法 /
T-0956 可调用值与链式工厂 / T-0957 内建段落与自定义异常类）落地后：
  1. Gate0 专用 ssl/codecs 最小桩纯光明（零 py-import）且可逐模块原生编译；
  2. 选择器 / HTTP服务端 / 最小复现_类内生成 可原生编译；
  3. 最小复现真跑输出 BYTES=2（T-0954 解除）；HTTP服务端 端口() 探针返回真实整数
     （T-0955 解除）；Gate0 codecs 链式 `codecs.getincrementaldecoder("utf-8")()`
     与 `ssl.CERT_NONE` 冒烟真跑通过（T-0955/T-0956/T-0957 解除证据）；
  4. 仍阻塞：`stdlib/流式.light` 编译期报 RuntimeError
     `生成器「HTTP客户端.按行读取」第 2 个 生成 超出预扫到的 1 个恢复点`，
     根因是 light-merge `codegen_typed.py::_iter_ast_children` 不遍历
     `IfStatement.elseif_bodies`（List[List[ASTNode]]）导致生成点预扫少算
     `否则 如果` 分支里的 `生成`；最小驱动依赖流式，同一错误阻塞。
     该根因在 light-merge 仓（不在本卡允许修改路径），详见
     docs/native_gate0_report.md「复跑（T-0958）」章节。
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


def _compile_ok(src, out):
    produced = dt.compile_native_light(
        src, str(out), search_paths=_gate0_paths(), optimize_level=0,
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0
    return produced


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


def test_gate0_compile_matrix_and_remaining_blocker(tmp_path):
    """复跑 7 对象编译矩阵：5 OK + 2 FAIL（同一编译器 elif 生成器预扫单点）。"""
    items = (
        (os.path.join(GATE0_DIR, "ssl.light"), "gate0/ssl"),
        (os.path.join(GATE0_DIR, "codecs.light"), "gate0/codecs"),
        (os.path.join(ROOT, "stdlib/选择器.light"), "选择器"),
        (os.path.join(ROOT, "stdlib/HTTP服务端.light"), "HTTP服务端"),
        (os.path.join(ROOT, "stdlib/流式.light"), "流式"),
        (os.path.join(GATE0_DIR, "最小复现_类内生成.light"), "最小复现"),
        (os.path.join(GATE0_DIR, "最小驱动.light"), "最小驱动"),
    )
    matrix = {}
    for src, label in items:
        ok, produced, err = _compile_outcome(src, tmp_path / (label.replace("/", "_") + ".exe"))
        matrix[label] = {"ok": ok, "produced": produced, "error": err}

    # T-0954 已解除类内生成器编译：最小复现可编译并产出产物
    for label in ("gate0/ssl", "gate0/codecs", "选择器", "HTTP服务端", "最小复现"):
        assert matrix[label]["ok"], f"{label} 应可原生编译: {matrix[label]['error']}"
        assert os.path.isfile(matrix[label]["produced"])
        assert os.path.getsize(matrix[label]["produced"]) > 0

    # 当前唯一编译阻塞（light-merge 编译器单点）：
    # `否则 如果`（elif）分支里的 `生成` 未被 `_段内生成点` 预扫计入。
    for label in ("流式", "最小驱动"):
        entry = matrix[label]
        assert entry["ok"] is False, (
            f"{label} 意外可编：若编译器已修 elif 生成器预扫，请按 Go 路径升级断言与报告"
        )
        err = entry["error"]
        assert err.startswith("RuntimeError: "), err
        assert "生成器「HTTP客户端.按行读取」" in err, err
        assert "第 2 个 `生成` 超出预扫到的 1 个恢复点" in err, err
        assert "预扫与发射走了不同的分支遍历" in err, err
        assert "YieldStmt" not in err, (
            "T-0954 已解除 YieldStmt 缺口；不得再把旧根因当当前阻塞: " + err
        )
        assert "未定义的段落" not in err, err


def test_gate0_minimal_repro_compiles_and_runs_bytes_2(tmp_path):
    """T-0954 证据：类内生成最小复现编译通过且真跑输出 BYTES=2。"""
    out = tmp_path / "repro.exe"
    produced = _compile_ok(os.path.join(GATE0_DIR, "最小复现_类内生成.light"), out)
    p = dt.run_native(produced, cwd=str(tmp_path))
    assert p.returncode == 0, p.stdout + p.stderr
    assert "BYTES=2" in p.stdout, p.stdout + p.stderr


def test_gate0_http_server_port_probe_real_int(tmp_path):
    """T-0955 证据：HTTP服务端.端口() 不再返回空，而是内核分配的真实整数端口。"""
    src = tmp_path / "gate0_port_probe.light"
    src.write_text(
        "从 HTTP服务端 导入 HTTP服务端\n"
        "段落 主():\n"
        "  设 服务 为 新建 HTTP服务端(空, 5.0, \"127.0.0.1\", 0)\n"
        "  设 端口 为 服务.端口()\n"
        "  打印(\"PORT=\" + 转字符串(端口))\n"
        "  打印(\"IS_INT=\" + 转字符串(类型(端口) == \"int\"))\n"
        "  服务.停止()\n"
        "  返回 0\n",
        encoding="utf-8",
    )
    produced = _compile_ok(str(src), tmp_path / "gate0_port_probe.exe")
    p = dt.run_native(produced, cwd=str(tmp_path))
    assert p.returncode == 0, p.stdout + p.stderr
    port_line = [ln for ln in p.stdout.splitlines() if ln.startswith("PORT=")]
    assert port_line, p.stdout + p.stderr
    port_text = port_line[0].split("=", 1)[1].strip()
    assert port_text.isdigit() and int(port_text) > 0, (
        f"端口应为真实正整数而非空/字符串占位: {port_line!r}"
    )
    assert "IS_INT=真" in p.stdout, p.stdout + p.stderr


def test_gate0_ssl_codecs_stub_runtime_smoke(tmp_path):
    """Gate0 桩真跑冒烟：链式工厂调用（T-0956）+ 模块零参段属性（T-0955/T-0957）。"""
    src = tmp_path / "gate0_stub_smoke.light"
    src.write_text(
        "导入 codecs\n"
        "导入 ssl\n"
        "段落 主():\n"
        "  设 解码器 为 codecs.getincrementaldecoder(\"utf-8\")()\n"
        "  打印(\"CHAIN=\" + 解码器.decode(\"你好\".encode(\"utf-8\"), 假))\n"
        "  设 f 为 codecs.getincrementaldecoder\n"
        "  设 d2 为 f(\"utf-8\")()\n"
        "  打印(\"SPLIT=\" + d2.decode(b\"hi\", 假))\n"
        "  打印(\"CERT=\" + 转字符串(ssl.CERT_NONE))\n"
        "  打印(\"MODE=\" + 转字符串(ssl.CERT_REQUIRED()))\n"
        "  设 上下文 为 ssl.create_default_context()\n"
        "  打印(\"CTX=\" + 转字符串(上下文 != 空))\n"
        "  返回 0\n",
        encoding="utf-8",
    )
    produced = _compile_ok(str(src), tmp_path / "gate0_stub_smoke.exe")
    p = dt.run_native(produced, cwd=str(tmp_path))
    assert p.returncode == 0, p.stdout + p.stderr
    assert "CHAIN=你好" in p.stdout, p.stdout + p.stderr
    assert "SPLIT=hi" in p.stdout, p.stdout + p.stderr
    assert "CERT=0" in p.stdout, p.stdout + p.stderr
    assert "MODE=2" in p.stdout, p.stdout + p.stderr
    assert "CTX=真" in p.stdout, p.stdout + p.stderr
    assert "TLS不支持错误" not in p.stdout + p.stderr


def test_gate0_elseif_generator_prescan_minimal_repro(tmp_path):
    """当前剩余阻塞最小复现：类方法内 `如果`/`否则 如果` 各一个 `生成` 即触发。

    根因：light-merge codegen_typed.py::_iter_ast_children 只下探 dataclass 直接
    子节点，IfStatement.elseif_bodies 是 List[List[ASTNode]]（元素是 list 而非
    dataclass）被跳过 → `_段内生成点` 预扫只数到 then_body 的 1 个生成点，发射时
    却按 `否则 如果` 分支再发第 2 个 `生成` → `_gen_typed_yield` 编译期 RuntimeError。
    """
    src = tmp_path / "gate0_elif_yield.light"
    src.write_text(
        "类 盒:\n"
        "  段落 取():\n"
        "    设 i 为 0\n"
        "    当 i < 2:\n"
        "      设 x 为 i\n"
        "      如果 x == 0:\n"
        "        生成 \"零\"\n"
        "        设 i 为 i + 1\n"
        "      否则 如果 x == 1:\n"
        "        生成 \"一\"\n"
        "        设 i 为 i + 1\n"
        "      否则:\n"
        "        设 i 为 i + 1\n"
        "    返回\n"
        "\n"
        "段落 主():\n"
        "  设 b 为 新建 盒()\n"
        "  遍历 项 之 b.取():\n"
        "    打印(项)\n"
        "  返回 0\n",
        encoding="utf-8",
    )
    ok, _produced, err = _compile_outcome(str(src), tmp_path / "gate0_elif_yield.exe")
    assert ok is False, "elif 生成器预扫缺口应仍复现；若已修请同步升级本断言与报告"
    assert err.startswith("RuntimeError: "), err
    assert "生成器「盒.取」" in err, err
    assert "第 2 个 `生成` 超出预扫到的 1 个恢复点" in err, err


def test_gate0_report_exists_and_records_rerun_no_go():
    assert os.path.isfile(REPORT), "缺少 Gate0 报告 docs/native_gate0_report.md"
    text = open(REPORT, encoding="utf-8").read()
    assert "No-Go" in text
    assert "YieldStmt" in text and "生成" in text
    assert "最小复现" in text
    assert "ssl.light" in text and "codecs.light" in text
    assert "选择器" in text and "流式" in text and "HTTP服务端" in text
    assert "最小驱动" in text
    # T-0958 复跑章节与精确剩余根因/下一步必须在报告里落盘
    assert "复跑（T-0958）" in text
    assert "b237f6cb" in text
    assert "elseif_bodies" in text and "_iter_ast_children" in text
    assert "HTTP客户端.按行读取" in text
    assert "BYTES=2" in text
    assert "PORT=" in text
