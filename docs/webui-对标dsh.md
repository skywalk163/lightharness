# webui 对标 deepseek-harness（dsh）：运行中插话 / 断线 / 状态单一真源

> 口径：dsh 路径一律相对 `deepseek-harness` **仓根**（不写本机绝对路径）。
> lightharness 路径相对本仓根。本文只写"差距"和"落点卡号"，不写营销式结论。
> 结论速查见 `docs/webui-五症状验收.md`；真机证据见 `reports/webui-smoke-*.{json,log}`。

## 0. 一页对照

| # | 主题 | dsh 做法（相对路径） | lightharness 现状 | 差距 | 卡号 |
|---|------|----------------------|-------------------|------|------|
| 1 | 两级 inbox（next-step / next-turn） | `packages/client/ui-chat/src/client/model/steering-history.ts`：插话按目标分 `next-step` / `next-turn` 两级存放，历史与投递分开记账 | `src/会话队列.light` 的 `队目标归一` / `队项归一`（目标标签词表）+ `src/代理.light` 的 `收件箱`（next-step）+ `会话队列` 的 202 待办通道（next-turn）；`/api/task/steer` 与 `/v1/chat/completions` 都收 `目标` 字段，缺省按入口推断 | **已对齐**：投递载荷带目标、服务端按目标选消费点、两级 id 同源（`u-…`） | T-0625（一级/二级）；目标标签 → **T-0634（已落地）** |
| 2 | QueueDock + 一次只转移一条 | `apps/web/tests/steering.e2e.ts`：控制队列以 dock 形式常驻，转移严格串行（一次一条，转移成功才出队） | `webui/app.js` 的 `renderDock/refreshDock/moveDockItem` + `GET /api/sessions/:id/dock` + `POST /api/sessions/:id/dock/转移`；服务端 `队取转移项`（摘出即置 `转移中`）→ 投递 → `队结转移` 落终态 | **已对齐**：dock 常驻、按编号串行转移、转移中态可见且绝不长留 | T-0554 / T-0555；转移中态 → **T-0634（已落地）** |
| 3 | 事件溯源 + 断线续订阅 | `agent/inbox/spliced` 与 `user/message` 用**同一 id** 落定（拼接事件与用户消息同键）；断线按事件序号重订阅 | `user/message` 事件层有 id（T-0624）；SSE 帧带 `id: <seq>` + `since` 重放（T-0626） | **两层已对齐**：插话在事件层与会话消息层用同一个 `u-…`（T-0631 补齐，T-0634 的转移同样不换 id） | T-0624 / T-0626；消息层对齐 → **T-0631（已补齐）** |
| 4 | 中断/停止语义 | `apps/web/tests/interrupted-turn.e2e.ts`：中断是"turn 级"状态，中断后仍能读已产出内容、仍可续发 | `src/web服务器.light` 的 `/api/task/stop` → `代理.终止("user_stop")`；前端停止按钮恒可用（T-0623） | 语义基本对齐；差一个"被中断的轮"在会话库里的显式终态（现在只有 assistant 半截文本 + 无 `状态`） | T-0623；中断终态 → **T-0635** |
| 5 | 轮中两阶段展示（控制队列渲染 → 落定后 user/message 渲染） | dsh：轮中气泡来自控制队列（临时态），落定后由 `user/message` 事件接管，同一个 id 换数据源不换 DOM | `webui/app.js` 的 `Messages.addSteer(text, "pending", msgId)` → `markSteerApplied/markSteerFailed`；落定后靠 `addSystem`/刷新重绘 | 两阶段已对齐：落定后消息层有 `状态=steered` 的同 id 记录，刷新即回放成插话气泡 | T-0625；落定数据源 → **T-0631（已补齐）** |
| 6 | apply_patch 编辑模式 | `packages/fs/fs-patch` + `apply_patch` 工具（`*** Begin Patch` 语系，`@@` 锚点/Add/Delete/Move to） | `src/应用补丁.light` 纯逻辑 + `编辑文件` 的 `补丁` 参数（T-0839）：解析/四遍规范化定位/按序回放全复刻 | **部分对齐**：单文件 Update File 已接工具面；Add/Delete/Move to 与多文件显式拒绝（留待后续） | **T-0839** |
| 7 | 命令面板模糊/跨语言匹配 | `apps/web` slash palette：输入 `cpt` 可找到 `/compact` | `webui/slash-palette.js` 的 `matchScore`：前缀 100 / 子串 80 / 连续子序列 60 / 描述（中文）40 | **已对齐**（以 `/` 开头立即弹；普通输入强匹配才弹） | **T-0840** |
| 8 | 输入框 ↑ 召回已发送消息 | `apps/web` composer：空框 ↑ 召回，↑/↓ 浏览，不覆盖正在编辑的草稿 | `webui/app.js` 的 `sentHistory` / `recallHistory` / `histDraft` | **已对齐**（有草稿不接管、Shift+↑ 不触发、上限 200 且相邻去重） | **T-0841** |

## 1. 两级 inbox：dsh 的 next-step / next-turn

dsh 把"运行中插话"当成**带目标的投递**，不是一条布尔标记：

- `packages/client/ui-chat/src/client/model/steering-history.ts` 里，插话项带 `target: "next-step" | "next-turn"`，
  历史（用户看见的气泡）与投递（真正进上下文的队列）分开记账，同一个 id 贯穿两边。
- 目标决定消费点：`next-step` 在**下一个 step 的请求**前注入，`next-turn` 等**本轮结束后**再起一轮。

lightharness 现在有目标维了（T-0634 落地）：

- 词表唯一真源在 `src/会话队列.light`：`队目标下一步 = "next-step"` / `队目标下一轮 = "next-turn"`，
  归一函数 `队目标归一(候选, 缺省)` 同时认英文、下划线写法与中文别名（下一步/下一轮/插话/排队）。
- 一级（`src/代理.light` 的 `收件箱`）：`驱动/驱动异步` 的 `当` 循环顶部 `注入收件消息()`，
  语义等价 `next-step`（T-0625 落地）；收件项归一后带 `目标`，缺省 `next-step`。
- 二级（`src/会话队列.light` 的待办通道）：202 排队语义，缺省 `next-turn`。
- 投递载荷带目标：`/api/task/steer` 缺省 `next-step`（插入按钮），
  `/v1/chat/completions` 缺省 `next-turn`（Enter 排队）；**旧请求不带该字段时行为不变**。
- `目标=next-turn` 的 steer 由服务端 `投递下一轮` 落进会话队列（`状态=queued`，受理即落库），
  不经过收件箱——所以它天然满足「刷新后仍在」，而不是靠前端本地队列。

红线（已由 `tests/test_T0634_插话目标标签.py` 钉住）：

- 两级 id **同源**（同一个 `u-…`）：同一句话不会因为换目标就变成两条记录
  （消息层 `追加消息唯一` 按 id 幂等，`queued` → `steered` 是同一条的状态演进）。
- `next-turn` **必须**落在服务端：不许实现成「再走一次本地队列」。

## 2. QueueDock 与"一次只转移一条"

dsh 的 e2e（`apps/web/tests/steering.e2e.ts`）钉的是**不变量**：控制队列里的项要么还在队列里，要么已经完整转移，
不允许"两处都在/两处都不在"。转移严格串行，转移失败项留在原地。

lightharness 现状（T-0634 落地）：

- 前端 `webui/app.js`：`renderDock`（`#dock-list` 节点池，按项数增删、反复轮询不累积）、
  `refreshDock`（轮询同一拍拉 `GET /api/sessions/:id/dock`）、`moveDockItem`（点「插入」）。
  每行显示目标胶囊（`下一步`/`下一轮`）+ 状态胶囊（`等待中`/`转移中`/`已执行`/`未生效`）+ 文本。
- 服务端：`src/会话队列.light` 的 `队取转移项`（按编号摘出 → 置 `状态=转移中`）/
  `队结转移`（落终态 `完成`/`失败`）/ `队取队列视图`（元数据台账整行吐出）；
  `src/web服务器.light` 的 `处理队列视图`（出 `目标文案`/`状态文案`/`可转移`）与
  `处理队列转移`（① 摘出 ② 投 next-step 消费点 ③ 落终态）。
- 判据测试：`tests/test_T0554_排队状态出口.py`（快照/心跳）、
  `tests/test_T0555_前台排队可见.py`（活动条）、`tests/test_T0557_排队全链路E2E.py`（202 → 轮末执行 → 回执）、
  `tests/test_T0634_队列dock.py`（目标标签/转移中/已执行/未生效/一次只转移一条）。

已对齐的两条不变量：

1. **没有"两处都在/都不在"**：转移时 `队取转移项` 先按编号把项从队列摘出（原子、持锁），
   再投 next-step 消费点；同一条再转移一次 → 「队列里没有这一条」。
2. **转移中态可见且绝不留悬空**：摘出即 `状态=转移中`（服务端单一真源），
   投递成功/失败都必须调 `队结转移`；前端拿不到服务端视图时也按回执落终态。

## 3. 事件溯源 + 断线续订阅（`agent/inbox/spliced`、`user/message` 同 id）

dsh 的关键约束是**同一个 id 贯通三层**：控制队列项 → 事件流（`agent/inbox/spliced` 拼接 + `user/message` 落定）→ 渲染气泡。
断线时按事件序号续订阅，因为"事件流里有、消息层里也有"是同一件事的两种投影。

lightharness 现状（本仓）：

- 事件层：`user/message` 事件已带 id（T-0624 `记用户消息` / `追加消息唯一` 幂等）。
- 传输层：SSE 帧带 `id: <seq>`，`GET /api/sessions/<id>/stream?since=<seq>` 重放 + 转实时，缺口首帧 `{"种类":"流缺口"}`（T-0626）。
- **断点（已闭环）**：插话走 `src/代理.light` 的 `收件箱` 时，除事件层外**同时落消息层**
  （T-0631 的 `收件落库器` → `记插话消息层`，只存原文、状态 `steered`）；队列通道入队即落库（`状态=queued`）。
  真机证据：`reports/webui-smoke-20261204-184949.json` 里 `metrics.steer_in_session_store = false` 的那个缺口。

→ 已由 **T-0631** 闭环；T-0634 的**转移**沿用同一口径：转移只换投递通道，不换 id、不新增记录。

## 4. 中断 / 停止语义（`apps/web/tests/interrupted-turn.e2e.ts`）

dsh：中断是 turn 级状态（`interrupted`），中断后已产出内容仍可读，仍可续发下一条；UI 的"停止"永远可点。

lightharness 现状：

- 服务端 `/api/task/stop` → `请求停止` + `代理.终止("user_stop")`，被杀子进程有回执（`已杀子进程`）。
- 前端：停止按钮由 `isRunning()` 单一真源驱动（T-0623），流中断只在 `/queue` 真空闲且连探 3 拍后才收口（`webui/app.js` 的 `probeSilenceOnce/finalizeSilentTurn`）。
- 真机判据：本轮运行中 `GET /api/sessions/:id/queue` 的 `忙` 恒为真（`tests/test_T0627_验收脚本.py` 与冒烟第 2 行）。

差距（已由 **T-0635** 闭环；原记成"T-0630"，而 T-0630 是 LightPrism 闭合监督卡，该差距实际从未立项）：被中断的轮在消息层里没有显式终态（assistant 只有半截文本，`状态` 为空），刷新后看不出"这是被停的"。

T-0635 口径（只增字段，不改 `消息[]` 既有形状）：

- assistant 记录带 `状态` ∈ `completed | interrupted | failed`；老会话缺该字段 → 按 `completed` 渲染。
- 用户停止（`结果.种类 == "aborted"`，来源 `代理.终止("user_stop")`）→ `状态=interrupted` + `中止原因=user_stop`。
- 步数/token 上限（`max-steps` / `max-tokens`）→ 状态仍 `completed`，带 `结束原因`；驱动失败（`error`）→ `failed` + `失败原因`。
- 唯一写入口是 `web服务器.light` 的 `造助手消息(文本, 结果)`，三个轮末落库点（后台消费待办 / 跑非流式轮程 / 后台跑一轮）都调它，不许各分支各写一遍。
- 前端只在气泡尾部加一行弱化标注（`· 已被用户停止` / `· 达到步数上限`），**不新增气泡、不做 error 气泡**——用户主动停止不是错误。

## 5. 轮中 UI 两阶段展示

dsh：轮中气泡"从控制队列渲染"，落定后"从 `user/message` 渲染"，同一个 id 换数据源不换 DOM（不闪、不重复）。

lightharness 现状：`webui/app.js` 已有两阶段的壳——`Messages.addSteer(text, "pending", msgId)`，
收到 `{"种类":"插话","状态":"已生效|未生效"}` 帧时 `markSteerApplied/markSteerFailed`（T-0625）。

第二阶段的数据源已由 **T-0631** 补齐（详情里带 `状态=steered`，回放即插话气泡），
转移时服务端也推 `{"种类":"插话","状态":"已生效|未生效"}` 帧（T-0634），故 dock 行与气泡共享同一结局来源。

## 6. 差距清单（按优先级）

1. ~~T-0628（P0）~~ **已完成（T-0631）**：插话消息层落库——收件箱与队列两条通道都写 `消息[]`（带 id、带 `状态` 终态），轮末残留不静默丢弃。注意：原计划的卡号 **T-0628 已被 macOS 卡占用**，本条不再单独出卡。
2. ~~T-0634（P1）~~ **已完成（T-0634）**：两级 inbox 的目标标签（`next-step` / `next-turn`）+ QueueDock 的"转移中"态。
   落点：`src/会话队列.light`（目标词表/转移/视图）、`src/代理.light`（收件项目标）、
   `src/web服务器.light`（按目标分流、`/dock` 端点、文案）、`webui/app.js|index.html|style.css`（dock 渲染与转移）。
   判据：`tests/test_T0634_插话目标标签.py`、`tests/test_T0634_队列dock.py`。
   **卡号更正**：本条曾被本文记成「T-0628」，但 T-0628 实际是 macOS cluster restart 卡，该差距从未立项；现已按 T-0634 立项并落地。
3. ~~T-0635（P2）~~ **已完成（T-0635）**：被中断的轮在消息层写显式终态（`状态: interrupted` + `中止原因: user_stop`），刷新后仍能看出"这轮是被停的"。
   落点：`src/web服务器.light` 的 `造助手消息`（按 `结果.种类` 映射状态，三个轮末落库点共用唯一入口）；
   前端 `webui/messages.js` 的 `setAssistantTail` 在气泡尾部补一行弱化标注（**不新增气泡**，老会话无 `状态` 时不打）。
   判据：`tests/test_T0635_中断轮终态.py`、`tests/test_T0635_中断标注.py`。
   **卡号更正**：本条曾被本文记成「T-0630」，该号是 LightPrism 闭合监督卡，已更正。
4. ~~T-0633（P1）~~ **已完成（T-0633）**：承接 T-0557 的四条 xfail（执行项登记/无响应口径/真卡死可停止/非流式不堵事件循环）——原写"T-0558"，该号段已被 LightPrism 占用，已改挂 T-0633；四条 xfail 已销账（`tests/test_T0633_xfail清账.py` 守）。

已由 T-0621..T-0626 补齐、本卡已验收的部分：护栏假死（T-0621）、30s 误报（T-0622/T-0623）、停止按钮灰（T-0623）、
用户消息受理即落库（T-0624）、插话步内生效（T-0625）、切走/刷新续流（T-0626）。

## 已知遗留（2026-12-05 登记）

本节是 T-0638 五连卡（T-0638~T-0642）合入后排查出的遗留**总账**，登记证据与落点，避免下次复测时又被当成"新发现的 bug"重启一轮排查。
以下四条全部来自 2026-12-05 起真服务实测（`1eb424a` 基线上可复现），不是推测。

### 1. 模型提供商删除链路（T-0644，已完成）

- 实测证据：`GET /api/settings/providers` 里 `deepseek-official 可删除=False`、自定义行 `probe-route 可删除=False`；`DELETE /api/settings/providers/:route` 返回 **404**；`webui/settings.js:1899-1907` 的 `onContentClick` 在 `window.confirm(...)` 之后**直接 return**，不发请求。
- 结构原因：`模型目录.可删除判定` 的四条件依赖 `命名空间`/`设置路径`，而行构造处这两项恒为空，并且 `处理获取提供商` 根本没调判定、`可删除` 是硬编码 `假` —— 判定没调用 → 字段恒假 → 按钮不渲染 → 即使渲染也无端点，四层全缺。
- **为什么现在不做**：已单独立案 T-0644 并于 2026-12-05 22:35 合入（DELETE 端点 + 可删除判定接通 + 删当前先切内置 + 精确清理 `.env` 凭据行），判据 `tests/test_T0644_提供商删除.py`。这里只留证据，不再重复实现。

### 2. 添加提供商填密钥即静默切走当前模型（T-0645，已完成）

- 实测证据：改前 `/api/config` 为 `model=buddy/hy4flash-free`、`endpoint=http://127.0.0.1:8326/v1/chat/completions`（可用）；仅"添加提供商"填了一个测试密钥（前端把"填了密钥"隐式当成"设为当前"）→ 200 `已设为当前: true`；改后 `model=x`、`endpoint=http://127.0.0.1:9/v1/chat/completions`（**不可达**）。同时 `.env` 并未落盘，属"内存已切、磁盘没切"的半写态。
- **为什么现在不做**：已单独立案 T-0645 并于 2026-12-05 22:36 合入（"设为当前"改为显式勾选、默认不勾；`.env` 写失败回滚并报 400），判据 `tests/test_T0645_设为当前需显式.py`。

### 3. discover 同步 HTTP 阻塞主线程（T-0646，已完成）

- 实测证据：对不可达地址 `http://10.255.255.1:9/v1` 调 discover → `400 耗时=10.02s`；10 秒内事件循环被同步 `HTTP获取(地址, 10, 头)` 占住，同一进程的 SSE、`/api/sessions/:id`、`/api/task/stop` 都被推迟（用户视角是"点一下获取模型，整个页面死十秒"）。
- **为什么现在不做**：已单独立案 T-0646 并于 2026-12-05 22:34 合入（改为非阻塞等待，保留 10s 预算与"不写配置、不留密钥"红线；用并发时刻证据 `t_health < t_discover_end` 钉住），判据 `tests/test_T0646_discover不阻塞.py`。

### 4. `transcriptView` / `performanceUsage`（已完成：T-1796 / T-1797 收口）

- **当前口径（2027-01-01 起）**：两项设置均已真正生效。
  - `transcriptView`（工作步骤展示）：默认 `standard`，四模式 `compact` / `standard` / `detailed` / `verbose` 由 `webui/settings.js` 写入 `<html data-transcript-view>`，`webui/messages.js` / `webui/tool-card.js` 按模式渲染分组、平铺、推理首行预览与程序调用展开；实时与历史回放共用判定。判据：`tests/test_T1796_transcript_view.py`。
  - `performanceUsage`（性能与用量）：默认 `detailed`；`compact` 仅在输入框下方保留输出速度与缓存命中率，禁用统计交互弹层并隐藏每轮用量；`detailed` 展示会话统计与每轮 token 用量。判据：`tests/test_T1797_performance_usage.py`。
  - `src/设置生效.light` 的降级项已清空为 `[]`，设置页不再给出该两项的降级提示；`tests/test_T0639_降级项口径.py` 同步到最终口径并保留变异反跑。
- **历史留痕**：本条 2026-12-05 登记时两项尚无渲染/行为消费点（原登记证据：全仓只有 `src/设置页.light:334/:335` 造行、`src/设置生效.light:28-30` 注释命中；T-0639 只做了口径订正，把已有消费点的 `developerTools` 移出降级项，两项仍保留为降级项）。该历史缺口已由 **T-1796 / T-1797** 收口，以上为当前真值。

> 关联留痕：`docs/问题档案.md` 7-2 已记录 `test_T0554` 的"打印粘连"根因与处置；
> T-0647 把该处置真正落到 `_kv` 正则（去掉 `(?:^|\s)` 前缀锚点），并同时对齐 `test_T0472` / `test_T0453` 的过期断言。

## T-0740 · 队列区对标 dsh QueueDock（2026-12-09）

- 用户三次反馈的"插入/排队区臃肿、把输出顶掉"已按 dsh `QueueDock` 形态收口：原来 `/queue` 的 `待办` 与 `/dock` 的 `项` 分别画进 `#queue-bar-list` / `#dock-list`，同一条队列项在屏幕上出现两次；现在**唯一列表 `#dock-list`**，节点池复用，3 条 = 3 个 `li`。
- ≥2 条时只显示 `排队 N 条 ▾` 计数头（真正的 `<button>` + `aria-expanded` + `aria-controls`，键盘可达），默认收起；1 条时直接显示该行、不画头。收起只切 `hidden`，DOM 节点仍在；展开后 `max-height: 180px; overflow-y: auto`，每行单行省略。
- 目标（下一步/下一轮）与三态（等待中/转移中/已执行/未生效）全部照抄服务端 `/dock` 字段，"插入"协议与运行段一行形态不变；`/queue` 独有的"已等/剩余"并入同一行，收起不丢信息。
- 判据：`tests/test_T0739_队列区折叠.py`（含两条反跑：删 hidden 逻辑、把节点池翻倍）；既有 T-0555/T-0557/T-0634 断言同步改为新结构，未删测试。

## T-0742 · 对标 dsh `repeat-tool-reminder` + 零产出侦察守卫（2026-12-09）

- dsh 的 `@deepseek-ai/dsh-repeat-tool-reminder` 抓的是 **exact-repeat**（同工具同参数 3/5/8 次），第 3/5/8 次以 `user/message` 注入模型上下文；此前 lightharness 虽有 `src/重复提醒.light` 的 1:1 实现，但**从未接线**，且它抓不到现场那句"每轮读的区域不一样、又没落手写"。
- 本卡做两件事：①把既有 `重复提醒器` 真正接进 `代理.记录结果事件`（并补导出，语义零改）；②新增 `src/侦察预算.light`，判据改为 **连续只读步数 × 工作区零改动**，阈值 4/8/12 三档 advisory，指纹取 `git status --porcelain` + HEAD（200ms 超时，失败降级为"未知"、不误报）。详见 `docs/侦察预算.md`。
- 两者都只注入 `user/message`（`source.kind = repeat-tool-reminder`），不否决、不改写工具调用——合法的长侦察确实存在；提醒同时落消息层（`状态=advisory`）供用户查看。

## T-0744 · 长会话切换与历史回放性能（2026-12-12）

用户在消息区长期挂着的 4~5 位，抱怨的不是功能缺失：

- 「每次切会话要等好几秒，消息几条就出来了，但界面会先白/卡一下。」
- 「一个会话里几百条消息，滚动开始掉帧；我的消息净是长代码块和工具卡片。」

本轮是**性能债**（T-0741 停止可达 / T-0740 队列折叠 / T-0742 零产出侦察是功能面已合入的部分），
口径只有一句：**同样内容、更少重建/重排**。交互语义、对外 JSON、T-0555/T-0624 的 system/tool 口径都不许变。

### 性能基线（判据门槛就写在这里）

量法（新 `tests/test_T0744_历史回放性能.py`）：

- 数据：200 条消息，其中 3 段 >200 行代码块（python/js/sh）、20 个工具卡（调用+结果各 20 条）、5 条 system 回执；
- 耗时用真实时钟（`process.hrtime`）；结构计数是**真实测量**：`#messages` 活树插入次数、
  `scrollHeight/clientHeight` 在活树上的读次数（= 强制同步布局次数）、DOM 节点数；
- 无排版能力的 DOM 桩上，「强制布局」按**可开关的成本模型**计费（`webui_harness.__lhPerfEnable`）：
  读一次活树 scrollHeight 记一次布局，代价 ∝ 活树节点数，布局未失效时不重复计费（与浏览器一致）。
  标定：空转 1.1~1.5ns/次 × 900 次/节点 ≈ 1µs/节点（Chromium 文本密集树 0.5~1.5µs/节点同阶）。

| 场景（200 条） | 优化前 | 优化后 | 比值 | 活树插入 | 强制布局 | DOM 节点 |
|---|---|---|---|---|---|---|
| `Messages.renderHistory`（node 22 / Windows） | 337.8~412.8 ms | 50.9~53.5 ms | **12%~16%** | 360 → 1 | 360 → 1 | 845 → 845 |
| 切会话 `selectSession`（含 5 条 system，走 app.js 逐条回放） | 273.3~333.0 ms | 52.1~59.1 ms | **18%~19%** | 357 → 2 | 357 → 2 | 834 → 834 |
| `renderHistory`（FreeBSD 15.1 / node 24，两轮复跑） | 177.5~187.8 ms | 38.3~39.7 ms | 21%~22% | 360 → 1 | 360 → 1 | 845 → 845 |
| 切会话 `selectSession`（FreeBSD 15.1，两轮复跑） | 184.5~196.9 ms | 48.7~50.7 ms | 26% | 357 → 2 | 357 → 2 | 834 → 834 |

门槛（判据）：**回放耗时 ≤ 基线 60%、DOM 节点数 ≤ 基线**，且渲染结果签名（逐节点 tag/class/文本/innerHTML）
与旧路径**逐字节一致**——优化只动「什么时候插进活树」，不动内容。

服务端 `GET /api/sessions/<id>`（FreeBSD 15.1，600 条消息 + 3000 事件的长会话）：

| 场景 | 优化前 | 优化后 | 说明 |
|---|---|---|---|
| 冷进程首次拉详情 | 4799 ms | 2411 ms | 会话日志整盘读 **2 次 → 1 次** |
| 同进程再拉（会话已缓存） | 2500 ms | 194 ms | 旧路径每次仍重读一遍事件日志折统计 |
| 打桩计数（`test_服务端会话详情只读一遍会话日志`） | 2 | **1** | 计数器在真实读盘点自增；反跑（不带预载对象直接折种子）= +1 |

### 改了什么、为什么这样改

1. `webui/messages.js`：`renderHistory` / 含 system 记录的逐条回放统一走 `beginBatch()`+`endBatch()`——
   整段装进离屏 `DocumentFragment`，末尾**一次插入 + 一次贴底**。旧路径每加一行都
   `appendChild` + `stickToBottom()`，后者读 `scrollHeight` ⇒ 每条消息一次强制同步布局，
   几百条就是几百次全树排版（O(n²)）。「逐条贴底」与「末尾贴一次」的终态相同（都在底），
   所以内容/滚动结果不变；`setHistoryBatch(false)` 保留旧逐条路径（反跑用）。
2. `webui/messages.js`：`highlightCode` 的关键词正则按语言缓存。旧实现**每一行**都
   `new RegExp(...)`，200 行代码块 = 200 次正则编译，长代码块会话里这是纯浪费。
3. `webui/messages.js`：`inlineMarkdown` 加纯文本快路径（既无 `<>&"'` 又无 Markdown 记号的行原样返回），
   省掉每行 5 条正则扫描；判定口径与各条替换严格一一对应，输出等价。
4. `webui/tool-card.js`：回放期间 `attachResult` 不再每次整表重画右侧时间线/统计（20 个工具卡
   = 20 次「推平再重建 1..k 行」，O(k²)），改记脏、末尾一次画完；清屏（`reset`）仍立刻可见。
5. `webui/app.js`：`renderSessionHistory`（含 system 记录的路径）套同一套批处理；记录顺序、
   单条渲染、`noteRenderedCount` 与 `buildApiHistory` 口径一字未动。
6. `src/web服务器.light`：
   - `处理会话详情` 先 `取会话` 一次，`取计划状态于(详情会话)` 与 `生成会话种子(..., 详情会话)`
     共用这份解析结果。旧路径 `取计划状态`→`取会话`（读一次）、`生成会话种子`→`读入会话`
     （同一份会话日志第二次整盘读）——反跑实测计数 2，改后 1。
   - 新增 `取计划状态于(会话对象)`（纯投影，`取计划状态(标识)` 仍原样保留给别的调用点）；
     `生成会话种子` 增可选第三参「已载会话」，不传时行为与以前完全一致。
   - 对外 JSON 键名与**顺序**不变（判据 `键序=/id/模型/工作目录/模式/权限预设/沙箱模式/计划/消息/统计`）；
     没有引入任何缓存策略（那属于另立项）。
   - 新增只读计数 `属性 会话读盘次数`，在两个真实整盘读入点自增，供判据打桩核对（不参与业务、不进响应体）。

### 反跑（证明测的是优化本身）

- 前端：`Messages.setHistoryBatch(false)` → 结构判据立刻变红（活树插入 360 ≥ 100、强制布局 360 ≥ 50），
  耗时也回到旧量级（`test_反跑_关掉批处理则性能判据立红`）。
- 前端：把 `app.js` 里的 `beginBatch/endBatch` 删掉再跑切会话用例 → 失败（`test_反跑_恢复逐条贴底…`）。
- 服务端：把详情接口改回「计划与种子各读一次盘」→ `读盘=2`，用例红（已验证，日志见本卡 summary）。

### 已知边界（本轮没做，别当已解决）

- 虚拟滚动/视口裁剪**没有做**：实测瓶颈是「每条一次强制布局 + 逐条插入」，批处理已把它压到 1 次；
  再上虚拟滚动会动「搜索/跳转/复制/工具卡展开」四类现有能力，收益不够抵风险。若后续单会话上万条
  再谈（届时首屏与总渲染要分两段量）。
- `renderSessionHistory` 仍是全量重放（不清屏的增量路径 `appendSessionTail` 保持逐条，未批处理）——
  流式追加必须逐条贴底（T-0552 的「上翻不抢位置」依赖它）。
- 服务端冷启动首次详情 2.4s（3000 事件）里剩下的主要是事件日志解码 + 统计折叠，属另一个热点
  （要动缓存/索引，超出本卡「不许顺手改缓存策略」的红线）。


## T-0816 · 工具调用批折叠（2026-12-13）

用户给 lightharness / deepseek-harness 各一张会话流截图：前者连续 5 次 `bash` 各占一张卡，后者同一批命令默认收成一行「执行了命令并已调用工具」。口径是**默认密度**，不是删信息。

落点与行为：

- `webui/messages.js`：新增批次容器 `tool-group`。连续 `addToolCard` 收进同一批；批次头默认 `body.hidden=true`，点击展开/收起，`aria-expanded` 同步。任何非工具行追加后，`ensureToolGroup()` 发现「上一行不是本批容器」就另起一批；实时 SSE 与 `renderHistory` 共用这一条路径。
- 批次归属挂在卡片元素上（`card.__lhGroup` / `__lhGroupItem`），不依赖 `Element.closest()`（测试桩明确返回 null）。并行调用的结果晚到时按归属回填**原批次**，不会串到当前批次。
- 有失败：批次自动展开、批次头变 ✗；单卡自身的失败自动展开契约不变。
- `webui/tool-card.js`：右侧时间线点击卡片时先 `el.__lhOpenGroup()` 再 `scrollIntoView`，否则只会滚到折叠的摘要行。
- `webui/style.css`：批次头是低调一行（无重边框、hover 底色），展开区一条细导引线；单卡视觉与交互不变。
- 判据：`tests/test_T0816_tool_group.py`。6 例：三连折叠为 1 行且默认折叠、正文断批、晚到结果回填、失败自动展开、回放同口径、静态锚点；另跑 T0744 / T0621 / T0811 共 12 例回归。

## T-0824 · 长思考流不再拖慢（2026-12-13）

现场：单次思考 `171138 字` 时输出速度 200 → 9.1 tok/s，界面同时变慢。读码 + 真实 Chromium 实测确认三处独立问题：

1. **前端 O(n²) + 每块强制布局**：`messages.js` 旧 `appendThinking` 每 delta `thinkBody.textContent += text`（全文重写）+ `afterAppend()` 读 `scrollHeight`；1000 块 / 171k 字实测主线程冻结 **49,266ms**。现在 delta 只进 `thinkPending`，50ms 合并 flush；`Text.appendData` 增量追加，summary/贴底只在 flush 做（≈20 次/秒），超 20,000 字自动折叠一次。同一压测降到 **1.3ms 累积 + 0.4ms 收口布局**；真实 10s 流式压测最大事件循环间隔 181ms。
2. **SSE 队列 `pop(0)`**：`实时流.light` 的 `实时队列.取出` 与 `流帧缓冲.投递` 淘汰都改读游标 + 1024/过半摊销压缩，20k 帧不再逐帧搬列表。
3. **速度分子漏推理**：`会话细节.light` 只在「推理单独上报」（`推理 > 输出`）时把推理加进 `速度token`；已含推理（`推理 <= 输出`）不重复加。171k 思考 / 正文 1500 / 165s 从 9.1 修正为 ≈615 tok/s。

判据：`tests/test_T0824_think_stream_perf.py`。手动展开 171k 字仍有一次约 96ms 的排版成本（可感知但不冻结），已登记为后续虚拟化候选，不在本卡偷做。

## T-0826 · 新会话首条消息自动命名（2026-12-13）

现场：新建会话后顶栏/侧栏一直叫「新会话」，不像其它 agent 自动起名。

根因不是没有标题生成，而是**只有非流式路径接了**：`web服务器.light` 的 `跑非流式轮程` 在轮末有「首条用户消息驱动标题生成」，WebUI 默认走流式 `后台跑一轮`，那条路径没有。于是服务端标题永远停在默认值，前端也没有更新侧栏的帧。

落点：

- 服务端新增唯一入口 `自动命名会话(服务, 会话标识, 首条文本)`：只在标题仍为「新会话」时用「首句 + 去口头前缀 + 30 字上限」生成标题更新；用户手动命名绝不覆盖；失败静默返回空串，不影响对话。非流式路径改为共用该入口。
- 流式路径在首轮开始即调用，并推 `{"种类":"会话标题","session_id","标题"}` 帧；前端 `app.js` 收到后更新顶栏 `session-title`，并调 `Sidebar.updateTitleLocal` 即时改侧栏，无需刷新或切会话。
- 判据：`tests/test_T0826_session_autoname.py`。两条真服务 E2E（首轮流式后 `/api/sessions` 标题非默认 + SSE 有标题帧；第二条不覆盖；手动命名不被覆盖）+ 双路径共用入口/前端帧处理静态锚点。

## T-1796 ~ T-1799 · dsh-v0.4.1-alpha.1 增量吸收（交互输出设置 / 失败轮文案）

- **增量甄别清单**：`docs/功能对标/0.4.1-alpha.1增量清单.md`（T-1798）。基线 `dsh-v0.4.1-alpha.1` 相对上轮 `dsh-v0.4.0-rc.1` 为 356 commits / 4081 files changed（+67,125 / −27,675），新增 `docs/upgrade-guide/v0.4.1-alpha.1/` 17 篇指南逐篇登记；本轮只吸收交互输出设置与失败轮文案，其余 Host / 插件 / 账号 / 工作区 / Cordis / CUA / 模型目录项登记、暂缓或拒绝。
- **T-1796 工作步骤展示四模式**：`transcriptView` 默认 `standard`；`src/设置生效.light` 的生效参数新增「工作步骤展示」；`webui/settings.js` 落 `data-transcript-view` 并调用 `Messages.applyTranscriptView`；`webui/messages.js` 实现 compact（完成轮次折叠）/ standard（按组折叠、实时详情、已完成推理首行预览、出错自动展开）/ detailed（最新轮次平铺、卡体默认折叠、历史按组）/ verbose（不分组不折叠、卡体默认展开），实时与回放同口径。
- **T-1797 性能与用量展示分层**：`performanceUsage` 默认 `detailed`；`src/设置生效.light` 清空降级项数组并新增「性能与用量」成九键；`webui/settings.js` 落 `data-performance-usage`；`webui/app.js` 在 compact 只保留 `#turn-tps` 与 `#sb-cache`、三段弹层入口禁用、隐藏会话统计累计与每轮用量，detailed 在 Token 用量弹层展示「本轮输入/本轮输出」；两种模式均不再给已完成轮次回填耗时；不改 token 记账、消耗计算、会话事件与 API 载荷。
- **T-1799 失败轮 failure-copy 吸收**（对齐上游提交 `43d08a3062`、`f7301f5c6c` 与 `failure-copy.ts`）：`webui/failure-copy.js` 纯逻辑模块给出稳定失败码 →「原因 + 下一步」；`webui/messages.js` 的 `addFailure` 统一实时错误帧（`webui/app.js`）与历史失败轮回放（`renderHistory` / `appendRecord`）的失败行渲染；提供方诊断仅在规则允许且非空时放入默认折叠的「详情」（`aria-expanded` 同步）；`AUTH`、`AUTH_ERROR`、`ACCOUNT_TOKEN_INVALID`、`INVALID_CREDENTIAL`、`MISSING_CREDENTIAL`、`QUOTA`、`ACCOUNT_QUOTA`、`HTTP_401` 等凭据/额度类失败码绝不回显原始文本；未知码显示内部错误；`HTTP_<status>` 归并。判据：`tests/test_T1799_failure_copy.py`。
