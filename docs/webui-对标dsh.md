# webui 对标 deepseek-harness（dsh）：运行中插话 / 断线 / 状态单一真源

> 口径：dsh 路径一律相对 `deepseek-harness` **仓根**（不写本机绝对路径）。
> lightharness 路径相对本仓根。本文只写"差距"和"落点卡号"，不写营销式结论。
> 结论速查见 `docs/webui-五症状验收.md`；真机证据见 `reports/webui-smoke-*.{json,log}`。

## 0. 一页对照

| # | 主题 | dsh 做法（相对路径） | lightharness 现状 | 差距 | 卡号 |
|---|------|----------------------|-------------------|------|------|
| 1 | 两级 inbox（next-step / next-turn） | `packages/client/ui-chat/src/client/model/steering-history.ts`：插话按目标分 `next-step` / `next-turn` 两级存放，历史与投递分开记账 | `src/代理.light` 只有一条 `收件箱`（步边界注入）+ `src/会话队列.light` 的插入列表（轮末回落） | **没有目标标签**：前端无法区分"插到下一步"还是"插到下一轮"，服务端也不能按目标选消费点 | T-0625（一级/二级已落地）；分级标签 → **T-0634** |
| 2 | QueueDock + 一次只转移一条 | `apps/web/tests/steering.e2e.ts`：控制队列以 dock 形式常驻，转移严格串行（一次一条，转移成功才出队） | `webui/app.js` 的 `localQueue` + `queueChipEl` + 服务端 202 队列（`src/会话队列.light`）；出队由 `后台跑一轮` 的 `当` 循环单点取 | dock 形态有了（排队条 + 常驻活动条），但**没有"转移中"这一态**：前端只能看到"排队中/开始/完成"回执 | T-0554 / T-0555；转移中态 → **T-0634** |
| 3 | 事件溯源 + 断线续订阅 | `agent/inbox/spliced` 与 `user/message` 用**同一 id** 落定（拼接事件与用户消息同键）；断线按事件序号重订阅 | `user/message` 事件层有 id（T-0624）；SSE 帧带 `id: <seq>` + `since` 重放（T-0626） | **两层没对齐**：插话在事件层有 id，但会话消息层（`/api/sessions/:id` 的 `消息[]`）不写；刷新后气泡消失 | T-0624 / T-0626；消息层对齐 → **T-0631**（已补齐） |
| 4 | 中断/停止语义 | `apps/web/tests/interrupted-turn.e2e.ts`：中断是"turn 级"状态，中断后仍能读已产出内容、仍可续发 | `src/web服务器.light` 的 `/api/task/stop` → `代理.终止("user_stop")`；前端停止按钮恒可用（T-0623） | 语义基本对齐；差一个"被中断的轮"在会话库里的显式终态（现在只有 assistant 半截文本 + 无 `状态`） | T-0623；中断终态 → **T-0635** |
| 5 | 轮中两阶段展示（控制队列渲染 → 落定后 user/message 渲染） | dsh：轮中气泡来自控制队列（临时态），落定后由 `user/message` 事件接管，同一个 id 换数据源不换 DOM | `webui/app.js` 的 `Messages.addSteer(text, "pending", msgId)` → `markSteerApplied/markSteerFailed`；落定后靠 `addSystem`/刷新重绘 | 两阶段有了，但**第二阶段没有数据源**：落定后会话库里没有这条用户消息，刷新即消失 | T-0625；落定数据源 → **T-0631**（已补齐，状态=steered） |

## 1. 两级 inbox：dsh 的 next-step / next-turn

dsh 把"运行中插话"当成**带目标的投递**，不是一条布尔标记：

- `packages/client/ui-chat/src/client/model/steering-history.ts` 里，插话项带 `target: "next-step" | "next-turn"`，
  历史（用户看见的气泡）与投递（真正进上下文的队列）分开记账，同一个 id 贯穿两边。
- 目标决定消费点：`next-step` 在**下一个 step 的请求**前注入，`next-turn` 等**本轮结束后**再起一轮。

lightharness 现在有两条通道但**没有目标维**：

- 一级（`src/代理.light` 的 `收件箱`）：`驱动/驱动异步` 的 `当` 循环顶部 `注入收件消息()`，语义等价 `next-step`（T-0625 落地）。
- 二级（`src/会话队列.light` 的插入列表）：轮末 `收尾未生效插话()` 落库为「未生效」并推帧，语义等价"插到下一轮但没赶上"。

差距与落点：

- 前端 `steerIntoRunning()` 只有一种按钮（"立即插话"），无法表达"等这轮完再插" → 目标标签缺失，属 **T-0634**（目标标签与转移中态同一张卡：一起改投递目标与前端 dock 的状态机）。
- 二级通道只在"代理句柄还没建立"时才走得到，正常长任务永远走一级 → 二级实质是异常兜底，这点与 dsh 的 next-turn 不等价，**T-0634** 处理（把 next-turn 做成真实目标，而不是兜底）。

## 2. QueueDock 与"一次只转移一条"

dsh 的 e2e（`apps/web/tests/steering.e2e.ts`）钉的是**不变量**：控制队列里的项要么还在队列里，要么已经完整转移，
不允许"两处都在/两处都不在"。转移严格串行，转移失败项留在原地。

lightharness 现状：

- 前端 `webui/app.js`：`localQueue`（本地队）+ `queueChipEl`（"排队中 N"）+ `queueBarEl`（常驻活动条，轮询 `/api/sessions/:id/queue`）。
- 服务端：`src/会话队列.light` 的 `队入队/队出队/队取插话` + `后台跑一轮` 的 `当` 循环单点出队（同一条流里跑，不另起线程）。
- 判据测试：`tests/test_T0554_排队必有人取.py`（入队必有人取）、`tests/test_T0555_排队全链路E2E.py`（202 → 轮末执行 → 回执）。

差距：没有"转移中"（claiming）态，也没有"两处都在/都不在"的显式判据。前端只能靠 `[开始]/[完成]` 回执推断，
一旦回执帧丢在断线窗口里，队列条会短暂撒谎。→ **T-0634**。

## 3. 事件溯源 + 断线续订阅（`agent/inbox/spliced`、`user/message` 同 id）

dsh 的关键约束是**同一个 id 贯通三层**：控制队列项 → 事件流（`agent/inbox/spliced` 拼接 + `user/message` 落定）→ 渲染气泡。
断线时按事件序号续订阅，因为"事件流里有、消息层里也有"是同一件事的两种投影。

lightharness 现状（本仓）：

- 事件层：`user/message` 事件已带 id（T-0624 `记用户消息` / `追加消息唯一` 幂等）。
- 传输层：SSE 帧带 `id: <seq>`，`GET /api/sessions/<id>/stream?since=<seq>` 重放 + 转实时，缺口首帧 `{"种类":"流缺口"}`（T-0626）。
- **断点**：插话走 `src/代理.light` 的 `收件箱` 时，只写**事件层**（`注入收件消息` → `记录事件("user/message", …)`），
  不写**消息层**（`/api/sessions/:id` 的 `消息[]`）。真机实测：终答里能看到两条插话，但刷新后的会话详情里没有它们
  （证据：`reports/webui-smoke-20261204-184949.json` 的 `metrics.steer_in_session_store = false`）。

→ 这就是用户第 3/4 条"丢得更多、连插入的 prompt 都看不到"的残留部分，已由 **T-0631** 闭环（收件箱与队列两通道都写消息层、状态 `steered`、只存原文）；轮末残留不静默丢弃由 **T-0625** 的「收尾未生效插话」保证。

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

差距：第二阶段没有服务端数据源（会话库里没这条 user 消息），刷新后气泡消失；`markSteerApplied` 的绿勾也随刷新丢失。
→ 已由 **T-0631** 补齐（详情里带 `状态=steered`，回放即插话气泡）。

## 6. 差距清单（按优先级）

1. ~~T-0628（P0）~~ **已完成（T-0631）**：插话消息层落库——收件箱与队列两条通道都写 `消息[]`（带 id、带 `状态` 终态），轮末残留不静默丢弃。注意：原计划的卡号 **T-0628 已被 macOS 卡占用**，本条不再单独出卡。
2. **T-0634（P1）**：QueueDock 的"转移中"态 + 目标标签（next-step / next-turn），让"等这轮完再插"成为真实目标而不是兜底。
3. ~~T-0635（P2）~~ **已完成（T-0635）**：被中断的轮在消息层写显式终态（`状态: interrupted` + `中止原因: user_stop`），刷新后仍能看出"这轮是被停的"。（原写 T-0630，该号是 LightPrism 闭合监督卡，已更正。）
4. **T-0633（P1）**：承接 T-0557 的四条 xfail（执行项登记/无响应口径/真卡死可停止/非流式不堵事件循环）——原写"T-0558"，该号段已被 LightPrism 占用，改挂 T-0633。

已由 T-0621..T-0626 补齐、本卡已验收的部分：护栏假死（T-0621）、30s 误报（T-0622/T-0623）、停止按钮灰（T-0623）、
用户消息受理即落库（T-0624）、插话步内生效（T-0625）、切走/刷新续流（T-0626）。
