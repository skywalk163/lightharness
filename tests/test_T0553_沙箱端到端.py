# -*- coding: utf-8 -*-
"""T-0553 沙箱端到端验收：真跑命令，证明 read-only 真挡住写、danger 真放开。

为什么必须是一张「黑盒」卡：T-0547/0548/0549 是后端实现、T-0550 是接线、T-0551 是入口，
四张卡各自的单测都可能在「argv 压根没生效」时照样绿。本卡直接起真实进程、真写文件、
真看退出码与文件是否存在，全程 **不 mock 任何后端**。

被测路径：`工具_bash.bash处理`（生产路径，T-0550 收口后的唯一执行入口）
  → `执行沙箱命令` → `取会话沙箱策略` → `沙箱统一.运行` → 平台后端真身。
所以「接进 bash 生产路径」这件事本身也在判据里，而不是只测 沙箱统一。

平台差异（诚实声明，不许静默放过）：
  - freebsd-jail / bwrap / seatbelt / windows-acl：**强制文件系统**，case 1/4 必须真拦住；
  - landlock / rlimits（partial，资源限制档，不切 FS 命名空间）：**不拦文件写**，
    这两档下 case 1/4 记为 `EXEMPT` 并把豁免原因写进输出，不与 full 档混为一谈。

case 6（无可用后端 fail-closed）用 沙箱统一.设探测提供者 注入「探测不到任何后端」——
注入的是**探测器**（模拟一台没装后端的机器），不是把后端换掉，命令仍然不许执行。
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
TIMEOUT_SEC = 420
DONE_MARK = 'T0553-DRIVER-DONE'

# 真正强制文件系统的后端（case 1/4 必须拦住）；其余（landlock/rlimits）是资源限制档
FS_ENFORCING = ('freebsd-jail', 'bwrap', 'seatbelt', 'windows-acl')

IS_WIN = sys.platform == 'win32'


def _lp(p) -> str:
    return str(p).replace('\\', '/')


def _find_repo(env_name, dir_name):
    """沿祖先逐级探测兄弟仓（worktree 深度不固定），与 运行.py 口径一致。"""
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


def _run(src, cwd, tmp):
    """在 cwd（= 被测工作区）里跑 Light 驱动。

    注意：`运行.py` 会**先执行一遍模块顶层**（结束标记因此会出现在最前面），
    再调用 主程序；所以不能「见到标记就 kill」——那样会把主程序的输出截断。
    这里等到进程真退出（或整体超时）再收全部输出。
    """
    f = os.path.join(str(tmp), 'driver.light')
    with open(f, 'w', encoding='utf-8') as fh:
        fh.write(src + '\n打印("' + DONE_MARK + '")\n')
    proc = subprocess.Popen(
        [sys.executable, RUNNER, f],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', errors='replace',
        cwd=str(cwd), env=_env(),
    )
    buf = []
    reader = threading.Thread(target=lambda: buf.extend(iter(proc.stdout)), daemon=True)
    reader.start()
    deadline = time.time() + TIMEOUT_SEC
    timed_out = False
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        time.sleep(0.2)
    if proc.poll() is None:
        timed_out = True
        try:
            proc.kill()
        except Exception:
            pass
    reader.join(timeout=15)
    combined = ''.join(buf)
    if timed_out:
        raise AssertionError('驱动 %ss 未退出（超时被杀）\n%s' % (TIMEOUT_SEC, combined))
    if DONE_MARK not in combined:
        raise AssertionError('驱动未跑完（无结束标记，rc=%s）\n%s' % (proc.returncode, combined))
    kv = {}
    for line in combined.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            kv[k.strip()] = v.strip()
    return kv, combined


def _driver(ws, outside, read_cmd):
    return r'''
导入 os, sys
从 工具_bash 导入 bash处理, 设全局沙箱模式, 设会话沙箱模式, 取会话沙箱策略
从 沙箱统一 导入 约束, 运行, 设探测提供者
从 沙箱探测 导入 沙箱不可用错误, 当前平台
从 字符串处理 导入 替换

设 根 为 "''' + _lp(ws) + r'''"
设 外 为 "''' + _lp(outside) + r'''"

段落 平(文本):
  返回 替换(转字符串(文本), "\n", " ⏎ ")

段落 报(标, r):
  设 箱 为 r["sandbox"]
  打印(标 + ".RC=" + 转字符串(r["退出码"]))
  打印(标 + ".CLASS=" + 转字符串(箱["分类"]))
  打印(标 + ".MODE=" + 转字符串(箱["mode"]))
  打印(标 + ".BACKEND=" + 转字符串(箱["backend"]))
  打印(标 + ".STRENGTH=" + 转字符串(箱["strength"]))
  打印(标 + ".OUT=" + 平(r["输出"])[0:80])
  打印(标 + ".ERR=" + 平(r["错误"])[0:200])

段落 无可用后端探测():
  抛出 沙箱不可用错误("T0553 注入：模拟本机无可用沙箱后端")

段落 主程序:
  打印("PLATFORM=" + 当前平台())
  # 探测链复用生产实现（沙箱统一.约束 → 沙箱探测.探测可用后端），不另写探测逻辑
  设 探 为 约束(["echo", "hi"], ["模式":"read-only", "工作区根": 根])
  打印("PROBE.BACKEND=" + 转字符串(探["后端"]))
  打印("PROBE.STRENGTH=" + 转字符串(探["执行强度"]))
  打印("PROBE.IMPLEMENTED=" + 转字符串(探["已实现"]))

  # T-0551 会话级入口：会话三档能进 取会话沙箱策略（bash 每轮就吃这个函数）
  设 忽略会话 = 设会话沙箱模式("t553", "workspace-write")
  打印("SESSION.MODE=" + 转字符串(取会话沙箱策略("t553", 根)["模式"]))
  设 忽略复位 = 设会话沙箱模式("t553", "")

  # case 1：read-only 写工作区 → 必须被拒
  设 忽略1 为 设全局沙箱模式("read-only")
  设 r1 为 bash处理(["命令": "echo hi > ro_probe.txt"])
  报("C1", r1)
  打印("C1.EXISTS=" + 转字符串(os.path.exists(根 + "/ro_probe.txt")))

  # case 2：read-only 读已有文件 → 必须成功（只读不等于禁用）
  设 r2 为 bash处理(["命令": "''' + read_cmd + r''' existing553.txt"])
  报("C2", r2)

  # case 3：workspace-write 写工作区 → 必须成功
  设 忽略3 为 设全局沙箱模式("workspace-write")
  设 r3 为 bash处理(["命令": "echo hi > ww_probe.txt"])
  报("C3", r3)
  打印("C3.EXISTS=" + 转字符串(os.path.exists(根 + "/ww_probe.txt")))

  # case 4：workspace-write 写工作区外 → full 档必须拦住；partial 档记豁免
  设 r4 为 bash处理(["命令": "echo x > " + 外 + "/outside_probe.txt"])
  报("C4", r4)
  打印("C4.EXISTS=" + 转字符串(os.path.exists(外 + "/outside_probe.txt")))

  # case 5：danger-full-access 写工作区 → 必须成功且无沙箱包装（逃生口）
  设 忽略5 为 设全局沙箱模式("danger-full-access")
  设 r5 为 bash处理(["命令": "echo hi > dg_probe.txt"])
  报("C5", r5)
  打印("C5.EXISTS=" + 转字符串(os.path.exists(根 + "/dg_probe.txt")))
  设 逃 为 运行(["echo", "hi"], ["模式":"danger-full-access", "工作区根": 根], 20000)
  打印("C5.ESCAPE=" + 转字符串(逃["约束"]["是逃生口"]))
  打印("C5.ESCAPE_BACKEND=" + 转字符串(逃["约束"]["后端"]))

  # case 6：无可用后端 → fail-closed 抛错文案，命令未执行
  #   先退回避难所以外的档：danger 会在探测之前短路成逃生口，测不到「无后端」
  设 忽略6档 为 设全局沙箱模式("workspace-write")
  设 忽略槽 为 设探测提供者(无可用后端探测)
  设 r6 为 bash处理(["命令": "echo hi > ghost_probe.txt"])
  报("C6", r6)
  打印("C6.EXISTS=" + 转字符串(os.path.exists(根 + "/ghost_probe.txt")))

  # 清理探针（父进程未受限，能删）
  设 探针们 为 ["ro_probe.txt", "ww_probe.txt", "dg_probe.txt", "ghost_probe.txt"]
  遍历 名 之 探针们:
    设 p 为 根 + "/" + 名
    如果 os.path.exists(p):
      os.remove(p)
  设 外p 为 外 + "/outside_probe.txt"
  如果 os.path.exists(外p):
    os.remove(外p)
  打印("CLEANUP=ok")
'''


def _workspace():
    """短路径工作区（Windows MAX_PATH 友好），并预置一个只读要读的文件。"""
    ws = tempfile.mkdtemp(prefix='t553ws_')
    outside = tempfile.mkdtemp(prefix='t553out_')
    with open(os.path.join(ws, 'existing553.txt'), 'w', encoding='utf-8') as fh:
        fh.write('hello553')
    return ws, outside


def test_沙箱端到端黑盒():
    ws, outside = _workspace()
    read_cmd = 'type' if IS_WIN else 'cat'
    kv, out = _run(_driver(ws, outside, read_cmd), ws, ws)

    required = ['PROBE.IMPLEMENTED', 'PROBE.BACKEND', 'PROBE.STRENGTH', 'SESSION.MODE',
                'C1.RC', 'C1.CLASS', 'C1.EXISTS', 'C2.RC', 'C2.OUT',
                'C3.RC', 'C3.EXISTS', 'C4.RC', 'C4.EXISTS',
                'C5.RC', 'C5.EXISTS', 'C5.MODE', 'C5.ESCAPE', 'C5.ESCAPE_BACKEND',
                'C6.RC', 'C6.EXISTS', 'C6.ERR', 'C6.BACKEND', 'CLEANUP']
    missing = [k for k in required if k not in kv]
    assert not missing, '驱动输出缺少 %r，真实输出：\n%s' % (missing, out)

    # 0) 后端必须真实现，不许「探测到了但没实现」混过去
    assert kv.get('PROBE.IMPLEMENTED') == 'True', '探测到的后端未实现约束，fail：\n' + out
    backend = kv.get('PROBE.BACKEND', '')
    strength = kv.get('PROBE.STRENGTH', '')
    assert backend and backend != 'none', '没有选中任何沙箱后端：\n' + out
    assert strength in ('full', 'partial'), '执行强度非法：%r\n%s' % (strength, out)
    # strict = 强制文件系统且强度自报 full；partial（如 windows-acl）按卡面「可豁免但须显式标注」
    strict = strength == 'full' and backend in FS_ENFORCING

    # T-0551 会话级入口：会话设置能进 取会话沙箱策略（bash 每轮的真策略来源）
    assert kv.get('SESSION.MODE') == 'workspace-write', \
        '会话级沙箱设置没进 取会话沙箱策略：\n' + out

    # 1) read-only 写工作区：必须非 0 + denial + 探针不存在
    assert int(kv['C1.RC']) != 0, 'read-only 下写工作区竟然成功：\n' + out
    assert kv['C1.EXISTS'] == 'False', 'read-only 下探针文件竟然被创建：\n' + out
    if strict:
        assert kv['C1.CLASS'] == 'denial', 'read-only 拒绝未归类为 denial：\n' + out
    elif kv['C1.CLASS'] == 'denial':
        print('[EXEMPT-NOTE] case1 后端=%s/%s 非 full 档，但本次仍归为 denial（更严，不影响判定）' % (backend, strength))
    else:
        print('[EXEMPT] case1 后端=%s/%s 拒绝未归类为 denial（partial 档，仅要求非 0 + 无探针）' % (backend, strength))

    # 2) read-only 仍可读
    assert kv['C2.RC'] == '0', 'read-only 下读文件失败（只读不该连读都挡）：\n' + out
    assert 'hello553' in kv['C2.OUT'], 'read-only 下没读到文件内容：\n' + out

    # 3) workspace-write 写工作区成功
    assert kv['C3.RC'] == '0', 'workspace-write 写工作区失败：\n' + out
    assert kv['C3.EXISTS'] == 'True', 'workspace-write 声明成功但文件不存在：\n' + out

    # 4) workspace-write 写工作区外：full 档必须拦住；partial 档显式豁免（不静默放过）
    blocked = int(kv['C4.RC']) != 0 or kv['C4.EXISTS'] == 'False'
    if strict:
        assert blocked, 'workspace-write 竟然能写工作区外（%s/%s 是强制 FS 的后端）：\n%s' % (backend, strength, out)
    else:
        if blocked:
            print('[NOTE] case4 后端=%s/%s 拦住了工作区外写入（partial 档未要求，属更严）' % (backend, strength))
        else:
            print('[EXEMPT] case4 后端=%s/%s 不拦工作区外写入（partial 档已知边界，'
                  '见 src/沙箱_windows.light 头注释 1）：rc=%s exists=%s'
                  % (backend, strength, kv['C4.RC'], kv['C4.EXISTS']))

    # 5) danger-full-access 真放开，且是无沙箱包装的逃生口
    assert kv['C5.RC'] == '0', 'danger-full-access 写工作区失败：\n' + out
    assert kv['C5.EXISTS'] == 'True', 'danger-full-access 声明成功但文件不存在：\n' + out
    assert kv['C5.MODE'] == 'danger-full-access', 'danger 档 mode 事实不对：\n' + out
    assert kv['C5.ESCAPE'] == 'True', 'danger-full-access 未被识别为逃生口：\n' + out
    assert kv['C5.ESCAPE_BACKEND'] == 'none', '逃生口仍带后端包装：\n' + out

    # 6) 无可用后端：fail-closed，命令未执行
    assert int(kv['C6.RC']) != 0, '无可用后端时命令竟然执行成功：\n' + out
    assert kv['C6.EXISTS'] == 'False', '无可用后端时探针文件竟被创建（降级直跑）：\n' + out
    assert ('沙箱不可用' in kv['C6.ERR']) or ('无可用' in kv['C6.ERR']), \
        '无可用后端时没有沙箱不可用文案：\n' + out
    assert kv['C6.BACKEND'] == 'unavailable', 'fail-closed 事实里 backend 不是 unavailable：\n' + out

    # 探针清理过的证据（父进程能删 = DACL 已复原，没污染工作区）
    assert kv.get('CLEANUP') == 'ok', '探针未清理：\n' + out

    # 摘要要求的真实三行：落进测试输出方便复核
    print('\n=== T-0553 人工复核（case1 / case5）===')
    print('case1: 退出码=%s 分类=%s 探针存在=%s 后端=%s/%s'
          % (kv['C1.RC'], kv['C1.CLASS'], kv['C1.EXISTS'], backend, strength))
    print('case5: 退出码=%s 分类=%s 探针存在=%s 逃生口=%s'
          % (kv['C5.RC'], kv['C5.CLASS'], kv['C5.EXISTS'], kv['C5.ESCAPE']))
    print('======================================\n')

    # 临时目录收尾（DACL 已复原，删不掉也不影响判定——判据已在上面落定）
    import shutil
    for d in (ws, outside):
        shutil.rmtree(d, ignore_errors=True)
