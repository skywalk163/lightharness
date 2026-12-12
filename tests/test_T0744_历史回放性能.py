# -*- coding: utf-8 -*-
"""T-0744 长会话切换与历史回放性能：量基线 → 回放/读盘去重 → 反跑验收。

用户原话（看板长期挂在消息区的那几位）：
  ·「每次切会话要等好几秒，消息几条就出来了，但界面会先白/卡一下。」
  ·「一个会话里几百条消息，滚动开始掉帧；我的消息净是长代码块和工具卡片。」

本轮不是功能缺失，是**性能债**：同样内容、更少重建/重排。两条热点（读码确认，非猜测）：

  1. 前端回放（webui/messages.js `renderHistory`、webui/app.js `renderSessionHistory`）：
     旧路径每加一行都 `appendChild` 到活树 + `stickToBottom()`；后者读 `scrollHeight`
     → **每条消息强制一次同步布局**，几百条消息就是几百次全树排版，总代价 O(n²)。
     另有 `highlightCode` 每行 `new RegExp(...)`（200 行代码块 = 200 次正则编译）。
     修法：整段回放装进离屏 `DocumentFragment`，一次插入 + 一次贴底；关键词正则按语言缓存。
  2. 服务端 `GET /api/sessions/<id>`（src/web服务器.light `处理会话详情`）：`取计划状态`
     走 `取会话`（读一次会话日志），`生成会话种子` 又自己 `读入会话`（同一个文件第二次整盘读）。
     修法：详情接口一次载入会话对象，计划与统计种子共用它。

## 判据怎么做的（为什么不是「跑一遍看着快就行」）

  · 静态/结构计数是真实测量：活树插入次数（`#messages` 上的 appendChild 次数）、
    强制布局次数（`scrollHeight/clientHeight` 在活树上的读次数）、DOM 节点数、
    以及**渲染结果签名**（逐节点的 tagName/className/文本/innerHTML 串）。
  · 耗时用真实时钟（`process.hrtime`）量；为了不在无排版的 DOM 桩上得出「优化前后一样快」
    的假象，harness 提供**可开关的强制布局成本模型**（`__lhPerfEnable`）：读一次活树
    scrollHeight 记一次布局，代价 ∝ 活树节点数，且布局未失效时不重复计费（与浏览器一致）。
    默认关闭，只有本文件打开。
  · 反跑：`Messages.setHistoryBatch(false)` 即回旧逐条路径，结构判据与耗时判据必须立红。

## 基线数字（本机 Windows / node 22，桩内 PER_NODE=400 口径）

见 `docs/webui-对标dsh.md` 的「性能基线」小节：优化前后实测数字与门槛（≤60%）都记在那里。
"""
import json
import os
import subprocess
import sys
import tempfile

import pytest

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
APP_JS = os.path.join(ROOT, 'webui', 'app.js')

TIMEOUT_SEC = 300
DONE_MARK = 'T0744-DRIVER-DONE'


# --------------------------------------------------------------------------- #
# 前端：node + 共用 DOM 桩（零依赖，无 jsdom / playwright）
# --------------------------------------------------------------------------- #
CASES_JS = r'''
const TT = global.__lhTest;

// 性能判据必须按浏览器语义清屏：桩默认「innerHTML 只存串、不清子节点」（既有用例依赖
// 那个语义），这里显式打开严格模式，否则上一轮的行会留在活树里污染节点数/成本。
global.__lhStrictDom = true;

// 建模口径：一次强制布局按活树节点数 × PER_NODE 次空转计费。
// 标定：本机与验证机实测空转 ≈1.1~1.5ns/次 → PER_NODE=900 ≈ 1µs/节点，
// 与 Chromium 对「文本 + 内联标签」密集树的强制排版量级同阶（0.5~1.5µs/节点）。
// 只有本文件打开这个模型；结构计数（inserts / layoutReads / nodes）不依赖它。
const PER_NODE = 900;

function assert(c, m) { if (!c) throw new Error(m); }
function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

// ---------------- 造数据：200 条（3 段 >200 行代码块 / 20 个工具卡 / 5 条 system） ----------------
function codeBlock(lang, lines) {
  var out = ['```' + lang];
  for (var i = 0; i < lines; i++) {
    if (lang === 'python') {
      out.push('def 处理' + i + '(x, y=2):  # 第 ' + i + ' 行');
      out.push('    return "结果' + i + '" + str(x * ' + i + ')');
    } else if (lang === 'sh') {
      out.push('echo "第 ' + i + ' 行: $(date +%s)" || exit ' + (i % 3));
    } else {
      out.push('var 值' + i + ' = { 编号: ' + i + ', 文本: "第 ' + i + ' 行" }; // 注释 ' + i);
      out.push('if (值' + i + '.编号 > 10) { return 值' + i + '.文本; }');
    }
  }
  out.push('```');
  return out.join('\n');
}

function prose(n) {
  return '这是第 ' + n + ' 条助手回复（T0744 基准数据）。含 `行内代码`、**加粗**、' +
    '*斜体* 与 [链接](https://example.com/p?n=' + n + '&k=1) 等行内记号。\n\n' +
    '- 第一条要点：模块 M' + n + ' 的边界条件\n' +
    '- 第二条要点：回放时不要重排整棵树\n\n' +
    '> 引用一段：同内容、更少重建。\n';
}

function buildHistory(withSystem) {
  var list = [];
  var sys = 0, tool = 0, big = 0, seq = 0;
  var langs = ['python', 'js', 'sh'];
  while (list.length < 200) {
    seq += 1;
    if (withSystem && sys < 5 && seq % 37 === 0) {
      list.push({ 角色: 'system', 内容: '[排队中] 第 ' + (sys + 1) + ' 条待办已受理，等本轮结束再执行' });
      sys += 1; continue;
    }
    if (tool < 20 && seq % 7 === 0) {
      var cid = 'call-' + tool;
      list.push({ 角色: 'tool-call', 内容: JSON.stringify({
        工具名: 'bash', 参数: 'ls -la /tmp/工具体' + tool, 调用id: cid, 轮次: 1 }) });
      list.push({ 角色: 'tool-result', 内容: JSON.stringify({
        工具名: 'bash', 结果: '工具输出第 ' + tool + ' 行：ok', 调用id: cid, 是否错误: false }) });
      tool += 1; continue;
    }
    if (big < 3 && seq % 23 === 0) {
      list.push({ 角色: 'assistant',
        内容: '下面这段代码比较长（' + langs[big] + '）：\n\n' + codeBlock(langs[big], 210) + '\n\n以上。' });
      big += 1; continue;
    }
    if (seq % 2 === 1) list.push({ 角色: 'user', 内容: '第 ' + seq + ' 条用户消息：请检查模块 M' + seq + ' 的边界条件。' });
    else list.push({ 角色: 'assistant', 内容: prose(seq) });
  }
  return list.slice(0, 200);
}

// ---------------- 渲染结果签名（逐节点 tag/class/文本/innerHTML） ----------------
function sigOf(el) {
  var out = [];
  (function walk(n) {
    // 读 textContent / innerHTML 不触发强制布局（桩里只有 scrollHeight/clientHeight 计费）
    out.push(String(n.tagName || '#') + '|' + String(n.className || '') +
      '|' + String(n.textContent || '') + '|' + String(n.innerHTML || ''));
    var kids = n.children || [];
    for (var i = 0; i < kids.length; i++) walk(kids[i]);
  })(el);
  return out.join('\n');
}

function msgsRoot() { return document.getElementById('messages'); }

// 一次回放（开关由 Messages.setHistoryBatch 决定），返回耗时与结构计数
function measure(list) {
  var M = window.Messages;
  var rootEl = msgsRoot();
  global.__lhPerfEnable(rootEl, PER_NODE);
  global.__lhPerfReset();
  var t0 = global.__lhNowHr();
  M.renderHistory(list);
  var t1 = global.__lhNowHr();
  var st = {
    ms: t1 - t0,
    inserts: global.__lhPerf.inserts,
    layoutReads: global.__lhPerf.layoutReads,
    nodes: global.__lhDomNodes(rootEl),
    sig: sigOf(rootEl)
  };
  global.__lhPerfDisable();
  return st;
}

function allHtml(el) {
  var s = String(el.className || '') + ' ' + String(el.textContent || '') + ' ' + String(el.innerHTML || '');
  var kids = el.children || [];
  for (var i = 0; i < kids.length; i++) s += ' ' + allHtml(kids[i]);
  return s;
}

function hasClass(el, cls) {
  if (String(el.className || '').indexOf(cls) >= 0) return true;
  var kids = el.children || [];
  for (var i = 0; i < kids.length; i++) if (hasClass(kids[i], cls)) return true;
  return false;
}

function countOccur(hay, needle) {
  var n = 0, i = 0;
  while (true) {
    i = hay.indexOf(needle, i);
    if (i < 0) return n;
    n += 1; i += needle.length;
  }
}

function report(tag, a, b) {
  // 打印给 Python 侧做失败诊断与文档取数（前缀固定，便于 grep）
  console.log('BASELINE ' + JSON.stringify({ tag: tag, optimized: a && {
    ms: Math.round(a.ms * 100) / 100, inserts: a.inserts, layoutReads: a.layoutReads, nodes: a.nodes },
    legacy: b && { ms: Math.round(b.ms * 100) / 100, inserts: b.inserts,
    layoutReads: b.layoutReads, nodes: b.nodes } }));
}

// ---------------- selectSession：假 fetch 桩 ----------------
function installFetch(list, calls) {
  global.__lhSetFetcher(function (url, opts) {
    var u = String(url);
    calls.push(u);
    if (u.indexOf('/api/sessions/') === 0 && u.indexOf('/queue') < 0 &&
        u.indexOf('/dock') < 0 && u.indexOf('/stream') < 0) {
      return Promise.resolve({ ok: true, status: 200, json: function () {
        return Promise.resolve({ 消息: list.slice(), 计划: { active: false }, 模式: '', 权限预设: '', 沙箱模式: '' });
      } });
    }
    // 其余（/queue、/dock、模型表、工具表、标题…）给空壳，别把本用例的时钟耗在别处
    return Promise.resolve({ ok: true, status: 200, json: function () { return Promise.resolve({}); } });
  });
}

async function switchTo(id, list) {
  var rootEl = msgsRoot();
  global.__lhPerfEnable(rootEl, PER_NODE);
  global.__lhPerfReset();
  var t0 = global.__lhNowHr();
  TT.selectSession(id);
  var ready = false;
  while (global.__lhNowHr() - t0 < 30000) {
    var st = TT.state();
    if (st.sessionId === id && st.renderedCount === list.length && rootEl.children.length > 0) { ready = true; break; }
    await sleep(1);
  }
  var t1 = global.__lhNowHr();
  var out = {
    ms: t1 - t0, ready: ready,
    inserts: global.__lhPerf.inserts, layoutReads: global.__lhPerf.layoutReads,
    nodes: global.__lhDomNodes(rootEl), sig: sigOf(rootEl)
  };
  global.__lhPerfDisable();
  return out;
}

const CASES = {};

// 判据 1：renderHistory（不含 system 的 200 条）—— 耗时 ≤ 基线 60%，DOM 不多，内容不缺
CASES.renderHistoryPerf = async function () {
  var list = buildHistory(false);
  window.Messages.setHistoryBatch(true);
  var opt = measure(list);
  window.Messages.setHistoryBatch(false);
  var legacy = measure(list);
  report('renderHistory', opt, legacy);

  // ① 渲染结果必须一致（红线：输出 HTML/可访问文本与优化前相同）
  assert(opt.sig === legacy.sig, '批处理与逐条回放的渲染结果不一致（内容/结构变了）');
  // ② 结构计数：批处理是 1 次插入、1 次贴底；逐条是几百次
  assert(opt.inserts <= 2, '批处理仍有多次活树插入: ' + opt.inserts);
  assert(opt.layoutReads <= 2, '批处理仍多次强制布局: ' + opt.layoutReads);
  assert(legacy.inserts >= 100, '旧路径插入次数异常（基线不成立）: ' + legacy.inserts);
  assert(legacy.layoutReads >= 50, '旧路径强制布局次数异常（基线不成立）: ' + legacy.layoutReads);
  assert(opt.nodes <= legacy.nodes, 'DOM 节点数变多了: ' + opt.nodes + ' > ' + legacy.nodes);
  // ③ 耗时门槛
  assert(opt.ms <= legacy.ms * 0.6, '回放耗时未降到基线的 60%：优化 ' + opt.ms.toFixed(1) +
    'ms / 基线 ' + legacy.ms.toFixed(1) + 'ms');
  // ④ 内容完整性：各角色文本、代码块语言标签与复制按钮都还在
  var html = allHtml(msgsRoot());
  assert(html.indexOf('第 1 条用户消息') >= 0 || html.indexOf('第 2 条用户消息') >= 0, '用户消息文本缺失');
  assert(html.indexOf('这是第 2 条助手回复') >= 0, '助手正文缺失');
  assert(html.indexOf('codeblock-lang') >= 0, '代码块语言标签节点缺失');
  assert(html.indexOf('code-copy') >= 0, '代码块复制按钮缺失');
  assert(html.indexOf('>python<') >= 0 && html.indexOf('>js<') >= 0 && html.indexOf('>sh<') >= 0,
    '代码块语言标签内容不全');
  assert(html.indexOf('工具输出第 0 行') >= 0, '工具结果没有合并进卡片');
  assert(countOccur(html, 'class="codeblock"') >= 3, '代码块数量不对: ' + countOccur(html, 'class="codeblock"'));
};

// 判据 2：切会话（含 system 记录 → app.js 逐条回放路径）从点击到首屏可用
CASES.selectSessionPerf = async function () {
  var list = buildHistory(true);
  var calls = [];
  installFetch(list, calls);
  TT.setStreaming(false);

  window.Messages.setHistoryBatch(true);
  var opt = await switchTo('t0744-opt', list);
  assert(opt.ready, '切会话没有在 30s 内就绪（首屏不可用）');
  var optHtml = allHtml(msgsRoot());
  window.Messages.setHistoryBatch(false);
  var legacy = await switchTo('t0744-legacy', list);
  assert(legacy.ready, '第二段（旧路径）切会话没有就绪');
  report('selectSession', opt, legacy);

  assert(opt.nodes <= legacy.nodes, 'DOM 节点数变多了: ' + opt.nodes + ' > ' + legacy.nodes);
  assert(opt.inserts <= 3, '切会话批处理仍有多次活树插入: ' + opt.inserts);
  assert(legacy.inserts >= 100, '旧路径插入次数异常（基线不成立）: ' + legacy.inserts);
  assert(opt.ms <= legacy.ms * 0.6, '切会话耗时未降到基线的 60%：优化 ' + opt.ms.toFixed(1) +
    'ms / 基线 ' + legacy.ms.toFixed(1) + 'ms');
  // system 回执必须仍然画成 .sys（T-0555 的口径），不能被批处理吞掉
  assert(optHtml.indexOf('[排队中] 第 1 条待办已受理') >= 0, 'system 回执在回放里丢了');
  assert(hasClass(msgsRoot(), 'sys'), 'system 回执没有画成 .sys');
};

// 判据 3（反跑）：把优化关掉，上面两条判据必须立红
CASES.reverseBatchOff = async function () {
  var list = buildHistory(false);
  window.Messages.setHistoryBatch(false);
  var off = measure(list);
  window.Messages.setHistoryBatch(true);
  var on = measure(list);
  report('reverse', on, off);

  assert(off.sig === on.sig, '开关切换改变了渲染结果');
  assert(off.inserts >= 100, '关掉优化后仍是批处理（开关没生效）: inserts=' + off.inserts);
  assert(off.layoutReads >= 50, '关掉优化后仍只贴底一次（开关没生效）: layoutReads=' + off.layoutReads);
  var bound = on.ms / 0.6;
  assert(off.ms > bound, '反跑没变红：关掉优化后耗时 ' + off.ms.toFixed(1) +
    'ms 仍不高过门槛 ' + bound.toFixed(1) + 'ms —— 说明耗时判据测不到优化本身');
};
'''


def _run(tmp_path, name, app_src=None, tag='t0744'):
    rc, out, err = run_case(tmp_path, CASES_JS, name, app_src=app_src, tag=tag)
    # 把实测基准打出来（pytest -s 可见）：数字进 docs/webui-对标dsh.md 的「性能基线」
    for line in out.splitlines():
        if line.startswith('BASELINE'):
            print(line)
    assert rc == 0, 'node 用例 %s 失败：\nSTDOUT:\n%s\nSTDERR:\n%s' % (name, out, err)
    return out


def test_回放耗时降到基线六成且DOM不增(tmp_path):
    out = _run(tmp_path, 'renderHistoryPerf')
    assert 'CASE_OK' in out


def test_切会话首屏可用且system回执不丢(tmp_path):
    out = _run(tmp_path, 'selectSessionPerf')
    assert 'CASE_OK' in out


def test_反跑_关掉批处理则性能判据立红(tmp_path):
    out = _run(tmp_path, 'reverseBatchOff')
    assert 'CASE_OK' in out


def test_反跑_去掉appjs侧批处理则切会话判据立红(tmp_path):
    """把 app.js 里 renderSessionHistory 的批处理摘掉（其余一字不动）→ 切会话用例必须变红。

    变异后先过 `node --check`：保证红的是「性能判据」，不是语法错误导致的假红。
    """
    src = open(APP_JS, 'r', encoding='utf-8').read()
    begin = '    if (Messages.beginBatch) Messages.beginBatch();\n'
    end = '    if (Messages.endBatch) Messages.endBatch();\n'
    assert begin in src and end in src, '反跑锚点失效：renderSessionHistory 的批处理被打回'
    bad = src.replace(begin, '', 1).replace(end, '', 1)
    assert bad != src, '反跑变异没生效'

    bad_file = tmp_path / 'app_bad.js'
    bad_file.write_text(bad, encoding='utf-8')
    chk = subprocess.run(['node', '--check', str(bad_file)], capture_output=True, text=True)
    assert chk.returncode == 0, '反跑变异体语法就不合法（不允许用语法错换红）：' + chk.stderr

    rc, out, err = run_case(tmp_path, CASES_JS, 'selectSessionPerf', app_src=bad, tag='t0744bad')
    assert rc != 0, '反跑没变红：app.js 逐条回放被架空后切会话判据仍通过\n' + out + err
    assert 'CASE_FAIL' in err, '反跑失败信息不符：' + err
    assert ('60%' in err) or ('插入' in err) or ('强制布局' in err), \
        '反跑红的原因不是性能判据（而是别的东西坏了）：' + err


# --------------------------------------------------------------------------- #
# 服务端：GET /api/sessions/<id> 只把会话日志读一遍
# --------------------------------------------------------------------------- #
def _lp(p):
    return str(p).replace('\\', '/')


def _find_repo(env_name, dir_name):
    cands = []
    explicit = os.environ.get(env_name, '')
    if explicit:
        cands.append(explicit)
    cur = ROOT
    for _ in range(5):
        cands.append(os.path.join(cur, '..', dir_name))
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    cands += [
        os.path.join(ROOT, '..', 'duan-light-merge', dir_name),
        os.path.join('G:/dswork/duan-light-merge', dir_name),
        '/home/skywalk/dswork/' + dir_name,
        '/home/workbuddy/' + dir_name,
        '/home/workbuddy/light-merge',
    ]
    for c in cands:
        if c and os.path.isdir(c):
            return os.path.normpath(c)
    return ''


def _env():
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE')}
    lm = _find_repo('LIGHT_MERGE', 'light')
    if lm:
        env['LIGHT_MERGE'] = lm
    lp = _find_repo('LIGHTPLUGIN', 'lightplugin')
    if lp:
        env['LIGHTPLUGIN'] = lp
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def _run_light(src, tmp_path):
    f = tmp_path / 'driver.light'
    f.write_text(src + '\n打印("' + DONE_MARK + '")\n', encoding='utf-8')
    proc = subprocess.run([sys.executable, str(RUNNER), str(f)], capture_output=True,
                          text=True, encoding='utf-8', errors='replace',
                          timeout=TIMEOUT_SEC, cwd=str(tmp_path), env=_env())
    out = proc.stdout or ''
    assert DONE_MARK in out, '驱动没跑完 rc=%d\nSTDOUT:\n%s\nSTDERR:\n%s' % (
        proc.returncode, out[-4000:], (proc.stderr or '')[-4000:])
    kv = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return kv, out


@pytest.mark.timeout(300)
def test_服务端会话详情只读一遍会话日志(tmp_path):
    """打桩计数：一次 GET /api/sessions/<id> 里，会话日志（session.jsonl）只能整盘读 1 次。

    修复前：`取计划状态` → `取会话`（读 1 次）+ `生成会话种子` → `读入会话`（同一文件再读 1 次）
    = 2 次。断言 =1，并附反跑：直接调 `生成会话种子` 不带预载对象时计数必须 +1，
    证明这个计数器数的是真实读盘点，不是摆设。
    """
    root = tempfile.mkdtemp(prefix='t0744_')
    src = r'''
从 web服务器 导入 Web服务端
从 会话存储 导入 会话存储
从 字符串处理 导入 编码
从 JSON 导入 解析JSON, 序列化JSON
从 文件系统 导入 路径连接
从 持久化 导入 写出会话
从 会话 导入 会话
''' + '设 根 为 "%s"\n' % _lp(root) + r'''
设 库 为 新建 会话存储(路径连接(根, "sessions"))
设 服 为 新建 Web服务端()
服.设置会话库(库)
服.根 为 根
# 会话日志根与详情接口同一口径：解析会话目录 回退到 生效工作目录
服.生效工作目录 为 根
设 应 为 服.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{},"体":编码(序列化JSON(["标题":"性能"]))], "")
设 id 为 解析JSON(应["体"])["id"]
# 200 条消息层记录（含长正文），模拟长会话
设 i 为 0
当 i < 200:
  设 忽略写 为 库.追加消息唯一(id, ["角色":"user","内容":"第 " + 转字符串(i) + " 条" + "正文正文正文正文正文正文正文正文", "id":"u-" + 转字符串(i), "状态":"sent"])
  设 i 为 i + 1
# 会话日志（事件层）：同一份会话的另一份盘上记录（按真实形状：step/start + assistant/message）
设 会话对象 为 新建 会话(id, 根, 空, 0)
设 j 为 0
当 j < 200:
  设 忽略起 为 会话对象.记录事件("step/start", ["turn":1, "step":j])
  设 忽略事 为 会话对象.记录事件("assistant/message", ["turn":1, "step":j,
    "用量":["输入":120, "输出":24, "缓存读":0, "缓存写":0],
    "消息":["id":"a-" + 转字符串(j), "role":"assistant", "content":[["type":"text","text":"第 " + 转字符串(j) + " 条回答"]]]])
  设 j 为 j + 1
设 忽略存 为 写出会话(根, 会话对象)
# ---- 第一次详情：修复后只能有 1 次整盘读入 ----
设 基 为 服.会话读盘次数
设 详 为 服.处理会话详情(id)
设 次 为 服.会话读盘次数 - 基
打印("详情状态=" + 转字符串(详["状态"]))
设 体 为 解析JSON(详["体"])
打印("消息数=" + 转字符串(长(体["消息"])))
打印("有统计=" + 转字符串(字典包含键(体, "统计")))
打印("有计划=" + 转字符串(字典包含键(体, "计划")))
# 对外结构判据：键名与**顺序**一字不改（前端按固定顺序解析；合并读盘不许重排）
设 键序 为 ""
遍历 键 之 体:
  设 键序 为 键序 + "/" + 键
打印("键序=" + 键序)
打印("读盘=" + 转字符串(次))
# ---- 反跑：不带预载对象直接生成种子 → 必须再读一次盘（计数器是真的在数读盘）----
设 基2 为 服.会话读盘次数
设 种 为 服.生成会话种子(id, 根)
设 次2 为 服.会话读盘次数 - 基2
打印("反跑读盘=" + 转字符串(次2))
打印("反跑有种子=" + 转字符串(种 != 空))
'''
    kv, out = _run_light(src, tmp_path)
    assert kv.get('详情状态') == '200', '详情接口状态异常：' + out
    assert kv.get('消息数') == '200', '详情消息数不对：' + kv.get('消息数')
    assert kv.get('有统计') in ('真', 'True', 'true'), '非活跃会话没有统计种子（T-0583 口径回退）'
    assert kv.get('有计划') in ('真', 'True', 'true'), '详情缺 计划 字段（对外结构变了）'
    assert kv.get('键序') == '/id/模型/工作目录/模式/权限预设/沙箱模式/计划/消息/统计', \
        '详情 JSON 的键名/顺序变了（前端按固定顺序解析）：' + str(kv.get('键序'))
    assert kv.get('读盘') == '1', ('单会话详情接口把会话日志读了 %s 次（应为 1 次）'
                                  % kv.get('读盘'))
    assert kv.get('反跑读盘') == '1', '反跑失败：不带预载对象的 生成会话种子 没有读盘计数（计数器失真）'
    assert kv.get('反跑有种子') in ('真', 'True', 'true'), '反跑失败：生成会话种子 没折出统计'
