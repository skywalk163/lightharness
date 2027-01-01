---
class: architecture
status: proposed
date: 2027-01-01
owner: doubao-mac
---

## Problem

插件热更新（HMR，D1/D2）需要感知插件入口文件的变更并增量重建受影响的插件 row。直觉方案是 inotify（Linux）或 FSEvents（macOS）等内核事件通知，但 lightharness 的部署与开发场景包含网络挂载目录（NFS/SMB/CIFS、远端开发机共享盘、容器 bind/overlay 挂载以及跨机同步目录）。这些挂载点上 inotify 的语义并不可靠：远端写入可能不触发本地事件、事件可能延迟或合并、部分文件系统的 inode watch 会在原子替换（rename）后失效，导致插件改了但服务端长期无感知，HMR 静默失效；同时不同平台的监听 API 需要各自适配，验证成本高。

## Proposal

HMR 服务端图模型（D1）采用**轮询 500ms** 检测插件入口文件变化，而不是 inotify：

- 仅开发模式启用轮询；生产模式不启动轮询回路，避免常驻 IO 开销。
- 每个插件 row 的 revision 由入口文件的 `mtime_ns + size`（或更严格的内容哈希）派生，轮询时重算各 row revision 并与当前图快照对比，只对 revision 变化的 row 生成 `rebuilt{id, rev}` 帧，未变化 row 不发帧。
- 500ms 是延迟与开销的折中：单次轮询只做少量 `stat`（或哈希），对开发体验足够快，又能规避网络挂载 inotify 不可靠与跨平台差异；轮询周期与启用开关均可在开发配置中调整。
- 帧语义对齐 `src/客户端HMR事件.light` 的三态（graph / rebuilt / unknown / invalid），前端按 revision 增量失效重建，未知帧前向兼容。

本 Note 状态为 **proposed**：前置条件是 D1「HMR 服务端图模型」落地（新建 `src/HMR图.light`、接入 `src/插件启停.light` 与 `/plugins/events` SSE）并完成改一个插件入口文件只发该 row `rebuilt` 帧的验证；D1 落地并验证后本 Note 移入 `implemented/architecture/`。

## Consequences

- HMR 行为不依赖具体文件系统的事件通知能力，在本地盘、网络挂载与容器挂载目录下表现一致。
- 采用 revision 对比与只对变化 row 发帧的策略，前端只替换变化的插件模块，不整体刷新，保留运行中 turn、排队消息与草稿。
- 代价是变更感知延迟上界约为一个轮询周期（默认 500ms），且轮询需读取入口文件元数据/内容；仅在开发模式启用，生产无额外开销。
- 若未来确需更低延迟且部署环境可确认支持可靠 inotify，可在保持图模型与帧契约不变的前提下替换检测器，不影响本决策的核心契约。
