# ADR-4F：lightharness 发布链光明化（T-1880）

- 任务卡：T-1880（lightharness，high，series=light-indep）
- 依赖：T-1849（0G CLI/runner 兼容面）、T-1853（1D 独立压缩包与 M1）
- 状态：发布链契约与纯光明构建器核心（layout/matrix/prepare-layout/selftest）已实现并与过渡脚本对拍；
  `--build` 原生编译骨架已提供但真实构建及无 Python 构建机验收**未验证**（见 §5）。
- 过渡期基线：`scripts/build_native_release.py`（保留现有路径与行为，不删除）
- 光明化构建器：`scripts/build_native_release.light`
- 对拍报告：`reports/light_indep/4f_parity.json`

## 1. 发布链最小契约

以旧 `scripts/build_native_release.py` 为契约基线，抽取以下最小字段/行为，并在
`scripts/build_native_release.light` 用纯光明实现：

| 契约项 | 口径 |
| --- | --- |
| 布局校验 `--check` | 检查 `src/总入口.light`、`stdlib`、`.env.example` 及静态资源 `webui`、`profiles`、`agents`、`.env.example`、`docs/原生编译_门面适配规范.md`；输出 `missing/root/entry/native_entry/static_assets/runtime_dirs/env_file_present/env_policy/cli_args/health_endpoint/platforms/artifact_layout` |
| 四平台矩阵 `--matrix` | `windows-x64`(exe)、`linux-x64`、`darwin-arm64`、`darwin-x64`，artifact 命名 `lightharness-<os>-<arch>`，backend=`light-native`；`secrets_bundled=false`、`env_relative_to_artifact=true`、`runtime_dirs=[sessions,data]`、`health_endpoint=/api/health`、`cli_args=[--unsafe-allow-tools,--port,--host,--data-dir,--sessions-dir,--help]` |
| 准备发布目录 `--prepare-layout DIR` | 创建 `sessions/`、`data/`，写入 `native-release-manifest.json`（布局字段 + `out_dir` + `prepared_dirs`），与旧脚本同字段同值（绝对路径按 `<ROOT>/<OUTDIR>` 归一后逐字段一致） |
| 本地构建 `--build --out-dir DIR` | 骨架：校验布局 → 复制静态资源（跳过 `.env`/密钥文件：`.env`、`.env.* != .env.example`、`*.pem/.key/.p12/.pfx`、`id_rsa/id_ed25519`、`.git/__pycache__`）→ 调用独立 `light`（`--light-bin` / `LIGHT_BIN` / `LIGHT_INDEP_BIN`）：`light compile <entry> --backend llvm-typed --optimize O0 -o <artifact>`，通过 `LIGHT_PATH=native_stubs:src:stdlib` 提供搜索路径 → 写 `native-release-manifest.json`（schema `lightharness-native-release/1`，含产物字节数/SHA-256、静态资源详情、`secrets_bundled=false`） |
| 产物自检 `--selftest <artifact> [--manifest <json>]` | 计算产物 SHA-256/字节数；给清单时核对 `artifact_sha256` 与 `artifact_bytes` 一致 |
| 密钥与日志 | 不复制 `.env`/私钥/证书密钥文件；manifest 明确 `secrets_bundled=false`；错误输出不打印密钥环境变量值（仅输出命令/退出码/编译器错误摘要，日志脱敏遵循发布治理项） |
| 产物入口契约 | 从 `src/原生入口.light` 的 `产物入口模块 为 "<path>"` 解析，缺省 `examples/运行Web服务器.light` |

版本与 ABI 清单由 1D/1A/1B 的 `package_manifest.json`/`compiler_manifest.json` 管理；本发布链
manifest 记录平台、入口、产物哈希与静态资源，不伪造版本/ABI 字段。

## 2. 角色与迁移状态

- **`scripts/build_native_release.py`（过渡期正式脚本）**：构建机可用（Python + clang + mbedTLS
  开发包 + light-merge），继续产出正式发布物；**不得宣称为最终独立开发环境**。
- **`scripts/build_native_release.light`（光明化构建器）**：
  - 已实现并验证：`--check`、`--matrix`、`--prepare-layout`、`--selftest`；
  - 已提供骨架：`--build`（依赖 1D 独立 `light` 可执行，`--light-bin`/`LIGHT_BIN`），
    缺失独立 `light` 时返回明确错误，不伪报构建成功；
  - 不依赖 pip/PyPI，不导入 Python 模块；目标是在客户干净机上仅用独立 `light` +
    系统/私有工具链完成本地发布构建与自检。
- **远端发布**：不在本卡范围（后续卡）；当前只支持本地/离线发布。
- **签名/公证**：发布治理项，不在本卡强制完成。

## 3. 新旧构建器对拍（`reports/light_indep/4f_parity.json`）

对拍在相同仓库根下运行旧脚本与新光明构建器（通过宿主 `运行.py` 执行光明源码：

```bash
python 运行.py scripts/build_native_release.light -- --check --json
python 运行.py scripts/build_native_release.light -- --matrix --json
python 运行.py scripts/build_native_release.light -- --prepare-layout <dir> --json
python 运行.py scripts/build_native_release.light -- --build --out-dir <dir> --light-bin <独立 light>
python 运行.py scripts/build_native_release.light -- --selftest <artifact> --manifest <manifest>
```

已写入报告的对拍结论：

| 项 | 状态 | 证据 |
| --- | --- | --- |
| `--check` | passed | 旧/新 JSON 逐字段相等，归一化 SHA-256 一致 |
| `--matrix` | passed | 旧/新 JSON 逐字段相等，SHA-256 一致 |
| `--prepare-layout` 清单 | passed | 清单字段集合与值归一化（`root`/`out_dir`/`prepared_dirs` 路径替换为占位符）后逐字段相等，归一化 SHA-256 一致 |
| `--build` 产物布局/清单/产物 SHA-256 | **未验证** | 缺 1D 独立 `light` 可执行与旧脚本所需 `LIGHT_MERGE`（含 `clang_ir_compat_flags`），本机未执行真实编译对拍；报告明确 `artifact_sha256_old=null`、`artifact_sha256_light=null` |

测试 `tests/test_light_indep_4f.py` 会重新跑已实现项对拍并校验报告结构/状态，不把未验证项写成通过。

## 4. 无 Python 构建机口径

目标口径（ADR-1D/M4）：客户干净机不装 Python、不装系统 clang，仅解压 1D 独立 `light` 包，
用 `build_native_release.light` 的 `--build` 调用包内独立 `light` 与私有工具链产出本地发布物，
再 `--selftest` 核对产物 SHA-256 与清单。

当前证据：

- 光明构建器源码无 Python 导入/子进程 Python 调用；`--build` 只调用外部独立 `light` 可执行与
  `sha256sum`/`openssl`/`date` 等系统工具；
- 但本机测试均通过宿主 `运行.py`（内部仍为 Python 宿主）执行光明源码，且未在无 Python 干净机
  实际跑通 `--build`/`--selftest`；因此**无 Python 构建机验收状态：未验证**，需在 M4（T-1879）
  干净机环境完成，不能以本卡宿主测试冒充。

## 5. 未验证 / 降级 / 剩余风险

1. **真实原生构建对拍未验证**：本机无可用 1D 独立 `light`，旧脚本也缺 `LIGHT_MERGE` 环境；
   `--build` 骨架仅通过“缺失 `--light-bin` 必须明确报错”测试，不宣称已产出或哈希一致。
2. **无 Python 干净机未验证**：见 §4；需 M4a 环境补齐独立 `light` 与工具链后复跑。
3. **纯光明资源复制按文本读写**：当前静态资产均为文本/JSON/MD；若后续引入二进制静态资源，
   需补二进制复制或调用系统 `cp`/`xcopy`。
4. **产物哈希工具依赖系统命令**：`文件SHA256` 优先 `sha256sum`，其次 `openssl dgst -sha256`；
   若干净机两者皆无则返回空并明确报错（不自造哈希）。
5. **远端发布/签名/公证未实现**：按计划属后续发布治理项。
6. 旧 `build_native_release.py` 未改动，现有路径与参数保持可用；本卡未修改 0G 预算外文件。
