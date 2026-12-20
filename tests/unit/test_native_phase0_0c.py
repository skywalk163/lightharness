# -*- coding: utf-8 -*-
"""T-0926 / Phase 0c：基线 fixture、录制回放 LLM mock、Python 依赖终版清单、开发环境自检。"""
import http.client
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CI_DIR = os.path.join(ROOT, "scripts", "ci")
FIX = os.path.join(ROOT, "tests", "fixtures", "native_phase0")
if CI_DIR not in sys.path:
    sys.path.insert(0, CI_DIR)

import llvm_stdlib_readiness as rdy  # noqa: E402
import native_phase0_inventory as inv  # noqa: E402


def _load_json(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return json.load(fh)


def _load_replay_module():
    path = os.path.join(FIX, "replay_llm.py")
    spec = importlib.util.spec_from_file_location("native_phase0_replay_llm", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sse_kind(frame):
    data = frame.get("data", "")
    if data == "[DONE]":
        return "[DONE]"
    try:
        obj = json.loads(data)
    except Exception:
        return "other"
    if isinstance(obj, dict) and obj.get("种类"):
        return obj["种类"]
    if isinstance(obj, dict) and obj.get("choices"):
        for ch in obj["choices"]:
            delta = ch.get("delta") or {}
            if delta.get("content"):
                return "assistant_delta"
    return "other"


def test_基线fixture存在且结构可校验():
    b = _load_json("baseline_flow.json")
    steps = b["steps"]
    assert [s["name"] for s in steps] == ["login", "create_session", "chat_stream", "session_detail"]
    inv_ = b["expected_invariants"]
    assert steps[0]["response"]["status"] == inv_["login_status"] == 200
    assert steps[0]["response"]["contains_webui"] is inv_["login_contains_webui"] is True
    assert steps[1]["response"]["status"] == inv_["create_session_status"] == 200
    assert steps[1]["response"]["body"]["id"] == "session_baseline_0001"
    chat = steps[2]["response"]
    assert chat["status"] == inv_["chat_stream_status"] == 200
    assert chat["content_type"].startswith(inv_["chat_stream_content_type_prefix"])
    frames = chat["sse_frames"]
    assert len(frames) == inv_["sse_frame_count"] == 10
    kinds = [_sse_kind(f) for f in frames]
    assert kinds == inv_["sse_kinds"]
    assert kinds[-1] == "[DONE]" and inv_["done_frame_present"] is True
    # 工具调用帧完整：工具名 + 参数
    tool_frame = None
    for f in frames:
        if f.get("data", "").startswith("{"):
            o = json.loads(f["data"])
            if o.get("种类") == "工具调用":
                tool_frame = o
                break
    assert tool_frame is not None
    assert tool_frame["工具名"] == inv_["tool_name"] == "读文件"
    assert json.loads(tool_frame["参数"])["路径"] == inv_["tool_args_path"] == "pytest.ini"
    # 工具结果帧存在且已截断脱敏
    result_frame = next(json.loads(f["data"]) for f in frames
                        if f.get("data", "").startswith("{") and json.loads(f["data"]).get("种类") == "工具结果")
    inner = json.loads(result_frame["结果"])
    assert inner.get("截断") is True
    # 会话详情/JSONL 快照
    detail = steps[3]["response"]["body"]
    assert detail["id"] == "session_baseline_0001"
    roles = [m["角色"] for m in detail["消息"]]
    assert roles == inv_["session_message_roles"]
    assert detail["消息"][-1]["内容"] == inv_["final_assistant_text"]
    assert [r["角色"] for r in b["session_jsonl_snapshot"]] == ["user", "assistant"]
    assert all(r["状态"] for r in b["session_jsonl_snapshot"])


def test_基线fixture已脱敏():
    text = open(os.path.join(FIX, "baseline_flow.json"), encoding="utf-8").read()
    assert "fixture-token-0a0b0c" not in text
    assert "fixture-key-not-real" not in text
    for pat in ("Authorization", "Bearer ", "sk-", '"api_key"'):
        assert pat not in text, pat
    # 采集机绝对路径不残留
    assert "G:\\\\t\\\\nat0" not in text and "G:\\t\\nat0" not in text


def test_录制回放mock数据脱敏且可纯函数回放():
    rec = _load_json("mock_llm_recordings.json")
    assert rec["sanitized"] is True
    text = json.dumps(rec, ensure_ascii=False)
    for pat in ("Authorization", "Bearer ", "sk-", '"api_key"'):
        assert pat not in text, pat
    assert len(rec["recordings"]) == 2
    code = open(os.path.join(FIX, "replay_llm.py"), encoding="utf-8").read()
    assert "127.0.0.1" in code  # 只绑定本机回环，不访问外网
    mod = _load_replay_module()
    llm = mod.ReplayLLM()
    b1 = {"model": "fixture-model", "stream": True, "messages": [{"role": "user", "content": "读取 pytest.ini 并总结"}]}
    ev1, _ = llm.events(b1)
    joined = json.dumps(ev1, ensure_ascii=False)
    assert "先读取配置文件。" in joined and "读文件" in joined and "pytest.ini" in joined
    b2 = {"model": "fixture-model", "stream": True,
          "messages": [{"role": "user", "content": "读取 pytest.ini 并总结"},
                       {"role": "assistant", "content": ""},
                       {"role": "tool", "content": "ok"}]}
    ev2, _ = llm.events(b2)
    assert "配置已读取，基线完成。" in json.dumps(ev2, ensure_ascii=False)
    # 消息匹配确定、无网络调用
    assert llm.calls == ["round-1-tool-call", "round-2-final-text"]
    assert llm.match(b1)["id"] == "round-1-tool-call"
    assert llm.match(b2)["id"] == "round-2-final-text"


def test_录制回放mock本地服务器可被原生产物调用且不访问外网(monkeypatch):
    orig_cc = socket.create_connection

    def guard_cc(address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise AssertionError("mock 回放禁止外网连接：%s" % (address,))
        return orig_cc(address, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", guard_cc)
    orig_connect = socket.socket.connect

    def guard_connect(self, address):
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise AssertionError("mock 回放禁止外网连接：%s" % (address,))
        return orig_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guard_connect)
    mod = _load_replay_module()
    srv = mod.ReplayServer().start()
    try:
        assert srv.endpoint.startswith("http://127.0.0.1:%d/" % srv.port)
        conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
        body = {"model": "fixture-model", "stream": True,
                "messages": [{"role": "user", "content": "读取 pytest.ini 并总结"}]}
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        conn.request("POST", "/v1/chat/completions", body=payload,
                     headers={"Content-Type": "application/json"})
        r = conn.getresponse()
        raw = r.read().decode("utf-8")
        assert r.status == 200
        assert r.getheader("Content-Type", "").startswith("text/event-stream")
        assert "读文件" in raw and "pytest.ini" in raw and "data: [DONE]" in raw
        conn.close()
        # 非流式回放
        conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
        body2 = {"model": "fixture-model", "stream": False,
                 "messages": [{"role": "user", "content": "hi"}, {"role": "tool", "content": "ok"}]}
        payload2 = json.dumps(body2, ensure_ascii=False).encode("utf-8")
        conn.request("POST", "/v1/chat/completions", body=payload2,
                     headers={"Content-Type": "application/json"})
        r2 = conn.getresponse()
        obj = json.loads(r2.read().decode("utf-8"))
        assert r2.status == 200
        assert obj["choices"][0]["message"]["content"] == "配置已读取，基线完成。"
        assert obj["choices"][0]["finish_reason"] == "stop"
        conn.close()
    finally:
        srv.stop()
    # CLI 入口可用
    res = subprocess.run([sys.executable, os.path.join(FIX, "replay_llm.py"), "--help"],
                         capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert res.returncode == 0
    assert "--port-file" in res.stdout


def test_终版清单与主线文件数一致且每文件有批次():
    data = _load_json("inventory_55.json")
    assert data["total_files"] == 51
    assert data["src_files"] == 30 and data["stdlib_files"] == 21
    assert data["scanned_total_light"] == 384
    files = data["files"]
    assert len(files) == 51
    assert len({f["path"] for f in files}) == 51
    assert sum(1 for f in files if f["dir"] == "src") == 30
    assert sum(1 for f in files if f["dir"] == "stdlib") == 21
    assert set(data["batch_counts"]) == {"批0", "批A", "批B", "批C", "批D"}
    assert sum(data["batch_counts"].values()) == 51
    counted = {}
    for f in files:
        assert f["path"].endswith(".light")
        assert os.path.isfile(os.path.join(ROOT, f["path"])), f["path"]
        assert f["python_imports"], f["path"]
        assert f["families"], f["path"]
        assert f["batch"] in ("批0", "批A", "批B", "批C", "批D")
        expect_disp = "降级桩" if f["batch"] in ("批0", "批D") else "纯光明化"
        assert f["disposal"] == expect_disp
        avail, miss = set(f["facade_available"]), set(f["facade_missing"])
        assert not (avail & miss)
        assert avail | miss == set(f["python_imports"])
        counted[f["batch"]] = counted.get(f["batch"], 0) + 1
    assert counted == data["batch_counts"]
    # 脚本重跑结果与 fixture 一致
    live = inv.build(ROOT)
    assert live["total_files"] == 51
    live_map = {f["path"]: (f["batch"], f["disposal"]) for f in live["files"]}
    doc_map = {f["path"]: (f["batch"], f["disposal"]) for f in files}
    assert live_map == doc_map
    assert live["batch_counts"] == data["batch_counts"]


def test_0c报告覆盖清单与开发环境自检():
    with open(os.path.join(ROOT, "docs", "native_phase0_0c.md"), encoding="utf-8") as fh:
        text = fh.read()
    data = _load_json("inventory_55.json")
    for f in data["files"]:
        assert "`%s`" % f["path"] in text
    for marker in ("开发环境自检清单", "行尾", "TMP/TEMP", "编译器路径", "light-merge 路径",
                   "录制-回放 LLM mock", "真后端行为基线", "终版 51 文件清单"):
        assert marker in text, marker
    assert "去重后真依赖 = 51 文件（src 30 + stdlib 21）" in text


def test_开发环境自检_行尾与工具链():
    # 本次新增/修改的文本文件必须为 LF（无 CRLF）
    targets = [
        "scripts/ci/llvm_stdlib_readiness.py",
        "scripts/ci/native_closure_diff.py",
        "scripts/ci/native_phase0_inventory.py",
        "docs/native_phase0_0a.md",
        "docs/native_phase0_0b.md",
        "docs/native_phase0_0c.md",
        "tests/unit/test_native_phase0_0a.py",
        "tests/unit/test_native_phase0_0b.py",
        "tests/unit/test_native_phase0_0c.py",
        "tests/fixtures/native_phase0/replay_llm.py",
        "tests/fixtures/native_phase0/baseline_flow.json",
        "tests/fixtures/native_phase0/mock_llm_recordings.json",
        "tests/fixtures/native_phase0/inventory_55.json",
    ]
    for rel in targets:
        p = os.path.join(ROOT, rel)
        assert os.path.isfile(p), rel
        raw = open(p, "rb").read()
        assert b"\r\n" not in raw, "CRLF 行尾：%s" % rel
    # 工具链自检：兄弟仓存在时应能定位 light 编译器
    lm = rdy.light_merge_stdlib(ROOT)
    if lm and os.path.isdir(lm):
        assert rdy.resolve_light_command() is not None, "找不到 light 编译器"
        assert os.path.isdir(os.path.join(ROOT, "stdlib"))
    # Windows 短 TMP/TEMP 自检：G:\t 存在时通过（其它平台跳过）
    if os.name == "nt":
        assert os.path.isdir(r"G:\t") or os.environ.get("NATIVE_PHASE0_TMP"), "缺少短临时目录 G:\\t"
    # 基线/mock/清单 fixture 全部存在
    for name in ("baseline_flow.json", "mock_llm_recordings.json", "replay_llm.py", "inventory_55.json"):
        assert os.path.isfile(os.path.join(FIX, name)), name