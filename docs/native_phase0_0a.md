# Phase 0 · 0a 摸底报告：stdlib 三桶 + 依赖族 + 门面对照表

生成日期：2026-12-16  
任务：T-0924  
范围：`lightharness/stdlib` 顶层全部 90 个 `.light` 模块；`src` 291 + `stdlib` 90 共 381 个顶层 `.light` 的 Python 生态依赖族；`light-merge/stdlib` 同名门面。

## 1. 编译口径与三桶结果

- 编译入口：真实 CLI `light compile <file> --backend llvm-typed`（本机实测 `light.exe` 为 light-merge `.venv` 中的 v0.4.4 光明编译器）。
- 扫描提速说明：脚本默认传 `--optimize O0`，仅影响优化耗时，不改变前端/IR 生成的桶判定；单模块超时 150s、并发 4。
- **三桶合计 = 90（可编 78 / 明确拒绝 12 / 其它错误 0），可编率 86.7%。**
- 桶定义：可编=退出码 0；明确拒绝=原生腿显式拒绝（Python 生态导入 / decl 0 空壳 / 原生后端暂不支持的语句等）；其它错误=其余语法、解析、类型、同名段冲突、搜索路径、超时/崩溃等。

### 1.1 可编（78 个）

Base64、CSV、CSV读写器、FFI、FFI增强、HTTP、JSON、JSONL、JSON核心、JSON编解码、SSE、UTF8增量解码器、XML、中文NLP、中文文本、临时文件、事件总线、信号、内置核心列表、内置核心判型、内置核心字典、内置核心字符串、内置核心系统、内置核心路径、内置核心转换、分词、列表工具、加密、历法、参数解析、向量、哈希、复数、外部命令、套接字、字符串处理、字符串工具轻量、字符串常量、字节缓冲、对象池缓存、度量、性能、排序、排版、插件、操作系统、数学、数据结构轻量、文件匹配、文件流、文件系统、断言工具轻量、日志、日志系统增强、日期时间、日期时间轻量、时间管理、格式化、模式校验、模板、正则表达式、测试、环境、系统接口、线程、统计、编码、编码解码、网络、装饰器、路径运算、进程、配置、随机、集合、集合工具、集合操作、颜色

### 1.2 明确拒绝（12 个）

| 模块 | 原因类别 | 编译器拒绝信息（首行） |
|---|---|---|
| `HTTP服务端` | `python_import` | 原生（llvm-typed）编译错误: '选择器' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `事件循环` | `python_import` | 原生（llvm-typed）编译错误: '事件循环' 导入了 Python 生态/标准库模块 'heapq'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `代理工具集` | `python_import` | 原生（llvm-typed）编译错误: '代理工具集' 导入了 Python 生态/标准库模块 'locale'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `代理运行时` | `python_import` | 原生（llvm-typed）编译错误: '代理运行时' 导入了 Python 生态/标准库模块 'threading'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `伪终端` | `python_import` | 原生（llvm-typed）编译错误: '伪终端' 导入了 Python 生态/标准库模块 'ctypes'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `大模型客户端` | `python_import` | 原生（llvm-typed）编译错误: '大模型客户端' 导入了 Python 生态/标准库模块 'urllib.parse'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `并发` | `python_import` | 原生（llvm-typed）编译错误: '并发' 导入了 Python 生态/标准库模块 'asyncio'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `流式` | `python_import` | 原生（llvm-typed）编译错误: '流式' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `路径护栏` | `unsupported_native` | 原生（llvm-typed）编译错误: 未定义的段落：路径护栏错误（源码行 未知（适配层未保留行号））。本模块已定义：getenv, setenv, 分量表, 分隔符, 在目录树内, 子项表, 子项详表, 归一分隔符, 归一大小写, 是绝对 等共 12 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） |
| `进程树` | `python_import` | 原生（llvm-typed）编译错误: '进程树' 导入了 Python 生态/标准库模块 'subprocess'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `选择器` | `python_import` | 原生（llvm-typed）编译错误: '选择器' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `重试` | `python_import` | 原生（llvm-typed）编译错误: '重试' 导入了 Python 生态/标准库模块 'asyncio'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |

- 原因类别计数：`python_import` 11 个；`unsupported_native` 1 个（`路径护栏`：`未定义的段落：路径护栏错误`，原生后端暂不支持）。

### 1.3 其它错误（0 个）

- 本机实测其它错误为 **0 个**；语句层 / 类型层 / 同名段冲突 / 搜索路径 / 其它均为 0（根因归类器已实现，供 CI 复跑时捕获新增失败）。
- 0a 未暴露语句/类型类根因；唯一原生能力缺口见 1.2 的 `路径护栏`（缺 `路径护栏错误` 段落）。

## 2. 依赖族扫描表（终版以脚本输出为准）

- 口径：按导入行去重、大小写敏感（`JSON`/`HTTP`/`Base64` 视为光明模块，不算 Python 生态）；只统计 Python 生态标准库导入。
- **去重后真依赖文件 = 55 个（src 35 + stdlib 20）**；扫描顶层 `.light` 共 381 个（src 291 + stdlib 90）。同一文件跨多族重复计入族表，族条目合计 **87**。

| 依赖族 | 文件数 | 文件清单 |
|---|---:|---|
| os / sys / time | 37 | `src/agent`、`src/mcp客户端`、`src/web服务器`、`src/任务控制`、`src/会话存储`、`src/压缩E5`、`src/审批`、`src/工具_bash`、`src/工具_搜索文件`、`src/工具_路径安全`、`src/异步PTY`、`src/异步子进程`、`src/总入口`、`src/技能目录`、`src/权限`、`src/沙箱_bwrap`、`src/沙箱_freebsd`、`src/沙箱_seatbelt`、`src/沙箱_windows`、`src/沙箱探测`、`src/沙箱统一`、`src/终端`、`stdlib/HTTP服务端`、`stdlib/JSONL`、`stdlib/事件循环`、`stdlib/事件总线`、`stdlib/代理运行时`、`stdlib/伪终端`、`stdlib/大模型客户端`、`stdlib/套接字`、`stdlib/并发`、`stdlib/插件`、`stdlib/日期时间轻量`、`stdlib/流式`、`stdlib/路径护栏`、`stdlib/进程树`、`stdlib/选择器` |
| re 正则 | 13 | `src/公共地址`、`src/前置元数据`、`src/包清单`、`src/工具`、`src/工具_bash`、`src/总入口`、`src/插件安装`、`src/查询工具`、`stdlib/代理工具集`、`stdlib/代理运行时`、`stdlib/字符串工具轻量`、`stdlib/度量`、`stdlib/模式校验` |
| 杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | 11 | `src/任务控制`、`src/会话存储`、`src/查询工具`、`src/沙箱_bwrap`、`src/沙箱探测`、`stdlib/事件循环`、`stdlib/事件总线`、`stdlib/代理工具集`、`stdlib/流式`、`stdlib/进程树`、`stdlib/选择器` |
| subprocess / threading | 9 | `src/e2b客户端`、`src/mcp客户端`、`src/代码运行时`、`src/工具_路径安全`、`src/总入口`、`src/终端`、`stdlib/代理运行时`、`stdlib/伪终端`、`stdlib/进程树` |
| socket / selectors / ssl | 6 | `src/真实HTTP客户端`、`stdlib/HTTP服务端`、`stdlib/事件循环`、`stdlib/套接字`、`stdlib/流式`、`stdlib/选择器` |
| asyncio 事件循环 | 5 | `src/中止`、`src/异步代理`、`src/重试`、`stdlib/并发`、`stdlib/重试` |
| json（Python 生态） | 3 | `stdlib/JSONL`、`stdlib/代理运行时`、`stdlib/大模型客户端` |
| urllib | 2 | `src/核心工具`、`stdlib/大模型客户端` |
| ctypes / struct / importlib | 1 | `stdlib/伪终端` |

## 3. 门面对照表（light-merge/stdlib 同名文件）

### 3.1 已有门面（11 个）

| 导入名 | 是否存在门面 | 导出形态 | 导出数 | 可调用成员清单（段落/类） |
|---|---|---|---:|---|
| `os` | 是 | 段落式 | 2 | getenv、setenv |
| `sys` | 是 | 段落式 | 9 | version、version_info、hexversion、maxsize、platform、argv、exit、stderr、stdout |
| `time` | 是 | 段落式 | 10 | 本地时间对象、time、time_ns、sleep、sleep_ms、perf_counter、monotonic、clock、strftime、localtime、gmtime、_数字字段、初始化 |
| `re` | 是 | 段落式 | 23 | re_忽略大小写、re_多行、re_点号全行、re_内部_是数字、re_内部_是词字符、re_内部_是空白、re_内部_小写、re_内部_大写、re_内部_hex1、re_内部_串含字、re_内部_字相等、re_内部_解析转义、re_内部_解析花括号、re_内部_解析类、re_内部_解析类转义、re_内部_解析原子、re_内部_量化、re_内部_解析分支、re_内部_拼、re_内部_编节点、re_内部_编或、re_internal_跳、re_内部_编重复、re_内部_编译程序、re_internal_跳完、re_内部_列复制、re_内部_新组表、re_内部_类命中、re_内部_跑、re_内部_串同忽略、re_内部_找、re_内部_编译对象、re_编译、re_包含、re_完全匹配、re_匹配、re_搜索、re_查找所有、re_全部匹配、re_内部_收集…（共 56） |
| `socket` | 是 | 段落式 | 29 | AF_INET、AF_INET6、SOCK_STREAM、SOCK_DGRAM、SOL_SOCKET、SO_REUSEADDR、SO_REUSEPORT、SO_KEEPALIVE、SO_BROADCAST、TCP_NODELAY、IPPROTO_IP、IPPROTO_TCP、IPPROTO_UDP、socket、创建、连接、发送、recv、读取、关闭、设置接收超时、bind、listen、accept、set_nonblocking、shutdown、get_peer_addr、取错误、取错误码 |
| `selectors` | 是 | 段落式 | 12 | EVENT_READ、EVENT_WRITE、DefaultSelector、新建选择器、注册、注销、select、轮询、关闭选择器、取就绪条目数、取错误、取后端 |
| `errno` | 是 | 段落式 | 21 | 是视窗、取错误码、EAGAIN、EWOULDBLOCK、EINTR、ECONNABORTED、EMFILE、ENFILE、ENOBUFS、ENOMEM、EPIPE、ECONNRESET、ETIMEDOUT、EINPROGRESS、EALREADY、EADDRINUSE、EACCES、EINVAL、ENOTCONN、ESHUTDOWN、EISCONN |
| `inspect` | 是 | 段落式 | 4 | signature、getmembers、isfunction、isclass |
| `JSON` | 是 | 段落式 | 55 | 解析JSON、序列化JSON、美化JSON、读取JSON文件、写入JSON文件、生成JSON、JSON转Python、Python转JSON、验证JSON、含键、JSON合并、JSON深合并、JSON提取值、JSONSchema验证、拼路径、拼路径索引、是否数字串、重复空格、规范化、规范化序列化、JSON转字典、JSON转列表、JSON文件转字典、字典转JSON文件、字符串转JSON、JSON验证、JSON转Python对象、Python对象转JSON、读取文件内容、验证JSON文件、递归查找、JSON去重、JSON扁平化、扁平递归、JSON展开、JSON转CSV、CSV转JSON、JSON键列表、JSON值列表、JSON长度…（共 75） |
| `Base64` | 是 | 段落式 | 13 | Base64编码、Base64解码、Base64编码字节、Base64解码字节、Base64URL编码、Base64URL解码、_b16val、_hex2、_hexbyte、_解UTF8、Base16编码、Base16解码、_b32val、Base32编码、Base32解码、Base64验证、Base64编码文件、Base64解码文件 |
| `HTTP` | 是 | 属性式（仅导出清单，文件内无段落定义） | 14 | 无（仅导出清单，文件内无段落定义） |

### 3.2 缺失门面（任务书点名 15 项 + 实测额外发现）

| 导入名 | 是否存在门面 | 导出形态 | 可调用成员 | 实测依据 |
|---|---|---|---|---|
| `ssl` | 否 | — | — | 任务书点名 |
| `codecs` | 否 | — | — | 任务书点名 |
| `urllib.parse` | 否 | — | — | 任务书点名 |
| `urllib.request` | 否 | — | — | 任务书点名 |
| `asyncio` | 否 | — | — | 任务书点名 |
| `subprocess` | 否 | — | — | 任务书点名 |
| `threading` | 否 | — | — | 任务书点名 |
| `ctypes` | 否 | — | — | 任务书点名 |
| `traceback` | 否 | — | — | 任务书点名 |
| `locale` | 否 | — | — | 任务书点名 |
| `tempfile` | 否 | — | — | 任务书点名 |
| `shutil` | 否 | — | — | 任务书点名 |
| `signal` | 否 | — | — | 任务书点名 |
| `queue` | 否 | — | — | 任务书点名 |
| `math` | 否 | — | — | 任务书点名 |
| `datetime` | 否 | — | — | 任务书点名 |
| `heapq` | 否 | — | — | 依赖扫描实测发现 |
| `importlib` | 否 | — | — | 依赖扫描实测发现 |
| `json` | 否 | — | — | 依赖扫描实测发现（Python 生态；光明门面为大写 `JSON`） |
| `resource` | 否 | — | — | 依赖扫描实测发现 |
| `struct` | 否 | — | — | 依赖扫描实测发现 |

## 4. 复跑方式与自检

```powershell
# 1) 三桶扫描（--json 可落盘机器可读 JSON）
python scripts/ci/llvm_stdlib_readiness.py --json <out.json> --jobs 4 --optimize O0
# 2) 依赖族扫描
python scripts/ci/llvm_stdlib_readiness.py --dump-deps <deps.json>
# 3) 定向测试
python -m pytest tests/unit/test_native_phase0_0a.py -q
```

- 编译器探测顺序：`--light` / 环境变量 `LIGHT_BIN` → `PATH` 上的 `light` → `LIGHT_MERGE` 或兄弟仓 `light-merge/.venv/{Scripts,bin}/light` → `python cli/light.py`。
- Windows 落盘自检：临时目录优先 `G:\t` / `NATIVE_PHASE0_TMP`，短路径避免 WinError 206。

## 5. 机器可读 JSON（入库副本）

完整 JSON 由 `scripts/ci/llvm_stdlib_readiness.py --json` 生成，以下为本次实测入库副本（测试直接解析本块或复跑脚本）：

```json
{
  "version": 1,
  "compile_entry": "light compile --backend llvm-typed",
  "compiler": "G:\\dswork\\duan-light-merge\\light-merge\\.venv\\Scripts\\light.exe",
  "optimize": "O0",
  "timeout_per_module_sec": 150.0,
  "generated_at": "2026-12-16T22:04:58",
  "total": 90,
  "ready": 78,
  "rejected": 12,
  "other": 0,
  "rate": 0.8666666666666667,
  "buckets": {
    "可编": [
      "Base64",
      "CSV",
      "CSV读写器",
      "FFI",
      "FFI增强",
      "HTTP",
      "JSON",
      "JSONL",
      "JSON核心",
      "JSON编解码",
      "SSE",
      "UTF8增量解码器",
      "XML",
      "中文NLP",
      "中文文本",
      "临时文件",
      "事件总线",
      "信号",
      "内置核心列表",
      "内置核心判型",
      "内置核心字典",
      "内置核心字符串",
      "内置核心系统",
      "内置核心路径",
      "内置核心转换",
      "分词",
      "列表工具",
      "加密",
      "历法",
      "参数解析",
      "向量",
      "哈希",
      "复数",
      "外部命令",
      "套接字",
      "字符串处理",
      "字符串工具轻量",
      "字符串常量",
      "字节缓冲",
      "对象池缓存",
      "度量",
      "性能",
      "排序",
      "排版",
      "插件",
      "操作系统",
      "数学",
      "数据结构轻量",
      "文件匹配",
      "文件流",
      "文件系统",
      "断言工具轻量",
      "日志",
      "日志系统增强",
      "日期时间",
      "日期时间轻量",
      "时间管理",
      "格式化",
      "模式校验",
      "模板",
      "正则表达式",
      "测试",
      "环境",
      "系统接口",
      "线程",
      "统计",
      "编码",
      "编码解码",
      "网络",
      "装饰器",
      "路径运算",
      "进程",
      "配置",
      "随机",
      "集合",
      "集合工具",
      "集合操作",
      "颜色"
    ],
    "明确拒绝": [
      "HTTP服务端",
      "事件循环",
      "代理工具集",
      "代理运行时",
      "伪终端",
      "大模型客户端",
      "并发",
      "流式",
      "路径护栏",
      "进程树",
      "选择器",
      "重试"
    ],
    "其它错误": []
  },
  "rejection_categories": {
    "python_import": 11,
    "unsupported_native": 1
  },
  "other_categories": {},
  "details": [
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "Base64",
      "path": "stdlib/Base64.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "CSV",
      "path": "stdlib/CSV.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "CSV读写器",
      "path": "stdlib/CSV读写器.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "FFI",
      "path": "stdlib/FFI.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "FFI增强",
      "path": "stdlib/FFI增强.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "HTTP",
      "path": "stdlib/HTTP.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '选择器' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '选择器' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'ssl' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\HTTP服务端.light --backend llvm-typed --optimize O0",
      "module": "HTTP服务端",
      "path": "stdlib/HTTP服务端.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 723456,
      "minimal_repro": "",
      "module": "JSON",
      "path": "stdlib/JSON.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 749056,
      "minimal_repro": "",
      "module": "JSONL",
      "path": "stdlib/JSONL.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 638976,
      "minimal_repro": "",
      "module": "JSON核心",
      "path": "stdlib/JSON核心.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 549888,
      "minimal_repro": "",
      "module": "JSON编解码",
      "path": "stdlib/JSON编解码.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 495616,
      "minimal_repro": "",
      "module": "SSE",
      "path": "stdlib/SSE.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 482304,
      "minimal_repro": "",
      "module": "UTF8增量解码器",
      "path": "stdlib/UTF8增量解码器.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "XML",
      "path": "stdlib/XML.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "中文NLP",
      "path": "stdlib/中文NLP.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "中文文本",
      "path": "stdlib/中文文本.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "临时文件",
      "path": "stdlib/临时文件.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '事件循环' 导入了 Python 生态/标准库模块 'heapq'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '事件循环' 导入了 Python 生态/标准库模块 'heapq'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'heapq' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\事件循环.light --backend llvm-typed --optimize O0",
      "module": "事件循环",
      "path": "stdlib/事件循环.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 536064,
      "minimal_repro": "",
      "module": "事件总线",
      "path": "stdlib/事件总线.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '代理工具集' 导入了 Python 生态/标准库模块 'locale'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '代理工具集' 导入了 Python 生态/标准库模块 'locale'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'locale' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\代理工具集.light --backend llvm-typed --optimize O0",
      "module": "代理工具集",
      "path": "stdlib/代理工具集.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '代理运行时' 导入了 Python 生态/标准库模块 'threading'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '代理运行时' 导入了 Python 生态/标准库模块 'threading'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'threading' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\代理运行时.light --backend llvm-typed --optimize O0",
      "module": "代理运行时",
      "path": "stdlib/代理运行时.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '伪终端' 导入了 Python 生态/标准库模块 'ctypes'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '伪终端' 导入了 Python 生态/标准库模块 'ctypes'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'ctypes' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\伪终端.light --backend llvm-typed --optimize O0",
      "module": "伪终端",
      "path": "stdlib/伪终端.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "信号",
      "path": "stdlib/信号.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 472064,
      "minimal_repro": "",
      "module": "内置核心列表",
      "path": "stdlib/内置核心列表.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 473600,
      "minimal_repro": "",
      "module": "内置核心判型",
      "path": "stdlib/内置核心判型.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 457216,
      "minimal_repro": "",
      "module": "内置核心字典",
      "path": "stdlib/内置核心字典.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 475136,
      "minimal_repro": "",
      "module": "内置核心字符串",
      "path": "stdlib/内置核心字符串.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 460288,
      "minimal_repro": "",
      "module": "内置核心系统",
      "path": "stdlib/内置核心系统.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 476160,
      "minimal_repro": "",
      "module": "内置核心路径",
      "path": "stdlib/内置核心路径.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 452096,
      "minimal_repro": "",
      "module": "内置核心转换",
      "path": "stdlib/内置核心转换.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "分词",
      "path": "stdlib/分词.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 510464,
      "minimal_repro": "",
      "module": "列表工具",
      "path": "stdlib/列表工具.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "加密",
      "path": "stdlib/加密.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "历法",
      "path": "stdlib/历法.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "参数解析",
      "path": "stdlib/参数解析.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "向量",
      "path": "stdlib/向量.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "哈希",
      "path": "stdlib/哈希.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "复数",
      "path": "stdlib/复数.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "外部命令",
      "path": "stdlib/外部命令.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '大模型客户端' 导入了 Python 生态/标准库模块 'urllib.parse'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '大模型客户端' 导入了 Python 生态/标准库模块 'urllib.parse'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'urllib.parse' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\大模型客户端.light --backend llvm-typed --optimize O0",
      "module": "大模型客户端",
      "path": "stdlib/大模型客户端.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 559616,
      "minimal_repro": "",
      "module": "套接字",
      "path": "stdlib/套接字.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "字符串处理",
      "path": "stdlib/字符串处理.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 1320960,
      "minimal_repro": "",
      "module": "字符串工具轻量",
      "path": "stdlib/字符串工具轻量.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "字符串常量",
      "path": "stdlib/字符串常量.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 455680,
      "minimal_repro": "",
      "module": "字节缓冲",
      "path": "stdlib/字节缓冲.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "对象池缓存",
      "path": "stdlib/对象池缓存.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '并发' 导入了 Python 生态/标准库模块 'asyncio'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '并发' 导入了 Python 生态/标准库模块 'asyncio'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'asyncio' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\并发.light --backend llvm-typed --optimize O0",
      "module": "并发",
      "path": "stdlib/并发.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 1303552,
      "minimal_repro": "",
      "module": "度量",
      "path": "stdlib/度量.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "性能",
      "path": "stdlib/性能.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "排序",
      "path": "stdlib/排序.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "排版",
      "path": "stdlib/排版.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 623616,
      "minimal_repro": "",
      "module": "插件",
      "path": "stdlib/插件.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 452608,
      "minimal_repro": "",
      "module": "操作系统",
      "path": "stdlib/操作系统.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "数学",
      "path": "stdlib/数学.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 516096,
      "minimal_repro": "",
      "module": "数据结构轻量",
      "path": "stdlib/数据结构轻量.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "文件匹配",
      "path": "stdlib/文件匹配.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 457216,
      "minimal_repro": "",
      "module": "文件流",
      "path": "stdlib/文件流.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 484864,
      "minimal_repro": "",
      "module": "文件系统",
      "path": "stdlib/文件系统.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 465920,
      "minimal_repro": "",
      "module": "断言工具轻量",
      "path": "stdlib/断言工具轻量.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "日志",
      "path": "stdlib/日志.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "日志系统增强",
      "path": "stdlib/日志系统增强.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "日期时间",
      "path": "stdlib/日期时间.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 496640,
      "minimal_repro": "",
      "module": "日期时间轻量",
      "path": "stdlib/日期时间轻量.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "时间管理",
      "path": "stdlib/时间管理.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "格式化",
      "path": "stdlib/格式化.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 1378304,
      "minimal_repro": "",
      "module": "模式校验",
      "path": "stdlib/模式校验.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "模板",
      "path": "stdlib/模板.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "正则表达式",
      "path": "stdlib/正则表达式.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '流式' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '流式' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'ssl' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\流式.light --backend llvm-typed --optimize O0",
      "module": "流式",
      "path": "stdlib/流式.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "测试",
      "path": "stdlib/测试.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "环境",
      "path": "stdlib/环境.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "系统接口",
      "path": "stdlib/系统接口.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "线程",
      "path": "stdlib/线程.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "统计",
      "path": "stdlib/统计.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "编码",
      "path": "stdlib/编码.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "编码解码",
      "path": "stdlib/编码解码.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "网络",
      "path": "stdlib/网络.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "装饰器",
      "path": "stdlib/装饰器.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "unsupported_native",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: 未定义的段落：路径护栏错误（源码行 未知（适配层未保留行号））。本模块已定义：getenv, setenv, 分量表, 分隔符, 在目录树内, 子项表, 子项详表, 归一分隔符, 归一大小写, 是绝对 等共 12 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run）",
      "error_excerpt": "原生（llvm-typed）编译错误: 未定义的段落：路径护栏错误（源码行 未知（适配层未保留行号））。本模块已定义：getenv, setenv, 分量表, 分隔符, 在目录树内, 子项表, 子项详表, 归一分隔符, 归一大小写, 是绝对 等共 12 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run）",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\路径护栏.light --backend llvm-typed --optimize O0",
      "module": "路径护栏",
      "path": "stdlib/路径护栏.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 475136,
      "minimal_repro": "",
      "module": "路径运算",
      "path": "stdlib/路径运算.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "进程",
      "path": "stdlib/进程.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '进程树' 导入了 Python 生态/标准库模块 'subprocess'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '进程树' 导入了 Python 生态/标准库模块 'subprocess'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'subprocess' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\进程树.light --backend llvm-typed --optimize O0",
      "module": "进程树",
      "path": "stdlib/进程树.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '选择器' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '选择器' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'ssl' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\选择器.light --backend llvm-typed --optimize O0",
      "module": "选择器",
      "path": "stdlib/选择器.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "配置",
      "path": "stdlib/配置.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '重试' 导入了 Python 生态/标准库模块 'asyncio'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '重试' 导入了 Python 生态/标准库模块 'asyncio'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\r\n  可选路径：\r\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\r\n    2) 为 'asyncio' 提供纯光明 (.light) 实现后再导入。",
      "minimal_repro": "light compile G:\\dswork\\duan-light-merge\\lightharness\\stdlib\\重试.light --backend llvm-typed --optimize O0",
      "module": "重试",
      "path": "stdlib/重试.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "随机",
      "path": "stdlib/随机.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "集合",
      "path": "stdlib/集合.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "集合工具",
      "path": "stdlib/集合工具.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "集合操作",
      "path": "stdlib/集合操作.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 443392,
      "minimal_repro": "",
      "module": "颜色",
      "path": "stdlib/颜色.light"
    }
  ]
}
```
