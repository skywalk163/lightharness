# -*- coding: utf-8 -*-
"""T-0551 沙箱三档：前端顶栏 + 会话级持久化 + 消息请求体（+ T-0550 工具层消费）。

判据分两层：
  1) 纯静态契约：index/app/style 里该有的控件、接线、警示样式；
  2) 真起 Web服务端（Light 子进程）：POST 落库 → GET 回填一致、非法 400、
     单项更新不串写；消息体带的沙箱模式被写回并被 bash 工具层读到。
关键反证（旧实现必红）：
  - 旧实现没有沙箱下拉 / 请求体没有沙箱字段；
  - 旧实现 模式权限 端点不认 沙箱模式，非法值不会 400；
  - 旧实现只改权限会把沙箱抹掉（或只改沙箱把权限抹掉）；
  - 旧实现 bash 工具层读不到会话级沙箱（T-0550 已备好读取钩子）。
"""
import os
import subprocess
import sys
import tempfile
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 180
DONE_MARK = 'T0523-DRIVER-DONE'


def _lp(p) -> str:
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
    ]
    for c in cands:
        if c and os.path.isdir(c):
            return os.path.normpath(c)
    return ''


def _env():
    env = {k: v for k, v in os.environ.items()
           if k not in ('HARNESS_ROOT', 'HARNESS_CWD', 'HARNESS_PERMISSION_MODE')}
    for key, repo in (('LIGHTPLUGIN', 'lightplugin'), ('LIGHT_MERGE', 'light-merge')):
        found = _find_repo(key, repo)
        if found:
            env[key] = found
        else:
            env.pop(key, None)
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def _run(src, tmp_path):
    f = tmp_path / 'driver.light'
    f.write_text(src + '\n打印("' + DONE_MARK + '")\n', encoding='utf-8')
    proc = subprocess.Popen(
        [sys.executable, RUNNER, str(f)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', errors='replace',
        cwd=str(tmp_path), env=_env(),
    )
    buf = []
    reader = threading.Thread(target=lambda: buf.extend(iter(proc.stdout)), daemon=True)
    reader.start()
    deadline = time.time() + TIMEOUT_SEC
    done = False
    while time.time() < deadline:
        if DONE_MARK in ''.join(buf):
            done = True
            break
        if proc.poll() is not None:
            reader.join(timeout=10)
            if DONE_MARK in ''.join(buf):
                done = True
            break
        time.sleep(0.2)
    try:
        proc.kill()
    except Exception:
        pass
    reader.join(timeout=10)
    combined = ''.join(buf)
    kv = {}
    for line in combined.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    if not done:
        if proc.poll() is None:
            raise subprocess.TimeoutExpired([sys.executable, RUNNER, str(f)],
                                            TIMEOUT_SEC, output=combined)
        return proc.returncode, combined, kv
    return 0, combined, kv


# --------------------------------------------------------------------------- #
# 1. 前端静态契约：控件、三档 value、警示样式、接线
# --------------------------------------------------------------------------- #
def test_前端顶栏三档控件与警示样式():
    html = os.path.join(ROOT, 'webui', 'index.html')
    with open(html, encoding='utf-8') as fh:
        h = fh.read()
    assert 'id="sandbox-mode"' in h, '顶栏没有沙箱三档下拉'
    assert 'class="perm-select"' in h, '沙箱下拉没有复用 .perm-select'
    for value in ('value="read-only"', 'value="workspace-write"', 'value="danger-full-access"'):
        assert value in h, '缺少沙箱档位：' + value
    # 权限=审批 / 沙箱=系统级约束，hover 文案必须区分两者
    assert '系统级' in h and '权限' in h, '沙箱与权限的 hover 文案没有区分'

    css = os.path.join(ROOT, 'webui', 'style.css')
    with open(css, encoding='utf-8') as fh:
        c = fh.read()
    assert '.perm-select.danger' in c, '无限制档没有视觉警示（.perm-select.danger）'


def test_前端会话落库与请求体接线():
    app = os.path.join(ROOT, 'webui', 'app.js')
    with open(app, encoding='utf-8') as fh:
        s = fh.read()
    assert 'getElementById("sandbox-mode")' in s, 'app.js 没引用沙箱下拉'
    assert 'function saveSandboxMode' in s, '缺少 saveSandboxMode'
    assert 'body.沙箱模式' in s, '发消息请求体没有带沙箱模式'
    assert '沙箱模式: mode' in s, '沙箱切换没有 POST 到 /模式权限'
    assert 'data["沙箱模式"]' in s, '切换会话没有恢复沙箱档位'
    assert 'lh.sandbox' in s, '空会话选择没有记忆到 localStorage'
    assert '沙箱已关闭' in s and 'danger-full-access' in s, '无限制档没有显式警告'


# --------------------------------------------------------------------------- #
# 2. 真起服务：落库/回填/非法 400/单项更新不串写/消息体写回/工具层消费
# --------------------------------------------------------------------------- #
@pytest.mark.timeout(400)
def test_沙箱会话落库与工具层消费(tmp_path):
    boot = r'''
从 web服务器 导入 Web服务端
从 会话存储 导入 会话存储
从 字符串处理 导入 编码
从 JSON 导入 解析JSON, 序列化JSON
从 文件系统 导入 路径连接
从 认证 导入 初始化认证
从 工具_bash 导入 取会话沙箱策略
'''
    # pytest 的 tmp_path 含很长的中文用例名，Windows MAX_PATH 会让会话日志目录创建失败；
    # 用短前缀临时根，避免把「路径太长」误判成功能红。
    root = tempfile.mkdtemp(prefix='t551_')
    service = f'''
设 根 为 "{_lp(root)}"
设 库 为 新建 会话存储(路径连接(根, "sessions"))
设 服 为 新建 Web服务端()
服.设置会话库(库)
服.根 为 根
设 应 为 服.处理新建会话(["方法":"POST","路径":"/api/sessions","头":{{}},"体":编码(序列化JSON(["标题":"沙箱"]))], "")
设 id 为 解析JSON(应["体"])["id"]
'''
    mock = r'''
从 总入口 导入 组装注册表
从 流 导入 造块开始, 造文本增量, 造块结束, 造结束, 造停止原因

类 模拟客户端:
  属性 模型名 等于 "mock"
  段落 构造:
    设 己.模型名 为 "mock"
  段落 对话响应(消息表, 选项表, 工具表, 增量回调 = 空):
    设 文本 为 "ok"
    返回 [造块开始(0, "text"), 造文本增量(0, 文本), 造块结束(0, ["type":"text","text":文本]), 造结束(造停止原因())]
'''
    src = boot + service + mock + r'''
服.配置(新建 模拟客户端(), 组装注册表(), 根, 30.0, "", 空)
# ① POST 沙箱 → 详情/current 一致
设 改1 为 服.处理设置会话模式权限(id, ["方法":"POST","路径":"/api/sessions/x/模式权限","头":{},"体":编码(序列化JSON(["沙箱模式":"read-only"]))])
打印("设只读状态=" + 转字符串(改1["状态"]))
设 详 为 解析JSON(服.处理会话详情(id)["体"])
打印("详沙=" + 转字符串(详["沙箱模式"]))
设 当 为 解析JSON(服.处理当前会话("", "session=" + id)["体"])
打印("当沙=" + 转字符串(当["沙箱模式"]))
打印("工层只读=" + 取会话沙箱策略(id, 根)["模式"])
# ② 非法值必须 400
设 坏 为 服.处理设置会话模式权限(id, ["方法":"POST","路径":"/api/sessions/x/模式权限","头":{},"体":编码(序列化JSON(["沙箱模式":"bogus"]))])
打印("坏状态=" + 转字符串(坏["状态"]))
# ③ 只改权限：沙箱不能被抹掉
设 改2 为 服.处理设置会话模式权限(id, ["方法":"POST","路径":"/api/sessions/x/模式权限","头":{},"体":编码(序列化JSON(["权限预设":"按类别"]))])
设 置2 为 服.取会话模式设置(id)
打印("只权后沙=" + 转字符串(置2["沙箱模式"]))
打印("只权后权=" + 转字符串(置2["权限预设"]))
# ④ 只改沙箱：权限不能被抹掉
设 改3 为 服.处理设置会话模式权限(id, ["方法":"POST","路径":"/api/sessions/x/模式权限","头":{},"体":编码(序列化JSON(["沙箱模式":"workspace-write"]))])
设 置3 为 服.取会话模式设置(id)
打印("只沙后权=" + 转字符串(置3["权限预设"]))
打印("只沙后沙=" + 转字符串(置3["沙箱模式"]))
# ⑤ 发消息请求体带沙箱 → 写回会话，并被 bash 工具层读到
设 聊天体 为 序列化JSON(["model":"mock","messages":[["role":"user","content":"你好"]],"preset":"ptc","沙箱模式":"danger-full-access"])
设 应聊 为 服.处理对话(["方法":"POST","路径":"/v1/chat/completions","头":{},"体":编码(聊天体)], "", "")
打印("聊状态=" + 转字符串(应聊["状态"]))
设 聊id 为 ""
遍历 键 之 字典键列表(服.会话表):
  设 聊id 为 键
设 置4 为 服.取会话模式设置(聊id)
打印("聊后沙=" + 转字符串(置4["沙箱模式"]))
打印("工层危险=" + 取会话沙箱策略(聊id, 根)["模式"])
'''
    rc, out, kv = _run(src, tmp_path)
    assert rc == 0, f'驱动失败 rc={rc}\n{out}'
    assert kv['设只读状态'] == '200', f'POST 沙箱失败\n{out}'
    assert kv['详沙'] == 'read-only' and kv['当沙'] == 'read-only', f'GET 未回填沙箱模式\n{out}'
    assert kv['工层只读'] == 'read-only', f'bash 工具层没读会话沙箱\n{out}'
    assert kv['坏状态'] == '400', f'非法沙箱值没被 400 拒绝\n{out}'
    assert kv['只权后沙'] == 'read-only' and kv['只权后权'] == '按类别', f'只改权限把沙箱串写/抹掉了\n{out}'
    assert kv['只沙后权'] == '按类别' and kv['只沙后沙'] == 'workspace-write', f'只改沙箱把权限抹掉了\n{out}'
    assert kv['聊状态'] == '200', f'对话失败\n{out}'
    assert kv['聊后沙'] == 'danger-full-access', f'消息体沙箱没有写回会话\n{out}'
    assert kv['工层危险'] == 'danger-full-access', f'bash 工具层没消费消息体的沙箱模式\n{out}'
