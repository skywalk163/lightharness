# -*- coding: utf-8 -*-
"""T-0824 判据：长思考流提速（批量渲染 / 队列去 pop(0) / 速度口径纠偏）。

现场：单次思考 171138 字时输出速度 200 → 9.1 tok/s，界面同时变慢。
根因三处，分别钉判据：

  A. webui/messages.js 旧 appendThinking 每 delta 重写全文 + 立即布局，
     1000 块/171k 字在真实 Chromium 冻结主线程 49s；
  B. src/实时流.light 的 实时队列.取出 用 pop(0)，帧堆积时 O(n)；
  C. src/会话细节.light 速度分子只取「输出」，推理单独上报时漏算 171k 思考 token。
"""
import os

from tests.webui_harness import run_case
from tests.unit.test_support import run_light_source, assert_success, out_contains

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MESSAGES_JS = os.path.join(ROOT, 'webui', 'messages.js')
STYLE_CSS = os.path.join(ROOT, 'webui', 'style.css')
REALTIME_LIGHT = os.path.join(ROOT, 'src', '实时流.light')
DETAILS_LIGHT = os.path.join(ROOT, 'src', '会话细节.light')

_CASES_JS = r'''
global.__lhStrictDom = true;

function assert(cond, msg) { if (!cond) throw new Error(msg); }

function msgRoot() { return document.getElementById('messages'); }
function thinkBody() { return msgRoot().querySelector('.think-body'); }
function thinkBox() { return msgRoot().querySelector('.think-box'); }
function thinkSummary() { return msgRoot().querySelector('.think-summary'); }
function thinkText() {
  var body = thinkBody();
  if (!body) return '';
  var out = '';
  for (var i = 0; i < body.children.length; i++) {
    out += String(body.children[i].textContent || '');
  }
  return out;
}

function push(n, size) {
  for (var i = 0; i < n; i++) Messages.appendThinking('字'.repeat(size));
}

const CASES = {};

// A1. 100 块只 flush 一次；flush 后全文/字数/summary 一致，不是 100 个节点
CASES.thinkingBatchesNotPerChunk = async function () {
  Messages.clear();
  push(100, 100);
  var body = thinkBody();
  assert(body, '思考正文节点不存在');
  assert(body.children.length < 5, '未 flush 前不应逐块写 DOM，实际节点 ' + body.children.length);
  await sleep(90);
  var text = thinkText();
  assert(text.length === 10000, 'flush 后正文长度应为 10000，实际 ' + text.length);
  assert(body.children.length < 10, '100 块不应产生 100 个文本节点，实际 ' + body.children.length);
  var sum = thinkSummary();
  assert(sum && String(sum.textContent).indexOf('10000 字') >= 0,
    'summary 字数不对: ' + (sum && sum.textContent));
};

// A2. 超过 20000 字自动折叠一次；用户手动展开后不再强制关
CASES.longThinkingAutoCollapsesOnce = async function () {
  Messages.clear();
  push(201, 100);                  // 20100 字
  await sleep(90);
  var box = thinkBox();
  assert(box && box.open === false, '超过 2 万字应自动折叠');
  box.open = true;                 // 模拟用户手动展开
  push(10, 100);                  // 再来 1000 字
  await sleep(90);
  assert(box.open === true, '用户手动展开后不得再次强制折叠');
};

// A3. endThinking 先 flush 尾巴，不丢最后几块；定时器不再重复写
CASES.endThinkingFlushesTail = async function () {
  Messages.clear();
  push(3, 100);
  Messages.endThinking();
  var text = thinkText();
  assert(text.length === 300, '收口前必须 flush 尾巴，实际 ' + text.length);
  var sum = thinkSummary();
  assert(sum && String(sum.textContent).indexOf('已思考（300 字，点击展开）') >= 0,
    '收口文案不对: ' + (sum && sum.textContent));
  await sleep(90);
  assert(thinkText().length === 300, '收口后定时器又写了一次（尾巴重复）: ' + thinkText().length);
};

// A4. 短思考仍保持展开跟随
CASES.shortThinkingStaysOpen = async function () {
  Messages.clear();
  push(3, 100);
  await sleep(90);
  assert(thinkBox().open === true, '短思考应保持展开');
};
'''


def _run_node(tmp_path, case):
    return run_case(tmp_path, _CASES_JS, case, tag='t0824think')


def test_思考流批量渲染(tmp_path):
    rc, out, err = _run_node(tmp_path, 'thinkingBatchesNotPerChunk')
    assert rc == 0, ('思考流仍逐块重写/节点爆炸', out[-1600:], err[-1600:])


def test_长思考自动折叠一次(tmp_path):
    rc, out, err = _run_node(tmp_path, 'longThinkingAutoCollapsesOnce')
    assert rc == 0, ('长思考自动折叠失效或用户展开后被强制关', out[-1600:], err[-1600:])


def test_收口先flush尾巴(tmp_path):
    rc, out, err = _run_node(tmp_path, 'endThinkingFlushesTail')
    assert rc == 0, ('收口丢尾巴或定时器重复写', out[-1600:], err[-1600:])


def test_短思考保持展开(tmp_path):
    rc, out, err = _run_node(tmp_path, 'shortThinkingStaysOpen')
    assert rc == 0, ('短思考被错误折叠', out[-1600:], err[-1600:])


# ---------------------------------------------------------------------
# B. 队列：20k 帧 FIFO + 游标压缩（不是 pop(0)）
# ---------------------------------------------------------------------
def test_队列20k帧FIFO且游标压缩():
    r = run_light_source(r'''
从 实时流 导入 实时队列
段落 主程序:
  设 队列 为 新建 实时队列()
  设 i 为 0
  当 i < 20000:
    队列.投递(["序": i])
    设 i 为 i + 1
  设 取数 为 0
  当 真:
    如果 队列.是否空():
      跳出
    设 项 为 队列.取出()
    如果 项["序"] != 取数:
      抛出 新建 错误("FIFO 乱序：期望 " + 转字符串(取数) + " 实际 " + 转字符串(项["序"]))
    设 取数 为 取数 + 1
  如果 取数 != 20000:
    抛出 新建 错误("丢帧：应取 20000，实际 " + 转字符串(取数))
  如果 长(队列.条目) > 1024:
    抛出 新建 错误("已消费前缀未压缩，条目仍为 " + 转字符串(长(队列.条目)))
  打印 "PASS QUEUE20K"
''')
    assert_success(r)
    out_contains(r, "PASS QUEUE20K")


def test_队列关闭后取空仍正确():
    r = run_light_source(r'''
从 实时流 导入 实时队列
段落 主程序:
  设 队列 为 新建 实时队列()
  队列.投递(["值": "甲"])
  队列.投递(["值": "乙"])
  队列.关闭()
  如果 队列.是否结束() != 假:
    抛出 新建 错误("还有未取帧时 是否结束 应为假")
  如果 队列.取出()["值"] != "甲":
    抛出 新建 错误("FIFO 首项应为甲")
  如果 队列.取出()["值"] != "乙":
    抛出 新建 错误("FIFO 次项应为乙")
  如果 队列.是否空() != 真:
    抛出 新建 错误("取完应空")
  如果 队列.是否结束() != 真:
    抛出 新建 错误("关闭且取空后 是否结束 应为真")
  打印 "PASS QUEUE CLOSE"
''')
    assert_success(r)
    out_contains(r, "PASS QUEUE CLOSE")


# ---------------------------------------------------------------------
# C. 速度口径：单独推理要补进分子；已含推理不得重复加
# ---------------------------------------------------------------------
def _speed(usage):
    r = run_light_source('''
从 会话细节 导入 时从事件算时序
段落 追加(表, 类型, 序号, 时刻, 数据):
  列表追加(表, ["类型": 类型, "序号": 序号, "时间": 时刻, "数据": 数据])
段落 主程序:
  设 表 为 []
  追加(表, "step/start", 1, 0.0, ["turn": 1, "step": 1])
  追加(表, "assistant/chunk", 2, 0.5, ["turn": 1, "step": 1])
  追加(表, "assistant/message", 3, 165.5, ["turn": 1, "step": 1, "用量": ''' + usage + '''])
  设 时序 为 时从事件算时序(表)
  打印("速度=" + 转字符串(时序["输出速度"]))
''')
    assert_success(r)
    return float(r.stdout.strip().split("速度=")[-1].strip())


def test_速度_推理单独上报补进分子():
    # 正文 1500 + 推理 100000，解码 165s → 615.15；旧口径 9.09 必须不成立
    speed = _speed('["输入": 100, "输出": 1500, "推理": 100000]')
    assert abs(speed - (101500.0 / 165.0)) < 0.1, f'推理未补进速度分子: {speed}'


def test_速度_推理已含在输出不重复加():
    # completion_tokens 已含推理：输出 100500 / 165s → 609.09，不得变 1215
    speed = _speed('["输入": 100, "输出": 100500, "推理": 100000]')
    assert abs(speed - (100500.0 / 165.0)) < 0.1, f'推理被重复计数: {speed}'


def test_速度_无推理桶保持原口径():
    speed = _speed('["输入": 100, "输出": 1500]')
    assert abs(speed - (1500.0 / 165.0)) < 0.1, f'无推理桶口径漂移: {speed}'


# ---------------------------------------------------------------------
# D. 静态锚点：反跑点必须存在
# ---------------------------------------------------------------------
def test_静态_批量渲染与队列游标锚点():
    messages = open(MESSAGES_JS, 'r', encoding='utf-8').read()
    css = open(STYLE_CSS, 'r', encoding='utf-8').read()
    realtime = open(REALTIME_LIGHT, 'r', encoding='utf-8').read()
    details = open(DETAILS_LIGHT, 'r', encoding='utf-8').read()

    assert 'thinkBody.textContent +=' not in messages, '思考流仍在每块重写全文'
    for anchor in ('THINK_FLUSH_MS', 'THINK_AUTO_COLLAPSE_CHARS', 'appendData',
                   'scheduleThinkingFlush', 'resetThinkingState'):
        assert anchor in messages, '缺少批量渲染锚点: ' + anchor
    assert '短思考默认展开跟随' in css, '样式注释未说明长思考自动收起'

    assert '己.条目.pop(0)' not in realtime, '实时队列仍在 pop(0)'
    for anchor in ('属性 头 等于 0', '己.头 * 2 >= 长(己.条目)', '己.条目[己.头:]'):
        assert anchor in realtime, '缺少队列游标锚点: ' + anchor

    assert '速度推理 > 速度token' in details, '缺少「推理单独上报」守卫'
