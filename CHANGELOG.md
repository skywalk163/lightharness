# 更新日志

本项目的所有值得记录的变更都写在这里。

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号以轮次发布 tag 为准（如 `r95-dev`）。

## [未发布] — 2027-01-01

### Changed

- **工作步骤展示默认改为标准并真正生效（T-1796）**：设置页 `transcriptView` 默认 `detailed` → `standard`；`src/设置生效.light` 生效参数新增「工作步骤展示」；`webui/settings.js` 写入 `data-transcript-view` 并调用 `Messages.applyTranscriptView`；`webui/messages.js` / `webui/tool-card.js` 实现 `compact` / `standard` / `detailed` / `verbose` 四模式（工具调用分组/平铺、实时过程详情、已完成推理首行预览、出错自动展开），实时与历史回放同口径。判据：`tests/test_T1796_transcript_view.py`。
- **性能与用量展示详细程度生效（T-1797）**：`performanceUsage` 默认保持 `detailed`，`compact` 只在输入框下方保留输出速度与缓存命中率、禁用统计交互弹层并隐藏每轮用量，`detailed` 展示会话统计与每轮 token 用量（Token 用量弹层新增「本轮输入/本轮输出」）；已完成轮次不再回填耗时；`src/设置生效.light` 的降级项清空为 `[]` 并新增「性能与用量」生效键；不改 token 记账、消耗计算、会话事件与 API 载荷。判据：`tests/test_T1797_performance_usage.py`、`tests/test_T0639_降级项口径.py`。
- **失败轮原因 + 下一步文案与凭据脱敏（T-1799）**：新增 `webui/failure-copy.js`（对齐 dsh-v0.4.1-alpha.1 `failure-copy.ts`）与 `webui/messages.js` 的 `addFailure`；实时错误帧与历史失败轮回放统一显示本地化「原因 + 下一步」；提供方诊断仅在规则允许且非空时放入默认折叠的「详情」（`aria-expanded` 同步）；`AUTH` / `AUTH_ERROR` / `ACCOUNT_TOKEN_INVALID` / `INVALID_CREDENTIAL` / `MISSING_CREDENTIAL` / `QUOTA` / `ACCOUNT_QUOTA` / `HTTP_401` 等凭据与额度类失败码绝不回显原始文本；未知码显示内部错误；支持 `HTTP_<status>` 归并。判据：`tests/test_T1799_failure_copy.py`。
- **新增 dsh-v0.4.1-alpha.1 增量甄别清单（T-1798）**：`docs/功能对标/0.4.1-alpha.1增量清单.md` 登记相对 `dsh-v0.4.0-rc.1` 的 356 commits / 4081 files changed（+67,125 / −27,675）与 17 篇 upgrade-guide 逐篇适用性，明确本轮只吸收交互输出设置与失败轮文案。判据：`tests/test_T1798_041_delta_list.py`；文档口径同步：`tests/test_T1800_docs_sync.py`。

## [v0.7.1-rc1] — 2026-12-30（FDE v0.8 收官发布）

### Changed

- **版本号 patch +0.0.1：v0.7.0-rc1 → v0.7.1-rc1**（FDE v0.8 / R238 收官发布）：
  `pyproject.toml` 采用 PEP 440 写法 `0.7.1rc1`；`src/设置引导.light` 首启 welcome 文案与 `引导版本()`、
  `src/设置页.light` `本仓版本`、`examples/test_设置引导.light` 展示断言统一为 `0.7.1-rc1`。
- 新增 `tests/test_T1709_version_bump.py` 校验 pyproject / 展示真源 / 示例一致；`tests/test_T0875_首启与添加所选.py` 仍按 pyproject 动态推导展示版本。
- 本版为收官轮小版本：沿用已合入的 FDE v0.5 ~ v0.7 能力（设置/首启、Demo v0.6、演示清单 v2 等），不新增功能主线；历史 `v0.7.0-rc1` 条目原样保留。

## [未发布] — 2026-11-23

### T-1366 压缩触发阈值对齐 rc.1：去输出预留（0.9 / 32768 headroom）、摘要上限与最小输出校验、同路由沿用 reasoningEffort

- **背景**：对齐 `dsh-v0.4.0-rc.1`（`50f5a763a4` 压缩线不再扣输出上限、`e97dd1e4e1` 到线不先修剪工具结果、`ebd9fad9f4` 摘要请求同路由沿用 reasoningEffort）。
- **阈值公式**：`src/压缩策略.light` 新增 `压触发阈值(W, 比例, 余量) = floor(min(W×比例, W−余量))`，`W−余量<=0` 回退 `floor(W×比例)` 并带 `配置错误`；`压缩管理器.阈值token()` 改为调用同一函数。默认 `阈值比例=0.9`、`预留余量=32768`（W=1,048,576 → 943,718；W=200,000 → 167,232）。
- **配置解析**：`src/压缩E5.light` 新增 `预留余量`（`HARNESS_COMPACTION_HEADROOM_TOKENS`）、`摘要上限`（`HARNESS_COMPACTION_SUMMARY_TOKENS`，未显式设时跟随显式 headroom，否则 65536）、`摘要最小输出`（`HARNESS_COMPACTION_MIN_SUMMARY_TOKENS`，默认 `min(16384, 摘要上限)`）与 `配置错误` 文本；非法值回落默认并记录，不抛异常。
- **摘要预算与请求**：`压缩管理器` 新增 `摘要输出预算()`（`拟合上限 = min(摘要上限, max(0, W−阈值))`）与 `设摘要器`；`配置错误` 非空（含 `拟合上限 < 最小输出`）时 `造模型摘要器` 直接返回 `空` 回落确定性拼接，错误在 `状态()["摘要配置错误"]` 与 `检查并压缩详情()` 可见；摘要请求浅拷贝选项并写入 `maxTokens=拟合上限`，同路由沿用 `reasoningEffort`（主请求未设则不写该键）。
- **不变量**：到达压缩线不修剪工具结果、溢出入口仍无条件触发、保留比例仍为 0.20（上游 retainRatio 0.16 差异已在 `docs/配置参考.md` 注明）。
- **验证**：`tests/test_rc1_compaction_trigger.py` + 旧压缩回归 `test_T0402_压缩升级.py`、`test_T0423_长任务连贯性.py`、`test_T0484_压缩摘要器.py`、`test_T0486_压缩接线.py`、`test_T0812_compaction_retain_budget.py`。

### T-1309 启动修复：同时存在 light / light-merge 时优先 light-merge 检出

- **现象**：本机 `python 运行.py examples/运行Web服务器.light` 打印「web 服务已启动」但网页打不开。
- **根因**：`运行.py::_find_light_merge` 把 `../light` 排在 `../light-merge` 前；本机 `../light` 是 2026-11-11 旧检出（落后 origin/main 254 提交），其 `src/code_generator.py` 缺 `类型名` 内建映射（T-0790），生成的 `stdlib/选择器.light` 落成裸调用 `类型名(e)`；启动后 accept 遇 EAGAIN 进 `是否愿等读` 抛 `NameError`，处理循环任务死掉，端口在听但无人响应。
- **修复**：`运行.py`、`tests/conftest.py`、`scripts/互举反跑.py`、`tests/test_T1186_DSH真实生态.py` 四处编译器探测候选统一把 `light-merge` 放到 `light` 之前；显式 `LIGHT_MERGE` 仍最优先，只有 `light` 时行为不变。
- **验证**：`tests/test_T1309_compiler_pick.py` 6 passed；本机用 light-merge 启动后 `/api/health` 返回 200、首页 200。

### T-1308 启动提速：纯光明模块编译结果磁盘缓存（`_light_import_hook`）

- **问题**：`python 运行.py examples/运行Web服务器.light` 每次启动都要即时解析/代码生成 200+ 个纯 `.light` 模块（`_CODE_CACHE` 仅进程内有效）；本机老 Mac（i5-1.6GHz）冷启动约 28s，FreeBSD 服务器因 CPU 快而体感不慢。
- **改法**：`stdlib/_light_import_hook.py` 新增进程内 code object 缓存 + 进程外磁盘编译缓存（`marshal` 字节码 + `LHL1`/Python `MAGIC_NUMBER` 头），缓存键含源码 SHA-256、`light_path`、`stdlib_dir` 与编译器指纹（Python 版本 + 编译器关键源文件内容）；原子写盘，任何异常/损坏均静默回退即时编译。
- **配置**：默认缓存目录 `~/.lightharness/cache/light`（可用 `HARNESS_LIGHT_CACHE_DIR` 覆盖，或跟随 `HARNESS_HOME/cache/light`）；`LIGHT_NO_CACHE=1` / `NO_CACHE=1` / `HARNESS_LIGHT_CACHE=0` 关闭。
- **实测**：本机 Mac 冷启动 27.83s → 热启动 4.04s（约 7 倍，节省 ~24s）；首次启动仍会编译并落盘。
- **判据**：`tests/test_T1308_startup_cache.py` 5 passed（冷/热命中、源码变更失效、关闭开关、缓存损坏回退、真实入口冷热启动）。

### T-1306 / T-1307 长任务自动续跑：撞 96 步上限自动起下一轮（对齐 dsh-v0.4.0-alpha.1）

- **背景**：普通会话单轮撞 `max-steps`（缺省 96 步）就停下等用户点「继续」；对齐上游 `session-auto-resume` / `goal` 的续轮思路，补上「下一轮发起者」。
- **后端（T-1306）**：新增纯逻辑 `src/自动续跑.light`；`src/代理.light` 每轮结果补 `写类调用` 计数；`src/web服务器.light` 流式/非流式在 goal 不续时按 `max-steps` 自动续轮，默认 8 轮、范围 0..64、`自动续轮: 0` 或 `HARNESS_AUTO_CONTINUE_ROUNDS=0` 可关；连续 3 轮无写类调用即停；用户停止/`aborted`/`max-tokens`/`error`/`completed` 一律停。统计帧只增 `自动续轮`、`自动续轮上限` 两键；流式投 `{"种类":"自动续跑","轮次":k,"上限":m,"步数上限":N}` 帧。
- **前端与提示（T-1307）**：`webui/app.js` 消费 `自动续跑` 帧显示「自动继续第 k/m 轮」；最终仍触顶时文案写明「已自动续跑 N 轮」并保留「继续」按钮；统计帧只增 `会话轮次`（会话级 `turn/start` 计数），顶栏/弹层轮次优先显示会话级、`轮次数` 旧口径不动；生产提示规划段补一句「阶段性进展简报」。
- **判据**：`tests/test_T1306_auto_continue.py`、`tests/test_T1307_auto_continue_ui.py` 全绿；`tests/test_T0401_目标续跑.py`、`tests/test_T0407_收口接线.py`、`tests/test_T0454_前端可观测.py` 不回归。

### T-0923 GitHub Actions 2 红：显式安装 pnpm + 沙箱统一接受 Linux bwrap 后端（2026-12-16）

- **现场**：run `49784139089`（`e6ae79e`）GitHub Ubuntu/Python 3.13 全量 `2 failed, 3543 passed, 23 skipped, 1 xfailed`，本地 `T-0916` 全绿。
- **r110_e2e**：runner 未把 pnpm 放进 PATH，而 plugin-panel 用例按“本机有 pnpm”断言可用。`.github/workflows/ci.yml` 增加显式 pnpm 安装步骤（`corepack enable pnpm`，不可用时 `npm install -g pnpm`，并 `pnpm --version`），保留用例原断言。
- **沙箱统一**：Linux 探测链 T-0565 起为 `bwrap → landlock → rlimits`；GitHub runner 上 bwrap 可用且被正确选中，旧用例仍只接受 partial 档。`examples/test_沙箱统一.light` 改为接受三后端并按后端分流：bwrap 验二进制 argv、真执行、超时；landlock/rlimits 保留包装解释器 argv 与 RLIMIT_AS 资源限制 e2e。
- **判据**：本地 `test_沙箱统一.light`、`test_r110_e2e.light`、`test_T0893_ci_workflow.py` 均通过；全量 pytest 与 `scripts/ci_test.py` 见本卡 summary；推送后以 GitHub Actions 第 10 步转绿为准。

### T-0916 GitHub Ubuntu 全量 4 红：事件循环读写序、套接字大载荷、进程树超时命令与 bwrap /tmp 挂载（2026-12-16）

- **现场**：run #288（`770e21ef`）第 10 步 `4 failed, 3541 passed, 23 skipped, 1 xfailed`；本机逐条复现为 `test_事件循环.light`、`test_套接字.light`、`test_进程树接线.light`、`test_T0553_沙箱端到端.py`。
- **事件循环**：Linux epoll 会把同一 fd 的读写拆成两个事件（实测 `[(fd, WRITE), (fd, READ)]`），旧实现只在单掩码 `READ+WRITE` 时保证先读后写。`stdlib/事件循环.light` 改为先按 fd 聚合掩码、再固定读→写派发；`examples/test_事件循环.light` 补回归锚点。
- **套接字**：`examples/test_套接字.light` 的 200KB `发送全部` 改为发送线程与主线程接收并发，保留多轮 send + 完整载荷判据，消除接收端未读导致的 2s 自锁超时。
- **进程树**：`examples/test_进程树接线.light` 的 `ping -n 30` 改为跨平台 `python -c "import time; time.sleep(30)"`，沙箱秒数上限走挂钟超时；`tests/ci_environment_reds.txt` 销掉 E-06。
- **沙箱 T-0553**：`src/沙箱_bwrap.light` 把 `/tmp` 纳入只读系统视图；read-only 先 `--tmpfs /tmp` 再绑定工作区，并显式 `--chdir`，避免工作区在 `/tmp` 下被 tmpfs 遮住、cwd 仍指向宿主可写挂载。`tests/test_T0553_沙箱端到端.py` 对 partial 后端按文档显式豁免 C1，full 档同时要求 C4 归类为 denial。
- **判据**：聚焦 `T0553 + T0547` 18 passed，三个 example 均 rc=0；全量 `python -m pytest tests` 与 `python scripts/ci_test.py` 见本卡 summary。未新增 skip/xfail，未改 `pytest.ini`。

### T-0903 main 全量 64 failed / 1 error 收口：认证收紧连带、纪律段计数、编译器 token 表基数与示例锚点（2026-12-15）

- **现场**：run #287（`b2b9fa6`）第 10 步实跑 22m36s 后 exit 1；本机 `python3 -m pytest tests/ -q` 复现 `64 failed, 3466 passed, 20 skipped, 4 xfailed, 1 error`。按根因分 A–G 组收口，全部改动均有对应判据或反跑。
- **G 组（收集期 1 error）**：`tests/conftest.py` 在 `_ROOT` 之后把仓根注入 `sys.path`，并补 `tests/__init__.py`、`tests/unit/__init__.py` 把两个目录变成常规包——只靠 conftest 插路径时，全量收集里 `from tests.unit.test_support import ...` 仍会 `ModuleNotFoundError`（pytest prepend 导入模式先占用了顶层模块名）；补包后 `pytest` / `python -m pytest` / xdist 三入口收集一致（3569 collected，0 error）。
- **A 组（T-0884 认证收紧连带）**：认证恒开（无环境变量也会随机生成）后，「无令牌也 200」的旧语义不存在。`examples/test_web路由.light` 改为断言默认启用认证 + 无令牌聊天 401 且体含「未认证」，并补注入会话库；`tests/test_T0408` 第 ③ 步改为断言 401 + `type=web_auth`；`tests/test_T0398_附件暂存契约.py`、`tests/unit/test_会话占用释放.py`、`tests/test_T0646_discover不阻塞.py` 的驱动统一 `初始化认证(固定令牌)` + 请求头带 `X-Auth-Token`，并把 0398/占用释放补上 `设置会话库`（否则 500「会话库未启用」）。
- **B 组（编译器 token 表基数，14 条）**：light 仓 T-0850 把「印」并入 `_P0A_HEAD_MERGE_SINGLE`，故 HM 25→26、F 46→47、CS∪HM∪DUAL 32→33、净增量 25→26（排除集仍 39）。R24（占位标识符改「甲」）、R25–R30、R33、R35 逐条对齐；`tests/test_R2*.py tests/test_R3*.py` 836 passed / 3 skipped。
- **C 组（提示面/工具面/纪律段）**：`src/提示_纪律段.light` 把 T-0844 的「证据纪律」从候选表移出、改为段非空时恒追加一条，并把 `apply_patch` 字面改成「用编辑文件的补丁模式」；`src/工具面装配.light` 参数细节补 读文件/写文件/编辑文件 的 格式/字节/补丁；`tests/test_T0482_纪律段.py` 计数改按工具条目过滤并新增「证据行恒 1 条」判据；`tests/test_T0449`、`tests/test_T0513/514`、`tests/unit/test_R221`（append-only 台账用 `in` 而非 `endswith`）、`tests/test_T0572`（两会话 mock token 同值导致同值假红，改为 B 提问加长）同步修正。
- **D 组（示例/产品）**：`src/web服务器.light` 安全铁律改按「本次请求的令牌来源」判（同进程先带显式令牌起过一次、再以空令牌绑 `0.0.0.0` 会被旧逻辑放行）；R41/R42/R50/会话导入导出/会话模型选择/流式推流E2E/工具系统/团队工具_接线/压缩配套/r108/代理深化/T0173/沙箱_freebsd 逐个对齐新契约（令牌、会话库、读文件默认带行号、团队工具归并形状、保留比例 0.20、discover 真发请求的可诊断 400、缓存同清单不打日志、临时探针补执行位等）。
- **F 组**：`scripts/编辑日志.py --self-test` 的落盘文件改按**记录 ts** 取月份（原先按当月取，dump 读到不存在的文件）；`tests/unit/test_工具_写文件.py` 越界判据改判 `isError=真 + 路径安全校验失败`（工具协议返回错误，不抛）。
- **判据**：全量 `python -m pytest tests/ -q` 与 `python scripts/ci_test.py` 退出码 0；每条修改都有对应测试或示例判据，未使用 `|| true` / skip / xfail 消红，`pytest.ini` 的 `-n 4 / --timeout=60 / --dist loadscope` 未动。
- **越界记账**：为修 R42 场景C 与自测落盘，本卡改到 `src/web服务器.light`（不在卡面 paths）与 `scripts/编辑日志.py`（不在卡面 paths），已在 `.hive/summary.md` 显式登记。

### T-0893 CI 假红：pytest 插件探针改用真实能力验证 + 依赖钉死版本（2026-12-15）

- **现象**：GitHub Actions run #286（commit `aca220a`）在「校验 pytest 插件能力」步骤红，注解 `pytest-xdist 未安装`，后续「校验 light 编译器可用」「运行 CI 测试」全 skipped——测试代码一行没跑；回查 T-0881/T-0880/T-0878 等近期推送都在同一步红。
- **根因（假红，不是没装）**：旧探针 `python -m pytest --help | grep -qE '^  -n '`。CPython 3.13 起 argparse 把短/长选项合并成 `  -n, --numprocesses numprocesses`（3.12 是 `  -n numprocesses, --numprocesses=numprocesses`），`-n` 后不再紧跟空格 → 匹配失败被判「xdist 未安装」。**实测**：Python 3.14 干净 venv + pytest 9.2.0/xdist 3.9.0，`pytest --help` 无 `  -n ` 行，但同一解释器跑 `pytest -q -n 2 --timeout=5 --dist loadscope` **passed**（xdist 完全可用）；3.12 同组合仍是旧格式、旧 grep 能过——差异只在 help 文本。
- **探针重写**（`scripts/ci_test.py --check-plugins`）：① `import pytest/xdist/pytest_timeout`，失败打整段 traceback；② `pip show` 打出现状；③ 仓库外临时目录写最小用例、清掉 `PYTEST_ADDOPTS` 后实跑 `-n 2 --timeout=5 --dist loadscope`，rc=0 才算过；④ 失败提示「不要再按 --help 是否有 `-n` 判定」。**未用** `|| true` / `continue-on-error`，`pytest.ini` 的 `-n 4` / `--timeout=60` 原样保留。
- **安装链路**（`.github/workflows/ci.yml`、`.gitea/workflows/ci.yml` 同步）：一律 `python -m pip install --upgrade pip` + `python -m pip install -r requirements.txt`（裸 `pip` 可能装到另一个解释器），并打印 `python --version` / `pip --version` / `pip show` 供失败时定位；Gitea 侧保留 venv 与逐个降级安装，但降级也按同一组 pin，最终由能力探针判绿/判红。
- **依赖钉死**（`requirements.txt`）：`pytest==9.1.1`、`pytest-xdist==3.8.0`、`pytest-timeout==2.4.0`（不再用 `>=` 下界）；3.12.13 与 3.14 干净 venv 双环境实测 `-n 2 --timeout=5 --dist loadscope` 均 passed。
- **判据**（`tests/test_T0893_ci_workflow.py`，8 passed）：静态锁两边 workflow 用 `python -m pip`、探针走 `--check-plugins`、没有 `pytest --help`/`grep '^  -n '`/`continue-on-error`/`|| true`；锁 requirements 三个 `==` pin 且无 `>=`；锁 `ci_test.py` 的 import + 临时目录实跑实现；并真跑一次 `--check-plugins` 断言 `import … OK` 与「实跑探针通过」。改回旧写法或删 pin 立即红。
- **边界**：本卡无法直接触发 GitHub Actions，需推送到 GitHub 后才能验证 run 的第 8 步转绿并真正进入测试步骤；本地已用同解释器实测探针通过（见 summary）。

### T-0884 Web 认证：令牌单一真源 + 敏感 GET 门禁真生效 + 401 可诊断（2026-12-15）

- **根因一（白名单恒真，认证形同虚设）**：`src/web服务器.light` 的认证挂载点用三条独立规则 `如果 方法 == "GET" 且 路径.查找("/api/sessions") != 0 → 白名单放行` 表达「敏感 GET 除外」，而 `查找` 未命中返回 `-1`、命中在开头返回 `0`：只要路径不含其中**任一段**就整条放行，`/api/sessions`、`/api/approvals`、`/api/permissions` 全被放走（实测 `POST /v1/chat/completions` 无令牌 401，`GET /api/sessions` 无令牌 200）。改为先算 `敏感GET`（三个 `查找 >= 0` 任一命中），再 `GET 且 敏感GET == 假` 才放行。
- **根因二（令牌双源分叉）**：`认证.初始化认证` 只读 `HARNESS_WEB_TOKEN`（空则随机，令牌只打到不可见终端），`Web服务端.配置` 却按 `HARNESS_TOKEN || HARNESS_WEB_TOKEN` 取门禁令牌；且示例在 `服务.配置` 之前先 `初始化认证()`，`.env` 口径被空环境变量挡住。
- **单一真源**（`src/认证.light` 全量重写）：新增 `解析配置令牌(文件取值)`，优先级 显式参数 > `HARNESS_TOKEN` > `HARNESS_WEB_TOKEN` > `.env HARNESS_TOKEN` > `.env HARNESS_WEB_TOKEN` > 随机；`初始化认证(显式令牌="", 文件取值=空)` 支持显式覆盖、非随机来源幂等、随机令牌进程内稳定；新增 `取令牌来源()`；`校验令牌` 空即假。
- **配置统一**（`src/web服务器.light`）：`配置()` 不再自带 env 解析，改为 `初始化认证(令牌, 读取环境文件值)` 后 `令牌 = 取令牌()`、记 `属性 令牌来源`；非 loopback 且来源为「随机生成」→ 直接抛安全铁律（要求设 `HARNESS_TOKEN`/`HARNESS_WEB_TOKEN`，进程环境或项目根 `.env` 均可）；R41 网络门禁与 S2 会话认证都改用 `校验令牌`；两处 401 体 `type` 统一为 `web_auth` 并带「当前令牌来源：…」（不含令牌值）。
- **示例**（`examples/运行Web服务器.light`）：删掉 `服务.配置` 之前的 `初始化认证()`，改到配置之后取令牌并打印 `认证令牌来源: …`；文档补 `.env` 口径。
- **前端**（`webui/`）：`app.js` 在 `replaceState` 抹掉 `?token=` **之前**建立 `window.LightHarnessAuth = { token, header() }`（内存单一源，不落 localStorage）；`handleHttpError` 读响应体按 `error.type` 分流——`web_auth` 才提示「用带 token 的 URL 访问」，其它 401/403 说明「是上游认证失败，不是 Web 登录问题」；`settings.js` / `sidebar.js` / `new-session.js` 统一优先取内存令牌，不再各自读已剥离的 `location.search`。
- **判据**：`tests/test_T0884_认证令牌.py` 16 passed（认证单测、loopback 真服务无令牌/带令牌/错令牌、非 loopback 组合、安全铁律、前端静态判据、`node --check`）；反跑：把白名单整块还原旧写法 → `test_loopback_无令牌_401_且标明web_auth` 真红（`assert 200 == 401`），恢复后转绿。
- **实测（0.88 FreeBSD 15.1）**：`HARNESS_WEB_TOKEN=tok-probe-1` 起服务 → `GET /api/sessions` 无令牌 **401**（`type=web_auth`）、带正确令牌 **200**、错令牌 **401**、`GET /health` **200**、`GET /api/approvals` **401**。

### T-0883 回到底部按钮跟随主题：改用组件变量 + 浅深回归（2026-12-15）

- **根因**：`webui/style.css` 的 `.to-bottom` 把颜色写死成暗色（`background: rgba(30, 34, 42, .86)`、hover `rgba(45, 52, 64, .95)`），浅色主题只在 `webui/settings.css` 覆盖调色板变量，按钮没有消费这些变量，所以 `appearance: system` + `prefers-color-scheme: light` 时页面已变浅、按钮仍是深色块；红点也写死 `#f85149`。
- **收口到变量**（`webui/style.css`）：`:root` 新增 `--to-bottom-bg / --to-bottom-hover-bg / --to-bottom-shadow / --to-bottom-dot`（全站只定义一次），`.to-bottom` 的 background/box-shadow、`:hover` 的 background/color、`.to-bottom-dot` 的 background 全部消费变量，规则块内不再出现暗色字面量。
- **浅色覆盖**（`webui/settings.css`）：在 `html[data-theme="light"]` 调色板覆盖块内改 `--to-bottom-bg / --to-bottom-hover-bg / --to-bottom-shadow`（白底半透明 + 柔和投影），不新增 `.to-bottom` 硬编码选择器，避免主题分叉。
- **不动契约**：`webui/settings.js` 的主题判定、`[hidden] { display: none }`、位置/尺寸（right 20px / bottom 16px / 38×38 圆形）、滚动显隐阈值与红点交互均未改动。
- **判据**：`tests/test_T0883_回到底部主题.py` 4 passed（静态校验 + 三条反跑：改回暗色字面量/删浅色覆盖/红点写死颜色均必须报错）。

### T-0882 自定义模型用量与上下文统计恒为 0：流式 usage 请求 + 无 usage 兜底（2026-12-15）

- **现场**：0.104（FreeBSD）跑 lightharness，聊天底部「Token 用量」「上下文」全是 0；0.88 正常。差异是 0.104 挂的是用户自建 `shengsuanyun` 自定义供应商（`openai-completions`）。
- **根因（两层）**：① `客户端.组装请求` 发的是裸 `stream:true`，从没下发 `stream_options.include_usage` —— OpenAI 兼容协议下不带这个字段，上游流式就**不会**回尾部 usage 帧，`块组装器.用量()` 恒空，`本轮输入/输出`、累计、`上下文占用` 一路 0；② 即使上游干脆不提供 usage（老网关），链路也没有任何兜底，只能记 0。
- **请求侧**（`src/客户端.light`）：`组装请求` 在流式请求体补 `stream_options.include_usage=true`（对齐 `stdlib/大模型客户端.light` 的既有做法）；新增客户端属性 `流式用量`（默认真）与选项 `includeUsage=false` 作为显式开关。
- **端点回退**（`src/客户端.light`）：`对话响应` 外包一层——4xx（`[400]`/`[422]` 或异常文本点名 `stream_options`/`include_usage`）+ 当前开着用量 → 自动关掉 `stream_options` **重试一次**；4xx 在连接阶段就抛、一帧都没回调，重试不会产生重复增量；二次失败仍原样抛出，不吞错。
- **宽容解析**（`src/客户端.light`）：`翻译用量` 对 `usage` 为 `None`/非字典/空值/缺键一律返回空，不抛错、不造假；新增 `input_tokens`/`output_tokens` 别名回落（OpenAI 兼容上游两种写法都有），并把 `输入` 夹到 `>= 0`。`翻译流` 只在解析出实质用量时才落 `待定用量`，残缺尾帧**不再覆盖**前面已收到的真实用量。
- **无 usage 兜底**（`src/代理.light`）：新增 `步骤用量为空` / `估造步骤用量` —— 上游整轮没回 usage 时，用 `令牌估算` 对本次请求消息 + 工具 schema + 本次回复做启发式定价，结果带 `"估算": 真` 标记；真实 usage 永远优先，估算只在缺失时生效，且缓存读/写/推理不凭空造。
- **口径标注**（`src/web服务器.light` + `src/会话细节.light`）：`重算上下文占用` 认 `估算` 标记 → `占用口径="估算"`；`时从事件算时序` 带上 `最近占用估算`，`时补计量帧` 的折叠口径据此标估算（此前无条件写死 `prompt_tokens`）；统计帧新增只增键 `用量口径`（真实/估算），中途「实时统计」帧同步透传。**估算值不会伪装成 `prompt_tokens`。**
- **连带修**：`src/web服务器.light` 里 T-0880 那段 `遍历 自定义行` 在本机编译器（`dswork/light` @T-0326）分词下解析失败（「自定义」被切成非标识符，整个 `examples/运行Web服务器.light` 编译不了），循环变量改名为 `供应方行`，语义不变。
- **判据**：`tests/test_T0882_用量统计兜底.py` 7 passed —— 真服务 + mock 上游：请求体带 `include_usage`；上游回 usage 时输入/输出/占用与上报一致且口径 `prompt_tokens`；上游省略 usage 时统计非 0、口径 `估算`；自定义供应商（T-0880 路由）链路同样记账；端点拒绝 `stream_options` 时自动去字段重发并出数；另附两条纯逻辑判据（宽容解析 / 估算定价）。
- **未做**：不做第三方分词（tiktoken 等）依赖；估算只用于「上游不给数」的场景，不接管真实 usage；`花费` 仍按桶计价，估算轮的金额同样带 `用量口径=估算` 标记。

### T-0881 模型面：对齐 dsh-v0.3.0-rc.2 的 DeepSeek-V4.1-Flash-1214 能力声明（2026-12-15）

- **口径**：rc.2 对 1214 的支持是服务端 listing 驱动；`models.ts` 在 rc.1→rc.2 零改动（`deepseek-flash` 一直是 `DeepSeek-V4.1-Flash` / `1_048_576` / `toolUpdate: addition-only`），rc.2 客户端侧唯一逻辑改动是提交 `3e2bf4b845`（清单只有变化才打日志）。本卡按这两处对齐，不新增 1214 专用分支。
- **目录**（`src/客户端.light`）：新增 `官方上下文窗口 = 1048576`（对 `OFFICIAL_CONTEXT_WINDOW`），`deepseek-flash` 名改 `DeepSeek-V4.1-Flash`、窗口用官方值、补 `toolUpdate: "addition-only"`；`deepseek-v4-pro` 维持 `1000000`（`tests/test_T0812` 按 1M 断言，本卡 paths 不含该文件）；`默认上下文窗口 = 1000000` 保留为连接缺省（对 `DEFAULT_CONTEXT_WINDOW`），两个口径注释分清。
- **连接缺省**（`src/模型信息.light`）：补 `缺省上下文窗口 = 1000000`、`缺省最大输出 = 256000`（对 `DEFAULT_MAX_TOKENS`），`解析模型信息` 兜底。此前连接不带 `maxTokens`，设置-模型「最大输出」一直空白、请求体也不带 `max_tokens`，256k 输出能力等于没用。
- **toolUpdate 透传**（`src/模型信息.light`）：条目声明了才透传，未声明不写键（对 `model-info.ts:82` 条件展开）。
- **日志降噪**（`src/模型列表缓存.light`）：`启动` 只在清单与上一份不同（深相等）时 `信息(...)`；首份清单算变化。
- **连带**：`examples/test_入口默认模型 / test_设置模型页 / test_行为对照_LLM / test_R85_A_模型信息` 同步改旧名与 1000000→1048576，`3d/5c` 由「最大输出全空」改为 256000。
- **未做**：`projectToolUpdates`（deferred tools 激活）未移植，已在 `docs/宿主面登记清单.md` 补登。

### T-0880 自定义供应商模型进入会话模型选择器并按供应商路由（2026-12-14）

- **根因**：`GET /api/models` 只聚合内置目录 + jet-hub，没读 providers.json 的自定义 `模型`；选择器打开时也不重拉目录；发送时“换 model 的临时客户端”恒用全局端点/密钥；自定义 provider 不勾「设为当前」时密钥被丢弃。
- **目录聚合**（`src/web服务器.light`）：`处理获取模型()` 追加每个自定义 provider 的模型，行 `{id,名称,提供商=route,上下文窗口=0,来源="自定义"}`；按 id 去重，内置优先。
- **选择器刷新**（`webui/app.js`）：`openModelPopover()` 每次打开都 `loadModels()`，设置里刚加的模型无需刷新页面。
- **按供应商路由**（`src/web服务器.light`）：选中模型命中自定义 provider 时，用该 provider 的 `baseURL` + 凭据建本轮客户端（`openai-completions`）；非该协议、缺地址/密钥 → 400 逐字说明；内置模型仍走全局客户端。
- **密钥持久化**：新增 `<根>/provider-keys.json`（`{凭据引用: 密钥}`），添加/编辑带密钥即写入，删除 provider 同步清理；`GET /api/settings/providers` 的「已配置」同时认 `.env` 与这份表；providers.json 仍不含密钥明文，GET 不回显。
- **判据**：`tests/test_T0880_自定义模型可选.py` 4 passed（静态反跑 + 真服务：目录含自定义模型、密钥落盘/已配置、mock 上游收到 custom-model 并回 CUSTOM-UPSTREAM-OK、缺密钥/非 openai 协议 400、删除清密钥）；真浏览器 E2E：添加后打开选择器出现「自定义 · my-pick」的 2 个模型，选中 mock-alpha 发送，回复 CUSTOM-OK；T-0638/T-0644/T-0645/T-0875/T-0878 分文件复跑全绿。

### T-0878 设置-模型自定义供应商「编辑」卡补齐详情并按供应商保存（2026-12-14）

- **根因**：`GET /api/settings/providers` 的行里没有 `baseURL/api/模型`（`src/模型目录.light` 合并行形状与 `src/web服务器.light` 条目都没带），编辑卡又读全局 `model["模型行"]`，所以自定义供应商点「编辑」是空壳；保存还固定 POST `/api/settings/model`，会写坏全局模型页。
- **D 线补详情**：providers 行新增 `baseURL / api / 模型`（注册但未声明的行给 `""`/`[]`），不涉及密钥。
- **编辑卡按供应商渲染**（`webui/settings.js`）：API 地址用 `p["baseURL"]`、协议按 `p["api"]` 选中、模型目录用该 provider 的 `模型`；只有 `deepseek-official` 回退全局模型行。
- **按供应商保存**：自定义 provider 的模型增删/恢复落模块级草稿 `提供商编辑草稿[route]`，保存走 `POST /api/settings/providers`（`编辑: true`，`设为当前: false`）；服务端对编辑同 route 放行、默认添加重复仍 400，内置 provider 编辑仍走原 `/api/settings/model`。
- **交互**：行上的「编辑」按钮补 handler，展开相邻 `<details>`（此前点了没反应）；取消会丢弃草稿。
- **判据**：`tests/test_T0878_供应商编辑.py` 5 passed（静态反跑 + node 纯断言 + 真服务 GET 详情/编辑更新/重复 400/不存在 400）；`examples/test_模型目录扩展.light` 93 断言；T-0638/T-0644/T-0645/T-0875 共 32 passed；真浏览器 E2E：添加 2 个模型 → 编辑显示地址/协议/2 个 id → 删除 1 个保存 → `providers.json` 剩 1 个，再点编辑仍显示保存后的值。

### T-0875 首启文案改述本仓版本 + 设置-模型「添加所选」真正落盘（2026-12-14）

- **首启说明**（`src/设置引导.light`）：`welcome-notice` 正文不再照搬上游 DeepSeek Harness 0.2 的版本说明，改为 lightharness 自身定位与 `0.7.0-rc1`；`引导版本()` 同步改用本仓发布版本（与 `pyproject.toml` 同源）；`src/web服务器.light` 的 `引导已完成集` 改为「已确认版本 == 当前引导版本」才视为完成（此前只判键存在，版本一变并不会重新提示）。
- **设置-关于**（`src/设置页.light`）：`当前版本：0.2.0-lightmerge` → `0.7.0-rc1`，与首启文案同一真源。
- **「添加所选」根因**（`webui/settings.js`）：`onFetchAdopt()` 只把勾选的 `picked` 收集后 `onFetchClose()` 丢弃，从未 POST。现改为收集勾选 → 取表单快照 → 调共用 `提交提供商()` 真正 `POST /api/settings/providers`；未勾选时在弹窗内提示「请至少选择一个模型。」，不再静默。
- **同链路两处丢值**：① `onProviderFetch()` 重渲染前把 route/display/api/设当前 回写视图，Provider ID 不再被清空；② 密钥按设计不落视图，改为发现→采纳窗口内模块级瞬态 `暂存密钥`（不渲染、不落盘、提交成功即清），采纳时不再丢凭据。
- **模型页不显示新供应商**：提供商行改以 D 线 `ST.providers.提供商行` 为准（`/api/settings.模型.提供商行` 只含内置行），新加的自定义行与「自定义」徽章即时出现。
- **判据**：`tests/test_T0875_首启与添加所选.py` 10 passed（含反跑与真服务「旧版本→重弹 / 当前版本→跳过」HTTP 判据）；`node tests/settings_provider_adopt_node_test.js` 17 断言；`examples/test_设置引导.light` 58 断言；真浏览器 E2E（mock 模型端）勾选 2 个模型 → `providers.json` 恰为 `["mock-alpha","mock-beta"]`，重启后仍在；设置-关于显示 `0.7.0-rc1`。

### T-0864 装配可达性：并发上限收敛为单一真源 + 团队工具族「显式不挂」（2026-12-14）

- **背景更正**：复核 T-0843~T-0849 时曾把「`list_agents` 补了并发字段却在生产用不到」判成「漏接线」，**定性错了** —— 团队工具族的 9 个工具属已登记的不移植项（`docs/宿主面登记清单.md` §11.2，`packages/team/*` 依赖 Node 生态）。本卡按事实定范围。
- **并发上限单源**（`src/代理.light` + `src/团队工具.light`）：`代理循环.构造` 吃 `选项["并发上限"]`（正整数才采纳，0/负数/非整数回落缺省 4，与 `最大步数` 同口径），并在构造末尾调 `设代理并发上限(己.并发上限)` —— 这是注入槽**唯一生产调用方**；`团队工具` 只从槽读、不另存常量，新增 `并发上限来源()` 区分「注入 / 缺省」，`list_agents` 返回体多一个 `并发上限来源`（旧字段全部保留）。
- **装配决策 = (a) 显式不挂**：`src/核心工具.light` 的 `注册收口工具` 尾部加注释说明刻意不调 `接线团队工具`，`src/总入口.light` 的 `组装注册表` 同步注释并交叉引用 §11.2。理由：`spawn_teammate` 无真实 spawn 宿主、`waitForChange` 无事件源，硬挂只会得到半成品工具面，更易误导模型。
- **钉子测试**（`tests/test_T0850_装配可达性.py`）：① 构造吃选项四场景；② `组装注册表()` 名单**不含** 9 个团队工具（改装配必改测试）；③ 实测事实：`派发子任务`/`收集子任务结果` 由插件面提供；④ 装配槽参数化可达性检查（`src/` 下非定义非注释调用方）；⑤ 不许两处各留缺省常量。**5 passed**。
- **回归**：`test_T0849_list_agents_enrich.py` 4 passed；`test_T0448_工具面装配.py` 7 failed 为既有红基线（`叶子映射` 返回空 → `空值 + 字符串`，与本卡无关）。

### T-0849 list_agents 返回体补 并发占用/并发上限/成员（对标 dsh 0.3.0-rc.1，2026-12-14）

- **返回体**：`list_agents` 增 `并发占用`（running/waiting/provisioning 计）、`并发上限`、`成员`（每项 `{id, 角色, 状态}`）；旧字段 `名单`（id 列表）与 `有成员`（布尔）原样保留，向后兼容。
- **上限真源**：不新造常量 —— `并发上限` 从注入槽读代理实例值（`设代理并发上限`，宿主装配时传 `己.并发上限`），未注入按缺省 4；`造代理团队能力` 的返回字典增 `"并发上限"` 能力键。
- **落地位置**：真实实现位于 `src/团队工具.light`（`列成员执行` / `归并列成员结果`），卡面 paths 勘察后补该文件；未动 `src/代理.light` 的并发调度与上限语义。
- **判据**：`tests/test_T0849_list_agents_enrich.py` 4 passed（0 成员、3 运行+1 完成、上限 8 注入、缺键回落 4、静态锚点）。

### T-0848 UI 小件：会话标题「更多」菜单复制会话 ID + 多列表格超宽（对标 dsh 0.3.0-rc.1，2026-12-14）

- **复制会话 ID**：标题单击改为「更多」浮层（`重命名会话` / `复制会话 ID`），重命名写入逻辑不变（T-0826 定稿）。复制优先 `navigator.clipboard.writeText(sessionId)`，缺失或抛错降级 `textarea + execCommand('copy')`；成功提示「已复制会话 ID」，失败「复制失败：<原因>」。会话 id 直接取闭包里的 `sessionId`（与顶栏标题同源，不另存）。
- **多列表格超宽**：`messages.js` 渲染表格外包 `.md-table-wrap`；`style.css` 增 `.md-table-wrap{max-width:100%;overflow-x:auto}`、`table{max-width:100%;table-layout:auto}`，单元格补 `overflow-wrap:anywhere / word-break:break-word`。
- **判据**：`tests/test_T0848_ui_small.py` 5 passed（菜单项与 clipboard 收到会话 id、clipboard 缺失降级文案、表格包 wrap、静态锚点）。

### T-0847 写文件工具新增 字节 参数（writeBytes：base64/十六进制 解码保真落盘，对标 dsh 0.3.0-rc.1，2026-12-14）

- **背景**：`写文件` 只能写文本，二进制/图片只能以 base64 文本落盘；dsh v0.3.0-rc.1 的文件系统 API 新增 `writeBytes`。
- **参数**：`写文件` 增 `字节`（string，与 `内容` 互斥，同给即 isError）；前缀 `base64:` / `十六进制:`（裸文本一律报错，不猜测）。
- **解码**：全仓无 base64 能力，故自实现 `解码字节` 纯逻辑（64 字符表 + 4→3 分组；十六进制逐字节成对）。失败理由带**位置**（「base64 第 N 位出现非法字符」/「十六进制长度 N 为奇数」）。
- **落盘**：字节列表经 `码转字符` 转 latin-1 文本，走内置 `写入文件(路径, 内容, "latin-1")` —— 一字节对一码位，落盘与解码结果**逐字节一致**（判据用 `0x00/0xFF/0x41/0x80/0x7F` 实测）。宿主不支持三参写入时降级 UTF-8 文本并回 `提示：已按 UTF-8 文本落盘（宿主不支持字节写入）`。
- **文档**：`docs/宿主面登记清单.md` 增 §2.4.2「写入字节」宿主面契约。
- **判据**：`tests/test_T0847_write_bytes.py` 8 passed（中文/emoji/ASCII base64 比对、hex、非法输入位置、互斥、schema、文本分支不回归）。

### T-0846 工作区变更 git 命令默认超时 3 秒（超时跳过本轮改动卡片，对标 dsh 0.3.0-rc.1，2026-12-14）

- **背景**：`src/工作区变更.light` 的 `取快照差异` 直调 `宿主钩子["跑命令"]` 且**没有任何超时**；git 在大仓/锁冲突时卡住会拖住整轮工具调用，前端也一直等改动卡片。
- **契约**：新增导出常量 `变更命令超时秒数 = 3`；钩子调用改为 `跑命令(命令, ["超时秒数": 变更命令超时秒数])`。
- **降级**：`跑变更命令` 把钩子调用包进 `尝试/捕获`——抛错或返回 `空` 统一收敛为 `{"跳过": 真, "理由": "超时或有误：…"}`；`取快照差异` 遇跳过返回 `空`（不抛、不产卡），理由记在 `记录器.最后跳过理由`（内部诊断，不进会话消息）。旧宿主（1 参钩子）按「同步无超时」降级并在 `记录器.降级警告` 留警告，不静默。
- **宿主面**：`docs/宿主面登记清单.md` 新增 §2.4.1「工作区变更 git 钩子超时契约」。
- **判据**：`tests/test_T0846_workspace_git_timeout.py` 6 例（正常不回归 / 超时跳过不冒泡 / 空输出跳过 / 常量 3 与导出 / 静态锚点钩子在 尝试 块内 / 旧宿主降级留警告）。T0846 6 passed；`examples/test_R85_D_工作区变更.light` 回归通过。反跑：删掉 尝试 包装 → 超时用例立红。

### T-0845 待办提醒：连续 N 轮未更新待办清单提醒一次（默认关，对标 dsh 0.3.0-rc.1，2026-12-14）

- **背景**：dsh 新版加「待办提醒」——连续多条助手消息没有更新待办清单时提醒模型一次（默认关闭）。本仓此前 grep「待办提醒」= 0，提醒完全缺失。
- **纯逻辑**（`src/待办.light`）：新增 `提醒阈值=3`、`待办提醒开关=假`、按会话标识分槽的 `提醒状态表`（`{"未更新", "已提醒"}`）；`处理事件(事件类型, 会话标识="")` 扩两分支（`todo/write` 计数归零、`turn/start` 计数清空但保留「已提醒」，每会话只提醒一次）；`轮末检查(会话标识)` 轮末 +1，达阈值且未提醒过 → 返回一句文案并置已提醒。管理器 `处理事件` 委托同一实现，`造待办工具` 把会话标识带进管理器。
- **接线**（`src/代理.light`）：新增 `收待办提醒()`——本轮出现过 `todo/write`（按事件总数判断）视为已更新、计数归零；否则走 `轮末检查`，返回文案挂到 `待办提醒文本`，由 `渲染系统提示()` 追加到**下一轮系统提示**尾段；下一轮末未再触发即自动清空。提醒不进 `user/message`。两条驱动轮末各调一次；`选项["待办提醒"]=真` 打开（默认关）。
- **判据**：`tests/test_T0845_todo_nudge.py` 6 例（默认关 10 轮不提醒 / 开时第 3 轮提醒且每会话一次 / `todo_write` 重置累计 / `turn/start` 清空计数 / 代理接线挂下一轮系统提示且 0 条 user/message / 静态锚点）。T0845 6 passed、T0826 3 passed、`examples/test_待办.light` 通过。反跑：阈值改 `>= 1` → 用例 2 立红。

### T-0844 行为约束缺口：bash 只读侦察、读文件行号、先产出、轮末开放待办（2026-12-14）

- **背景**：用户复盘 agent「用诊断病症的方式反思病症」——90% 篇幅描述自己做了什么、第一时间没有可交付物；用推算冒充证据；诊断出正确动作后立刻违反；留事实性残留错误。四处都是机制缺口，不靠再补道德训诫。
- **侦察守卫对 bash 失明**：`权限.light` 新增导出 `是只读命令(命令)`（复用既有 `只读命令表` / `放行子命令表`；`&&`/`||`/`;`/`|`/`$(`/反引号/重定向/换行一律保守判非只读）。`代理.观察守卫` 在可逆性表之外补一条：`bash` 且命令判只读 → 计入只读步。此前 `grep/cat/git log` 全被当「落手」，侦察预算永远清零。
- **读文件行号**：`工具_读文件.light` 默认每行返回 `<真实行号>: <原文>`（分段读取按原文件编号，不是选区下标），新增可选 `格式:"原文"` 取裸行。`系统提示.light` 的「返回带行号」从此与实现一致。
- **先产出与证据纪律**：`系统提示.light` 规划段加「本轮先落一个可交付物（写入文件 / 提交 / 形成结论），再继续侦察」「不要用『我做了什么』的复盘代替交付；结论里没验证过的内容标注为未验证」；`提示_纪律段.light` 加一条证据纪律（行号/路径/数字必须来自本轮真实读取），规则库 5 条 → 6 条，仍按在场工具裁剪。
- **轮末开放待办**：`代理` 两条驱动的轮末在 `推提醒事件` 前调 `检查开放待办(轮次)`：最新 `todo/write` 仍有非 `completed` 项且本轮 `tool/call` 无任何写类调用 → 推 advisory（不改轮次结束原因）。
- **判据**：`tests/test_T0844_行为约束.py` 7 例；三组判据 T0844 7 passed、T0470 10 passed/2 skipped、T0487 9 passed。反跑已验证：删 bash 只读分支 → bash 用例红（只读连续 0）；读文件退回裸拼接 → 带行号用例红。
- **既有断言同步**：`tests/test_T0470_工具根与cd守卫.py` 的精确相等从 `'worktree 内容'` 改为 `'1: worktree 内容'`（只加行号前缀，不放水成 in/startsWith）。

### T-0843 思考文本存三份且每步重发：block-end 瘦身 + 历史 reasoning 默认不回放（2026-12-14）

- **现场**：单会话日志 3.0MB，`assistant/chunk` 里 reasoning 正文被写三遍（`reasoning-delta` / `block-end.block.text` / `assistant/message`）；重发上下文 91% 是思考，用户报「执行任务时卡住：疑似卡住 296s 无活动」。
- **block-end 瘦身**：真实管线（`客户端.对话响应` 整段/流式两条路）改传 `精简块结束=真`，`block-end` 只带 `index + blockType`（工具调用另带 `id/name` 收尾元信息），块正文由 delta 累积收口。`造块结束(索引, 块)` 与 `翻译流` 第四参默认值保持旧形状，直接调用方/既有示例不受影响；`流.块组装器` 两条帧都认，组装结果逐字节不变（测试内写死基准串）。
- **历史 reasoning 闸门**：`映射网络消息` 不再无条件拼 `reasoning_content`。新增 `LH_REASONING_REPLAY`：默认 `off`（历史思考一律不发），`same-model` 时只有「来源 `kind=model`、来源模型 == 本次请求模型、`读消息回放` 校验通过」才发；拼错/非法值一律回落 `off`（fail-closed）。`代理` 调用处补传当前模型名。
- **判据**：`tests/test_T0843_思考不重发.py` 3 例全绿——历史 2×2000 字 reasoning 起一轮，真实请求体无 `reasoning_content`、正文不泄漏；同一轮 `assistant/message` 与新流 `reasoning-delta` 各保留 2000 字；`block-end` 帧 2000 字块下 <10% 文本长度且 `流.块表()` 与旧基准逐字节相等。

### T-0839 编辑文件工具新增「补丁」模式：apply_patch 接上工具面（2026-12-14）

- **背景**：dsh v0.3.0-rc.1 把文件编辑模式切到 `apply_patch`。本仓 `src/应用补丁.light` 的解析/定位/回放纯逻辑早已齐全（Add/Delete/Update、`@@` 锚点、四遍规范化、按序回放），但一直没接工具面，`提示_纪律段.light` 因此还写着「本仓没有 apply_patch」。
- **工具面**：`编辑文件` 增 `补丁` 参数——给了非空补丁就直接 `解析补丁 → 应用补丁块 → 写回`，忽略 `旧文本/新文本/插入行`。当前只接受**恰好一条 Update File** 且补丁路径与 `路径` 参数一致；Add/Delete/Move to/多文件一律显式拒绝并指向 `写文件/删除文件`。应用失败回「第 N 行块在『X』阶段没匹配到」且文件保持原样。
- **纪律段**：`提示_纪律段.light` 的口径改为「apply_patch 语义由 编辑文件 的 补丁 参数承载」，编辑行补一句「大块多行改动可用补丁模式」。
- **判据**：`tests/test_T0839_patch_mode.py` 9 例全绿（两块补丁逐字正确 / 上下文不匹配报错带块行号 / 多文件拒绝 / Delete·Add 拒绝 / 路径不一致拒绝 / 替换分支不回归 / schema 含补丁）。

### T-0840 斜杠命令面板模糊与跨语言匹配（cpt → /compact，2026-12-14）

- **背景**：原面板只认「以 `/` 开头 + 整串前缀命中」，敲 `cpt` 找不到 `/compact`，中文「压缩」也找不到。
- **匹配**：`webui/slash-palette.js` 新增纯函数 `matchScore(cmd, desc, q)`：完全命中 120 > 前缀 100 > 子串 80（≥2 字符才放宽，避免 `x` 命中 `/exit`）> 连续子序列 60+间隔加成（`cpt` → `compact`）> 描述子串 40（中文可命中）。以 `/` 开头立即弹；普通输入只在强匹配（≥60）时弹，不打扰打字。导出 `matchScore` 与 `isOpen` 供行为测试。
- **判据**：`tests/test_T0840_slash_fuzzy.py` 2 例（纯函数打分口径 + 桩上真实弹面板/首项 `/compact`/Enter 回填/单字符不弹/↓ 换高亮）。

### T-0841 输入框 ↑/↓ 召回已发送消息（草稿保护，2026-12-14）

- **行为**：空输入框按 ↑ 召回本会话最近发送的消息，连按逐条上溯；↓ 逐条下行，越过最新一条即回到进入前的草稿并退出浏览态。**有非空草稿时 ↑ 不接管**（保留原生行为，不覆盖正在编辑的内容）；`Shift+↑` 不触发；历史上限 200 条、相邻重复去重。
- **让位斜杠面板**：面板在捕获阶段接管 ↑/↓，输入框处理先判 `defaultPrevented` 与 `SlashPalette.isOpen()`，两者都不会同时动作。
- **桩补齐**：`tests/webui_harness.py` 的 DOM 桩补 `dispatch(type, evt)` 与 `getBoundingClientRect()`（此前只能 `click()`，键盘行为无从触发）。
- **判据**：`tests/test_T0841_input_history.py` 2 例（两条消息的 ↑/↓ 全序列、不越界、草稿保护、Shift+↑、重复去重 + 静态锚点）。

### T-0826 新会话首条消息自动命名（WebUI 流式路径补齐，2026-12-13）

- **现场**：新建会话后侧栏/顶栏一直叫「新会话」。非流式路径本来就有「首条用户消息 → 标题」逻辑，但 WebUI 默认走流式 `后台跑一轮`，漏了这段，所以永远不改名。
- **服务端**：新增唯一入口 `自动命名会话(服务, 会话标识, 首条文本)`，只在标题仍为默认「新会话」时用「首句 + 去口头前缀 + 30 字上限」生成标题（不覆盖手动命名）；流式路径在首轮开始即调用，并推 `{"种类":"会话标题","session_id","标题"}` 帧；非流式路径改为共用同一入口。
- **前端**：`app.js` 处理 `会话标题` 帧 → 更新顶栏 `session-title` + `Sidebar.updateTitleLocal` 即时改侧栏，不用刷新或切会话。
- **判据**：`tests/test_T0826_session_autoname.py`（真起 Web 服务 + mock LLM 两条 E2E：首轮流式自动命名/SSE 标题帧、第二条不覆盖、手动命名不被覆盖；另加双路径共用入口与前端帧处理静态锚点）。

### T-0824 长思考流提速：批量渲染 + 队列去 pop(0) + 速度口径纠偏（2026-12-13）

- **前端思考流不再 O(n²)**：`appendThinking` 从「每 delta 重写全文 + 立即读 scrollHeight 强制布局」改为 50ms 合并 flush；flush 用 `Text.appendData` 增量追加（降级文本节点），summary 与贴底也只在 flush 时做。真实 Chromium 同一段 171k 字（1000 块 × 171 字）：主线程耗时 **49,266ms → 1.3ms（累积阶段）+ 0.4ms（收口 flush）**。
- **长思考自动折叠一次**：超过 20,000 字自动收起正文（只收一次，用户手动展开后不再强制关）；短思考仍保持展开跟随。171k 字默认不再全量排版。
- **实时队列去 `pop(0)`**：`实时队列` 与 `流帧缓冲` 都改用读游标 + 1024/过半摊销压缩；20k 帧取出从 66.3ms 降到游标法量级，帧堆积时不再拖慢生产者。
- **速度口径纠偏**：`会话细节` 的速度分子在「推理单独上报」（`推理 > 输出`）时补入推理 token；`推理 <= 输出`（已含推理）时保持原值，绝不重复计数。171k 思考、正文 1500 token、165s 的现场从 `9.1 tok/s` 修正为 `≈615 tok/s`。
- **判据**：新增 `tests/test_T0824_think_stream_perf.py`（前端批量渲染/自动折叠/收口尾巴 4 例 + 队列 20k FIFO/关闭 2 例 + 速度三种上游语义 3 例 + 静态锚点 1 例）；`tests/unit/test_实时流.py` 8 例、T0816/T0582/T0744 共 26 例全绿。

### T-0816 工具调用批折叠：同一批指令默认一条，点开看细节（2026-12-13）

- **默认密度对齐 deepseek-harness**：连续工具调用不再一张卡占一行，而是收进一个批次容器，消息流里只露一行「执行了命令并已调用工具 · N 条 · 状态 · 累计耗时」；点击批次头展开/收起，展开后仍是原来的单卡，单卡还能各自展开参数与结果。
- **批次边界按连续性切**：助手正文、思考、用户消息、系统行任意一条插进来，下一张工具卡自动另起一批；实时 SSE 与 `renderHistory` 回放共用同一套 `addToolCard`，行为一致。
- **失败与晚到结果**：批次内任一工具失败时批次自动展开、状态变 ✗；并行调用中晚到的结果按卡片上的批次归属回填原批次，不串到当前批次。
- **时间线可达**：右侧工具时间线点击卡片时，先展开它所在的批次再 `scrollIntoView`，避免只滚到摘要行。
- **判据**：`tests/test_T0816_tool_group.py`（6 例，复用 `tests/webui_harness.py` 零依赖 DOM 桩）覆盖三连折叠、正文断批、晚到结果回填、失败自动展开、回放同口径与静态锚点；`node --check` 两份 JS + T0744/T0621/T0811 回归共 12 例全绿。

### T-0570 计量链路：流式路径补记账 + 缓存四桶 + 会话级累计（2026-11-30）

- **流式补记账（决定性）**：`src/web服务器.light` 的 `后台跑一轮` / `后台消费待办` 在**轮次边界**调 `重置本轮()` + `记录响应(结果)`，与同步路径同口径；记账包在 `尝试/捕获` 里，失败不影响推流。此前 WebUI 走流式路径整轮零记账，顶栏才长期 `in 0 out 0`。
- **缓存四桶**：`src/代理.light` 新增 `本轮缓存读/写/推理` 累加（数据源 `块组装器.用量()` 的 `缓存读/缓存写/推理`），并把 `缓存读token/缓存写token/推理token` 写进**全部 12 处**轮次结果出口（completed / max-steps / max-tokens / aborted×2 / error × 同步·循环两个驱动）。
- **令牌计量**：`记录响应()` 认 wire 原始口径（`prompt_cache_hit_tokens` / `prompt_tokens_details.cached_tokens` / `prompt_cache_miss_tokens` / 推理）与中文桶键，输入桶 = `prompt_tokens − 缓存读`；新增 `缓存命中率()`（1 位小数，分母 0 → 0）与 `重置累计()`（会话级）；计费改为 `输入×未命中价 + 缓存读×命中价 + 缓存写×未命中价 + 输出×输出价`，命中价表与常量集中在本模块。
- **统计帧只增不改**：新增 `本轮缓存读/本轮缓存写/本轮推理`、`累计输入/累计输出/累计缓存读/累计缓存写`、`缓存命中率`、`步数`；既有 6 键（种类/本轮输入/本轮输出/累计总/花费/上下文使用率）一个不动。`上下文占用` 改为 `输入 + 缓存读 + 缓存写`（真实 prompt 总量），修掉「命中 90% → 使用率 2%」的低估。
- **判据**：新增 `tests/test_T0570_计量链路.py`（真起服务 + mock LLM 走流式两轮 + 令牌计量器纯逻辑片段）。`python -m pytest -q tests/test_T0570_计量链路.py tests/test_T0404_会话细节.py tests/test_T0466_使用率显示.py` → 21 passed。

### 工具面强化批次：六条主线 + 收口修复（T-0496 ~ T-0531，36 卡，2026-11-27）

- 批次范围：T-0496 ~ T-0531 共 36 张卡、9 个 agent 参与、累计 61,071 秒（约 17 小时），全部 `state=done` 且 verify 退出码 0；产物已合入 lightharness / hive main。完整盘点见 `docs/功能对标/T0496-T0531_工具面强化批次收口报告.md`。
- 默认零侵入：预算信号、双级可见性、校验闸门、熔断器在默认配置下，既有调用点返回逐键不变（各卡都带「未配置 → 与改动前一致」判据）。

#### W1 能力发现（T-0496 ~ T-0500）

- **T-0496** 能力域（domain）元数据：160 工具回填 `domain`，纯元数据，不参与预设过滤 / 白名单 / 执行 / 剪枝；MCP 工具按 `mcp_<server>` 动态解析，横切与编排边界工具逐名带理由（`src/工具面装配.light` §9）。
- **T-0497** 双级可见性：`allowedTools` 硬白名单（剪枝发生在 schema 构建之前）+ `focusedTools` 软聚焦（只前置并打「聚焦」标，不剪枝）；两键全空时工具面与改动前逐件一致。
- **T-0498** 分层披露（tier）：核心名单 + 预算公式（默认可配、min 保底），预算不足按层 1→3 降级并给「搜索桥」1 轮加载全量定义；折叠不等于删除，层 3 仍可 1 轮加载。
- **T-0499** ctx 装配族四合一：四模式覆盖原四工具全部能力，原名保留且幂等缓存，非法 mode 返回与 T-0504 同字段信封。
- **T-0500** 160 工具目录能力发现组合验收：暴露条目 name 形状与剪枝时点问题，由 T-0497 R2 + T-0498 R2 重验通过。

#### W2 语义化命名（T-0501 ~ T-0503、T-0525）

- **T-0501** `<域>.<动作>` 命名规范 + 160 条 `tool_NN → 语义名` 映射表 + 27 条保留别名（`docs/工具命名规范.light.md`），域前缀与 T-0496 的 24 个域一一对齐。
- **T-0502** 别名机制落地：装配侧语义名与旧名等价解析，同族工具与 trace 不回归。**模型面线名三子项（点号线名 / T-0488 线名正则 / 白名单等价）未落地**，状态按 partial 登记，见收口报告 §3.2-2。
- **T-0503** 中英混合三档治理：151 个中文名分双轨 18 / 展示 44 / 退役 89，展示层只读，不进注册表 / 别名表 / 解析。
- **T-0525** 映射表判据去环境依赖：从「长度硬等」改为「前缀一致 + 未登记清单」，豁免口径写入 `docs/工具命名规范.light.md` §6.1。

#### W3 错误可操作化（T-0504 ~ T-0507）

- **T-0504** 统一校验错误信封（10 键）：模型面校验入口 + 缺字段 / 类型错 / 枚举越界的可操作建议；与 T-0505 运行时信封同族，键集由判据钉死。
- **T-0505** 运行时异常结构化 + `retryable` 白名单：只有 timeout 为真，调用方显式传「真」不能越界；未知 / 空类型保守归 internal。
- **T-0506** 建议可操作化：期望结构示例单层折叠，标量错误不塞结构；`造编辑命中错误` / `造路径越界错误` API 已备，`src/工具_编辑文件.light` 的 0 / 多命中分支待接线。
- **T-0507** 校验熔断与反馈闭环：缺必填 / 类型明显不符 / 枚举越界提前拦下，预校验默认关、门限默认 3，连续三次参数错才熔断。

#### W4 可逆性守卫（T-0508 ~ T-0511）

- **T-0508** 可逆性四级分级（read_only / reversible / semi / irreversible）元数据，未登记或缺档 fail-closed 到 irreversible；`docs/风险分级规范.light.md` 同批落地。
- **T-0509** 按级确认门控：策略层按不可逆程度递增，执行器接第 8 参门控，审批批准后放行。
- **T-0510** bash 命令动态高危识别：递归强删 / 覆盖移动 / 重定向覆盖 / 宽权限 / 递归权限五类模式，低误报（普通清理、构建只读命令、常规 chmod 不误判）。
- **T-0511** 全量守卫一致性：真实注册表 47 个不可逆工具中 46 个无审批即拒，`approval=allowed-once` 时 160 全放行；策略层 / 执行层 / 日志三层一致。

#### W5-B 预算与提示压缩（T-0512 ~ T-0514）

- **T-0512** 每轮 token 预算信号（软提示）：本轮 / 累计 / 剩余额度，默认每轮注入，窗口与阈值有默认值，未到阈值不触发，显式停用则既不触发也不注入。
- **T-0513** 参数下沉：把工具实参键名从常驻系统提示搬进 schema description，常驻 **559 → 206 字符（-63%）**；常驻区不再出现任何实参键名，参数签名与调用方式逐字不变。下沉只是把字节搬到 schema description，收益要靠按需披露兑现——`系统提示.light` §6 旧逐工具段尚未替换，线上收益未兑现（遗留）。
- **T-0514** 预算集成回归：下沉基线逐字取自真实系统提示，常驻压缩账本自洽、压缩比过半，头部 token 账可分解对账，20 轮总净省为正。

#### W6 可观测性（T-0515 ~ T-0518）

- **T-0515** traceId 生成与穿插传递：每次执行唯一，失败响应带 suggestion 与 traceId，权限拒绝 / 异步并发路径同样穿插，成功路径不冗余暴露。
- **T-0516** 失败 → 重试 / 改方案关联回归：同根链逐次增长、可整族回溯，独立失败不串链，不可重试错误给改方案依据。
- **T-0517** workflow / 子代理执行结果结构化：统一信封 + 每步耗时 / 状态 + traceId，失败带重试次数并传播；真实 workflow / 子代理运行时尚未消费（遗留）。
- **T-0518** 结构化查询决策回归：**6/6 vs 纯文本 5/6**，达成正确决策轮次更少；探测轮数是真实执行成本而非估算。

#### 收口修复（T-0519 ~ T-0531）

- **T-0519** hive MCP 时区崩溃；部署侧 fb98 节点需重启才生效。
- **T-0520** 编译 / 词法 3 缺陷：用中间变量规避 `(a+b)//2` 类丢运算，跨仓修复另见 T-0529 条目说明。
- **T-0521** 装配层契约 6 条按「实现权威」修正。
- **T-0522** MCP 工具自持叶子（来源为真实挂载登记表）+ 技能发现确定性顺序（组内按技能名排序）。
- **T-0523** E2E 超时与目标事件判据收口。
- **T-0524** CI 台账分账：6 条真红 = 5 条唤醒线程挂死 + 1 条路径污染。
- **T-0526** Web 服务唤醒线程随 `停止()` 退出：停止标志 + `join(3s)` + 守护线程兜底（commit `75c6b6f`）。
- **T-0527** 每轮唯一临时目录，不再写死 `/tmp`。
- **T-0528** 0.88 全量复跑 **641 例**（584.3s），6 条真红转绿、**新增红 0**，台账销账（commit `329a425`）。
- **T-0529** 编译器括号优先级：`(A or B)==假` 左操作数漏括号致反转（`_fold_binary_spine`）；与 T-0520 的 `(a+b)//2` 不是同一个 bug，且 0.88 旧副本未同步、未做双平台复现。
- **T-0530** 预设页判据口径：分组 3 组与 `预设清单(类别)` 对齐，字面量 4/9 不写死。
- **T-0531** 会话占用竞态：直调处理器且不消费流时，占用 ≤5s 释放，同会话可继续。

#### 本节未关闭的遗留（详见收口报告 §3.2，共 16 项）

- T-0508 判据仍断言 168 条表 + 75/40/5/48，与当前注册表 160 工具 / 72/36/5/47 不符，`tests/test_T0508_可逆性分级.py:179-185` 为确定性红灯；`docs/风险分级规范.light.md:196-198` 同步陈旧。
- 五处纯函数未接生产链：T-0497 可见性、T-0512 预算、T-0513 系统提示 §6 替换、T-0517 运行时消费、T-0496 新工具默认域。
- T-0506 / T-0507 各有一处未接线；T-0502 模型面线名未落地；T-0531 的 `os._exit(0)` 临时 workaround 仍在 HEAD。

### 排队可见性三卡收口：状态出口 / 前台活动条 / 后台可停止（T-0554 ~ T-0557，2026-11-30）

**范围（三卡各自的边界，改动都只增键、默认行为不变）**

- **T-0554 服务端状态出口 + 可消费性**：`GET /api/sessions/:id/queue` 在三键之外**只增**
  `占用秒 / 上限 / 超时秒 / 执行 / 待办`（`执行` 含 `编号/文本/开始时刻/心跳时刻/心跳年龄秒/阶段/步号/工具/状态`，
  `待办` 含 `编号/文本/状态/已等秒`）；202 入队即把用户原文写进会话历史（`[排队#编号@入队时刻]` 标记，
  执行侧按标记去重，不重复追加）；出队 = 写 `[开始]`，跑完才写 `[完成]`，异常/停止/超时一律写 `[失败]`。
- **T-0555 前台可见性**：常驻活动条（运行段：已跑秒 / 第 N 步 / 工具 / 最近活动；队列段：「排队 N 条」+ 逐条已等/剩余），
  心跳停 45s 转红字「疑似卡住」并露出「停止本轮」；202 **不再回滚气泡、不再回填输入框**（改为
  `排队中 · 第 N 位` 徽标 + 起轮询）；轮询不再有 60 秒寿命，只按「忙 || 深度 > 0」续命；
  刷新页面按 `lh.session` 恢复会话并立即探一次 `/queue`；`[排队中]/[开始]/[完成]/[失败]` 回放成系统提示、不进模型历史。
- **T-0556 后台轮次可停止 + 心跳**：202 消费轮次登记运行项（来源=后台）并挂心跳回调；
  `POST /api/task/stop` 对该会话生效（置停止 + `代理.终止("user_stop")` + 杀工具子进程），
  轮末安全边界退出、保留已产出内容并写中止回执；不改 `代理.light` / `总入口.light` 源文件（只在 web 层包装）。

**默认值**

- `HARNESS_QUEUE_TIMEOUT`（202 待办超时）**默认 600s**（旧口径 120s 过短：正常 agent 轮次 5~10 分钟很常见，
  会把后面排队消息全判失败）。显式正整数直接生效（不受 600 下限约束），用于验证「超时可见失败回执」（如 1s）。
- 队列待办上限 8、插话上限沿用 `会话队列` 既有默认；唤醒兜底扫描周期 2s（`web服务器.light:3099`）。

**T-0557 全链路验收（黑盒，真起 `examples/运行Web服务器.light` + 本地 mock LLM）**

- 新增 `tests/test_T0557_排队全链路E2E.py`：① 首轮流式请求发出后客户端直接断开（模拟刷新）→ `/queue` 仍 `忙=true`、
  轮次结束后 `GET /api/sessions/:id` 有完整 user/assistant；② 断流后第二条 202 位置 1；③ 消息顺序
  `user → assistant → [完成]`，`[完成]` 在 assistant 之后且 `完成时间` 晚于入队时刻；④ 排队轮次执行中点停止 →
  10s 内 `忙=false/深度=0`、有 `[失败]` 回执、之后同会话再发直接 200；⑤ `node --check webui/app.js webui/messages.js`；
  ⑥ 前端（node + DOM 桩）刷新后接上活动条 → 发第二条 202 → 气泡在 / 输入框空 / 「排队 1 条」→ 点「停止本轮」
  真打 `/api/task/stop`；含一条反跑（202 分支不挂徽标 → 用例立红）。
- 验收命令（全绿：单文件 5 passed + 4 xfailed 约 70s；四文件合跑 33 passed + 4 xfailed 约 95s）：
  `python -m pytest -q tests/test_T0557_排队全链路E2E.py tests/test_T0490_继续排队可见.py tests/test_T0454_前端可观测.py tests/test_T0472_任务控制.py`
- 4 条 `xfail`（`strict=False`）记录**尚未成立**的期望，根因与文件:行见 `docs/问题档案.md` §T-0557：
  首轮直跑无执行项/心跳、`/queue` 无「无响应」口径、停止无法中断进行中的模型请求、
  `stream:false` 轮次堵死事件循环导致「孤儿兜底」在该路径不可达。建议由 T-0558 承接修复。

### 系统提示上下文接线：环境 / 权限 / 技能 / MCP 进真实会话（T-0489）

- `src/总入口.light`：`通用工具契约文本(工具名表, 上下文)` 与
  `默认系统提示文本(项目根, 工作目录, 工具名表, 上下文=空)` 增上下文参数（第 4 参，向后兼容）；
  `本轮系统提示(会话对象, 工具名表=空)` **单轮只收集一次**上下文再交给 `生产提示文本`：
  环境（`sys.platform` / `HARNESS_SHELL` / 工作目录 / 项目根 / `HARNESS_TZ_OFFSET` 缺省 480 /
  epoch 毫秒）、权限（会话头 `权限预设` / `审批策略`，缺省空不渲染）、技能
  （`技能目录.发现技能(项目根, [工作目录])`，失败降级空表）、MCP 服务器名表
  （复用 `取MCP配置路径` + `解析MCP配置` 的装配前枚举，只取名不连接）。
  `跑一轮` 传 `装配注册表.名单()`，让工具选择段与 MCP 段按真实工具面渲染。
- 文档：`docs/功能对标/模式规格.md` 增「§0.4 系统提示分层」（层序 + 各层来源 + 预算 6000）；
  `docs/功能对标/对标清单.json` 增 #380–#387（六段 + 工具面白名单 + 模型摘要）；
  新增判据 `tests/test_T0489_收口.py`。
- 实测：standard 生产工具面 **168 → 22**（20–30 白名单口径，与 `组装注册表("standard").名单()` 逐件一致）；
  带上下文生产提示 3,150 字、默认系统提示（两级 AGENTS）2,673 字、生产装配快照 3,260 字，
  硬上限 **6000** 未截断；压缩检查点保持「摘要来源=model」的 **模型摘要** 八段契约。
- 验收：`python -m pytest -q tests/test_T0489_收口.py` 全绿；`python -m pytest -q tests` 零 failed；
  `node --check webui/app.js` 通过。

### 正交组合：Agent 模式(4) × 工作方法(5) = 20，默认 标准×默认（T-0441）

- `src/预设组合.light`：新增 §2.6 正交层 —— `代理预设清单()` / `工作方法清单()` / `解析组合()` /
  `组合串()` / `方法删减()` / `代理行表()` / `组合行表()` / `组合矩阵()`（4×5=20）。
  `组合清单()` 由 8 项扩到 9 项（新增 `default`，order 5，方法组顺延 6-9）；
  `组合(标识)` 与 `是已知预设(标识)` 改为先解析组合串，裸 id 作为兼容别名。
- `src/预设.light`：`模式系统提示` / `模式终止条件` / `模式开关表` 先 `解析组合` 再取**方法维**；
  `default` 提示为空、终止为空、开关为空。`内置预设文案` 增 `default`（「默认」）。
- `src/设置页.light`：`default` 元数据（order 5，类别 method）与帮助正文；方法组由 4 → 5。
- `src/总入口.light`：装配走组合串；新增 `HARNESS_METHOD` 与 `HARNESS_PRESET` 正交合成；帮助行同步。
- `src/cli外壳.light`：新增 `--method` 取值旗标、`解析工作方法()`、`组合预设标识()`；
  `--preset` 合法集合扩到「9 个 id + 20 个组合串」，合法入参**原样返回**（会话存储口径不变）。
- `src/web服务器.light`：`/api/chat` 支持可选 `method`；`归一化预设()` 产出规范化组合串，
  注册表缓存键改用组合串（避免 `ptc+brainstorm` 与裸 `ptc` 串味）；统计帧增 `模式` / `方法`
  （旧字段不动）。会话存储仍「裸 id 原样存，带 method 才升级组合串」。
- `webui/`：主输入区与新建会话面板都改为两下拉（Agent 模式 × 工作方法，默认 standard/default）；
  `localStorage.lh.mode` 旧单值按「裸代理 → +default，裸方法 → standard+」升级；
  `index.html` 增 `#method-select`（默认档「默认」）。
- 文档：`docs/功能对标/模式规格.md` 增「0.3 正交组合」（解析规则 + 删减表 + 20 组合表 + 入口），
  并把 0.1 的「刻意不做正交」标注为已被本卡取代；新增判据 `tests/test_T0441_组合模式.py`。
- 等价性：`standard+default` 与旧 `standard`、`代理+default` 与旧代理、
  `standard+方法` 与旧 4 方法，行数/叶子集逐项相同（旧快照一字未改）。

### 模式分层：Agent 模式（4）与工作方法（4）分开呈现 + 运行轮数上调（T-0439）

- `src/预设组合.light`：`组合清单()` 每个条目新增 `类别`（`agent` / `method`）；新增
  `预设类别()` / `是代理模式()` / `是工作方法()` / `预设分组()`；`预设清单()` 新增可选
  `类别` 过滤（空串 = 全部 8 项，老调用点不用改）。类别只是呈现维度，会话里存的仍是单个预设 id。
- `src/设置页.light`：预设元数据新增 `类别` / `分组名`，新增 `造分组名()` 与 `预设分组按序()`；
  `src/设置预设页.light` 的 `分组列表()` 从「内置 / 自定义」改为「Agent 模式 / 工作方法 / 自定义」。
- `webui/`：主输入区下拉、新会话面板、设置页三处都按两组渲染（`<optgroup>`），值仍是单个预设 id。
- `src/步数上限.light`：单轮步数缺省 `25 → 96`（唯一真相仍是 `步数缺省`）；`src/代理.light`
  属性缺省改为从 `步数缺省` 取，不再抄第二份常量；
  `src/目标续跑.light`：`续默认最大轮数 8 → 64`（单目标 `maxGoalRounds` 仍可覆盖）。
  环境覆盖仍走 T-0425 的 `解析最大步数`（请求 > `HARNESS_MAX_STEPS` > 缺省，1..1000）。
  参考 DSH `tool-ralph` 的 `maxRounds` 默认 256，本仓一轮成本更高，故取 64。
- `docs/功能对标/模式规格.md` 增「0.1 分层」「0.2 轮数预算」两节；`docs/配置参考.md` 记
  `HARNESS_MAX_STEPS`；新增判据 `tests/test_T0439_模式分层与轮数.py`。

### 流式输出时允许切换会话：先中止当前流再切换（T-0422）

- `webui/app.js`：`selectSession` 与 `new-session-btn` 的 streaming 分支不再「弹提示 return」，
  改为先 `abortActiveTurnForSwitch()` 收口本轮再走「拉历史 + 回放」；同会话仍早返回不误伤。
- 新增 `abortActiveTurnForSwitch()`：`turnEpoch += 1` → 摘除并清空 `localQueue`（文本放回输入框，
  不静默吞字）→ `finalizeTurn()`（保留已渲染内容）+ `setStreaming(false)`（去 streaming class、
  停本地计时、放开按钮）→ `controller.abort()`。
- **abort 竞态（世代号 epoch）**：`sendMessage` 发起时快照 `myEpoch`，`resp.ok` 判定、`then`、
  `catch`（含 AbortError）、`finally` 全部先比对 `isTurnAlive(myEpoch)`，对不上就静默放弃；
  `readStream(resp, epoch)` 在 `handleFrame`/`pump` 同样校验，切走后残留 SSE 帧一律丢弃。
- **队列取舍**：切走时整队清空——老会话的排队消息不发到新会话；文本拼回输入框（输入框为空时），
  提示「N 条排队消息已放回输入框」。用户主动中止仍走 `AbortError → finalizeTurn`，不碰 `rollbackTurn`。
- 提示「已停止当前输出并切换会话。」由 `announceStreamAborted()` 在渲染完成之后发出
  （`renderHistory`/`newChatState` 会清屏，提前发会被吃掉）。
- 新增 `tests/test_T0421_流式切换会话.py`（7 passed）；`node --check webui/app.js` / `messages.js` 通过。
- 未动 `src/*.light`、`sidebar.js`、`messages.js`、`index.html`。

### 判据文件号对齐：T-0408 测试改名（T-0421）

`tests/test_T0410_会话读取三个缺陷.py` 更名为 `tests/test_T0408_会话读取三个缺陷.py`
（判据文件号与卡号对齐；T-0410 是 lightmem 的另一张卡）。用例、断言与 fixture 未变。
同步修正引用：`docs/API参考.md`、`tests/test_T0399_新会话对齐.py`、
`docs/功能对标/对标清单.json` 中 T-0408 证据路径。下文 T-0408 历史条目保留旧名作为当时记录。

### plan 模式闭环：/plan · exit_plan_mode · 投影（T-0420）

- 新增 `src/计划工具.light`：`exit_plan_mode` 工具规格 + 参数校验（空/非字典/空白计划 fail-loud，
  `title` 缺省取首个 markdown 标题、再回「计划」），回包 `concludesTurn:true`。
- `src/计划模式.light` 新增 `折叠计划状态`：把 `plan/mode` 与最后一次 `plan/submitted` 折成
  `{active,pending,text,title}`，供 HTTP 投影与前端共用。
- `src/web服务器.light`：新增 `/plan`、`/plan on`、`/plan off` 命令（不调模型、不走轮次；忙时 409），
  落 `command/run`/`command/done`/`plan/mode`；`active` 时只额外注册 `exit_plan_mode`，成功后落
  `plan/mode(false)` + `plan/submitted`；`GET /api/sessions/current` 与 `GET /api/sessions/:id` 新增 `计划` 键。
- **与 `topdown` 解耦**：计划模式不再由 `会话模式 == "topdown"` 自动打开，只认会话事件；
  `src/代理.light` 的计划模式拦写对 `exit_plan_mode` 放行。
- 提示注入：`src/预设组合.light` 的 `计划提示文本()` 取规划组 `plan-mode` section，
  `src/总入口.light` 在系统提示前置注入（人格与默认契约仍在其后）。
- 前端：`webui` 顶栏「📋 计划中」角标 + 计划面板（`applyPlanState`），SSE `种类:"计划"` 帧即时刷新；
  重启/切会话按 `计划` 键回填。
- 文档：API 参考补 `/plan` 命令面与 409；《模式规格》plan 段翻为「T-0420 已接线」并逐条列入口/出口/投影。
- 新增 `tests/test_T0420_计划模式闭环.py`（纯逻辑 + 真起服务的命令闭环 + 接线静态），
  `examples/test_计划模式.light` 补投影与出口工具判据。

### brainstorm 装配层写文件收口（T-0419）

- `src/总入口.light` 工具叶子映射：`读文件→tool-fs-read`、`写文件→tool-fs-write`。
- `src/预设组合.light`：standard / 编码(`ptc`) / 组装(`cordis`) 三张基底表把单行 `tool-fs` 拆成
  `tool-fs-read` + `tool-fs-write`；`brainstorm` 去掉写文件（只留读/搜索）。
- 判据同步：`test_T0403` 的期望行数/叶子数与断言改用新叶子名，
  `test_已知粒度缺口_写文件仍挂在tool_fs` 改名 `test_brainstorm装配层没有写文件` 并正向断言；
  `examples/test_预设组合`、`test_预设挂载过滤`、`test_设置预设页` 行数同步。
- 新增 `tests/test_T0419_工具叶子拆分.py`（映射层 + brainstorm 无写文件 + 读写落点不同）。

### 文档收口：T-0399 判据修正 + 对标台账 + 用户面文档（T-0418）

- 修 `tests/test_T0399_新会话对齐.py::test_文档与对标登记到位`：不再断言「尾部 5 条正好 #366~#370」，
  改为「编号升序无重复 + #366~#370 按编号存在 + 各自登记 T-0395~T-0399」。这条判据此前被
  T-0406 追加 #371~#376 打红（main 恒 1 failed），现已恢复；T-0399 整文件 8 passed。
- 对标清单：`#369` 销掉「待合入」；`#371~#375` 由 `partial` 翻为 `done` 并追记「接线已由 T-0407
  落地（main 41ae48a）」；`#376` 文字「#371~#375」更正为「#371~#376」；新增 `#377`（T-0407 收口接线）
  与 `#378`（T-0408 会话读取三缺陷）。现 372 条、末号 #378。
- **API 参考**：补 `/goal`、`/compact` 命令面，忙时 `202` 排队 / `429` 满队 / `409` 压缩撞车，
  `X-LH-Interrupt: 1` 插话，统计帧 `开始时刻/完成时刻/耗时秒/速率/轮次数`，索引 `完成时间`；
  新建会话的 `模式` 字段改为 8 预设（以 `预设清单()` 为准）。
- **配置参考**：补 `HARNESS_MODEL_CONTEXT_WINDOW`（32768）、`HARNESS_COMPACTION_THRESHOLD_RATIO`
  （0.75）、`HARNESS_COMPACTION_KEEP_COUNT`（10），并写明默认窗口由 128000 统一为 32768 的口径。
- **快速开始**：补 8 模式对照表与《模式规格》链接、排队/插话/计时/tok/s 的预期现象与排查；
  **docs/README** 更新条数与索引（372 条、编号至 #378；加入《模式规格》）。
- `docs/功能对标/模式规格.md`：已随 T-0407 落地的「接线在 T-0407」翻成「已接线（T-0407，main 41ae48a）」；
  plan 三项（`/plan`、`exit_plan_mode`、前端投影）如实标注「仍未接线（卡 T-0420）」；
  brainstorm 拆叶子仍标「卡 T-0419」。
- 新增 `tests/test_T0418_文档收口.py`（文档口径防漂移：判据写法、台账状态、API/配置/快速开始必含键）。

### 补记：T-0401～T-0406（纯逻辑面，接线见 T-0407）

- **T-0401 目标续跑**：`续续跑决策` 三值（续跑/完成/停止）、`续记账`/`续合并目标变更` 台账、
  默认最大 8 轮 / 无进展阈值 2；`目标` 工具规格可注册。
- **T-0402 压缩升级**：checkpoint 框架消息 + 源序号表、token 口径尾部保留（tool 配对保护）、
  注入式摘要器、结构化 `检查并压缩详情`、单一 `压缩配置解析()`。
- **T-0403 四种新模式**：`topdown`/`bottomup`/`brainstorm`/`lazy` 由标准组合行表增删叶子派生；
  `模式系统提示`/`模式终止条件`/`模式开关表`/`需开源检索` 纯逻辑；设置页元数据与帮助正文补齐。
- **T-0404 会话细节**：`时算速率`/`时格式化时刻`/`时造细节行`/`时补统计字段`/`记完成时间`；
  旧索引缺键回空不报错。
- **T-0405 会话队列**：同会话串行、插话优先于排队、空队列与并发入队不丢件。
- **T-0406 模式规格**：`docs/功能对标/模式规格.md` 6 模式 × 7 小节契约；三条硬约束按判据写死。

### 修复：会话读取三缺陷（T-0408）

- `GET /api/sessions/current` 显式 `?session=` 优先于令牌绑定（多会话标题不再串）；
- 落库 `tool-result` 与 SSE 同口径下钻 `content` 子块并回填 `工具名`/`调用id`（重放不再恒空）；
- `会话存储.保存索引` 临时文件名加 pid + 随机后缀并加进程内可重入锁（并发落盘不再互踩）。
- `tests/test_T0410_会话读取三个缺陷.py`（3 条）在 base 上 3 failed、修复后 3 passed；
  T-0399 的 strict xfail 已转正向断言。

### 收口接线：四组前置模块接进 6 个热点文件（T-0407）

- **目标续跑**：`/goal <描述>` 建会话目标 → `web服务器` 的同步/流式两条路径都改成
  「`当` 循环：跑一轮 → `续记账`/`续续跑决策`」；模型调 `目标` 工具 `complete` 后由
  `goal/change` 事件收口。`目标` 工具只在「本会话有目标」时注册（`工具注册表.执行` 会裁掉
  `变更/新状态`，故 execute 用本会话闭包落事件 + 回写台账）。
- **压缩**：`压缩配置` 进入每轮代理选项（自动压缩从死代码变活）；新增 `/compact` 服务端命令入口
  （不调模型、走 `压缩策略.压判断触发(入口=手动)` + `压缩.light.压缩到最近`），SSE 与普通回包
  都能发「压缩」事件帧；`/compact` 与并发流式请求撞车时回 409 并复用 `压缩命令` 的排队文案。
- **四种新模式**：`预设清单()` 成为 400 文案与 CLI help 的唯一来源（5 处硬编码清除）；
  `预设.模式系统提示` 在 `跑一轮` 注入 `系统提示文本`；`topdown` 每轮重设 `计划模式`；
  前端下拉由 `MODE_NAMES` 运行时补齐（index.html 只留老四项，避免两处清单漂移）。
- **会话细节**：统计帧新增 `开始时刻/完成时刻/耗时秒/速率/轮次数`；前端顶栏实时计时 +
  `tok/s`；`状态.busy` 呼吸动画；完成后 `记完成时间` 落会话库。
- **排队/插话**：会话级闸门 + 同一 `当` 循环在轮末先看续跑、再取插话、再出队；忙时普通消息
  `202`（回位置/深度/上限）、插话走 `X-LH-Interrupt` 请求头、`/compact` 409；前端流式中本地
  排队 + 「排队中 N」角标 + 「立即插话」按钮。占位归属：非流式请求在 `处理对话` 里拿，
  流式请求由 `推流实现` 在真发帧时拿、发完在 `最终` 释放——直调处理器的自测不消费流，
  因此不会被误判成排队（保留旧的串行 200 行为）。
- 新增 `tests/test_T0407_收口接线.py`（10 条，真起服务 + 脚本化 mock LLM）；
  `tests/test_流式推流接线契约.py` 同步补 3 条接线契约（后台跑一轮仍是单参、轮末才关队列、
  压缩帧/计划模式/压缩配置在位）。反证：移除 `压缩配置` 一行后自动压缩用例立红（已还原）。

### 对齐验收：新会话五件事整链（T-0399）

- 新增 `tests/test_T0399_新会话对齐.py`：**真起服务进程、真走 HTTP**（不是直调处理器方法）——
  脚本化 mock LLM（纯标准库 `ThreadingHTTPServer`，零新依赖）驱动工具调用，
  一条链验完：建会话带目录 → 首条消息带 `preset`/权限/`attachments` → 两会话不同目录+不同权限
  **并发**隔离（工具放行/拒绝各按会话）→ `/compact` 后续聊 → 切回旧会话恢复模式/权限/目录。
  共 6 条正向用例 + 2 条 `strict xfail` 缺陷钉桩（见下）。中间态反证：只合入 T-0395 时 5/6 正向用例红。
- `docs/快速开始.md` 补「新会话落地页五件事」冒烟 checklist（目录/模式/权限/附件/压缩，含预期现象与排查），
  并修正三处与实测不符的说法：`自定义` 权限预设**会**落库；`cwd/check` 接受相对路径而**建会话**不接受；
  `HARNESS_ROOT` 是「会话级设置根」，会话 JSONL 在 `$HARNESS_HOME/sessions`（原表把两者混为一谈）。
- `docs/API参考.md` 补 `POST /api/sessions` 新字段、`GET /api/cwd/check`、`GET /api/sessions/current` 新键、
  `POST /api/sessions/:id/模式权限`、`POST /v1/chat/completions` 的 `preset/权限预设/工作目录/attachments`，
  并新增「落库消息形状与已知缺口」「流式下的差异」两节。
- `docs/功能对标/对标清单.json` 末尾追加 #366~#370（T-0395~T-0399，旧条目与旧编号未动）。
- 本卡只改测试与文档，**不改业务代码**。走这条整链新暴露的业务缺陷已按红线单独开卡，本卡只如实
  文档化 + 用 `strict xfail` 钉住（修好后钉桩会变红，提醒改回正向断言）：
  1. `GET /api/sessions/current` 带认证令牌时忽略 `?session=`，返回该令牌最后创建的那个会话
     —— 受影响的是前端 `refreshSessionTitle()`（多会话会取到错标题）；
  2. 落库的 `tool-result` 消息 `结果` 恒为空串（事件层 `tool/result` 里有正文，落库路径只扫顶层
     `type=="text"`，扫不到嵌套的 `{type:"tool-result", content:[{type:"text"}]}`）—— 会话重放看不到工具输出；
  3. `会话存储.保存索引()` 的临时文件名固定为 `<索引>.tmp`，同进程两轮对话并发落盘时互踩
     → 偶发 500「会话持久化失败」；本卡改走「两个 HTTP 客户端并发」的真实形状绕开它。
- 其它既有边界（未变，已在文档写明）：文件类工具仍按进程根取根（未按会话 cwd）；
  `attachments` 未进模型消息；Web 层无独立压缩端点（`/compact` 只是一条消息）。

> **`src/web服务器.light` 拆分（T-0393）Phase 1**：先交方案再保守迁移，本轮零行为回归。

### 新增

- **拆分方案文档** `docs/web服务器拆分方案.md`：通读 121KB / 2238 行的 `web服务器.light`，
  划出 8 个关注点边界（B1 请求级纯辅助 / B2 流式推流 / B3 异步路由分派 / B4 静态资源 /
  B5 会话 CRUD+会话模型 / B6 配置设置快捷键 / B7 审批权限 / B8 提供商枢纽插件），
  逐函数归属 + 依赖方向（子模块 → 地基；入口 → 子模块；子模块间不互依、不依赖入口以避环）。
- **子模块 `src/web_请求辅助.light`**（边界 B1，无状态纯辅助下沉）：承载自 `web服务器.light`
  抽出的 9 个纯函数——`取环境变量` `自定义键表` `处理健康检查` `提取查询令牌` `解析查询参数`
  `分割字符串` `解析会话标识` `是回环地址` `加跨域`，全部 `导出`。判据：无状态（不碰
  `全局服务` 单例 / 不碰 `Web服务端` 类）、无反向依赖（全仓无 `从 web服务器 导入` 这 9 名）、
  依赖极简（仅 `JSON 序列化JSON`；`环境变量` 为地板内置）。

### 变更

- **`src/web服务器.light`（121141 → 119161 字节）**：删除上述 9 个函数体，原地改为
  `从 web_请求辅助 导入 …` 同名转发导入。导入即注入本模块命名空间，故类方法内 48 处
  `加跨域(…)`、`处理对话` 内 `解析会话标识(…)` 等**裸名调用一行未改**，对外 `导出 处理健康检查`
  照旧。**薄入口 + 同名转发**，每步可独立回滚。

### 明确不拆（有硬约束，详见方案文档 §0）

- **流式推流三件套**（`造流式响应`/`后台跑一轮`/`推流实现` + 实时流/线程/流发送 导入）
  **留在入口**：`tests/test_流式推流接线契约.py` 直接对 `web服务器.light` 源码文本断言，
  抽走任一即契约变红。
- **`路由处理器` + `全局服务` 单例**留在入口：互相引用，抽走会引入循环导入（R105 已踩坑）。
- **`Web服务端` 巨类 74 方法**：光明语不支持分文件定义同一类，需「组合 + 委托」结构性改造，
  违反「保守分阶段」，留作评审后 Phase 2（B4→B7→B5→B6→B8）。

### 验证

- 流式契约 `tests/test_流式推流接线契约.py`：**5 passed**。
- Web 真机冒烟 `python 运行.py examples/运行Web服务器.light`：能启动，`GET /health` →
  `{"status":"ok"}`、`GET /api/config` → 200、`加跨域` CORS 头经真实 HTTP 验证仍在。
- Web 端点 examples 全 rc=0：`test_web路由` `test_web服务器E5` `test_r108新端点`
  `test_会话导入导出` `test_审批API` `test_R42_真实webhook` `test_工作目录设置`
  `test_引导稍后配置` `test_会话模型选择`。
- `tests/unit/`：**无新增红**（686 passed / 13 skipped，与拆分前基线一致）。

## [v0.7.0-rc1] — 2026-11-19（发布收口）

> **CI 可信度修复 + 三远端发布收口**：补齐 pytest 插件硬依赖 + 两仓 CI 接入 lightplugin，
> 杜绝「假绿/假红」；合入 T-0393/T-0394 后按 `pyproject.toml` 的 `0.7.0rc1` 打正式 annotated tag。

### 修复（CI / 依赖）

- **`requirements.txt` 漏声明 pytest 插件**：`pytest.ini` 的 `addopts = --timeout=60 -n 4`
  依赖 `pytest-timeout`（`--timeout`）与 `pytest-xdist`（`-n`），但 requirements 只有 pytest 本体。
  GitHub Actions 用 `setup-python` 建干净环境，`pip install -r requirements.txt` 后跑 pytest 会直接报
  `unrecognized arguments`——公开 CI 从根上跑不起来。现补两行为硬依赖，两套 CI 均加「插件能力探针」
  （`pytest --help | grep -- --timeout` / `-n`），缺插件立即红，不再依赖 runner 恰好预装。
- **两套 CI 未接入 lightplugin**：`.github/workflows/ci.yml` 与 `.gitea/workflows/ci.yml`
  原先只检出编译器（light），但 `src/总入口.light` 的 `从 生产挂载 导入 挂载全部插件` 是硬依赖，
  缺它 `test_r111_e2e.light` / `probe_r3_挂载对账.light` / `test_r111插件启停.light` 必红——
  即 CI 此前显示的红有一部分是环境缺依赖的「假红」。现两仓均增加 lightplugin 检出步骤
  （含 `集成/生产挂载.light` 标志物校验）并设 `LIGHTPLUGIN` 环境变量；本地 Gitea CI 的
  venv 兜底安装改为 pytest / xdist / timeout 逐个装。

### 文档 / 工程卫生

- **文档失配修正**：`docs/CI.md` 更新为「light + lightplugin 双硬依赖 + 插件探针」流程，
  变量表补 `LIGHTPLUGIN_REPO`，测试数改为「以 `pytest --collect-only` 为准」不再写死 80；
  `docs/发布门禁E2E.md` 的 33 模块/574 用例、523 examples 等写死数字改为生成式描述；
  `pyproject.toml` 版本号真源注释明确「跳过 `[未发布]` 段取首个 `[vX.Y.Z]`」。
- **`.gitignore` 补规则**：忽略 `_push_github_*.py`（一次性推送脚本）、`G:/`（Windows 路径
  在 POSIX 下的误建残留）；`_m*.py` 与 `.tmp_*/` 此前已忽略。不改磁盘文件、只防误提交。

### 三远端发布

- 本条对应发布 tag `v0.7.0-rc1`；代码基线为合入 T-0393/T-0394 后的 `main`，
  `pyproject.toml` 版本字段 `version = "0.7.0rc1"`（PEP 440 写法）。
- 推送目标：`origin`（内网 Gitea）、`github`、`gitcode`，三处 `main` 与 tag 对齐同一提交。

## [未发布] — 2026-11-18

> **Web Chat 真流式推送**：服务端边跑边推 SSE，浏览器逐字渲染，不再等整轮跑完才出字。

### 新增（Windows 原生拉依赖）

- **`scripts/fetch-deps.ps1`**：`fetch-deps.sh` 的 Windows 原生 PowerShell 版，一键把
  `light` / `lightplugin` / `lightharness` 三仓拉到同一层并冒烟，**不再需要安装 Git Bash**。
  参数一一对应：`-Dir` / `-Mirror` / `-Depth` / `-Branch` / `-NoPull` / `-NoRun` / `-DryRun`；
  环境变量 `LIGHTHARNESS_DEPS_DIR`、`LIGHT_REPO` / `LIGHTPLUGIN_REPO` / `LIGHTHARNESS_REPO`
  同样生效。已存在仓走 `git pull --ff-only`，克隆失败清理半成品目录，退出码
  `0` 成功 / `1` 依赖或冒烟失败 / `2` 用法错误。
- **`README.md`**：环境准备段补 PowerShell 用法与双脚本参数对照表，删掉「Windows 必须用
  Git Bash」的说法。
- **`tests/unit/test_fetch_deps_ps1.py`**：静态契约测试钉住脚本参数、行为约定与 README 文案；
  本机有 `pwsh` / `powershell` 时实跑 `-DryRun` 断言 rc=0、打印三条 clone 命令、不落盘。

### 新增（实时推流链路）

- **上游增量**：`stdlib/HTTP.py` 新增 `HTTPPost流式` —— 逐行读 SSE、遇帧边界即回调，
  非流式 `HTTPPost` 行为零改动；`src/客户端.light` 的 `对话响应` 新增可选 `增量回调`，
  非空时走流式通道（逐帧翻译、只回调新增块），空时保持原「整段收完再翻译」。
- **agent 分发**：`src/代理.light` 新增 `增量回调` 属性，由 `跑一轮` 的选项注入并透传给
  客户端；测试桩/第三方客户端只接受 3 参时自动退回旧签名，语义不变。
- **服务端推流**：`src/web服务器.light` 流式请求走 `造流式响应` —— 后台线程跑完整轮、
  增量回调投帧进 `实时队列`；HTTP 协程侧 `推流实现` 边取边发 chunked。新增 `src/实时流.light`
  （线程安全队列 + SSE 帧构造）。`stdlib/HTTP服务端.light` 支持响应带 `流响应` 键按 chunked
  边发边收口，非流式响应零改动。
- **收尾帧**：流结束时补发统计 / 审批 / 会话 id / `[DONE]`，形状沿用 OpenAI delta，前端无需改解析。

### 修复（流式接线 500 / 断连）

- **chunked 分块长度用十进制 → 一对话就断连**：`stdlib/HTTP服务端.light` 的 `构造分块`
  曾输出十进制 `转字符串(长(字节))` 作 chunk size，而 RFC 7230 要求十六进制。
  帧长 <10 时碰巧一致，一旦 SSE 帧 ≥10 字节（多字节中文/长回复），浏览器按十六进制
  解析十进制长度就错位 → 流中途抛错 → 前端「连接中断：已保留已接收的内容，请重试」。
  改为 `hex(长(字节))[2:]`（去 `0x` 前缀，小写十六进制）。诊断见
  `docs/流式推流500报错诊断与修复-2026-11-18.md`。
- **`调用事件表 is not defined`**：E2 持久化分支引用的两张事件表原先只在 `生成SSE` 内定义，
  补上 `会话对象.查询事件("tool/call"|"tool/result", 保存前序号, 0)`。
- **三处接线必崩**：流式改造漏导入（`实时队列`/`编码SSE帧`/`流块转增量帧`/`线程`/`流发送`）、
  载具缺 `"服务": 己`、`流响应` 回调实参与 `推流实现` 形参不一致（1 参 vs 3 参）——全部补齐。
- 新增 `tests/test_流式推流接线契约.py`（5 项）与 `tests/test_HTTP分块十六进制.py`（2 项）钉死防复发。
  端到端：mock 服务真发 `stream=true` 请求，`Transfer-Encoding: chunked` + 收到 `[DONE]`，未断连。

> **WebUI 六项增强**：工作目录设置、会话导入导出/搜索、工具回放、Markdown 交互、配置收敛。

### 新增（WebUI 体验增强）

- **工作目录设置**（用户反馈缺口）：通用设置页顶部新增「工作目录」卡片，走 `GET/POST /api/cwd`。
  POST 校验目录存在/可读 → `切换工作目录`（令 bash/文件工具与零参 `取根目录()` 跟随）→ 落盘
  `~/.lightharness/settings.json`；新会话携带该 cwd，切换时清空会话缓存避免续用旧 cwd。
- **会话导入/导出**：`GET /api/sessions/:id/export` 导出 JSON 信封 `{格式版本,标题,消息}`；
  `POST /api/sessions/import` 新建会话并逐条追加。侧栏每会话「⇩」导出、顶部「⇧ 导入」按钮。
- **会话搜索过滤**：侧栏顶部搜索框按标题实时过滤（前端过滤，不增加后端负担）。
- **工具调用回放**：Web 对话落盘时把 tool-call / tool-result 事件也存进会话存储（结构化 JSON），
  前端 `renderHistory` 据此还原工具卡片与时间线；这些角色不发回 API（app.js 过滤）。
- **Markdown 交互增强**：零依赖代码高亮（字符串/注释/关键字/数字，占位符法防二次着色）；
  助手消息操作条「复制整条回复」「↻ 重新生成」（重新生成回退到最后一条 user 重发）。
- **配置引导收敛**：模型页「配置大模型」与原顶栏齿轮统一走新设置对话框 `LightSettings.open("models")`，
  旧配置面板仅作 settings.js 未加载时的兜底。

### 判据（新增回归测试）

- `examples/test_工作目录设置.light`（10 断言）：初始来源、无效目录 400、有效切换+持久化、
  GET 回读、settings.json 落盘、空 body 400，全绿。
- `examples/test_会话导入导出.light`（11 断言）：导出信封、导入消息数/标题、导入会话可读回、
  非法导入 400、导出不存在 404，全绿。
- 回归：`test_r108新端点` / `test_设置引导` / `test_引导稍后配置` / 两个持久化测试全绿；
  前端 5 个 JS `node --check` 通过；代码高亮/复制/重生成 Node 渲染验证通过；
  真机 HTTP：cwd 切换+回读、会话导出、会话历史重启保留均通过。

> **Web 使用体验三修**：会话跨重启持久化到用户目录、消息 Markdown 渲染、「稍后配置」真正生效。

### 修复（Web UI / 持久化）

- **问题 1：会话不持久化**。会话历史统一落到用户主目录 `~/.lightharness/sessions/`
  （`HARNESS_HOME` 可覆盖），与服务启动目录解耦，重启/换目录不丢历史。
  新增 `src/会话持久化根.light`（解析根 + `~` 展开 + 旧 `<项目根>/data/sessions`
  无损迁移到新目录，幂等不覆盖不删源）；`examples/运行Web服务器.light` 接线。
  ⚠ 修复入口传参 bug：`会话存储.构造(根)` 内部会自行拼一层 `sessions`，入口曾误传
  `持久化根/sessions` 导致历史落到 `sessions/sessions` 双层而分裂；现改传 `持久化根` 本身。
- **问题 2：消息无 Markdown 渲染 / 输出不简洁**。`webui/messages.js` 零依赖轻量 Markdown：
  标题、列表、引用、表格、代码块（语言标 + 复制）、行内 `代码`/**粗**/*斜*/~~删~~/链接；
  连续文本行合并为一段（段内 `<br>`）减少 DOM 碎片，流式输出更干净；整体先转义再置换，
  链接仅放行 http/https/mailto，`javascript:` 注入被挡。`webui/style.css` 配套样式。
- **问题 3：首次引导「稍后配置」按钮无效**。根因：`设置引导.完成步骤("deepseek-official")`
  对齐上游「无持久化键、完成性从凭据派生」，本仓 Web 端点不落盘任何标记，前端 `load()`
  重读后当前步骤仍是该步，浮层反复弹出。现 Web 服务端落 `引导_deepseekOfficialSkipped`
  跳过标记并由 `引导已完成集` 派生纳入；显式请求（`?显式=`）仍可重新打开供主动配置。

### 判据（新增回归测试）

- `examples/test_会话持久化用户目录.light`：默认根=`~/.lightharness`、`HARNESS_HOME` 覆盖
  （含 `~` 展开）、旧数据无损幂等迁移，全绿。
- `examples/test_会话存储单层目录.light`（新增）：锁定会话落 `根/sessions` 单层、无双层嵌套。
- `examples/test_引导稍后配置.light`（新增）：稍后配置→当前步骤清空→重读不再弹→标记落盘→
  显式重入仍可打开，10 断言全绿。
- `webui/messages.js` Node 渲染验证：标题/段落合并/列表/引用/代码块/表格/粗斜体/代码/安全链接
  全通过，`<script>` 转义、`javascript:` 链接不渲染。
- 回归：`test_设置引导.light`（54 断言）、`test_r108新端点.light`（35 断言）全绿；
  Web 服务重启后 `/api/sessions` 读到全部历史、新建会话落点正确（真机 HTTP 验证）。

> **MCP 真链路打通**：像 deepseek-harness 一样用 MCP —— 修掉跨平台硬阻断，
> stdio + streamable-http 真端到端在 FreeBSD 0.88 实测通过。

### 修复（MCP）

- **跨平台硬阻断：握手方法名 `连接` 撞编译器保留字**（`src/mcp客户端.light`）。
  光明编译器把类方法「段落 连接」映射成 Python `str.join`（`code_generator.py:239`），
  但「`客户端.连接()`」这类**无参**调用因运行时特判（只接管单实参 `连接`，
  `code_generator.py:4712`）原样发射 `.连接()` → 两个传输类握手一律
  `AttributeError: 'MCP客户端' object has no attribute '连接'`。把 `MCP客户端` /
  `MCPHttpClient` 的握手方法统一改名「**握手**」并同步全部调用点与测试桩；
  `连接` 从此只作 stdlib 字符串方法，不再当 MCP 方法名。
- **配置口径对齐 DSH**：`解析MCP配置`（`src/协议深化.light`）新增 `归一MCP条目`，
  除本仓中文键（名/指令/参数/环境/网址/头表/类型）外，等价接受 DSH 标准英文键
  `name/command/args/env/url/headers/transport`；`env`/`headers` 既接受
  `[{名,值}]` 也接受 JSON 对象；`transport: streamable-http` 归一为 `http`。
  于是 `mcp.json` 可直接用 deepseek-harness 的配置格式。
- **跨平台路径**：`examples/test_mcp接线.light` 用 `文件系统.路径连接` 代替硬编码
  `\\`，FreeBSD 上不再拼出 `...lightharness\_tmp_xxx.json` 写不进去。

### 判据（0.88 FreeBSD 15.1 真机，非桩）

- `examples/test_mcp接线.light`：真 stdio 起 `mcp_服务器.py`，发现并调用 2 工具
  （`mcp__demo__echo` / `mcp__demo__add`），PASS。
- `examples/test_mcp_http_real.light`（新增）：真 HTTP 起 `mcp_http服务器.py`，
  握手/发现 3 工具/调用 echo/注册 3 工具，PASS。
- `examples/test_mcp_prod.light`（新增）：无显式路径 → 读 cwd 的 DSH 格式 `mcp.json`
  自动装配，PASS。
- 回归：`test_mcp.light` / `test_mcp_http.light` / `test_R51_mcp资源.light` /
  `test_交付.light` / `test_协议深化.light`（含新增英文键用例）本地全绿。

> **jet hub 接入**：把 DSH 的 jet hub 插件（`dsh-providers-hub` / 旧名 `dsh-codearts-auth`）
> 背后的**本地 OpenAI 兼容网关**当成 lightharness 的模型来源，模型 ID 与 DSH 完全一致。

### 新增

- **`src/提供商枢纽.light`**：地址/密钥发现（`JET_HUB_BASE_URL` / `JET_HUB_API_KEY` /
  `DSH_OPENAI_GATEWAY_*` / `<DSH_HOME>/openai-gateway/api-key`）、`/v1/models` 目录解析、
  按提供商分组、挑选模型（全名/裸名/显示名/默认偏好）、接入配置（`.env` 三行 + 完整端点）、
  真实探测（15s 超时，失败只降级不抛）。
- **CLI 子命令 `HARNESS_CMD=jet-hub`**：打印网关地址/密钥来源（不回显明文）/按提供商分组的模型目录/推荐模型。
- **`HARNESS_PROVIDER=jet-hub`**：CLI 与 Web 启动均可直接用枢纽当模型来源（优先级高于 `.env`；
  Web 侧不可用时只警告并回落）。
- **Web 端点**：`GET /api/settings/providers/jet-hub`（探测，永不含密钥明文）、
  `POST /api/settings/providers/jet-hub/apply`（选模型 → 写 `.env` → 热更新客户端）。
- **设置页 jet-hub 卡片**（`webui/settings.js` / `settings.css`）：模型页顶部显示连接状态、
  密钥来源、按提供商分组的模型下拉与「使用此模型」按钮。
- **chat 框下「每会话模型选择器」**（对齐 DSH）：内置 4 个 + jet-hub 全部模型按「来源 · 提供商」分组，
  选中只影响当前会话；`GET /api/models[?session=]`、`POST /api/sessions/:id/model`，
  存 `<会话根>/session-models.json`，`GET /api/sessions/:id` 回 `模型`；
  每轮按「请求 model > 会话已存 > 全局 .env > 内置默认」解析，同端点/密钥只换 model 构造客户端。
- **文档**：`docs/jet-hub接入.md`（含 Windows / FreeBSD 0.88 联调记录与 DSH 差异登记）。

### 修复

- **网关错误帧被吞成「空完成」**：`客户端.翻译流` 现在识别 jet-hub 网关的
  `data: {"choices":[],"error":{"message","type","code","status"}}` 帧并抛出可读的
  「上游错误: …」，不再退化成 `EMPTY_RESPONSE`（实测 opencode 账号 401 场景）。

### 判据

- `examples/test_提供商枢纽.light`（离线自测：地址/密钥形状/目录解析/挑选/分组/接入配置/缺省主目录，PASS）。
- `examples/test_客户端_网关错误.light`（正常帧出块 / 对象与字符串两种 error 帧都抛可读错误，PASS）。
- `examples/test_会话模型选择.light`（模型目录/会话模型读写/首轮落盘/清空跟随全局，PASS）。
- 联调：Windows 本机 → 104 个模型 / 12 个提供商；FreeBSD 0.88 → 71 个模型 / 7 个提供商；
  两边 `HARNESS_PROVIDER=jet-hub` 单轮回复正常；Web 应用 `codearts/GLM-5.2` 后 `/api/config` 热更新正确。
- 会话级模型选择：Playwright 实拍（Chromium）——跟随全局 ◇ / 显式 ◈ / 真实回复 / 切回跟随 / 新建会话回默认，全通过。
- 全量门禁 `pytest tests/test_回归.py`：**633 passed / 1 skipped / 1 既有红**
  （`test_agentE5工具.light`，在干净 HEAD 上同样红，与本次改动无关）。

## [v0.7.0-rc1] — 2026-11-17

> **R221 收口（0.2.2-rc.3 对齐）**：上游锚点 `dsh-v0.2.2-rc.1`（`66491b05e3`）→ **`dsh-v0.2.2-rc.3`（`38a6a5c965`，2026-11-13）**。
> 版本自 `v0.6.0-rc1` 走 minor 位升 **`v0.7.0-rc1`**（上游 rc.2 / rc.3 特性移植 + 插件面板缺陷修复）。

### 新增

- **HarnessError 基类**（B-f2 T-0367）：稳定机器码 `code` 与人类消息分离、`cause` 链、`name` 取子类名；rc.2 起 20+ 包新错误类统一继承（`src/错误增强.light`）。
- **forge 变更请求三条**（B-f1 T-0366）：#9 快照概览 / #10 diff 定 head / #11 评审读取码（`src/变更请求.light`）。
- **插件更新方式**（B-f3 T-0368）：#12 registry/git 双通道 + 安装结果核对（`src/插件注册表.light`）。
- **搜索按计费三态选凭据**（B-f3 T-0368）：#18 credential 来源 + 延迟失败语义（`src/网页搜索.light`）。
- **会话批量追加 + 运行时上下文提醒**（B-f4 T-0369）：#14 批量追加去重、#13 提醒完整模型（`src/会话.light` / `src/会话日志深化.light`）。
- **子代理中断默认关**（B-f4 T-0369）：#15 中断两层次语义（`src/子代理预设选择.light` / `src/代理团队.light`）。

### 修复

- **插件面板异常**（T-0385）：`造卡片` 透传 `工具表`、MCP 桥接补只读原因；修复启动后全部插件显示「异常 / 不包含任何组件」（`src/插件面板.light` / `src/web服务器.light`）。

### 变更

- **llm-deepseek 凭据与模型增补**（B7 T-0364）：新增 `credential.ts` + 模型/凭据增补，补 R220 漏项（`src/模型目录.light` / `src/模型列表缓存.light`）。
- **工作树清理判定**（B-f2 T-0367）：retainOnArchive / 未归档引用 / 只读（`src/工作区变更.light`）。
- **终端 CLEANUP_FAILED + 17 附件码**（B-f2 T-0367）：错误码归类（`src/终端.light` / `src/附件准入.light`）。
- **宿主面登记**（C T-0365）：§11 append，登记 126 → 148。

### 判据

- `examples/test_R221_B7模型增补.light`（119 断言）
- `examples/test_R221_Bf1变更请求快照.light`（76 断言）
- `examples/test_R221_Bf2错误与清理.light`（69 断言）
- `examples/test_R221_Bf3更新与计费.light`（67 断言）
- `examples/test_R221_Bf4会话与子代理.light`（117 断言）
- `examples/test_r221插件面板e2e.light`（10 断言）

### 已知限制（M 收口记录）

- **全量回归门禁（判据 2）**：本机 Windows 主控复跑 `python -m pytest tests/test_回归.py -q`（`pytest.ini` 默认 `-n 4`）：
  **628 passed / 1 skipped / 1 failed**，唯一真红是 `test_agentE5钩子.light` —— 已在基线 `reports/本机lh基线_latest.json`
  （2103 total / 6 failed）里登记，属既有红。另一次 `test_联调CLI.light` 记红是 xdist `gw0` worker 被打崩（`node down`），
  隔离复跑 1 passed，不是真实回归。**新增红 = 0**。
- **门禁环境前提**：复跑必须带 `LIGHTPLUGIN=<仓根>/../lightplugin`（第 4 仓）。worktree 里没有同级 `lightplugin` 时，
  `src/总入口.light` 的 `从 生产挂载 导入` 会连片报「No module named '生产挂载'」，一次造假红 **32 条**（并行与串行口径一致，
  串行 35:50 复现）；那是环境缺仓，不是产物坏。历史坑见 `docs/多平台差异清单.md` 与 `scripts/fetch-deps.sh`。
- **三远端推送（判据 5）**：origin（gitcode）/ myrepo（Gitea）/ github 三处 `main` 已对齐同一 head（见 `summary.md`）。

## [v0.6.0-rc1] — 2026-11-16

> **R220 收口（0.2.2-rc.1 对齐）**：上游锚点 `dsh-v0.2.1-rc.3`（`1f81c047fc`）→ **`dsh-v0.2.2-rc.1`（`66491b05e3`，2026-11-04）**。
> 七路并行（B1 主控先落地 + B2–B7 hive 卡 T-0254~T-0258）+ C/D/E 路登记与门禁。版本自 `v0.5.0-rc1` 走 minor 位升 **`v0.6.0-rc1`**（上游 0.2.2 特性移植）。

### 新增

- **B1（主控）apply_patch 全链路**：`src/应用补丁.light`（391 行）+ `examples/test_应用补丁.light`（61 断言）。Add/Delete/Update(+Move to)、`@@` 锚点、`+/-/空格` 行、`*** End of File`、三种 heredoc 包装、CRLF 归一、四遍规范化定位、锚点推进、末尾空行重试、纯插入/纯删除/EOF 语义、稳定排序逆序回放、失败形状（阶段/块行号/搜索起点）。反跑 A/B 双红后复绿。
- **B2（T-0254）消息引用**：`src/消息引用.light`（对标 `session/message-quotes`）——引文解码（行尾归一、`≤3 空格 + >` 前缀只剥一层）、引文区间（连续显式引用行并段、原文偏移）、引文规则匹配（`引用` 节点 + `\n\n` 降级显示空格）、投影标记、引用准入/插入时序、八语文案表。判据 `examples/test_消息引用.light`。
- **B3（T-0255）LiveShare 协议**：`src/共享协议.light`（对标 `experimental/liveshare-protocol`）——隧道协议 / viewer 状态机 / 承载语义纯逻辑层。判据 `examples/test_共享协议.light`。
- **B4（T-0256）变更请求**：`src/变更请求.light`（对标 `experimental/forge` + `forge-session`）——CR 注册表 / key / 轮询调度 / CR↔Session 绑定投影。判据 `examples/test_变更请求.light`。
- **B5（T-0257）推荐决策与行动卡**：`src/推荐决策.light`（对标 `plugin-recommendations` + `creation-recommendations` + `action-cards` + `plugin-detail` + `official-bundles`）——推荐决策 + 用户激活态 + 卡片状态机。判据 `examples/test_推荐决策.light`。
- **B6（T-0258）apply_patch 呈现形状**：`src/补丁呈现.light`（对标 `tool-fs` 的 `apply-patch-output` + `apply-patch-presentation`）——调用前预览（不读盘投影 diff 卡）、结果后呈现（opaque meta 收窄已知差异）、终止文案（成功摘要 + 逐操作状态 + diff 摘要）。判据 `examples/test_补丁呈现.light`。
- **B7（T-0258 原计划）llm-deepseek 增补：未落地**。T-0258 分支实际只交了 B6（`git show --stat 072c841` 仅 `src/补丁呈现.light` + 其判据），B7 的 `llm-deepseek` 对增补（`0.2.1-rc.3..0.2.2-rc.3` 12 文件 / +280−32）转为 R221-B7 卡补做，不并入 #349/#350 记账。

### 宿主面登记

- **R220-C 补登 §10**（`docs/宿主面登记清单.md`）：client 渲染层/统一右键菜单/桌面外壳/快照基线、LiveShare 宿主侧（relay+授权+UI）、CUA（macOS 原生）、Forge GitHub（gh CLI）、PTC 运行时内核、tool-executor-ptc、session-controller、plugin-manager 受保护清单、OAR 子代理桥、personalized-recommendations 壳、file-drag、tool-testkit、5 个实验性 client-ui 壳 —— 登记 113 → 126 条。ui-deepseek-model-label-1017 上游删除（stale 壳），删除即正确。

### 验证

- R220 五张卡判据全绿（`test_消息引用` / `test_共享协议` / `test_变更请求` / `test_推荐决策` / `test_补丁呈现` 均 `--- 测试 … 通过 ---` rc=0）；B1 `test_应用补丁` 复核绿。
- 反跑判据：各卡值反 + 抛反各 1 处必须红，还原后 sha256 校验一致并复绿（卡内留痕）。

---

## [未发布]

### 2026-10-30 · T-0180 合流 + 编译器路径探测

- **合流 GitCode `23f7cfa`**（T-0180 工作目录集中化：cwd 收拢为会话状态 + originCwd 派生 + 运行时断言）。
  与本地 `e097a99`（stdlib 同步：`原子写入` / `皆空` 自包含 / 删重复定义）改动的文件集合不重叠
  （`src/*.light` vs `stdlib/*`），`--no-ff` 合并零冲突。
- **`运行.py` / `scripts/互举反跑.py`：`LIGHT_MERGE` 默认值改为探测链。**
  原默认值是写死的 `G:\dswork\duan-light-merge\light-merge`，只有原作者那台 Windows 恰好命中；
  换机器（Linux / CI / 别人的 Mac）只要不显式设环境变量，就一律「找不到光明编译器」退出 ——
  表现是整套 `.light` 用例集体飘红，**看着像代码坏了，其实只是路径不属于这台机器**
  （本次合流后 `tests/test_T0180_工作目录集中化.py` 5 条全红就是这么来的）。
  现在按顺序探测 `$LIGHT_MERGE` → `../light` → `../light-merge` → `../duan-light-merge/light-merge`
  → `../../light` → 原 Windows 路径（兜底），显式环境变量仍最优先。
- **`tests/conftest.py`（新增）：收集前统一探测编译器路径。**
  13 个词法/回归测试文件各自写了 `LIGHT_MERGE = os.environ.get(..., r"G:\dswork\...")`
  + `sys.path.insert(0, <LM>/src)`，缺环境变量时在**收集期**就
  `ModuleNotFoundError: No module named 'lexer'`，21 个测试模块集体 ERROR。
  这 13 个文件写法本身没错（只是默认值不该写死），所以不改它们：conftest 在收集前
  把探测结果写回 `os.environ`，它们原样读到正确值。探测口径与 `运行.py` 一致。
- **`stdlib/列表工具.light` 同步（`builtins.求和` 的转发目标）。**
  `builtins.求和(数据)` 转发时传 **4 个位置参数**（数据 / 长整上限 / 启用补偿 / 整数进补偿），
  而本仓那份是 **3 参旧版**，于是 `求和() takes from 1 to 3 positional arguments but 4 were given`。
  只要 example 里出现 `求和([...])` 就炸 —— `test_R72_C_推导式`、`test_R20_词法边界综合`
  两条**由绿转红**（用 `git worktree` 在 `be7da46` 上对照确认，不是环境问题）。
  修法不是手改这份拷贝：把 `列表工具.light` 加进 light 侧 `sync_builtins.py` 的
  `LH_LIGHT_SYNC`（原先只登记 `内置核心判型.light`），由脚本机械同步；自检也改成
  **按文件各自的「必须含」判据**（原来一份判型判据套所有同步文件，加文件必误报）。
  教训：`builtins` 的**转发目标**签名必须与真源刚性咬合，这类关系要机械化，不能靠人记。

### 环境说明（不是代码问题）

- **缺 `lightplugin` 仓会让几十个 example 集体红**：`src/总入口.light` 的
  `从 生产挂载 导入 挂载全部插件` 报 `No module named '生产挂载'`，而 `运行.py` 对缺
  `LIGHTPLUGIN` 是**静默容忍**的（路径表返回空），不会告诉你缺的是哪个仓。
  已在本仓 README 的「环境准备」写明目录布局与该症状。
- 补齐依赖后仍红的 6 条属**平台能力差异**（`沙箱统一` 缺 landlock/bwrap、
  `事件循环` 的同 fd 读写派发顺序依赖 selector 实现），在基线 `be7da46` 上同样红。
- **装了 safe-delete 钩子的环境里，`test_启动配置.py` 会整片假红**（本次实测 12 条）。
  `run_in_repo` 在仓根写 `_unit_tmp_*.light` 并在 `finally` 里 `os.remove` 它；当运行环境
  装了「批量删除确认」守卫（`sitecustomize.py` 里 `SAFE_DELETE_BULK_CONFIRM_REQUIRED`，
  阈值 50 次/轮）时，一轮全量累计到 90 次删除就抛 `SystemExit(1)`，
  表现为 `SystemExit: 1` 且**单跑该文件必过、混跑必红**——因为计数按进程/turn 重置。
  判定方法：看 `Captured stderr` 里有没有 `[safe-delete][...]`。
  这是**执行环境的守卫**，不是本仓缺陷；无守卫的 CI runner 上不会出现。

---

> **R110 收口（2026-10-03，维持 `v0.4.0-rc2`）**：A/C/D 文档交付、B 核实 0 移植、E Windows 本机双全量 0 新增红。零可执行代码改动 → 不 bump 版本号、不新建 tag。lightharness 三远端已推；light-merge 无 R110 改动未推。

### 新增

- 对齐 deepseek-harness 上游 `dsh-v0.2.0-rc.2`（`639ed01539`）相对 rc.1 的增量（**187 commits / 1022 真增量文件 / +33253 / -6141**，三点基准 `rc.1...rc.2`，merge-base `4878cdabd8`）。
- B 路经核实为 **0 移植**（lightharness 无对应纯逻辑层承载 A 清单 §4 的 4 组候选：schedule framing / user-questions 状态机 / tool-ask-user timed / shell 提示词文案）；`对标清单.json` 末位仍 #313，无 R110 新增。

### 修复

- 宿主面增量 15 条 append 进 `docs/宿主面登记清单.md` §7（44→59）：Windows ACL 修复链 / web-desktop UI / whale perf / Cordis inspect / desktop installer / llm pi-ai 升级 / CI 等。
- fork FreeBSD 脚本对账：上游 rc.2 无 freebsd/ 目录，fork 侧 `e5b5ccbfcb..8bf6c9250f` 零改动 → 零同步（`R110_D路_FreeBSD脚本对账.md`）。

### 验证

- LH 本机 Windows 全量 **2074 用例 / 0 failed / 0 new_red**（`reports/R110_lh_windows_latest.json`）。
- LM 本机 Windows 全量 **8489 用例 / 0 new_red**（1 为已知 flaky `test_进程类` 单跑复绿；R55 时代 5 红全清）。
- 锚点修正：分发书 `e5b5ccbfcb..rc.2` 两点口径有误（`e5b5ccbfcb` 是 fork 合流提交，会冒 freebsd 假删除）；真基准三点 `rc.1...rc.2`（merge-base `4878cdabd8`）。
- 遗留：0.86 Linux / 0.82 FreeBSD 基线 JSON 未生成（B=0 代码改动 ⇒ 逻辑上无 R110 新红风险，待补）。

---

## [v0.5.0-rc1] — 2026-10-28

> **0.2.1-rc.3 对齐收口（M 路 T-0179 合流）**：上游 `dsh-v0.2.0-rc.2 → dsh-v0.2.1-rc.3` 增量甄别（A 路）+ 纯逻辑移植（B1-B4 路）+ 宿主面登记（C 路）+ FreeBSD fork 同步（D 路）+ 三平台门禁回归（E 路）+ 新红取证处置（F 路），七路并行、M 路统一收口。版本自 `v0.4.0-rc2` 走 minor 位升 **`v0.5.0-rc1`**（B 路为上游 minor 特性移植，非 patch）。交付报告见 `docs/功能对标/0.2.1-rc.3对齐_交付报告.md`。

### 新增

- **A 路（T-0170）上游增量甄别**：`rc.2...rc.3` 实为「架构收敛 + 平台面扩张」——1487 条非 merge commit 中 feat 仅 146 条；真实代码增量 1047 个 src 文件（+50788/−15773）；纯逻辑可移植面收敛为 **14 项 / 47 文件**；宿主面（登记不移植）约 640 个 src 文件。产出 `docs/功能对标/0.2.1-rc.3增量清单.md`。
- **B1 路（T-0173）llm 簇纯逻辑复刻**：模型列表解码（`src/模型目录.light` +200 行，7 判据）、模型列表缓存（`src/模型列表缓存.light` 新建 142 行：分作用域/单飞/后台刷新/失败保留，6 判据）、令牌计量折叠（`src/令牌计量.light` +200 行：plan/commit 两段式 + O(1) 折叠 + 语境拆解投影，3 组判据）。
- **B2 路（T-0174）会话与存储面**：`src/智能体指令.light` agent-instructions 0.2.1 增量（442→589 行：双用户全局根与候选组去重、dshHome 不可覆盖、项目路径作用域转义等 6 点，19 组判据）。
- **B3 路（T-0175）subagent/workspace 簇**：`src/子代理预设选择.light`（175 行，12 例）、`src/子代理活化.light`（126 行，5 例）、`src/工作区成员.light`（66 行，5 例），端到端判据 `examples/test_R175_B3复刻.light`（34 断言）；B3 簇其余增量定性为 invariant.ts 批量退场 / locale i18n / 注释级，不移植。
- **B4 路（T-0176）typert/credentials/ptc-runtime/jobs 等 12 簇纯逻辑复刻**（对标清单 #334-#345）。
- **C 路（T-0171）宿主面登记扩容**：0.2.1 增量 append 进 `docs/宿主面登记清单.md`。
- **D 路（T-0172）FreeBSD fork 脚本同步**：`lightharness/freebsd/` ↔ fork 16 文件逐一对账（`freebsd/对账记录_rc3.md`），fork 侧 3 文件变动均判定 fork 专属 → 结论零同步（需重编 setuid 0）。

### 修复

- `stdlib/builtins.py`：`列表工具.求和` 调用实参由 1 退化为 4 的同步遗漏补回（E 路，消 `test_R20_词法边界综合` / `test_R72_C_推导式` 两红）。
- `src/钩子.light` 消息钩子判定：空字符串缘由被 `是空(缘由)` 误判为「无拒绝」而放行，改独立 `已拒绝` 标志位（F 路，消 `test_R48_hooks三事件`）。
- `src/字符串替换编辑器.light`：`执行编辑命令` 的 `path=""` 被误判缺参、`必填参数` 的空串 `值` 被误判必填缺失，两处改键存在性 / None 判断（F 路，空文件 `allowEmpty=真` 语义恢复）。
- `tests/test_R21_词法确定性_超集.py`：`者种类` 误报白名单（旧基线 d2857dd5 把形参 `接收者种类` 截头登记，非 lexer 丢名；F 路复核确认为有意豁免）。

### 验证

- **Windows LH 全量**：初刷 2103 用例 / 6 failed（`reports/本机lh基线_latest.json`，R177 首刷）；E 路修复 2 处后复跑绝对红 6 → 3（真红 3 + Windows 环境飘红 5，隔离复跑绿，`R177_E路_三平台门禁回归报告.md`）；F 路修复后 run2 **2085 passed / 1 failed**（唯一余红 `agentE5钩子` 为越界红：根因在 light-merge 编译器 R128 起 `段落 调用()` → `__call__` 映射，非本仓 B 线引入，开卡跟踪）。
- **FreeBSD 0.88 LH 全量** 2103 用例：修复前 6 failed（`R177_LH_0.88基线_20261027-212754.json`，Windows 侧同源）；E 路修复后真红 3，均已修。
- **Windows LM 全量** 9433 用例 / 23 红（`reports/本机lm基线_latest.json`，passed 9276）：21 条新增红经取证与 B 线无因果（lightmem 仓），移交 LM 专项卡。
- **新增 flaky 登记**（`tests/flaky_registry.txt` F-03~F-09）：5 条 Windows xdist 偶发（隔离复跑恒绿）+ 2 条 PTY 环境红（无 console session 下 `CreatePseudoConsole` 稳定 E_INVALIDARG）。
- **Linux 0.86 腿**：机器不可达，本轮阻塞未跑（遗留，见交付报告）。

---

## [r95-dev] — 2026-09-25

R95 收口：**根因战场闭环**（LH `61e004a`，分支 `release/r95`，tag `r95-dev`）。

### 新增

- 发布分支 `release/r95` 与 tag `r95-dev`。
- Job Object 与创建时间闸门：为进程树治理提供可复用的根治判据。

### 修复

- 进程树根因类问题闭环：从"现象修补"推进到"根因可验证"，同类问题不再反复复发。

### 验证

- Job Object 闸门 + 创建时间闸门双证据链，为进程树的根治结论提供端到端验证。
- 远端 FreeBSD 门禁机三平台回归通过。

---

## [r94-dev] — 2026-09-25

R94 收口：**开发冻结收口**（LH `eae81f1`，分支 `release/r94`，tag `r94-dev`）。

### 新增

- 发布分支 `release/r94` 与 tag `r94-dev`，把本轮开发面冻结在一个可回溯的提交上。

### 修复

- 本轮开发面冻结，此后不再接受散乱改动，变更一律走新的发布分支。

### 验证

- 冻结面对应的回归门禁通过，作为 R95 根因战场的基线。

---

## [r87] — 2026-09-23

R87 收口：**上游 0.1.7 纯逻辑面移植**（HEAD `7cc0fa8`）。

### 新增

- 对齐 deepseek-harness 上游 0.1.7 的纯逻辑增量，完成对应区域的移植与落位。
- 移植过程产生的语言侧需求登记进 `docs/功能对标/语言缺陷账.md`。

### 修复

- 移植暴露的 flaky 用例完成根治处置（见 `_taskE_R87_flaky根治报告.md`）。
- 门禁补位：修正 light-merge 侧与本仓之间的回归门缺口（见 `_taskD_R87_LM门禁补位报告.md`）。

### 验证

- 三平台 LH 全量回归：**1400 用例 0 失败**。
- 环境固化项入档（见 `_taskF_R87_环境固化报告.md`），确保不同机器跑出同一结果。
