# -*- coding: utf-8 -*-
"""T-0929/T-0958/T-0972 门禁：原生编译 Gate 0 模块级竖切复跑（选择器 + 流式
+ HTTP服务端 + 最小驱动 + Gate0 专用 ssl/codecs 最小桩），并固化复跑后的 Go/No-Go 证据。

最新复跑结论（2026-12-17，修复后）：**Go（7 对象全部原生编译 OK，最小驱动
HTTP 并发回声 + chunked SSE 回环真跑通过：ECHO_COUNT=4、SSE_STATUS=200、
SSE_FRAMES=3）。**
T-0954/T-0955/T-0956/T-0957 四项修复合入后，T-0971（light 提交 `dbe738718`）解除
`否则 如果`（elif）生成点预扫与类内异步生成器：
  1. Gate0 专用 ssl/codecs 最小桩纯光明（零 py-import）且可逐模块原生编译；
  2. 7 对象矩阵：`gate0/ssl`、`gate0/codecs`、`选择器`、`HTTP服务端`、`流式`、
     `最小复现_类内生成` 原生编译 OK（6/7）；T-0958 的 `流式` RuntimeError
     已解除，`流式` 自身产物 779264 字节；
  3. `最小复现_类内生成` 真跑 `BYTES=2`；elif 最小复现编译并真跑输出 `零`/`一`；
     HTTP服务端端口探针返回真实整数；Gate0 codecs/ssl 冒烟通过（无回归）；
  4. 仍阻塞：`最小驱动.light` 编译期报 `NotImplementedError: 未定义的段落：
     并发等待`（`并发等待` 在转译腿映射 `asyncio.gather`，原生 typed 后端
     未提供对应内建映射）。临时旁路探针（不入库）另暴露同步 `主` 中 `等待`
     不驱动协程、以及顺序等待后运行期 `0xC0000374` 堆损坏；因直属编译阻塞未过，
     最小驱动回环仍未执行，故如实保持 No-Go，详见报告 §10。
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


def test_gate0_compile_matrix_and_loopback_go(tmp_path):
    """修复后 Gate 0 复跑：7 对象编译全 OK，最小驱动回环真跑通过（Go）。"""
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

    for label in ("gate0/ssl", "gate0/codecs", "选择器", "HTTP服务端", "流式", "最小复现", "最小驱动"):
        assert matrix[label]["ok"], f"{label} 应可原生编译: {matrix[label]['error']}"
        assert os.path.isfile(matrix[label]["produced"])
        assert os.path.getsize(matrix[label]["produced"]) > 0

    # 最小驱动真跑：HTTP 并发回声 + chunked SSE 回环（Gate 0 Go 口径）
    p = dt.run_native(matrix["最小驱动"]["produced"], cwd=str(tmp_path), timeout=20)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "ECHO_COUNT=4" in p.stdout, p.stdout + p.stderr
    assert 'ECHO_FIRST=[200, "echo:GET:/echo:0"]' in p.stdout, p.stdout + p.stderr
    assert "SSE_STATUS=200" in p.stdout, p.stdout + p.stderr
    sse_frames = [
        ln.split("=", 1)[1].strip()
        for ln in p.stdout.splitlines() if ln.startswith("SSE_FRAMES=")
    ]
    assert sse_frames and int(sse_frames[0]) >= 3, p.stdout + p.stderr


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
    """T-0971 回归：类方法内 `如果`/`否则 如果` 各一个 `生成` 编译通过并真跑。

    T-0958 时 `_iter_ast_children` 不下探 `IfStatement.elseif_bodies`
    （List[List[ASTNode]]）导致预扫少算恢复点；T-0971 修复嵌套列表遍历后，
    本最小复现应编译通过，真跑输出 `零`、`一`。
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
    produced = _compile_ok(str(src), tmp_path / "gate0_elif_yield.exe")
    p = dt.run_native(produced, cwd=str(tmp_path))
    assert p.returncode == 0, p.stdout + p.stderr
    assert [ln.strip() for ln in p.stdout.splitlines() if ln.strip()] == ["零", "一"], (
        p.stdout + p.stderr
    )


def test_gate0_report_exists_and_records_rerun_no_go():
    assert os.path.isfile(REPORT), "缺少 Gate0 报告 docs/native_gate0_report.md"
    text = open(REPORT, encoding="utf-8").read()
    assert "No-Go" in text
    assert "YieldStmt" in text and "生成" in text
    assert "最小复现" in text
    assert "ssl.light" in text and "codecs.light" in text
    assert "选择器" in text and "流式" in text and "HTTP服务端" in text
    assert "最小驱动" in text
    # T-0958/T-0972 复跑章节与精确剩余根因/下一步必须在报告里落盘
    assert "复跑（T-0958）" in text
    assert "复跑（T-0972）" in text
    assert "dbe738718" in text
    assert "b237f6cb" in text
    assert "elseif_bodies" in text and "_iter_ast_children" in text
    assert "HTTP客户端.按行读取" in text
    assert "未定义的段落：并发等待" in text
    assert "0xC0000374" in text
    assert "BYTES=2" in text
    assert "PORT=" in text
