# lightharness 独立 EXE 发布现状

> 更新时间：2026-12-16（T-0943）。本文件记录历史实测结论与当前原生编译发布状态；
> 未验证/被阻断项一律如实标注，不伪报已有可用独立 EXE。

## 1. 当前结论（2026-12-16）

| 方案 | 状态 | 说明 |
| --- | --- | --- |
| 源码运行 `python 运行.py ...` | ✅ 当前可用 | 需 Python 3.10+ 与兄弟目录 `light`、`lightplugin` |
| 光明原生编译纯计算程序 | ✅ 已验证 | 最小 Light 程序可原生编译为 EXE 并运行（T-0940 smoke） |
| 光明原生编译完整 Web/Agent 服务 | ⛔ 阻断（Gate 0 No-Go） | 类方法内 `生成`（YieldStmt）、对象式 socket/selectors、`codecs` 工厂未支持；批 A 11/30 编译通过，批 B 异步组件依赖 asyncio |
| Nuitka 混合 / 回退（D1 路线 B） | ⚠️ 备用路线 | 保留同一 CLI 与 health 契约，原生止损时回退，不静默切换 |
| PyInstaller 打包中文模块 | ⚠️ 受阻（历史） | Windows GBK 下中文模块名乱码；launcher UTF-8 部分通但 asyncio 依赖未打全 |

## 2. 历史实测结论（保留）

| 方案 | 状态 | 原因 |
| --- | --- | --- |
| LLVM 原生编译 Web 服务器 | ❌ 不可行（历史） | 当时 LLVM 后端只支持纯计算，不支持 asyncio/http.server/文件系统等 Python stdlib |
| PyInstaller 打包中文模块 | ⚠️ 受阻 | 180+ 个中文 .light 模块，Windows GBK 编码下模块名乱码 |
| PyInstaller 打包启动器 | ⚠️ 部分通 | 中文问题通过 UTF-8 launcher 解决，但 asyncio 等 stdlib 依赖未打全 |

- **LLVM 原生后端编译纯计算程序**：历史实测可比 Python 解释快约 8.3 倍（127ms vs 1049ms）；
- 历史独立 exe 产物：`benchmark.light` → `benchmark.exe`（原生机器码，无需 Python）；
- Web 服务器（源码运行）：`python 运行.py examples/运行Web服务器.light` 可正常启动。

## 3. 为什么 Web 服务器暂时不能编译成独立 exe（当前根因）

1. **原生后端能力边界**：Gate 0（T-0929）确认类方法内 `生成`（YieldStmt）不被支持，
   `stdlib/流式.light` 直接阻断；对象式 socket/selector 方法链与
   `codecs.getincrementaldecoder("utf-8")()` 链式工厂不支持；
2. **异步组件依赖**：`src/重试.light`、`src/中止.light`、`src/异步代理.light` 等仍
   导入 Python `asyncio`，`异步子进程`/`异步PTY` 依赖 `进程树`/`伪终端`；
3. **批 A 门面未收口**：30 个批 A 文件中 11 个可原生编译，19 个失败（空壳模块
   `HTTP`/`字符串处理`/`外部命令`/`随机`，未处理 Python 导入 `subprocess`/`signal`/
   `threading`/`locale`/`math`/`ssl`，以及“未定义的段落”等），详见
   `docs/native_batchA_acceptance.md`；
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