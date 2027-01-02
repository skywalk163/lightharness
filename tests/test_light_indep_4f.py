# -*- coding: utf-8 -*-
"""T-1880（4F）ADR-4F 发布链光明化测试。

验证：
1. 纯光明构建器 `scripts/build_native_release.light` 的 check/matrix/prepare-layout
   与过渡基线 `scripts/build_native_release.py` 逐字段一致（路径归一化），可复跑；
2. prepare-layout 生成 sessions/data 与 native-release-manifest.json；
3. 构建骨架在缺少独立 light 时明确失败、不伪报产出；selftest 可核对产物 SHA-256；
4. 已提交 `reports/light_indep/4f_parity.json` 结构/状态诚实（已实现 passed、未验证项
   显式标注），并与本次复跑结果一致；
5. 纯光明脚本静态边界（无 Python 导入/native_stubs 直连）与 ADR 文档存在。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OLD = REPO / "scripts" / "build_native_release.py"
NEW = REPO / "scripts" / "build_native_release.light"
RUNNER = REPO / "运行.py"
PARITY_REPORT = REPO / "reports" / "light_indep" / "4f_parity.json"
ADR = REPO / "docs" / "独立化" / "ADR-4F-发布链光明化.md"


def _env():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _run_old(args, timeout=120):
    return subprocess.run(
        [sys.executable, str(OLD)] + list(args), cwd=str(REPO), env=_env(),
        capture_output=True, text=True, timeout=timeout,
    )


def _run_light(args, timeout=120, extra_env=None):
    env = _env()
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(RUNNER), str(NEW), "--"] + list(args),
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=timeout,
    )


def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _normalize(obj, repo: Path, out_old: Path | None = None, out_new: Path | None = None):
    if isinstance(obj, dict):
        return {k: _normalize(v, repo, out_old, out_new) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_normalize(v, repo, out_old, out_new) for v in obj]
    if isinstance(obj, str):
        s = obj.replace(str(repo), "<ROOT>")
        if out_old is not None:
            s = s.replace(str(out_old), "<OUTDIR>")
        if out_new is not None:
            s = s.replace(str(out_new), "<OUTDIR>")
        return s
    return obj


def test_check_and_matrix_parity_with_baseline(tmp_path):
    old_check = _run_old(["--check", "--json"])
    assert old_check.returncode == 0, old_check.stderr
    new_check = _run_light(["--check", "--json"])
    assert new_check.returncode == 0, new_check.stderr
    oc = json.loads(old_check.stdout)
    nc = json.loads(new_check.stdout)
    assert oc == nc, f"check 输出不一致: old={oc} new={nc}"
    assert oc["ok"] is True
    assert oc["native_entry"] == "examples/运行Web服务器.light"
    assert oc["env_policy"]["secrets_bundled"] is False

    old_mx = _run_old(["--matrix"])
    assert old_mx.returncode == 0, old_mx.stderr
    new_mx = _run_light(["--matrix", "--json"])
    assert new_mx.returncode == 0, new_mx.stderr
    om = json.loads(old_mx.stdout)
    nm = json.loads(new_mx.stdout)
    assert om == nm
    assert [p["id"] for p in om["platforms"]] == [
        "windows-x64", "linux-x64", "darwin-arm64", "darwin-x64",
    ]
    # 报告中的 matrix 哈希与新跑结果一致（matrix 无绝对路径，稳定）
    report = json.loads(PARITY_REPORT.read_text(encoding="utf-8"))
    assert hashlib.sha256(_canon(om).encode()).hexdigest() == \
        report["parity"]["matrix"]["old_sha256"] == report["parity"]["matrix"]["light_sha256"]


def test_prepare_layout_manifest_parity(tmp_path):
    out_old = tmp_path / "old"
    out_new = tmp_path / "new"
    po = _run_old(["--prepare-layout", str(out_old)])
    assert po.returncode == 0, po.stderr
    pn = _run_light(["--prepare-layout", str(out_new), "--json"])
    assert pn.returncode == 0, pn.stderr

    for out in (out_old, out_new):
        assert (out / "sessions").is_dir()
        assert (out / "data").is_dir()
        assert (out / "native-release-manifest.json").is_file()
    mo = json.loads((out_old / "native-release-manifest.json").read_text(encoding="utf-8"))
    mn = json.loads((out_new / "native-release-manifest.json").read_text(encoding="utf-8"))
    assert set(mo.keys()) == set(mn.keys())
    no = _normalize(mo, REPO, out_old, out_new)
    nn = _normalize(mn, REPO, out_old, out_new)
    # 两份输出目录各自归一化为同一个 <OUTDIR>，逐字段比较
    assert _normalize(mo, REPO, out_old, None) == _normalize(mn, REPO, None, out_new)

    # 报告中的 prepare-layout 归一化哈希与复跑一致
    # 注意：归一化时 old/new 均替换为 <OUTDIR>
    norm_o = _normalize(mo, REPO, out_old, None)
    norm_n = _normalize(mn, REPO, None, out_new)
    # 统一把另一方占位也映射：直接各自替换对应目录
    norm_o = _normalize(mo, REPO, out_old, out_new)
    norm_n = _normalize(mn, REPO, out_old, out_new)
    report = json.loads(PARITY_REPORT.read_text(encoding="utf-8"))
    rec = report["parity"]["prepare_layout_manifest"]
    assert rec["equal_after_path_normalization"] is True
    assert hashlib.sha256(_canon(norm_o).encode()).hexdigest() == rec["old_normalized_sha256"]
    assert hashlib.sha256(_canon(norm_n).encode()).hexdigest() == rec["light_normalized_sha256"]
    assert rec["old_normalized_sha256"] == rec["light_normalized_sha256"]

    # 报告中的 check 归一化哈希也一致
    new_check = json.loads(_run_light(["--check", "--json"]).stdout)
    old_check = json.loads(_run_old(["--check", "--json"]).stdout)
    chk = report["parity"]["check"]
    assert chk["equal"] is True
    assert hashlib.sha256(_canon(_normalize(old_check, REPO)).encode()).hexdigest() == chk["old_normalized_sha256"]
    assert hashlib.sha256(_canon(_normalize(new_check, REPO)).encode()).hexdigest() == chk["light_normalized_sha256"]


def test_build_skeleton_fails_honestly_without_light_bin(tmp_path):
    out = tmp_path / "out"
    p = _run_light(["--build", "--out-dir", str(out), "--json"], extra_env={"LIGHT_BIN": "", "LIGHT_INDEP_BIN": ""})
    # main 捕获错误返回 2；stdout 输出 JSON 错误 map
    payload = json.loads(p.stdout)
    assert p.returncode == 2
    assert payload is not None and payload["ok"] is False
    assert "缺少独立 light 可执行" in payload["error"]
    assert not (out / "native-release-manifest.json").exists()
    assert not list(out.glob("lightharness-*"))

    # 指向不存在二进制同样不伪报，且不写最终 manifest
    p2 = _run_light(["--build", "--out-dir", str(out), "--light-bin", str(tmp_path / "nope"), "--json"])
    assert p2.returncode == 2
    assert "编译失败" in p2.stdout or "命令未找到" in p2.stdout or "缺少" in p2.stdout
    assert not (out / "native-release-manifest.json").exists()


def test_selftest_checks_hash_and_manifest(tmp_path):
    art = tmp_path / "artifact.bin"
    content = "fake-artifact-4f-content\n"
    art.write_text(content, encoding="utf-8")
    sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
    p = _run_light(["--selftest", str(art), "--json"])
    assert p.returncode == 0, p.stderr
    res = json.loads(p.stdout)
    assert res["ok"] is True and res["sha256"] == sha and res["bytes"] == len(content.encode("utf-8"))

    manifest = tmp_path / "native-release-manifest.json"
    manifest.write_text(json.dumps({
        "schema": "lightharness-native-release/1",
        "artifact_sha256": sha,
        "artifact_bytes": len(content.encode("utf-8")),
    }), encoding="utf-8")
    p2 = _run_light(["--selftest", str(art), "--manifest", str(manifest), "--json"])
    assert p2.returncode == 0 and json.loads(p2.stdout)["ok"] is True

    manifest.write_text(json.dumps({
        "schema": "lightharness-native-release/1",
        "artifact_sha256": "0" * 64,
        "artifact_bytes": len(content.encode("utf-8")),
    }), encoding="utf-8")
    p3 = _run_light(["--selftest", str(art), "--manifest", str(manifest), "--json"])
    assert p3.returncode == 1
    assert json.loads(p3.stdout)["ok"] is False


def test_parity_report_and_adr_structure():
    report = json.loads(PARITY_REPORT.read_text(encoding="utf-8"))
    assert report["schema"] == "light.indep_4f_parity/v1"
    assert report["task"] == "T-1880" and report["adr"] == "ADR-4F"
    assert "build_native_release.py" in report["roles"]
    assert "build_native_release.light" in report["roles"]
    par = report["parity"]
    assert par["check"]["status"] == "passed" and par["check"]["equal"] is True
    assert par["matrix"]["status"] == "passed" and par["matrix"]["equal"] is True
    prep = par["prepare_layout_manifest"]
    assert prep["status"] == "passed" and prep["equal_after_path_normalization"] is True
    # 未验证项必须诚实标注，不得冒充闭环
    nb = par["native_build_manifest"]
    assert nb["status"] == "未验证"
    assert nb["artifact_sha256_old"] is None and nb["artifact_sha256_light"] is None
    assert report["migration_status"]["native_build"] == "未验证"
    assert report["no_python_build_machine"]["status"] == "未验证"
    assert report["unverified"] and any("无 Python" in x for x in report["unverified"])
    assert report["contract_fields"]["secrets_bundled"] is False
    assert ADR.is_file()
    adr = ADR.read_text(encoding="utf-8")
    for key in ("ADR-4F", "scripts/build_native_release.light", "4f_parity.json",
                "--check", "--matrix", "--prepare-layout", "--build", "--selftest",
                "未验证"):
        assert key in adr


def test_light_builder_static_boundary():
    src = NEW.read_text(encoding="utf-8")
    # 纯光明：无 Python import/子进程 Python 调用/native_stubs 直连
    for banned in ("import subprocess", "import sys", "import os",
                   "from native_stubs", "dual_track", "python3 -c"):
        assert banned not in src, f"build_native_release.light 不应包含 {banned!r}"
    for required in ("--check", "--matrix", "--prepare-layout", "--build",
                     "--selftest", "--light-bin", "LIGHT_BIN", "LIGHT_INDEP_BIN",
                     "native-release-manifest.json", "secrets_bundled"):
        assert required in src
    # 旧脚本保留且仍可直接运行
    assert OLD.is_file()
    old_src = OLD.read_text(encoding="utf-8")
    assert "build_native_release.py" in old_src
    assert "def build_release" in old_src
    # 旧脚本 check 仍可独立执行
    p = _run_old(["--check", "--json"])
    assert p.returncode == 0 and json.loads(p.stdout)["ok"] is True
