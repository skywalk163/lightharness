# -*- coding: utf-8 -*-
"""T-1340 门禁：原生字典列表包装 + 流块组装器字段回写。

## 背景（T-1320 上游阻塞）
1. `stdlib/内置核心字典.light` 的 字典键列表/值列表/项列表 旧实现是
   `list(映射.keys()/values()/items())`。原生腿把 `list(x)` 当单元素列表构造，
   得到嵌套列表；且原生 `表.values()` 返回空。HTTP 头因此变成畸形头名。
2. `src/流.light` 的 块组装器.确保 通过局部别名 `设 残块表 为 己.残块表`
   再下标赋值；原生腿字段字典读取是拷贝，不回写字段，块表始终为空，
   收口时抛「无法组装未知种类块: 空」。另外原生腿从字典取出的字符串视图
   直接相加会退化为数值 0，需先 `转字符串` 物化。

## 覆盖
1. 静态结构：三个字典列表函数均为遍历键构造，不再依赖 `.keys()/.values()/.items()`
   与 `list(...)`；流组装器保留 确保/写回 两处整表回写；全部 LF。
2. Python 腿：运行.py 探针覆盖空表/中文键/嵌套值/项二元形状/设置获取删除，
   以及 合并流块 的 text/reasoning/tool-call/精简 block-end/整块 block-end。
3. 原生腿：同一综合探针原生编译运行，输出逐行与 Python 腿一致（不再出现
   嵌套列表、0 文本或未知种类块异常）。
4. 说明：原生 `映射.pop(键)` 对形参副本不生效属既有 runtime 行为，本卡未改
   `字典删除`，故原生探针不钉删除语义，仅在 Python 腿钉删除不回归。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NATIVE_STUBS = os.path.join(ROOT, "native_stubs")
for _p in (ROOT, NATIVE_STUBS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import dual_track as dt  # noqa: E402
import native_compile_cache as ncc  # noqa: E402

pytestmark = pytest.mark.timeout(1200 if os.name == "nt" else 300)

DICT_LIGHT = os.path.join(ROOT, "stdlib", "内置核心字典.light")
STREAM_LIGHT = os.path.join(ROOT, "src", "流.light")

_COMMON_PROBE = '''从 内置核心字典 导入 字典键列表, 字典值列表, 字典项列表, 字典设置, 字典获取
从 JSON 导入 序列化JSON
从 流 导入 合并流块, 造块开始, 造文本增量, 造推理增量, 造工具调用增量, 造块结束, 造块结束精简, 造用量, 造用量块, 造结束, 造停止原因

段落 主程序:
  设 空表 为 {}
  打印("EMPTY=" + 序列化JSON([长(字典键列表(空表)), 长(字典值列表(空表)), 长(字典项列表(空表))]))

  设 表 为 ["甲": 1, "b": 2, "嵌套": ["x": 3]]
  设 键表 为 字典键列表(表)
  设 值表 为 字典值列表(表)
  设 项表 为 字典项列表(表)
  打印("KEYS=" + 序列化JSON(键表))
  打印("VALUES=" + 序列化JSON(值表))
  打印("ITEMS=" + 序列化JSON(项表))
  打印("ITEM_SHAPE=" + 序列化JSON([长(项表[0]), 项表[0][0], 项表[0][1]]))

  设 表2 为 ["a": 1]
  字典设置(表2, "b", 5)
  打印("GET=" + 转字符串(字典获取(表2, "b", 0)))

  设 帧表 为 [造块开始(0, "text"), 造文本增量(0, "你好"), 造文本增量(0, "世界"), 造块结束精简(0, ["type": "text"]), 造块开始(1, "reasoning"), 造推理增量(1, "想"), 造块结束精简(1, ["type": "reasoning"]), 造块开始(2, "tool-call"), 造工具调用增量(2, "call1", "echo", "{\\"a\\":"), 造工具调用增量(2, "call1", "echo", "1}"), 造块结束精简(2, ["type": "tool-call", "id": "call1", "name": "echo"]), 造块开始(3, "text"), 造文本增量(3, "整块"), 造块结束(3, ["type": "text", "text": "整块覆盖"]), 造用量块(造用量(3, 4)), 造结束(造停止原因())]
  设 块表 为 合并流块(帧表)
  打印("BLOCKS=" + 序列化JSON(块表))
'''

_EXPECTED = {
    "EMPTY": "[0, 0, 0]",
    "KEYS": '["甲", "b", "嵌套"]',
    "VALUES": '[1, 2, {"x": 3}]',
    "ITEMS": '[["甲", 1], ["b", 2], ["嵌套", {"x": 3}]]',
    "ITEM_SHAPE": '[2, "甲", 1]',
    "GET": "5",
    "BLOCKS": '[{"type": "text", "text": "你好世界"}, {"type": "reasoning", "text": "想"}, {"type": "tool-call", "id": "call1", "name": "echo", "arguments": "{\\"a\\":1}"}, {"type": "text", "text": "整块覆盖"}]',
}

_DELETE_PROBE = '''从 内置核心字典 导入 字典设置, 字典删除, 字典包含键, 字典键列表
从 JSON 导入 序列化JSON
段落 主程序:
  设 表 为 ["a": 1]
  字典设置(表, "b", 2)
  字典删除(表, "a")
  打印("DEL=" + 序列化JSON([字典包含键(表, "a"), 字典包含键(表, "b"), 字典键列表(表)]))
'''


def _env(extra=None):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    lm = dt.light_merge_root()
    if lm:
        env.setdefault("LIGHT_MERGE", lm)
    if os.name == "nt":
        tmp = r"G:\t"
        if os.path.isdir(tmp):
            env.setdefault("TMP", tmp)
            env.setdefault("TEMP", tmp)
    if extra:
        env.update(extra)
    return env


def _native_paths():
    return dt.native_leg_paths(include_gate0=False) + [
        os.path.join(ROOT, "src"),
        os.path.join(ROOT, "stdlib"),
    ]


def _assert_lf(path):
    assert b"\r\n" not in Path(path).read_bytes(), "必须为 LF: " + str(path)


def _run_python_probe(tmp_path, text, name):
    probe = tmp_path / name
    probe.write_text(text, encoding="utf-8", newline="\n")
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "运行.py"), str(probe)],
        capture_output=True, timeout=240, cwd=str(tmp_path), env=_env(),
    )
    out = (proc.stdout.decode("utf-8", "replace")
           + proc.stderr.decode("utf-8", "replace"))
    assert proc.returncode == 0, out[-3000:]
    return out


def _kv(out):
    result = {}
    for ln in out.splitlines():
        if "=" in ln and not ln.startswith(" "):
            k, v = ln.split("=", 1)
            result[k.strip()] = v.strip()
    return result


# ---------------------------------------------------------------------------
# 1. 结构与行尾
# ---------------------------------------------------------------------------
def test_structure_pure_light_dict_lists_and_stream_writeback():
    d = Path(DICT_LIGHT).read_text(encoding="utf-8")
    start = d.find("段落 字典键列表(")
    end = d.find("段落 字典包含键(")
    assert start != -1 and end > start
    impl = d[start:end]
    for fn in ("段落 字典键列表(", "段落 字典值列表(", "段落 字典项列表("):
        assert fn in impl, "缺少实现: " + fn
    for gone in (".keys()", ".values()", ".items()", "list("):
        assert gone not in impl, "字典列表包装仍依赖原生不可靠写法: " + gone
    assert impl.count("遍历 键 之 映射:") == 3, impl
    assert "结果.追加([键, 映射[键]])" in impl

    s = Path(STREAM_LIGHT).read_text(encoding="utf-8")
    assert "段落 确保(索引, 块种类):" in s
    assert "段落 写回(索引, 残块):" in s
    assert "设 残块表 为 己.残块表" not in s, "旧局部别名写法未清除"
    assert "设 己.残块表 为 新表" in s
    assert "转字符串(残块[\"文本\"]) + 转字符串(块[\"text\"])" in s
    assert "转字符串(残块[\"参数增量\"]) + 转字符串(块[\"argumentsDelta\"])" in s

    for p in (DICT_LIGHT, STREAM_LIGHT, __file__):
        _assert_lf(p)


# ---------------------------------------------------------------------------
# 2. Python 腿回归
# ---------------------------------------------------------------------------
def test_python_leg_dict_helpers_and_assembler(tmp_path):
    out = _run_python_probe(tmp_path, _COMMON_PROBE, "probe_common.light")
    kv = _kv(out)
    for key, expected in _EXPECTED.items():
        assert kv.get(key) == expected, (key, kv.get(key), out[-2000:])


def test_python_leg_dict_delete_still_works(tmp_path):
    out = _run_python_probe(tmp_path, _DELETE_PROBE, "probe_delete.light")
    kv = _kv(out)
    assert kv.get("DEL") == '[false, true, ["b"]]', out[-1200:]


# ---------------------------------------------------------------------------
# 3. 原生腿回归
# ---------------------------------------------------------------------------
def test_native_dict_helpers_and_assembler(tmp_path):
    if not dt.light_merge_root() or not os.path.isdir(
            os.path.join(dt.light_merge_root() or "", "stdlib")):
        pytest.skip("light-merge/stdlib 不存在，无法原生编译（本机未配 light 编译器）")
    src = tmp_path / "probe_native_common.light"
    src.write_text(_COMMON_PROBE, encoding="utf-8", newline="\n")
    exe = ncc.compile_cached(
        str(src), str(tmp_path / "probe_native_common.exe"),
        search_paths=_native_paths(), optimize_level=0,
    )
    assert os.path.isfile(exe) and os.path.getsize(exe) > 0
    proc = dt.run_native(exe, timeout=120, env=_env())
    out = (proc.stdout or "") + (proc.stderr or "")
    assert proc.returncode == 0, out[-3000:]
    kv = _kv(out)
    for key, expected in _EXPECTED.items():
        assert kv.get(key) == expected, (key, kv.get(key), out[-2000:])