# Windows x64 原生独立 EXE 实机构建与 E2E 验收（T-1250）

> 结论先行：**构建成功**（真实产出 `lightharness-windows-x64.exe`，无 Python DLL 依赖，
> `--help` / `--cli version` 冒烟通过）；**Web E2E 被原生运行时缺陷阻断，未通过、不伪报**。
> `/api/health`、webui 首页、mock 流式对话三项在缺陷修复前未能在原生 EXE 上完成验收，
> 最小复现与缺陷登记见 §5、§6。门禁 `tests/unit/test_native_platform_windows.py`
> 对阻断项以 `pytest.xfail` 如实标记，缺陷修复后自动转为全链路断言。

## 1. 实机环境

| 项 | 值 |
|---|---|
| 机器 / 宿主 | win10 本机（scnet-win） |
| 操作系统 | Microsoft Windows 10 专业版 10.0.19045 x64（64 位） |
| CPU | Intel(R) Xeon(R) CPU E5-2643 v2 @ 3.50GHz |
| Python（仅构建驱动） | Python 3.13.16 (MSC v.1944 64 bit AMD64) |
| clang（LLVM） | `C:\Program Files\LLVM\bin\clang.exe`，`clang version 22.1.8 (https://github.com/llvm/llvm-project ca7933e47d3a3451d81e72ac174dcb5aa28b59d1)`，major=22 |
| light 编译器 | 需要含 T-1243 `clang_ir_compat_flags`；本次用 `gitea/main` @ `1716e1f07`（T-1243），浅克隆到 `G:\t\light_t1250` 作为 `LIGHT_MERGE`（工作仓 `G:\dswork\duan-light-merge\light-merge` 本地 main 停在 `8a9d9e471`，不含 T-1243，直接指向它会报“缺少 T-1243 clang_ir_compat_flags”；门禁会自动从本机 light 仓 `gitea/main` 用 `git archive` 解到临时目录作为编译器源） |
| lightharness base | `myrepo/main` @ `2ec6c2fd`（含 T-1244/T-1245/T-1246/T-1247/T-1248） |

## 2. 构建命令与结果

```powershell
$env:LIGHT_MERGE = "G:\t\light_t1250"
$env:TMP = "G:\t"; $env:TEMP = "G:\t"
python scripts/build_native_release.py --build --platform windows-x64 `
  --out-dir G:\t\lh_release_win --json
```

- 退出码 0；`build_time_seconds = 354.84`；`built_at = 2026-12-23T13:40:52Z`；
  `entry = examples/运行Web服务器.light`；`backend = light-native`；`optimize_level = 0`。
- 产物：`G:\t\lh_release_win\lightharness-windows-x64.exe`
  - 字节数：**36946432**
  - sha256：**e3a3f3a17c6a3f126d69bf3e98a2c369bed945156437bd49da0bd1c6ec963d8a**
- 发布清单：`G:\t\lh_release_win\native-release-manifest.json`（schema `lightharness-native-release/1`，
  `artifact` 的 bytes/sha256 与实测一致）。
- 静态资源：`webui`（11 文件 / 610529 B）、`profiles`（3 / 225 B）、`agents`（2 / 1022 B）、
  `.env.example`（634 B，sha256 `523a756f...`）、`docs/原生编译_门面适配规范.md`（38469 B）；
  `sessions/`、`data/` 预建；`secrets_bundled = false`，产物目录无 `.env`。
- 备注（次要）：编译器在产物目录留下 `lightharness-windows-x64.ll`（约 89 MB）、`.o`、
  `_runtime.o` 中间文件，未清理（脚本清理前缀按 `artifact_path + ".ll"` 拼成了 `.exe.ll`，对不上实际文件名）。
  不影响可执行文件与 manifest，建议在 T-1248 脚本侧顺手修。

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
  "health_endpoint": "/api/health", "artifact_dir": "G:/t/lh_release_win",
  "static_assets": {"webui": true, "profiles": true, "agents": true, ".env.example": true}}
0.1.5-lh
```

### 3.3 不依赖 Python DLL（✅）

`llvm-readobj --coff-imports lightharness-windows-x64.exe` 导入表只有 5 个系统 DLL：

```
WS2_32.dll / Secur32.dll / CRYPT32.dll / SHELL32.dll / KERNEL32.dll
```

无 `python3*.dll` / `python313.dll`；在仅保留系统环境变量的干净环境进程里 `--help` 也能跑。

### 3.4 Web E2E（❌ 被阻断，未通过）

启动（`HARNESS_ARTIFACT_DIR=<产物目录>`、`HARNESS_WEB_NO_OPEN=1`、`HARNESS_WEB_MOCK=1`、
`HARNESS_TOKEN=tok`、`HARNESS_HOME=<临时目录>`、`--host 127.0.0.1`）：

- stdout 打印 `能力清单: {...}` 后约 **2.7 秒**进程退出，退出码 **0xC0000028（3221225512）**；
  未写出 `HARNESS_PORT_FILE`，因此 `/api/health`、webui 静态首页 200、mock 大模型流式对话
  三项均**未能在原生 EXE 上跑通**（同参数源码腿 `python 运行.py examples/运行Web服务器.light`
  约 39 秒正常起服务并写出端口，说明是原生腿专属缺陷，不是环境/配置问题）。
- `--cli` + `HARNESS_CMD=run`（带 mock 端点）同样在 `能力清单` 后约 2.1 秒以 0xC0000028 退出。

## 4. 最小复现（原生运行时缺陷）

源码 160 字节（`G:\t\probe_t1250.light`，位于仓库外，仅用于登记）：

```light
从 总入口 导入 组装注册表

段落 主():
  打印 "PROBE_M1_BEFORE_REGISTRY"
  设 注册表 为 组装注册表()
  打印 "PROBE_M2_AFTER_REGISTRY"
```

用与构建完全相同的原生腿搜索路径编译并运行：

```python
import os, sys
WORK = r"G:\dswork\duan-light-merge\.worktrees\scnet-win\T-1250"
os.environ["LIGHT_MERGE"] = r"G:\t\light_t1250"
sys.path.insert(0, WORK)
from native_stubs import dual_track as dt
paths = dt.native_leg_paths(repo=WORK, include_gate0=False)
dt.compile_native_light(r"G:\t\probe_t1250.light", r"G:\t\probe_t1250.exe",
                        search_paths=paths, optimize_level=0)
```

实测（编译 217.4 s，产物 27563008 B；直接运行 `.light` 源腿同段代码正常）：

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

退出码 1。缩小范围对照：只导入 `工具` + `核心工具` 并调用
`新建 工具注册表()` → `注册全部核心工具(表)` 的 228 字节探针编译 133.2 s、运行 0.38 s
正常输出 `PROBE_P1/P2/P3` 退出 0 —— 说明缺陷在**更大导入闭包（总入口）合并后**才触发
（疑为多模块合并时符号/变量名与 `注册收口工具` 内调用名冲突），不是 `核心工具` 单模块问题。
触发点：`src/核心工具.light:245 注册收口工具`（调用 `注册编辑文件/作业/技能/网页/待办/目标` 等工具定义构造器之一时）。

## 5. 已登记缺陷

### 5.1 [阻断] Windows 原生 EXE 组装注册表抛 NotImplementedError 并以 0xC0000028 退出

- 影响：原生 EXE 的 `--web` 与 `--cli` + `HARNESS_CMD=run` **均不可用**；`--help` / `version` /
  `help` / `dump-config`（不触发 `组装注册表`）可用。
- 定位：见 §4 最小复现；疑点指向原生腿多模块合并闭包后的调用分派 / 符号冲突（`总入口` 闭包含 `核心工具` 时触发，
  单独 `核心工具` 不触发）。
- 归属：不属于 T-1250 paths（本卡只允许 `tests/unit/test_native_platform_windows.py` 与
  `docs/native_build_windows.md`），需另开 light 编译器 / 原生腿任务修复；修复后重跑本卡门禁，
  E2E 三条断言自动生效。

### 5.2 [缺陷] Windows 未设 `HARNESS_ARTIFACT_DIR` 时产物目录解析成 cwd 的父目录

- 复现：`cd <产物目录>; .\lightharness-windows-x64.exe --cli`（`HARNESS_CMD=version`，
  不设 `HARNESS_ARTIFACT_DIR` / `HARNESS_PROJECT_ROOT`），`能力清单` 里
  `artifact_dir = "G:/t"`（期望 `G:/t/lh_release_win`）。
- 根因：`stdlib/系统接口.light 获取脚本路径()` 先读 `/proc/self/exe`（Windows 不存在），
  再读环境变量 `_`（Windows/非 POSIX shell 为空），最后回落 `绝对路径("")` = 当前目录；
  `总入口.解析产物目录` 再取一次 `目录名`，于是变成 cwd 的父目录。源码腿因运行器注入
  `HARNESS_PROJECT_ROOT` 而未暴露。
- 规避：Windows 启动 EXE 时显式设 `HARNESS_ARTIFACT_DIR=<产物目录>`（门禁 E2E 已这样设）。
- 治本建议：`获取脚本路径()` 在 Windows 走 `GetModuleFileNameW`（或 EXE 启动器注入
  `HARNESS_ARTIFACT_DIR`），并在 `解析产物目录` 对可执行路径直接取目录名、不再二次上推。

## 6. 门禁

```bash
python -m pytest -q tests/unit/test_native_platform_windows.py
```

`tests/unit/test_native_platform_windows.py`（仅 Windows x64 实机运行，其他平台整模块 skip）：

1. `test_build_manifest_and_artifact`：真跑 `--build --platform windows-x64`，校验 manifest、
   产物字节/sha256、静态资源、运行目录、`.env` 不打包；
2. `test_pe_imports_no_python_dll`：PE 导入表无 python DLL；
3. `test_exe_help_exit_zero`：`--help` 退出码 0 + 用法字段；
4. `test_exe_cli_version_smoke`：`--cli version` 退出码 0；
5. `test_exe_artifact_dir_without_env_windows_defect`：缺陷 5.2 复现（修复前 `xfail`，非 strict）；
6. `test_exe_web_e2e_health_webui_mock_chat`：起 mock 大模型 + 原生 EXE Web 服务，验
   `/api/health`、webui 首页 200、`POST /v1/chat/completions` `stream=true` 的 SSE `[DONE]` 与
   `mock-chat` 回复 —— 当前因缺陷 5.1 以 `xfail` 如实标记（附 0xC0000028 证据），修复后自动转为正常断言；
7. `test_windows_build_doc_records_evidence_and_blockers`：本文档要素校验。

注：仓库 `pytest.ini` 默认 `-n 4 --dist loadgroup`，该组合下 xdist 3.8 的分组实际不生效、
同一文件用例会被分到多个 worker；门禁因此把真编译产物放进共享缓存目录
（`<temp>/lh_win_t1250_cache`，按输入内容摘要分键）+ 文件锁，首个 worker 真编译、其余复用，
不会 4 份并发编译，也不会跳过真编译。

## 7. 待修复后的收尾清单（尚未完成，不伪报）

- [ ] 缺陷 5.1 修复后，原生 EXE 真实跑通 `/api/health`（字段同 Linux 卡、脱敏）、webui 首页 200、
      mock 大模型流式对话；
- [ ] 缺陷 5.2 修复后，移除 `HARNESS_ARTIFACT_DIR` 规避，验证默认产物目录相对解析；
- [ ] 用同一门禁复测并更新本节与卡面 summary 的原始输出；
- [ ] （后续卡）签名/公证、真实 LLM API 验收、四平台签核归 T-1252。