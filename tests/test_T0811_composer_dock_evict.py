# -*- coding: utf-8 -*-
"""T-0811 判据：composer 去「插入/重复停止」+ 已执行 prompt 出队归一。

验收点（对齐卡面）：
  a. index.html 不再有 #steer-btn / #task-stop-btn；placeholder 指向等待区「插入」；
  b. 服务端 /dock 快照不再回吐「已执行」项（web服务器.light 的过滤分支存在）；
  c. 前端对新旧服务端的已执行项都过滤：dock 行数不含已执行，全空时活动条隐藏；
  d. 插话成功后归一成普通 user 行（无徽标、无 steer 类），等待区不再留行；
  e. 反跑：去掉前端终态过滤 → c 立红。
"""
import os

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, 'webui', 'index.html')
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
MESSAGES_JS = os.path.join(ROOT, 'webui', 'messages.js')
WEB_LIGHT = os.path.join(ROOT, 'src', 'web服务器.light')


def test_静态_按钮删除且服务端不再回吐已执行():
    html = open(INDEX_HTML, 'r', encoding='utf-8').read()
    app = open(APP_JS, 'r', encoding='utf-8').read()
    web = open(WEB_LIGHT, 'r', encoding='utf-8').read()

    assert 'id="steer-btn"' not in html, 'T-0811 应删除「插入」按钮'
    assert 'id="task-stop-btn"' not in html, 'T-0811 应删除重复的「停止任务」按钮'
    assert 'id="running-bar"' in html, '`#running-bar` 静态锚点必须保留（T-0472）'
    assert '先在等待区点「插入」' in html, 'placeholder 必须指向唯一插话入口'
    assert 'id="stop-btn"' in html and 'id="send-btn"' in html, '停止/发送必须保留'

    assert 'steerBtn' not in app, 'app.js 不许再引用已删除的 steerBtn'
    assert 'taskStopBtn' not in app, 'app.js 不许再引用已删除的 taskStopBtn'
    assert 'dock-insert' in app and '插入按钮.textContent = "插入"' in app, '插话入口（等待区「插入」）丢失'

    # 服务端只看「未完成」项：已执行在组视图时 continue
    assert '如果 状态 == 队状态完成:' in web and '继续' in web, \
        '服务端 /dock 必须跳过已执行项'
    assert 'T-0811' in web, '服务端过滤缺少 T-0811 留痕'


_CASES_JS = r'''
function assert(cond, msg) { if (!cond) throw new Error(msg); }
function jsonResp(obj) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(obj) });
}
function install() {
  global.__lhSetFetcher(function (url) {
    const u = String(url);
    if (u.indexOf('/queue') >= 0) return jsonResp({ '忙': false, '深度': 0, '待办': [] });
    if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
    if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': [] });
    return jsonResp({ ok: true });
  });
}
function item(n, 状态) {
  return { '编号': n, '文本': 'prompt ' + n, '目标': 'next-turn', '目标文案': '下一轮',
    '状态': 状态, '状态文案': 状态, '已等秒': 3, '可转移': false, '理由': '' };
}
function dockRows() {
  return document.getElementById('dock-list').children
    .filter(li => String(li.className).indexOf('dock-item') >= 0);
}

const CASES = {
  // c. 已执行项不进等待区；全空时活动条隐藏
  async executedEvictedFromDock() {
    install();
    T.renderDock({ '会话': 's-t0811', '忙': false,
      '项': [item(1, '等待中'), item(2, '已执行'), item(3, '转移中')] });
    await sleep(20);
    let rows = dockRows();
    assert(rows.length === 2, '已执行项必须出队（应剩 2 行），实际 ' + rows.length);
    assert(rows.every(li => li.dataset.state !== '已执行'), '等待区不许出现已执行行');
    // 服务端旧口径仍回吐已执行：前端防御过滤同样生效
    T.renderDock({ '会话': 's-t0811', '忙': false, '项': [item(4, '已执行'), item(5, '完成')] });
    await sleep(20);
    rows = dockRows();
    assert(rows.length === 0, '全是已执行/完成时必须清空等待区，实际 ' + rows.length);
    assert(document.getElementById('queue-bar').hidden === true, '等待区空了必须隐藏活动条');
    // 未生效仍保留（它需要用户重发）
    T.renderDock({ '会话': 's-t0811', '忙': false, '项': [item(6, '未生效')] });
    await sleep(20);
    rows = dockRows();
    assert(rows.length === 1 && rows[0].dataset.state === '未生效', '未生效项必须保留');
  },

  // d. 插话成功 → 普通 user 行（无徽标、无 steer 类）
  async steerAppliedBecomesPlainUser() {
    install();
    document.getElementById('messages').children.length = 0;
    const row = Messages.addSteer('插话正文', 'pending', 'u-1-0001');
    assert(String(row.className).indexOf('steer') >= 0, '初始应为插话态');
    const after = Messages.markSteerApplied('u-1-0001');
    assert(after === row, '同一条气泡应原地归一（不许新建）');
    assert(String(row.className).indexOf('steer') < 0, '归一后不许再带 steer 类: ' + row.className);
    assert(String(row.className).indexOf('user') >= 0, '归一后必须仍是 user 行');
    assert(!row.querySelector('.steer-badge'), '归一后不许有徽标');
    assert(!row.querySelector('.steer-retry'), '归一后不许留重发按钮');
    const body = row.querySelector('.steer-body');
    assert(body && String(body.innerHTML).indexOf('插话正文') >= 0, '正文必须保留');
    // 回放路径同一口径
    document.getElementById('messages').children.length = 0;
    Messages.addSteerAsUser('历史插话', 'u-2-0002');
    const rows = document.getElementById('messages').children
      .filter(c => String(c.className).indexOf('user') >= 0);
    assert(rows.length === 1 && String(rows[0].className).indexOf('steer') < 0, '历史插话回放必须是普通 user 行');
  }
};
'''


def _run(tmp_path, case):
    return run_case(tmp_path, _CASES_JS, case, tag='t0811dock')


def test_已执行出队且等待区清空(tmp_path):
    rc, out, err = _run(tmp_path, 'executedEvictedFromDock')
    assert rc == 0, ('已执行项未出队 / 等待区未清空', out[-1200:], err[-1200:])


def test_插话成功归一普通消息(tmp_path):
    rc, out, err = _run(tmp_path, 'steerAppliedBecomesPlainUser')
    assert rc == 0, ('插话成功后未归一为普通 user 消息', out[-1200:], err[-1200:])


# ---------------------------------------------------------------------
# e. 反跑：去掉前端终态过滤，c 必须立红
# ---------------------------------------------------------------------
def test_反跑_去掉终态过滤会立红(tmp_path):
    src = open(APP_JS, 'r', encoding='utf-8').read()
    old = ('      if (状态 === "已执行" || 状态 === "完成") continue;\n')
    assert old in src, '反跑锚点丢失：找不到终态过滤行'
    mutated = src.replace(old, '')
    rc, out, err = run_case(tmp_path, _CASES_JS, 'executedEvictedFromDock',
                            app_src=mutated, tag='t0811dock_rev')
    assert rc != 0, '反跑失败：去掉终态过滤后用例仍然通过'
