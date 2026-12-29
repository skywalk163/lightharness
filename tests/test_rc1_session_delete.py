# -*- coding: utf-8 -*-
"""T-1368 判据：会话永久删除（级联子代理/侧对话后裔 + 中断可续 + 索引/队列/搜索缓存清理）。

覆盖：
  1) 级联：父 → 子 → 孙（JSONL 头 parentSession）+ 无关会话；删父后父/子/孙文件与索引全消失，无关保留；
     返回 删除集合 3 成员、失败==[]、旧键 删除==父id。
  2) 顺序：收集删除集合 顺序 = 孙、子、父（后裔优先、主最后）。
  3) 中断可续：手写合法 待删除.json 后重启构造 → 剩余成员被清、标记消失；再删返回不存在。
  4) 失败不谎报：注入删除回调对子抛出 → 失败非空、标记保留、其余成员已删；移除故障后重启收尾成功。
  5) 标记损坏：非法 JSON → 构造不抛异常、其他会话可列出、标记被清理、记录可读错误。
  6) 旧行为：不存在返回 错误；单会话删除 删除集合==[自身]。
  7) 端到端 HTTP：起服务，DELETE /api/sessions/<父> 后 GET /api/sessions 不含父/子。
"""
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 110

_POLLUTING_ENV = (
    'HARNESS_TOKEN', 'HARNESS_WEB_TOKEN', 'HARNESS_BIND',
    'HARNESS_WEB_PORT', 'HARNESS_PORT', 'HARNESS_WEB_MOCK',
)


def _find_repo(env_name, dir_name):
    cands = []
    explicit = os.environ.get(env_name, '')
    if explicit:
        cands.append(explicit)
    here = ROOT
    for _ in range(6):
        here = os.path.dirname(here)
        if not here or here == os.path.dirname(here):
            break
        cands.append(os.path.join(here, dir_name))
        cands.append(os.path.join(here, 'duan-light-merge', dir_name))
    cands.append('/home/skywalk/dswork/' + dir_name)
    for c in cands:
        if c and os.path.isdir(c):
            return os.path.normpath(c)
    return ''


def _env(tmp_path, extra=None):
    env = {k: v for k, v in os.environ.items() if k not in _POLLUTING_ENV}
    for key, repo in (('LIGHTPLUGIN', 'lightplugin'), ('LIGHT_MERGE', 'light-merge')):
        found = _find_repo(key, repo)
        if found:
            env[key] = found
        else:
            env.pop(key, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    env.setdefault('HARNESS_HOME', str(tmp_path / 'home'))
    env.setdefault('HARNESS_LIGHT_CACHE_DIR', os.path.join('/tmp', 'lh-light-cache-ci-v1'))
    os.makedirs(env['HARNESS_HOME'], exist_ok=True)
    os.makedirs(env['HARNESS_LIGHT_CACHE_DIR'], exist_ok=True)
    env.update(extra or {})
    return env


def _run(tmp_path, src, env_extra=None, timeout=TIMEOUT_SEC, name='driver.light'):
    f = tmp_path / name
    f.write_text(src, encoding='utf-8')
    p = subprocess.run(
        [sys.executable, RUNNER, str(f)],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=timeout, cwd=str(tmp_path), env=_env(tmp_path, env_extra),
    )
    kv = {}
    for line in p.stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return p.returncode, p.stdout + p.stderr, kv


def _ok(tmp_path, src, env_extra=None, name='driver.light'):
    code, out, kv = _run(tmp_path, src, env_extra, name=name)
    assert code == 0, 'driver 失败(exit %s):\n%s' % (code, out[-4000:])
    return kv


def _json_kv(kv, key):
    assert key in kv, '缺输出键 %s：%r' % (key, list(kv.keys()))
    return json.loads(kv[key])


# --------------------------------------------------------------------------- #
# 1 + 2. 级联集合与叶子优先顺序
# --------------------------------------------------------------------------- #
def test_级联删除与叶子优先顺序(tmp_path):
    root = str(tmp_path / 'root1')
    src = '''
从 会话存储 导入 会话存储
从 JSON 导入 序列化JSON
从 文件系统 导入 写入文件, 文件存在
设 库 为 新建 会话存储("__ROOT__")
设 父 为 库.新建会话("父")
设 子 为 库.新建会话("子")
设 孙 为 库.新建会话("孙")
设 无 为 库.新建会话("无关")
设 父id 为 父["id"]
设 子id 为 子["id"]
设 孙id 为 孙["id"]
设 无id 为 无["id"]
写入文件(库.取会话文件(子id), 序列化JSON(["type": "session", "id": 子id, "parentSession": 父id, "origin": "subagent"]) + "\\n")
写入文件(库.取会话文件(孙id), 序列化JSON(["type": "session", "id": 孙id, "parentSession": 子id, "origin": "subagent"]) + "\\n")
设 集 为 库.收集删除集合(父id)
打印 "成员=" + 序列化JSON(集["成员"])
打印 "集错空=" + 转字符串(集["错误"] == "")
打印 "期望顺序=" + 转字符串(集["成员"][0] == 孙id 且 集["成员"][1] == 子id 且 集["成员"][2] == 父id)
设 结果 为 库.删除会话(父id)
打印 "结果=" + 序列化JSON(结果)
打印 "父文件无=" + 转字符串(文件存在(库.取会话文件(父id)) == 假)
打印 "子文件无=" + 转字符串(文件存在(库.取会话文件(子id)) == 假)
打印 "孙文件无=" + 转字符串(文件存在(库.取会话文件(孙id)) == 假)
打印 "无关文件在=" + 转字符串(文件存在(库.取会话文件(无id)) == 真)
打印 "标记无=" + 转字符串(文件存在(库.待删除标记路径()) == 假)
设 表 为 库.列表会话()
打印 "剩余数=" + 转字符串(长度(表))
打印 "剩余是无关=" + 转字符串(长度(表) == 1 且 表[0]["id"] == 无id)
打印 "父id=" + 父id
'''.replace('__ROOT__', root)
    kv = _ok(tmp_path, src)
    res = _json_kv(kv, '结果')
    assert kv['集错空'] == 'True', kv
    assert kv['期望顺序'] == 'True', ('叶子优先顺序应为 孙、子、父', kv.get('成员'))
    members = _json_kv(kv, '成员')
    assert len(members) == 3 and members[2] == kv['父id'], kv
    assert res['删除'] == kv['父id'], '旧键 删除 必须保留'
    assert res['删除集合'] == members, res
    assert res['失败'] == [], res
    assert res['已删数'] == 3, res
    for k in ('父文件无', '子文件无', '孙文件无', '无关文件在', '标记无', '剩余是无关'):
        assert kv[k] == 'True', (k, kv)
    assert kv['剩余数'] == '1', kv


# --------------------------------------------------------------------------- #
# 3. 中断可续（手写持久标记 → 重启收尾）
# --------------------------------------------------------------------------- #
def test_中断可续恢复(tmp_path):
    root = str(tmp_path / 'root3')
    src = '''
从 会话存储 导入 会话存储
from JSON import 序列化JSON
从 JSON 导入 序列化JSON
从 文件系统 导入 写入文件, 文件存在
设 库 为 新建 会话存储("__ROOT__")
设 父 为 库.新建会话("父")
设 子 为 库.新建会话("子")
设 父id 为 父["id"]
设 子id 为 子["id"]
写入文件(库.取会话文件(子id), 序列化JSON(["type": "session", "id": 子id, "parentSession": 父id, "origin": "subagent"]) + "\\n")
设 标记 为 ["版本": 1, "主": 父id, "成员": [子id, 父id], "开始时间": "2026-12-28T00:00:00", "已删": []]
写入文件(库.待删除标记路径(), 序列化JSON(标记))
打印 "标记先存在=" + 转字符串(文件存在(库.待删除标记路径()) == 真)
设 库2 为 新建 会话存储("__ROOT__")
打印 "标记消失=" + 转字符串(文件存在(库2.待删除标记路径()) == 假)
打印 "父文件无=" + 转字符串(文件存在(库2.取会话文件(父id)) == 假)
打印 "子文件无=" + 转字符串(文件存在(库2.取会话文件(子id)) == 假)
打印 "收尾错空=" + 转字符串(库2.收尾错误 == "")
打印 "列表数=" + 转字符串(长度(库2.列表会话()))
设 再删 为 库2.删除会话(父id)
打印 "再删错误=" + 转字符串(再删.获取("错误", "") != "")
'''.replace('__ROOT__', root)
    # 去掉误写的一行（保留合法导入）
    src = src.replace('from JSON import 序列化JSON\n', '')
    kv = _ok(tmp_path, src)
    for k in ('标记先存在', '标记消失', '父文件无', '子文件无', '收尾错空', '再删错误'):
        assert kv[k] == 'True', (k, kv)
    assert kv['列表数'] == '0', kv


# --------------------------------------------------------------------------- #
# 4. 失败不谎报 + 移除故障后续删
# --------------------------------------------------------------------------- #
def test_失败不谎报且可续删(tmp_path):
    root = str(tmp_path / 'root4')
    src = '''
从 会话存储 导入 会话存储
从 JSON 导入 序列化JSON
从 文件系统 导入 写入文件, 文件存在, 删除文件
设 库 为 新建 会话存储("__ROOT__")
设 父 为 库.新建会话("父")
设 子 为 库.新建会话("子")
设 父id 为 父["id"]
设 子id 为 子["id"]
写入文件(库.取会话文件(子id), 序列化JSON(["type": "session", "id": 子id, "parentSession": 父id, "origin": "subagent"]) + "\\n")
设 坏标识 为 子id
段落 注入删(路径):
  如果 路径.查找(坏标识) >= 0:
    抛出 新建 错误("注入删除失败")
  删除文件(路径)
  返回 真
库.删除文件回调 为 注入删
设 结果1 为 库.删除会话(父id)
打印 "结果1=" + 序列化JSON(结果1)
打印 "父文件无=" + 转字符串(文件存在(库.取会话文件(父id)) == 假)
打印 "子文件在=" + 转字符串(文件存在(库.取会话文件(子id)) == 真)
打印 "标记在=" + 转字符串(文件存在(库.待删除标记路径()) == 真)
设 库2 为 新建 会话存储("__ROOT__")
打印 "重启后标记无=" + 转字符串(文件存在(库2.待删除标记路径()) == 假)
打印 "重启后子文件无=" + 转字符串(文件存在(库2.取会话文件(子id)) == 假)
打印 "重启后列表数=" + 转字符串(长度(库2.列表会话()))
打印 "子id=" + 子id
'''.replace('__ROOT__', root)
    kv = _ok(tmp_path, src)
    res1 = _json_kv(kv, '结果1')
    assert len(res1['失败']) == 1 and res1['失败'][0]['标识'] == kv['子id'], res1
    assert res1['已删数'] == 1, res1
    assert res1['删除集合'] and len(res1['删除集合']) == 2, res1
    for k in ('父文件无', '子文件在', '标记在', '重启后标记无', '重启后子文件无'):
        assert kv[k] == 'True', (k, kv)
    assert kv['重启后列表数'] == '0', kv


# --------------------------------------------------------------------------- #
# 5. 损坏标记不影响其他会话
# --------------------------------------------------------------------------- #
def test_损坏标记被清理且不影响其他会话(tmp_path):
    root = str(tmp_path / 'root5')
    src = '''
从 会话存储 导入 会话存储
从 文件系统 导入 写入文件, 文件存在
设 库 为 新建 会话存储("__ROOT__")
设 保 为 库.新建会话("保留")
写入文件(库.待删除标记路径(), "not-json{{{")
设 库2 为 新建 会话存储("__ROOT__")
打印 "收尾错非空=" + 转字符串(库2.收尾错误 != "")
打印 "标记已清=" + 转字符串(文件存在(库2.待删除标记路径()) == 假)
设 表 为 库2.列表会话()
打印 "保留数=" + 转字符串(长度(表))
'''.replace('__ROOT__', root)
    kv = _ok(tmp_path, src)
    assert kv['收尾错非空'] == 'True', kv
    assert kv['标记已清'] == 'True', kv
    assert kv['保留数'] == '1', kv


# --------------------------------------------------------------------------- #
# 6. 旧行为：不存在报错 / 单会话删除集合=[自身]
# --------------------------------------------------------------------------- #
def test_旧行为兼容(tmp_path):
    root = str(tmp_path / 'root6')
    src = '''
从 会话存储 导入 会话存储
从 JSON 导入 序列化JSON
设 库 为 新建 会话存储("__ROOT__")
设 单 为 库.新建会话("单独")
设 单id 为 单["id"]
设 缺 为 库.删除会话("session_never_exists_rc1")
打印 "缺错误=" + 转字符串(缺.获取("错误", "") != "")
设 单结果 为 库.删除会话(单id)
打印 "单结果=" + 序列化JSON(单结果)
'''.replace('__ROOT__', root)
    kv = _ok(tmp_path, src)
    assert kv['缺错误'] == 'True', kv
    r = _json_kv(kv, '单结果')
    assert r['删除集合'] == [r['删除']], r
    assert len(r['删除集合']) == 1 and r['失败'] == [] and r['已删数'] == 1, r


# --------------------------------------------------------------------------- #
# 7. 端到端 HTTP：DELETE 级联 + 列表不含父/子
# --------------------------------------------------------------------------- #
START_RE = re.compile(r'web 服务已启动: http://127\.0\.0\.1:(\d+)/\?token=(\S+)')


def _http(port, path, token=None, method='GET'):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    headers = {}
    if token is not None:
        headers['X-Auth-Token'] = token
    conn.request(method, path, headers=headers)
    resp = conn.getresponse()
    text = resp.read().decode('utf-8', 'replace')
    status = resp.status
    conn.close()
    return status, text


def test_HTTP级联删除(tmp_path):
    home = tmp_path / 'home_http'
    os.makedirs(home, exist_ok=True)
    seed = '''
从 会话存储 导入 会话存储
从 JSON 导入 序列化JSON
从 文件系统 导入 写入文件
设 库 为 新建 会话存储(环境变量("HARNESS_HOME", ""))
设 父 为 库.新建会话("父会话")
设 子 为 库.新建会话("子会话")
设 父id 为 父["id"]
设 子id 为 子["id"]
写入文件(库.取会话文件(子id), 序列化JSON(["type": "session", "id": 子id, "parentSession": 父id, "origin": "subagent"]) + "\\n")
打印 "父id=" + 父id
打印 "子id=" + 子id
'''
    kv = _ok(tmp_path, seed, {'HARNESS_HOME': str(home)}, name='seed.light')
    pid, cid = kv['父id'], kv['子id']
    env = _env(tmp_path, {
        'HARNESS_HOME': str(home),
        'HARNESS_WEB_MOCK': '1',
        'HARNESS_WEB_NO_OPEN': '1',
        'HARNESS_WEB_UI_DIR': os.path.join(ROOT, 'webui'),
        'HARNESS_MODEL': 'deepseek-flash',
        'HARNESS_TOKEN': 'rc1deltok',
    })
    proc = subprocess.Popen(
        [sys.executable, RUNNER, 'examples/运行Web服务器.light'],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', errors='replace', env=env,
    )
    lines = []

    def pump():
        try:
            for line in proc.stdout:
                lines.append(line)
        except Exception:
            pass

    th = threading.Thread(target=pump)
    th.daemon = True
    th.start()
    port = None
    deadline = time.time() + 50
    while time.time() < deadline:
        m = START_RE.search(''.join(lines))
        if m:
            port = int(m.group(1))
            break
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    try:
        assert port is not None, 'web 服务未起来：\n' + ''.join(lines)[-3000:]
        st, text = _http(port, '/api/sessions/' + pid, token='rc1deltok', method='DELETE')
        assert st == 200, (st, text[:400])
        body = json.loads(text)
        assert body['删除'] == pid, body
        assert sorted(body['删除集合']) == sorted([pid, cid]), body
        assert body['失败'] == [] and body['已删数'] == 2, body
        st, text = _http(port, '/api/sessions', token='rc1deltok')
        assert st == 200, (st, text[:400])
        listed = json.loads(text)
        items = listed if isinstance(listed, list) else listed.get('会话', listed.get('sessions', []))
        ids = [it.get('id') for it in items]
        assert pid not in ids and cid not in ids, ids
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()