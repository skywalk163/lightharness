# -*- coding: utf-8 -*-
"""T-1879（ADR-4E）lightharness 无 Python 验收（M4a/M4b）报告与证据门禁。"""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/light_indep/4e_m4_report.json"
SCRIPT = ROOT / "scripts/indep_verify_m4.py"
ADR = ROOT / "docs/独立化/ADR-4E-lightharness无Python验收.md"
NOTES = ROOT / "docs/native_release_notes.md"
CHECKLIST = ROOT / "docs/native_release_checklist.md"
CAPS = [
    "agent_loop", "tool_registry", "file_read", "file_write", "file_search",
    "file_edit", "http_tls_local", "static_core_plugins",
    "external_dynamic_plugins", "session_persistence", "command_sandbox",
]


def _report():
    return json.loads(REPORT.read_text(encoding="utf-8"))


def _script_module():
    spec = importlib.util.spec_from_file_location("indep_verify_m4", str(SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_report_schema_and_script_check_report():
    r = _report()
    assert r["schema"] == "light.indep.4e_m4_report/v1"
    assert r["task"] == "T-1879" and r["adr"] == "ADR-4E"
    assert r["repo"] == "lightharness"
    assert len(r["commit"]) >= 7
    assert r["platform"]["system"] == "Darwin" or r["platform"]["system"] in ("Linux", "Windows")
    assert r["generated_at"].endswith("+00:00")
    assert r["self_validation"] == {"ok": True, "errors": []}
    p = subprocess.run(
        [sys.executable, str(SCRIPT), "--check-report", str(REPORT)],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert p.returncode == 0, p.stdout + p.stderr
    assert "OK report" in p.stdout and "m4a=blocked" in p.stdout and "m4b=pending" in p.stdout


def test_d10_budget_product_scope_within_limit():
    d10 = _report()["d10_budget"]
    assert d10["rule"]["files_max"] == 10 and d10["rule"]["lines_max"] == 500
    assert d10["baseline"] == "6bb67e6e12e7de65de013a14369559ab28db6c34"
    assert d10["baseline_available"] is True
    assert d10["files_changed"] == 10
    assert d10["lines_changed"] == 290
    assert d10["added"] == 260 and d10["deleted"] == 30
    assert d10["within_budget"] is True
    assert d10["files_changed"] <= 10 and d10["lines_changed"] <= 500
    assert len(d10["product_files"]) == 10
    assert sum(x["lines"] for x in d10["product_files"]) == d10["lines_changed"]
    paths = {x["path"] for x in d10["product_files"]}
    assert "src/生产挂载.light" in paths and "src/插件安装.light" in paths
    assert not any(p.startswith(("stdlib/", "docs/", "tests/", "scripts/")) for p in paths)
    assert d10["excluded_stdlib_sync"]["files"] == 24 and d10["excluded_stdlib_sync"]["lines"] == 7345
    assert d10["excluded_generated_manifests"]["files"] == 3
    assert d10["outside_budget_tooling_docs_tests"]["files"] == 11
    assert "超 D10 上限" in d10["methodology_note"]


def test_guard_closure_and_d12_build_blocker():
    r = _report()
    g = r["guard_closure"]
    ge, be = g["guard_entry"], g["build_entry"]
    assert ge["ok"] is True and ge["exit_code"] == 0
    assert ge["closure_light_count"] == 133
    assert ge["python_dependencies"] == [] and ge["unresolved"] == []
    assert be["ok"] is False and be["exit_code"] == 1
    assert be["closure_light_count"] == 175
    deps = {x["module"] for x in be["python_dependencies"]}
    assert deps == {"asyncio", "unicodedata"}
    assert all(x["allowed"] is False for x in be["python_dependencies"])
    refs = {(x["module"], ref["file"], ref["line"]) for x in be["python_dependencies"] for ref in x["references"]}
    assert ("unicodedata", "src/会话搜索.light", 21) in refs
    assert ("asyncio", "src/异步代理.light", 29) in refs
    assert {x["module"] for x in be["unresolved"]} == {"事件循环"}
    assert g["closure_delta"] == 42

    b = r["d12_native_build"]
    assert b["status"] == "blocked" and b["exit_code"] == 2
    assert b["error_kind"] == "python_ecosystem_import"
    assert "NativeImportError" in b["error_line"]
    assert "会话搜索" in b["error_line"] and "unicodedata" in b["error_line"]
    assert b["blocking_file"] == "会话搜索" and b["blocking_module"] == "unicodedata"
    assert b["artifact"] is None and b["artifact_sha256"] is None and b["artifact_bytes"] is None
    assert b["reused_old_artifact_hash"] is False


def test_clean_env_shim_and_m4a_blocked_honestly():
    r = _report()
    clean = r["clean_env_shim"]
    assert clean["image_kind"] == "sanitized_path_python_shim"
    assert clean["real_clean_container_or_os_verified"] is False
    assert clean["host_system_dirs_in_path"] is False
    st = clean["shim_selftest"]
    assert st["status"] == "passed" and st["exit_code"] == 97 and st["hits"] >= 1
    src = clean["source_runner_control"]
    assert src["exit_code"] == 97 and src["shim_hits"] >= 1 and src["status"] == "blocked_by_shim"
    assert "不得作为无 Python 通过证据" in src["note"]
    nat = clean["native_artifact_run"]
    assert nat["status"] == "unverified" and nat["exit_code"] is None and nat["shim_hits"] is None
    assert "不虚报 0" in nat["reason"]

    m4a = r["m4a"]
    assert m4a["status"] == "blocked" and m4a["gate_passed"] is False
    assert "未通过" in m4a["claim"] and "不伪造通过" in m4a["claim"]
    assert len(m4a["blockers"]) >= 4
    joined = "\n".join(m4a["blockers"])
    assert "unicodedata" in joined and "静态核心插件" in joined and "原生外部动态加载" in joined
    assert m4a["degraded_not_counted"] == ["command_sandbox"]

    matrix = r["capability_matrix"]
    assert list(matrix.keys()) == CAPS
    for k in CAPS:
        item = matrix[k]
        assert item["command"] and item["status"]
        if k != "command_sandbox":
            assert item["status"] == "blocked", k
            assert item["attempted"] is False
            assert item["output"].startswith("未执行")
            assert item["blocked_by"] == "d12_native_build"
    assert matrix["http_tls_local"]["native_landing"]["runtime_verified"] is False
    assert "native_leg_paths" in matrix["static_core_plugins"]["implementation_gap"]
    assert "动态模块装载" in matrix["external_dynamic_plugins"]["implementation_gap"]
    sb = matrix["command_sandbox"]
    assert sb["status"] == "degraded"
    assert sb["counted_as_normal_run"] is False and sb["excluded_from_m4_normal"] is True
    assert "沙箱统一" in sb["stub_modules"] and "进程树" in sb["stub_modules"]


def test_m4b_pending_and_2f_scope_narrowing():
    r = _report()
    m4b = r["m4b"]
    assert m4b["status"] == "pending"
    assert set(m4b["missing_environment"]) == {
        "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LIGHTHARNESS_API_KEY",
        "HARNESS_API_KEY", "DEEPSEEK_API_KEY",
    }
    assert m4b["mock_used_as_real_api"] is False and m4b["mock_not_counted_as_real_api"] is True
    assert "不用 mock 冒充真实 API" in m4b["reason"]
    assert m4b["signing_notarization"]["signing"] == "blocked"
    assert "pending" in m4b["reason"]

    s = r["scope_2f"]
    assert s["status"] == "loaded"
    assert s["full_coverage"] is False
    assert s["supported_pct"] == 89.85
    assert s["coverage_totals"]["supported"] == 354 and s["coverage_totals"]["total_items"] == 394
    assert s["m4_scope_narrowed"] is True
    assert "不得写" in s["claim"] or "不得宣称" in s["claim"]
    assert s["parse_probe"]["all_guard_parse_ok"] is True and s["parse_probe"]["guard_parsed_ok"] == 133
    assert s["compile_probe"]["compiled_count"] == 53 and s["compile_probe"]["gap_count"] == 80
    assert len(s["m4_out_of_scope_or_followup"]) >= 3
    assert any("Python" in x for x in s["m4_out_of_scope_or_followup"])

    assert len(r["unverified"]) >= 5
    assert any("真实 LLM API" in x and "pending" in x for x in r["unverified"])
    assert any("真实无 Python" in x or "干净机" in x for x in r["unverified"])
    assert r["remaining_gaps"] and r["patch_recommendations"]


def test_d8_d13_and_stage3_summary():
    r = _report()
    d8 = r["d8_d13"]
    assert d8["manifests_3g2"]["guard_manifest"]["ok"] is True
    assert d8["manifests_3g2"]["guard_manifest"]["closure_light_count"] == 132
    assert d8["manifests_3g2"]["native_leg_closure_manifest"]["closure_light_count"] == 129
    assert len(d8["manifests_3g2"]["stub_dispositions"]) == 9
    assert len(d8["manifests_3g2"]["m4_normal_run_excluded"]) >= 7
    assert d8["d8_stdlib"]["synced"] == 29
    assert d8["d8_stdlib"]["fork"] == 90
    assert d8["d8_stdlib"]["deferred"] == 12
    # 与仓内 manifest 交叉核对，避免报告漂移
    m = json.loads((ROOT / "native_stubs/3g2_manifests.json").read_text(encoding="utf-8"))
    assert d8["manifests_3g2"]["guard_manifest"]["closure_light_count"] == m["guard_manifest"]["closure_light_count"]
    assert d8["manifests_3g2"]["native_leg_closure_manifest"]["closure_light_count"] == m["native_leg_closure_manifest"]["closure_light_count"]
    d8m = json.loads((ROOT / "native_stubs/d8_stdlib_manifest.json").read_text(encoding="utf-8"))
    assert d8["d8_stdlib"]["synced"] == len(d8m["synced"])
    assert d8["d8_stdlib"]["fork"] == len(d8m["fork"])
    assert d8["d8_stdlib"]["deferred"] == len(d8m["deferred"])

    st = r["stage3_dependencies"]
    assert set(st) == {"T-1867", "T-1868", "T-1869", "T-1871", "T-1873", "T-1878"}
    assert st["T-1867"]["status"] == "landed_in_light_origin_main"
    assert st["T-1868"]["status"] == "landed_in_lightharness_main"
    assert st["T-1869"]["status"] == "landed_in_light_origin_main"
    assert st["T-1871"]["status"] == "landed_but_guard_entry_only"
    assert st["T-1873"]["status"] == "partial_source_leg_only_native_gaps"
    assert st["T-1878"]["status"] == "done_pending_lightplugin_merge"
    assert "76/77/163" in st["T-1878"]["evidence"]


def test_docs_and_checklist_updated_without_false_pass():
    adr = ADR.read_text(encoding="utf-8")
    for s in ["ADR-4E", "M4a blocked", "M4b pending", "gate_passed=false", "unicodedata",
              "asyncio", "175", "133", "89.85%", "10 文件 / 290 行", "未验证",
              "reused_old_artifact_hash=false", "counted_as_normal_run=false"]:
        assert s in adr, s
    assert "M4a 通过" not in adr and "M4a passed" not in adr
    notes = NOTES.read_text(encoding="utf-8")
    checklist = CHECKLIST.read_text(encoding="utf-8")
    for doc in (notes, checklist):
        assert "ADR-4E" in doc and "T-1879" in doc
        assert "M4a：blocked" in doc or "M4a（blocked" in doc
        assert "M4b：pending" in doc or "M4b 真实 LLM API：pending" in doc
        assert "degraded" in doc and "未验证" in doc
    for p in (SCRIPT, Path(__file__), ADR, NOTES, CHECKLIST):
        data = p.read_bytes()
        assert b"\r\n" not in data, "%s 必须 LF 行尾" % p.name


def test_validator_rejects_false_pass_and_bad_evidence():
    mod = _script_module()
    base = _report()
    assert mod.validate_report(base) == []
    # 1) 构建 blocked 却写 m4a passed
    bad = copy.deepcopy(base)
    bad["m4a"]["status"] = "passed"
    bad["m4a"]["gate_passed"] = True
    errs = mod.validate_report(bad)
    assert any("m4a 声称 passed" in e for e in errs), errs
    # 2) 构建 blocked 却写假哈希
    bad2 = copy.deepcopy(base)
    bad2["d12_native_build"]["artifact_sha256"] = "0" * 64
    errs2 = mod.validate_report(bad2)
    assert any("artifact_sha256" in e for e in errs2), errs2
    # 3) 沙箱桩写成照常运行
    bad3 = copy.deepcopy(base)
    bad3["capability_matrix"]["command_sandbox"]["counted_as_normal_run"] = True
    errs3 = mod.validate_report(bad3)
    assert any("command_sandbox" in e for e in errs3), errs3
    # 4) m4b pending 没有缺失环境说明
    bad4 = copy.deepcopy(base)
    bad4["m4b"]["missing_environment"] = []
    errs4 = mod.validate_report(bad4)
    assert any("m4b pending" in e for e in errs4), errs4
    # 5) 复用旧产物哈希声明必须为 false
    bad5 = copy.deepcopy(base)
    bad5["d12_native_build"]["reused_old_artifact_hash"] = True
    errs5 = mod.validate_report(bad5)
    assert any("复用旧产物" in e for e in errs5), errs5
