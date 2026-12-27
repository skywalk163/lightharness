#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-1330：lightharness 侧原生腿内建清单门禁工具（快照刷新 / 校验 / 静态扫描）。

背景
----
light 侧 T-1329 已把「原生腿支持哪些内建 / 哪些是 Python-only 偏离 / 运行时符号有哪些」
沉淀为 `docs/原生腿能力清单.json`（机读）。本周原生编译 30/30 的真实阻塞几乎全是
「lightharness 用了 light 原生腿不支持的内建」与编译器误判。本工具把 light 的清单抄成
本仓快照 `docs/原生腿内建清单.json`（含 light commit、生成日期、原生支持名单、偏离名单、
地板内置名、运行时符号、原生特例），并静态扫描 lightharness「原生可达」代码里的内建调用面：

    可达入口 = src/总入口.light + examples/运行Web服务器.light
               + stdlib 纯光明门面（stdlib/*.light 且无同名 .py）
    可达闭包 = 沿顶层 `从 X 导入 ...` / `导入 X` 按搜索顺序 src → stdlib 传递展开
               （light-merge 门面 / Python 生态模块视作叶子，本仓不展开：
                 light 自身的内建使用面由 light 侧 T-1329 门禁负责）

用法
----
    python tools/native_builtin_manifest.py --refresh --light <light仓路径>
        从 light 的 docs/原生腿能力清单.json（+ tools/内置名清单.py 的地板口径 +
        src/llvm/codegen_typed.py 的实际分派面）重建快照并重扫本仓。
        不带 --light 时只重扫本仓，light 侧字段沿用旧快照（本地小改后省事）。
    python tools/native_builtin_manifest.py --check
        校验快照可解析、不变量成立、且与本仓当前扫描一致（CI 无 light 仓，不做跨仓实时读）。
        不一致会提示重跑 --refresh。
    python tools/native_builtin_manifest.py --json
        打印当前扫描结果（调试用）。

门禁判据见 tests/unit/test_native_builtin_manifest_gate.py。
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAPSHOT_REL = "docs/原生腿内建清单.json"
SNAPSHOT_PATH = os.path.join(REPO_ROOT, SNAPSHOT_REL)

# 原生入口（docs/native_entry_contract.md / native_entry_closure.md 的固定两入口）
NATIVE_ENTRIES = ("src/总入口.light", "examples/运行Web服务器.light")
SEARCH_DIRS = ("src", "stdlib")

# 标识符（中文/英文）call 位匹配：前面不能是标识符字符或 `.`（排除 对象.方法(））
_CALL_RE = re.compile(
    r"(?<![A-Za-z0-9_.\u4e00-\u9fff])([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*)\s*[（(]"
)
_IMPORT_FROM_RE = re.compile(r"^从\s*[《]?([^\s《》]+)[》]?\s+导入\s+(.+?)[。;]?\s*$")
_IMPORT_RE = re.compile(r"^导入\s+(.+?)[。;]?\s*$")
_SPECIAL_PRECEDE_RE = re.compile(r"等待\s*$")


def _read(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def _dump_json(path: str, data: dict) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


# ─────────────────────────── 模块图 / 可达闭包 ───────────────────────────

def module_index(root: str = REPO_ROOT) -> dict:
    """顶层 .light 模块索引：模块名 → 相对路径（src 优先于 stdlib，对齐 运行.py 搜索序）。"""
    idx = {}
    for d in SEARCH_DIRS:
        folder = os.path.join(root, d)
        if not os.path.isdir(folder):
            continue
        for fn in sorted(os.listdir(folder)):
            if not fn.endswith(".light"):
                continue
            name = fn[: -len(".light")]
            if name not in idx:
                idx[name] = f"{d}/{fn}"
    return idx


def native_roots(root: str = REPO_ROOT) -> list:
    """静态扫描根：两个原生入口 + stdlib 纯光明门面（stdlib/*.light 且无同名 .py）。"""
    roots = [e for e in NATIVE_ENTRIES if os.path.exists(os.path.join(root, e))]
    sd = os.path.join(root, "stdlib")
    if os.path.isdir(sd):
        for fn in sorted(os.listdir(sd)):
            if not fn.endswith(".light"):
                continue
            name = fn[: -len(".light")]
            if not os.path.exists(os.path.join(sd, name + ".py")):
                roots.append(f"stdlib/{fn}")
    seen = set()
    out = []
    for r in roots:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def parse_imports(text: str):
    """解析 .light 顶层导入（去缩进后的行首语句）。

    返回 (导入的模块名列表, 被绑定到本文件的符号名列表)。
    支持 `从 X 导入 a, b`、`从 X 导入 a 为 b`、`导入 X, Y`、中文逗号/顿号、行尾 `。;`。
    """
    mods = []
    names = []
    for raw in text.splitlines():
        st = raw.strip()
        if not st or st.startswith("#"):
            continue
        m = _IMPORT_FROM_RE.match(st)
        if m:
            mods.append(m.group(1).strip("《》"))
            part = m.group(2).split("#", 1)[0]
            part = part.replace("《", " ").replace("》", " ")
            part = part.replace("，", ",").replace("、", ",")
            toks = [t.strip().rstrip("。;") for t in re.split(r"[\s,]+", part)]
            toks = [t for t in toks if t]
            i = 0
            while i < len(toks):
                if i + 2 < len(toks) and toks[i + 1] == "为":
                    names.append(toks[i + 2])
                    i += 3
                    continue
                if toks[i] != "为":
                    names.append(toks[i])
                i += 1
            continue
        m = _IMPORT_RE.match(st)
        if m:
            payload = m.group(1).split("#", 1)[0]
            for part in re.split(r"[,，、]", payload):
                tok = part.strip()
                if not tok:
                    continue
                tok = re.split(r"\s+(?:as|作为)\s+", tok)[0].strip().strip("《》")
                if tok:
                    mods.append(tok)
    return mods, names


def reachable_modules(root: str = REPO_ROOT) -> list:
    """从 native_roots 出发沿顶层导入做静态可达闭包，返回排序后的相对路径列表。"""
    modules = module_index(root)
    queue = list(native_roots(root))
    seen = {}
    while queue:
        rel = queue.pop(0)
        if rel in seen:
            continue
        path = os.path.join(root, rel)
        if not os.path.exists(path):
            continue
        seen[rel] = None
        mods, _names = parse_imports(_read(path))
        for mod in mods:
            target = modules.get(mod)
            if target and target not in seen:
                queue.append(target)
    return sorted(seen)


# ─────────────────────── .light 去注释/字符串 + 符号遮蔽 ───────────────────────

def strip_light_code(text: str) -> str:
    """去掉 .light 注释（# 到行尾）与字符串字面量（"..." / '...' / “...”），保留换行。"""
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "#":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c in ('"', "'", "“", "”"):
            q = {"“": "”", "”": "”"}.get(c, c)
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == q:
                    i += 1
                    break
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


_DEF_PATTERNS = (
    re.compile(r"^(?:异步\s+)?(?:段落|类)\s+([^\s(（:：]+)"),
    re.compile(r"^(?:设|属性|常量)\s+([^\s=:：\[（(]+)"),
)


def local_symbols(raw_text: str) -> set:
    """本文件自己定义/导出/导入绑定的符号名（这些名字的调用不是内建调用，属遮蔽）。"""
    defs = set()
    for line in raw_text.splitlines():
        st = line.split("#", 1)[0].strip()
        if not st:
            continue
        if st.startswith("导出"):
            part = st[2:].rstrip("。;").replace("《", " ").replace("》", " ")
            part = part.replace("，", ",").replace("、", ",")
            for t in re.split(r"[\s,]+", part):
                t = t.strip().rstrip("。;")
                if t and t != "为":
                    defs.add(t)
            continue
        for pat in _DEF_PATTERNS:
            m = pat.match(st)
            if m:
                defs.add(m.group(1))
                break
    _mods, imported = parse_imports(raw_text)
    defs.update(imported)
    return defs


# ─────────────────────────── 扫描（内建调用面） ───────────────────────────

def scan_source(root: str, snapshot: dict) -> dict:
    """按快照里的名单静态扫描本仓原生可达代码，返回可 JSON 落的扫描结果。

    分类口径：
      * 命中 原生支持名单 → 正常（记入 内建命中）；
      * 命中 偏离名单 → 默认违规（记入 违规）；若该名字在「原生特例」里且有
        特例形态（如 `等待 并发等待(...)`，light T-0973 的专门代码生成路径），
        该调用点记入 特例命中 不算违规；
      * 既不支持也不在偏离（说明快照落后于 light 新地板名）→ 记入 未登记。
    """
    supported = set(snapshot.get("原生支持名单") or [])
    deviations = {e.get("name") for e in (snapshot.get("偏离名单") or [])
                  if isinstance(e, dict) and e.get("name")}
    specials = {}
    for item in snapshot.get("原生特例") or []:
        if isinstance(item, dict) and item.get("name"):
            specials[item["name"]] = item
    floor = set(snapshot.get("地板内置名") or [])
    universe = supported | deviations | floor

    files = reachable_modules(root)
    hit_files = {}
    special_hits = {}
    violations = []
    unknown = []

    for rel in files:
        raw = _read(os.path.join(root, rel))
        stripped = strip_light_code(raw)
        shadow = local_symbols(raw)
        for m in _CALL_RE.finditer(stripped):
            name = m.group(1)
            if name in shadow or name not in universe:
                continue
            line = stripped.count("\n", 0, m.start()) + 1
            hit_files.setdefault(name, set()).add(rel)
            if name in deviations and name not in supported:
                sp = specials.get(name)
                if sp and _SPECIAL_PRECEDE_RE.search(stripped[:m.start()]):
                    special_hits.setdefault(name, []).append(f"{rel}:{line}")
                else:
                    violations.append({"name": name, "file": rel, "line": line})
            elif name not in supported:
                unknown.append({"name": name, "file": rel, "line": line})

    violations.sort(key=lambda x: (x["file"], x["line"], x["name"]))
    unknown.sort(key=lambda x: (x["file"], x["line"], x["name"]))
    return {
        "入口": native_roots(root),
        "可达文件": files,
        "内建命中": {k: sorted(v) for k, v in sorted(hit_files.items())},
        "特例命中": {k: sorted(v) for k, v in sorted(special_hits.items())},
        "违规": violations,
        "未登记": unknown,
    }


def scan_errors(scan: dict) -> list:
    """把扫描结果里的问题转成人类可读错误行（空列表 = 绿）。"""
    errs = []
    if scan.get("违规"):
        errs.append(
            "使用了 light 偏离名单（Python-only）内建（须改走已有 .light 门面 / 原生支持写法）: "
            + "、".join(f"{v['name']}@{v['file']}:{v['line']}" for v in scan["违规"][:20])
        )
    if scan.get("未登记"):
        errs.append(
            "用到了快照里既不在支持名单也不在偏离名单的内建（快照落后，请 refresh）: "
            + "、".join(f"{v['name']}@{v['file']}:{v['line']}" for v in scan["未登记"][:20])
        )
    return errs


# ─────────────────────────── 快照校验 ───────────────────────────

_REQUIRED_KEYS = (
    "schema_version", "light_commit", "生成日期", "原生派发表", "原生支持名单",
    "偏离名单", "地板内置名", "运行时符号", "原生特例", "扫描",
)


def snapshot_invariant_errors(snap: dict) -> list:
    """快照自身一致性（不扫代码也能判）：字段齐全、名单关系、无通配符、计数一致。"""
    errs = []
    if not isinstance(snap, dict):
        return ["快照不是 JSON 对象"]
    for k in _REQUIRED_KEYS:
        if k not in snap:
            errs.append(f"缺字段 {k}")
    if errs:
        return errs
    dispatch = set(snap["原生派发表"])
    supported = set(snap["原生支持名单"])
    floor = set(snap["地板内置名"])
    dev_entries = snap["偏离名单"]
    dev_names = {e.get("name") for e in dev_entries if isinstance(e, dict)}
    if len(dev_names) != len(dev_entries):
        errs.append("偏离名单存在空名/重复条目")
    if not dispatch <= supported:
        errs.append(f"原生派发表不是原生支持名单子集: 差 {sorted(dispatch - supported)[:10]}")
    both = sorted(dev_names & supported)
    if both:
        errs.append(f"偏离名单与原生支持名单重叠（陈旧豁免）: {both[:10]}")
    if not dev_names <= floor:
        errs.append(f"偏离名单有地板口径外的名字: {sorted(dev_names - floor)[:10]}")
    uncovered = sorted(floor - supported - dev_names)
    if uncovered:
        errs.append(f"地板内置名未被 支持名单 ∪ 偏离名单 覆盖: {uncovered[:10]}")
    for e in dev_entries:
        if not isinstance(e, dict):
            errs.append(f"偏离条目不是对象: {e!r}")
            continue
        name = e.get("name") or ""
        if ("*" in name or "?" in name or "re:" in name.lower()
                or name.lower() in ("all", "any", "todo")):
            errs.append(f"偏离条目禁止通配符/整类豁免: {name}")
        for fld in ("reason", "fallback"):
            if not str(e.get(fld) or "").strip():
                errs.append(f"偏离条目 {name} 缺 {fld}")
    special_names = {s.get("name") for s in snap["原生特例"] if isinstance(s, dict)}
    if not special_names <= dev_names:
        errs.append(f"原生特例不在偏离名单里: {sorted(special_names - dev_names)}")
    stats = snap.get("统计")
    if isinstance(stats, dict):
        expect = {
            "原生派发表": len(dispatch),
            "原生支持名单": len(supported),
            "偏离名单": len(dev_names),
            "地板内置名": len(floor),
            "运行时符号": len(snap["运行时符号"]),
            "可达文件": len(snap["扫描"].get("可达文件") or []),
            "内建命中": len(snap["扫描"].get("内建命中") or {}),
        }
        for k, v in expect.items():
            if stats.get(k) != v:
                errs.append(f"统计.{k}={stats.get(k)} 与名单实际 {v} 不一致")
    return errs


def snapshot_scan_diff(scan: dict, snap: dict) -> list:
    """当前扫描结果 vs 快照里的 扫描 段；返回不一致描述（空 = 一致）。"""
    old = snap.get("扫描") or {}
    diffs = []
    for key in ("入口", "可达文件", "内建命中", "特例命中", "违规", "未登记"):
        if scan.get(key) != old.get(key):
            diffs.append(f"扫描.{key} 与快照不一致")
    return diffs


# ─────────────────────────── 从 light 侧刷新 ───────────────────────────

def _light_git_head(light: str) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", light, "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=30,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def _load_light_floor_names(light: str) -> set:
    """从 light 的 tools/内置名清单.py::floor_builtin_names() 取 Python 腿/地板口径。"""
    tool = os.path.join(light, "tools", "内置名清单.py")
    if not os.path.isfile(tool):
        raise SystemExit(f"找不到 light 侧工具: {tool}（需要 light 侧 T-1329 之后的树）")
    spec = importlib.util.spec_from_file_location("_light_builtin_list_tool", tool)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    names = set(mod.floor_builtin_names())
    if not names:
        raise SystemExit("light 的 floor_builtin_names() 返回空集")
    return names


def _light_native_surfaces(light: str, manifest: dict):
    """从 light 的 docs/原生腿能力清单.json + codegen 源提取 派发表/实际支持面/偏离/运行时。"""
    cg_path = os.path.join(light, "src", "llvm", "codegen_typed.py")
    cg_src = _read(cg_path)
    i = cg_src.find("def _gen_typed_builtin(")
    if i < 0:
        raise SystemExit(f"找不到 _gen_typed_builtin: {cg_path}")
    j = cg_src.find("\n    def ", i + 10)
    body = cg_src[i:j if j > 0 else len(cg_src)]

    dispatch = set()
    for m in re.finditer(r"if name in \(([^)]+)\)", body):
        dispatch.update(re.findall(r"'([^']+)'", m.group(1)))
    for m in re.finditer(r"\('([^']+)',\s*'([^']+)'\):\s*'([^']+)'", body):
        dispatch.add(m.group(1))
        dispatch.add(m.group(2))

    supported = set(dispatch)
    for m in re.finditer(r"\bname\s+in\s*\(([^)]+)\)", body):
        supported.update(re.findall(r"'([^']+)'", m.group(1)))
    for m in re.finditer(r"\bname\s*==\s*'([^']+)'", body):
        supported.add(m.group(1))

    manifest_builtins = {e["name"] for e in manifest["tables"]["builtin_functions"]["entries"]}
    if dispatch != manifest_builtins:
        raise SystemExit(
            "light 能力清单 builtin_functions 与 light codegen 源码不一致（%d vs %d）——"
            "先在 light 侧跑 python scripts/gen_native_capability_json.py --check / 重新生成"
            % (len(manifest_builtins), len(dispatch))
        )
    deviations = []
    for e in manifest.get("builtin_deviations", {}).get("entries", []):
        deviations.append({
            "name": e["name"], "reason": e.get("reason", ""), "fallback": e.get("fallback", ""),
        })
    runtime_symbols = sorted(
        e["name"] for e in manifest["tables"]["runtime_symbols"]["entries"]
    )
    specials = []
    # T-0973：`等待 并发等待(任务表)` 在原生腿走 dv_coro_gather_create 专门路径（不在派发表里）。
    if "_is_gather_call" in cg_src and "并发等待" in cg_src:
        specials.append({
            "name": "并发等待",
            "形态": "等待 并发等待(...)",
            "证据": "light src/llvm/codegen_typed.py::_is_gather_call（T-0973；等待 并发等待 走 dv_coro_gather_create）",
        })
    return sorted(dispatch), sorted(supported), deviations, runtime_symbols, specials


def refresh(root: str = REPO_ROOT, light: str = "", light_commit: str = "") -> dict:
    """重建快照（--light 给定时从 light 读支持面/偏离/地板名；否则沿用旧快照的 light 字段）。"""
    old = {}
    if os.path.isfile(SNAPSHOT_PATH):
        old = json.loads(_read(SNAPSHOT_PATH))

    if light:
        manifest_path = os.path.join(light, "docs", "原生腿能力清单.json")
        if not os.path.isfile(manifest_path):
            raise SystemExit(f"找不到 light 能力清单: {manifest_path}")
        manifest = json.loads(_read(manifest_path))
        dispatch, supported, deviations, runtime_symbols, specials = _light_native_surfaces(light, manifest)
        floor = sorted(_load_light_floor_names(light))
        commit = light_commit or _light_git_head(light) or str(manifest.get("baseline_commit") or "")
        baseline = str(manifest.get("baseline_commit") or "")
        date = str(manifest.get("snapshot_date") or datetime.date.today().isoformat())
    else:
        if not old:
            raise SystemExit("首次生成快照必须给 --light <light仓路径>")
        dispatch = list(old.get("原生派发表") or [])
        supported = list(old.get("原生支持名单") or [])
        deviations = list(old.get("偏离名单") or [])
        runtime_symbols = list(old.get("运行时符号") or [])
        specials = list(old.get("原生特例") or [])
        floor = list(old.get("地板内置名") or [])
        commit = light_commit or str(old.get("light_commit") or "")
        baseline = str(old.get("light_基线") or "")
        date = str(old.get("生成日期") or datetime.date.today().isoformat())

    snap = {
        "schema_version": "1.0",
        "说明": "T-1330 lightharness 侧原生腿内建清单快照（源：light docs/原生腿能力清单.json）。"
                "由 tools/native_builtin_manifest.py --refresh 生成，勿手改；门禁："
                "tests/unit/test_native_builtin_manifest_gate.py。",
        "light_commit": commit,
        "light_基线": baseline,
        "生成日期": date,
        "刷新命令": "python tools/native_builtin_manifest.py --refresh --light <light仓路径>",
        "口径": {
            "原生派发表": "light codegen _gen_typed_builtin 的 `if name in (...)` 元组 + TLS 中英文别名（= 能力清单 builtin_functions）",
            "原生支持名单": "派发表 ∪ light codegen 额外分派形态（name == '...' / 带前缀条件的 name in (...)）",
            "偏离名单": "light docs/原生腿能力清单.json::builtin_deviations（Python-only / 原生腿暂不支持）",
            "地板内置名": "light tools/内置名清单.py::floor_builtin_names()（四权威来源并集，不含 lightpub 门面）",
            "原生特例": "偏离名单里但 light codegen 另有专门代码生成路径的形态（运行时按形态放行）",
            "扫描": "lightharness 原生可达代码（两原生入口 + stdlib 纯光明门面）里的内建调用面",
        },
        "原生派发表": dispatch,
        "原生支持名单": supported,
        "偏离名单": deviations,
        "地板内置名": floor,
        "运行时符号": runtime_symbols,
        "原生特例": specials,
    }
    snap["扫描"] = scan_source(root, snap)
    snap["统计"] = {
        "原生派发表": len(dispatch),
        "原生支持名单": len(supported),
        "偏离名单": len({d["name"] for d in deviations}),
        "地板内置名": len(floor),
        "运行时符号": len(runtime_symbols),
        "入口": len(snap["扫描"]["入口"]),
        "可达文件": len(snap["扫描"]["可达文件"]),
        "内建命中": len(snap["扫描"]["内建命中"]),
        "特例命中": sum(len(v) for v in snap["扫描"]["特例命中"].values()),
        "违规": len(snap["扫描"]["违规"]),
        "未登记": len(snap["扫描"]["未登记"]),
    }
    return snap


def check(root: str = REPO_ROOT) -> list:
    """--check：快照可解析 + 不变量成立 + 与当前扫描一致 + 扫描无违规/未登记。返回错误行。"""
    if not os.path.isfile(SNAPSHOT_PATH):
        return [f"缺少快照 {SNAPSHOT_REL}；请运行: python tools/native_builtin_manifest.py --refresh --light <light仓路径>"]
    try:
        snap = json.loads(_read(SNAPSHOT_PATH))
    except Exception as exc:  # noqa: BLE001
        return [f"快照 JSON 解析失败: {exc}"]
    errs = snapshot_invariant_errors(snap)
    if errs:
        return errs
    scan = scan_source(root, snap)
    diffs = snapshot_scan_diff(scan, snap)
    if diffs:
        errs.append(
            "；".join(diffs) + "（本仓代码有增删：请运行 python tools/native_builtin_manifest.py --refresh 刷新扫描；"
            "light 侧名单也变了则带上 --light <light仓路径>）"
        )
    errs.extend(scan_errors(scan))
    return errs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="lightharness 原生腿内建清单快照工具（T-1330）")
    ap.add_argument("--refresh", action="store_true", help="重建 docs/原生腿内建清单.json")
    ap.add_argument("--light", metavar="路径", default="", help="light 仓路径（--refresh 时读其能力清单）")
    ap.add_argument("--light-commit", metavar="SHA", default="", help="显式指定 light commit（无 .git 的导出树用）")
    ap.add_argument("--check", action="store_true", help="校验快照与当前扫描一致（CI 用）")
    ap.add_argument("--json", action="store_true", help="打印当前扫描结果")
    args = ap.parse_args(argv)

    if args.refresh:
        snap = refresh(REPO_ROOT, args.light, args.light_commit)
        errs = snapshot_invariant_errors(snap)
        if errs:
            print("快照不变量校验失败:")
            for e in errs:
                print("  - " + e)
            return 1
        _dump_json(SNAPSHOT_PATH, snap)
        st = snap["统计"]
        print(f"快照已写入 {SNAPSHOT_REL}: light={snap['light_commit'][:12]} "
              f"派发表={st['原生派发表']} 支持={st['原生支持名单']} 偏离={st['偏离名单']} "
              f"地板={st['地板内置名']} 可达文件={st['可达文件']} 内建命中={st['内建命中']} "
              f"违规={st['违规']} 未登记={st['未登记']}")
        for e in scan_errors(snap["扫描"]):
            print("  ! " + e)
        return 0

    if args.json:
        if not os.path.isfile(SNAPSHOT_PATH):
            print("缺少快照，先 --refresh", file=sys.stderr)
            return 1
        snap = json.loads(_read(SNAPSHOT_PATH))
        print(json.dumps(scan_source(REPO_ROOT, snap), ensure_ascii=False, indent=2))
        return 0

    if args.check:
        errs = check(REPO_ROOT)
        if errs:
            print("原生腿内建清单门禁 --check 失败:")
            for e in errs:
                print("  - " + e)
            return 1
        print("原生腿内建清单门禁 --check 通过（快照与当前扫描一致、无违规/未登记）")
        return 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())