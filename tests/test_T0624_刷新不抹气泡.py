# -*- coding: utf-8 -*-
"""T-0624：刷新/切会话不得抹掉流中的 user 气泡（前端合并式刷新）。

用户第 4 条反馈：「切换到其它会话再切回来，信息丢得更多，碰到过第一条 prompt 都看不到」。

修复前的两个叠加缺陷：
  1) 服务端 user 消息只在整轮跑完才落库 → 轮中 GET 的 消息[] 里没有这一条；
  2) 前端 refreshCurrentSession 拿 消息[] 直接 renderSessionHistory(list) 整段清屏重放
     → 服务端列表里没有当前 user 消息时，屏幕上的 user 气泡被抹掉。

本文件只测前端（node + DOM 桩，复用 tests/webui_harness.py），服务端侧由
tests/test_T0624_用户消息即时落库.py 的黑盒 E2E 覆盖。

判据：
  a) 流中 refresh：服务端还没有这条 user 消息 → 气泡仍在，且只有一条；
  b) 流中 refresh：服务端已有这条（同 id）→ 不重复渲染（幂等靠 id）；
  c) 流中 refresh：服务端多出 assistant → 追加到末尾，user 气泡不动；
  d) 流结束后 refresh：全量对齐，user(1) → assistant(1) 顺序正确；
  e) 发送失败回滚：气泡撤掉后基线同步减一，随后 refresh 不会把旧记录又画一遍。
"""
import os

import pytest

from tests.webui_harness import run_case

APP_JS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'webui', 'app.js')


CASES_JS = r'''
const TT = global.__lhTest;

function rows() { return document.getElementById('messages').children.slice(); }
function rowText(row) {
  var parts = [(row && row.dataset && row.dataset.msgId) || ''];
  var kids = (row && row.children) || [];
  for (var i = 0; i < kids.length; i++) {
    parts.push(String(kids[i].textContent || ''), String(kids[i].innerHTML || ''));
  }
  return parts.join(' | ');
}
function texts() { return rows().map(rowText); }
function countOf(needle) {
  return texts().filter(function (t) { return t.indexOf(needle) >= 0; }).length;
}
function rowByMsgId(id) {
  var all = rows();
  for (var i = 0; i < all.length; i++) {
    if (all[i].dataset && all[i].dataset.msgId === id) return all[i];
  }
  return null;
}
function assert(cond, msg) { if (!cond) throw new Error(msg); }
function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

// 场景化的 fetch 桩：POST → 未收尾的 SSE 流；GET /api/sessions/<id> → 可替换的 消息[]
function installFetch(state) {
  global.__lhSetFetcher(function (url, opts) {
    var method = (opts && opts.method) || 'GET';
    if (method === 'POST') {
      state.posts.push(JSON.parse((opts && opts.body) || '{}'));
      // 注意：__lhMakeSseStream 的初始 chunks 必须是 {done,value}；字符串帧要用 push
      var s = global.__lhMakeSseStream([]);
      s.push(global.__lhSseFrame({ session_id: 's1' }));
      s.push(global.__lhSseFrame({ choices: [{ delta: { content: '助手第一段' } }] }));
      state.stream = s;
      return Promise.resolve({ ok: true, status: 200, body: s.body });
    }
    if (url.indexOf('/api/sessions/') === 0) {
      state.gets.push(url);
      var data = { 消息: (state.messages || []).slice() };
      return Promise.resolve({
        ok: true, status: 200,
        json: function () { return Promise.resolve(data); }
      });
    }
    return new Promise(function () {});   // 其余请求保持挂起（不干扰本场景）
  });
}

async function settle(n) {
  for (var i = 0; i < (n || 6); i++) await sleep(3);
}

const CASES = {};

// a + b + c：流中刷新只追加，不清屏
CASES.refreshDuringStreamKeepsUserBubble = async function () {
  var state = { posts: [], gets: [], messages: [], stream: null };
  installFetch(state);
  TT.setStreaming(false);

  var sending = TT.sendMessage('第一句话-0624');
  await settle(8);

  assert(countOf('第一句话-0624') === 1, '发送后应有一个 user 气泡: ' + texts().join(' / '));
  assert(state.posts.length === 1, '应发出一条请求');
  assert(String(state.posts[0]['用户消息id'] || '').indexOf('u-') === 0,
    '请求体应带 用户消息id（服务端据此幂等落库）: ' + JSON.stringify(state.posts[0]['用户消息id']));
  var sentId = state.posts[0]['用户消息id'];
  assert(!!rowByMsgId(sentId), 'user 气泡应挂 dataset.msgId=' + sentId + ': ' + texts().join(' / '));

  // a) 服务端还没有这条（修复前的库形态）→ 刷新不能抹掉气泡
  state.messages = [];
  await TT.refreshCurrentSession('s1', true);
  assert(countOf('第一句话-0624') === 1, '流中刷新把 user 气泡抹掉了: ' + texts().join(' / '));

  // b) 服务端已有这条（同 id）→ 不重复渲染
  state.messages = [{ 角色: 'user', 内容: '第一句话-0624', id: sentId, 状态: 'sent' }];
  await TT.refreshCurrentSession('s1', true);
  assert(countOf('第一句话-0624') === 1, '流中刷新把同一条 user 画了两遍: ' + texts().join(' / '));

  // c) 服务端多出 assistant → 追加末尾，user 不动
  var before = rows().length;
  state.messages = [
    { 角色: 'user', 内容: '第一句话-0624', id: sentId, 状态: 'sent' },
    { 角色: 'assistant', 内容: '助手第一段' }
  ];
  await TT.refreshCurrentSession('s1', true);
  assert(countOf('第一句话-0624') === 1, '追加尾部时 user 气泡数量变了: ' + texts().join(' / '));
  // 桩的 .mbubble 不聚合子节点文本，assistant 正文不可读 → 以行数与基线判定追加发生
  assert(rows().length === before + 1, '服务端新增的 assistant 没追加进来: ' + texts().join(' / '));
  assert(TT.state().renderedCount === 2, '追加后基线应等于服务端条数 2: ' + JSON.stringify(TT.state()));

  state.stream.end();
  await sending.catch(function () {});
  await settle(4);
};

// d：流结束后全量对齐（顺序 user → assistant）
CASES.refreshAfterStreamEndReplaysInOrder = async function () {
  var state = { posts: [], gets: [], messages: [], stream: null };
  installFetch(state);
  TT.setStreaming(false);

  var sending = TT.sendMessage('第二句话-0624');
  await settle(8);
  state.stream.end();
  await sending.catch(function () {});
  await settle(6);

  state.messages = [
    { 角色: 'user', 内容: '第二句话-0624', id: 'u-1-0001', 状态: 'sent' },
    { 角色: 'assistant', 内容: '完整回答' }
  ];
  await TT.refreshCurrentSession('s1', true);
  var t = texts();
  // 桩不聚合 assistant 文本，但行首的「你 / L」角色标仍可读 → 用最后两行判顺序
  assert(t.length >= 2, '全量对齐后行数不足: ' + t.join(' / '));
  var last = t[t.length - 1], prev = t[t.length - 2];
  assert(prev.indexOf('你') >= 0 && last.indexOf('L') >= 0,
    '全量对齐后最后两行应为 user → assistant: ' + t.join(' / '));
  assert(TT.state().renderedCount === 2, '全量对齐后基线应为 2: ' + JSON.stringify(TT.state()));
};

// e：发送失败回滚 → 基线同步回退，后续 refresh 不重复画
CASES.rollbackKeepsBaselineInSync = async function () {
  var state = { posts: [], gets: [], messages: [], stream: null, fail: false };
  global.__lhSetFetcher(function (url, opts) {
    var method = (opts && opts.method) || 'GET';
    if (method === 'POST') {
      if (state.fail) return Promise.reject(new Error('boom'));
      var s = global.__lhMakeSseStream([]);
      s.push(global.__lhSseFrame({ session_id: 's1' }));
      s.push(global.__lhSseFrame({ choices: [{ delta: { content: '第一轮回答' } }] }));
      state.stream = s;
      return Promise.resolve({ ok: true, status: 200, body: s.body });
    }
    if (url.indexOf('/api/sessions/') === 0) {
      return Promise.resolve({
        ok: true, status: 200,
        json: function () { return Promise.resolve({ 消息: state.messages.slice() }); }
      });
    }
    return new Promise(function () {});
  });
  TT.setStreaming(false);

  // 先跑一轮成功请求，把 sessionId 绑到 s1（失败场景才有可比对象）
  var ok = TT.sendMessage('成功那句-0624');
  await settle(8);
  state.stream.end();
  await ok.catch(function () {});
  await settle(6);
  assert(TT.state().sessionId === 's1', '首轮后应绑定会话: ' + JSON.stringify(TT.state()));
  var baseAfterFirst = TT.state().renderedCount;

  state.fail = true;
  await TT.sendMessage('失败那句-0624').catch(function () {});
  await settle(4);
  // 桩的 Element.remove 是空操作，看不到 DOM 变少；这里断言「基线已回退」这一事实
  assert(TT.state().renderedCount === baseAfterFirst, '回滚后基线应回到失败前的值: ' + JSON.stringify(TT.state()));

  // 服务端确实什么都没存；刷新按基线起算（不会把失败那条当成已渲染而漏/重）
  state.messages = [{ 角色: 'assistant', 内容: '旧回答' }];
  await TT.refreshCurrentSession('s1', true);
  assert(TT.state().renderedCount === 1, '刷新后基线应等于服务端条数: ' + JSON.stringify(TT.state()));
};
'''


def _run(tmp_path, name, app_src=None, tag='t0624'):
    rc, out, err = run_case(tmp_path, CASES_JS, name, app_src=app_src, tag=tag)
    assert rc == 0, 'node 用例 %s 失败：\nSTDOUT:\n%s\nSTDERR:\n%s' % (name, out, err)
    return out


def test_流中刷新不抹user气泡(tmp_path):
    _run(tmp_path, 'refreshDuringStreamKeepsUserBubble')


def test_流结束后刷新按顺序全量对齐(tmp_path):
    _run(tmp_path, 'refreshAfterStreamEndReplaysInOrder')


def test_失败回滚后基线同步(tmp_path):
    _run(tmp_path, 'rollbackKeepsBaselineInSync')


def test_反跑_去掉合并式刷新则气泡被抹(tmp_path):
    """把 refreshCurrentSession 的「流中只追加」改回整段重放 → a 场景必须变红。"""
    src = open(APP_JS, 'r', encoding='utf-8').read()
    anchor = "if (streaming) {\n          if (list.length > renderedCount) appendSessionTail(list, renderedCount);"
    assert anchor in src, '反跑锚点失效：refreshCurrentSession 的流中分支被改动'
    bad = src.replace(anchor, "if (false) {\n          if (list.length > renderedCount) appendSessionTail(list, renderedCount);")
    rc, out, err = run_case(tmp_path, CASES_JS, 'refreshDuringStreamKeepsUserBubble',
                            app_src=bad, tag='t0624bad')
    assert rc != 0, '反跑没变红：合并式刷新被架空后用例仍通过\n' + out + err
    assert 'CASE_FAIL' in err, '反跑失败信息不符：' + err

