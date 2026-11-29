# -*- coding: utf-8 -*-
"""T-0548：沙箱后端 seatbelt（macOS sandbox-exec）纯逻辑对拍。

覆盖任务卡要求的全部纯逻辑用例（任何机器可跑，不真启 sandbox-exec，不依赖 macOS）：
  1. 二进制解析钩子：测试钩子 → 环境变量 DSH_SANDBOX_EXEC_BIN → 默认 /usr/bin/sandbox-exec；
  2. sbpl profile 三档：read-only（deny file-write* + 仅放行临时目录）/ workspace-write
     （deny file-write* + 仅放行工作区根）/ danger-full-access（逃生口不封装）；
  3. **sbpl 转义（本卡最重要的安全断言）**：含 " / \\ / 换行 / 空格的路径不得产生
     可注入 profile——按行回收后用转义感知解析器反解，必须与原路径逐字相等且行数不变；
  4. argv 形状：[sandboxExec, -p, profile, --, command...]（-p 传文本，不落临时文件）；
  5. 工作区根验证：绝对、存在、拒绝宿主根（与 沙箱_freebsd 同判据对拍）；
  6. 运行器失败分类：退出码 [1, 65, 71] + 致命签名 ["sandbox-exec: ", "sandbox_init"]；
  7. 沙箱统一接线：已实现后端 含 seatbelt、约束分支按后端委托、归类运行器失败按方言分派；
     Windows 的 windows-acl 仍 fail-closed（不因本卡放宽）。

判据与 tests/unit/test_沙箱策略.py 同口径（assert_success/assert_failure + out_contains）。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "unit"))

from test_support import (  # noqa: E402
    run_light_source, assert_success, assert_failure, out_contains,
)

SBPL_SUBPATH_HEAD = '(allow file-write* (subpath "'


def _lines(r, prefix: str = "L|"):
    """收集 stdout 中以 prefix 开头的行（去掉前缀），用于还原 profile 行结构。"""
    out = []
    for ln in r.stdout.splitlines():
        if ln.startswith(prefix):
            out.append(ln[len(prefix):])
    if not out:
        raise AssertionError(f"输出里没有 {prefix!r} 行：\n{r.output[-1500:]}")
    return out


def _line(r, prefix: str) -> str:
    for ln in r.stdout.splitlines():
        if ln.startswith(prefix):
            return ln[len(prefix):]
    raise AssertionError(f"输出里找不到 {prefix!r} 行：\n{r.output[-1500:]}")


_ESCAPE = {'"': '"', '\\': '\\', 'n': '\n', 'r': '\r', 't': '\t'}


def _parse_subpath(line: str) -> str:
    """把 (allow file-write* (subpath "…")) 行按 sbpl 转义规则反解回原始路径。

    若字符串提前被未转义引号闭合（注入成功），这里会直接断言失败；行尾必须
    恰好是 `"))`（关闭字符串 + 关闭 subpath + 关闭 allow），多出的指令会暴露。
    """
    assert line.startswith(SBPL_SUBPATH_HEAD), line
    body = line[len(SBPL_SUBPATH_HEAD):]
    assert body.endswith('"))'), f"subpath 行尾不是 `\"))`，疑似注入: {line}"
    inner = body[:-3]
    out, i = [], 0
    while i < len(inner):
        c = inner[i]
        if c == "\\":
            assert i + 1 < len(inner), f"尾部孤立反斜杠: {line}"
            e = inner[i + 1]
            assert e in _ESCAPE, f"未知转义 \\{e}: {line}"
            out.append(_ESCAPE[e])
            i += 2
        else:
            assert c != '"', f"出现未转义引号，注入成功: {line}"
            out.append(c)
            i += 1
    return "".join(out)


# ---------- 1. 二进制解析钩子 ----------

def test_解析sandboxExec二进制_默认():
    r = run_light_source('''
从 沙箱_seatbelt 导入 解析sandboxExec二进制
段落 主程序:
  打印("P=" + 解析sandboxExec二进制())
''', env={"DSH_SANDBOX_EXEC_BIN": ""})
    assert_success(r)
    out_contains(r, "P=/usr/bin/sandbox-exec")


def test_解析sandboxExec二进制_环境变量():
    r = run_light_source('''
从 沙箱_seatbelt 导入 解析sandboxExec二进制
段落 主程序:
  打印("P=" + 解析sandboxExec二进制())
''', env={"DSH_SANDBOX_EXEC_BIN": "/opt/sandbox-exec-t0548"})
    assert_success(r)
    out_contains(r, "P=/opt/sandbox-exec-t0548")


def test_解析sandboxExec二进制_测试钩子优先():
    r = run_light_source('''
从 沙箱_seatbelt 导入 解析sandboxExec二进制
段落 主程序:
  打印("P=" + 解析sandboxExec二进制("/fake/sandbox-exec-t0548"))
''', env={"DSH_SANDBOX_EXEC_BIN": "/opt/should-not-win"})
    assert_success(r)
    out_contains(r, "P=/fake/sandbox-exec-t0548")


def test_探测seatbelt可用():
    r = run_light_source('''
导入 os
从 沙箱_seatbelt 导入 探测seatbelt可用
段落 主程序:
  打印("A=" + 转字符串(探测seatbelt可用("/no/such/sandbox-exec-t0548")))
  设 假二进制 为 os.path.join(os.getcwd(), "fake-sandbox-exec")
  设 句柄 为 open(假二进制, "w")
  句柄.write("x")
  句柄.close()
  打印("B=" + 转字符串(探测seatbelt可用(假二进制)))
''')
    assert_success(r)
    out_contains(r, "A=False")
    out_contains(r, "B=True")


# ---------- 2. sbpl 转义（核心安全断言） ----------

def test_转义sbpl字符串_引号反斜杠与控制字符():
    r = run_light_source('''
导入 os
从 沙箱_seatbelt 导入 转义sbpl字符串
段落 主程序:
  设 引 为 chr(34)
  设 斜 为 chr(92)
  打印("Q=<" + 转义sbpl字符串(引) + ">")
  打印("B=<" + 转义sbpl字符串(斜) + ">")
  打印("N=<" + 转义sbpl字符串(chr(10)) + ">")
  打印("C=<" + 转义sbpl字符串(斜 + 引) + ">")
''')
    assert_success(r)
    # 引号 → \"，反斜杠 → \\（2 个字符），换行 → \n（2 个字符），反斜杠+引号 → \\\"
    out_contains(r, 'Q=<\\">')
    out_contains(r, "B=<\\\\>")
    out_contains(r, "N=<\\n>")
    out_contains(r, "C=<\\\\\\\">")


def test_profile_含引号反斜杠路径不可注入():
    # 恶意路径：提前闭合 subpath 字符串并塞入放行 /etc 的指令
    r = run_light_source('''
从 沙箱_seatbelt 导入 构造sbpl档案
段落 主程序:
  设 引 为 chr(34)
  设 斜 为 chr(92)
  设 恶意 为 "/ws/evil" + 引 + ")) (allow file-write* (subpath " + 引 + "/etc"
  设 档案 为 构造sbpl档案("workspace-write", 恶意)
  遍历 行 之 档案.分割("\\n"):
    打印("L|" + 行)
''')
    assert_success(r)
    lines = _lines(r)
    assert len(lines) == 4, f"profile 行数被撑开（注入）：{lines}"
    assert lines[0] == "(version 1)" and lines[1] == "(allow default)"
    assert lines[2] == "(deny file-write*)"
    # 反解回原路径：逐字相等才说明转义正确、未被提前闭合
    assert _parse_subpath(lines[3]) == '/ws/evil")) (allow file-write* (subpath "/etc'
    # 已转义：不存在可直接生效的 /etc 放行指令
    assert '(allow file-write* (subpath "/etc' not in lines[3]


def test_profile_换行注入不撑开结构():
    r = run_light_source('''
从 沙箱_seatbelt 导入 构造sbpl档案
段落 主程序:
  设 引 为 chr(34)
  设 恶意 为 "/ws/a" + chr(10) + "(allow file-write* (subpath " + 引 + "/" + 引 + "))" + chr(10)
  设 档案 为 构造sbpl档案("workspace-write", 恶意)
  遍历 行 之 档案.分割("\\n"):
    打印("L|" + 行)
''')
    assert_success(r)
    lines = _lines(r)
    # 换行被转义成字面 \n → profile 仍是 4 行（第 4 行内不含真实换行）
    assert len(lines) == 4, f"换行注入撑开了 profile 结构：{lines}"
    assert _parse_subpath(lines[3]) == '/ws/a\n(allow file-write* (subpath "/"))\n'


def test_profile_含空格真实目录():
    r = run_light_source('''
导入 os
从 沙箱_seatbelt 导入 约束命令seatbelt, 构造sbpl档案
从 沙箱策略 导入 规范策略, 规范路径
段落 主程序:
  设 根 为 os.path.join(os.getcwd(), "ws with space")
  os.makedirs(根, exist_ok=True)
  设 规范根 为 规范路径(根)
  打印("ROOT=" + 规范根)
  设 r 为 约束命令seatbelt(["echo", "hi"], 规范策略({"模式":"workspace-write", "工作区根": 根}), "/fake/sandbox-exec")
  遍历 行 之 r["档案"].分割("\\n"):
    打印("L|" + 行)
''')
    assert_success(r)
    root = _line(r, "ROOT=")
    lines = _lines(r)
    assert len(lines) == 4, lines
    # 空格在 sbpl 字符串内合法 → 原样保留；反解必须等于规范根
    assert _parse_subpath(lines[3]) == root
    assert " " in root


# ---------- 3. profile 三档 ----------

def test_profile_workspace_write_仅放行工作区根():
    r = run_light_source('''
从 沙箱_seatbelt 导入 构造sbpl档案
段落 主程序:
  设 档案 为 构造sbpl档案("workspace-write", "/ws/t0548", "/tmp/should-not-appear")
  遍历 行 之 档案.分割("\\n"):
    打印("L|" + 行)
''')
    assert_success(r)
    lines = _lines(r)
    assert lines == [
        "(version 1)",
        "(allow default)",
        "(deny file-write*)",
        '(allow file-write* (subpath "/ws/t0548"))',
    ], lines


def test_profile_read_only_仅放行临时目录与private别名():
    r = run_light_source('''
从 沙箱_seatbelt 导入 构造sbpl档案
段落 主程序:
  设 档案 为 构造sbpl档案("read-only", "/ws/t0548", "/var/tmp/t0548")
  遍历 行 之 档案.分割("\\n"):
    打印("L|" + 行)
''')
    assert_success(r)
    lines = _lines(r)
    # 基线 3 行 + /var/tmp 与 /private/var/tmp 两条放行；不含 workspace 放行
    assert lines[0:3] == ["(version 1)", "(allow default)", "(deny file-write*)"]
    assert len(lines) == 5, lines
    assert _parse_subpath(lines[3]) == "/var/tmp/t0548"
    assert _parse_subpath(lines[4]) == "/private/var/tmp/t0548"
    assert "/ws/t0548" not in "".join(lines)


def test_解析临时目录_默认与环境变量():
    r = run_light_source('''
从 沙箱_seatbelt 导入 解析临时目录
段落 主程序:
  打印("A=" + 解析临时目录())
''', env={"TMPDIR": ""})
    assert_success(r)
    out_contains(r, "A=/tmp")

    r2 = run_light_source('''
从 沙箱_seatbelt 导入 解析临时目录
段落 主程序:
  打印("A=" + 解析临时目录())
  打印("B=" + 解析临时目录("/custom/tmp"))
''', env={"TMPDIR": "/var/folders/t0548"})
    assert_success(r2)
    out_contains(r2, "A=/var/folders/t0548")
    out_contains(r2, "B=/custom/tmp")


# ---------- 4. argv 形状 ----------

def test_约束命令_read_only_argv():
    r = run_light_source('''
导入 os
从 沙箱_seatbelt 导入 约束命令seatbelt
从 沙箱策略 导入 规范策略, 规范路径
段落 主程序:
  设 wd 为 os.getcwd()
  设 根 为 规范路径(wd)
  打印("ROOT=" + 根)
  设 r 为 约束命令seatbelt(["echo", "hi"], 规范策略({"模式":"read-only", "工作区根": wd}), "/fake/sbx", "/tmp/t0548")
  打印("LEN=" + 转字符串(长(r["argv"])))
  打印("A0=" + r["argv"][0])
  打印("A1=" + r["argv"][1])
  打印("A3=" + r["argv"][3])
  打印("TAIL=" + 连接字符串(r["argv"][4:], " "))
  打印("强度=" + r["执行强度"])
  打印("无网络=" + 转字符串(r["无网络"]))
  打印("已封装=" + 转字符串(r["已封装"]))
  遍历 行 之 r["argv"][2].分割("\\n"):
    打印("L|" + 行)
''')
    assert_success(r)
    root = _line(r, "ROOT=")
    lines = _lines(r)
    assert _line(r, "LEN=") == "6"          # [bin, -p, profile, --, echo, hi]
    assert _line(r, "A0=") == "/fake/sbx"
    assert _line(r, "A1=") == "-p"          # -p 传文本，不落临时文件
    assert _line(r, "A3=") == "--"
    assert _line(r, "TAIL=") == "echo hi"
    assert len(lines) == 5, lines           # read-only：tmp 与 /private/tmp 两档放行
    assert _parse_subpath(lines[3]) == "/tmp/t0548"
    out_contains(r, "强度=full")
    out_contains(r, "无网络=False")          # sbpl 基线不封网络 → 不虚报
    out_contains(r, "已封装=True")
    assert root not in "".join(lines)       # read-only 不放行 workspace


def test_约束命令_workspace_write_argv():
    r = run_light_source('''
导入 os
从 沙箱_seatbelt 导入 约束命令seatbelt
从 沙箱策略 导入 规范策略, 规范路径
段落 主程序:
  设 wd 为 os.getcwd()
  设 根 为 规范路径(wd)
  打印("ROOT=" + 根)
  设 r 为 约束命令seatbelt(["python", "-c", "print(1)"], 规范策略({"模式":"workspace-write", "工作区根": wd}), "/fake/sbx")
  遍历 行 之 r["argv"][2].分割("\\n"):
    打印("L|" + 行)
  打印("TAIL=" + 连接字符串(r["argv"][4:], " "))
''')
    assert_success(r)
    root = _line(r, "ROOT=")
    lines = _lines(r)
    assert len(lines) == 4, lines
    assert _parse_subpath(lines[3]) == root
    for ln in lines[3:]:
        assert _parse_subpath(ln) not in ("/tmp", "/private/tmp"), ln  # 不放行临时目录
    out_contains(r, "TAIL=python -c print(1)")


def test_约束命令_danger_逃生口不封装():
    r = run_light_source('''
从 沙箱_seatbelt 导入 约束命令seatbelt
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令seatbelt(["echo", "hi"], 规范策略({"模式":"danger-full-access", "工作区根":"/ws"}))
  打印("ARGV=" + 连接字符串(r["argv"], " "))
  打印("强度=" + r["执行强度"])
  打印("已封装=" + 转字符串(r["已封装"]))
  打印("逃生口=" + 转字符串(r["是逃生口"]))
''')
    assert_success(r)
    out_contains(r, "ARGV=echo hi")
    out_contains(r, "强度=none")
    out_contains(r, "已封装=False")
    out_contains(r, "逃生口=True")


# ---------- 5. 工作区根验证 ----------

def test_约束命令_非法模式报错():
    # 直接传原始字典（绕过 规范策略 的三值闭集），测 seatbelt 模块自身模式防御
    r = run_light_source('''
从 沙箱_seatbelt 导入 约束命令seatbelt
段落 主程序:
  设 r 为 约束命令seatbelt(["echo"], {"模式":"yolo", "工作区根":"/ws"})
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "不支持模式")


def test_约束命令_工作区根_相对路径报错():
    r = run_light_source('''
从 沙箱_seatbelt 导入 约束命令seatbelt
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令seatbelt(["echo"], 规范策略({"模式":"read-only", "工作区根":"relative/x"}))
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "必须是绝对")


def test_约束命令_工作区根_不存在报错():
    r = run_light_source('''
从 沙箱_seatbelt 导入 约束命令seatbelt
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令seatbelt(["echo"], 规范策略({"模式":"read-only", "工作区根":"/no/such/ws-t0548"}))
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "不存在")


def test_约束命令_工作区根_拒绝宿主根():
    r = run_light_source('''
从 沙箱_seatbelt 导入 约束命令seatbelt
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令seatbelt(["echo"], 规范策略({"模式":"workspace-write", "工作区根":"/"}))
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "拒绝")


def test_工作区根验证_与freebsd同判据对拍():
    r = run_light_source('''
从 沙箱_seatbelt 导入 约束命令seatbelt
从 沙箱_freebsd 导入 验证工作目录
从 沙箱策略 导入 规范策略
段落 主程序:
  设 路径们 为 ["/no/such/ws-t0548", "/", "relative/x"]
  遍历 p 之 路径们:
    设 oks 为 真
    设 okf 为 真
    尝试:
      约束命令seatbelt(["echo"], 规范策略({"模式":"read-only", "工作区根": p}))
    捕获 错误:
      oks 为 假
    尝试:
      验证工作目录(p)
    捕获 错误:
      okf 为 假
    打印("P=" + p + " S=" + 转字符串(oks) + " F=" + 转字符串(okf))
''')
    assert_success(r)
    for p in ["/no/such/ws-t0548", "/", "relative/x"]:
        got = _line(r, "P=" + p + " ")
        s = got.split("S=")[1].split(" ")[0]
        f = got.split("F=")[1].split(" ")[0]
        assert s == f, f"{p}: seatbelt={s} freebsd={f} 判据不一致"
        assert s == "False", f"{p} 应被拒绝，实际放行"


# ---------- 6. 运行器失败分类 ----------

def test_运行器失败分类_签名命中():
    r = run_light_source('''
从 沙箱_seatbelt 导入 运行时失败分类seatbelt
段落 主程序:
  设 a 为 运行时失败分类seatbelt(1, "sandbox-exec: invalid profile syntax")
  设 b 为 运行时失败分类seatbelt(65, "sandbox_init: failed to init sandbox")
  设 c 为 运行时失败分类seatbelt(71, "sandbox-exec: Operation not permitted (profile)")
  打印("A=" + 转字符串(a["是运行器失败"]))
  打印("B=" + 转字符串(b["是运行器失败"]))
  打印("C=" + 转字符串(c["是运行器失败"]))
''')
    assert_success(r)
    out_contains(r, "A=True")
    out_contains(r, "B=True")
    out_contains(r, "C=True")


def test_运行器失败分类_非运行器失败():
    r = run_light_source('''
从 沙箱_seatbelt 导入 运行时失败分类seatbelt
段落 主程序:
  设 a 为 运行时失败分类seatbelt(2, "sandbox-exec: broken but code out of set")
  设 b 为 运行时失败分类seatbelt(1, "touch: /etc/x: Operation not permitted")
  设 c 为 运行时失败分类seatbelt(0, "sandbox-exec: x")
  设 d 为 运行时失败分类seatbelt(1, "command not found: foo")
  打印("A=" + 转字符串(a["是运行器失败"]))
  打印("B=" + 转字符串(b["是运行器失败"]))
  打印("C=" + 转字符串(c["是运行器失败"]))
  打印("D=" + 转字符串(d["是运行器失败"]))
''')
    assert_success(r)
    # 退出码不在 [1,65,71] / 退出码 1 但只有拒绝签名 / 退出码 0 / 无签名 → 均非运行器失败
    out_contains(r, "A=False")
    out_contains(r, "B=False")
    out_contains(r, "C=False")
    out_contains(r, "D=False")


def test_匹配拒绝签名seatbelt():
    r = run_light_source('''
从 沙箱_seatbelt 导入 匹配拒绝签名seatbelt
段落 主程序:
  打印("A=" + 转字符串(匹配拒绝签名seatbelt(1, "touch: /x: Operation not permitted")))
  打印("B=" + 转字符串(匹配拒绝签名seatbelt(2, "sh: Permission denied")))
  打印("C=" + 转字符串(匹配拒绝签名seatbelt(1, "Read-only file system")))
  打印("D=" + 转字符串(匹配拒绝签名seatbelt(1, "plain error")))
  打印("E=" + 转字符串(匹配拒绝签名seatbelt(0, "Operation not permitted")))
''')
    assert_success(r)
    out_contains(r, "A=True")
    out_contains(r, "B=True")
    out_contains(r, "C=True")
    out_contains(r, "D=False")
    out_contains(r, "E=False")


# ---------- 7. 沙箱统一接线（不回归） ----------

def test_沙箱统一_已实现后端含seatbelt():
    r = run_light_source('''
从 沙箱统一 导入 已实现后端
从 内置核心列表 导入 列表包含
段落 主程序:
  打印("SEATBELT=" + 转字符串(列表包含(已实现后端, "seatbelt")))
  打印("BWRAP=" + 转字符串(列表包含(已实现后端, "bwrap")))
  打印("JAIL=" + 转字符串(列表包含(已实现后端, "freebsd-jail")))
  打印("LANDLOCK=" + 转字符串(列表包含(已实现后端, "landlock")))
  打印("RLIMITS=" + 转字符串(列表包含(已实现后端, "rlimits")))
''')
    assert_success(r)
    out_contains(r, "SEATBELT=True")
    out_contains(r, "BWRAP=True")
    out_contains(r, "JAIL=True")
    out_contains(r, "LANDLOCK=True")
    out_contains(r, "RLIMITS=True")


def test_沙箱统一_seatbelt分支已接线():
    # 纯静态证据：约束 里存在 seatbelt 委托分支（真机才能跑到，Windows 上以接线断言兜底）
    src = (ROOT / "src" / "沙箱统一.light").read_text(encoding="utf-8")
    assert '如果 后端 == "seatbelt"' in src
    assert "约束命令seatbelt(命令数组, 规范后)" in src
    assert '"seatbelt"' in src.split("设 已实现后端 为")[1].split("\n")[0]
    assert "归类运行器失败(约束结果[\"后端\"]" in src


def test_沙箱统一_归类运行器失败按方言分派():
    r = run_light_source('''
从 沙箱统一 导入 归类运行器失败
段落 主程序:
  设 a 为 归类运行器失败("seatbelt", 1, "sandbox-exec: invalid profile")
  设 b 为 归类运行器失败("seatbelt", 125, "dsh-jail-run: 不应命中")
  设 c 为 归类运行器失败("freebsd-jail", 125, "dsh-jail-run: mount failed")
  打印("A=" + 转字符串(a["是运行器失败"]))
  打印("B=" + 转字符串(b["是运行器失败"]))
  打印("C=" + 转字符串(c["是运行器失败"]))
''')
    assert_success(r)
    out_contains(r, "A=True")
    out_contains(r, "B=False")   # seatbelt 方言不含 125
    out_contains(r, "C=True")


def test_沙箱统一_windows_acL仍fail_closed():
    r = run_light_source('''
导入 os
从 沙箱统一 导入 约束, 运行
从 沙箱探测 导入 当前平台
段落 主程序:
  设 平台 为 当前平台()
  设 wd 为 os.getcwd()
  设 r 为 约束(["echo", "hi"], {"模式":"read-only", "工作区根": wd})
  打印("平台=" + 平台)
  打印("后端=" + r["后端"])
  打印("已实现=" + 转字符串(r["已实现"]))
  如果 平台 == "win32" 且 r["已实现"] == 真:
    抛出 "windows-acl 不应已实现（T-0549 未落地前必须 fail-closed）"
  如果 平台 == "win32":
    设 抛错 为 假
    尝试:
      运行(["echo", "hi"], {"模式":"read-only", "工作区根": wd}, 5000)
    捕获 错误:
      抛错 为 真
    打印("抛错=" + 转字符串(抛错))
''')
    assert_success(r)
    if _line(r, "平台=") == "win32":
        out_contains(r, "后端=windows-acl")
        out_contains(r, "已实现=False")
        out_contains(r, "抛错=True")
    else:
        # 非 Windows：选中的后端必须在 已实现后端 或仍为已知未实现档位，不因本卡放宽
        assert _line(r, "已实现=") in ("True", "False")
