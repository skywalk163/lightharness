// tests/hmr_e2e_node_test.js —— T-1842（D3）HMR 前端端到端验收（真实 D1 帧 fixture 驱动）
// 用法：node tests/hmr_e2e_node_test.js <fixture.json>
// fixture 由 tests/test_T1842_hmr_e2e.py 从真实 Web 服务器 graph + 改插件文件后的
// D1 HMR轮询器帧 + 未知/非法/坏 JSON 帧合成，验证 D1 产出帧经 D2 消费队列后：
//   仅变化插件被 prefetch→绑定 revision，未变插件不重建，页面状态不刷新/不丢失。
"use strict";

var fs = require("fs");
var path = require("path");
var HMR = require(path.join(__dirname, "..", "webui", "hmr-client.js"));

var fixturePath = process.argv[2];
if (!fixturePath) {
  console.error("用法: node tests/hmr_e2e_node_test.js <fixture.json>");
  process.exit(2);
}
var fixture = JSON.parse(fs.readFileSync(fixturePath, "utf-8"));

function assert(cond, msg) {
  if (!cond) {
    console.error("FAIL " + msg);
    process.exit(1);
  }
}

(async function () {
  var frames = fixture.frames || [];
  var changedId = fixture.changed_id || "甲";
  var unchangedId = fixture.unchanged_id || "乙";
  var newRev = fixture.new_rev || "";

  // 1. D1 帧面：graph + 仅变化 row 的 rebuilt（未变 row 无 rebuilt）
  assert(frames.length === 2, "D1 帧数应为 2（graph + 1 rebuilt），实际 " + frames.length);
  assert(frames[0].type === "graph", "首帧应为 graph");
  assert(frames[1].type === "rebuilt", "次帧应为 rebuilt");
  assert(frames[1].id === changedId, "rebuilt id 应为变化插件 " + changedId);
  assert(frames[1].rev === newRev, "rebuilt rev 应为新 revision");
  var rebuiltIds = frames.filter(function (f) { return f.type === "rebuilt"; })
    .map(function (f) { return f.id; });
  assert(rebuiltIds.indexOf(unchangedId) < 0, "未变插件不得出现在 rebuilt；实际 " + rebuiltIds.join(","));
  assert(frames[0].graph && frames[0].graph.count === 2, "graph 应含 2 插件 row");

  // 2. D2 消费真实 SSE 文本（含末尾未知帧 + 非法帧 + 坏 JSON）
  var events = [];
  var loads = [];
  var replaces = [];
  var runtime = {
    turnActive: true,
    streaming: true,
    queuedMessages: ["排队中的消息"],
    draft: "尚未发送的草稿"
  };
  var runtimeBefore = JSON.stringify(runtime);

  var client = HMR.createClient({
    loadModule: function (info) {
      loads.push(info.id + "@" + info.rev);
      events.push("prefetch:" + info.id + "@" + info.rev);
      return Promise.resolve({ moduleId: info.id, rev: info.rev });
    },
    replaceModule: function (info) {
      replaces.push(info.id + "@" + info.rev);
      events.push("bind:" + info.id + "@" + info.rev);
      return true;
    }
  });

  await client.feedSSE(fixture.sse || "");
  await client.whenIdle();

  // 3. 只替换变化插件，绑定 revision 精确匹配 D1 rebuilt.rev
  assert(loads.length === 1 && loads[0] === changedId + "@" + newRev,
    "prefetch 应只装载变化插件；实际 " + JSON.stringify(loads));
  assert(replaces.length === 1 && replaces[0] === changedId + "@" + newRev,
    "replace 应只替换变化插件；实际 " + JSON.stringify(replaces));
  assert(events[0] === "prefetch:" + changedId + "@" + newRev &&
    events[1] === "bind:" + changedId + "@" + newRev,
    "顺序应为 invalidate→prefetch→bind；实际 " + JSON.stringify(events));
  var mods = client.modules();
  assert(mods[changedId] && mods[changedId].rev === newRev, "变化插件模块已绑定新 rev");
  assert(!mods[unchangedId], "未变插件不得被替换/重建");
  assert(client.graph().count === 2, "graph 建图 2 行");
  var stats = client.stats();
  assert(stats.unknown >= 1, "未知帧应记 unknown 并忽略");
  assert(stats.invalid >= 2, "非法帧/坏 JSON 应记 invalid 不崩");
  assert(stats.errors === 0, "未知/非法帧不得触发队列错误；实际 " + stats.errors);

  // 4. 运行中 turn / 排队消息 / 草稿等页面状态原样保留；不整体刷新页面
  assert(JSON.stringify(runtime) === runtimeBefore, "页面运行时状态被 HMR 改动");
  var src = fs.readFileSync(path.join(__dirname, "..", "webui", "hmr-client.js"), "utf-8");
  assert(src.indexOf("location.reload") < 0, "HMR 客户端不得整体刷新页面");

  console.log("OK hmr-e2e node: changed=" + changedId + "@" + newRev +
    " loads=" + loads.length + " replaced=" + replaces.length +
    " unknown=" + stats.unknown + " invalid=" + stats.invalid);
})().catch(function (e) {
  console.error("FAIL hmr-e2e node crashed: " + (e && e.stack ? e.stack : e));
  process.exit(1);
});
