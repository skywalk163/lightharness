# -*- coding: utf-8 -*-
"""T-1583 验收：demo_manifest.py --migrate-v1 <demo.json> [--out] [--dry-run]。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_manifest.py"
PY = sys.executable


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_env(), timeout=120,
    )


def _v1_manifest(name: str = "demo", **extra) -> dict:
    data = {
        "name": name,
        "description": f"{name} 演示",
        "cmd": ["python", "run.py"],
        "smoke": ["python", "run.py", "--smoke"],
        "timeout_s": 20,
    }
    data.update(extra)
    return data


def _make_demo(base: Path, rel: str = "demo", manifest=None, *,
               extra_files: dict[str, str] | None = None) -> Path:
    d = base / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "demo.json").write_text(
        json.dumps(manifest or _v1_manifest(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (d / "README.md").write_text("# demo\n", encoding="utf-8")
    files = {"run.py": "print('DEMO_OK')\n", "expected.txt": "DEMO_OK\n"}
    if extra_files:
        files.update(extra_files)
    for rel_file, content in files.items():
        fp = d / rel_file
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    return d


def test_migrate_v1_in_place_fills_expected_files(tmp_path: Path):
    d = _make_demo(tmp_path, extra_files={"out/report.json": "{}\n"})
    proc = run_cli("--migrate-v1", d / "demo.json", "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["schema_version"] == 2
    assert payload["migrated"] is True
    assert payload["changed"] is True
    assert payload["dry_run"] is False
    assert payload["written"] is True
    assert payload["errors"] == []
    assert payload["expected_files"] == [
        "expected.txt", "out/report.json", "run.py"]
    assert payload["out"] == str(d / "demo.json")

    migrated = json.loads((d / "demo.json").read_text(encoding="utf-8"))
    assert migrated["schema_version"] == 2
    assert migrated["expected_files"] == [
        "expected.txt", "out/report.json", "run.py"]
    assert "screenshot" not in migrated  # 不伪造 screenshot
    raw = (d / "demo.json").read_bytes()
    assert b"\r\n" not in raw and raw.endswith(b"\n")
    # 迁移后可通过 strict 校验且是合法 v2
    chk = run_cli(d, "--json", "--strict")
    assert chk.returncode == 0, chk.stdout
    assert json.loads(chk.stdout)["schema_version"] == 2


def test_migrate_v1_out_file_leaves_original_untouched(tmp_path: Path):
    d = _make_demo(tmp_path)
    original = (d / "demo.json").read_text(encoding="utf-8")
    out = tmp_path / "migrated" / "demo.json"
    proc = run_cli("--migrate-v1", d / "demo.json", "--out", out, "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["written"] is True
    assert payload["out"] == str(out)
    assert (d / "demo.json").read_text(encoding="utf-8") == original
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema_version"] == 2
    assert set(data["expected_files"]) == {"expected.txt", "run.py"}


def test_migrate_v1_dry_run_writes_nothing(tmp_path: Path):
    d = _make_demo(tmp_path)
    before = (d / "demo.json").read_bytes()
    out = tmp_path / "should_not_exist.json"
    proc = run_cli("--migrate-v1", d / "demo.json", "--dry-run", "--out", out,
                   "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["dry_run"] is True
    assert payload["written"] is False
    assert payload["migrated"] is True
    assert payload["expected_files"] == ["expected.txt", "run.py"]
    assert (d / "demo.json").read_bytes() == before
    assert not out.exists()
    # 原地 dry-run 也不改文件
    proc2 = run_cli("--migrate-v1", d / "demo.json", "--dry-run")
    assert proc2.returncode == 0, proc2.stderr
    assert (d / "demo.json").read_bytes() == before


def test_migrate_v2_idempotent(tmp_path: Path):
    manifest = _v1_manifest("v2-demo", schema_version=2,
                            expected_files=["expected.txt"])
    d = _make_demo(tmp_path, manifest=manifest)
    before = (d / "demo.json").read_text(encoding="utf-8")
    proc = run_cli("--migrate-v1", d / "demo.json", "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["schema_version"] == 2
    assert payload["migrated"] is False
    assert payload["changed"] is False
    assert payload["written"] is False
    assert payload["expected_files"] == ["expected.txt"]
    assert (d / "demo.json").read_text(encoding="utf-8") == before
    # 再跑一次仍然稳定
    proc2 = run_cli("--migrate-v1", d / "demo.json", "--json")
    assert proc2.returncode == 0
    assert json.loads(proc2.stdout)["migrated"] is False
    # --out 明确要求副本时写出同内容
    out = tmp_path / "copy.json"
    proc3 = run_cli("--migrate-v1", d / "demo.json", "--out", out, "--json")
    assert proc3.returncode == 0
    assert json.loads(proc3.stdout)["written"] is True
    assert json.loads(out.read_text(encoding="utf-8"))["schema_version"] == 2


def test_migrate_merges_existing_expected_files_no_dup(tmp_path: Path):
    manifest = _v1_manifest("merge-demo", expected_files=["expected.txt", "custom.txt"])
    d = _make_demo(tmp_path, manifest=manifest,
                   extra_files={"custom.txt": "x\n"})
    proc = run_cli("--migrate-v1", d / "demo.json", "--json")
    assert proc.returncode == 0, proc.stderr
    expected = json.loads(proc.stdout)["expected_files"]
    assert expected == ["expected.txt", "custom.txt", "run.py"]
    assert len(expected) == len(set(expected))


def test_migrate_only_manifest_and_readme_no_fabrication(tmp_path: Path):
    d = tmp_path / "bare"
    d.mkdir()
    (d / "demo.json").write_text(
        json.dumps(_v1_manifest("bare-demo"), ensure_ascii=False), encoding="utf-8")
    (d / "README.md").write_text("# bare\n", encoding="utf-8")
    proc = run_cli("--migrate-v1", d / "demo.json", "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["migrated"] is True
    assert payload["expected_files"] == []
    data = json.loads((d / "demo.json").read_text(encoding="utf-8"))
    assert data["schema_version"] == 2
    assert data["expected_files"] == []
    assert "screenshot" not in data


def test_migrate_bad_inputs_exit_2(tmp_path: Path):
    proc = run_cli("--migrate-v1", tmp_path / "nope" / "demo.json")
    assert proc.returncode == 2
    assert proc.stderr.strip()

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    proc = run_cli("--migrate-v1", bad, "--json")
    assert proc.returncode == 2
    assert json.loads(proc.stdout)["ok"] is False
    assert proc.stderr.strip()

    d = tmp_path / "invalid"
    d.mkdir()
    (d / "demo.json").write_text(
        json.dumps({"name": "x", "description": "d"}), encoding="utf-8")
    proc = run_cli("--migrate-v1", d / "demo.json")
    assert proc.returncode == 2
    assert proc.stderr.strip()

    proc = run_cli("--migrate-v1", d / "demo.json", d)
    assert proc.returncode == 2
    proc = run_cli(d, "--out", tmp_path / "x.json")
    assert proc.returncode == 2
    proc = run_cli(d, "--dry-run")
    assert proc.returncode == 2


def test_migrate_real_example_copy_passes_strict(tmp_path: Path):
    src = ROOT / "examples" / "fde_demo"
    dst = tmp_path / "fde_demo"
    shutil.copytree(src, dst)
    proc = run_cli("--migrate-v1", dst / "demo.json", "--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    # T-1587 后真实样例已是 v2：migrate 幂等（不再变更）且 expected_files 仍齐备
    assert payload["migrated"] is False
    files = payload["expected_files"]
    assert "run_demo.py" in files and "expected.txt" in files
    assert "demo.json" not in files and "README.md" not in files
    data = json.loads((dst / "demo.json").read_text(encoding="utf-8"))
    assert data["schema_version"] == 2
    assert "screenshot" not in data
    chk = run_cli(dst, "--strict", "--json")
    assert chk.returncode == 0, chk.stdout