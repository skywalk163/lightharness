# 总入口.light 原生编译双后端一致验收报告（T-1789 · 2027-01-01）

## 1. 结论

**结论：`mismatch`**（三态之一；原生编译成功，但 src 后端与 native 可执行档的冒烟输出不一致）。

- **原生编译：成功**。`src/总入口.light` 经仓内既有 `tools/native_entry_compile_probe.py`（`native_stubs.dual_track.compile_native_light`，LLVM typed 后端，`optimize_level=0`）真编译产出 `总入口.exe`（27,826,688 字节），探针退出码 0，耗时 **152.54s**（探针内部编译耗时 151.23s）。
- **src 后端：失败**。`python 运行.py src/总入口.light` 在 `HARNESS_CMD=help` 与 `HARNESS_CMD=version` 两条输入下均以退出码 **1** 结束、stdout 为空；stderr 报 `名称错误: name '级公开' is not defined`（位置 `src/工具_bash.light:750`，模块「工具_bash」），并伴随 `警告[L-172]`：入口段落「主」声明 1 个形参，src 后端不自动调用带形参入口。
- **native 可执行档：通过**。同一组输入下 native 退出码均为 **0**：`HARNESS_CMD=help` 打印 `=== lightharness CLI 用法（版本 0.1.5-lh） ===` 用法表；`HARNESS_CMD=version` 打印 `0.1.5-lh`。
- **对拍判定：不一致（mismatch）**。两条输入的退出码（src=1 vs native=0）与关键输出（src 空输出 vs native 非空）均不一致，按判据不得判 `consistent`，也不得判 `blocked`（编译未阻塞）。

## 2. 环境与 commit

| 项 | 值 |
|----|----|
| 日期 | 2027-01-01（+08:00，`generated_at=2027-01-01T02:13:08+08:00`） |
| 仓库 / commit | lightharness worktree `T-1789`，commit `be6dfcab10f23bbd731e8b0fc1e3aa3d522d01b3`（main 基线） |
| 平台 | Windows 10（10.0.19045），AMD64，Python 3.13.16 |
| clang | `C:\Program Files\LLVM\bin\clang.EXE` — `clang version 22.1.8` |
| light-merge（编译器） | `G:\dswork\duan-light-merge\light-merge`（自动探测） |
| 产物目录 | `G:\t\native_dual_1789`（仅临时目录，不入仓） |

## 3. 命令原文

验收脚本运行命令：

```sh
python scripts/native_dual_backend_check.py --out-dir G:\t\native_dual_1789 --json-out G:\t\native_dual_1789\result.json --json
```

脚本实际调用的原生编译命令（由结果 JSON `compile.command_text` 记录，退出码 0，耗时 152.54s）：

```sh
python tools/native_entry_compile_probe.py --entry src/总入口.light --out-dir G:\t\native_dual_1789 --optimize-level 0 --json
```

冒烟对拍实际命令（同一组环境变量分别运行两个后端）：

```sh
# src 后端
python 运行.py src/总入口.light
# native 可执行档
G:\t\native_dual_1789\总入口.exe
```

两条输入（入口按源码文件头约定使用 `HARNESS_CMD` 环境变量传递子命令）：

1. `HARNESS_CMD=help`
2. `HARNESS_CMD=version`

## 4. 对拍表

| 输入 | src 退出码 / 关键输出摘要 | native 退出码 / 关键输出摘要 | 是否一致 |
|------|---------------------------|------------------------------|----------|
| `HARNESS_CMD=help` | rc=1；stdout 空；stderr：`名称错误: name '级公开' is not defined`（`src/工具_bash.light:750`，模块「工具_bash」），另有 L-172 带形参入口告警 | rc=0；stdout 以 `=== lightharness CLI 用法（版本 0.1.5-lh） ===` 开头，含 run / dump-config / version / jet-hub / help 用法表；stderr 空 | **否**（退出码不同；stdout 第 1 行起 src `<缺少>` vs native 用法表，差异前 8 处已列） |
| `HARNESS_CMD=version` | rc=1；stdout 空；stderr 同上（`级公开` 未定义） | rc=0；stdout `0.1.5-lh`；stderr 空 | **否**（退出码 src=1 vs native=0；stdout src `<缺少>` vs native `0.1.5-lh`） |

编译记录：

| 项 | 值 |
|----|----|
| 编译命令退出码 | 0 |
| 编译耗时 | 152.54s（探针 JSON `seconds=151.23`） |
| 探针 `all_ok` | true |
| 产物 | `G:\t\native_dual_1789\总入口.exe`（27,826,688 字节，存在且非空） |

## 5. 差异摘要

- 退出码：两条输入均 `src=1`、`native=0`（`exit_code_match=false`）。
- 输出：两条输入均 `src stdout 空`、`native 输出非空`（`output_match=false`）：
  - `help`：native 打印完整 `lightharness CLI 用法（版本 0.1.5-lh）` 表；
  - `version`：native 打印 `0.1.5-lh`。
- src 失败栈摘要（两条输入相同）：`name '级公开' is not defined` @ `src/工具_bash.light:750`（模块「工具_bash」）；同时打印 L-172 告警（「主」声明 1 个形参，src 后端不自动调用）。

## 6. 诚实边界

- 本报告只记录本机（Windows 10 / clang 22.1.8 / Python 3.13.16）本次实跑结果：**原生编译成功，但双后端不一致（mismatch）**；不是 `consistent`，也没有把 src 失败或未测项写成通过。
- 未修改 `src/` 业务代码、未修改 `scripts/shadow_review.py` 等既有脚本、未修改既有测试断言；本卡仅新增 `scripts/native_dual_backend_check.py`、`tests/unit/test_native_dual_backend.py`、本报告。src 后端 `级公开` 未定义问题为基线既有缺陷，按卡面红线不在本卡修源码，留待后续任务处理。
- 未测项：
  - **最小离线对话**未测（需要真实/模拟模型网关与 API 密钥，本验收只覆盖 `help` / `version` 两条无网烟测；结果 JSON `honesty.offline_dialog_tested=false`）。
  - 非 Windows 平台（Linux/macOS/FreeBSD）与其它 clang 版本未复测；`tests/unit/test_native_dual_backend.py` 的真实编译段按仓内约定在无 clang 时 skip 并写明原因。
  - `examples/运行Web服务器.light` 不在本卡验收范围。
- 测试文件 `tests/unit/test_native_dual_backend.py` 的纯函数单测（相同输出→consistent、不同输出→mismatch、编译失败→blocked、坏样例必须判 mismatch）不依赖真实编译；真实编译段在本机有 clang 时实际执行。
- 未写任何 token/密钥；编译产物只落在系统临时目录 `G:\t\native_dual_1789`，不写入仓库。
