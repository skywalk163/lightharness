#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-0938 原生发布构建/布局校验脚本（批 C 分发入口）。

用法：
    python scripts/build_native_release.py --check
    python scripts/build_native_release.py --check --json
    python scripts/build_native_release.py --matrix
    python scripts/build_native_release.py --prepare-layout <目录>

只依赖 Python 标准库；不修改源码树，不在仓库内写入 .env/key。
默认只做布局检查与发布清单生成；真正编译由各平台构建机执行
（Windows：光明编译器 -> 原生 EXE；POSIX：先出 Linux/macOS 构建位）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PLATFORMS = [
    {"id": "windows-x64", "os": "windows", "arch": "x64", "artifact": "lightharness-windows-x64.exe", "backend": "light-native"},
    {"id": "linux-x64", "os": "linux", "arch": "x64", "artifact": "lightharness-linux-x64", "backend": "light-native"},
    {"id": "darwin-arm64", "os": "darwin", "arch": "arm64", "artifact": "lightharness-darwin-arm64", "backend": "light-native"},
    {"id": "darwin-x64", "os": "darwin", "arch": "x64", "artifact": "lightharness-darwin-x64", "backend": "light-native"},
]

STATIC_ASSETS = ["webui", "profiles", "agents", "docs/原生编译_门面适配规范.md"]
RUNTIME_DIRS = ["sessions", "data"]
CLI_ARGS = ["--unsafe-allow-tools", "--port", "--host", "--data-dir", "--sessions-dir", "--help"]
HEALTH_ENDPOINT = "/api/health"
ENV_TEMPLATE = ".env.example"


def repo_root(explicit: str | None = None) -> str:
    return os.path.abspath(explicit) if explicit else REPO_ROOT


def check_layout(root: str) -> dict:
    missing = []
    for rel in ["src/总入口.light", "stdlib", ".env.example"] + STATIC_ASSETS:
        if not os.path.exists(os.path.join(root, rel)):
            missing.append(rel)
    env_file = os.path.join(root, ".env")
    return {
        "ok": not missing,
        "root": root,
        "entry": "src/总入口.light",
        "missing": missing,
        "static_assets": STATIC_ASSETS,
        "runtime_dirs": RUNTIME_DIRS,
        "env_file_present": os.path.isfile(env_file),
        "env_policy": {
            "secrets_bundled": False,
            "env_relative_to_artifact": True,
            "example": ENV_TEMPLATE,
            "keys_from_environment": ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "LIGHTHARNESS_API_KEY"],
        },
        "cli_args": CLI_ARGS,
        "health_endpoint": HEALTH_ENDPOINT,
        "platforms": PLATFORMS,
        "artifact_layout": {
            "binary": "<artifact>",
            "assets": STATIC_ASSETS,
            "env": ".env (可选，相对产物目录读取)",
            "dirs_created_at_start": RUNTIME_DIRS,
        },
    }


def prepare_layout(root: str, out_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    for d in RUNTIME_DIRS:
        os.makedirs(os.path.join(out_dir, d), exist_ok=True)
    report = check_layout(root)
    report["out_dir"] = os.path.abspath(out_dir)
    report["prepared_dirs"] = [os.path.join(os.path.abspath(out_dir), d) for d in RUNTIME_DIRS]
    manifest = os.path.join(out_dir, "native-release-manifest.json")
    with open(manifest, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    report["manifest"] = manifest
    return report


def matrix() -> dict:
    return {
        "platforms": PLATFORMS,
        "env_relative_to_artifact": True,
        "secrets_bundled": False,
        "runtime_dirs": RUNTIME_DIRS,
        "health_endpoint": HEALTH_ENDPOINT,
        "cli_args": CLI_ARGS,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="lightharness 原生发布布局校验与矩阵生成")
    parser.add_argument("--root", default=None, help="仓库根目录（默认脚本上级目录）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--matrix", action="store_true", help="输出四平台构建矩阵")
    parser.add_argument("--check", action="store_true", help="校验发布布局（默认动作）")
    parser.add_argument("--prepare-layout", metavar="DIR", help="在目标目录准备 sessions/data 与发布清单")
    args = parser.parse_args(argv)
    root = repo_root(args.root)
    if args.matrix:
        data = matrix()
    elif args.prepare_layout:
        data = prepare_layout(root, args.prepare_layout)
    else:
        data = check_layout(root)
    if args.json or args.matrix or args.prepare_layout:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("OK" if data.get("ok") else "MISSING: " + ", ".join(data.get("missing", [])))
        print("platforms:", ", ".join(p["id"] for p in PLATFORMS))
    if args.matrix:
        return 0
    return 0 if data.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())