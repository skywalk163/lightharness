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