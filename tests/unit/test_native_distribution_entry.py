# -*- coding: utf-8 -*-
"""T-0938 / T-1247 门禁：原生发布布局脚本、四平台矩阵、分发文档与独立产物入口契约。"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(ROOT, "scripts", "build_native_release.py")
DOC = os.path.join(ROOT, "docs", "native_phase3_distribution.md")
RUNNER = os.path.join(ROOT, "运行.py")
WEB_ENTRY = os.path.join(ROOT, "examples", "运行Web服务器.light")
NATIVE_CONTRACT = os.path.join(ROOT, "src", "原生入口.light")
CONTRACT_DOC = os.path.join(ROOT, "docs", "native_entry_contract.md")
HEALTH_FIELDS = ("status", "version", "native_backend", "loop_backend",
                 "tls_backend", "pty_mode", "capabilities")
CLI_ARGS = ("--host", "--port", "--data-dir", "--sessions-dir",
            "--unsafe-allow-tools", "--help")


def _run(*args):
    proc = subprocess.run(
        [sys.executable, SCRIPT, *args],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    )
    return proc


def _run_light(entry, argv=(), cwd=None, extra_env=None):
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    cmd = [sys.executable, RUNNER, entry]
    if argv:
        cmd += ["--", *argv]
    return subprocess.run(
        cmd, cwd=cwd or ROOT, env=env, capture_output=True,
        text=True, encoding="utf-8", errors="replace", timeout=180,
    )


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _make_artifact_dir(base, token, secret):
    art = base / "artifact"
    for name in ("webui", "profiles", "agents"):
        (art / name).mkdir(parents=True, exist_ok=True)
    (art / "webui" / "index.html").write_text("<html>ARTIFACT_UI_1247</html>", encoding="utf-8")
    (art / ".env.example").write_text("OPENAI_API_KEY=\n", encoding="utf-8")
    (art / ".env").write_text(
        "HARNESS_WEB_MOCK=1\n"
        f"HARNESS_TOKEN={token}\n"
        f"OPENAI_API_KEY={secret}\n",
        encoding="utf-8",
    )
    return art


def test_distribution_script_check_and_manifest():
    assert os.path.isfile(SCRIPT)
    proc = _run("--check", "--json")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert data["entry"] == "src/总入口.light"
    assert data["env_policy"]["env_relative_to_artifact"] is True
    assert data["env_policy"]["secrets_bundled"] is False
    assert data["runtime_dirs"] == ["sessions", "data"]
    assert data["health_endpoint"] == "/api/health"
    assert "--unsafe-allow-tools" in data["cli_args"]
    assert {"webui", "profiles", "agents"}.issubset(set(data["static_assets"]))


def test_distribution_matrix_has_four_platforms():
    proc = _run("--matrix")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    ids = [p["id"] for p in data["platforms"]]
    assert ids == ["windows-x64", "linux-x64", "darwin-arm64", "darwin-x64"]
    for p in data["platforms"]:
        assert p["artifact"] and p["os"] and p["arch"] and p["backend"]


def test_prepare_layout_creates_runtime_dirs_and_manifest(tmp_path):
    target = tmp_path / "release"
    proc = _run("--prepare-layout", str(target))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (target / "sessions").is_dir()
    assert (target / "data").is_dir()
    manifest = target / "native-release-manifest.json"
    assert manifest.is_file()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["ok"] is True
    assert data["runtime_dirs"] == ["sessions", "data"]


def test_distribution_doc_covers_required_layout_and_cli_health():
    text = open(DOC, encoding="utf-8").read()
    for token in ("webui", "profiles", "agents", ".env", "产物目录", "sessions", "data",
                  "自建", "--unsafe-allow-tools", "--port", "--host", "--data-dir",
                  "--sessions-dir", "GET /api/health", "windows-x64", "linux-x64",
                  "darwin-arm64", "darwin-x64", "build_native_release.py",
                  "Nuitka", "Schannel"):
        assert token in text, f"分发文档缺少要素：{token}"
    assert "不伪报" in text or "待 T-0934" in text


def test_native_entry_contract_module_and_doc():
    assert os.path.isfile(NATIVE_CONTRACT)
    assert os.path.isfile(CONTRACT_DOC)
    src = open(NATIVE_CONTRACT, encoding="utf-8").read()
    doc = open(CONTRACT_DOC, encoding="utf-8").read()
    for token in ("产物入口模块", "健康检查路径", "产物CLI参数表", "产物静态资源表",
                  "产物运行目录表", "健康检查字段表", "产物入口摘要"):
        assert token in src, f"契约模块缺少要素：{token}"
    for token in ("examples/运行Web服务器.light", "/api/health", *CLI_ARGS,
                  "webui", "profiles", "agents", ".env", "sessions", "data", "不宣称已发布"):
        assert token in doc, f"入口契约文档缺少要素：{token}"
    assert "不伪报" in doc or "不宣称" in doc


def test_cli_help_unknown_args_and_cli_mode(tmp_path):
    # --help 退出码 0 并列出全部参数
    help_proc = _run_light(WEB_ENTRY, ["--help"])
    assert help_proc.returncode == 0, help_proc.stdout + help_proc.stderr
    for arg in CLI_ARGS:
        assert arg in help_proc.stdout, f"--help 缺少参数：{arg}"

    # 未知参数以非零退出并给出明确错误
    bad_proc = _run_light(WEB_ENTRY, ["--definitely-unknown"])
    assert bad_proc.returncode != 0
    assert "未知参数: --definitely-unknown" in bad_proc.stdout + bad_proc.stderr

    # CLI 模式（--cli）实际执行无头 CLI（不启动 Web 服务）
    cli_proc = _run_light(WEB_ENTRY, ["--cli"], cwd=tmp_path,
                          extra_env={"HARNESS_CMD": "version"})
    assert cli_proc.returncode == 0, cli_proc.stdout + cli_proc.stderr
    assert "0.1.5-lh" in cli_proc.stdout


def test_artifact_relative_layout_and_env_probe(tmp_path):
    secret = "sk-PROBE-SECRET-1247"
    art = _make_artifact_dir(tmp_path, "probe-token-1247", secret)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    probe = tmp_path / "probe_artifact.light"
    probe.write_text(
        "从 总入口 导入 准备产物布局, 解析产物目录, 解析产物参数, 应用产物参数\n"
        "从 JSON 导入 序列化JSON\n"
        "设 布局 为 准备产物布局()\n"
        "设 参甲 为 解析产物参数([\"--port\", \"not-a-port\"])\n"
        "设 参乙 为 解析产物参数([\"--host\"])\n"
        "设 参丙 为 解析产物参数([\"--bogus\"])\n"
        "设 参丁 为 解析产物参数([\"--help\"])\n"
        "打印 \"LAYOUT=\" + 序列化JSON(布局)\n"
        "打印 \"PARSE=\" + 序列化JSON([应用产物参数(参甲), 应用产物参数(参乙), 参丙[\"未知参数\"], 参丁[\"帮助\"]])\n",
        encoding="utf-8",
    )
    proc = _run_light(str(probe), cwd=elsewhere,
                      extra_env={"HARNESS_ARTIFACT_DIR": str(art)})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("LAYOUT=")), None)
    assert line is not None, proc.stdout
    data = json.loads(line[len("LAYOUT="):])
    parse_line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("PARSE=")), None)
    assert parse_line is not None, proc.stdout
    bad_port_err, missing_err, unknown, help_flag = json.loads(parse_line[len("PARSE="):])
    assert "--port" in bad_port_err
    assert "缺少取值" in missing_err
    assert unknown == "--bogus"
    assert help_flag is True
    assert os.path.normcase(os.path.abspath(data["产物目录"])) == os.path.normcase(str(art))
    assert data["环境键表"]  # 只读键名，不包含值
    assert "OPENAI_API_KEY" in data["环境键表"]
    assert secret not in proc.stdout
    assert (art / "sessions").is_dir() and (art / "data").is_dir()
    assert not (elsewhere / "sessions").exists() and not (elsewhere / "data").exists()


def test_source_server_api_health_live_and_artifact_resources(tmp_path):
    """源码腿真启动服务：/api/health 字段齐全、无 key 泄漏、产物目录相对资源解析。"""
    token = "artifact-token-1247"
    secret = "sk-LIVE-SECRET-1247-DO-NOT-LEAK"
    art = _make_artifact_dir(tmp_path, token, secret)
    elsewhere = tmp_path / "launch_cwd"
    elsewhere.mkdir()
    port_file = tmp_path / "port.txt"
    port = _free_port()

    env = os.environ.copy()
    env.update({
        "HARNESS_ARTIFACT_DIR": str(art),
        "HARNESS_PORT_FILE": str(port_file),
        "HARNESS_WEB_NO_OPEN": "1",
        "HARNESS_WEB_MOCK": "1",
        "HARNESS_WEB_LIFETIME": "120",
        "OPENAI_API_KEY": secret,
    })
    proc = subprocess.Popen(
        [sys.executable, RUNNER, WEB_ENTRY, "--", "--host", "127.0.0.1",
         "--port", str(port), "--unsafe-allow-tools"],
        cwd=elsewhere, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    try:
        deadline = time.time() + 150
        while time.time() < deadline:
            if port_file.is_file() and port_file.read_text(encoding="utf-8").strip():
                break
            if proc.poll() is not None:
                break
            time.sleep(0.3)
        assert port_file.is_file(), "服务未在期限内写出端口文件"
        assert int(port_file.read_text(encoding="utf-8").strip()) == port
        base = f"http://127.0.0.1:{port}"

        # GET /api/health 与 /health 同属非敏感 GET 白名单（未携带 token 亦可访问）
        with urllib.request.urlopen(base + "/api/health", timeout=10) as resp:
            assert resp.status == 200
            body = resp.read().decode("utf-8")
        health = json.loads(body)
        for field in HEALTH_FIELDS:
            assert field in health, f"/api/health 缺少字段：{field}"
        assert health["status"] == "ok"
        assert health["version"]
        assert isinstance(health["capabilities"], list) and health["capabilities"]
        assert "unsafe_tools" in health["capabilities"]
        assert secret not in body and token not in body
        assert "sk-" not in body

        with urllib.request.urlopen(base + "/health", timeout=10) as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8"))["status"] == "ok"

        # 静态资源按产物目录解析，与启动 cwd 解耦
        with urllib.request.urlopen(base + "/", timeout=10) as resp:
            assert resp.status == 200
            assert "ARTIFACT_UI_1247" in resp.read().decode("utf-8")
        assert (art / "sessions").is_dir() and (art / "data").is_dir()
        assert not (elsewhere / "sessions").exists() and not (elsewhere / "data").exists()
    finally:
        proc.terminate()
        try:
            proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
