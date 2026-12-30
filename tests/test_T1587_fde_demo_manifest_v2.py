# -*- coding: utf-8 -*-
"""T-1587 既有 fde_demo 清单升 v2：examples/fde_demo/demo.json 静态 + CLI strict 验收。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "examples" / "fde_demo" / "demo.json"
DEMO_DIR = MANIFEST.parent
SCRIPT = ROOT / "scripts" / "demo_manifest.py"
PY = sys.executable


def _run(*args) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, timeout=120,
    )


def _load() -> dict:
    raw = MANIFEST.read_bytes()
    assert b"\r\n" not in raw, "demo.json 不应含 CRLF"
    assert raw.endswith(b"\n"), "demo.json 应以换行结尾"
    data = json.loads(raw.decode("utf-8"))
    assert isinstance(data, dict)
    return data


def test_manifest_is_schema_v2_with_expected_files():
    data = _load()
    assert data["schema_version"] == 2
    assert data["name"] == "fde-business-view-demo"
    assert data["description"].strip()
    assert data["cmd"] == ["python", "run_demo.py"]
    assert data["smoke"] == ["python", "run_demo.py", "--smoke"]
    assert data["timeout_s"] == 40
    files = data["expected_files"]
    assert isinstance(files, list) and files
    assert all(isinstance(x, str) and x.strip() for x in files)
    # expected_files 必须是实际存在文件（相对 demo 目录，不伪造 screenshot）
    for rel in files:
        assert (DEMO_DIR / rel).is_file(), f"expected_files 指向不存在文件：{rel}"
    assert not any(part.startswith("..") for rel in files for part in rel.split("/"))
    assert "screenshot" not in data
    # 既有 demo 行为文件保持兼容（demo.json 自身不列入 expected_files）
    assert "demo.json" not in files


def test_manifest_strict_cli_green():
    proc = _run("--strict", "--json", MANIFEST)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["schema_version"] == 2
    assert payload["errors"] == []
    # 目录形式同样通过
    proc2 = _run(DEMO_DIR, "--strict", "--json")
    assert proc2.returncode == 0, proc2.stdout + proc2.stderr
    assert json.loads(proc2.stdout)["ok"] is True


def test_manifest_migrate_v1_is_idempotent_on_v2():
    before = MANIFEST.read_bytes()
    proc = _run("--migrate-v1", MANIFEST, "--json")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["schema_version"] == 2
    assert payload["migrated"] is False
    assert payload["changed"] is False
    assert MANIFEST.read_bytes() == before, "已是 v2 时迁移应幂等不改写"


def test_manifest_non_strict_cli_still_green():
    proc = _run("--json", MANIFEST)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["schema_version"] == 2