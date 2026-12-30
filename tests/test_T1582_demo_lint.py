# -*- coding: utf-8 -*-
"""T-1582 验收：scripts/demo_lint.py --root examples [--strict]。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINT = ROOT / "scripts" / "demo_lint.py"
PY = sys.executable


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run_lint(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(LINT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_env(), timeout=120,
    )


def _manifest(name: str = "demo", **extra) -> dict:
    data = {
        "name": name,
        "description": f"{name} 演示",
        "cmd": ["python", "run.py"],
        "smoke": ["python", "run.py", "--smoke"],
        "timeout_s": 20,
    }
    data.update(extra)
    return data


def _write_demo(base: Path, rel: str, manifest, *, readme: bool = True) -> Path:
    d = base / rel
    d.mkdir(parents=True, exist_ok=True)
    if isinstance(manifest, str):
        (d / "demo.json").write_text(manifest, encoding="utf-8")
    else:
        (d / "demo.json").write_text(
            json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    if readme:
        (d / "README.md").write_text(f"# {rel}\n", encoding="utf-8")
    return d


def test_clean_demo_lint_ok_json_shape(tmp_path: Path):
    root = tmp_path / "demos"
    _write_demo(root, "alpha", _manifest(
        "alpha-demo", expected_files=["out/demo.txt"]))
    (root / "alpha" / "out").mkdir()
    (root / "alpha" / "out" / "demo.txt").write_text("ok\n", encoding="utf-8")
    proc = run_lint("--root", root, "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data == {
        "schema": "demo.lint/v1",
        "ok": True,
        "checked": 1,
        "issues": [],
    }


def test_manifest_invalid_reports_error(tmp_path: Path):
    root = tmp_path / "demos"
    _write_demo(root, "bad", {"name": "bad-demo", "description": "d"})
    proc = run_lint("--root", root, "--json")
    assert proc.returncode == 1, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is False and data["checked"] == 1
    codes = [i["code"] for i in data["issues"]]
    assert "manifest_invalid" in codes
    issue = next(i for i in data["issues"] if i["code"] == "manifest_invalid")
    assert issue["level"] == "error"
    assert issue["demo"] == "bad-demo"
    assert any("cmd" in i["detail"] for i in data["issues"])


def test_bad_json_reports_manifest_invalid(tmp_path: Path):
    root = tmp_path / "demos"
    _write_demo(root, "broken", "{not json")
    proc = run_lint("--root", root, "--json")
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert data["checked"] == 1
    assert data["issues"][0]["code"] == "manifest_invalid"


def test_path_traversal_detected(tmp_path: Path):
    root = tmp_path / "demos"
    _write_demo(root, "t1", _manifest(
        "t1", expected_files=["../outside.txt"]))
    _write_demo(root, "t2", _manifest(
        "t2", expected_files=["/etc/passwd"]))
    _write_demo(root, "t3", _manifest(
        "t3", screenshot="../shot.png"))
    _write_demo(root, "t4", _manifest(
        "t4", fixtures=["C:\\abs\\fixture.json"]))
    proc = run_lint("--root", root, "--json")
    assert proc.returncode == 1, proc.stderr
    data = json.loads(proc.stdout)
    assert data["checked"] == 4
    traversal = [i for i in data["issues"] if i["code"] == "path_traversal"]
    assert len(traversal) == 4
    assert all(i["level"] == "error" for i in traversal)
    assert {i["demo"] for i in traversal} == {"t1", "t2", "t3", "t4"}


def test_external_link_warn_and_strict_exit_1(tmp_path: Path):
    root = tmp_path / "demos"
    _write_demo(root, "ext", _manifest(
        "ext-demo", screenshot="https://example.com/preview.png"))
    proc = run_lint("--root", root, "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert data["checked"] == 1
    assert len(data["issues"]) == 1
    issue = data["issues"][0]
    assert issue["code"] == "external_link"
    assert issue["level"] == "warn"
    assert issue["demo"] == "ext-demo"

    proc_strict = run_lint("--root", root, "--strict", "--json")
    assert proc_strict.returncode == 1
    strict_data = json.loads(proc_strict.stdout)
    assert strict_data["ok"] is False
    assert strict_data["issues"] == data["issues"]


def test_missing_readme_detected(tmp_path: Path):
    root = tmp_path / "demos"
    _write_demo(root, "noreadme", _manifest("noreadme-demo"), readme=False)
    proc = run_lint("--root", root, "--json")
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert any(i["code"] == "missing_readme" and i["level"] == "error"
               and i["demo"] == "noreadme-demo" for i in data["issues"])
    # 小写 readme.md 也算存在
    (root / "noreadme" / "readme.md").write_text("# r\n", encoding="utf-8")
    proc2 = run_lint("--root", root, "--json")
    assert proc2.returncode == 0, proc2.stdout
    assert json.loads(proc2.stdout)["issues"] == []


def test_expected_files_missing_detected(tmp_path: Path):
    root = tmp_path / "demos"
    d = _write_demo(root, "ef", _manifest(
        "ef-demo", expected_files=["out/report.json", "out/*.log"]))
    proc = run_lint("--root", root, "--json")
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    missing = [i for i in data["issues"] if i["code"] == "expected_file_missing"]
    assert len(missing) == 2
    assert all(i["level"] == "error" for i in missing)
    # 补齐文件后通过（含通配）
    (d / "out").mkdir()
    (d / "out" / "report.json").write_text("{}", encoding="utf-8")
    (d / "out" / "a.log").write_text("x\n", encoding="utf-8")
    proc2 = run_lint("--root", root, "--json")
    assert proc2.returncode == 0, proc2.stdout
    assert json.loads(proc2.stdout)["issues"] == []


def test_root_missing_or_bad_args_exit_2(tmp_path: Path):
    proc = run_lint("--root", tmp_path / "nope")
    assert proc.returncode == 2
    assert proc.stderr.strip()


def test_repo_examples_root_passes_strict(tmp_path: Path):
    proc = run_lint("--root", ROOT / "examples", "--strict", "--json")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    assert data["schema"] == "demo.lint/v1"
    assert data["ok"] is True
    assert data["checked"] >= 1
    assert data["issues"] == []


def test_human_readable_output(tmp_path: Path):
    root = tmp_path / "demos"
    _write_demo(root, "noreadme", _manifest("noreadme-demo"), readme=False)
    proc = run_lint("--root", root)
    assert proc.returncode == 1
    assert "ok=False" in proc.stdout
    assert "missing_readme" in proc.stdout