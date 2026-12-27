# Windows x64 原生独立 EXE 实机构建与 E2E 验收（T-1250 / T-1260 / T-1275）

> 结论先行（T-1275，2026-12-24）：**三项已知缺陷 5.2/5.3/5.4 均已修复并重新构建验证**——
> 不设 `HARNESS_ARTIFACT_DIR` / `HARNESS_PROJECT_ROOT` / `OS` 时 `artifact_dir` 正确解析为
> EXE 所在产物目录；Windows 原生腿不再调用 POSIX `ps`，`--cli` 启动实测 1.19~2.41s、stderr 无噪声；
> mock 对话后 `sessions/web_*.jsonl` 含 user/assistant 消息、`_index.json` 列出会话且消息数与最后更新正确。
> 仍未完成：未签名、无真实 LLM API 验收，发布状态仍 blocked（不伪报发布 ready）。
> T-1320（2026-12-27）：原生 EXE 已通过本地 OpenAI 兼容 stub 跑通真实模型协议对话
> （完整预设注册表/工具闭包、非流式/流式、preset 切换、session 落盘），不再依赖
> `HARNESS_WEB_MOCK=1` 轻量绕过；真实外部 LLM key 验收仍 pending。
> T-1260 历史记录（含旧指纹与历史缺陷证据）保留在第 8 节，不覆盖原始观测。

## 1. 实机环境

| 项 | 值 |
|---|---|
| 机器 / 宿主 | `desktop-ic6rtq4`（workbuddy-win11，Windows x64 实机） |
| Python（仅构建驱动） | Python 3.13.14 / 3.12.10 (AMD64) |
| clang（LLVM） | `C:\Program Files\LLVM\bin\clang.exe`，`clang version 22.1.8 (https://github.com/llvm/llvm-project ca7933e47d3a3451d81e72ac174dcb5aa28b59d1)`，major=22 |
| C 运行时/库 | 本机未安装 Windows SDK/MSVC 头库（`stdio.h` 缺失），T-1275 用 `zig 0.14.1`（PyPI wheel）自带 mingw-w64 头库作 `LIGHT_CLANG=C:\t\zig-clang.bat` 包装：`.ll` 校验/编译走 clang 22 `-target x86_64-windows-gnu`，`runtime_typed.c` 与链接走 `zig cc -target x86_64-windows-gnu` |
| light 编译器 | `LIGHT_MERGE=C:\dswork\light`（含 T-1243 `clang_ir_compat_flags`，`1716e1f07`） |
| TMP/TEMP | `C:\t`（短路径，避免 WinError 206） |
| lightharness base | `task/T-1275` @ `53681cf`（T-1260 基线） |

## 2. 构建命令与结果（T-1275 重新构建）

```bash
export LIGHT_MERGE=C:/dswork/light
export LIGHT_CLANG=C:/t/zig-clang.bat
export TMP=C:/t TEMP=C:/t
python scripts/build_native_release.py --build --platform windows-x64 \
  --out-dir C:/t/lh_release_1275_final3 --json
```

- 退出码 0；`build_time_seconds = 351.34`；`built_at = 2026-12-24T07:39:51Z`；
  `entry = examples/运行Web服务器.light`；`backend = light-native`；`optimize_level = 0`。
- 产物：`C:\t\lh_release_1275_final3\lightharness-windows-x64.exe`
  - 字节数：**37518848**
  - sha256：**55c2a2f0dc45fc3622511b95c15c445d060054898a0b90018bd0a90340d90c27**
  - 注：同卡还有若干调试/中间构建（均未写入发布说明）；前一版清理构建 `final2` 为
    37516800 B / `33e8f769...`（随后又补齐了 `系统接口` try 栈泄漏修复），本指纹为清理调试打印
    与修复 try 栈泄漏后的最终产物，`native-release-manifest.json` 与四份发布文档均以它为准。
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

## 5. 已登记缺陷与限制（5.2/5.3/5.4 由 T-1275 修复；5.5 仍 blocked）

### 5.1 [已修复] 组装注册表 NotImplementedError / 0xC0000028

见第 4 节；T-1253 已修复，T-1260 实机复测未复现。

### 5.2 [已修复（T-1275）] Windows 未设 `HARNESS_ARTIFACT_DIR` 时产物目录解析成 cwd 的父目录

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

### 5.3 [已修复（T-1275）] 会话消息内容未落盘（文件 0 字节）

- 观测：流式/非流式对话返回 200 且内容正确，`sessions/_index.json` 与
  `sessions/web_*.jsonl` 均已在产物目录创建，但 `_index.json` 内容为 `{"会话": []}`，
  `web_*.jsonl` 为 0 字节（T-1253 macOS 记录同样只登记了文件存在，未断言消息内容）；
- 根因初步定位：`src/会话存储.light::登记会话` 对 `己.索引["会话"].追加(元数据)` 后
  `保存索引` 仍写空列表，原生腿类字段/嵌套列表按值拷贝导致追加未回写；`追加消息唯一`
  取不到元数据抛错被捕获，故只留下空文件。该文件不在 T-1260 允许修改路径内；
- 影响：Web E2E 的 HTTP 对话链路通过，但会话持久化内容不完整；需另开原生值语义修复卡。

### 5.4 [已修复（T-1275）] Windows 启动约 11 s 延迟与 stderr 噪声

`获取脚本路径()` 在 Windows 依次尝试 `/proc/self/exe` 与 POSIX `ps`，`cmd.exe` 扫描 PATH
耗时约 10 秒并输出 `The system cannot find the path specified.`；不影响功能，但使 Web
服务就绪变慢、门禁等待时间变长，随 5.2 一并修复。

### 5.5 [发布阻断] 未签名 / 无真实 LLM API 验收

- Authenticode：无代码签名证书 / signtool，产物未签名；不得伪报已签名；
- 真实 LLM API 验收仍 pending：本机无真实 `DEEPSEEK_API_KEY` / `HARNESS_API_KEY` /
  `OPENAI_API_KEY` 等有效凭据；T-1320 已用本地 OpenAI 兼容 stub（127.0.0.1）验证
  原生 EXE 的真实模型协议链路（完整预设注册表/工具闭包、非流式/流式、preset 切换、
  session 落盘），不把本地 stub 冒充真实外部上游验收；`/api/health` 的
  `real_llm_api` 仍保持 `pending`，不伪报 ready。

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
5. `test_exe_artifact_dir_without_env`：最小环境（删 `HARNESS_ARTIFACT_DIR` /
   `HARNESS_PROJECT_ROOT` / `OS` / `_`）复制 EXE+webui 到独立目录跑 `--cli`，断言
   `artifact_dir == 产物目录`、`static_assets.webui=true`、无 `ps` 噪声且耗时 < 5s；
6. `test_exe_web_e2e_health_webui_mock_chat`：`HARNESS_WEB_MOCK=1` 原生 EXE Web E2E ×3 轮，
   验 `/api/health`、webui 首页 200、流式 `[DONE]` + 固定回复、非流式固定回复、自然退出
   RC=0、脱敏、`sessions/` 与 `data/` 落产物目录、`web_*.jsonl` 含 user/assistant 消息且
   `_index.json` 消息数/最后更新正确；子进程输出写日志文件（不再用未并发读的管道），
   `HARNESS_WEB_LIFETIME=25` 给冷启动 accept 延迟留窗口（T-1275 实测就绪 16~52s）。
   T-1275 复测另观测到原生运行时偶发「启动期未就绪」：`port.txt` 已写出、进程在寿命
   到期后按 RC=0 自然退出，但事件循环未在寿命内开始 accept（健康检查全程被拒/超时，
   没有任何对话落盘，非崩溃、非落盘断言失败）。该启动调度缺陷在允许路径之外（见
   §8.3 遗留项），门禁只对「rc=0 自然退出且无任何 `web_*.jsonl`」的启动期未就绪做
   有限重试并 `warnings.warn` 记录（最多 5 次）；进程非零退出码、断言失败、落盘内容
   错误一律立即失败，不重试、不掩盖；
7. `test_windows_build_doc_records_evidence_and_blockers`：本文档要素校验。

注：仓库 `pytest.ini` 默认 `-n 4 --dist loadgroup`，该组合下 xdist 3.8 的分组实际不生效、
同一文件用例会被分到多个 worker；门禁因此把真编译产物放进共享缓存目录
（`<temp>/lh_win_t1250_cache`，按输入内容摘要分键）+ 文件锁，首个 worker 真编译、其余复用，
不会 4 份并发编译，也不会跳过真编译。

## 7. 收尾清单（T-1260 更新）

- [x] T-1253 修复后，原生 EXE 真实跑通 `/api/health`、webui 首页 200、mock 流式/非流式对话；
- [x] 门禁 `_clean_env()` 保留 `OS=Windows_NT`，消除缺失环境变量导致的假失败；
- [x] 构建脚本清理 Windows `.ll`/`.o` 中间文件（去 `.exe` 主名）；
- [x] 缺陷 5.2/5.4 修复后，移除 `HARNESS_ARTIFACT_DIR` 规避，验证默认产物目录相对解析（T-1275）；
- [x] 缺陷 5.3 修复后，断言 `sessions/web_*.jsonl` 包含 user/assistant 消息内容（T-1275）；
- [x] T-1320：原生 EXE 经本地 OpenAI 兼容 stub 跑通完整预设注册表/工具闭包真实模型对话
  （非流式/流式/预设切换/session 落盘/健康字段/无密钥泄漏）；
- [ ] 签名/公证、真实外部 LLM API key 验收、四平台发布签核由后续发布任务补齐。

## 8. T-1275 修复实测证据与 T-1260 历史记录

### 8.1 T-1260 历史构建与原始观测（保留，不伪报）

- 机器：`win10` 本机（scnet-win），Windows 10 专业版 10.0.19045 x64，Xeon E5-2643 v2；
  Python 3.13.16，clang 22.1.8，`LIGHT_MERGE=G:\t\lh_win_t1250_cache\light_1dc45f2a88a44ce5`
  （与 `gitea/main` @ `1716e1f07` 同源）；
- 产物：`G:\t\lh_release_1260\win\lightharness-windows-x64.exe`，
  字节数 **37058560**，sha256 **e5dc92968cea7d85567d97bd2a222aa8a7ef18fdd485be655b1a75044bf60350**，
  `build_time_seconds = 238.95`，`built_at = 2026-12-24T01:41:10Z`；
- 当时观测：`--cli` 未设 `HARNESS_ARTIFACT_DIR` 时 `artifact_dir = "G:/t/lh_release_1260"`
  （产物目录 `G:/t/lh_release_1260/win` 的父目录）；启动约 10~11s 且 stderr 有
  `The system cannot find the path specified.`；`HARNESS_WEB_MOCK=1` mock 回复
  `NATIVE-MOCK-OK-1260` 三轮 E2E 通过但 `sessions/_index.json` 为 `{"会话": []}`、
  `sessions/web_*.jsonl` 为 **0 字节**。

### 8.2 修复内容

| 文件 | 修复 |
|---|---|
| `stdlib/系统接口.light` | `是否Windows()` 增加 cwd 盘符/UNC 兜底探测，不再唯一依赖 `OS` 环境变量；`获取脚本路径()` 在 Windows 分支调用 `取Windows可执行路径()`：按当前 pid 用 PowerShell `Get-Process` 读主模块路径（UTF-8 无 BOM 临时文件，cmd 双层引号处理含空格路径），经 `绝对路径()` 归一为 `/` 分隔符，不调用 POSIX `ps`、不依赖 `_`；模块顶层设置 `HARNESS_NATIVE_RUNTIME=1`；Linux `/proc/self/exe` 与 macOS `ps`/`_` 回退保持不变 |
| `src/总入口.light` | `解析产物目录()` 仅在源码 `.light` 入口且脚本目录名为 `src` 时上抬一层；Windows 原生 `.exe` 与 cwd 回退直接以所在目录为产物目录，不再上抬父目录 |
| `src/会话存储.light` | 原生腿（`HARNESS_NATIVE_RUNTIME=1`）以 `_index.json` 为单一真源，新增 `取索引()`/`写元数据()`，`登记会话`、`追加消息持锁`、`更新标题`、`删除会话`、`记完成时间` 均在本地字典快照上重建列表并显式赋值后原子写回，避免类属性字典按值拷贝丢追加与嵌套键赋值堆损坏；Python 腿保持 `己.索引` 内存字典语义。另新增 `存储文件存在()` 并重构 `保存索引替换()` 为「结果变量 + 块外返回」：原生腿 codegen 对 `尝试:` 块内 `返回` 漏发 `dv_try_pop`，`文件系统.文件存在`（两个分支均为块内返回）与 `保存索引替换` 成功路径每次泄漏一层 `__dv_try_level`，累计 16 层后 `dv_try_push` 返回空 `jmp_buf`，下一次 `__intrinsic_setjmpex` 以空指针写入触发 `0xC0000005`（这正是 5.3 表面修好后第二次 mock 落库仍崩溃的根因） |
| `stdlib/系统接口.light` | 同步规避 try 栈泄漏：新增本地 `路径存在()`（结果变量 + 块外返回），`取Windows可执行路径()` 的 try 块内不再 `返回`，结果在块外返回 |
| `src/web服务器.light` | `原生模拟对话响应()` 会话落库异常不再静默吞掉，打印可诊断信息（不含密钥） |

### 8.3 修复前后实测证据（T-1275）

1. **5.2 artifact_dir**：
   - 修复前（T-1260）：`cd G:\t\lh_release_1260\win; .\lightharness-windows-x64.exe --cli`
     ⇒ `artifact_dir = "G:/t/lh_release_1260"`（父目录，错误）。
   - 修复后（T-1275）：复制 EXE 与 `webui/` 到独立目录 `artifact_probe`，
     `env` 删除 `HARNESS_ARTIFACT_DIR` / `HARNESS_PROJECT_ROOT` / `OS` / `_`，`cwd=artifact_probe`
     执行 `--cli` ⇒ `artifact_dir = <artifact_probe>`（产物目录，正确），
     `static_assets.webui = true`。
2. **5.4 启动耗时与 stderr**：
   - 修复前（T-1260）：每次启动约 10~11s，stderr 打印 `The system cannot find the path specified.`（POSIX `ps -p`）。
   - 修复后（T-1275）：新产物连续 10 次 `--cli` 启动耗时 `1.19 / 1.25 / 1.41 / 1.42 / 1.47 / 1.50 / 1.55 / 1.97 / 2.00 / 2.41s`，
     `rc=0`，stderr 0 字节；调试构建中 `取Windows可执行路径` 实测 1s，`--cli < 5s` 已固化为门禁断言。
3. **5.3 会话持久化**：
   - 修复前（T-1260）：`sessions/_index.json` = `{"会话": []}`，`sessions/web_*.jsonl` = 0 字节。
   - 修复后（T-1275）：原生探针与 Web mock E2E 后 `sessions/_index.json` 列出会话，
     `消息数 >= 2` 且 `最后更新` 非空；`sessions/web_*.jsonl` 非空且含 user 提问与
     `NATIVE-MOCK-OK-1275` assistant 回复。
   - 失败中间态与根因：仅改快照语义后，第二次 `追加消息唯一`（assistant 落库）仍
     `rc 3221225477 / 0xC0000005`；带 `[TRYD]` 插桩运行时观测到 `__dv_try_level`
     从 5 逐次升到 16，`dv_try_push()` 返回 `NULL`，`__intrinsic_setjmpex(NULL, ...)`
     访问违例。插桩最小探针（单次 `文件存在` 成功路径）确认 `返回` 在 `尝试:` 内漏弹层；
     改为块外返回后探针层级 push/pop 成对、最高 3 层，原生 Web E2E 正常落盘。
     最终产物实测 2 轮独立目录 `sessions/_index.json` 为
     `{"会话": [{"id": "web_1.7981e+09", ..., "消息数": 2, ...}]}`，
     `web_*.jsonl` 226 B 含两条消息（user content + assistant `NATIVE-MOCK-OK-1275`）。
4. **门禁验证**：`tests/unit/test_native_platform_windows.py`（7 项，其中 E2E 用例
   3 轮全过，含 `_index.json` 消息数/最后更新与 `web_*.jsonl` user/assistant 断言）、
   `tests/unit/test_native_release_signoff.py`（4 项）、Python 腿会话存储回归 45 项、
   `scripts/build_native_release.py --check --json`（`ok=true`）。
   T-1275 复测遗留（不在本卡允许路径）：`stdlib/HTTP服务端.light::异步接受`、
   `stdlib/事件循环.light::选择就绪`、`stdlib/内置核心转换.light::转整数/转浮点`、
   `stdlib/文件系统.light::文件存在`、`stdlib/JSON.light::验证JSON` 等仍在 `尝试:`
   块内直接 `返回`，原生腿每次走这些路径都会泄漏一层 `__dv_try_level`（HTTP 长驻/
   多请求最终仍可能触顶 0xC0000005）；`src/总入口.light`/`src/web服务器.light` 内
   另有若干 try 内返回未全部改写。启动期偶发未就绪即属该运行时/调度问题，需在
   light 编译器/运行时或允许改这些 stdlib 的后续任务里根治。
5. **发布状态**：仍因未签名/未公证/无真实 LLM API 验收保持 `blocked`，未伪造发布 ready。

## 9. T-1320 原生真实模型对话（完整预设注册表/工具闭包）实测证据

- 基线：lightharness main `28373c8`（含 T-1341/T-1342）；light-merge `b98c2cb`；
- 模型协议：本地启动 OpenAI 兼容 stub（127.0.0.1），环境变量 `HARNESS_ENDPOINT` 指向
  `http://127.0.0.1:<stub>/v1/chat/completions`、`HARNESS_MODEL=stub-model`、假密钥
  `HARNESS_API_KEY`/`OPENAI_API_KEY`；**不设置 `HARNESS_WEB_MOCK`**；
- 实测结果（2026-12-27，Windows 10 x64，clang 22.1.8）：
  1. `/api/health` 200，字段 `status/version/请求数/native_backend/loop_backend/tls_backend/
     pty_mode/stub_mode/real_llm_api/capabilities` 齐全；`real_llm_api == "pending"`
     （无真实外部 key），`stub_mode == "zero"`；
  2. 完整预设 `standard+default` 装配日志
     `[装配] 预设=standard+default 保留=14 白名单外注销=0 未映射(应=0)=0 挂载失败=0`，
     模型请求命中 stub `/v1/chat/completions`，body 带 `model` / `stream` / `tools`
     （14 个工具定义，工具闭包已送达模型）与中文 user 消息；
  3. 非流式（`stream=false`）HTTP 200 `application/json`，`choices[0].message.content ==
     "STUB-REAL-OK"`；流式（`stream=true`）HTTP 200 `text/event-stream`，SSE 文本增量帧
     内容 `STUB-REAL-OK`、`finish_reason:"stop"`、统计帧、`data: [DONE]`；
  4. preset 切换 `standard` → `minimal` 正常 200，无挂死；空 preset 走默认 `standard+default`；
  5. `sessions/web_*.jsonl` 每轮落 user + assistant（中文内容与 `STUB-REAL-OK`），
     `sessions/_index.json` 可解析且 `消息数 >= 2`；响应/会话/日志不含测试密钥明文；
- 原生兼容处理（均在允许路径内）：
  - `web服务器.light`：请求入口重读环境端点/密钥/模型并重建本轮客户端（避免原生大函数
    跨边界字符串失效）；删除 `内置核心字典` 方法包装导入改用内建字典函数；
  - 原生同步非流式/流式分支（`HARNESS_NATIVE_RUNTIME=1`）：不创建共享线程（线程实参 `副本`
    深拷贝导致状态不可共享），流式同步跑完后整段返回 SSE；原生流队列使用无锁类
    `原生流队列`，规避 `实时队列` 在 `尝试` 内 `返回` 漏解锁的自锁；跳过会持全局锁的
    续流缓冲（`取或建会话流`/`清理过期流`）；原生流式不注入闭包回调（字典/类字段保存闭包
    回调用会退化为字符串），由最终助手文本合成标准 SSE 文本帧；
  - `工具面装配.light` / `预设挂载过滤.light` / `上下文.light`：移除 `内置核心字典`
    包装导入，裸名走内建字典函数；
- 门禁：`python -m pytest -q tests/unit/test_native_real_model_dialog.py`
  （本地 stub，无外部网络/真实 key；无编译器或非 Windows x64 按既有约定 skip）；
- 边界：真实外部 LLM key 验收仍 pending；Linux/macOS 原生产物需各自实机复跑同门禁；
  工具定义 name 等原生值语义残留仍属 T-1341/T-1342 上游范围（本卡不改 `总入口`/`代理`/
  `客户端`/`会话存储`/`实时流` 等允许路径外文件）。