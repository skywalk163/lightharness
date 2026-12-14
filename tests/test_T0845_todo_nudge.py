# -*- coding: utf-8 -*-
"""T-0845 待办提醒（todo-nudge）：连续 N 轮未更新待办清单 → 提醒一次（默认关）。

对标 dsh v0.3.0-rc.1：连续多条助手消息没有更新待办清单时提醒模型一次；默认关闭。
本仓落点：`src/待办.light` 纯逻辑（阈值 3 + 开关 + 每会话状态），
`src/代理.light` 轮末接线 + 下一轮系统提示注入（不进 user/message）。

判据：
  1. 开关关：连续 10 轮不更新也不产生提醒；
  2. 开关开：2 轮无提醒，第 3 轮提醒一次；
  3. 提醒后同会话再连续 3 轮：不再提醒（每会话只一次）；
  4. 中途 todo_write：计数归零，阈值重新累计；
  5. turn/start 事件：计数清空；
  6. 静态锚点：代理轮末确有 轮末检查 调用点。
反跑：把阈值判断改成 >= 1，用例 2 必红。

运行：python -m pytest -q tests -k T0845
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests', 'unit'))
try:
    from tests.unit.test_support import run_light_source, assert_success
except ModuleNotFoundError:  # 本机 tests 命名空间被其它用例干扰时的回退
    from test_support import run_light_source, assert_success

AGENT = os.path.join(ROOT, 'src', '代理.light')
TODO = os.path.join(ROOT, 'src', '待办.light')


def _kv(out):
    kv = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return kv


# ---------------------------------------------------------------------------
# 1–5. 纯逻辑
# ---------------------------------------------------------------------------
_OFF_SRC = r'''
从 待办 导入 设待办提醒开关, 轮末检查
段落 主程序:
  设待办提醒开关(假)
  设 命中 为 0
  设 i 为 1
  当 i <= 10:
    如果 轮末检查("s-off") != "":
      设 命中 为 命中 + 1
    设 i 为 i + 1
  打印("命中=" + 转字符串(命中))
'''


def test_1_开关关十轮不提醒():
    r = run_light_source(_OFF_SRC, timeout=120)
    assert_success(r, '开关关 探针')
    assert _kv(r.stdout)['命中'] == '0', ('默认关时不得产生提醒', _kv(r.stdout))


_ON_SRC = r'''
从 待办 导入 设待办提醒开关, 轮末检查
段落 主程序:
  设待办提醒开关(真)
  设 i 为 1
  当 i <= 6:
    设 提醒 为 轮末检查("s-on")
    如果 提醒 != "":
      打印("第" + 转字符串(i) + "轮=提醒")
    否则:
      打印("第" + 转字符串(i) + "轮=空")
    设 i 为 i + 1
'''


def test_2_开关开第三轮提醒一次():
    r = run_light_source(_ON_SRC, timeout=120)
    assert_success(r, '开关开 探针')
    kv = _kv(r.stdout)
    assert kv['第1轮'] == '空' and kv['第2轮'] == '空', ('前 2 轮不该提醒', kv)
    assert kv['第3轮'] == '提醒', ('第 3 轮应提醒一次（阈值 3）', kv)
    for i in (4, 5, 6):
        assert kv['第%d轮' % i] == '空', ('提醒后同会话不得再提醒', kv)


_RESET_SRC = r'''
从 待办 导入 设待办提醒开关, 轮末检查, 处理事件
段落 主程序:
  设待办提醒开关(真)
  打印("前1=" + 轮末检查("s-reset"))
  打印("前2=" + 轮末检查("s-reset"))
  处理事件("todo/write", "s-reset")
  打印("后1=" + 轮末检查("s-reset"))
  打印("后2=" + 轮末检查("s-reset"))
  打印("后3=" + 轮末检查("s-reset"))
'''


def test_4_todo_write后计数重新累计():
    r = run_light_source(_RESET_SRC, timeout=120)
    assert_success(r, 'todo_write 重置 探针')
    kv = _kv(r.stdout)
    assert kv['前1'] == '' and kv['前2'] == '', ('写入前两轮应为空', kv)
    assert kv['后1'] == '' and kv['后2'] == '', ('写入后计数应归零', kv)
    assert kv['后3'] == '你已连续多轮没有更新待办清单。先用 todo_write 更新进度（完成项标 completed），再继续下一步。', \
        ('写入后应重新累计到阈值才提醒', kv)


_TURNSRC = r'''
从 待办 导入 设待办提醒开关, 轮末检查, 处理事件
段落 主程序:
  设待办提醒开关(真)
  打印("前1=" + 轮末检查("s-turn"))
  打印("前2=" + 轮末检查("s-turn"))
  处理事件("turn/start", "s-turn")
  打印("后1=" + 轮末检查("s-turn"))
  打印("后2=" + 轮末检查("s-turn"))
  打印("后3=" + 轮末检查("s-turn"))
'''


def test_5_turn_start清空计数():
    r = run_light_source(_TURNSRC, timeout=120)
    assert_success(r, 'turn/start 探针')
    kv = _kv(r.stdout)
    assert kv['前1'] == '' and kv['后1'] == '' and kv['后2'] == '', ('清空后重新累计', kv)
    assert kv['后3'] != '', ('清空后第三轮应重新提醒（计数确实被清零）', kv)


# ---------------------------------------------------------------------------
# 接线：代理轮末 → 下一轮系统提示
# ---------------------------------------------------------------------------
_PROXY_SRC = r'''
从 代理 导入 代理循环
从 工具 导入 工具注册表
从 会话 导入 新建会话
从 待办 导入 设待办提醒开关

段落 主程序:
  设待办提醒开关(真)
  设 会话对象 为 新建会话("s-proxy", ".")
  设 代理 为 新建 代理循环(会话对象, 空, 新建 工具注册表(), ["系统提示文本": "基础提示", "待办提醒": 真])
  打印("一=" + 代理.收待办提醒())
  打印("二=" + 代理.收待办提醒())
  打印("三=" + 代理.收待办提醒())
  打印("挂=" + 转字符串(代理.待办提醒文本 != ""))
  打印("提示含=" + 转字符串(代理.渲染系统提示().包含("先用 todo_write 更新进度")))
  打印("可见=" + 转字符串(长度(会话对象.查询事件("user/message", 0, 0))))
  打印("四=" + 转字符串(代理.收待办提醒()))
'''


def test_接线_提醒挂下一轮系统提示且不写用户消息():
    r = run_light_source(_PROXY_SRC, timeout=180)
    assert_success(r, '代理接线 探针')
    kv = _kv(r.stdout)
    assert kv['一'] == '' and kv['二'] == '', ('前两轮轮末不应有提醒', kv)
    assert '先用 todo_write 更新进度' in kv['三'], ('第三轮轮末应返回提醒文案', kv)
    assert kv['挂'] == 'True', ('提醒应挂到 待办提醒文本', kv)
    assert kv['提示含'] == 'True', ('下一轮系统提示应包含提醒文案', kv)
    assert kv['可见'] == '0', ('提醒不得写进 user/message', kv)


# ---------------------------------------------------------------------------
# 6. 静态锚点
# ---------------------------------------------------------------------------
def test_6_静态锚点():
    src = open(AGENT, encoding='utf-8').read()
    assert '从 待办 导入 轮末检查' in src, '代理未接线待办提醒'
    assert '轮末检查(标识)' in src, '代理未调用 轮末检查'
    assert src.count('己.收待办提醒()') == 2, '驱动/驱动异步 两个轮末都应收口'
    todo = open(TODO, encoding='utf-8').read()
    assert '设 提醒阈值 为 3' in todo, '阈值默认 3'
    assert '设 待办提醒开关 为 假' in todo, '提醒默认关'
    assert '导出 轮末检查' in todo and '导出 处理事件' in todo, '新 API 未导出'
