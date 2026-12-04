#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""webui 五症状端到端冒烟（T-0627）。

跑的是**真服务**：脚本自己拉起 `examples/运行Web服务器.light`（真 HTTP 服务、真 SSE、
真会话库），只在"模型上游"处放一个零依赖的本地 OpenAI 兼容桩——它唯一的职责是
制造一次 35s+ 的**上游静默**（外加一次只读工具调用，让一轮里有第二个步骤边界），
用来复现"30 秒没数据"的真机场景。lightharness 侧没有任何 mock/桩。

用法：
    python scripts/webui_smoke.py --base http://127.0.0.1:8000
    python scripts/webui_smoke.py --base http://127.0.0.1:8000 --stall 6   # 快速自检

退出码：0 = 五项全绿；1 = 有症状未过；2 = 环境/启动失败。

证据：reports/webui-smoke-<时间戳>.json（结论 + 指标）与 .log（SSE 原始帧 + 服务端日志）。
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 症状 3 的「消息层」判据：
#   T-0627 实测时，插话只进模型上下文（终答回显），收件箱/队列两条通道都**不写会话库**，
#   刷新/切回后气泡消失。该缺口已由 **T-0631** 补齐（`处理插话投递` 落库 + 代理侧
#   `收件落库器` 回写，状态 `steered`）。所以从 T-0631 起，消息层可见是**硬判据**，
#   不再是"已知缺口"——查不到就说明回归了，脚本要判 FAIL 并点名 T-0631。
STEER_MESSAGE_LAYER_FIXED_BY = "T-0631"


# ---------------------------------------------------------------- 模型上游桩
class UpstreamStub:
    """最小 OpenAI 兼容桩：制造上游静默 + 一次只读工具调用。

    第 1 次请求：先吐一小段文本 → 静默 stall 秒 → 发 tool_call(读文件) → finish=tool_calls。
    第 2 次及以后：回显最近两条 user 文本 → finish=stop。
    这样一轮里会有两个步骤边界，插话能在步边界被消费（真机语义），不是桩里的假流程。
    """

    def __init__(self, stall, tool_name="读文件", tool_arg="pytest.ini"):
        self.stall = stall
        self.tool_name = tool_name
        self.tool_arg = tool_arg
        self.rounds = []
        self.lock = threading.Lock()
        self.httpd = None
        self.port = None

    def start(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        stub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(n) or b"{}")
                except Exception:
                    body = {}
                with stub.lock:
                    stub.rounds.append({"t": time.time(), "messages": len(body.get("messages") or [])})
                    round_no = len(stub.rounds)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()

                def frame(obj):
                    self.wfile.write(("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode("utf-8"))
                    self.wfile.flush()

                try:
                    frame({"choices": [{"index": 0, "delta": {"content": "第一段输出。"}, "finish_reason": None}]})
                    time.sleep(stub.stall)   # ← 上游静默（T-0622 场景的唯一来源）
                    if round_no == 1:
                        args = json.dumps({"路径": stub.tool_arg}, ensure_ascii=False)
                        frame({"choices": [{"index": 0, "delta": {"tool_calls": [{
                            "index": 0, "id": "call_smoke_1", "type": "function",
                            "function": {"name": stub.tool_name, "arguments": args}}]},
                            "finish_reason": None}]})
                        frame({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]})
                    else:
                        users = [m.get("content") for m in body.get("messages", [])
                                 if m.get("role") == "user" and isinstance(m.get("content"), str)]
                        tail = "收到插话：" + " / ".join(u for u in users[-2:])
                        frame({"choices": [{"index": 0, "delta": {"content": tail}, "finish_reason": None}]})
                        frame({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except Exception:
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def stop(self):
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
            except Exception:
                pass


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ---------------------------------------------------------------- HTTP 小工具
class Client:
    def __init__(self, base, token):
        self.base = base.rstrip("/")
        self.token = token

    def _url(self, path):
        sep = "&" if "?" in path else "?"
        return self.base + path + sep + "token=" + self.token

    def json(self, method, path, body=None, timeout=120):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self._url(path), data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
        return r.status, (json.loads(raw) if raw.strip() else {})

    def open_stream(self, path, body=None, timeout=300):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self._url(path), data=data,
                                     headers={"Content-Type": "application/json"})
        return urllib.request.urlopen(req, timeout=timeout)


def read_frames(resp, sink, stop_flag=None):
    """把 SSE 响应切成帧，逐帧回调 (now, seq, text)。断线异常原样抛出。"""
    cur = []
    seq = 0
    for raw in resp:
        text = raw.decode("utf-8", "replace")
        if text.strip() == "":
            if cur:
                block = "".join(cur)
                cur = []
                for line in block.split("\n"):
                    if line.startswith("id: "):
                        try:
                            seq = int(line[4:].strip())
                        except ValueError:
                            pass
                sink.append({"t": time.time(), "seq": seq, "raw": block})
                if stop_flag is not None and stop_flag.get("stop"):
                    return
        else:
            cur.append(text)


# ---------------------------------------------------------------- 服务启动
def wait_health(client, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            req = urllib.request.Request(client._url("/health"))
            with urllib.request.urlopen(req, timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


def start_server(port_file, home, token, endpoint, extra_env=None):
    env = dict(os.environ)
    env.update({
        # 真服务 + 真客户端；模型上游指向本地桩（不是 mock 服务端）
        "HARNESS_WEB_MOCK": "0",
        "HARNESS_WEB_NO_OPEN": "1",
        "HARNESS_PORT_FILE": port_file,
        "HARNESS_HOME": home,
        "HARNESS_WEB_TOKEN": token,
        "HARNESS_WEB_LIFETIME": "900",
        "HARNESS_ENDPOINT": endpoint,
        "HARNESS_API_KEY": "smoke-key",
        "HARNESS_MODEL": "smoke-model",
        "HARNESS_MAX_STEPS": "6",
    })
    if extra_env:
        env.update(extra_env)
    for k in ("HARNESS_ROOT", "HARNESS_CWD", "DEEPSEEK_API_KEY", "OPENAI_API_KEY"):
        env.pop(k, None)
    proc = subprocess.Popen([sys.executable, "运行.py", "examples/运行Web服务器.light"],
                            cwd=REPO, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = []
    threading.Thread(target=lambda: [lines.append(l.decode("utf-8", "replace")) for l in proc.stdout],
                     daemon=True).start()
    return proc, lines


# ---------------------------------------------------------------- 主流程
def main(argv=None):
    ap = argparse.ArgumentParser(description="webui 五症状端到端冒烟（T-0627）")
    ap.add_argument("--base", default="http://127.0.0.1:8000", help="已有服务地址；不可达则自起一个")
    ap.add_argument("--token", default="", help="HARNESS_WEB_TOKEN；自起服务时缺省随机")
    ap.add_argument("--stall", type=float, default=36.0, help="上游静默秒数（默认 36 > 30s 误报阈值）")
    ap.add_argument("--keepalive-max", type=float, default=15.0, help="静默期允许的最大帧空档（秒）")
    ap.add_argument("--report-dir", default=os.path.join(REPO, "reports"))
    ap.add_argument("--no-report", action="store_true")
    args = ap.parse_args(argv)

    started = None
    stub = None
    server_log = []
    report = {"base": args.base, "stall": args.stall, "checks": {}, "metrics": {}, "frames": [], "frames_resume": []}
    try:
        token = args.token or ("smoke" + str(int(time.time())))
        client = Client(args.base, token)
        alive = wait_health(client, timeout=3)
        if not alive:
            # --base 没人听 → 自己拉起真服务（端口沿用 --base，被占用则换内核分配）
            try:
                want = int(args.base.rsplit(":", 1)[-1].rstrip("/"))
            except ValueError:
                want = free_port()
            try:
                s = socket.socket()
                s.bind(("127.0.0.1", want))
                s.close()
            except OSError:
                want = free_port()
            stub = UpstreamStub(args.stall).start()
            work = tempfile.mkdtemp(prefix="lh_smoke_")
            port_file = os.path.join(work, "port.txt")
            proc, server_log = start_server(port_file, work, token,
                                            "http://127.0.0.1:%d/v1/chat/completions" % stub.port,
                                            extra_env={"HARNESS_WEB_PORT": str(want)})
            started = proc
            base = None
            t0 = time.time()
            while time.time() - t0 < 120:
                if os.path.exists(port_file):
                    txt = open(port_file).read().strip()
                    if txt.isdigit():
                        base = "http://127.0.0.1:" + txt
                        break
                if proc.poll() is not None:
                    break
                time.sleep(0.2)
            if base is None:
                print("启动真服务失败（端口未写盘）", file=sys.stderr)
                print("".join(server_log[-20:])[:2000], file=sys.stderr)
                return 2
            client = Client(base, token)
            if not wait_health(client, timeout=60):
                print("真服务 /health 不通", file=sys.stderr)
                return 2
        report["base"] = client.base
        report["token_used"] = bool(token)

        # ---- 1) 建会话 ----
        _, meta = client.json("POST", "/api/sessions", {"标题": "T0627 五症状冒烟"})
        sid = meta["id"]
        report["session_id"] = sid

        # ---- 2) 跑一轮（线程里收 SSE），中途切走再续流 ----
        body = {"model": "smoke-model", "stream": True, "session_id": sid,
                "messages": [{"role": "user", "content": "跑一个长任务"}]}
        frames = report["frames"]
        stop_flag = {"stop": False}
        stream_holder = {}
        reader_error = []

        def run_turn():
            try:
                resp = client.open_stream("/v1/chat/completions", body)
                stream_holder["resp"] = resp
                read_frames(resp, frames)
            except Exception as e:      # 客户端主动 abort 会走到这里
                reader_error.append(type(e).__name__)

        th = threading.Thread(target=run_turn, daemon=True)
        th.start()
        t_stream = time.time()

        time.sleep(2.0)
        # ---- 症状 2/4：运行中「可停止」判据（复用 /queue 忙 + 静默秒） ----
        _, q = client.json("GET", "/api/sessions/%s/queue" % sid)
        report["metrics"]["queue_busy"] = q.get("忙")
        report["metrics"]["queue"] = q

        # ---- 症状 3：运行中插两条（立即插话通道） ----
        steer_acks = []
        for text in ("插话一", "插话二"):
            st, ack = client.json("POST", "/api/task/steer", {"session_id": sid, "text": text})
            ack["_text"] = text
            steer_acks.append(ack)
            time.sleep(0.3)
        report["steer_acks"] = steer_acks

        time.sleep(2.0)
        # ---- 症状 4：切走（客户端 abort）→ 会话历史仍在 ----
        # 固定在第 6 秒切走：首帧早到、静默已持续数秒，正好复现「用户等不住切去别的会话」。
        while time.time() - t_stream < 6.0:
            time.sleep(0.2)
        last_seq = max([f["seq"] for f in frames] or [0])
        resp = stream_holder.get("resp")
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass
        report["metrics"]["last_seq_before_switch"] = last_seq
        time.sleep(1.0)
        _, det_mid = client.json("GET", "/api/sessions/%s" % sid)
        report["detail_after_switch"] = det_mid.get("消息", [])
        # ---- 症状 5（续流）：since=lastSeq 接回来 ----
        resumed = report["frames_resume"]
        resume_ok = False
        try:
            rs = client.open_stream("/api/sessions/%s/stream?since=%d" % (sid, last_seq), timeout=300)
            read_frames(rs, resumed)
            rs.close()
            resume_ok = True
        except Exception as e:
            report["metrics"]["resume_error"] = type(e).__name__ + ": " + str(e)
        th.join(5)

        # ---- 等本轮彻底跑完 ----
        deadline = time.time() + max(60, args.stall * 3)
        final = {}
        while time.time() < deadline:
            _, q2 = client.json("GET", "/api/sessions/%s/queue" % sid)
            if not q2.get("忙"):
                _, final = client.json("GET", "/api/sessions/%s" % sid)
                break
            time.sleep(0.5)
        if not final:
            _, final = client.json("GET", "/api/sessions/%s" % sid)
        report["detail_final"] = final.get("消息", [])

        # ---- 汇总：把帧拍平成便于人看的时间线 ----
        def flatten(fs):
            return [{"t_ms": int(round(f["t"] * 1000)), "seq": f["seq"],
                     "kind": _frame_kind(f["raw"]), "raw": f["raw"][:400]} for f in fs]

        report["frames"] = flatten(frames)
        report["frames_resume"] = flatten(resumed)

        # ---- 判据 ----
        # a) 误报断连：读到的每一段连续流里帧空档都不许超过 keepalive-max，且 [DONE] 不许提前。
        #    切走那一刻本来就断流，属于人为窗口，不参与空档计算（主段 + 续流段各自算）。
        gaps = [g for g in (_max_gap(frames), _max_gap(resumed)) if g is not None]
        gap = max(gaps) if gaps else None
        report["metrics"]["max_frame_gap_s"] = round(gap, 2) if gap is not None else None
        early_done = _early_done(frames, args.stall)
        report["metrics"]["early_done"] = early_done
        report["checks"]["a_no_false_disconnect"] = bool(
            (gap is not None and gap <= args.keepalive_max) and not early_done)

        texts = [m.get("内容", "") for m in report["detail_final"]]
        assistant = "\n".join(str(t) for t in texts if isinstance(t, str))
        report["metrics"]["assistant_text"] = assistant[-400:]
        ack_ok = len(steer_acks) == 2 and all(a.get("ok") and a.get("状态") for a in steer_acks)
        echo_ok = all(s["_text"] in assistant for s in steer_acks)
        # 消息层（会话库）里能不能看到插话——只认 user 角色，避免把助手回显当落库
        persisted = any(m.get("角色") == "user" and "插话" in str(m.get("内容", ""))
                        for m in report["detail_final"])
        report["metrics"]["steer_in_context"] = echo_ok
        report["metrics"]["steer_in_session_store"] = persisted
        # T-0631 起消息层可见是硬判据：上下文回显 + 回执状态 + 会话库落库，三者缺一即 FAIL。
        report["checks"]["b_steer_not_lost"] = bool(ack_ok and echo_ok and persisted)

        user_seen = any(m.get("角色") == "user" and "长任务" in str(m.get("内容", ""))
                        for m in report["detail_after_switch"])
        # 切回后前端靠「详情(user 消息) + since 续流(assistant 已产出片段)」拼回整屏，
        # 所以片段按续流帧判：既证明历史没丢，也证明正在输出的文本接得上。
        resumed_text = "\n".join(f["raw"] for f in resumed)
        part_seen = ("第一段输出" in resumed_text) or ("第一段输出" in assistant)
        report["metrics"]["switch_detail"] = {"user": user_seen, "assistant_partial": part_seen}
        report["checks"]["c_switch_back_keeps"] = bool(user_seen and part_seen)

        report["checks"]["d_can_stop_while_running"] = bool(report["metrics"]["queue_busy"])

        resume_seqs = [f["seq"] for f in resumed]
        report["checks"]["e_resume_stream"] = bool(resume_ok and resume_seqs and max(resume_seqs) > last_seq)

        passed = sum(1 for v in report["checks"].values() if v)

        # ---- 证据落盘 ----
        if not args.no_report:
            os.makedirs(args.report_dir, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            jp = os.path.join(args.report_dir, "webui-smoke-%s.json" % stamp)
            with open(jp, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
            lp = os.path.join(args.report_dir, "webui-smoke-%s.log" % stamp)
            with open(lp, "w", encoding="utf-8") as f:
                f.write("# webui 五症状冒烟证据 %s\n# base=%s session=%s stall=%ss\n\n" % (
                    stamp, report["base"], sid, args.stall))
                f.write("## 客户端收到的帧（切走前）\n")
                for fr in report["frames"]:
                    f.write("[%8d ms] seq=%-3s %-10s %s\n" % (fr["t_ms"], fr["seq"], fr["kind"],
                                                              fr["raw"].replace("\n", " | ")[:240]))
                f.write("\n## 续流帧（since=%d）\n" % last_seq)
                for fr in report["frames_resume"]:
                    f.write("[%8d ms] seq=%-3s %-10s %s\n" % (fr["t_ms"], fr["seq"], fr["kind"],
                                                              fr["raw"].replace("\n", " | ")[:240]))
                f.write("\n## 切走后会话详情\n")
                f.write(json.dumps(report["detail_after_switch"], ensure_ascii=False, indent=2)[:4000])
                f.write("\n\n## 终态会话详情\n")
                f.write(json.dumps(report["detail_final"], ensure_ascii=False, indent=2)[:6000])
                f.write("\n\n## 插话回执\n")
                f.write(json.dumps(report["steer_acks"], ensure_ascii=False, indent=2))
                f.write("\n\n## 服务端日志\n")
                f.write("".join(server_log[-60:])[:6000])
            report["_evidence"] = [jp, lp]

        # ---- 五行结论 ----
        c = report["checks"]
        print("1 误报断连(30s)      : %s  最大帧空档 %.1fs / 阈值 %.0fs，提前 DONE=%s" % (
            _tag(c["a_no_false_disconnect"]), gap, args.keepalive_max, early_done))
        print("2 运行中可停止        : %s  /queue 忙=%s" % (
            _tag(c["d_can_stop_while_running"]), report["metrics"]["queue_busy"]))
        print("3 插话不丢(上下文+消息层): %s  回执状态=%s 终答回显=%s 消息层可见=%s（判据见 %s）" % (
            _tag(c["b_steer_not_lost"]),
            [s.get("状态") for s in steer_acks], echo_ok, persisted, STEER_MESSAGE_LAYER_FIXED_BY))
        print("4 切走→切回不丢        : %s  user=%s assistant片段=%s" % (
            _tag(c["c_switch_back_keeps"]), user_seen, part_seen))
        print("5 断线续流(since)      : %s  续流帧 seq=%s（切走前 last=%s）" % (
            _tag(c["e_resume_stream"]), resume_seqs[:8], last_seq))
        if report.get("_evidence"):
            print("证据: %s" % report["_evidence"][1])
        return 0 if passed == len(c) else 1
    finally:
        if started is not None:
            try:
                started.terminate()
                started.wait(timeout=10)
            except Exception:
                pass
        if stub is not None:
            stub.stop()


def _tag(ok):
    return "PASS" if ok else "FAIL"


def _frame_kind(raw):
    if "[DONE]" in raw:
        return "done"
    if ": keepalive" in raw:
        return "keepalive"
    for line in raw.split("\n"):
        if line.startswith("data: "):
            try:
                obj = json.loads(line[6:])
            except Exception:
                return "raw"
            if isinstance(obj, dict):
                return str(obj.get("种类") or "upstream")
    return "other"


def _max_gap(frames):
    """连续流里的最大帧空档；不足两帧时返回 None（这一段没观察到静默，不参与判定）。"""
    if len(frames) < 2:
        return None
    ts = [f["t"] for f in frames]
    return max(b - a for a, b in zip(ts, ts[1:]))


def _early_done(frames, stall):
    """[DONE] 必须落在整段静默之后——提前出现等于"30s 就判结束"的误报形态。"""
    if not frames:
        return True
    start = frames[0]["t"]
    for f in frames:
        if "[DONE]" in f["raw"]:
            return (f["t"] - start) < (stall - 1.0)
    return False


if __name__ == "__main__":
    sys.exit(main())
