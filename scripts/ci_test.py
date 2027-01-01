#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lightharness CI 统一测试入口。

职责：
  1. 检查 pytest 插件能力（pytest.ini 的 addopts 硬依赖，--check-plugins）
  2. 检查 light-merge 编译器可用性（LIGHT_MERGE 环境变量）
  3. 运行 pytest 全量回归（tests/test_回归.py 参数化遍历 examples/*.light）
  4. 运行核心模块冒烟测试（直接调用 运行.py）
  5. 汇总结果，非零退出码表示失败

用法：
    python scripts/ci_test.py                 # 全量
    python scripts/ci_test.py --quick         # 仅 pytest，跳过冒烟
    python scripts/ci_test.py --check-plugins # 只做 pytest 插件能力探针（CI 用）

环境变量：
    LIGHT_MERGE   light-merge 编译器根目录（必须，需包含 src/）
"""
import importlib
import os
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")

# 冒烟测试：核心模块代表性用例
SMOKE_FILES = [
    "examples/test_会话.light",
    "examples/test_代理.light",
    "examples/test_工具.light",
    "examples/test_消息.light",
    "examples/test_流.light",
]

# pytest.ini 的 addopts 硬依赖：`--timeout=60` 来自 pytest-timeout，`-n 4` 来自 pytest-xdist
PLUGIN_MODULES = ("pytest", "xdist", "pytest_timeout")

# 探针用最小用例：只断言 1+1，能起 worker 就算通过
PROBE_CASE = "def test_ci_plugin_probe():\n    assert 1 + 1 == 2\n"


def _log(msg):
    print(f"[CI] {msg}", flush=True)


def _pip(*args):
    """用当前解释器跑 pip，把输出贴出来（装到别的解释器是历史坑之一）。"""
    r = subprocess.run(
        [sys.executable, "-m", "pip", *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    text = ((r.stdout or "") + (r.stderr or "")).strip()
    if text:
        print(text, flush=True)
    return r.returncode


def check_plugins():
    """校验 pytest 插件能力（pytest.ini addopts 硬依赖）。

    T-0893：不再用 `pytest --help | grep '^  -n '` 这种文本匹配——CPython 3.13+ 的
    argparse 帮助格式把短/长选项合并成 `  -n, --numprocesses numprocesses`（3.12 是
    `  -n numprocesses, --numprocesses=numprocesses`），旧 grep 在 3.13+ 上必然假红。
    这里改为真实能力验证：三个包都能 import + 仓库外最小用例实跑 `-n 2 --timeout=5
    --dist loadscope` 且 rc=0。任何一步失败都打印 import 异常与 pip 现状，不允许软化。
    """
    ok = True
    _log("=== pytest 插件能力探针（pytest.ini 的 addopts 硬依赖）===")
    _log(f"Python 可执行文件: {sys.executable}")
    _log(f"Python 版本: {sys.version.split()[0]}")

    for name in PLUGIN_MODULES:
        try:
            mod = importlib.import_module(name)
        except BaseException:  # noqa: BLE001 - 任何 import 失败都要原样带出来
            ok = False
            _log(f"import {name} 失败：")
            print(traceback.format_exc(), flush=True)
            continue
        version = getattr(mod, "__version__", "")
        _log(f"import {name} OK  version={version or '未知'}  path={getattr(mod, '__file__', '')}")

    _log("--- pip show（装在哪个解释器、什么版本）---")
    _pip("show", "pytest", "pytest-xdist", "pytest-timeout")

    # 仓库外临时目录：避开本仓 pytest.ini 的 addopts，避免探针被自身配置污染
    tmpdir = tempfile.mkdtemp(prefix="lh-ci-plugins-")
    case = os.path.join(tmpdir, "test_ci_plugin_probe.py")
    with open(case, "w", encoding="utf-8") as f:
        f.write(PROBE_CASE)

    env = os.environ.copy()
    env.pop("PYTEST_ADDOPTS", None)  # 外部注入的 addopts 不参与探针
    cmd = [sys.executable, "-m", "pytest", "-q", "-n", "2", "--timeout=5",
           "--dist", "loadscope", os.path.basename(case)]
    _log(f"实跑探针: {' '.join(cmd)}  (cwd={tmpdir})")
    try:
        r = subprocess.run(
            cmd, cwd=tmpdir, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=180,
        )
    except subprocess.TimeoutExpired:
        ok = False
        _log("实跑探针超时（>180s）：并行 worker 起不来，pytest.ini 的 -n 4 会在真跑时挂死")
    else:
        tail = ((r.stdout or "") + (r.stderr or "")).strip()
        if tail:
            print(tail, flush=True)
        if r.returncode != 0:
            ok = False
            _log(f"实跑探针失败：退出码={r.returncode}（-n/--timeout/--dist 不可用）")
        else:
            _log("实跑探针通过：-n 2 --timeout=5 --dist loadscope 正常起 worker")

    if not ok:
        _log("[错误] pytest 插件能力不足 → pytest.ini 的 --timeout=60 -n 4 会在真跑时直接报"
             " unrecognized arguments。请按上面的 pip show / import 异常定位："
             "是没装、装到别的解释器，还是版本组合不兼容。")
        _log("  提示：不要再依据 `pytest --help` 里是否有 `  -n ` 判定——Python 3.13+ "
             "的帮助格式变了，唯一可信判据是本探针的实跑结果。")
    return ok


def check_light_merge():
    """检查 light-merge 编译器是否可用。"""
    lm = os.environ.get("LIGHT_MERGE", "")
    if not lm:
        _log("错误: LIGHT_MERGE 环境变量未设置")
        _log("  示例: set LIGHT_MERGE=G:\\dswork\\duan-light-merge\\light-merge")
        return False
    if not os.path.isdir(os.path.join(lm, "src")):
        _log(f"错误: LIGHT_MERGE={lm} 下找不到 src/ 目录")
        return False
    _log(f"light-merge 编译器: {lm}")
    return True


def run_pytest():
    """运行 pytest 全量回归。

    T-1136：用 4 个独立 pytest 进程静态分片（tests/conftest.py 按
    LH_SHARD_COUNT/LH_SHARD_INDEX 做 LPT 均衡，模块整包；test_回归.py 在所有平台
    （含 FreeBSD，T-1332）按条均衡），每片 `-n 0` 串行。原因：pytest-xdist 3.8.0 的
    loadgroup/loadscope 调度器在 worker 超时崩溃/收尾遇到单条工作单元时会卡死
    （worker 预取 nextitem 阻塞，master 等 runtest_protocol_complete），Windows 全量
    回归实测 3h+ 后挂死；独立进程分片无此调度死锁，仍完整跑完全部 3900+ 条用例
    （不 skip/xfail/删减）。

    T-1332 新增：
      - 每片输出分别写日志文件（默认系统临时目录 lh-ci-shards-*，可用 LH_CI_LOG_DIR
        指定），失败时打印日志尾部的失败摘要，避免并行输出交错后丢失 nodeid；
      - 分片共享 LH_SHARD_FAIL_DIR，FreeBSD 全部分片结束后单独复核
        test_env_red_baseline_report（跨片并集），确保台账/回归红判定不因拆片而降级。
    """
    _log(f"=== 运行 pytest 全量回归（最多 4 进程静态分片，按 CPU 核数自适应）===")
    # 上限从 4 提到 8（按 CPU 核数自适应）：4 片时 0.88/Windows 全量实测 1.5~2h，
    # 无法在 hive verify 默认 1800s 与任务 240min 预算内收尾；测试大量时间是子进程
    # 冷启动/等待，超过核数上限会互相抢 CPU。可用 LH_CI_SHARD_COUNT 显式覆盖。
    try:
        env_shards = int(os.environ.get("LH_CI_SHARD_COUNT") or "0")
    except ValueError:
        env_shards = 0
    shard_count = max(1, min(8, env_shards or (os.cpu_count() or 1)))
    t0 = time.time()
    log_dir = os.environ.get("LH_CI_LOG_DIR") or tempfile.mkdtemp(prefix="lh-ci-shards-")
    fail_dir = tempfile.mkdtemp(prefix="lh-ci-fails-")
    os.makedirs(log_dir, exist_ok=True)
    _log(f"分片日志目录: {log_dir}；失败记录目录: {fail_dir}")
    procs = []
    for idx in range(shard_count):
        env = os.environ.copy()
        env["LH_SHARD_COUNT"] = str(shard_count)
        env["LH_SHARD_INDEX"] = str(idx)
        env["LH_SHARD_FAIL_DIR"] = fail_dir
        env.pop("PYTEST_ADDOPTS", None)
        cmd = [
            sys.executable, "-m", "pytest", "tests/", "-q", "--tb=short",
            "-o", "addopts=--timeout=60",
        ]
        log_path = os.path.join(log_dir, f"shard-{idx + 1}.log")
        log_fh = open(log_path, "wb")
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env,
                                stdout=log_fh, stderr=subprocess.STDOUT)
        procs.append((idx, proc, log_fh, log_path))
    ok = True
    for idx, proc, log_fh, log_path in procs:
        rc = proc.wait()
        log_fh.close()
        _log(f"  分片 {idx + 1}/{shard_count} 退出码={rc}  日志={log_path}")
        if rc != 0:
            ok = False
            try:
                with open(log_path, "rb") as fh:
                    tail = fh.read().decode("utf-8", "replace").splitlines()[-25:]
                if tail:
                    print("----- 分片 %d 日志尾部 -----" % (idx + 1), flush=True)
                    print("\n".join(tail), flush=True)
            except OSError:
                pass
    if sys.platform.startswith("freebsd"):
        # 拆片后收尾复核 FreeBSD 环境红台账/回归红报告（读取所有分片失败记录并集）。
        env = os.environ.copy()
        env["LH_SHARD_FAIL_DIR"] = fail_dir
        env.pop("LH_SHARD_COUNT", None)
        env.pop("LH_SHARD_INDEX", None)
        env.pop("PYTEST_ADDOPTS", None)
        cmd = [
            sys.executable, "-m", "pytest", "-q", "--tb=short",
            "-o", "addopts=--timeout=60",
            "tests/test_回归.py::test_env_red_baseline_report",
        ]
        _log("=== FreeBSD 分片后环境红/回归红报告复核 ===")
        r = subprocess.run(cmd, cwd=ROOT, env=env)
        _log(f"环境红报告复核退出码={r.returncode}")
        if r.returncode != 0:
            ok = False
    elapsed = time.time() - t0
    _log(f"pytest 合并退出码={'0' if ok else '非0'}，耗时 {elapsed:.1f}s")
    return ok


def run_judge_selfcheck():
    """运行环境红判据脚本 self-check（廉价，无需 FreeBSD 跑测）。

    对 R80-B/S/C 父提交失败集重放，证明「新增红恒为 0」，校验台账与判据逻辑一致。
    """
    _log("=== 运行环境红判据 self-check ===")
    script = os.path.join(ROOT, "tests", "ci_judge_env_reds.py")
    if not os.path.isfile(script):
        _log(f"  [跳过] 未找到判据脚本 {script}")
        return True
    r = subprocess.run(
        [sys.executable, script, "self-check"],
        cwd=ROOT,
    )
    ok = r.returncode == 0
    _log(f"self-check 退出码={r.returncode}（{'通过' if ok else '失败'}）")
    return ok


def run_notes_check():
    """运行 Agent Notes 门禁检查（T-1824）。违规即失败，不得软化。"""
    _log("=== 运行 Agent Notes 门禁检查 ===")
    script = os.path.join(ROOT, "scripts", "notes_check.py")
    if not os.path.isfile(script):
        _log(f"[错误] 未找到门禁脚本 {script}")
        return False
    r = subprocess.run(
        [sys.executable, script],
        cwd=ROOT,
    )
    ok = r.returncode == 0
    _log(f"notes_check 退出码={r.returncode}（{'通过' if ok else '失败'}）")
    return ok


def run_smoke():
    """运行核心模块冒烟测试。"""
    _log("=== 运行核心模块冒烟测试 ===")
    all_ok = True
    for rel in SMOKE_FILES:
        fpath = os.path.join(ROOT, rel)
        if not os.path.isfile(fpath):
            _log(f"  [跳过] {rel} 不存在")
            continue
        t0 = time.time()
        r = subprocess.run(
            [sys.executable, RUNNER, fpath],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=ROOT, timeout=120,
        )
        elapsed = time.time() - t0
        ok = r.returncode == 0
        status = "通过" if ok else "失败"
        _log(f"  [{status}] {rel} ({elapsed:.1f}s)")
        if not ok:
            all_ok = False
            tail = (r.stdout or "")[-800:] + (r.stderr or "")[-800:]
            if tail.strip():
                print(tail, flush=True)
    return all_ok


def main():
    if "--check-plugins" in sys.argv:
        sys.exit(0 if check_plugins() else 1)

    quick = "--quick" in sys.argv
    print("=" * 60, flush=True)
    print("lightharness CI 测试", flush=True)
    print("=" * 60, flush=True)
    _log(f"项目根目录: {ROOT}")
    _log(f"Python: {sys.version.split()[0]}")
    _log(f"模式: {'快速（仅pytest）' if quick else '全量（pytest + 冒烟）'}")

    if not check_light_merge():
        sys.exit(1)

    results = {}
    results["notes_check"] = run_notes_check()
    results["judge_selfcheck"] = run_judge_selfcheck()
    results["pytest"] = run_pytest()
    if not quick:
        results["smoke"] = run_smoke()

    print()
    print("=" * 60, flush=True)
    _log("=== 结果汇总 ===")
    for name, ok in results.items():
        label = "通过" if ok else "失败"
        _log(f"  {name}: {label}")
    print("=" * 60, flush=True)

    if all(results.values()):
        _log("全部通过")
        sys.exit(0)
    else:
        _log("存在失败")
        sys.exit(1)


if __name__ == "__main__":
    main()