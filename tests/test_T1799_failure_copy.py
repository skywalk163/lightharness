# -*- coding: utf-8 -*-
"""T-1799：失败轮文案吸收（failure-copy：原因 + 下一步 + 默认折叠的安全诊断）。

判据：
  1. node 实跑 webui/failure-copy.js：已知码映射含原因与下一步；HTTP_<status> 归并；
     未知/缺省码 → 内部错误；敏感码（AUTH/AUTH_ERROR/ACCOUNT_TOKEN_INVALID/
     INVALID_CREDENTIAL/MISSING_CREDENTIAL/QUOTA/ACCOUNT_QUOTA/HTTP_401 等）即使传入
     含 sk-/token 的 diagnostic 也绝不返回 diagnostic；
  2. static：messages.js 内嵌 core 与 failure-copy.js 逐字一致；messages.js / app.js
     实时与回放两条失败路径都接上 addFailure；style.css 有详情控件样式；
  3. webui_harness DOM 实跑：普通失败行渲染「详情」默认收起、点击展开/收起且
     aria-expanded 同步；敏感码无「详情」且 DOM 无敏感串；实时错误帧与历史回放
     路径文案一致；无系统回执 renderHistory 与含系统回执 appendRecord 均覆盖；
  4. 变异反证：关闭敏感码判定（node 临时副本）→ 安全断言判红；删掉详情默认折叠
     （临时副本）→ DOM 默认收起断言判红。
"""
import os
import shutil
import subprocess

from tests.webui_harness import run_case
import tests.webui_harness as harness

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI = os.path.join(ROOT, 'webui')
FC_JS = os.path.join(WEBUI, 'failure-copy.js')
MESSAGES_JS = os.path.join(WEBUI, 'messages.js')
APP_JS = os.path.join(WEBUI, 'app.js')
STYLE_CSS = os.path.join(WEBUI, 'style.css')

CORE_RE = r'/\* <failure-copy-core> \*/.*?/\* </failure-copy-core> \*/'
SENSITIVE_CODES = ('AUTH', 'AUTH_ERROR', 'ACCOUNT_TOKEN_INVALID', 'INVALID_CREDENTIAL',
                   'MISSING_CREDENTIAL', 'ACCOUNT_SIGN_IN_REQUIRED', 'QUOTA',
                   'ACCOUNT_QUOTA', 'HTTP_401', 'HTTP_403')


def _node(tmp_path, code, args=()):
    script = tmp_path / 't1799_node_check.js'
    script.write_text(code, encoding='utf-8')
    env = dict(os.environ)
    env['NODE_OPTIONS'] = ''
    p = subprocess.run(['node', str(script)] + list(args), capture_output=True,
                       timeout=60, env=env)
    return (p.returncode, p.stdout.decode('utf-8', errors='replace'),
            p.stderr.decode('utf-8', errors='replace'))


def test_node失败文案映射与脱敏(tmp_path):
    js = r'''
const assert = require('assert');
const fc = require(process.argv[2]);
const codes = ['AUTH_ERROR', 'ACCOUNT_TOKEN_INVALID', 'INVALID_CREDENTIAL',
  'MISSING_CREDENTIAL', 'ACCOUNT_SIGN_IN_REQUIRED', 'QUOTA', 'ACCOUNT_QUOTA',
  'RATE_LIMIT', 'TIMEOUT', 'NETWORK_ERROR', 'EMPTY_RESPONSE',
  'PARAM_SCHEMA_INVALID', 'DRIVER_ERROR', 'SAVE_ERROR'];
for (const c of codes) {
  const r = fc.failureCopy(c, 'provider detail');
  assert(r.cause && r.message, c + ' 缺文案');
  assert(r.message.indexOf(r.cause) === 0, c + ' message 未以原因开头');
  assert(r.message.length > r.cause.length + 2, c + ' 缺下一步动作');
}
assert(fc.failureCopy('HTTP_429', 'too many').cause.indexOf('429') >= 0);
assert(fc.failureCopy('HTTP_500', '').cause.indexOf('500') >= 0);
assert(fc.failureCopy('HTTP_404', '').cause.indexOf('404') >= 0);
assert(fc.failureCopy('HTTP_429', 'too many').diagnostic.indexOf('too many') >= 0);
const unk = fc.failureCopy('SOMETHING_NEW', 'raw leak');
assert(unk.cause.indexOf('内部错误') >= 0 && unk.code === 'UNKNOWN');
assert(!('diagnostic' in unk), '未知码不应带 diagnostic');
assert(fc.failureCopy(null, 'x').cause.indexOf('内部错误') >= 0);
// 敏感码安全反证：JSON.stringify 中不得出现任何 diagnostic 串
const secret = 'sk-LIVE-SECRET-999 token=ghp_LEAK123';
for (const c of ['AUTH', 'AUTH_ERROR', 'ACCOUNT_TOKEN_INVALID', 'INVALID_CREDENTIAL',
                 'MISSING_CREDENTIAL', 'ACCOUNT_SIGN_IN_REQUIRED', 'QUOTA',
                 'ACCOUNT_QUOTA', 'HTTP_401', 'HTTP_403']) {
  const r = fc.failureCopy(c, secret);
  const dump = JSON.stringify(r);
  assert(!('diagnostic' in r), c + ' 返回了 diagnostic');
  assert(dump.indexOf('SECRET') < 0 && dump.indexOf('LEAK') < 0 && dump.indexOf('sk-LIVE') < 0,
         c + ' 泄露诊断: ' + dump);
  assert(fc.isSensitiveCode(c), c + ' 未判为敏感码');
}
// 普通码的诊断也会抹掉密钥样式
const d = fc.failureCopy('DRIVER_ERROR', 'Bearer abc.def sk-SECRET-777 api_key=xyz').diagnostic;
assert(d && d.indexOf('SECRET') < 0 && d.indexOf('abc.def') < 0 && d.indexOf('xyz') < 0, d);
assert(fc.failureCopy('DRIVER_ERROR', '   ').diagnostic === undefined);
// 实际失败码推断
assert(fc.inferFailureCode({type: 'driver_error', message: '上游错误: 认证失败 sk-x'}) === 'AUTH_ERROR');
assert(fc.inferFailureCode({message: '模型返回空完成'}) === 'EMPTY_RESPONSE');
assert(fc.inferFailureCode({message: '请求超时'}) === 'TIMEOUT');
assert(fc.inferFailureCode({type: 'save_error', message: '磁盘满'}) === 'SAVE_ERROR');
assert(fc.inferFailureCode('HTTP_503') === 'HTTP_503');
console.log('NODE_FC_OK');
'''
    rc, out, err = _node(tmp_path, js, [FC_JS])
    assert rc == 0 and 'NODE_FC_OK' in out, out + err


def test_静态契约_内嵌副本一致且两条路径都接线():
    import re
    fc = open(FC_JS, encoding='utf-8').read()
    msg = open(MESSAGES_JS, encoding='utf-8').read()
    app = open(APP_JS, encoding='utf-8').read()
    css = open(STYLE_CSS, encoding='utf-8').read()
    core_fc = re.search(CORE_RE, fc, re.S)
    core_msg = re.search(CORE_RE, msg, re.S)
    assert core_fc and core_msg, '缺少 failure-copy-core 标记'
    assert core_fc.group(0) == core_msg.group(0), 'messages.js 内嵌副本与 failure-copy.js 不一致'
    assert 'addFailure: addFailure' in msg and 'failureCopy: __lhFailureCopy.failureCopy' in msg
    assert 'setAssistantTail: setAssistantTail' in msg
    # 历史回放（renderHistory）失败轮接线
    i = msg.index('} else if (role === "assistant") {')
    assert 'addFailure(' in msg[i:i + 1400] and '失败原因' in msg[i:i + 1400], 'renderHistory 未接失败文案'
    # 实时错误帧与 appendRecord 接线（不再直接拼原始错误串）
    assert 'addFailure(errCodeIn, errMsg)' in app, 'app.js 实时错误帧未走 addFailure'
    assert 'addSystem("驱动失败："' not in app, 'app.js 仍直接把原始错误串当主文案'
    k = app.index('} else if (role === "assistant") {')
    assert 'Messages.addFailure' in app[k:k + 1400], 'appendRecord 未接失败文案'
    assert '失败原因' in app[k:k + 1400]
    assert '.sys.failure-row' in css and '.failure-detail-toggle' in css and '.failure-detail' in css


_CASES_JS = r'''
function reset() {
  const r = document.getElementById('messages');
  r.children.length = 0;
}
function allRows() {
  return document.getElementById('messages').children;
}
function failureRows() {
  return allRows().filter(c => String(c.className).indexOf('failure-row') >= 0);
}
function findIn(el, sel) {
  const stack = (el.children || []).slice();
  while (stack.length) {
    const c = stack.pop();
    if (sel[0] === '.') {
      const want = sel.slice(1);
      const toks = String(c.className || '').split(/\s+/);
      if (toks.indexOf(want) >= 0) return c;
    } else if (c.tagName === sel.toUpperCase()) return c;
    (c.children || []).forEach(x => stack.push(x));
  }
  return null;
}
function treeText(el) {
  let s = '';
  if (el._text) s += el._text;
  (el.children || []).forEach(c => { s += treeText(c); });
  return s;
}
function newRows() {
  return failureRows();
}
function assert(cond, msg) { if (!cond) throw new Error(msg); }
function armSend() {
  let stream = null;
  global.__lhSetFetcher(function (url, opts) {
    const body = opts && opts.body ? JSON.parse(opts.body) : {};
    global.__lhRequests = global.__lhRequests || [];
    global.__lhRequests.push(body);
    stream = global.__lhMakeSseStream([]);
    return Promise.resolve({ ok: true, status: 200, body: stream.body });
  });
  return () => stream;
}

const CASES = {
  async 普通失败行默认折叠可展开() {
    reset();
    const row = Messages.addFailure('DRIVER_ERROR', 'provider said boom');
    assert(!row || String(row.className).indexOf('failure-row') >= 0 || failureRows().length === 1, '未创建失败行');
    const rows = failureRows();
    assert(rows.length === 1, '失败行数量异常: ' + rows.length);
    const r = rows[0];
    const main = findIn(r, '.failure-copy');
    assert(main, '缺主文案 .failure-copy');
    assert(main.textContent.indexOf('驱动失败') >= 0, '主文案缺原因: ' + main.textContent);
    assert(main.textContent.indexOf('boom') < 0, '原始诊断不应进主文案: ' + main.textContent);
    const btn = findIn(r, '.failure-detail-toggle');
    const body = findIn(r, '.failure-detail');
    assert(btn && body, '缺少详情控件或详情体');
    assert(btn.getAttribute('aria-expanded') === 'false', 'aria-expanded 默认应为 false');
    assert(body.hidden === true, '详情默认应收起');
    assert(treeText(r).indexOf('provider said boom') >= 0, '详情缺原始诊断');
    btn.click();
    assert(btn.getAttribute('aria-expanded') === 'true', '点击后 aria-expanded 应为 true');
    assert(body.hidden === false, '点击后详情应展开');
    assert(btn.textContent === '收起', '展开后按钮应为「收起」: ' + btn.textContent);
    btn.click();
    assert(btn.getAttribute('aria-expanded') === 'false', '再次点击应收起');
    assert(body.hidden === true, '再次点击详情应收起');
  },

  async 敏感码不渲染详情且DOM无敏感串() {
    reset();
    const secret = 'sk-LIVE-SECRET-999 token=ghp_LEAK123';
    for (const code of ['AUTH', 'AUTH_ERROR', 'ACCOUNT_TOKEN_INVALID', 'INVALID_CREDENTIAL',
      'MISSING_CREDENTIAL', 'ACCOUNT_SIGN_IN_REQUIRED', 'QUOTA', 'ACCOUNT_QUOTA', 'HTTP_401']) {
      const res = Messages.failureCopy(code, secret);
      const dump = JSON.stringify(res);
      assert(dump.indexOf('SECRET') < 0 && dump.indexOf('LEAK') < 0, code + ' 返回值泄露诊断');
      Messages.addFailure(code, secret);
    }
    const rows = failureRows();
    assert(rows.length >= 9, '敏感失败行数量异常: ' + rows.length);
    for (const r of rows) {
      assert(!findIn(r, '.failure-detail-toggle'), '敏感码不应渲染详情按钮');
      assert(!findIn(r, '.failure-detail'), '敏感码不应渲染详情体');
      assert(treeText(r).indexOf('详情') < 0, '敏感行不应出现「详情」');
    }
    const all = rows.map(treeText).join('\n');
    assert(all.indexOf('SECRET') < 0 && all.indexOf('LEAK') < 0 && all.indexOf('sk-LIVE') < 0,
      'DOM 出现敏感串: ' + all);
  },

  async 历史回放两条路径文案一致() {
    reset();
    const rec = { 角色: 'assistant', 内容: '', 状态: 'failed', 失败原因: 'provider boom detail' };
    Messages.renderHistory([{ 角色: 'user', 内容: '你好' }, rec]);
    let rows = failureRows();
    assert(rows.length === 1, 'renderHistory 失败轮数量异常: ' + rows.length);
    const expected = Messages.failureCopy(Messages.inferFailureCode({ type: 'driver_error', message: rec['失败原因'] }), rec['失败原因']);
    const main1 = findIn(rows[0], '.failure-copy');
    assert(main1 && main1.textContent === expected.message, '回放文案与 failureCopy 不一致: ' + (main1 && main1.textContent));
    const btn1 = findIn(rows[0], '.failure-detail-toggle');
    const body1 = findIn(rows[0], '.failure-detail');
    assert(btn1 && body1 && body1.hidden === true, '回放详情默认未收起');
    assert(treeText(rows[0]).indexOf('provider boom detail') >= 0, '回放详情缺诊断');

    // 含系统回执 → 走 app.js appendRecord 路径
    reset();
    T.renderSessionHistory([
      { 角色: 'user', 内容: '你好' }, rec, { 角色: 'system', 内容: '回执' }
    ]);
    rows = failureRows();
    assert(rows.length === 1, 'appendRecord 失败轮数量异常: ' + rows.length);
    const main2 = findIn(rows[0], '.failure-copy');
    assert(main2 && main2.textContent === main1.textContent, '两条回放路径文案不一致');
    const btn2 = findIn(rows[0], '.failure-detail-toggle');
    const body2 = findIn(rows[0], '.failure-detail');
    assert(btn2 && body2 && body2.hidden === true && btn2.getAttribute('aria-expanded') === 'false',
      'appendRecord 详情默认未收起');
  },

  async 历史回放敏感失败不泄露() {
    reset();
    Messages.renderHistory([
      { 角色: 'user', 内容: '你好' },
      { 角色: 'assistant', 内容: '', 状态: 'failed', 失败原因: '认证失败 sk-replay-SECRET' }
    ]);
    const rows = failureRows();
    assert(rows.length === 1, '敏感回放行数量异常: ' + rows.length);
    const r = rows[0];
    const main = findIn(r, '.failure-copy');
    assert(main && main.textContent.indexOf('认证失败') >= 0, '敏感回放主文案不对: ' + (main && main.textContent));
    assert(!findIn(r, '.failure-detail-toggle'), '敏感回放不应有详情按钮');
    assert(treeText(r).indexOf('sk-replay-SECRET') < 0, '敏感回放 DOM 泄露诊断');
  },

  async 实时错误帧普通诊断走失败文案() {
    reset();
    const getStream = armSend();
    const p = T.sendMessage('hi');
    await sleep(20);
    const st = getStream();
    st.push(global.__lhSseFrame({ error: { message: 'provider boom detail', type: 'driver_error' } }));
    await sleep(20);
    const rows = failureRows();
    assert(rows.length >= 1, '错误帧未渲染失败行');
    const r = rows[rows.length - 1];
    const main = findIn(r, '.failure-copy');
    assert(main && main.textContent.indexOf('驱动失败') >= 0, '实时失败行主文案不对: ' + (main && main.textContent));
    assert(main.textContent.indexOf('provider boom detail') < 0, '原始诊断不应进主文案');
    const btn = findIn(r, '.failure-detail-toggle');
    const body = findIn(r, '.failure-detail');
    assert(btn && body && body.hidden === true && btn.getAttribute('aria-expanded') === 'false',
      '实时失败行详情默认未收起');
    assert(treeText(r).indexOf('provider boom detail') >= 0, '实时失败行缺诊断详情');
    st.push(global.__lhDONE);
    st.end();
    await p;
  },

  async 实时敏感错误帧不泄露() {
    reset();
    const getStream = armSend();
    const p = T.sendMessage('hi');
    await sleep(20);
    const st = getStream();
    st.push(global.__lhSseFrame({ error: { message: '上游错误: 认证失败 sk-live-SECRET', type: 'driver_error' } }));
    await sleep(20);
    const rows = failureRows();
    assert(rows.length >= 1, '敏感错误帧未渲染失败行');
    const r = rows[rows.length - 1];
    const main = findIn(r, '.failure-copy');
    assert(main && main.textContent.indexOf('认证失败') >= 0, '敏感错误帧主文案不对: ' + (main && main.textContent));
    assert(!findIn(r, '.failure-detail-toggle'), '敏感错误帧不应渲染详情按钮');
    assert(treeText(r).indexOf('sk-live-SECRET') < 0, '敏感错误帧 DOM 泄露诊断');
    st.push(global.__lhDONE);
    st.end();
    await p;
  }
};
'''


def test_DOM_普通失败行默认折叠点击展开(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, '普通失败行默认折叠可展开', tag='t1799')
    assert rc == 0, out + err


def test_DOM_敏感码不渲染详情且无敏感串(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, '敏感码不渲染详情且DOM无敏感串', tag='t1799')
    assert rc == 0, out + err


def test_DOM_历史回放两条路径一致(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, '历史回放两条路径文案一致', tag='t1799')
    assert rc == 0, out + err


def test_DOM_历史回放敏感不泄露(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, '历史回放敏感失败不泄露', tag='t1799')
    assert rc == 0, out + err


def test_DOM_实时错误帧两类路径(tmp_path):
    rc, out, err = run_case(tmp_path, _CASES_JS, '实时错误帧普通诊断走失败文案', tag='t1799')
    assert rc == 0, out + err
    rc, out, err = run_case(tmp_path, _CASES_JS, '实时敏感错误帧不泄露', tag='t1799')
    assert rc == 0, out + err


def test_变异反证_关闭敏感码判定则安全断言判红(tmp_path):
    src = open(FC_JS, encoding='utf-8').read()
    mut = src.replace('function isSensitiveCode(code) {',
                      'function isSensitiveCode(code) { return false;', 1)
    assert mut != src
    mpath = tmp_path / 'failure-copy-mut.js'
    mpath.write_text(mut, encoding='utf-8')
    js = r'''
const fc = require(process.argv[2]);
const secret = 'sk-LIVE-SECRET-999 token=ghp_LEAK123';
for (const c of ['AUTH', 'AUTH_ERROR', 'ACCOUNT_TOKEN_INVALID', 'INVALID_CREDENTIAL',
                 'MISSING_CREDENTIAL', 'ACCOUNT_SIGN_IN_REQUIRED', 'QUOTA',
                 'ACCOUNT_QUOTA', 'HTTP_401', 'HTTP_403']) {
  const r = fc.failureCopy(c, secret);
  if ('diagnostic' in r || JSON.stringify(r).indexOf('SECRET') >= 0) {
    console.error('LEAK_DETECTED ' + c);
    process.exit(3);
  }
}
console.log('NO_LEAK');
'''
    rc, out, err = _node(tmp_path, js, [str(mpath)])
    assert rc != 0 and 'LEAK_DETECTED' in err, '变异反证失效：关闭敏感判定仍判绿 ' + out + err


def test_变异反证_详情默认展开则DOM断言判红(tmp_path, monkeypatch):
    mut_dir = tmp_path / 'webui_mut'
    mut_dir.mkdir()
    for name in ('statusbar-format.js', 'messages.js', 'tool-card.js', 'app.js'):
        shutil.copyfile(os.path.join(WEBUI, name), mut_dir / name)
    m = open(mut_dir / 'messages.js', encoding='utf-8').read()
    mut = m.replace('body.hidden = true;\n      var detailText', 'body.hidden = false;\n      var detailText', 1)
    assert mut != m, 'messages.js 未找到默认折叠锚点'
    (mut_dir / 'messages.js').write_text(mut, encoding='utf-8')
    monkeypatch.setattr(harness, 'WEBUI_DIR', str(mut_dir))
    monkeypatch.setattr(harness, 'APP_JS', str(mut_dir / 'app.js'))
    rc, out, err = run_case(tmp_path, _CASES_JS, '普通失败行默认折叠可展开', tag='rev')
    assert rc != 0, '变异反证失效：详情默认展开仍判绿 ' + out + err
