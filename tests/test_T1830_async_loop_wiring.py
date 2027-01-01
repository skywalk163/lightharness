# -*- coding: utf-8 -*-
"""T-1830：可观测性 + 异步循环生产接线 + 看门狗心跳 + 后台长命令插话 E2E。"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SRC = os.path.join(ROOT, 'src')
APP_JS = os.path.join(ROOT, 'webui', 'app.js')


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


def _run(src, tmp_path, env=None, name='t1830_driver.light'):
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


_SWITCH = r'''
从 异步代理 导入 异步循环已启用
设 开 为 异步循环已启用()
打印("开关=" + 转字符串(开))
'''


def test_异步开关默认关且只认真值(tmp_path):
    cases = [(None, 'False'), ('1', 'True'), ('true', 'True'), ('YES', 'True'),
             ('on', 'True'), ('0', 'False'), ('off', 'False'), ('', 'False')]
    for i, (val, expect) in enumerate(cases):
        extra = {} if val is None else {'HARNESS_ASYNC_LOOP': val}
        rc, out, kv = _run(_SWITCH, tmp_path, extra, f'switch_{i}.light')
        assert rc == 0, out[-2000:]
        assert kv.get('开关') == expect, f'val={val!r} out={out}'


_ASYNC_OBS = r'''
从 web服务器 导入 T1830重置观测, T1830执行轮次, T1830观测快照, T1830看门狗心跳表, T1830观测响应, T1830补统计帧
从 会话 导入 新建会话
从 工具 导入 工具注册表
从 中止 导入 新建令牌
从 流 导入 造块开始, 造文本增量, 造块结束, 造结束, 造停止原因, 造用量块, 造用量

类 假异步客户端:
  属性 模型名 等于 "mock"
  属性 次数 等于 0
  段落 构造:
    设 己.模型名 为 "mock"
    设 己.次数 为 0
  段落 对话响应协程(消息表, 选项表, 工具表, 令牌, 超时秒):
    返回 假协程(己)

异步 段落 假协程(客户端对象):
  设 客户端对象.次数 为 客户端对象.次数 + 1
  设 块表 为 [造块开始(0, "text"), 造文本增量(0, "异步"), 造块结束(0, ["type": "text", "text": "异步"]), 造用量块(造用量(10, 5)), 造结束(造停止原因())]
  返回 ["种类": "完成", "块表": 块表]

设 忽略 为 T1830重置观测()
设 会话对象 为 新建会话("s-async", ".")
设 客户端 为 新建 假异步客户端()
设 注册表 为 新建 工具注册表()
设 选项 为 ["最大步数": 4]
设 结果 为 T1830执行轮次(客户端, 注册表, 会话对象, "你好", 选项, "s-async", "s-async")
打印("种类=" + 转字符串(结果["种类"]))
打印("次数=" + 转字符串(客户端.次数))
设 快照 为 T1830观测快照()
打印("任务数=" + 转字符串(快照["统计"]["任务数"]))
设 任务 为 快照["任务列表"][0]
打印("任务状态=" + 任务["状态"])
打印("来源=" + 任务["来源"])
打印("有taskid=" + 转字符串(任务["任务id"] != ""))
打印("退出码=" + 转字符串(任务["退出码"]))
打印("最近事件非空=" + 转字符串(快照["最近事件id"] != ""))
打印("最近trace非空=" + 转字符串(快照["最近trace_id"] != ""))
打印("完成延迟非负=" + 转字符串(快照["最近完成延迟秒"] >= 0.0))
打印("消费延迟非负=" + 转字符串(快照["最近入队消费延迟秒"] >= 0.0))
设 狗 为 T1830看门狗心跳表()
设 心表 为 狗["心跳表"]
打印("心跳齐=" + 转字符串(字典包含键(心表, "模型请求") 且 字典包含键(心表, "工具执行") 且 字典包含键(心表, "事件循环") 且 字典包含键(心表, "连接")))
设 完成事件 为 会话对象.查询事件("task/completed", 0, 0)
打印("完成事件数=" + 转字符串(长(完成事件)))
设 完成数据 为 完成事件[0]["数据"]
打印("完成事件状态=" + 转字符串(完成数据["状态"]))
打印("完成事件含事件id=" + 转字符串(完成数据["事件id"] != ""))
打印("完成事件含trace=" + 转字符串(完成数据["trace_id"] != ""))
设 统计 为 ["旧键": 7]
设 增补 为 T1830补统计帧(统计)
打印("旧键保留=" + 转字符串(增补["旧键"] == 7))
打印("增量键齐=" + 转字符串(字典包含键(增补, "异步任务数") 且 字典包含键(增补, "异步运行中") 且 字典包含键(增补, "异步已完成") 且 字典包含键(增补, "异步失败") 且 字典包含键(增补, "异步已停止") 且 字典包含键(增补, "异步状态") 且 字典包含键(增补, "队列长度") 且 字典包含键(增补, "最近事件id") 且 字典包含键(增补, "最近trace_id") 且 字典包含键(增补, "最近完成延迟秒") 且 字典包含键(增补, "最近入队消费延迟秒")))
设 响 为 T1830观测响应("任务id=" + 任务["任务id"])
打印("响应状态=" + 转字符串(响["状态"]))
打印("响应含任务=" + 转字符串(字符串包含(响["体"], 任务["任务id"])))
'''


@pytest.mark.timeout(360)
def test_异步生产接线可观测与看门狗心跳(tmp_path):
    rc, out, kv = _run(_ASYNC_OBS, tmp_path, {'HARNESS_ASYNC_LOOP': '1'}, 't1830_async_obs.light')
    assert rc == 0, f'rc={rc}\n{out[-3000:]}'
    assert kv['种类'] == 'completed', out
    assert kv['次数'] == '1', out
    assert kv['任务数'] == '1' and kv['任务状态'] == 'completed' and kv['来源'] == '异步', out
    assert kv['有taskid'] == 'True' and kv['退出码'] == '0', out
    assert kv['最近事件非空'] == 'True' and kv['最近trace非空'] == 'True', out
    assert kv['完成延迟非负'] == 'True' and kv['消费延迟非负'] == 'True', out
    assert kv['心跳齐'] == 'True', out
    assert kv['完成事件数'] == '1' and kv['完成事件状态'] == 'completed', out
    assert kv['完成事件含事件id'] == 'True' and kv['完成事件含trace'] == 'True', out
    assert kv['旧键保留'] == 'True' and kv['增量键齐'] == 'True', out
    assert kv['响应状态'] == '200' and kv['响应含任务'] == 'True', out


_ABORTED = r'''
从 web服务器 导入 T1830重置观测, T1830执行轮次, T1830观测快照
从 会话 导入 新建会话
从 工具 导入 工具注册表
从 中止 导入 新建令牌
设 忽略 为 T1830重置观测()
设 令牌 为 新建令牌()
令牌.触发("用户取消")
设 会话对象 为 新建会话("s-abort", ".")
设 注册表 为 新建 工具注册表()
设 选项 为 ["最大步数": 4, "中止令牌": 令牌]
设 结果 为 T1830执行轮次(空, 注册表, 会话对象, "你好", 选项, "s-abort", "s-abort")
打印("种类=" + 转字符串(结果["种类"]))
设 快照 为 T1830观测快照()
设 任务 为 快照["任务列表"][0]
打印("任务状态=" + 任务["状态"])
打印("退出码=" + 转字符串(任务["退出码"]))
设 完成事件 为 会话对象.查询事件("task/completed", 0, 0)
打印("完成事件数=" + 转字符串(长(完成事件)))
打印("完成状态=" + 转字符串(完成事件[0]["数据"]["状态"]))
'''


@pytest.mark.timeout(360)
def test_异步中止记为已停止并入会话(tmp_path):
    rc, out, kv = _run(_ABORTED, tmp_path, {'HARNESS_ASYNC_LOOP': '1'}, 't1830_aborted.light')
    assert rc == 0, f'rc={rc}\n{out[-3000:]}'
    assert kv['种类'] == 'aborted', out
    assert kv['任务状态'] == 'stopped' and kv['退出码'] == '-1', out
    assert kv['完成事件数'] == '1' and kv['完成状态'] == 'stopped', out


_SYNC_PATH = r'''
从 web服务器 导入 T1830重置观测, T1830执行轮次, T1830观测快照, T1830同步路径状态, T1830补统计帧
从 会话 导入 新建会话
从 工具 导入 工具注册表
从 流 导入 造块开始, 造文本增量, 造块结束, 造结束, 造停止原因, 造用量块, 造用量

类 假同步客户端:
  属性 模型名 等于 "mock"
  属性 次数 等于 0
  段落 构造:
    设 己.模型名 为 "mock"
    设 己.次数 为 0
  段落 对话响应(消息表, 选项表, 工具表, 增量回调 = 空):
    设 己.次数 为 己.次数 + 1
    返回 [造块开始(0, "text"), 造文本增量(0, "同步"), 造块结束(0, ["type": "text", "text": "同步"]), 造用量块(造用量(3, 2)), 造结束(造停止原因())]

设 忽略 为 T1830重置观测()
设 会话对象 为 新建会话("s-sync", ".")
设 客户端 为 新建 假同步客户端()
设 注册表 为 新建 工具注册表()
设 结果 为 T1830执行轮次(客户端, 注册表, 会话对象, "你好", ["最大步数": 4], "s-sync", "s-sync")
打印("种类=" + 转字符串(结果["种类"]))
打印("次数=" + 转字符串(客户端.次数))
设 快照 为 T1830观测快照()
设 任务 为 快照["任务列表"][0]
打印("任务状态=" + 任务["状态"])
打印("来源=" + 任务["来源"])
打印("同步状态=" + 转字符串(T1830同步路径状态))
设 统 为 T1830补统计帧(["旧": 1])
打印("异步状态=" + 转字符串(统["异步状态"]))
打印("完成数=" + 转字符串(统["异步已完成"]))
'''


@pytest.mark.timeout(360)
def test_默认走同步保留一版且统计帧增量键(tmp_path):
    rc, out, kv = _run(_SYNC_PATH, tmp_path, None, 't1830_sync.light')
    assert rc == 0, f'rc={rc}\n{out[-3000:]}'
    assert kv['种类'] == 'completed' and kv['次数'] == '1', out
    assert kv['任务状态'] == 'completed' and kv['来源'] == '同步', out
    assert kv['同步状态'] == 'deprecated', out
    assert kv['异步状态'] == 'completed' and kv['完成数'] == '1', out


def test_静态接线_路由与前端状态条存在():
    web = open(os.path.join(SRC, 'web服务器.light'), encoding='utf-8').read()
    assert '路径 == "/api/async/observability"' in web
    assert 'HARNESS_ASYNC_LOOP' in open(os.path.join(SRC, '异步代理.light'), encoding='utf-8').read()
    # 三个生产调用点统一走 T1830执行轮次；不再直接裸调 跑一轮（适配层内部保留同步路径一版）
    assert web.count('T1830执行轮次(载具["客户端"], 载具["注册表"], 会话对象') >= 3
    assert web.count('设 结果 为 跑一轮(') == 1
    app = open(APP_JS, encoding='utf-8').read()
    for label in ('运行中', '完成', '失败', '已停止'):
        assert label in app
    assert 'renderAsyncTaskBar' in app and 'async-task-bar' in app


_E2E = r'''
从 代理 导入 代理循环
从 作业管理器占位 导入 空
'''
# 说明：上面占位不执行；真正 E2E 源在下方拼接，避免无关导入影响其它用例。
_E2E = r'''
从 代理 导入 代理循环
从 会话 导入 新建会话
从 工具 导入 工具注册表, 造工具定义
从 工具_作业 导入 作业管理器
从 消息 导入 造文本块
从 流 导入 造块开始, 造文本增量, 造工具调用增量, 造块结束, 造结束, 造停止原因, 造工具调用原因, 造用量块, 造用量
从 web服务器 导入 T1830重置观测, T1830执行轮次, T1830观测快照

设 长命令管理器 为 空
设 长命令代理 为 空

段落 假启动(命令, 超时):
  返回 ["句柄": "h-long"]

段落 假读取增量(句柄, 起):
  返回 ["输出": "长命令仍在运行", "新偏移": 0, "是否结束": 假, "退出码": 空]

段落 假终止(句柄):
  返回 真

段落 长命令执行(参数):
  设 作业id 为 长命令管理器.启动("后台长命令")
  设 忽略 为 长命令代理.推入收件(["文本": "新消息：当前步结束后请处理这条补充", "id": "u-e2e-0001", "来源": "steer"])
  返回 [造文本块("已启动 " + 作业id)]

类 回放客户端:
  属性 模型名 等于 "mock"
  属性 请求数 等于 0
  属性 请求文本表 等于 空
  段落 构造:
    设 己.模型名 为 "mock"
    设 己.请求数 为 0
    设 己.请求文本表 为 []
  段落 摊平(网络消息):
    设 结果 为 ""
    遍历 条 之 网络消息:
      设 内容 为 条["content"]
      如果 是字符串(内容) == 真:
        设 结果 为 结果 + "|" + 内容
    返回 结果
  段落 对话响应(网络消息, 选项表, 工具表, 增量回调 = 空):
    设 己.请求数 为 己.请求数 + 1
    己.请求文本表.追加(己.摊平(网络消息))
    如果 己.请求数 == 1:
      返回 [
        ["type": "block-start", "index": 0, "blockType": "tool-call"],
        ["type": "tool-call-delta", "index": 0, "id": "c1", "name": "后台长命令", "argumentsDelta": "{}"],
        ["type": "block-end", "index": 0, "block": ["type": "tool-call", "id": "c1", "name": "后台长命令", "arguments": "{}"]],
        ["type": "finish", "reason": ["种类": "tool-calls"]]
      ]
    返回 [
      ["type": "block-start", "index": 0, "blockType": "text"],
      ["type": "text-delta", "index": 0, "text": "完成并处理了插话"],
      ["type": "block-end", "index": 0, "block": ["type": "text", "text": "完成并处理了插话"]],
      ["type": "finish", "reason": ["种类": "stop"]]
    ]

类 假同步客户端:
  属性 模型名 等于 "mock"
  属性 次数 等于 0
  段落 构造:
    设 己.模型名 为 "mock"
    设 己.次数 为 0
  段落 对话响应(消息表, 选项表, 工具表, 增量回调 = 空):
    设 己.次数 为 己.次数 + 1
    返回 [造块开始(0, "text"), 造文本增量(0, "收尾"), 造块结束(0, ["type": "text", "text": "收尾"]), 造用量块(造用量(3, 2)), 造结束(造停止原因())]

段落 主:
  全局 长命令管理器
  全局 长命令代理
  设 忽略 为 T1830重置观测()
  设 长命令管理器 为 新建 作业管理器(["启动": 假启动, "读取增量": 假读取增量, "终止": 假终止])
  设 会话对象 为 新建会话("s-e2e", ".")
  设 注册表 为 新建 工具注册表()
  注册表.注册(造工具定义("后台长命令", "起一个后台长命令", ["type": "object", "properties": {}], 长命令执行))
  设 客户端 为 新建 回放客户端()
  设 代理对象 为 新建 代理循环(会话对象, 客户端, 注册表, ["最大步数": 6])
  设 长命令代理 为 代理对象
  设 结果 为 代理对象.驱动("请启动后台长命令")
  打印("种类=" + 转字符串(结果["种类"]))
  打印("请求数=" + 转字符串(客户端.请求数))
  打印("第一步含插话=" + 转字符串(字符串包含(客户端.请求文本表[0], "当前步结束后请处理")))
  打印("第二步含插话=" + 转字符串(字符串包含(客户端.请求文本表[1], "当前步结束后请处理")))
  打印("已消费收件=" + 转字符串(代理对象.已消费收件))
  打印("长命令仍在跑=" + 转字符串(长命令管理器.未结束数() == 1))
  设 终止结果 为 长命令管理器.终止("job-1")
  打印("可终止=" + 转字符串(终止结果))
  设 工具结果 为 会话对象.查询事件("tool/result", 0, 0)
  打印("工具结果含作业=" + 转字符串(字符串包含(转字符串(工具结果[0]["数据"]), "job-1")))
  # 完成事件入会话：走 web服务器 执行包装（记录完成事件开关打开）
  设 同步客户端 为 新建 假同步客户端()
  设 收尾结果 为 T1830执行轮次(同步客户端, 新建 工具注册表(), 会话对象, "收尾", ["最大步数": 2, "记录完成事件": 真], "s-e2e", "s-e2e")
  打印("收尾种类=" + 转字符串(收尾结果["种类"]))
  设 完成事件 为 会话对象.查询事件("task/completed", 0, 0)
  打印("完成事件数=" + 转字符串(长(完成事件)))
  打印("完成事件状态=" + 转字符串(完成事件[0]["数据"]["状态"]))
主()
'''


@pytest.mark.timeout(360)
def test_后台长命令运行中插话与完成事件入会话(tmp_path):
    rc, out, kv = _run(_E2E, tmp_path, None, 't1830_e2e.light')
    assert rc == 0, f'rc={rc}\n{out[-4000:]}'
    assert kv['种类'] == 'completed', out
    assert kv['请求数'] == '2', out
    assert kv['第一步含插话'] == 'False', out
    assert kv['第二步含插话'] == 'True', f'插话应在当前步结束后的下一步生效\n{out}'
    assert kv['已消费收件'] == '1', out
    assert kv['长命令仍在跑'] == 'True', out
    assert kv['可终止'] == 'True', out
    assert kv['工具结果含作业'] == 'True', out
    assert kv['收尾种类'] == 'completed', out
    assert kv['完成事件数'] == '1' and kv['完成事件状态'] == 'completed', out
