# -*- coding: utf-8 -*-
"""T-1330：lightharness 侧原生腿内建清单快照门禁（消费 light docs/原生腿能力清单.json）。

门禁口径
--------
1. 快照 `docs/原生腿内建清单.json` 可解析、不变量成立（派发表 ⊆ 支持名单、偏离名单 ∩ 支持名单 = ∅、
   偏离名单覆盖地板口径、无通配符/整类豁免、统计一致）。
2. 静态扫描本仓原生可达代码（`src/总入口.light` + `examples/运行Web服务器.light` + stdlib 纯光明门面，
   沿顶层 `从 X 导入 ...` / `导入 X` 按 src→stdlib 顺序展开闭包；light 门面/Python 生态作叶子不展开）：
   - ① 用到的内建名必须在快照「原生支持名单」；
   - ② 用到「偏离名单」里的 Python-only 内建（除已登记的原生特例形态 `等待 并发等待(...)`）→ 红；
   - ③ 扫描结果与快照 `扫描` 段不一致 → 提示 refresh；
   - ④ 反证：合成夹具里塞未支持/偏离内建名必须红，注释/字符串/本地定义遮蔽不算命中。
3. 验证 T-1330 的真实修复：`src/代理团队.light` 的 `字典值列表` 已改走 stdlib/内置核心字典 门面。
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "native_builtin_manifest.py"
SNAPSHOT = ROOT / "docs" / "原生腿内建清单.json"
DOC = ROOT / "docs" / "原生腿内建清单.md"


def _load_tool():
    spec = importlib.util.spec_from_file_location("native_builtin_manifest_under_test", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MANIFEST = _load_tool()


def _snapshot() -> dict:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


def _make_repo(tmp_path: Path, files: dict) -> str:
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return str(tmp_path)


# ─────────────────────────── 快照自身 ───────────────────────────

def test_快照存在且可解析():
    assert SNAPSHOT.is_file(), "缺少 docs/原生腿内建清单.json（python tools/native_builtin_manifest.py --refresh）"
    snap = _snapshot()
    assert snap["schema_version"] == "1.0"
    for k in ("light_commit", "生成日期", "原生派发表", "原生支持名单", "偏离名单",
              "地板内置名", "运行时符号", "原生特例", "扫描", "统计"):
        assert k in snap, f"快照缺字段 {k}"
    assert len(snap["light_commit"]) >= 12
    assert len(snap["原生派发表"]) > 100
    assert len(snap["偏离名单"]) > 0
    assert len(snap["运行时符号"]) > 100


def test_快照不变量成立():
    snap = _snapshot()
    errs = MANIFEST.snapshot_invariant_errors(snap)
    assert errs == [], "快照不变量失败:\n" + "\n".join(errs)


def test_偏离名单无通配符整类豁免():
    snap = _snapshot()
    names = [e["name"] for e in snap["偏离名单"]]
    assert len(names) == len(set(names)), "偏离名单存在重复名"
    for e in snap["偏离名单"]:
        n = e["name"]
        assert n and "*" not in n and "?" not in n and not n.lower().startswith("re:")
        assert str(e.get("reason") or "").strip(), f"{n} 缺 reason"
        assert str(e.get("fallback") or "").strip(), f"{n} 缺 fallback"


def test_偏离名单与支持名单不重叠():
    snap = _snapshot()
    supported = set(snap["原生支持名单"])
    dev = {e["name"] for e in snap["偏离名单"]}
    assert dev & supported == set()
    assert set(snap["原生派发表"]) <= supported
    # 地板口径的每个名字都在 支持 ∪ 偏离 里有结论
    assert set(snap["地板内置名"]) <= supported | dev


def test_快照门禁check绿():
    errs = MANIFEST.check(str(ROOT))
    assert errs == [], "--check 失败:\n" + "\n".join(errs)


# ─────────────────────────── 扫描面 ───────────────────────────

def test_扫描无违规无未登记():
    snap = _snapshot()
    scan = MANIFEST.scan_source(str(ROOT), snap)
    assert scan["违规"] == [], f"用了偏离名单内建: {scan['违规'][:10]}"
    assert scan["未登记"] == [], f"快照落后于代码: {scan['未登记'][:10]}"
    assert scan == snap["扫描"], "实时扫描与快照 扫描 段不一致，请 refresh"


def test_扫描入口含两原生入口与纯光明门面():
    snap = _snapshot()
    scan = MANIFEST.scan_source(str(ROOT), snap)
    roots = scan["入口"]
    assert "src/总入口.light" in roots
    assert "examples/运行Web服务器.light" in roots
    for r in roots:
        assert (ROOT / r).is_file(), f"入口不存在: {r}"
        if r.startswith("stdlib/"):
            name = r[len("stdlib/"):-len(".light")]
            assert not (ROOT / "stdlib" / (name + ".py")).exists(), f"双实现模块不应作纯光明门面根: {r}"
    for need in ("stdlib/内置核心字典.light", "stdlib/并发.light", "src/代理团队.light"):
        assert need in roots or need in scan["可达文件"]


def test_可达闭包全部落在src与stdlib与examples():
    snap = _snapshot()
    files = snap["扫描"]["可达文件"]
    assert len(files) > 100
    for rel in files:
        assert rel.startswith(("src/", "stdlib/", "examples/")), f"可达文件越界: {rel}"
        assert (ROOT / rel).is_file(), f"可达文件不存在: {rel}"


def test_使命中内建均可在快照支持名单里找到依据():
    snap = _snapshot()
    supported = set(snap["原生支持名单"])
    dev = {e["name"] for e in snap["偏离名单"]}
    special = {s["name"] for s in snap["原生特例"]}
    hits = snap["扫描"]["内建命中"]
    assert hits, "扫描没命中任何内建，规则可能空转"
    for name in hits:
        assert name in supported or name in dev, f"内建命中不在快照名单: {name}"
    # 偏离名单名（非特例）不得出现在命中里（否则就是违规）
    for name in hits:
        if name in dev and name not in supported:
            assert name in special, f"偏离名单名被命中且不是特例: {name}"
    assert "字典值列表" not in hits, "字典值列表 应已改走 内置核心字典 门面（不再作为内建调用命中）"


def test_特例命中都是等待并发等待形态():
    snap = _snapshot()
    special = {s["name"] for s in snap["原生特例"]}
    assert "并发等待" in special
    hits = snap["扫描"]["特例命中"]
    assert hits, "并发等待 特例命中为空（等待 并发等待(...) 形态的放行规则被破坏？）"
    for name, locs in hits.items():
        assert name in special
        for loc in locs:
            rel, line_s = loc.rsplit(":", 1)
            lines = (ROOT / rel).read_text(encoding="utf-8").splitlines()
            ln = int(line_s)
            assert 1 <= ln <= len(lines)
            assert "等待" in lines[ln - 1] and "并发等待" in lines[ln - 1], f"特例命中行不符: {loc}"


def test_代理团队字典值列表已改走内置核心字典门面():
    text = (ROOT / "src" / "代理团队.light").read_text(encoding="utf-8")
    assert "从 内置核心字典 导入 字典值列表" in text
    core = (ROOT / "stdlib" / "内置核心字典.light").read_text(encoding="utf-8")
    assert "字典值列表" in core


def test_文档存在且包含关键小节():
    assert DOC.is_file(), "缺少 docs/原生腿内建清单.md"
    md = DOC.read_text(encoding="utf-8")
    for kw in ("刷新", "--check", "口径", "T-1131", "未覆盖"):
        assert kw in md, f"文档缺少关键内容: {kw}"


# ─────────────────────────── 反证 ───────────────────────────

def test_反证_塞入偏离内建必须红(tmp_path):
    snap = _snapshot()
    root = _make_repo(tmp_path, {
        "src/总入口.light": "段落 演示():\n  值 为 字典值列表(映射)\n  返回 值\n",
    })
    scan = MANIFEST.scan_source(root, snap)
    assert scan["违规"], "注入偏离名单内建 字典值列表 未红"
    assert any(v["name"] == "字典值列表" for v in scan["违规"])
    assert MANIFEST.scan_errors(scan), "scan_errors 应报错"


def test_反证_偏离名裸调用必须红但等待特例放行(tmp_path):
    snap = _snapshot()
    root_bad = _make_repo(tmp_path / "bad", {
        "src/总入口.light": "段落 演示(任务表):\n  结果 为 并发等待(任务表)\n  返回 结果\n",
    })
    scan_bad = MANIFEST.scan_source(root_bad, snap)
    assert [v["name"] for v in scan_bad["违规"]] == ["并发等待"], "裸调用 并发等待 必须红"

    root_ok = _make_repo(tmp_path / "ok", {
        "src/总入口.light": "段落 演示(任务表):\n  结果 为 等待 并发等待(任务表)\n  返回 结果\n",
    })
    scan_ok = MANIFEST.scan_source(root_ok, snap)
    assert scan_ok["违规"] == [], "等待 并发等待(...) 特例形态应放行"
    assert scan_ok["特例命中"].get("并发等待"), "特例命中未记录"
    assert MANIFEST.scan_errors(scan_ok) == []


def test_反证_未登记内建名必须红(tmp_path):
    snap = _snapshot()
    # 从支持名单去掉一个真实在用的内建名（仍在地板里、也不在偏离名单）→ 命中应记入 未登记
    target = "字符串长度"
    assert target in snap["原生支持名单"] and target in snap["地板内置名"]
    stale = json.loads(json.dumps(snap))
    stale["原生支持名单"] = [n for n in stale["原生支持名单"] if n != target]
    root = _make_repo(tmp_path, {
        "src/总入口.light": "段落 演示(值):\n  返回 字符串长度(值)\n",
    })
    scan = MANIFEST.scan_source(root, stale)
    assert any(u["name"] == target for u in scan["未登记"]), "未登记内建未红"
    assert any(target in e for e in MANIFEST.scan_errors(scan))


def test_反证_注释字符串本地定义不算内建调用(tmp_path):
    snap = _snapshot()
    root = _make_repo(tmp_path, {
        "src/总入口.light": (
            "# 注释里的 字典值列表(映射) 不算调用\n"
            "段落 展示():\n"
            '  文案 为 "字符串里的 字典值列表(映射)"\n'
            "  值 为 '另一个 字典值列表(映射)'\n"
            "  返回 文案\n"
            "段落 字典值列表(映射):\n"
            "  返回 空列表()\n"
            "段落 调用方(映射):\n"
            "  返回 字典值列表(映射)\n"
        ),
    })
    scan = MANIFEST.scan_source(root, snap)
    assert scan["违规"] == [], f"注释/字符串/本地定义被误判: {scan['违规']}"
    assert "字典值列表" not in scan["内建命中"]


def test_反证_快照漂移必须提示refresh(tmp_path, monkeypatch):
    snap = _snapshot()
    drifted = json.loads(json.dumps(snap))
    drifted["扫描"]["可达文件"] = drifted["扫描"]["可达文件"][:-1]
    drifted["统计"]["可达文件"] = len(drifted["扫描"]["可达文件"])
    assert MANIFEST.snapshot_scan_diff(MANIFEST.scan_source(str(ROOT), snap), drifted), "漂移未检出"
    p = tmp_path / "snap.json"
    p.write_text(json.dumps(drifted, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(MANIFEST, "SNAPSHOT_PATH", str(p))
    errs = MANIFEST.check(str(ROOT))
    assert errs and any("refresh" in e for e in errs), errs


def test_反证_快照缺失或坏JSON或坏不变量必须红(tmp_path, monkeypatch):
    monkeypatch.setattr(MANIFEST, "SNAPSHOT_PATH", str(tmp_path / "不存在.json"))
    assert MANIFEST.check(str(ROOT)), "快照缺失未红"
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(MANIFEST, "SNAPSHOT_PATH", str(bad))
    assert MANIFEST.check(str(ROOT)), "坏 JSON 未红"

    snap = _snapshot()
    # 不变量破坏：偏离名单塞进支持名单名（陈旧豁免/重叠）
    broken = json.loads(json.dumps(snap))
    broken["偏离名单"].append({
        "name": broken["原生支持名单"][0], "reason": "x", "fallback": "y",
    })
    errs = MANIFEST.snapshot_invariant_errors(broken)
    assert errs, "重叠不变量未检出"
    # 通配符豁免也必须被拒
    broken2 = json.loads(json.dumps(snap))
    broken2["偏离名单"].append({"name": "*", "reason": "x", "fallback": "y"})
    assert any("通配符" in e for e in MANIFEST.snapshot_invariant_errors(broken2))


def test_刷新可重复且与扫描一致(tmp_path, monkeypatch):
    snap = _snapshot()
    p = tmp_path / "snap.json"
    p.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(MANIFEST, "SNAPSHOT_PATH", str(p))
    again = MANIFEST.refresh(str(ROOT))
    assert again["扫描"] == snap["扫描"], "无 --light 的 refresh 应保持 light 字段且扫描一致"
    assert again["原生支持名单"] == snap["原生支持名单"]
    assert again["light_commit"] == snap["light_commit"]
    assert MANIFEST.snapshot_invariant_errors(again) == []
    assert MANIFEST.main(["--check"]) == 0