#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-1244：lightharness 原生入口闭包编译探针。

分别用 `native_stubs.dual_track.compile_native_light`（LLVM typed 后端，optimize_level=0）
真编译两个发布入口，记录 OK/FAIL、产物字节、耗时、平台、clang 版本与首错摘要：

  - src/总入口.light            （CLI / headless 入口）
  - examples/运行Web服务器.light （Web UI/API 入口）

用法：
  python tools/native_entry_compile_probe.py --json --out-dir /tmp/probe
  python tools/native_entry_compile_probe.py --entry src/总入口.light --json

退出码：全部 OK → 0；任一 FAIL → 非 0。只做编译探针，不改业务源码。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
ENTRIES = ["src/总入口.light", "examples/运行Web服务器.light"]


def _ensure_light_merge():
    """在 worktree 布局下（无 ../light 兄弟目录）补找 light 仓并设 LIGHT_MERGE。"""
    env_lm = os.environ.get("LIGHT_MERGE", "")
    cands = []
    if env_lm:
        cands.append(env_lm)
    cands += [
        os.path.join(os.path.dirname(REPO_ROOT), "light"),
        os.path.join(os.path.dirname(REPO_ROOT), "light-merge"),
        os.path.join(os.path.dirname(os.path.dirname(REPO_ROOT)), "light"),
        os.path.join(os.path.dirname(os.path.dirname(REPO_ROOT)), "light-merge"),
        "/Users/skywalk/dswork/light",
        "/Users/skywalk/dswork/light-merge",
        "/home/skywalk/dswork/duan-light-merge/light-merge",
        "/opt/light",
    ]
    fallback = ""
    for c in cands:
        comp = os.path.join(c, "src", "llvm", "compiler.py") if c else ""
        if not os.path.isfile(comp):
            continue
        fallback = fallback or c
        try:
            text = open(comp, encoding="utf-8").read()
        except OSError:
            continue
        # 需含 T-1243 的 LLVM14 兼容开关；旧 light 检出编不过 Apple clang 14。
        if "clang_ir_compat_flags" in text:
            os.environ["LIGHT_MERGE"] = c
            return c
    if fallback:
        os.environ["LIGHT_MERGE"] = fallback
        return fallback
    return env_lm


def _clang_version():
    clang = os.environ.get("LIGHT_CLANG") or shutil.which("clang") or "/usr/bin/clang"
    try:
        r = subprocess.run([clang, "--version"], capture_output=True, timeout=20)
        text = (r.stdout or b"").decode("utf-8", "replace")
        return (text.splitlines()[0].strip() if text else ""), clang
    except Exception as e:
        return ("", clang)


def probe_entry(rel_entry: str, out_dir: str, optimize_level: int = 0):
    import native_stubs.dual_track as dt  # noqa: E402

    entry = os.path.join(REPO_ROOT, rel_entry)
    base = os.path.splitext(os.path.basename(rel_entry))[0]
    out_path = os.path.join(out_dir, base)
    rec = {
        "entry": rel_entry,
        "artifact": out_path,
        "ok": False,
        "bytes": 0,
        "seconds": 0.0,
        "error": "",
    }
    if not os.path.isfile(entry):
        rec["error"] = "入口文件不存在: " + entry
        return rec
    t0 = time.monotonic()
    try:
        sp = dt.native_leg_paths(include_gate0=False)
        produced = dt.compile_native_light(entry, out_path, search_paths=sp,
                                           optimize_level=optimize_level)
        rec["seconds"] = round(time.monotonic() - t0, 2)
        if produced and os.path.isfile(produced):
            rec["ok"] = True
            rec["bytes"] = os.path.getsize(produced)
            rec["artifact"] = produced
        else:
            rec["error"] = "编译器未产出可执行文件: %r" % (produced,)
    except Exception as e:
        rec["seconds"] = round(time.monotonic() - t0, 2)
        msg = "%s: %s" % (type(e).__name__, e)
        rec["error"] = msg[:1500]
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(description="lightharness 原生入口闭包编译探针")
    ap.add_argument("--entry", action="append", default=None,
                    help="只探指定入口（可重复）；缺省探全部")
    ap.add_argument("--out-dir", default=None, help="产物输出目录（缺省自动建临时目录）")
    ap.add_argument("--optimize-level", type=int, default=0)
    ap.add_argument("--json", action="store_true", help="stdout 输出 JSON")
    ap.add_argument("--json-out", default=None, help="把 JSON 结果写入文件")
    args = ap.parse_args(argv)

    lm = _ensure_light_merge()
    entries = args.entry or ENTRIES
    out_dir = args.out_dir or tempfile.mkdtemp(prefix="lh_native_entry_probe_")
    os.makedirs(out_dir, exist_ok=True)

    clang_ver, clang_bin = _clang_version()
    report = {
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "clang": clang_ver,
        "clang_bin": clang_bin,
        "light_merge": lm,
        "out_dir": out_dir,
        "entries": [],
        "all_ok": True,
    }
    for rel in entries:
        rec = probe_entry(rel, out_dir, optimize_level=args.optimize_level)
        report["entries"].append(rec)
        if not rec["ok"]:
            report["all_ok"] = False

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("platform=%s python=%s" % (report["platform"], report["python"]))
        print("clang=%s" % clang_ver)
        print("light_merge=%s" % lm)
        for rec in report["entries"]:
            if rec["ok"]:
                print("OK   %-32s %10.2fs %10d bytes -> %s" % (
                    rec["entry"], rec["seconds"], rec["bytes"], rec["artifact"]))
            else:
                print("FAIL %-32s %10.2fs %s" % (rec["entry"], rec["seconds"], rec["error"]))
        print("all_ok=%s" % report["all_ok"])
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    sys.path.insert(0, REPO_ROOT)
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
