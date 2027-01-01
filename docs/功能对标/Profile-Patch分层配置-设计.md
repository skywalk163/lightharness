# Profile / Patch 分层配置设计（对齐 DSH：profile → bundles → patch）

> 状态：设计稿（T-1826，2027-01-01）；**本轮不实现**，只落设计与 proposed Note。
> 判据：`tests/test_T1826_profile_patch_design.py`。

## 0. 结论摘要

- lightharness 当前配置是扁平的：`.env`（运行参数/模型）+ `plugins.json`（启停）+ `installed.json`（外部插件），三套各自为政，没有"运行模式"这一层。
- 拟按 DSH 的分层模型收敛为三层：**profile → bundles → patch**；**顺序即语义**；**patch 必须重述整行**（不是只写差异）。
- 现有 `profiles/web` 只是占位（`bundles: []`、`cordis.patch.json` 为 `[]`），`src/启动配置.light` 已有 profile 清单/初始化/patch 组合的纯逻辑可复用，但缺统一的 profile 选择入口与"整行替换"语义。
- **本轮不实现**：不改任何 `src/` 配置解析代码，不改 `profiles/web` 占位文件，只新增本设计文档、proposed Note 与静态判据测试。

## 1. 现状盘点（设计输入）

| 配置面 | 位置 | 形状 | 现有读写点 |
|--------|------|------|-----------|
| 模型与运行参数 | `.env` / 进程环境变量 | 扁平 `KEY=VALUE`（`OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`、`HARNESS_PRESET`、`HARNESS_MAX_STEPS`、`HARNESS_SANDBOX_MODE` 等） | `src/启动配置.light`、各运行入口读环境变量 |
| 插件启停 | `<数据根>/plugins.json` | `{插件名: true/false}`；键缺失=默认启用，显式 `false`=停用 | `src/插件启停.light`、`src/web服务器.light` 的插件面板设置接口 |
| 外部插件安装清单 | `<数据根>/installed.json` | `[{name, 路径, 入口}]` | `src/插件安装.light` |
| DSH profile 占位 | `profiles/web/package.json`、`profiles/web/cordis.patch.json` | `dsh.profile.bundles: []`、`patchReload: "live"`；patch 文件是 JSON 数组 `[]` | `src/启动配置.light`（`初始化profile` 建骨架） |
| profile/patch 纯逻辑 | `src/启动配置.light` | 目录解析、清单读写、`加载补丁层` / `合并配置` / `应用补丁` / `组合条目`、启动参数三态（`profile` / `dump-config` / `plugin`） | 对齐上游 `profile.ts` + `args.ts` |
| 插件面板启停写 patch | `src/插件执行.light` `设置启用` | 每行 `{"id": id, "disabled": 停用}` 追加/改写进 `cordis.patch.json` | 与 `plugins.json` 双写 |

关键差距（本设计要解决的）：

1. **没有统一的 profile 选择入口**：运行模式、插件启停、外部插件清单是三份互不引用的状态，无法回答"某个运行模式下到底装载了哪些条目"。
2. **补丁是差异式浅合并**：`合并配置` 对同 id entry 的 `config` 做"后写覆盖先写、未写键保留"；`设置启用` 只写 `{id, disabled}` 一行。这与 DSH「patch 必须重述该行需要的每一个键」的整行语义不同。
3. **bundles 是空占位**：没有 bundle 层解析；光明不引 Node 模块解析（`require.resolve`），bundle 目录只能由调用方显式注入。

## 2. 叠加模型：profile → bundles → patch

三层从上到下：

- **profile**：一种运行模式的具名配置单元。目录 `profiles/<name>/`，清单在 `package.json` 的 `dsh.profile`：
  - `bundles`：**有序** bundle 名数组（层叠加顺序）；
  - `patchReload`：`live`（改动热生效）或 `startup`（下次启动生效）。
- **bundle**：一组插件条目的封装（基础层），自带一层 patch 作为默认配置。bundle 目录由调用方显式注入（不依赖 Node 模块解析）。bundles 数组的顺序决定层顺序。
- **patch**：叠加在 bundle 之上的覆盖层，文件 `profiles/<name>/cordis.patch.json`，内容是一个 JSON 行数组。层顺序固定为：各 bundle 自带 patch（按 `bundles` 顺序）→ profile 自身的 `cordis.patch.json`（用户层，**永远最后应用**）。

叠加的产物是一张**最终 entry 表**（`组合条目(layers)`）：本次启动实际装配的插件/配置条目，每行至少含 `id`。

合并规则（本设计口径，替代现行浅合并）：

1. **整行替换**：同 `id` 的后一行**整行取代**前一行的全部字段（不做 config 字典浅合并，不保留前行中后行没写的键）。
2. **位置沿用首次出现**：同 `id` 被后层整行替换时，它在最终 entry 表中的位置不变（首次出现的顺序）；新 `id` 追加到表尾。
3. **insert 语义**：一层里的 `insert` 项等于"该层内追加若干新行"，仍按行序应用；新行同样是完整行。
4. **没有隐式继承**：任何一行都不从前层"借"键；前层唯一留下的影响是"该 id 是否已被引入及其位置"。

## 3. 顺序即语义

顺序不是排版细节，而是配置语义本身，禁止任何把顺序归一化的写回（排序、set 去重、JSON 重排字段以外不许动数组顺序）：

1. **`bundles` 数组顺序 = 层叠加顺序**：后层整行覆盖前层同 `id` 行。调换两个 bundle 的位置就是配置变更。
2. **同层内 patch 行顺序 = 后行覆盖前行**：同一 `id` 在一层出现多次时，最后一行生效。
3. **profile 用户 patch 层固定最后**：用户覆盖永远压过 bundle 默认值。
4. **最终 entry 表顺序 = 首次出现顺序**：覆盖不移动位置、新 `id` 追加到表尾——它决定插件装载与工具注册顺序，从而影响提示装配与工具面呈现。

推论：

- `package.json` 的 `dsh.profile.bundles` 写回必须保序（现有 `同bundles` / `写bundles` 已保序，继续保持）。
- 任何"顺序敏感"的变更（增删 bundle、交换 patch 行、插入新 id）都应按配置变更处理：需要重载/失效判定的，以最终 entry 表或层顺序为指纹，不能只比字典相等。
- 文档与错误提示必须带 `file:行号`，便于定位"是哪一层的哪一行覆盖了哪一行"。

## 4. patch 重述整行

**规则**：一行 patch 必须写全该行需要的**每一个键**——`id` + 该行的全部语义字段（如 `disabled`、`config` 的完整内容等），**不是只写差异**。

正确示例（整行重述）：

```json
[
  {"id": "demo-plugin", "disabled": false, "config": {"level": "debug", "retries": 3}},
  {"id": "demo-plugin", "disabled": true, "config": {"level": "debug", "retries": 3}}
]
```

错误示例（只写差异，旧语义下靠浅合并勉强生效）：

```json
[
  {"id": "demo-plugin", "config": {"level": "debug"}},
  {"id": "demo-plugin", "disabled": true}
]
```

为什么要整行重述：

- **每层可独立读懂**：读最后一层就知道最终值，不需要把前层"拼"出来；评审与排障只盯一行。
- **消除半覆盖**：浅合并会让后行漏写的键"残留"前层值，形成来源不明的混合配置；整行替换下漏写键 = 非法行（校验报错）而不是悄悄继承。
- **删除方式明确**：重述整行时不写某键就是删掉它，不需要单独的删除语法。
- **与顺序即语义配合**：后层整行覆盖前行，无需 diff/三方合并，也不存在"哪层改了哪个键"的归属争议。

校验口径（设计，本轮不实现）：`加载补丁层` 时逐行要求必需键齐全；同 `id` 重复出现按整行替换处理，若后行缺必需键则报错并给出 `file:index`。

与现状的差距：现行 `合并配置` 是 `config` 浅合并（后写覆盖先写、未写键保留），`插件执行.设置启用` 只写 `{"id","disabled"}` 一行——两者都是"差异式"，迁移时需按整行补齐（见第 5 节）。

## 5. 与现有 .env / plugins.json / installed.json 的映射与迁移路径

### 5.1 映射

| 旧配置面 | 归入新分层的位置 | 映射规则 |
|----------|------------------|----------|
| `.env` 中的密钥（`OPENAI_API_KEY` 等） | **不进 profile**，仍留 `.env` / 进程环境 | profile 只声明需要的键名与默认值，不落密钥值；优先级：进程环境变量 > `.env` > profile 默认值 |
| `.env` 中的运行参数（`HARNESS_PRESET`、`HARNESS_MAX_STEPS`、`HARNESS_SANDBOX_MODE` 等） | profile 的条目 `config` / 模式默认层 | 按运行模式分到对应 profile 的 patch 行里整行重述；`.env` 仅作显式覆盖 |
| `plugins.json` 的显式 `false` 项 | profile 用户 patch 层中该插件 `id` 的一行 | 行形如 `{"id": 插件名, "disabled": true, ...该行其余键全量}`；键缺失=默认启用，不为缺失项生成行 |
| `plugins.json` 的显式 `true` 项 | 同上的 `disabled: false` 整行 | 用于覆盖 bundle 默认停用的插件；普通默认启用项无需写行 |
| `installed.json` 的每条 `{name, 路径, 入口}` | profile 的本地插件条目（或并入一个本地 bundle） | 一插件一行 entry：`id`=name、入口=入口；仅在启用该 profile 时加载 |
| `profiles/web/package.json` 的 `bundles: []` 占位 | 第一个真实 profile（`web`）的 manifest | 填入真实有序 bundles；`patchReload: "live"` 保留 |

### 5.2 迁移路径（分阶段、每阶段可回滚）

- **阶段 0（本轮）**：只出设计文档 + proposed Note（`0004-patch必须重述整行.md`）+ 静态判据测试；不改任何运行时代码与占位文件。
- **阶段 1 影子读取**：启动时同时读旧三件套与新 profile 分层，各产出一份生效 entry 表，只打日志比对、不替换真源；比对 diff 为零才进下一阶段。
- **阶段 2 单写切换**：以 `profiles/web` 为默认 profile；写操作（插件面板启停等）改为写 `cordis.patch.json` 的**整行**；`plugins.json` / `installed.json` 降级为只读导出（反向生成，兼容旧插件 UI 与工具）。
- **阶段 3 清理**：删除旧写路径；`.env` 只保留密钥与显式覆盖项；删除 `bundles: []` 这类占位。

迁移不变量：迁移期结束前，生效的工具集、模型端点、启停结果与旧版逐项一致；每阶段保留回到上一阶段的开关，diff 非零即回滚。

## 6. 四种运行模式对应的 profile 草图

对应现有四种 Agent 模式（`docs/配置参考.md`「模式与方法」：`standard` 标准 / `cordis` 创造 / `ptc` PTC / `minimal` 极简）；启动形态（Web / CLI / MCP）与工作方法维正交，不单独成为 profile 轴。以下只是字段形状示意，**不是最终 JSON**，bundle 名与字段名开工时按实际清单定：

| profile | bundles（有序草图） | patch 要点（整行重述） |
|---------|---------------------|------------------------|
| `standard`（默认） | `["@deepseek-ai/dsh-base"]` | 全套内置工具启用；`config.preset: "standard"`；`transcriptView: "standard"` |
| `cordis`（创造） | `["@deepseek-ai/dsh-base", "<插件创作 bundle>"]` | 追加插件创作/面板类工具行；外部插件条目（来自 `installed.json` 映射）启用 |
| `ptc`（PTC） | `["@deepseek-ai/dsh-base", "<PTC bundle>"]` | 放开程序化工具调用相关条目；工具可见性/过滤按 PTC 口径整行重述 |
| `minimal`（极简） | `["@deepseek-ai/dsh-base-minimal"]` | 只留读/写/编辑/命令与收尾类工具，其余条目 `disabled: true` 整行写出 |

## 7. 开工触发条件

满足任一条件即另立任务卡开工（本轮不排期、不动手）：

- **插件数量到规模**：需要按运行模式裁剪/分组工具集（同一套插件在不同模式下要不同开关），或 `plugins.json` 的显式覆盖条目多到无法人工核对（如 ≥20 条），或新增插件需要 bundle 级默认 patch 才能工作。
- **需要第二种运行模式**：除当前默认入口外出现第二个必须独立配置的运行入口（如 `minimal`/headless 无人值守、sdk、acp），且两个模式共用同一套 `.env`/`plugins.json` 会产生冲突（一边要启用、一边要停用同一插件或同一参数）。
- 触发后的推进顺序固定为第 5.2 节的阶段 1 → 阶段 2 → 阶段 3，每阶段单独验收。

## 8. 本轮不实现

- **本轮不实现** profile/patch 的任何运行时代码：不改 `src/启动配置.light`、`src/插件启停.light`、`src/插件安装.light`、`src/插件执行.light`、`src/web服务器.light` 等任何 `src/` 文件。
- 不改 `profiles/web/` 占位文件；不新增配置开关；不写迁移脚本。
- 本轮交付物仅三件：本设计文档、proposed Note `.agents/notes/proposed/config/0004-patch必须重述整行.md`、静态判据测试 `tests/test_T1826_profile_patch_design.py`。
