# -*- coding: utf-8 -*-
"""T-0848：UI 小件 —— 会话标题「更多」菜单复制会话 ID + 多列表格超宽修复。

对标 dsh v0.3.0-rc.1 的两条小项。判据走 `tests/webui_harness.py` 零依赖 DOM 桩
（真实加载 app.js / messages.js），表格部分含静态锚点与渲染断言。
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests.webui_harness import run_case  # noqa: E402

CASES = r'''
const CASES = {
  async copyId() {
    __lhSetFetcher(function () {
      const frames = 'data: {"session_id":"S-0848"}\n\ndata: [DONE]\n\n';
      let used = false;
      return Promise.resolve({
        ok: true, status: 200,
        body: { getReader() { return { read() {
          if (used) return Promise.resolve({ done: true, value: undefined });
          used = true;
          return Promise.resolve({ done: false, value: new TextEncoder().encode(frames) });
        } }; } },
        json: function () { return Promise.resolve({}); },
        text: function () { return Promise.resolve(''); }
      });
    });
    const input = document.getElementById('input');
    input.value = 'hi';
    input.dispatch('keydown', { key: 'Enter', shiftKey: false, isComposing: false });
    await sleep(80);

    const texts = [];
    const orig = Messages.addSystem;
    Messages.addSystem = function (t, e) { texts.push(String(t)); return orig(t, e); };
    const copied = [];
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: function (t) { copied.push(String(t)); return Promise.resolve(); } },
      configurable: true, writable: true
    });

    const title = document.getElementById('session-title');
    title.click();
    const items = document.body.querySelectorAll('.title-menu-item');
    if (items.length !== 2) throw new Error('标题菜单应有 2 项，实际 ' + items.length);
    const labels = items.map(function (x) { return x.textContent; });
    if (labels.indexOf('复制会话 ID') < 0) throw new Error('缺少 复制会话 ID 菜单项：' + JSON.stringify(labels));
    if (labels.indexOf('重命名会话') < 0) throw new Error('缺少 重命名会话 菜单项：' + JSON.stringify(labels));
    const copyItem = items.filter(function (x) { return x.textContent === '复制会话 ID'; })[0];
    if (!copyItem) throw new Error('找不到 复制会话 ID 菜单项：' + JSON.stringify(labels));
    copyItem.click();
    await sleep(40);
    if (copied.length !== 1) throw new Error('clipboard 应收到 1 次写入，实际 ' + JSON.stringify(copied));
    if (copied[0] !== 'S-0848') throw new Error('复制内容应与会话 id 完全一致，实际 ' + JSON.stringify(copied[0]));
    if (texts.indexOf('已复制会话 ID') < 0) throw new Error('应提示 已复制会话 ID，实际 ' + JSON.stringify(texts));
  },
  async copyFallback() {
    // clipboard 缺失 → 降级 textarea + execCommand；桩 execCommand 返回 false → 失败文案可见且不抛
    try { delete navigator.clipboard; } catch (e) {}
    if (navigator.clipboard) throw new Error('前置：clipboard 应已移除');
    const texts = [];
    const orig = Messages.addSystem;
    Messages.addSystem = function (t, e) { texts.push(String(t)); return orig(t, e); };
    const title = document.getElementById('session-title');
    title.click();
    const items = document.body.querySelectorAll('.title-menu-item');
    if (items.length !== 2) throw new Error('第二次开菜单应有 2 项，实际 ' + items.length);
    const copyItem = items.filter(function (x) { return x.textContent === '复制会话 ID'; })[0];
    if (!copyItem) throw new Error('找不到 复制会话 ID 菜单项');
    copyItem.click();
    await sleep(40);
    const hit = texts.filter(function (t) { return t.indexOf('复制失败') === 0; });
    if (hit.length !== 1) throw new Error('降级失败应给 复制失败 文案，实际 ' + JSON.stringify(texts));
  },
  async tableWrap() {
    const html = Messages.renderMarkdown('| 列一 | 列二 | 列三 |\n| --- | --- | --- |\n| 1 | 2 | 3 |');
    if (html.indexOf('md-table-wrap') < 0) throw new Error('表格应包在 .md-table-wrap 里：' + html);
    if (html.indexOf('md-table') < 0) throw new Error('表格本体应保留 .md-table');
  }
};
'''


def _case(tmp_path, name):
    rc, out, err = run_case(tmp_path, CASES, name)
    assert rc == 0, ('用例 %s 失败 rc=%s\n--- stdout ---\n%s\n--- stderr ---\n%s'
                    % (name, rc, out[-2000:], err[-2000:]))
    assert ('CASE_OK ' + name) in out, out


def test_标题菜单复制会话id(tmp_path):
    _case(tmp_path, 'copyId')


def test_clipboard缺失走降级(tmp_path):
    _case(tmp_path, 'copyFallback')


def test_表格渲染包wrap(tmp_path):
    _case(tmp_path, 'tableWrap')


def test_静态锚点():
    css = open(os.path.join(ROOT, 'webui', 'style.css'), encoding='utf-8').read()
    assert '.md-table-wrap' in css, 'style.css 应有 .md-table-wrap 规则'
    assert 'overflow-wrap' in css, 'style.css 应有 overflow-wrap'
    assert 'word-break' in css, 'style.css 应有 word-break 断行兜底'
    js = open(os.path.join(ROOT, 'webui', 'messages.js'), encoding='utf-8').read()
    assert '<div class="md-table-wrap">' in js, 'messages.js 渲染处应包 .md-table-wrap'


def test_app_js_有复制实现():
    src = open(os.path.join(ROOT, 'webui', 'app.js'), encoding='utf-8').read()
    assert 'function copySessionId(' in src
    assert 'navigator.clipboard' in src
    assert "execCommand('copy')" in src or 'execCommand("copy")' in src
    assert 'title-menu-item' in src
