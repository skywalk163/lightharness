# -*- coding: utf-8 -*-
"""T-0637：FreeBSD jail 默认联网（受控 NAT）+ 显式断网。

口径（本卡冻结）：
  - freebsd-jail 默认联网，且只走「vnet + epair + 宿主 pf nat」受控路径；
    运行器在 pf 未启用 / 缺 nat 规则时 fail-closed，绝不退回 ip4=inherit 共享栈。
  - 断网是显式 opt-out：策略 网络="off" / 无网络=真，或环境 DSH_JAIL_NETWORK=0；
    旧 --network / DSH_JAIL_NETWORK=1 语义兼容。
  - 其他后端（bwrap/seatbelt/windows-acl/landlock/rlimits）本卡不改行为。

驱动一律走 运行.py 子进程（与本仓既有 Light 行为测试同口径）。
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
C_SRC = os.path.join(ROOT, 'freebsd', 'dsh-jail-run.c')

BOOT = '''
从 沙箱_freebsd 导入 约束命令
从 沙箱统一 导入 约束, 设探测提供者
从 JSON 导入 序列化JSON

段落 假探测():
  返回 ["后端": "freebsd-jail", "执行强度": "full", "降级自": [], "降级详情": "", "探测结果": []]

段落 打印结果(标签, 值):
  打印(标签 + "=" + 序列化JSON(值))
'''


def _drive(tmp_path, name, body, env_extra=None):
    src = BOOT + '\n段落 主:\n' + body + '\n主()\n'
    path = tmp_path / name
    path.write_text(src, encoding='utf-8')
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env.pop('DSH_JAIL_NETWORK', None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, RUNNER, str(path)],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=240, env=env,
    )


def _results(proc):
    assert proc.returncode == 0, (
        f'驱动 rc={proc.returncode}\n--- stdout ---\n{proc.stdout[-2000:]}\n'
        f'--- stderr ---\n{proc.stderr[-2000:]}')
    out = {}
    for line in proc.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            try:
                out[k.strip()] = json.loads(v.strip())
            except json.JSONDecodeError:
                pass
    return out


def test_默认联网走受控标志(tmp_path):
    r = _results(_drive(tmp_path, 'x.light', '''
  设 策略 = ["模式": "read-only", "工作区根": "/tmp/ws"]
  设 结果 = 约束命令(["true"], 策略)
  打印结果("r", 结果)
'''))
    argv = r['r']['argv']
    assert '--network' in argv, f'默认 argv 应带 --network，实际 {argv}'
    assert '--no-network' not in argv
    assert r['r']['无网络'] is False, '默认联网时 无网络 必须为假'
    assert argv[5] == '--network' and argv[6] == '--'


def test_策略显式断网(tmp_path):
    r = _results(_drive(tmp_path, 'x.light', '''
  设 策略 = ["模式": "read-only", "工作区根": "/tmp/ws", "网络": "off"]
  设 结果 = 约束命令(["true"], 策略)
  打印结果("r", 结果)
  设 策略2 = ["模式": "read-only", "工作区根": "/tmp/ws", "无网络": 真]
  设 结果2 = 约束命令(["true"], 策略2)
  打印结果("r2", 结果2)
'''))
    assert '--no-network' in r['r']['argv']
    assert r['r']['无网络'] is True
    assert '--no-network' in r['r2']['argv']
    assert r['r2']['无网络'] is True


def test_环境变量断网与兼容(tmp_path):
    r0 = _results(_drive(tmp_path, 'x0.light', '''
  设 策略 = ["模式": "read-only", "工作区根": "/tmp/ws"]
  设 结果 = 约束命令(["true"], 策略)
  打印结果("r", 结果)
''', {'DSH_JAIL_NETWORK': '0'}))
    assert '--no-network' in r0['r']['argv']
    assert r0['r']['无网络'] is True

    r1 = _results(_drive(tmp_path, 'x1.light', '''
  设 策略 = ["模式": "read-only", "工作区根": "/tmp/ws"]
  设 结果 = 约束命令(["true"], 策略)
  打印结果("r", 结果)
''', {'DSH_JAIL_NETWORK': '1'}))
    assert '--network' in r1['r']['argv']
    assert r1['r']['无网络'] is False

    # 策略显式优先于环境：环境=0 时仍可用 "网络":"on" 强制联网（旧语义兼容）
    r2 = _results(_drive(tmp_path, 'x2.light', '''
  设 策略 = ["模式": "read-only", "工作区根": "/tmp/ws", "网络": "on"]
  设 结果 = 约束命令(["true"], 策略)
  打印结果("r", 结果)
''', {'DSH_JAIL_NETWORK': '0'}))
    assert '--network' in r2['r']['argv']
    assert r2['r']['无网络'] is False


def test_统一入口透传且逃生口不变(tmp_path):
    r = _results(_drive(tmp_path, 'x.light', '''
  设 忽略 = 设探测提供者(假探测)
  设 策略 = ["模式": "read-only", "工作区根": "/tmp/ws"]
  设 结果 = 约束(["true"], 策略)
  打印结果("r", 结果)
  设 策略断 = ["模式": "read-only", "工作区根": "/tmp/ws", "网络": "off"]
  设 结果断 = 约束(["true"], 策略断)
  打印结果("r断", 结果断)
  设 策略危 = ["模式": "danger-full-access", "工作区根": "/tmp/ws"]
  设 结果危 = 约束(["true"], 策略危)
  打印结果("r危", 结果危)
'''))
    assert r['r']['后端'] == 'freebsd-jail'
    assert r['r']['无网络'] is False
    assert '--network' in r['r']['argv']
    # 统一入口必须把显式断网透传给后端，而不是写死覆盖
    assert r['r断']['无网络'] is True
    assert '--no-network' in r['r断']['argv']
    # danger-full-access 仍是显式逃生口：不封装、无网络=假
    assert r['r危']['是逃生口'] is True
    assert r['r危']['argv'] == ['true']
    assert r['r危']['无网络'] is False


def test_其他后端声明不被本卡改动(tmp_path):
    r = _results(_drive(tmp_path, 'x.light', '''
  导入 os
  设 策略 = ["模式": "read-only", "工作区根": os.getcwd()]
  设 结果 = 约束(["true"], 策略)
  打印结果("r", 结果)
'''))
    backend = r['r']['后端']
    if backend == 'freebsd-jail':
        assert r['r']['无网络'] is False
    elif backend in ('landlock', 'rlimits'):
        assert r['r']['无网络'] is True
    elif backend == 'bwrap':
        assert r['r']['无网络'] is True
    elif backend in ('seatbelt', 'windows-acl', 'none'):
        assert r['r']['无网络'] is False
    else:
        raise AssertionError(f'未知后端 {backend}')


def test_C运行器语义静态锚点():
    text = open(C_SRC, encoding='utf-8').read()
    assert re.search(r'int\s+want_network\s*=\s*1\s*;', text), '默认必须联网（want_network=1）'
    assert '"--no-network"' in text, '必须提供显式断网开关 --no-network'
    assert 'DSH_JAIL_NETWORK' in text and '"0"' in text, 'DSH_JAIL_NETWORK=0 必须可断网'
    assert 'require_controlled_nat' in text, '联网前必须校验宿主受控 NAT 前置条件'
    assert '/sbin/pfctl' in text and '"-s", "nat"' in text, '必须实查 pf nat 规则'
    assert 'vnet' in text and 'jailparam_import(&jp[jpn], "new")' in text, '受控路径必须是 vnet'
    assert '"epair", "create"' in text, '必须创建独立 epair，而不是共享宿主栈'
    assert 'ip4"); jailparam_import(&jp[jpn], "inherit"' not in text, \
        '出网路径不得裸 ip4=inherit'
    assert 'dsh-jail-net: mode=controlled-nat' in text, '必须留可审计的联网身份日志'
