#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-1871（D8）：lightharness/stdlib 快照漂移检查。

口径
----
- canonical：light-merge/stdlib（由 `native_stubs/d8_stdlib_manifest.json` 记录
  canonical 快照的文件名与 sha256；可选 `--light-merge <root>` 与实时 canonical 对拍）。
- lightharness/stdlib 中每个 `.light` 必须在 manifest 里归为两类之一：
  - `synced`：必须与 canonical 同名文件逐字节一致（hash 相等）；
  - `fork`：显式登记的本地 fork/适配（记录 canonical sha256 + 本地 sha256 + 原因），
    本地内容变化即视为未登记漂移（阻断），要求更新 manifest。
- manifest 的 `deferred` 记录 canonical 有、但本次因 lightharness 旧路径兼容原因
  未纳入快照的模块；若它突然出现在 stdlib 且未登记，也视为漂移。
- 所有 `.light` 必须 LF（不得含 CR）。
- 可选 `--light-merge <root>`：实时比对 canonical 目录，发现 canonical 新增/删除/内容
  变化即告警/阻断（测试用它反跑漂移能红）。

退出码：0 = 无未登记漂移；1 = 有漂移（打印明细）；2 = 参数/读取错误。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LH_STDLIB = REPO_ROOT / "stdlib"
DEFAULT_MANIFEST = REPO_ROOT / "native_stubs" / "d8_stdlib_manifest.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def scan_light(root: Path) -> dict[str, Path]:
    if not root.is_dir():
        raise FileNotFoundError(f"stdlib 目录不存在: {root}")
    return {str(p.relative_to(root)).replace("\\", "/"): p
            for p in sorted(root.rglob("*.light"))}


def check_drift(lh_stdlib: Path, manifest_path: Path,
                light_merge: Path | None = None) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    synced = manifest.get("synced", {})
    forks = manifest.get("fork", {})
    deferred = manifest.get("deferred", {})
    errors: list[str] = []
    warnings: list[str] = []

    files = scan_light(lh_stdlib)
    for rel, path in files.items():
        raw = path.read_bytes()
        if b"\r" in raw:
            errors.append(f"CRLF: stdlib/{rel} 必须 LF")
        h = sha256_bytes(raw)
        if rel in synced:
            if rel in forks:
                errors.append(f"manifest 冲突: {rel} 同时登记 synced/fork")
            if h != synced[rel]:
                errors.append(
                    f"同步漂移: stdlib/{rel} hash={h[:12]} != canonical={str(synced[rel])[:12]}"
                )
        elif rel in forks:
            rec = forks[rel]
            if not isinstance(rec, dict) or not str(rec.get("reason", "")).strip():
                errors.append(f"fork 登记缺原因: {rel}")
            if h != rec.get("sha256"):
                errors.append(
                    f"fork 漂移: stdlib/{rel} hash={h[:12]} != 登记={str(rec.get('sha256'))[:12]}"
                )
        else:
            errors.append(f"未登记文件: stdlib/{rel}（既不在 synced 也不在 fork 清单）")

    for rel in sorted(synced):
        if rel not in files:
            errors.append(f"缺失同步文件: stdlib/{rel}")
    for rel in sorted(forks):
        if rel not in files:
            errors.append(f"缺失 fork 文件: stdlib/{rel}")
    for rel in sorted(deferred):
        if rel in files:
            errors.append(f"deferred 模块已落入快照但未登记分类: stdlib/{rel}")
        rec = deferred[rel]
        if not isinstance(rec, dict) or not str(rec.get("reason", "")).strip():
            errors.append(f"deferred 登记缺原因: {rel}")

    canonical_checked = False
    if light_merge is not None:
        canon_dir = Path(light_merge) / "stdlib"
        canon = scan_light(canon_dir)
        canonical_checked = True
        canon_names = set(canon)
        known = set(synced) | set(forks) | set(deferred)
        for name in sorted(canon_names - known):
            errors.append(f"canonical 新增未见: {name}")
        for name in sorted(known - canon_names):
            if name in forks and forks[name].get("canonical_sha256") is None:
                continue  # lightharness 独有 fork
            errors.append(f"canonical 缺失: {name}")
        for rel in sorted(canon_names & set(synced)):
            ch = sha256_file(canon[rel])
            if ch != synced[rel]:
                errors.append(
                    f"canonical 已变更: {rel} canonical_hash={ch[:12]} != synced={str(synced[rel])[:12]}"
                )
        for rel in sorted(canon_names & set(forks)):
            rec = forks[rel]
            ch = sha256_file(canon[rel])
            if rec.get("canonical_sha256") is None:
                errors.append(f"fork 名称与 canonical 新增冲突: {rel}")
            elif ch != rec.get("canonical_sha256"):
                errors.append(
                    f"canonical 已变更（fork 基线过期）: {rel} canonical_hash={ch[:12]} "
                    f"!= fork.canonical_sha256={str(rec.get('canonical_sha256'))[:12]}"
                )
        for rel in sorted(canon_names & set(deferred)):
            ch = sha256_file(canon[rel])
            if ch != deferred[rel].get("canonical_sha256"):
                errors.append(
                    f"deferred canonical 已变更: {rel} canonical_hash={ch[:12]} "
                    f"!= deferred={str(deferred[rel].get('canonical_sha256'))[:12]}"
                )

    return {
        "ok": not errors,
        "manifest": str(manifest_path),
        "lh_stdlib": str(lh_stdlib),
        "light_merge_checked": canonical_checked,
        "counts": {
            "lh_light_files": len(files),
            "synced": len(synced),
            "fork": len(forks),
            "deferred": len(deferred),
        },
        "errors": errors,
        "warnings": warnings,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="lightharness/stdlib 快照漂移检查（D8 / T-1871）")
    ap.add_argument("--lh-stdlib", default=str(DEFAULT_LH_STDLIB))
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--light-merge", default=None,
                    help="可选：实时 canonical light-merge 仓根（检查其 stdlib/）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args(argv)
    try:
        res = check_drift(Path(args.lh_stdlib), Path(args.manifest),
                          Path(args.light_merge) if args.light_merge else None)
    except Exception as e:  # noqa: BLE001
        print(f"check_stdlib_drift 错误: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        c = res["counts"]
        print(f"[stdlib-drift] lh={c['lh_light_files']} synced={c['synced']} "
              f"fork={c['fork']} deferred={c['deferred']} live_canonical={res['light_merge_checked']}")
        for err in res["errors"]:
            print("DRIFT: " + err)
        print("OK" if res["ok"] else f"FAILED ({len(res['errors'])} 处漂移)")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
