# -*- coding: utf-8 -*-
"""T-0635：被中断的轮在**消息层**留显式终态 —— 刷新后看得出「这轮是被停的」。

现状（本卡修复前）：用户点停止后 assistant 只落半截文本、`状态` 为空，
刷新后与正常完成无法区分；docs/webui-对标dsh.md 把该差距记成「T-0630」，
而 T-0630 实际是 LightPrism 闭合监督卡 —— 这条差距从未立项。

卡面判据（本文件逐条对应）：
  a) 跑到一半点停止 → assistant 记录 状态=interrupted + 中止原因=user_stop；
  b) 正常跑完 → 状态=completed，且不带 中止原因；
  c) 老会话（assistant 记录无 状态 字段）→ 详情端点不报错，照原样读回；
  d) 反跑：删掉 `结果.种类 == "aborted"` 的映射 → a 的判据必红（结构性反跑）；
  e) 唯一写入口：src/web服务器.light 里 assistant 记录只经 `造助手消息(文本, 结果)` 落库，
     不许各分支各写一遍；`interrupted` 全仓只有一处写入点。

实现约定沿用 T-0557/T-0624：真起 examples/运行Web服务器.light，mock 只在 LLM 端点；
所有等待用轮询，单用例 < 30s（E2E 起服务另计，timeout(300) 覆盖 pytest.ini 的 60s）。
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
SRC = os.path.join(ROOT, 'src', 'web服务器.light')
TOKEN = 't0635-token'
BOOT_TIMEOUT = 180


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
# mock LLM
#   "T0635停"  —— 挂 3.0s 再整包回（停止窗口在「请求已发出、块还没回来」之间，
#                  驱动在块到达后走 是已终止() → 轮次结果 种类=aborted）
#   其余        —— 0.1s 立即回（正常完成）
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

        if "T0635停" in user:
            time.sleep(3.0)
            text = "T0635 半截输出"
        else:
            time.sleep(0.1)
            text = "正常完成 T0635"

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

    def new_session(self, title='T0635'):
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
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0635'))
    try:
        yield p
    finally:
        if os.environ.get('T0635_KEEP'):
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


def _assistant_rows(rows):
    return [r for r in rows if r.get('角色') == 'assistant']


# ---------------------------------------------------------------------------
# a：跑到一半点停止 → 状态=interrupted + 中止原因=user_stop
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_a_停止后消息层终态为interrupted(srv):
    sid = srv.new_session('T0635-a')
    t, box = srv.stream_async(sid, 'T0635停-a-半截')

    assert _wait_until(lambda: _queue(srv, sid).get('忙') is True, timeout=15), \
        ('首轮没跑起来', _queue(srv, sid), srv.log()[-800:])

    st, sb = srv.post('/api/task/stop', {'session_id': sid})
    assert st == 200 and json.loads(sb).get('ok') is True, (st, sb[:300])

    got = _wait_until(lambda: _assistant_rows(_rows(srv, sid)), timeout=30)
    assert got, ('停止后 assistant 记录没落库', _rows(srv, sid), srv.log()[-1200:])
    row = got[-1]
    assert row.get('状态') == 'interrupted', \
        '停止的轮必须落 状态=interrupted（不是空、不是 completed）：%s' % json.dumps(row, ensure_ascii=False)
    assert row.get('中止原因') == 'user_stop', \
        '中止原因必须来自服务端事实（结果.原因/user_stop）：%s' % json.dumps(row, ensure_ascii=False)

    t.join(timeout=40)
    assert not box.get('error'), box.get('error')


# ---------------------------------------------------------------------------
# b：正常跑完 → 状态=completed，不带 中止原因
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_b_正常轮终态为completed(srv):
    sid = srv.new_session('T0635-b')
    st, body = srv.chat(sid, 'T0635正常-b', stream=False)
    assert st == 200, (st, body[:300])

    got = _wait_until(lambda: _assistant_rows(_rows(srv, sid)), timeout=25)
    assert got, ('正常轮 assistant 没落库', _rows(srv, sid), srv.log()[-1200:])
    row = got[-1]
    assert row.get('状态') == 'completed', json.dumps(row, ensure_ascii=False)
    assert not row.get('中止原因'), '正常完成不该带 中止原因：%s' % json.dumps(row, ensure_ascii=False)


# ---------------------------------------------------------------------------
# c：老会话（无 状态 字段）→ 详情端点不报错，原样读回
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_c_老会话无状态字段不报错(srv, work):
    sid = srv.new_session('T0635-c')
    legacy = {'角色': 'assistant', '内容': '老会话的半截回复', '时间': '20261201_120000'}
    path = pathlib.Path(work) / 'sessions' / ('%s.jsonl' % sid)
    with open(path, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(legacy, ensure_ascii=False) + '\n')

    st, body = srv.get('/api/sessions/%s' % sid)
    assert st == 200, (st, body[:300])
    rows = json.loads(body).get('消息', [])
    asst = _assistant_rows(rows)
    assert asst and asst[-1].get('内容') == '老会话的半截回复', rows
    # 服务端不改写老记录：没有 状态 就保持没有（渲染侧按 completed 兜底）
    assert not asst[-1].get('状态'), '详情端点不许给老记录补 状态（只增不改）：%s' % asst[-1]


# ---------------------------------------------------------------------------
# e：唯一写入口 + 落点齐全（结构性判据）
# ---------------------------------------------------------------------------
def test_e_唯一写入口且三个落库点都走造助手消息():
    src = open(SRC, 'r', encoding='utf-8').read()
    assert '段落 造助手消息(文本, 结果):' in src, '缺少唯一的 assistant 记录构造函数'
    # assistant 记录字面量全仓只许出现一次（就在 造助手消息 里）
    assert src.count('"角色": "assistant"') == 1, \
        '还有分支在就地手写 assistant 记录 —— 必须全部走 造助手消息(文本, 结果)'
    assert src.count('造助手消息(服务.取末条助手文本(会话对象), 结果)') == 2, \
        '排队轮与流式轮的轮末落库都必须走唯一入口'
    assert src.count('造助手消息(取最终文本(会话对象), 结果)') == 1, \
        '非流式路径的轮末落库也必须走唯一入口'
    # interrupted 只许在 造助手消息 里写一次
    assert src.count('"interrupted"') == 1, \
        'interrupted 写入点必须唯一（实测 %d 处）' % src.count('"interrupted"')


# ---------------------------------------------------------------------------
# d：反跑 —— 删掉 aborted 映射，a 的判据必红（结构性反跑，不第二次起服务）
# ---------------------------------------------------------------------------
def test_d_反跑_删掉aborted映射则a立红():
    src = open(SRC, 'r', encoding='utf-8').read()
    标记 = '  如果 种类 == "aborted":'
    assert 标记 in src, '映射分支不见了：造助手消息 不再把 aborted 映成 interrupted'
    下个分支 = '  如果 种类 == "error":'
    a = src.index(标记)
    b = src.index(下个分支, a)
    # 反跑 = 整段删掉 aborted 映射（aborted 于是落到兜底 completed）
    坏源 = src[:a] + src[b:]
    assert 坏源 != src

    def _函数段(文本):
        i = 文本.index('段落 造助手消息(文本, 结果):')
        j = 文本.index('段落 按id去重消息表', i)
        return 文本[i:j]

    assert '"状态", "interrupted"' in _函数段(src)
    assert '"状态", "interrupted"' not in _函数段(坏源), \
        '反跑没生效：删掉 aborted 分支后仍能写 interrupted'
    # a 的判据仍然要 interrupted —— 所以删了映射，用例 a 必红
    本文件 = open(os.path.abspath(__file__), 'r', encoding='utf-8').read()
    assert "row.get('状态') == 'interrupted'" in 本文件, \
        'a 的判据被弱化过（不再要求 interrupted），反跑就失去意义'
