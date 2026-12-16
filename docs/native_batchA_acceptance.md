# 原生编译批 A 收口验收（T-0932）

- 仓库：`lightharness`，基线 `main` = `2f2b680`（T-0931 之后）
- 日期：2026-12-16
- 依据：`docs/native_phase0_0c.md` 终版清单（批 A 30 文件）、`docs/native_batchA_cards.md`（T-0931 草案）、`docs/原生编译_门面适配规范.md`（T-0930）、`tests/fixtures/native_phase0/inventory_55.json`。
- 编译入口：`native_stubs.dual_track.compile_native_light(..., search_paths=native_leg_paths(include_gate0=False), optimize_level=0)`（显式 search_paths，等价原生腿真实编译；总耗时约 111.7s）。

## 1. 收口结论（当前状态）

**批 A 收口尚未通过。** 当前基线逐文件真编译结果：**11/30 通过，19/30 失败**；规范属性式残留扫描：**112 处命中**（跨 30 文件中多个文件）。

原因：T-0931 仅交付 30 张子卡草案与索引（“你写我发”模式，未发布/未执行）；子卡尚未由执行者落地，代码仍是迁移前状态，故不能宣称批 A 完成。本卡按纪律如实登记阻塞与最小复现，不静默改大批业务文件。

后续动作（交主控）：将 `docs/native_batchA_cards/` 30 张草案按索引 4 波发布到 Hive 执行；全部子卡回报后再复跑本卡验收，达到 30/30 编译通过、属性式 0 残留、抽检与 src 全量 pytest 绿后方可改判通过。

## 2. 子卡完成状态表

| 项 | 状态 | 说明 |
| --- | --- | --- |
| T-0931 子卡草案 | 已交付（draft） | 30 张子卡 + 索引，覆盖率 30/30，重复 0（由 `tests/unit/test_native_batchA_cards_manifest.py` 锁定） |
| 子卡 Hive 发布 | 未发布 | 未获主控明确指示自行 push hive；默认“你写我发” |
| 子卡执行/回报 | 未执行 | 0/30 完成；文件未迁移 |
| 批 A 逐文件原生编译 | 未通过 | 11/30 通过，19/30 失败（见 §3） |
| 门面属性式残留抽检 | 未通过 | 112 处命中；详见 §4 |
| 两腿对拍单模块冒烟 | 未跑 | 子卡未执行，待子卡落地后按各卡验收命令补跑 |
| src 全量 pytest | 未作为通过证据 | 本卡未修改业务文件，当前仍有既有测试矩阵；需在子卡全部落地后执行并附摘要 |

## 3. 逐文件原生编译结果表（30/30 覆盖）

| # | 文件 | 结果 | 产物大小/失败摘要 | 属性式残留 |
| ---: | --- | --- | --- | ---: |
| 1 | `src/agent.light` | 失败 | NotImplementedError: 未定义的段落：随机整数（源码行 未知（适配层未保留行号））。本模块已定义：JSONSchema验证, JSON合并, JSON提取值, JSON深合并, JSON转Python, Python转JSON, _数字字段, clock, getenv, gmtime 等共 193 个。原生后端暂不支持，请用转译后端（py | 2 |
| 2 | `src/mcp客户端.light` | 失败 | NativeImportError: 'mcp客户端' 导入了 Python 生态/标准库模块 'subprocess'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 | 2 |
| 3 | `src/web服务器.light` | 失败 | NativeImportError: '选择器' 导入了 Python 生态/标准库模块 'ssl'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 | 4 |
| 4 | `src/任务控制.light` | 失败 | NativeImportError: '任务控制' 导入了 Python 生态/标准库模块 'signal'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 | 2 |
| 5 | `src/会话存储.light` | 失败 | NativeImportError: 模块 '随机' 的 'G:\dswork\duan-light-merge\lightharness\stdlib\随机.light' 是 decl 0 空壳（实现在同名 'G:\dswork\duan-light-merge\lightharness\stdlib\随机.py'）。原生腿不加载 Python 实现，请在 | 7 |
| 6 | `src/公共地址.light` | 失败 | NotImplementedError: 未定义的段落：查找子串（源码行 未知（适配层未保留行号））。本模块已定义：re_internal_跳, re_internal_跳完, re_全部匹配, re_内部_hex1, re_内部_串同忽略, re_内部_串含字, re_内部_列复制, re_内部_大写, re_内部_字相等, re_内部_小写 等共 88  | 1 |
| 7 | `src/前置元数据.light` | 通过 | 1246720 bytes | 1 |
| 8 | `src/包清单.light` | 失败 | NotImplementedError: 未定义的段落：最后索引（源码行 未知（适配层未保留行号））。本模块已定义：re_internal_跳, re_internal_跳完, re_全部匹配, re_内部_hex1, re_内部_串同忽略, re_内部_串含字, re_内部_列复制, re_内部_大写, re_内部_字相等, re_内部_小写 等共 98  | 2 |
| 9 | `src/压缩E5.light` | 失败 | NotImplementedError: 未定义的段落：随机整数（源码行 未知（适配层未保留行号））。本模块已定义：JSONSchema验证, JSON合并, JSON提取值, JSON深合并, JSON转Python, Python转JSON, getenv, setenv, 上浮值, 估算上下文分解 等共 127 个。原生后端暂不支持，请用转译后端（py | 7 |
| 10 | `src/审批.light` | 通过 | 946688 bytes | 5 |
| 11 | `src/工具.light` | 失败 | NativeImportError: 模块 '字符串处理' 的 'G:\dswork\duan-light-merge\lightharness\stdlib\字符串处理.light' 是 decl 0 空壳（实现在同名 'G:\dswork\duan-light-merge\lightharness\stdlib\字符串处理.py'）。原生腿不加载 Pyt | 1 |
| 12 | `src/工具_bash.light` | 失败 | NativeImportError: 模块 '外部命令' 的 'G:\dswork\duan-light-merge\lightharness\stdlib\外部命令.light' 是 decl 0 空壳（实现在同名 'G:\dswork\duan-light-merge\lightharness\stdlib\外部命令.py'）。原生腿不加载 Python | 8 |
| 13 | `src/工具_搜索文件.light` | 失败 | NativeImportError: 模块 '字符串处理' 的 'G:\dswork\duan-light-merge\lightharness\stdlib\字符串处理.light' 是 decl 0 空壳（实现在同名 'G:\dswork\duan-light-merge\lightharness\stdlib\字符串处理.py'）。原生腿不加载 Pyt | 6 |
| 14 | `src/工具_路径安全.light` | 失败 | NativeImportError: '工具_路径安全' 导入了 Python 生态/标准库模块 'threading'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 | 5 |
| 15 | `src/总入口.light` | 失败 | NativeImportError: 模块 'HTTP' 的 'G:\dswork\duan-light-merge\lightharness\stdlib\HTTP.light' 是 decl 0 空壳（实现在同名 'G:\dswork\duan-light-merge\lightharness\stdlib\HTTP.py'）。原生腿不加载 Python | 4 |
| 16 | `src/技能目录.light` | 失败 | NativeImportError: 模块 '字符串处理' 的 'G:\dswork\duan-light-merge\lightharness\stdlib\字符串处理.light' 是 decl 0 空壳（实现在同名 'G:\dswork\duan-light-merge\lightharness\stdlib\字符串处理.py'）。原生腿不加载 Pyt | 6 |
| 17 | `src/插件安装.light` | 失败 | NativeImportError: 模块 '外部命令' 的 'G:\dswork\duan-light-merge\lightharness\stdlib\外部命令.light' 是 decl 0 空壳（实现在同名 'G:\dswork\duan-light-merge\lightharness\stdlib\外部命令.py'）。原生腿不加载 Python | 14 |
| 18 | `src/权限.light` | 通过 | 710144 bytes | 0 |
| 19 | `src/查询工具.light` | 失败 | NativeImportError: '查询工具' 导入了 Python 生态/标准库模块 'math'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 | 2 |
| 20 | `stdlib/JSONL.light` | 通过 | 749056 bytes | 3 |
| 21 | `stdlib/事件总线.light` | 通过 | 536064 bytes | 3 |
| 22 | `stdlib/代理工具集.light` | 失败 | NativeImportError: '代理工具集' 导入了 Python 生态/标准库模块 'locale'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 | 1 |
| 23 | `stdlib/代理运行时.light` | 失败 | NativeImportError: '代理运行时' 导入了 Python 生态/标准库模块 'threading'，原生腿无法编译：原生运行时是纯 C（src/llvm/runtime_typed.c，不嵌 CPython），没有 Python 互操作，也没有可链接的 Python 符号。 | 4 |
| 24 | `stdlib/套接字.light` | 通过 | 559616 bytes | 11 |
| 25 | `stdlib/字符串工具轻量.light` | 通过 | 1320960 bytes | 5 |
| 26 | `stdlib/度量.light` | 通过 | 1303552 bytes | 3 |
| 27 | `stdlib/插件.light` | 通过 | 623616 bytes | 0 |
| 28 | `stdlib/日期时间轻量.light` | 通过 | 496640 bytes | 2 |
| 29 | `stdlib/模式校验.light` | 通过 | 1378304 bytes | 1 |
| 30 | `stdlib/路径护栏.light` | 失败 | NotImplementedError: 未定义的段落：路径护栏错误（源码行 未知（适配层未保留行号））。本模块已定义：getenv, setenv, 分量表, 分隔符, 在目录树内, 子项表, 子项详表, 归一分隔符, 归一大小写, 是绝对 等共 12 个。原生后端暂不支持，请用转译后端（python -m cli.light_unified run） | 0 |

### 3.1 失败根因分类

- **门面/项目模块仍为空壳或未迁移的传递依赖**：如 `HTTP.light` 空壳（`src/总入口.light`）、`字符串处理.light` 空壳（`工具`/`工具_搜索文件`/`技能目录`）、`外部命令.light` 空壳（`工具_bash`/`插件安装`）、`随机.light` 空壳（`会话存储`）。
- **Python 生态模块直接导入未处理**：`subprocess`（`mcp客户端`）、`signal`（`任务控制`）、`threading`（`工具_路径安全`、`代理运行时`）、`locale`（`代理工具集`）、`math`（`查询工具`）、`ssl`（`选择器` 被 `web服务器` 传递导入）。
- **原生编译器内置/段落解析缺口**：`未定义的段落：随机整数`（`agent`/`压缩E5`）、`查找子串`（`公共地址`）、`最后索引`（`包清单`）、`路径护栏错误`（`路径护栏`）。此项不是简单替换可解决，需按 T-0930 §4 回报主控（编译器/运行时能力或改引光明实现）。
- **已通过 11 文件**（供回归基线）：`src/前置元数据.light`、`src/审批.light`、`src/权限.light`、`stdlib/JSONL.light`、`stdlib/事件总线.light`、`stdlib/套接字.light`、`stdlib/字符串工具轻量.light`、`stdlib/度量.light`、`stdlib/插件.light`、`stdlib/日期时间轻量.light`、`stdlib/模式校验.light`。

## 4. 门面规范一致性抽检

按 T-0930 §3.2 正则检查 30 个批 A 文件（跳过空行与整行注释）：

```text
(os|sys|time|re|socket|selectors|errno|inspect|json|base64|JSON|Base64|HTTP)\.[A-Za-z_\u4e00-\u9fff]
```

- 当前命中总数：**112**；示例：`src/插件安装.light` 14、`stdlib/套接字.light` 11、`src/工具_bash.light` 8、`src/会话存储.light` 7、`src/压缩E5.light` 7、`src/工具_搜索文件.light` 6、`src/技能目录.light` 6。
- 结论：**未通过**（批量替换尚未执行）；抽检枚举见上表「属性式残留」列。

## 5. 两腿对拍抽检结果

本轮未能执行 3–5 个关键文件的 src/native 两腿行为对拍，因为目标文件原生编译尚未通过，且 T-0931 子卡尚未执行。已记录待抽检关键文件清单（子卡完成后必跑）：

1. `src/agent.light`（time/JSON 序列化 + 会话/权限依赖，原生当前卡 `随机整数`）
2. `src/压缩E5.light`（`os.environ.get` 改 `getenv`，原生当前卡 `随机整数`）
3. `src/权限.light`（D3 降级策略与审批审计；原生已可编译，需补两腿对拍）
4. `src/工具_bash.light`（re/os + D3 bash 拒绝，原生当前卡 `外部命令` 空壳）
5. `stdlib/事件总线.light`（sys/inspect 能力退化，原生已可编译，需补对拍）

## 6. 遗留问题与最小复现

| 编号 | 问题 | 最小复现/证据 | 建议去向 |
| --- | --- | --- | --- |
| A-01 | 30 张批 A 子卡未执行 | T-0931 索引与 `docs/native_batchA_cards/` 仅 draft | 主控发布 Hive，按 4 波（≤8 并行）执行 |
| A-02 | `HTTP.light` 空壳导致 `src/总入口.light` 失败 | 编译日志：`模块 'HTTP' ... 是 decl 0 空壳` | 批 C 专门卡提供真实纯光明实现/降级；不伪报 |
| A-03 | 项目 stdlib 空壳 `字符串处理`/`外部命令`/`随机` 阻断多个批 A 文件 | 编译日志逐项见 §3 表 | 主控决定补纯光明模块或另拆小卡 |
| A-04 | 原生编译器 `未定义的段落：随机整数/查找子串/最后索引` | 见 §3 表错误摘要 | 回报主控评估 light-merge 内置/改引光明实现 |
| A-05 | 属性式残留 112 处 | §4 扫描 | 子卡落地后复跑，应清零 |
| A-06 | 批 A 子卡全落地后的 src 全量回归未跑 | 子卡未执行 | 收口复审时执行 `pytest tests/unit`（短 TMP/TEMP）并附摘要 |

## 7. 验收命令与复跑方式

```powershell
$env:TMP='G:\t'; $env:TEMP='G:\t'
& 'G:\dswork\duan-light-merge\light-merge\.venv\Scripts\python.exe' -m pytest -q tests/unit/test_native_batchA_acceptance.py
```

逐文件真编译复核脚本样例（与本次结果表同口径）：

```powershell
$env:PYTHONPATH='G:\dswork\duan-light-merge\lightharness;G:\dswork\duan-light-merge\light-merge'
python -c "from native_stubs.dual_track import compile_native_light, native_leg_paths; print(compile_native_light('src/权限.light', r'G:\t\a.exe', search_paths=native_leg_paths(include_gate0=False), optimize_level=0))"
```
