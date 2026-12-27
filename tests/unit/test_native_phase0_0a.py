# -*- coding: utf-8 -*-
"""T-0924 / Phase 0a：stdlib 三桶、依赖族扫描、门面对照表脚本与报告。"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CI_DIR = os.path.join(ROOT, "scripts", "ci")
if CI_DIR not in sys.path:
    sys.path.insert(0, CI_DIR)

import llvm_stdlib_readiness as rdy  # noqa: E402


def _load_doc_json():
    with open(os.path.join(ROOT, "docs", "native_phase0_0a.md"), encoding="utf-8") as fh:
        text = fh.read()
    blocks = re.findall(r"```json\s*\n(.*?)\n```", text, re.S)
    for b in reversed(blocks):
        if '"compile_entry"' in b:
            return text, json.loads(b)
    raise AssertionError("0a 报告缺少机器可读 JSON 附录")


def test_三桶计数自洽且与主线一致():
    _, data = _load_doc_json()
    assert data["total"] == 92
    assert data["ready"] + data["rejected"] + data["other"] == 92
    assert len(data["buckets"][rdy.BUCKET_OK]) == data["ready"]
    assert len(data["buckets"][rdy.BUCKET_REJECTED]) == data["rejected"]
    assert len(data["buckets"][rdy.BUCKET_OTHER]) == data["other"]
    assert len(data["details"]) == 92
    names = [d["module"] for d in data["details"]]
    assert len(set(names)) == 92
    # stdlib 顶层 .light 实测就是 92 个
    actual = sorted(f[:-6] for f in os.listdir(os.path.join(ROOT, "stdlib")) if f.endswith(".light"))
    assert sorted(names) == actual
    assert data["compile_entry"] == "light compile --backend llvm-typed"
    assert data["ready"] == 88 and data["rejected"] == 4 and data["other"] == 0


def test_桶与原因类别口径合法():
    _, data = _load_doc_json()
    for d in data["details"]:
        assert d["bucket"] in rdy.BUCKETS
        assert d["path"] == "stdlib/%s.light" % d["module"]
        assert os.path.isfile(os.path.join(ROOT, d["path"]))
        if d["bucket"] == rdy.BUCKET_OK:
            assert d["reason_category"] == "ok"
        elif d["bucket"] == rdy.BUCKET_REJECTED:
            assert d["reason_category"] in ("python_import", "decl0_shell", "unsupported_native")
            assert d.get("detail")
        else:
            assert d["reason_category"] == "other_error"
            assert d.get("other_category") in ("语句层", "类型层", "同名段冲突", "搜索路径", "其它")
            assert d.get("minimal_repro")
    rej = [d for d in data["details"] if d["bucket"] == rdy.BUCKET_REJECTED]
    assert sum(1 for d in rej if d["reason_category"] == "python_import") == 3
    assert sum(1 for d in rej if d["reason_category"] == "decl0_shell") == 1
    assert sum(1 for d in rej if d["reason_category"] == "unsupported_native") == 0
    decl0 = next(d for d in rej if d["reason_category"] == "decl0_shell")
    assert decl0["module"] == "外部命令" and "decl 0 空壳" in decl0["detail"] and "时间管理" in decl0["detail"]


def test_拒绝与其它错误归类器():
    assert rdy.classify_rejection(
        "原生（llvm-typed）编译错误: '选择器' 导入了 Python 生态/标准库模块 'ssl'")[0] == "python_import"
    assert rdy.classify_rejection("该模块是 decl 0 空壳（原生腿不加载 Python 实现）")[0] == "decl0_shell"
    assert rdy.classify_rejection("未定义的段落：路径护栏错误。原生后端暂不支持")[0] == "unsupported_native"
    assert rdy.classify_rejection("完全无关的报错")[0] is None
    assert rdy.classify_other_error("第 12 行 意外的令牌，解析失败") == "语句层"
    assert rdy.classify_other_error("参数 类型不匹配 TypeError") == "类型层"
    assert rdy.classify_other_error("同名段重定义 duplicate definition") == "同名段冲突"
    assert rdy.classify_other_error("模块未找到：foo") == "搜索路径"
    assert rdy.classify_other_error("未知崩溃") == "其它"


def test_依赖族扫描真依赖文件与去重口径():
    dep = rdy.dependency_scan(ROOT)
    assert dep["total_files"] == 45
    assert dep["src_total"] == 295 and dep["stdlib_total"] == 92
    assert dep["scanned_total"] == 387
    assert sum(1 for f in dep["files"] if f["path"].startswith("src/")) == 27
    assert sum(1 for f in dep["files"] if f["path"].startswith("stdlib/")) == 18
    assert len({f["path"] for f in dep["files"]}) == 45
    assert dep["sum_family_entries"] == sum(x["count"] for x in dep["by_family"])
    assert len(dep["by_family"]) == 6
    families = {x["family"] for x in dep["by_family"]}
    assert "asyncio 事件循环" not in families
    assert "socket / selectors / ssl" in families
    assert "subprocess / threading" in families
    assert "os / sys / time" in families
    assert "re 正则" in families
    for f in dep["files"]:
        assert f["python_imports"], f["path"]
        assert f["families"], f["path"]
        # JSON / HTTP / Base64 视为光明模块，不得算 Python 生态
        for light_name in ("JSON", "HTTP", "Base64"):
            assert light_name not in f["python_imports"]
    # 同一文件多族重复计入口径：至少有 1 个文件跨族
    assert any(len(f["families"]) > 1 for f in dep["files"])


def test_门面对照表覆盖已有与缺失清单():
    with open(os.path.join(ROOT, "docs", "native_phase0_0a.md"), encoding="utf-8") as fh:
        text = fh.read()
    existing = ["os", "sys", "time", "re", "socket", "selectors", "errno", "inspect", "JSON", "Base64", "HTTP",
                "subprocess", "threading"]
    missing = ["ssl", "codecs", "urllib.parse", "urllib.request", "asyncio",
               "ctypes", "traceback", "locale", "tempfile", "shutil", "signal", "queue", "math", "datetime"]
    for n in existing:
        assert "| `%s` | 是 |" % n in text
    for n in missing:
        assert "| `%s` | 否 |" % n in text
    # 导出形态明确区分段落式与属性式
    assert "| `os` | 是 | 段落式 |" in text
    assert "| `HTTP` | 是 | 属性式" in text
    assert "| `subprocess` | 是 | 段落式 |" in text
    assert "| `threading` | 是 | 段落式 |" in text
    # 已有门面在 light-merge/stdlib 中真实存在（环境缺兄弟仓时跳过路径断言）
    lm = rdy.light_merge_stdlib(ROOT)
    if lm and os.path.isdir(lm):
        for n in existing:
            assert os.path.isfile(os.path.join(lm, n + ".light"))
        for n in missing:
            assert not os.path.isfile(os.path.join(lm, n + ".light"))


def test_报告摘要与脚本可执行():
    text, data = _load_doc_json()
    assert "三桶合计 = 92（可编 88 / 明确拒绝 4 / 其它错误 0）" in text
    assert "真依赖文件 = 45 个（src 27 + stdlib 18）" in text
    assert "| **88" not in text
    assert os.path.isfile(os.path.join(CI_DIR, "llvm_stdlib_readiness.py"))
    # 单模块 --help 不触发编译
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(CI_DIR, "llvm_stdlib_readiness.py"), "--help"],
                       capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0
    assert "--json" in r.stdout and "--dump-deps" in r.stdout
    assert data["buckets"][rdy.BUCKET_OK] == sorted(data["buckets"][rdy.BUCKET_OK])