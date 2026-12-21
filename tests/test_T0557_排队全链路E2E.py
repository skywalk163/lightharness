# -*- coding: utf-8 -*-
"""T-0557：断流 / 刷新 / 排队 / 停止 全链路黑盒 E2E（真起服务 + 本地 mock LLM）。

为什么要这一张卡：T-0554/0555/0556 各自都有单测（状态出口、活动条、后台可停止），
但没有任何一条用**真服务**证明「浏览器刷新后还能看到并中止正在跑的轮次」。
这里只做黑盒实证，不改产品行为。

判据（对齐任务卡，逐条落地在本文件的用例里）：
  1. 断流重连：首轮流式请求发出后客户端直接断开（模拟刷新）→ GET /queue 仍 忙=true；
     轮次结束后 GET /api/sessions/:id 有完整 user/assistant。
     （服务端断流语义：src/web服务器.light:3559-3561「流发送失败只跳出写帧，后台线程跑完落盘」）
     卡面还要求「执行项心跳在走」——执行项原先只在 队出队 时登记，直跑轮次 执行=null；
     T-0633 已改成「开跑即登记」，见 test_断流后执行项与心跳应可见。
  2. 刷新后排队不重复：断流后发第二条 → 202 位置 1；前端行为用例（node + DOM 桩）
     断言气泡保留、输入框为空、活动条出现「排队 1 条」。
  3. 回执顺序：长轮次结束后排队项被执行，消息顺序 user → assistant → [完成]，
     [完成] 位置在 assistant 之后（记完成时间 也在入队之后：src/会话存储.light:344）。
  4. 孤儿兜底：首轮 stream:false 占用会话 → 第二条 202 → 10 秒内执行落库。
     T-0633：非流式整轮已挪进工作线程，事件循环不再被堵（见
     test_孤儿兜底_非流式占用时第二条应排队落库）。
  5. 卡死可中止：排队轮次执行中停止 → 10 秒内 忙=false / 深度=0，随后新消息不再排队；
     失败路径必须有 [失败] 回执（src/web服务器.light:3422-3429 / 3259-3263）。
     T-0633 清账（原 xfail 理由指向一个从未存在的卡号，该号段已被 LightPrism 占用）：
     /queue 派生「无响应」+ 真卡死可强制释放会话占用，两条期望见
     test_卡死时队列状态应为无响应 / test_永不返回时可停止并释放。
  6. node --check webui/app.js webui/messages.js 通过。

实现约定（照 T-0490/T-0556 的做法）：
  - 真起 examples/运行Web服务器.light（不吃 HARNESS_WEB_MOCK），mock 只在 LLM 端点；
  - 全部等待用「轮询 + 事件」，单个用例不超过 ~20s，整份文件 < 2 分钟；
  - 前端行为用例走 node + 手写 DOM 桩，eval 真实 messages.js + app.js，零 jsdom 依赖。
"""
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
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
MESSAGES_JS = os.path.join(ROOT, 'webui', 'messages.js')
TOKEN = 't0557-token'
BOOT_TIMEOUT = 180

# 反跑锚点：把 202 分支改回 rollbackTurn（吞消息）→ 前端行为用例必须变红。
#   T-0632 起，本文件的前端用例现场是「刷新后服务端仍在跑」→ 走运行中通道 `sendWhileRunning`，
#   故反跑钉它的徽标挂载点（`挂徽标` 是 `markUserBubbleQueued` 的别名，T-0631 为保证
#   T-0555/T-0557 静态锚点唯一而设）；`sendMessage` 那一行由 `test_T0555_前台排队可见.py` 守着。
QUEUED_MARK_ANCHOR = 'markUserBubbleQueued(userBubble, 位置, text);'
SEND_WHILE_BADGE_ANCHOR = '挂徽标(userBubble, 位置, text);'


def _env(extra=None):
    """干净环境：不继承宿主 .env 里的 harness 配置，避免把测试打到真端点上。"""
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE',
                        'HARNESS_WEB_TOKEN', 'HARNESS_ENDPOINT', 'HARNESS_API_KEY',
                        'HARNESS_MODEL', 'HARNESS_MODEL_CONTEXT_WINDOW',
                        'HARNESS_MAX_STEPS', 'HARNESS_QUEUE_TIMEOUT')}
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
# mock LLM：按「最后一条 user 文本」选时序
#   断流首轮  —— 0.8s 先推一帧（证明真流式），再挂 4.2s 才收尾（客户端在中间断开）
#   排队第二条 —— 0.3s（被排队后立刻跑完）
#   停止首轮   —— 5s；停止排队 —— 1.5s（T-0633：留出「执行中再点停止」且能轮末收口的窗口）
#   孤儿首轮   —— 5s（stream:false 占住会话）；孤儿排队 —— 0.3s
#   HANG      —— 永不返回（T-0633：卡死/无响应/强制释放三条判据用）
# ---------------------------------------------------------------------------
_MOCK = r'''
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def 帧(内容=None, 结束=None, 角色=None):
    d = {}
    if 角色:
        d["role"] = 角色
    if 内容 is not None:
        d["content"] = 内容
    return {"choices": [{"index": 0, "delta": d, "finish_reason": 结束}]}


def 拼(块表):
    return "".join("data: " + json.dumps(c, ensure_ascii=False) + "\n\n"
                   for c in 块表) + "data: [DONE]\n\n"


class 处理器(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _头(self, 长度):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Content-Length", str(长度))
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        user = ""
        for m in reversed(body.get("messages") or []):
            if m.get("role") == "user":
                c = m.get("content")
                user = c if isinstance(c, str) else "".join(
                    b.get("text", "") for b in c if isinstance(b, dict))
                break

        if "HANG" in user:
            time.sleep(120)
            return

        if "断流首轮" in user:
            raw = 拼([帧("", None, "assistant"), 帧("断流首轮开始输出"),
                     帧(None, "stop")]).encode("utf-8")
            p1 = raw.index(b"data: ")
            p2 = raw.index(b"data: ", p1 + 6)
            self._头(len(raw))
            time.sleep(0.8)
            self.wfile.write(raw[:p2])
            self.wfile.flush()
            time.sleep(4.2)
            self.wfile.write(raw[p2:])
            self.wfile.flush()
            return

        if "停止排队" in user:
            # T-0633：1.5s——本用例要停的是「跑得动、能在轮末收口」的轮次，
            #   给宽限（LH_STOP_GRACE_SEC 默认 5s）留足余量走正常停止路径（已产出内容要保住）；
            #   「真卡死强制释放」由 HANG 那条用例覆盖。
            time.sleep(1.5)
            text = "排队轮输出 停止"
        elif "停止首轮" in user:
            time.sleep(5.0)
            text = "停止首轮输出 T0557"
        elif "孤儿排队" in user:
            time.sleep(0.3)
            text = "排队轮输出 孤儿"
        elif "孤儿首轮" in user:
            time.sleep(5.0)
            text = "孤儿首轮输出 T0557"
        elif "排队第二条" in user:
            time.sleep(0.3)
            text = "排队轮输出 T0557"
        else:
            time.sleep(0.1)
            text = "首轮输出 T0557"

        raw = 拼([帧("", None, "assistant"), 帧(text), 帧(None, "stop")]).encode("utf-8")
        self._头(len(raw))
        self.wfile.write(raw)
        self.wfile.flush()


服务 = ThreadingHTTPServer(("127.0.0.1", 0), 处理器)
print(服务.server_address[1], flush=True)
服务.serve_forever()
'''


class _Mock:
    def __init__(self, work):
        self.script = work / 'mockllm.py'
        self.script.write_text(_MOCK, encoding='utf-8')
        self.proc = subprocess.Popen([sys.executable, '-u', str(self.script)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding='utf-8', cwd=str(work))
        line = self.proc.stdout.readline()
        if not line or not line.strip().isdigit():
            raise RuntimeError('mock 起不来：' + (self.proc.stderr.read() or '')[-500:])
        self.port = int(line.strip())

    @property
    def endpoint(self):
        return 'http://127.0.0.1:%d/chat/completions' % self.port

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
        env = _env()
        env.update({
            'HARNESS_WEB_TOKEN': TOKEN, 'HARNESS_WEB_NO_OPEN': '1',
            'HARNESS_PORT_FILE': str(self.port_file), 'HARNESS_HOME': str(work),
            'HARNESS_WEB_LIFETIME': '900', 'HARNESS_WEB_MOCK': '0',
            'HARNESS_ENDPOINT': llm.endpoint, 'HARNESS_API_KEY': 'mock-key',
            'HARNESS_MODEL': 'mock',
            # T-0633：把「无响应」派生窗口压到秒级（生产默认 120s，见 取队列停滞秒）。
            #   判据本身不变：心跳静默 ≥ 阈值 → /queue 执行项状态派生为「无响应」。
            'LH_QUEUE_STALL_SEC': '2',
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

    def stream_and_hangup(self, sid, text, hold=0.3):
        """真流式请求：收到 200 响应头后短暂保持再断开 socket（等价于浏览器刷新/关页）。

        不断言「断开前已收到 data:」——模型第一块要等掩码/翻译闭合才下发，
        mock 的 0.8s 首帧在实测里也是本轮到 5s 才被推到前端（见 问题档案 T-0557 条目）。
        这里只证明：请求确实进了流式通道（200 + text/event-stream），随后连接被掐断。
        """
        payload = json.dumps({'messages': [{'role': 'user', 'content': text}],
                              'stream': True, 'session_id': sid},
                             ensure_ascii=False).encode('utf-8')
        head = ('POST /v1/chat/completions HTTP/1.1\r\n'
                'Host: 127.0.0.1:%d\r\n'
                'X-Auth-Token: %s\r\n'
                'Content-Type: application/json; charset=utf-8\r\n'
                'Content-Length: %d\r\n'
                'Connection: close\r\n\r\n') % (self.port, TOKEN, len(payload))
        s = socket.create_connection(('127.0.0.1', self.port), timeout=10)
        got = b''
        try:
            s.sendall(head.encode('utf-8') + payload)
            s.settimeout(8.0)
            got = s.recv(4096)
            time.sleep(hold)
        finally:
            s.close()
        return got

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
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0557'))
    try:
        yield p
    finally:
        if os.environ.get('T0557_KEEP'):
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
# 轮询小工具（不用长 sleep）
# ---------------------------------------------------------------------------
def _rows(srv, sid):
    st, db = srv.get('/api/sessions/%s' % sid)
    if st != 200:
        return []
    try:
        return json.loads(db).get('消息', [])
    except Exception:
        return []


def _texts(rows):
    return [str(r.get('内容', '')) for r in rows]


def _queue(srv, sid):
    st, qb = srv.get('/api/sessions/%s/queue' % sid)
    if st != 200:
        return {}
    try:
        return json.loads(qb)
    except Exception:
        return {}


def _wait_until(fn, timeout, step=0.15, what=''):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = fn()
        if last:
            return last
        time.sleep(step)
    return last


def _index_of(texts, pred):
    for i, t in enumerate(texts):
        if pred(t):
            return i
    return -1


# ---------------------------------------------------------------------------
# 判据 1/2/3：断流（模拟刷新）→ /queue 仍在跑 → 断流后再发 202 → 回执顺序
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_断流重连_刷新后排队_回执顺序(srv):
    sid = 't0557-drop'
    first_text = '断流首轮 E2E T0557'
    queued_text = '排队第二条 E2E T0557'

    got = srv.stream_and_hangup(sid, first_text)
    assert got.startswith(b'HTTP/1.1 200'), '首轮必须进流式通道（否则模拟不到刷新）：%r' % got[:200]
    assert b'text/event-stream' in got, '首轮响应应为 SSE：%r' % got[:200]

    # 断开之后：服务端这一轮仍在跑（后台线程跑完落盘，web服务器.light:3559-3561）
    qj = _wait_until(lambda: (lambda q: q if q.get('忙') is True else None)(_queue(srv, sid)),
                     timeout=15)
    assert qj, '断流后 /queue 仍应为 忙=true：%s\n%s' % (qj, srv.log()[-1200:])
    # 注：首轮直跑时 /queue 的「执行」恒为 空（执行项只在 队出队 时登记，
    #   src/会话队列.light:276-289）；这条缺口由 xfail 用例记录，见下方。

    # 断流后再发第二条 → 202 位置 1（前端不能回填输入框导致重复排队，见判据 2 的 node 用例）
    enqueue_ts = time.strftime('%Y-%m-%d %H:%M:%S')
    st, body = srv.chat(sid, queued_text)
    assert st == 202, '首轮仍在跑，第二条应 202 排队（实际 %s）：%s' % (st, body[:400])
    j = json.loads(body)
    assert j.get('状态') == '排队' and j.get('位置') == 1 and j.get('会话') == sid, j

    # 等排队项真正执行完：断流那一轮的 user/assistant 落库 + [开始]/[完成] 回执
    def _done():
        rows = _rows(srv, sid)
        texts = _texts(rows)
        if any(t.startswith('[完成]') and queued_text in t for t in texts) and \
           any('排队轮输出 T0557' in t for t in texts) and \
           any('断流首轮开始输出' in t for t in texts):
            return rows
        return None
    rows = _wait_until(_done, timeout=30)
    assert rows, '轮次结束后应能在会话历史里看到完整 user/assistant + [完成]：%s\n%s' % (
        _texts(_rows(srv, sid))[-12:], srv.log()[-1500:])

    roles = [r.get('角色') for r in rows]
    texts = _texts(rows)
    assert 'user' in roles and 'assistant' in roles, roles

    i_user = _index_of(texts, lambda t: t == first_text)
    i_assist_first = _index_of(texts, lambda t: '断流首轮开始输出' in t)
    i_queue_mark = _index_of(texts, lambda t: t.startswith('[排队#') and queued_text in t)
    i_start = _index_of(texts, lambda t: t.startswith('[开始]') and queued_text in t)
    i_assist_queue = _index_of(texts, lambda t: '排队轮输出 T0557' in t)
    i_done_evt = _index_of(texts, lambda t: t.startswith('[完成]') and queued_text in t)

    assert i_user >= 0, '缺首轮 user 消息（刷新后应能看到）：%s' % texts[-12:]
    assert i_assist_first > i_user, '首轮 user → assistant 顺序颠倒：%s' % texts[-12:]
    assert i_queue_mark >= 0, '入队即落库的排队原文缺失：%s' % texts[-12:]
    assert i_start >= 0, '缺 [开始] 回执：%s' % texts[-12:]
    assert i_assist_queue > i_start, '[开始] 之后才应有排队轮的 assistant：%s' % texts[-12:]
    assert i_done_evt > i_assist_queue, '[完成] 必须在 assistant 之后（回执提前是 T-0554 的根因）：%s' % texts[-12:]

    # [完成] 的时间戳也要晚于入队时刻（记完成时间 在跑完那一轮之后写）
    # T-0633：回执 [完成] 先落、完成时间 后落（同一线程里两次写），这里必须轮询，
    #   不能刚看到 [完成] 就断言元数据（否则是测试自己在抢跑）。
    def _meta_有完成时间():
        st, cur = srv.get('/api/sessions/current?session=%s' % sid)
        if st != 200:
            return None
        m = json.loads(cur)
        return m if str(m.get('完成时间') or '') else None
    meta = _wait_until(_meta_有完成时间, timeout=10) or {}
    assert meta, '会话元数据缺 完成时间：%s' % srv.get('/api/sessions/current?session=%s' % sid)[1][:300]
    ft = str(meta.get('完成时间') or '')
    assert ft >= enqueue_ts, '完成时间 %s 不应早于入队时刻 %s' % (ft, enqueue_ts)

    # 收口：占用释放、队列清空（可继续对话）
    q3 = _wait_until(lambda: (lambda q: q if q.get('忙') is False and int(q.get('深度') or 0) == 0 else None)(_queue(srv, sid)),
                     timeout=15, what='空闲')
    assert q3, '/queue 应收口为 忙=false/深度=0：%s' % _queue(srv, sid)


# ---------------------------------------------------------------------------
# 判据 4：stream:false 占住会话时，第二条应 202 且 10s 内落库
#   T-0633 清账：非流式整轮已挪进工作线程，事件循环不再被堵（此条原为 xfail）
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_孤儿兜底_非流式占用时第二条应排队落库(srv):
    sid = 't0557-orphan'
    box = {}

    def occupy():
        try:
            box['r'] = srv.chat(sid, '孤儿首轮占位 T0557', stream=False)
        except Exception as e:
            box['err'] = str(e)

    t = threading.Thread(target=occupy, daemon=True)
    t.start()
    time.sleep(1.0)

    t0 = time.time()
    st, body = srv.get('/api/sessions/%s/queue' % sid)
    qcost = time.time() - t0
    print('首轮进行中 /queue 耗时 %.2fs → %s' % (qcost, body[:200]))
    q = json.loads(body) if st == 200 else {}
    assert q.get('忙') is True, '非流式首轮应占住会话且 /queue 仍可读（实测 %.2fs）：%s' % (qcost, q)

    t1 = time.time()
    st2, body2 = srv.chat(sid, '孤儿排队 T0557', stream=False)
    print('首轮进行中第二条 → %s（耗时 %.2fs）%s' % (st2, time.time() - t1, body2[:200]))
    assert st2 == 202, '占用中第二条应 202 排队（实际 %s，耗时 %.2fs）' % (st2, time.time() - t1)
    # T-0633：202 必须在首轮还没跑完时就回来（事件循环不被整轮堵死）
    assert time.time() - t1 < 5, '第二条排队判定被首轮堵住了：耗时 %.2fs' % (time.time() - t1)

    rows = _wait_until(lambda: (lambda r: r if any('排队轮输出 孤儿' in str(x.get('内容', '')) for x in r)
                                and any(str(x.get('内容', '')).startswith('[完成]') for x in r) else None)(_rows(srv, sid)),
                       timeout=10)
    assert rows, '排队项应 10 秒内执行落库（不能躺在队列里）：%s' % _texts(_rows(srv, sid))[-12:]
    t.join(timeout=60)
    assert 'err' not in box, box.get('err')


# ---------------------------------------------------------------------------
# 判据 5：排队轮次执行中停止 → 10s 内释放 + [失败] 回执 + 之后不再排队
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_排队轮次执行中可停止且失败回执可见(srv):
    sid = 't0557-stop'
    first_text = '停止首轮 T0557'
    queued_text = '停止排队 T0557'
    box = {}

    def first():
        try:
            box['r'] = srv.chat(sid, first_text)
        except Exception as e:
            box['err'] = str(e)

    t = threading.Thread(target=first, daemon=True)
    t.start()
    time.sleep(1.0)
    st, body = srv.chat(sid, queued_text)
    assert st == 202, '首轮在跑，第二条应 202（实际 %s）：%s' % (st, body[:400])

    # 等排队项「出队开始执行」（[开始] 在真正开跑前落库）——停在执行窗口内才有中止回执
    ok = _wait_until(lambda: any(t.startswith('[开始]') and queued_text in t for t in _texts(_rows(srv, sid))),
                     timeout=15)
    assert ok, '排队项应被取出执行（短窗口内应能看到 [开始]）：%s' % _texts(_rows(srv, sid))[-10:]
    # T-0633：光看到 [开始] 还不够——「出队 → 下一圈开头」之间有一个安全边界，此时打停止
    #   会让本轮根本不执行（没有已产出内容可保）。等执行项步号 ≥ 1（模型步已开跑）再停。
    assert _wait_until(lambda: ((_queue(srv, sid).get('执行') or {}).get('步号') or 0) >= 1, timeout=8), \
        '排队轮应真的开跑（执行项步号 ≥ 1）：%s' % _queue(srv, sid)

    q = _queue(srv, sid)
    assert q.get('忙') is True, '执行中应 忙=true：%s' % q
    exe = q.get('执行') or {}
    assert str(exe.get('状态') or '') != '', '执行项应带状态（/queue 可消费性）：%s' % q

    t0 = time.time()
    st, sb = srv.post('/api/task/stop', {'session_id': sid})
    assert st == 200 and json.loads(sb).get('ok') is True, (st, sb[:300])

    q2 = _wait_until(lambda: (lambda x: x if (x.get('忙') is False and int(x.get('深度') or 0) == 0) else None)(_queue(srv, sid)),
                     timeout=10)
    elapsed = time.time() - t0
    # 排障锚点：停止到释放的耗时 / 停止回包 / 行尾 12 条（一眼看出是「轮末收口」还是「强制释放」）
    print('释放耗时 %.2fs 回包 %s；行尾=%s' % (elapsed, sb[:160], _texts(_rows(srv, sid))[-12:]))
    assert q2, '停止后 10s 内应 忙=false/深度=0（实测 %.1fs）：%s' % (elapsed, _queue(srv, sid))
    assert elapsed < 10, '停止释放耗时 %.1fs 应 < 10s' % elapsed

    texts = _texts(_rows(srv, sid))
    assert any(t.startswith('[失败]') and queued_text in t for t in texts), \
        '停止路径必须有可见 [失败] 回执（不得静默）：%s' % texts[-12:]
    assert any('排队轮输出 停止' in t for t in texts), '已产出的 assistant 内容不该被丢掉：%s' % texts[-12:]

    # 停止后再发 → 直接 200 执行（不再 202 排队）
    st2, body2 = srv.chat(sid, '停止后再发 T0557')
    assert st2 == 200, '停止后再发应直接 200（实际 %s）：%s' % (st2, body2[:300])
    t.join(timeout=60)
    assert 'err' not in box, box.get('err')


# ---------------------------------------------------------------------------
# 判据 1：首轮「直跑」也必须有执行项/心跳（T-0633 清账，此条原为 xfail）
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_断流后执行项与心跳应可见(srv):
    sid = 't0557-drop2'
    srv.stream_and_hangup(sid, '断流首轮 E2E T0557')
    exe = _wait_until(lambda: (_queue(srv, sid).get('执行') or None), timeout=5) or {}
    print('实际 /queue=%s' % json.dumps(_queue(srv, sid), ensure_ascii=False))
    assert exe, '断流后应能看到执行项（含 步号/心跳年龄秒）'
    age1 = float(exe.get('心跳年龄秒') or 0)
    time.sleep(0.7)
    age2 = float((_queue(srv, sid).get('执行') or {}).get('心跳年龄秒') or 0)
    assert age2 > age1, '执行项心跳应继续走：%s → %s' % (age1, age2)


# ---------------------------------------------------------------------------
# 判据 5：真「永不返回」时，/queue 必须派生「无响应」（T-0633 清账，原为 xfail）
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_卡死时队列状态应为无响应(srv):
    sid = 't0557-hang1'

    def hang():
        try:
            srv.chat(sid, 'HANG 永不返回 T0557')
        except Exception:
            pass

    threading.Thread(target=hang, daemon=True).start()
    assert _wait_until(lambda: _queue(srv, sid).get('忙') is True, timeout=8), '卡死时 忙 应为 true'
    # T-0633：心跳静默 ≥ 阈值（本文件把 LH_QUEUE_STALL_SEC 压到 2s）→ 状态派生 无响应
    qj = _wait_until(lambda: (lambda x: x if ((x.get('执行') or {}).get('状态') == '无响应') else None)(_queue(srv, sid)),
                     timeout=10) or {}
    print('实际 /queue=%s' % json.dumps(_queue(srv, sid), ensure_ascii=False))
    exe = qj.get('执行') or {}
    assert exe.get('状态') == '无响应', '卡死时执行项状态应为「无响应」（实际 %r，执行项=%r）' % (
        exe.get('状态'), exe)
    assert qj.get('停滞') is True, '/queue 顶层应带 停滞=true：%r' % qj
    # 只增字段：既有 忙/深度/待办 形状不动
    assert qj.get('忙') is True and isinstance(qj.get('待办'), list)


@pytest.mark.timeout(300)
def test_永不返回时可停止并释放(srv):
    sid = 't0557-hang2'

    def hang():
        try:
            srv.chat(sid, 'HANG 永不返回 T0557')
        except Exception:
            pass

    threading.Thread(target=hang, daemon=True).start()
    ok = _wait_until(lambda: (_queue(srv, sid).get('忙') is True), timeout=15)
    assert ok, '/queue 应先显示 忙=true：%s' % _queue(srv, sid)

    st, sb = srv.post('/api/task/stop', {'session_id': sid})
    assert st == 200 and json.loads(sb).get('ok') is True, (st, sb[:300])

    q = _wait_until(lambda: (lambda x: x if (x.get('忙') is False and int(x.get('深度') or 0) == 0) else None)(_queue(srv, sid)),
                    timeout=10)
    assert q, '停止后 10s 内应释放占用（现状：卡在模型请求里）：%s' % _queue(srv, sid)
    # T-0633：释放的是**会话占用**（不硬杀线程，线程自己收尾），中止回执必须可见
    texts = _wait_until(
        lambda: (lambda tt: tt if any(t.startswith('[失败]') and 'HANG 永不返回' in t for t in tt) else None)(
            _texts(_rows(srv, sid))), timeout=5) or _texts(_rows(srv, sid))
    assert any(t.startswith('[失败]') and 'HANG 永不返回' in t for t in texts), \
        '强制释放路径必须有可见中止回执：%s' % texts[-10:]


# ---------------------------------------------------------------------------
# 判据 6：node --check
# ---------------------------------------------------------------------------
def test_node语法检查():
    for path in (APP_JS, MESSAGES_JS):
        rc = subprocess.run(['node', '--check', path], capture_output=True)
        assert rc.returncode == 0, (path, rc.stderr.decode('utf-8', errors='replace'))


# ---------------------------------------------------------------------------
# 判据 2（前端行为）：刷新后接上活动条 → 发第二条 202 → 气泡在/输入框空/「排队 1 条」
#   → 点活动条「停止本轮」真的打 /api/task/stop
#
# T-0632：桩不再自建，统一走 tests/webui_harness.py（run_case + pre_case_js）。
#   本用例要求「app.js 加载前」就有 lh.session 与 /queue 忙响应，故把这两件事放进前置。
# ---------------------------------------------------------------------------
_PRE_JS = r'''
global.localStorage.setItem('lh.session', 't0557-refresh');

let phase = 'boot';
const calls = { chat: [], stop: [] };
function snap(忙, 深度, 待办, 心跳秒) {
  return {
    '深度': 深度, '消息数': phase === 'queued' ? 3 : 2,
    '忙': 忙, '占用秒': 42, '上限': 8, '超时秒': 600,
    '执行': 忙 ? { '编号': 1, '文本': '断流首轮 E2E T0557', '开始时刻': 0, '心跳时刻': 0,
      '心跳年龄秒': 心跳秒, '阶段': '执行中', '步号': 7, '工具': '', '状态': '执行中' } : null,
    '待办': 待办 || []
  };
}
function __snapResp(obj) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(obj) });
}
global.__lhSetFetcher(function (url, opts) {
  const u = String(url);
  if (u.indexOf('/api/task/stop') === 0) {
    calls.stop.push(opts && opts.body ? JSON.parse(opts.body) : {});
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, 状态: 'stopping' }) });
  }
  if (u.indexOf('/api/sessions/') === 0 && u.indexOf('/queue') >= 0) {
    return __snapResp(phase === 'queued'
      ? snap(true, 1, [{ '编号': 2, '文本': '排队第二条 E2E T0557', '状态': '排队中', '已等秒': 2 }], 3)
      : snap(true, 0, [], 3));
  }
  if (u.indexOf('/api/sessions/') === 0) {
    return __snapResp({ '消息': [
      { '角色': 'user', '内容': '断流首轮 E2E T0557' },
      { '角色': 'system', '内容': '[排队中] 排队第二条 E2E T0557' }
    ] });
  }
  if (u.indexOf('/v1/chat/completions') === 0) {
    calls.chat.push(opts && opts.body ? JSON.parse(opts.body) : {});
    phase = 'queued';
    return Promise.resolve({ ok: true, status: 202, json: () => Promise.resolve({ 状态: '排队', 位置: 1, 会话: 't0557-refresh' }) });
  }
  // 其它（/api/models、/api/config…）一律挂住：本用例不依赖，也不能被误当成对话请求
  return new Promise(function () {});
});
global.__lhT0557 = { calls: calls, phaseNow: function () { return phase; } };
'''

_CASES_JS = r'''
const t557 = global.__lhT0557.calls;
function textOf(el) {
  let s = String(el.textContent || '') + ' ' + String(el.innerHTML || '');
  for (const c of (el.children || [])) s += ' ' + textOf(c);
  return s;
}
function barText() {
  return ['queue-bar-run-text', 'queue-bar-stop', 'queue-bar-head', 'dock-list']
    .map(id => textOf(document.getElementById(id))).join(' ').replace(/\s+/g, ' ');
}
function rowsByClass(cls) {
  const out = [];
  (function walk(el) {
    for (const c of (el.children || [])) {
      if (String(c.className).indexOf(cls) >= 0) out.push(c);
      walk(c);
    }
  })(document.getElementById('messages'));
  return out;
}

const CASES = {
  async refreshThenQueueNoDuplicate() {
    await sleep(200);                       // 启动即恢复会话 + 立即探 /queue
    if (T.state().sessionId !== 't0557-refresh') throw new Error('刷新后没恢复上次会话: ' + JSON.stringify(T.state()));
    const bar = document.getElementById('queue-bar');
    if (bar.hidden !== false) throw new Error('刷新后服务端还在跑，活动条却没出现');
    let bt = barText();
    for (const token of ['运行中 42s', '第 7 步', '最近活动 3s 前']) {
      if (bt.indexOf(token) < 0) throw new Error('刷新后活动条缺「' + token + '」: ' + bt);
    }
    const stopBtn = document.getElementById('queue-bar-stop');
    if (stopBtn.hidden !== true) throw new Error('心跳新鲜时不应露出「停止本轮」');

    // T-1155：前后端统一阈值默认 120s；心跳停 130s → 红字 + 停止本轮
    T.renderQueueBar({
      '深度': 0, '消息数': 2, '忙': true, '占用秒': 42, '上限': 8, '超时秒': 600,
      '执行': { '编号': 1, '文本': '断流首轮 E2E T0557', '开始时刻': 0, '心跳时刻': 0,
        '心跳年龄秒': 130, '阶段': '执行中', '步号': 7, '工具': '', '状态': '执行中' },
      '停滞阈值秒': 120,
      '待办': []
    });
    bt = barText();
    if (bt.indexOf('疑似卡住：130s 无活动') < 0) throw new Error('长时间无心跳没有红字提示: ' + bt);
    if (document.getElementById('queue-bar-stop').hidden !== false) throw new Error('停滞时「停止本轮」没露出');

    // 刷新后点「停止本轮」→ 真的打任务控制接口
    document.getElementById('queue-bar-stop').click();
    await sleep(60);
    if (!t557.stop.length) throw new Error('点停止本轮没有请求 /api/task/stop');
    if (t557.stop[0].session_id !== 't0557-refresh') throw new Error('停止请求没带 session_id: ' + JSON.stringify(t557.stop[0]));

    // 刷新后发第二条 → 202
    document.getElementById('input').value = '排队第二条 E2E T0557';
    await T.sendMessage();
    await sleep(60);
    // 202 分支的 startQueuedPoll 对「同一会话已在盯」会早返回（不重置节奏），
    //   这里用测试钩子补一拍采样，避免等满 2s 的轮询周期
    T.probeQueue('t0557-refresh');
    await sleep(150);

    const users = rowsByClass('mrow user');
    const mine = users.filter(u => textOf(u).indexOf('排队第二条 E2E T0557') >= 0);
    if (mine.length !== 1) throw new Error('202 后用户气泡数量不对（重复排队/被吞）: ' + mine.length);
    if (textOf(mine[0]).indexOf('排队中 · 第 1 位') < 0) throw new Error('缺「排队中 · 第 N 位」徽标: ' + textOf(mine[0]));
    if (document.getElementById('input').value !== '') throw new Error('202 把原文回填进输入框了: ' + document.getElementById('input').value);
    if (T.state().streaming !== false) throw new Error('202 收口后 streaming 应为 false');

    const chatWithText = t557.chat.filter(b => (b.messages || []).some(m => m.role === 'user' && m.content === '排队第二条 E2E T0557'));
    if (chatWithText.length !== 1) throw new Error('同一条消息被重复发送了 ' + chatWithText.length + ' 次（重复排队）');
    if (chatWithText[0].session_id !== 't0557-refresh') throw new Error('排队请求丢了 session_id');

    const bt2 = barText();
    // T-0740：1 条时直接显示那一行，不画计数头（≥2 条才有「排队 N 条」）
    if (document.getElementById('queue-bar-head').hidden !== true) {
      throw new Error('1 条排队时不该出现计数头: ' + bt2);
    }
    if (document.getElementById('dock-list').children.length !== 1) {
      throw new Error('1 条排队时唯一列表应有 1 个 li');
    }
    if (bt2.indexOf('排队第二条 E2E T0557') < 0) throw new Error('活动条没有待办文本: ' + bt2);
    T.stopQueuedPoll();
  }
};
'''


def _run_case(tmp_path, case, app_src=None, tag='t0557'):
    return run_case(tmp_path, _CASES_JS, case, app_src=app_src, tag=tag,
                    timeout=90, pre_case_js=_PRE_JS)


def test_前端_刷新后排队不重复(tmp_path):
    rc, out, err = _run_case(tmp_path, 'refreshThenQueueNoDuplicate')
    assert rc == 0, ('刷新后排队行为失败', out[-900:], err[-900:])
    assert 'CASE_OK' in out, out


def test_反跑_运行中通道退回吞消息_前端用例立红(tmp_path):
    original = open(APP_JS, 'r', encoding='utf-8').read()
    # T-0632：本用例的现场是「刷新后服务端仍在跑」→ 发第二条走的是**运行中通道**
    #   `sendWhileRunning`（T-0631 起），它的 202 分支用别名 `挂徽标(...)` 挂排队徽标，
    #   所以原来钉 `sendMessage` 里那一行已打不到这条链路（改了几轮都仍绿，属判据假绿）。
    #   反跑改为钉运行中通道的徽标挂载点：退回修复前行为（撤掉气泡 = 吞消息）。
    assert original.count(SEND_WHILE_BADGE_ANCHOR) == 1, \
        '反跑锚点丢失或多处：%s' % SEND_WHILE_BADGE_ANCHOR
    mutated = original.replace(
        SEND_WHILE_BADGE_ANCHOR,
        'rollbackTurn(""); /* T-0557 反跑：运行中通道退回吞消息 */', 1)
    rc, out, err = _run_case(tmp_path, 'refreshThenQueueNoDuplicate', app_src=mutated, tag='t0557mut')
    assert rc != 0, ('反跑失败：运行中 202 回滚用户气泡后前端用例仍通过（判据假绿）', out[-900:], err[-900:])
    assert 'CASE_FAIL refreshThenQueueNoDuplicate' in (out + err), (out, err)
    assert open(APP_JS, 'r', encoding='utf-8').read() == original, 'webui/app.js 被反跑污染'
