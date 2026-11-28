# -*- coding: utf-8 -*-
"""T-0547：沙箱后端 bwrap（bubblewrap）纯逻辑对拍。

覆盖任务卡要求的五类纯逻辑用例（任何机器可跑，不真启 bwrap）：
  1. 二进制解析钩子：测试钩子 → 环境变量 DSH_BWRAP_BIN → 默认 /usr/bin/bwrap；
  2. argv 构造三档：read-only（--ro-bind + --tmpfs）/ workspace-write（--bind）
     / danger-full-access（逃生口不封装，原样返回命令）；
  3. 工作区根验证：绝对、词法无 ..、存在、拒绝宿主根（与 沙箱_freebsd 同款判据对拍）；
  4. 运行器失败分类：退出码 [1, 125] + 致命签名 ["bwrap: ", "Failed to create new namespace"]；
  5. danger 逃生口：沙箱_bwrap 与 沙箱统一.约束 两级均不封装。
另含接入证据：沙箱统一 已实现后端 列表含 bwrap 且既有三后端不回归。

判据与 tests/unit/test_沙箱策略.py 同口径（assert_success/assert_failure + out_contains），
不比既有判据更松。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "unit"))

from test_support import (  # noqa: E402
    run_light_source, assert_success, assert_failure, out_contains,
)


def _line(r, prefix: str) -> str:
    """提取 stdout 中以 prefix 开头的行的剩余部分（去掉 prefix）。"""
    for ln in r.stdout.splitlines():
        if ln.startswith(prefix):
            return ln[len(prefix):]
    raise AssertionError(f"输出里找不到 {prefix!r} 行：\n{r.output[-1500:]}")


# ---------- 1. 二进制解析钩子 ----------

def test_解析bwrap二进制_默认():
    r = run_light_source('''
从 沙箱_bwrap 导入 解析bwrap二进制
段落 主程序:
  打印("P=" + 解析bwrap二进制())
''')
    assert_success(r)
    out_contains(r, "P=/usr/bin/bwrap")


def test_解析bwrap二进制_环境变量():
    r = run_light_source('''
从 沙箱_bwrap 导入 解析bwrap二进制
段落 主程序:
  打印("P=" + 解析bwrap二进制())
''', env={"DSH_BWRAP_BIN": "/opt/bwrap-t0547"})
    assert_success(r)
    out_contains(r, "P=/opt/bwrap-t0547")


def test_解析bwrap二进制_测试钩子优先():
    r = run_light_source('''
从 沙箱_bwrap 导入 解析bwrap二进制
段落 主程序:
  打印("P=" + 解析bwrap二进制("/fake/bwrap-t0547"))
''')
    assert_success(r)
    out_contains(r, "P=/fake/bwrap-t0547")


def test_探测bwrap可用_假路径不可用():
    r = run_light_source('''
从 沙箱_bwrap 导入 探测bwrap可用
段落 主程序:
  打印("A=" + 转字符串(探测bwrap可用("/no/such/bwrap-t0547")))
''')
    assert_success(r)
    out_contains(r, "A=False")


# ---------- 2. argv 构造三档 ----------

def test_约束命令_read_only_argv():
    r = run_light_source('''
导入 os
从 沙箱_bwrap 导入 约束命令bwrap
从 沙箱策略 导入 规范策略, 规范路径
段落 主程序:
  设 wd 为 os.getcwd()
  设 根 为 规范路径(wd)
  打印("ROOT=" + 根)
  设 r 为 约束命令bwrap(["echo", "hi"], 规范策略({"模式":"read-only", "工作区根": wd}))
  打印("ARGV=" + 连接字符串(r["argv"], " "))
  打印("强度=" + r["执行强度"])
  打印("无网络=" + 转字符串(r["无网络"]))
  打印("已封装=" + 转字符串(r["已封装"]))
''')
    assert_success(r)
    root = _line(r, "ROOT=")
    argv = _line(r, "ARGV=")
    # workspace 只读绑定（--ro-bind 根 根）
    assert "--ro-bind " + root + " " + root in argv, argv
    # 唯一可写：tmpfs /tmp
    assert "--tmpfs /tmp" in argv, argv
    # 系统目录只读绑定
    assert "--ro-bind /usr /usr" in argv, argv
    # 网络隔离与命令透传
    assert "--unshare-net" in argv, argv
    assert argv.endswith("-- echo hi"), argv
    # read-only 不出现读写绑定（"--bind" 非 "--ro-bind" 子串，可安全断言）
    assert "--bind" not in argv, argv
    out_contains(r, "强度=full")
    out_contains(r, "无网络=True")
    out_contains(r, "已封装=True")


def test_约束命令_workspace_write_argv():
    r = run_light_source('''
导入 os
从 沙箱_bwrap 导入 约束命令bwrap
从 沙箱策略 导入 规范策略, 规范路径
段落 主程序:
  设 wd 为 os.getcwd()
  设 根 为 规范路径(wd)
  打印("ROOT=" + 根)
  设 r 为 约束命令bwrap(["echo", "hi"], 规范策略({"模式":"workspace-write", "工作区根": wd}))
  打印("ARGV=" + 连接字符串(r["argv"], " "))
''')
    assert_success(r)
    root = _line(r, "ROOT=")
    argv = _line(r, "ARGV=")
    # workspace 读写绑定（--bind 根 根）
    assert "--bind " + root + " " + root in argv, argv
    # 其余系统目录仍只读
    assert "--ro-bind /usr /usr" in argv, argv
    # workspace-write 不挂 tmpfs（workspace 本身可写）
    assert "--tmpfs" not in argv, argv
    assert argv.endswith("-- echo hi"), argv


def test_约束命令_danger_逃生口不封装():
    r = run_light_source('''
从 沙箱_bwrap 导入 约束命令bwrap
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令bwrap(["echo", "hi"], 规范策略({"模式":"danger-full-access", "工作区根":"/ws"}))
  打印("ARGV=" + 连接字符串(r["argv"], " "))
  打印("强度=" + r["执行强度"])
  打印("已封装=" + 转字符串(r["已封装"]))
  打印("逃生口=" + 转字符串(r["是逃生口"]))
''')
    assert_success(r)
    # 唯一逃生口：不封装，命令原样返回
    out_contains(r, "ARGV=echo hi")
    out_contains(r, "强度=none")
    out_contains(r, "已封装=False")
    out_contains(r, "逃生口=True")


# ---------- 3. 工作区根验证 ----------

def test_约束命令_非法模式报错():
    # 直接传原始字典（绕过 规范策略 的三值闭集校验），测 bwrap 模块自身的
    # 模式防御分支：模式不在 bwrap 词汇（read-only/workspace-write）即拒绝
    r = run_light_source('''
从 沙箱_bwrap 导入 约束命令bwrap
段落 主程序:
  设 r 为 约束命令bwrap(["echo"], {"模式":"yolo", "工作区根":"/ws"})
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "不支持模式")


def test_约束命令_工作区根_相对路径报错():
    r = run_light_source('''
从 沙箱_bwrap 导入 约束命令bwrap
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令bwrap(["echo"], 规范策略({"模式":"read-only", "工作区根":"relative/x"}))
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "必须是绝对")


def test_约束命令_工作区根_不存在报错():
    r = run_light_source('''
从 沙箱_bwrap 导入 约束命令bwrap
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令bwrap(["echo"], 规范策略({"模式":"read-only", "工作区根":"/no/such/ws-t0547"}))
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "不存在")


def test_约束命令_工作区根_拒绝宿主根():
    r = run_light_source('''
从 沙箱_bwrap 导入 约束命令bwrap
从 沙箱策略 导入 规范策略
段落 主程序:
  设 r 为 约束命令bwrap(["echo"], 规范策略({"模式":"read-only", "工作区根":"/"}))
  打印("不应到达")
''')
    assert_failure(r)
    out_contains(r, "拒绝")


def test_工作区根验证_与freebsd同判据对拍():
    # 同一批路径：bwrap 约束命令内部校验（复用 沙箱_freebsd.验证工作目录）
    # 与 沙箱_freebsd.验证工作目录 直接调用判定必须一致（共享实现、同款判据：
    # 绝对、词法无 ..、存在、拒绝宿主根），不存在放宽或收紧。
    r = run_light_source('''
从 沙箱_bwrap 导入 约束命令bwrap
从 沙箱_freebsd 导入 验证工作目录
从 沙箱策略 导入 规范策略
段落 主程序:
  设 路径们 为 ["/no/such/ws-t0547", "/", "relative/x"]
  遍历 p 之 路径们:
    设 okb 为 真
    设 okf 为 真
    尝试:
      约束命令bwrap(["echo"], 规范策略({"模式":"read-only", "工作区根": p}))
    捕获 错误:
      okb 为 假
    尝试:
      验证工作目录(p)
    捕获 错误:
      okf 为 假
    打印("P=" + p + " B=" + 转字符串(okb) + " F=" + 转字符串(okf))
''')
    assert_success(r)
    for p in ["/no/such/ws-t0547", "/", "relative/x"]:
        line = _line(r, "P=" + p + " ")
        b = line.split("B=")[1].split(" ")[0]
        f = line.split("F=")[1].split(" ")[0]
        assert b == f, f"{p}: bwrap={b} freebsd={f} 判据不一致"
        # 三个路径都必须被拒（不存在 / 宿主根 / 相对路径）
        assert b == "False", f"{p} 应被拒绝，实际放行"


# ---------- 4. 运行器失败分类 ----------

def test_运行器失败分类_签名命中():
    r = run_light_source('''
从 沙箱_bwrap 导入 运行时失败分类bwrap
段落 主程序:
  设 a 为 运行时失败分类bwrap(1, "bwrap: failed to create mount namespace")
  设 b 为 运行时失败分类bwrap(125, "Failed to create new namespace: Operation not permitted")
  打印("A=" + 转字符串(a["是运行器失败"]))
  打印("B=" + 转字符串(b["是运行器失败"]))
''')
    assert_success(r)
    out_contains(r, "A=True")
    out_contains(r, "B=True")


def test_运行器失败分类_非运行器失败():
    r = run_light_source('''
从 沙箱_bwrap 导入 运行时失败分类bwrap
段落 主程序:
  设 a 为 运行时失败分类bwrap(1, "command not found: foo")
  设 b 为 运行时失败分类bwrap(2, "bwrap: something broke")
  设 c 为 运行时失败分类bwrap(0, "bwrap: x")
  打印("A=" + 转字符串(a["是运行器失败"]))
  打印("B=" + 转字符串(b["是运行器失败"]))
  打印("C=" + 转字符串(c["是运行器失败"]))
''')
    assert_success(r)
    # 退出码 1 但无致命签名 → 命令自身失败；退出码 2 不在集合；退出码 0 不判
    out_contains(r, "A=False")
    out_contains(r, "B=False")
    out_contains(r, "C=False")


# ---------- 5. 拒绝签名匹配 ----------

def test_匹配拒绝签名():
    r = run_light_source('''
从 沙箱_bwrap 导入 匹配拒绝签名bwrap
段落 主程序:
  打印("A=" + 转字符串(匹配拒绝签名bwrap(1, "write failed: read-only file system")))
  打印("B=" + 转字符串(匹配拒绝签名bwrap(1, "operation not permitted")))
  打印("C=" + 转字符串(匹配拒绝签名bwrap(1, "plain error")))
  打印("D=" + 转字符串(匹配拒绝签名bwrap(0, "read-only file system")))
''')
    assert_success(r)
    out_contains(r, "A=True")
    out_contains(r, "B=True")
    out_contains(r, "C=False")
    out_contains(r, "D=False")


# ---------- 6. 沙箱统一接入（不回归） ----------

def test_沙箱统一_已实现后端含bwrap():
    r = run_light_source('''
从 沙箱统一 导入 已实现后端
从 内置核心列表 导入 列表包含
段落 主程序:
  打印("BWRAP=" + 转字符串(列表包含(已实现后端, "bwrap")))
  打印("JAIL=" + 转字符串(列表包含(已实现后端, "freebsd-jail")))
  打印("LANDLOCK=" + 转字符串(列表包含(已实现后端, "landlock")))
  打印("RLIMITS=" + 转字符串(列表包含(已实现后端, "rlimits")))
''')
    assert_success(r)
    out_contains(r, "BWRAP=True")
    out_contains(r, "JAIL=True")
    out_contains(r, "LANDLOCK=True")
    out_contains(r, "RLIMITS=True")


def test_沙箱统一_danger逃生口不回归():
    r = run_light_source('''
从 沙箱统一 导入 约束
段落 主程序:
  设 r 为 约束(["echo", "hi"], {"模式":"danger-full-access", "工作区根":"/ws"})
  打印("后端=" + r["后端"])
  打印("已实现=" + 转字符串(r["已实现"]))
  打印("逃生口=" + 转字符串(r["是逃生口"]))
  打印("argv=" + 连接字符串(r["argv"], " "))
''')
    assert_success(r)
    out_contains(r, "后端=none")
    out_contains(r, "已实现=True")
    out_contains(r, "逃生口=True")
    out_contains(r, "argv=echo hi")
