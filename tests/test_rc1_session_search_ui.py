# -*- coding: utf-8 -*-
"""T-1365 判据：侧栏会话全文搜索 UI（流式结果、高亮摘要、骨架、空态、错误重试、跳转）。

覆盖：
  1. 静态契约：sidebar.js 含流式端点、输入监听、AbortController/请求序号、高亮与 slice、
     sitem-result 与骨架/loading 标记；style.css 含结果/高亮/骨架样式；docs/API参考.md 含接口说明；
  2. 行为（tests.webui_harness.run_case，DOM 桩 + fetch/SSE 桩）：
     a. 输入 needle → 命中 2 条 + 完成(完整) → 2 个结果行、mark 文本 == 摘要切片、HTML 转义生效
        （摘要含 <img onerror> 不生成 IMG 元素）、点击结果行跳转 onSelect、总数页脚、请求头带令牌；
     b. 慢查询 A 的迟到帧晚到 → 只显示查询 B 的结果（旧查询被 abort/丢弃）；
     c. 完成帧 完整=false/进度=建索引 → 「仍在建立索引…」提示；错误帧/HTTP 非 2xx → 可重试状态，
        点重试重新发起并可恢复；
     d. 清空输入 → 恢复普通会话列表；新会话按钮清空搜索并恢复普通列表；后端 404 降级标题过滤；
  3. node --check webui/sidebar.js（及 app.js）。
"""
import json
import os
import subprocess

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI = os.path.join(ROOT, 'webui')
SIDEBAR_JS = os.path.join(WEBUI, 'sidebar.js')
APP_JS = os.path.join(WEBUI, 'app.js')
STYLE_CSS = os.path.join(WEBUI, 'style.css')
INDEX_HTML = os.path.join(WEBUI, 'index.html')
API_DOC = os.path.join(ROOT, 'docs', 'API参考.md')


def _run_node(args, timeout=60):
    env = dict(os.environ)
    env['NODE_OPTIONS'] = ''
    proc = subprocess.run(['node'] + args, capture_output=True, timeout=timeout, env=env)
    return (proc.returncode,
            proc.stdout.decode('utf-8', errors='replace'),
            proc.stderr.decode('utf-8', errors='replace'))


def test_node语法检查():
    for path in (SIDEBAR_JS, APP_JS):
        rc, out, err = _run_node(['--check', path])
        assert rc == 0, ('语法检查失败', path, out, err)


def test_静态契约():
    js = open(SIDEBAR_JS, 'r', encoding='utf-8').read()
    for token in ('/api/sessions/search/stream', 'session-search', 'AbortController',
                  '高亮', 'slice(', 'sitem-result', 'sitem-skeleton', 'loading',
                  '仍在建立索引', '无匹配结果', '重试', 'sitem-hit', 'filterItems'):
        assert token in js, ('sidebar.js 缺契约要素', token)
    css = open(STYLE_CSS, 'r', encoding='utf-8').read()
    for token in ('.sitem-result', '.sitem-hit', '.sitem-skeleton', 'lh-skeleton-pulse',
                  '.sb-search-hint', '.sitem-retry'):
        assert token in css, ('style.css 缺样式要素', token)
    html = open(INDEX_HTML, 'r', encoding='utf-8').read()
    assert 'id="session-search"' in html and '搜索会话标题与内容' in html
    doc = open(API_DOC, 'r', encoding='utf-8').read()
    assert '/api/sessions/search/stream' in doc and '/api/sessions/search' in doc
    app = open(APP_JS, 'r', encoding='utf-8').read()
    assert 'Sidebar.clearSearch' in app, '新会话按钮需清空侧栏搜索输入'


_CASES_JS = r'''
const SIDEBAR_SRC = fs.readFileSync(__SIDEBAR_JS__, 'utf-8');

function loadSidebar() {
  eval(SIDEBAR_SRC);
}

function jsonResp(obj, status) {
  const st = status || 200;
  const body = JSON.stringify(obj);
  return {
    ok: st >= 200 && st < 300, status: st,
    headers: { get: function (k) { return 'application/json; charset=utf-8'; } },
    text: function () { return Promise.resolve(body); },
    json: function () { return Promise.resolve(obj); }
  };
}

function sseResp(stream) {
  return {
    ok: true, status: 200,
    headers: { get: function (k) { return 'text/event-stream; charset=utf-8'; } },
    body: stream.body,
    text: function () { return Promise.resolve(''); }
  };
}

function textOf(el) {
  if (!el) return '';
  let s = (el._text != null && el._text !== '') ? String(el._text) : '';
  if (el.children && el.children.length) {
    for (const c of el.children) s += textOf(c);
  } else if (el.textContent != null && s === '') {
    s = String(el.textContent);
  }
  return s;
}

function collect(root, pred) {
  const out = [];
  (function walk(el) {
    if (!el || !el.children) return;
    for (const c of el.children) {
      if (pred(c)) out.push(c);
      walk(c);
    }
  })(root);
  return out;
}

function byClass(root, cls) {
  return collect(root, function (c) {
    return (' ' + String(c.className || '') + ' ').indexOf(' ' + cls + ' ') >= 0;
  });
}

function byTag(root, tag) {
  const T = String(tag).toUpperCase();
  return collect(root, function (c) { return String(c.tagName || '').toUpperCase() === T; });
}

async function settle(n) {
  n = n || 12;
  for (let i = 0; i < n; i++) await Promise.resolve();
  await sleep(0);
  await sleep(0);
}

function setupFetcher(sessions) {
  global.__streams = [];
  function fetcher(url, init) {
    init = init || {};
    const method = String(init.method || 'GET').toUpperCase();
    const u = String(url || '');
    if (u.indexOf('/api/sessions/search/stream') === 0) {
      const s = __lhMakeSseStream([]);
      global.__streams.push({ url: u, init: init, stream: s });
      return Promise.resolve(sseResp(s));
    }
    if (u.indexOf('/api/sessions/search') === 0) {
      return Promise.resolve(jsonResp({ 查询: '', 命中: [], 总数: 0, 完整: true }));
    }
    if (u === '/api/sessions' && method === 'GET') {
      return Promise.resolve(jsonResp(sessions || []));
    }
    if (u === '/api/sessions' && method === 'POST') {
      return Promise.resolve(jsonResp({ id: 'snew', 标题: '新会话' }));
    }
    if (u.indexOf('/api/sessions/') === 0 && method === 'DELETE') {
      return Promise.resolve(jsonResp({ 删除: 'ok' }));
    }
    return Promise.resolve(jsonResp({ items: [], ok: true }));
  }
  __lhSetFetcher(fetcher);
}

function fireInput(val) {
  const el = document.getElementById('session-search');
  el.value = val;
  el.dispatch('input', { target: el });
}

function check(cond, msg) {
  if (!cond) throw new Error('断言失败: ' + msg);
}

const CASES = {

  async searchBasic() {
    global.__lhStrictDom = true;
    const SESSIONS = [
      { id: 's1', 标题: '会话A', 消息数: 2, 最后更新: '2026-12-28T10:00:00' },
      { id: 's2', 标题: '会话B', 消息数: 1, 最后更新: '2026-12-28T09:00:00' }
    ];
    setupFetcher(SESSIONS);
    global.LightHarnessAuth = { token: 'tok-rc1' };
    loadSidebar();
    global.__selected = null;
    Sidebar.init({ onSelect: function (id, meta, hit) { global.__selected = { id: id, meta: meta, hit: hit }; } });
    await settle();
    const list = document.getElementById('session-list');
    check(byClass(list, 'sitem').length === 2, '初始应渲染 2 个普通会话项');
    check(byClass(list, 'sitem-result').length === 0, '初始不应有结果项');

    fireInput('needle');
    // 防抖期内：骨架行 3 条
    check(byClass(list, 'sitem-skeleton').length === 3, '搜索中应显示 3 条骨架行');
    await sleep(220);
    check(global.__streams.length === 1, '防抖后应发起 1 次流式请求');
    const req = global.__streams[0];
    check(req.url.indexOf('/api/sessions/search/stream') === 0, '应请求流式端点');
    check(req.url.indexOf('q=needle') >= 0, 'URL 应带 q=needle: ' + req.url);
    check(req.url.indexOf('scope=global') >= 0, 'URL 应带 scope=global: ' + req.url);
    check(req.url.indexOf('session=') >= 0, 'URL 应带 session=: ' + req.url);
    check(req.init.headers && req.init.headers['X-Auth-Token'] === 'tok-rc1', '请求应携带令牌头');

    const sum1 = '请查 <img onerror=alert(1)> needle 参数';
    const i1 = sum1.indexOf('needle');
    const sum2 = 'needle 第二处 needle';
    const i2 = sum2.indexOf('needle');
    const i2b = sum2.lastIndexOf('needle');
    req.stream.push(__lhSseFrame({
      种类: '命中',
      本批: [
        { 会话标识: 's1', 标题: '会话A <b>标题', 工作目录: '/w1', 得分: 16.0, 字段: '标题',
          摘要: sum1, 高亮: [[i1, i1 + 6]] },
        { 会话标识: 's2', 标题: '会话B', 工作目录: '/w2', 得分: 12.0, 字段: '提示',
          摘要: sum2, 高亮: [[i2, i2 + 6], [i2b, i2b + 6]] }
      ],
      已返回: 2, 完整: true
    }));
    req.stream.push(__lhSseFrame({ 种类: '完成', 总数: 2, 完整: true, 进度: '完成' }));
    req.stream.end();
    await settle();

    check(byClass(list, 'sitem-skeleton').length === 0, '收到结果后骨架行应消失');
    const rows = byClass(list, 'sitem-result');
    check(rows.length === 2, '应渲染 2 个结果行，实际 ' + rows.length);
    check(rows[0].dataset.id === 's1' && rows[1].dataset.id === 's2', '结果行应按返回顺序');
    // 高亮 mark：文本 == 摘要切片
    const marks1 = byClass(rows[0], 'sitem-hit');
    check(marks1.length === 1 && marks1[0].textContent === 'needle', '第一条高亮应等于 needle');
    check(marks1[0].textContent === sum1.slice(i1, i1 + 6), '高亮应等于摘要 slice 结果');
    const marks2 = byClass(rows[1], 'sitem-hit');
    check(marks2.length === 2 && marks2[0].textContent === 'needle' && marks2[1].textContent === 'needle',
      '第二条两段高亮均应为 needle');
    // HTML 转义：不生成 IMG/B 元素，文本保留字面量
    check(byTag(rows[0], 'IMG').length === 0, '摘要中的 <img> 不得生成元素');
    check(byTag(rows[0], 'B').length === 0, '标题中的 <b> 不得生成元素');
    check(textOf(rows[0]).indexOf('<img onerror=alert(1)>') >= 0, '摘要 HTML 应作为纯文本显示');
    check(textOf(rows[0]).indexOf('会话A <b>标题') >= 0, '标题应作为纯文本显示');
    // 字段标签 / 总计
    const fields = byClass(rows[0], 'sitem-field');
    check(fields.length === 1 && textOf(fields[0]) === '标题', '结果行应带字段标签');
    const foot = byClass(list, 'sb-search-total');
    check(foot.length === 1 && textOf(foot[0]).indexOf('2') >= 0, '应显示总数');
    // 点击跳转
    rows[0].dispatch('click');
    check(global.__selected && global.__selected.id === 's1', '点击结果行应调用 onSelect(s1)');
    check(global.__selected.meta && global.__selected.meta.工作目录 === '/w1', '应传元数据');
  },

  async staleFrames() {
    global.__lhStrictDom = true;
    const SESSIONS = [{ id: 's1', 标题: '普通会话', 消息数: 1, 最后更新: '2026-12-28T10:00:00' }];
    setupFetcher(SESSIONS);
    loadSidebar();
    Sidebar.init({ onSelect: function () {} });
    await settle();

    fireInput('first');
    await sleep(220);
    check(global.__streams.length === 1, '查询 A 应发起请求');
    const streamA = global.__streams[0].stream;
    fireInput('second');
    // 旧请求应被 abort
    check(global.__streams[0].init.signal && global.__streams[0].init.signal.aborted === true,
      '新查询应 abort 旧请求');
    await sleep(220);
    check(global.__streams.length === 2, '查询 B 应发起请求');
    const streamB = global.__streams[1].stream;

    // 慢查询 A 的迟到帧晚于 B 到达
    streamA.push(__lhSseFrame({
      种类: '命中', 本批: [{ 会话标识: 'old1', 标题: '旧结果', 工作目录: '/w', 得分: 99, 字段: '标题', 摘要: 'first needle', 高亮: [[6, 12]] }],
      已返回: 1, 完整: true
    }));
    streamA.push(__lhSseFrame({ 种类: '完成', 总数: 1, 完整: true, 进度: '完成' }));
    streamA.end();
    await settle();

    streamB.push(__lhSseFrame({
      种类: '命中',
      本批: [
        { 会话标识: 'new1', 标题: '新结果1', 工作目录: '/w', 得分: 16, 字段: '标题', 摘要: 'second needle', 高亮: [[7, 13]] },
        { 会话标识: 'new2', 标题: '新结果2', 工作目录: '/w', 得分: 12, 字段: '提示', 摘要: 'second needle 2', 高亮: [[7, 13]] }
      ],
      已返回: 2, 完整: true
    }));
    streamB.push(__lhSseFrame({ 种类: '完成', 总数: 2, 完整: true, 进度: '完成' }));
    streamB.end();
    await settle();

    const list = document.getElementById('session-list');
    const rows = byClass(list, 'sitem-result');
    check(rows.length === 2, '应只显示 2 条新结果，实际 ' + rows.length);
    check(rows[0].dataset.id === 'new1' && rows[1].dataset.id === 'new2', '列表应只显示查询 B 的结果');
    check(byClass(list, 'sitem-result').every(function (r) { return r.dataset.id !== 'old1'; }),
      '迟到的旧查询结果不得出现');
  },

  async incompleteAndError() {
    global.__lhStrictDom = true;
    const SESSIONS = [{ id: 's1', 标题: '普通会话', 消息数: 1, 最后更新: '2026-12-28T10:00:00' }];
    setupFetcher(SESSIONS);
    loadSidebar();
    Sidebar.init({ onSelect: function () {} });
    await settle();
    const list = document.getElementById('session-list');

    // 1) 完整=false / 进度=建索引
    fireInput('build');
    await sleep(220);
    const s1 = global.__streams[0].stream;
    s1.push(__lhSseFrame({
      种类: '命中', 本批: [{ 会话标识: 's1', 标题: '普通会话', 工作目录: '/w', 得分: 16, 字段: '标题', 摘要: 'build needle', 高亮: [[6, 12]] }],
      已返回: 1, 完整: false
    }));
    s1.push(__lhSseFrame({ 种类: '完成', 总数: 1, 完整: false, 进度: '建索引' }));
    s1.end();
    await settle();
    let hint = byClass(list, 'sb-search-hint');
    check(hint.length === 1 && textOf(hint[0]).indexOf('仍在建立索引') >= 0,
      '完整=false 时应显示「仍在建立索引…」提示');
    check(byClass(list, 'sitem-result').length === 1, '仍应显示已返回的命中行');
    check(Sidebar.searchState().complete === false, '状态应记录完整=false');

    // 2) 错误帧
    fireInput('boom');
    await sleep(220);
    const s2 = global.__streams[1].stream;
    s2.push(__lhSseFrame({ 种类: '错误', 错误码: 'SESSION_SEARCH_INTERNAL', 错误: '索引引擎炸了' }));
    s2.end();
    await settle();
    let errBox = byClass(list, 'sb-search-error');
    check(errBox.length === 1 && textOf(errBox[0]).indexOf('索引引擎炸了') >= 0, '错误帧应显示错误提示');
    let retry = byClass(list, 'sitem-retry');
    check(retry.length === 1, '错误态应显示重试按钮');
    check(byClass(list, 'sitem-result').length === 0, '错误态不应保留旧结果');

    // 3) 点重试 → 立即重新请求并可恢复
    const before = global.__streams.length;
    retry[0].dispatch('click');
    await settle();
    check(global.__streams.length === before + 1, '重试应立即重新发起搜索请求');
    const s3 = global.__streams[before].stream;
    s3.push(__lhSseFrame({
      种类: '命中', 本批: [{ 会话标识: 's1', 标题: '普通会话', 工作目录: '/w', 得分: 16, 字段: '标题', 摘要: 'boom needle', 高亮: [[5, 11]] }],
      已返回: 1, 完整: true
    }));
    s3.push(__lhSseFrame({ 种类: '完成', 总数: 1, 完整: true, 进度: '完成' }));
    s3.end();
    await settle();
    check(byClass(list, 'sb-search-error').length === 0, '重试成功后错误态应消失');
    check(byClass(list, 'sitem-result').length === 1, '重试成功后应显示结果');

    // 4) HTTP 非 2xx → 可重试错误态
    __lhSetFetcher(function (url, init) {
      init = init || {};
      const u = String(url || '');
      if (u.indexOf('/api/sessions/search/stream') === 0) {
        return Promise.resolve(jsonResp({ 错误码: 'SESSION_SEARCH_INTERNAL', 错误: '后端炸了' }, 500));
      }
      if (u === '/api/sessions') return Promise.resolve(jsonResp(SESSIONS));
      return Promise.resolve(jsonResp({ items: [], ok: true }));
    });
    fireInput('server500');
    await sleep(220);
    await settle();
    errBox = byClass(list, 'sb-search-error');
    check(errBox.length === 1 && textOf(errBox[0]).indexOf('后端炸了') >= 0,
      'HTTP 500 应进入错误态并显示服务端错误: ' + textOf(list));
    check(byClass(list, 'sitem-retry').length === 1, 'HTTP 错误态应有重试按钮');
  },

  async clearAndFallback() {
    global.__lhStrictDom = true;
    const SESSIONS = [
      { id: 's1', 标题: 'Alpha 会话', 消息数: 1, 最后更新: '2026-12-28T10:00:00' },
      { id: 's2', 标题: 'Beta 会话', 消息数: 1, 最后更新: '2026-12-28T09:00:00' }
    ];
    setupFetcher(SESSIONS);
    loadSidebar();
    Sidebar.init({ onSelect: function () {} });
    await settle();
    const list = document.getElementById('session-list');
    const input = document.getElementById('session-search');
    check(byClass(list, 'sitem').length === 2, '初始 2 个普通会话');

    // 搜索
    fireInput('Alpha');
    await sleep(220);
    const st = global.__streams[0].stream;
    st.push(__lhSseFrame({
      种类: '命中', 本批: [{ 会话标识: 's1', 标题: 'Alpha 会话', 工作目录: '/w', 得分: 16, 字段: '标题', 摘要: 'Alpha Alpha', 高亮: [[0, 5]] }],
      已返回: 1, 完整: true
    }));
    st.push(__lhSseFrame({ 种类: '完成', 总数: 1, 完整: true, 进度: '完成' }));
    st.end();
    await settle();
    check(byClass(list, 'sitem-result').length === 1, '搜索态应显示 1 条结果');
    check(byClass(list, 'sitem').length === 1, '搜索态不应混入普通会话项');
    check(Sidebar.searchState().active === true && Sidebar.searchState().status === 'results', '状态应为 results');

    // 清空输入 → 恢复普通列表
    fireInput('');
    check(Sidebar.searchState().active === false && Sidebar.searchState().status === 'idle', '清空应回 idle');
    const items = byClass(list, 'sitem');
    check(items.length === 2, '清空后应恢复 2 个普通会话，实际 ' + items.length);
    check(byClass(list, 'sitem-result').length === 0, '清空后不应残留结果行');
    check(textOf(list).indexOf('Alpha 会话') >= 0 && textOf(list).indexOf('Beta 会话') >= 0,
      '清空后应显示原会话列表');

    // 再次搜索后点「新会话」→ 清空输入并恢复普通列表
    fireInput('Alpha');
    await sleep(220);
    const st2 = global.__streams[global.__streams.length - 1].stream;
    st2.push(__lhSseFrame({
      种类: '命中', 本批: [{ 会话标识: 's1', 标题: 'Alpha 会话', 工作目录: '/w', 得分: 16, 字段: '标题', 摘要: 'Alpha', 高亮: [[0, 5]] }],
      已返回: 1, 完整: true
    }));
    st2.push(__lhSseFrame({ 种类: '完成', 总数: 1, 完整: true, 进度: '完成' }));
    st2.end();
    await settle();
    check(byClass(list, 'sitem-result').length === 1, '应再次显示结果');
    document.getElementById('new-session-btn').click();
    await settle();
    check(input.value === '', '点新会话应清空搜索输入');
    check(Sidebar.searchState().active === false, '点新会话应退出搜索态');
    check(byClass(list, 'sitem').length === 2, '点新会话应恢复普通会话列表');

    // 后端无搜索接口（404）→ 降级为标题过滤普通列表
    __lhSetFetcher(function (url, init) {
      const u = String(url || '');
      if (u.indexOf('/api/sessions/search') === 0) {
        return Promise.resolve(jsonResp({ 错误: 'not found' }, 404));
      }
      if (u === '/api/sessions') return Promise.resolve(jsonResp(SESSIONS));
      return Promise.resolve(jsonResp({ items: [], ok: true }));
    });
    fireInput('Beta');
    await sleep(220);
    await settle();
    const stFallback = Sidebar.searchState();
    check(stFallback.degraded === true && stFallback.active === false, '404 应进入降级标题过滤');
    const filtered = byClass(list, 'sitem');
    check(filtered.length === 1 && textOf(filtered[0]).indexOf('Beta 会话') >= 0,
      '降级后应按标题过滤只剩 Beta 会话，实际 ' + filtered.length);

    // 清空后彻底恢复
    fireInput('');
    check(byClass(list, 'sitem').length === 2, '降级后清空应恢复全部会话');
  }
};
'''


def _cases_js():
    return _CASES_JS.replace('__SIDEBAR_JS__', json.dumps(SIDEBAR_JS))


def _run_ui_case(tmp_path, name, tag):
    rc, out, err = run_case(tmp_path, _cases_js(), name, tag=tag)
    assert rc == 0, ('UI 用例失败: %s\nSTDOUT:\n%s\nSTDERR:\n%s' % (name, out[-3000:], err[-4000:]))


def test_行为_流式结果高亮与跳转(tmp_path):
    _run_ui_case(tmp_path, 'searchBasic', 't1365a')


def test_行为_迟到帧丢弃(tmp_path):
    _run_ui_case(tmp_path, 'staleFrames', 't1365b')


def test_行为_未完整与错误重试(tmp_path):
    _run_ui_case(tmp_path, 'incompleteAndError', 't1365c')


def test_行为_清空恢复与降级过滤(tmp_path):
    _run_ui_case(tmp_path, 'clearAndFallback', 't1365d')