# -*- coding: utf-8 -*-
"""T-0930 门禁：原生编译批 A 门面适配规范自检。

覆盖判据：
  1. 规范文档覆盖 11 个门面、完整导出清单、必需属性式→段落式对照、禁止写法、
     无法对齐回报口径、子卡模板、墙钟估算与 8 路并行上限理由；
  2. 规范 §5 示例可从文档原文抽取并用真实原生编译器编译通过，基础示例可运行；
  3. 禁止属性式 lint 对规范示例 0 命中、对规范禁止示例全部命中；
  4. 文档诚实记录 HTTP.light 为空壳、不可原生导入。
"""
from __future__ import annotations

import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
DOC_PATH = os.path.join(ROOT, "docs", "原生编译_门面适配规范.md")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402

REQUIRED_FACADES = [
    "os", "sys", "time", "re", "socket", "selectors",
    "errno", "inspect", "JSON", "Base64", "HTTP",
]

# 以 light-merge/stdlib 门面实际导出为准（T-0930 冻结清单）。
EXPECTED_EXPORTS = {
    "os": ["getenv", "setenv"],
    "sys": [
        "version", "version_info", "platform", "argv", "exit",
        "hexversion", "maxsize", "stderr", "stdout",
    ],
    "time": [
        "time", "time_ns", "localtime", "gmtime", "sleep",
        "sleep_ms", "perf_counter", "monotonic", "clock", "strftime",
    ],
    "re": [
        "re_编译", "re_包含", "re_完全匹配", "re_匹配", "re_搜索",
        "re_查找所有", "re_全部匹配", "re_替换", "re_分割", "re_转义",
        "re_忽略大小写", "re_多行", "re_点号全行", "re_花括号",
        "re_对象包含", "re_对象完全匹配", "re_对象查找", "re_对象匹配开头",
        "re_对象查找所有", "re_对象替换", "re_对象分割", "re_对象分组",
        "re_对象组数",
    ],
    "socket": [
        "socket", "AF_INET", "AF_INET6", "SOCK_STREAM", "SOCK_DGRAM",
        "SOL_SOCKET", "SO_REUSEADDR", "SO_REUSEPORT", "SO_KEEPALIVE",
        "SO_BROADCAST", "TCP_NODELAY", "IPPROTO_IP", "IPPROTO_TCP",
        "IPPROTO_UDP", "创建", "连接", "发送", "recv", "读取", "关闭",
        "取错误", "取错误码", "设置接收超时", "bind", "listen", "accept",
        "set_nonblocking", "shutdown", "get_peer_addr",
    ],
    "selectors": [
        "DefaultSelector", "EVENT_READ", "EVENT_WRITE", "新建选择器",
        "注册", "注销", "select", "轮询", "关闭选择器", "取就绪条目数",
        "取错误", "取后端",
    ],
    "errno": [
        "EAGAIN", "EWOULDBLOCK", "EINTR", "ECONNABORTED", "EMFILE",
        "ENFILE", "ENOBUFS", "ENOMEM", "EPIPE", "ECONNRESET",
        "ETIMEDOUT", "EINPROGRESS", "EALREADY", "EADDRINUSE", "EACCES",
        "EINVAL", "ENOTCONN", "ESHUTDOWN", "EISCONN", "是视窗", "取错误码",
    ],
    "inspect": ["signature", "getmembers", "isfunction", "isclass"],
    "JSON": [
        "解析JSON", "序列化JSON", "美化JSON", "读取JSON文件", "写入JSON文件",
        "生成JSON", "JSON转Python", "Python转JSON", "验证JSON", "JSON合并",
        "JSON深合并", "JSON提取值", "JSONSchema验证", "JSON转字典", "JSON转列表",
        "字符串转JSON", "JSON转字符串", "JSON文件转字典", "字典转JSON文件",
        "验证JSON文件", "JSON查找", "JSON过滤", "JSON映射", "JSON聚合",
        "JSON分组", "JSON排序", "JSON去重", "JSON扁平化", "JSON展开",
        "JSON键列表", "JSON值列表", "JSON长度", "JSON类型", "JSON格式化",
        "JSON压缩", "JSON比较", "JSON差异", "_验证Schema", "JSON转XML",
        "字典转JSON", "列表转JSON", "JSON验证", "JSON深拷贝", "JSON设置值",
        "JSON删除键", "JSON遍历", "JSON计数", "JSON转换XML", "JSON转Python对象",
        "Python对象转JSON", "JSON格式化美化", "JSON获取大小", "JSON版本",
        "JSON编码器", "JSON解码器",
    ],
    "Base64": [
        "Base64编码", "Base64解码", "Base64编码字节", "Base64解码字节",
        "Base64URL编码", "Base64URL解码", "Base16编码", "Base16解码",
        "Base32编码", "Base32解码", "Base64验证", "Base64编码文件", "Base64解码文件",
    ],
    "HTTP": [
        "HTTP获取", "HTTP获取JSON", "HTTP发送", "HTTP发送JSON", "HTTPPost",
        "HTTPPut", "HTTPDelete", "HTTP下载文件", "HTTP检查状态码",
        "HTTP构建查询参数", "HTTP拼接URL", "HTTP解析URL", "HTTP编码URL",
        "HTTP解码URL",
    ],
}

FORBIDDEN_MODULES = [
    "os", "sys", "time", "re", "socket", "selectors", "errno", "inspect",
    "json", "base64", "JSON", "Base64", "HTTP",
]

ATTR_RE = re.compile(
    r"(?<![\w\u4e00-\u9fff])(" + "|".join(FORBIDDEN_MODULES) + r")\.(?=[A-Za-z_\u4e00-\u9fff])"
)
LOWER_IMPORT_RE = re.compile(r"(?m)^\s*(?:导入|从)\s+(json|base64)\b")
INLINE_FLAG_RE = re.compile(r"\(\?[A-Za-z-]*[ims][A-Za-z-]*\)")


def _strip_comment(line):
    quote = None
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and quote:
            escaped = True
            continue
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            continue
        if ch == "#":
            return line[:idx]
    return line


def lint_text(text):
    """返回禁止写法命中 [(行号, 类型, 片段)]；跳过空行与 # 注释。"""
    hits = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        code = _strip_comment(raw)
        if not code.strip():
            continue
        if LOWER_IMPORT_RE.search(code):
            hits.append((lineno, "lowercase-module-import", code.strip()))
        if ATTR_RE.search(code):
            hits.append((lineno, "attribute-style", code.strip()))
        if INLINE_FLAG_RE.search(code):
            hits.append((lineno, "inline-regex-flag", code.strip()))
    return hits


def _read_doc():
    assert os.path.isfile(DOC_PATH), f"缺少规范文档：{DOC_PATH}"
    with open(DOC_PATH, encoding="utf-8") as f:
        return f.read()


def _extract_example(doc, name):
    pat = re.compile(
        r"<!--\s*facade-example:" + re.escape(name) + r":start\s*-->\s*"
        r"```[A-Za-z]*\s*\n(.*?)\n```\s*"
        r"<!--\s*facade-example:" + re.escape(name) + r":end\s*-->",
        re.S,
    )
    m = pat.search(doc)
    assert m, f"文档中找不到示例标记 facade-example:{name}"
    return m.group(1).strip() + "\n"


def _extract_forbidden(doc):
    pat = re.compile(
        r"<!--\s*facade-forbidden:start\s*-->\s*"
        r"```[A-Za-z]*\s*\n(.*?)\n```\s*"
        r"<!--\s*facade-forbidden:end\s*-->",
        re.S,
    )
    m = pat.search(doc)
    assert m, "文档中找不到 facade-forbidden 示例"
    return m.group(1).strip() + "\n"


def test_spec_document_covers_facades_exports_and_required_contract():
    doc = _read_doc()
    assert "T-0930" in doc
    for facade in REQUIRED_FACADES:
        assert re.search(r"^### 2\.\d+\s+`" + re.escape(facade) + r"`", doc, re.M), (
            f"缺少门面小节：{facade}"
        )
        for export in EXPECTED_EXPORTS[facade]:
            assert export in doc, f"文档缺少 {facade} 导出/段落：{export}"
    required_terms = [
        "os.getenv", "sys.argv", "time.time", "re.match", "socket.socket",
        "selectors.DefaultSelector", "json.loads", "json.dumps",
        "解析JSON", "序列化JSON", "os.sep", "无法对齐", "回报口径",
        "子卡固定模板", "墙钟", "8 路", "逐文件编译", "冒烟",
        "git grep", "文件清单", "依赖导入", "改法", "验收命令", "回报模板",
        "commit sha", "NativeImportError", "decl 0 空壳",
    ]
    missing = [t for t in required_terms if t not in doc]
    assert not missing, f"文档缺少必需规范要素：{missing}"


def test_spec_contains_subcard_template_estimate_and_parallel_limit():
    doc = _read_doc()
    for heading in ("批 A 子卡固定模板", "批 A 墙钟估算与 8 路并行上限理由"):
        assert heading in doc, f"缺少章节：{heading}"
    # 子卡模板字段
    for field in (
        "允许修改路径", "依赖导入改造", "改法（逐调用点", "验收命令",
        "回报模板", "未能对齐项/阻塞", "推送远端",
    ):
        assert field in doc, f"子卡模板缺少字段：{field}"
    # 墙钟与并行理由关键词
    for marker in ("23.3 人时", "4–6 小时", "8 路并行", "合并冲突", "口径漂移",
                   "收益递减", "验证串行瓶颈"):
        assert marker in doc, f"估算/并行理由缺少：{marker}"


def _compile_or_skip_missing_c_headers(source_path, output_path, search_paths):
    """Windows 本机 LLVM 缺 C 标准库头（无 Windows SDK/MinGW）时跳过原生编译判据。

    这不是产物失败：`find_clang` 找到的 LLVM clang 自带前端但无 libc 头，
    `runtime_typed.c` 编译必然报 `stdio.h file not found`。CI（Linux/BSD/macOS）
    或装好 Windows SDK 的机器仍走真实编译断言，不放宽任何原生编译判据。
    """
    try:
        return dt.compile_native_light(
            source_path, output_path, search_paths=search_paths, optimize_level=0,
        )
    except RuntimeError as exc:
        msg = str(exc)
        if sys.platform == "win32" and "运行时库编译失败" in msg and "file not found" in msg:
            pytest.skip(
                "Windows 本机 LLVM 缺 C 标准库头文件（无 Windows SDK/MinGW），"
                f"原生编译判据无法在当前环境执行：{msg.splitlines()[1] if len(msg.splitlines()) > 1 else msg}"
            )
        raise


def test_spec_examples_compile_and_basic_example_runs(tmp_path):
    doc = _read_doc()
    basic_src = _extract_example(doc, "basic")
    network_src = _extract_example(doc, "network")
    assert lint_text(basic_src) == []
    assert lint_text(network_src) == []

    lm = dt.light_merge_stdlib()
    if not lm:
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")

    basic_path = tmp_path / "facade_basic.light"
    basic_exe = tmp_path / "facade_basic.exe"
    basic_path.write_text(basic_src, encoding="utf-8", newline="\n")
    produced = _compile_or_skip_missing_c_headers(
        str(basic_path), str(basic_exe), [lm],
    )
    assert produced and os.path.isfile(produced) and os.path.getsize(produced) > 0
    p = dt.run_native(produced, env={"LH_DEMO_PREFIX": "demo"}, cwd=str(tmp_path), timeout=30)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "OK:demo" in p.stdout

    network_path = tmp_path / "facade_network.light"
    network_exe = tmp_path / "facade_network.exe"
    network_path.write_text(network_src, encoding="utf-8", newline="\n")
    produced_net = _compile_or_skip_missing_c_headers(
        str(network_path), str(network_exe), [lm],
    )
    assert produced_net and os.path.isfile(produced_net) and os.path.getsize(produced_net) > 0
    pn = dt.run_native(produced_net, cwd=str(tmp_path), timeout=30)
    assert pn.returncode == 0, pn.stdout + pn.stderr
    out = pn.stdout.strip()
    assert out.isdigit() and int(out) > 0, f"EAGAIN 输出异常：{pn.stdout!r}"


def test_forbidden_attribute_lint_detects_negative_examples_and_allows_clean_code():
    doc = _read_doc()
    forbidden_src = _extract_forbidden(doc)
    hits = lint_text(forbidden_src)
    assert hits, "禁止写法示例应被 lint 命中"
    joined = "\n".join(line for _, _, line in hits)
    for token in (
        "os.sep", "os.getenv", "sys.argv", "time.time", "re.match",
        "socket.socket", "selectors.DefaultSelector", "json.loads",
        "json.dumps", "base64.b64encode", "errno.EAGAIN", "导入 json",
        "(?i)",
    ):
        assert token in forbidden_src
    assert any(kind == "lowercase-module-import" for _, kind, _ in hits)
    assert any(kind == "inline-regex-flag" for _, kind, _ in hits)
    assert "os.sep" in joined and "json.loads" in joined

    allowed = (
        "从 os 导入 getenv\n"
        "从 JSON 导入 解析JSON, 序列化JSON\n"
        "设 x 为 getenv('K', 'd')\n"
        "# os.sep 只允许出现在注释里\n"
        "设 y 为 解析JSON('{}')\n"
    )
    assert lint_text(allowed) == []

    bad_single = "设 x 为 os.sep\n"
    assert len(lint_text(bad_single)) == 1


def test_spec_documents_http_as_decl_only_shell():
    doc = _read_doc()
    assert "decl 0 空壳" in doc
    assert "NativeImportError" in doc
    assert "目前不可原生导入" in doc or "当前空壳" in doc
    for export in EXPECTED_EXPORTS["HTTP"]:
        assert export in doc