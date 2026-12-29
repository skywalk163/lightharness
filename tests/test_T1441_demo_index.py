# -*- coding: utf-8 -*-
"""T-1441 验收：scripts/demo_index.py 演示件索引扫描。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_index.py"
PY = sys.executable


def _manifest(name: str, **extra) -> dict:
    data = {
        "name": name,
        "description": f"{name} 演示",
        "cmd": ["python", "run.py"],
        "smoke": ["python", "run.py", "--smoke"],
        "timeout_s": 20,
    }
    data.update(extra)
    return data


def _write(base: Path, rel: str, manifest: dict | str) -> Path:
    d = base / rel
    d.mkdir(parents=True, exist_ok=True)
    text = manifest if isinstance(manifest, str) else json.dumps(manifest, ensure_ascii=False)
    (d / "demo.json").write_text(text, encoding="utf-8")
    return d


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def test_index_two_good_one_bad_and_skips(tmp_path: Path):
    _write(tmp_path, "examples/alpha", _manifest("alpha-demo", schema_version=2,
                                                 params={"k": "v"}))
    _write(tmp_path, "examples/beta", _manifest("beta-demo"))
    _write(tmp_path, "examples/gamma", _manifest("gamma-demo", timeout_s="bad"))
    _write(tmp_path, ".git/hidden", _manifest("git-demo"))
    _write(tmp_path, "node_modules/pkg", _manifest("node-demo"))
    _write(tmp_path, "__pycache__/cache", _manifest("cache-demo"))
    _write(tmp_path, ".venv/venv", _manifest("venv-demo"))

    proc = run_cli("--root", tmp_path, "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["schema"] == "demo.index/v1"
    assert data["root"] == str(tmp_path.resolve())
    assert data["count"] == 3
    dirs = [d["dir"] for d in data["demos"]]
    assert dirs == sorted(dirs) == ["examples/alpha", "examples/beta", "examples/gamma"]
    by_dir = {d["dir"]: d for d in data["demos"]}
    assert by_dir["examples/alpha"]["ok"] is True
    assert by_dir["examples/alpha"]["name"] == "alpha-demo"
    assert by_dir["examples/alpha"]["manifest"] == "examples/alpha/demo.json"
    assert by_dir["examples/beta"]["ok"] is True
    assert by_dir["examples/gamma"]["ok"] is False
    assert by_dir["examples/gamma"]["errors"]


def test_bad_json_listed_not_abort(tmp_path: Path):
    _write(tmp_path, "a", _manifest("a"))
    _write(tmp_path, "b", "{broken json")
    proc = run_cli("--root", tmp_path, "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["count"] == 2
    assert [d["ok"] for d in data["demos"]] == [True, False]
    assert data["demos"][1]["errors"]


def test_markdown_default_and_out(tmp_path: Path):
    _write(tmp_path, "examples/one", _manifest("one-demo"))
    out_md = tmp_path / "index.md"
    proc = run_cli("--root", tmp_path, "--out", out_md)
    assert proc.returncode == 0
    assert "| one-demo |" in proc.stdout
    assert proc.stdout == out_md.read_text(encoding="utf-8")

    out_json = tmp_path / "sub" / "index.json"
    proc = run_cli("--root", tmp_path, "--json", "--out", out_json)
    assert proc.returncode == 0
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["count"] == 1
    assert proc.stdout.strip() == out_json.read_text(encoding="utf-8").strip()


def test_max_depth_and_missing_root(tmp_path: Path):
    _write(tmp_path, "a/b/c/d/e", _manifest("deep"))
    assert json.loads(run_cli("--root", tmp_path, "--json", "--max-depth", "2").stdout)["count"] == 0
    assert json.loads(run_cli("--root", tmp_path, "--json", "--max-depth", "6").stdout)["count"] == 1

    proc = run_cli("--root", tmp_path / "does-not-exist", "--json")
    assert proc.returncode != 0
    assert proc.stderr.strip()


def test_real_examples_scan():
    proc = run_cli("--root", ROOT / "examples", "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["count"] >= 1
    assert any(d["dir"] == "fde_demo" and d["ok"] for d in data["demos"])
