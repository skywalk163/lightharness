# -*- coding: utf-8 -*-
"""T-1828（A1）工具契约：同步/异步二分 + start/stop 验收门禁。

判据（对应任务卡 1–5）：
1. 工具定义增「执行形态」字段：缺省 sync，既有工具零变化；async 合法、非法值被
   `校验工具定义形状` 拦截；`取执行形态` 缺省回落 sync。
2. 异步执行流水线：准备→校验→启动（立即返回「已启动」+ job-<n>）→ 后台执行 →
   task.completed / task.failed / task.cancelled 事件；同一轮下一步立即继续（插话
   不被阻塞），后台仍在 running 时下一步已完成。
3. stop(任务id) 幂等：运行中首次真、重复假；已结束任务返回假不抛；stop 后迟到
   结果丢弃并记账（丢弃结果数 + 末次丢弃时刻），事件载荷带丢弃计数。
4. 单 id 命名空间：异步工具任务与 job_* 共享 job-<n> 与同一张 作业管理器.表；
   工具面登记补齐：叶子映射/可逆性/白名单/别名保留名单对 job_start 口径一致。
5. 工具执行.light 接入：具注册工具 第 8 参 执行形态=async → 执行工具 返回
   任务id 且不阻塞；停止异步任务 幂等。
6. 反跑点：同一慢工具改成同步形态（缺省）→ 调用阻塞到后台结束（耗时 ≥ 0.3s），
   「插话不被阻塞」用例必红。

全程假实现（sleep 线程），不依赖真实网络/系统进程；驱动方式沿用 T-0450：
临时 .light 驱动 + 子进程 运行.py + Python 侧断言。
"""
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 180

驱动源 = r'''
从 工具 导入 造工具定义, 校验工具定义形状, 取执行形态, 工具注册表
从 工具_作业 导入 作业管理器
从 工具执行 导入 建执行器, 具注册工具, 执行工具, 停止异步任务, 级公开
从 工具面装配 导入 叶子映射, 可逆性表, 基础白名单, 是保留别名
从 时间管理 导入 休眠

段落 慢活(参数):
  休眠(0.35)
  返回 "慢结果"

段落 快活(参数):
  返回 "快结果"

段落 失败活(参数):
  抛出 新建 错误("故意失败")

段落 主程():
  设 簿 为 新建 作业管理器()
  设 表 为 新建 工具注册表(簿)
  设 模 为 {"type": "object", "properties": {}}
  设 同步定 为 造工具定义("同步工具", "同步", 模, 快活)
  设 异步定 为 造工具定义("异步慢工具", "异步", 模, 慢活, "exclusive", 空, 空, "async")
  表.注册(同步定)
  表.注册(异步定)
  打印("同步形态=" + 取执行形态(同步定))
  打印("异步形态=" + 取执行形态(异步定))
  打印("同步校验错=" + 转字符串(长度(校验工具定义形状(同步定))))
  设 坏定 为 造工具定义("坏形态", "坏", 模, 快活, "exclusive", 空, 空, "later")
  打印("坏形态错=" + 转字符串(长度(校验工具定义形状(坏定))))

  设 起 为 单调时钟()
  设 回 为 表.执行("异步慢工具", "{}")
  设 启耗 为 (单调时钟() - 起) * 1000
  设 任务 为 回["任务id"]
  设 步 为 表.执行("同步工具", "{}")
  设 步文字 为 步["content"][0]["text"]
  设 步总耗 为 (单调时钟() - 起) * 1000
  设 步时态 为 簿.任务状态(任务)["状态"]
  打印("启耗=" + 转字符串(启耗))
  打印("启动已启动=" + 转字符串(回["已启动"]))
  打印("启动形态=" + 转字符串(回["执行形态"]))
  打印("任务=" + 任务)
  打印("步文字=" + 步文字)
  打印("步时态=" + 步时态)
  打印("步总耗=" + 转字符串(步总耗))

  设 等到 为 假
  设 限 为 0
  当 等到 == 假 且 限 < 200:
    如果 簿.任务状态(任务)["状态"] != "running":
      设 等到 为 真
    否则:
      休眠(0.01)
      设 限 为 限 + 1
  设 终态 为 簿.任务状态(任务)
  设 事件 为 簿.取完成事件(任务)
  打印("终态=" + 终态["状态"])
  打印("结果摘要=" + 终态["结果摘要"])
  打印("完成事件=" + 事件["种类"])
  打印("事件时间=" + 事件["时间"])
  打印("停完成=" + 转字符串(簿.停止(任务)))

  设 回二 为 表.执行("异步慢工具", "{}")
  设 任务二 为 回二["任务id"]
  打印("停一=" + 转字符串(簿.停止(任务二)))
  打印("停二=" + 转字符串(簿.停止(任务二)))
  休眠(0.5)
  设 停态 为 簿.任务状态(任务二)
  设 取消事件 为 簿.取完成事件(任务二)
  打印("停态=" + 停态["状态"])
  打印("停丢弃数=" + 转字符串(停态["丢弃结果数"]))
  打印("取消事件=" + 取消事件["种类"])
  打印("取消载荷丢弃=" + 转字符串(取消事件["载荷"]["丢弃结果数"]))
  打印("停终态=" + 转字符串(簿.停止(任务二)))
  设 丢统 为 簿.丢弃统计(任务二)
  打印("丢弃统计=" + 转字符串(丢统["丢弃结果数"]))

  表.注册(造工具定义("会失败", "失败", 模, 失败活, "exclusive", 空, 空, "async"))
  设 回三 为 表.执行("会失败", "{}")
  设 任务三 为 回三["任务id"]
  休眠(0.15)
  设 败态 为 簿.任务状态(任务三)
  设 败事件 为 簿.取完成事件(任务三)
  打印("败态=" + 败态["状态"])
  打印("败事件=" + 败事件["种类"])
  打印("败错误=" + 败态["错误"])
  打印("任务二=" + 任务二)
  打印("任务三=" + 任务三)
  设 全部事件 为 簿.取完成事件()
  打印("事件总数=" + 转字符串(长度(全部事件)))

  设 执 为 建执行器()
  具注册工具(执["注册"], "执行层异步", 级公开, 慢活, 空, 空, "其他", "async")
  设 起二 为 单调时钟()
  设 结 为 执行工具(执, "执行层异步", 级公开, "测试员", {})
  设 耗二 为 (单调时钟() - 起二) * 1000
  打印("执行层耗时=" + 转字符串(耗二))
  打印("执行层任务=" + 结["任务id"])
  打印("执行层停=" + 转字符串(停止异步任务(执, 结["任务id"])))

  打印("叶job_start=" + 序列化JSON(叶子映射("job_start")))
  打印("逆job_start=" + 转字符串(可逆性表["job_start"]))
  打印("白job_start=" + 转字符串(列表包含(基础白名单(), "job_start")))
  打印("别job_start=" + 转字符串(是保留别名("job_start")))

  设 同慢定 为 造工具定义("同步慢工具", "同步慢", 模, 慢活)
  表.注册(同慢定)
  设 起三 为 单调时钟()
  设 回四 为 表.执行("同步慢工具", "{}")
  设 同耗 为 (单调时钟() - 起三) * 1000
  打印("同步耗时=" + 转字符串(同耗))
  打印("同步结果=" + 回四["content"][0]["text"])

主程()
'''


def _写入(tmp_path, 名字, 内容):
    p = tmp_path / 名字
    p.write_text(内容, encoding='utf-8')
    return p


def _跑(tmp_path):
    p = _写入(tmp_path, '_驱动_T1828.light', 驱动源)
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env.pop('HARNESS_ROOT', None)
    env.pop('HARNESS_CWD', None)
    return subprocess.run(
        [sys.executable, RUNNER, str(p)],
        cwd=str(tmp_path), capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=TIMEOUT_SEC, env=env,
    )


def _kv(stdout):
    表 = {}
    for line in stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            表[k.strip()] = v.strip()
    return 表


@pytest.fixture(scope='module')
def 结果():
    import tempfile
    with tempfile.TemporaryDirectory(prefix='t1828_') as d:
        from pathlib import Path
        proc = _跑(Path(d))
    assert proc.returncode == 0, (
        f'T-1828 驱动应 rc=0，实际 {proc.returncode}\n'
        f'--- stdout ---\n{proc.stdout[-2000:]}\n--- stderr ---\n{proc.stderr[-2000:]}'
    )
    return _kv(proc.stdout)


def test_执行形态字段与校验(结果):
    assert 结果['同步形态'] == 'sync', '既有工具缺省应为 sync'
    assert 结果['异步形态'] == 'async'
    assert 结果['同步校验错'] == '0'
    assert int(结果['坏形态错']) >= 1, '非法执行形态应被校验拦截'


def test_异步启动立即返回且同轮下一步继续(结果):
    assert 结果['启动已启动'] == 'True'
    assert 结果['启动形态'] == 'async'
    assert 结果['任务'].startswith('job-'), '任务 id 必须走 job-<n> 单命名空间'
    assert float(结果['启耗']) < 150, f"异步启动应立即返回，实际 {结果['启耗']}ms"
    assert '快结果' in 结果['步文字'], '同一轮下一步应能继续执行'
    assert 结果['步时态'] == 'running', '下一步执行时后台任务应仍在 running'
    assert float(结果['步总耗']) < 300, f"下一步不应等后台结束，实际 {结果['步总耗']}ms"


def test_异步完成产生完成事件且已结束stop返回假(结果):
    assert 结果['终态'] == 'completed'
    assert '慢结果' in 结果['结果摘要']
    assert 结果['完成事件'] == 'task.completed'
    assert re.match(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$', 结果['事件时间']), \
        f"事件时间应为带时区 ISO 8601：{结果['事件时间']}"
    assert 结果['停完成'] == 'False', '已结束任务 stop 应返回假且不抛'


def test_stop幂等与迟到结果丢弃记账(结果):
    assert 结果['停一'] == 'True'
    assert 结果['停二'] == 'False', '重复 stop 应幂等返回假'
    assert 结果['停态'] == 'aborted'
    assert 结果['停丢弃数'] == '1', '迟到结果应被丢弃并记账'
    assert 结果['取消事件'] == 'task.cancelled'
    assert 结果['取消载荷丢弃'] == '1'
    assert 结果['停终态'] == 'False'
    assert 结果['丢弃统计'] == '1'


def test_失败路径产生task_failed事件(结果):
    assert 结果['败态'] == 'failed'
    assert 结果['败事件'] == 'task.failed'
    assert '故意失败' in 结果['败错误']


def test_单id命名空间连续递增与事件表(结果):
    assert 结果['任务'].startswith('job-') and 结果['任务二'] == 'job-2'
    assert 结果['任务三'] == 'job-3', 'job_* 与异步工具任务必须共享同一序号命名空间'
    assert int(结果['事件总数']) == 3, '完成/取消/失败各一条事件'


def test_工具执行层接入异步形态(结果):
    assert 结果['执行层任务'].startswith('job-')
    assert float(结果['执行层耗时']) < 150, '执行工具异步形态应立即返回任务 id'
    assert 结果['执行层停'] == 'True'


def test_工具面登记补齐(结果):
    assert '"tool-jobs"' in 结果['叶job_start'], '叶子映射应补 job_start → tool-jobs'
    assert 结果['逆job_start'] == 'irreversible'
    assert 结果['白job_start'] == 'True', 'job_start 应在基础白名单中'
    assert 结果['别job_start'] == 'True', 'job_start 应在别名保留名单中'


def test_反跑点_同步形态阻塞插话(结果):
    # 同一慢工具回落 sync 后必须阻塞到结束：若异步契约被改回同步，
    # 「下一步立即继续 / 启动耗时 < 150ms」用例必红，本断言钉住反例形态。
    assert float(结果['同步耗时']) >= 300, f"同步形态应阻塞到结束，实际 {结果['同步耗时']}ms"
    assert '慢结果' in 结果['同步结果']
