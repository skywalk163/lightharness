# 原生运行时边界清单（T-0939）

本文件登记 lightharness 原生运行时在各平台的能力边界、降级策略与禁止依赖。

## 1. 平台与 TLS 边界

| 平台 | 入站 | 出站 TLS | 开关/备注 |
| --- | --- | --- | --- |
| Windows x64 | 本地监听 HTTP（可前置反代） | Schannel（系统原生 TLS） | 真实 LLM API 验收单列；当前无 key 时标 `pending` |
| Linux / FreeBSD（POSIX） | D2a：明文 HTTP + 反向代理终止 TLS | D2b：经本机代理/网关转 HTTP 出站 | 不引 mbedTLS / OpenSSL 原生库 |
| macOS arm64/x64 | 同 POSIX：D2a 明文 + 反代终止 TLS | D2b：经本机代理/网关转 HTTP 出站 | 不引原生 TLS 库 |

## 2. 事件循环与并发边界

- 目标模型：单线程协作式调度，禁止引入 `asyncio` 作为原生运行时依赖；
- 当前 Gate 0 No-Go 遗留阻断：
  - 类方法内 `生成`（YieldStmt）不被原生后端支持（影响 `stdlib/流式.light`、`stdio/HTTP` 流式路径）；
  - 对象式 socket/selectors 方法链未完全下沉（`HTTP服务端.light` 已可编译，运行时对象方法受限）；
  - `codecs.getincrementaldecoder` 链式工厂不支持；
- 过渡期允许 `native_stubs/gate0/` 桩隔离外部依赖，必须在能力清单标 `legacy_stub`；
- 阻塞 IO 必须通过显式线程池/事件驱动下沉，不允许在事件循环线程阻塞。

## 3. 工具与 PTY 降级（D3）

- 默认拒绝写文件/执行命令类工具；
- 仅当显式传入 `--unsafe-allow-tools` 才放行，并在审计记录中写入 4 字段：
  `时间`、`工具`、`降级原因`、`是否人工确认`；
- 异步 PTY 不可用时降级为“PTY 不支持”，能力清单标 `pty_mode=degraded`，不得假装已启动；
- 异步子进程/伪终端依赖（`从 进程树 导入`、`从 伪终端 导入`）在原生侧不可用时必须显式报错。

## 4. 止损与回退（D1）

- D1 = 路线 B：原生后端遇到不可控风险时止损回退 Nuitka 混合打包；
- 回退产物保持相同 CLI 参数与 `GET /api/health` 输出契约，能力清单标明 `native_backend=light-native|nuitka-fallback`；
- 禁止静默回退：启动日志与 health 必须显式反映当前后端。

## 5. 配置、密钥与日志

- 配置版本迁移见 `docs/native_release_checklist.md` 第 2 节；
- key 只从环境变量读取，不落盘、不进产物；
- 日志脱敏统一由 `scripts/ci/check_log_redaction.py` 校验。

## 6. 能力清单与 health 契约

启动能力清单（写入启动日志并可由 health 返回）至少包含：

```json
{
  "native_backend": "light-native|nuitka-fallback",
  "loop_backend": "light-native|degraded",
  "tls_backend": "schannel|gateway|none",
  "pty_mode": "native|degraded",
  "stub_mode": "zero|legacy_stub",
  "real_llm_api": "verified|pending"
}
```

`GET /api/health` 返回 `status`、`version`、上述能力字段与 `capabilities` 数组，不得泄露 key 或外网探测结果。