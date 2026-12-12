# -*- coding: utf-8 -*-
"""T-0741：停止按不动 / 按了不停 —— 停止可达性回归。

判据：
  a) 首轮 sessionId===null 时点停止 → 必须发出 POST /api/task/stop（带临时轮次键），
     且「正在停止…」在途可见、结局有明确一行；反跑：把 `if (!sessionId) return` 加回去立红。
  b) streaming=false && serverBusy=false（刚发出去）时停止按钮也必须可点。
  c) 连点两次只发一次请求、不重复提示；停止在飞期间再点不报错。
  d) 三种结局各渲染一行（已停止 / 停止未生效+理由 / 停止请求失败）。
  e) 真服务首帧就带 {"种类":"会话","session_id":…}（在首个文本增量之前）。
  f) mock 持续吐 delta（≥20s）时 POST /api/task/stop → ≤2s 内 /queue 空闲，
     且 mock 侧已发出字节数停止增长（读流真的被打断，不是只等步骤边界）。

前端行为全部走 tests/webui_harness 的共用桩（真 app.js + 真 sendMessage/stopStreaming）；
服务端用例真起 examples/运行Web服务器.light，口径对齐 test_T0640_停止保留输出.py。
"""
import http.client
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import pytest

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SERVER_SCRIPT = os.path.join(ROOT, 'examples', '运行Web服务器.light')
SRC = os.path.join(ROOT, 'src', 'web服务器.light')
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
CTRL_SRC = os.path.join(ROOT, 'src', '任务控制.light')
INDEX_HTML = os.path.join(ROOT, 'webui', 'index.html')
STYLE_CSS = os.path.join(ROOT, 'webui', 'style.css')
PROXY_SRC = os.path.join(ROOT, 'src', '代理.light')
CLIENT_SRC = os.path.join(ROOT, 'src', '客户端.light')
TOKEN = 't0741-token'
BOOT_TIMEOUT = 180
STOP_GRACE = '1'   # 只压测试用的等待窗口；默认 5s 一字不改（红线）

# ---------------------------------------------------------------------------
# 静态契约（反跑锚点）
# ---------------------------------------------------------------------------

def test_静态_停止路径无sessionId早退():
    src = open(APP_JS, 'r', encoding='utf-8').read()
    assert 'if (!sessionId) { setServerBusy(false); return; }' not in src, \
        'T-0741 要删的那一行又回来了'
    assert src.count('正在停止') >= 1, '缺「正在停止」在途可见态'
    both = src + open(SRC, 'r', encoding='utf-8').read() + \
        open(CTRL_SRC, 'r', encoding='utf-8').read()
    assert both.count('临时轮次键') >= 2, '临时轮次键没有前后端贯通'
    ctrl = open(CTRL_SRC, 'r', encoding='utf-8').read()
    assert '解析控制键' in ctrl and '绑定运行别名' in ctrl, '服务端缺临时键到运行项的映射'
    assert 'def ' not in ctrl and 'Thread.stop' not in ctrl, '停止路径被改成硬杀线程（协作式红线）'
    proxy = open(PROXY_SRC, 'r', encoding='utf-8').read()
    client = open(CLIENT_SRC, 'r', encoding='utf-8').read()
    assert '是已请求停止(会话键)' in proxy, '代理读流回调没有接停止标志'
    assert '如果 继续读 == 假:\n            返回 假' in client, '客户端没有把取消传到 HTTP 读流'
    web = open(SRC, 'r', encoding='utf-8').read()
    assert '设 原值 为 取环境变量("LH_STOP_GRACE_SEC", "")' in web, '停止宽限入口丢失'
    body = web[web.index('段落 取停止宽限秒():'):web.index('设 SSE保活秒')]
    assert '返回 5' in body, '默认停止宽限被改动（红线）'
    # 卡面要求的自指锚点：本文件确实断言了 frames[0]
    assert open(os.path.abspath(__file__), 'r', encoding='utf-8').read().count('frames[0]') >= 1


# ---------------------------------------------------------------------------
# 前端 node 桩场景
# ---------------------------------------------------------------------------
_CASES_JS = r'''
function sysRows() {
  return document.getElementById('messages').children
    .filter(c => String(c.className).indexOf('sys') >= 0);
}
function sysText() { return sysRows().map(c => String(c.textContent)).join('\n'); }
function out() { return global.__lhOut || []; }
function resetRows() { document.getElementById('messages').children.length = 0; }
function jsonResp(obj) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(obj) });
}
function codec(url, o, opts) {
  const u = String(url);
  if (u.indexOf('/queue') >= 0) return jsonResp(opts.queue || { '忙': false, '深度': 0 });
  if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
  if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': [] });
  if (u.indexOf('/api/task/stop') >= 0) {
    (global.__lhStops = global.__lhStops || []).push(o && o.body ? JSON.parse(o.body) : {});
    if (opts.networkError) return Promise.reject(new Error('offline'));
    return jsonResp(opts.stopResp || { ok: true, '会话': 's-t0741' });
  }
  const body = o && o.body ? JSON.parse(o.body) : {};
  global.__lhRequests.push(body);
  const s = global.__lhMakeSseStream([]);
  global.__lhStream = s;
  return Promise.resolve({ ok: true, status: 200, body: s.body });
}
function install(opts) {
  opts = opts || {};
  global.__lhStops = [];
  global.__lhSetFetcher((u, o) => codec(u, o, opts));
}
function assert(cond, msg) { if (!cond) throw new Error(msg); }

const CASES = {
  // a. 首轮 sessionId=null：停止必须送达（带临时键）+ 在途可见 + 明确结局
  async firstTurnNullSessionStops() {
    install({});
    resetRows();
    const p = T.sendMessage('首轮马上后悔');
    await sleep(20);
    const key = T.state().pendingTurnKey;
    assert(T.state().sessionId === null, '场景前提不成立：sessionId 应先为 null');
    assert(!!key, '本轮没有生成临时轮次键');
    document.getElementById('stop-btn').click();
    // 同步即刻可见（此时 fetch 尚未 settle）
    assert(document.getElementById('stop-btn').textContent === '正在停止…',
      '停止按钮没有立刻显示「正在停止…」');
    assert(sysText().indexOf('正在停止') >= 0, '没有立刻渲染「正在停止…」系统行');
    await sleep(60);
    const stops = global.__lhStops;
    assert(stops.length === 1, '首轮停止没有发出 POST /api/task/stop: ' + JSON.stringify(stops));
    assert(stops[0]['临时轮次键'] === key, '停止请求没带本轮临时键: ' + JSON.stringify(stops[0]));
    assert(stops[0].session_id === '', '首轮停止应带空 session_id（靠临时键送达）');
    assert(sysText().indexOf('已停止') >= 0, '停止没有可见结局: ' + sysText());
    assert(T.state().stopping === false, '停止结束后 stopping 未复位');
    return;
  },

  // b. streaming=false && serverBusy=false（刚发出去）时按钮仍可点
  async stopEnabledBeforeQueuePoll() {
    install({});
    resetRows();
    T.sendMessage('刚发出去就停');
    await sleep(20);
    T.setStreaming(false);
    T.setServerBusy(false);
    await sleep(20);
    const st = T.state();
    assert(st.streaming === false && st.serverBusy === false,
      '场景前提不成立: ' + JSON.stringify(st));
    assert(st.stopDisabled === false, '刚发出去、忙态未知时停止按钮被禁用');
    assert(st.pendingTurnKey !== '', '临时键应在按钮可用期间存在');
  },

  // c. 连点两次：只发一次请求、不重复「正在停止…」、不报错
  async doubleClickIdempotent() {
    install({});
    resetRows();
    T.sendMessage('连点');
    await sleep(20);
    const b = document.getElementById('stop-btn');
    b.click(); b.click();
    assert(sysText().split('正在停止').length - 1 === 1, '连点重复渲染「正在停止…」');
    await sleep(60);
    assert(global.__lhStops.length === 1, '连点发出多次 stop: ' + global.__lhStops.length);
    assert(T.state().stopping === false, '连点后 stopping 卡住');
  },

  // d-1. 已停止
  async outcomeStopped() {
    install({});
    resetRows();
    T.sendMessage('结局-已停');
    await sleep(20);
    document.getElementById('stop-btn').click();
    await sleep(60);
    assert(sysText().indexOf('已停止') >= 0, '缺「已停止」结局: ' + sysText());
  },

  // d-2. 未生效 + 理由
  async outcomeRejected() {
    install({ stopResp: { ok: false, '理由': '会话不在运行中' } });
    resetRows();
    T.sendMessage('结局-未生效');
    await sleep(20);
    document.getElementById('stop-btn').click();
    await sleep(60);
    const t = sysText();
    assert(t.indexOf('停止未生效：会话不在运行中') >= 0, '缺「停止未生效+理由」: ' + t);
  },

  // d-3. 请求失败（网络错误）
  async outcomeNetworkError() {
    install({ networkError: true });
    resetRows();
    T.sendMessage('结局-网络错');
    await sleep(20);
    document.getElementById('stop-btn').click();
    await sleep(60);
    const t = sysText();
    assert(t.indexOf('停止请求失败（网络错误）') >= 0, '缺「停止请求失败」结局: ' + t);
  },

  // T-0745-a. 正常结束一轮后：turnActive 清零、停止按钮回到禁用（残留判据已去除）
  async stopDisabledAfterNormalTurnEnds() {
    install({});
    resetRows();
    T.sendMessage('正常跑完这一轮');
    await sleep(20);
    assert(T.state().turnActive === true, '本轮在飞时 turnActive 应为 true');
    assert(T.state().stopDisabled === false, '本轮在飞时停止按钮应可点');
    // mock 流收尾：推 [DONE] 并 end()，让 readStream 走 finalizeTurn（桩不会自动结束流）
    global.__lhStream.push(global.__lhSseFrame({ choices: [{ index: 0, delta: {}, finish_reason: 'stop' }] }));
    global.__lhStream.push('data: [DONE]\n\n');
    global.__lhStream.end();
    // 让服务端也回到空闲（否则 serverBusy=true 时停止按钮按设计仍可点——那是对的）
    global.__lhQueue = { '忙': false, '深度': 0 };
    // 流 + 服务端都收尾 → turnActive 清零、serverBusy 解除 → 按钮回灰；轮询等翻 false
    let ok = false;
    for (let i = 0; i < 150 && !ok; i++) { await sleep(20); ok = T.state().turnActive === false; }
    const st = T.state();
    assert(st.turnActive === false, '正常结束后 turnActive 未清零: ' + JSON.stringify(st));
    assert(st.stopping === false, '正常结束后 stopping 未复位');
    // 轮询等 serverBusy 解除后按钮回灰（排队轮询拿一次空闲快照即 setServerBusy(false)）
    let gray = false;
    for (let i = 0; i < 150 && !gray; i++) { await sleep(20); gray = T.state().stopDisabled === true; }
    assert(T.state().stopDisabled === true,
      '正常结束一轮后停止按钮仍可点（T-0745 残留判据复发）: ' + JSON.stringify(T.state()));
  },

  // T-0745-b. 反跑：把长期绑定态 sessionId 塞回判据 → 正常结束后按钮仍可点，立红
  async stopDisabledResidueRegression() {
    install({});
    resetRows();
    T.sendMessage('反跑-结束仍可点');
    await sleep(20);
    global.__lhStream.push('data: [DONE]\n\n');
    global.__lhStream.end();
    global.__lhQueue = { '忙': false, '深度': 0 };
    let finished = false;
    for (let i = 0; i < 150 && !finished; i++) { await sleep(20); finished = T.state().turnActive === false; }
    let gray = false;
    for (let i = 0; i < 150 && !gray; i++) { await sleep(20); gray = T.state().stopDisabled === true; }
    // 正常实现下按钮必须已灰；若有人把 sessionId 残留判据加回，这里会看到可点
    assert(T.state().stopDisabled === true,
      '反跑失败：正常结束后停止按钮仍可点，说明残留判据复发');
  },

  // T-0746-2：终态行的「已等」冻结，不再随轮询累加；等待中的行照常实时
  async dockDoneRowTimerFrozen() {
    install({});
    resetRows();
    const item = (n, 状态, 已等) => ({ '编号': n, '文本': '插入任务 ' + n, '目标': 'next-turn',
      '目标文案': '下一轮', '状态': 状态, '状态文案': 状态, '已等秒': 已等, '可转移': false, '理由': '' });
    // 终态行：未生效（已执行的会被 T-0811 直接出队，只有未生效还留在等待区）
    T.renderDock({ '会话': 's-t0746', '忙': false, '项': [item(1, '未生效', 803)] });
    await sleep(20);
    let li = document.getElementById('dock-list').children[0];
    assert(String(li.dataset.已等冻结秒) === '803', '终态行首次渲染应冻结已等: ' + li.dataset.已等冻结秒);
    let txt = () => { let s = String(li.textContent || ''); (li.children || []).forEach(c => { s += ' ' + String(c.textContent); }); return s; };
    assert(txt().indexOf('已等 803s') >= 0, '终态行应显示冻结值 803s: ' + txt());
    // 模拟服务端已等继续涨（轮询多次），终态行应停在 803
    for (let i = 0; i < 3; i++) {
      T.renderDock({ '会话': 's-t0746', '忙': false, '项': [item(1, '未生效', 803 + (i + 1) * 30)] });
      await sleep(10);
    }
    assert(txt().indexOf('已等 803s') >= 0, '终态行已等仍在累加（应冻结 803）: ' + txt());
    // 等待中的行仍实时刷新
    T.renderDock({ '会话': 's-t0746', '忙': true, '项': [item(2, '等待中', 5)] });
    await sleep(20);
    li = document.getElementById('dock-list').children[0];
    txt = () => { let s = String(li.textContent || ''); (li.children || []).forEach(c => { s += ' ' + String(c.textContent); }); return s; };
    assert(li.dataset.已等冻结秒 == null, '等待中行不该冻结: ' + li.dataset.已等冻结秒);
    assert(txt().indexOf('已等 5s') >= 0, '等待中行应显示实时已等: ' + txt());
    T.renderDock({ '会话': 's-t0746', '忙': true, '项': [item(2, '等待中', 42)] });
    await sleep(20);
    li = document.getElementById('dock-list').children[0];
    txt = () => { let s = String(li.textContent || ''); (li.children || []).forEach(c => { s += ' ' + String(c.textContent); }); return s; };
    assert(txt().indexOf('已等 42s') >= 0, '等待中行已等应随轮询更新: ' + txt());
  },

  // T-0746-3：多条已完成默认折叠，可点开；单条完成不折叠
  async dockManyDoneCollapsedByDefault() {
    install({});
    resetRows();
    const item = (n, 状态, 已等) => ({ '编号': n, '文本': '插入任务 ' + n, '目标': 'next-turn',
      '目标文案': '下一轮', '状态': 状态, '状态文案': 状态, '已等秒': 已等, '可转移': false, '理由': '' });
    const doneHead = () => document.getElementById('dock-done-head');
    const rowText = li => { let s = String(li.textContent || ''); (li.children || []).forEach(c => { s += ' ' + String(c.textContent); }); return s; };
    // 单条未生效：不折叠，直接显示
    T.renderDock({ '会话': 's-t0746', '忙': false, '项': [item(1, '未生效', 12)] });
    await sleep(20);
    assert(doneHead().hidden === true, '单条未生效不该画折叠头');
    assert(document.getElementById('dock-list').hidden === false, '单条未生效该直接显示');
    // 3 条未生效：默认折叠 + 折叠头「未生效 3 条」
    T.renderDock({ '会话': 's-t0746', '忙': false,
      '项': [item(1, '未生效', 12), item(2, '未生效', 34), item(3, '未生效', 56)] });
    await sleep(20);
    const doneState = T.dockState();
    assert(doneHead().hidden === false, '多条完成该出现折叠头');
    assert(doneState.dockDoneHeadText.indexOf('未生效 3 条') >= 0, '折叠头没写清条数: ' + doneState.dockDoneHeadText);
    assert(doneState.dockDoneHeadExpanded === 'false', '默认应收起（aria-expanded=false）');
    let vis = () => Array.from(document.getElementById('dock-list').children)
      .filter(li => li.className.indexOf('dock-item') >= 0 && li.hidden === false);
    assert(vis().length === 0, '多条完成默认应折叠终态行: ' + vis().length);
    // 展开
    T.toggleDockDone();
    await sleep(20);
    assert(T.dockState().dockDoneHeadExpanded === 'true', '展开后 aria-expanded 应为 true');
    assert(vis().length === 3, '展开后应显示 3 条终态行: ' + vis().length);
    // 再收起
    T.toggleDockDone();
    await sleep(20);
    assert(vis().length === 0, '再点应收起终态行: ' + vis().length);
    // 待办行不受终态折叠影响：1 待办 + 2 未生效 → 待办始终显示
    T.renderDock({ '会话': 's-t0746', '忙': true,
      '项': [item(9, '等待中', 3), item(1, '未生效', 12), item(2, '未生效', 34)] });
    await sleep(20);
    const lis = Array.from(document.getElementById('dock-list').children)
      .filter(li => li.className.indexOf('dock-item') >= 0);
    assert(lis[0].hidden === false, '待办行不该被终态折叠藏掉');
    assert(lis[1].hidden === true && lis[2].hidden === true, '终态行应默认折叠');
  }
};
'''


def _run(tmp_path, case, app_src=None, tag='t0741'):
    return run_case(tmp_path, _CASES_JS, case, app_src=app_src, tag=tag)


def _ok(tmp_path, case):
    rc, out, err = _run(tmp_path, case)
    assert rc == 0, (case, out[-900:], err[-900:])
    assert 'CASE_OK' in out, (case, out, err)


def test_a_首轮空sessionId停止仍送达(tmp_path):
    _ok(tmp_path, 'firstTurnNullSessionStops')

def test_a_反跑_加回sessionId早退立红(tmp_path):
    original = open(APP_JS, 'r', encoding='utf-8').read()
    anchor = '    if (idHint) stopReconcileId = idHint;'
    assert original.count(anchor) == 1, '反跑锚点丢失'
    bad = original.replace(anchor, anchor + '\n    if (!sessionId) { setServerBusy(false); return; }  // T-0741 反跑', 1)
    rc, out, err = _run(tmp_path, 'firstTurnNullSessionStops', app_src=bad, tag='t0741mut')
    assert rc != 0, ('反跑失败：加回 sessionId 早退后首轮停止仍通过', out[-600:], err[-600:])


def test_b_刚发出去停止按钮可用(tmp_path):
    _ok(tmp_path, 'stopEnabledBeforeQueuePoll')


def test_c_连点幂等(tmp_path):
    _ok(tmp_path, 'doubleClickIdempotent')


def test_d_三种结局各一行(tmp_path):
    for case in ('outcomeStopped', 'outcomeRejected', 'outcomeNetworkError'):
        _ok(tmp_path, case)


# ---------------------------------------------------------------------------
# 真服务 E2E：首帧绑定 + 读流中途打断
# ---------------------------------------------------------------------------
def _env(extra=None):
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE',
                        'HARNESS_WEB_TOKEN', 'HARNESS_ENDPOINT', 'HARNESS_API_KEY',
                        'HARNESS_MODEL', 'HARNESS_MODEL_CONTEXT_WINDOW',
                        'HARNESS_MAX_STEPS', 'HARNESS_QUEUE_TIMEOUT', 'LH_STOP_GRACE_SEC')}
    here = ROOT
    for _ in range(6):
        here = os.path.dirname(here)
        if not here or here == os.path.dirname(here):
            break
        for key, repo in (('LIGHTPLUGIN', 'lightplugin'), ('LIGHT_MERGE', 'light-merge')):
            cand = os.path.join(here, repo)
            if os.path.isdir(cand) and key not in env:
                env[key] = cand
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra:
        env.update(extra)
    return env


_MOCK = r'''
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

COUNT = os.environ.get("T0741_COUNT", "")
CLOSED = os.environ.get("T0741_CLOSED", "")


def 记(msg):
    for path in (COUNT, CLOSED):
        if path:
            try:
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(msg + "\n")
            except OSError:
                pass


def 帧(内容=None, 结束=None, 角色=None):
    d = {}
    if 角色:
        d["role"] = 角色
    if 内容 is not None:
        d["content"] = 内容
    return {"choices": [{"index": 0, "delta": d, "finish_reason": 结束}]}


class 处理器(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        user = ""
        for m in reversed(body.get("messages") or []):
            if m.get("role") == "user":
                c = m.get("content")
                user = c if isinstance(c, str) else "".join(
                    b.get("text", "") for b in c if isinstance(b, dict))
                break
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.end_headers()

        def emit(d):
            self.wfile.write(("data: " + json.dumps(d, ensure_ascii=False) + "\n\n").encode("utf-8"))
            self.wfile.flush()

        emit(帧("", None, "assistant"))
        if "T0741慢" in user:
            # 24s 持续 delta：停止若只等步骤边界，这条流绝不会提前断开
            for i in range(60):
                time.sleep(0.4)
                try:
                    emit(帧("块%02d " % i))
                    记("BYTE %d" % i)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    记("CLOSED")
                    return
            try:
                emit(帧(None, "stop"))
            except OSError:
                记("CLOSED")
        else:
            time.sleep(0.1)
            emit(帧("正常完成 T0741"))
        try:
            emit(帧(None, "stop"))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except OSError:
            记("CLOSED")


服务 = ThreadingHTTPServer(("127.0.0.1", 0), 处理器)
print(服务.server_address[1], flush=True)
服务.serve_forever()
'''


class _Mock:
    def __init__(self, work):
        self.work = work
        self.script = work / 'mockllm.py'
        self.script.write_text(_MOCK, encoding='utf-8')
        self.count = work / 'count.log'
        self.closed = work / 'closed.log'
        env = dict(os.environ)
        env['T0741_COUNT'] = str(self.count)
        env['T0741_CLOSED'] = str(self.closed)
        self.proc = subprocess.Popen([sys.executable, '-u', str(self.script)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding='utf-8', cwd=str(work), env=env)
        line = self.proc.stdout.readline()
        if not line or not line.strip().isdigit():
            raise RuntimeError('mock 起不来：' + (self.proc.stderr.read() or '')[-500:])
        self.port = int(line.strip())

    @property
    def endpoint(self):
        return 'http://127.0.0.1:%d/chat/completions' % self.port

    def bytes_sent(self):
        if not self.count.exists():
            return 0
        return sum(1 for line in self.count.read_text(encoding='utf-8', errors='replace').splitlines()
                   if line.startswith('BYTE '))

    def was_closed(self):
        if not self.closed.exists():
            return False
        return 'CLOSED' in self.closed.read_text(encoding='utf-8', errors='replace')

    def stop(self):
        try:
            self.proc.kill()
            self.proc.wait(timeout=10)
        except Exception:
            pass


class _Server:
    def __init__(self, work, llm):
        self.work = work
        self.port_file = work / 'port.txt'
        self.log_path = work / 'server.log'
        env = _env({
            'HARNESS_WEB_TOKEN': TOKEN, 'HARNESS_WEB_NO_OPEN': '1',
            'HARNESS_PORT_FILE': str(self.port_file), 'HARNESS_HOME': str(work),
            'HARNESS_WEB_LIFETIME': '900', 'HARNESS_WEB_MOCK': '0',
            'HARNESS_ENDPOINT': llm.endpoint, 'HARNESS_API_KEY': 'mock-key',
            'HARNESS_MODEL': 'mock', 'LH_STOP_GRACE_SEC': STOP_GRACE,
        })
        self._log = open(self.log_path, 'w', encoding='utf-8')
        self.proc = subprocess.Popen([sys.executable, RUNNER, SERVER_SCRIPT],
                                     stdout=self._log, stderr=subprocess.STDOUT,
                                     text=True, encoding='utf-8', cwd=str(work), env=env)
        self.port = self._port()

    def _port(self):
        end = time.time() + BOOT_TIMEOUT
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError('服务提前退出：' + self.log()[-1500:])
            try:
                raw = self.port_file.read_text(encoding='utf-8').strip()
            except OSError:
                raw = ''
            if raw:
                try:
                    with socket.create_connection(('127.0.0.1', int(raw)), timeout=1):
                        return int(raw)
                except OSError:
                    pass
            time.sleep(0.2)
        raise RuntimeError('服务 180s 未起：' + self.log()[-1500:])

    def log(self):
        try:
            self._log.flush()
            return self.log_path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            return ''

    def _req(self, path, method='GET', body=None, timeout=180):
        hs = {'X-Auth-Token': TOKEN}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
            hs['Content-Type'] = 'application/json; charset=utf-8'
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path),
                                     data=data, method=method, headers=hs)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8', 'replace')

    def get(self, path):
        return self._req(path)

    def post(self, path, body):
        return self._req(path, 'POST', body)

    def new_session(self, title='T0741'):
        st, body = self.post('/api/sessions', {'标题': title})
        assert st == 200, (st, body[:300])
        return json.loads(body)['id']

    def open_stream(self, sid, text, temp_key='', frames_out=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=120)
        payload = {'messages': [{'role': 'user', 'content': text}],
                   'stream': True, 'session_id': sid}
        if temp_key:
            payload['临时轮次键'] = temp_key
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        conn.request('POST', '/v1/chat/completions', body=body,
                     headers={'Content-Type': 'application/json', 'X-Auth-Token': TOKEN})
        resp = conn.getresponse()
        sink = []

        def run():
            try:
                while True:
                    line = resp.readline()
                    if not line:
                        break
                    s = line.decode('utf-8', 'replace').strip()
                    if not s.startswith('data: '):
                        continue
                    payload_s = s[6:].strip()
                    if payload_s == '[DONE]':
                        break
                    try:
                        obj = json.loads(payload_s)
                    except Exception:
                        continue
                    if frames_out is not None:
                        frames_out.append(obj)
                    for ch in (obj.get('choices') or []):
                        piece = (ch.get('delta') or {}).get('content')
                        if piece:
                            sink.append(piece)
            except Exception as e:  # pragma: no cover - 给断言看
                sink.append('__ERR__' + str(e))

        t = threading.Thread(target=run, daemon=True)
        t.start()
        return conn, resp, t, sink

    def stop(self):
        try:
            self.proc.kill()
            self.proc.wait(timeout=15)
        except Exception:
            pass
        try:
            self._log.close()
        except Exception:
            pass


@pytest.fixture(scope='module')
def work():
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0741'))
    try:
        yield p
    finally:
        if os.environ.get('T0741_KEEP'):
            print('KEEP:', p)
        else:
            shutil.rmtree(p, ignore_errors=True)


@pytest.fixture(scope='module')
def llm(work):
    m = _Mock(work)
    try:
        yield m
    finally:
        m.stop()


@pytest.fixture(scope='module')
def srv(work, llm):
    s = _Server(work, llm)
    try:
        yield s
    finally:
        s.stop()


def _queue(srv, sid):
    st, body = srv.get('/api/sessions/%s/queue' % sid)
    if st != 200:
        return {}
    try:
        return json.loads(body)
    except Exception:
        return {}


def _wait_until(fn, timeout, step=0.1):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = fn()
        if last:
            return last
        time.sleep(step)
    return last


@pytest.mark.timeout(300)
def test_e_会话帧是首帧(srv):
    sid = srv.new_session('T0741-e')
    frames = []
    conn, resp, reader, sink = srv.open_stream(sid, 'T0741正常-e', frames_out=frames)
    try:
        assert _wait_until(lambda: len(frames) >= 3, timeout=30), \
            ('没有收到足够的数据帧', frames[:3], srv.log()[-1000:])
        # frames[0] 必须是会话绑定帧，且早于任何文本增量
        assert frames[0].get('种类') == '会话', ('首帧不是会话帧: %s' % frames[:3])
        assert frames[0].get('session_id'), ('首帧 session_id 为空: %s' % frames[0])
        def 有正文(f):
            ch = (f.get('choices') or [{}])[0]
            return bool((ch.get('delta') or {}).get('content'))
        first_text = next((i for i, f in enumerate(frames) if 有正文(f)), -1)
        assert first_text > 0, ('文本增量先于会话帧', frames[:3], sink[:5])
    finally:
        reader.join(timeout=10)
        try:
            conn.close()
        except Exception:
            pass


@pytest.mark.timeout(300)
def test_f_持续吐流时停止打断上游读(srv, llm):
    sid = srv.new_session('T0741-f')
    conn, resp, reader, sink = srv.open_stream(sid, 'T0741慢-f-持续吐字')
    assert _wait_until(lambda: _queue(srv, sid).get('忙') is True, timeout=30), \
        ('首轮没跑起来', _queue(srv, sid), srv.log()[-800:])
    assert _wait_until(lambda: len(sink) >= 3, timeout=30), ('正文没到达', sink[:5], srv.log()[-1000:])
    before = llm.bytes_sent()
    t0 = time.time()
    st, sb = srv.post('/api/task/stop', {'session_id': sid})
    elapsed = time.time() - t0
    assert st == 200 and json.loads(sb).get('ok') is True, (st, sb[:300])
    assert elapsed <= 2.0, ('停止请求自己在宽限里卡住：%.2fs' % elapsed)
    assert _wait_until(lambda: _queue(srv, sid).get('忙') is not True, timeout=2.0), \
        ('2s 内 /queue 没空闲', _queue(srv, sid), srv.log()[-1200:])
    # 再等 1s：mock 侧字节数必须停止增长（读流真的断了，不是等步骤边界）
    time.sleep(1.0)
    after = llm.bytes_sent()
    assert after - before <= 2, \
        ('停止后上游仍在吐字（读流没被打断）: before=%d after=%d closed=%s' %
         (before, after, llm.was_closed()))
    assert llm.was_closed() or after == before, '上游连接未观察到关闭，且字节仍在增长'
    reader.join(timeout=10)
    assert not reader.is_alive(), '客户端读线程仍卡在上游流'
    try:
        conn.close()
    except Exception:
        pass


@pytest.mark.timeout(300)
def test_f2_临时轮次键可停首轮(llm, srv):
    """首轮空 session_id（前端口径）也必须用临时键停掉真服务上的那一轮。"""
    key = 't-0741-static-key'
    conn, resp, reader, sink = srv.open_stream('', 'T0741慢-f2-临时键', temp_key=key)
    assert _wait_until(lambda: len(sink) >= 3, timeout=30), ('正文没到达', sink[:5])
    st, sb = srv.post('/api/task/stop', {'session_id': '', '临时轮次键': key})
    assert st == 200, (st, sb[:300])
    j = json.loads(sb)
    assert j.get('ok') is True, (sb[:400], srv.log()[-1000:])
    assert j.get('会话'), '服务端应在停止回执里给出解析后的真实会话 id'
    assert _wait_until(lambda: not reader.is_alive(), timeout=5), '临时键停止后读线程仍卡住'
    try:
        conn.close()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# T-0745：正常结束一轮后停止按钮必须回到禁用（sessionId/pendingTurnKey 残留判据已去除）
# ---------------------------------------------------------------------------
def test_g_正常结束一轮后停止按钮回灰(tmp_path):
    _ok(tmp_path, 'stopDisabledAfterNormalTurnEnds')


def test_h_反跑_残留判据复发立红(tmp_path):
    _ok(tmp_path, 'stopDisabledResidueRegression')


# ---------------------------------------------------------------------------
# T-0746：插入 prompt 三问题（按钮进 prompt 行 / 终态计时冻结 / 多条已完成收起）
#   合并去冲突：两分支都新增了行为用例，统一重命名为 test_i/test_j，静态检查为 test_k。
# ---------------------------------------------------------------------------
@pytest.mark.timeout(120)
def test_i_终态行已等计时冻结(tmp_path):
    """终态行（已执行/未生效/完成/失败）的「已等」停止累加；等待中的行仍实时。"""
    _ok(tmp_path, 'dockDoneRowTimerFrozen')


@pytest.mark.timeout(120)
def test_j_多条已完成默认折叠可展开(tmp_path):
    """≥2 条已完成默认折叠 + 折叠头计数，可展开/再收起；待办行不受影响。"""
    _ok(tmp_path, 'dockManyDoneCollapsedByDefault')


def test_k_静态_停止入口进prompt行_终态折叠头存在():
    """① #running-bar 仍在 prompt 同一行（.composer-row 内），T-0811 起为空锚点；
       ② 终态折叠头 #dock-done-head 存在且可键盘可达（只剩未生效项）。"""
    html = open(INDEX_HTML, 'r', encoding='utf-8').read()
    app = open(APP_JS, 'r', encoding='utf-8').read()
    css = open(STYLE_CSS, 'r', encoding='utf-8').read()
    # composer-row 块内包含 running-bar（锚点留在 prompt 同一行）
    row_start = html.index('class="composer-row"')
    row_block = html[row_start:row_start + 900]
    assert 'id="running-bar"' in row_block, '运行中任务条锚点没留在 prompt 同一行（.composer-row 内）'
    assert 'id="steer-btn"' not in row_block and 'id="task-stop-btn"' not in row_block, \
        'T-0811 起 prompt 行不许再有「插入」「停止任务」按钮'
    # 终态折叠头：静态存在 + aria 可达 + JS 驱动
    assert 'id="dock-done-head"' in html, '缺终态折叠头 #dock-done-head'
    assert 'aria-expanded="false"' in html, '折叠头缺 aria-expanded（键盘可达）'
    assert 'dockDoneExpanded' in app and '未生效 ' in app, 'JS 缺终态折叠逻辑'
    assert 'toggleDockDone' in app, 'JS 缺折叠开关测试钩子'
    # 终态计时冻结逻辑
    assert '已等冻结秒' in app, 'JS 缺终态行「已等」冻结'
    # running-bar 在 composer-row 内联：去盒子样式
    assert '.composer-row .running-bar' in css, 'CSS 缺 running-bar 内联到 prompt 行的样式'


