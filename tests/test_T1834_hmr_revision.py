# -*- coding: utf-8 -*-
"""T-1834（D1）HMR 服务端图模型：revision 图 + 只对变化 row 发 rebuilt。

验收判据：
1. 插件 row 的 revision 由入口文件 mtime_ns + size 派生（纳秒级，不用秒级
   mtime/ctime；同一秒内改 ns 或改 size 都会变；入口缺失 rev=""）。
2. 图快照稳定（rows 按 id 排序），revision 变化对比得变化 row。
3. 连接/变更发 graph 帧；变更只对变化 row 发 rebuilt{id,rev} 帧，未变 row 不发帧。
4. 帧语义复用 客户端HMR事件 三态：graph/rebuilt 为 frame，未知帧 unknown，非法帧
   invalid（不崩，前向兼容）。
5. 500ms 轮询默认间隔、仅开发模式启用；未到点/无变化不发帧、不计数。
6. 插件启停加载路径（内置映射 + 外部 installed.json）接入 HMR 图；web服务器
   GET /plugins/events 返回 SSE 连接 graph 帧（?once=1 便于断言）。
7. 反跑点：若全量 row 都发 rebuilt（把未变 row 也发帧），断言必红。
"""
import json
import os
import re
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 180


def _run_driver(tmp_path, src, extra_env=None):
    """写临时 .light 驱动并用 运行.py 执行，解析 键=值 输出。"""
    script = tmp_path / 'driver.light'
    script.write_text(src, encoding='utf-8')
    env = os.environ.copy()
    for key in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_TOOL_ROOTS',
                'HARNESS_MAX_STEPS', 'HARNESS_ASYNC_LOOP', 'HARNESS_HMR',
                'HARNESS_DEV_MODE', 'LIGHTPLUGIN', 'T1834_ROOT', 'T1834_OLD',
                'T1834_OUT', 'T1834_A', 'T1834_B'):
        env.pop(key, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        [sys.executable, RUNNER, str(script)],
        cwd=ROOT, env=env, capture_output=True, text=True,
        timeout=TIMEOUT_SEC, encoding='utf-8', errors='replace',
    )
    assert proc.returncode == 0, (
        'light 驱动失败:\nSTDOUT:\n%s\nSTDERR:\n%s' % (proc.stdout, proc.stderr)
    )
    values = {}
    for line in proc.stdout.splitlines():
        m = re.match(r'^([^\s=]+)=(.*)$', line.rstrip('\r\n'))
        if m:
            values[m.group(1)] = m.group(2)
    return proc.stdout, values


def _make_plugin_root(tmp_path):
    """临时插件根：lightplugin/插件/<名>/<名>.light + 数据根。"""
    lp = tmp_path / 'lightplugin'
    plugin_dir = lp / '插件'
    paths = {}
    for name in ('甲', '乙'):
        d = plugin_dir / name
        d.mkdir(parents=True)
        p = d / (name + '.light')
        p.write_text('# %s v1\n' % name, encoding='utf-8')
        paths[name] = p
    data_root = tmp_path / 'data'
    data_root.mkdir()
    return lp, data_root, paths


def test_revision_uses_mtime_ns_and_size(tmp_path):
    """revision = mtime_ns-size：同秒不同 ns / 同 ns 改 size 都必须变。"""
    a = tmp_path / 'a.light'
    b = tmp_path / 'b.light'
    a.write_text('aaa', encoding='utf-8')
    b.write_text('bbb', encoding='utf-8')
    # 同一整数秒（秒级 mtime 相同），仅 ns 不同
    base_sec = 1700000000
    os.utime(a, ns=(base_sec * 10**9 + 111, base_sec * 10**9 + 111))
    os.utime(b, ns=(base_sec * 10**9 + 999, base_sec * 10**9 + 999))
    st_a = os.stat(a)
    st_b = os.stat(b)
    assert int(st_a.st_mtime) == int(st_b.st_mtime) == base_sec
    assert st_a.st_mtime_ns != st_b.st_mtime_ns

    src = r'''
从 HMR图 导入 入口修订号
打印("甲=" + 入口修订号(环境变量("T1834_A", "")))
打印("乙=" + 入口修订号(环境变量("T1834_B", "")))
打印("缺失=" + 入口修订号("/tmp/t1834_不存在_9f8e7d.light"))
打印("空=" + 入口修订号(""))
'''
    _, v = _run_driver(tmp_path, src, {
        'T1834_A': str(a), 'T1834_B': str(b)})
    assert v['甲'] == '%d-%d' % (st_a.st_mtime_ns, st_a.st_size)
    assert v['乙'] == '%d-%d' % (st_b.st_mtime_ns, st_b.st_size)
    assert v['甲'] != v['乙']
    assert v['缺失'] == ''
    assert v['空'] == ''

    # 只改 size、保持 mtime_ns 不变 → revision 必须变化（size 参与派生）
    old_rev = v['甲']
    fixed_ns = st_a.st_mtime_ns
    a.write_text('aaa-longer', encoding='utf-8')
    os.utime(a, ns=(fixed_ns, fixed_ns))
    _, v2 = _run_driver(tmp_path, src, {
        'T1834_A': str(a), 'T1834_B': str(b)})
    assert v2['甲'] != old_rev
    assert v2['甲'].endswith('-%d' % os.stat(a).st_size)


def test_graph_snapshot_and_only_changed_row_rebuilt(tmp_path):
    """改一个插件入口 → 只有该 row revision 变化并只给它发 rebuilt；未变不发。"""
    lp, root, paths = _make_plugin_root(tmp_path)
    # 外部安装清单也进入同一张 HMR 图（source=外部）
    ext = tmp_path / 'ext'
    ext.mkdir()
    ext_entry = ext / '外部丙.light'
    ext_entry.write_text('# ext\n', encoding='utf-8')
    installed = root / 'installed.json'
    installed.write_text(json.dumps([
        {'name': '外部丙', '路径': str(ext), '入口': str(ext_entry)}
    ], ensure_ascii=False), encoding='utf-8')
    # plugins.json 关闭乙，验证 enabled 透传
    (root / 'plugins.json').write_text(json.dumps(
        {'乙': False}, ensure_ascii=False), encoding='utf-8')

    env = {'LIGHTPLUGIN': str(lp), 'T1834_ROOT': str(root)}
    out_graph = tmp_path / 'graph.json'
    src = r'''
从 HMR图 导入 造图, 变更帧列, 变化行, 图有变化, 编码HMR帧
从 插件启停 导入 收集HMR插件表, HMR初始图, 插件目录
从 文件系统 导入 写入文件, 读取文件
从 JSON 导入 解析JSON, 序列化JSON
从 内置核心字典 导入 字典获取
从 客户端HMR事件 导入 解析插件事件帧

段落 主程():
  设 根 为 环境变量("T1834_ROOT", "")
  设 映射 为 {"乙": [], "甲": ["工具甲"]}
  设 表 为 收集HMR插件表(根, 映射)
  设 图 为 HMR初始图(根, 映射)
  打印("目录=" + 插件目录())
  打印("行数=" + 转字符串(图["count"]))
  设 名串 为 ""
  遍历 行 之 图["rows"]:
    如果 名串 != "":
      设 名串 为 名串 + ","
    设 名串 为 名串 + 行["id"]
  打印("行ids=" + 名串)
  设 源表 为 {}
  设 启表 为 {}
  设 工具表 为 {}
  遍历 行 之 图["rows"]:
    设 源表[行["id"]] 为 行["source"]
    设 启表[行["id"]] 为 行["enabled"]
    设 工具表[行["id"]] 为 行["tools"]
  打印("源甲=" + 转字符串(源表["甲"]))
  打印("源外部=" + 转字符串(源表["外部丙"]))
  打印("工具甲=" + 转字符串(长(工具表["甲"])))
  打印("启用乙=" + 转字符串(启表["乙"]))
  设 旧路径 为 环境变量("T1834_OLD", "")
  设 图路径 为 环境变量("T1834_OUT", "")
  如果 旧路径 == "":
    写入文件(图路径, 序列化JSON(图))
    打印("模式=初始")
    返回
  设 旧图 为 解析JSON(读取文件(旧路径))
  设 帧列 为 变更帧列(旧图, 图)
  写入文件(图路径, 序列化JSON(图))
  打印("模式=对比")
  打印("帧数=" + 转字符串(长(帧列)))
  打印("变化数=" + 转字符串(长(变化行(旧图, 图))))
  打印("有变化=" + 转字符串(图有变化(旧图, 图)))
  设 序号 为 0
  当 序号 < 长(帧列):
    设 帧 为 帧列[序号]
    设 解析 为 解析插件事件帧(帧)
    设 前缀 为 "帧" + 转字符串(序号) + "."
    打印(前缀 + "解析=" + 转字符串(字典获取(解析, "kind", "")))
    如果 字典获取(解析, "kind", "") == "frame":
      设 内 为 解析["frame"]
      打印(前缀 + "类型=" + 转字符串(字典获取(内, "type", "")))
      打印(前缀 + "id=" + 转字符串(字典获取(内, "id", "")))
      打印(前缀 + "rev=" + 转字符串(字典获取(内, "rev", "")))
      打印(前缀 + "含graph=" + 转字符串(字典获取(内, "graph", 空) != 空))
    设 序号 为 序号 + 1
  如果 长(帧列) > 0:
    设 编码 为 编码HMR帧(帧列[0])
    打印("编码前缀=" + 转字符串(编码[0:6]))
    打印("编码后缀正确=" + 转字符串(编码[长(编码) - 2:] == "\n\n"))

主程()
'''
    raw, v = _run_driver(tmp_path, src, dict(env, T1834_OLD='', T1834_OUT=str(out_graph)))
    assert v['目录'] == str(lp / '插件')
    assert v['行数'] == '3'
    assert v['行ids'] == '乙,外部丙,甲'  # 稳定排序（Unicode 顺序：外 < 乙 < 甲）
    assert v['源甲'] == '内置'
    assert v['源外部'] == '外部'
    assert v['工具甲'] == '1'
    assert v['启用乙'] == 'False'
    old_graph = json.loads(out_graph.read_text(encoding='utf-8'))
    old_revs = {r['id']: r['rev'] for r in old_graph['rows']}
    assert old_revs['甲'] and old_revs['乙'] and old_revs['外部丙']

    # 只改 甲 的 mtime_ns（保持同一秒/同 size，仅 ns 变），再对比旧图
    st = os.stat(paths['甲'])
    new_ns = st.st_mtime_ns + 777
    os.utime(paths['甲'], ns=(new_ns, new_ns))
    out_graph2 = tmp_path / 'graph2.json'
    _, v2 = _run_driver(tmp_path, src, dict(
        env, T1834_OLD=str(out_graph), T1834_OUT=str(out_graph2)))
    assert v2['模式'] == '对比'
    assert v2['有变化'] == 'True'
    assert v2['变化数'] == '1'
    # 帧 = graph + 仅 甲 的 rebuilt
    assert v2['帧数'] == '2'
    assert v2['帧0.解析'] == 'frame' and v2['帧0.类型'] == 'graph'
    assert v2['帧0.含graph'] == 'True'
    assert v2['帧1.解析'] == 'frame' and v2['帧1.类型'] == 'rebuilt'
    assert v2['帧1.id'] == '甲'
    new_graph = json.loads(out_graph2.read_text(encoding='utf-8'))
    new_revs = {r['id']: r['rev'] for r in new_graph['rows']}
    assert v2['帧1.rev'] == new_revs['甲']
    assert new_revs['甲'] != old_revs['甲']
    for other in ('乙', '外部丙'):
        assert new_revs[other] == old_revs[other]
        assert not any(k.startswith('帧') and k.endswith('.id') and val == other
                       for k, val in v2.items())
    assert v2['编码前缀'] == 'data: '
    assert v2['编码后缀正确'] == 'True'

    # 无变化 → 零帧（不发 graph，也不发 any rebuilt）
    out_graph3 = tmp_path / 'graph3.json'
    _, v3 = _run_driver(tmp_path, src, dict(
        env, T1834_OLD=str(out_graph2), T1834_OUT=str(out_graph3)))
    assert v3['有变化'] == 'False'
    assert v3['变化数'] == '0'
    assert v3['帧数'] == '0'


def test_polling_500ms_dev_mode_gate(tmp_path):
    """500ms 轮询：仅开发模式启用；未到点/无变化不发帧不计数。"""
    _lp, _root, paths = _make_plugin_root(tmp_path)
    src = r'''
从 HMR图 导入 HMR轮询器, 造图, HMR轮询默认毫秒, HMR开发模式
从 客户端HMR事件 导入 解析插件事件帧
从 内置核心字典 导入 字典获取

段落 主程():
  设 路径甲 为 环境变量("T1834_A", "")
  设 路径乙 为 环境变量("T1834_B", "")
  设 表甲 为 [["id": "甲", "entry": 路径甲]]
  设 表乙 为 [["id": "甲", "entry": 路径甲], ["id": "乙", "entry": 路径乙]]
  打印("默认间隔=" + 转字符串(HMR轮询默认毫秒))
  打印("开发1=" + 转字符串(HMR开发模式("1")))
  打印("开发true=" + 转字符串(HMR开发模式("true")))
  打印("开发空=" + 转字符串(HMR开发模式("")))
  打印("开发off=" + 转字符串(HMR开发模式("0")))
  设 生产轮 为 新建 HMR轮询器(空, ["开发模式": 假])
  打印("生产帧=" + 转字符串(长(生产轮.轮询(100.0, 表乙))))
  打印("生产次数=" + 转字符串(生产轮.轮询次数))
  设 轮 为 新建 HMR轮询器(空, ["开发模式": 真])
  打印("间隔=" + 转字符串(轮.间隔毫秒))
  设 忽略 为 轮.设图(造图(表甲))
  打印("首查=" + 转字符串(长(轮.轮询(100.0, 表甲))))
  打印("未到点=" + 转字符串(长(轮.轮询(100.2, 表乙))))
  设 帧列 为 轮.轮询(100.6, 表乙)
  打印("到点帧数=" + 转字符串(长(帧列)))
  设 序号 为 0
  当 序号 < 长(帧列):
    设 解析 为 解析插件事件帧(帧列[序号])
    设 前缀 为 "帧" + 转字符串(序号) + "."
    打印(前缀 + "解析=" + 转字符串(字典获取(解析, "kind", "")))
    如果 字典获取(解析, "kind", "") == "frame":
      设 内 为 解析["frame"]
      打印(前缀 + "类型=" + 转字符串(字典获取(内, "type", "")))
      打印(前缀 + "id=" + 转字符串(字典获取(内, "id", "")))
    设 序号 为 序号 + 1
  打印("无变化=" + 转字符串(长(轮.轮询(101.2, 表乙))))
  打印("轮询次数=" + 转字符串(轮.轮询次数))
  打印("变更次数=" + 转字符串(轮.变更次数))
  打印("快照间隔=" + 转字符串(轮.快照()["轮询间隔毫秒"]))

主程()
'''
    _, v = _run_driver(tmp_path, src, {
        'T1834_A': str(paths['甲']), 'T1834_B': str(paths['乙'])})
    assert v['默认间隔'] == '500'
    assert v['开发1'] == 'True' and v['开发true'] == 'True'
    assert v['开发空'] == 'False' and v['开发off'] == 'False'
    assert v['生产帧'] == '0' and v['生产次数'] == '0'
    assert v['间隔'] == '500'
    assert v['首查'] == '0'
    assert v['未到点'] == '0'
    assert v['到点帧数'] == '2'
    assert v['帧0.解析'] == 'frame' and v['帧0.类型'] == 'graph'
    assert v['帧1.解析'] == 'frame' and v['帧1.类型'] == 'rebuilt'
    assert v['帧1.id'] == '乙'
    assert v['无变化'] == '0'
    assert v['轮询次数'] == '3'
    assert v['变更次数'] == '1'
    assert v['快照间隔'] == '500'


def test_sse_endpoint_and_frame_three_state_compat(tmp_path):
    """GET /plugins/events 连接 graph 帧 + SSE 编码；未知帧 unknown、非法 invalid。"""
    lp, root, paths = _make_plugin_root(tmp_path)
    src = r'''
从 web服务器 导入 处理插件事件, HMR确保轮询器, HMR停止服务, HMR服务快照
从 HMR图 导入 编码HMR帧
从 客户端HMR事件 导入 解析插件事件帧
从 文件系统 导入 路径连接
打印("未知=" + 解析插件事件帧(["type": "plugin-added", "id": "新插件"])["kind"])
打印("非法无类型=" + 解析插件事件帧(["id": "x"])["kind"])
打印("非法非字典=" + 解析插件事件帧("oops")["kind"])
打印("非法坏graph=" + 解析插件事件帧(["type": "graph", "graph": "x"])["kind"])
打印("非法坏rebuilt=" + 解析插件事件帧(["type": "rebuilt", "id": "x"])["kind"])
设 轮询器 为 HMR确保轮询器(环境变量("T1834_ROOT", ""))
设 快照 为 HMR服务快照()
打印("生产运行=" + 转字符串(快照["运行"]))
打印("轮询间隔=" + 转字符串(快照["轮询器"]["轮询间隔毫秒"]))
设 响应 为 处理插件事件(["方法": "GET", "路径": "/plugins/events?once=1"], "once=1")
打印("状态=" + 转字符串(响应["状态"]))
打印("内容类型=" + 转字符串(响应["头"]["Content-Type"]))
设 体 为 响应["体"]
打印("前缀=" + 转字符串(体[0:6]))
打印("后缀正确=" + 转字符串(体[长(体) - 2:] == "\n\n"))
打印("无流=" + 转字符串(字典获取(响应, "流响应", 空) == 空))
设 原文 为 编码HMR帧(["type": "graph", "graph": ["rows": []]])
打印("编码前缀=" + 转字符串(原文[0:6]))
打印("编码后缀正确=" + 转字符串(原文[长(原文) - 2:] == "\n\n"))
设 解析 为 解析插件事件帧(["type": "graph", "graph": ["rows": []]])
打印("图解析=" + 解析["kind"])
打印("图类型=" + 转字符串(解析["frame"]["type"]))
'''
    _, v = _run_driver(tmp_path, src, {
        'LIGHTPLUGIN': str(lp), 'T1834_ROOT': str(root)})
    assert v['未知'] == 'unknown'
    assert v['非法无类型'] == 'invalid'
    assert v['非法非字典'] == 'invalid'
    assert v['非法坏graph'] == 'invalid'
    assert v['非法坏rebuilt'] == 'invalid'
    assert v['生产运行'] == 'False'  # 非开发模式不启动轮询线程
    assert v['轮询间隔'] == '500'
    assert v['状态'] == '200'
    assert v['内容类型'].startswith('text/event-stream')
    assert v['前缀'] == 'data: '
    assert v['后缀正确'] == 'True'
    assert v['无流'] == 'True'
    assert v['编码前缀'] == 'data: '
    assert v['编码后缀正确'] == 'True'
    assert v['图解析'] == 'frame' and v['图类型'] == 'graph'


def _assert_only_changed_rebuilt(frames, old_graph, new_graph):
    """验收不变式：rebuilt 集合必须恰等于 revision 变化的 row 集合。"""
    old_rev = {r['id']: r['rev'] for r in old_graph['rows']}
    new_rev = {r['id']: r['rev'] for r in new_graph['rows']}
    changed = {rid for rid in new_rev if old_rev.get(rid) != new_rev[rid]}
    rebuilt = [f['id'] for f in frames if f.get('type') == 'rebuilt']
    assert len(rebuilt) == len(set(rebuilt)), '一个 row 不得重复 rebuilt'
    assert set(rebuilt) == changed, (
        'rebuilt 集合 %r 与变化 row 集合 %r 不一致' % (rebuilt, changed))
    assert len([f for f in frames if f.get('type') == 'graph']) <= 1


def test_anti_run_full_frames_must_be_red():
    """反跑点：全量 row 都发 rebuilt（未变 row 也发）→ 断言必红。"""
    old = {'rows': [{'id': '甲', 'rev': '1-1'}, {'id': '乙', 'rev': '2-2'}]}
    new = {'rows': [{'id': '甲', 'rev': '1-2'}, {'id': '乙', 'rev': '2-2'}]}
    good = [{'type': 'graph', 'graph': new},
            {'type': 'rebuilt', 'id': '甲', 'rev': '1-2'}]
    _assert_only_changed_rebuilt(good, old, new)
    full_bad = [{'type': 'graph', 'graph': new},
                {'type': 'rebuilt', 'id': '甲', 'rev': '1-2'},
                {'type': 'rebuilt', 'id': '乙', 'rev': '2-2'}]
    with pytest.raises(AssertionError):
        _assert_only_changed_rebuilt(full_bad, old, new)


def test_static_wiring_and_polling_not_inotify():
    """静态接线：HMR图 纯逻辑、插件启停 收集入口、web服务器 路由与 500ms。"""
    hmr = open(os.path.join(ROOT, 'src', 'HMR图.light'), encoding='utf-8').read()
    assert 'st_mtime_ns' in hmr and 'st_size' in hmr
    assert 'inotify' in hmr  # 注释说明不用 inotify（轮询）
    assert 'HMR轮询默认毫秒 为 500' in hmr
    qg = open(os.path.join(ROOT, 'src', '插件启停.light'), encoding='utf-8').read()
    assert '收集HMR插件表' in qg and 'HMR初始图' in qg
    web = open(os.path.join(ROOT, 'src', 'web服务器.light'), encoding='utf-8').read()
    assert '路径 == HMR事件端点' in web
    assert '插件事件流' in web and '处理插件事件' in web
    assert 'HMR后台循环' in web and '0.05' in web  # 50ms tick + 500ms 逻辑节流
    ev = open(os.path.join(ROOT, 'src', '客户端HMR事件.light'), encoding='utf-8').read()
    assert 'rebuilt' in ev and 'graph' in ev and 'unknown' in ev
