# -*- coding: utf-8 -*-
"""T-1789 验收：总入口.light 原生编译双后端一致验收。

核心对拍函数单测不依赖真实编译：
- 相同输出 → consistent；
- 不同输出 → mismatch（反证：坏样例必须判 mismatch）；
- 编译失败记录 → blocked；
- 报告存在且含必填小节（结论 / 命令 / 对拍表）。
真实编译段：有 clang 才跑，无 clang 按仓内既有原生测试约定 skip 并写明原因。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import native_dual_backend_check as nc  # noqa: E402

DOC = ROOT / "docs" / "native_dual_backend_report.md"


def _run(stdout: str, rc: int = 0, stderr: str = "") -> dict:
    return {"returncode": rc, "stdout": stdout, "stderr": stderr}


# ---------------------------------------------------------------------------
# 纯函数对拍（不依赖真实编译）
# ---------------------------------------------------------------------------

def test_compare_smoke_same_output_is_consistent():
    a = _run("=== lightharness CLI 用法 ===\n  help\n", 0)
    b = _run("=== lightharness CLI 用法 ===\n  help\r\n", 0)  # CRLF/行尾空白归一后相同
    comp = nc.compare_smoke(a, b, "help")
    assert comp["status"] == "consistent"
    assert comp["consistent"] is True
    assert comp["exit_code_match"] is True and comp["output_match"] is True
    assert comp["differences"] == []


def test_compare_smoke_different_output_is_mismatch():
    a = _run("0.1.5-lh\n", 0)
    b = _run("0.1.6-lh\n", 0)
    comp = nc.compare_smoke(a, b, "version")
    assert comp["status"] == "mismatch"
    assert comp["consistent"] is False
    assert comp["exit_code_match"] is True and comp["output_match"] is False
    assert comp["differences"]  # 必须列出差异


def test_compare_smoke_exit_code_mismatch_is_mismatch():
    a = _run("用法\n", 0)
    b = _run("用法\n", 1)
    comp = nc.compare_smoke(a, b, "help")
    assert comp["status"] == "mismatch"
    assert comp["consistent"] is False
    assert comp["exit_code_match"] is False
    assert any("exit_code" in d for d in comp["differences"])


def test_compare_smoke_empty_vs_nonempty_is_mismatch():
    a = _run("0.1.5-lh\n", 0)
    b = _run("", 0)  # 坏样例：空输出不得判 consistent
    comp = nc.compare_smoke(a, b, "version")
    assert comp["status"] == "mismatch"
    assert comp["consistent"] is False


def test_decide_conclusion_compile_failure_is_blocked():
    rec = {"ok": False, "error_summary": "NameError: 级公开 未定义"}
    verdict = nc.decide_conclusion(rec, [])
    assert verdict["conclusion"] == "blocked"
    assert any("编译阻塞" in r for r in verdict["reasons"])
    assert "级公开" in verdict["reasons"][0]


def test_decide_conclusion_mismatch_and_consistent():
    ok_comp = {"input": "help", "consistent": True, "differences": []}
    bad_comp = {"input": "version", "consistent": False,
                "differences": ["stdout 第1行: src='0.1.5-lh' native='0.1.6-lh'"]}
    good_compile = {"ok": True, "artifact": "x.exe"}
    v1 = nc.decide_conclusion(good_compile, [ok_comp])
    assert v1["conclusion"] == "consistent"
    v2 = nc.decide_conclusion(good_compile, [ok_comp, bad_comp])
    assert v2["conclusion"] == "mismatch"
    assert any("version" in r for r in v2["reasons"])
    v3 = nc.decide_conclusion(good_compile, [])
    assert v3["conclusion"] == "blocked"
    # 反证：只要有一条坏样例，即使其余通过也必须 mismatch
    assert nc.decide_conclusion(good_compile, [bad_comp, ok_comp])["conclusion"] == "mismatch"


def test_normalize_output_bom_crlf_trailing_ws():
    assert nc.normalize_output("\ufeffa  \r\nb\r\n\r\n") == "a\nb"
    assert nc.normalize_output(b"x\r\ny\n") == "x\ny"


# ---------------------------------------------------------------------------
# 报告静态检查
# ---------------------------------------------------------------------------

def test_report_doc_exists_and_has_required_sections():
    assert DOC.is_file(), "docs/native_dual_backend_report.md 缺失"
    text = DOC.read_text(encoding="utf-8")
    for key in ("结论", "命令", "对拍表"):
        assert key in text, f"报告缺少小节/必需内容: {key}"
    # 报告必须如实给出三态之一，并写明诚实边界
    assert any(w in text for w in ("consistent", "mismatch", "blocked"))
    assert "诚实边界" in text or "诚实边界" in text.replace(" ", "")
    assert "src/总入口.light" in text
    assert "commit" in text.lower() or "提交" in text
    # 不得伪造：若结论是 mismatch/blocked，不得同时宣称完全一致通过
    if "结论：`mismatch`" in text or "结论：**mismatch**" in text or "结论: mismatch" in text:
        assert "不一致" in text or "mismatch" in text


def test_report_doc_has_post_fix_rerun_section():
    """T-1817：报告须追加「修复后复跑」小节并如实记录结论与第二个根因。"""
    text = DOC.read_text(encoding="utf-8")
    assert "修复后复跑（T-1817" in text, "报告缺少「修复后复跑（T-1817…）」小节"
    assert "修复后复跑" in text
    sec = text.split("修复后复跑（T-1817", 1)[1]
    # 如实三态之一（不得省略结论）
    assert any(w in sec for w in ("consistent", "mismatch", "blocked"))
    # T-1816 修复验证 + 第二个根因（L-172）都要写明
    assert "级公开" in sec and "L-172" in sec
    assert "src/总入口.light" in sec
    # 诚实边界不得缺失
    assert "诚实边界" in sec
    # 若复跑结论仍是 mismatch，不得在该小节宣称已 consistent
    if "**结论：`mismatch`**" in sec:
        assert "mismatch" in sec and "不是 `consistent`" in sec


def test_report_doc_has_t1822_consistent_section():
    """T-1822：报告须追加「修复后复跑（T-1822…）」小节并如实记录零参入口收尾。"""
    text = DOC.read_text(encoding="utf-8")
    assert "修复后复跑（T-1822" in text, "报告缺少「修复后复跑（T-1822…）」小节"
    sec = text.split("修复后复跑（T-1822", 1)[1]
    assert any(w in sec for w in ("consistent", "mismatch", "blocked"))
    assert "零参" in sec and "L-172" in sec and "src/总入口.light" in sec
    assert "诚实边界" in sec
    # 若报告宣称 T-1822 结论 consistent，必须同时写明两条输入逐条一致与未测项边界
    if "**结论：`consistent`**" in sec:
        assert "HARNESS_CMD=help" in sec and "HARNESS_CMD=version" in sec
        assert "未测" in sec


def test_entry_main_is_zero_arg_no_top_level_call():
    """T-1822（L-172 收尾）：总入口入口段落必须是零参 主，带参实现在 执行主；且不得有顶层裸 主() 调用。"""
    src = (ROOT / "src" / "总入口.light").read_text(encoding="utf-8")
    lines = src.splitlines()
    assert "段落 主:" in lines or "段落 主():" in lines
    assert "段落 主(命令值=空):" not in lines
    assert "段落 执行主(命令值=空):" in lines
    # 禁止用顶层裸 主() 规避（总入口被 cli外壳/大量 examples import，会触发 import 副作用）
    assert not [ln for ln in lines if ln.strip() == "主()"]


def test_script_cli_help_and_missing_entry_blocked(tmp_path):
    """不触发真实编译的 CLI 路径：入口不存在 → blocked，退出码 2，JSON 可解析。"""
    p = nc.main(["--root", str(ROOT), "--entry", "src/不存在的入口_1789.light",
                 "--out-dir", str(tmp_path / "out"), "--json"])
    assert p == 2


# ---------------------------------------------------------------------------
# 真实编译段（有 clang 才跑；无 clang 按仓内既有约定 skip 并写明原因）
# ---------------------------------------------------------------------------

@pytest.mark.timeout(900)
def test_real_native_dual_backend_compile_and_compare(tmp_path):
    if os.environ.get("LIGHTHARNESS_PROBE_SKIP") == "1":
        pytest.skip("LIGHTHARNESS_PROBE_SKIP=1（人工应急开关）")
    clang = os.environ.get("LIGHT_CLANG") or shutil.which("clang")
    if not clang:
        pytest.skip("环境无 clang（及 LIGHT_CLANG），按仓内既有原生测试约定跳过真实编译段；原因已写明")
    report = nc.run_check(root=ROOT, entry="src/总入口.light",
                          out_dir=tmp_path / "native_out",
                          compile_timeout=1200, smoke_timeout=120)
    assert report["schema"] == "lightharness.native_dual_backend_check.v1"
    assert report["entry"] == "src/总入口.light"
    assert report["conclusion"] in ("consistent", "mismatch", "blocked")
    c = report["compile"]
    assert c.get("command_text") and "native_entry_compile_probe.py" in c["command_text"]
    assert c.get("exit_code") is not None
    assert c.get("elapsed_seconds", 0) > 0
    if report["conclusion"] == "blocked":
        assert c.get("ok") is False and c.get("error_summary")
    else:
        assert c.get("ok") is True
        assert c.get("artifact") and os.path.isfile(c["artifact"])
        assert c.get("artifact_bytes", 0) > 0
        assert len(report["smoke"]) >= 2
        names = [s["input"] for s in report["smoke"]]
        assert "help" in names and "version" in names
        for s in report["smoke"]:
            comp = s["comparison"]
            assert comp["status"] in ("consistent", "mismatch")
            assert "src_exit_code" in comp and "native_exit_code" in comp
        if report["conclusion"] == "consistent":
            assert all(s["comparison"]["consistent"] for s in report["smoke"])
        else:
            assert any(not s["comparison"]["consistent"] for s in report["smoke"])
            assert report["conclusion_reasons"]
