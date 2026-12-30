# -*- coding: utf-8 -*-
"""T-1584 验收：demo_index.py --format md [--out FILE]。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_index.py"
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


def _manifest(name: str, description: str = None, **extra) -> dict:
    data = {
        "name": name,
        "description": f"{name} 演示" if description is None else description,
        "cmd": ["python", "run.py"],
        "smoke": ["python", "run.py", "--smoke"],
        "timeout_s": 20,
    }
    data.update(extra)
    return data


def _write_demo(base: Path, rel: str, manifest: dict) -> Path:
    d = base / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "demo.json").write_text(json.dumps(manifest, ensure_ascii=False),
                                 encoding="utf-8")
    return d


def test_format_md_table_columns_and_rows(tmp_path: Path):
    _write_demo(tmp_path, "examples/alpha", _manifest("alpha-demo", "甲演示"))
    _write_demo(tmp_path, "examples/beta", _manifest("beta-demo", "乙演示"))
    bad = tmp_path / "examples" / "broken"
    bad.mkdir(parents=True)
    (bad / "demo.json").write_text("{bad json", encoding="utf-8")
    proc = run_cli("--root", tmp_path, "--format", "md")
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert lines[0] == "| name | dir | description | ok |"
    assert lines[1] == "|---|---|---|---|"
    assert len(lines) == 5
    assert lines[2] == "| alpha-demo | examples/alpha | 甲演示 | true |"
    assert lines[3] == "| beta-demo | examples/beta | 乙演示 | true |"
    assert lines[4] == "| - | examples/broken | - | false |"


def test_format_md_escapes_pipe_and_newlines(tmp_path: Path):
    _write_demo(tmp_path, "d1", _manifest(
        "pipe|name", "第一行\n第二行|含竖线\r\n第三行"))
    _write_demo(tmp_path, "d2", _manifest("normal", "普通描述"))
    proc = run_cli("--root", tmp_path, "--format", "md")
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    # 每个 demo 一行，换行不得把表格拆断
    assert len(lines) == 4
    row = lines[2]
    assert "pipe\\|name" in row
    assert "第一行<br>第二行\\|含竖线<br>第三行" in row
    assert "\n" not in row and "\r" not in row
    # 每个数据行 5 个未转义竖线（4 列）
    assert row.count("|") - row.count("\\|") == 5


def test_format_md_out_file_utf8_lf(tmp_path: Path):
    _write_demo(tmp_path, "a", _manifest("a-demo", "描述|带竖线\n换行"))
    out = tmp_path / "out" / "index.md"
    proc = run_cli("--root", tmp_path, "--format", "md", "--out", out)
    assert proc.returncode == 0, proc.stderr
    raw = out.read_bytes()
    assert b"\r\n" not in raw
    text = raw.decode("utf-8")
    assert text == proc.stdout
    assert text.splitlines()[0] == "| name | dir | description | ok |"
    assert "描述\\|带竖线<br>换行" in text


def test_existing_json_csv_and_markdown_unchanged(tmp_path: Path):
    _write_demo(tmp_path, "examples/alpha", _manifest("alpha-demo", "甲"))
    _write_demo(tmp_path, "examples/gamma", _manifest("gamma-demo", "丙",
                                                      timeout_s="bad"))
    csv_proc = run_cli("--root", tmp_path, "--format", "csv")
    assert csv_proc.returncode == 0
    assert csv_proc.stdout.splitlines()[0] == "name,dir,manifest,description,ok"
    assert len(csv_proc.stdout.splitlines()) == 3

    json_proc = run_cli("--root", tmp_path, "--json")
    assert json_proc.returncode == 0
    data = json.loads(json_proc.stdout)
    assert data["schema"] == "demo.index/v1" and data["count"] == 2
    assert [d["ok"] for d in data["demos"]] == [True, False]

    md_proc = run_cli("--root", tmp_path)
    assert md_proc.returncode == 0
    assert md_proc.stdout.startswith("# 演示件索引（demo.index/v1）")
    assert "| alpha-demo |" in md_proc.stdout

    md2_proc = run_cli("--root", tmp_path, "--format", "markdown")
    assert md2_proc.stdout == md_proc.stdout


def test_json_flag_conflicts_with_md_format(tmp_path: Path):
    _write_demo(tmp_path, "a", _manifest("a-demo"))
    proc = run_cli("--root", tmp_path, "--json", "--format", "md")
    assert proc.returncode == 2
    assert proc.stderr.strip()


def test_empty_root_md_table(tmp_path: Path):
    empty = tmp_path / "empty"
    empty.mkdir()
    proc = run_cli("--root", empty, "--format", "md")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "| name | dir | description | ok |\n|---|---|---|---|\n"