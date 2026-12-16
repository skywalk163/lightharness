# -*- coding: utf-8 -*-
"""Phase 0b：入口传递闭包差集、错误根因归类、能力缺口与量化复议判定。

从 `src/总入口.light` 与 web 服务器入口 `examples/运行Web服务器.light` 沿
`导入` / `从…导入` 计算传递闭包；对闭包内每个模块分类：

  * 已原生可编     —— 无直接 Python 生态导入（或在 0a 可编桶 / 复用同名门面）；
  * 必须纯光明化   —— 有直接 Python 生态导入且不属于 D3 预设降级；
  * 需降级桩替入   —— 批0 / 批D 模块（按 D3 预设降级，接口同形纯光明桩）。

同时：
  * 对 0a「其它错误」桶按根因归类（语句层 / 类型层 / 同名段冲突 / 搜索路径 / 其它）；
  * 盘点缺失门面模块与 0a 暴露的 builtin/runtime 符号缺口；
  * 执行已拍板的量化复议判定：
        闭包内必须纯光明化模块 > 70 个，或其它错误桶中语句/类型类失败 > 30 处
      → 触发复议；否则给出重新估算点。

复用 `llvm_stdlib_readiness.py` 的导入读取、Python 生态判定与依赖扫描。
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import re
import sys

_CI_DIR = os.path.dirname(os.path.abspath(__file__))
if _CI_DIR not in sys.path:
    sys.path.insert(0, _CI_DIR)

import llvm_stdlib_readiness as readiness  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(_CI_DIR))

# D3 预设：批0 闭包解耦降级桩 / 批D 硬骨头边界验证（均标「降级」）
BATCH0_MODULES = {
    "沙箱统一", "沙箱探测", "进程树", "沙箱_bwrap",
    "沙箱_freebsd", "沙箱_seatbelt", "沙箱_windows",
}
BATCHD_MODULES = {"伪终端", "终端", "e2b客户端", "代码运行时"}
BATCH_B_MODULES = {
    "选择器", "事件循环", "流式", "HTTP服务端", "并发", "重试",
    "中止", "异步代理", "异步子进程", "异步PTY",
}
BATCH_C_MODULES = {"大模型客户端", "真实HTTP客户端", "核心工具"}

# 已知 light-merge/stdlib 同名门面（0a 门面对照表实测）
KNOWN_FACADES = {
    "os", "sys", "time", "re", "socket", "selectors", "errno",
    "inspect", "JSON", "Base64", "HTTP",
}

THRESHOLD_MUST_PURE = 70
THRESHOLD_STMT_TYPE_ERRORS = 30
WEB_ENTRY = "examples/运行Web服务器.light"
MAIN_ENTRY = "总入口"


def light_merge_stdlib(root=None):
    root = root or REPO_ROOT
    for lm in readiness._candidate_light_merges():
        cand = os.path.join(lm, "stdlib")
        if os.path.isdir(cand):
            return cand
    return ""


def available_facades(root=None):
    """实际存在的 light-merge/stdlib 同名门面集合（.light 文件）。"""
    d = light_merge_stdlib(root)
    found = set()
    if d and os.path.isdir(d):
        for fn in os.listdir(d):
            if fn.endswith(".light"):
                found.add(fn[:-6])
    return found


def batch_for(module_name):
    """处置批次建议（批0 / 批A / 批B / 批C / 批D）。"""
    if module_name in BATCH0_MODULES:
        return "批0"
    if module_name in BATCHD_MODULES:
        return "批D"
    if module_name in BATCH_B_MODULES:
        return "批B"
    if module_name in BATCH_C_MODULES:
        return "批C"
    return "批A"


def _parse_entry_imports(rel_path):
    path = os.path.join(REPO_ROOT, rel_path)
    return readiness.read_imports(path)


def compute_closure(root=None, dirs=("src", "stdlib")):
    """计算两个入口的传递闭包差集。

    返回: {
      "entries": {name: {"path":..., "closure": [...], "counts": {...}}},
      "union": {... nodes ...},
      "unresolved": [...],
      "external_python": [...],
    }
    节点 key：项目内模块用 `src/名字` 或 `stdlib/名字`；外部复用门面用 `facade/名字`。
    """
    root = os.path.abspath(root or REPO_ROOT)
    modules = readiness.scan_project_modules(root, dirs=dirs)
    facades = available_facades(root)

    def resolve(name):
        if name in modules:
            m = modules[name]
            return "%s/%s" % (m["dir"], name), "in_project", m
        if name in facades:
            return "facade/%s" % name, "facade", None
        return None, None, None

    def run_entry(entry_label, entry_imports):
        seen = {}
        unresolved = set()
        ext_py = set()
        queue = []
        for name in entry_imports:
            key, kind, info = resolve(name)
            if key:
                queue.append((key, kind, info))
            elif readiness.is_python_ecosystem(name):
                ext_py.add(name)
            else:
                unresolved.add(name)
        while queue:
            key, kind, info = queue.pop(0)
            if key in seen:
                continue
            node = {"key": key, "kind": kind, "name": key.split("/", 1)[1]}
            if kind == "in_project":
                node.update({
                    "dir": info["dir"],
                    "rel_path": info["rel_path"],
                    "imports": list(info["imports"]),
                })
                imps = info["imports"]
            else:
                node.update({"dir": "light-merge/stdlib", "rel_path": "light-merge/stdlib/%s.light" % node["name"], "imports": []})
                imps = []
            seen[key] = node
            for name in imps:
                k2, kind2, info2 = resolve(name)
                if k2:
                    if k2 not in seen:
                        queue.append((k2, kind2, info2))
                elif readiness.is_python_ecosystem(name):
                    ext_py.add(name)
                else:
                    unresolved.add(name)
        return {
            "entry": entry_label,
            "path": entry_label,
            "modules": [seen[k] for k in sorted(seen)],
            "counts": {
                "total": len(seen),
                "in_project": sum(1 for n in seen.values() if n["kind"] == "in_project"),
                "src": sum(1 for n in seen.values() if n.get("dir") == "src"),
                "stdlib": sum(1 for n in seen.values() if n.get("dir") == "stdlib"),
                "facade": sum(1 for n in seen.values() if n["kind"] == "facade"),
            },
            "external_python": sorted(ext_py),
            "unresolved": sorted(unresolved),
            "_nodes": seen,
        }

    main = run_entry(MAIN_ENTRY, _parse_entry_imports("src/总入口.light"))
    web = run_entry(WEB_ENTRY, _parse_entry_imports(WEB_ENTRY))
    union = {}
    for part in (main, web):
        for k, v in part["_nodes"].items():
            union[k] = v
    return {
        "entries": {"总入口": main, "运行Web服务器": web},
        "union_nodes": union,
        "facades": sorted(facades),
    }


def classify_closure(node, ready_by_module=None, facades=None):
    """为闭包内一个节点产出分类/批次/依据。"""
    ready_by_module = ready_by_module or {}
    facades = facades if facades is not None else set()
    name = node["name"]
    imports = node.get("imports") or []
    py_imports = [i for i in imports if readiness.is_python_ecosystem(i)]
    families = []
    for i in py_imports:
        fam = readiness.dependency_family(i)
        if fam and fam not in families:
            families.append(fam)
    if node["kind"] == "facade":
        return {
            "key": node["key"],
            "name": name,
            "rel_path": node["rel_path"],
            "kind": node["kind"],
            "category": "已原生可编",
            "batch": "已有门面（复用）",
            "basis": "复用 light-merge/stdlib 纯光明同名门面",
            "python_imports": [],
            "families": [],
            "facade_available": [name] if name in facades else [],
            "facade_missing": [],
        }
    batch = batch_for(name)
    facade_available = [i for i in py_imports if i in facades]
    facade_missing = [i for i in py_imports if i not in facades]
    r = ready_by_module.get(("stdlib", name)) if node.get("dir") == "stdlib" else None
    if batch in ("批0", "批D"):
        category = "需降级桩替入"
        if batch == "批0":
            basis = "D3 预设批0：闭包解耦，纯光明降级桩替入（接口同形，返回不支持/降级实现）"
        else:
            basis = "D3 预设批D：硬骨头边界验证，按降级处置（安全默认策略写死）"
    elif py_imports:
        category = "必须纯光明化"
        basis = "有 Python 生态直接导入（%s），需替换为光明等价物/门面" % "、".join(py_imports)
    elif r is not None and r.get("bucket") == readiness.BUCKET_OTHER:
        category = "必须纯光明化"
        basis = "0a 其它错误桶（%s），需修复/纯光明化后原生可编" % (r.get("other_category") or "其它")
        batch = "批A"
    else:
        category = "已原生可编"
        basis = "无 Python 生态直接导入（0a 可编桶/无阻断）" if r else "无 Python 生态直接导入"
        batch = "无需改造"
    return {
        "key": node["key"],
        "name": name,
        "rel_path": node["rel_path"],
        "kind": node["kind"],
        "category": category,
        "batch": batch,
        "basis": basis,
        "python_imports": py_imports,
        "families": families,
        "facade_available": facade_available,
        "facade_missing": facade_missing,
    }


def analyze_other_errors(readiness_data):
    """把 0a 其它错误桶按根因归类，返回统计与最小复现样例。"""
    details = readiness_data.get("details") or []
    cats = {"语句层": [], "类型层": [], "同名段冲突": [], "搜索路径": [], "其它": []}
    for d in details:
        if d.get("bucket") != readiness.BUCKET_OTHER:
            continue
        cat = d.get("other_category") or "其它"
        if cat not in cats:
            cat = "其它"
        cats[cat].append({
            "module": d.get("module"),
            "path": d.get("path"),
            "detail": d.get("detail", ""),
            "error_excerpt": (d.get("error_excerpt") or "")[:600],
            "source_excerpt": (d.get("source_excerpt") or "")[:600],
            "minimal_repro": d.get("minimal_repro", ""),
        })
    stmt_type = len(cats["语句层"]) + len(cats["类型层"])
    samples = {}
    for cat, items in cats.items():
        samples[cat] = items[:2]
    return {
        "total": sum(len(v) for v in cats.values()),
        "by_category": {k: len(v) for k, v in cats.items()},
        "statement_type_count": stmt_type,
        "samples": samples,
    }


def capability_gaps(closure_mods, readiness_data, facades):
    """能力缺口盘点：缺失门面模块 + 0a 暴露的 builtin/runtime 符号缺口。"""
    used = {}
    for m in closure_mods:
        for i in (m.get("python_imports") or []):
            used.setdefault(i, []).append(m["name"])
    # 同时把 55 文件里出现的 Python 导入也纳入缺口盘点（不散落在各批）
    try:
        dep = readiness.dependency_scan(REPO_ROOT)
        for f in dep["files"]:
            for i in f["python_imports"]:
                if i not in used:
                    used[i] = [f["path"]]
    except Exception:
        pass
    missing_facades = []
    for name in sorted(used):
        top = name.split(".", 1)[0]
        if name in facades or top in facades:
            continue
        users = sorted(set(used[name]))
        missing_facades.append({
            "module": name,
            "used_by_count": len(users),
            "used_by": users[:12],
            "needed_by_batches": sorted({batch_for(u.split("/")[-1]) for u in users if "/" in u}),
        })
    # 0a 其它错误中出现的未定义符号 / builtin 缺口
    symbols = {}
    for d in (readiness_data.get("details") or []):
        text = "\n".join([d.get("detail") or "", d.get("error_excerpt") or ""])
        for pat in (
            r"未定义的段落[：:]\s*([^\s（。，]+)",
            r"未定义(?:的)?(?:符号|标识符|名称|段落|函数)[：:]\s*([^\s（。，]+)",
            r"未实现(?:的)?[：:]\s*([^\s（。，]+)",
            r"undefined (?:symbol|function)[: ]+([A-Za-z_][\w]*)",
        ):
            for m in re.findall(pat, text):
                key = m.strip().rstrip("。，,")
                if key:
                    symbols.setdefault(key, set()).add(d.get("module") or "")
    missing_symbols = [
        {"symbol": k, "seen_in": sorted(v)}
        for k, v in sorted(symbols.items())
    ]
    return {
        "missing_facades": missing_facades,
        "missing_builtin_runtime_symbols": missing_symbols,
    }


def judge_threshold(must_pure_count, stmt_type_count):
    triggered = (must_pure_count > THRESHOLD_MUST_PURE) or (
        stmt_type_count > THRESHOLD_STMT_TYPE_ERRORS
    )
    reasons = []
    if must_pure_count > THRESHOLD_MUST_PURE:
        reasons.append("闭包内必须纯光明化模块 %d > %d" % (must_pure_count, THRESHOLD_MUST_PURE))
    if stmt_type_count > THRESHOLD_STMT_TYPE_ERRORS:
        reasons.append("其它错误桶语句/类型类失败 %d > %d" % (stmt_type_count, THRESHOLD_STMT_TYPE_ERRORS))
    return {
        "rules": {
            "must_pure_light_gt": THRESHOLD_MUST_PURE,
            "statement_type_other_errors_gt": THRESHOLD_STMT_TYPE_ERRORS,
        },
        "must_pure_light_count": must_pure_count,
        "statement_type_other_error_count": stmt_type_count,
        "triggered": triggered,
        "reasons": reasons,
        "verdict": (
            "触发复议：停线并回报主控（候选：复议路线 B 回退 Nuitka 混合方案，或延长 Phase 0）"
            if triggered else "未触发复议：按原计划进批 0 / Gate 0，并在重新估算点复核批 A/B 量级"
        ),
    }


def reestimate(batch_counts):
    """重新估算点：按实际文件数给出批 A/B 量级与关键路径（会话数）修订建议。"""
    a = batch_counts.get("批A", 0)
    b = batch_counts.get("批B", 0)
    c = batch_counts.get("批C", 0)
    d = batch_counts.get("批D", 0)
    z = batch_counts.get("批0", 0)
    a_sessions = max(1, math.ceil(a / 8.0))  # 并行上限 8 路
    b_sessions = 3 if b > 0 else 0
    c_sessions = 1 if c > 0 else 0
    d_sessions = 1 if d > 0 else 0
    z_sessions = 1 if z > 0 else 0
    total = a_sessions + b_sessions + c_sessions + d_sessions + z_sessions
    return {
        "batch_counts": batch_counts,
        "batch_a_files": a,
        "batch_b_files": b,
        "suggested_sessions": {
            "批0": z_sessions,
            "批A": a_sessions,
            "批B": b_sessions,
            "批C": c_sessions,
            "批D": d_sessions,
            "合计": total,
        },
        "critical_path_note": (
            "批A 实际 %d 文件（原估约25），按 8 路并行上限需 %d 个批A会话；"
            "批B %d 模块仍是最难关键路径（原估 3 会话），批C %d、批D %d、批0 %d。"
            % (a, a_sessions, b, c, d, z)
        ),
    }


def _load_readiness(root, readiness_path):
    """读取 0a 三桶 JSON；缺独立 JSON 时回退解析 docs/native_phase0_0a.md 的 JSON 附录。"""
    if readiness_path:
        if not os.path.isfile(readiness_path):
            raise FileNotFoundError("找不到 0a JSON：%s" % readiness_path)
        with open(readiness_path, encoding="utf-8") as fh:
            return json.load(fh)
    json_path = os.path.join(root, "docs", "native_phase0_0a.json")
    if os.path.isfile(json_path):
        with open(json_path, encoding="utf-8") as fh:
            return json.load(fh)
    md_path = os.path.join(root, "docs", "native_phase0_0a.md")
    with open(md_path, encoding="utf-8") as fh:
        text = fh.read()
    blocks = re.findall(r"```json\s*\n(.*?)\n```", text, re.S)
    for block in reversed(blocks):
        if '"compile_entry"' in block:
            return json.loads(block)
    raise FileNotFoundError("找不到 0a 三桶 JSON（既无 docs/native_phase0_0a.json，也无 md JSON 附录）")


def build(root=None, readiness_path=None):
    root = os.path.abspath(root or REPO_ROOT)
    readiness_data = _load_readiness(root, readiness_path)
    ready_by_module = {}
    for d in readiness_data.get("details") or []:
        ready_by_module[("stdlib", d.get("module"))] = d

    closure = compute_closure(root)
    facades = available_facades(root)
    union_nodes = closure["union_nodes"]
    classified = []
    for key in sorted(union_nodes):
        classified.append(classify_closure(union_nodes[key], ready_by_module, facades))
    must_pure = [x for x in classified if x["category"] == "必须纯光明化"]
    downgrade = [x for x in classified if x["category"] == "需降级桩替入"]
    native_ok = [x for x in classified if x["category"] == "已原生可编"]

    # 55 文件处置批次统计（用于重新估算）
    dep = readiness.dependency_scan(root)
    file_batches = {}
    batch_counts = {}
    for f in dep["files"]:
        name = f["module"]
        if name in BATCH0_MODULES:
            batch = "批0"
        elif name in BATCHD_MODULES:
            batch = "批D"
        elif name in BATCH_B_MODULES:
            batch = "批B"
        elif name in BATCH_C_MODULES:
            batch = "批C"
        else:
            batch = "批A"
        file_batches[f["path"]] = batch
        batch_counts[batch] = batch_counts.get(batch, 0) + 1

    other = analyze_other_errors(readiness_data)
    gaps = capability_gaps(classified, readiness_data, facades)
    threshold = judge_threshold(len(must_pure), other["statement_type_count"])

    entries_summary = {}
    for label, part in closure["entries"].items():
        entries_summary[label] = {
            "path": part["path"],
            "counts": part["counts"],
            "external_python": part["external_python"],
            "unresolved": part["unresolved"],
        }

    return {
        "version": 1,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "entries": entries_summary,
        "closure": {
            "total_modules": len(classified),
            "in_project_count": sum(1 for x in classified if x["kind"] == "in_project"),
            "external_facade_count": sum(1 for x in classified if x["kind"] == "facade"),
            "must_pure_light_count": len(must_pure),
            "downgrade_stub_count": len(downgrade),
            "native_ok_count": len(native_ok),
            "must_pure_light": [
                {"name": x["name"], "path": x["rel_path"], "batch": x["batch"],
                 "families": x["families"], "python_imports": x["python_imports"],
                 "facade_available": x["facade_available"],
                 "facade_missing": x["facade_missing"]}
                for x in must_pure
            ],
            "downgrade_stubs": [
                {"name": x["name"], "path": x["rel_path"], "batch": x["batch"],
                 "families": x["families"], "python_imports": x["python_imports"]}
                for x in downgrade
            ],
            "native_ok": [
                {"name": x["name"], "path": x["rel_path"], "basis": x["basis"]}
                for x in native_ok
            ],
            "modules": classified,
        },
        "other_errors": other,
        "capability_gaps": gaps,
        "threshold": threshold,
        "reestimate": reestimate(batch_counts),
        "inventory_55_batches": file_batches,
    }


def print_report(result):
    c = result["closure"]
    print("闭包模块总数（两入口并集）：%d（项目内 %d + 外部门面 %d）" % (
        c["total_modules"], c["in_project_count"], c["external_facade_count"]))
    for label, e in result["entries"].items():
        print("  - 入口 %s：%d 个模块（src %d + stdlib %d + 门面 %d）" % (
            label, e["counts"]["total"], e["counts"]["src"],
            e["counts"]["stdlib"], e["counts"]["facade"]))
    print("必须纯光明化：%d 个" % c["must_pure_light_count"])
    print("需降级桩替入：%d 个（%s）" % (
        c["downgrade_stub_count"],
        "、".join("%s[%s]" % (x["name"], x["batch"]) for x in c["downgrade_stubs"])))
    print("已原生可编：%d 个" % c["native_ok_count"])
    oe = result["other_errors"]
    print("其它错误桶：%d（根因：%s），语句/类型类失败 %d" % (
        oe["total"], json.dumps(oe["by_category"], ensure_ascii=False), oe["statement_type_count"]))
    th = result["threshold"]
    print("量化复议判定：%s（必须纯光明化 %d / 阈值 %d；语句类型 %d / 阈值 %d）" % (
        "触发" if th["triggered"] else "未触发",
        th["must_pure_light_count"], th["rules"]["must_pure_light_gt"],
        th["statement_type_other_error_count"], th["rules"]["statement_type_other_errors_gt"]))
    print("结论：%s" % th["verdict"])
    print("重估：%s" % result["reestimate"]["critical_path_note"])
    gaps = result["capability_gaps"]
    print("缺失门面模块：%d 个：%s" % (
        len(gaps["missing_facades"]),
        "、".join(x["module"] for x in gaps["missing_facades"])))
    print("0a 暴露的缺失 builtin/runtime 符号：%d 个" % len(gaps["missing_builtin_runtime_symbols"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Phase 0b 入口闭包差集与复议判定")
    ap.add_argument("--root", default=REPO_ROOT)
    ap.add_argument("--readiness", default=None, help="0a 三桶 JSON（默认 docs/native_phase0_0a.json）")
    ap.add_argument("--json", metavar="PATH", help="写出机器可读结果 JSON")
    args = ap.parse_args(argv)
    result = build(args.root, args.readiness)
    print_report(result)
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("已写入：%s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())