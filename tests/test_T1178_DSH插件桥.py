# -*- coding: utf-8 -*-
"""T-1178：DSH 侧车经 MCP 进入 lightharness 生产工具面，且可真实调用。

判据：
  A. driver 1：`组装注册表("standard")` 名单含 `mcp__dsh__text_stats`，`bash` 仍在；
     `HARNESS_MCP_TOOLS=0` 时不再出现 `mcp__dsh__*`（回归对照）。
  B. driver 2：从注册表执行 `mcp__dsh__text_stats`（"hello world", charsPerToken=2）
     → isError 假，文本含 `chars=11; words=2; tokens=6`；
     非法参数（charsPerToken=0 / 空 text）→ isError 真，文本可读，不崩装配。
  C. driver 3：不设 HARNESS_MCP_CONFIG，把 mcp.json 放 `<tmp>/data/mcp.json`，
     `组装注册表("standard", 数据根)` 仍挂出 `mcp__dsh__text_stats`。

依赖：T-1176 已合入 main 的 `lightplugin/插件/DSH插件桥/sidecar/host.mjs` 与夹具
`tests/fixtures/plugins/dsh-text-stats`。缺 node 或缺侧车 → skip；侧车在但夹具缺失 → fail。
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
    'DSH_BRIDGE_CONFIG', 'DSH_BRIDGE_NODE', 'DSH_BRIDGE_SIDECAR', 'LIGHTPLUGIN',
)


def _find_lightplugin():
    here = ROOT
    for _ in range(8):
        here = os.path.dirname(here)
        if not here or here == os.path.dirname(here):
            break
        cand = os.path.join(here, 'lightplugin')
        if os.path.isdir(cand):
            return cand
    return None


def _env(extra=None):
    env = {k: v for k, v in os.environ.items() if k not in _STRIP}
    lp = _find_lightplugin()
    if lp:
        env['LIGHTPLUGIN'] = lp
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra:
        env.update(extra)
    return env


def _run_light(source, work, name, cwd=None, extra_env=None):
    path = pathlib.Path(work) / (name + '.light')
    path.write_text(source, encoding='utf-8')
    proc = subprocess.run([sys.executable, RUNNER, str(path)],
                          cwd=str(cwd or ROOT), capture_output=True, text=True,
                          timeout=300, env=_env(extra_env))
    kv = {}
    for line in (proc.stdout or '').splitlines():
        if '=' in line and not line.startswith('['):
            k, v = line.split('=', 1)
            kv.setdefault(k.strip(), v.strip())
    return proc.returncode, (proc.stdout or '') + (proc.stderr or ''), kv


def _missing_module(out):
    return ('生产挂载' in out) and ('No module named' in out or 'ModuleNotFound' in out or '导入失败' in out)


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


@pytest.fixture(scope='module')
def dsh(work):
    """构造隔离的临时 profile / mcp.json；缺 node 或缺侧车 skip，夹具缺失 fail。"""
    node = _node_path()
    if not node:
        pytest.skip('本机缺 node，跳过 T-1178 DSH 侧车端到端用例')
    lp = _find_lightplugin()
    if not lp:
        pytest.skip('未找到 sibling lightplugin 仓，跳过 T-1178')
    host = os.path.join(lp, '插件', 'DSH插件桥', 'sidecar', 'host.mjs')
    if not os.path.isfile(host):
        pytest.skip('缺少 T-1176 侧车（%s 不存在），跳过 T-1178' % host)
    fixture_src = os.path.join(lp, '插件', 'DSH插件桥', 'sidecar', 'tests',
                               'fixtures', 'plugins', 'dsh-text-stats')
    if not os.path.isdir(fixture_src):
        pytest.fail('契约漂移：侧车在但夹具 dsh-text-stats 缺失: %s' % fixture_src)

    profile = work / 'profiles' / 'web'
    nm = profile / 'node_modules'
    nm.mkdir(parents=True, exist_ok=True)
    (profile / 'package.json').write_text(json.dumps(
        {'name': 't1178-profile', 'private': True,
         'dependencies': {'dsh-text-stats': '0.1.0'}}, ensure_ascii=False, indent=2),
        encoding='utf-8')
    shutil.copytree(fixture_src, str(nm / 'dsh-text-stats'))

    def mcp_json(path):
        cfg = {'mcpServers': [{
            'name': 'dsh',
            'command': node,
            'args': [host, 'serve', '--profile', str(profile)],
        }]}
        path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
        return path

    explicit = mcp_json(work / 'mcp_explicit.json')
    data_root = work / 'data'
    data_root.mkdir(exist_ok=True)
    dataroot_mcp = mcp_json(data_root / 'mcp.json')
    empty_home = work / 'empty_home'
    empty_home.mkdir(exist_ok=True)
    empty_cwd = work / 'empty_cwd'
    empty_cwd.mkdir(exist_ok=True)
    return {
        'node': node, 'host': host, 'profile': profile,
        'explicit': explicit, 'data_root': data_root, 'dataroot_mcp': dataroot_mcp,
        'empty_home': empty_home, 'empty_cwd': empty_cwd,
    }


@pytest.fixture(scope='module')
def work():
    p = pathlib.Path(tempfile.mkdtemp(prefix='t1178_'))
    try:
        yield p
    finally:
        shutil.rmtree(p, ignore_errors=True)


_DRIVER_FACE = r'''
从 总入口 导入 组装注册表
从 内置核心转换 导入 转字符串

段落 逗号连接(表):
  设 文本 为 ""
  设 序 为 0
  遍历 项 之 表:
    如果 序 > 0:
      设 文本 为 文本 + ","
    设 文本 为 文本 + 转字符串(项)
    设 序 为 序 + 1
  返回 文本

段落 主():
  设 标 为 组装注册表("standard")
  设 名表 为 标.名单()
  设 找到 为 []
  遍历 名 之 名表:
    如果 开头(名, "mcp__dsh__") == 真:
      找到.追加(名)
  打印 "STD_COUNT=" + 转字符串(长度(名表))
  打印 "STD_MCP_COUNT=" + 转字符串(长度(找到))
  打印 "STD_MCP=" + 逗号连接(找到)
  打印 "STD_HAS_BASH=" + 转字符串(名表.包含("bash"))
  设置环境变量("HARNESS_MCP_TOOLS", "0")
  设 关表 为 组装注册表("standard")
  设 关名 为 []
  遍历 名 之 关表.名单():
    如果 开头(名, "mcp__dsh__") == 真:
      关名.追加(名)
  打印 "OFF_MCP_COUNT=" + 转字符串(长度(关名))
  打印 "OFF_HAS_DSH=" + 转字符串(关名.包含("mcp__dsh__text_stats"))

主()
'''

_DRIVER_CALL = r'''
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
  设 合法 为 序列化JSON(["text": "hello world", "charsPerToken": 2])
  设 判1 为 标.执行("mcp__dsh__text_stats", 合法)
  打印 "CALL1_ISERR=" + 转字符串(判1["isError"])
  打印 "CALL1_TEXT=" + 块文本(判1)
  设 非法 为 序列化JSON(["text": "hi", "charsPerToken": 0])
  设 判2 为 标.执行("mcp__dsh__text_stats", 非法)
  打印 "CALL2_ISERR=" + 转字符串(判2["isError"])
  打印 "CALL2_TEXT=" + 块文本(判2)
  设 非法2 为 序列化JSON(["text": "", "charsPerToken": 2])
  设 判3 为 标.执行("mcp__dsh__text_stats", 非法2)
  打印 "CALL3_ISERR=" + 转字符串(判3["isError"])
  打印 "CALL3_TEXT=" + 块文本(判3)

主()
'''

_DRIVER_DATAROOT = r'''
从 总入口 导入 组装注册表
从 内置核心转换 导入 转字符串

段落 逗号连接(表):
  设 文本 为 ""
  设 序 为 0
  遍历 项 之 表:
    如果 序 > 0:
      设 文本 为 文本 + ","
    设 文本 为 文本 + 转字符串(项)
    设 序 为 序 + 1
  返回 文本

段落 主():
  设 根 为 环境变量("T1178_DATA_ROOT", "")
  设 标 为 组装注册表("standard", 根)
  设 找到 为 []
  遍历 名 之 标.名单():
    如果 开头(名, "mcp__dsh__") == 真:
      找到.追加(名)
  打印 "DATAROOT_MCP_COUNT=" + 转字符串(长度(找到))
  打印 "DATAROOT_MCP=" + 逗号连接(找到)
  打印 "DATAROOT_HAS_BASH=" + 转字符串(标.名单().包含("bash"))

主()
'''


def test_侧车probe可直接加载夹具(dsh, work):
    """定位用自检：node host.mjs probe → ok 且 plugins[0].status == loaded。"""
    r = subprocess.run([dsh['node'], dsh['host'], 'probe', '--profile', str(dsh['profile'])],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, ('侧车 probe 返回非 0', r.returncode, r.stdout, r.stderr)
    try:
        data = json.loads(r.stdout)
    except Exception as exc:  # noqa: BLE001
        raise AssertionError(('侧车 probe 输出不是 JSON', exc, r.stdout, r.stderr))
    assert data.get('ok') is True, ('侧车 probe ok 应为真', data)
    plugins = data.get('plugins') or []
    assert plugins and plugins[0].get('status') == 'loaded', (
        'dsh-text-stats 应加载成功', plugins, data.get('errors'))
    tool_names = [t.get('name') for t in (data.get('tools') or [])]
    assert 'text_stats' in tool_names, ('probe 工具名应含 text_stats', tool_names)


@pytest.mark.timeout(300)
def test_standard工具面出现mcp_dsh且开关可关(dsh, work):
    env = {'HARNESS_MCP_CONFIG': str(dsh['explicit']),
           'HARNESS_HOME': str(dsh['empty_home'])}
    rc, out, kv = _run_light(_DRIVER_FACE, work, 't1178_face',
                             cwd=str(dsh['empty_cwd']), extra_env=env)
    if rc != 0 and _missing_module(out):
        pytest.skip('本机缺 lightplugin 兄弟仓：装配层用例请在 192.168.0.88 上跑')
    assert rc == 0, ('driver1 应 rc=0\n' + out[-6000:])
    assert kv.get('STD_HAS_BASH') == 'True', ('standard 应保留 bash', kv, out[-4000:])
    assert 'mcp__dsh__text_stats' in kv.get('STD_MCP', ''), (
        'standard 工具面缺 mcp__dsh__text_stats', kv, out[-4000:])
    assert int(kv.get('STD_MCP_COUNT', '0')) >= 1, ('MCP 工具数为 0', kv, out[-4000:])
    assert kv.get('OFF_MCP_COUNT') == '0', ('HARNESS_MCP_TOOLS=0 后 MCP 不应挂着', kv)
    assert kv.get('OFF_HAS_DSH') == 'False', ('HARNESS_MCP_TOOLS=0 未关掉 mcp__dsh__', kv)


@pytest.mark.timeout(300)
def test_mcp_dsh工具可真实调用且非法参数报错(dsh, work):
    env = {'HARNESS_MCP_CONFIG': str(dsh['explicit']),
           'HARNESS_HOME': str(dsh['empty_home'])}
    rc, out, kv = _run_light(_DRIVER_CALL, work, 't1178_call',
                             cwd=str(dsh['empty_cwd']), extra_env=env)
    if rc != 0 and _missing_module(out):
        pytest.skip('本机缺 lightplugin 兄弟仓：装配层用例请在 192.168.0.88 上跑')
    assert rc == 0, ('driver2 应 rc=0\n' + out[-6000:])
    assert 'CALL1_ISERR=False' in out, ('合法调用应 isError=False', out[-4000:])
    assert 'chars=11; words=2; tokens=6' in out, (
        '合法调用应得夹具统计量 chars=11; words=2; tokens=6', out[-4000:])
    assert 'CALL2_ISERR=True' in out, ('charsPerToken=0 应报错 isError=True', out[-4000:])
    assert 'CALL3_ISERR=True' in out, ('空 text 应报错 isError=True', out[-4000:])
    # 报错文本可读（MCP 工具失败 / 参数校验），且后续调用仍能执行（未崩装配）
    assert ('工具执行失败' in out or 'MCP 工具失败' in out or '参数' in out), out[-4000:]


@pytest.mark.timeout(300)
def test_数据根下mcp配置也能发现侧车(dsh, work):
    env = {'T1178_DATA_ROOT': str(dsh['data_root']),
           'HARNESS_HOME': str(dsh['empty_home'])}
    rc, out, kv = _run_light(_DRIVER_DATAROOT, work, 't1178_dataroot',
                             cwd=str(dsh['empty_cwd']), extra_env=env)
    if rc != 0 and _missing_module(out):
        pytest.skip('本机缺 lightplugin 兄弟仓：装配层用例请在 192.168.0.88 上跑')
    assert rc == 0, ('driver3 应 rc=0\n' + out[-6000:])
    assert kv.get('DATAROOT_HAS_BASH') == 'True', ('数据根装配应保留 bash', kv, out[-4000:])
    assert 'mcp__dsh__text_stats' in kv.get('DATAROOT_MCP', ''), (
        '数据根 mcp.json 未被发现', kv, out[-4000:])
    assert os.path.isfile(str(dsh['dataroot_mcp'])), '准备：数据根 mcp.json 应存在'