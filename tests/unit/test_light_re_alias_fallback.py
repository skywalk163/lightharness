# -*- coding: utf-8 -*-
"""`_light_re` 别名兜底（方案 A）单元测试。

背景：
- 编译器对 `从 re 导入 X` 生成 `from _light_re import X`（`_PYTHON_LEG_PURE_LIGHT_ALIAS`）。
- 宿主 `lightharness/stdlib` 是自包含运行时 stdlib，不含编译器侧的纯光明 `re.light`。
- 因此 LightFinder 在宿主 search_paths 落空后，需只对 `_light_<名>` 别名按动态解析出的
  编译器 stdlib 兜底；目录名可能是 `light`（fetch-deps 平铺）、`light-merge`（开发机）
  或自定义路径，不得写死目录名，也不得把兄弟仓 stdlib 加入 search_paths 影响宿主优先序。
"""
from __future__ import annotations

import importlib.util
import os
import sys
import types

import pytest

from test_support import ROOT, run_light_source, assert_success, out_contains

HOOK_PATH = os.path.join(ROOT, 'stdlib', '_light_import_hook.py')


def _load_hook():
    """隔离加载被测钩子模块，避免污染 pytest 进程已安装的全局 LightFinder。"""
    name = '_lh_light_import_hook_under_test'
    spec = importlib.util.spec_from_file_location(name, HOOK_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _make_compiler(root, mod_name='re.light', content=None):
    """造一个假编译器仓：<root>/stdlib/<mod_name>，返回 stdlib 目录。"""
    stdlib = os.path.join(str(root), 'stdlib')
    os.makedirs(stdlib, exist_ok=True)
    if content is None:
        content = (
            '# 纯光明实现 —— 假 re 门面（测试用）\n'
            '导出 re_搜索\n'
            '段落 re_搜索(模式, 文本):\n'
            '  返回 "x"\n'
        )
    with open(os.path.join(stdlib, mod_name), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(content)
    return stdlib


def _fake_compiler_module(tmp_path, repo_name, mod_name):
    """在 sys.modules 放一个假编译器模块，指向 <tmp>/<repo_name>/src/code_generator.py。"""
    repo = tmp_path / repo_name
    src_dir = repo / 'src'
    src_dir.mkdir(parents=True, exist_ok=True)
    cg_file = src_dir / 'code_generator.py'
    cg_file.write_text('# fake compiler module for test\n', encoding='utf-8')
    mod = types.ModuleType(mod_name)
    mod.__file__ = str(cg_file)
    return mod, repo


@pytest.mark.parametrize('repo_name', ['light', 'light-merge'])
def test_from_re_alias_resolves_via_light_merge_env_and_both_dir_names(tmp_path, monkeypatch, repo_name):
    """LIGHT_MERGE 指向 light / light-merge 两种目录名时都能解析 _light_re。"""
    hook = _load_hook()
    compiler_root = tmp_path / repo_name
    stdlib = _make_compiler(compiler_root)
    monkeypatch.setenv('LIGHT_MERGE', str(compiler_root))
    host = tmp_path / 'host_stdlib'
    host.mkdir()

    finder = hook.LightFinder([str(host)])
    spec = finder.find_spec('_light_re')
    assert spec is not None and spec.loader is not None
    assert os.path.abspath(spec.loader.light_path) == os.path.abspath(os.path.join(stdlib, 're.light'))
    # 兜底只读查找，不把编译器 stdlib 写回 search_paths（保住宿主优先序）
    assert finder.search_paths == [os.path.abspath(str(host))]


@pytest.mark.parametrize('repo_name', ['light', 'light-merge', 'custom-compiler-name'])
def test_from_re_alias_resolves_via_loaded_compiler_module_path(tmp_path, monkeypatch, repo_name):
    """不设 LIGHT_MERGE 时，按已加载编译器模块的 __file__ 动态反推 stdlib，与目录名无关。"""
    hook = _load_hook()
    monkeypatch.delenv('LIGHT_MERGE', raising=False)
    for key in ('code_generator', 'light_parser_v3', 'cli.light'):
        monkeypatch.delitem(sys.modules, key, raising=False)

    fake_cg, repo = _fake_compiler_module(tmp_path, repo_name, 'code_generator')
    stdlib = _make_compiler(repo)
    monkeypatch.setitem(sys.modules, 'code_generator', fake_cg)

    host = tmp_path / 'host_stdlib'
    host.mkdir()
    finder = hook.LightFinder([str(host)])
    spec = finder.find_spec('_light_re')
    assert spec is not None and spec.loader is not None
    assert os.path.abspath(spec.loader.light_path) == os.path.abspath(os.path.join(stdlib, 're.light'))


def test_alias_fallback_is_narrow_and_keeps_host_priority(tmp_path, monkeypatch):
    """只兜底 `_light_*` 别名：普通模块/直接导入 re 不被兄弟仓劫持；宿主已有则宿主优先。"""
    hook = _load_hook()
    compiler_root = tmp_path / 'light'
    compiler_stdlib = _make_compiler(compiler_root)
    # 兄弟仓 stdlib 里同时放一个纯光明 字符串工具.light，确认不会被宿主当成普通模块解析
    _make_compiler(compiler_root, '字符串工具.light')
    monkeypatch.setenv('LIGHT_MERGE', str(compiler_root))

    host = tmp_path / 'host_stdlib'
    host.mkdir()
    finder = hook.LightFinder([str(host)])
    assert finder.find_spec('字符串工具') is None
    assert finder.find_spec('re') is None
    assert finder.search_paths == [os.path.abspath(str(host))]

    # 宿主自己已有纯光明 re.light 时优先宿主，不落到编译器侧
    host_re = host / 're.light'
    host_re.write_text('# 纯光明实现 —— host re\n导出 re_搜索\n', encoding='utf-8')
    finder2 = hook.LightFinder([str(host)])
    spec2 = finder2.find_spec('_light_re')
    assert spec2 is not None
    assert os.path.abspath(spec2.loader.light_path) == os.path.abspath(
        os.path.join(str(host), 're.light')
    )
    assert os.path.abspath(spec2.loader.light_path) != os.path.abspath(
        os.path.join(compiler_stdlib, 're.light')
    )


def test_alias_fallback_respects_py_priority_not_pure_light(tmp_path, monkeypatch):
    """兜底目录里同名 .py 存在且 .light 未声明纯光明实现时，不接管（保留 .py 优先）。"""
    hook = _load_hook()
    # 隔离同进程前面用例可能已加载的真实编译器模块：否则 _alias_fallback_dirs()
    # 会从 sys.modules 反推出真实 light/stdlib/re.light（纯光明），与本用例的假
    # 编译器根目录无关，导致断言随用例执行顺序抖动。
    for key in ('code_generator', 'light_parser_v3', 'cli.light'):
        monkeypatch.delitem(sys.modules, key, raising=False)
    compiler_root = tmp_path / 'light'
    stdlib = _make_compiler(compiler_root, content='# 声明清单，由同名 .py 实现\n导出 re_搜索\n')
    with open(os.path.join(stdlib, 're.py'), 'w', encoding='utf-8') as fh:
        fh.write('re_搜索 = lambda p, t: "py"\n')
    monkeypatch.setenv('LIGHT_MERGE', str(compiler_root))

    host = tmp_path / 'host_stdlib'
    host.mkdir()
    finder = hook.LightFinder([str(host)])
    assert finder.find_spec('_light_re') is None


def test_src_leg_from_re_import_runs_end_to_end():
    """真实运行.py 路径：普通 src 片段 `从 re 导入 re_搜索` 的 src 腿冒烟。"""
    r = run_light_source(
        '从 re 导入 re_搜索\n'
        '段落 主程序:\n'
        '  设 命中 为 re_搜索("b", "abc")\n'
        '  打印("M=" + 转字符串(命中))\n'
    )
    assert_success(r)
    out_contains(r, 'M=b')


def test_host_pure_light_stdlib_module_using_re_imports():
    """回归：宿主纯光明 stdlib 模块（字符串工具轻量）内部 `从 re 导入` 不再报 _light_re。"""
    r = run_light_source(
        '从 字符串工具轻量 导入 转小写\n'
        '段落 主程序:\n'
        '  打印(转小写("AbC"))\n'
    )
    assert_success(r)
    out_contains(r, 'abc')
