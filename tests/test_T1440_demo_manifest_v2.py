# -*- coding: utf-8 -*-
"""T-1440 验收：demo.json schema v2 + scripts/demo_manifest.py 校验。

覆盖：v1 样例合法、v2 新字段合法、各字段非法类型被拒、真实
examples/fde_demo/demo.json 校验通过、load_manifest 坏文件/坏 JSON、
CLI 输出结构与退出码。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_manifest.py"
PY = sys.executable
sys.path.insert(0, str(ROOT / "scripts"))
import demo_manifest  # noqa: E402


def v1(**extra) -> dict:
    data = {
        "name": "demo-v1",
        "description": "v1 兼容演示件",
        "cmd": ["python", "run_demo.py"],
        "smoke": "python run_demo.py --smoke",
        "timeout_s": 40,
    }
    data.update(extra)
    return data


def v2(**extra) -> dict:
    data = v1(schema_version=2)
    data.update({
        "params": {"mode": "offline", "rounds": 3},
        "fixtures": ["fixtures/input.json"],
        "expected_files": ["out/report.json"],
        "screenshot": "images/preview.png",
    })
    data.update(extra)
    return data


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def test_v1_manifest_valid_and_default_schema_version():
    assert demo_manifest.validate_manifest(v1()) == []
    assert demo_manifest.schema_version_of(v1()) == 1
    with pytest.raises(demo_manifest.ManifestError):
        demo_manifest.load_manifest(ROOT / "nonexistent_demo_dir")


def test_v2_manifest_valid_variants():
    assert demo_manifest.validate_manifest(v2()) == []
    assert demo_manifest.validate_manifest(
        v2(params=[{"name": "mode", "default": "offline"}],
           screenshot="https://example.com/demo.png")) == []
    assert demo_manifest.validate_manifest(v1(schema_version=1)) == []
    assert demo_manifest.schema_version_of(v2()) == 2


@pytest.mark.parametrize("change,expected_fragment", [
    ({"name": ""}, "name"),
    ({"name": 123}, "name"),
    ({"description": "   "}, "description"),
    ({"cmd": ""}, "cmd"),
    ({"cmd": []}, "cmd"),
    ({"cmd": ["python", 3]}, "cmd"),
    ({"cmd": 5}, "cmd"),
    ({"smoke": []}, "smoke"),
    ({"smoke": 3}, "smoke"),
    ({"timeout_s": 0}, "timeout_s"),
    ({"timeout_s": -5}, "timeout_s"),
    ({"timeout_s": True}, "timeout_s"),
    ({"timeout_s": "40"}, "timeout_s"),
    ({"timeout_s": 3601}, "timeout_s"),
    ({"timeout_s": float("nan")}, "timeout_s"),
    ({"schema_version": 3}, "schema_version"),
    ({"schema_version": "2"}, "schema_version"),
    ({"schema_version": True}, "schema_version"),
    ({"params": "mode=offline"}, "params"),
    ({"params": None}, "params"),
    ({"fixtures": "fixtures/a.json"}, "fixtures"),
    ({"fixtures": [1, 2]}, "fixtures"),
    ({"fixtures": [""]}, "fixtures"),
    ({"expected_files": {"a": "b"}}, "expected_files"),
    ({"expected_files": ["a", None]}, "expected_files"),
    ({"screenshot": 123}, "screenshot"),
    ({"screenshot": ""}, "screenshot"),
    ({"screenshot": "ftp://example.com/a.png"}, "screenshot"),
])
def test_invalid_fields_rejected(change, expected_fragment):
    errors = demo_manifest.validate_manifest(v2(**change))
    assert errors, f"非法字段 {change} 未被拒绝"
    assert any(expected_fragment in e for e in errors), errors


def test_missing_required_fields():
    assert demo_manifest.validate_manifest({}) == [
        f"manifest 缺少字段：{k}" for k in demo_manifest.REQUIRED_V1_FIELDS
    ]
    assert demo_manifest.validate_manifest(["not", "an", "object"]) == [
        "manifest 顶层必须是 JSON 对象"
    ]


def test_load_manifest_bad_json_and_missing(tmp_path: Path):
    bad = tmp_path / "demo.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(demo_manifest.ManifestError, match="合法 JSON"):
        demo_manifest.load_manifest(tmp_path)

    (tmp_path / "demo.json").unlink()
    with pytest.raises(demo_manifest.ManifestError, match="缺 manifest"):
        demo_manifest.load_manifest(tmp_path)


def test_real_example_manifest_passes():
    result = demo_manifest.check_path(ROOT / "examples" / "fde_demo")
    assert result == {"ok": True, "schema_version": 2, "errors": []}


def test_cli_ok_and_invalid(tmp_path: Path):
    good = tmp_path / "good"
    good.mkdir()
    (good / "demo.json").write_text(json.dumps(v2(), ensure_ascii=False), encoding="utf-8")
    proc = run_cli(good, "--json")
    assert proc.returncode == 0
    assert json.loads(proc.stdout) == {"ok": True, "schema_version": 2, "errors": []}

    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "demo.json").write_text("{bad", encoding="utf-8")
    proc = run_cli(str(bad / "demo.json"), "--json")
    assert proc.returncode == 1
    data = json.loads(proc.stdout)
    assert data["ok"] is False and data["errors"]

    proc = run_cli(tmp_path / "missing", "--json")
    assert proc.returncode == 1
    assert json.loads(proc.stdout)["ok"] is False

    proc = run_cli(good)
    assert proc.returncode == 0
    assert "ok=True" in proc.stdout
