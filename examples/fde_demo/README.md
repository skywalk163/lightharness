# FDE 业务视图离线演示标准件（`examples/fde_demo/`）

> 对应卡片：T-1410（系列 `fde-v02`）。约定文档见 `docs/可演示Demo约定.md`，
> manifest 见同目录 `demo.json`，固定输出标记见 `expected.txt`。

## 用途

给「已验证可用」的业务结果挂一个**离线可重复、一条命令可跑、可判定冒烟**的演示件：
用 lightharness 的代理循环驱动一轮「业务三问」提问，后端是本机回环的
`scripts/模拟大模型.py`（`mock-chat`）——**不访问外网、不读取真实 API key、不消耗真实 token**。

## 起法（演示）

```bash
cd examples/fde_demo
python run_demo.py
```

（等价于在仓库根：`python examples/fde_demo/run_demo.py`；`demo.json` 的 `cmd` 就是 `["python", "run_demo.py"]`。）

流程：

1. 启动 `scripts/模拟大模型.py --port 0`（只绑 `127.0.0.1`，端口由内核分配，避免端口冲突）；
2. 读 `MOCK_LLM_LISTENING http://127.0.0.1:<port>` 并 GET `/healthz` 确认 `mock-chat` 可用；
3. 用占位密钥 `mock-key` + 回环端点 `HARNESS_ENDPOINT=http://127.0.0.1:<port>/chat/completions`
   跑 `python 运行.py examples/fde_demo/business_view_demo.light`；
4. 校验输出含固定标记 `DEMO_OK fde_business_view_demo`；
5. 结束自动清理模拟大模型子进程，退出码 0；任何一步失败退出码非 0。

## 冒烟命令（供 `scripts/demo_smoke.py` / CI）

```bash
cd examples/fde_demo
python run_demo.py --smoke
```

`demo.json`：`smoke` = `["python", "run_demo.py", "--smoke"]`，`timeout_s` = `40`。
本机实测完整跑完约 8–10 秒（远小于 40 秒超时），退出码 0。

## 预期输出与固定标记

完整模式示例（端口每次不同）：

```text
[fde_demo] 模拟大模型已就绪：http://127.0.0.1:49719（models=mock-chat,mock-long,mock-tool,mock-slow,mock-error）
[fde_demo] 发送消息: 业务三问：正在验证什么？已经能用什么？卡在等谁？
[fde_demo] 轮次结束: completed
[fde_demo] 离线链路完成：模拟大模型（http://127.0.0.1:49719）→ 运行.py → business_view_demo.light，用时 3.3s
模拟大模型：本机回环，离线确定性回复，不消耗真实 token
DEMO_OK fde_business_view_demo
```

`expected.txt` 中的固定标记：`DEMO_OK fde_business_view_demo`（只有代理循环 `completed` 时才由
`business_view_demo.light` 打印；失败打印 `DEMO_FAIL fde_business_view_demo` 并非零退出）。

## 限制

- **仅用于业务演示 / 验收，不等于生产部署**：不接真实在线模型，回复是确定性模拟文案；
- 需要本机有 sibling 仓库 `light-merge`（`运行.py` 找光明编译器，按既有布局自动探测）；
- 模拟大模型只允许监听回环地址（`127.0.0.1` / `localhost` / `::1`），端口默认用 `0` 由内核分配；
- 占位密钥 `mock-key` 仅用于让客户端通过「非空密钥」检查，不是真实凭据、不会落盘；
- 不写任何业务状态、不修改协调仓、不产生网络外联请求。

## 文件清单

| 文件 | 说明 |
|---|---|
| `demo.json` | manifest：`name` / `description` / `cmd` / `smoke` / `timeout_s`（相对 demo 目录） |
| `run_demo.py` | Python 入口：起模拟大模型 → 跑 .light → 校验标记 → 清理 |
| `business_view_demo.light` | 光明脚本：真实代理循环 + 模拟大模型单轮对话，成功打印固定标记 |
| `expected.txt` | 固定输出标记（`DEMO_OK fde_business_view_demo`） |
| `README.md` | 本文件 |

## Demo v0.4 工具链示例（hub / `--index` / 并行冒烟 / JUnit）

> 对应卡片：T-1473 / T-1474 / T-1475；约定见 `docs/可演示Demo约定.md` 第 4 节。
> demo 本体与既有 `demo.json` 不变，下面命令在仓库根执行：

```bash
# 多 root 静态总览页（离线 HTML / JSON）
python scripts/demo_hub.py --root examples --out demo_hub.html
python scripts/demo_hub.py --root examples --json

# 本地托管目录首页（--index 开启；不传时仍为 v0.3 静态行为）
python scripts/demo_serve.py --root examples --index --port 0
python scripts/demo_serve.py --root examples --index --check --json

# 批量冒烟并行 + JUnit 报告
python scripts/demo_smoke.py --all --root examples --jobs 2 --junit-xml demo-smoke.xml
```

## Demo v0.5 工具链示例（hub 统计筛选 / `--strict` / CSV / 筛选重试超时 / HTML 报告）

> 对应卡片：T-1519 / T-1520 / T-1521 / T-1522；约定见 `docs/可演示Demo约定.md` 第 5 节。
> 不传 v0.5 新参数时行为与 v0.4 完全一致；下面命令在仓库根执行：

```bash
# hub 统计条 + 状态筛选/关键词搜索 + 自定义标题
python scripts/demo_hub.py --root examples --title "业务 Demo 总览" --out demo_hub.html
python scripts/demo_hub.py --root examples --json

# manifest 严格校验（额外要求 expected_files 或 screenshot 至少一项）
python scripts/demo_manifest.py examples/fde_demo --json --strict

# 索引导出 CSV（列：name,dir,manifest,description,ok）
python scripts/demo_index.py --root examples --format csv --out demo_index.csv

# 批量冒烟：按名筛选 + 失败重试 + 单 demo 超时
python scripts/demo_smoke.py --all --root examples --filter fde --retries 1 --timeout 40 --json   --out demo-smoke.json --junit-xml demo-smoke.xml

# 冒烟结果一键渲染单文件离线 HTML 报告
python scripts/demo_report.py --smoke demo-smoke.json --junit-xml demo-smoke.xml   --out demo-report.html --json
```

## Demo v0.6 工具链示例（报告对比 / 首个失败即停与分片 / 清单体检 / 清单迁移 / Markdown 索引）

> 对应卡片：T-1580 / T-1581 / T-1582 / T-1583 / T-1584 / T-1585；约定见 `docs/可演示Demo约定.md` 第 6 节。
> 不传 v0.6 新参数时行为与 v0.5 完全一致；下面命令在仓库根执行（`demo.json` 本体不在此处直接改，
> 迁移先用 `--dry-run` 演练）：

```bash
# 两次冒烟结果对比（新增失败 / 修复 / 新增 / 移除；Markdown 或离线 HTML）
python scripts/demo_report.py compare --before old-smoke.json --after demo-smoke.json --format md --out demo-compare.md
python scripts/demo_report.py compare --before old-smoke.json --after demo-smoke.json --format html --out demo-compare.html --json

# 批量冒烟：首个失败即停（stopped_early）+ 稳定分片 i/n
python scripts/demo_smoke.py --all --root examples --fail-fast --json
python scripts/demo_smoke.py --all --root examples --shard 1/2 --jobs 2 --out demo-smoke-shard1.json

# 清单批量体检（字段 / 路径穿越 / 外链 / README / expected_files 缺失）
python scripts/demo_lint.py --root examples --strict --json

# v1 清单迁移到 v2（dry-run 演练不落盘；--out 另存新文件）
python scripts/demo_manifest.py --migrate-v1 examples/fde_demo/demo.json --dry-run --json
python scripts/demo_manifest.py --migrate-v1 examples/fde_demo/demo.json --out /tmp/fde_demo.v2.json --json

# 索引输出 Markdown 表格（name/dir/description/ok，正确转义 | 与换行）
python scripts/demo_index.py --root examples --format md --out demo_index.md
```
