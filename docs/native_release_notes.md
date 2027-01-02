# lightharness 原生发布说明（T-0943 / T-1252 签核 / T-1260 复测 / T-1274+T-1279 修复更新）

## 版本与状态

- 记录日期：2026-12-16（初版）；T-1252 签核：2026-12-24；T-1260 换机复测：2026-12-24
- 当前发布形态：**源码运行可用；四平台原生独立产物已真实构建（built），但发布状态全部仍为
  blocked / 未发布**：未签名、未公证；真实 LLM API 验收 pending；`linux-x64` 原生产物
  T-1274 定位的 try 栈泄漏已由 light T-1279 修复，Web mock E2E 通过；四平台仍因签名/公证/
  API 验收未完成而不能发布；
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
  `dv_try_pop` 的 try 栈泄漏（详见 `docs/native_build_linux.md` §4.6），并已由 light 仓 T-1279
  修复、合入 light main `ced4c2c42` 后复测通过。
- 如实声明：当前**未产出**已签名/公证/可发布的原生安装包；未完成真实 LLM API 验收
  （本次签核环境 `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `LIGHTHARNESS_API_KEY` /
  `HARNESS_API_KEY` / `DEEPSEEK_API_KEY` 均未设置，仓库无 `.env`）；不伪造签名、公证、
  E2E 或 API 结果，不把 blocked/pending 写成已发布。

## 1. 四平台签核矩阵（2026-12-24，T-1275 + T-1279/T-1274 修复后更新）

| 平台 | 产物 | 字节 | sha256 | 构建 | 签名 / 公证 | 冒烟 / E2E | 发布状态 |
| --- | --- | ---: | --- | --- | --- | --- | --- |
| `linux-x64` | `lightharness-linux-x64` | `36296568` | `f79dba922d71d811bcc13400c4549c7a6ffc520256e0eac3adfbeefa18de566d` | built（fb98 FreeBSD Linux 兼容层，T-1274/T-1279 修复后重建；T-1275 一并合入） | SHA-256 已记录；GPG 分离签名 pending（未提供） | `--help` / `--cli version` 通过；Web mock E2E 通过（`/api/health` 200、webui 首页 200、流式含 `[DONE]`、非流式 200、自然退出 RC=0；sessions 落盘非空） | blocked（未签名/未发布） |
| `windows-x64` | `lightharness-windows-x64.exe` | `37518848` | `55c2a2f0dc45fc3622511b95c15c445d060054898a0b90018bd0a90340d90c27` | built（Windows x64 实机，T-1275 新产物；T-1260 旧产物 37058560 B / `e5dc9296...` 见 `docs/native_build_windows.md` §8.1） | Authenticode 签名 blocked（无证书/signtool，未签名） | `--help` / `--cli version` 通过；`artifact_dir` 缺省/无 `OS` 正确、启动无 `ps` 延迟、mock 会话持久化内容非空；3 轮 E2E 通过（`OS=Windows_NT` 仍保留为环境前提） | blocked（未签名/未发布） |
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
  - Linux：T-1274 定位的 light 编译器 codegen try 栈泄漏（`尝试` 块内 `返回` 未发射
    `dv_try_pop`，try 栈深度累积到 15 后 `dv_try_push()` 返回 NULL / `setjmp(NULL)` 触发
    SIGSEGV RC=-11）已由 light 仓 T-1279 修复并合入 light main `ced4c2c42`；T-1274/T-1279
    修复后重建 `lightharness-linux-x64`（36296568 B，sha256 `f79dba92...`），Web mock E2E
    全链路通过（`/api/health` 200、webui 首页 200、mock 流式含 `[DONE]`、非流式 200、
    自然退出 RC=0），sessions 落盘非空；GPG 签名 pending、真实 LLM API pending，发布仍 blocked；
  - Windows：T-1260 登记的三项缺陷 5.2/5.3/5.4 已由 T-1275 修复并重新构建验证（默认
    `artifact_dir` 正确、启动 ~1~2s 无 `ps` 噪声、`sessions/web_*.jsonl` 含 user/assistant
    消息且索引消息数/最后更新正确），证据见 `docs/native_build_windows.md` §8；
    遗留：允许路径之外的 stdlib 仍有 `尝试:` 内 `返回` 泄漏原生 try 栈（HTTP 长驻/多请求
    可能触顶 0xC0000005），启动期偶发未就绪也源于原生运行时/调度，需后续任务在
    编译器/运行时或 stdlib 允许路径内根治；签名/公证与真实 LLM API 验收未完成，发布仍 blocked。
- 发布门禁：`python scripts/build_native_release.py --check --json` 返回 `ok=true`；
  `python -m pytest -q tests/unit/test_native_release_signoff.py` 通过；
  `python scripts/ci/check_log_redaction.py --self-test` 输出 `OK`。
- 结论：**未发布**；Linux 原生 try 栈泄漏崩溃（T-1274 定位，light T-1279 已修复）已解除阻断，各平台签名公证和真实 API 验收完成后再签核。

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
      "bytes": 36296568,
      "sha256": "f79dba922d71d811bcc13400c4549c7a6ffc520256e0eac3adfbeefa18de566d",
      "build": "built",
      "signing": "pending",
      "notarization": "not_applicable",
      "smoke": {
        "help": "pass",
        "cli_version": "pass",
        "web_e2e": "pass"
      },
      "release": "blocked"
    },
    "windows-x64": {
      "artifact": "lightharness-windows-x64.exe",
      "bytes": 37518848,
      "sha256": "55c2a2f0dc45fc3622511b95c15c445d060054898a0b90018bd0a90340d90c27",
      "build": "built",
      "signing": "blocked",
      "notarization": "not_applicable",
      "smoke": {
        "help": "pass",
        "cli_version": "pass",
        "web_e2e": "pass"
      },
      "release": "blocked"
    },
    "darwin-x64": {
      "artifact": "lightharness-darwin-x64",
      "bytes": 36021264,
      "sha256": "85f71438bd7ecfeb7acf9a1e892e185a5d84cd65ba981c72773dfa4279ff276f",
      "build": "built",
      "signing": "blocked",
      "notarization": "blocked",
      "smoke": {
        "help": "pass",
        "cli_version": "pass",
        "web_e2e": "pass"
      },
      "release": "blocked"
    },
    "darwin-arm64": {
      "artifact": "lightharness-darwin-arm64",
      "bytes": 29102486,
      "sha256": "8cd548d2f8af42943113f2ef762b3d78541ac704a850de9683c7995fa027b788",
      "build": "built",
      "signing": "blocked",
      "notarization": "blocked",
      "smoke": {
        "help": "pending",
        "cli_version": "pending",
        "web_e2e": "pending"
      },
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


## 6. ADR-4E / T-1879 M4a-M4b 无 Python 验收状态（2027-01-02）

- **M4a：blocked（gate_passed=false，未通过门禁，不伪造通过）**。在构建机 darwin-x64（Apple clang 14 / light origin/main 含 T-1243 兼容开关）按 D12 复用 `scripts/build_native_release.py --build` 重建原生产物失败（rc=2，无新产物、不复用旧哈希）：
  `NativeImportError: '会话搜索' 导入了 Python 生态/标准库模块 'unicodedata'`。
  T-1871 守卫只覆盖 `src/总入口.light`（133 模块/0 Python 依赖），D12 构建入口 `examples/运行Web服务器.light` 闭包 175 模块，经 `web服务器` 额外引入 `asyncio`（`src/异步代理.light:29`）与 `unicodedata`（`src/会话搜索.light:21`），并有未解析模块 `事件循环`（`src/重试.light:26`）。
- 2F 覆盖收窄：静态覆盖 354/394=89.85%，`full_coverage=false`；133 模块全部可 parse，单模块独立 IR 可编 53/133（缺口 80）；按 ADR-2F 收窄 M4 范围，不宣称完整通过。
- 无 Python 镜像：本机为 sanitized PATH + Python shim 模拟（未验证真实干净容器/独立机）；`python3 -c print(1)` 命中 shim exit 97（反跑自检通过）；`python3 运行.py ...` 被 shim 拦截（rc=97，命中 1）；因无新产物，原生产物 shim 零命中 `unverified`（不虚报 0）。
- 关键能力矩阵：agent-loop、工具注册、文件读写/搜索/编辑、HTTP/本地 TLS、静态核心插件、外部动态插件、会话持久化均 blocked（无新产物）；其中 HTTP/TLS 代码接线已由 T-1867/T-1868 合入但原生产物未验证；静态核心插件未接入原生构建（ADR-3H §4）、原生外部动态加载未实现（ADR-3H §2）；命令执行类沙箱为 native_stubs fail-closed **degraded** 桩，显式登记且不计入照常运行。
- D10 预算：产品源文件口径 10 文件/290 行 ≤ 10/500（基线 `6bb67e6e`，不含生成标准库同步；stdlib 24 文件/7345 行、生成 manifest 3 文件/1185 行另列；工具/文档/测试 11 文件/1910 行不计入 D10 但已在报告披露）。
- **M4b：pending**。环境未设置任何真实 LLM API key（`OPENAI_API_KEY`/`ANTHROPIC_API_KEY`/`LIGHTHARNESS_API_KEY`/`HARNESS_API_KEY`/`DEEPSEEK_API_KEY` 均缺，无 `.env`）；不用 mock 冒充真实 API；签名/公证凭据缺失单列为发布治理 blocked。
- 报告：`reports/light_indep/4e_m4_report.json`（schema `light.indep.4e_m4_report/v1`）；ADR：`docs/独立化/ADR-4E-lightharness无Python验收.md`；发布状态仍为 **未发布/blocked**，待补原生门面、静态插件接线、原生动态加载与真实 API 验收后重跑。
