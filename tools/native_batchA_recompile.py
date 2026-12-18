#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-1071 批 A 逐文件原生编译验收复跑脚本。

做三件事，全部实测、可复现，不伪造结论：
  1. 从 `tests/fixtures/native_phase0/inventory_55.json` 取 `batch == "批A"` 的 30 个文件，
     用 `native_stubs.dual_track.compile_native_light(...)` 逐个真编译，
     记录 `OK`（产物字节数）或 `FAIL`（异常类型 + 首错前 200 字）；
  2. 重跑 T-0932 §4 的「属性式残留」扫描（同一正则、同一跳过规则），输出总数与逐文件命中数；
  3. 汇总写入 `tests/fixtures/native_phase0/batchA_recompile_latest.json`，并打印汇总表。

用法（Windows 需注入 LIGHT_CLANG / INCLUDE；未注入时脚本会在 JSON 里标注该平台未真跑）：

    python tools/native_batchA_recompile.py            # 全量真编译 + 写 JSON
    python tools/native_batchA_recompile.py --scan-only # 只跑残留扫描（不编译，秒级）
    python tools/native_batchA_recompile.py --no-write  # 只在终端打印，不落 JSON
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
INVENTORY = os.path.join(ROOT, "tests", "fixtures", "native_phase0", "inventory_55.json")
OUT_JSON = os.path.join(ROOT, "tests", "fixtures", "native_phase0", "batchA_recompile_latest.json")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402

BATCH = "批A"
# T-0930 §3.2 / T-0932 §4 同一口径：只扫「属性式」写法，跳过空行与整行注释。
RESIDUE_PATTERN = re.compile(
    r"(os|sys|time|re|socket|selectors|errno|inspect|json|base64|JSON|Base64|HTTP)"
    r"\.[A-Za-z_\u4e00-\u9fff]"
)
COMMENT_PREFIXES = ("#", "//")


def _git_head(path):
    try:
        out = subprocess.run(
            ["git", "-C", path, "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=20, check=True,
        )
        return out.stdout.strip()
    except Exception:  # noqa: BLE001
        return None


def batch_a_paths():
    with open(INVENTORY, encoding="utf-8") as f:
        inv = json.load(f)
    return [x["path"] for x in inv["files"] if x.get("batch") == BATCH]


def scan_residue(rel_path):
    """返回该文件的属性式残留命中行号列表（跳过空行与整行注释）。"""
    hits = []
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            stripped = line.strip()
            if not stripped or stripped.startswith(COMMENT_PREFIXES):
                continue
            if RESIDUE_PATTERN.search(line):
                hits.append(lineno)
    return hits


def search_paths():
    return dt.native_leg_paths(include_gate0=False) + [
        os.path.join(ROOT, "src"),
        os.path.join(ROOT, "stdlib"),
    ]


def first_error(exc, limit=200):
    """首错前 limit 字，抹掉本机 worktree 绝对路径，便于跨机器对账。"""
    msg = str(exc).replace(ROOT + os.sep, "").replace(ROOT, ".")
    msg = re.sub(r"\s+", " ", msg).strip()
    return msg[:limit]


def compile_one(rel_path, out_dir, paths):
    src = os.path.join(ROOT, rel_path)
    out = os.path.join(out_dir, os.path.basename(rel_path).replace(".light", ".exe"))
    try:
        produced = dt.compile_native_light(
            src, out, search_paths=paths, optimize_level=0,
        )
    except Exception as exc:  # noqa: BLE001 - 验收脚本：任何异常都算 FAIL，如实记录
        return {
            "status": "FAIL",
            "error_type": type(exc).__name__,
            "error": first_error(exc),
        }
    if not produced or not os.path.isfile(produced):
        return {
            "status": "FAIL",
            "error_type": "NoArtifact",
            "error": f"编译入口返回 {produced!r}，产物不存在",
        }
    return {"status": "OK", "bytes": os.path.getsize(produced)}


def classify(entry):
    """按「缺内建 / 缺门面 / 语法不兼容 / 其他」归类，供报告 Top 清单使用。"""
    if entry["status"] == "OK":
        return None
    etype = entry.get("error_type") or ""
    msg = entry.get("error") or ""
    if "decl 0 空壳" in msg:
        return "缺门面"
    if etype == "NativeImportError" and "Python 生态/标准库模块" in msg:
        return "缺内建"
    if etype == "NotImplementedError" and "未定义的段落" in msg:
        return "语法不兼容"
    return "其他"


def main(argv=None):
    ap = argparse.ArgumentParser(description="批 A 逐文件原生编译验收复跑")
    ap.add_argument("--scan-only", action="store_true", help="只跑属性式残留扫描，不编译")
    ap.add_argument("--no-write", action="store_true", help="不写 JSON，只打印")
    ap.add_argument("--limit", type=int, default=0, help="只编译前 N 个文件（排查用）")
    args = ap.parse_args(argv)

    files = batch_a_paths()
    if not files:
        print("inventory 里没有批 A 文件，退出", file=sys.stderr)
        return 2

    residue = {rel: scan_residue(rel) for rel in files}
    entries = []
    started = _dt.datetime.now()

    if args.scan_only:
        for rel in files:
            entries.append({"path": rel, "status": "SKIPPED"})
    else:
        paths = search_paths()
        with tempfile.TemporaryDirectory(prefix="batchA_") as out_dir:
            for idx, rel in enumerate(files, 1):
                if args.limit and idx > args.limit:
                    break
                print(f"[{idx}/{len(files)}] {rel} ...", flush=True)
                entry = {"path": rel}
                entry.update(compile_one(rel, out_dir, paths))
                entries.append(entry)
                tail = entry.get("bytes") if entry["status"] == "OK" else entry.get("error_type")
                print(f"    -> {entry['status']} {tail}", flush=True)

    counts = {"total": len(entries)}
    counts["ok"] = sum(e["status"] == "OK" for e in entries)
    counts["fail"] = sum(e["status"] == "FAIL" for e in entries)
    counts["skipped"] = sum(e["status"] == "SKIPPED" for e in entries)

    for e in entries:
        e["residue"] = len(residue[e["path"]])
        if e["status"] == "FAIL":
            e["category"] = classify(e)

    payload = {
        "task": "T-1071",
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "duration_seconds": round((_dt.datetime.now() - started).total_seconds(), 1),
        "baseline": {
            "lightharness_commit": _git_head(ROOT),
            "light_commit": _git_head(dt.light_merge_root()) if dt.light_merge_root() else None,
            "light_root": dt.light_merge_root(),
            "light_merge_stdlib": dt.light_merge_stdlib(),
            "platform": sys.platform,
            "python": sys.version.split()[0],
            "light_clang": os.environ.get("LIGHT_CLANG"),
            "native_leg_paths": search_paths(),
        },
        "compile_entry": "native_stubs.dual_track.compile_native_light(search_paths=native_leg_paths(include_gate0=False) + [src, stdlib], optimize_level=0)",
        "residue_rule": RESIDUE_PATTERN.pattern,
        "residue_total": sum(e["residue"] for e in entries),
        "counts": counts,
        "files": entries,
    }

    print("\n=== 汇总 ===")
    print(f"通过 {counts['ok']}/{counts['total']}，失败 {counts['fail']}/{counts['total']}"
          + (f"，跳过 {counts['skipped']}" if counts["skipped"] else ""))
    print(f"属性式残留命中：{payload['residue_total']} 处")
    cats = {}
    for e in entries:
        if e["status"] == "FAIL":
            cats[e["category"]] = cats.get(e["category"], 0) + 1
    if cats:
        print("失败归类：" + "，".join(f"{k} {v}" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])))

    if not args.no_write and not args.scan_only:
        os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
        with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"已写入 {os.path.relpath(OUT_JSON, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())