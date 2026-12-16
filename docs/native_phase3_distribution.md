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
```

## 5. 当前状态与边界

- 本次交付为**分发布局、清单脚本与文档门禁**；`src/总入口.light` 的 health 接线与
  原生可执行文件产出仍待 T-0934~T-0936 阻断解除后在构建机执行，不伪报产物已生成；
- Windows 真实 TLS 验收走 Schannel；POSIX 按 D2a/D2b 口径经网关/反代，不引原生 TLS 库；
- D1 路线 B 保留 Nuitka 混合回退，产物命名与 CLI 契约保持一致。