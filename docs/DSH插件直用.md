# DSH 插件直用：不翻译，经 MCP 接入

lightharness 不把 deepseek-harness（dsh）的 JS/TS 插件翻译成光明，而是用 **Node 侧车原样加载**，再经 **MCP stdio** 接进现有 MCP 客户端，让上游工具以 `mcp__dsh__<工具名>` 出现在模型工具面。

## 架构一段话

```
dsh 插件（npm，JS/TS，导出 apply(ctx)，工具经 ctx.tools.register/defineTool 注册）
        │ 原样 apply，不翻译
        ▼
Node 侧车 host.mjs（probe 清单 / serve 提供 MCP stdio 服务器）
        │ MCP stdio（协议 2024-11-05，逐行 JSON-RPC 2.0）
        ▼
lightharness 现有 mcp客户端 → 工具名 mcp__dsh__<原工具名>
        │ 预设过滤对 mcp__* 通配放行
        ▼
standard 工具面 → 模型直接可见、可直接调用
```

关键原则：**不翻译**上游插件；**不改核心装配**；**不改白名单/预设计数**。上游工具走 `mcp__*` 通配，不会被塞进 `基础白名单`。

## 快速上手

1. **确认 Node**：需要 Node ≥20（推荐 22.19+/24，与 dsh 对齐）。

   ```bash
   node --version
   ```

2. **安装/准备 dsh 插件到共享 profile**：复用 `插件执行.light` 的同一个 npm profile（`<HARNESS_ROOT>/profiles/web`，默认 `lightharness/sessions/profiles/web`，即 `profiles/web`）。

   ```bash
   cd lightharness/sessions/profiles/web
   pnpm add <包名|本地路径|Git规格>
   ```

   也可以在 lightharness 里调用光明工具 `DSH桥安装`（参数 `规格`），效果等价并会自动同步 mcp 配置。

3. **生成配置与 mcp 条目**：调用光明工具 `DSH桥同步`（需要 lightplugin 的生产挂载生效）。它会探测侧车，并把 `dsh` 条目幂等合并进当前 mcp 配置。也可以手动在 mcp.json（路径优先级：`HARNESS_MCP_CONFIG` > 数据根/mcp.json > `HARNESS_HOME/mcp.json` > `~/.lightharness/mcp.json` > `HARNESS_ROOT/mcp.json` > 当前目录/mcp.json）写入：

   ```json
   {
     "mcpServers": [
       {
         "name": "dsh",
         "command": "<node 绝对路径>",
         "args": [
           "<lightplugin 绝对路径>/插件/DSH插件桥/sidecar/host.mjs",
           "serve",
           "--profile",
           "<profile 绝对路径>"
         ]
       }
     ]
   }
   ```

   注意 `command` 必须是 node 绝对路径；`host.mjs` 是侧车入口。配置可写在 `~/.lightharness/dsh-bridge.json`（可用 `DSH_BRIDGE_CONFIG` 覆盖）：

   | 字段 | 默认值 | 含义 |
   |---|---|---|
   | `enabled` | `true` | 是否允许启动自动接线与同步；`false` 时挂载零副作用 |
   | `profile` | `<HARNESS_ROOT>/profiles/web` | dsh 插件所在 profile 的绝对目录 |
   | `plugins` | `null` | `null` 表示加载 profile dependencies 的全部包；数组则限定包名（侧车 `--plugins a,b`） |
   | `disabled` | `[]` | 禁用的包名列表（侧车 `--disabled x,y`） |
   | `serverName` | `"dsh"` | MCP 服务器名，决定工具前缀 `mcp__<serverName>__` |
   | `hostModules` | `[]` | 宿主共享模块目录列表，透传为 `--host-modules d1,d2`（见「提高真实生态覆盖率」） |
   | `autoStubServices` | `true` | 缺失宿主服务用容错桩满足，透传为 `--auto-stub-services` |
   | `applyTimeoutMs` | `8000` | 单个插件 `apply` 超时毫秒数，透传为 `--apply-timeout <ms>` |
   | `quietPluginStderr` | `false` | 屏蔽插件来源 stderr（计数不输出），透传为 `--quiet-plugin-stderr` |

   启动时，光明插件「DSH插件桥」在 `挂载(注册表)` 里仅当 `node` 存在、配置文件存在且 `enabled != false` 时，自动把 `dsh` 条目合并进 mcp 配置（保留其它 server；失败只打印警告，不拖垮启动）。

4. **启动 lightharness**：总入口先 `挂载全部插件` 再 `挂载MCP服务器`，因此同一次启动即可看到 `mcp__dsh__<工具名>`（例如夹具插件 `dsh-text-stats` 的 `mcp__dsh__text_stats`）。改插件列表/配置后需重启 lightharness 生效。

5. **排查**：

   ```bash
   node lightplugin/插件/DSH插件桥/sidecar/host.mjs probe --profile <profile 绝对路径> \
     --host-modules <dsh-home>/profiles/node_modules --auto-stub-services \
     --apply-timeout 8000 --quiet-plugin-stderr
   ```

   看返回 JSON 的 `plugins[].status` / `reason` / `stubbedServices`、`tools[]`、顶层 `hostModules` / `durationMs`（`--quiet-plugin-stderr` 时还有 `pluginStderrBytes`）。`reason` 为 `missing_service:<名>` 表示缺服务（可开 `--auto-stub-services`，或关掉以观察真实缺失），`apply_timeout:<ms>ms` 表示该插件 `apply` 超时。也可在对话里调 `DSH桥状态` 查看配置、node、侧车、mcp 条目与 probe 摘要（含生效 `hostModules` 与各插件 `stubbedServices`）。设置 `HARNESS_MCP_TOOLS=0` 可整体关闭所有 MCP 工具（含 `mcp__dsh__*`）。

## 提高真实生态覆盖率

真实 dsh 生态插件常见两种形态：`import '@deepseek-ai/dsh-*'`（宿主内置包）与 `inject: ['credentials', 'commands', 'llm', ...]`（多个宿主服务）。R228 给侧车与光明插件加了四个开关，让这类插件至少能被探测、加载并注册工具，同时明确边界。

### 配置字段（`dsh-bridge.json` 新增）

| 字段 | 默认值 | 透传为 |
|---|---|---|
| `hostModules` | `[]` | `--host-modules d1,d2`（每项规范化绝对路径、去空） |
| `autoStubServices` | `true` | `--auto-stub-services` |
| `applyTimeoutMs` | `8000` | `--apply-timeout <ms>`（非法或 `<=0` 回落 8000） |
| `quietPluginStderr` | `false` | `--quiet-plugin-stderr` |

旧配置缺这些字段时自动回落默认值；`DSH桥同步` / `DSH桥状态` 会返回生效的 `hostModules` 与各插件 `stubbedServices`；`DSH桥同步` 写回的 `dsh` 条目 args 顺序固定：`--profile` → `--plugins` → `--disabled` → `--host-modules` → `--auto-stub-services` → `--apply-timeout` → `--quiet-plugin-stderr`（`--profile` 只出现一次）。

### 侧车 CLI 开关

| 开关 | 默认 | 说明 |
|---|---|---|
| `--host-modules <d1,d2>` | 自动探测 | 宿主共享模块目录；可重复或用 `=` 形式，也支持 env `DSH_BRIDGE_HOST_MODULES`（逗号或 `path.delimiter` 分隔） |
| `--auto-stub-services` | 侧车默认关（光明插件配置默认 `true`） | 缺失服务用一等桩 `commands`/`credentials`/`settings`/`llm`/`slots`/`locale` + 通用容错 Proxy 满足；插件 entry 标 `stubbedServices` |
| `--apply-timeout <ms>` | probe 8000 / serve 0（不限） | 单插件 `apply` 超时，超时记 `apply_timeout:<ms>ms` 并继续后续插件，迟到注册被屏蔽 |
| `--quiet-plugin-stderr` | 关 | 屏蔽插件来源 stderr，只计数不输出（probe report 顶层 `pluginStderrBytes`） |

probe 也做了硬化：报告顶层带 `hostModules` / `durationMs`，插件 entry 带 `durationMs`（有桩时带 `stubbedServices`）；stdout 写完后强制退出，避免插件 `apply` 中遗留的定时器/句柄把 probe 挂住。

### 自动探测 host 模块目录与指向共享目录

未显式传 `--host-modules` 时，侧车按以下顺序自动探测并去重（只保留实际存在的目录）：

1. `<profile>/../node_modules`（即共享 profile 的 `profiles/node_modules`）
2. `$DSH_HOME/profiles/node_modules`（设置了 `DSH_HOME` 时）
3. `~/.dsh/profiles/node_modules`

也可以在工作树的 `dsh-bridge.json` 里显式指向 dsh 共享模块目录（用绝对路径，不写死盘符或账号）：

```json
{
  "hostModules": ["<dsh-home>/profiles/node_modules"],
  "autoStubServices": true,
  "applyTimeoutMs": 8000,
  "quietPluginStderr": true
}
```

解析优先级：CLI `--host-modules` > env `DSH_BRIDGE_HOST_MODULES` > 自动探测。解析插件 `import '@deepseek-ai/dsh-*'` 时插件本地依赖仍优先，`hostModules` 只做兜底。

常见坑：

- **pnpm 严格布局**：共享目录不一定把宿主包提升到顶层 `node_modules`，实际位置可能在 `.pnpm` 下或未安装宿主包；需指向真正含 `@deepseek-ai/dsh-*` 的 `node_modules`，否则仍会 `error: Cannot find package`。
- **损坏链接**：`hostModules` 或 `node_modules` 里指向不存在路径的符号链接 / 损坏 junction 会让 Node 解析失败；先手动确认目录与软链有效。
- **目录不存在**：自动探测会忽略不存在的目录；显式传入但不存在同样不生效，排查时先看 probe report 的 `hostModules` 是否包含期望目录。

### 兼容矩阵（实测）

本机对真实 dsh 插件的探测结论（只说明加载与工具面，不代表真实服务语义已完整兼容）：

| 插件类别 | 例子 | 基础模式 | 加 hostModules | 加 auto-stub | 是否有模型工具 |
|---|---|---|---|---|---|
| 工具类 | `dsh-text-stats`（夹具） | `loaded`，注册工具 | 同基础 | 同基础（可配合桩） | 是 |
| LLM 适配器类 | `dsh-providers-hub`、`dsh-llm-workbuddy` | `error: Cannot find package`（import `@deepseek-ai/dsh-credentials` / `@deepseek-ai/dsh-llm`） | 可继续加载 | 缺失服务用容错桩后可继续加载 | 不一定：取决于插件自身是否注册工具 |
| UI/会话类 | `dsh-roam`（`inject: ['webServer','connection','sessions','typertGateway']`） | `skipped: missing_service:*` | 仍 `skipped`（服务缺失） | 可继续加载，但 UI 路由/会话不工作 | 否（不产生模型工具） |
| 副作用类 | `dsh-trae-api` | `loaded`，0 工具；`apply` 会起本地代理并打印认证日志 | 同基础 | 同基础，可配 `quietPluginStderr` 收敛日志 | 否（0 工具；probe 需注意超时与副作用） |

### 边界说明

- **容错桩不是真实服务**：`autoStubServices` 只是让插件 `apply` 走完并注册工具；插件注册的工具若真调用 LLM/会话语义，仍可能报错，错误会以 MCP `isError` 返回（`mcp__dsh__*` 工具结果里可读）。
- **UI/slots 插件不产生模型工具**：可加载不等于可用，UI 路由/面板不会因桩而工作。
- **apply 有副作用**：probe 与 serve 都会执行插件 `apply`；`applyTimeoutMs` 只限制单插件 `apply` 时长，`quietPluginStderr` 只屏蔽并计数 stderr，均不代表加载第三方插件无副作用。
- **损坏链接仍会失败**：`hostModules` 里的损坏符号链接不会自动修复，需要手动确认。

## 光明插件「DSH插件桥」

位置：`lightplugin/插件/DSH插件桥/`。它只做「安装 / 配置 / 自动接线」，不翻译插件、不实现工具本体。三个管理工具（默认不进 `基础白名单`，属插件管理面）：

- `DSH桥状态`：查看 `~/.lightharness/dsh-bridge.json` 是否存在/有效、profile、mcp 配置路径与 `dsh` 条目是否存在、node/侧车路径、是否可用；可用时附 probe 摘要（已加载/跳过插件数、工具名清单、生效的 `hostModules` 与各插件 `stubbedServices`）。
- `DSH桥同步`：配置缺失时写默认配置；解析 node 绝对路径并探测侧车；把 `dsh` 条目幂等合并进当前 mcp 配置；返回 `{ok, 工具数, 工具名, 插件状态, hostModules, mcp路径, 配置路径, 错误}`，插件状态带 `stubbedServices` 时原样透出。
- `DSH桥安装`：参数 `规格`（npm 包名 / 本地路径 / Git 规格）；用 pnpm 装进 `<HARNESS_ROOT>/profiles/web`，成功后自动执行一次同步。

与 `插件执行.light` 的关系：直接复用同一套 npm profile（`profiles/web`）与 pnpm 安装目录，不另建第二套插件世界；光明原生插件的启停/面板逻辑保持不变。

## 限制与后续

- **覆盖范围有限**：工具类 dsh 插件可直接加载并暴露工具；LLM 适配器类即使配了 `hostModules` 与 `auto-stub`，也只在插件自身注册工具时才有模型工具，容错桩不提供真实 LLM/凭据/会话语义；UI/会话类（如 `dsh-roam`）可加载但无模型工具，UI 路由不工作。不要预期任意 dsh 插件零配置即可用。
- **需本机 Node**：无 node 时光明插件静默不接线、不写 mcp 配置；侧车/同步/安装会给出明确错误。
- **MVP 不解析** `cordis.patch.yml` / bundle patch 展开，只按 profile 的 `package.json` dependencies 与 `node_modules` 发现插件。
- **重启生效**：改配置、装/禁用插件后需重启 lightharness；暂不做热更新。
- **第三方 apply 副作用**：probe 与 serve 都会执行 `apply`；`applyTimeoutMs` 与 `quietPluginStderr` 只做超时与 stderr 收敛，不是沙箱。
- 本桥不替换、不改动已经用光明原生复刻的插件；原生光明插件仍走原方式。
- 后续：bundle YAML 展开、真实 UI/LLM 服务语义适配等不在当前 MVP 范围。

---

## 独立化边界（ADR-3H / T-1873 补充）

- 上游 deepseek-harness 的 **JS/TS 插件（npm 包 / Cordis 扩展）不支持直接安装**：
  lightharness 不翻译 JS/TS 插件，也不提供 Node/Cordis 加载器；`插件安装` 会明确拒绝，
  提示改用光明插件或 DSH 插件桥。
- `mcp__dsh__*` 系列的 DSH 插件桥 / Node 侧车属于 **显式外部依赖 / compat-only**，
  依赖外部 Node 运行时，**不计入无 Python / 干净镜像验收**；无 Python 核心路径只验收
  核心内置插件静态挂载清单（`scripts/gen_static_plugin_mount.py` 生成）与原生可执行的
  光明插件闭包。
