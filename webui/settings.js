/* =====================================================================
 * lightharness WebUI — 设置对话框（settings.js，零依赖）
 * ---------------------------------------------------------------------
 * 职责：按实拍截图复刻 dsh 设置对话框，四页签（通用设置 / 模型 / 内置插件 /
 *      Agent 预设），通用设置 9 行由服务端「行集」驱动渲染。
 *      R107-D：模型 / 内置插件 / Agent 预设 三页已改为「真实渲染」（消费 A/B/C 线
 *      契约形状），可列出清单、可点开详情、模型页可编辑、密钥永不回显；并按
 *      status ∈ ok|loading|unavailable 区分加载中 / 不可用态。
 * 数据契约（src/web服务器.light 提供）：
 *   GET  /api/settings          → {页签,页签标识,页签说明,通用设置,模型,内置插件,Agent预设}
 *   GET  /api/settings/document → {路径,可用}
 *   POST /api/settings          body {"行":<行id>,"值":<新值>} → 200 {"状态":"ok","行集":[...]}；
 *                               非法 → 400 {"错误":<消息>}
 * 兼容性：通用设置 若没有「行集」（旧形状 {"内置插件":{"按模式":{...}}}）不崩，
 *        渲染一行提示「通用设置行集尚未接入」，其余三个页签照常渲染。
 * R106-B 新增：
 *   - 设置生效：GET /api/settings/effective?系统偏好=dark|light（matchMedia 上报，服务端权威解析 system）
 *     → data-theme / --msg-font-size / data-link-target / data-lang 应用到页面；降级项显式提示，不静默。
 *   - 入口统一：顶栏齿轮（app.js 改绑 LightSettings.open）；模型页签「配置大模型」按钮经
 *     window.showConfigPanel 调起旧面板（app.js 暴露），旧面板不删除。
 *   - 快捷键编辑器面板：替换原「宿主面未接入」2 秒提示；数据全走 GET/POST /api/shortcuts，
 *     保留/冲突规则不在前端重算，错误文案一律回显服务端返回的「错误」字段（规则权威在 D 线模块）。
 * 依赖：无第三方库；样式见 settings.css；入口按钮见 index.html 的 .settings-entry。
 * R108-G 新增（前端消费 C/D/F 三线新数据）：
 *   - 引导：GET/POST /api/settings/onboarding，两步渲染（welcome-notice / deepseek-official），
 *     密钥永不回显；页面级首访浮层（.settings-ob-page）与设置内浮层（.settings-ob-layer）共用同一渲染/保存逻辑。
 *   - 侧栏插件面板：GET /api/settings/plugin-panel，只读渲染（无任何写控件）；
 *     本仓可用恒假 → 只出「本部署没有可管理的 profile，无法安装或启停插件。」不可用态。
 *   - 多 provider + 发现：GET /api/settings/providers + POST /discover（§2.2 route 校验、
 *     「获取可用模型」按钮三态、候选弹窗 12 条文案逐字）；route 校验正则前端实现，注释声明上游只在客户端做的偏离。
 * 全局暴露 window.LightSettings（含纯渲染函数，供本地 mock 断言使用）
 *           与 window.SettingsApply（纯换算函数导出点，供 .scratch/r106b_assert.mjs 驱动）
 *           与 window.SettingsPanels（R108-G：C/F 线纯渲染函数导出点，供 .scratch/r108g_assert.mjs 驱动）。
 * ===================================================================== */
(function () {
  "use strict";

  var G = (typeof window !== "undefined") ? window
        : (typeof globalThis !== "undefined") ? globalThis : {};
  var HAS_DOM = (typeof document !== "undefined" && !!document && !!document.createElement);

  // ---------- 工具 ----------
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function svg(body, size) {
    var n = size || 16;
    return '<svg viewBox="0 0 24 24" width="' + n + '" height="' + n + '" ' +
      'fill="none" stroke="currentColor" stroke-width="1.6" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + body + "</svg>";
  }

  // 线性风格内联 SVG（禁用 emoji）
  var ICONS = {
    gear: svg('<circle cx="12" cy="12" r="3.2"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.6a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>'),
    layers: svg('<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>'),
    sliders: svg('<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>'),
    user: svg('<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>'),
    sun: svg('<circle cx="12" cy="12" r="4.2"/><line x1="12" y1="1.8" x2="12" y2="4.2"/><line x1="12" y1="19.8" x2="12" y2="22.2"/><line x1="4.4" y1="4.4" x2="6" y2="6"/><line x1="18" y1="18" x2="19.6" y2="19.6"/><line x1="1.8" y1="12" x2="4.2" y2="12"/><line x1="19.8" y1="12" x2="22.2" y2="12"/><line x1="4.4" y1="19.6" x2="6" y2="18"/><line x1="18" y1="6" x2="19.6" y2="4.4"/>'),
    moon: svg('<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>'),
    monitor: svg('<rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/>'),
    x: svg('<line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/>'),
    dot: svg('<circle cx="12" cy="12" r="6"/>')
  };

  var APPEARANCE_ICON = { light: "sun", dark: "moon", system: "monitor" };

  var DEFAULT_TABS = [
    { id: "general", label: "通用设置", icon: "gear" },
    { id: "models", label: "模型", icon: "layers" },
    { id: "builtin-plugins", label: "内置插件", icon: "sliders" },
    { id: "agent-presets", label: "Agent预设", icon: "user" }
  ];

  // ---------- 状态 ----------
  var ST = {
    open: false,
    tab: "general",
    data: null,          // GET /api/settings 全量结构
    rows: [],            // 通用设置.行集（服务端顺序为准）
    generalRaw: null,    // 通用设置 原始对象（可能是旧形状）
    doc: null,           // GET /api/settings/document → {路径,可用}
    loadError: "",
    loading: false,
    timers: {},          // 行 id → 防抖定时器
    prev: {},            // 行 id → 变更前的值（失败回滚用）
    pendingConfirm: null, // {rowId, value}
    // R106-B：快捷键面板状态
    scOpen: false,       // 面板是否打开（替代通用设置行渲染）
    scData: null,        // GET /api/shortcuts 响应 {"文档","自定义计数","目录"}
    scError: "",         // 面板级错误（服务不可用等）
    scMsg: "",           // 服务端回显消息（400 错误文案原样展示）
    scConfirmAll: false, // 「恢复全部默认」确认条
    scRecId: null,        // 录制态的命令 id（null = 未在录制）
    // R108-G：C / D / F 线新数据（独立端点，加载失败不阻塞四页签渲染）
    onboarding: null,     // GET /api/settings/onboarding（C 线）
    obOpen: false,        // 引导浮层是否打开（覆盖设置内容）
    obBusy: false,        // 引导「保存中…」
    obErr: "",            // 引导保存失败逐字回显
    pluginPanel: null,    // GET /api/settings/plugin-panel（F 线）
    cwd: null,            // GET /api/cwd {工作目录, 来源}
    cwdBusy: false,
    cwdMsg: "",
    providers: null,      // GET /api/settings/providers（D 线目录）
    providersView: {      // provider 添加表单/发现候选的前端视图状态
      baseURL: "", 显示名: "", api: "", 协议选项: [], 地址空: false, 发现中: false,
      候选: null, 搜索: "", 选中: [],
      // T-0638：提交中禁用防重复；提交失败逐字回显在 .settings-provider-submit-err
      提交中: false, 提交错误: "", 校验: { route: "", 消息: "" },
      // T-0875：候选弹窗内「添加所选」的就地错误（未勾选等），不静默吞点击
      采纳错误: ""
    },
    // jet-hub（本地提供商枢纽）：GET /api/settings/providers/jet-hub 的探测结果 + 交互态
    jetHub: null,          // {可用, 地址, 地址来源, 有密钥, 密钥来源, 模型, 推荐, 错误}
    jetHubSel: "",         // 用户在下拉里选中的模型 id
    jetHubBusy: false,     // 应用/刷新请求在途
    jetHubMsg: "",         // 成功提示（只放文案）
    jetHubErr: ""          // 失败提示（服务端逐字）
  };

  var el = {}; // DOM 缓存

  // T-0875：发现 → 采纳 这段窗口内暂存 API 密钥。
  //   ⛔ 不进 ST.providersView、不参与渲染、不落盘；提交成功即清空。
  //   原因：发现成功后 renderContent() 会重建表单，而密钥输入框按设计恒为空（不回显），
  //   不暂存就会导致「添加所选」提交时丢密钥，供应商落盘但凭据缺失。
  var 暂存密钥 = "";

  // T-0878：每个 provider 的编辑草稿（模型增删先落这里，保存时才 POST）。
  //   只存非敏感的 baseURL/api/显示名/模型 id；密钥仍只从输入框/瞬态槽取。
  var 提供商编辑草稿 = {};

  // ---------- API（沿用 sidebar.js / app.js 的 fetch 写法风格） ----------
  function authToken() {
    // T-0884：优先用 app.js 留在内存里的单一令牌（地址栏已被剥离，不能只读 search）
    try {
      if (typeof window !== "undefined" && window.LightHarnessAuth &&
          window.LightHarnessAuth.token) {
        return window.LightHarnessAuth.token;
      }
      return (typeof location !== "undefined" && location.search &&
              typeof URLSearchParams !== "undefined")
        ? (new URLSearchParams(location.search).get("token") || "") : "";
    } catch (e) { return ""; }
  }

  function api(method, url, body) {
    var initObj = { method: method, headers: {} };
    var tk = authToken();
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
          var raw = data && (data["错误"] || data.error || data.message);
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

  // ---------- 纯渲染：页签导航 ----------
  function tabsOf(data) {
    var labels = data && data["页签"];
    var ids = data && data["页签标识"];
    if (!Array.isArray(labels) || !labels.length) return DEFAULT_TABS;
    var out = [];
    for (var i = 0; i < labels.length; i++) {
      var fallback = DEFAULT_TABS[i] || { id: String(i), label: labels[i], icon: "dot" };
      out.push({
        id: (Array.isArray(ids) && ids[i]) ? ids[i] : fallback.id,
        label: labels[i],
        icon: fallback.icon
      });
    }
    return out;
  }

  function renderNavHtml(tabs, activeTab) {
    var list = Array.isArray(tabs) && tabs.length ? tabs : DEFAULT_TABS;
    var disabled = !ST.data;
    var h = "";
    for (var i = 0; i < list.length; i++) {
      var t = list[i];
      var cls = "settings-nav-item" +
        (t.id === activeTab ? " is-active" : "") + (disabled ? " is-disabled" : "");
      h += '<button type="button" class="' + cls + '" data-tab-id="' + esc(t.id) + '">' +
           (ICONS[t.icon] || ICONS.dot) +
           '<span class="settings-nav-label">' + esc(t.label) + "</span></button>";
    }
    return h;
  }

  // ---------- 纯渲染：单个控件的 HTML（选项一律来自「选项」数组，禁止写死） ----------
  function renderControlHtml(row) {
    var id = esc(row.id);
    var type = row["类型"] || "";
    var val = row["值"];
    var opts = Array.isArray(row["选项"]) ? row["选项"] : [];
    var i, o;

    if (type === "下拉") {
      var h = '<select class="settings-select" data-row-id="' + id + '">';
      for (i = 0; i < opts.length; i++) {
        o = opts[i] || {};
        h += '<option value="' + esc(o["值"]) + '"' +
             (String(o["值"]) === String(val) ? " selected" : "") + ">" +
             esc(o["标签"] != null ? o["标签"] : o["值"]) + "</option>";
      }
      h += "</select>";
      return h;
    }

    if (type === "卡片三选") {
      var c = '<div class="settings-cards" data-row-id="' + id + '">';
      for (i = 0; i < opts.length; i++) {
        o = opts[i] || {};
        var iconKey = APPEARANCE_ICON[String(o["值"])] || "dot";
        c += '<button type="button" class="settings-card' +
             (String(o["值"]) === String(val) ? " is-active" : "") +
             '" data-value="' + esc(o["值"]) + '" aria-pressed="' +
             (String(o["值"]) === String(val) ? "true" : "false") + '">' +
             (ICONS[iconKey] || ICONS.dot) +
             '<span>' + esc(o["标签"] != null ? o["标签"] : o["值"]) + "</span></button>";
      }
      c += "</div>";
      return c;
    }

    if (type === "数字") {
      var min = row["最小"], max = row["最大"];
      var n = '<input type="number" class="settings-number" data-row-id="' + id + '" value="' +
        esc(val) + '"' +
        (min != null ? ' min="' + esc(min) + '"' : "") +
        (max != null ? ' max="' + esc(max) + '"' : "") + ">";
      n += '<span class="settings-unit">' + esc(row["单位"] != null ? row["单位"] : "px") + "</span>";
      return n;
    }

    if (type === "开关") {
      var on = (val === true || val === "true" || val === "真");
      return '<button type="button" class="settings-switch' + (on ? " is-on" : "") +
        '" data-row-id="' + id + '" role="switch" aria-checked="' + (on ? "true" : "false") +
        '"><span class="settings-switch-knob"></span></button>';
    }

    if (type === "按钮") {
      return '<button type="button" class="settings-line-btn" data-row-id="' + id + '">' +
        esc(row["按钮"] != null ? row["按钮"] : "编辑快捷键") + "</button>";
    }

    // 未知类型：只读展示，不崩
    return '<span class="settings-row-desc">' + esc(val) + "</span>";
  }

  function renderRowHtml(row) {
    var desc = row["描述"] || "";
    return '<div class="settings-row" data-row-id="' + esc(row.id) + '">' +
      '<div class="settings-row-main">' +
        '<div class="settings-row-title">' + esc(row["标题"] != null ? row["标题"] : row.id) + "</div>" +
        (desc ? '<div class="settings-row-desc">' + esc(desc) + "</div>" : "") +
        '<div class="settings-row-error" hidden></div>' +
        '<div class="settings-row-hint" hidden></div>' +
      "</div>" +
      '<div class="settings-row-ctrl">' + renderControlHtml(row) + "</div>" +
      "</div>";
  }

  function renderRowsHtml(rows) {
    var h = "";
    for (var i = 0; i < rows.length; i++) h += renderRowHtml(rows[i]);
    return h;
  }

  // ---------- 工作目录卡片（独立于九行行集，走 /api/cwd）----------
  function renderCwdCard() {
    var c = ST.cwd || {};
    var dir = c["工作目录"] || "";
    var src = c["来源"] || "";
    var h = '<div class="settings-cwd-card">' +
      '<div class="settings-row-main">' +
      '<div class="settings-row-title">工作目录</div>' +
      '<div class="settings-row-desc">文件读写与 bash 工具将限制在此目录内；新会话默认使用此目录。' +
      (src ? '（当前来源：' + esc(src === "设置" ? "用户设置" : "服务启动目录") + '）' : '') +
      '</div></div>' +
      '<div class="settings-cwd-row">' +
      '<input type="text" class="settings-input settings-cwd-input" id="settings-cwd-input" ' +
      'placeholder="输入绝对目录，如 /home/user/project" value="' + esc(dir) + '">' +
      '<button type="button" class="btn settings-cwd-save"' + (ST.cwdBusy ? ' disabled' : '') + '>' +
      (ST.cwdBusy ? '保存中…' : '应用') + '</button></div>';
    if (ST.cwdMsg) h += '<div class="settings-cwd-msg">' + esc(ST.cwdMsg) + '</div>';
    h += '</div>';
    return h;
  }

  function onCwdSave(btn) {
    if (ST.cwdBusy) return;
    var card = btn && btn.closest ? btn.closest(".settings-cwd-card") : null;
    var input = card ? card.querySelector(".settings-cwd-input") : document.getElementById("settings-cwd-input");
    var dir = input ? String(input.value || "").trim() : "";
    if (!dir) { ST.cwdMsg = "请输入工作目录路径"; renderContent(); return; }
    ST.cwdBusy = true; ST.cwdMsg = ""; renderContent();
    api("POST", "/api/cwd", { 工作目录: dir })
      .then(function (d) {
        ST.cwdBusy = false;
        ST.cwd = { "工作目录": d && d["工作目录"] || dir, "来源": "设置" };
        ST.cwdMsg = "已应用：" + (d && d["工作目录"] || dir);
        renderContent();
      })
      .then(null, function (e) {
        ST.cwdBusy = false;
        ST.cwdMsg = "应用失败：" + (e && e.message ? e.message : "未知错误");
        renderContent();
      });
  }

  // ---------- 纯渲染：四个页签内容 ----------
  function renderGeneralHtml(general) {
    var cwdHtml = renderCwdCard();
    var rows = general && Array.isArray(general["行集"]) ? general["行集"] : [];
    if (!rows.length) {
      // 旧形状（A 线未合流）：不崩，给一行提示；顺带把已有只读数据显示出来
      var h = '<div class="settings-note">通用设置行集尚未接入</div>';
      var pm = general && general["内置插件"] && general["内置插件"]["按模式"];
      if (pm && typeof pm === "object") {
        var keys = Object.keys(pm);
        h += '<div class="settings-row"><div class="settings-row-main">' +
             '<div class="settings-row-title">内置插件（按模式，只读）</div>' +
             '<div class="settings-row-desc">数据来自 通用设置.内置插件.按模式，等待「行集」接入后落到正式控件</div>' +
             "</div><div class=\"settings-row-ctrl\"><span class=\"settings-row-desc\">";
        for (var k = 0; k < keys.length; k++) {
          h += esc(keys[k]) + "：" + esc(pm[keys[k]]) + (k < keys.length - 1 ? "　" : "");
        }
        h += "</span></div></div>";
      }
      return cwdHtml + h;
    }
    return cwdHtml + renderRowsHtml(rows);
  }

  // §2.1 模型页（真实数据 + 可编辑；密钥永不回显，T-7）
  function 字段(label, control) {
    return '<div class="settings-model-field">' +
      '<label class="settings-model-field-label">' + esc(label) + "</label>" + control + "</div>";
  }

  // T-0878：该 provider 自己的模型行。
  //   自定义行只信 providers.json 的 模型（字符串 id 列表）；内置 deepseek-official 才回退全局模型行。
  function 提供商模型行(p, model) {
    var own = (p && Array.isArray(p["模型"])) ? p["模型"] : [];
    var out = [];
    for (var i = 0; i < own.length; i++) {
      var it = own[i];
      if (it && typeof it === "object") out.push(it);
      else out.push({ id: String(it), name: String(it) });
    }
    if (out.length) return out;
    if (p && p["provider"] === "deepseek-official" && model && Array.isArray(model["模型行"])) {
      return model["模型行"].slice();
    }
    return out;
  }

  function 找提供商行(route) {
    var rows = (ST.providers && Array.isArray(ST.providers["提供商行"]))
      ? ST.providers["提供商行"] : [];
    for (var i = 0; i < rows.length; i++) {
      if (String((rows[i] || {})["provider"] || "") === String(route || "")) return rows[i];
    }
    return {};
  }

  function 取提供商草稿(route, p, model) {
    var key = String(route || "");
    if (!提供商编辑草稿[key]) {
      提供商编辑草稿[key] = { 模型: 提供商模型行(p || 找提供商行(key), model).slice(), 展开: false };
    }
    return 提供商编辑草稿[key];
  }

  // 提供商编辑卡（默认折叠；点行上的「编辑」展开相邻 <details>）
  // ⛔ 密钥 input 恒 value=""；任何环节都不把明文写进 DOM/state。
  function 渲染提供商编辑卡(p, model) {
    var route = String(p["provider"] || "");
    var 草稿 = 取提供商草稿(route, p, model);
    var cred = p["凭据"] || {};
    var configured = (cred["configured"] === true || cred["configured"] === "真");
    var keyPlaceholder = configured ? "已配置——输入新值可替换" : "输入 API 密钥";
    var protos = Array.isArray(model["协议选项"]) ? model["协议选项"] : [];
    var sel = '<select class="settings-select" data-field="api"><option value="">未选择</option>';
    for (var i = 0; i < protos.length; i++) {
      var o = protos[i] || {};
      sel += '<option value="' + esc(o["值"]) + '"' +
        ((p["api"] === o["值"]) ? " selected" : "") + ">" +
        esc(o["标签"] != null ? o["标签"] : o["值"]) + "</option>";
    }
    sel += "</select>";

    var h = '<details class="settings-model-edit" data-edit-provider="' + esc(p["provider"] || "") + '"' +
      (草稿["展开"] ? " open" : "") + '>' +
      '<summary class="settings-model-edit-summary">编辑</summary>' +
      '<div class="settings-model-edit-body">';
    // API 密钥（password，永不回显，value 恒空）
    h += 字段("API 密钥",
      '<input type="password" class="settings-input settings-model-key" data-field="api_key" ' +
      'placeholder="' + esc(keyPlaceholder) + '" value="" autocomplete="off">');
    // API 地址（存储键 baseURL）
    h += 字段("API 地址",
      '<input type="text" class="settings-input" data-field="base_url" value="' +
      esc(p["baseURL"] != null ? p["baseURL"] : "") + '">');
    // API 协议（存储键 api；选项标签逐字）
    h += 字段("API 协议", sel);
    // 显示名称
    h += 字段("显示名称",
      '<input type="text" class="settings-input" data-field="display_name" value="' + esc(p["显示名"] || "") + '">');
    // 自定义设置（折叠；其余字段在 cordis.patch.yml 的提示）
    h += foldHtml("自定义设置", "其余字段在 cordis.patch.yml 中，请直接编辑对应段。");
    // 模型目录区
    h += '<div class="settings-model-catalog"><div class="settings-model-catalog-title">模型目录</div>';
    // 内置 provider 仍走全局模型行（老语义）；自定义 provider 只看自己的草稿。
    var rows = (route === "deepseek-official")
      ? (model && Array.isArray(model["模型行"]) ? model["模型行"] : [])
      : (Array.isArray(草稿["模型"]) ? 草稿["模型"] : []);
    if (route === "deepseek-official" && model && model["模型目录继承"] === true) {
      h += '<div class="settings-note">正在使用适配器默认模型</div>';
    } else if (!rows.length) {
      h += '<div class="settings-note">模型选择器中将不显示任何模型；目录外 ID 仍可直接发送。</div>';
    } else {
      h += '<div class="settings-model-catalog-list">';
      for (var j = 0; j < rows.length; j++) {
        var m = rows[j] || {};
        var advBody = "上下文窗口：" + esc(m["上下文窗口"] != null ? m["上下文窗口"] : "") +
          "<br>最大输出：" + esc(m["最大输出"] != null ? m["最大输出"] : "使用提供商默认值") +
          "<br>输入类型：" + esc(Array.isArray(m["输入类型"]) ? m["输入类型"].join("、") : "");
        h += '<div class="settings-model-row-item" data-model-id="' + esc(m["id"] || "") + '">' +
          '<span class="settings-model-row-name">' + esc(m["name"] != null ? m["name"] : m["id"]) + "</span>" +
          '<span class="settings-model-row-id">' + esc(m["id"] || "") + "</span>" +
          '<button type="button" class="settings-sc-btn settings-model-row-del" data-model-act="del" ' +
          'data-model-id="' + esc(m["id"] || "") + '">删除模型</button>' +
          '<details class="settings-model-row-adv"><summary>模型选项</summary>' +
          '<div class="settings-model-row-adv-body">' + advBody + "</div></details></div>";
      }
      h += "</div>";
    }
    h += '<div class="settings-model-catalog-actions">' +
      '<button type="button" class="settings-sc-btn" data-model-act="reset" ' +
      'data-provider="' + esc(p["provider"] || "") + '">恢复默认模型</button>' +
      '<button type="button" class="settings-sc-btn" data-model-act="add">添加模型</button>' +
      "</div>";
    // 底部 取消 / 保存 + 错误回显位
    h += '<div class="settings-model-edit-error" hidden></div>' +
      '<div class="settings-model-edit-actions">' +
      '<button type="button" class="settings-confirm-cancel settings-model-cancel">取消</button>' +
      '<button type="button" class="settings-confirm-go settings-model-save" ' +
      'data-provider="' + esc(p["provider"] || "") + '">保存</button>' +
      "</div></div></details>";
    return h;
  }

  // jet-hub 卡片：本地提供商枢纽（dsh-providers-hub）自动发现 + 一键切换模型来源。
  //   数据源 GET /api/settings/providers/jet-hub；应用 POST .../jet-hub/apply。
  //   ⛔ 卡片只显示「密钥已找到 / 未找到 + 来源」，永不显示密钥明文。
  function 渲染枢纽卡片() {
    var jh = ST.jetHub;
    var h = '<div class="settings-jet-hub" id="settings-jet-hub">' +
      '<div class="settings-jet-hub-head">' +
      '<span class="settings-jet-hub-title">jet-hub</span>' +
      '<span class="settings-jet-hub-sub">本地提供商枢纽</span>' +
      '<button type="button" class="settings-sc-btn settings-jet-hub-refresh">刷新</button>' +
      "</div>";
    if (jh == null) {
      h += '<div class="settings-note">尚未探测。点「刷新」连接本机 jet-hub 网关。</div></div>';
      return h;
    }
    var ok = (jh["可用"] === true || jh["可用"] === "真");
    var dot = ok ? "is-ok" : "is-missing";
    var state = ok ? ("已连接 · " + (jh["总数"] || 0) + " 个模型") : "未连接";
    h += '<div class="settings-jet-hub-state"><span class="settings-cred-dot ' + dot + '"></span>' +
      esc(state) + '<span class="settings-jet-hub-addr">' + esc(jh["地址"] || "") + "</span></div>";
    h += '<div class="settings-note">密钥：' + (jh["有密钥"] ? "已找到" : "未找到") +
      "（" + esc(jh["密钥来源"] || "") + "）</div>";
    if (!ok) {
      h += '<div class="settings-provider-error">' + esc(jh["错误"] || "未连接") + "</div>" +
        '<div class="settings-note">先在 DeepSeek Harness 里启用 jet-hub 插件（网关缺省 127.0.0.1:8326），' +
        "或设 JET_HUB_BASE_URL / JET_HUB_API_KEY 指向已有网关。</div></div>";
      return h;
    }
    var models = Array.isArray(jh["模型"]) ? jh["模型"] : [];
    var sel = ST.jetHubSel || jh["推荐"] || "";
    h += '<div class="settings-jet-hub-pick">' +
      '<label class="settings-model-field-label" for="settings-jet-hub-model">模型</label>' +
      '<select class="settings-select" id="settings-jet-hub-model">';
    var groups = [];
    var index = {};
    for (var i = 0; i < models.length; i++) {
      var m = models[i] || {};
      var prov = m["提供商"] || "未知";
      if (!index[prov]) { index[prov] = []; groups.push(prov); }
      index[prov].push(m);
    }
    for (var g = 0; g < groups.length; g++) {
      var p = groups[g];
      h += '<optgroup label="' + esc(p) + '">';
      var list = index[p];
      for (var k = 0; k < list.length; k++) {
        var mm = list[k] || {};
        var id = mm["id"] || "";
        var label = (mm["名称"] && mm["名称"] !== id) ? (mm["名称"] + "  ·  " + id) : id;
        h += '<option value="' + esc(id) + '"' + (id === sel ? " selected" : "") + ">" + esc(label) + "</option>";
      }
      h += "</optgroup>";
    }
    h += "</select>" +
      '<button type="button" class="settings-confirm-go settings-jet-hub-apply"' +
      (ST.jetHubBusy ? " disabled" : "") + ">" + (ST.jetHubBusy ? "切换中…" : "使用此模型") + "</button></div>";
    if (ST.jetHubMsg) h += '<div class="settings-jet-hub-msg">' + esc(ST.jetHubMsg) + "</div>";
    if (ST.jetHubErr) h += '<div class="settings-provider-error">' + esc(ST.jetHubErr) + "</div>";
    h += "</div>";
    return h;
  }

  // T-0875：模型页的提供商行以 D 线目录（ST.providers）为准——它包含新加的自定义行；
  //   /api/settings 的「模型.提供商行」只给内置行，不能拿来判断「加没加上」。
  function 模型页提供商行(model, 目录) {
    if (目录 && Array.isArray(目录["提供商行"]) && 目录["提供商行"].length) return 目录["提供商行"];
    if (model && Array.isArray(model["提供商行"])) return model["提供商行"];
    return [];
  }

  function renderModelHtml(model, status) {
    if (status === "loading") return '<div class="settings-loading">正在加载设置…</div>';
    if (status === "unavailable" || model == null)
      return '<div class="settings-error-box">模型服务不可用，暂时无法编辑。请检查后端连接后重试。</div>';
    var txt = (model["说明"] != null) ? model["说明"] : "填入各提供商的 API 密钥即可使用其模型。";
    var h = '<div class="settings-note">' + esc(txt) + "</div>";
    if (model["只读"] === true || model["只读"] === "真")
      h += '<div class="settings-note">当前部署的设置文档为只读。</div>';
    // jet-hub：本地提供商枢纽（模型来源一键切换）
    h += 渲染枢纽卡片();
    // R108-G：模型页签内接入 D 线「添加模型提供商」表单与候选弹窗（§2.2）
    if (ST.providers != null) {
      h += 渲染添加表单(
        Array.isArray(ST.providers["提供商行"]) ? ST.providers["提供商行"] : [], ST.providersView);
    }
    if (ST.providersView && ST.providersView["fetchErr"]) {
      h += '<div class="settings-provider-error">' + esc(ST.providersView["fetchErr"]) + "</div>";
    }
    var provs = 模型页提供商行(model, ST.providers);
    for (var i = 0; i < provs.length; i++) {
      var p = provs[i] || {};
      // T-1346：真实模型页复用同一套 渲染提供商行（含 settings-provider-row /
      //   settings-provider-del 类名与「删除中…」禁用态、行内错误），避免两套类名脱节。
      h += 渲染提供商行(p, true);
      h += 渲染提供商编辑卡(p, model);
    }
    // R108-G：发现候选弹窗叠加（同一视图状态驱动；候选为真实数组且非空才叠加，避免失败后空 overlay 挡住表单）
    if (ST.providersView && Array.isArray(ST.providersView["候选"]) && ST.providersView["候选"].length > 0)
      h += 渲染候选弹窗(ST.providersView);
    return h;
  }

  // §2.2 插件页：事实表单元
  function 事实项(label, value) {
    return "<dt>" + esc(label) + "</dt><dd>" + esc(value == null ? "" : value) + "</dd>";
  }

  // 单个成员行（会话/全局通用）：点击就地展开事实表（原生 <details>）
  function 渲染插件成员(m) {
    var enabled = m["启用"];
    var tagClass = (enabled === "disabled") ? "disabled" : (enabled === "conditional") ? "conditional" : "enabled";
    var tagText = (enabled === "disabled") ? "已停用"
                : (enabled === "conditional") ? "条件启用" : "已启用";
    var headTitle = (m["标题"] != null && m["标题"] !== "") ? m["标题"] : (m["moduleName"] || m["entryId"] || "");
    var h = '<details class="settings-plugin-member" data-entry-id="' + esc(m["entryId"] || "") + '">' +
      '<summary class="settings-plugin-member-summary">' +
        '<span class="settings-plugin-member-title">' + esc(headTitle) + "</span>" +
        '<span class="settings-plugin-member-tag settings-tag-' + tagClass + '">' + tagText + "</span>" +
      "</summary>" +
      '<div class="settings-plugin-member-body"><dl class="settings-fact">' +
        事实项("完整名称", m["moduleName"]) +
        事实项("来自", m["来自预设"]) +
        事实项("配置状态", m["配置状态"]) +
        事实项("运行状态", (m["运行状态"] != null && m["运行状态"] !== "") ? m["运行状态"] : "未运行") +
        (m["禁用条件"] != null && m["禁用条件"] !== "" ? 事实项("禁用条件", m["禁用条件"]) : "") +
        ((m["由预设提供"] === true || m["由预设提供"] === "真")
          ? 事实项("启用于", Array.isArray(m["启用于"]) ? m["启用于"].join(" · ") : "") : "") +
      "</dl></div></details>";
    return h;
  }

  function renderPluginsHtml(plugins, status) {
    if (status === "loading") return '<div class="settings-loading">正在加载设置…</div>';
    if (status === "unavailable" || plugins == null)
      return '<div class="settings-error-box">插件服务不可用，暂时无法列出插件。请检查后端连接后重试。</div>';
    var h = "";
    if (plugins["说明"]) h += '<div class="settings-note">' + esc(plugins["说明"]) + "</div>";
    var groups = Array.isArray(plugins["分组"]) ? plugins["分组"] : [];
    if (!groups.length)
      return h + '<div class="settings-note">暂无插件分组数据。</div>';
    for (var i = 0; i < groups.length; i++) {
      var g = groups[i] || {};
      var openAttr = (g["默认展开"] === true || g["默认展开"] === "真") ? " open" : "";
      h += '<div class="settings-plugin-group"' + openAttr + '>' +
        '<div class="settings-plugin-group-head">' +
          '<span class="settings-plugin-group-name">' + esc(g["分组"] || "") + "</span>" +
          (g["副标题"] ? '<span class="settings-plugin-group-sub">' + esc(g["副标题"]) + "</span>" : "") +
          '<span class="settings-plugin-count">' + esc(g["计数"] != null ? g["计数"] : 0) + " 个</span>" +
          (g["当前预设"] != null ? '<span class="settings-plugin-group-preset">当前预设：' + esc(g["当前预设"]) + "</span>" : "") +
        "</div>";
      var items = Array.isArray(g["项"]) ? g["项"] : [];
      if (!items.length) {
        h += '<div class="settings-note">暂无插件。</div>';
      } else {
        for (var j = 0; j < items.length; j++) h += 渲染插件成员(items[j]);
      }
      h += "</div>";
    }
    return h;
  }

  function foldHtml(title, body) {
    if (body == null || String(body).trim() === "" || body === false) return "";
    return '<details class="settings-fold"><summary>' + esc(title) + "</summary>" +
           '<div class="settings-fold-body">' + esc(body) + "</div></details>";
  }

  // §2.3 预设页：单卡渲染（含「查看配置」详情展开 + 设为新任务默认）
  function 渲染预设卡(card, agents) {
    var isDefault = (card["是否默认"] === true || card["是否默认"] === "真");
    var devTools = (agents["开发者工具"] === true || agents["开发者工具"] === "真");
    var h = '<div class="settings-preset-card" data-preset-id="' + esc(card["id"] || "") + '">' +
      '<div class="settings-preset-head">' +
        '<span class="settings-preset-name">' + esc(card["名称"] != null ? card["名称"] : card["id"]) + "</span>" +
        (card["是否内置"] === true || card["是否内置"] === "真" ? '<span class="settings-badge">内置</span>' : "") +
        (isDefault ? '<span class="settings-badge is-default">新任务默认</span>' : "") +
        (card["失败原因"] != null && card["失败原因"] !== "" ? '<span class="settings-badge is-broken">加载失败</span>' : "") +
      "</div>" +
      (card["描述"] ? '<div class="settings-preset-desc">' + esc(card["描述"]) + "</div>" : "");
    var help = (card["帮助"] && typeof card["帮助"] === "object") ? card["帮助"] : {};
    h += foldHtml("模式说明", help["模式说明"]);
    h += foldHtml("如何使用", help["如何使用"]);
    // 「查看配置」详情（成员 / 计数 / 禁用 / 默认）
    var cfg = card["配置"] || {};
    var rows = Array.isArray(cfg["行"]) ? cfg["行"] : [];
    h += '<details class="settings-preset-config" data-config-preset="' + esc(card["id"] || "") + '">' +
      '<summary class="settings-preset-config-summary">查看配置</summary>' +
      '<div class="settings-preset-config-body">' +
        '<div class="settings-preset-config-meta">成员数：' + esc(cfg["成员数"] != null ? cfg["成员数"] : rows.length) +
          "　" + (isDefault ? "新任务默认" : "非默认") + "</div>" +
        '<pre class="settings-preset-config-pre">' + esc(cfg["文本"] || "") + "</pre>" +
        '<dl class="settings-fact">';
    for (var k = 0; k < rows.length; k++) {
      var r = rows[k] || {};
      h += '<div class="settings-preset-config-row">' +
        "<dt>" + esc(r["entryId"] || "") + "</dt>" +
        "<dd>" + esc(r["moduleName"] || "") + "　启用：" + esc(String(r["启用"])) +
        (r["禁用条件"] ? "　禁用条件：" + esc(r["禁用条件"]) : "") + "</dd></div>";
    }
    h += "</dl></div></details>";
    // 动作
    h += '<div class="settings-preset-actions">';
    if (isDefault) {
      h += '<button type="button" class="settings-line-btn" disabled>新任务默认</button>';
    } else {
      h += '<button type="button" class="settings-sc-btn settings-preset-setdefault" data-preset-id="' +
        esc(card["id"] || "") + '"' +
        (devTools ? "" : ' disabled title="请先在通用设置中开启代码工作工具，再设置默认值"') +
        ">设为新任务默认</button>";
    }
    h += "</div></div>";
    return h;
  }

  function renderAgentsHtml(agents, status) {
    if (status === "loading") return '<div class="settings-loading">正在加载设置…</div>';
    if (status === "unavailable" || agents == null)
      return '<div class="settings-error-box">Agent 预设服务不可用，暂时无法查看。请检查后端连接后重试。</div>';
    var h = "";
    if (agents["说明"]) h += '<div class="settings-note">' + esc(agents["说明"]) + "</div>";
    var groups = Array.isArray(agents["分组"]) ? agents["分组"] : [];
    if (!groups.length) return h + '<div class="settings-note">暂无 Agent 预设分组。</div>';
    for (var i = 0; i < groups.length; i++) {
      var g = groups[i] || {};
      var cards = Array.isArray(g["预设"]) ? g["预设"] : [];
      h += '<div class="settings-preset-group">' +
        '<div class="settings-preset-group-title">' + esc(g["分组"] || "") + "</div>";
      if (!cards.length) {
        h += '<div class="settings-note">暂无自定义预设。</div>';
      } else {
        for (var j = 0; j < cards.length; j++) h += 渲染预设卡(cards[j], agents);
      }
      h += "</div>";
    }
    return h;
  }

  // =====================================================================
  // R108 任务线 G：前端消费（C / D / F 三线新数据）
  //   C 线 → GET /api/settings/onboarding    引导状态（任务书 §2.1）
  //   F 线 → GET /api/settings/plugin-panel  插件面板只读（任务书 §2.4）
  //   D 线 → GET /api/settings/providers + POST /discover 多 provider 与发现（§2.2）
  // 铁律（沿用 R107）：
  //   · 密钥永不回显：不写 DOM、不进任何 state、不落任何返回串。
  //   · 保留 / 校验类文案一律回显服务端或 D 线返回值，前端不自造。
  // =====================================================================

  // ---------- G-1：首次引导（C 线） ----------
  // 渲染引导(引导, status, 错误) -> HTML；status ∈ ok|loading|unavailable
  //   错误：保存失败 / 密钥为空时由调用方传入，逐字回显（welcomeError / keyRequired）。
  //   当前步骤为空 → 返回 ""（不显示引导时不留下任何占位 DOM 或空白块）。
  function 渲染引导(引导, status, 错误, busy) {
    if (status === "loading") return '<div class="settings-loading">正在加载设置…</div>';
    if (status === "unavailable" || 引导 == null || typeof 引导 !== "object")
      return '<div class="settings-error-box">引导服务不可用，暂时无法获取。请检查后端连接后重试。</div>';
    var 当前 = 引导["当前步骤"];
    if (当前 == null || 当前 === "") return "";
    var 步集 = Array.isArray(引导["步骤"]) ? 引导["步骤"] : [];
    for (var i = 0; i < 步集.length; i++) {
      if ((步集[i] || {})["id"] === 当前) return 渲染引导步(步集[i], 错误, busy === true);
    }
    return "";
  }

  // 渲染引导步(步, 错误, busy) -> 单步卡片（标题 / 正文 / 主次按钮；deepseek-official 含密码框）
  //   ⛔ 密钥 input 恒 value=""，任何环节都不把明文写进 DOM/state。
  function 渲染引导步(步, 错误, busy) {
    var 主文案 = 步["主按钮"] != null ? 步["主按钮"] : "";
    // busy 态：仅 deepseek-official 有「保存中…」逐字文案（§2.1）
    if (busy === true && 步["id"] === "deepseek-official") 主文案 = "保存中…";
    var h = '<div class="settings-onboarding" data-step="' + esc(步["id"] || "") + '">' +
      '<h3 class="settings-onboarding-title">' + esc(步["标题"] || "") + "</h3>";
    var 正文 = 步["正文"];
    if (Array.isArray(正文)) {
      for (var i = 0; i < 正文.length; i++)
        h += '<p class="settings-onboarding-text">' + esc(正文[i]) + "</p>";
    } else if (正文 != null && 正文 !== "") {
      var 段 = String(正文).split("\n");
      for (var j = 0; j < 段.length; j++) {
        var t = 段[j].trim();
        if (t) h += '<p class="settings-onboarding-text">' + esc(t) + "</p>";
      }
    }
    if (步["id"] === "deepseek-official") {
      h += '<label class="settings-onboarding-label" for="settings-onboarding-key">API Key</label>' +
        '<input type="password" id="settings-onboarding-key" class="settings-input settings-onboarding-key" ' +
        'placeholder="sk-..." value="" autocomplete="off"' + (busy === true ? " disabled" : "") + '>' +
        '<div class="settings-onboarding-err" hidden></div>';
    }
    if (错误 != null && 错误 !== "")
      h += '<div class="settings-onboarding-err-msg">' + esc(错误) + "</div>";
    h += '<div class="settings-onboarding-actions">' +
      '<button type="button" class="settings-confirm-go settings-onboarding-main" ' +
      'data-step="' + esc(步["id"] || "") + '"' + (busy === true ? ' disabled aria-busy="true"' : "") + ">" +
      esc(主文案) + "</button>";
    if (步["次按钮"] != null && 步["次按钮"] !== "")
      h += '<button type="button" class="settings-confirm-cancel settings-onboarding-skip" ' +
        'data-step="' + esc(步["id"] || "") + '"' + (busy === true ? " disabled" : "") + ">" +
        esc(步["次按钮"]) + "</button>";
    h += "</div></div>";
    return h;
  }

  // ---------- G-2：侧栏插件面板（F 线，只读） ----------
  // 只读原因文案(原因) -> 逐字；management-required / unaddressable
  function 只读原因文案(原因) {
    if (原因 === "management-required") return "插件管理所需，不能停用或卸载";
    if (原因 === "unaddressable") return "当前 profile 的 patch 无法唯一定位这一项";
    return "";
  }

  // 相位文案(相位) -> 逐字；pending/loading/active/failed/unloading；空（null）→ 未运行
  function 相位文案(相位) {
    if (相位 == null || 相位 === "") return "未运行";
    if (相位 === "pending") return "等待依赖";
    if (相位 === "loading") return "加载中";
    if (相位 === "active") return "运行中";
    if (相位 === "failed") return "异常";
    if (相位 === "unloading") return "卸载中";
    return "";
  }

  // 组件计数文案(行列表) -> 「共 n 个 · x 运行中 · y 已停用 · z 异常」；仅 >0 项追加，' · ' 连接（逐字）
  function 组件计数文案(行列表) {
    var 行 = Array.isArray(行列表) ? 行列表 : [];
    var 运行中 = 0, 已停用 = 0, 异常 = 0;
    for (var i = 0; i < 行.length; i++) {
      var r = 行[i] || {};
      if (r["相位"] === "active") 运行中++;
      if (r["已启用"] === false || r["已启用"] === "假") 已停用++;
      if (r["相位"] === "failed") 异常++;
    }
    var t = "共 " + 行.length + " 个";
    if (运行中 > 0) t += " · " + 运行中 + " 运行中";
    if (已停用 > 0) t += " · " + 已停用 + " 已停用";
    if (异常 > 0) t += " · " + 异常 + " 异常";
    return t;
  }

  // 渲染插件卡(卡) -> 只读卡片（标题/版本/标签/描述/只读启用开关/组件计数/组件行）
  //   ⛔ 不渲染任何写控件（无安装 / 启用 / 停用 / 卸载）；开关仅只读展示，title=只读原因逐字。
  function 渲染插件卡(卡) {
    var 标题 = (卡["标题"] != null && 卡["标题"] !== "") ? 卡["标题"] : (卡["name"] || "");
    var 只读原因 = 只读原因文案(卡["只读原因"]);
    var h = '<div class="settings-pp-card" data-pkg="' + esc(卡["name"] || "") + '">' +
      '<div class="settings-pp-card-head">' +
        '<span class="settings-pp-card-title">' + esc(标题) + "</span>";
    if (卡["版本"] != null && 卡["版本"] !== "")
      h += '<span class="settings-pp-card-version">' + esc("v" + 卡["版本"]) + "</span>";
    var 标签 = Array.isArray(卡["标签"]) ? 卡["标签"] : [];
    for (var i = 0; i < 标签.length; i++) {
      if (标签[i] === "实验性" || 标签[i] === "异常")
        h += '<span class="settings-pp-card-tag is-' + esc(标签[i]) + '">' + esc(标签[i]) + "</span>";
    }
    var on = (卡["已启用"] === true || 卡["已启用"] === "真");
    h += '<span class="settings-pp-toggle ' + (on ? "is-on" : "") + '" ' +
      'role="switch" aria-checked="' + (on ? "true" : "false") + '"' +
      (只读原因 ? ' title="' + esc(只读原因) + '"' : "") + "></span>";
    h += "</div>";
    if (卡["描述"] != null && 卡["描述"] !== "")
      h += '<p class="settings-pp-card-desc">' + esc(卡["描述"]) + "</p>";
    h += '<div class="settings-pp-card-meta">' +
      '<span class="settings-pp-card-count">' + esc(组件计数文案(卡["组件"])) + "</span>" +
      '<span class="settings-pp-card-pkg">' + esc(卡["name"] || "") + "</span>" +
      (只读原因 ? '<span class="settings-pp-card-reason" title="' + esc(只读原因) + '">' + esc(只读原因) + "</span>" : "") +
      "</div>";
    var 行集 = Array.isArray(卡["组件"]) ? 卡["组件"] : [];
    h += '<div class="settings-pp-card-parts">';
    if (行集.length) {
      h += '<div class="settings-pp-card-parts-title">包含的组件</div>';
      for (var j = 0; j < 行集.length; j++) {
        var r = 行集[j] || {};
        var rOn = (r["已启用"] === true || r["已启用"] === "真");
        var rReason = 只读原因文案(r["只读原因"]);
        h += '<div class="settings-pp-row" data-row-id="' + esc(r["rowId"] || "") + '">' +
          '<span class="settings-pp-row-name">' + esc(r["moduleName"] || r["rowId"] || "") + "</span>" +
          '<span class="settings-pp-row-state">' + esc(rOn ? "已启用" : "已关闭") + "</span>" +
          '<span class="settings-pp-row-phase">' + esc(相位文案(r["相位"])) + "</span>" +
          (rReason ? '<span class="settings-pp-row-reason" title="' + esc(rReason) + '">' + esc(rReason) + "</span>" : "") +
          "</div>";
      }
    } else {
      var 工具表 = Array.isArray(卡["工具表"]) ? 卡["工具表"] : [];
      if (工具表.length) {
        h += '<div class="settings-pp-card-parts-title">工具清单（' + 工具表.length + "）</div>";
        for (var k = 0; k < 工具表.length; k++) {
          h += '<div class="settings-pp-row"><span class="settings-pp-row-name">' + esc(工具表[k]) + '</span></div>';
        }
      } else {
        h += '<div class="settings-note">这个插件包不包含任何组件。</div>';
      }
    }
    h += "</div>";
    // R111：光明插件只支持启停（内置分发，不可卸载/在线安装）
    h += '<div class="settings-pp-card-actions">' +
      '<button type="button" class="settings-pp-btn" data-pp-act="toggle" data-pkg="' + esc(卡["name"] || "") + '" data-on="' + (on ? "1" : "0") + '">' + (on ? "停用" : "启用") + "</button>" +
      "</div>";
    return h + "</div></div>";
  }
  function 渲染插件组(组) {
    var 卡集 = Array.isArray(组["卡片"]) ? 组["卡片"] : [];
    if (!卡集.length) return "";
    var h = '<section class="settings-pp-group" data-group="' + esc(组["分组"] || "") + '">' +
      '<div class="settings-pp-group-head">' +
        '<span class="settings-pp-group-name">' + esc(组["分组"] || "") + "</span>" +
        '<span class="settings-pp-group-count">' + esc(组["计数"] != null ? 组["计数"] : 卡集.length) + " 个</span>" +
      "</div>";
    for (var i = 0; i < 卡集.length; i++) h += 渲染插件卡(卡集[i]);
    return h + "</section>";
  }

  // 渲染插件面板(面板, status, 选项) -> HTML；⛔ 不渲染任何写控件
  //   本仓 可用 恒 假 → 只出不可用态（逐字「本部署没有可管理的 profile…」）。
  //   选项.headless：不渲染页头（用于已自带标题的页面级浮层）。
  function 渲染插件面板(面板, status, 选项) {
    if (status === "loading") return '<div class="settings-loading">正在加载插件…</div>';
    if (status === "unavailable" || 面板 == null || typeof 面板 !== "object")
      return '<div class="settings-error-box">插件面板服务不可用，暂时无法获取。请检查后端连接后重试。</div>';
    var 选项2 = (选项 && typeof 选项 === "object") ? 选项 : {};
    var h = "";
    if (选项2["headless"] !== true) {
      h += '<div class="settings-pp-head">' +
        '<h3 class="settings-pp-title">插件</h3>' +
        '<p class="settings-pp-intro">光明插件启停</p>' +
        '<p class="settings-pp-info">下列为 lightplugin 内置光明插件（以工具形式挂到 agent）。点「停用」即从 agent 工具表摘除，「启用」即恢复。</p></div>';
    }
    if (面板["刷新中"] === true || 面板["刷新中"] === "真")
      h += '<div class="settings-note">正在刷新…</div>';
    if (面板["错误"] != null && 面板["错误"] !== "")
      h += '<div class="settings-pp-error">' + esc(面板["错误"]) + "</div>";
    var 可用 = (面板["可用"] === true || 面板["可用"] === "真");
    if (!可用) {
      var 文 = (面板["不可用文案"] != null && 面板["不可用文案"] !== "")
        ? 面板["不可用文案"] : "本部署没有可管理的 profile，无法安装或启停插件。";
      return h + '<div class="settings-note settings-pp-unavailable">' + esc(文) + "</div>";
    }
    var 组集 = Array.isArray(面板["分组"]) ? 面板["分组"] : [];
    // R112：添加插件输入框（接受 GitHub URL 或 owner/repo）
    h += '<div class="settings-pp-install">' +
      '<input type="text" class="settings-pp-input" data-pp-install-input placeholder="GitHub 地址或 owner/repo，回车添加插件" />' +
      '<button type="button" class="settings-pp-btn" data-pp-act="install">添加</button>' +
      "</div>";
    if (!组集.length) return h + '<div class="settings-note">暂无光明插件。</div>';
    for (var i = 0; i < 组集.length; i++) h += 渲染插件组(组集[i]);
    return h;
  }

  // ---------- G-3：多 provider + 模型发现（D 线） ----------
  // route 校验正则（逐字取 §2.2）：^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$
  //   上游理由：deriveKeyRef 会大写并把非字母数字段换成 _，凭据引用必须是 POSIX shell
  //   标识符 ⇒ 首字符不能是数字。上游只在客户端做此校验（宿主侧无同名正则），
  //   本仓在纯渲染面实现，注释声明这一偏离。
  var ROUTE_RE = /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/;

  // T-1162：设置-模型页内置「本地模拟模型」预设（只预填表单，不自动保存）。
  //   对应 scripts/模拟大模型.py；全程仅本机回环、不调用真实模型、不消耗真实 token。
  var 模拟模型提示 = "先运行 python scripts/模拟大模型.py；全程仅本机回环、不调用真实模型、不消耗真实 token。";
  var 模拟模型预设 = {
    route: "mock-local",
    显示名: "本地模拟模型（不消耗 token）",
    api: "openai-completions",
    baseURL: "http://127.0.0.1:18099",
    模型列表: "mock-chat,mock-long,mock-tool,mock-slow,mock-error",
    apiKey: "mock-key"
  };
  function 取模拟模型预设() {
    return {
      route: 模拟模型预设.route,
      显示名: 模拟模型预设.显示名,
      api: 模拟模型预设.api,
      baseURL: 模拟模型预设.baseURL,
      模型列表: 模拟模型预设.模型列表,
      apiKey: 模拟模型预设.apiKey
    };
  }

  // 解析「模型列表」输入框：逗号（中英文）或换行分隔，去空白并去重保序。
  function 解析模型列表(文本) {
    var 片段 = String(文本 == null ? "" : 文本).split(/[,\n，]+/);
    var out = [];
    for (var i = 0; i < 片段.length; i++) {
      var s = String(片段[i] || "").trim();
      if (s && out.indexOf(s) < 0) out.push(s);
    }
    return out;
  }

  // 校验路由(route, 已有行集) -> {合法, 消息}；错误文案逐字取 §2.2，前端不重算规则
  function 校验路由(route, 已有行集) {
    var s = String(route == null ? "" : route);
    if (s === "") return { 合法: true, 消息: "" };
    if (!ROUTE_RE.test(s))
      return { 合法: false, 消息: "需以小写字母开头，之后可用小写字母、数字和短横线。" };
    var 行集 = Array.isArray(已有行集) ? 已有行集 : [];
    for (var i = 0; i < 行集.length; i++) {
      if (String((行集[i] || {})["provider"] || "") === s)
        return { 合法: false, 消息: "已有提供商使用了这个 ID。" };
    }
    return { 合法: true, 消息: "" };
  }

  // 渲染提供商行(p) -> 显示名 + route + 凭据圆点 + 可删除才出删除 + 已声明才出「自定义」标签
  // T-1346：带编辑=true 时同时输出「编辑」按钮（真实模型页复用本函数，与实际点击分派同一套类名）。
  function 渲染提供商行(p, 带编辑) {
    var 凭据 = p["凭据"] || {};
    var configured = (凭据["configured"] === true || 凭据["configured"] === "真");
    var dotClass = configured ? "is-ok" : "is-missing";
    var dotAria = configured ? "API 密钥已配置" : "API 密钥缺失";
    var 可删 = (p["可删除"] === true || p["可删除"] === "真");
    var 自定义 = (p["已声明"] === true || p["已声明"] === "真");
    var 路由 = String(p["provider"] || "");
    var 删除中 = !!(ST.providersView && ST.providersView["删除中"] === 路由);
    var 删除错误 = (ST.providersView && ST.providersView["删除错误"])
      ? ST.providersView["删除错误"][路由] : "";
    var h = '<div class="settings-model-provider settings-provider-row" data-provider="' + esc(路由) + '">' +
      '<span class="settings-cred-dot ' + dotClass + '" aria-label="' + esc(dotAria) + '"></span>' +
      '<span class="settings-model-provider-name">' + esc(p["显示名"] != null ? p["显示名"] : p["provider"]) + "</span>" +
      '<span class="settings-model-provider-id">' + esc(p["provider"] || "") + "</span>" +
      (自定义 ? '<span class="settings-badge settings-badge-custom">自定义</span>' : "") +
      '<span class="settings-model-provider-actions">';
    if (带编辑) h += '<button type="button" class="settings-line-btn settings-model-edit-btn">编辑</button>';
    if (可删) h += '<button type="button" class="settings-sc-btn settings-provider-del settings-model-del-btn"' +
      (删除中 ? ' disabled aria-disabled="true"' : "") + ">" +
      (删除中 ? "删除中…" : "删除") + "</button>";
    h += "</span></div>";
    var 行错误 = (删除错误 ? 删除错误 : (p["错误"] != null ? p["错误"] : ""));
    if (行错误 !== "")
      h += '<div class="settings-provider-error">' + esc(行错误) + "</div>";
    return h;
  }

  // 协议选项列表(视图) -> 协议白名单选项（逐字取自 §2.2/D 线返回值；视图无则回默认三项）
  function 协议选项列表(视图) {
    var 表 = (视图 && Array.isArray(视图["协议选项"])) ? 视图["协议选项"] : [];
    if (!表.length) {
      表 = [
        { 值: "anthropic-messages", 标签: "Anthropic Messages" },
        { 值: "openai-completions", 标签: "OpenAI Chat Completions" },
        { 值: "openai-responses", 标签: "OpenAI Responses" }
      ];
    }
    return 表;
  }

  // 渲染添加表单(已有行集, 视图) -> 「添加模型提供商」折叠区 + route 校验 + 获取可用模型按钮
  //   · route 校验三态由 校验路由() 产出，错误文案逐字回显（容器恒渲染，运行时输入即时显示）。
  //   · 获取按钮：busy=「正在询问提供商…」；缺地址时 title=「请先填写 API 地址，再获取。」（逐字）。
  function 渲染添加表单(已有行集, 视图) {
    var 校验 = (视图 && 视图["校验"]) || {};
    var route = 校验["route"] != null ? 校验["route"] : "";
    var 消息 = 校验["消息"] || "";
    var h = '<details class="settings-provider-add" open>' +
      '<summary class="settings-provider-add-summary">添加模型提供商</summary>' +
      '<div class="settings-provider-add-body">';
    // T-1162：本地模拟模型预设入口（点击只预填表单，不自动保存）
    h += '<div class="settings-provider-preset">' +
      '<button type="button" class="settings-sc-btn settings-provider-mock">' +
        '使用本地模拟模型（不消耗 token）</button>' +
      '<div class="settings-provider-mock-hint">' + esc(模拟模型提示) + "</div>" +
      "</div>";
    h += 字段("Provider ID",
      '<input type="text" class="settings-input settings-provider-route" data-field="route" ' +
      'value="' + esc(route) + '"' + (消息 ? ' aria-invalid="true"' : "") + '>' +
      // 错误容器恒渲染；运行时输入经 onProviderRouteInput 就地回显（§2.2 逐字）
      '<div class="settings-provider-route-err"' + (消息 ? "" : " hidden") + ">" +
        esc(消息) + "</div>");
    h += 字段("API 地址",
      '<input type="text" class="settings-input settings-provider-baseurl" data-field="base_url" ' +
      'value="' + esc((视图 && 视图["baseURL"]) || "") + '">');
    // ⛔ API 密钥：password + value 恒空，永不回显；发现请求仅本次使用，不落任何 state。
    h += 字段("API 密钥",
      '<input type="password" class="settings-input settings-provider-key" data-field="api_key" ' +
      'value="" autocomplete="off">');
    h += 字段("显示名称",
      '<input type="text" class="settings-input" data-field="display_name" ' +
      'value="' + esc((视图 && 视图["显示名"]) || "") + '">');
    // T-0645：「设为当前」必须是用户显式勾选，默认不勾；填了密钥绝不隐式切换。
    var 勾当前 = (视图 && (视图["设当前"] === true || 视图["设当前"] === "真"));
    h += 字段("设为当前",
      '<label class="settings-provider-current-label">' +
      '<input type="checkbox" class="settings-provider-current" data-field="set_current"' +
      (勾当前 ? " checked" : "") + "> 同时设为当前模型</label>");
    var 选项 = 协议选项列表(视图);
    var sel = '<select class="settings-select" data-field="api"><option value="">未选择</option>';
    for (var i = 0; i < 选项.length; i++) {
      var o = 选项[i] || {};
      sel += '<option value="' + esc(o["值"]) + '"' +
        ((视图 && 视图["api"] === o["值"]) ? " selected" : "") + '>' +
        esc(o["标签"] != null ? o["标签"] : o["值"]) + "</option>";
    }
    sel += "</select>";
    h += 字段("API 协议", sel);
    // T-1162：模型列表（逗号分隔）可手工填写，也可由「发现」勾选后回填提交；
    //   原先手工流程不带此字段（留空）时仍走发现勾选的 选中 列表，行为不变。
    h += 字段("模型列表",
      '<input type="text" class="settings-input settings-provider-models" data-field="models" ' +
      'placeholder="mock-chat,mock-long,mock-tool,mock-slow,mock-error" ' +
      'value="' + esc((视图 && 视图["模型列表"]) || "") + '">');
    var 缺地址 = (视图 && (视图["地址空"] === true || 视图["地址空"] === "真"));
    var busy = (视图 && (视图["发现中"] === true || 视图["发现中"] === "真"));
    // T-0638：「添加」提交中显示「保存中…」并 disabled；失败文案逐字回显（与 route-err 同形）
    var 提交中 = (视图 && (视图["提交中"] === true || 视图["提交中"] === "真"));
    var 提交错误 = (视图 && 视图["提交错误"]) || "";
    var 切换提示 = (视图 && 视图["切换提示"]) || "";
    h += '<div class="settings-provider-add-actions">' +
      '<button type="button" class="settings-sc-btn settings-provider-fetch" ' +
      (缺地址 ? 'title="请先填写 API 地址，再获取。"' : "") +
      (busy ? ' disabled aria-busy="true"' : "") + ">" +
      esc(busy ? "正在询问提供商…" : "获取可用模型") + "</button>" +
      '<button type="button" class="settings-confirm-go settings-provider-submit"' +
      (提交中 ? ' disabled aria-busy="true"' : "") + ">" +
      esc(提交中 ? "保存中…" : "添加") + "</button>" +
      "</div>" +
      '<div class="settings-provider-submit-err"' + (提交错误 ? "" : " hidden") + ">" +
      esc(提交错误) + "</div>" +
      '<div class="settings-provider-current-note"' + (切换提示 ? "" : " hidden") + ">" +
      esc(切换提示) + "</div>" +
      "</div></details>";
    return h;
  }

  // 渲染候选弹窗(视图) -> 发现结果弹窗（标题/说明/搜索/全选/取消全选/添加所选/空结果逐字）
  // 过滤候选 在本文件稍后定义（函数声明提升，可在渲染时直接调用）。
  function 渲染候选弹窗(视图) {
    // 视图["候选"] 是完整发现结果；渲染时按当前搜索词逐字过滤，选中态按 id 保留。
    var 候选 = 过滤候选(视图);
    var h = '<div class="settings-fetch-overlay"><div class="settings-fetch-dialog" role="dialog" ' +
      'aria-label="选择要添加的模型">' +
      '<div class="settings-fetch-head">' +
        '<h3 class="settings-fetch-title">选择要添加的模型</h3>' +
        '<p class="settings-fetch-desc">以下是模型提供商的可用模型，勾选要添加的模型。</p>' +
        '<input type="search" class="settings-input settings-fetch-search" data-field="search" ' +
        'placeholder="搜索模型" value="' + esc((视图["搜索"]) || "") + '">' +
        '<div class="settings-fetch-tools">' +
          '<button type="button" class="settings-line-btn settings-fetch-all">全选</button>' +
          '<button type="button" class="settings-line-btn settings-fetch-none">取消全选</button>' +
        "</div></div>";
    if (!候选.length) {
      h += '<div class="settings-note">' +
        (视图["搜索"] ? "没有匹配的模型。" : "该提供商没有列出任何模型，请手动添加。") + "</div>";
    } else {
      h += '<div class="settings-fetch-list">';
      var 选中 = Array.isArray(视图["选中"]) ? 视图["选中"] : [];
      for (var i = 0; i < 候选.length; i++) {
        var c = 候选[i] || {};
        var on = 选中.indexOf(c["id"]) >= 0;
        h += '<label class="settings-fetch-item">' +
          '<input type="checkbox" data-fetch-id="' + esc(c["id"] || "") + '"' + (on ? " checked" : "") + '>' +
          '<span class="settings-fetch-item-name">' + esc(c["name"] != null ? c["name"] : c["id"]) + "</span>" +
          '<span class="settings-fetch-item-id">' + esc(c["id"] || "") + "</span>" +
          (c["contextWindow"] != null
            ? '<span class="settings-fetch-item-ctx">上下文窗口：' + esc(c["contextWindow"]) + "</span>" : "") +
          (c["maxTokens"] != null
            ? '<span class="settings-fetch-item-ctx">最大输出：' + esc(c["maxTokens"]) + "</span>" : "") +
        "</label>";
      }
      h += "</div>";
    }
    if (视图["采纳错误"]) {
      h += '<div class="settings-provider-error">' + esc(视图["采纳错误"]) + "</div>";
    }
    h += '<div class="settings-fetch-actions">' +
      '<button type="button" class="settings-confirm-go settings-fetch-adopt">添加所选</button>' +
      '<button type="button" class="settings-confirm-cancel settings-fetch-close">取消</button>' +
    "</div></div></div>";
    return h;
  }

  // 渲染提供商页(目录, 视图) -> provider 行列表 + 添加表单 + 可选候选弹窗
  //   目录 = GET /api/settings/providers 响应（§2.2 提供商行形状）
  //   视图 = {校验, baseURL, 显示名, api, 协议选项, 地址空, 发现中, 候选, 搜索, 选中}
  function 渲染提供商页(目录, 视图) {
    if (视图 == null) 视图 = {};
    var 行集 = (目录 && Array.isArray(目录["提供商行"])) ? 目录["提供商行"] : [];
    var h = 渲染添加表单(行集, 视图);
    h += '<div class="settings-provider-list">';
    if (!行集.length) {
      h += '<div class="settings-note">目录中的提供商都已添加。</div>';
    } else {
      for (var i = 0; i < 行集.length; i++) h += 渲染提供商行(行集[i]);
    }
    h += "</div>";
    if (视图["候选"]) h += 渲染候选弹窗(视图);
    return h;
  }

  function tabDescHtml(data, tabId) {
    var m = data && data["页签说明"];
    if (m && typeof m === "object" && m[tabId]) {
      return '<div class="settings-tab-desc">' + esc(m[tabId]) + "</div>";
    }
    return "";
  }

  // 三页的「加载中 / 不可用」状态：loading 由 ST.loading 决定；
  // 数据缺失且曾发生加载错误（端点 404/503/网络）→ 不可用态（不静默、不白屏）。
  function 页状态(tab) {
    if (ST.loading) return "loading";
    var key = (tab === "models") ? "模型"
            : (tab === "builtin-plugins") ? "内置插件"
            : (tab === "agent-presets") ? "Agent预设" : null;
    var dat = key ? (ST.data || {})[key] : null;
    if (dat == null && ST.loadError) return "unavailable";
    return "ok";
  }

  // R108-G：C / F 线独立端点的加载/不可用态（与四页签分开判定）
  function gStatus(v) {
    if (ST.loading) return "loading";
    if (v == null && ST.loadError) return "unavailable";
    return "ok";
  }

  // R108-G：引导浮层（数据驱动；当前步骤为空 → 隐藏且内容清空，不留占位 DOM）
  function renderOnboarding() {
    if (!el.obLayer) return;
    var html = 渲染引导(ST.onboarding, ST.onboarding ? "ok" : "unavailable", ST.obErr, ST.obBusy === true);
    if (!html) { el.obLayer.hidden = true; el.obLayer.innerHTML = ""; return; }
    el.obLayer.innerHTML = html;
    el.obLayer.hidden = false;
    // 聚焦密码框（deepseek-official 步）
    var key = el.obLayer.querySelector(".settings-onboarding-key");
    if (key) { try { key.focus(); } catch (e) { /* 无 DOM 环境忽略 */ } }
  }

  // ---------- R108-G：侧栏插件面板浮层（F 线只读；无任何写控件） ----------
  function buildPluginPanel() {
    if (el.ppLayer || !HAS_DOM) return;
    if (!document.body || !document.body.appendChild) return; // 本地 mock 沙箱无完整 DOM
    var wrap = document.createElement("div");
    if (!wrap || !wrap.querySelector) return;
    wrap.className = "settings-pp-page";
    wrap.hidden = true; // 创建即隐藏，显式 openPluginPanel 才显示
    wrap.innerHTML = '<div class="settings-pp-page-inner" role="dialog" aria-label="插件">' +
      '<div class="settings-pp-page-head">' +
        '<h3 class="settings-pp-title">插件</h3>' +
        '<button type="button" class="settings-x settings-pp-close" aria-label="关闭" title="关闭">' +
          ICONS.x + "</button>" +
      "</div>" +
      '<div class="settings-pp-page-body"></div></div>';
    document.body.appendChild(wrap);
    el.ppLayer = wrap;
    el.ppBody = wrap.querySelector(".settings-pp-page-body");
    wrap.addEventListener("click", function (e) {
      var t = e.target;
      if (!t || !t.closest) return;
      if (t.closest(".settings-pp-close") || t === wrap) { closePluginPanel(); return; }
      // R110：插件安装/启停/卸载分发
      var actBtn = t.closest("[data-pp-act]");
      if (actBtn) {
        var act = actBtn.getAttribute("data-pp-act");
        if (act === "install") { doPpInstall(actBtn); return; }
        if (act === "toggle") { doPpToggle(actBtn); return; }
        if (act === "uninstall") { doPpUninstall(actBtn); return; }
      }
    });
  }

  // R110：安装/启停/卸载插件（POST 后端，完成后重拉面板）
  function ppBusy(on) {
    if (!el.ppBody) return;
    var btns = el.ppBody.querySelectorAll("[data-pp-act]");
    for (var i = 0; i < btns.length; i++) btns[i].disabled = !!on;
  }
  function ppReload() {
    ST.pluginPanel = null;
    if (typeof fetch !== "function") { renderPluginPanel(); return; }
    api("GET", "/api/settings/plugin-panel")
      .then(function (d) { if (d && typeof d === "object" && !Array.isArray(d)) ST.pluginPanel = d; })
      .then(null, function () { ST.pluginPanel = null; })
      .then(renderPluginPanel);
  }
  function doPpInstall(btn) {
    var input = el.ppBody && el.ppBody.querySelector("[data-pp-install-input]");
    var spec = input ? input.value.trim() : "";
    if (!spec) return;
    ppBusy(true);
    btn.textContent = "安装中…";
    api("POST", "/api/settings/plugin-panel/install", { spec: spec })
      .then(ppReload, function (err) { alert("安装失败：" + (err && err.message ? err.message : err)); ppReload(); })
      .then(function () { ppBusy(false); });
  }
  function doPpToggle(btn) {
    var pkg = btn.getAttribute("data-pkg") || "";
    var nowOn = btn.getAttribute("data-on") === "1";
    ppBusy(true);
    api("POST", "/api/settings/plugin-panel/set-enabled", { id: pkg, enabled: !nowOn })
      .then(ppReload, function (err) { alert("操作失败：" + (err && err.message ? err.message : err)); ppReload(); })
      .then(function () { ppBusy(false); });
  }
  function doPpUninstall(btn) {
    var pkg = btn.getAttribute("data-pkg") || "";
    if (!pkg) return;
    if (!confirm("确认卸载插件 " + pkg + "？")) return;
    ppBusy(true);
    btn.textContent = "卸载中…";
    api("POST", "/api/settings/plugin-panel/uninstall", { name: pkg })
      .then(ppReload, function (err) { alert("卸载失败：" + (err && err.message ? err.message : err)); ppReload(); })
      .then(function () { ppBusy(false); });
  }

  function renderPluginPanel() {
    if (!HAS_DOM) return;
    buildPluginPanel();
    if (!el.ppBody) return;
    // 加载态 / 不可用态由 渲染插件面板 内部分支（status 由数据决定）；
    // 页面浮层自带标题 → headless 渲染，避免标题重复。
    var status = ST.pluginPanel ? "ok" : (ST.loading ? "loading" : "unavailable");
    el.ppBody.innerHTML = 渲染插件面板(ST.pluginPanel, status, { headless: true });
  }

  function openPluginPanel() {
    buildPluginPanel();
    if (!el.ppLayer) return;
    el.ppLayer.hidden = false;
    if (!ST.pluginPanel) {
      if (typeof fetch === "function") {
        api("GET", "/api/settings/plugin-panel")
          .then(function (d) {
            if (d && typeof d === "object" && !Array.isArray(d)) ST.pluginPanel = d;
            renderPluginPanel();
          })
          .then(null, function () { renderPluginPanel(); });
      } else {
        renderPluginPanel();
      }
      return;
    }
    renderPluginPanel();
  }

  function closePluginPanel() {
    if (!el.ppLayer) return;
    el.ppLayer.hidden = true;
  }

  // ---------- R108-G：引导保存（deepseek-official 步走凭据端点；welcome 步走引导确认端点） ----------
  //   root：密钥输入框所在容器（设置内浮层 el.obLayer 或页面级浮层 el.obPage）
  function onOnboardingSave(btn, root) {
    var 步 = btn && btn.getAttribute ? btn.getAttribute("data-step") : "";
    if (!步) return;
    if (ST.obBusy) return;
    ST.obErr = "";
    if (步 === "welcome-notice") {
      // POST /api/settings/onboarding {"步骤":"welcome-notice"} → C 线落盘扁平键
      ST.obBusy = true;
      renderOnboarding();     // busy 态立即重渲染（次按钮禁用等）
      renderPageOnboarding();
      api("POST", "/api/settings/onboarding", { 步骤: 步 })
        .then(function () {
          ST.obBusy = false;
          return load(); // 重读 → 当前步骤推进到 deepseek-official 或清空
        })
        .then(null, function () {
          ST.obBusy = false;
          ST.obErr = "暂时无法保存确认状态，请重试。";
          renderOnboarding();
          renderPageOnboarding();
        });
      return;
    }
    if (步 === "deepseek-official") {
      var host = root || el.obLayer;
      var keyEl = host ? host.querySelector(".settings-onboarding-key") : null;
      var key = keyEl ? String(keyEl.value || "") : "";
      if (!key) {
        ST.obErr = "请输入 API 密钥后继续。";
        renderOnboarding();
        renderPageOnboarding();
        return;
      }
      // 密钥仅本次请求使用：POST /api/settings/credential {"密钥":key}；⛔ 不回显、不落 state
      ST.obBusy = true;
      renderOnboarding();     // busy 态立即重渲染：主按钮「保存中…」+ 密钥框/按钮 disabled（§2.1）
      renderPageOnboarding();
      api("POST", "/api/settings/credential", { 密钥: key })
        .then(function () {
          ST.obBusy = false;
          return load();
        })
        .then(null, function () {
          ST.obBusy = false;
          ST.obErr = "暂时无法保存确认状态，请重试。";
          renderOnboarding();
          renderPageOnboarding();
        });
      return;
    }
  }

  // R108-G：引导「稍后配置」（跳过 deepseek-official；welcome 步无次按钮）
  function onOnboardingSkip(btn) {
    var 步 = btn && btn.getAttribute ? btn.getAttribute("data-step") : "";
    if (步 !== "deepseek-official") return;
    api("POST", "/api/settings/onboarding", { 步骤: 步 })
      .then(function () { return load(); })
      .then(null, function () {
        ST.obErr = "暂时无法保存确认状态，请重试。";
        renderOnboarding();
      });
  }

  // R108-G：provider 表单 route 实时校验（错误文案逐字回显，前端不自造规则）
  function onProviderRouteInput(e) {
    var t = e.target;
    if (!t || !t.classList || !t.classList.contains("settings-provider-route")) return;
    var route = String(t.value || "");
    var 行集 = (ST.providers && Array.isArray(ST.providers["提供商行"])) ? ST.providers["提供商行"] : [];
    var r = 校验路由(route, 行集);
    // T-0875：回写视图，保证「获取可用模型」等重渲染后 Provider ID 不被清空
    ST.providersView["校验"] = { route: route, 消息: r["消息"] };
    ST.providersView["提交错误"] = ""; // 用户重新输入即清掉上次提交失败文案
    var err = t.parentNode ? t.parentNode.querySelector(".settings-provider-route-err") : null;
    if (r["消息"]) {
      if (err) { err.textContent = r["消息"]; err.hidden = false; }
      t.setAttribute("aria-invalid", "true");
    } else {
      if (err) { err.textContent = ""; err.hidden = true; }
      t.removeAttribute("aria-invalid");
    }
  }

  // T-0875：读添加表单当前值（只从 DOM 读一次，提交用快照，避免重渲染丢值）。
  function 读提供商表单(det) {
    var get = function (sel) {
      var n = det && det.querySelector ? det.querySelector(sel) : null;
      return n ? String(n.value == null ? "" : n.value) : "";
    };
    var 勾选框 = det && det.querySelector ? det.querySelector('[data-field="set_current"]') : null;
    return {
      route: get('[data-field="route"]').trim(),
      base: get('[data-field="base_url"]').trim(),
      key: get('[data-field="api_key"]'),
      display: get('[data-field="display_name"]').trim(),
      api: get('[data-field="api"]'),
      模型列表: get('[data-field="models"]').trim(),
      设当前: !!(勾选框 && 勾选框.checked)
    };
  }

  // T-0875：非敏感字段回写视图，保证「获取可用模型」等重渲染后 Provider ID / 名称不丢。
  //   密钥不在此列（见 暂存密钥）。
  function 保存提供商表单视图(表单) {
    var 行集 = (ST.providers && Array.isArray(ST.providers["提供商行"]))
      ? ST.providers["提供商行"] : [];
    var r = 校验路由(表单.route, 行集);
    ST.providersView["校验"] = { route: 表单.route, 消息: r["消息"] };
    ST.providersView["baseURL"] = 表单.base;
    ST.providersView["显示名"] = 表单.display;
    ST.providersView["api"] = 表单.api;
    ST.providersView["模型列表"] = 表单.模型列表 || "";
    ST.providersView["设当前"] = 表单.设当前;
  }

  // T-0875：表单快照 + 已选模型 → POST 载荷（纯函数，供 node 判据直接驱动）。
  function 组装提供商载荷(表单, 模型表) {
    var 模型集 = [];
    if (Array.isArray(模型表)) {
      for (var i = 0; i < 模型表.length; i++) 模型集.push(String(模型表[i]));
    }
    var 载荷 = {
      provider: String((表单 && 表单.route) || ""),
      baseURL: String((表单 && 表单.base) || ""),
      api: String((表单 && 表单.api) || ""),
      apiKey: String((表单 && 表单.key) || ""),
      显示名: String((表单 && 表单.display) || ""),
      models: 模型集
    };
    载荷["设为当前"] = !!(表单 && (表单.设当前 === true || 表单.设当前 === "真"));
    return 载荷;
  }

  // R108-G：获取可用模型（D 线 POST /discover；仅本次使用密钥）
  // T-0875：先回写表单快照 + 密钥进瞬态槽，再重渲染；否则 route/display 丢、密钥也丢。
  function onProviderFetch(btn) {
    var det = btn && btn.closest ? btn.closest(".settings-provider-add") : null;
    if (!det || ST.providersView["发现中"]) return;
    var 表单 = 读提供商表单(det);
    保存提供商表单视图(表单);
    if (!表单.base) {
      ST.providersView["地址空"] = true;
      renderContent();
      return;
    }
    暂存密钥 = 表单.key;
    ST.providersView["地址空"] = false;
    ST.providersView["发现中"] = true;
    ST.providersView["fetchErr"] = ""; // 新一次发现前清空上次失败文案（否则旧错误残留）
    ST.providersView["采纳错误"] = "";
    renderContent();
    // 密钥不落 providersView（⛔ 不回显）；端点自身也不返回明文
    api("POST", "/api/settings/providers/discover", { baseURL: 表单.base, api: 表单.api, apiKey: 表单.key })
      .then(function (res) {
        ST.providersView["发现中"] = false;
        ST.providersView["候选"] = (res && Array.isArray(res["候选"])) ? res["候选"] : [];
        ST.providersView["选中"] = [];
        ST.providersView["搜索"] = "";
        ST.providersView["采纳错误"] = "";
        renderContent();
      })
      .then(null, function (e) {
        ST.providersView["发现中"] = false;
        ST.providersView["候选"] = [];
        ST.providersView["选中"] = [];
        // 端点 400 逐字回显（缺地址 / 其它）
        ST.providersView["fetchErr"] = (e && e.message) ? e.message : "获取失败";
        renderContent();
      });
  }

  // T-0638：添加模型提供商 —— 前端原本只有死按钮，这里补真正的保存链路。
  // T-0645：「设为当前」改成显式勾选（默认不勾），填了密钥不再隐式切走当前模型；
  //   勾选且当前已有配置时先 confirm A→B；取消则中止且不清表单。
  // T-0875：submit 与「添加所选」共用 提交提供商()，模型表由调用方显式传入。
  function 提交提供商(表单, 模型表) {
    if (ST.providersView["提交中"]) return;
    var route = 表单.route;
    var base = 表单.base;
    var key = 表单.key || 暂存密钥; // 重渲染后输入框为空时用本窗口的瞬态密钥
    var display = 表单.display;
    var api0 = 表单.api;
    var 设当前 = 表单.设当前;
    var 行集 = (ST.providers && Array.isArray(ST.providers["提供商行"]))
      ? ST.providers["提供商行"] : [];
    if (!route) {
      ST.providersView["提交错误"] = "请输入有效的包名或地址";
      renderContent();
      return;
    }
    var r = 校验路由(route, 行集);
    if (r["消息"]) {
      ST.providersView["提交错误"] = r["消息"];
      renderContent();
      return;
    }
    if (!base) {
      ST.providersView["提交错误"] = "请先填写 API 地址，再添加。";
      renderContent();
      return;
    }
    ST.providersView["提交错误"] = "";
    ST.providersView["切换提示"] = "";
    ST.providersView["设当前"] = 设当前;
    ST.providersView["提交中"] = true;
    renderContent();
    var 模型集 = Array.isArray(模型表) ? 模型表.slice() : [];
    // T-1346：与后端口径一致 —— 模型列表为空时后端回退到默认模型 deepseek-flash（不是 route）
    var 目标模型 = 模型集[0] || "deepseek-flash";
    var 载荷 = 组装提供商载荷({
      route: route, base: base, key: key, display: display, api: api0, 设当前: 设当前
    }, 模型集);
    var 发起提交 = function () {
      api("POST", "/api/settings/providers", 载荷)
        .then(function (res) {
          var 实际模型 = (res && (res["当前模型"] || res["model"])) ? (res["当前模型"] || res["model"]) : 目标模型;
          ST.providersView["提交中"] = false;
          ST.providersView["提交错误"] = "";
          ST.providersView["baseURL"] = "";
          ST.providersView["显示名"] = "";
          ST.providersView["api"] = "";
          ST.providersView["模型列表"] = "";
          ST.providersView["校验"] = { route: "", 消息: "" };
          ST.providersView["候选"] = null;
          ST.providersView["选中"] = [];
          ST.providersView["搜索"] = "";
          ST.providersView["地址空"] = false;
          ST.providersView["设当前"] = false;
          ST.providersView["采纳错误"] = "";
          暂存密钥 = ""; // 提交成功即清，绝不长期驻留
          if (res && (res["已设为当前"] === true || res["已设为当前"] === "真")) {
            ST.providersView["切换提示"] = "当前模型已切换为 " + 实际模型;
          }
          return api("GET", "/api/settings/providers");
        })
        .then(function (d) {
          ST.providers = d;
          return load();
        })
        .then(function () { renderContent(); })
        .then(null, function (e) {
          ST.providersView["提交中"] = false;
          ST.providersView["提交错误"] = (e && e.message) ? e.message : "保存失败";
          renderContent();
        });
    };
    if (!设当前) { 发起提交(); return; }
    // 勾选：先看当前配置，确认「A→B」；取消则中止提交（表单不清空）。
    api("GET", "/api/config").then(function (cfg) {
      var 当前 = (cfg && typeof cfg === "object")
        ? String(cfg["model"] || cfg["endpoint"] || "") : "";
      if (!当前) { 发起提交(); return; }
      if (window.confirm("将把当前模型从 " + 当前 + " 换成 " + 目标模型 + "，确定切换？")) {
        发起提交();
      } else {
        ST.providersView["提交中"] = false;
        renderContent();
      }
    }).then(null, function () {
      if (window.confirm("将把当前模型换成 " + 目标模型 + "，确定切换？")) {
        发起提交();
      } else {
        ST.providersView["提交中"] = false;
        renderContent();
      }
    });
  }

  function onProviderSubmit(btn) {
    var det = btn && btn.closest ? btn.closest(".settings-provider-add") : null;
    if (!det || ST.providersView["提交中"]) return;
    var 表单 = 读提供商表单(det);
    if (表单.key) 暂存密钥 = 表单.key;
    保存提供商表单视图(表单);
    // T-1162：模型列表输入框非空时以其为准（本地模拟模型预填即走这里）；
    //   留空时保持原行为——用发现弹窗勾选的 选中 列表。
    var 模型表 = ST.providersView["选中"] || [];
    var 手填模型 = 解析模型列表(表单.模型列表);
    if (手填模型.length) 模型表 = 手填模型;
    提交提供商(表单, 模型表);
  }

  // T-1162：点击「使用本地模拟模型（不消耗 token）」只做表单预填，不自动保存。
  //   用户仍需点原有「添加」按钮 → 提交提供商() → POST /api/settings/providers。
  //   占位密钥 mock-key 只暂存在瞬态槽与密码框 DOM 值里，不进视图状态、不写渲染 HTML。
  function onProviderMockPreset(btn) {
    if (ST.providersView["提交中"]) return;
    var 预设 = 取模拟模型预设();
    ST.providersView["校验"] = { route: 预设.route, 消息: "" };
    ST.providersView["baseURL"] = 预设.baseURL;
    ST.providersView["显示名"] = 预设.显示名;
    ST.providersView["api"] = 预设.api;
    ST.providersView["模型列表"] = 预设.模型列表;
    ST.providersView["设当前"] = false;
    ST.providersView["提交错误"] = "";
    ST.providersView["切换提示"] = "";
    暂存密钥 = 预设.apiKey;
    renderContent();
    var 密钥框 = (el.content && el.content.querySelector)
      ? el.content.querySelector(".settings-provider-key") : null;
    if (密钥框) 密钥框.value = 预设.apiKey;
  }

  // T-0644：删除模型提供商 —— confirm → DELETE /api/settings/providers/<route>
  // → 成功后重拉 GET /providers + renderContent()；失败把逐字消息写进该行错误位。
  // 删除中按钮 disabled + 「删除中…」，防重复点击；服务端回「已切换内置」必须显式提示。
  function onProviderDelete(btn) {
    // T-1346：同时兼容两套行类名（真实模型页复用 渲染提供商行 后两者都在）
    var row = btn && btn.closest ? btn.closest(".settings-provider-row, .settings-model-provider") : null;
    if (!row) return;
    var route = String(row.getAttribute("data-provider") || "");
    if (!route || !ST.providersView) return;
    if (ST.providersView["删除中"]) return;
    if (!ST.providersView["删除错误"]) ST.providersView["删除错误"] = {};
    ST.providersView["删除错误"][route] = "";
    ST.providersView["删除中"] = route;
    renderContent();
    api("DELETE", "/api/settings/providers/" + encodeURIComponent(route), null)
      .then(function (d) {
        ST.providersView["删除中"] = "";
        delete ST.providersView["删除错误"][route];
        var msg = (d && (d["消息"] || d["message"])) ? (d["消息"] || d["message"]) : "";
        if (d && d["已切换内置"]) {
          var tip = msg || ("已删除 " + route + "，当前模型已切回内置 deepseek-official。");
          if (window.Messages && window.Messages.addSystem) window.Messages.addSystem(tip, false);
        }
        return api("GET", "/api/settings/providers").then(function (list) {
          ST.providers = list;
          return load();
        });
      })
      .then(function () { renderContent(); })
      .then(null, function (e) {
        ST.providersView["删除中"] = "";
        ST.providersView["删除错误"][route] = (e && e.message) ? e.message : "删除失败";
        renderContent();
      });
  }

  // R108-G：候选弹窗交互（搜索过滤 / 全选 / 取消全选 / 关闭 / 添加所选）
  function onFetchSearch(e) {
    var t = e.target;
    if (!t || !t.classList || !t.classList.contains("settings-fetch-search")) return;
    // 视图态只记搜索词；过滤结果由 过滤候选() 统一计算，避免输入框和列表各算一套。
    ST.providersView["搜索"] = String(t.value || "").trim();
    renderContent();
  }

  // 按搜索词过滤发现候选。名称与 id 一并纳入匹配，逐字包含、大小写不敏感；
  // 搜索词可按空白拆成多段，每段都要命中（与列表显示的名称/id 顺序无关）。
  function 过滤候选(视图) {
    var v = 视图 || ST.providersView || {};
    var 候选 = Array.isArray(v["候选"]) ? v["候选"] : [];
    var q = String(v["搜索"] || "").trim().toLowerCase();
    if (!q) return 候选;
    var 词 = q.split(/\s+/);
    var out = [];
    for (var i = 0; i < 候选.length; i++) {
      var c = 候选[i] || {};
      var s = (String(c["name"] != null ? c["name"] : "") + " " + String(c["id"] || "")).toLowerCase();
      var 命中 = true;
      for (var j = 0; j < 词.length; j++) {
        if (s.indexOf(词[j]) < 0) { 命中 = false; break; }
      }
      if (命中) out.push(c);
    }
    return out;
  }

  function onFetchCheck(box) {
    var id = box.getAttribute("data-fetch-id");
    var 选中 = (ST.providersView["选中"] || []).slice();
    var at = 选中.indexOf(id);
    if (box.checked && at < 0) 选中.push(id);
    if (!box.checked && at >= 0) 选中.splice(at, 1);
    ST.providersView["选中"] = 选中;
    ST.providersView["采纳错误"] = "";
  }

  function onFetchAll() { // 全选：只选中当前可见（过滤后）的候选，避免把隐藏项悄悄勾上
    var 候选 = 过滤候选();
    var 选中 = (ST.providersView["选中"] || []).slice();
    for (var i = 0; i < 候选.length; i++) {
      var id = 候选[i]["id"];
      if (选中.indexOf(id) < 0) 选中.push(id);
    }
    ST.providersView["选中"] = 选中;
    ST.providersView["采纳错误"] = "";
    renderContent();
  }
  function onFetchNone() { // 取消全选：只取消当前可见（过滤后）的候选，隐藏项保留原选中态
    var 候选 = 过滤候选();
    var 可见 = {};
    for (var i = 0; i < 候选.length; i++) 可见[候选[i]["id"]] = true;
    ST.providersView["选中"] = (ST.providersView["选中"] || []).filter(function (id) {
      return !可见[id];
    });
    ST.providersView["采纳错误"] = "";
    renderContent();
  }
  function onFetchClose() {
    ST.providersView["候选"] = null;
    ST.providersView["选中"] = [];
    ST.providersView["搜索"] = "";
    ST.providersView["采纳错误"] = "";
    renderContent();
  }
  // T-0875：「添加所选」把勾选的候选真正提交（此前只收集 picked 就丢弃，供应商永远加不上）。
  //   重渲染前先从 DOM 取表单快照；密钥优先用输入框现值，空则回退本窗口的瞬态密钥。
  function onFetchAdopt(btn) {
    var list = btn && btn.closest ? btn.closest(".settings-fetch-dialog") : null;
    if (!list) return;
    var boxes = list.querySelectorAll('input[data-fetch-id]');
    var picked = [];
    for (var i = 0; i < boxes.length; i++) if (boxes[i].checked) picked.push(boxes[i].getAttribute("data-fetch-id"));
    if (!picked.length) {
      ST.providersView["采纳错误"] = "请至少选择一个模型。";
      renderContent();
      return;
    }
    var 容器 = list.closest ? list.closest(".settings-content") : null;
    var det = 容器 && 容器.querySelector ? 容器.querySelector(".settings-provider-add") : null;
    if (!det) return;
    var 表单 = 读提供商表单(det);
    if (!表单.key) 表单.key = 暂存密钥;
    保存提供商表单视图(表单);
    ST.providersView["选中"] = picked.slice();
    ST.providersView["候选"] = null;
    ST.providersView["搜索"] = "";
    ST.providersView["采纳错误"] = "";
    ST.providersView["fetchErr"] = "";
    提交提供商(表单, picked);
  }

  function renderContentHtml() {
    if (ST.loadError) {
      return '<div class="settings-error-box">' + esc(ST.loadError) +
        '<div><button type="button" class="settings-retry">刷新重试</button></div></div>';
    }
    if (ST.loading) return '<div class="settings-loading">正在加载设置…</div>';
    var d = ST.data || {};
    var body = "";
    if (ST.tab === "general") body = renderGeneralHtml(d["通用设置"]);
    else if (ST.tab === "models") body = renderModelHtml(d["模型"], 页状态("models"));
    else if (ST.tab === "builtin-plugins") body = renderPluginsHtml(d["内置插件"], 页状态("builtin-plugins"));
    else if (ST.tab === "agent-presets") body = renderAgentsHtml(d["Agent预设"], 页状态("agent-presets"));
    // R108-G：F 线插件面板 / C 线引导 两个独立数据面
    else if (ST.tab === "plugin-panel") body = 渲染插件面板(ST.pluginPanel, gStatus(ST.pluginPanel));
    else if (ST.tab === "onboarding") body = 渲染引导(ST.onboarding, gStatus(ST.onboarding), ST.obErr, ST.obBusy === true);
    else body = '<div class="settings-note">该页签暂无内容</div>';
    return tabDescHtml(d, ST.tab) + body;
  }

  // ---------- fullAccess 确认层（文案固定，见任务书 §版式规格） ----------
  var CONFIRM_TITLE = "确认启用完全权限？";
  var CONFIRM_TEXT = "启用完全权限后，新会话将减少确认步骤，并且可以直接执行更多操作，" +
    "包括敏感操作、文件修改或外部命令。仅建议在你信任后续任务时使用。";
  var CONFIRM_CHECK = "我已了解风险，并愿意继续";
  var CONFIRM_GO = "启用完全权限";
  var CONFIRM_CANCEL = "取消";

  function confirmHtml() {
    return '<div class="settings-confirm-card" role="dialog" aria-modal="true" aria-label="' +
      esc(CONFIRM_TITLE) + '">' +
      '<h3 class="settings-confirm-title">' + esc(CONFIRM_TITLE) + "</h3>" +
      '<p class="settings-confirm-text">' + esc(CONFIRM_TEXT) + "</p>" +
      '<label class="settings-confirm-check">' +
        '<input type="checkbox" class="settings-confirm-box">' +
        "<span>" + esc(CONFIRM_CHECK) + "</span></label>" +
      '<div class="settings-confirm-actions">' +
        '<button type="button" class="settings-confirm-cancel">' + esc(CONFIRM_CANCEL) + "</button>" +
        '<button type="button" class="settings-confirm-go" disabled>' + esc(CONFIRM_GO) + "</button>" +
      "</div></div>";
  }

  // ---------- DOM 构建 ----------
  function buildDialog() {
    if (el.overlay || !HAS_DOM) return;
    var wrap = document.createElement("div");
    wrap.className = "settings-overlay";
    wrap.innerHTML =
      '<div class="settings-dialog" role="dialog" aria-modal="true" aria-label="设置">' +
        '<div class="settings-head">' +
          '<h2 class="settings-head-title">设置</h2>' +
          '<div class="settings-head-mid">' +
            '<code class="settings-docpath" hidden title=""></code>' +
          "</div>" +
          '<div class="settings-head-right">' +
            '<button type="button" class="settings-btn-ghost settings-open-file" hidden>打开配置文件</button>' +
            '<button type="button" class="settings-x" aria-label="关闭" title="关闭（Esc）">' +
              ICONS.x + "</button>" +
          "</div>" +
        "</div>" +
        '<div class="settings-degrade" hidden></div>' +
        '<div class="settings-body">' +
          '<nav class="settings-nav"></nav>' +
          '<div class="settings-content"></div>' +
        "</div>" +
        '<div class="settings-confirm">' + confirmHtml() + "</div>" +
        // R108-G：引导覆盖层（数据驱动；当前步骤为空时不显示，不留占位 DOM）
        '<div class="settings-ob-layer" hidden></div>' +
      "</div>";
    document.body.appendChild(wrap);

    el.overlay = wrap;
    el.dialog = wrap.querySelector(".settings-dialog");
    el.degrade = wrap.querySelector(".settings-degrade");
    el.docPath = wrap.querySelector(".settings-docpath");
    el.openFile = wrap.querySelector(".settings-open-file");
    el.xBtn = wrap.querySelector(".settings-x");
    el.nav = wrap.querySelector(".settings-nav");
    el.content = wrap.querySelector(".settings-content");
    el.confirm = wrap.querySelector(".settings-confirm");
    el.confirmBox = wrap.querySelector(".settings-confirm-box");
    el.confirmGo = wrap.querySelector(".settings-confirm-go");
    el.confirmCancel = wrap.querySelector(".settings-confirm-cancel");
    el.obLayer = wrap.querySelector(".settings-ob-layer");

    // 关闭：X / 点遮罩（对话框内部点击不关）
    el.xBtn.addEventListener("click", close);
    el.overlay.addEventListener("mousedown", function (e) {
      if (e.target === el.overlay && !isConfirmOpen()) close();
    });
    // 页签切换
    el.nav.addEventListener("click", function (e) {
      var btn = closest(e.target, ".settings-nav-item");
      if (!btn || btn.classList.contains("is-disabled")) return;
      // R106-B：从快捷键面板切页签 → 先退回普通渲染
      if (ST.scOpen) { ST.scOpen = false; ST.scRecId = null; }
      ST.tab = btn.getAttribute("data-tab-id") || "general";
      renderNav();
      renderContent();
    });
    // 控件变更 / 点击
    el.content.addEventListener("change", onContentChange);
    el.content.addEventListener("click", onContentClick);
    // R108-G：引导浮层事件（独立于 el.content）
    el.obLayer.addEventListener("click", onObClick);
    // 确认层
    el.confirmCancel.addEventListener("click", function () { cancelConfirm(); });
    el.confirmGo.addEventListener("click", function () { acceptConfirm(); });
    el.confirmBox.addEventListener("change", function () {
      el.confirmGo.disabled = !el.confirmBox.checked;
    });
    el.openFile.addEventListener("click", onOpenFile);
  }

  function closest(node, selector) {
    var n = node;
    while (n && n !== document.body) {
      if (n.nodeType === 1 && typeof n.matches === "function" && n.matches(selector)) return n;
      n = n.parentNode;
    }
    return null;
  }

  function renderNav() {
    if (!el.nav) return;
    el.nav.innerHTML = renderNavHtml(tabsOf(ST.data), ST.tab);
  }

  function renderContent() {
    if (!el.content) return;
    el.content.innerHTML = renderContentHtml();
  }

  function renderHeadDoc() {
    if (!el.docPath || !el.openFile) return;
    var doc = ST.doc || null;
    var path = doc && doc["路径"] ? String(doc["路径"]) : "";
    var usable = !!(doc && (doc["可用"] === true || doc["可用"] === "真"));
    if (path && usable) {
      el.docPath.textContent = path;
      el.docPath.title = path;
      el.docPath.hidden = false;
      el.openFile.hidden = false;
    } else {
      el.docPath.hidden = true;
      el.openFile.hidden = true;
    }
  }

  // ---------- 打开 / 关闭 / 加载 ----------
  function open(tab) {
    buildDialog();
    if (!el.overlay) return;
    if (tab) ST.tab = tab;   // 支持直接打开指定页签（如 models）
    ST.open = true;
    ST.loadError = "";
    ST.loading = true;
    el.overlay.classList.add("is-open");
    renderNav();
    renderContent();
    load();
    refreshEffective(); // R106-B：打开对话框即应用一次（否则刷新后设置不生效）
  }

  function close() {
    if (!el.overlay) return;
    ST.open = false;
    ST.scOpen = false;
    ST.scRecId = null;
    ST.obOpen = false; // R108-G：关闭时同步收起引导浮层
    stopKeyCapture();
    cancelConfirm();
    for (var k in ST.timers) { clearTimeout(ST.timers[k]); delete ST.timers[k]; }
    ST.prev = {};
    if (el.obLayer) { el.obLayer.hidden = true; el.obLayer.innerHTML = ""; }
    el.overlay.classList.remove("is-open");
  }

  function load() {
    var pData = api("GET", "/api/settings").then(null, function (e) { return { __err: e }; });
    var pDoc = api("GET", "/api/settings/document").then(null, function (e) { return { __err: e }; });
    // R108-G：C / D / F 三端点并行拉取；任一失败只把该键留空（不阻塞四页签渲染）
    var pOb = api("GET", "/api/settings/onboarding").then(null, function (e) { return { __err: e }; });
    var pPp = api("GET", "/api/settings/plugin-panel").then(null, function (e) { return { __err: e }; });
    var pPr = api("GET", "/api/settings/providers").then(null, function (e) { return { __err: e }; });
    var pCwd = api("GET", "/api/cwd").then(null, function (e) { return { __err: e }; });
    return Promise.all([pData, pDoc, pOb, pPp, pPr, pCwd]).then(function (rs) {
      var d = rs[0], doc = rs[1];
      if (!d || d.__err || typeof d !== "object" || Array.isArray(d)) {
        ST.loadError = "连接异常，刷新重试";
        ST.data = null;
        ST.generalRaw = null;
        ST.rows = [];
      } else {
        ST.data = d;
        ST.generalRaw = d["通用设置"] || null;
        ST.rows = (ST.generalRaw && Array.isArray(ST.generalRaw["行集"]))
          ? ST.generalRaw["行集"] : [];
        ST.loadError = "";
      }
      // 配置文档路径：优先 /api/settings/document，回退 通用设置.配置文档
      ST.doc = (doc && !doc.__err && typeof doc === "object") ? doc
             : (ST.generalRaw && ST.generalRaw["配置文档"]) || null;
      ST.onboarding = (rs[2] && !rs[2].__err && typeof rs[2] === "object" && !Array.isArray(rs[2])) ? rs[2] : null;
      ST.pluginPanel = (rs[3] && !rs[3].__err && typeof rs[3] === "object" && !Array.isArray(rs[3])) ? rs[3] : null;
      ST.providers = (rs[4] && !rs[4].__err && typeof rs[4] === "object" && !Array.isArray(rs[4])) ? rs[4] : null;
      ST.cwd = (rs[5] && !rs[5].__err && typeof rs[5] === "object" && !Array.isArray(rs[5])) ? rs[5] : null;
      ST.jetHub = null;
      // jet-hub 探测是「附加信息」，不阻塞四页签渲染：后台拉，回来再刷模型页
      loadJetHub();
      ST.loading = false;
      renderHeadDoc();
      renderNav();
      renderContent();
      // R108-G：引导覆盖层由数据驱动（当前步骤为空 → 不显示，不留占位 DOM）
      renderOnboarding();
      renderPageOnboarding();
    });
  }

  // ---------- 控件交互 → 保存 ----------
  function findRow(rowId) {
    for (var i = 0; i < ST.rows.length; i++) {
      if (String(ST.rows[i].id) === String(rowId)) return ST.rows[i];
    }
    return null;
  }

  function onContentChange(e) {
    var t = e.target;
    if (!t) return;
    // R108-G：provider route 实时校验 / 候选弹窗搜索
    if (t.classList && t.classList.contains("settings-provider-route")) { onProviderRouteInput(e); return; }
    // T-0645：显式勾选态写回视图，重渲染（提交中/取消确认）后不丢用户选择。
    if (t.classList && t.classList.contains("settings-provider-current")) {
      ST.providersView["设当前"] = !!t.checked;
      return;
    }
    if (t.classList && t.classList.contains("settings-fetch-search")) { onFetchSearch(e); return; }
    // 候选勾选即回写视图态：搜索/全选会重渲染，不回写就会把用户的手动勾选冲掉。
    if (t.getAttribute && t.getAttribute("data-fetch-id")) { onFetchCheck(t); return; }
    // jet-hub：记录下拉选中，供「使用此模型」按钮读取
    if (t.id === "settings-jet-hub-model") { ST.jetHubSel = t.value; return; }
    var rowId = t.getAttribute && t.getAttribute("data-row-id");
    if (!rowId) return;
    var row = findRow(rowId);
    if (!row) return;
    if (t.classList.contains("settings-select")) {
      requestChange(rowId, t.value);
    } else if (t.classList.contains("settings-number")) {
      var v = Number(t.value);
      if (isNaN(v)) { syncRowControl(rowId); return; }
      if (row["最小"] != null && v < Number(row["最小"])) v = Number(row["最小"]);
      if (row["最大"] != null && v > Number(row["最大"])) v = Number(row["最大"]);
      t.value = String(v);
      requestChange(rowId, v);
    }
  }

  // ---------- R107-D：模型页编辑交互（密钥永不回显；错误文案回显服务端） ----------
  function 当前模型() {
    return (ST.data && ST.data["模型"]) ? ST.data["模型"] : null;
  }

  function 显示编辑错误(details, msg) {
    var errBox = details ? details.querySelector(".settings-model-edit-error") : null;
    if (errBox) { errBox.textContent = msg || ""; errBox.hidden = !msg; }
    else if (typeof console !== "undefined" && console.warn) console.warn("[settings] 模型保存失败：" + msg);
  }

  // T-0878：编辑自定义 provider —— 走 POST /api/settings/providers（编辑: true），
  //   模型清单取该 provider 的草稿，不碰全局 model["模型行"]。
  function 保存供应商编辑(details, route) {
    var get = function (sel) { var elv = details.querySelector(sel); return elv ? elv.value : ""; };
    var model = 当前模型();
    var 草稿 = 取提供商草稿(route, 找提供商行(route), model);
    var models = [];
    var rows = Array.isArray(草稿["模型"]) ? 草稿["模型"] : [];
    for (var i = 0; i < rows.length; i++) {
      var id = String((rows[i] || {})["id"] || "").trim();
      if (id && models.indexOf(id) < 0) models.push(id);
    }
    var payload = {
      provider: route,
      baseURL: String(get('[data-field="base_url"]') || "").trim(),
      api: String(get('[data-field="api"]') || ""),
      apiKey: String(get('[data-field="api_key"]') || ""),
      显示名: String(get('[data-field="display_name"]') || "").trim(),
      models: models,
      编辑: true,
      设为当前: false
    };
    显示编辑错误(details, "");
    api("POST", "/api/settings/providers", payload)
      .then(function () {
        delete 提供商编辑草稿[route];
        return api("GET", "/api/settings/providers");
      })
      .then(function (d) {
        ST.providers = d;
        return load();
      })
      .then(function () { renderContent(); })
      .then(null, function (e) {
        显示编辑错误(details, (e && e.message) ? e.message : "保存失败");
      });
  }

  // 保存：把可编辑字段 + 当前模型目录 POST 给 E 线端点；响应绝不含密钥明文
  function onModelSave(btn) {
    var details = btn && btn.closest ? btn.closest(".settings-model-edit") : null;
    if (!details) return;
    var editRoute = String(details.getAttribute("data-edit-provider") || "");
    if (editRoute && editRoute !== "deepseek-official") {
      保存供应商编辑(details, editRoute);
      return;
    }
    var get = function (sel) { var elv = details.querySelector(sel); return elv ? elv.value : ""; };
    var model = 当前模型();
    var firstId = (model && Array.isArray(model["模型行"]) && model["模型行"][0]) ? model["模型行"][0]["id"] : "";
    var payload = {
      行: "model",
      api_key: get('[data-field="api_key"]'),
      base_url: get('[data-field="base_url"]'),
      api: get('[data-field="api"]'),
      display_name: get('[data-field="display_name"]'),
      model: firstId,
      models: model ? model["模型行"] : []
    };
    var errBox = details.querySelector(".settings-model-edit-error");
    if (errBox) { errBox.hidden = true; errBox.textContent = ""; }
    api("POST", "/api/settings/model", payload)
      .then(function (res) {
        if (res && res["凭据"] && model && Array.isArray(model["提供商行"]) && model["提供商行"][0]) {
          model["提供商行"][0]["凭据"] = res["凭据"]; // 只更新 {configured,source,writable}
        }
        renderContent();
      })
      .then(null, function (e) {
        var msg = (e && e.message) ? e.message : "保存失败";
        if (errBox) { errBox.textContent = msg; errBox.hidden = false; }
        else if (typeof console !== "undefined" && console.warn) console.warn("[settings] 模型保存失败：" + msg);
      });
  }

  // 模型目录客户端增删（运行时直接改 ST.data，保存时一并 POST）
  function onModelAdd(details) {
    var editRoute = details ? String(details.getAttribute("data-edit-provider") || "") : "";
    if (editRoute && editRoute !== "deepseek-official") {
      var d = 取提供商草稿(editRoute, 找提供商行(editRoute), 当前模型());
      d["模型"].push({ id: "", name: "", 上下文窗口: "", 最大输出: "", 输入类型: ["text"] });
      d["展开"] = true;
      renderContent();
      return;
    }
    var model = 当前模型();
    if (!model) return;
    model["模型目录继承"] = false;
    if (!Array.isArray(model["模型行"])) model["模型行"] = [];
    model["模型行"].push({ id: "", name: "", 上下文窗口: "", 最大输出: "", 输入类型: ["text"] });
    renderContent();
  }
  function onModelDel(details, id) {
    var editRoute = details ? String(details.getAttribute("data-edit-provider") || "") : "";
    if (editRoute && editRoute !== "deepseek-official") {
      var d = 取提供商草稿(editRoute, 找提供商行(editRoute), 当前模型());
      d["模型"] = (d["模型"] || []).filter(function (r) { return String((r || {})["id"] || "") !== String(id); });
      d["展开"] = true;
      renderContent();
      return;
    }
    var model = 当前模型();
    if (!model || !Array.isArray(model["模型行"])) return;
    model["模型行"] = model["模型行"].filter(function (r) { return r["id"] !== id; });
    model["模型目录继承"] = false;
    renderContent();
  }
  function onModelReset(details) {
    var editRoute = details ? String(details.getAttribute("data-edit-provider") || "") : "";
    if (editRoute && editRoute !== "deepseek-official") {
      var p = 找提供商行(editRoute);
      var d = 取提供商草稿(editRoute, p, 当前模型());
      d["模型"] = 提供商模型行(p, 当前模型()).slice();
      d["展开"] = true;
      renderContent();
      return;
    }
    var model = 当前模型();
    if (!model) return;
    model["模型目录继承"] = true;
    renderContent();
  }

  // ---------- jet-hub：探测 / 一键切换模型来源 ----------
  //   刷新：重新 GET 探测（不可用时端点自己回 可用=false，不抛错）。
  //   应用：POST {模型} → 服务端写 .env + 热更新客户端 → load() 刷新全页状态。
  //   探测走后台：load() 不 await 它，避免网关慢/不可达拖住整个设置页。
  function loadJetHub() {
    api("GET", "/api/settings/providers/jet-hub")
      .then(function (res) {
        ST.jetHub = (res && typeof res === "object" && !Array.isArray(res)) ? res : null;
        if (ST.jetHub && !ST.jetHubSel) ST.jetHubSel = ST.jetHub["推荐"] || "";
        if (ST.open && ST.tab === "models") renderContent();
      })
      .then(null, function () { /* 探测失败保持「尚未探测」，不打断设置页 */ });
  }

  function onJetHubRefresh() {
    if (ST.jetHubBusy) return;
    ST.jetHubBusy = true; ST.jetHubErr = ""; ST.jetHubMsg = "";
    renderContent();
    api("GET", "/api/settings/providers/jet-hub")
      .then(function (res) {
        ST.jetHubBusy = false;
        ST.jetHub = res || null;
        ST.jetHubSel = (res && res["推荐"]) || "";
        renderContent();
      })
      .then(null, function (e) {
        ST.jetHubBusy = false;
        ST.jetHubErr = (e && e.message) ? e.message : "探测 jet-hub 失败";
        renderContent();
      });
  }

  function onJetHubApply() {
    if (ST.jetHubBusy) return;
    var selEl = document.getElementById("settings-jet-hub-model");
    var model = selEl ? selEl.value : (ST.jetHubSel || "");
    ST.jetHubBusy = true; ST.jetHubErr = ""; ST.jetHubMsg = "";
    renderContent();
    api("POST", "/api/settings/providers/jet-hub/apply", { 模型: model })
      .then(function (res) {
        ST.jetHubBusy = false;
        ST.jetHubMsg = "已切换（" + ((res && res["模型"]) || model) + "）";
        return load();
      })
      .then(null, function (e) {
        ST.jetHubBusy = false;
        ST.jetHubErr = (e && e.message) ? e.message : "切换 jet-hub 模型失败";
        renderContent();
      });
  }

  // 设为新任务默认（C 线校验在服务端完成；非法 → 服务端回 400 {错误}）
  function onPresetSetDefault(btn) {
    var id = btn && btn.getAttribute ? btn.getAttribute("data-preset-id") || "" : "";
    if (!id) return;
    api("POST", "/api/settings", { 行: "agentPresetDefault", 值: id })
      .then(function (res) {
        if (res && res["错误"]) throw new Error(res["错误"]);
        return load(); // 刷新整页，默认标记随之更新
      })
      .then(null, function (e) {
        var msg = (e && e.message) ? e.message : "设置失败";
        if (typeof console !== "undefined" && console.warn) console.warn("[settings] 设为默认失败：" + msg);
      });
  }

  function onContentClick(e) {
    // R106-B：快捷键面板打开时，点击全走面板处理器
    if (ST.scOpen) { handleScClick(e); return; }
    var target = e.target;
    if (!target || !target.closest) return;
    var t = target;

    if (t.classList && t.classList.contains("settings-retry")) { open(); return; }

    // 外观卡片（点到图标/文字也要命中）
    var card = t.closest(".settings-card");
    if (card) {
      var wrap1 = card.parentNode;
      var rowId1 = wrap1 && wrap1.getAttribute ? wrap1.getAttribute("data-row-id") : "";
      if (rowId1) requestChange(rowId1, card.getAttribute("data-value"));
      return;
    }

    // 开关（点到圆点也要命中）
    var sw = t.closest(".settings-switch");
    if (sw) {
      var rowId2 = sw.getAttribute("data-row-id");
      var row = findRow(rowId2);
      if (!row) return;
      var next = !sw.classList.contains("is-on");
      sw.classList.toggle("is-on", next);
      sw.setAttribute("aria-checked", next ? "true" : "false");
      requestChange(rowId2, next);
      return;
    }

    // 快捷键：R106-B —— 替换「宿主面未接入」2 秒提示，改为打开真实编辑器面板
    var lineBtn = t.closest(".settings-line-btn");
    if (lineBtn) {
      if (lineBtn.getAttribute("data-row-id") === "shortcuts") {
        openShortcuts();
        return;
      }
      var rowEl = lineBtn.closest(".settings-row");
      var hint = rowEl ? rowEl.querySelector(".settings-row-hint") : null;
      if (hint) {
        hint.textContent = "宿主面未接入";
        hint.hidden = false;
        setTimeout(function () { hint.hidden = true; }, 2000);
      }
    }

    // T-0878：行上的「编辑」按钮展开相邻的编辑卡（此前没有 handler，点了没反应）
    if (t.closest(".settings-model-edit-btn")) {
      var editRow = t.closest(".settings-model-provider");
      var editDet = editRow ? editRow.nextElementSibling : null;
      if (editDet && editDet.classList && editDet.classList.contains("settings-model-edit")) {
        editDet.open = true;
      }
      return;
    }

    // R107-D：模型页编辑卡内的动作（保存 / 取消 / 模型目录增删复位）
    if (t.closest(".settings-model-save")) { onModelSave(t.closest(".settings-model-save")); return; }
    // jet-hub：刷新探测 / 应用所选模型
    if (t.closest(".settings-jet-hub-refresh")) { onJetHubRefresh(); return; }
    if (t.closest(".settings-jet-hub-apply")) { onJetHubApply(); return; }
    if (t.closest(".settings-model-cancel")) {
      var det = t.closest(".settings-model-edit");
      var cancelRoute = det ? String(det.getAttribute("data-edit-provider") || "") : "";
      if (cancelRoute && cancelRoute !== "deepseek-official") {
        delete 提供商编辑草稿[cancelRoute];
        renderContent();
      } else if (det) {
        det.open = false;
      }
      return;
    }
    var mAct = t.closest("[data-model-act]");
    if (mAct) {
      var act = mAct.getAttribute("data-model-act");
      var mDet = t.closest(".settings-model-edit");
      if (act === "add") onModelAdd(mDet);
      else if (act === "reset") onModelReset(mDet);
      else if (act === "del") onModelDel(mDet, mAct.getAttribute("data-model-id"));
      return;
    }

    // R107-D：预设卡「设为新任务默认」
    var sd = t.closest(".settings-preset-setdefault");
    if (sd) { onPresetSetDefault(sd); return; }

    // 工作目录保存
    if (t.closest(".settings-cwd-save")) { onCwdSave(t.closest(".settings-cwd-save")); return; }
    // R108-G：引导浮层主/次按钮
    if (t.closest(".settings-onboarding-main")) { onOnboardingSave(t.closest(".settings-onboarding-main")); return; }
    if (t.closest(".settings-onboarding-skip")) { onOnboardingSkip(t.closest(".settings-onboarding-skip")); return; }
    // R108-G：provider 表单 / 候选弹窗
    // T-0638：submit 分支与 fetch 分支并列；删除分支保持现状（只弹 confirm，不真删）
    if (t.closest(".settings-provider-mock")) { onProviderMockPreset(t.closest(".settings-provider-mock")); return; }
    if (t.closest(".settings-provider-submit")) { onProviderSubmit(t.closest(".settings-provider-submit")); return; }
    if (t.closest(".settings-provider-fetch")) { onProviderFetch(t.closest(".settings-provider-fetch")); return; }
    if (t.closest(".settings-fetch-close")) { onFetchClose(); return; }
    if (t.closest(".settings-fetch-all")) { onFetchAll(); return; }
    if (t.closest(".settings-fetch-none")) { onFetchNone(); return; }
    if (t.closest(".settings-fetch-adopt")) { onFetchAdopt(t.closest(".settings-fetch-adopt")); return; }
    if (t.closest(".settings-provider-del, .settings-model-del-btn")) {
      // T-0638 契约保留此处 confirm 逐字文案；确认后才交给 onProviderDelete 真删
      var pRow = t.closest(".settings-provider-row, .settings-model-provider");
      var prov = pRow ? pRow.getAttribute("data-provider") : "";
      var 已确认 = true;
      if (prov && window.confirm) 已确认 = window.confirm("删除 " + prov + "？");
      if (已确认) onProviderDelete(t.closest(".settings-provider-del"));
      if (已确认 && !t.closest(".settings-provider-del")) onProviderDelete(t.closest(".settings-model-del-btn"));
      return;
    }
  }

  // R108-G：引导浮层点击（浮层独立于 el.content，单独绑 onContentClick 以复用同一套分支）
  function onObClick(e) {
    var target = e.target;
    if (!target || !target.closest) return;
    var t = target;
    if (t.closest(".settings-onboarding-main")) { onOnboardingSave(t.closest(".settings-onboarding-main")); return; }
    if (t.closest(".settings-onboarding-skip")) { onOnboardingSkip(t.closest(".settings-onboarding-skip")); return; }
    if (t === el.obLayer && !ST.obBusy) {
      // 点击浮层空白：welcome-notice 不可跳过 → 不关闭；deepseek-official 可跳过
      var step = el.obLayer.querySelector ? el.obLayer.querySelector("[data-step]") : null;
      if (step && step.getAttribute("data-step") === "deepseek-official") onOnboardingSkip(step);
      return;
    }
  }

  // ---------- R108-G：页面级首访引导浮层（首次进入页面即显示，独立于设置对话框） ----------
  // 数据来自同一个 C 线端点；渲染与保存逻辑复用 渲染引导步 / onOnboardingSave。
  function buildPageOnboarding() {
    if (el.obPage || !HAS_DOM) return;
    if (!document.body || !document.body.appendChild) return; // 本地 mock 沙箱无完整 DOM
    var wrap = document.createElement("div");
    if (!wrap || !wrap.querySelector) return;
    wrap.className = "settings-ob-page";
    wrap.hidden = true; // 创建即隐藏，数据驱动 renderPageOnboarding 才显示
    wrap.innerHTML = '<div class="settings-ob-page-inner"></div>';
    document.body.appendChild(wrap);
    el.obPage = wrap;
    el.obPageInner = wrap.querySelector(".settings-ob-page-inner");
    el.obPage.addEventListener("click", function (e) {
      var t = e.target;
      if (!t || !t.closest) return;
      if (t.closest(".settings-onboarding-main")) {
        onOnboardingSave(t.closest(".settings-onboarding-main"), el.obPageInner);
        return;
      }
      if (t.closest(".settings-onboarding-skip")) {
        onOnboardingSkip(t.closest(".settings-onboarding-skip"));
        return;
      }
      // 点遮罩：仅 deepseek-official（可跳过）允许跳过
      if (t === el.obPage && !ST.obBusy) {
        var step = el.obPageInner.querySelector("[data-step]");
        if (step && step.getAttribute("data-step") === "deepseek-official") onOnboardingSkip(step);
      }
    });
  }

  function renderPageOnboarding() {
    if (!HAS_DOM) return;
    buildPageOnboarding();
    if (!el.obPage) return;
    var html = 渲染引导(ST.onboarding, ST.onboarding ? "ok" : "unavailable", ST.obErr, ST.obBusy === true);
    if (!html) { el.obPage.hidden = true; el.obPageInner.innerHTML = ""; return; }
    el.obPageInner.innerHTML = html;
    el.obPage.hidden = false;
    var key = el.obPageInner.querySelector(".settings-onboarding-key");
    if (key) { try { key.focus(); } catch (e) { /* 无 DOM 环境忽略 */ } }
  }

  // 值变更入口：fullAccess 需先过确认层；否则直接提交
  function requestChange(rowId, value) {
    var row = findRow(rowId);
    if (!row) return;
    if (row.id === "permission" && String(value) === "fullAccess" &&
        String(row["值"]) !== "fullAccess") {
      showConfirm(rowId, value);
      return;
    }
    applyChange(rowId, value);
  }

  function applyChange(rowId, value) {
    var row = findRow(rowId);
    if (!row) return;
    if (ST.prev[rowId] === undefined) ST.prev[rowId] = row["值"];
    row["值"] = value;
    clearRowError(rowId);
    clearTimeout(ST.timers[rowId]);
    ST.timers[rowId] = setTimeout(function () {
      delete ST.timers[rowId];
      save(rowId);
    }, 300);
  }

  function save(rowId) {
    var row = findRow(rowId);
    if (!row) return;
    var value = row["值"];
    return api("POST", "/api/settings", { 行: rowId, 值: value })
      .then(function (res) {
        if (res && Array.isArray(res["行集"])) {
          ST.rows = res["行集"];
          if (ST.generalRaw) ST.generalRaw["行集"] = res["行集"];
          ST.prev[rowId] = undefined;
          renderContent();
          refreshEffective(); // R106-B：保存成功后按返回重新应用
          return;
        }
        if (res && (res["状态"] === "ok" || res["状态"] === "OK")) {
          ST.prev[rowId] = undefined;
          clearRowError(rowId);
          refreshEffective(); // R106-B：保存成功后重新应用
          return;
        }
        failRow(rowId, res && res["错误"] ? String(res["错误"]) : "服务端未返回合法行集");
      })
      .then(null, function (e) {
        failRow(rowId, (e && e.message) ? e.message : String(e));
      });
  }

  function failRow(rowId, detail) {
    var old = ST.prev[rowId];
    ST.prev[rowId] = undefined;
    var row = findRow(rowId);
    if (row && old !== undefined) row["值"] = old;
    setRowError(rowId, "保存失败，请重试");
    if (detail && typeof console !== "undefined" && console.warn) {
      console.warn("[settings] 保存失败：" + detail);
    }
    syncRowControl(rowId);
  }

  function setRowError(rowId, msg) {
    if (!el.content) return;
    var node = el.content.querySelector('.settings-row[data-row-id="' + rowId + '"] .settings-row-error');
    if (!node) return;
    node.textContent = msg;
    node.hidden = false;
  }

  function clearRowError(rowId) {
    if (!el.content) return;
    var node = el.content.querySelector('.settings-row[data-row-id="' + rowId + '"] .settings-row-error');
    if (node) { node.hidden = true; node.textContent = ""; }
  }

  // 回滚控件（用当前数据重建该行控件）
  function syncRowControl(rowId) {
    if (!el.content) return;
    var row = findRow(rowId);
    if (!row) return;
    var ctrl = el.content.querySelector('.settings-row[data-row-id="' + rowId + '"] .settings-row-ctrl');
    if (ctrl) ctrl.innerHTML = renderControlHtml(row);
  }

  // ---------- fullAccess 确认层 ----------
  function isConfirmOpen() {
    return !!(el.confirm && el.confirm.classList.contains("is-open"));
  }

  function showConfirm(rowId, value) {
    ST.pendingConfirm = { rowId: rowId, value: value };
    el.confirmBox.checked = false;
    el.confirmGo.disabled = true;
    el.confirm.classList.add("is-open");
  }

  // 取消 / 关闭：回滚该行控件到变更前的值
  function cancelConfirm() {
    var p = ST.pendingConfirm;
    ST.pendingConfirm = null;
    if (el.confirm) el.confirm.classList.remove("is-open");
    if (el.confirmBox) el.confirmBox.checked = false;
    if (el.confirmGo) el.confirmGo.disabled = true;
    if (p) syncRowControl(p.rowId);
  }

  function acceptConfirm() {
    var p = ST.pendingConfirm;
    if (!p || !el.confirmBox.checked) return;
    ST.pendingConfirm = null;
    el.confirm.classList.remove("is-open");
    el.confirmBox.checked = false;
    el.confirmGo.disabled = true;
    applyChange(p.rowId, p.value);
  }

  // ---------- 打开配置文件（宿主未提供打开能力：退化为复制路径） ----------
  function onOpenFile() {
    if (!el.openFile) return;
    var path = ST.doc && ST.doc["路径"] ? String(ST.doc["路径"]) : "";
    if (!path) return;
    var done = function () {
      var old = "打开配置文件";
      el.openFile.textContent = "已复制路径";
      setTimeout(function () { el.openFile.textContent = old; }, 1500);
    };
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(path).then(done, done);
        return;
      }
    } catch (e) { /* 忽略，走提示 */ }
    done();
  }

  // ---------- 全局键盘：Esc 关闭（快捷键面板/确认层优先） ----------
  if (HAS_DOM) {
    document.addEventListener("keydown", function (e) {
      if (!ST.open || e.key !== "Escape") return;
      if (ST.scOpen) { closeShortcuts(); return; }
      if (isConfirmOpen()) cancelConfirm();
      else close();
    });
  }

  // =====================================================================
  // R106-B：设置生效（纯换算函数，挂 window.SettingsApply）
  // 单一真值源原则（修订 A2）：前端只上报系统偏好（matchMedia），服务端把 system
  // 解析成 light/dark 终值；前端不得自行判定 system，否则两套真值源必然打架。
  // =====================================================================
  function 组装生效查询(系统偏好值) {
    var v = (系统偏好值 === "dark") ? "dark" : "light"; // 缺省/非法一律 light（与 C 线解析一致）
    return "?系统偏好=" + v;
  }

  function 主题属性(生效参数) {
    var v = 生效参数 && 生效参数["主题"];
    return { 属性: "data-theme", 值: (v === "dark") ? "dark" : "light" };
  }

  function 字号变量(生效参数) {
    if (!生效参数) return null;
    var n = Number(生效参数["字号"]);
    if (isNaN(n) || n < 12 || n > 17 || Math.floor(n) !== n) return null; // 越界/类型错 → 不应用
    return { 变量: "--msg-font-size", 值: n + "px" };
  }

  function 链接目标属性(生效参数) {
    if (!生效参数) return null;
    var v = 生效参数["链接目标"];
    if (v === "_self" || v === "sidebar") return { 属性: "data-link-target", 值: "_self" };
    if (v === "_blank" || v === "newTab") return { 属性: "data-link-target", 值: "_blank" };
    return null;
  }

  // T-1797：性能与用量（performanceUsage）两模式白名单归一化。
  //   合法 compact/detailed 原样；缺省/非法回落 detailed（与后端 解析性能与用量 同口径）。
  function 归一化性能与用量(值) {
    var s = String(值 == null ? "" : 值);
    return s === "compact" ? "compact" : "detailed";
  }

  function 性能与用量属性(生效参数) {
    var v = 生效参数 ? 生效参数["性能与用量"] : undefined;
    return { 属性: "data-performance-usage", 值: 归一化性能与用量(v) };
  }

  function 当前性能与用量() {
    try {
      if (typeof document !== "undefined" && document.documentElement &&
          typeof document.documentElement.getAttribute === "function") {
        return 归一化性能与用量(document.documentElement.getAttribute("data-performance-usage"));
      }
    } catch (e) { /* 无 DOM 环境 → 默认 detailed */ }
    return "detailed";
  }

  // T-1796：工作步骤展示（transcriptView）四模式白名单归一化。
  //   合法 compact/standard/detailed/verbose 原样；缺省/非法回落 standard（与后端 解析工作步骤展示 同口径）。
  function 归一化工作步骤展示(值) {
    var s = String(值 == null ? "" : 值);
    if (s === "compact" || s === "standard" || s === "detailed" || s === "verbose") return s;
    return "standard";
  }

  function 工作步骤展示属性(生效参数) {
    var v = 生效参数 ? 生效参数["工作步骤展示"] : undefined;
    return { 属性: "data-transcript-view", 值: 归一化工作步骤展示(v) };
  }

  function 当前工作步骤展示() {
    try {
      if (typeof document !== "undefined" && document.documentElement &&
          typeof document.documentElement.getAttribute === "function") {
        return 归一化工作步骤展示(document.documentElement.getAttribute("data-transcript-view"));
      }
    } catch (e) { /* 无 DOM 环境 → 默认 standard */ }
    return "standard";
  }

  function 降级提示(生效参数) {
    var items = (生效参数 && Array.isArray(生效参数["降级项"])) ? 生效参数["降级项"] : [];
    var parts = [];
    // T-0639：降级项不是「功能没做完」，而是「设置已保存、界面不按它显示」。
    //   每条都给出用户看得见的影响；不再用「暂未落地」造成整个模块未完工的误判。
    // T-1796：工作步骤展示已真生效，移出本表；T-1797：性能与用量也已真生效，移出本表。
    //   表清空后未列出的项仍走下方兜底文案；默认降级项为空数组时本函数返回 ""。
    var 界面影响 = {};
    for (var i = 0; i < items.length; i++) {
      var it = String(items[i]);
      if (it === "语言") parts.push("英文文案未接入（降级项）");
      else if (it === "权限") parts.push("权限预设为自定义档，按默认档位回落（降级项）");
      else if (界面影响[it]) parts.push(it + "：该项设置已保存，界面" + 界面影响[it] + "（降级项）");
      else parts.push(it + "：该项设置已保存，但界面暂无效果（降级项）");
    }
    return parts.join("；");
  }

  // 应用函数：消费纯换算结果落到 DOM（纯函数不读 DOM，本函数不做换算）
  function applyEffective(eff) {
    if (!eff || typeof eff !== "object") return;
    var root = document.documentElement;
    var th = 主题属性(eff);
    root.setAttribute(th.属性, th.值);
    var fz = 字号变量(eff);
    if (fz && root.style && root.style.setProperty) root.style.setProperty(fz.变量, fz.值);
    var lt = 链接目标属性(eff);
    if (lt) root.setAttribute(lt.属性, lt.值);
    var lang = eff["语言"];
    if (lang === "zh" || lang === "en") root.setAttribute("data-lang", lang);
    // T-1796：工作步骤展示模式落到根元素属性（messages.js/tool-card.js 统一从这里读）
    var tv = 工作步骤展示属性(eff);
    root.setAttribute(tv.属性, tv.值);
    // 已渲染消息即时按新模式重应用（免刷新）；无 DOM 渲染模块时只落属性
    if (G.Messages && typeof G.Messages.applyTranscriptView === "function") {
      try { G.Messages.applyTranscriptView(tv.值); } catch (e) { /* 重应用失败不阻断设置应用 */ }
    }
    // T-1797：性能与用量展示模式落到根元素属性（app.js 统一从这里读）
    var pu = 性能与用量属性(eff);
    root.setAttribute(pu.属性, pu.值);
    // 已渲染的统计/用量展示即时重渲染（app.js 暴露的展示钩子；无钩子时由 renderStatusbar 兜底同步）
    if (G.LHPerformanceUsage && typeof G.LHPerformanceUsage.apply === "function") {
      try { G.LHPerformanceUsage.apply(pu.值); } catch (e) { /* 重应用失败不阻断设置应用 */ }
    }
    if (el.degrade) {
      var tip = 降级提示(eff);
      if (tip) { el.degrade.textContent = tip; el.degrade.hidden = false; }
      else { el.degrade.hidden = true; el.degrade.textContent = ""; }
    }
  }

  function 系统偏好() {
    try {
      if (typeof window.matchMedia === "function") {
        return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      }
    } catch (e) { /* 旧浏览器无 matchMedia → light */ }
    return "light";
  }

  function refreshEffective() {
    if (typeof fetch !== "function") return;
    var url = "/api/settings/effective" + 组装生效查询(系统偏好());
    return api("GET", url)
      .then(function (eff) { applyEffective(eff); })
      .then(null, function (e) {
        // /api/settings/effective 不可用 → 不报错、不白屏，跳过应用
        if (typeof console !== "undefined" && console.warn) {
          console.warn("[settings] 生效参数获取失败，跳过应用：" + ((e && e.message) || e));
        }
      });
  }

  // =====================================================================
  // R106-B：快捷键编辑器面板（R105 遗留 #3 收口，替换「宿主面未接入」提示）
  // 数据全走 C 线 GET/POST /api/shortcuts；保留/冲突规则权威在 D 线模块（src/快捷键.light），
  // 前端不重算——错误文案一律回显服务端返回的「错误」字段。
  // =====================================================================
  function countCustom(目录列表) {
    var n = 0;
    for (var i = 0; i < 目录列表.length; i++) {
      var r = 目录列表[i] || {};
      if (r["是否自定义"] === true || r["是否自定义"] === "真") n++;
    }
    return n;
  }

  function findScEntry(id) {
    var d = ST.scData;
    var list = d && Array.isArray(d["目录"]) ? d["目录"] : [];
    for (var i = 0; i < list.length; i++) {
      if (String(list[i] && list[i]["id"]) === String(id)) return list[i];
    }
    return null;
  }

  function scPlatform() {
    try {
      if (typeof navigator !== "undefined" && navigator.platform &&
          String(navigator.platform).indexOf("Mac") >= 0) return "macos";
    } catch (e) { /* 平台探测失败 → 非 mac */ }
    return "other";
  }

  function openShortcuts() {
    ST.scOpen = true;
    ST.scData = null;
    ST.scError = "";
    ST.scMsg = "";
    ST.scConfirmAll = false;
    ST.scRecId = null;
    renderShortcuts();
    loadShortcuts();
  }

  function closeShortcuts() {
    ST.scOpen = false;
    ST.scConfirmAll = false;
    ST.scRecId = null;
    stopKeyCapture();
    renderContent();
  }

  function loadShortcuts() {
    return api("GET", "/api/shortcuts")
      .then(function (d) {
        ST.scData = d;
        ST.scMsg = "";
        renderShortcuts();
      })
      .then(null, function (e) {
        // /api/shortcuts 不可用（404/503）→ 面板内明显提示并禁用录入，不静默、不白屏
        ST.scData = null;
        ST.scError = "快捷键服务不可用（" + ((e && e.status) || (e && e.message) || "网络错误") + "），面板只读";
        renderShortcuts();
      });
  }

  function postShortcuts(载荷) {
    return api("POST", "/api/shortcuts", 载荷)
      .then(function (res) {
        if (res && Array.isArray(res["目录"])) {
          if (ST.scData) ST.scData["目录"] = res["目录"];
          else ST.scData = { "目录": res["目录"], "文档": null };
          ST.scData["自定义计数"] = countCustom(ST.scData["目录"]);
        }
        ST.scMsg = (res && (res["状态"] === "ok")) ? "已保存" : "";
        ST.scConfirmAll = false;
        stopKeyCapture();
        ST.scRecId = null;
        renderShortcuts();
      })
      .then(null, function (e) {
        // 错误文案一律回显服务端返回的「错误」字段（400），前端不重算保留/冲突规则
        ST.scMsg = (e && e.message) ? e.message : "保存失败";
        ST.scConfirmAll = false;
        stopKeyCapture();
        ST.scRecId = null;
        renderShortcuts();
      });
  }

  // 录入：捕获期 keydown → 组装键串 → POST（Esc 取消录制，对齐上游 record-help）
  function startKeyCapture(命令id) {
    if (!ST.scData) return;
    ST.scRecId = 命令id;
    ST.scMsg = "";
    renderShortcuts();
    if (!HAS_DOM) return;
    stopKeyCapture();
    ST.scKeyHandler = function (e) {
      e.preventDefault();
      e.stopPropagation();
      if (e.key === "Escape") {
        stopKeyCapture();
        ST.scRecId = null;
        renderShortcuts();
        return;
      }
      var ks = 组装键串(e, scPlatform());
      if (!ks) return; // 仅修饰键按下 → 继续等待
      postShortcuts({ 命令: ST.scRecId, 键: ks });
    };
    document.addEventListener("keydown", ST.scKeyHandler, true);
  }

  function stopKeyCapture() {
    if (ST.scKeyHandler && HAS_DOM) {
      document.removeEventListener("keydown", ST.scKeyHandler, true);
    }
    ST.scKeyHandler = null;
  }

  // 纯函数：keydown 事件 → 键串（Mod/Ctrl/Alt/Shift + 键名），对齐 D 线键串层口径。
  // 主修饰键（mac=meta、其它=control）回显 Mod；其余修饰键按 control→alt→shift→meta 排列。
  function 组装键串(事件, 平台 = "other") {
    if (!事件 || !事件.key) return "";
    var MODS = { Shift: 1, Control: 1, Alt: 1, Meta: 1 };
    if (MODS[事件.key]) return ""; // 仅修饰键按下 → 不是有效键位
    var mac = (平台 === "macos");
    var phys = { control: !!事件.ctrlKey, alt: !!事件.altKey, shift: !!事件.shiftKey, meta: !!事件.metaKey };
    var primaryPhys = mac ? "meta" : "control";
    var disp = { control: "Ctrl", alt: "Alt", shift: "Shift", meta: "Meta" };
    var order = ["control", "alt", "shift", "meta"];
    var out = [];
    if (phys[primaryPhys]) out.push("Mod");
    for (var i = 0; i < order.length; i++) {
      var m = order[i];
      if (phys[m] && m !== primaryPhys) out.push(disp[m]);
    }
    var key = String(事件.key);
    if (key === " ") key = "Space";
    else if (key.length === 1) key = key.toUpperCase();
    out.push(key);
    return out.join("+");
  }

  // 纯函数：目录对象 → 面板 HTML（顶部自定义计数 + 按分组分节的行集）
  function 渲染快捷键目录(目录对象) {
    var list = null, count = null;
    if (Array.isArray(目录对象)) { list = 目录对象; }
    else if (目录对象 && typeof 目录对象 === "object") {
      list = Array.isArray(目录对象["目录"]) ? 目录对象["目录"] : null;
      count = 目录对象["自定义计数"];
    }
    if (!list) return '<div class="settings-note">暂无快捷键目录</div>';
    if (count === null || count === undefined) count = countCustom(list);
    var h = "";
    // 自定义计数文案（{count} 项已自定义；count=0 时不显示）
    if (count > 0) h += '<div class="settings-sc-count">' + esc(count) + " 项已自定义</div>";
    // 按分组分节（保持首现顺序：应用操作 / 消息输入 / 菜单与弹层 / 审批区域）
    var seen = [], groups = {};
    for (var i2 = 0; i2 < list.length; i2++) {
      var g = String((list[i2] && list[i2]["分组"]) || "其它");
      if (!groups[g]) { groups[g] = []; seen.push(g); }
      groups[g].push(list[i2]);
    }
    for (var j = 0; j < seen.length; j++) {
      h += '<div class="settings-sc-group" data-sc-group="' + esc(seen[j]) + '">' +
           '<div class="settings-sc-group-title">' + esc(seen[j]) + "</div>";
      var rows = groups[seen[j]];
      for (var k = 0; k < rows.length; k++) {
        var row = rows[k] || {};
        var custom = row["是否自定义"] === true || row["是否自定义"] === "真";
        var keyTxt = (row["当前键"] != null && row["当前键"] !== "") ? row["当前键"] : "暂无快捷键";
        h += '<div class="settings-sc-row' + (custom ? " is-custom" : "") +
             '" data-sc-id="' + esc(row["id"]) + '">' +
             '<span class="settings-sc-label">' + esc(row["标签"] != null ? row["标签"] : row["id"]) + "</span>" +
             '<span class="settings-sc-key">' + esc(keyTxt) + "</span>" +
             (custom
               ? '<span class="settings-sc-actions">' +
                 '<button type="button" class="settings-sc-btn" data-sc-act="remove">移除</button>' +
                 '<button type="button" class="settings-sc-btn" data-sc-act="reset">恢复默认</button></span>'
               : "") +
             "</div>";
      }
      h += "</div>";
    }
    return h;
  }

  function renderShortcuts() {
    if (!el.content) return;
    var h = '<div class="settings-sc-head">' +
      '<button type="button" class="settings-sc-back">‹ 返回设置</button>' +
      '<span class="settings-sc-title">快捷键</span>' +
      (ST.scData && !ST.scError
        ? '<button type="button" class="settings-sc-btn settings-sc-resetall">恢复全部默认</button>'
        : "") +
      "</div>";
    if (ST.scConfirmAll) {
      h += '<div class="settings-sc-confirm">恢复全部默认快捷键？' +
        '<button type="button" class="settings-sc-btn" data-sc-act="confirm-yes">确认恢复</button>' +
        '<button type="button" class="settings-sc-btn" data-sc-act="confirm-no">取消</button></div>';
    }
    if (ST.scError) {
      h += '<div class="settings-error-box">' + esc(ST.scError) + "</div>";
    } else if (!ST.scData) {
      h += '<div class="settings-loading">正在加载快捷键…</div>';
    } else {
      if (ST.scMsg) h += '<div class="settings-sc-msg">' + esc(ST.scMsg) + "</div>";
      if (ST.scRecId) {
        h += '<div class="settings-sc-recording">正在录制「' + esc(ST.scRecId) +
             "」：按下组合键（Esc 取消）</div>";
      }
      h += 渲染快捷键目录(ST.scData);
      h += '<div class="settings-sc-hint">浏览器可用组合：Mod+/、Mod+Shift+,、Mod+Shift+.。' +
           "Mod 在 Mac 上为 Command，其他系统为 Ctrl。</div>";
    }
    el.content.innerHTML = h;
  }

  function handleScClick(e) {
    var t = e.target;
    if (!t || !t.closest) return;
    if (t.closest(".settings-sc-back")) { closeShortcuts(); return; }
    if (t.closest(".settings-sc-resetall")) { ST.scConfirmAll = true; ST.scMsg = ""; renderShortcuts(); return; }
    var btn = t.closest(".settings-sc-btn");
    if (btn) {
      var act = btn.getAttribute("data-sc-act");
      if (act === "confirm-yes") { postShortcuts({ 重置: true }); return; }
      if (act === "confirm-no") { ST.scConfirmAll = false; renderShortcuts(); return; }
      if ((act === "remove" || act === "reset") && ST.scData) {
        var rowEl2 = btn.closest(".settings-sc-row");
        var id2 = rowEl2 ? rowEl2.getAttribute("data-sc-id") : "";
        // wire 契约（§2.3）只有 {"命令","键"} 与 {"重置":真}：单条恢复/移除用默认键串重提；
        // 命令行默认键为空串时服务端回 400，错误文案原样展示（契约缺口在汇报中登记）。
        var entry = findScEntry(id2);
        var 键串 = (entry && entry["默认键"]) ? entry["默认键"] : "";
        postShortcuts({ 命令: id2, 键: 键串 });
      }
      return;
    }
    var rowEl = t.closest(".settings-sc-row");
    if (rowEl && ST.scData) {
      var id = rowEl.getAttribute("data-sc-id");
      if (id) startKeyCapture(id);
    }
  }

  // ---------- 导出（含纯渲染函数，供本地 mock 断言） ----------
  var exported = {
    open: open,
    close: close,
    load: load,
    escapeHtml: esc,
    tabsOf: tabsOf,
    renderNavHtml: renderNavHtml,
    renderRowHtml: renderRowHtml,
    renderRowsHtml: renderRowsHtml,
    renderControlHtml: renderControlHtml,
    renderGeneralHtml: renderGeneralHtml,
    renderModelHtml: renderModelHtml,
    renderPluginsHtml: renderPluginsHtml,
    renderAgentsHtml: renderAgentsHtml,
    renderContentHtml: renderContentHtml,
    confirmHtml: confirmHtml,
    ICONS: ICONS,
    CONFIRM_TEXT: CONFIRM_TEXT,
    _state: ST,
    // 下划线：内部实现，仅用于本地 mock 自测（真实运行不依赖）
    _api: api,
    _applyChange: applyChange,
    _save: save
  };
  G.LightSettings = exported;

  // R106-B：纯换算函数导出点（.scratch/r106b_assert.mjs 驱动用）
  // R107-D：三页纯渲染函数导出点（.scratch/r106b_assert.mjs R107 段驱动用）
  G.SettingsApply = {
    组装生效查询: 组装生效查询,
    主题属性: 主题属性,
    字号变量: 字号变量,
    链接目标属性: 链接目标属性,
    归一化工作步骤展示: 归一化工作步骤展示,
    工作步骤展示属性: 工作步骤展示属性,
    当前工作步骤展示: 当前工作步骤展示,
    归一化性能与用量: 归一化性能与用量,
    性能与用量属性: 性能与用量属性,
    当前性能与用量: 当前性能与用量,
    降级提示: 降级提示,
    // T-1796：直接驱动 applyEffective（node 判据用：消费 工作步骤展示 → 根元素属性 → 通知 Messages）
    应用生效: applyEffective,
    组装键串: 组装键串,
    渲染快捷键目录: 渲染快捷键目录,
    // 三页渲染（消费 A/B/C 线契约形状；status ∈ ok|loading|unavailable）
    渲染模型页: renderModelHtml,
    渲染插件页: renderPluginsHtml,
    渲染预设页: renderAgentsHtml,
    // R108-G：多 provider + 发现（消费 D 线契约）
    渲染提供商页: 渲染提供商页,
    渲染提供商行: 渲染提供商行,
    渲染添加表单: 渲染添加表单,
    渲染候选弹窗: 渲染候选弹窗,
    校验路由: 校验路由,
    组装提供商载荷: 组装提供商载荷,
    // T-1162：本地模拟模型预设（只读纯函数，供 node 判据驱动）
    模拟模型预设: 取模拟模型预设,
    解析模型列表: 解析模型列表,
    模型页提供商行: 模型页提供商行,
    提供商模型行: 提供商模型行,
    // T-1346：真实点击分派入口（供 node 判据驱动 renderModelHtml → 点击 → DELETE）
    点击分派: onContentClick
  };

  // R108-G：C / F 线纯渲染导出点（.scratch/r108g_assert.mjs 驱动用）
  G.SettingsPanels = {
    渲染引导: 渲染引导,
    渲染引导步: 渲染引导步,
    渲染插件面板: 渲染插件面板,
    渲染插件卡: 渲染插件卡,
    渲染插件组: 渲染插件组,
    组件计数文案: 组件计数文案,
    只读原因文案: 只读原因文案,
    相位文案: 相位文案
  };

  // ---------- 入口按钮自绑定 ----------
  function autoInit() {
    if (!HAS_DOM) return;
    var entry = document.getElementById("app-settings-btn");
    if (entry) entry.addEventListener("click", open);
    // R108-G：侧栏「插件」入口 → 只读插件面板浮层
    var pluginEntry = document.getElementById("app-plugin-btn");
    if (pluginEntry) pluginEntry.addEventListener("click", openPluginPanel);
    refreshEffective(); // R106-B：页面加载即应用一次（刷新后保存值直接生效；端点不可用则跳过）
    // R108-G：首访引导浮层（首次进入页面即显示；数据来自 C 线端点，独立于设置对话框）
    if (ST.loading === false) {
      loadPageOnboarding();
    }
  }

  function loadPageOnboarding() {
    if (typeof fetch !== "function") return; // 无 fetch 环境（本地 mock 沙箱）不发起请求
    api("GET", "/api/settings/onboarding")
      .then(function (d) {
        if (d && typeof d === "object" && !Array.isArray(d)) ST.onboarding = d;
        renderPageOnboarding();
      })
      .then(null, function () {
        ST.onboarding = null;
        renderPageOnboarding();
      });
  }

  if (HAS_DOM) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", autoInit);
    else autoInit();
  }
})();
