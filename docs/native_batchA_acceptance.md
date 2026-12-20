# 原生编译批 A 收口验收（T-1128 复跑刷新：30/30、残留 0）

> 本文件由 `tools/native_batchA_recompile.py` 的实测结果驱动：**逐文件状态与计数全部来自
> `tests/fixtures/native_phase0/batchA_recompile_latest.json`**。改了代码就重跑脚本再更新本文件，
> `tests/unit/test_native_batchA_acceptance.py` 会逐行校验「报告 = JSON」。

## 1. 新基线

| 项 | 值 |
| --- | --- |
| 仓库 | `lightharness`，`HEAD` = `6fa7a53` |
| light 编译器 | `370ed21ea`（含 T-1126 原生内建与 socket 补齐） |
| 日期 | 2026-12-20T10:37:20（全量真编译耗时 1177.5s，Windows `win32` 平台） |
| 平台 | `win32`，Python `3.13.14`，`LIGHT_CLANG` = `C:/Program Files/LLVM/bin/clang.exe` |
| 编译入口 | `native_stubs.dual_track.compile_native_light(search_paths=native_leg_paths(include_gate0=False) + [src, stdlib], optimize_level=0)` |
| 文件清单 | `tests/fixtures/native_phase0/inventory_55.json` 中 `batch == "批A"` 的 30 个文件 |
| 复跑命令 | `python tools/native_batchA_recompile.py`（写 JSON + 打印汇总表）；`--scan-only` 只跑残留扫描 |

## 2. 收口结论（实测）

- 逐文件原生真编译：**通过 30/30，失败 0/30**（0 跳过、0 伪造）。
- 属性式残留扫描（T-0930 §3.2 同正则、同跳过规则）：**0 处**（上一轮旧值 16 处、旧账 112 处；本轮四文件 16 处已全部清零）。
- **批 A 30/30 原生编译收口达成，且属性式残留清零**（全 30 文件残留 0 处）。
- 本轮里程碑（2026-12-20，T-1126/T-1127 合入后全量复跑）：
  - **T-1126（light）**：原生补齐 `写入错误`、模块 `getattr` 属性解析、socket 运行期跨四平台常量与对象式 API（包含 socketpair/getsockopt/gettimeout/recvfrom/sendto 等），并修正 `stdlib/sys.light::platform()` 原生 Windows 判定。
  - **T-1127（lightharness）**：四文件 16 处属性式残留清零——`src/会话存储.light`（`os.replace/getpid` 改 `从 os 导入 replace, getpid`）、`src/工具_bash.light`（`os.path.*` 改内建 `绝对路径/连接路径`，平台判定改 `getattr(sys, "platform", "") == "win32"`）、`stdlib/事件总线.light`（stderr 改 `写入错误`）、`stdlib/套接字.light`（常量与工厂全改 `getattr + 取属性值`）。
  - **四平台支持口径**：原生腿跨 Windows / FreeBSD / Linux / macOS 由 C 头文件宏与 `#ifdef _WIN32` / POSIX 分支提供平台分支，常量真实值由运行期获取不写死；Python 腿使用宿主标准库真值。
- 上一轮（T-1125：30/30 通过、0 失败、残留 16 处）的 30 个通过文件本轮全部仍通过、无回归。

## 3. 逐文件原生编译结果表（30/30 覆盖）

| # | 文件 | 结果 | 产物字节 / 首错摘要 | 归类 | 属性式残留 |
| ---: | --- | --- | --- | --- | ---: |
| 1 | `src/agent.light` | 通过 | 2536960 bytes | — | 0 |
| 2 | `src/mcp客户端.light` | 通过 | 4184576 bytes | — | 0 |
| 3 | `src/web服务器.light` | 通过 | 36260864 bytes | — | 0 |
| 4 | `src/任务控制.light` | 通过 | 1328640 bytes | — | 0 |
| 5 | `src/会话存储.light` | 通过 | 1460224 bytes | — | 0 |
| 6 | `src/公共地址.light` | 通过 | 1417216 bytes | — | 0 |
| 7 | `src/前置元数据.light` | 通过 | 1312256 bytes | — | 0 |
| 8 | `src/包清单.light` | 通过 | 1500160 bytes | — | 0 |
| 9 | `src/压缩E5.light` | 通过 | 1896960 bytes | — | 0 |
| 10 | `src/审批.light` | 通过 | 1014272 bytes | — | 0 |
| 11 | `src/工具.light` | 通过 | 3267072 bytes | — | 0 |
| 12 | `src/工具_bash.light` | 通过 | 10500608 bytes | — | 0 |
| 13 | `src/工具_搜索文件.light` | 通过 | 3777024 bytes | — | 0 |
| 14 | `src/工具_路径安全.light` | 通过 | 910848 bytes | — | 0 |
| 15 | `src/总入口.light` | 通过 | 27409408 bytes | — | 0 |
| 16 | `src/技能目录.light` | 通过 | 4478976 bytes | — | 0 |
| 17 | `src/插件安装.light` | 通过 | 2355200 bytes | — | 0 |
| 18 | `src/权限.light` | 通过 | 773120 bytes | — | 0 |
| 19 | `src/查询工具.light` | 通过 | 3320832 bytes | — | 0 |
| 20 | `stdlib/JSONL.light` | 通过 | 814080 bytes | — | 0 |
| 21 | `stdlib/事件总线.light` | 通过 | 594432 bytes | — | 0 |
| 22 | `stdlib/代理工具集.light` | 通过 | 1870336 bytes | — | 0 |
| 23 | `stdlib/代理运行时.light` | 通过 | 2928640 bytes | — | 0 |
| 24 | `stdlib/套接字.light` | 通过 | 622080 bytes | — | 0 |
| 25 | `stdlib/字符串工具轻量.light` | 通过 | 1384448 bytes | — | 0 |
| 26 | `stdlib/度量.light` | 通过 | 1366016 bytes | — | 0 |
| 27 | `stdlib/插件.light` | 通过 | 686080 bytes | — | 0 |
| 28 | `stdlib/日期时间轻量.light` | 通过 | 595968 bytes | — | 0 |
| 29 | `stdlib/模式校验.light` | 通过 | 1451520 bytes | — | 0 |
| 30 | `stdlib/路径护栏.light` | 通过 | 688640 bytes | — | 0 |

计数对账：通过 30 + 失败 0 = 30，与清单 30 覆盖一致，无重复、无遗漏。

### 3.1 失败归类汇总

- 本轮 0 个失败文件，无失败归类项。

## 4. 失败原因 Top 清单（可直接发卡）

| # | 归类 | 首错 | 命中文件 | 最小复现 | 建议去向 |
| ---: | --- | --- | --- | --- | --- |
| — | — | 本轮 0 失败、0 残留 | — | — | 无需发卡；批 A 收口完成 |

## 5. 属性式残留扫描（T-0930 §3.2 口径）

- 正则：`(os|sys|time|re|socket|selectors|errno|inspect|json|base64|JSON|Base64|HTTP)\.[A-Za-z_\u4e00-\u9fff]`
- 跳过：空行与整行注释（`#` / `//` 开头）；同 T-0932 口径，不做行内注释剥离。
- 命中总数：**0 处**（上一轮旧值 16 处、旧账 112 处）；全 30 个文件均为 0 处：

- 无命中文件（`src/会话存储.light` / `src/工具_bash.light` / `stdlib/事件总线.light` / `stdlib/套接字.light` 已由 T-1127 清零）。

## 6. 历史（T-0932：11/30）

T-0932（2026-12-16，基线 `lightharness main=2f2b680`，Windows 机器）结论：**11/30 通过、19/30 失败、属性式残留 112 处**，
判定“批 A 收口未通过”，并把阻塞分为四类：空壳门面传递依赖、Python 生态模块直接导入、编译器内置/段落缺口、已通过 11 文件基线。

当时通过的 11 个：`src/前置元数据.light`、`src/审批.light`、`src/权限.light`、`stdlib/JSONL.light`、`stdlib/事件总线.light`、
`stdlib/套接字.light`、`stdlib/字符串工具轻量.light`、`stdlib/度量.light`、`stdlib/插件.light`、`stdlib/日期时间轻量.light`、
`stdlib/模式校验.light`。后续各轮这 11 个全部仍通过。

- 2026-12-18 Windows 复跑：旧值 15/30、15 失败、残留 19 处。
- 2026-12-19 上午 Windows 复跑：旧值 22/30、8 失败、残留 17 处。
- 2026-12-19 下午 Windows 复跑：旧值 24/30、6 失败、残留 16 处。
- 2026-12-19 傍晚 Windows 复跑：旧值 25/30、5 失败、残留 16 处。
- 2026-12-19 晚间 Windows 复跑：旧值 28/30、2 失败（`src/web服务器.light` / `src/总入口.light`）、残留 16 处。
- 2026-12-20 凌晨 Windows 复跑（旧值 T-1125）：30/30 通过、0 失败、残留 16 处（T-1122/T-1123/T-1124 落地后收口）。
- 2026-12-20 上午 Windows 复跑（本轮 T-1128）：**30/30 通过、0 失败、残留 0 处**（T-1126/T-1127 落地后全量复跑刷新）。

## 7. 复现与验证

```powershell
$env:TMP='G:\t'; $env:TEMP='G:\t'; $env:PYTHONIOENCODING='utf-8'
$env:LIGHT_CLANG='C:/Program Files/LLVM/bin/clang.exe'
$env:LIGHT_MERGE='G:\dswork\duan-light-merge\light-merge'
python tools/native_batchA_recompile.py
python tools/native_batchA_recompile.py --scan-only
python -m pytest -q -o addopts="--timeout=300" tests/unit/test_native_batchA_acceptance.py
```

本次采集平台为 Windows（`win32`），Linux / FreeBSD / macOS（darwin）未在本机真跑；跨四平台口径见第 2 节（C 宏分支 + Python 腿宿主真值），测试门禁亦可在 darwin/Linux 上重跑同一脚本刷新。
