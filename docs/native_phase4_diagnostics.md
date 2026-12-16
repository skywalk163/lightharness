# 阶段四诊断与安全门禁（T-0941）

## 1. 安全降级门禁

- D3 默认策略：只读工具放行；写文件/编辑文件/命令执行默认拒绝；
- 仅当显式 `--unsafe-allow-tools`（或 `HARNESS_UNSAFE_ALLOW_TOOLS=1`）才放行危险工具；
- 审计日志（`degraded_audit.jsonl`）每条必须包含 4 字段：
  `时间`、`工具`、`降级原因`、`是否人工确认`；
- 能力清单与健康响应必须声明：`write_and_command: deny_unless_unsafe_allow_tools`、
  `sandbox.available=false`（降级桩模式）、`audit_fields` 四字段；
- 任何日志/错误输出不得包含 API key/token，统一由 `scripts/ci/check_log_redaction.py` 校验。

## 2. 原生崩溃 JSONL 诊断

原生进程未捕获异常时写 JSONL 崩溃诊断记录（每行一个 JSON 对象，LF 行尾）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `时间` | string | ISO-8601 本地/UTC 时间 |
| `级别` | string | 固定 `fatal` 或 `error` |
| `事件` | string | `native_crash` 等事件名 |
| `错误摘要` | string | 异常类型 + 消息，必须脱敏 |
| `堆栈` | string | 可读堆栈（脱敏、截断到有界长度） |
| `进程id` | int | 当前进程号 |
| `版本` | string | lightharness 版本/构建标识 |
| `平台` | string | 例如 `windows-x64` / `linux-x64` |

约束：

- **单文件上限 5MB**：写入前若将超过 5MB 则先轮转；
- **3 份轮转**：保留 `crash.jsonl`、`crash.jsonl.1`、`crash.jsonl.2`、`crash.jsonl.3`，
  最旧的第 4 份丢弃；
- **脱敏**：写入前对 `sk-*`、`sk-ant-*`、`Bearer *`、`*_API_KEY=*` 等做 `[REDACTED]`；
- 目录不可写/磁盘满时诊断失败不得影响主流程，仅降级为 stderr 一行提示。

## 3. 真实 API 发布验收口径（单列）

- 设置环境变量 `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `LIGHTHARNESS_API_KEY` 后在
  Windows Schannel 环境执行真实 LLM API 对话与流式对话；
- 发布说明必须记录：模型名、时间、结果、是否留档脱敏后的请求 ID；
- 当前测试环境上述环境变量均未设置，真实 API 验收状态为 `pending`，**不伪报通过**；
- mock 对拍只使用 Phase 0 录制回放数据。

## 4. src 全量回归

- 发布前在仓库根运行 `python scripts/ci_test.py`（或 CI 全量 job），要求全绿；
- Windows 本机 pytest 需设置短路径 `TMP/TEMP=G:\t` 并使用仓库 venv Python；
- 本卡门禁文件：
  - `tests/unit/test_native_crash_diagnostics.py`
  - `tests/unit/test_native_security_gate.py`