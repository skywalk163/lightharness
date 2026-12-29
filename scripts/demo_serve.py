#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地只读 demo 静态托管（T-1442 / T-1474，纯标准库、只绑回环、不写任何文件）。

用法：

    python scripts/demo_serve.py --root <dir> [--port 0] [--host 127.0.0.1] [--index] [--check] [--json]

只读静态文件服务；`/healthz` 返回 `{"ok":true,"root":"<abs>"}`。
`--index` 开启后 `GET /` 返回自动生成的 demo 列表首页（列出 root 下所有
`demo.json`，动态文本 HTML 转义、无外部脚本/外链）；缺省关闭时行为与 v0.3 一致。
`--check` 后台启动服务（端口 0 自动分配）→ GET `/healthz` → 取 `demo.json`
（若存在）→ 关闭服务并打印结果；退出码 0 成功 / 1 失败。
"""

from __future__ import annotations

import argparse
import functools
import html
import http.client
import json
import mimetypes
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "::ffff:127.0.0.1"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}
INDEX_TITLE = "<title>Demo Index</title>"
INDEX_HEADING = "Demo 目录"
_INDEX_STYLE = (
    "body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:960px;"
    "padding:0 1rem;color:#1f2328;line-height:1.5}"
    "ul.demos{padding-left:1.25rem}"
    "li.demo{margin:.75rem 0}"
    ".description{color:#57606a;margin:.15rem 0}"
    "code{background:#f6f8fa;padding:0 .25rem;border-radius:3px}"
)


def _is_loopback(host: str) -> bool:
    return host.strip().lower() in LOOPBACK_HOSTS


def _resolve_safe(root: Path, url_path: str) -> Path | None:
    """把 URL 路径映射到 root 内安全路径；越界返回 None。"""
    if "\\" in url_path or "\x00" in url_path:
        return None
    # 解码 %2e%2e 等编码后再检查
    decoded = urllib.parse.unquote(url_path)
    if "\\" in decoded or "\x00" in decoded:
        return None
    if decoded.startswith("/") and decoded.startswith("//"):
        return None
    candidate = urllib.parse.urlsplit(decoded).path
    if candidate.startswith("/"):
        candidate = candidate.lstrip("/")
    try:
        parts = [p for p in candidate.split("/") if p not in ("", ".")]
    except ValueError:
        return None
    if any(p == ".." for p in parts):
        return None
    final = root.joinpath(*parts)
    try:
        final = final.resolve()
        root_resolved = root.resolve()
    except OSError:
        return None
    if final != root_resolved and root_resolved not in final.parents:
        return None
    return final


def _scan_index_demos(root: Path, max_depth: int = 4) -> list[dict]:
    """只读扫描 root 下所有 demo.json，返回目录首页要展示的 demo 列表。"""
    root = root.resolve()
    demos: list[dict] = []

    def _walk(directory: Path, depth: int) -> None:
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for entry in entries:
            if entry.is_dir():
                if entry.name in SKIP_DIRS:
                    continue
                if depth < max_depth:
                    _walk(entry, depth + 1)
            elif entry.is_file() and entry.name == "demo.json":
                rel_dir = entry.parent.relative_to(root).as_posix()
                rel_manifest = entry.relative_to(root).as_posix()
                name = entry.parent.name if rel_dir != "." else root.name
                description = ""
                try:
                    data = json.loads(entry.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    data = None
                if isinstance(data, dict):
                    raw_name = data.get("name")
                    raw_desc = data.get("description")
                    if isinstance(raw_name, str) and raw_name.strip():
                        name = raw_name
                    if isinstance(raw_desc, str):
                        description = raw_desc
                demos.append({
                    "name": name,
                    "description": description,
                    "dir": rel_dir,
                    "manifest": rel_manifest,
                })

    _walk(root, 0)
    demos.sort(key=lambda d: (d["dir"], d["manifest"]))
    return demos


def render_index_html(root: Path, demos: list[dict] | None = None) -> str:
    """把 root 下的 demo 清单渲染为目录首页 HTML（所有动态文本统一转义）。"""
    if demos is None:
        demos = _scan_index_demos(Path(root))
    esc = lambda value: html.escape(str(value), quote=True)  # noqa: E731
    parts = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        "<head>",
        '<meta charset="utf-8">',
        INDEX_TITLE,
        f"<style>{_INDEX_STYLE}</style>",
        "</head>",
        "<body>",
        f"<h1>{INDEX_HEADING}</h1>",
        f'<p class="meta">root: {esc(Path(root).resolve())} · count: {len(demos)}</p>',
    ]
    if not demos:
        parts.append('<p class="empty">暂无 demo</p>')
    else:
        parts.append('<ul class="demos">')
        for demo in demos:
            href = urllib.parse.quote(str(demo["manifest"]), safe="/._-~")
            parts.append(
                '<li class="demo">'
                f'<a href="{esc(href)}">{esc(demo["name"])}</a>'
                f'<div class="description">{esc(demo["description"] or "-")}</div>'
                f'<div class="dir"><code>{esc(demo["dir"])}</code></div>'
                "</li>"
            )
        parts.append("</ul>")
    parts.extend(["</body>", "</html>", ""])
    return "\n".join(parts)


class _ReadOnlyHandler(BaseHTTPRequestHandler):
    server_version = "demo_serve/1.0"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A002
        """静默访问日志，避免污染 --json 输出。"""

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, code: int, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, code: int, message: str) -> None:
        self._send_json(code, {"ok": False, "error": message})

    def do_GET(self) -> None:  # noqa: N802
        root: Path = self.server.demo_root  # type: ignore[attr-defined]
        raw_path = self.path
        if "?" in raw_path:
            raw_path = raw_path.split("?", 1)[0]
        if raw_path == "/healthz" or raw_path.rstrip("/") == "/healthz":
            self._send_json(200, {"ok": True, "root": str(root.resolve())})
            return
        if getattr(self.server, "demo_index", False) and raw_path == "/":
            self._send_html(200, render_index_html(root))
            return
        target = _resolve_safe(root, raw_path)
        if target is None:
            self._send_error(404, "not found")
            return
        if target.is_dir():
            index = target / "index.html"
            if index.is_file():
                target = index
            else:
                self._send_error(404, "not found")
                return
        if not target.is_file():
            self._send_error(404, "not found")
            return
        try:
            data = target.read_bytes()
        except OSError:
            self._send_error(404, "not found")
            return
        ctype, _ = mimetypes.guess_type(target.name)
        if target.suffix in (".md", ".json", ".light", ".txt"):
            ctype = "text/plain; charset=utf-8"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif not ctype:
            ctype = "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_POST(self) -> None:  # noqa: N802
        self._send_error(405, "read-only server")

    def do_PUT(self) -> None:  # noqa: N802
        self._send_error(405, "read-only server")

    def do_DELETE(self) -> None:  # noqa: N802
        self._send_error(405, "read-only server")

    def do_PATCH(self) -> None:  # noqa: N802
        self._send_error(405, "read-only server")


def create_server(root: str | Path, host: str = "127.0.0.1", port: int = 0,
                  index: bool = False) -> ThreadingHTTPServer:
    if not _is_loopback(host):
        raise ValueError(f"只允许绑定回环地址（127.0.0.1 / localhost / ::1），拒绝：{host}")
    root_path = Path(root).expanduser()
    if not root_path.is_dir():
        raise FileNotFoundError(f"--root 不存在或不是目录：{root_path}")
    handler = functools.partial(_ReadOnlyHandler)
    httpd = ThreadingHTTPServer((host, port), handler)
    httpd.demo_root = root_path.resolve()  # type: ignore[attr-defined]
    httpd.demo_index = bool(index)  # type: ignore[attr-defined]
    httpd.daemon_threads = True
    return httpd


def _http_get(host: str, port: int, path: str, timeout: float = 5.0) -> tuple[int, bytes]:
    family = "AF_INET6" if ":" in host else "AF_INET"
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def run_check(root: str | Path, host: str = "127.0.0.1", index: bool = False) -> dict:
    """后台起服务（端口 0）→ /healthz → 取 demo.json → 关闭，返回结果结构。"""
    result: dict = {"ok": False, "url": "", "checks": []}
    httpd = None
    thread = None
    try:
        httpd = create_server(root, host=host, port=0, index=index)
        bound_host, port = httpd.server_address[:2]
        display_host = "127.0.0.1" if ":" in str(bound_host) else str(bound_host)
        result["url"] = f"http://{display_host}:{port}"
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05},
                                  daemon=True)
        thread.start()

        code, body = _http_get(display_host, port, "/healthz")
        health = {"name": "healthz", "path": "/healthz", "code": code}
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = {}
        health["ok"] = (code == 200 and payload.get("ok") is True
                        and payload.get("root") == str(Path(root).expanduser().resolve()))
        result["checks"].append(health)

        if (Path(root).expanduser() / "demo.json").is_file():
            code, _ = _http_get(display_host, port, "/demo.json")
            demo = {"name": "demo.json", "path": "/demo.json", "code": code, "ok": code == 200}
            result["checks"].append(demo)

        if index:
            code, body = _http_get(display_host, port, "/")
            text = body.decode("utf-8", errors="replace")
            index_ok = (code == 200 and INDEX_TITLE in text and INDEX_HEADING in text)
            result["checks"].append({"name": "index", "path": "/", "code": code, "ok": index_ok})

        result["ok"] = bool(result["checks"]) and all(c["ok"] for c in result["checks"])
    except (ValueError, FileNotFoundError, OSError) as exc:
        result["checks"].append({"name": "startup", "ok": False, "error": str(exc)})
        result["ok"] = False
    finally:
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None:
            thread.join(timeout=5)
    return result


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="本地只读 demo 静态托管（仅回环）")
    p.add_argument("--root", required=True, help="静态文件根目录")
    p.add_argument("--port", type=int, default=0, help="监听端口（默认 0 自动分配）")
    p.add_argument("--host", default="127.0.0.1", help="绑定主机（仅回环地址）")
    p.add_argument("--index", action="store_true",
                   help="开启 GET / 自动生成 demo 目录首页（缺省关闭，行为同 v0.3）")
    p.add_argument("--check", action="store_true",
                   help="后台启动自检 /healthz 与 demo.json 后关闭")
    p.add_argument("--json", action="store_true", help="stdout 输出纯 JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    args = build_parser().parse_args(argv)
    if not _is_loopback(args.host):
        msg = f"错误：只允许绑定回环地址（127.0.0.1 / localhost / ::1），拒绝：{args.host}"
        if args.check and args.json:
            print(json.dumps({"ok": False, "url": "",
                              "checks": [{"name": "startup", "ok": False, "error": msg}]},
                             ensure_ascii=False))
        else:
            print(msg, file=sys.stderr)
        return 1
    if args.check:
        result = run_check(args.root, host=args.host, index=args.index)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(f"[demo_serve] ok={result['ok']} url={result['url']}")
            for c in result["checks"]:
                print(f"  {c['name']}: {'OK' if c['ok'] else 'FAIL'} "
                      f"(code={c.get('code')}, error={c.get('error', '')})")
        sys.stdout.flush()
        return 0 if result["ok"] else 1
    try:
        httpd = create_server(args.root, host=args.host, port=args.port, index=args.index)
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    bound_host, port = httpd.server_address[:2]
    display_host = "127.0.0.1" if ":" in str(bound_host) else str(bound_host)
    print(f"[demo_serve] 只读托管 {httpd.demo_root} → http://{display_host}:{port} "
          f"(Ctrl+C 退出)")
    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
