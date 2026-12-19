# 原生编译批 A 收口验收（T-1071 复跑刷新）

> 本文件由 `tools/native_batchA_recompile.py` 的实测结果驱动：**逐文件状态与计数全部来自
> `tests/fixtures/native_phase0/batchA_recompile_latest.json`**。改了代码就重跑脚本再更新本文件，
> `tests/unit/test_native_batchA_acceptance.py` 会逐行校验「报告 = JSON」。

## 1. 新基线

| 项 | 值 |
| --- | --- |
| 仓库 | `lightharness`，`HEAD` = `8ab3cd4` |
| light 编译器 | `19caac406` |
| 日期 | 2026-12-19（采集 `2026-12-19T16:11:25`，全量真编译耗时 484.6s） |
| 平台 | `win32`，Python `3.13.14`，`LIGHT_CLANG` = `C:/Program Files/LLVM/bin/clang.exe` |
| 编译入口 | `native_stubs.dual_track.compile_native_light(search_paths=native_leg_paths(include_gate0=False) + [src, stdlib], optimize_level=0)` |
| 文件清单 | `tests/fixtures/native_phase0/inventory_55.json` 中 `batch == "批A"` 的 30 个文件 |
| 复跑命令 | `python tools/native_batchA_recompile.py`（写 JSON + 打印汇总表）；`--scan-only` 只跑残留扫描 |

## 2. 收口结论（实测）

- 逐文件原生真编译：**通过 25/30，失败 5/30**（0 跳过、0 伪造）。
- 属性式残留扫描（T-0930 §3.2 同正则、同跳过规则）：**16 处**。
- 相对上一轮（2026-12-19 下午 Windows 24/30、残留 16 处）：**通过 24 → 25，残留 16 → 16**；
  但 **30/30 仍未达成**，因此不宣称“批 A 通过”。
- 本轮增量（T-1102 补 低级打开族内建 + 全局函数变量调用；T-1103 宿主 生产挂载 门面；T-1104 流式去 ssl 迁到 流式TLS）：
  新增通过 `src/工具_bash.light`（T-1102 支持全局函数变量调用后整文件编译通过）；旧通过集合 24 个全部仍通过，**无回归**。
- 首错前移：`src/总入口.light` / `src/web服务器.light` 不再卡 `生产挂载`（T-1103），现报 `模块 '_动态加载' 在原生腿不可用`（解析到 `src/_动态加载.py`）；
  `stdlib/路径护栏.light` / `stdlib/代理工具集.light` 不再卡 `低级打开`（T-1102 补齐），现报 `未定义的段落：原子替换`；
  `stdlib/代理运行时.light` 不再卡 `ssl`（T-1104），现报 `流式` 导入 `codecs`。
- 本次在 **Windows（win32）** 上以 LLVM clang 真编译全量 30 文件（light `19caac406`，lightharness `8ab3cd4`），非 macOS。

## 3. 逐文件原生编译结果表（30/30 覆盖）

| # | 文件 | 结果 | 产物字节 / 首错摘要 | 归类 | 属性式残留 |
| ---: | --- | --- | --- | --- | ---: |
| 1 | `src/agent.light` | 通过 | 2524160 bytes | — | 0 |
| 2 | `src/mcp客户端.light` | 通过 | 4172288 bytes | — | 0 |
| 3 | `src/web服务器.light` | 失败 | NativeImportError: 模块 '_动态加载' 在原生腿不可用：解析到的是 Python 文件 'src\_动态加载.py'。原生腿不加载 .py；请在纯光明 (.light) 中实现 '_动态加载' 后再导入。 | 其他 | 0 |
| 4 | `src/任务控制.light` | 通过 | 1316352 bytes | — | 0 |
| 5 | `src/会话存储.light` | 通过 | 1448448 bytes | — | 2 |
| 6 | `src/公共地址.light` | 通过 | 1404928 bytes | — | 0 |
| 7 | `src/前置元数据.light` | 通过 | 1299456 bytes | — | 0 |
| 8 | `src/包清单.light` | 通过 | 1486848 bytes | — | 0 |
| 9 | `src/压缩E5.light` | 通过 | 1884672 bytes | — | 0 |
| 10 | `src/审批.light` | 通过 | 1001984 bytes | — | 0 |
| 11 | `src/工具.light` | 通过 | 3254272 bytes | — | 0 |
| 12 | `src/工具_bash.light` | 通过 | 10504192 bytes | — | 2 |
| 13 | `src/工具_搜索文件.light` | 通过 | 3764224 bytes | — | 0 |
| 14 | `src/工具_路径安全.light` | 通过 | 898048 bytes | — | 0 |
| 15 | `src/总入口.light` | 失败 | NativeImportError: 模块 '_动态加载' 在原生腿不可用：解析到的是 Python 文件 'src\_动态加载.py'。原生腿不加载 .py；请在纯光明 (.light) 中实现 '_动态加载' 后再导入。 | 其他 | 0 |
| 16 | `src/技能目录.light` | 通过 | 4468736 bytes | — | 0 |
| 17 | `src/插件安装.light` | 通过 | 2343936 bytes | — | 0 |
| 18 | `src/权限.light` | 通过 | 760320 bytes | — | 0 |
| 19 | `src/查询工具.light` | 通过 | 3310080 bytes | — | 0 |
| 20 | `stdlib/JSONL.light` | 通过 | 801792 bytes | — | 0 |
| 21 | `stdlib/事件总线.light` | 通过 | 589312 bytes | — | 2 |
| 22 | `stdlib/代理工具集.light` | 失败 | NotImplementedError: 未定义的段落：原子替换（源码行 未知（适配层未保留行号））。本模块已定义：__nested_0__实现读取, __nested_1__实现写入, __nested_2__实现编辑, __nested_3__实现列目录, __nested_4__遍历层, __nested_5__实现搜索, __nested_6__搜索文件, __nested_7__遍历目录, __nested_8__实现命令, _ | 语法不兼容 | 0 |
| 23 | `stdlib/代理运行时.light` | 失败 | NativeImportError: '流式' 导入了 Python 生态/标准库模块 'codecs'，原生腿不加载 Python 生态模块：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 可选路径： 1) 改用 --backend src（解释后端，支持导入 Python 模块）； 2) 为 'codecs' 提供同名纯 | 缺内建 | 0 |
| 24 | `stdlib/套接字.light` | 通过 | 601088 bytes | — | 10 |
| 25 | `stdlib/字符串工具轻量.light` | 通过 | 1371648 bytes | — | 0 |
| 26 | `stdlib/度量.light` | 通过 | 1353216 bytes | — | 0 |
| 27 | `stdlib/插件.light` | 通过 | 681472 bytes | — | 0 |
| 28 | `stdlib/日期时间轻量.light` | 通过 | 583168 bytes | — | 0 |
| 29 | `stdlib/模式校验.light` | 通过 | 1438720 bytes | — | 0 |
| 30 | `stdlib/路径护栏.light` | 失败 | NotImplementedError: 未定义的段落：原子替换（源码行 未知（适配层未保留行号））。本模块已定义：分量表, 分隔符, 在目录树内, 子项表, 子项详表, 归一分隔符, 归一大小写, 是绝对, 是视窗, 本机平台。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |

计数对账：通过 25 + 失败 5 = 30，与清单 30 覆盖一致，无重复、无遗漏。

### 3.1 失败归类汇总

- **语法不兼容**（2）：`stdlib/代理工具集.light`、`stdlib/路径护栏.light`
- **缺内建**（1）：`stdlib/代理运行时.light`
- **其他**（2）：`src/web服务器.light`、`src/总入口.light`

## 4. 失败原因 Top 清单（可直接发卡）

| # | 归类 | 首错 | 命中文件 | 最小复现 | 建议去向 |
| ---: | --- | --- | --- | --- | --- |
| 1 | 其他 | 模块 `_动态加载` 在原生腿不可用（解析到 `src/_动态加载.py`） | `src/总入口.light`、`src/web服务器.light` | 经 `插件启停.light` 静态导入 `_动态加载` | 补纯光明 `_动态加载.light` 或解耦该导入 |
| 2 | 语法不兼容 | `未定义的段落：原子替换` | `stdlib/路径护栏.light`、`stdlib/代理工具集.light` | 见 JSON `files[].error` | 补原生内建或纯光明实现（低级打开族已由 T-1102 补齐） |
| 3 | 缺内建 | `流式` 导入 `codecs` | `stdlib/代理运行时.light`（传递） | `流式.light` 顶层导入 | 去 `codecs` 静态导入（UTF8 增量解码改用纯光明/已有 门面） |

## 5. 属性式残留扫描（T-0930 §3.2 口径）

- 正则：`(os|sys|time|re|socket|selectors|errno|inspect|json|base64|JSON|Base64|HTTP)\.[A-Za-z_\u4e00-\u9fff]`
- 跳过：空行与整行注释（`#` / `//` 开头）；同 T-0932 口径，不做行内注释剥离。
- 命中总数：**16 处**（旧账 112 处），分布如下（其余 26 个文件 0 处）：

| 文件 | 命中数 |
| --- | ---: |
| `src/会话存储.light` | 2 |
| `src/工具_bash.light` | 2 |
| `stdlib/事件总线.light` | 2 |
| `stdlib/套接字.light` | 10 |

说明：残留已不再必然阻断编译——`stdlib/套接字.light`（10 处）、`stdlib/事件总线.light`（2 处）、`src/会话存储.light`（2 处）带着残留仍编译通过；
但按 T-0930 规范仍需清零，它们是 `os/sys/time/re/...` 属性式写法，原生腿拿不到，运行期会走不通。

## 6. 历史（T-0932：11/30）

T-0932（2026-12-16，基线 `lightharness main=2f2b680`，Windows 机器）结论：**11/30 通过、19/30 失败、属性式残留 112 处**，
判定“批 A 收口未通过”，并把阻塞分为四类：空壳门面传递依赖、Python 生态模块直接导入、编译器内置/段落缺口、已通过 11 文件基线。

当时通过的 11 个：`src/前置元数据.light`、`src/审批.light`、`src/权限.light`、`stdlib/JSONL.light`、`stdlib/事件总线.light`、
`stdlib/套接字.light`、`stdlib/字符串工具轻量.light`、`stdlib/度量.light`、`stdlib/插件.light`、`stdlib/日期时间轻量.light`、
`stdlib/模式校验.light`。后续各轮这 11 个全部仍通过。

2026-12-18 Windows 复跑：通过 15/30、失败 15/30、残留 19 处（T-1072/T-1073 落地后新增 `src/会话存储.light`、`src/工具.light`）。

2026-12-19 上午 Windows 复跑：通过 22/30、失败 8/30、残留 17 处（T-1082/1083/1084 落地后新增 `src/agent.light`、`src/mcp客户端.light`、`src/任务控制.light`、`src/压缩E5.light`、`src/工具_搜索文件.light`、`src/工具_路径安全.light`、`src/插件安装.light`）。

2026-12-19 下午 Windows 复跑：通过 24/30、失败 6/30、残留 16 处（T-1093/1094/1095 落地后新增 `src/技能目录.light`、`src/查询工具.light`）；本轮 25/30 的上一轮基线即此。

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
