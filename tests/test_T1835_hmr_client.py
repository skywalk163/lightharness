# -*- coding: utf-8 -*-
"""T-1835（D2）HMR 前端消费队列：invalidate→prefetch→绑定 revision，只替换变化插件。

验收判据：
1. 前端消费 /plugins/events：graph 建图；rebuilt 进 invalidate→prefetch→绑定 revision 队列；
   只替换变化插件模块，不整体刷新页面；保留运行中 turn / 排队消息 / 草稿。
2. 复用 src/客户端HMR事件.light 帧语义：graph/rebuilt/unknown/invalid；未知帧忽略、非法帧不崩。
3. node 单测覆盖：只替换变化插件、保留状态、未知/非法帧处理，以及过期预取丢弃/失败保留旧模块。
4. app.js 真接线（webui_harness 真 app.js + DOM 桩）：丢帧处理后 streaming/queue/草稿/消息行不变，
   仅 hmrModules[id] 变化；反跑：删掉 rebuilt→prefetch→绑定链路契约必红。
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE_TEST = os.path.join(ROOT, 'tests', 'hmr_client_node_test.js')
HMR_CLIENT = os.path.join(ROOT, 'webui', 'hmr-client.js')
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
EVENTS_LIGHT = os.path.join(ROOT, 'src', '客户端HMR事件.light')


def _read(path):
    with open(path, 'r', encoding='utf-8') as fh:
        return fh.read()


def test_node_hmr_client_full():
    proc = subprocess.run(['node', NODE_TEST], cwd=ROOT, capture_output=True,
                          text=True, timeout=90)
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode == 0, out[-3000:]
    assert 'hmr-client: ' in out and 'failed' in out, out[-1000:]
    assert '0 failed' in out, out[-1000:]


def test_node_syntax_check():
    for rel in ('webui/hmr-client.js', 'webui/app.js'):
        proc = subprocess.run(['node', '--check', os.path.join(ROOT, rel)],
                              cwd=ROOT, capture_output=True, text=True, timeout=60)
        assert proc.returncode == 0, rel + ': ' + (proc.stdout + proc.stderr)[-2000:]


def _hmr_client_contract(src):
    """反跑用契约：关键链路与安全护栏缺一即失败。"""
    need = [
        'function parsePluginEventFrame',
        'type === "rebuilt"',
        'type === "graph"',
        '"unknown"',
        '"invalid"',
        'client.loadModule',
        'client.replaceModule',
        'invalidate(parsed.frame.id, parsed.frame.rev)',
        'pending[id] !== task',
        'function createClient',
    ]
    for token in need:
        if token not in src:
            return False, '缺关键链路: ' + token
    i_load = src.index('client.loadModule(info)')
    i_rep = src.index('client.replaceModule({')
    if not (i_load < i_rep):
        return False, '顺序错误：prefetch 必须在 bind(replaceModule) 之前'
    if 'location.reload' in src or 'window.location' in src:
        return False, 'HMR 客户端不得整体刷新页面'
    return True, ''


def test_hmr_client_contract_and_anti_run():
    src = _read(HMR_CLIENT)
    ok, why = _hmr_client_contract(src)
    assert ok, why
    # 反跑：删掉 rebuilt 分支的 invalidate 入队 → 契约必红
    broken = src.replace('invalidate(parsed.frame.id, parsed.frame.rev);', '', 1)
    ok2, _ = _hmr_client_contract(broken)
    assert not ok2, '反跑失败：删掉 rebuilt 入队后契约仍绿'


def test_frame_semantics_align_light():
    js = _read(HMR_CLIENT)
    lt = _read(EVENTS_LIGHT)
    for token in ('graph', 'rebuilt', 'unknown', 'invalid', '/plugins/events'):
        assert token in js, 'hmr-client 缺帧语义词: ' + token
        assert token in lt, '客户端HMR事件 缺帧语义词: ' + token
    # JS 解析分支与 light 一致：rebuilt 校验 id/rev 字符串，graph 校验 graph 字典
    assert 'typeof value.id === "string" && typeof value.rev === "string"' in js
    assert 'hasOwn(value, "graph") && isDict(value.graph)' in js
    assert 'if (typeof type === "string") return { kind: "unknown" };' in js


def _app_hmr_block(src):
    start = src.find('// ---------- T-1835（D2）：HMR 前端消费队列接线')
    assert start >= 0, 'app.js 缺 T-1835 HMR 接线块'
    end = src.find('// T-0454：测试专用调试钩子', start)
    assert end > start, 'app.js HMR 块边界异常'
    return src[start:end]


def test_app_static_hmr_wiring():
    src = _read(APP_JS)
    block = _app_hmr_block(src)
    assert '"/plugins/events"' in block, '未消费 /plugins/events'
    assert 'hmr-client.js' in block, '未接 hmr-client.js 载入'
    assert 'hmrReplaceModule' in block and 'hmrModules[info.id]' in block
    assert 'hmrHandleFrame' in block and 'hmrFeedText' in block
    assert 'location.reload' not in block, 'HMR 接线不得 reload 页面'
    assert 'localQueue.length = 0' not in block and 'localQueue = []' not in block, '不得清排队消息'
    assert 'inputEl.value = ""' not in block, '不得清输入框草稿'
    assert 'hmrHandleFrame: hmrHandleFrame' in src, '测试探针缺 hmrHandleFrame'
    assert 'hmrSnapshot: hmrSnapshot' in src, '测试探针缺 hmrSnapshot'


_CASES_JS = r'''
function assert(cond, msg) { if (!cond) throw new Error(msg); }
const CASES = {
  async appHmrPreservesStateAndReplacesOnlyChanged() {
    const input = document.getElementById('input');
    input.value = '半截未发送草稿';
    T.setStreaming(true);
    T.enqueueLocal('本地排队待发消息');
    T.setServerBusy(true);
    const beforeState = JSON.stringify(T.state());
    const beforeDraft = input.value;
    const beforeRows = document.getElementById('messages').children.length;
    assert(T.state().streaming === true, '前置：应处于运行中');
    assert(T.state().queue === 1, '前置：应有排队消息');
    assert(T.state().draft === undefined || true, 'noop');

    // graph 建图：不替换任何插件模块
    await T.hmrHandleFrame({ type: 'graph', graph: { version: 1, rows: [
      { id: '甲', rev: '1-1', title: '甲插件' },
      { id: '乙', rev: '2-1', title: '乙插件' }
    ] } });
    let snap = T.hmrSnapshot();
    assert(snap.client.graph.rows.length === 2, 'graph 应建图 2 行');
    assert(Object.keys(snap.modules).length === 0, 'graph 不应替换模块');
    assert(global.__hmrLoads.length === 0, 'graph 不应 prefetch');

    // rebuilt 甲 1-2：invalidate→prefetch→bind，仅替换甲模块
    await T.hmrHandleFrame({ type: 'rebuilt', id: '甲', rev: '1-2' });
    assert(global.__hmrLoads.join(',') === '甲@1-2', 'prefetch 应只装载甲 1-2');
    assert(global.__hmrReplaced.join(',') === '甲@1-2', 'bind 应只替换甲 1-2');
    snap = T.hmrSnapshot();
    assert(snap.modules['甲'] && snap.modules['甲'].rev === '1-2', '甲模块 rev 应绑定 1-2');
    assert(!snap.modules['乙'], '未变乙不得被替换');
    assert(snap.client.modules['甲'].rev === '1-2', 'client modules 甲 rev');
    assert(!snap.client.modules['乙'], 'client modules 不含乙');

    // SSE 文本分片：graph + 仅乙变化 + 未知帧 + 非法帧 + 坏 JSON；只替换变化插件
    const sse = [
      'data: {"type":"graph","graph":{"rows":[{"id":"甲","rev":"1-2"},{"id":"乙","rev":"2-1"}]}}\n\n',
      'data: {"type":"rebuilt","id":"乙","rev":"2-2"}\n\n',
      'data: {"type":"future-event","id":"甲"}\n\n',
      'data: {"type":"rebuilt","id":"甲"}\n\n',
      'data: broken-json\n\n'
    ].join('');
    await T.hmrFeedText(sse);
    snap = T.hmrSnapshot();
    assert(global.__hmrLoads.indexOf('乙@2-2') >= 0, 'SSE rebuilt 乙应预取');
    assert(global.__hmrReplaced.indexOf('乙@2-2') >= 0, 'SSE rebuilt 乙应绑定');
    assert(snap.modules['乙'] && snap.modules['乙'].rev === '2-2', '乙模块 rev=2-2');
    assert(snap.modules['甲'] && snap.modules['甲'].rev === '1-2', '甲保持 1-2 未被误替换');
    assert(snap.client.stats.unknown >= 1, '未知帧应记 unknown 忽略');
    assert(snap.client.stats.invalid >= 2, '非法帧/坏 JSON 应记 invalid 不崩');

    // 运行中 turn / 排队 / 草稿 / 消息区完全保留
    assert(JSON.stringify(T.state()) === beforeState, '运行态/排队被 HMR 改动: ' + JSON.stringify(T.state()));
    assert(input.value === beforeDraft, '草稿被 HMR 改动');
    assert(document.getElementById('messages').children.length === beforeRows, '消息区被 HMR 改动');
    assert(global.__lhReloaded === 0, 'HMR 不得触发页面 reload');

    T.hmrStop();
    T.setServerBusy(false);
    return true;
  }
};
'''


def test_app_behavior_preserves_turn_queue_draft(tmp_path):
    from tests.webui_harness import run_case
    client_path = HMR_CLIENT.replace('\\', '/')
    pre = (
        'global.__lhReloaded = 0;\n'
        'try { if (global.location) global.location.reload = function () { global.__lhReloaded++; }; } catch (e) {}\n'
        'global.LHMRClient = require(%s);\n'
        'global.__hmrLoads = [];\n'
        'global.__hmrReplaced = [];\n'
        'global.LHPluginModuleLoader = {\n'
        '  load: function (id, rev, row) {\n'
        '    global.__hmrLoads.push(id + "@" + rev);\n'
        '    return Promise.resolve({ id: id, rev: rev, row: row, code: rev });\n'
        '  },\n'
        '  replace: function (id, rev, payload, row) {\n'
        '    global.__hmrReplaced.push(id + "@" + rev);\n'
        '  }\n'
        '};\n'
    ) % json.dumps(client_path)
    rc, out, err = run_case(tmp_path, _CASES_JS,
                            'appHmrPreservesStateAndReplacesOnlyChanged',
                            pre_case_js=pre)
    assert rc == 0, 'app HMR 行为用例失败:\nSTDOUT:\n%s\nSTDERR:\n%s' % (out[-3000:], err[-3000:])
    assert 'CASE_OK' in out, out[-1000:]
