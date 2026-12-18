# 原生编译批 A 收口验收（T-1071 复跑刷新）

> 本文件由 `tools/native_batchA_recompile.py` 的实测结果驱动：**逐文件状态与计数全部来自
> `tests/fixtures/native_phase0/batchA_recompile_latest.json`**。改了代码就重跑脚本再更新本文件，
> `tests/unit/test_native_batchA_acceptance.py` 会逐行校验「报告 = JSON」。

## 1. 新基线

| 项 | 值 |
| --- | --- |
| 仓库 | `lightharness`，`HEAD` = `db17ea2` |
| light 编译器 | `d58358fd1` |
| 日期 | 2026-12-18（采集 `2026-12-18T23:54:08`，全量真编译耗时 195.3s） |
| 平台 | `win32`，Python `3.13.14`，`LIGHT_CLANG` = `C:/Program Files/LLVM/bin/clang.exe` |
| 编译入口 | `native_stubs.dual_track.compile_native_light(search_paths=native_leg_paths(include_gate0=False) + [src, stdlib], optimize_level=0)` |
| 文件清单 | `tests/fixtures/native_phase0/inventory_55.json` 中 `batch == "批A"` 的 30 个文件 |
| 复跑命令 | `python tools/native_batchA_recompile.py`（写 JSON + 打印汇总表）；`--scan-only` 只跑残留扫描 |

## 2. 收口结论（实测）

- 逐文件原生真编译：**通过 15/30，失败 15/30**（0 跳过、0 伪造）。
- 属性式残留扫描（T-0930 §3.2 同正则、同跳过规则）：**19 处**。
- 相对 T-0932 旧结论（11/30、112 处）：**通过 11 → 15，残留 112 → 19**，旧数值已被实测推翻；
  但 **30/30 仍未达成**，因此不宣称“批 A 通过”。
- 本轮增量（相对 T-1071 的 13/30）：`src/会话存储.light`（T-1073 `stdlib/线程.light` 纯光明实现后转通过）、`src/工具.light`（T-1072 `取可选` 原生内建后转通过）；旧通过集合 13 个文件全部仍通过，**无回归**。
- 首错前移（T-1070 `HTTP` + T-1073 `线程` 落地后）：`src/mcp客户端.light` 不再卡 `HTTP` 空壳，现报 `未定义的段落：造资源请求`；`src/总入口.light` 不再卡 `HTTP`/`线程`，现报顶层导入 `signal`（经 `任务控制`）。
- 本次在 **Windows（win32）** 上以 LLVM clang 真编译全量 30 文件，非 macOS。

## 3. 逐文件原生编译结果表（30/30 覆盖）

| # | 文件 | 结果 | 产物字节 / 首错摘要 | 归类 | 属性式残留 |
| ---: | --- | --- | --- | --- | ---: |
| 1 | `src/agent.light` | 失败 | NotImplementedError: 未定义的段落：深拷贝（源码行 未知（适配层未保留行号））。本模块已定义：JSONSchema验证, JSON合并, JSON提取值, JSON深合并, JSON转Python, Python转JSON, _数字字段, clock, getenv, getpid 等共 195 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |
| 2 | `src/mcp客户端.light` | 失败 | NotImplementedError: 未定义的段落：造资源请求（源码行 未知（适配层未保留行号））。本模块已定义：ASCII转字符, Base32编码, Base32解码, Base64编码, Base64解码, HTML编码, HTML解码, HTTPDelete, HTTPPost, HTTPPost流式 等共 402 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |
| 3 | `src/web服务器.light` | 失败 | NativeImportError: '选择器' 导入了 Python 生态/标准库模块 'ssl'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --backend src（解释后端，支持导入 Python 模块）； 2) 为 'ssl' 提供同名纯光明门面（ | 缺内建 | 0 |
| 4 | `src/任务控制.light` | 失败 | NativeImportError: '任务控制' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --backend src（解释后端，支持导入 Python 模块）； 2) 为 'signal' 提供同 | 缺内建 | 2 |
| 5 | `src/会话存储.light` | 通过 | 1435648 bytes | — | 2 |
| 6 | `src/公共地址.light` | 通过 | 1391616 bytes | — | 0 |
| 7 | `src/前置元数据.light` | 通过 | 1285632 bytes | — | 0 |
| 8 | `src/包清单.light` | 通过 | 1474048 bytes | — | 0 |
| 9 | `src/压缩E5.light` | 失败 | NotImplementedError: 未定义的段落：深拷贝（源码行 未知（适配层未保留行号））。本模块已定义：JSONSchema验证, JSON合并, JSON提取值, JSON深合并, JSON转Python, Python转JSON, getenv, getpid, replace, setenv 等共 129 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |
| 10 | `src/审批.light` | 通过 | 989184 bytes | — | 0 |
| 11 | `src/工具.light` | 通过 | 3241472 bytes | — | 0 |
| 12 | `src/工具_bash.light` | 失败 | NativeImportError: '任务控制' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --backend src（解释后端，支持导入 Python 模块）； 2) 为 'signal' 提供同 | 缺内建 | 2 |
| 13 | `src/工具_搜索文件.light` | 失败 | NotImplementedError: 未定义的段落：主目录（源码行 未知（适配层未保留行号））。本模块已定义：ASCII转字符, Base32编码, Base32解码, Base64编码, Base64解码, HTML编码, HTML解码, JSONSchema验证, JSON合并, JSON提取值 等共 381 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |
| 14 | `src/工具_路径安全.light` | 失败 | NotImplementedError: 未定义的段落：主目录（源码行 未知（适配层未保留行号））。本模块已定义：分量表, 分隔符, 去引号, 取工具根覆盖, 取根目录, 取调用根, 命令破坏性目标, 命令风险切段, 命令风险切词, 命令风险单段判定 等共 38 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |
| 15 | `src/总入口.light` | 失败 | NativeImportError: '任务控制' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --backend src（解释后端，支持导入 Python 模块）； 2) 为 'signal' 提供同 | 缺内建 | 0 |
| 16 | `src/技能目录.light` | 失败 | NotImplementedError: 未定义的段落：排序列表（源码行 未知（适配层未保留行号））。本模块已定义：ASCII转Unicode, ASCII转字符, BIG5转UTF8, Base16编码, Base16解码, Base32编码, Base32解码, Base64URL编码, Base64URL解码, Base64编码 等共 544 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified | 语法不兼容 | 0 |
| 17 | `src/插件安装.light` | 失败 | NotImplementedError: 未定义的段落：删目录树（源码行 未知（适配层未保留行号））。本模块已定义：JSONSchema验证, JSON合并, JSON提取值, JSON深合并, JSON转Python, Python转JSON, _数字字段, clock, git主机, gmtime 等共 248 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |
| 18 | `src/权限.light` | 通过 | 747520 bytes | — | 0 |
| 19 | `src/查询工具.light` | 失败 | NativeImportError: '查询工具' 导入了 Python 生态/标准库模块 'math'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --backend src（解释后端，支持导入 Python 模块）； 2) 为 'math' 提供同名纯光明 | 缺内建 | 1 |
| 20 | `stdlib/JSONL.light` | 通过 | 788992 bytes | — | 0 |
| 21 | `stdlib/事件总线.light` | 通过 | 576512 bytes | — | 2 |
| 22 | `stdlib/代理工具集.light` | 失败 | NativeImportError: '代理工具集' 导入了 Python 生态/标准库模块 'locale'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --backend src（解释后端，支持导入 Python 模块）； 2) 为 'locale' 提供 | 缺内建 | 0 |
| 23 | `stdlib/代理运行时.light` | 失败 | NativeImportError: '大模型客户端' 导入了 Python 生态/标准库模块 'json'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --backend src（解释后端，支持导入 Python 模块）； 2) 为 'json' 提供同名纯 | 缺内建 | 0 |
| 24 | `stdlib/套接字.light` | 通过 | 588288 bytes | — | 10 |
| 25 | `stdlib/字符串工具轻量.light` | 通过 | 1358336 bytes | — | 0 |
| 26 | `stdlib/度量.light` | 通过 | 1340416 bytes | — | 0 |
| 27 | `stdlib/插件.light` | 通过 | 667648 bytes | — | 0 |
| 28 | `stdlib/日期时间轻量.light` | 通过 | 533504 bytes | — | 0 |
| 29 | `stdlib/模式校验.light` | 通过 | 1426432 bytes | — | 0 |
| 30 | `stdlib/路径护栏.light` | 失败 | NotImplementedError: 未定义的段落：句柄状态（源码行 未知（适配层未保留行号））。本模块已定义：分量表, 分隔符, 在目录树内, 子项表, 子项详表, 归一分隔符, 归一大小写, 是绝对, 是视窗, 本机平台。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |

计数对账：通过 15 + 失败 15 = 30，与清单 30 覆盖一致，无重复、无遗漏。

### 3.1 失败归类汇总

- **语法不兼容**（8）：`src/agent.light`、`src/mcp客户端.light`、`src/压缩E5.light`、`src/工具_搜索文件.light`、`src/工具_路径安全.light`、`src/技能目录.light`、`src/插件安装.light`、`stdlib/路径护栏.light`
- **缺内建**（7）：`src/web服务器.light`、`src/任务控制.light`、`src/工具_bash.light`、`src/总入口.light`、`src/查询工具.light`、`stdlib/代理工具集.light`、`stdlib/代理运行时.light`

## 4. 失败原因 Top 清单（可直接发卡）

| # | 归类 | 首错 | 命中文件 | 最小复现 | 建议去向 |
| ---: | --- | --- | --- | --- | --- |
| 1 | 语法不兼容 | `未定义的段落：深拷贝` | `src/agent.light`、`src/压缩E5.light` | `src/模型目录.light:411` `设 条目 为 深拷贝(值)`（导入链触达） | light 侧补 `深拷贝` 原生内建或纯光明实现 |
| 2 | 语法不兼容 | `未定义的段落：造资源请求` | `src/mcp客户端.light` | `src/mcp客户端.light:623` 定义了该段落、`:674` 调用却被判未定义（疑似段落注册/前向引用问题，需单独最小复现） | 先最小复现定位，再决定改 codegen 还是改消费方写法 |
| 3 | 语法不兼容 | `未定义的段落：主目录 / 排序列表 / 删目录树 / 句柄状态` | `src/工具_搜索文件.light`、`src/工具_路径安全.light`、`src/技能目录.light`、`src/插件安装.light`、`stdlib/路径护栏.light` | `src/工具_路径安全.light:71` `主目录()`；`src/技能目录.light:111` `排序列表(名表)`；`src/插件安装.light:144` `删目录树(路径)`；`stdlib/路径护栏.light:395` `句柄状态` | 逐项出卡补内建或纯光明段落 |
| 4 | 缺内建 | 顶层导入 `signal` | `src/任务控制.light`、`src/工具_bash.light`、`src/总入口.light`（后两者传递） | `src/任务控制.light` 顶层导入行 | 出纯光明 `信号` 门面，或在本文件改用跨腿可编译写法 |
| 5 | 缺内建 | 顶层导入 `ssl`（经 `选择器`）/ `math` / `locale` / `json`（经 `大模型客户端`） | `src/web服务器.light`、`src/查询工具.light`、`stdlib/代理工具集.light`、`stdlib/代理运行时.light` | 各文件顶层导入行，见 JSON `files[].error` | 逐项出门面（`ssl` 需先定 TLS 边界）|

## 5. 属性式残留扫描（T-0930 §3.2 口径）

- 正则：`(os|sys|time|re|socket|selectors|errno|inspect|json|base64|JSON|Base64|HTTP)\.[A-Za-z_\u4e00-\u9fff]`
- 跳过：空行与整行注释（`#` / `//` 开头）；同 T-0932 口径，不做行内注释剥离。
- 命中总数：**19 处**（旧账 112 处），分布如下（其余 24 个文件 0 处）：

| 文件 | 命中数 |
| --- | ---: |
| `src/任务控制.light` | 2 |
| `src/会话存储.light` | 2 |
| `src/工具_bash.light` | 2 |
| `src/查询工具.light` | 1 |
| `stdlib/事件总线.light` | 2 |
| `stdlib/套接字.light` | 10 |

说明：残留已不再必然阻断编译——`stdlib/套接字.light`（10 处）与 `stdlib/事件总线.light`（2 处）带着残留仍编译通过；
但按 T-0930 规范仍需清零，它们是 `os/sys/time/re/...` 属性式写法，原生腿拿不到，运行期会走不通。

## 6. 历史（T-0932：11/30）

T-0932（2026-12-16，基线 `lightharness main=2f2b680`，Windows 机器）结论：**11/30 通过、19/30 失败、属性式残留 112 处**，
判定“批 A 收口未通过”，并把阻塞分为四类：空壳门面传递依赖、Python 生态模块直接导入、编译器内置/段落缺口、已通过 11 文件基线。

当时通过的 11 个：`src/前置元数据.light`、`src/审批.light`、`src/权限.light`、`stdlib/JSONL.light`、`stdlib/事件总线.light`、
`stdlib/套接字.light`、`stdlib/字符串工具轻量.light`、`stdlib/度量.light`、`stdlib/插件.light`、`stdlib/日期时间轻量.light`、
`stdlib/模式校验.light`。本次复跑这 11 个全部仍通过。

## 7. 复现与验证

```powershell
$env:TMP='G:\t'; $env:TEMP='G:\t'
$env:LIGHT_CLANG=<native clang 路径>
$env:LIGHT_MERGE=<light-merge 工作树>
python tools/native_batchA_recompile.py --scan-only   # 只跑残留扫描，秒级
python tools/native_batchA_recompile.py               # 全量真编译 30 文件 + 写 JSON
python -m pytest -q tests/unit/test_native_batchA_acceptance.py
```

平台说明：本次实测在 **Windows（win32）** 完成，`LIGHT_CLANG` 注入 `C:/Program Files/LLVM/bin/clang.exe`；
macOS（darwin）侧的 T-1071 基线见历史提交。跨平台重跑后请按 JSON 重新生成本文件并对账。
