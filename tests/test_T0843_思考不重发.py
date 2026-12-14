# -*- coding: utf-8 -*-
"""T-0843 判据：思考文本存三份且每步重发。

现场：单会话日志 3.0MB，assistant/chunk 里 reasoning 文本被写三遍
（reasoning-delta / block-end.block.text / assistant/message），且
映射网络消息 每步把历史 reasoning 拼回 reasoning_content → 重发上下文 91% 是思考。

本文件三条断言（全部走真实管线）：
  1. 重发断言：历史 2 条 assistant 各带 2000 字 reasoning，起一轮会话 →
     真实 代理 交给客户端的请求体里没有 reasoning_content（默认 off）；
  2. 保留断言：同一轮 assistant/message 事件与 assistant/chunk 里的 reasoning 文本完整；
  3. block-end 瘦身：真实 翻译流 产出的精简帧体积 < 块文本 10%，且 流.块表()
     组装结果与改造前基准逐字节相等（基准串写死在本文件）。
"""
import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    from tests.unit.test_support import run_light_source, assert_success, out_contains
except ModuleNotFoundError:  # 整目录收集时 tests 可能是别的命名空间包，直接按文件路径取共享基建
    sys.path.insert(0, os.path.join(_ROOT, 'tests', 'unit'))
    from test_support import run_light_source, assert_success, out_contains

LONG_CHARS = '思考推理' * 500          # 2000 字历史思考
STEP_CHARS = '本轮思考' * 500          # 2000 字本轮流式思考

# 改造前 流.块表() 的基准串（由旧管线实测：整块帧收口后 序列化JSON 逐字节与此相等）
BASELINE_ASSEMBLED = (
    '[{"type": "reasoning", "text": "' + LONG_CHARS + '"}, '
    '{"type": "text", "text": "最终答案"}]'
)

_RETRANSMIT_SOURCE = '''
类 抓请求客户端:
  属性 模型名 等于 "deepseek-flash"
  属性 请求 等于 空
  段落 对话响应(网络消息, 选项, 工具表):
    全局 本波推理
    设 己.请求 为 深拷贝(网络消息)
    设 块表 为 []
    块表.追加(造块开始(0, "reasoning"))
    块表.追加(造推理增量(0, 本波推理))
    块表.追加(造块结束精简(0, ["type": "reasoning"]))
    块表.追加(造块开始(1, "text"))
    块表.追加(造文本增量(1, "完成"))
    块表.追加(造块结束精简(1, ["type": "text"]))
    块表.追加(造结束(造停止原因()))
    返回 块表

从 会话 导入 新建会话
从 代理 导入 代理循环
从 工具 导入 工具注册表
从 消息 导入 造用户消息, 造助手消息, 造推理块, 造文本块
从 流 导入 造块开始, 造推理增量, 造文本增量, 造块结束精简, 造结束, 造停止原因
从 JSON 导入 序列化JSON

设 本波推理 为 ""

段落 造长文(次数, 字):
  设 结果 为 ""
  设 i 为 0
  当 i < 次数:
    设 结果 为 结果 + 字
    设 i 为 i + 1
  返回 结果

段落 主程序:
  全局 本波推理
  设 长推 为 造长文(500, "思考推理")
  设 会话 为 新建会话("T0843", ".")
  设 第一篇 为 造助手消息([造推理块(长推), 造文本块("第一答")], "deepseek-flash", "deepseek-flash")
  设 第二篇 为 造助手消息([造推理块(长推), 造文本块("第二答")], "deepseek-flash", "deepseek-flash")
  会话.记录事件("user/message", 造用户消息([造文本块("第一问")]))
  会话.记录事件("assistant/message", ["turn": 1, "step": 1, "消息": 第一篇, "用量": 空])
  会话.记录事件("user/message", 造用户消息([造文本块("第二问")]))
  会话.记录事件("assistant/message", ["turn": 2, "step": 1, "消息": 第二篇, "用量": 空])
  设 本波推理 为 造长文(500, "本轮思考")
  设 客户端 为 新建 抓请求客户端()
  设 代理 为 新建 代理循环(会话, 客户端, 新建 工具注册表(), {})
  设 轮次结果 为 代理.驱动("第三问")
  设 助手项 为 []
  遍历 项 之 客户端.请求:
    如果 项["role"] == "assistant":
      助手项.追加(项)
  打印("ASSISTANT=" + 序列化JSON(助手项))
  设 事件 为 会话.查询事件("assistant/message", 0, 0)
  打印("MSG_EVENTS=" + 转字符串(长度(事件)))
  设 末消息 为 事件[长度(事件) - 1]["数据"]["消息"]
  设 保留长 为 0
  遍历 块 之 末消息["content"]:
    如果 块["type"] == "reasoning":
      设 保留长 为 长度(块["text"])
  打印("RETAIN_LEN=" + 转字符串(保留长))
  设 块事件 为 会话.查询事件("assistant/chunk", 0, 0)
  设 增量长 为 0
  遍历 事件项 之 块事件:
    设 帧 为 事件项["数据"]["chunk"]
    如果 帧["type"] == "reasoning-delta":
      设 增量长 为 增量长 + 长度(帧["text"])
  打印("DELTA_LEN=" + 转字符串(增量长))
  打印("TURN=" + 转字符串(轮次结果["种类"]))
'''


def _run(src, env=None, timeout=180):
    return run_light_source(src, timeout=timeout, env=env)


def test_历史思考默认不重发():
    r = _run(_RETRANSMIT_SOURCE)
    assert_success(r, 'T0843 重发断言')
    out_contains(r, 'TURN=completed')
    out_contains(r, 'MSG_EVENTS=3')
    # 保留断言：本轮 assistant/message 与新流 delta 都完整保留 2000 字思考
    out_contains(r, 'RETAIN_LEN=2000')
    out_contains(r, 'DELTA_LEN=2000')
    line = [ln for ln in r.stdout.splitlines() if ln.startswith('ASSISTANT=')][0]
    assistants = json.loads(line[len('ASSISTANT='):])
    assert len(assistants) == 2, f'历史应有 2 条 assistant，实际 {len(assistants)}'
    for item in assistants:
        assert 'reasoning_content' not in item, '历史 reasoning 仍被重发：' + json.dumps(item, ensure_ascii=False)[:200]
        body = json.dumps(item, ensure_ascii=False)
        assert LONG_CHARS[:12] not in body, '历史思考正文泄漏进请求体'
        assert STEP_CHARS[:8] not in body, '本轮思考正文泄漏进历史请求体'


def test_非法开关回落off且不放大上下文():
    for value in ('off', 'same_model', 'SAME-MODEL', '1', 'yes'):
        r = _run(_RETRANSMIT_SOURCE, env={'LH_REASONING_REPLAY': value})
        assert_success(r, f'开关={value} 应回落 off')
        line = [ln for ln in r.stdout.splitlines() if ln.startswith('ASSISTANT=')][0]
        assistants = json.loads(line[len('ASSISTANT='):])
        for item in assistants:
            assert 'reasoning_content' not in item, f'开关={value} 时仍重发历史 reasoning'
        out_contains(r, 'RETAIN_LEN=2000')


_SLIM_SOURCE = '''
从 客户端 导入 翻译流
从 流 导入 合并流块
从 JSON 导入 序列化JSON

段落 造长文(次数, 字):
  设 结果 为 ""
  设 i 为 0
  当 i < 次数:
    设 结果 为 结果 + 字
    设 i 为 i + 1
  返回 结果

段落 主程序:
  设 推 为 造长文(500, "思考推理")
  设 帧0 为 序列化JSON(["choices": [["delta": ["reasoning_content": 推]]]])
  设 帧1 为 序列化JSON(["choices": [["delta": ["content": "最终答案"]]]])
  设 帧2 为 序列化JSON(["choices": [["delta": [], "finish_reason": "stop"]]])
  设 体 为 [帧0, 帧1, 帧2, "[DONE]"]
  设 块 为 翻译流(体, 空, 假, 真)
  遍历 项 之 块:
    如果 项["type"] == "block-end":
      打印("END=" + 序列化JSON(项))
  打印("ASM=" + 序列化JSON(合并流块(块)))
  打印("TEXTLEN=" + 转字符串(长(推)))
'''


def test_block_end瘦身且组装逐字节不变():
    r = _run(_SLIM_SOURCE)
    assert_success(r, 'T0843 block-end 瘦身断言')
    ends = [ln[len('END='):] for ln in r.stdout.splitlines() if ln.startswith('END=')]
    text_len = int([ln for ln in r.stdout.splitlines() if ln.startswith('TEXTLEN=')][0][len('TEXTLEN='):])
    assert len(ends) == 2, f'应有两个 block-end 帧，实际 {len(ends)}'
    reasoning_end = json.loads(ends[0])
    text_end = json.loads(ends[1])
    assert 'block' not in reasoning_end, '精简帧仍带整块：' + ends[0][:120]
    assert reasoning_end['blockType'] == 'reasoning'
    assert text_end['blockType'] == 'text'
    # 体积 < 该块文本长度的 10%（2000 字思考 → 帧必须远小于 200 字节）
    assert len(ends[0].encode('utf-8')) < 0.1 * text_len, \
        f'block-end 帧仍过大：{len(ends[0].encode("utf-8"))} 字节 vs 文本 {text_len}'
    asm = [ln for ln in r.stdout.splitlines() if ln.startswith('ASM=')][0][len('ASM='):]
    assert asm == BASELINE_ASSEMBLED, '流.块表() 组装结果与改造前基准不一致'
    src_client = open('src/客户端.light', encoding='utf-8').read()
    assert '翻译流(累积表, 空, 真, 真)' in src_client, '流式管线未启用精简 block-end'
    assert '翻译流(载荷表, 空, 假, 真)' in src_client, '整段管线未启用精简 block-end'
