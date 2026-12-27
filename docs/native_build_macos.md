# macOS 原生独立产物构建与验收（darwin-x64 / darwin-arm64）

本文记录 lightharness 在 macOS 上构建原生独立产物的方式、验收证据、
T-1251 首次实机暴露的阻塞，以及 T-1253 修复后的最新结果。仓库不提交
二进制，以下指纹均来自本机实机构建产物。

> T-1320 边界（2026-12-27）：Windows 原生 EXE 已用本地 OpenAI 兼容 stub 跑通
> 完整预设注册表/工具闭包真实模型协议对话（非流式/流式/preset 切换/session 落盘），
> 不再依赖 `HARNESS_WEB_MOCK=1` 轻量绕过；macOS 侧代码已同步允许路径改动，但
> darwin-x64/arm64 原生产物尚未在本机重跑同门禁，不把 Windows 证据冒充 macOS 验收；
> 真实外部 LLM key 验收仍 pending。

## 构建环境与命令

- 构建机：macOS 12.7.6，Darwin 21.6.0，x86_64（Intel MacBook Air）。
- 编译器：`Apple clang version 14.0.0`（系统 `/usr/bin/clang`），
  另有用于 WASM 的 `clang version 15.0.7`（`/usr/local/opt/llvm-wasm/bin/clang`）。
- Light 编译器根：`LIGHT_MERGE=/tmp/light_latest`。
- 入口：`examples/运行Web服务器.light`。
- 构建与静态资源打包由 `scripts/build_native_release.py` 完成，产出
  `lightharness-darwin-x64` / `lightharness-darwin-arm64` 以及
  `native-release-manifest.json`；manifest 中 `secrets_bundled` 为假，
  不打包任何密钥。

实际构建命令（darwin-x64）：

```bash
cd /Users/skywalk/.hive/wt/doubao-mac/T-1253
LIGHT_MERGE=/tmp/light_latest LIGHT_CLANG=/usr/bin/clang \
PATH=/Users/skywalk/py312/bin:$PATH \
python3 scripts/build_native_release.py --build \
  --platform darwin-x64 --out-dir /tmp/lh_release_1253/darwin-x64 --json
```

darwin-arm64 同样使用 `--platform darwin-arm64 --out-dir ...`；本机构建
可产出 arm64 Mach-O，但实机运行验收仍需 arm64 硬件，见“未完成项”。

## T-1253 修复后的实测结果（2026-12-24）

### 产物指纹与链接

- 平台：`darwin-x64`；文件类型：`Mach-O 64-bit executable x86_64`；
  文件大小：`36021264` 字节；SHA-256：
  `85f71438bd7ecfeb7acf9a1e892e185a5d84cd65ba981c72773dfa4279ff276f`。
- `otool -L`：仅依赖 `/usr/lib/libSystem.B.dylib`，不依赖 `libpython`
  或本机 PYTHONHOME。
- `lightharness-darwin-x64 --help` 正常输出用法；`0.1.5-lh` 版本号出现在
  `/api/health` 的 `version` 字段。

### Web 启动与 mock 对话验收

使用独立目录复制产物到 `/tmp/lh_release_1253/smoke-x64`，设置
`HARNESS_WEB_MOCK=1`、`HARNESS_WEB_NO_OPEN=1`、`HARNESS_WEB_LIFETIME=15`、
`HARNESS_WEB_REPLY=NATIVE-MOCK-OK-1253`、`HARNESS_TOKEN=smoke-token-1253`、
`HARNESS_HOME=/tmp/lh_release_1253/smoke-x64`，在 `/tmp/lh_release_1253/launch_cwd`
下启动，验证 `/api/health`、`/`、`/v1/chat/completions` 流式/非流式、
`sessions/data` 落盘位置、自然退出与密钥不泄漏。原始输出：

```text
HEALTH_STATUS 200
HEALTH_BODY {"status": "ok", "version": "0.1.5-lh", "请求数": 1, "native_backend": "python-source", "loop_backend": "degraded", "tls_backend": "none", "pty_mode": "degraded", "stub_mode": "zero", "real_llm_api": "pending", "capabilities": ["web_api", "health_api", "cli", "config_env", "degraded_tools"]}
ROOT_STATUS 200 HTML_BYTES 16188
STREAM_STATUS 200 HAS_DONE True HAS_REPLY True
NONSTREAM_STATUS 200 HAS_REPLY True
NATURAL_EXIT True RC 0
PORT_FILE_EXISTS True
SECRET_LEAK False
SESSIONS_LIST ['sessions/_index.json', 'sessions/web_1.79807e+09.jsonl']
DATA_LIST []
CWD_LIST []
RESULT=PASS
```

`HEALTH_BODY` 保留 `status`、`version`、`native_backend`、`loop_backend`、
`tls_backend`、`pty_mode`、`stub_mode`、`real_llm_api`、`capabilities` 字段；
`webui` 首屏返回 16188 字节 HTML；`sessions` 与 `data` 都在产物目录内，
启动目录 `CWD_LIST []` 无越界写入；`SECRET_LEAK False` 表示
`OPENAI_API_KEY` 占位密钥未出现在日志或响应中。`DATA_LIST []` 是当前
mock 路径未写额外 data 文件（目录存在且默认指到 `<产物目录>/data`）。

`能力清单` 原始行：

```text
能力清单: {"version": "0.1.5-lh", "entry": "examples/运行Web服务器.light", "mode": "web", "health_endpoint": "/api/health", "artifact_dir": "/tmp/lh_release_1253/smoke-x64", "static_assets": {"webui": true, "profiles": true, "agents": true, ".env.example": true}}
生产挂载: 原生独立产物跳过 lightplugin 动态插件挂载（lightplugin 未内置；可设 HARNESS_PROD_MOUNT=require 强制）
认证令牌来源: HARNESS_TOKEN
web 服务已启动: http://127.0.0.1:63577/?token=smoke-token-1253
```

结论：x64 原生独立产物 Web 冒烟通过（`passed_web_e2e`），
进入 Web 服务后 `/api/health`、`/`、mock 流式与非流式对话可用，进程按
`HARNESS_WEB_LIFETIME` 自然退出 `RC=0`。

## T-1253 定位并修复的阻断

1. **`当前目录` 全局变量遮蔽**：`src/会话格式.light` 的模块级变量
   `当前目录` 被原生编译器当成内置名遮蔽，`src/工具_路径安全.light` 中
   `当前目录()` 被编成数据变量调用。改名为 `会话当前目录` 并同步导出，
   `src/持久化.light` 删除未使用的 import。
2. **生产挂载动态加载崩溃**：原生独立产物没有 `../lightplugin`，
   `src/生产挂载.light` 走 `_动态加载` 会抛异常并落入失效 `try/jmp_buf`
   栈帧导致 SIGBUS。现由 `stdlib/系统接口.light` 的 `.light` 实现设置
   `HARNESS_NATIVE_RUNTIME=1`，原生产物跳过动态插件挂载并打印提示；
   `HARNESS_PROD_MOUNT=require` 可强制旧路径，`skip` 可显式跳过。
3. **`获取脚本路径` 在 macOS 指向 Python**：原实现依赖 shell `_`，继承
   Python 启动时指向 python。现优先 `/proc/self/exe`，macOS 用
   `进程号()` + `ps -p <pid> -o comm=` 读取真实可执行文件路径并缓存，
   `_` 仅作最后回退；能力清单中的 `artifact_dir` 因此正确指向产物目录。
4. **macOS `errno` 值与 Linux 不一致**：原生编译器的 `errno` 在 Darwin
   仍给 Linux 值（`EAGAIN=11`），而 macOS 实际 `EAGAIN=35`，HTTP
   `异步接受` 捕获 `BlockingIOError(35)` 时 `是否愿等读` 判假并把正常
   非阻塞等待当致命错误。新增仓库本地 `stdlib/errno.light` 覆盖：Windows
   按 `poller后端()`，Linux 判断 `/proc/self/exe` 或 `/proc/version`，
   其余 POSIX 走 Darwin/BSD 档，实测 `EAGAIN=35`、`WANT_READ=真`。
5. **`HARNESS_WEB_LIFETIME` 正数限时退出缺陷**：`examples/运行Web服务器.light`
   原先 `等待 异步睡眠(寿命)` 传整数，原生 codegen 取 double 字段得到 0，
   变成 1ms 后立即停止。改为 `等待 异步睡眠(寿命 * 1.0)`。
6. **类实例值语义导致全局服务不可见与深拷贝挂死**：原生腿 `设 服务 为 全局服务`
   只改副本，路由处理器看不到配置（`/api/health` 曾返回 500 服务未配置）；
   后续又发现配置后的服务/预设注册表含闭包与嵌套对象，反复按值赋值会触发
   `dv_clone` 深拷贝（请求线程长时间占用，或连接协程得不到调度）。
   - 主环境与路由处理器改为直接读写模块全局 `全局服务`，不再复制整份服务；
     路由辅助函数不再按值传递服务对象，请求头用大小写不敏感的 `取头值`。
   - 原生腿 HTTP `处理循环` 改为串行 `等待 处理连接(...)`；观测到原生
     `创建任务(处理连接(...))` 在 accept 循环让出时连接协程得不到调度且
     handle 无 `任务.done()`，Python 腿继续保持并发与活动任务裁剪。
   - 原生 + `HARNESS_WEB_MOCK=1` 的对话走轻量 `原生模拟对话响应`，绕过
     完整预设注册表深拷贝，仍按 OpenAI 形态返回流式 SSE（含 `[DONE]`）或
     非流式 JSON，并把会话消息写入产物目录 `sessions`。
7. **HTTP 活动任务裁剪保护**：`stdlib/HTTP服务端.light` 增加 `原生运行时()`
   判定，原生腿不走 Python 的任务裁剪分支，避免调用不存在的 `任务.done()`。

## T-1251 历史记录：首次实机阻断（保留如实记录）

T-1251 的首次 darwin-x64 实机产物指纹为
`3a78127b84847320f6c3cfdd43a87a23c534090acb92c24bd3b1b1a38ad25dbb`
（35906288 字节，`Mach-O 64-bit executable x86_64`，仅依赖
`/usr/lib/libSystem.B.dylib`，无 `libpython`）。当时启动即崩溃：

```text
RC=-10
SIGBUS
_seg_f159
Illegal instruction: 4
PORT_FILE_EXISTS=False
```

T-1251 的 Web 冒烟未通过，且 `当前目录`、`生产挂载`、`_动态加载`
是当时定位到的阻断方向；这些在 T-1253 已修复并通过验收。历史构建
命令记录仍为 `--platform darwin-x64` / `--platform darwin-arm64`
与 `--out-dir`，产物名 `lightharness-darwin-x64` /
`lightharness-darwin-arm64`、manifest `native-release-manifest.json`。

## 未完成项与边界声明

- **arm64 实机验收待 arm64 硬件**：当前只在 x64 机器产出并验证
  `Mach-O 64-bit executable arm64`，不把 x64 产物冒充 arm64；`待 arm64 实机`
  复跑 `/api/health`、webui、mock 流式/非流式对话与 sessions/data 验收。
- **签名/公证**：本记录未执行 codesign，也未公证；产物为本地未签名二进制，
  不伪造签名或公证结果。
- **原生真实模型完整对话**：mock 对话已通过轻量路径可用；T-1320 已在 Windows 原生
  EXE 用本地 OpenAI 兼容 stub 跑通完整预设注册表/工具闭包（非流式/流式/preset 切换/
  session 落盘，不依赖 `HARNESS_WEB_MOCK`）。macOS 原生产物的同一门禁
  （`tests/unit/test_native_real_model_dialog.py`，本地 stub）仍待本机实机复跑，
  不把 Windows 实测当 macOS 已验收；真实外部 LLM key 验收仍 pending。
- **未完成项**：上述 arm64 实机、codesign/公证、macOS 原生真实模型复跑与并发连接处理
  仍需后续推进。

<!-- NATIVE_MACOS_EVIDENCE_BEGIN -->
```json
{
  "source": "T-1253 2026-12-24 macOS real build and Web E2E smoke",
  "host": "macOS 12.7.6 / Darwin 21.6.0 / x86_64",
  "toolchain": "Apple clang version 14.0.0; clang version 15.0.7 (wasm); LIGHT_MERGE=/tmp/light_latest",
  "entry": "examples/运行Web服务器.light",
  "manifest": "native-release-manifest.json",
  "darwin-x64": {
    "artifact": "lightharness-darwin-x64",
    "bytes": 36021264,
    "sha256": "85f71438bd7ecfeb7acf9a1e892e185a5d84cd65ba981c72773dfa4279ff276f",
    "file": "Mach-O 64-bit executable x86_64",
    "otool_l": ["/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1319.0.0)"],
    "smoke_status": "passed_web_e2e",
    "health_status": 200,
    "root_status": 200,
    "stream_status": 200,
    "nonstream_status": 200,
    "natural_exit_rc": 0,
    "sessions_dir": "sessions",
    "data_dir": "data",
    "secrets_bundled": false,
    "secret_leak": false
  },
  "darwin-arm64": {
    "artifact": "lightharness-darwin-arm64",
    "bytes": 29102486,
    "sha256": "8cd548d2f8af42943113f2ef762b3d78541ac704a850de9683c7995fa027b788",
    "file": "Mach-O 64-bit executable arm64",
    "otool_l": ["/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1319.0.0)"],
    "smoke_status": "pending_arm64_hardware",
    "note": "待 arm64 实机复跑；不把 x64 产物冒充 arm64"
  }
}
```
<!-- NATIVE_MACOS_EVIDENCE_END -->
