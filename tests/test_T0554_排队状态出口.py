# -*- coding: utf-8 -*-
"""T-0554：排队/运行状态出口与队列可消费性（强判据，不许只 grep）。

判据（对齐任务书逐条）：
  1. 直调闸门：入队 → 快照含 待办[0].文本/编号/已等秒；出队 → 执行项 状态=执行中；
     队记心跳 后 心跳年龄秒 变小；队结执行 后执行项清空。
  2. 真起服务 + 慢 mock：202 入队后 /queue 能读到待办文本与执行项；消息数变化可见。
  3. 回执时序：历史顺序必须是 user → assistant → [完成]（[完成] 不得早于 assistant）；
     制造一轮失败，断言有 [失败] 回执。
  4. 超时：HARNESS_QUEUE_TIMEOUT=1 时，出队判定超时写 [失败]（不静默丢弃）。
  5. 孤儿兜底：非流式占用 + 202 排队，10 秒内执行完成、占用释放。
  6. 既有 T-0490 / T-0405 / T-0453 全绿（外部跑，见 verify）。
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
import threading
import time
import urllib.error
import urllib.request

import pytest

# T-0636：本文件每条用例要么起一次真服务（setup 实测 37~40s），要么跑一整只 Light 运行时
#   （_run_light 实测 38~41s），而仓库默认 addopts 只给每个用例 60s 预算 —— 冷启动/机器有负载时
#   会在 t.join(...) 处被 pytest-timeout 直接打断，看起来像「产品卡死」，其实是预算不够
#   （T-0635 的提交闸门就撞过这条）。这里给整文件 300s 预算；
#   **join(timeout=120) 与所有等待上限保持原值**，不是靠放宽超时掩盖卡死。
pytestmark = pytest.mark.timeout(300)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SERVER_SCRIPT = os.path.join(ROOT, 'examples', '运行Web服务器.light')
TOKEN = 't0554-token'
BOOT_TIMEOUT = 180


# ---------------------------------------------------------------------------
# 公共：环境 / Light 驱动 / mock LLM / 起服务
# ---------------------------------------------------------------------------
def _env(extra=None):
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
    if extra:
        env.update(extra)
    return env


def _run_light(src, tmp_path, timeout=180, env=None):
    f = tmp_path / 'driver.light'
    f.write_text(src, encoding='utf-8')
    e = _env(env)
    p = subprocess.run([sys.executable, RUNNER, str(f)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=timeout, cwd=str(tmp_path), env=e)
    return p.returncode, p.stdout, p.stderr


_MOCK = r'''
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class 处理器(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a):
        pass
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        msgs = body.get("messages") or []
        user = ""
        for m in reversed(msgs):
            if m.get("role") == "user":
                c = m.get("content")
                user = c if isinstance(c, str) else "".join(
                    b.get("text", "") for b in c if isinstance(b, dict))
                break
        if "SLOW" in user:
            time.sleep(6.0)
        if not body.get("stream"):
            # 非流式请求：sleep 后再回普通 JSON，保证占用真的被持有
            content = "首轮输出 T0554"
            raw = json.dumps({"id":"chatcmpl-t0554","object":"chat.completion","model":"mock",
                "choices":[{"index":0,"message":{"role":"assistant","content":content},"finish_reason":"stop"}],
                "usage":{"prompt_tokens":0,"completion_tokens":0,"total_tokens":0}},
                ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if "FAIL" in user:
            raw = json.dumps({"error": {"message": "mock 故意失败"}}, ensure_ascii=False).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        text = ("继续轮输出 T0554" if "继续" in user else "首轮输出 T0554")
        chunks = [
            {"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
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
    def __init__(self, work, llm, extra_env=None):
        self.work = work
        self.port_file = work / 'port.txt'
        self.log_path = work / 'server.log'
        env = _env(extra_env)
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
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0554'))
    try:
        yield p
    finally:
        if os.environ.get('T0554_KEEP'):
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


def _texts(srv, sid):
    return [str(r.get('内容', '')) for r in _rows(srv, sid)]


# ---------------------------------------------------------------------------
# 判据 1：直调闸门——快照 / 执行项 / 心跳 / 结执行
# ---------------------------------------------------------------------------
_GATE_DRIVER = '''
从 会话队列 导入 队建闸门, 队入队, 队出队, 队取排队快照, 队记心跳, 队结执行, 队尝试占用, 队释放占用
从 性能 导入 睡眠

段落 主:
  设 闸门 为 队建闸门()
  设 入 为 队入队(闸门, "甲", ["文本": "你好", "入队时刻": 时间戳()])
  设 快照 为 队取排队快照(闸门, "甲", 600)
  设 待表 为 快照["待办"]
  设 第一 为 待表[0]
  打印("深=" + 转字符串(快照["深度"]))
  打印("待0文=" + 第一["文本"])
  打印("待0编=" + 转字符串(第一["编号"]))
  打印("待0态=" + 第一["状态"])
  打印("待0等=" + 转字符串(第一["已等秒"] >= 0))
  设 项 为 队出队(闸门, "甲")
  设 快2 为 队取排队快照(闸门, "甲", 600)
  设 执行 为 快2["执行"]
  打印("出编=" + 转字符串(项["编号"]))
  打印("执行态=" + 执行["状态"])
  打印("执行文=" + 执行["文本"])
  设 年1 为 执行["心跳年龄秒"]
  设 忽略占 为 队尝试占用(闸门, "甲")
  设 快3 为 队取排队快照(闸门, "甲", 600)
  打印("忙=" + 转字符串(快3["忙"]))
  打印("占秒0=" + 转字符串(快3["占用秒"] >= 0))
  设 睡 为 睡眠(0.05)
  设 快4 为 队取排队快照(闸门, "甲", 600)
  设 年2 为 快4["执行"]["心跳年龄秒"]
  打印("心龄涨=" + 转字符串(年2 > 年1))
  打印("心记=" + 转字符串(队记心跳(闸门, "甲", "步骤", 3, "bash")))
  设 快5 为 队取排队快照(闸门, "甲", 600)
  设 年3 为 快5["执行"]["心跳年龄秒"]
  打印("心龄降=" + 转字符串(年3 < 年2))
  打印("阶段=" + 快5["执行"]["阶段"])
  打印("步号=" + 转字符串(快5["执行"]["步号"]))
  打印("工具=" + 快5["执行"]["工具"])
  设 忽略释 为 队释放占用(闸门, "甲")
  设 快6 为 队取排队快照(闸门, "甲", 600)
  打印("占秒清=" + 转字符串(快6["占用秒"] == 0))
  打印("结=" + 转字符串(队结执行(闸门, "甲", "完成")))
  设 快7 为 队取排队快照(闸门, "甲", 600)
  打印("执行后=" + 转字符串(快7["执行"] == 空))

主()
'''


def test_闸门快照与心跳结执行(tmp_path):
    rc, out, err = _run_light(_GATE_DRIVER, tmp_path, timeout=180)
    assert rc == 0, '驱动失败 rc=%d\n%s\n%s' % (rc, out, err[-2000:])
    kv = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    assert kv.get('深') == '1', out
    assert kv.get('待0文') == '你好', out
    assert kv.get('待0编') == '1', out
    assert kv.get('待0态') == '排队中', out
    assert kv.get('待0等') == 'True', out
    assert kv.get('出编') == '1', out
    assert kv.get('执行态') == '执行中', out
    assert kv.get('执行文') == '你好', out
    assert kv.get('忙') == 'True', out
    assert kv.get('占秒0') == 'True', out
    assert kv.get('心龄涨') == 'True', '心跳年龄应随时间增长\n' + out
    assert kv.get('心记') == 'True', out
    assert kv.get('心龄降') == 'True', '队记心跳 后心跳年龄应变小\n' + out
    assert kv.get('阶段') == '步骤' and kv.get('步号') == '3' and kv.get('工具') == 'bash', out
    assert kv.get('占秒清') == 'True', out
    assert kv.get('结') == 'True', out
    assert kv.get('执行后') == 'True', '队结执行 后执行项应清空\n' + out


# ---------------------------------------------------------------------------
# 判据 2：真起服务 + 慢 mock——202 后 /queue 读到待办文本与执行项
# ---------------------------------------------------------------------------
def test_queue出口含待办文本与执行项(srv):
    sid = 't0554-queue'
    err = {}

    def first():
        try:
            srv.post('/v1/chat/completions', {
                'messages': [{'role': 'user', 'content': 'SLOW 首轮 T0554'}],
                'stream': True, 'session_id': sid})
        except Exception as e:
            err['a'] = str(e)

    t = threading.Thread(target=first, daemon=True)
    t.start()
    time.sleep(1.0)
    status, body = srv.post('/v1/chat/completions', {
        'messages': [{'role': 'user', 'content': '继续排队'}],
        'stream': True, 'session_id': sid})
    assert status == 202, '排队消息应拿到 202（实际 %s）：%s' % (status, body[:400])

    st, qb = srv.get('/api/sessions/%s/queue' % sid)
    assert st == 200, qb[:400]
    qj = json.loads(qb)
    # T-0490 既有三键只增不改
    for key in ('深度', '消息数', '忙'):
        assert key in qj, qj
    # T-0554 新增字段
    for key in ('占用秒', '上限', '超时秒', '执行', '待办'):
        assert key in qj, qj
    assert qj['上限'] >= 8, qj
    assert qj['超时秒'] >= 600, qj
    assert isinstance(qj['待办'], list) and len(qj['待办']) >= 1, qj
    texts = [str(x.get('文本', '')) for x in qj['待办']]
    assert any('继续排队' in x for x in texts), '待办里看不到排队原文：%s' % qj
    assert all('编号' in x and '状态' in x and '已等秒' in x for x in qj['待办']), qj
    t.join(timeout=120)
    assert 'a' not in err, err

    # 等后台消费落库后，消息数变化可见
    deadline = time.time() + 30
    while time.time() < deadline:
        st, qb2 = srv.get('/api/sessions/%s/queue' % sid)
        if st == 200 and json.loads(qb2)['消息数'] > qj['消息数']:
            break
        time.sleep(0.3)
    st, qb2 = srv.get('/api/sessions/%s/queue' % sid)
    assert st == 200 and json.loads(qb2)['消息数'] > qj['消息数'], \
        '队列项落库后消息数应增长：%s → %s' % (qj, qb2[:400])


# ---------------------------------------------------------------------------
# 判据 3：回执时序 user → assistant → [完成]；失败有 [失败] 回执
# ---------------------------------------------------------------------------
def test_回执时序完成不得早于assistant(srv):
    sid = 't0554-order'
    result = {}

    def first():
        try:
            result['a'] = srv.post('/v1/chat/completions', {
                'messages': [{'role': 'user', 'content': 'SLOW 首轮 T0554'}],
                'stream': True, 'session_id': sid})
        except Exception as e:
            result['err'] = str(e)

    t = threading.Thread(target=first, daemon=True)
    t.start()
    time.sleep(1.0)
    status, body = srv.post('/v1/chat/completions', {
        'messages': [{'role': 'user', 'content': '继续排队'}],
        'stream': True, 'session_id': sid})
    assert status == 202, (status, body[:300])
    t.join(timeout=120)

    deadline = time.time() + 30
    rows = []
    while time.time() < deadline:
        rows = _rows(srv, sid)
        texts = [str(r.get('内容', '')) for r in rows]
        if any(t.startswith('[完成]') and '继续排队' in t for t in texts):
            break
        time.sleep(0.3)

    # 按会话库里的真实顺序定位排队项的完整生命周期：
    #   user[排队#N] → system[开始] → assistant → system[完成]
    roles = [str(r.get('角色', '')) for r in rows]
    texts = [str(r.get('内容', '')) for r in rows]
    idx_user = next((i for i, t in enumerate(texts) if t.startswith('[排队#') and '继续排队' in t), -1)
    idx_start = next((i for i, t in enumerate(texts) if t.startswith('[开始]') and '继续排队' in t), -1)
    idx_done = next((i for i, t in enumerate(texts) if t.startswith('[完成]') and '继续排队' in t), -1)
    assert idx_user >= 0, '缺排队原文 user：%s' % texts
    assert idx_start >= 0, '缺 [开始]：%s' % texts
    assert idx_done >= 0, '缺 [完成]：%s' % texts
    # assistant 必须在 [开始] 之后、[完成] 之前（[完成] 不得早于 assistant）
    idx_asst = next((i for i in range(idx_start + 1, idx_done)
                     if roles[i] == 'assistant' and '继续轮输出' in texts[i]), -1)
    assert idx_asst >= 0, '[开始] 与 [完成] 之间缺 assistant：%s' % list(zip(roles, [t[:40] for t in texts]))
    assert idx_user < idx_start < idx_asst < idx_done, \
        '回执顺序错（user→开始→assistant→完成）：%s' % list(zip(roles, [t[:40] for t in texts]))


# 失败回执：直接驱动 后台消费待办，让 跑一轮 抛错（客户端/注册表为坏对象），
#   断言 [失败] 可见回执且执行项被清理——比走 mock 更可控、不被模型重试干扰。
_FAIL_DRIVER = '''
从 会话队列 导入 队建闸门, 队入队, 队排队深度
从 web服务器 导入 后台消费待办, 记排队事件

类 假会话库:
  属性 表 等于 []
  段落 追加消息(标识, 消息):
    己.表.追加(消息)
    返回 消息
  段落 获取会话(标识):
    返回 己.表

类 假服务:
  属性 会话库 等于 空
  属性 根 等于 ""

段落 主:
  设 闸门 为 队建闸门()
  设 键 为 "t0554失败"
  设 库 为 新建 假会话库()
  设 服务 为 新建 假服务()
  服务.会话库 为 库
  # 客户端/注册表给空对象 → 跑一轮 必抛错 → 走失败回执
  设 忽略入 为 队入队(闸门, 键, ["文本": "失败继续", "流式": 假, "入队时刻": 时间戳()])
  设 载具 为 ["服务": 服务, "会话": 空, "客户端": 空, "注册表": 空, "会话标识": 键, "选项": 空]
  后台消费待办(载具, 闸门, 键)
  打印 "深度=" + 转字符串(队排队深度(闸门, 键))
  遍历 消息 之 库.表:
    打印 "消息=" + 转字符串(消息["内容"])
'''


def test_失败有可见失败回执(tmp_path):
    rc, out, err = _run_light(_FAIL_DRIVER, tmp_path, timeout=180)
    assert rc == 0, '驱动失败 rc=%d\n%s\n%s' % (rc, out, err[-2000:])
    assert '深度=0' in out, out
    assert '消息=[失败]' in out, '失败轮次必须有 [失败] 可见回执：\n' + out


# ---------------------------------------------------------------------------
# 判据 4：超时——HARNESS_QUEUE_TIMEOUT=1 时出队判定超时写 [失败]
# ---------------------------------------------------------------------------
_TIMEOUT_DRIVER = '''
从 会话队列 导入 队建闸门, 队入队, 队排队深度, 队释放占用
从 web服务器 导入 后台消费待办, 队待办超时秒, 记排队事件, 取排队状态

类 假会话库:
  属性 表 等于 []
  段落 追加消息(标识, 消息):
    己.表.追加(消息)
    返回 消息
  段落 获取会话(标识):
    返回 己.表

类 假服务:
  属性 会话库 等于 空
  属性 根 等于 ""

段落 主:
  设 闸门 为 队建闸门()
  设 键 为 "t0554超时"
  设 库 为 新建 假会话库()
  设 服务 为 新建 假服务()
  服务.会话库 为 库
  打印("超时秒=" + 转字符串(队待办超时秒))
  # 入队一条「很久以前」的待办 → 必超时
  设 忽略入 为 队入队(闸门, 键, ["文本": "超时继续", "流式": 假, "入队时刻": 时间戳() - 9999])
  设 载具 为 ["服务": 服务, "会话": 空, "客户端": 空, "注册表": 空, "会话标识": 键, "选项": 空]
  后台消费待办(载具, 闸门, 键)
  打印 "深度=" + 转字符串(队排队深度(闸门, 键))
  遍历 消息 之 库.表:
    打印 "消息=" + 转字符串(消息["内容"])
'''


def test_超时回执不静默丢弃(tmp_path):
    rc, out, err = _run_light(_TIMEOUT_DRIVER, tmp_path, timeout=180,
                              env={'HARNESS_QUEUE_TIMEOUT': '1'})
    assert rc == 0, '驱动失败 rc=%d\n%s\n%s' % (rc, out, err[-2000:])
    assert '超时秒=1' in out, out
    assert '深度=0' in out, out
    assert '消息=[失败]' in out, '超时必须写可见失败回执，不得静默丢弃：\n' + out


# ---------------------------------------------------------------------------
# 判据 5：孤儿兜底——非流式占用 + 202 排队，10 秒内执行完成、占用释放
# ---------------------------------------------------------------------------
# 孤儿兜底：直接驱动「202 入队登记载具 → 拉起待办消费」链路，
#   证明非流式占用会话入队后有据可拉、10 秒内被执行完成并释放占用。
_ORPHAN_DRIVER = '''
从 会话队列 导入 队建闸门, 队入队, 队排队深度, 队释放占用, 队是否忙, 队尝试占用
从 web服务器 导入 拉起待办消费
从 性能 导入 睡眠

类 假会话库:
  属性 表 等于 []
  段落 追加消息(标识, 消息):
    己.表.追加(消息)
    返回 消息
  段落 获取会话(标识):
    返回 己.表

类 假服务:
  属性 会话库 等于 空
  属性 根 等于 ""

段落 主:
  设 闸门 为 队建闸门()
  设 键 为 "t0554孤儿"
  设 库 为 新建 假会话库()
  设 服务 为 新建 假服务()
  服务.会话库 为 库
  # 模拟「非流式占用中」→ 占用被持有着
  设 忽略占 为 队尝试占用(闸门, 键)
  # 202 入队：文本 + 入队时刻（真实服务端在 202 分支还会登记可消费载具）
  设 忽略入 为 队入队(闸门, 键, ["文本": "孤儿继续", "流式": 真, "入队时刻": 时间戳()])
  # 模拟占用释放后拉起（真实路径由 排队唤醒循环 每 2s 扫 排队载具表）
  设 忽略释 为 队释放占用(闸门, 键)
  设 载具 为 ["服务": 服务, "会话": 空, "客户端": 空, "注册表": 空, "会话标识": 键, "选项": 空]
  设 拉起 为 拉起待办消费(载具, 闸门, 键)
  打印("拉起=" + 转字符串(拉起))
  # 等消费线程跑完（坏客户端会在 10s 内失败回执并释放）
  设 序 为 0
  当 序 < 100:
    如果 队是否忙(闸门, 键) == 假 且 队排队深度(闸门, 键) == 0:
      跳出
    设 序 为 序 + 1
    设 睡 为 睡眠(0.05)
  打印("深=" + 转字符串(队排队深度(闸门, 键)))
  打印("忙=" + 转字符串(队是否忙(闸门, 键)))
  遍历 消息 之 库.表:
    打印("消息=" + 转字符串(消息["内容"]))
'''


def test_孤儿兜底非流式占用后202入队(tmp_path):
    rc, out, err = _run_light(_ORPHAN_DRIVER, tmp_path, timeout=60)
    assert rc == 0, '驱动失败 rc=%d\n%s\n%s' % (rc, out, err[-2000:])

    # T-0636 / T-0647：消费线程的 打印 与驱动主线程的 打印 可能拼到同一行
    #   （实测 "排队待办消费失败：'NoneType' …拉起=True"），按行切 key=value 会漏键。
    #   原来断言什么：键前必须是行首或空白（(?:^|\s)键=…）。T-0636 已把「按行切」
    #     改成「键=取首个值」，但正则仍保留了 (?:^|\s) 前缀锚点。
    #   为什么过期：前缀假设在「上一行还没写出换行」时不成立——本例 拉起 前面紧贴的是
    #     单引号 '（消费线程的异常文本），不是空白，于是取不到 → 红；产品行为本身是对的
    #     （拉起=True、深度归零、失败回执齐全）。
    #   由哪张卡/哪次改动导致：T-0636 发现两线程打印粘连；T-0647 收口——去掉前缀锚点，
    #     按「键=」取首次匹配（值内无空白，首次即真实值）。
    def _kv(name):
        m = re.search(re.escape(name) + r'=([^\s]+)', out)
        return m.group(1) if m else None

    assert _kv('拉起') == 'True', '队列有待办且空闲时应能拉起消费：\n' + out
    assert _kv('深') == '0', '排队项未被消费：\n' + out
    assert _kv('忙') == 'False', '消费完成后占用未释放：\n' + out
    assert any('[失败]' in x or '[完成]' in x for x in out.splitlines()), \
        '排队项应有可见完成/失败回执：\n' + out
