# -*- coding: utf-8 -*-
"""T-0570：计量链路（流式路径补记账 + 缓存四桶 + 会话级累计）。

现场：WebUI 顶栏长期 `in 0 out 0 ｜ 缓存 0`，升级后依旧。
根因不是显示层，是**流式路径根本没记账**，且缓存桶在代理汇总时被丢掉。

本文件判据（对齐任务书 §5）：
  1. 流式两轮：第一轮后统计帧 `本轮输入 > 0 且 本轮输出 > 0`；
  2. 第二轮后 `本轮缓存读 > 0`，缓存命中率落在 0~100；
  3. `上下文占用 ≈ 请求体 prompt 总量`（误差 < 5%；mock 精确构造并回报 prompt_tokens）；
  4. 切会话后 `累计输入` 归零（== 本轮输入），`本轮输入` 不串上一轮；
  5. 统计帧旧 6 键（种类/本轮输入/本轮输出/累计总/花费/上下文使用率）一个不少。

做法照 tests/test_T0490_继续排队可见.py：真起 examples/运行Web服务器.light + 本地 mock LLM，
请求走**流式**（stream=True），解析 SSE 尾帧里的统计事件。另加一个纯逻辑片段判据
（令牌计量器四桶/命中率/重置累计），保证桶口径不靠 E2E 猜。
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
TOKEN = 't0570-token'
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
#   · prompt_tokens 按请求体真实字符量折算（/4，向上取整），/last 回报给用例核对占用；
#   · 第二轮（user 文本含「缓存」）上报 prompt_cache_hit_tokens = 60% × prompt，
#     使「输入 = prompt − 命中」的最小输入桶 + 缓存读桶真正非 0；
#   · 不报 prompt_cache_miss_tokens：DeepSeek 口径里 miss = prompt − 命中，
#     同时上报会让「输入 + 缓存读 + 缓存写」重复计一次，反而不等于 prompt 总量。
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
        hit = int(prompt * 0.6) if "缓存" in user else 0
        usage = {"prompt_tokens": prompt, "completion_tokens": 12}
        if hit > 0:
            usage["prompt_cache_hit_tokens"] = hit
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
        self.script = work / 'mockllm_t0570.py'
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

    def chat_stream(self, sid, text, timeout=300):
        """真流式一轮：返回 (状态码, 帧列表)。统计帧取最后一个 种类=统计 的帧。"""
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
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0570'))
    try:
        yield p
    finally:
        if os.environ.get('T0570_KEEP'):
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
# 判据 1/3：流式第一轮——本轮输入/输出必须非 0，且占用 = prompt 总量
# ---------------------------------------------------------------------------
def test_流式第一轮记账(srv, llm):
    sid = 't0570-a'
    status, frames, raw = srv.chat_stream(sid, '第一轮 记账基线')
    assert status == 200, '流式接口应 200（实际 %s）：%s' % (status, raw[-800:])
    st = _stat(frames)
    usage = llm.last_usage('第一轮')
    prompt = usage['prompt_tokens']

    # 决定性判据：流式路径记账后，顶栏的 in/out 不再恒 0
    assert st['本轮输入'] > 0, '流式路径仍未记账（本轮输入=0）：%s' % json.dumps(st, ensure_ascii=False)
    assert st['本轮输出'] > 0, '本轮输出=0，流式未记账：%s' % json.dumps(st, ensure_ascii=False)
    # 输入桶 = prompt − 命中（本轮无命中 → 等于 prompt）
    assert st['本轮输入'] == prompt, '输入桶口径不对：帧=%s mock prompt=%s' % (st['本轮输入'], prompt)
    assert st.get('本轮缓存读') == 0 and st.get('本轮缓存写') == 0, '首轮缓存桶应为 0：%s' % st
    assert st.get('缓存命中率') == 0, '首轮命中率应为 0：%s' % st
    assert st.get('步数', 0) >= 1, '统计帧缺 步数：%s' % st

    # 上下文占用 = 真实 prompt 总量（误差 < 5%）
    occ = float(st['上下文占用'])
    assert abs(occ - prompt) / float(prompt) < 0.05, '上下文占用 %s 偏离 prompt %s 超过 5%%' % (occ, prompt)
    assert st['占用口径'] == 'prompt_tokens', '占用口径应仍标 prompt_tokens：%s' % st['占用口径']

    # 旧 6 键一个不少（老前端/老测试依赖）
    for key in ('种类', '本轮输入', '本轮输出', '累计总', '花费', '上下文使用率'):
        assert key in st, '统计帧丢了既有键 %s：%s' % (key, sorted(st))
    assert st['种类'] == '统计' and st['累计总'] == st['本轮输入'] + st['本轮输出'], st
    print('T0570 第一轮统计帧=' + json.dumps(st, ensure_ascii=False, sort_keys=True))


# ---------------------------------------------------------------------------
# 判据 2/3/4：流式第二轮——缓存桶真的非 0、命中率 0~100、累计会话级
# ---------------------------------------------------------------------------
def test_流式第二轮缓存桶与非累计(srv, llm):
    sid = 't0570-a'
    status, frames, raw = srv.chat_stream(sid, '第二轮 请走缓存')
    assert status == 200, raw[-800:]
    st = _stat(frames)
    usage = llm.last_usage('第二轮')
    prompt = usage['prompt_tokens']
    hit = usage.get('prompt_cache_hit_tokens', 0)
    assert hit > 0, 'mock 没造出缓存命中（用例自身问题）：%s' % usage

    assert st['本轮缓存读'] > 0, '缓存读桶被丢（统计帧仍是 0）：%s' % json.dumps(st, ensure_ascii=False)
    assert st['本轮缓存读'] == hit, '缓存读 != 上报命中：帧=%s wire=%s' % (st['本轮缓存读'], hit)
    assert st['本轮输入'] == prompt - hit, '输入桶应为 prompt−命中：帧=%s 期望=%s' % (st['本轮输入'], prompt - hit)
    pct = float(st['缓存命中率'])
    assert 0 <= pct <= 100, '命中率越界：%s' % pct
    assert abs(pct - round(hit * 100.0 / prompt, 1)) < 0.2, '命中率口径不符：%s 期望≈%s' % (
        pct, round(hit * 100.0 / prompt, 1))

    # 上下文占用 = 输入 + 缓存读 + 缓存写 = 真实 prompt 总量（不是被扣掉命中的 输入）
    occ = float(st['上下文占用'])
    assert abs(occ - prompt) / float(prompt) < 0.05, '占用 %s 偏离 prompt %s 超过 5%%（缓存命中被扣掉？）' % (occ, prompt)
    assert occ > float(st['本轮输入']), '占用仍取输入桶（命中部分没算回上下文）：%s' % occ

    # 本轮不串上一轮：本轮输入只是第二轮自己的，累计 = 两轮之和
    assert st['本轮输入'] < st['累计输入'], '本轮与累计相同（本轮被当累计用）：%s' % st
    # 第二轮 prompt 必然大于第一轮（历史随轮增长），累计也应大于两轮输入中的较大者
    assert st['累计输入'] >= st['本轮输入'], '累计比本轮还小：%s' % st
    print('T0570 第二轮统计帧=' + json.dumps(st, ensure_ascii=False, sort_keys=True))


# ---------------------------------------------------------------------------
# 判据 4：切会话——累计归零，本轮不串上一轮
# ---------------------------------------------------------------------------
def test_切会话累计归零(srv, llm):
    status, frames, raw = srv.chat_stream('t0570-b', '第三轮 换会话')
    assert status == 200, raw[-800:]
    st = _stat(frames)
    prompt = llm.last_usage('第三轮')['prompt_tokens']
    # 新会话第一轮：累计 == 本轮（切会话时 重置累计 生效）
    assert st['累计输入'] == st['本轮输入'], '切会话后累计未归零：累计=%s 本轮=%s' % (
        st['累计输入'], st['本轮输入'])
    assert st['累计输入'] == prompt, '新会话累计应只含本轮：%s vs prompt %s' % (st['累计输入'], prompt)
    assert st['本轮缓存读'] == 0 and float(st['缓存命中率']) == 0, '新会话不应带上一会话缓存桶：%s' % st
    assert st['累计缓存读'] == 0, '新会话累计缓存读应为 0：%s' % st


# ---------------------------------------------------------------------------
# 纯逻辑判据：令牌计量器四桶 / 命中率 / 重置累计（不靠 E2E 猜口径）
# ---------------------------------------------------------------------------
_片段 = r'''
从 令牌计量 导入 令牌计量器

段落 主程序:
  设 计 为 新建 令牌计量器("deepseek-chat")
  计.记录响应(["usage": ["prompt_tokens": 1000, "completion_tokens": 500, "prompt_cache_hit_tokens": 600, "prompt_cache_miss_tokens": 300, "completion_tokens_details": ["reasoning_tokens": 120]]])
  打印("输入=" + 转字符串(计.本轮输入))
  打印("输出=" + 转字符串(计.本轮输出))
  打印("缓存读=" + 转字符串(计.本轮缓存读))
  打印("缓存写=" + 转字符串(计.本轮缓存写))
  打印("推理=" + 转字符串(计.本轮推理))
  打印("命中率=" + 转字符串(计.缓存命中率()))
  打印("花费=" + 转字符串(计.累计统计()["累计花费"]))
  计.记录响应(["输入token": 100, "输出token": 50, "缓存读token": 200])
  打印("累计输入=" + 转字符串(计.累计统计()["累计输入"]))
  计.重置累计()
  打印("清后累计=" + 转字符串(计.累计统计()["累计输入"]))
  打印("清后本轮=" + 转字符串(计.本轮统计()["本轮输入"]))
  打印("命中单价=" + 转字符串(计.取单价表()["缓存命中单价"]))
'''


def test_计量器四桶与命中率(tmp_path):
    f = tmp_path / 'probe_t0570.light'
    f.write_text(_片段, encoding='utf-8')
    env = _env()
    p = subprocess.run([sys.executable, RUNNER, str(f)], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=180,
                       cwd=str(tmp_path), env=env)
    assert p.returncode == 0, '片段执行失败 rc=%s\n%s\n%s' % (p.returncode, p.stdout[-2000:], p.stderr[-2000:])
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    # wire 原始口径拆桶：输入 = prompt − 命中；四个桶互不相交
    assert kv.get('输入') == '400', p.stdout
    assert kv.get('输出') == '500', p.stdout
    assert kv.get('缓存读') == '600', p.stdout
    assert kv.get('缓存写') == '300', p.stdout
    assert kv.get('推理') == '120', p.stdout
    # 600 / (400 + 600 + 300) = 46.15 → 46.2
    assert kv.get('命中率') == '46.2', p.stdout
    # 400*0.27 + 600*0.07 + 300*0.27 + 500*1.10 = 108+42+81+550 = 781 → 0.000781
    assert abs(float(kv.get('花费', '0')) - 0.000781) < 1e-9, p.stdout
    # 中文桶键兼容 + 累计相加
    assert kv.get('累计输入') == '500', p.stdout
    # 会话级重置：累计清零、本轮一并清零
    assert kv.get('清后累计') == '0' and kv.get('清后本轮') == '0', p.stdout
    assert kv.get('命中单价') == '0.07', p.stdout
