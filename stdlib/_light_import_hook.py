"""让 Python 的 import 机制能直接加载纯光明（.light）模块。

背景
----
光明标准库的绝大多数模块是「.light 清单 + 同名 .py 实现」的组合：
`.light` 只声明导出名，真正的实现在 `.py` 里。这类模块靠 CPython
自带的导入机制就能工作。

但光明也允许**纯光明模块**——只有 `.light`、没有 `.py`（例如
`stdlib/列表工具.light`）。代码生成器为 `从《列表工具》导入《求和》`
生成的是普通的 `from 列表工具 import 求和`，而 CPython 只认
`.py/.pyc`，于是运行期直接报 `ModuleNotFoundError`——模块等于不存在。

这个钩子补上这一环：在 `sys.meta_path` 上挂一个查找器，遇到找不到的
模块名时去搜索路径里找 `<名字>.light`，就地编译成 Python 再执行。

设计要点
--------
1. **`.py` 优先**：若同名 `.py` 存在，直接放行给标准机制。
   `.light` 在那种情况下只是清单，不是实现。
2. **只处理顶层模块名**：带点的子模块交给标准机制。
3. **失败即让路**：任何异常都返回 None，绝不让钩子本身拖垮 import。
4. **幂等**：重复 install 不会叠加多个查找器。

用法
----
    import _light_import_hook
    _light_import_hook.install([stdlib_dir, script_dir])
"""
from __future__ import annotations

import hashlib
import importlib.abc
import importlib.util
import marshal
import os
import sys
import tempfile
import types

__all__ = ['install', 'uninstall', 'LightFinder', 'LightLoader']

# 本模块物理位置（light-merge 版即 <编译器仓>/stdlib；宿主版即 lightharness/stdlib）。
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))

# 编译结果缓存：绝对路径 -> 生成的 Python 源码
_CODE_CACHE: dict[str, str] = {}

# T-1308：进程内代码对象缓存（(light_path, stdlib_dir) -> code object）
_CODE_OBJ_CACHE: dict[tuple, types.CodeType] = {}

# T-1308：磁盘编译缓存格式头 = 魔数 + 当前 Python 字节码 MAGIC_NUMBER
_DISK_CACHE_HEADER = b'LHL1' + importlib.util.MAGIC_NUMBER

# T-1308：编译器指纹缓存（进程内只算一次）
_COMPILER_STAMP: str | None = None

# 正在编译中的路径，防止循环导入导致无限递归
_COMPILING: set[str] = set()

# 编译嵌套深度（与 light-merge 版同步）：_compile_light 运行期间 > 0。
# 编译期编译器 import 的标准库模块必须走真 CPython，不能让钩子编译同名 .light
# 影子（light_parser_v3 → dataclasses → inspect 链会触发编译 inspect.light 循环）。
_COMPILE_DEPTH: int = 0

# 权威 Python 标准库模块名集合（3.10+ 提供）。钩子不得拦截这些名字的「直接 import」。
# 别名形式（_light_re 等）不受此限——那是代码生成器刻意生成的纯光明别名。
_STDLIB_MODULES = frozenset(getattr(sys, 'stdlib_module_names', ()))


def _ensure_compiler_importable(stdlib_dir: str) -> None:
    """确保光明编译器（src/）在 sys.path 上。

    在 `light run` 场景下 cli 已经加过了；独立运行生成的 .py 时没有，
    这里按 stdlib 的同级目录去找。
    """
    try:
        from light_parser_v3 import LightParser  # noqa: F401
        return
    except ImportError:
        pass

    project_dir = os.path.dirname(os.path.abspath(stdlib_dir))
    for sub in ('src', 'antlrparser'):
        cand = os.path.join(project_dir, sub)
        if os.path.isdir(cand) and cand not in sys.path:
            sys.path.insert(0, cand)


def _disk_cache_disabled() -> bool:
    """T-1308：磁盘编译缓存开关。LIGHT_NO_CACHE/NO_CACHE=1 或 HARNESS_LIGHT_CACHE=0 时禁用。"""
    for name in ('LIGHT_NO_CACHE', 'NO_CACHE'):
        if os.environ.get(name, '').strip().lower() in ('1', 'true', 'yes', 'on'):
            return True
    if os.environ.get('HARNESS_LIGHT_CACHE', '').strip().lower() in ('0', 'false', 'no', 'off'):
        return True
    return False


def _cache_root() -> str:
    """T-1308：磁盘缓存根目录（HARNESS_LIGHT_CACHE_DIR > HARNESS_HOME/cache/light > ~/.lightharness/cache/light）。"""
    explicit = os.environ.get('HARNESS_LIGHT_CACHE_DIR', '').strip()
    if explicit:
        return os.path.abspath(os.path.expanduser(explicit))
    home = os.environ.get('HARNESS_HOME', '').strip()
    base = (os.path.abspath(os.path.expanduser(home)) if home
            else os.path.join(os.path.expanduser('~'), '.lightharness'))
    return os.path.join(base, 'cache', 'light')


def _compiler_stamp() -> str:
    """T-1308：编译器指纹（Python 版本 + 编译器关键源文件内容/元数据，进程内只算一次）。

    必须同时在「冷启动（即将编译）」与「热启动（纯命中，不 import 编译器）」下
    得到同一个值，因此按 sys.path / LIGHT_MERGE 找 code_generator.py，不依赖
    sys.modules 里已经导入编译器模块。
    """
    global _COMPILER_STAMP
    if _COMPILER_STAMP is not None:
        return _COMPILER_STAMP
    h = hashlib.sha256()
    h.update(('py:%s:%s\n' % (sys.version, getattr(importlib.util, 'MAGIC_NUMBER', b''))).encode('utf-8', 'replace'))
    base_dir = None
    search_dirs = list(sys.path)
    env_root = os.environ.get('LIGHT_MERGE', '').strip()
    if env_root:
        search_dirs = [os.path.join(env_root, 'src')] + search_dirs
    for p in search_dirs:
        if not p:
            continue
        try:
            cand = os.path.join(p, 'code_generator.py')
            if os.path.isfile(cand):
                base_dir = os.path.abspath(p)
                break
        except OSError:
            continue
    files = []
    if base_dir:
        for name in ('code_generator.py', 'light_parser_v3.py', 'parser_core.py',
                     'parser_stmt.py', 'parser_expr.py', 'lexer.py'):
            cand = os.path.join(base_dir, name)
            if os.path.isfile(cand):
                files.append(cand)
    h.update(('base:%s\n' % (base_dir or '')).encode('utf-8', 'replace'))
    for f in files:
        try:
            st = os.stat(f)
            h.update(('%s:%d:%d\n' % (f, st.st_mtime_ns, st.st_size)).encode('utf-8', 'replace'))
            with open(f, 'rb') as fh:
                for chunk in iter(lambda: fh.read(65536), b''):
                    h.update(chunk)
        except OSError:
            h.update(('%s:unreadable\n' % f).encode('utf-8', 'replace'))
    _COMPILER_STAMP = h.hexdigest()[:32]
    return _COMPILER_STAMP


def _disk_cache_file(light_path: str, stdlib_dir: str, source: str) -> str:
    """T-1308：缓存文件路径（按源码内容 + 路径 + stdlib 地板 + 编译器指纹寻址）。"""
    h = hashlib.sha256()
    h.update(b'LHLIGHT_DISK_CACHE_V1\0')
    h.update(_compiler_stamp().encode('utf-8'))
    h.update(b'\0')
    h.update(os.path.abspath(light_path).encode('utf-8', 'surrogateescape'))
    h.update(b'\0')
    h.update(os.path.abspath(stdlib_dir).encode('utf-8', 'surrogateescape'))
    h.update(b'\0')
    h.update(hashlib.sha256(source.encode('utf-8')).digest())
    key = h.hexdigest()
    return os.path.join(_cache_root(), key[:2], key + '.lightc')


def _load_disk_code(cache_file: str):
    """T-1308：读磁盘缓存；任何损坏/格式不符都返回 None（调用方回退即时编译）。"""
    try:
        with open(cache_file, 'rb') as fh:
            raw = fh.read()
        if not raw.startswith(_DISK_CACHE_HEADER):
            return None
        obj = marshal.loads(raw[len(_DISK_CACHE_HEADER):])
        if isinstance(obj, types.CodeType):
            return obj
    except Exception:
        return None
    return None


def _store_disk_code(cache_file: str, code_obj) -> None:
    """T-1308：原子写磁盘缓存（同目录临时文件 + os.replace）；任何失败静默忽略。"""
    try:
        d = os.path.dirname(cache_file)
        os.makedirs(d, exist_ok=True)
        payload = _DISK_CACHE_HEADER + marshal.dumps(code_obj)
        fd, tmp = tempfile.mkstemp(prefix='.tmp-', suffix='.lightc', dir=d)
        try:
            with os.fdopen(fd, 'wb') as fh:
                fh.write(payload)
            os.replace(tmp, cache_file)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    except Exception:
        pass


def _get_module_code(light_path: str, stdlib_dir: str):
    """T-1308：取模块 code object（进程内缓存 → 磁盘缓存 → 即时编译并回填缓存）。"""
    key = (os.path.abspath(light_path), os.path.abspath(stdlib_dir))
    hit = _CODE_OBJ_CACHE.get(key)
    if hit is not None:
        return hit
    source = None
    cache_file = None
    if not _disk_cache_disabled():
        try:
            with open(light_path, 'r', encoding='utf-8') as fh:
                source = fh.read()
            cache_file = _disk_cache_file(light_path, stdlib_dir, source)
            code = _load_disk_code(cache_file)
            if code is not None:
                _CODE_OBJ_CACHE[key] = code
                return code
        except Exception:
            cache_file = None
    if source is None:
        with open(light_path, 'r', encoding='utf-8') as fh:
            source = fh.read()
    generated = _compile_light(light_path, stdlib_dir, source=source)
    code = compile(generated, key[0], 'exec')
    if cache_file is not None:
        _store_disk_code(cache_file, code)
    _CODE_OBJ_CACHE[key] = code
    return code


def _compile_light(light_path: str, stdlib_dir: str, source: str | None = None) -> str:
    """把 .light 文件编译成 Python 源码（带缓存）。

    R108-B 修复：把 stdlib_dir 透传给 PythonCodeGenerator。
    ⚠ 旧实现 `PythonCodeGenerator()` 不传 stdlib_dir，导致生成代码引导里
    `_light_stdlib = None`（code_generator.py:1191-1194 只在传了才注入真实值）。
    `_light_stdlib = None` 时引导会按 `<脚本目录>/stdlib` → `<脚本目录>/../stdlib`
    → `cwd/stdlib` → `<脚本目录>/../../stdlib` 探测；lightplugin 等仓外模块编译时
    这四条全落空，于是 code_generator.py:1398-1405 的兜底段
    `sys.modules.setdefault('文件系统', 空模块)` 被触发——把 `文件系统` 抢先注册成
    **空命名空间模块**。后续宿主内任何 `从 文件系统 import 绝对路径` 命中这个空模块，
    报 `cannot import name '绝对路径' from '文件系统' (unknown location)`。
    cwd=仓库根时 `cwd/stdlib` 恰好命中 lightharness/stdlib，故只在门禁 cwd=临时目录下复现。
    传入 stdlib_dir 后 `_light_stdlib` 直接取真实地板，兜底段不再触发，cwd 无关。
    """
    global _COMPILE_DEPTH
    key = os.path.abspath(light_path)
    cached = _CODE_CACHE.get(key)
    if cached is not None:
        return cached

    _COMPILE_DEPTH += 1
    try:
        _ensure_compiler_importable(stdlib_dir)
        from light_parser_v3 import LightParser
        from code_generator import PythonCodeGenerator

        if source is None:
            with open(light_path, 'r', encoding='utf-8') as fh:
                source = fh.read()

        module_ast = LightParser().parse(source)
        generated = PythonCodeGenerator(stdlib_dir=stdlib_dir).generate(module_ast)
        _CODE_CACHE[key] = generated
        return generated
    finally:
        _COMPILE_DEPTH -= 1


def _is_pure_light(light_file: str) -> bool:
    """判断一个 .light 文件是否显式声明为「纯光明实现」。

    约定：文件首行（注释行）包含魔数「纯光明实现」即视为纯光明模块，
    钩子将优先加载它并无视同名 .py 的存在。该机制用于「自举率」：
    让真正由光明写成的实现不再被同名 .py 兜底遮蔽。
    """
    try:
        with open(light_file, 'r', encoding='utf-8') as fh:
            head = fh.readline() + fh.readline()
            return '纯光明实现' in head
    except Exception:
        return False


def _exists_exact(base: str, name: str) -> bool:
    """判断 base 目录下是否存在**名字大小写完全相同**的文件。

    不能只用 `os.path.isfile`：Windows / macOS 的文件系统大小写不敏感，
    `stdlib/json.light` 会命中 `stdlib/JSON.light`。一旦 JSON.light 声明了
    「纯光明实现」，钩子就会把 Python 标准库的 `import json` 也劫持成光明门面，
    于是任何第三方库里的 `from json import loads`（pandas 就有）当场 ImportError。
    模块名必须逐字符相等，钩子才许应答。
    """
    if not os.path.isfile(os.path.join(base, name)):
        return False
    try:
        return name in os.listdir(base)
    except OSError:
        return False


def _alias_fallback_dirs() -> list:
    """`_light_<名>` 别名的编译器侧 stdlib 兜底目录（不写死仓目录名）。

    宿主 `lightharness/stdlib/` 是自包含运行时 stdlib，只带走宿主需要的模块；
    编译器的纯光明 `re.light` 等门面只存在于光明仓 `stdlib/`（仓目录名可能是
    `light`（fetch-deps 平铺）或 `light-merge`（开发机），也可能是自定义路径）。
    这里按实际已加载的编译器模块位置动态反推，不依赖目录名：
      1. `$LIGHT_MERGE/stdlib`（若设置了环境变量）；
      2. `sys.modules` 中编译器模块（`code_generator` / `light_parser_v3` /
         `cli.light`）的 `__file__` → `<编译器仓>/stdlib`；
      3. 本钩子自身目录 `_THIS_DIR`（若生效的是编译器仓里的钩子）。
    仅用于 `_light_<名>` 别名在主 `search_paths` 全落空后的兜底，绝不写回
    `LightFinder.search_paths`，避免兄弟仓 `.light` 反过来遮蔽宿主模块。
    """
    dirs: list = []

    def _add(path: str) -> None:
        if not path:
            return
        ap = os.path.abspath(path)
        if os.path.isdir(ap) and ap not in dirs:
            dirs.append(ap)

    env_root = os.environ.get('LIGHT_MERGE')
    if env_root:
        _add(os.path.join(env_root, 'stdlib'))

    for mod_name in ('code_generator', 'light_parser_v3', 'cli.light'):
        mod = sys.modules.get(mod_name)
        mod_file = getattr(mod, '__file__', None) if mod is not None else None
        if not mod_file:
            continue
        try:
            mod_dir = os.path.dirname(os.path.abspath(mod_file))
        except Exception:
            continue
        parent = os.path.dirname(mod_dir)
        # <root>/src/code_generator.py 或 <root>/cli/light.py → <root>/stdlib
        _add(os.path.join(parent, 'stdlib'))
        # 极端布局：模块与 stdlib 同级
        _add(os.path.join(mod_dir, 'stdlib'))

    _add(_THIS_DIR)
    return dirs


class LightLoader(importlib.abc.Loader):

    """把 .light 编译后执行到模块命名空间里。"""

    def __init__(self, fullname: str, light_path: str, stdlib_dir: str):
        self.fullname = fullname
        self.light_path = light_path
        self.stdlib_dir = stdlib_dir

    def create_module(self, spec):  # noqa: D102 - 用默认模块对象
        return None

    def exec_module(self, module) -> None:  # noqa: D102
        key = os.path.abspath(self.light_path)
        if key in _COMPILING:
            raise ImportError(
                f'光明模块循环导入: {self.fullname} ({self.light_path})'
            )
        _COMPILING.add(key)
        try:
            code = _get_module_code(self.light_path, self.stdlib_dir)
            module.__file__ = self.light_path
            module.__light_source__ = self.light_path
            exec(code, module.__dict__)
        finally:
            _COMPILING.discard(key)


class LightFinder(importlib.abc.MetaPathFinder):
    """在给定目录里查找 <模块名>.light。"""

    def __init__(self, search_paths):
        self.search_paths: list[str] = []
        self.extend(search_paths)

    def extend(self, search_paths) -> None:
        for p in search_paths or ():
            if not p:
                continue
            ap = os.path.abspath(p)
            if os.path.isdir(ap) and ap not in self.search_paths:
                self.search_paths.append(ap)

    @property
    def _stdlib_dir(self) -> str:
        return self.search_paths[0] if self.search_paths else os.getcwd()

    @property
    def _stdlib_floor(self) -> str:
        """真实 stdlib 地板：search_paths 里第一个含 builtins.py 的目录。

        R108-B：传给 codegen 的 stdlib_dir 必须是 builtins.py 所在的地板。
        `_stdlib_dir`（search_paths[0]）通常是宿主 src/（不含 builtins.py）；
        若把 src/ 当 stdlib_dir 传给 PythonCodeGenerator，生成代码
        `_light_builtin_path = <src>/builtins.py` 不存在，`_light_builtin` 会
        回退到 code_generator.py:1265 的中文兜底 lambda
        （'真'/'假'/'空'），偏离 R98/D 定下的英文 str() 地板口径。
        """
        for p in self.search_paths:
            if os.path.isfile(os.path.join(p, 'builtins.py')):
                return p
        return self._stdlib_dir

    def find_spec(self, fullname, path=None, target=None):  # noqa: D102
        # 子模块（带点）交给标准机制
        if '.' in fullname:
            return None
        # R100 路 B：纯光明别名支持（与 light-merge/stdlib/_light_import_hook.py 同步）。
        # 代码生成器对 stdlib 纯光明模块（_PYTHON_LEG_PURE_LIGHT_ALIAS，现仅 re）
        # 生成 `_light_<名>` 别名导入（规避 CPython 同名标准库 sys.modules 缓存抢名，
        # 见 light-merge src/code_generator.py:5064-5077）。lightharness 旧版钩子
        # 缺这条剥前缀逻辑，`from _light_re import re_花括号` 在宿主运行期
        # ModuleNotFoundError——examples 52 条恒红的直接根因。这里剥掉前缀，
        # 回落到真实的 <名>.light；模块仍以别名身份注册进 sys.modules。
        realname = fullname
        if fullname.startswith('_light_'):
            realname = fullname[len('_light_'):]
            if not realname or '.' in realname:
                return None
        # ---- 标准库保护（与 light-merge 版同步，防编译期循环导入）----
        # 直接 import 一个与 Python 标准库同名的模块时，绝不让钩子去编译同名 .light
        # 影子（编译器 import 链 light_parser_v3 → dataclasses → inspect 会触发
        # 编译 inspect.light → 循环导入）。别名形式（_light_re 等）不受此限：
        # 那是代码生成器刻意生成的纯光明别名，必须照常加载对应 .light 实现。
        if fullname == realname and realname in _STDLIB_MODULES:
            if _COMPILE_DEPTH > 0:
                return None
            if not any(_exists_exact(b, realname + '.py') for b in self.search_paths):
                return None
        try:
            for base in self.search_paths:
                light_file = os.path.join(base, realname + '.light')
                if not _exists_exact(base, realname + '.light'):
                    continue
                # 同名 .py 存在 => 除非 .light 显式声明「纯光明实现」，否则源文件只是
                # 清单，让标准机制加载 .py（优先原则保持不变，只是开了纯光明出口）。
                if _exists_exact(base, realname + '.py'):
                    if not _is_pure_light(light_file):
                        return None
                loader = LightLoader(fullname, light_file, self._stdlib_floor)
                return importlib.util.spec_from_loader(fullname, loader)
        except Exception:
            # 钩子出问题绝不能影响正常 import
            return None
        # ---- 别名兜底：只对 `_light_<名>` 生效，且只在宿主 search_paths 全落空后 ----
        # 宿主自包含 stdlib 不含编译器侧纯光明门面（如 re.light）；按动态解析出的
        # 编译器 stdlib 兜底，不把兜底目录并入 search_paths（保住宿主优先序）。
        if fullname != realname:
            try:
                for base in _alias_fallback_dirs():
                    light_file = os.path.join(base, realname + '.light')
                    if not _exists_exact(base, realname + '.light'):
                        continue
                    if _exists_exact(base, realname + '.py') and not _is_pure_light(light_file):
                        continue
                    loader = LightLoader(fullname, light_file, self._stdlib_floor)
                    return importlib.util.spec_from_loader(fullname, loader)
            except Exception:
                return None
        return None


def _current_finder():
    for f in sys.meta_path:
        if isinstance(f, LightFinder):
            return f
    return None


def install(search_paths) -> LightFinder:
    """安装（或扩充）光明导入钩子。重复调用是安全的。"""
    finder = _current_finder()
    if finder is not None:
        finder.extend(search_paths)
        return finder
    finder = LightFinder(search_paths)
    # 必须插到标准 PathFinder 之前，才能在存在同名 .py 时也接管纯光明模块：
    # 标准机制看到 .py 就直接加载，挂在队尾的查找器根本不会被轮到。
    # 我们的 find_spec 对「无 .light 文件」或「非纯光明且同名 .py 存在」返回 None，
    # 因此会安全地让位给标准机制，不影响普通模块。
    sys.meta_path.insert(1, finder)
    return finder


def uninstall() -> None:
    """卸载钩子（主要给测试用）。"""
    finder = _current_finder()
    if finder is not None:
        sys.meta_path.remove(finder)
