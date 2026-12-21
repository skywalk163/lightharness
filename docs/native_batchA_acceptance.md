# 原生编译批 A 收口验收（T-1136 POSIX 复跑刷新：27/27、残留 0）

> 本文件由 `tools/native_batchA_recompile.py` 的实测结果驱动：**逐文件状态与计数全部来自
> `tests/fixtures/native_phase0/batchA_recompile_latest.json`**。改了代码就重跑脚本再更新本文件，
> `tests/unit/test_native_batchA_acceptance.py` 会逐行校验「报告 = JSON」。

## 1. 新基线

| 项 | 值 |
| --- | --- |
| 仓库 | `lightharness`，`HEAD` = `26456d0` |
| light 编译器 | `3280a4d`（`/tmp/lh_run/light`） |
| 日期 | 2026-12-21T16:51:37（全量真编译耗时 301.2s，`linux` 平台） |
| 平台 | `linux`，Python `3.12.11`，`LIGHT_CLANG` = `/usr/bin/clang` |
| 编译入口 | `native_stubs.dual_track.compile_native_light(search_paths=native_leg_paths(include_gate0=False) + [src, stdlib], optimize_level=0)` |
| 文件清单 | `tests/fixtures/native_phase0/inventory_55.json` 中 `batch == "批A"` 的 27 个文件 |
| 复跑命令 | `python tools/native_batchA_recompile.py`（写 JSON + 打印汇总表）；`--scan-only` 只跑残留扫描 |

## 2. 收口结论（实测）

- 逐文件原生真编译：**通过 27/27，失败 0/27**（0 跳过、0 伪造）。
- 属性式残留扫描（T-0930 §3.2 同正则、同跳过规则）：**0 处**（上一轮旧值 16 处、旧账 112 处；旧账残留已清零）。
- **批 A 27/27 原生编译收口达成，且属性式残留清零**（全 27 文件残留 0 处）。
- 四平台支持口径：原生腿跨 Windows / FreeBSD / Linux / macOS（darwin）由 C 头文件宏与 `#ifdef _WIN32` / POSIX 分支提供平台分支，常量真实值由运行期获取不写死；Python 腿使用宿主标准库真值。
- 本轮复跑同时验证了 T-1134 清单刷新后（批 A 30→27）的新基线：批 A 子卡草案、验收报告与清单全部对齐当前 inventory。

## 3. 逐文件原生编译结果表（27/27 覆盖）

| # | 文件 | 结果 | 产物字节 / 首错摘要 | 归类 | 属性式残留 |
| ---: | --- | --- | --- | --- | ---: |
| 1 | `src/agent.light` | 通过 | 2304928 bytes | — | 0 |
| 2 | `src/mcp客户端.light` | 通过 | 3916288 bytes | — | 0 |
| 3 | `src/web服务器.light` | 通过 | 35438328 bytes | — | 0 |
| 4 | `src/会话存储.light` | 通过 | 1244176 bytes | — | 0 |
| 5 | `src/公共地址.light` | 通过 | 1188440 bytes | — | 0 |
| 6 | `src/前置元数据.light` | 通过 | 1075352 bytes | — | 0 |
| 7 | `src/包清单.light` | 通过 | 1267000 bytes | — | 0 |
| 8 | `src/压缩E5.light` | 通过 | 1667872 bytes | — | 0 |
| 9 | `src/审批.light` | 通过 | 801520 bytes | — | 0 |
| 10 | `src/工具.light` | 通过 | 3018000 bytes | — | 0 |
| 11 | `src/工具_bash.light` | 通过 | 10236544 bytes | — | 0 |
| 12 | `src/工具_路径安全.light` | 通过 | 687792 bytes | — | 0 |
| 13 | `src/总入口.light` | 通过 | 26801784 bytes | — | 0 |
| 14 | `src/插件安装.light` | 通过 | 2164840 bytes | — | 0 |
| 15 | `src/查询工具.light` | 通过 | 3081824 bytes | — | 0 |
| 16 | `stdlib/JSONL.light` | 通过 | 601192 bytes | — | 0 |
| 17 | `stdlib/事件总线.light` | 通过 | 385832 bytes | — | 0 |
| 18 | `stdlib/代理工具集.light` | 通过 | 1628480 bytes | — | 0 |
| 19 | `stdlib/代理运行时.light` | 通过 | 2666256 bytes | — | 0 |
| 20 | `stdlib/套接字.light` | 通过 | 421896 bytes | — | 0 |
| 21 | `stdlib/字符串处理.light` | 通过 | 1561824 bytes | — | 0 |
| 22 | `stdlib/字符串工具轻量.light` | 通过 | 1155080 bytes | — | 0 |
| 23 | `stdlib/度量.light` | 通过 | 1129336 bytes | — | 0 |
| 24 | `stdlib/日期时间.light` | 通过 | 398120 bytes | — | 0 |
| 25 | `stdlib/日期时间轻量.light` | 通过 | 390016 bytes | — | 0 |
| 26 | `stdlib/模式校验.light` | 通过 | 1211488 bytes | — | 0 |
| 27 | `stdlib/流式TLS.light` | 通过 | 341944 bytes | — | 0 |

计数对账：通过 27 + 失败 0 = 27，与清单 27 覆盖一致，无重复、无遗漏。

### 3.1 失败归类汇总

- 本轮 0 个失败文件，无失败归类项。

## 4. 失败原因 Top 清单（可直接发卡）

| # | 归类 | 首错 | 命中文件 | 最小复现 | 建议去向 |
| ---: | --- | --- | --- | --- | --- |
| — | — | 本轮 0 失败、0 残留 | — | — | 无需发卡；批 A 收口完成 |

## 5. 属性式残留扫描（T-0930 §3.2 口径）

- 正则：`(os|sys|time|re|socket|selectors|errno|inspect|json|base64|JSON|Base64|HTTP)\.[A-Za-z_\u4e00-\u9fff]`
- 跳过：空行与整行注释（`#` / `//` 开头）；同 T-0932 口径，不做行内注释剥离。
- 命中总数：**0 处**（上一轮旧值 16 处、旧账 112 处）；全 27 个文件均为 0 处。

- 无命中文件。

## 6. 历史（T-0932：11/30）

T-0932（2026-12-16，基线 `lightharness main=2f2b680`，Windows 机器）结论：**11/30 通过、19/30 失败、属性式残留 112 处**，
判定“批 A 收口未通过”，并把阻塞分为四类：空壳门面传递依赖、Python 生态模块直接导入、编译器内置/段落缺口、已通过 11 文件基线。

- 2026-12-19 晚间 Windows 复跑：旧值 28/30、2 失败（`src/web服务器.light` / `src/总入口.light`）、残留 16 处。
- 2026-12-20 上午 Windows 复跑（旧值 T-1128）：30/30 通过、0 失败、残留 0 处。
- 2026-12-21 POSIX 复跑（本轮 T-1136）：**27/27 通过、0 失败、残留 0 处**（T-1134 清单刷新后口径）。

## 7. 复现与验证

```bash
export LIGHT_MERGE=/path/to/light-merge
export LIGHTPLUGIN=/path/to/lightplugin
export LIGHT_CLANG=/path/to/clang
python tools/native_batchA_recompile.py
python tools/native_batchA_recompile.py --scan-only
python -m pytest -q -o addopts="--timeout=300" tests/unit/test_native_batchA_acceptance.py
```

本次采集平台为 `linux`（POSIX Linux）；Windows / FreeBSD / macOS（darwin）未在本机真跑；跨四平台口径见第 2 节（C 宏分支 + Python 腿宿主真值），测试门禁亦可在 darwin/Linux/Windows 上重跑同一脚本刷新。
