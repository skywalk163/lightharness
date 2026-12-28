# -*- coding: utf-8 -*-
"""T-1363 判据：会话全文搜索核心。

覆盖：
  1) 折叠（NFKC+casefold，STRASSE↔Straße/全角）与查询校验（空/纯空白/NUL → SESSION_SEARCH_INVALID_QUERY）；
  2) 字段口径：默认检索 标题/提示/回复/思考/工具调用（工具结果缺省不检索）；
     消息 JSONL 与 V3 事件双形状；系统提示/合成注入/原始流分片/结构边界不入索引；工具调用不重复；
     session/title 事件作为标题来源；
  3) 排名：字段权重（标题>提示>回复>工具调用>思考）、同字段 短语整词>整词>邻近多词>普通子串、
     标题内嵌词排在内容命中之后、同分按最后更新倒序；
  4) 摘要与高亮：长度上限（默认 160/可配）、截断省略号、UTF-16 码元区间、摘要切片等于命中原文（含 ß/emoji/全角）；
  5) 范围与过滤：global/workspace（按当前会话工作目录）、include/exclude、origins（parentSession/origin）、分页上限 100；
  6) 索引缓存/失效/驱逐：重复查询不重建；文件变化/消息增长重建；驱逐后旧命中不残留；删除会话后刷新移除；
  7) 有界等待：等待毫秒=0 不构建且返回 完整=false/进度=建索引；默认 250 可通过环境变量覆盖，非法回落 250；
  8) bigram 候选对拍：30+ 会话上索引结果 == 全量扫描（按会话 id+得分+字段），多语种/路径/版本/emoji 子串命中；
  9) 流式帧：命中/完成/错误；错误帧后结束；
 10) HTTP：GET /api/sessions/search、/stream（SSE）、400 非法查询、鉴权收紧、DELETE 后驱逐不残留。
"""
import ast
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 110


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


def _env(tmp_path, extra=None):
    env = dict(os.environ)
    for key, repo in (('LIGHTPLUGIN', 'lightplugin'), ('LIGHT_MERGE', 'light-merge')):
        found = _find_repo(key, repo)
        if found:
            env[key] = found
        else:
            env.pop(key, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    env.setdefault('HARNESS_HOME', str(tmp_path / 'home'))
    env.setdefault('HARNESS_LIGHT_CACHE_DIR', os.path.join('/tmp', 'lh-light-cache-ci-v1'))
    os.makedirs(env['HARNESS_HOME'], exist_ok=True)
    os.makedirs(env['HARNESS_LIGHT_CACHE_DIR'], exist_ok=True)
    env.update(extra or {})
    return env


def _run(tmp_path, src, env_extra=None, timeout=TIMEOUT_SEC, name='driver.light'):
    f = tmp_path / name
    f.write_text(src, encoding='utf-8')
    p = subprocess.run(
        [sys.executable, RUNNER, str(f)],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=timeout, cwd=str(tmp_path), env=_env(tmp_path, env_extra),
    )
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return p.returncode, p.stdout + p.stderr, kv


def _ok_result(tmp_path, src, env_extra=None, name='driver.light', timeout=TIMEOUT_SEC):
    code, out, kv = _run(tmp_path, src, env_extra, timeout=timeout, name=name)
    assert code == 0, 'driver 失败(exit %s):\n%s' % (code, out[-4000:])
    return kv


def _json_kv(kv, key):
    assert key in kv, '缺输出键 %s：%r' % (key, list(kv.keys()))
    return json.loads(kv[key])


def _utf16_slice(s, start, end):
    raw = s.encode('utf-16-le')
    return raw[start * 2:end * 2].decode('utf-16-le')


BOOT = (
    '从 会话搜索 导入 折叠文本, 折叠带映射, 校验查询, 规范选项, 造会话文档, '
    '全量扫描, 会话搜索索引, 取默认等待毫秒, 搜索默认字段表, 搜索全部字段表\n'
)

# ---------------------------------------------------------------------------
# 1) 折叠 + 校验
# ---------------------------------------------------------------------------

def test_折叠与查询校验(tmp_path):
    src = BOOT + '''
段落 主程():
  打印("F1=" + 转字符串(折叠文本("Straße") == "strasse"))
  打印("F2=" + 转字符串(折叠文本("STRASSE") == "strasse"))
  打印("F3=" + 转字符串(折叠文本("ＡＢＣﬁ") == "abcfi"))
  设 错1 为 ""
  尝试:
    设 错1 为 校验查询("")
  捕获 异常 e:
    设 错1 为 转字符串(e)
  设 错2 为 ""
  尝试:
    设 错2 为 校验查询("   ")
  捕获 异常 e:
    设 错2 为 转字符串(e)
  设 错3 为 ""
  尝试:
    设 错3 为 校验查询("a\\x00b")
  捕获 异常 e:
    设 错3 为 转字符串(e)
  设 正常 为 ""
  尝试:
    设 正常 为 校验查询("  Needle  ")
  捕获 异常 e:
    设 正常 为 "EX"
  打印("E1=" + 转字符串(错1.查找("SESSION_SEARCH_INVALID_QUERY") >= 0))
  打印("E2=" + 转字符串(错2.查找("SESSION_SEARCH_INVALID_QUERY") >= 0))
  打印("E3=" + 转字符串(错3.查找("SESSION_SEARCH_INVALID_QUERY") >= 0))
  打印("OK=" + 正常)
主程()
'''
    kv = _ok_result(tmp_path, src)
    assert kv['F1'] == 'True'
    assert kv['F2'] == 'True'
    assert kv['F3'] == 'True'
    assert kv['E1'] == 'True' and kv['E2'] == 'True' and kv['E3'] == 'True'
    assert kv['OK'] == 'Needle'


# ---------------------------------------------------------------------------
# 2) 字段口径：消息 JSONL + V3 事件
# ---------------------------------------------------------------------------

def test_字段口径与双形状文档(tmp_path):
    src = BOOT + '''
段落 主程():
  设 消息表 为 [
    ["角色": "system", "内容": "系统提示暗号"],
    ["角色": "user", "内容": "消息提问暗号"],
    ["角色": "user", "内容": "合成注入暗号", "合成": 真],
    ["角色": "assistant", "内容": [
      ["type": "reasoning", "text": "消息思考暗号"],
      ["type": "text", "text": "消息回复暗号"],
      ["type": "tool-call", "name": "工具名暗号", "arguments": "参数暗号"]
    ]],
    ["角色": "tool-result", "内容": "工具结果暗号"],
    ["角色": "assistant", "内容": "第二段回复"]
  ]
  设 文档 为 造会话文档("m1", "消息标题暗号", "/w", "2026-12-28T10:00:00", 消息表, 空)
  打印("T=" + 转字符串(文档["字段表"]["标题"]))
  打印("P=" + 转字符串(文档["字段表"]["提示"]))
  打印("R=" + 转字符串(文档["字段表"]["回复"]))
  打印("H=" + 转字符串(文档["字段表"]["思考"]))
  打印("C=" + 转字符串(文档["字段表"]["工具调用"]))
  打印("TR=" + 转字符串(文档["字段表"]["工具结果"]))
  设 命中工具结果 为 全量扫描([文档], "工具结果暗号", 空)
  打印("N_TR_DEFAULT=" + 转字符串(长(命中工具结果)))
  设 命中工具结果2 为 全量扫描([文档], "工具结果暗号", ["索引工具结果": 真])
  打印("N_TR_ON=" + 转字符串(长(命中工具结果2)))
  打印("N_TR_ON_FIELD=" + 转字符串(命中工具结果2[0]["字段"]))
  设 命中系统 为 全量扫描([文档], "系统提示暗号", 空)
  设 命中合成 为 全量扫描([文档], "合成注入暗号", 空)
  打印("N_SYS=" + 转字符串(长(命中系统)))
  打印("N_SYN=" + 转字符串(长(命中合成)))
  # 事件形状
  设 事件表 为 [
    ["版本": ["主": 3, "次": 0], "标识": "e1", "parentSession": 空, "origin": "user", "cwd": "/we"],
    ["类型": "user/message", "序号": 0, "数据": ["content": [["type": "text", "text": "事件提问暗号"]]]],
    ["类型": "assistant/message", "序号": 1, "数据": ["消息": ["content": [["type": "reasoning", "text": "事件思考暗号"], ["type": "text", "text": "事件回复暗号"], ["type": "tool-call", "name": "事件工具暗号", "arguments": "{\\"a\\": 1}"]]], "流": [["type": "text", "text": "事件回复暗号"]]]],
    ["类型": "tool/call", "序号": 2, "数据": ["名称": "事件工具暗号", "输入": "{\\"a\\": 1}"]],
    ["类型": "tool/result", "序号": 3, "数据": ["消息": ["content": [["type": "text", "text": "事件结果暗号"]]]]],
    ["类型": "assistant/chunk", "序号": 4, "数据": ["chunk": ["type": "text-delta", "text": "原始流分片暗号"]]],
    ["类型": "turn/start", "序号": 5, "数据": ["轮次": 1]],
    ["类型": "system/message", "序号": 6, "数据": ["content": [["type": "text", "text": "系统事件暗号"]]]],
    ["类型": "session/title", "序号": 7, "数据": ["标题": "事件标题暗号"]]
  ]
  设 文档2 为 造会话文档("e1", "旧标题", "", "", 事件表, 空)
  打印("ET=" + 转字符串(文档2["标题"]))
  打印("ETF=" + 转字符串(文档2["字段表"]["标题"]))
  打印("EP=" + 转字符串(文档2["字段表"]["提示"]))
  打印("ER=" + 转字符串(文档2["字段表"]["回复"]))
  打印("EH=" + 转字符串(文档2["字段表"]["思考"]))
  打印("EC=" + 转字符串(长(文档2["字段表"]["工具调用"])))
  打印("ECV=" + 转字符串(文档2["字段表"]["工具调用"]))
  打印("ETR=" + 转字符串(文档2["字段表"]["工具结果"]))
  设 命中分片 为 全量扫描([文档2], "原始流分片暗号", 空)
  设 命中系统2 为 全量扫描([文档2], "系统事件暗号", 空)
  设 命中标题 为 全量扫描([文档2], "事件标题暗号", 空)
  打印("N_CHUNK=" + 转字符串(长(命中分片)))
  打印("N_SYSE=" + 转字符串(长(命中系统2)))
  打印("TITLE_FIELD=" + 转字符串(命中标题[0]["字段"]))
主程()
'''
    kv = _ok_result(tmp_path, src)
    assert len(ast.literal_eval(kv['T'])) == 1
    assert len(ast.literal_eval(kv['P'])) == 1 and '消息提问暗号' in ast.literal_eval(kv['P'])[0]
    assert len(ast.literal_eval(kv['R'])) == 2 and '消息回复暗号' in ast.literal_eval(kv['R'])[0] and '第二段回复' in ast.literal_eval(kv['R'])[1]
    assert len(ast.literal_eval(kv['H'])) == 1 and '消息思考暗号' in ast.literal_eval(kv['H'])[0]
    assert len(ast.literal_eval(kv['C'])) == 1 and '工具名暗号' in ast.literal_eval(kv['C'])[0]
    assert len(ast.literal_eval(kv['TR'])) == 1 and '工具结果暗号' in ast.literal_eval(kv['TR'])[0]
    assert kv['N_TR_DEFAULT'] == '0'
    assert kv['N_TR_ON'] == '1' and kv['N_TR_ON_FIELD'] == '工具结果'
    assert kv['N_SYS'] == '0' and kv['N_SYN'] == '0'
    # 事件
    assert kv['ET'] == '事件标题暗号'
    assert ast.literal_eval(kv['ETF']) == ['事件标题暗号']
    assert len(ast.literal_eval(kv['EP'])) == 1 and '事件提问暗号' in ast.literal_eval(kv['EP'])[0]
    assert len(ast.literal_eval(kv['ER'])) == 1 and ast.literal_eval(kv['ER'])[0].count('事件回复暗号') == 1
    assert len(ast.literal_eval(kv['EH'])) == 1 and '事件思考暗号' in ast.literal_eval(kv['EH'])[0]
    # 工具调用不重复：assistant 块 + tool/call 事件同内容只保留一条
    assert kv['EC'] == '1' and '事件工具暗号' in kv['ECV']
    assert len(ast.literal_eval(kv['ETR'])) == 1 and '事件结果暗号' in ast.literal_eval(kv['ETR'])[0]
    assert kv['N_CHUNK'] == '0' and kv['N_SYSE'] == '0'
    assert kv['TITLE_FIELD'] == '标题'


# ---------------------------------------------------------------------------
# 3) 排名 + 范围过滤 + 分页
# ---------------------------------------------------------------------------

def test_排名权重与同分按更新时间(tmp_path):
    src = BOOT + '''
段落 主程():
  设 文档表 为 [
    造会话文档("c_title", "needle 指南", "/w", "2026-12-28T10:00:00", [["角色": "user", "内容": "无关"]], 空),
    造会话文档("c_prompt", "普通", "/w", "2026-12-28T10:00:01", [["角色": "user", "内容": "关于 needle 的提问"]], 空),
    造会话文档("c_reply", "普通", "/w", "2026-12-28T10:00:02", [["角色": "assistant", "内容": "needle 的回复"]], 空),
    造会话文档("c_call", "普通", "/w", "2026-12-28T10:00:03", [["角色": "tool-call", "内容": "needle 调用"]], 空),
    造会话文档("c_think", "普通", "/w", "2026-12-28T10:00:04", [["角色": "assistant", "思考": "needle 的思考", "内容": "无关"]], 空),
    造会话文档("c_embed", "普通", "/w", "2026-12-28T10:00:05", [["角色": "user", "内容": "xneedlex 内嵌词"]], 空),
    造会话文档("c_tembed", "xneedlex 标题内嵌", "/w", "2026-12-28T10:00:06", [["角色": "user", "内容": "无关"]], 空),
    造会话文档("c_tie_old", "普通", "/w", "2026-12-28T09:00:00", [["角色": "user", "内容": "needle tie"]], 空),
    造会话文档("c_tie_new", "普通", "/w", "2026-12-28T11:00:00", [["角色": "user", "内容": "needle tie"]], 空)
  ]
  设 命中 为 全量扫描(文档表, "needle", 空)
  设 行表 为 []
  遍历 h 之 命中:
    行表.追加(h["会话标识"] + ":" + 转字符串(h["得分"]))
  打印("RANK=" + "|".join(行表))
  设 短语 为 全量扫描(文档表, "needle 指南", 空)
  打印("PHRASE=" + 转字符串(短语[0]["会话标识"]) + ";" + 转字符串(短语[0]["得分"]))
  # 邻近多词（缺省窗口 64 内 / 超窗）
  设 近文 为 "xalpha 短 betay"
  设 远文 为 "xalpha " + "很长的填充文字重复很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次很多次 " + "betay"
  设 词表 为 [
    造会话文档("p1", "普通", "/w", "2026-12-28T08:00:00", [["角色": "user", "内容": "alpha beta"]], 空),
    造会话文档("p2", "普通", "/w", "2026-12-28T08:00:00", [["角色": "user", "内容": "alpha x beta"]], 空),
    造会话文档("p3", "普通", "/w", "2026-12-28T08:00:00", [["角色": "user", "内容": 近文]], 空),
    造会话文档("p4", "普通", "/w", "2026-12-28T08:00:00", [["角色": "user", "内容": 远文]], 空)
  ]
  设 多词 为 全量扫描(词表, "alpha beta", 空)
  设 多行 为 []
  遍历 h 之 多词:
    多行.追加(h["会话标识"] + ":" + 转字符串(h["得分"]))
  打印("MULTI=" + "|".join(多行))
主程()
'''
    kv = _ok_result(tmp_path, src)
    rank = kv['RANK'].split('|')
    order = [r.split(':')[0] for r in rank]
    scores = {r.split(':')[0]: float(r.split(':')[1]) for r in rank}
    assert order.index('c_title') < order.index('c_prompt')
    assert order.index('c_prompt') < order.index('c_reply')
    assert order.index('c_reply') < order.index('c_call')
    assert order.index('c_call') < order.index('c_think')
    assert scores['c_title'] == 16.0
    assert scores['c_prompt'] == 12.0
    assert scores['c_reply'] == 8.0
    assert scores['c_call'] == 6.0
    assert scores['c_think'] == 4.0
    # 同字段整词 > 内嵌；标题内嵌排在内容命中之后
    assert order.index('c_prompt') < order.index('c_embed')
    assert order.index('c_embed') < order.index('c_tembed')
    assert scores['c_tembed'] == 1.0
    assert order[-1] == 'c_tembed'
    # 同分按最后更新倒序
    assert order.index('c_tie_new') < order.index('c_tie_old')
    assert kv['PHRASE'].startswith('c_title;')
    multi = kv['MULTI'].split('|')
    morder = [m.split(':')[0] for m in multi]
    mscores = {m.split(':')[0]: float(m.split(':')[1]) for m in multi}
    assert morder == ['p1', 'p2', 'p3', 'p4'], multi
    assert mscores['p1'] > mscores['p2'] > mscores['p3'] > mscores['p4']


def test_范围过滤与分页(tmp_path):
    src = BOOT + '''
从 会话存储 导入 会话存储
从 文件系统 导入 删除目录, 目录存在, 追加文件
从 JSON 导入 序列化JSON
段落 主程():
  设 根 为 "/tmp/hive_search_test_range"
  如果 目录存在(根):
    删除目录(根)
  设 库 为 新建 会话存储(根)
  设 甲 为 库.新建会话("甲会话", "/w1")
  设 忽略1 为 库.追加消息(甲["id"], ["角色": "user", "内容": "commonword 甲"])
  设 乙 为 库.新建会话("乙会话", "/w2")
  设 忽略2 为 库.追加消息(乙["id"], ["角色": "user", "内容": "commonword 乙"])
  设 丙 为 库.新建会话("丙会话", "/w1")
  设 忽略3 为 库.追加消息(丙["id"], ["角色": "user", "内容": "commonword 丙"])
  # 子代理：手写头行 + 消息行 JSONL（parentSession/origin）
  设 子 为 库.新建会话("子代理会话", "/w1")
  设 子文件 为 库.取会话文件(子["id"])
  追加文件(子文件, 序列化JSON(["parentSession": 甲["id"], "origin": "subagent"]) + "\n")
  追加文件(子文件, 序列化JSON(["角色": "user", "内容": "commonword 子"]) + "\n")
  设 索引 为 新建 会话搜索索引(库)
  设 全局 为 索引.搜索("commonword", 空)
  打印("ALL=" + 转字符串(全局["总数"]))
  设 工作区 为 索引.搜索("commonword", ["工作范围": "workspace", "当前会话": 甲["id"]])
  设 工ids 为 []
  遍历 h 之 工作区["命中"]:
    工ids.追加(h["会话标识"])
  工ids.sort()
  打印("WS=" + 转字符串(工作区["总数"]) + ";" + ",".join(工ids))
  设 主 为 索引.搜索("commonword", ["来源": ["main"]])
  打印("MAIN=" + 转字符串(主["总数"]))
  设 子集 为 索引.搜索("commonword", ["来源": ["subagent"]])
  打印("SUB=" + 转字符串(子集["总数"]) + ";" + 转字符串(子集["命中"][0]["会话标识"] == 子["id"]))
  设 含 为 索引.搜索("commonword", ["包含会话": [甲["id"], 乙["id"]]])
  打印("INC=" + 转字符串(含["总数"]))
  设 排 为 索引.搜索("commonword", ["排除会话": [甲["id"], 乙["id"]]])
  打印("EXC=" + 转字符串(排["总数"]))
  打印("IDA=" + 甲["id"])
  打印("IDB=" + 乙["id"])
  打印("IDC=" + 丙["id"])
  打印("IDD=" + 子["id"])
  # 分页与上限
  设 i 为 0
  当 i < 23:
    设 新 为 库.新建会话("批量" + 转字符串(i), "/wb")
    设 忽略b 为 库.追加消息(新["id"], ["角色": "user", "内容": "batchword " + 转字符串(i)])
    设 i 为 i + 1
  设 索引2 为 新建 会话搜索索引(库)
  设 默认页 为 索引2.搜索("batchword", 空)
  打印("DEF=" + 转字符串(默认页["总数"]) + ";" + 转字符串(长(默认页["命中"])))
  设 第二页 为 索引2.搜索("batchword", ["上限": 5, "偏移": 2])
  打印("PAGE=" + 转字符串(长(第二页["命中"])) + ";" + 转字符串(第二页["命中"][0]["会话标识"] == 默认页["命中"][2]["会话标识"]))
  设 大页 为 索引2.搜索("batchword", ["上限": 999])
  打印("MAX=" + 转字符串(长(大页["命中"])))
主程()
'''
    kv = _ok_result(tmp_path, src)
    assert kv['ALL'] == '4'
    ws = kv['WS'].split(';')
    assert ws[0] == '3'
    wsids = set(ws[1].split(','))
    assert wsids == {kv['IDA'], kv['IDC'], kv['IDD']}
    assert kv['MAIN'] == '3'
    assert kv['SUB'].startswith('1;True')
    assert kv['INC'] == '2'
    assert kv['EXC'] == '2'
    assert kv['DEF'] == '23;20'
    assert kv['PAGE'].startswith('5;True')
    assert kv['MAX'] == '23'


# ---------------------------------------------------------------------------
# 4) 摘要 / 高亮
# ---------------------------------------------------------------------------

def test_摘要与高亮UTF16(tmp_path):
    src = BOOT + '''
从 JSON 导入 序列化JSON
段落 主程():
  设 前文 为 ""
  设 后文 为 ""
  设 i 为 0
  当 i < 100:
    设 前文 为 前文 + "前"
    设 后文 为 后文 + "后"
    设 i 为 i + 1
  设 长文 为 前文 + "😀😀 Straße needle 结尾" + 后文
  设 文档1 为 造会话文档("d1", "普通", "/w", "2026-12-28T10:00:00", [["角色": "user", "内容": 长文]], 空)
  设 命中1 为 全量扫描([文档1], "STRASSE", ["摘要最大码点": 40])
  设 文档2 为 造会话文档("d2", "普通", "/w", "2026-12-28T10:00:00", [["角色": "user", "内容": "开😀头 ＮＥＥＤＬＥ 尾"]], 空)
  设 命中2 为 全量扫描([文档2], "needle", ["摘要最大码点": 160])
  设 文档3 为 造会话文档("d3", "普通", "/w", "2026-12-28T10:00:00", [["角色": "user", "内容": "编码utf16测试😀needle😀结束"]], 空)
  设 命中3 为 全量扫描([文档3], "needle", ["摘要最大码点": 160])
  设 输出 为 {"h1": 命中1[0], "h2": 命中2[0], "h3": 命中3[0], "原文1": 长文, "原文2": "开😀头 ＮＥＥＤＬＥ 尾", "原文3": "编码utf16测试😀needle😀结束"}
  打印("OUT=" + 序列化JSON(输出))
主程()
'''
    kv = _ok_result(tmp_path, src)
    data = _json_kv(kv, 'OUT')
    h1 = data['h1']
    assert len(h1['摘要']) <= 40
    assert h1['摘要'].startswith('…') and h1['摘要'].endswith('…')
    assert len(h1['高亮']) == 1
    s, e = h1['高亮'][0]
    assert _utf16_slice(h1['摘要'], s, e) == 'Straße'
    # 全角命中原文 + emoji 前导的 UTF-16 偏移
    h2 = data['h2']
    assert len(h2['高亮']) == 1
    s2, e2 = h2['高亮'][0]
    assert _utf16_slice(h2['摘要'], s2, e2) == 'ＮＥＥＤＬＥ'
    h3 = data['h3']
    s3, e3 = h3['高亮'][0]
    assert _utf16_slice(h3['摘要'], s3, e3) == 'needle'
    assert h3['摘要'] == data['原文3']
    # 高亮升序且不重叠
    for h in (h1, h2, h3):
        prev = -1
        for r in h['高亮']:
            assert len(r) == 2 and 0 <= r[0] < r[1]
            assert r[0] >= prev
            prev = r[1]
    # 摘要≤上限（含省略号）且默认 160 可被命中内容覆盖
    assert len(h2['摘要']) <= 160
    # 截断时首尾补 …（命中位于中间）
    assert len(h1['摘要']) == 40


# ---------------------------------------------------------------------------
# 5) 缓存 / 失效 / 驱逐
# ---------------------------------------------------------------------------

def test_缓存失效与驱逐(tmp_path):
    src = BOOT + '''
从 会话存储 导入 会话存储
从 文件系统 导入 删除目录, 目录存在
段落 主程():
  设 根 为 "/tmp/hive_search_test_cache"
  如果 目录存在(根):
    删除目录(根)
  设 库 为 新建 会话存储(根)
  设 元 为 库.新建会话("缓存测试", "/w")
  设 标识 为 元["id"]
  设 忽略 为 库.追加消息(标识, ["角色": "user", "内容": "cacheword 初始"])
  设 索引 为 新建 会话搜索索引(库)
  设 r1 为 索引.搜索("cacheword", 空)
  打印("C1=" + 转字符串(r1["总数"]) + ";" + 转字符串(索引.构建次数))
  设 r2 为 索引.搜索("cacheword", 空)
  打印("C2=" + 转字符串(r2["总数"]) + ";" + 转字符串(索引.构建次数))
  设 忽略2 为 库.追加消息(标识, ["角色": "user", "内容": "newword 新增"])
  设 r3 为 索引.搜索("newword", 空)
  打印("C3=" + 转字符串(r3["总数"]) + ";" + 转字符串(索引.构建次数))
  # 删除 + 显式驱逐：旧命中与倒排均不残留
  设 删除1 为 库.删除会话(标识)
  索引.驱逐会话(标识)
  设 r4 为 索引.搜索("cacheword", 空)
  打印("C4=" + 转字符串(r4["总数"]) + ";" + 转字符串(索引.构建次数))
  设 倒排 为 索引.倒排表()
  设 残留 为 假
  遍历 b 之 倒排:
    如果 列表包含(倒排[b], 标识):
      设 残留 为 真
  打印("EVICT_RESIDUE=" + 转字符串(残留))
  # 另一会话：仅删除不显式驱逐，刷新() 发现不在列表会话() 后自动移除
  设 元2 为 库.新建会话("刷新驱逐", "/w")
  设 标识2 为 元2["id"]
  设 忽略3 为 库.追加消息(标识2, ["角色": "user", "内容": "refreshword 内容"])
  设 r5 为 索引.搜索("refreshword", 空)
  打印("C5=" + 转字符串(r5["总数"]) + ";" + 转字符串(索引.构建次数))
  设 删除2 为 库.删除会话(标识2)
  设 r6 为 索引.搜索("refreshword", 空)
  打印("C6=" + 转字符串(r6["总数"]) + ";" + 转字符串(列表包含(索引.已建标识表(), 标识2)))
主程()
'''
    kv = _ok_result(tmp_path, src)
    assert kv['C1'] == '1;1'
    assert kv['C2'] == '1;1'
    assert kv['C3'] == '1;2'
    assert kv['C4'] == '0;2'
    assert kv['EVICT_RESIDUE'] == 'False'
    assert kv['C5'] == '1;3'
    assert kv['C6'] == '0;False'


# ---------------------------------------------------------------------------
# 6) 有界等待 + 环境变量
# ---------------------------------------------------------------------------

def test_有界等待与环境变量(tmp_path):
    src = BOOT + '''
从 time 导入 sleep
类 慢库:
  属性 表 等于 空
  段落 构造():
    设 己.表 为 []
    设 i 为 0
    当 i < 4:
      己.表.追加({"id": "slow" + 转字符串(i), "标题": "slowword 标题" + 转字符串(i), "工作目录": "/w", "最后更新": "2026-12-28T10:00:0" + 转字符串(i), "消息数": 1})
      设 i 为 i + 1
  段落 列表会话():
    返回 己.表
  段落 取元数据(标识):
    遍历 元 之 己.表:
      如果 元["id"] == 标识:
        返回 元
    返回 空
  段落 取会话文件(标识):
    返回 ""
  段落 获取会话(标识):
    sleep(0.08)
    返回 [["角色": "user", "内容": "slowword " + 标识]]
段落 主程():
  设 库 为 新建 慢库()
  设 索引 为 新建 会话搜索索引(库)
  设 t0 为 时间戳()
  设 r1 为 索引.搜索("slowword", ["等待毫秒": 0])
  设 dt1 为 (时间戳() - t0) * 1000.0
  打印("W1=" + 转字符串(r1["完整"]) + ";" + r1["进度"] + ";" + 转字符串(索引.构建次数) + ";" + 转字符串(dt1 < 200.0))
  设 t1 为 时间戳()
  设 r2 为 索引.搜索("slowword", ["等待毫秒": 120])
  设 dt2 为 (时间戳() - t1) * 1000.0
  打印("W2=" + 转字符串(r2["完整"]) + ";" + r2["进度"] + ";" + 转字符串(索引.构建次数) + ";" + 转字符串(dt2 < 400.0))
  设 r3 为 索引.搜索("slowword", ["等待毫秒": 5000])
  打印("W3=" + 转字符串(r3["完整"]) + ";" + r3["进度"] + ";" + 转字符串(r3["总数"]) + ";" + 转字符串(索引.构建次数))
主程()
'''
    kv = _ok_result(tmp_path, src)
    w1 = kv['W1'].split(';')
    assert w1[0] == 'False' and w1[1] == '建索引' and w1[2] == '0' and w1[3] == 'True'
    w2 = kv['W2'].split(';')
    assert w2[0] == 'False' and w2[1] == '建索引' and int(w2[2]) >= 1 and int(w2[2]) < 4 and w2[3] == 'True', kv
    w3 = kv['W3'].split(';')
    assert w3[0] == 'True' and w3[1] == '完成' and w3[2] == '4' and w3[3] == '4'
    # 环境变量默认/非法回落
    probe = BOOT + '''
段落 主程():
  打印("WAIT=" + 转字符串(取默认等待毫秒()))
主程()
'''
    kv0 = _ok_result(tmp_path, probe, {'HARNESS_SESSION_SEARCH_WAIT_MS': '0'}, name='e0.light')
    assert kv0['WAIT'] == '0'
    kv1 = _ok_result(tmp_path, probe, {'HARNESS_SESSION_SEARCH_WAIT_MS': 'abc'}, name='e1.light')
    assert kv1['WAIT'] == '250'
    env2 = dict(os.environ)
    env2.pop('HARNESS_SESSION_SEARCH_WAIT_MS', None)
    kv2 = _ok_result(tmp_path, probe, {'HARNESS_SESSION_SEARCH_WAIT_MS': ''}, name='e2.light')
    assert kv2['WAIT'] == '250'


# ---------------------------------------------------------------------------
# 7) bigram 对拍 + 多语种
# ---------------------------------------------------------------------------

def test_bigram候选对拍与多语种子串(tmp_path):
    tokens = [
        'needle', 'Straße', 'rare-needle-19739', '中文检索', '工具名', 'v1.2.3',
        '/usr/local/bin', '😀表情', 'edle-1973', 'alpha', 'beta', 'x',
    ]
    lines = []
    lines.append('从 会话搜索 导入 造会话文档, 全量扫描, 会话搜索索引')
    lines.append('类 假库:')
    lines.append('  属性 表 等于 空')
    lines.append('  属性 协 等于 空')
    lines.append('  属性 msg表 等于 空')
    lines.append('  段落 构造():')
    lines.append('    设 己.表 为 []')
    lines.append('    设 己.协 为 {}')
    lines.append('    设 己.msg表 为 {}')
    lines.append('    设 i 为 0')
    lines.append('    当 i < 32:')
    lines.append('      设 标识 为 "s" + 转字符串(i)')
    lines.append('      设 标题 为 "标题" + 转字符串(i)')
    lines.append('      设 内容 为 "普通内容 " + 转字符串(i)')
    lines.append('      如果 i % 11 == 0:')
    lines.append('        设 标题 为 "needle 专题" + 转字符串(i)')
    lines.append('      如果 i % 7 == 0:')
    lines.append('        设 内容 为 "含 Straße 与 rare-needle-19739 的句子"')
    lines.append('      如果 i % 5 == 0:')
    lines.append('        设 内容 为 内容 + " 中文检索 路径 /usr/local/bin 版本 v1.2.3 表情 😀表情"')
    lines.append('      如果 i == 3:')
    lines.append('        设 内容 为 "工具调用 toolname 参数"')
    lines.append('      如果 i == 4:')
    lines.append('        设 内容 为 "x 单字 与 edle-1973"')
    lines.append('      设 消息表 为 [["角色": "user", "内容": 内容]]')
    lines.append('      如果 i == 3:')
    lines.append('        设 消息表 为 [["角色": "tool-call", "内容": "工具名为 toolname 参数"]]')
    lines.append('      设 文档 为 造会话文档(标识, 标题, "/w", "2026-12-28T10:00:" + 转字符串(i), 消息表, 空)')
    lines.append('      己.协[标识] 为 文档')
    lines.append('      己.msg表[标识] 为 消息表')
    lines.append('      己.表.追加({"id": 标识, "标题": 标题, "工作目录": "/w", "最后更新": "2026-12-28T10:00:" + 转字符串(i), "消息数": 1})')
    lines.append('      设 i 为 i + 1')
    lines.append('  段落 列表会话():')
    lines.append('    返回 己.表')
    lines.append('  段落 取元数据(标识):')
    lines.append('    遍历 元 之 己.表:')
    lines.append('      如果 元["id"] == 标识:')
    lines.append('        返回 元')
    lines.append('    返回 空')
    lines.append('  段落 取会话文件(标识):')
    lines.append('    返回 ""')
    lines.append('  段落 获取会话(标识):')
    lines.append('    如果 字典包含键(己.msg表, 标识) == 假:')
    lines.append('      返回 []')
    lines.append('    返回 己.msg表[标识]')
    lines.append('段落 主程():')
    lines.append('  设 库 为 新建 假库()')
    lines.append('  设 索引 为 新建 会话搜索索引(库)')
    lines.append('  索引.补齐索引(5000)')
    # 用驱动侧构造同一个文档表：从 库.协 取
    lines.append('  设 全文档 为 []')
    lines.append('  遍历 id 之 库.协:')
    lines.append('    全文档.追加(库.协[id])')
    lines.append('  打印("BUILT=" + 转字符串(长(索引.已建标识表())))')
    lines.append('  设 查询表 为 ["needle", "STRASSE", "strasse", "edle-1973", "中文", "会话", "v1.2.3", "/usr/local/bin", "😀", "x", "rare-needle-19739", "alpha beta", "toolname", "路径/子目录"]')
    lines.append('  设 不一致 为 0')
    lines.append('  设 命中行 为 []')
    lines.append('  遍历 q 之 查询表:')
    lines.append('    设 索 为 索引.搜索(q, ["上限": 100])')
    lines.append('    设 全 为 全量扫描(全文档, q, ["上限": 100])')
    lines.append('    设 索签 为 []')
    lines.append('    遍历 h 之 索["命中"]:')
    lines.append('      索签.追加(h["会话标识"] + ":" + 转字符串(h["得分"]) + ":" + h["字段"])')
    lines.append('    设 全签 为 []')
    lines.append('    遍历 h 之 全:')
    lines.append('      全签.追加(h["会话标识"] + ":" + 转字符串(h["得分"]) + ":" + h["字段"])')
    lines.append('    如果 "|".join(索签) != "|".join(全签):')
    lines.append('      设 不一致 为 不一致 + 1')
    lines.append('    命中行.追加(q + "=" + 转字符串(索["总数"]))')
    lines.append('  打印("MISMATCH=" + 转字符串(不一致))')
    lines.append('  打印("HITS=" + ",".join(命中行))')
    lines.append('  设 候选 为 索引.候选会话("needle")')
    lines.append('  打印("CAND=" + 转字符串(长(候选)) + "/" + 转字符串(长(索引.已建标识表())))')
    lines.append('主程()')
    kv = _ok_result(tmp_path, '\n'.join(lines) + '\n', timeout=110)
    assert kv['BUILT'] == '32'
    assert kv['MISMATCH'] == '0'
    hits = dict(item.split('=') for item in kv['HITS'].split(','))
    assert int(hits['needle']) >= 3
    assert int(hits['STRASSE']) == int(hits['strasse']) and int(hits['strasse']) >= 4
    assert int(hits['edle-1973']) >= 1
    assert int(hits['中文']) >= 6
    assert int(hits['会话']) == 0
    assert int(hits['v1.2.3']) >= 6
    assert int(hits['/usr/local/bin']) >= 6
    assert int(hits['😀']) >= 6
    assert int(hits['x']) >= 1
    assert int(hits['rare-needle-19739']) >= 4
    assert int(hits['toolname']) == 1
    assert int(hits['alpha beta']) == 0
    assert int(hits['路径/子目录']) == 0
    c = kv['CAND'].split('/')
    assert int(c[0]) < int(c[1])


# ---------------------------------------------------------------------------
# 8) 流式帧
# ---------------------------------------------------------------------------

def test_流式帧与错误(tmp_path):
    src = BOOT + '''
从 JSON 导入 序列化JSON
从 会话存储 导入 会话存储
从 文件系统 导入 删除目录, 目录存在
段落 主程():
  设 根 为 "/tmp/hive_search_test_stream"
  如果 目录存在(根):
    删除目录(根)
  设 库 为 新建 会话存储(根)
  设 元 为 库.新建会话("streamword 流式标题", "/w")
  设 索引 为 新建 会话搜索索引(库)
  设 帧1 为 索引.流式搜索("streamword", 空)
  设 帧2 为 索引.流式搜索("   ", 空)
  设 帧3 为 索引.流式搜索("nomatchword", 空)
  打印("F1=" + 序列化JSON(帧1))
  打印("F2=" + 序列化JSON(帧2))
  打印("F3=" + 序列化JSON(帧3))
主程()
'''
    kv = _ok_result(tmp_path, src)
    f1 = _json_kv(kv, 'F1')
    assert f1[0]['种类'] == '命中' and len(f1[0]['本批']) == 1 and f1[0]['已返回'] == 1
    assert f1[-1]['种类'] == '完成' and f1[-1]['总数'] == 1 and f1[-1]['完整'] is True and f1[-1]['进度'] == '完成'
    f2 = _json_kv(kv, 'F2')
    assert len(f2) == 1 and f2[0]['种类'] == '错误' and f2[0]['错误码'] == 'SESSION_SEARCH_INVALID_QUERY'
    f3 = _json_kv(kv, 'F3')
    assert len(f3) == 1 and f3[0]['种类'] == '完成' and f3[0]['总数'] == 0


# ---------------------------------------------------------------------------
# 9) HTTP 接口（真服务 + 真鉴权 + DELETE 驱逐）
# ---------------------------------------------------------------------------

START_RE = re.compile(r'web 服务已启动: http://127\.0\.0\.1:(\d+)/\?token=(\S+)')


def _clean_env(extra):
    env = dict(os.environ)
    for k in ('HARNESS_TOKEN', 'HARNESS_WEB_TOKEN', 'HARNESS_BIND',
              'HARNESS_WEB_PORT', 'HARNESS_PORT', 'HARNESS_WEB_MOCK'):
        env.pop(k, None)
    env.update({
        'HARNESS_WEB_MOCK': '1',
        'HARNESS_WEB_NO_OPEN': '1',
        'HARNESS_WEB_UI_DIR': os.path.join(ROOT, 'webui'),
        'HARNESS_MODEL': 'deepseek-flash',
        'PYTHONIOENCODING': 'utf-8',
        'HARNESS_LIGHT_CACHE_DIR': os.path.join('/tmp', 'lh-light-cache-ci-v1'),
    })
    env.update(extra or {})
    return env


def _http(port, path, token=None, method='GET'):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    headers = {}
    if token is not None:
        headers['X-Auth-Token'] = token
    conn.request(method, path, headers=headers)
    resp = conn.getresponse()
    text = resp.read().decode('utf-8', 'replace')
    ctype = resp.getheader('Content-Type', '')
    status = resp.status
    conn.close()
    return status, ctype, text


def _sse_frames(text):
    frames = []
    for line in text.splitlines():
        if line.startswith('data: '):
            frames.append(json.loads(line[6:]))
    return frames


def test_HTTP搜索_流式_鉴权_驱逐(tmp_path):
    home = tmp_path / 'home'
    os.makedirs(home, exist_ok=True)
    seed = BOOT + '''
从 会话存储 导入 会话存储
段落 主程():
  设 库 为 新建 会话存储(环境变量("HARNESS_HOME", ""))
  设 甲 为 库.新建会话("httpneedle 标题", "/w1")
  设 忽略 为 库.追加消息(甲["id"], ["角色": "user", "内容": "普通正文"])
  设 乙 为 库.新建会话("普通标题", "/w2")
  设 忽略2 为 库.追加消息(乙["id"], ["角色": "user", "内容": "httpneedle 正文命中"])
  设 丙 为 库.新建会话("丙标题", "/w1")
  设 忽略3 为 库.追加消息(丙["id"], ["角色": "user", "内容": "无关内容"])
  设 丁 为 库.新建会话("丁标题", "/w2")
  设 忽略4 为 库.追加消息(丁["id"], ["角色": "user", "内容": "另一个会话无关"])
  打印("ID1=" + 甲["id"])
  打印("ID2=" + 乙["id"])
  打印("ID3=" + 丙["id"])
  打印("ID4=" + 丁["id"])
主程()
'''
    kv = _ok_result(tmp_path, seed, {'HARNESS_HOME': str(home)}, name='seed.light')
    id1, id2 = kv['ID1'], kv['ID2']

    env = _clean_env({'HARNESS_HOME': str(home), 'HARNESS_TOKEN': 'rc1tok'})
    proc = subprocess.Popen(
        [sys.executable, RUNNER, 'examples/运行Web服务器.light'],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', errors='replace', env=env,
    )
    lines = []

    def pump():
        try:
            for line in proc.stdout:
                lines.append(line)
        except Exception:
            pass

    th = threading.Thread(target=pump)
    th.daemon = True
    th.start()
    port = None
    deadline = time.time() + 45
    while time.time() < deadline:
        m = START_RE.search(''.join(lines))
        if m:
            port = int(m.group(1))
            break
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    try:
        assert port is not None, 'web 服务未起来：\n' + ''.join(lines)[-3000:]
        # 无令牌 → 401（鉴权不放宽）
        st, _, text = _http(port, '/api/sessions/search?q=httpneedle')
        assert st == 401, (st, text[:200])
        # 一次性 JSON
        st, _, text = _http(port, '/api/sessions/search?q=httpneedle&limit=20', token='rc1tok')
        assert st == 200, (st, text[:400])
        body = json.loads(text)
        assert body['总数'] == 2 and body['完整'] is True
        assert len(body['命中']) == 2
        assert body['命中'][0]['会话标识'] == id1 and body['命中'][0]['字段'] == '标题'
        assert body['命中'][1]['会话标识'] == id2 and body['命中'][1]['字段'] == '提示'
        assert body['命中'][0]['得分'] > body['命中'][1]['得分']
        # 非法查询 400
        st, _, text = _http(port, '/api/sessions/search?q=', token='rc1tok')
        assert st == 400, (st, text[:200])
        assert json.loads(text).get('错误码') == 'SESSION_SEARCH_INVALID_QUERY'
        # SSE 流式
        q = urllib.parse.quote('httpneedle')
        st, ctype, text = _http(port, '/api/sessions/search/stream?q=' + q, token='rc1tok')
        assert st == 200 and ctype.startswith('text/event-stream'), (st, ctype, text[:200])
        frames = _sse_frames(text)
        assert frames[0]['种类'] == '命中' and len(frames[0]['本批']) == 2
        assert frames[-1]['种类'] == '完成' and frames[-1]['总数'] == 2 and frames[-1]['完整'] is True
        # 流式与一次性结果一致（会话与得分）
        stream_sig = [(h['会话标识'], h['得分']) for h in frames[0]['本批']]
        json_sig = [(h['会话标识'], h['得分']) for h in body['命中']]
        assert stream_sig == json_sig, (stream_sig, json_sig)
        # 工作区范围：session 的工作目录为 /w1 → 仅命中甲；/w2 → 仅命中乙
        st, _, text = _http(port, '/api/sessions/search?q=httpneedle&scope=workspace&session=' + id1, token='rc1tok')
        assert st == 200
        ws1 = json.loads(text)
        assert ws1['总数'] == 1 and ws1['命中'][0]['会话标识'] == id1, ws1
        st, _, text = _http(port, '/api/sessions/search?q=httpneedle&scope=workspace&session=' + id2, token='rc1tok')
        assert st == 200
        ws2 = json.loads(text)
        assert ws2['总数'] == 1 and ws2['命中'][0]['会话标识'] == id2, ws2
        # 流式同样支持 scope=workspace
        st, _, text = _http(port, '/api/sessions/search/stream?q=' + q + '&scope=workspace&session=' + id2, token='rc1tok')
        assert st == 200
        frames_ws = _sse_frames(text)
        assert frames_ws[-1]['总数'] == 1 and frames_ws[-1]['完整'] is True
        # 流式非法查询 → 错误帧
        st, ctype, text = _http(port, '/api/sessions/search/stream?q=', token='rc1tok')
        assert st == 200
        frames = _sse_frames(text)
        assert len(frames) == 1 and frames[0]['种类'] == '错误' and frames[0]['错误码'] == 'SESSION_SEARCH_INVALID_QUERY'
        # include 过滤
        st, _, text = _http(port, '/api/sessions/search?q=httpneedle&include=' + id2, token='rc1tok')
        assert st == 200 and json.loads(text)['总数'] == 1
        # DELETE 后驱逐：被删会话旧命中不残留
        st, _, text = _http(port, '/api/sessions/' + id1, token='rc1tok', method='DELETE')
        assert st == 200, (st, text[:200])
        st, _, text = _http(port, '/api/sessions/search?q=httpneedle', token='rc1tok')
        assert st == 200
        body = json.loads(text)
        assert body['总数'] == 1 and body['命中'][0]['会话标识'] == id2, body
    finally:
        try:
            proc.terminate()
        except Exception:
            pass
        try:
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass