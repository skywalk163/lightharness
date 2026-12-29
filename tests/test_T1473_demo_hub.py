# -*- coding: utf-8 -*-
"""T-1473 验收：scripts/demo_hub.py 多 root Demo 静态总览页（HTML/JSON）。"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_hub.py"
PY = sys.executable


def _make_demo(root: Path, rel: str, name: str, description: str = "示例 demo") -> Path:
    d = root / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "demo.json").write_text(json.dumps({
        "name": name,
        "description": description,
        "cmd": [PY, "-c", "print('DEMO_OK')"],
        "smoke": [PY, "-c", "print('DEMO_OK')"],
        "timeout_s": 10,
    }, ensure_ascii=False), encoding="utf-8")
    return d


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=60,
    )


def _make_two_roots(tmp_path: Path) -> tuple[Path, Path]:
    r1 = tmp_path / "root_a"
    r2 = tmp_path / "root_b"
    r1.mkdir()
    r2.mkdir()
    _make_demo(r1, "alpha", "alpha-demo", "第一个 <b>演示</b>")
    bad = r1 / "broken"
    bad.mkdir()
    (bad / "demo.json").write_text("{bad json", encoding="utf-8")
    _make_demo(r2, "zeta", "zeta-demo")
    _make_demo(r2, "alpha", "alpha-demo-2")
    return r1, r2


def test_json_multi_root_count_sort_and_ok(tmp_path: Path):
    r1, r2 = _make_two_roots(tmp_path)
    proc = run_cli("--root", r1, "--root", r2, "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["schema"] == "demo.hub/v1"
    assert data["roots"] == [str(r1.resolve()), str(r2.resolve())]
    assert data["count"] == 4
    assert len(data["demos"]) == 4
    for demo in data["demos"]:
        assert set(demo) == {"name", "description", "root", "dir", "manifest", "ok", "errors"}
    keys = [(d["root"], d["dir"]) for d in data["demos"]]
    assert keys == sorted(keys)
    # root 内按 dir 排序，root 之间按 root 排序
    assert [d["dir"] for d in data["demos"]] == ["alpha", "broken", "alpha", "zeta"]
    by_key = {(Path(d["root"]).name, d["dir"]): d for d in data["demos"]}
    alpha = by_key[("root_a", "alpha")]
    assert alpha["ok"] is True and alpha["errors"] == []
    assert alpha["manifest"] == "alpha/demo.json"
    assert alpha["name"] == "alpha-demo"
    broken = by_key[("root_a", "broken")]
    assert broken["ok"] is False and broken["errors"]
    assert broken["manifest"] == "broken/demo.json"


def test_html_escapes_and_has_no_external_links(tmp_path: Path):
    r1 = tmp_path / "esc_root"
    r1.mkdir()
    _make_demo(r1, "xss", "<script>alert(1)</script>", 'desc & "quoted" <img>')
    proc = run_cli("--root", r1)
    assert proc.returncode == 0, proc.stderr
    html = proc.stdout
    assert "Demo Hub" in html
    assert "<title>Demo Hub</title>" in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html
    assert "desc &amp; &quot;quoted&quot; &lt;img&gt;" in html
    # 相对链接、无外链/外部脚本/CDN
    assert re.search(r'<a href="[^"]*demo\.json"', html)
    assert not re.search(r'(?:href|src)="(?:https?:)?//', html)
    assert "http://" not in html and "https://" not in html
    assert "<script" not in html


def test_out_writes_file_and_empty_root_is_ok(tmp_path: Path):
    root = tmp_path / "only_bad"
    root.mkdir()
    bad = root / "bad"
    bad.mkdir()
    (bad / "demo.json").write_text('{"name": "incomplete"}', encoding="utf-8")
    out = tmp_path / "nested" / "hub.html"
    proc = run_cli("--root", root, "--out", out)
    assert proc.returncode == 0, proc.stderr
    assert out.is_file()
    text = out.read_text(encoding="utf-8")
    assert "Demo Hub" in text
    assert "bad/demo.json" in text

    empty = tmp_path / "empty"
    empty.mkdir()
    proc = run_cli("--root", empty, "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["count"] == 0 and data["demos"] == []
    proc = run_cli("--root", empty)
    assert proc.returncode == 0
    assert "Demo Hub" in proc.stdout and "count: 0" in proc.stdout


def test_missing_root_errors_nonzero(tmp_path: Path):
    ok = tmp_path / "ok"
    ok.mkdir()
    proc = run_cli("--root", ok, "--root", tmp_path / "missing", "--json")
    assert proc.returncode != 0
    assert proc.stderr.strip()
    proc = run_cli("--root", tmp_path / "missing")
    assert proc.returncode != 0
    assert proc.stderr.strip()


def test_skip_dirs_and_max_depth(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    for rel in (".git/hidden", "node_modules/pkg", "__pycache__/cache", ".venv/venv"):
        _make_demo(root, rel, f"skip-{rel}")
    _make_demo(root, "a/b/c/d/e/too_deep", "deep")
    _make_demo(root, "a/b/ok", "shallow")
    proc = run_cli("--root", root, "--json")
    assert proc.returncode == 0, proc.stderr
    dirs = [d["dir"] for d in json.loads(proc.stdout)["demos"]]
    assert dirs == ["a/b/ok"]
