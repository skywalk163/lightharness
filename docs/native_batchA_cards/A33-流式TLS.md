---
id: T-0931-A33
title: 批 A 子卡：stdlib/流式TLS.light 门面段落化适配
repo: lightharness
base: main
state: draft
needs:
  - python
  - pytest
paths:
  - stdlib/流式TLS.light
verify:
  - python -m pytest -q tests/unit/test_native_facade_convention.py
depends_on:
  - T-0930
  - T-0931
---

# T-0931-A33 批 A 子卡：stdlib/流式TLS.light 门面段落化适配

## 背景

- 源文件：`stdlib/流式TLS.light`（流式TLS），Phase 0c 归属**批 A**，依赖族：socket / selectors / ssl、os / sys / time。
- Python 生态直接导入（需处理）：socket、sys。
- 已有同名门面：socket、sys；缺门面：无。
- 依据：`docs/原生编译_门面适配规范.md`（T-0930）、`tests/fixtures/native_phase0/inventory_55.json`、T-0932 收口门禁。

## 要做什么

1. **依赖导入**：socket: 从 socket 导入 AF_INET, SOCK_STREAM, 创建, bind, listen, accept, recv, 发送, 关闭（常量为零参段落）；sys: 从 sys 导入 argv, platform, exit（零参段落；platform 当前原生 Windows 偏差见 T-0930 §2.2）。
2. **逐调用点改法**（属性式→段落式，不改业务语义）：
- `stdlib/流式TLS.light:36` `设 AF_INET 为 socket.AF_INET` → `socket.AF_INET`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:37` `设 AF_INET6 为 socket.AF_INET6` → `socket.AF_INET6`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:39` `设 SOCK_STREAM 为 socket.SOCK_STREAM` → `socket.SOCK_STREAM`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:40` `设 SOCK_DGRAM 为 socket.SOCK_DGRAM` → `socket.SOCK_DGRAM`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:41` `设 SOL_SOCKET 为 socket.SOL_SOCKET` → `socket.SOL_SOCKET`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:42` `设 SO_REUSEADDR 为 socket.SO_REUSEADDR` → `socket.SO_REUSEADDR`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:43` `设 SO_RCVBUF 为 socket.SO_RCVBUF` → `socket.SO_RCVBUF`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:44` `设 SO_SNDBUF 为 socket.SO_SNDBUF` → `socket.SO_SNDBUF`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:51` `设 原始 为 socket.socket(地址族, 类型)` → `socket.socket`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:83` `设 对 为 socket.socketpair(用族, socket.SOCK_STREAM)` → `socket.socketpair`（按 T-0930 §2 改写）
- `stdlib/流式TLS.light:83` `设 对 为 socket.socketpair(用族, socket.SOCK_STREAM)` → `socket.SOCK_STREAM`（按 T-0930 §2 改写）
3. **无法对齐项**（先登记再决定是否阻塞；不得静默降级）：
- 无
4. **逐文件验收命令**：
   - `$env:TMP='G:\t'; $env:TEMP='G:\t'`（Windows）
   - 原生编译 `stdlib/流式TLS.light`（显式 `native_leg_paths(include_gate0=False)`，按 T-0930 §8.1 模板；逐文件编译通过，记录产物大小）。
   - 两腿对拍单模块冒烟：分别以 src 腿与原生腿执行该模块核心场景（或该模块已有单测/最小驱动），比较关键输出一致；具体冒烟命令：<子卡执行者填写实际命令与期望输出>。
   - 属性式残留自查：按 T-0930 §3.2 grep，目标文件非注释代码 0 命中。
   - 规范自检：`python -m pytest -q tests/unit/test_native_facade_convention.py`
5. **回报模板**：
   - commit sha：<sha>
   - 修改文件清单：`stdlib/流式TLS.light`
   - 属性式→段落式映射/差异：<逐条或 diff 摘要>
   - 自检命令输出：<逐文件编译 OK + 两腿对拍冒烟输出 + grep 0 命中 + pytest 摘要>
   - 未能对齐项/阻塞：<路径:行/表达式/缺口/证据；无则写“无”>
   - 推送远端：origin / github / myrepo（本仓无 openi）

## 不要做什么

- 不修改本卡 `paths` 之外的文件；不铺其他子卡；不新建缺失门面、不写空壳、不改 `light-merge/stdlib`。
- 不改变业务语义；不把 `HTTP` 空壳、`os.path.*`、socket 对象方法等缺口伪报为通过。
- 不把 `.light` 转成 CRLF；不提交真实 API key/凭据。

## 完成标准（DoD）

- `stdlib/流式TLS.light` 中所有 Python 生态属性式导入/调用已按 T-0930 改为门面段落或已验证光明模块，或已在“未能对齐项”登记并按 §4 回报。
- 该文件原生编译通过；两腿对拍单模块冒烟通过（或阻塞点有最小复现与回报）；grep 属性式残留 0 命中；规范自检测试通过。
- 回报字段齐全并推送到 origin / github / myrepo 三远端。

## 证据

- `git diff` 摘要（属性式→段落式逐条）、逐文件原生编译输出、src/native 两腿冒烟输出、grep 自查输出、`python -m pytest -q tests/unit/test_native_facade_convention.py` 结果、commit sha。
