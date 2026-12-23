# macOS 原生独立产物构建与验收记录（T-1251）

本文件记录 lightharness 原生独立产物在 macOS 上的真实构建与冒烟证据（x64 与 arm64），
对应任务 T-1251，构建管线来自 T-1248 的 `scripts/build_native_release.py --build`。
仓库不提交二进制，本文件只保留可复现的命令、产物指纹与原始输出。

> 边界声明：本记录未执行 codesign / notarytool / stapler（产物未签名、未公证），
> 不伪造签名或公证结果；不把 x64 产物冒充 arm64 产物（两架构分别构建并用 `file` 核对）。
> Web 冒烟未通过的部分按实际失败登记，不伪报通过结果。

## 1. 构建环境与工具链

| 项 | 值 |
| --- | --- |
| 构建机 | `laiweilideMacBook-Air.local`，macOS 12.7.6（Build `21H1320`） |
| 内核 | `Darwin 21.6.0`（`Darwin Kernel Version 21.6.0 ... RELEASE_X86_64 x86_64`） |
| Python | `/Users/skywalk/py312/bin/python3` |
| `LIGHT_MERGE` | `/tmp/light_latest`（commit `1716e1f0`，含 T-1242/T-1243；其中 `D stdlib/并发.light` 与本任务无关，未改动、未纳入构建） |
| x64 clang | `/usr/bin/clang`，`Apple clang version 14.0.0 (clang-1400.0.29.202)` |
| arm64 clang | `/usr/local/opt/llvm-wasm/bin/clang`，`clang version 15.0.7`（经包装脚本指定 `-arch arm64`、macOS SDK、`-O0` 与 `-mllvm -opaque-pointers`） |
| SDK | `/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk`（`xcrun --show-sdk-path`） |

arm64 构建时，`build_native_release.py` 的 `darwin-arm64` 包装附加 `-arch arm64` 与 `-O1`，
但 Apple clang 14.0.0 编译 87 MB 的 arm64 IR 时仍触发前端崩溃
`clang: error: unable to execute command: Illegal instruction: 4`；因此本机改用已有的
LLVM 15.0.7 交叉目标编译（只加包装脚本，未改仓库源码）。包装脚本内容（最终产出所用）：

```sh
#!/bin/sh
if [ "$1" = "--version" ] || [ "$1" = "-v" ]; then
  exec /usr/local/opt/llvm-wasm/bin/clang "$@"
fi
SDK=$(/usr/bin/xcrun --show-sdk-path)
is_ir=0
for arg in "$@"; do
  case "$arg" in ir|*.ll) is_ir=1;; esac
done
if [ "$is_ir" = "1" ]; then
  exec /usr/local/opt/llvm-wasm/bin/clang -isysroot "$SDK" "$@" -O0 -mllvm -opaque-pointers
fi
exec /usr/local/opt/llvm-wasm/bin/clang -isysroot "$SDK" "$@"
```

说明：LLVM 15 编译 light 生成的 `ptr` 风格 IR 需要 `-mllvm -opaque-pointers`；
`-isysroot` 用于解决 LLVM 15 裸二进制找不到 `-lSystem` 的问题。脚本末尾的 `-O0`
覆盖了构建脚本 arm64 包装追加的 `-O1`（LLVM 15 `-O0` 实测 359.67s 产出可执行文件）。

## 2. 构建命令

### 2.1 darwin-x64（T-1248 真实构建，T-1251 复用同一产物做冒烟）

```bash
cd <lightharness checkout>
LIGHT_MERGE=/tmp/light_latest LIGHT_CLANG=/usr/bin/clang PATH=/Users/skywalk/py312/bin:$PATH \
  python3 scripts/build_native_release.py --build --platform darwin-x64 \
  --out-dir /tmp/lh_release_1248/darwin-x64 --json
```

实际退出码 `0`，耗时 `471.33s`；产物目录含 `lightharness-darwin-x64`、
`native-release-manifest.json`、`webui/`、`profiles/`、`agents/`、`.env.example`、
`docs/原生编译_门面适配规范.md`、`sessions/`、`data/`，`.env` 与密钥文件未打包。
T-1251 期间将该产物复制到 `/tmp/lh_release_1251/darwin-x64` 作为原始副本，
并可重复得到同一 sha256。manifest 关键字段：`platform=darwin-x64`、
`entry=examples/运行Web服务器.light`、`backend=light-native`、
`secrets_bundled=false`，`artifact.bytes=35906288`。

### 2.2 darwin-arm64

```bash
cd <lightharness checkout>
LIGHT_MERGE=/tmp/light_latest LIGHT_CLANG=/tmp/clang15_o0_arm64_1251.sh \
  PATH=/Users/skywalk/py312/bin:$PATH \
  python3 scripts/build_native_release.py --build --platform darwin-arm64 \
  --out-dir /tmp/lh_release_1251/darwin-arm64-o0 --json
```

实际结果：退出码 `0`，耗时 `359.67s`；产物
`/tmp/lh_release_1251/darwin-arm64-o0/lightharness-darwin-arm64`，
manifest 为同目录 `native-release-manifest.json`（`platform=darwin-arm64`、
`arch=arm64`、`secrets_bundled=false`、`entry=examples/运行Web服务器.light`、
`clang_version=clang version 15.0.7`、`optimize_level=0`）。

## 3. 产物指纹（`file` / `sha256` / `otool -L`）

| 平台 | 产物 | 字节 | sha256 | `file` 输出 | `otool -L` |
| --- | --- | ---: | --- | --- | --- |
| `darwin-x64` | `lightharness-darwin-x64` | `35906288` | `3a78127b84847320f6c3cfdd43a87a23c534090acb92c24bd3b1b1a38ad25dbb` | `Mach-O 64-bit executable x86_64` | 仅 `/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1319.0.0)` |
| `darwin-arm64` | `lightharness-darwin-arm64` | `29102486` | `8cd548d2f8af42943113f2ef762b3d78541ac704a850de9683c7995fa027b788` | `Mach-O 64-bit executable arm64` | 仅 `/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1319.0.0)` |

- 两架构均未链接 `libpython`（`otool -L` 无 `libpython` 条目），是独立可执行文件而非 Python 解释器壳。
- `codesign -dv` 对 x64 产物输出 `code object is not signed at all`，如实记录为未签名、未公证。
- `file` 以原始输出核对架构：x64 为 `x86_64`、arm64 为 `arm64`，互不混用。

## 4. 冒烟原始输出

### 4.1 x64 `--help`（退出码 0）

```text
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

### 4.2 x64 CLI 无头冒烟（退出码 0）

```text
$ HARNESS_NATIVE_MODE=cli HARNESS_CMD=version /tmp/lh_release_1251/darwin-x64/lightharness-darwin-x64
0.1.5-lh
```

### 4.3 x64 Web 服务冒烟（失败，如实登记）

执行方式：把产物复制到 `/tmp/lh_release_1251/smoke-x64`，工作目录设为
`/tmp/lh_release_1251/launch_cwd`（模拟产物外的启动目录），带
`HARNESS_WEB_MOCK=1 HARNESS_WEB_NO_OPEN=1 HARNESS_WEB_LIFETIME=5
HARNESS_WEB_REPLY=NATIVE-MOCK-OK-1251 HARNESS_TOKEN=smoke-token-1251
HARNESS_PORT_FILE=/tmp/lh_release_1251/smoke-x64-port.txt
HARNESS_ROOT=/tmp/lh_release_1251/smoke-x64/sessions
OPENAI_API_KEY=sk-SMOKE-SECRET-1251-DO-NOT-LEAK`（`_` 指向可执行文件绝对路径），
运行：

```bash
$ /tmp/lh_release_1251/smoke-x64/lightharness-darwin-x64 \
    --host 127.0.0.1 --port 19012 --unsafe-allow-tools
```

原始输出（`/tmp/lh_smoke_1251_x64_raw.out`）：

```text
RC=-10 ELAPSED=0.35s
STDOUT:
能力清单: {"version": "0.1.5-lh", "entry": "examples/运行Web服务器.light", "mode": "web", "health_endpoint": "/api/health", "artifact_dir": "/tmp/lh_release_1251/smoke-x64", "static_assets": {"webui": true, "profiles": true, "agents": true, ".env.example": true}}

STDERR:

PORT_FILE_EXISTS=False
```

结论：进程打印能力清单后以信号 `SIGBUS`（`RC=-10`）退出，`/tmp/lh_release_1251/smoke-x64-port.txt`
未生成，`/api/health` 未启动，因而以下 E2E 断言**未通过/未执行**：

- `GET /api/health` 应返回字段：`status`、`version`、`native_backend`、
  `loop_backend`、`tls_backend`、`pty_mode`、`capabilities`，以及
  `stub_mode`、`real_llm_api`；且不得泄漏 `OPENAI_API_KEY`/`HARNESS_TOKEN`。
- `webui` 首页应返回 200；
- `POST /v1/chat/completions`（mock，`HARNESS_WEB_REPLY=NATIVE-MOCK-OK-1251`）
  应返回 SSE 流式内容与 `data: [DONE]`；
- `sessions/`、`data/` 应落在产物目录且不落到启动 cwd。

因此 x64 Web 冒烟未通过；CLI/`--help` 可用只说明入口与基础运行时能启动，不能替代 Web E2E。

#### 4.3.1 已定位的阻断（不改越界源码，供后续任务收口）

1. **`当前目录` 内建名被模块全局遮蔽**：未设 `HARNESS_ROOT` 时，
   `src/工具_路径安全.light` 的 `取根目录()` 兜底调用 `当前目录()`；但
   `src/会话格式.light` 存在模块级 `设 当前目录 = 造目录(...)`，原生编译后的 IR 将
   该调用解析到 `@__var_v97`（模块全局 dict），运行时触发 `dv_throw_not_callable`
   （lldb 栈：`dv_throw_not_callable` -> `取根目录` -> `注册收口工具` ->
   `注册全部核心工具`）。显式设置 `HARNESS_ROOT` 可绕过此问题，但产物默认启动仍会碰到。
2. **全入口 Web 启动在 `组装注册表` 处因生产挂载失败而 SIGBUS**：绕过问题 1 后，
   `examples/运行Web服务器.light::主环境` 调用 `组装注册表()` ->
   `挂载全部插件(注册表)` -> `src/生产挂载.light::_取真实生产挂载模块()`；
   产物目录同级没有 `../lightplugin/集成/生产挂载.light`，`文件存在(文件) == 假` 后抛出
   `新建 错误("导入失败：模块未找到：生产挂载（lightplugin 仓缺失: ...）")`。
   即使设置 `LIGHTPLUGIN` 让文件存在，原生腿的 `src/_动态加载.light::加载为模块`
   会明确抛出 `运行时错误`（原生运行时没有嵌入编译器，不支持按文件路径动态加载 `.light`）。
   异常抛出时处于非正常的 try 层（lldb 观测 `__dv_try_level=1`），longjmp 落入
   此前已返回的 `_seg_f159`（`标准库 文件存在`）失效栈帧，最终在 `_seg_f159 + 2410`
   的 `movq %r10, 0x30(%rdi)` 写只读地址触发 SIGBUS；崩溃报告位于
   `~/Library/Logs/DiagnosticReports/lightharness-darwin-x64-2026-12-23-215852.ips`。
   这涉及 `src/生产挂载.light`、`src/_动态加载.light`、`src/总入口.light` 及 light
   编译器的 try/jmp_buf 生命周期，超出 T-1251 允许改动的 `tests/` 与 `docs/` 路径。
   最小探针（同步/`异步`/外层 `尝试` 的 `文件存在` 不存在文件路径）均能正常返回 `假`
   且 rc=0，说明不是 `文件存在` 基本功能故障，而是全入口规模下的名称解析与旧 try 栈帧问题。
3. **`获取脚本路径()` 依赖环境变量 `_`**：Python `subprocess` 启动产物时继承的
   `_=/Users/skywalk/py312/bin/python3` 会使 `artifact_dir` 误解析到 Python 目录；
   将启动环境 `_` 设为可执行文件绝对路径后，能力清单中 `artifact_dir` 才正确指向
   `/tmp/lh_release_1251/smoke-x64`。该逻辑位于 `stdlib/系统接口.light`，同样不在 T-1251
   允许路径内，独立产物应以真实可执行路径定位资源，不应依赖 shell 的 `_`。

上述三项已记录为未完成项，不在本卡内改源码或伪造结果。

### 4.4 arm64 冒烟（待 arm64 实机）

本机为 `x86_64`，无法执行 `arm64` 产物；已用 `file` 确认真实架构为
`Mach-O 64-bit executable arm64`，`otool -L` 确认未链接 `libpython`。运行验收
（`--help`、Web `/api/health`、`webui` 首页、mock 流式对话）标注为**待 arm64 实机**，
未用 x64 运行结果替代。

## 5. 机器可读证据

<!-- NATIVE_MACOS_EVIDENCE_BEGIN -->
```json
{
  "darwin-x64": {
    "artifact": "lightharness-darwin-x64",
    "file": "Mach-O 64-bit executable x86_64",
    "bytes": 35906288,
    "sha256": "3a78127b84847320f6c3cfdd43a87a23c534090acb92c24bd3b1b1a38ad25dbb",
    "otool_l": [
      "/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1319.0.0)"
    ],
    "smoke_status": "failed_startup_sigbus"
  },
  "darwin-arm64": {
    "artifact": "lightharness-darwin-arm64",
    "file": "Mach-O 64-bit executable arm64",
    "bytes": 29102486,
    "sha256": "8cd548d2f8af42943113f2ef762b3d78541ac704a850de9683c7995fa027b788",
    "otool_l": [
      "/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1319.0.0)"
    ],
    "smoke_status": "pending_arm64_hardware"
  }
}
```
<!-- NATIVE_MACOS_EVIDENCE_END -->

## 6. 未完成项

- x64 原生独立产物的 Web E2E（`/api/health`、`webui` 首页 200、mock 流式对话）当前
  被第 4.3.1 节的阻断拦住：需修复 `当前目录` 名称解析/遮蔽、`组装注册表` 的生产挂载
  在原生腿缺失时的行为（或补纯光明动态加载/可选跳过）、以及异常路径下 try/jmp_buf
  失效栈帧；同时让 `获取脚本路径()` 不再依赖 `_` 环境变量。
- arm64 构建产物已完成架构与链接检查，但运行验收**待 arm64 实机**执行。
- 本记录未做代码签名与公证；后续若发布需补 `codesign` / `notarytool` / `stapler`，
  并保留未签名基线记录。
- T-1251 的 hive 卡面仅允许修改 `tests/unit/test_native_platform_macos.py` 与
  `docs/native_build_macos.md`；第 4.3.1 节涉及的源码/编译器修复应另开后续 hive 任务处理。