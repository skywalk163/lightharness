---
id: T-0931-A12
title: 批 A 子卡：src/工具_bash.light 门面段落化适配
repo: lightharness
base: main
state: draft
needs:
  - python
  - pytest
paths:
  - src/工具_bash.light
verify:
  - python -m pytest -q tests/unit/test_native_facade_convention.py
depends_on:
  - T-0930
  - T-0931
---

# T-0931-A12 批 A 子卡：src/工具_bash.light 门面段落化适配

## 背景

- 源文件：`src/工具_bash.light`（工具_bash），Phase 0c 归属**批 A**，依赖族：re 正则、os / sys / time。
- Python 生态直接导入（需处理）：re、os。
- 已有同名门面：re、os；缺门面：无。
- 依据：`docs/原生编译_门面适配规范.md`（T-0930）、`tests/fixtures/native_phase0/inventory_55.json`、T-0932 收口门禁。

## 要做什么

1. **依赖导入**：re: 从 re 导入 re_匹配/re_搜索/re_替换/re_查找所有/re_转义/re_忽略大小写 等（无 re.match 属性式）；os: 从 os 导入 getenv, setenv（仅环境变量；其余 os.* 属性按 T-0930 §4 回报，不得自造门面）。
2. **逐调用点改法**（属性式→段落式，不改业务语义）：
- `src/工具_bash.light:269` `返回 re.match("[A-Za-z0-9_]", 字符) != 空` → `re.match`（按 T-0930 §2 改写）
- `src/工具_bash.light:377` `如果 字符 == "\\" 且 os.name == "nt":` → `os.name`（按 T-0930 §2 改写）
- `src/工具_bash.light:431` `返回 re.match("[A-Za-z_][A-Za-z0-9_]*$", 名) != 空` → `re.match`（按 T-0930 §2 改写）
- `src/工具_bash.light:438` `返回 os.path.join(主目录(), 截取(路径, 2, 字符串长度(路径)))` → `os.path`（按 T-0930 §2 改写）
- `src/工具_bash.light:453` `如果 os.path.isabs(值):` → `os.path`（按 T-0930 §2 改写）
- `src/工具_bash.light:454` `设 绝对 为 os.path.normpath(值)` → `os.path`（按 T-0930 §2 改写）
- `src/工具_bash.light:456` `设 绝对 为 os.path.normpath(os.path.join(当前, 值))` → `os.path`（按 T-0930 §2 改写）
- `src/工具_bash.light:456` `设 绝对 为 os.path.normpath(os.path.join(当前, 值))` → `os.path`（按 T-0930 §2 改写）
3. **无法对齐项**（先登记再决定是否阻塞；不得静默降级）：
- 无
4. **逐文件验收命令**：
   - `$env:TMP='G:\t'; $env:TEMP='G:\t'`（Windows）
   - 原生编译 `src/工具_bash.light`（显式 `native_leg_paths(include_gate0=False)`，按 T-0930 §8.1 模板；逐文件编译通过，记录产物大小）。
   - 两腿对拍单模块冒烟：分别以 src 腿与原生腿执行该模块核心场景（或该模块已有单测/最小驱动），比较关键输出一致；具体冒烟命令：<子卡执行者填写实际命令与期望输出>。
   - 属性式残留自查：按 T-0930 §3.2 grep，目标文件非注释代码 0 命中。
   - 规范自检：`python -m pytest -q tests/unit/test_native_facade_convention.py`
5. **回报模板**：
   - commit sha：<sha>
   - 修改文件清单：`src/工具_bash.light`
   - 属性式→段落式映射/差异：<逐条或 diff 摘要>
   - 自检命令输出：<逐文件编译 OK + 两腿对拍冒烟输出 + grep 0 命中 + pytest 摘要>
   - 未能对齐项/阻塞：<路径:行/表达式/缺口/证据；无则写“无”>
   - 推送远端：origin / github / myrepo（本仓无 openi）

## 不要做什么

- 不修改本卡 `paths` 之外的文件；不铺其他子卡；不新建缺失门面、不写空壳、不改 `light-merge/stdlib`。
- 不改变业务语义；不把 `HTTP` 空壳、`os.path.*`、socket 对象方法等缺口伪报为通过。
- 不把 `.light` 转成 CRLF；不提交真实 API key/凭据。

## 完成标准（DoD）

- `src/工具_bash.light` 中所有 Python 生态属性式导入/调用已按 T-0930 改为门面段落或已验证光明模块，或已在“未能对齐项”登记并按 §4 回报。
- 该文件原生编译通过；两腿对拍单模块冒烟通过（或阻塞点有最小复现与回报）；grep 属性式残留 0 命中；规范自检测试通过。
- 回报字段齐全并推送到 origin / github / myrepo 三远端。

## 证据

- `git diff` 摘要（属性式→段落式逐条）、逐文件原生编译输出、src/native 两腿冒烟输出、grep 自查输出、`python -m pytest -q tests/unit/test_native_facade_convention.py` 结果、commit sha。
