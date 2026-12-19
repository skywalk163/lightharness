# 原生编译批 A 收口验收（T-1071 复跑刷新）

> 本文件由 `tools/native_batchA_recompile.py` 的实测结果驱动：**逐文件状态与计数全部来自
> `tests/fixtures/native_phase0/batchA_recompile_latest.json`**。改了代码就重跑脚本再更新本文件，
> `tests/unit/test_native_batchA_acceptance.py` 会逐行校验「报告 = JSON」。

## 1. 新基线

| 项 | 值 |
| --- | --- |
| 仓库 | `lightharness`，`HEAD` = `fc7123d` |
| light 编译器 | `b40e1f8b4` |
| 日期 | 2026-12-19（采集 `2026-12-19T19:27:01`，全量真编译耗时 560.7s） |
| 平台 | `win32`，Python `3.13.14`，`LIGHT_CLANG` = `C:/Program Files/LLVM/bin/clang.exe` |
| 编译入口 | `native_stubs.dual_track.compile_native_light(search_paths=native_leg_paths(include_gate0=False) + [src, stdlib], optimize_level=0)` |
| 文件清单 | `tests/fixtures/native_phase0/inventory_55.json` 中 `batch == "批A"` 的 30 个文件 |
| 复跑命令 | `python tools/native_batchA_recompile.py`（写 JSON + 打印汇总表）；`--scan-only` 只跑残留扫描 |

## 2. 收口结论（实测）

- 逐文件原生真编译：**通过 28/30，失败 2/30**（0 跳过、0 伪造）。
- 属性式残留扫描（T-0930 §3.2 同正则、同跳过规则）：**16 处**。
- 相对上一轮（2026-12-19 傍晚 Windows 25/30、残留 16 处）：**通过 25 → 28（+3），残留 16 → 16**；
  上一轮 5 个失败中 3 个转通过（`stdlib/路径护栏.light`、`stdlib/代理工具集.light`、`stdlib/代理运行时.light`），其余 2 个首错继续前移；**30/30 仍未达成**，不宣称“批 A 通过”。
- 本轮落地（T-1108/T-1113 light：捕获块 `跳过` 终止、类方法无前缀兄弟调用、`路径存在` 内建、`在/不在/包含` 成员判断、`repr`、`字符串截取`、`是负零` + 一元负号 fneg；T-1109/T-1114 lightharness：`stdlib/日期时间.light` 真实实现、`stdlib/系统接口.light` 门面、`stdlib/环境.light` 真实实现；并在 Windows 本机补宽字符路径/空值环境变量三态/负时间戳格式化兜底）：
  旧首错已全部消除：`路径护栏` LLVM IR 验证失败、`总入口` 造工具调用帧/是负零、`代理运行时` 类型是字符串、`代理工具集` 路径存在、`web服务器` 日期时间/环境 空壳均不再复现。旧通过 25 个全部仍通过，**无回归**。
- 新首错（下一层，仅剩 2 个）：`src/web服务器.light` → `未定义的段落：读取行`（缺原生内建，Python 腿 `builtins.py:453`）；
  `src/总入口.light` → `未定义的段落：字典值列表`（`src/总入口.light:63` 从 内置核心字典 只导入 字典键列表/字典包含键/字典获取，`src/代理团队.light:188` 等调用 字典值列表；`.light:32` 已有实现但未进导入链）。
- 本次在 **Windows（win32）** 上以 LLVM clang 真编译全量 30 文件（light `b40e1f8b4`，lightharness `fc7123d`），非 macOS。

## 3. 逐文件原生编译结果表（30/30 覆盖）

| # | 文件 | 结果 | 产物字节 / 首错摘要 | 归类 | 属性式残留 |
| ---: | --- | --- | --- | --- | ---: |
| 1 | `src/agent.light` | 通过 | 2531328 bytes | — | 0 |
| 2 | `src/mcp客户端.light` | 通过 | 4178432 bytes | — | 0 |
| 3 | `src/web服务器.light` | 失败 | NotImplementedError: 未定义的段落：读取行（源码行 未知（适配层未保留行号））。本模块已定义：AF_INET, AF_INET6, ASCII字母, ASCII字母数字, ASCII数字, ASCII转Unicode, ASCII转字符, BIG5转UTF8, Base16编码, Base16解码 等共 3280 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |
| 4 | `src/任务控制.light` | 通过 | 1322496 bytes | — | 0 |
| 5 | `src/会话存储.light` | 通过 | 1454080 bytes | — | 2 |
| 6 | `src/公共地址.light` | 通过 | 1411072 bytes | — | 0 |
| 7 | `src/前置元数据.light` | 通过 | 1305088 bytes | — | 0 |
| 8 | `src/包清单.light` | 通过 | 1493504 bytes | — | 0 |
| 9 | `src/压缩E5.light` | 通过 | 1890816 bytes | — | 0 |
| 10 | `src/审批.light` | 通过 | 1008640 bytes | — | 0 |
| 11 | `src/工具.light` | 通过 | 3260928 bytes | — | 0 |
| 12 | `src/工具_bash.light` | 通过 | 10509824 bytes | — | 2 |
| 13 | `src/工具_搜索文件.light` | 通过 | 3770880 bytes | — | 0 |
| 14 | `src/工具_路径安全.light` | 通过 | 904192 bytes | — | 0 |
| 15 | `src/总入口.light` | 失败 | NotImplementedError: 未定义的段落：字典值列表（源码行 未知（适配层未保留行号））。本模块已定义：ASCII字母, ASCII字母数字, ASCII数字, ASCII转Unicode, ASCII转字符, BIG5转UTF8, Base16编码, Base16解码, Base32编码, Base32解码 等共 2624 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 语法不兼容 | 0 |
| 16 | `src/技能目录.light` | 通过 | 4474368 bytes | — | 0 |
| 17 | `src/插件安装.light` | 通过 | 2350080 bytes | — | 0 |
| 18 | `src/权限.light` | 通过 | 766464 bytes | — | 0 |
| 19 | `src/查询工具.light` | 通过 | 3315712 bytes | — | 0 |
| 20 | `stdlib/JSONL.light` | 通过 | 807936 bytes | — | 0 |
| 21 | `stdlib/事件总线.light` | 通过 | 595456 bytes | — | 2 |
| 22 | `stdlib/代理工具集.light` | 通过 | 1864192 bytes | — | 0 |
| 23 | `stdlib/代理运行时.light` | 通过 | 2915840 bytes | — | 0 |
| 24 | `stdlib/套接字.light` | 通过 | 607232 bytes | — | 10 |
| 25 | `stdlib/字符串工具轻量.light` | 通过 | 1377792 bytes | — | 0 |
| 26 | `stdlib/度量.light` | 通过 | 1359872 bytes | — | 0 |
| 27 | `stdlib/插件.light` | 通过 | 687104 bytes | — | 0 |
| 28 | `stdlib/日期时间轻量.light` | 通过 | 590336 bytes | — | 0 |
| 29 | `stdlib/模式校验.light` | 通过 | 1445376 bytes | — | 0 |
| 30 | `stdlib/路径护栏.light` | 通过 | 682496 bytes | — | 0 |

计数对账：通过 28 + 失败 2 = 30，与清单 30 覆盖一致，无重复、无遗漏。

### 3.1 失败归类汇总

- **语法不兼容**（2）：`src/web服务器.light`、`src/总入口.light`

## 4. 失败原因 Top 清单（可直接发卡）

| # | 归类 | 首错 | 命中文件 | 最小复现 | 建议去向 |
| ---: | --- | --- | --- | --- | --- |
| 1 | 语法不兼容 | `未定义的段落：读取行` | `src/web服务器.light` | 见 JSON `files[].error`（`stdlib/总入口` 链路 `总入口.light:954` / `cli外壳.light:172` 调用） | light 原生内建补 `读取行`（stdin 读取一行，Python 腿 `stdlib/builtins.py:453`） |
| 2 | 语法不兼容 | `未定义的段落：字典值列表` | `src/总入口.light` | 见 JSON `files[].error`（`src/代理团队.light:188` 等） | lightharness 消费方导入缺口：`src/总入口.light:63` 只导入 字典键列表/字典包含键/字典获取，补上 `字典值列表`（`stdlib/内置核心字典.light:32` 已有实现） |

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

2026-12-19 晚间 Windows 复跑：通过 28/30、失败 2/30、残留 16 处（T-1108/1109/1113/1114 落地并补 Windows 宽字符路径/空值环境变量/负时间戳兜底后，新增 `stdlib/路径护栏.light`、`stdlib/代理工具集.light`、`stdlib/代理运行时.light`）。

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
