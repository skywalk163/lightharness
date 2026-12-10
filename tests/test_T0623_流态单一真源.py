# -*- coding: utf-8 -*-
"""T-0623：前端流态单一真源（isRunning = streaming || serverBusy）。

对齐 hive/tasks/T-0623.md 判据：
  1. serverBusy 是单一真源：/queue 忙（含深度>0）或 /api/task/tools 有 running/paused
     工具 → 忙；isRunning = streaming || serverBusy，按钮/活动条全由 isRunning 派生；
  2. 静默阈值 30s 只许出黄色提示，不许据此 setStreaming(false)；
  3. 连续 3 拍「服务端也空闲」才允许收口（且只收口一次，红字含「已结束本轮」）；
  4. 断流（读到 res.done 却没 [DONE]）：/queue 忙 → 提示「任务仍在服务端执行」并保留
     isRunning；真空闲才收口；
  5. 停止恒可用：流断了但服务端忙时点停止，必须真的打 POST /api/task/stop；
  6. 反跑：把 serverBusy 恒 false（服务端忙也点不亮）→ 用例 d 立红。

行为用例全部走 tests/webui_harness 的共用桩（真 app.js + 真 sendMessage/readStream/看门狗）。
"""
import os

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
INDEX_HTML = os.path.join(ROOT, 'webui', 'index.html')

# 反跑锚点：把"服务端忙"这个真源钉死为 false，任何忙态都点不亮
BUSY_ANCHOR = 'serverBusy = next;'


# ---------------------------------------------------------------------
# 判据 1：静态契约
# ---------------------------------------------------------------------

def test_静态契约_单一真源与停止恒可用():
    src = open(APP_JS, 'r', encoding='utf-8').read()
    for token in ('function isRunning()', 'streaming || serverBusy',
                  'function setServerBusy', 'function applyRunButtons',
                  'SILENCE_IDLE_PROBES', 'probeSilenceOnce', 'probeTaskTools',
                  '任务仍在服务端执行', '已结束本轮', '停止任务'):
        assert token in src, ('缺少流态真源要素', token)
    # T-0741 订正：停止可用性 = isRunning ∪ 本轮在途证据（controller/sessionId/临时键/停止在飞）。
    #   旧口径 stopBtn.disabled = !isRunning() 会让「刚发出去、/queue 还没回来」的 2 秒点不动。
    # T-0745 再订正：sessionId（bindSession 后永不清零）与 pendingTurnKey（发过一次永不清零）
    #   是长期绑定态，会让「正常结束一轮后」停止按钮仍永久可点。改用显式 turnActive 表示
    #   「本轮在飞」，它在所有终态统一清零——既保住 T-0741 的「停止可达」，又让按钮正常结束即灰。
    assert 'stopBtn.disabled = !(isRunning() || !!controller || turnActive || stopping);' in src, \
        '停止按钮没有覆盖本轮在途证据（T-0745 新口径：turnActive，不再用长期绑定态 sessionId）'
    assert '!!sessionId ||' not in src.split('stopBtn.disabled')[1].split(';')[0], \
        '停止按钮判据又把长期绑定态 sessionId 当成「在途证据」了（T-0745 残留复发）'
    # 发送按钮不许因流态/忙态禁用
    assert 'sendBtn.disabled = false;' in src, '发送按钮仍会被禁用'
    # 红线：静默阈值不许调大（30s 且只提示）
    assert 'var STREAM_WATCHDOG_MS = 30000;' in src, '静默阈值被改动（红线）'
    # 静默告警文案必须存在，且收口必须有"服务端连续确认空闲"这一证据
    assert '秒没有收到新输出' in src, '缺少静默告警文案'
    assert '次确认空闲' in src, '收口未引用连续空闲证据'
    html = open(INDEX_HTML, 'r', encoding='utf-8').read()
    assert 'id="stop-btn"' in html and 'id="send-btn"' in html, 'index.html 按钮锚点丢失'


# ---------------------------------------------------------------------
# 行为用例（共用桩；URL 分流 + 记录请求 URL）
# ---------------------------------------------------------------------

_CASES_JS = r'''
function sysRows() {
  const root = document.getElementById('messages');
  return root.children.filter(c => String(c.className).indexOf('sys') >= 0);
}
function errorRows() {
  return sysRows().filter(c => String(c.className).indexOf('error') >= 0);
}
function warnRows() {
  return sysRows().filter(c => String(c.className).indexOf('warn') >= 0);
}
function allText() { return sysRows().map(r => String(r.textContent)).join('\n'); }

// 记录真实请求 URL（harness 的 __lhRequests 只记 body）
function trackUrls() {
  global.__lhUrls = [];
  const base = global.fetch;
  global.fetch = function (url, opts) {
    global.__lhUrls.push(String(url));
    return base(url, opts);
  };
}
function urlCount(part) {
  return global.__lhUrls.filter(u => u.indexOf(part) >= 0).length;
}

function queueBusy(extra) {
  return { '忙': true, '深度': 1, '占用秒': 40,
    '执行': Object.assign({ '阶段': '工具', '步号': 6, '工具': 'bash', '心跳年龄秒': 2 }, extra || {}) };
}
function queueIdle() {
  return { '忙': false, '深度': 0, '占用秒': 0, '待办': [] };
}
function jsonResp(obj) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(obj) });
}

// 统一 fetcher：/queue、/api/task/tools、/api/task/stop、会话详情、chat(SSE)
function install(opts) {
  opts = opts || {};
  let stream = null;
  global.__lhSetFetcher(function (url, o) {
    const u = String(url);
    if (u.indexOf('/queue') >= 0) return jsonResp(opts.queue || queueIdle());
    if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': opts.tools || [] });
    if (u.indexOf('/api/task/stop') >= 0) return jsonResp({ ok: true });
    if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': opts.messages || [] });
    const body = o && o.body ? JSON.parse(o.body) : {};
    global.__lhRequests.push(body);
    if (opts.status === 202) {
      return Promise.resolve({ ok: true, status: 202, json: () => Promise.resolve({ '位置': 2, '会话': opts.session || '' }) });
    }
    stream = global.__lhMakeSseStream([]);
    return Promise.resolve({ ok: true, status: 200, body: stream.body });
  });
  return () => stream;
}

const CASES = {
  // a. 静默 + /queue 忙：连续多拍也不许收口
  async silentBusyStaysRunning() {
    trackUrls();
    const getStream = install({ queue: queueBusy(), messages: [] });
    T.selectSession('s1');
    await sleep(40);
    const p = T.sendMessage('第一轮');
    await sleep(20);
    if (T.state().streaming !== true) throw new Error('未进入 streaming');
    global.__lhAdvance(31000);
    T.checkStreamWatchdog();
    await sleep(40);
    // 再走 5 拍（每拍 5s）：服务端一直忙 → 一律不收口
    for (let i = 0; i < 5; i++) {
      global.__lhAdvance(5000);
      T.checkStreamWatchdog();
      await sleep(40);
    }
    const st = T.state();
    if (st.streaming !== true) throw new Error('静默时服务端仍忙，却被单方面结束本轮');
    if (st.serverBusy !== true) throw new Error('未把 /queue 忙并入 serverBusy');
    if (st.stopDisabled !== false) throw new Error('停止按钮被禁用（红线）');
    if (st.idleStreak !== 0) throw new Error('服务端忙时 idleStreak 不该累计: ' + st.idleStreak);
    if (errorRows().length) throw new Error('服务端未空闲却打了红字收口: ' + allText());
    if (warnRows().length === 0) throw new Error('未出黄色「可能仍在执行」提示');
    if (allText().indexOf('仍') < 0 && warnRows().map(r => r.textContent).join('').indexOf('执行') < 0) {
      throw new Error('黄提示未说明任务仍在执行');
    }
    if (urlCount('/queue') < 2) throw new Error('/queue 未被反复探测: ' + global.__lhUrls.join(','));
    getStream().push(global.__lhDONE);
    getStream().end();
    await p;
  },

  // b. 静默 + 连续 3 拍空闲：只收口一次，红字含「已结束本轮」
  async silentThreeIdleProbesFinalize() {
    trackUrls();
    install({ queue: queueIdle(), tools: [], messages: [] });
    T.selectSession('s1');
    await sleep(40);
    const getStream = install({ queue: queueIdle(), tools: [] });
    const p = T.sendMessage('第一轮');
    await sleep(20);
    global.__lhAdvance(31000);
    T.checkStreamWatchdog();      // 第 1 拍（首拍只告警 + 探一次）
    await sleep(40);
    if (T.state().streaming !== true) throw new Error('首拍就收口了（未等 3 拍）');
    T.probeSilenceOnce();          // 第 2 拍
    await sleep(40);
    if (T.state().streaming !== true) throw new Error('2 拍空闲就收口了');
    T.probeSilenceOnce();          // 第 3 拍 → 允许收口
    await sleep(40);
    const st = T.state();
    if (st.streaming !== false) throw new Error('3 拍空闲后仍未收口');
    if (st.serverBusy !== false) throw new Error('静默收口后 serverBusy 应归零（空闲证据已拿到）');
    // 收口后 isRunning 应为 false（red 结束后不再装忙）
    if (st.running !== false) throw new Error('收口后 isRunning 仍为 true');
    const red = errorRows().map(r => String(r.textContent)).join('\n');
    if (red.indexOf('已结束本轮') < 0) throw new Error('收口红字缺「已结束本轮」: ' + red);
    // 再拍也不许重复收口（stop 后 watchdog 已撤，且 streaming=false 早退）
    global.__lhAdvance(5000);
    T.checkStreamWatchdog();
    await sleep(20);
    if (errorRows().length !== 1) throw new Error('重复收口（红字 ' + errorRows().length + ' 条）');
    getStream().push(global.__lhDONE);
    getStream().end();
    await p;
  },

  // c. 202 排队：服务端忙 → 发送不禁用、停止可用且真的 POST /api/task/stop
  async queued202StopWorks() {
    trackUrls();
    install({ queue: queueBusy(), messages: [] });
    T.selectSession('s1');
    await sleep(40);
    if (T.state().sessionId !== 's1') throw new Error('会话未载入');
    // 换成 202 场景（同一 fetcher 内 queue 仍忙）
    install({ queue: queueBusy(), status: 202, session: 's1' });
    const p = T.sendMessage('排队一条');
    await sleep(40);
    const st = T.state();
    if (st.serverBusy !== true) throw new Error('202 未点亮 serverBusy');
    if (st.sendDisabled !== false) throw new Error('服务端忙时发送按钮被禁用');
    if (st.stopDisabled !== false) throw new Error('202 后停止按钮不可用');
    if (st.stopText !== '停止任务') throw new Error('停止文案未切「停止任务」: ' + st.stopText);
    if (st.runningBarHidden !== false) throw new Error('服务端忙时活动条未常显');
    const stop = document.getElementById('stop-btn');
    stop.click();
    await sleep(40);
    if (urlCount('/api/task/stop') < 1) throw new Error('点停止未 POST /api/task/stop: ' + global.__lhUrls.join(','));
    await p;
  },

  // d. 切会话/刷新载入时 /queue 忙 → 立刻 serverBusy、活动条常显、停止可用
  async refreshBusyLightsUp() {
    trackUrls();
    install({ queue: queueBusy(), messages: [] });
    T.selectSession('s2');
    await sleep(60);
    const st = T.state();
    if (st.serverBusy !== true) throw new Error('载入后 /queue 忙却未点亮 serverBusy');
    if (st.running !== true) throw new Error('isRunning 未随 /queue 忙点亮');
    if (st.stopDisabled !== false) throw new Error('载入后停止按钮不可用');
    if (st.runningBarHidden !== false) throw new Error('载入后活动条未常显');
    const stop = document.getElementById('stop-btn');
    stop.click();
    await sleep(40);
    if (urlCount('/api/task/stop') < 1) throw new Error('载入后点停止未打到 /api/task/stop');
  },

  // e. 断流（res.done 无 [DONE]）+ 服务端忙 → 提示仍在执行、保留 isRunning、不打收口红字
  async truncatedBusyKeepsRunning() {
    trackUrls();
    let stream = null;
    const getStream = install({ queue: queueBusy(), messages: [] });
    T.selectSession('s1');
    await sleep(40);
    const p = T.sendMessage('断流一条');
    await sleep(20);
    stream = getStream();
    stream.push(global.__lhSseFrame({ 'choices': [{ 'delta': { 'content': '半截' } }] }));
    await sleep(10);
    stream.end();   // 没有 [DONE]：readStream 读到 res.done → truncated
    await p;
    await sleep(40);
    const st = T.state();
    if (st.streaming !== false) throw new Error('断流后 streaming 应已收（finally）');
    if (st.serverBusy !== true) throw new Error('断流但服务端忙，未保留 isRunning');
    if (st.running !== true) throw new Error('断流后 isRunning 被误判为 false');
    if (st.stopDisabled !== false) throw new Error('断流后停止按钮被禁用');
    const txt = allText();
    if (txt.indexOf('任务仍在服务端执行') < 0) throw new Error('断流忙态缺「仍在服务端执行」提示: ' + txt);
    if (txt.indexOf('请重试。') >= 0) throw new Error('断流忙态误报「请重试」收口: ' + txt);
    if (urlCount('/queue') < 1) throw new Error('断流后未探 /queue');
  },

  // f. 断流 + 服务端真空闲 → 才允许收口（红字保留已接收内容）
  async truncatedIdleFinalizes() {
    trackUrls();
    install({ queue: queueIdle(), tools: [], messages: [] });
    T.selectSession('s1');
    await sleep(40);
    const getStream = install({ queue: queueIdle(), tools: [] });
    const p = T.sendMessage('断流一条');
    await sleep(20);
    const stream = getStream();
    stream.push(global.__lhSseFrame({ 'choices': [{ 'delta': { 'content': '半截' } }] }));
    await sleep(10);
    stream.end();
    await p;
    await sleep(40);
    const st = T.state();
    if (st.streaming !== false) throw new Error('空闲断流后未收口');
    if (st.running !== false) throw new Error('空闲断流后 isRunning 仍为 true');
    // T-0745 订正：断流且服务端空闲 = 本轮确实已无可停之物（streaming/serverBusy 均 false），
    //   停止按钮应回到禁用。旧口径靠 pendingTurnKey 残留让按钮仍可点，正是用户抱怨的
    //   「已结束还在可点/累加」的同源问题。T-0741 要保的「首轮停止可达」由
    //   test_a_首轮空sessionId停止仍送达 覆盖（turnActive 在飞时按钮可点，不受影响）。
    if (st.stopDisabled !== true) throw new Error('空闲断流收口后停止按钮仍可点（T-0745 残留）');
    if (allText().indexOf('连接中断') < 0) throw new Error('空闲断流未给可读提示');
  }
};
'''


def _run_case(tmp_path, case, app_src=None, tag='t0623'):
    return run_case(tmp_path, _CASES_JS, case, app_src=app_src, tag=tag)


def _ok(rc, out, err, case):
    assert rc == 0, ('行为用例失败', case, out[-800:], err[-800:])
    assert 'CASE_OK' in out, out


def test_a_静默但服务端忙_不许收口(tmp_path):
    _ok(*_run_case(tmp_path, 'silentBusyStaysRunning'), 'a')


def test_b_连续三拍空闲_只收口一次(tmp_path):
    _ok(*_run_case(tmp_path, 'silentThreeIdleProbesFinalize'), 'b')


def test_c_202排队_停止恒可用且真发停止(tmp_path):
    _ok(*_run_case(tmp_path, 'queued202StopWorks'), 'c')


def test_d_载入时服务端忙_立即点亮(tmp_path):
    _ok(*_run_case(tmp_path, 'refreshBusyLightsUp'), 'd')


def test_e_断流但服务端忙_保留本轮(tmp_path):
    _ok(*_run_case(tmp_path, 'truncatedBusyKeepsRunning'), 'e')


def test_f_断流且服务端空闲_正常收口(tmp_path):
    _ok(*_run_case(tmp_path, 'truncatedIdleFinalizes'), 'f')


# ---------------------------------------------------------------------
# 判据 6：反跑 —— serverBusy 恒 false（服务端忙也点不亮）→ 用例 d 立红
# ---------------------------------------------------------------------

def test_反跑_serverBusy恒false_acd全红(tmp_path):
    original = open(APP_JS, 'r', encoding='utf-8').read()
    assert original.count(BUSY_ANCHOR) == 1, ('反跑锚点丢失或多处', BUSY_ANCHOR)
    mutated = original.replace(BUSY_ANCHOR, 'serverBusy = false; /* T-0623 反跑 */', 1)
    # a/c/d 三条「服务端忙必须点亮」的用例，在忙态真源被钉死为 false 后必须全部立红
    for case in ('silentBusyStaysRunning', 'queued202StopWorks', 'refreshBusyLightsUp'):
        rc, out, err = _run_case(tmp_path, case, app_src=mutated, tag='t0623mut')
        assert rc != 0, ('反跑失败：serverBusy 恒 false 时 %s 仍通过（判据假绿）' % case,
                        out[-800:], err[-800:])
        assert ('CASE_FAIL ' + case) in (out + err), (case, out, err)
    assert open(APP_JS, 'r', encoding='utf-8').read() == original, 'webui/app.js 被反跑污染'
