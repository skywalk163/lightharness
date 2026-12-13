# -*- coding: utf-8 -*-
"""T-0841：输入框 ↑/↓ 召回本会话已发送消息（草稿保护，对标 dsh v0.3.0-rc.1）。

判据走 `tests/webui_harness.py` 的零依赖 DOM 桩（真实加载 app.js）：
  · 发送两条真实消息后，空框 ↑ 依次召回；
  · ↓ 越过最新一条回到进入前的空草稿；
  · 有非空草稿时 ↑ 不接管（保留原生行为，不覆盖正在编辑的内容）；
  · Shift+↑ 不触发；到最早一条不越界；
  · 相邻重复发送去重（连发两条相同 → 历史只一条）。

反跑：删掉 `histDraft` 恢复分支 → 用例「↓ 到底回空草稿」必红。
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests.webui_harness import run_case  # noqa: E402

CASES = r'''
const CASES = {
  async history() {
    const input = document.getElementById('input');
    function press(k, extra) {
      return input.dispatch('keydown', Object.assign({ key: k, shiftKey: false, isComposing: false }, extra || {}));
    }
    function send(text) { input.value = text; press('Enter'); }
    function expect(actual, want, msg) {
      if (actual !== want) throw new Error(msg + '：期望 ' + JSON.stringify(want) + '，实际 ' + JSON.stringify(actual));
    }

    send('第一条');
    await sleep(30);
    expect(input.value, '', '发送后应清空输入框');
    send('第二条');
    await sleep(30);
    expect(input.value, '', '第二条发送后应清空输入框');

    press('ArrowUp');
    expect(input.value, '第二条', '第一次 ↑ 应召回最新一条');
    press('ArrowUp');
    expect(input.value, '第一条', '第二次 ↑ 应召回更早一条');
    press('ArrowUp');
    expect(input.value, '第一条', '到最早一条后不该越界');
    press('ArrowDown');
    expect(input.value, '第二条', '↓ 应回到下一条');
    press('ArrowDown');
    expect(input.value, '', '↓ 到底应回到进入前的空草稿');

    // 有草稿时 ↑ 不接管
    input.value = '草稿ABC';
    const e = press('ArrowUp');
    expect(input.value, '草稿ABC', '有草稿时 ↑ 不该覆盖正在编辑的内容');
    if (e.defaultPrevented) throw new Error('有草稿时不该 preventDefault');

    // Shift+↑ 不召回
    input.value = '';
    press('ArrowUp', { shiftKey: true });
    expect(input.value, '', 'Shift+↑ 不该召回历史');

    // 相邻重复去重：再发一条与最后相同，历史不应新增
    send('第二条');
    await sleep(30);
    press('ArrowUp');
    expect(input.value, '第二条', '去重后 ↑ 仍是最后一条');
    press('ArrowUp');
    expect(input.value, '第一条', '去重后更早一条仍是 第一条');
  }
};
'''


def test_input_history_recall(tmp_path):
    rc, out, err = run_case(tmp_path, CASES, 'history')
    assert rc == 0, ('输入框历史召回场景失败 rc=%s\n--- stdout ---\n%s\n--- stderr ---\n%s'
                    % (rc, out[-2000:], err[-2000:]))
    assert 'CASE_OK history' in out, out


def test_app_js_有历史召回实现():
    src = open(os.path.join(ROOT, 'webui', 'app.js'), encoding='utf-8').read()
    assert 'function recallHistory(' in src, 'app.js 应有 recallHistory'
    assert 'function recordSentHistory(' in src, 'app.js 应有 recordSentHistory'
    assert 'histDraft' in src, 'app.js 应保存进入浏览态前的草稿'
