# -*- coding: utf-8 -*-
"""tests/conftest.py —— 测试环境的统一入口（只做路径探测，不改任何用例语义）。

为什么需要这个文件
------------------
本仓有 13 个词法/回归测试文件各自写了同一段：

    LIGHT_MERGE = os.environ.get("LIGHT_MERGE", r"G:\\dswork\\duan-light-merge\\light-merge")
    sys.path.insert(0, os.path.join(LIGHT_MERGE, "src"))

那串默认值是**原开发机的 Windows 路径**。换台机器（Linux / CI / 别人的 Mac）只要
没有显式 `export LIGHT_MERGE`，这些文件在**收集期**就 `ModuleNotFoundError: No module
named 'lexer'` —— 21 个测试模块集体 ERROR，看着像代码坏了，其实只是路径不属于这台机器。

修法选择：不改那 13 个文件（它们写法本身没错，只是默认值不该写死），而是在收集之前
把探测结果写回 `os.environ`，让它们原样读到正确值；同时把 `<编译器根>/src` 前置进
`sys.path`，供需要直接 `import lexer` / `light_parser_v3` 的用例使用。

探测口径与 `运行.py::_find_light_merge` 一致 —— **改一处要同步另一处**。
"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# T-0903 / G 组：任何入口都必须能 `import tests.*`。
# `python -m pytest` 会把 cwd 放进 sys.path，但控制台 `pytest` 不会；此时
# `from tests.unit.test_support import ...` 直接 ModuleNotFoundError（run #287 的 1 error）。
# 把仓根前置进 sys.path，两种入口行为一致，也不依赖 tests/ 是否带 __init__.py。
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def _find_light_merge():
    """定位光明编译器仓（判定标准：目录下有 src/）。显式 $LIGHT_MERGE 永远最优先。"""
    候选 = []
    显式 = os.environ.get("LIGHT_MERGE")
    if 显式:
        候选.append(显式)
    候选 += [
        # T-1309：与 运行.py 同步，同时存在时优先活跃的 light-merge 检出
        # （旧 light 检出缺 类型名 等新内建映射，服务启动后 accept 会 NameError）。
        os.path.join(_ROOT, "..", "light-merge"),
        os.path.join(_ROOT, "..", "light"),                   # 兼容只有 light 的布局
        os.path.join(_ROOT, "..", "duan-light-merge", "light-merge"),
        os.path.join(_ROOT, "..", "..", "light"),
        r"G:\dswork\duan-light-merge\light-merge",            # 原 Windows 开发机，兜底
    ]
    for c in 候选:
        if os.path.isdir(os.path.join(c, "src")):
            return os.path.normpath(c)
    return None


_LM = _find_light_merge()

if _LM:
    # 写回环境：那 13 个文件的 os.environ.get("LIGHT_MERGE", ...) 与子进程都会拿到正确值
    os.environ["LIGHT_MERGE"] = _LM
    _SRC = os.path.join(_LM, "src")
    if _SRC not in sys.path:
        sys.path.insert(0, _SRC)
else:
    # 一个都不中：保持沉默，让用例自己报「找不到光明编译器」，比在这里 sys.exit 好排查
    pass


# Windows CI/本地：测试临时写 .light 驱动时默认 UTF-8 文本模式会落成 CRLF，
# 而光明编译器按原始字节解析（不剥离行尾 \r），类体「属性 X 等于 Y」会误判语法错误。
# 仅在 Windows 且调用方未显式 newline 时，对 .light 临时文件统一用 LF，保持四平台一致。
if os.name == "nt":
    from pathlib import Path as _Path
    _orig_write_text = _Path.write_text

    def _write_text_lf(self, data, encoding=None, errors=None, newline=None):
        if newline is None and self.suffix.lower() == ".light":
            newline = "\n"
        return _orig_write_text(self, data, encoding=encoding, errors=errors, newline=newline)

    _Path.write_text = _write_text_lf


def pytest_collection_modifyitems(config, items):
    """并行分组/分片 + Windows 超时护栏（两个钩子合成一个，避免后者覆盖前者）。

    1) 默认（手动 `pytest`，xdist loadgroup）：按文件挂 xdist_group，保留 loadscope
       同文件共用进程内状态的语义（T-0570 等）；test_回归.py 的 646 条参数化 examples
       在非 FreeBSD 平台按均衡小批（每组 3-4 条）分组给 4 worker；单用例模块合并成
       多条组，避免 xdist loadgroup 3.8.0 单条工作单元收尾预取死锁。
    2) `scripts/ci_test.py` 全量门禁用静态分片：设置 LH_SHARD_COUNT/LH_SHARD_INDEX
       时按「模块（文件）整包」做 LPT 均衡分成 N 片（test_回归.py 非 FreeBSD 例项
       按条均衡），每片由独立 pytest 进程（-n 0）跑，彻底规避 xdist 调度器在 worker
       崩溃/收尾时的死锁；所有用例仍各跑一次，不 skip/xfail/删减。
    3) 未显式声明超时的普通用例按平台/核数放宽：Windows 180s；POSIX 低核机（≤2 核）
       300s（原生大工程编译在 2 核并行下会超过全局 60s，真实 CI 多核仍保持 60s）；
       test_R41/loopback 等冷启动 50s 的用例并行下不被 60s 误杀；显式 timeout 保持。
    """
    import pytest

    skip_split = sys.platform.startswith("freebsd")
    _cpus = os.cpu_count() or 1

    for item in items:
        if item.get_closest_marker("timeout") is None:
            if os.name == "nt":
                item.add_marker(pytest.mark.timeout(180))
            elif _cpus <= 2:
                item.add_marker(pytest.mark.timeout(300))

    try:
        shard_count = int(os.environ.get("LH_SHARD_COUNT", "0") or 0)
        shard_index = int(os.environ.get("LH_SHARD_INDEX", "0") or 0)
    except ValueError:
        shard_count, shard_index = 0, 0

    if shard_count > 1 and 0 <= shard_index < shard_count:
        # 静态分片（ci_test.py）：按模块整包/回归例项逐条构造工作单元，LPT 贪心均衡。
        by_mod = {}
        for item in items:
            mod = item.nodeid.split("::", 1)[0]
            by_mod.setdefault(mod, []).append(item)
        units = []
        for mod, mod_items in by_mod.items():
            if mod.endswith("test_回归.py") and not skip_split:
                for it in mod_items:
                    units.append([it])
            else:
                units.append(list(mod_items))
        units.sort(key=len, reverse=True)
        shard_items = [[] for _ in range(shard_count)]
        shard_load = [0] * shard_count
        for unit in units:
            target = min(range(shard_count), key=lambda i: (shard_load[i], i))
            shard_items[target].extend(unit)
            shard_load[target] += len(unit)
        drop = set()
        for idx, group in enumerate(shard_items):
            if idx != shard_index:
                for it in group:
                    drop.add(id(it))
        items[:] = [it for it in items if id(it) not in drop]
        return

    # 默认 xdist loadgroup 分组（保留手动全量 pytest 的正确性）
    by_mod = {}
    for item in items:
        if item.get_closest_marker("xdist_group") is not None:
            continue
        mod = item.nodeid.split("::", 1)[0]
        by_mod.setdefault(mod, []).append(item)

    def _add_group(group_name, group_items):
        for it in group_items:
            it.add_marker(pytest.mark.xdist_group(name=group_name))

    singles = []
    first_multi_group = None
    for mod, mod_items in by_mod.items():
        if mod.endswith("test_回归.py") and not skip_split:
            n = len(mod_items)
            chunks = max(1, (n + 3) // 4)
            base, extra = divmod(n, chunks)
            pos = 0
            for ci in range(chunks):
                size = base + (1 if ci < extra else 0)
                gname = f"{mod}#chunk{ci}"
                _add_group(gname, mod_items[pos:pos + size])
                if size >= 2 and first_multi_group is None:
                    first_multi_group = gname
                pos += size
        elif len(mod_items) == 1:
            singles.extend(mod_items)
        else:
            _add_group(mod, mod_items)
            if first_multi_group is None:
                first_multi_group = mod

    if len(singles) == 1 and first_multi_group is not None:
        _add_group(first_multi_group, singles)
    elif singles:
        batches = [singles[i:i + 3] for i in range(0, len(singles), 3)]
        if len(batches[-1]) == 1 and len(batches) >= 2:
            batches[-2].extend(batches.pop())
        for bi, batch in enumerate(batches):
            _add_group(f"__singleton_batch_{bi}", batch)
