# -*- coding: utf-8 -*-
"""双轨隔离辅助：搜索路径拼接顺序、导入解析快照、显式 search_paths 原生编译。

T-0928 / T-0929 共用。仅作为测试/CI 驱动，不进入任何 Light 导入闭包。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BATCH0_MODULES = [
    "沙箱统一", "沙箱探测", "沙箱_bwrap", "沙箱_freebsd",
    "沙箱_seatbelt", "沙箱_windows", "进程树",
]

GATE0_MODULES = [
    "选择器", "流式", "HTTP服务端",
]

_IMPORT_FROM_RE = re.compile(r"^从\s+([^\s]+)\s+导入")
_IMPORT_RE = re.compile(r"^导入\s+(.+)$")


def repo_root():
    return REPO_ROOT


def _candidate_light_merges():
    here = REPO_ROOT
    out = []
    env = os.environ.get("LIGHT_MERGE")
    if env:
        out.append(env)
    out.extend([
        os.path.join(os.path.dirname(here), "light-merge"),
        os.path.join(os.path.dirname(here), "light"),
        os.path.normpath(os.path.join(here, "..", "duan-light-merge", "light-merge")),
        r"G:\dswork\duan-light-merge\light-merge",
        "/home/skywalk/dswork/duan-light-merge/light-merge",
    ])
    return out


def light_merge_root():
    for cand in _candidate_light_merges():
        if cand and os.path.isdir(os.path.join(cand, "src")):
            return os.path.normpath(cand)
    return ""


def light_merge_stdlib():
    lm = light_merge_root()
    if lm:
        p = os.path.join(lm, "stdlib")
        if os.path.isdir(p):
            return p
    return ""


def src_leg_paths(repo=None):
    """src 腿解析顺序：入口项目 src → 项目 stdlib → light-merge/stdlib。

    关键：**绝不含 native_stubs**（双轨隔离红线）。
    """
    repo = os.path.abspath(repo or REPO_ROOT)
    paths = [os.path.join(repo, "src"), os.path.join(repo, "stdlib")]
    lm_std = light_merge_stdlib()
    if lm_std:
        paths.append(lm_std)
    return paths


def native_leg_paths(repo=None, include_gate0=False):
    """原生腿解析顺序：native_stubs 前置 →（可选 Gate0 桩）→ 项目 src → 项目 stdlib → light-merge/stdlib。"""
    repo = os.path.abspath(repo or REPO_ROOT)
    paths = [os.path.join(repo, "native_stubs")]
    if include_gate0:
        paths.append(os.path.join(repo, "native_stubs", "gate0"))
    paths.extend([os.path.join(repo, "src"), os.path.join(repo, "stdlib")])
    lm_std = light_merge_stdlib()
    if lm_std:
        paths.append(lm_std)
    return paths


def _is_python_ecosystem(name):
    try:
        ci = os.path.join(REPO_ROOT, "scripts", "ci")
        if ci not in sys.path:
            sys.path.insert(0, ci)
        import llvm_stdlib_readiness as readiness  # noqa: F401
        return readiness.is_python_ecosystem(name)
    except Exception:
        top = name.split(".", 1)[0]
        return top in ("os", "sys", "ssl", "codecs", "subprocess", "socket",
                       "selectors", "errno", "threading", "asyncio", "urllib")


def read_imports(path):
    try:
        ci = os.path.join(REPO_ROOT, "scripts", "ci")
        if ci not in sys.path:
            sys.path.insert(0, ci)
        import llvm_stdlib_readiness as readiness
        return readiness.read_imports(path)
    except Exception:
        text = open(path, encoding="utf-8", errors="replace").read()
        out = []
        seen = set()
        for raw in text.splitlines():
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _IMPORT_FROM_RE.match(st)
            name = m.group(1).strip() if m else ""
            if not m:
                m = _IMPORT_RE.match(st)
                if m:
                    payload = m.group(1).split("#", 1)[0]
                    name = payload.split(",")[0].strip()
            if name and name not in seen:
                seen.add(name)
                out.append(name)
        return out


def _display_path(path, repo, lm_root):
    path = os.path.abspath(path)
    repo = os.path.abspath(repo)
    try:
        rel = os.path.relpath(path, repo).replace("\\", "/")
        if not rel.startswith("../"):
            return rel
    except ValueError:
        pass
    if lm_root:
        try:
            rel = os.path.relpath(path, lm_root).replace("\\", "/")
            if not rel.startswith("../"):
                return "light-merge/" + rel
        except ValueError:
            pass
    return path.replace("\\", "/")


def resolve_import(name, search_paths, repo=None, lm_root=None):
    """按给定搜索路径解析一个导入名，返回稳定显示路径。"""
    repo = os.path.abspath(repo or REPO_ROOT)
    lm_root = lm_root or light_merge_root()
    for directory in search_paths:
        cand = os.path.join(directory, name + ".light")
        if os.path.isfile(cand):
            return _display_path(cand, repo, lm_root)
    if _is_python_ecosystem(name):
        return "python:" + name
    return "unresolved:" + name


def collect_import_resolution(entry, search_paths, repo=None, lm_root=None,
                              follow_facades=False):
    """对入口做传递闭包，记录「每个导入名 → 解析到的文件」。

    entry 为相对 repo 的路径（如 ``src/总入口.light``）。
    返回 ``{导入名: 解析路径}``，按导入名排序。仅跟踪项目内 .light 模块；
    light-merge/stdlib 门面按叶子处理（与 0b 闭包口径一致），
    follow_facades=True 时继续展开门面内部依赖。
    另返回 ``entry_imports`` 不需要；调用方只要映射。
    """
    repo = os.path.abspath(repo or REPO_ROOT)
    lm_root = lm_root or light_merge_root()
    entry_path = entry if os.path.isabs(entry) else os.path.join(repo, entry)
    mapping = {}
    seen_files = set([os.path.abspath(entry_path)])
    queue = []
    for name in read_imports(entry_path):
        mapping[name] = resolve_import(name, search_paths, repo, lm_root)
        queue.append(name)
    while queue:
        name = queue.pop(0)
        target = mapping[name]
        if target.startswith("python:") or target.startswith("unresolved:"):
            continue
        if target.startswith("light-merge/"):
            if not follow_facades:
                continue
            full = os.path.join(lm_root, target[len("light-merge/"):])
        else:
            full = os.path.join(repo, target)
        full = os.path.abspath(full)
        if full in seen_files:
            continue
        if not os.path.isfile(full) or not full.endswith(".light"):
            continue
        seen_files.add(full)
        for child in read_imports(full):
            if child in mapping:
                continue
            mapping[child] = resolve_import(child, search_paths, repo, lm_root)
            queue.append(child)
    return dict(sorted(mapping.items()))


def dual_track_maps(entry, repo=None):
    repo = os.path.abspath(repo or REPO_ROOT)
    src_map = collect_import_resolution(entry, src_leg_paths(repo), repo)
    native_map = collect_import_resolution(entry, native_leg_paths(repo), repo)
    return {"entry": entry, "src": src_map, "native": native_map}


def dual_track_diff(entry, repo=None):
    maps = dual_track_maps(entry, repo)
    src = maps["src"]
    native = maps["native"]
    diff = {}
    for key in sorted(set(src) | set(native)):
        if src.get(key) != native.get(key):
            diff[key] = {"src": src.get(key), "native": native.get(key)}
    return {"entry": entry, "diff": diff, "maps": maps}


def compile_native_light(source_path, output_path, search_paths=None,
                         optimize_level=0, verbose=False):
    """用显式 search_paths 真编译 .light（llvm-typed）。"""
    lm = light_merge_root()
    if not lm:
        raise RuntimeError("找不到 light-merge 仓库（可用 LIGHT_MERGE 指定）")
    if lm not in sys.path:
        sys.path.insert(0, lm)
    from src.llvm.compiler import compile_light_typed
    return compile_light_typed(
        source_path, output_path, verbose=verbose, optimize_level=optimize_level,
        search_paths=list(search_paths) if search_paths is not None else None,
    )


def run_native(exe_path, args=None, env=None, cwd=None, timeout=60):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(
        [str(exe_path)] + list(args or []),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=full_env, cwd=cwd, timeout=timeout,
    )


if __name__ == "__main__":
    entry = sys.argv[1] if len(sys.argv) > 1 else "src/总入口.light"
    print(json.dumps(dual_track_diff(entry), ensure_ascii=False, indent=2))