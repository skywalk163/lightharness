# -*- coding: utf-8 -*-
"""T-1833：B3 Watchdog 诊断报告（字段白名单脱敏 / schema / 限频去重 / 落盘路径）。

驱动方式同 tests/test_T1825_watchdog_l1.py：临时 .light 驱动 + 子进程跑 运行.py，
全程显式假时钟（传入数值或注入假钟函数），不 sleep 真实时间、不依赖网络。

覆盖：
  1. 报告 7 字段齐全 + schema 校验通过；
  2. 证据快照只保留最近 k 步摘要（k 可配置），每步只留步骤白名单字段；
  3. 字段白名单脱敏：顶层与步骤里的 api_key/token/Authorization/密码 等
     白名单外字段不进入报告对象与序列化 JSON 文本；schema 拒绝白名单外字段；
  4. 限频/去重：同会话同判据窗口秒内只产出一份（窗口可配置），被抑制返回剩余秒且
     抑制计数累加；超过窗口/不同判据/不同会话/窗口为 0 时重新产出；
  5. 落盘路径：reports/<安全会话>/<安全时间>_<安全判据>.json，特殊字符被安全化，
     序列化文本可被 json.loads 解析且键恰为 7 个白名单字段；
  6. schema 非法用例（缺字段、额外字段、负耗时、步骤白名单外字段、非字典）。

反跑点：
  - 去掉顶层/步骤白名单投影 → test_whitelist_redaction 红；
  - 去掉最近 k 步截断 → test_evidence_last_k_steps 红；
  - 去掉限频判定/窗口比较 → test_rate_limit_dedup 红；
  - 校验不拒绝白名单外字段 → test_schema_rejects_extra_fields 红。
"""
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "运行.py")


def _跑(tmp_path, 驱动源):
    p = tmp_path / "_驱动.light"
    p.write_text(驱动源, encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("HARNESS_ROOT", None)
    env.pop("HARNESS_CWD", None)
    proc = subprocess.run(
        ["python3", RUNNER, str(p)],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr
    lines = [x for x in proc.stdout.splitlines() if x.startswith("结果=")]
    assert lines, proc.stdout + "\n" + proc.stderr
    return json.loads(lines[-1][len("结果="):])


def test_report_fields_and_schema(tmp_path):
    驱动 = r'''
从 看门狗报告 导入 生成报告, 校验报告, 序列化报告, 报告字段白名单
设 入 为 {"时间": "2027-01-01T10:00:00+08:00", "会话id": "sess-a", "触发判据": "连续无写",
  "证据": [{"步号": 1, "工具": "读文件", "动作": "读取", "结果摘要": "ok", "错误": "", "时刻": "t1"}],
  "处置动作": "只告警", "结果": "已发告警", "耗时": 12.5}
设 报 为 生成报告(入)
设 错 为 校验报告(报)
设 键 为 []
遍历 k 之 字典键列表(报):
  键.追加(k)
打印("结果=" + 序列化JSON({"错误数": 长度(错), "键": 键, "报": 报, "白名单": 报告字段白名单}))
'''
    r = _跑(tmp_path, 驱动)
    assert r["错误数"] == 0
    assert set(r["键"]) == {"时间", "会话id", "触发判据", "证据快照", "处置动作", "结果", "耗时"}
    assert r["报"]["时间"] == "2027-01-01T10:00:00+08:00"
    assert r["报"]["会话id"] == "sess-a"
    assert r["报"]["触发判据"] == "连续无写"
    assert r["报"]["处置动作"] == "只告警"
    assert r["报"]["结果"] == "已发告警"
    assert r["报"]["耗时"] == 12.5
    assert r["报"]["证据快照"]["步骤数"] == 1


def test_evidence_last_k_steps(tmp_path):
    驱动 = r'''
从 看门狗报告 导入 生成报告
设 证据 为 []
设 i 为 1
当 i <= 8:
  证据.追加({"步号": i, "工具": "读文件", "动作": "读取", "结果摘要": "第" + 转字符串(i) + "步", "错误": "", "时刻": "t" + 转字符串(i)})
  设 i 为 i + 1
设 报3 为 生成报告({"时间": "T", "会话id": "s", "触发判据": "重复调用", "证据": 证据, "处置动作": "告警", "结果": "ok", "耗时": 1}, {"证据步数": 3})
设 报默认 为 生成报告({"时间": "T", "会话id": "s", "触发判据": "重复调用", "证据": 证据, "处置动作": "告警", "结果": "ok", "耗时": 1})
打印("结果=" + 序列化JSON({"三": 报3["证据快照"], "默认": 报默认["证据快照"]}))
'''
    r = _跑(tmp_path, 驱动)
    assert r["三"]["步骤数"] == 3
    assert [s["步号"] for s in r["三"]["步骤摘要"]] == [6, 7, 8]
    assert [s["结果摘要"] for s in r["三"]["步骤摘要"]] == ["第6步", "第7步", "第8步"]
    assert r["默认"]["步骤数"] == 5
    assert [s["步号"] for s in r["默认"]["步骤摘要"]] == [4, 5, 6, 7, 8]


def test_whitelist_redaction(tmp_path):
    驱动 = r'''
从 看门狗报告 导入 生成报告, 校验报告, 序列化报告
设 入 为 {"时间": "2027-01-01T10:00:00+08:00", "会话id": "sess-secret", "触发判据": "连续失败",
  "证据": [{"步号": 1, "工具": "调用模型", "动作": "请求", "结果摘要": "失败", "错误": "超时",
    "时刻": "t1", "api_key": "sk-secret-123", "token": "tok-secret-456",
    "headers": {"Authorization": "Bearer secret-789"}, "密码": "pwd-secret-000"}],
  "处置动作": "只告警", "结果": "已记录", "耗时": 5,
  "api_key": "sk-top-secret", "token": "tok-top-secret", "Authorization": "Bearer top-secret",
  "模型密钥": "model-secret-xyz"}
设 报 为 生成报告(入)
设 文 为 序列化报告(报)
设 错 为 校验报告(报)
设 步键 为 []
遍历 k 之 字典键列表(报["证据快照"]["步骤摘要"][0]):
  步键.追加(k)
设 顶层键 为 []
遍历 k 之 字典键列表(报):
  顶层键.追加(k)
打印("结果=" + 序列化JSON({"文": 文, "错": 错, "步键": 步键, "顶层键": 顶层键}))
'''
    r = _跑(tmp_path, 驱动)
    assert r["错"] == []
    assert set(r["顶层键"]) == {"时间", "会话id", "触发判据", "证据快照", "处置动作", "结果", "耗时"}
    assert set(r["步键"]) <= {"步号", "工具", "动作", "结果摘要", "错误", "时刻"}
    for secret in ["sk-secret-123", "tok-secret-456", "Bearer secret-789",
                   "pwd-secret-000", "sk-top-secret", "tok-top-secret",
                   "Bearer top-secret", "model-secret-xyz", "api_key",
                   "Authorization", "token", "密码", "模型密钥"]:
        assert secret not in r["文"], secret
        assert secret not in json.dumps(r["顶层键"], ensure_ascii=False)
    parsed = json.loads(r["文"])
    assert set(parsed.keys()) == {"时间", "会话id", "触发判据", "证据快照", "处置动作", "结果", "耗时"}


def test_rate_limit_dedup(tmp_path):
    驱动 = r'''
从 看门狗报告 导入 生成报告, 造报告器, 提交报告, 限频统计
设 报告甲 为 生成报告({"时间": "T1", "会话id": "s1", "触发判据": "连续无写", "证据": [], "处置动作": "只告警", "结果": "ok", "耗时": 1})
设 报告乙 为 生成报告({"时间": "T2", "会话id": "s1", "触发判据": "重复调用", "证据": [], "处置动作": "只告警", "结果": "ok", "耗时": 1})
设 报告丙 为 生成报告({"时间": "T3", "会话id": "s2", "触发判据": "连续无写", "证据": [], "处置动作": "只告警", "结果": "ok", "耗时": 1})
设 器 为 造报告器({"窗口秒": 30})
设 r1 为 提交报告(器, 报告甲, 100)
设 r2 为 提交报告(器, 报告甲, 110)
设 r3 为 提交报告(器, 报告乙, 111)
设 r4 为 提交报告(器, 报告丙, 112)
设 r5 为 提交报告(器, 报告甲, 130)
设 r6 为 提交报告(器, 报告甲, 129.9)
设 统计 为 限频统计(器)
打印("结果=" + 序列化JSON({"一": r1, "二": r2, "三": r3, "四": r4, "五": r5, "六": r6, "统计": 统计}))
'''
    r = _跑(tmp_path, 驱动)
    assert r["一"]["产出"] is True
    assert r["一"]["路径"].startswith("reports/s1/")
    assert r["二"]["产出"] is False and r["二"]["理由"] == "限频去重"
    assert r["二"]["剩余秒"] == 20
    # 不同判据、不同会话互不影响
    assert r["三"]["产出"] is True
    assert r["四"]["产出"] is True
    # 窗口边界：130-100=30 已过窗口，可再产出；129.9 仍在窗口内
    assert r["五"]["产出"] is True
    assert r["六"]["产出"] is False and r["六"]["理由"] == "限频去重"
    assert r["统计"]["产出数"] == 4
    assert r["统计"]["抑制数"] == 2
    assert r["统计"]["窗口秒"] == 30
    assert r["统计"]["记录数"] == 3


def test_configurable_window_and_injected_clock(tmp_path):
    驱动 = r'''
从 看门狗报告 导入 生成报告, 造报告器, 提交报告, 限频统计
设 报 为 生成报告({"时间": "T", "会话id": "s", "触发判据": "上下文膨胀", "证据": [], "处置动作": "只告警", "结果": "ok", "耗时": 1})
设 器1 为 造报告器({"窗口秒": 5})
设 a 为 提交报告(器1, 报, 10)
设 b 为 提交报告(器1, 报, 14)
设 c 为 提交报告(器1, 报, 15)
设 器2 为 造报告器({"窗口秒": 0})
设 d 为 提交报告(器2, 报, 1)
设 e 为 提交报告(器2, 报, 1)
设 器3 为 造报告器({"窗口秒": 10, "时钟": 造钟})
设 f 为 提交报告(器3, 报)
设 器4 为 造报告器({"窗口秒": 10})
设 g 为 提交报告(器4, 报)
打印("结果=" + 序列化JSON({"a": a["产出"], "b": b, "c": c["产出"], "d": d["产出"], "e": e["产出"], "f": f["产出"], "g": g["产出"], "窗口3": 限频统计(器3)["窗口秒"]}))
'''
    # 驱动里 造钟 未定义，改为在脚本头部插入段落
    驱动 = "段落 造钟():\n  返回 1234.5\n\n" + 驱动
    r = _跑(tmp_path, 驱动)
    assert r["a"] is True
    assert r["b"]["产出"] is False and r["b"]["剩余秒"] == 1
    assert r["c"] is True
    assert r["d"] is True and r["e"] is True
    assert r["f"] is True
    assert r["g"] is True
    assert r["窗口3"] == 10


def test_schema_rejects_extra_fields(tmp_path):
    驱动 = r'''
从 看门狗报告 导入 生成报告, 校验报告
设 好 为 生成报告({"时间": "T", "会话id": "s", "触发判据": "连续失败", "证据": [], "处置动作": "只告警", "结果": "ok", "耗时": 2})
设 缺 为 {"时间": "T", "会话id": "s", "触发判据": "连续失败", "证据快照": {"步骤数": 0, "步骤摘要": []}, "处置动作": "只告警", "结果": "ok"}
设 多 为 {"时间": "T", "会话id": "s", "触发判据": "连续失败", "证据快照": {"步骤数": 0, "步骤摘要": []}, "处置动作": "只告警", "结果": "ok", "耗时": 1, "api_key": "leak"}
设 负 为 {"时间": "T", "会话id": "s", "触发判据": "连续失败", "证据快照": {"步骤数": 0, "步骤摘要": []}, "处置动作": "只告警", "结果": "ok", "耗时": -1}
设 步坏 为 {"时间": "T", "会话id": "s", "触发判据": "连续失败", "证据快照": {"步骤数": 1, "步骤摘要": [{"步号": 1, "token": "x"}]}, "处置动作": "只告警", "结果": "ok", "耗时": 1}
设 非字典 为 "not-a-dict"
打印("结果=" + 序列化JSON({"好": 长度(校验报告(好)), "缺": 校验报告(缺), "多": 校验报告(多), "负": 校验报告(负), "步坏": 校验报告(步坏), "非字典": 校验报告(非字典)}))
'''
    r = _跑(tmp_path, 驱动)
    assert r["好"] == 0
    assert any("缺少字段" in e for e in r["缺"])
    assert any("白名单外字段" in e and "api_key" in e for e in r["多"])
    assert any("耗时" in e for e in r["负"])
    assert any("步骤摘要白名单外字段" in e for e in r["步坏"])
    assert len(r["非字典"]) >= 1


def test_serialized_report_parseable_and_path_safety(tmp_path):
    驱动 = r'''
从 看门狗报告 导入 生成报告, 序列化报告, 落盘路径, 提交报告, 造报告器
设 报 为 生成报告({"时间": "2027/01/01 10:00:00", "会话id": "sess/危险 id", "触发判据": "连续 失败",
  "证据": [], "处置动作": "只告警", "结果": "ok", "耗时": 3})
设 文 为 序列化报告(报)
设 路 为 落盘路径(报)
设 器 为 造报告器({"窗口秒": 60})
设 提 为 提交报告(器, 报, 5)
打印("结果=" + 序列化JSON({"文": 文, "路": 路, "提文": 提["序列化"], "提路": 提["路径"]}))
'''
    r = _跑(tmp_path, 驱动)
    assert r["路"].startswith("reports/")
    assert r["路"].endswith(".json")
    parts = r["路"].split("/")
    assert len(parts) == 3 and parts[0] == "reports" and parts[2].endswith(".json")
    assert " " not in r["路"] and "危险" not in parts[1] and "连续" not in parts[2]
    assert r["路"] == r["提路"]
    parsed = json.loads(r["文"])
    assert set(parsed.keys()) == {"时间", "会话id", "触发判据", "证据快照", "处置动作", "结果", "耗时"}
    assert parsed["会话id"] == "sess/危险 id"
    assert json.loads(r["提文"]) == parsed
