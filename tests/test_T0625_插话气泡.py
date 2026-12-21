# -*- coding: utf-8 -*-
"""T-0625：插话（steer）气泡可见可恢复（node 桩，零依赖）。

用户第 3 条反馈的界面症状：任务运行中发「看看奶茶大战再起的详细报道」，
界面只回一行灰字「已插入到正在运行的任务（位置 1）：将在下一步之前生效」，
之后**什么都没有**；最终输出仍是第一条 prompt。

判据（对齐任务卡「前端渲染」段）：
  a. 插入成功立刻渲染 user 气泡（视觉与普通消息区分），徽标「已插话 · 等待下一步」；
     正文必须当场看得见（不许只有一行灰字）；
  b. 收到 {"种类":"插话","状态":"已生效"} → 徽标改「已生效」；
  c. {"种类":"插话","状态":"未生效"} → 徽标变红「未生效，请重发」，并提供一键重发；
  d. 落定后不在会话里出现第二遍（按 id 去重）；
  e. 反跑：把「插入即出气泡」退化成只 addSystem → a 立红。

行为用例走 tests/webui_harness 的共用桩（真 app.js + 真 messages.js）。
"""
import os

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
MESSAGES_JS = os.path.join(ROOT, 'webui', 'messages.js')


# ---------------------------------------------------------------------
# 静态契约：气泡/徽标/结局帧/重发 的接线必须都在
# ---------------------------------------------------------------------

def test_静态契约_插话气泡与结局帧接线():
    app = open(APP_JS, 'r', encoding='utf-8').read()
    msg = open(MESSAGES_JS, 'r', encoding='utf-8').read()
    for token in ('function steerIntoRunning', 'Messages.addSteer',
                  'Messages.markSteerFailed', 'Messages.markSteerApplied',
                  'newUserMsgId', 'function retrySteer'):
        assert token in app, ('app.js 缺少插话要素', token)
    # 红线：不许只 addSystem 就算交付 —— 插入必须落到气泡
    assert 'Messages.addSteer(text, "pending", msgId)' in app, \
        '插入受理后必须先渲染插话气泡（不许只 addSystem）'
    # 结局帧必须被消费
    assert 'json.种类 === "插话"' in app, 'app.js 必须处理 插话 结局帧'
    assert 'steerState === "未生效"' in app, 'app.js 必须识别 未生效 状态'
    for token in ('function addSteer', 'function setSteerState',
                  'function findSteerRow', 'steer-badge', 'steer-retry',
                  '未生效，请重发', '已插话 · 等待下一步',
                  'function addSteerAsUser', 'function applySteerAsUser'):
        assert token in msg, ('messages.js 缺少插话要素', token)
    # T-0811：composer 不再有「插入」按钮；运行中 Enter 仍然只排队下一轮，
    #   插话唯一入口是等待区的「插入」。
    assert 'steerBtn' not in app, 'T-0811 起 app.js 不许再引用 #steer-btn'
    assert 'isRunning() && inputEl.value.trim()' not in app, \
        'T-0811 起不许把 Enter 绑成隐式插话'
    assert 'dock-insert' in app and '插入按钮.textContent = "插入"' in app, '插话唯一入口（等待区「插入」）丢失'


# ---------------------------------------------------------------------
# 行为用例
# ---------------------------------------------------------------------

_CASES_JS = r'''
function rows(cls) {
  const root = document.getElementById('messages');
  return root.children.filter(c => String(c.className).indexOf(cls) >= 0);
}
function steerRows() { return rows('steer'); }
function badgeOf(row) {
  const b = row.querySelector('.steer-badge');
  return b ? String(b.textContent) : '';
}
function retryOf(row) { return row.querySelector('.steer-retry'); }
function jsonResp(obj) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(obj) });
}

// 统一 fetcher：/api/task/steer 走桩，chat 走 SSE 假流，其余走空闲快照。
//   steer 的响应由 opts.steer 指定；chat 打开一条可 push 的流（供结局帧注入）。
function install(opts) {
  opts = opts || {};
  global.__lhSteers = [];
  let stream = null;
  global.__lhSetFetcher(function (url, o) {
    const u = String(url);
    if (u.indexOf('/api/task/steer') >= 0) {
      const body = o && o.body ? JSON.parse(o.body) : {};
      global.__lhSteers.push(body);
      return jsonResp(opts.steer || { ok: true, '生效': true, id: body.id, '位置': 1 });
    }
    if (u.indexOf('/queue') >= 0) return jsonResp({ '忙': false, '深度': 0, '占用秒': 0, '待办': [] });
    if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
    if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': [] });
    if (u.indexOf('/api/task/') >= 0) return jsonResp({ ok: true });
    // 其余（chat）：开一条 SSE 流
    const body = o && o.body ? JSON.parse(o.body) : {};
    global.__lhRequests.push(body);
    stream = global.__lhMakeSseStream([]);
    return Promise.resolve({ ok: true, status: 200, body: stream.body });
  });
  return () => stream;
}

const CASES = {
  // a. 插入受理即出气泡：正文当场可见 + 徽标「已插话 · 等待下一步」+ 带同源 id 请求
  async steerBubbleImmediatelyVisible() {
    install();
    T.selectSession('s-steer-a');
    await sleep(30);
    const input = document.getElementById('input');
    input.value = '看看奶茶大战再起的详细报道';
    T.steerIntoRunning();
    await sleep(60);
    const list = steerRows();
    if (list.length !== 1) throw new Error('插入受理后应有且仅有 1 个插话气泡，实际 ' + list.length);
    const row = list[0];
    // 正文可见：真浏览器里 textContent 会聚合子节点；node 桩只记录 innerHTML，
    //   所以两处都看（.steer-body 是正文落点）。
    const bodyEl = row.querySelector('.steer-body');
    const shown = String(row.textContent) + '|' + String((bodyEl && bodyEl.innerHTML) || '');
    if (shown.indexOf('看看奶茶大战再起的详细报道') < 0) {
      throw new Error('插话正文必须当场可见（不许只有一行灰字）：' + shown);
    }
    const badge = badgeOf(row);
    if (badge.indexOf('已插话') < 0 || badge.indexOf('等待下一步') < 0) {
      throw new Error('徽标应为「已插话 · 等待下一步」，实际「' + badge + '」');
    }
    const mid = String((row.dataset && row.dataset.msgId) || '');
    if (!/^u-\d+-\d{4}$/.test(mid)) {
      throw new Error('插话气泡必须带稳定 id（u-<毫秒>-<4位>），实际 ' + mid);
    }
    if (!global.__lhSteers.length) throw new Error('必须真的发出 POST /api/task/steer');
    const sent = global.__lhSteers[0];
    if (sent.text !== '看看奶茶大战再起的详细报道') throw new Error('请求文本不对：' + JSON.stringify(sent));
    if (String(sent.id || '') !== mid) {
      throw new Error('请求 id 必须与气泡 id 同源（幂等键）：' + sent.id + ' vs ' + mid);
    }
    if (input.value !== '') throw new Error('受理后输入框应清空');
  },

  // b. 已生效帧 → 气泡归一成普通 user 消息（T-0811），且不新增第二行
  async steerAppliedByFrame() {
    const getStream = install();
    T.selectSession('s-steer-b');
    await sleep(30);
    // 先开一条流（模拟任务正在跑），插话落在这条流上
    const p = T.sendMessage('第一轮长任务');
    await sleep(30);
    const st = getStream();
    const input = document.getElementById('input');
    input.value = '再补一条：要带发布时间';
    T.steerIntoRunning();
    await sleep(60);
    const row = steerRows()[0];
    if (!row) throw new Error('运行中插入必须出插话气泡');
    const id = String(row.dataset.msgId || '');
    // 服务端「下一步取用」后推的结局帧
    st.push(global.__lhSseFrame({ '种类': '插话', '状态': '已生效', id: id }));
    await sleep(40);
    if (badgeOf(row) !== '') throw new Error('已生效后不许再挂插话徽标，实际「' + badgeOf(row) + '」');
    if (String(row.className).indexOf('steer') >= 0) {
      throw new Error('已生效的插话必须归一成普通 user 行，实际 ' + row.className);
    }
    if (String(row.className).indexOf('user') < 0) throw new Error('归一后必须仍是 user 行');
    if (steerRows().length !== 0) throw new Error('等待区/插话态不许再留着这条（应出队）');
    st.push(global.__lhDONE);
    st.end();
    await p;
  },

  // c. 未生效 → 徽标变红 + 可一键重发（重发走普通发送通道）
  async steerFailedIsRedAndRetryable() {
    install({ steer: { ok: true, '生效': false, id: 'u-1-0001', '位置': 0 } });
    T.selectSession('s-steer-c');
    await sleep(30);
    const input = document.getElementById('input');
    input.value = '这条应该未生效';
    T.steerIntoRunning();
    await sleep(60);
    const list = steerRows();
    if (list.length !== 1) throw new Error('未生效也必须留一个气泡（不许丢信息），实际 ' + list.length);
    const row = list[0];
    if (String(row.className).indexOf('steer-failed') < 0) {
      throw new Error('未生效的气泡必须带 steer-failed 类（红），实际 ' + row.className);
    }
    const badge = badgeOf(row);
    if (badge.indexOf('未生效') < 0 || badge.indexOf('重发') < 0) {
      throw new Error('未生效徽标应为「未生效，请重发」，实际「' + badge + '」');
    }
    const retry = retryOf(row);
    if (!retry || retry.hidden !== false) throw new Error('未生效必须提供可点的一键重发按钮');
    if (String(retry.dataset.text || '').indexOf('这条应该未生效') < 0) {
      throw new Error('重发按钮必须带着原文（回填后可再发）');
    }
    // 点重发 → 走普通发送通道（body 里带这条文本）
    global.__lhRequests.length = 0;
    retry.click();
    await sleep(60);
    const bodies = global.__lhRequests.filter(b => JSON.stringify(b).indexOf('这条应该未生效') >= 0);
    if (!bodies.length) throw new Error('点重发必须真的把这条作为新一轮发出');
  },

  // d. 同 id 再来一次（刷新/重连）不产生第二条气泡
  async steerIdempotentBySameId() {
    install();
    T.selectSession('s-steer-d');
    await sleep(30);
    const input = document.getElementById('input');
    input.value = '同一条插话';
    T.steerIntoRunning();
    await sleep(60);
    const row = steerRows()[0];
    const id = String(row.dataset.msgId || '');
    // 服务端消息层同 id 的记录回流（刷新）
    Messages.addSteer('同一条插话', 'pending', id);
    await sleep(20);
    if (steerRows().length !== 1) {
      throw new Error('同 id 必须认回同一条气泡，实际 ' + steerRows().length + ' 条');
    }
    // 先到的「未生效」再被「已生效」覆盖：仍是同一条，最终归一成普通 user 行
    Messages.markSteerFailed(id, '同一条插话');
    Messages.markSteerApplied(id);
    await sleep(20);
    if (steerRows().length !== 0) throw new Error('已生效后不许再留在插话态');
    const userRows = document.getElementById('messages').children
      .filter(c => String(c.className).indexOf('user') >= 0);
    if (userRows.length !== 1) throw new Error('状态流转不许复制气泡，实际 ' + userRows.length + ' 条 user 行');
    if (badgeOf(userRows[0]) !== '') throw new Error('归一后不许再有徽标');
  }
};
'''


def _run(tmp_path, case, app_src=None):
    return run_case(tmp_path, _CASES_JS, case, app_src=app_src, tag='t0625bubble')


def test_插入后立即可见user气泡(tmp_path):
    rc, out, err = _run(tmp_path, 'steerBubbleImmediatelyVisible')
    assert rc == 0, ('插入后未立即出现插话气泡', out[-1500:], err[-1500:])


def test_已生效帧改徽标(tmp_path):
    rc, out, err = _run(tmp_path, 'steerAppliedByFrame')
    assert rc == 0, ('已生效帧未落到徽标', out[-1500:], err[-1500:])


def test_未生效变红且可重发(tmp_path):
    rc, out, err = _run(tmp_path, 'steerFailedIsRedAndRetryable')
    assert rc == 0, ('未生效未变红或不可重发', out[-1500:], err[-1500:])


def test_同id不出现第二遍(tmp_path):
    rc, out, err = _run(tmp_path, 'steerIdempotentBySameId')
    assert rc == 0, ('同 id 去重失效', out[-1500:], err[-1500:])


# ---------------------------------------------------------------------
# e. 反跑：把「插入即出气泡」退化成「只 addSystem」→ 用例 a 必须立红
# ---------------------------------------------------------------------

_BUBBLE_ANCHOR = 'Messages.addSteer(text, "pending", msgId);'


def test_反跑_只addSystem必须立红(tmp_path):
    src = open(APP_JS, 'r', encoding='utf-8').read()
    assert src.count(_BUBBLE_ANCHOR) == 1, (
        '反跑锚点丢失或出现多处（插入即出气泡那一行）', src.count(_BUBBLE_ANCHOR))
    # 退化成旧实现：只 addSystem 一行灰字，不出气泡
    mutated = src.replace(
        _BUBBLE_ANCHOR,
        'addSystem("已插入到正在运行的任务：将在下一步之前生效。");', 1)
    rc, out, err = _run(tmp_path, 'steerBubbleImmediatelyVisible', app_src=mutated)
    assert rc != 0, (
        '反跑失败：只 addSystem 时用例 a 仍通过 —— 说明「不许只 addSystem」没被钉住\n'
        + out[-1200:] + err[-1200:])
