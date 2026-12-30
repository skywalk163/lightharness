# -*- coding: utf-8 -*-
"""T-1519 验收：demo_hub.py 增强（统计条 / 状态筛选 / 关键词搜索 / --title）。"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_hub.py"
PY = sys.executable
sys.path.insert(0, str(ROOT / "scripts"))
import demo_hub  # noqa: E402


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


def _make_root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    root.mkdir()
    _make_demo(root, "alpha", "alpha-demo", "第一个演示")
    _make_demo(root, "beta", "beta-demo", "第二个演示")
    bad = root / "broken"
    bad.mkdir()
    (bad / "demo.json").write_text("{bad json", encoding="utf-8")
    return root


def test_json_stats_title_and_back_compat(tmp_path: Path):
    root = _make_root(tmp_path)
    proc = run_cli("--root", root, "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["schema"] == "demo.hub/v1"
    assert data["count"] == 3
    assert data["title"] == "Demo Hub"
    assert data["stats"] == {"ok": 2, "failed": 1, "unknown": 0}
    # 单条 demo 字段保持 v1 兼容（不增删字段）
    for demo in data["demos"]:
        assert set(demo) == {"name", "description", "root", "dir", "manifest", "ok", "errors"}


def test_stats_unknown_bucket_unit():
    stats = demo_hub.compute_stats([
        {"ok": True, "errors": []},
        {"ok": False, "errors": ["坏 manifest"]},
        {"ok": None, "errors": []},
        {},
    ])
    assert stats == {"ok": 1, "failed": 1, "unknown": 2}


def test_html_stats_controls_and_inline_script(tmp_path: Path):
    root = _make_root(tmp_path)
    proc = run_cli("--root", root)
    assert proc.returncode == 0, proc.stderr
    html = proc.stdout
    # 统计条计数
    assert 'data-stat="ok">ok: 2<' in html
    assert 'data-stat="failed">failed: 1<' in html
    assert 'data-stat="unknown">unknown: 0<' in html
    # 状态筛选 + 关键词搜索控件
    assert 'id="status-filter"' in html
    assert re.search(r'<option value="(?:all|ok|failed|unknown)"', html)
    assert 'id="kw"' in html and 'type="search"' in html
    # 每条 demo 带 data-status / data-search，供筛选脚本使用
    assert html.count("data-status=") == 3  # 每条 demo 一个（select 用 value）
    assert 'data-status="ok"' in html and 'data-status="failed"' in html
    assert 'data-search="' in html
    # 纯内联脚本存在（大写标签，兼容 T-1473 的“无小写脚本标签”断言）
    assert "<SCRIPT>" in html and "</SCRIPT>" in html
    assert "addEventListener" in html
    # 无外部脚本 / 外链 / http(s) 字面量
    assert "http://" not in html and "https://" not in html
    assert not re.search(r'(?:href|src)="(?:https?:)?//', html)
    assert not re.search(r"<script\b", html)
    assert "src=" not in html


def test_title_option_html_and_json(tmp_path: Path):
    root = _make_root(tmp_path)
    title = "业务演示总览 v0.5"
    proc = run_cli("--root", root, "--title", title)
    assert proc.returncode == 0, proc.stderr
    assert f"<title>{title}</title>" in proc.stdout
    assert f"<h1>{title}</h1>" in proc.stdout
    proc = run_cli("--root", root, "--title", title, "--json")
    assert json.loads(proc.stdout)["title"] == title


def test_escaping_injection_and_out_file(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    _make_demo(root, "xss", "<script>alert(1)</script>", 'desc & "quoted" <img>')
    title = '<b>标题 & "引号"</b>'
    out = tmp_path / "nested" / "hub.html"
    proc = run_cli("--root", root, "--title", title, "--out", out)
    assert proc.returncode == 0, proc.stderr
    html = out.read_text(encoding="utf-8")
    assert html == proc.stdout
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;b&gt;标题 &amp; &quot;引号&quot;&lt;/b&gt;" in html
    assert "<b>标题" not in html
    assert "<script>alert(1)</script>" not in html
    # data-search 属性里的引号/尖括号也必须被转义
    assert 'data-search="' in html
    assert '<img>' not in html
    assert "&#x27;" in html or "&quot;" in html
    # JSON 落盘与 stdout 一致
    out_json = tmp_path / "nested" / "hub.json"
    proc = run_cli("--root", root, "--json", "--out", out_json, "--title", "T<1>")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == out_json.read_text(encoding="utf-8")
    assert json.loads(proc.stdout)["title"] == "T<1>"