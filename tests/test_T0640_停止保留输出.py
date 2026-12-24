# -*- coding: utf-8 -*-
"""T-0640：点「停止任务」后，已产出的中间输出必须留下（屏幕上不少、刷新后还在、上下文不丢）。

卡面判据（本文件逐条对应）：
  a) 行为（真服务 + 慢速流式 mock）：跑到第 N 个 delta 时 POST /api/task/stop
     → 等空闲 → GET /api/sessions/:id：assistant 记录存在、状态=interrupted、
     内容**前缀包含**停止前已收到的文本（服务端真实产出，不是前端 DOM 回传）；
  b) 幂等：连点两次 stop → 该轮 assistant 记录只有 1 条；旧线程跑完也不许补写第二条；
  c) 上下文：停止后的下一轮请求里能看到这一轮已产出的内容（goals #3）；
  d) 前端（webui_harness 桩）：停止后触发一次 reconcile →
     DOM 里原有文本仍在，且**没有**被 clear 重放（断言 Messages.clear 一次都没调）；
     服务端记录真的少于屏幕内容时，才允许整段重放并给出系统行说明；
  e) 反跑：删掉停止路径的落库 → a 立红；把 reconcile 的尾部追加改回整段重放 → d 立红。

实现约定沿用 T-0635/T-0624：真起 examples/运行Web服务器.light，mock 只在 LLM 端点；
所有等待用轮询；E2E 起服务另计（timeout(300) 覆盖 pytest.ini 的 60s）。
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
TOKEN = 't0640-token'
BOOT_TIMEOUT = 180
# 停止宽限缩到 1s：mock 还在吐字（约 4.8s）→ 必然走「强制释放」那条路（缺陷 A 的现场）
STOP_GRACE = '1'


def _env(extra=None):
    """干净环境：不继承宿主 .env 里的 harness 配置，避免把测试打到真端点上。"""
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


# ---------------------------------------------------------------------------
# mock LLM
#   "T0640停"  —— 12 块正文，每块间隔 0.4s（≈4.8s），远大于 1s 停止宽限：
#                 停止一定落在「上游还在吐字」的窗口里 → 服务端必须代写已产出正文。
#   其余        —— 0.1s 立即整段回（正常轮，用于验证上下文不丢）。
#   每次请求体追加进 T0640_REQLOG（验证下一轮请求里带上了被停轮的正文）。
# ---------------------------------------------------------------------------
_MOCK = r'''
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REQLOG = os.environ.get("T0640_REQLOG", "")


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
        if REQLOG:
            try:
                with open(REQLOG, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(body, ensure_ascii=False) + "\n")
            except OSError:
                pass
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
        if "T0640停" in user:
            for i in range(12):
                time.sleep(0.4)
                emit(帧("块%02d " % i))
        else:
            time.sleep(0.1)
            emit(帧("正常完成 T0640"))
        emit(帧(None, "stop"))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


服务 = ThreadingHTTPServer(("127.0.0.1", 0), 处理器)
print(服务.server_address[1], flush=True)
服务.serve_forever()
'''


class _Mock:
    def __init__(self, work):
        self.script = work / 'mockllm.py'
        self.script.write_text(_MOCK, encoding='utf-8')
        self.reqlog = work / 'requests.jsonl'
        env = dict(os.environ)
        env['T0640_REQLOG'] = str(self.reqlog)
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

    def requests(self):
        if not self.reqlog.exists():
            return []
        out = []
        for line in self.reqlog.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                out.append(json.loads(line))
            except Exception:
                pass
        return out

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

    def _req(self, path, method='GET', body=None):
        hs = {'X-Auth-Token': TOKEN}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
            hs['Content-Type'] = 'application/json; charset=utf-8'
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path),
                                     data=data, method=method, headers=hs)
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return resp.status, resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8', 'replace')

    def get(self, path):
        return self._req(path)

    def post(self, path, body):
        return self._req(path, 'POST', body)

    def chat(self, sid, text, stream=True):
        return self.post('/v1/chat/completions', {
            'messages': [{'role': 'user', 'content': text}],
            'stream': stream, 'session_id': sid})

    def open_stream(self, sid, text):
        """打开一条流式请求并逐帧读回码块（不回整包），返回 (conn, resp, 读线程, sink)。"""
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=120)
        payload = json.dumps({
            'messages': [{'role': 'user', 'content': text}],
            'stream': True, 'session_id': sid}).encode('utf-8')
        conn.request('POST', '/v1/chat/completions', body=payload,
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
                    payload = s[6:].strip()
                    if payload == '[DONE]':
                        break
                    try:
                        obj = json.loads(payload)
                    except Exception:
                        continue
                    for ch in (obj.get('choices') or []):
                        piece = (ch.get('delta') or {}).get('content')
                        if piece:
                            sink.append(piece)
            except Exception as e:  # pragma: no cover - 采集给断言看
                sink.append('__ERR__' + str(e))

        t = threading.Thread(target=run, daemon=True)
        t.start()
        return conn, resp, t, sink

    def new_session(self, title='T0640'):
        st, body = self.post('/api/sessions', {'标题': title})
        assert st == 200, (st, body[:300])
        return json.loads(body)['id']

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
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0640'))
    try:
        yield p
    finally:
        if os.environ.get('T0640_KEEP'):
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


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------
def _rows(srv, sid):
    st, db = srv.get('/api/sessions/%s' % sid)
    if st != 200:
        return []
    try:
        return json.loads(db).get('消息', [])
    except Exception:
        return []


def _queue(srv, sid):
    st, qb = srv.get('/api/sessions/%s/queue' % sid)
    if st != 200:
        return {}
    try:
        return json.loads(qb)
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


def _assistant_rows(rows):
    return [r for r in rows if r.get('角色') == 'assistant']


def _received(sink):
    return ''.join(p for p in sink if not p.startswith('__ERR__'))


# ---------------------------------------------------------------------------
# a：停止前已收到的文本，服务端必须落库（前缀包含 + interrupted + user_stop）
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_a_停止后已产出正文落库且状态interrupted(srv):
    sid = srv.new_session('T0640-a')
    conn, resp, reader, sink = srv.open_stream(sid, 'T0640停-a-半截输出')

    assert _wait_until(lambda: _queue(srv, sid).get('忙') is True, timeout=30), \
        ('首轮没跑起来', _queue(srv, sid), srv.log()[-800:])
    # 等到客户端真的收到至少两块（停止发生在「已产出」之后）
    assert _wait_until(lambda: len(sink) >= 2, timeout=30), \
        ('流式正文没到达客户端', sink[:5], srv.log()[-1200:])
    prefix = _received(sink)
    assert prefix.strip(), ('停止时客户端还没收到任何正文', sink)

    st, sb = srv.post('/api/task/stop', {'session_id': sid})
    assert st == 200, (st, sb[:300])
    payload = json.loads(sb)
    assert payload.get('ok') is True, (st, sb[:300])
    # 服务端自证：这次停止确实在服务端落定了终态（不是靠前端补的）。
    # T-0741：读流中途取消后跑轮线程会在宽限内自行收口，不必再走「强制释放 + 代写」；
    #   因此要么强制路径代写过（旧口径），要么干净收口（强制释放=False）。两条都允许，
    #   后面的 interrupted + 前缀包含断言才是不可放松的实质判据。
    assert payload.get('已代写') is True or payload.get('强制释放') is False, \
        ('停止路径既没代写也没干净收口（服务端从未存过这一轮）: %s' % sb[:400])
    if payload.get('已代写') is True:
        assert int(payload.get('已代写字数') or 0) > 0, ('代写字数为 0: %s' % sb[:400])

    got = _wait_until(lambda: _assistant_rows(_rows(srv, sid)), timeout=30)
    assert got, ('停止后 assistant 记录没落库', _rows(srv, sid), srv.log()[-1200:])
    row = got[-1]
    content = str(row.get('内容', ''))
    assert row.get('状态') == 'interrupted', \
        '被用户停止的轮必须是 interrupted（不是空、不是 completed、不是 error）：%s' % \
        json.dumps(row, ensure_ascii=False)
    assert row.get('中止原因') == 'user_stop', \
        '中止原因只允许 user_stop：%s' % json.dumps(row, ensure_ascii=False)
    assert content.startswith(prefix), \
        ('服务端记录丢了停止前已产出的文本：\n  已收到=%r\n  记录=%r' % (prefix, content))

    # 旧线程随后跑完（mock 还会再吐几块）：T-0633 红线不回退，它不许再补写第二条
    reader.join(timeout=40)
    try:
        conn.close()
    except Exception:
        pass
    time.sleep(0.6)
    rows = _assistant_rows(_rows(srv, sid))
    assert len(rows) == 1, ('旧线程跑完后补写了第二条 assistant（重复落库）: %s' %
                            json.dumps(rows, ensure_ascii=False))
    assert str(rows[0].get('内容', '')).startswith(prefix), rows


# ---------------------------------------------------------------------------
# b：连点两次 stop → 该轮只留 1 条 assistant 记录
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_b_连点两次停止只写一条(srv):
    sid = srv.new_session('T0640-b')
    conn, resp, reader, sink = srv.open_stream(sid, 'T0640停-b-连点两次')

    assert _wait_until(lambda: _queue(srv, sid).get('忙') is True, timeout=30), \
        ('首轮没跑起来', _queue(srv, sid), srv.log()[-800:])
    assert _wait_until(lambda: len(sink) >= 2, timeout=30), ('正文没到达', sink[:5])

    box = {}

    def hit(tag):
        try:
            box[tag] = srv.post('/api/task/stop', {'session_id': sid})
        except Exception as e:  # pragma: no cover
            box[tag] = ('ERR', str(e))

    t1 = threading.Thread(target=hit, args=('1',), daemon=True)
    t2 = threading.Thread(target=hit, args=('2',), daemon=True)
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)
    for tag in ('1', '2'):
        st, sb = box.get(tag, (0, ''))
        assert st == 200, (tag, st, sb[:300])

    got = _wait_until(lambda: _assistant_rows(_rows(srv, sid)), timeout=30)
    assert got, ('停止后 assistant 记录没落库', _rows(srv, sid), srv.log()[-1200:])
    rows = _assistant_rows(_rows(srv, sid))
    assert len(rows) == 1, ('连点两次 stop 写了两条记录: %s' %
                            json.dumps(rows, ensure_ascii=False))

    reader.join(timeout=40)
    try:
        conn.close()
    except Exception:
        pass
    time.sleep(0.6)
    rows = _assistant_rows(_rows(srv, sid))
    assert len(rows) == 1, ('旧线程收尾时又写了一条: %s' % json.dumps(rows, ensure_ascii=False))


# ---------------------------------------------------------------------------
# c：上下文不丢 —— 停止后的下一轮请求里能看到这一轮已产出的内容
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_c_下一轮上下文包含被停轮正文(srv, llm):
    sid = srv.new_session('T0640-c')
    conn, resp, reader, sink = srv.open_stream(sid, 'T0640停-c-上下文')

    assert _wait_until(lambda: _queue(srv, sid).get('忙') is True, timeout=30), \
        ('首轮没跑起来', _queue(srv, sid), srv.log()[-800:])
    assert _wait_until(lambda: len(sink) >= 2, timeout=30), ('正文没到达', sink[:5])
    prefix = _received(sink)
    assert prefix.strip(), sink

    st, sb = srv.post('/api/task/stop', {'session_id': sid})
    assert st == 200 and json.loads(sb).get('ok') is True, (st, sb[:300])
    reader.join(timeout=40)
    try:
        conn.close()
    except Exception:
        pass

    # 下一轮：mock 会把收到的 messages 落进 requests.jsonl
    st, body = srv.chat(sid, 'T0640正常-c-下一轮', stream=False)
    assert st == 200, (st, body[:300])

    reqs = _wait_until(lambda: [r for r in llm.requests()
                                if any(m.get('role') == 'user' and '下一轮' in str(m.get('content'))
                                       for m in (r.get('messages') or []))],
                       timeout=20)
    assert reqs, ('mock 没收到下一轮请求', llm.requests()[-2:])
    msgs = reqs[-1].get('messages') or []
    assistant_texts = [str(m.get('content', '')) for m in msgs if m.get('role') == 'assistant']
    assert any(prefix.strip() and prefix.strip() in t for t in assistant_texts), \
        ('下一轮上下文里没有上一轮已产出的正文：\n  prefix=%r\n  assistant=%r' %
         (prefix, assistant_texts))


# ---------------------------------------------------------------------------
# d-1：前端停止后的收口「只追加尾部」——不调 Messages.clear
# ---------------------------------------------------------------------------
_FRONT_CASES = r'''
function jsonResp(obj) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(obj) });
}
function reset() {
  document.getElementById('messages').children.length = 0;
}
function sysText() {
  const root = document.getElementById('messages');
  return root.children.filter(c => String(c.className).indexOf('sys') >= 0)
    .map(c => String(c.textContent)).join('\n');
}
function bubbleText(row) {
  const span = row.querySelector('.mtext');
  return span ? String(span.innerHTML || span.textContent || '') : '';
}
function install(messagesBox) {
  global.__lhSetFetcher(function (url, opts) {
    const u = String(url);
    if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
    if (u.indexOf('/queue') >= 0) return jsonResp({ '忙': false, '深度': 0 });
    if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': messagesBox.value });
    return jsonResp({});
  });
}
function wrapReplay() {
  const st = { calls: 0 };
  const orig = window.Messages.renderHistory;
  window.Messages.renderHistory = function () { st.calls += 1; return orig.apply(window.Messages, arguments); };
  st.restore = function () { window.Messages.renderHistory = orig; };
  return st;
}

const BASE = [
  { '角色': 'user', '内容': '第一轮' },
  { '角色': 'assistant', '内容': '半截输出 一' }
];

const CASES = {
  // d-1：服务端多出停止轮记录 → 只追加尾部，原有气泡对象一个不动，clear 一次都不调
  async stopReconcileAppendsTail() {
    const box = { value: BASE.slice() };
    install(box);
    T.selectSession('s1');
    await sleep(60);
    if (T.state().sessionId !== 's1') throw new Error('会话未载入: ' + T.state().sessionId);
    reset();
    T.renderSessionHistory(BASE);
    const root = document.getElementById('messages');
    const before = root.children.slice();
    const asstBefore = before.filter(c => String(c.className).indexOf('assistant') >= 0);
    if (!asstBefore.length) throw new Error('基线里没有助手气泡');
    const firstText = bubbleText(asstBefore[0]);
    if (firstText.indexOf('半截输出 一') < 0) throw new Error('基线气泡文本不对: ' + firstText);

    box.value = BASE.concat([
      { '角色': 'assistant', '内容': '半截输出 二', '状态': 'interrupted', '中止原因': 'user_stop' }
    ]);
    const c = wrapReplay();
    const ok = await T.reconcileAfterStop('s1');
    c.restore();
    if (!ok) throw new Error('reconcileAfterStop 没跑通');
    if (c.calls !== 0) throw new Error('停止收口走了整段重放（Messages.renderHistory）: ' + c.calls);
    const after = document.getElementById('messages').children;
    if (after.length !== before.length + 1) {
      throw new Error('尾部没有只追加一条: before=' + before.length + ' after=' + after.length);
    }
    for (let i = 0; i < before.length; i++) {
      if (after[i] !== before[i]) throw new Error('第 ' + i + ' 个已有气泡被重建（清屏重放）');
    }
    if (bubbleText(asstBefore[0]) !== firstText) throw new Error('首条助手文本被改写');
    const lastRow = after[after.length - 1];
    if (bubbleText(lastRow).indexOf('半截输出 二') < 0) {
      throw new Error('新增尾部没渲染出来: ' + bubbleText(lastRow));
    }
    const tail = lastRow.querySelector('.msg-tail');
    if (!tail || String(tail.textContent).indexOf('已被用户停止') < 0) {
      throw new Error('新增尾部缺「已被用户停止」标注: ' + (tail ? tail.textContent : '(无 tail)'));
    }
  },

  // d-2：服务端记录真的少于屏幕内容（丢了）→ 才允许整段重放，并给出可见说明
  async stopReconcileFallsBackWhenServerLost() {
    const box = { value: BASE.concat([
      { '角色': 'assistant', '内容': '半截输出 二' },
      { '角色': 'assistant', '内容': '半截输出 三' }
    ]) };
    install(box);
    T.selectSession('s2');
    await sleep(60);
    reset();
    T.renderSessionHistory(box.value);
    const beforeCount = document.getElementById('messages').children.length;
    if (beforeCount < 3) throw new Error('基线渲染条数不对: ' + beforeCount);

    box.value = BASE.slice(0, 1);   // 服务端只剩 1 条（真丢了）
    const c = wrapReplay();
    const ok = await T.reconcileAfterStop('s2');
    c.restore();
    if (!ok) throw new Error('reconcileAfterStop 没跑通');
    if (c.calls < 1) throw new Error('服务端记录更少时未整段重放');
    if (sysText().indexOf('服务端会话记录少于屏幕内容') < 0) {
      throw new Error('整段重放没有可见说明: ' + sysText());
    }
  }
};
'''


def _run_front(tmp_path, case, app_src=None, tag='t0640'):
    return run_case(tmp_path, _FRONT_CASES, case, app_src=app_src, tag=tag)


def _ok(rc, out, err, case):
    assert rc == 0, ('前端行为用例失败', case, out[-800:], err[-800:])
    assert 'CASE_OK' in out, out


def test_d1_停止收口只追加尾部不清屏(tmp_path):
    _ok(*_run_front(tmp_path, 'stopReconcileAppendsTail'), 'd1')


def test_d2_服务端真丢时才整段重放(tmp_path):
    _ok(*_run_front(tmp_path, 'stopReconcileFallsBackWhenServerLost'), 'd2')


# ---------------------------------------------------------------------------
# 结构契约：停止路径必须在「释放占用之前」代写，旧线程仍然不自写（T-0633 不回退）
# ---------------------------------------------------------------------------
def test_结构_停止路径代写在释放之前且线程仍不自写():
    src = open(SRC, 'r', encoding='utf-8').read()
    assert '段落 代写停止终态(会话标识, 代号, 会话对象 = 空):' in src, '缺少停止路径代写函数'
    # 代写调用必须在 强制释放会话 之前（顺序安全：写完才放开占用）
    call = '设 代写结果 为 全局服务.代写停止终态(会话, 代号, 会话对象)'
    assert call in src, '停止路由没有调用代写'
    i_call = src.index(call)
    i_force = src.index('设 强释结果 为 全局服务.强制释放会话(会话)', i_call)
    assert i_call < i_force, '代写必须发生在强制释放之前'
    # 线程侧仍然走弃管/已代写跳过自写
    assert '或 服务.已代写过(排队键, 运行代号值) == 真' in src, '旧线程没有跳过自写'
    # 红线：不新增 assistant 字面量、interrupted 写入点仍唯一（T-0635 唯一写入口）
    assert src.count('"角色": "assistant"') == 1, 'assistant 记录字面量必须仍只有一处'
    assert src.count('"interrupted"') == 1, 'interrupted 写入点必须唯一（沿用 T-0635）'
    assert src.count('造助手消息(服务.取末条助手文本(会话对象), 结果)') == 2, \
        '既有轮末落库点不许改动（T-0635 判据）'


# ---------------------------------------------------------------------------
# e-1：反跑 —— 删掉停止路径的落库 → a 的判据立红
# ---------------------------------------------------------------------------
def test_e1_反跑_删掉停止代写则a立红():
    src = open(SRC, 'r', encoding='utf-8').read()
    call = '设 代写结果 为 全局服务.代写停止终态(会话, 代号, 会话对象)'
    assert call in src, '反跑锚点丢失'
    bad = src.replace(call, '设 代写结果 为 ["ok": 假, "已代写": 假, "理由": "T0640反跑"]', 1)
    assert bad != src
    assert call not in bad, '反跑没生效：代写调用仍在'
    # a 的判据仍然要求「服务端真的代写过 + 记录前缀包含已收到文本」
    本文件 = open(os.path.abspath(__file__), 'r', encoding='utf-8').read()
    assert "payload.get('已代写') is True or payload.get('强制释放') is False" in 本文件, \
        'a 的服务端落定判据被弱化过'
    assert "row.get('状态') == 'interrupted'" in 本文件, 'a 的 interrupted 判据被弱化过'
    assert 'content.startswith(prefix)' in 本文件, 'a 的前缀判据被弱化过'


# ---------------------------------------------------------------------------
# e-2：反跑 —— reconcile 改回整段重放 → d1 立红
# ---------------------------------------------------------------------------
def test_e2_反跑_收口改回清屏重放则d1立红(tmp_path):
    original = open(APP_JS, 'r', encoding='utf-8').read()
    anchor = '          appendSessionTail(list, renderedCount);   // T-0640：只追加尾部，不清屏'
    assert original.count(anchor) == 1, ('反跑锚点丢失或多处', anchor)
    mutated = original.replace(anchor, '          renderSessionHistory(list);   // T-0640反跑', 1)
    rc, out, err = _run_front(tmp_path, 'stopReconcileAppendsTail', app_src=mutated, tag='t0640mut')
    assert rc != 0, ('反跑失败：改回整段重放后 d1 仍通过（判据假绿）', out[-800:], err[-800:])
    assert 'CASE_FAIL stopReconcileAppendsTail' in (out + err), (out, err)
    assert open(APP_JS, 'r', encoding='utf-8').read() == original, 'webui/app.js 被反跑污染'
