#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lightharness 原生发布构建/布局校验脚本（T-0938 / T-1248）。

用法：
    python scripts/build_native_release.py --check
    python scripts/build_native_release.py --check --json
    python scripts/build_native_release.py --matrix
    python scripts/build_native_release.py --prepare-layout <目录>
    python scripts/build_native_release.py --build [--platform <id>] --out-dir <目录> [--json]

`--build` 通过 `native_stubs.dual_track.compile_native_light` 调用 light-merge
（LLVM typed 后端）编译 T-1247 的统一入口，产出可执行文件、静态资源、运行目录和
`native-release-manifest.json`。绝不复制 `.env` 或任何密钥文件。

只依赖 Python 标准库（编译阶段动态导入仓库内 native_stubs / light-merge）；
不在仓库内写入 .env/key，不伪报未生成的产物。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PLATFORMS = [
    {"id": "windows-x64", "os": "windows", "arch": "x64", "artifact": "lightharness-windows-x64.exe", "backend": "light-native"},
    {"id": "linux-x64", "os": "linux", "arch": "x64", "artifact": "lightharness-linux-x64", "backend": "light-native"},
    {"id": "darwin-arm64", "os": "darwin", "arch": "arm64", "artifact": "lightharness-darwin-arm64", "backend": "light-native"},
    {"id": "darwin-x64", "os": "darwin", "arch": "x64", "artifact": "lightharness-darwin-x64", "backend": "light-native"},
]

STATIC_ASSETS = ["webui", "profiles", "agents", ".env.example", "docs/原生编译_门面适配规范.md"]
RUNTIME_DIRS = ["sessions", "data"]
CLI_ARGS = ["--unsafe-allow-tools", "--port", "--host", "--data-dir", "--sessions-dir", "--help"]
HEALTH_ENDPOINT = "/api/health"
ENV_TEMPLATE = ".env.example"
DEFAULT_NATIVE_ENTRY = "examples/运行Web服务器.light"
MIN_CLANG_MAJOR = 14
MANIFEST_NAME = "native-release-manifest.json"
SECRET_FILE_SUFFIXES = (".pem", ".key", ".p12", ".pfx")
SECRET_FILE_NAMES = ("id_rsa", "id_ed25519")


class BuildError(RuntimeError):
    """可操作的原生发布构建错误（main 统一打印并非零退出）。"""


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
        "native_entry": DEFAULT_NATIVE_ENTRY,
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
    manifest = os.path.join(out_dir, MANIFEST_NAME)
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


# ---------------------------------------------------------------------------
# T-1248 真构建管线
# ---------------------------------------------------------------------------

def _platform_by_id(platform_id: str) -> dict:
    for p in PLATFORMS:
        if p["id"] == platform_id:
            return p
    raise BuildError(
        "未知平台 %r；可用平台：%s" % (platform_id, ", ".join(p["id"] for p in PLATFORMS))
    )


def current_platform_id() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "darwin":
        os_id = "darwin"
    elif system == "linux":
        os_id = "linux"
    elif system == "windows":
        os_id = "windows"
    else:
        raise BuildError("当前操作系统不受支持：%s（矩阵仅支持 windows/linux/darwin）" % platform.system())
    arch = "arm64" if machine in ("arm64", "aarch64", "armv8l", "armv8b") else "x64"
    pid = "%s-%s" % (os_id, arch)
    if pid not in {p["id"] for p in PLATFORMS}:
        raise BuildError(
            "当前主机 %s/%s 不在发布矩阵内；可用平台：%s"
            % (os_id, arch, ", ".join(p["id"] for p in PLATFORMS))
        )
    return pid


def resolve_native_entry(root: str) -> str:
    """从 src/原生入口.light 读取 T-1247 产物入口；缺省 examples/运行Web服务器.light。"""
    contract = os.path.join(root, "src", "原生入口.light")
    if os.path.isfile(contract):
        try:
            text = open(contract, encoding="utf-8").read()
        except OSError:
            text = ""
        m = re.search(r'产物入口模块\s*为\s*"([^"]+)"', text)
        if m:
            return m.group(1)
    return DEFAULT_NATIVE_ENTRY


def _resolve_light_merge() -> str:
    lm = (os.environ.get("LIGHT_MERGE") or "").strip()
    if not lm:
        raise BuildError(
            "缺少 LIGHT_MERGE：请设置 LIGHT_MERGE=/path/to/light（light-merge 仓库根，"
            "需含 src/llvm/compiler.py 与 T-1243 clang_ir_compat_flags）"
        )
    lm = os.path.abspath(lm)
    if not os.path.isdir(lm):
        raise BuildError(
            "LIGHT_MERGE 指向的目录不存在：%s\n请设置 LIGHT_MERGE 为 light-merge 仓库根（含 src/llvm/compiler.py）" % lm
        )
    compiler_py = os.path.join(lm, "src", "llvm", "compiler.py")
    if not os.path.isfile(compiler_py):
        raise BuildError(
            "LIGHT_MERGE 目录无效：%s 缺少 src/llvm/compiler.py\n请设置 LIGHT_MERGE 为 light-merge 仓库根" % lm
        )
    try:
        text = open(compiler_py, encoding="utf-8", errors="replace").read()
    except OSError as exc:
        raise BuildError("无法读取 light 编译器：%s（%s）" % (compiler_py, exc)) from exc
    if "clang_ir_compat_flags" not in text:
        raise BuildError(
            "LIGHT_MERGE 缺少 T-1243 clang_ir_compat_flags 兼容开关：%s\n"
            "请更新 light 仓库（或设置 LIGHT_MERGE 指向较新的 light-merge 检出）" % lm
        )
    return lm


def _clang_version(text: str) -> tuple[int, str]:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    first = lines[0] if lines else ""
    m = re.search(r"(?:Apple clang version|clang version)\s+(\d+)", text or "")
    major = int(m.group(1)) if m else 0
    return major, first


def _find_clang() -> dict:
    override = (os.environ.get("LIGHT_CLANG") or "").strip()
    candidates = []
    if override:
        if not os.path.isfile(override):
            raise BuildError(
                "LIGHT_CLANG 指向的 clang 不存在：%s\n请设置有效路径（如 /usr/bin/clang 或 `brew install llvm` 的 clang）" % override
            )
        candidates = [override]
    else:
        candidates = [
            "/usr/bin/clang",
            "/usr/local/bin/clang",
            shutil.which("clang") or "",
        ]
        if sys.platform == "win32":
            candidates = [
                shutil.which("clang.exe") or "",
                r"C:\Program Files\LLVM\bin\clang.exe",
                r"C:\Program Files\LLVM\bin\clang-cl.exe",
            ] + candidates
        candidates = [c for c in candidates if c and os.path.isfile(c)]
        if not candidates:
            raise BuildError(
                "未找到 clang 编译器：请安装 LLVM（macOS: brew install llvm；Linux: apt install clang；"
                "Windows: 安装 LLVM）或用 LIGHT_CLANG=/path/to/clang 显式指定"
            )
    clang = candidates[0]
    try:
        proc = subprocess.run([clang, "--version"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=20)
    except Exception as exc:  # noqa: BLE001
        raise BuildError("无法执行 clang（%s）：%s" % (clang, exc)) from exc
    text = (proc.stdout or "") + (proc.stderr or "")
    major, first = _clang_version(text)
    if proc.returncode != 0 or not first:
        raise BuildError("clang 版本探测失败：%s\n输出：%s" % (clang, (text or "").strip()[:400]))
    if major < MIN_CLANG_MAJOR:
        raise BuildError(
            "clang 版本不满足要求：%s（主版本 %s < %s）\n"
            "需要 clang >= %s；Apple clang 14 可配合 T-1243 兼容开关使用，"
            "其他旧版请安装新版 LLVM 并用 LIGHT_CLANG 指向它"
            % (first, major or "未知", MIN_CLANG_MAJOR, MIN_CLANG_MAJOR)
        )
    return {"path": clang, "version": first, "major": major}


def _host_os_id() -> str:
    system = platform.system().lower()
    if system == "darwin":
        return "darwin"
    if system == "linux":
        return "linux"
    if system == "windows":
        return "windows"
    return system


def _host_arch_id() -> str:
    machine = platform.machine().lower()
    return "arm64" if machine in ("arm64", "aarch64", "armv8l", "armv8b") else "x64"


def _validate_host_supports_platform(p: dict) -> None:
    host_os = _host_os_id()
    host_arch = _host_arch_id()
    if p["os"] != host_os:
        raise BuildError(
            "不能在当前主机 %s/%s 构建 %s：目标操作系统为 %s，需要对应平台的构建机/工具链。\n"
            "请切换到 %s 构建机后运行：python scripts/build_native_release.py --build --platform %s --out-dir <目录>"
            % (host_os, host_arch, p["id"], p["os"], p["os"], p["id"])
        )
    if p["os"] != "darwin" and p["arch"] != host_arch:
        raise BuildError(
            "当前主机 %s/%s 无法构建 %s（仅 macOS 支持同机双架构交叉编译）" % (host_os, host_arch, p["id"])
        )


def _make_arch_clang_wrapper(real_clang: str, target_arch: str) -> tuple[str, str]:
    """macOS 同机跨架构编译时，给 clang 前置 `-arch <arch>` 包装脚本（临时目录）。

    Apple clang 14 在 arm64 目标下用 `-mllvm -opaque-pointers` 编译 IR 时，-O0 会
    触发前端 segfault；补 `-O1`（放在参数末尾覆盖 -O0）即可正常产出 arm64 对象。
    C 运行时与链接仍走 `-arch arm64`，不改变公开源码或 light 仓。
    """
    tmpdir = tempfile.mkdtemp(prefix="lh_native_clang_arch_")
    wrapper = os.path.join(tmpdir, "clang-arch-wrapper")
    flag = "arm64" if target_arch == "arm64" else "x86_64"
    opt_fix = (
        'is_ir=0\n'
        'for arg in "$@"; do\n'
        '  case "$arg" in ir|*.ll) is_ir=1;; esac\n'
        'done\n'
        'if [ "$is_ir" = "1" ]; then\n'
        '  exec %s -arch %s "$@" -O1\n'
        'fi\n'
    ) % (shlex.quote(real_clang), flag) if target_arch == "arm64" else ""
    body = (
        "#!/bin/sh\n"
        'if [ "$1" = "--version" ] || [ "$1" = "-v" ]; then\n'
        "  exec %s \"$@\"\n"
        "fi\n"
        "%s"
        "exec %s -arch %s \"$@\"\n"
    ) % (shlex.quote(real_clang), opt_fix, shlex.quote(real_clang), flag)
    with open(wrapper, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
    os.chmod(wrapper, 0o755)
    return wrapper, tmpdir


def _is_secret_asset_name(name: str) -> bool:
    low = name.lower()
    if low == ".env":
        return True
    if low.startswith(".env.") and low != ".env.example":
        return True
    if low.endswith(SECRET_FILE_SUFFIXES):
        return True
    if low in SECRET_FILE_NAMES:
        return True
    return False


def _ignore_secret_entries(_dir: str, names: list[str]) -> set[str]:
    ignored = set()
    for name in names:
        if name in (".git", "__pycache__", ".DS_Store"):
            ignored.add(name)
        elif _is_secret_asset_name(name):
            ignored.add(name)
    return ignored


def _count_tree(path: str) -> tuple[int, int]:
    if os.path.isfile(path):
        return 1, os.path.getsize(path)
    files = 0
    total = 0
    for base, dirs, names in os.walk(path):
        dirs[:] = [d for d in dirs if not _is_secret_asset_name(d)]
        for name in names:
            if _is_secret_asset_name(name):
                continue
            fp = os.path.join(base, name)
            if os.path.isfile(fp):
                files += 1
                total += os.path.getsize(fp)
    return files, total


def copy_static_assets(root: str, out_dir: str) -> list[dict]:
    """复制静态资源，明确排除 .env 与常见密钥文件；返回清单（不修改源码树）。"""
    details = []
    for rel in STATIC_ASSETS:
        src = os.path.join(root, rel)
        if not os.path.exists(src):
            raise BuildError("缺少静态资源：%s（仓库根：%s）" % (rel, root))
        dst = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.isdir(src):
            shutil.copytree(src, dst, dirs_exist_ok=True, ignore=_ignore_secret_entries)
            kind = "dir"
        else:
            if _is_secret_asset_name(os.path.basename(src)):
                continue
            shutil.copy2(src, dst)
            kind = "file"
        files, total_bytes = _count_tree(dst)
        item = {"path": rel.replace(os.sep, "/"), "type": kind,
                "files": files, "bytes": total_bytes}
        if kind == "file":
            item["sha256"] = sha256_file(dst)
        details.append(item)
    return details


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_release(root: str, out_dir: str, platform_id: str | None = None) -> dict:
    root = os.path.abspath(root)
    out_dir = os.path.abspath(out_dir)
    if platform_id is None:
        platform_id = current_platform_id()
    p = _platform_by_id(platform_id)

    layout = check_layout(root)
    if not layout.get("ok"):
        raise BuildError(
            "发布布局不完整（缺少：%s）；请先补齐仓库静态资源或检查 --root" % ", ".join(layout.get("missing", []))
        )

    _validate_host_supports_platform(p)
    lm_root = _resolve_light_merge()
    clang = _find_clang()

    entry_rel = resolve_native_entry(root)
    entry_path = os.path.join(root, entry_rel)
    if not os.path.isfile(entry_path):
        raise BuildError("原生入口不存在：%s（%s）" % (entry_rel, entry_path))

    os.makedirs(out_dir, exist_ok=True)
    for d in RUNTIME_DIRS:
        os.makedirs(os.path.join(out_dir, d), exist_ok=True)
    asset_details = copy_static_assets(root, out_dir)

    artifact_name = p["artifact"]
    artifact_path = os.path.join(out_dir, artifact_name)

    # 让 native_stubs 可导入（脚本所在仓库的 native_stubs；--root 只影响资源与搜索路径）。
    script_repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for path in (script_repo, os.path.join(script_repo, "native_stubs")):
        if path not in sys.path:
            sys.path.insert(0, path)
    from native_stubs import dual_track as dt  # noqa: E402

    env_backup = {k: os.environ.get(k) for k in ("LIGHT_MERGE", "LIGHT_CLANG")}
    wrapper_dir = ""
    compile_started = time.monotonic()
    try:
        os.environ["LIGHT_MERGE"] = lm_root
        compile_clang = clang["path"]
        if p["os"] == "darwin" and p["arch"] != _host_arch_id():
            compile_clang, wrapper_dir = _make_arch_clang_wrapper(clang["path"], p["arch"])
        os.environ["LIGHT_CLANG"] = compile_clang
        search_paths = [str(x) for x in dt.native_leg_paths(repo=root, include_gate0=False)]
        produced = dt.compile_native_light(
            entry_path, artifact_path, search_paths=search_paths, optimize_level=0,
        )
        if not produced or not os.path.isfile(produced):
            raise BuildError(
                "light-merge 未产出可执行文件：entry=%s expected=%s produced=%r"
                % (entry_rel, artifact_path, produced)
            )
        if os.path.abspath(produced) != os.path.abspath(artifact_path):
            raise BuildError(
                "编译器产物路径与发布命名不一致：produced=%s expected=%s" % (produced, artifact_path)
            )
    except BuildError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise BuildError(
            "原生编译失败（platform=%s，entry=%s）：%s: %s\n"
            "请检查 LIGHT_MERGE=%s、LIGHT_CLANG=%s、clang=%s（%s）以及 light 编译器输出"
            % (platform_id, entry_rel, type(exc).__name__, exc, lm_root, compile_clang,
               clang["path"], clang["version"])
        ) from exc
    finally:
        compile_seconds = round(time.monotonic() - compile_started, 2)
        for key, val in env_backup.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        if wrapper_dir:
            shutil.rmtree(wrapper_dir, ignore_errors=True)

    # 清理编译器遗留的中间 IR（不把 .ll/.o 留在发布目录）。
    # Windows 上编译器按不带 .exe 的主名写 IR/目标文件（如 foo.ll / foo.o），
    # 只清理 artifact_path + ".ll" 会漏掉它们，因此同时清理去扩展名的主名。
    leftover_bases = {artifact_path}
    if artifact_path.lower().endswith(".exe"):
        leftover_bases.add(artifact_path[:-4])
    for leftover_base in leftover_bases:
        for suffix in (".ll", "_runtime.o", ".o"):
            try:
                if os.path.isfile(leftover_base + suffix):
                    os.remove(leftover_base + suffix)
            except OSError:
                pass

    artifact_abs = os.path.abspath(artifact_path)
    artifact_bytes = os.path.getsize(artifact_abs)
    artifact_sha = sha256_file(artifact_abs)
    built_at = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    manifest = {
        "schema": "lightharness-native-release/1",
        "ok": True,
        "platform": p["id"],
        "os": p["os"],
        "arch": p["arch"],
        "entry": entry_rel,
        "backend": p["backend"],
        "artifact": {
            "path": artifact_name,
            "absolute_path": artifact_abs,
            "bytes": artifact_bytes,
            "sha256": artifact_sha,
        },
        "artifact_path": artifact_abs,
        "artifact_file": artifact_name,
        "artifact_bytes": artifact_bytes,
        "artifact_sha256": artifact_sha,
        "static_assets": [a["path"] for a in asset_details],
        "static_asset_details": asset_details,
        "env_example": ENV_TEMPLATE,
        "secrets_bundled": False,
        "runtime_dirs": RUNTIME_DIRS,
        "clang": {
            "path": clang["path"],
            "version": clang["version"],
            "major": clang["major"],
            "compile_wrapper_arch": p["arch"] if wrapper_dir else None,
        },
        "clang_version": clang["version"],
        "light_merge": lm_root,
        "optimize_level": 0,
        "build_time_seconds": compile_seconds,
        "built_at": built_at,
    }
    manifest_path = os.path.join(out_dir, MANIFEST_NAME)
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    manifest["manifest_path"] = manifest_path
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="lightharness 原生发布布局校验、矩阵与构建")
    parser.add_argument("--root", default=None, help="仓库根目录（默认脚本上级目录）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--matrix", action="store_true", help="输出四平台构建矩阵")
    parser.add_argument("--check", action="store_true", help="校验发布布局（默认动作）")
    parser.add_argument("--prepare-layout", metavar="DIR", help="在目标目录准备 sessions/data 与发布清单")
    parser.add_argument("--build", action="store_true", help="真编译原生可执行文件并写发布清单")
    parser.add_argument("--platform", choices=[p["id"] for p in PLATFORMS], default=None,
                        help="--build 目标平台（缺省自动取当前平台）")
    parser.add_argument("--out-dir", metavar="DIR", default=None, help="--build 产物输出目录")
    args = parser.parse_args(argv)
    root = repo_root(args.root)
    if args.matrix:
        data = matrix()
    elif args.prepare_layout:
        data = prepare_layout(root, args.prepare_layout)
    elif args.build:
        if not args.out_dir:
            print("错误: 使用 --build 时必须指定 --out-dir <目录>", file=sys.stderr)
            return 2
        try:
            data = build_release(root, args.out_dir, args.platform)
        except BuildError as exc:
            print("错误: " + str(exc), file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print("OK build %s" % data["platform"])
            print("entry: %s" % data["entry"])
            print("artifact: %s (%d bytes, sha256 %s)" % (
                data["artifact_path"], data["artifact_bytes"], data["artifact_sha256"]))
            print("clang: %s" % data["clang_version"])
            print("manifest: %s" % data["manifest_path"])
        return 0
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
