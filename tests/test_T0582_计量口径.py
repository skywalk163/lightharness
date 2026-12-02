# -*- coding: utf-8 -*-
"""T-0582 计量口径：输出速度与缓存命中（解码时段口径）判据。

病灶（卡面已定）：底栏 `13.5 tok/s` 是把「本轮输出」除以**整轮 wall clock**
（含每步工具执行、审批、排队）得出的，18 步 500s 被平均成 13.5；照 dsh 的
turn-metrics 口径改成「首块 → 完成」的解码时段后应为百级 tok/s。

本文件判五组：
  A. 时从事件算时序：两步配对四项 / 中止重试只认落定那条 / 无 chunk 速度为空 /
     轮次上限只算最近 N 轮 / 空事件表全空 / 10k 事件折叠 < 200ms /
     T-0611：上游 completion_tokens + 真窗口=76 tok/s、压扁→空、无 usage→空、chunk usage 兜底。
  B. 时取最近请求头：取最后一条 / 无 header 返回空壳。
  C. 时上下文三桶：三桶和 == 占用 / 余额夹 0 / 占用 0 全空。
  D. 统计帧：新九键在、旧键一个不少、速率 == 输出速度、累计缓存命中率按会话累计算。
  E. 前端契约由 T-0581 负责，本文件不碰 webui。

写法照抄 tests/test_T0404_会话细节.py 的 _run：写 driver.light → 子进程 → k=v 解析。
"""
import json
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
        with open(os.path.join(debug, 'T0582-' + os.path.basename(str(f)) + '.log'),
                  'w', encoding='utf-8') as fh:
            fh.write('rc=' + str(p.returncode) + '\n' + combined)
    except OSError:
        pass
    return p.returncode, combined, kv


BOOT = '''
从 会话细节 导入 时从事件算时序, 时上下文三桶, 时取最近请求头
从 JSON 导入 序列化JSON
'''

# 造事件的小工具：每行 ["类型","序号","时间","数据"]
APPEND = '''
段落 追加(表, 类型, 序号, 时刻, 数据):
  列表追加(表, ["类型": 类型, "序号": 序号, "时间": 时刻, "数据": 数据])
'''


# --------------------------------------------------------------------------- #
# A1. 两步正常配对：模型用时 / 工具用时 / 首token / 输出速度 / 落定步数
# --------------------------------------------------------------------------- #
def test_时序两步正常配对(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 0.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 0.4, ["turn": 1, "step": 1])
追加(表, "assistant/message", 3, 2.4, ["turn": 1, "step": 1, "用量": ["输入": 100, "输出": 200]])
追加(表, "tool/call", 4, 2.5, ["turn": 1, "step": 1, "callId": "c1", "name": "bash"])
追加(表, "tool/result", 5, 12.5, ["turn": 1, "step": 1, "源序号": 4])
追加(表, "step/start", 6, 12.6, ["turn": 1, "step": 2])
追加(表, "assistant/chunk", 7, 13.0, ["turn": 1, "step": 2])
追加(表, "assistant/message", 8, 15.0, ["turn": 1, "step": 2, "用量": ["输入": 50, "输出": 300]])
设 时序 为 时从事件算时序(表)
打印("模型用时=" + 转字符串(时序["模型用时秒"]))
打印("工具用时=" + 转字符串(时序["工具用时秒"]))
打印("首token=" + 转字符串(时序["首token秒"]))
打印("速度=" + 转字符串(时序["输出速度"]))
打印("步数=" + 转字符串(时序["落定步数"]))
打印("输出=" + 转字符串(时序["落定输出token"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert abs(float(kv['模型用时']) - 4.8) < 1e-6, out
    assert abs(float(kv['工具用时']) - 10.0) < 1e-6, out
    assert abs(float(kv['首token']) - 0.4) < 1e-6, out
    # 解码时段 = (2.4-0.4) + (15.0-13.0) = 4s，输出 200+300 → 125 tok/s
    assert abs(float(kv['速度']) - 125.0) < 1e-6, out
    # 反证：整轮口径（500 / 15.0 = 33.3）必须不成立
    assert abs(float(kv['速度']) - (500.0 / 15.0)) > 1.0, f'输出速度退回了整轮 wall clock 口径：{out}'
    assert int(float(kv['步数'])) == 2, out
    assert int(float(kv['输出'])) == 500, out


# --------------------------------------------------------------------------- #
# A2. 中止重试：中断=真 的结算不重复计步、不重复计 token
# --------------------------------------------------------------------------- #
def test_中止重试只算落定那条(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 0.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 0.2, ["turn": 1, "step": 1])
追加(表, "assistant/message", 3, 1.2, ["turn": 1, "step": 1, "用量": ["输入": 10, "输出": 5], "中断": 真])
追加(表, "assistant/message", 4, 3.2, ["turn": 1, "step": 1, "用量": ["输入": 30, "输出": 100]])
设 时序 为 时从事件算时序(表)
打印("步数=" + 转字符串(时序["落定步数"]))
打印("输出=" + 转字符串(时序["落定输出token"]))
打印("模型用时=" + 转字符串(时序["模型用时秒"]))
打印("速度=" + 转字符串(时序["输出速度"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert int(float(kv['步数'])) == 1, f'中止尝试被重复计步：{out}'
    assert int(float(kv['输出'])) == 100, f'输出应取落定那条 100：{out}'
    assert abs(float(kv['模型用时']) - 3.2) < 1e-6, f'模型用时应取落定时间 3.2：{out}'
    # 解码 = 3.2-0.2 = 3s，100/3 ≈ 33.3
    assert abs(float(kv['速度']) - (100.0 / 3.0)) < 1e-6, out


# --------------------------------------------------------------------------- #
# A3. 无 chunk：输出速度为空（测不到 ≠ 0），模型用时与步数照算
# --------------------------------------------------------------------------- #
def test_无chunk速度为空(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 0.0, ["turn": 1, "step": 1])
追加(表, "assistant/message", 2, 4.0, ["turn": 1, "step": 1, "用量": ["输入": 10, "输出": 0]])
设 时序 为 时从事件算时序(表)
打印("速度空=" + 转字符串(时序["输出速度"] == 空))
打印("首token空=" + 转字符串(时序["首token秒"] == 空))
打印("模型用时=" + 转字符串(时序["模型用时秒"]))
打印("步数=" + 转字符串(时序["落定步数"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['速度空'] == 'True', f'无 chunk 时速度必须是 空（测不到），不能是 0：{out}'
    assert kv['首token空'] == 'True', out
    assert abs(float(kv['模型用时']) - 4.0) < 1e-6, out
    assert int(float(kv['步数'])) == 1, out


# --------------------------------------------------------------------------- #
# A4. 轮次上限：只算最近 N 轮
# --------------------------------------------------------------------------- #
def test_轮次上限只算最近轮(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 0.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 1.0, ["turn": 1, "step": 1])
追加(表, "assistant/message", 3, 11.0, ["turn": 1, "step": 1, "用量": ["输入": 10, "输出": 1000]])
追加(表, "step/start", 4, 12.0, ["turn": 2, "step": 1])
追加(表, "assistant/chunk", 5, 12.5, ["turn": 2, "step": 1])
追加(表, "assistant/message", 6, 14.5, ["turn": 2, "step": 1, "用量": ["输入": 20, "输出": 400]])
设 全部 为 时从事件算时序(表)
设 近一 为 时从事件算时序(表, 1)
打印("全部步=" + 转字符串(全部["落定步数"]))
打印("近一步=" + 转字符串(近一["落定步数"]))
打印("近一输出=" + 转字符串(近一["落定输出token"]))
打印("近一速度=" + 转字符串(近一["输出速度"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert int(float(kv['全部步'])) == 2, out
    assert int(float(kv['近一步'])) == 1, f'轮次上限未生效：{out}'
    assert int(float(kv['近一输出'])) == 400, out
    # 解码 = 14.5-12.5 = 2s，400/2 = 200
    assert abs(float(kv['近一速度']) - 200.0) < 1e-6, out


# --------------------------------------------------------------------------- #
# A4b. T-0611：上游 completion_tokens + 真实解码窗口 → 上游真 token ÷ 窗口
# --------------------------------------------------------------------------- #
def test_上游completion_tokens加真实窗口算速度(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 10.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 10.5, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "x"]])
追加(表, "assistant/message", 3, 12.5, ["turn": 1, "step": 1,
  "用量": ["输入": 100, "输出": 152, "completion_tokens": 152]])
设 时序 为 时从事件算时序(表)
打印("速度=" + 转字符串(时序["输出速度"]))
打印("模型用时=" + 转字符串(时序["模型用时秒"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    # 152 tok / 2s 解码窗口 = 76 tok/s（不是 152 / 2.5 墙钟）
    assert abs(float(kv['速度']) - 76.0) < 1e-6, out
    assert abs(float(kv['模型用时']) - 2.5) < 1e-6, out


# --------------------------------------------------------------------------- #
# A4c. T-0611：窗口被压扁 → 该 step 不参与，输出速度为空（不再用模型用时兜底）
# --------------------------------------------------------------------------- #
def test_解码窗口被压扁输出速度为空(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 10.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 12.0, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "x"]])
追加(表, "assistant/message", 3, 12.02, ["turn": 1, "step": 1,
  "用量": ["输入": 100, "输出": 152, "completion_tokens": 152]])
设 时序 为 时从事件算时序(表)
打印("速度空=" + 转字符串(时序["输出速度"] == 空))
打印("模型用时=" + 转字符串(时序["模型用时秒"]))
# 生产链路的用量桶是 客户端.翻译用量 从 wire completion_tokens 搬来的「输出」，同样不许兜底
设 表2 为 []
追加(表2, "step/start", 1, 10.0, ["turn": 1, "step": 1])
追加(表2, "assistant/chunk", 2, 12.0, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "x"]])
追加(表2, "assistant/message", 3, 12.02, ["turn": 1, "step": 1, "用量": ["输入": 100, "输出": 152]])
设 时序2 为 时从事件算时序(表2)
打印("输出桶压扁空=" + 转字符串(时序2["输出速度"] == 空))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['速度空'] == 'True', f'压扁窗口不许退回模型用时口径：{out}'
    assert kv['输出桶压扁空'] == 'True', f'翻译后的上游输出桶同样不许兜底：{out}'
    assert abs(float(kv['模型用时']) - 2.02) < 1e-6, out


# --------------------------------------------------------------------------- #
# A4d. T-0611：没有上游 usage → 输出速度为空；chunk 自带 usage 是唯一合法兜底
# --------------------------------------------------------------------------- #
def test_无上游usage输出速度为空(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 10.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 10.5, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "abcd"]])
追加(表, "assistant/message", 3, 12.5, ["turn": 1, "step": 1])
设 时序 为 时从事件算时序(表)
打印("速度空=" + 转字符串(时序["输出速度"] == 空))
打印("模型用时=" + 转字符串(时序["模型用时秒"]))
# 上游只在 chunk 报 usage：按 step 累加，仍是真 token
设 表2 为 []
追加(表2, "step/start", 1, 10.0, ["turn": 1, "step": 1])
追加(表2, "assistant/chunk", 2, 10.5, ["turn": 1, "step": 1,
  "chunk": ["type": "usage", "usage": ["completion_tokens": 152]]])
追加(表2, "assistant/message", 3, 12.5, ["turn": 1, "step": 1])
设 时序2 为 时从事件算时序(表2)
打印("chunk速度=" + 转字符串(时序2["输出速度"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['速度空'] == 'True', f'没有 usage 时不得拿估算字数当 token：{out}'
    assert abs(float(kv['模型用时']) - 2.5) < 1e-6, out
    assert abs(float(kv['chunk速度']) - 76.0) < 1e-6, f'chunk usage 兜底口径错：{out}'


# --------------------------------------------------------------------------- #
# A5. 空事件表 / 非列表入参：全空壳，不炸
# --------------------------------------------------------------------------- #
def test_空事件表全空(tmp_path):
    src = BOOT + '''
设 空表 为 时从事件算时序([])
设 空值 为 时从事件算时序(空)
打印("步数=" + 转字符串(空表["落定步数"]))
打印("模型用时空=" + 转字符串(空表["模型用时秒"] == 空))
打印("速度空=" + 转字符串(空表["输出速度"] == 空))
打印("工具用时空=" + 转字符串(空表["工具用时秒"] == 空))
打印("空值不炸=" + 转字符串(空值["落定步数"] == 0))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert int(float(kv['步数'])) == 0, out
    assert kv['模型用时空'] == 'True', out
    assert kv['速度空'] == 'True', out
    assert kv['工具用时空'] == 'True', f'无工具事件时工具用时必须是 空：{out}'
    assert kv['空值不炸'] == 'True', out


# --------------------------------------------------------------------------- #
# A6. 性能：10k 事件折叠一次 < 200ms（卡面红线）
# --------------------------------------------------------------------------- #
def test_一万事件折叠耗时(tmp_path):
    src = BOOT + APPEND + '''

设 表 为 []
设 序 为 1
设 轮 为 1
当 序 < 10000:
  追加(表, "step/start", 序, 转浮点(序), ["turn": 轮, "step": 1])
  追加(表, "assistant/chunk", 序 + 1, 转浮点(序) + 0.1, ["turn": 轮, "step": 1])
  追加(表, "assistant/message", 序 + 2, 转浮点(序) + 1.0, ["turn": 轮, "step": 1, "用量": ["输入": 10, "输出": 100]])
  追加(表, "tool/call", 序 + 3, 转浮点(序) + 1.1, ["turn": 轮, "step": 1, "callId": "c" + 转字符串(轮)])
  追加(表, "tool/result", 序 + 4, 转浮点(序) + 2.0, ["turn": 轮, "step": 1, "源序号": 序 + 3])
  设 序 为 序 + 5
  设 轮 为 轮 + 1
设 起 为 时间戳()
设 时序 为 时从事件算时序(表)
设 毫秒 为 (时间戳() - 起) * 1000.0
# xdist 并行跑时机器被别的用例占着，单次耗时会被噪声顶高；取三次最小值代表纯折叠成本
设 最好 为 毫秒
设 第 为 0
当 第 < 2:
  设 起2 为 时间戳()
  设 忽略 为 时从事件算时序(表)
  设 本轮耗时 为 (时间戳() - 起2) * 1000.0
  如果 本轮耗时 < 最好:
    设 最好 为 本轮耗时
  设 第 为 第 + 1
打印("事件数=" + 转字符串(长度(表)))
打印("步数=" + 转字符串(时序["落定步数"]))
打印("毫秒=" + 转字符串(毫秒))
打印("最好毫秒=" + 转字符串(最好))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert int(kv['事件数']) == 10000, out
    assert int(float(kv['步数'])) == 2000, out
    ms = float(kv['最好毫秒'])
    assert ms < 200.0, f'10k 事件折叠 {ms:.1f}ms ≥ 200ms 红线（首趟 {kv["毫秒"]}ms）\n{out}'


# --------------------------------------------------------------------------- #
# B. 最近请求头
# --------------------------------------------------------------------------- #
def test_取最近请求头(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "request/header", 1, 0.0, ["turn": 1, "step": 1, "系统提示": "旧提示", "工具模式": ["旧工具"]])
追加(表, "assistant/message", 2, 1.0, ["turn": 1, "step": 1, "用量": ["输入": 1, "输出": 1]])
追加(表, "request/header", 3, 5.0, ["turn": 2, "step": 1, "系统提示": "新提示", "工具模式": ["新工具", "再一个"]])
设 头 为 时取最近请求头(表)
打印("系统提示=" + 头["系统提示"])
打印("工具数=" + 转字符串(长度(头["工具模式"])))
设 空头 为 时取最近请求头([])
打印("空系统提示=" + 转字符串(空头["系统提示"] == ""))
打印("空工具数=" + 转字符串(长度(空头["工具模式"])))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['系统提示'] == '新提示', f'没取到最后一条 request/header：{out}'
    assert int(kv['工具数']) == 2, out
    assert kv['空系统提示'] == 'True', out
    assert int(kv['空工具数']) == 0, out


# --------------------------------------------------------------------------- #
# C. 上下文三桶
# --------------------------------------------------------------------------- #
def test_三桶和等于占用(tmp_path):
    src = BOOT + '''
设 桶 为 时上下文三桶("你是一个助手", ["工具1", "工具2"], 10000)
设 系 为 桶["系统提示词token"]
设 工 为 桶["工具定义token"]
设 消 为 桶["对话消息token"]
打印("非空=" + 转字符串(系 > 0 且 工 > 0 且 消 > 0))
打印("和=" + 转字符串(系 + 工 + 消))
打印("消为正=" + 转字符串(消 > 9000))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['非空'] == 'True', out
    assert int(float(kv['和'])) == 10000, f'三桶和必须等于占用：{out}'
    assert kv['消为正'] == 'True', out


def test_三桶余额夹零与占用零(tmp_path):
    src = BOOT + '''
设 小 为 时上下文三桶("你是一个助手", ["工具1"], 3)
打印("消夹零=" + 转字符串(小["对话消息token"] == 0))
# 估算合计超过占用时按比例收拢，三桶和仍等于占用
打印("小和=" + 转字符串(小["系统提示词token"] + 小["工具定义token"] + 小["对话消息token"]))
设 零 为 时上下文三桶("提示", ["工具"], 0)
打印("零系空=" + 转字符串(零["系统提示词token"] == 空))
打印("零工空=" + 转字符串(零["工具定义token"] == 空))
打印("零消空=" + 转字符串(零["对话消息token"] == 空))
设 空入 为 时上下文三桶("", [], 500)
打印("空入系=" + 转字符串(空入["系统提示词token"]))
打印("空入工=" + 转字符串(空入["工具定义token"]))
打印("空入消=" + 转字符串(空入["对话消息token"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert kv['消夹零'] == 'True', f'余额为负必须夹 0：{out}'
    assert int(float(kv['小和'])) == 3, f'估算超占用时三桶和必须收拢回占用：{out}'
    assert kv['零系空'] == 'True' and kv['零工空'] == 'True' and kv['零消空'] == 'True', out
    assert int(float(kv['空入系'])) == 0 and int(float(kv['空入工'])) == 0, out
    assert int(float(kv['空入消'])) == 500, out


# --------------------------------------------------------------------------- #
# D. 统计帧合流（纯函数 时补计量帧；不 New Web服务端——起整棵依赖树的重活
#    在 hive verify 的双 worker 下会被顶崩，帧键断言放纯函数层同样有效）
# --------------------------------------------------------------------------- #
MERGE_BOOT = '''
从 会话细节 导入 时补计量帧
从 JSON 导入 序列化JSON
'''


def test_计量帧九键与速率跟随(tmp_path):
    src = MERGE_BOOT + '''
设 统计 为 ["种类": "统计", "本轮输入": 1000, "本轮输出": 200, "累计总": 1200, "花费": 0.0,
  "上下文使用率": 3.0, "缓存命中率": 40.0, "步数": 2, "上下文窗口": 1000000,
  "窗口来源": "内置目录", "上下文占用": 10000, "占用口径": "prompt_tokens",
  "结束原因": "completed", "轮次数": 1, "速率": 9.9]
设 时序 为 ["模型用时秒": 4.8, "工具用时秒": 10.0, "首token秒": 0.4,
  "输出速度": 125.0, "落定步数": 2, "落定输出token": 500]
设 三桶 为 ["系统提示词token": 744, "工具定义token": 2195, "对话消息token": 0]
设 累计 为 ["累计输入": 1000, "累计缓存读": 800, "累计缓存写": 200]
设 帧 为 时补计量帧(统计, 时序, 三桶, 累计)
打印("速度=" + 转字符串(帧["输出速度"]))
打印("速率=" + 转字符串(帧["速率"]))
打印("模型用时=" + 转字符串(帧["模型用时秒"]))
打印("工具用时=" + 转字符串(帧["工具用时秒"]))
打印("首token=" + 转字符串(帧["首token秒"]))
打印("累计步数=" + 转字符串(帧["累计步数"]))
打印("累计命中=" + 转字符串(帧["累计缓存命中率"]))
打印("本轮命中=" + 转字符串(帧["缓存命中率"]))
打印("三桶=" + 转字符串(帧["系统提示词token"]) + "/" + 转字符串(帧["工具定义token"]) + "/" + 转字符串(帧["对话消息token"]))
设 旧键 为 ["种类", "本轮输入", "本轮输出", "累计总", "花费", "上下文使用率", "缓存命中率", "步数", "上下文窗口", "窗口来源", "上下文占用", "占用口径", "结束原因", "轮次数"]
设 旧键全在 为 真
遍历 键 之 旧键:
  如果 字典包含键(帧, 键) == 假:
    设 旧键全在 为 假
打印("旧键全在=" + 转字符串(旧键全在))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert abs(float(kv['速度']) - 125.0) < 1e-6, out
    assert abs(float(kv['速率']) - 125.0) < 1e-6, f'速率 未跟随 输出速度：{out}'
    assert abs(float(kv['模型用时']) - 4.8) < 1e-6, out
    assert abs(float(kv['工具用时']) - 10.0) < 1e-6, out
    assert abs(float(kv['首token']) - 0.4) < 1e-6, out
    assert int(float(kv['累计步数'])) == 2, out
    assert abs(float(kv['累计命中']) - 40.0) < 1e-6, f'累计命中率口径错：{out}'
    assert abs(float(kv['本轮命中']) - 40.0) < 1e-6, f'本轮命中率被覆盖：{out}'
    assert kv['三桶'] == '744/2195/0', f'三桶未透传：{out}'
    assert kv['旧键全在'] == 'True', f'既有统计键被丢：{out}'


def test_计量帧双口径与测不到兜底(tmp_path):
    src = MERGE_BOOT + '''
设 基 为 ["种类": "统计", "本轮输入": 100, "本轮输出": 10, "累计总": 110, "花费": 0.0,
  "上下文使用率": 1.0, "缓存命中率": 80.0, "步数": 1, "上下文窗口": 1000000,
  "窗口来源": "内置目录", "上下文占用": 1000, "占用口径": "prompt_tokens",
  "结束原因": "completed", "轮次数": 1, "速率": 0]
设 时序 为 ["模型用时秒": 空, "工具用时秒": 空, "首token秒": 空,
  "输出速度": 空, "落定步数": 1, "落定输出token": 0]
设 空桶 为 ["系统提示词token": 空, "工具定义token": 空, "对话消息token": 空]
# 第一轮：读 800 / 输入 100 / 写 100 → 80%
设 一 为 时补计量帧(基, 时序, 空桶, ["累计输入": 100, "累计缓存读": 800, "累计缓存写": 100])
打印("一_累计=" + 转字符串(一["累计缓存命中率"]))
# 第二轮全是未命中：累计摊成 800/(1100+800+100)=40%；本轮 缓存命中率 是入参自带的本轮口径，不动
设 二 为 时补计量帧(一, 时序, 空桶, ["累计输入": 1100, "累计缓存读": 800, "累计缓存写": 100])
打印("二_累计=" + 转字符串(二["累计缓存命中率"]))
打印("二_本轮=" + 转字符串(二["缓存命中率"]))
# 测不到：速度 空、速率 0，空三桶原样透传
打印("速度空=" + 转字符串(二["输出速度"] == 空))
打印("速率为零=" + 转字符串(二["速率"] == 0))
打印("空桶=" + 转字符串(二["对话消息token"] == 空))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动脚本失败 rc={rc}\n{out}'
    assert abs(float(kv['一_累计']) - 80.0) < 1e-6, out
    assert abs(float(kv['二_累计']) - 40.0) < 1e-6, f'累计口径未随累计量重算：{out}'
    assert abs(float(kv['二_本轮']) - 80.0) < 1e-6, f'本轮口径被累计覆盖：{out}'
    assert kv['速度空'] == 'True', f'测不到时 输出速度 必须是 空：{out}'
    assert kv['速率为零'] == 'True', f'测不到时 速率 必须退 0：{out}'
    assert kv['空桶'] == 'True', out


def _read_src(name):
    with open(os.path.join(ROOT, 'src', name), encoding='utf-8') as fh:
        return fh.read()


def test_计量帧接线静态契约():
    """web服务器 必须把 时序/三桶 交给 时补计量帧，而不是自己再拼一遍键（防两处口径漂移）。"""
    server = _read_src('web服务器.light')
    assert '时补计量帧(统计, 时序, 三桶, 累计)' in server, '生成统计事件 未走 时补计量帧'
    assert '设 统计["输出速度"]' not in server, '键仍散落在服务端，和纯函数会漂移'
    detail = _read_src('会话细节.light')
    for key in ['输出速度', '累计缓存命中率', '系统提示词token', '工具定义token', '对话消息token',
                '模型用时秒', '工具用时秒', '首token秒', '累计步数']:
        assert '统计["' + key + '"]' in detail, f'缺键 {key}'

