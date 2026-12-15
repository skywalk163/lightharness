# -*- coding: utf-8 -*-
"""T-0882：自定义模型用量与上下文统计恒为 0 —— 流式 usage 请求 + 无 usage 兜底。

现场：0.104（FreeBSD）上跑 lightharness，聊天底部「Token 用量」与「上下文」都是 0；
0.88 上同一功能正常。差异是 0.104 上挂的是用户自建的 shengsuanyun 自定义供应商
（openai-completions），而本仓请求体从来没下发 `stream_options.include_usage`，
OpenAI 兼容上游流式默认不回 usage → 整轮零用量 → 统计帧全 0。

本文件钉死四件事（对齐任务书 §4）：
 1. mock 上游收到的请求体带 `stream_options.include_usage == true`；
 2. 上游回 usage → 统计帧 累计输入/累计输出/上下文占用/上下文使用率 与上报一致，
    占用口径 = prompt_tokens（真实值优先）；
 3. 上游**省略** usage → 不报错、统计帧仍非 0，占用口径 = 估算（不冒充 prompt_tokens）；
 4. 走自定义供应商（providers.json + provider-keys.json，T-0880 路由）一轮同样正常。

做法照 tests/test_T0570_计量链路.py：真起 examples/运行Web服务器.light + 本地 mock 上游，
请求走真实流式 SSE，解析尾帧统计事件。另外补两条纯逻辑判据（宽容解析 / 估算定价），
保证「换了个供应商就记 0」的两个根因都有人守。
"""
import json
import os
import pathlib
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
TOKEN = 't0882-token'
BOOT_TIMEOUT = 300
CUSTOM_MODEL = 'shengsuanyun-test-model'
PROVIDER = 'shengsuanyun'

pytestmark = pytest.mark.timeout(1500)


def _env():
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE',
                        'HARNESS_WEB_TOKEN', 'HARNESS_ENDPOINT', 'HARNESS_API_KEY',
                        'HARNESS_MODEL', 'HARNESS_MODEL_CONTEXT_WINDOW', 'HARNESS_MAX_STEPS')}
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


# ---------------------------------------------------------------------------
# 脚本化 mock 上游（OpenAI 兼容 SSE）
#   · 记住每个请求体（/records 取回，断言 stream_options 与路由）；
#   · user 文本含「无用量」→ **不**发 usage 帧（模拟 shengsuanyun 这类不回 usage 的上游）；
#   · 否则在 [DONE] 前发一帧 choices:[] + usage（openai 兼容 include_usage 的形态）。
# ---------------------------------------------------------------------------
_MOCK = r'''
import json
import math
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

RECORDS = []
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
        want = (q.get("model") or [""])[0]
        with LOCK:
            rows = list(RECORDS)
        if want:
            rows = [r for r in rows if r.get("model") == want]
        self._send_json({"records": rows})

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
        # 「拒绝用量字段」的老网关：去掉 stream_options 后照旧流式，但也就不回 usage 了
        #   —— 真实端点正是这样（不支持 include_usage 就没有尾帧 usage）。
        no_usage = ("无用量" in user) or ("拒绝用量字段" in user)
        # 模拟「端点不认 stream_options 字段」的老网关：见到该字段直接 400
        if "拒绝用量字段" in user and body.get("stream_options") is not None:
            with LOCK:
                RECORDS.append({"model": body.get("model"), "path": self.path,
                                "stream": body.get("stream"),
                                "stream_options": body.get("stream_options"),
                                "user": user, "prompt_tokens": prompt,
                                "reported_usage": False, "rejected": True})
            raw = b'{"error":{"message":"unknown field stream_options"}}'
            self.send_response(400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        with LOCK:
            RECORDS.append({"model": body.get("model"), "path": self.path,
                            "stream": body.get("stream"),
                            "stream_options": body.get("stream_options"),
                            "user": user, "prompt_tokens": prompt,
                            "reported_usage": (not no_usage)})
        text = "回显：" + user[:40]
        chunks = [
            {"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
        ]
        if not no_usage:
            chunks.append({"choices": [], "usage": usage})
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
        self.script = work / 'mockllm_t0882.py'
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

    @property
    def base_v1(self):
        return 'http://127.0.0.1:%d/v1' % self.port

    def records(self, model=None):
        url = 'http://127.0.0.1:%d/records' % self.port
        if model:
            url += '?model=' + urllib.parse.quote(model, safe='')
        with urllib.request.urlopen(url, timeout=10) as r:
            return json.loads(r.read().decode('utf-8'))['records']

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
            'HARNESS_ROOT': str(work), 'HARNESS_WEB_LIFETIME': '1800',
            'HARNESS_WEB_MOCK': '0',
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

    def chat_stream(self, sid, text, model=None, timeout=300):
        """真流式一轮：返回 (状态码, 帧列表, 原始响应体)。"""
        payload = {'messages': [{'role': 'user', 'content': text}],
                   'stream': True, 'session_id': sid}
        if model:
            payload['model'] = model
        req = urllib.request.Request(
            'http://127.0.0.1:%d/v1/chat/completions' % self.port,
            data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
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

    def api(self, path, obj):
        req = urllib.request.Request(
            'http://127.0.0.1:%d%s%stoken=%s' % (self.port, path,
                                                '&' if '?' in path else '?', TOKEN),
            data=json.dumps(obj, ensure_ascii=False).encode('utf-8'),
            method='POST', headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return resp.status, resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8', 'replace')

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
    assert hits, '流里没有统计帧（记账/推流断了）：%s' % json.dumps(
        frames, ensure_ascii=False)[-1500:]
    return hits[-1]


@pytest.fixture(scope='module')
def work():
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0882'))
    try:
        yield p
    finally:
        if os.environ.get('T0882_KEEP'):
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
# 判据 1：请求体必须显式索要 usage
# ---------------------------------------------------------------------------
def test_请求体带stream_options(srv, llm):
    status, frames, raw = srv.chat_stream('t0882-req', '第一轮 请求体口径')
    assert status == 200, '流式接口应 200（实际 %s）：%s' % (status, raw[-800:])
    recs = llm.records('mock')
    assert recs, 'mock 上游没收到任何请求'
    body = recs[-1]
    assert body['stream'] is True, body
    opts = body['stream_options']
    assert isinstance(opts, dict), '请求体没有 stream_options（上游不会回 usage）：%s' % body
    assert opts.get('include_usage') is True, 'stream_options.include_usage 必须是 true：%s' % opts


# ---------------------------------------------------------------------------
# 判据 2：上游回 usage → 真实值优先，占用口径仍是 prompt_tokens
# ---------------------------------------------------------------------------
def test_带usage统计非零且标真实口径(srv, llm):
    status, frames, raw = srv.chat_stream('t0882-usage', '第二轮 有用量')
    assert status == 200, raw[-800:]
    st = _stat(frames)
    prompt = llm.records('mock')[-1]['prompt_tokens']
    assert st['本轮输入'] == prompt, '输入桶应等于上游上报 prompt：帧=%s 上报=%s' % (
        st['本轮输入'], prompt)
    assert st['本轮输出'] == 12, '输出桶应等于上游上报 completion：%s' % st
    assert st['累计输入'] > 0 and st['累计输出'] > 0, '累计仍为 0：%s' % st
    # 上下文占用 = 最新一条真实 prompt 总量
    assert abs(float(st['上下文占用']) - prompt) / float(prompt) < 0.05, \
        '上下文占用偏离真实 prompt：帧=%s 上报=%s' % (st['上下文占用'], prompt)
    assert st['占用口径'] == 'prompt_tokens', '有真实 usage 时口径不许标估算：%s' % st['占用口径']
    assert st['用量口径'] == '真实', '有真实 usage 时用量口径应为真实：%s' % st.get('用量口径')
    assert float(st['上下文使用率']) > 0, '上下文使用率仍为 0：%s' % st
    print('T0882 真实用量统计帧=' + json.dumps(st, ensure_ascii=False, sort_keys=True))


# ---------------------------------------------------------------------------
# 判据 3：上游不给 usage → 不报错、非 0、口径标「估算」
# ---------------------------------------------------------------------------
def test_无usage走估算兜底(srv, llm):
    status, frames, raw = srv.chat_stream('t0882-nousage', '第三轮 无用量 上游不回usage')
    assert status == 200, '上游缺 usage 时整轮不许报错：%s' % raw[-800:]
    st = _stat(frames)
    assert llm.records('mock')[-1]['reported_usage'] is False, 'mock 用例自身没走无 usage 分支'
    assert st['本轮输入'] > 0, '无 usage 时 本轮输入 仍为 0（兜底没生效）：%s' % st
    assert st['本轮输出'] > 0, '无 usage 时 本轮输出 仍为 0（兜底没生效）：%s' % st
    assert st['累计输入'] > 0 and st['累计输出'] > 0, '累计仍为 0：%s' % st
    assert st['上下文占用'] > 0, '上下文占用仍为 0：%s' % st
    assert float(st['上下文使用率']) > 0, '上下文使用率仍为 0：%s' % st
    # 口径必须可区分：估算不许冒充 prompt_tokens
    assert st['占用口径'] == '估算', '无 usage 时占用口径必须标估算：%s' % st['占用口径']
    assert st['用量口径'] == '估算', '无 usage 时用量口径必须标估算：%s' % st.get('用量口径')
    print('T0882 估算兜底统计帧=' + json.dumps(st, ensure_ascii=False, sort_keys=True))


# ---------------------------------------------------------------------------
# 判据 4：自定义供应商（T-0880 路由）整条链路同样有效
# ---------------------------------------------------------------------------
def test_自定义供应商链路同样记账(srv, llm):
    add = {'provider': PROVIDER, 'baseURL': llm.base_v1, 'api': 'openai-completions',
           'apiKey': 'sk-t0882', '显示名': 'T0882 自定义供应商',
           'models': [CUSTOM_MODEL], '设为当前': False}
    status, body = srv.api('/api/settings/providers', add)
    assert status == 200, body[-1000:]

    status, frames, raw = srv.chat_stream('t0882-custom', '第四轮 自定义供应商', model=CUSTOM_MODEL)
    assert status == 200, raw[-1000:]
    recs = llm.records(CUSTOM_MODEL)
    assert recs, 'mock 上游没收到自定义模型请求（路由没走通）：%s' % body[-500:]
    assert recs[-1]['stream_options'].get('include_usage') is True, \
        '自定义供应商请求体缺 stream_options.include_usage：%s' % recs[-1]
    st = _stat(frames)
    assert st['本轮输入'] > 0 and st['本轮输出'] > 0, \
        '自定义供应商链路统计仍为 0：%s' % json.dumps(st, ensure_ascii=False)
    prompt = recs[-1]['prompt_tokens']
    assert abs(float(st['上下文占用']) - prompt) / float(prompt) < 0.05, \
        '自定义供应商上下文占用偏离真实 prompt：帧=%s 上报=%s' % (st['上下文占用'], prompt)
    assert st['占用口径'] == 'prompt_tokens', st['占用口径']
    print('T0882 自定义供应商统计帧=' + json.dumps(st, ensure_ascii=False, sort_keys=True))


# ---------------------------------------------------------------------------
# 纯逻辑判据 A：翻译用量 / 翻译流 的宽容解析（不抛错、别名可用、残缺帧不覆盖真值）
# ---------------------------------------------------------------------------
_片段解析 = r'''
从 客户端 导入 翻译用量, 翻译流

段落 主程序:
  设 甲 为 翻译用量(["input_tokens": 30, "output_tokens": 7])
  打印("别名输入=" + 转字符串(甲["输入"]))
  打印("别名输出=" + 转字符串(甲["输出"]))
  打印("别名总计=" + 转字符串(甲["totalTokens"]))
  打印("空用量=" + 转字符串(翻译用量(空) == 空))
  打印("空值帧=" + 转字符串(翻译用量(["prompt_tokens": 空, "completion_tokens": 空]) == 空))
  打印("非字典=" + 转字符串(翻译用量("nope") == 空))
  设 载荷表 为 ["{\"choices\":[{\"index\":0,\"delta\":{\"content\":\"你好\"}}]}",
    "{\"choices\":[],\"usage\":{\"input_tokens\":11,\"output_tokens\":3}}",
    "{\"choices\":[],\"usage\":null}",
    "[DONE]"]
  设 块表 为 翻译流(载荷表)
  设 用量块 为 空
  遍历 块 之 块表:
    如果 块["type"] == "usage":
      设 用量块 为 块
  打印("有用量块=" + 转字符串(用量块 != 空))
  如果 用量块 != 空:
    打印("用量块输入=" + 转字符串(用量块["usage"]["输入"]))
    打印("用量块输出=" + 转字符串(用量块["usage"]["输出"]))
'''


def test_纯逻辑_翻译用量宽容解析(tmp_path):
    f = tmp_path / 'probe_t0882_parse.light'
    f.write_text(_片段解析, encoding='utf-8')
    p = subprocess.run([sys.executable, RUNNER, str(f)], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=180,
                       cwd=str(tmp_path), env=_env())
    assert p.returncode == 0, '片段执行失败 rc=%s\n%s\n%s' % (
        p.returncode, p.stdout[-2000:], p.stderr[-2000:])
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    assert kv.get('别名输入') == '30', p.stdout
    assert kv.get('别名输出') == '7', p.stdout
    assert kv.get('别名总计') == '37', p.stdout
    for key in ('空用量', '空值帧', '非字典', '有用量块'):
        assert kv.get(key) == 'True', '%s 期望 True：%s' % (key, p.stdout)
    assert kv.get('用量块输入') == '11', p.stdout
    assert kv.get('用量块输出') == '3', p.stdout


# ---------------------------------------------------------------------------
# 纯逻辑判据 B：估算兜底定价（输入随消息/工具增长，输出与回复文本挂钩，带估算标记）
# ---------------------------------------------------------------------------
_片段估算 = r'''
从 代理 导入 步骤用量为空, 估造步骤用量

段落 主程序:
  打印("空=" + 转字符串(步骤用量为空(空)))
  打印("零=" + 转字符串(步骤用量为空(["输入": 0, "输出": 0])))
  打印("有=" + 转字符串(步骤用量为空(["输入": 12, "输出": 3])))
  设 短消息 为 [["role": "user", "content": [["type": "text", "text": "hi"]]]]
  设 长消息 为 [["role": "user", "content": [["type": "text", "text": "请把 FreeBSD 上 lightharness 的部署步骤完整讲一遍"]]]]
  设 回复 为 [["type": "text", "text": "好的，先装 python，再跑 运行.py。"]]
  设 工具 为 [["type": "function", "function": ["name": "bash", "description": "执行命令"]]]
  设 短 为 估造步骤用量(短消息, 回复, [])
  设 长 为 估造步骤用量(长消息, 回复, [])
  设 带工具 为 估造步骤用量(短消息, 回复, 工具)
  打印("短输入=" + 转字符串(短["输入"]))
  打印("长输入=" + 转字符串(长["输入"]))
  打印("工具输入=" + 转字符串(带工具["输入"]))
  打印("估算标记=" + 转字符串(短["估算"]))
  打印("输出正=" + 转字符串(短["输出"] > 0))
'''


def test_纯逻辑_估算兜底定价(tmp_path):
    f = tmp_path / 'probe_t0882_estimate.light'
    f.write_text(_片段估算, encoding='utf-8')
    p = subprocess.run([sys.executable, RUNNER, str(f)], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=180,
                       cwd=str(tmp_path), env=_env())
    assert p.returncode == 0, '片段执行失败 rc=%s\n%s\n%s' % (
        p.returncode, p.stdout[-2000:], p.stderr[-2000:])
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    assert kv.get('空') == 'True' and kv.get('零') == 'True' and kv.get('有') == 'False', p.stdout
    assert int(kv.get('短输入', '0')) > 0, p.stdout
    assert int(kv.get('长输入', '0')) > int(kv.get('短输入', '0')), '输入估算不随消息增长：%s' % p.stdout
    assert int(kv.get('工具输入', '0')) > int(kv.get('短输入', '0')), '工具 schema 没计价：%s' % p.stdout
    assert kv.get('估算标记') == 'True', p.stdout
    assert kv.get('输出正') == 'True', p.stdout


# ---------------------------------------------------------------------------
# 判据 5（放最后）：端点不认 stream_options → 自动关掉重试一次，仍能出数
#   现场风险：用户装的老网关/代理一见到未知字段就 400。宁可少一次真实 usage，
#   也不能让整轮聊天直接失败 —— 回退后走估算兜底，口径照实标「估算」。
# ---------------------------------------------------------------------------
def test_端点拒绝stream_options时自动回退(srv, llm):
    before = len(llm.records('mock'))
    status, frames, raw = srv.chat_stream('t0882-reject', '第五轮 拒绝用量字段 老网关')
    assert status == 200, '端点拒绝 stream_options 时整轮不许失败：%s' % raw[-800:]
    recs = llm.records('mock')[before:]
    assert len(recs) >= 2, '应发生一次「带 stream_options 被拒 → 去掉重发」：%s' % recs
    assert recs[0].get('rejected') is True, '首个请求应带 stream_options 并被 400：%s' % recs[0]
    assert recs[-1]['stream_options'] is None, '重发的请求必须去掉 stream_options：%s' % recs[-1]
    st = _stat(frames)
    assert st['本轮输入'] > 0 and st['本轮输出'] > 0, \
        '回退后的估算兜底没生效：%s' % json.dumps(st, ensure_ascii=False)
    assert st['占用口径'] == '估算', '回退链路没有真实 usage，口径必须标估算：%s' % st['占用口径']
    print('T0882 回退链路统计帧=' + json.dumps(
        {k: st[k] for k in ('本轮输入', '本轮输出', '占用口径', '用量口径')}, ensure_ascii=False))
