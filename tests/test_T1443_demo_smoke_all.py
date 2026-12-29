# -*- coding: utf-8 -*-
"""T-1443 验收：scripts/demo_smoke.py --all 批量演示件冒烟校验。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_smoke.py"
PY = sys.executable


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _make_demo(base: Path, rel: str, name: str, smoke, *,
               timeout_s: float = 10, expected: str = "DEMO_OK") -> Path:
    d = base / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "demo.json").write_text(json.dumps({
        "name": name,
        "description": f"{name} 测试用演示件",
        "cmd": [PY, "-c", "print('CMD_OK')"],
        "smoke": smoke,
        "timeout_s": timeout_s,
    }, ensure_ascii=False), encoding="utf-8")
    (d / "expected.txt").write_text(expected + "\n", encoding="utf-8")
    return d


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_env(), timeout=120,
    )


def test_all_mixed_results_and_exit_code(tmp_path: Path):
    _make_demo(tmp_path, "examples/alpha", "alpha-demo",
               [PY, "-c", "print('DEMO_OK')"])
    _make_demo(tmp_path, "examples/beta", "beta-demo",
               [PY, "-c", "print('DEMO_OK')"])
    _make_demo(tmp_path, "examples/gamma", "gamma-demo",
               [PY, "-c", "import sys; print('BAD'); sys.exit(3)"])
    _make_demo(tmp_path, ".git/hidden", "hidden-demo",
               [PY, "-c", "import sys; sys.exit(9)"])
    _make_demo(tmp_path, "node_modules/pkg", "node-demo",
               [PY, "-c", "import sys; sys.exit(9)"])

    out = tmp_path / "summary.json"
    proc = run_cli("--all", "--root", tmp_path, "--json", "--out", out)
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert data == json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == "demo.smoke.all/v1"
    assert (data["ok"], data["total"], data["passed"], data["failed"]) == (False, 3, 2, 1)
    dirs = [r["dir"] for r in data["results"]]
    assert dirs == sorted(dirs) == ["examples/alpha", "examples/beta", "examples/gamma"]
    by_dir = {r["dir"]: r for r in data["results"]}
    assert by_dir["examples/alpha"]["ok"] is True
    assert by_dir["examples/alpha"]["reason"] == "ok"
    assert by_dir["examples/alpha"]["exit_code"] == 0
    assert by_dir["examples/alpha"]["demo"] == "alpha-demo"
    assert isinstance(by_dir["examples/alpha"]["duration_ms"], int)
    assert by_dir["examples/gamma"]["ok"] is False
    assert by_dir["examples/gamma"]["reason"] == "exit_code"
    assert by_dir["examples/gamma"]["exit_code"] == 3


def test_all_timeout_counts_as_failed(tmp_path: Path):
    _make_demo(tmp_path, "ok_demo", "ok-demo",
               [PY, "-c", "print('DEMO_OK')"])
    _make_demo(tmp_path, "slow_demo", "slow-demo",
               [PY, "-u", "-c", "import time; time.sleep(30)"], timeout_s=1)
    proc = run_cli("--all", "--root", tmp_path, "--json", "--timeout-s", "10")
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert (data["total"], data["passed"], data["failed"], data["ok"]) == (2, 1, 1, False)
    slow = next(r for r in data["results"] if r["dir"] == "slow_demo")
    assert slow["reason"] == "timeout"
    assert slow["ok"] is False


def test_all_success_and_empty_root(tmp_path: Path):
    _make_demo(tmp_path, "d1", "one", [PY, "-c", "print('DEMO_OK')"])
    _make_demo(tmp_path, "d2", "two", [PY, "-c", "print('DEMO_OK')"])
    proc = run_cli("--all", "--root", tmp_path, "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert (data["ok"], data["total"], data["passed"], data["failed"]) == (True, 2, 2, 0)
    assert all(r["reason"] == "ok" for r in data["results"])

    empty = tmp_path / "empty"
    empty.mkdir()
    proc = run_cli("--all", "--root", empty, "--json")
    assert proc.returncode == 0
    assert json.loads(proc.stdout) == {
        "schema": "demo.smoke.all/v1", "ok": True, "total": 0,
        "passed": 0, "failed": 0, "results": [],
    }


def test_all_bad_manifest_and_missing_root(tmp_path: Path, capsys):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "demo.json").write_text("{bad json", encoding="utf-8")
    proc = run_cli("--all", "--root", tmp_path, "--json")
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert data["total"] == 1 and data["failed"] == 1
    assert "manifest_error" in data["results"][0]["reason"]

    proc = run_cli("--all", "--root", tmp_path / "missing", "--json")
    assert proc.returncode != 0
    assert proc.stderr.strip()

    proc = run_cli("--all", "--root", tmp_path)
    assert proc.returncode == 1
    assert "[demo_smoke --all]" in proc.stdout


def test_all_real_examples():
    proc = run_cli("--all", "--root", ROOT / "examples", "--json", "--timeout-s", "40")
    assert proc.returncode == 0, proc.stdout
    data = json.loads(proc.stdout)
    assert data["schema"] == "demo.smoke.all/v1"
    assert data["total"] >= 1
    assert any(r["dir"] == "fde_demo" and r["ok"] for r in data["results"])
