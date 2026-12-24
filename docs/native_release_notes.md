# lightharness 原生发布说明（T-0943 / T-1252 签核 / T-1260 复测更新）

## 版本与状态

- 记录日期：2026-12-16（初版）；T-1252 签核：2026-12-24；T-1260 换机复测：2026-12-24
- 当前发布形态：**源码运行可用；四平台原生独立产物已真实构建（built），但发布状态全部仍为
  blocked / 未发布**：未签名、未公证；真实 LLM API 验收 pending；`linux-x64` 原生产物 Web
  E2E 仍被原生腿 Linux 专属崩溃阻断，其余平台也因签名/公证/API 验收未完成而不能发布；
  历史基线（2026-12-16）为 **preview / blocked**（Gate 0 No-Go，详见下方历史记录与
  `docs/独立EXE发布现状.md`）。
- 受控阻断历史：Gate 0（T-0929）No-Go——类方法内 `生成`（YieldStmt）、对象式
  socket/selectors 方法链、`codecs.getincrementaldecoder` 链式工厂不被原生后端支持；
  批 A 30 文件中 11/30 通过、19 阻塞；批 B 异步组件依赖 `asyncio` 未解除。T-1249/T-1250/T-1251
  已完成四平台真实构建；T-1253 已修复 macOS x64 原生独立产物 Web 启动阻断并完成实机
  mock 流式/非流式验收（darwin-x64 Web E2E 通过）；T-1260 换机复测 Windows x64 新产物
  Web mock E2E 通过（需保留 `OS=Windows_NT`），Linux x64 新产物在真实 Linux 内核与
  FreeBSD Linux 兼容层均在写出端口文件后/首批请求后 SIGSEGV RC=-11（仍 blocked）；
  T-1274 已定位该崩溃根因为 light 编译器 codegen 在 `尝试` 块内 `返回` 不发射
  `dv_try_pop` 的 try 栈泄漏（详见 `docs/native_build_linux.md` §4.6），需到 light 仓另开任务修复。
- 如实声明：当前**未产出**已签名/公证/可发布的原生安装包；未完成真实 LLM API 验收
  （本次签核环境 `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `LIGHTHARNESS_API_KEY` /
  `HARNESS_API_KEY` / `DEEPSEEK_API_KEY` 均未设置，仓库无 `.env`）；不伪造签名、公证、
  E2E 或 API 结果，不把 blocked/pending 写成已发布。

## 1. 四平台签核矩阵（2026-12-24，T-1260 复测更新）

| 平台 | 产物 | 字节 | sha256 | 构建 | 签名 / 公证 | 冒烟 / E2E | 发布状态 |
| --- | --- | ---: | --- | --- | --- | --- | --- |
| `linux-x64` | `lightharness-linux-x64` | `36197832` | `a50da3fcc9f09328dfaef9a1d0c3ebefe75cf6815939a6ab8b88063d357a5fc6` | built（FreeBSD Linux 兼容层 T-1253 基线；已在真实 Linux 内核 Ubuntu 22.04 / Linux 6.6.95 复跑） | SHA-256 已记录；GPG 分离签名 pending（未提供） | `--help` / `--cli version` 通过；Web 端点部分轮次可返回 200，但进程写出端口文件后/首批请求后 SIGSEGV RC=-11，Web E2E blocked | blocked（未签名/未发布） |
| `windows-x64` | `lightharness-windows-x64.exe` | `37058560` | `e5dc92968cea7d85567d97bd2a222aa8a7ef18fdd485be655b1a75044bf60350` | built（Win10 x64 实机，T-1260 新产物） | Authenticode 签名 blocked（无证书/signtool，未签名） | `--help` / `--cli version` 通过；Web mock E2E 通过（需 `OS=Windows_NT`；3 轮自然退出 RC=0） | blocked（未签名/未发布） |
| `darwin-x64` | `lightharness-darwin-x64` | `36021264` | `85f71438bd7ecfeb7acf9a1e892e185a5d84cd65ba981c72773dfa4279ff276f` | built（macOS x64 实机，T-1253 产物） | Developer ID codesign + notarytool + stapler blocked（0 valid identities，未签名/未公证） | `--help` / `--cli version` 通过；Web mock E2E passed_web_e2e（T-1253） | blocked（未签名/未公证/未发布） |
| `darwin-arm64` | `lightharness-darwin-arm64` | `29102486` | `8cd548d2f8af42943113f2ef762b3d78541ac704a850de9683c7995fa027b788` | built（LLVM 15.0.7 交叉编译） | Developer ID codesign + notarytool + stapler blocked（0 valid identities，未签名/未公证） | 架构/`otool -L` 已核对；运行验收 pending（待 arm64 实机，不作为本卡硬前置） | blocked（未签名/未公证/未验证/未发布） |

- 四平台产物 sha256 与各自 `docs/native_build_linux.md`、`docs/native_build_windows.md`、
  `docs/native_build_macos.md` 及构建机 `native-release-manifest.json` 一致；
  产物均不链接/不导入 `libpython` / Python DLL；`secrets_bundled=false`，未打包 `.env`。
- 真实 LLM API 验收：**pending**（原因：本次签核环境无任何 API key，无可用 `.env`）；
  不得把 mock 流式对话或源码腿结果当作真实 LLM API 验收。
- 签名/公证：**blocked**（无证书与公证凭据）；`codesign -dv` 输出
  `code object is not signed at all`，`security find-identity -v -p codesigning` 为
  `0 valid identities found`；Windows Authenticode 与 macOS notarization/stapling 均未执行。
- 已知原生腿缺陷（T-1260 实机复测登记）：
  - Linux：端口文件写出后约 0.07~0.2 秒（甚至无请求时）SIGSEGV RC=-11；T-1274 已定位
    根因为 light 编译器 codegen 在 `尝试` 块内 `返回` 时不发射 `dv_try_pop`，全局 try 栈
    每轮 accept 循环泄漏 1 层（`文件存在` 经 `errno.是达尔文或BSD` 被调用），try 栈深度累积到 15 后
    `dv_try_push()` 返回 NULL 后 `setjmp(NULL)` 触发崩溃（原猜测的
    `stdlib/选择器.light::新建选择器/探测就绪` 只是崩溃点）；根因在 light-merge，需另开
    light 仓任务修复；Linux Web E2E 继续 blocked；
  - Windows：未设 `HARNESS_ARTIFACT_DIR` 时 `artifact_dir` 缺省解析为父目录（5.2）；
    `sessions/web_*.jsonl` 为 0 字节/`_index.json` 为空（5.3）；`获取脚本路径` 启动约
    10~11 秒延迟（5.4）；均已写入 `docs/native_build_windows.md` 并保持发布 blocked。
- 发布门禁：`python scripts/build_native_release.py --check --json` 返回 `ok=true`；
  `python -m pytest -q tests/unit/test_native_release_signoff.py` 通过；
  `python scripts/ci/check_log_redaction.py --self-test` 输出 `OK`。
- 结论：**未发布**；Linux 原生 try 栈泄漏崩溃（T-1274）修复、各平台签名公证和真实 API 验收完成后再签核。

<!-- NATIVE_RELEASE_SIGNOFF_BEGIN -->
```json
{
  "schema": "lightharness-native-release-signoff/1",
  "date": "2026-12-24",
  "version": "0.1.5-lh",
  "published": false,
  "signed": false,
  "notarized": false,
  "real_llm_api": "pending",
  "real_llm_api_reason": "no API key in signoff environment; no .env",
  "platforms": {
    "linux-x64": {
      "artifact": "lightharness-linux-x64",
      "bytes": 36197832,
      "sha256": "a50da3fcc9f09328dfaef9a1d0c3ebefe75cf6815939a6ab8b88063d357a5fc6",
      "build": "built",
      "signing": "pending",
      "notarization": "not_applicable",
      "smoke": {"help": "pass", "cli_version": "pass", "web_e2e": "blocked"},
      "release": "blocked"
    },
    "windows-x64": {
      "artifact": "lightharness-windows-x64.exe",
      "bytes": 37058560,
      "sha256": "e5dc92968cea7d85567d97bd2a222aa8a7ef18fdd485be655b1a75044bf60350",
      "build": "built",
      "signing": "blocked",
      "notarization": "not_applicable",
      "smoke": {"help": "pass", "cli_version": "pass", "web_e2e": "pass"},
      "release": "blocked"
    },
    "darwin-x64": {
      "artifact": "lightharness-darwin-x64",
      "bytes": 36021264,
      "sha256": "85f71438bd7ecfeb7acf9a1e892e185a5d84cd65ba981c72773dfa4279ff276f",
      "build": "built",
      "signing": "blocked",
      "notarization": "blocked",
      "smoke": {"help": "pass", "cli_version": "pass", "web_e2e": "pass"},
      "release": "blocked"
    },
    "darwin-arm64": {
      "artifact": "lightharness-darwin-arm64",
      "bytes": 29102486,
      "sha256": "8cd548d2f8af42943113f2ef762b3d78541ac704a850de9683c7995fa027b788",
      "build": "built",
      "signing": "blocked",
      "notarization": "blocked",
      "smoke": {"help": "pending", "cli_version": "pending", "web_e2e": "pending"},
      "release": "blocked"
    }
  }
}
```
<!-- NATIVE_RELEASE_SIGNOFF_END -->

## 2. 本次交付内容

- 发布布局与四平台构建矩阵脚本：`scripts/build_native_release.py`
  （`windows-x64`、`linux-x64`、`darwin-arm64`、`darwin-x64`），支持 `--check`、
  `--matrix`、`--prepare-layout`、`--build`；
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

## 3. 平台定档（D2a / D2b / D3）

- **Windows**：真实 TLS 走系统 Schannel；真实 LLM API 验收单列 `pending`；
- **POSIX（Linux/FreeBSD/macOS）**：
  - D2a 入站：明文 HTTP + 反向代理终止 TLS；
  - D2b 出站：经本机代理/网关转 HTTP；
  - 不引 mbedTLS / OpenSSL 原生 TLS 库，不引 `asyncio`；
- **D3 安全降级**：默认拒绝写文件/命令工具，仅 `--unsafe-allow-tools` 放行；
  审计字段：时间、工具、降级原因、是否人工确认；启动时输出能力清单；
- **D1 路线 B**：原生止损时可回退 Nuitka 混合产物，保留 CLI 与 health 契约，
  能力清单标明后端，不静默回退。

## 4. 升级与兼容注意事项

- 配置带 `version` 字段，旧版迁移前备份 `.bak`，未知版本拒绝启动；
- 发布前按 `docs/native_release_checklist.md` 执行签名/公证（无证书不得伪报）、
  ABI 基线登记与日志脱敏检查；
- 源码运行方式不变：`python 运行.py examples/运行Web服务器.light`（需三仓平铺）。

## 5. 已知边界与后续

1. T-1249/T-1250/T-1251 产出的四平台产物均能通过 `--help` / `--cli version`；T-1253 已修复
   macOS x64 原生产物 Web 启动阻断并完成实机 mock 流式/非流式验收；T-1260 换机复测
   Windows x64 新产物 Web mock E2E 通过（3 轮自然退出 RC=0，最小环境需保留 `OS=Windows_NT`），
   Linux x64 新产物在真实 Linux 内核与 FreeBSD Linux 兼容层仍出现启动后/首批请求后
   SIGSEGV RC=-11（不发请求也可在写出端口文件后约 0.07 秒复现），Linux Web E2E 继续 blocked；
   T-1274 已定位根因为 light 编译器 codegen 在 `尝试` 块内 `返回` 不发射 `dv_try_pop` 的
   try 栈泄漏（最小 `.light` 复现与日志见 `docs/native_build_linux.md` §4.6），需到 light
   仓另开任务修复；
   详见 `docs/native_build_linux.md`、`docs/native_build_windows.md`、`docs/native_build_macos.md`；
2. T-1252/T-1260 签核记录：缺少 Windows/macOS 签名证书、公证凭据与真实 API key，相关项按
   blocked/pending 保留，不伪造；darwin-arm64 运行验收待 arm64 实机，不作为 T-1260 硬前置；
3. 在具备 API key 的发布环境补做真实 LLM API 流式对话验收（脱敏记录），并完成签名/公证、
   ABI 基线与发布清单归档；
4. 未签名、未公证、未发布状态不得对外称“已发布”；修复后重新执行签核并更新本文件。

相关文档：`docs/独立EXE发布现状.md`、`docs/native_build_linux.md`、
`docs/native_build_windows.md`、`docs/native_build_macos.md`、
`docs/native_runtime_boundaries.md`、`docs/native_release_checklist.md`、
`docs/native_phase3_distribution.md`、`docs/native_phase4_gates.md`、
`docs/native_phase4_diagnostics.md`、`docs/native_benchmark_report.md`、
`scripts/build_native_release.py`。
