# -*- coding: utf-8 -*-
"""T-1131：lightharness stdlib/src 导入契约 + 双实现导出漂移全量门禁。

目标：T-1130 修复「信号.py 缺 发送组信号」「外部命令.light 从 time 导入 sleep_ms」
「总入口.light 从 errno 导入 是视窗」后，把同类问题固化为自动门禁：

1. 静态契约 `_check_import_contract`：
   - 扫描全部顶层 `stdlib/*.light` 与 `src/*.light` 的顶层 `从 X 导入 ...`；
   - 支持逗号/中文逗号/顿号/空白分隔多名字，支持《》与传统行尾 `。；`；
   - 双实现模块（同名 .py + .light）要求被导入名在 **Python 腿可导入符号** 与
     **.light 导出清单/定义/再导出符号** 中都存在；
   - 宿主标准库目标（time/errno/sys/os/inspect...）用真实 import 校验属性存在；
     `re` 的 `re_*` 是编译器重写别名（生成 `_light_re`），仅该前缀显式放行；
   - 目标解析顺序对齐 `运行.py` 导入钩子 `[src, stdlib, stdlib/lightpub]`，
     同目录同名优先（例：src/重试.light 优先于 stdlib/重试.light）。
2. 双实现导出一致性：`stdlib/X.light` 有 `导出` 声明时，声明名必须都在
   `stdlib/X.py` 可导入符号中；`X.py` 若定义 `__all__`，声明名也必须在 `__all__`；
   `__all__` 自身列出的名字必须真实存在。
3. Python 腿全量冒烟：子进程按实际 `运行._setup_paths()` 逐个导入全部顶层
   `stdlib/*.light` 模块（91 个）及核心 `src/` 入口模块；记录 BEGIN 模块名，
   整体超时或失败时能定位到具体模块。
4. 用合成夹具自检扫描器本身能捕获三类回归形态，避免门禁空转。

范围豁免（显式记录，不静默跳过）：
- `stdlib/分布式/`：子目录不在 `运行.py` 默认 sys.path；其依赖的 `节点网络` 等
  模块未随仓提供，属非默认历史分布式目录，不属于顶层 stdlib/src 导入契约。
- `stdlib/lightpub/`：作为按需插件/外部依赖搜索路径参与解析，但其子目录文件
  不按顶层模块逐个扫描。
- 函数体内的缩进导入（如 `沙箱探测.light` 的 `尝试: 导入 resource`）可跨平台
  懒加载/捕获，静态契约只约束模块顶层导入。
"""
from __future__ import annotations

import ast
import importlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SEARCH_RELATIVE = ("src", "stdlib", "stdlib/lightpub")
EXCLUDED_SCOPE = {
    "stdlib/分布式": "非默认 sys.path 子目录；节点网络等依赖未随仓提供，历史分布式目录",
    "stdlib/lightpub": "按需插件/外部依赖搜索目录，不按顶层模块逐个扫描其子目录文件",
}
_RE_ALIAS_PREFIX = "re_"


def _strip_comment(line: str) -> str:
    return line.split("#", 1)[0]


def _parse_from_imports(path: Path):
    """解析 .light 顶层 `从 X 导入 ...`，返回 [(lineno, module, [names])]。"""
    out = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        raw = _strip_comment(line)
        if not raw.strip() or raw[0].isspace():
            continue
        s = raw.strip()
        if not s.startswith("从 "):
            continue
        m = re.match(r"^从\s*[《]?([^\s《》]+)[》]?\s+导入\s+(.+?)[。;]?\s*$", s)
        if not m:
            raise AssertionError(f"无法解析导入语句 {path.name}:{lineno}: {s}")
        mod = m.group(1).strip("《》")
        part = m.group(2).strip().rstrip("。;")
        part = part.replace("《", " ").replace("》", " ").replace("，", ",").replace("、", ",")
        tokens = [t.strip().rstrip("。;") for t in re.split(r"[\s,]+", part) if t.strip().rstrip("。;")]
        names = []
        i = 0
        while i < len(tokens):
            if tokens[i] == "为":
                # 兼容 `旧名 为 本地名` 形态：被导入名是前一个 token（已加入）
                i += 2
                continue
            names.append(tokens[i])
            i += 1
        out.append((lineno, mod, names))
    return out


def _light_symbols(path: Path):
    """返回 (声明导出名集合, 全部可见符号集合)。"""
    declared = set()
    symbols = set()
    # `.light` 顶层 `从 X 导入` 的名字会进入模块全局，可被上层模块再导入
    for _lineno, _mod, names in _parse_from_imports(path):
        symbols.update(names)
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        raw = _strip_comment(line).rstrip()
        if not raw.strip() or raw[0].isspace():
            continue
        st = raw.strip()
        if st.startswith("导出"):
            part = st[2:].strip().rstrip("。;").replace("《", " ").replace("》", " ")
            part = part.replace("，", ",").replace("、", ",")
            tokens = [t.strip().rstrip("。;") for t in re.split(r"[\s,]+", part) if t.strip().rstrip("。;")]
            i = 0
            while i < len(tokens):
                if i + 1 < len(tokens) and tokens[i + 1] == "为":
                    i += 3
                    continue
                declared.add(tokens[i])
                i += 1
        m = re.match(r"^(?:异步\s+)?(?:段落|类)\s+([^\s(（:：]+)", st)
        if m:
            symbols.add(m.group(1))
        m2 = re.match(r"^(?:设|属性|常量)\s+([^\s=]+)", st)
        if m2:
            symbols.add(m2.group(1))
    return declared, (declared | symbols)


def _py_symbols(path: Path):
    """静态 AST 收集 Python 模块顶层符号与 __all__，返回 (可导入名集合, __all__集合)。"""
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    names = set()
    all_names = set()

    def scan(body):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Name):
                        names.add(t.id)
                    elif isinstance(t, (ast.Tuple, ast.List)):
                        for el in t.elts:
                            if isinstance(el, ast.Name):
                                names.add(el.id)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for a in node.names:
                    names.add(a.asname or a.name.split(".")[0])
            elif isinstance(node, ast.If):
                scan(node.body)
                scan(node.orelse)
            elif isinstance(node, ast.Try):
                scan(node.body)
                scan(node.orelse)
                scan(node.finalbody)
                for h in node.handlers:
                    scan(h.body)
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                scan(node.body)
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                scan(node.body)
                scan(node.orelse)

    scan(tree.body)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            val = node.value
            if isinstance(val, (ast.List, ast.Tuple)):
                for el in val.elts:
                    if isinstance(el, ast.Constant) and isinstance(el.value, str):
                        all_names.add(el.value)
    return (names | all_names), all_names


def _resolve_module(root: Path, mod: str):
    """按 运行.py 导入钩子顺序解析项目模块，返回 (py_path|None, light_path|None)。"""
    for rel in SEARCH_RELATIVE:
        d = root / rel
        py = d / f"{mod}.py"
        li = d / f"{mod}.light"
        if py.exists() or li.exists():
            return (py if py.exists() else None, li if li.exists() else None)
    return None, None


def _check_import_contract(root: Path = ROOT):
    """扫描顶层 stdlib/src .light 的导入契约，返回失败描述列表（空=全部通过）。"""
    failures = []
    files = sorted((root / "stdlib").glob("*.light")) + sorted((root / "src").glob("*.light"))
    py_cache = {}
    light_cache = {}
    host_cache = {}

    for path in files:
        rel = path.relative_to(root).as_posix()
        for lineno, mod, names in _parse_from_imports(path):
            py_path, light_path = _resolve_module(root, mod)
            if py_path or light_path:
                if py_path is not None:
                    key = str(py_path)
                    if key not in py_cache:
                        py_cache[key] = _py_symbols(py_path)
                    py_names, _py_all = py_cache[key]
                    for n in names:
                        if n not in py_names:
                            failures.append(
                                f"{rel}:{lineno} 从 {mod} 导入 {n}：Python 腿 {py_path.relative_to(root).as_posix()} 缺少该符号"
                            )
                if light_path is not None:
                    key = str(light_path)
                    if key not in light_cache:
                        light_cache[key] = _light_symbols(light_path)
                    _declared, light_all = light_cache[key]
                    for n in names:
                        if n not in light_all:
                            failures.append(
                                f"{rel}:{lineno} 从 {mod} 导入 {n}：.light 侧 {light_path.relative_to(root).as_posix()} 缺少该符号/导出"
                            )
                continue

            # 宿主标准库目标：re_* 为编译器重写别名，仅此放行；其余必须真实存在
            if mod == "re" and all(n.startswith(_RE_ALIAS_PREFIX) for n in names):
                continue
            try:
                if mod not in host_cache:
                    host_cache[mod] = importlib.import_module(mod)
                host_mod = host_cache[mod]
            except Exception as e:  # noqa: BLE001
                failures.append(f"{rel}:{lineno} 从 {mod} 导入：宿主模块加载失败 {type(e).__name__}: {e}")
                continue
            for n in names:
                if mod == "re" and n.startswith(_RE_ALIAS_PREFIX):
                    continue
                if not hasattr(host_mod, n):
                    failures.append(f"{rel}:{lineno} 从 {mod} 导入 {n}：宿主模块不存在该名字")
    return failures


def _env():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    if os.name == "nt" and not env.get("LIGHT_MERGE"):
        for c in (ROOT.parent / "light-merge", ROOT.parents[2] / "light-merge" if len(ROOT.parents) > 2 else None):
            if c is not None and (c / "src").is_dir():
                env["LIGHT_MERGE"] = str(c)
                break
    return env


def test_contract_scope_exclusions_explicit():
    # 显式豁免清单必须保持可读且目录真实存在，防止后续静默扩大跳过范围
    assert "stdlib/分布式" in EXCLUDED_SCOPE
    assert "stdlib/lightpub" in EXCLUDED_SCOPE
    for rel, reason in EXCLUDED_SCOPE.items():
        assert reason.strip()
        assert (ROOT / rel).is_dir(), f"豁免目录不存在: {rel}"
    src_files = [p.relative_to(ROOT).as_posix() for p in (ROOT / "stdlib").glob("*.light")]
    assert not any(f.startswith("stdlib/分布式/") or f.startswith("stdlib/lightpub/") for f in src_files)
    assert len(src_files) >= 80, f"stdlib 顶层 .light 文件数异常偏少: {len(src_files)}"


def test_static_import_contract_all_pass():
    failures = _check_import_contract(ROOT)
    assert not failures, "导入契约失败：\n" + "\n".join(failures[:80])


def test_t1130_known_regression_shapes_guarded():
    # 三处已修 bug 的直接防回归：文件存在且不再出现旧坏导入
    signal_light = ROOT / "stdlib" / "信号.light"
    signal_py = ROOT / "stdlib" / "信号.py"
    assert signal_light.is_file() and signal_py.is_file()
    py_names, py_all = _py_symbols(signal_py)
    assert "发送组信号" in py_names
    assert "发送组信号" in py_all
    ext = (ROOT / "stdlib" / "外部命令.light").read_text(encoding="utf-8", errors="replace")
    assert "从 时间管理 导入 睡眠毫秒, 性能计数器" in ext
    assert not re.search(r"^从\s+time\s+导入\s+.*sleep_ms", ext, re.M)
    main = (ROOT / "src" / "总入口.light").read_text(encoding="utf-8", errors="replace")
    assert not re.search(r"^从\s+errno\s+导入\s+是视窗", main, re.M)
    assert "getattr(sys, \"platform\", \"\")" in main


def test_dual_implementation_export_drift_zero():
    failures = []
    for lp in sorted((ROOT / "stdlib").glob("*.light")):
        py = lp.with_suffix(".py")
        if not py.exists():
            continue
        declared, _light_all = _light_symbols(lp)
        if not declared:
            continue
        py_names, py_all = _py_symbols(py)
        for n in sorted(declared):
            if n not in py_names:
                failures.append(f"{py.name} 缺 .light 导出符号 {n}")
            if py_all and n not in py_all:
                failures.append(f"{py.name} 的 __all__ 未包含 .light 导出符号 {n}")
        for n in sorted(py_all):
            if n not in py_names:
                failures.append(f"{py.name} 的 __all__ 列出不存在符号 {n}")
    assert not failures, "双实现导出漂移：\n" + "\n".join(failures[:80])


def test_scanner_catches_synthetic_regressions(tmp_path):
    stdlib = tmp_path / "stdlib"
    src = tmp_path / "src"
    (stdlib / "lightpub").mkdir(parents=True)
    src.mkdir()
    # 双实现漂移：.light 定义/导出 好名，.py 缺失
    (stdlib / "甲.light").write_text("导出 好名。\n段落 好名():\n  返回 1\n", encoding="utf-8")
    (stdlib / "甲.py").write_text("def 别名字():\n    return 1\n__all__ = ['别名字']\n", encoding="utf-8")
    (src / "用甲.light").write_text("从 甲 导入 好名\n", encoding="utf-8")
    (src / "用时.light").write_text("从 time 导入 sleep_ms\n", encoding="utf-8")
    (src / "用错.light").write_text("从 errno 导入 是视窗\n", encoding="utf-8")
    (src / "用re.light").write_text("从 re 导入 re_匹配, re_花括号\n", encoding="utf-8")
    (src / "多点名.light").write_text("从 甲 导入 好名, 另一名。\n", encoding="utf-8")
    failures = _check_import_contract(tmp_path)
    joined = "\n".join(failures)
    assert "Python 腿 stdlib/甲.py 缺少该符号" in joined
    assert "从 time 导入 sleep_ms" in joined
    assert "从 errno 导入 是视窗" in joined
    assert "re_匹配" not in joined and "re_花括号" not in joined
    # 多点名/空白分隔解析：另一名 必须被识别并报告缺符号，而不是被当成整串名字
    assert "从 甲 导入 另一名" in joined


def test_http_python_leg_uses_py_impl_and_roundtrip(tmp_path):
    """T-1131：HTTP.light 含原生 socket_* 内建，Python 腿必须走 HTTP.py 且能真实 POST。"""
    import json as _json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(n)
            seen.append(raw.decode("utf-8", "replace"))
            body = _json.dumps({"pong": "ok", "收到": True}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    port = srv.server_address[1]
    try:
        code = r'''
import sys
import 运行
运行._setup_paths()
import HTTP
print("HTTP_FILE=" + str(getattr(HTTP, "__file__", "")))
res = HTTP.HTTPPost("http://127.0.0.1:__PORT__/echo", {"hello": "世界"}, 15)
print("STATUS=%s" % res["状态码"])
print("BODY=%s" % res["响应体"])
'''
        code = code.replace("__PORT__", str(port))
        proc = _run_python_child(code, timeout=120)
        out = proc.stdout + proc.stderr
        assert proc.returncode == 0, f"rc={proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        assert "HTTP_FILE=" in out
        http_file_line = [ln for ln in out.splitlines() if ln.startswith("HTTP_FILE=")][0]
        assert http_file_line.replace("\\", "/").endswith("/stdlib/HTTP.py"), f"Python 腿未走 HTTP.py: {http_file_line}"
        assert "STATUS=200" in out, out
        assert '"pong": "ok"' in out or '"收到": true' in out, out
        assert seen and '"世界"' in seen[0], f"mock 服务未收到 JSON POST: {seen}"
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=5)


def test_dual_implementation_light_files_do_not_shadow_python_leg():
    """T-1133：同名 .py 与 .light 并存时，.light 前两行不得声明「纯光明实现」魔数。

    导入钩子规则（_light_import_hook._is_pure_light）：.light 前两行含魔数会优先于
    同名 .py 加载。历史事故：字符串处理.light（编码返回整数列表）遮蔽 字符串处理.py
    （返回 bytes）导致 web服务器 解码报 list found；外部命令.light（原生 system 内建）
    遮蔽 外部命令.py 导致 Python 腿 NameError。
    """
    offenders = []
    duals = []
    for lp in sorted((ROOT / "stdlib").glob("*.light")):
        py = lp.with_suffix(".py")
        if not py.exists():
            continue
        duals.append(lp.name)
        head = "".join(lp.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)[:2])
        if "纯光明实现" in head:
            offenders.append(f"stdlib/{lp.name}")
    assert len(duals) >= 5, f"双实现 stdlib 模块数量异常: {duals}"
    assert not offenders, (
        "以下双实现 .light 前两行含「纯光明实现」魔数，会遮蔽同名 .py 劫持 Python 腿："
        + ", ".join(offenders)
    )


def test_python_leg_uses_py_for_dual_stdlib_modules_and_basic_semantics():
    """T-1133：五个双实现模块在 Python 腿必须落到 .py，且关键语义正常。"""
    code = r'''
import os, sys, tempfile
import 运行
运行._setup_paths()
import 字符串处理, 外部命令, 文件系统, JSON, 列表工具
for m in (字符串处理, 外部命令, 文件系统, JSON, 列表工具):
    f = os.path.abspath(getattr(m, "__file__", "")).replace("\\", "/")
    print("MODFILE|%s|%s" % (m.__name__, f), flush=True)
    assert f.endswith("/stdlib/%s.py" % m.__name__), f
enc = 字符串处理.编码("你好")
assert isinstance(enc, (bytes, bytearray)), type(enc)
assert 字符串处理.解码(bytes(enc)) == "你好"
assert JSON.解析JSON('{"a": 1}') == {"a": 1}
assert 列表工具.求和([1, 2, 3]) == 6
assert 外部命令.命令存在("sh") in (True, False)
with tempfile.TemporaryDirectory(prefix="_t1133_fs_") as td:
    fp = os.path.join(td, "a.txt")
    文件系统.写入文件(fp, "你好")
    assert 文件系统.读取文件(fp) == "你好"
print("PY_LEG_DUAL_OK")
'''
    proc = _run_python_child(code, timeout=120)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"rc={proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "PY_LEG_DUAL_OK" in out
    for name in ("字符串处理", "外部命令", "文件系统", "JSON", "列表工具"):
        line = [ln for ln in out.splitlines() if ln.startswith(f"MODFILE|{name}|")]
        assert line, f"缺少模块文件输出: {name}\n{out}"
        assert line[0].endswith(f"/stdlib/{name}.py"), line[0]


def _run_python_child(code: str, timeout: int = 240):
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        env=_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return proc


def test_python_leg_all_top_level_stdlib_import_smoke():
    code = r'''
import importlib, sys
from pathlib import Path
import 运行
运行._setup_paths()
mods = sorted(p.stem for p in Path("stdlib").glob("*.light"))
print("MODULE_COUNT=%d" % len(mods), flush=True)
fails = []
for m in mods:
    print("BEGIN=%s" % m, flush=True)
    try:
        mod = importlib.import_module(m)
        if mod is None:
            fails.append((m, "import_module 返回 None"))
    except Exception as e:
        fails.append((m, "%s: %s" % (type(e).__name__, e)))
        print("FAIL=%s %s: %s" % (m, type(e).__name__, e), flush=True)
print("FAIL_COUNT=%d" % len(fails), flush=True)
if fails:
    print("FAILS=" + repr(fails), flush=True)
    sys.exit(1)
print("STDLIB_IMPORT_OK", flush=True)
'''
    try:
        proc = _run_python_child(code, timeout=240)
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        last = [ln for ln in out.splitlines() if ln.startswith("BEGIN=")]
        raise AssertionError(f"stdlib 导入冒烟超时，最后开始模块: {last[-1] if last else '未知'}\n{out[-3000:]}")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"stdlib Python 腿导入失败：\n{out[-6000:]}"
    assert "STDLIB_IMPORT_OK" in out
    assert "FAIL_COUNT=0" in out
    m = re.search(r"MODULE_COUNT=(\d+)", out)
    assert m and int(m.group(1)) >= 80, out[-1000:]


def test_python_leg_core_src_entry_imports_smoke():
    core = [
        "信号", "外部命令", "工具", "代理", "会话", "客户端", "工作目录",
        "任务控制", "工具_bash", "总入口", "真实HTTP客户端", "异步代理", "web服务器",
    ]
    code = (
        "import importlib, sys\n"
        "import 运行\n"
        "运行._setup_paths()\n"
        "mods = %r\n"
        "fails = []\n"
        "for m in mods:\n"
        "    print('BEGIN=%%s' %% m, flush=True)\n"
        "    try:\n"
        "        importlib.import_module(m)\n"
        "        print('OK=%%s' %% m, flush=True)\n"
        "    except Exception as e:\n"
        "        fails.append((m, '%%s: %%s' %% (type(e).__name__, e)))\n"
        "        print('FAIL=%%s %%s: %%s' %% (m, type(e).__name__, e), flush=True)\n"
        "print('FAIL_COUNT=%%d' %% len(fails), flush=True)\n"
        "if fails:\n"
        "    print('FAILS=' + repr(fails), flush=True)\n"
        "    sys.exit(1)\n"
        "print('CORE_SRC_IMPORT_OK', flush=True)\n"
    ) % (core,)
    try:
        proc = _run_python_child(code, timeout=180)
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        last = [ln for ln in out.splitlines() if ln.startswith("BEGIN=")]
        raise AssertionError(f"核心 src 导入冒烟超时，最后开始模块: {last[-1] if last else '未知'}\n{out[-3000:]}")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, f"核心 src Python 腿导入失败：\n{out[-6000:]}"
    assert "CORE_SRC_IMPORT_OK" in out
    assert "FAIL_COUNT=0" in out
    for m in core:
        assert f"OK={m}" in out, f"缺少模块导入成功标记: {m}\n{out[-3000:]}"