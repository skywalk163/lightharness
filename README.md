# lightharness —— 用光明复刻 DeepSeek Harness

**用「光明」中文编程语言 1:1 复刻 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)（agent 智能体框架）。**

复刻的目的不是照抄代码，而是**在实践中检验光明这门语言**：把原版框架的每一个核心子系统用光明重新实现一遍，凡是"写不出来、写出来是错的、绕不过去"的地方，就是光明需要改进的清单。

![lightharness 三步上手：启动服务 → 配置模型 → 开始对话](docs/images/lightharness-quickstart.gif)

> **想改执行层，但不知道从哪下手？** 这套框架我们自己在用；要把它接到具体业务上（工具、插件、过审规则），
> 可以让我们做一次适配或代跑（付费）：[quye.com/solutions.html](https://quye.com/solutions.html) · hello@quye.com
> 开源部分永久免费，用不着为「使用」付钱。

---

## 环境准备（目录布局）

本工程**不是独立跑得起来的**：它把「光明编译器」和「插件生态」当外部依赖，按**兄弟目录**查找。

### 第一步：一键拉齐三仓（别手搓）

```bash
# 在任意目录执行；默认克隆到 ./lightharness-deps，克隆完自动跑冒烟
bash scripts/fetch-deps.sh
```

Windows 上直接用原生 PowerShell（**不需要装 Git Bash**）：

```powershell
# Windows PowerShell 5.1+ 与 PowerShell 7 均可
powershell -File scripts\fetch-deps.ps1

# 已装 PowerShell 7 时也可以直接：
pwsh -File scripts\fetch-deps.ps1

# 拉完进 lightharness 验证：
cd lightharness-deps\lightharness
python 运行.py examples/冒烟.light     # 有输出即环境已通
```

脚本把 `light`、`lightplugin`、`lightharness` 三个仓克隆到同一层目录下平铺：

```text
lightharness-deps/
├── light/          # 光明编译器（判定标准：目录下有 src/）
├── lightplugin/    # 插件生态（含 集成/生产挂载.light —— 总入口 必需）
└── lightharness/   # 本工程
```

它还会校验三仓的标志物（`light/src`、`lightplugin/集成`、`lightharness/运行.py`）并冒烟一次；
**退出码 0 = 三仓到位且 `python 运行.py examples/冒烟.light` 有输出**。

常用选项（两个脚本语义一一对应，只是前缀写法不同）：

| `fetch-deps.sh` | `fetch-deps.ps1` | 作用 |
|------|------|------|
| `--dir DIR` | `-Dir DIR` | 目标目录（默认 `./lightharness-deps`，也可用环境变量 `LIGHTHARNESS_DEPS_DIR`） |
| `--mirror gitcode\|github` | `-Mirror gitcode\|github` | 仓库基址（默认 `gitcode`，国内直连；也接受自定义基址 URL） |
| `--depth 1` | `-Depth 1` | 浅克隆，只取最新一版（快，CI 推荐） |
| `--branch NAME` | `-Branch NAME` | 指定分支（三仓共用） |
| `--no-pull` / `--no-run` | `-NoPull` / `-NoRun` | 已存在的仓不更新 / 只拉仓不冒烟 |
| `--dry-run` | `-DryRun` | 只打印将要执行的命令，不动磁盘 |

某个仓要从别处拉（内网 Gitea、私有镜像）时单独覆盖 URL（环境变量两种脚本通用）：

```bash
LIGHT_REPO=<url> LIGHTPLUGIN_REPO=<url> LIGHTHARNESS_REPO=<url> bash scripts/fetch-deps.sh
```

```powershell
$env:LIGHT_REPO='<url>'; $env:LIGHTPLUGIN_REPO='<url>'; $env:LIGHTHARNESS_REPO='<url>'
powershell -File scripts\fetch-deps.ps1
```
脚本可重复执行：已存在的仓走 `git pull --ff-only`，不会重复克隆；克隆失败会清掉半成品目录。

### 一个容易踩的坑：缺 `lightplugin` 时报 `No module named '生产挂载'`

`src/总入口.light` 的 `从 生产挂载 导入 挂载全部插件`
会报 `No module named '生产挂载'`，于是**几十个 example 集体红**——看着像代码坏了，
其实只是依赖仓没并排放。反过来，`运行.py` 对缺 `lightplugin` 是静默容忍的（路径表返回空），
所以它不会主动告诉你「缺的是哪个仓」。

所以症状出现时**先跑一次拉依赖脚本（`fetch-deps.sh` / `fetch-deps.ps1`），再怀疑代码**。

部署到别的路径时用两个环境变量覆盖：`LIGHT_MERGE=<编译器根>`、`LIGHTPLUGIN=<插件根>`
（`fetch-deps.sh` / `fetch-deps.ps1` 冒烟时会自动把这两个变量指向它刚拉下来的目录）。

---

## 快速上手（5 分钟）

### 1. 启动 Web 服务

```bash
cd lightharness-deps/lightharness     # 拉依赖脚本拉下来的目录；也可换成你自己的克隆路径
python 运行.py examples/运行Web服务器.light
```

服务启动后会**自动打开浏览器**，地址类似：

```
http://127.0.0.1:54321/?token=xxxxxxxxxxxxxxxx
```

> 首次启动默认是 **mock 模式**（不需要 API Key，用内置模拟模型回复），可以直接体验界面和流式对话。

### 2. 配置真实大模型

首次打开页面（mock 模式或未配置时）会**自动弹出配置面板**，填入三项：

| 字段 | 示例 | 说明 |
|------|------|------|
| API Key | `sk-xxxxxxxx` | 大模型服务商的密钥 |
| Base URL | `https://api.deepseek.com` | API 端点（不需要加 `/chat/completions`，自动拼接） |
| 模型名 | `deepseek-chat` | 模型名称 |

点「保存并连接」后**立即热更新**，无需重启服务。

也可以**手工编辑 `.env`** 文件（参考 `.env.example` 模板）：

```env
OPENAI_API_KEY=sk-xxxxxxxx
OPENAI_BASE_URL=https://api.deepseek.com
OPENAI_MODEL=deepseek-chat
```

支持任何 OpenAI 兼容接口：DeepSeek、智谱（`https://open.bigmodel.cn/api/paas/v4`）、通义、Ollama（`http://localhost:11434/v1`）等。

### 3. 开始聊天

在输入框输入消息，按 Enter 发送，agent 会**逐字流式回复**。支持多轮对话、停止生成、设置按钮随时重新配置模型。

---

## jet hub（本地提供商枢纽）

DeepSeek Harness 的 **jet hub 插件**（`dsh-providers-hub`，旧名 `dsh-codearts-auth`）会把十几个 AI 编码
提供商的账号池聚合成一个本地 OpenAI 兼容网关（缺省 `127.0.0.1:8326`，密钥在
`~/.dsh/openai-gateway/api-key`）。lightharness 直接消费这个网关，模型 ID 与 DSH 完全一致
（如 `codearts/GLM-5.2`、`deepseek-official/deepseek-flash`）：

```bash
# 1) 只看枢纽里有哪些模型
$env:HARNESS_CMD='jet-hub'; python 运行.py examples/运行CLI.light

# 2) 以枢纽为模型来源跑一轮（自动发现地址/密钥/模型）
$env:HARNESS_PROVIDER='jet-hub'
$env:HARNESS_MSG='你好'; python 运行.py examples/运行CLI.light

# 3) Web 设置页：模型 → jet-hub 卡片 → 选模型 → 使用此模型（写 .env 并热更新）

# 4) chat 框下方 ◈ 模型选择器：每个会话单独选模型（内置 + jet-hub 全部模型，互不影响）
```

> 会话级模型选择对齐 DSH：`GET /api/models?session=<id>` 给出目录与当前模型，
> `POST /api/sessions/<id>/model` 写入该会话（存 `<会话根>/session-models.json`），
> 每轮请求按「请求 model > 会话已存 > 全局 .env > 内置默认」解析。

细则（发现顺序、环境变量、接口形状、联调记录、与 DSH 的差异）见
**[docs/jet-hub接入.md](docs/jet-hub接入.md)**。

---

## 插件

侧栏"插件"面板里可以：

- **启停**内置插件（开关即时生效，状态记在 `plugins.json`）；
- **展开卡片**看该插件给 agent 挂了哪些工具；
- **通过 GitHub 添加外部插件**：输入框填 `owner/repo` 或完整 URL，回车即 `git clone` 并动态加载。

写给用户的操作说明、写给开发者/agent 的插件编写规范（目录结构、`挂载(注册表)` 模板、测试、踩坑清单）见 **[docs/插件开发指南.md](docs/插件开发指南.md)**。

上游 deepseek-harness 的 JS/TS 工具插件不翻译直接复用：由 Node 侧车原样加载并经 MCP 暴露为 `mcp__dsh__*`，配置与步骤见 **[docs/DSH插件直用.md](docs/DSH插件直用.md)**。

---

## 命令行使用

```bash
# 冒烟测试（验证环境，无需 API Key）
python 运行.py examples/冒烟.light

# 第一个 Agent（需配置 DEEPSEEK_API_KEY 或 HARNESS_API_KEY；未配置会给中文指引）
python 运行.py examples/你好.light

# CLI 交互模式
python 运行.py examples/运行CLI.light

# Web 服务（自动开浏览器）
python 运行.py examples/运行Web服务器.light
```

## 模型面工具名（线名）

模型在请求里看到的 `tools[].function.name` 是**语义线名**：由语义名 `<域>.<动作>` 的点号转写成 `<域>__<动作>`（T-0534）。常用的几个：

| 线名（`function.name`） | 用途 |
|------|------|
| `workflow__todo_write` | 整表替换待办清单（本轮规划） |
| `workflow__goal` | 跨轮目标推进 / 完成 / 暂停 |
| `web__search` / `web__fetch` | 外部检索与抓正文 |
| `shell__run` | 跑命令 |
| `ctx__select_blocks` | 上下文压缩选块 |

核心 fs 四件套沿用固定线名（`read_file` / `write_file` / `search_files` / `edit_file`），`bash` 的线名也不变。

旧名（`todo_write` / `web_search` / `goal` 等）仍作为**兼容别名**可调用，调用侧 `回名` 会解析回基线注册名；完整 160 条映射见 **[docs/工具命名规范.light.md](docs/工具命名规范.light.md)**。

## 环境变量

启动 Web 服务时可用以下环境变量控制行为：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `HARNESS_WEB_MOCK` | 自动检测 | `1`=强制 mock（无需密钥）；缺省自动检测：`.env`/环境变量能读出大模型密钥则真实模式（不弹配置页），读不出则以 mock 占位启动并在页面自动弹出配置引导 |
| `HARNESS_WEB_TOKEN` | 自动生成 | 登录令牌（URL 里的 `?token=`） |
| `HARNESS_WEB_NO_OPEN` | 未设置 | 设置为 `1` 则不自动打开浏览器 |
| `HARNESS_WEB_LIFETIME` | — | 令牌有效期（秒） |
| `HARNESS_WEB_UI_DIR` | `webui/` | 前端静态文件目录 |
| `HARNESS_WEB_CORS` | 开 | CORS 跨域（默认 `Access-Control-Allow-Origin: *`） |
| `HARNESS_PORT_FILE` | — | 端口写入文件（供脚本读取） |
| `HARNESS_WEB_PORT` | 内核分配 | 固定 Web 端口（`1–65535`）。缺省由内核分配，**每次重启地址都会变**；给人长期用的 GUI 请设成固定值（如 `7788`，本项目自用即此值）。端口被占用或值非法时**不阻断启动**：回退内核分配，并在启动日志打印「端口回退: …」说明原因。也可写在 `.env` 里 |
| `HARNESS_API_KEY` | — | 大模型密钥（优先级高于 `.env`） |
| `HARNESS_ENDPOINT` | — | API 端点（优先级高于 `.env`） |
| `HARNESS_MODEL` | — | 模型名（优先级高于 `.env`） |
| `HARNESS_MAX_STEPS` | `25` | 单轮最大步数（1–1000）。长任务被 `max-steps` 提前截断时调大；也可在请求体里传 `最大步数` 覆盖（请求优先于环境变量）。生效值与来源会出现在 SSE 统计帧的 `步数上限` / `步数上限来源` 字段 |
| `HARNESS_AUTO_CONTINUE_ROUNDS` | `8` | 单轮撞步数上限后自动续跑的最大轮数（0–64，`0` 关闭）。请求体 `自动续轮` 优先于环境变量；默认 8，只对 `max-steps` 生效，连续 3 轮无写类调用自动停；统计帧回报 `自动续轮` / `自动续轮上限` |
| `HARNESS_MODEL_CONTEXT_WINDOW` | `32768` | 上下文窗口（用于压缩阈值与使用率计算） |
| `HARNESS_COMPACTION_THRESHOLD_RATIO` | `0.75` | 压缩触发比例（占窗口） |
| `HARNESS_COMPACTION_KEEP_COUNT` | `10` | 压缩后保留条数 |
| `HARNESS_SANDBOX_MODE` | `read-only` | 命令沙箱三档：`read-only` / `workspace-write` / `danger-full-access`。**默认 `read-only`**，见下文「[沙箱（命令约束）](#沙箱命令约束)」。优先链：会话级下拉（顶栏）> 本变量 > 默认 `read-only` |
| `HARNESS_SANDBOX_REQUIRE_FULL` | — | 置 `1`/`true`/`yes` 时，full 候选被冒烟淘汰后不允许降级到 partial，直接 fail-closed 抛错（不影响 `danger-full-access`） |
| `DSH_BWRAP_BIN` / `DSH_JAIL_RUN_BIN` / `DSH_SANDBOX_EXEC_BIN` | 平台默认路径 | 覆盖各后端的沙箱运行器二进制路径；它们同时参与探测缓存键（换了就要 `清探测缓存()` 或重启） |
| `DSH_JAIL_NETWORK` | `1` | FreeBSD jail 出网开关：默认联网（受控 NAT）；置 `0`/`false`/`no`/`off` 显式断网（等价 CLI `--no-network`），见下文「[FreeBSD jail 出网](#freebsd-jail-出网默认联网受控-nat显式断网)」 |
| `DSH_JAIL_NET_SUBNET` / `DSH_JAIL_NET_GATEWAY` / `DSH_JAIL_NET_BRIDGE` | `10.0.10.0/24` / `10.0.10.1` / `bridge0` | 非默认 NAT 拓扑时覆盖；运行器会校验 pf nat 规则确实覆盖该子网，否则 fail-closed |
| `HARNESS_LIGHT_CACHE_DIR` | `~/.lightharness/cache/light` | 纯 `.light` 模块编译产物（`marshal` 字节码）的磁盘缓存目录；`HARNESS_HOME` 设置时缺省跟随 `$HARNESS_HOME/cache/light`。源码或编译器变化自动失效，可随时删除；首次启动编译落盘，之后启动直接命中，大幅缩短启动时间 |
| `LIGHT_NO_CACHE` / `NO_CACHE` / `HARNESS_LIGHT_CACHE` | — | 置 `LIGHT_NO_CACHE=1`、`NO_CACHE=1` 或 `HARNESS_LIGHT_CACHE=0` 时关闭磁盘编译缓存（仅进程内编译），用于排查缓存相关问题时回退旧行为 |

示例：用真实模型启动且不自动开浏览器

```bash
$env:HARNESS_WEB_MOCK='0'; $env:HARNESS_WEB_NO_OPEN='1'; python 运行.py examples/运行Web服务器.light
```

## 沙箱（命令约束）

`bash` 工具执行的每条命令都经沙箱统一层（`src/沙箱统一.light`）。这不是"审批弹窗"，
而是**系统级能做什么**：写不写得了文件，由内核/系统约束决定，模型说了不算。

### 三档语义（闭集，没有第四档）

| 档位 | 实际约束 |
|------|----------|
| `read-only` | **不能写任何文件**（工作区、`/tmp`、家目录一律拒写）；读、列目录、跑只读命令照旧 |
| `workspace-write` | 只能写**工作区根以内**（项目根或本会话 worktree）；工作区之外依旧拒写 |
| `danger-full-access` | **不加任何沙箱包装**（逃生口），命令按当前用户权限直跑——只在完全信任的场景用 |

### 默认 `read-only`：升级后写文件会被拒

**从旧版本升上来，默认档位是 `read-only`，写文件的操作会被直接拒绝**
（报错形如 `Access is denied.` / `Permission denied`，退出码非 0）。这不是故障，是新的
fail-safe 默认。要写文件，二选一放宽：

1. **顶栏沙箱下拉**切到 `workspace-write`（会话级，立即生效，最常用）；
2. 环境变量 `HARNESS_SANDBOX_MODE=workspace-write`（进程级默认），或 `.env` 里写同名变量。

优先链固定为：**会话级下拉 > `HARNESS_SANDBOX_MODE` > 默认 `read-only`**。

### 各平台后端与执行强度

| 平台 | 后端 | 强度 | 说明 |
|------|------|------|------|
| Linux | `bwrap`（bubblewrap） | full | 用户命名空间隔离。探测**真跑一次最小封装**（冒烟），建不了命名空间的宿主会在探测阶段被淘汰 → 自动降级到下一档（见下文「探测 = 冒烟」） |
| Linux | `landlock` / `rlimits` | partial | 资源限制档，**不切文件系统**，不拦文件写 |
| macOS | `seatbelt`（sandbox-exec） | full | 系统自带；`sandbox-exec -p '(version 1)(allow default)' true` 弱冒烟 |
| Windows | `windows-acl` | partial | 用 ACL 临时收紧工作区权限；工作区外（如用户可写的 `%TEMP%`）不在拦截范围。**不冒烟**（理由见下） |
| FreeBSD | `freebsd-jail` | full | 需 jail 能力；`dsh-jail-run` 无免副作用自检参数 → 弱探测（存在 + 可执行位 + 非空）。默认联网走受控 NAT，见下文 |

强度 **partial** 表示"尽力而为"：能挡住主要写入面，但不保证覆盖整个文件系统。
需要硬隔离请选 full 强度的后端（Linux `bwrap` / macOS `seatbelt` / FreeBSD `freebsd-jail`）。

### FreeBSD jail 出网：默认联网（受控 NAT），显式断网

`freebsd-jail` 的网络口径是多平台里唯一「默认开」的后端，但**不是共享宿主栈全通**：

- **默认联网**：`dsh-jail-run` 为每次运行创建独立 `vnet` + `epair`，jail 内拿到
  `10.0.10.x/24`，经宿主 `pf` 的 `nat on <ext_if> from 10.0.10.0/24` 出网。jail 有独立
  源地址，便于按 IP/表做白名单与审计；**不使用 `ip4=inherit`**。
- **fail-closed 前置检查**：联网启动前实查 `pfctl -s info`（必须 Enabled）与
  `pfctl -s nat`（必须存在覆盖 jail 子网的 nat 规则）。任一缺失 → 运行器以 125 失败，
  绝不静默退回共享栈或直跑。
- **显式断网（opt-out）**：CLI `--no-network`，或环境变量 `DSH_JAIL_NETWORK=0`
  （`false/no/off` 同义）→ `ip4=disable` / `ip6=disable`。旧 `--network` /
  `DSH_JAIL_NETWORK=1` 语义兼容。
- **白名单/审计边界**：目标/端口白名单由**宿主 pf 规则**决定（运行环境前置条件，本仓
  不改 `pf.conf`）；运行器只保证「每个联网 jail 有独立可审计身份」，并在 stderr 打
  `dsh-jail-net: mode=controlled-nat jail=... ip=... subnet=... allow=...`。
- 变更只影响**新启动**的 jail，不影响会话中已运行的沙箱实例。


### 探测 = 冒烟：二进制「存在」≠「能跑」

探测不再只看文件在不在，而是**用真实约束构造跑一次最小封装**（冒烟）；冒烟失败的候选
记 `可用=假`（保留在探测结果里、带冒烟详情）→ 链继续下一个候选。典型反例：

```
bwrap --version                                   # rc=0，看起来"可用"
bwrap --ro-bind / / --dev /dev --unshare-pid true  # rc=1：建不了命名空间
```

各后端冒烟口径：

| 后端 | 冒烟方式 |
|------|----------|
| `bwrap` | `约束命令bwrap(["true"], read-only 策略)` 真起子进程，rc 必须 0；失败详情带 stderr 首行（截断 200 字符） |
| `seatbelt` | `sandbox-exec -p '(version 1)(allow default)' true`；非 darwin 宿主不实跑（只校验二进制存在，详情标「弱探测」） |
| `freebsd-jail` | `dsh-jail-run` 无 `--probe`/`--version`，退化为「文件存在 + 可执行位 + 非 0 长度」，详情标「弱探测」 |
| `windows-acl` | **不冒烟**：它不是外部二进制，而是进程内受限 token + workspace DACL（`src/沙箱_windows.light`）。没有「装了但跑不起来」这一失败模式；对它起子进程冒烟等于拿被测机制验证它自己，且受限 token 冒烟一旦误杀会把唯一可用后端判死 → 全线 fail-closed。语义与强度（partial）均不变 |

冒烟要起子进程，所以有两道闸：**进程内 memo**（键含平台 + `DSH_BWRAP_BIN` /
`DSH_JAIL_RUN_BIN` / `DSH_SANDBOX_EXEC_BIN` / `HARNESS_SANDBOX_REQUIRE_FULL`，可用
`沙箱探测.清探测缓存()` 复位），以及**单次探测总预算 3000ms**（每个候选只能用剩余预算，
用光即判当前候选不可用）。一次 `bash` 调用最多一次探测，不会每条命令都起子进程。

### 降级要看得见（三处）

1. 探测结果：被淘汰的候选仍在 `探测结果` 列表里，`可用=假` + 冒烟详情；
2. 执行日志：`sandbox: backend=rlimits mode=read-only strength=partial degraded_from=bwrap`；
3. 进程内**首次**降级时 stderr 打一行（后续不重复）：

```
[SANDBOX-DEGRADED] bwrap 不可用：bwrap 冒烟失败（rc=1）: bwrap: Can't read /proc/sys/kernel/overflowuid: ... → 已降级到 rlimits(partial)
```

### 严格模式：`HARNESS_SANDBOX_REQUIRE_FULL`

置 `1` / `true` / `yes`（大小写不敏感）后，**只要 full 候选是被冒烟淘汰的、最终只能落到
partial**，就按 fail-closed 抛错（消息含被淘汰候选名与原因），不再"悄悄降级"。该开关不影响
`danger-full-access` 逃生口：逃生口始终是显式选择。

### fail-closed：后端不可用就报错，绝不降级直跑

探测链找不到任何可用后端时，命令**不会执行**，而是直接返回错误：

```
执行失败：沙箱不可用（<平台> 无已实现后端）：...
```

这是有意为之：宁可拒绝执行，也不偷偷绕过沙箱。需要临时放行时，显式把档位切到
`danger-full-access`——让"没有沙箱"这件事始终是**明确选择**，而不是静默降级。

### 以前见过 `runner_failure`？现在探测阶段就会降级

`分类=runner_failure` 表示**沙箱运行器自己起不来**，命令**没有执行**（不是命令跑失败了，
也和命令内容无关）。典型 stderr：

```
bwrap: Can't read /proc/sys/kernel/overflowuid: No such file or directory
```

常见于容器、精简系统、或禁止非特权 user namespace 的内核。**从本版起这种宿主不会再报
`runner_failure`**：探测会真跑一次最小封装，把这个"假阳性" bwrap 判为不可用并降级到
`rlimits(partial)`（日志带 `degraded_from=bwrap`，stderr 首次降级一行提示），按 partial 口径
判定——即「不再拦写」。有真 bwrap 的宿主仍选 bwrap、走 full 严格判定。

想让这种降级直接失败（要求必须 full），置 `HARNESS_SANDBOX_REQUIRE_FULL=1`；想完全不加
沙箱，显式切 `danger-full-access`（明确选择，不是静默降级）。

## 常见问题

**Q: 发送消息后显示"服务端错误 500：HTTP 请求失败 [401]"？**
A: API Key 无效或已过期。点顶栏「⚙ 设置」重新填入正确的密钥。

**Q: 显示"该模型当前访问量过大"？**
A: 大模型服务商限流，稍后再试或换一个模型。

**Q: 页面显示"未授权"？**
A: URL 里缺少 `?token=` 或令牌已过期。重新启动服务，用终端输出的完整登录 URL 打开。

**Q: 怎么停止服务？**
A: 在启动服务的终端按 `Ctrl+C`。

**Q: 配置保存在哪里？**
A: 网页保存的配置写入项目根目录的 `.env` 文件，可随时手工编辑。

## 项目定位

- **对标对象**：DeepSeek Harness（`g:\github\deepseek-harness`，TypeScript monorepo，Cordis 插件驱动，50 个 packages + 2 个 apps）
- **复刻语言**：光明（LightLang）。编译器根目录**不要写死任何本地路径**：`运行.py` 会先读
  `$LIGHT_MERGE` 环境变量，再按仓库相对位置（如 `../light`、`../light-merge`、`../../light`）探测
  编译器根目录（判定标准：目录下存在 `src/`）。换机器通常什么都不用设；都不中时按提示设
  `LIGHT_MERGE` 即可。
- **工作目录**：本仓库根目录（即 `lightharness/` 工程）
- **复刻口径**：功能等价 1:1 —— 每个模块建一张功能对标卡（原版功能 → 光明实现 → 对齐度 done/partial/none + 证据 + 反跑判据）

## 范围与进度

复刻范围覆盖 deepseek-harness 全部可提取纯逻辑的模块，以**功能对标卡**为唯一粒度。截至目前：

- **功能对标卡 #1–#70 共 70 张**，全部 `done`。
- 已落地区域包括：core/session/llm/agent-loop/tools/compaction/hooks、运行层（subprocess/terminal/shell/sandbox）、生态（mcp/审批/subagent/遥测/代码运行时/e2b）、管理（工作区/存储域/路径规则/安全策略/类型注册）、扩展（语言服务器/推理工具）、多智能体团队（agent-team：依赖图/看板/折叠/花名册/服务/日志）。
- **Web UI**：前端界面 + 登录认证 + 静态路由 + 一键启动开浏览器 + 大模型配置引导（网页面板 + .env 手工编辑），已集成交付。

## 目录结构

```
lightharness/
├── 运行.py                 # 运行器：自包含 stdlib + 光明编译器
├── .env.example            # 大模型配置模板（复制为 .env 使用）
├── stdlib/                 # 自包含标准库（复制自 light-merge，含 .light + .py）
├── src/                    # lightharness 光明源码
│   ├── 总入口.light        # CLI 模块（可运行包装：examples/运行CLI.light）
│   ├── web服务器.light     # Web 服务端（路由/认证/SSE/大模型配置 API）
│   ├── 会话/消息/事件       # 会话.light(事件日志)、消息.light、事件.light(事件总线)
│   ├── 代理/异步代理/中止   # agent-loop：代理.light(同步)+异步代理.light(异步)+中止.light
│   ├── 客户端.light        # llm 流式客户端（OpenAI 兼容适配器）
│   ├── 认证.light          # 登录认证（令牌签发/校验）
│   ├── 工具/钩子/压缩       # 工具.light(注册/校验/执行)、钩子.light、压缩.light
│   ├── 持久化/存储/文件     # JSONL 持久化 + 存储/文件
│   └── 运行层/             # 子进程/沙箱/终端(管道+PTY)/流/重试策略
├── webui/                  # 前端静态文件（index.html / app.js / style.css）
├── 工具集/                 # 内置工具（fs/bash/...）
├── docs/
│   ├── 架构设计.md          # 光明版架构蓝图
│   └── 功能对标/           # 每模块功能对标卡
├── tests/                  # 测试（含反跑判据）
└── examples/               # 运行示例（运行Web服务器.light / 运行CLI.light / 冒烟.light）
```

## 语言缺陷反馈流程

复刻中发现光明"写不出 / 写错 / 绕不过"的地方：

1. 在对应模块的功能对标卡「语言缺陷」字段登记：现象 + 最小复现 + 期望能力
2. 汇总到 `docs/功能对标/语言缺陷账.md`
3. 移交光明开发团队（A9 泳道）修复

## 对齐进度

见 `docs/功能对标/对标清单.json`。当前进度以文件内状态为准。

- 功能对标卡 **#1–#70 共 70 张**，全部 `done`。
- 外发任务 A–N（对标 #51–#64）14 个纯逻辑核心已合并推送。
- 外发任务 O–S 及并行修复 R2/补强 S2（对标 #65–#70，agent-team 多智能体团队纯逻辑）已合并推送；其中 #69 已同步 deepseek-harness v0.1.2 升级新增的视图/变更结果/部署上限/远端路由纯逻辑。
- Web 启动四路（W1 前端 / W2 认证 / W3 服务端 / W4 启动器）已集成交付，集成验收 12 项 curl + 5 项浏览器全过。
- 大模型配置引导（网页面板 + .env 手工编辑 + 热更新）已交付。
- 回归门禁：三平台（Windows / FreeBSD 0.82 / 0.86）全量 **≈1400 用例 0 失败**（R87 实测，详见 `docs/功能对标/` 与 `docs/历史存档/`）。

## 回归门禁

`python -m pytest tests/test_回归.py` 跑全量回归用例（约 1400，含缺陷复现套件），任一带退出码断言失败即红；反跑判据见 `docs/功能对标/反跑判据.md`。

- 本机全量：`python -m pytest tests/`（pytest.ini 默认 `--timeout=60 -n auto`）；本机 Windows 固定 `-n 4` 时加 `-o "addopts="`（绕过 ini 的 `-n auto`）。
- 数量基线：以 `tests/ci_environment_reds.txt` 台账为权威，按「新增红」判据（本轮失败 − 基线失败）而非裸 passed 数。

`python 运行.py examples/test_终端PTY.light` 单独验证终端 PTY（真 tty，需 Win10 1809+）。

### O0 测试（光明编译器 C 后端）

lightharness 的部分测试用例依赖光明编译器的 O0（优化级别 0）C 后端，需本地具备 LLVM/clang 工具链（含 `stdio.h` 等 C 头文件）。

- **检查环境**：命令行执行 `clang --version` 或 `zig version`，有输出即已具备。
- **本地未安装时**：O0 相关用例会跳过或失败，不影响 Python 层全量回归（`python -m pytest tests/`）。
- **CI 默认执行**：gitea CI（192.168.1.5）已预装 LLVM 工具链，O0 测试在 CI 上全量执行。
- **如需本地安装**：推荐 `zig`（单文件、自带 libc 头文件、无系统级安装依赖），或 `clang`/`LLVM`。

## 独立 EXE 发布现状

- **当前可用**：源码运行 `python 运行.py examples/运行Web服务器.light`（需 Python 3.10+ 与平铺的 `light`/`lightplugin` 仓）。
- **原生独立 EXE**：四平台构建矩阵与发布布局见 [docs/native_phase3_distribution.md](docs/native_phase3_distribution.md) 与 [docs/native_release_notes.md](docs/native_release_notes.md)；当前受 Gate 0（`YieldStmt` 等）阻断、尚未产出签名安装包，详见 [docs/独立EXE发布现状.md](docs/独立EXE发布现状.md)。
- **平台与降级口径**：Windows 使用 Schannel；POSIX 按 D2a（入站明文 HTTP + 反代终止 TLS）/ D2b（出站经本机网关转 HTTP）；不引 mbedTLS/OpenSSL/asyncio；D1 路线 B 可回退 Nuitka 混合产物。
- **安全默认（D3）**：默认拒绝写文件/命令工具，仅 `--unsafe-allow-tools` 放行，审计字段为时间/工具/降级原因/是否人工确认；运行时边界与能力清单见 [docs/native_runtime_boundaries.md](docs/native_runtime_boundaries.md)。
- **诚实声明**：批 A（11/30）、批 B/C 阻断解除前不声称已有可用的签名独立 EXE；发布前检查见 [docs/native_release_checklist.md](docs/native_release_checklist.md)。

## 许可证与社区

- **许可证**：[LICENSE](LICENSE)（MIT）
- **贡献**：[CONTRIBUTING.md](CONTRIBUTING.md) —— 本地环境、跑测试、`.light` 书写规范、提交规范与三条工程铁律
- **变更记录**：[CHANGELOG.md](CHANGELOG.md)
- **行为准则**：[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- **安全漏洞**：[SECURITY.md](SECURITY.md) —— 请走私密渠道，勿公开 Issue 披露
