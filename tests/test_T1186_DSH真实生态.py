# -*- coding: utf-8 -*-
"""T-1186：lightharness 真实 DSH 生态插件端到端。

判据：
  1. 真实光明插件「DSH插件桥」同步：DSH_BRIDGE_CONFIG 的四字段
     （hostModules / autoStubServices / applyTimeoutMs / quietPluginStderr）
     透传到生成的 mcp.json（args 含 serve、--profile、--host-modules、
     --auto-stub-services、--apply-timeout 5000、--quiet-plugin-stderr）；
     同步返回显示 dsh-ecosystem 与 dsh-needs-llm 均 loaded 且带 stubbedServices。
  2. HARNESS_MCP_CONFIG 指向同步产出的 mcp.json：`组装注册表("standard")`
     工具面含 `mcp__dsh__ecosystem_echo`，bash 仍在；真实调用 isError=False，
     文本含宿主模块值 HOST-OK、桩凭据 CRED-OK 与入参文本；空 text 返回可读错误。
  3. 另一份配置 autoStubServices:false（无 hostModules）：同步状态里
     dsh-needs-llm 为 skipped / missing_service:llm，args 不再带相关开关。

依赖：
  - 本机有 node、lightplugin 仓有 T-1184 侧车 host.mjs、T-1185 光明插件
    DSH插件桥.light 与夹具 dsh-ecosystem / dsh-needs-llm。
  - 缺 node / 侧车 / 光明插件 / 光明编译器 / 夹具缺失时 skip 并打印原因；
    侧车在但夹具缺失属契约漂移，直接 fail。
不联网、不依赖 ~/.dsh 或本机真实 mcp.json。
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')

_STRIP = (
    'HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_HOME', 'HARNESS_PRESET',
    'HARNESS_MCP_CONFIG', 'HARNESS_MCP_TOOLS', 'DSH_HOME',
    'HARNESS_PERMISSION_MODE', 'HARNESS_API_KEY', 'HARNESS_ENDPOINT',
    'HARNESS_MODEL', 'HARNESS_WEB_TOKEN', 'HARNESS_TOKEN', 'HARNESS_BIND',
    'DSH_BRIDGE_CONFIG', 'DSH_BRIDGE_NODE', 'DSH_BRIDGE_SIDECAR',
    'DSH_BRIDGE_HOST_MODULES', 'DSH_BRIDGE_CRED_DEMO', 'LIGHTPLUGIN',
    'LIGHTHARNESS',
)


def _has_light_merge(path):
    return bool(path) and os.path.isdir(os.path.join(path, 'src'))


def _find_lightplugin():
    """定位 lightplugin 仓：显式 env > 向上找 sibling/lightplugin、祖先下 dswork/lightplugin > 常见路径。

    同一层可能有指向旧工作树的 lightplugin 软链，因此优先选带 T-1183/T-1184/T-1185
    产物（侧车 host.mjs 与 光明插件 DSH插件桥.light）的候选。
    """
    cands = []
    explicit = os.environ.get('LIGHTPLUGIN')
    if explicit:
        cands.append(explicit)
    here = ROOT
    for _ in range(8):
        here = os.path.dirname(here)
        if not here or here == os.path.dirname(here):
            break
        cands.append(os.path.join(here, 'lightplugin'))
        cands.append(os.path.join(here, 'dswork', 'lightplugin'))
    cands += [
        os.path.join(os.path.expanduser('~'), 'dswork', 'lightplugin'),
        '/home/skywalk/dswork/lightplugin',
    ]
    found = []
    seen = set()
    for c in cands:
        if not c:
            continue
        key = os.path.abspath(c)
        if key in seen:
            continue
        seen.add(key)
        if os.path.isdir(os.path.join(c, '插件')):
            score = 0
            if os.path.isfile(os.path.join(c, '插件', 'DSH插件桥', 'sidecar', 'host.mjs')):
                score += 2
            if os.path.isfile(os.path.join(c, '插件', 'DSH插件桥', 'DSH插件桥.light')):
                score += 1
            found.append((score, c))
    if not found:
        return None
    found.sort(key=lambda item: item[0], reverse=True)
    return found[0][1]


def _find_light_merge(lightplugin):
    """定位光明编译器仓：显式 env > lightplugin 兄弟 light / light-merge > 常见路径。"""
    cands = []
    explicit = os.environ.get('LIGHT_MERGE')
    if explicit:
        cands.append(explicit)
    # T-1309：与 运行.py 同口径，同时存在时优先活跃的 light-merge 检出。
    for base in (os.path.dirname(ROOT), os.path.dirname(lightplugin or '')):
        if base:
            cands.append(os.path.join(base, 'light-merge'))
            cands.append(os.path.join(base, 'light'))
    cands += [
        os.path.join(os.path.expanduser('~'), 'dswork', 'light-merge'),
        os.path.join(os.path.expanduser('~'), 'dswork', 'light'),
        '/home/skywalk/dswork/light',
    ]
    for c in cands:
        if _has_light_merge(c):
            return c
    return None


def _base_env(lightplugin, light_merge, extra=None):
    env = {k: v for k, v in os.environ.items() if k not in _STRIP}
    if lightplugin:
        env['LIGHTPLUGIN'] = lightplugin
    if light_merge:
        env['LIGHT_MERGE'] = light_merge
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra:
        env.update(extra)
    return env


def _node_path():
    exe = shutil.which('node')
    if not exe:
        return None
    try:
        r = subprocess.run([exe, '-e', 'process.stdout.write(process.execPath)'],
                           capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    val = (r.stdout or '').strip()
    if not val or not os.path.isabs(val):
        return None
    return val


def _parse_kv(stdout):
    kv = {}
    for line in (stdout or '').splitlines():
        if '=' in line and not line.startswith('['):
            k, v = line.split('=', 1)
            kv.setdefault(k.strip(), v.strip())
    return kv


def _run_light(runner, source, work, name, env, cwd=None, timeout=300):
    path = pathlib.Path(work) / (name + '.light')
    path.write_text(source, encoding='utf-8')
    proc = subprocess.run([sys.executable, runner, str(path)],
                          cwd=str(cwd or ROOT), capture_output=True, text=True,
                          timeout=timeout, env=env)
    out = (proc.stdout or '') + (proc.stderr or '')
    return proc.returncode, out, _parse_kv(proc.stdout)


def _norm_real(p):
    return os.path.realpath(os.path.normpath(str(p)))


def _as_bool(value):
    """光明 转字符串(布尔) 可能是 True/False 或 真/假，统一解析。"""
    text = str(value).strip().lower()
    if text in ('true', '真', '1'):
        return True
    if text in ('false', '假', '0'):
        return False
    return None


def _args_pair(args, flag):
    """返回 flag 后紧跟的值列表（支持重复出现）。"""
    vals = []
    for i, a in enumerate(args):
        if a == flag and i + 1 < len(args):
            vals.append(args[i + 1])
    return vals


def _plugin_map(states):
    return {str(p.get('name')): p for p in (states or []) if isinstance(p, dict)}


@pytest.fixture(scope='module')
def eco(work):
    node = _node_path()
    if not node:
        pytest.skip('本机缺 node，跳过 T-1186 真实生态端到端用例')
    lp = _find_lightplugin()
    if not lp:
        pytest.skip('未找到 lightplugin 仓（可设 LIGHTPLUGIN），跳过 T-1186')
    sidecar = os.path.join(lp, '插件', 'DSH插件桥', 'sidecar', 'host.mjs')
    if not os.path.isfile(sidecar):
        pytest.skip('缺少 T-1184 侧车（%s 不存在），跳过 T-1186' % sidecar)
    plugin_light = os.path.join(lp, '插件', 'DSH插件桥', 'DSH插件桥.light')
    if not os.path.isfile(plugin_light):
        pytest.skip('缺少 T-1185 光明插件（%s 不存在），跳过 T-1186' % plugin_light)
    lp_runner = os.path.join(lp, '运行.py')
    if not os.path.isfile(lp_runner):
        pytest.skip('缺少 lightplugin 运行器（%s 不存在），跳过 T-1186' % lp_runner)
    lm = _find_light_merge(lp)
    if not lm:
        pytest.skip('未找到光明编译器仓（可设 LIGHT_MERGE），跳过 T-1186')

    fixtures = os.path.join(lp, '插件', 'DSH插件桥', 'sidecar', 'tests',
                            'fixtures', 'plugins')
    for name in ('dsh-ecosystem', 'dsh-needs-llm'):
        src = os.path.join(fixtures, name)
        if not os.path.isdir(src):
            pytest.fail('契约漂移：侧车在但夹具 %s 缺失: %s' % (name, src))

    def read_version(name):
        try:
            data = json.loads(pathlib.Path(fixtures, name, 'package.json')
                              .read_text(encoding='utf-8'))
            return str(data.get('version') or '0.1.0')
        except Exception:
            return '0.1.0'

    # 主 profile：dsh-ecosystem + dsh-needs-llm
    profile = work / 'root' / 'profiles' / 'web'
    nm = profile / 'node_modules'
    nm.mkdir(parents=True, exist_ok=True)
    (profile / 'package.json').write_text(json.dumps(
        {'name': 't1186-profile', 'private': True,
         'dependencies': {
             'dsh-ecosystem': read_version('dsh-ecosystem'),
             'dsh-needs-llm': read_version('dsh-needs-llm'),
         }}, ensure_ascii=False, indent=2), encoding='utf-8')
    for name in ('dsh-ecosystem', 'dsh-needs-llm'):
        shutil.copytree(os.path.join(fixtures, name), str(nm / name))

    # 对照 profile：只有 dsh-needs-llm
    profile2 = work / 'root2' / 'profiles' / 'web'
    nm2 = profile2 / 'node_modules'
    nm2.mkdir(parents=True, exist_ok=True)
    (profile2 / 'package.json').write_text(json.dumps(
        {'name': 't1186-profile-off', 'private': True,
         'dependencies': {'dsh-needs-llm': read_version('dsh-needs-llm')}},
        ensure_ascii=False, indent=2), encoding='utf-8')
    shutil.copytree(os.path.join(fixtures, 'dsh-needs-llm'),
                    str(nm2 / 'dsh-needs-llm'))

    # host-modules 根：node_modules/@deepseek-ai/fake-host
    host_root = work / 'host'
    pkg_dir = host_root / 'node_modules' / '@deepseek-ai' / 'fake-host'
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / 'package.json').write_text(json.dumps(
        {'name': '@deepseek-ai/fake-host', 'version': '1.0.0',
         'type': 'module', 'main': 'index.js'}, ensure_ascii=False, indent=2),
        encoding='utf-8')
    (pkg_dir / 'index.js').write_text(
        'export const hostValue = "HOST-OK";\n', encoding='utf-8')

    config1 = work / 'dsh-bridge.json'
    config1.write_text(json.dumps({
        'enabled': True,
        'profile': str(profile),
        'hostModules': [str(host_root)],
        'autoStubServices': True,
        'applyTimeoutMs': 5000,
        'quietPluginStderr': True,
    }, ensure_ascii=False, indent=2), encoding='utf-8')

    config2 = work / 'dsh-bridge-off.json'
    config2.write_text(json.dumps({
        'enabled': True,
        'profile': str(profile2),
        'autoStubServices': False,
    }, ensure_ascii=False, indent=2), encoding='utf-8')

    empty_home = work / 'empty_home'
    empty_home.mkdir(exist_ok=True)
    empty_cwd = work / 'empty_cwd'
    empty_cwd.mkdir(exist_ok=True)

    return {
        'node': node, 'lp': lp, 'lp_runner': lp_runner, 'lm': lm,
        'sidecar': os.path.abspath(sidecar),
        'profile': profile, 'profile2': profile2,
        'host_root': host_root, 'config1': config1, 'config2': config2,
        'mcp1': work / 'mcp1.json', 'mcp2': work / 'mcp2.json',
        'empty_home': empty_home, 'empty_cwd': empty_cwd,
    }


@pytest.fixture(scope='module')
def work():
    p = pathlib.Path(tempfile.mkdtemp(prefix='t1186_'))
    try:
        yield p
    finally:
        shutil.rmtree(p, ignore_errors=True)


_DRIVER_SYNC = r'''
从 DSH插件桥 导入 DSH桥同步
从 JSON 导入 解析JSON, 序列化JSON

段落 主():
  设 出 为 DSH桥同步({})
  打印 "SYNC_ISERR=" + 转字符串(出["isError"])
  设 数据 为 解析JSON(转字符串(出["content"]))
  打印 "SYNC_OK=" + 转字符串(数据["ok"])
  打印 "SYNC_ERROR=" + 转字符串(数据["错误"])
  打印 "SYNC_MCP=" + 转字符串(数据["mcp路径"])
  打印 "SYNC_TOOLS=" + 序列化JSON(数据["工具名"])
  打印 "SYNC_PLUGINS=" + 序列化JSON(数据["插件状态"])
  打印 "SYNC_HOSTMODULES=" + 序列化JSON(数据["hostModules"])

主()
'''

_DRIVER_ECO_CALL = r'''
从 总入口 导入 组装注册表
从 内置核心转换 导入 转字符串
从 JSON 导入 序列化JSON

段落 块文本(结果):
  设 文 为 ""
  如果 type(结果) == dict 且 结果.包含("content"):
    设 内 为 结果["content"]
    如果 type(内) == list:
      遍历 块 之 内:
        如果 type(块) == dict 且 块.包含("text"):
          设 文 为 文 + 转字符串(块["text"])
    否则:
      设 文 为 转字符串(内)
  否则:
    设 文 为 转字符串(结果)
  返回 文

段落 主():
  设 标 为 组装注册表("standard")
  设 名表 为 标.名单()
  打印 "ECO_HAS_TOOL=" + 转字符串(名表.包含("mcp__dsh__ecosystem_echo"))
  打印 "ECO_HAS_BASH=" + 转字符串(名表.包含("bash"))
  设 判 为 标.执行("mcp__dsh__ecosystem_echo", 序列化JSON(["text": "hi"]))
  打印 "ECO_ISERR=" + 转字符串(判["isError"])
  打印 "ECO_TEXT=" + 块文本(判)
  设 判坏 为 标.执行("mcp__dsh__ecosystem_echo", 序列化JSON(["text": ""]))
  打印 "ECO_BAD_ISERR=" + 转字符串(判坏["isError"])
  打印 "ECO_BAD_TEXT=" + 块文本(判坏)

主()
'''


def _run_sync(eco, work, config, mcp_path, name):
    env = _base_env(eco['lp'], eco['lm'], {
        'DSH_BRIDGE_CONFIG': str(config),
        'HARNESS_MCP_CONFIG': str(mcp_path),
        'HARNESS_HOME': str(eco['empty_home']),
        'DSH_BRIDGE_NODE': eco['node'],
        'LIGHTHARNESS': ROOT,
    })
    return _run_light(eco['lp_runner'], _DRIVER_SYNC, work, name, env,
                      cwd=str(eco['empty_cwd']))


def _check_sync_on(eco, work):
    rc, out, kv = _run_sync(eco, work, eco['config1'], eco['mcp1'], 't1186_sync_on')
    assert rc == 0, ('光明插件同步 driver 应 rc=0\n' + out[-6000:])
    assert _as_bool(kv.get('SYNC_ISERR')) is False, ('DSH桥同步 应 isError=False', kv, out[-4000:])
    assert _as_bool(kv.get('SYNC_OK')) is True, ('同步结果 ok 应为真', kv, out[-4000:])
    assert _norm_real(kv.get('SYNC_MCP', '')) == _norm_real(eco['mcp1']), (
        '同步应写到 HARNESS_MCP_CONFIG 指定的 mcp.json', kv, out[-4000:])

    assert eco['mcp1'].is_file(), ('同步应生成 mcp.json', str(eco['mcp1']), out[-4000:])
    cfg = json.loads(eco['mcp1'].read_text(encoding='utf-8'))
    servers = cfg.get('mcpServers') or []
    if isinstance(servers, dict):
        entries = [dict(v, name=k) for k, v in servers.items()]
    else:
        entries = servers
    dsh_entry = next((e for e in entries if str(e.get('name')) == 'dsh'), None)
    assert dsh_entry is not None, ('mcp.json 应含 dsh 条目', entries)
    args = list(dsh_entry.get('args') or [])
    assert _norm_real(dsh_entry.get('command', '')) == _norm_real(eco['node']), (
        'dsh 条目 command 应为 node 绝对路径', dsh_entry)
    assert len(args) >= 2, ('args 至少含侧车与 serve', args)
    assert _norm_real(args[0]) == _norm_real(eco['sidecar']), (
        'args[0] 应为侧车 host.mjs', args)
    assert args[1] == 'serve', ('args[1] 应为 serve', args)

    profiles = _args_pair(args, '--profile')
    assert len(profiles) == 1, ('--profile 应只出现一次', args)
    assert _norm_real(profiles[0]) == _norm_real(eco['profile']), (
        '--profile 应为配置中的 profile 绝对路径', profiles, eco['profile'])
    host_mods = _args_pair(args, '--host-modules')
    assert len(host_mods) == 1, ('应传且只传一次 --host-modules', args)
    assert _norm_real(host_mods[0]) == _norm_real(eco['host_root']), (
        '--host-modules 应等于配置的 hostModules 目录', host_mods, eco['host_root'])
    assert '--auto-stub-services' in args, ('应传 --auto-stub-services', args)
    timeouts = _args_pair(args, '--apply-timeout')
    assert timeouts == ['5000'], ('--apply-timeout 应为 5000', timeouts, args)
    assert '--quiet-plugin-stderr' in args, ('应传 --quiet-plugin-stderr', args)

    plugins = _plugin_map(json.loads(kv.get('SYNC_PLUGINS', '[]') or '[]'))
    assert 'dsh-ecosystem' in plugins, ('同步返回应含 dsh-ecosystem 状态', plugins)
    assert plugins['dsh-ecosystem'].get('status') == 'loaded', (
        'dsh-ecosystem 应 loaded', plugins['dsh-ecosystem'])
    stub_eco = set(plugins['dsh-ecosystem'].get('stubbedServices') or [])
    assert {'credentials', 'commands', 'llm'} <= stub_eco, (
        'dsh-ecosystem 应透出 stubbedServices', plugins['dsh-ecosystem'])
    assert 'dsh-needs-llm' in plugins, ('同步返回应含 dsh-needs-llm 状态', plugins)
    assert plugins['dsh-needs-llm'].get('status') == 'loaded', (
        'dsh-needs-llm 应 loaded（llm 用桩满足）', plugins['dsh-needs-llm'])
    assert 'llm' in (plugins['dsh-needs-llm'].get('stubbedServices') or []), (
        'dsh-needs-llm 的 stubbedServices 应含 llm', plugins['dsh-needs-llm'])

    reported_host = json.loads(kv.get('SYNC_HOSTMODULES', '[]') or '[]')
    assert any(_norm_real(h) == _norm_real(eco['host_root']) for h in reported_host), (
        '同步返回 hostModules 应含配置目录', reported_host, str(eco['host_root']))
    tools = json.loads(kv.get('SYNC_TOOLS', '[]') or '[]')
    assert any('ecosystem_echo' in str(t) for t in tools), (
        '同步返回工具名应含 ecosystem_echo', tools)


def _check_tool_call(eco, work):
    env = _base_env(eco['lp'], eco['lm'], {
        'HARNESS_MCP_CONFIG': str(eco['mcp1']),
        'HARNESS_HOME': str(eco['empty_home']),
        'DSH_BRIDGE_CRED_DEMO': 'CRED-OK',
    })
    rc, out, kv = _run_light(RUNNER, _DRIVER_ECO_CALL, work, 't1186_eco_call',
                             env, cwd=str(eco['empty_cwd']))
    assert rc == 0, ('lightharness driver 应 rc=0\n' + out[-6000:])
    assert _as_bool(kv.get('ECO_HAS_TOOL')) is True, (
        'standard 工具面应含 mcp__dsh__ecosystem_echo', kv, out[-4000:])
    assert _as_bool(kv.get('ECO_HAS_BASH')) is True, ('standard 应保留 bash', kv)
    assert _as_bool(kv.get('ECO_ISERR')) is False, ('真实生态工具调用应 isError=False', kv, out[-4000:])
    text = kv.get('ECO_TEXT', '') + '\n' + out
    assert 'HOST-OK' in text, ('返回文本应含宿主模块值 HOST-OK', kv, out[-4000:])
    assert 'CRED-OK' in text, ('返回文本应含桩凭据 CRED-OK', kv, out[-4000:])
    assert 'hi' in text, ('返回文本应含入参文本 hi', kv, out[-4000:])
    assert _as_bool(kv.get('ECO_BAD_ISERR')) is True, ('空 text 应 isError=True', kv, out[-4000:])
    bad_text = kv.get('ECO_BAD_TEXT', '') + '\n' + out
    assert ('text must be a non-empty string' in bad_text or
            '工具执行失败' in bad_text or '参数' in bad_text), (
        '空 text 错误文本应可读', kv, out[-4000:])


def _check_sync_off(eco, work):
    rc, out, kv = _run_sync(eco, work, eco['config2'], eco['mcp2'], 't1186_sync_off')
    assert rc == 0, ('光明插件同步 driver(off) 应 rc=0\n' + out[-6000:])
    assert _as_bool(kv.get('SYNC_ISERR')) is False, ('同步(off) 应 isError=False', kv, out[-4000:])
    assert _as_bool(kv.get('SYNC_OK')) is True, ('同步(off) 结果 ok 应为真', kv, out[-4000:])

    plugins = _plugin_map(json.loads(kv.get('SYNC_PLUGINS', '[]') or '[]'))
    assert 'dsh-needs-llm' in plugins, ('同步返回应含 dsh-needs-llm 状态', plugins)
    entry = plugins['dsh-needs-llm']
    assert entry.get('status') == 'skipped', (
        'autoStubServices=false 时 dsh-needs-llm 应 skipped', entry)
    assert entry.get('reason') == 'missing_service:llm', (
        '跳过原因应为 missing_service:llm', entry)
    tools = json.loads(kv.get('SYNC_TOOLS', '[]') or '[]')
    assert not any('llm_tool' in str(t) for t in tools), (
        '缺 llm 服务时不应注册 llm_tool', tools)

    assert eco['mcp2'].is_file(), ('同步(off) 应生成 mcp.json', str(eco['mcp2']))
    cfg = json.loads(eco['mcp2'].read_text(encoding='utf-8'))
    servers = cfg.get('mcpServers') or []
    if isinstance(servers, dict):
        entries = [dict(v, name=k) for k, v in servers.items()]
    else:
        entries = servers
    dsh_entry = next((e for e in entries if str(e.get('name')) == 'dsh'), None)
    assert dsh_entry is not None, ('mcp.json(off) 应含 dsh 条目', entries)
    args = list(dsh_entry.get('args') or [])
    assert '--auto-stub-services' not in args, (
        'autoStubServices=false 不应传 --auto-stub-services', args)
    assert '--host-modules' not in args, (
        '未配置 hostModules 不应传 --host-modules', args)
    assert '--quiet-plugin-stderr' not in args, (
        'quietPluginStderr 默认假不应传 --quiet-plugin-stderr', args)
    profiles = _args_pair(args, '--profile')
    assert len(profiles) == 1 and _norm_real(profiles[0]) == _norm_real(eco['profile2']), (
        '--profile 应指向对照 profile', profiles, eco['profile2'])

@pytest.mark.timeout(300)
def test_DSH真实生态端到端(eco, work):
    """三段串行：同步透传四字段 → standard 工具面真实调用 → 关闭自动桩对照。"""
    _check_sync_on(eco, work)
    _check_tool_call(eco, work)
    _check_sync_off(eco, work)
