# T-1308 启动提速：纯光明模块编译结果磁盘缓存（`_light_import_hook`）

## 结论
已定位并修复启动慢。根因不是 Mac 特有 bug，而是**每次启动都重新编译 200+ 个纯 `.light` 模块**（原 `_CODE_CACHE` 只在进程内存里，退出即丢）。本机 Mac 是 2015 款 Intel i5-5250U @1.6GHz（x86_64），单核解析/代码生成这些模块约 28s；FreeBSD 机器 CPU 快得多，所以同样的编译量体感不慢。现给 `stdlib/_light_import_hook.py` 加了进程外磁盘编译缓存（`marshal` 字节码），本机实测冷启动 **27.8s → 热启动 4.0s**（约 7 倍，省 ~24s）；FreeBSD 同样受益。

## 改动文件（git diff --stat）
```
 CHANGELOG.md                          |   8 +
 README.md                             |   2 +
 docs/配置参考.md                       |  15 +++
 stdlib/_light_import_hook.py          | 173 ++++++++++++++++++++++++++++++++-
 tests/test_T1308_startup_cache.py     | 新增（未跟踪，5 用例）
 4 files changed, 193 insertions(+), 5 deletions(-)
```

## 实现要点
- `stdlib/_light_import_hook.py`：
  - 新增 `_CODE_OBJ_CACHE`（进程内 (path, stdlib_dir) → code object）；
  - 新增磁盘缓存 `_get_module_code → _disk_cache_file / _load_disk_code / _store_disk_code`：生成 Python 源码后 `compile()` 为 code object，`marshal.dumps` 写入 `<cache>/<xx>/<sha>.lightc`，文件头 `LHL1 + importlib.util.MAGIC_NUMBER`；
  - 缓存键：源码内容 SHA-256 + `light_path` 绝对路径 + `stdlib_dir` 绝对路径 + 编译器指纹；编译器指纹 = Python 版本 + 编译器关键源文件（`code_generator.py / light_parser_v3.py / parser_core.py / parser_stmt.py / parser_expr.py / lexer.py`）的路径+mtime_ns+size+SHA-256 内容，按 `sys.path` / `LIGHT_MERGE` 找 `code_generator.py`，冷/热启动下落一致（不依赖已 import 的编译器模块）；进程内只算一次；
  - 缓存目录：`HARNESS_LIGHT_CACHE_DIR` > `$HARNESS_HOME/cache/light` > `~/.lightharness/cache/light`；
  - 关闭开关：`LIGHT_NO_CACHE=1` / `NO_CACHE=1` / `HARNESS_LIGHT_CACHE=0`；
  - 写盘用 `tempfile.mkstemp` 同目录临时文件 + `os.replace` 原子替换；读损坏/头不符/marshal 失败/目录不可写全部静默回退即时编译，绝不让 import 失败；
  - `_compile_light(light_path, stdlib_dir, source=None)` 保留旧调用兼容（新增可选 source 避免重复读文件），`LightLoader.exec_module` 改走 `_get_module_code` 执行 code object；`.py` 优先、纯光明魔数、`_light_` 别名兜底、标准库保护规则均未动。
- 文档：`CHANGELOG.md` 顶部新增 T-1308 条目；`README.md` 环境变量表加 `HARNESS_LIGHT_CACHE_DIR` 与 `LIGHT_NO_CACHE/NO_CACHE/HARNESS_LIGHT_CACHE` 两行；`docs/配置参考.md` 新增「启动编译缓存（T-1308）」小节（目录/开关/失效规则）。

## 实测（本机 Mac，HARNESS_WEB_NO_OPEN=1 HARNESS_WEB_LIFETIME=1 HARNESS_WEB_MOCK=1）
- 未优化基线（旧代码）：「能力清单」首次输出 27–40s，「web 服务已启动」约 33–46s（两次实测 46.09s / 33.01s）。
- 优化后（独立缓存目录，无显式 LIGHT_MERGE，走默认 `../light`）：
  - 冷启动（空缓存）：started = **27.58s**，total = 28.91s，rc=0；
  - 热启动（复用缓存）：started = **4.67s**，total = 5.93s，rc=0。
- 优化后（显式 LIGHT_MERGE=light-merge）：冷启动 **27.83s** → 热启动 **4.04s**（缓存文件 209 个）。
- 首次启动仍会编译并落盘（一次性成本）；之后启动直接载入字节码。

## 验证输出
1) 本卡判据 `python -m pytest -q tests/test_T1308_startup_cache.py -s`：
```
.....
5 passed in 51.17s
```
覆盖：冷启动写缓存/热启动命中不重写（mtime/size 不变）、源码变更失效、`LIGHT_NO_CACHE=1` 不写缓存、缓存损坏回退、真实入口冷热启动（`warm < cold*0.5` 且 `warm < cold-3s`）。

2) 相关回归（同一批命令）：
- `tests/unit/test_light_re_alias_fallback.py`、`tests/unit/test_stdlib_import_contract.py`、`tests/test_T0451_技能目录.py`、`tests/test_T1305_delta_list.py` 等 34 passed；
- `tests/unit/test_native_dynamic_import_gate.py` 中 2 条原生编译用例失败（`declare i32 @dv_agen_await_next(ptr, ptr)` → clang `expected type`），已在未改动的 main 上单跑复现同样失败，属本机 clang/原生编译环境既有问题，与 T-1308 无关。

## 使用提示
- 默认缓存写在 `~/.lightharness/cache/light`；首次用新代码启动会自动生成，之后启动即命中；可随时整目录删除。
- 若某次启动想确认不是缓存问题：`LIGHT_NO_CACHE=1 python 运行.py examples/运行Web服务器.light`。
- 正在运行的旧 Web 服务需重启一次才会用上缓存；重启后第一次仍约 28s，此后约 4s。
