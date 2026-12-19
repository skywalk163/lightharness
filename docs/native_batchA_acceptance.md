# 原生编译批 A 收口验收（T-1125 复跑刷新：30/30）

> 本文件由 `tools/native_batchA_recompile.py` 的实测结果驱动：**逐文件状态与计数全部来自
> `tests/fixtures/native_phase0/batchA_recompile_latest.json`**。改了代码就重跑脚本再更新本文件，
> `tests/unit/test_native_batchA_acceptance.py` 会逐行校验「报告 = JSON」。

## 1. 新基线

| 项 | 值 |
| --- | --- |
| 仓库 | `lightharness`，`HEAD` = `bdb1e3c` |
| light 编译器 | `a70514c34`（含 T-1122/T-1123 原生内建补齐） |
| 日期 | 2026-12-20T01:12:34（全量真编译耗时 1101.5s，Windows `win32` 平台） |
| 平台 | `win32`，Python `3.13.14`，`LIGHT_CLANG` = `C:/Program Files/LLVM/bin/clang.exe` |
| 编译入口 | `native_stubs.dual_track.compile_native_light(search_paths=native_leg_paths(include_gate0=False) + [src, stdlib], optimize_level=0)` |
| 文件清单 | `tests/fixtures/native_phase0/inventory_55.json` 中 `batch == "批A"` 的 30 个文件 |
| 复跑命令 | `python tools/native_batchA_recompile.py`（写 JSON + 打印汇总表）；`--scan-only` 只跑残留扫描 |

## 2. 收口结论（实测）

- 逐文件原生真编译：**通过 30/30，失败 0/30**（0 跳过、0 伪造）。
- 属性式残留扫描（T-0930 §3.2 同正则、同跳过规则）：**16 处**（旧账 112 处；残留不阻断本轮原生编译，后续可另立卡清零）。
- **批 A 30/30 原生编译收口达成**（本结论仅指原生编译产出可执行文件通过；不宣称运行期全部功能或属性式残留已清零）。
- 本轮里程碑（2026-12-20 凌晨，自上轮 28/30 起）：
  - **T-1122（light）**：`codegen_typed.py` 新增 `重命名` / `复制文件` 分派，复用既有 `dv_rename_file` / `dv_copy_file`。
  - **T-1123（light）**：`文本` 加入转文本别名、`冻结` 加入深拷贝别名；新增 `复制目录` 与 `查找目录列表` 的 runtime + codegen 分派（`dv_copy_dir` / `dv_find_dir_list`）。
  - **T-1124（lightharness）**：`子进程.light` / `外壳环境.light` 补 `字典项列表` 导入；`共享协议.light` / `目标续跑.light` 补 `字符串全数字` 导入；`文件.light` 删除重复 `段落 原子写文本`，消除原生 `_seg_f24` 重定义。
- 上一轮（2026-12-19 晚 Windows 28/30、残留 16 处）的 2 个失败项 `src/web服务器.light`、`src/总入口.light` 本轮均已通过，旧通过 28 个全部仍通过、无回归。

## 3. 逐文件原生编译结果表（30/30 覆盖）

| # | 文件 | 结果 | 产物字节 / 首错摘要 | 归类 | 属性式残留 |
| ---: | --- | --- | --- | --- | ---: |
| 1 | `src/agent.light` | 通过 | 2533376 bytes | — | 0 |
| 2 | `src/mcp客户端.light` | 通过 | 4180480 bytes | — | 0 |
| 3 | `src/web服务器.light` | 通过 | 36246528 bytes | — | 0 |
| 4 | `src/任务控制.light` | 通过 | 1324032 bytes | — | 0 |
| 5 | `src/会话存储.light` | 通过 | 1456128 bytes | — | 2 |
| 6 | `src/公共地址.light` | 通过 | 1413120 bytes | — | 0 |
| 7 | `src/前置元数据.light` | 通过 | 1307136 bytes | — | 0 |
| 8 | `src/包清单.light` | 通过 | 1495552 bytes | — | 0 |
| 9 | `src/压缩E5.light` | 通过 | 1892864 bytes | — | 0 |
| 10 | `src/审批.light` | 通过 | 1010176 bytes | — | 0 |
| 11 | `src/工具.light` | 通过 | 3262464 bytes | — | 0 |
| 12 | `src/工具_bash.light` | 通过 | 10509824 bytes | — | 2 |
| 13 | `src/工具_搜索文件.light` | 通过 | 3772416 bytes | — | 0 |
| 14 | `src/工具_路径安全.light` | 通过 | 906240 bytes | — | 0 |
| 15 | `src/总入口.light` | 通过 | 27394048 bytes | — | 0 |
| 16 | `src/技能目录.light` | 通过 | 4474368 bytes | — | 0 |
| 17 | `src/插件安装.light` | 通过 | 2350080 bytes | — | 0 |
| 18 | `src/权限.light` | 通过 | 768512 bytes | — | 0 |
| 19 | `src/查询工具.light` | 通过 | 3315712 bytes | — | 0 |
| 20 | `stdlib/JSONL.light` | 通过 | 809984 bytes | — | 0 |
| 21 | `stdlib/事件总线.light` | 通过 | 597504 bytes | — | 2 |
| 22 | `stdlib/代理工具集.light` | 通过 | 1866240 bytes | — | 0 |
| 23 | `stdlib/代理运行时.light` | 通过 | 2917376 bytes | — | 0 |
| 24 | `stdlib/套接字.light` | 通过 | 609280 bytes | — | 10 |
| 25 | `stdlib/字符串工具轻量.light` | 通过 | 1379840 bytes | — | 0 |
| 26 | `stdlib/度量.light` | 通过 | 1361920 bytes | — | 0 |
| 27 | `stdlib/插件.light` | 通过 | 689152 bytes | — | 0 |
| 28 | `stdlib/日期时间轻量.light` | 通过 | 592384 bytes | — | 0 |
| 29 | `stdlib/模式校验.light` | 通过 | 1447424 bytes | — | 0 |
| 30 | `stdlib/路径护栏.light` | 通过 | 684032 bytes | — | 0 |

计数对账：通过 30 + 失败 0 = 30，与清单 30 覆盖一致，无重复、无遗漏。

### 3.1 失败归类汇总

- 本轮 0 个失败文件，无失败归类项。

## 4. 失败原因 Top 清单（可直接发卡）

| # | 归类 | 首错 | 命中文件 | 最小复现 | 建议去向 |
| ---: | --- | --- | --- | --- | --- |
| — | — | 本轮 0 失败 | — | — | 无需发卡；后续仅剩属性式残留 16 处待清零 |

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

说明：残留已不再必然阻断编译——`stdlib/套接字.light`（10 处）、`stdlib/事件总线.light`（2 处）、`src/会话存储.light`（2 处）、`src/工具_bash.light`（2 处）
带着残留仍编译通过；但按 T-0930 规范仍需清零，它们是 `os/sys/time/re/...` 属性式写法，原生腿运行期可能走不通。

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
- 2026-12-20 凌晨 Windows 复跑（本轮 T-1125）：**30/30 通过、0 失败、残留 16 处**（T-1122/T-1123/T-1124 落地后收口）。

## 7. 复现与验证

```powershell
$env:TMP='G:\t'; $env:TEMP='G:\t'; $env:PYTHONIOENCODING='utf-8'
$env:LIGHT_CLANG='C:/Program Files/LLVM/bin/clang.exe'
$env:LIGHT_MERGE='G:\dswork\duan-light-merge\light-merge'
python tools/native_batchA_recompile.py
python -m pytest -q tests/unit/test_native_batchA_acceptance.py
```

本次采集平台为 Windows（`win32`）；测试门禁亦可在 darwin/Linux 上重跑同一脚本刷新。
