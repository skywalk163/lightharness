# -*- coding: utf-8 -*-
"""T-1155：插入 prompt 后误报「疑似卡住：xxs 无活动」——补齐流式/等待期心跳并统一停滞阈值。

判据：
  1) 流式持续输出超过阈值（LH_QUEUE_STALL_SEC 压到 2s）→ /queue 心跳年龄保持很小、
     执行项状态不是 无响应、顶层 停滞=false 且下发同源 停滞阈值秒；前端不出现「疑似卡住」。
  2) 真无任何流帧/工具活动超阈值 → /queue 执行项状态 无响应、停滞=true；前端仍显示
     「疑似卡住：Xs 无活动」并保留「停止本轮」入口；POST /api/task/stop 可释放。
  3) 插入成功立即刷新执行项心跳（/dock/插入 后 /queue 不再延续旧的无活动状态），
     且不改变「插入不顶掉原 prompt / 一次一条 / 不滞留转移中」既有语义。
  4) 前后端统一口径：前端不再独立 45s 硬编码，默认 120s 与服务端同源（可随 /queue 下发覆盖）。
  5) 反跑：删掉心跳更新或把默认阈值改回 45s，对应用例必红。
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import urllib.parse

import pytest

from tests.webui_harness import run_case

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
SERVER_SCRIPT = os.path.join(ROOT, 'examples', '运行Web服务器.light')
APP_JS = os.path.join(ROOT, 'webui', 'app.js')
PROXY_LIGHT = os.path.join(ROOT, 'src', '代理.light')
WEB_LIGHT = os.path.join(ROOT, 'src', 'web服务器.light')
TOKEN = 't1155-token'
BOOT_TIMEOUT = 180


# ---------------------------------------------------------------------
# 静态契约（可被反跑用例复用来判红）
# ---------------------------------------------------------------------
def _static_contract(proxy, web, app):
    if '属性 上次活动心跳时刻 等于 0.0' not in proxy:
        return False, '代理.light 缺流式心跳节流槽'
    if '段落 记活动心跳(' not in proxy:
        return False, '代理.light 缺 记活动心跳 方法'
    for token in ('如果 现在 - 己.上次活动心跳时刻 >= 1.0',
                  '设 忽略活动心 为 己.记活动心跳("", 0)',
                  '设 忽略请求心 为 己.记活动心跳("", 步骤)',
                  '设 忽略收件心 为 己.记活动心跳("", 0)'):
        if token not in proxy:
            return False, '代理.light 缺 T-1155 心跳点: ' + token
    for token in ('设 流活动节流 为 [0.0]',
                  '段落 记流式活动():',
                  '      记流式活动()',
                  '字典设置(结果, "停滞阈值秒", 停滞阈值)',
                  '字典设置(执行视图, "停滞阈值秒", 停滞阈值)',
                  '设 忽略转移心 为 队记心跳(闸门, 键, "", 0, "")',
                  '段落 后台空块(块):',
                  '字典设置(选项, "增量回调", 后台空块)'):
        if token not in web:
            return False, 'web服务器.light 缺 T-1155 要素: ' + token
    if 'QUEUE_STALL_SEC = 45' in app or '心跳秒 >= QUEUE_STALL_SEC' in app:
        return False, 'app.js 仍在用独立 45s 停滞硬编码'
    for token in ('QUEUE_STALL_DEFAULT_SEC = 120',
                  'snap["停滞阈值秒"]',
                  '执行["停滞"] === true',
                  'snap["停滞"] === true',
                  'String(执行["状态"] || "") === "无响应"'):
        if token not in app:
            return False, 'app.js 缺同源停滞口径: ' + token
    return True, ''


def test_静态契约_心跳点与统一阈值():
    ok, why = _static_contract(open(PROXY_LIGHT, encoding='utf-8').read(),
                               open(WEB_LIGHT, encoding='utf-8').read(),
                               open(APP_JS, encoding='utf-8').read())
    assert ok, why


# ---------------------------------------------------------------------
# 前端行为（真 app.js + DOM 桩）
# ---------------------------------------------------------------------
_CASES_JS = r'''
function jsonResp(o) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(o) });
}
function barText() {
  // 桩 getElementById 返回彼此独立的节点（无父子关系），逐元素读文本并递归 dock-list
  let s = '';
  for (const id of ['queue-bar', 'queue-bar-run-text', 'queue-bar-head']) {
    const el = document.getElementById(id);
    if (el) s += ' ' + String(el.textContent || '');
  }
  (function walk(el) {
    s += ' ' + String(el.textContent || '');
    for (const c of (el.children || [])) walk(c);
  })(document.getElementById('dock-list'));
  return s;
}
function snapBusy(age, extra) {
  const o = {
    '深度': 0, '消息数': 2, '忙': true, '占用秒': 42, '上限': 8, '超时秒': 600,
    '执行': { '编号': 1, '文本': '流式输出中', '开始时刻': 0, '心跳时刻': 0,
      '心跳年龄秒': age, '阶段': '步骤', '步号': 3, '工具': '', '状态': '执行中' },
    '待办': []
  };
  if (extra) for (const k of Object.keys(extra)) o[k] = extra[k];
  return o;
}

let queueSnap = snapBusy(0);
let dockView = { '会话': 's-hb', '忙': true, '项': [] };
let insertResp = { ok: true, '生效': true, '编号': 1, '方式': '收件箱', '目标': 'next-step', '状态': '完成' };
const calls = { insert: [], queueGet: 0 };

function install() {
  calls.insert.length = 0; calls.queueGet = 0;
  global.__lhSetFetcher(function (url, o) {
    const u = String(url);
    if (u.indexOf('/dock/') >= 0) {
      const op = decodeURIComponent(u.split('/dock/')[1].split('?')[0]);
      calls.insert.push({ op: op, body: o && o.body ? JSON.parse(o.body) : {} });
      return jsonResp(insertResp);
    }
    if (u.indexOf('/dock') >= 0) return jsonResp(dockView);
    if (u.indexOf('/queue') >= 0) { calls.queueGet += 1; return jsonResp(queueSnap); }
    if (u.indexOf('/api/task/tools') >= 0) return jsonResp({ ok: true, '工具': [] });
    if (u.indexOf('/api/sessions/') >= 0) return jsonResp({ '消息': [] });
    return jsonResp({ ok: true });
  });
}

const CASES = {
  // 1) 统一阈值：50s（旧 45s 会误报）不判停滞；阈值下发 2s 时 3s 就判；
  //    默认 120s；服务端已派生 无响应/停滞=true 时也判并露出停止入口
  async thresholdUnified() {
    install();
    T.selectSession('s-hb');
    await sleep(40);

    T.renderQueueBar(snapBusy(50));
    let bt = barText();
    if (bt.indexOf('疑似卡住') >= 0) throw new Error('50s 在默认 120s 阈值下不应误报疑似卡住: ' + bt);
    if (bt.indexOf('运行中') < 0 || bt.indexOf('最近活动 50s 前') < 0) {
      throw new Error('正常流式应显示 运行中 / 最近活动: ' + bt);
    }
    if (document.getElementById('queue-bar-stop').hidden !== true) {
      throw new Error('未超阈值不该露出停止本轮');
    }

    // 阈值随 /queue 同源下发：压到 2s → 3s 必须判停滞（不能写死 120/45）
    T.renderQueueBar(snapBusy(3, { '停滞阈值秒': 2 }));
    bt = barText();
    if (bt.indexOf('疑似卡住：3s 无活动') < 0) throw new Error('同源阈值 2s 时 3s 应判停滞: ' + bt);
    if (document.getElementById('queue-bar-stop').hidden !== false) {
      throw new Error('超同源阈值应露出停止本轮');
    }

    // 默认阈值 120s：121s 判停滞
    T.renderQueueBar(snapBusy(121));
    bt = barText();
    if (bt.indexOf('疑似卡住：121s 无活动') < 0) throw new Error('默认 120s 阈值下 121s 应判停滞: ' + bt);

    // 服务端直接派生 状态=无响应 / 停滞=true：前端照单显示
    const s2 = snapBusy(1, { '停滞': true });
    s2['执行']['状态'] = '无响应';
    T.renderQueueBar(s2);
    bt = barText();
    if (bt.indexOf('疑似卡住：1s 无活动') < 0) throw new Error('服务端判定无响应时前端应显示疑似卡住: ' + bt);
    if (document.getElementById('queue-bar-stop').hidden !== false) {
      throw new Error('服务端判定无响应时应保留停止本轮入口');
    }
    T.stopQueuedPoll();
  },

  // 2) 插入成功后立即刷新 queue 与 dock：旧「无响应/无活动」快照被新心跳快照替换，
  //    活动条不再出现「疑似卡住」，恢复正常「运行中 / 最近活动 0s 前」；一次只发一个插入请求
  async insertRefreshClearsStall() {
    install();
    const stale = snapBusy(130, { '停滞': true, '停滞阈值秒': 120 });
    stale['执行']['状态'] = '无响应';
    queueSnap = stale;
    dockView = { '会话': 's-hb2', '忙': true, '项': [
      { '编号': 1, '文本': '要插入的 prompt', '目标': 'next-turn', '目标文案': '下一轮',
        '状态': '排队中', '状态文案': '等待中', '已等秒': 5, '理由': '', '可转移': true }
    ] };
    T.selectSession('s-hb2');
    await sleep(50);
    T.renderQueueBar(queueSnap);
    T.renderDock(dockView);
    await sleep(20);
    if (barText().indexOf('疑似卡住') < 0) throw new Error('前置：旧快照应显示疑似卡住: ' + barText());

    // 服务端插入成功时同时刷新心跳：插入后下一次 /queue 回到新鲜 0s、执行中
    queueSnap = snapBusy(0, { '停滞': false, '停滞阈值秒': 120 });
    dockView = { '会话': 's-hb2', '忙': true, '项': [
      { '编号': 1, '文本': '要插入的 prompt', '目标': 'next-step', '目标文案': '下一步',
        '状态': '完成', '状态文案': '已执行', '已等秒': 6, '理由': '', '可转移': false }
    ] };
    const insertBtn = document.getElementById('dock-list').children[0].querySelector('.dock-insert');
    if (!insertBtn) throw new Error('前置：缺插入按钮');
    const beforeQ = calls.queueGet;
    insertBtn.click();
    await sleep(120);
    if (calls.insert.length !== 1 || calls.insert[0].op !== '插入') {
      throw new Error('插入必须只发一个 /dock/插入 请求: ' + JSON.stringify(calls.insert));
    }
    if (Number(calls.insert[0].body['编号']) !== 1) throw new Error('插入请求编号不对');
    if (calls.queueGet < beforeQ + 1) throw new Error('插入成功后必须立即刷新 /queue');
    const bt = barText();
    if (bt.indexOf('疑似卡住') >= 0) {
      throw new Error('插入成功后不应继续显示疑似卡住（旧无活动状态未刷新）: ' + bt);
    }
    if (bt.indexOf('运行中') < 0 || bt.indexOf('最近活动 0s 前') < 0) {
      throw new Error('插入成功后活动条应显示 运行中 / 最近活动 0s 前: ' + bt);
    }
    if (document.getElementById('queue-bar-stop').hidden !== true) {
      throw new Error('插入刷新后未停滞，停止本轮应隐藏');
    }
    if (document.getElementById('dock-list').children.length !== 0) {
      throw new Error('插入成功项应离开等待区（不滞留转移中）');
    }
    T.stopQueuedPoll();
  }
};
'''


def _run_node(tmp_path, case, app_src=None, tag='t1155'):
    return run_case(tmp_path, _CASES_JS, case, app_src=app_src, tag=tag, timeout=90)


def test_前端_统一阈值与真停滞仍可停止(tmp_path):
    rc, out, err = _run_node(tmp_path, 'thresholdUnified')
    assert rc == 0, ('前端统一阈值用例失败', out[-1800:], err[-1800:])


def test_前端_插入成功后不再误报卡住(tmp_path):
    rc, out, err = _run_node(tmp_path, 'insertRefreshClearsStall')
    assert rc == 0, ('前端插入后刷新用例失败', out[-1800:], err[-1800:])


# ---------------------------------------------------------------------
# 代理层：流式有效帧节流刷新心跳（真 light 驱动，假 4 参流式客户端）
# ---------------------------------------------------------------------
_STREAM_HB = r'''
从 代理 导入 代理循环
从 任务控制 导入 开运行, 设心跳回调, 关运行
从 会话 导入 新建会话
从 工具 导入 工具注册表
从 流 导入 造块开始, 造文本增量, 造块结束, 造结束, 造停止原因

设 全局心跳次数 为 0
段落 心(阶段, 步号, 工名):
  全局 全局心跳次数
  设 全局心跳次数 为 全局心跳次数 + 1
  返回 真

段落 空回(块):
  返回 真

类 假流客户端:
  属性 模型名 等于 "mock"
  属性 首帧前 等于 -1
  属性 首帧后 等于 -1
  属性 二帧后 等于 -1
  段落 对话响应(消息表, 选项表, 工具表, 增量回调 = 空):
    设 块1 为 造文本增量(0, "甲")
    设 块2 为 造文本增量(0, "乙")
    如果 增量回调 != 空:
      设 己.首帧前 为 全局心跳次数
      设 忽略1 为 增量回调(块1)
      设 己.首帧后 为 全局心跳次数
      设 忽略2 为 增量回调(块2)
      设 己.二帧后 为 全局心跳次数
    返回 [造块开始(0, "text"), 块1, 块2,
      造块结束(0, ["type": "text", "text": "甲乙"]), 造结束(造停止原因())]

段落 主:
  设 忽开 为 开运行("t1155流", 空, "流式")
  设 忽心 为 设心跳回调("t1155流", 心)
  设 会话对象 为 新建会话("t1155流", 当前目录())
  设 客户端 为 新建 假流客户端()
  设 代理对象 为 新建 代理循环(会话对象, 客户端, 新建 工具注册表(),
    ["最大步数": 1, "增量回调": 空回])
  设 结果 为 代理对象.驱动("你好")
  打印("种类=" + 转字符串(结果["种类"]))
  打印("请求前心跳=" + 转字符串(全局心跳次数 - 0))
  打印("首帧前=" + 转字符串(客户端.首帧前))
  打印("首帧后=" + 转字符串(客户端.首帧后))
  打印("二帧后=" + 转字符串(客户端.二帧后))
  设 忽略关 为 关运行("t1155流")
主()
'''


def test_代理_流式帧节流刷新心跳(tmp_path):
    src = pathlib.Path(tmp_path) / 'stream_hb.light'
    src.write_text(_STREAM_HB, encoding='utf-8')
    p = subprocess.run([sys.executable, RUNNER, str(src)], cwd=ROOT,
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=180)
    assert p.returncode == 0, 'light 驱动失败\n%s\n%s' % (p.stdout[-2500:], p.stderr[-2500:])
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    assert kv.get('种类') == 'completed', p.stdout
    before = int(kv.get('首帧前', -1))
    after1 = int(kv.get('首帧后', -1))
    after2 = int(kv.get('二帧后', -1))
    assert before >= 1, '模型请求开始应刷新一次活动心跳: %s' % p.stdout
    assert after1 == before + 1, '流式首帧必须刷新心跳: %s' % p.stdout
    assert after2 == after1, '1s 内第二帧应被节流（不每 delta 写锁）: %s' % p.stdout


# ---------------------------------------------------------------------
# 真服务 E2E：mock LLM 流式持续输出 / 真无活动 / 插入刷新心跳
# ---------------------------------------------------------------------
_MOCK = r'''
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def 帧(内容=None, 结束=None, 角色=None):
    d = {}
    if 角色:
        d["role"] = 角色
    if 内容 is not None:
        d["content"] = 内容
    return {"choices": [{"index": 0, "delta": d, "finish_reason": 结束}]}


def 拼帧(c):
    return ("data: " + json.dumps(c, ensure_ascii=False) + "\n\n").encode("utf-8")


class 处理器(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        user = ""
        for m in reversed(body.get("messages") or []):
            if m.get("role") == "user":
                c = m.get("content")
                user = c if isinstance(c, str) else "".join(
                    b.get("text", "") for b in c if isinstance(b, dict))
                break

        if "HANG1155" in user:
            time.sleep(120)
            return

        if "STREAM1155" in user:
            # 先发角色帧，再每 0.45s 发一段正文，总计约 4.5s（> 2s 停滞阈值），
            # 持续有真实模型帧 → 心跳必须一直被刷新，绝不能报无响应。
            首 = 拼帧(帧("", None, "assistant"))
            段表 = [拼帧(帧("段%d " % i)) for i in range(1, 11)]
            尾 = 拼帧(帧(None, "stop")) + b"data: [DONE]\n\n"
            raw = 首 + b"".join(段表) + 尾
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            try:
                self.wfile.write(首)
                self.wfile.flush()
                for 段 in 段表:
                    time.sleep(0.45)
                    self.wfile.write(段)
                    self.wfile.flush()
                self.wfile.write(尾)
                self.wfile.flush()
            except Exception:
                pass
            return

        time.sleep(0.1)
        raw = (拼帧(帧("", None, "assistant")) + 拼帧(帧("正常输出")) +
               拼帧(帧(None, "stop")) + b"data: [DONE]\n\n")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
        self.wfile.flush()


服务 = ThreadingHTTPServer(("127.0.0.1", 0), 处理器)
print(服务.server_address[1], flush=True)
服务.serve_forever()
'''


def _env(extra=None):
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE',
                        'HARNESS_WEB_TOKEN', 'HARNESS_ENDPOINT', 'HARNESS_API_KEY',
                        'HARNESS_MODEL', 'HARNESS_MODEL_CONTEXT_WINDOW',
                        'HARNESS_MAX_STEPS', 'HARNESS_QUEUE_TIMEOUT')}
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


class _Mock:
    def __init__(self, work):
        self.script = work / 'mockllm1155.py'
        self.script.write_text(_MOCK, encoding='utf-8')
        self.proc = subprocess.Popen([sys.executable, '-u', str(self.script)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding='utf-8', cwd=str(work))
        line = self.proc.stdout.readline()
        if not line or not line.strip().isdigit():
            raise RuntimeError('mock 起不来：' + (self.proc.stderr.read() or '')[-500:])
        self.port = int(line.strip())

    @property
    def endpoint(self):
        return 'http://127.0.0.1:%d/chat/completions' % self.port

    def stop(self):
        try:
            self.proc.kill()
            self.proc.wait(timeout=10)
        except Exception:
            pass


class _Server:
    def __init__(self, work, llm):
        self.port_file = work / 'port1155.txt'
        self.log_path = work / 'server1155.log'
        env = _env({
            'HARNESS_WEB_TOKEN': TOKEN, 'HARNESS_WEB_NO_OPEN': '1',
            'HARNESS_PORT_FILE': str(self.port_file), 'HARNESS_HOME': str(work),
            'HARNESS_WEB_LIFETIME': '900', 'HARNESS_WEB_MOCK': '0',
            'HARNESS_ENDPOINT': llm.endpoint, 'HARNESS_API_KEY': 'mock-key',
            'HARNESS_MODEL': 'mock',
            'LH_QUEUE_STALL_SEC': '2',
        })
        self._log = open(self.log_path, 'w', encoding='utf-8')
        self.proc = subprocess.Popen([sys.executable, RUNNER, SERVER_SCRIPT],
                                     stdout=self._log, stderr=subprocess.STDOUT,
                                     text=True, encoding='utf-8', cwd=str(work), env=env)
        self.port = self._port()

    def _port(self):
        end = time.time() + BOOT_TIMEOUT
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError('服务启动失败：' + self.log())
            if self.port_file.exists():
                s = self.port_file.read_text(encoding='utf-8').strip()
                if s.isdigit():
                    return int(s)
            time.sleep(0.2)
        raise RuntimeError('服务启动超时：' + self.log())

    def log(self):
        try:
            self._log.flush()
            return self.log_path.read_text(encoding='utf-8', errors='replace')[-3000:]
        except Exception:
            return ''

    def req(self, method, path, body=None, timeout=15):
        url = 'http://127.0.0.1:%d%s' % (self.port, path)
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
        r = urllib.request.Request(url, data=data, method=method)
        r.add_header('X-Auth-Token', TOKEN)
        if data is not None:
            r.add_header('Content-Type', 'application/json; charset=utf-8')
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                return resp.status, resp.read().decode('utf-8', errors='replace')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8', errors='replace')

    def queue(self, sid):
        st, body = self.req('GET', '/api/sessions/%s/queue' % sid)
        assert st == 200, (st, body[:400])
        return json.loads(body)

    def dock(self, sid):
        st, body = self.req('GET', '/api/sessions/%s/dock' % sid)
        assert st == 200, (st, body[:400])
        return json.loads(body)

    def stop(self):
        try:
            self.proc.kill()
            self.proc.wait(timeout=15)
        except Exception:
            pass
        try:
            self._log.close()
        except Exception:
            pass


def _wait_until(fn, timeout=15, step=0.15):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = fn()
            if last:
                return last
        except Exception:
            last = None
        time.sleep(step)
    return last


def _stream_in_thread(srv, sid, text):
    err = {}

    def worker():
        try:
            srv.req('POST', '/v1/chat/completions',
                    {'messages': [{'role': 'user', 'content': text}],
                     'stream': True, 'session_id': sid}, timeout=60)
        except Exception as e:
            err['e'] = str(e)

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    return t, err


@pytest.fixture(scope='module')
def srv():
    work = pathlib.Path(tempfile.mkdtemp(prefix='t1155_'))
    llm = _Mock(work)
    server = None
    try:
        server = _Server(work, llm)
        yield server
    finally:
        if server:
            server.stop()
        llm.stop()
        shutil.rmtree(work, ignore_errors=True)


def test_E2E_流式持续输出超过阈值不误报(srv):
    sid = 't1155-stream'
    _stream_in_thread(srv, sid, 'STREAM1155 长流式输出')
    ok = _wait_until(lambda: (srv.queue(sid).get('执行') or {}).get('状态') == '执行中', timeout=10)
    assert ok, '流式轮次应先进入 执行中：%s' % srv.queue(sid)
    # 越过 2s 阈值再观察：仍在持续出帧 → 心跳年龄必须保持很小，状态不能变无响应
    time.sleep(2.6)
    q = srv.queue(sid)
    exe = q.get('执行') or {}
    assert q.get('停滞阈值秒') == 2, '/queue 必须下发同源 停滞阈值秒：%r' % q
    assert exe.get('状态') == '执行中', '持续流式输出时不得派生 无响应：%r' % exe
    assert exe.get('停滞') is False and q.get('停滞') is False, '持续有流帧不得判停滞：%r' % q
    age = float(exe.get('心跳年龄秒') or 99)
    assert age < 1.6, '流式有效帧必须节流刷新心跳（年龄应远小于阈值）：%r' % exe
    assert exe.get('心跳阈值秒', exe.get('停滞阈值秒')) == 2, '执行视图也应带同源阈值：%r' % exe


def test_E2E_真无活动超阈值仍判无响应且可停止(srv):
    sid = 't1155-hang'
    _stream_in_thread(srv, sid, 'HANG1155 永不返回')
    assert _wait_until(lambda: srv.queue(sid).get('忙') is True, timeout=8), '应进入忙'
    q = _wait_until(lambda: (lambda x: x if ((x.get('执行') or {}).get('状态') == '无响应') else None)(srv.queue(sid)),
                    timeout=10)
    assert q, '真无任何流帧/工具活动超阈值后应派生 无响应：%s' % srv.queue(sid)
    exe = q.get('执行') or {}
    assert exe.get('状态') == '无响应' and q.get('停滞') is True, '无活动超阈值必须判停滞：%r' % q
    assert q.get('停滞阈值秒') == 2, '/queue 阈值应与服务端一致：%r' % q
    st, body = srv.req('POST', '/api/task/stop', {'session_id': sid})
    assert st == 200 and json.loads(body).get('ok') is True, (st, body[:300])
    done = _wait_until(lambda: (lambda x: x if x.get('忙') is False and int(x.get('深度') or 0) == 0 else None)(srv.queue(sid)),
                       timeout=10)
    assert done, '真停滞时仍应能通过停止本轮释放占用：%s' % srv.queue(sid)


def test_E2E_插入成功立即刷新心跳不延续无活动(srv):
    sid = 't1155-insert'
    _stream_in_thread(srv, sid, 'HANG1155 插入前长等待')
    assert _wait_until(lambda: srv.queue(sid).get('忙') is True, timeout=8), '首轮应进入忙'
    # 运行中送一条 → 202 排队（next-turn），供插入操作取用
    st, body = srv.req('POST', '/v1/chat/completions',
                       {'messages': [{'role': 'user', 'content': '排队待插入 prompt'}],
                        'stream': True, 'session_id': sid})
    assert st == 202, '运行中第二条应 202 入队：%s %s' % (st, body[:300])
    # 等首轮进入无响应（HANG 无流帧，超过 2s 阈值）
    q = _wait_until(lambda: (lambda x: x if ((x.get('执行') or {}).get('状态') == '无响应') else None)(srv.queue(sid)),
                    timeout=10)
    assert q, '前置：应先进入无响应：%s' % srv.queue(sid)
    dock = srv.dock(sid)
    item = [x for x in (dock.get('项') or []) if x.get('可转移') is True]
    assert item, '前置：等待区应有可插入项：%r' % dock
    编号 = int(item[0]['编号'])
    st, body = srv.req('POST', '/api/sessions/%s/dock/%s' % (sid, urllib.parse.quote('插入')), {'编号': 编号})
    j = json.loads(body)
    assert st == 200 and j.get('ok') is True, '插入应成功：%s %s' % (st, body[:400])
    assert j.get('生效') is True and j.get('目标') == 'next-step', j
    # 插入成功即刷新执行项心跳：立刻读 /queue，不应再沿用旧的「无活动」
    q2 = srv.queue(sid)
    exe = q2.get('执行') or {}
    assert q2.get('停滞') is False, '插入成功后不应仍判停滞：%r' % q2
    assert exe.get('状态') == '执行中', '插入刷新心跳后状态应回到 执行中：%r' % exe
    assert float(exe.get('心跳年龄秒') or 99) < 1.2, '插入成功必须刷新心跳时刻：%r' % exe
    # 不滞留转移中：服务端收件箱/插入列表已受理，/dock 不再留转移中项
    dock2 = srv.dock(sid)
    assert all(x.get('状态') != '转移中' for x in (dock2.get('项') or [])), \
        '插入后不得滞留转移中：%r' % dock2
    # 清理：停止 HANG 轮次
    st, body = srv.req('POST', '/api/task/stop', {'session_id': sid})
    assert st == 200, (st, body[:200])
    _wait_until(lambda: srv.queue(sid).get('忙') is False, timeout=10)


# ---------------------------------------------------------------------
# 反跑：删掉心跳更新 / 把默认阈值改回 45s，对应用例必红
# ---------------------------------------------------------------------
def test_反跑_删流式心跳更新_契约立红():
    proxy = open(PROXY_LIGHT, encoding='utf-8').read()
    web = open(WEB_LIGHT, encoding='utf-8').read()
    app = open(APP_JS, encoding='utf-8').read()
    anchor = '设 忽略活动心 为 己.记活动心跳("", 0)'
    assert anchor in proxy, '反跑锚点丢失：代理流式心跳更新'
    mutated = proxy.replace(anchor, '', 1)
    ok, why = _static_contract(mutated, web, app)
    assert not ok and '记活动心跳' in why, '反跑失败：删掉流式心跳更新后契约仍通过'


def test_反跑_删收块心跳_契约立红():
    proxy = open(PROXY_LIGHT, encoding='utf-8').read()
    web = open(WEB_LIGHT, encoding='utf-8').read()
    app = open(APP_JS, encoding='utf-8').read()
    anchor = '      记流式活动()'
    assert anchor in web, '反跑锚点丢失：收块心跳调用'
    mutated = web.replace(anchor, '      空', 1)
    ok, why = _static_contract(proxy, mutated, app)
    assert not ok and 'T-1155' in why or (not ok and '记流式活动' in why), \
        '反跑失败：删掉收块心跳后契约仍通过'


def test_反跑_阈值改回45秒_前端用例必红(tmp_path):
    src = open(APP_JS, encoding='utf-8').read()
    anchor = 'var QUEUE_STALL_DEFAULT_SEC = 120;'
    assert anchor in src, '反跑锚点丢失：默认阈值'
    mutated = src.replace(anchor, 'var QUEUE_STALL_DEFAULT_SEC = 45;', 1)
    rc, out, err = _run_node(tmp_path, 'thresholdUnified', app_src=mutated)
    assert rc != 0, '反跑失败：默认阈值改回 45s 后前端用例仍通过\n' + out[-1200:] + err[-1200:]
