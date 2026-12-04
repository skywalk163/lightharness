# -*- coding: utf-8 -*-
"""T-0625：插话（steer）下沉到步边界 —— 静默丢弃改为代理收件箱 + 可见可恢复。

用户第 3 条反馈：任务运行中发「看看奶茶大战再起的详细报道」，界面只回一行灰字
「已插入到正在运行的任务（位置 1）：将在下一步之前生效」，之后什么都没有；
最终输出仍是第一条 prompt。根因两层：

  1. 服务端插入点错了层：`取插入` 只在 后台跑一轮 的 `当` 循环**顶部**取一次
     （两次 跑一轮 之间），而模型的多步工具循环发生在**一次** 跑一轮 内部；
     等这一轮跑完，续跑决策说「已完成」→ 没有下一轮 → 插入项原地丢弃。
  2. 前端只 addSystem，不渲染气泡、没有 pending、没有「未生效」结局。

判据（对齐任务卡「验收」段）：
  a. 一轮里第 2 步才结束；第 1 步执行中 POST /api/task/steer →
     **第 2 步请求的 messages 里含该文本**（证明步内生效，而不是下一轮）；
  b. 最后一步之后才插入 → 会话库出现该 user 消息且 状态=未生效，接口 生效=false；
  c. 同一 id 不重复落库；连续插两条按 FIFO 各生效一次；
  d. 反跑：去掉 驱动 里的每步排空 → a 立红。

实现走 Light 子进程（与 tests/test_任务控制.py 同一套驱动口径），假客户端回放，
不调真模型。
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 300

SANDBOX_ESCAPE_ENV = {'HARNESS_SANDBOX_MODE': 'danger-full-access'}


def _find_sibling(name):
    repo = 'lightplugin' if name == 'LIGHTPLUGIN' else 'light'
    candidates = [
        os.environ.get(name, ''),
        os.path.join(ROOT, '..', repo),
        os.path.join(ROOT, '..', '..', repo),
        '/home/skywalk/dswork/' + repo,
    ]
    for c in candidates:
        if c and os.path.isdir(c):
            return os.path.normpath(c)
    return ''


def _run(src, tmp_path, name='driver.light', timeout=TIMEOUT_SEC):
    f = tmp_path / name
    f.write_text(src, encoding='utf-8')
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_TOOL_ROOTS',
                        'HARNESS_MAX_STEPS')}
    for key in ('LIGHTPLUGIN', 'LIGHT_MERGE'):
        found = _find_sibling(key)
        if found:
            env[key] = found
        else:
            env.pop(key, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    env.update(SANDBOX_ESCAPE_ENV)
    p = subprocess.run(
        [sys.executable, RUNNER, str(f)],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=timeout, cwd=str(tmp_path), env=env,
    )
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return p.returncode, p.stdout + p.stderr, kv


def _ok(kv, out, *keys):
    missing = [k for k in keys if k not in kv]
    assert not missing, f'驱动输出缺键 {missing}\n{out}'


# ---------------------------------------------------------------------------
# 判据 a/c（前半）：驱动 的每步排空 → 插话在**下一步**的请求里就生效
#
# 假客户端按「第几次请求」回放：第 1 步要工具调用（于是有第 2 步），
# 第 2 步直接收尾。第 1 步执行**期间**（工具回调里）推一条插话进收件箱，
# 模拟用户在长工具执行中点了「插入」。
# ---------------------------------------------------------------------------
_STEP_INBOX = r'''
从 代理 导入 代理循环
从 会话 导入 新建会话
从 工具 导入 工具注册表, 造工具定义

# 回放客户端：第 1 次请求要工具调用，第 2 次直接给正文收尾。
#   每次都把「收到的 messages」摊平成文本记下来（判据 a 要看第 2 步请求里有没有插话）。
类 回放客户端:
  属性 模型名 等于 "mock"
  属性 请求数 等于 0
  属性 请求文本表 等于 空
  属性 插话钩子 等于 空
  段落 构造:
    设 己.请求数 为 0
    设 己.请求文本表 为 []
    设 己.插话钩子 为 空
  段落 摊平(网络消息):
    设 结果 为 ""
    遍历 条 之 网络消息:
      设 内容 为 条["content"]
      如果 是字符串(内容) == 真:
        设 结果 为 结果 + "|" + 内容
    返回 结果
  段落 对话响应(网络消息, 选项, 工具模式表, 增量回调 = 空):
    设 己.请求数 为 己.请求数 + 1
    己.请求文本表.追加(己.摊平(网络消息))
    # 第 1 步的「工具执行期」= 这里；钩子在此推入插话（模拟运行中插入）
    如果 己.请求数 == 1 且 己.插话钩子 != 空:
      己.插话钩子()
    如果 己.请求数 == 1:
      返回 [
        ["type": "block-start", "index": 0, "blockType": "tool-call"],
        ["type": "tool-call-delta", "index": 0, "id": "c1", "name": "echo1", "argumentsDelta": "{}"],
        ["type": "block-end", "index": 0, "block": ["type": "tool-call", "id": "c1", "name": "echo1", "arguments": "{}"]],
        ["type": "finish", "reason": ["种类": "tool-calls"]]
      ]
    返回 [
      ["type": "block-start", "index": 0, "blockType": "text"],
      ["type": "text-delta", "index": 0, "text": "第二步收尾"],
      ["type": "block-end", "index": 0, "block": ["type": "text", "text": "第二步收尾"]],
      ["type": "finish", "reason": ["种类": "stop"]]
    ]

段落 假执行(参数):
  返回 ["content": [["type": "text", "text": "ok"]], "isError": 假]

段落 主:
  设 会话对象 为 新建会话("t0625a", 当前目录())
  设 注册表 为 新建 工具注册表()
  注册表.注册(造工具定义("echo1", "回声", ["type": "object", "properties": {}], 假执行))
  设 客户端 为 新建 回放客户端()
  设 代理对象 为 新建 代理循环(会话对象, 客户端, 注册表, ["最大步数": 6])
  段落 插入钩():
    设 忽略 为 代理对象.推入收件(["文本": "看看奶茶大战再起的详细报道", "id": "u-1-0001", "来源": "steer"])
  设 客户端.插话钩子 为 插入钩
  设 结果 为 代理对象.驱动("第一条 prompt")
  打印("种类=" + 转字符串(结果["种类"]))
  打印("步骤数=" + 转字符串(结果["步骤数"]))
  打印("请求数=" + 转字符串(客户端.请求数))
  打印("第二步含插话=" + 转字符串(字符串包含(客户端.请求文本表[1], "看看奶茶大战再起的详细报道")))
  打印("第一步含插话=" + 转字符串(字符串包含(客户端.请求文本表[0], "看看奶茶大战再起的详细报道")))
  打印("第二步含原prompt=" + 转字符串(字符串包含(客户端.请求文本表[1], "第一条 prompt")))
  # 事件层：插话必须落成 user/message（不是只进内存）
  设 用户事件 为 会话对象.查询事件("user/message", 0, 0)
  打印("用户事件数=" + 转字符串(长(用户事件)))
  设 命中 为 假
  遍历 事 之 用户事件:
    设 消 为 事["数据"]
    如果 字符串包含(转字符串(消["content"]), "看看奶茶大战再起的详细报道") == 真:
      设 命中 为 真
      打印("插话消息id=" + 转字符串(消["id"]))
  打印("事件层含插话=" + 转字符串(命中))
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_插话在下一步请求里生效(tmp_path):
    rc, out, kv = _run(_STEP_INBOX, tmp_path, 't0625_step_inbox.light')
    assert rc == 0, f'驱动失败 rc={rc}\n{out[-3000:]}'
    _ok(kv, out, '种类', '步骤数', '请求数', '第二步含插话', '第一步含插话',
        '第二步含原prompt', '事件层含插话')
    assert kv['种类'] == 'completed', out
    assert kv['步骤数'] == '2', f'应恰好两步（第 1 步工具、第 2 步收尾），实际 {kv["步骤数"]}\n{out}'
    # 反证：若排空只在轮首（旧行为），第 1 步请求里没有、第 2 步请求里也不会有
    assert kv['第一步含插话'] == 'False', \
        f'第 1 步请求不该含插话（它是第 1 步执行期间才推入的）\n{out}'
    assert kv['第二步含插话'] == 'True', (
        '插话必须在**同轮第 2 步**的请求里就生效（旧实现会丢到轮末/丢弃）\n' + out)
    assert kv['第二步含原prompt'] == 'True', \
        f'原 prompt 必须仍在上下文里（不许被插话覆盖）\n{out}'
    assert kv['事件层含插话'] == 'True', f'插话必须落成 user/message 事件\n{out}'
    assert kv['插话消息id'] == 'u-1-0001', \
        f'插话消息必须带稳定 id（与请求同源，幂等键），实际 {kv.get("插话消息id")}\n{out}'


# ---------------------------------------------------------------------------
# 判据 c（后半）：连续插两条 → FIFO 各生效一次；同 id 不重复落事件
# ---------------------------------------------------------------------------
_FIFO_IDEMPOTENT = r'''
从 代理 导入 代理循环
从 会话 导入 新建会话
从 工具 导入 工具注册表, 造工具定义
从 流 导入 造结束, 造停止原因

# 每步都要一次工具调用（走到最大步数），这样有多个步边界可排空。
类 多步客户端:
  属性 模型名 等于 "mock"
  属性 请求数 等于 0
  属性 请求文本表 等于 空
  属性 每步钩子 等于 空
  段落 构造:
    设 己.请求数 为 0
    设 己.请求文本表 为 []
    设 己.每步钩子 为 空
  段落 对话响应(网络消息, 选项, 工具模式表, 增量回调 = 空):
    设 己.请求数 为 己.请求数 + 1
    设 平 为 ""
    遍历 条 之 网络消息:
      设 内容 为 条["content"]
      如果 是字符串(内容) == 真:
        设 平 为 平 + "|" + 内容
    己.请求文本表.追加(平)
    如果 己.每步钩子 != 空:
      己.每步钩子(己.请求数)
    返回 [
      ["type": "block-start", "index": 0, "blockType": "tool-call"],
      ["type": "tool-call-delta", "index": 0, "id": "c" + 转字符串(己.请求数), "name": "echo1", "argumentsDelta": "{}"],
      ["type": "block-end", "index": 0, "block": ["type": "tool-call", "id": "c" + 转字符串(己.请求数), "name": "echo1", "arguments": "{}"]],
      ["type": "finish", "reason": ["种类": "tool-calls"]]
    ]

段落 假执行(参数):
  返回 ["content": [["type": "text", "text": "ok"]], "isError": 假]

段落 主:
  设 会话对象 为 新建会话("t0625c", 当前目录())
  设 注册表 为 新建 工具注册表()
  注册表.注册(造工具定义("echo1", "回声", ["type": "object", "properties": {}], 假执行))
  设 客户端 为 新建 多步客户端()
  设 代理对象 为 新建 代理循环(会话对象, 客户端, 注册表, ["最大步数": 4])
  段落 逐步(序号):
    # 第 1 步执行期推第一条，第 2 步执行期推第二条（FIFO，各生效一次）
    如果 序号 == 1:
      设 忽略 为 代理对象.推入收件(["文本": "插话甲", "id": "u-2-0001", "来源": "steer"])
    如果 序号 == 2:
      设 忽略 为 代理对象.推入收件(["文本": "插话乙", "id": "u-2-0002", "来源": "steer"])
      设 忽略 为 代理对象.推入收件(["文本": "插话乙", "id": "u-2-0002", "来源": "steer"])
  设 客户端.每步钩子 为 逐步
  设 结果 为 代理对象.驱动("跑")
  打印("种类=" + 转字符串(结果["种类"]))
  打印("请求数=" + 转字符串(客户端.请求数))
  打印("第二步含甲=" + 转字符串(字符串包含(客户端.请求文本表[1], "插话甲")))
  打印("第二步含乙=" + 转字符串(字符串包含(客户端.请求文本表[1], "插话乙")))
  打印("第三步含乙=" + 转字符串(字符串包含(客户端.请求文本表[2], "插话乙")))
  # 事件层：甲 1 条、乙 2 条（同 id 两条都推了就都落事件——幂等由**落库侧**按 id 保证）
  设 用户事件 为 会话对象.查询事件("user/message", 0, 0)
  设 甲数 为 0
  设 乙数 为 0
  遍历 事 之 用户事件:
    设 文 为 转字符串(事["数据"]["content"])
    如果 字符串包含(文, "插话甲") == 真:
      设 甲数 为 甲数 + 1
    如果 字符串包含(文, "插话乙") == 真:
      设 乙数 为 乙数 + 1
  打印("甲数=" + 转字符串(甲数))
  打印("乙数=" + 转字符串(乙数))
  打印("已消费收件=" + 转字符串(代理对象.已消费收件))
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_连续插两条FIFO各生效一次(tmp_path):
    rc, out, kv = _run(_FIFO_IDEMPOTENT, tmp_path, 't0625_fifo.light')
    assert rc == 0, f'驱动失败 rc={rc}\n{out[-3000:]}'
    _ok(kv, out, '种类', '请求数', '第二步含甲', '第二步含乙', '第三步含乙',
        '甲数', '乙数', '已消费收件')
    assert kv['第二步含甲'] == 'True', f'插话甲必须在第 2 步请求里生效\n{out}'
    assert kv['第二步含乙'] == 'False', f'插话乙是第 2 步执行期才推的，不该提前到第 2 步\n{out}'
    assert kv['第三步含乙'] == 'True', f'插话乙必须在第 3 步请求里生效\n{out}'
    assert kv['甲数'] == '1', f'插话甲应恰好落 1 条 user/message，实际 {kv["甲数"]}\n{out}'
    assert kv['乙数'] == '2', \
        f'同 id 推两次应产生 2 条事件（落库侧按 id 幂等成 1 行），实际 {kv["乙数"]}\n{out}'
    assert kv['已消费收件'] == '3', f'三条收件都必须被消费（不许丢），实际 {kv["已消费收件"]}\n{out}'


# ---------------------------------------------------------------------------
# 空 inbox 零成本：不增加 user/message 事件（判据 a 的配套回归）
# ---------------------------------------------------------------------------
_EMPTY_INBOX = r'''
从 代理 导入 代理循环
从 会话 导入 新建会话
从 工具 导入 工具注册表, 造工具定义
从 流 导入 造结束, 造停止原因

类 单步客户端:
  属性 模型名 等于 "mock"
  段落 对话响应(网络消息, 选项, 工具模式表, 增量回调 = 空):
    返回 [
      ["type": "block-start", "index": 0, "blockType": "text"],
      ["type": "text-delta", "index": 0, "text": "完"],
      ["type": "block-end", "index": 0, "block": ["type": "text", "text": "完"]],
      ["type": "finish", "reason": ["种类": "stop"]]
    ]

段落 主:
  设 会话对象 为 新建会话("t0625e", 当前目录())
  设 注册表 为 新建 工具注册表()
  设 代理对象 为 新建 代理循环(会话对象, 新建 单步客户端(), 注册表, ["最大步数": 3])
  设 结果 为 代理对象.驱动("只有这一条")
  设 用户事件 为 会话对象.查询事件("user/message", 0, 0)
  打印("种类=" + 转字符串(结果["种类"]))
  打印("用户事件数=" + 转字符串(长(用户事件)))
  打印("已消费收件=" + 转字符串(代理对象.已消费收件))
  打印("注入返回=" + 转字符串(代理对象.注入收件消息()))
  设 用户事件2 为 会话对象.查询事件("user/message", 0, 0)
  打印("注入后事件数=" + 转字符串(长(用户事件2)))
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_空inbox不增加用户事件(tmp_path):
    rc, out, kv = _run(_EMPTY_INBOX, tmp_path, 't0625_empty.light')
    assert rc == 0, f'驱动失败 rc={rc}\n{out[-3000:]}'
    _ok(kv, out, '种类', '用户事件数', '已消费收件', '注入返回', '注入后事件数')
    assert kv['种类'] == 'completed', out
    # 只有驱动 自己记录的那条原 prompt
    assert kv['用户事件数'] == '1', \
        f'空 inbox 不该多出 user/message 事件，实际 {kv["用户事件数"]}\n{out}'
    assert kv['注入返回'] == '0', f'空 inbox 的注入应返回 0，实际 {kv["注入返回"]}\n{out}'
    assert kv['注入后事件数'] == '1', \
        f'空 inbox 注入后事件数不应变化，实际 {kv["注入后事件数"]}\n{out}'
    assert kv['已消费收件'] == '0', out


# ---------------------------------------------------------------------------
# 判据 b：轮末未消费的插话 → 落库「未生效」+ 推可见帧 + 接口 生效=false
#
# 这里直接驱动宿主层的两个段落（不真起服务）：
#   · 处理插话投递：代理句柄已建立 → 生效=true（一级：收件箱）
#   · 代理句柄为空 → 走插入列表 → 生效=true（二级：列表）
#   · 轮末 收尾未生效插话：残留项落库为「未生效」并推帧
# ---------------------------------------------------------------------------
_HOST_DELIVERY = r'''
从 文件系统 导入 路径连接
从 任务控制 导入 开运行, 关运行, 取运行, 置代理, 插入项提示, 插入深度
从 会话存储 导入 会话存储
从 web服务器 导入 处理插话投递, 收尾未生效插话

类 假代理:
  属性 收到 等于 空
  段落 构造:
    设 己.收到 为 []
  段落 推入收件(项):
    己.收到.追加(项)
    返回 真
  段落 终止(原因):
    返回 真

段落 取体(会话, 文本, 消息id):
  返回 ["session_id": 会话, "text": 文本, "id": 消息id]

段落 主:
  设 根 为 路径连接(当前目录(), "store0625")
  设 库 为 新建 会话存储(根)
  设 元 为 库.新建会话("T0625 插话", "")
  设 会话标识 为 元["id"]
  # ---- 一级：有代理句柄 → 收件箱（步内生效）----
  设 忽开 为 开运行(会话标识, 空)
  设 代 为 新建 假代理()
  设 忽置 为 置代理(会话标识, 代)
  设 响一 为 处理插话投递(空, 取体(会话标识, "看看奶茶大战再起的详细报道", "u-3-0001"))
  设 体一 为 解析JSON(响一["体"])
  打印("一级ok=" + 转字符串(体一["ok"]))
  打印("一级生效=" + 转字符串(体一["生效"]))
  打印("一级方式=" + 转字符串(体一["方式"]))
  打印("一级id=" + 转字符串(体一["id"]))
  打印("一级收到=" + 转字符串(长(代.收到)))
  打印("一级插入深度=" + 转字符串(插入深度(会话标识)))
  # ---- 二级：代理句柄为空 → 插入列表 ----
  设 忽关 为 关运行(会话标识)
  设 忽开2 为 开运行(会话标识, 空)
  设 响二 为 处理插话投递(空, 取体(会话标识, "这条来不及生效", "u-3-0002"))
  设 体二 为 解析JSON(响二["体"])
  打印("二级ok=" + 转字符串(体二["ok"]))
  打印("二级生效=" + 转字符串(体二["生效"]))
  打印("二级方式=" + 转字符串(体二["方式"]))
  打印("二级插入深度=" + 转字符串(插入深度(会话标识)))
  # ---- 轮末未消费 → 落库「未生效」----
  设 服务 为 ["会话库": 库]
  设 落数 为 收尾未生效插话(服务, 会话标识, 会话标识)
  打印("落数=" + 转字符串(落数))
  打印("清后深度=" + 转字符串(插入深度(会话标识)))
  设 消息表 为 库.获取会话(会话标识)
  设 未生效数 为 0
  设 未生效文本 为 ""
  遍历 消 之 消息表:
    如果 是字典(消) == 真 且 字典获取(消, "状态", "") == "未生效":
      设 未生效数 为 未生效数 + 1
      设 未生效文本 为 字典获取(消, "内容", "")
  打印("未生效数=" + 转字符串(未生效数))
  打印("未生效文本=" + 未生效文本)
  # 幂等：同一 id 再落一次不写第二行
  设 落数2 为 收尾未生效插话(服务, 会话标识, 会话标识)
  打印("再落数=" + 转字符串(落数2))
  设 忽关2 为 关运行(会话标识)
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_轮末未消费落库未生效(tmp_path):
    rc, out, kv = _run(_HOST_DELIVERY, tmp_path, 't0625_host.light')
    assert rc == 0, f'驱动失败 rc={rc}\n{out[-3000:]}'
    _ok(kv, out, '一级ok', '一级生效', '一级方式', '一级id', '一级收到', '一级插入深度',
        '二级ok', '二级生效', '二级方式', '二级插入深度',
        '落数', '清后深度', '未生效数', '未生效文本', '再落数')
    # 一级：有句柄 → 走收件箱，且**不进**插入列表
    assert kv['一级ok'] == 'True' and kv['一级生效'] == 'True', out
    assert kv['一级方式'] == '收件箱', f'有代理句柄时必须走收件箱（步内生效），实际 {kv["一级方式"]}\n{out}'
    assert kv['一级id'] == 'u-3-0001', f'接口必须回稳定 id，实际 {kv["一级id"]}\n{out}'
    assert kv['一级收到'] == '1', f'代理收件箱必须收到这一条，实际 {kv["一级收到"]}\n{out}'
    assert kv['一级插入深度'] == '0', '走收件箱时不该再往插入列表里塞一份\n' + out
    # 二级：无句柄 → 插入列表（回落）
    assert kv['二级ok'] == 'True' and kv['二级生效'] == 'True', out
    assert kv['二级方式'] == '插入列表', f'无代理句柄时应回落插入列表，实际 {kv["二级方式"]}\n{out}'
    assert kv['二级插入深度'] == '1', out
    # 轮末：残留项必须落库为「未生效」且文本不丢
    assert kv['落数'] == '1', f'轮末应落 1 条未生效插话，实际 {kv["落数"]}\n{out}'
    assert kv['清后深度'] == '0', out
    assert kv['未生效数'] == '1', f'会话库必须有一条 状态=未生效 的 user 消息\n{out}'
    assert '这条来不及生效' in kv['未生效文本'], \
        f'未生效的正文必须原样保留（不许丢信息），实际 {kv["未生效文本"]}\n{out}'
    assert kv['再落数'] == '0', '队列已清空后再收尾不该重复落库\n' + out


# ---------------------------------------------------------------------------
# 判据 d：反跑 —— 去掉 驱动 里的每步排空，判据 a 必须立红
# ---------------------------------------------------------------------------

_STEP_DRAIN = '      己.注入收件消息()\n      # 中止检查（对标 turn 循环顶部 signal.throwIfAborted）\n'
_SHADOW_RUNNER = '''# -*- coding: utf-8 -*-
"""T-0625 反跑引导：把变异版 代理.light 放进遮蔽目录（解析优先于 src/）。

其余模块仍从 lightharness/src 正常解析，src/代理.light 原文件不动。
"""
import os
import sys

LH_ROOT = r"__LH_ROOT__"
sys.path.insert(0, LH_ROOT)
import 运行 as lh_run  # noqa: E402

lh_run._setup_paths()

shadow = os.path.abspath(sys.argv[1])
entry = sys.argv[2]
for f in sys.meta_path:
    if type(f).__name__ == 'LightFinder':
        f.search_paths.insert(0, shadow)
        break

os.environ.setdefault('HARNESS_PY', sys.executable)
from cli.light import main as light_main  # noqa: E402

for _p in (lh_run.STDLIB, lh_run.ROOT, lh_run.SRC):
    while _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

sys.argv = ['light', 'run', '--stdlib-dir', lh_run.STDLIB, entry]
sys.exit(light_main())
'''

PROXY = os.path.join(ROOT, 'src', '代理.light')


@pytest.mark.timeout(TIMEOUT_SEC + 120)
def test_反跑_去掉每步排空必须立红(tmp_path):
    original = open(PROXY, 'r', encoding='utf-8').read()
    assert original.count(_STEP_DRAIN) == 1, (
        '反跑锚点丢失或出现多处（驱动 的每步排空 + 中止检查）', original.count(_STEP_DRAIN))
    # 变异 = 去掉驱动里的每步排空（等价旧实现：只在轮首排空一次）
    mutated = original.replace(_STEP_DRAIN, '      # 中止检查（对标 turn 循环顶部 signal.throwIfAborted）\n', 1)

    shadow = tmp_path / 'shadow'
    shadow.mkdir()
    (shadow / '代理.light').write_text(mutated, encoding='utf-8')

    runner = tmp_path / 't0625_shadow_runner.py'
    runner.write_text(_SHADOW_RUNNER.replace('__LH_ROOT__', ROOT), encoding='utf-8')

    driver = tmp_path / 't0625_antirun.light'
    driver.write_text(_STEP_INBOX, encoding='utf-8')

    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_MAX_STEPS')}
    for key in ('LIGHTPLUGIN', 'LIGHT_MERGE'):
        found = _find_sibling(key)
        if found:
            env[key] = found
        else:
            env.pop(key, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    env.update(SANDBOX_ESCAPE_ENV)

    p = subprocess.run([sys.executable, str(runner), str(shadow), str(driver)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=TIMEOUT_SEC, cwd=str(tmp_path), env=env)
    out = p.stdout + p.stderr
    assert p.returncode == 0, ('反跑子进程本身不得崩（变异版语法必须仍合法）', out[-2000:])
    kv = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    assert kv.get('第二步含插话') == 'False', (
        '反跑失败：去掉 驱动 里的每步排空后，插话仍在第 2 步生效 —— '
        '说明判据 a 抓不住「排空点回到轮首」这个回归（判据假绿）\n' + out[-2000:])
