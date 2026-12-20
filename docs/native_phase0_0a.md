# Phase 0 · 0a 摸底报告：stdlib 三桶 + 依赖族 + 门面对照表

生成日期：2026-12-20（T-1134 对齐当前主线；历史基线 2026-12-16）  
任务：T-0924（2026-12-20 台账对齐）  
范围：`lightharness/stdlib` 顶层全部 91 个 `.light` 模块；`src` 293 + `stdlib` 91 共 384 个顶层 `.light` 的 Python 生态依赖族；`light-merge/stdlib` 同名门面。

## 1. 编译口径与三桶结果

- 编译入口：真实 CLI `light compile <file> --backend llvm-typed`（`--optimize O0`，单模块超时 180s，并发 8）。
- **三桶合计 = 91（可编 84 / 明确拒绝 7 / 其它错误 0），可编率 92.3%。**
- 桶定义：可编=退出码 0；明确拒绝=原生腿显式拒绝（Python 生态导入 / decl 0 空壳 / 原生后端暂不支持的语句等）；其它错误=其余语法、解析、类型、同名段冲突、搜索路径、超时/崩溃等。

### 1.1 可编（84 个）

Base64、CSV、CSV读写器、FFI、FFI增强、HTTP、HTTP服务端、JSON、JSONL、JSON核心、JSON编解码、SSE、UTF8增量解码器、XML、中文NLP、中文文本、临时文件、事件总线、代理运行时、信号、内置核心列表、内置核心判型、内置核心字典、内置核心字符串、内置核心系统、内置核心路径、内置核心转换、分词、列表工具、加密、历法、参数解析、向量、哈希、复数、大模型客户端、套接字、字符串处理、字符串工具轻量、字符串常量、字节缓冲、对象池缓存、度量、性能、排序、排版、插件、操作系统、数学、数据结构轻量、文件匹配、文件流、文件系统、断言工具轻量、日志、日志系统增强、日期时间、日期时间轻量、时间管理、格式化、模式校验、模板、正则表达式、流式、流式TLS、测试、环境、系统接口、线程、统计、编码、编码解码、网络、装饰器、路径护栏、路径运算、进程、选择器、配置、随机、集合、集合工具、集合操作、颜色

### 1.2 明确拒绝（7 个）

| 模块 | 原因类别 | 编译器拒绝信息（首行） |
|---|---|---|
| `事件循环` | `python_import` | 原生（llvm-typed）编译错误: '事件循环' 导入了 Python 生态/标准库模块 'heapq'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `代理工具集` | `python_import` | 原生（llvm-typed）编译错误: '进程树' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `伪终端` | `python_import` | 原生（llvm-typed）编译错误: '伪终端' 导入了 Python 生态/标准库模块 'ctypes'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `外部命令` | `decl0_shell` | 原生（llvm-typed）编译错误: 模块 '时间管理' 的 '/home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/时间管理.light' 是 decl 0 空壳（实现在同名 '/home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/时间管理.py'）。原生腿不加载 Python 实现，请在 .light 里提供真实实现后再导入。 |
| `并发` | `python_import` | 原生（llvm-typed）编译错误: '并发' 导入了 Python 生态/标准库模块 'asyncio'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `进程树` | `python_import` | 原生（llvm-typed）编译错误: '进程树' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |
| `重试` | `python_import` | 原生（llvm-typed）编译错误: '重试' 导入了 Python 生态/标准库模块 'asyncio'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 |

- 原因类别计数：`python_import` 6 个；`decl0_shell` 1 个。

### 1.3 其它错误（0 个）

- 本机实测其它错误为 **0 个**。
- 0a 仍未解除的原生腿阻断见 1.2（如 `时间管理` 等 decl 0 空壳、`事件循环` 的 heapq/asyncio 依赖）。

## 2. 依赖族扫描表（终版以脚本输出为准）

- 口径：按导入行去重、大小写敏感（`JSON`/`HTTP`/`Base64` 视为光明模块，不算 Python 生态）；只统计 Python 生态标准库导入。
- **去重后真依赖文件 = 51 个（src 30 + stdlib 21）**；扫描顶层 `.light` 共 384 个（src 293 + stdlib 91）。同一文件跨多族重复计入族表，族条目合计 **72**。

| 依赖族 | 文件数 | 文件清单 |
|---|---:|---|
| os / sys / time | 30 | `src/agent`、`src/mcp客户端`、`src/web服务器`、`src/会话存储`、`src/压缩E5`、`src/审批`、`src/工具_bash`、`src/异步PTY`、`src/异步子进程`、`src/总入口`、`src/沙箱_bwrap`、`src/沙箱_freebsd`、`src/沙箱_seatbelt`、`src/沙箱_windows`、`src/沙箱探测`、`src/沙箱统一`、`src/终端`、`stdlib/HTTP服务端`、`stdlib/JSONL`、`stdlib/事件循环`、`stdlib/代理运行时`、`stdlib/伪终端`、`stdlib/大模型客户端`、`stdlib/套接字`、`stdlib/并发`、`stdlib/日期时间`、`stdlib/日期时间轻量`、`stdlib/流式`、`stdlib/进程树`、`stdlib/选择器` |
| re 正则 | 14 | `src/公共地址`、`src/前置元数据`、`src/包清单`、`src/工具`、`src/工具_bash`、`src/总入口`、`src/插件安装`、`src/查询工具`、`stdlib/代理工具集`、`stdlib/代理运行时`、`stdlib/字符串处理`、`stdlib/字符串工具轻量`、`stdlib/度量`、`stdlib/模式校验` |
| subprocess / threading | 9 | `src/e2b客户端`、`src/mcp客户端`、`src/代码运行时`、`src/工具_路径安全`、`src/总入口`、`src/终端`、`stdlib/代理运行时`、`stdlib/伪终端`、`stdlib/进程树` |
| socket / selectors / ssl | 7 | `src/真实HTTP客户端`、`stdlib/HTTP服务端`、`stdlib/事件循环`、`stdlib/套接字`、`stdlib/流式`、`stdlib/流式TLS`、`stdlib/选择器` |
| 杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | 6 | `src/沙箱_bwrap`、`src/沙箱探测`、`stdlib/事件循环`、`stdlib/事件总线`、`stdlib/进程树`、`stdlib/选择器` |
| asyncio 事件循环 | 5 | `src/中止`、`src/异步代理`、`src/重试`、`stdlib/并发`、`stdlib/重试` |
| ctypes / struct / importlib | 1 | `stdlib/伪终端` |

## 3. 门面对照表（light-merge/stdlib 同名文件）

### 3.1 已有门面（13 个）

| 导入名 | 是否存在门面 | 导出形态 | 说明 |
|---|---|---|---|
| `os` | 是 | 段落式 | 既有门面 |
| `sys` | 是 | 段落式 | 既有门面 |
| `time` | 是 | 段落式 | 既有门面 |
| `re` | 是 | 段落式 | 既有门面 |
| `socket` | 是 | 段落式 | 既有门面 |
| `selectors` | 是 | 段落式 | 既有门面 |
| `errno` | 是 | 段落式 | 既有门面 |
| `inspect` | 是 | 段落式 | 既有门面 |
| `JSON` | 是 | 段落式 | 既有门面 |
| `Base64` | 是 | 段落式 | 既有门面 |
| `HTTP` | 是 | 属性式（仅导出清单） | 既有门面 |
| `subprocess` | 是 | 段落式 | 与 light-merge 现网同名门面同步（T-1134 对齐） |
| `threading` | 是 | 段落式 | 与 light-merge 现网同名门面同步（T-1134 对齐） |

### 3.2 缺失门面（14 个）

| 导入名 | 是否存在门面 | 导出形态 | 说明 |
|---|---|---|---|
| `ssl` | 否 | — | 缺失 |
| `codecs` | 否 | — | 缺失 |
| `urllib.parse` | 否 | — | 缺失 |
| `urllib.request` | 否 | — | 缺失 |
| `asyncio` | 否 | — | 缺失 |
| `ctypes` | 否 | — | 缺失 |
| `traceback` | 否 | — | 缺失 |
| `locale` | 否 | — | 缺失 |
| `tempfile` | 否 | — | 缺失 |
| `shutil` | 否 | — | 缺失 |
| `signal` | 否 | — | 缺失 |
| `queue` | 否 | — | 缺失 |
| `math` | 否 | — | 缺失 |
| `datetime` | 否 | — | 缺失 |

## 4. 机器可读 JSON 附录

```json
{
  "version": 1,
  "compile_entry": "light compile --backend llvm-typed",
  "compiler": "/tmp/light-wrapper.sh",
  "optimize": "O0",
  "timeout_per_module_sec": 180.0,
  "generated_at": "2026-12-20T20:00:07",
  "total": 91,
  "ready": 84,
  "rejected": 7,
  "other": 0,
  "rate": 0.9230769230769231,
  "buckets": {
    "可编": [
      "Base64",
      "CSV",
      "CSV读写器",
      "FFI",
      "FFI增强",
      "HTTP",
      "HTTP服务端",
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
      "代理运行时",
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
      "大模型客户端",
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
      "流式",
      "流式TLS",
      "测试",
      "环境",
      "系统接口",
      "线程",
      "统计",
      "编码",
      "编码解码",
      "网络",
      "装饰器",
      "路径护栏",
      "路径运算",
      "进程",
      "选择器",
      "配置",
      "随机",
      "集合",
      "集合工具",
      "集合操作",
      "颜色"
    ],
    "明确拒绝": [
      "事件循环",
      "代理工具集",
      "伪终端",
      "外部命令",
      "并发",
      "进程树",
      "重试"
    ],
    "其它错误": []
  },
  "rejection_categories": {
    "python_import": 6,
    "decl0_shell": 1
  },
  "other_categories": {},
  "details": [
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 685992,
      "minimal_repro": "",
      "module": "HTTP",
      "path": "stdlib/HTTP.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 647528,
      "minimal_repro": "",
      "module": "HTTP服务端",
      "path": "stdlib/HTTP服务端.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 575608,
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
      "artifact_size": 601088,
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
      "artifact_size": 492528,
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
      "artifact_size": 405512,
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
      "artifact_size": 347704,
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
      "artifact_size": 335304,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 319128,
      "minimal_repro": "",
      "module": "临时文件",
      "path": "stdlib/临时文件.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '事件循环' 导入了 Python 生态/标准库模块 'heapq'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '事件循环' 导入了 Python 生态/标准库模块 'heapq'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\n  可选路径：\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\n    2) 为 'heapq' 提供同名纯光明门面（.light）（放到项目 stdlib/ 或 LIGHT_PATH，或复用 light-merge/stdlib 同名门面）；\n    3) 或用降级桩（接口同形、能力降级，零 Python 导入）替代后放项目 stdlib/ 或 LIGHT_PATH 前置。",
      "minimal_repro": "light compile /home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/事件循环.light --backend llvm-typed --optimize O0",
      "module": "事件循环",
      "path": "stdlib/事件循环.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 385728,
      "minimal_repro": "",
      "module": "事件总线",
      "path": "stdlib/事件总线.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '进程树' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '进程树' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\n  可选路径：\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\n    2) 为 'signal' 提供同名纯光明门面（.light）（放到项目 stdlib/ 或 LIGHT_PATH，或复用 light-merge/stdlib 同名门面）；\n    3) 或用降级桩（接口同形、能力降级，零 Python 导入）替代后放项目 stdlib/ 或 LIGHT_PATH 前置。",
      "minimal_repro": "light compile /home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/代理工具集.light --backend llvm-typed --optimize O0",
      "module": "代理工具集",
      "path": "stdlib/代理工具集.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 2666152,
      "minimal_repro": "",
      "module": "代理运行时",
      "path": "stdlib/代理运行时.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '伪终端' 导入了 Python 生态/标准库模块 'ctypes'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '伪终端' 导入了 Python 生态/标准库模块 'ctypes'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\n  可选路径：\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\n    2) 为 'ctypes' 提供同名纯光明门面（.light）（放到项目 stdlib/ 或 LIGHT_PATH，或复用 light-merge/stdlib 同名门面）；\n    3) 或用降级桩（接口同形、能力降级，零 Python 导入）替代后放项目 stdlib/ 或 LIGHT_PATH 前置。",
      "minimal_repro": "light compile /home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/伪终端.light --backend llvm-typed --optimize O0",
      "module": "伪终端",
      "path": "stdlib/伪终端.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 377184,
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
      "artifact_size": 327232,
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
      "artifact_size": 327352,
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
      "artifact_size": 314816,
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
      "artifact_size": 331544,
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
      "artifact_size": 314640,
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
      "artifact_size": 331168,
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
      "artifact_size": 306552,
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
      "artifact_size": 298144,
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
      "artifact_size": 364032,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
      "minimal_repro": "",
      "module": "复数",
      "path": "stdlib/复数.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "decl0_shell",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: 模块 '时间管理' 的 '/home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/时间管理.light' 是 decl 0 空壳（实现在同名 '/home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/时间管理.py'）。原生腿不加载 Python 实现，请在 .light 里提供真实实现后再导入。",
      "error_excerpt": "原生（llvm-typed）编译错误: 模块 '时间管理' 的 '/home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/时间管理.light' 是 decl 0 空壳（实现在同名 '/home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/时间管理.py'）。原生腿不加载 Python 实现，请在 .light 里提供真实实现后再导入。\n  【诊断】源码文本级粗数：段落 0 / 类 0（确为无声明清单）。",
      "minimal_repro": "light compile /home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/外部命令.light --backend llvm-typed --optimize O0",
      "module": "外部命令",
      "path": "stdlib/外部命令.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 1197376,
      "minimal_repro": "",
      "module": "大模型客户端",
      "path": "stdlib/大模型客户端.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 421792,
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
      "artifact_size": 1561728,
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
      "artifact_size": 1154984,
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
      "artifact_size": 298144,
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
      "artifact_size": 310688,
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
      "artifact_size": 298144,
      "minimal_repro": "",
      "module": "对象池缓存",
      "path": "stdlib/对象池缓存.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '并发' 导入了 Python 生态/标准库模块 'asyncio'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '并发' 导入了 Python 生态/标准库模块 'asyncio'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\n  可选路径：\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\n    2) 为 'asyncio' 提供同名纯光明门面（.light）（放到项目 stdlib/ 或 LIGHT_PATH，或复用 light-merge/stdlib 同名门面）；\n    3) 或用降级桩（接口同形、能力降级，零 Python 导入）替代后放项目 stdlib/ 或 LIGHT_PATH 前置。",
      "minimal_repro": "light compile /home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/并发.light --backend llvm-typed --optimize O0",
      "module": "并发",
      "path": "stdlib/并发.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 1129240,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 476808,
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
      "artifact_size": 306496,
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
      "artifact_size": 298144,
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
      "artifact_size": 377440,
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
      "artifact_size": 298144,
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
      "artifact_size": 314736,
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
      "artifact_size": 340664,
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
      "artifact_size": 323200,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 402120,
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
      "artifact_size": 389920,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 1211384,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
      "minimal_repro": "",
      "module": "正则表达式",
      "path": "stdlib/正则表达式.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 667880,
      "minimal_repro": "",
      "module": "流式",
      "path": "stdlib/流式.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 341848,
      "minimal_repro": "",
      "module": "流式TLS",
      "path": "stdlib/流式TLS.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 298144,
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
      "artifact_size": 310688,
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
      "artifact_size": 302320,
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
      "artifact_size": 595576,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
      "minimal_repro": "",
      "module": "装饰器",
      "path": "stdlib/装饰器.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 481464,
      "minimal_repro": "",
      "module": "路径护栏",
      "path": "stdlib/路径护栏.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 331120,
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
      "artifact_size": 298144,
      "minimal_repro": "",
      "module": "进程",
      "path": "stdlib/进程.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '进程树' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '进程树' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\n  可选路径：\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\n    2) 为 'signal' 提供同名纯光明门面（.light）（放到项目 stdlib/ 或 LIGHT_PATH，或复用 light-merge/stdlib 同名门面）；\n    3) 或用降级桩（接口同形、能力降级，零 Python 导入）替代后放项目 stdlib/ 或 LIGHT_PATH 前置。",
      "minimal_repro": "light compile /home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/进程树.light --backend llvm-typed --optimize O0",
      "module": "进程树",
      "path": "stdlib/进程树.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 412560,
      "minimal_repro": "",
      "module": "选择器",
      "path": "stdlib/选择器.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 298144,
      "minimal_repro": "",
      "module": "配置",
      "path": "stdlib/配置.light"
    },
    {
      "bucket": "明确拒绝",
      "reason_category": "python_import",
      "other_category": "",
      "detail": "原生（llvm-typed）编译错误: '重试' 导入了 Python 生态/标准库模块 'asyncio'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。",
      "error_excerpt": "原生（llvm-typed）编译错误: '重试' 导入了 Python 生态/标准库模块 'asyncio'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。\n  可选路径：\n    1) 改用 --backend src（解释后端，支持导入 Python 模块）；\n    2) 为 'asyncio' 提供同名纯光明门面（.light）（放到项目 stdlib/ 或 LIGHT_PATH，或复用 light-merge/stdlib 同名门面）；\n    3) 或用降级桩（接口同形、能力降级，零 Python 导入）替代后放项目 stdlib/ 或 LIGHT_PATH 前置。",
      "minimal_repro": "light compile /home/user/Doubao/chats/38460930801385986/work/lightharness/stdlib/重试.light --backend llvm-typed --optimize O0",
      "module": "重试",
      "path": "stdlib/重试.light"
    },
    {
      "bucket": "可编",
      "reason_category": "ok",
      "other_category": "",
      "detail": "",
      "error_excerpt": "",
      "artifact_size": 414000,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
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
      "artifact_size": 298144,
      "minimal_repro": "",
      "module": "颜色",
      "path": "stdlib/颜色.light"
    }
  ]
}
```
