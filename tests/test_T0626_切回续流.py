# -*- coding: utf-8 -*-
"""T-0626：切回会话/刷新后接上「正在跑的一轮」（前端 since 重订阅 + seq 幂等）。

对齐 hive/tasks/T-0626.md 的现场：
  `abortActiveTurnForSwitch` 切走即 abort 客户端流，服务端按 T-0453 继续跑完；
  切回来只能靠 /queue 轮询「消息数增长 → 整段重放历史」，看不到过程、接不上正在输出的文本。

判据：
  a. 切走 A → 切回 A：/queue 忙就带 `?since=<seq>` 重订阅，继续逐字追加，最终文本完整；
  b. 断流（reader 结束但没有 [DONE]）且服务端忙：带已收到的 seq 续流；
     服务端**故意重发一帧已收过的 seq**，前端必须按 seq 幂等——一个字符都不许重复；
  c. 缺口帧（缓冲被挤出）→ 整段重载并明说「有片段丢失」，不许假装连续；
  d. 静态契约：重订阅 URL 带 since、读流解析 `id:` 行、退避 5 次后降级轮询。

行为用例走 tests/webui_harness（真 app.js + 真 sendMessage/readStream/selectSession）。
"""
import os

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_JS = os.path.join(ROOT, 'webui', 'app.js')


# ---------------------------------------------------------------------
# 静态契约
# ---------------------------------------------------------------------
def test_静态契约_since重订阅与seq幂等():
    src = open(APP_JS, 'r', encoding='utf-8').read()
    for token in ('function resumeStream(', 'function maybeResumeStream(',
                  '"/stream?since="', 'RESUME_BACKOFF_MS', 'RESUME_MAX_ATTEMPTS',
                  'line.indexOf("id:") === 0', '续流', '已重新接上正在执行的任务',
                  '有片段丢失', '流缺口'):
        assert token in src, ('缺少续流要素', token)
    # 退避阶梯必须是 0.5/1/2/4/8s，最多 5 次（卡面写死的规格）
    assert 'var RESUME_BACKOFF_MS = [500, 1000, 2000, 4000, 8000];' in src
    assert 'var RESUME_MAX_ATTEMPTS = 5;' in src
    # 不许把「整段历史重放」当续流：重订阅只允许走 /stream?since=
    assert '"/api/sessions/" + encodeURIComponent(id) + "/stream?since="' in src
    # T-0421 的静态断言不能被破坏：selectSession 仍用详情端点
    assert 'fetch("/api/sessions/" + encodeURIComponent(id)' in src


# ---------------------------------------------------------------------
# 行为用例
# ---------------------------------------------------------------------
_CASES_JS = r'''
function sysRows() {
  const root = document.getElementById('messages');
  return root.children.filter(c => String(c.className).indexOf('sys') >= 0);
}
function sysText() { return sysRows().map(r => String(r.textContent)).join('\n'); }
// 桩的 innerHTML="" 不会清 children（真浏览器会），所以只比对「最后一条」assistant 气泡——
// 等价于真浏览器里切回会话后唯一的那条正在输出的气泡。
function assistantText() {
  const root = document.getElementById('messages');
  const rows = root.children.filter(c => String(c.className).indexOf('assistant') >= 0);
  if (!rows.length) return '';
  const s = rows[rows.length - 1].querySelector('.mtext');
  return s ? String(s.innerHTML) : '';
}
function countChar(s, ch) { return String(s).split(ch).length - 1; }

function trackUrls() {
  global.__lhUrls = [];
  const base = global.fetch;
  global.fetch = function (url, opts) {
    global.__lhUrls.push(String(url));
    return base(url, opts);
  };
}
function urlCount(part) {
  return global.__lhUrls.filter(u => u.indexOf(part) >= 0).length;
}

function queueIdle() {
  return { '忙': false, '深度': 0, '占用秒': 0, '待办': [] };
}
function queueBusy() {
  return { '忙': true, '深度': 1, '占用秒': 42,
    '执行': { '阶段': '生成', '步号': 3, '心跳年龄秒': 1 } };
}
function jsonResp(obj) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(obj) });
}
function sseFrame(id, text) {
  return 'id: ' + id + '\ndata: ' + JSON.stringify(
    { 'choices': [{ 'index': 0, 'delta': { 'content': text } }] }) + '\n\n';
}
function sseStream(mark) {
  return Promise.resolve({ ok: true, status: 200,
    headers: { get: () => 'text/event-stream; charset=utf-8' },
    body: mark.body });
}

// 场景装配：A 的历史只有一条 user；chat 开流；/stream 开续流；/queue 忙
function install(opts) {
  opts = opts || {};
  const box = { chat: null, resume: null };
  global.__lhSetFetcher(function (url, o) {
    const u = String(url);
    if (u.indexOf('/queue') >= 0) {
      // /queue 是会话级的：B 没在跑，不该被 A 的忙态带亮
      return jsonResp(u.indexOf('s-b') >= 0 ? queueIdle() : (opts.queue || queueBusy()));
    }
    if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
    if (u.indexOf('/stream') >= 0) {
      box.resume = global.__lhMakeSseStream([]);
      return sseStream(box.resume);
    }
    if (u.indexOf('/api/sessions/') >= 0) {
      const isB = u.indexOf('s-b') >= 0;
      return jsonResp({ '消息': isB ? [] : [{ '角色': 'user', '内容': '你好' }] });
    }
    box.chat = global.__lhMakeSseStream([]);
    return Promise.resolve({ ok: true, status: 200, body: box.chat.body });
  });
  return box;
}

const CASES = {
  // a. 切走再切回：带 since 重订阅，继续追加，文本完整且不重复
  async switchBackResumes() {
    trackUrls();
    install({ queue: queueIdle() });
    T.selectSession('s-a');
    await sleep(40);
    const box = install({ queue: queueBusy() });
    T.sendMessage('你好');
    await sleep(20);
    box.chat.push(sseFrame(1, '一'));
    box.chat.push(sseFrame(2, '二'));
    box.chat.push(sseFrame(3, '三'));
    await sleep(30);
    if (T.state().streaming !== true) throw new Error('未进入 streaming');
    if (T.state().lastSeq !== 3) throw new Error('未记住最后 seq: ' + T.state().lastSeq);

    // 切走：abort 客户端流（服务端仍在跑）
    T.selectSession('s-b');
    await sleep(40);
    if (T.state().streaming !== false) throw new Error('切走后仍 streaming');

    // 切回：/queue 忙 → 带 since=0 重订阅（历史已整段重绘，缓冲只含当前轮）
    T.selectSession('s-a');
    await sleep(120);
    if (urlCount('/stream?since=0') < 1) {
      throw new Error('切回未重订阅续流: ' + global.__lhUrls.join(','));
    }
    if (!box.resume) throw new Error('续流请求未拿到 SSE 流');

    // 服务端从缓冲开头重放：1..6 + [DONE]
    const chars = ['一', '二', '三', '四', '五', '六'];
    for (let i = 1; i <= 6; i++) box.resume.push(sseFrame(i, chars[i - 1]));
    box.resume.push(global.__lhDONE);
    box.resume.end();
    // 切走时 abort 掉的那条流在桩里不会 reject（真浏览器会），p 永不落地——这里等状态即可
    await sleep(200);

    const txt = assistantText();
    if (txt.indexOf('一二三四五六') < 0) throw new Error('切回后没接上完整输出: ' + txt);
    if (countChar(txt, '一') !== 1 || countChar(txt, '六') !== 1) {
      throw new Error('续流重复渲染: ' + txt);
    }
    if (T.state().streaming !== false) throw new Error('收口后仍 streaming');
    if (sysText().indexOf('已重新接上正在执行的任务') < 0) {
      throw new Error('没有「已重新接上」提示: ' + sysText());
    }
  },

  // b. 断流（reader 结束无 [DONE]）+ 服务端忙：按已收 seq 续流，重发帧必须被 seq 幂等丢掉
  async breakResumesWithoutDup() {
    trackUrls();
    install({ queue: queueIdle() });
    T.selectSession('s-a');
    await sleep(40);
    const box = install({ queue: queueBusy() });
    const p = T.sendMessage('你好');
    await sleep(20);
    box.chat.push(sseFrame(1, '一'));
    box.chat.push(sseFrame(2, '二'));
    box.chat.push(sseFrame(3, '三'));
    await sleep(30);
    box.chat.end();   // 没有 [DONE]：readStream 读到 done → truncated
    await sleep(150);   // 断流处理会挂住 sendMessage 的 promise（等续流收口），先别 await

    if (urlCount('/stream?since=3') < 1) {
      throw new Error('断流后未带 since=3 续流: ' + global.__lhUrls.join(',') + ' | SYS=' + sysText() + ' | ST=' + JSON.stringify(T.state()));
    }
    if (!box.resume) throw new Error('续流请求未拿到 SSE 流');
    // 服务端故意重发 3（客户端已收过）——必须按 seq 幂等，不许出现「三三」
    box.resume.push(sseFrame(3, '三'));
    box.resume.push(sseFrame(4, '四'));
    box.resume.push(sseFrame(5, '五'));
    box.resume.push(sseFrame(6, '六'));
    box.resume.push(global.__lhDONE);
    box.resume.end();
    await p;
    await sleep(150);

    const txt = assistantText();
    if (txt.indexOf('一二三四五六') < 0) throw new Error('续流没补齐后续输出: ' + txt);
    if (countChar(txt, '三') !== 1) throw new Error('已收过的 seq 被重复渲染: ' + txt);
    if (T.state().streaming !== false) throw new Error('续流结束后仍 streaming');
  },

  // c. 缺口：缓冲被挤出 → 整段重载 + 明说丢失，不许假装连续
  async gapReloadsAndSaysSo() {
    trackUrls();
    install({ queue: queueIdle() });
    T.selectSession('s-a');
    await sleep(40);
    const box = install({ queue: queueBusy() });
    const p = T.sendMessage('你好');
    await sleep(20);
    box.chat.push(sseFrame(1, '一'));
    box.chat.end();
    await sleep(150);
    if (!box.resume) throw new Error('断流后未发起续流');
    const before = urlCount('/api/sessions/s-a');
    box.resume.push('data: ' + JSON.stringify({ '种类': '流缺口', '缺口': true,
      'since': 1, '最早': 40 }) + '\n\n');
    box.resume.push(sseFrame(40, '四'));
    box.resume.push(global.__lhDONE);
    box.resume.end();
    await p;
    await sleep(200);

    if (sysText().indexOf('有片段丢失') < 0) throw new Error('缺口未明说丢失: ' + sysText());
    if (urlCount('/api/sessions/s-a') <= before) throw new Error('缺口未整段重载会话历史');
    if (T.state().streaming !== false) throw new Error('缺口处理后仍 streaming');
  },
};
'''

_CASES_JS_FULL = _CASES_JS


def _run(tmp_path, case):
    rc, out, err = run_case(tmp_path, _CASES_JS_FULL, case, tag='t0626')
    assert rc == 0, f'{case} 失败\nSTDOUT:\n{out}\nSTDERR:\n{err}'
    assert f'CASE_OK {case}' in out, out


def test_切走再切回接上正在输出的一轮(tmp_path):
    _run(tmp_path, 'switchBackResumes')


def test_断流续流按seq幂等不重复(tmp_path):
    _run(tmp_path, 'breakResumesWithoutDup')


def test_缺口明说丢失并整段重载(tmp_path):
    _run(tmp_path, 'gapReloadsAndSaysSo')
