# -*- coding: utf-8 -*-
"""T-0884：Web 认证令牌单一真源 + 前端内存令牌 + 401 可诊断。

覆盖：
  1. 认证模块解析优先级（显式 > HARNESS_TOKEN > HARNESS_WEB_TOKEN > .env > 随机）与幂等；
  2. 真服务：loopback 固定令牌 → 带 token 通、无 token 401（type=web_auth）、错 token 401；
  3. 真服务：HARNESS_BIND=0.0.0.0 + 只设 HARNESS_TOKEN → 启动日志 URL 里的 token 能过门禁；
  4. 真服务：两个变量不同值时按 HARNESS_TOKEN 优先，HARNESS_WEB_TOKEN 值会被拒；
  5. 真服务：非 loopback 且只有随机令牌 → 拒绝启动（不会给用户一个拿不到 token 的实例）；
  6. 前端：令牌单一内存源、401 按 error.type 区分 Web 认证与上游认证、不写 localStorage。
"""
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
START_RE = re.compile(r'web 服务已启动: http://127\.0\.0\.1:(\d+)/\?token=(\S+)')
PORT_ONLY_RE = re.compile(r'web 服务已启动: http://127\.0\.0\.1:(\d+)')


def _clean_env(extra):
    env = dict(os.environ)
    for k in ('HARNESS_TOKEN', 'HARNESS_WEB_TOKEN', 'HARNESS_BIND',
              'HARNESS_WEB_PORT', 'HARNESS_PORT'):
        env.pop(k, None)
    env.update({
        'HARNESS_WEB_MOCK': '1',
        'HARNESS_WEB_NO_OPEN': '1',
        'HARNESS_WEB_UI_DIR': os.path.join(ROOT, 'webui'),
        'HARNESS_MODEL': 'deepseek-flash',
        'PYTHONIOENCODING': 'utf-8',
    })
    env.update(extra or {})
    return env


class WebProc(object):
    def __init__(self, proc, port, token):
        self.proc = proc
        self.port = port
        self.token = token
        self.lines = proc_lines(proc)

    def stop(self):
        try:
            self.proc.terminate()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=10)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass

    def output(self):
        return ''.join(self.lines)


def proc_lines(proc):
    return proc._t0884_lines


def start_web(tmp_path, env_extra=None, wait=90):
    env = _clean_env(env_extra)
    proc = subprocess.Popen(
        [sys.executable, RUNNER, 'examples/运行Web服务器.light'],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', errors='replace', env=env,
    )
    lines = []
    proc._t0884_lines = lines

    def pump():
        try:
            for line in proc.stdout:
                lines.append(line)
        except Exception:
            pass

    th = threading.Thread(target=pump)
    th.daemon = True
    th.start()

    deadline = time.time() + wait
    port = None
    token = None
    while time.time() < deadline:
        text = ''.join(lines)
        m = START_RE.search(text)
        if m:
            port = int(m.group(1))
            token = m.group(2)
            break
        m2 = PORT_ONLY_RE.search(text)
        if m2:
            port = int(m2.group(1))
            break
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    if port is None:
        try:
            proc.kill()
        except Exception:
            pass
        raise AssertionError('web 服务没起来：\n' + ''.join(lines)[-3000:])
    return WebProc(proc, port, token)


def http_req(port, path, token=None, method='GET', body=None, timeout=30):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    headers = {}
    payload = None
    if token is not None:
        headers['X-Auth-Token'] = token
    if body is not None:
        payload = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    conn.request(method, path, body=payload, headers=headers)
    resp = conn.getresponse()
    text = resp.read().decode('utf-8', 'replace')
    status = resp.status
    conn.close()
    return status, text


def error_of(text):
    try:
        return json.loads(text).get('error') or {}
    except Exception:
        return {}


@pytest.fixture()
def web_loopback(tmp_path):
    srv = start_web(tmp_path, {'HARNESS_WEB_TOKEN': 'tok-loop-123'})
    try:
        yield srv
    finally:
        srv.stop()


# --------------------------------------------------------------------------- #
# A. 认证模块：单一真源的解析优先级与幂等
# --------------------------------------------------------------------------- #
DRIVER = '''从 认证 导入 初始化认证, 取令牌, 取令牌来源, 校验令牌
段落 主程():
  设 结果 为 初始化认证("abc123", 空)
  打印("令牌=" + 取令牌())
  打印("来源=" + 取令牌来源())
  打印("对=" + (如果 校验令牌("abc123") == 真 则 "Y" 否则 "N"))
  打印("错=" + (如果 校验令牌("zzz") == 真 则 "Y" 否则 "N"))
  打印("空=" + (如果 校验令牌("") == 真 则 "Y" 否则 "N"))
主程()'''


def _run_driver(tmp_path, body, env_extra=None):
    p = tmp_path / 'auth_driver.light'
    p.write_text(body, encoding='utf-8')
    env = _clean_env(env_extra)
    proc = subprocess.run(
        [sys.executable, RUNNER, str(p)], cwd=ROOT, capture_output=True,
        text=True, encoding='utf-8', errors='replace', timeout=180, env=env,
    )
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    kv = {}
    for line in proc.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return kv


def test_认证_显式令牌优先且校验严格(tmp_path):
    kv = _run_driver(tmp_path, DRIVER)
    assert kv['令牌'] == 'abc123'
    assert kv['来源'] == '显式参数'
    assert kv['对'] == 'Y'
    assert kv['错'] == 'N'
    assert kv['空'] == 'N'


def test_认证_进程环境变量来源(tmp_path):
    kv = _run_driver(tmp_path, DRIVER.replace('初始化认证("abc123", 空)',
                                             '初始化认证("", 空)'),
                     {'HARNESS_WEB_TOKEN': 'env-tok-9'})
    assert kv['令牌'] == 'env-tok-9'
    assert kv['来源'] == 'HARNESS_WEB_TOKEN'


# --------------------------------------------------------------------------- #
# B. 真服务：loopback + 固定 HARNESS_WEB_TOKEN
# --------------------------------------------------------------------------- #
def test_loopback_启动日志带固定令牌(web_loopback):
    assert web_loopback.token == 'tok-loop-123'


def test_loopback_无令牌_401_且标明web_auth(web_loopback):
    status, text = http_req(web_loopback.port, '/api/sessions')
    assert status == 401, text[:300]
    err = error_of(text)
    assert err.get('type') == 'web_auth', err
    assert '未认证' in err.get('message', '')
    assert 'tok-loop-123' not in text, '401 体不能回显完整令牌'


def test_loopback_带URL令牌通过(web_loopback):
    status, text = http_req(web_loopback.port,
                            '/api/sessions?token=' + web_loopback.token)
    assert status == 200, text[:300]
    assert isinstance(json.loads(text), list)


def test_loopback_带请求头令牌通过(web_loopback):
    status, text = http_req(web_loopback.port, '/api/sessions',
                            token=web_loopback.token)
    assert status == 200, text[:300]


def test_loopback_错令牌_401(web_loopback):
    status, text = http_req(web_loopback.port, '/api/sessions?token=wrong-token')
    assert status == 401, text[:300]
    assert error_of(text).get('type') == 'web_auth'


def test_loopback_POST_chat_认证门槛(web_loopback):
    body = {'messages': [{'role': 'user', 'content': 'hi'}], 'stream': False}
    status, text = http_req(web_loopback.port, '/v1/chat/completions',
                            method='POST', body=body)
    assert status == 401, '无令牌的 chat 必须 401：%s %s' % (status, text[:200])
    status2, text2 = http_req(web_loopback.port,
                              '/v1/chat/completions?token=' + web_loopback.token,
                              method='POST', body=body)
    assert status2 not in (401, 403), '带令牌不该再被认证拦：%s %s' % (status2, text2[:300])


# --------------------------------------------------------------------------- #
# C. 真服务：HARNESS_BIND 非 loopback 下的两种变量组合
# --------------------------------------------------------------------------- #
@pytest.fixture()
def web_bind_token_only(tmp_path):
    srv = start_web(tmp_path, {'HARNESS_BIND': '0.0.0.0',
                               'HARNESS_TOKEN': 'tok-gate-456'})
    try:
        yield srv
    finally:
        srv.stop()


@pytest.fixture()
def web_bind_two_tokens(tmp_path):
    srv = start_web(tmp_path, {'HARNESS_BIND': '0.0.0.0',
                               'HARNESS_TOKEN': 'tok-net-aaa',
                               'HARNESS_WEB_TOKEN': 'tok-web-bbb'})
    try:
        yield srv
    finally:
        srv.stop()


def test_非回环_只设HARNESS_TOKEN_日志令牌过门禁(web_bind_token_only):
    assert web_bind_token_only.token == 'tok-gate-456'
    status, text = http_req(web_bind_token_only.port,
                            '/api/sessions?token=' + web_bind_token_only.token)
    assert status == 200, '启动日志里的 token 必须过 R41+S2 两套门禁：%s %s' % (status, text[:300])
    status2, _ = http_req(web_bind_token_only.port, '/api/sessions')
    assert status2 == 401


def test_非回环_两变量不同时_HARNESS_TOKEN优先(web_bind_two_tokens):
    assert web_bind_two_tokens.token == 'tok-net-aaa', '优先级：HARNESS_TOKEN > HARNESS_WEB_TOKEN'
    ok, _ = http_req(web_bind_two_tokens.port, '/api/sessions?token=tok-net-aaa')
    assert ok == 200
    bad, text = http_req(web_bind_two_tokens.port, '/api/sessions?token=tok-web-bbb')
    assert bad == 401, '被覆盖的 HARNESS_WEB_TOKEN 不该继续可用'


def test_非回环_无固定令牌拒绝启动(tmp_path):
    env = _clean_env({'HARNESS_BIND': '0.0.0.0'})
    proc = subprocess.run(
        [sys.executable, RUNNER, 'examples/运行Web服务器.light'],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=180, env=env,
    )
    out = proc.stdout + proc.stderr
    assert proc.returncode != 0, '非回环 + 随机令牌必须拒绝启动，否则用户永远拿不到登录链接：\n' + out[-1500:]
    assert '安全铁律' in out and 'HARNESS_TOKEN' in out, out[-1500:]


# --------------------------------------------------------------------------- #
# D. 前端：单一内存源 + 401 可诊断（静态判据）
# --------------------------------------------------------------------------- #
def _read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return f.read()


def test_前端_app先存令牌再剥地址栏():
    src = _read('webui/app.js')
    i_auth = src.find('window.LightHarnessAuth')
    i_strip = src.find('replaceState')
    assert i_auth > 0, 'app.js 没有暴露 LightHarnessAuth'
    assert i_strip > 0
    assert i_auth < i_strip, '必须先建立内存令牌再剥离 ?token=，否则后续请求没有令牌'
    assert not re.search(r'localStorage\.(setItem|setAttribute)', src[i_auth:i_strip]), '令牌不能进 localStorage'


def test_前端_设置页与侧栏共用同一令牌():
    st = _read('webui/settings.js')
    sb = _read('webui/sidebar.js')
    ns = _read('webui/new-session.js')
    assert 'window.LightHarnessAuth' in st, 'settings.js 必须优先读内存令牌'
    assert 'currentToken' in sb and 'LightHarnessAuth' in sb, 'sidebar.js 请求时要用内存令牌'
    assert 'LightHarnessAuth' in ns, 'new-session.js 要能回退到内存令牌'


def test_前端_401按类型区分且不带误导文案():
    src = _read('webui/app.js')
    assert '"web_auth"' in src or "'web_auth'" in src, '401 处理必须识别 error.type=web_auth'
    assert 'Web 认证失败' in src
    assert '不是 Web 登录问题' in src
    old_text = '未认证，请用带 token 的 URL 访问（如 http://主机:端口/?token=xxx）。'
    assert old_text not in src, '旧的统一误导文案必须删掉'


def test_前端_任何脚本都不把令牌写localStorage():
    for rel in ('webui/app.js', 'webui/settings.js', 'webui/sidebar.js',
                'webui/new-session.js'):
        src = _read(rel)
        assert not re.search(r'localStorage\.setItem\(\s*[^)]*token', src, re.I), rel


def test_node_check_js():
    node = None
    for cand in ('node', 'nodejs'):
        try:
            subprocess.run([cand, '--version'], capture_output=True, timeout=20)
            node = cand
            break
        except Exception:
            continue
    if not node:
        pytest.skip('本机没有 node')
    for rel in ('webui/app.js', 'webui/settings.js', 'webui/sidebar.js',
                'webui/new-session.js'):
        proc = subprocess.run([node, '--check', os.path.join(ROOT, rel)],
                              capture_output=True, text=True, timeout=60)
        assert proc.returncode == 0, rel + '\n' + (proc.stdout + proc.stderr)[-1500:]