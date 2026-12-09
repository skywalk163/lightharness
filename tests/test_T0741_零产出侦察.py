# -*- coding: utf-8 -*-
"""T-0742：零产出侦察守卫验收。

判据：
  a) 纯逻辑（examples/test_侦察预算.light）：参数各不同的 4/8/12 步只读 → GENTLE/DETAILED/HARD；
     成功写入清零；失败写入不清零；指纹未知不误报；阈值 fail-loud。
  b) 反跑：把 侦察预算.light 的「计入只读」改成同工具名才计数 → a 立红（证明没退回 exact-match）。
  c) 静态：代理.light 两条驱动都接 侦察预算；重复提醒器已接线并补导出；来源 kind 存在。
  d) E2E：真起服务端 + mock，5 步 read_file（参数各不同、worktree clean）→
     模型上下文里出现 GENTLE 提醒、会话消息层带 source.kind，且 5 次调用全被执行（未否决）。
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
AGENT = os.path.join(ROOT, 'src', '代理.light')
RECON = os.path.join(ROOT, 'src', '侦察预算.light')
REPEAT = os.path.join(ROOT, 'src', '重复提醒.light')
ENTRY = os.path.join(ROOT, 'src', '总入口.light')
WEB = os.path.join(ROOT, 'src', 'web服务器.light')
TOKEN = 't0741-token'
BOOT_TIMEOUT = 180


def _py():
    return sys.executable


def _read(path):
    return pathlib.Path(path).read_text(encoding='utf-8')


def _env(extra=None):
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
    # 与 运行.py 的自动探测同口径（兼容 ../light / ../light-merge 两种布局）。
    # 必须按本仓真实位置解析：反跑用临时仓的运行器，按临时目录探测会找不到编译器。
    for cand in (os.path.join(ROOT, '..', 'light'), os.path.join(ROOT, '..', 'light-merge'),
                 os.path.join(ROOT, '..', '..', 'light'),
                 os.path.join(ROOT, '..', '..', 'light-merge'),
                 os.path.join(ROOT, '..', 'duan-light-merge', 'light-merge')):
        if os.path.isdir(os.path.join(cand, 'src')):
            env['LIGHT_MERGE'] = os.path.normpath(cand)
            break
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra:
        env.update(extra)
    return env


def _run_light(script, env=None, cwd=None, timeout=300, runner=None):
    return subprocess.run([_py(), runner or RUNNER, script], cwd=cwd or ROOT, env=env or _env(),
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout)


# ---------------------------------------------------------------------------
# a：纯逻辑
# ---------------------------------------------------------------------------
def test_a_纯逻辑判据全绿():
    r = _run_light(os.path.join('examples', 'test_侦察预算.light'))
    assert r.returncode == 0, ('纯逻辑判据失败', r.stdout[-2000:], r.stderr[-2000:])


def test_b_反跑同参数才计数立即红():
    """把判据改成「同工具名才算只读」= 退回 exact-match → 参数各不同的用例必须立红。"""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='t0742-rev-'))
    try:
        shutil.copy2(RUNNER, tmp / '运行.py')
        shutil.copytree(os.path.join(ROOT, 'src'), tmp / 'src')
        shutil.copytree(os.path.join(ROOT, 'stdlib'), tmp / 'stdlib')
        (tmp / 'examples').mkdir()
        shutil.copy2(os.path.join(ROOT, 'examples', 'test_侦察预算.light'),
                     tmp / 'examples' / 'test_侦察预算.light')
        src_path = tmp / 'src' / '侦察预算.light'
        src = src_path.read_text(encoding='utf-8')
        anchor = '设 计入只读 为 结果成功 == 真 且 是否只读 == 真'
        assert anchor in src, '反跑锚点不在（判据被改写过）'
        src_path.write_text(src.replace(
            anchor,
            '设 计入只读 为 结果成功 == 真 且 是否只读 == 真 且 工具名 == 上次工具', 1),
            encoding='utf-8')
        r = _run_light(os.path.join('examples', 'test_侦察预算.light'),
                       env=_env(), cwd=str(tmp), runner=str(tmp / '运行.py'))
        assert r.returncode != 0, ('反跑没红：判据失效', r.stdout[-1500:])
        assert '断言失败' in (r.stdout + r.stderr), (r.stdout[-800:], r.stderr[-800:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# c：静态接线
# ---------------------------------------------------------------------------
def test_c_两条驱动都接侦察预算():
    src = _read(AGENT)
    assert src.count('侦察预算') >= 2, '代理.light 未同时接 驱动/驱动异步'
    assert src.count('推提醒事件()') >= 4, '步边界 + 轮末兜底应在两条路径各有一处'
    assert '重复提醒器.观察(' in src, '重复提醒器 未接线'
    assert '造用户消息带来源' in src, '提醒没有走 user/message 来源构造器'
    assert 'repeat-tool-reminder' in src and 'repeat-tool-reminder' in _read(RECON), \
        '来源 kind 未标注'


def test_c_只读真源与导出():
    src = _read(AGENT)
    recon = _read(RECON)
    assert '工具之可逆性(己.注册表, 注册名) == 级只读' in src \
        and '工具可逆性(注册名) == 级只读' in src, \
        '只读判定必须复用 工具面装配.可逆性表'
    # 不许在守卫模块里另造一张逐名「哪些工具只读」的表
    for name in ('"读文件"', '"grep"', '"read_file"'):
        assert name not in recon, ('守卫里另造了只读表: %s' % name)
    assert '导出' in _read(REPEAT), '重复提醒.light 仍未补导出'
    assert '校验阈值' in recon, '阈值口径未复用'
    assert 'subprocess.run' in _read(ENTRY) and 'timeout = 0.2' in _read(ENTRY), \
        '工作区指纹未设 200ms 超时'
    assert 'HARNESS_RECON_FINGERPRINT' in _read(ENTRY), '宿主固定指纹注入点缺失'
    assert '设提醒落库器' in _read(WEB), '提醒未落消息层'


# ---------------------------------------------------------------------------
# d：真服务 E2E
# ---------------------------------------------------------------------------
_MOCK = r'''
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REQLOG = sys.argv[1]
COUNT = {}


def frame(content=None, finish=None, tools=None):
    delta = {}
    if content is not None:
        delta["content"] = content
    if tools is not None:
        delta["tool_calls"] = tools
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def pack(frames):
    return "".join("data: " + json.dumps(f, ensure_ascii=False) + "\n\n" for f in frames) \
        + "data: [DONE]\n\n"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        with open(REQLOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(body, ensure_ascii=False) + "\n")
        for m in reversed(body.get("messages") or []):
            c = m.get("content")
            user = c if isinstance(c, str) else "".join(
                b.get("text", "") for b in c if isinstance(b, dict)) if isinstance(c, list) else ""
            if m.get("role") == "user":
                break
        key = "T0741侦察"
        COUNT[key] = COUNT.get(key, 0) + 1
        step = COUNT[key]
        if step <= 5:
            # 每步参数都不同（不同文件），五次都是成功的只读调用。
            tc = [{
                "index": 0, "id": "call_t0741_%d" % step, "type": "function",
                "function": {"name": "read_file",
                             "arguments": json.dumps({"路径": "probe%d.txt" % step},
                                                     ensure_ascii=False)}
            }]
            raw = pack([
                frame("", None, None),
                frame("侦察第%d步 " % step, None),
                frame(None, "tool_calls", tc),
            ]).encode("utf-8")
        else:
            raw = pack([frame("", None, None), frame("T0741 实现完成", "stop")]).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
        self.wfile.flush()


srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
print(srv.server_address[1], flush=True)
srv.serve_forever()
'''


class _Mock:
    def __init__(self, work, paths):
        self.reqlog = work / 'reqlog.jsonl'
        self.script = work / 'mockllm.py'
        self.script.write_text(_MOCK, encoding='utf-8')
        self.proc = subprocess.Popen([_py(), '-u', str(self.script), str(self.reqlog)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding='utf-8', cwd=str(work))
        line = self.proc.stdout.readline()
        if not line or not line.strip().isdigit():
            raise RuntimeError('mock 起不来: ' + (self.proc.stderr.read() or '')[-600:])
        self.port = int(line.strip())

    @property
    def endpoint(self):
        return 'http://127.0.0.1:%d/chat/completions' % self.port

    def requests(self):
        if not self.reqlog.exists():
            return []
        out = []
        for line in self.reqlog.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                out.append(json.loads(line))
            except Exception:
                pass
        return out

    def stop(self):
        try:
            self.proc.kill()
            self.proc.wait(timeout=10)
        except Exception:
            pass


class _Server:
    def __init__(self, work, llm, gitdir, fake_git_dir=None):
        self.work = work
        self.port_file = work / 'port.txt'
        self.log_path = work / 'server.log'
        env = _env({
            'HARNESS_WEB_TOKEN': TOKEN, 'HARNESS_WEB_NO_OPEN': '1',
            'HARNESS_PORT_FILE': str(self.port_file), 'HARNESS_HOME': str(work / 'home'),
            'HARNESS_CWD': str(gitdir), 'HARNESS_WEB_LIFETIME': '900',
            'HARNESS_WEB_MOCK': '0', 'HARNESS_ENDPOINT': llm.endpoint,
            'HARNESS_API_KEY': 'mock-key', 'HARNESS_MODEL': 'mock',
            'HARNESS_MAX_STEPS': '8',
            # 宿主显式注入固定指纹：E2E 只验证「连续只读 × 零改动」的判据链路，
            # 不把宿主机 git 的冷启动/PATHEXT 差异变成判据的一部分。
            'HARNESS_RECON_FINGERPRINT': 't0742-head|clean',
        })
        if fake_git_dir:
            # 服务端指纹走 PATH 上的 git。用只读桩消除宿主机 git 冷启动/负载抖动
            # （生产实现仍是 200ms 超时的真 git，桩只让 E2E 判据确定）。
            env['PATH'] = str(fake_git_dir) + os.pathsep + env.get('PATH', '')
        self._log = open(self.log_path, 'w', encoding='utf-8')
        self.proc = subprocess.Popen([_py(), RUNNER, SERVER_SCRIPT],
                                     stdout=self._log, stderr=subprocess.STDOUT,
                                     text=True, encoding='utf-8', cwd=str(work), env=env)
        self.port = self._port()

    def _port(self):
        end = time.time() + BOOT_TIMEOUT
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError('服务提前退出: ' + self.log()[-1200:])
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
        raise RuntimeError('服务 180s 未起: ' + self.log()[-1200:])

    def log(self):
        try:
            self._log.flush()
            return self.log_path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            return ''

    def get(self, path):
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path),
                                     headers={'X-Auth-Token': TOKEN})
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return resp.status, resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8', 'replace')

    def post(self, path, body):
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path),
                                     data=data, method='POST',
                                     headers={'Content-Type': 'application/json; charset=utf-8',
                                              'X-Auth-Token': TOKEN})
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return resp.status, resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8', 'replace')

    def new_session(self):
        st, body = self.post('/api/sessions', {'标题': 'T0741侦察'})
        assert st == 200, (st, body[:300])
        return json.loads(body)['id']

    def detail(self, sid):
        st, body = self.get('/api/sessions/%s' % sid)
        assert st == 200, (st, body[:300])
        return json.loads(body)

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


def _git(*args, cwd):
    r = subprocess.run(['git'] + list(args), cwd=str(cwd), capture_output=True,
                       text=True, encoding='utf-8', errors='replace')
    assert r.returncode == 0, ('git 失败', args, r.stderr[-400:])


def _fake_git(work):
    """只给服务端 PATH 用的只读 git 桩：status=空、HEAD=固定串，绝写不了盘。"""
    d = work / 'fakebin'
    d.mkdir(exist_ok=True)
    if os.name == 'nt':
        (d / 'git.bat').write_text(
            '@echo off\r\n'
            'if "%~1"=="status" (\r\n  echo.\r\n  exit /b 0\r\n)\r\n'
            'if "%~1"=="rev-parse" (\r\n  echo t0742-head\r\n  exit /b 0\r\n)\r\n'
            'exit /b 1\r\n', encoding='ascii')
    else:
        p = d / 'git'
        p.write_text('#!/bin/sh\n'
                     'if [ "$1" = status ]; then echo ""; exit 0; fi\n'
                     'if [ "$1" = rev-parse ]; then echo t0742-head; exit 0; fi\n'
                     'exit 1\n', encoding='ascii')
        p.chmod(0o755)
    return d


@pytest.fixture(scope='module')
def e2e():
    work = pathlib.Path(tempfile.mkdtemp(prefix='t0742-e2e-'))
    gitdir = work / 'repo'
    gitdir.mkdir()
    _git('init', '-q', cwd=gitdir)
    paths = []
    for i in range(1, 6):
        p = gitdir / ('probe%d.txt' % i)
        p.write_text('T0742 只读探针 %d\n' % i, encoding='utf-8')
        paths.append(str(p))
    _git('add', 'probe1.txt', 'probe2.txt', 'probe3.txt', 'probe4.txt', 'probe5.txt', cwd=gitdir)
    _git('-c', 'user.email=t0742@local', '-c', 'user.name=T0742',
         'commit', '-q', '-m', 'init', cwd=gitdir)
    llm = _Mock(work, paths)
    srv = None
    try:
        srv = _Server(work, llm, gitdir, fake_git_dir=_fake_git(work))
        yield srv, llm, gitdir
    finally:
        if srv:
            srv.stop()
        llm.stop()
        shutil.rmtree(work, ignore_errors=True)


@pytest.mark.timeout(300)
def test_d_真服务五步只读注入提醒且不否决(e2e):
    srv, llm, gitdir = e2e
    sid = srv.new_session()
    st, body = srv.post('/v1/chat/completions', {
        'messages': [{'role': 'user', 'content': 'T0741侦察：只读五个探针后实现'}],
        'stream': True, 'session_id': sid})
    assert st == 200, (st, body[:400])

    # SSE 里工具调用/结果各 5 次 = 五次全部执行，守卫没有否决或改写调用。
    assert body.count('"种类": "工具调用"') >= 5, \
        ('五次工具调用没有全部执行', body[:600], srv.log()[-1200:])
    assert body.count('"种类": "工具结果"') >= 5, \
        ('五次工具结果没有全部落事件', body[:600], srv.log()[-1200:])

    rows = []
    end = time.time() + 60
    while time.time() < end:
        rows = srv.detail(sid).get('消息') or []
        if any(r.get('状态') == 'advisory'
               and (r.get('来源') or {}).get('kind') == 'repeat-tool-reminder'
               for r in rows):
            break
        time.sleep(0.3)
    advisory = [r for r in rows if r.get('状态') == 'advisory'
                and (r.get('来源') or {}).get('kind') == 'repeat-tool-reminder']
    assert advisory, ('没有 advisory 提醒落进会话消息层', rows[-8:], srv.log()[-1500:])
    assert any('你已连续 4 步只读' in str(r.get('内容', '')) for r in advisory), \
        ('第4步 GENTLE 文案缺失', advisory)
    # git 指纹必须一直是 clean：中途任何写盘都会让守卫失去触发条件。
    status = subprocess.run(['git', 'status', '--porcelain'], cwd=str(gitdir),
                            capture_output=True, text=True, encoding='utf-8')
    assert status.stdout.strip() == '', ('测试工作区被改动', status.stdout)

    # 红线：提醒必须进模型上下文（下一趟请求的 messages 里能读到）。
    reqs = llm.requests()
    assert len(reqs) >= 6, ('模型请求不足 6 趟', len(reqs))
    hit = False
    for req in reqs[1:]:
        for msg in req.get('messages') or []:
            c = msg.get('content')
            text = c if isinstance(c, str) else ''.join(
                b.get('text', '') for b in c if isinstance(b, dict)) if isinstance(c, list) else ''
            if '你已连续 4 步只读' in text:
                hit = True
    assert hit, ('提醒没有进模型上下文', [len(r.get('messages') or []) for r in reqs])
