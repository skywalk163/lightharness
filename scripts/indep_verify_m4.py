#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-1879 / ADR-4E：lightharness 无 Python 真实验收（M4a / M4b）汇总脚本。

原则：
- 只汇总真实命令与真实输出；构建失败、缺少 API key、无原生产物一律如实标 blocked/pending，
  不把源码腿/Python 运行器/mock LLM 写成无 Python 或真实 API 通过。
- 只读仓库与外部 light 检出，不修改任何源码；报告写到 reports/light_indep/4e_m4_report.json。
- `--check-report` 可独立校验报告结构与证据自洽（pytest 用它做门禁）。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT_REL = "reports/light_indep/4e_m4_report.json"
SCHEMA = "light.indep.4e_m4_report/v1"
D10_BASELINE = "6bb67e6e12e7de65de013a14369559ab28db6c34"
D10_FILES_MAX = 10
D10_LINES_MAX = 500
API_KEYS = [
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LIGHTHARNESS_API_KEY",
    "HARNESS_API_KEY", "DEEPSEEK_API_KEY",
]
CAPABILITIES = [
    "agent_loop", "tool_registry", "file_read", "file_write", "file_search",
    "file_edit", "http_tls_local", "static_core_plugins",
    "external_dynamic_plugins", "session_persistence", "command_sandbox",
]


def _run(cmd, cwd=None, env=None, timeout=120):
    try:
        p = subprocess.run(
            cmd, cwd=str(cwd or REPO_ROOT), env=env, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=timeout,
        )
        return {"returncode": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
    except Exception as exc:  # noqa: BLE001
        return {"returncode": None, "stdout": "", "stderr": "%s: %s" % (type(exc).__name__, exc)}


def _cmdstr(cmd):
    return " ".join(str(x) for x in cmd)


def _tail(text, n=1200):
    text = text or ""
    return text if len(text) <= n else text[-n:]


def _git(args):
    r = _run(["git"] + args, cwd=REPO_ROOT, timeout=30)
    return r["stdout"] if r["returncode"] == 0 else ""


def collect_d10_budget():
    """D10：≤10 文件 / ≤500 行（产品源文件口径：src/*.light + native_stubs/*.light + *.txt + 运行.py）。

    按 ADR-0G：不含生成的标准库同步；生成清单/快照 JSON、文档、测试、工具脚本另列透明计数，
    不混入产品预算（如把它们计入会超预算，本报告显式披露）。
    """
    full = _git(["rev-parse", D10_BASELINE]).strip() or D10_BASELINE
    base_ok = bool(_git(["cat-file", "-t", D10_BASELINE]).strip() == "commit")
    diff_text = _git(["-c", "core.quotepath=false", "diff", "--numstat", D10_BASELINE + "..HEAD"])
    product = []
    generated = []
    stdlib = []
    tooling = []
    for line in diff_text.splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3 or parts[0] == "-":
            continue
        added, deleted, path = int(parts[0]), int(parts[1]), parts[2]
        rec = {"path": path, "added": added, "deleted": deleted, "lines": added + deleted}
        if path.startswith("stdlib/"):
            stdlib.append(rec)
        elif path.startswith("src/") or path == "运行.py" or (
            path.startswith("native_stubs/") and not path.endswith(".json")
        ):
            product.append(rec)
        elif path.startswith("native_stubs/"):
            generated.append(rec)
        else:
            tooling.append(rec)
    files = len(product)
    lines = sum(x["lines"] for x in product)
    return {
        "rule": {"files_max": D10_FILES_MAX, "lines_max": D10_LINES_MAX,
                 "source": "ADR-0G（D10 定稿），不含生成的标准库同步"},
        "baseline": full,
        "baseline_available": base_ok,
        "scope": "产品源文件：src/**.light + native_stubs/*.light + native_stubs/*.txt + 运行.py",
        "files_changed": files,
        "lines_changed": lines,
        "added": sum(x["added"] for x in product),
        "deleted": sum(x["deleted"] for x in product),
        "within_budget": files <= D10_FILES_MAX and lines <= D10_LINES_MAX,
        "product_files": product,
        "excluded_generated_manifests": {"files": len(generated), "lines": sum(x["lines"] for x in generated), "items": generated},
        "excluded_stdlib_sync": {"files": len(stdlib), "lines": sum(x["lines"] for x in stdlib),
                                 "note": "T-1871 D8 生成标准库同步，按 D10 明确排除"},
        "outside_budget_tooling_docs_tests": {"files": len(tooling), "lines": sum(x["lines"] for x in tooling), "items": tooling},
        "methodology_note": "若把文档/测试/工具脚本（tooling 项）也计入，文件数与行数会超 D10 上限；0G 预算表面向产品运行文件（含其计划的 runner/源文件），本报告按产品源文件口径判定并在风险中披露。",
    }


def resolve_light_root(explicit=None):
    cands = []
    if explicit:
        cands.append(Path(explicit))
    if os.environ.get("LIGHT_MERGE"):
        cands.append(Path(os.environ["LIGHT_MERGE"]))
    cands += [Path("/tmp/light_origin_main"), REPO_ROOT.parent / "light", Path("/Users/skywalk/dswork/light")]
    for c in cands:
        if (c / "src/llvm/compiler.py").is_file():
            text = (c / "src/llvm/compiler.py").read_text(encoding="utf-8", errors="replace")
            return str(c.resolve()), "clang_ir_compat_flags" in text
    return "", False


def run_dep_guard(light_root, entry):
    guard = Path(light_root) / "tools/ci/native_dep_guard.py" if light_root else None
    if not guard or not guard.is_file():
        return {"status": "unavailable", "reason": "未找到 light 仓 tools/ci/native_dep_guard.py（LIGHT_MERGE 未指向有效检出）"}
    cmd = [sys.executable, str(guard), "--entry", entry, "--root", light_root,
           "--extra-search", "native_stubs", "--allow", "native_stubs/native_dep_guard_allow.txt", "--json"]
    r = _run(cmd, cwd=REPO_ROOT, timeout=60)
    out = r["stdout"] or ""
    data = None
    try:
        data = json.loads(out[out.index("{"):])
    except Exception:
        data = None
    if data is None:
        return {"status": "error", "command": _cmdstr(cmd), "exit_code": r["returncode"],
                "stdout_tail": _tail(out), "stderr_tail": _tail(r["stderr"])}
    def _deps(lst):
        out_deps = []
        for x in lst or []:
            if isinstance(x, dict):
                out_deps.append({"module": x.get("module"), "allowed": x.get("allowed", False),
                                 "points": x.get("points"),
                                 "references": x.get("references", [])})
            else:
                out_deps.append(x)
        return out_deps
    return {
        "status": "passed" if data.get("ok") and r["returncode"] == 0 else "failed",
        "command": _cmdstr(cmd),
        "exit_code": r["returncode"],
        "ok": bool(data.get("ok")),
        "closure_light_count": data.get("closure_light_count"),
        "python_dependencies": _deps(data.get("python_dependencies")),
        "unresolved": _deps(data.get("unresolved")),
    }


def run_dep_guard_both(light_root):
    guard_entry = run_dep_guard(light_root, "src/总入口.light")
    build_entry = run_dep_guard(light_root, "examples/运行Web服务器.light")
    delta = None
    if isinstance(guard_entry.get("closure_light_count"), int) and isinstance(build_entry.get("closure_light_count"), int):
        delta = build_entry["closure_light_count"] - guard_entry["closure_light_count"]
    return {
        "light_root": light_root,
        "guard_entry": guard_entry,
        "build_entry": build_entry,
        "closure_delta": delta,
        "finding": "T-1871 守卫只测 src/总入口.light；D12 构建入口 examples/运行Web服务器.light 闭包更大，新增 Python 生态依赖 asyncio / unicodedata（web服务器→异步代理/会话搜索），另有未解析模块事件循环。",
    }


def attempt_native_build(light_root, compat_flag, skip=False):
    if skip:
        return {"status": "not_run", "reason": "--skip-build", "artifact": None, "artifact_sha256": None,
                "reused_old_artifact_hash": False}
    if not light_root:
        return {"status": "blocked", "reason": "未找到含 clang_ir_compat_flags 的 light 检出（LIGHT_MERGE 未设置）",
                "artifact": None, "artifact_sha256": None, "reused_old_artifact_hash": False}
    if not compat_flag:
        return {"status": "blocked", "reason": "light 编译器缺少 T-1243 clang_ir_compat_flags",
                "artifact": None, "artifact_sha256": None, "reused_old_artifact_hash": False}
    out_dir = Path(tempfile.mkdtemp(prefix="lh_m4_build_"))
    env = os.environ.copy()
    env["LIGHT_MERGE"] = light_root
    env.setdefault("LIGHT_CLANG", shutil.which("clang") or "/usr/bin/clang")
    cmd = [sys.executable, "scripts/build_native_release.py", "--build", "--out-dir", str(out_dir), "--json"]
    r = _run(cmd, cwd=REPO_ROOT, env=env, timeout=180)
    stdout, stderr = r["stdout"] or "", r["stderr"] or ""
    manifest = None
    try:
        manifest = json.loads(stdout) if stdout.strip().startswith("{") else None
    except Exception:
        manifest = None
    if r["returncode"] == 0 and manifest and manifest.get("ok"):
        art = manifest.get("artifact") or {}
        artifact_path = art.get("absolute_path") or manifest.get("artifact_path")
        return {
            "status": "passed",
            "command": _cmdstr(cmd),
            "exit_code": r["returncode"],
            "artifact": manifest.get("artifact_file") or art.get("path"),
            "artifact_path": artifact_path,
            "artifact_bytes": manifest.get("artifact_bytes"),
            "artifact_sha256": manifest.get("artifact_sha256"),
            "built_at": manifest.get("built_at"),
            "entry": manifest.get("entry"),
            "platform": manifest.get("platform"),
            "clang_version": manifest.get("clang_version"),
            "reused_old_artifact_hash": False,
            "out_dir": str(out_dir),
            "error": "",
        }
    err_text = (stderr + "\n" + stdout).strip()
    first_line = next((ln.strip() for ln in err_text.splitlines() if ln.strip()), "")
    err_line = next((ln.strip() for ln in err_text.splitlines() if "NativeImportError" in ln or "NotImplementedError" in ln or "错误:" in ln), first_line)
    m_mod = re.search(r"'([^']+)'\s+导入了[^\n]*?'([^']+)'", err_line)
    blocking_file, blocking_module = (m_mod.group(1), m_mod.group(2)) if m_mod else (None, None)
    return {
        "status": "blocked",
        "command": _cmdstr(cmd),
        "exit_code": r["returncode"],
        "light_root": light_root,
        "artifact": None,
        "artifact_sha256": None,
        "artifact_bytes": None,
        "reused_old_artifact_hash": False,
        "error_kind": ("python_ecosystem_import" if "NativeImportError" in err_line else
                       "compiler_closure_gap" if "NotImplementedError" in err_line else "build_error"),
        "error_line": err_line[:600],
        "blocking_file": blocking_file,
        "blocking_module": blocking_module,
        "stderr_tail": _tail(err_text),
        "reason": "D12 过渡发布链在构建机重建原生产物失败；未产出新产物，不复用旧产物哈希。",
    }


def check_clean_env(artifact_path=None):
    """客户干净模拟：PATH 仅 shims(python/python3/py 命中即退出 97 并记录) + 最小工具目录。"""
    tmp = Path(tempfile.mkdtemp(prefix="lh_m4_clean_"))
    shim_dir = tmp / "shims"
    clean_bin = tmp / "clean-bin"
    shim_dir.mkdir()
    clean_bin.mkdir()
    log = tmp / "shim_hits.log"
    log.write_text("", encoding="utf-8")
    shim_names = ["python", "python3", "py"]
    for name in shim_names:
        p = shim_dir / name
        p.write_text('#!/bin/sh\necho "$0 $*" >> "$SHIM_LOG"\nexit 97\n', encoding="utf-8")
        p.chmod(0o755)
    tools = ["sh", "env", "cat", "printf", "echo", "ls", "pwd", "mkdir", "rm", "cp", "mv",
             "true", "false", "uname", "date", "dirname", "basename"]
    linked, missing = [], []
    for t in tools:
        src = shutil.which(t)
        if not src:
            missing.append(t)
            continue
        dst = clean_bin / t
        try:
            dst.symlink_to(src)
            linked.append(t)
        except OSError:
            missing.append(t)
    env = {"PATH": str(shim_dir) + os.pathsep + str(clean_bin),
           "HOME": str(tmp), "TMPDIR": str(tmp), "SHIM_LOG": str(log),
           "LANG": "C", "LC_ALL": "C"}
    def hits():
        return len([ln for ln in log.read_text(encoding="utf-8").splitlines() if ln.strip()])
    # 1) 反跑：任何 Python 依赖必须失败并留痕
    h0 = hits()
    anti = _run(["python3", "-c", "print(1)"], cwd=REPO_ROOT, env=env, timeout=20)
    anti_hits = hits() - h0
    # 2) 源码腿控制（非无 Python 证据，证明运行.py 被 shim 挡住）
    h1 = hits()
    src_cmd = ["python3", "运行.py", "examples/运行Web服务器.light", "--", "--cli", "--help"]
    src_run = _run(src_cmd, cwd=REPO_ROOT, env=env, timeout=30)
    src_hits = hits() - h1
    result = {
        "image_kind": "sanitized_path_python_shim",
        "real_clean_container_or_os_verified": False,
        "shim_dir": str(shim_dir),
        "clean_bin": str(clean_bin),
        "shim_names": shim_names,
        "clean_tools_linked": linked,
        "clean_tools_missing": missing,
        "host_system_dirs_in_path": False,
        "shim_selftest": {
            "command": "python3 -c print(1)",
            "expected_exit_code": 97,
            "exit_code": anti["returncode"],
            "hits": anti_hits,
            "status": "passed" if anti["returncode"] == 97 and anti_hits >= 1 else "failed",
        },
        "source_runner_control": {
            "command": _cmdstr(src_cmd),
            "exit_code": src_run["returncode"],
            "shim_hits": src_hits,
            "status": "blocked_by_shim" if src_run["returncode"] == 97 and src_hits >= 1 else "unexpected",
            "note": "运行.py 是 Python 过渡适配层，按 ADR-0G 不得作为无 Python 通过证据",
        },
        "native_artifact_run": None,
        "tmp_dir": str(tmp),
    }
    if artifact_path and Path(artifact_path).is_file():
        h2 = hits()
        nat = _run([str(artifact_path), "--cli", "--help"], cwd=REPO_ROOT, env=env, timeout=30)
        nat_hits = hits() - h2
        result["native_artifact_run"] = {
            "command": "%s --cli --help" % Path(artifact_path).name,
            "exit_code": nat["returncode"],
            "shim_hits": nat_hits,
            "stdout_tail": _tail(nat["stdout"], 800),
            "stderr_tail": _tail(nat["stderr"], 800),
            "status": "passed" if nat["returncode"] == 0 and nat_hits == 0 else "failed",
        }
    else:
        result["native_artifact_run"] = {
            "status": "unverified", "exit_code": None, "shim_hits": None,
            "reason": "D12 原生构建阻断，无新原生产物可运行；shim 零命中数不适用，不虚报 0。",
        }
    return result


def collect_scope_2f(light_root):
    p = Path(light_root) / "reports/light_indep/2f_closure_report.json" if light_root else None
    if not p or not p.is_file():
        return {"status": "unavailable", "reason": "未找到 2F 报告（LIGHT_MERGE 未指向含 reports 的 light 检出）"}
    d = json.loads(p.read_text(encoding="utf-8"))
    cov = d.get("coverage_summary", {})
    totals = cov.get("totals", {})
    narrowing = d.get("m4_scope_narrowing", {})
    return {
        "status": "loaded",
        "source": "light:" + str(p),
        "schema": d.get("schema"),
        "task": d.get("task"),
        "coverage_totals": totals,
        "supported_pct": totals.get("supported_pct"),
        "full_coverage": d.get("full_coverage"),
        "claim": d.get("claim"),
        "m4_scope_narrowed": bool(narrowing.get("narrowed")),
        "reason": narrowing.get("reason"),
        "m4_in_scope": narrowing.get("m4_in_scope", []),
        "m4_out_of_scope_or_followup": narrowing.get("m4_out_of_scope_or_followup", []),
        "parse_probe": {k: d.get("parse_probe", {}).get(k) for k in ("all_guard_parse_ok", "guard_files_total", "guard_parsed_ok", "guard_parse_failed")},
        "compile_probe": {k: d.get("compile_probe", {}).get(k) for k in ("guard_files_total", "compiled_count", "gap_count", "compiled_pct")},
    }


def collect_d8_d13():
    m_path = REPO_ROOT / "native_stubs/3g2_manifests.json"
    d_path = REPO_ROOT / "native_stubs/d8_stdlib_manifest.json"
    out = {}
    if m_path.is_file():
        m = json.loads(m_path.read_text(encoding="utf-8"))
        out["manifests_3g2"] = {
            "guard_manifest": {k: m["guard_manifest"].get(k) for k in ("ok", "closure_light_count", "python_dependencies", "unresolved")},
            "native_leg_closure_manifest": {k: m["native_leg_closure_manifest"].get(k) for k in ("closure_light_count", "python_dependencies", "unresolved")},
            "stub_dispositions": m.get("stub_dispositions", []),
            "m4_normal_run_excluded": m.get("m4_normal_run_excluded", []),
        }
    if d_path.is_file():
        d = json.loads(d_path.read_text(encoding="utf-8"))
        out["d8_stdlib"] = {
            "canonical_ref": d.get("canonical_ref"),
            "summary": d.get("summary"),
            "synced": len(d.get("synced", {})),
            "fork": len(d.get("fork", {})),
            "deferred": len(d.get("deferred", {})),
        }
    return out


def collect_stage3(light_root):
    tls_landed = False
    tls_backend = None
    tls_report = None
    if light_root:
        p = Path(light_root) / "reports/light_indep/3c2_tls_report.json"
        if p.is_file():
            try:
                t = json.loads(p.read_text(encoding="utf-8"))
                tls_report = {"schema": t.get("schema"), "backend": t.get("backend"), "platform": t.get("platform")}
                backend = t.get("backend") or {}
                tls_backend = backend.get("posix") if isinstance(backend, dict) else None
                tls_landed = bool(tls_backend)
            except Exception:
                pass
    t1878_commit = _run(["git", "-C", "/Users/skywalk/.hive/wt/doubao-mac/T-1878", "rev-parse", "--short", "HEAD"], timeout=10)
    return {
        "T-1867": {"item": "ADR-3C2a POSIX mbedTLS 生产 TLS 接线", "status": "landed_in_light_origin_main" if tls_landed else "not_verified",
                   "evidence": tls_report or "未找到 3c2_tls_report.json"},
        "T-1868": {"item": "ADR-3C2b lightharness TLS 门面原生适配与健康字段", "status": "landed_in_lightharness_main",
                   "evidence": "docs/独立化/ADR-3C2b-lightharness-TLS门面.md + tests/test_light_indep_3c2b.py"},
        "T-1869": {"item": "ADR-3F L4 显式开关", "status": "landed_in_light_origin_main",
                   "evidence": "lightharness/lightplugin 源码 0 处 L4 块（0C 口径）；原生腿不静默回退 Python"},
        "T-1871": {"item": "ADR-3G2 依赖清零 + D8/D13 标准库与 native_stubs 同步", "status": "landed_but_guard_entry_only",
                   "evidence": "src/总入口.light guard 133/133 ok；D12 构建入口 examples/运行Web服务器.light 闭包 175 暴露 asyncio/unicodedata，见 guard_closure"},
        "T-1873": {"item": "ADR-3H 动态加载分层", "status": "partial_source_leg_only_native_gaps",
                   "evidence": "源码腿静态核心插件/外部动态插件通过；原生静态插件接线缺失、原生动态加载未实现（ADR-3H §4）"},
        "T-1878": {"item": "ADR-4D lightplugin 回归 76/77/163 + Python 运行桥分类", "status": "done_pending_lightplugin_merge",
                   "evidence": "lightplugin task/T-1878 已完成 76/77/163 口径冻结" +
                               ("（commit " + t1878_commit["stdout"].strip() + "）" if t1878_commit["stdout"].strip() else "（已 hive submit，待 lightplugin 主线合入）") +
                               "；运行桥兼容 3 插件/8 工具不计入无 Python 通过，纯光明候选 74 条/155 工具"},
    }


def collect_m4b():
    present = {k: bool(os.environ.get(k)) for k in API_KEYS}
    env_file = REPO_ROOT / ".env"
    missing = [k for k, v in present.items() if not v]
    if env_file.is_file():
        content = env_file.read_text(encoding="utf-8", errors="replace")
        for k in list(missing):
            if re.search(r"^\s*%s\s*=\s*\S+" % re.escape(k), content, re.M):
                missing.remove(k)
    if missing:
        return {
            "status": "pending",
            "api_keys_present": present,
            "dotenv_present": env_file.is_file(),
            "missing_environment": missing,
            "reason": "当前环境未设置任何真实 LLM API key（且无有效 .env）：缺 " + ", ".join(missing) + "；按 M4b 环境门禁显式 pending，不用 mock 冒充真实 API 验收。",
            "mock_used_as_real_api": False,
            "mock_not_counted_as_real_api": True,
            "signing_notarization": {"signing": "blocked", "notarization": "blocked",
                                     "note": "签名/公证凭据缺失属发布治理项单列，不阻断 M4b pending 判定"},
        }
    return {
        "status": "not_run_keys_present",
        "api_keys_present": present,
        "missing_environment": [],
        "reason": "检测到 API key 环境，但本卡脚本不自动发起计费真实请求；需维护者执行并在报告补真实证据后才可写 passed。",
        "mock_used_as_real_api": False,
        "mock_not_counted_as_real_api": True,
    }


def build_capability_matrix(build, clean):
    blocked_reason = "D12 原生构建阻断（%s），无新原生产物" % (build.get("error_line") or build.get("reason") or "未构建")
    def cap(name, command, extra=None):
        d = {"command": command, "attempted": False, "status": "blocked",
             "output": "未执行：%s" % blocked_reason, "blocked_by": "d12_native_build"}
        if extra:
            d.update(extra)
        return d
    native = "./lightharness-%s" % (build.get("platform") or platform.system().lower() + "-" + ("arm64" if platform.machine() == "arm64" else "x64"))
    matrix = {
        "agent_loop": cap("agent_loop", "%s --cli --help（agent-loop 本地 mock 路径）" % native,
                          {"note": "源码腿 agent-loop 不作为无 Python 证据；原生构建未产出"}),
        "tool_registry": cap("tool_registry", "%s --cli --help（工具注册表挂载+冲突检查）" % native),
        "file_read": cap("file_read", "%s --cli（读取临时工作区文件）" % native),
        "file_write": cap("file_write", "%s --cli（写入临时工作区文件）" % native),
        "file_search": cap("file_search", "%s --cli（搜索临时工作区文件）" % native),
        "file_edit": cap("file_edit", "%s --cli（编辑临时工作区文件）" % native),
        "http_tls_local": cap("http_tls_local", "%s（本地 mock + 本地 TLS 端点）" % native,
                              {"native_landing": {"T-1867": "POSIX mbedTLS 接线已合入 light origin/main",
                                                  "T-1868": "TLS健康字段/门面已合入 lightharness", "runtime_verified": False}}),
        "static_core_plugins": cap("static_core_plugins", "%s --cli（静态核心插件挂载）" % native,
                                   {"implementation_gap": "ADR-3H §4：scripts/build_native_release.py 的 native_leg_paths 未包含 lightplugin 插件源码目录，原生产物静态核心插件尚未接线"}),
        "external_dynamic_plugins": cap("external_dynamic_plugins", "%s --cli（外部 .light 动态插件 fixture）" % native,
                                        {"implementation_gap": "ADR-3H §2/§4：原生腿未实现动态模块装载/符号解析桥，仅有能力声明与可读错误；源码腿正例不计入无 Python"}),
        "session_persistence": cap("session_persistence", "%s --cli（会话落盘 sessions/_index.json + jsonl）" % native),
        "command_sandbox": {
            "command": "命令执行类沙箱回归（native_stubs fail-closed 桩）",
            "attempted": False,
            "status": "degraded",
            "output": "显式登记为 degraded 桩：沙箱统一/探测/进程树等 native_stubs 不提供真实原生沙箱执行，不计入照常运行",
            "counted_as_normal_run": False,
            "excluded_from_m4_normal": True,
            "stub_modules": ["沙箱统一", "沙箱探测", "沙箱_bwrap", "沙箱_freebsd", "沙箱_seatbelt", "沙箱_windows", "进程树"],
            "blocked_by": "2f_scope_narrowing_D13",
        },
    }
    return matrix


def build_report(light_root_arg=None, skip_build=False):
    light_root, compat = resolve_light_root(light_root_arg)
    d10 = collect_d10_budget()
    guard = run_dep_guard_both(light_root)
    build = attempt_native_build(light_root, compat, skip=skip_build)
    artifact_path = build.get("artifact_path") if build.get("status") == "passed" else None
    clean = check_clean_env(artifact_path)
    scope = collect_scope_2f(light_root)
    d8d13 = collect_d8_d13()
    stage3 = collect_stage3(light_root)
    m4b = collect_m4b()
    matrix = build_capability_matrix(build, clean)
    blockers = []
    if build.get("status") != "passed":
        blockers.append("D12 原生构建未产出新产物：" + (build.get("error_line") or build.get("reason") or "unknown"))
    if guard.get("build_entry", {}).get("status") == "failed":
        blockers.append("构建入口依赖守卫失败：examples/运行Web服务器.light 闭包 %s 个，Python 依赖 asyncio/unicodedata，未解析 事件循环" % guard["build_entry"].get("closure_light_count"))
    if matrix["static_core_plugins"].get("status") != "passed":
        blockers.append("静态核心插件未接入原生构建（ADR-3H）")
    if matrix["external_dynamic_plugins"].get("status") != "passed":
        blockers.append("原生外部动态加载未实现（ADR-3H）")
    blockers.append("命令执行沙箱为 degraded 桩，显式不算照常运行")
    m4a_passed = build.get("status") == "passed" and all(
        matrix[k].get("status") == "passed" for k in CAPABILITIES if k != "command_sandbox"
    )
    report = {
        "schema": SCHEMA,
        "task": "T-1879",
        "adr": "ADR-4E",
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "repo": "lightharness",
        "commit": _git(["rev-parse", "HEAD"]).strip(),
        "branch": _git(["rev-parse", "--abbrev-ref", "HEAD"]).strip(),
        "platform": {"system": platform.system(), "machine": platform.machine(), "release": platform.release()},
        "python_version": platform.python_version(),
        "light_root": light_root,
        "light_compiler_compat_flag": compat,
        "d10_budget": d10,
        "guard_closure": guard,
        "d12_native_build": build,
        "clean_env_shim": clean,
        "capability_matrix": matrix,
        "m4a": {
            "status": "passed" if m4a_passed else "blocked",
            "gate_passed": bool(m4a_passed),
            "claim": "未通过：D12 原生构建阻断且静态核心插件/原生动态加载/沙箱存在明确缺口，按 2F 收窄如实记录，不伪造通过" if not m4a_passed else "通过（需逐项证据核验）",
            "blockers": blockers,
            "required_capabilities": CAPABILITIES,
            "degraded_not_counted": ["command_sandbox"],
        },
        "m4b": m4b,
        "scope_2f": scope,
        "d8_d13": d8d13,
        "stage3_dependencies": stage3,
        "unverified": [
            "客户干净机（真实无 Python/无 clang 容器或独立机）运行 lightharness 原生产物：未验证（无新产物）",
            "原生产物 agent-loop/工具注册/文件读写搜索编辑/HTTP/TLS/会话持久化/静态核心插件/外部动态插件冒烟：blocked 未执行",
            "真实 LLM API 验收：pending（缺 API key 环境）",
            "签名/公证：blocked（凭据缺失，发布治理项）",
            "linux-x64 / windows-x64 / darwin-arm64 原生产物：未验证（仅构建机 darwin-x64 尝试且失败）",
        ],
        "remaining_gaps": [
            "build_native_release.py 入口 examples/运行Web服务器.light 闭包含 Python 生态依赖 unicodedata（src/会话搜索.light:21）与 asyncio（src/异步代理.light:29），且 unresolved 事件循环（src/重试.light:26）；D12 原生编译被 NativeImportError 阻断。",
            "2F 覆盖率 354/394=89.85%，full_coverage=false；guard 闭包 133 可 parse 但单独 IR 可编仅 53/133；M4 范围按 ADR-2F 显式收窄。",
            "ADR-3H 遗留：build_native_release.py native_leg_paths 未包含 lightplugin 插件源码，原生产物静态核心插件未接线；原生腿外部动态 .light 加载未实现。",
            "命令执行沙箱仍为 native_stubs fail-closed degraded 桩（沙箱统一/探测/进程树），不计入照常运行。",
            "D10 预算按产品源文件口径 %d 文件/%d 行在限内；若将工具脚本/测试/文档也计入会超 10 文件/500 行（见 d10_budget）。" % (d10.get("files_changed", 0), d10.get("lines_changed", 0)),
            "T-1878 lightplugin 回归在 task/T-1878 已完成但验证时尚未合入 lightplugin main（lightplugin 主线尚未合并）。",
        ],
        "patch_recommendations": [
            "为 unicodedata 提供纯光明原生门面（normalize/category 最小实现或改用原生字符串归一化），并让 异步代理 不再直接导入 asyncio（改用 lightharness 纯光明事件循环/协程适配），再重跑 D12 构建。",
            "修复编译器闭包缺口（事件循环/时区偏移等 2F 缺口），确保构建入口 examples/运行Web服务器.light 全闭包可编译。",
            "按 ADR-3H §5，把 lightplugin 插件源码或静态注册模块加入 build_native_release.py 的 native_leg_paths，并用 scripts/gen_static_plugin_mount.py --check 防漂移。",
            "提供原生动态插件装载桥（dlopen/符号解析或随包私有编译服务）后再验外部动态插件；沙箱需真实原生实现后才能从 degraded 移出。",
            "具备 API key 环境时补做 M4b 真实 LLM API 冒烟（脱敏记录），不可用 mock 结果替代。",
        ],
    }
    return report


def validate_report(report):
    errors = []
    req = ["schema", "task", "adr", "generated_at", "repo", "commit", "platform", "python_version",
           "d10_budget", "guard_closure", "d12_native_build", "clean_env_shim", "capability_matrix",
           "m4a", "m4b", "scope_2f", "d8_d13", "stage3_dependencies", "unverified", "remaining_gaps"]
    for k in req:
        if k not in report:
            errors.append("缺少字段 %s" % k)
    if report.get("schema") != SCHEMA:
        errors.append("schema 不匹配")
    if report.get("task") != "T-1879" or report.get("adr") != "ADR-4E":
        errors.append("task/adr 不匹配")
    d10 = report.get("d10_budget", {})
    expect_within = (d10.get("files_changed", 999) <= D10_FILES_MAX and d10.get("lines_changed", 999) <= D10_LINES_MAX)
    if d10.get("within_budget") != expect_within:
        errors.append("d10_budget within_budget 与计数矛盾")
    if d10.get("excluded_stdlib_sync", {}).get("files", 0) <= 0:
        errors.append("d10_budget 未披露排除的标准库同步")
    m4a = report.get("m4a", {})
    build = report.get("d12_native_build", {})
    if m4a.get("status") == "passed":
        if build.get("status") != "passed" or not build.get("artifact_sha256"):
            errors.append("m4a 声称 passed 但 D12 构建未产生产物/哈希")
        if not report.get("clean_env_shim", {}).get("native_artifact_run", {}).get("status") == "passed":
            errors.append("m4a 声称 passed 但无 Python 干净环境原生冒烟未通过")
    else:
        if m4a.get("gate_passed") is not False:
            errors.append("m4a 未通过但 gate_passed 非 false")
        if not m4a.get("blockers"):
            errors.append("m4a 未通过但 blockers 为空")
    if build.get("reused_old_artifact_hash") is not False:
        errors.append("必须声明未复用旧产物哈希")
    if build.get("status") != "passed" and build.get("artifact_sha256") is not None:
        errors.append("构建 blocked 却写了 artifact_sha256")
    clean = report.get("clean_env_shim", {})
    if clean.get("shim_selftest", {}).get("status") != "passed" or clean.get("shim_selftest", {}).get("exit_code") != 97:
        errors.append("无 Python shim 反跑自检未通过")
    src_ctrl = clean.get("source_runner_control", {})
    if src_ctrl.get("exit_code") != 97 or src_ctrl.get("shim_hits", 0) < 1:
        errors.append("运行.py 源码腿未被 shim 拦截，口径异常")
    matrix = report.get("capability_matrix", {})
    for k in CAPABILITIES:
        if k not in matrix:
            errors.append("capability_matrix 缺少 %s" % k)
            continue
        item = matrix[k]
        if not item.get("command") or not item.get("status"):
            errors.append("capability %s 缺 command/status" % k)
        if item.get("status") == "passed" and (build.get("status") != "passed" or not item.get("output") or item.get("output", "").startswith("未执行")):
            errors.append("capability %s 在构建阻断时不应写 passed" % k)
    sandbox = matrix.get("command_sandbox", {})
    if sandbox.get("status") != "degraded" or sandbox.get("counted_as_normal_run") is not False:
        errors.append("command_sandbox 必须显式 degraded 且不计照常运行")
    m4b = report.get("m4b", {})
    if m4b.get("status") == "pending":
        if not m4b.get("missing_environment"):
            errors.append("m4b pending 但缺失环境说明为空")
        if m4b.get("mock_not_counted_as_real_api") is not True:
            errors.append("m4b 未声明 mock 不冒充真实 API")
    elif m4b.get("status") == "passed":
        if not m4b.get("evidence"):
            errors.append("m4b passed 但缺真实证据")
    guard = report.get("guard_closure", {})
    if guard.get("guard_entry", {}).get("ok") is not True:
        errors.append("总入口 guard 闭包未通过")
    be = guard.get("build_entry", {})
    if be.get("ok") is False:
        # 构建入口有缺口时，M4a 不得写 passed
        if m4a.get("status") == "passed":
            errors.append("构建入口依赖守卫失败但 m4a passed")
    scope = report.get("scope_2f", {})
    if scope.get("status") == "loaded" and scope.get("full_coverage") is False and not scope.get("m4_scope_narrowed"):
        errors.append("2F 覆盖不足但未声明收窄")
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description="ADR-4E lightharness 无 Python 验收（M4a/M4b）")
    ap.add_argument("--light-root", default=None, help="light 检出根（含 src/llvm/compiler.py）")
    ap.add_argument("--report", default=str(REPO_ROOT / REPORT_REL), help="报告输出路径")
    ap.add_argument("--skip-build", action="store_true", help="跳过 D12 原生构建（仍记录 blocked/not_run，不伪造）")
    ap.add_argument("--check-report", metavar="PATH", default=None, help="只校验已有报告结构与自洽，不重跑构建")
    ap.add_argument("--json", action="store_true", help="stdout 打印完整报告 JSON")
    args = ap.parse_args(argv)
    if args.check_report:
        p = Path(args.check_report)
        if not p.is_file():
            print("ERROR: 报告不存在: %s" % p, file=sys.stderr)
            return 1
        try:
            report = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print("ERROR: 报告不是合法 JSON: %s" % exc, file=sys.stderr)
            return 1
        errors = validate_report(report)
        if errors:
            for e in errors:
                print("ERROR: " + e, file=sys.stderr)
            return 1
        print("OK report %s: m4a=%s m4b=%s d10=%s/%s within=%s" % (
            p, report["m4a"]["status"], report["m4b"]["status"],
            report["d10_budget"]["files_changed"], report["d10_budget"]["lines_changed"],
            report["d10_budget"]["within_budget"]))
        return 0
    report = build_report(args.light_root, skip_build=args.skip_build)
    errors = validate_report(report)
    report["self_validation"] = {"ok": not errors, "errors": errors}
    out_path = Path(args.report)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("报告已写入 %s" % out_path)
        print("M4a=%s（gate_passed=%s） M4b=%s D12=%s D10=%d 文件/%d 行 within=%s" % (
            report["m4a"]["status"], report["m4a"]["gate_passed"], report["m4b"]["status"],
            report["d12_native_build"]["status"], report["d10_budget"]["files_changed"],
            report["d10_budget"]["lines_changed"], report["d10_budget"]["within_budget"]))
        if errors:
            print("WARN validation: " + "; ".join(errors), file=sys.stderr)
    return 0 if not errors else 2


if __name__ == "__main__":
    sys.exit(main())
