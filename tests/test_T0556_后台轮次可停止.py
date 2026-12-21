# -*- coding: utf-8 -*-
"""T-0556：后台排队轮次可停止 + 心跳（/api/task/stop 对 202 消费轮次生效）。

判据（对齐任务书逐条）：
  1. 直调任务控制：后台消费轮次 开运行(来源="后台") → 设心跳回调 → 请求停止 → 关运行；
     停止标志置位、心跳在停止边界落地、关运行后运行项消失。
  2. 代理钩子（只接线不改代理源文件）：驱动包装暴露代理句柄；步边界心跳写入闸门；
     停止时 请求停止 能调 代理.终止("user_stop")。
  3. 真起服务 + 慢 mock：首轮占用会话 → 第二条 202 → 后台消费轮次跑起来；
     /queue 执行项有心跳（心跳年龄秒增长）、步号 ≥ 1；停止后 10s 内 忙=false、深度=0，
     会话历史有中止/失败回执。
  4. 停止后同一会话再发消息 → 直接 200 执行（不再 202 排队）。
  5. 无运行项的旧行为：对空闲会话 stop 仍返回 {ok:false, 理由:"会话不在运行中"}。
  6. 源码接线断言：后台消费待办 有 开运行/关运行/安全边界检查；不推流（增量回调/工具回调摘除）。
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
TOKEN = 't0556-token'
BOOT_TIMEOUT = 180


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


def _run_light(src, tmp_path, timeout=180, env=None, name='driver.light'):
    f = tmp_path / name
    f.write_text(src, encoding='utf-8')
    e = _env(env)
    p = subprocess.run([sys.executable, RUNNER, str(f)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=timeout, cwd=str(tmp_path), env=e)
    return p.returncode, p.stdout, p.stderr


# mock LLM：SLOW 首轮 2s；STOPQ 排队轮次 6s（留出观察心跳与停止的窗口）。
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
        if "STOPQ" in user:
            time.sleep(8.0)
        elif "SLOW" in user:
            time.sleep(4.0)
        text = ("排队轮输出 T0556" if ("STOPQ" in user or "继续" in user)
                else "首轮输出 T0556")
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
    p = pathlib.Path(tempfile.mkdtemp(prefix='t0556'))
    try:
        yield p
    finally:
        if os.environ.get('T0556_KEEP'):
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


def _queue(srv, sid):
    st, qb = srv.get('/api/sessions/%s/queue' % sid)
    if st != 200:
        return {}
    try:
        return json.loads(qb)
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# 判据 1：直调任务控制——后台轮次 开运行/心跳/停止/关运行
# ---------------------------------------------------------------------------
_LIFECYCLE_DRIVER = '''
从 任务控制 导入 开运行, 关运行, 请求停止, 是已请求停止, 置代理, 取运行, 设心跳回调, 取运行来源, 列运行项
从 会话队列 导入 队建闸门, 队记心跳, 队取排队快照

段落 心(阶段, 步号, 工名):
  打印("心=" + 阶段 + "/" + 转字符串(步号))

类 假代理:
  属性 终止原因 等于 ""
  段落 终止(原因):
    己.终止原因 为 原因
    返回 真

段落 主:
  设 闸 为 队建闸门()
  设 忽0 为 关运行("甲")
  设 项 为 开运行("甲", 空, "后台")
  打印("来源=" + 取运行来源("甲"))
  设 忽心 为 设心跳回调("甲", 心)
  设 代 为 新建 假代理()
  设 忽代 为 置代理("甲", 代)
  设 忽心2 为 队记心跳(闸, "甲", "步骤", 2, "")
  设 停 为 请求停止("甲")
  打印("停ok=" + 转字符串(停["ok"]))
  打印("停标志=" + 转字符串(是已请求停止("甲")))
  打印("终止原因=" + 代.终止原因)
  打印("有项=" + 转字符串(取运行("甲") != 空))
  打印("列=" + 转字符串(长(列运行项()) >= 1))
  设 关 为 关运行("甲")
  打印("关=" + 转字符串(关))
  打印("有项2=" + 转字符串(取运行("甲") != 空))
主()
'''


@pytest.mark.timeout(300)
def test_后台轮次生命周期与停止心跳(tmp_path):
    rc, out, err = _run_light(_LIFECYCLE_DRIVER, tmp_path, timeout=180)
    assert rc == 0, '驱动失败 rc=%d\n%s\n%s' % (rc, out, err[-2000:])
    kv = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    assert kv.get('来源') == '后台', out
    assert kv.get('停ok') == 'True', out
    assert kv.get('停标志') == 'True', out
    assert kv.get('终止原因') == 'user_stop', '请求停止 必须调 代理.终止("user_stop")：' + out
    assert kv.get('有项') == 'True', out
    assert kv.get('列') == 'True', out
    assert kv.get('关') == 'True', out
    assert kv.get('有项2') == 'False', out
    assert '心=停止/0' in out, '停止边界应续心跳：' + out


# ---------------------------------------------------------------------------
# 判据 2：代理钩子——暴露代理句柄 + 步边界心跳写入闸门
# ---------------------------------------------------------------------------
_HOOK_DRIVER = '''
从 任务控制 导入 开运行, 取运行, 设心跳回调
从 会话队列 导入 队建闸门, 队入队, 队出队, 队取排队快照
从 web服务器 导入 装T0556代理钩子, T0556心跳写入
从 总入口 导入 跑一轮, 组装注册表
从 会话 导入 新建会话
从 流 导入 造块开始, 造文本增量, 造块结束, 造结束, 造停止原因

类 假客户端:
  属性 模型名 等于 "mock"
  段落 对话响应(消息表, 选项表, 工具表, 增量回调=空):
    返回 [造块开始(0,"text"), 造文本增量(0,"你好"), 造块结束(0,["type":"text","text":"你好"]), 造结束(造停止原因())]

段落 主:
  设 忽 为 装T0556代理钩子()
  设 闸 为 队建闸门()
  设 键 为 "钩子测试"
  设 忽2 为 开运行(键, 空, "后台")
  设 写心 为 T0556心跳写入
  段落 心(阶段, 步号, 工名):
    设 记 为 写心(闸, 键, 阶段, 步号, 工名)
    打印("记=" + 转字符串(记))
    返回 记
  设 忽3 为 设心跳回调(键, 心)
  设 忽4 为 队入队(闸, 键, ["文本":"你好","入队时刻":时间戳()])
  设 项 为 队出队(闸, 键)
  设 会话 为 新建会话(键, "")
  设 注册表 为 组装注册表()
  设 结果 为 跑一轮(新建 假客户端(), 注册表, 会话, "你好", {})
  设 运行项 为 取运行(键)
  打印("代理有=" + 转字符串(字典获取(运行项, "代理", 空) != 空))
  设 快 为 队取排队快照(闸, 键, 600)
  打印("步号=" + 转字符串(快["执行"]["步号"]))
  打印("阶段=" + 快["执行"]["阶段"])
主()
'''


@pytest.mark.timeout(300)
def test_代理钩子暴露句柄并写步心跳(tmp_path):
    rc, out, err = _run_light(_HOOK_DRIVER, tmp_path, timeout=180, name='hook.light')
    assert rc == 0, '驱动失败 rc=%d\n%s\n%s' % (rc, out, err[-2000:])
    assert '记=True' in out, out
    assert '代理有=True' in out, '代理句柄必须暴露给运行项：' + out
    assert '步号=1' in out, '步边界心跳必须写入步号：' + out
    assert '阶段=步骤' in out, out


# ---------------------------------------------------------------------------
# 判据 3/4/5：真起服务
# ---------------------------------------------------------------------------
@pytest.mark.timeout(300)
def test_202排队轮次心跳与停止(srv):
    sid = 't0556-stop'
    err = {}

    def first():
        try:
            srv.post('/v1/chat/completions', {
                'messages': [{'role': 'user', 'content': 'SLOW 首轮 T0556'}],
                'stream': True, 'session_id': sid})
        except Exception as e:
            err['a'] = str(e)

    t = threading.Thread(target=first, daemon=True)
    t.start()
    time.sleep(0.8)
    # 首轮还在跑（mock sleep 2s）→ 这条走 202 入队
    status, body = srv.post('/v1/chat/completions', {
        'messages': [{'role': 'user', 'content': 'STOPQ 排队要停'}],
        'stream': True, 'session_id': sid})
    assert status == 202, '排队消息应拿到 202（实际 %s）：%s' % (status, body[:400])

    # 等后台消费轮次跑起来（STOPQ mock sleep 6s）
    deadline = time.time() + 12
    qj = {}
    while time.time() < deadline:
        qj = _queue(srv, sid)
        exe = qj.get('执行') or {}
        if exe.get('状态') == '执行中' and int(exe.get('步号') or 0) >= 1:
            break
        time.sleep(0.15)
    assert qj, '排队后 /queue 应可读：' + srv.log()[-1500:]
    exe = qj.get('执行') or {}
    assert exe.get('状态') == '执行中', '排队消费期应有执行项：%s' % qj
    assert int(exe.get('步号') or 0) >= 1, '执行项步号应 ≥ 1：%s' % qj

    # 心跳年龄秒随真实时间增长
    age1 = int(exe.get('心跳年龄秒') or -1)
    time.sleep(0.5)
    qj2 = _queue(srv, sid)
    exe2 = qj2.get('执行') or {}
    age2 = int(exe2.get('心跳年龄秒') or -1)
    assert age2 >= age1, '心跳年龄秒应递增或由新心跳重置：%s → %s' % (qj, qj2)

    # 停止：10s 内释放占用 + 队列清空 + 会话有中止回执
    t0 = time.time()
    st, sb = srv.post('/api/task/stop', {'session_id': sid})
    assert st == 200 and json.loads(sb).get('ok') is True, (st, sb[:300])
    deadline = time.time() + 10
    done = False
    while time.time() < deadline:
        q = _queue(srv, sid)
        if q.get('忙') is False and int(q.get('深度') or 0) == 0:
            done = True
            break
        time.sleep(0.15)
    elapsed = time.time() - t0
    assert done, '停止后 10s 内应 忙=false 且 深度=0：%s（耗时 %.1fs）' % (q, elapsed)
    assert elapsed < 10, '释放耗时 %.1fs 应 < 10s' % elapsed
    texts = _texts(srv, sid)
    assert any(('中止' in x or '[失败]' in x) for x in texts), \
        '会话历史应有中止/失败回执：%s' % texts[-10:]

    # 停止后同一会话再发消息 → 直接 200 执行（不再 202 排队）
    st2, body2 = srv.post('/v1/chat/completions', {
        'messages': [{'role': 'user', 'content': '继续正常'}],
        'stream': True, 'session_id': sid})
    assert st2 == 200, '停止后再发应直接 200（实际 %s）：%s' % (st2, body2[:300])
    t.join(timeout=60)


@pytest.mark.timeout(300)
def test_空闲会话停止旧行为(srv):
    st, sb = srv.post('/api/task/stop', {'session_id': 't0556-idle-never-used'})
    assert st == 200, sb[:300]
    j = json.loads(sb)
    assert j.get('ok') is False, j
    assert j.get('理由') == '会话不在运行中', j


# ---------------------------------------------------------------------------
# 判据 6：源码接线断言（只增不改，后台不推流）
# ---------------------------------------------------------------------------
WEB = pathlib.Path(os.path.join(ROOT, 'src', 'web服务器.light')).read_text(encoding='utf-8')


def test_后台消费待办接线():
    start = WEB.index('段落 后台消费待办(')
    end = WEB.index('# ---- 实时推流的两个模块级段落', start)
    body = WEB[start:end]
    assert '开运行(排队键, 空, "后台")' in body, '后台消费轮次必须 开运行'
    assert '关运行(排队键)' in body, '后台消费轮次收尾必须 关运行'
    assert '是已请求停止(排队键)' in body, '后台消费轮次必须响应停止标志'
    assert '设心跳回调(排队键, 后台心跳)' in body, '后台消费轮次必须注册心跳回调'
    assert '字典删除(选项, "工具回调")' in body, '后台消费不得推流（工具回调须摘除）'
    # T-1155：后台消费不推流，但保留只收帧刷心跳的增量回调（不再整段摘空导致心跳冻死）
    assert '段落 后台空块' in WEB and '字典设置(选项, "增量回调", 后台空块)' in body, \
        '后台消费必须挂只收帧不投递的增量回调刷新心跳'
    assert '用户中止' in body, '停止后必须写中止回执'


def test_代理钩子接线():
    assert '段落 装T0556代理钩子()' in WEB, '必须有代理钩子安装函数'
    assert '代理类.驱动 为 新驱动' in WEB, '必须包装 代理循环.驱动 暴露代理句柄'
    assert '置代理(标识, 自己)' in WEB, '驱动包装必须 置代理'
    assert '代理类.执行步骤 为 新执行步' in WEB, '必须包装步边界写心跳'
    assert 'T0556发心跳("等待审批"' in WEB, '审批边界必须写 等待审批 心跳'
