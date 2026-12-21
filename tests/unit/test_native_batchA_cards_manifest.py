# -*- coding: utf-8 -*-
"""T-0931 门禁：批 A 子卡草案与索引完整性。"""
from __future__ import annotations

import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCS = os.path.join(ROOT, "docs")
CARDS_DIR = os.path.join(DOCS, "native_batchA_cards")
INDEX = os.path.join(DOCS, "native_batchA_cards.md")
INVENTORY = os.path.join(ROOT, "tests", "fixtures", "native_phase0", "inventory_55.json")


def _batch_a_files():
    with open(INVENTORY, encoding="utf-8") as f:
        inv = json.load(f)
    return [x["path"] for x in inv["files"] if x.get("batch") == "批A"]


def _parse_frontmatter(text):
    assert text.startswith("---\n"), "子卡缺少 frontmatter"
    end = text.find("\n---", 4)
    assert end > 0, "子卡 frontmatter 未闭合"
    fm = {}
    key = None
    for line in text[4:end].splitlines():
        if line.startswith("  - "):
            assert key is not None
            fm.setdefault(key, []).append(line[4:].strip())
        elif ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            v = v.strip()
            fm[key] = v if v else []
    return fm, text[end + 4:]


def _cards():
    assert os.path.isdir(CARDS_DIR), f"缺少子卡目录：{CARDS_DIR}"
    paths = sorted(
        os.path.join(CARDS_DIR, n) for n in os.listdir(CARDS_DIR) if n.endswith(".md")
    )
    assert paths, "子卡目录为空"
    out = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            text = f.read()
        fm, body = _parse_frontmatter(text)
        out.append((p, fm, body))
    return out


def test_cards_cover_all_batch_a_files_without_duplicates():
    expected = _batch_a_files()
    assert expected, "inventory 批 A 文件列表为空"
    cards = _cards()
    assert len(cards) == len(expected)
    seen = []
    for path, fm, _body in cards:
        paths = fm.get("paths", [])
        assert isinstance(paths, list) and len(paths) == 1, (path, paths)
        seen.append(paths[0])
    assert sorted(seen) == sorted(expected), (
        "批 A 覆盖不符：缺少=" + str(sorted(set(expected) - set(seen)))
        + " 多余=" + str(sorted(set(seen) - set(expected)))
    )
    assert len(seen) == len(set(seen)), "存在重复归属的子卡"


def test_each_card_has_required_fields_headings_and_verify_command():
    cards = _cards()
    required_headings = ["## 背景", "## 要做什么", "## 不要做什么", "## 完成标准（DoD）", "## 证据"]
    for path, fm, body in cards:
        name = os.path.basename(path)
        assert fm.get("repo") == "lightharness", name
        assert fm.get("base") == "main", name
        assert fm.get("state") == "draft", name
        needs = fm.get("needs", [])
        assert "python" in needs and "pytest" in needs, (name, needs)
        assert isinstance(fm.get("verify"), list) and fm["verify"], name
        for cmd in fm["verify"]:
            assert re.match(r"^python -m pytest -q tests/unit/test_.+\.py$", cmd), (name, cmd)
        deps = fm.get("depends_on", [])
        assert "T-0930" in deps, (name, deps)
        for h in required_headings:
            assert h in body, f"{name} 缺少 {h}"
        for token in ("依赖导入", "逐调用点改法", "逐文件验收命令", "两腿对拍", "回报模板",
                      "commit sha", "未能对齐项/阻塞", "origin / github / myrepo"):
            assert token in body, f"{name} 缺少要素：{token}"


def test_index_maps_all_cards_and_waves_within_8_limit():
    assert os.path.isfile(INDEX), f"缺少索引：{INDEX}"
    with open(INDEX, encoding="utf-8") as f:
        index = f.read()
    cards = _cards()
    for path, fm, _ in cards:
        cid = fm["id"]
        assert cid in index, f"索引缺少子卡 {cid}"
        assert os.path.basename(path) in index, f"索引缺少子卡文件 {os.path.basename(path)}"
    waves = {}
    for line in index.splitlines():
        m = re.match(r"^\|\s*第\s*(\d+)\s*波\s*\|", line)
        if m:
            w = int(m.group(1))
            waves[w] = waves.get(w, 0) + 1
    assert waves, "索引缺少分波表"
    assert max(waves) == 4, waves
    assert all(v <= 8 for v in waves.values()), waves
    assert sum(waves.values()) == len(_batch_a_files()), waves
    for token in ("8 路上限", "仅交付草案与索引", "未自行 push hive", "T-0930"):
        assert token in index, f"索引缺少说明：{token}"
    # 草案阶段不要求已发布，也不得有伪造的 hive 卡号回填
    assert not re.search(r"已发布到 Hive", index)