# -*- coding: utf-8 -*-
"""T-0645：「添加提供商」不得因为填了密钥就静默切走当前模型。

T-0638 的前端把「填了密钥」隐式当成「设为当前」（settings.js:1353-1354），
用户只想登记备用提供商，当前在用的模型却被换成可能连不上的端点。
本文件钉死四件事：

1. 前端：「设为当前」是显式勾选框，默认不勾；填密钥不再推导设为当前；
   勾选且当前已有配置时先 confirm A→B；成功后才提示当前模型已切换。
2. 服务端：置当前为真时先写 .env，写成功才切内存；.env 写失败/未装配路径
   → 400 且 /api/config 仍是旧值；providers.json 落盘失败也回滚 .env。
3. 行为（真服务 + 真 HTTP）：
   a. 不勾选 + 带密钥 → 200，model/endpoint 与提交前完全一致，.env 内容哈希不变；
   b. 勾选 + 带密钥 → 200 且 已设为当前=真，/api/config 指向新端点，
      .env 真的落盘且含新 OPENAI_BASE_URL（T-0638 漏掉的那条）；
   c. 勾选但 .env 不可写（路径是目录）→ 400，/api/config 仍是旧值，
      providers.json 也不得留下半写。
4. 反跑：把显式 `设为当前` 改成「有密钥就切」→ 静态判据立红。
   （T-0875 起保存链路抽到共用的 提交提供商()，判据随实现位置移动，语义不变。）
"""
import hashlib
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

pytestmark = pytest.mark.timeout(240)

SECRET = "sk-t0645-new"
OLD_MODEL = "buddy/hy4flash-free"
OLD_ENDPOINT = "http://127.0.0.1:8326/v1/chat/completions"
NEW_BASE = "http://127.0.0.1:9/v1"
NEW_ENDPOINT = NEW_BASE + "/chat/completions"
BASELINE_ENV = (
    "OPENAI_API_KEY=sk-t0645-old\n"
    "OPENAI_BASE_URL=" + OLD_ENDPOINT + "\n"
    "OPENAI_MODEL=" + OLD_MODEL + "\n"
).encode("utf-8")


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _block(src, start_marker, end_marker):
    start = src.find(start_marker)
    assert start >= 0, "找不到块起点: " + start_marker
    end = src.find(end_marker, start)
    assert end > start, "找不到块终点: " + end_marker
    return src[start:end]


# ---------------------------------------------------------------------
# 静态契约：显式勾选 / 默认不勾 / 无隐式推导 / A→B 确认 / 成功提示
# ---------------------------------------------------------------------
def _frontend_explicit_only(src):
    """返回 (ok, 原因)；反跑用例复用同一判据，防止写死假绿。"""
    form = _block(src, "function 渲染添加表单", "function 渲染候选弹窗")
    if 'data-field="set_current"' not in form:
        return False, "添加表单缺「设为当前」勾选框"
    if 'var 勾当前 = (视图 && (视图["设当前"] === true || 视图["设当前"] === "真"));' not in form:
        return False, "勾选框状态不是来自显式视图（可能默认勾上）"
    if 'if (key) 载荷["设为当前"] = true;' in src:
        return False, "仍存在「填了密钥即视为设为当前」的隐式推导"
    if '载荷["设为当前"] = !!(表单 && (表单.设当前 === true || 表单.设当前 === "真"));' not in src:
        return False, "载荷没有写入显式勾选结果"
    submit = _block(src, "function 提交提供商(表单, 模型表)", "function onProviderSubmit(btn)")
    if "window.confirm(" not in submit:
        return False, "勾选切换前没有确认"
    if '"将把当前模型从 "' not in submit or '" 换成 "' not in submit:
        return False, "确认文案没有给出 A→B"
    if "当前模型已切换为 " not in submit:
        return False, "成功后没有行内提示当前模型已切换"
    return True, ""


def test_静态_前端显式勾选默认不勾():
    ok, why = _frontend_explicit_only(_read(SETTINGS_JS))
    assert ok, why


def test_反跑_隐式规则回填即红():
    src = _read(SETTINGS_JS)
    ok, _ = _frontend_explicit_only(src)
    assert ok, "基线应为绿，否则反跑无意义"
    mutated = src.replace(
        '载荷["设为当前"] = !!(表单 && (表单.设当前 === true || 表单.设当前 === "真"));',
        '载荷["设为当前"] = !!(表单 && 表单.key);', 1)
    assert mutated != src, "反跑未生效：找不到插入点"
    ok2, why2 = _frontend_explicit_only(mutated)
    assert not ok2, "反跑失败：回填隐式规则后判据仍绿\n" + why2


def test_静态_服务端先落盘后切内存():
    src = _read(WEB_LIGHT)
    handler = _block(src, "段落 处理保存提供商(请求)", "段落 处理发现模型(请求)")
    env_pos = handler.find("写入文件(己.环境文件路径, 环境内容)")
    prov_pos = handler.find("写提供商目录(己.根, 新目录)")
    swap_pos = handler.find("己.更新客户端(新客户端, 新元数据)")
    assert env_pos >= 0, "找不到 .env 写入"
    assert prov_pos >= 0, "找不到 providers.json 写入"
    assert swap_pos >= 0, "找不到客户端热更新"
    assert env_pos < prov_pos < swap_pos, \
        "顺序必须是 .env → providers.json → 内存切换（当前 %s/%s/%s）" % (env_pos, prov_pos, swap_pos)
    assert handler.count("恢复环境文件") >= 2, \
        ".env 写失败与 providers.json 失败两条路径都要回滚 .env"
    assert "未装配环境文件路径" in handler, "未装配 .env 路径时必须 400，不能只切内存"
    assert handler.count("当前模型未切换") >= 2, "失败文案必须说明当前模型未切换"
    # POST /api/settings/model 是用户明确改模型，语义不在本卡范围内，必须仍在
    assert '方法 == "POST" 且 路径 == "/api/settings/model"' in src
    assert "段落 处理保存模型配置(请求)" in src


# ---------------------------------------------------------------------
# 行为：真服务 + 真实 HTTP（每种模式独立子进程 + 独立临时目录）
# ---------------------------------------------------------------------
_LIGHT = r'''
从 web服务器 导入 全局服务, 路由处理器
从 HTTP服务端 导入 处理循环
从 真实HTTP客户端 导入 真实GET, 真实POST
从 总入口 导入 组装注册表
从 文件系统 导入 路径连接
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
  返回 等待 真实GET("127.0.0.1", 端口, 路径, "", 8.0)

异步 段落 起服务(根, 环境路径):
  设 元数据 为 ["configured": 1, "mock": 0, "model": "buddy/hy4flash-free", "endpoint": "http://127.0.0.1:8326/v1/chat/completions", "has_key": 1]
  全局服务.配置(新建 模拟客户端(), 组装注册表(), 根, 5.0, "", 元数据, 环境路径)
  设 忽略任务 为 创建任务(处理循环(全局服务.服务端))

异步 段落 主测试:
  设 基 为 当前目录()
  设 根 为 路径连接(基, "root")
  设 模式 为 环境变量("LH_T0645_MODE", "off")
  设 环境路径 为 路径连接(基, "t0645.env")
  如果 模式 == "blocked":
    设 环境路径 为 路径连接(基, "blocked.env")
  等待 起服务(根, 环境路径)

  设 前 为 等待 请求("GET", "/api/config", "")
  断言相等(前["状态"], 200, "before_200")
  打印("BEFORE=" + 转字符串(前["体"]))

  设 体 为 ""
  如果 模式 == "off":
    # 带密钥、但不带「设为当前」：模拟用户只勾了表单没勾切换
    设 体 为 '{"provider":"backup-route","baseURL":"http://127.0.0.1:9/v1","api":"openai-completions","apiKey":"sk-t0645-new","显示名":"备用模型","models":["backup-model"]}'
  否则:
    设 体 为 '{"provider":"backup-route","baseURL":"http://127.0.0.1:9/v1","api":"openai-completions","apiKey":"sk-t0645-new","显示名":"备用模型","models":["new-model"],"设为当前":true}'
  设 r 为 等待 请求("POST", "/api/settings/providers", 体)
  打印("POST_STATUS=" + 转字符串(r["状态"]))
  打印("POST_BODY=" + 转字符串(r["体"]))

  设 后 为 等待 请求("GET", "/api/config", "")
  断言相等(后["状态"], 200, "after_200")
  打印("AFTER=" + 转字符串(后["体"]))

  如果 模式 == "off":
    断言相等(r["状态"], 200, "off_200")
    断言真(后["体"].查找("buddy/hy4flash-free") >= 0, "off_模型未变")
    断言真(后["体"].查找("127.0.0.1:8326") >= 0, "off_端点未变")
    断言真(后["体"].查找("backup-model") < 0, "off_不得切到新模型")
  如果 模式 == "on":
    断言相等(r["状态"], 200, "on_200")
    断言真(r["体"].查找("已设为当前") >= 0, "on_响应含已设为当前")
    断言真(r["体"].查找("true") >= 0, "on_已设为当前为真")
    断言真(后["体"].查找("new-model") >= 0, "on_模型已切")
    断言真(后["体"].查找("127.0.0.1:9/v1/chat/completions") >= 0, "on_端点已切")
  如果 模式 == "blocked":
    断言相等(r["状态"], 400, "blocked_400")
    断言真(r["体"].查找("写入 .env 失败") >= 0, "blocked_逐字原因")
    断言真(r["体"].查找("当前模型未切换") >= 0, "blocked_明确未切换")
    断言真(后["体"].查找("buddy/hy4flash-free") >= 0, "blocked_模型回滚")
    断言真(后["体"].查找("127.0.0.1:8326") >= 0, "blocked_端点回滚")

  全局服务.停止()
  打印("T0645_BEHAVIOR_PASS")
  _exit(0)

异步 运行 主测试()
'''


def _run_mode(mode):
    wd = tempfile.mkdtemp(prefix="t0645_%s_" % mode)
    lf = os.path.join(wd, "t0645_behavior.light")
    with open(lf, "w", encoding="utf-8") as fh:
        fh.write(_LIGHT)
    root = os.path.join(wd, "root")
    os.makedirs(root)
    envp = os.path.join(wd, "t0645.env")
    baseline_hash = hashlib.sha256(BASELINE_ENV).hexdigest()
    if mode in ("off", "on"):
        with open(envp, "wb") as fh:
            fh.write(BASELINE_ENV)
    elif mode == "blocked":
        # 让 .env 路径本身是一个目录：任何平台的 open(path, "w") 都会失败
        os.makedirs(os.path.join(wd, "blocked.env"))
    env = dict(os.environ)
    env["LH_T0645_MODE"] = mode
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["HARNESS_PY"] = sys.executable
    env["HARNESS_WEB_NO_OPEN"] = "1"
    env.pop("OPENAI_API_KEY", None)
    try:
        p = subprocess.run([sys.executable, RUNNER, lf], cwd=wd, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=150)
        return p.returncode, (p.stdout or "") + (p.stderr or ""), wd, baseline_hash
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) \
            else (exc.stdout or "")
        err = (exc.stderr or b"").decode("utf-8", "replace") if isinstance(exc.stderr, bytes) \
            else (exc.stderr or "")
        return -1, out + err + "\nTIMEOUT", wd, baseline_hash


def test_a_不勾选带密钥不切当前模型():
    rc, out, wd, baseline_hash = _run_mode("off")
    try:
        assert rc == 0 and "T0645_BEHAVIOR_PASS" in out, \
            "真服务 off 模式失败 rc=%s\n%s" % (rc, out[-4000:])
        assert "POST_STATUS=200" in out
        envp = os.path.join(wd, "t0645.env")
        with open(envp, "rb") as fh:
            after = fh.read()
        assert hashlib.sha256(after).hexdigest() == baseline_hash, \
            "未勾选时 .env 被改动了（内容哈希变化）"
        prov = os.path.join(wd, "root", "providers.json")
        assert os.path.exists(prov), "未勾选也应只登记 providers.json"
        assert SECRET not in _read(prov), "providers.json 出现密钥明文"
        assert "backup-route" in _read(prov)
        assert SECRET not in out, "stdout/stderr 出现密钥明文"
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def test_b_勾选才切换且_env真的落盘():
    rc, out, wd, _ = _run_mode("on")
    try:
        assert rc == 0 and "T0645_BEHAVIOR_PASS" in out, \
            "真服务 on 模式失败 rc=%s\n%s" % (rc, out[-4000:])
        assert "POST_STATUS=200" in out
        envp = os.path.join(wd, "t0645.env")
        assert os.path.exists(envp), ".env 没有落盘"
        txt = _read(envp)
        assert "OPENAI_BASE_URL=" + NEW_ENDPOINT in txt, ".env 缺新 OPENAI_BASE_URL"
        assert "OPENAI_MODEL=new-model" in txt, ".env 缺新 OPENAI_MODEL"
        assert "OPENAI_API_KEY=" + SECRET in txt
        prov = _read(os.path.join(wd, "root", "providers.json"))
        assert "backup-route" in prov and SECRET not in prov
        assert SECRET not in out, "stdout/stderr 出现密钥明文"
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def test_c_env不可写则400且内存磁盘都回滚():
    rc, out, wd, _ = _run_mode("blocked")
    try:
        assert rc == 0 and "T0645_BEHAVIOR_PASS" in out, \
            "真服务 blocked 模式失败 rc=%s\n%s" % (rc, out[-4000:])
        assert "POST_STATUS=400" in out
        after = [ln for ln in out.splitlines() if ln.startswith("AFTER=")]
        assert after, "缺 AFTER 行"
        assert OLD_MODEL in after[-1], "失败后当前模型不是旧值"
        assert "127.0.0.1:8326" in after[-1], "失败后端点不是旧值"
        prov = os.path.join(wd, "root", "providers.json")
        assert not os.path.exists(prov), "写 .env 失败仍落了 providers.json（半写）"
    finally:
        shutil.rmtree(wd, ignore_errors=True)
