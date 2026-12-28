# -*- coding: utf-8 -*-
"""T-1366 判据：压缩触发阈值对齐 rc.1（去输出预留 0.9/32768 headroom、摘要上限与最小输出校验、同路由沿用 reasoningEffort）。

覆盖：
  1) 压触发阈值 公式三组窗口（1M→943718、200k→167232、32768 回退 29491 且配置错误非空）+ 显式 0.75 兼容。
  2) 压缩配置解析：默认 0.9/32768/65536/min(16384,上限)；非法回落带错误；显式 headroom 时摘要上限跟随；
     摘要最小输出越界回落；小窗口配置错误。
  3) 摘要预算与校验：小窗口 拟合上限<最小输出 → 配置错误非空、造模型摘要器返回空走确定性拼接、状态可见错误；
     正常窗口不报错。
  4) 摘要请求参数：桩客户端记录选项 → maxTokens=拟合上限、同路由 reasoningEffort 与主请求一致、
     主请求未设时选项不含 reasoningEffort 键、不修改原选项。
  5) 不变量：超阈值含 tool/result 长文本历史 → 检查并压缩详情 压缩了=真 且 tool/result 原文未被改写。
  6) 压判断触发 与 压缩管理器.阈值token() 对同一配置给出相同阈值。
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 120

_POLLUTING_ENV = (
    'HARNESS_ROOT', 'HARNESS_CWD',
    'HARNESS_MODEL_CONTEXT_WINDOW',
    'HARNESS_COMPACTION_THRESHOLD_RATIO',
    'HARNESS_COMPACTION_KEEP_COUNT',
    'HARNESS_COMPACTION_RETAIN_RATIO',
    'HARNESS_COMPACTION_HEADROOM_TOKENS',
    'HARNESS_COMPACTION_SUMMARY_TOKENS',
    'HARNESS_COMPACTION_MIN_SUMMARY_TOKENS',
    'HARNESS_COMPACTION_THRESHOLD',
    'HARNESS_COMPACTION_KEEP_ROUNDS',
    'HARNESS_COMPACTION_MODEL_SUMMARY',
)


def _find_repo(env_name, dir_name):
    cands = []
    explicit = os.environ.get(env_name, '')
    if explicit:
        cands.append(explicit)
    here = ROOT
    for _ in range(6):
        here = os.path.dirname(here)
        if not here or here == os.path.dirname(here):
            break
        cands.append(os.path.join(here, dir_name))
        cands.append(os.path.join(here, 'duan-light-merge', dir_name))
    cands.append('/home/skywalk/dswork/' + dir_name)
    for c in cands:
        if c and os.path.isdir(c):
            return os.path.normpath(c)
    return ''


def _run(src, tmp_path, extra_env=None):
    f = tmp_path / 'driver.light'
    f.write_text(src, encoding='utf-8')
    env = {k: v for k, v in os.environ.items() if k not in _POLLUTING_ENV}
    for key, repo in (('LIGHTPLUGIN', 'lightplugin'), ('LIGHT_MERGE', 'light-merge')):
        found = _find_repo(key, repo)
        if found:
            env[key] = found
        else:
            env.pop(key, None)
    if extra_env:
        env.update(extra_env)
    env['PYTHONIOENCODING'] = 'utf-8'
    env.setdefault('HARNESS_SANDBOX_MODE', 'danger-full-access')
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


def _ok(src, tmp_path, extra_env=None):
    rc, out, kv = _run(src, tmp_path, extra_env)
    assert rc == 0, ('驱动失败 rc=%s\n%s' % (rc, out[-3000:]))
    return kv


# --------------------------------------------------------------------------- #
# 1. 阈值公式与默认
# --------------------------------------------------------------------------- #
def test_压触发阈值三组窗口与显式兼容(tmp_path):
    src = """
从 压缩策略 导入 压触发阈值
设 大 为 压触发阈值(1048576)
设 中 为 压触发阈值(200000)
设 小 为 压触发阈值(32768)
设 显 为 压触发阈值(1048576, 0.75, 200000)
设 显二 为 压触发阈值(40000, 0.75, 32768)
打印 "大阈值=" + 转字符串(大["阈值token"])
打印 "大错误空=" + 转字符串(大["配置错误"] == "")
打印 "中阈值=" + 转字符串(中["阈值token"])
打印 "小阈值=" + 转字符串(小["阈值token"])
打印 "小错误非空=" + 转字符串(小["配置错误"] != "")
打印 "显阈值=" + 转字符串(显["阈值token"])
打印 "显二阈值=" + 转字符串(显二["阈值token"])
"""
    kv = _ok(src, tmp_path)
    assert kv['大阈值'] == '943718', kv
    assert kv['大错误空'] == 'True', kv
    assert kv['中阈值'] == '167232', kv
    assert kv['小阈值'] == '29491', kv
    assert kv['小错误非空'] == 'True', kv
    assert kv['显阈值'] == '786432', ('1048576×0.75=786432 < 1048576-200000=847616', kv)
    assert kv['显二阈值'] == '7232', ('40000×0.75=30000 > 40000-32768=7232', kv)


# --------------------------------------------------------------------------- #
# 2. 配置解析
# --------------------------------------------------------------------------- #
_CFG_DRIVER = """
从 压缩E5 导入 压缩配置解析
设 配 为 压缩配置解析()
打印 "比例=" + 转字符串(配["阈值比例"])
打印 "余量=" + 转字符串(配["预留余量"])
打印 "上限=" + 转字符串(配["摘要上限"])
打印 "最小=" + 转字符串(配["摘要最小输出"])
打印 "错误空=" + 转字符串(配["配置错误"] == "")
打印 "错误含余量=" + 转字符串(配["配置错误"].包含("headroomTokens"))
打印 "保留比例=" + 转字符串(配["保留比例"])
"""


def test_压缩配置解析默认与非法回落(tmp_path):
    kv = _ok(_CFG_DRIVER, tmp_path)
    assert kv['比例'] == '0.9', kv
    assert kv['余量'] == '32768', kv
    assert kv['上限'] == '65536', kv
    assert kv['最小'] == '16384', kv
    # 缺省窗口 32768 与缺省余量 32768 相等 → 按设计记 headroom 配置错误（不崩，触发阈值回退）
    assert kv['错误含余量'] == 'True', kv
    assert kv['保留比例'] == '0.2', kv

    # 阈值比例非法 → 回落 0.9 并记错误
    kv = _ok(_CFG_DRIVER, tmp_path, {'HARNESS_COMPACTION_THRESHOLD_RATIO': '1.5'})
    assert kv['比例'] == '0.9', kv
    assert kv['错误空'] == 'False', kv

    # 预留余量非法（非纯数字 / 0）→ 回落 32768 并记错误
    for bad in ('abc', '0', '-100'):
        kv = _ok(_CFG_DRIVER, tmp_path, {'HARNESS_COMPACTION_HEADROOM_TOKENS': bad})
        assert kv['余量'] == '32768', (bad, kv)
        assert kv['错误空'] == 'False', (bad, kv)

    # 摘要上限显式 → 最小输出默认 min(16384, 上限)
    kv = _ok(_CFG_DRIVER, tmp_path, {'HARNESS_MODEL_CONTEXT_WINDOW': '131072', 'HARNESS_COMPACTION_SUMMARY_TOKENS': '4096'})
    assert kv['上限'] == '4096', kv
    assert kv['最小'] == '4096', kv
    assert kv['错误空'] == 'True', kv

    # 显式 headroom 时摘要上限跟随 headroom
    kv = _ok(_CFG_DRIVER, tmp_path, {'HARNESS_MODEL_CONTEXT_WINDOW': '131072', 'HARNESS_COMPACTION_HEADROOM_TOKENS': '8192'})
    assert kv['余量'] == '8192', kv
    assert kv['上限'] == '8192', kv
    assert kv['最小'] == '8192', kv
    assert kv['错误空'] == 'True', kv

    # 摘要上限显式优先于显式 headroom
    kv = _ok(_CFG_DRIVER, tmp_path, {
        'HARNESS_MODEL_CONTEXT_WINDOW': '131072',
        'HARNESS_COMPACTION_HEADROOM_TOKENS': '8192',
        'HARNESS_COMPACTION_SUMMARY_TOKENS': '2048',
    })
    assert kv['上限'] == '2048', kv
    assert kv['最小'] == '2048', kv

    # 摘要最小输出 > 摘要上限 → 回落并记错误
    kv = _ok(_CFG_DRIVER, tmp_path, {
        'HARNESS_COMPACTION_SUMMARY_TOKENS': '4096',
        'HARNESS_COMPACTION_MIN_SUMMARY_TOKENS': '9999',
    })
    assert kv['最小'] == '4096', kv
    assert kv['错误空'] == 'False', kv

    # 窗口 <= 预留余量 → 配置错误
    kv = _ok(_CFG_DRIVER, tmp_path, {'HARNESS_MODEL_CONTEXT_WINDOW': '32768'})
    assert kv['错误空'] == 'False', kv
    assert kv['错误含余量'] == 'True', kv


# --------------------------------------------------------------------------- #
# 3. 摘要预算与校验（小窗口错误 → 造模型摘要器空 → 确定性拼接）
# --------------------------------------------------------------------------- #
_STUB_CLIENT = """
类 假客户端:
  属性 调用次数 等于 0
  属性 最后选项 等于 空
  段落 对话响应(消息表, 选项表, 工具表, 增量回调 = 空):
    己.调用次数 为 己.调用次数 + 1
    己.最后选项 为 选项表
    返回 [["type": "text", "text": 造摘要指令()]]
"""


def test_小窗口摘要预算错误与确定性回落(tmp_path):
    src = """
从 会话 导入 新建会话
从 消息 导入 造用户消息, 造文本块
从 压缩 导入 压缩管理器, 压缩到最近
从 代理 导入 造模型摘要器
从 压缩摘要器 导入 造摘要指令
""" + _STUB_CLIENT + """
设 会话对象 为 新建会话("rc1budget", ".")
设 小管理 为 新建 压缩管理器(会话对象, ["上下文窗口": 32768, "阈值比例": 0.9])
设 小预算 为 小管理.摘要输出预算()
打印 "小拟合=" + 转字符串(小预算["拟合上限"])
打印 "小错非空=" + 转字符串(小预算["配置错误"] != "")
打印 "小错含提示=" + 转字符串(小预算["配置错误"].包含("headroomTokens") 且 小预算["配置错误"].包含("minSummaryTokens"))
设 小状态 为 小管理.状态()
打印 "状态可见错=" + 转字符串(小状态["摘要配置错误"] != "")
设 客户端对象 为 新建 假客户端()
设 小摘要器 为 造模型摘要器(客户端对象, 会话对象, ["压缩配置": ["上下文窗口": 32768, "阈值比例": 0.9]], 小预算)
打印 "小摘要器空=" + 转字符串(小摘要器 == 空)
设 小摘要器三参 为 造模型摘要器(客户端对象, 会话对象, ["压缩配置": ["上下文窗口": 32768, "阈值比例": 0.9]])
打印 "三参摘要器空=" + 转字符串(小摘要器三参 == 空)

设 正常管理 为 新建 压缩管理器(会话对象, ["上下文窗口": 131072, "阈值比例": 0.9])
设 正常预算 为 正常管理.摘要输出预算()
打印 "正常拟合=" + 转字符串(正常预算["拟合上限"])
打印 "正常错空=" + 转字符串(正常预算["配置错误"] == "")
设 正常摘要器 为 造模型摘要器(客户端对象, 会话对象, ["k": "v"], 正常预算)
打印 "正常摘要器非空=" + 转字符串(正常摘要器 != 空)

设 会话二 为 新建会话("rc1fallback", ".")
设 i 为 0
当 i < 6:
  会话二.记录事件("user/message", 造用户消息([造文本块("旧折叠内容" + 转字符串(i))]))
  设 i 为 i + 1
设 返回消息表 为 压缩到最近(会话二, 2, 小摘要器)
设 有检查点 为 假
设 来源 为 "无"
遍历 记录 之 会话二.汇集全部事件():
  如果 记录.包含("摘要来源"):
    设 来源 为 记录["摘要来源"]
  如果 记录.包含("来源事件序号"):
    设 有检查点 为 真
打印 "回落有检查点=" + 转字符串(有检查点)
打印 "回落来源=" + 来源
打印 "小客户端调用=" + 转字符串(客户端对象.调用次数)
"""
    kv = _ok(src, tmp_path)
    assert kv['小拟合'] == '3277', ('W=32768 回退阈值 29491，可用 3277', kv)
    assert kv['小错非空'] == 'True', kv
    assert kv['小错含提示'] == 'True', ('配置错误应说明触发线/可用摘要输出/最小输出并给出调参提示', kv)
    assert kv['状态可见错'] == 'True', kv
    assert kv['小摘要器空'] == 'True', '预算配置错误时造模型摘要器应直接返回空'
    assert kv['三参摘要器空'] == 'True', '三参带压缩配置同样走预算校验'
    assert kv['正常拟合'] == '32768', kv
    assert kv['正常错空'] == 'True', kv
    assert kv['正常摘要器非空'] == 'True', kv
    assert kv['回落有检查点'] == 'True', kv
    assert kv['回落来源'] == 'deterministic', '摘要器为空应回落确定性拼接'
    assert kv['小客户端调用'] == '0', '配置错误不得发起模型摘要请求'


# --------------------------------------------------------------------------- #
# 4. 摘要请求参数：maxTokens=拟合上限、同路由沿用 reasoningEffort、不改原选项
# --------------------------------------------------------------------------- #
def test_摘要请求选项参数(tmp_path):
    src = """
从 会话 导入 新建会话
从 消息 导入 造用户消息, 造文本块
从 压缩 导入 压缩管理器, 压缩到最近
从 代理 导入 造模型摘要器
从 压缩摘要器 导入 造摘要指令
""" + _STUB_CLIENT + """
设 会话对象 为 新建会话("rc1opts", ".")
设 i 为 0
当 i < 6:
  会话对象.记录事件("user/message", 造用户消息([造文本块("折叠内容" + 转字符串(i))]))
  设 i 为 i + 1
设 管理 为 新建 压缩管理器(会话对象, ["上下文窗口": 1048576, "阈值比例": 0.9])
设 预算 为 管理.摘要输出预算()
打印 "大预算拟合=" + 转字符串(预算["拟合上限"])
设 客户端对象 为 新建 假客户端()
设 原选项 为 ["reasoningEffort": "high", "k": "v"]
设 摘要器 为 造模型摘要器(客户端对象, 会话对象, 原选项, 预算)
压缩到最近(会话对象, 2, 摘要器)
设 收到 为 客户端对象.最后选项
打印 "调用次数=" + 转字符串(客户端对象.调用次数)
打印 "最大=" + 转字符串(收到["maxTokens"])
打印 "力度=" + 转字符串(收到["reasoningEffort"])
打印 "键透传=" + 转字符串(收到["k"] == "v")
打印 "原无最大=" + 转字符串(原选项.包含("maxTokens") == 假)
打印 "原力度不变=" + 转字符串(原选项["reasoningEffort"] == "high")

设 会话二 为 新建会话("rc1opts2", ".")
设 j 为 0
当 j < 6:
  会话二.记录事件("user/message", 造用户消息([造文本块("折叠内容二" + 转字符串(j))]))
  设 j 为 j + 1
设 客户端二 为 新建 假客户端()
设 原选项二 为 ["k": "v"]
设 摘要器二 为 造模型摘要器(客户端二, 会话二, 原选项二, 预算)
压缩到最近(会话二, 2, 摘要器二)
设 收到二 为 客户端二.最后选项
打印 "无力度键=" + 转字符串(收到二.包含("reasoningEffort") == 假)
打印 "二最大=" + 转字符串(收到二["maxTokens"])
"""
    kv = _ok(src, tmp_path)
    assert kv['大预算拟合'] == '65536', ('1M 窗口触发线 943718，可用空间 104858 ≥ 摘要上限 65536', kv)
    assert kv['调用次数'] == '1', kv
    assert kv['最大'] == '65536', 'maxTokens 应明确写拟合上限'
    assert kv['力度'] == 'high', '同路由应沿用主请求 reasoningEffort'
    assert kv['键透传'] == 'True', kv
    assert kv['原无最大'] == 'True', '不得修改原选项'
    assert kv['原力度不变'] == 'True', kv
    assert kv['无力度键'] == 'True', '主请求未设 reasoningEffort 时摘要选项不得带该键'
    assert kv['二最大'] == '65536', kv


# --------------------------------------------------------------------------- #
# 5. 不变量：到达压缩线不修剪工具结果（tool/result 文本前缀/原文不变）
# --------------------------------------------------------------------------- #
def test_不变量_不修剪工具结果(tmp_path):
    old_text = '旧长文前缀' + ('旧内容甲' * 1600)
    tool_text = '工具长文本前缀' + ('工具结果乙' * 1600)
    recent_text = '近期内容丙' * 160
    src = """
从 会话 导入 新建会话
从 消息 导入 造用户消息, 造文本块, 造助手消息, 造工具调用块, 造工具结果消息
从 压缩 导入 压缩管理器
设 会话对象 为 新建会话("rc1inv", ".")
会话对象.记录事件("user/message", 造用户消息([造文本块("__OLD__")]))
会话对象.记录事件("assistant/message", ["消息": 造助手消息([造文本块("调用前文字"), 造工具调用块("call-rc1", "读文件", "{}")], "dsh", "deepseek-chat")])
会话对象.记录事件("tool/result", ["消息": 造工具结果消息("call-rc1", [造文本块("__TOOL__")], 假), "成功": 真])
设 k 为 0
当 k < 3:
  会话对象.记录事件("user/message", 造用户消息([造文本块("__RECENT__" + 转字符串(k))]))
  设 k 为 k + 1
设 原工具串 为 ""
遍历 记录 之 会话对象.汇集全部事件():
  如果 记录["类型"] == "tool/result":
    设 原工具串 为 转字符串(记录["数据"]["消息"])
打印 "原先含前缀=" + 转字符串(原工具串.包含("工具长文本前缀"))
设 管理 为 新建 压缩管理器(会话对象, ["上下文窗口": 1000, "阈值比例": 0.1, "预留余量": 500, "保留条数": 2])
设 详情 为 管理.检查并压缩详情()
打印 "压缩了=" + 转字符串(详情["压缩了"])
打印 "详情原因=" + 字典获取(详情, "原因", "")
设 后工具串 为 ""
设 工具存在 为 假
遍历 记录 之 会话对象.汇集全部事件():
  如果 记录["类型"] == "tool/result":
    设 工具存在 为 真
    设 后工具串 为 转字符串(记录["数据"]["消息"])
打印 "工具存在=" + 转字符串(工具存在)
打印 "原文不变=" + 转字符串(原工具串 == 后工具串)
打印 "后含前缀=" + 转字符串(后工具串.包含("工具长文本前缀"))
""".replace('__OLD__', old_text).replace('__TOOL__', tool_text).replace('__RECENT__', recent_text)
    kv = _ok(src, tmp_path)
    assert kv['原先含前缀'] == 'True', kv
    assert kv['压缩了'] == 'True', ('历史应超过阈值并完成压缩，原因=%s' % kv.get('详情原因', ''))
    assert kv['工具存在'] == 'True', kv
    assert kv['原文不变'] == 'True', '到达压缩线不得改写 tool/result 事件文本'
    assert kv['后含前缀'] == 'True', kv


# --------------------------------------------------------------------------- #
# 6. 压判断触发 与 压缩管理器.阈值token() 同配置阈值一致
# --------------------------------------------------------------------------- #
def test_压判断触发与管理器阈值一致(tmp_path):
    src = """
从 会话 导入 新建会话
从 压缩 导入 压缩管理器
从 压缩策略 导入 压判断触发
设 会话对象 为 新建会话("rc1eq", ".")
设 配置表 为 ["上下文窗口": 131072, "阈值比例": 0.85, "预留余量": 10000]
设 管理 为 新建 压缩管理器(会话对象, 配置表)
设 管理器阈值 为 管理.阈值token()
设 差一 为 压判断触发(["入口": "阈值", "估算token": 管理器阈值 - 1], 配置表)
设 刚好 为 压判断触发(["入口": "阈值", "估算token": 管理器阈值], 配置表)
设 溢出 为 压判断触发(["入口": "溢出", "估算token": 1], 配置表)
打印 "管理器阈值=" + 转字符串(管理器阈值)
打印 "差一不触发=" + 转字符串(差一["触发"] == 假)
打印 "刚好触发=" + 转字符串(刚好["触发"] == 真)
打印 "溢出触发=" + 转字符串(溢出["触发"] == 真)
"""
    kv = _ok(src, tmp_path)
    assert kv['管理器阈值'] == '111411', ('131072×0.85=111411.2 → 111411 < 131072-10000=121072', kv)
    assert kv['差一不触发'] == 'True', kv
    assert kv['刚好触发'] == 'True', kv
    assert kv['溢出触发'] == 'True', kv