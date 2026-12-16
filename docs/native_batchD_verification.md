# 批 D 边界验证（T-0937）

本文登记批 D 阶段的“0 桩验证”口径：对每一批（A / B1 / B2 / B3 / C）核对接口同形、
降级行为、开关、审计字段、能力清单与 health 输出。当前基线为 Gate 0（T-0929）No-Go
之后的诚实基线：Python 桩（`native_stubs/` 与 `native_stubs/gate0/`）仅用于隔离外部
依赖，不替代真实原生编译与运行验收。

## 1. 0 桩判定规则

- 0 桩表示：目标模块不依赖 `native_stubs` 中同名转发桩即可完成原生编译与执行；
- 过渡期允许显式外部依赖桩（socket/ssl/selectors 等 Gate 0 桩），但必须在能力清单中
  标注 `legacy_stub` 与移除条件；
- 任何测试不得以“桩返回成功”替代真实编译产物；无密钥/无网络/无原生运行时环境时
  必须标记 skipped 或 blocked，而不是伪报 passed；
- 每个批次的验证项必须同时覆盖：接口同形、降级行为、开关、审计字段、能力清单、health。

## 2. 分批判定表

| 批次 | 范围 | 接口同形 | 降级行为 | 开关 | 审计字段 | 能力清单 | health | 当前结论 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 批 A | 30 个 stdlib/src 门面模块 | 按规范逐文件核对 | 失败即显式 `NativeImportError` | 无额外开关 | 编译错误记录文件/行号 | 待全量转绿后生成 | 未接 | 11/30 通过，19/30 阻塞（见 T-0932） |
| 批 B1 | 选择器/事件循环/流式/HTTP服务端/并发 | 导出契约保留 | 不支持处显式阻断（YieldStmt） | 无 | 编译诊断保留 | 2/5 可原生编译 | 未接 | 部分通过，`流式.light`/`并发.light` 阻断 |
| 批 B2 | 重试/中止/异步代理/异步子进程/异步PTY | 导出契约保留 | D3：默认拒绝写/命令，`--unsafe-allow-tools` 放行 | `--unsafe-allow-tools` | 时间/工具/降级原因/是否人工确认 | 依赖 asyncio 的模块登记阻断 | 未接 | 契约在，原生阻断未解除 |
| 批 B3 | 大模型客户端/真实HTTP客户端/核心工具 | 导出契约保留 | D2a 入站明文 + 反代终止 TLS；D2b POSIX 出站经本机网关转 HTTP；Windows Schannel | 环境变量控制 key | 请求错误脱敏，不含 key | 真实 LLM API 验收单列 | 未接 | mock 回放可用；真实 API key 未设置 |
| 批 C | 总入口/核心工具/真实 HTTP 客户端 | 入口契约保留 | D1 路线 B，可回退 Nuitka 混合 | `--unsafe-allow-tools` 等 CLI 参数 | 启动诊断 JSONL 脱敏 | 启动时输出能力清单 | `GET /api/health` 返回 JSON | 待 T-0938 打包与总入口接线 |

## 3. 批 A：门面规范核对

- 依据 `tests/fixtures/native_phase0/inventory_55.json` 的批 A 30 文件清单；
- 接口同形：每个模块按 `docs/原生编译_门面适配规范.md` 保持普通 `段落/类` 顶层导出，
  禁止 Python 专属语法泄漏到原生腿；
- 降级行为：仍为 decl 0 空壳的 `HTTP.light` 等必须显式抛 `NativeImportError`，不静默成功；
- 开关：无；
- 审计：编译诊断含文件路径、错误消息、阻断根因分类；
- 能力清单：T-0931 子卡落地后由构建脚本产出；
- health：总入口接线前不适用。

## 4. 批 B1：事件循环与流式 HTTP

- 接口同形：`选择器`、`事件循环`、`流式`、`HTTP服务端`、`并发` 的导出名与参数个数保持；
- 降级行为：类方法内 `生成` 在原生后端显式报 YieldStmt，不得回退为静默空对象；
- 开关：无；
- 审计：Gate 0 最小复现 `native_stubs/gate0/最小复现_类内生成.light` 持续验证失败路径；
- 能力清单：`stdlib/选择器.light` 与 `stdlib/HTTP服务端.light` 可原生编译，
  `stdlib/流式.light` 受 YieldStmt 阻断，`stdlib/事件循环.light` / `stdlib/并发.light`
  仍依赖 Python 生态；
- health：B1 全绿后在 `health` 返回事件循环后端名称与版本。

## 5. 批 B2：异步组件与异步 PTY

- 接口同形：`异步子进程`/`异步PTY` 的 `运行/启动`、`轮询`、`取消/关闭`、`是否存活` 等保持；
- 降级行为（D3）：默认拒绝工具写操作与命令执行；显式 `--unsafe-allow-tools` 才放行；
  异步 PTY 不可用时降级为“不支持 PTY”并给出可操作错误，不得假装已启动；
- 开关：`--unsafe-allow-tools`；
- 审计字段：时间、工具、降级原因、是否人工确认（4 字段缺一不可）；
- 能力清单：能力项 `async_pty` 标为 `degraded`，`async_subprocess` 按当前实现登记；
- health：返回事件循环/PTY 降级状态，不返回敏感命令内容。

## 6. 批 B3：网络客户端

- 接口同形：`大模型客户端`、`真实GET/真实POST/真实请求`、`核心工具` 装配表保持；
- 降级行为：D2a POSIX 入站明文 HTTP + 反代终止 TLS；D2b POSIX 出站经本机代理/网关
  转 HTTP，不引 mbedTLS/OpenSSL 原生 TLS 库；Windows 真实 TLS 走 Schannel；
- 开关：API key 仅从环境变量读取（`OPENAI_API_KEY` / `ANTHROPIC_API_KEY` /
  `LIGHTHARNESS_API_KEY`），不落盘、不进日志；
- 审计：错误文本脱敏，禁止打印 key 与完整请求头；
- 能力清单：标出 `tls_backend=schannel|gateway|none` 与 `real_llm_api=verified|pending`；
- health：不探测外网，仅返回是否配置 key 的布尔值与客户端就绪状态。

## 7. 批 C：总入口与核心工具

- 接口同形：`src/总入口.light` 的 CLI 参数、`GET /api/health`、会话/数据目录自建保持；
- 降级行为：D1 路线 B——原生风险触发时止损回退 Nuitka 混合产物，保留同一 CLI 契约；
- 开关：`--unsafe-allow-tools`、配置/数据目录参数、端口参数；
- 审计：启动诊断 JSONL 字段含时间、级别、事件、错误摘要；脱敏 key；
- 能力清单：启动时输出或写入 sessions 目录，字段含 `native_backend`、
  `loop_backend`、`tls_backend`、`pty_mode`、`stub_mode`；
- health：`GET /api/health` 返回 `status`、`version`、`loop_backend`、`capabilities`，
  不得因无 key 或外部服务不可用而崩溃。

## 8. 检查点与证据

- 每批验证必须能在 `tests/unit/test_native_batchD_boundaries.py` 中定位到对应断言；
- 对未完成项（批 A 19 个阻塞、B1 3 个模块、B2 原生阻断、B3 真实 API）使用显式
  状态字符串 `blocked`/`pending`，不接受空字段或伪 `passed`；
- 证据命令统一使用仓库 venv Python + `-o addopts=""`，Windows 设置 `TMP/TEMP=G:\t`。