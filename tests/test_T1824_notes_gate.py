# -*- coding: utf-8 -*-
"""T-1824：Agent Notes 门禁 notes_check 与 CI 接线测试。

反跑点（删掉或放宽任一检查，相应用例必红）：
  - 删「元数据必需字段」检查 → test_missing_metadata_fails 红；
  - 删「首个二级标题必须 ## Problem」检查 → test_first_heading_not_problem_fails 红；
  - 删「implemented 禁提案标题」检查 → test_implemented_proposal_heading_fails 红；
  - 删「正文非空」检查 → test_empty_body_fails 红；
  - 删「目录结构」检查 → test_invalid_directory_fails 红；
  - 把空目录/只有 README 误判为违规 → test_empty_or_readme_only_passes 红；
  - 删掉 ci_test.py 的 notes_check 接线或加 `|| true` 软化 → test_ci_wires_notes_check 红。
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "notes_check.py")
CI_TEST = os.path.join(ROOT, "scripts", "ci_test.py")

VALID_META = {
    "class": "architecture",
    "status": "implemented",
    "date": "2027-01-01",
    "owner": "tester",
}
VALID_BODY = "## Problem\n\n这里是要解决的问题。\n"


def make_note(meta=None, body=VALID_BODY):
    meta = dict(VALID_META if meta is None else meta)
    lines = ["---"]
    for key, value in meta.items():
        lines.append(f"{key}: {value}")
    lines.append("---")
    lines.append("")
    lines.append(body)
    return "\n".join(lines)


def write_note(base_dir, text, lifecycle="implemented", cls="architecture",
               name="0001-good.md"):
    folder = os.path.join(base_dir, lifecycle, cls)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def make_notes_dir(tmp_path):
    notes = tmp_path / ".agents" / "notes"
    notes.mkdir(parents=True, exist_ok=True)
    return str(notes)


def run_gate(*args):
    cmd = [sys.executable, SCRIPT] + list(args)
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=ROOT)


def test_valid_note_passes(tmp_path):
    notes = make_notes_dir(tmp_path)
    write_note(notes, make_note())
    with open(os.path.join(notes, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("# Agent Notes\n")
    r = run_gate(notes)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("missing", ["class", "status", "date", "owner"])
def test_missing_metadata_fails(tmp_path, missing):
    notes = make_notes_dir(tmp_path)
    meta = dict(VALID_META)
    meta.pop(missing)
    write_note(notes, make_note(meta=meta))
    r = run_gate(notes)
    assert r.returncode == 1
    assert missing in r.stdout


def test_empty_metadata_value_fails(tmp_path):
    notes = make_notes_dir(tmp_path)
    meta = dict(VALID_META)
    meta["owner"] = ""
    write_note(notes, make_note(meta=meta))
    r = run_gate(notes)
    assert r.returncode == 1
    assert "owner" in r.stdout


def test_first_heading_not_problem_fails(tmp_path):
    notes = make_notes_dir(tmp_path)
    write_note(notes, make_note(body="## Background\n\n不是 Problem 开头。\n"))
    r = run_gate(notes)
    assert r.returncode == 1
    assert "## Problem" in r.stdout


def test_no_second_level_heading_fails(tmp_path):
    notes = make_notes_dir(tmp_path)
    write_note(notes, make_note(body="# 只有一级标题\n\n内容。\n"))
    r = run_gate(notes)
    assert r.returncode == 1


@pytest.mark.parametrize("heading", [
    "## Proposal", "## proposal",
    "## Plan", "## PLAN",
    "## Acceptance criteria", "## acceptance criteria",
])
def test_implemented_proposal_heading_fails(tmp_path, heading):
    notes = make_notes_dir(tmp_path)
    body = "## Problem\n\n问题。\n\n" + heading + "\n\n提案内容。\n"
    write_note(notes, make_note(body=body))
    r = run_gate(notes)
    assert r.returncode == 1
    assert "提案标题" in r.stdout


def test_proposed_allows_proposal_heading(tmp_path):
    notes = make_notes_dir(tmp_path)
    body = "## Problem\n\n问题。\n\n## Proposal\n\n草案。\n"
    write_note(notes, make_note(body=body), lifecycle="proposed")
    r = run_gate(notes)
    assert r.returncode == 0, r.stdout + r.stderr


def test_empty_body_fails(tmp_path):
    notes = make_notes_dir(tmp_path)
    write_note(notes, make_note(body="## Problem\n\n   \n"))
    r = run_gate(notes)
    assert r.returncode == 1
    assert "正文为空" in r.stdout


def test_invalid_directory_fails(tmp_path):
    notes = make_notes_dir(tmp_path)
    write_note(notes, make_note(), lifecycle="unknown")
    r = run_gate(notes)
    assert r.returncode == 1
    assert "lifecycle" in r.stdout


def test_note_directly_under_lifecycle_fails(tmp_path):
    notes = make_notes_dir(tmp_path)
    folder = os.path.join(notes, "implemented")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "0001-stray.md"), "w", encoding="utf-8") as fh:
        fh.write(make_note())
    r = run_gate(notes)
    assert r.returncode == 1
    assert "lifecycle/class" in r.stdout


def test_empty_or_readme_only_passes(tmp_path):
    empty_notes = tmp_path / "empty" / ".agents" / "notes"
    empty_notes.mkdir(parents=True)
    r = run_gate(str(empty_notes))
    assert r.returncode == 0, r.stdout + r.stderr
    (empty_notes / "README.md").write_text("# Agent Notes\n", encoding="utf-8")
    r2 = run_gate(str(empty_notes))
    assert r2.returncode == 0, r2.stdout + r2.stderr


def test_real_notes_dir_passes():
    r = run_gate()
    assert r.returncode == 0, r.stdout + r.stderr


def test_ci_wires_notes_check():
    with open(CI_TEST, "r", encoding="utf-8") as fh:
        src = fh.read()
    assert "def run_notes_check" in src
    assert "notes_check.py" in src
    assert 'results["notes_check"] = run_notes_check()' in src
    assert "|| true" not in src
