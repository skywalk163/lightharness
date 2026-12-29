# -*- coding: utf-8 -*-
"""T-1442 验收：scripts/demo_serve.py 本地只读 demo 静态托管。"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_serve.py"
PY = sys.executable


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30,
    )


def _make_root(base: Path) -> Path:
    root = base / "demo_root"
    root.mkdir(parents=True, exist_ok=True)
    (root / "demo.json").write_text('{"name":"local-demo"}', encoding="utf-8")
    (root / "index.html").write_text("<h1>hello</h1>", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "file.txt").write_text("content", encoding="utf-8")
    return root


def test_check_success_with_demo_json(tmp_path: Path):
    root = _make_root(tmp_path)
    proc = run_cli("--root", root, "--check", "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert data["url"].startswith("http://127.0.0.1:")
    names = [c["name"] for c in data["checks"]]
    assert names == ["healthz", "demo.json"]
    assert all(c["ok"] for c in data["checks"])


def test_check_no_demo_json_ok(tmp_path: Path):
    root = tmp_path / "plain"
    root.mkdir()
    proc = run_cli("--root", root, "--check", "--json")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["checks"] == [
        {"name": "healthz", "path": "/healthz", "code": 200, "ok": True}
    ]


def test_traversal_and_encoded_traversal_404(tmp_path: Path):
    root = _make_root(tmp_path)
    sys.path.insert(0, str(ROOT / "scripts"))
    import demo_serve  # noqa: E402

    httpd = demo_serve.create_server(root, host="127.0.0.1", port=0)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for path in ("/../outside.txt", "/%2e%2e/outside.txt",
                     "/sub/../../outside.txt", "/%2e%2e%2foutside.txt",
                     "//etc/passwd", "/..\\outside.txt"):
            try:
                with urllib.request.urlopen(base + path) as resp:  # noqa: S310
                    assert resp.status == 404, path
                    assert json.loads(resp.read().decode("utf-8"))["ok"] is False
            except urllib.error.HTTPError as exc:
                assert exc.code == 404, path
                assert json.loads(exc.read().decode("utf-8"))["ok"] is False
        with urllib.request.urlopen(base + "/healthz") as resp:  # noqa: S310
            assert resp.status == 200
            payload = json.loads(resp.read().decode("utf-8"))
            assert payload == {"ok": True, "root": str(root.resolve())}
        with urllib.request.urlopen(base + "/") as resp:  # noqa: S310
            assert resp.status == 200
            assert "<h1>hello</h1>" in resp.read().decode("utf-8")
        with urllib.request.urlopen(base + "/sub/file.txt") as resp:  # noqa: S310
            assert resp.read().decode("utf-8") == "content"
        req = urllib.request.Request(base + "/demo.json", method="POST")
        try:
            urllib.request.urlopen(req)  # noqa: S310
            raise AssertionError("POST 应返回 405")
        except urllib.error.HTTPError as exc:
            assert exc.code == 405
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
    assert not thread.is_alive()


def test_non_loopback_host_rejected(tmp_path: Path):
    root = _make_root(tmp_path)
    for host in ("0.0.0.0", "192.168.0.88", "::"):
        proc = run_cli("--root", root, "--host", host, "--check", "--json")
        assert proc.returncode == 1
        data = json.loads(proc.stdout)
        assert data["ok"] is False
        assert data["checks"][0]["ok"] is False
        assert "回环" in data["checks"][0]["error"]
    proc = run_cli("--root", root, "--host", "0.0.0.0")
    assert proc.returncode == 1
    assert "回环" in proc.stderr


def test_check_leaves_no_child_or_thread(tmp_path: Path):
    root = _make_root(tmp_path)
    proc = run_cli("--root", root, "--check", "--json")
    assert proc.returncode == 0
    assert proc.stdout.count("\n") == 1
