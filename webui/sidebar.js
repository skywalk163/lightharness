/* =====================================================================
 * lightharness WebUI — E3 会话侧边栏组件（sidebar.js，零依赖）
 * ---------------------------------------------------------------------
 * 职责：
 *  - 左侧边栏：新建会话按钮 + 会话列表（服务端已按最后更新倒序，直接渲染）
 *  - 列表项：标题 + 消息数角标 + 相对时间 + 悬停删除按钮
 *  - 交互：单击切换会话 / 双击重命名（PUT /api/sessions/:id/标题）/
 *          删除（confirm 后 DELETE /api/sessions/:id）
 *  - 当前会话高亮（蓝左边框）；空状态 / 持久化未启用(503) 降级提示
 * 依赖 E2 API（web服务器.light）：
 *  - GET    /api/sessions            → 元数据数组 [{id,标题,创建时间,最后更新,消息数,文件}]
 *  - POST   /api/sessions            body {"标题"} → 新元数据（含 id）
 *  - PUT    /api/sessions/:id/标题   body {"标题"} → 元数据
 *  - DELETE /api/sessions/:id        → {"删除": id}
 * 全局暴露 window.Sidebar；由 app.js 传入回调：onSelect/onCreated/onDeleted/onRenamed。
 * ===================================================================== */
(function () {
  "use strict";

  var listEl = null;
  var newBtnEl = null;
  var opts = {}; // {onSelect(id), onCreated(meta), onDeleted(id), onRenamed(id, title)}
  var items = []; // 最近一次拉取的元数据数组
  var activeId = "";

  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  // ---------- 相对时间：刚刚 / N分钟前 / N小时前 / N天前 / 日期 ----------
  function relativeTime(时间戳) {
    var s = String(时间戳 == null ? "" : 时间戳).trim();
    if (!s) return "";
    var t = Date.parse(s.replace(" ", "T"));
    if (isNaN(t)) return s;
    var diff = (Date.now() - t) / 1000;
    if (diff < 0) diff = 0;
    if (diff < 60) return "刚刚";
    if (diff < 3600) return Math.floor(diff / 60) + " 分钟前";
    if (diff < 86400) return Math.floor(diff / 3600) + " 小时前";
    if (diff < 7 * 86400) return Math.floor(diff / 86400) + " 天前";
    return s.slice(0, 10).replace("T", " ");
  }

  // ---------- API ----------
  // T-0884：令牌单一内存源 —— 优先 window.LightHarnessAuth（app.js 写入、地址栏剥离后仍有效），
  //   本脚本先于 app.js 执行时退回 URL 快照。启用认证时必须带 X-Auth-Token。
  var authToken = new URLSearchParams(location.search).get("token") || "";
  function currentToken() {
    if (typeof window !== "undefined" && window.LightHarnessAuth &&
        window.LightHarnessAuth.token) return window.LightHarnessAuth.token;
    return authToken;
  }
  var searchTerm = "";        // 会话搜索输入词（空串=普通列表；非空=走 /api/sessions/search 全文搜索）
  var importInputEl = null;   // 导入文件选择器

  // T-1365：全文搜索状态机（idle/loading/results/empty/error）
  var SEARCH_DEBOUNCE_MS = 150;
  var search = {
    seq: 0,           // 请求序号：只接受最新一次查询的帧（旧查询迟到的帧丢弃）
    timer: null,      // 防抖定时器
    ctrl: null,       // AbortController（可无）
    active: false,    // 是否处于搜索结果态
    degraded: false,  // 后端无搜索接口(404/405)时降级为本地标题过滤
    status: "idle",   // idle | loading | results | empty | error
    query: "",
    hits: [],
    total: null,
    complete: true,
    progress: "",
    error: "",
    errorCode: ""
  };

  function api(method, url, body) {
    var initObj = { method: method, headers: {} };
    var tk = currentToken();
    if (tk) initObj.headers["X-Auth-Token"] = tk;
    if (body != null) {
      initObj.headers["Content-Type"] = "application/json";
      initObj.body = JSON.stringify(body);
    }
    return fetch(url, initObj).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok) {
          var raw = data && (data.error || data.message);
          var msg = typeof raw === "string" ? raw
                  : (raw && typeof raw === "object") ? JSON.stringify(raw)
                  : ("HTTP " + res.status);
          var err = new Error(msg);
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }

  // ---------- 会话搜索过滤 + 导入导出 ----------
  // 标题过滤：普通列表态使用；同时保留为无后端搜索接口时的无障碍降级路径。
  function filterItems(list) {
    if (!searchTerm) return list;
    var q = searchTerm.toLowerCase();
    return list.filter(function (m) {
      return String((m && (m.标题 || m.title)) || "").toLowerCase().indexOf(q) >= 0;
    });
  }

  // ---------- T-1365：侧栏会话全文搜索（流式 SSE + 有界等待提示） ----------
  // 说明（已知限制）：结果行保留服务端返回的摘要高亮；点击结果行只打开会话
  // （onSelect），不在消息区做滚动定位/闪烁（定位消息需后端提供消息偏移，留给后续卡）。
  function invalidateSearch() {
    search.seq += 1;
    if (search.timer) { clearTimeout(search.timer); search.timer = null; }
    if (search.ctrl) {
      try { search.ctrl.abort(); } catch (e) {}
      search.ctrl = null;
    }
    return search.seq;
  }

  function resetSearchState() {
    search.active = false;
    search.degraded = false;
    search.status = "idle";
    search.query = "";
    search.hits = [];
    search.total = null;
    search.complete = true;
    search.progress = "";
    search.error = "";
    search.errorCode = "";
  }

  function searchUrl(q, stream) {
    return (stream ? "/api/sessions/search/stream" : "/api/sessions/search") +
      "?q=" + encodeURIComponent(q) +
      "&scope=global&session=" + encodeURIComponent(activeId || "");
  }

  function makeAbortController() {
    try {
      if (typeof AbortController === "function") return new AbortController();
    } catch (e) {}
    return null;
  }

  function fetchErrorFromResp(resp, text) {
    var msg = "HTTP " + (resp && resp.status ? resp.status : "?");
    var code = "";
    try {
      var data = text ? JSON.parse(text) : null;
      if (data) {
        code = String(data["错误码"] || data.code || "");
        msg = String(data["错误"] || data.error || data.message || msg);
      }
    } catch (e) {}
    var err = new Error(msg);
    if (resp && resp.status) err.status = resp.status;
    err.code = code;
    return err;
  }

  // 解析一块 SSE 文本（可能含多帧），逐帧回调；解析失败不抛，交给错误帧/HTTP 状态判定。
  function parseSseBlock(block, onFrame) {
    if (!block) return;
    var lines = String(block).split("\n");
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (line.indexOf("data:") !== 0) continue;
      var payload = line.slice(5).trim();
      if (!payload || payload === "[DONE]") continue;
      var obj = null;
      try { obj = JSON.parse(payload); } catch (e) { obj = null; }
      if (obj) onFrame(obj);
    }
  }

  function applySearchFrame(seq, frame) {
    if (seq !== search.seq) return; // 迟到帧：属于旧查询，直接丢弃
    var kind = frame && (frame["种类"] || frame.kind);
    if (kind === "命中") {
      var batch = frame["本批"] || frame.hits || [];
      if (batch && batch.length) {
        for (var i = 0; i < batch.length; i++) search.hits.push(batch[i]);
      }
      search.status = "results";
      if (frame["完整"] === false) search.complete = false;
      render();
      syncActive();
    } else if (kind === "完成") {
      if (frame["总数"] != null) search.total = Number(frame["总数"]);
      search.complete = frame["完整"] !== false;
      search.progress = String(frame["进度"] || "完成");
      if (search.complete && !search.hits.length) search.status = "empty";
      else search.status = "results";
      render();
      syncActive();
    } else if (kind === "错误") {
      search.status = "error";
      search.errorCode = String(frame["错误码"] || "");
      search.error = String(frame["错误"] || "搜索失败");
      render();
      syncActive();
    }
  }

  function searchFailed(seq, err) {
    if (seq !== search.seq) return;
    // 后端没有全文搜索接口（旧服务 404/405）→ 降级为原「标题过滤」普通列表
    if (err && (err.status === 404 || err.status === 405)) {
      search.active = false;
      search.degraded = true;
      search.status = "idle";
      render();
      syncActive();
      return;
    }
    search.status = "error";
    search.error = (err && err.message) ? err.message : "搜索失败";
    search.errorCode = (err && err.code) ? String(err.code) : "";
    render();
    syncActive();
  }

  function runSearch(seq, q) {
    if (seq !== search.seq) return;
    var ctrl = makeAbortController();
    search.ctrl = ctrl;
    var initObj = { method: "GET", headers: {} };
    var tk = currentToken();
    if (tk) initObj.headers["X-Auth-Token"] = tk;
    if (ctrl) initObj.signal = ctrl.signal;
    fetch(searchUrl(q, true), initObj).then(function (resp) {
      if (seq !== search.seq) return null;
      if (!resp || !resp.ok) {
        var status = resp ? resp.status : 0;
        if (resp && typeof resp.text === "function") {
          return resp.text().then(function (t) { throw fetchErrorFromResp(resp, t); });
        }
        throw fetchErrorFromResp(resp, "");
      }
      var canStream = resp.body && typeof resp.body.getReader === "function" &&
        typeof TextDecoder === "function";
      if (!canStream) {
        // 降级：没有 ReadableStream 时改调一次性接口
        return api("GET", searchUrl(q, false)).then(function (data) {
          if (seq !== search.seq) return;
          var hits = (data && data["命中"]) || [];
          for (var i = 0; i < hits.length; i++) {
            applySearchFrame(seq, { "种类": "命中", "本批": [hits[i]], "完整": (data && data["完整"]) !== false });
          }
          applySearchFrame(seq, {
            "种类": "完成",
            "总数": data && data["总数"] != null ? data["总数"] : hits.length,
            "完整": !(data && data["完整"] === false),
            "进度": (data && data["进度"]) || "完成"
          });
        });
      }
      var reader = resp.body.getReader();
      var decoder = new TextDecoder("utf-8");
      var buf = "";
      var pump = function () {
        return reader.read().then(function (chunk) {
          if (seq !== search.seq) return;
          if (chunk.done) {
            if (buf.trim()) parseSseBlock(buf, function (f) { applySearchFrame(seq, f); });
            buf = "";
            if (seq === search.seq && search.status === "loading") {
              search.status = search.hits.length ? "results" : "empty";
              render();
              syncActive();
            }
            return;
          }
          var text = decoder.decode(chunk.value, { stream: true });
          buf = (buf + text).replace(/\r\n/g, "\n");
          var idx;
          while ((idx = buf.indexOf("\n\n")) >= 0) {
            var block = buf.slice(0, idx);
            buf = buf.slice(idx + 2);
            parseSseBlock(block, function (f) { applySearchFrame(seq, f); });
            if (seq !== search.seq) return;
          }
          return pump();
        });
      };
      return pump();
    }).then(function () {
      if (search.ctrl === ctrl) search.ctrl = null;
    }).catch(function (e) {
      if (seq !== search.seq) return;
      if (e && e.name === "AbortError") return;
      searchFailed(seq, e);
    });
  }

  // 立即（重新）发起当前查询：清空旧结果并进入 loading
  function triggerSearch() {
    var q = searchTerm.trim();
    if (!q) return;
    var seq = invalidateSearch();
    search.active = true;
    search.degraded = false;
    search.query = q;
    search.status = "loading";
    search.hits = [];
    search.total = null;
    search.complete = true;
    search.progress = "";
    search.error = "";
    search.errorCode = "";
    render();
    syncActive();
    runSearch(seq, q);
  }

  function onSearchInput(val) {
    searchTerm = String(val == null ? "" : val);
    var seq = invalidateSearch();
    if (!searchTerm.trim()) {
      resetSearchState();
      render();
      syncActive();
      return;
    }
    search.active = true;
    search.degraded = false;
    search.query = searchTerm.trim();
    search.status = "loading";
    search.hits = [];
    search.total = null;
    search.complete = true;
    search.progress = "";
    search.error = "";
    search.errorCode = "";
    render();
    syncActive();
    // 防抖 150ms 后发请求（seq 已被 invalidateSearch 占用）
    search.timer = setTimeout(function () {
      search.timer = null;
      if (seq !== search.seq) return;
      runSearch(seq, search.query);
    }, SEARCH_DEBOUNCE_MS);
  }

  function clearSearch() {
    invalidateSearch();
    resetSearchState();
    searchTerm = "";
    var searchEl = document.getElementById("session-search");
    if (searchEl) searchEl.value = "";
    render();
    syncActive();
  }

  // 安全渲染高亮摘要：区间外文本一律走 textContent/文本节点（不拼 innerHTML）；
  // 高亮是服务端给的摘要字符串 UTF-16 码元区间，越界/非法区间忽略并降级。
  function appendHighlighted(container, summary, marks) {
    var text = String(summary == null ? "" : summary);
    var spans = [];
    if (marks && marks.length) {
      for (var i = 0; i < marks.length; i++) {
        var pair = marks[i];
        if (!pair || pair.length < 2) continue;
        var a = Number(pair[0]);
        var b = Number(pair[1]);
        if (!isFinite(a) || !isFinite(b)) continue;
        a = Math.max(0, Math.floor(a));
        b = Math.min(text.length, Math.floor(b));
        if (a >= b) continue;
        spans.push([a, b]);
      }
    }
    spans.sort(function (x, y) { return x[0] - y[0] || x[1] - y[1]; });
    var cursor = 0;
    for (var j = 0; j < spans.length; j++) {
      var s = Math.max(spans[j][0], cursor);
      var e = spans[j][1];
      if (s >= e) continue;
      if (s > cursor) container.appendChild(document.createTextNode(text.slice(cursor, s)));
      var mark = document.createElement("mark");
      mark.className = "sitem-hit";
      mark.textContent = text.slice(s, e);
      container.appendChild(mark);
      cursor = e;
    }
    if (cursor < text.length) container.appendChild(document.createTextNode(text.slice(cursor)));
    if (!text.length) container.appendChild(document.createTextNode(""));
  }

  function mkResultRow(hit) {
    var id = String((hit && (hit["会话标识"] || hit.id)) || "");
    var title = String((hit && (hit["标题"] || hit.title)) || "未命名会话");
    var field = String((hit && (hit["字段"] || hit.field)) || "");
    var workdir = String((hit && (hit["工作目录"] || hit.workdir)) || "");
    var summary = String((hit && (hit["摘要"] != null ? hit["摘要"] : hit.summary)) || "");
    var marks = (hit && (hit["高亮"] || hit.highlights)) || [];

    var div = document.createElement("div");
    div.className = "sitem sitem-result" + (id === activeId ? " active" : "");
    div.dataset.id = id;
    div.title = title + (workdir ? "\n工作目录：" + workdir : "");

    var main = document.createElement("div");
    main.className = "sitem-main";
    var titleSpan = document.createElement("span");
    titleSpan.className = "sitem-title";
    titleSpan.textContent = title;
    main.appendChild(titleSpan);
    if (field) {
      var fieldSpan = document.createElement("span");
      fieldSpan.className = "sitem-field";
      fieldSpan.textContent = field;
      main.appendChild(fieldSpan);
    }
    div.appendChild(main);

    var sum = document.createElement("div");
    sum.className = "sitem-summary";
    appendHighlighted(sum, summary, marks);
    div.appendChild(sum);

    div.addEventListener("click", function () {
      if (typeof opts.onSelect === "function") {
        opts.onSelect(id, {
          id: id,
          标题: title,
          工作目录: workdir,
          最后更新: (hit && hit["最后更新"]) || ""
        }, hit);
      }
    });
    return div;
  }

  function mkSkeletonRow() {
    var div = document.createElement("div");
    div.className = "sitem sitem-skeleton";
    div.setAttribute("aria-hidden", "true");
    var l1 = document.createElement("div");
    l1.className = "sk-line sk-title";
    var l2 = document.createElement("div");
    l2.className = "sk-line sk-sub";
    div.appendChild(l1);
    div.appendChild(l2);
    return div;
  }

  function renderSearch() {
    if (!listEl) return;
    if (search.status === "loading") {
      for (var i = 0; i < 3; i++) listEl.appendChild(mkSkeletonRow());
      return;
    }
    if (search.status === "error") {
      var box = document.createElement("div");
      box.className = "sb-empty warn sb-search-error";
      var msg = document.createElement("div");
      msg.className = "sb-search-error-text";
      msg.textContent = "搜索失败：" + (search.error || "未知错误") +
        (search.errorCode ? "（" + search.errorCode + "）" : "");
      box.appendChild(msg);
      var retry = document.createElement("button");
      retry.type = "button";
      retry.className = "sitem-retry sb-search-retry";
      retry.textContent = "重试";
      retry.addEventListener("click", function (ev) {
        if (ev && ev.stopPropagation) ev.stopPropagation();
        triggerSearch();
      });
      box.appendChild(retry);
      listEl.appendChild(box);
      return;
    }
    if (search.status === "empty") {
      var empty = document.createElement("div");
      empty.className = "sb-empty sb-search-empty";
      empty.textContent = "无匹配结果";
      listEl.appendChild(empty);
      return;
    }
    // results
    for (var k = 0; k < search.hits.length; k++) {
      listEl.appendChild(mkResultRow(search.hits[k]));
    }
    if (!search.complete) {
      var hint = document.createElement("div");
      hint.className = "sb-search-hint";
      hint.textContent = "仍在建立索引…";
      listEl.appendChild(hint);
    }
    if (search.total != null && search.complete) {
      var foot = document.createElement("div");
      foot.className = "sb-search-total";
      foot.textContent = "共 " + search.total + " 条结果";
      listEl.appendChild(foot);
    }
  }

  function exportSession(id, title) {
    api("GET", "/api/sessions/" + encodeURIComponent(id) + "/export")
      .then(function (env) {
        var blob = new Blob([JSON.stringify(env, null, 2)], { type: "application/json" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = (title || "session").replace(/[\\/:*?"<>|]/g, "_") + ".json";
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      })
      .catch(function (e) {
        if (window.Messages) window.Messages.addSystem("导出失败：" + e.message, true);
      });
  }

  function importSessions(files) {
    if (!files || !files.length) return;
    var file = files[0];
    var reader = new FileReader();
    reader.onload = function (ev) {
      var payload;
      try { payload = JSON.parse(String(ev.target.result)); }
      catch (e) {
        if (window.Messages) window.Messages.addSystem("导入失败：文件不是合法 JSON", true);
        return;
      }
      api("POST", "/api/sessions/import", payload)
        .then(function (r) {
          refresh();
          if (typeof opts.onImported === "function") opts.onImported(r);
          if (window.Messages) window.Messages.addSystem("已导入会话：" + (r["标题"] || r["id"] || ""));
        })
        .catch(function (e) {
          if (window.Messages) window.Messages.addSystem("导入失败：" + e.message, true);
        });
    };
    reader.readAsText(file);
  }

  // ---------- 渲染 ----------
  function render() {
    if (!listEl) return;
    listEl.innerHTML = "";
    // 搜索态与普通列表互斥：搜索词非空时只渲染搜索结果/骨架/空态/错误态。
    if (search.active && searchTerm.trim()) {
      renderSearch();
      return;
    }
    var shown = filterItems(items);
    if (!shown.length) {
      listEl.innerHTML = '<div class="sb-empty">' +
        (items.length ? '没有匹配的会话' : '暂无会话，点击上方按钮新建') + '</div>';
      return;
    }
    for (var i = 0; i < shown.length; i++) {
      listEl.appendChild(mkItem(shown[i]));
    }
  }

  function mkItem(meta) {
    var id = meta.id || "";
    var title = meta.标题 || "新会话";
    var count = Number(meta.消息数 || 0);

    var div = document.createElement("div");
    div.className = "sitem" + (id === activeId ? " active" : "");
    div.dataset.id = id;
    div.title = title;

    // 用 DOM 节点构建（而非 innerHTML 拼接）：标题天然文本化，且零依赖 DOM 桩可驱动。
    var main = document.createElement("div");
    main.className = "sitem-main";
    var titleSpan = document.createElement("span");
    titleSpan.className = "sitem-title";
    titleSpan.textContent = title;
    main.appendChild(titleSpan);
    if (count > 0) {
      var badge = document.createElement("span");
      badge.className = "sitem-badge";
      badge.textContent = String(count);
      main.appendChild(badge);
    }
    div.appendChild(main);

    var metaRow = document.createElement("div");
    metaRow.className = "sitem-meta";
    var timeSpan = document.createElement("span");
    timeSpan.className = "sitem-time";
    timeSpan.textContent = relativeTime(meta.最后更新);
    metaRow.appendChild(timeSpan);
    var exportBtn = document.createElement("button");
    exportBtn.type = "button";
    exportBtn.className = "sitem-export";
    exportBtn.title = "导出会话";
    exportBtn.textContent = "⇩";
    metaRow.appendChild(exportBtn);
    var delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "sitem-del";
    delBtn.title = "删除会话";
    delBtn.textContent = "×";
    metaRow.appendChild(delBtn);
    div.appendChild(metaRow);

    // 导出按钮（阻止冒泡，避免触发切换会话）
    exportBtn.addEventListener("click", function (ev) {
      ev.stopPropagation(); exportSession(id, title);
    });

    // 单击：切换会话
    div.addEventListener("click", function () {
      if (typeof opts.onSelect === "function") opts.onSelect(id, meta);
    });

    // 双击：重命名（内联输入框）
    titleSpan.addEventListener("dblclick", function (ev) {
      ev.stopPropagation();
      startRename(div, titleSpan, id, title);
    });

    // 删除：阻止冒泡，confirm 后删除
    delBtn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (!window.confirm("删除会话「" + title + "」？该操作不可恢复。")) return;
      api("DELETE", "/api/sessions/" + encodeURIComponent(id))
        .then(function () {
          refresh();
          if (id === activeId && typeof opts.onDeleted === "function") opts.onDeleted(id);
        })
        .catch(function (e) {
          if (window.Messages) window.Messages.addSystem("删除失败：" + e.message, true);
        });
    });

    return div;
  }

  // ---------- 重命名（内联） ----------
  function startRename(itemEl, titleSpan, id, oldTitle) {
    var input = document.createElement("input");
    input.type = "text";
    input.className = "sitem-rename";
    input.value = oldTitle;
    input.maxLength = 100;
    titleSpan.replaceWith(input);
    input.focus();
    input.select();

    var done = false;
    var commit = function () {
      if (done) return;
      done = true;
      var next = input.value.trim();
      input.replaceWith(titleSpan);
      if (!next || next === oldTitle) return;
      api("PUT", "/api/sessions/" + encodeURIComponent(id) + "/标题", { 标题: next })
        .then(function (meta) {
          var span = itemEl.querySelector(".sitem-title");
          if (span) span.textContent = next;
          itemEl.title = next;
          for (var i = 0; i < items.length; i++) {
            if (items[i].id === id) { items[i].标题 = next; break; }
          }
          if (typeof opts.onRenamed === "function") opts.onRenamed(id, next);
        })
        .catch(function (e) {
          if (window.Messages) window.Messages.addSystem("重命名失败：" + e.message, true);
        });
    };
    var cancel = function () {
      if (done) return;
      done = true;
      input.replaceWith(titleSpan);
    };
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") commit();
      else if (ev.key === "Escape") cancel();
    });
    input.addEventListener("blur", commit);
  }

  // ---------- 拉取 + 刷新 ----------
  function refresh() {
    return api("GET", "/api/sessions")
      .then(function (list) {
        items = Array.isArray(list) ? list : [];
        // 搜索态下刷新：不清搜索词；本地移除已不存在的会话命中（如删除会话后）。
        if (search.active && searchTerm.trim()) {
          var alive = {};
          for (var a = 0; a < items.length; a++) alive[String(items[a].id || "")] = true;
          if (search.status === "results" || search.status === "empty") {
            var kept = [];
            for (var b = 0; b < search.hits.length; b++) {
              var hid = String((search.hits[b] && search.hits[b]["会话标识"]) || "");
              if (alive[hid]) kept.push(search.hits[b]);
            }
            search.hits = kept;
            if (search.complete) search.status = kept.length ? "results" : "empty";
            else search.status = "results";
          }
          render();
          syncActive();
          return;
        }
        render();
        syncActive();
      })
      .catch(function (e) {
        items = [];
        if (listEl) {
          var msg = e.status === 503 ? "会话持久化未启用，仅本次对话可用" : "会话列表加载失败：" + e.message;
          listEl.innerHTML = '<div class="sb-empty warn">' + escapeHtml(msg) + "</div>";
        }
      });
  }

  // 新建会话：清空搜索词并恢复普通列表，再 POST 后回调 onCreated（app.js 切换到新会话）
  function createSession() {
    if (!newBtnEl) return;
    clearSearch();
    newBtnEl.disabled = true;
    api("POST", "/api/sessions", { 标题: "新会话" })
      .then(function (meta) {
        newBtnEl.disabled = false;
        return refresh().then(function () {
          if (typeof opts.onCreated === "function") opts.onCreated(meta);
        });
      })
      .catch(function (e) {
        newBtnEl.disabled = false;
        if (window.Messages) window.Messages.addSystem("新建会话失败：" + e.message, true);
      });
  }

  // ---------- 状态同步 ----------
  function setActive(id) {
    activeId = id || "";
    syncActive();
  }

  function syncActive() {
    if (!listEl) return;
    var nodes = listEl.querySelectorAll(".sitem");
    for (var i = 0; i < nodes.length; i++) {
      nodes[i].classList.toggle("active", nodes[i].dataset.id === activeId);
    }
  }

  // 重命名后本地同步标题（不触发整表刷新，避免闪烁）
  function updateTitleLocal(id, title) {
    for (var i = 0; i < items.length; i++) {
      if (items[i].id === id) {
        items[i].标题 = title;
        break;
      }
    }
    render();
    syncActive();
  }

  // ---------- 初始化 ----------
  function init(userOpts) {
    opts = userOpts || {};
    listEl = document.getElementById("session-list");
    newBtnEl = document.getElementById("new-session-btn");
    if (newBtnEl) newBtnEl.addEventListener("click", createSession);
    var searchEl = document.getElementById("session-search");
    if (searchEl) searchEl.addEventListener("input", function (e) {
      onSearchInput(e.target.value);
    });
    var importBtn = document.getElementById("import-session-btn");
    importInputEl = document.getElementById("import-session-input");
    if (importBtn && importInputEl) {
      importBtn.addEventListener("click", function () { importInputEl.click(); });
      importInputEl.addEventListener("change", function (e) {
        importSessions(e.target.files); e.target.value = "";
      });
    }
    refresh();
  }

  window.Sidebar = {
    init: init,
    refresh: refresh,
    setActive: setActive,
    updateTitleLocal: updateTitleLocal,
    relativeTime: relativeTime,
    // T-1365：搜索态清理（新会话按钮/外部调用）；测试亦可驱动查询状态
    clearSearch: clearSearch,
    onSearchInput: onSearchInput,
    searchState: function () {
      return {
        active: search.active, degraded: search.degraded, status: search.status, query: search.query,
        hits: search.hits.length, total: search.total, complete: search.complete,
        progress: search.progress, error: search.error, errorCode: search.errorCode,
        seq: search.seq
      };
    }
  };
})();
