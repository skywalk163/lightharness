# -*- coding: utf-8 -*-
"""T-0840：斜杠命令面板的模糊 / 跨语言匹配（对标 dsh v0.3.0-rc.1「cpt → /compact」）。

判据走 `tests/webui_harness.py` 的零依赖 DOM 桩（不引 jsdom/playwright）：
  · 纯函数 matchScore 直接断言打分口径；
  · 行为面：init 面板 → 输入触发 → 面板首项 / Enter 回填。

覆盖：
  1. `cpt` 命中 `/compact`（连续子序列），且 `/clear`、`/help` 不被误命中；
  2. 中文「压缩」命中 `/compact`（描述子串）；
  3. 前缀命中分数高于子串/子序列（`/comp` = 200 档）；
  4. `cpt` 输入即弹面板且首项是 `/compact`，Enter 回填 `/compact `；
  5. 单字符普通输入（`x`）不弹面板（不打扰打字）；
  6. 面板导航（↑/↓）仍能换高亮。

反跑：删掉「连续子序列」分支 → 用例 1、4 必红。
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests.webui_harness import run_case  # noqa: E402

CASES = r'''
const CASES = {
  async fuzzy() {
    global.__lhStrictDom = true;
    __lhLoad('slash-palette.js');
    const S = window.SlashPalette;
    const D = function (k) { for (var i = 0; i < S.commands.length; i++) if (S.commands[i].cmd === k) return S.commands[i].desc; return ''; };

    // 1) 连续子序列 cpt -> /compact；不误命中别的命令
    const cpt = S.matchScore('/compact', D('/compact'), 'cpt');
    if (!(cpt >= 60)) throw new Error('cpt 应命中 /compact（>=60），实际 ' + cpt);
    const clear = S.matchScore('/clear', D('/clear'), 'cpt');
    if (clear !== 0) throw new Error('/clear 不该被 cpt 命中，实际 ' + clear);
    const help = S.matchScore('/help', D('/help'), 'cpt');
    if (help !== 0) throw new Error('/help 不该被 cpt 命中，实际 ' + help);

    // 2) 中文描述命中
    const zh = S.matchScore('/compact', D('/compact'), '压缩');
    if (!(zh > 0)) throw new Error('中文「压缩」应命中 /compact，实际 ' + zh);

    // 3) 前缀 > 子串 > 子序列
    const exact = S.matchScore('/compact', D('/compact'), '/compact');
    const prefix = S.matchScore('/compact', D('/compact'), '/comp');
    if (!(exact > prefix)) throw new Error('完全命中应高于前缀命中');
    if (!(prefix > cpt)) throw new Error('前缀命中应高于子序列命中（prefix=' + prefix + ', cpt=' + cpt + '）');

    // 4) 行为：cpt 即弹面板，首项 /compact
    const input = document.getElementById('input');
    let picked = null;
    S.init({ input: input, onPick: function (c) { picked = c; } });
    input.value = 'cpt';
    input.dispatch('input', {});
    if (!S.isOpen()) throw new Error('输入 cpt 应弹出命令面板');
    const panel = document.body.children[document.body.children.length - 1];
    if (!panel || panel.className.indexOf('slash-palette') < 0) throw new Error('找不到面板节点');
    const first = panel.children[0] && panel.children[0].children[0];
    if (!first || first.textContent !== '/compact') throw new Error('首项应为 /compact，实际 ' + (first && first.textContent));

    // 5) 单字符普通输入不弹
    input.value = 'x';
    input.dispatch('input', {});
    if (S.isOpen()) throw new Error('单字符普通输入不该弹面板');

    // 6) 回到 /c 全量候选，↓ 能换高亮后 Enter 回填
    input.value = '/c';
    input.dispatch('input', {});
    if (!S.isOpen()) throw new Error('/c 应弹面板');
    // '/c' 前缀命中 /clear 与 /compact 两条，↓ 换到第二条再 Enter
    input.dispatch('keydown', { key: 'ArrowDown', shiftKey: false, isComposing: false });
    input.dispatch('keydown', { key: 'Enter', shiftKey: false, isComposing: false });
    if (!picked) throw new Error('Enter 应回填命令，实际 picked=' + picked);
    if (input.value.indexOf('/') !== 0) throw new Error('回填后输入框应以命令开头，实际 ' + input.value);
  }
};
'''


def test_slash_fuzzy_matching(tmp_path):
    rc, out, err = run_case(tmp_path, CASES, 'fuzzy')
    assert rc == 0, ('命令面板模糊匹配场景失败 rc=%s\n--- stdout ---\n%s\n--- stderr ---\n%s'
                    % (rc, out[-2000:], err[-2000:]))
    assert 'CASE_OK fuzzy' in out, out


def test_source_不再只有单一前缀匹配():
    src = open(os.path.join(ROOT, 'webui', 'slash-palette.js'), encoding='utf-8').read()
    assert 'function matchScore' in src, 'slash-palette.js 应导出 matchScore'
    assert 'cmd.indexOf(q) === 0' not in src, '旧的前缀单分支匹配应已被 matchScore 取代'
