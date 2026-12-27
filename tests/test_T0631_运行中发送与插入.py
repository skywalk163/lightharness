# -*- coding: utf-8 -*-
"""T-0631：插话 = 补充，不是替换；运行中 Enter = 排下一轮，不是隐式插话。

用户 2026-12-04 20:19 原话：「跑任务时中途直接回车插一句，它直接不管前一个任务了」。
三个根因（本卡逐个钉）：
  1) 前端 Enter 绑成了隐式 steer —— 只想发下一条，原任务被顶掉；
  2) 插话裸注入 user/message，模型当成「新指令」；
  3) 回落路径（无代理句柄）把插入直接覆盖成当轮 prompt。

判据：
  a. isRunning() 为真时模拟 Enter → **不调** /api/task/steer，而是 POST /v1/chat/completions
     并拿到 202；界面出现「排队中 · 第 N 位」气泡，刷新（重放会话）后仍在；
  b. 202 通道不可用 → 本地兜底队列，但气泡必须画出来（「等待中 · 上一轮结束后发送」），
     不许只剩一行灰字；回放时按同 id 续发，不产生第二条气泡；
  c. 代理收件箱落**消息层**：注入时同时调落库器（id + 原文 + 状态 steered），
     模型上下文里是**包装后**的文本（原文仍在）；
  d. 回落路径不许覆盖：原 prompt 未跑时的插话一律延后（回插），下一圈仍带原 id；
  e. 反跑：把 Enter 改回 steer、把「回插」改回「直接替换」→ a/d 立红。
"""
import os
import subprocess
import sys

import pytest

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
MESSAGES_JS = os.path.join(ROOT, 'webui', 'messages.js')
INDEX_HTML = os.path.join(ROOT, 'webui', 'index.html')
WEB_LIGHT = os.path.join(ROOT, 'src', 'web服务器.light')
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 300


# ---------------------------------------------------------------------
# 静态契约：手势/通道/包装/落库桥 都在
# ---------------------------------------------------------------------
def test_静态契约_Enter走排队且插入有唯一入口():
    app = open(APP_JS, 'r', encoding='utf-8').read()
    msg = open(MESSAGES_JS, 'r', encoding='utf-8').read()
    html = open(INDEX_HTML, 'r', encoding='utf-8').read()
    light = open(WEB_LIGHT, 'r', encoding='utf-8').read()

    # 1) Enter 只许 sendMessage；T-0811 起 composer 不再有「插入」按钮
    enter_block = app[app.index('inputEl.addEventListener("keydown"'):]
    enter_block = enter_block[:enter_block.index('});') + 3]
    assert 'sendMessage()' in enter_block, '运行中 Enter 必须走发送（排队），不许隐式插话'
    assert 'steerIntoRunning' not in enter_block, 'keydown 里不许再直接调 steerIntoRunning'
    assert 'steerBtn.addEventListener' not in app, \
        'T-0811 起不许再给 composer「插入」按钮绑点击（唯一入口改为等待区「插入」）'
    assert 'dock-insert' in app and '插入按钮.textContent = "插入"' in app, '插话唯一入口（等待区「插入」）丢失'
    # 2) 运行中发送走 202 通道，且保留「排队中」气泡（已有断言沿用）
    assert 'function sendWhileRunning' in app
    assert 'resp.status === 202' in app
    assert 'markUserBubbleQueued(userBubble, 位置, text)' in app
    # 3) 兜底队列也必须画气泡
    assert 'function markUserBubbleWaiting' in app
    assert '等待中 · 上一轮结束后发送' in app
    # 4) 插话成功的记录回放成普通 user 消息（T-0811），同 id 不新增第二条
    assert 'st === "steered"' in app, 'app.js 回放必须识别 状态=steered 的 user 记录'
    assert 'st === "steered"' in msg, 'messages.js renderHistory 必须识别 状态=steered'
    assert 'addSteerAsUser' in app and 'addSteerAsUser' in msg, \
        '已成功的插话必须回放成普通 user 消息（addSteerAsUser）'
    # 5) 提示文案说清两个手势（T-0811：插话不再有 composer 按钮）
    assert '运行中 = 排队下一轮' in html, '输入框 placeholder 必须写明「运行中 = 排队下一轮」'
    assert '插进当前任务请点「插入」' not in html, 'T-0811 起 placeholder 不许再让用户点「插入」'
    assert '先在等待区点「插入」' in html, 'placeholder 必须写明插话走等待区「插入」'
    assert '任务运行中：Enter/发送' not in html, \
        '运行中任务条的重复说明行（.rb-label）必须已删除，不许换处再写一遍'
    assert 'id="steer-btn"' not in html and 'id="task-stop-btn"' not in html, \
        'T-0811 起 index.html 不许再有「插入」「停止任务」两个按钮'

    # 6) 服务端：包装只进上下文 + 消息层落原文 + 回落不覆盖
    assert '段落 包装插话文本(原文)' in light
    assert ('getenv("LH_STEER_PREFIX"' in light
            or 'os.environ.get("LH_STEER_PREFIX"' in light), \
        '包装前缀必须可覆盖（LH_STEER_PREFIX）'
    assert '"原文": 文本' in light, '收件项必须带原文（消息层用原话，不用包装文本）'
    assert '段落 插话取用决策(当轮文本, 插入文本, 已跑首轮)' in light
    assert '设 忽略回插 为 插入项提示(排队键, 插入文本, 当轮插入id)' in light, \
        '原 prompt 未跑时的插话必须回插延后，不许覆盖'
    assert '造用户消息(本条id, 当轮原文, 本条状态)' in light, '消息层必须写当轮原文'
    proxy = open(os.path.join(ROOT, 'src', '代理.light'), 'r', encoding='utf-8').read()
    assert '设 收件落库器 为 空' in proxy and '段落 设收件落库器' in proxy
    # T-1342：注入收件改用 取会话对象() 的权威当前会话（当前会话.标识），语义不变
    assert '收件落库器(当前会话.标识, 归一["id"], 归一["原文"], "steered")' in proxy, \
        '代理注入收件时必须落消息层（同 id + 原文 + steered）'


# ---------------------------------------------------------------------
# 行为：node 桩（真 app.js + 真 messages.js）
# ---------------------------------------------------------------------
_CASES_JS = r'''
function rows(cls) {
  const root = document.getElementById('messages');
  return root.children.filter(c => String(c.className).indexOf(cls) >= 0);
}
function userTexts() {
  return rows('user').map(r => String(r.textContent));
}
function jsonResp(obj, status) {
  return Promise.resolve({ ok: (status || 200) < 400, status: status || 200,
    json: () => Promise.resolve(obj) });
}
function pressEnter() {
  const input = document.getElementById('input');
  const hs = (input.handlers && input.handlers.keydown) || [];
  if (!hs.length) throw new Error('输入框没绑 keydown');
  hs.forEach(fn => fn({ key: 'Enter', shiftKey: false, isComposing: false,
    preventDefault() {}, stopPropagation() {} }));
}

// 统一 fetcher：chat 走 202 桩（可切换失败），steer 记调用，其它走空闲快照。
function install(opts) {
  opts = opts || {};
  global.__lhChats = [];
  global.__lhSteers = [];
  global.__lhSetFetcher(function (url, o) {
    const u = String(url);
    if (u.indexOf('/api/task/steer') >= 0) {
      global.__lhSteers.push(o && o.body ? JSON.parse(o.body) : {});
      return jsonResp({ ok: true, '生效': true, '位置': 1, '方式': '收件箱' });
    }
    if (u.indexOf('/queue') >= 0) return jsonResp({ '忙': true, '深度': 1, '占用秒': 1, '待办': [] });
    if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
    if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': [] });
    if (u.indexOf('/api/task/') >= 0) return jsonResp({ ok: true });
    // chat 通道（只记带 messages 的真发送；其它空体探测不参与断言）
    const body = o && o.body ? JSON.parse(o.body) : {};
    if (body && body.messages) global.__lhChats.push(body);
    if (opts.chatAsync) {
      // 永不 resolve：模拟请求在途（isRunning 仍为真）
      return new Promise(function () {});
    }
    if (opts.chatFail) return Promise.reject(new Error('network down'));
    return jsonResp({ '位置': 1, '会话': 's-0631' }, 202);
  });
}

const CASES = {
  // a. 运行中 Enter → 202 排队（不 steer），气泡带「排队中·第 N 位」，刷新后仍在
  async enterWhileRunningQueuesNextTurn() {
    install();
    T.selectSession('s-0631-a');
    await sleep(30);
    T.setStreaming(true);                 // 模拟本轮正在流式跑
    const input = document.getElementById('input');
    input.value = '第二条：顺手把结论也写一下';
    pressEnter();
    await sleep(60);

    if (global.__lhSteers.length) {
      throw new Error('运行中 Enter 不许再发 /api/task/steer（隐式插话）：' +
        JSON.stringify(global.__lhSteers));
    }
    if (!global.__lhChats.length) throw new Error('运行中 Enter 必须走 POST /v1/chat/completions');
    const body = global.__lhChats[0];
    if (JSON.stringify(body.messages).indexOf('第二条：顺手把结论也写一下') < 0) {
      throw new Error('请求 messages 里必须有这条用户消息：' + JSON.stringify(body));
    }
    // 气泡挂着「排队中 · 第 N 位」
    const users = rows('user').filter(r => String(r.className).indexOf('steer') < 0);
    if (users.length !== 1) throw new Error('必须有一条用户气泡，实际 ' + users.length);
    const badge = users[0].querySelector('.queued-badge');
    if (!badge) throw new Error('202 受理后气泡必须挂排队徽标');
    if (String(badge.textContent).indexOf('排队中') < 0 ||
        String(badge.textContent).indexOf('位') < 0) {
      throw new Error('徽标应为「排队中 · 第 N 位」，实际「' + badge.textContent + '」');
    }
    const mid = String(users[0].dataset.msgId || '');
    if (!/^u-\d+-\d{4}$/.test(mid)) throw new Error('气泡必须带稳定 id，实际 ' + mid);

    // 刷新（重放会话）：服务端已有同 id 的 user 记录 → 气泡还在且只有一条
    //   node 桩的 innerHTML 赋值不会清 children（浏览器会），这里手动模拟「空 DOM 重放」
    T.setStreaming(false);
    document.getElementById('messages').children.length = 0;
    T.renderSessionHistory([{ '角色': 'user', '内容': '第二条：顺手把结论也写一下',
      'id': mid, '状态': 'queued' },
      { '角色': 'assistant', '内容': '跑着呢' }]);
    const after = rows('user').filter(r => String(r.className).indexOf('steer') < 0);
    if (after.length !== 1) throw new Error('刷新后这条必须还在且只有一条，实际 ' + after.length);
    // node 桩的 textContent 不聚合子节点 → 正文看 .mbubble 的 innerHTML（浏览器里同源）
    const bubbleEl = after[0].querySelector('.mbubble');
    const shown = String((bubbleEl && bubbleEl.innerHTML) || '');
    if (shown.indexOf('第二条：顺手把结论也写一下') < 0) {
      throw new Error('刷新后气泡正文丢了：' + shown);
    }
  },

  // b. 202 通道不可用 → 本地兜底，但气泡必须画出来（不许只剩灰字）
  async fallbackQueueStillRendersBubble() {
    install({ chatFail: true });
    T.selectSession('s-0631-b');
    await sleep(30);
    T.setStreaming(true);
    const input = document.getElementById('input');
    input.value = '断网时也不能只剩一行灰字';
    pressEnter();
    await sleep(80);

    const users = rows('user').filter(r => String(r.className).indexOf('steer') < 0);
    if (users.length !== 1) throw new Error('兜底队列也必须画气泡，实际 ' + users.length);
    const badge = users[0].querySelector('.queued-badge');
    if (!badge) throw new Error('兜底气泡必须挂「等待中」徽标');
    if (String(badge.textContent).indexOf('等待中') < 0) {
      throw new Error('兜底徽标应为「等待中 · 上一轮结束后发送」，实际「' + badge.textContent + '」');
    }
    if (T.state().queue !== 1) throw new Error('兜底队列应有 1 条，实际 ' + T.state().queue);
    const mid = String(users[0].dataset.msgId || '');

    // 回放：按同 id 续发，不许再出一条重复气泡
    global.__lhChats.length = 0;
    T.setStreaming(false);
    const p = T.sendMessage('断网时也不能只剩一行灰字', { msgId: mid, row: users[0] });
    await sleep(60);
    if (rows('user').length !== 1) {
      throw new Error('兜底回放不许新增第二条气泡，实际 ' + rows('user').length);
    }
    const sent = global.__lhChats[0];
    if (!sent || String(sent['用户消息id']) !== mid) {
      throw new Error('兜底回放必须带原 id（幂等键），实际 ' + JSON.stringify(sent));
    }
    await p;
  },

  // c. 消息层 steered 记录回放成插话气泡（不是普通 user 行），同 id 只有一条
  async steeredRecordReplaysAsSteerBubble() {    install();
    T.selectSession('s-0631-c');
    await sleep(30);
    document.getElementById('messages').children.length = 0;   // 空 DOM 重放（同一次刷新）
    T.renderSessionHistory([
      { '角色': 'user', '内容': '跑一个长任务', 'id': 'u-1-0001', '状态': 'sent' },
      { '角色': 'user', '内容': '顺便看看奶茶大战', 'id': 'u-1-0002', '状态': 'steered' },
      { '角色': 'assistant', '内容': '好' }
    ]);
    // T-0811：已成功的插话按普通 user 消息回放（不挂徽标、不再占等待区）
    if (rows('steer').length !== 0) throw new Error('steered 记录不该再回放成插话气泡');
    const users = rows('user');
    if (users.length !== 2) throw new Error('应回放成 2 条普通 user 行，实际 ' + users.length);
    const steeredRow = users.filter(r => String(r.dataset.msgId) === 'u-1-0002')[0];
    if (!steeredRow) throw new Error('回放必须保留原插话 id（幂等键）');
    if (steeredRow.querySelector('.steer-badge')) throw new Error('回放不许再挂插话徽标');
    // 同一条再来一遍（重复刷新）仍然只有一条
    document.getElementById('messages').children.length = 0;
    T.renderSessionHistory([
      { '角色': 'user', '内容': '顺便看看奶茶大战', 'id': 'u-1-0002', '状态': 'steered' }
    ]);
    if (rows('user').length !== 1) throw new Error('重复刷新不许出现第二条同名消息');
  },

  // b'. 运行中点「插入」→ 只有这条走 /api/task/steer，且立刻出插话气泡（pending）
  async steerButtonPostsSteerAndRendersBubble() {
    install();
    T.selectSession('s-0631-d');
    await sleep(30);
    T.setStreaming(true);                 // 运行中
    const input = document.getElementById('input');
    input.value = '顺便看看奶茶大战';
    T.steerIntoRunning();
    await sleep(60);

    if (global.__lhSteers.length !== 1) {
      throw new Error('点「插入」必须恰好发一次 /api/task/steer，实际 ' +
        JSON.stringify(global.__lhSteers));
    }
    const body = global.__lhSteers[0];
    if (String(body.text || '') !== '顺便看看奶茶大战') {
      throw new Error('/api/task/steer 必须带用户原话，实际 ' + JSON.stringify(body));
    }
    if (!/^u-\d+-\d{4}$/.test(String(body.id || ''))) {
      throw new Error('插话必须带稳定 id，实际 ' + body.id);
    }
    if (global.__lhChats.length) {
      throw new Error('插入不该走 chat 通道（那是排队）: ' + JSON.stringify(global.__lhChats));
    }
    const steers = rows('steer');
    if (steers.length !== 1) throw new Error('插入必须立刻出插话气泡，实际 ' + steers.length);
    if (String(steers[0].dataset.msgId) !== String(body.id)) {
      throw new Error('气泡 id 必须与请求 id 一致（幂等键）');
    }
    const badge = steers[0].querySelector('.steer-badge');
    if (!badge || String(badge.textContent).indexOf('等待') < 0) {
      throw new Error('未收到终态前徽标应为「等待下一步」，实际「' + (badge && badge.textContent) + '」');
    }
    if (String(input.value) !== '') throw new Error('插入后输入框应清空');
  }
};

// 场景由 harness 的 runner 逐个驱动（CASE_OK / CASE_FAIL）
'''


def _ok_run(tmp_path, case_name):
    rc, out, err = run_case(tmp_path, _CASES_JS, case_name)
    assert rc == 0 and 'CASE_OK' in out, '场景 %s 失败 rc=%s\n%s\n%s' % (
        case_name, rc, out[-3000:], err[-3000:])
    return out


def test_运行中发送_202排队与气泡可见(tmp_path):
    _ok_run(tmp_path, 'enterWhileRunningQueuesNextTurn')


def test_兜底队列_气泡可见且回放不重复(tmp_path):
    _ok_run(tmp_path, 'fallbackQueueStillRendersBubble')


def test_消息层插话记录回放(tmp_path):
    _ok_run(tmp_path, 'steeredRecordReplaysAsSteerBubble')


def test_插入按钮才走steer通道(tmp_path):
    """验收 b：运行中点「插入」→ 调 /api/task/steer + 立刻出插话气泡（不碰 chat 通道）。"""
    _ok_run(tmp_path, 'steerButtonPostsSteerAndRendersBubble')


def test_反跑_Enter改回隐式插话_用例a立红(tmp_path):
    """验收 e：把 Enter 分支改回 `steerIntoRunning()`（T-0625 老行为），用例 a 必须立红。"""
    app = open(APP_JS, 'r', encoding='utf-8').read()
    old = ('if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {\n'
           '      e.preventDefault();\n'
           '      sendMessage();\n'
           '    }')
    assert old in app, '反跑未生效：keydown 里找不到预期的 Enter 分支'
    mutated = app.replace(old,
                          'if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {\n'
                          '      e.preventDefault();\n'
                          '      if (isRunning() && inputEl.value.trim()) steerIntoRunning();\n'
                          '      else sendMessage();\n'
                          '    }', 1)
    rc, out, err = run_case(tmp_path, _CASES_JS, 'enterWhileRunningQueuesNextTurn',
                            app_src=mutated)
    assert rc != 0 or 'CASE_FAIL' in (out + err), \
        '反跑失败：Enter 改回隐式插话后用例 a 仍通过（判据假绿）\n' + out[-1500:] + err[-1500:]


# ---------------------------------------------------------------------
# Light 驱动：包装 / 原文 / 落库桥 / 回落决策
# ---------------------------------------------------------------------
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


def _run(src, tmp_path, name, timeout=TIMEOUT_SEC):
    f = tmp_path / name
    f.write_text(src, encoding='utf-8', newline='\n')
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
    env['HARNESS_SANDBOX_MODE'] = 'danger-full-access'
    p = subprocess.run([sys.executable, RUNNER, str(f)], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=timeout,
                       cwd=str(tmp_path), env=env)
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return p.returncode, p.stdout + p.stderr, kv


_INBOX_RECORD = r'''
从 代理 导入 代理循环, 设收件落库器
从 会话 导入 新建会话
从 工具 导入 工具注册表, 造工具定义

设 落库记录 为 []
段落 记落库(会话标识, 消息id, 原文, 状态):
  列表追加(落库记录, 转字符串(消息id) + "|" + 转字符串(原文) + "|" + 转字符串(状态) + "|" + 转字符串(会话标识))
  返回 真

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
    如果 己.请求数 >= 2:
      返回 [
        ["type": "block-start", "index": 0, "blockType": "text"],
        ["type": "text-delta", "index": 0, "text": "好的，两件事一起做"],
        ["type": "block-end", "index": 0, "block": ["type": "text", "text": "好的，两件事一起做"]],
        ["type": "finish", "reason": ["种类": "stop"]]
      ]
    返回 [
      ["type": "block-start", "index": 0, "blockType": "tool-call"],
      ["type": "tool-call-delta", "index": 0, "id": "c1", "name": "echo1", "argumentsDelta": "{}"],
      ["type": "block-end", "index": 0, "block": ["type": "tool-call", "id": "c1", "name": "echo1", "arguments": "{}"]],
      ["type": "finish", "reason": ["种类": "tool-calls"]]
    ]

段落 假执行(参数):
  返回 ["content": [["type": "text", "text": "ok"]], "isError": 假]

段落 主:
  设 忽略设桥 为 设收件落库器(记落库)
  设 会话对象 为 新建会话("t0631", 当前目录())
  设 注册表 为 新建 工具注册表()
  注册表.注册(造工具定义("echo1", "回声", ["type": "object", "properties": {}], 假执行))
  设 客户端 为 新建 两步客户端()
  设 代理对象 为 新建 代理循环(会话对象, 客户端, 注册表, ["最大步数": 4])
  段落 逐步():
    设 忽略推 为 代理对象.推入收件(["文本": "（运行中补充指令：请在不放弃当前任务的前提下，把下面这条纳入你正在做的事）" + "\n" + "顺便看看奶茶大战",
      "原文": "顺便看看奶茶大战", "id": "u-9-0001", "来源": "steer"])
  设 客户端.钩子 为 逐步
  设 结果 为 代理对象.驱动("跑一个长任务")
  打印("种类=" + 转字符串(结果["种类"]))
  打印("第二步含原文=" + 转字符串(字符串包含(客户端.请求文本表[1], "顺便看看奶茶大战")))
  打印("第二步含前缀=" + 转字符串(字符串包含(客户端.请求文本表[1], "运行中补充指令")))
  设 用户事件 为 会话对象.查询事件("user/message", 0, 0)
  设 事件文本 为 ""
  遍历 事 之 用户事件:
    如果 字典获取(事["数据"], "id", "") == "u-9-0001":
      设 事件文本 为 转字符串(事["数据"]["content"])
  打印("事件含前缀=" + 转字符串(字符串包含(事件文本, "运行中补充指令")))
  打印("落库条数=" + 转字符串(长(落库记录)))
  如果 长(落库记录) > 0:
    打印("落库项=" + 落库记录[0])
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_代理收件箱_同id落消息层且存原文(tmp_path):
    rc, out, kv = _run(_INBOX_RECORD, tmp_path, 't0631_inbox.light')
    assert rc == 0, '驱动失败 rc=%s\n%s' % (rc, out[-3000:])
    for k in ('种类', '第二步含原文', '第二步含前缀', '事件含前缀', '落库条数', '落库项'):
        assert k in kv, '缺键 %s\n%s' % (k, out)
    assert kv['种类'] == 'completed', out
    assert kv['第二步含原文'] == 'True', '插话原文必须进模型上下文\n' + out
    assert kv['第二步含前缀'] == 'True', '模型上下文里的插话必须带包装前缀\n' + out
    assert kv['事件含前缀'] == 'True', out
    assert kv['落库条数'] == '1', '插话必须落 1 次消息层，实际 %s\n%s' % (kv['落库条数'], out)
    assert kv['落库项'] == 'u-9-0001|顺便看看奶茶大战|steered|t0631', \
        '消息层必须是「同 id + 原文 + steered + 会话标识」，实际 %s\n%s' % (kv['落库项'], out)


_DECIDE = r'''
从 任务控制 导入 开运行, 关运行, 插入项提示, 取插入, 取上次插入id, 插入深度
从 web服务器 导入 插话取用决策, 包装插话文本, 缺省插话前缀, 取插话前缀

段落 主:
  打印("前缀非空=" + 转字符串(缺省插话前缀 != ""))
  打印("取前缀非空=" + 转字符串(取插话前缀() != ""))
  设 包装 为 包装插话文本("顺便看看奶茶大战")
  打印("包装含原文=" + 转字符串(字符串包含(包装, "顺便看看奶茶大战")))
  打印("包装含前缀=" + 转字符串(字符串包含(包装, "运行中补充指令")))

  # 原 prompt 还没跑：插话必须延后（回插），不许替换
  设 早期 为 插话取用决策("跑一个长任务", "顺便看看奶茶大战", 假)
  打印("早期替换=" + 转字符串(早期["替换"]))
  打印("早期回插=" + 转字符串(早期["回插"]))
  打印("早期文本=" + 早期["文本"])

  # 首轮已跑：插话接管这一圈，模型文本带包装、原文保留
  设 后期 为 插话取用决策("跑一个长任务", "再补一句", 真)
  打印("后期替换=" + 转字符串(后期["替换"]))
  打印("后期原文=" + 后期["原文"])
  打印("后期文本含前缀=" + 转字符串(字符串包含(后期["文本"], "运行中补充指令")))
  打印("后期文本含原文=" + 转字符串(字符串包含(后期["文本"], "再补一句")))

  # 没有插话：一切照旧，不替换
  设 空决策 为 插话取用决策("跑一个长任务", "", 真)
  打印("空替换=" + 转字符串(空决策["替换"]))
  打印("空文本=" + 空决策["文本"])

  # 回插的落地：插入项回到列表尾，下一圈仍带原 id（消息层不会少这一条）
  设 忽开 为 开运行("t0631-q", 空)
  设 忽插 为 插入项提示("t0631-q", "顺便看看奶茶大战", "u-9-0002")
  设 取出 为 取插入("t0631-q")
  设 取id 为 取上次插入id("t0631-q")
  设 忽回 为 插入项提示("t0631-q", 取出, 取id)
  打印("回插后深度=" + 转字符串(插入深度("t0631-q")))
  设 再取 为 取插入("t0631-q")
  设 再id 为 取上次插入id("t0631-q")
  打印("回插再取=" + 再取)
  打印("回插id保住=" + 转字符串(再id == "u-9-0002"))
  设 忽关 为 关运行("t0631-q")
主()
'''


@pytest.mark.timeout(TIMEOUT_SEC + 60)
def test_回落路径不许覆盖原prompt(tmp_path):
    rc, out, kv = _run(_DECIDE, tmp_path, 't0631_decide.light')
    assert rc == 0, '驱动失败 rc=%s\n%s' % (rc, out[-3000:])
    for k in ('前缀非空', '取前缀非空', '包装含原文', '包装含前缀', '早期替换', '早期回插',
              '早期文本', '后期替换', '后期原文', '后期文本含前缀', '后期文本含原文',
              '空替换', '空文本', '回插后深度', '回插再取', '回插id保住'):
        assert k in kv, '缺键 %s\n%s' % (k, out)
    assert kv['前缀非空'] == 'True' and kv['取前缀非空'] == 'True', out
    assert kv['包装含原文'] == 'True' and kv['包装含前缀'] == 'True', out
    # d. 原 prompt 未跑 → 回插延后，当轮文本仍是原 prompt
    assert kv['早期替换'] == 'False', '原 prompt 没跑时插话不许替换（不许覆盖）\n' + out
    assert kv['早期回插'] == 'True', out
    assert kv['早期文本'] == '跑一个长任务', '延后时当轮文本必须是原 prompt\n' + out
    # 首轮已跑 → 插话接管这一圈，但消息层存原文
    assert kv['后期替换'] == 'True', out
    assert kv['后期原文'] == '再补一句', out
    assert kv['后期文本含前缀'] == 'True' and kv['后期文本含原文'] == 'True', out
    assert kv['空替换'] == 'False' and kv['空文本'] == '跑一个长任务', out
    # 回插落地：深度回到 1、下一圈取得到、id 不丢
    assert kv['回插后深度'] == '1', out
    assert kv['回插再取'] == '顺便看看奶茶大战', out
    assert kv['回插id保住'] == 'True', '回插必须保住原 id（消息层幂等键）\n' + out
