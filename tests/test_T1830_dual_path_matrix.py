# -*- coding: utf-8 -*-
"""T-1830：双路径矩阵（同步/异步 × 流式/非流式 × 停止/目标续跑/自动续跑/压缩核心子集）。

核心判据（同源测试口径）：
  · 终态一致：正常/撞步数上限/预中止 在同步与异步路径返回同种类、同任务状态/退出码；
  · 事件帧形状一致：turn/start→step/start→step/end→turn/end 事件计数一致；
  · 可观测字段齐全：任务id/状态/开始/完成/退出码/事件id/trace_id/队列长度/延迟 均在；
  · 流式与非流式生产路径共用同一包装点 T1830执行轮次，处理对话的 /compact 与 /goal
    分支位于路径切换之前（两种开关下共享同一段代码）；
  · 自动续跑决策对同步/异步 max-steps 结果给出同一动作。
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SRC = os.path.join(ROOT, 'src')


def _clean_env(extra=None):
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_TOOL_ROOTS',
                        'HARNESS_MAX_STEPS', 'HARNESS_ASYNC_LOOP')}
    for repo in ('lightplugin', 'light-merge', 'light'):
        cand = os.path.join(os.path.dirname(ROOT), repo)
        if os.path.isdir(cand):
            env[repo if repo != 'light' else 'LIGHT'] = cand
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra:
        env.update(extra)
    return env


def _run(src, tmp_path, env=None, name='t1830_matrix.light'):
    f = tmp_path / name
    f.write_text(src, encoding='utf-8')
    p = subprocess.run([sys.executable, RUNNER, str(f)], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=300,
                       cwd=str(tmp_path), env=_clean_env(env))
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return p.returncode, p.stdout + p.stderr, kv


_COMMON_CLIENT = r'''
类 双模客户端:
  属性 模型名 等于 "mock"
  属性 模式 等于 "normal"
  属性 同步次数 等于 0
  属性 异步次数 等于 0
  段落 构造(模式):
    设 己.模型名 为 "mock"
    设 己.模式 为 模式
    设 己.同步次数 为 0
    设 己.异步次数 为 0
  段落 对话响应(网络消息, 选项表, 工具表, 增量回调 = 空):
    设 己.同步次数 为 己.同步次数 + 1
    返回 造响应(己.模式)
  段落 对话响应协程(消息表, 选项表, 工具表, 令牌, 超时秒):
    返回 异步响应(己)

异步 段落 异步响应(客户端对象):
  设 客户端对象.异步次数 为 客户端对象.异步次数 + 1
  设 块表 为 造响应(客户端对象.模式)
  返回 ["种类": "完成", "块表": 块表]

段落 造响应(模式):
  如果 模式 == "always_tool":
    返回 [
      ["type": "block-start", "index": 0, "blockType": "tool-call"],
      ["type": "tool-call-delta", "index": 0, "id": "call_x", "name": "echo", "argumentsDelta": "{}"],
      ["type": "block-end", "index": 0, "block": ["type": "tool-call", "id": "call_x", "name": "echo", "arguments": "{}"]],
      ["type": "finish", "reason": ["种类": "tool-calls"]]
    ]
  返回 [造块开始(0, "text"), 造文本增量(0, "一致"), 造块结束(0, ["type": "text", "text": "一致"]), 造用量块(造用量(4, 2)), 造结束(造停止原因())]

段落 假执行(参数):
  返回 ["content": [["type": "text", "text": "ok"]], "isError": 假]
'''

_NORMAL = r'''
从 web服务器 导入 T1830重置观测, T1830执行轮次, T1830观测快照
从 会话 导入 新建会话
从 工具 导入 工具注册表
从 流 导入 造块开始, 造文本增量, 造块结束, 造结束, 造停止原因, 造用量块, 造用量
''' + _COMMON_CLIENT + r'''
设 忽略 为 T1830重置观测()
设 会话对象 为 新建会话("m-normal", ".")
设 客户端 为 新建 双模客户端("normal")
设 结果 为 T1830执行轮次(客户端, 新建 工具注册表(), 会话对象, "你好", ["最大步数": 4], "m-normal", "m-normal")
打印("种类=" + 转字符串(结果["种类"]))
设 快照 为 T1830观测快照()
设 任务 为 快照["任务列表"][0]
打印("任务状态=" + 任务["状态"])
打印("退出码=" + 转字符串(任务["退出码"]))
打印("字段齐=" + 转字符串(字典包含键(任务, "任务id") 且 字典包含键(任务, "状态") 且 字典包含键(任务, "开始时刻") 且 字典包含键(任务, "完成时刻") 且 字典包含键(任务, "退出码")))
打印("事件字段齐=" + 转字符串(快照["最近事件id"] 且 快照["最近事件id"] != "" 且 快照["最近trace_id"] != "" 且 快照["最近完成延迟秒"] >= 0.0 且 快照["最近入队消费延迟秒"] >= 0.0))
打印("会话回合=" + 转字符串(长(会话对象.查询事件("turn/start", 0, 0))) + "," + 转字符串(长(会话对象.查询事件("turn/end", 0, 0))) + "," + 转字符串(长(会话对象.查询事件("step/start", 0, 0))) + "," + 转字符串(长(会话对象.查询事件("step/end", 0, 0))))
'''

_ABORT = r'''
从 web服务器 导入 T1830重置观测, T1830执行轮次, T1830观测快照, T1830补统计帧
从 会话 导入 新建会话
从 工具 导入 工具注册表
从 中止 导入 新建令牌
'''.replace('从 工具 导入 工具注册表\n', '从 工具 导入 工具注册表\n') + r'''
设 忽略 为 T1830重置观测()
设 令牌 为 新建令牌()
令牌.触发("用户取消")
设 会话对象 为 新建会话("m-abort", ".")
设 结果 为 T1830执行轮次(空, 新建 工具注册表(), 会话对象, "你好", ["最大步数": 4, "中止令牌": 令牌], "m-abort", "m-abort")
打印("种类=" + 转字符串(结果["种类"]))
设 快照 为 T1830观测快照()
设 任务 为 快照["任务列表"][0]
打印("任务状态=" + 任务["状态"])
打印("退出码=" + 转字符串(任务["退出码"]))
设 统 为 T1830补统计帧(["旧": 1])
打印("统计状态=" + 转字符串(统["异步状态"]))
'''

_MAXSTEPS = r'''
从 web服务器 导入 T1830重置观测, T1830执行轮次, T1830观测快照, T1830补统计帧
从 会话 导入 新建会话
从 工具 导入 工具注册表, 造工具定义
从 自动续跑 导入 造自动续跑状态, 自动续跑记账, 自动续跑决策
从 流 导入 造块开始, 造文本增量, 造块结束, 造结束, 造停止原因, 造用量块, 造用量
''' + _COMMON_CLIENT + r'''
设 忽略 为 T1830重置观测()
设 会话对象 为 新建会话("m-max", ".")
设 注册表 为 新建 工具注册表()
注册表.注册(造工具定义("echo", "回声", ["type": "object", "properties": {}], 假执行))
设 客户端 为 新建 双模客户端("always_tool")
设 选项 为 ["最大步数": 2]
设 结果 为 T1830执行轮次(客户端, 注册表, 会话对象, "一直调工具", 选项, "m-max", "m-max")
打印("种类=" + 转字符串(结果["种类"]))
设 快照 为 T1830观测快照()
设 任务 为 快照["任务列表"][0]
打印("任务状态=" + 任务["状态"])
设 状态 为 造自动续跑状态(2, 2)
设 记账后 为 自动续跑记账(状态, 结果)
设 决策 为 自动续跑决策(记账后, 结果)
打印("续跑动作=" + 转字符串(决策["动作"]))
设 统 为 T1830补统计帧(["旧": 1])
打印("统计状态=" + 转字符串(统["异步状态"]))
打印("统计完成=" + 转字符串(统["异步已完成"]))
'''


@pytest.mark.timeout(360)
def test_双路径正常轮终态与事件形状一致(tmp_path):
    rc_s, out_s, kv_s = _run(_NORMAL, tmp_path, None, 'm_sync.light')
    rc_a, out_a, kv_a = _run(_NORMAL, tmp_path, {'HARNESS_ASYNC_LOOP': '1'}, 'm_async.light')
    assert rc_s == 0 and rc_a == 0, f'sync={out_s[-1500:]}\nasync={out_a[-1500:]}'
    for key in ('种类', '任务状态', '退出码', '字段齐', '事件字段齐', '会话回合'):
        assert kv_s[key] == kv_a[key], f'{key}: sync={kv_s[key]} async={kv_a[key]}\n{out_s}\n{out_a}'
    assert kv_s['种类'] == 'completed' and kv_s['任务状态'] == 'completed' and kv_s['退出码'] == '0'
    assert kv_s['字段齐'] == 'True' and kv_s['事件字段齐'] == 'True'
    assert kv_s['会话回合'] == '1,1,1,1', kv_s


@pytest.mark.timeout(360)
def test_双路径停止语义一致(tmp_path):
    rc_s, out_s, kv_s = _run(_ABORT, tmp_path, None, 'm_abort_sync.light')
    rc_a, out_a, kv_a = _run(_ABORT, tmp_path, {'HARNESS_ASYNC_LOOP': '1'}, 'm_abort_async.light')
    assert rc_s == 0 and rc_a == 0, f'sync={out_s[-1500:]}\nasync={out_a[-1500:]}'
    for key in ('种类', '任务状态', '退出码', '统计状态'):
        assert kv_s[key] == kv_a[key], f'{key}: sync={kv_s[key]} async={kv_a[key]}\n{out_s}\n{out_a}'
    assert kv_s['种类'] == 'aborted' and kv_s['任务状态'] == 'stopped' and kv_s['退出码'] == '-1'
    assert kv_s['统计状态'] == 'stopped'


@pytest.mark.timeout(360)
def test_双路径自动续跑决策一致(tmp_path):
    rc_s, out_s, kv_s = _run(_MAXSTEPS, tmp_path, None, 'm_max_sync.light')
    rc_a, out_a, kv_a = _run(_MAXSTEPS, tmp_path, {'HARNESS_ASYNC_LOOP': '1'}, 'm_max_async.light')
    assert rc_s == 0 and rc_a == 0, f'sync={out_s[-2000:]}\nasync={out_a[-2000:]}'
    for key in ('种类', '任务状态', '续跑动作', '统计状态', '统计完成'):
        assert kv_s[key] == kv_a[key], f'{key}: sync={kv_s[key]} async={kv_a[key]}\n{out_s}\n{out_a}'
    assert kv_s['种类'] == 'max-steps' and kv_s['任务状态'] == 'completed'
    assert kv_s['续跑动作'] == '续跑'
    assert kv_s['统计状态'] == 'completed' and kv_s['统计完成'] == '1'


def test_流式非流式与压缩目标分支静态共享():
    web = open(os.path.join(SRC, 'web服务器.light'), encoding='utf-8').read()
    # 流式（后台跑一轮）与非流式（跑非流式轮程）及排队消费（后台消费待办）三处都走统一包装点
    assert '段落 后台跑一轮(载具):' in web
    assert '段落 跑非流式轮程(载具):' in web
    assert '段落 后台消费待办(' in web
    assert web.count('T1830执行轮次(载具["客户端"], 载具["注册表"], 会话对象') == 3
    # 流式响应构造保持原形状（只增不改）：造流式响应 仍在，非流式帧仍走 choices/message
    assert '段落 造流式响应(' in web
    assert '"object": "chat.completion"' in web
    # /compact 与 /goal 分支在 处理对话 内，与 异步开关 无关（开关只在包装点分支）
    assert '处理压缩命令' in web and '建会话目标' in web
    start = web.index('段落 处理对话(')
    end = web.index('段落 造流式响应(', start)
    body = web[start:end]
    assert '处理压缩命令' in body and '建会话目标' in body
    # 同步路径仍保留（标 deprecated）且异步适配层在 异步代理.light
    async_src = open(os.path.join(SRC, '异步代理.light'), encoding='utf-8').read()
    assert 'deprecated' in async_src and 'HARNESS_ASYNC_LOOP' in async_src
