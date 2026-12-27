# -*- coding: utf-8 -*-
"""lightharness 回归门禁：全量 examples 用例 + 缺陷复现套件退出码断言。

用法：
    python -m pytest tests/ -q                # 全量
    python -m pytest tests/ -q -k 会话         # 按关键词过滤

判据约定（与 docs/功能对标/反跑判据.md 一致）：
    - 除「预期红」清单外，所有 examples/*.light 必须 rc==0；
    - 预期红用例（未修复缺陷判据）显式列出，断言 rc!=0；
    - 载体模块（_helper_*）跳过（被其他用例导入，非独立运行）；
    - 平台可移植性欠账（PLATFORM_ENV_DEBT）仅在其不适用的平台上登记为预期红，
      见下方注释——它不是缺陷，是环境能力差异，且登记是自清理的。
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, '运行.py')
EXAMPLES = os.path.join(ROOT, 'examples')


# 载体模块：被其它用例 import，不独立运行
# 第19轮临时挡板清理记录（第20轮收口，2026-09-14）：
#   - test_宿主上下文.light / test_宿主事件.light：词法「`X为` 赋值尾巴」并坏（`设 合并为 {}`）。
#     第20轮任务1（R20）修复 → 从 SKIP 移除，现 rc=0 全绿。
#   - _taskM_integration_r17.light：第17轮集成验证（宿主运行时/上下文/事件/工具/IO/配置 六模块共存，22 断言），
#     第20轮任务3 评估为「有跨模块回归价值的必要测试」（其失败根因即上述 `合并为` 解析错），
#     任务1 修复后实测 rc=0 → 从 SKIP 移除，现作为常规门禁用例。
#   - test_L095.light（HMAC）：第20轮任务2 复核确认与标准 RFC 2104 逐字节一致，
#     第19轮收口登记的 EXPECT_RED「部分修复」系状态滞后 → 从 EXPECT_RED 移除，现 rc=0 全绿。
SKIP = {'_helper_L004.light', '_helper_L007b.light'}

# 预期红（未修复缺陷判据 / 工程层演示）。key=文件名, value=说明
# 注：test_L026.light / test_L032.light 是「修复后绿」确认套件（验证语言缺陷
# L-026/L-032 已修好：排序列表 现为返回新列表的内置、父 可作局部变量），它们
# 设计为 rc==0，故不在 EXPECT_RED 之列。历史上曾误把它们登记为预期红导致门禁
# 假红，已于 2026-08-31 修正（详见 docs/功能对标/语言缺陷账.md L-026/L-032）。
EXPECT_RED = {
    # 第19轮任务3（L-101 / L-143）：`回调`/`作用域` 是保留关键字（FFI / 异步作用域语法占用），
    # 误用作变量名应在编译期明确报错 rc!=0（非静默失败）。这是语言既定行为（非未修复缺陷），
    # 属「工程层演示」预期红；若未来关键字放开为可赋值，rc 会变 0 → 本断言失败，逼你删登记。
    'test_L101.light': 'L-101 回调 是保留关键字，误用作变量名应 rc!=0（明确提示，非静默失败）',
    'test_L143.light': 'L-143 作用域 是保留关键字，误用作变量名应 rc!=0（明确提示，非静默失败）',
    # R70 任务B：同步段落中误用「等待」应报编译期明确错误 rc!=0（非静默失败）。
    # 这是语言既定行为（async/await 语法约束），属「工程层演示」预期红；
    # 若未来放开同步段落中使用等待，rc 会变 0 → 本断言失败，逼你删登记。
    'test_async_await_neg.light': 'R70-B 同步段落中误用「等待」应报编译错误 rc!=0（明确提示，非静默失败）',
    # R71 任务C（G-03/L-161）：无效前缀整数字面量应报编译期明确词法错误 rc!=0（非静默失败）。
    # 正用例见 test_R71_C_数值字面量.light；这里是反向哨兵——若未来词法器把
    # 0xGG/0o9 静默当标识符或截断，rc 会变 0 → 本断言失败，逼你查词法器。
    'test_R71_C_无效十六进制.light': 'R71-C 0xGG 应报「无效十六进制字面量」rc!=0（明确报错，非静默失败）',
    'test_R71_C_无效八进制.light': 'R71-C 0o9 应报「无效八进制字面量」rc!=0（明确报错，非静默失败）',
    # R72 任务B（G-05 解构赋值与多值返回）：解构目标的三种非法形态应在编译期
    # 报明确中文错误 rc!=0（非静默失败）。正用例见 examples/test_R72_B_解构赋值.light
    # （§3/§4 覆盖 *rest 与嵌套分组目标）；这里是反向哨兵——若未来解析器静默接受
    # 双星号 / 空目标表 / `*` 后跟分组，rc 会变 0 → 本断言失败，逼你复核解析器。
    'test_R72_B_双星号.light': 'R72-B 一个目标表只允许一个「*」rest 应 rc!=0（明确报错，非静默失败）',
    'test_R72_B_空目标.light': 'R72-B 解构目标表为空应 rc!=0（改前生成非法残码 ` = [1, 2]`）',
    'test_R72_B_星号非名.light': 'R72-B 「*」后必须跟裸变量名（不能跟分组）应 rc!=0（明确报错，非静默失败）',
    # R72 任务A（L-172 块级作用域）：`令` 声明的块级变量在块外引用应报「名称错误」
    # rc!=0（非静默泄漏）。正用例见 examples/test_R72_A_块级作用域.light；这里是
    # 反向哨兵——若未来块级 mangling 回退成 `设` 式泄漏，rc 会变 0 → 本断言失败，
    # 逼你复核代码生成器作用域栈。
'test_R72_A_块外引用报错.light': 'R72-A 块级变量块外引用应报名称错误 rc!=0（L-172 验收语义）',
    # R73 任务D（G-11 模式匹配完善）：`*` rest 模式只允许出现在列表/元组模式
    # 内部，顶层 `情况 *余:` 应在编译期报明确中文错误 rc!=0（非静默失败）。
    # 正用例见 examples/test_R73_D_模式匹配.light；这里是反向哨兵——若未来
    # parser 静默接受或误发非法 Python（case *rest），rc 会变 0 → 本断言失败，
    # 逼你复核 _parse_match_pattern 的 rest 分支。
    'test_R73_D_顶层星号模式.light': 'R73-D 顶层 `*余` rest 模式应报「只能出现在列表/元组模式内部」rc!=0（明确报错，非静默失败）',
    # 第36轮任务1：R29/R30 两个 CCW 边界死测试已从 examples/ 移入 docs/历史存档/
    # （git mv 保留历史意图可追溯），并从本 EXPECT_RED 与收集范围彻底移除。
    # 背景：两文件设计前提（"CCW 清零后 位与/位或/位非/幂次/除非/应当 仍整词成
    # IDENTIFIER 并可作函数调用"）已被 R30 自身的 CCW 清零（184→0）自推翻——现实里
    # `位与`→`位`+`与`、`幂次`→`幂`+`次`、`除非`→`除`+`非`、`应当`→`应`+`当`（lexer 实证）。
    # 两文件还各含孤立 `捕获` 块缺 `尝试:`、且调用未定义函数名（位与/幂次/记录类型…），
    # 自入库起从未 rc=0、运行期不可恢复。其 token 层钉桩已由
    # tests/test_R29_CCW表分批精简_token.py / tests/test_R30_CCW保留10条通用化_token.py
    # 接手，运行期 .light 边界套件无保留价值。第35轮登记的 EXPECT_RED 止血清因此撤销。
    # test_L095.light（L-095 HMAC）已于第20轮任务2 复核为「与 RFC 2104 逐字节一致」（7 组对拍），
    # 故从 EXPECT_RED 移除（第19轮收口登记的「部分修复」系状态滞后——其观察值 5b94b938… 正是
    # 修复前单轮 PBKDF2 的输出）。现 rc=0，作为常规绿用例受门禁保护。
}

# ── 平台可移植性欠账 ────────────────────────────────────────────────────
# 以下用例依赖 OS 级能力，在 Windows 开发机全绿，但在 FreeBSD CI runner 上红。
# 曾登记 3 条（2026-08-29 CI run 307 实测），已全部修好并清空：
#   test_子进程码.light  exit(3) 被读成 2
#       根因：运行进程走 shell=True，命令串 "python -c exit(3)" 未加引号，
#             POSIX sh 把 ( ) 当元字符 → Syntax error → sh 返回 2，而非 python 的 3。
#             cmd.exe 不把 ( 当元字符，故 Windows 不受影响。
#       修复：给 -c 的参数加引号 → "python -c \"exit(3)\""，两种 shell 都正确。
#   test_沙箱.light      「读根外路径拒绝」护栏未生效
#       根因：用例写死 "C:\\Windows" 当「根外路径」。POSIX 下反斜杠不是分隔符，
#             它只是根下的普通文件名 → 归一化后仍在根内 → 检查读返回真。
#       修复：改用 <根>/..（父目录），归一化后必然在根外，两平台语义一致。
#   test_终端PTY.light   PTY 读到「退出」而非数据
#       根因：用例写死 cmd.exe（FreeBSD 上根本 spawn 不起来），且用 cmd 专有的
#             set /a 1+2，行尾还是 Windows 的 CRLF（sh 会把它读成 "exit\r"）。
#       修复：按平台挑外壳/行尾/算式命令。⚠️ 判定必须用「是否Windows 的否定」——
#             FreeBSD 上 是否Linux() 返回 假（实测），用它会把 FreeBSD 误判成 Windows。
# 三条现均在 Windows 与 FreeBSD 上 rc=0 全绿，故清空本表。
#
# 保留机制本身：日后若再出现平台能力差异，直接往这里登记即可。
# 它仍是「自清理」的——平台上修好后 rc 变 0，「断言 rc != 0」即失败，逼你删登记。
PLATFORM_ENV_DEBT = {}

if not sys.platform.startswith('win'):
    EXPECT_RED.update(PLATFORM_ENV_DEBT)
    # 历史：test_终端PTY.light 曾因 FreeBSD PTY 计时脆弱在 runner 上偶发红，
    # 登记为预期红作临时挡板。2026-08-30 已将测试改为「轮询+累积读取」消除
    # 计时脆弱（见 examples/test_终端PTY.light 的 读至包含 助手），FreeBSD 上
    # 稳定绿，故删除本登记，门禁全量硬判绿（EXPECT_RED 归零，符合
    # 「EXPECT_RED 应保持为空」的验收口径）。详见 docs/问题档案.md。

# 其余全部预期绿；如个别用例基线红且不属于本门禁范围，需在此显式登记
EXPECT_GREEN_EXCEPT = set(EXPECT_RED)


# ── FreeBSD 0.82 门禁「环境红」台账（R81 建账 / R82 路3 脚本化） ─────────────
# 这 8 条红与任何一轮源码改动无关，属 FreeBSD 环境能力差异（真实 socket/PTY/
# 子进程/事件循环/沙箱超时 + flaky）。门禁判据改为「对拍基线，新增红 = 0」，
# 台账内条目不计入回归红。详见 tests/ci_environment_reds.txt 与
# _task3_R82_LH环境红判据脚本化.md。
def _load_env_red_ledger():
    """解析 tests/ci_environment_reds.txt，返回 {文件名: E编号} 映射。

    R127-B：返回值从 set 改为 dict（文件名 → E编号），供 xfail/skip 的
    reason 携带台账编号（junitxml 里可直接辨认命中哪条环境账）。
    """
    ledger = {}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ci_environment_reds.txt')
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as fh:
            for raw in fh:
                s = raw.strip()
                if not s or s.startswith('#'):
                    continue
                parts = raw.split('\t')
                if len(parts) >= 2 and parts[1].strip():
                    ledger[parts[1].strip()] = parts[0].strip()
    return ledger


# 环境红台账文件名集合（跨平台加载；仅 FreeBSD 上真正容忍）
_ENV_RED_LEDGER_MAP = _load_env_red_ledger()
ENV_RED_LEDGER = set(_ENV_RED_LEDGER_MAP)

# 本轮失败且命中 flaky 登记的条目（供报告汇总）
_FLAKY_FAILED = set()


def _load_flaky_registry():
    """解析 tests/flaky_registry.txt，返回 {(文件名, 平台)} 集合（R87-E 建）。

    台账收录「隔离恒绿 + 全量偶发红」的 flaky 用例（证据链见台账内取证记录）。
    门禁「新增红」判据在条目对应平台上豁免这些文件：豁免有据可查，
    未登记文件的失败仍硬判回归红，判据强度不降。
    平台取值与 sys.platform 对齐：windows / freebsd / linux。
    """
    entries = set()
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'flaky_registry.txt')
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as fh:
            for raw in fh:
                s = raw.strip()
                if not s or s.startswith('#'):
                    continue
                parts = raw.split('\t')
                if len(parts) >= 4:
                    entries.add((parts[1].strip(), parts[2].strip()))
    return entries


FLAKY_REGISTRY = _load_flaky_registry()


def _flaky_platform_hit(name):
    """本条用例在当前平台命中 flaky 登记 → 门禁豁免其偶发失败。"""
    plat = {'win32': 'windows'}.get(sys.platform, sys.platform)
    return (name, plat) in FLAKY_REGISTRY


# 本轮实际失败集合（所有平台都记录，供报告核算）
_ALL_FAILED = set()
# 本轮失败且命中环境红台账的条目（仅 FreeBSD 报告用）
_ENV_RED_FAILED = set()


def _record_failure(name, env_red=False):
    """记录一条失败；静态分片时另写共享目录，供分片全部结束后跨片汇总报告。

    T-1332：test_回归 在 FreeBSD 也按条拆分到 4 个独立 pytest 进程后，单进程
    模块级集合只含本片失败；ci_test.py 设置 LH_SHARD_FAIL_DIR 后每片追加
    failed_<idx>.tsv，report 用例读取目录里全部文件得到并集（不降判据强度）。
    """
    _ALL_FAILED.add(name)
    if env_red:
        _ENV_RED_FAILED.add(name)
    report_dir = os.environ.get('LH_SHARD_FAIL_DIR')
    if report_dir:
        try:
            os.makedirs(report_dir, exist_ok=True)
            idx = os.environ.get('LH_SHARD_INDEX', str(os.getpid()))
            path = os.path.join(report_dir, f'failed_{idx}.tsv')
            with open(path, 'a', encoding='utf-8', newline='\n') as fh:
                fh.write(f'{name}\t{1 if env_red else 0}\n')
        except OSError:
            pass


def _collect():
    cases = []
    for f in sorted(glob.glob(os.path.join(EXAMPLES, '*.light'))):
        name = os.path.basename(f)
        if name in SKIP:
            continue
        cases.append((name, f))
    return cases


CASES = _collect()

# 常驻服务用例：程序本身不退出（死循环服务），门禁注入「寿命」环境变量，
# 让其到时走正常停机路径退出 rc=0（而非靠 300s 超时杀进程假红）。
#
# HARNESS_WEB_NO_OPEN 是必须的：examples/运行Web服务器.light 第 19 行自己写着
# 「CI/门禁必须设置」。缺了它在 Windows 上无害（`start "" url` 立即返回），
# 在 Linux 上会走 `xdg-open`，无桌面/无浏览器的机器上卡到 pytest 60s 超时 ——
# 表现成「常驻用例超时」，其实服务早起来了，卡的是开浏览器那一步。
RESIDENT_CASES = {
    '运行Web服务器.light': {'HARNESS_WEB_LIFETIME': '3', 'HARNESS_WEB_NO_OPEN': '1'},
}


def _run(f):
    """在「独立的系统临时目录」里运行单个用例。

    背景（2026-08-31 实测）：若干用例把工作根目录取成 当前目录() 或相对路径，
    例如 tmp_文件测试 / .test_persist_incr / .test_cli_v2 / _taskT10_02_resume。
    默认 cwd 是仓库目录（G: 盘），于是这些目录落在工作区内；而沙箱对「工作区内
    的删除」做 safe-delete 拦截（要求先进回收站），G: 盘没有 $Recycle.Bin，于是
    safe-delete fail-closed 抛错 → 用例 rc!=0，门禁假红 5 条：
        [safe-delete][SAFE_DELETE_FAIL_CLOSED] ... "reason":
        "windows-sandbox-recycle-bin-unavailable"
    把 cwd 换成系统临时目录（C: 盘，有回收站）即可消除假红；副作用全是正面的：
    用例之间互不干扰，且不再往仓库里掉 tmp_文件测试 等残留目录。
    """
    workdir = tempfile.mkdtemp(prefix='lightharness_case_')
    try:
        # 少数用例以「相对路径」引用仓库内的脚本（如 examples/mcp_服务器.py），
        # 因此在隔离 cwd 里补一个 examples/ 目录，把这些 .py 助手脚本拷过去，
        # 保证相对引用照旧可用（这些脚本仅依赖标准库，拷贝即可独立运行）。
        _ex = os.path.join(workdir, 'examples')
        os.makedirs(_ex, exist_ok=True)
        for _py in glob.glob(os.path.join(EXAMPLES, '*.py')):
            shutil.copy2(_py, _ex)
        _env = dict(os.environ)
        _env.update(RESIDENT_CASES.get(os.path.basename(f), {}))
        p = subprocess.run(
            ['python', RUNNER, f],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=300, cwd=workdir, env=_env,
        )
        return p.returncode, (p.stdout or '') + (p.stderr or '')
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


@pytest.mark.parametrize('name,fpath', CASES, ids=[c[0] for c in CASES])
def test_example_exit_code(name, fpath):
    rc, out = _run(fpath)
    if name in EXPECT_RED:
        assert rc != 0, f'{name} 应为红（{EXPECT_RED[name]}），实际 rc=0'
    elif name in ENV_RED_LEDGER and sys.platform.startswith('freebsd'):
        # FreeBSD 0.82 环境红台账条目：容忍（无论本轮绿/红都不算回归）。
        # R127-B：从「不断言 → junitxml 记 passed（静默）」改为显式 xfail/skip：
        #   · 本轮红  → pytest.xfail()：junitxml 记 <skipped type="pytest.xfail">，
        #     与真 passed 可辨（R87-M 曾因静默 passed 导致一次证据无效的销账）。
        #   · 本轮绿 → pytest.skip()：显式标记「台账条目变绿，请复核销账」，
        #     同样可辨；不静默吞掉状态变化。
        # 记录实际失败情况，供 test_env_red_baseline_report 汇总报告。
        # 仅 FreeBSD 启用：Linux/Windows 上台账条目本就绿（走下方 else 硬判绿）。
        eid = _ENV_RED_LEDGER_MAP.get(name, '?')
        if rc != 0:
            _record_failure(name, env_red=True)
            pytest.xfail(f'环境红台账 {eid} FreeBSD 确定性环境红（豁免），rc={rc}')
        else:
            pytest.skip(f'环境红台账 {eid} 本轮 rc=0（变绿，请复核销账）')
        # 台账内条目不计入回归红（上方 xfail/skip 均已结束用例）。
    else:
        # 其它全部预期绿。若失败且不在台账内，即为新增回归红 —— 断言失败并明示。
        if rc != 0:
            _record_failure(name)
        if rc != 0 and _flaky_platform_hit(name):
            # R87-E flaky 登记豁免：本平台登记条目失败不判回归红（不排除偶发
            # 复现，处置与证据链见 tests/flaky_registry.txt 对应条目）。
            # 只豁免登记条目本身；其余失败仍硬判红，判据强度不降。
            _FLAKY_FAILED.add(name)
        elif rc != 0:
            assert rc == 0, (
                f'{name} 应绿，实际 rc={rc}'
                + ('（非环境红台账条目 → 疑似回归）' if name not in ENV_RED_LEDGER else '')
                + f'\n--- 输出尾 ---\n{out[-800:]}'
            )


def test_env_red_baseline_report():
    """FreeBSD 门禁环境红报告：环境账 N 条 / 命中 M 条 / 回归红 K 条。

    判据：回归红（失败但不属于环境红台账）必须 = 0。台账内条目即使失败也容忍
    （在 test_example_exit_code 中已显式 xfail，junitxml 可辨）。
    Windows/Linux 上不启用台账（台账条目本就绿），跳过本用例。
    """
    if not sys.platform.startswith('freebsd'):
        pytest.skip('环境红台账仅 FreeBSD runner 适用（Windows/Linux 上台账条目本就绿）')
    # T-1332：分片模式下合并所有分片写入的失败记录（在 ci_test.py 分片全部结束后复核）。
    report_dir = os.environ.get('LH_SHARD_FAIL_DIR')
    if report_dir and os.path.isdir(report_dir):
        for fn in sorted(os.listdir(report_dir)):
            if not (fn.startswith('failed_') and fn.endswith('.tsv')):
                continue
            try:
                with open(os.path.join(report_dir, fn), encoding='utf-8') as fh:
                    for raw in fh:
                        parts = raw.rstrip('\n').split('\t')
                        if not parts or not parts[0]:
                            continue
                        _ALL_FAILED.add(parts[0])
                        if len(parts) >= 2 and parts[1] == '1':
                            _ENV_RED_FAILED.add(parts[0])
            except OSError:
                continue
    # 回归红 = 本轮失败集合 − 环境红台账 − flaky 登记豁免（R87-E，平台匹配）
    flaky_exempt = {n for n in _ALL_FAILED if _flaky_platform_hit(n)}
    new_reds = _ALL_FAILED - ENV_RED_LEDGER - flaky_exempt
    env_red_count = len(ENV_RED_LEDGER)
    present = _ENV_RED_FAILED
    if flaky_exempt:
        print('  flaky 豁免    : ' + ', '.join(sorted(flaky_exempt)))
    print()
    print('=' * 60)
    print('[环境红报告] FreeBSD 0.82 门禁')
    print(f'  环境账        : {env_red_count} 条')
    print(f'  本轮命中台账  : {len(present)} 条')
    print(f'  回归红(新增红): {len(new_reds)} 条')
    if present:
        print('  命中台账: ' + ', '.join(sorted(present)))
    if new_reds:
        print('  回归红: ' + ', '.join(sorted(new_reds)))
    print('=' * 60)
    assert len(new_reds) == 0, (
        f'检测到 {len(new_reds)} 条回归红（不在环境红台账内）: ' + ', '.join(sorted(new_reds))
    )


def test_expected_red_registered():
    """预期红清单必须都有对应文件，防止登记了不存在的用例。"""
    for name in EXPECT_RED:
        assert os.path.isfile(os.path.join(EXAMPLES, name)), f'预期红登记无文件: {name}'


def test_green_exception_consistent():
    """EXPECT_RED 与 EXPECT_GREEN_EXCEPT 保持一致。"""
    assert set(EXPECT_RED) == EXPECT_GREEN_EXCEPT
