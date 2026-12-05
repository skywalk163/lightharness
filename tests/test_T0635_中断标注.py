# -*- coding: utf-8 -*-
"""T-0635：中断标注在气泡尾部「一行弱化文字」，不新增气泡、不做 error 气泡（node 桩）。

卡面判据：
  a) 回放 interrupted 记录 → 出现标注「已被用户停止」，且**气泡数量不变**；
  b) 正常 completed / 老记录（无 状态）→ 不出现任何标注（行为与以前一致）；
  c) 步数/token 上限（状态 completed + 结束原因）→ 标注「达到步数上限」；
  d) 标注不是 error 气泡：DOM 里不许多出 error 行 / sys 行（用户主动停止不是错误）；
  e) 反跑：把 appendRecord 里的 setAssistantTail 调用删掉 → 「含系统回执」那条回放路径立红。

两处渲染入口都要认字段：messages.js 的 renderHistory 与 app.js 的 appendRecord
（含系统回执的会话走后者）。行为用例走 tests/webui_harness 的共用桩（真 app.js + 真 messages.js）。
"""
import os

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI = os.path.join(ROOT, 'webui')
APP_JS = os.path.join(WEBUI, 'app.js')
MESSAGES_JS = os.path.join(WEBUI, 'messages.js')


# ---------------------------------------------------------------------
# 静态契约：两个渲染入口都接上，且没有 CSS 依赖（style.css 不在本卡允许路径）
# ---------------------------------------------------------------------

def test_静态契约_两个回放入口都认状态字段():
    msg = open(MESSAGES_JS, 'r', encoding='utf-8').read()
    app = open(APP_JS, 'r', encoding='utf-8').read()
    for token in ('function assistantTailLabel', 'function setAssistantTail',
                  '已被用户停止', '达到步数上限', '达到 token 上限',
                  'assistantTailLabel: assistantTailLabel', 'setAssistantTail: setAssistantTail'):
        assert token in msg, ('messages.js 缺少中断标注要素', token)
    # renderHistory 的 assistant 分支必须调用
    i = msg.index('} else if (role === "assistant") {')
    assert 'setAssistantTail(row, m)' in msg[i:i + 600], 'renderHistory 没接中断标注'
    # appendRecord 同理
    k = app.index('} else if (role === "assistant") {')
    assert 'Messages.setAssistantTail' in app[k:k + 600], 'appendRecord 没接中断标注'
    # 红线：不许做成 error 气泡 / 新气泡
    for bad in ('addSystem', 'classList.add("error")'):
        assert bad not in msg[i:i + 600], '中断标注不许做成系统行/error 气泡'


# ---------------------------------------------------------------------
# 行为用例
# ---------------------------------------------------------------------

_CASES_JS = r'''
function reset() {
  const r = document.getElementById('messages');
  r.children.length = 0;
}
function rows(cls) {
  const r = document.getElementById('messages');
  return r.children.filter(c => String(c.className).indexOf(cls) >= 0);
}
function tails() {
  return rows('mrow').map(c => {
    const t = c.querySelector('.msg-tail');
    return t ? String(t.textContent) : null;
  }).filter(x => x !== null);
}
function errRows() {
  const r = document.getElementById('messages');
  return r.children.filter(c => String(c.className).indexOf('error') >= 0 ||
                                 String(c.className).indexOf('sys') === 0);
}

const CASES = {
  async interrupted_无系统行() {
    reset();
    Messages.renderHistory([
      { 角色: 'user', 内容: '第一条' },
      { 角色: 'assistant', 内容: '半截回复', 状态: 'interrupted', 中止原因: 'user_stop' }
    ]);
    if (rows('mrow').length !== 2) throw new Error('气泡数量变了：' + rows('mrow').length);
    const t = tails();
    if (t.length !== 1 || t[0].indexOf('已被用户停止') < 0)
      throw new Error('中断标注缺失/文案不对：' + JSON.stringify(t));
    if (errRows().length) throw new Error('中断标注做成了 error/sys 行：' + errRows().length);
  },

  async interrupted_含系统回执() {
    reset();
    T.renderSessionHistory([
      { 角色: 'user', 内容: '第一条' },
      { 角色: 'assistant', 内容: '半截回复', 状态: 'interrupted', 中止原因: 'user_stop' },
      { 角色: 'system', 内容: '（用户中止）' }
    ]);
    if (rows('assistant').length !== 1) throw new Error('assistant 气泡数量变了');
    if (rows('mrow').length !== 2) throw new Error('总气泡数量变了：' + rows('mrow').length);
    const t = tails();
    if (t.length !== 1 || t[0].indexOf('已被用户停止') < 0)
      throw new Error('含系统回执的回放路径没打标注：' + JSON.stringify(t));
    if (errRows().length !== 1) throw new Error('系统行数量异常（标注不该新增行）：' + errRows().length);
  },

  async completed与老记录不打标() {
    reset();
    Messages.renderHistory([
      { 角色: 'user', 内容: '第一条' },
      { 角色: 'assistant', 内容: '正常回复', 状态: 'completed' }
    ]);
    if (tails().length) throw new Error('completed 不该有标注：' + JSON.stringify(tails()));
    const n1 = rows('mrow').length;

    reset();
    Messages.renderHistory([
      { 角色: 'user', 内容: '第一条' },
      { 角色: 'assistant', 内容: '老会话回复', 时间: '20261201_120000' }
    ]);
    if (tails().length) throw new Error('无状态字段的老记录不该有标注：' + JSON.stringify(tails()));
    if (rows('mrow').length !== n1) throw new Error('老记录气泡数量变了');
  },

  async 步数上限标注() {
    reset();
    Messages.renderHistory([
      { 角色: 'user', 内容: '第一条' },
      { 角色: 'assistant', 内容: '跑到上限', 状态: 'completed', 结束原因: 'max-steps' }
    ]);
    const t = tails();
    if (t.length !== 1 || t[0].indexOf('达到步数上限') < 0)
      throw new Error('上限标注缺失：' + JSON.stringify(t));
  }
};
'''


def test_回放interrupted出现标注且气泡数不变(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, 'interrupted_无系统行')
    assert rc == 0, out + err


def test_含系统回执路径同样打标(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, 'interrupted_含系统回执')
    assert rc == 0, out + err


def test_正常完成与老记录都不打标(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, 'completed与老记录不打标')
    assert rc == 0, out + err


def test_步数与token上限有标注(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, '步数上限标注')
    assert rc == 0, out + err


def test_反跑_删掉appendRecord标注则该路径立红(tmp_path):
    src = open(APP_JS, 'r', encoding='utf-8').read()
    标记 = 'if (Messages.setAssistantTail) Messages.setAssistantTail(row, m);'
    assert 标记 in src, 'appendRecord 里没有标注调用'
    坏源 = src.replace(标记, '', 1)
    assert 坏源 != src
    rc, out, err = run_case(tmp_path, _CASES_JS, 'interrupted_含系统回执', app_src=坏源, tag='rev')
    assert rc != 0, '反跑失效：删掉 appendRecord 的标注调用，用例仍然绿：' + out + err
