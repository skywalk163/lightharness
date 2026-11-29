# -*- coding: utf-8 -*-
"""T-0565：沙箱探测冒烟 + 降级 + REQUIRE_FULL + 探测缓存。

本卡的核心失败模式是「二进制存在 ≠ 能跑」：本机 bwrap 假阳性（`--version` rc=0，
真封装 rc=1 且 stderr 打 `bwrap: Can't read /proc/sys/kernel/overflowuid`）会让
探测选中 full 档 bwrap，一跑就 runner_failure。所以探测改成**冒烟**，口径与判据：

  A. 反跑锚点：假 bwrap（存在但真封装 rc=1 + 那句 stderr）→ 链跳过 bwrap、降级到
     下一档，且详情带 stderr 首行；交付方实测过「删掉冒烟逻辑 → 本用例变红」。
  B. 全候选不可用 → 抛 沙箱不可用错误（fail-closed，无直跑路径）。
  C. HARNESS_SANDBOX_REQUIRE_FULL=1 + full 候选被淘汰 + 只能落 partial → 抛错，
     消息含候选名与原因；该开关不得影响 danger-full-access 逃生口。
  D. 探测缓存：连调两次 探测可用后端()，计数型探测只被调用一次。
  E. seatbelt 冒烟构造正确（非 darwin 用弱探测，绝不真调 sandbox-exec）。
  F. 沙箱探测.探测bwrap 与 沙箱_bwrap.探测bwrap可用 对同一假二进制结论一致（一处实现）。

驱动一律走 运行.py 子进程（与本仓既有 Light 行为测试同口径）；为让 A/B/C/D/F 在
任何宿主都绿（不依赖宿主有没有可用 bwrap），链级用例用 沙箱探测.设探测覆盖 把
「单个候选」换成注入段落——它只替换候选结果，不伪造链、预算、缓存、REQUIRE_FULL。
真起子进程的那一段（冒烟本体）在 posix 宿主上另有一枪（test_A2，Windows 自动 SKIP）。
"""
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
TIMEOUT_SEC = 240

BOOT = '''
导入 os
导入 time
从 沙箱探测 导入 探测可用后端, 设探测覆盖, 清探测覆盖, 清探测缓存, 有可用后端, 沙箱不可用错误, 当前平台, 要求全强度
从 沙箱_bwrap 导入 冒烟bwrap, 探测bwrap可用
从 沙箱_seatbelt 导入 冒烟seatbelt, 构造冒烟argv
从 沙箱统一 导入 约束, 记录沙箱日志, 取沙箱执行日志
从 JSON 导入 序列化JSON
从 内置核心字典 导入 字典获取
'''

# 本机 bwrap 假阳性的真实 stderr 首行（卡面锚点，不得改写）
BWRAP_ANCHOR = "bwrap: Can't read /proc/sys/kernel/overflowuid: No such file or directory"


def _drive(tmp_path, name, body, pre=''):
    src = BOOT + pre + '\n段落 主:\n' + body + '\n主()\n'
    path = tmp_path / name
    path.write_text(src, encoding='utf-8')
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    # 每条用例从「干净环境」起步：宿主上的沙箱开关不得渗进断言
    for k in ('HARNESS_SANDBOX_REQUIRE_FULL', 'DSH_BWRAP_BIN', 'DSH_JAIL_RUN_BIN',
              'DSH_SANDBOX_EXEC_BIN', 'HARNESS_SANDBOX_MODE', 'HARNESS_DEBUG',
              'HARNESS_SANDBOX_DEBUG'):
        env.pop(k, None)
    return subprocess.run(
        [sys.executable, RUNNER, str(path)],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=TIMEOUT_SEC, env=env,
    )


def _kv(stdout):
    out = {}
    for line in stdout.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def _ok(proc, what):
    assert proc.returncode == 0, (
        f'{what} 驱动应 rc=0，实际 {proc.returncode}\n'
        f'--- stdout ---\n{proc.stdout[-2000:]}\n--- stderr ---\n{proc.stderr[-2000:]}')


def _json(kv, key):
    assert key in kv, f'驱动没有打印 {key}，实际输出键：{list(kv)}'
    return json.loads(kv[key])


# 注入段落：把「单个候选」的探测结果换成假实现（不伪造链/预算/缓存）
STUB_SRC = '''
段落 假冒烟(argv):
  返回 ["退出码": 1, "标准错误": "''' + BWRAP_ANCHOR + '''\\n用法: bwrap [OPTION...] [COMMAND]"]

段落 假bwrap(超时毫秒):
  返回 冒烟bwrap(假BIN, 超时毫秒, 假冒烟)

段落 假bwrap直跑(超时毫秒):
  返回 冒烟bwrap(假BIN, 超时毫秒)

段落 不可用桩(超时毫秒):
  返回 ["可用": 假, "详情": "桩：该候选冒烟失败", "弱探测": 假]

段落 可用桩(超时毫秒):
  返回 ["可用": 真, "详情": "桩：该候选冒烟通过", "弱探测": 真]
'''


# --------------------------------------------------------------------------- #
# A. 反跑锚点：假 bwrap（存在、真封装 rc=1 + 那句 stderr）→ 链跳过并降级
# --------------------------------------------------------------------------- #
def test_A_假bwrap被冒烟淘汰并降级到下一档(tmp_path):
    fake = tmp_path / 'fake_bwrap'
    fake.write_text('#!/bin/sh\necho fake bwrap\n', encoding='utf-8')
    pre = '设 假BIN 为 ' + json.dumps(str(fake)) + '\n' + STUB_SRC
    body = '''
  设 忽略设置 为 设探测覆盖(["bwrap": 假bwrap, "landlock": 不可用桩, "rlimits": 可用桩], "linux")
  设 探测 为 探测可用后端()
  打印("后端=" + 探测["后端"])
  打印("强度=" + 探测["执行强度"])
  打印("降级自=" + 序列化JSON(探测["降级自"]))
  打印("降级详情=" + 探测["降级详情"])
  打印("探测结果=" + 序列化JSON(探测["探测结果"]))
  设 wd 为 os.getcwd()
  设 约束结果 为 约束(["echo", "hi"], {"模式": "read-only", "工作区根": wd})
  打印("统一后端=" + 约束结果["后端"])
  设 行1 为 记录沙箱日志(约束结果, "read-only")
  设 行2 为 记录沙箱日志(约束结果, "read-only")
  打印("日志1=" + 转字符串(行1))
  打印("日志2=" + 转字符串(行2))
'''
    proc = _drive(tmp_path, '_a.light', body, pre=pre)
    _ok(proc, 'A 降级链')
    kv = _kv(proc.stdout)

    # 链跳过了坏 bwrap，落到下一档（landlock 也被桩判死 → rlimits 真探测可用）
    assert kv['后端'] == 'rlimits', f'bwrap 应被淘汰、落到 rlimits，实际 {kv["后端"]}'
    assert kv['强度'] == 'partial'

    结果 = _json(kv, '探测结果')
    名们 = [条['后端'] for 条 in 结果]
    assert 名们[0] == 'bwrap', f'bwrap 必须仍在探测结果列表里（带冒烟详情），实际 {名们}'
    bwrap条 = 结果[0]
    assert bwrap条['可用'] is False, f'bwrap 冒烟失败必须记 可用=假，实际 {bwrap条}'
    assert BWRAP_ANCHOR in bwrap条['详情'], (
        f'bwrap 不可用详情必须带 stderr 首行（{BWRAP_ANCHOR}），实际 {bwrap条["详情"]!r}')
    assert len(bwrap条['详情']) <= 400, f'详情不应无限长：{len(bwrap条["详情"])}'

    降级自 = _json(kv, '降级自')
    assert [条['后端'] for 条 in 降级自][0] == 'bwrap', f'降级自 必须记 bwrap，实际 {降级自}'
    assert BWRAP_ANCHOR in kv['降级详情'], f'降级详情应带原因，实际 {kv["降级详情"]!r}'

    # 降级三处可见之一：沙箱统一 执行日志行追加 degraded_from=bwrap
    assert kv['统一后端'] == 'rlimits'
    for k in ('日志1', '日志2'):
        assert 'sandbox: backend=rlimits mode=read-only strength=partial' in kv[k], (
            f'{k} 固定前缀不得改动（T-0550 精确断言），实际 {kv[k]!r}')
        assert 'degraded_from=bwrap' in kv[k], f'{k} 应带 degraded_from=bwrap，实际 {kv[k]!r}'

    # 第二处：进程内首次降级向 stderr 打一行（后续不重复）
    降级行 = [ln for ln in proc.stderr.splitlines() if '[SANDBOX-DEGRADED]' in ln]
    assert len(降级行) == 1, f'降级只应在首次报一行，实际 {len(降级行)} 行：{降级行}'
    assert 'bwrap' in 降级行[0] and 'rlimits(partial)' in 降级行[0], (
        f'降级行口径不对：{降级行[0]!r}')


def test_A2_真起子进程的冒烟_posix(tmp_path):
    """posix 宿主上冒烟必须真执行 argv（argv[0] 是二进制本体）。Windows 无 exec 语义，SKIP。"""
    if os.name == 'nt':
        print('SKIP: Windows 无 POSIX 可执行脚本语义，真跑冒烟留到 FreeBSD 判据机')
        return
    good = tmp_path / 'good_bwrap'
    good.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    bad = tmp_path / 'bad_bwrap'
    bad.write_text('#!/bin/sh\necho "' + BWRAP_ANCHOR + '" >&2\nexit 1\n', encoding='utf-8')
    for p in (good, bad):
        os.chmod(p, 0o755)
    pre = ('设 好BIN 为 ' + json.dumps(str(good)) + '\n'
           '设 坏BIN 为 ' + json.dumps(str(bad)) + '\n')
    body = '''
  设 好结果 为 冒烟bwrap(好BIN, 2000)
  打印("好可用=" + 转字符串(好结果["可用"]))
  打印("好详情=" + 好结果["详情"])
  设 坏结果 为 冒烟bwrap(坏BIN, 2000)
  打印("坏可用=" + 转字符串(坏结果["可用"]))
  打印("坏详情=" + 坏结果["详情"])
'''
    proc = _drive(tmp_path, '_a2.light', body, pre=pre)
    _ok(proc, 'A2 真冒烟')
    kv = _kv(proc.stdout)
    assert kv['好可用'] == 'True', f'rc=0 的 bwrap 应判可用，实际 {kv}'
    assert kv['坏可用'] == 'False', f'rc=1 的 bwrap 应判不可用，实际 {kv}'
    assert BWRAP_ANCHOR in kv['坏详情'], f'详情必须带真 stderr 首行，实际 {kv["坏详情"]!r}'


# --------------------------------------------------------------------------- #
# B. 全候选不可用 → fail-closed（无直跑路径）
# --------------------------------------------------------------------------- #
def test_B_全候选不可用_fail_closed(tmp_path):
    fake = tmp_path / 'fake_bwrap'
    fake.write_text('', encoding='utf-8')
    pre = '设 假BIN 为 ' + json.dumps(str(fake)) + '\n' + STUB_SRC
    body = '''
  设 忽略设置 为 设探测覆盖(["bwrap": 假bwrap, "landlock": 不可用桩, "rlimits": 不可用桩], "linux")
  打印("有可用=" + 转字符串(有可用后端()))
  设 消息 为 ""
  设 抛了 为 假
  尝试:
    设 探测 为 探测可用后端()
    打印("不该到这=" + 探测["后端"])
  捕获 错误:
    设 抛了 为 真
    设 消息 为 转字符串(错误.消息)
  打印("抛了=" + 转字符串(抛了))
  打印("消息=" + 消息)
'''
    proc = _drive(tmp_path, '_b.light', body, pre=pre)
    _ok(proc, 'B fail-closed')
    kv = _kv(proc.stdout)
    assert kv['有可用'] == 'False'
    assert kv['抛了'] == 'True', f'全候选不可用必须抛 沙箱不可用错误，实际 {kv}'
    assert 'fail-closed' in kv['消息'], f'错误消息应说明 fail-closed，实际 {kv["消息"]!r}'
    assert '不该到这' not in kv


# --------------------------------------------------------------------------- #
# C. HARNESS_SANDBOX_REQUIRE_FULL：拒绝「full 被淘汰只能落 partial」
# --------------------------------------------------------------------------- #
def test_C_REQUIRE_FULL拒绝降级且不干扰逃生口(tmp_path):
    fake = tmp_path / 'fake_bwrap'
    fake.write_text('#!/bin/sh\nexit 1\n', encoding='utf-8')
    pre = '设 假BIN 为 ' + json.dumps(str(fake)) + '\n' + STUB_SRC
    body = '''
  设 wd 为 os.getcwd()
  设 旧值 为 os.environ.get("HARNESS_SANDBOX_REQUIRE_FULL", "")
  os.environ["HARNESS_SANDBOX_REQUIRE_FULL"] = "YES"
  设 忽略设置 为 设探测覆盖(["bwrap": 假bwrap, "landlock": 可用桩], "linux")
  打印("要求全强度=" + 转字符串(要求全强度()))
  设 抛了 为 假
  设 消息 为 ""
  尝试:
    设 探测 为 探测可用后端()
    打印("不该到这=" + 探测["后端"])
  捕获 错误:
    设 抛了 为 真
    设 消息 为 转字符串(错误.消息)
  打印("抛了=" + 转字符串(抛了))
  打印("消息=" + 消息)
  设 逃生 为 约束(["echo", "hi"], {"模式": "danger-full-access", "工作区根": wd})
  打印("逃生口=" + 转字符串(逃生["是逃生口"]))
  打印("逃生后端=" + 转字符串(逃生["后端"]))
'''
    proc = _drive(tmp_path, '_c.light', body, pre=pre)
    _ok(proc, 'C REQUIRE_FULL')
    kv = _kv(proc.stdout)
    assert kv['要求全强度'] == 'True', '1/true/yes 大小写不敏感'
    assert kv['抛了'] == 'True', f'REQUIRE_FULL 置位且只能落 partial 时必须抛错，实际 {kv}'
    assert 'HARNESS_SANDBOX_REQUIRE_FULL' in kv['消息'], f'消息应含开关名，实际 {kv["消息"]!r}'
    assert 'bwrap' in kv['消息'], f'消息应含被淘汰候选名 bwrap，实际 {kv["消息"]!r}'
    assert BWRAP_ANCHOR in kv['消息'], f'消息应含淘汰原因（stderr 首行），实际 {kv["消息"]!r}'
    # 逃生口不受影响
    assert kv['逃生口'] == 'True' and kv['逃生后端'] == 'none', (
        f'danger-full-access 必须是不受开关影响的逃生口，实际 {kv}')


# --------------------------------------------------------------------------- #
# D. 探测缓存：进程内 memo，连调两次只起一次冒烟
# --------------------------------------------------------------------------- #
def test_D_探测缓存只起一次子进程(tmp_path):
    pre = '''
设 计数 为 ["bwrap": 0, "landlock": 0]

段落 计数bwrap(超时毫秒):
  全局 计数
  计数["bwrap"] 为 计数["bwrap"] + 1
  返回 ["可用": 假, "详情": "计数桩：bwrap 冒烟失败", "弱探测": 假]

段落 计数landlock(超时毫秒):
  全局 计数
  计数["landlock"] 为 计数["landlock"] + 1
  返回 ["可用": 真, "详情": "计数桩：landlock 可用", "弱探测": 假]
'''
    body = '''
  设 忽略设置 为 设探测覆盖(["bwrap": 计数bwrap, "landlock": 计数landlock], "linux")
  设 一 为 探测可用后端()
  设 二 为 探测可用后端()
  打印("后端1=" + 一["后端"])
  打印("后端2=" + 二["后端"])
  打印("bwrap次数=" + 转字符串(计数["bwrap"]))
  打印("landlock次数=" + 转字符串(计数["landlock"]))
  设 忽略清 为 清探测缓存()
  设 三 为 探测可用后端()
  打印("清后bwrap次数=" + 转字符串(计数["bwrap"]))
'''
    proc = _drive(tmp_path, '_d.light', body, pre=pre)
    _ok(proc, 'D 缓存')
    kv = _kv(proc.stdout)
    assert kv['后端1'] == 'landlock' == kv['后端2']
    assert kv['bwrap次数'] == '1', f'两次 探测可用后端 只应起一次 bwrap 冒烟，实际 {kv["bwrap次数"]}'
    assert kv['landlock次数'] == '1', f'landlock 也只应探测一次，实际 {kv["landlock次数"]}'
    assert kv['清后bwrap次数'] == '2', f'清探测缓存() 后应重新探测，实际 {kv["清后bwrap次数"]}'


# --------------------------------------------------------------------------- #
# E. seatbelt 冒烟构造：非 darwin 弱探测（绝不真调 sandbox-exec）
# --------------------------------------------------------------------------- #
def test_E_seatbelt冒烟构造与弱探测(tmp_path):
    fake = tmp_path / 'fake_sandbox_exec'
    fake.write_text('not a real binary\n', encoding='utf-8')
    pre = '设 假SE 为 ' + json.dumps(str(fake)) + '\n'
    body = '''
  打印("argv=" + 序列化JSON(构造冒烟argv("X")))
  如果 当前平台() == "darwin":
    打印("平台=darwin")
  否则:
    打印("平台=非darwin")
    os.environ["DSH_SANDBOX_EXEC_BIN"] = 假SE
    设 弱 为 冒烟seatbelt(空)
    打印("弱可用=" + 转字符串(弱["可用"]))
    打印("弱探测=" + 转字符串(弱["弱探测"]))
    打印("弱详情=" + 弱["详情"])
    os.environ["DSH_SANDBOX_EXEC_BIN"] = ""
    设 无 为 冒烟seatbelt(空)
    打印("无可用=" + 转字符串(无["可用"]))
'''
    proc = _drive(tmp_path, '_e.light', body, pre=pre)
    _ok(proc, 'E seatbelt 冒烟')
    kv = _kv(proc.stdout)
    assert _json(kv, 'argv') == ['X', '-p', '(version 1)(allow default)', 'true'], (
        f'冒烟 argv 口径不对：{kv["argv"]}')
    if kv['平台'] == '非darwin':
        # 假二进制内容不可执行：若真调 sandbox-exec 必判不可用。判定「可用」即证明没真调
        assert kv['弱可用'] == 'True', f'非 darwin 弱探测应只看存在性，实际 {kv}'
        assert kv['弱探测'] == 'True', '弱探测必须标 弱探测=真（详情要带「弱探测」字样）'
        assert '弱探测' in kv['弱详情'], f'详情必须带「弱探测」字样，实际 {kv["弱详情"]!r}'
        assert kv['无可用'] == 'False', '二进制不存在时必须判不可用'


# --------------------------------------------------------------------------- #
# F. 去重：两套探测口径对同一假二进制结论一致（一处实现）
# --------------------------------------------------------------------------- #
def test_F_两套口径对同一假二进制结论一致(tmp_path):
    fake = tmp_path / 'fake_bwrap'
    fake.write_text('#!/bin/sh\nexit 1\n', encoding='utf-8')
    pre = '设 假BIN 为 ' + json.dumps(str(fake)) + '\n' + STUB_SRC
    body = '''
  设 直 为 冒烟bwrap(假BIN, 2000)
  打印("直可用=" + 转字符串(直["可用"]))
  打印("直详情=" + 直["详情"])
  打印("旧口径=" + 转字符串(探测bwrap可用(假BIN)))
  设 忽略设置 为 设探测覆盖(["bwrap": 假bwrap直跑, "landlock": 可用桩], "linux")
  设 探测 为 探测可用后端()
  打印("链后端=" + 探测["后端"])
  设 链bwrap 为 探测["探测结果"][0]
  打印("链可用=" + 转字符串(链bwrap["可用"]))
  打印("链详情=" + 链bwrap["详情"])
'''
    proc = _drive(tmp_path, '_f.light', body, pre=pre)
    _ok(proc, 'F 去重一致')
    kv = _kv(proc.stdout)
    assert kv['直可用'] == 'False' and kv['旧口径'] == 'False', (
        f'同一假二进制两套口径必须一致（都判不可用），实际 {kv}')
    assert kv['链可用'] == 'False', f'链里 bwrap 也必须判不可用，实际 {kv}'
    assert kv['直详情'] == kv['链详情'], (
        '两处详情不一致 ⇒ 冒烟实现被复制成了两份（应一处实现 + 薄委托）：\n'
        f'  直={kv["直详情"]!r}\n  链={kv["链详情"]!r}')
    assert kv['链后端'] == 'landlock'


# --------------------------------------------------------------------------- #
# G. 总预算 3000ms：耗尽即判当前候选不可用，不无限等
# --------------------------------------------------------------------------- #
def test_G_探测总预算耗尽(tmp_path):
    pre = '''
段落 慢桩(超时毫秒):
  time.sleep(1.6)
  返回 ["可用": 假, "详情": "慢桩：超时后判不可用", "弱探测": 假]
'''
    body = '''
  设 忽略设置 为 设探测覆盖(["bwrap": 慢桩, "landlock": 慢桩], "linux")
  设 起 为 time.monotonic()
  设 消息 为 ""
  尝试:
   设 探测 为 探测可用后端()
  捕获 错误:
   设 消息 为 转字符串(错误.消息)
  设 耗时 为 time.monotonic() - 起
  打印("耗时=" + 转字符串(耗时))
  打印("消息=" + 消息)
'''
    proc = _drive(tmp_path, '_g.light', body, pre=pre)
    _ok(proc, 'G 预算')
    kv = _kv(proc.stdout)
    assert '探测预算耗尽' in kv['消息'], (
        f'总预算 3000ms 用尽后剩余候选应记「探测预算耗尽」，实际 {kv["消息"]!r}')
    assert float(kv['耗时']) < 6.0, f'总耗时应受 3000ms 总预算约束，实际 {kv["耗时"]}s'


# --------------------------------------------------------------------------- #
# H. windows-acl 恒可用、不冒烟（Windows 宿主才断言；其他平台 SKIP）
# --------------------------------------------------------------------------- #
def test_H_windows_acl不冒烟(tmp_path):
    if os.name != 'nt':
        print('SKIP: windows-acl 只在 Windows 链上')
        return
    body = '''
  设 探测 为 探测可用后端()
  打印("后端=" + 探测["后端"])
  打印("强度=" + 探测["执行强度"])
  打印("结果条数=" + 转字符串(长度(探测["探测结果"])))
  打印("详情=" + 探测["探测结果"][0]["详情"])
'''
    proc = _drive(tmp_path, '_h.light', body)
    _ok(proc, 'H windows-acl')
    kv = _kv(proc.stdout)
    assert kv['后端'] == 'windows-acl' and kv['强度'] == 'partial'
    assert kv['结果条数'] == '1', f'Windows 链只有 windows-acl 一个候选，实际 {kv}'
    assert '无外部二进制可冒烟' in kv['详情'], (
        f'详情应说明「不冒烟」的理由，实际 {kv["详情"]!r}')
