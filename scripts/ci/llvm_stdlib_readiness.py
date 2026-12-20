# -*- coding: utf-8 -*-
"""lightharness stdlib 原生腿（llvm-typed）就绪度三桶扫描。

移植自 light-merge/tools/ci/llvm_stdlib_readiness.py，口径差异：
  * 扫描范围是 lightharness/stdlib 顶层全部 .light 模块（以实际扫描为准），
    不只扫带「纯光明实现」魔数的模块；
  * 编译入口是真实 CLI：``light compile <file> --backend llvm-typed``；
  * 三桶口径：
      可编      —— 编译器退出码 0；
      明确拒绝  —— 原生腿/编译器显式拒绝（Python 生态导入 NativeImportError、
                   decl 0 空壳、原生后端暂不支持的语句等）；
      其它错误  —— 其余一切：语法/解析、类型、同名段冲突、搜索路径、
                   子进程超时/崩溃等。
  * 结果写机器可读 JSON（--json），stdout 打印摘要与三桶完整名单。

用法：:
    python scripts/ci/llvm_stdlib_readiness.py
    python scripts/ci/llvm_stdlib_readiness.py --json docs/native_phase0_0a.json
    python scripts/ci/llvm_stdlib_readiness.py --sample 选择器
    python scripts/ci/llvm_stdlib_readiness.py --json out.json --jobs 4 --optimize O0

本模块同时导出 0b/0c 复用的纯函数：
    读取导入、Python 生态判定、依赖族归类、项目模块扫描。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STDLIB_DIR = os.path.join(REPO_ROOT, "stdlib")
BUCKET_OK = "可编"
BUCKET_REJECTED = "明确拒绝"
BUCKET_OTHER = "其它错误"
BUCKETS = (BUCKET_OK, BUCKET_REJECTED, BUCKET_OTHER)
COMPILE_ENTRY = "light compile --backend llvm-typed"

# ---------------------------------------------------------------------------
# 导入解析 / 依赖族（0a 口径定稿，0b/0c 复用）
# ---------------------------------------------------------------------------
_IMPORT_FROM_RE = re.compile(r"^从\s+([^\s]+)\s+导入(?:\s|$)")
_IMPORT_RE = re.compile(r"^导入\s+(.+)$")

# 依赖族 × 成员：按 plan 2.1 表的九族口径，另保留 time 与 os/sys 同族。
_FAMILY_MEMBERS = (
    ("asyncio 事件循环", {"asyncio"}),
    ("socket / selectors / ssl", {"socket", "selectors", "ssl"}),
    ("os / sys / time", {"os", "sys", "time"}),
    ("subprocess / threading", {"subprocess", "threading"}),
    ("re 正则", {"re"}),
    ("json（Python 生态）", {"json"}),
    ("urllib", {"urllib"}),
    ("ctypes / struct / importlib", {"ctypes", "struct", "importlib"}),
)
_MISC_FAMILY = (
    "杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/"
    "queue/codecs/math/datetime/resource/heapq）"
)


def _clean_import_name(raw):
    name = raw.strip().strip("《》")
    name = name.rstrip("。；;，,")
    return name.strip()


def read_imports(path):
    """返回 .light 文件的模块级导入名列表（保持出现顺序，按名去重）。

    只认行首语法 `从 X 导入 ...` / `导入 X[, Y]`；注释行（# 开头）跳过。
    `从 urllib.parse 导入 urlopen` 保留完整的 `urllib.parse`，供族归类。
    """
    import io

    try:
        text = io.open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return []
    out = []
    seen = set()
    for raw in text.splitlines():
        st = raw.strip()
        if not st or st.startswith("#"):
            continue
        m = _IMPORT_FROM_RE.match(st)
        if m:
            name = _clean_import_name(m.group(1))
            if name and name not in seen:
                seen.add(name)
                out.append(name)
            continue
        m = _IMPORT_RE.match(st)
        if m:
            payload = m.group(1)
            # 取导入主体，砍掉行尾注释
            payload = payload.split("#", 1)[0]
            for part in re.split(r"[,，]", payload):
                token = part.strip()
                if not token:
                    continue
                token = re.split(r"\s+(?:as|作为)\s+", token)[0]
                name = _clean_import_name(token)
                if name and name not in seen:
                    seen.add(name)
                    out.append(name)
    return out


def is_python_ecosystem(name):
    """该导入名是否属 Python 生态/标准库（大小写敏感；JSON/HTTP/Base64 是光明模块）。"""
    if not name:
        return False
    top = name.split(".", 1)[0]
    # 光明模块同名豁免：大小写敏感，且以本仓/light-merge 的 .light 模块为准
    if name in ("JSON", "HTTP", "Base64", "CSV", "XML", "SSE", "FFI"):
        return False
    std_names = getattr(sys, "stdlib_module_names", None)
    if std_names is None:  # Python < 3.10 兜底（本仓要求 >= 3.10，理论到不了）
        std_names = {
            "os", "sys", "time", "re", "json", "socket", "selectors", "ssl",
            "errno", "inspect", "subprocess", "threading", "asyncio", "ctypes",
            "struct", "importlib", "traceback", "locale", "tempfile", "shutil",
            "signal", "queue", "codecs", "math", "datetime", "resource",
            "heapq", "urllib", "uuid", "io", "pathlib", "functools", "itertools",
            "collections", "typing", "base64", "hashlib", "logging", "copy",
        }
    return top in std_names


def dependency_family(name):
    """把 Python 生态导入名映射到 0a 依赖族。非 Python 生态返回 None。"""
    if not is_python_ecosystem(name):
        return None
    top = name.split(".", 1)[0]
    for fam, members in _FAMILY_MEMBERS:
        if top in members:
            return fam
    return _MISC_FAMILY


def scan_project_file_list(root=None, dirs=("src", "stdlib")):
    """逐个文件列出项目内 .light 模块（不按模块名去重；依赖统计按文件口径）。"""
    root = root or REPO_ROOT
    out = []
    for d in dirs:
        folder = os.path.join(root, d)
        if not os.path.isdir(folder):
            continue
        for fn in sorted(os.listdir(folder)):
            if not fn.endswith(".light"):
                continue
            path = os.path.join(folder, fn)
            out.append({
                "name": fn[: -len(".light")],
                "dir": d,
                "path": path,
                "rel_path": "%s/%s" % (d, fn),
                "imports": read_imports(path),
            })
    return out


def scan_project_modules(root=None, dirs=("src", "stdlib")):
    """扫描项目内的 .light 模块，返回 模块名 -> 信息（同名时 src 优先）。"""
    modules = {}
    for item in scan_project_file_list(root, dirs):
        if item["name"] in modules:
            continue
        modules[item["name"]] = item
    return modules


def dependency_scan(root=None):
    """扫描 src + stdlib 的 Python 生态依赖，产出真依赖文件口径表。

    返回 {"files": [...], "by_family": [...], "total_files": N,
          "sum_family_entries": M, "scanned_total": 381}
    同一文件多族重复计入族表；total_files 按文件去重（同名不同目录算两个文件）。
    """
    root = root or REPO_ROOT
    all_files = scan_project_file_list(root)
    files = []
    for info in sorted(all_files, key=lambda x: x["rel_path"]):
        py = [i for i in info["imports"] if is_python_ecosystem(i)]
        if not py:
            continue
        fams = []
        for i in py:
            fam = dependency_family(i)
            if fam and fam not in fams:
                fams.append(fam)
        files.append({
            "module": info["name"],
            "path": info["rel_path"],
            "imports": info["imports"],
            "python_imports": py,
            "families": fams,
        })
    fam_map = {}
    for f in files:
        for fam in f["families"]:
            fam_map.setdefault(fam, []).append(f["path"])
    by_family = [
        {"family": fam, "files": paths, "count": len(paths)}
        for fam, paths in sorted(fam_map.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    ]
    return {
        "files": files,
        "by_family": by_family,
        "total_files": len(files),
        "sum_family_entries": sum(x["count"] for x in by_family),
        "scanned_total": len(all_files),
        "src_total": sum(1 for m in all_files if m["dir"] == "src"),
        "stdlib_total": sum(1 for m in all_files if m["dir"] == "stdlib"),
        "family_members": {
            "asyncio 事件循环": ["asyncio"],
            "socket / selectors / ssl": ["socket", "selectors", "ssl"],
            "os / sys / time": ["os", "sys", "time"],
            "subprocess / threading": ["subprocess", "threading"],
            "re 正则": ["re"],
            "json（Python 生态）": ["json"],
            "urllib": ["urllib"],
            "ctypes / struct / importlib": ["ctypes", "struct", "importlib"],
            _MISC_FAMILY: ["其余 Python 标准库名"],
        },
    }


# ---------------------------------------------------------------------------
# 编译器定位
# ---------------------------------------------------------------------------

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
    ])
    return out


def light_merge_stdlib(root=None):
    """定位兄弟仓 light-merge/stdlib 目录（不存在返回空串）。"""
    for lm in _candidate_light_merges():
        cand = os.path.join(lm, "stdlib")
        if os.path.isdir(cand):
            return cand
    return ""


def resolve_light_command(explicit=None):
    """返回可执行命令前缀（list）。找不到返回 None。

    顺序：--light / LIGHT_BIN → PATH 上的 light → LIGHT_MERGE/兄弟仓 venv 的 light →
    `python cli/light.py`。
    """
    cand = explicit or os.environ.get("LIGHT_BIN")
    if cand:
        if os.path.isfile(cand):
            return [cand]
        found = shutil.which(cand)
        if found:
            return [found]
        return None
    for name in ("light", "light.exe"):
        found = shutil.which(name)
        if found:
            return [found]
    for lm in _candidate_light_merges():
        if not os.path.isdir(os.path.join(lm, "src")):
            continue
        for rel in (
            os.path.join(".venv", "Scripts", "light.exe"),
            os.path.join(".venv", "Scripts", "light"),
            os.path.join(".venv", "bin", "light"),
        ):
            p = os.path.join(lm, rel)
            if os.path.isfile(p):
                return [p]
        py = os.path.join(lm, "cli", "light.py")
        if os.path.isfile(py):
            return [sys.executable, py]
    return None


# ---------------------------------------------------------------------------
# 单模块编译与桶/根因归类
# ---------------------------------------------------------------------------

def _short(text, limit=1200):
    text = text or ""
    return text if len(text) <= limit else text[:limit] + "…[截断]"


def _line_excerpt(path, line_no, radius=3):
    import io

    if not line_no:
        return ""
    try:
        lines = io.open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return ""
    start = max(0, line_no - radius - 1)
    end = min(len(lines), line_no + radius)
    out = []
    for i in range(start, end):
        mark = ">>" if i + 1 == line_no else "  "
        out.append("%s %4d | %s" % (mark, i + 1, lines[i]))
    return "\n".join(out)


def _detect_line_no(text):
    for pat in (
        r"第\s*(\d+)\s*行",
        r"行\s*(\d+)",
        r":(\d+):\d+",
        r"line\s+(\d+)",
    ):
        m = re.search(pat, text or "")
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                pass
    return 0


def classify_rejection(text):
    """识别明确拒绝并返回 (reason_category, detail_line)。不是明确拒绝返回 (None, '')。"""
    text = text or ""
    first = ""
    for line in text.splitlines():
        if line.strip():
            first = line.strip()
            break
    if "导入了 Python 生态/标准库模块" in text or "NativeImportError" in text:
        m = re.search(r"标准库模块\s*'([^']+)'", text) or re.search(r"模块\s*'([^']+)'", text)
        mod = m.group(1) if m else ""
        return "python_import", first or ("Python 生态模块导入被拒: " + mod)
    if "decl 0 空壳" in text or "原生腿不加载 Python 实现" in text:
        return "decl0_shell", first or "decl 0 空壳 / 无 .light 真实实现"
    if (
        "原生后端暂不支持" in text
        or "NativeUnsupported" in text
        or "NotImplementedError" in text
        or "原生腿不支持" in text
        or "未定义的段落" in text
        or "暂不支持" in text
    ):
        return "unsupported_native", first or "原生后端暂不支持"
    return None, ""


def classify_other_error(text):
    """把「其它错误」按根因归类：语句层 / 类型层 / 同名段冲突 / 搜索路径 / 其它。"""
    text = text or ""
    if re.search(r"重定义|重复定义|同名|duplicate|multiple definition|redefinition|already defined|符号冲突", text, re.I):
        return "同名段冲突"
    if re.search(r"类型|TypeError|type mismatch|类型不匹配|不能.*转|无法.*转换|LightValue|参数.*类型", text):
        return "类型层"
    if re.search(r"模块未找到|找不到模块|ModuleNotFound|搜索路径|No such file|读取失败|文件不存在", text, re.I):
        return "搜索路径"
    if re.search(r"语句|语法|Syntax|解析|parse|意外的|缩进|expected|unexpected|非法|无法解析|不支持", text, re.I):
        return "语句层"
    return "其它"


def _compile_once(light_cmd, root, light_path, timeout, optimize):
    """在独立短临时目录里真调一次 light compile，返回结果 dict。"""
    module_name = os.path.splitext(os.path.basename(light_path))[0]
    tmp_parent = os.environ.get("NATIVE_PHASE0_TMP")
    if not tmp_parent:
        for cand in (r"G:\t", os.path.join(tempfile.gettempdir(), "nat0")):
            if os.path.isdir(cand) if cand == r"G:\t" else True:
                tmp_parent = cand
                break
    try:
        os.makedirs(tmp_parent, exist_ok=True)
    except OSError:
        tmp_parent = None
    tmpdir = tempfile.mkdtemp(prefix="r_", dir=tmp_parent)
    out_base = os.path.join(tmpdir, "m")
    cmd = list(light_cmd) + [
        "compile", light_path,
        "--backend", "llvm-typed",
        "--optimize", optimize,
        "-o", out_base,
    ]
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("TMP", tmpdir)
    env.setdefault("TEMP", tmpdir)
    try:
        try:
            proc = subprocess.run(
                cmd, capture_output=True, timeout=timeout, env=env, cwd=root,
            )
            rc = proc.returncode
            out_raw = proc.stdout or b""
            err_raw = proc.stderr or b""
        except subprocess.TimeoutExpired as exc:
            out_raw = exc.stdout or b""
            err_raw = exc.stderr or b""
            text = (out_raw + b"\n" + err_raw).decode("utf-8", "replace")
            return {
                "bucket": BUCKET_OTHER,
                "reason_category": "timeout",
                "other_category": "其它",
                "detail": "编译超时(>%ss)" % timeout,
                "error_excerpt": _short(text.strip()),
                "minimal_repro": "light compile %s --backend llvm-typed --optimize %s（超时 %ss）" % (light_path, optimize, timeout),
            }
        except Exception as exc:  # OSError 等
            return {
                "bucket": BUCKET_OTHER,
                "reason_category": "runner_error",
                "other_category": "其它",
                "detail": "无法启动编译器: %s: %s" % (type(exc).__name__, exc),
                "error_excerpt": _short(str(exc)),
                "minimal_repro": " ".join(cmd),
            }
        text = (out_raw + b"\n" + err_raw).decode("utf-8", "replace").strip()
        if rc == 0:
            suffix = ".exe" if os.name == "nt" else ""
            art = out_base + suffix
            size = os.path.getsize(art) if os.path.isfile(art) else 0
            return {
                "bucket": BUCKET_OK,
                "reason_category": "ok",
                "other_category": "",
                "detail": "",
                "error_excerpt": "",
                "artifact_size": size,
                "minimal_repro": "",
            }
        rej_cat, rej_detail = classify_rejection(text)
        if rej_cat:
            return {
                "bucket": BUCKET_REJECTED,
                "reason_category": rej_cat,
                "other_category": "",
                "detail": _short(rej_detail, 400),
                "error_excerpt": _short(text),
                "minimal_repro": "light compile %s --backend llvm-typed --optimize %s" % (light_path, optimize),
            }
        cat = classify_other_error(text)
        line_no = _detect_line_no(text)
        repro = "light compile %s --backend llvm-typed --optimize %s" % (light_path, optimize)
        excerpt = _line_excerpt(light_path, line_no) if line_no else ""
        return {
            "bucket": BUCKET_OTHER,
            "reason_category": "other_error",
            "other_category": cat,
            "detail": _short(text.replace("\r", "").splitlines()[0] if text else "空输出 rc=%d" % rc, 400),
            "error_excerpt": _short(text),
            "error_line": line_no,
            "source_excerpt": excerpt,
            "minimal_repro": repro,
            "returncode": rc,
        }
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def scan_stdlib(root=None, timeout=180, jobs=4, optimize="O0", light_cmd=None, verbose=True):
    """扫描 stdlib 下全部 .light 模块并返回结果 dict。"""
    root = os.path.abspath(root or REPO_ROOT)
    stdlib_dir = os.path.join(root, "stdlib")
    names = sorted(fn[:-6] for fn in os.listdir(stdlib_dir) if fn.endswith(".light"))
    if light_cmd is None:
        light_cmd = resolve_light_command()
    if not light_cmd:
        raise RuntimeError(
            "找不到 light 编译器：请把 light 加到 PATH，或设 LIGHT_BIN / LIGHT_MERGE，或 --light 指定。"
        )
    if verbose:
        print("编译入口：%s（真实 CLI，--optimize %s）" % (COMPILE_ENTRY, optimize))
        print("编译器：%s" % " ".join(light_cmd))
        print("扫描范围：%s（%d 个 .light 模块）" % (stdlib_dir, len(names)))
    details = []
    buckets = {BUCKET_OK: [], BUCKET_REJECTED: [], BUCKET_OTHER: []}

    def work(name):
        path = os.path.join(stdlib_dir, name + ".light")
        r = _compile_once(light_cmd, root, path, timeout, optimize)
        r["module"] = name
        r["path"] = "stdlib/%s.light" % name
        return r

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futs = {pool.submit(work, n): n for n in names}
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            r = fut.result()
            done += 1
            details.append(r)
            buckets[r["bucket"]].append(r["module"])
            if verbose:
                extra = ""
                if r["bucket"] == BUCKET_REJECTED:
                    extra = " 类别=%s" % r.get("reason_category")
                elif r["bucket"] == BUCKET_OTHER:
                    extra = " 根因=%s %s" % (r.get("other_category"), r.get("detail", "")[:70])
                print("  [%2d/%d] %s %s%s" % (
                    done, len(names),
                    {BUCKET_OK: "OK ", BUCKET_REJECTED: "拒 ", BUCKET_OTHER: "ERR"}[r["bucket"]],
                    r["module"], extra,
                ))
    details.sort(key=lambda x: x["module"])
    for b in BUCKETS:
        buckets[b] = sorted(buckets[b])
    total = len(names)
    ok = len(buckets[BUCKET_OK])
    rej = len(buckets[BUCKET_REJECTED])
    other = len(buckets[BUCKET_OTHER])
    assert ok + rej + other == total
    reason_counter = {}
    other_counter = {}
    for d in details:
        if d["bucket"] == BUCKET_REJECTED:
            k = d.get("reason_category") or "unknown"
            reason_counter[k] = reason_counter.get(k, 0) + 1
        elif d["bucket"] == BUCKET_OTHER:
            k = d.get("other_category") or "其它"
            other_counter[k] = other_counter.get(k, 0) + 1
    return {
        "version": 1,
        "compile_entry": COMPILE_ENTRY,
        "compiler": " ".join(light_cmd),
        "optimize": optimize,
        "timeout_per_module_sec": timeout,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "total": total,
        "ready": ok,
        "rejected": rej,
        "other": other,
        "rate": (ok / total) if total else 0.0,
        "buckets": buckets,
        "rejection_categories": reason_counter,
        "other_categories": other_counter,
        "details": details,
    }


def print_summary(result):
    print("")
    print("三桶合计 = %d（可编 %d / 明确拒绝 %d / 其它错误 %d），可编率 %.1f%%" % (
        result["total"], result["ready"], result["rejected"], result["other"],
        result["rate"] * 100,
    ))
    print("明确拒绝原因类别：%s" % json.dumps(result.get("rejection_categories", {}), ensure_ascii=False))
    print("其它错误根因归类：%s" % json.dumps(result.get("other_categories", {}), ensure_ascii=False))
    print("")
    print("【可编】%d 个：%s" % (len(result["buckets"][BUCKET_OK]), "、".join(result["buckets"][BUCKET_OK])))
    print("【明确拒绝】%d 个：" % len(result["buckets"][BUCKET_REJECTED]))
    for d in result["details"]:
        if d["bucket"] == BUCKET_REJECTED:
            print("  - %s（%s）%s" % (d["module"], d.get("reason_category"), d.get("detail", "")))
    print("【其它错误】%d 个：" % len(result["buckets"][BUCKET_OTHER]))
    for d in result["details"]:
        if d["bucket"] == BUCKET_OTHER:
            print("  - %s（%s）%s" % (d["module"], d.get("other_category"), d.get("detail", "")))


def main(argv=None):
    ap = argparse.ArgumentParser(description="lightharness stdlib 原生腿（llvm-typed）三桶就绪度扫描")
    ap.add_argument("--root", default=REPO_ROOT, help="lightharness 仓库根（默认脚本上三级）")
    ap.add_argument("--json", metavar="PATH", help="把机器可读结果写到 PATH")
    ap.add_argument("--sample", metavar="MODULE", help="只编译一个模块并打印完整结果")
    ap.add_argument("--timeout", type=float, default=180, help="单模块编译超时秒（默认 180）")
    ap.add_argument("--jobs", type=int, default=4, help="并发编译数（默认 4）")
    ap.add_argument("--optimize", default="O0", help="传给 --optimize（默认 O0，扫描提速；桶判定不受影响）")
    ap.add_argument("--light", help="light 编译器可执行文件（默认自动探测）")
    ap.add_argument("--dump-deps", metavar="PATH", help="只跑依赖族扫描并写 JSON（不编译）")
    args = ap.parse_args(argv)
    root = os.path.abspath(args.root)

    if args.dump_deps:
        dep = dependency_scan(root)
        with open(args.dump_deps, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(dep, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        dep_src = sum(1 for f in dep["files"] if f["path"].startswith("src/"))
        dep_stdlib = sum(1 for f in dep["files"] if f["path"].startswith("stdlib/"))
        print("依赖族扫描：%d 文件（src %d + stdlib %d，扫描总数 %d），族条目合计 %d" % (
            dep["total_files"], dep_src, dep_stdlib,
            dep["scanned_total"], dep["sum_family_entries"],
        ))
        print("已写入：%s" % args.dump_deps)
        return 0

    light_cmd = resolve_light_command(args.light)
    if not light_cmd:
        print("错误：找不到 light 编译器（PATH / LIGHT_BIN / LIGHT_MERGE / --light）", file=sys.stderr)
        return 2

    if args.sample:
        path = os.path.join(root, "stdlib", args.sample + ".light")
        if not os.path.isfile(path):
            print("找不到 stdlib 模块：%s" % args.sample, file=sys.stderr)
            return 2
        r = _compile_once(light_cmd, root, path, args.timeout, args.optimize)
        r["module"] = args.sample
        r["path"] = "stdlib/%s.light" % args.sample
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0

    result = scan_stdlib(
        root=root, timeout=args.timeout, jobs=args.jobs,
        optimize=args.optimize, light_cmd=light_cmd, verbose=True,
    )
    print_summary(result)
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("")
        print("已写入：%s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())