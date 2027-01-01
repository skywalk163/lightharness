# -*- coding: utf-8 -*-
"""T-1842 后续：HMR 后台轮询线程「休眠→sleep」回归。

现场（T-1842 报告）：src/web服务器.light 的 HMR后台循环 调用了未导入的 休眠(0.05)
（文件顶部只 `从 time 导入 time, time_ns, sleep`），HARNESS_HMR=1 时后台轮询线程
启动即 NameError 静默退出：HMR服务快照 运行=True、轮询次数=0，后续 rebuilt 帧永不推送。

本用例真起 web服务器.HMR确保轮询器（HARNESS_HMR=1），等 >1 个轮询周期后断言
轮询次数 >= 1（线程活着且真的在轮询）；非开发模式不启动线程、轮询次数保持 0。
反跑点：把 sleep(0.05) 改回 休眠(0.05) → 轮询次数=0 必红。
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 180

_ENV_DROP = ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_TOOL_ROOTS',
             'HARNESS_MAX_STEPS', 'HARNESS_ASYNC_LOOP', 'HARNESS_HMR',
             'HARNESS_DEV_MODE', 'LIGHTPLUGIN', 'T1843_ROOT')


def _run_driver(tmp_path, src, extra_env=None):
    script = tmp_path / 'driver.light'
    script.write_text(src, encoding='utf-8')
    env = os.environ.copy()
    for key in _ENV_DROP:
        env.pop(key, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        [sys.executable, RUNNER, str(script)],
        cwd=ROOT, env=env, capture_output=True, text=True,
        timeout=TIMEOUT_SEC, encoding='utf-8', errors='replace',
    )
    assert proc.returncode == 0, (
        'light 驱动失败:\nSTDOUT:\n%s\nSTDERR:\n%s' % (proc.stdout, proc.stderr)
    )
    values = {}
    for line in proc.stdout.splitlines():
        m = re.match(r'^([^\s=]+)=(.*)$', line.rstrip('\r\n'))
        if m:
            values[m.group(1)] = m.group(2)
    return proc.stdout, values


def _make_plugin_root(tmp_path):
    lp = tmp_path / 'lightplugin'
    plugin_dir = lp / '插件'
    for name in ('甲', '乙'):
        d = plugin_dir / name
        d.mkdir(parents=True)
        (d / (name + '.light')).write_text('# %s v1\n' % name, encoding='utf-8')
    data_root = tmp_path / 'data'
    data_root.mkdir()
    return lp, data_root


_DRIVER = r'''
从 web服务器 导入 HMR确保轮询器, HMR停止服务, HMR服务快照
从 时间管理 导入 休眠
设 轮 为 HMR确保轮询器(环境变量("T1843_ROOT", ""))
设 前 为 HMR服务快照()["轮询器"]["轮询次数"]
休眠(1.3)
设 快 为 HMR服务快照()
打印("运行=" + 转字符串(快["运行"]))
打印("前=" + 转字符串(前))
打印("后=" + 转字符串(快["轮询器"]["轮询次数"]))
设 忽略停 为 HMR停止服务()
打印("停后运行=" + 转字符串(HMR服务快照()["运行"]))
'''


def test_hmr_background_loop_polls_when_dev_mode(tmp_path):
    """HARNESS_HMR=1：后台线程活着并推进轮询次数（修复前恒 0）。"""
    lp, data_root = _make_plugin_root(tmp_path)
    _, v = _run_driver(tmp_path, _DRIVER, {
        'HARNESS_HMR': '1',
        'LIGHTPLUGIN': str(lp),
        'T1843_ROOT': str(data_root),
    })
    assert v['运行'] == 'True'
    assert int(v['后']) >= 1, (
        'HARNESS_HMR=1 下后台轮询线程未推进：前=%s 后=%s' % (v['前'], v['后']))
    assert int(v['后']) > int(v['前'])
    assert v['停后运行'] == 'False'


def test_hmr_background_loop_not_started_outside_dev_mode(tmp_path):
    """非开发模式：不启动后台线程，轮询次数保持 0。"""
    lp, data_root = _make_plugin_root(tmp_path)
    _, v = _run_driver(tmp_path, _DRIVER, {
        'LIGHTPLUGIN': str(lp),
        'T1843_ROOT': str(data_root),
    })
    assert v['运行'] == 'False'
    assert int(v['后']) == 0
