# Phase 0 · 0c 报告：真后端基线冻结 + 录制回放 LLM mock + 终版 55 文件清单

生成日期：2026-12-16  
任务：T-0926  
产物路径：`docs/native_phase0_0c.md`、`tests/unit/test_native_phase0_0c.py`、`tests/fixtures/native_phase0/`、`scripts/ci/native_phase0_inventory.py`。

## 1. 真后端行为基线（冻结为可复验 fixture）

- 采集入口：`运行.py examples/运行Web服务器.light`，后端 = src（`light run`/转译后端），上游指向仅绑定 `127.0.0.1` 的本地 OpenAI 兼容桩（不访问外网）。
- 采集流程：**登录 → 建会话 → 发消息（流式）→ 工具调用（读文件 pytest.ini）→ 第二轮文本收尾 → 会话详情 / JSONL**。
- 冻结文件：`tests/fixtures/native_phase0/baseline_flow.json`（已脱敏：token 占位、会话 id 归一、工具结果截断、不含 Authorization/密钥）。
- HTTP 响应快照：登录 `200`（text/html, 19307 bytes）、建会话 `200`、流式对话 `200`（text/event-stream; charset=utf-8）、会话详情 `200`。
- SSE 帧快照：共 10 帧，种类顺序 = `会话 → assistant_delta → 工具调用 → 工具状态 → 工具结果 → 统计 → assistant_delta → 统计 → 会话 → [DONE]`；含 `工具调用`（工具名=`读文件`，参数=`{"路径":"pytest.ini"}`）、`工具状态`、`工具结果`、两段 `assistant` 增量与 `[DONE]`。
- 会话数据快照：`session_baseline_0001` 消息角色 = `user、assistant`，最终答复 = `配置已读取，基线完成。`；JSONL 快照含 user sent / assistant completed 两条。

### 1.1 基线 fixture 结构与校验口径

- `steps[]` 顺序固定为 `login → create_session → chat_stream → session_detail`；每步保留 request 与 response（状态/关键头/体或 SSE 帧）。
- 易变字段（真实时间、session id、token）已归一为固定占位，便于回放对比；工具结果正文保留前 120 字符并标 `截断=true`。
- 测试 `tests/unit/test_native_phase0_0c.py` 校验步骤存在、状态码/内容类型、帧种类顺序、工具调用字段、会话角色与最终文本，并对敏感字段做脱敏扫描。

## 2. 录制-回放 LLM mock

- 数据：`tests/fixtures/native_phase0/mock_llm_recordings.json`（2 条录制：`round-1-tool-call`、`round-2-final-text`；按请求 `messages` 是否含 `role=tool` 匹配）。
- 入口模块：`tests/fixtures/native_phase0/replay_llm.py`
  - 测试侧：`ReplayLLM().replay(body)` / `.events(body)` 直接回放；`ReplayServer().start()` 起本地线程服务。
  - 原生产物侧：命令行 `python tests/fixtures/native_phase0/replay_llm.py --port 0 --port-file <file>` 打印 `REPLAY_LLM_READY <url>`；将 `HARNESS_ENDPOINT` 指向该本地 `/v1/chat/completions`，原生可执行文件即可离线回放。
  - 绑定地址仅 `127.0.0.1`，不访问外部网络，不消耗真实 token。
  - 脱敏：录制数据只含响应 chunk 与匹配规则，无 API key / Authorization / Bearer / 真实账号；服务器不打印请求头明文。

## 3. 终版 55 文件清单（md + JSON + 扫描脚本）

- 扫描脚本：`scripts/ci/native_phase0_inventory.py`；终版 JSON：`tests/fixtures/native_phase0/inventory_55.json`。
- 口径：src + stdlib 顶层 `.light`（共 381 个：src 291 + stdlib 90）按 Python 生态标准库名扫描，导入行去重、大小写敏感（`JSON`/`HTTP`/`Base64` 视为光明模块）。
- **去重后真依赖 = 55 文件（src 35 + stdlib 20）**；处置批次分布：{"批A": 30, "批D": 4, "批B": 11, "批C": 3, "批0": 7}。

| # | 文件路径 | Python 导入 | 依赖族 | 已有同名门面 | 缺失门面 | 处置批次 | 处置方式 |
|---:|---|---|---|---|---|---|---|
| 1 | `src/agent.light` | time | os / sys / time | time | — | 批A | 纯光明化 |
| 2 | `src/e2b客户端.light` | subprocess | subprocess / threading | — | subprocess | 批D | 降级桩 |
| 3 | `src/mcp客户端.light` | subprocess、threading、time | subprocess / threading、os / sys / time | time | subprocess、threading | 批A | 纯光明化 |
| 4 | `src/web服务器.light` | time | os / sys / time | time | — | 批A | 纯光明化 |
| 5 | `src/中止.light` | asyncio | asyncio 事件循环 | — | asyncio | 批B | 纯光明化 |
| 6 | `src/代码运行时.light` | subprocess | subprocess / threading | — | subprocess | 批D | 降级桩 |
| 7 | `src/任务控制.light` | os、signal | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | os | signal | 批A | 纯光明化 |
| 8 | `src/会话存储.light` | time、os、traceback | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | time、os | traceback | 批A | 纯光明化 |
| 9 | `src/公共地址.light` | re | re 正则 | re | — | 批A | 纯光明化 |
| 10 | `src/前置元数据.light` | re | re 正则 | re | — | 批A | 纯光明化 |
| 11 | `src/包清单.light` | re | re 正则 | re | — | 批A | 纯光明化 |
| 12 | `src/压缩E5.light` | os | os / sys / time | os | — | 批A | 纯光明化 |
| 13 | `src/审批.light` | time、os | os / sys / time | time、os | — | 批A | 纯光明化 |
| 14 | `src/工具.light` | re | re 正则 | re | — | 批A | 纯光明化 |
| 15 | `src/工具_bash.light` | re、os | re 正则、os / sys / time | re、os | — | 批A | 纯光明化 |
| 16 | `src/工具_搜索文件.light` | os | os / sys / time | os | — | 批A | 纯光明化 |
| 17 | `src/工具_路径安全.light` | os、threading | os / sys / time、subprocess / threading | os | threading | 批A | 纯光明化 |
| 18 | `src/异步PTY.light` | time | os / sys / time | time | — | 批B | 纯光明化 |
| 19 | `src/异步代理.light` | asyncio | asyncio 事件循环 | — | asyncio | 批B | 纯光明化 |
| 20 | `src/异步子进程.light` | time | os / sys / time | time | — | 批B | 纯光明化 |
| 21 | `src/总入口.light` | re、sys、subprocess、os | re 正则、os / sys / time、subprocess / threading | re、sys、os | subprocess | 批A | 纯光明化 |
| 22 | `src/技能目录.light` | os | os / sys / time | os | — | 批A | 纯光明化 |
| 23 | `src/插件安装.light` | re | re 正则 | re | — | 批A | 纯光明化 |
| 24 | `src/权限.light` | os | os / sys / time | os | — | 批A | 纯光明化 |
| 25 | `src/查询工具.light` | re、math、datetime | re 正则、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | re | math、datetime | 批A | 纯光明化 |
| 26 | `src/核心工具.light` | urllib.request | urllib | — | urllib.request | 批C | 纯光明化 |
| 27 | `src/沙箱_bwrap.light` | os、shutil、tempfile | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | os | shutil、tempfile | 批0 | 降级桩 |
| 28 | `src/沙箱_freebsd.light` | os | os / sys / time | os | — | 批0 | 降级桩 |
| 29 | `src/沙箱_seatbelt.light` | sys | os / sys / time | sys | — | 批0 | 降级桩 |
| 30 | `src/沙箱_windows.light` | sys | os / sys / time | sys | — | 批0 | 降级桩 |
| 31 | `src/沙箱探测.light` | sys、shutil、time、resource | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | sys、time | shutil、resource | 批0 | 降级桩 |
| 32 | `src/沙箱统一.light` | sys | os / sys / time | sys | — | 批0 | 降级桩 |
| 33 | `src/真实HTTP客户端.light` | socket | socket / selectors / ssl | socket | — | 批C | 纯光明化 |
| 34 | `src/终端.light` | subprocess、threading、time、os | subprocess / threading、os / sys / time | time、os | subprocess、threading | 批D | 降级桩 |
| 35 | `src/重试.light` | asyncio | asyncio 事件循环 | — | asyncio | 批B | 纯光明化 |
| 36 | `stdlib/HTTP服务端.light` | socket、sys、time | socket / selectors / ssl、os / sys / time | socket、sys、time | — | 批B | 纯光明化 |
| 37 | `stdlib/JSONL.light` | json、sys | json（Python 生态）、os / sys / time | sys | json | 批A | 纯光明化 |
| 38 | `stdlib/事件循环.light` | heapq、queue、selectors、sys、time、errno | 杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）、socket / selectors / ssl、os / sys / time | selectors、sys、time、errno | heapq、queue | 批B | 纯光明化 |
| 39 | `stdlib/事件总线.light` | sys、inspect | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | sys、inspect | — | 批A | 纯光明化 |
| 40 | `stdlib/代理工具集.light` | re、locale | re 正则、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | re | locale | 批A | 纯光明化 |
| 41 | `stdlib/代理运行时.light` | json、re、sys、threading、time | json（Python 生态）、re 正则、os / sys / time、subprocess / threading | re、sys、time | json、threading | 批A | 纯光明化 |
| 42 | `stdlib/伪终端.light` | ctypes、os、sys、subprocess、threading、time、struct、importlib | ctypes / struct / importlib、os / sys / time、subprocess / threading | os、sys、time | ctypes、subprocess、threading、struct、importlib | 批D | 降级桩 |
| 43 | `stdlib/大模型客户端.light` | os、json、urllib.parse | os / sys / time、json（Python 生态）、urllib | os | json、urllib.parse | 批C | 纯光明化 |
| 44 | `stdlib/套接字.light` | socket、sys | socket / selectors / ssl、os / sys / time | socket、sys | — | 批A | 纯光明化 |
| 45 | `stdlib/字符串工具轻量.light` | re | re 正则 | re | — | 批A | 纯光明化 |
| 46 | `stdlib/并发.light` | asyncio、time | asyncio 事件循环、os / sys / time | time | asyncio | 批B | 纯光明化 |
| 47 | `stdlib/度量.light` | re | re 正则 | re | — | 批A | 纯光明化 |
| 48 | `stdlib/插件.light` | sys | os / sys / time | sys | — | 批A | 纯光明化 |
| 49 | `stdlib/日期时间轻量.light` | time | os / sys / time | time | — | 批A | 纯光明化 |
| 50 | `stdlib/模式校验.light` | re | re 正则 | re | — | 批A | 纯光明化 |
| 51 | `stdlib/流式.light` | socket、ssl、sys、codecs、time | socket / selectors / ssl、os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | socket、sys、time | ssl、codecs | 批B | 纯光明化 |
| 52 | `stdlib/路径护栏.light` | os | os / sys / time | os | — | 批A | 纯光明化 |
| 53 | `stdlib/进程树.light` | sys、os、subprocess、threading、signal、time、tempfile、locale、codecs | os / sys / time、subprocess / threading、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | sys、os、time | subprocess、threading、signal、tempfile、locale、codecs | 批0 | 降级桩 |
| 54 | `stdlib/选择器.light` | selectors、ssl、errno、time | socket / selectors / ssl、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）、os / sys / time | selectors、errno、time | ssl | 批B | 纯光明化 |
| 55 | `stdlib/重试.light` | asyncio | asyncio 事件循环 | — | asyncio | 批B | 纯光明化 |

处置说明：批0（7）与批D（4）标「降级桩」；批A（30）/ 批B（11）/ 批C（3）标「纯光明化」。

## 4. 开发环境自检清单

- [x] **行尾**：仓根 `.gitattributes` 已设 `* text=auto eol=lf` 且 `*.py/*.md/*.json` 等 LF；本次新增文件均为 LF（无 CRLF）。
- [x] **Windows 短 TMP/TEMP**：本机 `G:\t` 存在；跑 pytest 前执行 `$env:TMP='G:\t'; $env:TEMP='G:\t'`，避免落盘用例 WinError 206。
- [x] **编译器路径**：`light-merge/.venv/Scripts/light.exe` 可执行；`light compile --backend llvm-typed` 可用。
- [x] **light-merge 路径**：`G:\dswork\duan-light-merge\light-merge\stdlib` 存在（门面对照表与依赖判定依赖它）。
- [x] **Python**：3.13.14（支持 `sys.stdlib_module_names`）；pytest 位于 light-merge `.venv`。
- [x] **自检命令**：

```powershell
$env:TMP='G:\t'; $env:TEMP='G:\t'
python scripts/ci/native_phase0_inventory.py --json tests/fixtures/native_phase0/inventory_55.json
python tests/fixtures/native_phase0/replay_llm.py --port 0 --port-file G:\t\replay.port
python -m pytest tests/unit/test_native_phase0_0a.py tests/unit/test_native_phase0_0b.py tests/unit/test_native_phase0_0c.py -q
```

## 5. 机器可读数据与 fixture 索引

- `tests/fixtures/native_phase0/baseline_flow.json`：真后端基线（HTTP 响应 + SSE 帧 + 会话详情 + JSONL 快照）。
- `tests/fixtures/native_phase0/mock_llm_recordings.json`：脱敏录制响应。
- `tests/fixtures/native_phase0/replay_llm.py`：录制-回放 mock 入口。
- `tests/fixtures/native_phase0/inventory_55.json`：55 文件终版清单。
- 基线采集原始快照保留在 `baseline_flow.json` 的 `steps` 与 `expected_invariants`；本文档不重复粘贴大 JSON。
