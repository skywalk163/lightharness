# 原生编译批 A 子卡索引（T-0931 草案）

- 依据：`docs/native_phase0_0c.md` 终版清单（批 A 30 文件，实际比原估约 25 稍多）与 `docs/原生编译_门面适配规范.md`（T-0930）。
- 状态：**仅交付草案与索引**；“你写我发”模式下由主控发布到 Hive；本卡未自行 push hive 仓，也未用 `hive.py task new` 发布。
- 并行：按 8 路上限分 4 波（每波 ≤8 张）；同波内文件清单互不重叠，可并行；跨波/共享依赖按波次串行。
- 每张子卡路径仅含其目标文件；若执行中发现共享文件/公共门面冲突，回 T-0932 收口或主控补卡，不私改范围。

## 分波表（8 路上限，共 4 波）

| 波次 | 子卡 | 目标文件 | 依赖族 | 直接导入 | 验收命令 |
| --- | --- | --- | --- | --- | --- |
| 第 1 波 | [T-0931-A01](native_batchA_cards/A01-agent.md) | `src/agent.light` | os / sys / time | time | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 1 波 | [T-0931-A02](native_batchA_cards/A02-mcp客户端.md) | `src/mcp客户端.light` | subprocess / threading、os / sys / time | subprocess、threading、time | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 1 波 | [T-0931-A03](native_batchA_cards/A03-web服务器.md) | `src/web服务器.light` | os / sys / time | time | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 1 波 | [T-0931-A04](native_batchA_cards/A04-任务控制.md) | `src/任务控制.light` | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | os、signal | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 1 波 | [T-0931-A05](native_batchA_cards/A05-会话存储.md) | `src/会话存储.light` | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | time、os、traceback | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 1 波 | [T-0931-A06](native_batchA_cards/A06-公共地址.md) | `src/公共地址.light` | re 正则 | re | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 1 波 | [T-0931-A07](native_batchA_cards/A07-前置元数据.md) | `src/前置元数据.light` | re 正则 | re | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 1 波 | [T-0931-A08](native_batchA_cards/A08-包清单.md) | `src/包清单.light` | re 正则 | re | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 2 波 | [T-0931-A09](native_batchA_cards/A09-压缩E5.md) | `src/压缩E5.light` | os / sys / time | os | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 2 波 | [T-0931-A10](native_batchA_cards/A10-审批.md) | `src/审批.light` | os / sys / time | time、os | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 2 波 | [T-0931-A11](native_batchA_cards/A11-工具.md) | `src/工具.light` | re 正则 | re | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 2 波 | [T-0931-A12](native_batchA_cards/A12-工具_bash.md) | `src/工具_bash.light` | re 正则、os / sys / time | re、os | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 2 波 | [T-0931-A13](native_batchA_cards/A13-工具_搜索文件.md) | `src/工具_搜索文件.light` | os / sys / time | os | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 2 波 | [T-0931-A14](native_batchA_cards/A14-工具_路径安全.md) | `src/工具_路径安全.light` | os / sys / time、subprocess / threading | os、threading | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 2 波 | [T-0931-A15](native_batchA_cards/A15-总入口.md) | `src/总入口.light` | re 正则、os / sys / time、subprocess / threading | re、sys、subprocess、os | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 2 波 | [T-0931-A16](native_batchA_cards/A16-技能目录.md) | `src/技能目录.light` | os / sys / time | os | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 3 波 | [T-0931-A17](native_batchA_cards/A17-插件安装.md) | `src/插件安装.light` | re 正则 | re | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 3 波 | [T-0931-A18](native_batchA_cards/A18-权限.md) | `src/权限.light` | os / sys / time | os | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 3 波 | [T-0931-A19](native_batchA_cards/A19-查询工具.md) | `src/查询工具.light` | re 正则、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | re、math、datetime | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 3 波 | [T-0931-A20](native_batchA_cards/A20-JSONL.md) | `stdlib/JSONL.light` | json（Python 生态）、os / sys / time | json、sys | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 3 波 | [T-0931-A21](native_batchA_cards/A21-事件总线.md) | `stdlib/事件总线.light` | os / sys / time、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | sys、inspect | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 3 波 | [T-0931-A22](native_batchA_cards/A22-代理工具集.md) | `stdlib/代理工具集.light` | re 正则、杂项（traceback/locale/tempfile/shutil/signal/inspect/errno/queue/codecs/math/datetime/resource/heapq） | re、locale | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 3 波 | [T-0931-A23](native_batchA_cards/A23-代理运行时.md) | `stdlib/代理运行时.light` | json（Python 生态）、re 正则、os / sys / time、subprocess / threading | json、re、sys、threading、time | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 3 波 | [T-0931-A24](native_batchA_cards/A24-套接字.md) | `stdlib/套接字.light` | socket / selectors / ssl、os / sys / time | socket、sys | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 4 波 | [T-0931-A25](native_batchA_cards/A25-字符串工具轻量.md) | `stdlib/字符串工具轻量.light` | re 正则 | re | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 4 波 | [T-0931-A26](native_batchA_cards/A26-度量.md) | `stdlib/度量.light` | re 正则 | re | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 4 波 | [T-0931-A27](native_batchA_cards/A27-插件.md) | `stdlib/插件.light` | os / sys / time | sys | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 4 波 | [T-0931-A28](native_batchA_cards/A28-日期时间轻量.md) | `stdlib/日期时间轻量.light` | os / sys / time | time | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 4 波 | [T-0931-A29](native_batchA_cards/A29-模式校验.md) | `stdlib/模式校验.light` | re 正则 | re | `python -m pytest -q tests/unit/test_native_facade_convention.py` |
| 第 4 波 | [T-0931-A30](native_batchA_cards/A30-路径护栏.md) | `stdlib/路径护栏.light` | os / sys / time | os | `python -m pytest -q tests/unit/test_native_facade_convention.py` |

## 文件覆盖核对

- 终版清单批 A 文件数：30；子卡数：30；文件去重数：30；重复归属：0。
- 波次分布：第1波 8、第2波 8、第3波 8、第4波 6（均 ≤8）。

## 使用说明

1. 子卡执行前先读 `docs/原生编译_门面适配规范.md` 与 `docs/原生编译_降级桩与安全策略.md`（达 D3/门面口径）。
2. 每张子卡仅允许修改其 `paths` 列出的单个 `.light` 文件；按卡内「要做什么」逐调用点改写。
3. 遇到门面缺口/语义差异，按 T-0930 §4 在回报的「未能对齐项/阻塞」中登记证据，不静默降级、不新建门面。
4. 执行后按卡内「回报模板」提交，并由 T-0932 收口验收。
