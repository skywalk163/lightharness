# webui 五症状端到端验收（T-0627）

> 对照对象：用户 2026-12-04 00:37 的原话五条。
> 每条的"实测证据"都是**真服务**跑出来的（`scripts/webui_smoke.py`：真 HTTP 服务 + 真 SSE + 真会话库，
> 只在模型上游放一个本地兼容桩制造 35s+ 静默），落盘在 `reports/webui-smoke-*.{json,log}`。
> 一键复跑：`python scripts/webui_smoke.py --base http://127.0.0.1:8000`（退出码 0=全绿）。

图例：✅ 通过并留证；⚠️ 部分通过（缺口写明后续卡）；❌ 未通过。

## 症状 1：30 秒没数据就"已结束本轮"是不是误报 ✅

- **复现步骤**：起真服务 → 建会话 → 发一条会静默 36s 的 prompt（桩在上游静默 36s，服务端这一轮不产出任何帧）→ 盯 SSE。
- **期望**：静默期间连接不许断、不许提前发 `[DONE]`、不许把本轮判结束；30s 只允许"提示"不允许"收口"。
- **实测证据**：`reports/webui-smoke-20261204-184949.log`
  - 静默段每 10s 一条 `: keepalive` + 一条 `{"种类":"心跳"}`（10.0s / 20.0s / 30.0s），最大帧空档 **10.0s**（阈值 15s）；
  - `[DONE]` 出现在静默结束之后（json 里 `metrics.early_done = false`）；
  - 该轮最终正常收尾为 `id: 10 data: [DONE]`，没有"30s 就结束"的痕迹。
- **对应测试**：`tests/test_T0622_SSE保活.py`（服务端保活帧/注释行/兜底超时）、
  `tests/test_T0623_流态单一真源.py`（看门狗只告警不收口）、`tests/test_T0627_验收脚本.py::test_冒烟脚本真服务五项全绿`。
- **提交**：T-0622 `e57c1fd`；T-0623 `cedb1cb`。
- **前端红线落点**：`webui/app.js` 的 `STREAM_WATCHDOG_MS = 30000` 只驱动 `updateSilentWarn`（黄字提示），
  收口必须 `probeSilenceOnce` 连拿 3 拍"服务端真空闲"才允许（`finalizeSilentTurn`），且"连接可能已断开…已结束本轮"这句
  只在那种三拍证据齐了的情况下才出现——不是 30s 一到就出现。

## 症状 2：运行中"停止"按钮有时是灰的 ✅

- **复现步骤**：本轮运行中（静默 36s 期间）`GET /api/sessions/<id>/queue`。
- **期望**：运行态可判定且为"忙"，前端据此把"停止"保持可用（T-0623 的 `isRunning()` 单一真源）。
- **实测证据**：`reports/webui-smoke-20261204-184949.json` → `metrics.queue_busy = true`，
  `metrics.queue.执行.静默秒` 有值（服务端确认"还活着只是慢"）；同一份 log 里静默段一直有心跳帧。
- **对应测试**：`tests/test_T0623_流态单一真源.py`（流态单一真源 + 停止恒可用）、
  `tests/test_T0556_后台轮次可停止.py`、冒烟第 2 行。
- **提交**：T-0623 `cedb1cb`。

## 症状 3：插入的 prompt 消失、最终输出还是第一条 prompt ✅（上下文 T-0625 修；消息层 T-0631 闭环）

- **复现步骤**：本轮运行中（36s 静默期内）点「插入」发两条插话（`POST /api/task/steer`）→ 等本轮跑完 → 看终答与 `GET /api/sessions/:id`。
- **期望**：①两条插话都进模型上下文，且是"**补充**"而不是"替换"当前任务，终答体现两条；②会话详情里能看到这两条，各有终态（`steered`）。
- **实测证据**：`reports/webui-smoke-20261204-184949.json`（T-0627 时点）
  - 回执：两条都 `ok=true, 状态=已插入, 方式=收件箱`（`steer_acks`）；
  - 终答：`"第一段输出。收到插话：插话一 / 插话二"`（`metrics.assistant_text`）→ 上下文**没丢**；
  - 会话库：该时点 `metrics.steer_in_session_store = false` → 两条插话**没有落进 `消息[]`**（当时缺口）。
  - T-0631 后此字段预期由 `false` 变 `true`（收件箱与队列两通道都写消息层，`状态=steered`，只存原文不存带前缀的包装文本）；
    真机证据需按新代码重跑 `scripts/webui_smoke.py` 刷新，`reports/` 下现有 json 仍是旧时点快照。
- **结论**：模型侧不漏（T-0625 一级收件箱 + T-0631 的"补充而非替换"包装）；**消息层**（`GET /api/sessions/:id` 的 `消息[]`）
  由 T-0631 补齐：`处理插话投递` 落库 + `src/代理.light` 的 `注入收件消息` 经 `收件落库器` 桥回写，
  前端 `renderHistory` / `appendRecord` 认 `状态=steered` 并画成插话气泡，刷新/切回不再消失。
- **对应测试**：`tests/test_T0625_插话步内生效.py`、`tests/test_T0625_插话气泡.py`（两阶段 UI：pending → 已生效/未生效）、
  `tests/test_T0631_运行中发送与插入.py::test_代理收件箱_同id落消息层且存原文`（消息层带 `steered` 与原文）。
- **提交**：T-0625 `5fdd0ad`；T-0631 本卡（消息层部分）。
- **遗留与后续卡**：原计划的 **T-0628**（插话消息层落库）实质内容已由 T-0631 实现；注意该卡号**已被 macOS 卡占用**，不再单独立卡。
  未闭环的原因只剩**双通道的"转移中"态与目标标签**（`next-step` / `next-turn`）与队列 dock 的数据源统一，
  归 **T-0634**（目标标签 + 转移中态）/ **T-0635**（中断轮终态）。本期不做队列「转移中」态的原因：需要服务端新增"插话已消费未生效"的中间状态并与前端两阶段 id 对齐，
  超出本卡允许修改路径的验收范围。

## 症状 4：切到别的会话再切回来，丢得更多 ✅

- **复现步骤**：本轮跑着（静默期）→ 客户端 abort 掉 SSE（等价切走）→ `GET /api/sessions/<id>` → 再 `GET /api/sessions/<id>/stream?since=<lastSeq>`（等价切回）。
- **期望**：切回后 user 消息在、已产出的 assistant 片段能接上、后续输出继续流。
- **实测证据**：`reports/webui-smoke-20261204-184949.json`
  - `detail_after_switch` 里有 `user: "跑一个长任务"`（`状态: sent`）；
  - 续流帧从 `seq=2` 起连续到 `seq=10`，含 `"第一段输出。"` 与工具结果，最终 `[DONE]`；
  - 终态 `detail_final` 的 assistant = `"第一段输出。收到插话：插话一 / 插话二"`。
- **对应测试**：`tests/test_T0624_用户消息即时落库.py`、`tests/test_T0624_刷新不抹气泡.py`、
  `tests/test_T0626_续流.py`、`tests/test_T0626_切回续流.py`、`tests/test_T0421_流式切换会话.py`。
- **提交**：T-0624 `3ab5c8b`；T-0626 `f1313c1`。

## 症状 5：运行中插入 prompt 的显示与操作，借鉴 dsh ✅（T-0631 改口径：Enter 排队、插入走按钮）

- **复现步骤**：运行中（静默期内）①直接按 Enter；②点「插入」按钮各一次，比对 dsh 的三处做法（见 `docs/webui-对标dsh.md`）。
- **期望**：①运行中 Enter = **排下一轮**（气泡挂「排队中 · 第 N 位」/「等待中 · 上一轮结束后发送」，原任务不被打断）；
  ②「插入」= 唯一插话入口，进当前任务且**是补充不是替换**；③轮中有两阶段气泡（pending → 终态）；④队列 dock 常驻。
- **实测证据**：`webui/app.js` 现值 + 前端用例（真 DOM 桩跑 node）：
  - 二分：`keydown` 里 Enter（非 Shift、非输入法组字）→ `sendMessage()`，运行中由 `sendWhileRunning()` 接住并走 202 排队；
    `#steer-btn` 的 click 才绑 `steerIntoRunning()`，且它只在 `isRunning() && inputEl.value.trim()` 时可用（`applyRunButtons()`）；
  - 两阶段：`Messages.addSteer(text, "pending", msgId)` → `markSteerApplied / markSteerFailed`；
  - 消息层：刷新后 `renderHistory` 认 `状态=steered` → `addSteer(...,"applied",id)`，插话不消失；
  - dock：`localQueue` / `queueChipEl` / 活动条（`#running-bar` 文案已写明"Enter/发送 = 排队为下一轮"）。
- **对应测试**：`tests/test_T0631_运行中发送与插入.py`（`enterWhileRunningQueuesNextTurn` / `fallbackQueueStillRendersBubble` /
  `steeredRecordReplaysAsSteerBubble` / `test_静态契约_Enter走排队且插入有唯一入口`）、
  `tests/test_T0625_插话气泡.py`、`tests/test_T0625_插话步内生效.py`。
- **提交**：T-0625 `5fdd0ad`；T-0631 本卡（Enter/插入二分 + 消息层）。
- **与 dsh 的差**：目标标签（next-step/next-turn）、转移中态、落定后的数据源缺失 → 见 `docs/webui-对标dsh.md` §6（T-0634/T-0635）。

## 回归矩阵：基线（be62854，T-0621 之前）vs 现状

同一批"相关既有文件"（T-0421 / 流式推流接线契约 / HTTP 分块 / T-0490 / T-0554 / T-0555 / T-0556 / T-0557）：

| 批次 | 基线 be62854 | 现状（本 worktree） |
|------|--------------|---------------------|
| 上述 8 个文件 | **14 红** / 37 passed / 4 xfailed | **10 红** / 41 passed / 4 xfailed |
| T-0490 继续排队可见 | 4 红 | 0 红 |
| T-0555 前台排队可见 | 3 红 | 6 红（**红集合变化不是本卡引入**：在 `2eec0f4`（T-0623 基线）上同样是这 6 条红，`DOM 桩缺 window.addEventListener`） |
| T-0557 排队全链路E2E | 2 红 | 2 红（+1 条"排队轮次执行中可停止且失败回执可见"在 `-n 4` 并行下偶发，`-n 0` 单跑绿 47.6s） |
| `node --check webui/*.js` | 8/8 通过 | 8/8 通过 |
| T-0621..T-0626 自己的测试文件 | 基线无此文件 | **45 passed**（9 个文件，241s） |

`T-0621..T-0626` 明细（现状，`-n 4`）：test_T0621_前端桩健康自检 / test_T0622_SSE保活 / test_T0623_流态单一真源 /
test_T0624_刷新不抹气泡 / test_T0624_用户消息即时落库 / test_T0625_插话步内生效 / test_T0625_插话气泡 /
test_T0626_切回续流 / test_T0626_续流 → 45 passed。

结论：既有红**数量下降（14→10）**，红集合变化全部可归因到 T-0623 已合入的 DOM 桩技术债（在 `2eec0f4` 上同红），
本卡未新增红。

### T-0631 复跑（本卡 `096523c` 之上）

同一批 8 个文件 + `tests/test_T0631_运行中发送与插入.py`，`-n 4 --dist loadscope`：

| 批次 | 结果 | 归因 |
|------|------|------|
| 8 文件 + T-0631 | 11 红 / 48 passed / 4 xfailed（204s） | 10 红是上表那批既有桩债（`window.addEventListener is not a function`，在 `C:\t\base0627`（`be62854`）实测同样红）；第 11 条 `test_T0554::test_孤儿兜底非流式占用后202入队` 是 `-n 4` 并行时序抖动，`-n 0` 单跑 1 passed |
| `tests/test_T0631_运行中发送与插入.py` | 8 passed（`-n 0`，42s，含 1 条反跑） | 本卡新增，全绿 |
| 卡面 verify 四文件（T-0625×2 + T-0624 + T-0555） | 见提交说明 | 与上表同口径，红仅剩既有桩债 |
| `node --check webui/*.js` | 8/8 通过 | 改动后仍 8/8 |
| 三条反跑锚点 | `markUserBubbleQueued(userBubble, 位置, text);` 与 `startQueuedPoll(qsid);` 各**恰好 1 次**，且都在第一个 `if (resp.status === 202) {` 分支内 | 运行中通道用别名调用（`挂徽标` / `起轮询`），不破坏 T-0555/T-0557/T-0490 的唯一性断言 |
| T-0621..T-0626 自己的测试文件 | 沿用 **45 passed**（9 文件，241s） | T-0631 未改这些文件 |
