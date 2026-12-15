# -*- coding: utf-8 -*-
"""T-0893：CI 依赖安装链路与 pytest 插件能力探针的静态 + 行为判据。

背景：GitHub Actions run #286（commit aca220a）在「校验 pytest 插件能力」这一步红，
注解写的是 `pytest-xdist 未安装`，但实际 xdist 已安装且可用——真因是探针用
`pytest --help | grep -qE '^  -n '` 做文本匹配，而 CPython 3.13+ 的 argparse 把
短/长选项合并成 `  -n, --numprocesses numprocesses`（3.12 是
`  -n numprocesses, --numprocesses=numprocesses`），`-n` 后不再紧跟空格 → 假红。

本文件锁死三件事：
  1. 两个 workflow 都用 `python -m pip`（同一解释器）安装，且探针走能力验证；
  2. requirements.txt 三个 pytest 插件钉死版本（不用 >= 下界）；
  3. ci_test.py --check-plugins 真的会 import 三包并在仓库外实跑 -n 2。
改回旧写法（裸 pip / help+grep / 删 pin）任一条，本文件立刻红。
"""
import os
import re
import subprocess
import sys

import pytest

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GH = os.path.join(ROOT, ".github", "workflows", "ci.yml")
GITEA = os.path.join(ROOT, ".gitea", "workflows", "ci.yml")
REQ = os.path.join(ROOT, "requirements.txt")
CI_TEST = os.path.join(ROOT, "scripts", "ci_test.py")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _strip_comments_yaml(text):
    """去掉整行注释，避免注释里提到旧写法被误判（也避免注释替代码兜底）。"""
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


@pytest.mark.parametrize("path", [GH, GITEA])
def test_workflow_用同解释器安装依赖(path):
    text = _strip_comments_yaml(_read(path))
    assert "python -m pip install --upgrade pip" in text, f"{path}: 应先升级 pip（同解释器）"
    assert "python -m pip install -r requirements.txt" in text, f"{path}: 必须用 python -m pip 装 requirements"
    # 裸 pip 会落到 PATH 上另一个 Python（历史坑），不允许出现
    assert not re.search(r"^\s*pip install -r requirements\.txt", text, re.M), \
        f"{path}: 不允许裸 `pip install -r requirements.txt`"


@pytest.mark.parametrize("path", [GH, GITEA])
def test_workflow_探针走能力验证而非help文本匹配(path):
    text = _strip_comments_yaml(_read(path))
    assert "python scripts/ci_test.py --check-plugins" in text, \
        f"{path}: 插件探针必须调用 scripts/ci_test.py --check-plugins"
    # 旧写法：依赖 argparse 帮助文本格式
    assert "pytest --help" not in text, f"{path}: 不允许再用 `pytest --help` 做能力判定"
    assert not re.search(r"grep\s+-qE?\s+['\"]\^  -n ", text), \
        f"{path}: 旧探针 `grep -qE '^  -n '` 会在 Python 3.13+ 假红"
    # 不允许软化探针
    assert "continue-on-error" not in text, f"{path}: 不允许 continue-on-error 软化门禁"
    assert not re.search(r"check-plugins[^\n]*\|\|\s*true", text), \
        f"{path}: 不允许 `|| true` 软化插件探针"


def test_两个workflow都同步改了():
    gh = _strip_comments_yaml(_read(GH))
    gitea = _strip_comments_yaml(_read(GITEA))
    for text, name in ((gh, "github"), (gitea, "gitea")):
        assert "--check-plugins" in text, f"{name} workflow 未同步探针"
        assert "python -m pip install -r requirements.txt" in text, f"{name} workflow 未同步安装口径"


def test_requirements_三个插件钉死版本():
    text = _read(REQ)
    pinned = {
        "pytest": "9.1.1",
        "pytest-xdist": "3.8.0",
        "pytest-timeout": "2.4.0",
    }
    for name, version in pinned.items():
        assert re.search(rf"^{re.escape(name)}=={re.escape(version)}\s*$", text, re.M), \
            f"requirements.txt 必须钉 {name}=={version}"
        assert not re.search(rf"^{re.escape(name)}>=", text, re.M), \
            f"requirements.txt 不允许对 {name} 使用 >= 下界"


def test_ci_test_探针实现包含import与真实运行():
    text = _read(CI_TEST)
    assert "--check-plugins" in text
    assert "PLUGIN_MODULES" in text
    for mod in ("pytest", "xdist", "pytest_timeout"):
        assert mod in text, f"探针必须显式 import {mod}"
    assert '"--timeout=5"' in text or "--timeout=5" in text, "探针必须实跑 --timeout"
    assert '"-n", "2"' in text, "探针必须实跑 -n 2"
    assert "--dist" in text and "loadscope" in text, "探针必须实跑 --dist loadscope"
    assert "tempfile.mkdtemp" in text, "探针必须在仓库外临时目录跑，避免被本仓 pytest.ini 污染"
    assert "PYTEST_ADDOPTS" in text, "探针应清掉外部 PYTEST_ADDOPTS"
    # 失败必须带诊断，不能只喊「未安装」
    assert "traceback.format_exc()" in text
    assert '"show", "pytest", "pytest-xdist", "pytest-timeout"' in text


# 该用例会在子进程里再起 pytest -n 2（探针实测）。全量 -n 4 并发时机器被占满，
#   探针本身可能超过 pytest.ini 的 60s 硬超时 → 被 timeout 插件杀掉并留下 teardown error。
#   这里只放宽**本用例**的预算，探针内部的 180s subprocess 上限与判据强度都不动。
@pytest.mark.timeout(240)
def test_ci_test_探针在本环境真实通过():
    """真跑一次 --check-plugins：证明探针本身可用（而不是静态摆设）。"""
    r = subprocess.run(
        [sys.executable, os.path.join("scripts", "ci_test.py"), "--check-plugins"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=180,
    )
    out = (r.stdout or "") + (r.stderr or "")
    assert r.returncode == 0, f"探针失败（rc={r.returncode}）：\n{out[-3000:]}"
    assert "实跑探针通过" in out, out[-2000:]
    for mod in ("pytest", "xdist", "pytest_timeout"):
        assert f"import {mod} OK" in out, f"探针未验证 import {mod}：\n{out[-2000:]}"