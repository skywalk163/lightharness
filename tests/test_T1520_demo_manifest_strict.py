# -*- coding: utf-8 -*-
"""T-1520 验收：demo_manifest.py --strict + demo_index.py --format csv。"""

from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_SCRIPT = ROOT / "scripts" / "demo_manifest.py"
INDEX_SCRIPT = ROOT / "scripts" / "demo_index.py"
PY = sys.executable
sys.path.insert(0, str(ROOT / "scripts"))
import demo_manifest  # noqa: E402
import demo_index  # noqa: E402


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


def _write_demo(base: Path, rel: str, manifest: dict) -> Path:
    d = base / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "demo.json").write_text(json.dumps(manifest, ensure_ascii=False),
                                 encoding="utf-8")
    return d


def _run(script: Path, *args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(script), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=60,
    )


# --------------------------------------------------------------------------- #
# demo_manifest --strict
# --------------------------------------------------------------------------- #

def test_strict_missing_trace_meta_fails_and_non_strict_ok(tmp_path: Path):
    plain = _write_demo(tmp_path, "plain", _manifest("plain-demo"))

    proc = _run(MANIFEST_SCRIPT, plain, "--json", "--strict")
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert data["ok"] is False
    assert any("strict" in e and ("expected_files" in e or "screenshot" in e)
               for e in data["errors"]), data["errors"]

    # 不加 --strict：保持 v0.4 行为（老 manifest 零迁移）
    proc = _run(MANIFEST_SCRIPT, plain, "--json")
    assert proc.returncode == 0
    assert json.loads(proc.stdout) == {
        "ok": True, "schema_version": 1, "errors": []}


def test_strict_expected_files_or_screenshot_passes(tmp_path: Path):
    a = _write_demo(tmp_path, "with_files",
                    _manifest("files-demo", expected_files=["out/report.json"]))
    proc = _run(MANIFEST_SCRIPT, a, "--json", "--strict")
    assert proc.returncode == 0, proc.stdout
    assert json.loads(proc.stdout)["ok"] is True

    b = _write_demo(tmp_path, "with_shot",
                    _manifest("shot-demo", screenshot="images/preview.png"))
    proc = _run(MANIFEST_SCRIPT, b / "demo.json", "--json", "--strict")
    assert proc.returncode == 0, proc.stdout
    assert json.loads(proc.stdout)["ok"] is True

    both = _write_demo(tmp_path, "both", _manifest(
        "both-demo", expected_files=["out/a.txt"], screenshot="shots/a.png"))
    assert demo_manifest.check_path(both, strict=True)["ok"] is True


def test_strict_empty_values_do_not_count(tmp_path: Path):
    for rel, extra in (
        ("empty_list", {"expected_files": []}),
        ("blank_shot", {"screenshot": "   "}),
        ("blank_item", {"expected_files": [""]}),
    ):
        d = _write_demo(tmp_path, rel, _manifest(rel + "-demo", **extra))
        proc = _run(MANIFEST_SCRIPT, d, "--json", "--strict")
        assert proc.returncode == 1, f"{rel} 应被 --strict 判失败"
        data = json.loads(proc.stdout)
        assert data["ok"] is False
        assert any("strict" in e for e in data["errors"]), data["errors"]
        # 非 strict 仍按既有形态校验（不会出现 strict 专属错误）
        assert not any("strict" in e for e in
                       demo_manifest.validate_manifest(_manifest("x", **extra)))
    assert demo_manifest.validate_manifest(_manifest("x", expected_files=[])) == []


def test_strict_keeps_base_v1_errors(tmp_path: Path):
    d = tmp_path / "missing_cmd"
    d.mkdir()
    (d / "demo.json").write_text(json.dumps({"name": "n", "description": "d"}),
                                 encoding="utf-8")
    proc = _run(MANIFEST_SCRIPT, d, "--json", "--strict")
    assert proc.returncode == 1
    errors = json.loads(proc.stdout)["errors"]
    assert any("cmd" in e for e in errors)
    assert any("strict" in e for e in errors)

    # 人类可读模式也如实报错
    proc = _run(MANIFEST_SCRIPT, tmp_path / "plain_missing", "--strict")
    assert proc.returncode == 1
    assert "ok=False" in proc.stdout


def test_real_example_passes_strict_via_api():
    # 标准件只有 v1 必填字段（无 expected_files/screenshot）→ strict 下应被提示
    result = demo_manifest.check_path(ROOT / "examples" / "fde_demo", strict=True)
    assert result["ok"] is False
    assert any("strict" in e for e in result["errors"])


# --------------------------------------------------------------------------- #
# demo_index --format csv
# --------------------------------------------------------------------------- #

def test_index_csv_columns_and_escaping(tmp_path: Path):
    _write_demo(tmp_path, "examples/alpha", _manifest(
        "alpha-demo", description='含逗号, 含"引号" 的描述'))
    _write_demo(tmp_path, "examples/beta", _manifest(
        "beta-demo", description="第一行\n第二行"))
    _write_demo(tmp_path, "examples/gamma", _manifest("gamma-demo", timeout_s="bad"))

    proc = _run(INDEX_SCRIPT, "--root", tmp_path, "--format", "csv")
    assert proc.returncode == 0, proc.stderr
    text = proc.stdout
    rows = list(csv.reader(io.StringIO(text, newline="")))
    assert rows[0] == ["name", "dir", "manifest", "description", "ok"]
    assert len(rows) == 4
    body = rows[1:]
    assert [r[0] for r in body] == ["alpha-demo", "beta-demo", "gamma-demo"]
    assert [r[1] for r in body] == [
        "examples/alpha", "examples/beta", "examples/gamma"]
    assert [r[2] for r in body] == [
        "examples/alpha/demo.json", "examples/beta/demo.json",
        "examples/gamma/demo.json"]
    assert body[0][3] == '含逗号, 含"引号" 的描述'
    assert body[1][3] == "第一行\n第二行"
    assert [r[4] for r in body] == ["true", "true", "false"]
    # 转义后原始文本里引号字段成对双写
    assert '"含逗号, 含""引号"" 的描述"' in text
    # 与 JSON 索引的记录一致（顺序、ok）
    index = json.loads(_run(INDEX_SCRIPT, "--root", tmp_path, "--json").stdout)
    assert [d["dir"] for d in index["demos"]] == [r[1] for r in body]
    assert [d["ok"] for d in index["demos"]] == [r[4] == "true" for r in body]


def test_index_csv_out_file_and_default_formats_unchanged(tmp_path: Path):
    _write_demo(tmp_path, "examples/one", _manifest("one-demo"))
    out_csv = tmp_path / "out" / "index.csv"
    proc = _run(INDEX_SCRIPT, "--root", tmp_path, "--format", "csv", "--out", out_csv)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == out_csv.read_text(encoding="utf-8")
    assert proc.stdout.splitlines()[0] == "name,dir,manifest,description,ok"

    # 缺省仍是 Markdown；--json 仍是 JSON
    proc = _run(INDEX_SCRIPT, "--root", tmp_path)
    assert proc.returncode == 0
    assert proc.stdout.startswith("# 演示件索引（demo.index/v1）")
    assert "| one-demo |" in proc.stdout
    proc = _run(INDEX_SCRIPT, "--root", tmp_path, "--json")
    assert json.loads(proc.stdout)["schema"] == "demo.index/v1"
    proc = _run(INDEX_SCRIPT, "--root", tmp_path, "--format", "json")
    assert json.loads(proc.stdout)["count"] == 1
    proc = _run(INDEX_SCRIPT, "--root", tmp_path, "--format", "markdown")
    assert proc.stdout.startswith("# 演示件索引（demo.index/v1）")


def test_index_csv_bad_json_rows_listed(tmp_path: Path):
    d = tmp_path / "broken"
    d.mkdir()
    (d / "demo.json").write_text("{bad json", encoding="utf-8")
    proc = _run(INDEX_SCRIPT, "--root", tmp_path, "--format", "csv")
    assert proc.returncode == 0
    rows = list(csv.reader(io.StringIO(proc.stdout, newline="")))
    assert rows[1] == ["", "broken", "broken/demo.json", "", "false"]
    assert demo_index.render_csv(demo_index.scan(tmp_path)).startswith(
        "name,dir,manifest,description,ok\n")


def test_index_json_flag_conflicts_with_other_format(tmp_path: Path):
    _write_demo(tmp_path, "one", _manifest("one-demo"))
    proc = _run(INDEX_SCRIPT, "--root", tmp_path, "--json", "--format", "csv")
    assert proc.returncode == 2
    assert proc.stderr.strip()
    proc = _run(INDEX_SCRIPT, "--root", tmp_path, "--json", "--format", "json")
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["count"] == 1