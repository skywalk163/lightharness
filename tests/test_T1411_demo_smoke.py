# -*- coding: utf-8 -*-
"""T-1411 验收：scripts/demo_smoke.py 可演示 demo 冒烟校验。

覆盖：
  * 临时 demo 目录：exit 0 + 固定标记 → ok:true（目录与 demo.json 两种传法）；
  * 非 0 退出 → ok:false, reason:"exit_code"；
  * 超时（manifest.timeout_s 与 --timeout-s 覆盖）→ 终止子进程, reason:"timeout"；
  * 缺固定标记 / 坏 JSON / 缺字段 / 坏类型 manifest → 非零退出与可机读原因；
  * 字符串命令 / 列表命令，cwd=demo 目录；
  * --out 落盘与 stdout 一致；尾部截断 + 脱敏；
  * 真实 examples/fde_demo 跑一次并断言 ok:true（离线，不依赖外网）。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "demo_smoke.py"
DEMO_DIR = ROOT / "examples" / "fde_demo"
PY = sys.executable
RESULT_KEYS = ("demo", "command", "ok", "exit_code", "duration_ms",
               "reason", "stdout_tail", "stderr_tail")


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run_cli(*args, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(SCRIPT), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_env(), timeout=timeout,
    )


def make_demo(base: Path, name: str, manifest: dict | str | None = None,
              expected: str | None = None) -> Path:
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    if manifest is not None:
        text = (manifest if isinstance(manifest, str)
                else json.dumps(manifest, ensure_ascii=False))
        (d / "demo.json").write_text(text, encoding="utf-8")
    if expected is not None:
        (d / "expected.txt").write_text(expected, encoding="utf-8")
    return d


def manifest_with(smoke, *, cmd=None, timeout_s=20, **extra) -> dict:
    data = {
        "name": "tmp-demo",
        "description": "T-1411 临时测试 demo",
        "cmd": cmd if cmd is not None else [PY, "-c", "print('CMD_OK')"],
        "smoke": smoke,
        "timeout_s": timeout_s,
    }
    data.update(extra)
    return data


def parse_json_stdout(proc: subprocess.CompletedProcess) -> dict:
    text = proc.stdout.strip()
    assert text, f"stdout 为空（rc={proc.returncode}, stderr={proc.stderr!r}）"
    data = json.loads(text)
    assert isinstance(data, dict)
    return data


def test_script_is_stdlib_only_and_offline():
    assert SCRIPT.is_file(), "缺 scripts/demo_smoke.py"
    src = SCRIPT.read_text(encoding="utf-8")
    compile(src, str(SCRIPT), "exec")
    for forbidden in ("import requests", "import urllib", "import http", "http.client",
                      "import socket", "urlopen"):
        assert forbidden not in src, f"demo_smoke.py 不应包含网络能力：{forbidden}"


def test_ok_demo_dir_and_manifest_path(tmp_path):
    smoke = [PY, "-c",
             "import os; print('DEMO_OK tmp_demo'); print('CWD=' + os.getcwd())"]
    d = make_demo(tmp_path, "okdemo", manifest_with(smoke),
                  expected="DEMO_OK tmp_demo\n")
    proc = run_cli(d, "--json")
    assert proc.returncode == 0, proc.stderr
    data = parse_json_stdout(proc)
    assert set(data) == set(RESULT_KEYS)
    assert data["ok"] is True
    assert data["exit_code"] == 0
    assert data["reason"] == "ok"
    assert data["demo"] == "tmp-demo"
    assert data["command"] == smoke
    assert isinstance(data["duration_ms"], int) and data["duration_ms"] >= 0
    assert "DEMO_OK tmp_demo" in data["stdout_tail"]
    cwd_lines = [ln for ln in data["stdout_tail"].splitlines()
                 if ln.startswith("CWD=")]
    assert cwd_lines, data["stdout_tail"]
    assert Path(cwd_lines[0][4:]).resolve() == d.resolve()

    # 传 demo.json 等价于传 demo 目录
    proc2 = run_cli(d / "demo.json", "--json")
    assert proc2.returncode == 0, proc2.stderr
    data2 = parse_json_stdout(proc2)
    assert data2["ok"] is True and data2["demo"] == "tmp-demo"
    assert data2["command"] == smoke


def test_exit_code_nonzero_fails(tmp_path):
    smoke = [PY, "-c", "import sys; print('about to fail'); sys.exit(3)"]
    d = make_demo(tmp_path, "exit3", manifest_with(smoke))
    proc = run_cli(d, "--json")
    assert proc.returncode == 1
    data = parse_json_stdout(proc)
    assert data["ok"] is False
    assert data["exit_code"] == 3
    assert data["reason"] == "exit_code"
    assert "about to fail" in data["stdout_tail"]


def test_timeout_from_manifest_kills_and_reports(tmp_path):
    smoke = [PY, "-u", "-c",
             "import time; print('sleep-start', flush=True); time.sleep(30)"]
    d = make_demo(tmp_path, "slow", manifest_with(smoke, timeout_s=1))
    t0 = time.monotonic()
    proc = run_cli(d, "--json", timeout=40)
    elapsed = time.monotonic() - t0
    assert proc.returncode == 1
    data = parse_json_stdout(proc)
    assert data["ok"] is False
    assert data["reason"] == "timeout"
    assert elapsed < 15, f"超时后未及时终止子进程：{elapsed:.1f}s"
    assert "sleep-start" in data["stdout_tail"]


def test_timeout_cli_override(tmp_path):
    smoke = [PY, "-u", "-c", "import time; time.sleep(30)"]
    d = make_demo(tmp_path, "slow2", manifest_with(smoke, timeout_s=60))
    t0 = time.monotonic()
    proc = run_cli(d, "--json", "--timeout-s", "1", timeout=40)
    elapsed = time.monotonic() - t0
    assert proc.returncode == 1
    data = parse_json_stdout(proc)
    assert data["ok"] is False
    assert data["reason"] == "timeout"
    assert elapsed < 15, f"--timeout-s 覆盖未生效：{elapsed:.1f}s"


def test_bad_timeout_arg_is_rejected(tmp_path):
    d = make_demo(tmp_path, "badarg",
                  manifest_with([PY, "-c", "print('x')"]))
    proc = run_cli(d, "--json", "--timeout-s", "0")
    assert proc.returncode == 1
    data = parse_json_stdout(proc)
    assert data["ok"] is False
    assert data["reason"].startswith("bad_args")


def test_missing_expected_marker_fails(tmp_path):
    smoke = [PY, "-c", "print('no marker here')"]
    d = make_demo(tmp_path, "nomarker", manifest_with(smoke),
                  expected="DEMO_OK required\n")
    proc = run_cli(d, "--json")
    assert proc.returncode == 1
    data = parse_json_stdout(proc)
    assert data["ok"] is False
    assert data["exit_code"] == 0
    assert data["reason"] == "missing_marker"


def test_manifest_expected_marker_supported(tmp_path):
    smoke = [PY, "-c", "print('MANIFEST_MARKER')"]
    d = make_demo(tmp_path, "manifest_marker",
                  manifest_with(smoke, expected="MANIFEST_MARKER"))
    proc = run_cli(d, "--json")
    assert proc.returncode == 0, proc.stderr
    data = parse_json_stdout(proc)
    assert data["ok"] is True and data["reason"] == "ok"


@pytest.mark.parametrize("case", ["bad_json", "missing_smoke", "bad_timeout",
                                  "bad_cmd_type"])
def test_bad_manifest_errors_nonzero(tmp_path, case):
    if case == "bad_json":
        manifest = "{ not valid json"
    elif case == "missing_smoke":
        manifest = manifest_with([PY, "-c", "print('x')"])
        manifest.pop("smoke")
    elif case == "bad_timeout":
        manifest = manifest_with([PY, "-c", "print('x')"], timeout_s="abc")
    else:
        manifest = manifest_with([PY, "-c", "print('x')"], cmd=123)
    d = make_demo(tmp_path, f"bad_{case}", manifest)
    proc = run_cli(d, "--json")
    assert proc.returncode != 0
    data = parse_json_stdout(proc)
    assert data["ok"] is False
    assert data["reason"].startswith("manifest_error")
    assert data["exit_code"] is None


def test_missing_manifest_or_path_errors(tmp_path):
    d = tmp_path / "empty_demo"
    d.mkdir()
    proc = run_cli(d, "--json")
    assert proc.returncode != 0
    data = parse_json_stdout(proc)
    assert data["ok"] is False and data["reason"].startswith("manifest_error")

    proc2 = run_cli(tmp_path / "nope", "--json")
    assert proc2.returncode != 0
    data2 = parse_json_stdout(proc2)
    assert data2["ok"] is False and data2["reason"].startswith("manifest_error")


def test_string_command_supported(tmp_path):
    smoke = f'"{PY}" -c "print(\'DEMO_OK string\')"'
    d = make_demo(tmp_path, "strcmd", manifest_with(smoke),
                  expected="DEMO_OK string")
    proc = run_cli(d, "--json")
    assert proc.returncode == 0, proc.stderr
    data = parse_json_stdout(proc)
    assert data["ok"] is True
    assert data["command"] == smoke
    assert "DEMO_OK string" in data["stdout_tail"]


def test_out_file_tail_truncation_and_redaction(tmp_path):
    code = (
        "print('A' * 6000)\n"
        "print('secret=sk-abcdef1234567890')\n"
        "print('Authorization: Bearer tok_abc123')\n"
        "print('tail-end')"
    )
    smoke = [PY, "-c", code]
    d = make_demo(tmp_path, "redact",
                  manifest_with(smoke, timeout_s=20, expected="tail-end"))
    out_file = tmp_path / "sub" / "result.json"
    proc = run_cli(d, "--json", "--out", out_file)
    assert proc.returncode == 0, proc.stderr
    data = parse_json_stdout(proc)
    saved = json.loads(out_file.read_text(encoding="utf-8"))
    assert saved == data
    tail = data["stdout_tail"]
    assert "tail-end" in tail
    assert len(tail) < 3000, "超长 stdout 未被尾部截断"
    assert "sk-abcdef1234567890" not in tail
    assert "tok_abc123" not in tail
    assert "[已脱敏]" in tail


def test_human_output_without_json(tmp_path):
    smoke = [PY, "-c", "print('HUMAN_OK')"]
    d = make_demo(tmp_path, "human", manifest_with(smoke), expected="HUMAN_OK")
    proc = run_cli(d)
    assert proc.returncode == 0, proc.stderr
    assert "[demo_smoke]" in proc.stdout
    assert "ok      : True" in proc.stdout


def test_real_example_fde_demo_ok():
    assert (DEMO_DIR / "demo.json").is_file(), "缺 T-1410 标准件 examples/fde_demo"
    manifest = json.loads((DEMO_DIR / "demo.json").read_text(encoding="utf-8"))
    proc = run_cli(DEMO_DIR, "--json", timeout=120)
    assert proc.returncode == 0, f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    data = parse_json_stdout(proc)
    assert data["ok"] is True
    assert data["exit_code"] == 0
    assert data["reason"] == "ok"
    assert data["demo"] == manifest["name"]
    assert data["command"] == manifest["smoke"]
    assert "DEMO_OK fde_business_view_demo" in data["stdout_tail"]