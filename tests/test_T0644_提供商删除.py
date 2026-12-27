# -*- coding: utf-8 -*-
"""T-0644：「删除模型提供商」整条链路的判据（可验证的持久化删除）。

四层全接：① GET 的 可删除 真值判定；② 服务端 DELETE 端点；③ providers.json 真删落盘；
④ 前端 confirm → DELETE → 重拉 + 按钮 disabled/「删除中…」+ 切换提示。

红线：内置不可删；不许只从列表隐藏；.env 只按精确键名删目标凭据行；删当前模型先切内置；
无 skip / xfail / 放宽断言。反跑：把 可删除 改回硬编码假 → a 立红；删 DELETE 路由 → b 立红。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")
SETTINGS_JS = os.path.join(ROOT, "webui", "settings.js")
WEB_LIGHT = os.path.join(ROOT, "src", "web服务器.light")
CATALOG_LIGHT = os.path.join(ROOT, "src", "模型目录.light")

pytestmark = pytest.mark.timeout(240)


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------------------
# 静态契约（纯文本，快；反跑复用同一判据）
# ---------------------------------------------------------------------
def _server_contract(src):
    needles = [
        "段落 处理删除提供商(路径)",
        '  如果 方法 == "DELETE" 且 路径.查找("/api/settings/providers/") == 0:\n    设 响应 为 全局服务.处理删除提供商(路径)',
        "内置提供商不可删除",
        "模型目录.本仓可删除判定(展示行)",
        "写提供商目录(己.根, {\"提供商\": 新行表})",
        "段落 清理环境文本(文本, 目标键, 新端点, 新模型, 撤下主密钥)",
        "已切换内置",
    ]
    for needle in needles:
        if needle not in src:
            return False, "服务端缺 " + needle
    return True, ""


def _frontend_contract(src):
    needles = [
        "function onProviderDelete(btn)",
        'api("DELETE", "/api/settings/providers/" + encodeURIComponent(route), null)',
        "删除中…",
        "window.Messages.addSystem",
        'if (已确认) onProviderDelete(t.closest(".settings-provider-del"));',
    ]
    for needle in needles:
        if needle not in src:
            return False, "前端缺 " + needle
    if 'window.confirm("删除 " + prov + "？")' not in src:
        return False, "前端删除未先 confirm"
    return True, ""


def test_静态契约_服务端删除链路存在():
    ok, why = _server_contract(_read(WEB_LIGHT))
    assert ok, why


def test_静态契约_前端删除链路存在():
    ok, why = _frontend_contract(_read(SETTINGS_JS))
    assert ok, why


def test_静态契约_模型目录删除序列签名未动():
    src = _read(CATALOG_LIGHT)
    assert "段落 删除序列(provider行):" in src, "既有 删除序列 签名被改了"
    assert "段落 可删除判定(provider行, 命名空间视图, 用户层视图, 基座层视图):" in src


def test_反跑_改回硬编码假可删除判据立红():
    src = _read(WEB_LIGHT)
    anchor = "      设 可删 为 模型目录.本仓可删除判定(展示行)"
    assert anchor in src, "反跑未生效：找不到可删除判定调用点"
    mutated = src.replace(anchor, "      设 可删 为 假", 1)
    ok, why = _server_contract(mutated)
    assert not ok, "反跑失败：改回硬编码假后静态契约仍绿（判据假绿）\n" + why


def test_反跑_删掉DELETE路由静态契约立红():
    src = _read(WEB_LIGHT)
    line = '  如果 方法 == "DELETE" 且 路径.查找("/api/settings/providers/") == 0:\n    设 响应 为 全局服务.处理删除提供商(路径)\n'
    # 只删路由分派那一行（白名单里缩进不同，不会误伤）
    assert line in src, "反跑未生效：找不到 DELETE 分派行"
    mutated = src.replace(line, "", 1)
    ok, why = _server_contract(mutated)
    assert not ok, "反跑失败：删掉 DELETE 路由后静态契约仍绿（判据假绿）\n" + why


# ---------------------------------------------------------------------
# 行为：真服务 + 真实 HTTP（内核分配端口 + 处理循环）
# ---------------------------------------------------------------------
_LIGHT = r'''
从 web服务器 导入 全局服务
从 HTTP服务端 导入 处理循环
从 真实HTTP客户端 导入 真实GET, 真实POST, 真实请求
从 总入口 导入 组装注册表
从 文件系统 导入 路径连接, 读取文件, 文件存在, 写入文件
从 字符串处理 导入 编码
从 JSON 导入 解析JSON
从 os 导入 _exit

类 模拟客户端:
  属性 模型名 等于 "deepseek-chat"
  段落 对话响应(消息表, 选项表, 工具表):
    返回 []

段落 断言真(条件, 标签):
  如果 条件 == 假:
    抛出 新建 错误("断言失败[" + 标签 + "]")

段落 断言相等(实际, 期望, 标签):
  如果 实际 != 期望:
    抛出 新建 错误("断言失败[" + 标签 + "]：实际=" + 转字符串(实际) + " 期望=" + 转字符串(期望))

异步 段落 请求(方法, 路径, 体文本):
  设 端口 为 全局服务.端口()
  如果 方法 == "POST":
    返回 等待 真实POST("127.0.0.1", 端口, 路径, 体文本, "", 8.0)
  如果 方法 == "DELETE":
    返回 等待 真实请求("DELETE", "127.0.0.1", 端口, 路径, "", "", 8.0)
  返回 等待 真实GET("127.0.0.1", 端口, 路径, "", 8.0)

异步 段落 起服务(根, 基, 元数据):
  全局服务.配置(新建 模拟客户端(), 组装注册表(), 根, 5.0, "", 元数据, 路径连接(基, "t0644.env"))
  设 忽略任务 为 创建任务(处理循环(全局服务.服务端))

异步 段落 主测试:
  设 基 为 当前目录()
  设 根 为 路径连接(基, "t0644_root")
  设 环境路径 为 路径连接(基, "t0644.env")
  # 当前模型元数据：probe 不是当前来源，current-route 是
  设 元数据 为 ["configured": 1, "mock": 0, "model": "deepseek-chat", "endpoint": "https://api.deepseek.com/chat/completions", "has_key": 0]
  等待 起服务(根, 基, 元数据)

  # a. POST 两个自定义提供商；GET 行里 可删除 必须为真
  设 体1 为 '{"provider":"probe-route","baseURL":"http://127.0.0.1:9/v1","api":"openai-completions","apiKey":"sk-probe","显示名":"探测模型","models":["probe-model"]}'
  设 p1 为 等待 请求("POST", "/api/settings/providers", 体1)
  断言相等(p1["状态"], 200, "POST_probe_200")
  设 体2 为 '{"provider":"current-route","baseURL":"http://127.0.0.1:9/v2","api":"openai-completions","apiKey":"sk-current","显示名":"当前模型","models":["chosen-model"],"设为当前":true}'
  设 p2 为 等待 请求("POST", "/api/settings/providers", 体2)
  断言相等(p2["状态"], 200, "POST_current_200")
  设 g1 为 等待 请求("GET", "/api/settings/providers", "")
  断言相等(g1["状态"], 200, "GET_200")
  设 页 为 解析JSON(g1["体"])
  设 可删表 为 {}
  遍历 行 之 页["提供商行"]:
    可删表[行["provider"]] 为 行["可删除"]
  断言相等(可删表["deepseek-official"], 假, "内置不可删")
  断言相等(可删表["probe-route"], 真, "probe-route 可删除")
  断言相等(可删表["current-route"], 真, "current-route 可删除")
  打印("GET_BEFORE=" + g1["体"])

  # 手工补 .env 无关行 + 目标凭据引用行（POST 已将密钥写进 OPENAI_*）
  设 原环境 为 读取文件(环境路径)
  设 追加 为 "\nKEEP_ME=keep\nOTHER_SERVICE_API_KEY=keep-secret\nPROBE_ROUTE_API_KEY=probe-secret\nCURRENT_ROUTE_API_KEY=current-secret\n"
  写入文件(环境路径, 原环境 + 追加)
  设 目录文件 为 路径连接(根, "providers.json")
  设 删前目录 为 读取文件(目录文件)

  # b. 删除 probe → 200，GET 消失，providers.json 真删；.env 只删目标行
  设 d1 为 等待 请求("DELETE", "/api/settings/providers/probe-route", "")
  断言相等(d1["状态"], 200, "DELETE_probe_200")
  打印("DEL_PROBE=" + d1["体"])
  设 g2 为 等待 请求("GET", "/api/settings/providers", "")
  断言真(g2["体"].查找("probe-route") < 0, "GET 仍出现 probe-route")
  设 目录后 为 读取文件(目录文件)
  断言真(目录后.find("probe-route") < 0, "providers.json 仍有 probe-route（假删除）")
  断言真(目录后.find("current-route") >= 0, "providers.json 误删了别的行")
  设 环境后 为 读取文件(环境路径)
  断言真(环境后.find("PROBE_ROUTE_API_KEY=") < 0, "凭据行未删")
  断言真(环境后.find("KEEP_ME=keep") >= 0, "无关行被误删")
  断言真(环境后.find("OTHER_SERVICE_API_KEY=keep-secret") >= 0, "无关凭据被误删")
  断言真(环境后.find("CURRENT_ROUTE_API_KEY=current-secret") >= 0, "别人的凭据被误删")
  打印("ENV_AFTER_PROBE=" + 环境后)

  # c. 删内置 → 400，providers.json 不动
  设 目录快照 为 读取文件(目录文件)
  设 db 为 等待 请求("DELETE", "/api/settings/providers/deepseek-official", "")
  断言相等(db["状态"], 400, "内置删除_400")
  断言真(db["体"].find("内置提供商不可删除") >= 0, "内置删除逐字消息")
  断言相等(读取文件(目录文件), 目录快照, "内置删除改动了 providers.json")
  打印("DEL_BUILTIN=" + db["体"])

  # d. 删当前模型 → 200 + 已切换内置；/api/config 指回内置
  设 dc 为 等待 请求("DELETE", "/api/settings/providers/current-route", "")
  断言相等(dc["状态"], 200, "DELETE_current_200")
  断言真(dc["体"].find("已切换内置") >= 0, "响应没说明已切换")
  断言真(dc["体"].find("deepseek-official") >= 0, "响应没说切回哪个")
  打印("DEL_CURRENT=" + dc["体"])
  设 cfg 为 等待 请求("GET", "/api/config", "")
  设 cfg体 为 解析JSON(cfg["体"])
  断言相等(cfg体["model"], "deepseek-flash", "当前模型未切回内置")
  断言相等(cfg体["endpoint"], "https://api.deepseek.com/chat/completions", "当前端点未切回内置")
  设 环境末 为 读取文件(环境路径)
  断言真(环境末.find("CURRENT_ROUTE_API_KEY=") < 0, "当前 provider 凭据未清")
  断言真(环境末.find("OPENAI_MODEL=deepseek-flash") >= 0, ".env 未回写内置模型")
  断言真(环境末.find("KEEP_ME=keep") >= 0, "切换时误删无关行")
  断言真(环境末.find("OTHER_SERVICE_API_KEY=keep-secret") >= 0, "切换时误删无关凭据")
  打印("ENV_FINAL=" + 环境末)
  打印("CONFIG_FINAL=" + cfg["体"])

  # e. 不存在的 route → 404 逐字
  设 dn 为 等待 请求("DELETE", "/api/settings/providers/no-such-route", "")
  断言相等(dn["状态"], 404, "不存在_404")
  断言真(dn["体"].find("提供商不存在: no-such-route") >= 0, "404 逐字消息")
  打印("DEL_MISSING=" + dn["体"])

  # f. 反跑红线：重启后两行都不复活
  全局服务.停止()
  等待 起服务(根, 基, ["configured": 0, "mock": 0, "model": "deepseek-flash", "endpoint": "https://api.deepseek.com/chat/completions", "has_key": 0])
  设 g3 为 等待 请求("GET", "/api/settings/providers", "")
  断言相等(g3["状态"], 200, "重启后GET_200")
  断言真(g3["体"].find("probe-route") < 0, "重启后 probe-route 复活")
  断言真(g3["体"].find("current-route") < 0, "重启后 current-route 复活")
  打印("GET_AFTER_RESTART=" + g3["体"])
  打印("PROVIDERS_AFTER=" + 读取文件(目录文件))
  全局服务.停止()
  打印("T0644_BEHAVIOR_PASS")
  _exit(0)

异步 运行 主测试()
'''


def _run_behavior():
    wd = tempfile.mkdtemp(prefix="t0644_")
    lf = os.path.join(wd, "t0644_behavior.light")
    # Windows 文本模式会把 .light 落成 CRLF，而光明编译器按原始字节解析（不剥 \r），
    # 类体「属性 模型名 等于 …」会被判语法错误；与 conftest 的 LF 口径一致，显式 newline="\n"。
    with open(lf, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_LIGHT)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["HARNESS_PY"] = sys.executable
    env["HARNESS_WEB_NO_OPEN"] = "1"
    for key in ("OPENAI_API_KEY", "PROBE_ROUTE_API_KEY", "CURRENT_ROUTE_API_KEY"):
        env.pop(key, None)
    try:
        p = subprocess.run([sys.executable, RUNNER, lf], cwd=wd, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=230)
        return p.returncode, (p.stdout or "") + (p.stderr or ""), wd
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) \
            else (exc.stdout or "")
        err = (exc.stderr or b"").decode("utf-8", "replace") if isinstance(exc.stderr, bytes) \
            else (exc.stderr or "")
        return -1, out + err + "\nTIMEOUT", wd


@pytest.fixture(scope="module")
def behavior():
    rc, out, wd = _run_behavior()
    try:
        assert rc == 0 and "T0644_BEHAVIOR_PASS" in out, \
            "真服务行为失败 rc=%s\n%s" % (rc, out[-6000:])
        yield out, wd
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def _line(out, prefix):
    for ln in out.splitlines():
        if ln.startswith(prefix):
            return ln[len(prefix):]
    raise AssertionError("缺输出行 " + prefix + "\n" + out[-3000:])


_PRINT_PREFIXES = (
    "GET_BEFORE=", "DEL_PROBE=", "DEL_BUILTIN=", "DEL_CURRENT=", "DEL_MISSING=",
    "ENV_AFTER_PROBE=", "ENV_FINAL=", "CONFIG_FINAL=", "GET_AFTER_RESTART=",
    "PROVIDERS_AFTER=", "T0644_BEHAVIOR_PASS",
)


def _multiline(out, prefix):
    lines = out.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.startswith(prefix)), None)
    if start is None:
        raise AssertionError("缺输出行 " + prefix + "\n" + out[-3000:])
    collected = [lines[start][len(prefix):]]
    for ln in lines[start + 1:]:
        if any(ln.startswith(p) for p in _PRINT_PREFIXES):
            break
        collected.append(ln)
    return "\n".join(collected)


def test_a_自定义可删除且前端按钮渲染(behavior):
    out, _ = behavior
    page = json.loads(_line(out, "GET_BEFORE="))
    rows = {r["provider"]: r for r in page["提供商行"]}
    assert rows["probe-route"]["可删除"] is True
    assert rows["current-route"]["可删除"] is True
    assert rows["deepseek-official"]["可删除"] is False
    # 前端桩：真渲染函数按服务端结果出按钮
    script = r'''
const fs = require('fs');
const vm = require('vm');
vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8'), { filename: 'settings.js' });
const fn = globalThis.SettingsApply && globalThis.SettingsApply.渲染提供商行;
if (typeof fn !== 'function') throw new Error('SettingsApply.渲染提供商行 未导出');
const row = JSON.parse(process.argv[2]);
const html = fn(row);
console.log('ROW=' + html);
'''
    p = subprocess.run(["node", "-e", script, SETTINGS_JS,
                        json.dumps(rows["probe-route"], ensure_ascii=False)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    node_out = (p.stdout or "") + (p.stderr or "")
    assert p.returncode == 0, "node 渲染失败\n" + node_out[-2000:]
    rendered = _line(node_out, "ROW=")
    assert "settings-provider-del" in rendered, "可删除=真但按钮没渲染: " + rendered
    assert "删除" in rendered


def test_b_删除后列表与providers_json真的消失(behavior):
    out, wd = behavior
    assert "DEL_PROBE=" in out
    page_after = json.loads(_line(out, "GET_AFTER_RESTART="))
    routes = [r["provider"] for r in page_after["提供商行"]]
    assert "probe-route" not in routes and "current-route" not in routes
    providers = _read(os.path.join(wd, "t0644_root", "providers.json"))
    data = json.loads(providers)
    assert data["提供商"] == [], "providers.json 仍有残留条目: " + providers
    assert "probe-route" not in providers and "current-route" not in providers


def test_c_内置提供商不可删且文件不变(behavior):
    out, _ = behavior
    msg = json.loads(_line(out, "DEL_BUILTIN="))
    assert "内置提供商不可删除" in json.dumps(msg, ensure_ascii=False), msg


def test_d_删当前模型先切回内置(behavior):
    out, _ = behavior
    msg = json.loads(_line(out, "DEL_CURRENT="))
    assert msg["已切换内置"] is True, msg
    assert "deepseek-official" in msg["消息"] and "已切回" in msg["消息"], msg
    cfg = json.loads(_line(out, "CONFIG_FINAL="))
    assert cfg["model"] == "deepseek-flash", cfg
    assert cfg["endpoint"] == "https://api.deepseek.com/chat/completions", cfg


def test_e_env无关凭据行保留且只删目标行(behavior):
    out, _ = behavior
    env_probe = _multiline(out, "ENV_AFTER_PROBE=")
    assert "KEEP_ME=keep" in env_probe
    assert "OTHER_SERVICE_API_KEY=keep-secret" in env_probe
    assert "CURRENT_ROUTE_API_KEY=current-secret" in env_probe
    assert "PROBE_ROUTE_API_KEY=" not in env_probe
    keys_probe = [ln.split("=", 1)[0] for ln in env_probe.splitlines() if ln.strip()]
    assert keys_probe.count("OPENAI_API_KEY") == 1
    assert "KEEP_ME" in keys_probe and "OTHER_SERVICE_API_KEY" in keys_probe
    assert "CURRENT_ROUTE_API_KEY" in keys_probe and "PROBE_ROUTE_API_KEY" not in keys_probe
    assert len(keys_probe) == 6, "probe 删除应恰好少一行: " + str(keys_probe)
    env_final = _multiline(out, "ENV_FINAL=")
    assert "KEEP_ME=keep" in env_final
    assert "OTHER_SERVICE_API_KEY=keep-secret" in env_final
    assert "CURRENT_ROUTE_API_KEY=" not in env_final
    assert "OPENAI_MODEL=deepseek-flash" in env_final
    keys_final = [ln.split("=", 1)[0] for ln in env_final.splitlines() if ln.strip()]
    assert "OPENAI_API_KEY" not in keys_final, "当前 provider 密钥行残留"
    assert "CURRENT_ROUTE_API_KEY" not in keys_final
    assert "KEEP_ME" in keys_final and "OTHER_SERVICE_API_KEY" in keys_final
    assert len(keys_final) == 4, "切换应只删两行、改两行，无关行仍在: " + str(keys_final)


def test_f_重启后不复活(behavior):
    out, _ = behavior
    page = json.loads(_line(out, "GET_AFTER_RESTART="))
    routes = [r["provider"] for r in page["提供商行"]]
    assert "probe-route" not in routes
    assert "current-route" not in routes
