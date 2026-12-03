# -*- coding: utf-8 -*-
"""T-0617 静态资源缓存头：Cache-Control + ETag + 条件请求 304。

背景：静态响应此前只有 Content-Type 一个头，浏览器缓存全靠启发式，
前端发版后旧 CSS/JS 继续生效（现场 0.88：磁盘样式已最新，浏览器仍按旧样式
渲染，硬刷新才恢复——根本原因无 Cache-Control/ETag/Last-Modified 任一）。

锁五件事（e2e：子进程起真服务 + 真套接字，不起 mock 路由层）：
  1. 首次 GET → 200，带 Cache-Control: no-cache 与 ETag（SHA256 内容指纹前 16 位、带引号）；
  2. 同资源重复 GET 的 ETag 稳定；不同资源 ETag 不同；
  3. If-None-Match 命中 → 304 且响应体为空（弱比较：W/ 前缀、任意大小写同样命中）；
  4. If-None-Match 不命中 → 200 完整内容；
  5. 404 路径不带 ETag；CORS 头不受影响（默认开）。

静态目录用受控临时目录（内容已知 → ETag 可与 hashlib 对拍，锁死"只认内容"红线，
不依赖仓库 webui 文件的任何内容变化）。写法照抄 test_T0557：环境变量起
examples/运行Web服务器.light（mock 模式），HARNESS_PORT_FILE 拿端口，urllib 发请求。
"""
import hashlib
import os
import socket
import subprocess
import sys
import time

import pytest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SERVER_SCRIPT = os.path.join(ROOT, 'examples', '运行Web服务器.light')
BOOT_TIMEOUT = 180

CSS_BODY = 'body{margin:0} /* t0617 */'
JS_BODY = '// t0617 stub app'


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


def _get(url, headers=None, timeout=60):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


@pytest.fixture(scope='module')
def base_url(tmp_path_factory):
    work = tmp_path_factory.mktemp('t0617')
    ui = work / 'webui'
    ui.mkdir()
    # 纯 ASCII 内容：光明的 SHA256 是 strlen 版 C 实现，与 hashlib 对 ASCII 完全一致
    (ui / 'style.css').write_text(CSS_BODY, encoding='utf-8')
    (ui / 'app.js').write_text(JS_BODY, encoding='utf-8')
    port_file = work / 'port.txt'
    env = _env({
        'HARNESS_WEB_MOCK': '1', 'HARNESS_WEB_NO_OPEN': '1',
        'HARNESS_WEB_UI_DIR': str(ui),
        'HARNESS_ROOT': str(work / 'root'), 'HARNESS_HOME': str(work),
        'HARNESS_WEB_TOKEN': 't0617-token',
        'HARNESS_PORT_FILE': str(port_file),
        'HARNESS_WEB_LIFETIME': '900',
    })
    log_path = work / 'server.log'
    log = open(log_path, 'w', encoding='utf-8')
    proc = subprocess.Popen([sys.executable, RUNNER, SERVER_SCRIPT],
                            stdout=log, stderr=subprocess.STDOUT,
                            text=True, encoding='utf-8', cwd=str(work), env=env)
    try:
        port = ''
        end = time.time() + BOOT_TIMEOUT
        while time.time() < end:
            if proc.poll() is not None:
                log.close()
                raise RuntimeError('服务提前退出：' + log_path.read_text(encoding='utf-8', errors='replace')[-1500:])
            try:
                raw = port_file.read_text(encoding='utf-8').strip()
            except OSError:
                raw = ''
            if raw:
                try:
                    with socket.create_connection(('127.0.0.1', int(raw)), timeout=1):
                        port = raw
                        break
                except OSError:
                    pass
            time.sleep(0.2)
        if not port:
            raise RuntimeError('服务 %ds 未起' % BOOT_TIMEOUT)
        yield 'http://127.0.0.1:%s' % port
    finally:
        proc.kill()
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
        log.close()


def _expect_etag(body_text):
    return '"' + hashlib.sha256(body_text.encode('utf-8')).hexdigest()[:16] + '"'


def test_首次请求200并带缓存头(base_url):
    status, headers, body = _get(base_url + '/style.css')
    assert status == 200, (status, headers)
    assert body.decode('utf-8') == CSS_BODY
    cc = headers.get('Cache-Control')
    assert cc == 'no-cache', cc
    etag = headers.get('ETag')
    assert etag and etag.startswith('"') and etag.endswith('"'), etag
    assert len(etag) == 18, etag  # 两侧引号 + 16 位十六进制
    # 红线：ETag 只认内容（与 hashlib 对拍；不掺 mtime/路径）
    assert etag == _expect_etag(CSS_BODY), (etag, _expect_etag(CSS_BODY))


def test_同资源etag稳定_不同资源不同(base_url):
    s1, h1, _ = _get(base_url + '/style.css')
    s2, h2, _ = _get(base_url + '/style.css')
    s3, h3, _ = _get(base_url + '/app.js')
    assert (s1, s2, s3) == (200, 200, 200)
    assert h1.get('ETag') == h2.get('ETag'), '同资源 ETag 必须稳定（确定性）'
    assert h1.get('ETag') != h3.get('ETag'), '不同资源 ETag 必须不同'
    assert h3.get('ETag') == _expect_etag(JS_BODY)


def test_if_none_match_命中返回304空体(base_url):
    _, headers, _ = _get(base_url + '/style.css')
    etag = headers.get('ETag')
    # 强校验命中
    status, headers2, body = _get(base_url + '/style.css', {'If-None-Match': etag})
    assert status == 304, (status, body[:200])
    assert body == b'', '304 必须无响应体'
    assert headers2.get('ETag') == etag, '304 也要带同一个 ETag'
    assert headers2.get('Cache-Control') == 'no-cache'
    # 弱比较（RFC 7232）：W/ 前缀也算命中
    status_w, _, body_w = _get(base_url + '/style.css', {'If-None-Match': 'W/' + etag})
    assert status_w == 304 and body_w == b''
    # 大小写不敏感（urllib 发的是 If-none-match；取头值 必须兜住任意大小写）
    status_c, _, body_c = _get(base_url + '/style.css', {'if-none-match': etag})
    assert status_c == 304 and body_c == b''


def test_if_none_match_不命中返回200(base_url):
    status, headers, body = _get(base_url + '/style.css', {'If-None-Match': '"deadbeefdeadbeef"'})
    assert status == 200, status
    assert body.decode('utf-8') == CSS_BODY, '不命中必须回完整内容'


def test_404路径不带etag(base_url):
    status, headers, _ = _get(base_url + '/not-in-whitelist.js')
    assert status == 404, status
    assert 'ETag' not in headers, headers
    assert 'Cache-Control' not in headers


def test_cors头不受影响(base_url):
    status, headers, _ = _get(base_url + '/style.css')
    assert status == 200
    assert headers.get('Access-Control-Allow-Origin') == '*', headers
