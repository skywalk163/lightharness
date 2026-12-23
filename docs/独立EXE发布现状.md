# lightharness 独立 EXE 发布现状

> 更新时间：2026-12-24（T-1252 发布签核收尾；历史基线 2026-12-18 与 2026-12-16 记录保留在下方）。
> 本文件记录历史实测结论与当前原生编译发布状态；未验证/被阻断项一律如实标注，不伪报已有可用独立 EXE。

## 0. 当前签核状态（2026-12-24）

四平台原生独立产物均已由各自构建任务真实产出（built），但**发布状态全部为 blocked**，
未签名、未公证、未在原生产物上跑通 Web E2E，且真实 LLM API 验收 pending；**未发布**。

| 平台 | 构建 | 签名 / 公证 | 原生冒烟 | 发布状态 | 证据 |
| --- | --- | --- | --- | --- | --- |
| `linux-x64` | built（36090744 B） | SHA-256 已记录；GPG 分离签名 pending（未提供） | `--help`/`--cli version` 通过；Web E2E blocked | blocked | `docs/native_build_linux.md` |
| `windows-x64` | built（36946432 B） | Authenticode blocked（无证书，未签名） | `--help`/`--cli version` 通过；Web E2E blocked | blocked | `docs/native_build_windows.md` |
| `darwin-x64` | built（35906288 B） | codesign / notarytool / stapler blocked（0 valid identities，未签名/未公证） | `--help`/`--cli version` 通过；Web E2E blocked | blocked | `docs/native_build_macos.md` |
| `darwin-arm64` | built（29102486 B） | codesign / notarytool / stapler blocked（0 valid identities，未签名/未公证） | 架构/`otool -L` 已核对；运行验收 pending（待 arm64 实机） | blocked | `docs/native_build_macos.md` |

- 四平台产物 sha256 统一清单与状态字段见 `docs/native_release_notes.md` 第 1 节及
  `<!-- NATIVE_RELEASE_SIGNOFF_BEGIN -->` 机器可读区块；当前不发布、不提供已签名或未签名的
  正式安装包；
- 阻断原因：`当前目录` 名称遮蔽、原生腿 `生产挂载` / `_动态加载` 缺失、失效 try/jmp_buf
  栈帧（由 T-1253 跟踪修复）；Windows 另有 `artifact_dir` 缺省解析缺陷；
- 真实 LLM API 验收：**pending**（本次签核环境 `DEEPSEEK_API_KEY` / `HARNESS_API_KEY` /
  `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `LIGHTHARNESS_API_KEY` 均未设置，无 `.env`）；
- 签名/公证：**blocked**（本机 `security find-identity -v -p codesigning` 为
  `0 valid identities found`，`codesign -dv` 显示未签名；无 Windows Authenticode 证书与
  公证凭据）；不伪造已签名、已公证或已发布状态。

## 1. 当前结论（2026-12-18，历史保留）

| 方案 | 状态 | 说明 |
| --- | --- | --- |
| 源码运行 `python 运行.py ...` | ✅ 当前可用 | 需 Python 3.10+ 与兄弟目录 `light`、`lightplugin` |
| 光明原生编译纯计算程序 | ✅ 已验证 | 最小 Light 程序可原生编译为 EXE 并运行（T-0940 smoke） |
| 光明原生编译完整 Web/Agent 服务 | 🟡 Gate 0 已 Go，批 A 收口未完成 | Gate 0 最小驱动回环真跑通过（`ECHO_COUNT=4`、`SSE_STATUS=200`、`SSE_FRAMES=3`）；批 A 30/30 子卡已执行关闭，但剩余门面/空壳/原生缺陷待按 `docs/批A剩余阻塞_收口清单.md` 收口，批 B/C 异步组件与发布签名仍未完成 |
| Nuitka 混合 / 回退（D1 路线 B） | ⚠️ 备用路线 | 保留同一 CLI 与 health 契约，原生止损时回退，不静默切换 |
| PyInstaller 打包中文模块 | ⚠️ 受阻（历史） | Windows GBK 下中文模块名乱码；launcher UTF-8 部分通但 asyncio 依赖未打全 |

## 2. 历史实测结论（保留）

- **历史基线（2026-12-16）**：Gate 0（T-0929）判定 **Gate 0 No-Go**——类方法内
  `生成`（YieldStmt）等根因尚未解除；批 A 30 个文件中 11/30 通过，**19 个**阻塞
  （含 1 个 `unsupported_native`：`路径护栏` 缺 `路径护栏错误`）。该历史结论作为回归对照保留，
  当前状态以第 1 节 2026-12-18 更新为准。

| 方案 | 状态 | 原因 |
| --- | --- | --- |
| LLVM 原生编译 Web 服务器 | ❌ 不可行（历史） | 当时 LLVM 后端只支持纯计算，不支持 asyncio/http.server/文件系统等 Python stdlib |
| PyInstaller 打包中文模块 | ⚠️ 受阻 | 180+ 个中文 .light 模块，Windows GBK 编码下模块名乱码 |
| PyInstaller 打包启动器 | ⚠️ 部分通 | 中文问题通过 UTF-8 launcher 解决，但 asyncio 等 stdlib 依赖未打全 |

- **LLVM 原生后端编译纯计算程序**：历史实测可比 Python 解释快约 8.3 倍（127ms vs 1049ms）；
- 历史独立 exe 产物：`benchmark.light` → `benchmark.exe`（原生机器码，无需 Python）；
- Web 服务器（源码运行）：`python 运行.py examples/运行Web服务器.light` 可正常启动。

## 3. 为什么 Web 服务器暂时不能编译成独立 exe（当前根因）

1. **批 A 收口未完成**：30 张批 A 子卡已执行并关闭，但逐文件原生编译仍受
   `docs/批A剩余阻塞_收口清单.md` 所列缺口阻断：`threading`/`subprocess` 与
   `os.replace`/`os.getpid` 门面、传递依赖空壳模块 `随机`/`字符串处理`/`外部命令`，
   以及 `open().readline()`、模式校验器等原生运行时缺陷；
2. **异步组件依赖**：`src/重试.light`、`src/中止.light`、`src/异步代理.light` 等仍
   导入 Python `asyncio`，`异步子进程`/`异步PTY` 依赖 `进程树`/`伪终端`；
3. **发布收尾**：批 B/C 原生重写、双轨对拍与四平台构建签名/公证尚未完成；
4. **中文模块名与 stdlib 依赖链**：历史 PyInstaller 问题仍作为发布打包注意事项保留。

## 4. 发布路线与定档（D1 / D2a / D2b / D3）

- **D1 = 路线 B**：原生优先，遇到不可控阻断时止损回退 Nuitka 混合产物，保留相同
  CLI 参数与 `GET /api/health` 契约，能力清单标明 `native_backend`；
- **D2a（POSIX 入站）**：明文 HTTP 监听 + 反向代理终止 TLS；
- **D2b（POSIX 出站）**：经本机代理/网关转 HTTP，不引 mbedTLS/OpenSSL 原生 TLS 库；
- **Windows TLS**：使用系统 Schannel；真实 LLM API 验收单列，当前无 API key 环境变量，
  状态 `pending`，不伪报；
- **D3 安全降级**：默认拒绝写文件/命令类工具，仅 `--unsafe-allow-tools` 放行；
  审计字段：时间、工具、降级原因、是否人工确认；启动能力清单见
  `docs/native_runtime_boundaries.md`。

## 5. 产物与文档入口

- 四平台构建矩阵与布局脚本：`docs/native_phase3_distribution.md`、
  `scripts/build_native_release.py`（`windows-x64` / `linux-x64` / `darwin-arm64` / `darwin-x64`）；
- 发布前检查清单：`docs/native_release_checklist.md`；
- 运行时边界清单：`docs/native_runtime_boundaries.md`；
- 阶段四门禁与诊断：`docs/native_phase4_gates.md`、`docs/native_phase4_diagnostics.md`；
- 性能基准：`docs/native_benchmark_report.md`；
- 发布说明：`docs/native_release_notes.md`。

## 6. 当前可用方式（推荐）

```bash
# 客户机器安装 Python 3.10+，并平铺 light / lightplugin / lightharness 三仓
python 运行.py examples/运行Web服务器.light
```

独立 EXE 需待 Gate 0 阻断解除、批 A 全量转绿与批 B/C 原生重写完成，并由各平台构建机
签名/公证后发布；当前**不提供**已签名或未签名的四平台原生安装包。