# -*- coding: utf-8 -*-
"""T-0634：QueueDock 转移中态（前端，node 桩，零依赖）。

卡面要求的界面判据：
  3. 前端队列 dock：把「本地兜底队列 + 202 排队项」合成一个可见列表，每项显示
     目标（`下一步` / `下一轮`）、状态（`等待中` / `转移中` / `已执行` / `未生效`），
     支持「插入」（next-turn → next-step，仅在当前轮运行中且等待中可用）；T-1154 起补编辑/删除。
  4. 转移中态：点「转移」后该项显示 `转移中`，服务端受理后回 `已执行` 或 `未生效`（带理由），
     **绝不停在中间态**。

红线（本文件逐条钉）：
  · 前端不许自造状态机：目标/状态文案必须照抄服务端字段（`目标文案` / `状态文案`），
    前端只在**点下去的瞬间**乐观显示「转移中」，随即由服务端帧/详情覆盖；
  · 一次只转移一条：点一次只发一个 POST，且带该行的编号；
  · 转移中不许长留：拿不到服务端视图时，本地也必须落终态（已执行/未生效 + 理由）。
"""
import os

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
MESSAGES_JS = os.path.join(ROOT, 'webui', 'messages.js')
INDEX_HTML = os.path.join(ROOT, 'webui', 'index.html')
STYLE_CSS = os.path.join(ROOT, 'webui', 'style.css')
WEB_LIGHT = os.path.join(ROOT, 'src', 'web_server_missing.light')  # 占位，下面按需读真实文件


# ---------------------------------------------------------------------
# 静态契约：dock DOM / 渲染入口 / 目标与三态文案 / 不自造状态机
# ---------------------------------------------------------------------
def test_静态契约_队列dock接线():
    app = open(APP_JS, encoding='utf-8').read()
    html = open(INDEX_HTML, encoding='utf-8').read()
    css = open(STYLE_CSS, encoding='utf-8').read()

    # 1) DOM：dock 列表挂在活动条里（与排队条同一块常驻区域）
    assert 'id="dock-list"' in html, 'index.html 缺 QueueDock 列表容器'
    assert 'class="dock-list"' in html
    # T-0740：dock-list 现在是唯一队列列表；计数头是 button + aria-expanded
    assert 'id="queue-bar-list"' not in html, '第二份队列列表还在（一条项会画两遍）'
    assert 'aria-expanded="false"' in html and 'aria-controls="dock-list"' in html, \
        '折叠计数头不是可点、键盘可达的 button'
    # 2) 渲染入口与转移入口都在
    for token in ('function renderDock(', 'function renderDockItem(',
                  'function refreshDock(', 'function moveDockItem(',
                  'function markDockItemMoving(', 'function settleDockItemLocally('):
        assert token in app, ('app.js 缺 QueueDock 要素', token)
    # 3) 目标标签文案：下一步 / 下一轮（照抄服务端 目标文案）
    assert '项["目标文案"]' in app, 'dock 的目标文案必须来自服务端字段'
    assert '项["状态文案"]' in app, 'dock 的状态文案必须来自服务端字段'
    assert '项["可转移"]' in app, '能否转移必须由服务端判定（不许前端推断）'
    # 4) 三态 + 转移中（前端只在点击瞬间乐观显示，随即被服务端覆盖）
    for token in ('"转移中"', '"已执行"', '"未生效"', '"等待中"'):
        assert token in app, ('app.js 缺状态文案', token)
    # 5) 转移端点：POST /api/sessions/:id/dock/转移，一次一条（带 编号）
    assert '"/dock/" + encodeURIComponent("插入")' in app, '插入必须打服务端 dock 插入端点'
    assert '"/dock/" + encodeURIComponent("编辑")' in app, '编辑必须打服务端 dock 编辑端点'
    assert '"/dock/" + encodeURIComponent("删除")' in app, '删除必须打服务端 dock 删除端点'
    assert 'JSON.stringify({ "编号": n })' in app, '插入/删除请求必须带该行的编号（一次只处理一条）'
    # 6) 样式：dock 行/目标胶囊/状态胶囊/转移按钮
    for token in ('.dock-list', '.dock-item', '.dock-target', '.dock-state', '.dock-insert'):
        assert token in css, ('style.css 缺 dock 样式', token)
    # 7) 轮询同一拍里刷新 dock（服务端是单一真源，前端只轮询）
    assert 'refreshDock(id);' in app, '排队轮询必须同拍刷新 dock（否则三态不更新）'


# ---------------------------------------------------------------------
# 行为用例（真 app.js + 真 messages.js + 共用 DOM 桩）
# ---------------------------------------------------------------------
_CASES_JS = r'''
function jsonResp(o, st) {
  return Promise.resolve({ ok: (st || 200) < 400, status: st || 200,
    json: () => Promise.resolve(o) });
}
function dockRows() { return document.getElementById('dock-list').children || []; }
function rowText(el) {
  let s = String(el.textContent || '') + ' ' + String(el.innerHTML || '');
  for (const c of (el.children || [])) s += ' ' + rowText(c);
  return s;
}
function badgeText(row, sel) {
  const b = row.querySelector(sel);
  return b ? String(b.textContent) : '';
}

// 服务端 dock 视图：由场景逐个改写（模拟服务端单一真源）
let dockView = { '会话': 's-dock', '忙': true, '项': [] };
let moveResp = { ok: true, '编号': 1, '方式': '收件箱', '目标': 'next-step', '状态': '完成' };
let dockDown = false;      // true = dock 视图端点失败（模拟网络抖动）
const moves = [];

function install() {
  moves.length = 0;
  dockDown = false;
  global.__lhSetFetcher(function (url, o) {
    const u = String(url);
    if (u.indexOf('/dock/') >= 0) {
      moves.push(o && o.body ? JSON.parse(o.body) : {});
      return jsonResp(moveResp);
    }
    if (u.indexOf('/dock') >= 0) {
      if (dockDown) return Promise.reject(new Error('network down'));
      return jsonResp(dockView);
    }
    if (u.indexOf('/queue') >= 0) {
      return jsonResp({ '忙': true, '深度': dockView['项'].length, '占用秒': 3, '待办': [] });
    }
    if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
    if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': [] });
    return jsonResp({ ok: true });
  });
}

function 项(编号, 目标, 状态) {
  const 目标文案 = 目标 === 'next-step' ? '下一步' : '下一轮';
  const 状态文案 = { '排队中': '等待中', '转移中': '转移中', '完成': '已执行', '失败': '未生效' }[状态]
    || '等待中';
  return { '编号': 编号, '文本': '第' + 编号 + '条消息', '目标': 目标, '目标文案': 目标文案,
    '状态': 状态, '状态文案': 状态文案, '已等秒': 4, '理由': '',
    '可转移': 状态 === '排队中' && 目标 === 'next-turn' };
}

const CASES = {
  // 1. 目标标签：next-turn 显示「下一轮」，next-step 显示「下一步」
  async dockShowsTargetLabels() {
    install();
    T.selectSession('s-dock-a');
    await sleep(40);
    dockView = { '会话': 's-dock-a', '忙': true,
      '项': [项(1, 'next-turn', '排队中'), 项(2, 'next-step', '排队中')] };
    T.renderDock(dockView);
    await sleep(20);
    const rows = dockRows();
    if (rows.length !== 2) throw new Error('dock 应有 2 行，实际 ' + rows.length);
    // T-0740：≥2 条默认收起（DOM 保留 2 行，只 hidden 列表）
    const list = document.getElementById('dock-list');
    if (list.hidden !== true) throw new Error('2 条 dock 项应默认收起');
    if (document.getElementById('queue-bar-head').getAttribute('aria-expanded') !== 'false') {
      throw new Error('默认收起时 aria-expanded 应为 false');
    }
    const t0 = rowText(rows[0]);
    if (t0.indexOf('下一轮') < 0) throw new Error('next-turn 项应显示「下一轮」: ' + t0);
    if (t0.indexOf('等待中') < 0) throw new Error('等待中的项应显示「等待中」: ' + t0);
    const t1 = rowText(rows[1]);
    if (t1.indexOf('下一步') < 0) throw new Error('next-step 项应显示「下一步」: ' + t1);
    // 只有 next-turn 且等待中的项可转移
    if (!rows[0].querySelector('.dock-insert')) throw new Error('next-turn 等待项必须有「插入」按钮');
    if (!rows[0].querySelector('.dock-edit') || !rows[0].querySelector('.dock-remove')) throw new Error('等待项必须有编辑/删除按钮');
    if (rows[1].querySelector('.dock-insert')) throw new Error('已是 next-step 的项不该有插入按钮');
  },

  // 2. 点「插入」→ 立刻显示「转移中」→ 服务端受理后变「已执行」
  async moveShowsMovingThenApplied() {
    install();
    T.selectSession('s-dock-b');
    await sleep(40);
    dockView = { '会话': 's-dock-b', '忙': true, '项': [项(1, 'next-turn', '排队中')] };
    T.renderDock(dockView);
    await sleep(20);
    const btn = dockRows()[0].querySelector('.dock-insert');
    if (!btn) throw new Error('缺插入按钮');
    // 服务端受理后的视图：已执行 + 目标变下一步
    const 原fetch = moveResp;
    btn.click();
    // 点击瞬间（同步）应已乐观显示「转移中」
    const during = rowText(dockRows()[0]);
    if (during.indexOf('转移中') < 0) {
      throw new Error('点「插入」后必须立刻显示「转移中」（可见的中间态）: ' + during);
    }
    await sleep(80);
    if (moves.length !== 1) throw new Error('点一次必须只发一个转移请求，实际 ' + moves.length);
    if (Number(moves[0]['编号']) !== 1) {
      throw new Error('转移请求必须带该行编号：' + JSON.stringify(moves[0]));
    }
    // 服务端随后给出终态视图。T-0811 起「已执行/完成」的项不再进等待区（它已经是会话流里的
    //   普通消息），renderDock 会把它过滤掉；判据随之改为「这一行必须从等待区消失」，
    //   仍然钉死红线：绝不允许停在「转移中」。
    dockView = { '会话': 's-dock-b', '忙': true, '项': [项(1, 'next-step', '完成')] };
    T.renderDock(dockView);
    await sleep(20);
    const left = dockRows();
    for (const row of left) {
      const t = rowText(row);
      if (t.indexOf('转移中') >= 0) throw new Error('不许停在「转移中」: ' + t);
      if (row.querySelector('.dock-insert')) throw new Error('已执行项不该再有转移按钮');
    }
    if (left.length !== 0) {
      throw new Error('已执行/完成项应出等待区（T-0811），实际还剩 ' + left.length + ' 行');
    }
    moveResp = 原fetch;
  },

  // 3. 转移未生效 → 显示「未生效」+ 理由（带服务端理由），绝不停在中间态
  async moveFailedShowsReason() {
    install();
    T.selectSession('s-dock-c');
    await sleep(40);
    dockView = { '会话': 's-dock-c', '忙': true, '项': [项(1, 'next-turn', '排队中')] };
    T.renderDock(dockView);
    await sleep(20);
    moveResp = { ok: false, '生效': false, '编号': 1, '理由': '会话不在运行中' };
    // 服务端视图：失败 + 理由（真实服务端会把理由写进元数据）
    dockView = { '会话': 's-dock-c', '忙': false,
      '项': [Object.assign(项(1, 'next-step', '失败'), { '理由': '会话不在运行中' })] };
    dockRows()[0].querySelector('.dock-insert').click();
    await sleep(80);
    const t = rowText(dockRows()[0]);
    if (t.indexOf('未生效') < 0) throw new Error('失败必须显示「未生效」: ' + t);
    if (t.indexOf('会话不在运行中') < 0) throw new Error('未生效必须带服务端理由: ' + t);
    if (t.indexOf('转移中') >= 0) throw new Error('不许停在「转移中」: ' + t);
  },

  // 4. 服务端视图拉不到（网络抖动）→ 本地也必须落终态，不许留「转移中」
  async moveNetworkFailSettlesLocally() {
    install();
    T.selectSession('s-dock-d');
    await sleep(40);
    dockView = { '会话': 's-dock-d', '忙': true, '项': [项(1, 'next-turn', '排队中')] };
    T.renderDock(dockView);
    await sleep(20);
    // 转移成功但 dock 视图端点随后挂掉 → 走 settleDockItemLocally
    dockDown = true;
    dockRows()[0].querySelector('.dock-insert').click();
    await sleep(120);
    const t = rowText(dockRows()[0]);
    if (t.indexOf('转移中') >= 0) {
      throw new Error('拿不到服务端视图时也必须落终态（不许停在「转移中」）: ' + t);
    }
    if (t.indexOf('已执行') < 0) {
      throw new Error('服务端回执 ok 时本地应落「已执行」: ' + t);
    }
  },

  // 5. 三态都由服务端驱动：同一份视图连渲两次，节点复用不累积
  async dockRerenderReusesNodes() {
    install();
    T.selectSession('s-dock-e');
    await sleep(40);
    dockView = { '会话': 's-dock-e', '忙': true,
      '项': [项(1, 'next-turn', '排队中'), 项(2, 'next-turn', '排队中')] };
    T.renderDock(dockView);
    T.renderDock(dockView);
    T.renderDock(dockView);
    const list = document.getElementById('dock-list');
    if (list.children.length !== 2) {
      throw new Error('重复渲染累积了节点：' + list.children.length);
    }
    // 服务端把状态改成「转移中」→ 前端照抄（不自造）
    dockView = { '会话': 's-dock-e', '忙': true,
      '项': [项(1, 'next-turn', '转移中'), 项(2, 'next-turn', '排队中')] };
    T.renderDock(dockView);
    const t = rowText(list.children[0]);
    if (t.indexOf('转移中') < 0) throw new Error('服务端说「转移中」时前端必须照抄: ' + t);
    if (list.children[0].querySelector('.dock-insert')) {
      throw new Error('转移中的项不该还能再点转移');
    }
    // 项清空 → 节点也收回（不残留）
    dockView = { '会话': 's-dock-e', '忙': false, '项': [] };
    T.renderDock(dockView);
    if (list.children.length !== 0) throw new Error('项清空后不该残留节点：' + list.children.length);
  },

  // 6. 只转移一条：一次点击只发一个请求（连点两下 = 两次，但每次都带编号）
  async moveSendsOneAtATime() {
    install();
    T.selectSession('s-dock-f');
    await sleep(40);
    dockView = { '会话': 's-dock-f', '忙': true,
      '项': [项(1, 'next-turn', '排队中'), 项(2, 'next-turn', '排队中')] };
    T.renderDock(dockView);
    await sleep(20);
    const rows = dockRows();
    rows[1].querySelector('.dock-insert').click();
    await sleep(80);
    if (moves.length !== 1) throw new Error('点一次只能转移一条，实际 ' + moves.length + ' 次');
    if (Number(moves[0]['编号']) !== 2) {
      throw new Error('转移的必须是点的那一行（编号 2），实际 ' + JSON.stringify(moves[0]));
    }
  }
};
'''


def _run(tmp_path, case, app_src=None):
    return run_case(tmp_path, _CASES_JS, case, app_src=app_src, tag='t0634dock')


def test_dock显示目标标签(tmp_path):
    rc, out, err = _run(tmp_path, 'dockShowsTargetLabels')
    assert rc == 0, ('dock 目标标签不对', out[-1500:], err[-1500:])


def test_转移中态可见且受理后变已执行(tmp_path):
    rc, out, err = _run(tmp_path, 'moveShowsMovingThenApplied')
    assert rc == 0, ('转移中/已执行两态不对', out[-1500:], err[-1500:])


def test_转移未生效带理由(tmp_path):
    rc, out, err = _run(tmp_path, 'moveFailedShowsReason')
    assert rc == 0, ('未生效未带理由或停在中间态', out[-1500:], err[-1500:])


def test_网络抖动也必须落终态(tmp_path):
    rc, out, err = _run(tmp_path, 'moveNetworkFailSettlesLocally')
    assert rc == 0, ('拿不到服务端视图时停在了「转移中」', out[-1500:], err[-1500:])


def test_重复渲染不累积节点且照抄服务端状态(tmp_path):
    rc, out, err = _run(tmp_path, 'dockRerenderReusesNodes')
    assert rc == 0, ('dock 渲染/照抄服务端状态不对', out[-1500:], err[-1500:])


def test_一次只转移一条(tmp_path):
    rc, out, err = _run(tmp_path, 'moveSendsOneAtATime')
    assert rc == 0, ('一次转移多条或转错行', out[-1500:], err[-1500:])


# ---------------------------------------------------------------------
# 反跑：把「照抄服务端状态文案」改回前端自造（自己按 状态 猜文案）→ 用例 5 立红
# ---------------------------------------------------------------------
_SERVER_STATE_ANCHOR = 'var 状态文案 = String(项["状态文案"] || "等待中");'


def test_反跑_前端自造状态文案_用例立红(tmp_path):
    src = open(APP_JS, encoding='utf-8').read()
    assert src.count(_SERVER_STATE_ANCHOR) == 1, (
        '反跑锚点丢失或出现多处（照抄服务端状态文案那一行）', src.count(_SERVER_STATE_ANCHOR))
    # 变异 = 前端自造状态机：自己按 状态 猜文案（漏掉「转移中」这一档）。
    #   这正是红线要拦的回归——服务端新增/改名一档，前端就撒谎。
    mutated = src.replace(
        _SERVER_STATE_ANCHOR,
        'var 状态文案 = (String(项["状态"] || "") === "完成") ? "已执行" : "等待中";', 1)
    rc, out, err = _run(tmp_path, 'dockRerenderReusesNodes', app_src=mutated)
    assert rc != 0, (
        '反跑失败：前端自造状态文案后用例仍通过 —— 说明「三态由服务端驱动」没被钉住\n'
        + out[-1200:] + err[-1200:])
