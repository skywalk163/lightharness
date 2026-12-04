# -*- coding: utf-8 -*-
"""T-0626：断线续流——切走/刷新后接上「正在跑的那一轮」（帧序号 + since 重放缓冲）。

现场：`abortActiveTurnForSwitch` 切走会话即 abort 客户端流，服务端按 T-0453 继续跑完；
切回来只能靠 /queue 轮询「消息数增长 → 整段重放历史」，看不到过程、也接不上正在
逐字输出的文本；刷新页面同理。

判据（对齐 hive/tasks/T-0626.md）：
  a. 收到 seq 1..5 后断开（客户端 gone），`?since=3` 只回 4 起，且 seq 严格递增、无重复；
  b. 一轮结束（[DONE] 已入缓冲）后保留期内 `?since=0` 可重放完整一轮（含 [DONE]），
     超过保留期回 410（内存有上限、过期必须认账，不许假装还能接）；
  c. 断线期间输出超过缓冲上限（先到先弃）→ 首帧 `{"种类":"流缺口","缺口":真}`，绝不假装连续；
  d. 缓冲按会话隔离：A 的 since 只拿 A 的帧，B 的重放里没有 A 的内容；
  e. 帧形状：每帧带 `id: <seq>` 且 seq 由缓冲分配（不是客户端/前端编的）。

实现约定（照 T-0622 的做法）：服务端用例走 `运行.py` 子进程 + 真 `流发送器` + 假套接字，
不调真模型、不真起 HTTP 服务；时间/上限相关用例把环境变量压到秒级/3 帧。
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
WEB = os.path.join(ROOT, 'src', 'web服务器.light')
STREAM = os.path.join(ROOT, 'src', '实时流.light')
TIMEOUT_SEC = 300


def _env(extra=None):
    """干净环境 + 兄弟仓路径；清掉宿主上的续流变量，避免串味。"""
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD',
                        'LH_STREAM_RETAIN_SEC', 'LH_STREAM_BUF_FRAMES',
                        'LH_STREAM_BUF_BYTES')}
    cand = os.path.join(ROOT, '..', 'light-merge')
    if os.path.isdir(cand):
        env.setdefault('LIGHT_MERGE', os.path.normpath(cand))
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
# 共用驱动骨架：真 流发送器 + 假套接字（可配「发到第 N 帧就断」）
# ---------------------------------------------------------------------------
_BOOT = r'''
从 实时流 导入 实时队列, 取或建会话流, 查会话流, 流帧缓冲
从 会话 导入 新建会话
从 HTTP服务端 导入 流发送器
从 内置核心字符串 导入 查找子串, 截取
从 JSON 导入 序列化JSON
从 web服务器 导入 推流实现, 续流实现, 处理续流, 投递流帧

类 假套接字:
  属性 收到 等于 空
  属性 剩余 等于 999999
  段落 构造(剩余): 
    设 己.收到 为 []
    设 己.剩余 为 剩余
  段落 send(数据):
    如果 己.剩余 <= 0:
      抛出 新建 错误("broken pipe：浏览器已断开")
    设 己.剩余 为 己.剩余 - 1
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

段落 帧序号表(帧表):
  设 结果 为 []
  遍历 文 之 帧表:
    设 行 为 截取(文, 0, 查找子串(文, "\n"))
    设 号 为 转整数(截取(行, 4, 长(行)))
    结果.追加(号)
  返回 结果

段落 造发送器(套):
  返回 新建 流发送器(["套接字": 套, "选择器": 空, "超时读取": 1])

段落 造载具(队列, 会话对象, 缓冲):
  返回 ["队列": 队列, "流帧缓冲": 缓冲, "统计帧": ["种类": "统计"], "压缩条数": 0, "会话": 会话对象]
'''


# ---------------------------------------------------------------------------
# a + e：切走（客户端第 5 帧后断）→ since=3 只回 4 起，seq 严格递增无重复
# ---------------------------------------------------------------------------
def test_切走后since只回增量且不重复(tmp_path):
    src = _BOOT + r'''
异步 段落 主程():
  设 标识 为 "s-a"
  设 缓冲 为 取或建会话流(标识)
  设 忽略开 为 缓冲.开轮()
  设 会话对象 为 新建会话(标识, ".")
  设 队列 为 新建 实时队列()
  设 套 为 新建 假套接字(5)
  设 任务 为 创建任务(推流实现(造发送器(套), 造载具(队列, 会话对象, 缓冲), 空))
  设 i 为 1
  当 i <= 8:
    设 忽略投 为 队列.投递(["i": i])
    等待 异步睡眠(0.02)
    设 i 为 i + 1
  队列.关闭()
  等待 任务
  打印 "首段帧表=" + 序列化JSON(取帧列表(套))
  打印 "首段序号=" + 序列化JSON(帧序号表(取帧列表(套)))
  打印 "首段句数=" + 转字符串(长(套.收到))
  设 套2 为 新建 假套接字(999999)
  等待 续流实现(造发送器(套2), ["流帧缓冲": 缓冲, "续流起点": 3], 空)
  打印 "续流帧表=" + 序列化JSON(取帧列表(套2))
  打印 "续流序号=" + 序列化JSON(帧序号表(取帧列表(套2)))
  打印 "缓冲条数=" + 转字符串(缓冲.条目数())
  打印 "已结束=" + 转字符串(缓冲.是否结束())
异步 运行 主程()
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'

    first = json.loads(kv['首段帧表'])
    first_ids = json.loads(kv['首段序号'])
    assert first_ids == [1, 2, 3, 4, 5], f'首段序号应 1..5（第 5 帧后断）：{first_ids}\n{out}'
    for text in first:
        assert text.startswith('id: '), f'帧缺 id 行：{text!r}\n{out}'
        assert '\ndata: ' in text and text.endswith('\n\n'), f'非法 SSE 帧：{text!r}\n{out}'

    replay = json.loads(kv['续流帧表'])
    replay_ids = json.loads(kv['续流序号'])
    # 只回 since+1 起：起点 3 → 第一帧必须是 4，绝不把 1..3 再发一遍
    assert replay_ids[0] == 4, f'since=3 应从 seq 4 起，实际 {replay_ids}\n{out}'
    assert replay_ids == sorted(set(replay_ids)), f'续流 seq 不递增或有重复：{replay_ids}\n{out}'
    # 断线期间服务端继续跑的 6/7/8 与收尾帧都在
    assert 6 in replay_ids and 8 in replay_ids, f'断线期间的帧没接上：{replay_ids}\n{out}'
    assert any(t.strip().endswith('data: [DONE]') for t in replay), f'续流缺 [DONE]：{replay}\n{out}'
    bodies = [t.split('\ndata: ', 1)[1].strip() for t in replay if '\ndata: ' in t]
    assert '{"i": 6}' in bodies, f'续流没拿到断线后的第 6 帧：{bodies}\n{out}'
    assert '{"i": 1}' not in bodies, f'续流重放了已确认的 1..3：{bodies}\n{out}'
    # 缓冲条数 = 8 帧 + 统计 + 会话 + [DONE]
    assert int(kv['缓冲条数']) >= 9, f'断线后帧没继续进缓冲：{kv.get("缓冲条数")}\n{out}'
    assert kv['已结束'] == 'True', f'一轮结束后缓冲未标结束：{out}'


# ---------------------------------------------------------------------------
# b：一轮结束后保留期内可重放（含 [DONE]）；超过保留期 410
# ---------------------------------------------------------------------------
def test_结束后保留期可重放_过期回410(tmp_path):
    src = _BOOT + r'''
异步 段落 主程():
  设 标识 为 "s-b"
  设 缓冲 为 取或建会话流(标识)
  设 忽略开 为 缓冲.开轮()
  设 i 为 1
  当 i <= 3:
    设 忽略投 为 投递流帧(缓冲, ["i": i])
    设 i 为 i + 1
  设 忽略终 为 投递流帧(缓冲, "[DONE]")
  设 忽略标 为 缓冲.标记结束(时间戳())
  设 响 为 处理续流(标识, "since=0")
  打印 "保留期内状态=" + 转字符串(响["状态"])
  如果 响["状态"] == 200:
    设 套 为 新建 假套接字(999999)
    等待 续流实现(造发送器(套), 响["载具"], 响["服务"])
    打印 "重放帧表=" + 序列化JSON(取帧列表(套))
    打印 "重放序号=" + 序列化JSON(帧序号表(取帧列表(套)))
  等待 异步睡眠(2)
  设 响2 为 处理续流(标识, "since=0")
  打印 "过期状态=" + 转字符串(响2["状态"])
  设 响3 为 处理续流("根本没这个会话", "since=0")
  打印 "陌生会话状态=" + 转字符串(响3["状态"])
  设 响4 为 处理续流(标识, "since=2")
  打印 "过期带since状态=" + 转字符串(响4["状态"])
异步 运行 主程()
'''
    rc, out, kv = _run(src, tmp_path, {'LH_STREAM_RETAIN_SEC': '1'})
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'
    assert kv.get('保留期内状态') == '200', f'保留期内应可重放：{kv}\n{out}'
    ids = json.loads(kv['重放序号'])
    assert ids == [1, 2, 3, 4], f'重放序号应为 1..4（含 [DONE]）：{ids}\n{out}'
    frames = json.loads(kv['重放帧表'])
    assert frames[-1].strip().endswith('data: [DONE]'), f'重放最后一帧应是 [DONE]：{frames}\n{out}'
    assert kv.get('过期状态') == '410', f'超保留期应 410：{kv}\n{out}'
    assert kv.get('过期带since状态') == '410', f'超保留期带 since 也应 410：{kv}\n{out}'
    assert kv.get('陌生会话状态') == '410', f'无缓冲会话应 410：{kv}\n{out}'


# ---------------------------------------------------------------------------
# c：断线期间输出超过缓冲上限 → 首帧 流缺口 明确认账
# ---------------------------------------------------------------------------
def test_缓冲挤出时首帧明示缺口(tmp_path):
    src = _BOOT + r'''
异步 段落 主程():
  设 标识 为 "s-c"
  设 缓冲 为 取或建会话流(标识)
  设 忽略开 为 缓冲.开轮()
  设 i 为 1
  当 i <= 5:
    设 忽略投 为 投递流帧(缓冲, ["i": i])
    设 i 为 i + 1
  设 忽略标 为 缓冲.标记结束(时间戳())
  打印 "条数=" + 转字符串(缓冲.条目数())
  打印 "最早=" + 转字符串(缓冲.取后(0)["首号"])
  设 套 为 新建 假套接字(999999)
  等待 续流实现(造发送器(套), ["流帧缓冲": 缓冲, "续流起点": 0], 空)
  打印 "续流帧表=" + 序列化JSON(取帧列表(套))
异步 运行 主程()
'''
    rc, out, kv = _run(src, tmp_path, {'LH_STREAM_BUF_FRAMES': '3'})
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'
    assert kv.get('条数') == '3', f'上限 3 帧没生效：{kv}\n{out}'
    assert kv.get('最早') == '3', f'挤出后最早应是 3：{kv}\n{out}'
    frames = json.loads(kv['续流帧表'])
    head = frames[0]
    assert 'data: ' in head and '流缺口' in head, f'缺口首帧缺失：{frames}\n{out}'
    gap = json.loads(head.split('data: ', 1)[1].strip())
    assert gap.get('缺口') is True, f'缺口帧未标 缺口:真：{gap}\n{out}'
    assert gap.get('最早') == 3, f'缺口帧未给出最早可用序号：{gap}\n{out}'
    assert '{"i": 1}' not in ''.join(frames), f'缺口时不该假装拿到已丢弃的帧：{frames}\n{out}'


# ---------------------------------------------------------------------------
# d：缓冲按会话隔离——A 的 since 只拿 A，B 的重放里没有 A 的字
# ---------------------------------------------------------------------------
def test_续流缓冲按会话隔离(tmp_path):
    src = _BOOT + r'''
异步 段落 主程():
  设 甲 为 取或建会话流("s-a")
  设 乙 为 取或建会话流("s-b")
  设 忽略1 为 投递流帧(甲, ["字": "甲内容"])
  设 忽略2 为 投递流帧(乙, ["字": "乙内容"])
  设 忽略3 为 投递流帧(甲, ["字": "甲二段"])
  设 忽略标甲 为 甲.标记结束(时间戳())
  设 忽略标乙 为 乙.标记结束(时间戳())
  打印 "不同对象=" + 转字符串(甲 != 乙)
  设 套甲 为 新建 假套接字(999999)
  等待 续流实现(造发送器(套甲), ["流帧缓冲": 甲, "续流起点": 0], 空)
  打印 "甲帧=" + 序列化JSON(取帧列表(套甲))
  设 套乙 为 新建 假套接字(999999)
  等待 续流实现(造发送器(套乙), ["流帧缓冲": 乙, "续流起点": 0], 空)
  打印 "乙帧=" + 序列化JSON(取帧列表(套乙))
  打印 "查甲=" + 转字符串(查会话流("s-a") != 空)
  打印 "查无=" + 转字符串(查会话流("s-c") == 空)
异步 运行 主程()
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'
    assert kv.get('不同对象') == 'True', f'两会话不该共用缓冲：{out}'
    ja, jb = kv['甲帧'], kv['乙帧']
    assert '甲内容' in ja and '甲二段' in ja, f'A 的重放缺自己的帧：{ja}\n{out}'
    assert '乙内容' not in ja, f'A 的重放串进了 B 的帧：{ja}\n{out}'
    assert '乙内容' in jb and '甲' not in jb, f'B 的重放串进了 A 的帧：{jb}\n{out}'
    assert kv.get('查甲') == 'True' and kv.get('查无') == 'True', out


# ---------------------------------------------------------------------------
# 静态：路由必须先于通用 <id> 匹配，且帧文本统一带 id 行
# ---------------------------------------------------------------------------
def test_路由与帧形状静态约束():
    web = open(WEB, encoding='utf-8').read()
    stream = open(STREAM, encoding='utf-8').read()
    assert '"/stream"' in web and '处理续流' in web, '续流端点未接进路由'
    idx_stream = web.index('路径.查找("/stream")')
    idx_detail = web.index('如果 方法 == "GET" 且 路径.查找("/api/sessions/") == 0:')
    assert idx_stream < idx_detail, '续流路由必须在通用 <id> 匹配之前（否则被详情吞掉）'
    assert '从 实时流 导入 帧转SSE文本' in web, '续流缓冲未接入 web服务器'
    # 处理续流 是模块级段落，服务 是 Web服务端 实例、没有这个方法。写成 服务.处理续流(...)
    # 能编译过、模块级直调也过，但真实 HTTP 一律 RemoteDisconnected（T-0626 冒烟实测）。
    assert '服务.处理续流(' not in web, '续流端点必须在模块级裸名调用（服务 是实例，没有该方法）'
    assert '处理续流(URL解码(流尾段)' in web, '路由未裸名调用 处理续流'
    assert '响应["流响应"] 为 续流实现' in web, '续流端点未挂流式响应'
    assert '段落 投递(帧):' in stream and '"id: "' in stream, '帧未带 id: <seq> 行'
    assert '上限帧' in stream and '上限字节' in stream, '缓冲缺少双硬上限'
    assert '清理过期流' in stream, '缺少过期清理（内存不许无界增长）'
