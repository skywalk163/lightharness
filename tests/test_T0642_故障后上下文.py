# -*- coding: utf-8 -*-
"""T-0642：模型故障「本轮异常结束」——错误轮必须落库保上下文 + 文案说清只是一轮结束。

用户现场：模型故障后界面显示「本轮异常结束，详情见上方错误提示。」并追问
「这是针对上一句 prompt 结束，还是整个对话结束了？上下文会不会受影响？」

契约（写进本文件当判据）：
  - 是**这一轮**（一次 prompt 触发的一次 run）结束：session_id 不变、对话继续、历史仍在；
  - 缺陷 A（服务端）：错误分支此前在 增量保存 之前 return，事件日志与 assistant 记录
    都没落盘 → 刷新后这一轮消失（真丢上下文）。修法：错误轮先经唯一写入口
    造助手消息 落库（状态=failed + 失败原因），再投错误帧；落库失败只打印，
    不许替换原始错误帧；
  - 缺陷 B（前端）：文案说清「只是这一轮结束、对话未中断、可直接重发/继续」，不新增多余提示；
    buildApiHistory 丢弃内容为空的 assistant 记录（避免空串发给 provider 触发 400），
    非空半截内容必须保留；
  - 不做自动重试/续跑/切模型、不把失败轮从上下文删掉、不改 造助手消息 字段契约、
    不把错误做成「整段对话结束」提示、不 skip/xfail/放宽断言。

判据：
  a. SSE 里出现 driver_error 帧；
  b. GET /api/sessions/:id 有该轮 assistant 记录：状态=failed、失败原因非空、
     内容含出错前已吐出的文本；
  c. 同一会话紧接着发一条正常消息 → 200 正常跑完，且请求体里带上了上一轮内容（上下文没断）；
  d. 反跑：把错误分支改回提前 return → b 立红（结构性反跑：错误路径不再含 造助手消息/增量保存）；
  e. 前端 结束原因=error 时系统行含「对话未中断」且不含「本轮异常结束」；
  f. buildApiHistory 丢弃空 assistant、保留非空记录。

实现约定沿用 T-0635/T-0557：真起 examples/运行Web服务器.light，mock 只在 LLM 端点；
所有等待用轮询，单用例 < 60s（E2E 起服务 timeout(300) 覆盖 pytest.ini 的 60s）。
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
SRC = os.path.join(ROOT, 'src', 'web服务器.light')
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
TOKEN = 't0642-token'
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
# mock LLM：
#   "T0642FAULT" — 第一趟回一段正常文本 + 一个 bash 工具调用（让助手正文落库），
#                 第二趟（工具执行后）返回 SSE 错误帧（驱动侧记 error）；
#                 这样错误轮的 内容 含「出错前已吐出的文本」。
#   其余        — 0.05s 立即回正常完成；把收到的请求体落盘供判据 c 读
# ---------------------------------------------------------------------------
_MOCK = r'''
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CAPTURE = sys.argv[1]
LOCK = threading.Lock()
COUNT = {}


def 帧(内容=None, 结束=None, 角色=None, 工具=None):
    d = {}
    if 角色:
        d["role"] = 角色
    if 内容 is not None:
        d["content"] = 内容
    if 工具 is not None:
        d["tool_calls"] = 工具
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
        with open(CAPTURE, 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(body, ensure_ascii=False) + '\n')
        user = ""
        for m in reversed(body.get("messages") or []):
            if m.get("role") == "user":
                c = m.get("content")
                user = c if isinstance(c, str) else "".join(
                    b.get("text", "") for b in c if isinstance(b, dict))
                break

        if "T0642FAULT" in user:
            with LOCK:
                COUNT[user] = COUNT.get(user, 0) + 1
                n = COUNT[user]
            if n == 1:
                # 第一趟：正常文本 + 一个无害工具调用 → 助手正文落库（半截上下文）
                tc = [{
                    "index": 0, "id": "call_t0642_1", "type": "function",
                    "function": {"name": "bash", "arguments": "{\"命令\": \"echo t0642\"}"}
                }]
                raw = 拼([
                    帧("", None, "assistant"),
                    帧("T0642 出错前已吐出的半截文本", None),
                    帧(None, "tool_calls", None, tc),
                ]).encode('utf-8')
                self._头(len(raw))
                self.wfile.write(raw)
                self.wfile.flush()
                return
            # 第二趟：SSE 错误帧 → 客户端抛「上游错误: T0642 模拟模型故障」，驱动记 error
            raw = ("data: " + json.dumps({
                "error": {"message": "T0642 模拟模型故障", "type": "mock_error"}
            }, ensure_ascii=False) + "\n\ndata: [DONE]\n\n").encode('utf-8')
            self._头(len(raw))
            self.wfile.write(raw)
            self.wfile.flush()
            return

        text = "T0642 正常后续"
        raw = 拼([帧("", None, "assistant"), 帧(text), 帧(None, "stop")]).encode('utf-8')
        self._头(len(raw))
        self.wfile.write(raw)
        self.wfile.flush()


服务 = ThreadingHTTPServer(("127.0.0.1", 0), 处理器)
print(服务.server_address[1], flush=True)
服务.serve_forever()
'''


class _Mock:
    def __init__(self, work):
        self.capture = work / 'llm_requests.jsonl'
        self.script = work / 'mockllm.py'
        self.script.write_text(_MOCK, encoding='utf-8')
        self.proc = subprocess.Popen([sys.executable, '-u', str(self.script), str(self.capture)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding='utf-8', cwd=str(work))
        line = self.proc.stdout.readline()
        if not line or not line.strip().isdigit():
            raise RuntimeError('mock 起不来：' + (self.proc.stderr.read() or '')[-500:])
        self.port = int(line.strip())

    @property
    def endpoint(self):
        return 'http://127.0.0.1:%d/chat/completions' % self.port

    def requests(self):
        try:
            return [json.loads(x) for x in self.capture.read_text(encoding='utf-8').splitlines() if x.strip()]
        except OSError:
            return []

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

    def new_session(self, title='T0642'):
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
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0642'))
    try:
        yield p
    finally:
        if os.environ.get('T0642_KEEP'):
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


def _rows(srv, sid):
    st, db = srv.get('/api/sessions/%s' % sid)
    if st != 200:
        return []
    try:
        return json.loads(db).get('消息', [])
    except Exception:
        return []


def _assistant_rows(rows):
    return [r for r in rows if r.get('角色') == 'assistant']


def _wait_until(fn, timeout, step=0.15):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = fn()
        if last:
            return last
        time.sleep(step)
    return last


# ---------------------------------------------------------------------------
# a + b：故障轮 SSE 有 driver_error；assistant 落库 状态=failed + 失败原因 + 半截文本
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_a_b_故障轮错误帧与落库终态(srv):
    sid = srv.new_session('T0642-ab')
    st, body = srv.chat(sid, 'T0642FAULT-ab-先吐两段再断', stream=True)
    assert st == 200, (st, body[:400])

    # a. SSE 里出现 driver_error 帧
    assert 'driver_error' in body, \
        ('SSE 缺 driver_error 帧', body[:800], srv.log()[-1200:])

    # b. 错误轮落库：状态=failed + 失败原因非空 + 内容含出错前已吐出的文本
    got = _wait_until(lambda: _assistant_rows(_rows(srv, sid)), timeout=30)
    assert got, ('故障轮 assistant 没落库（错误分支提前 return 了？）',
                 _rows(srv, sid), srv.log()[-1500:])
    row = got[-1]
    assert row.get('状态') == 'failed', \
        '故障轮必须落 状态=failed：%s' % json.dumps(row, ensure_ascii=False)
    assert (row.get('失败原因') or '').strip() != '', \
        '故障轮必须落非空 失败原因：%s' % json.dumps(row, ensure_ascii=False)
    assert 'T0642 出错前已吐出的半截文本' in str(row.get('内容') or ''), \
        '故障轮内容必须含出错前已吐出的文本（上下文不能丢）：%s' % \
        json.dumps(row, ensure_ascii=False)
    print('T0642 故障轮落库记录:', json.dumps(row, ensure_ascii=False))


# ---------------------------------------------------------------------------
# c：同一会话紧接着发正常消息 → 200 且请求体带上一轮内容（上下文连续）
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_c_故障后同会话继续上下文不断(srv, llm):
    sid = srv.new_session('T0642-c')
    st, body = srv.chat(sid, 'T0642FAULT-c-先吐两段再断', stream=True)
    assert st == 200, (st, body[:400])
    assert 'driver_error' in body, body[:600]

    got = _wait_until(lambda: _assistant_rows(_rows(srv, sid)), timeout=30)
    assert got, ('故障轮 assistant 没落库', _rows(srv, sid), srv.log()[-1200:])
    failed_text = str(got[-1].get('内容') or '')

    before = len(llm.requests())
    st, body = srv.chat(sid, 'T0642 故障后继续-c', stream=False)
    assert st == 200, (st, body[:500], srv.log()[-1200:])
    reqs = llm.requests()[before:]
    assert reqs, '后续消息没打到 mock LLM'
    msgs = reqs[-1].get('messages') or []
    roles = [m.get('role') for m in msgs]
    assert 'user' in roles and 'assistant' in roles, \
        ('后续请求缺 user/assistant 角色，上下文断了', roles,
         json.dumps(reqs[-1], ensure_ascii=False)[:1200])
    # 上一轮出错前的内容必须出现在后续请求体里（非空半截内容是用户要的上下文）
    joined = json.dumps(msgs, ensure_ascii=False)
    assert failed_text and failed_text in joined, \
        ('后续请求体没带上故障轮内容', failed_text[:200], joined[:1200])
    print('T0642 故障后请求体角色序列:', roles)


# ---------------------------------------------------------------------------
# d：结构性反跑 —— 把流式错误分支改回「提前 return」→ 故障轮不再落库
# ---------------------------------------------------------------------------
def test_d_反跑_错误分支提前return则落库立红():
    src = open(SRC, 'r', encoding='utf-8').read()
    锚点 = '如果 结果 != 空 且 是字典(结果) 且 结果.获取("种类", "") == "error":'
    assert 锚点 in src, '流式错误分支锚点不见了'
    a = src.index(锚点)
    # 错误段：从锚点到 「返回 假」 结束（含记账 + 错误帧 + 关闭 + 返回）
    b = src.index('返回 假', a) + len('返回 假')
    故障段 = src[a:b]
    assert '造助手消息' in 故障段 and '增量保存' in 故障段, \
        '当前错误分支已经是提前 return（反跑失去意义）'
    # 反跑 = 把错误分支整段换回旧行为（直接投递错误帧 + 关闭 + return，不记账）
    旧段 = (锚点 + '\n'
          '        '
          '队列.投递(["error": ["message": 转字符串(结果.获取("失败", "驱动失败")), '
          '"type": "driver_error"]])\n'
          '        队列.关闭()\n'
          '        返回 假')
    坏源 = src[:a] + 旧段 + src[b:]
    assert 坏源 != src
    assert '造助手消息' not in 坏源[a:a + len(旧段)] and \
        '增量保存' not in 坏源[a:a + len(旧段)], '反跑没生效：错误分支仍在落库'
    # b 的判据仍然要求故障轮落库 —— 提前 return 则 b 必红
    本文件 = open(os.path.abspath(__file__), 'r', encoding='utf-8').read()
    assert "row.get('状态') == 'failed'" in 本文件, \
        'b 的判据被弱化过（不再要求 failed），反跑就失去意义'


# ---------------------------------------------------------------------------
# e + f：前端（node + DOM 桩，复用 tests/webui_harness.py）
# ---------------------------------------------------------------------------
_CASES_JS = r'''
const TT = global.__lhTest;

function sysRows() {
  const root = document.getElementById('messages');
  return root.children.filter(c => String(c.className).indexOf('sys') >= 0);
}
function allText() {
  return sysRows().map(r => String(r.textContent)).join('\n');
}
function assert(cond, msg) { if (!cond) throw new Error(msg); }
function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

const CASES = {
  // e：结束原因=error → 系统行含「对话未中断」，不含黑话「本轮异常结束」
  async endReasonErrorCopy() {
    const stream = global.__lhMakeSseStream([]);
    global.__lhSetFetcher(function () {
      return Promise.resolve({ ok: true, status: 200, body: stream.body });
    });
    const p = TT.sendMessage('T0642 前端文案');
    await sleep(20);
    stream.push(global.__lhSseFrame({ 种类: '统计', 结束原因: 'error' }));
    await sleep(20);
    const txt = allText();
    assert(txt.indexOf('对话未中断') >= 0, 'error 结束原因文案没说清对话未中断: ' + txt);
    assert(txt.indexOf('本轮异常结束') < 0, 'error 结束原因仍用黑话「本轮异常结束」: ' + txt);
    assert(txt.indexOf('重发') >= 0 || txt.indexOf('继续') >= 0,
      'error 文案没告诉用户可直接重发/继续: ' + txt);
    stream.push(global.__lhDONE);
    stream.end();
    await p;
  },

  // f：buildApiHistory 丢弃空 assistant，保留非空 assistant；user 不受影响
  async buildApiHistorySkipsEmptyAssistant() {
    const list = [
      { 角色: 'user', 内容: '问一句' },
      { 角色: 'assistant', 内容: '' },
      { 角色: 'assistant', 内容: '   ' },
      { 角色: 'assistant', 内容: '半截输出也要留' },
      { 角色: 'assistant', 内容: null },
      { 角色: 'user', 内容: '再问一句' }
    ];
    const out = TT.buildApiHistory(list);
    assert(Array.isArray(out), 'buildApiHistory 应返回数组');
    const roles = out.map(function (m) { return m.role; }).join(',');
    assert(roles === 'user,assistant,user', '角色序列应为 user,assistant,user，实际: ' + roles);
    const contents = out.map(function (m) { return m.content; });
    assert(contents.indexOf('半截输出也要留') >= 0, '非空半截 assistant 必须保留');
    assert(contents.indexOf('') < 0, '空 assistant 必须丢弃');
  }
};
'''


def test_e_前端错误文案(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, 'endReasonErrorCopy')
    assert rc == 0, ('error 文案用例失败', out[-1200:], err[-1200:])


def test_f_前端buildApiHistory过滤空assistant(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, 'buildApiHistorySkipsEmptyAssistant')
    assert rc == 0, ('buildApiHistory 用例失败', out[-1200:], err[-1200:])
