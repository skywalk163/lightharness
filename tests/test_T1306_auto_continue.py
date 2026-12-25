# -*- coding: utf-8 -*-
"""T-1306 判据：长任务自动续跑（max-steps 自动续轮）。

覆盖：
  1. 纯逻辑探针（子进程跑 运行.py → src/自动续跑.light）：
     - 解析优先级：缺省 8 / 请求 0 关闭 / 请求 3 / 环境 5 / 非法回落带错误 / 请求优先于环境；
     - 决策表：max-steps → 续跑且提示含 <auto-continue> 与步数上限 → 不重复已完成工作；
       completed / max-tokens / aborted / error 停止且理由可区分；上限到顶 auto-continue-limit；
       连续 3 轮写类调用=0 → no-progress；关闭 auto-continue-off；
  2. 端到端（子进程起 examples/运行Web服务器.light + 纯标准库 mock LLM）：
     - 请求 最大步数=2、自动续轮=2（同时设环境 HARNESS_AUTO_CONTINUE_ROUNDS=0 验证请求优先），
       mock 每步只发写文件工具调用 → 撞 max-steps 自动续 2 轮后停；
     - 断言 SSE 出现 种类="自动续跑" 帧（轮次 1/2、上限 2、步数上限 2）；
       统计帧 自动续轮==2、自动续轮上限==2、结束原因=="max-steps"、步数上限==2；
     - 对照组 自动续轮=0：不出现 自动续跑 帧、统计帧 自动续轮==0、结束原因=="max-steps"。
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
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SERVER_SCRIPT = os.path.join(ROOT, 'examples', '运行Web服务器.light')
TOKEN = 't1306-token'
BOOT_TIMEOUT = 180
TIMEOUT_SEC = 240


def _env():
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE',
                        'HARNESS_WEB_TOKEN', 'HARNESS_ENDPOINT', 'HARNESS_API_KEY',
                        'HARNESS_MODEL', 'HARNESS_MODEL_CONTEXT_WINDOW', 'HARNESS_MAX_STEPS',
                        'HARNESS_AUTO_CONTINUE_ROUNDS', 'HARNESS_HOME')}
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


# --------------------------------------------------------------------------- #
# 1. 纯逻辑探针
# --------------------------------------------------------------------------- #
_PROBE = r'''
从 自动续跑 导入 解析自动续轮, 造自动续跑状态, 自动续跑记账, 自动续跑决策, 自动记续轮, 自动续跑提示

段落 主程():
  打印("default=" + 转字符串(解析自动续轮()["值"]))
  打印("default_src=" + 转字符串(解析自动续轮()["来源"]))
  打印("req0=" + 转字符串(解析自动续轮(0)["值"]))
  打印("req0_src=" + 转字符串(解析自动续轮(0)["来源"]))
  打印("req3=" + 转字符串(解析自动续轮(3)["值"]))
  打印("env5=" + 转字符串(解析自动续轮(空, "5")["值"]))
  打印("env5_src=" + 转字符串(解析自动续轮(空, "5")["来源"]))
  打印("req_over_env=" + 转字符串(解析自动续轮(2, "5")["值"]))
  设 坏请求 为 解析自动续轮(-1, "5")
  打印("bad_req=" + 转字符串(坏请求["值"]))
  打印("bad_req_err=" + 转字符串(坏请求["错误"]))
  设 坏环境 为 解析自动续轮(空, "abc")
  打印("bad_env=" + 转字符串(坏环境["值"]))
  打印("bad_env_err=" + 转字符串(坏环境["错误"]))
  打印("over_max=" + 转字符串(解析自动续轮(65)["值"]))
  设 状态 为 造自动续跑状态(2, 96)
  设 结果 为 ["种类": "max-steps", "写类调用": 1]
  设 状态 为 自动续跑记账(状态, 结果)
  设 决策 为 自动续跑决策(状态, 结果)
  打印("dec1_act=" + 转字符串(决策["动作"]))
  打印("dec1_reason=" + 转字符串(决策["理由"]))
  打印("dec1_round=" + 转字符串(决策["轮次"]))
  设 提示 为 转字符串(决策["提示文本"])
  打印("prompt_has_tag=" + 转字符串(包含_串(提示, "<auto-continue round=\"1\" total=\"2\">")))
  打印("prompt_has_steps=" + 转字符串(包含_串(提示, "96")))
  打印("prompt_has_dedup=" + 转字符串(包含_串(提示, "不要重复已经完成的工作")))
  打印("prompt_has_verify=" + 转字符串(包含_串(提示, "自检")))
  设 状态 为 自动记续轮(状态)
  设 决策2 为 自动续跑决策(状态, 结果)
  打印("dec2_act=" + 转字符串(决策2["动作"]))
  设 状态 为 自动记续轮(状态)
  设 决策3 为 自动续跑决策(状态, 结果)
  打印("dec3_act=" + 转字符串(决策3["动作"]))
  打印("dec3_reason=" + 转字符串(决策3["理由"]))
  设 完 为 造自动续跑状态(8)
  打印("completed_reason=" + 转字符串(自动续跑决策(完, ["种类": "completed"])["理由"]))
  打印("maxtok_reason=" + 转字符串(自动续跑决策(完, ["种类": "max-tokens"])["理由"]))
  打印("aborted_reason=" + 转字符串(自动续跑决策(完, ["种类": "aborted"])["理由"]))
  打印("error_reason=" + 转字符串(自动续跑决策(完, ["种类": "error"])["理由"]))
  打印("off_reason=" + 转字符串(自动续跑决策(造自动续跑状态(0), ["种类": "max-steps"])["理由"]))
  设 零 为 ["种类": "max-steps", "写类调用": 0]
  设 无 为 造自动续跑状态(8)
  设 无 为 自动续跑记账(无, 零)
  设 无 为 自动续跑记账(无, 零)
  打印("nop_after2=" + 转字符串(自动续跑决策(无, 零)["动作"]))
  设 无 为 自动续跑记账(无, 零)
  设 无决 为 自动续跑决策(无, 零)
  打印("nop_after3_act=" + 转字符串(无决["动作"]))
  打印("nop_after3_reason=" + 转字符串(无决["理由"]))
  设 回写 为 自动续跑记账(无, ["种类": "max-steps", "写类调用": 2])
  打印("write_resets=" + 转字符串(回写["连续无进展"]))
  设 无键 为 自动续跑记账(造自动续跑状态(8), ["种类": "max-steps"])
  打印("missing_key_resets=" + 转字符串(无键["连续无进展"]))
  打印("old_prompt=" + 转字符串(包含_串(自动续跑提示(2, 8), "8")))

段落 包含_串(串, 子):
  返回 字符串包含(串, 子)

主程()
'''


def _parse_kv(text):
    kv = {}
    for line in (text or '').splitlines():
        if '=' in line and not line.startswith('['):
            k, v = line.split('=', 1)
            kv.setdefault(k.strip(), v.strip())
    return kv


@pytest.fixture(scope='module')
def probe(tmp_path_factory):
    tmp = tmp_path_factory.mktemp('t1306probe')
    path = tmp / 'probe_auto.light'
    path.write_text(_PROBE, encoding='utf-8')
    proc = subprocess.run([sys.executable, RUNNER, str(path)], cwd=ROOT,
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=TIMEOUT_SEC, env=_env())
    kv = _parse_kv(proc.stdout)
    assert proc.returncode == 0, '探针应 rc=0，实际 %s\n%s\n%s' % (
        proc.returncode, proc.stdout[-3000:], proc.stderr[-3000:])
    return kv


def test_解析优先级与非法回落(probe):
    assert probe.get('default') == '8'
    assert probe.get('default_src') == '缺省'
    assert probe.get('req0') == '0' and probe.get('req0_src') == '请求'
    assert probe.get('req3') == '3'
    assert probe.get('env5') == '5' and probe.get('env5_src') == '环境'
    assert probe.get('req_over_env') == '2', '请求应优先于环境'
    assert probe.get('bad_req') == '5' and probe.get('bad_req_err')
    assert probe.get('bad_env') == '8' and probe.get('bad_env_err')
    assert probe.get('over_max') == '8', '超上限非法值应回落缺省 8'


def test_决策表只续max_steps且理由可区分(probe):
    assert probe.get('dec1_act') == '续跑'
    assert probe.get('dec1_reason') == 'round-advance'
    assert probe.get('dec1_round') == '1'
    assert probe.get('prompt_has_tag') == 'True', '提示缺 <auto-continue> 标记'
    assert probe.get('prompt_has_steps') == 'True', '提示缺步数上限'
    assert probe.get('prompt_has_dedup') == 'True'
    assert probe.get('prompt_has_verify') == 'True'
    assert probe.get('dec2_act') == '续跑', '上限 2 时第 2 轮应继续'
    assert probe.get('dec3_act') == '停止'
    assert probe.get('dec3_reason') == 'auto-continue-limit'
    for key, reason in (('completed_reason', 'completed'),
                        ('maxtok_reason', 'max-tokens'),
                        ('aborted_reason', 'aborted'),
                        ('error_reason', 'error'),
                        ('off_reason', 'auto-continue-off')):
        assert probe.get(key) == reason, (key, probe.get(key))


def test_无进展闸门与缺键回退(probe):
    assert probe.get('nop_after2') == '续跑', '连续 2 轮无进展仍可续（阈值 3）'
    assert probe.get('nop_after3_act') == '停止'
    assert probe.get('nop_after3_reason') == 'no-progress'
    assert probe.get('write_resets') == '0'
    assert probe.get('missing_key_resets') == '0', '缺 写类调用 键的老结果不应累计无进展'
    assert probe.get('old_prompt') == 'True', '未给步数上限时提示仍应正常（含上限数字）'


# --------------------------------------------------------------------------- #
# 2. 端到端：mock LLM 每步只调 write_file，撞 max-steps 自动续轮
# --------------------------------------------------------------------------- #
_MOCK = r'''
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

计数 = {"req": 0, "auto_prompt": 0}


def 工具块(i):
    return [{"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {"tool_calls": [
                {"index": 0, "id": "c%d" % i, "type": "function",
                 "function": {"name": "write_file",
                              "arguments": json.dumps({"路径": "auto.txt", "内容": "x"},
                                                      ensure_ascii=False)}}]},
                "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}]


class 处理器(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/count":
            体 = json.dumps(计数).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(体)))
            self.end_headers()
            self.wfile.write(体)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        载荷 = json.loads(self.rfile.read(n) or b"{}")
        计数["req"] += 1
        文本 = json.dumps(载荷.get("messages") or [], ensure_ascii=False)
        if "<auto-continue" in 文本:
            计数["auto_prompt"] += 1
        块 = 工具块(计数["req"])
        体 = "".join("data: " + json.dumps(c, ensure_ascii=False) + "\n\n" for c in 块)
        体 = (体 + "data: [DONE]\n\n").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Content-Length", str(len(体)))
        self.end_headers()
        self.wfile.write(体)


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
        self.port = self._port()

    def _port(self, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            line = self.proc.stdout.readline()
            if line and line.strip().isdigit():
                return int(line.strip())
            if self.proc.poll() is not None:
                raise RuntimeError('mock 起不来：' + (self.proc.stderr.read() or '')[-500:])
        raise RuntimeError('mock 端口超时')

    @property
    def endpoint(self):
        return 'http://127.0.0.1:%d/chat/completions' % self.port

    def count(self):
        with urllib.request.urlopen('http://127.0.0.1:%d/count' % self.port, timeout=10) as r:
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
            'HARNESS_WEB_LIFETIME': '900', 'HARNESS_WEB_MOCK': '0',
            'HARNESS_ENDPOINT': llm.endpoint, 'HARNESS_API_KEY': 'mock-key',
            'HARNESS_MODEL': 'mock',
            # 环境故意设 0：请求体 自动续轮 应优先（顺带验优先级）
            'HARNESS_AUTO_CONTINUE_ROUNDS': '0',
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

    def post_stream(self, body, timeout=180):
        hs = {'Content-Type': 'application/json; charset=utf-8', 'X-Auth-Token': TOKEN}
        req = urllib.request.Request('http://127.0.0.1:%d/v1/chat/completions' % self.port,
                                     data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                                     method='POST', headers=hs)
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            return e.code, [], e.read().decode('utf-8', 'replace')
        条目 = []
        原文 = []
        with resp:
            状态 = resp.status
            while True:
                line = resp.readline()
                if not line:
                    break
                文本 = line.decode('utf-8', 'replace').rstrip('\r\n')
                if not 文本:
                    continue
                原文.append(文本)
                if not 文本.startswith('data: '):
                    continue
                体 = 文本[6:].strip()
                if 体 == '[DONE]':
                    条目.append(('DONE', None))
                    continue
                try:
                    帧 = json.loads(体)
                except Exception:
                    continue
                if isinstance(帧, dict):
                    条目.append(('帧', 帧))
        return 状态, 条目, '\n'.join(原文)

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


def _帧表(条目, 种类):
    return [j for 标, j in 条目 if 标 == '帧' and j.get('种类') == 种类]


def _统计(条目):
    表 = _帧表(条目, '统计')
    return 表[-1] if 表 else {}


@pytest.fixture(scope='module')
def work():
    p = pathlib.Path(tempfile.mkdtemp(prefix='t1306'))
    try:
        yield p
    finally:
        if os.environ.get('T1306_KEEP'):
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


def test_撞步数上限自动续轮且可停(srv, llm):
    before = llm.count()
    状态, 条目, 原文 = srv.post_stream({
        'model': 'mock', 'stream': True,
        'messages': [{'role': 'user', 'content': '长任务自动续跑测试'}],
        '最大步数': 2, '自动续轮': 2, 'session_id': 't1306-auto',
    }, timeout=180)
    assert 状态 == 200, (状态, 原文[-1500:], srv.log()[-1500:])
    续帧 = _帧表(条目, '自动续跑')
    assert len(续帧) == 2, '自动续轮=2 应投 2 帧 自动续跑，实际 %r\n%s' % (续帧, 原文[-2000:])
    assert [int(f.get('轮次', 0)) for f in 续帧] == [1, 2]
    assert all(int(f.get('上限', 0)) == 2 for f in 续帧)
    assert all(int(f.get('步数上限', 0)) == 2 for f in 续帧)
    统计 = _统计(条目)
    assert 统计, '缺统计帧'
    assert int(统计.get('自动续轮', -1)) == 2, '统计帧 自动续轮 应为 2：%r' % 统计
    assert int(统计.get('自动续轮上限', -1)) == 2, '请求 自动续轮 应压过环境 0：%r' % 统计
    assert 统计.get('结束原因') == 'max-steps', '自动续轮用尽后仍应落真实结束原因：%r' % 统计
    assert int(统计.get('步数上限', 0)) == 2, '请求 最大步数 应生效：%r' % 统计
    after = llm.count()
    auto_prompts = after['auto_prompt'] - before['auto_prompt']
    assert auto_prompts >= 2, '模型应至少两次看到自动续跑提示，实际 %d' % auto_prompts
    assert after['req'] - before['req'] == 6, (
        '3 轮 × 2 步 = 6 次模型请求，实际 %d' % (after['req'] - before['req']))


def test_关闭自动续轮保持旧行为(srv, llm):
    before = llm.count()
    状态, 条目, 原文 = srv.post_stream({
        'model': 'mock', 'stream': True,
        'messages': [{'role': 'user', 'content': '关闭自动续轮的对照'}],
        '最大步数': 2, '自动续轮': 0, 'session_id': 't1306-off',
    }, timeout=120)
    assert 状态 == 200, (状态, 原文[-1500:], srv.log()[-1500:])
    assert _帧表(条目, '自动续跑') == [], '自动续轮=0 不应出现 自动续跑 帧'
    统计 = _统计(条目)
    assert 统计, '缺统计帧'
    assert int(统计.get('自动续轮', -1)) == 0, 统计
    assert 统计.get('结束原因') == 'max-steps', 统计
    after = llm.count()
    assert after['req'] - before['req'] == 2, (
        '自动续轮=0 时应只跑初始 2 步，实际 %d 次模型请求' % (after['req'] - before['req']))
    assert after['auto_prompt'] - before['auto_prompt'] == 0