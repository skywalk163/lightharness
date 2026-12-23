# Linux x64 原生独立产物构建与验收记录（T-1249）

> 结论先行：**构建成功**（真实产出 `lightharness-linux-x64`，ELF64 x86-64，无 libpython
> 依赖，`--help` / `--cli version` 冒烟通过）；**Web E2E 未通过**，被原生腿缺陷阻断，
> 不伪报。`/api/health`、webui 首页 200、mock 流式对话三项未能在原生产物上完成验收，
> 阻断定位与最小探针见 §4.3；门禁 `tests/unit/test_native_platform_linux.py` 对阻断项
> 以 `pytest.xfail` 如实标记，缺陷修复后自动转为全链路断言。

> 环境边界（如实登记）：本轮构建/运行发生在 `192.168.0.88`（`fb98`）的
> **FreeBSD 15.1 Linux 兼容层**（linuxulator + Ubuntu 22.04 用户态）。`uname -a` 显示
> `Linux fb98 7.0.11 FreeBSD 15.1-RELEASE-p1 ... x86_64 GNU/Linux`，产物是真实的
> Linux x86-64 ELF，`ldd` 只链 libc/libm/loader；但**未在独立 Linux 内核上实机复跑**，
> 该缺口保留在 §6。

## 1. 构建环境与工具链

| 项 | 值 |
| --- | --- |
| 构建机 | `fb98` / `192.168.0.88`（12 核 x86_64） |
| 内核 | `FreeBSD 15.1-RELEASE-p1`（`Linux fb98 7.0.11 FreeBSD 15.1-RELEASE-p1 releng/15.1-n283582-0f691888dc56 GENERIC x86_64 GNU/Linux`） |
| 用户态 | Ubuntu 22.04.5 LTS（Jammy，Linux 兼容层） |
| Python（仅构建驱动） | box-agent 托管 Python 3.12.6 |
| clang | `/tmp/clang15-root/usr/lib/llvm-15/bin/clang`（同一份 clang 15.0.7 也复制到共享路径 `/home/skywalk/.hive/t1249-clang15/usr/lib/llvm-15/bin/clang`，供 FreeBSD 侧 verify 调用）；`Ubuntu clang version 15.0.7`（major=15） |
| clang 包装 | `/tmp/lh_release_1249/clang15-opaque.sh`（仅对 IR 调用追加 `-mllvm -opaque-pointers`，C 前端不加） |
| light 编译器 | `/home/skywalk/dswork/light` @ `1716e1f07`（含 T-1243 `clang_ir_compat_flags`） |
| lightharness base | `cffa34a`（含 T-1247/T-1248/T-1250/T-1251） |

### 1.1 为什么需要 clang 包装

第一次按默认 `LIGHT_CLANG` 直接构建时，IR 验证阶段失败（退出码 2）：

```text
错误: 原生编译失败（platform=linux-x64，entry=examples/运行Web服务器.light）：
RuntimeError: LLVM IR 验证失败（clang -x ir）:
.../lightharness-linux-x64.ll:4747:33: warning: ptr type is only supported in -opaque-pointers mode
declare i32 @dv_agen_await_next(ptr, ptr)
                                ^
.../lightharness-linux-x64.ll:4747:33: error: expected type
1 error generated.
```

light 的 `clang_ir_compat_flags` 只对 clang 主版本 < 15 追加 `-mllvm -opaque-pointers`，
但 clang 15.0.7 仍不默认 opaque pointer（默认是 LLVM 16）。因此加一个只对 IR 调用生效的
包装脚本（不改 light 仓、不改 lightharness 源码）：

```sh
#!/bin/sh
REAL=/tmp/clang15-root/usr/lib/llvm-15/bin/clang
if [ "$1" = "--version" ] || [ "$1" = "-v" ]; then
  exec "$REAL" "$@"
fi
is_ir=0
for arg in "$@"; do
  case "$arg" in ir|*.ll) is_ir=1 ;; esac
done
if [ "$is_ir" = "1" ]; then
  exec "$REAL" -mllvm -opaque-pointers "$@"
fi
exec "$REAL" "$@"
```

另外，宿主注入的 `LD_LIBRARY_PATH` 指向 box-agent 运行时的 libstdc++（缺
`GLIBCXX_3.4.29/30`），会让 clang 15 起不来；构建与冒烟均用 `env -u LD_LIBRARY_PATH`
清空该变量。产物本身只链 libc/libm，不依赖它。

## 2. 构建命令与结果

```bash
cd /home/skywalk/.hive/wt/T-1249
env -u LD_LIBRARY_PATH \
  LIGHT_MERGE=/home/skywalk/dswork/light \
  LIGHT_CLANG=/tmp/lh_release_1249/clang15-opaque.sh \
  python scripts/build_native_release.py --build --platform linux-x64 \
  --out-dir /tmp/lh_release_1249/linux-x64 --json
```

- 退出码 `0`；`build_time_seconds = 261.24`；`built_at = 2026-12-23T15:54:46Z`；
  `entry = examples/运行Web服务器.light`；`backend = light-native`；`optimize_level = 0`。
- 产物：`/tmp/lh_release_1249/linux-x64/lightharness-linux-x64`
  - 字节数：**36090744**
  - sha256：**e18bcc46db12e07883fb4b85b696b3d671e5fbbd164823aa58295edf65a60ced**
- 发布清单：同目录 `native-release-manifest.json`（schema
  `lightharness-native-release/1`，`artifact.bytes/sha256` 与实测一致）。
- 静态资源：`webui`（11 文件 / 610529 B）、`profiles`（3 / 225 B）、`agents`（2 / 1022 B）、
  `.env.example`（634 B，sha256 `523a756f…`）、`docs/原生编译_门面适配规范.md`（38469 B）；
  `sessions/`、`data/` 预建；`secrets_bundled = false`，产物目录无 `.env`。

## 3. 产物指纹

| 项 | 实测值 |
| --- | --- |
| `readelf -h` | `ELF64`、小端、`DYN (Position-Independent Executable file)`、`Advanced Micro Devices X86-64` |
| `ldd` | `linux-vdso.so.1`、`libm.so.6 => /lib/x86_64-linux-gnu/libm.so.6`、`libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6`、`/lib64/ld-linux-x86-64.so.2` |
| libpython | `ldd` 无 `libpython`；二进制中 `grep -c -a libpython` = `0` |
| sha256 复算 | `sha256sum lightharness-linux-x64` = `e18bcc46db12e07883fb4b85b696b3d671e5fbbd164823aa58295edf65a60ced` |

说明：本机没有 `file` 命令，架构与文件类型改用 `readelf -h` 原始输出核对，不靠文件名猜测。

## 4. 冒烟原始输出

### 4.1 `--help`（退出码 0）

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

### 4.2 `--cli` + `HARNESS_CMD=version`（退出码 0）

```text
能力清单: {"version": "0.1.5-lh", "entry": "examples/运行Web服务器.light", "mode": "cli", "health_endpoint": "/api/health", "artifact_dir": "/tmp/lh_release_1249/linux-x64", "static_assets": {"webui": true, "profiles": true, "agents": true, ".env.example": true}}
0.1.5-lh
```

`artifact_dir` 由 `/proc/self/exe` 正确定位到产物目录（在临时 cwd 下运行也一样），
与 Windows 上「回落 cwd→父目录」的缺陷不同。

### 4.3 Web 服务冒烟（失败，如实登记）

执行方式：`cwd` 设为产物目录，环境含 `HARNESS_WEB_MOCK=1 HARNESS_WEB_NO_OPEN=1
HARNESS_WEB_REPLY=NATIVE-MOCK-OK-1249 HARNESS_TOKEN=smoke-token-1249
HARNESS_PORT_FILE=/tmp/lh_release_1249/port.txt HARNESS_HOME=/tmp/lh_release_1249/home
OPENAI_API_KEY=sk-SMOKE-SECRET-1249-DO-NOT-LEAK`，运行：

```bash
env -u LD_LIBRARY_PATH ... ./lightharness-linux-x64 --host 127.0.0.1 --unsafe-allow-tools
```

原始输出（`/tmp/lh_release_1249/web.out`）：

```text
能力清单: {"version": "0.1.5-lh", "entry": "examples/运行Web服务器.light", "mode": "web", "health_endpoint": "/api/health", "artifact_dir": "/tmp/lh_release_1249/linux-x64", "static_assets": {"webui": true, "profiles": true, "agents": true, ".env.example": true}}
```

结论：进程打印能力清单后以 **段错误 RC=139** 退出，`HARNESS_PORT_FILE` 未生成，
`/api/health` 未启动，因而以下 E2E 断言**未通过/未执行**：

- `GET /api/health` 应返回 `status`、`version`、`native_backend`、`loop_backend`、
  `tls_backend`、`pty_mode`、`stub_mode`、`real_llm_api`、`capabilities`、`请求数`，
  且不得泄漏 `OPENAI_API_KEY` / `HARNESS_TOKEN`；
- `webui` 首页应返回 200；
- `POST /v1/chat/completions`（mock，`HARNESS_WEB_REPLY=NATIVE-MOCK-OK-1249`）
  应返回 200、SSE 帧与 `data: [DONE]`。

#### 4.3.1 阻断定位（最小探针，不改越界源码）

用同一 light 检出、同一 clang 包装、同一 native 搜索路径编译最小探针
（`/tmp/lh_release_1249/probe1.light`）：

```light
从 总入口 导入 组装注册表

段落 主:
  打印 "PROBE1_BEFORE_ASSEMBLE"
  设 注册表 为 组装注册表()
  打印 "PROBE1_AFTER_ASSEMBLE"

主()
```

未设 `HARNESS_ROOT` 时原始输出（`/tmp/lh_release_1249/probe1.out`，退出码 1）：

```text
PROBE1_BEFORE_ASSEMBLE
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

设 `HARNESS_ROOT=/tmp/lh_release_1249/sessions` 绕过第一处后，同一探针只打印
`PROBE1_BEFORE_ASSEMBLE` 即以 **段错误 RC=139** 退出（`/tmp/lh_release_1249/probe1_root.out`）。
两处阻断与 T-1250（Windows）、T-1251（macOS）登记的属同一族：

1. **`当前目录` 内建名被模块全局遮蔽**：`src/工具_路径安全.light` 的 `取根目录()` 兜底调用
   `当前目录()`；但 `src/会话格式.light` 存在模块级 `设 当前目录 = 造目录(...)`，原生编译后
   该调用解析到模块全局 dict，运行期触发 `dv_throw_not_callable`，表现为
   `NotImplementedError: 变量持有 dict 类型的值，不能作为函数调用`。
   显式设置 `HARNESS_ROOT` 可绕过，但产物默认启动仍会碰到。
2. **全入口 Web 启动在 `组装注册表` 处被生产挂载拦住**：绕过第 1 处后，
   `src/生产挂载.light::_取真实生产挂载模块()` 调 `src/_动态加载.light::加载为模块`；
   原生腿该门面明确抛
   `运行时错误("_动态加载：原生腿不支持按文件路径动态加载 .light 模块（原生运行时无嵌入编译器…）")`。
   异常抛出时处于非正常 try 层，随后段错误（与 macOS 上观测到的旧栈帧 longjmp 同族；
   macOS 为 `SIGBUS`，本机为 `RC=139`；本机无 gdb/lldb，未逐帧确认，按 core dump 的
   RIP=0x1f8250a（符号 `_seg_f6698`）登记）。
3. 上述三处涉及 `src/工具_路径安全.light`、`src/会话格式.light`、`src/生产挂载.light`、
   `src/_动态加载.light` 与 light 编译器的 try/jmp_buf 生命周期，超出 T-1249 允许修改的
   `tests/unit/test_native_platform_linux.py` 与 `docs/native_build_linux.md` 路径，
   本卡不修源码、不伪造通过。

### 4.4 源码腿对照（非原生产物，仅用于排除环境/配置问题）

同一台机、同一 mock 配置下运行 `python 运行.py examples/运行Web服务器.light`
（源码腿，`LIGHTPLUGIN=/home/skywalk/dswork/lightplugin`），服务在 12718 端口正常启动：

- `GET /api/health` → 200，字段齐全：
  `{"status": "ok", "version": "0.1.5-lh", "请求数": 1, "native_backend": "python-source", "loop_backend": "degraded", "tls_backend": "none", "pty_mode": "degraded", "stub_mode": "zero", "real_llm_api": "pending", "capabilities": ["web_api", "health_api", "cli", "config_env", "degraded_tools"]}`。
- `GET /` → 200，`<title>lightharness</title>`，16188 B。
- `POST /v1/chat/completions`（`stream=true`）→ 200，SSE 含 `data:` 帧与 `[DONE]`；
  本次观察到的帧种类为 `会话` / `会话标题` / `统计`，**未观察到文本增量帧**。
- 同一请求 `stream=false` → 200，`choices[0].message.content = "SOURCE-MOCK-OK-1249"`。

结论：HTTP、health、webui、mock 客户端在源码腿可用，说明原生腿的失败不是端口/配置/
mock 环境问题；但源码腿结果是**非原生产物**，不能替代 §4.3 的原生 E2E 验收。

## 5. 机器可读证据

<!-- NATIVE_LINUX_EVIDENCE_BEGIN -->
```json
{
  "linux-x64": {
    "artifact": "lightharness-linux-x64",
    "file": "ELF64 LSB pie executable, x86-64 (readelf -h: DYN/PIE, Advanced Micro Devices X86-64)",
    "bytes": 36090744,
    "sha256": "e18bcc46db12e07883fb4b85b696b3d671e5fbbd164823aa58295edf65a60ced",
    "ldd": [
      "linux-vdso.so.1 (0x00007fffffffe000)",
      "libm.so.6 => /lib/x86_64-linux-gnu/libm.so.6 (0x0000000801065000)",
      "libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x0000000803800000)",
      "/lib64/ld-linux-x86-64.so.2 (0x0000000001021000)"
    ],
    "help_rc": 0,
    "cli_version_rc": 0,
    "web_rc": 139,
    "port_file_written": false,
    "smoke_status": "blocked_native_registry",
    "blocker": "组装注册表 → 注册全部核心工具 → 注册收口工具 NotImplementedError: 变量持有 dict 类型的值，不能作为函数调用（需要函数/段）",
    "blocker_probe": {
      "rc": 1,
      "exception": "NotImplementedError",
      "stack": ["注册收口工具", "注册全部核心工具", "工具注册表.构造", "组装注册表", "主", "local.构造", "互斥锁.构造"]
    }
  }
}
```
<!-- NATIVE_LINUX_EVIDENCE_END -->

## 6. 未完成项（blocked）

- **Web E2E 未通过**：原生产物在 `组装注册表` 阶段退出（未设 `HARNESS_ROOT` 时为
  `NotImplementedError`，设了之后为 `RC=139` 段错误），`/api/health`、webui 首页 200、
  mock 流式对话均未能在原生产物上验收。修复需要处理 `当前目录` 名称遮蔽、
  `生产挂载`/`_动态加载` 在原生腿的行为，以及异常路径下的 try/jmp_buf 旧栈帧；
  这些不在本卡允许路径内，建议另开后续 hive 任务。
- **未在独立 Linux 内核上实机复跑**：本轮构建/运行在 FreeBSD 15.1 的 Linux 兼容层
  （Ubuntu 22.04 用户态）完成，产物为真实 Linux x86-64 ELF；建议后续在独立 Linux
  发行版实机补一轮 `--help` / `/api/health` / webui / mock 对话，保留原始输出。
- **`stream=true` 未观察到文本增量帧**：源码腿对照里 SSE 只有会话/标题/统计帧与
  `[DONE]`，非流式请求能取回 `SOURCE-MOCK-OK-1249`；该现象登记为观察项，不作为
  原生 E2E 的通过依据。
- **verify 环境分工**：卡面 verify 由 hive 的 FreeBSD 原生 Python 执行；门禁会用共享
  home 下的 Linux Python 驱动构建，并直接执行 Linux ELF。若该 FreeBSD 环境连 Linux
  Python/ELF 都 exec 不了，构建类用例会 skip、仅保留文档证据用例（避免 pytest exit 5）；
  真实构建/冒烟/门禁全跑是在 Linux 侧完成的（7 passed, 1 xfailed，见 §2–§4）。
- 本记录不把源码腿结果冒充原生产物，也不把 x64 产物冒充其它架构；产物未做发布签名/
  分发打包（本卡不涉及发布签名，后续发布任务另补）。
