# -*- coding: utf-8 -*-
"""T-0844：行为约束缺口验收（四处结构性漏洞）。

用户批评的病症：agent「用诊断病症的方式反思病症」——90% 篇幅描述自己做了什么、
第一时间没产出可交付物；用推算冒充证据；诊断出正确动作后立刻违反。本卡只修机制，
不靠再加一段「请诚实」的道德训诫。

判据（对应卡面四条）：
  a) 侦察守卫对 bash 只读侦察失明：权限.是只读命令 白名单 + 复合命令保守；
     代理.观察守卫 里 5 步 bash 只读 → 第 4 步 gentle；
     反跑：同样 5 步非只读 bash（rm）→ 只读连续步数 0、绝不出现「步只读」。
  b) 读文件默认带真实行号（`<行号>: <原文>`），分段读取用原文件编号；
     可选 格式:"原文" 得裸行。提示承诺「返回带行号」与实现一致。
  c) 规划段两条硬约束 + 纪律段一条证据纪律，都进渲染结果且不触发预算截断。
  d) 轮末开放待办：最新 todo/write 仍有未完成项 + 本轮无写类调用 → 推 advisory；
     有写类调用则不推（advisory 只提醒、不否决）。

运行：python -m pytest -q tests -k T0844
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests', 'unit'))
try:
    from tests.unit.test_support import run_light_source, assert_success
except ModuleNotFoundError:  # 本机 tests 命名空间被其它用例干扰时的回退
    from test_support import run_light_source, assert_success

AGENT = os.path.join(ROOT, 'src', '代理.light')
PERM = os.path.join(ROOT, 'src', '权限.light')
READ = os.path.join(ROOT, 'src', '工具_读文件.light')
PROMPT = os.path.join(ROOT, 'src', '系统提示.light')
DISC = os.path.join(ROOT, 'src', '提示_纪律段.light')


def _kv(out):
    kv = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return kv


# ---------------------------------------------------------------------------
# a. 侦察守卫：bash 只读侦察
# ---------------------------------------------------------------------------
_READONLY_SRC = r'''
从 权限 导入 是只读命令
段落 主程序:
  打印("ls=" + 转字符串(是只读命令("ls")))
  打印("gitlog=" + 转字符串(是只读命令("git log --oneline -5")))
  打印("rm=" + 转字符串(是只读命令("rm -rf src")))
  打印("pipe=" + 转字符串(是只读命令("cat a | rm b")))
  打印("chain=" + 转字符串(是只读命令("ls && rm x")))
  打印("semi=" + 转字符串(是只读命令("cat a; rm b")))
  打印("sub=" + 转字符串(是只读命令("echo $(rm x)")))
  打印("redir=" + 转字符串(是只读命令("ls > out.txt")))
'''


def test_a_是只读命令白名单与复合保守():
    r = run_light_source(_READONLY_SRC, timeout=120)
    assert_success(r, '是只读命令 探针')
    kv = _kv(r.stdout)
    assert kv['ls'] == 'True', ('ls 应判只读', kv)
    assert kv['gitlog'] == 'True', ('git log 应判只读（放行子命令表）', kv)
    assert kv['rm'] == 'False', ('rm 不是只读', kv)
    for tag, cmd in (('pipe', '管道'), ('chain', '&&'), ('semi', ';'),
                     ('sub', '$()'), ('redir', '重定向')):
        assert kv[tag] == 'False', ('复合命令（%s）必须保守判非只读' % cmd, kv)


_GUARD_SRC = r'''
从 代理 导入 代理循环
从 工具 导入 工具注册表
从 会话 导入 新建会话

段落 固定指纹:
  返回 "fp"

段落 造代理:
  设 会话对象 为 新建会话("t844guard", ".")
  返回 新建 代理循环(会话对象, 空, 新建 工具注册表(), ["工作区指纹器": 固定指纹])

段落 会话文本(会话对象):
  设 文本 为 ""
  设 消息表 为 会话对象.整理消息()
  遍历 消息 之 消息表:
    遍历 块 之 消息["content"]:
      如果 块["type"] == "text":
        设 文本 为 文本 + 块["text"]
  返回 文本

段落 走五步(代理, 命令前缀):
  设 i 为 1
  当 i <= 5:
    设 参数 为 "{\"命令\":\"" + 命令前缀 + " probe" + 转字符串(i) + "\"}"
    设 块 为 ["name": "bash", "arguments": 参数]
    代理.观察守卫(块, ["isError": 假])
    设 i 为 i + 1
  代理.推提醒事件()
  返回 真

段落 主程序:
  设 读代理 为 造代理()
  走五步(读代理, "grep -n 关键 src/代理.light #")
  打印("只读连续=" + 转字符串(读代理.侦察预算器.只读连续步数))
  打印("含gentle=" + 转字符串(会话文本(读代理.会话对象).包含("你已连续 4 步只读")))
  设 写代理 为 造代理()
  走五步(写代理, "rm -rf tmp-probe")
  打印("写只读连续=" + 转字符串(写代理.侦察预算器.只读连续步数))
  打印("写含步只读=" + 转字符串(会话文本(写代理.会话对象).包含("步只读")))
'''


def test_a_bash只读计入侦察且第四步出gentle():
    r = run_light_source(_GUARD_SRC, timeout=180)
    assert_success(r, '观察守卫 bash 探针')
    kv = _kv(r.stdout)
    assert kv['只读连续'] == '5', ('bash 只读命令必须计入只读步数', kv)
    assert kv['含gentle'] == 'True', ('第 4 步应出 gentle（文案含「你已连续 4 步只读」）', kv)
    assert kv['写只读连续'] == '0', ('非只读 bash 不得计入只读', kv)
    assert kv['写含步只读'] == 'False', ('非只读 bash 不得触发侦察 advisory', kv)


# ---------------------------------------------------------------------------
# b. 读文件带行号
# ---------------------------------------------------------------------------
_READ_SRC = r'''
从 文件系统 导入 写入文件
从 工具_路径安全 导入 设置工具根
从 工具_读文件 导入 读文件处理

段落 主程序:
  设 根 为 环境变量("T0844_ROOT", "")
  设置工具根(根, 真)
  写入文件(根 + "/样本.txt", "第一行\n第二行\n第三行\n")
  设 默认 为 读文件处理(["路径": "样本.txt"])
  打印("默认含1=" + 转字符串(默认["内容"].包含("1: 第一行")))
  打印("默认含3=" + 转字符串(默认["内容"].包含("3: 第三行")))
  设 分段 为 读文件处理(["路径": "样本.txt", "起始行": 2])
  设 分段行 为 分段["内容"].分割("\n")
  打印("分段首=" + 分段行[0])
  设 裸 为 读文件处理(["路径": "样本.txt", "格式": "原文"])
  设 裸行 为 裸["内容"].分割("\n")
  打印("裸首=" + 裸行[0])
'''


def test_b_读文件默认带真实行号(tmp_path):
    root = str(tmp_path)
    r = run_light_source(_READ_SRC, timeout=120, env={'T0844_ROOT': root})
    assert_success(r, '读文件 探针')
    kv = _kv(r.stdout)
    assert kv['默认含1'] == 'True', ('默认内容每行应带 `<行号>: `', kv)
    assert kv['默认含3'] == 'True', ('第 3 行应带行号 3', kv)
    assert kv['分段首'] == '2: 第二行', ('分段读取的行号取原文件编号，不是选区下标', kv)
    assert kv['裸首'] == '第一行', ('格式=原文 应返回裸行', kv)
    # 提示与实现必须一致：提示里的「返回带行号」不再是谎
    prompt = open(PROMPT, encoding='utf-8').read()
    impl = open(READ, encoding='utf-8').read()
    assert '返回带行号' in prompt, '提示承诺丢失（应保留「返回带行号」）'
    assert '转字符串(编号) + ": "' in impl, '实现应真的拼 `<行号>: <原文>`'


# ----------------------------------------------------------------------------------
# c. 规划段 / 证据纪律进渲染结果
# ----------------------------------------------------------------------------------
_PROMPT_SRC = r'''
从 系统提示 导入 生产提示文本, 生产提示截断标记, 规划段

段落 主程序:
  设 文本 为 生产提示文本(["bash", "读文件", "写文件"])
  打印("先产出=" + 转字符串(文本.包含("本轮先落一个可交付物（写入文件 / 提交 / 形成结论），再继续侦察")))
  打印("不复盘=" + 转字符串(文本.包含("不要用「我做了什么」的复盘代替交付；结论里没验证过的内容标注为未验证")))
  打印("证据=" + 转字符串(文本.包含("证据纪律：结论里的行号、路径、数字必须来自本轮真实读取或真实命令输出")))
  打印("截断=" + 转字符串(文本.包含(生产提示截断标记)))
  打印("长=" + 转字符串(长(文本)))
'''


def test_c_规划与证据纪律进入渲染结果():
    r = run_light_source(_PROMPT_SRC, timeout=180)
    assert_success(r, '生产提示 探针')
    kv = _kv(r.stdout)
    assert kv['先产出'] == 'True', ('规划段缺「先落一个可交付物」硬约束', kv)
    assert kv['不复盘'] == 'True', ('规划段缺「不要用复盘代替交付」硬约束', kv)
    assert kv['证据'] == 'True', ('纪律段缺证据纪律一条', kv)
    assert kv['截断'] == 'False', ('新增文案不得把提示顶到截断标记', kv, r.stdout[-800:])
    assert int(kv['长']) <= 6000, ('生产提示超 6000 预算', kv)


# ----------------------------------------------------------------------------------
# d. 轮末开放待办 advisory
# ----------------------------------------------------------------------------------
_TODO_SRC = r'''
从 代理 导入 代理循环
从 工具 导入 工具注册表
从 会话 导入 新建会话

段落 固定指纹:
  返回 "fp"

段落 存待办(会话对象):
  会话对象.记录事件("todo/write", ["todos": [["content": "改代理.light", "status": "pending"], ["content": "跑判据", "status": "in_progress"]]])

段落 记调用(会话对象, 轮次, 名, 参数):
  会话对象.记录事件("tool/call", ["turn": 轮次, "step": 1, "callId": "c1", "name": 名, "arguments": 参数])

段落 会话文本(会话对象):
  设 文本 为 ""
  设 消息表 为 会话对象.整理消息()
  遍历 消息 之 消息表:
    遍历 块 之 消息["content"]:
      如果 块["type"] == "text":
        设 文本 为 文本 + 块["text"]
  返回 文本

段落 主程序:
  设 会话对象 为 新建会话("t844todo", ".")
  存待办(会话对象)
  记调用(会话对象, 1, "读文件", "{\"路径\": \"a.light\"}")
  设 代理 为 新建 代理循环(会话对象, 空, 新建 工具注册表(), ["工作区指纹器": 固定指纹])
  打印("开放=" + 转字符串(代理.开放待办数()))
  打印("有一写=" + 转字符串(代理.本轮有写类调用(1)))
  设 推了 为 代理.检查开放待办(1)
  代理.推提醒事件()
  打印("推了=" + 转字符串(推了))
  打印("含提醒=" + 转字符串(会话文本(会话对象).包含("待办仍有 2 项未完成")))
  记调用(会话对象, 2, "写文件", "{\"路径\": \"a.light\"}")
  打印("轮2写=" + 转字符串(代理.本轮有写类调用(2)))
  打印("轮2推=" + 转字符串(代理.检查开放待办(2)))
'''

_TODO_DONE_SRC = r'''
从 代理 导入 代理循环
从 工具 导入 工具注册表
从 会话 导入 新建会话

段落 固定指纹:
  返回 "fp"

段落 主程序:
  设 会话对象 为 新建会话("t844done", ".")
  会话对象.记录事件("todo/write", ["todos": [["content": "改代理.light", "status": "completed"]]])
  会话对象.记录事件("tool/call", ["turn": 1, "step": 1, "callId": "c1", "name": "读文件", "arguments": "{\"路径\": \"a.light\"}"])
  设 代理 为 新建 代理循环(会话对象, 空, 新建 工具注册表(), ["工作区指纹器": 固定指纹])
  打印("开放=" + 转字符串(代理.开放待办数()))
  打印("推了=" + 转字符串(代理.检查开放待办(1)))
'''


def test_d_轮末开放待办推advisory且不阻断():
    r = run_light_source(_TODO_SRC, timeout=180)
    assert_success(r, '开放待办 探针')
    kv = _kv(r.stdout)
    assert kv['开放'] == '2', ('最新 todo/write 的未完成项应为 2', kv)
    assert kv['有一写'] == 'False', ('只调读文件时本轮不应算有写类调用', kv)
    assert kv['推了'] == 'True', ('有开放待办 + 零写类调用 → 应推 advisory', kv)
    assert kv['含提醒'] == 'True', ('advisory 文本应进会话消息', kv)
    assert kv['轮2写'] == 'True', ('写文件 应算写类调用', kv)
    assert kv['轮2推'] == 'False', ('本轮有写类调用 → 不推', kv)


def test_d_待办全完成不推():
    r = run_light_source(_TODO_DONE_SRC, timeout=180)
    assert_success(r, '待办全完成 探针')
    kv = _kv(r.stdout)
    assert kv['开放'] == '0', ('全 completed 时开放项应为 0', kv)
    assert kv['推了'] == 'False', ('无开放待办 → 不推', kv)


# ----------------------------------------------------------------------------------
# 静态：接线位置与反跑锚点
# ----------------------------------------------------------------------------------
def test_静态_轮末接线与写类口径():
    src = open(AGENT, encoding='utf-8').read()
    assert src.count('己.检查开放待办(轮次)') == 2, '驱动/驱动异步 两个轮末各应检查一次'
    assert src.count('己.推提醒事件()') >= 4, '原有步边界 + 轮末兜底仍在'
    assert '是只读命令(命令参数["命令"])' in src, '观察守卫 bash 只读分支的锚点丢失'
    perm = open(PERM, encoding='utf-8').read()
    assert '导出 是只读命令' in perm, '权限.light 未导出 是只读命令'
    disc = open(DISC, encoding='utf-8').read()
    assert '证据行' in disc and '规则文案表' in disc, '纪律段未挂证据纪律'
