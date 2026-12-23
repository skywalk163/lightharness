# -*- coding: utf-8 -*-
"""T-1248 门禁：build_native_release.py --build 原生发布构建管线。

用临时仓库根 + 假 light 编译器/假 clang 验证：
  - 产物、静态资源、运行目录、manifest 齐全，sha256/字节数一致；
  - 源树中的 .env 与常见密钥文件绝不打包；
  - 缺少 LIGHT_MERGE / LIGHT_CLANG / clang 版本过低 / 编译失败时非零退出且错误可操作；
  - --check / --matrix 旧行为不回归。
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(ROOT, "scripts", "build_native_release.py")


def _host_platform_id():
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "darwin":
        os_id = "darwin"
    elif system == "windows":
        os_id = "windows"
    elif system == "linux":
        os_id = "linux"
    else:
        os_id = system
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    return "%s-%s" % (os_id, arch)


ARTIFACT_BY_PLATFORM = {
    "windows-x64": "lightharness-windows-x64.exe",
    "linux-x64": "lightharness-linux-x64",
    "darwin-arm64": "lightharness-darwin-arm64",
    "darwin-x64": "lightharness-darwin-x64",
}


def _write(path, text=None, data=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if data is not None else "w"
    kwargs = {} if data is not None else {"encoding": "utf-8"}
    with open(path, mode, **kwargs) as f:
        f.write(data if data is not None else text)


def _make_fake_toolchain(tmp_path, clang_version="clang version 15.0.0", compile_error=False):
    light = tmp_path / "fake_light"
    _write(str(light / "src" / "__init__.py"), "")
    _write(str(light / "src" / "llvm" / "__init__.py"), "")
    compiler_body = '''# fake light compiler for T-1248 build pipeline tests
# 含 T-1243 标记 clang_ir_compat_flags 以通过 LIGHT_MERGE 校验
clang_ir_compat_flags = lambda path: []

def compile_light_typed(source_path, output_path=None, verbose=False, optimize_level=0,
                        search_paths=None, **kwargs):
''' + ("    raise RuntimeError('simulated compiler failure')\n" if compile_error else
      "    with open(output_path, 'wb') as f:\n"
      "        f.write(b'\\x7fELF' + b'FAKE-NATIVE-BINARY' * 128)\n"
      "    with open(output_path + '.ll', 'w', encoding='utf-8') as f:\n"
      "        f.write('; simulated leftover IR\\n')\n"
      "    return output_path\n")
    _write(str(light / "src" / "llvm" / "compiler.py"), compiler_body)
    _write(str(light / "stdlib" / "占位.light"), "# fake stdlib\n")

    clang = tmp_path / "fake_clang"
    _write(str(clang), "#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then\n  echo '%s'\n  exit 0\nfi\nexit 0\n" % clang_version)
    os.chmod(str(clang), os.stat(str(clang)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return light, clang


def _make_release_root(tmp_path):
    root = tmp_path / "release_root"
    _write(str(root / "src" / "总入口.light"), "# stub entry\n")
    _write(str(root / "src" / "原生入口.light"),
           '设 产物入口模块 为 "examples/运行Web服务器.light"\n')
    _write(str(root / "stdlib" / "占位.light"), "# stub stdlib\n")
    _write(str(root / "examples" / "运行Web服务器.light"), "# stub web entry\n")
    _write(str(root / "webui" / "index.html"), "<html>BUILD_1248</html>\n")
    _write(str(root / "webui" / ".env"), "OPENAI_API_KEY=SECRET_IN_WEBUI\n")
    _write(str(root / "webui" / "secret.key"), "PRIVATE KEY\n")
    _write(str(root / "profiles" / "default.json"), '{"name": "default"}\n')
    _write(str(root / "profiles" / ".env.local"), "DEEPSEEK_API_KEY=SECRET_LOCAL\n")
    _write(str(root / "agents" / "helper.txt"), "agent\n")
    _write(str(root / "docs" / "原生编译_门面适配规范.md"), "# 门面规范\n")
    _write(str(root / ".env.example"), "OPENAI_API_KEY=\n")
    _write(str(root / ".env"), "OPENAI_API_KEY=SECRET_ROOT\n")
    return root


def _run(*args, env=None):
    full_env = os.environ.copy()
    for key in ("LIGHT_MERGE", "LIGHT_CLANG"):
        full_env.pop(key, None)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        cwd=ROOT, env=full_env, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )


def _build_env(light, clang):
    return {"LIGHT_MERGE": str(light), "LIGHT_CLANG": str(clang)}


def test_build_produces_artifact_assets_and_verifiable_manifest(tmp_path):
    root = _make_release_root(tmp_path)
    light, clang = _make_fake_toolchain(tmp_path)
    out = tmp_path / "dist"
    pid = _host_platform_id()
    proc = _run("--build", "--root", str(root), "--platform", pid,
                "--out-dir", str(out), "--json", env=_build_env(light, clang))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    manifest_path = out / "native-release-manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest == {k: v for k, v in data.items() if k != "manifest_path"}
    assert manifest["ok"] is True
    assert manifest["platform"] == pid
    assert manifest["entry"] == "examples/运行Web服务器.light"
    assert manifest["backend"] == "light-native"
    assert manifest["secrets_bundled"] is False
    assert manifest["runtime_dirs"] == ["sessions", "data"]
    assert "15.0.0" in manifest["clang_version"]
    assert manifest["built_at"].endswith("Z")

    artifact_name = ARTIFACT_BY_PLATFORM[pid]
    artifact = out / artifact_name
    assert artifact.is_file()
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    size = artifact.stat().st_size
    assert manifest["artifact"]["path"] == artifact_name
    assert manifest["artifact"]["bytes"] == size == manifest["artifact_bytes"]
    assert manifest["artifact"]["sha256"] == digest == manifest["artifact_sha256"]
    assert os.path.abspath(manifest["artifact_path"]) == os.path.abspath(str(artifact))
    assert manifest["artifact"]["absolute_path"] == os.path.abspath(str(artifact))

    for rel in ("webui/index.html", "profiles/default.json", "agents/helper.txt",
                ".env.example", "docs/原生编译_门面适配规范.md"):
        assert (out / rel).is_file(), rel
    assert (out / "sessions").is_dir() and (out / "data").is_dir()
    assert not (out / artifact_name).with_suffix(".ll").exists()
    assert not (out / (artifact_name + ".ll")).exists()
    assert {"webui", "profiles", "agents", ".env.example",
            "docs/原生编译_门面适配规范.md"}.issubset(set(manifest["static_assets"]))
    assert {d["path"] for d in manifest["static_asset_details"]} >= {"webui", "profiles", "agents"}

    # 绝不打包 .env 或密钥文件（根目录 .env、webui/.env、.env.local、secret.key）
    assert not (out / ".env").exists()
    assert not (out / "webui" / ".env").exists()
    assert not (out / "profiles" / ".env.local").exists()
    assert not (out / "webui" / "secret.key").exists()
    all_names = []
    for base, _dirs, names in os.walk(out):
        all_names.extend(names)
    assert ".env" not in all_names
    assert ".env.local" not in all_names
    assert "secret.key" not in all_names


def test_build_default_platform_auto_detects_current_host(tmp_path):
    root = _make_release_root(tmp_path)
    light, clang = _make_fake_toolchain(tmp_path)
    out = tmp_path / "dist_auto"
    proc = _run("--build", "--root", str(root), "--out-dir", str(out),
                env=_build_env(light, clang))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "OK build " + _host_platform_id() in proc.stdout
    manifest = json.loads((out / "native-release-manifest.json").read_text(encoding="utf-8"))
    assert manifest["platform"] == _host_platform_id()


def test_build_missing_light_merge_fails_actionably(tmp_path):
    root = _make_release_root(tmp_path)
    _light, clang = _make_fake_toolchain(tmp_path)
    out = tmp_path / "dist_missing_lm"
    env = {"LIGHT_CLANG": str(clang)}  # 故意不设 LIGHT_MERGE
    proc = _run("--build", "--root", str(root), "--platform", _host_platform_id(),
                "--out-dir", str(out), env=env)
    assert proc.returncode != 0
    text = proc.stdout + proc.stderr
    assert "LIGHT_MERGE" in text and "请设置" in text
    assert not (out / "native-release-manifest.json").exists()


def test_build_bad_light_clang_and_old_clang_fail_actionably(tmp_path):
    root = _make_release_root(tmp_path)
    light, _clang = _make_fake_toolchain(tmp_path)
    out = tmp_path / "dist_bad_clang"
    env = {"LIGHT_MERGE": str(light), "LIGHT_CLANG": str(tmp_path / "no_such_clang")}
    proc = _run("--build", "--root", str(root), "--platform", _host_platform_id(),
                "--out-dir", str(out), env=env)
    assert proc.returncode != 0
    text = proc.stdout + proc.stderr
    assert "LIGHT_CLANG" in text and "不存在" in text

    _old_light, old_clang = _make_fake_toolchain(tmp_path / "old", clang_version="Apple clang version 13.1.6")
    out2 = tmp_path / "dist_old_clang"
    proc2 = _run("--build", "--root", str(root), "--platform", _host_platform_id(),
                 "--out-dir", str(out2),
                 env={"LIGHT_MERGE": str(light), "LIGHT_CLANG": str(old_clang)})
    assert proc2.returncode != 0
    text2 = proc2.stdout + proc2.stderr
    assert "clang 版本不满足" in text2 and ">= 14" in text2
    assert not (out2 / "native-release-manifest.json").exists()


def test_build_compiler_failure_is_reported_without_manifest(tmp_path):
    root = _make_release_root(tmp_path)
    light, clang = _make_fake_toolchain(tmp_path, compile_error=True)
    out = tmp_path / "dist_fail"
    proc = _run("--build", "--root", str(root), "--platform", _host_platform_id(),
                "--out-dir", str(out), env=_build_env(light, clang))
    assert proc.returncode != 0
    text = proc.stdout + proc.stderr
    assert "原生编译失败" in text
    assert "LIGHT_MERGE" in text and "LIGHT_CLANG" in text
    assert not (out / "native-release-manifest.json").exists()


def test_build_requires_out_dir_and_rejects_other_host_os(tmp_path):
    root = _make_release_root(tmp_path)
    light, clang = _make_fake_toolchain(tmp_path)
    proc = _run("--build", "--root", str(root), "--platform", _host_platform_id(),
                env=_build_env(light, clang))
    assert proc.returncode == 2
    assert "--out-dir" in proc.stdout + proc.stderr

    host = _host_platform_id()
    other = "windows-x64" if not host.startswith("windows") else "linux-x64"
    out = tmp_path / "dist_cross"
    proc2 = _run("--build", "--root", str(root), "--platform", other,
                 "--out-dir", str(out), env=_build_env(light, clang))
    assert proc2.returncode != 0
    text2 = proc2.stdout + proc2.stderr
    assert "不能在当前主机" in text2 and other in text2
    assert not (out / "native-release-manifest.json").exists()


def test_check_and_matrix_behavior_not_regressed():
    proc = _run("--check", "--json")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert data["entry"] == "src/总入口.light"
    assert data["native_entry"] == "examples/运行Web服务器.light"
    assert data["health_endpoint"] == "/api/health"

    proc_m = _run("--matrix")
    assert proc_m.returncode == 0
    m = json.loads(proc_m.stdout)
    assert [p["id"] for p in m["platforms"]] == [
        "windows-x64", "linux-x64", "darwin-arm64", "darwin-x64"]
