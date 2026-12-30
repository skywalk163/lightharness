# -*- coding: utf-8 -*-
"""T-0875：首启文案改述本仓版本 + 设置-模型「添加所选」不落盘。

用户报两件事：
1. 新机按 README 启动，首屏「预览版说明」仍写 DeepSeek Harness 0.2 预览；
2. 设置-模型添加自定义供应商，勾选模型后点「添加所选」没有任何效果。

本文件钉死：
1. 文案以 lightharness 自身版本表述，且版本号与 pyproject.toml 同源；
2. settings.js 的「添加所选」真正走提交链路，不再丢弃 picked；
3. 纯函数 组装提供商载荷 的字段与勾选模型逐项正确（node 驱动）；
4. C 线引导用例全量通过（含 4 条新增断言）。

反跑：把 onFetchAdopt 里的提交调用删掉 → 静态契约必须立红。
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUIDE = os.path.join(ROOT, "src", "设置引导.light")
GUIDE_TEST = os.path.join(ROOT, "examples", "test_设置引导.light")
SETTINGS_PAGE = os.path.join(ROOT, "src", "设置页.light")
SETTINGS_JS = os.path.join(ROOT, "webui", "settings.js")
NODE_TEST = os.path.join(ROOT, "tests", "settings_provider_adopt_node_test.js")
PYPROJECT = os.path.join(ROOT, "pyproject.toml")
RUNNER = os.path.join(ROOT, "运行.py")
WEB_ENTRY = os.path.join(ROOT, "examples", "运行Web服务器.light")


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _display_version():
    """pyproject 的 PEP 440 版本 → 界面展示写法（0.7.1rc1 → 0.7.1-rc1）。"""
    text = _read(PYPROJECT)
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    assert m, "pyproject.toml 缺 version 字段"
    raw = m.group(1)
    m2 = re.match(r"^(\d+\.\d+\.\d+)(?:rc(\d+))?$", raw)
    assert m2, "版本不是预期的 X.Y.Z[rcN] 形式: " + raw
    return m2.group(1) + ("-rc" + m2.group(2) if m2.group(2) else "")


# ---------------------------------------------------------------------
# 1. 首启文案 / 版本
# ---------------------------------------------------------------------
def test_首启文案讲本仓版本且不含上游0点2():
    version = _display_version()
    src = _read(GUIDE)
    assert "lightharness 是用「光明」中文编程语言复刻 DeepSeek Harness" in src
    assert ("目前的 " + version + " 版本仍处于预览阶段") in src, "正文版本号未跟 pyproject"
    assert "DeepSeek Harness 目前的 0.2 版本" not in src
    assert '返回 "' + version + '"' in src, "引导版本() 未跟 pyproject"


def test_设置关于行显示本仓版本():
    version = _display_version()
    src = _read(SETTINGS_PAGE)
    assert ('设 本仓版本 为 "' + version + '"') in src, "关于行版本未跟 pyproject"
    assert "0.2.0-lightmerge" not in src, "关于行仍是过期上游版本号"


def test_引导版本键随文案改版():
    version = _display_version()
    src = _read(GUIDE)
    assert '返回 "2026-09-28.1"' not in src, "仍沿用上游引导版本键，老用户看不到新说明"
    assert re.search(r'段落 引导版本\(\):\s*\n\s*返回 "' + re.escape(version) + r'"', src)


def test_C线引导用例全量通过():
    proc = subprocess.run(
        [sys.executable, "运行.py", os.path.join("examples", "test_设置引导.light")],
        cwd=ROOT, capture_output=True, text=True, timeout=300,
    )
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-2000:]
    assert "断言数=" in out, out[-1000:]


# ---------------------------------------------------------------------
# 2. 前端「添加所选」静态契约
# ---------------------------------------------------------------------
def _adopt_block(src):
    start = src.find("function onFetchAdopt(btn)")
    assert start >= 0, "缺 onFetchAdopt"
    end = src.find("\n  }\n", start)
    assert end > start, "onFetchAdopt 块边界异常"
    return src[start:end]


def _adopt_contract(src):
    """返回 (ok, 原因)；反跑用例复用同一判据。"""
    block = _adopt_block(src)
    if "picked" not in block:
        return False, "onFetchAdopt 未收集勾选模型"
    if "提交提供商(表单, picked)" not in block:
        return False, "onFetchAdopt 未把 picked 交给提交链路（点了等于没点）"
    if "onFetchClose();" in block:
        return False, "onFetchAdopt 仍在只关弹窗"
    if "暂存密钥" not in block:
        return False, "重渲染后拿不到密钥"
    if "function 提交提供商(表单, 模型表)" not in src:
        return False, "缺共用提交函数"
    if "models: 模型集" not in src:
        return False, "载荷未带勾选模型"
    if "function 组装提供商载荷(表单, 模型表)" not in src:
        return False, "缺纯函数 组装提供商载荷"
    if "组装提供商载荷: 组装提供商载荷" not in src:
        return False, "纯函数未导出，node 判据驱不动"
    if "模型页提供商行(model, ST.providers)" not in src:
        return False, "模型页仍读旧清单，新加供应商不显示"
    if 'ST.providersView["apiKey"]' in src or 'ST.providersView["密钥"]' in src:
        return False, "密钥被写进前端视图状态（应只走瞬态槽）"
    return True, ""


def test_添加所选真正提交():
    ok, why = _adopt_contract(_read(SETTINGS_JS))
    assert ok, why


def test_反跑_删掉提交调用契约立红():
    src = _read(SETTINGS_JS)
    line = "    提交提供商(表单, picked);\n"
    assert line in src, "反跑未生效：找不到提交调用"
    ok, why = _adopt_contract(src.replace(line, "", 1))
    assert not ok, "反跑失败：删掉提交调用后契约仍绿\n" + why


def test_获取模型后不丢ProviderID():
    src = _read(SETTINGS_JS)
    start = src.find("function onProviderFetch(btn)")
    end = src.find("function 提交提供商(", start)
    assert start >= 0 and end > start
    block = src[start:end]
    assert "保存提供商表单视图(表单)" in block, "发现前未回写 route/display，重渲染会清空 Provider ID"
    assert "暂存密钥 = 表单.key" in block, "发现前未暂存密钥，采纳时凭据会丢"


# ---------------------------------------------------------------------
# 3. node：载荷纯函数
# ---------------------------------------------------------------------
def test_载荷纯函数勾选即提交():
    proc = subprocess.run(["node", NODE_TEST], cwd=ROOT, capture_output=True, text=True, timeout=60)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-2000:]
    assert "OK " in out


def test_node语法():
    proc = subprocess.run(["node", "--check", SETTINGS_JS], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-2000:]


# ---------------------------------------------------------------------
# 4. 行为：引导版本值一变，已确认过的用户必须重新看到说明
# ---------------------------------------------------------------------
def _wait_port_file(path, proc, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            raise AssertionError("服务提前退出：\n" + out[-2000:])
        if os.path.exists(path):
            txt = open(path, "r", encoding="utf-8").read().strip()
            if txt.isdigit():
                return int(txt)
        time.sleep(0.2)
    raise AssertionError("等待端口文件超时：" + path)


def _get_onboarding(port):
    url = "http://127.0.0.1:%d/api/settings/onboarding?token=t0875" % port
    with urllib.request.urlopen(url, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def test_引导版本变更后重新提示(tmp_path):
    old_key = "2026-09-28.1"
    current = _display_version()
    assert old_key != current
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"引导_welcomeNoticeVersion": old_key}, ensure_ascii=False),
                        encoding="utf-8")
    port_file = tmp_path / "port.txt"
    env = dict(os.environ)
    env.update({
        "HARNESS_WEB_MOCK": "1",
        "HARNESS_WEB_NO_OPEN": "1",
        "HARNESS_WEB_TOKEN": "t0875",
        "HARNESS_ROOT": str(tmp_path),
        "HARNESS_PORT_FILE": str(port_file),
    })
    # cwd 用临时目录：隔离仓库根 .env（有密钥时凭据就绪会跳过 deepseek-official，
    #   本判据只测「版本键是否让 welcome 重现」，不该被 .env 影响）。
    proc = subprocess.Popen(
        [sys.executable, RUNNER, WEB_ENTRY],
        cwd=str(tmp_path), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        port = _wait_port_file(port_file, proc)
        first = _get_onboarding(port)
        assert first["当前步骤"] == "welcome-notice", "旧版本键不会重新提示：" + str(first.get("当前步骤"))
        settings.write_text(json.dumps({"引导_welcomeNoticeVersion": current}, ensure_ascii=False),
                            encoding="utf-8")
        second = _get_onboarding(port)
        assert second["当前步骤"] == "deepseek-official",             "当前版本已确认仍弹 welcome：" + str(second.get("当前步骤"))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
