# ADR-3G2 依赖清零与 D8/D13 标准库快照同步

- 任务卡：T-1871（阶段 3 第二波，3G2；依赖 T-1862 / T-1867 / T-1868 / T-1870）
- 日期：2027-01-02
- 改动范围（仅任务卡 paths）：`stdlib/`、`native_stubs/`、`src/沙箱_bwrap.light`、
  `src/沙箱_windows.light`（未改，保留原生/Python 腿分支）、`src/沙箱探测.light`、
  `scripts/check_stdlib_drift.py`、本 ADR、`tests/test_light_indep_3g2.py`。
- 未改 light-merge 标准库源码（只读调用其工具/参考 canonical 快照）；未重写
  agent-loop、工具注册、沙箱语义，未新增 Python 生态运行时依赖。

## 1. D8：light-merge/stdlib 快照与漂移检查

### 1.1 canonical 与方法

- canonical = `light-merge/stdlib`（本次取 light 仓 `origin/main@8e225266a0d3cda21a373385d400609a65cd21a7`，
  126 个 `.light`；`/tmp/light_main` 只用于本地导出对拍，仓内不写死外部路径）。
- `scripts/check_stdlib_drift.py` + `native_stubs/d8_stdlib_manifest.json`：
  - `synced`：必须与 canonical 同名文件 sha256 完全一致；
  - `fork`：显式登记（原因、canonical sha256（独有模块为 null）、本地 sha256），
    本地内容变化或 canonical 基线变化都会阻断；
  - `deferred`：canonical 有、但因 lightharness 旧路径/Python 腿兼容暂未纳入快照的模块，
    若突然出现在快照且未登记分类同样阻断；
  - 所有 `.light` 强制 LF；`--light-merge <root>` 可选实时 canonical 对拍；
    退出码 1 表示漂移（已反跑验证：改 synced、改 fork、加未登记文件、删 synced、CRLF、
    改实时 canonical 六种情况均能红）。

### 1.2 快照结果（如实计数）

| 分类 | 数量 | 说明 |
| --- | --- | --- |
| lightharness/stdlib `.light` 总数 | 119 | 原 96 个 + 增量纳入 canonical 新增 23 个 |
| `synced`（逐字节等于 canonical） | 29 | 含 17 个原本已一致共享模块 + 12 个纯光明 canonical 新增模块 |
| `fork` | 90 | 5 个 lightharness 独有 + 74 个 lightharness 本地共享覆盖（`lightharness_local_override`） + 11 个 canonical 新增双实现去魔数适配（`canonical_new_adapted_no_magic`） |
| `deferred`（canonical 有但暂未纳入） | 12 | 见下 |

**全量覆盖实测**：直接把 canonical 126 个 `.light` 覆盖到 lightharness/stdlib 后，
`tests/unit/test_stdlib_import_contract.py` 7 项旧门禁转红（双实现魔数遮蔽 Python 腿、
canonical 新导出面与 lightharness 现有 `.py`/`src` 符号冲突、`农历.py` 缺 14 符号等）。
按任务卡“不重写 agent-loop/沙箱语义、旧路径无新增红、只改 paths 内文件”的约束，回退为
“canonical 一致优先 + 不兼容共享模块显式登记本地 fork + 冲突新增模块登记 deferred”，
所有 90 个 fork 与 12 个 deferred 均在 manifest 写明原因，不做静默漂移。

- 5 个 lightharness 独有 fork（`kind=lightharness_unique`）：`UTF8增量解码器.light`、
  `事件循环.light`、`代理运行时.light`、`套接字.light`、`流式TLS.light`（流式TLS 为
  T-1868/ADR-3C2b 版，含 3C2a 原生适配与 Python 腿兼容；待上游化到 light-merge）。
- 12 个 deferred：`os.light`（canonical 缺 `src` 依赖的 `stat`）、`农历.light`、
  `中国传统节日.light`、`高级文件.light`、`字符串工具.light`、`拼音转换.light`
  （现有 `.py` 语法错误）、`图像处理基础.light`、`数据结构.light`、`数据验证.light`、
  `缓存.light`、`网络请求.light`、`进度条.light`（均为 `.light` 导出面与现有 `.py`
  不一致，纳入会使旧导入契约红；待后续卡迁移 `.py`/`src` 后同步，不冒充已清零）。
- 双实现安全：所有快照中与同名 `.py` 并存的 `.light` 前两行不含“纯光明实现”魔数
  （canonical 新增双实现去魔数适配，旧契约测试保持绿）。

### 1.3 漂移检查命令与实测

```bash
python3 scripts/check_stdlib_drift.py
# [stdlib-drift] lh=119 synced=29 fork=90 deferred=12 live_canonical=False
# OK   (exit 0)
python3 scripts/check_stdlib_drift.py --light-merge /tmp/light_main
# OK   (exit 0, live_canonical=True)
```

## 2. 执行路径 Python 生态依赖清零

### 2.1 基线依赖逐项处置

任务基线闭包曾出现 6 项 Python 生态依赖（codecs / ctypes / locale / shutil / signal /
tempfile）。本卡处理后：

| 依赖 | 状态 | 处置 |
| --- | --- | --- |
| `shutil` | 已消除（执行路径） | `src/沙箱_bwrap.light` 去掉 `导入 shutil`，`shutil.which` 改纯光明 `_查找命令`（`PATH` 分割 + `路径连接` + `文件存在`/`目录存在`，覆盖 `.exe/.bat/.cmd`）；`src/沙箱探测.light` 删除未使用的 `导入 shutil` |
| `tempfile` | 已消除（执行路径） | `src/沙箱_bwrap.light` 去掉 `导入 tempfile`，`冒烟工作区根()` 改用 `环境变量("TMPDIR"/"TEMP"/"TMP"/"PWD")` + `目录存在` 校验，兜底 `"."`（存在、非根） |
| `os` | 已消除（沙箱封装的依赖） | `src/沙箱_bwrap.light` 去掉 `导入 os`（原仅用于 `os.getcwd()` 兜底，已由 PWD/`.` 替代） |
| `codecs` / `ctypes` | 永久非执行路径白名单（不计清零） | 仅出现在 canonical `stdlib/进程树.light`；原生解析顺序下该文件被 `native_stubs/进程树.light`（fail-closed 降级桩）遮蔽，不进入执行路径。登记在 `native_stubs/native_dep_guard_allow.txt`（评审白名单），并在桩处置中显式标 degraded、不计清零；未来真实原生进程树实现上线后必须移除白名单 |
| `locale` / `signal` | 当前闭包 0 命中 | 不再出现在 `native_dep_guard.py` 对 `src/总入口.light` 的闭包扫描中；未加入 allow |

### 2.2 门禁实跑结果（light-merge `tools/ci/native_dep_guard.py` 只读调用）

以 light `origin/main@8e225266` 的 canonical stdlib 为 `--root`（测试从 light 仓
`git archive origin/main tools/ci/native_dep_guard.py stdlib` 只读导出到临时目录）：

```bash
# 1) 原生解析口径（native_stubs 前置）：0 Python 依赖 / 0 unresolved
python3 tools/ci/native_dep_guard.py --entry <lightharness>/src/总入口.light \
  --root <light_origin_main> --extra-search <lightharness>/native_stubs --json
# -> ok=true, closure_light_count=132, python_dependencies=[], unresolved=[]

# 2) 静态 guard 默认口径（不带 native_stubs）+ 评审白名单：仅被遮蔽的 codecs/ctypes 为 allowed
python3 tools/ci/native_dep_guard.py --entry <lightharness>/src/总入口.light \
  --root <light_origin_main> --allow <lightharness>/native_stubs/native_dep_guard_allow.txt --json
# -> ok=true, closure_light_count=133, python_dependencies=[codecs(allowed=true), ctypes(allowed=true)], unresolved=[]
```

## 3. D13：两份闭包清单与 native_stubs 处置落盘

落盘位置：`native_stubs/3g2_manifests.json`（机器可读，含两份完整文件/模块清单与桩处置表），
并在本 ADR 摘要如下：

| 清单 | 口径 | 数量 | 结果 |
| --- | --- | --- | --- |
| `guard_manifest` | `native_dep_guard.py` 静态门禁视角（`--extra-search native_stubs`，同导入名优先当前文件目录） | 132 `.light` | ok=true，0 Python 依赖，0 unresolved |
| `native_leg_closure_manifest` | 按 `scripts/build_native_release.py` 的 `dt.native_leg_paths(include_gate0=False)` 搜索顺序（`native_stubs → src → stdlib → light-merge/stdlib`）BFS | 129 `.light`（src 92 / stdlib 32 / native_stubs 3 / light-merge 2） | 0 Python 依赖，0 unresolved；沙箱三件套/进程树解析到 native_stubs fail-closed 桩 |

两份清单独立落盘、口径不同（132 vs 129），测试中会重算 native BFS 与 guard 结果并断言与
manifest 一致（防止过期）。

### 3.1 桩处置（显式 degraded / 不计清零 / 从 M4“照常运行”剔除）

| 模块 | 文件 | 状态 | M4 照常运行 | 计入清零 | 原因 |
| --- | --- | --- | --- | --- | --- |
| 沙箱统一 | native_stubs/沙箱统一.light | degraded | 否 | 否 | fail-closed 降级桩，无真实原生沙箱执行能力 |
| 沙箱探测 | native_stubs/沙箱探测.light | degraded | 否 | 否 | 固定返回不可用 |
| 沙箱_bwrap | native_stubs/沙箱_bwrap.light | degraded | 否 | 否 | 不执行真实 bwrap |
| 沙箱_freebsd | native_stubs/沙箱_freebsd.light | degraded | 否 | 否 | 不执行真实 jail |
| 沙箱_seatbelt | native_stubs/沙箱_seatbelt.light | degraded | 否 | 否 | 不执行真实 seatbelt |
| 沙箱_windows | native_stubs/沙箱_windows.light | degraded | 否 | 否 | 不执行真实 Windows ACL token |
| 进程树 | native_stubs/进程树.light | degraded | 否 | 否 | fail-closed 桩；canonical 进程树被其遮蔽（codecs/ctypes 仅非执行路径 allow） |
| gate0/ssl | native_stubs/gate0/ssl.light | deprecated_degraded_stub | 否 | 否 | 旧 Gate0 回环明文 ssl 最小桩；T-1868/3C2b 后 TLS 生产路径走 3C2a mbedTLS/Schannel，本桩仅历史兼容 |
| gate0/codecs | native_stubs/gate0/codecs.light | deprecated_degraded_stub | 否 | 否 | 旧 Gate0 UTF-8 最小桩；生产路径由纯光明 UTF8增量解码器/canonical 模块承接 |

- `native_stubs/降级能力.light` 增加 `桩处置表`、`M4照常运行剔除清单`、`M4照常运行项()`、
  `gate0/legacy` 字段，健康响应 JSON 增加 `stub_dispositions`、`m4_normal_run`、
  `m4_normal_run_excluded`、`gate0_legacy_stubs`、`stubs_counted_as_cleared=false`；
  保留旧健康契约字段（`stubs` 仍为 7 个 BATCH0 模块，`mode=native-degraded-stub` 等），
  旧测试 `tests/unit/test_native_security_gate.py` 全绿。
- 原生实际闭包 0 Python 依赖不代表沙箱能力已实现；3G2 只完成依赖清零与如实降级登记，
  真实沙箱执行能力为 0，桩不计入清零，已从 M4“照常运行”项剔除。

## 4. HARNESS_NATIVE_RUNTIME 兼容确认

- 未改写原生分支：`stdlib/系统接口.light` 仍设置 `HARNESS_NATIVE_RUNTIME=1`；
  `src/会话存储.light`、`src/web服务器.light`、`stdlib/HTTP服务端.light`、
  `src/生产挂载.light` 的 `HARNESS_NATIVE_RUNTIME` 分支保持原样（测试断言存在）。
- 快照同步保留 `stdlib/系统接口.light` 等主体模块兼容版本，旧导入契约 10 passed，
  双轨快照门禁通过（`native_stubs/dual_track_snapshot.json` 已重生成，批0 模块在原生腿
  全部解析到 `native_stubs/`）。

## 5. 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 本卡测试 | `python3 -m pytest -q tests/test_light_indep_3g2.py` | `8 passed in 4.87s` |
| 旧导入契约 | `python3 -m pytest -q tests/unit/test_stdlib_import_contract.py` | `10 passed in 6.17s`（快照定稿后复跑 18 passed 合并结果） |
| 沙箱/降级/安全旧测试 | `python3 -m pytest -q tests/test_T0547_bwrap后端.py tests/test_T0565_探测冒烟.py tests/unit/test_native_security_gate.py` | `30 passed in 19.80s` |
| 双轨快照门禁 | `python3 -m pytest -q tests/unit/test_native_stubs_dual_track.py::test_dual_track_import_snapshot_gate` | `1 passed in 2.19s` |
| 漂移检查 | `python3 scripts/check_stdlib_drift.py` | OK（exit 0） |
| 漂移反跑 | 测试内改 synced/fork/未登记/缺失/CRLF/实时 canonical | 全部 exit 1（红） |
| guard 原生口径 | light origin/main `native_dep_guard.py` + `--extra-search native_stubs` | ok=true, 132 闭包, 0 Python 依赖 |

**环境既有失败说明**：`tests/unit/test_native_stubs_dual_track.py` 中 8 个原生编译/冒烟
旧用例在本机默认 sibling `light-merge`（detached 旧检出）+ Apple clang14 下因 LLVM IR
`ptr` 语法需 `-mllvm -opaque-pointers` 失败（与 T-1868 旧测试同源的既有工具链兼容问题，
本卡未修改该测试及 light-merge 编译器/runtime；该文件非本卡 paths）；同文件导入解析快照
门禁已通过。

## 6. 未验证 / 边界与后续

- Windows / Linux / FreeBSD 实机未执行（本机仅 macOS x86_64；沙箱封装改动为 Python 腿
  逻辑验证 + 静态门禁；原生 leg 由 native_stubs 遮蔽）。
- `tests/unit/test_stdlib_import_contract.py` 里 canonical 全量覆盖会红的 12 个 deferred
  模块与 74 个共享 override 尚未清零，均已在 `native_stubs/d8_stdlib_manifest.json`
  显式登记原因；待上游接收 fork 或后续卡迁移 `.py`/`src` 后重新同步快照。
- 快照基于 light `origin/main@8e225266`；T-1862（light stdlib HTTP/JSON 等）与 T-1867
  尚未合入该 canonical（另外流式TLS fork 已包含 T-1868 版本）。canonical 前进时
  `check_stdlib_drift.py --light-merge` 会变红，需重新同步/更新 manifest，不静默通过。
- `native_stubs/native_dep_guard_allow.txt` 仅允许被 fail-closed 桩遮蔽的
  codecs/ctypes；真实原生进程树实现上线后必须删掉该白名单，并把进程树桩从 M4 剔除表
  移除（同时重新评估 M4 照常运行项）。
