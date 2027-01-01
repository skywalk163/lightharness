---
class: config
status: proposed
date: 2027-01-01
owner: doubao-win10
---

## Problem

DSH 的 profile → bundles → patch 分层配置里，如果 patch 行只写差异（浅合并语义），最终配置取决于前层实际写了什么：同 id 条目漏写的键会悄悄保留前层的值，形成来源不明的半覆盖；评审者只看最后一层也无法确定最终值；删除键没有明确写法。lightharness 当前的 `合并配置` 正是这种差异式浅合并，`插件执行.设置启用` 也只写 `{"id","disabled"}` 一行。

## Decision

采纳「patch 必须重述整行」：一行 patch 必须写全该行需要的每一个键（`id` + 全部语义字段），同 id 后行整行取代前行、不做 config 浅合并；漏写必需键视为非法行并报错（带 `file:index`）。与「顺序即语义」配合：bundles 顺序决定层顺序，profile 用户 patch 层固定最后，最终 entry 表按首次出现顺序排列。

## Consequences

- 每层可独立读懂、可机械校验，排障只盯一行；删键 = 重述整行时不写该键。
- 迁移成本：现有 `plugins.json` 显式项与 `cordis.patch.json` 里的差异行需按整行补齐；迁移走影子读取 → 单写切换 → 清理，分阶段可回滚。
- 状态为 proposed：本轮只落设计与本 Note，不实现 profile/patch 代码；开工条件见 `docs/功能对标/Profile-Patch分层配置-设计.md` 第 7 节。
