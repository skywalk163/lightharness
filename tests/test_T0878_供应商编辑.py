# -*- coding: utf-8 -*-
"""T-0878：自定义供应商「编辑」卡不能是空壳。

用户报：添加自定义供应商并勾选模型后，点「编辑」看不到供应商信息，也看不到加入的模型。

钉死四件事：
1. D 线 GET /api/settings/providers 的每一行带 baseURL / api / 模型；
2. 编辑卡按该 provider 自己的值渲染（地址、协议 selected、模型列表），自定义行不回退全局模型；
3. 保存自定义 provider 走 POST /api/settings/providers（编辑: true），同 route 可更新；
   默认添加重复 route 仍 400（T-0638 语义不回退）；
4. 行上的「编辑」按钮有 handler，会展开相邻 <details>。
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS_JS = os.path.join(ROOT, "webui", "settings.js")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")
CATALOG_LIGHT = os.path.join(ROOT, "src", "模型目录.light")
RUNNER = os.path.join(ROOT, "运行.py")
WEB_ENTRY = os.path.join(ROOT, "examples", "运行Web服务器.light")
NODE_TEST = os.path.join(ROOT, "tests", "settings_provider_edit_node_test.js")

SECRET = "sk-t0878-secret"


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------------------
# 1. 静态契约
# ---------------------------------------------------------------------
def _edit_contract(src):
    if "function 提供商模型行(p, model)" not in src:
        return False, "缺 提供商模型行()"
    if 'p["baseURL"]' not in src:
        return False, "编辑卡 API 地址没有用 provider 的 baseURL"
    if '(p["api"] === o["值"])' not in src:
        return False, "编辑卡协议没有按 provider 的 api 选中"
    if "function 保存供应商编辑(details, route)" not in src:
        return False, "缺按供应商保存的实现"
    if "\n      编辑: true,\n" not in src:
        return False, "保存载荷没有 编辑: true（会被重复 route 判 400）"
    if 'api("POST", "/api/settings/providers", payload)' not in src:
        return False, "编辑保存没有走 providers 写入端点"
    if 'settings-model-edit-btn' not in src or "nextElementSibling" not in src:
        return False, "行上的「编辑」按钮没有展开逻辑"
    return True, ""


def test_静态_编辑卡按供应商渲染():
    ok, why = _edit_contract(_read(SETTINGS_JS))
    assert ok, why


def test_反跑_去掉编辑标志契约立红():
    src = _read(SETTINGS_JS)
    line = "      编辑: true,\n"
    assert line in src, "反跑未生效：找不到 编辑: true"
    ok, why = _edit_contract(src.replace(line, "", 1))
    assert not ok, "反跑失败：去掉 编辑: true 后契约仍绿\n" + why


def test_静态_服务端行带详情与编辑放行():
    web = _read(WEB_LIGHT)
    for needle in ('字典设置(条目, "baseURL"', '字典设置(条目, "api"', '字典设置(条目, "模型"'):
        assert needle in web, "GET providers 缺 " + needle
    assert "提供商不存在: " in web, "编辑不存在的 provider 没有明确 400"
    cat = _read(CATALOG_LIGHT)
    for needle in ('行["baseURL"]', '行["api"]', '行["模型"]'):
        assert needle in cat, "合并提供商目录行缺 " + needle


def test_node_自定义模型不回退全局():
    proc = subprocess.run(["node", NODE_TEST], cwd=ROOT, capture_output=True, text=True, timeout=60)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-2000:]
    assert "OK " in out


# ---------------------------------------------------------------------
# 2. 真服务：GET 详情 / 编辑同 route / 重复 route 仍 400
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


def _get(port, path):
    sep = "&" if "?" in path else "?"
    url = "http://127.0.0.1:%d%s%stoken=t0878" % (port, path, sep)
    with urllib.request.urlopen(url, timeout=15) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _post(port, path, obj):
    url = "http://127.0.0.1:%d%s%s" % (port, path, "?token=t0878")
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_真服务_编辑卡所需字段齐全且可更新(tmp_path):
    port_file = tmp_path / "port.txt"
    env = dict(os.environ)
    env.update({
        "HARNESS_WEB_MOCK": "1",
        "HARNESS_WEB_NO_OPEN": "1",
        "HARNESS_WEB_TOKEN": "t0878",
        "HARNESS_ROOT": str(tmp_path),
        "HARNESS_PORT_FILE": str(port_file),
    })
    proc = subprocess.Popen(
        [sys.executable, RUNNER, WEB_ENTRY],
        cwd=str(tmp_path), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        port = _wait_port_file(port_file, proc)
        add = {
            "provider": "my-custom", "baseURL": "http://127.0.0.1:18082/v1",
            "api": "openai-completions", "apiKey": SECRET, "显示名": "T0878 供应商",
            "models": ["mock-alpha", "mock-beta"], "设为当前": False,
        }
        status, body = _post(port, "/api/settings/providers", add)
        assert status == 200, body

        status, page = _get(port, "/api/settings/providers")
        assert status == 200
        row = {r["provider"]: r for r in page["提供商行"]}["my-custom"]
        assert row["baseURL"] == add["baseURL"], "GET 行没有 baseURL：" + str(row)
        assert row["api"] == add["api"], "GET 行没有 api：" + str(row)
        assert row["模型"] == ["mock-alpha", "mock-beta"], "GET 行没有模型：" + str(row)

        edit = dict(add)
        edit.update({"models": ["mock-beta"], "显示名": "T0878 改过", "编辑": True})
        status, body = _post(port, "/api/settings/providers", edit)
        assert status == 200, body
        status, page = _get(port, "/api/settings/providers")
        row = {r["provider"]: r for r in page["提供商行"]}["my-custom"]
        assert row["模型"] == ["mock-beta"], "编辑后模型未更新：" + str(row)
        assert row["显示名"] == "T0878 改过", "编辑后显示名未更新：" + str(row)

        status, body = _post(port, "/api/settings/providers", add)
        assert status == 400, "默认添加重复 route 必须 400，实际 " + str(status)
        assert "已有提供商使用了这个 ID" in json.dumps(body, ensure_ascii=False)

        status, body = _post(port, "/api/settings/providers",
                             {"provider": "not-exist", "baseURL": "http://x/v1", "编辑": True})
        assert status == 400 and "提供商不存在" in json.dumps(body, ensure_ascii=False), body

        status, body = _post(port, "/api/settings/providers",
                             {"provider": "deepseek-official", "baseURL": "http://x/v1", "编辑": True})
        assert status == 400 and "内置提供商" in json.dumps(body, ensure_ascii=False), body
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
