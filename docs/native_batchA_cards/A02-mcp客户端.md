---
id: T-0931-A02
title: 批 A 子卡：src/mcp客户端.light 门面段落化适配
repo: lightharness
base: main
state: draft
needs:
  - python
  - pytest
paths:
  - src/mcp客户端.light
verify:
  - python -m pytest -q tests/unit/test_native_facade_convention.py
depends_on:
  - T-0930
  - T-0931
---

# T-0931-A02 批 A 子卡：src/mcp客户端.light 门面段落化适配

## 背景

- 源文件：`src/mcp客户端.light`（mcp客户端），Phase 0c 归属**批 A**，依赖族：subprocess / threading、os / sys / time。
- Python 生态直接导入（需处理）：subprocess、threading、time。
- 已有同名门面：time；缺门面：subprocess、threading。
- 依据：`docs/原生编译_门面适配规范.md`（T-0930）、`tests/fixtures/native_phase0/inventory_55.json`、T-0932 收口门禁。

## 要做什么

1. **依赖导入**：subprocess: 按 T-0930 §2 对照；threading: 按 T-0930 §2 对照；time: 从 time 导入 time, time_ns, sleep, sleep_ms, localtime, strftime（strftime 参数顺序为 时刻, 格式）。
2. **逐调用点改法**（属性式→段落式，不改业务语义）：
- `src/mcp客户端.light:152` `time.sleep(退避)` → `time.sleep`（按 T-0930 §2 改写）
- `src/mcp客户端.light:187` `time.sleep(0.02)` → `time.sleep`（按 T-0930 §2 改写）
3. **无法对齐项**（先登记再决定是否阻塞；不得静默降级）：
- `subprocess`：当前无同名可用门面；按 T-0930 §4 回报缺口，不得在本子卡新建门面或空壳。若已有经验证的光明模块可替代，须在改法中列明差异与验证命令。
- `threading`：当前无同名可用门面；按 T-0930 §4 回报缺口，不得在本子卡新建门面或空壳。若已有经验证的光明模块可替代，须在改法中列明差异与验证命令。
4. **逐文件验收命令**：
   - `$env:TMP='G:\t'; $env:TEMP='G:\t'`（Windows）
   - 原生编译 `src/mcp客户端.light`（显式 `native_leg_paths(include_gate0=False)`，按 T-0930 §8.1 模板；逐文件编译通过，记录产物大小）。
   - 两腿对拍单模块冒烟：分别以 src 腿与原生腿执行该模块核心场景（或该模块已有单测/最小驱动），比较关键输出一致；具体冒烟命令：<子卡执行者填写实际命令与期望输出>。
   - 属性式残留自查：按 T-0930 §3.2 grep，目标文件非注释代码 0 命中。
   - 规范自检：`python -m pytest -q tests/unit/test_native_facade_convention.py`
5. **回报模板**：
   - commit sha：<sha>
   - 修改文件清单：`src/mcp客户端.light`
   - 属性式→段落式映射/差异：<逐条或 diff 摘要>
   - 自检命令输出：<逐文件编译 OK + 两腿对拍冒烟输出 + grep 0 命中 + pytest 摘要>
   - 未能对齐项/阻塞：<路径:行/表达式/缺口/证据；无则写“无”>
   - 推送远端：origin / github / myrepo（本仓无 openi）

## 不要做什么

- 不修改本卡 `paths` 之外的文件；不铺其他子卡；不新建缺失门面、不写空壳、不改 `light-merge/stdlib`。
- 不改变业务语义；不把 `HTTP` 空壳、`os.path.*`、socket 对象方法等缺口伪报为通过。
- 不把 `.light` 转成 CRLF；不提交真实 API key/凭据。

## 完成标准（DoD）

- `src/mcp客户端.light` 中所有 Python 生态属性式导入/调用已按 T-0930 改为门面段落或已验证光明模块，或已在“未能对齐项”登记并按 §4 回报。
- 该文件原生编译通过；两腿对拍单模块冒烟通过（或阻塞点有最小复现与回报）；grep 属性式残留 0 命中；规范自检测试通过。
- 回报字段齐全并推送到 origin / github / myrepo 三远端。

## 证据

- `git diff` 摘要（属性式→段落式逐条）、逐文件原生编译输出、src/native 两腿冒烟输出、grep 自查输出、`python -m pytest -q tests/unit/test_native_facade_convention.py` 结果、commit sha。
