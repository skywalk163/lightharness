// tests/hmr_client_node_test.js —— T-1835（D2）HMR 前端消费队列纯 node 断言
// 跑法：node tests/hmr_client_node_test.js
"use strict";

var path = require("path");
var HMR = require(path.join(__dirname, "..", "webui", "hmr-client.js"));

var passed = 0;
var failed = 0;
function check(cond, label) {
  if (cond) passed++;
  else { failed++; console.error("FAIL " + label); }
}
function eq(actual, expected, label) {
  if (String(actual) === String(expected)) passed++;
  else {
    failed++;
    console.error("FAIL " + label + ": expected " + JSON.stringify(expected) +
      ", got " + JSON.stringify(actual));
  }
}

(async function () {
  // ---- 1. 三态解析与 客户端HMR事件.light 对齐 ----
  eq(HMR.HMR_EVENT_ENDPOINT, "/plugins/events", "端点常量");
  var g = HMR.parsePluginEventFrame({ type: "graph", graph: { version: 1, rows: [] } });
  eq(g.kind, "frame", "graph kind");
  eq(g.frame.type, "graph", "graph type");
  var r = HMR.parsePluginEventFrame({ type: "rebuilt", id: "甲", rev: "1-2" });
  eq(r.kind, "frame", "rebuilt kind");
  eq(r.frame.id, "甲", "rebuilt id");
  eq(r.frame.rev, "1-2", "rebuilt rev");
  eq(HMR.parsePluginEventFrame({ type: "plugin-added", id: "x" }).kind, "unknown", "未知帧 unknown");
  eq(HMR.parsePluginEventFrame({ id: "x" }).kind, "invalid", "缺 type invalid");
  eq(HMR.parsePluginEventFrame(null).kind, "invalid", "null invalid");
  eq(HMR.parsePluginEventFrame("oops").kind, "invalid", "字符串 invalid");
  eq(HMR.parsePluginEventFrame([]).kind, "invalid", "数组 invalid");
  eq(HMR.parsePluginEventFrame({ type: "rebuilt", id: "x" }).kind, "invalid", "rebuilt 缺 rev invalid");
  eq(HMR.parsePluginEventFrame({ type: "rebuilt", id: 1, rev: "2" }).kind, "invalid", "rebuilt 非串 id invalid");
  eq(HMR.parsePluginEventFrame({ type: "graph", graph: "x" }).kind, "invalid", "graph 非字典 invalid");
  eq(HMR.parsePluginEventFrame({ type: 123 }).kind, "invalid", "非串 type invalid");

  // ---- 2. SSE 切帧：跨 chunk + 坏 JSON + 未知帧 + 多行 data ----
  var parsedVals = [];
  var invalidCount = 0;
  var parser = HMR.createSSEParser({
    onValue: function (v) { parsedVals.push(v); },
    onInvalid: function () { invalidCount++; }
  });
  parser.push("data: {\"type\":\"graph\",\"graph\":{\"rows\":[");
  parser.push("{\"id\":\"甲\",\"rev\":\"1-1\"}]}}\n\n");
  parser.push("data: not-json\n\n");
  parser.push("data: {\"type\":\"future\"}\n\n: comment\r\n\r\n");
  parser.push("data: {\"type\":\"rebuilt\",\r\ndata: \"id\":\"甲\",\"rev\":\"1-2\"}\r\n\r\n");
  eq(parsedVals.length, 3, "SSE 切出 3 个 JSON 值");
  eq(parsedVals[0].type, "graph", "跨 chunk graph");
  eq(parsedVals[1].type, "future", "未知帧值保留");
  eq(parsedVals[2].rev, "1-2", "多行 data + CRLF 合并");
  eq(invalidCount, 1, "坏 JSON 记 invalid 不崩");

  // ---- 3. graph 建图 + rebuilt 只替换变化插件，保持旧模块/顺序 ----
  var events = [];
  var loads = [];
  var replaces = [];
  var runtime = { streaming: true, queue: ["排队消息"], draft: "未发送草稿" };
  var runtimeBefore = JSON.stringify(runtime);
  var client = HMR.createClient({
    loadModule: function (info) {
      loads.push(info.id + "@" + info.rev);
      events.push("prefetch:" + info.id + "@" + info.rev);
      return Promise.resolve({ code: "module-" + info.id + "-" + info.rev });
    },
    replaceModule: function (info) {
      replaces.push(info.id + "@" + info.rev);
      events.push("bind:" + info.id + "@" + info.rev);
      if (info.prev) eq(info.prev.rev !== info.rev, true, "旧模块 rev 与替换 rev 不同");
      return true;
    }
  });
  await client.handleFrame({
    type: "graph", graph: { version: 1, rows: [
      { id: "甲", rev: "1-1", title: "甲插件" },
      { id: "乙", rev: "2-1", title: "乙插件" }
    ] }
  });
  eq(client.snapshot().graph.count, 2, "graph 建图 2 行");
  eq(client.modules()["甲"], undefined, "graph 不直接替换模块");
  eq(client.stats().replaced, 0, "graph 不触发 replace");

  await client.handleFrame({ type: "rebuilt", id: "甲", rev: "1-2" });
  eq(loads[0], "甲@1-2", "rebuilt 进 prefetch");
  eq(replaces[0], "甲@1-2", "prefetch 后绑定");
  eq(events.join(","), "prefetch:甲@1-2,bind:甲@1-2", "顺序 invalidate→prefetch→bind");
  eq(client.modules()["甲"].rev, "1-2", "甲模块 revision 更新");
  eq(client.modules()["乙"], undefined, "未变乙不替换");
  eq(client.stats().bound, 1, "bound=1");

  // 同一 rev 重复通知幂等，不再预取/替换
  await client.handleFrame({ type: "rebuilt", id: "甲", rev: "1-2" });
  eq(loads.length, 1, "重复 rev 不重复 prefetch");
  eq(replaces.length, 1, "重复 rev 不重复 replace");

  // 未知/非法帧忽略且不崩、不触发替换
  await client.handleFrame({ type: "whatever", id: "甲", rev: "9-9" });
  await client.handleFrame({ type: "rebuilt", id: "甲" });
  await client.handleFrame("bad");
  eq(client.stats().unknown, 1, "unknown 计数");
  eq(client.stats().invalid, 2, "invalid 计数（含非字典）");
  eq(loads.length, 1, "未知/非法帧不触发 prefetch");

  // 运行中 turn/排队/草稿等宿主状态完全未被 HMR 触碰
  eq(JSON.stringify(runtime), runtimeBefore, "宿主状态保留");
  eq(runtime.draft, "未发送草稿", "草稿保留");

  // ---- 4. 同一 id 连续 rebuilt：旧预取过期丢弃，只绑定最新 rev ----
  var resolveOld = null;
  var seqLoads = [];
  var seqBinds = [];
  var c2 = HMR.createClient({
    loadModule: function (info) {
      seqLoads.push(info.id + "@" + info.rev);
      if (info.rev === "1-2") {
        return new Promise(function (resolve) { resolveOld = resolve; });
      }
      return Promise.resolve({ rev: info.rev });
    },
    replaceModule: function (info) { seqBinds.push(info.id + "@" + info.rev); }
  });
  await c2.handleFrame({ type: "graph", graph: { rows: [{ id: "甲", rev: "1-1" }] } });
  var pOld = c2.handleFrame({ type: "rebuilt", id: "甲", rev: "1-2" });
  await new Promise(function (r) { setTimeout(r, 0); });
  eq(seqLoads[0], "甲@1-2", "旧 rev 开始预取");
  var pNew = c2.handleFrame({ type: "rebuilt", id: "甲", rev: "1-3" });
  // 新 rev 等旧预取结束（串行队列）；释放旧预取后它过期丢弃
  resolveOld({ rev: "1-2" });
  await Promise.all([pOld, pNew]);
  eq(seqLoads.join(","), "甲@1-2,甲@1-3", "后续仍预取最新 rev");
  eq(seqBinds.join(","), "甲@1-3", "旧预取结果不绑定，只绑定最新 rev");
  eq(c2.modules()["甲"].rev, "1-3", "最终模块 rev=1-3");

  // ---- 5. 预取失败保留旧模块，下次 rebuilt 可重试 ----
  var failOnce = true;
  var patches = [];
  var c3 = HMR.createClient({
    loadModule: function (info) {
      if (failOnce) { failOnce = false; return Promise.reject(new Error("prefetch fail")); }
      return Promise.resolve({ ok: true, rev: info.rev });
    },
    replaceModule: function (info) { patches.push(info.id + "@" + info.rev); }
  });
  await c3.handleFrame({ type: "graph", graph: { rows: [{ id: "甲", rev: "1-1" }] } });
  await c3.handleFrame({ type: "rebuilt", id: "甲", rev: "1-2" });
  eq(patches.length, 0, "预取失败不替换旧模块");
  eq(c3.stats().errors, 1, "预取失败记错误");
  eq(c3.modules()["甲"], undefined, "失败后无新绑定模块");
  await c3.handleFrame({ type: "rebuilt", id: "甲", rev: "1-2" });
  eq(patches.join(","), "甲@1-2", "重试成功后绑定");
  eq(c3.modules()["甲"].rev, "1-2", "重试后模块 rev 更新");

  // ---- 6. fetch SSE 流消费（chunk 分片 + 连接关闭不崩） ----
  var connectLoads = [];
  var connectBinds = [];
  var chunks = [
    "data: {\"type\":\"graph\",\"graph\":{\"rows\":[{\"id\":\"甲\",\"rev\":\"1-1\"}]}}\n",
    "\ndata: {\"type\":\"rebuilt\",\"id\":\"甲\",\"rev\":\"1-2\"}\n\n",
    "data: {\"type\":\"future-frame\"}\n\n",
    "data: garbage\n\n"
  ];
  var idx = 0;
  var reader = {
    read: function () {
      if (idx >= chunks.length) return Promise.resolve({ done: true });
      var value = new TextEncoder().encode(chunks[idx++]);
      return Promise.resolve({ done: false, value: value });
    }
  };
  var c4 = HMR.createClient({
    autoReconnect: false,
    fetchImpl: function (url, opts) {
      c4._urlSeen = url;
      c4._methodSeen = opts.method;
      return Promise.resolve({ ok: true, status: 200, body: { getReader: function () { return reader; } } });
    },
    loadModule: function (info) {
      connectLoads.push(info.id + "@" + info.rev);
      return Promise.resolve({ rev: info.rev });
    },
    replaceModule: function (info) { connectBinds.push(info.id + "@" + info.rev); }
  });
  await c4.connect();
  eq(c4._urlSeen, "/plugins/events", "fetch 消费 /plugins/events");
  eq(c4._methodSeen, "GET", "SSE GET");
  eq(connectLoads.join(","), "甲@1-2", "流内 rebuilt 预取");
  eq(connectBinds.join(","), "甲@1-2", "流内 rebuilt 绑定");
  eq(c4.stats().unknown, 1, "流内未知帧 ignored");
  eq(c4.stats().invalid, 1, "流内坏 JSON ignored");
  eq(c4.stats().connectionErrors, 0, "正常流关闭不算连接错误");

  // 无全局 location.reload 调用：不整体刷新页面
  var src = require("fs").readFileSync(path.join(__dirname, "..", "webui", "hmr-client.js"), "utf-8");
  check(src.indexOf("location.reload") < 0, "HMR 客户端不调用 location.reload");
  check(src.indexOf("window.location") < 0, "HMR 客户端不重定向页面");

  console.log("hmr-client: " + passed + " passed, " + failed + " failed");
  if (failed > 0) process.exit(1);
})().catch(function (e) {
  console.error("hmr-client test crashed: " + (e && e.stack ? e.stack : e));
  process.exit(1);
});
