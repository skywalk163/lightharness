# -*- coding: utf-8 -*-
"""T-1030 门禁：stdlib/字符串处理.light 纯光明实现。

校验：
  1. 非 decl 0 空壳、导出面保持 104 项、批 A 消费方实际使用的 13 个接口均有真实段落；
  2. 原生编译 + 运行探针，与 `stdlib/字符串处理.py` 源码腿逐行对拍；
  3. 关键消费方原生编译复测：`src/工作区路径.light`、`src/文件引用.light` 打通；
     其余消费方即使仍被别的门面/核心模块卡住，也不再归因 `字符串处理`。
"""
from __future__ import annotations

import importlib.util
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
STR_LIGHT = os.path.join(ROOT, "stdlib", "字符串处理.light")
STR_PY = os.path.join(ROOT, "stdlib", "字符串处理.py")

if NATIVE_STUBS not in sys.path:
    sys.path.insert(0, NATIVE_STUBS)

import dual_track as dt  # noqa: E402

CONSUMER_NAMES = (
    "字符转ASCII", "截取", "匹配正则", "长度", "查找", "去除空格", "字符串到列表",
    "替换", "去空格", "包含", "URL编码", "URL解码", "合并成行",
)
UNIMPLEMENTED_EXPORTS = (
    "字符串哈希", "格式化", "格式化f字符串", "格式化为百分比",
    "格式化为科学计数法", "格式化字典", "格式化数字", "转义",
)


def _read_light():
    with open(STR_LIGHT, encoding="utf-8") as f:
        return f.read()


def _paragraph_names(text):
    return re.findall(r"(?m)^\s*段落\s+([^\s(:]+)", text)


def _export_names(text):
    names = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("导出 "):
            names.extend(tok for tok in s[len("导出 "):].replace("。", " ").split())
    return names


def _load_python_leg():
    spec = importlib.util.spec_from_file_location("字符串处理_源码腿", STR_PY)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_string_processing_light_is_real_implementation_not_decl_shell():
    text = _read_light()
    names = _paragraph_names(text)
    assert len(names) >= 100, f"字符串处理.light 段落数过少（疑似空壳）：{len(names)}"
    exports = _export_names(text)
    assert len(exports) == 104, f"导出面应保持 104 项，实际 {len(exports)}"
    for name in CONSUMER_NAMES:
        assert name in names, f"消费方接口缺少纯光明实现：{name}"
    for name in UNIMPLEMENTED_EXPORTS:
        assert name in exports, f"不得静默删除导出：{name}"
        assert name not in names, f"{name} 若已补齐请同步更新本测试台账"
    assert "\r\n" not in text, "字符串处理.light 必须保持 LF 行尾"
    # 内部段落均带“内部”前缀，避免误导出/撞名
    internal = [n for n in names if n.startswith("内部")]
    assert len(internal) >= 8


def _native_paths():
    lm = dt.light_merge_stdlib()
    if not lm or not dt.light_merge_root():
        pytest.skip("light-merge/stdlib 不存在，无法原生编译")
    return dt.native_leg_paths(include_gate0=False)


def test_string_processing_core_interfaces_match_python_leg(tmp_path):
    paths = _native_paths()
    py = _load_python_leg()

    def b(v):
        return "真" if v else "假"

    probe_lines = [
        '转字符串(字符转ASCII("A")) + "," + 转字符串(字符转ASCII("你"))',
        '转字符串(长度("你好abc"))',
        '截取("abcdef", 2, 4) + "|" + 截取("abcdef", 2)',
        '转字符串(匹配正则("abc123", "^[a-z]+[0-9]+$")) + "," + 转字符串(匹配正则("123", "^[a-z]+")) + "," + 转字符串(匹配正则("' + "a" * 64 + '", "^[0-9a-f]{64}$"))',
        '转字符串(查找("abcdef", "cd")) + "," + 转字符串(查找("abc", "zz")) + "," + 转字符串(包含("abcdef", "cd")) + "," + 转字符串(包含("abc", "zz"))',
        '"[" + 去除空格("  hi  ") + "][" + 去空格(" x ") + "]"',
        '列表到字符串(字符串到列表("a中b"), "|") + "|" + 列表到字符串(分割("a  b\\tc"), "|") + "|" + 列表到字符串(分割("a,b,,c", ","), "|")',
        '替换("a-b-c", "-", "/") + "|" + 替换("a-b-c", "-", "/", 1)',
        '合并成行(["x", "y"], "|") + "|" + 反转("abc") + "|" + 大写("aBc") + "|" + 小写("aBc") + "|" + 大小写互换("AbC") + "|" + 首字母大写("hELLO") + "|" + 标题("hello world")',
        '左对齐("ab", 5, ".") + "|" + 右对齐("ab", 5, ".") + "|" + 居中("ab", 6, ".") + "|" + 填充前导("42", 5) + "|" + 填充前导("-42", 5)',
        'URL编码("a b/中~") + "|" + URL解码("a%20b/%E4%B8%AD~")',
        'Base64编码("hello 你好") + "|" + Base64解码("aGVsbG8g5L2g5aW9")',
        'Base32编码("hello") + "|" + Base32解码("NBSWY3DP")',
        '十六进制编码("A中") + "|" + 十六进制解码("41e4b8ad")',
        'HTML编码("<a & \\"b\\">") + "|" + HTML解码("&lt;a&gt;")',
        '列表到字符串(分割成行("a\\nb\\r\\nc\\n"), "|") + "|" + 去除指定字符("xxabxx", "x") + "|" + 格式化整数(5, 3) + "|" + 转字符串(字符串转数字("42"))',
    ]
    expected = [
        f"{py.字符转ASCII('A')},{py.字符转ASCII('你')}",
        str(py.长度("你好abc")),
        py.截取("abcdef", 2, 4) + "|" + py.截取("abcdef", 2),
        ",".join([
            b(py.匹配正则("abc123", "^[a-z]+[0-9]+$")),
            b(py.匹配正则("123", "^[a-z]+")),
            b(py.匹配正则("a" * 64, "^[0-9a-f]{64}$")),
        ]),
        f"{py.查找('abcdef', 'cd')},{py.查找('abc', 'zz')},{b(py.包含('abcdef', 'cd'))},{b(py.包含('abc', 'zz'))}",
        f"[{py.去除空格('  hi  ')}][{py.去空格(' x ')}]",
        "|".join(py.字符串到列表("a中b")) + "|" + "|".join(py.分割("a  b\tc")) + "|" + "|".join(py.分割("a,b,,c", ",")),
        py.替换("a-b-c", "-", "/") + "|" + py.替换("a-b-c", "-", "/", 1),
        "|".join([
            py.合并成行(["x", "y"], "|"), py.反转("abc"), py.大写("aBc"), py.小写("aBc"),
            py.大小写互换("AbC"), py.首字母大写("hELLO"), py.标题("hello world"),
        ]),
        "|".join([
            py.左对齐("ab", 5, "."), py.右对齐("ab", 5, "."), py.居中("ab", 6, "."),
            py.填充前导("42", 5), py.填充前导("-42", 5),
        ]),
        py.URL编码("a b/中~") + "|" + py.URL解码("a%20b/%E4%B8%AD~"),
        py.Base64编码("hello 你好") + "|" + py.Base64解码("aGVsbG8g5L2g5aW9"),
        py.Base32编码("hello") + "|" + py.Base32解码("NBSWY3DP"),
        py.十六进制编码("A中") + "|" + py.十六进制解码("41e4b8ad"),
        py.HTML编码('<a & "b">') + "|" + py.HTML解码("&lt;a&gt;"),
        "|".join(py.分割成行("a\nb\r\nc\n")) + "|" + py.去除指定字符("xxabxx", "x") + "|" + py.格式化整数(5, 3) + "|" + str(py.字符串转数字("42")),
    ]

    probe_src = (
        "从 字符串处理 导入 字符转ASCII, 长度, 截取, 匹配正则, 查找, 包含, 去除空格, 去空格, "
        "字符串到列表, 替换, 分割, 合并成行, URL编码, URL解码, 反转, 大写, 小写, 大小写互换, "
        "首字母大写, 标题, 左对齐, 右对齐, 居中, 填充前导, Base64编码, Base64解码, Base32编码, "
        "Base32解码, 十六进制编码, 十六进制解码, HTML编码, HTML解码, 列表到字符串, 分割成行, "
        "去除指定字符, 格式化整数, 字符串转数字\n"
        "段落 主():\n"
        + "".join(f"  打印({line})\n" for line in probe_lines)
        + "  返回 0\n主()\n"
    )
    src_path = tmp_path / "probe_string_facade.light"
    out_path = tmp_path / "probe_string_facade.exe"
    src_path.write_text(probe_src, encoding="utf-8", newline="\n")
    produced = dt.compile_native_light(
        str(src_path), str(out_path), search_paths=paths, optimize_level=0,
    )
    assert produced and os.path.isfile(produced)
    p = dt.run_native(produced, timeout=30)
    assert p.returncode == 0, p.stdout + p.stderr
    actual = [line.strip() for line in p.stdout.strip().splitlines() if line.strip()]
    assert len(actual) == len(expected), (actual, expected)
    for i, (a, e) in enumerate(zip(actual, expected)):
        assert a == e, f"第 {i + 1} 行两腿不一致：native={a!r} python={e!r}"


def test_consumers_native_compile_no_longer_blocked_by_string_processing(tmp_path):
    paths = _native_paths()
    # 已打通的关键消费方：必须能原生编译
    for rel in ("src/工作区路径.light", "src/文件引用.light"):
        produced = dt.compile_native_light(
            os.path.join(ROOT, rel), str(tmp_path / (os.path.basename(rel) + ".exe")),
            search_paths=paths, optimize_level=0,
        )
        assert produced and os.path.isfile(produced), rel
    # 其余消费方即使仍被别的门面/核心模块卡住，也不得再报 字符串处理 阻塞
    for rel in ("src/交付呈现.light", "src/客户端RPC.light", "src/插件管理.light", "src/路径规则.light"):
        try:
            dt.compile_native_light(
                os.path.join(ROOT, rel), str(tmp_path / (os.path.basename(rel) + ".exe")),
                search_paths=paths, optimize_level=0,
            )
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            assert "模块 '字符串处理'" not in msg, f"{rel} 仍被字符串处理阻塞：{msg[:300]}"
    resolved = dt.resolve_import("字符串处理", paths)
    assert resolved == "stdlib/字符串处理.light", resolved