# Linux x64 原生独立产物构建与验收记录（T-1249 / T-1260 / T-1274 / T-1279）

> 结论先行（T-1274 定位 + T-1279 修复后复测，2026-12-24）：**构建成功 + Web E2E 通过**——
> 真实产出 `lightharness-linux-x64`（36296568 B，sha256 `f79dba922d71d811bcc13400c4549c7a6ffc520256e0eac3adfbeefa18de566d`），
> ELF64 x86-64，无 libpython 依赖，`--help` / `--cli version` / `/proc/self/exe` 产物目录定位通过；
> T-1274 定位的 **SIGSEGV RC=-11** 根因是 light 编译器 codegen 在 `尝试` 块内 `返回` 不发射
> `dv_try_pop` 的 try 栈泄漏（`文件系统.文件存在` 每次调用泄漏 1 层，try 栈深度累积到 15 后
> `dv_try_push()` 返回 NULL，`setjmp(NULL)` 触发 SIGSEGV），已由 light 仓 T-1279 修复并合入
> light main（`ced4c2c42`）；修复后新产物 Web mock E2E 全链路通过（`/api/health` 200、webui 首页 200、
> mock 流式含 `[DONE]`、非流式 200、自然退出 RC=0），sessions 落盘非空（T-1275 同族修复生效）。
> 旧 T-1260 产物（36197832 B，sha256 `a50da3fc...`）的崩溃复现与根因证据保留在 §4.3/§4.6 作为历史记录；
> 发布仍 blocked（GPG 签名 pending、真实 LLM API 验收 pending、未签名未发布），不伪报通过。
> T-1320 边界（2026-12-27）：Windows 原生 EXE 已用本地 OpenAI 兼容 stub 跑通完整预设
> 注册表/工具闭包的真实模型协议对话（非流式/流式/preset 切换/session 落盘）；Linux 侧
> 代码已同步允许路径改动，但 Linux 原生产物的真实模型对话门禁仍待在本机/兼容层实机复跑，
> 不把 Windows 实测冒充 Linux 已验收；真实外部 LLM key 验收仍 pending。

## 1. 构建环境与工具链（T-1274/T-1279 修复后复测）

| 项 | 值 |
| --- | --- |
| 构建机 | `fb98` / `192.168.0.88`（FreeBSD 15.1-RELEASE-p1，Linux 兼容层 Ubuntu 22.04.5 LTS） |
| 真实运行复测机 | 云主机 `vm`（Ubuntu 22.04.5 LTS，Linux 6.6.95 x86_64，非 FreeBSD 兼容层；T-1260 历史复现） |
| Python（构建驱动） | `/home/skywalk/.box-agent/box-agent-runtime/runtime/python/bin/python3`（报告 linux/x86_64；由 `tests/unit/test_native_platform_linux.py::built` 调用构建脚本） |
| clang | wrapper `/home/skywalk/.hive/t1249-cache/wrappers/clang15-ir-opaque.sh`（真实 clang 在 `/home/skywalk/.hive/t1249-clang15/usr/lib/llvm-15/bin/clang`），`Ubuntu clang version 15.0.7`（major=15） |
| clang 包装 | `/home/skywalk/.hive/t1249-cache/wrappers/clang15-ir-opaque.sh`（仅 IR 调用追加 `-mllvm -opaque-pointers`） |
| light 编译器 | `/home/skywalk/dswork/light` @ `ced4c2c42`（main，含 T-1243 `clang_ir_compat_flags` 与 T-1279 try 栈修复） |
| lightharness base | `840af8f`（main，含 T-1260 + T-1275；T-1274 分支合并） |

### 1.1 为什么需要 clang 包装与宿主校验绕过

clang 15.0.7 仍不默认 opaque pointer，IR 验证阶段若不追加 `-mllvm -opaque-pointers` 会报
`ptr type is only supported in -opaque-pointers mode` / `expected type`；
`build_native_release.py` 的宿主平台校验在 FreeBSD 上会拒绝 `--platform linux-x64`，
T-1249/T-1260 均在构建命令入口把 `platform.system()` 临时置为 `linux` 后调用同一脚本，
不修改脚本的平台守卫。构建与运行均 `env -u LD_LIBRARY_PATH`，避免宿主注入的
libstdc++（缺 `GLIBCXX_3.4.29/30`）让 clang 15 起不来。

## 2. 构建命令与结果（T-1274/T-1279 修复后，2026-12-24）

```bash
cd lightharness
env -u LD_LIBRARY_PATH \
  LIGHT_MERGE=/home/skywalk/dswork/light \
  LIGHT_CLANG=/home/skywalk/.hive/t1249-cache/wrappers/clang15-ir-opaque.sh \
  PYTHONIOENCODING=utf-8 \
  python scripts/build_native_release.py --build --platform linux-x64 \
    --out-dir <out-dir> --json
# 门禁 tests/unit/test_native_platform_linux.py::built 复用同一命令，产物落共享缓存
```

- 退出码 `0`；`build_time_seconds = 264.03`；`built_at = 2026-12-24T11:13:23Z`；
  `entry = examples/运行Web服务器.light`；`backend = light-native`；`optimize_level = 0`。
- 产物：`lightharness-linux-x64`
  - 字节数：**36296568**
  - sha256：**f79dba922d71d811bcc13400c4549c7a6ffc520256e0eac3adfbeefa18de566d**
- 发布清单：同目录 `native-release-manifest.json`（schema
  `lightharness-native-release/1`，`artifact.bytes/sha256` 与实测一致）。
- 静态资源：`webui`（11 文件 / 610529 B）、`profiles`（3 / 225 B）、`agents`（2 / 1022 B）、
  `.env.example`（634 B，sha256 `523a756f...`）、`docs/原生编译_门面适配规范.md`（38469 B）；
  `sessions/`、`data/` 预建；`secrets_bundled = false`，产物目录无 `.env`。
- 中间文件清理：Linux 产物名无 `.exe`，构建脚本清理 `.ll/.o/_runtime.o` 正常，目录无残留。
- T-1260 历史构建记录（36197832 B，sha256 `a50da3fc...`，`build_time_seconds=264.99`）保留在
  §4.3/§4.6 作为崩溃复现与根因证据；当前指纹以本节为准。

## 3. 产物指纹（fb98 Linux 兼容层实测）

| 项 | 实测值 |
| --- | --- |
| `readelf -h` | `ELF64`、`DYN (Position-Independent Executable file)`、`Advanced Micro Devices X86-64` |
| `ldd` | `linux-vdso.so.1`、`libm.so.6 => /lib/x86_64-linux-gnu/libm.so.6`、`libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6`、`/lib64/ld-linux-x86-64.so.2` |
| libpython | `ldd`/`readelf -d` 无 `libpython`；二进制中 `grep -c -a libpython` = `0` |
| sha256 复算 | `f79dba922d71d811bcc13400c4549c7a6ffc520256e0eac3adfbeefa18de566d` |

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

### 4.3 Web 服务冒烟（✅ T-1279 修复后通过）

在 `fb98` / `192.168.0.88`（FreeBSD 15.1 Linux 兼容层 Ubuntu 22.04.5 LTS）用修复后新产物
（36296568 B，sha256 `f79dba92...`）复测，复制产物目录到独立运行目录、`cwd=运行目录` 启动：

```
HARNESS_WEB_MOCK=1 HARNESS_WEB_NO_OPEN=1 HARNESS_WEB_LIFETIME=25
HARNESS_WEB_REPLY=NATIVE-MOCK-OK-1260 HARNESS_TOKEN=t1260-e2e-token
HARNESS_PORT_FILE=<运行目录>/port.txt HARNESS_HOME=<运行目录>
OPENAI_API_KEY=sk-SMOKE-SECRET-1260-DO-NOT-LEAK
```

- 端口文件就绪约 5.3 s（兼容层启动较慢；`HARNESS_WEB_LIFETIME=25` 留足请求余量）；
- `GET /api/health` → **200**，字段齐全（`status`、`version`、`native_backend`、`loop_backend`、
  `tls_backend`、`pty_mode`、`capabilities`），无 key/token；
- `GET /` → **200**（webui 首页 `<title>lightharness</title>`）；
- mock `stream=true` → **200**，含 `[DONE]` 与固定回复 `NATIVE-MOCK-OK-1260`；
- mock `stream=false` → **200**，含固定回复；
- 进程在 lifetime 到期后**自然退出 RC=0**（不再出现 SIGSEGV RC=-11）；
- 落盘：`sessions/_index.json`（191 B，1 条会话，消息数 2）与 `sessions/web_*.jsonl`
  （235 B，含 user/assistant 两条消息）；`data/` 存在；无 `OPENAI_API_KEY` 泄漏。

历史对照（T-1260 旧产物 `a50da3fcc9f09328dfaef9a1d0c3ebefe75cf6815939a6ab8b88063d357a5fc6`，修复前）在真实 Linux 内核（云主机 Ubuntu 22.04.5 LTS，
kernel 6.6.95）与 FreeBSD Linux 兼容层均复现：端口文件写出后约 0.07~0.2 s 或首批请求后
**SIGSEGV RC=-11**；3 轮实测均在 `HARNESS_WEB_LIFETIME=8` 到期前崩溃
（`sessions/_index.json` 14 B、`sessions/web_*.jsonl` 0 B），无自然退出 RC=0。
T-1274 已将根因从原猜测的 `stdlib/选择器.light::新建选择器` / `探测就绪`（selectors 路径只是崩溃点）
修正为 light 编译器 try 栈泄漏（见 §4.6）；该根因已由 light T-1279 修复。

### 4.4 在 192.168.0.88 FreeBSD Linux 兼容层复测（同产物）

同一修复后产物在 88 机直接执行（`env -u LD_LIBRARY_PATH`）：
- `--help` RC=0；`--cli version` RC=0，`artifact_dir` 正确（`/proc/self/exe`）；
- T-1279 修复后 Web 冒烟：端口文件就绪约 5.3 s，`/api/health` 200，webui 首页 200，
  mock 流式/非流式 200，进程自然退出 **RC=0**；`sessions/_index.json` 191 B、
  `sessions/web_*.jsonl` 235 B 非空；不再复现 SIGSEGV RC=-11。
- 历史：修复前同产物在 88 机约 0.07~0.2 s 后/首批请求后 RC=-11（dur 16.7 s 等），
  与真实 Linux 内核结果相互印证，排除 "仅 Linuxulator 不兼容" 的单一解释。

### 4.5 历史对照（T-1249，已随 T-1253 解除的部分）

T-1249 旧产物（bytes 36090744，sha256 `e18bcc...`）在 `组装注册表` 阶段被
`NotImplementedError: 变量持有 dict 类型的值，不能作为函数调用`（`当前目录` 名称遮蔽）
与 `生产挂载` → `_动态加载` 原生腿不可用导致的 **RC=139** 段错误阻断，端口文件未写出；
T-1253 修复后 T-1260 新产物已能写出端口文件并被 HTTP 请求命中（见 4.3），旧的
`RC=139` / `NotImplementedError` 不再复现。历史探针与源码腿对照保留为回归记录，
不再作为当前状态的通过依据。

### 4.6 T-1274 根因定位：light 编译器 try 栈泄漏（非 selectors 后端）

复现机：`fb98` / `192.168.0.88`（FreeBSD 15.1-RELEASE-p1，Linux 兼容层 Ubuntu 22.04.5 LTS，
`uname -a` 标识 `Linux fb98 7.0.11 FreeBSD 15.1-RELEASE-p1 ... x86_64`）。T-1260 在真实
Linux 内核（云主机 Ubuntu 22.04.5 LTS，Linux 6.6.95 x86_64）上的同产物复现结果一致。

**复现（T-1260 产物 `a50da3fc...`，不发任何请求）**

```bash
cd /tmp/t1274_run   # 复制 /tmp/lh_release_1260/linux-x64 的产物目录
env -u LD_LIBRARY_PATH HARNESS_WEB_MOCK=1 HARNESS_WEB_NO_OPEN=1 HARNESS_WEB_LIFETIME=8 \
  HARNESS_WEB_REPLY=NATIVE-MOCK-OK-1274 HARNESS_TOKEN=tok1274 \
  HARNESS_PORT_FILE=/tmp/t1274_run/port.txt HARNESS_HOME=/tmp/t1274_run \
  OPENAI_API_KEY=sk-SMOKE timeout 30 ./lightharness-linux-x64
# 退出码 139（128+11，SIGSEGV）
```

崩溃前原始输出 + 端口文件：

```
认证令牌来源: HARNESS_TOKEN
web 服务已启动: http://127.0.0.1:47747/?token=tok1274
# /tmp/t1274_run/port.txt = 47747
# 随后无请求即 RC=-11（139）
```

**崩溃栈与 try 栈深度（LD_PRELOAD 信号处理器 + 运行时符号，原始日志）**

```
CRASH sig=11 addr=(nil) base=0x1021000
TRY_LEVEL=15 CALL_STACK_SIZE=27
  STACK[26]=注销
  STACK[25]=探测就绪
  ...
./lightharness-linux-x64(+0x89e3e5)[...]   # _seg_f4691 选择器_注销（调用 setjmp）
./lightharness-linux-x64(+0x8a35d3)[...]   # _seg_f807 选择器.探测就绪
./lightharness-linux-x64(+0x86f332)[...]   # _coro_f738 HTTP服务端.异步接受
./lightharness-linux-x64(+0x219fee3)[...]  # dv_coro_resume
./lightharness-linux-x64(+0x219f79e)[...]  # dv_scheduler_run_event_loop
./lightharness-linux-x64(+0x21a01ba)[...]  # dv_coro_run_to_completion
...
```

`_coro_f738` / `_seg_f807` / `_seg_f4691` 的源码归属：用同一 light 编译器同参数重跑并导出
`TypedLLVMCodeGen._func_name_map`，得到 `f738=(HTTP服务端, 异步接受)`、
`f807=(选择器, 探测就绪)`、`f4691=(选择器, 注销)`（函数编号与编译进程哈希种子有关，
此映射与 T-1260 产物崩溃地址逐帧吻合）。

**带日志的运行时（仅调试构建，不入库）跟踪 `dv_try_push` / `dv_try_pop`（返回地址已符号化）**

```
TRYPUSH lvl=0->1 _coro_f738[HTTP服务端.异步接受]   # 外层 尝试
TRYPUSH lvl=1->2 _coro_f738[HTTP服务端.异步接受]   # 内层 尝试
TRYPOP  lvl=2    _coro_f738[HTTP服务端.异步接受]   # 异常路径进入 catch，弹内层
TRYPUSH lvl=1->2 _seg_f1805[文件系统.文件存在]      # 无对应 TRYPOP（泄漏 +1）
TRYPUSH lvl=2->3 _seg_f4689[选择器.注销]           # 探测就绪 内的 尝试
TRYPOP  lvl=3    _seg_f4689[选择器.注销]
...
TRYPUSH lvl=14->15 _seg_f1805[文件系统.文件存在]
TRYPUSH lvl=15->16 _seg_f4689[选择器.注销]
[TRYOVERFLOW] lvl=16 top=注销                       # dv_try_push 返回 NULL
```

每轮 accept 循环固定泄漏 1 层（`文件存在` 的 `尝试: 返回 真` 正常返回不弹 try），
15 轮后到达 `MAX_TRY_DEPTH=16`；`dv_try_push()` 返回 NULL 后生成的代码直接
`setjmp(NULL)` → `__sigsetjmp` 解引用空指针 → SIGSEGV at addr=(nil)。
调用链：`异步接受` → `是否愿等读(e)` → `是否EAGAIN` → `errno.EAGAIN` → `errno.取错误码`
→ `errno.是达尔文或BSD` → `文件存在("/proc/self/exe")` / `文件存在("/proc/version")`
（本机 `/proc/self/exe` 打开失败走 catch 弹出，`/proc/version` 打开成功走 `返回 真` 泄漏）。
Windows 走 `是视窗()` 为真的分支，不进 `/proc` 探测，因此同路径不崩溃。

**最小 `.light` 复现（不依赖 lightharness）**

```light
段落 返回在尝试里(值):
  尝试:
    返回 值
  捕获 异常 e:
    返回 假

段落 主():
  设 i 为 0
  当 i < 20:
    设 r 为 返回在尝试里(真)
    设 i 为 i + 1
  打印("OK")
  返回 0
```

```bash
env -u LD_LIBRARY_PATH LIGHT_MERGE=/home/skywalk/.hive/wt/light \
  LIGHT_CLANG=/tmp/lh_linux_t1249_cache/wrappers/clang15-ir-opaque.sh \
  python3 -c 'import sys; sys.path.insert(0,"/home/skywalk/.hive/wt/light"); \
  from src.llvm.compiler import compile_light_typed; \
  compile_light_typed("/tmp/t1274_repro/min_try_return.light", "/tmp/t1274_repro/min_try_return", optimize_level=0)'
env -u LD_LIBRARY_PATH timeout 10 /tmp/t1274_repro/min_try_return
# rc=139（SIGSEGV；__sigsetjmp ← _seg_f1 返回在尝试里 ← _seg_f2 主 ← main）
```

对照（把 `返回` 移到 `尝试` 外）同一编译器编译运行输出 `OK`、rc=0，证明缺陷只在
`尝试` 块内 `返回` 的出口。IR 铁证：`_seg_f1` 的 try 体末尾 `ret void` 之前没有
`call void @dv_try_pop()`，只有 catch 分支入口有；light 源码
`src/llvm/codegen_typed.py` 的 try 生成仅在 `not self._ends_with_terminator(stmt.try_body)`
时发射 `dv_try_pop()`，`返回` 语句本身不弹任何外层 try。

**处置（已完成）**：根因在 light-merge（`src/llvm/codegen_typed.py` 的 try/return 出口，
以及运行时 `dv_try_push()` 返回 NULL 后 codegen 仍直接 `setjmp` 的健壮性），已由 light 仓
T-1279 修复并合入 light main `ced4c2c42`：codegen 维护词法活跃 try/with 帧栈 `_try_frames`，
`返回` / `跳出` / `继续` 离开 `尝试` 块时按活跃帧补发 `dv_try_pop`；`dv_try_push()` 返回 NULL
时改走可诊断溢出出口（写 stderr 并 `exit(1)`），不再生成 `setjmp(NULL)`；`MAX_TRY_DEPTH=16` 不变。
light 回归 `tests/unit/test_native_try_return_unwind.py` 7 passed；T-1279 修复后本仓最小复现
`返回` 在 `尝试` 内 20 次循环 rc=0 输出 `OK`（原 xfail 门禁转为通过），未在 lightharness 内做越界绕过。

### 4.7 T-1322 原生 HTTP 并发连接恢复（Windows 真原生实测；Linux 复跑待补）

T-1321 修复原生协程调度公平性与 `创建任务` 句柄 `done()` 后，T-1322 在
`stdlib/HTTP服务端.light::处理循环` 移除了 `原生运行时() != 真` 串行兜底：
原生腿与 Python 腿统一每连接 `创建任务(处理连接(...))`，并用循环内局部
`活动任务表` 按 `非 任务.done()` 裁剪（避免原生协程形参/属性克隆导致临时表与裁剪表脱节）；
`并发模式=假` 仍保留为串行反跑开关。同步修复 `构造分块` 的十六进制长度：
原生腿内建 `hex(14)` 返回大写 `"E"` 且无 `0x` 前缀（源腿为 `"0xe"`），原 `hex(n)[2:]`
在原生腿得到空串 → chunk size 缺失、SSE 分片断流；改用双腿一致的
`数值转十六进制小写` 后标准 chunked 解码通过。

真原生编译/原生产物真跑（Windows 本机，`HARNESS_NATIVE_RUNTIME=1`）：
`python -m pytest -q tests/unit/test_native_http_concurrency.py` → **5 passed**。
时序证据（`-n 0 -s`）：2 个 `/slow`（1.2s）期间 health=0.019s、chat=0.118s、
慢请求耗时 1.257s、重叠窗 0.819s；16 并发短请求全部 200 且总耗时 0.153s；
SSE 首帧 0.000s、首末间隔 0.516s、流期间 health=0.025s；客户端中途断开后
后续 21 请求全 200、`rc=0`、12 轮原生 `done()` 裁剪探针裁剪后存活 1；串行反跑开关
`T1322_SERIAL=1` 下 slow=1.219s 时 health 被阻塞 0.985s（峰值=1）。
回归：`tests/test_HTTP分块十六进制.py`、`tests/test_流式推流接线契约.py`、
`tests/unit/test_native_gate0_vertical.py`、`tests/unit/test_native_event_loop_core.py`
共 27 passed / 1 xpassed。Linux 原生产物复跑（fb98/真实 Linux 内核）尚未在本卡执行，
口径仍以同门禁在 Linux 上复跑通过后为准。

## 5. 机器可读证据

<!-- NATIVE_LINUX_EVIDENCE_BEGIN -->
```json
{
  "linux-x64": {
    "artifact": "lightharness-linux-x64",
    "file": "ELF64 LSB pie executable, x86-64 (readelf -h: DYN/PIE, Advanced Micro Devices X86-64)",
    "bytes": 36296568,
    "sha256": "f79dba922d71d811bcc13400c4549c7a6ffc520256e0eac3adfbeefa18de566d",
    "ldd": [
      "linux-vdso.so.1 (0x00007ffe22f93000)",
      "libm.so.6 => /lib/x86_64-linux-gnu/libm.so.6 (0x00007fdafeb9b000)",
      "libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007fdafe972000)",
      "/lib64/ld-linux-x86-64.so.2 (0x00007fdb011bb000)"
    ],
    "help_rc": 0,
    "cli_version_rc": 0,
    "artifact_dir_via_proc_self_exe": "/home/skywalk/.hive/t1249-cache/rel_97588d65c0e66a97fced",
    "web_port_file_written": true,
    "web_health_rc": 200,
    "web_root_rc": 200,
    "web_stream_rc": 200,
    "web_nonstream_rc": 200,
    "web_rc": 0,
    "sessions_index_bytes": 191,
    "sessions_jsonl_bytes": 235,
    "post_fix_machine": "fb98/192.168.0.88 FreeBSD 15.1-RELEASE-p1 Linux compat Ubuntu 22.04.5 LTS",
    "real_linux_kernel_retest": "历史 T-1260 旧产物复现：Ubuntu 22.04.5 LTS / Linux 6.6.95 x86_64 (vm)",
    "t1274_repro_machine": "fb98/192.168.0.88 FreeBSD 15.1-RELEASE-p1 Linux compat Ubuntu 22.04.5 LTS",
    "t1274_try_level_at_crash": 15,
    "t1274_min_repro_rc_before_fix": -11,
    "t1279_min_repro_rc": 0,
    "t1274_root_cause": "light 编译器 codegen 在 尝试 块内 返回 时未发射 dv_try_pop，全局 try 栈每轮泄漏 1 层（文件系统.文件存在 经 errno.是达尔文或BSD 在 accept 循环被调用）；try 栈深度累积到 15 后 dv_try_push() 返回 NULL，setjmp(NULL) SIGSEGV。根因在 light-merge，已由 T-1279 修复",
    "t1279_fix": "light 仓 T-1279（合入 main ced4c2c42）：_try_frames 跟踪词法活跃 try/with 帧，返回/跳出/继续 出口补 dv_try_pop；dv_try_push() 返回 NULL 时写 stderr 诊断并 exit(1)，不再 setjmp(NULL)；MAX_TRY_DEPTH=16 不变",
    "smoke_status": "pass",
    "blocker": "发布仍 blocked：未签名（GPG 分离签名 pending）/真实 LLM API 验收 pending；T-1274 根因（light 编译器 尝试 内 返回 不发 dv_try_pop 致 SIGSEGV RC=-11）已由 light T-1279 修复并验证，不再阻断 Web E2E"
  }
}
```
<!-- NATIVE_LINUX_EVIDENCE_END -->

## 6. 未完成项（blocked）

- **Linux 原生 Web 启动崩溃已解（T-1274 定位，light T-1279 修复）**：修复后新产物
  （36296568 B，sha256 `f79dba92...`）在 fb98 Linux 兼容层复测 Web mock E2E 全链路通过、
  自然退出 RC=0，最小 try/return 复现 rc=0；旧 T-1260 产物的 SIGSEGV RC=-11 证据与根因
  记录保留在 §4.3/§4.6 作为历史。
- **会话消息内容 0 字节**：T-1260 旧产物 `sessions/web_*.jsonl` 为 0 B、`_index.json` 为空
  （与 Windows 同族，原生值语义）；已随 T-1275（并合入本分支）修复，Linux 复测
  `sessions/_index.json` 191 B、`sessions/web_*.jsonl` 235 B 非空。
- **未签名**：Linux 目前只有 SHA-256，GPG 分离签名 pending（无密钥）；不伪造签名。
- **真实 LLM API 验收 pending**：本机仍无真实 API key，不伪报已验证真实外部模型链路；
  T-1320 已移除 `HARNESS_WEB_MOCK=1` 轻量绕过依赖并在 Windows 原生 EXE 以本地 stub 验证
  完整预设注册表/工具闭包、非流式/流式、preset 切换与 session 落盘，Linux 原生产物侧
  同一门禁（`tests/unit/test_native_real_model_dialog.py`，本地 stub 不访问外网）待实机复测。
- **T-1322 原生 HTTP 并发门禁 Linux 侧复跑 pending**：Windows 真原生编译/运行已 5 passed
  （并发/SSE/断开/裁剪/串行反跑，见 §4.7），Linux 原生产物尚未重跑；另：原生协程形参按值
  克隆（T-1321 已知语义边界），服务端字段计数/`停止()` 跨协程对象不共享，本卡未改 light 源码，
  测试改用模块级全局观测；后续如需原生完整可观测计数应另开 light 运行时卡。
- 发布状态仍 **blocked**：未签名/未公证/真实 LLM API pending；本记录不把源码腿结果冒充原生产物，
  也不把 x64 产物冒充其它架构；不伪报通过。
