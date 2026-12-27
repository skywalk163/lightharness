# -*- coding: utf-8 -*-
"""T-1332 守卫：四平台 CI 全绿收口报告 docs/ci-green-20261226.md 的字段与一致性。

判据（卡面要求）：
1. 报告文件存在且非空，含三端 platform / commit / run / 结论 / 失败清单（修复前后）/
   未观察项 六大字段；
2. 机器可读 JSON 附录可解析，platforms 覆盖 GitHub Actions / 0.88 / Windows 三端，
   每端 commit/run/verdict 均非空；failures 每条含 before/after/status 且非空；
3. 不得「写全绿同时列未修失败」：若正文/附录给出全绿类结论，则三端 verdict 必须全为
   通过类，且 failures 中不得有非已修复状态；反之若存在未修复失败，报告不得宣称全绿；
4. 不得含任何 token / 密钥（ghp_/github_pat_/sk-/私钥块/SSH_PASS 等关键词）。
"""
from __future__ import annotations

import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOC = os.path.join(ROOT, "docs", "ci-green-20261226.md")

REQUIRED_SECTIONS = (
    "## 三端执行结论",
    "## 失败清单（修复前后）",
    "## 未观察项",
)
REQUIRED_PLATFORMS = ("github-actions", "freebsd-088", "windows-local")

TOKEN_PATTERNS = (
    r"gh[pousr]_[A-Za-z0-9]{20,}",
    r"github_pat_[A-Za-z0-9_]{20,}",
    r"sk-[A-Za-z0-9]{16,}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"\bSSH_PASS\w*\s*[:=]\s*\S+",
    r"\b(?:token|api_key|password)\s*[:=]\s*[A-Za-z0-9_\-]{12,}",
)
GREEN_VERDICTS = ("全绿", "通过", "绿", "pass", "green")


def _text():
    assert os.path.isfile(DOC), "缺少收口报告 docs/ci-green-20261226.md"
    with open(DOC, encoding="utf-8") as fh:
        text = fh.read()
    assert text.strip(), "收口报告为空"
    assert "\r\n" not in text, "收口报告必须使用 LF 行尾"
    return text


def _appendix(text):
    blocks = [b for b in re.findall(r"```json\s*\n(.*?)\n```", text, re.S)
              if '"platforms"' in b]
    assert blocks, "报告缺少带 platforms 字段的 json 附录"
    return json.loads(blocks[-1])


def test_报告字段完整非空():
    text = _text()
    for sec in REQUIRED_SECTIONS:
        assert sec in text, f"缺必需章节: {sec}"
    for kw in ("platform", "commit", "run", "结论", "修复前", "修复后", "未观察项"):
        assert kw in text, f"报告缺必需字段关键词: {kw}"
    app = _appendix(text)
    assert app.get("date"), "附录 date 为空"
    assert app.get("conclusion"), "附录 conclusion 为空"
    plats = app.get("platforms") or []
    names = {p.get("name") for p in plats}
    for name in REQUIRED_PLATFORMS:
        assert name in names, f"附录 platforms 缺 {name}"
    for p in plats:
        for key in ("name", "commit", "run", "verdict"):
            assert str(p.get(key) or "").strip(), f"platform {p.get('name')} 的 {key} 为空"
    fails = app.get("failures") or []
    for f in fails:
        for key in ("test", "platform", "before", "after", "status"):
            assert str(f.get(key) or "").strip(), f"failure 条目缺 {key}: {f}"
    unobs = app.get("unobserved") or []
    assert isinstance(unobs, list), "unobserved 必须是列表"


def test_全绿结论与失败清单一致性():
    text = _text()
    app = _appendix(text)
    plats = app["platforms"]
    fails = app.get("failures") or []
    overall_green = app.get("overall_green")
    assert isinstance(overall_green, bool), "附录 overall_green 必须是布尔值"
    unresolved = [f for f in fails if not any(
        w in str(f.get("status", "")) for w in ("已修复", "通过", "已清零", "fixed", "pass"))]
    if overall_green:
        for p in plats:
            v = str(p.get("verdict", ""))
            assert any(w in v.lower() for w in GREEN_VERDICTS), (
                f"overall_green=true，但平台 {p.get('name')} verdict={v!r}")
        assert not unresolved, f"overall_green=true，但存在未修复失败: {unresolved}"
        assert not app.get("unobserved"), "overall_green=true，但 unobserved 非空"
    else:
        # 未达成全绿时，必须有未修复失败或未观察项，且正文不得写「结论：全绿」
        assert unresolved or app.get("unobserved"), (
            "overall_green=false，却既无未修复失败也无未观察项")
        assert not re.search(r"结论[:：]\s*全绿|全绿收口完成", text), (
            "overall_green=false 但正文宣称结论全绿")


def test_报告不含任何密钥或令牌():
    text = _text()
    for pat in TOKEN_PATTERNS:
        m = re.search(pat, text)
        assert not m, f"报告疑似泄露密钥/令牌: {pat}: {m.group(0)[:20] if m else ''}"