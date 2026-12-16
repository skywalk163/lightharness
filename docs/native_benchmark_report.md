# 原生性能基准报告（T-0942）

脚本：`scripts/ci/benchmark_native.py`
门禁：`tests/unit/test_native_benchmark_slo.py`

## 1. SLO 阈值表

| 指标 | 阈值 | 口径 |
| --- | --- | --- |
| `cold_start_ms` 冷启动 | `< 1000` ms | 进程启动到完成最小冒烟退出 |
| `ttfb_ms` 首字节 | `<= CPython ttfb_ms` | 不劣于 CPython 基线 |
| `concurrency` 并发 | `>= 200` | 并发连接/请求数 |
| `idle_rss_mb` 空载内存 | `<= 30` MB | 空闲常驻集 |
| `e2e_ms` 端到端 | `<= Nuitka e2e_ms` | 不劣于 Nuitka 8.2MB 产物基线 |

## 2. 报告字段

`label`、`command`、`returncode`、`cold_start_ms`、`idle_rss_mb`、`ttfb_ms`、
`concurrency`、`e2e_ms`、`measured_at`、`artifact_present`，外加 `evaluation`
（逐项 `pass` / `fail` / `skip` 与 `overall`）。

## 3. 对照矩阵（当前状态）

| 测点 | 产物 | 冷启动 | TTFB | 并发 | 空载 RSS | 端到端 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CPython 源码运行 | `运行.py` / venv | 可由 `--bench-command` 实测 | 待本地 server 测 | 待压测 | 待采样 | 待测 | 可重测 |
| Nuitka 混合（约 8.2MB） | 既有 `nuitka_out/` | 待本机重测 | 待测 | 待测 | 待测 | 基线参考 | 基线 |
| 原生 EXE（光明编译器） | 待产出 | — | — | — | — | — | **skipped / blocked** |

说明：

- 当前 Gate 0 No-Go 导致批 B1/B2/B3 原生阻断尚未解除，原生 EXE 未产出，原生列
  **不伪报**任何测量数值，状态记为 `skipped`/`blocked`；
- 运行 `python scripts/ci/benchmark_native.py` 无原生产物时输出
  `no_artifact_skipped` 并验证阈值表与报告字段齐全；
- 获得原生产物后按同机、同负载、同预热口径重测并回填本表。

## 4. 重测命令

```bash
python scripts/ci/benchmark_native.py --thresholds
python scripts/ci/benchmark_native.py --bench-command "python 运行.py --help" --label cpython
python scripts/ci/benchmark_native.py --bench-command "dist/lightharness-windows-x64.exe --help" --label native
```

Windows 本机 pytest 需设置短路径 `TMP/TEMP=G:\t` 并使用仓库 venv Python。