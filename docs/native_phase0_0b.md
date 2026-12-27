# Phase 0 · 0b 报告：入口传递闭包差集、根因归类、能力缺口与复议判定

生成日期：2026-12-27（T-1332 对齐当前主线；历史基线 2026-12-20）
任务：T-0925
依赖：0a 真编译三桶（`docs/native_phase0_0a.md` JSON 附录）；脚本 `scripts/ci/native_closure_diff.py`。

## 1. 入口闭包口径与结果

- 入口 A：`src/总入口.light`（CLI 主入口）
- 入口 B：`examples/运行Web服务器.light`（web 服务器入口）
- 解析规则：`导入 X` / `从 X 导入 …`；项目内模块 `src` 优先于 `stdlib`；Python 生态名（大小写敏感，`JSON`/`HTTP`/`Base64` 属光明模块）若在 `light-merge/stdlib` 有同名 `.light` 门面则按外部门面节点计入，否则记为未解析的 Python 依赖（能力缺口）。

| 入口 | 闭包模块数 | src 模块 | stdlib 模块 | 复用外部门面 |
|---|---:|---:|---:|---:|
| `总入口` | 130 | 95 | 27 | 8 |
| `运行Web服务器` | 168 | 125 | 33 | 10 |
| **两入口并集（去重）** | **168** | — | — | **10** |

- 闭包内项目模块共 158 个；复用的外部门面：os、re、selectors、socket、subprocess、sys、threading、time、uuid工具、字符串工具。

## 2. 闭包模块三分类

**闭包模块总数 = 168；必须纯光明化 = 16；需降级桩替入闭包 = 7；已原生可编 = 145。**

### 2.1 必须纯光明化的最小模块集（16 个）

| 模块 | 路径 | 处置批次建议 | 直接 Python 导入 | 已有同名门面 | 缺门面 |
|---|---|---|---|---|---|
| `agent` | `src/agent.light` | 批A | time | time | — |
| `mcp客户端` | `src/mcp客户端.light` | 批A | subprocess、threading、time | subprocess、threading、time | — |
| `web服务器` | `src/web服务器.light` | 批A | time、os | time、os | — |
| `会话存储` | `src/会话存储.light` | 批A | time、os | time、os | — |
| `压缩E5` | `src/压缩E5.light` | 批A | os | os | — |
| `审批` | `src/审批.light` | 批A | time | time | — |
| `工具` | `src/工具.light` | 批A | re | re | — |
| `工具_bash` | `src/工具_bash.light` | 批A | re、sys | re、sys | — |
| `工具_路径安全` | `src/工具_路径安全.light` | 批A | threading | threading | — |
| `总入口` | `src/总入口.light` | 批A | re、sys、subprocess | re、sys、subprocess | — |
| `插件安装` | `src/插件安装.light` | 批A | re | re | — |
| `HTTP服务端` | `stdlib/HTTP服务端.light` | 批B | socket、sys、time | socket、sys、time | — |
| `字符串处理` | `stdlib/字符串处理.light` | 批A | re | re | — |
| `字符串工具轻量` | `stdlib/字符串工具轻量.light` | 批A | re | re | — |
| `日期时间` | `stdlib/日期时间.light` | 批A | time | time | — |
| `选择器` | `stdlib/选择器.light` | 批B | selectors、errno、time | selectors、errno、time | — |

### 2.2 需降级桩替入闭包的排除模块集（7 个，批0 / D3 预设）

| 模块 | 路径 | 批次 | 直接 Python 导入 | 家族 |
|---|---|---|---|---|
| `沙箱_bwrap` | `src/沙箱_bwrap.light` | 批0 | os、shutil、tempfile | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） |
| `沙箱_freebsd` | `src/沙箱_freebsd.light` | 批0 | os | os / sys / time |
| `沙箱_seatbelt` | `src/沙箱_seatbelt.light` | 批0 | sys | os / sys / time |
| `沙箱_windows` | `src/沙箱_windows.light` | 批0 | sys | os / sys / time |
| `沙箱探测` | `src/沙箱探测.light` | 批0 | sys、shutil、time、resource | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） |
| `沙箱统一` | `src/沙箱统一.light` | 批0 | sys | os / sys / time |
| `进程树` | `stdlib/进程树.light` | 批0 | sys、os、subprocess、threading、signal、time、tempfile、locale、codecs | os / sys / time、subprocess / threading、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） |

降级处置口径（D3 预设）：批0 模块以接口同形的纯光明桩替入闭包（如沙箱隔离统一禁用/降级实现，安全默认写死）；批D 模块按降级处置并只做边界验证。

### 2.3 已原生可编（145 个）

os、re、selectors、socket、subprocess、sys、threading、time、uuid工具、字符串工具、_动态加载、acp内容、bash渲染、cli外壳、mcp接线、web_请求辅助、上下文、主目录路径、交付呈现、代理、代理团队、令牌估算、令牌计量、任务控制、会话、会话持久化根、会话格式、会话细节、会话队列、侦察预算、凭据、凭据链、协议深化、压缩、压缩命令、压缩摘要器、压缩策略、压缩配套、原生入口、双端队列、启动配置、团队工具、子进程、字符串增强、字符串替换编辑器、定时、实时流、客户端、宿主IO、宿主默认后端、工作区路径、工作目录、工具_作业、工具_写文件、工具_搜索文件、工具_编辑文件、工具_网页、工具_读文件、工具执行、工具面装配、应用补丁、待办、快捷键、技能清单、技能目录、抓取策略、持久化、提供商枢纽、提示_MCP段、提示_协作段、提示_技能段、提示_权限段、提示_环境段、提示_纪律段、插件启停、插件执行、插件管理、插件面板、搜索提供商、文件系统工具、时间上下文、智能体指令、权限、核心工具、模型信息、模型目录、步数上限、沙箱升级、沙箱策略、流、消息、溢出、生产挂载、目标工具、目标折叠、目标续跑、目标轮驱动、系统提示、网络钩子GitHub、自动续跑、计划工具、计划模式、认证、设置引导、设置插件页、设置模型页、设置生效、设置页、设置页深化、设置预设页、遥测、重复提醒、钩子协议、预设、预设切换、预设挂载过滤、预设深化、预设组合、HTTP、JSON、JSON核心、SSE、errno、临时文件、信号、内置核心列表、内置核心判型、内置核心字典、内置核心字符串、内置核心系统、内置核心转换、哈希、外部命令、操作系统、数学、文件流、文件系统、时间管理、正则表达式、环境、系统接口、线程、编码解码、路径运算、随机

## 3. 其它错误桶根因归类（0a 统计）

- 0a 其它错误总数：**0**；根因分布：{"语句层": 0, "类型层": 0, "同名段冲突": 0, "搜索路径": 0, "其它": 0}。
- **语句层 / 类型层类失败 = 0 处**（阈值 30）。

## 4. 能力缺口清单

### 4.1 缺失门面模块（9 个）

codecs、ctypes、importlib、locale、resource、shutil、signal、struct、tempfile

### 4.2 0a 暴露的缺失 builtin/runtime 符号（0 个）

无

## 5. 量化复议判定与关键路径重估结论

- 量化复议判定：**未触发复议**（必须纯光明化 16 / 阈值 70；语句类型 0 / 阈值 30）。
- 结论：未触发复议：按原计划进批 0 / Gate 0，并在重新估算点复核批 A/B 量级
- 批次分布：{"批A": 27, "批D": 4, "批B": 5, "批0": 7, "批C": 2}
- 建议会话数：{"批0": 1, "批A": 4, "批B": 3, "批C": 1, "批D": 1, "合计": 10}
- 关键路径重估结论：批A 实际 27 文件（原估约25），按 8 路并行上限需 4 个批A会话；批B 5 模块仍是最难关键路径（原估 3 会话），批C 2、批D 4、批0 7。

## 6. 机器可读 JSON 附录

```json
{
  "version": 1,
  "generated_at": "2026-12-27T19:44:27",
  "entries": {
    "总入口": {
      "path": "总入口",
      "counts": {
        "total": 130,
        "in_project": 122,
        "src": 95,
        "stdlib": 27,
        "facade": 8
      },
      "external_python": [
        "codecs",
        "locale",
        "resource",
        "shutil",
        "signal",
        "tempfile"
      ],
      "unresolved": []
    },
    "运行Web服务器": {
      "path": "examples/运行Web服务器.light",
      "counts": {
        "total": 168,
        "in_project": 158,
        "src": 125,
        "stdlib": 33,
        "facade": 10
      },
      "external_python": [
        "codecs",
        "locale",
        "resource",
        "shutil",
        "signal",
        "tempfile"
      ],
      "unresolved": []
    }
  },
  "closure": {
    "total_modules": 168,
    "in_project_count": 158,
    "external_facade_count": 10,
    "must_pure_light_count": 16,
    "downgrade_stub_count": 7,
    "native_ok_count": 145,
    "must_pure_light": [
      {
        "name": "agent",
        "path": "src/agent.light",
        "batch": "批A",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "time"
        ],
        "facade_available": [
          "time"
        ],
        "facade_missing": []
      },
      {
        "name": "mcp客户端",
        "path": "src/mcp客户端.light",
        "batch": "批A",
        "families": [
          "subprocess / threading",
          "os / sys / time"
        ],
        "python_imports": [
          "subprocess",
          "threading",
          "time"
        ],
        "facade_available": [
          "subprocess",
          "threading",
          "time"
        ],
        "facade_missing": []
      },
      {
        "name": "web服务器",
        "path": "src/web服务器.light",
        "batch": "批A",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "time",
          "os"
        ],
        "facade_available": [
          "time",
          "os"
        ],
        "facade_missing": []
      },
      {
        "name": "会话存储",
        "path": "src/会话存储.light",
        "batch": "批A",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "time",
          "os"
        ],
        "facade_available": [
          "time",
          "os"
        ],
        "facade_missing": []
      },
      {
        "name": "压缩E5",
        "path": "src/压缩E5.light",
        "batch": "批A",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "os"
        ],
        "facade_available": [
          "os"
        ],
        "facade_missing": []
      },
      {
        "name": "审批",
        "path": "src/审批.light",
        "batch": "批A",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "time"
        ],
        "facade_available": [
          "time"
        ],
        "facade_missing": []
      },
      {
        "name": "工具",
        "path": "src/工具.light",
        "batch": "批A",
        "families": [
          "re 正则"
        ],
        "python_imports": [
          "re"
        ],
        "facade_available": [
          "re"
        ],
        "facade_missing": []
      },
      {
        "name": "工具_bash",
        "path": "src/工具_bash.light",
        "batch": "批A",
        "families": [
          "re 正则",
          "os / sys / time"
        ],
        "python_imports": [
          "re",
          "sys"
        ],
        "facade_available": [
          "re",
          "sys"
        ],
        "facade_missing": []
      },
      {
        "name": "工具_路径安全",
        "path": "src/工具_路径安全.light",
        "batch": "批A",
        "families": [
          "subprocess / threading"
        ],
        "python_imports": [
          "threading"
        ],
        "facade_available": [
          "threading"
        ],
        "facade_missing": []
      },
      {
        "name": "总入口",
        "path": "src/总入口.light",
        "batch": "批A",
        "families": [
          "re 正则",
          "os / sys / time",
          "subprocess / threading"
        ],
        "python_imports": [
          "re",
          "sys",
          "subprocess"
        ],
        "facade_available": [
          "re",
          "sys",
          "subprocess"
        ],
        "facade_missing": []
      },
      {
        "name": "插件安装",
        "path": "src/插件安装.light",
        "batch": "批A",
        "families": [
          "re 正则"
        ],
        "python_imports": [
          "re"
        ],
        "facade_available": [
          "re"
        ],
        "facade_missing": []
      },
      {
        "name": "HTTP服务端",
        "path": "stdlib/HTTP服务端.light",
        "batch": "批B",
        "families": [
          "socket / selectors / ssl",
          "os / sys / time"
        ],
        "python_imports": [
          "socket",
          "sys",
          "time"
        ],
        "facade_available": [
          "socket",
          "sys",
          "time"
        ],
        "facade_missing": []
      },
      {
        "name": "字符串处理",
        "path": "stdlib/字符串处理.light",
        "batch": "批A",
        "families": [
          "re 正则"
        ],
        "python_imports": [
          "re"
        ],
        "facade_available": [
          "re"
        ],
        "facade_missing": []
      },
      {
        "name": "字符串工具轻量",
        "path": "stdlib/字符串工具轻量.light",
        "batch": "批A",
        "families": [
          "re 正则"
        ],
        "python_imports": [
          "re"
        ],
        "facade_available": [
          "re"
        ],
        "facade_missing": []
      },
      {
        "name": "日期时间",
        "path": "stdlib/日期时间.light",
        "batch": "批A",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "time"
        ],
        "facade_available": [
          "time"
        ],
        "facade_missing": []
      },
      {
        "name": "选择器",
        "path": "stdlib/选择器.light",
        "batch": "批B",
        "families": [
          "socket / selectors / ssl",
          "杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）",
          "os / sys / time"
        ],
        "python_imports": [
          "selectors",
          "errno",
          "time"
        ],
        "facade_available": [
          "selectors",
          "errno",
          "time"
        ],
        "facade_missing": []
      }
    ],
    "downgrade_stubs": [
      {
        "name": "沙箱_bwrap",
        "path": "src/沙箱_bwrap.light",
        "batch": "批0",
        "families": [
          "os / sys / time",
          "杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）"
        ],
        "python_imports": [
          "os",
          "shutil",
          "tempfile"
        ]
      },
      {
        "name": "沙箱_freebsd",
        "path": "src/沙箱_freebsd.light",
        "batch": "批0",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "os"
        ]
      },
      {
        "name": "沙箱_seatbelt",
        "path": "src/沙箱_seatbelt.light",
        "batch": "批0",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "sys"
        ]
      },
      {
        "name": "沙箱_windows",
        "path": "src/沙箱_windows.light",
        "batch": "批0",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "sys"
        ]
      },
      {
        "name": "沙箱探测",
        "path": "src/沙箱探测.light",
        "batch": "批0",
        "families": [
          "os / sys / time",
          "杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）"
        ],
        "python_imports": [
          "sys",
          "shutil",
          "time",
          "resource"
        ]
      },
      {
        "name": "沙箱统一",
        "path": "src/沙箱统一.light",
        "batch": "批0",
        "families": [
          "os / sys / time"
        ],
        "python_imports": [
          "sys"
        ]
      },
      {
        "name": "进程树",
        "path": "stdlib/进程树.light",
        "batch": "批0",
        "families": [
          "os / sys / time",
          "subprocess / threading",
          "杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）"
        ],
        "python_imports": [
          "sys",
          "os",
          "subprocess",
          "threading",
          "signal",
          "time",
          "tempfile",
          "locale",
          "codecs"
        ]
      }
    ],
    "native_ok": [
      {
        "name": "os",
        "path": "light-merge/stdlib/os.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "re",
        "path": "light-merge/stdlib/re.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "selectors",
        "path": "light-merge/stdlib/selectors.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "socket",
        "path": "light-merge/stdlib/socket.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "subprocess",
        "path": "light-merge/stdlib/subprocess.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "sys",
        "path": "light-merge/stdlib/sys.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "threading",
        "path": "light-merge/stdlib/threading.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "time",
        "path": "light-merge/stdlib/time.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "uuid工具",
        "path": "light-merge/stdlib/uuid工具.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "字符串工具",
        "path": "light-merge/stdlib/字符串工具.light",
        "basis": "复用 light-merge/stdlib 纯光明同名门面"
      },
      {
        "name": "_动态加载",
        "path": "src/_动态加载.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "acp内容",
        "path": "src/acp内容.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "bash渲染",
        "path": "src/bash渲染.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "cli外壳",
        "path": "src/cli外壳.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "mcp接线",
        "path": "src/mcp接线.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "web_请求辅助",
        "path": "src/web_请求辅助.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "上下文",
        "path": "src/上下文.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "主目录路径",
        "path": "src/主目录路径.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "交付呈现",
        "path": "src/交付呈现.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "代理",
        "path": "src/代理.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "代理团队",
        "path": "src/代理团队.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "令牌估算",
        "path": "src/令牌估算.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "令牌计量",
        "path": "src/令牌计量.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "任务控制",
        "path": "src/任务控制.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "会话",
        "path": "src/会话.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "会话持久化根",
        "path": "src/会话持久化根.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "会话格式",
        "path": "src/会话格式.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "会话细节",
        "path": "src/会话细节.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "会话队列",
        "path": "src/会话队列.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "侦察预算",
        "path": "src/侦察预算.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "凭据",
        "path": "src/凭据.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "凭据链",
        "path": "src/凭据链.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "协议深化",
        "path": "src/协议深化.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "压缩",
        "path": "src/压缩.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "压缩命令",
        "path": "src/压缩命令.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "压缩摘要器",
        "path": "src/压缩摘要器.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "压缩策略",
        "path": "src/压缩策略.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "压缩配套",
        "path": "src/压缩配套.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "原生入口",
        "path": "src/原生入口.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "双端队列",
        "path": "src/双端队列.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "启动配置",
        "path": "src/启动配置.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "团队工具",
        "path": "src/团队工具.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "子进程",
        "path": "src/子进程.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "字符串增强",
        "path": "src/字符串增强.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "字符串替换编辑器",
        "path": "src/字符串替换编辑器.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "定时",
        "path": "src/定时.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "实时流",
        "path": "src/实时流.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "客户端",
        "path": "src/客户端.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "宿主IO",
        "path": "src/宿主IO.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "宿主默认后端",
        "path": "src/宿主默认后端.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工作区路径",
        "path": "src/工作区路径.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工作目录",
        "path": "src/工作目录.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工具_作业",
        "path": "src/工具_作业.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工具_写文件",
        "path": "src/工具_写文件.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工具_搜索文件",
        "path": "src/工具_搜索文件.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工具_编辑文件",
        "path": "src/工具_编辑文件.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工具_网页",
        "path": "src/工具_网页.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工具_读文件",
        "path": "src/工具_读文件.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工具执行",
        "path": "src/工具执行.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "工具面装配",
        "path": "src/工具面装配.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "应用补丁",
        "path": "src/应用补丁.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "待办",
        "path": "src/待办.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "快捷键",
        "path": "src/快捷键.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "技能清单",
        "path": "src/技能清单.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "技能目录",
        "path": "src/技能目录.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "抓取策略",
        "path": "src/抓取策略.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "持久化",
        "path": "src/持久化.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "提供商枢纽",
        "path": "src/提供商枢纽.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "提示_MCP段",
        "path": "src/提示_MCP段.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "提示_协作段",
        "path": "src/提示_协作段.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "提示_技能段",
        "path": "src/提示_技能段.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "提示_权限段",
        "path": "src/提示_权限段.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "提示_环境段",
        "path": "src/提示_环境段.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "提示_纪律段",
        "path": "src/提示_纪律段.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "插件启停",
        "path": "src/插件启停.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "插件执行",
        "path": "src/插件执行.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "插件管理",
        "path": "src/插件管理.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "插件面板",
        "path": "src/插件面板.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "搜索提供商",
        "path": "src/搜索提供商.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "文件系统工具",
        "path": "src/文件系统工具.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "时间上下文",
        "path": "src/时间上下文.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "智能体指令",
        "path": "src/智能体指令.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "权限",
        "path": "src/权限.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "核心工具",
        "path": "src/核心工具.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "模型信息",
        "path": "src/模型信息.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "模型目录",
        "path": "src/模型目录.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "步数上限",
        "path": "src/步数上限.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "沙箱升级",
        "path": "src/沙箱升级.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "沙箱策略",
        "path": "src/沙箱策略.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "流",
        "path": "src/流.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "消息",
        "path": "src/消息.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "溢出",
        "path": "src/溢出.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "生产挂载",
        "path": "src/生产挂载.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "目标工具",
        "path": "src/目标工具.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "目标折叠",
        "path": "src/目标折叠.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "目标续跑",
        "path": "src/目标续跑.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "目标轮驱动",
        "path": "src/目标轮驱动.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "系统提示",
        "path": "src/系统提示.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "网络钩子GitHub",
        "path": "src/网络钩子GitHub.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "自动续跑",
        "path": "src/自动续跑.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "计划工具",
        "path": "src/计划工具.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "计划模式",
        "path": "src/计划模式.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "认证",
        "path": "src/认证.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "设置引导",
        "path": "src/设置引导.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "设置插件页",
        "path": "src/设置插件页.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "设置模型页",
        "path": "src/设置模型页.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "设置生效",
        "path": "src/设置生效.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "设置页",
        "path": "src/设置页.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "设置页深化",
        "path": "src/设置页深化.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "设置预设页",
        "path": "src/设置预设页.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "遥测",
        "path": "src/遥测.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "重复提醒",
        "path": "src/重复提醒.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "钩子协议",
        "path": "src/钩子协议.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "预设",
        "path": "src/预设.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "预设切换",
        "path": "src/预设切换.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "预设挂载过滤",
        "path": "src/预设挂载过滤.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "预设深化",
        "path": "src/预设深化.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "预设组合",
        "path": "src/预设组合.light",
        "basis": "无 Python 生态直接导入"
      },
      {
        "name": "HTTP",
        "path": "stdlib/HTTP.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "JSON",
        "path": "stdlib/JSON.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "JSON核心",
        "path": "stdlib/JSON核心.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "SSE",
        "path": "stdlib/SSE.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "errno",
        "path": "stdlib/errno.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "临时文件",
        "path": "stdlib/临时文件.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "信号",
        "path": "stdlib/信号.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "内置核心列表",
        "path": "stdlib/内置核心列表.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "内置核心判型",
        "path": "stdlib/内置核心判型.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "内置核心字典",
        "path": "stdlib/内置核心字典.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "内置核心字符串",
        "path": "stdlib/内置核心字符串.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "内置核心系统",
        "path": "stdlib/内置核心系统.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "内置核心转换",
        "path": "stdlib/内置核心转换.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "哈希",
        "path": "stdlib/哈希.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "外部命令",
        "path": "stdlib/外部命令.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "操作系统",
        "path": "stdlib/操作系统.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "数学",
        "path": "stdlib/数学.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "文件流",
        "path": "stdlib/文件流.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "文件系统",
        "path": "stdlib/文件系统.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "时间管理",
        "path": "stdlib/时间管理.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "正则表达式",
        "path": "stdlib/正则表达式.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "环境",
        "path": "stdlib/环境.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "系统接口",
        "path": "stdlib/系统接口.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "线程",
        "path": "stdlib/线程.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "编码解码",
        "path": "stdlib/编码解码.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "路径运算",
        "path": "stdlib/路径运算.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      },
      {
        "name": "随机",
        "path": "stdlib/随机.light",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）"
      }
    ],
    "modules": [
      {
        "key": "facade/os",
        "name": "os",
        "rel_path": "light-merge/stdlib/os.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "os"
        ],
        "facade_missing": []
      },
      {
        "key": "facade/re",
        "name": "re",
        "rel_path": "light-merge/stdlib/re.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "re"
        ],
        "facade_missing": []
      },
      {
        "key": "facade/selectors",
        "name": "selectors",
        "rel_path": "light-merge/stdlib/selectors.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "selectors"
        ],
        "facade_missing": []
      },
      {
        "key": "facade/socket",
        "name": "socket",
        "rel_path": "light-merge/stdlib/socket.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "socket"
        ],
        "facade_missing": []
      },
      {
        "key": "facade/subprocess",
        "name": "subprocess",
        "rel_path": "light-merge/stdlib/subprocess.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "subprocess"
        ],
        "facade_missing": []
      },
      {
        "key": "facade/sys",
        "name": "sys",
        "rel_path": "light-merge/stdlib/sys.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "sys"
        ],
        "facade_missing": []
      },
      {
        "key": "facade/threading",
        "name": "threading",
        "rel_path": "light-merge/stdlib/threading.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "threading"
        ],
        "facade_missing": []
      },
      {
        "key": "facade/time",
        "name": "time",
        "rel_path": "light-merge/stdlib/time.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "time"
        ],
        "facade_missing": []
      },
      {
        "key": "facade/uuid工具",
        "name": "uuid工具",
        "rel_path": "light-merge/stdlib/uuid工具.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "uuid工具"
        ],
        "facade_missing": []
      },
      {
        "key": "facade/字符串工具",
        "name": "字符串工具",
        "rel_path": "light-merge/stdlib/字符串工具.light",
        "kind": "facade",
        "category": "已原生可编",
        "batch": "已有门面（复用）",
        "basis": "复用 light-merge/stdlib 纯光明同名门面",
        "python_imports": [],
        "families": [],
        "facade_available": [
          "字符串工具"
        ],
        "facade_missing": []
      },
      {
        "key": "src/_动态加载",
        "name": "_动态加载",
        "rel_path": "src/_动态加载.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/acp内容",
        "name": "acp内容",
        "rel_path": "src/acp内容.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/agent",
        "name": "agent",
        "rel_path": "src/agent.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（time），需替换为光明等价物/门面",
        "python_imports": [
          "time"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "time"
        ],
        "facade_missing": []
      },
      {
        "key": "src/bash渲染",
        "name": "bash渲染",
        "rel_path": "src/bash渲染.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/cli外壳",
        "name": "cli外壳",
        "rel_path": "src/cli外壳.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/mcp客户端",
        "name": "mcp客户端",
        "rel_path": "src/mcp客户端.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（subprocess、threading、time），需替换为光明等价物/门面",
        "python_imports": [
          "subprocess",
          "threading",
          "time"
        ],
        "families": [
          "subprocess / threading",
          "os / sys / time"
        ],
        "facade_available": [
          "subprocess",
          "threading",
          "time"
        ],
        "facade_missing": []
      },
      {
        "key": "src/mcp接线",
        "name": "mcp接线",
        "rel_path": "src/mcp接线.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/web_请求辅助",
        "name": "web_请求辅助",
        "rel_path": "src/web_请求辅助.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/web服务器",
        "name": "web服务器",
        "rel_path": "src/web服务器.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（time、os），需替换为光明等价物/门面",
        "python_imports": [
          "time",
          "os"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "time",
          "os"
        ],
        "facade_missing": []
      },
      {
        "key": "src/上下文",
        "name": "上下文",
        "rel_path": "src/上下文.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/主目录路径",
        "name": "主目录路径",
        "rel_path": "src/主目录路径.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/交付呈现",
        "name": "交付呈现",
        "rel_path": "src/交付呈现.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/代理",
        "name": "代理",
        "rel_path": "src/代理.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/代理团队",
        "name": "代理团队",
        "rel_path": "src/代理团队.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/令牌估算",
        "name": "令牌估算",
        "rel_path": "src/令牌估算.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/令牌计量",
        "name": "令牌计量",
        "rel_path": "src/令牌计量.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/任务控制",
        "name": "任务控制",
        "rel_path": "src/任务控制.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/会话",
        "name": "会话",
        "rel_path": "src/会话.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/会话存储",
        "name": "会话存储",
        "rel_path": "src/会话存储.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（time、os），需替换为光明等价物/门面",
        "python_imports": [
          "time",
          "os"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "time",
          "os"
        ],
        "facade_missing": []
      },
      {
        "key": "src/会话持久化根",
        "name": "会话持久化根",
        "rel_path": "src/会话持久化根.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/会话格式",
        "name": "会话格式",
        "rel_path": "src/会话格式.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/会话细节",
        "name": "会话细节",
        "rel_path": "src/会话细节.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/会话队列",
        "name": "会话队列",
        "rel_path": "src/会话队列.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/侦察预算",
        "name": "侦察预算",
        "rel_path": "src/侦察预算.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/凭据",
        "name": "凭据",
        "rel_path": "src/凭据.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/凭据链",
        "name": "凭据链",
        "rel_path": "src/凭据链.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/协议深化",
        "name": "协议深化",
        "rel_path": "src/协议深化.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/压缩",
        "name": "压缩",
        "rel_path": "src/压缩.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/压缩E5",
        "name": "压缩E5",
        "rel_path": "src/压缩E5.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（os），需替换为光明等价物/门面",
        "python_imports": [
          "os"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "os"
        ],
        "facade_missing": []
      },
      {
        "key": "src/压缩命令",
        "name": "压缩命令",
        "rel_path": "src/压缩命令.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/压缩摘要器",
        "name": "压缩摘要器",
        "rel_path": "src/压缩摘要器.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/压缩策略",
        "name": "压缩策略",
        "rel_path": "src/压缩策略.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/压缩配套",
        "name": "压缩配套",
        "rel_path": "src/压缩配套.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/原生入口",
        "name": "原生入口",
        "rel_path": "src/原生入口.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/双端队列",
        "name": "双端队列",
        "rel_path": "src/双端队列.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/启动配置",
        "name": "启动配置",
        "rel_path": "src/启动配置.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/团队工具",
        "name": "团队工具",
        "rel_path": "src/团队工具.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/子进程",
        "name": "子进程",
        "rel_path": "src/子进程.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/字符串增强",
        "name": "字符串增强",
        "rel_path": "src/字符串增强.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/字符串替换编辑器",
        "name": "字符串替换编辑器",
        "rel_path": "src/字符串替换编辑器.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/定时",
        "name": "定时",
        "rel_path": "src/定时.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/实时流",
        "name": "实时流",
        "rel_path": "src/实时流.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/审批",
        "name": "审批",
        "rel_path": "src/审批.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（time），需替换为光明等价物/门面",
        "python_imports": [
          "time"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "time"
        ],
        "facade_missing": []
      },
      {
        "key": "src/客户端",
        "name": "客户端",
        "rel_path": "src/客户端.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/宿主IO",
        "name": "宿主IO",
        "rel_path": "src/宿主IO.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/宿主默认后端",
        "name": "宿主默认后端",
        "rel_path": "src/宿主默认后端.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工作区路径",
        "name": "工作区路径",
        "rel_path": "src/工作区路径.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工作目录",
        "name": "工作目录",
        "rel_path": "src/工作目录.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工具",
        "name": "工具",
        "rel_path": "src/工具.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（re），需替换为光明等价物/门面",
        "python_imports": [
          "re"
        ],
        "families": [
          "re 正则"
        ],
        "facade_available": [
          "re"
        ],
        "facade_missing": []
      },
      {
        "key": "src/工具_bash",
        "name": "工具_bash",
        "rel_path": "src/工具_bash.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（re、sys），需替换为光明等价物/门面",
        "python_imports": [
          "re",
          "sys"
        ],
        "families": [
          "re 正则",
          "os / sys / time"
        ],
        "facade_available": [
          "re",
          "sys"
        ],
        "facade_missing": []
      },
      {
        "key": "src/工具_作业",
        "name": "工具_作业",
        "rel_path": "src/工具_作业.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工具_写文件",
        "name": "工具_写文件",
        "rel_path": "src/工具_写文件.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工具_搜索文件",
        "name": "工具_搜索文件",
        "rel_path": "src/工具_搜索文件.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工具_编辑文件",
        "name": "工具_编辑文件",
        "rel_path": "src/工具_编辑文件.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工具_网页",
        "name": "工具_网页",
        "rel_path": "src/工具_网页.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工具_读文件",
        "name": "工具_读文件",
        "rel_path": "src/工具_读文件.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工具_路径安全",
        "name": "工具_路径安全",
        "rel_path": "src/工具_路径安全.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（threading），需替换为光明等价物/门面",
        "python_imports": [
          "threading"
        ],
        "families": [
          "subprocess / threading"
        ],
        "facade_available": [
          "threading"
        ],
        "facade_missing": []
      },
      {
        "key": "src/工具执行",
        "name": "工具执行",
        "rel_path": "src/工具执行.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/工具面装配",
        "name": "工具面装配",
        "rel_path": "src/工具面装配.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/应用补丁",
        "name": "应用补丁",
        "rel_path": "src/应用补丁.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/待办",
        "name": "待办",
        "rel_path": "src/待办.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/快捷键",
        "name": "快捷键",
        "rel_path": "src/快捷键.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/总入口",
        "name": "总入口",
        "rel_path": "src/总入口.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（re、sys、subprocess），需替换为光明等价物/门面",
        "python_imports": [
          "re",
          "sys",
          "subprocess"
        ],
        "families": [
          "re 正则",
          "os / sys / time",
          "subprocess / threading"
        ],
        "facade_available": [
          "re",
          "sys",
          "subprocess"
        ],
        "facade_missing": []
      },
      {
        "key": "src/技能清单",
        "name": "技能清单",
        "rel_path": "src/技能清单.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/技能目录",
        "name": "技能目录",
        "rel_path": "src/技能目录.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/抓取策略",
        "name": "抓取策略",
        "rel_path": "src/抓取策略.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/持久化",
        "name": "持久化",
        "rel_path": "src/持久化.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/提供商枢纽",
        "name": "提供商枢纽",
        "rel_path": "src/提供商枢纽.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/提示_MCP段",
        "name": "提示_MCP段",
        "rel_path": "src/提示_MCP段.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/提示_协作段",
        "name": "提示_协作段",
        "rel_path": "src/提示_协作段.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/提示_技能段",
        "name": "提示_技能段",
        "rel_path": "src/提示_技能段.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/提示_权限段",
        "name": "提示_权限段",
        "rel_path": "src/提示_权限段.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/提示_环境段",
        "name": "提示_环境段",
        "rel_path": "src/提示_环境段.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/提示_纪律段",
        "name": "提示_纪律段",
        "rel_path": "src/提示_纪律段.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/插件启停",
        "name": "插件启停",
        "rel_path": "src/插件启停.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/插件安装",
        "name": "插件安装",
        "rel_path": "src/插件安装.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（re），需替换为光明等价物/门面",
        "python_imports": [
          "re"
        ],
        "families": [
          "re 正则"
        ],
        "facade_available": [
          "re"
        ],
        "facade_missing": []
      },
      {
        "key": "src/插件执行",
        "name": "插件执行",
        "rel_path": "src/插件执行.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/插件管理",
        "name": "插件管理",
        "rel_path": "src/插件管理.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/插件面板",
        "name": "插件面板",
        "rel_path": "src/插件面板.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/搜索提供商",
        "name": "搜索提供商",
        "rel_path": "src/搜索提供商.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/文件系统工具",
        "name": "文件系统工具",
        "rel_path": "src/文件系统工具.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/时间上下文",
        "name": "时间上下文",
        "rel_path": "src/时间上下文.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/智能体指令",
        "name": "智能体指令",
        "rel_path": "src/智能体指令.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/权限",
        "name": "权限",
        "rel_path": "src/权限.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/核心工具",
        "name": "核心工具",
        "rel_path": "src/核心工具.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/模型信息",
        "name": "模型信息",
        "rel_path": "src/模型信息.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/模型目录",
        "name": "模型目录",
        "rel_path": "src/模型目录.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/步数上限",
        "name": "步数上限",
        "rel_path": "src/步数上限.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/沙箱_bwrap",
        "name": "沙箱_bwrap",
        "rel_path": "src/沙箱_bwrap.light",
        "kind": "in_project",
        "category": "需降级桩替入",
        "batch": "批0",
        "basis": "D3 预设批0：闭包解耦，纯光明降级桩替入（接口同形，返回不支持/降级实现）",
        "python_imports": [
          "os",
          "shutil",
          "tempfile"
        ],
        "families": [
          "os / sys / time",
          "杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）"
        ],
        "facade_available": [
          "os"
        ],
        "facade_missing": [
          "shutil",
          "tempfile"
        ]
      },
      {
        "key": "src/沙箱_freebsd",
        "name": "沙箱_freebsd",
        "rel_path": "src/沙箱_freebsd.light",
        "kind": "in_project",
        "category": "需降级桩替入",
        "batch": "批0",
        "basis": "D3 预设批0：闭包解耦，纯光明降级桩替入（接口同形，返回不支持/降级实现）",
        "python_imports": [
          "os"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "os"
        ],
        "facade_missing": []
      },
      {
        "key": "src/沙箱_seatbelt",
        "name": "沙箱_seatbelt",
        "rel_path": "src/沙箱_seatbelt.light",
        "kind": "in_project",
        "category": "需降级桩替入",
        "batch": "批0",
        "basis": "D3 预设批0：闭包解耦，纯光明降级桩替入（接口同形，返回不支持/降级实现）",
        "python_imports": [
          "sys"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "sys"
        ],
        "facade_missing": []
      },
      {
        "key": "src/沙箱_windows",
        "name": "沙箱_windows",
        "rel_path": "src/沙箱_windows.light",
        "kind": "in_project",
        "category": "需降级桩替入",
        "batch": "批0",
        "basis": "D3 预设批0：闭包解耦，纯光明降级桩替入（接口同形，返回不支持/降级实现）",
        "python_imports": [
          "sys"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "sys"
        ],
        "facade_missing": []
      },
      {
        "key": "src/沙箱升级",
        "name": "沙箱升级",
        "rel_path": "src/沙箱升级.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/沙箱探测",
        "name": "沙箱探测",
        "rel_path": "src/沙箱探测.light",
        "kind": "in_project",
        "category": "需降级桩替入",
        "batch": "批0",
        "basis": "D3 预设批0：闭包解耦，纯光明降级桩替入（接口同形，返回不支持/降级实现）",
        "python_imports": [
          "sys",
          "shutil",
          "time",
          "resource"
        ],
        "families": [
          "os / sys / time",
          "杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）"
        ],
        "facade_available": [
          "sys",
          "time"
        ],
        "facade_missing": [
          "shutil",
          "resource"
        ]
      },
      {
        "key": "src/沙箱策略",
        "name": "沙箱策略",
        "rel_path": "src/沙箱策略.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/沙箱统一",
        "name": "沙箱统一",
        "rel_path": "src/沙箱统一.light",
        "kind": "in_project",
        "category": "需降级桩替入",
        "batch": "批0",
        "basis": "D3 预设批0：闭包解耦，纯光明降级桩替入（接口同形，返回不支持/降级实现）",
        "python_imports": [
          "sys"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "sys"
        ],
        "facade_missing": []
      },
      {
        "key": "src/流",
        "name": "流",
        "rel_path": "src/流.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/消息",
        "name": "消息",
        "rel_path": "src/消息.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/溢出",
        "name": "溢出",
        "rel_path": "src/溢出.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/生产挂载",
        "name": "生产挂载",
        "rel_path": "src/生产挂载.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/目标工具",
        "name": "目标工具",
        "rel_path": "src/目标工具.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/目标折叠",
        "name": "目标折叠",
        "rel_path": "src/目标折叠.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/目标续跑",
        "name": "目标续跑",
        "rel_path": "src/目标续跑.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/目标轮驱动",
        "name": "目标轮驱动",
        "rel_path": "src/目标轮驱动.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/系统提示",
        "name": "系统提示",
        "rel_path": "src/系统提示.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/网络钩子GitHub",
        "name": "网络钩子GitHub",
        "rel_path": "src/网络钩子GitHub.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/自动续跑",
        "name": "自动续跑",
        "rel_path": "src/自动续跑.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/计划工具",
        "name": "计划工具",
        "rel_path": "src/计划工具.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/计划模式",
        "name": "计划模式",
        "rel_path": "src/计划模式.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/认证",
        "name": "认证",
        "rel_path": "src/认证.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/设置引导",
        "name": "设置引导",
        "rel_path": "src/设置引导.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/设置插件页",
        "name": "设置插件页",
        "rel_path": "src/设置插件页.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/设置模型页",
        "name": "设置模型页",
        "rel_path": "src/设置模型页.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/设置生效",
        "name": "设置生效",
        "rel_path": "src/设置生效.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/设置页",
        "name": "设置页",
        "rel_path": "src/设置页.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/设置页深化",
        "name": "设置页深化",
        "rel_path": "src/设置页深化.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/设置预设页",
        "name": "设置预设页",
        "rel_path": "src/设置预设页.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/遥测",
        "name": "遥测",
        "rel_path": "src/遥测.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/重复提醒",
        "name": "重复提醒",
        "rel_path": "src/重复提醒.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/钩子协议",
        "name": "钩子协议",
        "rel_path": "src/钩子协议.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/预设",
        "name": "预设",
        "rel_path": "src/预设.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/预设切换",
        "name": "预设切换",
        "rel_path": "src/预设切换.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/预设挂载过滤",
        "name": "预设挂载过滤",
        "rel_path": "src/预设挂载过滤.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/预设深化",
        "name": "预设深化",
        "rel_path": "src/预设深化.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "src/预设组合",
        "name": "预设组合",
        "rel_path": "src/预设组合.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/HTTP",
        "name": "HTTP",
        "rel_path": "stdlib/HTTP.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/HTTP服务端",
        "name": "HTTP服务端",
        "rel_path": "stdlib/HTTP服务端.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批B",
        "basis": "有 Python 生态直接导入（socket、sys、time），需替换为光明等价物/门面",
        "python_imports": [
          "socket",
          "sys",
          "time"
        ],
        "families": [
          "socket / selectors / ssl",
          "os / sys / time"
        ],
        "facade_available": [
          "socket",
          "sys",
          "time"
        ],
        "facade_missing": []
      },
      {
        "key": "stdlib/JSON",
        "name": "JSON",
        "rel_path": "stdlib/JSON.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/JSON核心",
        "name": "JSON核心",
        "rel_path": "stdlib/JSON核心.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/SSE",
        "name": "SSE",
        "rel_path": "stdlib/SSE.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/errno",
        "name": "errno",
        "rel_path": "stdlib/errno.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/临时文件",
        "name": "临时文件",
        "rel_path": "stdlib/临时文件.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/信号",
        "name": "信号",
        "rel_path": "stdlib/信号.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/内置核心列表",
        "name": "内置核心列表",
        "rel_path": "stdlib/内置核心列表.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/内置核心判型",
        "name": "内置核心判型",
        "rel_path": "stdlib/内置核心判型.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/内置核心字典",
        "name": "内置核心字典",
        "rel_path": "stdlib/内置核心字典.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/内置核心字符串",
        "name": "内置核心字符串",
        "rel_path": "stdlib/内置核心字符串.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/内置核心系统",
        "name": "内置核心系统",
        "rel_path": "stdlib/内置核心系统.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/内置核心转换",
        "name": "内置核心转换",
        "rel_path": "stdlib/内置核心转换.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/哈希",
        "name": "哈希",
        "rel_path": "stdlib/哈希.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/外部命令",
        "name": "外部命令",
        "rel_path": "stdlib/外部命令.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/字符串处理",
        "name": "字符串处理",
        "rel_path": "stdlib/字符串处理.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（re），需替换为光明等价物/门面",
        "python_imports": [
          "re"
        ],
        "families": [
          "re 正则"
        ],
        "facade_available": [
          "re"
        ],
        "facade_missing": []
      },
      {
        "key": "stdlib/字符串工具轻量",
        "name": "字符串工具轻量",
        "rel_path": "stdlib/字符串工具轻量.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（re），需替换为光明等价物/门面",
        "python_imports": [
          "re"
        ],
        "families": [
          "re 正则"
        ],
        "facade_available": [
          "re"
        ],
        "facade_missing": []
      },
      {
        "key": "stdlib/操作系统",
        "name": "操作系统",
        "rel_path": "stdlib/操作系统.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/数学",
        "name": "数学",
        "rel_path": "stdlib/数学.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/文件流",
        "name": "文件流",
        "rel_path": "stdlib/文件流.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/文件系统",
        "name": "文件系统",
        "rel_path": "stdlib/文件系统.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/日期时间",
        "name": "日期时间",
        "rel_path": "stdlib/日期时间.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批A",
        "basis": "有 Python 生态直接导入（time），需替换为光明等价物/门面",
        "python_imports": [
          "time"
        ],
        "families": [
          "os / sys / time"
        ],
        "facade_available": [
          "time"
        ],
        "facade_missing": []
      },
      {
        "key": "stdlib/时间管理",
        "name": "时间管理",
        "rel_path": "stdlib/时间管理.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/正则表达式",
        "name": "正则表达式",
        "rel_path": "stdlib/正则表达式.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/环境",
        "name": "环境",
        "rel_path": "stdlib/环境.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/系统接口",
        "name": "系统接口",
        "rel_path": "stdlib/系统接口.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/线程",
        "name": "线程",
        "rel_path": "stdlib/线程.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/编码解码",
        "name": "编码解码",
        "rel_path": "stdlib/编码解码.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/路径运算",
        "name": "路径运算",
        "rel_path": "stdlib/路径运算.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      },
      {
        "key": "stdlib/进程树",
        "name": "进程树",
        "rel_path": "stdlib/进程树.light",
        "kind": "in_project",
        "category": "需降级桩替入",
        "batch": "批0",
        "basis": "D3 预设批0：闭包解耦，纯光明降级桩替入（接口同形，返回不支持/降级实现）",
        "python_imports": [
          "sys",
          "os",
          "subprocess",
          "threading",
          "signal",
          "time",
          "tempfile",
          "locale",
          "codecs"
        ],
        "families": [
          "os / sys / time",
          "subprocess / threading",
          "杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）"
        ],
        "facade_available": [
          "sys",
          "os",
          "subprocess",
          "threading",
          "time"
        ],
        "facade_missing": [
          "signal",
          "tempfile",
          "locale",
          "codecs"
        ]
      },
      {
        "key": "stdlib/选择器",
        "name": "选择器",
        "rel_path": "stdlib/选择器.light",
        "kind": "in_project",
        "category": "必须纯光明化",
        "batch": "批B",
        "basis": "有 Python 生态直接导入（selectors、errno、time），需替换为光明等价物/门面",
        "python_imports": [
          "selectors",
          "errno",
          "time"
        ],
        "families": [
          "socket / selectors / ssl",
          "杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq）",
          "os / sys / time"
        ],
        "facade_available": [
          "selectors",
          "errno",
          "time"
        ],
        "facade_missing": []
      },
      {
        "key": "stdlib/随机",
        "name": "随机",
        "rel_path": "stdlib/随机.light",
        "kind": "in_project",
        "category": "已原生可编",
        "batch": "无需改造",
        "basis": "无 Python 生态直接导入（0a 可编桶/无阻断）",
        "python_imports": [],
        "families": [],
        "facade_available": [],
        "facade_missing": []
      }
    ]
  },
  "other_errors": {
    "total": 0,
    "by_category": {
      "语句层": 0,
      "类型层": 0,
      "同名段冲突": 0,
      "搜索路径": 0,
      "其它": 0
    },
    "statement_type_count": 0,
    "samples": {
      "语句层": [],
      "类型层": [],
      "同名段冲突": [],
      "搜索路径": [],
      "其它": []
    }
  },
  "capability_gaps": {
    "missing_facades": [
      {
        "module": "codecs",
        "used_by_count": 1,
        "used_by": [
          "进程树"
        ],
        "needed_by_batches": []
      },
      {
        "module": "ctypes",
        "used_by_count": 1,
        "used_by": [
          "stdlib/伪终端.light"
        ],
        "needed_by_batches": [
          "批A"
        ]
      },
      {
        "module": "importlib",
        "used_by_count": 1,
        "used_by": [
          "stdlib/伪终端.light"
        ],
        "needed_by_batches": [
          "批A"
        ]
      },
      {
        "module": "locale",
        "used_by_count": 1,
        "used_by": [
          "进程树"
        ],
        "needed_by_batches": []
      },
      {
        "module": "resource",
        "used_by_count": 1,
        "used_by": [
          "沙箱探测"
        ],
        "needed_by_batches": []
      },
      {
        "module": "shutil",
        "used_by_count": 2,
        "used_by": [
          "沙箱_bwrap",
          "沙箱探测"
        ],
        "needed_by_batches": []
      },
      {
        "module": "signal",
        "used_by_count": 1,
        "used_by": [
          "进程树"
        ],
        "needed_by_batches": []
      },
      {
        "module": "struct",
        "used_by_count": 1,
        "used_by": [
          "stdlib/伪终端.light"
        ],
        "needed_by_batches": [
          "批A"
        ]
      },
      {
        "module": "tempfile",
        "used_by_count": 2,
        "used_by": [
          "沙箱_bwrap",
          "进程树"
        ],
        "needed_by_batches": []
      }
    ],
    "missing_builtin_runtime_symbols": []
  },
  "threshold": {
    "rules": {
      "must_pure_light_gt": 70,
      "statement_type_other_errors_gt": 30
    },
    "must_pure_light_count": 16,
    "statement_type_other_error_count": 0,
    "triggered": false,
    "reasons": [],
    "verdict": "未触发复议：按原计划进批 0 / Gate 0，并在重新估算点复核批 A/B 量级"
  },
  "reestimate": {
    "batch_counts": {
      "批A": 27,
      "批D": 4,
      "批B": 5,
      "批0": 7,
      "批C": 2
    },
    "batch_a_files": 27,
    "batch_b_files": 5,
    "suggested_sessions": {
      "批0": 1,
      "批A": 4,
      "批B": 3,
      "批C": 1,
      "批D": 1,
      "合计": 10
    },
    "critical_path_note": "批A 实际 27 文件（原估约25），按 8 路并行上限需 4 个批A会话；批B 5 模块仍是最难关键路径（原估 3 会话），批C 2、批D 4、批0 7。"
  },
  "inventory_55_batches": {
    "src/agent.light": "批A",
    "src/e2b客户端.light": "批D",
    "src/mcp客户端.light": "批A",
    "src/web服务器.light": "批A",
    "src/代码运行时.light": "批D",
    "src/会话存储.light": "批A",
    "src/公共地址.light": "批A",
    "src/前置元数据.light": "批A",
    "src/包清单.light": "批A",
    "src/压缩E5.light": "批A",
    "src/审批.light": "批A",
    "src/工具.light": "批A",
    "src/工具_bash.light": "批A",
    "src/工具_路径安全.light": "批A",
    "src/异步PTY.light": "批B",
    "src/异步子进程.light": "批B",
    "src/总入口.light": "批A",
    "src/插件安装.light": "批A",
    "src/查询工具.light": "批A",
    "src/沙箱_bwrap.light": "批0",
    "src/沙箱_freebsd.light": "批0",
    "src/沙箱_seatbelt.light": "批0",
    "src/沙箱_windows.light": "批0",
    "src/沙箱探测.light": "批0",
    "src/沙箱统一.light": "批0",
    "src/真实HTTP客户端.light": "批C",
    "src/终端.light": "批D",
    "stdlib/HTTP服务端.light": "批B",
    "stdlib/JSONL.light": "批A",
    "stdlib/事件总线.light": "批A",
    "stdlib/代理工具集.light": "批A",
    "stdlib/代理运行时.light": "批A",
    "stdlib/伪终端.light": "批D",
    "stdlib/大模型客户端.light": "批C",
    "stdlib/套接字.light": "批A",
    "stdlib/字符串处理.light": "批A",
    "stdlib/字符串工具轻量.light": "批A",
    "stdlib/度量.light": "批A",
    "stdlib/日期时间.light": "批A",
    "stdlib/日期时间轻量.light": "批A",
    "stdlib/模式校验.light": "批A",
    "stdlib/流式.light": "批B",
    "stdlib/流式TLS.light": "批A",
    "stdlib/进程树.light": "批0",
    "stdlib/选择器.light": "批B"
  }
}
```
