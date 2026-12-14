# -*- coding: utf-8 -*-
"""T-0846 工作区变更 git 命令默认超时 3 秒：超时跳过本轮改动卡片（对标 dsh 0.3.0-rc.1）。

判据：
  1. 正常钩子：快照差异结果与改动前一致（不回归）；
  2. 钩子抛「超时」：返回 空（跳过），理由可见，不冒泡；
  3. 钩子返回 空：同样跳过；
  4. 变更命令超时秒数 == 3，导出可读；
  5. 静态锚点：钩子调用位于 尝试 块内。
附加：旧宿主（1 参钩子）按同步无超时降级并留内部警告（文档契约）。

运行：python -m pytest -q tests -k T0846
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests', 'unit'))
try:
    from tests.unit.test_support import run_light_source, assert_success
except ModuleNotFoundError:  # 本机 tests 命名空间被其它用例干扰时的回退
    from test_support import run_light_source, assert_success

SRC = os.path.join(ROOT, 'src', '工作区变更.light')

_SNIPPET = r'''
从 工作区变更 导入 工区记录器, 变更命令超时秒数, 工区解析记录

段落 快钩子(命令, 选项):
  返回 "1\t0\tfile.light\n"

段落 慢钩子(命令, 选项):
  抛出 "git 命令超时（3 秒）"

段落 空钩子(命令, 选项):
  返回 空

段落 旧钩子(命令):
  返回 "2\t1\told.light\n"

段落 主程序:
  打印("常量=" + 转字符串(变更命令超时秒数))
  设 正常 为 新建 工区记录器(".", ["跑命令": 快钩子])
  设 差异 为 正常.取快照差异("T1", "T2")
  打印("正常数=" + 转字符串(长度(差异)))
  打印("正常路径=" + 转字符串(长度(差异) > 0 且 差异[0]["路径"] == "file.light"))
  打印("正常理由=" + 转字符串(正常.最后跳过理由 == ""))
  设 超时 为 新建 工区记录器(".", ["跑命令": 慢钩子])
  设 超时差 为 超时.取快照差异("T1", "T2")
  打印("超时跳过=" + 转字符串(超时差 == 空))
  打印("超时理由含=" + 转字符串(超时.最后跳过理由.包含("超时")))
  设 空返 为 新建 工区记录器(".", ["跑命令": 空钩子])
  设 空差 为 空返.取快照差异("T1", "T2")
  打印("空跳过=" + 转字符串(空差 == 空))
  打印("空理由含=" + 转字符串(空返.最后跳过理由.包含("返回空")))
  设 旧 为 新建 工区记录器(".", ["跑命令": 旧钩子])
  设 旧差 为 旧.取快照差异("T1", "T2")
  打印("旧数=" + 转字符串(长度(旧差)))
  打印("旧警告=" + 转字符串(旧.降级警告 != ""))
'''


def _kv(out):
    kv = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return kv


def test_1_正常钩子不回归():
    r = run_light_source(_SNIPPET, timeout=180)
    assert_success(r, '工作区变更 钩子探针')
    kv = _kv(r.stdout)
    assert kv['正常数'] == '1', ('正常钩子应解析出 1 条改动', kv)
    assert kv['正常路径'] == 'True', ('路径解析应与 工区解析记录 一致', kv)
    assert kv['正常理由'] == 'True', ('正常路径不该记录跳过理由', kv)


def test_2_超时跳过不冒泡():
    r = run_light_source(_SNIPPET, timeout=180)
    assert_success(r, '超时没有冒泡到调用方（rc 应为 0）', )
    kv = _kv(r.stdout)
    assert kv['超时跳过'] == 'True', ('钩子抛超时 → 快照差异应返回 空', kv)
    assert kv['超时理由含'] == 'True', ('跳过理由应含「超时」', kv)


def test_3_钩子返回空也跳过():
    r = run_light_source(_SNIPPET, timeout=180)
    assert_success(r, '空返回探针')
    kv = _kv(r.stdout)
    assert kv['空跳过'] == 'True', ('钩子返回 空 应跳过', kv)
    assert kv['空理由含'] == 'True', ('理由应标明钩子返回空', kv)


def test_4_超时常量为3():
    src = open(SRC, encoding='utf-8').read()
    assert '设 变更命令超时秒数 为 3' in src, '缺省 3 秒常量丢失'
    assert '导出 变更命令超时秒数' in src, '常量未导出（宿主与测试需同一口径）'


def test_5_静态锚点钩子调用在尝试块内():
    src = open(SRC, encoding='utf-8').read()
    anchor = '设 原始 为 跑命令(命令, ["超时秒数": 变更命令超时秒数])'
    assert anchor in src, '钩子未带超时参数调用'
    before = src[:src.index(anchor)]
    assert before.rfind('尝试:') > before.rfind('段落 跑变更命令'), \
        '钩子调用必须包在 尝试 块内（超时不得冒泡）'


def test_6_旧宿主降级留警告():
    r = run_light_source(_SNIPPET, timeout=180)
    assert_success(r, '旧宿主降级探针')
    kv = _kv(r.stdout)
    assert kv['旧数'] == '1', ('1 参旧钩子应降级继续工作', kv)
    assert kv['旧警告'] == 'True', ('降级必须记内部警告，不得静默', kv)
