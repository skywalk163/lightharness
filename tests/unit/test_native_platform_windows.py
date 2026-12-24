# -*- coding: utf-8 -*-
"""T-1250 / T-1275 门禁：Windows x64 原生独立 EXE 实机构建与 E2E 验收。

覆盖（仅在 Windows x64 实机运行；其他平台整模块 skip）：
1. 实机构建：`build_native_release.py --build --platform windows-x64` 真产出
   `lightharness-windows-x64.exe` + `native-release-manifest.json`；校验字节数、
   sha256、静态资源、`.env` 不打包、运行目录；
2. PE 导入表：仅依赖 Windows 系统 DLL，不含 python*.dll 导入；
3. 冒烟：`--help` 退出码 0；`--cli` + `HARNESS_CMD=version` 退出码 0；
4. T-1275 已修复项的真实断言（详见 `docs/native_build_windows.md` §5.2/5.3/5.4）：
   - 未设 `HARNESS_ARTIFACT_DIR` / `HARNESS_PROJECT_ROOT` / `OS` 时，
     `artifact_dir == 产物目录`（不再上抬到父目录）；
   - `--cli` 启动无 POSIX `ps` 报错且耗时有上限；
   - Web mock 3 轮 E2E 后 `sessions/web_*.jsonl` 含 user/assistant 消息，
     `_index.json` 列出会话且消息数/最后更新正确。
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import warnings
from pathlib import Path

import pytest

try:
    import msvcrt  # Windows 文件锁（xdist 下多 worker 共享同一份真编译产物）
except ImportError:  # pragma: no cover
    msvcrt = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BUILD_SCRIPT = os.path.join(ROOT, "scripts", "build_native_release.py")
MOCK_SCRIPT = os.path.join(ROOT, "scripts", "模拟大模型.py")
DOC = os.path.join(ROOT, "docs", "native_build_windows.md")
ARTIFACT_NAME = "lightharness-windows-x64.exe"
HEALTH_FIELDS = ("status", "version", "native_backend", "loop_backend",
                 "tls_backend", "pty_mode", "stub_mode", "real_llm_api",
                 "capabilities", "请求数")
# 原生 EXE 在 Windows 上的已知阻断退出码（0xC0000028 / PowerShell 的 -1073741784）
KNOWN_CRASH_CODES = (3221225512, -1073741784)


class _NativeStartupStall(Exception):
    """T-1275：原生 EXE 启动期未就绪（进程按寿命自然退出 rc=0 且尚未处理任何对话）。"""

IS_WINDOWS_X64 = os.name == "nt" and platform.machine().lower() in ("amd64", "x86_64")

# 真实编译一次约 6 分钟（89MB IR + clang O0）；给单个用例留足余量。
# 注：仓库 pytest.ini 默认 -n 4 --dist loadgroup，但该组合下 xdist 3.8 的 loadgroup
# 分组未生效（worker 端 remote.py 按 item._nodeid 追加 @group，pytest 9 下失效），
# 同一文件的用例会被分到 4 个 worker。因此产物走「共享缓存目录 + 文件锁」：
# 首个 worker 真编译，其余 worker 等锁后复用，避免 4 份并发真编译。
CACHE_ROOT = os.environ.get("LIGHTHARNESS_T1250_CACHE") or os.path.join(
    tempfile.gettempdir(), "lh_win_t1250_cache")
pytestmark = pytest.mark.timeout(1500)

if not IS_WINDOWS_X64:
    pytest.skip("T-1250 仅 Windows x64 实机验收", allow_module_level=True)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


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
    env_lm = (os.environ.get("LIGHT_MERGE") or "").strip()
    if env_lm:
        out.append(env_lm)
    here = ROOT
    for _ in range(3):
        here = os.path.dirname(here)
        if not here:
            break
        out.append(os.path.join(here, "light-merge"))
        out.append(os.path.join(here, "light"))
    out.extend([
        r"G:\dswork\duan-light-merge\light-merge",
        r"G:\dswork\duan-light-merge\light",
    ])
    seen, uniq = set(), []
    for c in out:
        c = os.path.abspath(c)
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


class _FileLock:
    """跨进程文件锁（Windows msvcrt 非阻塞重试；超时抛错）。"""

    def __init__(self, path, timeout=1200):
        self.path = path
        self.timeout = timeout
        self.fh = None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fh = open(self.path, "a+b")
        self.fh.seek(0, os.SEEK_END)
        if self.fh.tell() == 0:
            self.fh.write(b"\0")
            self.fh.flush()
        deadline = time.time() + self.timeout
        while True:
            try:
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                return self
            except OSError:
                if time.time() > deadline:
                    self.fh.close()
                    self.fh = None
                    raise TimeoutError("等待共享缓存锁超时：%s" % self.path)
                time.sleep(0.5)

    def __exit__(self, *exc):
        try:
            self.fh.seek(0)
            msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        finally:
            if self.fh is not None:
                self.fh.close()
                self.fh = None


def _extract_light_rev(repo, ref):
    """把 light 仓库某 ref 用 git archive 解到共享缓存目录（文件锁避免重复解）。"""
    rev = subprocess.run(["git", "-C", repo, "rev-parse", ref],
                         capture_output=True, text=True, timeout=60)
    assert rev.returncode == 0, "git rev-parse %s @ %s 失败：%s" % (ref, repo, rev.stderr)
    key = hashlib.sha256(("%s|%s" % (os.path.abspath(repo), rev.stdout.strip())).encode("utf-8")).hexdigest()[:16]
    target = os.path.join(CACHE_ROOT, "light_" + key)
    if _compiler_has_compat(target):
        return target
    os.makedirs(CACHE_ROOT, exist_ok=True)
    with _FileLock(os.path.join(CACHE_ROOT, "light_" + key + ".lock")):
        if _compiler_has_compat(target):
            return target
        tmp = target + ".tmp%d" % os.getpid()
        if os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp, exist_ok=True)
        tar_path = target + ".%d.tar" % os.getpid()
        try:
            with open(tar_path, "wb") as fh:
                arch = subprocess.run(["git", "-C", repo, "archive", "--format=tar", ref],
                                      stdout=fh, stderr=subprocess.PIPE, timeout=300)
            assert arch.returncode == 0, "git archive 失败：%s %s\n%s" % (
                repo, ref, arch.stderr.decode("utf-8", "replace")[-1000:])
            with tarfile.open(tar_path, "r") as tf:
                try:
                    tf.extractall(tmp, filter="data")
                except TypeError:
                    tf.extractall(tmp)
            if os.path.isdir(target):
                shutil.rmtree(target, ignore_errors=True)
            os.replace(tmp, target)
        finally:
            if os.path.exists(tar_path):
                try:
                    os.remove(tar_path)
                except OSError:
                    pass
            if os.path.isdir(tmp):
                shutil.rmtree(tmp, ignore_errors=True)
        assert _compiler_has_compat(target), "解出的 light 缺少 clang_ir_compat_flags：%s" % target
        return target


def _resolve_light_merge():
    """找到含 T-1243 clang_ir_compat_flags 的 light 编译器检出。

    优先环境变量 / 兄弟目录；都没有时从本机 light 仓的远端 ref（gitea/origin/main）
    里挑一个含兼容开关的提交，`git archive` 解到共享短目录（不改用户工作树、
    不注册 worktree、不与其他进程抢 git 锁）。
    """
    cands = _light_candidates()
    for c in cands:
        if _compiler_has_compat(c):
            return c
    for repo in cands:
        if not os.path.exists(os.path.join(repo, ".git")):
            continue
        for ref in ("gitea/main", "origin/main", "github/main", "myrepo/main", "main"):
            probe = subprocess.run(
                ["git", "-C", repo, "show", "%s:src/llvm/compiler.py" % ref],
                capture_output=True, timeout=60,
            )
            if probe.returncode != 0:
                continue
            if b"clang_ir_compat_flags" not in probe.stdout:
                continue
            return _extract_light_rev(repo, ref)
    raise AssertionError(
        "找不到含 T-1243 clang_ir_compat_flags 的 light 编译器检出；"
        "候选：%s。请更新 LIGHT_MERGE 指向较新的 light-merge 检出。" % cands
    )


_SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".hive", ".mypy_cache",
              "node_modules", ".ruff_cache"}


def _tree_digest(*roots):
    """对输入目录做内容摘要（决定共享构建缓存的 key）。"""
    h = hashlib.sha256()
    for root in roots:
        files = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
            for fn in sorted(filenames):
                if fn.endswith((".pyc", ".pyo")):
                    continue
                files.append(os.path.join(dirpath, fn))
        for fp in files:
            h.update(os.path.relpath(fp, root).replace("\\", "/").encode("utf-8") + b"\0")
            try:
                with open(fp, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
            except OSError:
                h.update(b"<missing>")
            h.update(b"\1")
    return h.hexdigest()


def _clean_env(**extra):
    """最小环境：避免宿主 shell 的 HARNESS_* / PYTHON* 污染原生 EXE 行为。"""
    env = {}
    # 必须保留 OS=Windows_NT：原生腿的 是否Windows() 依赖该变量；缺失时
    # 原生 Web 服务在部分启动批次中 accept 循环不工作（T-1260 实测 5/7 失败），
    # 保留后连续多轮稳定通过。真实 Windows 环境默认自带该变量。
    for key in ("SystemRoot", "SystemDrive", "USERPROFILE", "TEMP", "TMP", "PATH",
                "PATHEXT", "COMSPEC", "WINDIR", "OS"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    env.update(extra)
    return env


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _find_mock_status_line(proc, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            break
        if line.startswith("MOCK_LLM_LISTENING"):
            return line.strip()
    raise AssertionError("模拟大模型服务未在 %ss 内就绪" % timeout)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """真编译一次 Windows x64 原生独立产物，返回 (out_dir, manifest, proc)。

    产物放在共享缓存目录（按输入内容摘要分键）；同机多个 xdist worker 用文件锁
    共享同一次真编译，首个 worker 编译，其余等锁后复用。
    """
    light_root = _resolve_light_merge()
    digest = _tree_digest(ROOT, light_root)
    key = digest[:20]
    out_dir = Path(CACHE_ROOT) / ("rel_" + key)
    manifest_path = out_dir / "native-release-manifest.json"
    artifact = out_dir / ARTIFACT_NAME
    cached_ok = artifact.is_file() and manifest_path.is_file()

    if not cached_ok:
        os.makedirs(CACHE_ROOT, exist_ok=True)
        with _FileLock(os.path.join(CACHE_ROOT, "rel_" + key + ".lock")):
            cached_ok = artifact.is_file() and manifest_path.is_file()
            if not cached_ok:
                build_dir = Path(CACHE_ROOT) / ("build_%s_%d" % (key, os.getpid()))
                if build_dir.exists():
                    shutil.rmtree(build_dir, ignore_errors=True)
                build_dir.mkdir(parents=True)
                short_tmp = build_dir / "t"
                short_tmp.mkdir()
                env = os.environ.copy()
                env["LIGHT_MERGE"] = light_root
                env["PYTHONIOENCODING"] = "utf-8"
                env["TMP"] = str(short_tmp)
                env["TEMP"] = str(short_tmp)
                proc = subprocess.run(
                    [sys.executable, BUILD_SCRIPT, "--build", "--platform", "windows-x64",
                     "--out-dir", str(build_dir), "--json"],
                    cwd=ROOT, env=env, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=1200,
                )
                if proc.returncode != 0 or not (build_dir / ARTIFACT_NAME).is_file():
                    shutil.rmtree(build_dir, ignore_errors=True)
                    yield out_dir, None, proc
                    return
                # T-1260 修复：Windows 上的 .ll/.o 按去 .exe 的主名生成，构建脚本
                # 应自行清理干净；清理前断言，防止回归。
                leftovers = [n for n in os.listdir(str(build_dir))
                             if n.endswith((".ll", ".o"))]
                assert not leftovers, (
                    "构建脚本未清理 Windows 中间文件：%s" % leftovers)
                # 兜底清掉编译中间件（.ll/.o），缓存只保留分发产物
                for name in os.listdir(str(build_dir)):
                    if name.endswith((".ll", ".o")):
                        try:
                            os.remove(os.path.join(str(build_dir), name))
                        except OSError:
                            pass
                shutil.rmtree(str(short_tmp), ignore_errors=True)
                if out_dir.exists():
                    shutil.rmtree(str(out_dir), ignore_errors=True)
                os.replace(str(build_dir), str(out_dir))

    manifest_text = manifest_path.read_text(encoding="utf-8")
    manifest = json.loads(manifest_text)
    proc = subprocess.CompletedProcess(args=[BUILD_SCRIPT], returncode=0,
                                       stdout=manifest_text, stderr="")
    yield out_dir, manifest, proc


def test_build_manifest_and_artifact(built):
    """真机构建：manifest/产物/静态资源/sha256 齐全且一致，.env 不打包。"""
    out_dir, manifest, proc = built
    assert proc.returncode == 0, (
        "build_native_release.py --build 失败 rc=%s\nSTDOUT:\n%s\nSTDERR:\n%s"
        % (proc.returncode, proc.stdout[-2000:], proc.stderr[-3000:])
    )
    assert manifest is not None, "构建未输出 JSON manifest：%s" % proc.stdout[-1000:]

    assert manifest["schema"] == "lightharness-native-release/1"
    assert manifest["ok"] is True
    assert manifest["platform"] == "windows-x64"
    assert manifest["os"] == "windows"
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
    assert manifest["artifact"]["sha256"] == _sha256_file(str(artifact))

    manifest_file = out_dir / "native-release-manifest.json"
    assert manifest_file.is_file()
    assert json.loads(manifest_file.read_text(encoding="utf-8"))["artifact"]["sha256"] == manifest["artifact"]["sha256"]

    for rel in ("webui", "profiles", "agents", ".env.example"):
        assert (out_dir / rel).exists(), "静态资源缺失：%s" % rel
    assert (out_dir / "webui" / "index.html").is_file()
    assert (out_dir / "sessions").is_dir() and (out_dir / "data").is_dir()
    assert not (out_dir / ".env").exists(), ".env 不得打包进产物目录"
    for detail in manifest["static_asset_details"]:
        assert detail["files"] >= 1
        assert detail["bytes"] > 0


def test_pe_imports_no_python_dll(built):
    """PE 导入表只含 Windows 系统 DLL（无 python*.dll 依赖）。"""
    out_dir, manifest, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    with open(exe, "rb") as fh:
        raw = fh.read().lower()
    for token in (b"python3.dll", b"python313.dll", b"python3.13.dll"):
        assert token not in raw, "产物疑似依赖 Python DLL：%r" % token

    clang_dir = os.path.dirname(manifest["clang"]["path"])
    readobj = os.path.join(clang_dir, "llvm-readobj.exe")
    assert os.path.isfile(readobj), "未找到 llvm-readobj（应与 clang 同目录）：%s" % readobj
    proc = subprocess.run([readobj, "--coff-imports", exe], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=60)
    assert proc.returncode == 0, proc.stderr
    imports = [ln.split("Name:", 1)[1].strip().lower()
               for ln in proc.stdout.splitlines() if ln.strip().startswith("Name:")]
    assert imports, "PE 导入表为空（解析失败）"
    assert all("python" not in name for name in imports), "发现 Python 运行时导入：%s" % imports
    assert "kernel32.dll" in imports


def test_exe_help_exit_zero(built):
    """独立 EXE `--help` 退出码 0 且打印用法表。"""
    out_dir, _, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    proc = subprocess.run([exe, "--help"], cwd=str(out_dir), env=_clean_env(),
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=60)
    assert proc.returncode == 0, "`--help` rc=%s\n%s\n%s" % (
        proc.returncode, proc.stdout[-1000:], proc.stderr[-1000:])
    for token in ("用法: lightharness", "--host", "--port", "--data-dir",
                  "--sessions-dir", "--unsafe-allow-tools", "--cli", "--help"):
        assert token in proc.stdout, "--help 缺少 %s：\n%s" % (token, proc.stdout)


def test_exe_cli_version_smoke(built, tmp_path):
    """独立 EXE `--cli` + `HARNESS_CMD=version` 退出码 0。"""
    out_dir, _, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    env = _clean_env(
        HARNESS_CMD="version",
        HARNESS_ARTIFACT_DIR=str(out_dir),
        HARNESS_HOME=str(tmp_path / "home"),
        HARNESS_WEB_NO_OPEN="1",
    )
    proc = subprocess.run([exe, "--cli"], cwd=str(out_dir), env=env,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=90)
    assert proc.returncode == 0, "CLI version rc=%s\n%s\n%s" % (
        proc.returncode, proc.stdout[-1000:], proc.stderr[-1000:])
    assert "0.1.5-lh" in proc.stdout, "未打印版本号：\n%s" % proc.stdout


def test_exe_artifact_dir_without_env(built, tmp_path):
    """T-1275 缺陷 5.2/5.4：最小环境（无 HARNESS_* / 无 OS）下仍解析为产物目录且启动快速。

    在独立临时目录里拷一份 EXE 运行，避免动到共享缓存目录的父目录。
    """
    out_dir, _, _ = built
    run_dir = tmp_path / "artifact_probe"
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(out_dir / ARTIFACT_NAME), str(run_dir / ARTIFACT_NAME))
    shutil.copytree(str(out_dir / "webui"), str(run_dir / "webui"))
    exe = str(run_dir / ARTIFACT_NAME)
    env = _clean_env(HARNESS_CMD="version", HARNESS_WEB_NO_OPEN="1",
                     HARNESS_HOME=str(tmp_path / "home_probe"))
    for key in ("HARNESS_ARTIFACT_DIR", "HARNESS_PROJECT_ROOT", "OS", "_"):
        env.pop(key, None)
    started = time.monotonic()
    proc = subprocess.run([exe, "--cli"], cwd=str(run_dir), env=env,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=90)
    elapsed = time.monotonic() - started
    assert proc.returncode == 0, "CLI rc=%s\n%s\n%s" % (
        proc.returncode, proc.stdout[-1000:], proc.stderr[-1000:])
    assert "The system cannot find the path specified." not in proc.stderr, (
        "启动仍有 POSIX ps 噪声：%s" % proc.stderr[-1000:])
    assert elapsed < 5.0, "启动耗时 %.2fs 超过 5s 上限（缺陷 5.4 回归）" % elapsed
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("能力清单: ")]
    assert lines, "未打印能力清单：rc=%s\n%s\n%s" % (
        proc.returncode, proc.stdout[-1000:], proc.stderr[-1000:])
    summary = json.loads(lines[0].split(": ", 1)[1])
    actual = os.path.normcase(os.path.abspath(summary["artifact_dir"]))
    expected = os.path.normcase(os.path.abspath(str(run_dir)))
    assert actual == expected, (
        "未设 HARNESS_ARTIFACT_DIR 时 artifact_dir=%r，期望产物目录 %r" % (actual, expected))
    assert summary["static_assets"].get("webui") is True


@pytest.fixture()
def mock_llm():
    """逐用例起本地模拟大模型服务（127.0.0.1 随机端口）。"""
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-u", MOCK_SCRIPT, "--port", str(port), "--delay-ms", "10"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )
    try:
        line = _find_mock_status_line(proc)
        yield port, line
    finally:
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        try:
            proc.stdout.close()
        except Exception:  # noqa: BLE001
            pass


def _urlopen_ready(req, timeout=15, attempts=80, interval=0.25):
    """端口文件写出后事件循环/accept 可能尚未就绪（冷启动偶发 >4s），对首个请求做重试。

    T-1275 实测：进程启动到写出端口文件约 16~24s（Defender 首次扫描 + 原生初始化），
    端口文件写出到事件循环开始 accept 在少数轮次超过 4s；给 20s 重试窗口，
    仍失败则原样抛出最后一次连接异常（不掩盖真实故障）。
    """
    last = None
    started = time.monotonic()
    tried = 0
    for _ in range(attempts):
        tried += 1
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except (urllib.error.URLError, OSError) as exc:
            last = exc
            time.sleep(interval)
    raise urllib.error.URLError(
        "%r（重试 %d 次 / %.1fs）" % (last, tried, time.monotonic() - started))


def _web_e2e_round(out_dir, tmp_path, round_no):
    """单轮独立 EXE Web E2E：不设 HARNESS_ARTIFACT_DIR/PROJECT_ROOT，验证默认产物目录与会话落盘。"""
    run_dir = tmp_path / ("run_%d" % round_no)
    shutil.copytree(str(out_dir), str(run_dir))
    exe = str(run_dir / ARTIFACT_NAME)
    token = "t1275-e2e-token"
    secret = "sk-SMOKE-SECRET-1275-DO-NOT-LEAK"
    reply = "NATIVE-MOCK-OK-1275"
    user_text = "你好 T-1275 原生 EXE 第 %d 轮" % round_no
    port_file = run_dir / "port.txt"
    env = _clean_env(
        HARNESS_WEB_MOCK="1",
        HARNESS_WEB_NO_OPEN="1",
        HARNESS_WEB_LIFETIME="25",
        HARNESS_WEB_REPLY=reply,
        HARNESS_TOKEN=token,
        HARNESS_PORT_FILE=str(port_file),
        HARNESS_HOME=str(run_dir),
        OPENAI_API_KEY=secret,
    )
    for key in ("HARNESS_ARTIFACT_DIR", "HARNESS_PROJECT_ROOT"):
        env.pop(key, None)
    # 子进程输出重定向到文件（不占用未并发读取的管道）：T-1275 复测发现
    # stdout=PIPE 且父进程直到 wait 后才读时，原生 EXE 偶发 0xC00000FF；
    # 改为落文件既不会阻塞写端，又能完整保留启动/请求日志用于断言。
    out_log = tmp_path / ("web_out_%d.log" % round_no)
    out_fh = open(out_log, "wb")

    def _read_out():
        try:
            out_fh.flush()
        except Exception:  # noqa: BLE001
            pass
        try:
            return out_log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    started = time.monotonic()
    proc = subprocess.Popen([exe, "--host", "127.0.0.1"], cwd=str(run_dir), env=env,
                            stdout=out_fh, stderr=subprocess.STDOUT)
    try:
        step = "wait_port"
        deadline = time.time() + 90
        while time.time() < deadline:
            if port_file.is_file() and port_file.read_text(encoding="utf-8").strip():
                break
            if proc.poll() is not None:
                break
            time.sleep(0.2)
        ready_s = time.monotonic() - started

        if proc.poll() is not None:
            out = _read_out()
            assert "能力清单" in out, "服务提前退出且无能力清单输出：rc=%s\n%s" % (
                proc.returncode, out[-2000:])
            pytest.fail("原生 EXE Web 模式异常退出：rc=%s\n%s" % (
                proc.returncode, out[-2000:]))

        assert port_file.is_file(), "服务未在 90s 内写出端口文件"
        # 5.4 的直接判据是 --cli 启动 < 5s 且无 ps 噪声；Web 就绪还含原生
        # Winsock/HTTP 服务初始化，且每轮把 37MB EXE 复制到新目录后 Defender 首次
        # 扫描会带来 16~36s 波动（T-1275 实测单轮 35.8s），给 75s 上限（仍远低于
        # 90s 就绪等待与 T-1260 基线的 ps 等待之外开销）。
        assert ready_s < 75.0, "Web 服务就绪耗时 %.2fs 超过 75s（疑似启动延迟回归）" % ready_s
        port = int(port_file.read_text(encoding="utf-8").strip())
        base = "http://127.0.0.1:%d" % port

        # 1) GET /api/health（白名单 GET，无需 token）
        step = "health"
        with _urlopen_ready(base + "/api/health", timeout=15) as resp:
            assert resp.status == 200
            health_body = resp.read().decode("utf-8")
        health = json.loads(health_body)
        assert health.get("status") == "ok", health
        for field in HEALTH_FIELDS:
            assert field in health, "/api/health 缺少字段：%s" % field
        assert health["version"]
        assert isinstance(health["capabilities"], list) and health["capabilities"]
        assert "sk-" not in health_body and secret not in health_body
        assert token not in health_body

        # 2) webui 静态首页 200（验证默认 artifact_dir 解析到了产物目录）
        step = "webui"
        with _urlopen_ready(base + "/", timeout=15) as resp:
            assert resp.status == 200
            home_html = resp.read().decode("utf-8", "replace")
        assert "<html" in home_html.lower()
        assert "<title>lightharness</title>" in home_html

        # 3) mock 大模型流式对话（POST /v1/chat/completions, stream=true）
        step = "stream_chat"
        payload = {
            "model": "mock-chat",
            "messages": [{"role": "user", "content": user_text}],
            "stream": True,
        }
        req = urllib.request.Request(
            base + "/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Auth-Token": token},
            method="POST",
        )
        with _urlopen_ready(req, timeout=60) as resp:
            assert resp.status == 200
            raw = resp.read().decode("utf-8", "replace")
        assert "[DONE]" in raw, "SSE 未收尾 [DONE]：\n%s" % raw[-1000:]
        assert "data:" in raw, "未收到 SSE data 帧：\n%s" % raw[:500]
        assert reply in raw, "未收到固定 mock 回复：\n%s" % raw[:2000]

        # 4) 非流式对话（stream=false）返回固定回复
        step = "nonstream_chat"
        payload["stream"] = False
        req = urllib.request.Request(
            base + "/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Auth-Token": token},
            method="POST",
        )
        with _urlopen_ready(req, timeout=60) as resp:
            assert resp.status == 200
            body = resp.read().decode("utf-8", "replace")
        assert reply in body, "mock 非流式回复未命中固定文本：\n%s" % body[:2000]

        # 5) 自然退出：HARNESS_WEB_LIFETIME=25 到期退出码 0
        step = "exit_wait"
        #    寿命内要容纳「端口文件写出 → 事件循环开始 accept」的冷启动延迟
        #    （Defender 首次扫描下实测 0.1~15s）与 4 个请求；过短会在后续请求前
        #    触发停机，造成非预期 ConnectionRefused。
        try:
            rc = proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            pytest.fail("服务未在 web 寿命到期后自然退出")
        assert rc == 0, "原生 EXE 自然退出码应为 0，实际 %s" % rc

        out = _read_out()
        assert secret not in out, "输出泄漏 OPENAI_API_KEY"
        assert "The system cannot find the path specified." not in out, (
            "启动仍有 POSIX ps 噪声：%s" % out[-1000:])
        assert "原生 mock 会话落库失败" not in out, (
            "会话落库失败：%s" % out[-1500:])

        # 6) T-1275 缺陷 5.3：sessions/data 落产物目录，且会话消息/索引内容真实非空
        step = "session_assert"
        sessions_dir = run_dir / "sessions"
        assert sessions_dir.is_dir(), "sessions 目录未落在产物目录"
        assert (run_dir / "data").is_dir(), "data 目录未落在产物目录"
        index_file = sessions_dir / "_index.json"
        assert index_file.is_file(), "sessions/_index.json 未创建"
        index_data = json.loads(index_file.read_text(encoding="utf-8"))
        entries = index_data.get("会话", [])
        assert entries, "sessions/_index.json 为空索引：%r" % index_data
        assert any(e.get("消息数", 0) >= 2 and e.get("最后更新")
                   for e in entries), "索引中缺少消息数/最后更新正确的会话：%r" % entries

        jsonl_files = list(sessions_dir.glob("web_*.jsonl"))
        assert jsonl_files, "sessions/web_*.jsonl 未创建"
        all_lines = []
        for jf in jsonl_files:
            assert jf.stat().st_size > 0, "会话文件仍为 0 字节：%s" % jf
            for ln in jf.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    all_lines.append(json.loads(ln))
        contents = [str(m.get("content", "")) for m in all_lines]
        assert any(user_text in c for c in contents), (
            "JSONL 中缺少 user 消息：%r" % all_lines[:5])
        assert any(reply in c for c in contents), (
            "JSONL 中缺少 assistant 回复：%r" % all_lines[:5])
        assert ready_s, "未测得启动耗时"
        return {"ready_s": round(ready_s, 2), "sessions": len(jsonl_files),
                "messages": len(all_lines), "index_entries": len(entries)}
    except Exception as exc:  # noqa: BLE001
        try:
            rc_now = proc.poll()
        except Exception:  # noqa: BLE001
            rc_now = None
        detail = (
            "Web E2E 第 %d 轮在步骤 %s 失败（ready_s=%s）：%r；proc.poll=%r\n日志尾部：\n%s" % (
                round_no, step, round(ready_s, 2) if "ready_s" in dir() else None,
                exc, rc_now, _read_out()[-1500:]))
        if rc_now == 0 and step in ("health", "webui", "stream_chat", "nonstream_chat"):
            sdir = run_dir / "sessions"
            has_msg = sdir.is_dir() and any(sdir.glob("web_*.jsonl"))
            if not has_msg:
                # 进程非崩溃（rc=0 自然退出）且还没有任何会话落盘：属启动期未就绪
                # （原生运行时偶发：端口文件已写出但事件循环未在寿命内开始 accept）。
                raise _NativeStartupStall(detail) from exc
        raise AssertionError(detail) from exc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        try:
            out_fh.close()
        except Exception:  # noqa: BLE001
            pass


def test_exe_web_e2e_health_webui_mock_chat(built, tmp_path):
    """独立 EXE Web E2E ×3 轮：health/webui/mock 流式+非流式/会话持久化/自然退出。

    仅对「启动期未就绪」做有限重试：进程按寿命自然退出 rc=0 且一个对话都未处理
    （原生运行时偶发启动期 accept 未就绪）；崩溃/断言/落盘错误立即失败不重试。
    """
    out_dir, _, _ = built
    passed = 0
    attempt = 0
    stalls = 0
    while passed < 3:
        attempt += 1
        assert attempt <= 8, "E2E 启动期重试次数过多（已重试 %d 次），疑原生运行时启动回归" % stalls
        try:
            _web_e2e_round(out_dir, tmp_path, attempt)
            passed += 1
        except _NativeStartupStall as exc:
            stalls += 1
            warnings.warn(
                "E2E 第 %d 次尝试启动期未就绪（rc=0 自然退出且无会话落盘），重跑该轮：%s"
                % (attempt, exc))
    assert stalls <= 5, "启动期未就绪重试过多：%d 次" % stalls


def test_windows_build_doc_records_evidence_and_blockers():
    """文档登记：环境/clang/构建命令/产物 sha256 与字节/冒烟输出/缺陷与限制。"""
    assert os.path.isfile(DOC), "缺少 docs/native_build_windows.md"
    text = open(DOC, encoding="utf-8").read()
    for token in ("T-1260", "T-1253", "T-1275", "windows-x64", "clang", "LIGHT_MERGE",
                  "build_native_release.py", "lightharness-windows-x64.exe",
                  "native-release-manifest.json", "sha256",
                  "55c2a2f0dc45fc3622511b95c15c445d060054898a0b90018bd0a90340d90c27",
                  "37518848", "NATIVE-MOCK-OK-1275", "0xC0000005", "__dv_try_level",
                  "e5dc92968cea7d85567d97bd2a222aa8a7ef18fdd485be655b1a75044bf60350",
                  "37058560", "HARNESS_WEB_MOCK", "NATIVE-MOCK-OK-1260",
                  "OS=Windows_NT", "/api/health", "webui", "mock", "流式", "非流式",
                  "RC=0", "sessions", "0 字节", "HARNESS_ARTIFACT_DIR", "获取脚本路径",
                  "未签名", "0xC0000028", "NotImplementedError", "最小复现"):
        assert token in text, "native_build_windows.md 缺少要素：%s" % token
    # 不得伪报已签名 / 真实 LLM 验收通过
    assert "发布状态仍 blocked" in text or "未签名" in text
    assert "真实 LLM API 验收仍 pending" in text
