# -*- coding: utf-8 -*-
"""T-0639：设置页「降级项」只列真实缺口，且每条都能说清用户看得见的影响。

背景：src/设置生效.light 旧注释断言三项都无消费点，但 developerTools 已在
web服务器.light:2378-2381 / :2527-2530 与 settings.js:587/:624 真实生效（决定
Agent预设页开发者工具值、决定「设为新任务默认」按钮是否 disable）。本卡只让
文案与现实一致：把它移出降级项，另外两条真缺口改成「设置已保存、界面暂无效果」。

T-1796 更新：工作步骤展示（transcriptView）已真生效，移出降级项。
T-1797 最终口径：性能与用量（performanceUsage）也已真生效（app.js 展示分层），
未落地能力 清空为 []；降级项 允许空数组（不再用占位项充数），只在语言/权限回落时非空。

判据：
  a. 未落地能力 不含 代码工作工具；
  b. 清单为最终真值 []（不许把已生效的留着，也不许未经核实新增条目）；
  c. node 实跑 SettingsApply.降级提示：不再出现「暂未落地」；默认空降级项返回 ""；
     未知项仍有兜底；语言/权限特例分支保留；两项旧「暂无效果」文案不再命中；
  d. 反跑：把 代码工作工具 加回清单 → a 立红；加回 性能与用量 → b 立红；
  e. 真端点 GET /api/settings/effective 的 降级项 == []。
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")
EFFECTIVE_LIGHT = os.path.join(ROOT, "src", "设置生效.light")
SETTINGS_JS = os.path.join(ROOT, "webui", "settings.js")

pytestmark = pytest.mark.timeout(180)


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _未落地能力(src):
    m = re.search(r"^设 未落地能力 为 (\[[^\n]*\])\s*$", src, re.M)
    assert m, "找不到 `设 未落地能力 为 [...]` 这一行"
    val = ast.literal_eval(m.group(1))
    assert isinstance(val, list), "未落地能力 必须是列表字面量"
    return val


# ---------------------------------------------------------------------
# a / b / c / d
# ---------------------------------------------------------------------
def test_a_未落地能力不含代码工作工具():
    vals = _未落地能力(_read(EFFECTIVE_LIGHT))
    assert "代码工作工具" not in vals, \
        "代码工作工具已有消费点（预设页开发者工具值 + 设为新任务默认放行），不该列为降级项"


def test_b_当前真缺口为空():
    vals = _未落地能力(_read(EFFECTIVE_LIGHT))
    assert vals == [], \
        "未落地能力应恰为最终真值 []（全部三项均已生效）: " + str(vals)


def test_c_兜底文案说清界面影响():
    script = r'''
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[1], 'utf8');
vm.runInThisContext(src, { filename: 'settings.js' });
const fn = globalThis.SettingsApply && globalThis.SettingsApply.降级提示;
if (typeof fn !== 'function') throw new Error('SettingsApply.降级提示 未导出');
const empty = fn({ '降级项': [] });
const noarg = fn({});
const special = fn({ '降级项': ['语言', '权限'] });
const unknown = fn({ '降级项': ['未知项'] });
console.log('EMPTY=' + empty);
console.log('NOARG=' + noarg);
console.log('SPECIAL=' + special);
console.log('UNKNOWN=' + unknown);
'''
    p = subprocess.run(["node", "-e", script, SETTINGS_JS], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60)
    out = (p.stdout or "") + (p.stderr or "")
    assert p.returncode == 0, "node 实跑降级提示失败\n" + out[-2000:]
    empty_line = next((ln for ln in out.splitlines() if ln.startswith("EMPTY=")), "")
    noarg_line = next((ln for ln in out.splitlines() if ln.startswith("NOARG=")), "")
    special_line = next((ln for ln in out.splitlines() if ln.startswith("SPECIAL=")), "")
    unknown_line = next((ln for ln in out.splitlines() if ln.startswith("UNKNOWN=")), "")
    assert empty_line == "EMPTY=", "默认空降级项不该再产任何提示: " + empty_line
    assert noarg_line == "NOARG=", "缺 降级项 键不该产提示: " + noarg_line
    assert "暂未落地" not in unknown_line, "兜底文案仍在说「暂未落地」: " + unknown_line
    assert "暂无效果" in unknown_line and "未知项" in unknown_line, \
        "未知降级项兜底分支丢了: " + unknown_line
    assert "工具调用细节" not in unknown_line and "展示详细程度" not in unknown_line, \
        "已生效项的旧「暂无效果」文案还在界面影响表里: " + unknown_line
    assert special_line == \
        "SPECIAL=英文文案未接入（降级项）；权限预设为自定义档，按默认档位回落（降级项）", \
        "语言 / 权限 两个既有特例分支被改了: " + special_line


def test_d_反跑_把旧缺口加回清单必须判红():
    src = _read(EFFECTIVE_LIGHT)
    old = '设 未落地能力 为 []'
    assert old in src, "反跑未生效：找不到预期的当前清单"
    mutated = src.replace(old, '设 未落地能力 为 ["代码工作工具"]', 1)
    vals = _未落地能力(mutated)
    assert "代码工作工具" in vals, "反跑失败：加回 代码工作工具 后 a 仍绿（判据假绿）"
    mutated2 = src.replace(old, '设 未落地能力 为 ["性能与用量"]', 1)
    assert _未落地能力(mutated2) != [], "反跑失败：加回 性能与用量 后 b 仍绿（判据假绿）"


# ---------------------------------------------------------------------
# e：真端点 /api/settings/effective
# ---------------------------------------------------------------------
_EFFECTIVE_PROBE = r'''
从 web服务器 导入 全局服务, 路由处理器
从 总入口 导入 组装注册表
从 文件系统 导入 路径连接
从 字符串处理 导入 编码

异步 段落 主测试:
  # 只装配服务（不调模型、不启处理循环），走真路由分派拿 /api/settings/effective 响应
  设 基 为 当前目录()
  全局服务.配置(空, 组装注册表(), 路径连接(基, "t0639_root"), 5.0, "", [])
  设 请求 为 ["方法": "GET", "路径": "/api/settings/effective", "头": {}, "体": 编码("")]
  设 响应 为 等待 路由处理器(请求)
  打印("EFF_STATUS=" + 转字符串(响应["状态"]))
  打印("EFF_BODY=" + 转字符串(响应["体"]))
  全局服务.停止()
异步 运行 主测试()
'''


def _run_effective_probe():
    wd = tempfile.mkdtemp(prefix="t0639_")
    lf = os.path.join(wd, "t0639_effective.light")
    with open(lf, "w", encoding="utf-8") as fh:
        fh.write(_EFFECTIVE_PROBE)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["HARNESS_PY"] = sys.executable
    try:
        p = subprocess.run([sys.executable, RUNNER, lf], cwd=wd, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=170)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def test_e_真端点默认降级项为空数组():
    rc, out = _run_effective_probe()
    assert rc == 0, "端点探针失败 rc=%s\n%s" % (rc, out[-3000:])
    status = next((ln.split("=", 1)[1] for ln in out.splitlines()
                   if ln.startswith("EFF_STATUS=")), "")
    body = next((ln.split("=", 1)[1] for ln in out.splitlines()
                 if ln.startswith("EFF_BODY=")), "")
    assert status == "200", "GET /api/settings/effective 状态应为 200: " + status + "\n" + out[-2000:]
    eff = json.loads(body)
    assert eff["降级项"] == [], \
        "真端点默认降级项应为空数组: " + json.dumps(eff["降级项"], ensure_ascii=False)
    assert "代码工作工具" not in eff["降级项"]
    assert "工作步骤展示" not in eff["降级项"]
    assert "性能与用量" not in eff["降级项"]
