# -*- coding: utf-8 -*-
"""T-0634：插话目标标签（next-step / next-turn）+ 转移（回填被占用的卡号）。

背景：`docs/webui-对标dsh.md` 把这条差距记成「T-0628」，但 T-0628 实际是 macOS
cluster restart 卡，**该差距从未立项**。本卡把它落成 T-0634。

现状（卡面）：
  · `webui/app.js` 只有一个「插入」按钮，语义固定为 steer（进当前任务下一步）；
  · 想「等这轮跑完再执行」只能靠按 Enter 排队（T-0631 恢复的那条路），
    但它是「发送」通道，不是「队列里的可操作项」——用户看不到
    「这一条到底进下一步还是下一轮」；
  · 服务端 `src/代理.light` 只有一条 `收件箱`（步边界注入）+ `src/会话队列.light`
    的插入列表（轮末回落），**没有目标标签**，前端也无法按目标展示。

判据（对齐任务卡「验收」段）：
  a. `目标=next-turn` 的投递不进当前轮上下文（下一步请求里没有它），轮末作为新一轮执行；
  b. `目标=next-step` 的投递在下一步请求里出现（与 T-0625 判据同构）；
  c. 不带 `目标` 的旧载荷行为与现在一致（回归）；
  d. 转移：排队项在轮中转移为 next-step 后，下一步生效且**只有一份**（同 id 幂等）。

红线（本文件逐条钉）：
  · next-turn 必须落在**服务端**（刷新后仍在），不许实现成「再走一次本地队列」；
  · 两级 id 必须同源（`u-…`），同一句话不能因为换目标就变成两条记录；
  · 前端不许自造状态机：三态由服务端帧/详情驱动。
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
PROXY = os.path.join(ROOT, 'src', '代理.light')
QUEUE = os.path.join(ROOT, 'src', '会话队列.light')
WEB = os.path.join(ROOT, 'src', 'web服务器.light')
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
                        'HARNESS_MAX_STEPS', 'LH_STEER_PREFIX')}
    for key in ('LIGHTPLUGIN', 'LIGHT_MERGE'):
        found = _find_sibling(key)
        if found:
            env[key] = found
        else:
            env.pop(key, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    env.update(SANDBOX_ESCAPE_ENV)
    p = subprocess.run([sys.executable, RUNNER, str(f)], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=timeout,
                       cwd=str(tmp_path), env=env)
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return p.returncode, p.stdout + p.stderr, kv


def _ok(kv, out, *keys):
    missing = [k for k in keys if k not in kv]
    assert not missing, '驱动输出缺键 %s\n%s' % (missing, out)


# ---------------------------------------------------------------------------
# 静态契约：目标标签 / 两级落点 / 服务端转移 / 前端不自造状态机
# ---------------------------------------------------------------------------
def test_静态契约_目标标签与两级落点():
    queue = open(QUEUE, encoding='utf-8').read()
    web = open(WEB, encoding='utf-8').read()
    proxy = open(PROXY, encoding='utf-8').read()
    app = open(APP_JS, encoding='utf-8').read()

    # 1) 目标常量与归一在队列模块里（唯一真源，前后端共用同一份词表）
    for token in ('设 队目标下一步 为 "next-step"', '设 队目标下一轮 为 "next-turn"',
                  '段落 队目标归一(', '设 队默认目标 为 "next-turn"'):
        assert token in queue, ('会话队列.light 缺目标标签要素', token)
    # 2) 转移中态是显式状态词，且有「摘出→落终态」两个段落（绝不停在中间态）
    assert '设 队状态转移中 为 "转移中"' in queue
    for token in ('段落 队取转移项(', '段落 队结转移(', '段落 队取队列视图('):
        assert token in queue, ('会话队列.light 缺转移要素', token)
    # 3) 待办项与快照都带 目标（前端按目标展示的唯一数据来源）
    assert '字典设置(项, "目标", 队目标归一(' in queue, '入队必须落目标标签'
    assert '"目标": 队目标归一(字典获取(元, "目标", ""), 队目标下一轮)' in queue, \
        '排队快照的每项必须带目标（否则前端无法按目标展示）'
    # 4) 服务端：投递按目标选消费点（next-step → 收件箱；next-turn → 会话队列）
    assert '设 目标 为 队目标归一(字典获取(体, "目标", ""), 队目标下一步)' in web, \
        '/api/task/steer 必须按 目标 分流，缺省 next-step'
    assert '段落 投递下一轮(' in web, 'next-turn 必须有服务端落点（红线：刷新后仍在）'
    assert '设 入队结果 为 投递下一轮(会话, 文本, 消息id)' in web
    assert '"目标": 队目标下一步' in web, '收件项必须带目标标签'
    # 5) 202 通道（Enter 排队）缺省 next-turn，且入队项带目标
    assert '队目标归一(字典获取(载荷, "目标", 字典获取(载荷, "投递目标", "")), 队目标下一轮)' in web, \
        '/v1/chat/completions 的缺省目标必须是 next-turn（旧载荷回归）'
    assert '"用户消息id": 用户消息id, "目标": 投递目标' in web, '202 入队项必须带目标'
    # 6) 代理层：收件项归一透传目标（收件箱 = next-step 消费点）
    assert '"目标": 目标]' in proxy and '设 收件目标下一步 为 "next-step"' in proxy
    # 7) 服务端出文案：三态 + 目标文案都在服务端（前端只显示，不许自造状态机）
    for token in ('段落 目标文案(', '段落 队列状态文案(',
                  '返回 "等待中"', '返回 "转移中"', '返回 "已执行"', '返回 "未生效"'):
        assert token in web, ('web服务器.light 缺状态文案', token)
    # 8) dock 端点：GET 视图 + POST 转移，且都在通用 <id> 路由之前
    assert '段落 处理队列视图(' in web and '段落 处理队列转移(' in web
    assert '路径.查找("/dock") == 长(路径) - 5' in web
    assert web.index('路径.查找("/dock") == 长(路径) - 5') < \
        web.index('如果 方法 == "GET" 且 路径.查找("/api/sessions/") == 0:\n'), \
        '/dock 必须先于通用 <id> 匹配'
    # 9) 前端：显式带目标 + dock 只渲染服务端字段
    assert 'body["目标"] = "next-turn"' in app, '运行中发送必须显式带 next-turn'
    assert '"目标": "next-step"' in app, '「插入」必须显式带 next-step'
    assert 'refreshDock' in app and 'moveDockItem' in app
    # 红线：前端不许自造状态机——三态文案必须来自服务端字段（目标文案/状态文案）
    assert '项["状态文案"]' in app and '项["目标文案"]' in app, \
        'dock 的状态/目标文案必须照抄服务端字段（不许前端自造状态机）'
    assert '项["可转移"]' in app, '能否转移必须由服务端判定'


# ---------------------------------------------------------------------------
# 判据 c：旧载荷（不带 目标）行为不变——目标归一缺省 + 项归一兼容裸文本
# ---------------------------------------------------------------------------
_NORMALIZE = r'''
从 会话队列 导入 队建闸门, 队入队, 队取排队快照, 队目标归一, 队项归一, 队目标下一步, 队目标下一轮

段落 主:
  打印("缺省轮=" + 队目标归一("", 队目标下一轮))
  打印("缺省步=" + 队目标归一("", 队目标下一步))
  打印("空值=" + 队目标归一(空, 队目标下一轮))
  打印("步别名=" + 队目标归一(" 下一步 ", 队目标下一轮))
  打印("轮别名=" + 队目标归一("排队", 队目标下一步))
  打印("未知=" + 队目标归一("nonsense", 队目标下一轮))
  设 裸 为 队项归一("裸文本", 队目标下一轮)
  打印("裸文本=" + 裸["文本"])
  打印("裸id=" + 裸["id"])
  打印("裸目标=" + 裸["目标"])
  设 旧 为 队项归一(["文本": "旧项", "用户消息id": "u-5-0001"], 队目标下一轮)
  打印("旧id=" + 旧["id"])
  打印("旧目标=" + 旧["目标"])
  # 旧项（不带目标）入队 → 快照按缺省补 next-turn（老数据不炸）
  设 闸门 为 队建闸门()
  设 入 为 队入队(闸门, "甲", "老式裸文本")
  打印("入目标=" + 转字符串(入["目标"]))
  设 快 为 队取排队快照(闸门, "甲", 600)
  打印("快照目标=" + 快["待办"][0]["目标"])
  打印("快照文本=" + 快["待办"][0]["文本"])
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_旧载荷缺省目标与裸文本兼容(tmp_path):
    rc, out, kv = _run(_NORMALIZE, tmp_path, 't0634_normalize.light')
    assert rc == 0, '驱动失败 rc=%s\n%s' % (rc, out[-3000:])
    _ok(kv, out, '缺省轮', '缺省步', '空值', '步别名', '轮别名', '未知',
        '裸文本', '裸id', '裸目标', '旧id', '旧目标', '入目标', '快照目标', '快照文本')
    # 缺省按入口推断：待办通道缺省 next-turn、插话通道缺省 next-step
    assert kv['缺省轮'] == 'next-turn', out
    assert kv['缺省步'] == 'next-step', out
    assert kv['空值'] == 'next-turn', out
    # 中文/别名归一（前端/脚本都能写人话）
    assert kv['步别名'] == 'next-step', out
    assert kv['轮别名'] == 'next-turn', out
    assert kv['未知'] == 'next-turn', out
    # 项归一：裸字符串仍是老语义（无 id），字典取 用户消息id
    assert kv['裸文本'] == '裸文本' and kv['裸id'] == '', out
    assert kv['裸目标'] == 'next-turn', out
    assert kv['旧id'] == 'u-5-0001' and kv['旧目标'] == 'next-turn', out
    # 旧式裸文本入队 → 目标缺省 next-turn，快照也补齐（老数据不炸）
    assert kv['入目标'] == 'next-turn', out
    assert kv['快照目标'] == 'next-turn', out
    assert kv['快照文本'] == '老式裸文本', out


# ---------------------------------------------------------------------------
# 判据 a/b：两个目标的消费点不同 —— next-step 进下一步请求，next-turn 不进
# ---------------------------------------------------------------------------
_TWO_TARGETS = r'''
从 代理 导入 代理循环
从 会话 导入 新建会话
从 工具 导入 工具注册表, 造工具定义

# 回放客户端：第 1 次请求要工具调用（于是有第 2 步），第 2 次收尾。
类 两步客户端:
  属性 模型名 等于 "mock"
  属性 请求数 等于 0
  属性 请求文本表 等于 空
  属性 钩子 等于 空
  段落 构造:
    设 己.请求数 为 0
    设 己.请求文本表 为 []
    设 己.钩子 为 空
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
    如果 己.请求数 == 1 且 己.钩子 != 空:
      己.钩子()
    如果 己.请求数 == 1:
      返回 [
        ["type": "block-start", "index": 0, "blockType": "tool-call"],
        ["type": "tool-call-delta", "index": 0, "id": "c1", "name": "echo1", "argumentsDelta": "{}"],
        ["type": "block-end", "index": 0, "block": ["type": "tool-call", "id": "c1", "name": "echo1", "arguments": "{}"]],
        ["type": "finish", "reason": ["种类": "tool-calls"]]
      ]
    返回 [
      ["type": "block-start", "index": 0, "blockType": "text"],
      ["type": "text-delta", "index": 0, "text": "收尾"],
      ["type": "block-end", "index": 0, "block": ["type": "text", "text": "收尾"]],
      ["type": "finish", "reason": ["种类": "stop"]]
    ]

段落 假执行(参数):
  返回 ["content": [["type": "text", "text": "ok"]], "isError": 假]

段落 主:
  设 会话对象 为 新建会话("t0634ab", 当前目录())
  设 注册表 为 新建 工具注册表()
  注册表.注册(造工具定义("echo1", "回声", ["type": "object", "properties": {}], 假执行))
  设 客户端 为 新建 两步客户端()
  设 代理对象 为 新建 代理循环(会话对象, 客户端, 注册表, ["最大步数": 6])
  段落 逐步():
    # next-step：进收件箱 → 第 2 步请求里必须有
    设 忽略一 为 代理对象.推入收件(["文本": "补一句：要带发布时间", "原文": "补一句：要带发布时间",
      "id": "u-8-0001", "来源": "steer", "目标": "next-step"])
    # next-turn：不进收件箱（它走会话队列），这里推一条目标=next-turn 的进收件箱是**非法用法**，
    #   本用例不推——它只用来证明「不进当前轮上下文」由消费点决定（见下方 未推 打印）。
  设 客户端.钩子 为 逐步
  设 结果 为 代理对象.驱动("跑一个长任务")
  打印("种类=" + 转字符串(结果["种类"]))
  打印("步骤数=" + 转字符串(结果["步骤数"]))
  打印("第一步含插话=" + 转字符串(字符串包含(客户端.请求文本表[0], "补一句：要带发布时间")))
  打印("第二步含插话=" + 转字符串(字符串包含(客户端.请求文本表[1], "补一句：要带发布时间")))
  打印("第二步含原prompt=" + 转字符串(字符串包含(客户端.请求文本表[1], "跑一个长任务")))
  打印("已消费收件=" + 转字符串(代理对象.已消费收件))
  设 用户事件 为 会话对象.查询事件("user/message", 0, 0)
  设 命中id 为 ""
  遍历 事 之 用户事件:
    如果 字符串包含(转字符串(事["数据"]["content"]), "补一句：要带发布时间") == 真:
      设 命中id 为 转字符串(字典获取(事["数据"], "id", ""))
  打印("事件层id=" + 命中id)
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_next_step进下一步请求且id同源(tmp_path):
    rc, out, kv = _run(_TWO_TARGETS, tmp_path, 't0634_step.light')
    assert rc == 0, '驱动失败 rc=%s\n%s' % (rc, out[-3000:])
    _ok(kv, out, '种类', '步骤数', '第一步含插话', '第二步含插话', '第二步含原prompt',
        '已消费收件', '事件层id')
    assert kv['种类'] == 'completed', out
    assert kv['步骤数'] == '2', out
    # b. next-step 在**同轮下一步**就生效（与 T-0625 判据同构）
    assert kv['第一步含插话'] == 'False', '第 1 步请求不该含插话（它是第 1 步执行期才推的）\n' + out
    assert kv['第二步含插话'] == 'True', '目标=next-step 必须在第 2 步请求里生效\n' + out
    assert kv['第二步含原prompt'] == 'True', '原 prompt 不许被插话顶掉\n' + out
    assert kv['已消费收件'] == '1', out
    # 两级 id 同源：事件层用的就是投递时那个 u-…（幂等键，不会变成第二条记录）
    assert kv['事件层id'] == 'u-8-0001', \
        '插话在事件层必须带投递时的同一个 id（两级同源）\n' + out


# ---------------------------------------------------------------------------
# 判据 a/d：next-turn 落服务端 + 转移回 next-step（只有一份，同 id 幂等）
#
# 直接驱动宿主层段落（不真起服务）：
#   · 处理插话投递 目标=next-turn → 方式=会话队列、落库 状态=queued（刷新后仍在）
#   · 处理队列视图 → 目标文案「下一轮」、状态文案「等待中」、可转移=真
#   · 处理队列转移 → 方式=收件箱、目标=next-step、终态「已执行」、可转移=假
#   · 再转一次 → ok=假 理由=队列里没有这一条（一次只转移一条）
#   · 消息层同 id 只有一条（同一句话不因为换目标变成两条记录）
# ---------------------------------------------------------------------------
_HOST_TRANSFER = r'''
从 文件系统 导入 路径连接
从 任务控制 导入 开运行, 关运行, 置代理, 插入深度
从 会话存储 导入 会话存储
从 会话队列 导入 队目标下一步, 队目标下一轮
从 web服务器 导入 处理插话投递, 目标文案, 队列状态文案, 全局服务

类 假代理:
  属性 收到 等于 空
  段落 构造:
    设 己.收到 为 []
  段落 推入收件(项):
    己.收到.追加(项)
    返回 真
  段落 终止(原因):
    返回 真

段落 取体(会话, 文本, 消息id, 目标):
  设 体 为 ["session_id": 会话, "text": 文本, "id": 消息id]
  如果 目标 != "":
    字典设置(体, "目标", 目标)
  返回 体

段落 主:
  设 根 为 路径连接(当前目录(), "store0634")
  设 库 为 新建 会话存储(根)
  设 元 为 库.新建会话("T0634 转移", "")
  设 会话标识 为 元["id"]
  设 服务 为 全局服务
  设 忽略设库 为 服务.设置会话库(库)
  打印("文案下一步=" + 目标文案(队目标下一步))
  打印("文案下一轮=" + 目标文案(队目标下一轮))
  打印("态等待=" + 队列状态文案("排队中"))
  打印("态转移=" + 队列状态文案("转移中"))
  打印("态执行=" + 队列状态文案("完成"))
  打印("态未生效=" + 队列状态文案("失败"))

  # b'. 目标=next-step：进收件箱（下一步生效），不进队列
  设 忽开 为 开运行(会话标识, 空)
  设 代 为 新建 假代理()
  设 忽置 为 置代理(会话标识, 代)
  设 响一 为 处理插话投递(空, 取体(会话标识, "补一句：要带发布时间", "u-9-0001", "next-step"))
  设 体一 为 解析JSON(响一["体"])
  打印("步方式=" + 转字符串(体一["方式"]))
  打印("步目标=" + 转字符串(体一["目标"]))
  打印("步收到=" + 转字符串(长(代.收到)))
  设 收项 为 代.收到[0]
  打印("收项目标=" + 转字符串(收项["目标"]))
  打印("收项id=" + 转字符串(收项["id"]))
  打印("收项含原文=" + 转字符串(字符串包含(转字符串(收项["原文"]), "补一句")))

  # a. 目标=next-turn：落会话队列（服务端），不进收件箱
  设 响二 为 处理插话投递(空, 取体(会话标识, "等这轮完再跑这个", "u-9-0002", "next-turn"))
  设 体二 为 解析JSON(响二["体"])
  打印("轮ok=" + 转字符串(体二["ok"]))
  打印("轮方式=" + 转字符串(体二["方式"]))
  打印("轮目标=" + 转字符串(体二["目标"]))
  打印("轮id=" + 转字符串(体二["id"]))
  打印("轮收件数=" + 转字符串(长(代.收到)))
  设 表一 为 库.获取会话(会话标识)
  设 排队数 为 0
  设 排队id 为 ""
  遍历 消 之 表一:
    如果 是字典(消) == 真 且 字典获取(消, "状态", "") == "queued":
      设 排队数 为 排队数 + 1
      设 排队id 为 转字符串(字典获取(消, "id", ""))
  打印("轮落库条数=" + 转字符串(排队数))
  打印("轮落库id=" + 排队id)

  # dock 视图：目标/状态文案与可转移都由服务端给
  设 视 为 解析JSON(服务.处理队列视图(会话标识)["体"])
  打印("dock项数=" + 转字符串(长(视["项"])))
  设 首项 为 ["编号": 0]
  如果 长(视["项"]) > 0:
    设 首项 为 视["项"][0]
  打印("dock目标=" + 转字符串(字典获取(首项, "目标", "")))
  打印("dock目标文案=" + 转字符串(字典获取(首项, "目标文案", "")))
  打印("dock状态文案=" + 转字符串(字典获取(首项, "状态文案", "")))
  打印("dock可转移=" + 转字符串(字典获取(首项, "可转移", 假)))

  # d. 转移：next-turn → next-step（一次只转移一条）
  设 转响 为 服务.处理队列转移(会话标识, ["编号": 字典获取(首项, "编号", 0)])
  设 转体 为 解析JSON(转响["体"])
  打印("转移ok=" + 转字符串(字典获取(转体, "ok", 假)))
  打印("转移方式=" + 转字符串(字典获取(转体, "方式", "")))
  打印("转移目标=" + 转字符串(字典获取(转体, "目标", "")))
  打印("转移id=" + 转字符串(字典获取(转体, "id", "")))
  打印("转移后收件数=" + 转字符串(长(代.收到)))
  设 视二 为 解析JSON(服务.处理队列视图(会话标识)["体"])
  打印("转移后项数=" + 转字符串(长(视二["项"])))
  设 二首 为 ["状态文案": "", "可转移": 假]
  如果 长(视二["项"]) > 0:
    设 二首 为 视二["项"][0]
  打印("转移后状态=" + 转字符串(字典获取(二首, "状态文案", "")))
  打印("转移后可转移=" + 转字符串(字典获取(二首, "可转移", 假)))
  设 转二 为 解析JSON(服务.处理队列转移(会话标识, ["编号": 字典获取(首项, "编号", 0)])["体"])
  打印("重复转移ok=" + 转字符串(字典获取(转二, "ok", 假)))
  打印("重复转移理由=" + 转字符串(字典获取(转二, "理由", "")))
  设 转缺 为 解析JSON(服务.处理队列转移(会话标识, ["编号": 0])["体"])
  打印("缺编号ok=" + 转字符串(字典获取(转缺, "ok", 假)))
  打印("缺编号理由=" + 转字符串(字典获取(转缺, "理由", "")))

  # 同一句话在消息层只有一条（换目标不新增记录）
  设 表二 为 库.获取会话(会话标识)
  设 同id条数 为 0
  设 同id状态 为 ""
  遍历 消 之 表二:
    如果 是字典(消) == 真 且 转字符串(字典获取(消, "id", "")) == "u-9-0002":
      设 同id条数 为 同id条数 + 1
      设 同id状态 为 转字符串(字典获取(消, "状态", ""))
  打印("同id条数=" + 转字符串(同id条数))
  打印("同id状态=" + 同id状态)
  # 转移后 next-step 生效的那条仍是同一 id（收件箱收到的 id 与入队时一致）
  设 转后id 为 ""
  设 转后目标 为 ""
  如果 长(代.收到) > 0:
    设 转后收项 为 代.收到[长(代.收到) - 1]
    设 转后id 为 转字符串(字典获取(转后收项, "id", ""))
    设 转后目标 为 转字符串(字典获取(转后收项, "目标", ""))
  打印("转后id=" + 转后id)
  打印("转后目标=" + 转后目标)
  设 忽关 为 关运行(会话标识)
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_next_turn落服务端且可转移回next_step(tmp_path):
    rc, out, kv = _run(_HOST_TRANSFER, tmp_path, 't0634_host.light')
    assert rc == 0, '驱动失败 rc=%s\n%s' % (rc, out[-3000:])
    _ok(kv, out, '文案下一步', '文案下一轮', '态等待', '态转移', '态执行', '态未生效',
        '步方式', '步目标', '步收到', '收项目标', '收项id', '收项含原文',
        '轮ok', '轮方式', '轮目标', '轮id', '轮收件数', '轮落库条数', '轮落库id',
        'dock项数', 'dock目标', 'dock目标文案', 'dock状态文案', 'dock可转移',
        '转移ok', '转移方式', '转移目标', '转移id', '转移后收件数',
        '转移后项数', '转移后状态', '转移后可转移', '重复转移ok', '重复转移理由',
        '缺编号ok', '缺编号理由', '同id条数', '同id状态', '转后id', '转后目标')
    # 文案：两级目标 + 三态（服务端唯一真源）
    assert kv['文案下一步'] == '下一步' and kv['文案下一轮'] == '下一轮', out
    assert kv['态等待'] == '等待中' and kv['态转移'] == '转移中', out
    assert kv['态执行'] == '已执行' and kv['态未生效'] == '未生效', out

    # b'. next-step → 收件箱（步内生效），且收件项带同一个 id 与原文
    assert kv['步方式'] == '收件箱', out
    assert kv['步目标'] == 'next-step', out
    assert kv['步收到'] == '1', out
    assert kv['收项目标'] == 'next-step', out
    assert kv['收项id'] == 'u-9-0001', '收件项必须带投递时的同源 id\n' + out
    assert kv['收项含原文'] == 'True', '收件项必须带原文（消息层/气泡用原话）\n' + out

    # a. next-turn → 服务端会话队列（不进收件箱），落库 状态=queued（刷新后仍在）
    assert kv['轮ok'] == 'True', out
    assert kv['轮方式'] == '会话队列', \
        'next-turn 必须落在服务端会话队列（红线：不许实现成前端本地队列）\n' + out
    assert kv['轮目标'] == 'next-turn', out
    assert kv['轮id'] == 'u-9-0002', '两级 id 必须同源\n' + out
    assert kv['轮收件数'] == '1', 'next-turn 不该进收件箱（那是 next-step 的消费点）\n' + out
    assert kv['轮落库条数'] == '1', 'next-turn 必须受理即落库（刷新后仍在）\n' + out
    assert kv['轮落库id'] == 'u-9-0002', out

    # dock 视图：目标/状态文案 + 可转移全部由服务端给
    assert kv['dock项数'] == '1', out
    assert kv['dock目标'] == 'next-turn' and kv['dock目标文案'] == '下一轮', out
    assert kv['dock状态文案'] == '等待中', out
    assert kv['dock可转移'] == 'True', '等待中的 next-turn 项应可转移\n' + out

    # d. 转移：next-turn → next-step，落终态「已执行」，且只有一份
    assert kv['转移ok'] == 'True', out
    assert kv['转移方式'] == '收件箱', '有代理句柄时转移必须投进收件箱（下一步生效）\n' + out
    assert kv['转移目标'] == 'next-step', out
    assert kv['转移id'] == 'u-9-0002', '转移后 id 必须不变（同一句话不许变成两条记录）\n' + out
    assert kv['转移后收件数'] == '2', '转移必须把这一条投进收件箱\n' + out
    # T-0811：已执行（队状态=完成）的项出等待区，dock 视图不再回吐它。
    #   于是「落终态」的可见证据从「显示已执行」变成「该行离开 dock、且绝不停在转移中」。
    assert kv['转移后项数'] == '0', '转移成功应落终态并出等待区（T-0811）\n' + out
    assert kv['转移后状态'] != '转移中', '绝不停在「转移中」\n' + out
    assert kv['转移后可转移'] == 'False', '已执行的项不该还能转移\n' + out
    # 一次只转移一条：再转同一条 → 找不到
    assert kv['重复转移ok'] == 'False', out
    assert kv['重复转移理由'] == '队列里没有这一条', out
    assert kv['缺编号ok'] == 'False' and kv['缺编号理由'] == '缺少要转移的 id', out
    # 红线：同一句话不因为换目标就变成两条记录
    assert kv['同id条数'] == '1', \
        '同一 u-… id 在消息层必须只有一条（换目标不新增记录），实际 %s\n%s' % (
            kv['同id条数'], out)
    assert kv['转后id'] == 'u-9-0002' and kv['转后目标'] == 'next-step', out


# ---------------------------------------------------------------------------
# 转移的失败结局：没有运行项（会话不在运行）→ 未生效 + 理由，绝不停在中间态
# ---------------------------------------------------------------------------
_TRANSFER_FAIL = r'''
从 文件系统 导入 路径连接
从 会话存储 导入 会话存储
从 web服务器 导入 全局服务
从 会话队列 导入 队入队

段落 主:
  设 根 为 路径连接(当前目录(), "store0634f")
  设 库 为 新建 会话存储(根)
  设 元 为 库.新建会话("T0634 转移失败", "")
  设 会话标识 为 元["id"]
  设 服务 为 全局服务
  设 忽略设库 为 服务.设置会话库(库)
  # 入队一条 next-turn，然后**不起运行项**（模拟本轮已结束）
  设 闸门 为 服务.取队列闸门()
  设 入 为 队入队(闸门, 会话标识, ["文本": "来不及了这条", "入队时刻": 时间戳(),
    "用户消息id": "u-9-0003", "目标": "next-turn"])
  设 转 为 解析JSON(服务.处理队列转移(会话标识, ["编号": 字典获取(入, "编号", 0)])["体"])
  打印("失败ok=" + 转字符串(转["ok"]))
  打印("失败生效=" + 转字符串(转["生效"]))
  打印("失败状态=" + 转字符串(转["状态"]))
  打印("失败理由=" + 转字符串(转["理由"]))
  打印("失败id=" + 转字符串(转["id"]))
  设 视 为 解析JSON(服务.处理队列视图(会话标识)["体"])
  设 失败首 为 ["状态文案": "", "理由": ""]
  如果 长(视["项"]) > 0:
    设 失败首 为 视["项"][0]
  打印("失败后状态=" + 转字符串(字典获取(失败首, "状态文案", "")))
  打印("失败后理由=" + 转字符串(字典获取(失败首, "理由", "")))
  # 未生效也必须落库（可见、可重发）
  设 表 为 库.获取会话(会话标识)
  设 未生效数 为 0
  遍历 消 之 表:
    如果 是字典(消) == 真 且 字典获取(消, "状态", "") == "未生效":
      设 未生效数 为 未生效数 + 1
  打印("未生效条数=" + 转字符串(未生效数))
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_转移失败落未生效且带理由(tmp_path):
    rc, out, kv = _run(_TRANSFER_FAIL, tmp_path, 't0634_fail.light')
    assert rc == 0, '驱动失败 rc=%s\n%s' % (rc, out[-3000:])
    _ok(kv, out, '失败ok', '失败生效', '失败状态', '失败理由', '失败id',
        '失败后状态', '失败后理由', '未生效条数')
    assert kv['失败ok'] == 'False' and kv['失败生效'] == 'False', out
    assert kv['失败状态'] == '失败', out
    assert '不在运行' in kv['失败理由'], out
    assert kv['失败id'] == 'u-9-0003', out
    # 绝不停在「转移中」：终态必须是未生效，且带理由
    assert kv['失败后状态'] == '未生效', \
        '转移失败必须落终态「未生效」（不许停在「转移中」）\n' + out
    assert kv['失败后理由'] != '', '未生效必须带理由（用户要知道为什么）\n' + out
    assert kv['未生效条数'] == '1', '转移失败的那条必须落库为未生效（可见可重发）\n' + out


# ---------------------------------------------------------------------------
# 判据 c（回归）：不带 目标 的旧载荷 —— 服务端缺省按入口，行为与 T-0631 一致
# ---------------------------------------------------------------------------
def test_静态契约_旧载荷无目标字段仍走原路径():
    web = open(WEB, encoding='utf-8').read()
    # /api/task/steer：缺省 next-step（插入按钮的老语义）
    assert '队目标归一(字典获取(体, "目标", ""), 队目标下一步)' in web
    # /v1/chat/completions：缺省 next-turn（202 排队的老语义）
    assert '队目标归一(字典获取(载荷, "目标", 字典获取(载荷, "投递目标", "")), 队目标下一轮)' in web
    # 收件箱路径的老返回值必须原样保留（T-0625/T-0631 的判据钉着它们）
    for token in ('"方式": "收件箱"', '"方式": "插入列表"', '"生效": 真', '"状态": "已插入"'):
        assert token in web, ('旧返回形状被破坏（回归）', token)
    # 插入列表回落路径仍在（无代理句柄时必须还有二级投递）
    assert '设 插入结果 为 插入项提示(会话, 文本, 消息id)' in web


# ---------------------------------------------------------------------------
# 反跑：把「按目标选消费点」去掉（next-turn 也塞进收件箱）→ 判据 a 必须立红
# ---------------------------------------------------------------------------
_ANTI_ANCHOR = '  如果 目标 == 队目标下一轮:\n    设 入队结果 为 投递下一轮(会话, 文本, 消息id)\n'


@pytest.mark.timeout(TIMEOUT_SEC + 120)
def test_反跑_next_turn改塞收件箱_用例立红(tmp_path):
    src = open(WEB, encoding='utf-8').read()
    assert src.count(_ANTI_ANCHOR) == 1, (
        '反跑锚点丢失或出现多处（next-turn 的服务端分流）', src.count(_ANTI_ANCHOR))
    # 变异 = 去掉服务端分流（next-turn 于是落进下面的收件箱分支）
    mutated = src.replace(_ANTI_ANCHOR, '', 1)

    shadow = tmp_path / 'shadow'
    shadow.mkdir()
    (shadow / 'web服务器.light').write_text(mutated, encoding='utf-8')

    runner = tmp_path / 't0634_shadow_runner.py'
    runner.write_text(_SHADOW_RUNNER.replace('__LH_ROOT__', ROOT), encoding='utf-8')
    driver = tmp_path / 't0634_antirun.light'
    driver.write_text(_HOST_TRANSFER, encoding='utf-8')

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
    # 变异后：next-turn 不再走会话队列 → 方式变成 收件箱、且落库为 steered 而非 queued
    assert kv.get('轮方式') != '会话队列', (
        '反跑失败：去掉服务端分流后 next-turn 仍报「会话队列」—— 判据 a 抓不住这个回归\n'
        + out[-2000:])


_SHADOW_RUNNER = '''# -*- coding: utf-8 -*-
"""T-0634 反跑引导：把变异版 web服务器.light 放进遮蔽目录（解析优先于 src/）。

其余模块仍从 lightharness/src 正常解析，src/web服务器.light 原文件不动。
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
