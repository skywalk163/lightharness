# Windows x64 原生独立 EXE 实机构建与 E2E 验收（T-1250 / T-1260）

> 结论先行（T-1260，2026-12-24）：**构建成功，T-1253 修复后 Web E2E 已在 Windows x64 实机跑通**——
> 真实产出 `lightharness-windows-x64.exe`（无 Python DLL 依赖），`--help` / `--cli version` 通过；
> 在保留 `OS=Windows_NT` 的最小环境里，`/api/health`、webui 首页 200、mock 流式（含 `[DONE]`）/
> 非流式对话、8 秒寿命自然退出 RC=0 连续 3 轮全部通过，`sessions/` 与 `data/` 落产物目录。
> 仍存在的缺陷：未设 `HARNESS_ARTIFACT_DIR` 时产物目录解析到 cwd 的父目录（5.2）；会话文件已创建但
> 消息内容 0 字节（5.3，原生值语义，超出本卡 paths）；未签名、无真实 LLM API 验收，发布状态仍 blocked。

## 1. 实机环境

| 项 | 值 |
|---|---|
| 机器 / 宿主 | win10 本机（scnet-win） |
| 操作系统 | Microsoft Windows 10 专业版 10.0.19045 x64（64 位） |
| CPU | Intel(R) Xeon(R) CPU E5-2643 v2 @ 3.50GHz |
| Python（仅构建驱动） | Python 3.13.16 (MSC v.1944 64 bit AMD64) |
| clang（LLVM） | `C:\Program Files\LLVM\bin\clang.exe`，`clang version 22.1.8 (https://github.com/llvm/llvm-project ca7933e47d3a3451d81e72ac174dcb5aa28b59d1)`，major=22 |
| light 编译器 | 含 T-1243 `clang_ir_compat_flags`；本次用缓存 `G:\t\lh_win_t1250_cache\light_1dc45f2a88a44ce5`（与 `gitea/main` @ `1716e1f07` 同源）作为 `LIGHT_MERGE` |
| lightharness base | `task/T-1260` @ `dd46df5`（包含 T-1253 Web 启动/轻量 mock 修复），2026-12-24 实机换机构建复测 |

## 2. 构建命令与结果（T-1260 重新构建）

```powershell
$env:LIGHT_MERGE = "G:\t\lh_win_t1250_cache\light_1dc45f2a88a44ce5"
$env:TMP = "G:\t"; $env:TEMP = "G:\t"
python scripts/build_native_release.py --build --platform windows-x64 `
  --out-dir G:\t\lh_release_1260\win --json
```

- 退出码 0；`build_time_seconds = 238.95`；`built_at = 2026-12-24T01:41:10Z`；
  `entry = examples/运行Web服务器.light`；`backend = light-native`；`optimize_level = 0`。
- 产物：`G:\t\lh_release_1260\win\lightharness-windows-x64.exe`
  - 字节数：**37058560**
  - sha256：**e5dc92968cea7d85567d97bd2a222aa8a7ef18fdd485be655b1a75044bf60350**
- 发布清单：同目录 `native-release-manifest.json`（schema `lightharness-native-release/1`，
  `artifact` 的 bytes/sha256 与实测一致）。
- 静态资源：`webui`（11 文件 / 610529 B）、`profiles`（3 / 225 B）、`agents`（2 / 1022 B）、
  `.env.example`（634 B，sha256 `523a756f...`）、`docs/原生编译_门面适配规范.md`（38469 B）；
  `sessions/`、`data/` 预建；`secrets_bundled = false`，产物目录无 `.env`。
- T-1260 修复脚本清理回归：编译器在 Windows 上按去 `.exe` 的主名产出
  `lightharness-windows-x64.ll` / `.o` / `_runtime.o`，原脚本按 `artifact_path + ".ll"`
  拼成 `.exe.ll` 导致 ~89 MB 中间文件残留；已在允许路径 `scripts/build_native_release.py`
  同时清理去扩展名主名，门禁构建会在清理前断言无 `.ll`/`.o` 残留。

## 3. 冒烟结果（实测原始输出摘要）

### 3.1 `--help`（退出码 0 ✅）

```
用法: lightharness [选项]
  --host <地址>          监听地址（默认 127.0.0.1；等同 HARNESS_BIND）
  --port <端口>          监听端口（1..65535；等同 HARNESS_WEB_PORT）
  --data-dir <目录>      数据目录（默认 <产物目录>/data）
  --sessions-dir <目录>  会话目录（默认 <产物目录>/sessions）
  --unsafe-allow-tools   D3 降级开关：显式放行写/命令工具
  --cli | --web          启动模式（缺省 web；--cli 走无头 CLI）
  -h, --help             打印本帮助并退出 0
兼容环境变量：HARNESS_BIND / HARNESS_WEB_PORT / HARNESS_PORT / HARNESS_DATA_DIR /
  HARNESS_SESSIONS_DIR / HARNESS_PROJECT_ROOT / HARNESS_ARTIFACT_DIR /
  HARNESS_UNSAFE_ALLOW_TOOLS / HARNESS_TOKEN / HARNESS_WEB_UI_DIR
```

### 3.2 `--cli` + `HARNESS_CMD=version`（退出码 0 ✅）

```
能力清单: {"version": "0.1.5-lh", "entry": "examples/运行Web服务器.light", "mode": "cli",
  "health_endpoint": "/api/health", "artifact_dir": "G:/t/lh_release_1260/win",
  "static_assets": {"webui": true, "profiles": true, "agents": true, ".env.example": true}}
0.1.5-lh
```

### 3.3 不依赖 Python DLL（✅）

新产物 `llvm-readobj.exe --coff-imports` 导入表只有 5 个系统 DLL：

```
CRYPT32.dll / KERNEL32.dll / Secur32.dll / SHELL32.dll / WS2_32.dll
```

无 `python3*.dll` / `python313.dll`；在仅保留系统环境变量的干净环境进程里 `--help` 也能跑。

### 3.4 Web E2E（✅ T-1253 修复后跑通，保留原始观测）

启动方式：将整个产物目录复制到独立运行目录，`cwd = 运行目录`，最小环境保留
`SystemRoot/SystemDrive/USERPROFILE/PATH/PATHEXT/COMSPEC/WINDIR` 与 **`OS=Windows_NT`**，
并设：

```
HARNESS_WEB_MOCK=1 HARNESS_WEB_NO_OPEN=1 HARNESS_WEB_LIFETIME=8
HARNESS_WEB_REPLY=NATIVE-MOCK-OK-1260 HARNESS_TOKEN=tok1260run
HARNESS_PORT_FILE=<运行目录>/port.txt HARNESS_HOME=<运行目录>
HARNESS_ARTIFACT_DIR=<运行目录> HARNESS_PROJECT_ROOT=<运行目录>
OPENAI_API_KEY=sk-SMOKE-SECRET-1260-DO-NOT-LEAK
```

每轮（共 3 轮，全部通过）原始断言结果：

- 进程约 11~12 s 写出 `port.txt`（启动慢来自 `获取脚本路径` 在 Windows 回落 POSIX `ps`
  的系统调用，见 5.4），`GET /api/health` → **200**，含
  `status=ok / version=0.1.5-lh / native_backend / loop_backend / tls_backend / pty_mode /
  stub_mode / real_llm_api / capabilities / 请求数`，响应不含 `sk-` 与 token；
- `GET /` → **200**，`<title>lightharness</title>`，16188 B；
- `POST /v1/chat/completions` `stream=true` → **200**，SSE `data:` 帧、[DONE]、
  固定回复 `NATIVE-MOCK-OK-1260`；
- 同一请求 `stream=false` → **200**，返回 `chat.completion` JSON 且含 `NATIVE-MOCK-OK-1260`；
- 二次 `/api/health` → **200**（请求计数增长）；
- `HARNESS_WEB_LIFETIME=8` 到期后 **自然退出 RC=0**（总耗时约 20~21 s）；
- stdout 无 `OPENAI_API_KEY` 泄漏；`sessions/_index.json` 与 `sessions/web_*.jsonl`
  已在产物目录创建，`data/` 目录存在（文件内容 0 B 的已知缺陷见 5.3）；
- 历史阻断 0xC0000028 / `NotImplementedError: 变量持有 dict 类型的值` 在 T-1253 修复后
  **未再出现**（T-1250 原始记录保留在下文第 4 节与历史归档）。

### 3.5 环境变量 `OS=Windows_NT` 的稳定性复测（T-1260 新增证据）

- 早期最小测试环境遗漏了 `OS` 变量（真实 Windows 桌面/服务默认始终存在）；缺失时多次观测到
  `port.txt` 已写出但 accept 循环不响应（TCP 可连、HTTP 超时）或连接重置，7 次左右仅少数通过；
- 补回 `OS=Windows_NT` 后：5 轮启动健康检查 **5/5 通过** + 3 轮完整流式/非流式 E2E
  **3/3 通过**（另 2 轮基础环境检查也通过，合计 10/10）；
- 门禁 `_clean_env()` 已显式保留 `OS`，避免最小环境人为制造假失败。

## 4. 历史记录：T-1250 原始阻断（已由 T-1253 修复）

T-1250 在 `2ec6c2fd` 上构建的旧产物（sha256 `e3a3f3a1...`）在打印能力清单后约 2.7 s 以
`0xC0000028`（3221225512）退出，未写出端口文件；最小复现（仓库外 160 字节探针）为：

```
PROBE_M1_BEFORE_REGISTRY
未捕获的异常: NotImplementedError: 变量持有 dict 类型的值，不能作为函数调用（需要函数/段）
调用栈:
    at 注册收口工具
    at 注册全部核心工具
    at 工具注册表.构造
    at 组装注册表
    at 主
    at local.构造
    at 互斥锁.构造
```

T-1253 修复 `当前目录` 名称遮蔽、原生腿 `生产挂载`/`_动态加载` 缺失与失效 try/jmp_buf
栈帧后，T-1260 在换机环境重新构建的产物已解除该阻断并跑通 3.4 的真实 E2E。
历史最小复现用于回归对照，不再作为当前阻断。

## 5. 已登记缺陷与限制（T-1260 仍存在，不伪报）

### 5.1 [已修复] 组装注册表 NotImplementedError / 0xC0000028

见第 4 节；T-1253 已修复，T-1260 实机复测未复现。

### 5.2 [缺陷] Windows 未设 `HARNESS_ARTIFACT_DIR` 时产物目录解析成 cwd 的父目录

- 复现：`cd <产物目录>; .\lightharness-windows-x64.exe --cli`（`HARNESS_CMD=version`，
  不设 `HARNESS_ARTIFACT_DIR` / `HARNESS_PROJECT_ROOT`），`能力清单` 里
  `artifact_dir = "G:/t/lh_release_1260"`（期望 `G:/t/lh_release_1260/win`）；
- 根因：`stdlib/系统接口.light 获取脚本路径()` 先读 `/proc/self/exe`（Windows 不存在），
  再执行 POSIX `ps -p ...` 系统调用失败并打印 `The system cannot find the path specified.`，
  最后回落 `绝对路径("")` = 当前目录；`总入口.解析产物目录` 再取一次 `目录名`，于是变成
  cwd 的父目录。源码腿因运行器注入 `HARNESS_PROJECT_ROOT` 而未暴露；
- 规避：Windows 启动 EXE 时显式设 `HARNESS_ARTIFACT_DIR=<产物目录>`（门禁 E2E 已这样设）；
- 治本建议：`获取脚本路径()` 在 Windows 走 `GetModuleFileNameW`（或 EXE 启动器注入
  `HARNESS_ARTIFACT_DIR`），并消除 POSIX `ps` 回落在 cmd 下的 ~11 s 启动延迟。该文件不在
  T-1260 允许修改路径内，保留为后续任务。

### 5.3 [缺陷] 会话消息内容未落盘（文件 0 字节）

- 观测：流式/非流式对话返回 200 且内容正确，`sessions/_index.json` 与
  `sessions/web_*.jsonl` 均已在产物目录创建，但 `_index.json` 内容为 `{"会话": []}`，
  `web_*.jsonl` 为 0 字节（T-1253 macOS 记录同样只登记了文件存在，未断言消息内容）；
- 根因初步定位：`src/会话存储.light::登记会话` 对 `己.索引["会话"].追加(元数据)` 后
  `保存索引` 仍写空列表，原生腿类字段/嵌套列表按值拷贝导致追加未回写；`追加消息唯一`
  取不到元数据抛错被捕获，故只留下空文件。该文件不在 T-1260 允许修改路径内；
- 影响：Web E2E 的 HTTP 对话链路通过，但会话持久化内容不完整；需另开原生值语义修复卡。

### 5.4 [缺陷] Windows 启动约 11 s 延迟与 stderr 噪声

`获取脚本路径()` 在 Windows 依次尝试 `/proc/self/exe` 与 POSIX `ps`，`cmd.exe` 扫描 PATH
耗时约 10 秒并输出 `The system cannot find the path specified.`；不影响功能，但使 Web
服务就绪变慢、门禁等待时间变长，随 5.2 一并修复。

### 5.5 [发布阻断] 未签名 / 无真实 LLM API 验收

- Authenticode：无代码签名证书 / signtool，产物未签名；不得伪报已签名；
- 真实 LLM API：本机无 `DEEPSEEK_API_KEY` / `HARNESS_API_KEY` / `OPENAI_API_KEY` /
  `ANTHROPIC_API_KEY` / `LIGHTHARNESS_API_KEY` / `.env`，Web E2E 仅为 `HARNESS_WEB_MOCK=1`
  轻量 mock 路由，真实 LLM API 验收仍 pending。

## 6. 门禁

```bash
python -m pytest -q tests/unit/test_native_platform_windows.py
```

`tests/unit/test_native_platform_windows.py`（仅 Windows x64 实机运行，其他平台整模块 skip）：

1. `test_build_manifest_and_artifact`：真跑 `--build --platform windows-x64`，校验 manifest、
   产物字节/sha256、静态资源、运行目录、`.env` 不打包、无 `.ll`/`.o` 中间文件残留；
2. `test_pe_imports_no_python_dll`：PE 导入表无 python DLL；
3. `test_exe_help_exit_zero`：`--help` 退出码 0 + 用法字段；
4. `test_exe_cli_version_smoke`：`--cli version` 退出码 0；
5. `test_exe_artifact_dir_without_env_windows_defect`：缺陷 5.2 复现（非 strict `xfail`）；
6. `test_exe_web_e2e_health_webui_mock_chat`：`HARNESS_WEB_MOCK=1` 原生 EXE Web E2E，
   验 `/api/health`、webui 首页 200、流式 `[DONE]` + 固定回复、非流式固定回复、自然退出
   RC=0、脱敏、`sessions/` 与 `data/` 落产物目录（T-1260 起为真实断言，不再 xfail）；
7. `test_windows_build_doc_records_evidence_and_blockers`：本文档要素校验。

注：仓库 `pytest.ini` 默认 `-n 4 --dist loadgroup`，该组合下 xdist 3.8 的分组实际不生效、
同一文件用例会被分到多个 worker；门禁因此把真编译产物放进共享缓存目录
（`<temp>/lh_win_t1250_cache`，按输入内容摘要分键）+ 文件锁，首个 worker 真编译、其余复用，
不会 4 份并发编译，也不会跳过真编译。

## 7. 收尾清单（T-1260 更新）

- [x] T-1253 修复后，原生 EXE 真实跑通 `/api/health`、webui 首页 200、mock 流式/非流式对话；
- [x] 门禁 `_clean_env()` 保留 `OS=Windows_NT`，消除缺失环境变量导致的假失败；
- [x] 构建脚本清理 Windows `.ll`/`.o` 中间文件（去 `.exe` 主名）；
- [ ] 缺陷 5.2/5.4 修复后，移除 `HARNESS_ARTIFACT_DIR` 规避，验证默认产物目录相对解析；
- [ ] 缺陷 5.3 修复后，断言 `sessions/web_*.jsonl` 包含 user/assistant 消息内容；
- [ ] 签名/公证、真实 LLM API 验收、四平台发布签核由后续发布任务补齐。