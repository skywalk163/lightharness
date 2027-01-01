/* lightharness WebUI HMR 前端消费队列（T-1835 D2，零依赖，支持浏览器/Node）
 *
 * 契约（对齐 src/客户端HMR事件.light 三态与 T-1834 服务端帧）：
 *   - GET /plugins/events SSE：graph({type:"graph", graph:{rows:[...]}}) 建图；
 *     rebuilt({type:"rebuilt", id, rev}) 进 invalidate→prefetch→绑定 revision 队列。
 *   - 只替换变化插件模块（按 id 单独 replaceModule），不整体刷新页面；
 *     不触碰运行中 turn / 排队消息 / 输入草稿等宿主状态。
 *   - 未知帧忽略（unknown），非法帧不崩（invalid）；SSE 坏 JSON/非字典同样安全忽略。
 *   - 同一 id 连续 rebuilt 合并到最新 rev；过期预取结果丢弃不绑定；预取失败保留旧模块。
 *
 * 模块形态：IIFE + CommonJS，浏览器挂 window.LHMRClient，Node require 直接可用。
 */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.LHMRClient = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var HMR_EVENT_ENDPOINT = "/plugins/events";

  function hasOwn(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
  }

  function isDict(value) {
    return !!value && typeof value === "object" && !Array.isArray(value);
  }

  // 与 src/客户端HMR事件.light 的 解析插件事件帧 一一对应：
  // 回 {kind:"frame", frame:{type:"graph"|"rebuilt", ...}} / {kind:"unknown"} / {kind:"invalid"}
  function parsePluginEventFrame(value) {
    if (!isDict(value)) return { kind: "invalid" };
    if (!hasOwn(value, "type")) return { kind: "invalid" };
    var type = value.type;
    if (type === "rebuilt") {
      if (hasOwn(value, "id") && hasOwn(value, "rev") &&
          typeof value.id === "string" && typeof value.rev === "string") {
        return { kind: "frame", frame: { type: "rebuilt", id: value.id, rev: value.rev } };
      }
      return { kind: "invalid" };
    }
    if (type === "graph") {
      if (hasOwn(value, "graph") && isDict(value.graph)) {
        return { kind: "frame", frame: { type: "graph", graph: value.graph } };
      }
      return { kind: "invalid" };
    }
    // 前向兼容：type 是字符串但未认 → unknown；非字符串 → invalid
    if (typeof type === "string") return { kind: "unknown" };
    return { kind: "invalid" };
  }

  // SSE 文本切帧器：跨 chunk 缓冲，处理 \r\n / 多行 data / 坏 JSON。
  // handlers: { onValue(obj), onInvalid(text) }
  function createSSEParser(handlers) {
    handlers = handlers || {};
    var buffer = "";
    function emitBlock(block) {
      if (!block) return;
      var lines = block.split("\n");
      var dataLines = [];
      for (var i = 0; i < lines.length; i++) {
        var line = lines[i];
        if (line.slice(0, 5) === "data:") {
          var payload = line.slice(5);
          if (payload.charAt(0) === " ") payload = payload.slice(1);
          dataLines.push(payload);
        }
        // 注释行（:）、event/id/retry 等字段忽略，不崩溃
      }
      if (!dataLines.length) return;
      var text = dataLines.join("\n");
      if (text === "[DONE]") return;
      var value;
      try {
        value = JSON.parse(text);
      } catch (e) {
        if (handlers.onInvalid) handlers.onInvalid(text);
        return;
      }
      if (handlers.onValue) handlers.onValue(value);
    }
    return {
      push: function (chunk) {
        if (chunk === null || chunk === undefined) return;
        buffer += String(chunk);
        buffer = buffer.replace(/\r\n/g, "\n");
        var idx;
        while ((idx = buffer.indexOf("\n\n")) >= 0) {
          var block = buffer.slice(0, idx);
          buffer = buffer.slice(idx + 2);
          emitBlock(block);
        }
      },
      flush: function () {
        if (buffer.length) {
          emitBlock(buffer);
          buffer = "";
        }
      },
      reset: function () { buffer = ""; },
      pending: function () { return buffer; }
    };
  }

  function normalizeRows(graph) {
    var rows = [];
    if (isDict(graph) && Array.isArray(graph.rows)) {
      for (var i = 0; i < graph.rows.length; i++) {
        var row = graph.rows[i];
        if (isDict(row) && typeof row.id === "string" && row.id !== "") {
          rows.push(row);
        }
      }
    }
    return rows;
  }

  function createClient(options) {
    options = options || {};
    var client = {
      url: options.url || HMR_EVENT_ENDPOINT,
      loadModule: options.loadModule || function (info) { return Promise.resolve(info); },
      replaceModule: options.replaceModule || function () { return true; },
      fetchImpl: options.fetchImpl || (typeof fetch === "function" ? fetch : null),
      autoReconnect: options.autoReconnect !== false,
      reconnectDelayMs: options.reconnectDelayMs || 1500,
      headers: options.headers || null
    };

    var graph = { version: 1, rows: [], count: 0 };
    var rows = {};        // id -> row（当前图）
    var modules = {};     // id -> {id, rev, payload, row}（当前已绑定模块，只有变化插件才替换）
    var pending = {};     // id -> task（最新一次 invalidate 的任务）
    var queue = [];       // task id 队列（同一 id 可因新 rev 追加；过期任务只会被跳过）
    var stats = {
      graphs: 0, rebuilt: 0, invalidated: 0, prefetched: 0,
      bound: 0, replaced: 0, skipped: 0, unknown: 0, invalid: 0,
      errors: 0, connectionErrors: 0, streamFrames: 0
    };
    var draining = false;
    var idleWaiters = [];
    var stopped = false;
    var running = false;
    var connectPromise = null;
    var abortController = null;
    var reconnectTimer = null;

    function isIdle() {
      return !draining && queue.length === 0;
    }

    function resolveIdleIfNeeded() {
      if (!isIdle()) return;
      var waiters = idleWaiters;
      idleWaiters = [];
      for (var i = 0; i < waiters.length; i++) {
        try { waiters[i](); } catch (e) { /* 不因回调异常破坏队列 */ }
      }
    }

    function whenIdle() {
      if (isIdle()) return Promise.resolve();
      return new Promise(function (resolve) { idleWaiters.push(resolve); });
    }

    function applyGraph(nextGraph) {
      var rowsList = normalizeRows(nextGraph);
      var index = {};
      for (var i = 0; i < rowsList.length; i++) index[rowsList[i].id] = rowsList[i];
      rows = index;
      graph = {
        version: isDict(nextGraph) && nextGraph.version ? nextGraph.version : 1,
        rows: rowsList,
        count: rowsList.length
      };
      stats.graphs++;
      // graph 只建图/更新 row，不触发 replaceModule；模块替换只由 rebuilt 驱动
      return graph;
    }

    function invalidate(id, rev) {
      stats.rebuilt++;
      if (modules[id] && modules[id].rev === rev) {
        stats.skipped++;
        return;
      }
      if (pending[id] && pending[id].rev === rev) {
        stats.skipped++;
        return;
      }
      var task = {
        id: id,
        rev: rev,
        phase: "invalidated",
        payload: null,
        attempts: 0
      };
      pending[id] = task;
      queue.push(id);
      stats.invalidated++;
      scheduleDrain();
    }

    function scheduleDrain() {
      if (draining) return;
      draining = true;
      Promise.resolve().then(drain);
    }

    function drain() {
      if (queue.length === 0) {
        draining = false;
        resolveIdleIfNeeded();
        return;
      }
      var id = queue.shift();
      var task = pending[id];
      if (!task || task.phase !== "invalidated") {
        draining = false;
        if (queue.length > 0) scheduleDrain();
        else resolveIdleIfNeeded();
        return;
      }
      task.phase = "prefetching";
      task.attempts++;
      var row = rows[id] || null;
      var info = { id: id, rev: task.rev, row: row };
      var p;
      try {
        p = Promise.resolve(client.loadModule(info));
      } catch (e) {
        p = Promise.reject(e);
      }
      p.then(function (payload) {
        // 预取期间来了更新 rev → 旧任务过期，丢弃结果不绑定
        if (pending[id] !== task) {
          stats.skipped++;
          finishOne();
          return;
        }
        task.payload = payload;
        task.phase = "prefetched";
        stats.prefetched++;
        if (pending[id] !== task) {
          stats.skipped++;
          finishOne();
          return;
        }
        task.phase = "binding";
        var prev = modules[id] || null;
        try {
          client.replaceModule({
            id: id,
            rev: task.rev,
            payload: payload,
            row: row,
            prev: prev,
            module: payload
          });
        } catch (e2) {
          stats.errors++;
          if (pending[id] === task) delete pending[id];
          finishOne();
          return;
        }
        modules[id] = { id: id, rev: task.rev, payload: payload, row: row };
        if (pending[id] === task) delete pending[id];
        stats.bound++;
        stats.replaced++;
        finishOne();
      }, function () {
        // 预取失败：保留旧模块不动，记录错误；下次 rebuilt 可重试
        stats.errors++;
        if (pending[id] === task) delete pending[id];
        finishOne();
      });
    }

    function finishOne() {
      draining = false;
      if (queue.length > 0) scheduleDrain();
      else resolveIdleIfNeeded();
    }

    // 接收单个已 JSON 解析的帧值，返回 Promise（rebuilt 会等队列处理完成）
    function handleFrame(value) {
      var parsed = parsePluginEventFrame(value);
      if (parsed.kind === "unknown") {
        stats.unknown++;
        return Promise.resolve(parsed);
      }
      if (parsed.kind === "invalid") {
        stats.invalid++;
        return Promise.resolve(parsed);
      }
      if (parsed.frame.type === "graph") {
        applyGraph(parsed.frame.graph);
        return Promise.resolve(parsed);
      }
      if (parsed.frame.type === "rebuilt") {
        invalidate(parsed.frame.id, parsed.frame.rev);
        return whenIdle().then(function () { return parsed; });
      }
      // 理论上不可达：防御性忽略
      stats.unknown++;
      return Promise.resolve({ kind: "unknown" });
    }

    var sseParser = createSSEParser({
      onValue: function (value) {
        stats.streamFrames++;
        try {
          handleFrame(value).catch(function () { stats.errors++; });
        } catch (e) {
          stats.errors++;
        }
      },
      onInvalid: function () { stats.invalid++; }
    });

    function feedSSE(text) {
      sseParser.push(text);
      return whenIdle();
    }

    function decoderDecode(decoder, chunk) {
      if (typeof chunk === "string") return chunk;
      if (typeof TextDecoder !== "undefined") return decoder.decode(chunk, { stream: true });
      if (chunk && typeof chunk.toString === "function") return chunk.toString("utf-8");
      return String(chunk);
    }

    function connectOnceLoop() {
      if (stopped || !client.fetchImpl) return Promise.resolve();
      running = true;
      var controller = null;
      try {
        controller = (typeof AbortController !== "undefined") ? new AbortController() : null;
      } catch (e) { controller = null; }
      abortController = controller;
      var opts = { method: "GET" };
      if (client.headers) opts.headers = client.headers;
      if (controller) opts.signal = controller.signal;
      var fetchPromise;
      try {
        fetchPromise = Promise.resolve(client.fetchImpl(client.url, opts));
      } catch (e) {
        fetchPromise = Promise.reject(e);
      }
      return fetchPromise.then(function (res) {
        if (!res || res.ok === false) {
          throw new Error("HMR SSE HTTP " + (res && res.status));
        }
        var body = res.body;
        var decoder = (typeof TextDecoder !== "undefined") ? new TextDecoder("utf-8") : null;
        if (body && typeof body.getReader === "function") {
          var reader = body.getReader();
          function pump() {
            return reader.read().then(function (step) {
              if (!step || step.done) {
                if (decoder) { var tail = decoder.decode(); if (tail) sseParser.push(tail); }
                sseParser.flush();
                return;
              }
              sseParser.push(decoder ? decoderDecode(decoder, step.value) : String(step.value));
              return pump();
            });
          }
          return pump();
        }
        if (body && typeof body[Symbol.asyncIterator] === "function") {
          var it = body[Symbol.asyncIterator]();
          function stepNext() {
            return it.next().then(function (r) {
              if (r.done) { sseParser.flush(); return; }
              sseParser.push(decoder ? decoderDecode(decoder, r.value) : String(r.value));
              return stepNext();
            });
          }
          return stepNext();
        }
        if (typeof res.text === "function") {
          return res.text().then(function (t) { sseParser.push(t); sseParser.flush(); });
        }
        throw new Error("HMR SSE 响应无 body");
      }).then(function () {
        return whenIdle();
      }).catch(function () {
        if (!stopped) stats.connectionErrors++;
      });
    }

    function connect() {
      if (connectPromise) return connectPromise;
      stopped = false;
      function loop() {
        if (stopped) { running = false; return Promise.resolve(); }
        return connectOnceLoop().then(function () {
          if (stopped || !client.autoReconnect || !client.fetchImpl) {
            running = false;
            return;
          }
          return new Promise(function (resolve) {
            reconnectTimer = setTimeout(function () {
              reconnectTimer = null;
              resolve(loop());
            }, client.reconnectDelayMs);
            if (reconnectTimer && typeof reconnectTimer.unref === "function") {
              reconnectTimer.unref();
            }
          });
        });
      }
      connectPromise = loop().then(function (v) {
        connectPromise = null;
        return v;
      }, function (e) {
        connectPromise = null;
        throw e;
      });
      return connectPromise;
    }

    function disconnect() {
      stopped = true;
      if (reconnectTimer) {
        try { clearTimeout(reconnectTimer); } catch (e) { /* ignore */ }
        reconnectTimer = null;
      }
      if (abortController && typeof abortController.abort === "function") {
        try { abortController.abort(); } catch (e2) { /* ignore */ }
      }
      abortController = null;
      running = false;
      return true;
    }

    function snapshot() {
      var moduleView = {};
      for (var id in modules) {
        if (hasOwn(modules, id)) {
          moduleView[id] = { id: id, rev: modules[id].rev, row: modules[id].row };
        }
      }
      var pendingView = {};
      for (var pid in pending) {
        if (hasOwn(pending, pid)) {
          pendingView[pid] = { id: pid, rev: pending[pid].rev, phase: pending[pid].phase };
        }
      }
      var s = {};
      for (var k in stats) if (hasOwn(stats, k)) s[k] = stats[k];
      return {
        graph: graph,
        rows: rows,
        modules: moduleView,
        pending: pendingView,
        queueLength: queue.length,
        draining: draining,
        running: running,
        stats: s
      };
    }

    client.handleFrame = handleFrame;
    client.feedSSE = feedSSE;
    client.connect = connect;
    client.disconnect = disconnect;
    client.whenIdle = whenIdle;
    client.snapshot = snapshot;
    client.setLoadModule = function (fn) { client.loadModule = fn; };
    client.setReplaceModule = function (fn) { client.replaceModule = fn; };
    client.rows = function () { return rows; };
    client.modules = function () { return modules; };
    client.graph = function () { return graph; };
    client.stats = function () { return stats; };
    client.pending = function () { return pending; };
    client.parsePluginEventFrame = parsePluginEventFrame;
    return client;
  }

  return {
    HMR_EVENT_ENDPOINT: HMR_EVENT_ENDPOINT,
    parsePluginEventFrame: parsePluginEventFrame,
    createSSEParser: createSSEParser,
    createClient: createClient
  };
});
