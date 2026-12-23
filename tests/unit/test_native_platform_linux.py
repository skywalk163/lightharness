# -*- coding: utf-8 -*-
"""T-1249 门禁：Linux x64 原生独立产物实机构建与 E2E 验收。

覆盖（仅在 Linux x64 实机运行；其他平台整模块 skip）：
1. 实机构建：`build_native_release.py --build --platform linux-x64` 真产出
   `lightharness-linux-x64` + `native-release-manifest.json`；校验字节数、
   sha256、静态资源、`.env` 不打包、运行目录；
2. 产物指纹：ELF64 PIE x86-64；`ldd` 仅 libm/libc/loader，不含 libpython；
3. 冒烟：`--help` 退出码 0；`--cli` + `HARNESS_CMD=version` 退出码 0；
   `artifact_dir` 由 `/proc/self/exe` 正确定位（Linux 与 Windows 缺陷不同）；
4. 已知阻断如实登记（详见 `docs/native_build_linux.md`）：
   - `组装注册表` → `注册全部核心工具` → `注册收口工具` 抛
     `NotImplementedError: 变量持有 dict 类型的值，不能作为函数调用（需要函数/段）`；
   - 设 `HARNESS_ROOT` 绕过第一处后，`生产挂载` → `_动态加载.加载为模块`
     在原生腿明确抛 `运行时错误`，进程段错误（RC=139）；
   - Web E2E（`/api/health`、webui 首页 200、mock 流式对话）因此未通过，
     用 `pytest.xfail` 如实标记；缺陷修复后自动转为全链路断言。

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
import tempfile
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

IS_LINUX_X64 = (
    sys.platform.startswith("linux")
    and platform.machine().lower() in ("x86_64", "amd64")
)
# 真实编译一次约 4–5 分钟（89MB IR + clang O0），给单个用例留足余量。
pytestmark = pytest.mark.timeout(1800)

if not IS_LINUX_X64:
    pytest.skip("T-1249 仅 Linux x64 实机验收", allow_module_level=True)

CACHE_ROOT = os.environ.get("LIGHTHARNESS_T1249_CACHE") or os.path.join(
    tempfile.gettempdir(), "lh_linux_t1249_cache")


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


def _clang_candidates():
    out = []
    env = (os.environ.get("LIGHT_CLANG") or "").strip()
    if env:
        out.append(env)
    which = shutil.which("clang")
    if which:
        out.append(which)
    out.extend([
        "/usr/bin/clang",
        "/usr/local/bin/clang",
        # 本机（FreeBSD 15.1 linuxulator）历史任务留下的 clang 15/14 解包目录
        "/tmp/clang15-root/usr/lib/llvm-15/bin/clang",
        "/tmp/clang14-root/usr/lib/llvm-14/bin/clang",
        "/tmp/clang-root/usr/lib/llvm-15/bin/clang",
        "/tmp/clang-root/usr/bin/clang",
    ])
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
        if proc.returncode == 0 and match and int(match.group(1)) >= 14:
            first = [ln.strip() for ln in text.splitlines() if ln.strip()][0]
            return {"path": path, "version": first, "major": int(match.group(1))}
    raise AssertionError("未找到 clang >= 14；候选：%s" % _clang_candidates())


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
                    [sys.executable, BUILD_SCRIPT, "--build", "--platform", "linux-x64",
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

    ldd = subprocess.run(["ldd", exe], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=60)
    assert ldd.returncode == 0, ldd.stderr
    libs = ldd.stdout + ldd.stderr
    assert "libc.so.6" in libs
    assert "libm.so.6" in libs
    assert "libpython" not in libs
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


def test_artifact_dir_resolves_from_proc_self_exe(built, tmp_path):
    """Linux 上未设 HARNESS_ARTIFACT_DIR 时，artifact_dir 应解析为产物所在目录。

    与 Windows 缺陷（回落 cwd→父目录）不同：Linux 走 /proc/self/exe。此处故意
    用 tmp_path 作为 cwd 运行，避免误把 cwd 当产物目录。
    """
    out_dir, _, _, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    proc = subprocess.run([exe, "--cli"], cwd=str(tmp_path), env=_base_env(
        HARNESS_CMD="version", HARNESS_WEB_NO_OPEN="1",
        HARNESS_HOME=str(tmp_path / "home"),
    ), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=90)
    assert proc.returncode == 0, "CLI version rc=%s\n%s" % (
        proc.returncode, proc.stdout[-1000:] + proc.stderr[-1000:])
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("能力清单: ")]
    assert lines, "未打印能力清单：\n%s" % proc.stdout
    summary = json.loads(lines[0].split(": ", 1)[1])
    assert os.path.abspath(summary["artifact_dir"]) == os.path.abspath(str(out_dir))
    assert summary["static_assets"].get("webui") is True


def test_native_registry_blocker_reproduced(built):
    """最小探针复现原生腿阻断：组装注册表 → 注册收口工具 抛 NotImplementedError。

    探针与发布产物使用同一 light 检出、同一 clang 包装、同一 native 搜索路径。
    若该缺陷已修复（探针 rc=0），跳过并提示更新文档与 Web E2E 断言。
    """
    _ = built
    light = _resolve_light_merge()
    clang = _find_clang()
    wrapper = _make_ir_wrapper(clang)
    probe_dir = Path(CACHE_ROOT) / "probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    probe_src = probe_dir / "probe_assemble.light"
    probe_exe = probe_dir / "probe_assemble"
    probe_src.write_text(
        "从 总入口 导入 组装注册表\n"
        "\n"
        "段落 主:\n"
        '  打印 "PROBE1_BEFORE_ASSEMBLE"\n'
        "  设 注册表 为 组装注册表()\n"
        '  打印 "PROBE1_AFTER_ASSEMBLE"\n'
        "\n"
        "主()\n",
        encoding="utf-8",
    )
    for suffix in ("", ".ll", ".o", "_runtime.o"):
        p = Path(str(probe_exe) + suffix)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    code = (
        "import sys\n"
        "sys.path.insert(0, %r)\n"
        "from native_stubs import dual_track as dt\n"
        "paths=[str(x) for x in dt.native_leg_paths(repo=%r, include_gate0=False)]\n"
        "p=dt.compile_native_light(%r, %r, search_paths=paths, optimize_level=0)\n"
        "assert p\n"
    ) % (ROOT, ROOT, str(probe_src), str(probe_exe))
    env = _base_env(LIGHT_MERGE=light, LIGHT_CLANG=wrapper, PYTHONIOENCODING="utf-8")
    build = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=900)
    assert build.returncode == 0 and probe_exe.is_file(), (
        "探针编译失败 rc=%s\n%s" % (
            build.returncode, ((build.stdout or "") + (build.stderr or ""))[-3000:])
    )
    for suffix in (".ll", ".o", "_runtime.o"):
        p = Path(str(probe_exe) + suffix)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

    run = subprocess.run([str(probe_exe)], cwd=str(probe_dir),
                         env=_base_env(HARNESS_HOME=str(probe_dir / "home")),
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=120)
    out = (run.stdout or "") + (run.stderr or "")
    if run.returncode == 0:
        pytest.skip("原生腿 组装注册表 阻断已修复（探针 rc=0）；请更新文档与 Web E2E 断言")
    assert "PROBE1_BEFORE_ASSEMBLE" in out, out[-2000:]
    assert "NotImplementedError" in out, out[-2000:]
    assert "变量持有 dict 类型的值" in out, out[-2000:]
    assert "注册收口工具" in out and "注册全部核心工具" in out, out[-2000:]
    assert "组装注册表" in out, out[-2000:]


def test_native_web_e2e_health_webui_mock(built, tmp_path):
    """独立产物 Web E2E：/api/health、webui 首页 200、mock 大模型流式对话。

    当前被已知原生腿缺陷阻断（组装注册表 → 注册收口工具 NotImplementedError；
    设 HARNESS_ROOT 后生产挂载 → _动态加载 原生腿不可用 → 段错误 RC=139）；
    此处如实 xfail 并附证据。缺陷修复后本用例自动转为全链路断言。
    """
    out_dir, _, _, _ = built
    exe = str(out_dir / ARTIFACT_NAME)
    token = "t1249-e2e-token"
    port_file = tmp_path / "port.txt"
    env = _base_env(
        HARNESS_WEB_MOCK="1",
        HARNESS_WEB_NO_OPEN="1",
        HARNESS_WEB_REPLY="NATIVE-MOCK-OK-1249",
        HARNESS_TOKEN=token,
        HARNESS_PORT_FILE=str(port_file),
        HARNESS_HOME=str(tmp_path / "home"),
        OPENAI_API_KEY="sk-SMOKE-SECRET-1249-DO-NOT-LEAK",
        HARNESS_WEB_LIFETIME="120",
    )
    proc = subprocess.Popen([exe, "--host", "127.0.0.1"], cwd=str(out_dir), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    try:
        deadline = time.time() + 60
        while time.time() < deadline:
            if port_file.is_file() and port_file.read_text(encoding="utf-8").strip():
                break
            if proc.poll() is not None:
                break
            time.sleep(0.2)

        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            assert "能力清单" in out, "服务提前退出且无能力清单输出：rc=%s\n%s" % (
                proc.returncode, out[-2000:])
            if proc.returncode in (-11, -6, 139, 134):
                pytest.xfail(
                    "已知原生腿缺陷（T-1249 登记）：组装注册表 → 注册全部核心工具 → "
                    "注册收口工具 抛 NotImplementedError「变量持有 dict 类型的值，"
                    "不能作为函数调用」；设 HARNESS_ROOT 后 生产挂载 → _动态加载 "
                    "在原生腿明确不可用并触发段错误。RC=%s（能力清单后立即退出，"
                    "未写出端口文件）。详见 docs/native_build_linux.md"
                    % proc.returncode
                )
            pytest.fail("原生产物 Web 模式异常退出：rc=%s\n%s" % (
                proc.returncode, out[-2000:]))

        assert port_file.is_file(), "服务未在 60s 内写出端口文件"
        port = int(port_file.read_text(encoding="utf-8").strip())
        base = "http://127.0.0.1:%d" % port

        # 1) GET /api/health（白名单 GET，无需 token）
        with urllib.request.urlopen(base + "/api/health", timeout=15) as resp:
            assert resp.status == 200
            health_body = resp.read().decode("utf-8")
        health = json.loads(health_body)
        assert health.get("status") == "ok", health
        for field in HEALTH_FIELDS:
            assert field in health, "/api/health 缺少字段：%s" % field
        assert health["version"]
        assert isinstance(health["capabilities"], list) and health["capabilities"]
        assert "sk-" not in health_body and "sk-SMOKE-SECRET-1249-DO-NOT-LEAK" not in health_body
        assert token not in health_body

        # 2) webui 静态首页 200
        with urllib.request.urlopen(base + "/", timeout=15) as resp:
            assert resp.status == 200
            home_html = resp.read().decode("utf-8", "replace")
        assert "<html" in home_html.lower()
        assert "<title>lightharness</title>" in home_html

        # 3) mock 大模型：流式 200 + [DONE]；非流式取回固定回复
        payload = {
            "model": "mock-chat",
            "messages": [{"role": "user", "content": "你好 T-1249 原生产物"}],
            "stream": True,
        }
        req = urllib.request.Request(
            base + "/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Auth-Token": token},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            assert resp.status == 200
            raw = resp.read().decode("utf-8", "replace")
        assert "data:" in raw, "未收到 SSE data 帧：\n%s" % raw[:500]
        assert "[DONE]" in raw, "SSE 未收尾 [DONE]：\n%s" % raw[-1000:]

        payload["stream"] = False
        req = urllib.request.Request(
            base + "/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Auth-Token": token},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            assert resp.status == 200
            body = resp.read().decode("utf-8", "replace")
        assert "NATIVE-MOCK-OK-1249" in body, (
            "mock 非流式回复未命中固定文本：\n%s" % body[:2000])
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


def test_linux_doc_records_evidence_and_blockers(built):
    """文档登记：环境/clang/构建命令/产物 sha256 与字节/冒烟原始输出/阻断证据。"""
    out_dir, manifest, _, _ = built
    assert os.path.isfile(DOC), "缺少 docs/native_build_linux.md"
    text = open(DOC, encoding="utf-8").read()
    for token in (
        "FreeBSD 15.1", "Linux 兼容层", "Ubuntu 22.04", "x86_64",
        "Ubuntu clang version 15.0.7", "LIGHT_MERGE", "LIGHT_CLANG",
        "--platform linux-x64", "--out-dir", "examples/运行Web服务器.light",
        "native-release-manifest.json", "secrets_bundled", "sessions", "data",
        "lightharness-linux-x64", "ELF64", "x86-64", "ldd", "libpython",
        "libc.so.6", "--help", "0.1.5-lh", "/api/health", "status", "version",
        "native_backend", "loop_backend", "tls_backend", "pty_mode",
        "capabilities", "webui", "mock", "流式", "RC=139", "能力清单",
        "NotImplementedError", "变量持有 dict 类型的值", "注册收口工具",
        "组装注册表", "当前目录", "生产挂载", "_动态加载", "原生腿不支持",
        "HARNESS_ROOT", "blocked", "未完成项", "源码腿", "非原生产物",
        "未在独立 Linux 内核", "sha256",
    ):
        assert token in text, "native_build_linux.md 缺少要素：%s" % token
    # 失败必须如实写失败：不得伪报 Web 冒烟通过
    assert "RESULT=PASS" not in text
    assert "Web E2E 未通过" in text or "Web E2E 被阻断" in text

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
    assert item["web_rc"] == 139
    assert item["port_file_written"] is False
    assert item["smoke_status"] == "blocked_native_registry"
    assert "NotImplementedError" in item["blocker"]
    probe = item["blocker_probe"]
    assert probe["rc"] == 1
    assert probe["exception"] == "NotImplementedError"
    assert "注册收口工具" in probe["stack"] and "组装注册表" in probe["stack"]

    assert item["sha256"] in text
    assert str(item["bytes"]) in text
    # 本轮真编译产物的 sha256 自洽（文档指纹是留档构建；重编译以 manifest 为准）
    assert manifest["artifact"]["sha256"] == _sha256_file(str(out_dir / ARTIFACT_NAME))
