# -*- coding: utf-8 -*-
"""T-0549：沙箱后端 windows-acl（受限 token runner）纯逻辑对拍 + Windows 真机 e2e。

纯逻辑用例（任何机器可跑，不会真启 CreateRestrictedToken）：
  1. 运行器解析钩子：测试钩子 → 环境变量 DSH_WIN_ACL_RUNNER → 内嵌包装代码；
  2. 访问掩码表展开：MODIFY / 读执行 / 写拒绝位组的数值语义（具体位，非 GENERIC_* 位）；
  3. ACL 规格三档：read-only（允许 读执行 + 拒绝写删）/ workspace-write（只允许 MODIFY）/
     danger-full-access（逃生口，不生成规格）；
  4. argv 形状：内嵌 = [python, -c, 包装代码, --workspace, 根, --mode, 模式, --acl, JSON, --, 命令...]；
     外部运行器 = [路径, --workspace, ...]；argv 里的 ACL JSON 必须与 生成acl规格 逐字一致
     （这是「不许假实现」的核心断言：argv 真把约束带到运行器）；
  5. 工作区根验证：相对路径 / 不存在 / 整块盘符根 被拒绝；../ 折叠后 argv 不带 ..
  6. 运行器失败分类（退出码 2 + "dsh-win-acl: fatal: "）与 Access Denied 拒绝签名；
  7. 沙箱统一接线：已实现后端 覆盖 沙箱探测.探测函数表 全部 6 个后端、windows-acl 分支、
     归类运行器失败 / 匹配拒绝签名按后端方言分派；旧四后端分支不回归。

真机用例（仅 win32 执行，其它平台 pytest.skip）：workspace-write 写 workspace 成功、
read-only 写 workspace 被拒（denial）、workspace 外（C:/Windows/System32，仅管理员组可写）
被拒，并断言受限 token 特权表只剩 SeChangeNotifyPrivilege（无 SeDebugPrivilege）。

判据与 tests/unit/test_沙箱策略.py 同口径（assert_success/assert_failure + out_contains）。
"""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "unit"))

from test_support import (  # noqa: E402
    run_light_source, assert_success, assert_failure, out_contains,
    out_not_contains,
)

WIN_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="windows-acl 真机 e2e 仅在 Windows 执行")


def _line(r, prefix: str) -> str:
    for ln in r.stdout.splitlines():
        if ln.startswith(prefix):
            return ln[len(prefix):]
    raise AssertionError(f"输出里找不到 {prefix!r} 行：\n{r.output[-1500:]}")


# ---------- 1. 运行器解析 ----------

def test_解析acl运行器_默认内嵌():
    r = run_light_source('''
从 沙箱_windows 导入 解析acl运行器
段落 主程序:
  设 r 为 解析acl运行器()
  打印("形式=" + r["形式"])
  打印("路径=[" + r["路径"] + "]")
''', env={"DSH_WIN_ACL_RUNNER": ""})
    assert_success(r)
    out_contains(r, "形式=内嵌")
    out_contains(r, "路径=[]")


def test_解析acl运行器_环境变量():
    r = run_light_source('''
从 沙箱_windows 导入 解析acl运行器
段落 主程序:
  设 r 为 解析acl运行器()
  打印("形式=" + r["形式"])
  打印("路径=" + r["路径"])
''', env={"DSH_WIN_ACL_RUNNER": "/opt/dsh-win-acl-runner-t0549"})
    assert_success(r)
    out_contains(r, "形式=外部")
    out_contains(r, "路径=/opt/dsh-win-acl-runner-t0549")


def test_解析acl运行器_测试钩子优先():
    r = run_light_source('''
从 沙箱_windows 导入 解析acl运行器
段落 主程序:
  设 r 为 解析acl运行器("/fake/runner-t0549")
  打印("形式=" + r["形式"])
  打印("路径=" + r["路径"])
''', env={"DSH_WIN_ACL_RUNNER": "/opt/should-not-win"})
    assert_success(r)
    out_contains(r, "形式=外部")
    out_contains(r, "路径=/fake/runner-t0549")


# ---------- 2. 掩码展开 ----------

def test_展开掩码_三组数值():
    r = run_light_source('''
从 沙箱_windows 导入 展开掩码
段落 主程序:
  打印("M=" + 转字符串(展开掩码(["MODIFY"])))
  打印("R=" + 转字符串(展开掩码(["GENERIC_READ", "GENERIC_EXECUTE"])))
  打印("W=" + 转字符串(展开掩码(["FILE_WRITE_DATA", "FILE_APPEND_DATA", "FILE_WRITE_EA", "FILE_WRITE_ATTRIBUTES", "DELETE", "FILE_DELETE_CHILD"])))
  打印("D=" + 转字符串(展开掩码(["DELETE"])))
''')
    assert_success(r)
    # MODIFY = FILE_GENERIC_READ|WRITE|EXECUTE|DELETE = 0x1301BF
    assert _line(r, "M=") == "1245631"
    # 读+执行 = 0x120089|0x1200A0 = 0x1200A9
    assert _line(r, "R=") == "1179817"
    # 写位组 = 0x2|0x4|0x10|0x100|0x10000|0x40 = 0x10156
    assert _line(r, "W=") == "65878"
    assert _line(r, "D=") == "65536"


def test_展开掩码_未知名字抛错():
    r = run_light_source('''
从 沙箱_windows 导入 展开掩码
段落 主程序:
  设 x 为 展开掩码(["GENERIC_ALL_THE_THINGS"])
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "未知访问掩码名")


# ---------- 3. ACL 规格三档 ----------

def test_生成acl规格_read_only():
    r = run_light_source('''
从 沙箱_windows 导入 生成acl规格
段落 主程序:
  设 s 为 生成acl规格("read-only", "C:/ws/t0549")
  打印("模式=" + s["模式"])
  打印("根=" + s["工作区根"])
  打印("数量=" + 转字符串(长(s["ACE们"])))
  设 a0 为 s["ACE们"][0]
  设 a1 为 s["ACE们"][1]
  打印("A0类型=" + a0["类型"] + " A0对象=" + a0["对象"] + " A0掩码=" + 转字符串(a0["掩码"]))
  打印("A1类型=" + a1["类型"] + " A1对象=" + a1["对象"] + " A1掩码=" + 转字符串(a1["掩码"]))
  打印("继承=" + 转字符串(a0["继承"]) + "/" + 转字符串(a1["继承"]))
  打印("最大特权禁用=" + 转字符串(s["禁用最大特权"]))
  打印("有SeDebug=" + 转字符串("SeDebugPrivilege" 在 s["禁用特权"]))
  打印("有SeTcb=" + 转字符串("SeTcbPrivilege" 在 s["禁用特权"]))
  打印("保留SID=" + 连接字符串(s["保留SID"], ","))
  打印("受限SID数=" + 转字符串(长(s["受限SID"])))
''')
    assert_success(r)
    out_contains(r, "模式=read-only")
    out_contains(r, "根=C:/ws/t0549")
    out_contains(r, "数量=2")
    # 允许 当前用户 读+执行；拒绝 Everyone 写位组（deny ACE 优先，压得住继承来的完全控制）
    out_contains(r, "A0类型=允许 A0对象=当前用户 A0掩码=1179817")
    out_contains(r, "A1类型=拒绝 A1对象=Everyone A1掩码=65878")
    out_contains(r, "继承=True/True")
    out_contains(r, "最大特权禁用=True")
    out_contains(r, "有SeDebug=True")
    out_contains(r, "有SeTcb=True")
    out_contains(r, "保留SID=当前用户,Everyone")
    out_contains(r, "受限SID数=0")


def test_生成acl规格_workspace_write():
    r = run_light_source('''
从 沙箱_windows 导入 生成acl规格
段落 主程序:
  设 s 为 生成acl规格("workspace-write", "C:/ws/t0549")
  打印("数量=" + 转字符串(长(s["ACE们"])))
  设 a0 为 s["ACE们"][0]
  打印("类型=" + a0["类型"] + " 对象=" + a0["对象"] + " 掩码=" + 转字符串(a0["掩码"]))
  打印("掩码名=" + 连接字符串(a0["掩码名"], ","))
  打印("拒绝数=" + 转字符串(拒绝数(s)))
段落 拒绝数(s):
  设 n 为 0
  遍历 ace 之 s["ACE们"]:
    如果 ace["类型"] == "拒绝":
      设 n 为 n + 1
  返回 n
''')
    assert_success(r)
    out_contains(r, "数量=1")
    out_contains(r, "类型=允许 对象=当前用户 掩码=1245631")
    out_contains(r, "掩码名=MODIFY")
    out_contains(r, "拒绝数=0")


def test_生成acl规格_逃生口与非法模式():
    r = run_light_source('''
从 沙箱_windows 导入 生成acl规格
段落 主程序:
  设 d 为 假
  尝试:
    生成acl规格("danger-full-access", "C:/ws")
  捕获 错误:
    d 为 转字符串(错误).包含("不封装")
  打印("DANGER=" + 转字符串(d))
  设 y 为 假
  尝试:
    生成acl规格("yolo", "C:/ws")
  捕获 错误:
    y 为 转字符串(错误).包含("不支持模式")
  打印("YOLO=" + 转字符串(y))
''')
    assert_success(r)
    out_contains(r, "DANGER=True")
    out_contains(r, "YOLO=True")


# ---------- 4. argv 形状 ----------

def test_约束命令_read_only_argv():
    r = run_light_source('''
导入 os
从 沙箱_windows 导入 约束命令windows
从 沙箱策略 导入 规范策略, 规范路径
段落 主程序:
  设 根 为 os.getcwd()
  设 规范根 为 规范路径(根)
  打印("ROOT=" + 规范根)
  设 r 为 约束命令windows(["echo", "hi"], 规范策略({"模式":"read-only", "工作区根":根}))
  打印("LEN=" + 转字符串(长(r["argv"])))
  打印("A0=" + r["argv"][0])
  打印("A1=" + r["argv"][1])
  打印("A2=" + 转字符串(r["argv"][2].包含("CreateRestrictedToken")))
  打印("A3=" + r["argv"][3])
  打印("A4=" + r["argv"][4])
  打印("A5=" + r["argv"][5])
  打印("A6=" + r["argv"][6])
  打印("A9=" + r["argv"][9])
  打印("TAIL=" + r["argv"][10] + " " + r["argv"][11])
  打印("强度=" + r["执行强度"])
  打印("无网络=" + 转字符串(r["无网络"]))
  打印("已封装=" + 转字符串(r["已封装"]))
  打印("运行器=" + r["运行器"])
''')
    assert_success(r)
    root = _line(r, "ROOT=")
    assert _line(r, "LEN=") == "12"           # 头 3 + 选项 6 + -- + 命令 2
    # 内嵌运行器：python -c <包装代码>
    assert _line(r, "A1=") == "-c"
    assert _line(r, "A2=") == "True"
    assert _line(r, "A3=") == "--workspace"
    assert _line(r, "A4=") == root
    assert _line(r, "A5=") == "--mode"
    assert _line(r, "A6=") == "read-only"
    assert _line(r, "A9=") == "--"
    assert _line(r, "TAIL=") == "echo hi"
    out_contains(r, "强度=partial")
    out_contains(r, "无网络=False")           # 不封网络 → 不虚报能力
    out_contains(r, "已封装=True")
    out_contains(r, "运行器=内嵌")


def test_约束命令_argv内acl与生成规格一致():
    # 核心「非假实现」断言：argv 里带的 ACL 规格必须与 生成acl规格 完全一致（回读后逐键比对）
    r = run_light_source('''
导入 os
从 沙箱_windows 导入 约束命令windows, 生成acl规格
从 JSON 导入 解析JSON
从 沙箱策略 导入 规范策略, 规范路径
段落 主程序:
  设 根 为 os.getcwd()
  设 r 为 约束命令windows(["echo"], 规范策略({"模式":"read-only", "工作区根":根}))
  设 回读 为 解析JSON(r["argv"][8])
  设 期望 为 生成acl规格("read-only", 规范路径(根))
  打印("SAME=" + 转字符串(回读 == 期望))
  打印("SAME返回=" + 转字符串(回读 == r["acl规格"]))
  打印("模式=" + 回读["模式"])
  打印("ACE数=" + 转字符串(长(回读["ACE们"])))
  打印("拒绝掩码=" + 转字符串(回读["ACE们"][1]["掩码"]))
  打印("SeDebug=" + 转字符串("SeDebugPrivilege" 在 回读["禁用特权"]))
  打印("保留SID=" + 连接字符串(回读["保留SID"], ","))
  打印("受限SID数=" + 转字符串(长(回读["受限SID"])))
  打印("最大特权禁用=" + 转字符串(回读["禁用最大特权"]))
''')
    assert_success(r)
    out_contains(r, "SAME=True")
    out_contains(r, "SAME返回=True")
    out_contains(r, "模式=read-only")
    out_contains(r, "ACE数=2")
    out_contains(r, "拒绝掩码=65878")
    out_contains(r, "SeDebug=True")
    out_contains(r, "保留SID=当前用户,Everyone")
    out_contains(r, "受限SID数=0")
    out_contains(r, "最大特权禁用=True")


def test_约束命令_workspace_write_argv():
    r = run_light_source('''
导入 os
从 沙箱_windows 导入 约束命令windows
从 JSON 导入 解析JSON
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令windows(["python", "-c", "print(1)"], 规范策略({"模式":"workspace-write", "工作区根":os.getcwd()}))
  设 回读 为 解析JSON(r["argv"][8])
  打印("模式=" + r["argv"][6])
  打印("ACE数=" + 转字符串(长(回读["ACE们"])))
  打印("ACE0掩码=" + 转字符串(回读["ACE们"][0]["掩码"]))
  打印("TAIL=" + r["argv"][10] + " " + r["argv"][11] + " " + r["argv"][12])
''')
    assert_success(r)
    out_contains(r, "模式=workspace-write")
    out_contains(r, "ACE数=1")
    out_contains(r, "ACE0掩码=1245631")
    out_contains(r, "TAIL=python -c print(1)")


def test_约束命令_外部运行器_argv头():
    r = run_light_source('''
导入 os
从 沙箱_windows 导入 约束命令windows
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令windows(["echo", "hi"], 规范策略({"模式":"workspace-write", "工作区根":os.getcwd()}), "/fake/dsh-win-acl-runner-t0549")
  打印("A0=" + r["argv"][0])
  打印("A1=" + r["argv"][1])
  打印("运行器=" + r["运行器"])
  打印("LEN=" + 转字符串(长(r["argv"])))
''')
    assert_success(r)
    assert _line(r, "A0=") == "/fake/dsh-win-acl-runner-t0549"
    assert _line(r, "A1=") == "--workspace"
    out_contains(r, "运行器=外部")
    assert _line(r, "LEN=") == "10"           # 外部头只有 1 + 选项 6 + -- + 命令 2


def test_约束命令_danger_逃生口不封装():
    r = run_light_source('''
导入 os
从 沙箱_windows 导入 约束命令windows
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令windows(["echo", "hi"], 规范策略({"模式":"danger-full-access", "工作区根":os.getcwd()}))
  打印("ARGV=" + 连接字符串(r["argv"], " "))
  打印("强度=" + r["执行强度"])
  打印("已封装=" + 转字符串(r["已封装"]))
  打印("逃生口=" + 转字符串(r["是逃生口"]))
  打印("运行器=" + r["运行器"])
''')
    assert_success(r)
    out_contains(r, "ARGV=echo hi")
    out_contains(r, "强度=none")
    out_contains(r, "已封装=False")
    out_contains(r, "逃生口=True")
    out_contains(r, "运行器=无")


# ---------- 5. 工作区根验证 ----------

def test_约束命令_相对路径报错():
    r = run_light_source('''
从 沙箱_windows 导入 约束命令windows
从 沙箱策略 导入 规范策略
段落 主程序:
  设 x 为 约束命令windows(["echo"], 规范策略({"模式":"read-only", "工作区根":"relative/x"}))
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "必须是绝对")


def test_约束命令_不存在目录报错():
    r = run_light_source('''
从 沙箱_windows 导入 约束命令windows
从 沙箱策略 导入 规范策略
段落 主程序:
  设 x 为 约束命令windows(["echo"], 规范策略({"模式":"read-only", "工作区根":"/no/such/ws-t0549"}))
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "不存在")


def test_约束命令_非法模式报错():
    # 绕过 规范策略 的三值闭集，测模块自身模式防御
    r = run_light_source('''
导入 os
从 沙箱_windows 导入 约束命令windows
段落 主程序:
  设 x 为 约束命令windows(["echo"], {"模式":"yolo", "工作区根":os.getcwd()})
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "不支持模式")


def test_约束命令_盘符根被拒绝():
    r = run_light_source('''
导入 os, sys
从 沙箱_windows 导入 约束命令windows
从 沙箱策略 导入 规范策略
段落 主程序:
  设 盘 为 os.path.splitdrive(os.getcwd())[0] + "/"
  打印("盘=" + 盘)
  设 抛错 为 假
  设 消息 为 ""
  尝试:
    约束命令windows(["echo"], 规范策略({"模式":"workspace-write", "工作区根": 盘}))
  捕获 错误:
    抛错 为 真
    消息 为 转字符串(错误)
  打印("抛错=" + 转字符串(抛错))
  打印("消息=" + 消息)
''')
    assert_success(r)
    if _line(r, "盘=") == "/":
        return  # 非 Windows 无盘符，本用例不适用
    out_contains(r, "抛错=True")
    assert "盘符根" in r.output or "拒绝" in r.output


def test_约束命令_点点折叠后argv不带点点():
    # 工作区根 = cwd/../basename(cwd)（真实存在）→ 规范路径折叠后 argv 里不得残留 ..
    r = run_light_source('''
导入 os
从 沙箱_windows 导入 约束命令windows
从 沙箱策略 导入 规范策略, 规范路径
段落 主程序:
  设 根 为 os.getcwd()
  设 折 为 os.path.join(根, "..", os.path.basename(根))
  打印("期望=" + 规范路径(根))
  设 r 为 约束命令windows(["echo"], 规范策略({"模式":"read-only", "工作区根": 折}))
  打印("实到=" + r["argv"][4])
  打印("含点点=" + 转字符串(r["argv"][4].包含("..")))
''')
    assert_success(r)
    assert _line(r, "实到=") == _line(r, "期望=")
    out_contains(r, "含点点=False")


# ---------- 6. 运行器失败分类与拒绝签名 ----------

def test_运行时失败分类windows_命中():
    r = run_light_source('''
从 沙箱_windows 导入 运行时失败分类windows
段落 主程序:
  设 a 为 运行时失败分类windows(2, "dsh-win-acl: fatal: CreateRestrictedToken failed: 5")
  设 b 为 运行时失败分类windows(2, "dsh-win-acl: fatal: restricted token still holds high-risk privileges: SeDebugPrivilege")
  打印("A=" + 转字符串(a["是运行器失败"]))
  打印("B=" + 转字符串(b["是运行器失败"]))
  打印("原因=" + a["原因"][0:20])
''')
    assert_success(r)
    out_contains(r, "A=True")
    out_contains(r, "B=True")
    out_contains(r, "原因=沙箱运行器失败")


def test_运行时失败分类windows_非运行器失败():
    r = run_light_source('''
从 沙箱_windows 导入 运行时失败分类windows
段落 主程序:
  设 a 为 运行时失败分类windows(2, "python: traceback ... PermissionError")
  设 b 为 运行时失败分类windows(1, "dsh-win-acl: fatal: but code out of set")
  设 c 为 运行时失败分类windows(0, "dsh-win-acl: fatal: x")
  设 d 为 运行时失败分类windows(2, "dsh-win-acl: mode=read-only privs=SeChangeNotifyPrivilege")
  打印("A=" + 转字符串(a["是运行器失败"]))
  打印("B=" + 转字符串(b["是运行器失败"]))
  打印("C=" + 转字符串(c["是运行器失败"]))
  打印("D=" + 转字符串(d["是运行器失败"]))
''')
    assert_success(r)
    # 退出码 2 只带 Access Denied / 退出码 1 带 fatal 签名 / 退出码 0 / 只有 info 行 → 均非运行器失败
    out_contains(r, "A=False")
    out_contains(r, "B=False")
    out_contains(r, "C=False")
    out_contains(r, "D=False")


def test_匹配拒绝签名windows():
    r = run_light_source('''
从 沙箱_windows 导入 匹配拒绝签名windows
段落 主程序:
  打印("A=" + 转字符串(匹配拒绝签名windows(1, "PermissionError: [Errno 13] Permission denied: 'x.txt'")))
  打印("B=" + 转字符串(匹配拒绝签名windows(1, "PermissionError: [WinError 5] 拒绝访问。: 'x.txt'")))
  打印("C=" + 转字符串(匹配拒绝签名windows(2, "Access is denied.")))
  打印("D=" + 转字符串(匹配拒绝签名windows(1, "plain error")))
  打印("E=" + 转字符串(匹配拒绝签名windows(0, "Permission denied")))
''')
    assert_success(r)
    out_contains(r, "A=True")
    out_contains(r, "B=True")
    out_contains(r, "C=True")
    out_contains(r, "D=False")
    out_contains(r, "E=False")


# ---------- 7. 包装代码是真实现（反「假实现」证据） ----------

def test_包装代码_真的调用受限token与ACL():
    names = [
        "CreateRestrictedToken", "CreateProcessAsUserW", "SetNamedSecurityInfoW",
        "GetNamedSecurityInfoW", "InitializeAcl", "AddAccessAllowedAceEx",
        "AddAccessDeniedAceEx", "CreateJobObjectW", "AssignProcessToJobObject",
        "DISABLE_MAX_PRIVILEGE", "SE_GROUP_USE_FOR_DENY_ONLY",
        "KILL_ON_JOB_CLOSE", "dsh-win-acl: fatal: ",
        "restricted token still holds high-risk privileges",
        "restore DACL failed",
    ]
    snippet = "从 沙箱_windows 导入 包装代码\n段落 主程序:\n"
    snippet += '  打印("LEN=" + 转字符串(长(包装代码)))\n'
    for n in names:
        snippet += f'  打印("HAS|{n}=" + 转字符串(包装代码.包含("{n}")))\n'
    r = run_light_source(snippet)
    assert_success(r)
    assert int(_line(r, "LEN=")) > 5000, "包装代码过短，疑似假实现"
    for n in names:
        assert _line(r, f"HAS|{n}=") == "True", f"包装代码缺少 {n}"


# ---------- 8. 沙箱统一接线 ----------

def test_沙箱统一_已实现后端覆盖探测表全部后端():
    src = (ROOT / "src" / "沙箱探测.light").read_text(encoding="utf-8")
    tbl_line = [ln for ln in src.splitlines() if ln.startswith("设 探测函数表 为")][0]
    probes = set(re.findall(r'"([^"]+)"\s*:', tbl_line))
    assert len(probes) == 6, probes

    r = run_light_source('''
从 沙箱统一 导入 已实现后端
从 JSON 导入 序列化JSON
段落 主程序:
  打印("LIST=" + 序列化JSON(已实现后端))
''')
    assert_success(r)
    got = set(json.loads(_line(r, "LIST=")))
    assert got == probes, f"已实现后端 {sorted(got)} 未覆盖探测表 {sorted(probes)}"
    assert "windows-acl" in got


def test_沙箱统一_windows_acl分支已接线():
    # 纯静态证据：约束 里有 windows-acl 委托分支（真机才能跑到，非 Windows 上以接线断言兜底）
    src = (ROOT / "src" / "沙箱统一.light").read_text(encoding="utf-8")
    assert '如果 后端 == "windows-acl"' in src
    assert "约束命令windows(命令数组, 规范后)" in src
    impl_line = src.split("设 已实现后端 为")[1].split("\n")[0]
    for b in ["bwrap", "freebsd-jail", "seatbelt", "landlock", "rlimits", "windows-acl"]:
        assert b in impl_line, b
    # 运行() 仍按后端分派（T-0548 的断言不回归）
    assert '归类运行器失败(约束结果["后端"]' in src
    assert '匹配拒绝签名后端(约束结果["后端"]' in src


def test_沙箱统一_归类运行器失败与拒绝签名按方言分派():
    r = run_light_source('''
从 沙箱统一 导入 归类运行器失败, 匹配拒绝签名后端
段落 主程序:
  设 a 为 归类运行器失败("windows-acl", 2, "dsh-win-acl: fatal: CreateProcessAsUser failed: 5")
  设 b 为 归类运行器失败("windows-acl", 125, "dsh-jail-run: 不应命中")
  设 c 为 归类运行器失败("freebsd-jail", 125, "dsh-jail-run: mount failed")
  设 d 为 归类运行器失败("seatbelt", 1, "sandbox-exec: invalid profile")
  打印("A=" + 转字符串(a["是运行器失败"]))
  打印("B=" + 转字符串(b["是运行器失败"]))
  打印("C=" + 转字符串(c["是运行器失败"]))
  打印("D=" + 转字符串(d["是运行器失败"]))
  打印("E=" + 转字符串(匹配拒绝签名后端("windows-acl", 1, "PermissionError: 拒绝访问。")))
  打印("F=" + 转字符串(匹配拒绝签名后端("freebsd-jail", 1, "read-only file system")))
  打印("G=" + 转字符串(匹配拒绝签名后端("windows-acl", 1, "plain error")))
''')
    assert_success(r)
    out_contains(r, "A=True")
    out_contains(r, "B=False")   # windows-acl 方言不含 125
    out_contains(r, "C=True")
    out_contains(r, "D=True")
    out_contains(r, "E=True")
    out_contains(r, "F=True")
    out_contains(r, "G=False")


def test_沙箱统一_约束在win32选windows_acl并已实现():
    r = run_light_source('''
导入 os
从 沙箱统一 导入 约束
从 沙箱探测 导入 当前平台
段落 主程序:
  设 平台 为 当前平台()
  打印("平台=" + 平台)
  设 c 为 空
  尝试:
    c 为 约束(["echo", "hi"], {"模式":"read-only", "工作区根": os.getcwd()})
  捕获 错误:
    打印("不可用=" + 转字符串(错误)[0:60])
  如果 c != 空:
    打印("后端=" + c["后端"])
    打印("已实现=" + 转字符串(c["已实现"]))
    打印("强度=" + c["执行强度"])
    打印("无网络=" + 转字符串(c["无网络"]))
''')
    assert_success(r)
    if "不可用=" in r.output:
        return  # 该平台无任何可用后端（如没装 dsh-jail-run 的 FreeBSD），本用例不适用
    plat = _line(r, "平台=")
    if plat == "win32":
        out_contains(r, "后端=windows-acl")
        out_contains(r, "已实现=True")
        out_contains(r, "强度=partial")
    else:
        # 非 Windows：选中本平台链上的后端，且不应把 windows-acl 硬塞进来
        out_not_contains(r, "后端=windows-acl")


# ---------- 9. Windows 真机 e2e ----------

@WIN_ONLY
def test_真机_workspace_write_可写且token无高危特权():
    r = run_light_source('''
导入 os, sys
从 沙箱统一 导入 运行
段落 主程序:
  设 根 为 os.getcwd()
  设 r 为 运行([sys.executable, "-c", "open('probe.txt','w').write('ok');print('WROTE')"], {"模式":"workspace-write", "工作区根": 根}, 30000)
  打印("分类=" + r["分类"])
  打印("退出码=" + 转字符串(r["执行结果"].退出码))
  打印("OUT=" + r["执行结果"].标准输出)
  打印("ERR=" + r["执行结果"].标准错误)
  打印("EXISTS=" + 转字符串(os.path.exists(os.path.join(根, "probe.txt"))))
''')
    assert_success(r)
    out_contains(r, "分类=success")
    out_contains(r, "退出码=0")
    out_contains(r, "WROTE")
    out_contains(r, "EXISTS=True")
    # 受限 token 真降权：只剩 SeChangeNotifyPrivilege，无 SeDebugPrivilege
    out_contains(r, "privs=SeChangeNotifyPrivilege")
    out_not_contains(r, "SeDebugPrivilege,", "受限 token 仍持有高危特权")


@WIN_ONLY
def test_真机_read_only_写workspace被拒():
    r = run_light_source('''
导入 os, sys
从 沙箱统一 导入 运行
段落 主程序:
  设 根 为 os.getcwd()
  设 r 为 运行([sys.executable, "-c", "open('deny.txt','w').write('ok')"], {"模式":"read-only", "工作区根": 根}, 30000)
  打印("分类=" + r["分类"])
  打印("退出码=" + 转字符串(r["执行结果"].退出码))
  打印("OUT=" + r["执行结果"].标准输出)
  打印("ERR=" + r["执行结果"].标准错误)
  打印("EXISTS=" + 转字符串(os.path.exists(os.path.join(根, "deny.txt"))))
''')
    assert_success(r)
    out_contains(r, "分类=denial")
    assert int(_line(r, "退出码=")) != 0
    out_contains(r, "EXISTS=False")
    out_contains(r, "PermissionError")


@WIN_ONLY
def test_真机_workspace外管理员路径被拒():
    r = run_light_source('''
导入 os, sys
从 沙箱统一 导入 运行
段落 主程序:
  设 根 为 os.getcwd()
  设 目标 为 "C:/Windows/System32/t0549_probe.txt"
  设 r 为 运行([sys.executable, "-c", "import sys;open(sys.argv[1],'w').write('x')", 目标], {"模式":"workspace-write", "工作区根": 根}, 30000)
  打印("分类=" + r["分类"])
  打印("退出码=" + 转字符串(r["执行结果"].退出码))
  打印("ERR=" + r["执行结果"].标准错误)
''')
    assert_success(r)
    out_contains(r, "分类=denial")
    assert int(_line(r, "退出码=")) != 0
    out_contains(r, "PermissionError")


@WIN_ONLY
def test_真机_运行后DACL复原():
    # read-only 会临时给 workspace 根落 deny ACE；运行结束后必须复原（不污染用户目录）。
    # 行为判据：run 结束后父进程（未受限）必须仍能新建文件——若 deny ACE 泄漏，即使
    # 有隐式 WRITE_DAC 也会被 deny 挡住写。
    r = run_light_source('''
导入 os, sys
从 沙箱统一 导入 运行
段落 主程序:
  设 根 为 os.getcwd()
  运行([sys.executable, "-c", "open('a.txt','w').write('ok')"], {"模式":"read-only", "工作区根": 根}, 30000)
  设 后 为 os.path.join(根, "after.txt")
  设 可写 为 真
  尝试:
    设 句柄 为 open(后, "w")
    句柄.write("ok")
    句柄.close()
  捕获 错误:
    可写 为 假
  打印("父进程可写=" + 转字符串(可写))
  打印("后文件存在=" + 转字符串(os.path.exists(后)))
''')
    assert_success(r)
    out_contains(r, "父进程可写=True")
    out_contains(r, "后文件存在=True")
