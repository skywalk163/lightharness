# ADR-4E lightharness 无 Python 真实验收（M4a / M4b）

- 状态：**M4a blocked（未通过门禁） / M4b pending**；不伪造通过，不把源码腿/Python 运行器/mock 冒充无 Python 或真实 API
- 日期：2027-01-02
- 任务卡：T-1879（阶段 4，ADR-4E）
- 依赖：T-1859 / T-1867 / T-1868 / T-1869 / T-1871 / T-1873 / T-1878
- 仓库：lightharness（基线 main `0d11908`）
- 机器可读报告：`reports/light_indep/4e_m4_report.json`（schema `light.indep.4e_m4_report/v1`）
- 汇总脚本：`scripts/indep_verify_m4.py`（`--check-report` 校验结构与证据自洽）

## 1. 结论摘要

| 项 | 结论 | 证据 |
|---|---|---|
| M4a 无 Python 原生产物验收（必过） | **blocked（gate_passed=false）** | D12 过渡发布链在构建机重建 darwin-x64 原生产物失败：`NativeImportError: '会话搜索' 导入了 Python 生态/标准库模块 'unicodedata'`（rc=2，无新产物、未复用旧哈希）；且 static_core_plugins / external_dynamic_plugins / command_sandbox 均有明确未完成缺口 |
| M4b 真实 LLM API（环境门禁） | **pending** | 环境未设置 `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `LIGHTHARNESS_API_KEY` / `HARNESS_API_KEY` / `DEEPSEEK_API_KEY` 且无有效 `.env`；不用 mock 冒充真实 API |
| D10 修改预算 | **在限内（产品源文件口径）** | 10 文件 / 290 行 ≤ 10 / 500（基线 `6bb67e6e`；不含生成的标准库同步）；口径差异见 §4 |
| 无 Python 镜像 + shim | **shim 反跑自检 passed；原生产物零命中未验证** | PATH 仅 shim+clean-bin 时 `python3 -c print(1)` 命中 shim 退出 97；`python3 运行.py ...` 被 shim 拦截（rc=97，命中 1）；无新产物可跑，不虚报 0 命中 |
| 2F 范围收窄 | **已显式收窄** | 静态覆盖 354/394 = 89.85%，`full_coverage=false`；133 模块全部可 parse，单模块独立 IR 可编 53/133（缺口 80）；按 ADR-2F 不写“完整通过” |

> 本卡不修改 lightharness 业务源码/agent-loop/工具注册/沙箱语义；未改 light 仓或构建脚本。
> 验收门未过时，不把 M4a 写成 passed、不把 blocked 写成“降级通过”。

## 2. M4a 检查明细（真实命令与输出）

### 2.1 D12 过渡发布链重建原生产物（`scripts/build_native_release.py`）

- 构建机：darwin-x64（macOS x86_64），clang：`Apple clang version 14.0.0`，light 编译器取 light `origin/main`（含 T-1243 `clang_ir_compat_flags`，含 T-1867/T-1868/T-1871/T-1873 等阶段 3 合入）。
- 命令（实际执行）：
  `LIGHT_MERGE=/tmp/light_origin_main LIGHT_CLANG=/usr/bin/clang python3 scripts/build_native_release.py --build --out-dir /tmp/lh_m4_build --json`
- 输出：rc=2，无 `native-release-manifest.json` 产出，无新产物哈希：
  `错误: 原生编译失败（platform=darwin-x64，entry=examples/运行Web服务器.light）：NativeImportError: '会话搜索' 导入了 Python 生态/标准库模块 'unicodedata'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。`
- 产物记录：`artifact=null`，`artifact_sha256=null`，`reused_old_artifact_hash=false`（明确不复用 `docs/native_release_notes.md` 历史四平台产物哈希）。
- 根因（T-1879 新发现）：T-1871 的依赖守卫只以 `src/总入口.light` 为入口（133 模块、0 Python 依赖），但 D12 构建入口是 `examples/运行Web服务器.light`（175 模块，+42），经 `web服务器` 引入：
  - `src/会话搜索.light:21` `从 unicodedata 导入 normalize, category`；
  - `src/异步代理.light:29` `导入 asyncio`；
  - `src/重试.light:26` `从 事件循环 导入 事件循环`（unresolved）。
- 依据路径：`native_stubs/dual_track.native_leg_paths` 未含 lightplugin 插件源码，原生产物静态核心插件也未接线（ADR-3H §4）；因此即使补掉上述依赖，仍需补静态插件接线与原生动态加载才可能达到 M4a。

### 2.2 guard 闭包与 2F 覆盖

| 入口 | 闭包 .light 数 | Python 生态依赖 | unresolved | 结果 |
|---|---:|---|---|---|
| `src/总入口.light`（T-1871 guard 口径） | 133 | 无（评审白名单仅被桩遮蔽的 codecs/ctypes） | 无 | ok=true |
| `examples/运行Web服务器.light`（D12 构建入口） | 175 | `asyncio`（src/异步代理.light:29）、`unicodedata`（src/会话搜索.light:21） | `事件循环`（src/重试.light:26） | ok=false（exit 1） |

2F 报告（light `reports/light_indep/2f_closure_report.json`，T-1859）：`coverage_summary.totals = 354/394 supported = 89.85%`，`full_coverage=false`；guard 133 模块全部可 parse（133/133），单模块独立 IR 探测可编 53/133（39.85%，缺口 80，以 unresolved_imported_symbol 为主）；`m4_scope_narrowing.narrowed=true`，明确把 80 个模块 IR 缺口、Python 生态依赖（codecs/ctypes/shutil/tempfile）、未支持内建、全闭包工程可执行产物/运行语义对拍列为 out-of-scope/followup。
本卡不把 2F 的 89.85% 写成完整通过；并且补充发现 2F/3G2 的入口口径差：D12 构建入口还多出 asyncio/unicodedata 两项与 42 个模块。

### 2.3 无 Python 镜像 + shim 反跑

- 环境为 **sanitized PATH + 记录型 Python shim 模拟**（`image_kind=sanitized_path_python_shim`），`real_clean_container_or_os_verified=false`；未在真实无 Python/无 clang 容器或独立机运行。
- shim 自检：`python3 -c print(1)` → exit 97、shim 命中 1（passed）。
- 源码腿控制：`python3 运行.py examples/运行Web服务器.light -- --cli --help` → exit 97、shim 命中 1（`blocked_by_shim`）；按 ADR-0G，源码腿不能作为无 Python 通过证据。
- 原生产物零命中：无新产物，`native_artifact_run.status=unverified`，`shim_hits=null`（不把不适用写成 0 命中）。

### 2.4 关键能力矩阵（逐项命令与状态）

| 能力 | 关键命令（原生产物） | 状态 | 输出/阻断原因 |
|---|---|---|---|
| agent-loop | `./lightharness-darwin-x64 --cli --help` + 本地 mock 流式对话 | blocked | 未执行：D12 原生构建阻断（`NativeImportError` unicodedata），无新产物 |
| 工具注册 | `./lightharness-darwin-x64 --cli --help` 注册表挂载/冲突检查 | blocked | 同上 |
| 文件读 | `./lightharness-darwin-x64 --cli` 读临时工作区文件 | blocked | 同上 |
| 文件写 | `./lightharness-darwin-x64 --cli` 写临时工作区文件 | blocked | 同上 |
| 文件搜索 | `./lightharness-darwin-x64 --cli` 搜索临时工作区 | blocked | 同上 |
| 文件编辑 | `./lightharness-darwin-x64 --cli` 编辑临时工作区文件 | blocked | 同上 |
| HTTP / 本地 TLS | `./lightharness-darwin-x64` 本地 mock + 本地 TLS 端点 | blocked | 代码接线已由 T-1867（light origin/main POSIX mbedTLS）与 T-1868（TLS 门面/健康字段）合入；`runtime_verified=false`，原生产物未产出 |
| 静态核心插件 | `./lightharness-darwin-x64 --cli` 静态核心插件挂载 | blocked | ADR-3H §4：`build_native_release.py` 的 `native_leg_paths` 未包含 lightplugin 插件源码目录，原生产物静态核心插件尚未接线 |
| 外部动态插件 | `./lightharness-darwin-x64 --cli` 外部 `.light` fixture | blocked | ADR-3H §2/§4：原生腿未实现动态模块装载/符号解析桥，仅有能力声明+可读错误；源码腿正例不计入无 Python |
| 会话持久化 | `./lightharness-darwin-x64 --cli` 会话落盘 `sessions/_index.json` + jsonl | blocked | 未执行：D12 原生构建阻断，无新产物 |
| 命令执行类沙箱 | native_stubs fail-closed 桩回归 | **degraded** | 沙箱统一/探测/进程树等 native_stubs 不提供真实原生沙箱执行；`counted_as_normal_run=false`、`excluded_from_m4_normal=true`，显式登记且不混入照常运行 |

## 3. D10 修改预算核对表

- 依据 ADR-0G（T-1849）D10 定稿：`files_max=10`、`lines_max=500`，不含生成的标准库同步；基线取阶段 3 前最后一次 main 提交 `6bb67e6e12e7de65de013a14369559ab28db6c34`。
- 产品源文件口径（`src/*.light` + `native_stubs/*.light` + `native_stubs/*.txt` + `运行.py`）：**10 文件 / 290 行**（新增 260、删除 30）→ **within_budget=true**。

| 文件 | +行 | -行 | 变更行 |
|---|---:|---:|---:|
| `native_stubs/native_dep_guard_allow.txt` | 7 | 0 | 7 |
| `native_stubs/降级能力.light` | 32 | 0 | 32 |
| `src/_动态加载.light` | 14 | 2 | 16 |
| `src/web服务器.light` | 22 | 4 | 26 |
| `src/原生入口.light` | 4 | 2 | 6 |
| `src/插件启停.light` | 11 | 0 | 11 |
| `src/插件安装.light` | 22 | 1 | 23 |
| `src/沙箱_bwrap.light` | 38 | 12 | 50 |
| `src/沙箱探测.light` | 0 | 1 | 1 |
| `src/生产挂载.light` | 110 | 8 | 118 |

- 排除项透明披露：
  - 生成的标准库同步（`stdlib/`，T-1871 D8）：24 文件 / 7345 行，按 D10 明确排除；
  - 生成清单/快照 JSON（`native_stubs/3g2_manifests.json`、`d8_stdlib_manifest.json`、`dual_track_snapshot.json`）：3 文件 / 1185 行，生成证据不混入产品预算；
  - 工具脚本/文档/测试（`scripts/check_stdlib_drift.py`、`scripts/gen_static_plugin_mount.py`、ADR 文档、`tests/test_light_indep_*.py`）：11 文件 / 1910 行，另列不计入 D10。
- 风险披露：若把工具脚本/测试/文档也计入 10 文件/500 行，会超预算；本报告采用 ADR-0G 预算表对应的产品运行文件口径，并把全部旁路改动数量公开列出，便于复核。

## 4. M4b 真实 LLM API（环境门禁）

- 状态：**pending**（显式）。当前环境 5 个 API key 均未设置（`OPENAI_API_KEY`、`ANTHROPIC_API_KEY`、`LIGHTHARNESS_API_KEY`、`HARNESS_API_KEY`、`DEEPSEEK_API_KEY` 均缺），仓库无 `.env`。
- 未使用 mock 结果冒充真实 API 验收（`mock_not_counted_as_real_api=true`）；无真实请求、无计费。
- 签名/公证凭据缺失属发布治理项，单列：`signing=blocked`、`notarization=blocked`，不阻断 M4b pending 判定，也不得对外称已发布。

## 5. 阶段 3 已清依赖、D8/D13 同步与剩余边界

| 依赖/任务 | 状态 | 说明 |
|---|---|---|
| T-1867 ADR-3C2a POSIX mbedTLS | 已合入 light origin/main | `reports/light_indep/3c2_tls_report.json`：`backend.posix=mbedTLS`，`backend.windows=Schannel`；运行期原生 TLS 验证仍待原生产物 |
| T-1868 ADR-3C2b TLS 门面/健康字段 | 已合入 lightharness main | `docs/独立化/ADR-3C2b-lightharness-TLS门面.md`、`tests/test_light_indep_3c2b.py`；原生产物未产出故 `runtime_verified=false` |
| T-1869 ADR-3F L4 显式开关 | 已合入 light origin/main | lightharness/lightplugin 无 L4 块；原生腿不支持语言不静默回退 Python |
| T-1871 ADR-3G2 依赖清零 + D8/D13 | 已合入，但 guard 入口口径不覆盖构建入口 | stdlib 119（synced 29/fork 90/deferred 12）；`3g2_manifests.json` guard 132（重算 133）、native_leg 闭包 129；构建入口 175 新暴露 asyncio/unicodedata 与 unresolved 事件循环（见 §2.2） |
| T-1873 ADR-3H 动态加载分层 | 源码腿通过，原生腿有明确缺口 | 静态核心插件挂载清单/生成器已落地；原生静态插件接线缺失、原生外部动态加载未实现；JS/TS 明确拒绝 |
| T-1878 ADR-4D lightplugin 回归 | 已完成（task/T-1878，待 lightplugin 主线合入） | 冻结 76 清单 / 77 注册 / 163 工具；运行桥兼容 3 插件/8 工具不计无 Python；纯光明候选 74 条/155 工具；jet-hub 不纳入 |

D13 桩处置（`native_stubs/3g2_manifests.json`，9 项，均 `m4_normal_run=false`、`counted_as_cleared=false`）：沙箱统一、沙箱探测、沙箱_bwrap、沙箱_freebsd、沙箱_seatbelt、沙箱_windows、进程树、gate0/ssl（及其它登记项）均为 degraded/deprecated；本卡 `command_sandbox` 显式标 degraded，不混入照常运行。

## 6. 未验证 / 降级 / 剩余风险与补丁建议

未验证（逐项如实登记）：
- 客户干净机（真实无 Python、无 clang 容器/独立机）运行 lightharness 原生产物：**未验证**（无新产物）；
- 原生产物 agent-loop、工具注册、文件读写/搜索/编辑、HTTP/本地 TLS、会话持久化、静态核心插件、外部动态插件冒烟：**blocked（未执行）**；
- 真实 LLM API 验收：**pending**（缺 API key）；
- 签名/公证：**blocked**（凭据缺失，发布治理项）；
- linux-x64 / windows-x64 / darwin-arm64 原生产物：**未验证**（仅构建机 darwin-x64 尝试且失败）。

剩余风险与缺口（不越界修改，交集成负责人另立卡）：
1. 为 `unicodedata` 提供纯光明原生门面（normalize/category 最小实现或改用原生字符串归一化），让 `异步代理` 不再直接 `导入 asyncio`（改纯光明事件循环/协程适配），并修复 `事件循环` 等编译闭包缺口；重跑 D12 构建。
2. 按 ADR-3H §5，把 lightplugin 插件源码或静态注册模块加入 `scripts/build_native_release.py` 的 `native_leg_paths`，用 `scripts/gen_static_plugin_mount.py --check` 防漂移。
3. 提供原生动态插件装载桥（dlopen/符号解析或随包私有编译服务）后再验外部动态插件；命令执行沙箱需真实原生实现上线后才能从 degraded 移出。
4. 在具备 API key 的环境补做 M4b 真实 LLM API 冒烟（脱敏记录），同时完成平台签名/公证与真实干净机复跑。

## 7. 验证命令

```bash
python3 scripts/indep_verify_m4.py --light-root /tmp/light_origin_main --report reports/light_indep/4e_m4_report.json
# 报告已写入 reports/light_indep/4e_m4_report.json
# M4a=blocked（gate_passed=False） M4b=pending D12=blocked D10=10 文件/290 行 within=True
python3 scripts/indep_verify_m4.py --check-report reports/light_indep/4e_m4_report.json
# OK report reports/light_indep/4e_m4_report.json: m4a=blocked m4b=pending d10=10/290 within=True
python3 -m pytest -q tests/test_light_indep_4e.py
# 8 passed in 1.84s
```
