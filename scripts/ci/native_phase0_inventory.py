# -*- coding: utf-8 -*-
"""Phase 0c：55 文件 Python 生态依赖终版清单（含处置批次建议）。

口径（与 0a/0b 同一套纯函数）：
  * 扫 src + stdlib 顶层 .light，导入行去重、大小写敏感；
  * 只统计 Python 生态标准库导入（sys.stdlib_module_names；JSON/HTTP/Base64 是光明模块）；
  * 每文件给出：依赖族、Python 导入清单、已有/缺失同名门面、处置批次。
  * 处置批次：批0（闭包解耦降级桩）/ 批A（薄封装替换）/ 批B（事件循环族）/
    批C（网络客户端）/ 批D（硬骨头边界验证，降级）。

用法：
    python scripts/ci/native_phase0_inventory.py
    python scripts/ci/native_phase0_inventory.py --json tests/fixtures/native_phase0/inventory_55.json
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys

_CI_DIR = os.path.dirname(os.path.abspath(__file__))
if _CI_DIR not in sys.path:
    sys.path.insert(0, _CI_DIR)

import llvm_stdlib_readiness as readiness  # noqa: E402
import native_closure_diff as closure  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(_CI_DIR))


def build(root=None):
    root = os.path.abspath(root or REPO_ROOT)
    dep = readiness.dependency_scan(root)
    facades = closure.available_facades(root)
    files = []
    batch_counts = {}
    for f in dep["files"]:
        batch = closure.batch_for(f["module"])
        available = [i for i in f["python_imports"] if i in facades]
        missing = [i for i in f["python_imports"] if i not in facades]
        disposal = "降级桩" if batch in ("批0", "批D") else "纯光明化"
        files.append({
            "path": f["path"],
            "module": f["module"],
            "dir": f["path"].split("/", 1)[0],
            "python_imports": f["python_imports"],
            "families": f["families"],
            "facade_available": available,
            "facade_missing": missing,
            "batch": batch,
            "disposal": disposal,
        })
        batch_counts[batch] = batch_counts.get(batch, 0) + 1
    assert len(files) == 55, "预期 55 个 Python 生态真依赖文件，实测 %d" % len(files)
    assert dep["src_total"] == 291 and dep["stdlib_total"] == 90
    return {
        "version": 1,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "scan_rule": "src+stdlib 顶层 .light；Python 生态标准库名，导入行去重，大小写敏感（JSON/HTTP/Base64 视为光明模块）",
        "total_files": len(files),
        "src_files": sum(1 for x in files if x["dir"] == "src"),
        "stdlib_files": sum(1 for x in files if x["dir"] == "stdlib"),
        "scanned_total_light": dep["scanned_total"],
        "batch_counts": batch_counts,
        "files": files,
    }


def print_report(result):
    print("55 文件终版清单：%d 个（src %d + stdlib %d），扫描顶层 .light %d 个" % (
        result["total_files"], result["src_files"], result["stdlib_files"],
        result["scanned_total_light"]))
    print("处置批次分布：%s" % json.dumps(result["batch_counts"], ensure_ascii=False))
    for b in ("批0", "批A", "批B", "批C", "批D"):
        items = [x["path"] for x in result["files"] if x["batch"] == b]
        print("  %s（%d）：%s" % (b, len(items), "、".join(items)))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Phase 0c 55 文件 Python 依赖终版清单")
    ap.add_argument("--root", default=REPO_ROOT)
    ap.add_argument("--json", metavar="PATH", help="写出终版清单 JSON")
    args = ap.parse_args(argv)
    result = build(args.root)
    print_report(result)
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("已写入：%s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())