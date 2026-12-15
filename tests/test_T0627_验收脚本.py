# -*- coding: utf-8 -*-
"""T-0627：五症状端到端验收脚本的护栏。

两件事：
1) 静态：脚本必须只依赖标准库、跑**真服务**（不许 HARNESS_WEB_MOCK=1 把服务端换成桩）、
   必须有 --base 与五行结论 / 三档退出码。
2) 真机：真的把 scripts/webui_smoke.py 跑一遍（自己起真服务 + 模型上游桩制造静默），
   断言五项判据全绿、输出正好五行结论。
"""

import glob
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "webui_smoke.py")


def _src():
    assert os.path.exists(SCRIPT), "缺 scripts/webui_smoke.py"
    return open(SCRIPT, encoding="utf-8").read()


def test_脚本静态契约_标准库与真服务():
    src = _src()
    assert "import requests" not in src and "from requests" not in src, "冒烟脚本必须零第三方依赖"
    for mod in ("urllib.request", "http.server", "json", "subprocess"):
        assert mod in src, "缺少标准库依赖: " + mod
    # 红线：它跑的就是真服务。允许声明 HARNESS_WEB_MOCK=0，绝不允许开 1。
    assert 'HARNESS_WEB_MOCK": "0"' in src, "必须显式关掉服务端 mock"
    assert 'HARNESS_WEB_MOCK": "1"' not in src, "不许把服务端换成 mock（红线）"
    assert "examples/运行Web服务器.light" in src, "必须拉起真实服务入口"
    assert '"--base"' in src and '"--stall"' in src, "缺 --base / --stall"
    # 三档退出码 + 五行结论
    assert "return 0 if passed == len(c) else 1" in src, "退出码必须按五项判据给 0/1"
    assert "return 2" in src, "启动/环境失败必须是 2"
    for i, title in enumerate(("误报断连", "运行中可停止", "插话不丢", "切走", "断线续流"), start=1):
        assert str(i) + " " + title in src, "五行结论缺第 %d 行: %s" % (i, title)
    # 缺口必须显式登记：T-0627 时登记为后续卡 T-0628，该缺口已由 T-0631 补齐
    #   （脚本里把「已知缺口」换成 STEER_MESSAGE_LAYER_FIXED_BY 常量，消息层可见转为硬判据）。
    #   这里同时要求「有登记」和「有补齐卡号」，防止后续把这条判据悄悄删掉。
    assert ("KNOWN_GAP_STEER_MESSAGE_LAYER" in src or
            "STEER_MESSAGE_LAYER_FIXED_BY" in src), "插话消息层缺口必须显式登记"
    assert "T-0628" in src or "T-0631" in src, "缺口必须点明后续/补齐卡号"


def test_脚本判据函数不依赖网络():
    sys.path.insert(0, os.path.dirname(SCRIPT))
    try:
        import webui_smoke as smoke
    finally:
        sys.path.pop(0)
    # 空档：不足两帧不参与判定（切走那一刻本来就是人为断流）
    assert smoke._max_gap([]) is None
    assert smoke._max_gap([{"t": 1.0}]) is None
    assert smoke._max_gap([{"t": 1.0}, {"t": 3.0}, {"t": 3.5}]) == 2.0
    # 提前 DONE：[DONE] 落在整段静默之前 = 30s 误报形态
    early = [{"t": 10.0, "raw": "id: 1\ndata: [DONE]"}, {"t": 40.0, "raw": "x"}]
    late = [{"t": 10.0, "raw": "id: 1"}, {"t": 50.0, "raw": "id: 2\ndata: [DONE]"}]
    assert smoke._early_done(early, 36) is True
    assert smoke._early_done(late, 36) is False
    assert smoke._early_done([], 36) is True
    assert smoke._frame_kind(": keepalive 1.0") == "keepalive"
    assert smoke._frame_kind('data: {"种类": "心跳"}') == "心跳"
    assert smoke._frame_kind("data: [DONE]") == "done"


@pytest.mark.timeout(240)
def test_冒烟脚本真服务五项全绿(tmp_path):
    """真跑一遍：起真服务（真 HTTP/SSE/会话库），上游桩制造 18s 静默。

    18s 足够跨过 10s 保活周期两次、够切走再续流；默认 36s 由人工跑并落 reports/。
    """
    env = dict(os.environ)
    tmp_root = r"C:\t" if os.name == "nt" else "/tmp"
    env["TEMP"] = tmp_root
    env["TMP"] = tmp_root
    env.setdefault("LIGHT_MERGE", os.path.join(os.path.dirname(ROOT), "light-merge"))
    proc = subprocess.run(
        [sys.executable, SCRIPT, "--base", "http://127.0.0.1:8000", "--stall", "18",
         "--keepalive-max", "15", "--no-report"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=230)
    out = (proc.stdout or "") + (proc.stderr or "")
    lines = [l for l in (proc.stdout or "").splitlines() if re.match(r"^[1-5] ", l)]
    assert proc.returncode == 0, "五项未全绿（rc=%s）:\n%s" % (proc.returncode, out[-3000:])
    assert len(lines) == 5, "结论必须是五行:\n" + out[-2000:]
    for line in lines:
        assert "PASS" in line, "有症状未过: " + line
        assert "FAIL" not in line, "有症状未过: " + line
    # 五行各自的关键量必须被真的打出来（不是写死的字符串）
    assert "最大帧空档" in lines[0] and "提前 DONE=False" in lines[0]
    assert "/queue 忙=True" in lines[1]
    assert "终答回显=True" in lines[2] and "判据见 T-0631" in lines[2]
    assert "user=True" in lines[3] and "assistant片段=True" in lines[3]
    assert "续流帧 seq=" in lines[4]


def test_真机证据已落_reports():
    """五症状的红线是"每条都要有一条真机证据"——证据文件必须进仓，且内容是 36s 那一次。"""
    files = sorted(glob.glob(os.path.join(ROOT, "reports", "webui-smoke-*.json")))
    assert files, "reports/ 下没有 webui-smoke-*.json 证据"
    picked = None
    for path in files:
        data = json.load(open(path, encoding="utf-8"))
        if float(data.get("stall", 0)) >= 36:
            picked = (path, data)
    assert picked, "没有 stall>=36 的那次真机证据（30s 误报必须用 >30s 的静默证）"
    path, data = picked
    assert all(data["checks"].values()), "证据里五项判据不是全绿: %s" % (path, data["checks"])
    m = data["metrics"]
    assert m["max_frame_gap_s"] <= 15, "静默期帧空档不允许超过 15s"
    assert m["early_done"] is False, "证据里 [DONE] 提前了"
    assert m["queue_busy"] is True, "运行中没有可停止判据"
    assert m["steer_in_context"] is True, "插话没进上下文"
    assert m["steer_in_session_store"] is False, "缺口状态变了：插话消息层已可见 → 请同步改文档与 T-0628 登记"
    assert m["switch_detail"]["user"] is True and m["switch_detail"]["assistant_partial"] is True
    logs = glob.glob(os.path.join(ROOT, "reports", "webui-smoke-*.log"))
    assert logs, "缺 .log 原始帧证据"
    blob = "".join(open(p, encoding="utf-8").read() for p in logs)
    assert ": keepalive" in blob and "[DONE]" in blob, "原始帧日志里没有保活/收尾证据"
