# -*- coding: utf-8 -*-
"""T-0928 门禁：批 0 纯光明降级桩 + 双轨隔离快照 + D3 安全默认策略。

覆盖判据：
  1. native_stubs/ 下批 0 七模块纯光明（零 py-import）且逐模块原生真编译；
  2. 原生降级冒烟驱动真编译真运行：启动明文打印能力清单、逐桩返回降级值、
     进程树 fail-closed、/health 等价能力接口（健康响应 JSON）可查；
  3. 双轨隔离：src 腿搜索路径永不含 native_stubs；同一入口双轨「导入名 → 解析文件」
     与快照逐项一致，任一腿漂移即红；native_stubs 仅前置到原生腿；
  4. 用 0a/0b 既有扫描脚本对 overlay（批0 文件替换为桩）复跑，确认闭包内被排除
     模块不再有 py-import 强引用；
  5. D3 四项安全策略：默认拒绝（不可被全放行预设绕过）、--unsafe-allow-tools 放行、
     只读放行/写与命令拒绝的明确规则表、每次检查审计日志字段、非降级模式行为不变。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import dual_track as dt  # noqa: E402
from test_support import (  # noqa: E402
    run_light_source, assert_success, out_contains, out_not_contains,
)

SNAPSHOT_PATH = os.path.join(NATIVE_STUBS, "dual_track_snapshot.json")


def _stub_path(name):
    return os.path.join(NATIVE_STUBS, name + ".light")


def _require_toolchain():
    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    return lm


# ---------------------------------------------------------------------------
# 1. 批 0 七模块纯光明 + 逐模块真编译
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", dt.BATCH0_MODULES)
def test_batch0_stub_pure_light_and_compiles(name, tmp_path):
    lm = _require_toolchain()
    path = _stub_path(name)
    assert os.path.isfile(path), f"缺少批0桩：{path}"
    imports = dt.read_imports(path)
    assert imports == [], f"批0桩必须零导入（纯光明），实际：{imports}"
    # 双保险：源码里不能出现模块级 Python 生态导入
    assert not any(dt._is_python_ecosystem(i) for i in imports)
    out = tmp_path / (name + ".exe")
    produced = dt.compile_native_light(
        path, str(out), search_paths=[NATIVE_STUBS, lm], optimize_level=0,
    )
    assert produced and os.path.isfile(produced)
    assert os.path.getsize(produced) > 0


# ---------------------------------------------------------------------------
# 2. 原生降级冒烟驱动：能力清单 / 逐桩降级 / 健康响应（/health 等价接口）
# ---------------------------------------------------------------------------

def _compile_smoke_driver(tmp_path):
    lm = _require_toolchain()
    driver = os.path.join(NATIVE_STUBS, "降级冒烟.light")
    out = tmp_path / "降级冒烟.exe"
    dt.compile_native_light(
        driver, str(out), search_paths=[NATIVE_STUBS, lm], optimize_level=0,
    )
    assert out.is_file() and out.stat().st_size > 0
    return out


def _parse_health(stdout):
    for line in stdout.splitlines():
        if line.startswith("HEALTH "):
            return json.loads(line[len("HEALTH "):])
    raise AssertionError("冒烟输出中没有 HEALTH 行：\n" + stdout[-1200:])


def test_batch0_smoke_native_run_degraded_and_health(tmp_path):
    exe = _compile_smoke_driver(tmp_path)
    audit = tmp_path / "audit.jsonl"
    p = dt.run_native(
        exe,
        env={
            "HARNESS_NATIVE_DEGRADED": "1",
            "HARNESS_DEGRADED_AUDIT_LOG": str(audit),
            "HARNESS_UNSAFE_ALLOW_TOOLS": "0",
        },
        cwd=str(tmp_path),
    )
    assert p.returncode == 0, p.stdout + p.stderr
    out = p.stdout
    # 启动能力清单显式打印（不静默降级）
    assert "原生降级模式启动能力清单" in out
    assert "sandbox: degraded_stub" in out
    assert "tools.bash: 默认拒绝" in out
    assert "当前状态: degraded" in out
    assert "危险工具逃生口: 关" in out
    # 逐桩接口可调且返回明确降级值
    assert "SMOKE 沙箱探测.探测可用后端=" in out and '"可用": false' in out
    assert "SMOKE 沙箱统一.运行分类=runner_failure" in out
    assert "SMOKE 沙箱统一.运行降级=真" in out
    for line in (
        "SMOKE 沙箱_bwrap.冒烟bwrap.可用=假",
        "SMOKE 沙箱_freebsd.冒烟jail.可用=假",
        "SMOKE 沙箱_seatbelt.冒烟seatbelt.可用=假",
        "SMOKE 沙箱_windows.约束已实现=假",
        "SMOKE 进程树.是降级桩=真",
        "SMOKE 进程树.启动=假",
        "SMOKE 进程树.等待退出码=-1",
    ):
        assert line in out, f"缺少冒烟输出：{line}\n{out}"
    assert "SMOKE 进程树.等待标准错误=" in out and "native_stubs" in out
    # /health 等价能力接口
    health = _parse_health(out)
    assert health["status"] == "ok"
    assert health["degraded"] is True
    assert health["mode"] == "native-degraded-stub"
    assert health["stubs"] == dt.BATCH0_MODULES
    assert health["sandbox"] == {
        "available": False, "backend": "native-stub", "strength": "none",
    }
    assert health["unsafe_allow_tools"] is False
    assert any("health" in c for c in health["capabilities"])
    assert set(["时间", "工具", "降级原因", "是否人工确认"]).issubset(
        set(health["policies"]["audit_fields"]))
    assert "native_stubs" in health["degradation_reason"]


def test_batch0_smoke_unsafe_flag_visible_in_health(tmp_path):
    exe = _compile_smoke_driver(tmp_path)
    p = dt.run_native(
        exe,
        env={
            "HARNESS_NATIVE_DEGRADED": "1",
            "HARNESS_DEGRADED_MODE": "0",
            "HARNESS_UNSAFE_ALLOW_TOOLS": "1",
            "HARNESS_DEGRADED_AUDIT_LOG": str(tmp_path / "audit.jsonl"),
        },
        cwd=str(tmp_path),
    )
    assert p.returncode == 0, p.stdout + p.stderr
    health = _parse_health(p.stdout)
    assert health["degraded"] is True
    assert health["unsafe_allow_tools"] is True
    assert "危险工具逃生口: 开" in p.stdout


# ---------------------------------------------------------------------------
# 3. 双轨隔离：搜索路径顺序 + 每导入名解析快照
# ---------------------------------------------------------------------------

def test_search_paths_dual_track_isolation():
    src_paths = [os.path.abspath(p) for p in dt.src_leg_paths()]
    native_paths = [os.path.abspath(p) for p in dt.native_leg_paths()]
    assert all("native_stubs" not in p for p in src_paths), src_paths
    assert src_paths[0].endswith(os.path.join(ROOT, "src"))
    assert src_paths[1].endswith(os.path.join(ROOT, "stdlib"))
    assert native_paths[0] == os.path.abspath(NATIVE_STUBS)
    # 原生腿前置 native_stubs 后仍保留 src/stdlib/light-merge 门面，且不含 gate0
    assert all("gate0" not in p for p in native_paths)
    assert any(p.endswith(os.path.join(ROOT, "src")) for p in native_paths)
    assert any(p.endswith(os.path.join(ROOT, "stdlib")) for p in native_paths)
    lm = dt.light_merge_stdlib()
    assert lm and os.path.abspath(lm) in [os.path.abspath(p) for p in native_paths]


def test_dual_track_import_snapshot_gate():
    with open(SNAPSHOT_PATH, encoding="utf-8") as fh:
        snap = json.load(fh)
    assert snap["batch0_modules"] == dt.BATCH0_MODULES
    for entry, expected in snap["entries"].items():
        actual = dt.dual_track_maps(entry)
        # 任一腿出现新增/删除/改解析目标 → 快照不等 → 红
        assert actual["src"] == expected["src"], f"{entry} src 腿导入解析漂移"
        assert actual["native"] == expected["native"], f"{entry} native 腿导入解析漂移"
        for key in sorted(set(expected["src"]) | set(expected["native"])):
            if expected["src"].get(key) != expected["native"].get(key):
                assert key in expected["diff"]
    # 原生腿里批0模块（凡闭包可达者）都必须解析到 native_stubs，绝不指向 src/stdlib 原实现
    for entry, expected in snap["entries"].items():
        nat = expected["native"]
        for name in dt.BATCH0_MODULES:
            target = nat.get(name)
            if target is not None:
                assert target.startswith("native_stubs/"), (entry, name, target)
            src_target = expected["src"].get(name)
            if src_target is not None:
                assert src_target != target
        # src 腿批0仍解析原实现
        for name in ("沙箱统一", "沙箱探测", "进程树"):
            assert expected["src"].get(name) in (
                "src/沙箱统一.light", "src/沙箱探测.light", "stdlib/进程树.light")


# ---------------------------------------------------------------------------
# 4. 用 0a/0b 扫描脚本真实复跑 overlay（批0 文件替换为桩）
# ---------------------------------------------------------------------------

def _copy_light_tree(src_dir, dst_dir):
    os.makedirs(dst_dir, exist_ok=True)
    for fn in os.listdir(src_dir):
        if not fn.endswith(".light"):
            continue
        s = os.path.join(src_dir, fn)
        if os.path.isfile(s):
            shutil.copy2(s, os.path.join(dst_dir, fn))


def test_phase0_scanners_confirm_no_py_import_in_excluded_modules(tmp_path):
    ci_dir = os.path.join(ROOT, "scripts", "ci")
    if ci_dir not in sys.path:
        sys.path.insert(0, ci_dir)
    import llvm_stdlib_readiness as readiness
    import native_closure_diff as closure_diff

    overlay = tmp_path / "overlay"
    _copy_light_tree(os.path.join(ROOT, "src"), str(overlay / "src"))
    _copy_light_tree(os.path.join(ROOT, "stdlib"), str(overlay / "stdlib"))
    os.makedirs(str(overlay / "examples"), exist_ok=True)
    shutil.copy2(
        os.path.join(ROOT, "examples", "运行Web服务器.light"),
        str(overlay / "examples" / "运行Web服务器.light"),
    )
    # 把 7 个批0 模块在 overlay 中替换为纯光明桩
    replaced = []
    for name in dt.BATCH0_MODULES:
        stub = _stub_path(name)
        candidates = [overlay / "src" / (name + ".light"),
                      overlay / "stdlib" / (name + ".light")]
        targets = [p for p in candidates if p.exists()]
        assert targets, f"overlay 中找不到批0原模块 {name}"
        for target in targets:
            shutil.copy2(stub, str(target))
            replaced.append(str(target.relative_to(overlay)).replace("\\", "/"))
    assert len(replaced) >= 7

    # 0b：真实入口闭包分类复跑
    old_root = closure_diff.REPO_ROOT
    closure_diff.REPO_ROOT = str(overlay)
    try:
        closure = closure_diff.compute_closure(root=str(overlay))
    finally:
        closure_diff.REPO_ROOT = old_root
    nodes = closure["union_nodes"]
    facades = set(closure["facades"])
    for name in dt.BATCH0_MODULES:
        hits = [n for n in nodes.values() if n["name"] == name]
        # 批0 中直接被非批0 模块导入的三个必须仍在闭包里；其余四个原本经
        # 沙箱统一/沙箱探测 间接可达，桩切断导入后从闭包消失，属预期收敛。
        if name in ("沙箱统一", "沙箱探测", "进程树"):
            assert hits, f"批0模块 {name} 不在入口闭包里，overlay 校验失效"
        for node in hits:
            assert node.get("imports") == [], (
                f"{name} 替换桩后仍带导入：{node.get('imports')}")
            classified = closure_diff.classify_closure(node, {}, facades)
            assert classified["python_imports"] == []
    present = {n["name"] for n in nodes.values()}
    assert "沙箱统一" in present and "沙箱探测" in present and "进程树" in present
    # 0a：依赖扫描复跑确认批0模块不再出现在 Python 依赖文件清单
    dep = readiness.dependency_scan(root=str(overlay))
    dep_paths = {row["path"] for row in dep["files"]}
    for name in dt.BATCH0_MODULES:
        for d in ("src", "stdlib"):
            assert f"{d}/{name}.light" not in dep_paths, (
                f"overlay 中 {d}/{name}.light 仍被判为 Python 依赖文件")
    # 0a 文件级导入读取复跑
    project_files = readiness.scan_project_file_list(root=str(overlay))
    for row in project_files:
        if row["name"] in set(dt.BATCH0_MODULES):
            py = [i for i in row["imports"]
                  if readiness.is_python_ecosystem(i)]
            assert py == [], (row["rel_path"], py)


# ---------------------------------------------------------------------------
# 5. D3 安全默认策略（src 轻量解释执行路径验证策略本身；不改 src 腿默认行为）
# ---------------------------------------------------------------------------

def _clean_env(**updates):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("HARNESS_")}
    env.update(updates)
    return env


def _d3_script_run(tmp_path, script_text, env_updates, args=None):
    script = tmp_path / "d3_driver.light"
    script.write_text(script_text, encoding="utf-8")
    cmd = [sys.executable, os.path.join(ROOT, "运行.py"), str(script)]
    if args:
        cmd.extend(["--"] + list(args))
    env = _clean_env(**env_updates)
    return subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(tmp_path), env=env, timeout=120,
    )


def test_d3_default_deny_rules_and_audit_fields(tmp_path):
    audit = tmp_path / "audit_default.jsonl"
    src = '''
从 权限 导入 权限管理器, 预设全放行, 降级策略规则表, 是降级模式, 降级原因文本
段落 主程序:
  设 mgr 为 新建 权限管理器()
  mgr.设置预设(预设全放行)
  打印("DEGRADED=" + 转字符串(是降级模式()))
  打印("READ=" + mgr.检查("读文件", {"路径": "x"}))
  打印("SEARCH=" + mgr.检查("搜索文件", {"模式": "x"}))
  打印("LS=" + mgr.检查("ls", {}))
  打印("WRITE=" + mgr.检查("写文件", {"路径": "x"}))
  打印("EDIT=" + mgr.检查("编辑文件", {"路径": "x"}))
  打印("BASH=" + mgr.检查("bash", {"命令": "echo hi"}))
  打印("UNKNOWN=" + mgr.检查("冷门工具", {}))
  打印("RULES=" + 转字符串(长(降级策略规则表())))
  打印("REASON=" + 降级原因文本())
'''
    r = run_light_source(src, env={
        "HARNESS_NATIVE_DEGRADED": "1",
        "HARNESS_DEGRADED_AUDIT_LOG": str(audit),
        "HARNESS_UNSAFE_ALLOW_TOOLS": "0",
    })
    assert_success(r)
    out = r.output
    out_contains(r, "DEGRADED=True")
    out_contains(r, "READ=放行")
    out_contains(r, "SEARCH=放行")
    out_contains(r, "LS=放行")
    out_contains(r, "WRITE=拒绝")
    out_contains(r, "EDIT=拒绝")
    out_contains(r, "BASH=拒绝")
    out_contains(r, "UNKNOWN=拒绝")
    assert "RULES=4" in out
    assert "native_stubs" in out
    # 每次检查都有审计日志（7 次），含四必备字段
    assert audit.is_file()
    rows = [json.loads(line) for line in
            audit.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == 7, rows
    required = {"时间", "工具", "降级原因", "是否人工确认"}
    for row in rows:
        assert required.issubset(row.keys()), row
        assert isinstance(row["时间"], str) and row["时间"].strip()
        assert float(row["时间"]) > 0
        assert "native_stubs" in row["降级原因"]
        assert row["是否人工确认"] is False
        assert row["模式"] == "degraded"
    by_tool = {row["工具"]: row for row in rows}
    assert by_tool["读文件"]["分类"] == "放行"
    assert by_tool["写文件"]["分类"] == "拒绝"
    assert by_tool["编辑文件"]["分类"] == "拒绝"
    assert by_tool["bash"]["分类"] == "拒绝"


def test_d3_unsafe_allow_tools_flag_and_audit_confirmation(tmp_path):
    src = '''
从 权限 导入 权限管理器, 预设全拒绝
段落 主程序:
  设 mgr 为 新建 权限管理器()
  mgr.设置预设(预设全拒绝)
  打印("READ=" + mgr.检查("读文件", {"路径": "x"}))
  打印("WRITE=" + mgr.检查("写文件", {"路径": "x"}))
  打印("EDIT=" + mgr.检查("编辑文件", {"路径": "x"}))
  打印("BASH=" + mgr.检查("bash", {"命令": "echo hi"}))
'''
    # 无逃生口：默认拒绝（即使预设=全拒绝 也一致；关键看下面带 flag 对照）
    audit1 = tmp_path / "audit_no_flag.jsonl"
    r1 = _d3_script_run(
        tmp_path, src,
        {"HARNESS_NATIVE_DEGRADED": "1",
         "HARNESS_DEGRADED_AUDIT_LOG": str(audit1),
         "HARNESS_UNSAFE_ALLOW_TOOLS": "0"},
    )
    assert r1.returncode == 0, r1.stdout + r1.stderr
    assert "WRITE=拒绝" in r1.stdout and "BASH=拒绝" in r1.stdout

    # 显式命令行 --unsafe-allow-tools 放行危险工具，审计标注人工确认
    audit2 = tmp_path / "audit_flag.jsonl"
    r2 = _d3_script_run(
        tmp_path, src,
        {"HARNESS_NATIVE_DEGRADED": "1",
         "HARNESS_DEGRADED_AUDIT_LOG": str(audit2),
         "HARNESS_UNSAFE_ALLOW_TOOLS": "0"},
        args=["--unsafe-allow-tools"],
    )
    assert r2.returncode == 0, r2.stdout + r2.stderr
    for line in ("READ=放行", "WRITE=放行", "EDIT=放行", "BASH=放行"):
        assert line in r2.stdout, line + "\n" + r2.stdout
    rows = [json.loads(line) for line in
            audit2.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_tool = {row["工具"]: row for row in rows}
    assert by_tool["读文件"]["是否人工确认"] is False
    assert by_tool["写文件"]["是否人工确认"] is True
    assert by_tool["编辑文件"]["是否人工确认"] is True
    assert by_tool["bash"]["是否人工确认"] is True


def test_d3_approval_wiring_and_bash_handler_deny(tmp_path):
    audit = tmp_path / "audit_approval_bash.jsonl"
    src = '''
从 权限 导入 权限管理器, 预设全放行
从 审批 导入 审批管理器, 接线审批到权限, 审批降级规则表
从 工具_bash 导入 bash处理
段落 主程序:
  设 mgr 为 新建 权限管理器()
  mgr.设置预设(预设全放行)
  设 ap 为 新建 审批管理器()
  设 写结果 为 接线审批到权限(mgr, ap, "s1", 1, "写文件", {"路径": "x"})
  打印("AP_WRITE=" + 写结果["分类"])
  打印("AP_WRITE_DEG=" + 转字符串(写结果["降级"]))
  打印("AP_WRITE_NEED=" + 转字符串(写结果["需审批"]))
  设 读结果 为 接线审批到权限(mgr, ap, "s1", 1, "读文件", {"路径": "x"})
  打印("AP_READ=" + 读结果["分类"])
  打印("AP_RULES=" + 转字符串(长(审批降级规则表())))
  设 执行结果 为 bash处理({"命令": "echo D3_MARKER_SHOULD_NOT_RUN"})
  打印("BASH_ERR=" + 执行结果["错误"])
  打印("BASH_CODE=" + 转字符串(执行结果["退出码"]))
'''
    r = run_light_source(src, env={
        "HARNESS_NATIVE_DEGRADED": "1",
        "HARNESS_DEGRADED_AUDIT_LOG": str(audit),
        "HARNESS_UNSAFE_ALLOW_TOOLS": "0",
    })
    assert_success(r)
    out = r.output
    out_contains(r, "AP_WRITE=拒绝")
    out_contains(r, "AP_WRITE_DEG=True")
    out_contains(r, "AP_READ=放行")
    out_contains(r, "AP_RULES=4")
    out_contains(r, "BASH_ERR=D3 降级安全策略拒绝")
    out_contains(r, "BASH_CODE=-1")
    out_not_contains(r, "D3_MARKER_SHOULD_NOT_RUN")
    rows = [json.loads(line) for line in
            audit.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(row.get("阶段") == "bash执行" and row["工具"] == "bash"
               for row in rows)
    assert any(row["工具"] == "写文件" for row in rows)
    assert all({"时间", "工具", "降级原因", "是否人工确认"}.issubset(row.keys())
               for row in rows)


def test_d3_normal_mode_behavior_unchanged(tmp_path):
    audit = tmp_path / "audit_normal.jsonl"
    src = '''
从 权限 导入 权限管理器, 预设全放行
段落 主程序:
  设 mgr 为 新建 权限管理器()
  mgr.设置预设(预设全放行)
  打印("READ=" + mgr.检查("读文件", {"路径": "x"}))
  打印("WRITE=" + mgr.检查("写文件", {"路径": "x"}))
  打印("BASH=" + mgr.检查("bash", {"命令": "echo hi"}))
'''
    r = run_light_source(src, env={
        "HARNESS_NATIVE_DEGRADED": "0",
        "HARNESS_DEGRADED_MODE": "0",
        "HARNESS_DEGRADED_AUDIT_LOG": str(audit),
        "HARNESS_UNSAFE_ALLOW_TOOLS": "0",
    })
    assert_success(r)
    out_contains(r, "READ=放行")
    out_contains(r, "WRITE=放行")
    out_contains(r, "BASH=放行")
    assert not audit.exists() or audit.read_text(encoding="utf-8").strip() == ""