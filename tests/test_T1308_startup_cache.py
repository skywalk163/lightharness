# -*- coding: utf-8 -*-
"""T-1308：纯光明模块编译结果磁盘缓存（启动提速）。

判据：
  1. 纯光明探针模块：冷启动生成缓存；热启动命中缓存（不再重写缓存文件）且结果一致；
  2. 源码变更后缓存失效，拿到新结果；
  3. LIGHT_NO_CACHE=1 关闭磁盘缓存时不产生缓存文件、import 结果仍正确；
  4. 缓存文件损坏时静默回退即时编译，import 不失败且结果正确；
  5. 真实入口 `运行.py examples/运行Web服务器.light` 冷/热启动均能打印「web 服务已启动」，
     热启动显著快于冷启动（相对比例断言，不写死绝对耗时）。
"""
import os
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_ENTRY = 'examples/运行Web服务器.light'

_PROBE_SOURCE_V1 = '''# 纯光明实现：T-1308 缓存探针
段落 版本():
  返回 "v1"
'''

_PROBE_SOURCE_V2 = '''# 纯光明实现：T-1308 缓存探针
段落 版本():
  返回 "v2"
'''


def _find_compiler():
    cands = [os.environ.get('LIGHT_MERGE')]
    cands += [
        os.path.join(ROOT, '..', 'light'),
        os.path.join(ROOT, '..', 'light-merge'),
        os.path.join(ROOT, '..', 'duan-light-merge', 'light-merge'),
        os.path.join(ROOT, '..', '..', 'light'),
    ]
    for c in cands:
        if c and os.path.isdir(os.path.join(c, 'src')):
            return os.path.abspath(c)
    raise RuntimeError('找不到光明编译器（LIGHT_MERGE）')


def _clean_env(cache_dir, extra=None):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith('HARNESS_')
           and k not in ('LIGHT_NO_CACHE', 'NO_CACHE', 'LIGHT_MERGE')}
    env['PYTHONIOENCODING'] = 'utf-8'
    env['HARNESS_LIGHT_CACHE_DIR'] = str(cache_dir)
    env['LIGHT_MERGE'] = _find_compiler()
    if extra:
        env.update(extra)
    return env


def _run_probe(probe_dir, cache_dir, extra_env=None, timeout=180):
    lm = _find_compiler()
    code = f'''
import sys
sys.path.insert(0, {os.path.join(ROOT, 'stdlib')!r})
sys.path.insert(0, {os.path.join(ROOT, 'src')!r})
sys.path.insert(0, {lm!r})
sys.path.insert(0, {os.path.join(lm, 'src')!r})
sys.path.insert(0, {os.path.join(lm, 'antlrparser')!r})
sys.path.insert(0, {str(probe_dir)!r})
import _light_import_hook as h
h.install([{str(probe_dir)!r}, {os.path.join(ROOT, 'src')!r}, {os.path.join(ROOT, 'stdlib')!r}])
import 缓存探针模块
print("VAL=" + str(缓存探针模块.版本()))
'''
    proc = subprocess.run([sys.executable, '-c', code], cwd=ROOT,
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout,
                          env=_clean_env(cache_dir, extra_env))
    assert proc.returncode == 0, (proc.stdout[-800:], proc.stderr[-800:])
    val = None
    for line in proc.stdout.splitlines():
        if line.startswith('VAL='):
            val = line[4:].strip()
    assert val is not None, proc.stdout
    return val


def _cache_files(cache_dir):
    out = {}
    for base, _dirs, files in os.walk(str(cache_dir)):
        for name in files:
            if name.endswith('.lightc'):
                p = os.path.join(base, name)
                st = os.stat(p)
                out[p] = (st.st_mtime_ns, st.st_size)
    return out


def test_冷启动写缓存_热启动命中不重写(tmp_path):
    probe_dir = tmp_path / 'probe'
    probe_dir.mkdir()
    (probe_dir / '缓存探针模块.light').write_text(_PROBE_SOURCE_V1, encoding='utf-8')
    cache_dir = tmp_path / 'cache'

    assert _run_probe(probe_dir, cache_dir) == 'v1'
    files1 = _cache_files(cache_dir)
    assert files1, '冷启动后应生成 .lightc 缓存文件'

    assert _run_probe(probe_dir, cache_dir) == 'v1'
    files2 = _cache_files(cache_dir)
    assert files2 == files1, '热启动不应重写缓存文件（应直接命中磁盘缓存）'


def test_源码变更缓存失效(tmp_path):
    probe_dir = tmp_path / 'probe'
    probe_dir.mkdir()
    mod = probe_dir / '缓存探针模块.light'
    cache_dir = tmp_path / 'cache'
    mod.write_text(_PROBE_SOURCE_V1, encoding='utf-8')
    assert _run_probe(probe_dir, cache_dir) == 'v1'
    mod.write_text(_PROBE_SOURCE_V2, encoding='utf-8')
    assert _run_probe(probe_dir, cache_dir) == 'v2'
    assert len(_cache_files(cache_dir)) >= 2, '新旧源码应各自对应不同缓存键'


def test_关闭开关不写缓存(tmp_path):
    probe_dir = tmp_path / 'probe'
    probe_dir.mkdir()
    (probe_dir / '缓存探针模块.light').write_text(_PROBE_SOURCE_V1, encoding='utf-8')
    cache_dir = tmp_path / 'cache'
    assert _run_probe(probe_dir, cache_dir, {'LIGHT_NO_CACHE': '1'}) == 'v1'
    assert not _cache_files(cache_dir), 'LIGHT_NO_CACHE=1 时不应生成磁盘缓存'


def test_缓存损坏可回退(tmp_path):
    probe_dir = tmp_path / 'probe'
    probe_dir.mkdir()
    (probe_dir / '缓存探针模块.light').write_text(_PROBE_SOURCE_V1, encoding='utf-8')
    cache_dir = tmp_path / 'cache'
    assert _run_probe(probe_dir, cache_dir) == 'v1'
    files = _cache_files(cache_dir)
    assert files
    for p in files:
        with open(p, 'wb') as fh:
            fh.write(b'garbage-not-a-valid-cache\x00\xff')
    assert _run_probe(probe_dir, cache_dir) == 'v1', '缓存损坏时应回退即时编译并成功返回'


def _start_web_once(env, timeout=180):
    t0 = time.perf_counter()
    proc = subprocess.Popen([sys.executable, '-u', '运行.py', ENV_ENTRY], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding='utf-8', errors='replace', env=env)
    started = None
    lines = []
    try:
        for line in proc.stdout:
            lines.append(line)
            if started is None and 'web 服务已启动' in line:
                started = time.perf_counter() - t0
        rc = proc.wait(timeout=timeout)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    return rc, started, (time.perf_counter() - t0), ''.join(lines)


@pytest.mark.timeout(240)
def test_真实入口冷热启动提速(tmp_path):
    cache_dir = tmp_path / 'lightcache'
    home_dir = tmp_path / 'home'
    home_dir.mkdir()
    env = _clean_env(cache_dir, {
        'HARNESS_HOME': str(home_dir),
        'HARNESS_WEB_NO_OPEN': '1',
        'HARNESS_WEB_LIFETIME': '1',
        'HARNESS_WEB_MOCK': '1',
        'HARNESS_WEB_TOKEN': 't1308-token',
    })
    rc1, cold, total1, out1 = _start_web_once(env)
    assert rc1 == 0, out1[-1500:]
    assert cold is not None, '冷启动未打印 web 服务已启动：' + out1[-1500:]
    assert _cache_files(cache_dir), '冷启动后应生成编译缓存'
    rc2, warm, total2, out2 = _start_web_once(env)
    assert rc2 == 0, out2[-1500:]
    assert warm is not None, '热启动未打印 web 服务已启动：' + out2[-1500:]
    print('\nT-1308 冷启动=%.2fs 热启动=%.2fs（总耗时 %.2fs / %.2fs）' % (cold, warm, total1, total2))
    assert warm < cold * 0.5, ('热启动未显著提速', cold, warm)
    assert warm < cold - 3.0, ('热启动节省时间不足 3s', cold, warm)
