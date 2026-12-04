# -*- coding: utf-8 -*-
"""T-0624：用户消息「受理即落库」——轮中切会话/刷新必须看得到第一条 prompt。

用户第 4 条反馈：「切换到其它会话再切回来，信息丢得更多，碰到过第一条 prompt 都看不到」。

根因（本卡修复前）：
  * src/web服务器.light 的同步路径 :1532 与后台流式路径 :3775 都只在**整轮跑完**才写 user；
  * 202 排队路径反而入队即写（:1258），口径不对称；
  * 流式路径还把请求里的裸 session_id（首轮为空串）传给后台线程 → 首轮落库写进空 id，永远读不回。

本文件用**真服务 + 本地 mock LLM** 黑盒证明（对齐卡面 a/b/c/d）：
  a) 慢轮进行中 GET /api/sessions/:id 已经含这条 user 消息（状态 sent）；
  b) 轮中连查两次，消息数不因查询/重放而重复增长（幂等靠 id）；
  c) 轮末顺序 = user(1) → assistant(1)，且 user 只有一条；
  d) 202 入队项 状态=queued；执行完不得出现第二条同内容 user 消息；
  e) 混入重复 id 的库（人为并发写入）时，读侧按 id 去重只回一条。

实现约定沿用 T-0557：真起 examples/运行Web服务器.light，mock 只在 LLM 端点；
全部等待用轮询，单用例 < 25s（E2E 起服务另计，用 timeout(300) 覆盖 pytest.ini 的 60s）。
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SERVER_SCRIPT = os.path.join(ROOT, 'examples', '运行Web服务器.light')
TOKEN = 't0624-token'
BOOT_TIMEOUT = 180

# 反跑锚点：把 处理对话 里的「受理即落库」删掉 → 用例 a/b/c 必须变红
ACCEPT_WRITE_ANCHOR = '设 落库结果 为 记用户消息(己, 实际会话标识, 用户消息id, 用户文本, "sent")'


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
# mock LLM：按时序选分支
#   "T0624慢"   —— 先推一帧（证明真流式），挂 3.5s 再收尾（轮中窗口足够大）
#   "T0624排队" —— 0.3s 立即收尾（排队项一到就执行完）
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

        if "T0624慢" in user:
            raw = 拼([帧("", None, "assistant"), 帧("慢轮开始输出"),
                     帧(None, "stop")]).encode("utf-8")
            p1 = raw.index(b"data: ")
            p2 = raw.index(b"data: ", p1 + 6)
            self._头(len(raw))
            self.wfile.write(raw[:p2])
            self.wfile.flush()
            time.sleep(3.5)
            self.wfile.write(raw[p2:])
            self.wfile.flush()
            return

        raw = 拼([帧("", None, "assistant"), 帧("排队项已执行"),
                 帧(None, "stop")]).encode("utf-8")
        self._头(len(raw))
        time.sleep(0.3)
        self.wfile.write(raw)
        self.wfile.flush()


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), 处理器)
    print(srv.server_address[1], flush=True)
    srv.serve_forever()


main()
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

    def stream_async(self, sid, text):
        """后台线程发流式请求（本线程立刻返回），用于制造「轮次还在跑」的窗口。"""
        box = {}

        def run():
            try:
                box['result'] = self.chat(sid, text, stream=True)
            except Exception as e:  # pragma: no cover - 采集异常供断言
                box['error'] = e

        t = threading.Thread(target=run, daemon=True)
        t.start()
        return t, box

    def new_session(self, title='T0624'):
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
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0624'))
    try:
        yield p
    finally:
        if os.environ.get('T0624_KEEP'):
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


def _wait_until(fn, timeout, step=0.15):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = fn()
        if last:
            return last
        time.sleep(step)
    return last


def _user_rows(rows, text):
    return [r for r in rows if r.get('角色') == 'user' and text in str(r.get('内容', ''))]


# ---------------------------------------------------------------------------
# a + b + c：慢轮中即可见 / 重查不重复 / 轮末顺序
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_慢轮进行中GET已含首条prompt_且重查不重复(srv):
    sid = srv.new_session('T0624-a')
    text = 'T0624慢-a-第一条'
    t, box = srv.stream_async(sid, text)

    # a) 轮次还在跑（3.5s 窗口）时，详情端点就必须有这条 user 消息
    got = _wait_until(lambda: _user_rows(_rows(srv, sid), text), timeout=8)
    assert got, '轮中 GET 看不到首条 prompt（受理未落库）：%s\n%s' % (
        _rows(srv, sid), srv.log()[-1200:])
    assert got[0].get('状态') == 'sent', got[0]
    assert str(got[0].get('id', '')).startswith('u-'), got[0]

    # a2) 轮次确实还在跑：/queue 忙=真
    q = _queue(srv, sid)
    assert q.get('忙') is True, q

    # b) 轮中连查两次：同一条不会变成两条（幂等靠 id）
    first = len(_rows(srv, sid))
    _rows(srv, sid)
    second = len(_rows(srv, sid))
    assert second == first, (first, second)

    t.join(timeout=30)
    assert not box.get('error'), box.get('error')

    # c) 轮末：user 在前、assistant 在后，user 只有一条
    done = _wait_until(
        lambda: len([r for r in _rows(srv, sid) if r.get('角色') == 'assistant']) >= 1,
        timeout=20)
    assert done, ('轮末没有 assistant 落库', _rows(srv, sid), t.is_alive())
    rows = _rows(srv, sid)
    users = _user_rows(rows, text)
    assert len(users) == 1, rows
    idx_user = rows.index(users[0])
    idx_asst = [i for i, r in enumerate(rows) if r.get('角色') == 'assistant']
    assert idx_asst and idx_user < idx_asst[0], rows


# ---------------------------------------------------------------------------
# d：202 排队项 状态=queued；执行后不出现第二条同内容 user
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_202排队项状态queued且执行后不重复(srv):
    sid = srv.new_session('T0624-d')
    slow = 'T0624慢-d-占住会话'
    queued_text = 'T0624排队-d-排队那条'
    t, box = srv.stream_async(sid, slow)

    assert _wait_until(lambda: _queue(srv, sid).get('忙') is True, timeout=10), \
        ('首轮没跑起来', _queue(srv, sid), srv.log()[-800:])

    st, body = srv.chat(sid, queued_text, stream=False)
    assert st == 202, (st, body[:300])
    payload = json.loads(body)
    assert payload.get('位置', 0) >= 1, payload

    # 入队即落库：状态 queued，且只有一条
    got = _wait_until(lambda: _user_rows(_rows(srv, sid), queued_text), timeout=8)
    assert got, ('202 入队原文没落库', _rows(srv, sid), srv.log()[-1200:])
    assert got[0].get('状态') == 'queued', got[0]
    assert got[0].get('id'), got[0]
    assert len(got) == 1, got

    t.join(timeout=30)
    assert not box.get('error'), box.get('error')

    # 排队项被执行完 → 库里仍然只有一条同内容 user（不是「入队写一次 + 执行再写一次」）
    _wait_until(lambda: len([r for r in _rows(srv, sid) if r.get('角色') == 'assistant']) >= 2,
                timeout=25)
    rows = _rows(srv, sid)
    assert len(_user_rows(rows, queued_text)) == 1, rows
    assert rows[-1].get('角色') == 'assistant' or any(
        r.get('角色') == 'assistant' for r in rows), rows
    ids = [r.get('id') for r in rows if r.get('角色') == 'user' and r.get('id')]
    assert len(ids) == len(set(ids)), ('user 消息 id 撞了', ids)


# ---------------------------------------------------------------------------
# e：读侧按 id 去重（人为造重复行 —— 并发/重试的形态）
# ---------------------------------------------------------------------------
def test_详情端点按id去重(srv, work):
    sid = srv.new_session('T0624-e')
    text = 'T0624排队-e-去重'
    st, _ = srv.chat(sid, text, stream=False)
    assert st == 200
    rows = _rows(srv, sid)
    users = _user_rows(rows, text)
    assert len(users) == 1 and users[0].get('id'), rows

    # 直接把同一条（同 id）再写进 JSONL，模拟两次并发写入落到两行
    dup = dict(users[0])
    path = pathlib.Path(work) / 'sessions' / ('%s.jsonl' % sid)
    with open(path, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(dup, ensure_ascii=False) + '\n')

    rows2 = _rows(srv, sid)
    assert len(_user_rows(rows2, text)) == 1, ('详情端点没按 id 去重', rows2)
