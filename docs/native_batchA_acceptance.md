# 原生编译批 A 收口验收（T-1071 复跑刷新）

> 本文件由 `tools/native_batchA_recompile.py` 的实测结果驱动：**逐文件状态与计数全部来自
> `tests/fixtures/native_phase0/batchA_recompile_latest.json`**。改了代码就重跑脚本再更新本文件，
> `tests/unit/test_native_batchA_acceptance.py` 会逐行校验「报告 = JSON」。

## 1. 新基线

| 项 | 值 |
| --- | --- |
| 仓库 | `lightharness`，`HEAD` = `54da469` |
| light 编译器 | `d4ed49994` |
| 日期 | 2026-12-19（采集 `2026-12-19T17:31:18`，全量真编译耗时 486.7s） |
| 平台 | `win32`，Python `3.13.14`，`LIGHT_CLANG` = `C:/Program Files/LLVM/bin/clang.exe` |
| 编译入口 | `native_stubs.dual_track.compile_native_light(search_paths=native_leg_paths(include_gate0=False) + [src, stdlib], optimize_level=0)` |
| 文件清单 | `tests/fixtures/native_phase0/inventory_55.json` 中 `batch == "批A"` 的 30 个文件 |
| 复跑命令 | `python tools/native_batchA_recompile.py`（写 JSON + 打印汇总表）；`--scan-only` 只跑残留扫描 |

## 2. 收口结论（实测）

- 逐文件原生真编译：**通过 25/30，失败 5/30**（0 跳过、0 伪造）。
- 属性式残留扫描（T-0930 §3.2 同正则、同跳过规则）：**16 处**。
- 相对上一轮（2026-12-19 傍晚 Windows 25/30、残留 16 处）：**通过 25 → 25（持平），残留 16 → 16**；
  但失败集合已整体前移：上一轮 5 个失败的旧首错在 T-1105/1106/1107 落地后全部消除，暴露出下一层 5 个新首错；**30/30 仍未达成**，不宣称“批 A 通过”。
- 本轮落地（T-1105 补原生内建 `原子替换`；T-1106 新增 `src/_动态加载.light` 门面解耦 `_动态加载`；T-1107 `流式.light` 去 `codecs` 改纯光明 `UTF8增量解码器`）：
  旧首错已消除：`stdlib/路径护栏.light` / `stdlib/代理工具集.light` 不再报 `未定义的段落：原子替换`；`src/总入口.light` / `src/web服务器.light` 不再报 `模块 _动态加载 不可用`；`stdlib/代理运行时.light` 不再报 `流式 导入 codecs`。旧通过 25 个全部仍通过，**无回归**。
- 新首错（下一层）：`src/web服务器.light` → 模块 `日期时间` 的 `stdlib/日期时间.light` 是 decl 0 空壳；`src/总入口.light` → `未定义的段落：造工具调用帧`；
  `stdlib/代理工具集.light` → `未定义的段落：路径存在`；`stdlib/代理运行时.light` → `未定义的段落：类型是字符串`；
  `stdlib/路径护栏.light` → `LLVM IR 验证失败`（`catch_0_420` / `catch_0_454` 基本块缺少终止指令，属编译器 codegen 缺陷）。
- 本次在 **Windows（win32）** 上以 LLVM clang 真编译全量 30 文件（light `d4ed49994`，lightharness `54da469`），非 macOS。

## 3. 逐文件原生编译结果表（30/30 覆盖）

| # | 文件 | 结果 | 产物字节 / 首错摘要 | 归类 | 属性式残留 |
| ---: | --- | --- | --- | --- | ---: |
| 1 | `src/agent.light` | 通过 | 2524160 bytes | — | 0 |
| 2 | `src/mcp客户端.light` | 通过 | 4172288 bytes | — | 0 |
| 3 | `src/web服务器.light` | 失败 | NativeImportError: 模块 '日期时间' 的 'stdlib\日期时间.light' 是 decl 0 空壳（实现在同名 'stdlib\日期时间.py'）。原生腿不加载 Python 实现，请在 .light 里提供真实实现后再导入。 【诊断】源码文本级粗数：段落 0 / 类 0（确为无声明清单）。 | 缺门面 | 0 |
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
| 15 | `src/总入口.light` | 失败 | NotImplementedError: 未定义的段落：造工具调用帧（源码行 未知（适配层未保留行号））。本模块已定义：ASCII字母, ASCII字母数字, ASCII数字, ASCII转Unicode, ASCII转字符, BIG5转UTF8, Base16编码, Base16解码, Base32编码, Base32解码 等共 2624 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run | 语法不兼容 | 0 |
| 16 | `src/技能目录.light` | 通过 | 4468736 bytes | — | 0 |
| 17 | `src/插件安装.light` | 通过 | 2343936 bytes | — | 0 |
| 18 | `src/权限.light` | 通过 | 760320 bytes | — | 0 |
| 19 | `src/查询工具.light` | 通过 | 3310080 bytes | — | 0 |
| 20 | `stdlib/JSONL.light` | 通过 | 801792 bytes | — | 0 |
| 21 | `stdlib/事件总线.light` | 通过 | 589312 bytes | — | 2 |
| 22 | `stdlib/代理工具集.light` | 失败 | NotImplementedError: 未定义的段落：路径存在（源码行 未知（适配层未保留行号））。本模块已定义：__nested_0__实现读取, __nested_1__实现写入, __nested_2__实现编辑, __nested_3__实现列目录, __nested_4__遍历层, __nested_5__实现搜索, __nested_6__搜索文件, __nested_7__遍历目录, __nested_8__实现命令, _ | 语法不兼容 | 0 |
| 23 | `stdlib/代理运行时.light` | 失败 | NotImplementedError: 未定义的段落：类型是字符串（源码行 未知（适配层未保留行号））。本模块已定义：AF_INET, AF_INET6, DefaultSelector, EACCES, EADDRINUSE, EAGAIN, EALREADY, ECONNABORTED, ECONNRESET, EINPROGRESS 等共 196 个。原生后端暂不支持，请用转译后端（python -m cli.light_unif | 语法不兼容 | 0 |
| 24 | `stdlib/套接字.light` | 通过 | 601088 bytes | — | 10 |
| 25 | `stdlib/字符串工具轻量.light` | 通过 | 1371648 bytes | — | 0 |
| 26 | `stdlib/度量.light` | 通过 | 1353216 bytes | — | 0 |
| 27 | `stdlib/插件.light` | 通过 | 681472 bytes | — | 0 |
| 28 | `stdlib/日期时间轻量.light` | 通过 | 583168 bytes | — | 0 |
| 29 | `stdlib/模式校验.light` | 通过 | 1438720 bytes | — | 0 |
| 30 | `stdlib/路径护栏.light` | 失败 | RuntimeError: LLVM IR 验证失败，发现 2 个问题: - 函数 _method_f16_f41: 基本块 'catch_0_420' 缺少终止指令 - 函数 _method_f16_f45: 基本块 'catch_0_454' 缺少终止指令 | 其他 | 0 |

计数对账：通过 25 + 失败 5 = 30，与清单 30 覆盖一致，无重复、无遗漏。

### 3.1 失败归类汇总

- **语法不兼容**（3）：`src/总入口.light`、`stdlib/代理工具集.light`、`stdlib/代理运行时.light`
- **缺门面**（1）：`src/web服务器.light`
- **其他**（1）：`stdlib/路径护栏.light`

## 4. 失败原因 Top 清单（可直接发卡）

| # | 归类 | 首错 | 命中文件 | 最小复现 | 建议去向 |
| ---: | --- | --- | --- | --- | --- |
| 1 | 其他 | `LLVM IR 验证失败`：`catch_0_420` / `catch_0_454` 基本块缺少终止指令 | `stdlib/路径护栏.light` | 见 JSON `files[].error`（`_method_f16_f41` / `_method_f16_f45`） | 编译器卡：补 catch 基本块终止指令（疑似 T-1105 `原子替换` 落地后在 尝试/捕获 链暴露） |
| 2 | 缺门面 | 模块 `日期时间` 的 `stdlib/日期时间.light` 是 decl 0 空壳 | `src/web服务器.light` | 顶层导入链 | 补纯光明 `标准库/日期时间.light` 真实实现（对齐 日期时间.py） |
| 3 | 语法不兼容 | `未定义的段落：造工具调用帧` | `src/总入口.light` | 见 JSON `files[].error` | 定位定义/导入来源，补内建或纯光明实现 |
| 4 | 语法不兼容 | `未定义的段落：路径存在` | `stdlib/代理工具集.light` | 见 JSON `files[].error` | 查定义/导入来源，补内建或改消费方 |
| 5 | 语法不兼容 | `未定义的段落：类型是字符串` | `stdlib/代理运行时.light` | 见 JSON `files[].error` | 查定义/导入来源，补内建或改消费方 |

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

2026-12-19 下午 Windows 复跑：通过 24/30、失败 6/30、残留 16 处（T-1093/1094/1095 落地后新增 `src/技能目录.light`、`src/查询工具.light`）。

2026-12-19 傍晚 Windows 复跑：通过 25/30、失败 5/30、残留 16 处（T-1102/1103/1104 落地后新增 `src/工具_bash.light`）；本轮 25/30 的上一轮基线即此（本轮失败集合已整体前移到下一层首错）。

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
