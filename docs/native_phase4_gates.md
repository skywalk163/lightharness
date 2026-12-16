# 阶段四原生门禁（T-0940）

本文件定义并登记 lightharness 阶段四门禁：双轨隔离门禁、两腿对拍门禁、
原生 mock 全链路冒烟、可执行性矩阵与 CI 接入。对应测试：

- `tests/unit/test_native_dual_track_gate.py`
- `tests/unit/test_native_native_smoke.py`
- `tests/unit/test_native_crash_diagnostics.py`（T-0941）
- `tests/unit/test_native_security_gate.py`（T-0941）

## 1. 双轨隔离门禁

- **src 腿路径**：`dual_track.src_leg_paths()` 只包含项目 `src/`、`stdlib/` 与
  `light-merge/stdlib`，**绝不含 `native_stubs`**；
- **原生腿路径**：`dual_track.native_leg_paths()` 以 `native_stubs` 前置，Gate0 桩
  仅通过 `include_gate0=True` 显式加入；
- **业务源码隔离红线**：`src/`、`stdlib/` 下 `.light` 文件不得出现 `native_stubs`
  引用；测试桩仅作为测试/CI 驱动，不进入 Light 导入闭包；
- 门禁失败即整批红，不允许跳过或静默降级。

## 2. 两腿对拍门禁

- 使用 `dual_track.dual_track_maps(entry)` / `dual_track_diff(entry)` 对同一入口
  产出 src 腿与原生腿的导入解析快照，比较差异；
- 对拍范围：批 A 已通过文件、Gate0 可编译模块、最小原生 hello 程序；
- 已知差异必须显式列入基线（例如 Python 生态模块 `asyncio` / `subprocess` 在
  原生腿被登记为阻断），不得把“未解析”当成“通过”；
- mock LLM 回放仅使用 `tests/fixtures/native_phase0/` 录制数据，不发真实网络请求。

## 3. 原生 mock 全链路冒烟

- 最小链路：纯 Light 源文件 → `compile_native_light(..., search_paths=native_leg_paths(include_gate0=True))`
  → 生成原生 EXE → `run_native` 执行 → 校验退出码与标准输出；
- 两次编译同一源文件需产生一致输出（确定性检查）；
- 全链路冒烟不依赖外部 API key；真实 LLM API 验收按 T-0936/T-0941 口径单列为 `pending`。

## 4. 可执行性矩阵

| 门禁 | 测试文件 | 依赖 | 当前状态 |
| --- | --- | --- | --- |
| 双轨隔离 | `tests/unit/test_native_dual_track_gate.py` | light-merge 路径解析 | 可执行 |
| 两腿对拍 | `tests/unit/test_native_dual_track_gate.py` + `native_stubs/dual_track.py` | Phase 0 fixture | 部分差异显式登记 |
| 原生冒烟 | `tests/unit/test_native_native_smoke.py` | 光明编译器 | 本机通过；CI 依赖检出 light |
| 安全降级 | `tests/unit/test_native_security_gate.py` | T-0941 | 见 T-0941 |
| 崩溃诊断 | `tests/unit/test_native_crash_diagnostics.py` | T-0941 | 见 T-0941 |
| 日志脱敏 | `scripts/ci/check_log_redaction.py` | 纯 Python | 可执行 |

平台可执行性：Windows x64 本机已验证编译/运行；Linux/macOS 由 CI 或各平台构建机执行，
无构建机时不伪报。

## 5. CI 接入

`.github/workflows/ci.yml` 在既有 `test` job 中新增：

1. `python scripts/ci/check_log_redaction.py --self-test`（日志脱敏自检）；
2. `python -m pytest -q -o addopts="" tests/unit/test_native_dual_track_gate.py
   tests/unit/test_native_native_smoke.py tests/unit/test_native_crash_diagnostics.py
   tests/unit/test_native_security_gate.py`（原生门禁批次，设置 `LIGHT_MERGE`）。

注意：CI 原有全量测试仍硬依赖同级 `light`、`lightplugin` 检出，缺任一仓必须红，
不得 skip。原生门禁失败同样使 job 失败，并随既有 `ci-failure-logs` 上传日志。