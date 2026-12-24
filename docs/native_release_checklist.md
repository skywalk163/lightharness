# 原生发布检查清单与配置兼容（T-0939）

## 1. 产物与签名

- [ ] 四平台产物齐备：`windows-x64`、`linux-x64`、`darwin-arm64`、`darwin-x64`（见 `docs/native_phase3_distribution.md`）；
- [ ] Windows：PE 签名（代码签名证书，SHA-256 + 时间戳）；未签名时发布说明必须显式标注“未签名”；
- [ ] macOS：`codesign` 签名 + `notarytool` 公证 + `stapler` 装订；无签名/公证身份时不得伪报已签名；
- [ ] Linux：提供 SHA-256 校验和，按需提供 GPG 分离签名；
- [ ] 每个平台产物附带 SHA-256 摘要并写入发布清单 `native-release-manifest.json`；
- [ ] 构建机 ABI 基线：Windows x64 / Linux glibc≥2.28（x64）/ macOS arm64+x64（最低系统版本随构建机登记）；
  交叉编译不具备条件时在对应平台原生构建机出包；
- [ ] 产物目录包含 `webui/`、`profiles/`、`agents/`、门面规范文档与 `.env.example`，且不含 `.env`；
- [ ] `sessions/`、`data/` 首次启动自建（或 `--prepare-layout` 预建）。

## 2. 配置版本迁移

- 配置文件带 `version` 字段；读取旧版本时按迁移函数升级到当前版本，迁移前备份原文件（`.bak`）；
- 未知/未来版本必须拒绝启动并给出明确错误，不静默忽略；
- `.env` 相对可执行文件所在目录读取，不读取当前工作目录的意外副本；
- 配置迁移只做结构升级，不把 key 写入配置文件或迁移日志。

## 3. 密钥与日志脱敏

- API key **只能来自环境变量**：`OPENAI_API_KEY`、`ANTHROPIC_API_KEY`、`LIGHTHARNESS_API_KEY`；
  禁止写进源码、产物、`.env` 样例、日志、发布说明；
- 日志与错误输出必须经过脱敏：`sk-*`、`sk-ant-*`、`ghp_*`、`Bearer *`、`x-api-key`、
  `*_API_KEY=*` 一律替换为 `[REDACTED]`；
- 仓库提供 `scripts/ci/check_log_redaction.py`，CI 与发布前必须运行：
  - `python scripts/ci/check_log_redaction.py --self-test`
  - `python scripts/ci/check_log_redaction.py --file <日志文件>`（发现泄露退出 1）；
- 发布说明与截图不得包含真实 key、token、完整请求头。

## 4. 发布前检查步骤

1. 运行 `python scripts/build_native_release.py --check --json`，确认 `ok=true`；
2. 运行 `python scripts/ci/check_log_redaction.py --self-test` 通过；
3. 对候选日志/诊断文件执行脱敏检查，零命中方可发布；
4. 运行批 D 边界验证与发布兼容门禁：
   - `tests/unit/test_native_batchD_boundaries.py`
   - `tests/unit/test_native_release_compat.py`
5. 在发布说明中如实登记未验证项（例如当前无 API key 时的真实 LLM API 验收、未签名平台）。

## 5. 当前状态

本清单为流程与门禁文档；真实签名/公证需各平台证书与构建机执行，当前环境不伪报已签名。

## 6. T-1252 签核记录（2026-12-24）

- 四平台构建产物均已真实产出并通过 SHA-256/manifest 核对（详见 `docs/native_release_notes.md`
  第 1 节与各平台 `native_build_*.md`），但**未发布**；
- Windows Authenticode：**blocked**（无代码签名证书/signtool，未签名）；
- macOS `codesign` + `notarytool` + `stapler`：**blocked**（`security find-identity -v -p codesigning`
  为 `0 valid identities found`，产物未签名、未公证）；
- Linux：**SHA-256 已记录，GPG 分离签名 pending（未提供）**；Linux 产物在 FreeBSD Linux
  兼容层构建，待独立 Linux 内核实机复跑；
- 真实 LLM API 验收：**pending**（本次环境无 `DEEPSEEK_API_KEY` / `HARNESS_API_KEY` /
  `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `LIGHTHARNESS_API_KEY`，无 `.env`），不伪造结果；
- 发布前门禁实测：`python scripts/build_native_release.py --check --json` 返回 `ok=true`；
  `python scripts/ci/check_log_redaction.py --self-test` 输出 `OK`；
- 阻断：四平台原生 Web E2E 仍被运行时缺陷阻断（T-1253 跟踪），修复并补齐签名/公证与真实
  API 验收后重新签核；在此之前状态保持 `blocked`，不得对外称已发布。
## 7. T-1260 换机复测与签核记录（2026-12-24）

- 复测范围：T-1260 在 Windows 10 x64 实机重新构建 `lightharness-windows-x64.exe`
  （37058560 B，sha256 `e5dc92968cea7d85567d97bd2a222aa8a7ef18fdd485be655b1a75044bf60350`），
  并完成三轮 `HARNESS_WEB_MOCK=1` 原生 Web E2E（`/api/health` 200、webui 首页 200、
  mock 流式含 `[DONE]`、非流式 200、自然退出 RC=0）；最小环境须保留 `OS=Windows_NT`；
- T-1275 后续修复（2026-12-24）：重新构建 `lightharness-windows-x64.exe`
  （37518848 B，sha256 `55c2a2f0dc45fc3622511b95c15c445d060054898a0b90018bd0a90340d90c27`，T-1275 最终产物；
  前一版 37516800 B / `33e8f769...` 为同卡中间构建），
  修复 5.2 `artifact_dir` 父目录、5.3 `sessions/web_*.jsonl` 0 字节、5.4 启动 ~10~11s `ps` 延迟；
  实测证据与验证输出见 `docs/native_build_windows.md` §8；签名/公证/真实 LLM API 仍 blocked/pending；
- Linux x64：T-1260 旧产物（36197832 B，sha256 `a50da3fcc9f09328dfaef9a1d0c3ebefe75cf6815939a6ab8b88063d357a5fc6`）
  在真实 Linux 内核（云主机 Ubuntu 22.04 / Linux 6.6.95）与 FreeBSD Linux 兼容层复跑，进程写出
  端口文件后约 0.07 秒（无请求）或首批请求后 **SIGSEGV RC=-11** 退出（T-1274 定位根因为 light
  编译器 codegen 在 `尝试` 块内 `返回` 不发射 `dv_try_pop` 的 try 栈泄漏，try 栈深度累积到 15 后
  `dv_try_push()` 返回 NULL / `setjmp(NULL)`；原猜测的 `新建选择器()/探测就绪()` 只是崩溃点）；
- Linux x64 修复后复测（T-1279 已合入 light main `ced4c2c42`，T-1275 同分支合入）：新产物
  `lightharness-linux-x64`（36296568 B，sha256
  `f79dba922d71d811bcc13400c4549c7a6ffc520256e0eac3adfbeefa18de566d`）在 fb98 Linux 兼容层
  `--help` / `--cli version` 通过，Web mock E2E 通过（`/api/health` 200、webui 首页 200、流式含
  `[DONE]`、非流式 200、自然退出 RC=0），sessions 落盘非空（`_index.json` 191 B、`web_*.jsonl`
  235 B）；发布仍 blocked（未签名/真实 LLM API pending）；
- macOS x64 依 T-1253 记录（36021264 B，sha256
  `85f71438bd7ecfeb7acf9a1e892e185a5d84cd65ba981c72773dfa4279ff276f`）已通过 Web mock E2E；
  darwin-arm64（29102486 B）仍待 arm64 实机，**不把 arm64 实机作为 T-1260 硬前置**；
- 签名/公证：Windows Authenticode **blocked**（无证书，未签名）；macOS codesign +
  notarytool + stapler **blocked**（`0 valid identities found`，未签名/未公证）；Linux
  SHA-256 已记录、GPG 分离签名 pending（未提供）；
- 真实 LLM API 验收：**pending**（无 `DEEPSEEK_API_KEY` / `HARNESS_API_KEY` /
  `OPENAI_API_KEY` 等 key，无 `.env`），不伪造；mock E2E 不等同真实 API 验收；
- 发布前门禁：`python -m pytest -q tests/unit/test_native_release_signoff.py` 与
  `python scripts/build_native_release.py --check --json`（`ok=true`）执行通过；
- 结论：**未发布**。四平台 `release=blocked` 保持；Linux 原生 try 栈泄漏崩溃（T-1274 定位，
  light T-1279 已修复）已解除，待各平台签名/公证和真实 LLM API 验收后重新签核，不伪造已签名、
  已公证、已发布状态。
