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

---

## 7. 修复后复跑（T-1817 · 2027-01-01）

> 上一节 T-1789 的 `mismatch` 记录、命令与数据原样保留；本节只记录 light T-1816（`_resolve_local_imports` 预序→后序）修复后的复跑结果。

### 7.1 结论

**结论：`mismatch`**（三态之一；T-1816 修复已生效，src 后端不再报 `级公开` NameError、退出码 0，但存在第二个独立根因导致 stdout 仍与 native 不一致）。

- **T-1816 修复验证（名错误已消除）**：同一脚本、同一入口、同一两条冒烟输入，src 后端 `HARNESS_CMD=help` / `version` 退出码均为 **0**，stdout 空、stderr **不再出现** `名称错误: name '级公开' is not defined`，只剩 `警告[L-172]`（见 7.4）。与 T-1789 的 src rc=1 相比，`级公开` NameError 已修复。
- **原生编译：成功**。探针退出码 0，产物 27,093,192 字节，耗时 206.43s（探针内部 `seconds=205.4`）。
- **第二个根因（导致仍 mismatch）**：入口 `src/总入口.light:1554` 为 `段落 主(命令值=空):`（声明 1 个形参，默认值 `空`）。src 后端按 L-172 约定**不自动调用带形参入口**（只告警，进程 rc=0、无报错、无输出）；native 腿按 T9A 约定自动调用 `主` 并按 argc/argv 传参，因此正常打印用法表 / 版本号。两腿 stdout 仍不一致 → 判定 `mismatch`（非 `consistent`，也非 `blocked`）。
- **在途修复证据（未入仓，已还原）**：临时在 `src/总入口.light` 末尾追加显式调用 `主()` 后，src `HARNESS_CMD=help` stdout（25 行）与 native 归一化后逐字符相等、`HARNESS_CMD=version` stdout 为 `0.1.5-lh` 与 native 相等。但 `src/总入口.light` 不在本卡 paths，按卡面红线未提交该改动，交回另开卡处理。

### 7.2 环境与 commit

| 项 | 值 |
|----|----|
| 日期 | 2027-01-01（+08:00，`generated_at=2027-01-01T11:24:48+08:00`） |
| 仓库 / commit | lightharness worktree `T-1817`，commit `d88dcaa22c5693d9000a04dd6ef8bbb0ae4ca147`（main 基线） |
| 平台 | macOS 12.7.6（Darwin x86_64），Python 3.14.7 |
| clang | `/usr/bin/clang` — `Apple clang version 14.0.0 (clang-1400.0.29.202)` |
| light 编译器 | `origin/task/T-1816` 检出 `31ef3b7b7e7763b1349274f2709bc3b3bf8b6571`（T-1816 已 done、提交待主控 land；复跑时 light `origin/main` 仍为 `d66cb050`，未越权 land，`LIGHT_MERGE` 显式指向该检出） |
| 产物目录 | `/tmp/t1817_out1`（仅临时目录，不入仓） |

### 7.3 命令原文

```sh
LIGHT_MERGE=/tmp/light-t1816 python scripts/native_dual_backend_check.py \
  --out-dir /tmp/t1817_out1 --json-out /tmp/t1817_out1/result.json --json
```

（`/tmp/light-t1816` 为 light 仓 `origin/task/T-1816` 的临时 worktree，HEAD=`31ef3b7b`。）

脚本实际调用的原生编译命令（结果 JSON `compile.command_text`，退出码 0，耗时 206.43s）：

```sh
python tools/native_entry_compile_probe.py --entry src/总入口.light \
  --out-dir /tmp/t1817_out1 --optimize-level 0 --json
```

冒烟对拍（同一组环境变量分别运行两个后端）：

```sh
# src 后端
python 运行.py src/总入口.light
# native 可执行档
/tmp/t1817_out1/总入口
```

两条输入：`HARNESS_CMD=help`、`HARNESS_CMD=version`。

### 7.4 对拍表

| 输入 | src 退出码 / 关键输出摘要 | native 退出码 / 关键输出摘要 | 是否一致 |
|------|---------------------------|------------------------------|----------|
| `HARNESS_CMD=help` | rc=0；stdout 空；stderr 仅 `警告[L-172]`（入口段落「主」声明 1 个形参，src 后端不自动调用带形参的入口，请显式写 `主(...)` 调用） | rc=0；stdout 25 行用法表，以 `=== lightharness CLI 用法（版本 0.1.5-lh） ===` 开头；stderr 空 | **否**（`exit_code_match=true`，`output_match=false`） |
| `HARNESS_CMD=version` | rc=0；stdout 空；stderr 同上 `警告[L-172]` | rc=0；stdout `0.1.5-lh`；stderr 空 | **否**（`exit_code_match=true`，`output_match=false`） |

编译记录：

| 项 | 值 |
|----|----|
| 编译命令退出码 | 0 |
| 编译耗时 | 206.43s（探针 JSON `seconds=205.4`） |
| 探针 `all_ok` | true |
| 产物 | `/tmp/t1817_out1/总入口`（27,093,192 字节，存在且非空） |

### 7.5 差异摘要

- 退出码：两条输入均 `src=0`、`native=0`（`exit_code_match=true`）——T-1789 的 src=1 已随 T-1816 修复消失。
- 输出：两条输入均 `src stdout 空`、`native 输出非空`（`output_match=false`）：
  - `help`：native 打印 25 行 `lightharness CLI 用法（版本 0.1.5-lh）` 表（`src='<缺少>'` 从第 1 行起全部差异）；
  - `version`：native 打印 `0.1.5-lh`。
- src stderr 摘要（两条输入相同，仅此一条）：`警告[L-172]：入口段落「主」声明了 1 个形参，本后端（src）不自动调用带形参的入口——请显式写 主(...) 调用，否则本程序将静默不执行入口（rc=0、无报错、无输出）。`
- 根因定位：`src/总入口.light:1554` `段落 主(命令值=空):`；src 后端 L-172 不自动调用带形参入口，native 腿 T9A 自动调用。
- 试验证据（仅手动验证后已 `git checkout` 还原，未提交）：在 `src/总入口.light` 末尾追加 `主()` 后，src `HARNESS_CMD=help` stdout 25 行与 native 归一化后相等，`version` stdout `0.1.5-lh` 相等。

### 7.6 诚实边界

- 本小节是 **macOS 12.7.6 + Apple clang 14.0.0 + Python 3.14.7** 的本机复跑，不是 T-1789 的 Windows 环境；Windows / FreeBSD / 其它 clang 版本未复测。
- 复跑时 light T-1816 已通过 verify（结果 done）但尚未由主控 land 到 light `origin/main`（仍 `d66cb050`）；本报告使用 `origin/task/T-1816` 分支 head `31ef3b7b` 作为 `LIGHT_MERGE`，未越权执行 land，合入后 main 内容预期等价但未在合入后再跑一遍。
- **结论是 `mismatch`，不是 `consistent`**；未改判定口径、未改断言、未伪造输出。
- 未修改 light 仓；未修改 `src/总入口.light`（不在本卡 paths，试验后已还原）、`src/工具_bash.light` 及其它 `src/*.light`；未改 `scripts/native_dual_backend_check.py` 判定逻辑；既有 10 项纯函数断言未弱化（新增 1 项报告静态断言）。
- 后续建议（交回另开卡）：将 `src/总入口.light` 加入 paths，在入口末尾显式调用 `主()`（或把 `段落 主(命令值=空)` 改为零参入口后显式调用内部函数），使 src 后端 L-172 不再静默；native 侧 `_gen_typed_main` 检测到顶层已调用 `主` 时不会重复调用（需重编复跑确认两腿仍一致）。
- 未测项：**最小离线对话**未测（需真实/模拟模型网关与密钥，本验收只覆盖 `help`/`version` 无网烟测）；`examples/运行Web服务器.light` 不在范围；其它平台未复测。
- 未写任何 token/密钥；编译产物只落在系统临时目录 `/tmp/t1817_out1`，不写入仓库。

---

## 8. 修复后复跑（T-1822 · 2027-01-01）

> 上一节 T-1817 的 `mismatch` 记录、命令与数据原样保留；本节只记录 lightharness 侧入口改造（`段落 主(命令值=空)` → 零参 `段落 主:` + 内部 `段落 执行主(命令值=空)`，修 L-172 第二根因）后的复跑结果。复跑时 light `main` 已含 T-1816（`31ef3b7b7`）。

### 8.1 结论

**结论：`consistent`**（三态之一；原生编译成功，`HARNESS_CMD=help` 与 `version` 两条冒烟输入下 src 后端与 native 可执行档退出码一致且归一化 stdout 逐字符相等，src 侧不再出现 `警告[L-172]`）。

- **L-172 入口静默根因已消除**：`src/总入口.light` 入口段落改为零参 `段落 主:`（内部调用 `执行主(空)`），带形参实现迁到 `段落 执行主(命令值=空):`（保留「命令值 供测试注入」能力，唯一带参调用点 `examples/test_CLI命令面.light` 的 `总入口.主("bogus")` 同步改为 `总入口.执行主("bogus")`）。src 后端对零参入口在 `is_main` 时自动补 `if __name__ == '__main__': 主()`；native 腿 `_gen_typed_main` 对零参 `主` 自动调用；两腿均只调用一次，无重复调用。
- **未用「文件末尾裸写 `主()`」方案**：`src/总入口.light` 被 `src/cli外壳.light` 顶层与大量 `examples/*.light` 导入（`从 总入口 导入 …`），裸调用会在 import 时也执行主流程；零参入口由编译器只在主文件补调用，import 无副作用（回归冒烟见 8.5）。
- **原生编译：成功**。探针退出码 0，产物 `G:\t\t1822_out\总入口.exe` 27,831,808 字节，耗时 257.42s（探针内部 `seconds=255.47`，`all_ok=true`）。
- **对拍：两条输入均一致**（`exit_code_match=true`、`output_match=true`，`differences=[]`）：`help` 两腿均 rc=0、stdout 25 行用法表；`version` 两腿均 rc=0、stdout `0.1.5-lh`；两腿 stderr 均为空。

### 8.2 环境与 commit

| 项 | 值 |
|----|----|
| 日期 | 2027-01-01（+08:00，`generated_at=2027-01-01T12:13:37+08:00`） |
| 仓库 / commit | lightharness worktree `T-1822`，基线 `main` = `57c22a4e95b96b6c318742043c4cbea6c0f7f926` + 本卡未提交改动（`src/总入口.light`、`examples/test_CLI命令面.light`） |
| 平台 | Windows-10-10.0.19045-SP0（AMD64），Python 3.13.16 |
| clang | `C:\Program Files\LLVM\bin\clang.EXE` — `clang version 22.1.8` |
| light 编译器 | light `main` `31ef3b7b7e7763b1349274f2709bc3b3bf8b6571`（含 T-1816 修复） |
| 产物目录 | `G:\t\t1822_out`（仅系统临时目录，不入仓） |

### 8.3 命令原文

```sh
LIGHT_MERGE=G:\dswork\duan-light-merge\light-merge python scripts/native_dual_backend_check.py \
  --out-dir G:\t\t1822_out --json-out G:\t\t1822_out\result.json --json
```

脚本实际调用的原生编译命令（结果 JSON `compile.command_text`，退出码 0，耗时 257.42s）：

```sh
python tools/native_entry_compile_probe.py --entry src/总入口.light \
  --out-dir G:\t\t1822_out --optimize-level 0 --json
```

冒烟对拍（同一组环境变量分别运行两个后端）：

```sh
# src 后端
python 运行.py src/总入口.light
# native 可执行档
G:\t\t1822_out\总入口.exe
```

两条输入：`HARNESS_CMD=help`、`HARNESS_CMD=version`。

### 8.4 对拍表

| 输入 | src 退出码 / 关键输出摘要 | native 退出码 / 关键输出摘要 | 是否一致 |
|------|---------------------------|------------------------------|----------|
| `HARNESS_CMD=help` | rc=0；stdout 25 行用法表，以 `=== lightharness CLI 用法（版本 0.1.5-lh） ===` 开头；stderr 空 | rc=0；stdout 25 行用法表，与 src 逐字符相等；stderr 空 | **是**（`exit_code_match=true`，`output_match=true`，0 处差异） |
| `HARNESS_CMD=version` | rc=0；stdout `0.1.5-lh`；stderr 空 | rc=0；stdout `0.1.5-lh`；stderr 空 | **是**（`exit_code_match=true`，`output_match=true`，0 处差异） |

编译记录：

| 项 | 值 |
|----|----|
| 编译命令退出码 | 0 |
| 编译耗时 | 257.42s（探针 JSON `seconds=255.47`） |
| 探针 `all_ok` | true |
| 产物 | `G:\t\t1822_out\总入口.exe`（27,831,808 字节，存在且非空） |
| 结论 | `consistent`（`编译成功且 2 条冒烟输入 src/native 退出码与关键输出一致`） |

### 8.5 差异摘要与回归冒烟

- 差异：无。两条输入均 `exit_code_match=true`、`output_match=true`、`differences=[]`；src 与 native 的 stderr 均为空（L-172 告警消失）。
- 回归冒烟（同一 worktree，`LIGHT_MERGE` 指向 light `main` `31ef3b7b7`）：
  - `python 运行.py examples/test_CLI命令面.light` → 输出 `test_CLI命令面 PASS`，rc=0（覆盖 `总入口.执行主("bogus")` 未知命令抛出与各命令面断言；import `总入口` 未触发主流程副作用）。
  - `HARNESS_CMD=version python 运行.py examples/运行CLI.light` → 输出 `0.1.5-lh`，rc=0（覆盖 `从 总入口 导入 主` 后显式 `主()` 调用路径）。
  - `HARNESS_CMD=version python 运行.py src/总入口.light` → 输出 `0.1.5-lh`，rc=0，stderr 空；`HARNESS_CMD=help` → 25 行用法表，rc=0。

### 8.6 诚实边界

- 本小节是 **Windows 10（19045）+ clang 22.1.8 + Python 3.13.16** 的本机复跑；macOS / Linux / FreeBSD / 其它 clang 版本未复测。
- 仅覆盖 `HARNESS_CMD=help` / `version` 两条无网烟测；**最小离线对话**未测（需真实/模拟模型网关与密钥）；`examples/运行Web服务器.light` 的 Web 启动路径与 `--host/--port/--cli/--web` 产物旗标路径未在本卡逐条与 native 对拍（只做了 `test_CLI命令面` 回归）。
- 未修改 light 仓：L-172 在 light 编译器中「src 不自动调用带形参入口 / native 按 argc/argv 自动调用带形参入口」的语义分叉仍在，本卡只在 lightharness 入口侧按零参入口约定规避（`执行主(命令值=空)` 保留带参测试注入）。
- 未改 `scripts/native_dual_backend_check.py` 判定口径；未弱化既有断言；未伪造输出；临时编译产物只落在 `G:\t\t1822_out`，不写入仓库；未写任何 token/密钥。
