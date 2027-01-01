# Agent Notes

Agent Notes 用来记录非平凡的设计决策。每份 Note 一个 Markdown 文件，生命周期由它所在的目录位置编码，评审和检索按目录即可判断该决策处于什么阶段。

## 目录规则

根目录固定为 `.agents/notes/`，结构为：

```
.agents/notes/
  README.md
  proposed/<class>/<NNNN>-<slug>.md
  implemented/<class>/<NNNN>-<slug>.md
  archived/<class>/<NNNN>-<slug>.md
```

- 第一层 `lifecycle` 只能是 `proposed`、`implemented`、`archived` 三者之一；
- 第二层 `class` 必须是非空目录名，常用取值：`architecture`、`protocol`、`plugin`、`config`、`runtime`；
- Note 文件名格式为 `<NNNN>-<slug>.md`：四位数字编号 + 连字符 + 简短英文/中文 slug；
- Note 只能放在 `lifecycle/class/` 目录下，不能直接散落在 `lifecycle/` 或 `.agents/notes/` 根目录。

## 最小元数据

每份 Note 开头必须有 YAML front matter，至少包含以下四个字段且均不能为空：

```yaml
---
class: architecture
status: implemented
date: 2027-01-01
owner: <负责人或 agent 名>
---
```

## 正文规则

- 正文（front matter 之后的第一个二级标题）必须以 `## Problem` 开头；
- 正文去掉 front matter 与标题行后必须至少有一行非空内容；
- `implemented/` 目录下的 Note 不得出现提案阶段标题：`## Proposal`、`## Plan`、`## Acceptance criteria`（大小写不敏感）；
- `proposed/` 目录可以使用提案标题，定稿落地后改为 `## Problem` 开头并移入 `implemented/`。

## 模板

```markdown
---
class: architecture
status: implemented
date: 2027-01-01
owner: doubao-mac
---

## Problem

要解决的问题与背景。

## Decision

最终决定的内容与理由。

## Consequences

带来的影响、约束与后续工作。
```

## 门禁

`scripts/notes_check.py` 扫描本目录并检查目录结构、元数据、首个二级标题、提案标题与正文非空；`scripts/ci_test.py` 已接入该检查，违规即 CI 失败。
