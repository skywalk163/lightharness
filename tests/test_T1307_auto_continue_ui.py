# -*- coding: utf-8 -*-
"""T-1307：自动续跑可观测与收口（前端呈现 / 会话级轮数 / 进展提示 / 文档）。

判据：
  1. node --check webui/app.js、webui/messages.js；
  2. 静态契约：自动续跑帧分支、自动续轮读取、文案「自动继续」「已自动续跑」、
     会话轮次展示、规划段「简报进展」、四处文档含 HARNESS_AUTO_CONTINUE_ROUNDS / 自动续轮；
  3. 行为（真链路 node + tests/webui_harness）：
     a. 喂 自动续跑 帧 → 系统行含「自动继续」且出现 2、8；streaming 不被破坏；
     b. 喂 max-steps + 自动续轮=8 → 含「已自动续跑 8 轮」且仍有「继续」按钮；
     c. 喂 max-steps + 自动续轮=0 → 旧文案仍在且不含「已自动续跑」；
     d. 喂 会话轮次=12/轮次数=2/步数=3/累计步数=40 → 顶栏轮次槽=12（会话级），步数槽=3（旧口径）；
  4. 生产提示规划段含「简报进展」且总长 ≤ 生产提示上限（6000）。
"""
import os
import subprocess
import sys

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI = os.path.join(ROOT, 'webui')
APP_JS = os.path.join(WEBUI, 'app.js')
MESSAGES_JS = os.path.join(WEBUI, 'messages.js')
RUNNER = os.path.join(ROOT, '运行.py')
NODE_TIMEOUT = 60

DOCS = {
    'CHANGELOG.md': os.path.join(ROOT, 'CHANGELOG.md'),
    'docs/配置参考.md': os.path.join(ROOT, 'docs', '配置参考.md'),
    'docs/功能对标/模式规格.md': os.path.join(ROOT, 'docs', '功能对标', '模式规格.md'),
    'README.md': os.path.join(ROOT, 'README.md'),
}


def _run_node(args, timeout=NODE_TIMEOUT):
    env = dict(os.environ)
    env['NODE_OPTIONS'] = ''
    proc = subprocess.run(['node'] + args, capture_output=True, timeout=timeout, env=env)
    return (proc.returncode,
            proc.stdout.decode('utf-8', errors='replace'),
            proc.stderr.decode('utf-8', errors='replace'))


def test_node语法检查():
    for path in (APP_JS, MESSAGES_JS):
        rc, out, err = _run_node(['--check', path])
        assert rc == 0, ('语法检查失败', path, out, err)


def test_静态契约():
    src = open(APP_JS, 'r', encoding='utf-8').read()
    for token in ('json.种类 === "自动续跑"', '自动续轮', '自动继续', '已自动续跑', '会话轮次'):
        assert token in src, ('app.js 缺自动续跑前端契约', token)
    # 两处轮次展示（顶栏 + 弹层）都优先会话轮次
    assert src.count('pickStatNum(s, ["会话轮次", "轮次数", "轮次", "累计轮次"])') == 2, \
        '顶栏与弹层轮次都应优先取 会话轮次'
    prompt_src = open(os.path.join(ROOT, 'src', '系统提示.light'), 'r', encoding='utf-8').read()
    assert '简报进展' in prompt_src, '系统提示缺「简报进展」要求'
    for name, path in DOCS.items():
        text = open(path, 'r', encoding='utf-8').read()
        for token in ('HARNESS_AUTO_CONTINUE_ROUNDS', '自动续轮'):
            assert token in text, ('文档缺自动续跑说明', name, token)


_CASES_JS = r'''
function sysRows() {
  const root = document.getElementById('messages');
  return root.children.filter(c => String(c.className).indexOf('sys') >= 0);
}
function findButton(row, cls) {
  const stack = [row];
  while (stack.length) {
    const cur = stack.pop();
    for (const c of cur.children) {
      if (String(c.className).indexOf(cls) >= 0) return c;
      stack.push(c);
    }
  }
  return null;
}
function allSysText() {
  return sysRows().map(r => String(r.textContent)).join('\n');
}
function armSend() {
  let stream = null;
  global.__lhSetFetcher(function (url, opts) {
    const body = opts && opts.body ? JSON.parse(opts.body) : {};
    global.__lhRequests.push(body);
    stream = global.__lhMakeSseStream([]);
    return Promise.resolve({ ok: true, status: 200, body: stream.body });
  });
  return () => stream;
}

const CASES = {
  // 判据 3a：自动续跑帧 → 系统行含「自动继续」+ 轮次/上限，且不破坏 streaming
  async autoContinueFrame() {
    const getStream = armSend();
    const p = T.sendMessage('长任务');
    await sleep(20);
    const st = getStream();
    st.push(global.__lhSseFrame({ '种类': '自动续跑', '轮次': 2, '上限': 8, '步数上限': 96 }));
    await sleep(20);
    const txt = allSysText();
    if (txt.indexOf('自动继续') < 0) throw new Error('自动续跑帧未渲染「自动继续」: ' + txt);
    if (txt.indexOf('2') < 0 || txt.indexOf('8') < 0) throw new Error('自动续跑帧缺轮次/上限: ' + txt);
    if (T.state().streaming !== true) throw new Error('自动续跑帧不应结束 streaming');
    st.push(global.__lhDONE);
    st.end();
    await p;
  },

  // 判据 3b：max-steps + 自动续轮=8 → 文案含「已自动续跑 8 轮」+ 继续按钮
  async endReasonAutoContinued() {
    const getStream = armSend();
    const p = T.sendMessage('长任务');
    await sleep(20);
    const st = getStream();
    st.push(global.__lhSseFrame({
      '种类': '统计', '结束原因': 'max-steps', '步数上限': 96,
      '自动续轮': 8, '自动续轮上限': 8
    }));
    await sleep(20);
    const txt = allSysText();
    if (txt.indexOf('已自动续跑 8 轮') < 0) throw new Error('缺少「已自动续跑 8 轮」: ' + txt);
    let btn = null;
    for (const r of sysRows()) {
      const b = findButton(r, 'continue-btn');
      if (b) { btn = b; break; }
    }
    if (!btn) throw new Error('自动续跑后触顶仍应保留「继续」按钮');
    st.push(global.__lhDONE);
    st.end();
    await p;
  },

  // 判据 3c：max-steps + 自动续轮=0 → 旧文案回归，不出现「已自动续跑」
  async endReasonLegacy() {
    const getStream = armSend();
    const p = T.sendMessage('旧行为');
    await sleep(20);
    const st = getStream();
    st.push(global.__lhSseFrame({
      '种类': '统计', '结束原因': 'max-steps', '步数上限': 96, '自动续轮': 0
    }));
    await sleep(20);
    const txt = allSysText();
    if (txt.indexOf('已自动续跑') >= 0) throw new Error('自动续轮=0 不应出现「已自动续跑」: ' + txt);
    if (txt.indexOf('本轮达到步数上限') < 0) throw new Error('旧文案丢失: ' + txt);
    if (txt.indexOf('继续') < 0) throw new Error('旧文案缺「继续」指引: ' + txt);
    st.push(global.__lhDONE);
    st.end();
    await p;
  },

  // 判据 3d：统计帧 会话轮次=12 → 顶栏轮次槽 12（会话级），步数槽仍取 步数=3
  async sessionTurnsDisplay() {
    const getStream = armSend();
    const p = T.sendMessage('会话统计');
    await sleep(20);
    const st = getStream();
    st.push(global.__lhSseFrame({
      '种类': '统计', '会话轮次': 12, '轮次数': 2, '步数': 3, '累计步数': 40
    }));
    await sleep(20);
    const turnsEl = document.getElementById('sb-turns');
    const stepsEl = document.getElementById('sb-steps');
    if (String(turnsEl.textContent) !== '12') {
      throw new Error('顶栏轮次槽应显示会话级 12，实际 ' + turnsEl.textContent);
    }
    if (String(stepsEl.textContent) !== '3') {
      throw new Error('顶栏步数槽应保持旧口径 3，实际 ' + stepsEl.textContent);
    }
    st.push(global.__lhDONE);
    st.end();
    await p;
  }
};
'''


def _run_case(tmp_path, case):
    return run_case(tmp_path, _CASES_JS, case, tag='t1307')


def test_自动续跑帧渲染且不断流(tmp_path):
    rc, out, err = _run_case(tmp_path, 'autoContinueFrame')
    assert rc == 0, (out[-800:], err[-800:])
    assert 'CASE_OK' in out, out


def test_自动续跑后触顶文案与继续按钮(tmp_path):
    rc, out, err = _run_case(tmp_path, 'endReasonAutoContinued')
    assert rc == 0, (out[-800:], err[-800:])
    assert 'CASE_OK' in out, out


def test_自动续轮0保留旧文案(tmp_path):
    rc, out, err = _run_case(tmp_path, 'endReasonLegacy')
    assert rc == 0, (out[-800:], err[-800:])
    assert 'CASE_OK' in out, out


def test_会话轮次顶栏优先展示(tmp_path):
    rc, out, err = _run_case(tmp_path, 'sessionTurnsDisplay')
    assert rc == 0, (out[-800:], err[-800:])
    assert 'CASE_OK' in out, out


_PROBE = r'''
从 系统提示 导入 规划段, 生产提示文本, 生产提示上限

段落 含(文本, 子串):
  如果 文本.包含(子串):
    返回 "1"
  返回 "0"

段落 主程():
  设 规划 为 规划段()
  设 提示 为 生产提示文本()
  打印("PLAN_LEN=" + 转字符串(长(规划)))
  打印("PLAN_HAS=" + 含(规划, "简报进展"))
  打印("PROMPT_LEN=" + 转字符串(长(提示)))
  打印("PROMPT_MAX=" + 转字符串(生产提示上限()))
  打印("PROMPT_HAS=" + 含(提示, "简报进展"))
  打印("PROMPT_OLD=" + 含(提示, "先规划，再动手"))
主程()
'''


def _env_for_prompt():
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE',
                        'HARNESS_WEB_TOKEN', 'HARNESS_ENDPOINT', 'HARNESS_API_KEY',
                        'HARNESS_MODEL', 'HARNESS_MODEL_CONTEXT_WINDOW', 'HARNESS_HOME',
                        'DSH_HOME', 'AGENTS_HOME', 'HARNESS_PRESET', 'HARNESS_MCP_CONFIG')}
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def test_规划段简报进展且生产提示不超上限(tmp_path):
    path = tmp_path / 'prompt_probe.light'
    path.write_text(_PROBE, encoding='utf-8')
    proc = subprocess.run([sys.executable, RUNNER, str(path)], cwd=ROOT,
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=240, env=_env_for_prompt())
    assert proc.returncode == 0, (proc.stdout[-800:], proc.stderr[-800:])
    kv = {}
    for line in proc.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    assert kv.get('PLAN_HAS') == '1', kv
    assert kv.get('PROMPT_HAS') == '1', kv
    assert kv.get('PROMPT_OLD') == '1', kv
    plen = int(kv['PLAN_LEN'])
    total = int(kv['PROMPT_LEN'])
    limit = int(kv['PROMPT_MAX'])
    assert plen > 0 and total > 0, kv
    assert total <= limit, ('生产提示超上限', total, limit, kv)
