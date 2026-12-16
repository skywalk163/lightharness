# -*- coding: utf-8 -*-
"""T-0938 门禁：原生发布布局脚本、四平台矩阵与分发文档。"""
from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(ROOT, "scripts", "build_native_release.py")
DOC = os.path.join(ROOT, "docs", "native_phase3_distribution.md")


def _run(*args):
    proc = subprocess.run(
        [sys.executable, SCRIPT, *args],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    )
    return proc


def test_distribution_script_check_and_manifest():
    assert os.path.isfile(SCRIPT)
    proc = _run("--check", "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert data["entry"] == "src/总入口.light"
    assert data["env_policy"]["env_relative_to_artifact"] is True
    assert data["env_policy"]["secrets_bundled"] is False
    assert data["runtime_dirs"] == ["sessions", "data"]
    assert data["health_endpoint"] == "/api/health"
    assert "--unsafe-allow-tools" in data["cli_args"]
    assert {"webui", "profiles", "agents"}.issubset(set(data["static_assets"]))


def test_distribution_matrix_has_four_platforms():
    proc = _run("--matrix")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    ids = [p["id"] for p in data["platforms"]]
    assert ids == ["windows-x64", "linux-x64", "darwin-arm64", "darwin-x64"]
    for p in data["platforms"]:
        assert p["artifact"] and p["os"] and p["arch"] and p["backend"]


def test_prepare_layout_creates_runtime_dirs_and_manifest(tmp_path):
    target = tmp_path / "release"
    proc = _run("--prepare-layout", str(target))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (target / "sessions").is_dir()
    assert (target / "data").is_dir()
    manifest = target / "native-release-manifest.json"
    assert manifest.is_file()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["ok"] is True
    assert data["runtime_dirs"] == ["sessions", "data"]


def test_distribution_doc_covers_required_layout_and_cli_health():
    text = open(DOC, encoding="utf-8").read()
    for token in ("webui", "profiles", "agents", ".env", "产物目录", "sessions", "data",
                  "自建", "--unsafe-allow-tools", "--port", "--host", "--data-dir",
                  "--sessions-dir", "GET /api/health", "windows-x64", "linux-x64",
                  "darwin-arm64", "darwin-x64", "build_native_release.py",
                  "Nuitka", "Schannel"):
        assert token in text, f"分发文档缺少要素：{token}"
    assert "不伪报" in text or "待 T-0934" in text