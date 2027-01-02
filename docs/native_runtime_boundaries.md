# 原生运行时边界清单（T-0939）

本文件登记 lightharness 原生运行时在各平台的能力边界、降级策略与禁止依赖。

## 1. 平台与 TLS 边界（T-1868 / ADR-3C2b 修订：D9 取代 D2a/D2b）

> **D9（当前口径）**：POSIX（Linux / FreeBSD / macOS）原生出站 TLS 直连随包静态
> mbedTLS（3C2a / T-1867：`libmbedtls.a` / `libmbedx509.a` / `libmbedcrypto.a`，
> mbedTLS 3.6.7），编译期 `-DLIGHT_TLS_MBEDTLS` + 链接三库；不再强制要求
> D2a（明文 HTTP + 反向代理终止 TLS）或 D2b（经本机代理/网关转 HTTP 出站）。
> D2a/D2b 仅作为历史策略/显式可选部署方式保留（如显式设 `HARNESS_TLS_BACKEND=gateway`
> 经网关出站），不再是 POSIX 原生 TLS 的前置条件。任何缺库/握手失败都必须显式报错，
> **禁止静默降级为明文**。

| 平台 | 入站 | 出站 TLS | 健康字段 `tls_backend` / 备注 |
| --- | --- | --- | --- |
| Windows x64 | 本地监听 HTTP（可前置反代） | **Schannel**（系统原生 TLS，3C2a 接线） | 原生 `light-native` 默认 `schannel`；真实 LLM API 验收单列，当前无 key 时标 `pending`；本机环境未实跑 Windows，静态契约验证 |
| Linux / FreeBSD（POSIX） | 本地监听 HTTP（可前置反代，可选） | **D9：直连 mbedTLS 3.6.7 静态库**（3C2a / T-1867） | 原生 `light-native` 默认 `mbedtls`；可显式设 `HARNESS_TLS_BACKEND=gateway` 走代理/网关；不再引 OpenSSL |
| macOS arm64/x64 | 本地监听 HTTP（可选反代） | **D9：直连 mbedTLS 3.6.7 静态库**（3C2a / T-1867） | 原生 `light-native` 默认 `mbedtls`；可显式 `gateway`；本机开发验证平台（x86_64） |
| 任意（源码腿 `python-source`） | 本地 HTTP | 运行时注入 Python `ssl`（`stdlib/流式TLS.light` Python 腿保留） | 健康字段默认 `none`（除非显式 `HARNESS_TLS_BACKEND`）；不冒充原生 TLS |

补充（T-1868 适配层）：
- `stdlib/流式TLS.light` 原生腿已改为调用 3C2a 的 `tls_wrap` / `tls_set_verify` /
  `tls_add_trusted_cert` / `tls_handshake` / `tls_want_event` / `tls_send_n` /
  `tls_recv` / `tls_recv_status` / `tls_free` / `tls_last_error`，默认校验证书与
  主机名，失败抛 `TLS握手错误`（带 mbedTLS/证书校验原因，不返回原 fd、不回退明文）。
- 原生运行时未编入 mbedTLS/Schannel（stub）时 `原生TLS可用()` 为假，`升级TLS连接`
  显式抛 `TLS不可用错误`；不会伪装握手成功或明文回退。
- `tls_backend` 枚举固定为 **`mbedtls|schannel|gateway|none`**（`src/原生入口.light`
  的 `TLS后端枚举` 与 `src/web服务器.light` 的 `解析TLS后端` 同步）：
  `HARNESS_TLS_BACKEND` 显式值若在枚举内则采用，非法值回落 `none`（不回显任意串）；
  未设置时 `light-native` + Windows（`OS=Windows_NT`）→ `schannel`，
  `light-native` + POSIX → `mbedtls`，`python-source` → `none`。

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
  "tls_backend": "mbedtls|schannel|gateway|none",
  "pty_mode": "native|degraded",
  "stub_mode": "zero|legacy_stub",
  "real_llm_api": "verified|pending"
}
```

`GET /api/health` 返回 `status`、`version`、上述能力字段与 `capabilities` 数组，不得泄露 key 或外网探测结果。

`tls_backend` 枚举与自动推导规则见第 1 节；`none` 仅表示源码腿默认/未启用或非法覆盖回落，不得用来掩盖“原生缺库却继续明文出站”。