# -*- coding: utf-8 -*-
"""T-1244 门禁：原生入口闭包编译探针常态回归。

两个发布入口：
- src/总入口.light（CLI/headless）
- examples/运行Web服务器.light（Web UI/API）

要求（有 clang 的环境）：
1. tools/native_entry_compile_probe.py 真编译两个入口均 OK，JSON 字段齐全；
2. 产出产物非空、退出码 0；
3. CLI 产物最小启动烟测（HARNESS_CMD=help）退出码 0，输出含用法标题；
4. 探针失败路径：不存在的入口 → ok=false、退出码非 0、JSON 可解析。

说明：不静默 skip。若本机无 clang，探针会报 FAIL（前置条件不满足），由环境补齐；
本测试只在显式 LIGHTHARNESS_PROBE_SKIP=1 时才跳过（人工应急开关，CI 不设）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = str(Path(__file__).resolve().parents[2])
_PROBE = os.path.join(_ROOT, "tools", "native_entry_compile_probe.py")

# 真编译两个入口（CLI ~3 分钟 + Web ~4 分钟）在慢机上也留足余量；
# 覆盖测试卡 verify 的 --timeout=300（marker 优先级高于命令行默认）。
pytestmark = pytest.mark.timeout(900)


@pytest.fixture(scope="module")
def probe_report(tmp_path_factory):
    if os.environ.get("LIGHTHARNESS_PROBE_SKIP") == "1":
        pytest.skip("LIGHTHARNESS_PROBE_SKIP=1")
    out_dir = tmp_path_factory.mktemp("native_entry_probe")
    json_out = out_dir / "report.json"
    proc = subprocess.run(
        [sys.executable, _PROBE, "--json", "--json-out", str(json_out), "--out-dir", str(out_dir)],
        capture_output=True, timeout=1200, cwd=_ROOT,
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    out = proc.stdout.decode("utf-8", "replace")
    err = proc.stderr.decode("utf-8", "replace")
    assert proc.returncode == 0, (
        "入口闭包编译探针失败 rc=%d\nSTDOUT:\n%s\nSTDERR:\n%s"
        % (proc.returncode, out[-2000:], err[-4000:])
    )
    report = json.loads(out)
    assert json_out.is_file()
    return report


def test_probe_report_fields(probe_report):
    for key in ("generated_at", "platform", "system", "machine", "python",
                "clang", "clang_bin", "light_merge", "out_dir", "entries", "all_ok"):
        assert key in probe_report, "缺少字段 %s" % key
    assert probe_report["all_ok"] is True
    entries = {e["entry"]: e for e in probe_report["entries"]}
    assert "src/总入口.light" in entries
    assert "examples/运行Web服务器.light" in entries
    for name in ("src/总入口.light", "examples/运行Web服务器.light"):
        rec = entries[name]
        assert rec["ok"] is True, rec.get("error")
        assert rec["bytes"] > 0
        assert rec["seconds"] > 0
        assert os.path.isfile(rec["artifact"])


def test_cli_artifact_help_smoke(probe_report):
    entries = {e["entry"]: e for e in probe_report["entries"]}
    exe = entries["src/总入口.light"]["artifact"]
    env = dict(os.environ)
    env["HARNESS_CMD"] = "help"
    env.setdefault("HARNESS_WEB_NO_OPEN", "1")
    proc = subprocess.run([exe], capture_output=True, timeout=120, env=env, cwd=_ROOT)
    out = proc.stdout.decode("utf-8", "replace")
    err = proc.stderr.decode("utf-8", "replace")
    assert proc.returncode == 0, "CLI --help 烟测失败 rc=%d\nOUT:\n%s\nERR:\n%s" % (
        proc.returncode, out[-1500:], err[-1500:])
    assert "lightharness CLI 用法" in out, "help 输出异常:\n" + out[-1500:]


def test_probe_failure_path_json(tmp_path):
    proc = subprocess.run(
        [sys.executable, _PROBE, "--json", "--entry", "src/不存在的入口.light", "--out-dir", str(tmp_path)],
        capture_output=True, timeout=120, cwd=_ROOT,
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    out = proc.stdout.decode("utf-8", "replace")
    assert proc.returncode != 0, "不存在的入口应返回非 0"
    report = json.loads(out)
    assert report["all_ok"] is False
    assert report["entries"][0]["ok"] is False
    assert "不存在" in report["entries"][0]["error"]
