# -*- coding: utf-8 -*-
"""T-0622：服务端 SSE 保活——长工具执行期零输出 → 前端 30s 误判「连接断开」。

现场（2026-12-04 00:37 截图）：工具卡片 `web_fetch … ✓ 30.1s` 之后紧接着红字
「连接可能已断开（30 秒没有收到任何数据）」。根因不是网络，而是服务端在长工具
执行期**一帧都不发**：推流循环只在 `队列.取出()` 拿到帧时才发，工具帧只在开始/
结束各一帧，中间 30s 全静默；前端 `STREAM_WATCHDOG_MS = 30000` 把静默当半死。

判据（对齐 hive/tasks/T-0622.md）：
  a. 队列 25s 不出帧 → 至少 3 帧心跳，相邻间隔 ≤ 保活秒（本测用 2s 档压缩时长）；
  b. 心跳是合法 SSE（`data: {...}\\n\\n`），能被前端 handleFrame 消费并喂看门狗
     （复用 T-0621 共用桩：喂一帧后 lastStreamActivityAt 前移）；
  c. 正常一轮的帧序不变：心跳穿插后 `[DONE]` 仍唯一且在最后；
  d. `LH_SSE_KEEPALIVE_SEC=2` 生效；传 1 或 0 被夹到 2；
  e. 时间制兜底：超过 `LH_SSE_IDLE_TIMEOUT_SEC` 且队列未关 → 先推
     `{"种类":"心跳","状态":"超时断开","静默秒":N}` 再收场，不许静默断开；
  f. `/api/sessions/:id/queue` 执行项补 `最后心跳时刻` / `静默秒`。

实现约定（照 T-0423/T-0454 的做法）：
  - 服务端用例走 `运行.py` 子进程 + 假队列/假发送器（真 `流发送器` + 假套接字），
    不调真模型、不真起 HTTP 服务；
  - 时间相关用例把保活秒压到 2s（下限），整份文件控制在 ~40s；
  - 前端用例走 T-0621 共用 DOM 桩，喂真 SSE 帧进真实 handleFrame。
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
WEB = os.path.join(ROOT, 'src', 'web服务器.light')
TIMEOUT_SEC = 300

_HTTP = 'HTTP服务端'
_LIGHT = 'LIGHT_MERGE'


def _env(extra=None):
    """干净环境 + 兄弟仓路径；清掉宿主上的保活变量，避免串味。"""
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD',
                        'LH_SSE_KEEPALIVE_SEC', 'LH_SSE_IDLE_TIMEOUT_SEC')}
    for key in (_LIGHT,):
        cand = os.path.join(ROOT, '..', 'light-merge')
        if os.path.isdir(cand):
            env.setdefault(key, os.path.normpath(cand))
    if extra:
        env.update(extra)
    return env


def _run(src, tmp_path, extra_env=None):
    f = tmp_path / 'driver.light'
    f.write_text(src, encoding='utf-8')
    p = subprocess.run(
        [sys.executable, RUNNER, str(f)],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=TIMEOUT_SEC, cwd=str(tmp_path), env=_env(extra_env),
    )
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return p.returncode, p.stdout + p.stderr, kv


# ---------------------------------------------------------------------------
# 共用驱动骨架：假套接字（收 chunk）+ 真 流发送器 + 闸门执行项（工具边界心跳）
# ---------------------------------------------------------------------------
_BOOT = r'''
从 实时流 导入 实时队列
从 会话队列 导入 队建闸门, 队入队, 队出队, 队记心跳
从 会话 导入 新建会话
从 HTTP服务端 导入 流发送器
从 内置核心判型 导入 是字典
从 内置核心字符串 导入 查找子串, 截取
从 JSON 导入 序列化JSON
从 web服务器 导入 推流实现, 取SSE保活秒, 取SSE空闲超时秒, 取排队状态

类 假套接字:
  属性 收到 等于 空
  段落 构造:
    设 己.收到 为 []
  段落 send(数据):
    己.收到.追加(数据)
    返回 长(数据)

段落 取帧列表(套):
  设 结果 为 []
  遍历 块 之 套.收到:
    设 文 为 块.decode("utf-8")
    设 首位 为 查找子串(文, "\r\n")
    设 净 为 截取(文, 首位 + 2, 长(文) - 2)
    结果.追加(净)
  返回 结果

段落 造载具(队列, 会话对象, 闸门, 键):
  返回 ["队列": 队列, "统计帧": ["种类": "统计"], "压缩条数": 0,
    "会话": 会话对象, "队列闸门": 闸门, "排队键": 键]

段落 造发送器(套):
  返回 新建 流发送器(["套接字": 套, "选择器": 空, "超时读取": 1])

段落 备执行项(键):
  设 闸门 为 队建闸门(空)
  设 忽略入 为 队入队(闸门, 键, ["文本": "x", "编号": 0])
  设 忽略出 为 队出队(闸门, 键)
  设 忽略心 为 队记心跳(闸门, 键, "工具", 3, "web_fetch")
  返回 闸门

段落 打印帧(套):
  打印 "帧数=" + 转字符串(长(套.收到))
  打印 "帧表=" + 序列化JSON(取帧列表(套))
'''


# ---------------------------------------------------------------------------
# a：空闲保活——2s 档下 7s 不出帧，至少 3 帧心跳，间隔 ≤ 3s（保活秒 + 1s 容差）
# ---------------------------------------------------------------------------
def test_空闲保活帧数与间隔(tmp_path):
    src = _BOOT + r'''
异步 段落 主程():
  设 键 为 "s1"
  设 闸门 为 备执行项(键)
  设 会话对象 为 新建会话("s1", ".")
  设 队列 为 新建 实时队列()
  设 套 为 新建 假套接字()
  设 发送器 为 造发送器(套)
  设 任务 为 创建任务(推流实现(发送器, 造载具(队列, 会话对象, 闸门, 键), 空))
  等待 异步睡眠(7)
  队列.关闭()
  等待 任务
  打印 "保活秒=" + 转字符串(取SSE保活秒())
  打印帧(套)
异步 运行 主程()
'''
    rc, out, kv = _run(src, tmp_path, {'LH_SSE_KEEPALIVE_SEC': '2'})
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'
    assert kv['保活秒'] == '2', f'保活秒未生效：{kv.get("保活秒")}\n{out}'
    frames = json.loads(kv['帧表'])
    beats = []
    comments = 0
    for text in frames:
        if text.startswith(': keepalive '):
            comments += 1
            continue
        assert text.startswith('data: ') and text.endswith('\n\n'), f'非法 SSE 帧: {text!r}'
        raw = text[len('data: '):].strip()
        if raw == '[DONE]':
            continue
        payload = json.loads(raw)
        if payload.get('种类') == '心跳':
            beats.append(payload)
    assert len(beats) >= 3, f'7s 空闲只补了 {len(beats)} 帧心跳（应 ≥3）\n{out}'
    assert comments >= 3, f'缺 SSE 注释保活行（{comments} 条）\n{out}'
    # 间隔：心跳 ts 是服务端 时间戳()（秒）
    stamps = [float(b['ts']) for b in beats]
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    assert gaps, out
    assert max(gaps) <= 3.0, f'心跳间隔 {max(gaps):.2f}s 超过保活秒+容差\n{out}'
    # 阶段/步号/工具名必须取自闸门里已有的心跳，不是新造状态
    for b in beats:
        assert b.get('阶段') == '工具', f'心跳阶段未取自闸门执行项: {b}\n{out}'
        assert b.get('步号') == 3, f'心跳步号未取自闸门执行项: {b}\n{out}'
        assert b.get('工具') == 'web_fetch', f'心跳工具名未取自闸门执行项: {b}\n{out}'


# ---------------------------------------------------------------------------
# c：正常一轮帧序——心跳穿插后 [DONE] 仍唯一且在最后，收尾顺序不变
# ---------------------------------------------------------------------------
def test_心跳穿插后帧序不变(tmp_path):
    src = _BOOT + r'''
异步 段落 主程():
  设 键 为 "s1"
  设 闸门 为 备执行项(键)
  设 会话对象 为 新建会话("s1", ".")
  设 队列 为 新建 实时队列()
  设 套 为 新建 假套接字()
  设 发送器 为 造发送器(套)
  设 忽略投 为 队列.投递(["种类": "工具调用", "工具": "web_fetch"])
  设 任务 为 创建任务(推流实现(发送器, 造载具(队列, 会话对象, 闸门, 键), 空))
  等待 异步睡眠(3)
  设 忽略投2 为 队列.投递(["种类": "工具结果", "工具": "web_fetch"])
  队列.关闭()
  等待 任务
  打印帧(套)
异步 运行 主程()
'''
    rc, out, kv = _run(src, tmp_path, {'LH_SSE_KEEPALIVE_SEC': '2'})
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'
    frames = json.loads(kv['帧表'])
    kinds = []
    for text in frames:
        if text.startswith(': keepalive '):
            kinds.append('注释')
            continue
        raw = text[len('data: '):].strip()
        if raw == '[DONE]':
            kinds.append('DONE')
            continue
        payload = json.loads(raw)
        kinds.append(payload.get('种类', '?'))
    assert kinds.count('DONE') == 1, f'[DONE] 不唯一: {kinds}\n{out}'
    assert kinds[-1] == 'DONE', f'[DONE] 不在最后: {kinds}\n{out}'
    # 收尾顺序：统计 → 会话 → [DONE]（本场景无压缩/审批）
    i统计 = kinds.index('统计')
    # 流首帧也会发一条「会话」（会话标识/元信息），收尾那条是**最后**一次；
    #   这里判的是收尾次序，必须取最后一次出现，否则被首帧的 index 顶掉。
    i会话 = len(kinds) - 1 - kinds[::-1].index('会话')
    assert i统计 < i会话 < kinds.index('DONE'), f'收尾顺序被打乱: {kinds}\n{out}'
    # 心跳必须在 [DONE] 之前，且工具帧必须在心跳之前（心跳只在空闲时补）
    assert any(k == '心跳' for k in kinds), f'本场景应有心跳穿插: {kinds}\n{out}'
    assert kinds.index('工具调用') < kinds.index('心跳') < kinds.index('工具结果') < i统计, \
        f'心跳位置不对（只允许在空闲期）: {kinds}\n{out}'


# ---------------------------------------------------------------------------
# d：保活秒环境变量与下限（1/0 → 2；未设置 → 10；非法 → 10）
# ---------------------------------------------------------------------------
def test_保活秒环境变量与下限(tmp_path):
    # 一次进程内改 os.environ 逐档读取——避免 5 次「冷启动 + 导入 web服务器」把 60s 用例上限吃满
    src = r'''
导入 os
从 web服务器 导入 取SSE保活秒, 取SSE空闲超时秒

段落 主:
  os.environ["LH_SSE_KEEPALIVE_SEC"] = "2"
  打印 "二=" + 转字符串(取SSE保活秒())
  os.environ["LH_SSE_KEEPALIVE_SEC"] = "1"
  打印 "一=" + 转字符串(取SSE保活秒())
  os.environ["LH_SSE_KEEPALIVE_SEC"] = "0"
  打印 "零=" + 转字符串(取SSE保活秒())
  os.environ["LH_SSE_KEEPALIVE_SEC"] = ""
  打印 "空=" + 转字符串(取SSE保活秒())
  os.environ["LH_SSE_KEEPALIVE_SEC"] = "abc"
  打印 "乱=" + 转字符串(取SSE保活秒())
  os.environ["LH_SSE_IDLE_TIMEOUT_SEC"] = "3"
  打印 "兜底三=" + 转字符串(取SSE空闲超时秒())
  os.environ["LH_SSE_IDLE_TIMEOUT_SEC"] = ""
  打印 "兜底空=" + 转字符串(取SSE空闲超时秒())
主()
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'
    assert kv['二'] == '2', out
    assert kv['一'] == '2', f'保活秒 1 应被夹到 2\n{out}'
    assert kv['零'] == '2', f'保活秒 0 应被夹到 2\n{out}'
    assert kv['空'] == '10', f'未设置应默认 10\n{out}'
    assert kv['乱'] == '10', f'非法值应回默认 10\n{out}'
    assert kv['兜底三'] == '3', out
    assert kv['兜底空'] == '900', f'兜底默认应 900\n{out}'


# ---------------------------------------------------------------------------
# e：时间制兜底——超时先推「超时断开」心跳，再收场；不许静默收场
# ---------------------------------------------------------------------------
def test_空闲超时推可见心跳再收场(tmp_path):
    src = _BOOT + r'''
异步 段落 主程():
  设 键 为 "s1"
  设 闸门 为 备执行项(键)
  设 会话对象 为 新建会话("s1", ".")
  设 队列 为 新建 实时队列()
  设 套 为 新建 假套接字()
  设 发送器 为 造发送器(套)
  设 任务 为 创建任务(推流实现(发送器, 造载具(队列, 会话对象, 闸门, 键), 空))
  等待 异步睡眠(5)
  队列.关闭()
  等待 任务
  打印 "兜底秒=" + 转字符串(取SSE空闲超时秒())
  打印帧(套)
异步 运行 主程()
'''
    rc, out, kv = _run(src, tmp_path,
                       {'LH_SSE_KEEPALIVE_SEC': '10', 'LH_SSE_IDLE_TIMEOUT_SEC': '3'})
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'
    assert kv['兜底秒'] == '3', f'兜底秒未生效：{kv.get("兜底秒")}\n{out}'
    frames = json.loads(kv['帧表'])
    timeouts = []
    for text in frames:
        if text.startswith(': keepalive '):
            continue
        raw = text[len('data: '):].strip()
        if raw == '[DONE]':
            continue
        payload = json.loads(raw)
        if payload.get('种类') == '心跳' and payload.get('状态') == '超时断开':
            timeouts.append(payload)
    assert len(timeouts) == 1, f'超时应恰好补 1 帧可见心跳，实际 {len(timeouts)}\n{out}'
    assert int(timeouts[0].get('静默秒', 0)) >= 3, f'静默秒不实: {timeouts[0]}\n{out}'
    # 超时帧之后仍走正常收尾（统计 → 会话 → [DONE]），[DONE] 最后
    kinds = []
    for text in frames:
        if text.startswith(': keepalive '):
            kinds.append('注释')
            continue
        raw = text[len('data: '):].strip()
        if raw == '[DONE]':
            kinds.append('DONE')
            continue
        payload = json.loads(raw)
        kinds.append(payload.get('种类', '?'))
    assert kinds[-1] == 'DONE', f'超时后未收场: {kinds}\n{out}'
    assert kinds.count('DONE') == 1, out
    # 超时心跳必须出现在 [DONE] 之前
    assert kinds.index('心跳') < kinds.index('统计'), f'超时心跳位置不对: {kinds}\n{out}'


# ---------------------------------------------------------------------------
# f：/api/sessions/:id/queue 执行项补 最后心跳时刻 / 静默秒
# ---------------------------------------------------------------------------
def test_排队状态补最后心跳与静默秒(tmp_path):
    src = _BOOT + r'''
段落 主:
  设 键 为 "s1"
  设 闸门 为 备执行项(键)
  设 排 为 取排队状态(闸门, 空, 键)
  打印 "排队=" + 序列化JSON(排)
  设 空闸门 为 队建闸门(空)
  设 空排 为 取排队状态(空闸门, 空, "无执行")
  打印 "空执行=" + 转字符串(是字典(空排["执行"]))
主()
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'
    snap = json.loads(kv['排队'])
    ex = snap['执行']
    assert ex is not None, f'本场景应登记执行项: {snap}\n{out}'
    assert '最后心跳时刻' in ex and float(ex['最后心跳时刻']) > 0, \
        f'执行项缺 最后心跳时刻: {ex}\n{out}'
    assert '静默秒' in ex and float(ex['静默秒']) >= 0, \
        f'执行项缺 静默秒: {ex}\n{out}'
    # 既有键原样保留（只增不改）
    for key in ('编号', '文本', '阶段', '步号', '工具', '状态', '心跳年龄秒'):
        assert key in ex, f'既有执行项键被删: {key} {ex}\n{out}'
    # 无执行项时 执行 仍为空，不得因补键而崩
    assert kv['空执行'] == 'False', f'无执行项时执行应为空: {out}'


# ---------------------------------------------------------------------------
# 静态契约：两个环境变量与心跳帧/超时帧的关键字面都在
# ---------------------------------------------------------------------------
def test_静态契约():
    src = open(WEB, 'r', encoding='utf-8').read()
    for token in ('LH_SSE_KEEPALIVE_SEC', 'LH_SSE_IDLE_TIMEOUT_SEC',
                  ': keepalive ', '超时断开', '"种类": "心跳"'):
        assert token in src, f'缺少保活要素: {token}'
    # 收尾顺序固定：压缩 → 统计 → 审批 → 会话 → [DONE]（在 推流实现 尾段）
    tail = src[src.index('    # ---- 收尾帧 ----'):]
    tail = tail[:tail.index('异步 段落') if '异步 段落' in tail else len(tail)]
    order = [tail.index(t) for t in ('生成压缩事件', '编码SSE帧(统计帧)',
                                     '全部待审批', 'session_id', 'data: [DONE]')]
    assert order == sorted(order), '推流收尾顺序被改乱（压缩→统计→审批→会话→[DONE]）'


# ---------------------------------------------------------------------------
# b：心跳帧能被前端 handleFrame 消费，并喂看门狗（复用 T-0621 共用桩）
# ---------------------------------------------------------------------------
_CASES_JS = r'''
function sysText() {
  const root = document.getElementById('messages');
  return root.children.filter(c => String(c.className).indexOf('sys') >= 0)
    .map(r => String(r.textContent)).join('\n');
}
function armSend() {
  let stream = null;
  global.__lhSetFetcher(function (url, opts) {
    const body = opts && opts.body ? JSON.parse(opts.body) : {};
    global.__lhRequests.push(body);
    stream = global.__lhMakeSseStream([]);
    return Promise.resolve({ ok: true, status: 200, body: stream.body });
  });
  return () => stream;
}

const CASES = {
  async heartbeatFeedsWatchdog() {
    const getStream = armSend();
    const p = T.sendMessage('long tool');
    await sleep(20);
    const st = getStream();
    if (T.state().streaming !== true) throw new Error('流未进入 streaming 状态');
    // 距上一帧 29s：还没到 30s 阈值
    global.__lhAdvance(29000);
    // 服务端补一帧心跳（真实形状：种类/阶段/步号/工具/ts）
    st.push(global.__lhSseFrame({ '种类': '心跳', '阶段': '工具', '步号': 3,
      '工具': 'web_fetch', 'ts': 1796355179.195 }));
    await sleep(20);
    // 再推进 2s：距开流已 31s，但距心跳只有 2s —— 看门狗必须被喂住
    global.__lhAdvance(2000);
    T.checkStreamWatchdog();
    if (T.state().streaming !== true) {
      throw new Error('心跳未喂看门狗：31s 后被误判「连接断开」');
    }
    if (sysText().indexOf('连接可能已断开') >= 0) {
      throw new Error('心跳帧到达后仍出现断连提示: ' + sysText());
    }
    // 再静默 31s（距最后一帧心跳）→ T-0623 起不再「单方面自愈」：
    //   静默只允许出黄色提示 + 每 5s 探一次 /queue，连续 3 拍服务端空闲才收口。
    //   这里只推进一次巡检、探测结果未回，故必须仍是 streaming，且不许出现「已结束本轮」红字。
    global.__lhAdvance(31000);
    T.checkStreamWatchdog();
    if (T.state().streaming !== true) {
      throw new Error('静默 31s 被单方面收口（T-0623 红线：无空闲证据不得结束本轮）');
    }
    if (sysText().indexOf('连接可能已断开') >= 0) {
      throw new Error('未拿到服务端空闲证据就判「连接断开」: ' + sysText());
    }
    if (sysText().indexOf('没有收到新输出') < 0) {
      throw new Error('静默告警提示丢失（应出「已 N 秒没有收到新输出」黄提示）');
    }
  }
};
'''


def test_心跳帧喂前端看门狗(tmp_path):
    from tests.webui_harness import run_case
    rc, out, err = run_case(tmp_path, _CASES_JS, 'heartbeatFeedsWatchdog', tag='t0622')
    assert rc == 0, ('前端行为用例失败', out[-800:], err[-800:])
    assert 'CASE_OK' in out, out
