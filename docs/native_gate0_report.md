# 原生编译 Gate 0 模块级竖切报告（T-0929）

日期：2026-12-16
仓库：`lightharness`（base `main` = `ae68bf5`）
编译器：兄弟仓 `light-merge`（光明编译器 v0.4.4，`src/llvm/codegen_typed.py`，Python 3.13.14）
范围：`native_stubs/gate0/`、`tests/unit/test_native_gate0_vertical.py`、本文件（未修改 `src/`、`stdlib/`、`scripts/ci/` 或 `light-merge`）。

## 1. 结论（Go / No-Go）

**结论：No-Go（止损根因已定位，未通过 Gate 0）。**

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