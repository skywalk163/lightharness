# 变更说明：`_light_re` 别名兜底（src 腿 `从 re 导入` 修复）

- 日期：2026-12-17
- 范围：`lightharness`（宿主运行时 + 导入钩子 + 单元测试）
- 相关文献：`docs/原生编译_门面适配规范.md`（T-0930）、`docs/国庆7天/Day1_light_re修复.md`

## 1. 问题现象

批 A 把 `.light` 源码中的 `导入 re` / `re.xxx` 统一改写为「从 re 导入 段落式」后，src 腿（`python 运行.py`）在导入阶段报错：

```text
错误: 模块未找到
  No module named '_light_re'
  （位置: .../stdlib/字符串工具轻量.light:13）
```

受影响的不只是批 A 改写的 `src/` 文件，宿主纯光明 stdlib 模块（`字符串工具轻量.light`、`度量.light`、`模式校验.light`、`代理工具集.light`、`代理运行时.light` 等）只要内部出现 `从 re 导入` 也会触发；入口为临时目录/任意 cwd 时同样复现。

## 2. 根因分析

1. `light/src/code_generator.py` 的 `_PYTHON_LEG_PURE_LIGHT_ALIAS = {'re'}` 会把 src 腿的 `从 re 导入 X` 编译为 `from _light_re import X`，用于规避 CPython 标准库 `re` 的 `sys.modules` 缓存抢占。
2. 宿主生效的导入钩子是 `lightharness/stdlib/_light_import_hook.py::LightFinder`。它虽然已能把 `_light_` 前缀剥成 `re.light`，但只在 `search_paths` 中查找。
3. `运行.py::_setup_paths()` 安装的搜索路径是 `[SRC, STDLIB, ROOT] + lightplugin`；生成代码引导追加的是 `[file_dir, _light_stdlib, cwd]`，都不包含编译器仓的 `stdlib/`。而 `lightharness/stdlib/` 是自包含宿主运行时 stdlib，按设计不带编译器侧纯光明门面（`re.light`、`os.light`、`sys.light`、`time.light` 等 33 个文件只在光明仓 `stdlib/` 中）。
4. 因此 `_light_re` 必然 `ModuleNotFoundError`。该问题与光明仓目录名无关：`运行.py::_find_light_merge()` 已支持 `LIGHT_MERGE`、`../light`、`../light-merge`、`../../light` 等布局，失败发生在找到编译器之后。

## 3. 解决方案（方案 A：窄别名兜底）

### 3.1 `stdlib/_light_import_hook.py`

- 新增 `_THIS_DIR`（第 40 行），记录钩子自身目录。
- 新增 `_alias_fallback_dirs()`（第 147 行），动态解析编译器侧 stdlib，不写死 `light` / `light-merge` 目录名：
  1. `$LIGHT_MERGE/stdlib`（若设置）；
  2. 从 `sys.modules` 中已加载的 `code_generator` / `light_parser_v3` / `cli.light` 的 `__file__` 反推 `<编译器仓>/stdlib`；
  3. 本钩子自身目录 `_THIS_DIR`。
- `LightFinder.find_spec()`（第 297 行起）：仅在 `fullname` 为 `_light_<名>` 别名、且宿主 `search_paths` 全部落空后，到上述兜底目录查找对应 `.light`。
  - 保持同名 `.py` 优先 / `纯光明实现` 魔数判定；
  - 不将兜底目录 `extend` 进 `search_paths`，不劫持普通模块导入或直接 `导入 re`，守住 R100 路 B 的宿主优先序。

### 3.2 `运行.py`

- `_setup_paths()` 中增加 `os.environ.setdefault('LIGHT_MERGE', LIGHT_MERGE)`（第 106 行）：把实际探测到的编译器根导出给钩子及子进程，兼容 `light`、`light-merge` 与自定义路径，同时尊重调用方显式设置。

### 3.3 未采用方案

- **把 `light-merge/stdlib` 直接加入 `search_paths`**：会让宿主 `从 字符串工具 导入 ...` 等命中兄弟仓 `.light`，重踩 R100 路 B 的宿主遮蔽问题；已拒绝。
- **复制 `re.light` 到 `lightharness/stdlib/`**：改动小但产生双份源头、后续易与光明仓 `re.light` 修复漂移，且只覆盖 `re`；仅作为紧急止血备选，非最终方案。

## 4. 测试与验证

新增 `tests/unit/test_light_re_alias_fallback.py`（166 行，9 个用例）：

1. `LIGHT_MERGE` 指向 `light` / `light-merge` 两种目录名均可解析 `_light_re`，且不污染 `search_paths`；
2. 未设置 `LIGHT_MERGE` 时按已加载编译器模块 `__file__` 反推，覆盖 `light` / `light-merge` / `custom-compiler-name`；
3. 兜底仅限 `_light_*` 别名：普通模块 `字符串工具`、直接 `import re` 不被兄弟仓劫持；宿主自身有 `re.light` 时宿主优先；
4. 兜底目录同名 `.py` 存在且 `.light` 非纯光明实现时不接管；
5. 端到端 `运行.py` 冒烟：`从 re 导入 re_搜索` 输出 `M=b`；
6. 回归：宿主纯光明 stdlib `字符串工具轻量` 内部 `从 re 导入` 输出 `abc`。

实测结果（Windows，Python 3.12，`C:\dswork\{light,lightharness,lightplugin}` 平铺布局）：

```text
pytest -q tests/unit/test_light_re_alias_fallback.py  -> 9 passed in 8.46s
pytest -q tests/unit/test_类型系统.py                 -> 28 passed in 132.83s
python 运行.py .t_re_min.light                        -> ab（rc=0）
python 运行.py .t_re_src_test.light                   -> M=b（rc=0）
```

## 5. 风险与边界

- 兜底只在 `_light_<名>` 别名且宿主搜索落空时触发；普通模块解析顺序不变。
- 若未来编译器扩展 `_PYTHON_LEG_PURE_LIGHT_ALIAS`，兜底同样按 `<名>.light` 自动适用，无需再加白名单。
- 编译器仓 `stdlib/_light_import_hook.py` 与宿主钩子仍是两份同步副本，建议后续把同样的别名兜底同步到光明仓（其 `_THIS_DIR` 本身即编译器 stdlib）。
- 本次仅修改运行时导入机制，不改变任何 `.light` 模块业务语义，也不涉及原生腿（原生腿仍按 `light-merge/stdlib` 显式 search_paths 解析）。

## 6. 变更文件清单

| 文件 | 变更 |
| --- | --- |
| `stdlib/_light_import_hook.py` | 新增 `_THIS_DIR`、`_alias_fallback_dirs()`、`find_spec` 别名兜底（+64 行） |
| `运行.py` | `_setup_paths()` 导出 `LIGHT_MERGE` 环境变量（+6 行） |
| `tests/unit/test_light_re_alias_fallback.py` | 新增 9 条单测/端到端回归（新文件） |
| `docs/变更说明_light_re别名兜底.md` | 本说明文档 |


## 7. 关联修复：Windows hive verify 假失败（缺 C 标准库头）

- 现象：`tests/unit/test_native_facade_convention.py::test_spec_examples_compile_and_basic_example_runs` 在未安装 Windows SDK/MinGW 的 Windows 机器上，`find_clang` 找到 LLVM clang（只有编译器、无 libc 头），编译 `runtime_typed.c` 报 `fatal error: 'stdio.h' file not found`，hive verify 把 `T-0984` 等泳道 2 卡片判 failed。
- 处理：测试新增 `_compile_or_skip_missing_c_headers()`，仅当 `sys.platform == "win32"` 且错误为 `运行时库编译失败` + `file not found` 时 `pytest.skip`，明确跳过原因；Linux/BSD/macOS 或装好 Windows SDK 的机器仍执行真实原生编译断言，不放宽任何产出门禁。
- 本机结果：`tests/unit/test_native_facade_convention.py` → `4 passed, 1 skipped in 18.47s`（rc=0）。
