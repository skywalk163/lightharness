# -*- coding: utf-8 -*-
"""T-1871（3G2 / ADR-3G2）：依赖清零 + D8 标准库快照 + D13 双闭包清单 + 桩处置。

覆盖：
1. D8：lightharness/stdlib 快照 manifest 完整、漂移检查脚本通过；反跑漂移（同步文件被改、
   fork 被改、未登记新文件、缺失、CRLF、实时 canonical 变化）能红。
2. 执行路径 Python 生态依赖清零：调用 light-merge `native_dep_guard.py`（从 light
   origin/main 只读导出）跑 `src/总入口.light` 闭包，带 native_stubs 前置时 0 Python
   依赖/0 unresolved；不带前置时仅 canonical 被遮蔽 `进程树.light` 的 codecs/ctypes 在
   评审白名单内（永久非执行路径，不计清零）。
3. D13：两份闭包清单（guard 静态视角 vs 实际 native_leg_paths 搜索顺序 BFS）落盘于
   `native_stubs/3g2_manifests.json`；native 闭包与重算一致、0 Python 依赖/0 unresolved。
4. 桩处置：native_stubs 批0沙箱/进程树 与 gate0 ssl/codecs 全部显式 degraded、从 M4
   “照常运行”剔除、不计清零；`native_stubs/降级能力.light` 同步字段且旧契约 token 保留。
5. src 沙箱封装已去 shutil/tempfile Python 生态导入；HARNESS_NATIVE_RUNTIME 分支保持。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STDLIB = ROOT / "stdlib"
DRIFT = ROOT / "scripts" / "check_stdlib_drift.py"
MANIFEST = ROOT / "native_stubs" / "d8_stdlib_manifest.json"
CLOSURES = ROOT / "native_stubs" / "3g2_manifests.json"
ALLOW = ROOT / "native_stubs" / "native_dep_guard_allow.txt"
ENTRY = ROOT / "src" / "总入口.light"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _run(cmd, cwd=None, env=None, timeout=180):
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def _light_repo_candidates():
    out = []
    for key in ("LIGHT_REPO", "LIGHT_MERGE"):
        v = (os.environ.get(key) or "").strip()
        if v:
            out.append(Path(v))
    out += [
        Path("/Users/skywalk/dswork/light"),
        ROOT.parent / "light",
        ROOT.parent / "light-merge",
        Path("/Users/skywalk/dswork/light-merge"),
    ]
    seen = set()
    res = []
    for p in out:
        rp = os.path.realpath(str(p))
        if rp not in seen and os.path.isdir(rp):
            seen.add(rp)
            res.append(Path(rp))
    return res


def _materialize_light_main(dest: Path):
    """从 light 仓 origin/main 只读导出 tools/ci/native_dep_guard.py + stdlib。

    返回 (canonical_root, guard_script, source_repo)。找不到时返回 (None, None, None)。
    """
    for repo in _light_repo_candidates():
        # 1) git origin/main 可用（工作树可能落后，如 dswork/light）
        if (repo / ".git").exists():
            r = _run(["git", "-C", str(repo), "show", "origin/main:tools/ci/native_dep_guard.py"],
                     timeout=60)
            if r.returncode == 0 and "def scan(" in r.stdout:
                dest.mkdir(parents=True, exist_ok=True)
                arch = subprocess.run(
                    ["git", "-C", str(repo), "archive", "origin/main",
                     "tools/ci/native_dep_guard.py", "stdlib"],
                    capture_output=True, timeout=120)
                if arch.returncode == 0:
                    tar = subprocess.run(["tar", "-x", "-C", str(dest)],
                                         input=arch.stdout, capture_output=True, timeout=120)
                    if tar.returncode == 0 and (dest / "tools/ci/native_dep_guard.py").is_file():
                        return dest, dest / "tools/ci/native_dep_guard.py", repo
        # 2) 工作树已有工具
        if (repo / "tools/ci/native_dep_guard.py").is_file() and (repo / "stdlib").is_dir():
            return repo, repo / "tools/ci/native_dep_guard.py", repo
    return None, None, None


@pytest.fixture(scope="module")
def canonical_light(tmp_path_factory):
    dest = tmp_path_factory.mktemp("light_origin_main")
    root, guard, repo = _materialize_light_main(dest)
    if not root or not guard:
        pytest.xfail("未验证：未找到可导出的 light origin/main（native_dep_guard.py + stdlib）")
    return {"root": root, "guard": guard, "repo": repo}


# ---------------------------------------------------------------------------
# D8 快照与漂移检查
# ---------------------------------------------------------------------------
def test_d8_snapshot_manifest_and_drift_checker_pass():
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    synced, forks, deferred = m["synced"], m["fork"], m["deferred"]
    files = {str(p.relative_to(STDLIB)).replace("\\", "/"): p
             for p in STDLIB.rglob("*.light")}
    assert m["schema"] == 1 and "origin/main@" in m["canonical_ref"]
    assert len(files) == len(synced) + len(forks)
    assert set(files) == set(synced) | set(forks)
    assert not (set(synced) & set(forks))
    assert not (set(files) & set(deferred))
    for rel, h in synced.items():
        raw = files[rel].read_bytes()
        assert b"\r" not in raw, f"CRLF: {rel}"
        assert _sha(files[rel]) == h, f"synced hash drift: {rel}"
    for rel, rec in forks.items():
        assert rec.get("reason", "").strip(), f"fork 缺原因: {rel}"
        assert _sha(files[rel]) == rec["sha256"], f"fork hash drift: {rel}"
    for rel, rec in deferred.items():
        assert rec.get("reason", "").strip(), f"deferred 缺原因: {rel}"
    # 5 个 lightharness 独有模块必须显式在 fork 清单（含 T-1868 的流式TLS）
    for name in ("UTF8增量解码器.light", "事件循环.light", "代理运行时.light",
                 "套接字.light", "流式TLS.light"):
        assert name in forks and forks[name]["kind"] == "lightharness_unique"
        assert forks[name]["canonical_sha256"] is None
    # T-1868 的 TLS 门面已包含在快照 fork 中
    tls = (STDLIB / "流式TLS.light").read_text(encoding="utf-8")
    assert "原生TLS可用" in tls and "tls_wrap(" in tls and "TLS不可用错误" in tls
    # 不允许魔数遮蔽同名 Python 腿（T-1133 旧契约在 snapshot 中也成立）
    for rel, p in files.items():
        py = p.with_suffix(".py")
        if py.exists():
            head = "".join(p.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)[:2])
            assert "纯光明实现" not in head, f"双实现模块含纯光明魔数: {rel}"

    r = _run([sys.executable, str(DRIFT)], cwd=ROOT)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout and "[stdlib-drift]" in r.stdout


def _copy_snapshot(tmp_path: Path) -> Path:
    dst = tmp_path / "stdlib"
    dst.mkdir(parents=True, exist_ok=True)
    for p in STDLIB.rglob("*.light"):
        rel = p.relative_to(STDLIB)
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dst / rel)
    return dst


def test_d8_drift_checker_turns_red_on_regressions(tmp_path):
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))

    counter = {"n": 0}

    def run_case(mutator, expected):
        counter["n"] += 1
        d = _copy_snapshot(tmp_path / f"case_{counter['n']}")
        mutator(d)
        r = _run([sys.executable, str(DRIFT), "--lh-stdlib", str(d), "--manifest", str(MANIFEST)], cwd=ROOT)
        assert r.returncode == 1, f"应阻断但通过: {expected}\n{r.stdout}\n{r.stderr}"
        assert expected in (r.stdout + r.stderr), (expected, r.stdout, r.stderr)

    synced_rel = sorted(m["synced"])[0]
    fork_rel = sorted(m["fork"])[0]
    mutate = {
        "synced": lambda d: (d / synced_rel).write_bytes((d / synced_rel).read_bytes() + b"\n# drift\n"),
        "fork": lambda d: (d / fork_rel).write_bytes((d / fork_rel).read_bytes() + b"\n# drift\n"),
        "unregistered": lambda d: (d / "未登记模块.light").write_text("# x\n", encoding="utf-8"),
        "missing": lambda d: (d / synced_rel).unlink(),
        "crlf": lambda d: (d / synced_rel).write_bytes((d / synced_rel).read_bytes().replace(b"\n", b"\r\n", 1)),
    }
    for expected, fn in [
        ("同步漂移", mutate["synced"]),
        ("fork 漂移", mutate["fork"]),
        ("未登记文件", mutate["unregistered"]),
        ("缺失同步文件", mutate["missing"]),
        ("CRLF", mutate["crlf"]),
    ]:
        run_case(fn, expected)


def test_d8_drift_checker_turns_red_when_live_canonical_changes(canonical_light, tmp_path):
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    synced_rel = sorted(m["synced"])[0]
    src = canonical_light["root"] / "stdlib"
    fake_root = tmp_path / "fake_light"
    fake_std = fake_root / "stdlib"
    fake_std.mkdir(parents=True)
    for p in src.rglob("*.light"):
        rel = p.relative_to(src)
        (fake_std / rel).parent.mkdir(parents=True, exist_ok=True)
        os.symlink(p, fake_std / rel)
    target = fake_std / synced_rel
    target.unlink()
    target.write_bytes(src.joinpath(synced_rel).read_bytes() + b"\n# canonical changed\n")
    r = _run([sys.executable, str(DRIFT), "--light-merge", str(fake_root)], cwd=ROOT)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "canonical 已变更" in r.stdout

    # 真实 canonical（导出快照）对拍应为绿；若 origin/main 已前进则天然变红（要求同步）
    live = _run([sys.executable, str(DRIFT), "--light-merge", str(canonical_light["root"])], cwd=ROOT)
    assert live.returncode == 0, "实时 canonical 已前进，快照需同步：\n" + live.stdout + live.stderr


# ---------------------------------------------------------------------------
# D13 依赖清零与双闭包清单
# ---------------------------------------------------------------------------
def test_guard_closure_zero_python_deps_with_native_stubs(canonical_light):
    canon = canonical_light["root"]
    guard = canonical_light["guard"]
    r = _run([
        sys.executable, str(guard),
        "--entry", str(ENTRY),
        "--root", str(canon),
        "--extra-search", str(ROOT / "native_stubs"),
        "--json",
    ], cwd=ROOT)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    res = json.loads(r.stdout)
    assert res["ok"] is True, res.get("python_dependencies")
    assert res["python_dependencies"] == []
    assert res["unresolved"] == []
    assert res["closure_light_count"] >= 120
    stored = json.loads(CLOSURES.read_text(encoding="utf-8"))
    gm = stored["guard_manifest"]
    assert gm["ok"] is True and gm["python_dependencies"] == [] and gm["unresolved"] == []
    assert gm["closure_light_count"] == res["closure_light_count"], (
        f"guard 闭包清单过期: stored={gm['closure_light_count']} actual={res['closure_light_count']}"
    )
    # 沙箱封装文件确实已被解析（不是全桩遮蔽入口闭包）
    mods = set(gm["closure_modules"])
    assert {"沙箱_bwrap.light", "沙箱探测.light", "进程树.light", "总入口.light"} <= mods


def test_guard_allow_only_for_shadowed_canonical_process_tree(canonical_light):
    canon = canonical_light["root"]
    guard = canonical_light["guard"]
    allow_text = ALLOW.read_text(encoding="utf-8")
    assert "codecs" in allow_text and "ctypes" in allow_text
    r = _run([
        sys.executable, str(guard),
        "--entry", str(ENTRY),
        "--root", str(canon),
        "--allow", str(ALLOW),
        "--json",
    ], cwd=ROOT)
    assert r.returncode == 0, r.stdout[-1000:] + r.stderr[-1000:]
    res = json.loads(r.stdout)
    assert res["ok"] is True
    assert res["unresolved"] == []
    deps = {d["module"]: d for d in res["python_dependencies"]}
    assert set(deps) == {"codecs", "ctypes"}, deps.keys()
    for d in deps.values():
        assert d["allowed"] is True
        assert all(ref["file"].endswith("stdlib/进程树.light") for ref in d["references"])
    stored = json.loads(CLOSURES.read_text(encoding="utf-8"))
    ba = stored["guard_baseline_allow_manifest"]
    assert ba["ok"] is True
    assert {d["module"] for d in ba["python_dependencies"]} == {"codecs", "ctypes"}
    assert all(d["allowed"] for d in ba["python_dependencies"])
    assert ba["closure_light_count"] == res["closure_light_count"]


def _native_closure(repo: Path, canon_stdlib: Path):
    if str(ROOT / "native_stubs") not in sys.path:
        sys.path.insert(0, str(ROOT / "native_stubs"))
    import dual_track as dt
    paths = [str(repo / "native_stubs"), str(repo / "src"), str(repo / "stdlib"),
             str(canon_stdlib)]
    files, seen = [], set()
    pyrefs, unresolved = {}, {}
    q = deque([str(ENTRY)])
    while q:
        f = q.popleft()
        if f in seen:
            continue
        seen.add(f)
        files.append(f)
        for name in dt.read_imports(f):
            hit = None
            for d in paths:
                c = os.path.join(d, name + ".light")
                if os.path.isfile(c):
                    hit = c
                    break
            if hit:
                if hit not in seen:
                    q.append(hit)
            elif dt._is_python_ecosystem(name):
                pyrefs.setdefault(name, []).append(f)
            else:
                unresolved.setdefault(name, []).append(f)

    def rel(f):
        f = os.path.abspath(f)
        for prefix, label in [(str(repo / "native_stubs"), "native_stubs/"),
                              (str(repo / "src"), "src/"),
                              (str(repo / "stdlib"), "stdlib/")]:
            if f.startswith(prefix + "/"):
                return label + f[len(prefix) + 1:]
        if f.startswith(str(canon_stdlib) + "/"):
            return "light-merge/stdlib/" + f[len(str(canon_stdlib)) + 1:]
        return f

    return sorted(rel(f) for f in files), sorted(pyrefs), sorted(unresolved)


def test_d13_two_closure_manifests_and_stub_dispositions(canonical_light):
    stored = json.loads(CLOSURES.read_text(encoding="utf-8"))
    canon_std = canonical_light["root"] / "stdlib"
    files, pyrefs, unresolved = _native_closure(ROOT, canon_std)
    nm = stored["native_leg_closure_manifest"]
    assert nm["search_order"] == ["native_stubs", "src", "stdlib", "light-merge/stdlib"]
    assert nm["include_gate0"] is False
    assert nm["closure_light_count"] == len(files)
    assert nm["closure_files"] == files
    assert nm["python_dependencies"] == pyrefs == []
    assert nm["unresolved"] == unresolved == []
    assert "native_stubs/进程树.light" in files
    assert "native_stubs/沙箱统一.light" in files
    assert "native_stubs/沙箱探测.light" in files
    assert not any(f.startswith("native_stubs/gate0/") for f in files)
    # 两份闭包清单独立落盘且口径可区分（guard 静态门禁视角 vs native 实际搜索顺序）
    gm = stored["guard_manifest"]
    assert gm["closure_light_count"] != nm["closure_light_count"] or gm["args"] != nm["search_order"]

    # 桩处置：9 项全部显式 degraded/不计清零/从 M4 剔除
    disp = {d["module"]: d for d in stored["stub_dispositions"]}
    assert set(disp) == {"沙箱统一", "沙箱探测", "沙箱_bwrap", "沙箱_freebsd",
                         "沙箱_seatbelt", "沙箱_windows", "进程树",
                         "gate0/ssl", "gate0/codecs"}
    for name, d in disp.items():
        assert d["m4_normal_run"] is False, name
        assert d["counted_as_cleared"] is False, name
        assert "degraded" in d["status"], (name, d["status"])
        assert (ROOT / d["file"]).is_file(), d["file"]
    excluded = set(stored["m4_normal_run_excluded"])
    assert excluded == set(disp)
    assert {"沙箱统一", "进程树", "gate0/ssl", "gate0/codecs"} <= excluded

    stub = (ROOT / "native_stubs" / "降级能力.light").read_text(encoding="utf-8")
    for token in ("桩处置表", "M4照常运行剔除清单", "M4照常运行项()",
                  "stubs_counted_as_cleared", "gate0/ssl", "gate0/codecs",
                  "能力清单()", "健康响应()", "健康响应JSON()",
                  "deny_unless_unsafe_allow_tools", "audit_fields"):
        assert token in stub, f"native_stubs/降级能力.light 缺少 {token}"
    assert "沙箱统一" in stub and "沙箱_windows" in stub


# ---------------------------------------------------------------------------
# 源码腿依赖清理与 HARNESS_NATIVE_RUNTIME 兼容
# ---------------------------------------------------------------------------
def test_sandbox_encapsulation_sources_drop_python_ecosystem_imports():
    for rel in ("src/沙箱_bwrap.light", "src/沙箱探测.light", "src/沙箱_windows.light"):
        raw = (ROOT / rel).read_bytes()
        assert b"\r" not in raw, f"CRLF: {rel}"
    bwrap = (ROOT / "src/沙箱_bwrap.light").read_text(encoding="utf-8")
    for banned in ("导入 shutil", "导入 tempfile", "导入 os"):
        assert banned not in bwrap
    for needed in ("_查找命令(", "目录存在(", "路径连接(", "环境变量("):
        assert needed in bwrap, needed
    probe = (ROOT / "src/沙箱探测.light").read_text(encoding="utf-8")
    assert "导入 shutil" not in probe
    assert "import shutil" not in probe


def test_harness_native_runtime_branches_preserved():
    for rel in ("src/系统接口.light" if False else "stdlib/系统接口.light",
                "src/会话存储.light", "src/web服务器.light", "src/生产挂载.light"):
        text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        assert "HARNESS_NATIVE_RUNTIME" in text, rel
    sysapi = (ROOT / "stdlib/系统接口.light").read_text(encoding="utf-8")
    assert '设置环境变量("HARNESS_NATIVE_RUNTIME", "1")' in sysapi
    assert '环境变量("HARNESS_NATIVE_RUNTIME", "") == "1"' in (
        ROOT / "stdlib/HTTP服务端.light").read_text(encoding="utf-8")
