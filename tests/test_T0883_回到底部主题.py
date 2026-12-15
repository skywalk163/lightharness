# -*- coding: utf-8 -*-
"""T-0883：回到底部按钮浅色主题下仍为暗色 —— 组件色改走主题变量 + 浅深回归。

判据（纯静态、零依赖，不需要浏览器）：
  a. `.to-bottom` / `.to-bottom:hover` 的颜色声明全部来自 var(--to-bottom-*)，
     规则块内不再出现 rgba(30, 34, 42 …) / rgba(45, 52, 64 …) 等暗色字面量；
  b. 组件变量在 style.css :root 只定义一处，红点收敛到 --to-bottom-dot（源自 --red）；
  c. 浅色主题在 settings.css 的 html[data-theme="light"] 里覆盖同名组件变量，
     而不是另写一条 `html[data-theme="light"] .to-bottom { … }` 硬编码（避免分叉）；
  d. 反跑：把规则改回暗色字面量、删掉浅色覆盖、删掉红点变量时检查器必须报错；
  e. 位置/尺寸/[hidden] 契约与滚动显隐无关，保持不变。
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLE_CSS = os.path.join(ROOT, "webui", "style.css")
SETTINGS_CSS = os.path.join(ROOT, "webui", "settings.css")

DARK_LITERALS = ("rgba(30, 34, 42", "rgba(45, 52, 64")

COLOR_DECL_RE = re.compile(
    r"(?:^|;)\s*(background|background-color|color|border|border-color|"
    r"box-shadow)\s*:\s*([^;}]+)")


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _block(css, selector):
    """取出某个选择器的声明块（最内层，不处理嵌套 at-rule）。"""
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    return m.group(1) if m else ""


def _problems(style_css, settings_css):
    """返回所有违规点；空列表 = 通过。反跑用例直接喂被改坏的 CSS。"""
    bad = []
    root = _block(style_css, ":root")
    base = _block(style_css, ".to-bottom")
    hover = _block(style_css, ".to-bottom:hover")
    dot = _block(style_css, ".to-bottom-dot")
    light = _block(settings_css, 'html[data-theme="light"]')

    if not base:
        bad.append("style.css 缺少 .to-bottom 规则")
    if not root:
        bad.append("style.css 缺少 :root 组件变量定义")

    for name in ("--to-bottom-bg", "--to-bottom-hover-bg",
                 "--to-bottom-shadow", "--to-bottom-dot"):
        if not re.search(r"%s\s*:" % re.escape(name), root):
            bad.append(":root 未定义组件变量 %s" % name)

    if not re.search(r"--to-bottom-dot\s*:\s*var\(--red\)", root):
        bad.append("红点变量 --to-bottom-dot 未收敛到 var(--red)")

    # a. 两个规则块内不得再出现暗色字面量
    for lit in DARK_LITERALS:
        if lit in base or lit in hover:
            bad.append(".to-bottom 规则块内仍硬编码暗色 %s" % lit)

    # a. 颜色声明必须走变量
    for selector, decl_block, required in (
            (".to-bottom", base, (
                ("background", "var(--to-bottom-bg)"),
                ("box-shadow", "var(--to-bottom-shadow)"),
                ("border", "var(--border)"),
                ("color", "var(--text)"))),
            (".to-bottom:hover", hover, (
                ("background", "var(--to-bottom-hover-bg)"),
                ("color", "var(--green)"))),
            (".to-bottom-dot", dot, (
                ("background", "var(--to-bottom-dot)"),))):
        if not decl_block:
            bad.append("缺少 %s 规则" % selector)
            continue
        decls = dict((k, v.strip()) for k, v in COLOR_DECL_RE.findall(decl_block))
        for prop, expect in required:
            got = decls.get(prop, "")
            if expect not in got:
                bad.append("%s 的 %s 未消费主题变量 %s（实际：%r）"
                           % (selector, prop, expect, got))
        for prop, value in decls.items():
            if re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", value) and "var(" not in value:
                bad.append("%s 的 %s 仍是字面色值（%s），未走变量" % (selector, prop, value))

    # c. 浅色主题必须覆盖同名组件变量，且不新增硬编码选择器
    if not light:
        bad.append('settings.css 缺少 html[data-theme="light"] 覆盖块')
    else:
        for name in ("--to-bottom-bg", "--to-bottom-hover-bg",
                     "--to-bottom-shadow"):
            if not re.search(r"%s\s*:" % re.escape(name), light):
                bad.append("浅色主题未覆盖 %s" % name)
    if re.search(r'html\[data-theme="light"\]\s+\.to-bottom\b', settings_css):
        bad.append('浅色主题另写了 .to-bottom 选择器（硬编码分叉），应改覆盖变量')

    # e. 尺寸/定位/hidden 契约不变
    for anchor in ("right: 20px", "bottom: 16px", "width: 38px",
                   "height: 38px", "border-radius: 50%"):
        if anchor not in base:
            bad.append(".to-bottom 定位/尺寸契约被改动：缺少 %s" % anchor)
    if not re.search(r"\.to-bottom\[hidden\]\s*\{\s*display:\s*none", style_css):
        bad.append("缺少 .to-bottom[hidden] { display: none }")
    return bad


def test_当前实现全部走主题变量():
    problems = _problems(_read(STYLE_CSS), _read(SETTINGS_CSS))
    assert not problems, "回到底部主题变量检查未通过：\n" + "\n".join(problems)


def test_反跑_规则改回硬编码暗色必须报错():
    css = _read(STYLE_CSS).replace(
        "background: var(--to-bottom-bg);",
        "background: rgba(30, 34, 42, .86);")
    problems = _problems(css, _read(SETTINGS_CSS))
    assert any("硬编码暗色" in p or "未消费主题变量" in p for p in problems), problems


def test_反跑_删掉浅色覆盖必须报错():
    css = _read(SETTINGS_CSS).replace("--to-bottom-bg: rgba(255, 255, 255, .90);", "")
    problems = _problems(_read(STYLE_CSS), css)
    assert any("浅色主题未覆盖 --to-bottom-bg" in p for p in problems), problems


def test_反跑_红点写死颜色必须报错():
    css = _read(STYLE_CSS).replace(
        "background: var(--to-bottom-dot);", "background: #f85149;")
    problems = _problems(css, _read(SETTINGS_CSS))
    assert any("--to-bottom-dot" in p and "未消费主题变量" in p for p in problems), problems
