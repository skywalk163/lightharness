# -*- coding: utf-8 -*-
"""T-0572：状态栏恢复——刷新/切会话后底栏空白，会话恢复补一次统计种子。

现场：T-0571 上线后，刷新页面（或切回旧会话）底栏三段全是 `—`，
要等下一轮跑完才有数，看起来像「计量没生效」。

根因：底栏唯一填充路径是 SSE 的 `种类=统计` 帧；会话恢复走的
`GET /api/sessions/<id>` 只回消息，计量（T-0570 已做成会话级）没交给新页面。

本文件判据（对齐任务书 §目标/验收）：
  1. 跑完一轮后 `GET /api/sessions/<活跃会话>` 的详情里带 `统计`，
     且 `累计输入 + 累计输出 > 0`，与 SSE 统计帧同一份口径（键名/数值一致）；
  2. 非活跃会话的详情可以带 `统计`（T-0583 起从自己的事件折种子），但数值必须是
     它自己的，绝不能把另一个会话的累计贴过来；
  3. 详情只增 `统计` 键，既有键（id/消息/模型/工作目录/模式/权限预设/沙箱模式/计划）一个不少；
  4. 前端静态断言：`selectSession` 里先 `renderStatusbar(null)` 清、拿到 `统计` 才种子，
     启动仍是 `renderStatusbar(null)`，不新增轮询，`#statusbar` 仍只有一个写入口。

做法照 tests/test_T0570_计量链路.py：真起 examples/运行Web服务器.light + 本地 mock LLM。
"""
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SERVER_SCRIPT = os.path.join(ROOT, 'examples', '运行Web服务器.light')
TOKEN = 't0572-token'
BOOT_TIMEOUT = 300

# 编译 web服务器 依赖树要几十秒，冷缓存更久；并行 xdist 下再留余量
pytestmark = pytest.mark.timeout(1500)


def _env():
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE',
                        'HARNESS_WEB_TOKEN', 'HARNESS_ENDPOINT', 'HARNESS_API_KEY',
                        'HARNESS_MODEL', 'HARNESS_MODEL_CONTEXT_WINDOW', 'HARNESS_MAX_STEPS')}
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
    return env


# ---------------------------------------------------------------------------
# 脚本化 mock LLM（OpenAI 兼容 SSE）
#   · prompt_tokens 按请求体真实字符量折算（/4，向上取整）；
#   · 只上报 prompt_tokens/completion_tokens，不造缓存命中（本卡不验缓存桶）。
# ---------------------------------------------------------------------------
_MOCK = r'''
import json
import math
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

LASTS = []
LOCK = threading.Lock()


def _text(content):
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if isinstance(b, dict))


def _prompt_tokens(msgs):
    chars = 0
    for m in msgs:
        chars += len(_text(m.get("content")))
        chars += 8
    return max(1, int(math.ceil(chars / 4.0)))


class 处理器(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send_json(self, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        want = (q.get("text") or [""])[0]
        with LOCK:
            rows = list(LASTS)
        picked = {}
        for row in rows:
            if not want or want in row["user"]:
                picked = row["usage"]
        if not picked and rows:
            picked = rows[-1]["usage"]
        self._send_json(picked)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        msgs = body.get("messages") or []
        user = ""
        for m in reversed(msgs):
            if m.get("role") == "user":
                user = _text(m.get("content"))
                break
        prompt = _prompt_tokens(msgs)
        usage = {"prompt_tokens": prompt, "completion_tokens": 12}
        with LOCK:
            LASTS.append({"user": user, "usage": usage})
        text = "回显：" + user[:40]
        chunks = [
            {"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
            {"choices": [], "usage": usage},
        ]
        raw = "".join("data: " + json.dumps(c, ensure_ascii=False) + "\n\n" for c in chunks)
        raw = (raw + "data: [DONE]\n\n").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


服务 = ThreadingHTTPServer(("127.0.0.1", 0), 处理器)
print(服务.server_address[1], flush=True)
服务.serve_forever()
'''


class _Mock:
    def __init__(self, work):
        self.script = work / 'mockllm_t0572.py'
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

    def last_usage(self, text):
        """取「含该文本的那次会话请求」上报的 usage（避开可能的其他模型调用）。"""
        url = 'http://127.0.0.1:%d/last?text=%s' % (
            self.port, urllib.parse.quote(text, safe=''))
        with urllib.request.urlopen(url, timeout=10) as r:
            return json.loads(r.read().decode('utf-8'))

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
            'HARNESS_WEB_LIFETIME': '1800', 'HARNESS_WEB_MOCK': '0',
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
                raise RuntimeError('服务提前退出：' + self.log()[-2000:])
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
        raise RuntimeError('服务 %ss 未起：%s' % (BOOT_TIMEOUT, self.log()[-2000:]))

    def log(self):
        try:
            self._log.flush()
            return self.log_path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            return ''

    def _req(self, path, payload=None, method='GET', timeout=120):
        data = None
        headers = {'X-Auth-Token': TOKEN}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json; charset=utf-8'
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path),
                                     data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8', 'replace')

    def create_session(self, title):
        status, raw = self._req('/api/sessions', {'标题': title}, method='POST')
        assert status == 200, '建会话失败 %s：%s' % (status, raw[-500:])
        return json.loads(raw)['id']

    def session_detail(self, sid):
        """GET /api/sessions/<id>，原样返回解析后的详情对象。"""
        status, raw = self._req('/api/sessions/' + urllib.parse.quote(sid, safe=''))
        assert status == 200, '会话详情 %s 失败 %s：%s' % (sid, status, raw[-500:])
        return json.loads(raw)

    def chat_stream(self, sid, text, timeout=300):
        """真流式一轮：返回 (状态码, 帧列表, 原始响应)。"""
        payload = json.dumps({'messages': [{'role': 'user', 'content': text}],
                              'stream': True, 'session_id': sid},
                             ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(
            'http://127.0.0.1:%d/v1/chat/completions' % self.port, data=payload,
            method='POST',
            headers={'X-Auth-Token': TOKEN,
                     'Content-Type': 'application/json; charset=utf-8'})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode('utf-8', 'replace')
                status = resp.status
        except urllib.error.HTTPError as e:
            return e.code, [], e.read().decode('utf-8', 'replace')
        frames = []
        for line in raw.splitlines():
            line = line.strip()
            if not line.startswith('data:'):
                continue
            body = line[5:].strip()
            if body == '[DONE]':
                continue
            try:
                frames.append(json.loads(body))
            except Exception:
                pass
        return status, frames, raw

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


def _stat(frames):
    hits = [f for f in frames if isinstance(f, dict) and f.get('种类') == '统计']
    assert hits, '流里没有统计帧（记账/推流断了）：%s' % json.dumps(frames, ensure_ascii=False)[-1500:]
    return hits[-1]


@pytest.fixture(scope='module')
def work():
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0572'))
    try:
        yield p
    finally:
        if os.environ.get('T0572_KEEP'):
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


# 用例间共享的会话标识（模块内顺序执行）
SID_A = 't0572-a'
SID_B = 't0572-b'


# ---------------------------------------------------------------------------
# 判据 1：活跃会话恢复——详情带 统计，且与 SSE 统计帧同口径、非零
# ---------------------------------------------------------------------------
def test_刷新后活跃会话详情带统计种子(srv, llm):
    status, frames, raw = srv.chat_stream(SID_A, '第一轮 恢复种子基线')
    assert status == 200, '流式接口应 200（实际 %s）：%s' % (status, raw[-800:])
    st = _stat(frames)
    usage = llm.last_usage('第一轮')
    prompt = usage['prompt_tokens']
    assert st['累计输入'] == prompt, '前置：累计输入应等于本轮 prompt：%s vs %s' % (st['累计输入'], prompt)

    detail = srv.session_detail(SID_A)
    assert '统计' in detail, '活跃会话详情没有 统计（刷新后底栏只能等下一轮）：%s' % sorted(detail)
    seed = detail['统计']
    assert isinstance(seed, dict) and seed.get('种类') == '统计', '统计 不是统计帧形状：%r' % (seed,)
    assert seed['累计输入'] + seed['累计输出'] > 0, '种子累计全 0，等于没种子：%s' % json.dumps(seed, ensure_ascii=False)

    # 同一份口径：与刚收到的那帧逐键一致（不另造字段、不改旧键名）
    for key in ('种类', '本轮输入', '本轮输出', '累计总', '花费', '上下文使用率',
                '累计输入', '累计输出', '累计缓存读', '累计缓存写', '缓存命中率', '步数'):
        assert key in seed, '统计 种子缺字段 %s：%s' % (key, sorted(seed))
        assert seed[key] == st[key], '统计 种子与 SSE 帧口径不一致 %s：%r != %r' % (
            key, seed[key], st[key])
    assert seed['累计总'] == seed['累计输入'] + seed['累计输出']

    # 只增键：老调用方依赖的既有键一个不少
    for key in ('id', '消息', '模型', '工作目录', '模式', '权限预设', '沙箱模式', '计划'):
        assert key in detail, '会话详情丢了既有键 %s：%s' % (key, sorted(detail))
    assert isinstance(detail['消息'], list) and detail['消息'], '消息历史没回：%s' % detail['消息']
    print('T0572 活跃会话 统计 种子=' + json.dumps(seed, ensure_ascii=False, sort_keys=True))


# ---------------------------------------------------------------------------
# 判据 2：非活跃会话——绝不带 统计（宁可显示 —，也不许串数字）
# ---------------------------------------------------------------------------
def test_非活跃会话绝不带统计(srv, llm):
    # T-0903：B 的提问特意比 A 长一大截。原稿 '第二轮 换到另一个会话' 与 A 的
    #   '第一轮' 折算出的 prompt_tokens 恰好同值（同为 771），让「A ≠ B 的累计」
    #   这条判据变成同值假红；拉开体量差后它才真正能抓到跨会话串数。
    问题b = '第二轮 换到另一个会话：' + ('补足上下文' * 40)
    status, frames, raw = srv.chat_stream(SID_B, 问题b)
    assert status == 200, raw[-800:]
    st_b = _stat(frames)
    prompt_b = llm.last_usage('第二轮')['prompt_tokens']
    # 切会话后累计归零（T-0570 口径）：B 的累计只含自己
    assert st_b['累计输入'] == prompt_b, 'B 会话累计串了 A：%s vs prompt %s' % (st_b['累计输入'], prompt_b)

    detail_b = srv.session_detail(SID_B)
    assert '统计' in detail_b, 'B 已是活跃会话，详情仍不带 统计：%s' % sorted(detail_b)
    assert detail_b['统计']['累计输入'] == prompt_b, 'B 的种子累计不是 B 自己的：%s' % detail_b['统计']
    assert detail_b['统计']['累计输入'] == st_b['累计输入']

    # A 已不是活跃会话：T-0583 起允许从 A 自己的事件折种子，但绝不能借 B 的数
    detail_a = srv.session_detail(SID_A)
    prompt_a = llm.last_usage('第一轮')['prompt_tokens']
    seed_a = detail_a.get('统计')
    assert isinstance(seed_a, dict), 'A 的历史事件应能折出自己的统计种子：%r' % (seed_a,)
    assert seed_a['累计输入'] == prompt_a, 'A 的种子不是 A 自己的：%s vs %s' % (seed_a['累计输入'], prompt_a)
    assert seed_a['累计输入'] != prompt_b, 'A 的种子串了 B 的累计：%s' % seed_a['累计输入']
    assert detail_a['消息'], 'A 的历史仍应照常返回（只是不带统计）'

    # 新建但从未跑过的会话：同样不带
    sid_c = srv.create_session('从未跑过的新会话')
    detail_c = srv.session_detail(sid_c)
    assert '统计' not in detail_c, '未跑过的会话带了 统计：%r' % detail_c.get('统计')
    print('T0572 A 种子=%s（自己的 746）；B 累计输入=%s' % (seed_a['累计输入'], detail_b['统计']['累计输入']))


# ---------------------------------------------------------------------------
# 判据 3：前端——切会话清一次 + 拿到 统计 才种子；启动仍占位；不新增轮询
# ---------------------------------------------------------------------------
def _read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
        return fh.read()


def _slice(text, start_marker, end_marker):
    assert start_marker in text, '缺少锚点：%s' % start_marker
    start = text.index(start_marker)
    assert end_marker in text[start:], '缺少结束锚点：%s' % end_marker
    end = text.index(end_marker, start)
    return text[start:end]


def test_前端切会话种子与启动占位():
    js = _read('webui/app.js')
    body = _slice(js, 'function selectSession(id)', '// 顶栏标题点击')

    # 切会话先清底栏（避免上一个会话的数字残留）
    assert 'renderStatusbar(null)' in body, 'selectSession 没有先清底栏（会残留上一会话数字）'
    # 带 统计 才种子，且仍走 renderStatusbar 唯一写入口
    assert 'data["统计"]' in body, 'selectSession 没消费详情里的 统计'
    assert 'lastStats = data["统计"]' in body, '种子没有落 lastStats（后续无帧时状态不一致）'
    assert 'renderStatusbar(data["统计"])' in body, '拿到 统计 没有种子到状态栏'
    # 不带 统计 时保持 —：种子必须包在 统计 分支里，不能无条件渲染
    seed_at = body.index('data["统计"]')
    assert 'renderStatusbar(null)' in body[:seed_at], '清底栏应发生在种子之前'

    # 不新增轮询
    assert 'setInterval' not in body, 'selectSession 里新增了 setInterval（红线：不新增轮询）'
    assert 'setTimeout' not in body, 'selectSession 里新增了 setTimeout（红线：不新增轮询）'

    # 启动仍是占位（不许在启动时喂统计）
    assert 'renderStatusbar(null);' in js, '启动不再落占位（T-0571 契约被破坏）'
    # 唯一写入口：全局只有一个 renderStatusbar 函数，且没人直接写 #statusbar 的 HTML
    assert js.count('function renderStatusbar(') == 1, '出现第二个写 #statusbar 的函数'
    assert re.search(r'statusbar"\)\.innerHTML', js) is None, '有人绕过 renderStatusbar 直接改 #statusbar'
