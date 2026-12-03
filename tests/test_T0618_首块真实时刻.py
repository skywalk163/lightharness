# -*- coding: utf-8 -*-
"""T-0618 首块真实时刻：把解码窗口的起点从「补录时刻」换成「首块真实到达时刻」。

病灶（卡面已定）：新 main（4336062，含 T-0611 口径）跑真实会话，底栏「输出速度」恒为「—」。
实测会话 web_1796305386.8984866（17 个 step，输出 24~1898 token 各档都有）按 T-0611 口径核算：
17 个 step 的解码窗口（assistant/message 时刻 − 首块时刻）只有 0.0001~0.0015 秒，
全被 `会话细节.light:384-397` 的「解码 ≥ 净用时×0.3」压扁门槛丢弃 → 速度token合计=0 /
解码合计=0 → 输出速度 = 空 → 前端显「—」。

根因：`assistant/chunk` 事件是**流结束后一次性遍历块表补录**的（代理.light 步循环），
所有 chunk 事件的 时间 都是补录那一刻 → 首块时刻 ≈ 完成时刻。而客户端解析 SSE 时
对每个增量**实时**调 增量回调（客户端.light:136-165）——真实到达时刻在回调现场拿得到，
只是没人记。T-0611 的口径（分子=上游 token，分母=首块→完成，压扁门槛 0.3）本身是对的。

本文件判三组：
  A. 纯函数 时从事件算时序：chunk 全同刻补录 + message 带 首块时刻=更早 →
     输出速度按真实窗口算出且 > 0，解码窗口不再塌 ~0（并且数值等于 上游token ÷ 真实窗口）；
  B. 老会话兼容：无 首块时刻 键的事件表 → 输出速度 与现状逐字节一致（压扁 → 空）；
     键在但为 空 → 同样退回 chunk 事件时间；
  C. 代理接线：4 参桩客户端在回调里驱动若干块 → assistant/message 事件里 首块时刻 非空、
     不晚于补录时刻、且只在流式回调触发过才写；3 参桩（回调不可用）→ 首块时刻 为 空。

写法照抄 tests/test_T0582_计量口径.py：写 driver.light → 子进程 → k=v 解析。
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 300

_LIGHT_CANDIDATES = [
    os.environ.get('LIGHT_MERGE', ''),
    os.path.join(ROOT, '..', 'light'),
    os.path.expanduser('~/dswork/light'),
    '/home/skywalk/dswork/light',
]
_PLUGIN_CANDIDATES = [
    os.environ.get('LIGHTPLUGIN', ''),
    os.path.join(ROOT, '..', 'lightplugin'),
    os.path.expanduser('~/dswork/lightplugin'),
    '/home/skywalk/dswork/lightplugin',
]


def _first_dir(candidates):
    for c in candidates:
        if c and os.path.isdir(os.path.join(c, 'src')):
            return os.path.normpath(c)
    for c in candidates:
        if c and os.path.isdir(c):
            return os.path.normpath(c)
    return ''


def _run(src: str, tmp_path):
    f = tmp_path / 'driver.light'
    f.write_text(src, encoding='utf-8')
    env = {k: v for k, v in os.environ.items() if k not in ('HARNESS_ROOT', 'HARNESS_CWD')}
    light = _first_dir(_LIGHT_CANDIDATES)
    plugin = _first_dir(_PLUGIN_CANDIDATES)
    if light:
        env['LIGHT_MERGE'] = light
    else:
        env.pop('LIGHT_MERGE', None)
    if plugin:
        env['LIGHTPLUGIN'] = plugin
    else:
        env.pop('LIGHTPLUGIN', None)
    p = subprocess.run(
        [sys.executable, RUNNER, str(f)],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=TIMEOUT_SEC, cwd=str(tmp_path), env=env,
    )
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    combined = p.stdout + p.stderr
    try:
        debug = os.path.join(ROOT, '.hive', 'verify-debug')
        os.makedirs(debug, exist_ok=True)
        with open(os.path.join(debug, 'T0618-' + os.path.basename(str(f)) + '.log'),
                  'w', encoding='utf-8') as fh:
            fh.write('rc=' + str(p.returncode) + '\n' + combined)
    except OSError:
        pass
    return p.returncode, combined, kv


BOOT = '''
从 会话细节 导入 时从事件算时序
'''

APPEND = '''
段落 追加(表, 类型, 序号, 时刻, 数据):
  列表追加(表, ["类型": 类型, "序号": 序号, "时间": 时刻, "数据": 数据])
'''


# --------------------------------------------------------------------------- #
# A1. 现场形状：chunk 全是补录时刻 → 老口径窗口塌成 ~0；带 首块时刻 → 真窗口出速度
# --------------------------------------------------------------------------- #
def test_补录时刻加首块时刻算出真速度(tmp_path):
    src = BOOT + APPEND + '''
# 现场实测形状：step 10.0 开始，chunk 全在流结束后补录（12.40），message 12.50 落定。
# 真实首块 10.50（增量回调现场记的），真实解码窗口 = 12.50 - 10.50 = 2.0s。
设 表 为 []
追加(表, "step/start", 1, 10.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 12.40, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "x"]])
追加(表, "assistant/message", 3, 12.50, ["turn": 1, "step": 1,
  "用量": ["输入": 100, "输出": 152, "completion_tokens": 152], "首块时刻": 10.50])
设 时序 为 时从事件算时序(表)
打印("速度=" + 转字符串(时序["输出速度"]))
打印("首token=" + 转字符串(时序["首token秒"]))
打印("速度空=" + 转字符串(时序["输出速度"] == 空))
打印("模型用时=" + 转字符串(时序["模型用时秒"]))
打印("步数=" + 转字符串(时序["落定步数"]))

# 同一张表去掉 首块时刻 → 窗口 0.1s 被压扁（0.1 < 2.5*0.3）→ 速度 空。
# 这一半是反证：不是「随便塞个数就有速度」，而是必须真窗口。
设 表2 为 []
追加(表2, "step/start", 1, 10.0, ["turn": 1, "step": 1])
追加(表2, "assistant/chunk", 2, 12.40, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "x"]])
追加(表2, "assistant/message", 3, 12.50, ["turn": 1, "step": 1,
  "用量": ["输入": 100, "输出": 152, "completion_tokens": 152]])
设 时序2 为 时从事件算时序(表2)
打印("压扁空=" + 转字符串(时序2["输出速度"] == 空))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    # 152 tok / 2.0s 真窗口 = 76 tok/s（不是 152 / 2.5 墙钟，也不是压扁后的空）
    assert kv['速度空'] == 'False', f'带 首块时刻 时不该测不到：{out}'
    assert abs(float(kv['速度']) - 76.0) < 1e-6, f'速度必须 = 上游token ÷ 真实解码窗口：{out}'
    # 首token = 10.50 - 10.0 = 0.5（不是 12.40 - 10.0 = 2.4 的补录延迟）
    assert abs(float(kv['首token']) - 0.5) < 1e-6, f'首token 必须按真实首块算：{out}'
    # 模型用时口径不动（首块时刻 不参与净用时）
    assert abs(float(kv['模型用时']) - 2.5) < 1e-6, out
    assert int(float(kv['步数'])) == 1, out
    # 反证：没有 首块时刻 时仍是压扁 → 空（旧行为）
    assert kv['压扁空'] == 'True', f'缺 首块时刻 时应退回 chunk 时刻并压扁成空：{out}'


# --------------------------------------------------------------------------- #
# A2. 多 step 混合：有的带 首块时刻、有的不带 → 只收测得到的 step（口径不混）
# --------------------------------------------------------------------------- #
def test_混合步只收真窗口(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
# step1：带 首块时刻 → 真窗口 2.0s / 200 tok
追加(表, "step/start", 1, 10.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 12.40, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "a"]])
追加(表, "assistant/message", 3, 12.50, ["turn": 1, "step": 1,
  "用量": ["输入": 100, "输出": 200, "completion_tokens": 200], "首块时刻": 10.50])
# step2：老会话形状（无 首块时刻）→ chunk 补录在 22.49，message 22.50 → 压扁，不参与
追加(表, "step/start", 4, 20.0, ["turn": 1, "step": 2])
追加(表, "assistant/chunk", 5, 22.49, ["turn": 1, "step": 2, "chunk": ["type": "text-delta", "text": "b"]])
追加(表, "assistant/message", 6, 22.50, ["turn": 1, "step": 2,
  "用量": ["输入": 100, "输出": 900, "completion_tokens": 900]])
设 时序 为 时从事件算时序(表)
打印("速度=" + 转字符串(时序["输出速度"]))
打印("步数=" + 转字符串(时序["落定步数"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    # 只有 step1 参与：200 / 2.0 = 100；step2 的 900 token 不许混进分子
    assert abs(float(kv['速度']) - 100.0) < 1e-6, f'压扁 step 混进了速度：{out}'
    assert int(float(kv['步数'])) == 2, f'落定步数照旧两条都算：{out}'


# --------------------------------------------------------------------------- #
# B1. 老会话逐字节兼容：无 首块时刻 键 → 与现状完全一致
# --------------------------------------------------------------------------- #
def test_老会话无首块时刻键行为不变(tmp_path):
    src = BOOT + APPEND + '''
# 老会话：chunk 在 0.4 / 13.0（真实流式落盘），message 在 2.4 / 15.0 → 正常出速度 125
设 表 为 []
追加(表, "step/start", 1, 0.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 0.4, ["turn": 1, "step": 1])
追加(表, "assistant/message", 3, 2.4, ["turn": 1, "step": 1, "用量": ["输入": 100, "输出": 200]])
追加(表, "step/start", 4, 12.6, ["turn": 1, "step": 2])
追加(表, "assistant/chunk", 5, 13.0, ["turn": 1, "step": 2])
追加(表, "assistant/message", 6, 15.0, ["turn": 1, "step": 2, "用量": ["输入": 50, "输出": 300]])
设 时序 为 时从事件算时序(表)
打印("速度=" + 转字符串(时序["输出速度"]))
打印("首token=" + 转字符串(时序["首token秒"]))
打印("模型用时=" + 转字符串(时序["模型用时秒"]))
# 键在但为 空（非流式 / 回调没触发）→ 同样退回 chunk 事件时间，不因「有键」而变
设 表2 为 []
追加(表2, "step/start", 1, 0.0, ["turn": 1, "step": 1])
追加(表2, "assistant/chunk", 2, 0.4, ["turn": 1, "step": 1])
追加(表2, "assistant/message", 3, 2.4, ["turn": 1, "step": 1, "用量": ["输入": 100, "输出": 200], "首块时刻": 空])
设 时序2 为 时从事件算时序(表2)
打印("空键速度=" + 转字符串(时序2["输出速度"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert abs(float(kv['速度']) - 125.0) < 1e-6, f'老会话口径被改了：{out}'
    assert abs(float(kv['首token']) - 0.4) < 1e-6, out
    assert abs(float(kv['模型用时']) - 4.8) < 1e-6, out
    # 单步：解码 2.4-0.4 = 2.0s，200/2.0 = 100 —— 与「无该键」的算法逐字节同源
    assert abs(float(kv['空键速度']) - 100.0) < 1e-6, f'首块时刻=空 时必须退回 chunk 时刻：{out}'


# --------------------------------------------------------------------------- #
# B2. 首块时刻 早于 step/start（脏数据）→ 仍按「首块 >= 开始」闸门丢弃，不炸
# --------------------------------------------------------------------------- #
def test_首块时刻早于步开始被闸门丢弃(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 10.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 12.40, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "x"]])
追加(表, "assistant/message", 3, 12.50, ["turn": 1, "step": 1,
  "用量": ["输入": 100, "输出": 152, "completion_tokens": 152], "首块时刻": 9.0])
设 时序 为 时从事件算时序(表)
打印("速度空=" + 转字符串(时序["输出速度"] == 空))
打印("首token空=" + 转字符串(时序["首token秒"] == 空))
打印("步数=" + 转字符串(时序["落定步数"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    # 首块 < 开始 → 该 step 不参与首token/速度（闸门一个不动），但不许因此报错或误算
    assert kv['速度空'] == 'True', f'首块早于步开始时不许算出速度：{out}'
    assert kv['首token空'] == 'True', out
    assert int(float(kv['步数'])) == 1, out


# --------------------------------------------------------------------------- #
# C. 代理接线：4 参桩客户端在回调里驱动块 → assistant/message 带 首块时刻
# --------------------------------------------------------------------------- #
PROXY_BOOT = '''
从 代理 导入 代理循环
从 会话 导入 新建会话
从 工具 导入 工具注册表
从 流 导入 造块开始, 造文本增量, 造块结束, 造结束, 造停止原因, 造用量块, 造用量
'''

STREAM_STUB = '''
类 流式桩客户端:
  属性 模型名 等于 "mock"
  属性 收到块数 等于 0
  段落 构造:
    设 己.模型名 为 "mock"
    设 己.收到块数 为 0
  段落 对话响应(网络消息, 选项, 工具模式表, 增量回调 = 空):
    设 块表 为 [造块开始(0, "text"), 造文本增量(0, "abcd"),
      造块结束(0, ["type": "text", "text": "abcd"]),
      造用量块(造用量(100, 152, 空, 空, 空)),
      造结束(造停止原因())]
    设 i 为 0
    当 i < 长度(块表):
      如果 增量回调 != 空:
        增量回调(块表[i])
        设 己.收到块数 为 己.收到块数 + 1
      设 i 为 i + 1
    返回 块表
'''


def test_代理落定消息带首块真实时刻(tmp_path):
    src = PROXY_BOOT + STREAM_STUB + '''
段落 收块(块):
  返回 真

段落 主程序:
  设 会话对象 为 新建会话("t0618a", 当前目录())
  设 客户端 为 新建 流式桩客户端()
  设 代理对象 为 新建 代理循环(会话对象, 客户端, 新建 工具注册表(), ["增量回调": 收块])
  设 结果 为 代理对象.驱动("跑")
  打印("种类=" + 转字符串(结果["种类"]))
  打印("回调收到=" + 转字符串(客户端.收到块数))
  设 消息表 为 会话对象.查询事件("assistant/message", 0, 0)
  打印("消息数=" + 转字符串(长度(消息表)))
  设 数据 为 消息表[0]["数据"]
  打印("有键=" + 转字符串(字典包含键(数据, "首块时刻")))
  设 首块 为 数据["首块时刻"]
  打印("首块非空=" + 转字符串(首块 != 空))
  打印("不晚于落定=" + 转字符串(首块 <= 消息表[0]["时间"]))
  # 首块必须早于 chunk 补录时刻（补录发生在流结束后，首块在回调现场）
  设 块表 为 会话对象.查询事件("assistant/chunk", 0, 0)
  打印("早于补录=" + 转字符串(首块 <= 块表[0]["时间"]))
  打印("步数=" + 转字符串(结果["步骤数"]))
主程序()
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['种类'] == 'completed', out
    assert int(kv['回调收到']) == 5, f'增量回调未逐块触发：{out}'
    assert kv['有键'] == 'True', f'assistant/message 缺 首块时刻 键（正常落定路径必须带）：{out}'
    assert kv['首块非空'] == 'True', f'流式回调触发过时 首块时刻 不许为空：{out}'
    assert kv['不晚于落定'] == 'True', f'首块时刻 晚于落定时刻（等于没记）：{out}'
    assert kv['早于补录'] == 'True', f'首块时刻 必须是真实到达时刻，不是 chunk 补录时刻：{out}'


def test_非流式路径首块时刻为空(tmp_path):
    """回调不可用（3 参桩 / 无增量回调）→ 首块时刻 为 空，退回 3 参调用且不报错。"""
    src = PROXY_BOOT + '''
类 三参桩客户端:
  属性 模型名 等于 "mock"
  段落 构造:
    设 己.模型名 为 "mock"
  段落 对话响应(网络消息, 选项, 工具模式表):
    返回 [造块开始(0, "text"), 造文本增量(0, "abcd"),
      造块结束(0, ["type": "text", "text": "abcd"]),
      造用量块(造用量(100, 152, 空, 空, 空)),
      造结束(造停止原因())]

类 四参无回调客户端:
  属性 模型名 等于 "mock"
  段落 构造:
    设 己.模型名 为 "mock"
  段落 对话响应(网络消息, 选项, 工具模式表, 增量回调 = 空):
    返回 [造块开始(0, "text"), 造文本增量(0, "abcd"),
      造块结束(0, ["type": "text", "text": "abcd"]),
      造用量块(造用量(100, 152, 空, 空, 空)),
      造结束(造停止原因())]

段落 跑(客户端, 会话标识):
  设 会话对象 为 新建会话(会话标识, 当前目录())
  设 代理对象 为 新建 代理循环(会话对象, 客户端, 新建 工具注册表(), [])
  设 结果 为 代理对象.驱动("跑")
  设 消息表 为 会话对象.查询事件("assistant/message", 0, 0)
  设 数据 为 消息表[0]["数据"]
  打印(会话标识 + "种类=" + 转字符串(结果["种类"]))
  打印(会话标识 + "有键=" + 转字符串(字典包含键(数据, "首块时刻")))
  打印(会话标识 + "首块空=" + 转字符串(数据["首块时刻"] == 空))

段落 主程序:
  跑(新建 三参桩客户端(), "三参")
  跑(新建 四参无回调客户端(), "无回调")
主程序()
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    for tag in ('三参', '无回调'):
        assert kv.get(tag + '种类') == 'completed', f'{tag} 路径跑不通：{out}'
        assert kv.get(tag + '有键') == 'True', f'{tag} 路径必须显式写 首块时刻 键（值 空）：{out}'
        assert kv.get(tag + '首块空') == 'True', f'{tag} 路径没有真实首块，必须写 空 不许猜：{out}'


# --------------------------------------------------------------------------- #
# D. 红线静态契约：只加 message 侧新键，不动 chunk 补录的时间语义
# --------------------------------------------------------------------------- #
def test_静态契约_不改chunk补录时间语义():
    with open(os.path.join(ROOT, 'src', '代理.light'), encoding='utf-8') as fh:
        proxy = fh.read()
    # chunk 事件仍是「遍历块表补录」——不许把 时间 改成回调现场时刻（事件序号/顺序会连带变）
    assert '记录事件("assistant/chunk", ["turn": 轮次, "step": 步骤, "chunk": 块])' in proxy, \
        'chunk 补录的既有形状被改（红线：不逐个改 chunk 事件的时间语义）'
    # 首块时刻 必须挂在 assistant/message 的数据里
    assert '"首块时刻"' in proxy, '代理未写 首块时刻 键'
    # 中断结算（结算被终止尝试）不带 首块时刻 也不算错
    with open(os.path.join(ROOT, 'src', '异步代理.light'), encoding='utf-8') as fh:
        async_proxy = fh.read()
    assert '"首块时刻"' in async_proxy, '异步代理未同步加 首块时刻 键'
