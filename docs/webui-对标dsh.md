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
  `refreshDock`（轮询同一拍拉 `GET /api/sessions/:id/dock`）、`moveDockItem`（点「转移这一条」）。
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

### 4. `transcriptView` / `performanceUsage` 无消费点（仍未做，等后续卡）

- 现状证据：全仓只有 `src/设置页.light:334/:335` 造行，`src/设置生效.light:28-30` 注释命中；没有渲染/行为代码读它们。T-0639 只做了口径订正：把已有消费点的 `developerTools`（代码工作工具）移出降级项，保留这两条并改成"已保存、界面暂无效果"的可理解文案。
- **为什么现在不做**：这两条的消费点属于**补功能**（决定工具卡片显示密度、状态栏详细程度），T-0639 卡片明确写"另立卡，本卡不预做"。当前设置页已如实提示"该项设置已保存、但界面暂无效果"，不影响功能正确性；等新卡排期后一并从 `未落地能力` 移除。

> 关联留痕：`docs/问题档案.md` 7-2 已记录 `test_T0554` 的"打印粘连"根因与处置；
> T-0647 把该处置真正落到 `_kv` 正则（去掉 `(?:^|\s)` 前缀锚点），并同时对齐 `test_T0472` / `test_T0453` 的过期断言。

## T-0740 · 队列区对标 dsh QueueDock（2026-12-09）

- 用户三次反馈的"插入/排队区臃肿、把输出顶掉"已按 dsh `QueueDock` 形态收口：原来 `/queue` 的 `待办` 与 `/dock` 的 `项` 分别画进 `#queue-bar-list` / `#dock-list`，同一条队列项在屏幕上出现两次；现在**唯一列表 `#dock-list`**，节点池复用，3 条 = 3 个 `li`。
- ≥2 条时只显示 `排队 N 条 ▾` 计数头（真正的 `<button>` + `aria-expanded` + `aria-controls`，键盘可达），默认收起；1 条时直接显示该行、不画头。收起只切 `hidden`，DOM 节点仍在；展开后 `max-height: 180px; overflow-y: auto`，每行单行省略。
- 目标（下一步/下一轮）与三态（等待中/转移中/已执行/未生效）全部照抄服务端 `/dock` 字段，"转移这一条"协议与运行段一行形态不变；`/queue` 独有的"已等/剩余"并入同一行，收起不丢信息。
- 判据：`tests/test_T0739_队列区折叠.py`（含两条反跑：删 hidden 逻辑、把节点池翻倍）；既有 T-0555/T-0557/T-0634 断言同步改为新结构，未删测试。

## T-0742 · 对标 dsh `repeat-tool-reminder` + 零产出侦察守卫（2026-12-09）

- dsh 的 `@deepseek-ai/dsh-repeat-tool-reminder` 抓的是 **exact-repeat**（同工具同参数 3/5/8 次），第 3/5/8 次以 `user/message` 注入模型上下文；此前 lightharness 虽有 `src/重复提醒.light` 的 1:1 实现，但**从未接线**，且它抓不到现场那句"每轮读的区域不一样、又没落手写"。
- 本卡做两件事：①把既有 `重复提醒器` 真正接进 `代理.记录结果事件`（并补导出，语义零改）；②新增 `src/侦察预算.light`，判据改为 **连续只读步数 × 工作区零改动**，阈值 4/8/12 三档 advisory，指纹取 `git status --porcelain` + HEAD（200ms 超时，失败降级为"未知"、不误报）。详见 `docs/侦察预算.md`。
- 两者都只注入 `user/message`（`source.kind = repeat-tool-reminder`），不否决、不改写工具调用——合法的长侦察确实存在；提醒同时落消息层（`状态=advisory`）供用户查看。
