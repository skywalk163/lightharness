/* =====================================================================
 * lightharness WebUI — 斜杠命令面板（slash-palette.js，零依赖）
 * ---------------------------------------------------------------------
 * 对齐上游 apps/web 的 slash command palette：
 *  - 用户在输入框首位敲 "/" 时，在输入框上方弹出命令候选浮层
 *  - 支持 ↑/↓ 移动高亮、Enter/Tab 选中、Esc 关闭
 *  - 命令集与 src/cli外壳.light 的 斜杠命令表 对齐：
 *    /help /clear /model /compact /save /resume /exit
 *  - 选中后把命令回填到输入框（/clear /exit 等由宿主解释或在 app.js 接管）；
 *    本组件纯展示与键盘导航，不触碰发送逻辑。
 * 全局暴露 window.SlashPalette。
 * ===================================================================== */
(function () {
  "use strict";

  var COMMANDS = [
    { cmd: "/help",    desc: "显示可用命令与快捷键" },
    { cmd: "/clear",   desc: "清空当前会话上下文（新对话）" },
    { cmd: "/model",   desc: "切换当前模型" },
    // T-0398：/compact 与输入区「压缩」按钮同一条通道（文案保持一致）
    { cmd: "/compact", desc: "压缩上下文：旧消息进摘要，保留最近消息" },
    { cmd: "/save",    desc: "立即保存当前会话" },
    { cmd: "/resume",  desc: "恢复历史会话" },
    { cmd: "/exit",    desc: "退出会话（关闭面板）" }
  ];

  var panel = null;
  var inputEl = null;
  var opts = {};        // { onPick(cmd) }
  var items = [];      // 当前过滤后的命令
  var activeIdx = 0;
  var open = false;

  // T-0840：模糊 / 跨语言匹配（对标 dsh v0.3.0-rc.1「输入 cpt 可找到 /compact」）
  function normText(s) {
    return String(s == null ? "" : s).replace(/^\/+/, "").toLowerCase().replace(/\s+/g, "");
  }

  // 打分：完全命中 120 > 前缀 100 > 子串 80 > 连续子序列 60(+间隔加成) > 描述命中 40 > 0
  function matchScore(cmd, desc, q) {
    var c = normText(cmd);
    var d = normText(q);
    if (!d || !c) return 0;
    if (c === d) return 120;
    if (c.indexOf(d) === 0) return 100;
    // 单字符不做子串匹配（否则 'x' 会命中 /exit），只有 ≥2 字符才放宽
    if (d.length >= 2 && c.indexOf(d) > 0) return 80;
    // 连续子序列：cpt -> c…p…t（按字符顺序出现）
    var i = 0, gap = 0, last = -1;
    for (var j = 0; j < c.length && i < d.length; j++) {
      if (c.charAt(j) === d.charAt(i)) {
        if (last >= 0) gap += (j - last - 1);
        last = j;
        i++;
      }
    }
    if (d.length >= 2 && i === d.length) return 60 + Math.max(0, 20 - gap * 2);
    // 描述命中：中文输入（如「压缩」）也能找到命令
    var descText = String(desc == null ? "" : desc).toLowerCase();
    if (descText.indexOf(d) !== -1) return 40;
    return 0;
  }

  function ensurePanel() {
    if (panel) return panel;
    panel = document.createElement("div");
    panel.className = "slash-palette";
    panel.hidden = true;
    document.body.appendChild(panel);
    return panel;
  }

  function render() {
    if (!items.length) { close(); return; }
    var p = ensurePanel();
    p.innerHTML = "";
    for (var i = 0; i < items.length; i++) {
      (function (it, idx) {
        var row = document.createElement("div");
        row.className = "slash-item" + (idx === activeIdx ? " active" : "");
        var c = document.createElement("span");
        c.className = "slash-cmd";
        c.textContent = it.cmd;
        var d = document.createElement("span");
        d.className = "slash-desc";
        d.textContent = it.desc;
        row.appendChild(c);
        row.appendChild(d);
        row.addEventListener("mousedown", function (e) {
          e.preventDefault();   // 抢在 input blur 前选中
          pick(idx);
        });
        p.appendChild(row);
      })(items[i], i);
    }
    // 定位到输入框上方
    if (inputEl) {
      var r = inputEl.getBoundingClientRect();
      p.style.left = r.left + "px";
      p.style.bottom = (window.innerHeight - r.top + 6) + "px";
      p.style.width = Math.max(r.width, 260) + "px";
    }
    p.hidden = false;
    open = true;
  }

  function close() {
    if (panel) panel.hidden = true;
    open = false;
    items = [];
  }

  function pick(idx) {
    var it = items[idx];
    if (!it) return;
    close();
    if (inputEl) {
      inputEl.value = it.cmd + " ";
      inputEl.focus();
    }
    if (typeof opts.onPick === "function") opts.onPick(it.cmd);
  }

  // 输入变化时：以 "/" 开头立即弹；否则只在「强匹配」时弹，避免普通打字被面板打扰
  function onInput() {
    if (!inputEl) return;
    var v = inputEl.value;
    var q = String(v || "").trim();
    if (!q || q.indexOf(" ") !== -1) { close(); return; }
    var scored = [];
    for (var i = 0; i < COMMANDS.length; i++) {
      var sc = matchScore(COMMANDS[i].cmd, COMMANDS[i].desc, q);
      if (sc > 0) scored.push({ it: COMMANDS[i], sc: sc, idx: i });
    }
    scored.sort(function (a, b) { return b.sc - a.sc || a.idx - b.idx; });
    var typed = q.charAt(0) === "/";
    var best = scored.length ? scored[0].sc : 0;
    if (!typed && best < 60) { close(); return; }
    items = scored.slice(0, 8).map(function (x) { return x.it; });
    activeIdx = 0;
    if (!items.length) { close(); return; }
    render();
  }

  function onKeydown(e) {
    if (!open) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (items.length) activeIdx = (activeIdx + 1) % items.length;
      render();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (items.length) activeIdx = (activeIdx - 1 + items.length) % items.length;
      render();
    } else if (e.key === "Enter" || e.key === "Tab") {
      if (open) { e.preventDefault(); pick(activeIdx); }
    } else if (e.key === "Escape") {
      e.preventDefault(); close();
    }
  }

  function init(userOpts) {
    opts = userOpts || {};
    inputEl = opts.input || document.getElementById("input");
    if (!inputEl) return;
    inputEl.addEventListener("input", onInput);
    inputEl.addEventListener("keydown", onKeydown, true); // 捕获阶段，抢在发送前
    document.addEventListener("click", function (e) {
      if (open && panel && !panel.contains(e.target) && e.target !== inputEl) close();
    });
  }

  window.SlashPalette = { init: init, close: close, commands: COMMANDS, matchScore: matchScore,
    isOpen: function () { return open; } };
})();
