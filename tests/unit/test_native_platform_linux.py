# -*- coding: utf-8 -*-
"""T-1249/T-1260/T-1274 门禁：Linux x64 原生独立产物实机构建与 E2E 验收。

覆盖（仅在 Linux x86-64 实机 / FreeBSD linuxulator 运行；其他平台整模块 skip）：
1. 实机构建：`build_native_release.py --build --platform linux-x64` 真产出
   `lightharness-linux-x64` + `native-release-manifest.json`；校验字节数、sha256、
   静态资源、`.env` 不打包；
2. 产物指纹：ELF64 PIE x86-64；动态依赖仅 libm/libc/loader，不含 libpython；
3. 冒烟：`--help` 退出码 0；`--cli` + `HARNESS_CMD=version` 退出码 0；
   `artifact_dir` 由 `/proc/self/exe` 正确定位；
4. T-1260 已知阻断如实登记（详见 `docs/native_build_linux.md`）：
   - T-1253 已解除旧的 `组装注册表 NotImplementedError` 与 `RC=139`；
   - 但 T-1260 换机复测在真实 Linux 内核与 FreeBSD linuxulator 均复现：端口文件已写出，
     `/api/health`、webui、mock 流式/非流式可在崩溃前返回 200，进程随后以
     SIGSEGV RC=-11 退出（不发请求也会在端口文件写出后约 0.07s 崩溃）；
   - T-1274 已定位根因：light 编译器 codegen 在 `尝试` 块内 `返回` 时不发射
     `dv_try_pop`，全局 try 栈泄漏（`文件系统.文件存在` 每次返回 真 泄漏 1 层）；
     accept 循环每轮经 `选择器.是否愿等读 → errno.EAGAIN → errno.是达尔文或BSD →
     文件存在` 泄漏 1 层，try 栈深度累积到 15 后 `dv_try_push()` 返回 NULL 后 `setjmp(NULL)` 触发
     SIGSEGV（原猜测的 `新建选择器()/探测就绪()` selectors 后端只是崩溃点，不是根因）；
   - 根因在 light-merge 仓，超出本仓允许路径，用 `pytest.xfail` 如实标记；
     最小 `.light` 复现见本文件 `test_light_try_return_inside_try_min_repro`
     与 `docs/native_build_linux.md` §4.6；缺陷修复后自动转为全链路断言。

仓库不提交二进制；本门禁默认在共享缓存目录真编译一次（按 light/lightharness
提交与 clang 版本分键），xdist 多 worker 用文件锁复用同一次构建。
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BUILD_SCRIPT = os.path.join(ROOT, "scripts", "build_native_release.py")
DOC = os.path.join(ROOT, "docs", "native_build_linux.md")
ARTIFACT_NAME = "lightharness-linux-x64"
MANIFEST_NAME = "native-release-manifest.json"
HEALTH_FIELDS = ("status", "version", "native_backend", "loop_backend",
                 "tls_backend", "pty_mode", "stub_mode", "real_llm_api",
                 "capabilities", "请求数")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
EVIDENCE_BEGIN = "<!-- NATIVE_LINUX_EVIDENCE_BEGIN -->"
EVIDENCE_END = "<!-- NATIVE_LINUX_EVIDENCE_END -->"

HOST_MACHINE = platform.machine().lower()
# 本机可能是 FreeBSD 15.1 的 Linux 兼容层：sys.platform 为 freebsd，但内核可直接
# 执行 Linux x86-64 ELF。门禁用 Linux 侧 Python 驱动构建，用 FreeBSD readelf 核对。
IS_LINUX_X64 = HOST_MACHINE in ("x86_64", "amd64") and (
    sys.platform.startswith("linux") or sys.platform.startswith("freebsd")
)
pytestmark = pytest.mark.timeout(1800)

if not IS_LINUX_X64:
    pytest.skip("T-1249 仅 Linux x86-64 实机（含 FreeBSD linuxulator）验收",
                allow_module_level=True)

# 共享 home 下的缓存：hive verify 由 FreeBSD Python 执行，构建由 Linux Python 执行，
# 两者必须看到同一份路径（linuxulator 与 FreeBSD 侧的 /tmp 不是同一命名空间）。
CACHE_ROOT = os.environ.get("LIGHTHARNESS_T1249_CACHE") or os.path.join(
    os.path.expanduser("~"), ".hive", "t1249-cache")


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _base_env(**extra):
    """最小环境：去掉宿主注入的 LD_LIBRARY_PATH。

    本机 box-agent 运行时的 libstdc++ 缺 GLIBCXX_3.4.29/30，会让 clang 15 直接
    起不来；产物本身只链 libc/libm，不依赖该路径。
    """
    env = {}
    for key in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TMP", "TEMP"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    env.pop("LD_LIBRARY_PATH", None)
    env.update(extra)
    return env


def _linux_python():
    """选一个报告 linux/x86_64 的 Python 驱动构建。

    hive 的 verify 由 FreeBSD 原生 Python 执行；build_native_release.py 会按
    platform.system() 校验目标平台，必须用 Linux 侧解释器。优先共享 home 下的
    box-agent 托管 Python。
    """
    cands = []
    env = (os.environ.get("LIGHTHARNESS_LINUX_PYTHON") or "").strip()
    if env:
        cands.append(env)
    cands.extend([
        "/home/skywalk/.box-agent/box-agent-runtime/runtime/python/bin/python3",
        "/usr/bin/python3",
        shutil.which("python3") or "",
        sys.executable,
    ])
    probe = ("import sys,platform;"
             "print(sys.platform,platform.system(),platform.machine())")
    for cand in cands:
        if not cand or not os.path.isfile(cand):
            continue
        try:
            proc = subprocess.run([cand, "-c", probe], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace",
                                  env=_base_env(), timeout=30)
        except Exception:  # noqa: BLE001
            continue
        parts = (proc.stdout or "").split()
        if (proc.returncode == 0 and len(parts) >= 3
                and parts[0].startswith("linux")
                and parts[2].lower() in ("x86_64", "amd64")):
            return cand
    return sys.executable


LINUX_PYTHON = _linux_python()
# FreeBSD 侧 verify 若连 Linux Python 都 exec 不了，就不具备构建/运行 Linux 产物的
# 能力；此时跳过构建类用例，只保留文档证据用例（避免整模块 skip 导致 pytest exit 5）。
CAN_RUN_LINUX_ARTIFACT = (
    sys.platform.startswith("linux") or LINUX_PYTHON != sys.executable
)


def _clang_candidates():
    out = []
    env = (os.environ.get("LIGHT_CLANG") or "").strip()
    if env:
        out.append(env)
    out.extend([
        # 共享 home 下的 clang 15.0.7 副本：FreeBSD 侧 verify 与 Linux 侧构建都能看到
        "/home/skywalk/.hive/t1249-clang15/usr/lib/llvm-15/bin/clang",
        # 本机历史任务留下的 clang 15/14 解包目录（Linux /tmp）
        "/tmp/clang15-root/usr/lib/llvm-15/bin/clang",
        "/tmp/clang14-root/usr/lib/llvm-14/bin/clang",
        "/tmp/clang-root/usr/lib/llvm-15/bin/clang",
        "/tmp/clang-root/usr/bin/clang",
    ])
    which = shutil.which("clang")
    if which:
        out.append(which)
    # FreeBSD 基础系统自带 clang 会编译出 FreeBSD 目标，排在 Linux clang 之后，
    # 并在 _find_clang 里用 -dumpmachine 过滤掉。
    out.extend(["/usr/bin/clang", "/usr/local/bin/clang"])
    seen, uniq = set(), []
    for cand in out:
        real = os.path.realpath(cand)
        if real not in seen and os.path.isfile(real):
            seen.add(real)
            uniq.append(real)
    return uniq


def _find_clang():
    for path in _clang_candidates():
        proc = subprocess.run(
            [path, "--version"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", env=_base_env(), timeout=30,
        )
        text = (proc.stdout or "") + (proc.stderr or "")
        match = re.search(r"(?:Apple clang version|clang version)\s+(\d+)", text)
        if not (proc.returncode == 0 and match and int(match.group(1)) >= 14):
            continue
        dump = subprocess.run([path, "-dumpmachine"], capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env=_base_env(), timeout=30)
        target = ((dump.stdout or "") + (dump.stderr or "")).strip().lower()
        if "linux" not in target:
            continue
        first = [ln.strip() for ln in text.splitlines() if ln.strip()][0]
        return {"path": path, "version": first,
                "major": int(match.group(1)), "target": target}
    raise AssertionError("未找到可产出 Linux 目标的 clang >= 14；候选：%s" % _clang_candidates())


def _make_ir_wrapper(clang):
    """clang 15.0.7 仍不默认 opaque pointer，IR 编译需显式 `-mllvm -opaque-pointers`。

    该参数只加在 IR（`-x ir` / `*.ll`）调用上；C 前端不加。clang >= 16 默认
    opaque pointer，直接返回真实路径。
    """
    if clang["major"] >= 16:
        return clang["path"]
    wrapper_dir = os.path.join(CACHE_ROOT, "wrappers")
    os.makedirs(wrapper_dir, exist_ok=True)
    wrapper = os.path.join(wrapper_dir, "clang%d-ir-opaque.sh" % clang["major"])
    real = shlex.quote(clang["path"])
    body = (
        "#!/bin/sh\n"
        'if [ "$1" = "--version" ] || [ "$1" = "-v" ]; then\n'
        '  exec %s "$@"\n'
        "fi\n"
        "is_ir=0\n"
        'for arg in "$@"; do\n'
        '  case "$arg" in ir|*.ll) is_ir=1 ;; esac\n'
        "done\n"
        'if [ "$is_ir" = "1" ]; then\n'
        '  exec %s -mllvm -opaque-pointers "$@"\n'
        "fi\n"
        'exec %s "$@"\n'
    ) % (real, real, real)
    with open(wrapper, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    os.chmod(wrapper, 0o755)
    return wrapper


def _compiler_has_compat(root):
    compiler = os.path.join(root, "src", "llvm", "compiler.py")
    if not os.path.isfile(compiler):
        return False
    try:
        text = open(compiler, encoding="utf-8", errors="replace").read()
    except OSError:
        return False
    return "clang_ir_compat_flags" in text


def _light_candidates():
    out = []
    env = (os.environ.get("LIGHT_MERGE") or "").strip()
    if env:
        out.append(env)
    here = ROOT
    for _ in range(4):
        here = os.path.dirname(here)
        if not here:
            break
        out.append(os.path.join(here, "light"))
        out.append(os.path.join(here, "light-merge"))
    # 本机既有检出（worktree 不在 dswork 下时兄弟目录探测不到）
    out.append("/home/skywalk/dswork/light")
    out.append("/home/skywalk/dswork/light-merge")
    seen, uniq = set(), []
    for cand in out:
        real = os.path.abspath(cand)
        if real not in seen:
            seen.add(real)
            uniq.append(real)
    return uniq


def _resolve_light_merge():
    cands = _light_candidates()
    for cand in cands:
        if _compiler_has_compat(cand):
            return os.path.abspath(cand)
    raise AssertionError(
        "找不到含 T-1243 clang_ir_compat_flags 的 light 编译器检出；"
        "候选：%s。请更新 LIGHT_MERGE 指向较新的 light-merge 检出。" % cands
    )


def _git_head(path):
    proc = subprocess.run(["git", "-C", path, "rev-parse", "HEAD"],
                          capture_output=True, text=True, timeout=30)
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _cache_key(light, clang):
    h = hashlib.sha256()
    for part in (_git_head(ROOT), _git_head(light), clang["version"],
                 _sha256_file(BUILD_SCRIPT)):
        h.update(part.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:20]


class _Flock:
    """跨进程文件锁（POSIX fcntl.flock；超时抛错）。"""

    def __init__(self, path, timeout=1500):
        self.path = path
        self.timeout = timeout
        self.fh = None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fh = open(self.path, "a+b")
        deadline = time.time() + self.timeout
        while True:
            try:
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() > deadline:
                    self.fh.close()
                    self.fh = None
                    raise TimeoutError("等待共享构建锁超时：%s" % self.path)
                time.sleep(0.5)

    def __exit__(self, *exc):
        try:
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        finally:
            if self.fh is not None:
                self.fh.close()
                self.fh = None


@pytest.fixture(scope="module")
def built():
    """真编译一次 Linux x64 原生独立产物，返回 (out_dir, manifest, proc, log)。"""
    if not CAN_RUN_LINUX_ARTIFACT:
        pytest.skip("FreeBSD 侧无法 exec Linux Python/ELF；构建与 E2E 已在 Linux 侧"
                    "执行，证据见 docs/native_build_linux.md")
    light = _resolve_light_merge()
    clang = _find_clang()
    wrapper = _make_ir_wrapper(clang)
    key = _cache_key(light, clang)
    out_dir = Path(CACHE_ROOT) / ("rel_" + key)
    manifest_path = out_dir / MANIFEST_NAME
    artifact = out_dir / ARTIFACT_NAME
    build_log = ""

    if not (artifact.is_file() and manifest_path.is_file()):
        os.makedirs(CACHE_ROOT, exist_ok=True)
        with _Flock(os.path.join(CACHE_ROOT, "rel_" + key + ".lock")):
            if not (artifact.is_file() and manifest_path.is_file()):
                build_dir = Path(CACHE_ROOT) / ("build_%s_%d" % (key, os.getpid()))
                shutil.rmtree(str(build_dir), ignore_errors=True)
                build_dir.mkdir(parents=True)
                env = _base_env(LIGHT_MERGE=light, LIGHT_CLANG=wrapper,
                                PYTHONIOENCODING="utf-8")
                proc = subprocess.run(
                    [LINUX_PYTHON, BUILD_SCRIPT, "--build", "--platform", "linux-x64",
                     "--out-dir", str(build_dir), "--json"],
                    cwd=ROOT, env=env, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=1500,
                )
                build_log = (proc.stdout or "") + (proc.stderr or "")
                if proc.returncode != 0 or not (build_dir / ARTIFACT_NAME).is_file():
                    shutil.rmtree(str(build_dir), ignore_errors=True)
                    yield out_dir, None, proc, build_log
                    return
                for name in os.listdir(str(build_dir)):
                    if name.endswith((".ll", ".o")):
                        try:
                            os.remove(os.path.join(str(build_dir), name))
                        except OSError:
                            pass
                shutil.rmtree(str(out_dir), ignore_errors=True)
                os.replace(str(build_dir), str(out_dir))

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ok_proc = subprocess.CompletedProcess(args=[BUILD_SCRIPT], returncode=0,
                                          stdout=build_log, stderr="")
    yield out_dir, manifest, ok_proc, build_log


def _evidence(text):
    start = text.find(EVIDENCE_BEGIN)
    end = text.find(EVIDENCE_END)
    assert start != -1 and end != -1 and end > start, "缺少证据 JSON 区块标记"
    block = text[start:end]
    match = re.search(r"```json\s*(\{.*?\})\s*```", block, re.S)
    assert match, "证据区块缺少 json 代码围栏"
    return json.loads(match.group(1))


def test_build_manifest_and_artifact(built):
    """真机构建：manifest/产物/静态资源/sha256 齐全且一致，.env 不打包。"""
    out_dir, manifest, proc, log = built
    assert proc.returncode == 0, (
        "build_native_release.py --build 失败 rc=%s\n%s" % (proc.returncode, log[-4000:])
    )
    assert manifest is not None, "构建未输出 JSON manifest：%s" % log[-2000:]

    assert manifest["schema"] == "lightharness-native-release/1"
    assert manifest["ok"] is True
    assert manifest["platform"] == "linux-x64"
    assert manifest["os"] == "linux"
    assert manifest["arch"] == "x64"
    assert manifest["entry"] == "examples/运行Web服务器.light"
    assert manifest["backend"] == "light-native"
    assert manifest["secrets_bundled"] is False
    assert manifest["runtime_dirs"] == ["sessions", "data"]
    assert manifest["clang"]["major"] >= 14
    assert manifest["light_merge"]

    artifact = out_dir / ARTIFACT_NAME
    assert artifact.is_file(), "未产出 %s" % ARTIFACT_NAME
    assert manifest["artifact"]["path"] == ARTIFACT_NAME
    assert manifest["artifact"]["bytes"] == os.path.getsize(str(artifact))
    assert manifest["artifact"]["bytes"] > 1_000_000
    # 产物 sha256 可复算：现场重算必须与 manifest 一致
    assert manifest["artifact"]["sha256"] == _sha256_file(str(artifact))

    manifest_file = out_dir / MANIFEST_NAME
    assert manifest_file.is_file()
    assert json.loads(manifest_file.read_text(encoding="utf-8"))["artifact"]["sha256"] == \
        manifest["artifact"]["sha256"]

    for rel in ("webui", "profiles", "agents", ".env.example"):
        assert (out_dir / rel).exists(), "静态资源缺失：%s" % rel
    assert (out_dir / "webui" / "index.html").is_file()
    assert (out_dir / "sessions").is_dir() and (out_dir / "data").is_dir()
    assert not (out_dir / ".env").exists(), ".env 不得打包进产物目录"
    for detail in manifest["static_asset_details"]:
        assert detail["files"] >= 1
        assert detail["bytes"] > 0


def test_artifact_is_linux_elf_without_libpython(built):
    """产物是 ELF64 x86-64 PIE，动态依赖只有 libm/libc/loader，无 libpython。"""
    out_dir, _, _, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    header = subprocess.run(["readelf", "-h", exe], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=60)
    assert header.returncode == 0, header.stderr
    assert "ELF64" in header.stdout
    # readelf 中文环境输出 “Advanced Micro Devices X86-64”，按大小写不敏感核对
    assert "x86-64" in header.stdout.lower()
    assert "DYN" in header.stdout

    # 不用 ldd：FreeBSD 侧 verify 时 ldd 不认 Linux ELF；readelf -d 的 NEEDED
    # 条目在 Linux/FreeBSD 两种 readelf 下都能读到。
    dynamic = subprocess.run(["readelf", "-d", exe], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=60)
    assert dynamic.returncode == 0, dynamic.stderr
    needed = dynamic.stdout + dynamic.stderr
    assert "libc.so.6" in needed
    assert "libm.so.6" in needed
    assert "libpython" not in needed
    with open(exe, "rb") as fh:
        assert b"libpython" not in fh.read()


def test_help_exit_zero(built):
    """独立产物 `--help` 退出码 0 且打印用法表。"""
    out_dir, _, _, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    proc = subprocess.run([exe, "--help"], cwd=str(out_dir), env=_base_env(),
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=60)
    assert proc.returncode == 0, "`--help` rc=%s\n%s\n%s" % (
        proc.returncode, proc.stdout[-1000:], proc.stderr[-1000:])
    for token in ("用法: lightharness", "--host", "--port", "--data-dir",
                  "--sessions-dir", "--unsafe-allow-tools", "--cli", "--help"):
        assert token in proc.stdout, "--help 缺少 %s：\n%s" % (token, proc.stdout)


def test_cli_version_smoke(built):
    """独立产物 `--cli` + `HARNESS_CMD=version` 退出码 0。"""
    out_dir, _, _, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    proc = subprocess.run([exe, "--cli"], cwd=str(out_dir), env=_base_env(
        HARNESS_CMD="version", HARNESS_WEB_NO_OPEN="1",
    ), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=90)
    assert proc.returncode == 0, "CLI version rc=%s\n%s\n%s" % (
        proc.returncode, proc.stdout[-1000:], proc.stderr[-1000:])
    assert "0.1.5-lh" in proc.stdout, "未打印版本号：\n%s" % proc.stdout


def test_artifact_dir_resolves_from_proc_self_exe(built):
    """Linux 上未设 HARNESS_ARTIFACT_DIR 时，artifact_dir 应解析为产物所在目录。

    与 Windows 缺陷（回落 cwd→父目录）不同：Linux 走 /proc/self/exe。此处故意
    用另一个共享目录作为 cwd 运行，避免误把 cwd 当产物目录。
    """
    out_dir, _, _, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    run_dir = Path(CACHE_ROOT) / ("artifact_dir_probe_%d" % os.getpid())
    run_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([exe, "--cli"], cwd=str(run_dir), env=_base_env(
        HARNESS_CMD="version", HARNESS_WEB_NO_OPEN="1",
        HARNESS_HOME=str(run_dir / "home"),
    ), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=90)
    assert proc.returncode == 0, "CLI version rc=%s\n%s" % (
        proc.returncode, proc.stdout[-1000:] + proc.stderr[-1000:])
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("能力清单: ")]
    assert lines, "未打印能力清单：\n%s" % proc.stdout
    summary = json.loads(lines[0].split(": ", 1)[1])
    assert os.path.abspath(summary["artifact_dir"]) == os.path.abspath(str(out_dir))
    assert summary["static_assets"].get("webui") is True


MIN_TRY_RETURN_INSIDE_SOURCE = '''段落 返回在尝试里(值):
  尝试:
    返回 值
  捕获 异常 e:
    返回 假

段落 主():
  设 i 为 0
  当 i < 20:
    设 r 为 返回在尝试里(真)
    设 i 为 i + 1
  打印("OK")
  返回 0
'''

MIN_TRY_RETURN_OUTSIDE_SOURCE = '''段落 返回在尝试外(值):
  设 结果 为 假
  尝试:
    设 结果 为 值
  捕获 异常 e:
    设 结果 为 假
  返回 结果

段落 主():
  设 i 为 0
  当 i < 20:
    设 r 为 返回在尝试外(真)
    设 i 为 i + 1
  打印("OK")
  返回 0
'''


def _compile_min_light(source_text, work_dir, name):
    """用 light 编译器真编译一段最小 .light（无导入），返回可执行文件路径。"""
    light = _resolve_light_merge()
    clang = _find_clang()
    wrapper = _make_ir_wrapper(clang)
    src = os.path.join(str(work_dir), name + ".light")
    out_base = os.path.join(str(work_dir), name)
    with open(src, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(source_text)
    driver = (
        "import sys\n"
        "sys.path.insert(0, %r)\n"
        "from src.llvm.compiler import compile_light_typed\n"
        "print(compile_light_typed(%r, %r, optimize_level=0))\n"
    ) % (light, src, out_base)
    env = _base_env(LIGHT_MERGE=light, LIGHT_CLANG=wrapper, PYTHONIOENCODING="utf-8")
    proc = subprocess.run(
        [LINUX_PYTHON, "-c", driver], cwd=str(work_dir), env=env,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=600,
    )
    assert proc.returncode == 0, (
        "最小 .light 复现编译失败 rc=%s\n%s\n%s"
        % (proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    )
    exe = out_base + (".exe" if os.name == "nt" else "")
    assert os.path.isfile(exe), "最小复现未产出可执行文件：%s" % exe
    return exe


def _run_min_light(exe):
    return subprocess.run(
        [exe], capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=30, env=_base_env(),
    )


def test_light_try_return_outside_try_min_repro_passes(tmp_path):
    """对照：`返回` 在 `尝试` 之外时，20 次调用正常输出 OK、rc=0。

    证明 T-1274 的最小复现缺陷只出现在「`尝试` 块内 `返回`」这一形态，不是
    `.light` 语法本身或调用循环的问题。
    """
    if not CAN_RUN_LINUX_ARTIFACT:
        pytest.skip("无法 exec Linux 产物")
    exe = _compile_min_light(MIN_TRY_RETURN_OUTSIDE_SOURCE, tmp_path, "min_try_ok")
    proc = _run_min_light(exe)
    assert proc.returncode == 0, (
        "对照程序异常退出 rc=%s\nstdout=%s\nstderr=%s"
        % (proc.returncode, proc.stdout[-1000:], proc.stderr[-1000:])
    )
    assert "OK" in proc.stdout


@pytest.mark.xfail(
    reason="T-1274 已定位到 light 编译器 codegen 缺陷：`尝试` 块内 `返回` 未发射 "
           "dv_try_pop，全局 try 栈每调用泄漏 1 层，第 16 次 dv_try_push() 返回 NULL 后 "
           "setjmp(NULL) SIGSEGV；修复需在 light 仓另开任务（本仓允许路径改不到编译器）",
    strict=False,
)
def test_light_try_return_inside_try_min_repro(tmp_path):
    """最小 `.light` 复现：`尝试` 块内 `返回` 泄漏 try 栈 → 20 次调用内 SIGSEGV。

    当前预期 xfail（进程 rc=-11）；light 修复后自动转为 XPASS/通过。
    证据与根因说明见 `docs/native_build_linux.md` §4.6。
    """
    if not CAN_RUN_LINUX_ARTIFACT:
        pytest.skip("无法 exec Linux 产物")
    exe = _compile_min_light(MIN_TRY_RETURN_INSIDE_SOURCE, tmp_path, "min_try_bug")
    proc = _run_min_light(exe)
    assert proc.returncode == 0, (
        "light 编译器 try-return 泄漏复现：rc=%s（SIGSEGV=-11）；"
        "见 docs/native_build_linux.md §4.6" % proc.returncode
    )


def test_native_web_e2e_health_webui_mock(built):
    """独立产物 Web E2E：/api/health、webui 首页 200、mock 流式/非流式对话。

    T-1260 换机复测：T-1253 已解除旧 registry/RC=139 阻断，但 Linux 原生腿在
    端口文件写出后约 0.07~0.2s 或首批请求后 SIGSEGV RC=-11（真实 Linux 内核与
    FreeBSD Linuxulator 均复现，不发请求也可复现）。T-1274 已定位根因为 light
    编译器 `尝试` 块内 `返回` 未发射 `dv_try_pop` 的 try 栈泄漏（详见
    docs/native_build_linux.md §4.6），因此以 xfail 如实标记并附证据；
    若后续 light 修复该缺陷，本用例自动转为全链路断言。
    """
    out_dir, _, _, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    token = "t1260-e2e-token"
    reply = "NATIVE-MOCK-OK-1260"
    run_dir = Path(CACHE_ROOT) / ("web_e2e_t1260_%d" % os.getpid())
    shutil.rmtree(str(run_dir), ignore_errors=True)
    shutil.copytree(str(out_dir), str(run_dir))
    port_file = run_dir / "port.txt"
    env = _base_env(
        HARNESS_WEB_MOCK="1",
        HARNESS_WEB_NO_OPEN="1",
        HARNESS_WEB_REPLY=reply,
        HARNESS_TOKEN=token,
        HARNESS_PORT_FILE=str(port_file),
        HARNESS_HOME=str(run_dir),
        OPENAI_API_KEY="sk-SMOKE-SECRET-1260-DO-NOT-LEAK",
        HARNESS_WEB_LIFETIME="8",
    )
    proc = subprocess.Popen([exe, "--host", "127.0.0.1"], cwd=str(run_dir), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    try:
        deadline = time.time() + 60
        while time.time() < deadline:
            if port_file.is_file() and port_file.read_text(encoding="utf-8").strip():
                break
            if proc.poll() is not None:
                break
            time.sleep(0.05)

        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            if proc.returncode in (-11, -6, 139, 134):
                pytest.xfail(
                    "T-1260 登记 / T-1274 定位根因的 Linux 原生腿崩溃：端口文件前后 "
                    "SIGSEGV rc=%s（light 编译器 try 栈泄漏）；详见 "
                    "docs/native_build_linux.md §4.6" % proc.returncode
                )
            pytest.fail("原生产物 Web 模式异常退出：rc=%s\n%s" % (
                proc.returncode, out[-2000:]))

        assert port_file.is_file(), "服务未在 60s 内写出端口文件"
        port = int(port_file.read_text(encoding="utf-8").strip())
        base = "http://127.0.0.1:%d" % port
        try:
            # 1) GET /api/health
            with urllib.request.urlopen(base + "/api/health", timeout=15) as resp:
                assert resp.status == 200
                health_body = resp.read().decode("utf-8")
            health = json.loads(health_body)
            assert health.get("status") == "ok", health
            for field in HEALTH_FIELDS:
                assert field in health, "/api/health 缺少字段：%s" % field
            assert "sk-" not in health_body and token not in health_body

            # 2) webui 静态首页 200
            with urllib.request.urlopen(base + "/", timeout=15) as resp:
                assert resp.status == 200
                home_html = resp.read().decode("utf-8", "replace")
            assert "<title>lightharness</title>" in home_html

            # 3) mock 流式：200 + [DONE] + 固定回复
            payload = {
                "model": "mock-chat",
                "messages": [{"role": "user", "content": "你好 T-1260 Linux"}],
                "stream": True,
            }
            req = urllib.request.Request(
                base + "/v1/chat/completions",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Auth-Token": token},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                assert resp.status == 200
                raw = resp.read().decode("utf-8", "replace")
            assert "[DONE]" in raw and reply in raw

            # 4) mock 非流式：200 + 固定回复
            payload["stream"] = False
            req = urllib.request.Request(
                base + "/v1/chat/completions",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Auth-Token": token},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                assert resp.status == 200
                body = resp.read().decode("utf-8", "replace")
            assert reply in body
        except Exception as exc:  # noqa: BLE001
            # T-1274：进程崩溃与请求失败之间有竞态——连接被拒时进程可能刚崩、
            # proc.poll() 尚未反映退出码。先给进程最多 10s 收尾，再按崩溃码判 xfail。
            rc_now = proc.poll()
            if rc_now is None:
                try:
                    rc_now = proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    rc_now = None
            if rc_now in (-11, -6, 139, 134):
                pytest.xfail(
                    "T-1260 登记 / T-1274 定位根因的 Linux 原生腿崩溃：请求阶段 %s，"
                    "进程 rc=%s（light 编译器 try 栈泄漏）；详见 "
                    "docs/native_build_linux.md §4.6" % (type(exc).__name__, rc_now)
                )
            raise

        try:
            rc = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pytest.fail("服务未在 web 寿命到期后自然退出")
        if rc in (-11, -6, 139, 134):
            pytest.xfail(
                "T-1260 登记 / T-1274 定位根因的 Linux 原生腿崩溃：请求已返回 200，"
                "但进程以 SIGSEGV rc=%s 退出而非自然退出 RC=0（light 编译器 try 栈泄漏）；"
                "详见 docs/native_build_linux.md §4.6" % rc
            )
        assert rc == 0, "自然退出码应为 0，实际 %s" % rc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        try:
            if proc.stdout:
                proc.stdout.close()
        except Exception:  # noqa: BLE001
            pass


def test_linux_doc_records_evidence_and_blockers():
    """文档登记：环境/clang/构建命令/产物 sha256 与字节/冒烟结果/当前阻断证据。"""
    assert os.path.isfile(DOC), "缺少 docs/native_build_linux.md"
    text = open(DOC, encoding="utf-8").read()
    for token in (
        "T-1260", "T-1274", "FreeBSD 15.1", "Linux 兼容层", "Ubuntu 22.04", "x86_64",
        "云主机", "真实 Linux 内核", "Linux 6.6.95",
        "Ubuntu clang version 15.0.7", "LIGHT_MERGE", "LIGHT_CLANG",
        "--platform linux-x64", "--out-dir", "examples/运行Web服务器.light",
        "native-release-manifest.json", "secrets_bundled", "sessions", "data",
        "lightharness-linux-x64", "ELF64", "x86-64", "ldd", "libpython",
        "libc.so.6", "--help", "0.1.5-lh", "/api/health", "status", "version",
        "native_backend", "loop_backend", "tls_backend", "pty_mode",
        "capabilities", "webui", "mock", "流式", "能力清单",
        "SIGSEGV", "RC=-11", "新建选择器", "探测就绪", "selectors",
        "dv_try_pop", "dv_try_push", "setjmp", "MAX_TRY_DEPTH",
        "文件存在", "是达尔文或BSD",
        "a50da3fcc9f09328dfaef9a1d0c3ebefe75cf6815939a6ab8b88063d357a5fc6",
        "T-1249", "当前目录", "生产挂载", "_动态加载", "RC=139",
        "blocked", "未完成项", "未签名", "sha256",
    ):
        assert token in text, "native_build_linux.md 缺少要素：%s" % token
    # 不得伪报 Web E2E 通过
    assert "RESULT=PASS" not in text
    assert "Web E2E 仍被原生腿 Linux 专属崩溃阻断" in text
    assert "不伪报通过" in text

    evidence = _evidence(text)
    assert "linux-x64" in evidence, "证据缺少 linux-x64"
    item = evidence["linux-x64"]
    assert item["artifact"] == ARTIFACT_NAME
    assert SHA256_RE.match(item["sha256"]), "sha256 非法：%r" % item["sha256"]
    assert isinstance(item["bytes"], int) and item["bytes"] > 1_000_000
    assert "ELF64" in item["file"] and "x86-64" in item["file"]
    assert item["ldd"], "缺少 ldd 记录"
    assert all("libpython" not in lib for lib in item["ldd"])
    assert any("libc.so.6" in lib for lib in item["ldd"])
    assert item["help_rc"] == 0
    assert item["cli_version_rc"] == 0
    assert item["web_port_file_written"] is True
    assert item["web_health_rc"] == 200
    assert item["web_rc"] == -11
    assert item["smoke_status"] == "blocked_light_try_return_leak_sigsegv"
    assert "T-1274" in item["blocker"] and "SIGSEGV" in item["blocker"]
    assert "dv_try_pop" in item["blocker"]
    assert item["t1274_try_level_at_crash"] == 15
    assert item["t1274_min_repro_rc"] == -11
    assert "dv_try_pop" in item["t1274_root_cause"]
    assert item["sha256"] in text
    assert str(item["bytes"]) in text
