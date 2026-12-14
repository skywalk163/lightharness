# -*- coding: utf-8 -*-
"""T-0850：装配可达性 —— 团队/子代理工具族有实现无消费者，T-0849 的并发字段生产不可达。

本卡先摆正事实再定范围（人类复核时的错误定性是「漏接线」，实际是已登记的「不移植」）：
  1. 并发上限收敛为单一真源：`代理.light` 构造吃 `选项["并发上限"]`，
     并把实例值写进 `团队工具` 的注入槽（`设代理并发上限`）——这是唯一生产调用方；
  2. 装配决策 = (a) 显式不挂：`组装注册表()` 名单里没有团队工具族那 9 个工具；
  3. 装配槽可达性用参数化清单钉住：`src/` 下必须存在非定义、非注释的调用方。

反跑口径：
  · 删掉 `代理.light` 构造里的 `选项["并发上限"]` 读取 → 用例 1 立红；
  · 删掉 构造里的 `设代理并发上限(己.并发上限)` → 用例 3 立红；
  · 把 `接线团队工具` 接进 `注册收口工具` → 用例 2 立红（须同时改本测试）。
"""
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 300

# 参数化槽清单：以后有新装配槽往里加，不写死单名
ASSEMBLY_SLOTS = ['设代理并发上限']

# 装配决策 (a)：这些团队工具族名字不得出现在生产注册表名单里
TEAM_TOOL_NAMES = [
    'list_agents', 'spawn_teammate', 'send_message', 'wait_agent', 'interrupt_agent',
    'team_task_create', 'team_task_list', 'team_task_get', 'team_task_update',
]

DRIVER_LIMIT = '''从 代理 导入 代理循环
从 团队工具 导入 能力取并发上限, 并发上限来源
段落 主程():
  设 八 为 新建 代理循环(空, 空, 空, ["并发上限": 8])
  打印("八=" + 序列化JSON(八.并发上限) + "|" + 序列化JSON(能力取并发上限()) + "|" + 并发上限来源())
  设 零 为 新建 代理循环(空, 空, 空, ["并发上限": 0])
  打印("零=" + 序列化JSON(零.并发上限) + "|" + 序列化JSON(能力取并发上限()) + "|" + 并发上限来源())
  设 负 为 新建 代理循环(空, 空, 空, ["并发上限": -3])
  打印("负=" + 序列化JSON(负.并发上限) + "|" + 序列化JSON(能力取并发上限()))
  设 串 为 新建 代理循环(空, 空, 空, ["并发上限": "八"])
  打印("串=" + 序列化JSON(串.并发上限))
  设 缺 为 新建 代理循环(空, 空, 空, {})
  打印("缺=" + 序列化JSON(缺.并发上限))
主程()'''

DRIVER_REGISTRY = '''从 总入口 导入 组装注册表
段落 主程():
  设 表 为 组装注册表()
  设 名 为 表.名单()
  打印("名单=" + 序列化JSON(名))
主程()'''


def _run_driver(tmp_path, name, body):
    driver = tmp_path / (name + '.light')
    driver.write_text(body, encoding='utf-8')
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    proc = subprocess.run(
        [sys.executable, RUNNER, str(driver)],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=TIMEOUT_SEC, env=env,
    )
    kv = {}
    for line in proc.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return proc, kv


@pytest.fixture(scope='module')
def 上限现场(tmp_path_factory):
    return _run_driver(tmp_path_factory.mktemp('t0850a'), 'limit_driver', DRIVER_LIMIT)


@pytest.fixture(scope='module')
def 注册表现场(tmp_path_factory):
    return _run_driver(tmp_path_factory.mktemp('t0850b'), 'registry_driver', DRIVER_REGISTRY)


def _得(现场, 键):
    proc, kv = 现场
    assert proc.returncode == 0, '驱动 rc=%s\n%s\n%s' % (
        proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    assert 键 in kv, '驱动没有打印 %s，实际键：%s' % (键, sorted(kv))
    return kv[键]


def test_并发上限单一真源(上限现场):
    """构造吃 选项["并发上限"]：正整数采纳，0/负数/字符串回落 4；槽同步被填。"""
    parts = _得(上限现场, '八').split('|')
    assert parts[0] == '8', '选项给 8 应采纳'
    assert parts[1] == '8', '注入槽应同步为 8（构造即装配点）'
    assert parts[2] == '注入', '槽应有可观测的 注入 来源'

    parts = _得(上限现场, '零').split('|')
    assert parts[0] == '4', '选项给 0 应回落缺省 4'
    assert parts[1] == '4'

    assert _得(上限现场, '负').split('|')[0] == '4', '负数应回落缺省 4'
    assert _得(上限现场, '串') == '4', '字符串应回落缺省 4'
    assert _得(上限现场, '缺') == '4', '不给选项应按缺省 4'


def test_装配决策_团队工具族不挂(注册表现场):
    """(a) 显式不挂：生产注册表名单里没有团队工具族 9 个工具。

    刻意钉死：谁要把它们挂上，必须同时改这条断言，不会再出现「以为挂了其实没挂」。
    """
    names = json.loads(_得(注册表现场, '名单'))
    assert isinstance(names, list) and names, '组装注册表应为非空名单'
    hit = [n for n in TEAM_TOOL_NAMES if n in names]
    assert hit == [], '生产注册表不该含团队工具族，实际命中：%s' % hit
    # 复核用：核心工具确实在（证明名单是真注册表，不是空壳）
    assert 'bash' in names and '写文件' in names


def test_装配决策_子代理派发由插件面提供(注册表现场):
    """事实核对：`派发子任务` / `收集子任务结果` 是**插件面**挂出来的，不是团队工具族。

    这条不是「应挂」，而是把实测事实钉住：族内 9 个团队工具不挂，子代理派发走插件。
    """
    names = json.loads(_得(注册表现场, '名单'))
    assert '派发子任务' in names, '子代理派发应由插件面提供（若消失需显式改本测试）'


@pytest.mark.parametrize('槽名', ASSEMBLY_SLOTS)
def test_装配槽可达性(槽名):
    """`src/` 下必须存在非定义、非注释的调用方（否则就是「槽永远没人填」）。"""
    callers = []
    for dirpath, _dirs, files in os.walk(os.path.join(ROOT, 'src')):
        for fn in files:
            if not fn.endswith('.light'):
                continue
            path = os.path.join(dirpath, fn)
            for lineno, line in enumerate(open(path, encoding='utf-8'), 1):
                s = line.strip()
                if s.startswith('#'):
                    continue
                if not re.search('(^|[^\\w])' + re.escape(槽名) + '\\(', s):
                    continue
                # 定义行：段落 设代理并发上限(...)
                if s.startswith('段落 ' + 槽名) or s.startswith('段落' + 槽名):
                    continue
                callers.append('%s:%d' % (os.path.relpath(path, ROOT), lineno))
    assert callers, '装配槽 %s 在 src/ 下没有生产调用方（只有定义/测试）' % 槽名


def test_并发上限不在两处各留常量():
    """不许两处各留一份缺省常量：团队工具只从注入槽读，代理.light 是唯一赋值点。"""
    agent = open(os.path.join(ROOT, 'src', '代理.light'), encoding='utf-8').read()
    team = open(os.path.join(ROOT, 'src', '团队工具.light'), encoding='utf-8').read()
    assert agent.count('己.并发上限 为 4') == 1, '代理.light 只应有一处缺省 4'
    assert '己.并发上限 为 4' not in team, '团队工具 不该另存一份实例上限赋值'
    assert '选项.包含("并发上限")' in agent, '代理.light 构造应读 选项["并发上限"]'
