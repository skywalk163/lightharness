# -*- coding: utf-8 -*-
# tests/__init__.py —— 让 `tests` 成为常规包（不是隐式命名空间包）。
#
# 为什么需要它：`tests/test_T0824_think_stream_perf.py` 等用例用
# `from tests.unit.test_support import ...` 跨文件复用 helper。仓库没装成包时，
# 这句只在「cwd 恰好在仓根 + 入口恰好是 python -m pytest」时才侥幸成立；
# 换 `pytest` 控制台入口、或 xdist worker 的导入顺序变化，就变成
# `ModuleNotFoundError: No module named 'tests.unit.test_support'`（run #287 的 1 error）。
# 显式包结构后，只要仓根在 sys.path（tests/conftest.py 已保证），两种入口都稳定。