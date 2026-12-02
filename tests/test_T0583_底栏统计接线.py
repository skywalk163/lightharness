# -*- coding: utf-8 -*-
"""T-0583 回归：底栏「没有数」的三条根因。

背景（现场）：
  - T-0581 新增 webui/statusbar-format.js，但没进静态路由白名单 → 浏览器 404 →
    window.LHStatusFormat 缺失 → renderStatusbar 写完「轮/步」后抛错，
    段②③ 永远停在「—」，三段弹层点开也是空的；
  - 统计帧只在整轮收尾推一次 → 轮内/被看门狗掐断时底栏没数；
  - 流式路径不写 最近统计模型 → 上下文窗口回落 32768，1M 模型显示 15%。

这里锁四件事：
  1. GET /statusbar-format.js 必须 200（处理静态 与 入口 GET 两处都要接线）；
  2. 事件折叠能给出 累计/本轮四桶 + 轮次/步数（中途帧与恢复种子共用同一口径）；
  3. 时补计量帧 用折叠值覆盖计量器，但不动 上下文窗口/花费 等既有键；
  4. 输出速度：chunk 时间被上游压扁时测不到 → 输出速度为空（T-0611 起不许拿模型用时兜底，前端显示 —）。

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


def _run(src, tmp_path):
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
    return p.returncode, p.stdout + p.stderr, kv


BOOT = '''
从 会话细节 导入 时从事件算时序, 时补计量帧
'''

APPEND = '''
段落 追加(表, 类型, 序号, 时刻, 数据):
  列表追加(表, ["类型": 类型, "序号": 序号, "时间": 时刻, "数据": 数据])
段落 追加助手(表, 序号, 时刻, 轮, 步, 输入, 输出, 缓存读):
  列表追加(表, ["类型": "assistant/message", "序号": 序号, "时间": 时刻,
    "数据": ["turn": 轮, "step": 步,
      "用量": ["输入": 输入, "输出": 输出, "缓存读": 缓存读, "缓存写": 0, "推理": 0]]])
'''


def test_静态路由必须放行_statusbar_format():
    src = open(os.path.join(ROOT, "src", "web服务器.light"), encoding="utf-8").read()
    assert '路径 == "/statusbar-format.js"' in src, "入口 GET 路由白名单缺少 statusbar-format.js"
    assert '设 文件名 为 "statusbar-format.js"' in src, "处理静态 缺少 statusbar-format.js 分支"


def test_前端必须先加载格式化模块再加载_app():
    html = open(os.path.join(ROOT, "webui", "index.html"), encoding="utf-8").read()
    i_fmt = html.find("statusbar-format.js")
    i_app = html.find("app.js")
    assert i_fmt > 0 and i_app > 0
    assert i_fmt < i_app, "statusbar-format.js 必须先于 app.js 加载（app.js 依赖 window.LHStatusFormat）"


def test_事件折叠给出累计与本轮四桶(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 100.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 102.0, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "a"]])
追加助手(表, 3, 104.0, 1, 1, 1000, 40, 200)
追加(表, "step/start", 4, 104.5, ["turn": 1, "step": 2])
追加(表, "assistant/chunk", 5, 106.0, ["turn": 1, "step": 2, "chunk": ["type": "text-delta", "text": "b"]])
追加助手(表, 6, 110.0, 1, 2, 1200, 60, 300)
追加(表, "step/start", 7, 120.0, ["turn": 2, "step": 1])
追加(表, "assistant/chunk", 8, 124.0, ["turn": 2, "step": 1, "chunk": ["type": "text-delta", "text": "c"]])
追加助手(表, 9, 124.02, 2, 1, 1500, 152, 800)
设 时序 为 时从事件算时序(表)
打印("最大轮次=" + 转字符串(时序["最大轮次"]))
打印("末轮步数=" + 转字符串(时序["末轮步数"]))
打印("累计输入=" + 转字符串(时序["累计输入"]))
打印("累计输出=" + 转字符串(时序["累计输出"]))
打印("累计缓存读=" + 转字符串(时序["累计缓存读"]))
打印("本轮输入=" + 转字符串(时序["本轮输入"]))
打印("本轮输出=" + 转字符串(时序["本轮输出"]))
打印("最近占用=" + 转字符串(时序["最近占用"]))
打印("速度=" + 转字符串(时序["输出速度"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, out
    assert kv.get('最大轮次') == '2'
    assert kv.get('末轮步数') == '1'
    assert kv.get('累计输入') == '3700'
    assert kv.get('累计输出') == '252'
    assert kv.get('累计缓存读') == '1300'
    assert kv.get('本轮输入') == '1500'
    assert kv.get('本轮输出') == '152'
    assert kv.get('最近占用') == '2300'
    # 正常流式：252 / (2+4+0.02) ≈ 41.9，不许出现几万
    assert 0 < float(kv['速度']) < 200, kv['速度']


def test_时间戳被压扁时速度为空(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 120.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 124.0, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "c"]])
追加助手(表, 3, 124.02, 1, 1, 1500, 152, 800)
设 时序 为 时从事件算时序(表)
打印("速度空=" + 转字符串(时序["输出速度"] == 空))
打印("模型用时=" + 转字符串(时序["模型用时秒"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, out
    # 解码窗口 0.02s 相对 4.02s 的模型用时被压扁 → 测不到（前端显示 —），
    # 不许再用「模型用时」冒充真实解码窗口算出 37.8 tok/s 这种整步平均值。
    assert kv['速度空'] == 'True', kv
    assert abs(float(kv['模型用时']) - 4.02) < 1e-6, kv


def test_时补计量帧_折叠值覆盖计量器_但不动窗口与花费(tmp_path):
    src = BOOT + APPEND + '''
设 表 为 []
追加(表, "step/start", 1, 100.0, ["turn": 1, "step": 1])
追加(表, "assistant/chunk", 2, 102.0, ["turn": 1, "step": 1, "chunk": ["type": "text-delta", "text": "a"]])
追加助手(表, 3, 104.0, 1, 1, 1000, 40, 200)
追加(表, "step/start", 4, 105.0, ["turn": 2, "step": 1])
追加(表, "assistant/chunk", 5, 106.0, ["turn": 2, "step": 1, "chunk": ["type": "text-delta", "text": "b"]])
追加助手(表, 6, 110.0, 2, 1, 1500, 152, 800)
设 时序 为 时从事件算时序(表)
设 统计 为 ["种类": "统计", "累计输入": 999, "累计输出": 1, "累计缓存读": 0, "累计缓存写": 0,
  "累计总": 999, "花费": 0.5, "轮次数": 1, "步数": 1, "本轮输入": 1, "本轮输出": 1,
  "本轮缓存读": 0, "本轮缓存写": 0, "上下文窗口": 1000000, "上下文占用": 2300, "上下文使用率": 0.23]
设 帧 为 时补计量帧(统计, 时序, 字典(), ["累计输入": 999, "累计输出": 1, "累计缓存读": 0, "累计缓存写": 0])
打印("累计输入=" + 转字符串(帧["累计输入"]))
打印("累计总=" + 转字符串(帧["累计总"]))
打印("轮次=" + 转字符串(帧["轮次数"]))
打印("步数=" + 转字符串(帧["步数"]))
打印("窗口=" + 转字符串(帧["上下文窗口"]))
打印("花费=" + 转字符串(帧["花费"]))
打印("使用率=" + 转字符串(帧["上下文使用率"]))
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, out
    assert kv.get('累计输入') == '2500'
    assert kv.get('累计总') == '2692'
    # 轮次数 保持计量器口径（发起过几次请求）；续跑时模型侧 turn 仍从 1 数，不能被覆盖
    assert kv.get('轮次') == '1'
    assert kv.get('步数') == '1'
    assert kv.get('窗口') == '1000000', "窗口键不许被覆盖"
    assert kv.get('花费') == '0.5'
    assert abs(float(kv['使用率']) - 0.23) < 1e-9
