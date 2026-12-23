# T-1247 原生独立产物入口契约

本文件落地 `docs/native_release_notes.md` / `docs/native_phase3_distribution.md` /
`scripts/build_native_release.py` 已对外声明、但源码此前未实现的入口契约。
**当前状态：源码运行可用；原生独立 EXE 尚未达到发布条件，未产出、未签名、未发布四平台安装包。**
真实构建管线由 T-1248 负责，本卡只落地入口与契约，不宣称已发布产物。

## 1. 统一入口

- `examples/运行Web服务器.light`：**CLI + Web 双模统一入口**。
  - 源码腿：`python 运行.py examples/运行Web服务器.light -- [选项]`
  - 独立产物：编译该入口为可执行文件后直接执行 `<产物>/lightharness-<平台>-<架构>[.exe] [选项]`，
    不依赖 Python 与 `运行.py`。
  - `--cli`（或 `HARNESS_NATIVE_MODE=cli`）转 `src/总入口.light` 的无头 CLI；
    缺省或 `--web` 启动 HTTP 服务。
- `src/原生入口.light`：纯声明的契约模块（CLI 参数表、静态资源表、运行目录表、
  health 路径与字段表、入口摘要），无重依赖，便于原生后端与测试直接导入。
- `src/总入口.light`：提供 `解析产物参数` / `应用产物参数` / `解析产物目录` /
  `加载产物环境文件` / `准备产物布局` / `产物参数用法`，被统一入口复用。

## 2. argv 契约与环境变量兼容

| 参数 | 说明 | 兼容环境变量 |
| --- | --- | --- |
| `--host <地址>` | 监听地址（默认 `127.0.0.1`） | `HARNESS_BIND` |
| `--port <端口>` | 监听端口（1..65535） | `HARNESS_WEB_PORT` / `HARNESS_PORT` |
| `--data-dir <目录>` | 数据目录（默认 `<产物目录>/data`） | `HARNESS_DATA_DIR` |
| `--sessions-dir <目录>` | 会话目录（默认 `<产物目录>/sessions`） | `HARNESS_SESSIONS_DIR` / `HARNESS_ROOT` / `HARNESS_HOME` |
| `--unsafe-allow-tools` | D3 降级开关，显式放行写/命令工具 | `HARNESS_UNSAFE_ALLOW_TOOLS=1` |
| `--cli` / `--web` | 启动模式（缺省 web） | `HARNESS_NATIVE_MODE` |
| `-h`, `--help` | 打印帮助并退出 0 | — |

- 显式 argv 优先于 `HARNESS_*`；`HARNESS_*` 继续兼容既有源码运行方式。
- 未知参数打印 `未知参数: <token>` 与用法并以退出码 2 结束；
  `--port` 非 1..65535 整数、取值型参数缺值同样以退出码 2 结束。
- `会话存储` 内部固定拼一层 `sessions`：`--sessions-dir <父>/sessions` 时会话落该目录；
  自定义目录名时以其为持久化根，会话落 `<目录>/sessions`。

## 3. `GET /api/health` 契约

- 路径：`GET /api/health`，认证口径与 `GET /health` 对齐（非敏感 GET 白名单放行；
  非 loopback 绑定仍受既有 `X-Auth-Token` / `?token=` 网络级门禁约束）。
- 响应字段（仅白名单拼装，绝不遍历环境变量、客户端或令牌）：
  `status`、`version`、`native_backend`、`loop_backend`、`tls_backend`、`pty_mode`、
  `stub_mode`、`real_llm_api`、`capabilities`、`请求数`。
- `capabilities` 含 `web_api`、`health_api`、`cli`、`config_env` 与
  `degraded_tools`（显式 `--unsafe-allow-tools` 时为 `unsafe_tools`）。
- 源码腿如实标 `native_backend=python-source`、`loop_backend=degraded`、
  `tls_backend=none`、`pty_mode=degraded`、`real_llm_api=pending`；
  原生产物由启动器通过 `HARNESS_NATIVE_BACKEND` / `HARNESS_LOOP_BACKEND` /
  `HARNESS_TLS_BACKEND` / `HARNESS_PTY_MODE` 注入真实后端，不静默伪报。
- 不探测外网、不返回任何 API key / token（即使已配置 `OPENAI_API_KEY` 等）。

响应样例（脱敏，源码腿）：

```json
{"status": "ok", "version": "0.1.5-lh", "请求数": 1, "native_backend": "python-source",
 "loop_backend": "degraded", "tls_backend": "none", "pty_mode": "degraded",
 "stub_mode": "zero", "real_llm_api": "pending",
 "capabilities": ["web_api", "health_api", "cli", "config_env", "degraded_tools"]}
```

## 4. 产物目录相对资源解析

按「可执行文件所在目录」（源码腿由 `HARNESS_ARTIFACT_DIR` / `HARNESS_PROJECT_ROOT` /
入口脚本目录推导，最后回落 `当前目录()`）解析：

- 静态资源：`webui/`、`profiles/`、`agents/`、`.env.example`；
- `.env` 可选读取：仅填充尚未设置的进程环境变量，进程环境优先；**不打包密钥**；
  `POST /api/config` 写回的 `.env` 路径亦相对产物目录；
- `sessions/`、`data/` 首次启动自动创建（`--data-dir` / `--sessions-dir` 覆盖时创建覆盖目录）；
- 静态页面根由 `HARNESS_WEB_UI_DIR` 指向 `<产物目录>/webui`，与启动 cwd 解耦。

## 5. 验证

```bash
python -m pytest -q -o addopts=--timeout=300 tests/unit/test_native_distribution_entry.py
```

门禁包含：既有布局/矩阵/文档断言；源码腿真启动服务断言 `/api/health` 字段齐全且无 key 泄漏、
`--help` / 未知参数 / 非法端口行为、相对产物目录解析与静态资源服务。
