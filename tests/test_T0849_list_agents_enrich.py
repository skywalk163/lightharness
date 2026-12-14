# -*- coding: utf-8 -*-
"""T-0849：list_agents 返回体补 并发占用 / 并发上限 / 成员（对标 dsh v0.3.0-rc.1）。

判据走 .light driver + 内存桩（不落盘、不碰仓库源文件）：
  1. 0 个成员 → 并发占用=0、成员=[]、并发上限=4（缺省）；
  2. 3 运行中 + 1 已完成 → 并发占用=3，成员 4 条且 id/角色/状态正确；
  3. 上限随实例注入变化（8 → 返回 8）；
  4. 旧字段 名单/有成员 仍在且语义不变；
  5. 静态锚点：实现处出现 并发占用，代理.light 未新增第二份上限常量。
"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 180

DRIVER = '''从 团队工具 导入 团队工具面, 能力取并发上限, 设代理并发上限
设 空名单 为 []
设 四人 为 [{"id": "甲", "status": "running", "role": "teammate"}, {"id": "乙", "status": "running", "role": "teammate"}, {"id": "丙", "status": "running", "role": "reviewer"}, {"id": "丁", "status": "completed", "role": "teammate"}]
段落 桩空():
  返回 空名单
段落 桩四():
  返回 四人
段落 主程():
  设 面零 为 新建 团队工具面(["listMembers": 桩空, "并发上限": 能力取并发上限])
  打印("零=" + 序列化JSON(面零.列成员执行({})))
  设代理并发上限(4)
  设 面四 为 新建 团队工具面(["listMembers": 桩四, "并发上限": 能力取并发上限])
  打印("四=" + 序列化JSON(面四.列成员执行({})))
  设代理并发上限(8)
  设 面八 为 新建 团队工具面(["listMembers": 桩四, "并发上限": 能力取并发上限])
  打印("八=" + 序列化JSON(面八.列成员执行({})))
  设 面无上限键 为 新建 团队工具面(["listMembers": 桩四])
  打印("缺键=" + 序列化JSON(面无上限键.列成员执行({})))
主程()'''


def _run(tmp_path):
    driver = tmp_path / 't0849_driver.light'
    driver.write_text(DRIVER, encoding='utf-8')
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
def 输出(tmp_path_factory):
    return _run(tmp_path_factory.mktemp('t0849'))


def _kb(输出, 键):
    proc, kv = 输出
    assert proc.returncode == 0, '驱动 rc=%s\n%s\n%s' % (
        proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    assert 键 in kv, '驱动没有打印 %s，实际键：%s' % (键, sorted(kv))
    return json.loads(kv[键])


def test_零成员(输出):
    got = _kb(输出, '零')
    assert got['并发占用'] == 0
    assert got['成员'] == []
    assert got['并发上限'] == 4
    assert got['名单'] == []
    assert got['有成员'] is False


def test_三运行一完成(输出):
    got = _kb(输出, '四')
    assert got['并发占用'] == 3
    assert got['并发上限'] == 4
    assert len(got['成员']) == 4
    by_id = {m['id']: m for m in got['成员']}
    assert by_id['甲']['状态'] == 'running'
    assert by_id['丙']['角色'] == 'reviewer'
    assert by_id['丁']['状态'] == 'completed'
    assert got['名单'] == ['甲', '乙', '丙', '丁']
    assert got['有成员'] is True


def test_上限随实例注入变化(输出):
    got = _kb(输出, '八')
    assert got['并发上限'] == 8
    got2 = _kb(输出, '缺键')
    assert got2['并发上限'] == 4, '能力里没有 并发上限 键时应按缺省 4'


def test_静态锚点():
    impl = open(os.path.join(ROOT, 'src', '团队工具.light'), encoding='utf-8').read()
    assert '并发占用' in impl
    assert '并发上限' in impl
    agent = open(os.path.join(ROOT, 'src', '代理.light'), encoding='utf-8').read()
    # 上限常量只允许在 代理.light 里出现一次（置 4 的那处），不得被本卡新增第二份
    assert agent.count('并发上限 为 4') <= 1, '代理.light 里 并发上限 的赋值只应有一处'
