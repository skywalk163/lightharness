# -*- coding: utf-8 -*-
"""T-1154：排队等待区对齐 DSH —— 「插入」文案 + 每项编辑/删除/插入三操作。

判据（对齐任务卡）：
  1) 用户可见文案不再出现「转移这一条」；按钮/aria/title/placeholder/系统回执统一为「插入」。
  2) 每个等待中的 next-turn 项渲染且只渲染一套操作：.dock-edit / .dock-remove / .dock-insert，
     各带 aria-label；next-step / 非等待项不出现操作按钮，不回归折叠/计数头/终态。
  3) 编辑：行内输入 + 保存/取消；空文本或提交中禁用；保存失败回显理由并保持原行；
     保存成功后立即刷新 dock/queue，文本更新。
  4) 删除：只发一个 POST /dock/删除，服务端确认后立即刷新，该项从等待区消失。
  5) 插入：只发一个 POST /dock/插入（别名 old /dock/转移 兼容），非运行态禁用并说明原因；
     一次一条/按编号/不静默停在转移中。
  6) 服务端：POST /dock/编辑、/dock/删除 只接受等待中 next-turn 待办项；
     编辑后 /dock 与 /queue 返回新文本；删除后 /dock 不再出现；消息层排队原文同步改写/标记已删除
     （刷新不显示旧文案、下一条轮次不发送旧文本）。
  7) 反跑：恢复旧文案或删掉任一操作分支，对应用例必红。
"""
import json
import os
import subprocess
import sys

import pytest

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
INDEX_HTML = os.path.join(ROOT, 'webui', 'index.html')
STYLE_CSS = os.path.join(ROOT, 'webui', 'style.css')
WEB_LIGHT = os.path.join(ROOT, 'src', 'web服务器.light')
QUEUE_LIGHT = os.path.join(ROOT, 'src', '会话队列.light')


# ---------------------------------------------------------------------
# 静态契约
# ---------------------------------------------------------------------
def _static_contract(app, html, css):
    if '转移这一条' in app:
        return False, 'app.js 仍出现旧文案「转移这一条」'
    if '转移这一条' in html:
        return False, 'index.html 仍出现旧文案「转移这一条」'
    if '先在等待区点「插入」' not in html:
        return False, 'placeholder 必须指向等待区「插入」'
    for token in ('function renderDockItem(', 'function beginDockEdit(',
                  'function submitDockEdit(', 'function cancelDockEdit(',
                  'function removeDockItem(', 'function refreshQueueAndDock('):
        if token not in app:
            return False, 'app.js 缺少 T-1154 要素: ' + token
    for token in ('编辑按钮.className = "dock-edit"',
                  '删除按钮.className = "dock-remove"',
                  '插入按钮.className = "dock-insert"',
                  '"/dock/" + encodeURIComponent("插入")',
                  '"/dock/" + encodeURIComponent("编辑")',
                  '"/dock/" + encodeURIComponent("删除")',
                  'setAttribute("aria-label", "编辑排队消息")',
                  'setAttribute("aria-label", "删除排队消息")',
                  'setAttribute("aria-label", 运行中 ? "插入到当前任务" : "当前没有运行中的任务，无法插入")',
                  '保存.disabled = 空 || 编辑态.提交中 === true',
                  '当前没有运行中的任务，无法插入'):
        if token not in app:
            return False, 'app.js 缺少 T-1154 契约: ' + token
    for token in ('.dock-ops', '.dock-edit', '.dock-remove', '.dock-insert',
                  '.dock-edit-input', '.dock-edit-save', '.dock-edit-cancel',
                  '.dock-edit-error', '.dock-op-reason'):
        if token not in css:
            return False, 'style.css 缺少样式: ' + token
    return True, ''


def test_静态契约_三操作与文案():
    ok, why = _static_contract(open(APP_JS, encoding='utf-8').read(),
                               open(INDEX_HTML, encoding='utf-8').read(),
                               open(STYLE_CSS, encoding='utf-8').read())
    assert ok, why


def test_静态契约_服务端与队列要素():
    web = open(WEB_LIGHT, encoding='utf-8').read()
    queue = open(QUEUE_LIGHT, encoding='utf-8').read()
    for token in ('段落 队编辑待办项(', '段落 队删待办项(',
                  '段落 处理队列编辑(', '段落 处理队列删除(',
                  '段落 更新排队消息层('):
        assert token in queue or token in web, ('缺少 T-1154 要素', token)
    assert '导出 队目标归一' in queue and '队编辑待办项' in queue.split('导出')[-1], \
        '会话队列.light 必须导出 队编辑待办项'
    assert '队删待办项' in queue.split('导出')[-1], '会话队列.light 必须导出 队删待办项'
    for token in ('操作 == "编辑"', '操作 == "删除"', '操作 == "插入"',
                  '操作 == "转移"', '服务.处理队列编辑(标识, 转移体)',
                  '服务.处理队列删除(标识, 转移体)'):
        assert token in web, ('web服务器.light 路由/分派缺要素', token)
    assert '字典设置(解析, "状态", "已删除")' in web, '删除必须标记消息层排队原文'
    assert '字典设置(解析, "内容", 标记 + 新文本)' in web, '编辑必须改写消息层排队原文'


# ---------------------------------------------------------------------
# 前端行为用例（真 app.js + 真 messages.js + 共用 DOM 桩）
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
function msgsText() { return rowText(document.getElementById('messages')); }

let dockView = { '会话': 's-op', '忙': true, '项': [] };
let queueView = { '忙': true, '深度': 1, '占用秒': 3, '执行': { '状态': '执行中' }, '待办': [] };
let editResp = { ok: true, '编号': 1, '文本': '改后的文本' };
let removeResp = { ok: true, '编号': 1 };
let insertResp = { ok: true, '生效': true, '编号': 1, '方式': '收件箱', '目标': 'next-step', '状态': '完成' };
let dockDown = false;
const calls = { edit: [], remove: [], insert: [], dockGet: 0, queueGet: 0 };

function install() {
  calls.edit.length = 0; calls.remove.length = 0; calls.insert.length = 0;
  calls.dockGet = 0; calls.queueGet = 0;
  dockDown = false;
  global.__lhSetFetcher(function (url, o) {
    const u = String(url);
    if (u.indexOf('/dock/') >= 0) {
      const op = decodeURIComponent(u.split('/dock/')[1].split('?')[0]);
      const body = o && o.body ? JSON.parse(o.body) : {};
      if (op === '编辑') { calls.edit.push(body); return jsonResp(editResp); }
      if (op === '删除') { calls.remove.push(body); return jsonResp(removeResp); }
      if (op === '插入' || op === '转移') { calls.insert.push(body); return jsonResp(insertResp); }
      return jsonResp({ ok: false, '理由': 'unknown op ' + op });
    }
    if (u.indexOf('/dock') >= 0) {
      calls.dockGet += 1;
      if (dockDown) return Promise.reject(new Error('network down'));
      return jsonResp(dockView);
    }
    if (u.indexOf('/queue') >= 0) {
      calls.queueGet += 1;
      return jsonResp(queueView);
    }
    if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
    if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': [] });
    return jsonResp({ ok: true });
  });
}

function 项(编号, 目标, 状态, 文本) {
  const 目标文案 = 目标 === 'next-step' ? '下一步' : '下一轮';
  const 状态文案 = { '排队中': '等待中', '转移中': '转移中', '完成': '已执行', '失败': '未生效' }[状态]
    || '等待中';
  return { '编号': 编号, '文本': 文本 || ('第' + 编号 + '条消息'), '目标': 目标,
    '目标文案': 目标文案, '状态': 状态, '状态文案': 状态文案, '已等秒': 4, '理由': '',
    '可转移': 状态 === '排队中' && 目标 === 'next-turn' };
}

async function openDock(sid, items, busy) {
  install();
  T.selectSession(sid);
  await sleep(40);
  queueView = { '忙': busy !== false, '深度': items.length, '占用秒': 3,
    '执行': { '状态': '执行中', '心跳年龄秒': 0 }, '待办': [] };
  dockView = { '会话': sid, '忙': busy !== false, '项': items || [] };
  T.renderQueueBar(queueView);
  T.renderDock(dockView);
  await sleep(20);
}

const CASES = {
  // 1) 三按钮齐全、每行只一套、aria/title 正确、next-step 无操作
  async threeOpsRenderedOnce() {
    await openDock('s-op-a', [项(1, 'next-turn', '排队中', '第一条旧文本'), 项(2, 'next-step', '排队中')]);
    const rows = dockRows();
    if (rows.length !== 2) throw new Error('dock 应 2 行，实际 ' + rows.length);
    const r0 = rows[0];
    if (r0.querySelectorAll('.dock-ops').length !== 1) throw new Error('每行只许一套操作区');
    for (const sel of ['.dock-edit', '.dock-remove', '.dock-insert']) {
      if (r0.querySelectorAll(sel).length !== 1) throw new Error('每行必须恰有一个 ' + sel);
    }
    const e = r0.querySelector('.dock-edit'), d = r0.querySelector('.dock-remove'), i = r0.querySelector('.dock-insert');
    if (e.textContent !== '编辑' || d.textContent !== '删除' || i.textContent !== '插入') {
      throw new Error('按钮文案不对: ' + e.textContent + '/' + d.textContent + '/' + i.textContent);
    }
    for (const b of [e, d, i]) {
      if (!b.getAttribute('aria-label')) throw new Error('按钮缺 aria-label');
    }
    if (i.disabled === true) throw new Error('运行中等待项插入按钮应可用');
    const t0 = rowText(r0);
    if (t0.indexOf('转移这一条') >= 0) throw new Error('旧文案「转移这一条」未清除: ' + t0);
    if (t0.indexOf('第一条旧文本') < 0) throw new Error('行文本丢失（T-0740/T-0746 回归）: ' + t0);
    const r1 = rows[1];
    if (r1.querySelector('.dock-edit') || r1.querySelector('.dock-remove') || r1.querySelector('.dock-insert')) {
      throw new Error('已是 next-step 的项不该出现操作按钮');
    }
  },

  // 2) 插入：点一次只发一个 /dock/插入 请求；成功刷新后出等待区并提示已插入
  async insertSendsOneAndRefreshes() {
    await openDock('s-op-b', [项(1, 'next-turn', '排队中')]);
    const btn = dockRows()[0].querySelector('.dock-insert');
    dockView = { '会话': 's-op-b', '忙': true, '项': [项(1, 'next-step', '完成')] };
    btn.click();
    btn.click();  // 连点两次也只能发一个请求（提交中防重）
    const during = rowText(dockRows()[0]);
    if (during.indexOf('转移中') < 0) throw new Error('点插入后必须立刻显示转移中: ' + during);
    await sleep(100);
    if (calls.insert.length !== 1) throw new Error('点一次插入必须只发一个请求，实际 ' + calls.insert.length);
    if (Number(calls.insert[0]['编号']) !== 1) throw new Error('插入请求必须带该行编号');
    if (dockRows().length !== 0) throw new Error('插入成功后已执行项应出等待区');
    if (msgsText().indexOf('已插入第 1 条到当前任务') < 0) throw new Error('缺插入成功提示: ' + msgsText());
  },

  // 3) 非运行态：插入禁用并说明原因，点击不发请求；编辑/删除仍可用
  async nonRunningDisablesInsert() {
    await openDock('s-op-c', [项(1, 'next-turn', '排队中')], false);
    const row = dockRows()[0];
    const ins = row.querySelector('.dock-insert');
    if (!ins) throw new Error('非运行态等待项仍应渲染插入按钮');
    if (ins.disabled !== true) throw new Error('非运行态插入按钮必须禁用');
    if (rowText(row).indexOf('当前没有运行中的任务，无法插入') < 0) {
      throw new Error('非运行态必须说明禁用原因: ' + rowText(row));
    }
    ins.click();
    await sleep(60);
    if (calls.insert.length !== 0) throw new Error('非运行态点击插入不得发请求');
    if (row.querySelector('.dock-edit').disabled === true) throw new Error('编辑按钮非运行态不应禁用');
    if (row.querySelector('.dock-remove').disabled === true) throw new Error('删除按钮非运行态不应禁用');
  },

  // 4) 编辑取消：出现行内输入 + 保存/取消，取消后恢复原行且不发请求
  async editShowsInputAndCancel() {
    await openDock('s-op-d', [项(1, 'next-turn', '排队中', '原始文本')]);
    dockRows()[0].querySelector('.dock-edit').click();
    await sleep(10);
    let row = dockRows()[0];
    const input = row.querySelector('.dock-edit-input');
    const save = row.querySelector('.dock-edit-save');
    const cancel = row.querySelector('.dock-edit-cancel');
    if (!input || !save || !cancel) throw new Error('编辑态必须渲染输入区 + 保存/取消');
    if (input.value !== '原始文本') throw new Error('输入区应回填原文本: ' + input.value);
    if (row.querySelector('.dock-ops')) throw new Error('编辑态不应同时渲染操作区（每行只一套操作）');
    // 空文本 → 保存禁用
    input.value = '   ';
    input.dispatch('input');
    if (save.disabled !== true) throw new Error('空文本时保存按钮必须禁用');
    input.value = '临时修改';
    input.dispatch('input');
    if (save.disabled === true) throw new Error('有文本时保存按钮应可用');
    cancel.click();
    await sleep(20);
    row = dockRows()[0];
    if (row.querySelector('.dock-edit-input')) throw new Error('取消后应退出编辑态');
    if (rowText(row).indexOf('原始文本') < 0) throw new Error('取消后原行文本必须保持');
    if (row.querySelector('.dock-insert') == null) throw new Error('取消后操作区应恢复');
    if (calls.edit.length !== 0) throw new Error('取消不得发任何编辑请求');
  },

  // 5) 编辑保存成功：发一个请求，刷新后 /dock 与 /queue 新文本落地、旧文本消失
  async editSaveSuccessRefreshes() {
    await openDock('s-op-e', [项(1, 'next-turn', '排队中', '旧文本')]);
    dockRows()[0].querySelector('.dock-edit').click();
    await sleep(10);
    let row = dockRows()[0];
    const input = row.querySelector('.dock-edit-input');
    input.value = '新文本';
    input.dispatch('input');
    const save = row.querySelector('.dock-edit-save');
    if (save.disabled === true) throw new Error('输入新文本后保存应可用');
    editResp = { ok: true, '编号': 1, '文本': '新文本' };
    dockView = { '会话': 's-op-e', '忙': true, '项': [项(1, 'next-turn', '排队中', '新文本')] };
    queueView = { '忙': true, '深度': 1, '占用秒': 3, '执行': { '状态': '执行中' },
      '待办': [{ '编号': 1, '文本': '新文本', '目标': 'next-turn', '状态': '排队中', '已等秒': 5 }] };
    save.click();
    await sleep(120);
    if (calls.edit.length !== 1) throw new Error('保存一次只发一个编辑请求，实际 ' + calls.edit.length);
    if (Number(calls.edit[0]['编号']) !== 1 || calls.edit[0]['文本'] !== '新文本') {
      throw new Error('编辑请求体不对: ' + JSON.stringify(calls.edit[0]));
    }
    row = dockRows()[0];
    if (!row) throw new Error('保存后行不应消失');
    const t = rowText(row);
    if (t.indexOf('新文本') < 0) throw new Error('保存后行文本未更新: ' + t);
    if (t.indexOf('旧文本') >= 0) throw new Error('保存后旧文本仍在: ' + t);
    if (!row.querySelector('.dock-edit')) throw new Error('保存后应退出编辑态');
    if (calls.queueGet < 2) throw new Error('操作后必须立即刷新 /queue，不等下一拍轮询');
    if (msgsText().indexOf('已保存第 1 条排队消息') < 0) throw new Error('缺保存成功提示');
  },

  // 6) 编辑保存失败：回显服务端理由并保持原行（编辑态仍在，队列不改）
  async editFailureKeepsRowAndShowsReason() {
    await openDock('s-op-f', [项(1, 'next-turn', '排队中', '不能改的原文')]);
    dockRows()[0].querySelector('.dock-edit').click();
    await sleep(10);
    const row = dockRows()[0];
    const input = row.querySelector('.dock-edit-input');
    input.value = '尝试修改';
    input.dispatch('input');
    editResp = { ok: false, '理由': '该项正在执行中，不能编辑' };
    row.querySelector('.dock-edit-save').click();
    await sleep(80);
    if (calls.edit.length !== 1) throw new Error('失败路径也应只发一个请求');
    const after = dockRows()[0];
    if (!after) throw new Error('保存失败必须保持原行');
    if (!after.querySelector('.dock-edit-input')) throw new Error('保存失败应保持编辑态便于重试');
    const err = after.querySelector('.dock-edit-error');
    if (!err || String(err.textContent).indexOf('该项正在执行中，不能编辑') < 0) {
      throw new Error('保存失败必须回显服务端理由: ' + rowText(after));
    }
    if (rowText(after).indexOf('不能改的原文') < 0 && after.querySelector('.dock-edit-input').value !== '尝试修改') {
      throw new Error('保存失败后原行信息丢失');
    }
    if (after.querySelector('.dock-edit-save').disabled === true) {
      throw new Error('失败后保存按钮应恢复可用');
    }
  },

  // 7) 删除：只发一个 POST /dock/删除，服务端确认后立即刷新，行消失
  async removeSendsOneAndRefreshes() {
    await openDock('s-op-g', [项(1, 'next-turn', '排队中', '要删除的文本'), 项(2, 'next-turn', '排队中', '留下的文本')]);
    removeResp = { ok: true, '编号': 1 };
    dockView = { '会话': 's-op-g', '忙': true, '项': [项(2, 'next-turn', '排队中', '留下的文本')] };
    queueView = { '忙': true, '深度': 1, '占用秒': 3, '执行': { '状态': '执行中' },
      '待办': [{ '编号': 2, '文本': '留下的文本', '目标': 'next-turn', '状态': '排队中', '已等秒': 5 }] };
    dockRows()[0].querySelector('.dock-remove').click();
    await sleep(120);
    if (calls.remove.length !== 1) throw new Error('点一次删除必须只发一个请求，实际 ' + calls.remove.length);
    if (Number(calls.remove[0]['编号']) !== 1) throw new Error('删除请求必须带该行编号');
    const rows = dockRows();
    if (rows.length !== 1) throw new Error('删除后应只剩 1 行，实际 ' + rows.length);
    if (rowText(rows[0]).indexOf('留下的文本') < 0) throw new Error('删除错行了');
    if (rowText(document.getElementById('dock-list')).indexOf('要删除的文本') >= 0) {
      throw new Error('删除后旧行仍显示');
    }
    if (calls.queueGet < 2) throw new Error('删除后必须立即刷新 /queue');
    if (msgsText().indexOf('已删除第 1 条排队消息') < 0) throw new Error('缺删除成功提示');
  },

  // 8) 刷新回放：状态=已删除 的排队原文不渲染（刷新不显示旧文案）
  async deletedQueuedMessageNotReplayed() {
    install();
    global.__lhSetFetcher(function (url, o) {
      const u = String(url);
      if (u.indexOf('/queue') >= 0) return jsonResp({ '忙': false, '深度': 0, '待办': [] });
      if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
      if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': [
        { '角色': 'user', '内容': '[排队#1@123] 已删除的旧文本', 'id': 'u-1-0001', '状态': '已删除' },
        { '角色': 'assistant', '内容': '正常回复' }
      ] });
      return jsonResp({ ok: true });
    });
    T.selectSession('s-op-h');
    await sleep(80);
    const txt = msgsText();
    if (txt.indexOf('已删除的旧文本') >= 0) throw new Error('已删除排队原文刷新后仍显示: ' + txt);
    if (txt.indexOf('正常回复') < 0) throw new Error('正常消息被误删: ' + txt);
  }
};
'''


def _run(tmp_path, case, app_src=None):
    return run_case(tmp_path, _CASES_JS, case, app_src=app_src, tag='t1154ops')


def _assert_case(tmp_path, case, app_src=None):
    rc, out, err = _run(tmp_path, case, app_src)
    assert rc == 0, ('用例失败: ' + case, out[-1800:], err[-1800:])


def test_每行三操作_无旧文案_next_step无操作(tmp_path):
    _assert_case(tmp_path, 'threeOpsRenderedOnce')


def test_插入_一次一条_成功刷新(tmp_path):
    _assert_case(tmp_path, 'insertSendsOneAndRefreshes')


def test_非运行态插入禁用并说明原因(tmp_path):
    _assert_case(tmp_path, 'nonRunningDisablesInsert')


def test_编辑_行内输入与取消(tmp_path):
    _assert_case(tmp_path, 'editShowsInputAndCancel')


def test_编辑_保存成功刷新dock与queue(tmp_path):
    _assert_case(tmp_path, 'editSaveSuccessRefreshes')


def test_编辑_失败回显理由保持原行(tmp_path):
    _assert_case(tmp_path, 'editFailureKeepsRowAndShowsReason')


def test_删除_确认后立即刷新移除(tmp_path):
    _assert_case(tmp_path, 'removeSendsOneAndRefreshes')


def test_已删除排队消息刷新不回放(tmp_path):
    _assert_case(tmp_path, 'deletedQueuedMessageNotReplayed')


# ---------------------------------------------------------------------
# 服务端行为（真 light 编译运行：Web服务端 + 会话队列 + 会话存储）
# ---------------------------------------------------------------------
_PROBE = r'''
从 web服务器 导入 Web服务端
从 会话存储 导入 会话存储
从 会话队列 导入 队入队, 队取队列视图, 队取排队快照, 队取转移项
从 JSON 导入 解析JSON

段落 取体(响应):
  返回 解析JSON(响应["体"])

段落 主:
  设 服务 为 新建 Web服务端()
  设 服务.会话库 为 新建 会话存储("__ROOT__")
  设 闸门 为 服务.取队列闸门()
  设 忽略登 为 服务.会话库.登记会话("s1", "测试")
  设 入 为 队入队(闸门, "s1", ["文本": "旧文本", "用户消息id": "u-1-0001", "目标": "next-turn"])
  设 编号 为 入["编号"]
  设 入队时刻 为 入["入队时刻"]
  设 忽略写 为 服务.会话库.追加消息唯一("s1", ["角色": "user",
    "内容": "[排队#" + 转字符串(编号) + "@" + 转字符串(入队时刻) + "] 旧文本",
    "id": "u-1-0001", "状态": "queued"])
  设 编 为 取体(服务.处理队列编辑("s1", ["编号": 编号, "文本": "新文本"]))
  打印("EDIT_OK=" + 转字符串(编["ok"]))
  打印("EDIT_TEXT=" + 编["文本"])
  打印("EDIT_SYNC=" + 转字符串(编["消息层已同步"]))
  设 视 为 队取队列视图(闸门, "s1", 600)
  打印("VIEW_TEXT=" + 视[0]["文本"])
  设 快 为 队取排队快照(闸门, "s1", 600)
  打印("QUEUE_TEXT=" + 快["待办"][0]["文本"])
  设 消 为 服务.会话库.获取会话("s1")
  打印("MSG_CONTENT=" + 消[0]["内容"])
  打印("MSG_STATE1=" + 消[0]["状态"])
  打印("MSG_ID1=" + 消[0]["id"])
  设 删 为 取体(服务.处理队列删除("s1", ["编号": 编号]))
  打印("DEL_OK=" + 转字符串(删["ok"]))
  打印("DEL_SYNC=" + 转字符串(删["消息层已同步"]))
  设 视2 为 队取队列视图(闸门, "s1", 600)
  打印("VIEW_LEN2=" + 转字符串(长(视2)))
  设 快2 为 队取排队快照(闸门, "s1", 600)
  打印("QUEUE_LEN2=" + 转字符串(长(快2["待办"])))
  设 消2 为 服务.会话库.获取会话("s1")
  打印("MSG_STATE2=" + 消2[0]["状态"])
  打印("MSG_CONTENT2=" + 消2[0]["内容"])
  # 拒绝：转移中
  设 入2 为 队入队(闸门, "s1", ["文本": "待转移", "用户消息id": "u-2-0001", "目标": "next-turn"])
  设 忽略转 为 队取转移项(闸门, "s1", 入2["编号"])
  设 编2 为 取体(服务.处理队列编辑("s1", ["编号": 入2["编号"], "文本": "改不了"]))
  设 删2 为 取体(服务.处理队列删除("s1", ["编号": 入2["编号"]]))
  打印("EDIT_REJECT=" + 转字符串(编2["ok"]) + "|" + 编2["理由"])
  打印("DEL_REJECT=" + 转字符串(删2["ok"]) + "|" + 删2["理由"])
  # 拒绝：已 next-step
  设 入3 为 队入队(闸门, "s1", ["文本": "下一步", "目标": "next-step"])
  设 编3 为 取体(服务.处理队列编辑("s1", ["编号": 入3["编号"], "文本": "改不了"]))
  设 删3 为 取体(服务.处理队列删除("s1", ["编号": 入3["编号"]]))
  打印("EDIT_NEXTSTEP=" + 转字符串(编3["ok"]) + "|" + 编3["理由"])
  打印("DEL_NEXTSTEP=" + 转字符串(删3["ok"]) + "|" + 删3["理由"])
  # 拒绝：未找到 / 空文本 / 缺编号 / 兼容 id 字段
  设 删缺 为 取体(服务.处理队列删除("s1", ["编号": 9999]))
  打印("DEL_MISSING=" + 转字符串(删缺["ok"]) + "|" + 删缺["理由"])
  设 编空 为 取体(服务.处理队列编辑("s1", ["编号": 入3["编号"], "文本": "   "]))
  打印("EDIT_EMPTY=" + 转字符串(编空["ok"]) + "|" + 编空["理由"])
  设 删缺编 为 取体(服务.处理队列删除("s1", {}))
  打印("DEL_NOID=" + 转字符串(删缺编["ok"]))
  # 兼容 id 字段
  设 入4 为 队入队(闸门, "s1", ["文本": "id兼容", "用户消息id": "u-4-0001", "目标": "next-turn"])
  设 编id 为 取体(服务.处理队列编辑("s1", ["id": 入4["编号"], "文本": "id改后"]))
  打印("EDIT_ID_OK=" + 转字符串(编id["ok"]) + "|" + 编id["文本"])
  打印("--- T1154 PROBE OK ---")
主()
'''


def _run_probe(root):
    src = os.path.join(root, 'probe_t1154.light')
    with open(src, 'w', encoding='utf-8') as f:
        f.write(_PROBE.replace('__ROOT__', root.replace('\\', '/')))
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUTF8'] = '1'
    env['HARNESS_SANDBOX_MODE'] = 'danger-full-access'
    for key in ('LIGHTPLUGIN', 'LIGHT_MERGE'):
        if not env.get(key):
            env.pop(key, None)
    p = subprocess.run([sys.executable, RUNNER, src], cwd=root, env=env,
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=300)
    assert p.returncode == 0, 'light 驱动失败\nSTDOUT:\n%s\nSTDERR:\n%s' % (
        p.stdout[-3000:], p.stderr[-3000:])
    kv = {}
    for line in (p.stdout or '').splitlines():
        if '=' in line and not line.startswith('-'):
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    assert '--- T1154 PROBE OK ---' in (p.stdout or ''), p.stdout[-3000:]
    return kv


@pytest.fixture(scope='module')
def 服务端结果(tmp_path_factory):
    root = str(tmp_path_factory.mktemp('t1154_srv'))
    return _run_probe(root)


def test_服务端_编辑同步队列与消息层(服务端结果):
    kv = 服务端结果
    assert kv['EDIT_OK'] == 'True' and kv['EDIT_SYNC'] == 'True', kv
    assert kv['EDIT_TEXT'] == '新文本', kv
    assert kv['VIEW_TEXT'] == '新文本', '编辑后 /dock 必须返回新文本'
    assert kv['QUEUE_TEXT'] == '新文本', '编辑后 /queue 必须返回新文本'
    assert '新文本' in kv['MSG_CONTENT'] and '旧文本' not in kv['MSG_CONTENT'], \
        '消息层排队原文必须同步改写（旧文本不得残留）: ' + kv['MSG_CONTENT']
    assert kv['MSG_STATE1'] == 'queued' and kv['MSG_ID1'] == 'u-1-0001', kv


def test_服务端_删除从队列与dock移除并标记消息层(服务端结果):
    kv = 服务端结果
    assert kv['DEL_OK'] == 'True' and kv['DEL_SYNC'] == 'True', kv
    assert kv['VIEW_LEN2'] == '0', '删除后 /dock 不得再出现该项'
    assert kv['QUEUE_LEN2'] == '0', '删除后 /queue 待办不得再出现该项'
    assert kv['MSG_STATE2'] == '已删除', kv
    assert '旧文本' not in kv['MSG_CONTENT2'] and '新文本' not in kv['MSG_CONTENT2'], \
        '删除后消息层不得保留旧文本可误发: ' + kv['MSG_CONTENT2']


def test_服务端_拒绝非等待next_turn项(服务端结果):
    kv = 服务端结果
    for key in ('EDIT_REJECT', 'DEL_REJECT'):
        ok, _, why = kv[key].partition('|')
        assert ok == 'False' and why, (key, kv[key])
        assert '转移中' in why, (key, '拒绝理由应明确说明转移中', kv[key])
    for key in ('EDIT_NEXTSTEP', 'DEL_NEXTSTEP'):
        ok, _, why = kv[key].partition('|')
        assert ok == 'False' and ('下一步' in why or '下一轮' in why), (key, kv[key])
    ok, _, why = kv['DEL_MISSING'].partition('|')
    assert ok == 'False' and '没有这一条' in why, kv
    ok, _, why = kv['EDIT_EMPTY'].partition('|')
    assert ok == 'False' and '不能为空' in why, kv
    assert kv['DEL_NOID'] == 'False', kv
    assert kv['EDIT_ID_OK'] == 'True|id改后', '必须兼容 id 字段: ' + kv['EDIT_ID_OK']


# ---------------------------------------------------------------------
# 反跑：恢复旧文案或删掉任一操作分支，对应用例必红
# ---------------------------------------------------------------------
def test_反跑_恢复旧文案_静态契约立红():
    app = open(APP_JS, encoding='utf-8').read()
    html = open(INDEX_HTML, encoding='utf-8').read()
    css = open(STYLE_CSS, encoding='utf-8').read()
    anchor = '插入按钮.textContent = "插入";'
    assert app.count(anchor) == 1, '反跑锚点丢失: ' + anchor
    mutated = app.replace(anchor, '插入按钮.textContent = "转移这一条";', 1)
    ok, why = _static_contract(mutated, html, css)
    assert not ok and '转移这一条' in why, '反跑失败：恢复旧文案后静态契约仍通过'


def test_反跑_删编辑保存分支_用例立红(tmp_path):
    src = open(APP_JS, encoding='utf-8').read()
    anchor = '保存.addEventListener("click", function () { submitDockEdit(编号); });'
    assert anchor in src, '反跑锚点丢失: 编辑保存分支'
    mutated = src.replace(anchor, '', 1)
    rc, out, err = _run(tmp_path, 'editSaveSuccessRefreshes', app_src=mutated)
    assert rc != 0, '反跑失败：删掉编辑保存分支后用例仍通过\n' + out[-1200:] + err[-1200:]


def test_反跑_删删除分支_用例立红(tmp_path):
    src = open(APP_JS, encoding='utf-8').read()
    anchor = '删除按钮.addEventListener("click", function () { removeDockItem(编号); });'
    assert anchor in src, '反跑锚点丢失: 删除分支'
    mutated = src.replace(anchor, '', 1)
    rc, out, err = _run(tmp_path, 'removeSendsOneAndRefreshes', app_src=mutated)
    assert rc != 0, '反跑失败：删掉删除分支后用例仍通过\n' + out[-1200:] + err[-1200:]


def test_反跑_删插入分支_用例立红(tmp_path):
    src = open(APP_JS, encoding='utf-8').read()
    anchor = '插入按钮.addEventListener("click", function () { moveDockItem(编号); });'
    assert anchor in src, '反跑锚点丢失: 插入分支'
    mutated = src.replace(anchor, '', 1)
    rc, out, err = _run(tmp_path, 'insertSendsOneAndRefreshes', app_src=mutated)
    assert rc != 0, '反跑失败：删掉插入分支后用例仍通过\n' + out[-1200:] + err[-1200:]
