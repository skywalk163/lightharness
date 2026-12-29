# -*- coding: utf-8 -*-
"""T-1474 验收：scripts/demo_serve.py --index 本地托管目录首页。"""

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
sys.path.insert(0, str(ROOT / "scripts"))
import demo_serve  # noqa: E402


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30,
    )


def _write_demo(root: Path, rel: str, name: str, description: str = "demo 描述") -> None:
    d = root / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "demo.json").write_text(json.dumps({
        "name": name,
        "description": description,
        "cmd": [PY, "-c", "print('OK')"],
        "smoke": [PY, "-c", "print('OK')"],
        "timeout_s": 10,
    }, ensure_ascii=False), encoding="utf-8")


class _Serving:
    def __init__(self, root: Path, index: bool = False):
        self.httpd = demo_serve.create_server(root, host="127.0.0.1", port=0, index=index)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def get(self, path: str):
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as resp:  # noqa: S310
                return resp.status, dict(resp.headers), resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read().decode("utf-8")

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


def test_index_lists_demos_and_escapes(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    _write_demo(root, "alpha", "<script>alert('x')</script>", 'A & B <b>desc</b>')
    _write_demo(root, "beta", "Beta Demo", "第二个 demo")
    srv = _Serving(root, index=True)
    try:
        code, headers, body = srv.get("/")
        assert code == 200
        ctype = headers.get("Content-Type", "")
        assert ctype.startswith("text/html") and "charset=utf-8" in ctype.lower()
        assert "Demo 目录" in body
        assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in body
        assert "<script>alert" not in body
        assert "<script" not in body
        assert "A &amp; B &lt;b&gt;desc&lt;/b&gt;" in body
        assert "Beta Demo" in body
        assert "alpha/demo.json" in body and "beta/demo.json" in body
        assert 'href="beta/demo.json"' in body
        assert "http://" not in body and "https://" not in body
    finally:
        srv.close()


def test_index_empty_state(tmp_path: Path):
    root = tmp_path / "empty"
    root.mkdir()
    srv = _Serving(root, index=True)
    try:
        code, headers, body = srv.get("/")
        assert code == 200
        assert headers.get("Content-Type", "").startswith("text/html")
        assert "暂无 demo" in body
        assert "Demo 目录" in body
    finally:
        srv.close()


def test_without_index_v03_behaviour_unchanged(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    _write_demo(root, "alpha", "Alpha Demo")
    srv = _Serving(root, index=False)
    try:
        code, _, _ = srv.get("/")
        assert code == 404  # 无 index.html 时仍按静态目录处理
        (root / "index.html").write_text("<h1>hello</h1>", encoding="utf-8")
        code, _, body = srv.get("/")
        assert code == 200 and "<h1>hello</h1>" in body
        code, _, body = srv.get("/healthz")
        assert code == 200 and json.loads(body)["ok"] is True
    finally:
        srv.close()


def test_check_index_json_ok(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    _write_demo(root, "alpha", "Alpha Demo")
    proc = run_cli("--root", root, "--check", "--index", "--json")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert data["url"].startswith("http://127.0.0.1:")
    checks = {c["name"]: c for c in data["checks"]}
    assert checks["healthz"]["ok"] is True
    assert checks["index"]["ok"] is True
    assert checks["index"]["code"] == 200 and checks["index"]["path"] == "/"


def test_index_traversal_still_404(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    _write_demo(root, "alpha", "Alpha Demo")
    (tmp_path / "outside.txt").write_text("secret", encoding="utf-8")
    srv = _Serving(root, index=True)
    try:
        for path in ("/../outside.txt", "/%2e%2e/outside.txt",
                     "/alpha/../../outside.txt", "//etc/passwd"):
            code, _, body = srv.get(path)
            assert code == 404, path
            assert json.loads(body)["ok"] is False
        code, _, body = srv.get("/healthz")
        assert code == 200 and json.loads(body) == {
            "ok": True, "root": str(root.resolve())}
        code, _, body = srv.get("/alpha/demo.json")
        assert code == 200 and json.loads(body)["name"] == "Alpha Demo"
    finally:
        srv.close()
