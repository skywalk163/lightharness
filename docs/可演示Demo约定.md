# 可演示 Demo 约定

> 对应卡片：T-1410（系列 `fde-v02`）、T-1440（系列 `fde-v03`，schema v2）。标准件示例：`examples/fde_demo/`。
> 约定目的：让业务视图里的「已验证可用」都挂得上一个**真能跑、可自动冒烟**的演示件。

## 1. 什么算「可演示 demo」（最小标准）

一个 demo 目录（放在仓库 `examples/<name>/`）至少满足下面 6 条，才算可演示：

| # | 标准 | 要求 |
|---|---|---|
| 1 | **离线可重复** | 默认使用 `scripts/模拟大模型.py`（本机回环、确定性回复）；**不读真实 API key、不消耗真实 token、不连外网**；同一输入每次输出一致 |
| 2 | **一条命令可起 / 可跑** | manifest 的 `cmd`（完整演示）或 `smoke`（冒烟）在 demo 目录下直接可跑；不要求人工点击、不要求预先起服务 |
| 3 | **可判定冒烟** | 明确判定键：**退出码 0** + **固定输出标记**（写入 `expected.txt`，如 `DEMO_OK fde_business_view_demo`）；需要时可用 HTTP 探测（只探回环 `/healthz`） |
| 4 | **有 manifest** | 同目录 `demo.json`：`{"name","description","cmd","smoke","timeout_s"}`，路径与命令均**相对 demo 目录** |
| 5 | **不依赖真实凭据** | 需要 key 占位的场景只用占位串（如 `mock-key`），只指向回环端点（`HARNESS_ENDPOINT=http://127.0.0.1:<port>/chat/completions`）；真实 `.env` / `DEEPSEEK_API_KEY` 一律不读 |
| 6 | **端口只用回环** | 只绑 `127.0.0.1` / `localhost` / `::1`；默认用端口 `0` 由内核分配空闲端口（或读环境变量覆盖），避免默认端口冲突 |

### `demo.json` 字段约定（schema v2）

统一由 `scripts/demo_manifest.py` 校验（`load_manifest` / `validate_manifest` / CLI），纯标准库、不引 `jsonschema`。

**v1 必填字段**（与 v0.2 一致）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | string | demo 名（短、稳定，如 `fde-business-view-demo`） |
| `description` | string | 一句话说明演示什么、离线怎么跑 |
| `cmd` | string 或 string[] | 完整演示命令（一条命令即可跑完并退出 0）；列表形式直接给 argv，不经过 shell |
| `smoke` | string 或 string[] | 冒烟命令（可更精简，但同样退出 0 且输出固定标记） |
| `timeout_s` | int/float | 冒烟超时秒数，`> 0` 且 `≤ 3600`（demo 应保证 40s 内冒烟退出码 0） |

**v2 可选字段**（新增，均为可选）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | int | 固定 `1` 或 `2`；**缺省视为 `1`**，老 manifest 无需改动 |
| `params` | object 或 array | 演示参数（键值对或参数数组），供业务视图/托管页渲染表单 |
| `fixtures` | string[] | 演示所需夹具文件列表（相对 demo 目录的非空路径） |
| `expected_files` | string[] | 演示成功应产出的文件列表（相对 demo 目录的非空路径） |
| `screenshot` | string | 演示截图路径（相对 demo 目录）或 `http(s)://` URL；纯展示，不影响冒烟判定 |

**向后兼容**：没有 `schema_version` 的 `demo.json` 一律按 v1 校验，继续被 `demo_smoke.py` 与 `examples/fde_demo/` 使用；v2 字段只做形态校验，不改变既有单 demo 冒烟判定。校验命令：

    python scripts/demo_manifest.py <demo_dir|demo.json> [--json]
    # {"ok": true, "schema_version": 2, "errors": []}；非法时 exit 1

### 判定规则（与 `scripts/demo_smoke.py` 对齐）

1. 读 `<demo_dir>/demo.json`（字段缺失 / 坏 JSON → 报错非零）；
2. 在 **demo 目录**下执行 `cmd` / `smoke`（超时取 `timeout_s` 或 `--timeout-s`，默认 60s）；
3. `ok: true` 条件：**退出码 0** 且（若存在 `expected.txt` / manifest 指定标记）输出包含全部标记行；
4. 超时 → 终止子进程并判 `ok: false, reason: "timeout"`；
5. 结果可输出 JSON：`{demo, command, ok, exit_code, duration_ms, reason, stdout_tail, stderr_tail}`（尾部截断、脱敏）。

## 2. `demo_ref` 怎么指

FDE 卡 / 业务视图（`/api/business` 的 `ready` 列表）按 `demo_ref` 找 demo，口径如下：

- `demo_ref` 写**仓库内相对路径**（协调仓视角即对应代码仓根相对路径），二选一：
  - 指向 demo 目录：`examples/fde_demo`（目录里有 `demo.json` 即视为可冒烟）；
  - 指向 manifest：`examples/fde_demo/demo.json`（等价）。
- `demo_ref` 为空的 `done` 卡不进「已验证可用」，只进「待补 demo」（见 `docs/业务视图.md`）。
- 校验：`python scripts/demo_smoke.py <demo_ref 指向的目录或 demo.json> --json`，`ok: true` 才算通过。
- 标准件示例：`examples/fde_demo/`（`demo.json` + `run_demo.py` + `business_view_demo.light` + `expected.txt` + `README.md`）。

## 3. 边界（不要做）

- **demo 仅用于业务演示 / 验收，不等于生产部署**：不接真实在线模型、不做真实客户数据接入、不承担 SLA。
- 不在 demo 里写真实密钥 / 真实内网地址 / 客户敏感信息；不落盘凭据；日志不打印鉴权头。
- 不改 `运行.py` / 核心源码 / 模拟大模型实现来迁就 demo；demo 只复用它们。
- 不把 demo 做成常驻服务：`cmd` / `smoke` 都应有限时间自行退出并清理子进程（端口用 0 / 环境变量避免冲突）。
- 超时阈值不放宽来掩盖慢 demo；超 40s 冒烟不退出视为不合格，先修 demo。

## 4. Demo v0.4 工具链（fde-v04：hub / `--index` / `--jobs` / `--junit-xml`）

> 对应卡片：T-1473 / T-1474 / T-1475；`demo.json` 的 v1 / v2 字段约定与冒烟判定规则保持不变。

### 4.1 `scripts/demo_hub.py`：多 root Demo 静态总览页

把多个目录下的 demo 汇总成一页**离线可打开**的静态总览（纯标准库、只读、不执行 demo）：

    python scripts/demo_hub.py --root <目录> [--root <目录> ...] [--out FILE] [--json]

- 缺省生成静态 HTML（写到 `--out` 指定文件，或输出到 stdout）：标题「Demo Hub」，每个 demo 展示 name / description / root / 相对目录 / manifest 相对链接（`<a href="...">` 相对路径）；
- `--json` 输出 `demo.hub/v1`：`{"schema":"demo.hub/v1","roots":[...],"count":N,"demos":[{"name","description","root","dir","manifest","ok","errors"}]}`，按 root + dir 排序；
- 坏 manifest 也列出为 `ok:false` 并附 `errors`，不中断扫描；无 demo 时 `count:0` 正常输出；
- 边界：所有动态文本 HTML 转义，页面不含外部脚本 / 外链 CDN；跳过 `.git` / `node_modules` / `__pycache__` / `.venv`，最大深度默认 4；`--root` 不存在时报错非零。

### 4.2 `scripts/demo_serve.py --index`：本地托管目录首页

    python scripts/demo_serve.py --root <目录> --index [--port 0] [--host 127.0.0.1]
    python scripts/demo_serve.py --root <目录> --index --check --json

- 不传 `--index` 时行为与 v0.3 完全一致（`/` 仍按静态目录处理）；
- 开启 `--index` 后 `GET /` 返回目录首页（`Content-Type: text/html; charset=utf-8`），列出 root 下所有 `demo.json` 的 name / description / 相对目录及链接（指向 `<dir>/demo.json`）；无 demo 时显示「暂无 demo」空态（200）；
- 所有动态文本 HTML 转义、无外部脚本 / 外链；只绑定回环地址（`127.0.0.1` / `localhost` / `::1`），只读；
- `--check --index` 额外检查 `GET /` 返回 200 且含目录首页 HTML；越界 / URL 编码遍历防护与 `/healthz` 保持不变。

### 4.3 `scripts/demo_smoke.py --all --jobs N --junit-xml FILE`

    python scripts/demo_smoke.py --all --root <目录> --jobs 2 --junit-xml junit.xml [--json] [--out FILE]

- `--jobs N`：批量并发线程数（默认 1，须 ≥ 1，仅 `--all` 生效）；并发执行各 demo 冒烟，**结果仍按扫描顺序排序**；汇总 JSON 的 `demo.smoke.all/v1` 字段与退出码规则不变；
- `--junit-xml FILE`：把批量结果写成标准 JUnit XML：
  `<testsuites><testsuite name="demo-smoke" tests="N" failures="F" errors="0" time="T">`，
  每个 demo 一个 `<testcase classname="demo目录" name="demo名" time="秒">`，失败用例内含 `<failure message="reason">尾部输出</failure>`（XML 严格转义）；
- `--json` 时 stdout 仍只有纯 JSON（JUnit 只写文件）；`--out` 仍写汇总 JSON；
- 边界：单 demo 用法（不传 `--all`）不受影响；每个 demo 独立子进程超时与脱敏逻辑不变，单个失败 / 超时 / 异常不中断其他 demo。

## 5. Demo v0.5 工具链（fde-v05：hub 统计筛选 / `--strict` / `--format csv` / 筛选重试超时 / HTML 报告）

> 对应卡片：T-1519 / T-1520 / T-1521 / T-1522。`demo.json` 的 v1 / v2 字段约定与冒烟判定规则保持不变；
> 不传 v0.5 新参数时，各脚本行为与 v0.4 完全一致（老卡零迁移）。

### 5.1 `scripts/demo_hub.py`：统计条 + 状态筛选/搜索 + `--title`

    python scripts/demo_hub.py --root <目录> [--root <目录> ...] [--out FILE] [--json] [--title <标题>]

- HTML 总览页新增统计条（`ok` / `failed` / `unknown` 计数）、状态下拉筛选（`all` / `ok` / `failed` / `unknown`）与关键词搜索（按 name / description / dir / manifest 匹配，纯内联脚本，无外链、无外部脚本，动态文本 HTML 转义）；
- `--title <标题>`：页面 `<title>` / `<h1>` 与 JSON `title`（缺省 `Demo Hub`）；
- `--json` 输出 `demo.hub/v1` 顶层新增 `title` 与 `stats:{"ok":N,"failed":N,"unknown":N}`（既有 `roots` / `count` / `demos` 字段与排序不变）；
- `--out FILE`：HTML 或 JSON 落盘，与 stdout 内容一致。

### 5.2 `scripts/demo_manifest.py --strict`：严格口径校验

    python scripts/demo_manifest.py <demo_dir|demo.json> [--json] [--strict]

- 在既有 v1 必填字段（`name` / `description` / `cmd` / `smoke` / `timeout_s`）校验之上，`--strict` 额外要求 `expected_files` 或 `screenshot` 至少有一项（验收留痕元信息；空列表 / 空白值不算数），缺失报错并 exit 1；
- 不加 `--strict` 时保持 v0.4 行为，输出结构与退出码不变。

### 5.3 `scripts/demo_index.py --format csv`：索引导出 CSV

    python scripts/demo_index.py --root <目录> [--format markdown|json|csv] [--json] [--out FILE] [--max-depth N]

- `--format csv` 输出 UTF-8 CSV，列为 `name,dir,manifest,description,ok`（含逗号 / 引号 / 换行按 RFC 4180 正确转义，`ok` 为 `true` / `false`），可直接交给表格工具处理；
- 缺省格式保持既有（Markdown；`--json` 时为 JSON）；`--json` 与非 json 的 `--format` 同用报错 exit 2。

### 5.4 `scripts/demo_smoke.py --all`：`--filter` / `--retries` / `--timeout`

    python scripts/demo_smoke.py --all --root <目录> [--filter SUBSTR] [--retries N] [--timeout S]
        [--jobs N] [--junit-xml FILE] [--json] [--out FILE]

- `--filter SUBSTR`：只跑 demo 名 / 目录 / demo id 含 SUBSTR 的（不区分大小写）；无命中时 `total=0 passed=0 failed=0 ok=true`、exit 0，JSON 标 `filter` / `filtered_out` / `filter_no_match`；
- `--retries N`（N ≥ 0）：失败后重试至多 N 次（共 N+1 次尝试），逐条结果与汇总 `attempts` 记录实际尝试次数；JUnit 仅在重试后仍失败时写 `<failure>`；
- `--timeout S`：单 demo 超时上限（秒，`S <= 0` exit 2），超时判失败 `reason:"timeout"`；
- 使用上述任一 v0.5 选项时，汇总 JSON `demo.smoke.all/v1` 额外附 `durations`（`total_s` 批处理总耗时秒 + `demos` 逐 demo 秒数）与 `attempts`（逐 demo 尝试次数）；不带这些选项时结构与 v0.4 完全一致；
- 三个选项仅用于 `--all` 批量模式，单 demo 模式传入报 `bad_args` exit 2；与 `--jobs` / `--junit-xml` 兼容。

### 5.5 `scripts/demo_report.py`：单文件离线 HTML 汇总报告

    python scripts/demo_report.py --smoke summary.json [--junit-xml junit.xml] --out report.html [--json]

- 把 smoke 汇总 JSON（`demo.smoke.all/v1`，也兼容单 demo 结果）及可选 JUnit XML 渲染为**单文件离线 HTML 报告**：内联 CSS、无外链、无外部脚本、所有动态文本 HTML 转义；
- 报告含总数 / 通过 / 失败统计卡与逐 demo 行（demo / dir / 状态 / 耗时 / 退出码 / 失败原因），失败行附尾部输出或 JUnit `<failure>` 信息；
- `--json` 时 stdout 输出 `{"schema":"demo.report/v1","out":...,"total":...,"passed":...,"failed":...}`；
- smoke 文件缺失 / 坏 JSON / 形态不对、JUnit 文件缺失 / 坏 XML 一律如实报错 exit 2；`--out` 父目录自动创建。

## 6. Demo v0.6 工具链（fde-v06：报告对比 / 首个失败即停与分片 / 清单体检 / 清单迁移 / Markdown 索引）

> 对应卡片：T-1580 / T-1581 / T-1582 / T-1583 / T-1584 / T-1585。
> `demo.json` 的 v1 / v2 字段约定与冒烟判定规则保持不变；不传 v0.6 新参数时，各脚本行为与 v0.5 完全一致。

### 6.1 `scripts/demo_report.py compare`：两次冒烟结果对比

    python scripts/demo_report.py compare --before old.json --after new.json [--format md|html] [--out FILE] [--json]

- 输入两次 `demo.smoke.all/v1` 汇总 JSON（也兼容单 demo 结果），输出新增失败 / 修复 / 新增 demo / 移除 demo 与总数 / 通过 / 失败变化；
- `--format md`（缺省）输出 Markdown 表格与四段清单；`--format html` 输出单文件离线 HTML（内联 CSS、无外链、无外部脚本、动态文本 HTML 转义）；`--out FILE` 写 UTF-8 LF；
- `--json` 输出 `schema: demo.report.compare/v1`：`{schema,before,after,delta,new_failures,fixed,added,removed,has_regression,format,out}`；
- 坏输入（缺文件 / 坏 JSON / 顶层非对象 / 形态不对 / 非法 format）stderr 报错 exit 2；`new_failures` 只统计原有 demo 由 `ok` 变失败，新增 demo 本身失败记入 `added`。

### 6.2 `scripts/demo_smoke.py --all`：`--fail-fast` / `--shard i/n`

    python scripts/demo_smoke.py --all --root <目录> [--fail-fast] [--shard i/n]
        [--jobs N] [--junit-xml FILE] [--filter SUBSTR] [--retries N] [--timeout S] [--json] [--out FILE]

- `--fail-fast`：首个失败（含重试后仍失败）后停止执行剩余 demo，汇总 JSON 附 `stopped_early`（真提前停为 `true`，全跑完为 `false`）；`--jobs` 下按批并发，失败批后不再调度后续批次；JUnit 只含已执行结果；
- `--shard i/n`：1-based 稳定排序分片（按扫描相对路径排序取 `idx % n == i-1`）；非法/越界参数（如 `0/2`、`3/2`、`1/0`、`a/b`）stderr `bad_args` exit 2；空分片 `total=0`、`ok=true`、exit 0；
- 与 `--jobs` / `--junit-xml` / `--filter`（先过滤后分片）/ `--retries` / `--timeout` 兼容；`--fail-fast` 与 `--shard` 仅用于 `--all`，单 demo 模式传入 exit 2。

### 6.3 `scripts/demo_lint.py --root examples [--strict] [--json]`：Demo 清单批量体检

    python scripts/demo_lint.py --root examples [--strict] [--json]

- 递归扫描 root 下所有 `demo.json`，输出 `demo.lint/v1`：`{schema,ok,checked,issues:[{demo,level,code,detail}]}`；
- 检查项：清单字段合法性 `manifest_invalid`、路径穿越 `path_traversal`（`expected_files` / `fixtures` / 本地 `screenshot` 的绝对路径、盘符、`..` 或逃出目录）、外链 `external_link`（`warn`）、缺 README `missing_readme`（error）、`expected_files` 缺失 `expected_file_missing`（error，支持通配）；
- `ok`：无 error 即 `true`；`--strict` 时有 `warn` 也判不 ok 并 exit 1；`--root` 不存在 exit 2。

### 6.4 `scripts/demo_manifest.py --migrate-v1`：v1 清单迁移到 v2

    python scripts/demo_manifest.py --migrate-v1 <demo.json> [--out FILE] [--dry-run] [--json]

- v1 清单升级 `schema_version: 2`，并据 demo 目录实际文件补 `expected_files`（递归排序，排除 `demo.json` / `README.md` / 隐藏项；不伪造 `screenshot`）；已有 `expected_files` 合并去重；
- 写前调用 `validate_manifest` 校验合法；已是 v2 幂等（不改写，`migrated=false`）；`--dry-run` 不写文件也不创建 `--out`；缺省原地覆盖，`--out FILE` 写指定文件，输出 UTF-8 LF；
- 坏输入（缺文件 / 坏 JSON / 必填字段缺失 / 参数冲突）stderr 报错 exit 2。

### 6.5 `scripts/demo_index.py --format md`：Markdown 索引表

    python scripts/demo_index.py --root <目录> --format md [--out FILE]

- 输出紧凑 Markdown 表格，列为 `name` / `dir` / `description` / `ok`；单元格内 `|` 转义为 `\|`，换行（`\r\n` / `\r` / `\n`）转成 `<br>`，空值占位 `-`；
- 既有 `--format json` / `--format csv` / 缺省 `markdown` 行为不变；`--out FILE` 写 UTF-8 LF；`--json` 与 `--format md` 冲突 exit 2。
