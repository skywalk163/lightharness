# 批 C 分发与发布布局（T-0938）

本文件定义 lightharness 原生发布产物的目录布局、运行时目录自建、`.env` 读取策略、
CLI 参数、health 端点与四平台构建矩阵。对应的机器校验脚本为
`scripts/build_native_release.py`，门禁测试为 `tests/unit/test_native_distribution_entry.py`。

## 1. 产物目录布局

```text
<发布目录>/
  lightharness-<平台>-<架构>[.exe]   # 原生可执行文件
  webui/                               # 前端静态资源（随产物分发）
  profiles/                            # 预设配置（随产物分发）
  agents/                              # 智能体配置（随产物分发）
  docs/原生编译_门面适配规范.md       # 门面规范（随产物分发）
  .env.example                         # 配置样例，不含密钥
  .env                                 # 可选，用户自建，相对产物目录读取
  sessions/                            # 启动时自动创建（若不存在）
  data/                                # 启动时自动创建（若不存在）
```

- **静态资源**：`webui`、`profiles`、`agents` 与门面规范文档必须随产物分发；
  脚本 `--check` 校验其存在性。
- **`.env` 相对产物**：运行时以可执行文件所在目录为基准查找 `.env`，不依赖当前
  工作目录；仓库根目录的 `.env` 不打包、不提交。
- **`sessions`/`data` 自建**：首次启动时若目录不存在则自动创建（等价于 `mkdir -p`），
  脚本 `--prepare-layout <目录>` 可在发布前预创建并生成 `native-release-manifest.json`。

## 2. CLI 参数

| 参数 | 说明 |
| --- | --- |
| `--host` | 监听地址，默认 `127.0.0.1` |
| `--port` | 监听端口 |
| `--data-dir` | 数据目录（覆盖默认 `data/`） |
| `--sessions-dir` | 会话目录（覆盖默认 `sessions/`） |
| `--unsafe-allow-tools` | D3 降级开关：显式放行写/命令工具，审计记录是否人工确认 |
| `--help` | 打印帮助并退出 0 |

## 3. health 端点

- 路径：`GET /api/health`
- 返回 JSON 字段：`status`、`version`、`native_backend`、`loop_backend`、
  `tls_backend`、`pty_mode`、`capabilities`。
- 不探测外网、不返回任何 key；即使未配置 API key 也返回 `status=ok` 及
  `real_llm_api=pending`。

## 4. 四平台构建矩阵

| 平台 ID | 操作系统 | 架构 | 产物名 | 后端 |
| --- | --- | --- | --- | --- |
| `windows-x64` | windows | x64 | `lightharness-windows-x64.exe` | light-native |
| `linux-x64` | linux | x64 | `lightharness-linux-x64` | light-native |
| `darwin-arm64` | darwin | arm64 | `lightharness-darwin-arm64` | light-native |
| `darwin-x64` | darwin | x64 | `lightharness-darwin-x64` | light-native |

脚本命令：

```bash
python scripts/build_native_release.py --check --json
python scripts/build_native_release.py --matrix
python scripts/build_native_release.py --prepare-layout dist/lightharness
python scripts/build_native_release.py --build --platform darwin-x64 --out-dir dist/darwin-x64
python scripts/build_native_release.py --build --out-dir dist/current   # 缺省自动取当前平台
```

## 5. 当前状态与边界

- `--build` 已提供真实原生编译管线（T-1248）：通过 `native_stubs.dual_track.compile_native_light`
  编译 T-1247 统一入口 `examples/运行Web服务器.light`，按矩阵产出可执行文件、静态资源、
  `sessions/`、`data/` 与 `native-release-manifest.json`；各平台产物需在该平台构建机运行
  `--build` 生成，仓库不提交二进制、不伪报产物已生成或已签名；
- Windows 真实 TLS 验收走 Schannel；POSIX 按 D2a/D2b 口径经网关/反代，不引原生 TLS 库；
- D1 路线 B 保留 Nuitka 混合回退，产物命名与 CLI 契约保持一致。

## 6. 原生构建管线（T-1248）

### 6.1 前置条件与工具链环境

| 环境变量 | 说明 |
| --- | --- |
| `LIGHT_MERGE` | **必填**：light-merge 仓库根，需含 `src/llvm/compiler.py` 与 T-1243 的 `clang_ir_compat_flags` |
| `LIGHT_CLANG` | 可选覆盖 clang 路径（不设则依次查 `/usr/bin/clang`、`/usr/local/bin/clang`、`PATH`）；要求 clang 主版本 >= 14 |
| `HOST` 平台 | `--build` 仅能在目标操作系统对应构建机运行（macOS 支持 x64/arm64 同机交叉编译）；跨操作系统构建明确报错，不产出错标产物 |

缺少 `LIGHT_MERGE`、`LIGHT_CLANG` 指向不存在路径、找不到 clang、clang 版本低于 14
或 light 编译失败时，脚本以非零退出并打印可操作修复提示；不会写入 manifest 或伪报成功。

### 6.2 产物与清单

`--build` 输出目录包含：

- 矩阵命名的可执行文件：`lightharness-windows-x64.exe`、`lightharness-linux-x64`、
  `lightharness-darwin-arm64`、`lightharness-darwin-x64`（默认 `optimize_level=0`，
  编译后清理 `.ll` 中间文件）；
- 复制的静态资源：`webui/`、`profiles/`、`agents/`、`.env.example`、
  `docs/原生编译_门面适配规范.md`；**显式跳过 `.env`、`.env.*`（除 `.env.example`）及
  `.pem/.key/.p12/.pfx/id_rsa/id_ed25519` 等密钥文件**；
- 预建空目录：`sessions/`、`data/`；
- `native-release-manifest.json`（`schema=lightharness-native-release/1`），字段包括：
  `platform`、`os`、`arch`、`entry`（`examples/运行Web服务器.light`）、`backend`
  （`light-native`）、`artifact`（`path`/`absolute_path`/`bytes`/`sha256`）及顶层
  `artifact_path`/`artifact_bytes`/`artifact_sha256`、`static_assets`（相对路径清单）、
  `static_asset_details`（文件数/字节数/文件 sha256）、`clang` 与 `clang_version`、
  `light_merge`、`built_at`、`build_time_seconds`、`secrets_bundled=false`、`runtime_dirs`。

`--build` 成功时退出码 0；`--json` 输出与 manifest 同构的 JSON（额外含 `manifest_path`）。
旧 `--check` / `--matrix` / `--prepare-layout` 参数与输出保持兼容。