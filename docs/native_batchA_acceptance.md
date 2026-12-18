# 原生编译批 A 收口验收（T-1071 复跑刷新）

> 本文件由 `tools/native_batchA_recompile.py` 的实测结果驱动：**逐文件状态与计数全部来自
> `tests/fixtures/native_phase0/batchA_recompile_latest.json`**。改了代码就重跑脚本再更新本文件，
> `tests/unit/test_native_batchA_acceptance.py` 会逐行校验「报告 = JSON」。

## 1. 新基线

| 项 | 值 |
| --- | --- |
| 仓库 | `lightharness`，`HEAD` = `fa2b0ea` |
| light 编译器 | `abaf9646` |
| 日期 | 2026-12-18（采集 `2026-12-18T21:38:42`，全量真编译耗时 93.1s） |
| 平台 | `darwin`，Python `3.12.9`，`LIGHT_CLANG` = `/Users/skywalk/tools/native-clang/clang` |
| 编译入口 | `native_stubs.dual_track.compile_native_light(search_paths=native_leg_paths(include_gate0=False) + [src, stdlib], optimize_level=0)` |
| 文件清单 | `tests/fixtures/native_phase0/inventory_55.json` 中 `batch == "批A"` 的 30 个文件 |
| 复跑命令 | `python tools/native_batchA_recompile.py`（写 JSON + 打印汇总表）；`--scan-only` 只跑残留扫描 |

## 2. 收口结论（实测）

- 逐文件原生真编译：**通过 13/30，失败 17/30**（0 跳过、0 伪造）。
- 属性式残留扫描（T-0930 §3.2 同正则、同跳过规则）：**19 处**。
- 相对 T-0932 旧结论（11/30、112 处）：**通过 11 → 13，残留 112 → 19**，旧数值已被实测推翻；
  但 **30/30 仍未达成**，因此不宣称“批 A 通过”。
- 增量来源：`src/公共地址.light`（旧报 `查找子串`）与 `src/包清单.light`（旧报 `最后索引`）在 light 侧补齐内建后转为通过；
  旧通过集合 11 个文件本次全部仍通过，**无回归**。
- 已知利空：`src/mcp客户端.light` / `src/总入口.light` 在本基线（不含 T-1070 的 `stdlib/HTTP.light` 实现）上仍报 `HTTP` 空壳；
  T-1070 合入后这两条会前移，需再复跑一次刷新本表。

## 3. 逐文件原生编译结果表（30/30 覆盖）

| # | 文件 | 结果 | 产物字节 / 首错摘要 | 归类 | 属性式残留 |
| ---: | --- | --- | --- | --- | ---: |
| 1 | `src/agent.light` | 失败 | NotImplementedError: 未定义的段落：深拷贝（源码行 未知（适配层未保留行号））。本模块已定义：JSONSchema验证, JSON合并, JSON提取值, JSON深合并, JSON转Python, Python转JSON, _数字字段, clock, getenv, getpid 等共 195 个。原生后端暂不支持，请 | 语法不兼容 | 0 |
| 2 | `src/mcp客户端.light` | 失败 | NativeImportError: 模块 'HTTP' 的 'stdlib/HTTP.light' 是 decl 0 空壳（实现在同名 'stdlib/HTTP.py'）。原生腿不加载 Python 实现，请在 .light 里提供真实实现后再导入。 【诊断】源码文本级粗数：段落 0 / 类 0（确为无声明清单）。 | 缺门面 | 0 |
| 3 | `src/web服务器.light` | 失败 | NativeImportError: '选择器' 导入了 Python 生态/标准库模块 'ssl'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --backe | 缺内建 | 0 |
| 4 | `src/任务控制.light` | 失败 | NativeImportError: '任务控制' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --b | 缺内建 | 2 |
| 5 | `src/会话存储.light` | 失败 | NativeImportError: 模块 '线程' 的 'stdlib/线程.light' 是 decl 0 空壳（实现在同名 'stdlib/线程.py'）。原生腿不加载 Python 实现，请在 .light 里提供真实实现后再导入。 【诊断】源码文本级粗数：段落 0 / 类 0（确为无声明清单）。 | 缺门面 | 2 |
| 6 | `src/公共地址.light` | 通过 | 1157432 bytes | — | 0 |
| 7 | `src/前置元数据.light` | 通过 | 1056840 bytes | — | 0 |
| 8 | `src/包清单.light` | 通过 | 1239928 bytes | — | 0 |
| 9 | `src/压缩E5.light` | 失败 | NotImplementedError: 未定义的段落：深拷贝（源码行 未知（适配层未保留行号））。本模块已定义：JSONSchema验证, JSON合并, JSON提取值, JSON深合并, JSON转Python, Python转JSON, getenv, getpid, replace, setenv 等共 129 个。原生后端暂不支 | 语法不兼容 | 0 |
| 10 | `src/审批.light` | 通过 | 780696 bytes | — | 0 |
| 11 | `src/工具.light` | 失败 | NotImplementedError: 未定义的段落：取可选（源码行 未知（适配层未保留行号））。本模块已定义：ASCII转字符, Base32编码, Base32解码, Base64编码, Base64解码, HTML编码, HTML解码, JSONSchema验证, JSON合并, JSON提取值 等共 333 个。原生后端暂不支持， | 语法不兼容 | 0 |
| 12 | `src/工具_bash.light` | 失败 | NativeImportError: '任务控制' 导入了 Python 生态/标准库模块 'signal'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --b | 缺内建 | 2 |
| 13 | `src/工具_搜索文件.light` | 失败 | NotImplementedError: 未定义的段落：取可选（源码行 未知（适配层未保留行号））。本模块已定义：ASCII转字符, Base32编码, Base32解码, Base64编码, Base64解码, HTML编码, HTML解码, JSONSchema验证, JSON合并, JSON提取值 等共 381 个。原生后端暂不支持， | 语法不兼容 | 0 |
| 14 | `src/工具_路径安全.light` | 失败 | NotImplementedError: 未定义的段落：主目录（源码行 未知（适配层未保留行号））。本模块已定义：分量表, 分隔符, 去引号, 取工具根覆盖, 取根目录, 取调用根, 命令破坏性目标, 命令风险切段, 命令风险切词, 命令风险单段判定 等共 38 个。原生后端暂不支持，请用转译后端（python -m cli.light_u | 语法不兼容 | 0 |
| 15 | `src/总入口.light` | 失败 | NativeImportError: 模块 'HTTP' 的 'stdlib/HTTP.light' 是 decl 0 空壳（实现在同名 'stdlib/HTTP.py'）。原生腿不加载 Python 实现，请在 .light 里提供真实实现后再导入。 【诊断】源码文本级粗数：段落 0 / 类 0（确为无声明清单）。 | 缺门面 | 0 |
| 16 | `src/技能目录.light` | 失败 | NotImplementedError: 未定义的段落：取可选（源码行 未知（适配层未保留行号））。本模块已定义：ASCII转Unicode, ASCII转字符, BIG5转UTF8, Base16编码, Base16解码, Base32编码, Base32解码, Base64URL编码, Base64URL解码, Base64编码 等共  | 语法不兼容 | 0 |
| 17 | `src/插件安装.light` | 失败 | NotImplementedError: 未定义的段落：删目录树（源码行 未知（适配层未保留行号））。本模块已定义：JSONSchema验证, JSON合并, JSON提取值, JSON深合并, JSON转Python, Python转JSON, _数字字段, clock, git主机, gmtime 等共 248 个。原生后端暂不支持，请 | 语法不兼容 | 0 |
| 18 | `src/权限.light` | 通过 | 549496 bytes | — | 0 |
| 19 | `src/查询工具.light` | 失败 | NativeImportError: '查询工具' 导入了 Python 生态/标准库模块 'math'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --bac | 缺内建 | 1 |
| 20 | `stdlib/JSONL.light` | 通过 | 581856 bytes | — | 0 |
| 21 | `stdlib/事件总线.light` | 通过 | 383992 bytes | — | 2 |
| 22 | `stdlib/代理工具集.light` | 失败 | NativeImportError: '代理工具集' 导入了 Python 生态/标准库模块 'locale'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 -- | 缺内建 | 0 |
| 23 | `stdlib/代理运行时.light` | 失败 | NativeImportError: '大模型客户端' 导入了 Python 生态/标准库模块 'json'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --b | 缺内建 | 0 |
| 24 | `stdlib/套接字.light` | 通过 | 403112 bytes | — | 10 |
| 25 | `stdlib/字符串工具轻量.light` | 通过 | 1124392 bytes | — | 0 |
| 26 | `stdlib/度量.light` | 通过 | 1106536 bytes | — | 0 |
| 27 | `stdlib/插件.light` | 通过 | 466896 bytes | — | 0 |
| 28 | `stdlib/日期时间轻量.light` | 通过 | 350936 bytes | — | 0 |
| 29 | `stdlib/模式校验.light` | 通过 | 1188320 bytes | — | 0 |
| 30 | `stdlib/路径护栏.light` | 失败 | NotImplementedError: 未定义的段落：句柄状态（源码行 未知（适配层未保留行号））。本模块已定义：分量表, 分隔符, 在目录树内, 子项表, 子项详表, 归一分隔符, 归一大小写, 是绝对, 是视窗, 本机平台。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |

计数对账：通过 13 + 失败 17 = 30，与清单 30 覆盖一致，无重复、无遗漏。

### 3.1 失败归类汇总

- **语法不兼容**（8）：`src/agent.light`、`src/压缩E5.light`、`src/工具.light`、`src/工具_搜索文件.light`、`src/工具_路径安全.light`、`src/技能目录.light`、`src/插件安装.light`、`stdlib/路径护栏.light`
- **缺内建**（6）：`src/web服务器.light`、`src/任务控制.light`、`src/工具_bash.light`、`src/查询工具.light`、`stdlib/代理工具集.light`、`stdlib/代理运行时.light`
- **缺门面**（3）：`src/mcp客户端.light`、`src/会话存储.light`、`src/总入口.light`

## 4. 失败原因 Top 清单（可直接发卡）

| # | 归类 | 首错 | 命中文件 | 最小复现 | 建议去向 |
| ---: | --- | --- | --- | --- | --- |
| 1 | 缺门面 | `模块 'HTTP' 的 stdlib/HTTP.light 是 decl 0 空壳` | `src/mcp客户端.light`、`src/总入口.light` | `python tools/native_batchA_recompile.py` 后看 `files[].error` | **T-1070 已在 `stdlib/HTTP.light` 落地纯光明 TCP 客户端（分支 `task/T-1070`，未合入 main）**；合入后本条阻塞前移 |
| 2 | 语法不兼容 | `未定义的段落：深拷贝` | `src/agent.light`、`src/压缩E5.light` | `src/模型目录.light:411` `设 条目 为 深拷贝(值)`（导入链触达） | light 侧补 `深拷贝` 原生内建或纯光明实现 |
| 3 | 语法不兼容 | `未定义的段落：取可选` | `src/工具.light`、`src/工具_搜索文件.light`、`src/技能目录.light` | `src/客户端RPC.light:148` `设 结果 为 取可选(值, "result")`（`stdlib/builtins.py:2179` 有 Python 腿，`src/llvm/*` 无 codegen 分支） | light 侧补内建 `取可选` |
| 4 | 缺内建 | 顶层 `导入 signal` | `src/任务控制.light`、`src/工具_bash.light`（传递） | `src/任务控制.light` 顶层导入行 | 出纯光明 `信号` 门面，或在本文件改用跨腿可编译写法 |
| 5 | 缺内建 | 顶层导入 `ssl`（经 `选择器`）/ `math` / `locale` / `json`（经 `大模型客户端`） | `src/web服务器.light`、`src/查询工具.light`、`stdlib/代理工具集.light`、`stdlib/代理运行时.light` | 各文件顶层导入行，见 JSON `files[].error` | 逐项出门面（`ssl` → 先只支持 http；`math` / `locale` → 轻量纯光明） |
| 6 | 缺门面 | `模块 '线程' 的 stdlib/线程.light 是 decl 0 空壳` | `src/会话存储.light` | `src/会话存储.light` 导入 `线程` | 补 `stdlib/线程.light` 纯光明实现（`线程.py` 为真实实现） |
| 7 | 语法不兼容 | `未定义的段落：主目录 / 删目录树 / 句柄状态` | `src/工具_路径安全.light`、`src/插件安装.light`、`stdlib/路径护栏.light` | `src/工具_路径安全.light:71` `设 家 为 主目录()`；`src/插件安装.light:144` `删目录树(路径)`；`stdlib/路径护栏.light:395` `结果 为 句柄状态(fd)。` | light 侧补这三个内建原语（`主目录` 自述为内建原语，原生腿未提供） |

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

```bash
# Linux / macOS；Windows 需先 set TMP=G:\t & set TEMP=G:\t，并注入 LIGHT_CLANG、INCLUDE
export LIGHT_CLANG=<native clang 包装器>
export LIGHT_MERGE=<light-merge 工作树>
python tools/native_batchA_recompile.py --scan-only   # 只跑残留扫描，秒级
python tools/native_batchA_recompile.py               # 全量真编译 30 文件 + 写 JSON
python -m pytest -q tests/unit/test_native_batchA_acceptance.py
```

平台说明：本次实测在 **macOS（darwin）** 完成，`LIGHT_CLANG` 注入本地 llvmlite 包装器（系统 Apple clang 14 不认 opaque pointer IR）。
**Windows 平台本次未真跑**（本机无 Windows），Windows 侧须注入 `LIGHT_CLANG` / `INCLUDE` 后重跑本脚本再对账。
