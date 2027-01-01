# -*- coding: utf-8 -*-
"""T-1825：L1 Watchdog（独立心跳表 + 分级处置 + 假时钟故障注入）回归门禁。

驱动方式沿用 tests/test_T0450_作业工具.py：临时目录写 `.light` 驱动，子进程
跑 `运行.py`，断言全部在 Python 侧；全程假时钟、不 sleep 真实时间等待超时、
不依赖真实网络。

覆盖：
  1. 超时识别（阈值可配置，刚过阈值 / 未过阈值区分）；
  2. 默认只告警、告警不终止（反复超时也不终止）；
  3. 重试/重连默认关闭；非白名单类别即使打开 允许重试 也不重试；
  4. 白名单「连接」可显式开启重连；自定义白名单为空时不重连；
  5. 终止必须显式开关：默认/配置为假时反复巡检不终止；
     HARNESS_WATCHDOG_ENFORCE=1/true 时才终止并保存会话；
  6. 已恢复心跳不误报：报心跳后连续超时清零，按新心跳重新计时；
  7. 注销心跳源：最后一个源注销后心跳表移除该类别，不再巡检告警；
  8. 独立回路：启动/停止不阻塞主循环，后台线程用注入假时钟巡检；
  9. 处置回调被调用，状态查询字段齐全。

反跑点（删掉或放宽任一检查，相应用例必红）：
  - 删「超时判定 / 阈值比较」→ test_timeout_detection_and_default_alert 红；
  - 把默认动作改成含重试/重连/终止 → test_default_only_alert_no_terminate 红；
  - 删「重试/重连默认关闭」或删白名单判断 → test_retry_default_off 与
    test_whitelist_connection_reconnect 红；
  - 删「终止需显式开关」→ test_terminate_requires_env_switch 的无环境用例红；
  - 删「环境开关读取」→ test_terminate_requires_env_switch 红；
  - 报心跳不更新最近时刻 → test_recovered_heartbeat_no_false_alarm 红；
  - 注销不删心跳表 → test_unregister_source 红；
  - 独立回路变同步阻塞 / 不起线程 → test_independent_loop_nonblocking 红。
"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")
TIMEOUT_SEC = 180


def _写入(tmp_path, 名字, 内容):
    p = tmp_path / 名字
    p.write_text(内容, encoding="utf-8")
    return p


def _跑(tmp_path, 驱动源, extra_env=None, 名字="_驱动.light"):
    p = _写入(tmp_path, 名字, 驱动源)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("HARNESS_ROOT", None)
    env.pop("HARNESS_CWD", None)
    env.pop("HARNESS_WATCHDOG_ENFORCE", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, RUNNER, str(p)],
        cwd=str(tmp_path), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=TIMEOUT_SEC, env=env,
    )


def _kv(stdout):
    表 = {}
    for line in stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            表[k.strip()] = v.strip()
    return 表


def _ok(proc, what):
    assert proc.returncode == 0, (
        f"{what} 驱动应 rc=0，实际 {proc.returncode}\n"
        f"--- stdout ---\n{proc.stdout[-2000:]}\n"
        f"--- stderr ---\n{proc.stderr[-2000:]}"
    )


def _动作列表(轮次):
    return [x["动作"] for x in 轮次]


def _按类别(轮次):
    分组 = {}
    for x in 轮次:
        分组.setdefault(x["类别"], []).append(x["动作"])
    return 分组


主驱动源 = r'''
从 看门狗 导入 看门狗
从 时间管理 导入 休眠

设 _现在 为 [0.0]
设 回调日志 为 []

段落 假时钟():
  返回 _现在[0]

段落 置时刻(值):
  设 _现在[0] 为 值

段落 记回调(动作, 类别, 详情):
  回调日志.追加(动作 + ":" + 类别)

段落 主程():
  # ================= A：超时识别 + 默认只告警不终止 =================
  置时刻(0.0)
  设 狗A 为 新建 看门狗(["阈值": ["模型请求": 10.0], "时钟": 假时钟, "处置回调": 记回调])
  设 源A 为 狗A.注册心跳源("模型请求", "llm")
  设 轮A零 为 狗A.巡检(0.0)
  设 轮A五 为 狗A.巡检(5.0)
  设 轮A十一 为 狗A.巡检(11.0)
  打印("A零=" + 序列化JSON(轮A零))
  打印("A五=" + 序列化JSON(轮A五))
  打印("A十一=" + 序列化JSON(轮A十一))
  设 反复动作 为 []
  设 i 为 0
  当 i < 20:
    设 轮次 为 狗A.巡检(100.0 + i)
    遍历 项 之 轮次:
      反复动作.追加(项["动作"])
    设 i 为 i + 1
  设 状A 为 狗A.状态查询()
  打印("A反复动作=" + 序列化JSON(反复动作))
  打印("A告警数=" + 转字符串(状A["告警次数表"]["模型请求"]))
  打印("A终止表=" + 序列化JSON(状A["已终止表"]))
  打印("A允许=" + 序列化JSON([状A["允许重试"], 状A["允许重连"], 状A["允许降级"], 状A["强制终止"]]))
  打印("A默认强制终止=" + 转字符串(状A["强制终止"]))

  # ================= B：重试默认关（连接超时只告警） =================
  置时刻(0.0)
  设 狗B 为 新建 看门狗(["阈值": ["连接": 8.0], "时钟": 假时钟])
  设 源B 为 狗B.注册心跳源("连接", "http")
  置时刻(20.0)
  设 轮B 为 狗B.巡检()
  设 状B 为 狗B.状态查询()
  打印("B轮=" + 序列化JSON(轮B))
  打印("B状态=" + 序列化JSON([状B["允许重试"], 状B["允许重连"], 状B["允许降级"], 状B["强制终止"]]))

  # ================= C1：白名单连接可显式开启重连；模型请求不重连 =================
  置时刻(0.0)
  设 狗C 为 新建 看门狗(["阈值": ["连接": 8.0, "模型请求": 10.0], "时钟": 假时钟, "允许重连": 真])
  狗C.注册心跳源("连接", "http")
  狗C.注册心跳源("模型请求", "llm")
  置时刻(100.0)
  设 轮C 为 狗C.巡检()
  打印("C轮=" + 序列化JSON(轮C))

  # ================= C2：白名单为空时连接也不重连 =================
  置时刻(0.0)
  设 狗C2 为 新建 看门狗(["阈值": ["连接": 8.0], "时钟": 假时钟, "允许重连": 真, "重连白名单": []])
  狗C2.注册心跳源("连接", "http")
  置时刻(100.0)
  打印("C2轮=" + 序列化JSON(狗C2.巡检()))

  # ================= C3：非白名单模型请求即使允许重试也不重试 =================
  置时刻(0.0)
  设 狗C3 为 新建 看门狗(["阈值": ["模型请求": 10.0], "时钟": 假时钟, "允许重试": 真])
  狗C3.注册心跳源("模型请求", "llm")
  置时刻(100.0)
  打印("C3轮=" + 序列化JSON(狗C3.巡检()))

  # ================= C4：白名单连接允许重试可开 =================
  置时刻(0.0)
  设 狗C4 为 新建 看门狗(["阈值": ["连接": 8.0], "时钟": 假时钟, "允许重试": 真])
  狗C4.注册心跳源("连接", "http")
  置时刻(100.0)
  打印("C4轮=" + 序列化JSON(狗C4.巡检()))

  # ================= D：配置强制终止=假且终止阈值=1 也不终止 =================
  置时刻(0.0)
  设 狗D 为 新建 看门狗(["阈值": ["模型请求": 10.0], "时钟": 假时钟, "强制终止": 假, "终止阈值": 1])
  狗D.注册心跳源("模型请求", "llm")
  设 轮D 为 狗D.巡检(50.0)
  打印("D轮=" + 序列化JSON(轮D))
  打印("D终止表=" + 序列化JSON(狗D.状态查询()["已终止表"]))

  # ================= E：已恢复心跳不误报 =================
  置时刻(0.0)
  设 狗E 为 新建 看门狗(["阈值": ["模型请求": 10.0], "时钟": 假时钟])
  狗E.注册心跳源("模型请求", "llm")
  置时刻(5.0)
  设 轮E一 为 狗E.巡检()
  置时刻(11.0)
  设 轮E二 为 狗E.巡检()
  设 回执 为 狗E.报心跳("模型请求", 11.0)
  置时刻(15.0)
  设 轮E三 为 狗E.巡检()
  设 状E一 为 狗E.状态查询()
  置时刻(22.0)
  设 轮E四 为 狗E.巡检()
  设 状E二 为 狗E.状态查询()
  打印("E一=" + 序列化JSON(轮E一))
  打印("E二=" + 序列化JSON(轮E二))
  打印("E回执=" + 转字符串(回执))
  打印("E三=" + 序列化JSON(轮E三))
  打印("E连续一=" + 转字符串(状E一["连续超时表"]["模型请求"]))
  打印("E四=" + 序列化JSON(轮E四))
  打印("E告警数=" + 转字符串(状E二["告警次数表"]["模型请求"]))
  打印("E心跳=" + 转字符串(状E二["心跳表"]["模型请求"]))

  # ================= F：注销心跳源 =================
  置时刻(0.0)
  设 狗F 为 新建 看门狗(["阈值": ["事件循环": 5.0], "时钟": 假时钟])
  设 源F一 为 狗F.注册心跳源("事件循环", "loop1")
  设 源F二 为 狗F.注册心跳源("事件循环", "loop2")
  设 注一 为 狗F.注销心跳源(源F一)
  设 状F一 为 狗F.状态查询()
  设 注二 为 狗F.注销心跳源(源F二)
  设 注三 为 狗F.注销心跳源("不存在")
  置时刻(100.0)
  设 轮F 为 狗F.巡检()
  设 状F二 为 狗F.状态查询()
  打印("F注一=" + 转字符串(注一))
  打印("F注二=" + 转字符串(注二))
  打印("F注三=" + 转字符串(注三))
  打印("F一中还在=" + 转字符串(字典包含键(状F一["心跳表"], "事件循环")))
  打印("F二还在=" + 转字符串(字典包含键(状F二["心跳表"], "事件循环")))
  打印("F轮=" + 序列化JSON(轮F))

  # ================= G：独立回路不阻塞主循环 =================
  置时刻(0.0)
  设 狗G 为 新建 看门狗(["阈值": ["模型请求": 10.0], "时钟": 假时钟, "处置回调": 记回调])
  狗G.注册心跳源("模型请求", "llm")
  设 起针 为 单调时钟()
  设 开G 为 狗G.启动独立回路(0.01)
  设 耗 为 单调时钟() - 起针
  设 耗毫秒 为 耗 * 1000
  设 活中 为 狗G.独立回路存活()
  设 开重 为 狗G.启动独立回路(0.01)
  休眠(0.08)
  设 巡中 为 狗G.状态查询()["巡检次数"]
  设 告警中 为 狗G.状态查询()["告警次数表"]
  设 停成 为 狗G.停止独立回路()
  设 停后活 为 狗G.独立回路存活()
  打印("G开=" + 转字符串(开G))
  打印("G耗毫秒=" + 转字符串(耗毫秒))
  打印("G活中=" + 转字符串(活中))
  打印("G开重=" + 转字符串(开重))
  打印("G巡中=" + 转字符串(巡中))
  打印("G告警中=" + 序列化JSON(告警中))
  打印("G停成=" + 转字符串(停成))
  打印("G停后活=" + 转字符串(停后活))

  打印("回调日志=" + 序列化JSON(回调日志))

主程()
'''


def _跑主驱动(tmp_path):
    return _跑(tmp_path, 主驱动源)


def test_timeout_detection_and_default_alert(tmp_path):
    proc = _跑主驱动(tmp_path)
    _ok(proc, "主")
    kv = _kv(proc.stdout)

    # 未过阈值不报；刚过阈值报且只告警
    assert json.loads(kv["A零"]) == []
    assert json.loads(kv["A五"]) == []
    轮 = json.loads(kv["A十一"])
    assert _动作列表(轮) == ["告警"], f"默认只应告警，实际 {轮}"
    assert 轮[0]["类别"] == "模型请求"
    assert 轮[0]["详情"]["经过秒"] == 11.0
    assert 轮[0]["详情"]["阈值秒"] == 10.0
    # 反复超时也不终止、不重试/重连/降级
    assert json.loads(kv["A反复动作"]) == ["告警"] * 20
    assert kv["A告警数"] == "21"
    assert json.loads(kv["A终止表"]) == {}
    assert json.loads(kv["A允许"]) == [False, False, False, False]
    assert kv["A默认强制终止"] == "False"


def test_default_only_alert_no_terminate(tmp_path):
    proc = _跑主驱动(tmp_path)
    _ok(proc, "主")
    kv = _kv(proc.stdout)
    # 若默认动作里混入终止/重试/重连/降级，A 轮动作必红
    轮 = json.loads(kv["A十一"])
    动作 = _动作列表(轮)
    for 禁止 in ("重试", "重连", "降级", "终止并保存会话"):
        assert 禁止 not in 动作, f"默认处置不得包含 {禁止}，实际 {动作}"
    assert "告警" in 动作
    # 回调确实收到告警
    日志 = json.loads(kv["回调日志"])
    assert "告警:模型请求" in 日志


def test_retry_default_off(tmp_path):
    proc = _跑主驱动(tmp_path)
    _ok(proc, "主")
    kv = _kv(proc.stdout)
    assert json.loads(kv["B状态"]) == [False, False, False, False]
    轮 = json.loads(kv["B轮"])
    assert _动作列表(轮) == ["告警"], f"重试/重连默认关闭，实际 {轮}"
    assert _按类别(轮) == {"连接": ["告警"]}


def test_whitelist_connection_reconnect(tmp_path):
    proc = _跑主驱动(tmp_path)
    _ok(proc, "主")
    kv = _kv(proc.stdout)

    # C1：连接（白名单）告警+重连；模型请求只有告警
    分组 = _按类别(json.loads(kv["C轮"]))
    assert 分组["连接"] == ["告警", "重连"], 分组
    assert 分组["模型请求"] == ["告警"], 分组

    # C2：白名单为空 → 连接也不重连
    assert _动作列表(json.loads(kv["C2轮"])) == ["告警"]
    # C3：非白名单模型请求即使打开允许重试也不重试
    assert _动作列表(json.loads(kv["C3轮"])) == ["告警"]
    # C4：白名单连接打开允许重试 → 告警 + 重试
    assert _动作列表(json.loads(kv["C4轮"])) == ["告警", "重试"]


def test_explicit_config_false_no_terminate(tmp_path):
    proc = _跑主驱动(tmp_path)
    _ok(proc, "主")
    kv = _kv(proc.stdout)
    assert _动作列表(json.loads(kv["D轮"])) == ["告警"]
    assert json.loads(kv["D终止表"]) == {}


def test_recovered_heartbeat_no_false_alarm(tmp_path):
    proc = _跑主驱动(tmp_path)
    _ok(proc, "主")
    kv = _kv(proc.stdout)
    assert json.loads(kv["E一"]) == []
    assert _动作列表(json.loads(kv["E二"])) == ["告警"]
    assert kv["E回执"] == "11.0"
    # 报心跳后回到阈值内：不误报，连续超时清零
    assert json.loads(kv["E三"]) == []
    assert kv["E连续一"] == "0"
    # 按新心跳重新计时：11 → 22 经过 11 > 10 再次告警
    assert _动作列表(json.loads(kv["E四"])) == ["告警"]
    assert kv["E告警数"] == "2"
    assert kv["E心跳"] == "11.0"


def test_unregister_source(tmp_path):
    proc = _跑主驱动(tmp_path)
    _ok(proc, "主")
    kv = _kv(proc.stdout)
    assert kv["F注一"] == "True"
    assert kv["F注二"] == "True"
    assert kv["F注三"] == "False"
    # 同类别还有另一个源时心跳保留；最后一个源注销后心跳类别移除
    assert kv["F一中还在"] == "True"
    assert kv["F二还在"] == "False"
    assert json.loads(kv["F轮"]) == []


def test_independent_loop_nonblocking(tmp_path):
    proc = _跑主驱动(tmp_path)
    _ok(proc, "主")
    kv = _kv(proc.stdout)
    assert kv["G开"] == "True"
    assert float(kv["G耗毫秒"]) < 200, f"启动独立回路不得阻塞主循环：{kv['G耗毫秒']}ms"
    assert kv["G活中"] == "True"
    assert kv["G开重"] == "False", "回路已在跑时重复启动应返回假"
    assert int(kv["G巡中"]) >= 1, "独立回路后台应实际执行巡检"
    assert json.loads(kv["G告警中"]) == {}, "假时钟未超阈值，后台巡检不应产生告警"
    assert kv["G停成"] == "True"
    assert kv["G停后活"] == "False"


_env驱动源 = r'''
从 看门狗 导入 看门狗

设 _现在 为 [0.0]
设 保存日志 为 []

段落 假时钟():
  返回 _现在[0]

段落 记保存(类别, 时刻, 详情):
  保存日志.追加(类别)

段落 主程():
  # 1) 仅靠环境变量 HARNESS_WATCHDOG_ENFORCE 控制终止
  设 狗1 为 新建 看门狗(["阈值": ["模型请求": 10.0], "时钟": 假时钟, "终止阈值": 2, "保存会话": 记保存])
  狗1.注册心跳源("模型请求", "llm")
  设 一轮 为 狗1.巡检(11.0)
  设 二轮 为 狗1.巡检(12.0)
  设 三轮 为 狗1.巡检(13.0)
  设 状1 为 狗1.状态查询()
  打印("H一轮=" + 序列化JSON(一轮))
  打印("H二轮=" + 序列化JSON(二轮))
  打印("H三轮=" + 序列化JSON(三轮))
  打印("H终止表=" + 序列化JSON(状1["已终止表"]))
  打印("H强制=" + 转字符串(状1["强制终止"]))
  打印("H保存=" + 序列化JSON(保存日志))

  # 2) 配置 强制终止=真 也可作为显式开关（无环境变量时）
  设 狗2 为 新建 看门狗(["阈值": ["连接": 8.0], "时钟": 假时钟, "强制终止": 真, "终止阈值": 1, "保存会话": 记保存])
  狗2.注册心跳源("连接", "http")
  设 四轮 为 狗2.巡检(100.0)
  打印("H四轮=" + 序列化JSON(四轮))
  打印("H配置强制=" + 转字符串(狗2.状态查询()["强制终止"]))
  打印("H保存总=" + 序列化JSON(保存日志))

主程()
'''


@pytest.mark.parametrize("开关值", ["1", "true"])
def test_terminate_requires_env_switch(tmp_path, 开关值):
    # 无环境开关：绝不终止（配置也未显式开启时）
    proc = _跑(tmp_path, _env驱动源, 名字=f"_环境缺省_{开关值}.light")
    _ok(proc, "无环境开关")
    kv = _kv(proc.stdout)
    for 键 in ("H一轮", "H二轮", "H三轮"):
        assert _动作列表(json.loads(kv[键])) == ["告警"], (键, kv[键])
    assert json.loads(kv["H终止表"]) == {}
    assert kv["H强制"] == "False"
    assert json.loads(kv["H保存"]) == []
    # 显式配置 强制终止=真 仍可终止并保存会话
    assert _动作列表(json.loads(kv["H四轮"])) == ["告警", "终止并保存会话"]
    assert kv["H配置强制"] == "True"
    assert json.loads(kv["H保存总"]) == ["连接"]

    # 环境开关打开：连续超时达到终止阈值（2）后终止并保存会话
    proc2 = _跑(tmp_path, _env驱动源, extra_env={"HARNESS_WATCHDOG_ENFORCE": 开关值},
                名字=f"_环境开启_{开关值}.light")
    _ok(proc2, "环境开关")
    kv2 = _kv(proc2.stdout)
    assert _动作列表(json.loads(kv2["H一轮"])) == ["告警"], "次数 1 未达终止阈值只告警"
    assert _动作列表(json.loads(kv2["H二轮"])) == ["告警", "终止并保存会话"]
    assert json.loads(kv2["H三轮"]) == [], "已终止类别不再重复处置"
    assert json.loads(kv2["H终止表"]) == {"模型请求": True}
    assert kv2["H强制"] == "True"
    assert json.loads(kv2["H保存"]) == ["模型请求"]


def test_watchdog_source_only_stdlib_and_no_web_touch():
    """本卡不改 web服务器；看门狗模块可独立导入。"""
    with open(os.path.join(ROOT, "src", "看门狗.light"), "r", encoding="utf-8") as fh:
        src = fh.read()
    imports = set()
    for line in src.splitlines():
        line = line.strip()
        if line.startswith("从 ") and " 导入 " in line:
            imports.add(line[2:].split(" 导入 ")[0].strip())
    assert imports <= {"线程", "时间管理", "环境"}, f"看门狗不得引入其它依赖：{imports}"
    assert "web服务器" not in src
