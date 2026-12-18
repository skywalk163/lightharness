# 原生编译 Gate 0 模块级竖切报告（T-0929）

日期：2026-12-16
仓库：`lightharness`（base `main` = `ae68bf5`）
编译器：兄弟仓 `light-merge`（光明编译器 v0.4.4，`src/llvm/codegen_typed.py`，Python 3.13.14）
范围：`native_stubs/gate0/`、`tests/unit/test_native_gate0_vertical.py`、本文件（未修改 `src/`、`stdlib/`、`scripts/ci/` 或 `light-merge`）。

## 1. 结论（Go / No-Go）

**结论：No-Go（止损根因已定位，未通过 Gate 0）。**

> **最新复跑更新（2026-12-17，修复后）**：结论升级为 **Go**。7 对象全部原生编译
> OK，`最小驱动.light` 真跑通过：`ECHO_COUNT=4`、
> `ECHO_FIRST=[200, "echo:GET:/echo:0"]`、`SSE_STATUS=200`、`SSE_FRAMES=3`。
> 详见 **§11「修复后复跑（Go）」**。

> **复跑更新（2026-12-17，T-0972）**：结论仍为 **No-Go**。使用 light 提交
> `dbe738718e0ff574c5a1cad9ac6a6df5325902cd`（T-0971；`task/T-0971` 分支，
> light `main` 仍为 `b237f6cb` 尚未合入）复跑后，T-0958 的 elif 生成点预扫阻塞
> 已解除：`流式` 原生编译 OK（779264 字节），elif 最小复现编译并真跑输出
> `零`/`一`，`最小复现_类内生成` 真跑 `BYTES=2`，端口探针 `PORT=49777`/
> `IS_INT=真`，codecs/ssl 冒烟通过。剩余阻塞前移到下一编译单点：
> `最小驱动.light` 编译期报 `NotImplementedError: 未定义的段落：并发等待`
> （原生 typed 后端未映射 `并发等待`）；临时旁路探针另暴露同步 `主` 中 `等待`
> 不驱动协程与运行期 `0xC0000374` 堆损坏。精确矩阵、证据与下一步见 **§10「复跑（T-0972）」**。

- `选择器.light` 与 `HTTP服务端.light` 在 Gate 0 显式搜索路径下**可以原生编译**；Gate 0 专用 `ssl.light` / `codecs.light` 最小纯光明桩也可各自原生编译。
- **`stdlib/流式.light` 原生编译失败**，稳定止损于原生后端的语句缺口：类方法内的 `生成`（YieldStmt）不被支持。最小驱动依赖 `流式`，同样在编译阶段被同一根因阻断；因此无法产出回环路由 / SSE / 并发回声的可运行输出。
- 另有第二层阻塞（即使修掉生成器仍会挡住）：`流式.light` / `HTTP服务端.light` 使用 Python 风格 socket 对象方法（`socket.socket(...)`、`.setsockopt`、`.getsockname`、`.settimeout`、`.connect(tuple)`、`.sendall`、`.setblocking`），而原生 `socket.light` 门面只暴露 fd 级内建函数；`HTTP服务端` 虽能编译，但 `getsockname()`/`setsockopt()` 落成通用 `dv_call_method`，原生探针运行 `端口()` 返回 `空`，无法完成真实监听端口流程。
- 第三个边界：`流式.light` 使用 `codecs.getincrementaldecoder("utf-8")()` 链式“工厂返回可调用对象再调用”，原生后端当前既不支持链式调用解析，也不支持变量持有可调用对象（返回的类值被按字符串处理）——纯光明 `codecs` 最小桩无法在不改编译器/调用点的前提下覆盖该调用形态。

按 T-0929 止损线：「2 个会话内不通过 → 复议 D1，回退「Nuitka 混合方案」」。当前为第 1 次会话尝试，建议下一会话如仍不能在允许路径内解除上述根因，则启动 D1 复议并按 Nuitka 混合方案回退；本报告给出根因、最小复现与完整命令输出。

## 2. 显式搜索路径与隔离边界

编译入口：`light-merge` 的 `src.llvm.compiler.compile_light_typed(source, out, optimize_level=0, search_paths=[...])`（`light compile` CLI 不暴露 `--search-path`，因此由 `native_stubs/dual_track.py` 的 `compile_native_light` 显式传入）。

Gate 0 显式搜索路径（仅以下三项，顺序固定）：

```text
1. G:\dswork\duan-light-merge\lightharness\native_stubs\gate0   # Gate0 专用 ssl/codecs 最小桩
2. G:\dswork\duan-light-merge\lightharness\stdlib               # 选择器/流式/HTTP服务端 及其直接依赖
3. G:\dswork\duan-light-merge\light-merge\stdlib                 # light-merge 纯光明门面（socket/selectors/errno/time/sys）
```

- 不包含 `native_stubs/` 根目录（批 0 桩目录），不引入 `沙箱统一` / `沙箱探测` / `进程树` 等批 0 或批 A 模块。
- 不经过完整入口闭包，不依赖 T-0928 / 批 A。
- 三模块直接导入白名单（测试 `test_gate0_search_paths_isolated_from_batch0` 断言）：
  - `stdlib/选择器.light`: `selectors, ssl, errno, time`
  - `stdlib/流式.light`: `socket, ssl, sys, codecs, time, 选择器`
  - `stdlib/HTTP服务端.light`: `socket, sys, time, 选择器`

## 3. Gate 0 最小桩（native_stubs/gate0/）

| 文件 | 覆盖范围（诚实声明） | 边界 / 显式失败 |
| --- | --- | --- |
| `native_stubs/gate0/ssl.light` | `SSLWantReadError` / `SSLWantWriteError` / `TLS不支持错误` 异常类；`CERT_NONE()`、`CERT_REQUIRED()`；`create_default_context()` 返回 `SSL上下文`（`check_hostname`/`verify_mode` 属性） | **仅覆盖回环明文**：`load_verify_locations()` / `wrap_socket()` 一律抛 `TLS不支持错误`，不伪装 TLS 成功；零 Python 导入 |
| `native_stubs/gate0/codecs.light` | `增量解码器`（持字节缓冲的 UTF-8 增量 decode，不完整多字节保留缓冲）；`getincrementaldecoder(编码)` 返回 `增量解码器` | 仅覆盖回环明文 UTF-8；零 Python 导入。注：`流式.light` 的链式调用形态 `codecs.getincrementaldecoder("utf-8")()` 在当前原生后端不能完成调用（见 §5.3） |

两桩逐模块真编译通过（`search_paths=[native_stubs/gate0, light-merge/stdlib]`）：

```text
OK  gate0/ssl      452096 bytes
OK  gate0/codecs   452096 bytes
```

最小桩运行冒烟（编译执行 `从 codecs 导入 增量解码器` + `导入 ssl` 片段）：

```text
OK G:\t\gate0new\stubsmoke2.exe
DEC=hi
CTX=真
exit=0
```

（`ssl.CERT_NONE` 作为模块属性读取在原生后端当前为空值，回环明文路径不依赖它；若走 TLS 分支会由 `wrap_socket()` 显式抛错。）

## 4. 三模块 + 最小驱动编译矩阵（真实命令与输出）

复跑命令（Python 驱动，等价测试内 `_compile_outcome`）：

```powershell
$env:TMP='G:\t'; $env:TEMP='G:\t'
$env:PYTHONPATH='G:\dswork\duan-light-merge\light-merge'
python -c @'
from src.llvm.compiler import compile_light_typed
import os
repo=r"G:\dswork\duan-light-merge\lightharness"; lm=r"G:\dswork\duan-light-merge\light-merge\stdlib"
sp=[repo+r"\native_stubs\gate0", repo+r"\stdlib", lm]
items=[("gate0/ssl",repo+r"\native_stubs\gate0\ssl.light"),("gate0/codecs",repo+r"\native_stubs\gate0\codecs.light"),
       ("选择器",repo+r"\stdlib\选择器.light"),("HTTP服务端",repo+r"\stdlib\HTTP服务端.light"),
       ("流式",repo+r"\stdlib\流式.light"),("最小复现_类内生成",repo+r"\native_stubs\gate0\最小复现_类内生成.light"),
       ("最小驱动",repo+r"\native_stubs\gate0\最小驱动.light")]
for name,src in items:
    out=rf"G:\t\gate0ev\{name.replace('/','_')}.exe"
    try:
        r=compile_light_typed(src,out,optimize_level=0,search_paths=sp)
        print(f"OK\t{name}\t{os.path.getsize(r)}")
    except Exception as e:
        print(f"FAIL\t{name}\t{type(e).__name__}\t{str(e).splitlines()[0]}")
'@
```

实际输出：

```text
OK	gate0/ssl	452096
OK	gate0/codecs	452096
OK	选择器	563200
OK	HTTP服务端	781312
FAIL	流式	NotImplementedError	原生后端暂不支持语句类型「YieldStmt」（源码行 未知（适配层未保留行号））：`生成` 只能用在段落体内，该段落会被编译为生成器；此处没有消费者。原生后端暂不支持，请用转译后端（python -m cli.light_unified run）
FAIL	最小复现_类内生成	NotImplementedError	原生后端暂不支持语句类型「YieldStmt」（源码行 未知（适配层未保留行号））：`生成` 只能用在段落体内，该段落会被编译为生成器；此处没有消费者。原生后端暂不支持，请用转译后端（python -m cli.light_unified run）
FAIL	最小驱动	NotImplementedError	原生后端暂不支持语句类型「YieldStmt」（源码行 未知（适配层未保留行号））：`生成` 只能用在段落体内，该段落会被编译为生成器；此处没有消费者。原生后端暂不支持，请用转译后端（python -m cli.light_unified run）
```

产物确认：`选择器`、`HTTP服务端` 已生成可执行文件（563200 / 781312 字节）；`流式`、`最小复现_类内生成`、`最小驱动` 未生成产物。

## 5. 止损根因与最小复现

### 5.1 根因一（阻断三模块编译）：原生后端不支持类方法内的 `生成`（YieldStmt）

- 失败源码：`stdlib/流式.light` 的类 `HTTP客户端` 内多个方法含 `生成`：`read_body()`（第 128 行起）、`按行读取()`（第 154 行起）、`读分块()`（第 234 行起）、`协程读体()` / `协程按行读取()`（异步生成，约第 404/424 行起）。
- 编译器路径：`light-merge/src/llvm/codegen_typed.py`
  - 普通段落路径会检测生成器并做状态机转换；
  - 但类方法 `_gen_typed_method`（约第 9606 行起）直接逐语句生成方法体，**没有调用生成器转换**；方法体里的 `YieldStmt` 落到 `_gen_typed_yield` 的消费者检查（`_gen_entry_insert_idx` 为空），抛出：

```text
NotImplementedError: 原生后端暂不支持语句类型「YieldStmt」（源码行 未知（适配层未保留行号））：`生成` 只能用在段落体内，该段落会被编译为生成器；此处没有消费者。原生后端暂不支持，请用转译后端（python -m cli.light_unified run）
```

- 最小复现文件：`native_stubs/gate0/最小复现_类内生成.light`（只含一个类方法内 `生成 b"a"` / `生成 b"b"`，不导入流式/选择器等任何模块），同样报上述错误（见 §4 矩阵），证明阻塞独立于业务模块细节，确属原生后端类方法生成器支持缺口。

### 5.2 根因二（即使生成器修好仍阻断真跑）：socket 对象方法 API 与原生 socket 门面不匹配

- `HTTP服务端.light` 构造器直接调用 Python 风格对象 API：
  ```text
  socket.socket(socket.AF_INET, socket.SOCK_STREAM)
  己.监听套接字.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
  己.监听套接字.bind((绑定地址, 端口))
  己.监听套接字.listen(64)
  己.监听套接字.setblocking(假)
  ... getsockname() / accept() / recv() / send() ...
  ```
- 原生 `light-merge/stdlib/socket.light` 只暴露 fd 级函数门面（`socket_create`/`bind`/`listen`/`accept`/`set_nonblocking`/`get_peer_addr`），**无** `setsockopt`/`getsockname`/对象方法；`流式.light` 还使用 `settimeout`/`connect(tuple)`/`sendall`/`setblocking`。
- 证据：`HTTP服务端` 能编译，但 `setsockopt`/`getsockname` 在 IR 中落为通用 `dv_call_method`（字符串 `"setsockopt"` / `"getsockname"`），运行时返回空。最小探针（`G:\t\gate0\probe.light`，仅 `新建 HTTP服务端(处理器, 5.0)` 后打印 `服务.端口()`）：

```text
OK G:\t\gate0ev\probe.exe
PORT=空
exit=0
```

`端口()` 内部 `监听套接字.getsockname()` 返回空，无法取内核分配端口，后续监听/回环路由/SSE/并发回声自然无法成立。要打通需在编译器补 socket 对象方法映射，或把 `stdlib/流式.light`、`stdlib/HTTP服务端.light` 改写为 fd 风格门面调用——两者均不在 T-0929 允许修改路径内。

### 5.3 根因三（codecs 桩调用形态）：链式工厂调用 / 可调用值返回不受支持

- `stdlib/流式.light` 第 155 行等处写法：`设 解码器 为 codecs.getincrementaldecoder("utf-8")()`。
- 原生后端对链式属性调用后立刻再调用解析失败：

```text
NotImplementedError: 未定义的段落：FunctionCall(... name=PropertyAccess(... obj=Identifier(name='codecs'), property_name='getincrementaldecoder'), ...)
```

- 拆成两步 `设 f 为 codecs.getincrementaldecoder(...); 设 d 为 f()` 可过编译，但运行时报：

```text
未捕获的异常: NotImplementedError: 变量持有 str 类型的值，不能作为函数调用（需要函数/段）
```

- 即当前纯光明 `codecs.light` 桩只能提供编译级 `getincrementaldecoder` 段落与可实例化的 `增量解码器` 类；无法在不修改 `流式.light` 调用写法的前提下模拟 Python `getincrementaldecoder(...)()` 的工厂返回可调用对象语义。

## 6. 最小驱动与回环运行输出状态

`native_stubs/gate0/最小驱动.light` 已按目标形态落盘：

- 单路由：处理器对非 `/sse` 请求返回 `echo:<方法>:<路径>:<体长>`；
- SSE 回环：`/sse` 走 `HTTP服务端` chunked 流响应（`流发送` 推 `data: 1` / `data: 2` / `data: [DONE]`），客户端用 `流式.HTTP客户端.按行读取()` 回环读取；
- 并发回声：`创建任务` + `并发等待` 同时发 4 个 `GET /echo`，校验全部回显；
- 全程 127.0.0.1 明文，不启用 TLS。

**运行输出：无（止损）**。原因：最小驱动 `从 流式 导入 HTTP客户端`，在编译阶段即被 §5.1 的 `YieldStmt` 缺口拒绝（见 §4 编译矩阵最后一行）；按任务书「或止损根因 + 最小复现」交付本报告与最小复现文件。

## 7. 进入 Go 所需的最小解除项（供 D1 复议参考）

1. `light-merge` 原生后端 `_gen_typed_method` 支持类方法/类内异步方法内的 `生成`（生成器/异步生成器状态机），或允许 T-0929 范围内改写 `stdlib/流式.light` 的生成器方法（当前禁止改 `stdlib/`）。
2. 原生 socket 层支持对象风格方法（`setsockopt` / `getsockname` / `settimeout` / `connect(tuple)` / `sendall` / `setblocking`），或允许改写 `流式.light` / `HTTP服务端.light` 为原生 fd 门面。
3. `codecs.getincrementaldecoder(...)()` 工厂返回可调用对象语义（或允许改 `流式.light` 第 155/425 行为显式构造）。

若下一会话仍无法在不越界（不改 `light-merge`、不改 `stdlib/`、不引入批 A）的前提下消除以上根因，按 T-0929 止损线复议 D1：回退「Nuitka 混合方案」（核心 HTTP/LLM 链路保留 Python 经 Nuitka onefile 8.2MB 形态；已改模块维持原生可编；批 B 攻坚停止）。

## 8. 测试入库与验证命令

```powershell
$env:TMP='G:\t'; $env:TEMP='G:\t'
python -m pytest -q tests/unit/test_native_gate0_vertical.py
```

测试覆盖：

- `test_gate0_stub_pure_light_and_compiles[ssl/codecs]`：Gate 0 桩零导入、纯光明、各自真编译；
- `test_gate0_search_paths_isolated_from_batch0`：显式路径仅 Gate0 桩 + stdlib + light-merge 门面，导入白名单且不含批 0 模块；
- `test_gate0_compile_matrix_and_stop_loss_root_cause`：`选择器`/`HTTP服务端` 编译 OK；`流式`、`最小复现_类内生成`、`最小驱动` 均因 `YieldStmt/生成/原生后端暂不支持` 失败（同一根因）；
- `test_gate0_ssl_codecs_stub_runtime_smoke`：最小桩原生执行冒烟 `DEC=hi` / `CTX=真`；
- `test_gate0_report_exists_and_declares_no_go`：本报告存在且记录 No-Go 与根因。

结果：`6 passed`（见收尾回报）。
## 9. 复跑（T-0958）

日期：2026-12-17（本机 macOS，等价复跑命令按本机路径执行；Windows 路径口径同 §4/§8）。

### 9.1 基线确认与范围

- 编译器兄弟仓：`light-merge` 等价 checkout（本机 `light` 仓 `origin/main` worktree），HEAD
  `b237f6cbedb1692bebc136e17cf4237ff9995c75`（T-0957）；已包含四项编译器修复合入提交：
  - T-0954 `4a7cf7a0`（类方法/异步方法内 `生成` 支持：生成器状态机）
  - T-0955 `b3ae4aa4`（socket/selectors 对象式方法与模块属性零参段求值）
  - T-0956 `293c4dbf`（可调用值/一等类值/链式工厂调用 `codecs.getincrementaldecoder("utf-8")()`）
  - T-0957 `b237f6cb`（裸名内建 `查找子串`/`最后索引`/`随机整数` + 本地异常类 `父.构造(消息)`）
- lightharness 本卡工作树 base `main` = `5d22eea03f8b0ce8162e4a2bf94bd78588dde6ab`；
  只改 `docs/native_gate0_report.md` 与 `tests/unit/test_native_gate0_vertical.py`；
  `native_stubs/gate0/*.light`（含 `ssl.light`/`codecs.light`）不改，见 §9.4。
- 复跑命令（本机等价；显式指定 `LIGHT_MERGE` 指向含四项修复的编译器 checkout）：

```bash
LIGHT_MERGE=/Users/skywalk/dswork/light-merge \
PATH=/tmp/hive955/clangbin:/tmp/hive954/bin:$PATH \
LIGHT_CLANG=/tmp/hive954/clang-shim PYTHONPATH=src \
python3.12 -m pytest -q tests/unit/test_native_gate0_vertical.py
```

### 9.2 7 对象编译矩阵（显式搜索路径：gate0 → lightharness/stdlib → light-merge/stdlib）

```text
OK	gate0/ssl	263912
OK	gate0/codecs	263680
OK	选择器	366512
OK	HTTP服务端	584496
FAIL	流式	RuntimeError	生成器「HTTP客户端.按行读取」第 2 个 `生成` 超出预扫到的 1 个恢复点——预扫与发射走了不同的分支遍历，状态机编号已不可信
OK	最小复现_类内生成	247264
FAIL	最小驱动	RuntimeError	生成器「HTTP客户端.按行读取」第 2 个 `生成` 超出预扫到的 1 个恢复点——预扫与发射走了不同的分支遍历，状态机编号已不可信
```

对比 T-0929 基线：`流式`/`最小复现`/`最小驱动` 不再报 `YieldStmt` 或「未定义的段落」；
`最小复现_类内生成` 已从 FAIL 转为 OK；`流式` 与依赖它的 `最小驱动` 现在命中一个新的、
更靠后的编译期单点（见 §9.5）。编译产物未生成项：`流式`、`最小驱动`（仅此两项）。

### 9.3 真跑输出（编译通过的竖切证据）

1. `最小复现_类内生成.exe`（T-0954 证据）：

```text
rc=0
BYTES=2
```

2. `HTTP服务端` 端口探针（临时源：`新建 HTTP服务端(空, 5.0, "127.0.0.1", 0)` → `服务.端口()`，
   T-0955 证据；不再落 `dv_call_method` 返回空）：

```text
rc=0
PORT=56264
IS_INT=真
```

3. Gate0 `codecs`/`ssl` 桩真跑冒烟（T-0955/T-0956/T-0957 证据）：

```text
rc=0
CHAIN=你好     # codecs.getincrementaldecoder("utf-8")() 链式构造 + UTF-8 decode
SPLIT=hi       # 设 f 为 codecs.getincrementaldecoder; f("utf-8")() 拆步调用
CERT=0         # ssl.CERT_NONE 模块零参段属性读取不再为空
MODE=2         # ssl.CERT_REQUIRED()
CTX=真         # ssl.create_default_context() 返回非空对象
```

说明：`流式` 与 `最小驱动` 仍在**编译阶段**被 §9.5 单点阻断，因此最小驱动的回环明文运行
（`ECHO_COUNT=4`/`ECHO_FIRST`/`SSE_STATUS=200`/`SSE_FRAMES>=3`）本轮尚不能执行，未伪造
或跳过；原 T-0929 的三根因（YieldStmt / socket 对象方法 / codecs 链式与可调用值）已分别
由 T-0954/T-0955/T-0956/T-0957 解除并由上述真跑输出验证。本机与 Windows 差异：`sockets`
句柄/选择器实现按 POSIX 路径工作，端口探针取到内核分配端口 `56264`（每次运行为随机空闲端口）。

### 9.4 Gate0 桩调整说明（native_stubs/gate0/ssl.light、codecs.light）

本轮**未修改** `native_stubs/gate0/` 下任何桩文件（`ssl.light`、`codecs.light` 保持基线；
曾试加 `SSL上下文.初始化()`，因不在本卡允许路径已回退，且冒烟仅断言 `CTX=真` 不依赖字段
默认值）。已登记的已知边界：原生腿类字段默认值当前不会自动写入 `新建` 实例（T-0954/T-0956
边界，默认值需在 `初始化` 设置）；因此 Gate0 `SSL上下文` 经 `create_default_context()`
构造后 `check_hostname`/`verify_mode` 若在原生运行时读取会依赖后续卡补齐，这不是当前
Gate0 竖切的编译阻塞。`load_verify_locations`/`wrap_socket` 仍显式抛 `TLS不支持错误`。

### 9.5 当前剩余阻塞（精确根因、归属与下一步）

- 失败对象：`stdlib/流式.light`（首报方法 `HTTP客户端.按行读取`，源码约第 154–197 行）；
  `native_stubs/gate0/最小驱动.light` 因 `从 流式 导入 HTTP客户端` 被同一错误连带阻断。
- 错误类型/文本：

```text
RuntimeError: 生成器「HTTP客户端.按行读取」第 2 个 `生成` 超出预扫到的 1 个恢复点——
预扫与发射走了不同的分支遍历，状态机编号已不可信
```

- 精确根因（编译器/light-merge，非运行时、非 lightharness 业务）：
  - `_gen_typed_yield` 的恢复标签数来自发射前预扫 `_段内生成点`（`src/llvm/codegen_typed.py`
    `codegen_typed.py:7269`），而预扫靠 `_iter_ast_children`（同文件 `:7238`）遍历 AST；
  - `_iter_ast_children` 对 list 字段只 yield「元素本身是 dataclass」的直接节点
    （`if is_dataclass(x): yield x`），**不下探嵌套 list**；
  - `IfStatement` 的 `elseif_bodies` 字段类型是 `List[List[ASTNode]]`（`src/ast_nodes.py:471`），
    元素是 list 而非 dataclass，于是 `否则 如果 ...:` 分支体内的 `生成` 在预扫中被跳过；
  - `按行读取` 的 `如果 字符 == "\n": 生成 行 ... 否则 如果 字符 == "\r": 生成 行 ...`
    因此预扫只数到 then 分支 1 个恢复点；实际发射遍历 `elseif_bodies` 生成第 2 个 `生成`
    时，在 `_gen_typed_yield`（`:9299-9303`）触发上述 RuntimeError。
  - 该缺陷位于 `_段内生成点`/`_iter_ast_children` 公共路径，模块级 `_gen_generator_segment`、
    类方法 `_gen_generator_method` 以及异步生成器同样受影响。
- 最小复现（已加入测试 `test_gate0_elseif_generator_prescan_minimal_repro`，临时文件）：
  类方法内循环中写 `如果 x == 0: 生成 "零"` + `否则 如果 x == 1: 生成 "一"`，同样报
  `生成器「盒.取」第 2 个 生成 超出预扫到的 1 个恢复点`；无需导入 流式/选择器/任何业务模块。
- 根因归属：**light-merge 编译器**（`src/llvm/codegen_typed.py` 的 AST 子节点遍历/生成点预扫）。
  T-0958 允许路径仅 lightharness（docs/tests/gate0 桩），不可改 light-merge 或 stdlib 业务代码。
- 建议下一张卡（不发布，仅建议）：仓库 `light-merge`，id 建议 T-0959；
  - paths：`src/llvm/codegen_typed.py`、`tests/test_llvm_typed_yield_method.py`（补 elif
    分支 `生成` 的类方法/模块级生成器用例）、`docs/原生腿能力边界.md`；
  - 修复：`_段内生成点` 改为显式递归遍历嵌套列表（或 `_iter_ast_children` 对 list 元素
    递归展开，同时保持 `TryStatement.catch_body/catch_clauses` 去重与嵌套段落/类跳过），
    确保预扫生成点数 == 发射生成点数；加 `否则 如果` 多分支 `生成` 回归测试；完成后交回
    lightharness 复跑 T-0958 矩阵并可执行最小驱动回环（`ECHO_COUNT=4`、SSE 帧数等）。

### 9.6 本轮结论

**No-Go（编译矩阵未全通过；阻塞已从 T-0929 的三根因收敛为编译器单个 elif 生成点预扫缺口）。**

- 编译已解除（实测证据）：Gate0 `ssl`/`codecs` 桩、`选择器`、`HTTP服务端`、
  `最小复现_类内生成` 均原生编译 OK；`最小复现` 真跑 `BYTES=2`；端口探针 `PORT=56264`；
  codecs 链式/拆步调用与 `ssl.CERT_NONE` 冒烟真跑通过。
- 仍阻塞（编译期）：`流式` 与 `最小驱动` 被 §9.5 单点阻断，最小驱动运行阶段尚未开始
  （非运行期阻塞）；待 light-merge 修复 elif 生成点预扫后重跑本报告矩阵，若全部编译通过再按
  T-0958 步骤 2 执行最小驱动回环并裁定 Go/No-Go。
- 未发布/改动任何 Hive 批 A 卡片；未修改 `src/`、`stdlib/` 业务逻辑；未伪造或跳过失败断
  言（测试如实断言当前 5 OK + 2 FAIL 与精确 RuntimeError 文案）。

## 10. 复跑（T-0972）

日期：2026-12-17（Windows 本地，PowerShell 7.6.4 + light-merge venv Python；
短 TMP/TEMP `G:\t`）。

### 10.1 基线确认与复跑命令

- 编译器仓 `light`：本地 `G:\dswork\duan-light-merge\light-merge` 的
  `main`/`refs/remotes/origin/main` 仍为 `b237f6cbedb1692bebc136e17cf4237ff9995c75`
  （T-0957），**尚未合入 T-0971**；T-0971 提交在分支 `task/T-0971`
  （已推 origin/gitea/github/gitcode），commit
  `dbe738718e0ff574c5a1cad9ac6a6df5325902cd`。
- 本次复跑将 `LIGHT_MERGE` 显式指向该 T-0971 提交的 detached worktree
  `G:\t\light_T0971`（`HEAD dbe738718`），未修改 light-merge 业务代码；
  搜索路径仍固定为 `[native_stubs/gate0, lightharness/stdlib, light-merge/stdlib]`。
- lightharness 工作树 base `main` = `e88344c`（T-0958）；只改 `docs/native_gate0_report.md`
  与 `tests/unit/test_native_gate0_vertical.py`，未改 `native_stubs/gate0/*.light`。
- 复跑命令：

```powershell
$env:TMP='G:\t'; $env:TEMP='G:\t'
$env:LIGHT_MERGE='G:\t\light_T0971'
python -m pytest -q tests/unit/test_native_gate0_vertical.py
```

### 10.2 7 对象编译矩阵（同 §4/§9 口径）

```text
OK	gate0/ssl	466432
OK	gate0/codecs	467456
OK	选择器	574976
OK	HTTP服务端	792064
OK	流式	779264
OK	最小复现_类内生成	462336
FAIL	最小驱动	NotImplementedError	未定义的段落：并发等待（源码行 未知（适配层未保留行号））。本模块已定义：AF_INET, AF_INET6, CERT_NONE, CERT_REQUIRED, DefaultSelector, EACCES, EADDRINUSE, EAGAIN, EALREADY, ECONNABORTED 等共 123 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run）
```

对比 T-0958：`流式` 已从 RuntimeError（`按行读取` 第 2 个 `生成` 超出预扫恢复点）
转为编译 OK，最小驱动依赖的生成器阻塞已解除；`最小驱动` 本身在生成器之后的
下一编译单点失败（`并发等待` 未定义）。除 `最小驱动` 外 6 个对象均产出非空产物。

### 10.3 真跑输出（编译通过项）

1. `最小复现_类内生成.exe`：

```text
rc=0
BYTES=2
```

2. `HTTP服务端` 端口探针（临时源，`新建 HTTP服务端(空, 5.0, "127.0.0.1", 0)`）：

```text
rc=0
PORT=49777
IS_INT=真
```

3. Gate0 `codecs`/`ssl` 冒烟（无回归）：

```text
rc=0
CHAIN=你好
SPLIT=hi
CERT=0
MODE=2
CTX=真
```

4. elif 生成点预扫最小复现（临时源，类方法内 `如果`/`否则 如果` 各一个 `生成`，
   T-0971 回归）：

```text
rc=0
零
一
```

最小驱动 `最小驱动.exe` **未产出**（编译期被 10.5 的 `并发等待` 单点阻断），
因此 `ECHO_COUNT=4`/`ECHO_FIRST`/`SSE_STATUS=200`/`SSE_FRAMES>=3` 的 Gate 0
回环真跑仍未执行，不记为通过。

### 10.4 补充诊断探针（未入库、不计入 Gate 0 通过）

为给下一张卡精确定位，在仓库外临时副本做了三项诊断（不改仓库内桩）：

- 临时副本 `G:\t\gate0_probe_driver.light`：保留原 `段落 主(): 等待 主异步()`
  入口，仅把 `等待 并发等待(任务们)` 换成临时副本内的“顺序等待任务”helper：
  编译 OK（1003008 字节），运行 `rc=0`，但 stdout 为空。
- 独立最小入口探针：`异步 段落 主异步(): 打印("HI")` + `段落 主(): 等待 主异步()`
  编译 `rc=0`、stdout 为空；改用 `异步 运行 主异步()。` 后输出 `HI`。说明同步
  `段落 主` 内的 `等待` 不驱动协程（原生 typed 腿的入口调用形态问题）。
- 临时副本 `G:\t\gate0_probe_driver2.light`：在上一副本基础上再将入口改为
  `异步 运行 主异步()。`：编译 OK（1003008 字节），运行
  `rc=3221226356`（`0xC0000374` 堆损坏），stdout 为空。该崩溃位于旁路
  `并发等待` 之后，尚未确认是否由临时顺序等待 helper、HTTP 回环事件循环或
  T-0971 运行时引发，不能当作 Gate 0 运行通过证据。

### 10.5 剩余阻塞与下一步

- 直属编译阻塞：`native_stubs/gate0/最小驱动.light` 第 52 行
  `设 结果们 为 等待 并发等待(任务们)` 的 `并发等待` 在原生 typed 后端无定义/
  无内建映射（转译腿在 `src/code_generator.py` / `code_generator_unified.py`
  将其映射为 `asyncio.gather`；原生 `codegen_typed.py` 仅映射了 `异步睡眠`、
  `创建任务` 等，未处理 `并发等待`）。
- 该修复属 light 编译器仓，不在 T-0972 允许修改路径；按卡面禁止通过改
  `最小驱动.light` 规避编译器缺口，故本轮如实判 No-Go。
- 建议下一张 light 卡：
  1. 在原生 typed 后端补齐 `并发等待`（对任务列表做 gather/等价等待，返回结果
     列表），并加真跑回归；
  2. 排查临时探针中同步 `主` 等待异步段不驱动协程的问题（或明确入口约定）；
  3. 排查旁路 `并发等待` 后最小驱动运行期 `0xC0000374` 堆损坏（任务 create/await
     生命周期、HTTP 回环事件循环或异步生成器状态机释放）。
- 建议合入：将 light `task/T-0971`（`dbe738718`）合入 `main` 后，再将上述修复合入
  并重跑本卡矩阵/最小驱动回环；若最小驱动入口确需改为 `异步 运行 主异步()。`，
  在下一轮 lightharness 卡按探针调用形态最小改动并说明。

### 10.6 本轮结论

**No-Go（T-0958 的 elif 生成点预扫阻塞已由 T-0971 解除；剩余阻塞前移为
`并发等待` 原生内建缺失，且旁路探针暴露入口调用形态与运行期 `0xC0000374`）。**

- 已解除并实测：7 对象中 6 个编译 OK（含 `流式`）；`最小复现_类内生成` 真跑
  `BYTES=2`；elif 最小复现真跑 `零`/`一`；端口探针 `PORT=49777`/`IS_INT=真`；
  codecs/ssl 冒烟无回归。
- 未通过：`最小驱动` 编译期报 `NotImplementedError: 未定义的段落：并发等待`，
  故最小驱动回环运行未执行，未伪造/跳过断言。
- 同步更新 `tests/unit/test_native_gate0_vertical.py` 为当前真实状态
  （矩阵 6 OK + 1 FAIL、elif 最小复现转为编译+真跑通过、报告记录 T-0972）；
  因结论为 No-Go，未修改 `docs/独立EXE发布现状.md`。
- verify：`python -m pytest -q tests/unit/test_native_gate0_vertical.py`
  → `9 passed in 77.90s`（LIGHT_MERGE 指向 `dbe738718`）。

## 11. 修复后复跑（Go）

日期：2026-12-17。基线：light `task/T-0971`（`dbe738718e`）之上的修复工作树 +
lightharness `main`（`decd8df600`）之上的修复工作树。

### 11.1 根因与修复

1. **同名局部变量遮蔽类名**：`HTTP服务端.light` 的 `处理连接` 写
   `设 流发送器 为 新建 流发送器(连接)`，局部变量名与类名相同；T-0956 的动态
   变量类分派在赋值右值阶段把 `流发送器` 误判为变量值并读取未初始化槽，导致
   `新建 流发送器(连接)` 卡死。`codegen_typed.py` 改为已知类名（含导入类）优先
   走类实例化，仅未知类名才走变量值动态分派。
2. **原生运行时/编译器补全**：补齐 `并发等待`/协程等待与恢复、`try/finally` 异常
   标记条件重抛、协程帧 `try` 上下文保存/还原、共享容器载荷与容器局部槽释放保护、
   `包含` 多态分派（dict/str/list）、poller 句柄序列化/释放解析、bytes 查找/切片、
   类字段函数值往返序列化等。
3. **lightharness `流式.light`**：修正 `read_body`/`协程读体` 在已有 `剩余体`
   时把已读长度重置为 0 导致的重复读问题。

### 11.2 真跑输出（最小驱动）

```text
COMPILE_OK
RC= 0
ECHO_COUNT=4
ECHO_FIRST=[200, "echo:GET:/echo:0"]
SSE_STATUS=200
SSE_FRAMES=3
```

### 11.3 结论与验证

**Go（7 对象编译 7/7 OK，最小驱动 HTTP 并发回声 + SSE 回环通过）。**

- `tests/unit/test_native_gate0_vertical.py` 已升级为 Go 口径：
  `test_gate0_compile_matrix_and_loopback_go` 验证 7 项编译 OK 且最小驱动真跑
  输出 `ECHO_COUNT=4`、`SSE_STATUS=200`、`SSE_FRAMES>=3`。
- 2026-12-18 合入主线后复跑（`LIGHT_MERGE` 指向 light main `92af51706`）：
  `loopback_go` 通过（66.81s），其余 8 项通过（65.87s），Gate0 竖切共 9 项全绿。
- 下一步：按 `docs/批A剩余阻塞_收口清单.md` 发布并推进阻塞收口卡，随后重跑批 A
  逐文件编译与门禁；批 A 30/30 子卡已关闭，但收口验收仍以真实编译结果为准。
