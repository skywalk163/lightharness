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

   启动时，光明插件「DSH插件桥」在 `挂载(注册表)` 里仅当 `node` 存在、配置文件存在且 `enabled != false` 时，自动把 `dsh` 条目合并进 mcp 配置（保留其它 server；失败只打印警告，不拖垮启动）。

4. **启动 lightharness**：总入口先 `挂载全部插件` 再 `挂载MCP服务器`，因此同一次启动即可看到 `mcp__dsh__<工具名>`（例如夹具插件 `dsh-text-stats` 的 `mcp__dsh__text_stats`）。改插件列表/配置后需重启 lightharness 生效。

5. **排查**：

   ```bash
   node lightplugin/插件/DSH插件桥/sidecar/host.mjs probe --profile <profile 绝对路径>
   ```

   看返回 JSON 的 `plugins[].status` / `reason` 与 `tools[]`；也可在对话里调 `DSH桥状态` 查看配置、node、侧车、mcp 条目与 probe 摘要。设置 `HARNESS_MCP_TOOLS=0` 可整体关闭所有 MCP 工具（含 `mcp__dsh__*`）。

## 光明插件「DSH插件桥」

位置：`lightplugin/插件/DSH插件桥/`。它只做「安装 / 配置 / 自动接线」，不翻译插件、不实现工具本体。三个管理工具（默认不进 `基础白名单`，属插件管理面）：

- `DSH桥状态`：查看 `~/.lightharness/dsh-bridge.json` 是否存在/有效、profile、mcp 配置路径与 `dsh` 条目是否存在、node/侧车路径、是否可用；可用时附 probe 摘要（已加载/跳过插件数、工具名清单）。
- `DSH桥同步`：配置缺失时写默认配置；解析 node 绝对路径并探测侧车；把 `dsh` 条目幂等合并进当前 mcp 配置；返回 `{ok, 工具数, 工具名, 插件状态, mcp路径, 配置路径, 错误}`。
- `DSH桥安装`：参数 `规格`（npm 包名 / 本地路径 / Git 规格）；用 pnpm 装进 `<HARNESS_ROOT>/profiles/web`，成功后自动执行一次同步。

与 `插件执行.light` 的关系：直接复用同一套 npm profile（`profiles/web`）与 pnpm 安装目录，不另建第二套插件世界；光明原生插件的启停/面板逻辑保持不变。

## 限制与后续

- **仅工具类 dsh 插件**：依赖 `ctx.tools` / `logger` 的插件可直接加载；注入 `llm` / `sessions` / UI / command 等未提供服务的插件会在 probe/状态里标成 `skipped: missing_service:<名>`（不崩、可诊断），不是「所有 dsh 插件直接可用」。
- **需本机 Node**：无 node 时光明插件静默不接线、不写 mcp 配置；侧车/同步/安装会给出明确错误。
- **MVP 不解析** `cordis.patch.yml` / bundle patch 展开，只按 profile 的 `package.json` dependencies 与 `node_modules` 发现插件。
- **重启生效**：改配置、装/禁用插件后需重启 lightharness；暂不做热更新。
- 本桥不替换、不改动已经用光明原生复刻的插件；原生光明插件仍走原方式。
- 后续：bundle YAML 展开、更多 dsh 服务适配（UI/LLM 等）不在当前 MVP 范围。