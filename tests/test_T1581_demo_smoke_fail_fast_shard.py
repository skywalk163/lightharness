# -*- coding: utf-8 -*-
"""T-1581 验收：demo_smoke.py --all 的 --fail-fast / --shard i/n。"""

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


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_env(), timeout=120,
    )


def _make_demo(base: Path, rel: str, name: str, *, ok: bool = True,
               timeout_s: float = 10) -> Path:
    d = base / rel
    d.mkdir(parents=True, exist_ok=True)
    if ok:
        code = "print('DEMO_OK')"
    else:
        code = "import sys; print('DEMO_FAIL'); sys.exit(3)"
    (d / "demo.json").write_text(json.dumps({
        "name": name,
        "description": f"{name} 测试用演示件",
        "cmd": [PY, "-c", "print('CMD_OK')"],
        "smoke": [PY, "-c", code],
        "timeout_s": timeout_s,
    }, ensure_ascii=False), encoding="utf-8")
    (d / "expected.txt").write_text("DEMO_OK\n", encoding="utf-8")
    return d


def _dirs(summary: dict) -> list[str]:
    return [r["dir"] for r in summary["results"]]


def test_fail_fast_stops_after_first_failure(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "a_ok", "a-ok", ok=True)
    _make_demo(root, "b_bad", "b-bad", ok=False)
    _make_demo(root, "c_ok", "c-ok", ok=True)
    _make_demo(root, "d_ok", "d-ok", ok=True)
    proc = run_cli("--all", "--root", root, "--fail-fast", "--json")
    assert proc.returncode == 1, proc.stderr
    data = json.loads(proc.stdout.strip())
    assert data["schema"] == "demo.smoke.all/v1"
    assert data["stopped_early"] is True
    assert data["total"] == 2
    assert _dirs(data) == ["a_ok", "b_bad"]
    assert data["passed"] == 1 and data["failed"] == 1
    assert data["ok"] is False


def test_fail_fast_all_green_sets_stopped_early_false(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "a_ok", "a-ok")
    _make_demo(root, "b_ok", "b-ok")
    proc = run_cli("--all", "--root", root, "--fail-fast", "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout.strip())
    assert data["stopped_early"] is False
    assert data["total"] == 2
    assert _dirs(data) == ["a_ok", "b_ok"]


def test_fail_fast_compatible_with_jobs_out_junit(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "a_ok", "a-ok")
    _make_demo(root, "b_bad", "b-bad", ok=False)
    _make_demo(root, "c_ok", "c-ok")
    _make_demo(root, "d_ok", "d-ok")
    out = tmp_path / "summary.json"
    junit = tmp_path / "junit.xml"
    proc = run_cli("--all", "--root", root, "--fail-fast", "--jobs", "2",
                   "--junit-xml", junit, "--out", out, "--json")
    assert proc.returncode == 1, proc.stderr
    data = json.loads(proc.stdout.strip())
    assert data["stopped_early"] is True
    # jobs=2 按批执行：第一批 a_ok + b_bad 后即停，不再调度 c/d
    assert _dirs(data) == ["a_ok", "b_bad"]
    assert json.loads(out.read_text(encoding="utf-8")) == data
    xml = junit.read_text(encoding="utf-8")
    assert "a-ok" in xml and "b-bad" in xml
    assert "c-ok" not in xml and "d-ok" not in xml


def test_fail_fast_with_retries(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "a_bad", "a-bad", ok=False)
    _make_demo(root, "b_ok", "b-ok")
    proc = run_cli("--all", "--root", root, "--fail-fast", "--retries", "1",
                   "--json")
    assert proc.returncode == 1, proc.stderr
    data = json.loads(proc.stdout.strip())
    assert data["stopped_early"] is True
    assert data["total"] == 1
    assert data["attempts"] == {"a_bad": 2}
    assert data["results"][0]["attempts"] == 2


def test_fail_fast_with_filter_and_timeout(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "x_bad", "x-bad", ok=False)
    _make_demo(root, "x_ok", "x-ok")
    _make_demo(root, "y_ok", "y-ok")
    proc = run_cli("--all", "--root", root, "--fail-fast", "--filter", "x_",
                   "--timeout", "5", "--json")
    assert proc.returncode == 1, proc.stderr
    data = json.loads(proc.stdout.strip())
    assert data["filter"] == "x_"
    assert data["filtered_out"] == 1
    assert data["stopped_early"] is True
    assert _dirs(data) == ["x_bad"]


def test_shard_stable_round_robin_and_union(tmp_path: Path):
    root = tmp_path / "demos"
    for rel in ("a", "b", "c", "d", "e"):
        _make_demo(root, rel, f"{rel}-demo")

    p1 = run_cli("--all", "--root", root, "--shard", "1/2", "--json")
    p2 = run_cli("--all", "--root", root, "--shard", "2/2", "--json")
    assert p1.returncode == 0, p1.stderr
    assert p2.returncode == 0, p2.stderr
    d1 = json.loads(p1.stdout.strip())
    d2 = json.loads(p2.stdout.strip())
    assert _dirs(d1) == ["a", "c", "e"]
    assert _dirs(d2) == ["b", "d"]
    assert d1["shard"] == {"index": 1, "total": 2}
    assert d2["shard"] == {"index": 2, "total": 2}
    # 分片并集 = 全集，无重复，且顺序稳定（重复跑结果一致）
    again = json.loads(run_cli("--all", "--root", root, "--shard", "1/2",
                               "--json").stdout.strip())
    assert _dirs(again) == _dirs(d1)
    assert sorted(_dirs(d1) + _dirs(d2)) == ["a", "b", "c", "d", "e"]


def test_shard_1_of_1_runs_all_and_empty_shard_ok(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "a", "a-demo")
    _make_demo(root, "b", "b-demo")
    d_all = json.loads(run_cli("--all", "--root", root, "--shard", "1/1",
                               "--json").stdout.strip())
    assert _dirs(d_all) == ["a", "b"]
    d_empty = json.loads(run_cli("--all", "--root", root, "--shard", "3/4",
                                 "--json").stdout.strip())
    assert d_empty["total"] == 0 and d_empty["ok"] is True


def test_shard_with_filter_and_jobs(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "g1", "g1")
    _make_demo(root, "g2", "g2")
    _make_demo(root, "g3", "g3")
    _make_demo(root, "other", "other")
    proc = run_cli("--all", "--root", root, "--filter", "g", "--shard", "1/2",
                   "--jobs", "2", "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout.strip())
    assert _dirs(data) == ["g1", "g3"]
    assert data["filter"] == "g"
    assert data["filtered_out"] == 1


def test_shard_invalid_args_exit_2(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "a", "a-demo")
    for spec in ("0/2", "3/2", "1/0", "a/b", "1", "", "1/2/3", "-1/2"):
        proc = run_cli("--all", "--root", root, "--shard", spec)
        assert proc.returncode == 2, f"spec={spec!r} rc={proc.returncode}"
        assert proc.stderr.strip()
    # 仅 --all 可用
    demo = root / "a"
    proc = run_cli(demo, "--shard", "1/2")
    assert proc.returncode == 2
    proc = run_cli(demo, "--fail-fast")
    assert proc.returncode == 2


def test_v04_structure_unchanged_without_new_flags(tmp_path: Path):
    root = tmp_path / "demos"
    _make_demo(root, "a", "a-demo")
    _make_demo(root, "b", "b-demo", ok=False)
    proc = run_cli("--all", "--root", root, "--json")
    assert proc.returncode == 1, proc.stderr
    data = json.loads(proc.stdout.strip())
    assert set(data) == {"schema", "ok", "total", "passed", "failed", "results"}
    assert "stopped_early" not in data and "shard" not in data