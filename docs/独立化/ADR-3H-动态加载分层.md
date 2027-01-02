# ADR-3H 动态加载分层：核心静态挂载 / 外部受控动态加载 / JS-TS 明确不支持（T-1873）

状态：已落地并验证（Python/src 腿动态加载正例+失败诊断；原生动态加载能力声明+可读错误）
日期：2027-01-02
范围：`src/_动态加载.light`、`src/生产挂载.light`、`src/插件启停.light`、`src/插件安装.light`、`scripts/gen_static_plugin_mount.py`、`docs/插件开发指南.md`、`docs/DSH插件直用.md`、`tests/test_light_indep_3h.py`

## 1. 核心内置插件：静态挂载清单（不再默认 skip）

- 新增 `scripts/gen_static_plugin_mount.py`：只读解析 `lightplugin/集成/生产挂载.light`
  的 `导入` 清单 + `集成/工具总表.json`，输出确定性 JSON 清单或 Light 内嵌块；
  `--check src/生产挂载.light` 反跑校验内嵌块漂移（篡改必红）。
- `src/生产挂载.light` 内嵌生成的 `静态插件名表` / `静态插件工具表` / `静态插件工具总数`
  （当前主仓 lightplugin：72 插件 / 153 工具映射，重复工具 0、缺总表条目 0），并导出
  `静态插件清单/静态插件数/静态工具数统计/静态插件工具表查询/静态挂载摘要/原生动态能力声明`。
- 移除旧的原生默认跳过分支：`HARNESS_NATIVE_RUNTIME=1` 不再跳过核心挂载；
  仅显式 `HARNESS_PROD_MOUNT=skip` 保留为诊断开关并打印明确提示。
- 验证：Python/src 腿在 `HARNESS_NATIVE_RUNTIME=1` 下挂载全部核心插件（153 工具），
  工具名去重后冲突 0、回表同、输出无「跳过」。

## 2. 外部光明插件：受控运行时动态加载

- `installed.json` + 入口 `.light`（暴露 `挂载(注册表)`）保持既有协议；
  `src/插件启停.light` 的 `加载外部插件` 捕获单个插件失败并打印可读诊断，不中断核心工具表。
- `_动态加载.light`（原生腿）与 `_动态加载.py`（Python/src 腿真实现）：
  - Python/src 腿：正例外部插件动态加载并执行工具成功（测试内本地 fixture 返回
    `外部插件回声ok`）；坏插件/JS 入口失败有可读警告且不影响核心。
  - 原生腿：新增 `能力声明()` 与更完整的可读错误；不伪装加载成功、不静默跳过；
    配置 `LIGHT_PLUGIN_COMPILER` 时也明确提示当前运行时缺少动态模块装载/符号解析桥，
    需集成负责人接入随包私有编译服务。
- HMR/外部路径能力声明：`src/插件启停.light` 新增 `插件加载能力声明()`，明确
  「图模型/变更检测纯数据可用；实际热重载仅在动态加载可用后端生效」。JS/TS 入口在
  `加载外部插件` 中被显式识别并给出不支持警告。

## 3. JS/TS 明确不支持

- `src/插件安装.light` 新增 `是JS插件规格` / `JS插件不支持提示`：
  `npm:`/`pnpm:`/`yarn:`/`bun:`、`@deepseek-ai/*`、`deepseek-harness*`、
  `.js/.ts/.mjs/.cjs/.tsx/.jsx` 规格在 `安装插件` 入口即拒绝；clone 后发现
  `package.json` 且无 `.light` 入口也返回同一不支持提示。
- 文案明确：上游 deepseek-harness JS/TS/npm 插件不翻译、不按光明插件安装；
  DSH 插件桥 / Node 侧车 `mcp__dsh__*` 为 compat-only 外部依赖，不计入无 Python 验收。
- 文档：`docs/插件开发指南.md` 增补「动态加载分层」章节；`docs/DSH插件直用.md`
  增补独立化边界章节。

## 4. 能力边界与共享补丁建议（诚实登记）

| 项 | 状态 |
| --- | --- |
| 静态挂载清单生成/确定性/--check 反跑 | 通过（72 插件/153 工具，重复 0） |
| Python/src 腿 HARNESS_NATIVE_RUNTIME=1 核心挂载 | 通过（153 工具，冲突 0，无 skip 输出） |
| 外部光明插件动态加载 + 工具执行 | 通过（本地 fixture，无公网） |
| 坏插件/JS 入口失败诊断、不影响核心 | 通过 |
| JS/TS 安装命令拒绝 | 通过（npm / .ts 规格拒绝，含 compat-only 文案） |
| 原生动态加载外部 `.light` | **未实现完整执行**：原生运行时无嵌入 LLVM/编译服务桥；当前以 `能力声明()` + 可读错误 + 不影响核心启动登记；需集成负责人提供随包私有编译器/装载桥（不在 T-1873 paths） |
| 客户干净原生发布产物静态挂载核心插件 | **待集成接线**：`scripts/build_native_release.py` 的 `native_leg_paths` 不包含 lightplugin 插件源码目录，本卡 paths 不含构建脚本；已提供静态清单与生成器，建议把 lightplugin 插件源码路径加入编译搜索并用生成器产出静态导入/挂载清单后重新构建验证 |
| lightplugin 源码修改 | 无（只读消费清单）；lightplugin 本地兄弟 worktree 可能是旧版，测试优先 `~/dswork/lightplugin` 或 `LIGHTPLUGIN` |

## 5. 共享补丁建议（未改路径外文件）

- `scripts/build_native_release.py` / `native_stubs/dual_track.py`：
  按发布平台把 lightplugin 插件源码（或生成器产出的静态注册模块）加入
  `native_leg_paths`，使原生产物无需 `加载为模块` 即可静态编译核心插件；
  随后用 `scripts/gen_static_plugin_mount.py --check` 防漂移。
- 原生运行时 `runtime_typed.c`（light-merge 仓）：如要支持外部插件真正的运行时编译执行，
  需提供 dlopen/符号解析桥或随包编译服务客户端，与 `LIGHT_PLUGIN_COMPILER` 对接。

## 6. 验证命令

`python3 -m pytest -q tests/test_light_indep_3h.py`
结果见 `.hive/summary.md` 最终实测记录。
