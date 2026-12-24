# Linux x64 原生独立产物构建与验收记录（T-1249 / T-1260）

> 结论先行（T-1260，2026-12-24 换机复测）：**构建成功**（真实产出
> `lightharness-linux-x64`，ELF64 x86-64，无 libpython 依赖，`--help` / `--cli version` /
> `/proc/self/exe` 产物目录定位通过）；**Web E2E 仍被原生腿 Linux 专属崩溃阻断**——
> 端口文件已写出，`/api/health`、webui 首页、mock 流式（含 `[DONE]`）/非流式对话在
> 部分轮次可在崩溃前返回 200，但进程在写出端口文件后约 0.07~0.2 秒或首批请求后以
> **SIGSEGV RC=-11** 退出（真实 Linux 内核与 192.168.0.88 FreeBSD Linux 兼容层均可复现），
> 不伪报通过；测不到自然退出 RC=0。

## 1. 构建环境与工具链（T-1260）

| 项 | 值 |
| --- | --- |
| 构建机 | `fb98` / `192.168.0.88`（FreeBSD 15.1-RELEASE-p1，Linux 兼容层 Ubuntu 22.04.5 LTS） |
| 真实运行复测机 | 云主机 `vm`（Ubuntu 22.04.5 LTS，Linux 6.6.95 x86_64，非 FreeBSD 兼容层） |
| Python（构建驱动） | `/usr/local/bin/python3`（FreeBSD Python 3.12.13，入口 monkeypatch `platform.system()="linux"` 通过宿主校验） |
| clang | `/tmp/clang15-root/usr/lib/llvm-15/bin/clang`，`Ubuntu clang version 15.0.7`（major=15） |
| clang 包装 | `/tmp/lh_linux_t1249_cache/wrappers/clang15-ir-opaque.sh`（仅 IR 调用追加 `-mllvm -opaque-pointers`） |
| light 编译器 | `/home/skywalk/.hive/wt/light` @ `1716e1f07`（含 T-1243 `clang_ir_compat_flags`） |
| lightharness base | `dd46df5`（T-1253：修复原生 Web 启动与 mock 对话 E2E） |

### 1.1 为什么需要 clang 包装与宿主校验绕过

clang 15.0.7 仍不默认 opaque pointer，IR 验证阶段若不追加 `-mllvm -opaque-pointers` 会报
`ptr type is only supported in -opaque-pointers mode` / `expected type`；
`build_native_release.py` 的宿主平台校验在 FreeBSD 上会拒绝 `--platform linux-x64`，
T-1249/T-1260 均在构建命令入口把 `platform.system()` 临时置为 `linux` 后调用同一脚本，
不修改脚本的平台守卫。构建与运行均 `env -u LD_LIBRARY_PATH`，避免宿主注入的
libstdc++（缺 `GLIBCXX_3.4.29/30`）让 clang 15 起不来。

## 2. 构建命令与结果（T-1260）

```bash
cd /tmp/lh_t1260
env -u LD_LIBRARY_PATH \
  LIGHT_MERGE=/home/skywalk/.hive/wt/light \
  LIGHT_CLANG=/tmp/lh_linux_t1249_cache/wrappers/clang15-ir-opaque.sh \
  PYTHONIOENCODING=utf-8 TMP=/tmp/t1260tmp TEMP=/tmp/t1260tmp \
  /usr/local/bin/python3 _run_build.py   # 入口内 platform.system/machine 置为 linux/x86_64
# 实际构建脚本等效参数：--build --platform linux-x64 --out-dir /tmp/lh_release_1260/linux-x64 --json
```

- 退出码 `0`；`build_time_seconds = 264.99`；`built_at = 2026-12-24T02:19:38Z`；
  `entry = examples/运行Web服务器.light`；`backend = light-native`；`optimize_level = 0`。
- 产物：`/tmp/lh_release_1260/linux-x64/lightharness-linux-x64`
  - 字节数：**36197832**
  - sha256：**a50da3fcc9f09328dfaef9a1d0c3ebefe75cf6815939a6ab8b88063d357a5fc6**
- 发布清单：同目录 `native-release-manifest.json`（schema
  `lightharness-native-release/1`，`artifact.bytes/sha256` 与实测一致）。
- 静态资源：`webui`（11 文件 / 610529 B）、`profiles`（3 / 225 B）、`agents`（2 / 1022 B）、
  `.env.example`（634 B，sha256 `523a756f...`）、`docs/原生编译_门面适配规范.md`（38469 B）；
  `sessions/`、`data/` 预建；`secrets_bundled = false`，产物目录无 `.env`。
- 中间文件清理：Linux 产物名无 `.exe`，构建脚本清理 `.ll/.o/_runtime.o` 正常，目录无残留。

## 3. 产物指纹（真实 Linux 内核复测）

| 项 | 实测值 |
| --- | --- |
| `readelf -h` | `ELF64`、`DYN (Position-Independent Executable file)`、`Advanced Micro Devices X86-64` |
| `ldd` | `linux-vdso.so.1`、`libm.so.6 => /lib/x86_64-linux-gnu/libm.so.6`、`libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6`、`/lib64/ld-linux-x86-64.so.2` |
| libpython | `ldd` 无 `libpython`；二进制中 `grep -c -a libpython` = `0` |
| sha256 复算 | `a50da3fcc9f09328dfaef9a1d0c3ebefe75cf6815939a6ab8b88063d357a5fc6` |

## 4. 冒烟原始结果

### 4.1 `--help`（退出码 0 ✅）

```
用法: lightharness [选项]
  --host <地址>          监听地址（默认 127.0.0.1；等同 HARNESS_BIND）
  --port <端口>          监听端口（1..65535；等同 HARNESS_WEB_PORT）
  ...
```

### 4.2 `--cli` + `HARNESS_CMD=version`（退出码 0 ✅）

在另一个目录（`cli-cwd`）运行、不设 `HARNESS_ARTIFACT_DIR`：

```
能力清单: {"version": "0.1.5-lh", "entry": "examples/运行Web服务器.light", "mode": "cli",
  "health_endpoint": "/api/health",
  "artifact_dir": "/tmp/lh_release_1260/smoke-linux",
  "static_assets": {"webui": true, "profiles": true, "agents": true, ".env.example": true}}
0.1.5-lh
```

`artifact_dir` 由 `/proc/self/exe` 正确定位到产物目录（Linux 与 Windows 缺陷不同）。

### 4.3 Web 服务冒烟（❌ 仍被阻断，但 HTTP 业务面已有 200 证据）

在真实 Linux 内核（云主机 Ubuntu 22.04.5 LTS，kernel 6.6.95）上，将产物目录复制到独立
运行目录并以 `cwd=运行目录` 启动，环境：

```
HARNESS_WEB_MOCK=1 HARNESS_WEB_NO_OPEN=1 HARNESS_WEB_LIFETIME=8
HARNESS_WEB_REPLY=NATIVE-MOCK-OK-1260 HARNESS_TOKEN=tok1260linux
HARNESS_PORT_FILE=<运行目录>/port.txt HARNESS_HOME=<运行目录>
OPENAI_API_KEY=sk-SMOKE-SECRET-1260-DO-NOT-LEAK
```

3 轮实测：

| 轮次 | 端口文件就绪 | `/api/health` | `/` | `stream=true` | `stream=false` | 二次 health | 进程结束 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2.79 s | 并发竞争下连接被重置（health 契约字段：status、version、native_backend、loop_backend、tls_backend、pty_mode、capabilities） | 未执行 | 未执行 | 未执行 | 未执行 | **RC=-11**（2.9 s） |
| 2 | 1.43 s | 200（字段齐全：status/version/native_backend/loop_backend/tls_backend/pty_mode/capabilities，无 key/token） | 200（19298 B，title 命中） | 200，`[DONE]` + 固定回复 | 200，`chat.completion` + 固定回复 | 200 | **RC=-11**（1.6 s） |
| 3 | 1.68 s | 200 | 200（19298 B） | 200 | 200 | 200 | **RC=-11**（1.9 s） |

3 轮均在 `HARNESS_WEB_LIFETIME=8` 到期前崩溃；`sessions/_index.json`（14 B，
`{"会话": []}`）、`sessions/web_*.jsonl`（0 B）与 `data/` 已在产物目录创建，无
`OPENAI_API_KEY` 泄漏。没有一轮出现自然退出 RC=0。

隔离复现（同一产物，`HARNESS_WEB_LIFETIME=6`）：

- **不发任何请求**：端口文件写出后约 0.07 s 即以 **RC=-11** 退出（`ready 2.54 s`，
  `rc -11 dur 2.61 s`）——崩溃不依赖客户端请求；
- 单次 health / stream：均在约 1.4~1.7 s 内被连接重置并以 RC=-11 退出；
- 结论：崩溃发生在端口文件写出后、`创建任务(处理循环(全局服务.服务端))` /
  `异步接受` 首次进入 `新建选择器()` / `探测就绪()` 的引导窗口；当客户端恰好抢先建立连接
  时，串行 `处理连接` 可先完成若干请求再崩。该路径涉及
  `stdlib/选择器.light`、`stdlib/HTTP服务端.light` 与 light 原生运行时对
  `selectors`（Linux 后端）的实现，不在 T-1260 允许修改路径内。

### 4.4 在 192.168.0.88 FreeBSD Linux 兼容层对照（同产物）

同一产物在 88 机直接执行（`env -u LD_LIBRARY_PATH`）表现一致且更慢：

- `--help` RC=0；`--cli version` RC=0，`artifact_dir` 正确；
- Web 冒烟：`PORT_READY True 3.81 s`，`/api/health` 首次连接重置，随后进程以 **RC=-11**
  退出（dur 16.7 s）；3 轮诊断中第 1/3 轮 health 拿到 200 后分别在 9.44 s / 13.5 s
  以 RC=-11 退出，第 2 轮 health 超时→连接重置→连接拒绝，RC=-11（17.13 s）；
- 与真实 Linux 内核结果相互印证，排除 "仅 Linuxulator 不兼容" 的单一解释，属于原生腿
  Linux 选择器/接受循环路径崩溃（待另开原生运行时任务修复）。

### 4.5 历史对照（T-1249，已随 T-1253 解除的部分）

T-1249 旧产物（bytes 36090744，sha256 `e18bcc...`）在 `组装注册表` 阶段被
`NotImplementedError: 变量持有 dict 类型的值，不能作为函数调用`（`当前目录` 名称遮蔽）
与 `生产挂载` → `_动态加载` 原生腿不可用导致的 **RC=139** 段错误阻断，端口文件未写出；
T-1253 修复后 T-1260 新产物已能写出端口文件并被 HTTP 请求命中（见 4.3），旧的
`RC=139` / `NotImplementedError` 不再复现。历史探针与源码腿对照保留为回归记录，
不再作为当前状态的通过依据。

## 5. 机器可读证据

<!-- NATIVE_LINUX_EVIDENCE_BEGIN -->
```json
{
  "linux-x64": {
    "artifact": "lightharness-linux-x64",
    "file": "ELF64 LSB pie executable, x86-64 (readelf -h: DYN/PIE, Advanced Micro Devices X86-64)",
    "bytes": 36197832,
    "sha256": "a50da3fcc9f09328dfaef9a1d0c3ebefe75cf6815939a6ab8b88063d357a5fc6",
    "ldd": [
      "linux-vdso.so.1 (0x00007ffe22f93000)",
      "libm.so.6 => /lib/x86_64-linux-gnu/libm.so.6 (0x00007fdafeb9b000)",
      "libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007fdafe972000)",
      "/lib64/ld-linux-x86-64.so.2 (0x00007fdb011bb000)"
    ],
    "help_rc": 0,
    "cli_version_rc": 0,
    "artifact_dir_via_proc_self_exe": "/tmp/lh_release_1260/smoke-linux",
    "web_port_file_written": true,
    "web_health_rc": 200,
    "web_root_rc": 200,
    "web_stream_rc": 200,
    "web_nonstream_rc": 200,
    "web_rc": -11,
    "real_linux_kernel_retest": "Ubuntu 22.04.5 LTS / Linux 6.6.95 x86_64 (vm)",
    "smoke_status": "blocked_linux_native_selector_sigsegv",
    "blocker": "Linux 原生产物写出端口文件后约 0.07~0.2s 或首批请求后 SIGSEGV RC=-11；不发请求也可复现，定位到 新建选择器()/探测就绪()/原生 selectors Linux 后端路径（stdlib/选择器.light、stdlib/HTTP服务端.light、原生运行时，超出 T-1260 paths）"
  }
}
```
<!-- NATIVE_LINUX_EVIDENCE_END -->

## 6. 未完成项（blocked）

- **Linux 原生 Web 启动崩溃未解**：T-1253 解除了 `组装注册表`/`生产挂载` 阻断，但真实
  Linux 内核与 FreeBSD Linux 兼容层都稳定复现 SIGSEGV RC=-11（不发请求也在端口文件写出后
  ~0.07 s 崩溃）；`/api/health`、webui、mock 流式/非流式仅在崩溃前抢到连接时返回 200，
  不能作为可发布依据；修复需要改 `stdlib/选择器.light` / `stdlib/HTTP服务端.light` /
  light 原生运行时，超出本卡 paths，建议另开后续 hive 任务。
- **会话消息内容 0 字节**：`sessions/web_*.jsonl` 0 B、`_index.json` 空列表，与 Windows
  同族（原生值语义），需要独立修复卡。
- **未签名**：Linux 目前只有 SHA-256，GPG 分离签名 pending（无密钥）；不伪造签名。
- **真实 LLM API 验收 pending**：仅 `HARNESS_WEB_MOCK=1` 轻量 mock，本机无 API key；
  不伪报已验证真实模型链路。
- 本记录不把源码腿结果冒充原生产物，也不把 x64 产物冒充其它架构。