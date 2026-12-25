# -*- coding: utf-8 -*-
"""T-1309：编译器探测同时存在 light / light-merge 时优先 light-merge。

判据（临时假布局 + 子进程，真跑各入口的 _find_light_merge）：
  1. 运行.py：同时存在 ../light 与 ../light-merge → 选 light-merge；
  2. 显式 LIGHT_MERGE=.../light → 显式值仍最优先；
  3. 只有 ../light 时 → 回落选 light（无 light-merge 的布局不回归）；
  4. tests/conftest.py 与 scripts/互举反跑.py 与 运行.py 同口径；
  5. tests/test_T1186_DSH真实生态.py 的候选表里 light-merge 排在 light 前。
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _clean_env(extra=None):
    env = {k: v for k, v in os.environ.items()
           if k not in ('LIGHT_MERGE', 'LIGHTPLUGIN')
           and not k.startswith('HARNESS_')}
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra:
        env.update(extra)
    return env


def _fake_layout(tmp_path):
    """构造 tmp/{lightharness,light,light-merge} 假布局，复制真实探测入口文件。"""
    lh = tmp_path / 'lightharness'
    (lh / 'tests').mkdir(parents=True)
    (lh / 'scripts').mkdir(parents=True)
    shutil.copy2(os.path.join(ROOT, '运行.py'), lh / '运行.py')
    shutil.copy2(os.path.join(ROOT, 'tests', 'conftest.py'), lh / 'tests' / 'conftest.py')
    shutil.copy2(os.path.join(ROOT, 'scripts', '互举反跑.py'), lh / 'scripts' / '互举反跑.py')
    for name in ('light', 'light-merge'):
        (tmp_path / name / 'src').mkdir(parents=True)
    return lh, tmp_path / 'light', tmp_path / 'light-merge'


def _load_attr(entry_file, attr, env=None):
    code = (
        'import importlib.util\n'
        'spec = importlib.util.spec_from_file_location("m_probe", %r)\n'
        'm = importlib.util.module_from_spec(spec)\n'
        'spec.loader.exec_module(m)\n'
        'print("VAL=" + str(getattr(m, %r)))\n'
    ) % (str(entry_file), attr)
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=60,
                          env=_clean_env(env))
    assert proc.returncode == 0, (proc.stdout[-800:], proc.stderr[-800:])
    for line in proc.stdout.splitlines():
        if line.startswith('VAL='):
            return os.path.realpath(line[4:].strip())
    raise AssertionError(proc.stdout)


def test_运行脚本优先light_merge(tmp_path):
    lh, light, light_merge = _fake_layout(tmp_path)
    assert _load_attr(lh / '运行.py', 'LIGHT_MERGE') == os.path.realpath(str(light_merge))


def test_显式LIGHT_MERGE仍最优先(tmp_path):
    lh, light, _light_merge = _fake_layout(tmp_path)
    got = _load_attr(lh / '运行.py', 'LIGHT_MERGE', {'LIGHT_MERGE': str(light)})
    assert got == os.path.realpath(str(light))


def test_只有light时回落light(tmp_path):
    lh, light, light_merge = _fake_layout(tmp_path)
    shutil.rmtree(light_merge)
    assert _load_attr(lh / '运行.py', 'LIGHT_MERGE') == os.path.realpath(str(light))


def test_conftest同口径(tmp_path):
    lh, _light, light_merge = _fake_layout(tmp_path)
    assert _load_attr(lh / 'tests' / 'conftest.py', '_LM') == os.path.realpath(str(light_merge))


def test_互举反跑同口径(tmp_path):
    lh, _light, light_merge = _fake_layout(tmp_path)
    got = _load_attr(lh / 'scripts' / '互举反跑.py', 'LIGHT_MERGE')
    assert got == os.path.realpath(str(light_merge))


def test_T1186候选表light_merge在light前():
    src = open(os.path.join(ROOT, 'tests', 'test_T1186_DSH真实生态.py'), encoding='utf-8').read()
    start = src.index('def _find_light_merge(')
    end = src.index('\ndef ', start + 10)
    body = src[start:end]
    assert body.index("'light-merge')") < body.index("'light')"), body
