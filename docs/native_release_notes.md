# lightharness 原生发布说明（T-0943）

## 版本与状态

- 记录日期：2026-12-16
- 当前发布形态：**源码运行可用；原生独立 EXE 尚未达到发布条件（preview / blocked）**
- 受控阻断：Gate 0（T-0929）No-Go——类方法内 `生成`（YieldStmt）、对象式
  socket/selectors 方法链、`codecs.getincrementaldecoder` 链式工厂不被原生后端支持；
  批 A 30 文件中 11/30 通过、19 阻塞；批 B 异步组件依赖 `asyncio` 未解除；
- 如实声明：当前**未产出**四平台签名原生安装包，未进行真实 LLM API 验收（环境变量
  `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `LIGHTHARNESS_API_KEY` 未设置）。

## 本次交付内容

- 发布布局与四平台构建矩阵脚本：`scripts/build_native_release.py`
  （`windows-x64`、`linux-x64`、`darwin-arm64`、`darwin-x64`），支持 `--check`、
  `--matrix`、`--prepare-layout`；
- 静态资源随产物分发：`webui/`、`profiles/`、`agents/`、门面规范文档、`.env.example`；
- `.env` 相对产物目录读取，不打包密钥；`sessions/`、`data/` 首次启动自动创建；
- CLI 参数：`--host`、`--port`、`--data-dir`、`--sessions-dir`、`--unsafe-allow-tools`、`--help`；
- `GET /api/health` 契约：返回 `status`、`version`、`native_backend`、`loop_backend`、
  `tls_backend`、`pty_mode`、`capabilities`，不泄露 key；
- 日志脱敏检查：`scripts/ci/check_log_redaction.py`（`sk-*`、`sk-ant-*`、`ghp_*`、
  `Bearer *`、`*_API_KEY=*`、`x-api-key` 一律 `[REDACTED]`）；
- 崩溃诊断 JSONL：字段齐全、单文件 5MB、保留 3 份轮转（`.1` `.2` `.3`）、写入前脱敏；
- 性能基准脚本与 SLO：冷启动 `<1s`、TTFB 不劣于 CPython、并发 `>=200`、
  空载 RSS `<=30MB`、端到端不劣于 Nuitka（约 8.2MB 产物）；无原生产物时跳过重测，
  不伪报数据。

## 平台定档（D2a / D2b / D3）

- **Windows**：真实 TLS 走系统 Schannel；真实 LLM API 验收单列 `pending`；
- **POSIX（Linux/FreeBSD/macOS）**：
  - D2a 入站：明文 HTTP + 反向代理终止 TLS；
  - D2b 出站：经本机代理/网关转 HTTP；
  - 不引 mbedTLS / OpenSSL 原生 TLS 库，不引 `asyncio`；
- **D3 安全降级**：默认拒绝写文件/命令工具，仅 `--unsafe-allow-tools` 放行；
  审计字段：时间、工具、降级原因、是否人工确认；启动时输出能力清单；
- **D1 路线 B**：原生止损时可回退 Nuitka 混合产物，保留 CLI 与 health 契约，
  能力清单标明后端，不静默回退。

## 升级与兼容注意事项

- 配置带 `version` 字段，旧版迁移前备份 `.bak`，未知版本拒绝启动；
- 发布前按 `docs/native_release_checklist.md` 执行签名/公证（无证书不得伪报）、
  ABI 基线登记与日志脱敏检查；
- 源码运行方式不变：`python 运行.py examples/运行Web服务器.light`（需三仓平铺）。

## 已知边界与后续

1. 解除 Gate 0 三个根因并完成批 B1/B2/B3 原生重写后，再产出真实原生 EXE；
2. 批 A 剩余 19 文件按 `docs/native_batchA_acceptance.md` 的阻塞分类逐项收口；
3. 在具备 API key 的发布环境补做 Windows Schannel 真实 LLM API 验收；
4. 在四平台构建机执行签名、公证与基准实测并回填报告。

相关文档：`docs/独立EXE发布现状.md`、`docs/native_runtime_boundaries.md`、
`docs/native_release_checklist.md`、`docs/native_phase3_distribution.md`、
`docs/native_phase4_gates.md`、`docs/native_phase4_diagnostics.md`、
`docs/native_benchmark_report.md`。