# -*- coding: utf-8 -*-
"""T-1842（D3）HMR 端到端验收：改插件 → 仅替换变化插件、页面不刷新、会话/草稿保留。

链路（每步都走真实实现，不用假图假帧）：
1. 真起 `examples/运行Web服务器.light`（临时 LIGHTPLUGIN 两个插件 甲/乙，HARNESS_HMR=1），
   HTTP GET `/plugins/events?once=1` 拿到真实连接 graph 帧（row 的 rev = mtime_ns-size）；
2. 改写 甲 入口文件（同一整数秒内只改 mtime_ns，size 不变），用 D1 `HMR轮询器`
   （开发模式）对真实文件收集表做变更检测：只产 graph + 仅 甲 的 rebuilt，乙 不重建；
   帧编码为真实 SSE 文本，并追加未知帧/非法帧/坏 JSON 做前向兼容输入；
3. `tests/hmr_e2e_node_test.js` 用同一 fixture 驱动 D2 `webui/hmr-client.js`：
   仅 prefetch/replace 变化插件、顺序 invalidate→prefetch→bind revision、未知/非法不崩；
4. `webui_harness` 加载真 `webui/app.js` + 真 `webui/hmr-client.js`：运行中 turn、排队消息、
   输入草稿、消息区在 HMR 消费前后完全保留；只替换变化插件模块槽，不 reload 页面；
   未知帧忽略、非法帧不崩（前向兼容）。
"""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SERVER_SCRIPT = os.path.join(ROOT, 'examples', '运行Web服务器.light')
HMR_CLIENT = os.path.join(ROOT, 'webui', 'hmr-client.js')
NODE_E2E = os.path.join(ROOT, 'tests', 'hmr_e2e_node_test.js')
TOKEN = 't1842-token'
BOOT_TIMEOUT = 120


def _clean_env(extra=None):
    drop = ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE',
            'HARNESS_WEB_TOKEN', 'HARNESS_ENDPOINT', 'HARNESS_API_KEY',
            'HARNESS_MODEL', 'HARNESS_MODEL_CONTEXT_WINDOW', 'HARNESS_MAX_STEPS',
            'HARNESS_QUEUE_TIMEOUT', 'LH_STOP_GRACE_SEC', 'HARNESS_TOKEN',
            'HARNESS_HMR', 'HARNESS_DEV_MODE', 'HARNESS_HOME',
            'HARNESS_PORT_FILE', 'HARNESS_WEB_MOCK', 'HARNESS_WEB_LIFETIME',
            'HARNESS_WEB_NO_OPEN', 'LIGHTPLUGIN', 'LIGHTPLUGIN_TOOL_MAP',
            'T1842_ROOT', 'T1842_OLD_GRAPH', 'T1842_FRAMES', 'T1842_SSE')
    env = {k: v for k, v in os.environ.items() if k not in drop}
    here = ROOT
    for _ in range(6):
        here = os.path.dirname(here)
        if not here or here == os.path.dirname(here):
            break
        for key, repo in (('LIGHTPLUGIN', 'lightplugin'), ('LIGHT_MERGE', 'light-merge')):
            cand = os.path.join(here, repo)
            if os.path.isdir(cand) and key not in env:
                env[key] = cand
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra:
        env.update(extra)
    return env


def _make_plugin_tree(tmp_path):
    """临时 lightplugin：甲/乙 真实插件入口 + 工具总表 + 最小生产挂载桩。"""
    lp = tmp_path / 'lightplugin'
    plugin_dir = lp / '插件'
    integration = lp / '集成'
    integration.mkdir(parents=True)
    contents = {}
    paths = {}
    for name in ('甲', '乙'):
        d = plugin_dir / name
        d.mkdir(parents=True)
        # 甲 v1/v2 等长，保证改文件后 size 不变（revision 只能靠 mtime_ns 变化）
        body = ('# 占位v1\n段落 挂载(注册表):\n  返回 0\n')
        p = d / (name + '.light')
        p.write_text(body, encoding='utf-8')
        contents[name] = body
        paths[name] = p
    (integration / '工具总表.json').write_text(json.dumps({
        'plugins': {
            '甲': {'tools': ['工具甲']},
            '乙': {'tools': ['工具乙']},
        }
    }, ensure_ascii=False), encoding='utf-8')
    (integration / '生产挂载.light').write_text(
        '# T-1842 测试桩：不挂真实 70 插件，避免依赖兄弟仓完整目录\n'
        '段落 挂载全部插件(注册表):\n  返回 注册表\n\n导出 挂载全部插件\n',
        encoding='utf-8')
    # 同一整数秒内不同 ns，验证 revision 使用 mtime_ns 而非秒级 mtime
    base_sec = 1700000000
    base_ns = base_sec * 10**9 + 111
    for p in paths.values():
        os.utime(p, ns=(base_ns, base_ns))
    return lp, plugin_dir, paths, contents, base_sec


class _Server:
    def __init__(self, tmp_path, lp, work):
        self.work = work
        self.port_file = work / 'port.txt'
        self.log_path = tmp_path / 'server.log'
        env = _clean_env({
            'LIGHTPLUGIN': str(lp),
            'HARNESS_HMR': '1',
            'HARNESS_WEB_MOCK': '1',
            'HARNESS_TOKEN': TOKEN,
            'HARNESS_WEB_TOKEN': TOKEN,
            'HARNESS_WEB_NO_OPEN': '1',
            'HARNESS_PORT_FILE': str(self.port_file),
            'HARNESS_HOME': str(work),
            'HARNESS_WEB_LIFETIME': '120',
        })
        self._log = open(self.log_path, 'w', encoding='utf-8')
        self.proc = subprocess.Popen(
            [sys.executable, RUNNER, SERVER_SCRIPT],
            stdout=self._log, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', cwd=str(work), env=env)
        self.port = self._wait_port()

    def _wait_port(self):
        end = time.time() + BOOT_TIMEOUT
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError('Web 服务器提前退出：' + self.log()[-2000:])
            try:
                raw = self.port_file.read_text(encoding='utf-8').strip()
            except OSError:
                raw = ''
            if raw:
                try:
                    with socket.create_connection(('127.0.0.1', int(raw)), timeout=1):
                        return int(raw)
                except OSError:
                    pass
            time.sleep(0.2)
        raise RuntimeError('Web 服务器 %ds 未就绪：%s' % (BOOT_TIMEOUT, self.log()[-2000:]))

    def log(self):
        try:
            self._log.flush()
            return self.log_path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            return ''

    def stop(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=8)
        except Exception:
            try:
                self.proc.kill()
                self.proc.wait(timeout=5)
            except Exception:
                pass
        try:
            self._log.close()
        except Exception:
            pass


def _http_graph(server):
    conn = http.client.HTTPConnection('127.0.0.1', server.port, timeout=20)
    try:
        conn.request('GET', '/plugins/events?once=1',
                     headers={'X-Auth-Token': TOKEN})
        resp = conn.getresponse()
        body = resp.read().decode('utf-8', 'replace')
        status = resp.status
        ctype = resp.getheader('Content-Type') or ''
    finally:
        conn.close()
    assert status == 200, 'GET /plugins/events?once=1 状态应为 200，日志：' + server.log()[-1500:]
    assert ctype.startswith('text/event-stream'), 'SSE Content-Type 异常: ' + ctype
    assert body.startswith('data: ') and body.endswith('\n\n'), 'SSE 帧编码异常: ' + repr(body[:120])
    frame = json.loads(body[len('data: '):-2])
    return frame, body


@pytest.fixture(scope='module')
def hmr_e2e_artifact(tmp_path_factory):
    """一次真实链路产出：HTTP graph → 改甲文件 → D1 轮询帧 → fixture（供 node/app 消费）。"""
    tmp_path = tmp_path_factory.mktemp('t1842_e2e')
    lp, plugin_dir, paths, contents, base_sec = _make_plugin_tree(tmp_path)
    work = tmp_path / 'work'
    work.mkdir()
    server = _Server(tmp_path, lp, work)
    try:
        # 1) 真实 HTTP 服务器连接 graph 帧
        frame, raw_body = _http_graph(server)
        assert frame.get('type') == 'graph', '连接首帧应为 graph：%r' % frame
        graph = frame['graph']
        assert graph.get('count') == 2, 'graph 应含两个插件 row：%r' % graph
        rows = {r['id']: r for r in graph.get('rows', [])}
        assert set(rows.keys()) == {'甲', '乙'}, '插件 row 集合异常: %r' % list(rows.keys())
        for name in ('甲', '乙'):
            st = os.stat(paths[name])
            want_rev = '%d-%d' % (st.st_mtime_ns, st.st_size)
            assert rows[name]['rev'] == want_rev, (
                '%s row rev 应为 mtime_ns-size=%s，实际 %s'
                % (name, want_rev, rows[name]['rev']))
        old_graph_path = tmp_path / 'old_graph.json'
        old_graph_path.write_text(json.dumps(graph, ensure_ascii=False), encoding='utf-8')

        # 2) 改写 甲 入口文件：同一整数秒、同 size，仅 mtime_ns 变；乙 不动
        st_jia_before = os.stat(paths['甲'])
        v2_body = contents['甲'].replace('占位v1', '占位v2')
        assert len(v2_body.encode('utf-8')) == len(contents['甲'].encode('utf-8'))
        paths['甲'].write_text(v2_body, encoding='utf-8')
        new_ns = base_sec * 10**9 + 999
        os.utime(paths['甲'], ns=(new_ns, new_ns))
        st_jia = os.stat(paths['甲'])
        assert int(st_jia.st_mtime) == int(st_jia_before.st_mtime) == base_sec, \
            '应保持同一秒（验证 ns 级 revision）'
        assert st_jia.st_size == st_jia_before.st_size, '应保持同 size（验证 ns 级 revision）'
        assert st_jia.st_mtime_ns != st_jia_before.st_mtime_ns
        old_revs = {r['id']: r['rev'] for r in graph['rows']}
        new_rev_jia = '%d-%d' % (st_jia.st_mtime_ns, st_jia.st_size)

        # 3) 用真实 D1 HMR轮询器检测文件变更，产出 graph + 仅甲 rebuilt 帧
        driver = tmp_path / 'driver.light'
        driver.write_text(r'''
从 HMR图 导入 HMR轮询器, 编码HMR帧
从 插件启停 导入 收集HMR插件表
从 文件系统 导入 读取文件, 写入文件
从 JSON 导入 解析JSON, 序列化JSON

段落 主程():
  设 根 为 环境变量("T1842_ROOT", "")
  设 映射 为 {"甲": ["工具甲"], "乙": ["工具乙"]}
  设 旧图 为 解析JSON(读取文件(环境变量("T1842_OLD_GRAPH", "")))
  设 轮 为 新建 HMR轮询器(空, ["开发模式": 真])
  设 忽略设图 为 轮.设图(旧图)
  设 新表 为 收集HMR插件表(根, 映射)
  设 帧列 为 轮.轮询(100.0, 新表)
  写入文件(环境变量("T1842_FRAMES", ""), 序列化JSON(帧列))
  设 sse 为 ""
  遍历 帧 之 帧列:
    设 sse 为 sse + 编码HMR帧(帧)
  # 前向兼容输入：未知帧、非法帧（缺 rev）、坏 JSON
  设 sse 为 sse + 编码HMR帧(["type": "plugin-diagnostic", "id": "甲", "note": "future"])
  设 sse 为 sse + 编码HMR帧(["type": "rebuilt", "id": "甲"])
  设 sse 为 sse + "data: {bad-json\n\n"
  写入文件(环境变量("T1842_SSE", ""), sse)
  打印("帧数=" + 转字符串(长(帧列)))
  打印("轮询次数=" + 转字符串(轮.轮询次数))
  打印("变更次数=" + 转字符串(轮.变更次数))

主程()
''', encoding='utf-8')
        frames_path = tmp_path / 'frames.json'
        sse_path = tmp_path / 'frames.sse'
        env = _clean_env({
            'LIGHTPLUGIN': str(lp),
            'T1842_ROOT': str(work),
            'T1842_OLD_GRAPH': str(old_graph_path),
            'T1842_FRAMES': str(frames_path),
            'T1842_SSE': str(sse_path),
        })
        proc = subprocess.run(
            [sys.executable, RUNNER, str(driver)],
            cwd=ROOT, env=env, capture_output=True, text=True,
            timeout=90, encoding='utf-8', errors='replace')
        assert proc.returncode == 0, 'D1 轮询驱动失败:\n%s\n%s' % (proc.stdout, proc.stderr)
        frames = json.loads(frames_path.read_text(encoding='utf-8'))
        sse = sse_path.read_text(encoding='utf-8')
    finally:
        server.stop()

    artifact = {
        'frames': frames,
        'sse': sse,
        'old_graph': graph,
        'old_revs': old_revs,
        'changed_id': '甲',
        'unchanged_id': '乙',
        'new_rev': new_rev_jia,
        'old_rev': old_revs['甲'],
        'unchanged_rev': old_revs['乙'],
        'tmp_path': tmp_path,
    }
    fixture_path = tmp_path / 'fixture.json'
    fixture_path.write_text(json.dumps({
        'frames': frames,
        'sse': sse,
        'changed_id': '甲',
        'unchanged_id': '乙',
        'new_rev': new_rev_jia,
        'old_rev': old_revs['甲'],
        'old_graph': graph,
    }, ensure_ascii=False), encoding='utf-8')
    artifact['fixture_path'] = fixture_path
    return artifact


@pytest.mark.timeout(180)
def test_d1_server_graph_and_file_change_only_rebuilt_changed(hmr_e2e_artifact):
    """D1 端到端：真实 HTTP graph + 改一个入口文件 → 仅变化 row 的 revision/rebuilt。"""
    a = hmr_e2e_artifact
    frames = a['frames']
    assert len(frames) == 2, '应产 graph + 1 条 rebuilt，实际 %d 帧：%r' % (len(frames), frames)
    assert frames[0]['type'] == 'graph', '首帧应为 graph'
    assert frames[1]['type'] == 'rebuilt', '次帧应为 rebuilt'
    assert frames[1]['id'] == '甲', 'rebuilt 应只指向变化的甲'
    assert frames[1]['rev'] == a['new_rev'], 'rebuilt.rev 应等于新 mtime_ns-size'
    assert frames[1]['rev'] != a['old_rev'], '甲 revision 应已变化（同秒同 size 仅 ns 变）'
    new_rows = {r['id']: r for r in frames[0]['graph']['rows']}
    assert new_rows['甲']['rev'] == a['new_rev']
    assert new_rows['乙']['rev'] == a['unchanged_rev'] == a['old_revs']['乙']
    assert new_rows['乙']['rev'] == a['old_revs']['乙'], '未变乙 revision 不得变化'
    assert not any(f.get('type') == 'rebuilt' and f.get('id') == '乙' for f in frames), \
        '未变乙不得发 rebuilt'
    # SSE 文本：D1 编码帧 + 未知帧 + 非法帧 + 坏 JSON（前端前向兼容）
    sse = a['sse']
    assert sse.count('data: ') >= 4, 'SSE 文本应包含真实帧与兼容性垃圾帧'
    assert '"type": "plugin-diagnostic"' in sse and 'bad-json' in sse


@pytest.mark.timeout(120)
def test_d2_node_client_consumes_fixture_only_replaces_changed(hmr_e2e_artifact):
    """D2 node 端到端：D1 真实帧 → hmr-client 仅替换变化插件，状态保留、未知/非法不崩。"""
    proc = subprocess.run(
        ['node', NODE_E2E, str(hmr_e2e_artifact['fixture_path'])],
        cwd=ROOT, capture_output=True, text=True, timeout=60)
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode == 0, out[-3000:]
    assert 'OK hmr-e2e node' in out, out[-1000:]


_APP_CASES_JS = r'''
function assert(cond, msg) { if (!cond) throw new Error(msg); }
const CASES = {
  async appHmrE2EOnlyReplacesChangedAndPreservesState() {
    const input = document.getElementById('input');
    input.value = '会话草稿：尚未发送';
    T.setStreaming(true);
    T.enqueueLocal('排队中的消息');
    T.setServerBusy(true);
    const beforeState = JSON.stringify(T.state());
    const beforeDraft = input.value;
    const beforeRows = document.getElementById('messages').children.length;
    assert(T.state().streaming === true, '前置：运行中 turn');
    assert(T.state().queue === 1, '前置：排队消息 1 条');

    await T.hmrFeedText(__SSE__);
    const snap = T.hmrSnapshot();
    assert(global.__hmrLoads.join(',') === '甲@' + __NEW_REV__, 'prefetch 应只装载甲新 rev；实际 ' + global.__hmrLoads.join(','));
    assert(global.__hmrReplaced.join(',') === '甲@' + __NEW_REV__, 'bind 应只替换甲新 rev；实际 ' + global.__hmrReplaced.join(','));
    assert(snap.modules['甲'] && snap.modules['甲'].rev === __NEW_REV__, '甲模块槽应绑定新 revision');
    assert(!snap.modules['乙'], '未变乙不得被替换/重建');
    assert(snap.client.modules['甲'].rev === __NEW_REV__, 'client 甲模块 revision 匹配');
    assert(!snap.client.modules['乙'], 'client 未变乙不重建');
    assert(snap.client.graph.count === 2, 'graph 建图 2 行');
    assert(snap.client.stats.unknown >= 1, '未知帧应被忽略并计数');
    assert(snap.client.stats.invalid >= 2, '非法帧/坏 JSON 应忽略不崩并计数');
    assert(snap.client.stats.errors === 0, '未知/非法帧不应引发队列错误');

    assert(JSON.stringify(T.state()) === beforeState, '运行中 turn/排队状态被 HMR 改动');
    assert(input.value === beforeDraft, '输入草稿被 HMR 改动');
    assert(document.getElementById('messages').children.length === beforeRows, '消息区被 HMR 改动');
    assert(global.__lhReloaded === 0, 'HMR 不得整体刷新页面');

    T.hmrStop();
    T.setServerBusy(false);
    return true;
  }
};
'''


@pytest.mark.timeout(120)
def test_d2_app_e2e_preserves_turn_queue_draft_and_no_reload(hmr_e2e_artifact, tmp_path):
    """D2 真 app.js 端到端：D1 真实 SSE 帧只替换变化插件，运行中 turn/排队/草稿保留。"""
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
        '    return Promise.resolve({ id: id, rev: rev, row: row });\n'
        '  },\n'
        '  replace: function (id, rev, payload, row) {\n'
        '    global.__hmrReplaced.push(id + "@" + rev);\n'
        '  }\n'
        '};\n'
    ) % json.dumps(client_path)
    cases_js = _APP_CASES_JS.replace('__SSE__', json.dumps(hmr_e2e_artifact['sse'], ensure_ascii=False))
    cases_js = cases_js.replace('__NEW_REV__', json.dumps(hmr_e2e_artifact['new_rev'], ensure_ascii=False))
    rc, out, err = run_case(
        tmp_path, cases_js,
        'appHmrE2EOnlyReplacesChangedAndPreservesState',
        pre_case_js=pre)
    assert rc == 0, '真 app.js HMR E2E 失败:\nSTDOUT:\n%s\nSTDERR:\n%s' % (
        out[-3000:], err[-3000:])
    assert 'CASE_OK' in out, out[-1000:]
