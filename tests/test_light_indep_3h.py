#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-3H（T-1873）测试：动态加载分层（核心静态清单 / 外部插件动态加载 / JS-TS 明确不支持）。

验证：
1. scripts/gen_static_plugin_mount.py 确定性生成核心内置插件静态挂载清单，
   且 src/生产挂载.light 内嵌块与 --check 一致（plugin/tool 冲突 0）。
2. Python/src 腿在 HARNESS_NATIVE_RUNTIME=1 下不再默认跳过，核心挂载结果
   与静态清单一致（工具名去重后冲突 0）。
3. 本地外部光明插件（installed.json + 入口 .light）动态加载并真实执行其工具；
   坏插件/JS 入口失败诊断可读且不影响核心工具表。
4. JS/TS 插件在安装命令被明确拒绝（不翻译、不按光明插件安装，DSH mcp__dsh__* 为 compat-only）；
   原生动态加载路径有明确能力声明与可读错误。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GEN = REPO / "scripts" / "gen_static_plugin_mount.py"
MOUNT = REPO / "src" / "生产挂载.light"
RUNNER = REPO / "运行.py"


def _find_lightplugin() -> Path | None:
    cands = []
    if os.environ.get("LIGHTPLUGIN"):
        cands.append(Path(os.environ["LIGHTPLUGIN"]))
    cands.append(Path.home() / "dswork" / "lightplugin")
    p = REPO.resolve()
    for _ in range(5):
        cands.append(p / "lightplugin")
        cands.append(p.parent / "lightplugin")
        if p.parent == p:
            break
        p = p.parent
    for c in cands:
        if (c / "集成" / "生产挂载.light").is_file():
            return c.resolve()
    return None


def _env(lp: Path | None, extra: dict | None = None) -> dict:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    if lp is not None:
        env["LIGHTPLUGIN"] = str(lp)
    if extra:
        env.update(extra)
    return env


def _run_probe(tmp_path: Path, text: str, env: dict, timeout: int = 120) -> str:
    probe = tmp_path / "probe_3h.light"
    probe.write_text(text, encoding="utf-8", newline="\n")
    proc = subprocess.run(
        [sys.executable, str(RUNNER), str(probe)],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=timeout,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    assert proc.returncode == 0, out[-2500:]
    return out


def test_static_manifest_generator_and_embedded_check():
    lp = _find_lightplugin()
    if lp is None:
        pytest.skip("缺少 lightplugin 仓（静态清单来源无法验证）")
    cmd = [sys.executable, str(GEN), "--root", str(lp), "--format", "json"]
    p1 = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert p1.returncode == 0, p1.stderr
    p2 = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert p1.stdout == p2.stdout, "生成器输出非确定性"
    manifest = json.loads(p1.stdout)
    assert manifest["plugin_count"] == len(manifest["plugins"]) > 0
    assert manifest["tool_count"] == sum(p["tool_count"] for p in manifest["plugins"])
    assert manifest["tool_count"] == manifest["unique_tool_count"]
    assert manifest["duplicate_tools_in_map"] == []
    assert manifest["plugins_without_map_entry"] == []
    assert all(p["name"] for p in manifest["plugins"])
    # 内嵌静态块与生成器一致（生成器 --check 也独立校验）
    chk = subprocess.run(
        [sys.executable, str(GEN), "--root", str(lp), "--check", str(MOUNT)],
        capture_output=True, text=True, timeout=60,
    )
    assert chk.returncode == 0, chk.stderr
    text = MOUNT.read_text(encoding="utf-8")
    assert "# >>> STATIC_PLUGIN_MOUNT_BEGIN" in text
    assert "静态插件名表" in text and "静态插件工具表" in text
    for p in manifest["plugins"]:
        assert p["name"] in text
    # 反跑：把内嵌块改坏，--check 必须变红
    bad = MOUNT.parent.parent / "__tmp_bad_mount_3h.light"
    try:
        bad.write_text(text.replace('静态插件名表 为 ["', '静态插件名表 为 ["篡改', 1),
                       encoding="utf-8", newline="\n")
        chk_bad = subprocess.run(
            [sys.executable, str(GEN), "--root", str(lp), "--check", str(bad)],
            capture_output=True, text=True, timeout=60,
        )
        assert chk_bad.returncode != 0, "生成器 --check 反跑未变红"
    finally:
        if bad.exists():
            bad.unlink()


def test_core_static_mount_no_default_skip(tmp_path):
    lp = _find_lightplugin()
    if lp is None:
        pytest.skip("缺少 lightplugin 仓（核心挂载无法验证）")
    manifest = json.loads(subprocess.run(
        [sys.executable, str(GEN), "--root", str(lp), "--format", "json"],
        capture_output=True, text=True, timeout=60,
    ).stdout)
    probe = '''从 工具 导入 工具注册表
从 生产挂载 导入 挂载全部插件, 静态插件数, 静态工具数统计, 静态挂载摘要, 原生动态能力声明
段落 主():
  打印 "静态插件数=" + 转字符串(静态插件数())
  打印 "静态工具数=" + 转字符串(静态工具数统计())
  设 表 为 新建 工具注册表()
  设 回来 为 挂载全部插件(表)
  设 名 为 表.名单()
  打印 "工具数=" + 转字符串(长度(名))
  设 去重 为 {}
  遍历 x 之 名:
    设 去重[x] 为 真
  打印 "唯一工具数=" + 转字符串(长度(去重))
  打印 "冲突=" + 转字符串(长度(名) - 长度(去重))
  打印 "回表同=" + 转字符串(回来 == 表)
  打印 "摘要插件数=" + 转字符串(静态挂载摘要()["核心插件数"])
  设 能力 为 原生动态能力声明()
  打印 "JS能力=" + 能力["JS/TS插件"]
'''
    # 关键反跑：即使 HARNESS_NATIVE_RUNTIME=1 也不得默认跳过核心挂载
    out = _run_probe(tmp_path, probe, _env(lp, {"HARNESS_NATIVE_RUNTIME": "1"}), timeout=180)
    kv = {}
    for line in out.splitlines():
        if "=" in line and not line.startswith(" "):
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    assert "跳过" not in out, out[-1200:]
    assert kv.get("静态插件数") == str(manifest["plugin_count"]), out[-1200:]
    assert kv.get("静态工具数") == str(manifest["tool_count"]), out[-1200:]
    assert int(kv.get("工具数", "0")) >= manifest["tool_count"], out[-1200:]
    assert kv.get("唯一工具数") == kv.get("工具数"), out[-1200:]
    assert kv.get("冲突") == "0", out[-1200:]
    assert kv.get("回表同") == "True"
    assert kv.get("摘要插件数") == str(manifest["plugin_count"])
    assert "JS/TS" in kv.get("JS能力", "") and "不支持" in kv.get("JS能力", "")
    # 静态源码不再含原生默认跳过分支
    src = MOUNT.read_text(encoding="utf-8")
    assert "原生独立产物跳过 lightplugin" not in src
    assert "原生标记" not in src
    assert 'HARNESS_NATIVE_RUNTIME' not in src or "不再默认跳过" in src


def test_external_plugin_dynamic_load_diagnostics_and_js_reject(tmp_path):
    lp = _find_lightplugin()
    if lp is None:
        pytest.skip("缺少 lightplugin 仓（宿主工具运行依赖）")
    plugin_dir = tmp_path / "ext_plugins"
    plugin_dir.mkdir()
    good = plugin_dir / "外部回声.light"
    good.write_text('''从 工具 导入 造工具定义, 造工具结果
段落 外部处理(参数):
  返回 造工具结果("外部插件回声ok", 假)
段落 挂载(注册表):
  设 模式 为 ["type": "object", "properties": ["名字": ["type": "string", "description": "名字"]], "required": []]
  注册表.注册(造工具定义("外部回声", "外部插件测试工具", 模式, 外部处理))
导出 挂载, 外部处理
''', encoding="utf-8", newline="\n")
    bad = plugin_dir / "坏插件.light"
    bad.write_text("段落 非挂载():\n  返回 1\n", encoding="utf-8", newline="\n")
    js_entry = plugin_dir / "上游.js"
    js_entry.write_text("module.exports = {};\n", encoding="utf-8", newline="\n")
    data_root = tmp_path / "data"
    data_root.mkdir()
    (data_root / "installed.json").write_text(json.dumps([
        {"name": "好插件", "路径": str(plugin_dir), "入口": str(good)},
        {"name": "坏插件", "路径": str(plugin_dir), "入口": str(bad)},
        {"name": "JS插件", "路径": str(plugin_dir), "入口": str(js_entry)},
    ], ensure_ascii=False), encoding="utf-8", newline="\n")
    probe = f'''从 工具 导入 工具注册表
从 插件启停 导入 加载外部插件, 插件加载能力声明
从 插件安装 导入 安装插件, 是JS插件规格
段落 主():
  设 表 为 新建 工具注册表()
  设 数 为 加载外部插件(表, "{data_root}")
  设 名 为 表.名单()
  打印 "数=" + 转字符串(数)
  打印 "有=" + 转字符串(列表包含(名, "外部回声"))
  设 结 为 表.执行("外部回声", "{{}}")
  打印 "执行错=" + 转字符串(结["isError"])
  打印 "执行文=" + 结["content"][0]["text"]
  打印 "是JS1=" + 转字符串(是JS插件规格("npm:some-js-plugin"))
  打印 "是JS2=" + 转字符串(是JS插件规格("owner/repo.ts"))
  打印 "是JS3=" + 转字符串(是JS插件规格("owner/light-plugin"))
  设 拒1 为 安装插件("{data_root}", "npm:some-js-plugin")
  打印 "拒1=" + 转字符串(拒1["ok"]) + ":" + 转字符串(字符串包含(拒1["错误"], "不支持 JS/TS")) + ":" + 转字符串(字符串包含(拒1["错误"], "compat-only"))
  设 拒2 为 安装插件("{data_root}", "owner/repo.ts")
  打印 "拒2=" + 转字符串(拒2["ok"]) + ":" + 转字符串(字符串包含(拒2["错误"], "不支持 JS/TS"))
  设 能力 为 插件加载能力声明()
  打印 "JS能力=" + 能力["JS/TS插件"]
  打印 "HMR能力=" + 能力["HMR"]
'''
    out = _run_probe(tmp_path, probe, _env(lp), timeout=180)
    kv = {}
    for line in out.splitlines():
        if "=" in line and not line.startswith(" "):
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    # 好插件动态加载并执行成功；坏插件/JS入口不影响核心表且诊断可读
    assert kv.get("数") == "1", out[-2000:]
    assert kv.get("有") == "True", out[-2000:]
    assert kv.get("执行错") == "False", out[-2000:]
    assert "外部插件回声ok" in kv.get("执行文", ""), out[-2000:]
    assert "加载外部插件失败 坏插件" in out, out[-2000:]
    assert "加载外部插件失败 JS插件" in out and "不支持 JS/TS" in out, out[-2000:]
    assert kv.get("是JS1") == "True" and kv.get("是JS2") == "True" and kv.get("是JS3") == "False"
    assert kv.get("拒1") == "False:True:True", out[-1200:]
    assert kv.get("拒2") == "False:True", out[-1200:]
    assert "不支持" in kv.get("JS能力", "") and "compat-only" in kv.get("JS能力", "")
    assert "图模型" in kv.get("HMR能力", "")


def test_dynamic_loading_native_capability_and_docs_boundaries():
    dyn = (REPO / "src" / "_动态加载.light").read_text(encoding="utf-8")
    assert "段落 能力声明()" in dyn
    assert "LIGHT_PLUGIN_COMPILER" in dyn
    assert "核心内置插件不受影响" in dyn
    assert "加载为模块" in dyn
    # 原生动态加载不允许伪装成功：必须抛出可读错误
    assert "抛出 运行时错误" in dyn
    assert "不支持按文件路径动态加载" in dyn
    assert "JS/TS" in dyn and "compat-only" in dyn
    guide = (REPO / "docs" / "插件开发指南.md").read_text(encoding="utf-8")
    dsh = (REPO / "docs" / "DSH插件直用.md").read_text(encoding="utf-8")
    assert "JS/TS" in guide and "不支持" in guide
    assert "静态" in guide and "外部" in guide
    assert "compat-only" in dsh or "mcp__dsh__" in dsh
    assert "JS/TS" in dsh or "Node" in dsh
    for rel in ("src/_动态加载.light", "src/生产挂载.light", "src/插件启停.light",
                "src/插件安装.light", "scripts/gen_static_plugin_mount.py",
                "tests/test_light_indep_3h.py"):
        raw = (REPO / rel).read_bytes()
        assert b"\r\n" not in raw, rel + " 含 CRLF"
