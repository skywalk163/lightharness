# -*- coding: utf-8 -*-
"""T-1836：首批 Agent Notes 收口（0001–0005 存在、元数据齐全、过 notes_check 门禁）。

覆盖：
  1. 0001–0005 五份 Note 均存在且位于合法 lifecycle/class 目录；
  2. 每份 Note front matter 最小元数据 class/status/date/owner 齐全且非空；
  3. 0003 位于 proposed/architecture，内容包含「轮询 500ms / inotify 不可靠 / D1 后转 implemented」要点；
  4. 0005 位于 implemented/architecture，内容包含 T-1366、不先修剪工具结果、溢出入口无条件触发、保留比例 0.20；
  5. `python scripts/notes_check.py` 退出码 0（真实调用门禁脚本，全量扫描 .agents/notes）；
  6. 0001/0002/0004 保持存在且过门禁（不改其内容）；0001/0002/0004/0005 均为 implemented，0003 为 proposed。

反跑点：
  - 删除任一 Note 或移出目录 → test_five_notes_exist 红；
  - 去掉元数据字段 → test_metadata_and_gate 红；
  - 0003 移到 implemented 或 0005 写到 proposed → test_lifecycle_and_content 红；
  - notes_check 门禁脚本被破坏/返回非 0 → test_notes_check_gate_passes 红。
"""
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTES_DIR = os.path.join(ROOT, ".agents", "notes")
SCRIPT = os.path.join(ROOT, "scripts", "notes_check.py")

EXPECTED = {
    "0001": os.path.join(NOTES_DIR, "implemented", "architecture", "0001-异步工具契约.md"),
    "0002": os.path.join(NOTES_DIR, "implemented", "architecture", "0002-watchdog与主循环隔离.md"),
    "0003": os.path.join(NOTES_DIR, "proposed", "architecture", "0003-hmr用轮询不用inotify.md"),
    "0004": os.path.join(NOTES_DIR, "proposed", "config", "0004-patch必须重述整行.md"),
    "0005": os.path.join(NOTES_DIR, "implemented", "architecture", "0005-压缩线不先修剪工具结果.md"),
}
REQUIRED_META = ("class", "status", "date", "owner")


def _读取(路径):
    with open(路径, "r", encoding="utf-8") as fh:
        return fh.read()


def _解析元数据(文本):
    lines = 文本.splitlines()
    assert lines and lines[0].strip() == "---", "缺少 front matter 起始"
    meta = {}
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
        if ":" in lines[i]:
            k, v = lines[i].split(":", 1)
            meta[k.strip()] = v.strip()
    assert end is not None, "front matter 未闭合"
    return meta


def test_five_notes_exist():
    for num, path in EXPECTED.items():
        assert os.path.isfile(path), f"缺少 Note {num}: {path}"
        assert os.path.dirname(path).startswith(NOTES_DIR), path
    # 0001–0005 编号各一份，不多不少
    found = []
    for lifecycle in ("proposed", "implemented", "archived"):
        base = os.path.join(NOTES_DIR, lifecycle)
        if not os.path.isdir(base):
            continue
        for cls in os.listdir(base):
            cls_dir = os.path.join(base, cls)
            if not os.path.isdir(cls_dir):
                continue
            for fname in os.listdir(cls_dir):
                if fname.endswith(".md"):
                    found.append(fname[:4])
    for num in EXPECTED:
        assert found.count(num) == 1, f"{num} 数量应为 1，实际 {found.count(num)}"


def test_metadata_and_gate(tmp_path):
    for num, path in EXPECTED.items():
        meta = _解析元数据(_读取(path))
        for key in REQUIRED_META:
            assert meta.get(key), f"{num} 缺少元数据 {key}"
        assert meta["class"], num
        assert meta["date"], num
        assert meta["owner"], num
    # 直接调用 check_notes_dir 应无违规
    spec = importlib.util.spec_from_file_location("notes_check_t1836", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    violations = mod.check_notes_dir(NOTES_DIR)
    assert violations == [], violations


def test_lifecycle_and_content():
    for num in ("0001", "0002", "0005"):
        assert "/implemented/" in EXPECTED[num]
    assert "/proposed/" in EXPECTED["0003"]
    assert "/proposed/" in EXPECTED["0004"]

    t3 = _读取(EXPECTED["0003"])
    assert _解析元数据(t3)["status"] == "proposed"
    for kw in ("轮询 500ms", "inotify", "网络挂载", "D1", "implemented"):
        assert kw in t3, kw
    assert "## Problem" in t3

    t5 = _读取(EXPECTED["0005"])
    assert _解析元数据(t5)["status"] == "implemented"
    for kw in ("T-1366", "不先修剪工具结果", "溢出入口无条件触发", "0.20"):
        assert kw in t5, kw
    assert "## Problem" in t5
    # implemented 笔记不得含提案标题
    for bad in ("## Proposal", "## Plan", "## Acceptance criteria"):
        assert bad.lower() not in t5.lower()

    # 0001/0002/0004 不改内容决策，保留原题意关键词
    t1 = _读取(EXPECTED["0001"])
    assert "异步" in t1 and "任务 id" in t1
    assert "watchdog" in _读取(EXPECTED["0002"]).lower()
    assert "patch" in _读取(EXPECTED["0004"]).lower()


def test_notes_check_gate_passes():
    proc = subprocess.run(
        [sys.executable, SCRIPT], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "notes_check OK" in proc.stdout


def test_gate_rejects_bad_note_copy(tmp_path):
    """反跑验证：notes 副本中把 0003 元数据 owner 删掉，门禁脚本必须报错。"""
    import shutil
    tmp_notes = tmp_path / "notes"
    shutil.copytree(NOTES_DIR, tmp_notes)
    bad = tmp_notes / "proposed" / "architecture" / "0003-hmr用轮询不用inotify.md"
    text = bad.read_text(encoding="utf-8").replace("owner: doubao-mac\n", "")
    bad.write_text(text, encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, SCRIPT, str(tmp_notes)], cwd=ROOT, capture_output=True,
        text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode != 0
    assert "owner" in proc.stdout
