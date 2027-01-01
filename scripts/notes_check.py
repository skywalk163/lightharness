#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agent Notes 门禁检查（纯标准库）。

用法：
    python scripts/notes_check.py            # 检查仓库内 .agents/notes/
    python scripts/notes_check.py <notes目录>  # 检查指定目录（测试用）

规则见 .agents/notes/README.md：
  1. 目录结构合法：lifecycle ∈ proposed/implemented/archived，class 非空；
  2. 每份 Note 有最小元数据 class/status/date/owner；
  3. 正文首个二级标题必须是 ## Problem；
  4. implemented/ 下不得出现 ## Proposal / ## Plan / ## Acceptance criteria；
  5. 正文去掉 front matter 与标题后至少 1 行非空内容。
通过 exit 0；违规逐条打印 file:reason 并 exit 1。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_NOTES_DIR = os.path.join(ROOT, ".agents", "notes")
LIFECYCLES = ("proposed", "implemented", "archived")
REQUIRED_META = ("class", "status", "date", "owner")
IMPLEMENTED_FORBIDDEN = re.compile(
    r"^##\s+(proposal|plan|acceptance criteria)\b", re.IGNORECASE
)


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _parse_front_matter(text):
    """返回 (meta_dict, body, error)。"""
    if not text.startswith("---\n") and text.strip() != "---":
        return {}, text, "缺少 front matter"
    lines = text.split("\n")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, text, "front matter 未闭合"
    meta = {}
    for line in lines[1:end]:
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    body = "\n".join(lines[end + 1:])
    return meta, body, ""


def check_note(path, lifecycle):
    """检查单份 Note，返回违规原因列表（空列表=通过）。"""
    reasons = []
    try:
        text = _read(path)
    except OSError as exc:
        return [f"无法读取：{exc}"]
    meta, body, err = _parse_front_matter(text)
    if err:
        reasons.append(err)
    else:
        for key in REQUIRED_META:
            if not meta.get(key):
                reasons.append(f"元数据缺少 {key}")
    body_lines = body.split("\n")
    headings = [line.strip() for line in body_lines if line.strip().startswith("## ")]
    if not headings:
        reasons.append("缺少二级标题（首个必须为 ## Problem）")
    else:
        first = headings[0]
        if not re.match(r"^##\s+problem$", first, re.IGNORECASE):
            reasons.append(f"首个二级标题不是 ## Problem（实际：{first}）")
    if lifecycle == "implemented":
        for line in body_lines:
            stripped = line.strip()
            if IMPLEMENTED_FORBIDDEN.match(stripped):
                reasons.append(f"implemented 下不得出现提案标题：{stripped}")
    content_lines = [
        line for line in body_lines
        if line.strip() and not line.strip().startswith("#")
    ]
    if not content_lines:
        reasons.append("正文为空")
    return reasons


def check_notes_dir(notes_dir):
    """检查 notes 根目录，返回 [(path, reason)]。"""
    violations = []
    if not os.path.isdir(notes_dir):
        return [(notes_dir, "notes 目录不存在")]
    for entry in sorted(os.listdir(notes_dir)):
        if entry.startswith("."):
            continue
        path = os.path.join(notes_dir, entry)
        if entry == "README.md":
            if not os.path.isfile(path):
                violations.append((path, "README.md 不是文件"))
            continue
        if not os.path.isdir(path):
            violations.append((path, "目录结构非法：根目录只允许 README.md 与 lifecycle 目录"))
            continue
        if entry not in LIFECYCLES:
            violations.append((path, "目录结构非法：lifecycle 必须是 proposed/implemented/archived"))
            continue
        lifecycle_dir = path
        for class_entry in sorted(os.listdir(lifecycle_dir)):
            if class_entry.startswith("."):
                continue
            class_path = os.path.join(lifecycle_dir, class_entry)
            if not os.path.isdir(class_path):
                violations.append((class_path, "目录结构非法：Note 必须位于 lifecycle/class/ 下"))
                continue
            if not class_entry.strip():
                violations.append((class_path, "目录结构非法：class 目录名不能为空"))
                continue
            for fname in sorted(os.listdir(class_path)):
                if fname.startswith("."):
                    continue
                fpath = os.path.join(class_path, fname)
                if not os.path.isfile(fpath) or not fname.lower().endswith(".md"):
                    violations.append((fpath, "目录结构非法：class 目录下只允许 .md 文件"))
                    continue
                for reason in check_note(fpath, entry):
                    violations.append((fpath, reason))
    return violations


def main(argv):
    notes_dir = argv[1] if len(argv) > 1 else DEFAULT_NOTES_DIR
    violations = check_notes_dir(notes_dir)
    if violations:
        for path, reason in violations:
            print(f"{path}:{reason}")
        return 1
    print(f"notes_check OK: {notes_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
