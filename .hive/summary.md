# T-1307 自动续跑可观测与收口：前端呈现 + 会话级轮数/步数 + 进展提示 + 文档

## 结论
已实现并全绿：前端消费 `自动续跑` 帧、「已自动续跑 N 轮」触顶文案与「继续」按钮；统计帧只增 `会话轮次`（会话级 `turn/start` 计数），顶栏/弹层轮次优先会话级、步数口径不变；生产提示规划段补「阶段性进展简报」；四处文档与 T-1305 清单已补落地指针。未改 `自动续跑.light` 决策/解析契约，未改 `webui/messages.js`，未删 T-0454 既有文案子串。

## 改动文件（git diff --stat）
```
 CHANGELOG.md                                       |  7 +++++++
 README.md                                          |  1 +
 docs/功能对标/0.4.0-alpha.1增量清单.md              |  4 +++-
 docs/功能对标/模式规格.md                           |  5 +++++
 docs/配置参考.md                                   |  4 ++++
 src/web服务器.light                                | 18 ++++++++++++++++++
 src/系统提示.light                                 |  2 +-
 webui/app.js                                       | 22 ++++++++++++++++++----
 tests/test_T1307_auto_continue_ui.py               | 新增（未跟踪）
 8 files changed, 57 insertions(+), 6 deletions(-)
```

## 实现要点
- `webui/app.js`：
  - SSE 分发新增 `json.种类 === "自动续跑"` 分支：`addSystem("已达步数上限，自动继续第 k/m 轮（步数上限 N 步）。", false)`，不结束 thinking/assistant、不改 streaming。
  - `handleEndReason` 的 `max-steps`：`自动续轮 > 0` 时文案为「本轮达到步数上限（N 步），已自动续跑 K 轮后仍触顶，已暂停。发送「继续」或 /goal 可接着跑。」并保留 `继续` 按钮；`自动续轮=0` 走旧文案。
  - `renderStatusbar` 与 `renderStatDialog`（activity）轮次均优先 `["会话轮次","轮次数","轮次","累计轮次"]`；步数顶部仍取 `["步数","本轮步数"]`，弹层沿用 `累计步数`。
- `src/web服务器.light`：新增属性 `最近会话轮次`（构造与每请求开头归 0）；新增 `更新会话轮次(会话对象)`（`长度(会话对象.查询事件("turn/start",0,0))`，经 `尝试/捕获` 忽略失败）；在排队轮、非流式轮、流式轮三处 `最近轮次数` 赋值后调用；`生成统计事件` 在 `最近会话轮次 > 0` 时写 `统计["会话轮次"]`（只增键，`轮次数` 旧口径不动）。
- `src/系统提示.light`：`规划段()` 末尾追加「多步任务里每完成一个阶段性节点（约 3–5 步或一次重要修改/验证后），用 1–2 句话简报进展：刚完成什么、下一步做什么；不要连续多步完全沉默。」；其它段与 `提示_纪律段.light` 未动。
- 文档：`CHANGELOG.md` 顶部新增 T-1306/T-1307 条目；`docs/配置参考.md` 轮数预算表加「自动续跑轮数」行 + `HARNESS_AUTO_CONTINUE_ROUNDS=0` 示例；`docs/功能对标/模式规格.md` 0.2 节加自动续跑行与说明；`README.md` 环境变量表加 `HARNESS_AUTO_CONTINUE_ROUNDS` 行；`docs/功能对标/0.4.0-alpha.1增量清单.md` 末尾补落地状态与导出改名说明。
- `src/会话细节.light`：本卡 paths 含它但无需改动（会话轮次由 `web服务器.更新会话轮次` 直接数 `turn/start` 事件；未动 `会话细节` 既有口径）。

## 验证输出
1) `python -m pytest -q tests/test_T1307_auto_continue_ui.py`：
```
.......                                                                  [100%]
7 passed in 7.99s
```
（覆盖 node 语法、静态契约、自动续跑帧渲染、自动续跑后触顶文案+继续按钮、自动续轮=0 旧文案、会话轮次顶栏优先展示、规划段简报进展与提示长度）

2) `node --check webui/app.js && node --check webui/messages.js`：
```
（退出码 0，无输出）
```

3) T-1306 回归 `python -m pytest -q tests/test_T1306_auto_continue.py`：
```
.....                                                                    [100%]
5 passed in 38.60s
```

4) 生产提示长度探针（运行.py 调 `规划段/生产提示文本/生产提示上限`）：
```
PLAN_LEN=341
PROMPT_LEN=2980
PROMPT_MAX=6000
```

5) 其它回归：
- `tests/test_T0407_收口接线.py`：`10 passed in 57.54s`；
- 批量 `tests/test_T0482_纪律段.py tests/test_T0469_提示与工具面.py tests/test_T0487_提示接线.py tests/test_T0582_计量口径.py tests/test_T0454_前端可观测.py tests/test_T1305_delta_list.py`：53 passed，仅 `test_T0582::test_一万事件折叠耗时` 在并行负载下 234.6ms ≥ 200ms 红线；单独重跑 `-k 一万事件折叠耗时` → `1 passed in 6.19s`（与本次改动无关的机器负载抖动，已如实记录）。
