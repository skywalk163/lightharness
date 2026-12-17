# lightharness CI 说明

## 概述

lightharness CI 负责在每次推送和 PR 时自动运行全量测试，确保光明语言实现的各模块不回归。

## 测试架构

```
.github/workflows/ci.yml    # GitHub Actions / gitcode 兼容
.gitea/workflows/ci.yml     # Gitea Actions（内网）
scripts/ci_test.py           # 统一测试入口（不依赖 CI 平台）
requirements.txt             # Python 依赖（pytest）
tests/test_回归.py           # pytest 参数化回归套件（遍历 examples/*.light）
```

## CI 流程

1. **检出代码**：lightharness 仓库
2. **检出编译器**：light（光明语言编译器），放到 `../light`（本地 Gitea CI 沿用历史目录名 `../light-merge`）
3. **检出插件生态**：lightplugin（含 `集成/生产挂载.light`），放到 `../lightplugin`，设 `LIGHTPLUGIN`
4. **设置 Python**：3.13（GitHub CI；本地 Gitea CI 用系统 python3 建 venv）
5. **安装依赖**：`python -m pip install --upgrade pip` + `python -m pip install -r requirements.txt`
   - 一律用 `python -m pip`，保证装进后面 `python -m pytest` 的**同一个解释器**（裸 `pip` 可能落到另一个 Python）
   - 含 pytest / pytest-xdist / pytest-timeout（`pytest.ini` 的 `--timeout=60 -n 4` 硬依赖），**版本钉死**：
     `pytest==9.1.1`、`pytest-xdist==3.8.0`、`pytest-timeout==2.4.0`（理由见下节）
   - 装完跑「插件能力探针」`python scripts/ci_test.py --check-plugins`，失败直接红
6. **运行测试**：`python scripts/ci_test.py`
   - 检查 LIGHT_MERGE / LIGHTPLUGIN 环境变量与标志物
   - 运行 pytest 全量回归（用例数随 `examples/*.light` 增长，以 `pytest --collect-only -q | wc -l` 为准）
   - 运行核心模块冒烟测试（会话/代理/工具/消息/流）
7. **上传日志**：失败时上传 tests/ 和 examples/ 为 artifact

## pytest 插件探针：为什么不再 `pytest --help | grep`（T-0893）

GitHub Actions run #286（commit `aca220a`）在「校验 pytest 插件能力」步骤红，注解写
`pytest-xdist 未安装`，但 xdist 其实装好了、也能用——**假红**。

根因是探针本身：旧写法用 `python -m pytest --help | grep -qE '^  -n '` 判 `-n` 是否存在。
CPython 3.13 起 argparse 的帮助格式把短/长选项合并：

| Python | `pytest --help` 里的那一行 |
|---|---|
| 3.12（旧格式） | `  -n numprocesses, --numprocesses=numprocesses` |
| 3.14（新格式，3.13+ 同族） | `  -n, --numprocesses numprocesses` |

`-n` 后面不再紧跟空格，`^  -n ` 匹配不到 → 判 xdist 未安装。同一环境里
`python -m pytest -q -n 2 --timeout=5 --dist loadscope` 实跑是通的。

现在的探针（`scripts/ci_test.py --check-plugins`）：

1. `import pytest / xdist / pytest_timeout` 三个包，失败原样打印 `traceback`；
2. `python -m pip show pytest pytest-xdist pytest-timeout` 打出现状（装在哪个解释器、什么版本）；
3. 在**仓库外**临时目录写一个最小用例，实跑 `-n 2 --timeout=5 --dist loadscope`，`rc=0` 才算过
   ——临时目录是为了避开本仓 `pytest.ini` 的 `addopts`，并清掉外部 `PYTEST_ADDOPTS`；
4. 任一步失败都给出「别再按 `--help` 里有没有 `-n` 判定」的提示，且**不允许** `|| true` 软化。

## 依赖版本为什么钉死

`pytest.ini` 的 `addopts = --timeout=60 -n 4 --dist loadscope` 让两个插件成为**硬依赖**：
缺任一个，pytest 启动就是 `unrecognized arguments`，一条用例都跑不起来。用 `>=` 下界时，
CI 每周装到「当周最新」，版本组合一变就红在与业务无关的装包/插件加载上。
`requirements.txt` 因此钉 `pytest==9.1.1` / `pytest-xdist==3.8.0` / `pytest-timeout==2.4.0`
（与 `scripts/同步0.86.py`、`scripts/同步0.82_LH.py` 的 pin 一致，并在 Python 3.12.13 与
3.14 干净 venv 双环境实测通过）。

## 关键依赖：light 编译器 + lightplugin 插件生态

lightharness 本身不包含光明语言编译器与插件生态，二者都是外部仓，缺一不可：
- **light**（编译器）：`运行.py` 通过 `LIGHT_MERGE` 定位；缺它所有 `.light` 用例无法解释执行。
- **lightplugin**（插件生态）：`src/总入口.light` 的 `从 生产挂载 导入 挂载全部插件` 是硬依赖；
  缺它 `test_r111_e2e.light` / `probe_r3_挂载对账.light` 等用例必红。CI 通过 `LIGHTPLUGIN` 定位。

CI 通过以下方式获取：

### GitHub Actions / gitcode

在仓库 Settings → Secrets and variables → Actions → Variables 中配置：

| 变量名 | 说明 | 示例 |
|---|---|---|
| `LIGHT_MERGE_REPO` | light 编译器仓库地址 | `https://gitcode.com/skywalk163/light.git` |
| `LIGHTPLUGIN_REPO` | lightplugin 插件生态仓库地址 | `https://gitcode.com/skywalk163/lightplugin.git` |

如果未配置，默认尝试 `https://gitcode.com/skywalk163/light.git`。

### Gitea Actions（内网）

默认从内网 `http://192.168.1.5:3000/skywalk/light.git` 检出，可通过 `LIGHT_MERGE_REPO` 变量覆盖。

## 本地运行 CI 测试

不需要 CI 平台，本地直接运行：

```bash
# Windows
set LIGHT_MERGE=G:\dswork\duan-light-merge\light-merge
python scripts\ci_test.py

# Linux / macOS
export LIGHT_MERGE=/path/to/light-merge
python scripts/ci_test.py
```

快速模式（仅 pytest，跳过冒烟测试）：

```bash
python scripts/ci_test.py --quick
```

## 单独运行测试

```bash
# 全量 pytest 回归
python -m pytest tests/ -q

# 按关键词过滤
python -m pytest tests/ -q -k 会话

# 单个光明用例
python 运行.py examples/test_代理.light
```

## 禁止裸文本批量替换 .light 源码（L-009）

**绝不**使用 PowerShell 的 `-replace`、sed、`string.Replace` 等「文本级」工具直接改写 `.light` 源码。
这类工具不感知光明词法，会把**注释行内嵌的 `导入 X` 等字样**也当作代码命中，插入换行后把注释尾巴劈成代码行，
产生「无法识别的语法元素」之类的**伪语法错误**，严重误导排查（缺陷账 L-009，工程层陷阱，非语言运行时缺陷）。

正确做法：批量改名 / 改串一律用工程层词法感知替换工具 `scripts/安全替换.py`。它会跳过整行注释与字符串字面量
（含三引号、跨行、f/r/b 前缀），只对真实代码区域做替换，并保留行首缩进：

```bash
# 1) 先 dry-run 看差异统计，确认命中/跳过符合预期（不写任何文件）
python scripts/安全替换.py examples/foo.light "旧串" "新串" --dry-run

# 2) 输出到副本（严禁 --out 覆盖输入源码；工具也会主动拒绝同路径写回）
python scripts/安全替换.py examples/foo.light "旧串" "新串" --out examples/foo_改.light

# 3) 内置自测（不依赖文件，验证「注释/字符串跳过、代码行替换并保留缩进」）
python scripts/安全替换.py --self-test
```

要点：
- 替换串可含换行；多行替换时续行会自动对齐到原行缩进，不会破坏代码块层级。
- 差异统计分别列出「命中替换」与「跳过（注释/字符串内）」次数，便于复核。
- 永远先输出到新文件，人工 review diff 后再决定是否替换原文件；`.light` 源码不得以任何文本工具原地改写。

## 新增测试用例

1. 在 `examples/` 下创建 `test_模块名.light`
2. 用 `断言` 验证，最后打印 `--- xxx测试通过 ---`
3. 确保退出码为 0（pytest 回归套件会自动收集）
4. 如果是预期失败的用例（未修复缺陷），在 `tests/test_回归.py` 的 `EXPECT_RED` 中登记

## 缺陷复现用例必须同时挂 `tests/`（R57 起的硬惯例）

> **只放 `examples/` 不算进全量门。**

背景（R54 的 test_L170.light 教训，G7）：light-merge 仓库的全量 pytest 只收集
`tests/`，`examples/*.light` 完全不被 pytest 收集——只把缺陷复现用例写到
examples/，门禁对它**零感知**，修复被回退/破坏时全量门不会红。

硬性要求（两个仓库同口径）：

1. 每个语言/编译器缺陷的复现用例，除了运行期自校验的 `.light`
   （examples/ 可留作人工复核载体），**必须同时**在 `tests/` 落一个 pytest 用例：
   - 编译器缺陷 → 挂 `light-merge/tests/`（被 0.82 全量门收集），
     参照 `tests/test_R57_L170回归.py`（源码内嵌 + run/product 双腿 + 运行时断言）；
   - 词法/切词行为 → token 层钉桩挂 `lightharness/tests/`，
     参照 `tests/test_R57_复现回归.py`（`Lexer(text, deterministic=True).tokenize()`
     直接断言 token 流）+ 运行层真跑 example 断 rc==0；
2. 用例必须能在**修复前**红、**修复后**绿（先取证报错原文，修复后作为钉桩）；
3. 钉桩需顺带断言修复不许破坏的既有语义（如 R26 的 21 个单字语句关键字
   词首必须切分、L-155 嵌入块吞并语义），红即报警。

## 平台说明

- CI 运行在 `ubuntu-latest`，光明编译器和 lightharness 均为跨平台 Python 实现
- 本地开发支持 Windows / Linux / macOS
- Windows 路径分隔符在 `运行.py` 中通过 `os.path` 自动处理

## Linux 0.86 远端门禁（R85 任务F，实测）

除 GitHub Actions（`ubuntu-latest`）外，本仓库还把 **0.86 内网 Linux 机（Ubuntu 24.04，Python 3.12.3，无 sudo）** 纳入跨平台实测门禁，用于发现 Windows / FreeBSD 0.82 之外的第三平台差异。相关脚本与基建：

| 脚本 | 作用 | 备注 |
|---|---|---|
| `scripts/同步0.86.py` | 0.86 接入：多账号探活、git tracked 树打包上传、`--with-git`、`probe` 环境探测、venv 建pytest 全家桶、`test-lm`/`test-lh` 远端门禁跑通 | 机器常量用 `--host` 参数化（默认 192.168.0.86），向后兼容 |
| `scripts/跨平台CLI验证_0.86.py` + `.sh` | 在 0.86 实测 CLI 命令面 version/help/dump-config/unknown | 复用 0.86 远端副本 |
| `scripts/多平台矩阵.py --host 192.168.0.86 --mode core` | 把核心用例矩阵门跑在 0.86（Linux）上，与 Windows 比对 rc 字典 | `--platform linux` / 推断：传了非 0.82 的 `--host` 即视为 Linux；0.82 行为不变 |

### 0.86 接入要点（踩坑固化，别踩回去）

- **无 sudo**：0.86 的 `ai` 账号无 sudo，因此**绝不装系统 Python**、不 `make install`、不碰全局配置；所有 pytest 依赖装在 `/tmp/r85-venv`（用户级 venv，`python3 -m venv` 已验证可用，无需 apt）。
- **没有 `python` 命令**：0.86 只有 `python3`。`同步0.86.py` 在 `/tmp/r85-shim` 建了 `python`/`python3` 垫片指向 venv，并把 venv/bin + shim 注入 `PATH`，因此即便用例内部裸调 `python` 也能命中。
- **凭据只在本机读 `.env`**（`SSH_USER_*`/`SSH_PASS_*`），按 AI→TRAE→WORKBUDDY→DUMATE 顺序探活首个连通账号；值不入档、不落日志、**不上传**（脚本不把 `.env` 打进 tarball）。
- **打包用 `git ls-files`**（tracked 树），天然不含 `.venv`/未跟踪 scratch；`--with-git` 时额外把 `.git` 一并带上，使依赖 `git archive HEAD` 的用例在 0.86 真正执行而非退化成 skip。
- **远端命令一律后台跑 + 轮询**（`nohup … &` + 定时 `tail`），全量 pytest 10~20 分钟不阻塞本机；切忌前台死等。

### 0.86 实测结论（数据见 `reports/R85_*` 与 `_taskF_R85_交付报告.md`）

- 0.86（Ubuntu 24.04 / Python 3.12.3）上 light-merge 与 lightharness 全量 pytest 均可跑通，venv 装 `pytest + pytest-xdist + pytest-timeout + psutil + antlr4-python3-runtime`。
- 与 Windows / FreeBSD 的差异主要在**平台语义**（如 socket 系列），纯编译/解释链路一致；具体对照表见 `docs/多平台差异清单.md` 的 R85 Linux 段。
- **沙箱**：0.86 未预装 `bwrap`/landlock 用户态工具且 ai 无 sudo，真后端不可用 → 按 fail-closed 记录（见交付报告批2）。


## 纯光明别名 `_light_<名>` 双布局门禁（`_light_re` 防回归）

背景：src 腿把 `从 re 导入 X` 编译为 `from _light_re import X`（`_PYTHON_LEG_PURE_LIGHT_ALIAS`）；
宿主自包含 `lightharness/stdlib` 不含编译器侧 `re.light`，需由 `stdlib/_light_import_hook.py` 的
`_alias_fallback_dirs()` 按 `$LIGHT_MERGE` / 已加载编译器模块 `__file__` / `_THIS_DIR` 窄兜底，
且不得把编译器 stdlib 并入 `search_paths` 影响宿主优先序。支持布局：`fetch-deps` 平铺（同级 `light`）、
开发机同级 `light-merge`、自定义 `LIGHT_MERGE` 路径。

CI/本地固定门禁：

```bash
pytest -q tests/unit/test_light_re_alias_fallback.py
# 期望：9 passed（覆盖 light / light-merge / 自定义目录名、模块路径反推、窄兜底不劫持普通模块、
# 宿主优先、同名 .py 非纯光明不接管、真实运行.py 片段 `从 re 导入` 与宿主纯光明 stdlib 回归）
```

新增/改写任何 `.light` 使用 `从 re 导入` 时，必须保证上述门禁为绿；不要在业务子卡里私自复制
`re.light` 到 `lightharness/stdlib` 或修改 `light-merge`。
