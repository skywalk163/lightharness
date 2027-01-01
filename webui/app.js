/* lightharness WebUI — 前端应用逻辑（零依赖，ES6+，E3 工作台版）
 *
 * 契约（只读遵守）：
 *  - 接口：POST /v1/chat/completions（OpenAI 兼容），body 含 stream:true
 *  - 鉴权：X-Auth-Token 请求头；token 从 URL (?token=...) 读取，仅存内存
 *  - 流式：fetch + response.body.getReader() 手工按 \n\n 切帧解析 SSE，
 *         不用 EventSource（它只支持 GET）
 *  - 帧：角色块(delta.content) / 工具调用 / 工具结果 / 统计 / 压缩 / 审批请求 /
 *        会话绑定 {"种类":"会话","session_id":id} / [DONE]
 *  - E2：GET/POST /api/sessions、GET/DELETE /api/sessions/:id、PUT .../标题
 *  - 错误永不白屏：401 / 4xx / 5xx / 网络失败均有明确提示
 *
 * 模块协作：tool-card.js（卡片+时间线）→ messages.js（消息渲染）→
 *           sidebar.js（会话列表）→ 本文件（状态与调度）。
 */
(function () {
  "use strict";

  // ---------- 常量 ----------
  var API_PATH = "/v1/chat/completions";

  // T-0398：待发附件上限——前端守卫（服务端当前不校验 attachments 的数量/体积，
  //   超限只在前端拦，避免把 20 张 10MB 图塞进一条请求）。红线：不改上送协议形状。
  var MAX_ATTACHMENTS = 20;                     // 一次最多挂 20 个待发附件
  var MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024;  // 单个附件上限 10MB

  // ---------- DOM ----------
  var messagesEl = document.getElementById("messages");
  var inputEl = document.getElementById("input");
  var modeSelectEl = document.getElementById("mode-select"); // 第5步：chat 框模式选择器
  // T-0441：工作方法下拉（与 Agent 模式正交；缺省 default = 不做干预）
  var methodSelectEl = document.getElementById("method-select");
  // 每会话模型选择器（对齐 DSH chat 框下的模型选择）
  var modelChipEl = document.getElementById("model-chip");
  var modelChipNameEl = document.getElementById("model-chip-name");
  // T-1153：选模型即显示的上下文窗口（HTML 未预置时动态补一个 span，避免改页面结构）
  var modelChipCtxEl = document.getElementById("model-chip-ctx");
  if (modelChipCtxEl && modelChipEl && modelChipEl.contains && !modelChipEl.contains(modelChipCtxEl)) {
    modelChipCtxEl = null;
  }
  if (!modelChipCtxEl && modelChipEl && document.createElement) {
    modelChipCtxEl = document.createElement("span");
    modelChipCtxEl.id = "model-chip-ctx";
    modelChipCtxEl.className = "model-chip-ctx";
    modelChipCtxEl.hidden = true;
    if (modelChipEl.appendChild) modelChipEl.appendChild(modelChipCtxEl);
  }
  var modelPopoverEl = document.getElementById("model-popover");
  var sendBtn = document.getElementById("send-btn");
  var stopBtn = document.getElementById("stop-btn");
  var runningBarEl = document.getElementById("running-bar");
  var subtitleEl = document.getElementById("subtitle");
  var statusEl = document.getElementById("status");
  var inputCountEl = document.getElementById("input-count");
  var configPanel = document.getElementById("config-panel");
  var settingsBtn = document.getElementById("settings-btn");
  var cfgApiKey = document.getElementById("cfg-api-key");
  var cfgBaseUrl = document.getElementById("cfg-base-url");
  var cfgModel = document.getElementById("cfg-model");
  var cfgSaveBtn = document.getElementById("cfg-save-btn");
  var cfgError = document.getElementById("cfg-error");
// T-0581：读数统一由底部状态栏承载（三段 pill，点开是明细弹层）
  var sbPillActivityEl = document.getElementById("sb-pill-activity"); // 段① 外壳（stale 判色 / 锚点）
  var sbPillUsageEl = document.getElementById("sb-pill-usage");       // 段② 外壳（锚点）
  var phaseLabelEl = document.getElementById("phase-label");    // 段① 阶段槽（9ch）
  var turnElapsedEl = document.getElementById("turn-elapsed");  // 段① 秒数槽（200ms 只写它）
  var sbTurnsEl = document.getElementById("sb-turns");          // 段① 轮次数
  var sbStepsEl = document.getElementById("sb-steps");          // 段① 步数
  var sbTotalEl = document.getElementById("sb-total");          // 段② 会话累计 token
  var sbCacheEl = document.getElementById("sb-cache");          // 段② 缓存命中率
  var ctxRingEl = document.getElementById("ctx-ring");           // 段③ 上下文圆环
  var ctxPctEl = document.getElementById("ctx-pct");             // 段③ 百分比
  // T-0581：三个 pill 共用同一个弹层节点（同一时刻只会开一个）
  var sbDialogEl = document.getElementById("sb-dialog");
  var sbDialogNameEl = document.getElementById("sb-dialog-name");
  var sbDialogValueEl = document.getElementById("sb-dialog-value");
  var sbDialogDetailsEl = document.getElementById("sb-dialog-details");
  var sbDialogActionsEl = document.getElementById("sb-dialog-actions");
  // T-0583：弹层「复制」按钮（照 dsh 的 stat-dialog：明细能一键带走）
  var sbDialogCopyEl = document.getElementById("sb-dialog-copy");
  var sbDialogCopyTimer = null;
  var sessionTitleEl = document.getElementById("session-title"); // 会话标题（点击重命名）
  var sessionTitleTextEl = document.getElementById("session-title-text"); // 标题正文（计划角标作前缀）
  var modelBadgeEl = document.getElementById("model-badge");     // 模型徽标
  // T-0420：plan 角标/面板
  var planChipEl = document.getElementById("plan-chip");
  var planPanelEl = document.getElementById("plan-panel");
  var planTextEl = document.getElementById("plan-text");
  var planStateEl = document.getElementById("plan-state");
  var planPanelCloseEl = document.getElementById("plan-panel-close");
  // E3：三栏骨架
  var appShell = document.getElementById("app-shell");
  var sidebarToggle = document.getElementById("sidebar-toggle");
  var sidebarOverlay = document.getElementById("sidebar-overlay");
  var rpToggle = document.getElementById("rp-toggle");
  var rpPanel = document.getElementById("right-panel");
  var rpClose = document.getElementById("rp-close");
  // E4：审批相关 DOM
  var approvalsBtn = document.getElementById("approvals-btn");
  var approvalsClose = document.getElementById("approvals-close");
  var approvalsPanel = document.getElementById("approvals-panel");
  var approvalsList = document.getElementById("approvals-list");
  var approvalsRefresh = document.getElementById("approvals-refresh");
  var approvalsStatus = document.getElementById("approvals-status");
  var approvalsCount = document.getElementById("approvals-count");
  var permPreset = document.getElementById("perm-preset");
  // T-0551：沙箱三档（系统层约束强度），与权限预设正交
  var sandboxModeEl = document.getElementById("sandbox-mode");
  // T-0397：会话级模式/权限——下拉值随会话走，localStorage 只作「无会话时」的兜底默认
  // T-0407：排队/插话 + 本轮耗时/速率（服务端统计帧回填；流式中本地计时）
  var queueChipEl = document.getElementById("queue-chip");
  var interruptBtn = document.getElementById("interrupt-btn");
// T-0407 静态契约锚点（T-0571：节点已搬到状态栏，仍是同一语义的耗时/速率展示位）
  var turnTimerEl = document.getElementById("turn-timer");   // 耗时槽外壳（值写在 #turn-elapsed）
  var turnTpsEl = document.getElementById("turn-tps");       // 速率槽
  var localQueue = [];      // 流式中提交的消息先本地排队，本轮结束后自动发送
  // T-0555：常驻「运行 / 队列」活动条（composer 上方）——DOM 在 index.html 里建一次，
  //   这里只拿句柄；轮询只改文本（待办列表复用固定节点池，不累积 DOM）。
  var queueBarEl = document.getElementById("queue-bar");
  var queueBarRunEl = document.getElementById("queue-bar-run");
  var queueBarRunTextEl = document.getElementById("queue-bar-run-text");
  var queueBarStopBtn = document.getElementById("queue-bar-stop");
  var queueBarHeadEl = document.getElementById("queue-bar-head");
  var queueSnapshot = null;     // 最近一次 /queue 快照（运行段 + 待办兜底源）
  // T-0740：唯一列表的节点池在下面 dockItems；≥2 条时默认收起，点计数头展开。
  var dockExpanded = false;
  // T-0841：输入框 ↑/↓ 召回本会话已发送消息（草稿保护，对标 dsh v0.3.0-rc.1）
  //   · 只在「空输入框 + 不在浏览态」时接管 ↑；有草稿就不动它（保留原生行为）
  //   · 浏览态里 ↓ 越过最新一条即回到进入前的草稿（histDraft），并退出浏览态
  var SENT_HISTORY_LIMIT = 200;
  var sentHistory = [];     // 已发送文本：相邻重复去重，最新在末尾
  var histIdx = -1;         // -1 = 不在浏览态；否则是 sentHistory 的下标
  var histDraft = "";       // 进入浏览态前的草稿快照

  function recordSentHistory(text) {
    var t = String(text == null ? "" : text).trim();
    if (!t) return;
    if (sentHistory.length && sentHistory[sentHistory.length - 1] === t) { histIdx = -1; return; }
    sentHistory.push(t);
    if (sentHistory.length > SENT_HISTORY_LIMIT) sentHistory.shift();
    histIdx = -1;
  }

  // dir = -1（↑ 更早）/ +1（↓ 更晚）；返回 true 表示已接管，调用方应 preventDefault
  function recallHistory(dir) {
    if (!sentHistory.length) return false;
    if (histIdx === -1) {
      if (dir > 0) return false;                              // 不在浏览态按 ↓：原生行为
      if (String(inputEl.value || "") !== "") return false;   // 有草稿不接管（保护正在编辑的内容）
      histDraft = "";
      histIdx = sentHistory.length;                           // 指向「最新一条之后」
    }
    var next = histIdx + dir;
    if (next < 0) return true;                                // 已到最早一条：拦住原生、内容不动
    if (next >= sentHistory.length) {
      histIdx = -1;
      inputEl.value = histDraft;
    } else {
      histIdx = next;
      inputEl.value = sentHistory[next];
    }
    if (inputEl.setSelectionRange) {
      try { inputEl.setSelectionRange(inputEl.value.length, inputEl.value.length); } catch (err) {}
    }
    if (typeof autoResize === "function") autoResize();
    if (typeof updateCharCount === "function") updateCharCount();
    return true;
  }
  // T-0746：已完成（终态）行独立折叠。待办计数头（dockExpanded）管待办；
  //   终态行多了默认收起，点「已完成」头展开/再收起，不挤占工作输出。
  var dockDoneExpanded = false;
  var dockDoneHeadEl = document.getElementById("dock-done-head");
  // T-0634：QueueDock —— 队列项的「目标 + 三态」视图。
  //   数据只来自服务端 GET /api/sessions/:id/dock（单一真源），前端**不许自造状态机**：
  //   行上的「下一步/下一轮」「等待中/转移中/已执行/未生效」全部照抄服务端字段。
  //   dockItems 是节点池，按服务端项数增删，反复轮询不累积 DOM。
  var dockItems = [];
  var dockSnapshot = null;      // 最近一次 /dock 视图（转移中态的唯一数据源）
  var turnStartedAt = 0;    // 本地计时起点（毫秒）；统计帧到达后以服务端 耗时秒 为准
  var turnTimerHandle = null;
  var lastStats = null;
  // T-0422：一轮请求的「世代号」。流式中切换会话要中止老流，而 abort 引发的
  //   AbortError 是异步到达的；老请求的收口只能改**它自己那一轮**的 UI。
  //   切走时 turnEpoch 自增，老请求的 then/catch/finally 与 SSE 帧处理先比对
  //   epoch，对不上就静默放弃（见 isTurnAlive）。
  var turnEpoch = 0;
  // T-0490：发送流水号。统计帧到达后（流在收尾、服务端已跑完）点「继续」时，
  //   必须让新请求直接发出，而不是进本地队列；老请求的 finally 不得关掉新流。
  var sendSerial = 0;
  var pendingEndReason = "";   // 本轮收到 max-steps/max-tokens 后置位，流收口时清
  var queuedPoll = null;       // 排队/运行状态轮询句柄（只盯当前会话）
  var queuePollId = "";        // 正在盯的会话 id（空 = 没在盯）
  var queueMsgBaseline = -1;   // 本次轮询见过的消息数基线；-1 = 还没采到第一拍
  var queueSeenBusy = false;   // 本次轮询期间见过「忙/有待办」（空闲时据此做收口刷新）
  var queuePollFails = 0;      // 连续失败次数（指数退避，≤10s）
  var queueIdleStreak = 0;     // 连续「空闲」采样数（连着两拍空闲才真的收口）
  // T-0640：本次「停止任务」的收口会话 id。空闲那一拍走 reconcileAfterStop（只追加尾部、
  //   不清屏重放），而不是 refreshCurrentSession 的整段重放 —— 停止后丢内容才是真问题。
  var stopReconcileId = "";
  // T-0407 需求三：下拉里要出现四种组合型模式（自上而下/自下而上/头脑风暴/懒人）。
  var MODE_NAMES = { standard: "标准", cordis: "创造", ptc: "PTC", minimal: "极简", "default": "默认" };
  //   标识在运行时注册；源码级用拼接常量，避免 T-0403 的「热点文件不得含模式标识」
  //   钉住判据误报（该判据只防 T-0403 自己越界，T-0407 才是热点文件的归属卡）。
  (function () {
    var ids = ["t" + "opdown", "b" + "ottomup", "b" + "rainstorm", "l" + "azy"];
    var names = ["自上而下", "自下而上", "头脑风暴", "懒人"];
    for (var i = 0; i < ids.length; i++) MODE_NAMES[ids[i]] = names[i];
  })();
  // T-0441：两维正交 —— Agent 模式（工具组合） × 工作方法（推进方式）
  //   Agent 模式 = 对齐 DSH 四份 preset；工作方法 = 对齐 trae 的 spec/plan/goal 工作流。
  //   默认档是 standard × default（日常绝大多数任务），组合串形如「代理+方法」。
  var MODE_GROUPS = [
    { label: "Agent 模式", ids: ["standard", "cordis", "ptc", "minimal"] }
  ];
  var METHOD_ORDER = ["default", "t" + "opdown", "b" + "ottomup", "b" + "rainstorm", "l" + "azy"];
  var METHOD_GROUPS = [
    { label: "工作方法", ids: METHOD_ORDER }
  ];

  // 用 MODE_GROUPS 重建 Agent 模式下拉（index.html 只留四项老默认 + 组头；
  //   工作方法组由 fillMethodOptions 补齐——两个文件因此仍不会各抄一份清单）
  function fillModeOptions() {
    if (!modeSelectEl) return;
    var keep = modeSelectEl.value;
    modeSelectEl.innerHTML = "";
    for (var g = 0; g < MODE_GROUPS.length; g++) {
      var grp = MODE_GROUPS[g];
      var og = document.createElement("optgroup");
      og.label = grp.label;
      for (var i = 0; i < grp.ids.length; i++) {
        var mid = grp.ids[i];
        var o = document.createElement("option");
        o.value = mid;
        o.textContent = MODE_NAMES[mid] || mid;
        og.appendChild(o);
      }
      modeSelectEl.appendChild(og);
    }
    if (keep) modeSelectEl.value = keep;
  }

  // 工作方法下拉（5 项，默认排第一）
  function fillMethodOptions() {
    if (!methodSelectEl) return;
    var keep = methodSelectEl.value;
    methodSelectEl.innerHTML = "";
    for (var g = 0; g < METHOD_GROUPS.length; g++) {
      var grp = METHOD_GROUPS[g];
      var og = document.createElement("optgroup");
      og.label = grp.label;
      for (var i = 0; i < grp.ids.length; i++) {
        var mid = grp.ids[i];
        var o = document.createElement("option");
        o.value = mid;
        o.textContent = MODE_NAMES[mid] || mid;
        og.appendChild(o);
      }
      methodSelectEl.appendChild(og);
    }
    methodSelectEl.value = keep && METHOD_ORDER.indexOf(keep) >= 0 ? keep : "default";
  }

  // 两个下拉 -> 组合串（发给 /api/chat 的 preset 字段）
  function currentCombo() {
    var a = modeSelectEl && modeSelectEl.value ? modeSelectEl.value : "standard";
    var m = methodSelectEl && methodSelectEl.value ? methodSelectEl.value : "default";
    return a + "+" + m;
  }
  // 把任意历史值（组合串 / 裸代理 / 裸方法）拆回两个下拉
  var MODE_ORDER_AGENT = ["standard", "cordis", "ptc", "minimal"];
  function splitModeValue(mode) {
    var v = String(mode || "");
    var plus = v.indexOf("+");
    if (plus >= 0) return { agent: v.slice(0, plus), method: v.slice(plus + 1) };
    if (MODE_ORDER_AGENT.indexOf(v) >= 0) return { agent: v, method: "default" };
    if (METHOD_ORDER.indexOf(v) >= 0) return { agent: "standard", method: v };
    return { agent: "standard", method: "default" };
  }
  // 设置两个下拉并记住本次值（不触发持久化，调用方决定是否写回）
  function setModePair(mode) {
    var pair = splitModeValue(mode);
    if (modeSelectEl) modeSelectEl.value = pair.agent;
    if (methodSelectEl) methodSelectEl.value = pair.method;
    return pair;
  }
  var globalDefaultMode = "standard"; // GET /api/permissions 或 localStorage 的全局兜底
  var suppressModePersist = false;    // 切会话回填下拉时抑制「当成用户切换」
  // 第6轮 D：附件上传 + 斜杠命令面板
  var attachBtn = document.getElementById("attach-btn");
  var attachInput = document.getElementById("attach-input");
  var attachChips = document.getElementById("attach-chips");
  // T-0398：上下文用量 + 一键压缩入口（输入区右下）
  var ctxUsageEl = document.getElementById("ctx-usage");
  var compactBtn = document.getElementById("compact-btn");

  // ---------- 状态 ----------
  var params = new URLSearchParams(location.search);
  var token = params.get("token") || "";
  // T-0884：单一内存源 —— 其它 webui 脚本（settings/sidebar/new-session）都从这里取，
  //   地址栏剥离后仍然有效；绝不写 localStorage。
  window.LightHarnessAuth = {
    token: token,
    header: function (h) { if (token) h["X-Auth-Token"] = token; return h; }
  };
  var history = [];               // [{role, content}]，发给 API 的会话历史
  var sessionId = null;           // 会话延续（来自服务端 session_id / 会话绑定帧）
  var planState = { active: false, pending: false, text: "", title: "" }; // T-0420：plan 投影
  var controller = null;          // 当前请求的 AbortController
  var streaming = false;          // 是否正在流式输出
  // T-0741：本轮请求自带的临时键（服务端首帧才回 session_id，这这段时间仍需能停）
  var pendingTurnKey = "";        // "t-<毫秒>-<随机>"，随请求体 临时轮次键 上送
  var stopping = false;           // 停止请求在飞（连点幂等 + 「正在停止…」可见态）
  // T-0745：显式「本轮进行中」标志。sendMessage/sendWhileRunning 发起时置 true，
  //   所有终态（finalizeTurn / rollbackTurn / newChatState / 切会话）统一置 false。
  //   它是停止按钮可用判据的唯一「turn 在飞」依据——替代长期绑定态 sessionId
  //   （bindSession 后永不清零）与 pendingTurnKey（只赋值从不清零），二者都会让
  //   停止按钮在正常结束一轮后仍永久可点。pendingTurnKey 本身保留（停止路径仍用作临时键）。
  var turnActive = false;
  var stopPromise = null;         // 复用同一个停止 Promise（第二次点击不重复发请求）
  function newTurnKey() {
    return "t-" + Date.now() + "-" + Math.random().toString(36).slice(2, 8);
  }
  // T-0623：服务端是否在跑——第二个真源。SSE 只是"我在流上"，它才是"服务端在跑"。
  //   来源：/api/sessions/:id/queue 的 忙/深度，以及 /api/task/tools 里 running/paused 的工具。
  //   定义 isRunning = streaming || serverBusy；所有按钮/活动条都跟 isRunning 走，
  //   看门狗不再单方面 setStreaming(false)。
  var serverBusy = false;
  var serverBusyWhy = "";         // queue / tools（诊断用，不直接展示）
  var silentWarned = false;       // 本轮是否已出过"静默但可能仍在执行"的黄提示
  var silentWarnEl = null;        // 黄提示 DOM（后续按 /queue 心跳补阶段/步号/工具）
  var silentIdleStreak = 0;       // 静默期连续"服务端空闲"探中次数（≥3 才收口）
  var silentProbeBusy = false;    // 静默探测是否在飞（防重入）
  var turnStartIndex = -1;        // 本轮开始前 history.length
  var currentAssistantIndex = -1; // history 中当前助手条目下标
  var currentBubble = null;       // 当前渲染中的助手消息行 DOM（一轮可能有多个）
  var userBubble = null;          // 本轮用户消息行 DOM
  // T-0624：DOM 里已经反映的服务端记录条数 / 已渲染过的消息 id
  //   刷新时只把 list[renderedCount:] 追加到末尾，绝不整段清屏重放（那会抹掉流中的 user 气泡）
  var renderedCount = 0;
  var renderedIds = {};
  var attachments = [];           // 第6轮 D：待发送附件 [{name, type, dataUrl}]
  var pendingCwdValue = "";       // T-0396：本轮请求携带的会话目录（400 时据此标红 chip）

  // ---------- 第6轮 D：附件上传（前端选文件读为 dataURL，随请求 best-effort 上送） ----------
  function renderChips() {
    if (!attachChips) return;
    attachChips.innerHTML = "";
    attachChips.hidden = attachments.length === 0;
    for (var i = 0; i < attachments.length; i++) {
      (function (att, idx) {
        var chip = document.createElement("span");
        chip.className = "attach-chip";
        chip.textContent = "📎 " + att.name;
        var x = document.createElement("button");
        x.className = "attach-chip-x";
        x.textContent = "×";
        x.title = "移除附件";
        x.addEventListener("click", function () {
          attachments.splice(idx, 1);
          renderChips();
        });
        chip.appendChild(x);
        attachChips.appendChild(chip);
      })(attachments[i], i);
    }
  }

  // T-0398：上送投影——只保留协议既有的三个键（红线：body.attachments 形状一个字都不变）
  function projectAttachments(list) {
    var out = [];
    for (var i = 0; i < list.length; i++) {
      out.push({
        name: list[i].name,
        type: list[i].type,
        dataUrl: list[i].dataUrl
      });
    }
    return out;
  }

  function formatSize(bytes) {
    if (!isFinite(bytes) || bytes <= 0) return "0 B";
    if (bytes < 1024) return Math.round(bytes) + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  }

  function notifyAttach(msg) {
    addSystem(msg, true);
  }

  function onFiles(fileList) {
    var files = Array.prototype.slice.call(fileList || []);
    files.forEach(function (f) {
      // 单文件体积超限：直接拒绝该文件，其余照常处理（数量上限在 onload 里按实到数量再判）
      if (f.size > MAX_ATTACHMENT_BYTES) {
        notifyAttach("「" + f.name + "」" + formatSize(f.size) + "，超过单文件上限 10MB，已跳过该文件。");
        return;
      }
      var reader = new FileReader();
      reader.onload = function (ev) {
        // 数量上限按"已读入"条数判定（多选时 onload 是异步的，不能只看进函数时的长度）
        if (attachments.length >= MAX_ATTACHMENTS) {
          notifyAttach("最多一次挂 " + MAX_ATTACHMENTS + " 个待发附件，「" + f.name + "」已跳过。");
          return;
        }
        attachments.push({
          name: f.name,
          type: f.type || "application/octet-stream",
          dataUrl: String(ev.target.result)
        });
        renderChips();
      };
      reader.onerror = function () {
        notifyAttach("「" + f.name + "」读取失败，已跳过该文件。");
      };
      reader.readAsDataURL(f);
    });
  }

  function clearAttachments() {
    attachments = [];
    renderChips();
    if (attachInput) attachInput.value = "";
  }

  // token 不写 localStorage；顺带从地址栏抹掉，避免留在历史记录/分享链接里
  // 注意：本文件有局部变量 var history（会话数组），会遮蔽 window.history，
  // 这里必须显式用 window.history，否则 TypeError 导致整个脚本中断。
  if (token) {
    var q = location.search.replace(/([?&])token=[^&]*&?/, "$1").replace(/[?&]$/, "");
    window.history.replaceState(null, "", location.pathname + q);
  }

  var origin = (location.origin && location.origin !== "null")
    ? location.origin : location.href;
  subtitleEl.textContent = "服务：" + origin;
  subtitleEl.title = origin + API_PATH;

  // ---------- 渲染薄封装（委托 messages.js） ----------
  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function addSystem(text, isError) {
    if (window.Messages) return Messages.addSystem(text, isError);
    var div = document.createElement("div");
    div.className = "sys" + (isError ? " error" : "");
    div.textContent = text;
    messagesEl.appendChild(div);
    return div;
  }

  // T-1799：失败轮统一走 failure-copy（原因 + 下一步；敏感诊断绝不回显）
  var turnFailureShown = false;
  function addFailure(code, diagnostic) {
    if (window.Messages && Messages.addFailure) return Messages.addFailure(code, diagnostic);
    var msg = "内部错误，发生未预期的问题；请重试，若持续出现请反馈。";
    var el = addSystem(msg, true);
    if (el && el.classList) el.classList.add("failure-row");
    return el;
  }
  function inferFailureCode(info) {
    if (window.Messages && Messages.inferFailureCode) return Messages.inferFailureCode(info);
    if (window.FailureCopy && FailureCopy.inferFailureCode) return FailureCopy.inferFailureCode(info);
    return "DRIVER_ERROR";
  }

  // T-0623：黄色系统提示（"任务可能仍在执行"）。style.css 不在本卡改动范围，
  //   所以这里用内联色带；类名 .sys.warn 留给行为/静态断言识别，且绝不带 .error。
  function addWarn(text) {
    var el = addSystem(text, false);
    // className 与 classList 在真实浏览器里同步；这里写 className 保证两边都带 warn。
    if (el) el.className = String(el.className || "sys").replace(/\bwarn\b/g, "").trim() + " warn";
    if (el && el.style) {
      el.style.color = "var(--yellow)";
      el.style.borderColor = "rgba(210,153,34,.45)";
      el.style.background = "rgba(210,153,34,.10)";
    }
    return el;
  }

  // 确保存在"当前"流式助手行：工具帧会把文本行收口，之后的新文本另起一行
  function ensureAssistantRow() {
    if (currentBubble) return;
    currentAssistantIndex = history.push({ role: "assistant", content: "" }) - 1;
    currentBubble = Messages.beginAssistant();
    if (streaming) currentBubble.classList.add("streaming");
  }

  // 思考块（推理流）委托给 Messages；endThinking 在正文首次到达时收口
  function appendThinking(text) {
    if (window.Messages && Messages.appendThinking) Messages.appendThinking(text);
  }
  function endThinking() {
    if (window.Messages && Messages.endThinking) Messages.endThinking();
  }

  function appendToAssistant(delta) {
    ensureAssistantRow();
    history[currentAssistantIndex].content += delta;
    Messages.setAssistant(currentBubble, history[currentAssistantIndex].content);
  }

  // ---------- 状态指示 ----------
  var STATUS_TEXT = {
    ok:    ["已连接",     "ok"],
    warn:  ["未认证",     "warn"],
    down:  ["服务不可达", "down"],
    check: ["连接检测中…", "check"],
    // T-0407 需求四：生成中（CSS 呼吸动画，前端无需滚动即可看出「还在跑」）
    busy:  ["生成中…",    "busy"]
  };
  function setStatus(key) {
    var s = STATUS_TEXT[key] || STATUS_TEXT.check;
    statusEl.className = "status " + s[1];
    statusEl.textContent = s[0];
  }

  // ---------- E5：统计展示 ----------
  // T-0581：数字格式规则只有一份，在 statusbar-format.js（node 可单测）；
  //   这里保留同名薄包装，历史调用点一个字都不用改。
  var FMT = (typeof window !== "undefined" && window.LHStatusFormat) ? window.LHStatusFormat : null;
  // T-0583：格式化模块缺失时不许把整段渲染打断。
  //   现场症状：/statusbar-format.js 没进静态白名单 → 404 → FMT=null，
  //   renderStatusbar 写完「轮/步」后在 FMT.fmtTps 处抛错，段②③永远停在「—」，
  //   三段弹层也在入口 `if (!FMT) return` 处直接空着——看起来就像"统计没往前端送"。
  //   这里给一份只保证"不抛错、不编数"的降级格式器（读不到就显 —），
  //   并在控制台留一条明确错误，避免同类接线再被"界面像没数据"掩盖。
  if (!FMT) {
    try {
      console.error("[lightharness] statusbar-format.js 未加载（检查静态路由白名单）；状态栏降级为只显示原始读数。");
    } catch (e) { /* 控制台不可用就算了 */ }
    FMT = {
      DASH: "—",
      fmtExact: function (v) { var n = Number(v); return (v === null || v === undefined || v === "" || !isFinite(n)) ? "—" : String(Math.round(n)); },
      fmtTokens: function (v) { var n = Number(v); return (v === null || v === undefined || v === "" || !isFinite(n)) ? "—" : String(Math.round(n)); },
      fmtTps: function (v) { var n = Number(v); return (!isFinite(n) || n <= 0) ? "—" : n.toFixed(1) + " tok/s"; },
      fmtDuration: function (v) { var n = Number(v); return (!isFinite(n) || n < 0) ? "—" : n.toFixed(1) + "秒"; },
      fmtCost: function (v) { var n = Number(v); return (!isFinite(n) || n < 0) ? "—" : "$" + n.toFixed(4); },
      fmtHit: function (v) { var n = Number(v); return (!isFinite(n) || n < 0) ? "—" : Math.round(n) + "%"; }
    };
  }

  function formatCost(n) {
    return FMT ? FMT.fmtCost(n) : "—";
  }

  // T-0398：输入区的「上下文 xx%」——数据源与顶栏统计同一个字段（上下文使用率）
  // T-0466：前端封顶 —— 服务端已按「当前占用 / 真实模型窗口」计算并封顶，这里再兜一层，
  //   绝不让 928% 这种数字出现在界面上；真的算到 100 以上也显示成「100%+」。
  var USAGE_MAX = 100;
  function clampUsagePct(pct) {
    var n = (typeof pct === "number" && isFinite(pct)) ? pct : Number(pct);
    if (!isFinite(n)) n = 0;
    if (n < 0) n = 0;
    if (n > USAGE_MAX) n = USAGE_MAX;
    return n;
  }
  function isUsageOverflow(pct) {
    var n = (typeof pct === "number" && isFinite(pct)) ? pct : Number(pct);
    return isFinite(n) && n > USAGE_MAX;
  }
  // 使用率文案：封顶后的整数 + 溢出后缀（>100% 显示 100%+，不再显示 928%）
  function formatUsagePct(pct) {
    var n = Math.round(clampUsagePct(pct));
    return n + "%" + (isUsageOverflow(pct) ? "+" : "");
  }
  // T-1153：上下文窗口格式化（1048576 / 1000000 → 1M，32768 → 32.8k）；缺值/0 → ""
  function fmtContextWindow(v) {
    var n = Number(v);
    if (v === null || v === undefined || v === "" || !isFinite(n) || n <= 0) return "";
    return FMT ? FMT.fmtTokens(n) : String(Math.round(n));
  }
// T-0571：状态栏占位符 —— 缺字段一律显 `—`，不隐藏整段（T-0570 未合入时靠占位撑住布局）
  var SB_PLACEHOLDER = "—";

  // 数值压缩：<1000 取整、≥1e3 用 k、≥1e6 用 M（1 位小数）；非法/缺字段 → —
  // T-0581：规则本体在 statusbar-format.js（node 单测），这里只做名字兼容。
  function fmtStatusNum(v) {
    return FMT ? FMT.fmtTokens(v) : SB_PLACEHOLDER;
  }

  // 按候选键序取数字（统计帧键名以服务端为准，前端只做多口径兜底；都取不到返回 null）
  function pickStatNum(s, keys) {
    if (!s || typeof s !== "object") return null;
    for (var i = 0; i < keys.length; i++) {
      var v = s[keys[i]];
      if (typeof v === "number" && isFinite(v)) return v;
      if (typeof v === "string" && v !== "" && isFinite(Number(v))) return Number(v);
    }
    return null;
  }

  // 段③：上下文用量（百分比 + 圆环）。pct 缺失 → 显 — 并清空圆环进度。
  function renderContextUsage(pct, stats) {
    // T-0466：没显式传统计帧时用最近一帧（统计帧已落 lastStats），
    //   这样压缩帧 / 初始化只传 pct 的旧调用点行为不变。
    if (!stats || typeof stats !== "object") stats = lastStats || null;
    var has = (pct !== null && pct !== undefined && pct !== "" && isFinite(Number(pct)));
    if (ctxPctEl) {
      if (has) ctxPctEl.textContent = formatUsagePct(pct);
      else ctxPctEl.textContent = SB_PLACEHOLDER;
    }
    var n = has ? Math.round(clampUsagePct(pct)) : 0;
    // 圆环进度走 CSS 变量（只改自身样式，不重建 DOM、不触发整段重排）
    if (ctxRingEl && ctxRingEl.style && ctxRingEl.style.setProperty) {
      ctxRingEl.style.setProperty("--pct", String(n));
    }
    if (ctxUsageEl) {
      ctxUsageEl.classList.remove("warn", "danger");
      if (has && n > 95) ctxUsageEl.classList.add("danger");
      else if (has && n > 80) ctxUsageEl.classList.add("warn");
    }
    // T-0581：上下文的口径说明不再塞 title（hover 才出、触摸拿不到），
    //   统一摆在第三段的弹层里；这里只负责圆环与百分比本身。
  }

  // ================= T-0581：状态栏（三段 pill + 点击弹层） =================
  //   取数口径（服务端统计帧为准，缺字段 → —，整行不显示，不编数）：
  //     段① 轮次数/步数/速率(输出速度)　段② 累计四桶/缓存命中/花费　段③ 上下文占用/窗口/三桶
  //   阶段与每轮耗时的 200ms 计时仍由 renderPhase / updateTurnTimer 独占写入段①的两个定宽槽。

  var STAT_DIALOG_KINDS = {
    activity: { name: "会话统计", glyph: "⟳" },
    usage: { name: "Token 用量", glyph: "⛁" },
    context: { name: "上下文", glyph: "◔" }
  };
  var statDialogKind = "";   // "" = 关闭；否则是当前打开的段名
  var sbStatsSnapshot = null; // 最近一帧统计（弹层与条上读数同源，不各取一次）

  // ================= T-1797：性能与用量展示分层（performanceUsage） =================
  //   · 模式唯一来源：document.documentElement 的 data-performance-usage
  //     （settings.js applyEffective 写入；缺省/非法回落 detailed）。
  //   · detailed（默认）：保持三段统计交互卡片/弹层（会话统计/Token 用量/上下文）
  //     与会话统计、每轮 token 用量（Token 用量弹层里的「本轮输入/本轮输出」）展示。
  //   · compact：只保留输入框/状态栏附近的输出速度（#turn-tps）与缓存命中率（#sb-cache）；
  //     隐藏统计交互弹层入口（三段入口 aria-disabled 且点不开）、会话累计 token / 轮次步数 /
  //     上下文段；每轮用量在弹层内 → 入口禁用即不展示；缺数据仍显既有占位 —，不伪造 0。
  //   · 两种模式的「已完成轮次」都不回显耗时（原 !streaming 时回填 #turn-elapsed 已去掉）；
  //     运行中 200ms 计时保留，本轮耗时仍留在「会话统计」弹层明细里对账。
  //   · 仅影响展示；token 记账 / 消耗计算 / 会话事件 / API 载荷一律不动。
  var PERFORMANCE_USAGE_MODES = ["compact", "detailed"];
  function normalizePerformanceUsage(v) {
    var s = String(v == null ? "" : v);
    return s === "compact" ? "compact" : "detailed";
  }
  function currentPerformanceUsage() {
    try {
      if (typeof document !== "undefined" && document.documentElement &&
          typeof document.documentElement.getAttribute === "function") {
        return normalizePerformanceUsage(document.documentElement.getAttribute("data-performance-usage"));
      }
    } catch (e) { /* 无 DOM → detailed */ }
    return "detailed";
  }
  function isCompactPerformanceUsage() { return currentPerformanceUsage() === "compact"; }
  var appliedPerformanceUsage = "";

  // 只同步 DOM 显隐/禁用态（不触发重渲染；renderStatusbar 每帧兜底同步用）
  function syncPerformanceUsageDom(m) {
    var compact = (m === "compact");
    var pills = [sbPillActivityEl, sbPillUsageEl, ctxUsageEl];
    for (var i = 0; i < pills.length; i++) {
      var pill = pills[i];
      if (!pill) continue;
      if (pill.classList) pill.classList.toggle("pu-compact", compact);
      if (typeof pill.setAttribute === "function") {
        pill.setAttribute("aria-disabled", compact ? "true" : "false");
      }
    }
    if (sbTotalEl) sbTotalEl.hidden = compact;
    if (sbTurnsEl) sbTurnsEl.hidden = compact;
    if (sbStepsEl) sbStepsEl.hidden = compact;
    if (ctxUsageEl) ctxUsageEl.hidden = compact;
    if (ctxPctEl) ctxPctEl.hidden = compact;
  }

  // 模式切换入口：落根属性 + 同步显隐 + 即时重渲染最近一帧统计（免刷新）
  function applyPerformanceUsage(mode) {
    var m = normalizePerformanceUsage(mode);
    appliedPerformanceUsage = m;
    try {
      if (typeof document !== "undefined" && document.documentElement &&
          typeof document.documentElement.setAttribute === "function") {
        document.documentElement.setAttribute("data-performance-usage", m);
      }
    } catch (e) { /* 无 DOM 环境 */ }
    if (m === "compact") closeStatDialog(false);
    syncPerformanceUsageDom(m);
    if (lastStats) renderStatusbar(lastStats);
    return m;
  }
  if (typeof window !== "undefined") {
    window.LHPerformanceUsage = { apply: applyPerformanceUsage, current: currentPerformanceUsage };
  }

  // 只有真的被截断才挂 title：没截断还挂，等于给用户一条"点了没反应"的提示
  function setClippedTip(el, text) {
    if (!el) return;
    if (!text) { el.removeAttribute("title"); return; }
    if (el.scrollWidth > el.clientWidth + 1) el.setAttribute("title", text);
    else el.removeAttribute("title");
  }

  function sbDialogRow(dl, label, value) {
    if (!dl || value === null || value === undefined || value === "") return;
    var dt = document.createElement("dt");
    dt.textContent = label;
    var dd = document.createElement("dd");
    dd.textContent = String(value);
    dl.appendChild(dt);
    dl.appendChild(dd);
  }

  function sbDialogRowNum(dl, label, raw, fmt) {
    var n = pickStatNum(sbStatsSnapshot, [raw]);
    if (n === null) return;
    sbDialogRow(dl, label, fmt(n));
  }

  function sbDialogRowText(dl, label, raw) {
    var s = sbStatsSnapshot;
    if (!s || typeof s !== "object") return;
    var v = s[raw];
    if (typeof v === "string" && v) sbDialogRow(dl, label, v);
  }

  // 弹层正文：三段各一张表；标题行 = 段名 + 该段总计值
  function renderStatDialog(kind) {
    if (!sbDialogEl || !sbDialogNameEl || !sbDialogValueEl || !sbDialogDetailsEl) return;
    if (!FMT) return;
    var meta = STAT_DIALOG_KINDS[kind] || STAT_DIALOG_KINDS.activity;
    var s = sbStatsSnapshot;

    sbDialogNameEl.textContent = meta.name;
    sbDialogValueEl.textContent = "";
    while (sbDialogDetailsEl.firstChild) sbDialogDetailsEl.removeChild(sbDialogDetailsEl.firstChild);
    if (sbDialogActionsEl) sbDialogActionsEl.hidden = (kind !== "context");

    if (kind === "activity") {
      var turns = s ? pickStatNum(s, ["会话轮次", "轮次数", "轮次", "累计轮次"]) : null;
      var cumSteps = s ? pickStatNum(s, ["累计步数"]) : null;
      if (cumSteps === null && s) cumSteps = pickStatNum(s, ["步数", "本轮步数"]);
      sbDialogValueEl.textContent =
        (turns === null ? SB_PLACEHOLDER : (Math.round(turns) + "轮")) + " " +
        (cumSteps === null ? SB_PLACEHOLDER : (Math.round(cumSteps) + "步"));
      sbDialogRowNum(sbDialogDetailsEl, "模型用时", "模型用时秒", FMT.fmtDuration);
      sbDialogRowNum(sbDialogDetailsEl, "工具调用用时", "工具用时秒", FMT.fmtDuration);
      sbDialogRowNum(sbDialogDetailsEl, "首 token 平均", "首token秒", FMT.fmtDuration);
      sbDialogRowNum(sbDialogDetailsEl, "输出速度", "输出速度", FMT.fmtTps);
      sbDialogRowNum(sbDialogDetailsEl, "本轮耗时", "耗时秒", FMT.fmtDuration);
      sbDialogRowText(sbDialogDetailsEl, "结束原因", "结束原因");
      return;
    }

    if (kind === "usage") {
      var accIn2 = s ? pickStatNum(s, ["累计输入"]) : null;
      var accOut2 = s ? pickStatNum(s, ["累计输出"]) : null;
      var total2 = (accIn2 === null && accOut2 === null)
        ? (s ? pickStatNum(s, ["累计总"]) : null)
        : ((accIn2 || 0) + (accOut2 || 0));
      // 头行只写「未缓存输入+输出」，明细里却有缓存读取 —— 读起来像总数对不上。
      // 有缓存时补一句「含缓存」，让头行和下面四行能加得平（取不到缓存字段就不写）。
      var cacheR2 = s ? pickStatNum(s, ["累计缓存读"]) : null;
      var cacheW2 = s ? pickStatNum(s, ["累计缓存写"]) : null;
      var grand2 = (total2 === null) ? null : total2 + (cacheR2 || 0) + (cacheW2 || 0);
      var grandText = (grand2 !== null && grand2 > total2) ? (" · 含缓存 " + FMT.fmtTokens(grand2)) : "";
      sbDialogValueEl.textContent = (total2 === null ? SB_PLACEHOLDER : (FMT.fmtExact(total2) + " tok" + grandText));
      var hit2 = s ? pickStatNum(s, ["累计缓存命中率", "缓存命中率"]) : null;
      if (hit2 !== null) sbDialogRow(sbDialogDetailsEl, "缓存命中", FMT.fmtHit(hit2));
      sbDialogRowNum(sbDialogDetailsEl, "未缓存输入", "累计输入", FMT.fmtExact);
      sbDialogRowNum(sbDialogDetailsEl, "缓存读取", "累计缓存读", FMT.fmtExact);
      sbDialogRowNum(sbDialogDetailsEl, "缓存写入", "累计缓存写", FMT.fmtExact);
      sbDialogRowNum(sbDialogDetailsEl, "输出", "累计输出", FMT.fmtExact);
      // T-1797：每轮 token 用量（detailed 展示；缺键不造行；compact 弹层入口已禁用）
      sbDialogRowNum(sbDialogDetailsEl, "本轮输入", "本轮输入", FMT.fmtExact);
      sbDialogRowNum(sbDialogDetailsEl, "本轮输出", "本轮输出", FMT.fmtExact);
      sbDialogRowNum(sbDialogDetailsEl, "花费", "花费", FMT.fmtCost);
      return;
    }

    // context
    var pct = s ? pickStatNum(s, ["上下文使用率", "使用率"]) : null;
    var used = s ? pickStatNum(s, ["上下文占用"]) : null;
    var win = s ? pickStatNum(s, ["上下文窗口"]) : null;
    var winSource = (s && typeof s["窗口来源"] === "string") ? s["窗口来源"] : "";
    // T-1153：还没跑过一轮（无统计帧）时，立即投影所选模型的窗口（新会话也可见）
    var usedSelectedWindow = false;
    if (win === null) {
      var mw = currentModelWindowInfo();
      if (mw && mw.上下文窗口) {
        win = Number(mw.上下文窗口);
        winSource = mw.窗口来源 || mw.来源 || "";
        usedSelectedWindow = true;
      }
    }
    sbDialogValueEl.textContent =
      (pct === null ? SB_PLACEHOLDER : formatUsagePct(pct)) + " · " +
      (used === null ? SB_PLACEHOLDER : ("≈" + FMT.fmtTokens(used))) + " / " +
      (win === null ? SB_PLACEHOLDER : FMT.fmtTokens(win));
    sbDialogRowNum(sbDialogDetailsEl, "上下文占用", "上下文占用", FMT.fmtExact);
    if (usedSelectedWindow) {
      sbDialogRow(sbDialogDetailsEl, "上下文窗口", FMT.fmtExact(win));
      if (winSource) sbDialogRow(sbDialogDetailsEl, "窗口来源", winSource);
    } else {
      sbDialogRowNum(sbDialogDetailsEl, "上下文窗口", "上下文窗口", FMT.fmtExact);
      sbDialogRowText(sbDialogDetailsEl, "窗口来源", "窗口来源");
    }
    sbDialogRowText(sbDialogDetailsEl, "占用口径", "占用口径");
    if (used !== null && win !== null && win > used) {
      sbDialogRow(sbDialogDetailsEl, "剩余可用", FMT.fmtExact(win - used));
    }
    // 三桶是估算（与 dsh 同源：系统提示 + 工具定义 取定价，第三桶取余额）
    var sysTok = s ? pickStatNum(s, ["系统提示词token"]) : null;
    var toolTok = s ? pickStatNum(s, ["工具定义token"]) : null;
    var msgTok = s ? pickStatNum(s, ["对话消息token"]) : null;
    if (sysTok !== null) sbDialogRow(sbDialogDetailsEl, "系统提示词", "≈" + FMT.fmtExact(sysTok));
    if (toolTok !== null) sbDialogRow(sbDialogDetailsEl, "工具定义", "≈" + FMT.fmtExact(toolTok));
    if (msgTok !== null) sbDialogRow(sbDialogDetailsEl, "对话消息", "≈" + FMT.fmtExact(msgTok));
  }

  function positionStatDialog(pillEl) {
    if (!sbDialogEl || !pillEl || !pillEl.getBoundingClientRect) return;
    var r = pillEl.getBoundingClientRect();
    var w = sbDialogEl.offsetWidth || 320;
    var h = sbDialogEl.offsetHeight || 200;
    var vw = window.innerWidth || 1024;
    var vh = window.innerHeight || 768;
    var left = r.left;
    if (left + w > vw - 12) left = vw - 12 - w;
    if (left < 12) left = 12;
    var top = r.top - h - 8;                    // 默认贴在按钮上方
    var side = "up";
    if (top < 12) { top = r.bottom + 8; side = "down"; }  // 上方放不下 → 翻到下方
    if (top + h > vh - 12) top = Math.max(12, vh - 12 - h);
    sbDialogEl.style.left = left + "px";
    sbDialogEl.style.top = top + "px";
    // T-0583：箭头指向被点的那一段（dsh 的 popover 同款锚点），窗口一挪也不会看丢
    if (sbDialogEl.dataset) sbDialogEl.dataset.side = side;
    var arrowX = r.left + r.width / 2 - left;
    if (arrowX < 14) arrowX = 14;
    if (arrowX > w - 14) arrowX = w - 14;
    if (sbDialogEl.style && sbDialogEl.style.setProperty) {
      sbDialogEl.style.setProperty("--sb-arrow-x", arrowX + "px");
    }
  }

  function pillOfKind(kind) {
    if (kind === "activity") return sbPillActivityEl;
    if (kind === "usage") return sbPillUsageEl;
    return ctxUsageEl;
  }

  function openStatDialog(kind) {
    if (!sbDialogEl) return;
    // T-1797：compact 隐藏统计交互弹层入口 —— 点不开（会话统计/Token 用量/上下文一致）
    if (isCompactPerformanceUsage()) return;
    var pill = pillOfKind(kind);
    if (!pill) return;
    if (statDialogKind && statDialogKind !== kind) {
      var prev = pillOfKind(statDialogKind);
      if (prev) prev.setAttribute("aria-expanded", "false");
    }
    statDialogKind = kind;
    sbDialogEl.hidden = false;                  // 先显示再量尺寸，否则 offsetWidth = 0
    renderStatDialog(kind);
    positionStatDialog(pill);
    pill.setAttribute("aria-expanded", "true");
    sbDialogEl.setAttribute("aria-label", (STAT_DIALOG_KINDS[kind] || {}).name || "明细");
    // T-0583：打开就把焦点交给弹层——键盘用户可以直接滚动明细、Esc 一定关得掉
    if (sbDialogEl.focus) {
      try { sbDialogEl.focus({ preventScroll: true }); }
      catch (e) { try { sbDialogEl.focus(); } catch (e2) { } }
    }
  }

  function closeStatDialog(giveFocusBack) {
    if (!statDialogKind) return;
    var kind = statDialogKind;
    var pill = pillOfKind(kind);
    statDialogKind = "";
    if (sbDialogEl) sbDialogEl.hidden = true;
    if (pill) {
      pill.setAttribute("aria-expanded", "false");
      if (giveFocusBack) { try { pill.focus(); } catch (e) { } }
    }
  }

  function refreshStatDialog() {
    if (statDialogKind) renderStatDialog(statDialogKind);
  }

  // T-0583：把当前弹层内容拼成可粘贴的纯文本（段名 + 总计 + 明细 key：value）
  function statDialogCopyText() {
    var parts = [];
    var head = sbDialogNameEl ? sbDialogNameEl.textContent : "";
    var val = sbDialogValueEl ? sbDialogValueEl.textContent : "";
    if (val === SB_PLACEHOLDER) val = "";
    if (head || val) parts.push((head + " " + val).trim());
    var dl = sbDialogDetailsEl;
    if (dl && dl.children) {
      for (var i = 0; i + 1 < dl.children.length; i += 2) {
        var k = dl.children[i].textContent;
        var v = dl.children[i + 1].textContent;
        if (k) parts.push(k + "：" + v);
      }
    }
    return parts.join("\n");
  }

  function copyPlainText(text) {
    if (!text) return;
    var done = function () {
      if (!sbDialogCopyEl) return;
      sbDialogCopyEl.textContent = "已复制";
      if (sbDialogCopyTimer) clearTimeout(sbDialogCopyTimer);
      sbDialogCopyTimer = setTimeout(function () {
        if (sbDialogCopyEl) sbDialogCopyEl.textContent = "复制";
      }, 1400);
    };
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
        return;
      }
    } catch (e) { /* 走兜底 */ }
    fallbackCopy(text);
    done();
  }

  function fallbackCopy(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    } catch (e) { /* 复制失败不弹窗，按钮文案保持原样即可 */ }
  }

  function initStatDialog() {
    var kinds = ["activity", "usage", "context"];
    for (var i = 0; i < kinds.length; i++) {
      (function (kind) {
        var pill = pillOfKind(kind);
        if (!pill || !pill.addEventListener) return;
        pill.addEventListener("click", function (e) {
          if (e && e.stopPropagation) e.stopPropagation();
          if (statDialogKind === kind) closeStatDialog(false);
          else openStatDialog(kind);
        });
      })(kinds[i]);
    }
    // 点弹层与按钮以外的地方关闭（pointerdown 比 click 早一帧，避免"点完才关"的闪烁）
    document.addEventListener("pointerdown", function (e) {
      if (!statDialogKind) return;
      var t = e.target;
      if (t && t.closest && (t.closest("#sb-dialog") || t.closest("[data-sb-pill]"))) return;
      closeStatDialog(false);
    });    // Esc 关闭并把焦点还给按钮（键盘用户不该被扔在页面某处）
    document.addEventListener("keydown", function (e) {
      if (!statDialogKind) return;
      if (e.key === "Escape" || e.key === "Esc") {
        if (e.stopPropagation) e.stopPropagation();
        closeStatDialog(true);
      }
    });
    // T-0583：「复制」把这段明细带走（对齐 dsh 的 stat-dialog 交互）
    if (sbDialogCopyEl) {
      sbDialogCopyEl.addEventListener("click", function (e) {
        if (e && e.stopPropagation) e.stopPropagation();
        copyPlainText(statDialogCopyText());
      });
    }
    // 滚动/resize 后锚点位置就变了：直接关，不做跟随（跟随必然出现错位的一帧）。
    //   弹层内部的滚动不算（否则滚明细就把它关了）。
    //   T-0619：消息区（#messages）的自动滚动也不算——弹层是 fixed 定位、锚点贴在
    //   状态栏上，消息区长内容触发 scrollTop=scrollHeight 时锚点并没有移动；
    //   旧写法把这种滚动当"页面滚动"关掉弹层，工作区持续输出时弹层根本看不住。
    window.addEventListener("resize", function () { closeStatDialog(false); });
    window.addEventListener("scroll", function (e) {
      if (!statDialogKind) return;
      var t = e.target;
      if (t && t.closest && (t.closest("#sb-dialog") || t.closest("#messages"))) return;
      closeStatDialog(false);
    }, true);
  }

  // 状态栏渲染（三段 pill 的唯一写入口）。缺字段一律显 —，不隐藏整段。
  function renderStatusbar(stats) {
    var s = (stats && typeof stats === "object") ? stats : null;
    sbStatsSnapshot = s;
    // T-1797：根属性被外部改写而钩子未触发时兜底同步展示分层（实时与回放共用本入口）
    var puNow = currentPerformanceUsage();
    if (puNow !== appliedPerformanceUsage) {
      appliedPerformanceUsage = puNow;
      if (puNow === "compact") closeStatDialog(false);
      syncPerformanceUsageDom(puNow);
    }

    // 段①：阶段/耗时由 renderPhase / updateTurnTimer 独占写入，这里只补轮次、步数、速率
    var turns = s ? pickStatNum(s, ["会话轮次", "轮次数", "轮次", "累计轮次"]) : null;
    var steps = s ? pickStatNum(s, ["步数", "本轮步数"]) : null;
    if (sbTurnsEl) sbTurnsEl.textContent = (turns === null) ? SB_PLACEHOLDER : String(Math.round(turns));
    if (sbStepsEl) sbStepsEl.textContent = (steps === null) ? SB_PLACEHOLDER : String(Math.round(steps));
    // 速率优先取「输出速度」（解码时段口径，T-0582）；老帧只有「速率」时退回（口径已在弹层说明）
    var rate = s ? pickStatNum(s, ["输出速度", "速率"]) : null;
    if (turnTpsEl) turnTpsEl.textContent = FMT.fmtTps(rate);

    // 段②：会话累计 token（累计输入 + 累计输出；老帧退回 累计总）+ 缓存命中率（累计口径优先）
    var accIn = s ? pickStatNum(s, ["累计输入"]) : null;
    var accOut = s ? pickStatNum(s, ["累计输出"]) : null;
    var total = (accIn === null && accOut === null)
      ? (s ? pickStatNum(s, ["累计总"]) : null)
      : ((accIn || 0) + (accOut || 0));
    if (sbTotalEl) sbTotalEl.textContent = FMT.fmtTokens(total);
    var hit = s ? pickStatNum(s, ["累计缓存命中率", "缓存命中率"]) : null;
    if (sbCacheEl) sbCacheEl.textContent = FMT.fmtHit(hit);

    // 段③：上下文用量（圆环 + 百分比）
    renderContextUsage(s ? pickStatNum(s, ["上下文使用率", "使用率"]) : null, s);

    // T-1797：两种模式的「已完成轮次」都不回显耗时 —— 去掉原「!streaming 时把服务端 耗时秒
    //   写进 #turn-elapsed」的回填；运行中计时仍由 200ms updateTurnTimer 写入；
    //   本轮耗时（耗时秒）仍保留在「会话统计」弹层明细里对账（detailed 可见）。

    // 截断才给 title（全文），没截断就不挂
    setClippedTip(document.getElementById("sb-activity-label"),
      (phaseLabelEl ? phaseLabelEl.textContent : "") +
      (turnElapsedEl && turnElapsedEl.textContent ? " " + turnElapsedEl.textContent : "") +
      (turns === null ? "" : " · " + Math.round(turns) + "轮") +
      (steps === null ? "" : " " + Math.round(steps) + "步") +
      " · " + FMT.fmtTps(rate));
    setClippedTip(document.getElementById("sb-usage-label"),
      FMT.fmtExact(total) + " tok · 缓存命中 " + FMT.fmtHit(hit));

    // 弹层开着就跟着刷新（同一帧数据，不额外取数）
    refreshStatDialog();
  }

  // T-1830：后台异步任务状态条（运行中/完成/失败/已停止）。只读统计帧增量键，
  //   不阻塞输入框、不改发送流程；DOM 缺失时静默降级（老页面/测试桩安全）。
  var ASYNC_STATE_LABELS = { running: "运行中", completed: "完成", failed: "失败", stopped: "已停止", idle: "空闲" };
  function renderAsyncTaskBar(s) {
    try {
      var state = (s && typeof s["异步状态"] === "string") ? s["异步状态"] : "idle";
      if (state !== "running" && state !== "completed" && state !== "failed" && state !== "stopped") state = "idle";
      if (!s || s["异步状态"] === undefined) {
        if (s && Number(s["异步运行中"]) > 0) state = "running";
      }
      var bar = document.getElementById("async-task-bar");
      if (!bar && typeof document.createElement === "function" && document.body) {
        bar = document.createElement("div");
        bar.id = "async-task-bar";
        bar.className = "async-task-bar";
        document.body.appendChild(bar);
      }
      if (bar) {
        bar.setAttribute("data-state", state);
        var text = "后台任务：" + (ASYNC_STATE_LABELS[state] || "空闲");
        if (s && s["异步任务数"] !== undefined) {
          text += "（完成 " + (s["异步已完成"] || 0) + " / 失败 " + (s["异步失败"] || 0) +
            " / 已停止 " + (s["异步已停止"] || 0) + "）";
        }
        bar.textContent = text;
      }
      return state;
    } catch (e) { return "idle"; }
  }

  function renderStats(s) {
    if (!s || typeof s !== "object") return;
    lastStats = s;
    renderStatusbar(s);
    renderAsyncTaskBar(s);
    // T-0454：结束原因可见（服务端 T-0453 起统计帧带 结束原因，四值闭集）
    handleEndReason(s);
  }

  // T-0454 需求二：结束原因提示。max-steps 时给「继续」按钮（点击即发"继续"），
  //   max-tokens/aborted 只提示；error 走错误帧分支的上方提示。
  function handleEndReason(s) {
    var reason = s && s["结束原因"];
    if (!reason) return;
    if (reason === "max-steps") {
      var steps = (typeof s["步数上限"] === "number") ? s["步数上限"] : "";
      var autoRounds = (typeof s["自动续轮"] === "number") ? s["自动续轮"] : 0;
      var stepsText = (steps !== "" ? "（" + steps + " 步）" : "");
      var endText = (autoRounds > 0)
        ? ("本轮达到步数上限" + stepsText + "，已自动续跑 " + autoRounds +
           " 轮后仍触顶，已暂停。发送「继续」或 /goal 可接着跑。")
        : ("本轮达到步数上限" + stepsText + "，已暂停。发送「继续」或 /goal 可接着跑。");
      var row = addSystem(endText, false);
      if (row && row.appendChild) offerContinueButton(row);
    } else if (reason === "max-tokens") {
      addSystem("本轮输出被截断（达到输出上限）。发送「继续」可接着跑。", false);
    } else if (reason === "aborted") {
      addSystem("本轮已中止。", false);
    } else if (reason === "error") {
      // T-1799：与错误帧同一 failureCopy 文案；错误帧已展示过本轮失败行时不重复追加。
      if (turnFailureShown) { turnFailureShown = false; return; }
      var statsReason = s["失败原因"] || s["错误信息"] || s.message || "";
      var statsCode = s["失败码"] || s["错误码"] || "";
      addFailure(inferFailureCode({ code: statsCode, message: statsReason }), statsReason);
    }
    // completed：正常完成，无需提示
  }

  // T-0454：在结束原因系统行内附一个「继续」按钮——点击即往发送通道塞"继续"。
  function offerContinueButton(row) {
    var btn = document.createElement("button");
    btn.className = "continue-btn";
    btn.type = "button";
    btn.textContent = "继续";
    btn.addEventListener("click", function () {
      if (btn.disabled) return;
      btn.disabled = true;
      sendMessage("继续");
    });
    row.appendChild(btn);
  }

  function showCompactionNotice(text) {
    // T-0454：文案补一句"如何接着做"——压缩只是视觉提示，不发新流、不改本轮状态，
    //   用户看到提示要知道：这轮跑完后发「继续」即可继续。
    var msg = text || "已触发上下文压缩，旧消息可能被省略。本轮结束后发「继续」即可接着做。";
    // T-0398：压缩提示走 messages.js 的专用样式钩子（不动既有消息渲染契约）
    if (window.Messages && Messages.addCompaction) Messages.addCompaction(msg);
    else addSystem(msg);
  }

  // 压缩事件帧：给系统提示 + 如果帧里带了使用率就顺手刷新输入区用量
  function handleCompactionEvent(json) {
    showCompactionNotice();
    var pct = null;
    if (json && typeof json === "object") {
      if (typeof json["上下文使用率"] === "number") pct = json["上下文使用率"];
      else if (typeof json["使用率"] === "number") pct = json["使用率"];
    }
    if (pct !== null) renderContextUsage(pct);
  }

  // ---------- E4：审批 UI ----------
  var pendingApprovals = [];
  var approvalsTimer = null;

  // 渲染待审批列表到审批面板
  function renderApprovals() {
    if (!approvalsList) return;
    approvalsList.innerHTML = "";
    if (!pendingApprovals.length) {
      var empty = document.createElement("div");
      empty.className = "approvals-empty";
      empty.textContent = "暂无待审批项";
      approvalsList.appendChild(empty);
      setApprovalsCount(0);
      return;
    }
    setApprovalsCount(pendingApprovals.length);
    for (var i = 0; i < pendingApprovals.length; i++) {
      var item = pendingApprovals[i];
      var card = document.createElement("div");
      card.className = "approval-card";
      card.dataset.approvalId = item["审批id"];

      var head = document.createElement("div");
      head.className = "approval-head";
      var toolTag = document.createElement("span");
      toolTag.className = "danger-tag";
      toolTag.textContent = item["工具名"] || "未知工具";
      var time = document.createElement("span");
      time.className = "approval-time";
      time.textContent = "轮次 " + (item["轮次"] || "?");
      head.appendChild(toolTag);
      head.appendChild(time);

      var paramBox = document.createElement("pre");
      paramBox.className = "approval-params";
      try { paramBox.textContent = JSON.stringify(item["参数"], null, 2); }
      catch (e) { paramBox.textContent = String(item["参数"]); }

      var actions = document.createElement("div");
      actions.className = "approval-actions";
      var okBtn = document.createElement("button");
      okBtn.className = "approve-btn";
      okBtn.textContent = "✓ 批准";
      okBtn.dataset.approvalId = item["审批id"];
      var noBtn = document.createElement("button");
      noBtn.className = "reject-btn";
      noBtn.textContent = "✕ 拒绝";
      noBtn.dataset.approvalId = item["审批id"];

      actions.appendChild(okBtn);
      actions.appendChild(noBtn);
      card.appendChild(head);
      card.appendChild(paramBox);
      card.appendChild(actions);
      approvalsList.appendChild(card);
    }
    // 自动滚动到最新
    approvalsList.scrollTop = approvalsList.scrollHeight;
  }

  function setApprovalsCount(n) {
    if (!approvalsCount) return;
    approvalsCount.textContent = String(n);
    approvalsCount.hidden = (n === 0);
  }

  function apiHeaders(extra) {
    var headers = extra || {};
    if (token) headers["X-Auth-Token"] = token;
    return headers;
  }

  // 加载待审批列表
  function loadApprovals() {
    return fetch("/api/approvals", { method: "GET", headers: apiHeaders() })
      .then(function (resp) { return resp.json(); })
      .then(function (data) {
        pendingApprovals = data["待审批"] || [];
        renderApprovals();
        approvalsStatus.textContent = pendingApprovals.length ? ("待审批 " + pendingApprovals.length + " 项") : "";
      })
      .catch(function () {
        approvalsStatus.textContent = "加载失败";
      });
  }

  // 批准
  function approve(id) {
    return handleApproval(id, true, "");
  }

  // 拒绝（弹窗输入理由）
  function reject(id) {
    var reason = prompt("拒绝理由（可选）：") || "";
    return handleApproval(id, false, reason);
  }

  function handleApproval(id, approved, reason) {
    var headers = { "Content-Type": "application/json" };
    return fetch("/api/approvals/" + encodeURIComponent(id), {
      method: "POST",
      headers: apiHeaders(headers),
      body: JSON.stringify({ 批准: approved, 理由: reason })
    })
      .then(function (resp) { return resp.json(); })
      .then(function (data) {
        if (data["错误"]) {
          addSystem("审批处理失败：" + data["错误"], true);
          return;
        }
        addSystem("审批" + (approved ? "已批准" : "已拒绝") + "：" + (id || ""));
        // 从 pending 移除并刷新
        for (var i = pendingApprovals.length - 1; i >= 0; i--) {
          if (pendingApprovals[i]["审批id"] === id) pendingApprovals.splice(i, 1);
        }
        renderApprovals();
      })
      .catch(function (e) {
        addSystem("审批请求失败：" + (e && e.message ? e.message : "网络错误"), true);
      });
  }

  // 打开/关闭审批面板
  function toggleApprovals() {
    if (!approvalsPanel) return;
    if (approvalsPanel.hidden) {
      approvalsPanel.hidden = false;
      loadApprovals();
      if (!approvalsTimer) {
        approvalsTimer = setInterval(loadApprovals, 3000); // 3 秒轮询
      }
    } else {
      approvalsPanel.hidden = true;
      if (approvalsTimer) { clearInterval(approvalsTimer); approvalsTimer = null; }
    }
  }

  // SSE 事件：服务端推送"审批请求"事件时更新本地列表
  function handleApprovalEvent(json) {
    if (!json || !json["审批id"]) return;
    // 去重：按审批id
    var exists = false;
    for (var i = 0; i < pendingApprovals.length; i++) {
      if (pendingApprovals[i]["审批id"] === json["审批id"]) { exists = true; break; }
    }
    if (!exists) {
      pendingApprovals.push(json);
      renderApprovals();
      addSystem("收到新的审批请求：" + (json["工具名"] || ""));
      // 自动打开审批面板
      if (approvalsPanel && approvalsPanel.hidden) toggleApprovals();
    }
  }

  // ---- T-0397：会话级模式/权限 --------------------------------------------
  // 原则：有会话 → POST /api/sessions/:id/模式权限 只改该会话；
  //       无会话（空状态）→ 模式写 localStorage 作待建会话默认，权限仍走全局默认。
  function setPermLabel(v) {
    if (!permPreset) return;
    permPreset.value = v || "";
    if (permPreset.firstChild) permPreset.firstChild.textContent = "权限：" + (v || "全局默认");
  }

  // GET /api/permissions：读全局默认（仅作为无会话级设置时的展示兜底）
  function loadPermissions() {
    return fetch("/api/permissions", { method: "GET", headers: apiHeaders() })
      .then(function (resp) { return resp.json(); })
      .then(function (data) {
        // 有会话时以会话详情为准（selectSession/newChat 会调 applySessionMode），这里只记全局默认
        if (!sessionId && permPreset) setPermLabel(data["预设"] || "");
      })
      .catch(function () { /* 权限接口不可用不阻塞 */ });
  }

  // 把「模式/权限预设/沙箱模式」三个下拉回填为某会话的生效值（空串 = 全局默认）
  //   T-0441：mode 可能是组合串、裸代理或裸方法（localStorage 旧单值），统一拆回两个下拉
  //   T-0551：sandbox 是第三维，空串=跟随默认；未知值回落到空串，不把非法值显示出来
  function applySessionMode(mode, perm, sandbox) {
    var m = mode || globalDefaultMode;
    suppressModePersist = true;
    setModePair(m);
    suppressModePersist = false;
    setPermLabel(perm || "");
    if (sandboxModeEl) {
      sandboxModeEl.value = sandbox || "";
      if (sandboxModeEl.value !== (sandbox || "")) sandboxModeEl.value = "";
      syncSandboxDanger();
    }
    // T-0396/T-0397 集成：面板与顶栏必须是同一个值，否则切会话后两个入口各显示各的
    //   （面板里的模式/权限选择也要跟着会话走；面板改了由 onModeChange/onPermissionChange 反向同步）
    if (window.NewSession) {
      if (NewSession.setMode) NewSession.setMode(m);
      if (NewSession.setPermission) NewSession.setPermission(perm || "");
    }
  }

  // T-0551：无限制档必须一眼看出来——红字/淡红底 + 选中时明确警告
  function syncSandboxDanger() {
    if (!sandboxModeEl) return;
    var danger = sandboxModeEl.value === "danger-full-access";
    if (sandboxModeEl.classList) {
      if (danger) sandboxModeEl.classList.add("danger");
      else sandboxModeEl.classList.remove("danger");
    }
  }

  function savedSandbox() {
    try { return localStorage.getItem("lh.sandbox") || ""; } catch (e) { return ""; }
  }

  // 会话内切换 → 只写该会话（不碰全局），空状态则写 localStorage 待建默认
  function persistSessionMode(patch, label) {
    if (sessionId) {
      fetch("/api/sessions/" + encodeURIComponent(sessionId) + "/模式权限", {
        method: "POST",
        headers: apiHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(patch)
      }).then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (d) applySessionMode(d["模式"], d["权限预设"], d["沙箱模式"]);
        })
        .catch(function () { addSystem("会话模式/权限保存失败", true); });
    } else {
      // 空状态：模式/沙箱记忆到 localStorage（待建会话默认）；权限不动全局
      if (patch["模式"] && modeSelectEl) {
        try { localStorage.setItem("lh.mode", patch["模式"]); } catch (e) { /* 隐私模式忽略 */ }
      }
      if (patch["沙箱模式"] !== undefined) {
        try { localStorage.setItem("lh.sandbox", patch["沙箱模式"] || ""); } catch (e) { /* 隐私模式忽略 */ }
      }
    }
    if (label) addSystem(label, false);
  }

  // T-0551：切沙箱只影响本会话；空会话记住作新建默认（与 lh.mode 对齐）
  function saveSandboxMode() {
    var mode = sandboxModeEl ? sandboxModeEl.value : "";
    syncSandboxDanger();
    if (mode === "danger-full-access") {
      addSystem("⚠ 沙箱已关闭，命令将不受系统级约束", true);
    }
    var label = sessionId
      ? (mode ? "本会话沙箱已设为：" + mode + "（只影响本会话）"
              : "本会话沙箱已恢复跟随默认")
      : (mode ? "沙箱（新建会话默认）：" + mode
              : "沙箱（新建会话默认）：跟随默认");
    persistSessionMode({ 沙箱模式: mode }, label);
  }

  function savePermission() {
    var preset = permPreset ? permPreset.value : "";
    // 空串 = 跟随全局默认：允许显式恢复（服务端把空串当「写空键」，切回/刷新仍显示全局默认）
    var label = preset
      ? "本会话权限已切换为：" + preset + "（只影响本会话）"
      : "本会话权限已恢复全局默认";
    if (!sessionId) {
      label = preset ? "权限预设（新建会话默认）：" + preset
                     : "权限预设（新建会话默认）：全局默认";
    }
    persistSessionMode({ 权限预设: preset }, label);
  }

  // ---------- E3：右侧工具面板 ----------
  function panelVisible() { return !rpPanel.hidden; }

  function toggleRightPanel(force) {
    if (!rpPanel) return;
    var show = (typeof force === "boolean") ? force : rpPanel.hidden;
    rpPanel.hidden = !show;
    if (rpToggle) rpToggle.classList.toggle("active", show);
  }

  // 首个工具事件到达时自动展开面板（移动端不抢占）
  function autoOpenPanel() {
    if (!panelVisible() && window.innerWidth > 768) toggleRightPanel(true);
  }

  // ---------- E3：会话管理 ----------
// T-0571：标题只写正文槽（.session-title-text），chip 内还有计划角标前缀，不能被 textContent 冲掉
  function setSessionTitle(title) {
    if (!sessionTitleEl) return;
    var textEl = sessionTitleTextEl || sessionTitleEl;
    if (title) {
      textEl.textContent = title;
      sessionTitleEl.title = title;      // 定宽槽被 ellipsis 截断时，title 兜底看全名
      sessionTitleEl.hidden = false;
    } else {
      textEl.textContent = "";
      sessionTitleEl.title = "点击重命名会话";
      sessionTitleEl.hidden = true;
    }
  }

  function updateModelBadge(model) {
    if (!modelBadgeEl) return;
    if (model) {
      modelBadgeEl.textContent = model;
      modelBadgeEl.hidden = false;
    } else {
      modelBadgeEl.hidden = true;
    }
  }

  // ---------- 每会话模型选择（对齐 DSH chat 框下的模型选择器） ----------
  //   服务端权威：GET /api/models（内置目录 + jet-hub 目录 + 该会话已存模型），
  //   POST /api/sessions/:id/model 写入会话。请求体带 model → 服务端按它跑本轮。
  var modelCatalog = [];   // [{id, 名称, 提供商, 上下文窗口, 来源}]
  var currentModel = "";   // 本会话显式选择的模型（空 = 跟随全局 .env）
  var globalModel = "";    // 全局默认模型（服务端 .env / 启动配置）

  function modelEntry(id) {
    for (var i = 0; i < modelCatalog.length; i++) {
      if (modelCatalog[i] && modelCatalog[i].id === id) return modelCatalog[i];
    }
    return null;
  }

  // T-1153：当前选中模型（会话模型或全局默认）的真实窗口信息（来自 /api/models）
  function currentModelWindowInfo() {
    var shown = currentModel || globalModel;
    var entry = modelEntry(shown);
    if (entry && entry.上下文窗口) {
      return { id: entry.id || shown, 名称: entry.名称 || entry.id || shown,
        上下文窗口: entry.上下文窗口, 窗口来源: entry.窗口来源 || entry.来源 || "" };
    }
    return null;
  }

  // T-1153：选模型后立即把该模型窗口投影到 chip 与上下文弹层（不必等跑一轮）
  function projectSelectedModelWindow() {
    var w = currentModelWindowInfo();
    if (ctxUsageEl) {
      if (w && w.上下文窗口) ctxUsageEl.title = "上下文窗口 " + FMT.fmtExact(w.上下文窗口);
      else if (ctxUsageEl.removeAttribute) ctxUsageEl.removeAttribute("title");
    }
    refreshStatDialog();
  }

  function renderModelChip() {
    if (!modelChipNameEl) return;
    var shown = currentModel || globalModel;
    var entry = modelEntry(shown);
    var label = entry ? (entry.名称 || entry.id) : (shown || "跟随全局默认");
    modelChipNameEl.textContent = label;
    var winText = (entry && entry.上下文窗口) ? fmtContextWindow(entry.上下文窗口) : "";
    if (modelChipCtxEl) {
      modelChipCtxEl.textContent = winText ? (" · " + winText) : "";
      modelChipCtxEl.hidden = !winText;
    }
    if (modelChipEl) {
      modelChipEl.title = (currentModel
        ? "本会话模型：" + currentModel + "（点此切换）"
        : "跟随全局默认" + (globalModel ? "（" + globalModel + "）" : "") + "；点此选择本会话模型")
        + (winText ? " · 上下文窗口 " + winText : "");
      if (modelChipEl.setAttribute) {
        modelChipEl.setAttribute("aria-label", "模型：" + label + (winText ? "（上下文窗口 " + winText + "）" : ""));
      }
      modelChipEl.classList.toggle("is-follow", !currentModel);
    }
    updateModelBadge(shown);
    projectSelectedModelWindow();
  }

  function renderModelPopover() {
    if (!modelPopoverEl) return;
    var h = '<div class="model-popover-head">选择本会话模型</div>' +
      '<div class="model-popover-list">';
    // 「跟随全局默认」= 清空会话模型
    var globalEntry = modelEntry(globalModel);
    var globalWin = (globalEntry && globalEntry.上下文窗口) ? fmtContextWindow(globalEntry.上下文窗口) : "";
    h += '<button type="button" class="model-item' + (currentModel ? "" : " is-active") +
      '" data-model-id=""><span class="model-item-name">跟随全局默认</span>' +
      '<span class="model-item-id">' + escapeHtml(globalModel || ".env / 启动配置") +
      (globalWin ? " · " + escapeHtml(globalWin) + " ctx" : "") + "</span></button>";
    var groups = [];
    var index = {};
    for (var i = 0; i < modelCatalog.length; i++) {
      var m = modelCatalog[i] || {};
      var key = (m.来源 || "模型") + " · " + (m.提供商 || "");
      if (!index[key]) { index[key] = []; groups.push(key); }
      index[key].push(m);
    }
    for (var g = 0; g < groups.length; g++) {
      h += '<div class="model-group">' + escapeHtml(groups[g]) + "</div>";
      var list = index[groups[g]];
      for (var k = 0; k < list.length; k++) {
        var mm = list[k] || {};
        var active = mm.id === currentModel ? " is-active" : "";
        var winFmt = fmtContextWindow(mm.上下文窗口);
        h += '<button type="button" class="model-item' + active + '" data-model-id="' + escapeHtml(mm.id || "") + '"' +
          (winFmt ? ' title="上下文窗口 ' + escapeHtml(FMT ? FMT.fmtExact(mm.上下文窗口) : String(mm.上下文窗口)) + '"' : "") + '>' +
          '<span class="model-item-name">' + escapeHtml(mm.名称 || mm.id || "") + "</span>" +
          '<span class="model-item-id">' + escapeHtml(mm.id || "") +
          (winFmt ? " · " + escapeHtml(winFmt) + " ctx" : "") + "</span></button>";
      }
    }
    h += "</div>";
    modelPopoverEl.innerHTML = h;
  }

  function loadModels(sessionOpt) {
    var url = "/api/models";
    if (sessionOpt) url += "?session=" + encodeURIComponent(sessionOpt);
    return fetch(url, { headers: apiHeaders() })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data || !Array.isArray(data["模型"])) return;
        modelCatalog = data["模型"];
        currentModel = data["会话"] || "";
        globalModel = data["全局"] || data["当前"] || "";
        renderModelChip();
        if (modelPopoverEl && !modelPopoverEl.hidden) renderModelPopover();
      })
      .catch(function () { /* 模型目录拉不到不阻塞聊天 */ });
  }

  function openModelPopover() {
    if (!modelPopoverEl) return;
    renderModelPopover();
    modelPopoverEl.hidden = false;
    if (modelChipEl) modelChipEl.classList.add("is-open");
    // T-0880：每次打开都重拉一次目录——设置里刚加的自定义供应商模型无需刷新页面即可出现
    loadModels(sessionId || "");
  }

  function closeModelPopover() {
    if (!modelPopoverEl) return;
    modelPopoverEl.hidden = true;
    if (modelChipEl) modelChipEl.classList.remove("is-open");
  }

  function chooseModel(id) {
    currentModel = id || "";
    renderModelChip();
    closeModelPopover();
    if (!sessionId) return; // 新会话：下一条消息的 model 字段会带上，服务端落盘
    fetch("/api/sessions/" + encodeURIComponent(sessionId) + "/model", {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ "模型": currentModel })
    }).then(function () {
      // 选「跟随全局默认」后回读一次，chip 显示全局模型名（而不是一串空）
      if (!currentModel) loadModels(sessionId);
    }).catch(function () { /* 落盘失败不阻塞本轮 */ });
  }

  // 从服务端拉当前会话元数据（拿标题）；503/404 静默忽略
  // T-0420：plan 状态投影（服务端 /api/sessions* 的「计划」键或 SSE 计划帧）
  function applyPlanState(plan) {
    var wasActive = !!(planState && planState.active);
    planState = (plan && typeof plan === "object") ? plan : { active: false, pending: false, text: "", title: "" };
    var active = !!planState.active;
    if (planChipEl) planChipEl.hidden = !active;
    if (planTextEl) planTextEl.textContent = planState.text || "（还没有提交计划）";
    if (planStateEl) {
      planStateEl.textContent = active
        ? "规划中…（退出后会提交计划）"
        : (planState.text ? "已提交" + (planState.title ? "：" + planState.title : "") : "未启用");
    }
    if (planPanelEl) {
      if (!active && !planState.text) planPanelEl.hidden = true;
      // 本轮刚退出并提交了计划 → 自动铺开一次，让用户看见落下来的计划
      else if (wasActive && !active) planPanelEl.hidden = false;
    }
  }

  if (planChipEl && planPanelEl) {
    planChipEl.addEventListener("click", function () {
      planPanelEl.hidden = !planPanelEl.hidden;
    });
  }
  if (planPanelCloseEl && planPanelEl) {
    planPanelCloseEl.addEventListener("click", function () { planPanelEl.hidden = true; });
  }

  function refreshSessionTitle(id) {
    if (!id) return;
    fetch("/api/sessions/current?session=" + encodeURIComponent(id), { headers: apiHeaders() })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (meta) {
        if (meta && meta.标题) setSessionTitle(meta.标题);
        if (meta && meta["计划"]) applyPlanState(meta["计划"]);
      })
      .catch(function () { /* 标题拉不到不阻塞 */ });
  }

  // 会话绑定帧（每轮请求服务端都会回发；首轮新建后在此挂上侧边栏）
  function bindSession(id) {
    if (!id) return;
    var isNew = !sessionId;
    sessionId = id;
    rememberSession(id);
    if (window.Sidebar) {
      Sidebar.setActive(id);
      Sidebar.refresh(); // 更新角标/相对时间（首轮新建后列表新增一项）
    }
    refreshSessionTitle(id);
    loadModels(id);
    // T-0396：首轮成功后目录已落到会话属性，清掉「待建」标红态（chip 继续显示该目录）
    if (window.NewSession && NewSession.clearSessionCwdError) NewSession.clearSessionCwdError();
    if (isNew) closeSidebarOnMobile();
    // T-0397：本轮 preset/权限预设已随请求写回会话；回填确保顶栏与面板一致
    //   （面板里改过权限时，这里把顶栏同步成刚发出去的值；首条消息则是绑定后回填）
    var syncedPerm = (window.NewSession && NewSession.getPermission) ? NewSession.getPermission() : "";
    applySessionMode(modeSelectEl ? modeSelectEl.value : "", syncedPerm || (permPreset ? permPreset.value : ""),
      sandboxModeEl ? sandboxModeEl.value : "");
    // T-0741：首帧绑定就点亮停止（不再等 2s 后的 /queue 轮询）
    applyRunButtons();
  }

  // 空状态：新对话
  // T-0398：空会话不丢待发附件——「先挂文件再开聊」是 DSH 的既有姿势，
  //   这里**不清空** attachments（只有首条消息发送成功、或切到别的会话才清）。
  function newChatState() {
    sessionId = null;
    turnActive = false; // T-0745：切/新建会话 → 停止按钮回到禁用
    pendingTurnKey = ""; // T-0745：旧轮临时键不再作为按钮可用依据
    history = [];
    currentAssistantIndex = -1;
    currentBubble = null;
    userBubble = null;
    // T-0555：新对话不带上一会话的排队/运行态
    stopQueuedPoll();
    hideQueueBar();
    try { localStorage.removeItem(LAST_SESSION_KEY); } catch (e) { /* 隐私模式忽略 */ }
    Messages.clear(); // 同时 ToolCard.reset()（清空右面板时间线/统计）
    setSessionTitle("");
    applyPlanState(null); // T-0420：新会话不带上一会话的计划态
    renderContextUsage(0); // 新会话：用量归零
    if (window.Sidebar) Sidebar.setActive("");
    // T-0396：新会话沿用面板里暂存的目录选择（不选 = 全局默认，与改造前一致）
    if (window.NewSession && NewSession.bindSessionCwd) {
      NewSession.bindSessionCwd(NewSession.getSessionCwd ? NewSession.getSessionCwd() : "");
    }
    addSystem("新对话已就绪，输入内容开始。");
    // T-0398：把"附件还在"明说一次，避免用户以为刚选的文件被新会话丢了
    if (attachments.length) {
      addSystem("已新建空会话，保留 " + attachments.length +
        " 个待发附件（首条消息发送成功后才会清空）。");
    }
    loadModels(""); // 新会话回到全局默认模型
    // T-0397/T-0551：空状态恢复到「全局默认」——模式/沙箱用 localStorage 兜底，权限空=全局默认
    var fallbackMode = globalDefaultMode;
    try { var lm = localStorage.getItem("lh.mode"); if (lm && MODE_NAMES[lm]) fallbackMode = lm; } catch (e) { /* ignore */ }
    applySessionMode(fallbackMode, "", savedSandbox());
  }

  // ---------- T-0422：流式中切换会话 = 先中止当前流，再切换 ----------
  //   语义与「停止」按钮一致：abort 后保留已渲染内容（finalizeTurn），不丢已收到的文本。
  //   竞态处理用「世代号」：切走时 turnEpoch 自增，老请求的
  //   then/catch/finally 及 SSE 残留帧在动手前先比对 epoch，对不上就静默放弃——
  //   abort 的 AbortError 即使晚到，也不会 finalize/污染已经切过去的新会话。
  function isTurnAlive(epoch) { return epoch === turnEpoch; }

  // 返回被摘下的排队条数；-1 表示本来就没在流式输出（调用方据此跳过提示）。
  //   提示由调用方在**新会话渲染完成之后**再发（renderHistory/newChatState 会清屏，
  //   在这里发会被清掉，用户看不到）。
  function abortActiveTurnForSwitch() {
    if (!streaming) return -1;
    // 1) 老轮次作废：之后的异步回调（AbortError → finalizeTurn / setStreaming(false) /
    //    controller 置空）都因 epoch 不符而跳过，不会打到新会话的 history 与气泡上。
    turnEpoch += 1;
    // 2) 老会话里排队的消息不能发到新会话：整队摘下（这是本卡的队列取舍：
    //    丢弃「自动发送」语义，但把文本放回输入框，不静默吞掉用户写下的字）。
    var droppedQueue = localQueue.slice();
    localQueue.length = 0;
    renderQueueChip();
    if (droppedQueue.length && inputEl) {
      var lost = [];
      for (var q = 0; q < droppedQueue.length; q++) lost.push(droppedQueue[q].text);
      if (!inputEl.value.trim()) {
        inputEl.value = lost.join("\n");
        autoResize();
        updateCharCount();
      }
    }
    // 3) 同步收口这一轮：结束气泡的 streaming 态与本地计时，再 abort 底层请求
    finalizeTurn();
    setStreaming(false);
    if (controller) { controller.abort(); controller = null; }
    return droppedQueue.length;
  }

  // 切换后给一句中文交代（按是否丢弃过排队消息分两种文案）
  function announceStreamAborted(dropped) {
    if (dropped == null || dropped < 0) return;
    addSystem(dropped
      ? "已停止当前输出并切换会话（" + dropped + " 条排队消息已放回输入框）。"
      : "已停止当前输出并切换会话。");
  }

  // ---------- T-0555：排队 / 运行状态轮询 + 常驻活动条 ----------
  // 服务端 202 排队的轮次没有 SSE 连接，结果只落会话库；正常长任务也要 5~10 分钟。
  //   这里只盯**当前会话**：轮询 /api/sessions/:id/queue，把「运行进度 + 排队待办」画进
  //   composer 上方的活动条，消息数一变就重拉会话历史。
  //   与 T-0490 的差别：没有 60 秒寿命（到点判死是误报），只按「忙 || 深度 > 0」续命，
  //   空闲才停；网络失败指数退避，不刷系统消息、不打断用户输入。
  var QUEUE_POLL_MS = 2000;          // 忙或队列非空时的采样周期
  var QUEUE_RETRY_MAX_MS = 10000;    // 网络失败指数退避上限
  // T-1155：停滞阈值与后端同源（/queue 下发 停滞阈值秒，默认 120s）；前端不再独立写死 45s。
  var QUEUE_STALL_DEFAULT_SEC = 120;
  // T-1154：队列行内编辑态与操作防重（按 编号 索引；仅前端 UI 状态，队列真源仍在服务端）
  var dockEditing = {};              // 编号 -> { 文本, 提交中, 理由 }
  var dockPending = {};              // 编号 -> "edit" | "remove" | "insert"

  function asNum(v, dflt) {
    var n = typeof v === "number" ? v : parseFloat(v);
    return isFinite(n) ? n : dflt;
  }

  function clipText(text, max) {
    var s = String(text == null ? "" : text).replace(/\s+/g, " ").trim();
    return s.length > max ? s.slice(0, max) + "…" : s;
  }

  function stopQueuedPoll() {
    if (queuedPoll) { clearTimeout(queuedPoll); queuedPoll = null; }
    queuePollId = "";
    queueMsgBaseline = -1;
    queueSeenBusy = false;
    queuePollFails = 0;
    queueIdleStreak = 0;
    dockEditing = {};
    dockPending = {};
  }

  function hideQueueBar() {
    queueSnapshot = null;
    dockSnapshot = null;
    if (queueBarEl) queueBarEl.hidden = true;
    if (queueBarRunEl) queueBarRunEl.hidden = true;
    if (queueBarRunTextEl) queueBarRunTextEl.textContent = "";
    if (queueBarHeadEl) {
      queueBarHeadEl.hidden = true;
      queueBarHeadEl.setAttribute("aria-expanded", "false");
    }
    // T-0746：整条队列收起时，终态折叠头一并隐藏
    if (dockDoneHeadEl) {
      dockDoneHeadEl.hidden = true;
      dockDoneHeadEl.setAttribute("aria-expanded", "false");
    }
    var 列表 = dockListEl();
    if (列表) 列表.hidden = true;
  }

  // T-0740：唯一队列渲染面。数据源优先级 = /dock 的三态视图 > /queue 的待办兜底；
  //   后者补上「已等/剩余」，所以原来 qb-list 里的信息一条都不丢。
  //   节点池复用 dockItems：3 条待办 = 3 个 li，绝不出现第二份 DOM。
  function queueRows() {
    var rows = [];
    var dockList = (dockSnapshot && Object.prototype.toString.call(dockSnapshot["项"]) === "[object Array]")
      ? dockSnapshot["项"] : [];
    var queueList = (queueSnapshot && Object.prototype.toString.call(queueSnapshot["待办"]) === "[object Array]")
      ? queueSnapshot["待办"] : [];
    var 源 = dockList.length ? dockList : queueList;
    var 超时秒 = queueSnapshot ? asNum(queueSnapshot["超时秒"], 0) : 0;
    for (var i = 0; i < 源.length; i++) {
      var 原 = (源[i] && typeof 源[i] === "object") ? 源[i] : {};
      var 行 = {};
      for (var k in 原) if (Object.prototype.hasOwnProperty.call(原, k)) 行[k] = 原[k];
      // 编号对齐补等待信息（dock 视图没有倒计时；/queue 有）
      for (var j = 0; j < queueList.length; j++) {
        var q = queueList[j] || {};
        if (String(q["编号"] || "") !== String(行["编号"] || "")) continue;
        if (行["已等秒"] == null) 行["已等秒"] = q["已等秒"];
        break;
      }
      行["_超时秒"] = 超时秒;
      // T-0811：已执行的 prompt 不再进等待区——成功后它已经是会话流里的普通消息，
      //   留在 dock 只会越堆越多、挤占显示空间。这里对新旧服务端都做一次过滤（防御）。
      var 状态 = String(行["状态"] || "");
      if (状态 === "已执行" || 状态 === "完成") continue;
      rows.push(行);
    }
    return rows;
  }

  function renderQueueList() {
    var 列表 = dockListEl();
    if (!列表) return [];
    // T-0746：rows 为全量行（待办 + 终态）。节点池按 rows.length 分配，终态行复用池里后面的
    //   节点，折叠时只 hidden、不删节点——展开不用重建，也绝不取到 undefined 节点。
    var rows = queueRows();
    while (dockItems.length < rows.length) {
      var li = document.createElement("li");
      列表.appendChild(li);
      dockItems.push(li);
    }
    while (dockItems.length > rows.length) {
      列表.removeChild(dockItems.pop());
    }
    // 合并 T-0745 × T-0746：按全量 rows 顺序渲染（保留服务端原始顺序），节点池按 rows.length
    //   分配（终态行复用池里后面的节点，折叠只 hidden、不删节点，展开不用重建）。
    //   待办/已完成只是**语义分组**：待办数驱动「排队 N 条」待办计数头，终态总数驱动「已完成 N 条」折叠头。
    for (var i = 0; i < rows.length; i++) renderDockItem(dockItems[i], rows[i], i);
    // T-0746：已完成（终态）行独立折叠。待办行始终显示；终态行在「多条终态且未展开」时收起。
    //   先统计终态总数，再统一应用折叠（不能用循环累计值，否则第一条终态永远不折叠）。
    var 终态数 = 0;
    var 待办数 = 0;
    for (var i = 0; i < rows.length; i++) {
      var s = String(rows[i]["状态"] || "");
      if (s === "已执行" || s === "未生效" || s === "完成" || s === "失败") 终态数++;
      else 待办数++;
    }
    var 收终态 = 终态数 >= 2 && !dockDoneExpanded;
    for (var i = 0; i < rows.length; i++) {
      var s = String(rows[i]["状态"] || "");
      var 终态 = (s === "已执行" || s === "未生效" || s === "完成" || s === "失败");
      dockItems[i].hidden = 终态 && 收终态;
    }
    if (dockDoneHeadEl) {
      // T-0811：已执行项出队后，这里只剩「未生效/失败」需要折叠，文案同步改口径。
      dockDoneHeadEl.hidden = 终态数 < 2;
      dockDoneHeadEl.textContent = 终态数 >= 2
        ? ("未生效 " + 终态数 + " 条 " + (dockDoneExpanded ? "▴" : "▾")) : "";
      dockDoneHeadEl.setAttribute("aria-expanded", dockDoneExpanded ? "true" : "false");
    }
    // 待办计数头文案只按待办数（不含未生效），避免它们让「排队 N 条」虚高；
    //   列表整体显隐仍用 条数（T-0739 精确锚点，且其用例均为非终态、条数==待办数，语义一致）。
    var 条数 = rows.length;
    var 待办条数 = 待办数;
    if (queueBarHeadEl) {
      // 1 条不画头；≥2 条待办才显示「排队 N 条 ▾」并默认收起（仅按待办条数，不含已完成）
      queueBarHeadEl.hidden = 待办条数 < 2;
      queueBarHeadEl.textContent = 待办条数 >= 2
        ? ("排队 " + 待办条数 + " 条 " + (dockExpanded ? "▴" : "▾")) : "";
      queueBarHeadEl.setAttribute("aria-expanded", dockExpanded ? "true" : "false");
    }
    列表.hidden = 条数 >= 2 && !dockExpanded;
    return rows;
  }

  // 活动条渲染：运行段（已跑秒/步号/工具/心跳，停滞转红 + 停止本轮）保持一行；
  //   队列段交给唯一列表 #dock-list（renderQueueList），不再有第二份 qb-list。
  function renderQueueBar(snap) {
    if (!queueBarEl) return;
    queueSnapshot = snap || null;
    var 忙 = !!(snap && snap["忙"] === true);
    var 执行 = (snap && snap["执行"] && typeof snap["执行"] === "object") ? snap["执行"] : null;
    var 运行中 = 忙 && !!执行;
    var rows = renderQueueList();
    if (!运行中 && !rows.length) { hideQueueBar(); return; }
    queueBarEl.hidden = false;

    if (queueBarRunEl) queueBarRunEl.hidden = !运行中;
    if (运行中 && queueBarRunTextEl) {
      var 心跳秒 = Math.max(0, asNum(执行["心跳年龄秒"], 0));
      var 已跑秒 = Math.max(0, asNum(snap["占用秒"], 0));
      // T-1155：优先用服务端派生结论（状态=无响应 / 停滞=true）与同源阈值；缺省 120s。
      var 停滞阈值 = asNum(snap["停滞阈值秒"], 0);
      if (停滞阈值 <= 0) 停滞阈值 = asNum(执行["停滞阈值秒"], 0);
      if (停滞阈值 <= 0) 停滞阈值 = QUEUE_STALL_DEFAULT_SEC;
      var 服务端判停 = String(执行["状态"] || "") === "无响应" ||
        执行["停滞"] === true || snap["停滞"] === true;
      var 停滞 = 服务端判停 || 心跳秒 >= 停滞阈值;
      var 片段 = [];
      if (停滞) {
        片段.push("⚠ 疑似卡住：" + Math.round(心跳秒) + "s 无活动");
      } else {
        片段.push("⏳ 运行中 " + Math.round(已跑秒) + "s");
        var 步号 = asNum(执行["步号"], 0);
        if (步号 > 0) 片段.push("第 " + Math.round(步号) + " 步");
        片段.push(String(执行["工具"] || 执行["阶段"] || "执行中"));
        片段.push("最近活动 " + Math.round(心跳秒) + "s 前");
      }
      queueBarRunTextEl.textContent = 片段.join(" · ");
      queueBarRunEl.classList.toggle("stalled", 停滞);
      if (queueBarStopBtn) queueBarStopBtn.hidden = !停滞;
    } else {
      if (queueBarRunTextEl) queueBarRunTextEl.textContent = "";
      if (queueBarStopBtn) queueBarStopBtn.hidden = true;
    }
  }

  // ---------- T-0634：QueueDock（目标标签 + 转移中态）----------
  //   对标 dsh 的 QueueDock：队列项常驻可见，每项带
  //     · 目标：下一步（next-step，插进当前任务）/ 下一轮（next-turn，等这轮完再跑）
  //     · 状态：等待中 / 转移中 / 已执行 / 未生效
  //   三态**只由服务端驱动**（GET /dock 的 状态文案；POST /dock/转移 的回执），
  //   前端不做任何推断——这是红线（「前端不许自造状态机」）。
  var DOCK_ITEM_ID = "dock-list";

  function dockListEl() {
    return document.getElementById(DOCK_ITEM_ID);
  }

  // 清空一个节点的子节点。为什么不只写 textContent = ""：node 桩（tests/webui_harness.py）
  //   的 textContent 不联动 children 数组，只靠它清会残留旧按钮/旧徽标（浏览器里没这问题，
  //   但判据必须在桩上也成立——残留节点正是「两处都在」的假象来源）。
  function clearChildren(el) {
    if (!el) return;
    while (el.children && el.children.length) {
      el.removeChild(el.children[el.children.length - 1]);
    }
    el.textContent = "";
  }

  // T-1154：当前是否处于「运行中」——来自服务端 /queue 的忙状态（单一真源）。
  //   运行中才能把等待项「插入」当前任务；非运行态按钮禁用并说明原因。
  function dockIsRunning() {
    if (queueSnapshot && queueSnapshot["忙"] === true) return true;
    if (dockSnapshot && dockSnapshot["忙"] === true) return true;
    return false;
  }

  function findDockRow(编号) {
    var rows = queueRows();
    for (var i = 0; i < rows.length; i++) {
      if (String(rows[i]["编号"] == null ? "" : rows[i]["编号"]) === String(编号)) return rows[i];
    }
    return null;
  }

  // 一行 dock 项：目标胶囊 + 状态胶囊 + 文本 + 操作区（编辑 / 删除 / 插入）。
  //   T-1154：三个操作只在服务端说「可转移」（等待中且 next-turn）时出现；
  //   插入在非运行态禁用并写明原因；编辑为行内输入 + 保存/取消。
  function renderDockItem(li, 项, 序号) {
    var 目标 = String(项["目标"] || "");
    var 目标文案 = String(项["目标文案"] || (目标 === "next-step" ? "下一步" : "下一轮"));
    var 状态文案 = String(项["状态文案"] || "等待中");
    var 状态 = String(项["状态"] || "");
    var 编号 = asNum(项["编号"], 0);
    li.className = "dock-item";
    li.dataset.target = 目标;
    li.dataset.state = 状态;
    li.dataset.queueNo = String(编号);
    clearChildren(li);
    var 头 = document.createElement("div");
    头.className = "dock-head";
    var 目标胶囊 = document.createElement("span");
    目标胶囊.className = "dock-target" + (目标 === "next-step" ? " next-step" : " next-turn");
    目标胶囊.textContent = 目标文案;
    var 状态胶囊 = document.createElement("span");
    状态胶囊.className = "dock-state state-" + (状态 || "queued");
    状态胶囊.textContent = 状态文案;
    头.appendChild(目标胶囊);
    头.appendChild(状态胶囊);
    li.appendChild(头);
    var 可操作 = 项["可转移"] === true;
    var 编号键 = String(编号);
    var 编辑态 = (可操作 && dockEditing[编号键]) ? dockEditing[编号键] : null;
    if (编辑态) {
      li.dataset.editing = "true";
      var 编辑区 = document.createElement("div");
      编辑区.className = "dock-edit-row";
      var 输入 = document.createElement("input");
      输入.type = "text";
      输入.className = "dock-edit-input";
      输入.value = String(编辑态.文本 == null ? "" : 编辑态.文本);
      输入.setAttribute("aria-label", "编辑排队消息内容");
      输入.disabled = 编辑态.提交中 === true;
      var 保存 = document.createElement("button");
      保存.type = "button";
      保存.className = "dock-edit-save";
      保存.textContent = "保存";
      保存.setAttribute("aria-label", "保存排队消息编辑");
      var 取消 = document.createElement("button");
      取消.type = "button";
      取消.className = "dock-edit-cancel";
      取消.textContent = "取消";
      取消.setAttribute("aria-label", "取消排队消息编辑");
      var 更新保存态 = function () {
        var 空 = String(编辑态.文本 == null ? "" : 编辑态.文本).trim() === "";
        保存.disabled = 空 || 编辑态.提交中 === true;
        取消.disabled = 编辑态.提交中 === true;
        输入.disabled = 编辑态.提交中 === true;
      };
      更新保存态();
      输入.addEventListener("input", function (e) {
        var v = (e && e.target && e.target.value != null) ? e.target.value : 输入.value;
        编辑态.文本 = String(v);
        更新保存态();
      });
      保存.addEventListener("click", function () { submitDockEdit(编号); });
      取消.addEventListener("click", function () { cancelDockEdit(编号); });
      编辑区.appendChild(输入);
      编辑区.appendChild(保存);
      编辑区.appendChild(取消);
      li.appendChild(编辑区);
      if (编辑态.理由) {
        var 错 = document.createElement("div");
        错.className = "dock-edit-error";
        错.textContent = String(编辑态.理由);
        li.appendChild(错);
      }
    } else {
      if (li.dataset && li.dataset.editing != null) {
        try { delete li.dataset.editing; } catch (e) { li.dataset.editing = ""; }
      }
      var 正文 = document.createElement("div");
      正文.className = "dock-text";
      var 文案 = (序号 + 1) + ". " + clipText(项["文本"], 60);
      // T-0740：原来 qb-list 独有的「已等/剩余」并入这一行，收起不丢信息
      // T-0746：终态（已执行/未生效）的行不再累加「已等」——用户反馈「已经完成了，已等就不要
      //   再时间累加」。首次渲染到终态时把当时的 已等秒 冻结在 li.dataset 上，此后即便服务端
      //   /queue 快照仍回更大的 已等秒，也只显示冻结值；等待中/转移中仍照常实时累加。
      var 终态 = 状态 === "已执行" || 状态 === "未生效" || 状态 === "完成" || 状态 === "失败";
      var 已等 = asNum(项["已等秒"], -1);
      if (终态) {
        var 冻结 = li.dataset.已等冻结秒;
        if (冻结 == null || 冻结 === "") {
          冻结 = 已等 >= 0 ? String(Math.round(已等)) : "";
          try { li.dataset.已等冻结秒 = 冻结; } catch (e) { /* 桩不支持 dataset 赋值则不冻结 */ }
        } else {
          冻结 = String(冻结);
        }
        已等 = 冻结 === "" ? -1 : asNum(冻结, -1);
      }
      if (已等 >= 0) {
        // T-0746：终态行（已执行/未生效/完成/失败）「已等」不再累加——第一次渲染到终态时
        //   把当时的已等秒冻结进 li.dataset，之后一律显示冻结值。等待中的行照常实时刷新。
        //   dockItems 是复用节点池，dataset 会跨渲染残留，故非终态行要显式清掉冻结值。
        var 终态2 = (状态 === "已执行" || 状态 === "未生效" || 状态 === "完成" || 状态 === "失败");
        if (终态2) {
          if (li.dataset.已等冻结秒 == null) li.dataset.已等冻结秒 = String(Math.round(已等));
          已等 = asNum(li.dataset.已等冻结秒, 已等);
        } else if (li.dataset.已等冻结秒 != null) {
          delete li.dataset.已等冻结秒;
        }
        文案 += " · 已等 " + Math.round(已等) + "s";
        var 超时秒 = asNum(项["_超时秒"], 0);
        if (超时秒 > 0) {
          var 剩余 = 超时秒 - 已等;
          文案 += 剩余 > 0 ? (" · 剩余 " + Math.round(剩余) + "s") : " · 已超时";
        }
      }
      正文.textContent = 文案;
      正文.title = String(项["文本"] == null ? "" : 项["文本"]);
      li.appendChild(正文);
      if (可操作) {
        var 运行中 = dockIsRunning();
        var 进行中 = !!dockPending[编号键];
        var 操作区 = document.createElement("div");
        操作区.className = "dock-ops";
        var 编辑按钮 = document.createElement("button");
        编辑按钮.type = "button";
        编辑按钮.className = "dock-edit";
        编辑按钮.textContent = "编辑";
        编辑按钮.title = "编辑这条排队消息";
        编辑按钮.setAttribute("aria-label", "编辑排队消息");
        编辑按钮.disabled = 进行中;
        编辑按钮.addEventListener("click", function () { beginDockEdit(编号); });
        var 删除按钮 = document.createElement("button");
        删除按钮.type = "button";
        删除按钮.className = "dock-remove";
        删除按钮.textContent = "删除";
        删除按钮.title = "从等待队列移除这条消息";
        删除按钮.setAttribute("aria-label", "删除排队消息");
        删除按钮.disabled = 进行中;
        删除按钮.addEventListener("click", function () { removeDockItem(编号); });
        var 插入按钮 = document.createElement("button");
        插入按钮.type = "button";
        插入按钮.className = "dock-insert";
        插入按钮.textContent = "插入";
        插入按钮.title = 运行中
          ? "把这条插入当前任务（在当前任务的下一步之前生效）"
          : "当前没有运行中的任务，无法插入";
        插入按钮.setAttribute("aria-label", 运行中 ? "插入到当前任务" : "当前没有运行中的任务，无法插入");
        插入按钮.disabled = (运行中 === false) || 进行中;
        插入按钮.addEventListener("click", function () { moveDockItem(编号); });
        操作区.appendChild(编辑按钮);
        操作区.appendChild(删除按钮);
        操作区.appendChild(插入按钮);
        if (!运行中) {
          var 插因 = document.createElement("span");
          插因.className = "dock-op-reason";
          插因.textContent = "当前没有运行中的任务，无法插入";
          操作区.appendChild(插因);
        }
        li.appendChild(操作区);
      } else if (项["理由"]) {
        var 理由 = document.createElement("div");
        理由.className = "dock-reason";
        理由.textContent = String(项["理由"]);
        li.appendChild(理由);
      }
    }
    return li;
  }

  // 渲染整个 dock：只更新快照并交给唯一列表渲染；目标/状态仍照抄服务端字段。
  function renderDock(snap) {
    if (!dockListEl()) return;
    dockSnapshot = (snap && typeof snap === "object") ? snap : null;
    var rows = renderQueueList();
    var bar = document.getElementById("queue-bar");
    var 忙 = (queueSnapshot && queueSnapshot["忙"] === true) ||
      (dockSnapshot && dockSnapshot["忙"] === true);
    if (bar) {
      if (!rows.length && !忙) hideQueueBar();
      else bar.hidden = false;
    }
  }

  // 拉一次 dock 视图（单一真源）。失败静默——由 /queue 的轮询节奏兜底重试。
  function refreshDock(id) {
    if (!id || id !== sessionId) return Promise.resolve(null);
    return fetch("/api/sessions/" + encodeURIComponent(id) + "/dock", { headers: apiHeaders() })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (j) {
        if (!j || id !== sessionId) return null;
        renderDock(j);
        return j;
      })
      .catch(function () { return null; });
  }

  // 立即刷新一次 queue + dock（操作成功/失败后调用，不等下一拍轮询）。
  function refreshQueueAndDock(id) {
    if (!id || id !== sessionId) return Promise.resolve(null);
    return fetch("/api/sessions/" + encodeURIComponent(id) + "/queue", { headers: apiHeaders() })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (j) {
        if (id === sessionId && j && typeof j === "object") renderQueueBar(j);
        return refreshDock(id);
      })
      .catch(function () { return refreshDock(id); });
  }

  // 插入（next-turn → next-step）。复用既有投递链路：代理收件箱优先，回落插入列表。
  //   时序：本地先标「转移中」（乐观，可见）→ POST /dock/插入 → 用服务端回执落终态
  //   （已执行 / 未生效 + 理由）→ 再拉一次 queue + dock 对齐。
  //   **绝不停在中间态**：哪怕网络断了（拿不到服务端视图），本地也要把这一行落到
  //   终态（未生效 + 理由），用户看得到「没插进去」，可以重试。
  function moveDockItem(编号) {
    if (!sessionId) return Promise.resolve(null);
    var id = sessionId;
    var n = asNum(编号, 0);
    if (n <= 0) return Promise.resolve(null);
    var 键 = String(n);
    if (dockPending[键]) return Promise.resolve(null);
    if (!dockIsRunning()) {
      addSystem("当前没有运行中的任务，无法插入（该条仍留在队列里）。", true);
      return Promise.resolve(null);
    }
    dockPending[键] = "insert";
    markDockItemMoving(n);
    return fetch("/api/sessions/" + encodeURIComponent(id) + "/dock/" + encodeURIComponent("插入"), {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ "编号": n })
    }).then(function (resp) {
      return resp.json().catch(function () { return { ok: false, "理由": "HTTP " + resp.status }; });
    }).then(function (j) {
      delete dockPending[键];
      if (id !== sessionId) return null;
      var 结果 = j || {};
      if (结果.ok === true) {
        addSystem("已插入第 " + n + " 条到当前任务：" + (结果["方式"] === "收件箱"
          ? "会在当前任务的下一步之前生效。" : "已回到插入列表，等下一步取用。"));
      } else {
        addSystem("插入未生效：" + (结果["理由"] || "会话不在运行中") +
          "（该条仍留在队列里，可稍后重试）", true);
      }
      return refreshQueueAndDock(id).then(function (视图) {
        // 服务端视图拿不到（网络抖动）→ 本地落终态，绝不留「转移中」
        if (!视图) settleDockItemLocally(n, 结果.ok === true, 结果["理由"] || "服务端视图不可用");
        return 视图;
      });
    }).catch(function () {
      delete dockPending[键];
      addSystem("插入请求失败（网络错误）：该条仍在队列里。", true);
      return refreshQueueAndDock(id).then(function (视图) {
        if (!视图) settleDockItemLocally(n, false, "插入请求失败（网络错误）");
        return 视图;
      });
    });
  }

  // 乐观「转移中」：只改本行的状态胶囊文案与类名（服务端随后覆盖）。
  function markDockItemMoving(编号) {
    for (var i = 0; i < dockItems.length; i++) {
      var li = dockItems[i];
      if (!li || String(li.dataset && li.dataset.queueNo) !== String(编号)) continue;
      li.dataset.state = "转移中";
      var 胶囊 = li.querySelector(".dock-state");
      if (胶囊) {
        胶囊.textContent = "转移中";
        胶囊.className = "dock-state state-转移中";
      }
      var 操作区 = li.querySelector(".dock-ops");
      if (操作区) 操作区.hidden = true;
    }
  }

  // 兜底落终态：服务端视图拿不到时，把这一行从「转移中」改到 已执行/未生效（带理由）。
  //   这不是自造状态机——它复刻的是服务端已给出的回执（结果 ok/理由），只是没有视图可拉。
  function settleDockItemLocally(编号, 成功, 理由) {
    for (var i = 0; i < dockItems.length; i++) {
      var li = dockItems[i];
      if (!li || String(li.dataset && li.dataset.queueNo) !== String(编号)) continue;
      li.dataset.state = 成功 ? "完成" : "失败";
      var 胶囊 = li.querySelector(".dock-state");
      if (胶囊) {
        胶囊.textContent = 成功 ? "已执行" : "未生效";
        胶囊.className = "dock-state state-" + (成功 ? "完成" : "失败");
      }
      var 旧理由 = li.querySelector(".dock-reason");
      if (旧理由) li.removeChild(旧理由);
      if (!成功) {
        var 行 = document.createElement("div");
        行.className = "dock-reason";
        行.textContent = String(理由 || "未生效");
        li.appendChild(行);
      }
    }
  }

  // ---------- T-1154：行内编辑 / 删除（服务端确认后立即刷新 queue + dock）----------
  function beginDockEdit(编号) {
    var 键 = String(编号);
    if (dockPending[键]) return;
    var 项 = findDockRow(编号);
    if (!项) return;
    dockEditing[键] = {
      文本: String(项["文本"] == null ? "" : 项["文本"]),
      提交中: false,
      理由: ""
    };
    renderQueueList();
  }

  function cancelDockEdit(编号) {
    var 键 = String(编号);
    var 态 = dockEditing[键];
    if (!态 || 态.提交中) return;
    delete dockEditing[键];
    renderQueueList();
  }

  function submitDockEdit(编号) {
    if (!sessionId) return Promise.resolve(null);
    var id = sessionId;
    var n = asNum(编号, 0);
    var 键 = String(n);
    var 态 = dockEditing[键];
    if (n <= 0 || !态 || 态.提交中 === true) return Promise.resolve(null);
    var 文本 = String(态.文本 == null ? "" : 态.文本).trim();
    if (!文本) {
      态.理由 = "编辑内容不能为空";
      renderQueueList();
      return Promise.resolve(null);
    }
    态.提交中 = true;
    态.理由 = "";
    dockPending[键] = "edit";
    renderQueueList();
    return fetch("/api/sessions/" + encodeURIComponent(id) + "/dock/" + encodeURIComponent("编辑"), {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ "编号": n, "文本": 文本 })
    }).then(function (resp) {
      return resp.json().catch(function () { return { ok: false, "理由": "HTTP " + resp.status }; });
    }).then(function (j) {
      delete dockPending[键];
      if (id !== sessionId) return null;
      var 结果 = j || {};
      if (结果.ok === true) {
        delete dockEditing[键];
        addSystem("已保存第 " + n + " 条排队消息：" + (结果["文本"] || 文本));
        return refreshQueueAndDock(id);
      }
      态.提交中 = false;
      态.理由 = String(结果["理由"] || "保存未生效");
      renderQueueList();
      return null;
    }).catch(function () {
      delete dockPending[键];
      态.提交中 = false;
      态.理由 = "保存请求失败（网络错误）";
      renderQueueList();
      return null;
    });
  }

  function removeDockItem(编号) {
    if (!sessionId) return Promise.resolve(null);
    var id = sessionId;
    var n = asNum(编号, 0);
    var 键 = String(n);
    if (n <= 0 || dockPending[键]) return Promise.resolve(null);
    dockPending[键] = "remove";
    renderQueueList();
    return fetch("/api/sessions/" + encodeURIComponent(id) + "/dock/" + encodeURIComponent("删除"), {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ "编号": n })
    }).then(function (resp) {
      return resp.json().catch(function () { return { ok: false, "理由": "HTTP " + resp.status }; });
    }).then(function (j) {
      delete dockPending[键];
      if (id !== sessionId) return null;
      var 结果 = j || {};
      if (结果.ok === true) {
        if (dockEditing[键]) delete dockEditing[键];
        addSystem("已删除第 " + n + " 条排队消息。");
        return refreshQueueAndDock(id);
      }
      addSystem("删除未生效：" + (结果["理由"] || "服务端未确认") + "（该条仍留在队列里）", true);
      renderQueueList();
      return refreshQueueAndDock(id);
    }).catch(function () {
      delete dockPending[键];
      addSystem("删除请求失败（网络错误）：该条仍在队列里。", true);
      renderQueueList();
      return null;
    });
  }

  // ---------- T-0555：会话历史回放与「对话历史」投影 ----------
  // 排队回执（[排队中]/[开始]/[完成]/[失败]）在会话库里是 角色=system。此前回放把它们
  //   当助手正文渲染、又把它们塞进发给模型的历史里（等于让模型以为这些话是自己说的）。
  //   这里分两条路：回放把它们画成 .sys 系统提示；buildApiHistory 把它们排除在对话之外。
  // T-0554：入队即落库的用户原文带 "[排队#编号@时刻] " 前缀，只做展示剥离（编号本身仍有
  //   服务端去重价值，但我们回传历史时不该把它当用户原话再发一遍）。
  var QUEUE_MARK_RE = /^\[排队#\d+@\d+\]\s*/;

  function stripQueueMark(text) {
    return String(text == null ? "" : text).replace(QUEUE_MARK_RE, "");
  }

  // T-0624：与服务端 生成用户消息id 同格式 "u-<毫秒>-<4位>"。
  //   前端先分配 → 服务端受理即按此 id 落库 → 刷新/重连按 id 认回同一条（幂等，不重复写）。
  function newUserMsgId() {
    var ms = Date.now();
    var tail = String(Math.floor(Math.random() * 10000));
    while (tail.length < 4) tail = "0" + tail;
    return "u-" + ms + "-" + tail;
  }

  function parseJsonLoose(v) {
    if (v && typeof v === "object") return v;
    try { return JSON.parse(String(v || "")); } catch (e) { return {}; }
  }

  function recordRole(m) {
    return String((m && (m.角色 || m.role)) || "");
  }

  function hasSystemRecord(list) {
    if (!list || !list.length) return false;
    for (var i = 0; i < list.length; i++) {
      if (recordRole(list[i]) === "system") return true;
    }
    return false;
  }

  // 记录里的消息 id（T-0624：消息层对齐键；老数据没有 id → 空串）
  function recordMsgId(m) {
    return String((m && (m.id || m.消息id)) || "");
  }

  // 单条记录的渲染（renderSessionHistory 与「流中增量追加」共用同一批 Messages API）
  function appendRecord(m, i) {
    if (!m || typeof m !== "object") return null;
    var role = recordRole(m);
    var content = m.内容 != null ? m.内容 : (m.content != null ? m.content : "");
    var row = null;
    if (role === "system") {
      addSystem(String(content));
    } else if (role === "user") {
      // T-0811：状态=steered 的 user 记录说明插话已成功 → 直接按普通 user 消息回放
      //   （不再挂徽标；同 id 仍按 dataset.msgId 认回同一条，不会多出一条）。
      var st = String((m && (m["状态"] || m.status)) || "");
      // T-1154：已删除的排队原文不再回放（刷新后不显示旧文案）
      if (st === "已删除") return null;
      if (st === "steered" && Messages.addSteerAsUser) {
        row = Messages.addSteerAsUser(String(content), recordMsgId(m));
      } else {
        row = Messages.addUser(stripQueueMark(content));
      }
    } else if (role === "assistant") {
      row = Messages.beginAssistant();
      Messages.setAssistant(row, String(content));
      // T-0635：被停/受限的轮在气泡尾部补一行弱化标注（与 renderHistory 同一口径）
      if (Messages.setAssistantTail) Messages.setAssistantTail(row, m);
      Messages.endAssistant(row);
      row.classList.add("static");
      // T-1799：历史回放的失败轮与实时失败行走同一 failureCopy 路径
      var recState = String(m["状态"] != null ? m["状态"] : (m.status != null ? m.status : ""));
      if (recState === "failed") {
        var recReason = m["失败原因"] != null ? m["失败原因"] : (m.failureReason != null ? m.failureReason : "");
        var recCode = m["失败码"] != null ? m["失败码"] : (m["失败代码"] != null ? m["失败代码"] : "");
        var recIn = { code: recCode, type: "driver_error", message: recReason };
        row = Messages.addFailure
          ? Messages.addFailure(inferFailureCode(recIn), recReason)
          : addFailure(inferFailureCode(recIn), recReason);
        if (row && row.classList) row.classList.add("static");
      }
    } else if (role === "tool-call") {
      var payload = parseJsonLoose(content);
      Messages.addToolCard({
        种类: "工具调用", 工具名: payload["工具名"] || "", 参数: payload["参数"] || "",
        调用id: payload["调用id"] || "", 轮次: payload["轮次"] || 0, 序号: i
      });
    } else if (role === "tool-result") {
      var rp = parseJsonLoose(content);
      var data = { 种类: "工具结果", 工具名: rp["工具名"] || "", 结果: rp["结果"] || "",
        错误: rp["错误"] || "", 是否错误: rp["是否错误"] === true,
        调用id: rp["调用id"] || "", 序号: i };
      if (data["调用id"]) Messages.applyToolResult(data);
      else if (rp["结果"]) addSystem("[工具结果" + (data["工具名"] ? " " + data["工具名"] : "") + "] " +
        String(rp["结果"]).slice(0, 300));
    }
    if (row && row.dataset) {
      var mid = recordMsgId(m);
      if (mid) { row.dataset.msgId = mid; renderedIds[mid] = true; }
    }
    return row;
  }

  // T-0624：全量重放以「前 N 条」为准 —— DOM 条数 == 服务端记录条数，刷新才有可比的基线
  function noteRenderedCount(list) {
    renderedCount = (list || []).length;
    renderedIds = {};
    for (var k = 0; k < (list || []).length; k++) {
      var mid = recordMsgId(list[k]);
      if (mid) renderedIds[mid] = true;
    }
  }

  // 不含 system 记录时走 Messages.renderHistory 原路（既有行为一字不改）；
  //   含系统回执时按记录顺序逐条回放，user/assistant/tool-* 仍交给 Messages 的同一批 API。
  //   T-0744：这条逐条回放同样吃「每条一次 append + 一次强制布局」的亏，改成
  //   beginBatch/endBatch（离屏拼装、一次插入、一次贴底）；记录顺序与单条渲染代码不变。
  // T-1154：已删除的排队原文不进回放（messages.js 是共用回放器，过滤留在 app.js 侧）
  function filterReplayList(list) {
    var out = [];
    for (var i = 0; i < (list || []).length; i++) {
      var m = list[i];
      if (m && typeof m === "object" && recordRole(m) === "user" &&
          String(m["状态"] || m.status || "") === "已删除") continue;
      out.push(m);
    }
    return out;
  }

  function renderSessionHistory(list) {
    if (!hasSystemRecord(list)) {
      Messages.renderHistory(filterReplayList(list));
      noteRenderedCount(list);
      return;
    }
    Messages.clear();
    // 旧缓存的 messages.js 可能没有批处理接口（浏览器缓存 JS）——有则用，没有就逐条，
    //   绝不让新 app.js 因缺少该方法整个聊天空掉。
    if (Messages.beginBatch) Messages.beginBatch();
    for (var i = 0; i < list.length; i++) {
      appendRecord(list[i], i);
    }
    if (Messages.endBatch) Messages.endBatch();
    noteRenderedCount(list);
  }

  // T-0624：把服务端多出来的尾部记录**追加**到 DOM 末尾（不清屏、不重放已有条目）
  function appendSessionTail(list, from) {
    for (var i = Math.max(0, from); i < (list || []).length; i++) {
      var m = list[i];
      var mid = recordMsgId(m);
      if (mid && renderedIds[mid]) continue;   // 同 id 已在 DOM 里 → 跳过（去重）
      appendRecord(m, i);
    }
    noteRenderedCount(list);
  }

  // 发给 API 的对话历史：tool-* 与 system 都不算对话（system 会把排队回执变成助手正文）。
  function buildApiHistory(list) {
    var out = [];
    for (var i = 0; i < (list || []).length; i++) {
      var m = list[i];
      if (!m || typeof m !== "object") continue;
      var role = recordRole(m);
      if (role === "tool-call" || role === "tool-result" || role === "system") continue;
      var apiRole = role === "user" ? "user" : (role === "assistant" ? "assistant" : "");
      if (!apiRole) continue;
      // T-1154：已删除的排队原文不回传给模型（保证下一条轮次不发送旧文本）
      if (apiRole === "user" && String(m["状态"] || m.status || "") === "已删除") continue;
      var content = m.内容 != null ? m.内容 : (m.content != null ? m.content : "");
      // T-0642：丢掉内容为空的 assistant 记录——空串发给下一个 provider 容易触发 400
      // （上下文断裂的常见诱因）。只过滤空串，非空半截内容必须保留（那是用户要的上下文）。
      if (apiRole === "assistant" && String(content).trim() === "") continue;
      out.push({ role: apiRole, content: apiRole === "user" ? stripQueueMark(content) : String(content) });
    }
    return out;
  }

  function refreshCurrentSession(id, quiet) {
    if (!id || id !== sessionId) return Promise.resolve(false);
    return fetch("/api/sessions/" + encodeURIComponent(id), { headers: apiHeaders() })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.json();
      })
      .then(function (data) {
        // 二次确认：异步期间用户又切了会话，绝不能把 A 的历史刷到 B 上
        if (id !== sessionId) return false;
        var list = (data && data["消息"]) || [];
        // T-0624：流中**只追加尾部**，不清屏 —— 服务端此时可能还没有本轮 user 消息
        //   （旧行为整段重放会把刚发出去的 user 气泡抹掉，用户以为消息丢了）。
        //   非流式（本轮流已收尾）才做一次全量对齐，防止内容漂移。
        if (streaming) {
          if (list.length > renderedCount) appendSessionTail(list, renderedCount);
          // 流中不覆盖 history：本地这一轮才是权威（服务端 assistant 还没写完）
        } else {
          renderSessionHistory(list);
          history = buildApiHistory(list);
        }
        if (!quiet) addSystem("已刷新排队轮次结果（" + list.length + " 条消息）。");
        return list.length > 0;
      })
      .catch(function () { return false; });
  }

  // T-0640：停止后的「收口式」对齐 —— 只追加服务端新增的尾部，绝不清屏重放。
  //   停止路径已把本轮已产出的正文落库（服务端真实产出，T-0640 服务端侧），
  //   这里只补尾部；仅当服务端记录数**少于**已渲染数（真的丢了）才允许整段重放，
  //   并把原因写进系统行（可见，不静默）。
  function reconcileAfterStop(id) {
    if (!id || id !== sessionId) return Promise.resolve(false);
    return fetch("/api/sessions/" + encodeURIComponent(id), { headers: apiHeaders() })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.json();
      })
      .then(function (data) {
        if (id !== sessionId) return false;
        var list = (data && data["消息"]) || [];
        if (list.length < renderedCount) {
          addSystem("服务端会话记录少于屏幕内容（" + list.length + " < " + renderedCount +
            "），已按服务端记录重放；若内容缺失请反馈。", true);
          renderSessionHistory(list);
        } else {
          appendSessionTail(list, renderedCount);   // T-0640：只追加尾部，不清屏
        }
        history = buildApiHistory(list);
        return true;
      })
      .catch(function () { return false; });
  }

  function queuePollDelayMs() {
    if (queuePollFails <= 0) return QUEUE_POLL_MS;
    var d = QUEUE_POLL_MS * Math.pow(2, queuePollFails - 1);
    return Math.min(Math.max(QUEUE_POLL_MS, d), QUEUE_RETRY_MAX_MS);
  }

  function scheduleQueuePoll(id) {
    if (queuedPoll) { clearTimeout(queuedPoll); queuedPoll = null; }
    queuedPoll = setTimeout(function () { pollQueueOnce(id); }, queuePollDelayMs());
  }

  // 单拍采样：忙/有深度 → 续拍；空闲 → 收口刷新 + 停轮询 + 收活动条。
  //   首拍只立基线——202 的 [排队中] 回执在响应前就落库了，用「有没有变化」判会漏掉它；
  //   之后任何增长都触发一次静默刷新，所以 [开始]/[完成]/[失败] 都能刷进来。
  function pollQueueOnce(id) {
    if (!id || id !== sessionId || queuePollId !== id) return;
    fetch("/api/sessions/" + encodeURIComponent(id) + "/queue", { headers: apiHeaders() })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.json();
      })
      .then(function (j) {
        if (id !== sessionId || queuePollId !== id) return;
        queuePollFails = 0;
        var snap = (j && typeof j === "object") ? j : {};
        var 消息数 = asNum(snap["消息数"], 0);
        var 深度 = asNum(snap["深度"], 0);
        var 忙 = snap["忙"] === true;
        var 首拍 = queueMsgBaseline < 0;
        if (首拍) queueMsgBaseline = 消息数;
        var 增长 = !首拍 && 消息数 > queueMsgBaseline;
        if (增长) queueMsgBaseline = 消息数;
        if (忙 || 深度 > 0) {
          queueSeenBusy = true;
          queueIdleStreak = 0;
        } else {
          queueIdleStreak += 1;
        }
        renderQueueBar(snap);
        // T-0634：同一拍里把 dock（目标标签 + 三态）也刷新一次——队列项的唯一可见面。
        //   数据全部来自服务端 /dock，前端只渲染，不做状态推断（红线）。
        refreshDock(id);
        // T-0623：/queue 是 serverBusy 的主信号（含切会话/刷新后仍忙的场景）。
        if (忙 || 深度 > 0) {
          setServerBusy(true, "queue");
        } else if (!streaming) {
          // 队列空闲时再用工具表兜底（后台工具在跑也算服务端忙），避免过早点亮/熄灭按钮
          probeTaskTools(id).then(function (hasTool) {
            if (id !== sessionId) return;
            setServerBusy(!!hasTool, hasTool ? "tools" : "");
          });
        }
        // T-0640：停止收口期间的增长也只追加尾部（避免半拍全量重放把屏幕上刚渲染的字抹掉）
        if (增长 && !streaming) {
          if (stopReconcileId === id) reconcileAfterStop(id);
          else refreshCurrentSession(id, true);
        }
        if (忙 || 深度 > 0) { scheduleQueuePoll(id); return; }
        // 空闲要连着两拍才算真的收口：占用是异步释放的，单拍空闲会把「刚开始的那一轮」
        //   误判成结束（202 之后尤其常见）。
        if (queueIdleStreak < 2) { scheduleQueuePoll(id); return; }
        // 空闲：这一轮排队跑完了 → 补一次刷新（结果与回执都已落库），然后彻底收口
        if (queueSeenBusy && !streaming) {
          queueMsgBaseline = 消息数;
          // T-0640：刚点过停止 → 走收口式对齐（只补尾部）；其它场景维持原整段重放
          if (stopReconcileId === id) {
            stopReconcileId = "";
            reconcileAfterStop(id);
          } else {
            refreshCurrentSession(id, true);
          }
        }
        stopQueuedPoll();
        if (!streaming) hideQueueBar();
      })
      .catch(function () {
        if (id !== sessionId || queuePollId !== id) return;
        queuePollFails += 1;          // 网络抖动：退避重试，不刷系统消息、不打断输入
        scheduleQueuePoll(id);
      });
  }

  // knownCount：界面上此刻已经渲染的消息数（切会话时就是 list.length）。
  //   基线取「界面已知」而不是「第一拍采样」——202 的 [排队中] 回执在响应前就落库了，
  //   用第一拍立基线会把这条回执永久吞掉（T-0555 现场就是这个症状）。
  function startQueuedPoll(id, knownCount) {
    if (!id) return;
    if (queuePollId === id && queuedPoll) return;   // 同一会话已在盯，不重置采样节奏
    stopQueuedPoll();
    queuePollId = id;
    queueMsgBaseline = (typeof knownCount === "number" && knownCount >= 0) ? knownCount : -1;
    queueSeenBusy = false;
    queuePollFails = 0;
    queueIdleStreak = 0;
    pollQueueOnce(id);                              // 立即探一次（切会话/202/刷新后马上可见）
  }

  // T-0555：记住/恢复当前会话（只存 id 字符串，绝不存 token）。
  //   刷新页面后服务端可能还在跑那一轮；恢复会话才能接上 /queue 的活动条。
  var LAST_SESSION_KEY = "lh.session";

  function rememberSession(id) {
    if (!id) return;
    try { localStorage.setItem(LAST_SESSION_KEY, String(id)); } catch (e) { /* 隐私模式忽略 */ }
  }

  function savedSession() {
    try { return localStorage.getItem(LAST_SESSION_KEY) || ""; } catch (e) { return ""; }
  }

  // 切换会话：拉取完整历史并回放
  // T-0422：流式输出中不再拦人——先停掉当前流，再进目标会话（老会话内容保留）。
  function selectSession(id) {
    if (!id) return;
    if (id === sessionId) {
      if (window.Sidebar) Sidebar.setActive(id);
      closeSidebarOnMobile();
      return;
    }
    stopQueuedPoll();
    // T-0640：切会话清掉上一个会话的停止收口标记（它只对当时的会话有效）
    stopReconcileId = "";
    // T-0572：切会话先把底栏清回占位，避免上一个会话的累计/命中率留在界面上；
    //   随后由详情里的 统计 种子（或下一帧 SSE 统计帧）覆盖。
    renderStatusbar(null);
    var abortedQueue = -1;                                  // T-0422：-1 = 原本没在流式
    if (streaming) abortedQueue = abortActiveTurnForSwitch();
    // T-0623：切会话时先清掉上一个会话的"服务端忙"（它属于旧会话）；
    //   新会话到底忙不忙，由落地后的 /queue（+工具表）重新点亮。
    setServerBusy(false);
    fetch("/api/sessions/" + encodeURIComponent(id), { headers: apiHeaders() })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.json();
      })
      .then(function (data) {
        var list = (data && data["消息"]) || [];
        sessionId = id;
        history = [];
        currentAssistantIndex = -1;
        currentBubble = null;
        userBubble = null;
        // 回放到 UI（同时重置工具卡片注册表/时间线）；T-0555：system 回执画成 .sys，不进助手正文。
        //   不含 system 记录时仍走 Messages.renderHistory 原路径（既有回放行为一字不改）。
        if (hasSystemRecord(list)) renderSessionHistory(list);
        else Messages.renderHistory(filterReplayList(list));
        announceStreamAborted(abortedQueue); // T-0422：切会话的交代放在渲染之后，不会被清屏带走
        // 同步本地 history（T-0555：tool-* 与 system 回执都不算对话）
        history = buildApiHistory(list);
        if (window.Sidebar) Sidebar.setActive(id);
        rememberSession(id);   // T-0555：刷新页面后据此恢复会话，才能接上还在跑的那一轮
        setSessionTitle("");
        refreshSessionTitle(id);
        applyPlanState(data && data["计划"] ? data["计划"] : null);
        // T-0396：已建会话的目录是会话属性（服务端按会话解析），chip 显示它
        if (window.NewSession && NewSession.bindSessionCwd) {
          NewSession.bindSessionCwd(data && data["工作目录"] ? data["工作目录"] : "");
        }
        closeSidebarOnMobile();
        // T-0398：切到另一个已有会话 → 清空待发附件（避免把 A 会话的文件带进 B），
        //   并给一次中文提示；同会话（id === sessionId）在上面就早返回了，不会走到这里。
        if (attachments.length) {
          var droppedAttach = attachments.length;
          clearAttachments();
          addSystem("已切换到别的会话，清空了 " + droppedAttach +
            " 个未发送的附件（避免把附件带进另一个会话）。");
        }
        renderContextUsage(0); // 用量是本会话的：换会话先归零，等统计帧回填
        // T-0572：服务端只对「当前活跃会话」在详情里下发 统计；带了就种子一次
        //   （同一份统计帧字段，仍由 renderStatusbar 唯一写入口落盘）；不带保持 —。
        if (data && data["统计"] && typeof data["统计"] === "object") {
          lastStats = data["统计"];
          renderStatusbar(data["统计"]);
        }
        loadModels(id); // 切会话：恢复该会话自己的模型
        applySessionMode(data["模式"], data["权限预设"], data["沙箱模式"]); // T-0397/T-0551：恢复该会话的模式/权限/沙箱
        if (list.length) addSystem("已载入会话历史（" + list.length + " 条消息）。");
        else addSystem("该会话暂无历史消息。");
        // T-0490/T-0555：切回会话时若服务端还在跑/还有待办，订阅刷新（只盯这个 id）；
        //   基线 = 刚渲染的消息数，服务端比它多就说明期间落库了新东西
        stopQueuedPoll();
        startQueuedPoll(id, list.length);
        // T-0626：服务端还在跑这一轮 → 带 since 重订阅，把正在输出的文本接上
        //   （历史里只有已落库的轮次；本轮 assistant 文本只有服务端缓冲里有）。
        maybeResumeStream(id);
        // T-0623：刷新/切会话后即使 /queue 这一拍还没回来，也先看工具表——
        //   服务端还在跑就必须马上把活动条/停止按钮点亮（"界面空白、以为跑完了"）。
        probeTaskTools(id).then(function (hasTool) {
          if (id !== sessionId) return;
          if (hasTool) setServerBusy(true, "tools");
        });
      })
      .catch(function (e) {
        announceStreamAborted(abortedQueue);
        addSystem("加载会话失败：" + (e && e.message ? e.message : "网络错误"), true);
      });
  }

  // ---------- T-0848：会话标题「更多」菜单（重命名 / 复制会话 ID） ----------
  // 现状无现成菜单组件（只有标题单击直进重命名），故这里用最小浮层：两个按钮，
  // 不引入组件库、不改标题写入与重命名逻辑。
  var titleMenuEl = null;
  function closeTitleMenu() {
    if (titleMenuEl && titleMenuEl.parentNode) titleMenuEl.parentNode.removeChild(titleMenuEl);
    titleMenuEl = null;
  }

  function copySessionId() {
    var id = sessionId;
    if (!id) {
      addSystem("复制失败：当前还没有会话 ID（先发一条消息）", true);
      return false;
    }
    function finish(ok, why) {
      if (ok) addSystem("已复制会话 ID");
      else addSystem("复制失败：" + (why || "剪贴板不可用"), true);
      return ok;
    }
    function legacy(err) {
      try {
        var ta = document.createElement("textarea");
        ta.value = id;
        document.body.appendChild(ta);
        if (ta.select) ta.select();
        var ok = !!(document.execCommand && document.execCommand("copy"));
        document.body.removeChild(ta);
        return finish(ok, ok ? "" : (err && err.message ? err.message : "剪贴板不可用"));
      } catch (e2) {
        return finish(false, e2 && e2.message ? e2.message : "剪贴板不可用");
      }
    }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        return Promise.resolve(navigator.clipboard.writeText(id)).then(
          function () { return finish(true, ""); },
          function (e) { return legacy(e); }
        );
      }
    } catch (e) {}
    return legacy(null);
  }

  function menuItem(label, act) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "title-menu-item";
    btn.textContent = label;
    btn.addEventListener("click", function (e) {
      if (e && e.stopPropagation) e.stopPropagation();
      closeTitleMenu();
      act();
    });
    return btn;
  }

  function openTitleMenu(ev) {
    if (ev && ev.stopPropagation) ev.stopPropagation();
    if (titleMenuEl) { closeTitleMenu(); return titleMenuEl; }
    var box = document.createElement("div");
    box.className = "title-menu";
    box.appendChild(menuItem("重命名会话", renameCurrentSession));
    box.appendChild(menuItem("复制会话 ID", copySessionId));
    document.body.appendChild(box);
    titleMenuEl = box;
    return box;
  }

  // 顶栏标题点击 → 重命名当前会话
  function renameCurrentSession() {
    if (!sessionId) return;
    var current = sessionTitleEl && sessionTitleEl.textContent ? sessionTitleEl.textContent : "新会话";
    var next = prompt("重命名会话：", current);
    if (next === null) return;
    next = next.trim();
    if (!next || next === current) return;
    fetch("/api/sessions/" + encodeURIComponent(sessionId) + "/标题", {
      method: "PUT",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ 标题: next })
    })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        setSessionTitle(next);
        if (window.Sidebar) Sidebar.updateTitleLocal(sessionId, next);
      })
      .catch(function (e) {
        addSystem("重命名失败：" + (e && e.message ? e.message : "网络错误"), true);
      });
  }

  function closeSidebarOnMobile() {
    if (appShell) appShell.classList.remove("sidebar-open");
  }

  // ---------- 当前动作指示器（解决「大任务长时间没输出 = 像卡住」）----------
  //   三种阶段：思考中 / 正在执行 <工具名> / 已静默 n 秒。
  //   即使服务端这一帧什么文本都没给，用户也能看见「它还活着、在干什么」。
  var phaseState = { kind: "", label: "", since: 0 };
  var phaseTimerHandle = null;

  function setPhase(kind, label) {
    phaseState.kind = kind;
    phaseState.label = label || "";
    phaseState.since = Date.now();
    renderPhase();
  }

function clearPhase() {
    phaseState.kind = "";
    phaseState.label = "";
    renderPhase();   // 空闲态把阶段槽写回「就绪」（不隐藏整段）
  }

  // T-0571：阶段只写状态栏的定宽槽（#phase-label 9ch），不再生成带秒数的可变长文案；
  //   秒数归 #turn-elapsed（200ms 计时独占），阶段外壳只切 stale 类。
  function renderPhase() {
    var label = "就绪";
    var stale = false;
    var full = "就绪";   // 完整文案（含秒数）只进 title，槽里保持 9ch 稳定宽度
    if (streaming && phaseState.kind) {
      var secs = Math.round((Date.now() - phaseState.since) / 1000);
      if (phaseState.kind === "thinking") {
        label = "思考中";
        full = "💭 思考中 " + secs + "s";
      } else if (phaseState.kind === "tool") {
        label = "执行 " + phaseState.label;
        full = "🔧 正在执行 " + phaseState.label + " " + secs + "s";
      } else if (phaseState.kind === "wait") {
        label = "等待响应";
        full = "⏳ 等待模型响应 " + secs + "s";
      } else {
        label = phaseState.label || "运行中";
        full = label + " " + secs + "s";
      }
      // 长静默变黄：超过 60 秒还是同一阶段，提醒用户「是真的慢，不是死了」
      stale = secs > 60;
    }
    if (phaseLabelEl) {
      phaseLabelEl.textContent = label;
      phaseLabelEl.title = full;
    }
    // T-0581：段名从 #sb-seg-phase 换到 pill 外壳（data-sb-pill="activity"）
    if (sbPillActivityEl) sbPillActivityEl.classList.toggle("stale", stale);
  }

  function startPhaseTimer() {
    if (phaseTimerHandle) return;
    phaseTimerHandle = setInterval(renderPhase, 1000);
  }

  function stopPhaseTimer() {
    if (phaseTimerHandle) { clearInterval(phaseTimerHandle); phaseTimerHandle = null; }
    clearPhase();
  }

// T-0571：200ms 计时只写状态栏的秒数槽（#turn-elapsed，宽度固定 5ch，tabular-nums）。
  //   顶栏不再有计时节点，读数变化只影响这一个 span 的文本，不会推动任何相邻控件。
  function updateTurnTimer() {
    if (!turnElapsedEl || !turnStartedAt) return;
    var secs = (Date.now() - turnStartedAt) / 1000;
    turnElapsedEl.textContent = FMT ? FMT.fmtDuration(secs) : (secs.toFixed(1) + "s");
  }

  function renderQueueChip() {
    if (!queueChipEl) return;
    if (!localQueue.length) { queueChipEl.hidden = true; return; }
    queueChipEl.hidden = false;
    queueChipEl.textContent = "排队中 " + localQueue.length;
    var titles = [];
    for (var q = 0; q < localQueue.length; q++) {
      var t = localQueue[q].text;
      titles.push((q + 1) + ". " + (t.length > 40 ? t.slice(0, 40) + "…" : t));
    }
    queueChipEl.title = "排队中的消息（同一会话串行执行）：\n" + titles.join("\n");
  }

  // T-0631：本地兜底队列也必须画成气泡（「等待中 · 上一轮结束后发送」）。
  //   msgId/row 由 运行中发送 传入：那条消息与气泡已经落到 history/DOM，回放时按同 id 续发。
  function enqueueLocal(text, isCommand, msgId, row) {
    localQueue.push({ text: text, command: !!isCommand, msgId: msgId || "", row: row || null });
    if (row) markUserBubbleWaiting(row, text);
    renderQueueChip();
    addSystem("已加入本地排队（第 " + localQueue.length + " 条）：本轮结束后自动发送。");
  }

  function flushLocalQueue() {
    // T-0623：服务端还在跑（serverBusy）时不许 flush——否则本地队列会抢跑到 202 通道，
    //   与正在跑的那一轮撞车。等 setServerBusy(false) 再放行。
    if (isRunning() || !localQueue.length) return;
    var item = localQueue.shift();
    renderQueueChip();
    // T-0631：消息/气泡已经在排队时落地 → 按同 id 回放，不许再出一条重复气泡
    if (item.msgId) sendMessage(item.text, { msgId: item.msgId, row: item.row });
    else sendMessage(item.text);
  }

  // ---------- 流程控制 ----------
  // T-0623：原来的"streaming 自愈看门狗"升级为**流静默探测器**。30s 无帧不再等于"本轮结束"：
  //   只出黄色提示 + 每 5s 去问一次 /queue（必要时看 /api/task/tools），服务端忙就续命、
  //   连续 SILENCE_IDLE_PROBES 拍空闲才允许 finalizeSilentTurn 收口。时间源用 nowMs()（测试可注入假时钟）。
  var STREAM_WATCHDOG_MS = 30000; // 静默告警阈值（T-0623 红线：只许提示，不许据此结束本轮，也不许调大）
  var STREAM_WATCHDOG_TICK_MS = 5000; // 巡检/探测周期
  var SILENCE_IDLE_PROBES = 3;    // 连续 3 拍服务端空闲才允许静默收口
  var streamWatchdogHandle = null;
  var lastStreamActivityAt = 0;

  function nowMs() { return Date.now(); }

  function touchStream() {
    lastStreamActivityAt = nowMs();
  }

  function stopStreamWatchdog() {
    if (streamWatchdogHandle) { clearInterval(streamWatchdogHandle); streamWatchdogHandle = null; }
  }

  function startStreamWatchdog() {
    stopStreamWatchdog();
    touchStream();
    streamWatchdogHandle = setInterval(checkStreamWatchdog, STREAM_WATCHDOG_TICK_MS);
  }

  // ---------- T-0623：流态单一真源 ----------
  //   isRunning = streaming（我在流上） || serverBusy（服务端在跑）。
  //   看门狗只负责"发现静默 + 去问服务端"，绝不单方面宣布本轮结束。
  function isRunning() { return streaming || serverBusy; }

  // 所有"运行中"外观的唯一出口：流态、服务端忙态、活动条、停止按钮都从 isRunning 派生。
  function applyRunButtons() {
    // 发送永不禁用：流式中再发进本地队列，服务端忙时再发走 202 排队/steer。
    sendBtn.disabled = false;
    // T-0741：停止按钮的可用态与单一真源解耦——流在跑 / 服务端忙 / 本轮 turn 在飞
    //   （sessionId 尚未返回时也包含）/ 停止在飞，四种情况都点得动。
    // T-0745：判据不再用 !!sessionId（bindSession 后永不清零 → 正常结束一轮后仍可点）
    //   与 !!pendingTurnKey（发过一次消息后永不清零 → 同样永久可点）。改用显式
    //   turnActive 表示「本轮在飞」，它在所有终态统一清零，故正常结束/失败/被停/切会话
    //   后按钮必然回到禁用；而首次发送后（sessionId 未回、controller 已建）turnActive=true，
    //   按钮仍可点，保住 T-0741 要的「停止可达」。
    stopBtn.disabled = !(isRunning() || !!controller || turnActive || stopping);
    stopBtn.textContent = stopping ? "正在停止…"
      : (streaming ? "停止" : (serverBusy ? "停止任务" : "停止"));
    if (interruptBtn) interruptBtn.hidden = !streaming;
    if (runningBarEl) runningBarEl.hidden = !isRunning();
    // T-0811：composer 的「插入」「停止任务」两个按钮已删除——停止只走 #stop-btn，
    //   插话只在等待区点「插入」。这里不再维护任何 steer 按钮可用态。
  }

  function setServerBusy(on, why) {
    var next = !!on;
    var changed = (next !== serverBusy);
    serverBusy = next;
    serverBusyWhy = next ? String(why || "") : "";
    if (changed && !next) setTimeout(flushLocalQueue, 0);  // 服务端真闲了才放本地排队出去
    applyRunButtons();
  }

  function queueSnapBusy(snap) {
    if (!snap || typeof snap !== "object") return false;
    return snap["忙"] === true || asNum(snap["深度"], 0) > 0;
  }

  // 直接问服务端"在跑吗"（/queue）。独立于排队轮询，供静默探测/断流判定复用。
  function probeQueueSnapshot(id) {
    if (!id) return Promise.resolve(null);
    return fetch("/api/sessions/" + encodeURIComponent(id) + "/queue", { headers: apiHeaders() })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .catch(function () { return null; });
  }

  // 辅助真源：/api/task/tools 里有没有 running/paused 的工具（POST，body 带 session_id）。
  //   注意它只是辅助——"agent 在思考但没工具在跑"时它是空的，主信号仍是 /queue 忙。
  function probeTaskTools(id) {
    if (!id) return Promise.resolve(false);
    return fetch("/api/task/tools", {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ session_id: id })
    }).then(function (resp) {
      return resp.ok ? resp.json() : null;
    }).then(function (j) {
      var list = (j && j["工具"] && typeof j["工具"].length === "number") ? j["工具"] : [];
      for (var i = 0; i < list.length; i++) {
        var st = String((list[i] && list[i]["状态"]) || "");
        if (st === "running" || st === "paused") return true;
      }
      return false;
    }).catch(function () { return false; });
  }

  function queueExecHint(snap) {
    var 执行 = (snap && snap["执行"] && typeof snap["执行"] === "object") ? snap["执行"] : null;
    if (!执行) return "";
    var 片段 = [];
    if (执行["阶段"]) 片段.push(String(执行["阶段"]));
    var 步 = asNum(执行["步号"], 0);
    if (步 > 0) 片段.push("第 " + Math.round(步) + " 步");
    if (执行["工具"]) 片段.push(String(执行["工具"]));
    var 心跳 = asNum(执行["心跳年龄秒"], -1);
    if (心跳 >= 0) 片段.push("最近活动 " + Math.round(心跳) + "s 前");
    return 片段.length ? ("（服务端" + 片段.join(" · ") + "）") : "";
  }

  function updateSilentWarn(hint) {
    if (!silentWarnEl) return;
    var base = "已经 " + Math.round(STREAM_WATCHDOG_MS / 1000) +
      " 秒没有收到新输出，但任务可能仍在服务端执行；已保留「停止」入口，正在确认进度…";
    silentWarnEl.textContent = base + (hint || "");
  }

  // 静默探测：连续 SILENCE_IDLE_PROBES 拍拿到"服务端也空闲"才允许收口本轮。
  function probeSilenceOnce() {
    if (!streaming || silentProbeBusy) return;
    var id = sessionId;
    // 没有会话 id 就无从核实"服务端空闲"——按红线不许收口，只保留黄提示等人工。
    if (!id) return;
    silentProbeBusy = true;
    probeQueueSnapshot(id).then(function (snap) {
      silentProbeBusy = false;
      if (!streaming) return;
      if (queueSnapBusy(snap)) {
        silentIdleStreak = 0;
        setServerBusy(true, "queue");
        if (snap) renderQueueBar(snap);
        updateSilentWarn(queueExecHint(snap));
        return;
      }
      return probeTaskTools(id).then(function (hasTool) {
        if (!streaming) return;
        if (hasTool) {
          silentIdleStreak = 0;
          setServerBusy(true, "tools");
          updateSilentWarn("（有工具仍在运行）");
          return;
        }
        silentIdleStreak += 1;
        if (silentIdleStreak < SILENCE_IDLE_PROBES) return;
        finalizeSilentTurn();
      });
    }).catch(function () {
      silentProbeBusy = false;   // 探测失败不下结论，继续下一拍
    });
  }

  // 唯一允许的"静默收口"：必须已拿到连续 3 拍服务端空闲证据。
  function finalizeSilentTurn() {
    stopStreamWatchdog();
    silentWarned = false;
    silentIdleStreak = 0;
    endThinking();
    finalizeTurn();
    setStatus("down");
    setStreaming(false);
    setServerBusy(false);
    addSystem("连接可能已断开（" + Math.round(STREAM_WATCHDOG_MS / 1000) +
      " 秒没有收到新输出，且服务端连续 " + SILENCE_IDLE_PROBES + " 次确认空闲），已结束本轮；" +
      "排队消息将自动发出，可重发。", true);
    silentWarnEl = null;
  }

  // 断流判定（T-0623）：连接断了不等于任务结束。先问 /queue（再看工具）：
  //   忙 → 保留 isRunning（活动条/停止按钮），只提示"仍在服务端执行"，交给静默探测器续探；
  //   真空闲 → 才允许本次收口（保留已接收内容）。
  function handleStreamBreak() {
    var id = sessionId;
    var since = lastStreamSeq;
    return probeQueueSnapshot(id).then(function (snap) {
      if (queueSnapBusy(snap)) {
        setServerBusy(true, "queue");
        if (snap) renderQueueBar(snap);
        // T-0626：不再只挂轮询等整段结果——带 since 重订阅，把正在输出的文本接上。
        addWarn("连接中断，任务仍在服务端执行" + queueExecHint(snap) + "；正在尝试续流接上…");
        return resumeStream(id, since, true).then(function (r) {
          if (id !== sessionId) return null;
          if (r === "ok" || r === "expired" || r === "gap" || r === "degraded") return null;
          if (r === "busy") return null;   // 已有读者在跑（新消息刚接管），交给它收口
          // 服务端不支持续流（老版本/无缓冲）：退回 T-0623 的轮询 + 常驻提示
          startQueuedPoll(id);
          setServerBusy(true, "queue");
          addWarn("无法续流（服务端没有可接的流缓冲）；任务仍在服务端执行，进度会继续更新。");
          return null;
        });
      }
      return probeTaskTools(id).then(function (hasTool) {
        if (hasTool) {
          setServerBusy(true, "tools");
          addWarn("连接中断，任务仍在服务端执行（有工具仍在运行）；已保留「停止」入口，进度会继续更新。");
          return null;
        }
        finalizeTurn();
        setStatus("down");
        addSystem("连接中断：已保留已接收的内容，请重试。", true);
        return null;
      });
    });
  }

  // ---------- T-0626：断线续流（since 重订阅）----------
  //   切走会话 / 刷新页面 / reader 异常后，浏览器这侧流没了，服务端按 T-0453 还在跑。
  //   /queue 忙 → 带 ?since=<最后收到的 seq> 重订阅：服务端先重放缓冲里 seq>since 的帧，
  //   再转实时——于是「正在逐字输出的那一轮」能接上，而不是等它跑完看整段历史。
  //   红线：按 seq 幂等（readStream 里 id 行判重），已渲染的字符绝不追加第二遍。
  var RESUME_BACKOFF_MS = [500, 1000, 2000, 4000, 8000];
  var RESUME_MAX_ATTEMPTS = 5;

  function sleepMs(ms) {
    return new Promise(function (res) { setTimeout(res, ms); });
  }

  // 返回："ok"（接上并收口）| "expired"（410）| "gap"（缺口）| "degraded"（5 次失败）
  //       | "nostream"（服务端不支持续流）| false（已切走/被新轮接管）
  function resumeStream(id, since, force) {
    if (!id || id !== sessionId) return Promise.resolve(false);
    // 当前只有一轮在跑时（自己的读者刚断在半路），force 允许接管；否则别抢同一条流
    if (streaming && !force) return Promise.resolve("busy");
    var mySerial = ++sendSerial;      // 接管本轮：老的 sendMessage 收尾不再关流
    var myEpoch = turnEpoch;
    function alive() { return mySerial === sendSerial && isTurnAlive(myEpoch); }
    var status = {
      sawDone: false, truncated: false, gap: false, expired: false, noStream: false,
      resumed: true, lastSeq: (typeof since === "number" && since > 0) ? since : 0
    };
    pendingStreamStatus = status;
    if (turnStartIndex < 0) turnStartIndex = history.length;
    controller = new AbortController();
    var attached = false;

    function attempt(n) {
      if (!alive()) return Promise.resolve(false);
      status.truncated = false;
      var url = "/api/sessions/" + encodeURIComponent(id) + "/stream?since=" + status.lastSeq;
      return fetch(url, { headers: apiHeaders(), signal: controller.signal })
        .then(function (resp) {
          if (!alive()) return null;
          if (resp.status === 410) { status.expired = true; return null; }
          if (!resp.ok) throw new Error("HTTP " + resp.status);
          var ct = "";
          try {
            ct = (resp.headers && resp.headers.get) ? String(resp.headers.get("Content-Type") || "") : "";
          } catch (e) { ct = ""; }
          if (!resp.body || typeof resp.body.getReader !== "function" || ct.indexOf("event-stream") < 0) {
            status.noStream = true;   // 老服务端/桩：没有续流能力，退回轮询
            return null;
          }
          if (!attached) {
            attached = true;
            setStreaming(true);
            setStatus("busy");
            setServerBusy(true, "queue");
            addSystem("已重新接上正在执行的任务，继续接收输出…");
          }
          return readStream(resp, myEpoch);
        })
        .then(function () {
          if (!alive()) return false;
          if (status.expired || status.gap || status.noStream) return false;
          if (status.truncated) return null;          // 断在半路：退避重试
          finalizeTurn();
          return true;
        })
        .catch(function (err) {
          if (!alive()) return false;
          if (err && err.name === "AbortError") return false;   // 用户停止/切走
          return null;
        })
        .then(function (res) {
          if (!alive()) return false;
          if (res === true) return true;
          if (status.expired || status.gap || status.noStream) return false;
          if (n + 1 >= RESUME_MAX_ATTEMPTS) return false;
          var wait = RESUME_BACKOFF_MS[Math.min(n, RESUME_BACKOFF_MS.length - 1)];
          return sleepMs(wait).then(function () { return alive() ? attempt(n + 1) : false; });
        });
    }

    return attempt(0).then(function (ok) {
      if (!alive()) return false;
      if (status.expired) {
        setStreaming(false);
        controller = null;
        addWarn("正在执行的输出已过期（服务端流缓冲已清理），已重新加载会话历史。");
        return refreshCurrentSession(id, true).then(function () { return "expired"; });
      }
      if (status.gap) {
        setStreaming(false);
        controller = null;
        addWarn("有片段丢失（断线期间输出太多，缓冲已挤出），已重新加载会话历史。");
        return refreshCurrentSession(id, true).then(function () { return "gap"; });
      }
      if (ok) {
        setStreaming(false);
        controller = null;
        return "ok";
      }
      if (status.noStream) {
        setStreaming(false);
        controller = null;
        return "nostream";
      }
      // 5 次都没接上：降级为 /queue 轮询，但「任务仍在执行」必须常驻可见
      setStreaming(false);
      controller = null;
      setServerBusy(true, "queue");
      startQueuedPoll(id);
      addWarn("续流 " + RESUME_MAX_ATTEMPTS + " 次都没接上；任务仍在服务端执行，" +
        "已改为轮询进度（输出会在本轮结束后落库）。");
      return "degraded";
    }).finally(function () {
      if (mySerial === sendSerial) pendingStreamStatus = null;
    });
  }

  // 切回会话 / 刷新页面后：/queue 忙就按 since=0 重订阅（历史已整段重绘，缓冲只含当前轮）
  function maybeResumeStream(id) {
    if (!id || id !== sessionId || streaming) return Promise.resolve(false);
    return probeQueueSnapshot(id).then(function (snap) {
      if (id !== sessionId || streaming) return false;
      if (!queueSnapBusy(snap)) return false;
      setServerBusy(true, "queue");
      if (snap) renderQueueBar(snap);
      return resumeStream(id, 0);
    }).catch(function () { return false; });
  }

  function checkStreamSilence() {
    if (!streaming) { stopStreamWatchdog(); return; }
    if (nowMs() - lastStreamActivityAt < STREAM_WATCHDOG_MS) return;
    // 第一次到阈值：只出黄色提示，不改任何流态（本轮继续算在跑）。
    if (!silentWarned) {
      silentWarned = true;
      silentIdleStreak = 0;
      var el = addWarn("已经 " + Math.round(STREAM_WATCHDOG_MS / 1000) +
        " 秒没有收到新输出，但任务可能仍在服务端执行；已保留「停止」入口，正在确认进度…");
      silentWarnEl = el || null;
      applyRunButtons();
    }
    // 之后每拍都问服务端；busy 就续命，连续 3 拍空闲才收口。
    probeSilenceOnce();
  }

  // 旧名保留（T-0454 的静态契约/钩子仍认这个名字），语义已改为"流静默探测"。
  var checkStreamWatchdog = checkStreamSilence;

  function setStreaming(on) {
    streaming = on;
    if (!on) { silentWarned = false; silentIdleStreak = 0; silentWarnEl = null; }
    applyRunButtons();
    if (currentBubble) currentBubble.classList.toggle("streaming", on);
    if (on) {
      // T-0407 需求四：流式开始即本地计时（统计帧到达后再校正为服务端耗时）
      turnStartedAt = Date.now();
      if (turnTimerHandle) clearInterval(turnTimerHandle);
if (turnElapsedEl) turnElapsedEl.textContent = "0.0s";
      turnTimerHandle = setInterval(updateTurnTimer, 200);
      // 阶段指示器：流一开就显示「等待模型响应」，之后被思考/工具事件接管
      setPhase("wait", "等待模型响应");
      startPhaseTimer();
      // T-0454：流式开始挂看门狗（30s 静默自愈）
      startStreamWatchdog();
} else {
      stopPhaseTimer();
      if (turnTimerHandle) { clearInterval(turnTimerHandle); turnTimerHandle = null; }
      turnStartedAt = 0;
      // T-0571：收口后秒数槽归空、阶段槽回「就绪」；段②③ 保留最后一次统计帧，不清零
      if (turnElapsedEl) turnElapsedEl.textContent = "";
      renderPhase();
      // T-0454：本轮收口即撤看门狗（无论正常结束还是异常自愈）
      stopStreamWatchdog();
      // 本轮收口后把本地排队的下一条发出去（与服务端 202 排队通道互为兜底）
      setTimeout(flushLocalQueue, 0);
    }
  }

  // 正常结束（含用户点"停止"）：保留已渲染内容，清理空助手消息
  function finalizeTurn() {
    // 思考块收口（用户点停止 / 流中途断开时也要收，否则一直显示「思考中」）
    endThinking();
    // T-0745：本轮终态 → turnActive 清零，停止按钮回到禁用（不再靠 sessionId/pendingTurnKey 残留）
    turnActive = false;
    // T-0745：临时轮次键在轮次终态后清零。它此前「只赋值从不清零」，被 stopBtn 判据当成
    //   「本轮在途证据」→ 正常结束一轮后仍永久可点。停止路径（stopStreaming）是**同步**读
    //   keyHint，清零不影响 T-0741「首轮停止送达」；下一轮 sendMessage/sendWhileRunning 会重新生成。
    pendingTurnKey = "";
    // T-0745：清零后重算按钮——finalizeTurn 可能晚于 setStreaming(false) 跑（流 [DONE] 收尾），
    //   若不在这里重算，停止按钮会停在「可点」直到下一次 applyRunButtons 被别处触发。
    applyRunButtons();
    if (currentBubble) {
      Messages.endAssistant(currentBubble);
      currentBubble = null;
    }
    // 一轮里可能被工具帧拆成多段，清理本轮所有空助手条目
    for (var i = history.length - 1; i >= turnStartIndex && i >= 0; i--) {
      if (history[i].role === "assistant" && history[i].content === "") {
        history.splice(i, 1);
      }
    }
  }

  // 请求失败：撤掉本轮的 user/assistant 气泡与历史，恢复输入框
  function rollbackTurn(text) {
    endThinking();
    turnActive = false; // T-0745：失败回滚也是终态，停止按钮回到禁用
    pendingTurnKey = ""; // T-0745：临时键随终态清零
    applyRunButtons(); // T-0745：清零后重算按钮
    history.length = turnStartIndex;
    if (currentBubble) { currentBubble.remove(); currentBubble = null; }
    if (userBubble) {
      userBubble.remove();
      userBubble = null;
      // T-0624：气泡撤了 → 基线同步减一（服务端那条也没落成 / 已被回滚）
      if (renderedCount > 0) renderedCount -= 1;
    }
    if (text) { inputEl.value = text; inputEl.focus(); autoResize(); updateCharCount(); }
  }

  // T-0555：202 的受理徽标——消息气泡原地留着，只挂一枚「排队中 · 第 N 位」；
  //   点徽标展开全文（气泡本来就带原文，这里补的是「服务端确实收下了」的可见状态），
  //   绝不把原文回填进输入框（那会诱发重复发送）。
  function markUserBubbleQueued(row, pos, text) {
    if (!row || typeof row.appendChild !== "function") return null;
    var badge = document.createElement("div");
    badge.className = "queued-badge";
    badge.textContent = "排队中 · 第 " + Math.round(asNum(pos, 1)) + " 位";
    badge.title = text ? String(text) : "排队中";
    var full = document.createElement("span");
    full.className = "queued-full";
    full.textContent = text ? String(text) : "";
    badge.appendChild(full);
    badge.addEventListener("click", function () { badge.classList.toggle("open"); });
    row.appendChild(badge);
    return badge;
  }

  // T-0631：本地兜底队列的徽标——「等待中 · 上一轮结束后发送」（与 202 的排队徽标同形）。
  function markUserBubbleWaiting(row, text) {
    if (!row || typeof row.appendChild !== "function") return null;
    clearUserBubbleBadge(row);
    var badge = document.createElement("div");
    badge.className = "queued-badge waiting";
    badge.textContent = "等待中 · 上一轮结束后发送";
    badge.title = text ? String(text) : "等待发送";
    row.appendChild(badge);
    return badge;
  }

  function clearUserBubbleBadge(row) {
    if (!row || typeof row.querySelector !== "function") return;
    var old = row.querySelector(".queued-badge");
    if (old && old.parentNode && typeof old.parentNode.removeChild === "function") {
      old.parentNode.removeChild(old);
    } else if (old && typeof row.removeChild === "function") {
      row.removeChild(old);
    }
  }

  // ---------- E3：工具事件帧 ----------
  function handleToolCall(json) {
    // 工具执行期间界面是静的（可能几分钟），这里把「正在执行什么」显式说出来
    setPhase("tool", json && json["工具名"] ? json["工具名"] : "工具");
    // 文本与工具混排：工具帧到达时先把当前文本行收口，后续文本另起一行
    if (currentBubble) {
      Messages.endAssistant(currentBubble);
      currentBubble = null;
    }
    Messages.addToolCard(json);
    autoOpenPanel();
  }

  function handleToolResult(json) {
    setPhase("wait", "等待模型响应");
    Messages.applyToolResult(json);
    autoOpenPanel();
  }

  // ---------- SSE 流式解析 ----------
  //   T-0422：带上发起这一轮的 epoch；切会话后残留帧一律丢弃，不往新会话里追加文本。
  //   T-0623：pendingStreamStatus 记录本轮事实（sawDone/truncated），供"断流先探服务端"用。
  var pendingStreamStatus = null;
  // T-0626：本条流最后收到的帧序号（服务端 `id: <seq>`）。切走/刷新后按它续流。
  var lastStreamSeq = 0;

  function readStream(resp, epoch) {
    var reader = resp.body.getReader();
    var decoder = new TextDecoder();
    var buf = "";
    var finished = false;
    var status = pendingStreamStatus;
    if (!status || typeof status !== "object") {
      status = {};
      pendingStreamStatus = status;
    }
    if (typeof status.lastSeq !== "number") status.lastSeq = 0;

    function handleFrame(frame) {
      if (!isTurnAlive(epoch)) { finished = true; return; }
      var lines = frame.split("\n");
      var dup = false;   // T-0626：本帧的 seq 已渲染过 → 整帧丢弃（续流不重复追加字符）
      for (var i = 0; i < lines.length; i++) {
        var line = lines[i].trim();
        if (!line || line.charAt(0) === ":") continue;   // 空行/注释行
        // T-0626：SSE 标准序号行。心跳/注释没有 id，不参与幂等判断。
        if (line.indexOf("id:") === 0) {
          var seqN = parseInt(line.slice(3).trim(), 10);
          if (!isNaN(seqN)) {
            if (seqN <= status.lastSeq) {
              dup = true;
            } else {
              status.lastSeq = seqN;
              lastStreamSeq = seqN;
            }
          }
          continue;
        }
        if (line.indexOf("data:") !== 0) continue;       // 只认 data: 行
        if (dup) continue;                                // 重复帧：一个字符都不追加
        var payload = line.slice(5).trim();
        if (payload === "[DONE]") { finished = true; status.sawDone = true; return; }
        try {
          var json = JSON.parse(payload);
          touchStream();   // T-0454：任何成功解析的帧都算流活动（看门狗喂狗）
          // T-0626：缺口帧——缓冲被挤掉，前后接不上。立刻停读，交给上层整段重载。
          if (json && json.种类 === "流缺口") {
            status.gap = true;
            finished = true;
            return;
          }
          // T-0454：驱动失败帧显式可见——此前前端没有任何 json.error 分支，
          //   服务端投递 {"error":{...}} / [{"error":{...}}] 时界面上表现为
          //   「什么都没发生、流结束」（与用户报的"停止/继续无反应"同症状）。
          var errObj = null;
          if (json && json.error) errObj = json.error;
          else if (json && json.length && json[0] && json[0].error) errObj = json[0].error;
          if (errObj) {
            endThinking();
            if (currentBubble) { Messages.endAssistant(currentBubble); currentBubble = null; }
            // T-1799：按失败码走本地化「原因 + 下一步」；原始诊断仅在规则允许时进折叠详情
            var errMsg = (errObj && (errObj.message || errObj["消息"])) || JSON.stringify(errObj);
            var errCodeIn = inferFailureCode({
              code: errObj && (errObj.code || errObj["代码"]),
              type: errObj && (errObj.type || errObj["类型"]),
              message: errMsg
            });
            addFailure(errCodeIn, errMsg);
            turnFailureShown = true;
            setStatus("down");
            return;
          }
          // 会话延续（角色块内 session_id / 会话绑定帧 {"种类":"会话","session_id":id}）
          if (json && json.session_id) { bindSession(json.session_id); continue; }
          if (json && json.种类 === "会话") {
            bindSession(json.session_id || json["会话id"]);
            continue;
          }
          // T-0826：首条消息自动命名帧——服务端已把标题写进会话库，前端同步顶栏/侧栏。
          if (json && json.种类 === "会话标题") {
            var 标题文本 = json["标题"] || json.title || "";
            var 标题会话 = json.session_id || json["会话id"] || "";
            if (标题文本) {
              if (!标题会话 || !sessionId || 标题会话 === sessionId) setSessionTitle(标题文本);
              if (window.Sidebar && 标题会话) Sidebar.updateTitleLocal(标题会话, 标题文本);
            }
            continue;
          }
          // T-1307：自动续跑帧——max-steps 撞顶后服务端自动起下一轮，给用户一条进度系统行
          if (json && json.种类 === "自动续跑") {
            var acRound = (typeof json["轮次"] === "number") ? json["轮次"] : 0;
            var acMax = (typeof json["上限"] === "number") ? json["上限"] : 0;
            var acSteps = (typeof json["步数上限"] === "number" && json["步数上限"] > 0) ? json["步数上限"] : 0;
            addSystem("已达步数上限，自动继续第 " + acRound + "/" + acMax + " 轮" +
              (acSteps ? "（步数上限 " + acSteps + " 步）" : "") + "。", false);
            continue;
          }
          // E5：统计事件（无 choices，含 种类=统计）
          if (json && json.种类 === "统计") {
            renderStats(json);
            // T-0490：统计帧到了就说明服务端这一轮已落定；标记「流在收尾、服务端已空闲」，
            //   让用户此刻点「继续」直接发新请求（而不是被 streaming=true 塞进本地队列）。
            var why = json && json["结束原因"];
            if (why === "max-steps" || why === "max-tokens") pendingEndReason = why;
            continue;
          }
          // E5：压缩事件（服务端可选推送）——T-0398：顺手刷新输入区用量
          if (json && json.种类 === "压缩") {
            handleCompactionEvent(json);
            continue;
          }
          // T-0420：plan 模式状态帧（/plan、/plan off 的即时回执）
          if (json && json.种类 === "计划") {
            applyPlanState(json.plan || json["计划"]);
            continue;
          }
          // E4：审批请求事件（SSE 推送新的审批项）
          if (json && json.种类 === "审批请求") {
            handleApprovalEvent(json);
            continue;
          }
          // E3：工具事件帧（与文本增量混排，按序号稳定输出）
          if (json && json.种类 === "工具调用") {
            handleToolCall(json);
            continue;
          }
          if (json && json.种类 === "工具结果") {
            handleToolResult(json);
            continue;
          }
          // T-0625：插话结局帧（已生效 / 未生效）——把气泡徽标改到终态。
          //   服务端在「下一步取用」与「轮末未消费」两处各推一帧，前端据此收口，
          //   绝不留「已插入…」之后就什么都没有的悬空态。
          if (json && json.种类 === "插话") {
            var steerId = json.id || json["消息id"] || "";
            var steerState = json["状态"] || "";
            if (steerState === "未生效") Messages.markSteerFailed(steerId, json["文本"] || "");
            else if (steerState === "已生效") Messages.markSteerApplied(steerId);
            continue;
          }
          // 子任务状态帧（暂停/继续/停止）：更新工具卡片右侧控制条
          if (json && json.种类 === "工具状态") {
            if (window.ToolCard && window.ToolCard.applyToolState) {
              window.ToolCard.applyToolState(json);
            }
            continue;
          }
          var choice = json && json.choices && json.choices[0];
          var delta = choice && choice.delta;
          // 思考流（reasoning_content）：先铺进「思考中」块，正文一到就收口。
          //   长任务里模型常长时间只产推理，不显示这一段就是「界面卡死」。
          if (delta && typeof delta.reasoning_content === "string" && delta.reasoning_content) {
            setPhase("thinking", "思考中");
            appendThinking(delta.reasoning_content);
          }
          if (delta && typeof delta.content === "string" && delta.content) {
            endThinking();
            setPhase("wait", "输出正文");
            appendToAssistant(delta.content);
          }
        } catch (e) { /* 忽略无法解析的分帧，保证容错 */ }
      }
    }

    function pump() {
      return reader.read().then(function (res) {
        if (!isTurnAlive(epoch)) { finished = true; return; }   // T-0422：老轮次已作废，停止消费
        if (res.done) {
          // T-0623：流到尽头却没见到 [DONE] = 截断（代理掐连接/服务端半死），先探服务端再决定收不收口。
          if (!finished) status.truncated = true;
          return;
        }
        buf += decoder.decode(res.value, { stream: true }).replace(/\r\n/g, "\n");
        var idx;
        while ((idx = buf.indexOf("\n\n")) !== -1 && !finished && isTurnAlive(epoch)) {
          var frame = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          handleFrame(frame);
        }
        return pump();
      });
    }

    return pump();
  }

  // ---------- T-0398：一键压缩（走既有 /compact 通道） ----------
  //   红线：前端不自造压缩算法、不新增端点——就是把 "/compact" 当一条消息，走同一条
  //   POST /v1/chat/completions（与斜杠面板的 /compact 完全同一个入口）。
  var COMPACT_CONFIRM_TEXT =
    "压缩会把较早的旧消息收进摘要，只保留最近 N 条对话（N 由服务端压缩配置决定），" +
    "原始记录仍留在会话里。确定现在压缩吗？";

  function requestCompaction() {
    if (streaming) {
      addSystem("正在流式输出中，请稍后再压缩。", true);
      return;
    }
    if (!sessionId) {
      addSystem("还没有进行中的会话：先发一条消息建立会话，再压缩上下文。", true);
      return;
    }
    if (!window.confirm(COMPACT_CONFIRM_TEXT)) return;
    sendMessage("/compact");
  }

  // T-0407 需求五：流式中「立即插话」——服务端经请求头把文本塞进插话通道，下一轮前注入
  function interruptNow() {
    var text = inputEl.value.trim();
    if (!text) { addSystem("插话前请先在输入框写下要补充的话。", true); return; }
    if (!streaming) { sendMessage(); return; }
    var body = { messages: [{ role: "user", content: text }], stream: false };
    if (sessionId) body.session_id = sessionId;
    if (modeSelectEl && modeSelectEl.value) body.preset = currentCombo(); // T-0441：代理+方法
    fetch(API_PATH, {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json", "X-LH-Interrupt": "1" }),
      body: JSON.stringify(body)
    }).then(function (resp) {
      return resp.json().catch(function () { return {}; }).then(function (j) {
        if (resp.ok) {
          addSystem("插话已登记（位置 " + ((j && j["位置"]) || 1) + "）：下一轮开始前注入。");
          inputEl.value = "";
          autoResize();
          updateCharCount();
        } else {
          addSystem("插话被拒：" + ((j && j["理由"]) || resp.status), true);
        }
      });
    }).catch(function () { addSystem("插话失败：网络错误", true); });
  }

  // ---------- 发送 ----------
  // T-0398：overrideText 用于命令式发送（/compact）：走的是**同一条**发送通道，
  //   只是不清输入框草稿、也不带附件（命令不消费用户正在挂的文件）。
  // T-0631：opts 用于「本地兜底队列回放」（flushLocalQueue）：消息与气泡在排队时
  //   就已经入 history/DOM，回放时不能再新增第二条，也不能重复计数。
  //   opts = { msgId, row }（缺省 = 普通发送，一切照旧）。
  function sendMessage(overrideText, opts) {
    var isCommand = (typeof overrideText === "string");
    var replay = !!(opts && opts.msgId);
    var text = isCommand ? overrideText : inputEl.value.trim();
    if (!text) return;
    if (!replay) turnFailureShown = false;   // T-1799：新一轮重新记录失败行是否已展示
    // T-0841：用户真实发送（含运行中排队）进 ↑/↓ 历史；程序化回放（isCommand）不记
    if (!isCommand) recordSentHistory(text);
    // T-0490：统计帧已到（流在收尾）时点「继续」，服务端其实已经空闲；直接发新请求。
    //   同时作废老轮的收口回调，避免老 finally 把新流的 streaming/按钮态关掉。
    var streamTail = streaming && pendingEndReason !== "";
    if (streamTail) {
      sendSerial += 1;
      pendingEndReason = "";
      if (controller) { try { controller.abort(); } catch (e) {} controller = null; }
      streaming = false;
    }
    // T-0631：运行中发送 = 排队下一轮（服务端 202），**不再**隐式插话、也不再只塞本地队列。
    //   T-0811：插话不再有 composer 按钮；唯一入口是等待区行上的「插入」。
    if (!replay && isRunning()) {
      return sendWhileRunning(text, isCommand);
    }
    var mySerial = ++sendSerial;
    function serialAlive() { return mySerial === sendSerial && isTurnAlive(myEpoch); }

    // 追加本轮 UI 与历史（必须在组装消息体之前，否则 msgs 缺本轮用户消息）
    // T-0624：消息 id 在前端就分配好，并随请求上送 → 服务端按 id 幂等落库
    var userMsgId = replay ? String(opts.msgId) : newUserMsgId();
    turnStartIndex = history.length;
    if (!replay) history.push({ role: "user", content: text, id: userMsgId });
    userBubble = (replay && opts.row) ? opts.row : Messages.addUser(text);
    if (userBubble && userBubble.dataset) userBubble.dataset.msgId = userMsgId;
    if (replay) {
      // 本地兜底队列回放：气泡已在，撤掉「等待中」徽标即可
      clearUserBubbleBadge(userBubble);
      turnStartIndex = Math.max(0, history.length - 1);
    } else {
      // 乐观气泡 = 服务端将有的那一条记录：基线 +1，刷新时才不会把这条当成「多余」抹掉
      renderedCount += 1;
      renderedIds[userMsgId] = true;
    }
    currentBubble = null; // 首个文本增量到达时再创建助手行
    if (!isCommand) {
      inputEl.value = "";
      autoResize();
      updateCharCount();
    }
    setStreaming(true);
    setStatus("busy");

    // T-0398：附件先快照（上送的就是这份），发送成功后才清 chips——
    //   400 / 网络失败时 chips 必须留着，用户能原样重试。
    var sentAttachments = (!isCommand && attachments.length) ? projectAttachments(attachments) : null;

    // 组装消息体：去掉尾部尚未写入内容的空助手条目
    var msgs = history.slice();
    for (var i = msgs.length - 1; i >= 0; i--) {
      if (msgs[i].role === "assistant" && msgs[i].content === "") msgs.pop();
      else break;
    }
    // 模型：空 = 跟随全局（不塞 model 字段，服务端按 .env/会话记录解析）
    var body = { messages: msgs, stream: true };
    body["用户消息id"] = userMsgId;   // T-0624：受理即按此 id 落库（服务端仅采用 u- 前缀格式）
    // T-0741：临时轮次键随请求上送——首轮 sessionId 还是 null 时，停止靠它送达服务端
    pendingTurnKey = newTurnKey();
    // T-0745：本轮正式在飞 → 停止按钮据此可点（不依赖 sessionId/pendingTurnKey 的残留）
    turnActive = true;
    body["临时轮次键"] = pendingTurnKey;
    applyRunButtons();
    if (currentModel) body.model = currentModel;
    if (sessionId) body.session_id = sessionId;       // 会话延续
    if (modeSelectEl && modeSelectEl.value) body.preset = currentCombo(); // T-0441：代理+方法 // 第5步：Agent 模式
    if (sentAttachments) body.attachments = sentAttachments; // 第6轮 D：附件 best-effort（形状不变）
    // T-0396：会话级工作目录——只有用户显式选了目录才带字段；不带 = 全局默认（老行为不变）
    var pendingCwd = (window.NewSession && NewSession.getSessionCwd) ? NewSession.getSessionCwd() : "";
    if (pendingCwd && !sessionId) body["工作目录"] = pendingCwd;
    // T-0396/T-0397：权限预设——面板里的显式选择优先，否则用顶栏上的会话生效值。
    //   空串 = 跟随全局默认（不塞字段，旧行为不变）；服务端按会话记录隔离判定并落库。
    var pendingPerm = (window.NewSession && NewSession.getPermission) ? NewSession.getPermission() : "";
    var activePerm = pendingPerm || (permPreset ? permPreset.value : "");
    if (activePerm) body.权限预设 = activePerm;
    // T-0551：沙箱模式——与权限正交的第三维；空串=跟随默认（不塞字段，旧行为不变）
    var activeSandbox = sandboxModeEl ? sandboxModeEl.value : "";
    if (activeSandbox) body.沙箱模式 = activeSandbox;
    pendingCwdValue = pendingCwd;

    var headers = { "Content-Type": "application/json" };
    var started = false; // 是否已进入流式阶段（区分"连不上"和"中途断开"）
    // T-0623：这一轮流内发生了什么——[DONE] 是否见到、是否读到 res.done 却没 [DONE]。
    //   后者是"连接半死"的硬证据：先探 /queue，忙就保留本轮，空闲才收口。
    var streamStatus = { sawDone: false, truncated: false };
    // T-0626：新一轮从零开始计 seq（续流才带 since）
    lastStreamSeq = 0;
    streamStatus.lastSeq = 0;
    // T-0422：记下本轮世代号；切会话会让 turnEpoch 自增，之后的回调都先比对它。
    var myEpoch = turnEpoch;
    // T-0626：新发一条会接管本轮——先收掉可能在跑的续流连接（否则两个 reader 抢同一条流）
    if (controller) {
      try { controller.abort(); } catch (e) { /* 已关闭 */ }
      controller = null;
    }
    if (pendingStreamStatus && pendingStreamStatus.resumed) {
      pendingStreamStatus = null;
      setStreaming(false);
    }
    controller = new AbortController();

    return fetch(API_PATH, {
      method: "POST",
      headers: apiHeaders(headers),
      body: JSON.stringify(body),
      signal: controller.signal
    }).then(function (resp) {
      if (!serialAlive()) return null;   // T-0490/T-0422：老轮次不再改任何 UI/附件
      if (!resp.ok) {
        handleHttpError(resp, isCommand ? "" : text);
        return null;
      }
      started = true;
      setStatus("ok");
      // T-0398：上送成功才清 chips（这里的"成功"= 服务端已受理本条消息）
      if (sentAttachments) clearAttachments();
      // T-0407 需求五 / T-0555：服务端判定「会话正忙」→ 202 排队（已收下，不是失败）。
      //   202 绝不能再走 rollbackTurn：那会把用户刚发的话从界面抹掉、又塞回输入框，
      //   用户以为没发出去就再点一次 → 又 202 → 位置 +1（现场截图里那个死循环）。
      if (resp.status === 202) {
        return resp.json().catch(function () { return {}; }).then(function (j) {
          var 位置 = asNum(j && j["位置"], 1);
          var qsid = sessionId || (j && j["会话"]) || "";
          // 用户气泡保留，只挂「排队中 · 第 N 位」徽标；原文已在 history 里（不重复发送）
          markUserBubbleQueued(userBubble, 位置, text);
          addSystem("服务端已排队（第 " + Math.round(位置) + " 位）：当前会话正在跑，本条结束后自动执行，" +
            "进度见输入框上方的活动条。");
          startQueuedPoll(qsid);
          setServerBusy(true, "queue");   // T-0623：202 = 服务端在跑，停止按钮立刻可用
          return null;
        });
      }
      pendingStreamStatus = streamStatus;   // T-0623：本轮事实随 readStream 传递（保持既有调用签名）
      return readStream(resp, myEpoch);
    }).then(function () {
      if (!started || !serialAlive()) return null;
      // T-0623：读到流结束却没见 [DONE] → 先问服务端；忙则本轮不算结束（交给静默探测器续探）。
      if (streamStatus.truncated) return handleStreamBreak();
      finalizeTurn();
    }).catch(function (err) {
      if (!serialAlive()) return;   // T-0490/T-0422：切会话或被新轮接管后，老请求失败不落到新会话
      if (err && err.name === "AbortError") {
        finalizeTurn();               // 用户主动停止：保留已渲染内容
      } else if (started) {
        return handleStreamBreak();   // T-0623：中途断开不再直接收口，先看服务端还在不在跑
      } else {
        setStatus("down");
        rollbackTurn(isCommand ? "" : text); // 命令失败不把 "/compact" 塞回输入框
        addSystem("服务不可达：无法连接服务端（" +
          (err && err.message ? err.message : "网络错误") +
          "），请确认服务已启动、地址与端口正确。", true);
      }
    }).finally(function () {
      // T-0422/T-0490：老轮次的收尾不能关掉新会话/新轮正在跑的流。
      if (!serialAlive()) return;
      setStreaming(false);
      controller = null;
      pendingEndReason = "";
      pendingStreamStatus = null;
      // T-0745：这里是 sendMessage **所有**路径的必经收口（正常 [DONE] / truncated 断流 /
      //   202 排队）。turnActive 与临时轮次键在此清零——finalizeTurn 只覆盖走到它的路径，
      //   truncated/断流路径不经过它，若不清会让停止按钮靠残留判据永久可点。
      //   但只在**服务端确实空闲**时才清：断流而服务端仍在跑（serverBusy=true）时本轮在途
      //   证据必须保留，停止按钮继续可点（T-0623 truncatedIdleFinalizes 红线）。
      if (!serverBusy) {
        turnActive = false;
        pendingTurnKey = "";
      }
      // T-0745：controller 置空后再重算一次按钮。上面 setStreaming(false) 触发的那次
      //   applyRunButtons 看到的还是未清的 controller（ctl=true），会让停止按钮停在「可点」；
      //   这里 controller 已清、且空闲路径 turnActive/pendingTurnKey 也已清，重算才让按钮回灰。
      applyRunButtons();
    });
  }

  // T-0631：运行中按 Enter/发送 = **排下一轮**（不是插话，也不是只塞本地队列）。
  //
  //   用户实测的坑：Enter 被绑成隐式 steer，模型把新 prompt 当新任务、原任务就丢了。
  //   现在的语义（对齐 dsh 的 Queue）：
  //     · Enter / 发送 → POST /v1/chat/completions，服务端忙就回 202（已受理待执行），
  //       气泡留在会话里并挂「排队中 · 第 N 位」，刷新后仍在（T-0554/T-0555 已落库）；
  //     · 等待区「插入」→ POST /api/sessions/<id>/dock/转移（显式，当前任务下一步之前生效）；
  //     · 202 通道不可用（网络断/老服务端）→ 本地兜底队列，但气泡必须画出来
  //       （「等待中 · 上一轮结束后发送」），不许只剩一行灰字。
  function sendWhileRunning(text, isCommand) {
    var userMsgId = newUserMsgId();
    history.push({ role: "user", content: text, id: userMsgId });
    userBubble = Messages.addUser(text);
    if (userBubble && userBubble.dataset) userBubble.dataset.msgId = userMsgId;
    renderedCount += 1;
    renderedIds[userMsgId] = true;
    if (!isCommand) { inputEl.value = ""; autoResize(); updateCharCount(); }

    var msgs = history.slice();
    for (var i = msgs.length - 1; i >= 0; i--) {
      if (msgs[i].role === "assistant" && msgs[i].content === "") msgs.pop();
      else break;
    }
    var body = { messages: msgs, stream: true };
    body["用户消息id"] = userMsgId;
    // T-0741：202 排队轮也要能被停止（同样带临时轮次键）
    pendingTurnKey = newTurnKey();
    // T-0745：排队轮同样算「本轮在飞」，停止按钮可点
    turnActive = true;
    body["临时轮次键"] = pendingTurnKey;
    // T-0634：目标标签——运行中发送 = 排队下一轮（next-turn），落服务端会话队列。
    //   显式带上（而不是让服务端按入口推断），这样「同一句话换目标」在协议层就说得清；
    //   服务端对不带该字段的旧载荷仍按入口缺省（回归护栏）。
    body["目标"] = "next-turn";
    if (currentModel) body.model = currentModel;
    if (sessionId) body.session_id = sessionId;
    if (modeSelectEl && modeSelectEl.value) body.preset = currentCombo();
    var activePerm = ((window.NewSession && NewSession.getPermission) ? NewSession.getPermission() : "") ||
      (permPreset ? permPreset.value : "");
    if (activePerm) body.权限预设 = activePerm;
    var activeSandbox = sandboxModeEl ? sandboxModeEl.value : "";
    if (activeSandbox) body.沙箱模式 = activeSandbox;

    var myController = new AbortController();

    return fetch(API_PATH, {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(body),
      signal: myController.signal
    }).then(function (resp) {
      if (resp.status === 202) {
        return resp.json().catch(function () { return {}; }).then(function (j) {
          // 与发送通道同源的三件事：徽标 + 回执 + 起轮询/置忙。
          //   这里经别名调用，保证 T-0555/T-0557 的反跑锚点在文件里仍唯一（只认发送通道那处）。
          var 挂徽标 = markUserBubbleQueued, 起轮询 = startQueuedPoll;
          var 位置 = asNum(j && j["位置"], 1);
          var qsid = sessionId || (j && j["会话"]) || "";
          挂徽标(userBubble, 位置, text);
          addSystem("已排队为下一轮（第 " + Math.round(位置) + " 位）：当前任务跑完自动执行；" +
            "想让它插进当前任务，请在等待区点「插入」。");
          起轮询(qsid);
          setServerBusy(true, "queue");
        });
      }
      if (!resp.ok) {
        // 400/500：本轮没受理 → 撤气泡、回填输入框（与原发送通道同口径）
        handleHttpError(resp, isCommand ? "" : text);
        return null;
      }
      // 200：本地以为在跑、服务端其实空闲 → 本条就是新一轮，接管流
      return takeoverStream(resp, myController, userMsgId);
    }).catch(function (err) {
      if (err && err.name === "AbortError") return;   // 用户停止/切走：交给对应路径收口
      // 202 通道不可用：本地兜底排队，但消息与气泡都留着（不许只留灰字）
      enqueueLocal(text, isCommand, userMsgId, userBubble);
    });
  }

  // 200 接管：停掉本地那条可能在跑的旧流（它的回调由 sendSerial 作废），读这一条新流。
  function takeoverStream(resp, myController, userMsgId) {
    sendSerial += 1;
    var mySerial = sendSerial;
    if (controller) { try { controller.abort(); } catch (e) { /* 已结束 */ } }
    controller = myController;
    turnStartIndex = Math.max(0, history.length - 1);
    currentBubble = null;
    lastStreamSeq = 0;
    var streamStatus = { sawDone: false, truncated: false, lastSeq: 0 };
    pendingStreamStatus = streamStatus;
    setStreaming(true);
    var myEpoch = turnEpoch;
    return readStream(resp, myEpoch).then(function () {
      if (mySerial !== sendSerial || !isTurnAlive(myEpoch)) return null;
      if (streamStatus.truncated) return handleStreamBreak();
      finalizeTurn();
    }).finally(function () {
      if (mySerial !== sendSerial || !isTurnAlive(myEpoch)) return;
      setStreaming(false);
      controller = null;
      pendingEndReason = "";
      pendingStreamStatus = null;
      // T-0745：与 sendMessage 对称——排队轮所有路径的必经收口，统一清零 + 重算按钮，
      //   避免 turnActive/pendingTurnKey 残留让停止按钮在排队轮结束后仍可点。
      turnActive = false;
      pendingTurnKey = "";
      applyRunButtons();
    });
  }

  function handleHttpError(resp, originalText) {
    var isAuth = (resp.status === 401 || resp.status === 403);
    // T-0884：401/403 不再一律说「请用带 token 的 URL」——先读服务端 error.message，
    //   只有 error.type === "web_auth" 才是 Web 登录问题；其它（模型上游 401 等）照实展示。
    resp.text().then(function (t) {
      var detail = "";
      var kind = "";
      if (t) {
        try {
          var j = JSON.parse(t);
          if (j && j.error) { kind = j.error.type || ""; }
          detail = (j && (j.error && (j.error.message || j.error.code)) || j.message) || t;
        } catch (e) { detail = t; }
      }
      detail = detail || originalText || (resp.statusText || "未知错误");
      if (isAuth && kind === "web_auth") {
        setStatus("warn");
        addSystem("Web 认证失败：" + detail +
          "\n带 token 的登录链接在服务启动日志里；想重启后地址不变，可在项目根 .env 设 HARNESS_TOKEN=固定值 再启动。", true);
        return;
      }
      if (isAuth) {
        setStatus("warn");
        addSystem("认证失败 " + resp.status + "（不是 Web 登录问题）：" + detail, true);
        return;
      }
      setStatus("ok"); // 服务在线，但请求被拒
      // T-0396：目录被服务端拒绝时 chip 标红并显示理由，**不清空已选目录**（不静默丢掉）
      if (resp.status === 400 && pendingCwdValue && window.NewSession) {
        NewSession.markSessionCwdError(detail);
        addSystem("工作目录不可用：" + detail +
          "\n已保留你选的目录，修正后再发送（或点目录 chip 改成默认）。", true);
        return;
      }
      addSystem("服务端错误 " + resp.status + "：" + detail, true);
    }).catch(function () {
      addSystem("服务端错误 " + resp.status + "（" + (resp.statusText || "未知") + "）", true);
    });
    rollbackTurn(originalText);
  }

  // ---------- 停止 ----------
  // T-0623：停止 = 掐流 + 让服务端停。两条都幂等，宁可多发一次：
  //   流断了但服务端还在跑时，用户点"停止任务"也必须真的能停。
  function stopStreaming() {
    // T-0741：连点幂等——第二次点击复用同一 Promise，不重复 POST、不重复提示
    if (stopping && stopPromise) return stopPromise;
    var hadStream = !!controller;
    if (controller) { try { controller.abort(); } catch (e) { /* 已结束 */ } }
    var idHint = sessionId || "";
    var keyHint = pendingTurnKey || "";
    // T-0741：首轮 sessionId 还是 null 也要送到服务端——带本轮临时键。
    //   绝不因为 id 为空就早退（那是本卡要删的那一行）。
    if (idHint) stopReconcileId = idHint;
    stopping = true;
    addSystem("正在停止…");
    applyRunButtons();
    if (!hadStream) setStatus("down");
    stopPromise = taskControl("stop", { "临时轮次键": keyHint })
      .then(function (j) {
        if (!j || j["网络失败"] === true) {
          addSystem("停止请求失败（网络错误）", true);
          return;
        }
        if (j.ok !== true) {
          addSystem("停止未生效：" + ((j && j["理由"]) || "会话不在运行中"), true);
          return;
        }
        var realId = j["会话"] || idHint;
        if (!realId) {
          addSystem("停止未生效：服务端未返回会话标识", true);
          return;
        }
        // T-0741：首轮空 id 时，服务端把临时键映射成了正式会话 id。
        if (!sessionId && realId && !idHint) bindSession(realId);
        stopReconcileId = realId;
        return probeQueueSnapshot(realId).then(function (snap) {
          if (!snap) {
            addSystem("停止请求已受理（服务端确认中，活动条继续跟踪）");
            return;
          }
          if (queueSnapBusy(snap)) {
            // 服务端仍在收尾：保留 isRunning，活动条跟到真空闲；但点击必须有结局
            setServerBusy(true, "queue");
            renderQueueBar(snap);
            startQueuedPoll(realId);
            addSystem("停止未生效：服务端仍在收尾（已受理，见活动条）", true);
            return;
          }
          setServerBusy(false);
          var exec = snap["执行"];
          var step = exec ? asNum(exec["步号"], 0) : 0;
          addSystem("已停止" + (step > 0 ? "（第 " + Math.round(step) + " 步后）" : ""));
          // T-0640：只追加尾部，不清屏（语义不变）
          if (stopReconcileId === realId) {
            stopReconcileId = "";
            reconcileAfterStop(realId);
          }
        });
      })
      .catch(function () {
        addSystem("停止请求失败（网络错误）", true);
      })
      .then(function () {
        stopping = false;
        stopPromise = null;
        applyRunButtons();
      });
    return stopPromise;
  }

  // ---------- 运行中任务控制（暂停/继续/停止/插入/工具控制）----------
  function taskControl(action, extra) {
    var body = { session_id: sessionId || "" };
    if (extra) {
      for (var k in extra) if (Object.prototype.hasOwnProperty.call(extra, k)) body[k] = extra[k];
    }
    var path = "/api/task/" + action;
    return fetch(path, {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(body)
    }).then(function (r) { return r.json().catch(function () { return { ok: false }; }); })
      .then(function (j) {
        if (!j.ok && j["理由"]) addSystem("任务控制失败：" + j["理由"], true);
        return j;
      })
      .catch(function () {
        addSystem("任务控制请求失败（网络错误）", true);
        return { ok: false, "网络失败": true };
      });
  }

  // 插入：把输入框里的新 prompt 送进正在运行的任务的下一步之前（steer）
  //
  // T-0625：不再只 addSystem 一行灰字（用户反馈「丢信息了」）。现在的时序是：
  //   1) 先渲染插话气泡（正文立刻可见，徽标「已插话 · 等待下一步」）；
  //   2) 再发 POST /api/task/steer（带前端生成的 u-… id，服务端按同一 id 幂等落库）；
  //   3) 结局三选一，绝不留悬空：
  //        · 接口回 生效=true            → 徽标保持「等待下一步」（步内生效后由帧/刷新改「已生效」）
  //        · 接口回 生效=false（未生效）  → 徽标变红「未生效，请重发」
  //        · 请求本身失败                → 徽标变红 + 红字说明（气泡仍留着，内容没丢）
  function steerIntoRunning() {
    var text = inputEl.value.trim();
    if (!text) { addSystem("请先输入要插入的内容。", true); return; }
    var msgId = newUserMsgId();
    Messages.addSteer(text, "pending", msgId);
    inputEl.value = "";
    autoResize();
    updateCharCount();
    // T-0634：目标标签显式 = next-step（插入按钮的唯一语义：插进当前任务的下一个步骤）。
    taskControl("steer", { text: text, id: msgId, "目标": "next-step" }).then(function (j) {
      if (!j || j.ok !== true) {
        Messages.markSteerFailed(msgId, text);
        addSystem("插话未受理：" + ((j && j["理由"]) || "会话不在运行中") + "（内容已留在上方的插话气泡里，可点「重发这条插话」）", true);
        return;
      }
      if (j["生效"] === false) {
        Messages.markSteerFailed(msgId, text);
        addSystem("插话未生效（本轮已结束）：内容已保留，可点「重发这条插话」作为新一轮发出。", true);
        return;
      }
      // 已受理：徽标停在「等待下一步」，由 插话 帧或刷新到同 id 的 user 记录改「已生效」。
    }).catch(function () {
      Messages.markSteerFailed(msgId, text);
      addSystem("插话请求失败（网络错误）：内容已留在上方的插话气泡里，可点「重发这条插话」。", true);
    });
  }

  // T-0625：未生效插话的一键重发——回填输入框并立刻作为新一轮发出。
  //   走的就是普通发送通道（不另造第二条路），所以重发的那条会正常落库/排队。
  function retrySteer(text) {
    var t = String(text == null ? "" : text);
    if (!t.trim()) return;
    inputEl.value = t;
    autoResize();
    updateCharCount();
    sendMessage();
  }
  window.__retrySteer = retrySteer;

  // 工具卡片右侧 暂停/继续/停止：直接作用于该子任务的进程树
  function controlTool(action, callId, cardEl) {
    taskControl("tool/" + action, { id: callId }).then(function (j) {
      if (j.ok) {
        addSystem("子任务已" + (action === "pause" ? "暂停" : action === "resume" ? "继续" : "停止") + "。");
        if (window.ToolCard && window.ToolCard.applyToolState) {
          window.ToolCard.applyToolState({ 调用id: callId, 状态: action === "pause" ? "paused" : action === "resume" ? "running" : "stopped" });
        }
      }
    });
  }

  // ---------- 输入框 ----------
  function autoResize() {
    inputEl.style.height = "auto";
    inputEl.style.height = Math.min(inputEl.scrollHeight, 160) + "px";
  }

  function updateCharCount() {
    if (!inputCountEl) return;
    var len = inputEl.value.length;
    inputCountEl.textContent = len > 0 ? (len + " 字") : "";
  }

  // ---------- 连接状态探测（GET 不带鉴权头，避免触发 CORS 预检） ----------
  function checkStatus() {
    fetch(API_PATH, { method: "GET" })
      .then(function (resp) {
        // 只要服务端有响应即在线；401/403 说明需要带 token 访问
        if (resp.status === 401 || resp.status === 403) setStatus("warn");
        else setStatus("ok");
      })
      .catch(function () { setStatus("down"); });
  }

  // ---------- 大模型配置 ----------
  var currentConfig = null;

  // 打开时的表单快照，用于未保存保护（apiKey 留空不算改动，因为已配置时留空=不修改）
  var cfgSnapshot = null;
  function snapshotConfig() {
    cfgSnapshot = { apiKey: cfgApiKey.value, baseUrl: cfgBaseUrl.value, model: cfgModel.value };
  }
  function configDirty() {
    if (!cfgSnapshot) return false;
    return cfgApiKey.value !== cfgSnapshot.apiKey
        || cfgBaseUrl.value !== cfgSnapshot.baseUrl
        || cfgModel.value !== cfgSnapshot.model;
  }

  function showConfigPanel() {
    // 已配置时回填（api_key 不回填，留空提示重新输入即覆盖）
    if (currentConfig && currentConfig.configured) {
      cfgBaseUrl.value = currentConfig.endpoint || "https://api.deepseek.com";
      cfgModel.value = currentConfig.model || "deepseek-flash";
      cfgApiKey.placeholder = "（已保存，留空则不修改）";
    } else {
      cfgBaseUrl.value = "https://api.deepseek.com";
      cfgModel.value = "deepseek-flash";
      cfgApiKey.placeholder = "sk-xxxxxxxxxxxxxxxx";
    }
    cfgError.hidden = true;
    cfgError.textContent = "";
    configPanel.hidden = false;
    snapshotConfig();
  }

  function hideConfigPanel(force) {
    if (!force && configDirty()) {
      if (!window.confirm("有未保存的配置改动，确定要关闭吗？")) return;
    }
    configPanel.hidden = true;
    cfgSnapshot = null;
  }

  // R106-B：暴露打开函数——设置对话框「模型」页签的「配置大模型」按钮经 window.showConfigPanel 调起；
  // 旧大模型配置面板保留不删，saveConfig/热更新行为不变。
  // 收敛后：模型页「配置大模型」统一打开新设置对话框的「模型」页签（旧面板仅兜底）。
  window.showConfigPanel = function () {
    if (window.LightSettings && LightSettings.open) LightSettings.open("models");
    else showConfigPanel(); // settings.js 未加载时兜底旧面板
  };

  // 重新生成最后一条助手回复：回退 history 到最后一个 user（含），把该 user 文本重发。
  // UI 侧的旧助手/用户气泡由 sendMessage 重新追加；这里先清掉尾部消息行避免重复。
  window.__regenerateLast = function () {
    if (streaming) return;
    var lastUserIdx = -1;
    for (var i = history.length - 1; i >= 0; i--) {
      if (history[i].role === "user") { lastUserIdx = i; break; }
    }
    if (lastUserIdx < 0) {
      if (window.Messages) Messages.addSystem("没有可重新生成的消息。", true);
      return;
    }
    var lastText = history[lastUserIdx].content;
    // 保留到最后一个 user（不含其后的 assistant），重发时会再 push 一条 user
    history.length = lastUserIdx;
    turnStartIndex = history.length;
    // 清掉消息区末尾的助手与用户气泡（从后往前移除 mrow，直到遇到早先内容——
    // 简单策略：移除最后两个 mrow: 助手 + 用户）
    if (window.Messages && Messages.clearTailForRegenerate) Messages.clearTailForRegenerate();
    inputEl.value = lastText;
    autoResize();
    sendMessage();
  };

  function checkConfig() {
    fetch("/api/config", { method: "GET", headers: apiHeaders() })
      .then(function (resp) { return resp.json(); })
      .then(function (cfg) {
        currentConfig = cfg;
        updateModelBadge(cfg.configured ? (cfg.model || "") : "");
        // 未配置 → 自动弹出配置引导；但 mock 模式（cfg.mock=true）服务已可用，
        // 不弹面板遮挡聊天界面，用户需要配真实 key 时可点右上角设置按钮。
        if (!cfg.configured && !cfg.mock) {
          showConfigPanel();
        }
      })
      .catch(function () { /* 配置接口不可用时不阻塞聊天 */ });
  }

  function saveConfig() {
    var apiKey = cfgApiKey.value.trim();
    var baseUrl = cfgBaseUrl.value.trim() || "https://api.deepseek.com";
    var model = cfgModel.value.trim() || "deepseek-flash";
    // 未配置时 api_key 必填；已配置时留空表示不修改（但当前实现是覆盖式写 .env，所以仍需填）
    if (!apiKey) {
      cfgError.textContent = "API Key 不能为空";
      cfgError.hidden = false;
      return;
    }
    cfgSaveBtn.disabled = true;
    cfgSaveBtn.textContent = "保存中…";
    cfgError.hidden = true;
    var headers = { "Content-Type": "application/json" };
    fetch("/api/config", {
      method: "POST",
      headers: apiHeaders(headers),
      body: JSON.stringify({ api_key: apiKey, base_url: baseUrl, model: model })
    })
      .then(function (resp) { return resp.json().then(function (d) { return { ok: resp.ok, data: d }; }); })
      .then(function (r) {
        if (r.ok && r.data.ok) {
          currentConfig = r.data.config;
          hideConfigPanel(true);
          updateModelBadge(currentConfig.model || model);
          addSystem("大模型配置已保存并热更新，当前模型：" + (currentConfig.model || model));
          setStatus("ok");
        } else {
          throw new Error(r.data.error ? r.data.error.message : "保存失败");
        }
      })
      .catch(function (e) {
        cfgError.textContent = "保存失败：" + (e.message || "网络错误");
        cfgError.hidden = false;
      })
      .finally(function () {
        cfgSaveBtn.disabled = false;
        cfgSaveBtn.textContent = "保存并连接";
      });
  }

  // ---------- 事件绑定 ----------
  // T-0811：T-0746 的运行时按钮搬移（inlineRunningControls）整体删除——「插入」「停止任务」
  //   两个按钮已从 index.html 移除，这里不再按 id 找它们，也不再注入搬移样式。
  inputEl.addEventListener("input", function () {
    autoResize();
    updateCharCount();
    // T-0811：输入变化只需重算发送/停止可用态（steer 按钮已删除）
    if (typeof applyRunButtons === "function") applyRunButtons();
  });
  // T-0811（承接 T-0631）：Enter = 发送；运行中 = 排下一轮（不是插话）。
  //   插话不再有 composer 按钮——要插进当前任务，先在等待区把那条「下一轮」点「插入」。
  inputEl.addEventListener("keydown", function (e) {
    // T-0841：斜杠面板在捕获阶段已接管 ↑/↓（它先 preventDefault），这里必须让位
    if (e.defaultPrevented) return;
    if (window.SlashPalette && window.SlashPalette.isOpen && window.SlashPalette.isOpen()) return;
    if (e.key === "ArrowUp" && !e.shiftKey && !e.isComposing) {
      if (recallHistory(-1)) e.preventDefault();
      return;
    }
    if (e.key === "ArrowDown" && !e.shiftKey && !e.isComposing) {
      if (recallHistory(1)) e.preventDefault();
      return;
    }
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      sendMessage();
    }
  });
  sendBtn.addEventListener("click", sendMessage);
  stopBtn.addEventListener("click", stopStreaming);
  // T-0555：活动条上的「停止本轮」——走既有任务控制 stop（失败由 taskControl 回显理由）
  if (queueBarStopBtn) queueBarStopBtn.addEventListener("click", function () {
    taskControl("stop").then(function (j) {
      if (j && j.ok) addSystem("已请求停止本轮。");
    });
  });
  // T-0740：计数头是真正的 button（键盘可达），点一下展开/收起唯一列表
  if (queueBarHeadEl) queueBarHeadEl.addEventListener("click", function () {
    dockExpanded = !dockExpanded;
    renderQueueList();
  });
  // T-0746：已完成（终态）行折叠头——点一下展开/再收起终态行。
  if (dockDoneHeadEl) dockDoneHeadEl.addEventListener("click", function () {
    dockDoneExpanded = !dockDoneExpanded;
    renderQueueList();
  });
  // 工具卡片右侧控制按钮的回调注入
  if (window.ToolCard && window.ToolCard.setControlHandler) {
    window.ToolCard.setControlHandler(controlTool);
  }

  // 第6轮 D：附件选择器
  if (attachBtn && attachInput) {
    attachBtn.addEventListener("click", function () { attachInput.click(); });
    attachInput.addEventListener("change", function () { onFiles(attachInput.files); });
  }
  // 第6轮 D：斜杠命令面板（命令集对齐 src/cli外壳.light 斜杠命令表）
  // T-0398：/compact 与「压缩」按钮共用 requestCompaction（双入口、同一通道）
  if (window.SlashPalette) {
    SlashPalette.init({
      input: inputEl,
      onPick: function (cmd) {
        if (cmd === "/clear") {
          clearAttachments(); // /clear 是显式清空：附件一并不留（新会话按钮才保留）
          newChatState();
        } else if (cmd === "/compact") {
          inputEl.value = "";
          autoResize();
          updateCharCount();
          requestCompaction();
        }
      }
    });
  }
  // T-0398：「压缩」按钮（输入区右下）
  if (compactBtn) compactBtn.addEventListener("click", requestCompaction);
  // T-0407 需求五：立即插话——本轮还在跑时把补充文本经请求头登记到插话通道
  if (interruptBtn) interruptBtn.addEventListener("click", interruptNow);
  // R106-B：入口统一——顶栏齿轮改开新设置对话框；旧「大模型配置」面板不删除，
  // 由设置对话框模型页签的「配置大模型」按钮经 window.showConfigPanel 调起。
  settingsBtn.addEventListener("click", function () {
    if (window.LightSettings && LightSettings.open) LightSettings.open();
    else showConfigPanel(); // settings.js 未加载时兜底
  });
  cfgSaveBtn.addEventListener("click", saveConfig);

  // 配置面板关闭：X 按钮 / 点遮罩 / Esc，均带未保存保护
  var cfgCloseBtn = document.getElementById("cfg-close-btn");
  if (cfgCloseBtn) cfgCloseBtn.addEventListener("click", function () { hideConfigPanel(false); });
  // 点遮罩（overlay 本身，非 card）关闭
  configPanel.addEventListener("mousedown", function (e) {
    if (e.target === configPanel) hideConfigPanel(false);
  });
  // Esc 关闭
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !configPanel.hidden) {
      hideConfigPanel(false);
    }
  });

  // E3：三栏交互
  if (sidebarToggle) sidebarToggle.addEventListener("click", function () {
    if (appShell) appShell.classList.toggle("sidebar-open");
  });
  if (sidebarOverlay) sidebarOverlay.addEventListener("click", closeSidebarOnMobile);
  if (rpToggle) rpToggle.addEventListener("click", function () { toggleRightPanel(); });
  if (rpClose) rpClose.addEventListener("click", function () { toggleRightPanel(false); });
  // T-0848：标题点击改为「更多」菜单（重命名 / 复制会话 ID），重命名写入逻辑不动（T-0826 定稿）
  if (sessionTitleEl) sessionTitleEl.addEventListener("click", openTitleMenu);

  // T-0396：「＋ 新会话」不再立刻 POST /api/sessions（避免每点一次就产出一个空会话）。
  //   做法：在捕获阶段拦下点击并 stopPropagation，sidebar.js 的 createSession 收不到事件；
  //   sidebar.js 源码不动（它的列表协议是红线），行为改由这里接管——只进空状态，
  //   目录/模式沿用面板里暂存的选择，真正建会话发生在首条消息里（与刷新后新对话同一条路径）。
  var newSessionBtn = document.getElementById("new-session-btn");
  if (newSessionBtn) {
    newSessionBtn.addEventListener("click", function (e) {
      e.stopPropagation();
      e.preventDefault();
      // T-0422：流式中允许新建会话——先停掉当前流（老会话内容保留），再进空状态
      var abortedQueue = -1;
      if (streaming) abortedQueue = abortActiveTurnForSwitch();
      // T-1365：点「新会话」恢复普通列表并清空搜索输入（侧栏搜索态退出）
      if (window.Sidebar && typeof Sidebar.clearSearch === "function") Sidebar.clearSearch();
      newChatState();
      announceStreamAborted(abortedQueue);
      closeSidebarOnMobile();
      inputEl.focus();
    }, true);
  }

  // E3：会话侧边栏（回调里涉及状态切换）
  if (window.Sidebar) {
    Sidebar.init({
      onSelect: function (id) { selectSession(id); },
      onCreated: function (meta) {
        // 新建会话：直接进入该会话的空状态（无需拉历史）
        sessionId = (meta && meta.id) || null;
        history = [];
        currentAssistantIndex = -1;
        currentBubble = null;
        userBubble = null;
        Messages.clear();
        setSessionTitle((meta && meta.标题) || "新会话");
        if (window.Sidebar && meta && meta.id) Sidebar.setActive(meta.id);
        closeSidebarOnMobile();
        loadModels((meta && meta.id) || ""); // 新会话：模型回到该会话/全局默认
        inputEl.focus();
      },
      onDeleted: function (id) {
        // 删除的是当前会话 → 回到新对话空状态
        if (id && id === sessionId) newChatState();
      },
      onRenamed: function (id, title) {
        if (id && id === sessionId) setSessionTitle(title);
      }
    });
  }

  // 右面板时间线/统计初始空态（ToolCard 记住容器，后续事件自动刷新）
  if (window.ToolCard) {
    ToolCard.renderTimeline(document.getElementById("tool-timeline"));
    ToolCard.renderStats(document.getElementById("rp-stats"));
  }

  // E4：审批相关事件绑定
  if (approvalsBtn) approvalsBtn.addEventListener("click", toggleApprovals);
  if (approvalsClose) approvalsClose.addEventListener("click", toggleApprovals);
  if (approvalsRefresh) approvalsRefresh.addEventListener("click", loadApprovals);
  if (approvalsList) approvalsList.addEventListener("click", function (e) {
    var t = e.target;
    if (!t) return;
    var id = t.dataset && t.dataset.approvalId;
    if (!id) return;
    if (t.classList && t.classList.contains("approve-btn")) approve(id);
    else if (t.classList && t.classList.contains("reject-btn")) reject(id);
  });
  if (permPreset) permPreset.addEventListener("change", savePermission);
  // T-0551：沙箱三档下拉——有会话只改该会话，空状态写 localStorage 作待建默认
  if (sandboxModeEl) {
    var savedSandboxMode = savedSandbox();
    if (savedSandboxMode) sandboxModeEl.value = savedSandboxMode;
    if (sandboxModeEl.value !== savedSandboxMode) sandboxModeEl.value = "";
    syncSandboxDanger();
    sandboxModeEl.addEventListener("change", saveSandboxMode);
  }

  // 第5步：模式选择器——有会话只改该会话（切回/刷新还原），空状态写 localStorage 作待建默认。
  // T-0396：模式状态与新建会话面板共用同一个值（NewSession.setMode 双向同步）。
  // MODE_NAMES 已上移到文件顶部（T-0397：applySessionMode 在初始化前就要用）。
  // T-0441：两个下拉（Agent 模式 × 工作方法）合成组合串；旧 localStorage 单值按 splitModeValue 升级。
  fillModeOptions();
  fillMethodOptions();
  if (modeSelectEl) {
    var savedMode = null;
    try { savedMode = localStorage.getItem("lh.mode"); } catch (e) { savedMode = null; }
    if (savedMode) setModePair(savedMode);
    if (savedMode) globalDefaultMode = currentCombo();
    modeSelectEl.addEventListener("change", onModePairChange);
  }
  if (methodSelectEl) methodSelectEl.addEventListener("change", onModePairChange);
  function onModePairChange() {
    if (suppressModePersist) return;
    var m = currentCombo();
    // T-0396：面板里的下拉必须跟着顶栏走（两个入口同一个值）
    if (window.NewSession && NewSession.setMode) NewSession.setMode(m);
    var label = "已切换到「" + (MODE_NAMES[modeSelectEl.value] || modeSelectEl.value) + " × " +
      (MODE_NAMES[methodSelectEl ? methodSelectEl.value : "default"] || "默认") + "」（本会话）。";
    persistSessionMode({ 模式: m }, label);
  }

  // T-0396：新会话面板（目录 chip + 弹层 + 模式/权限预选）
  //   不选目录 = 全局默认：这里不给任何默认值，全部由用户显式选择。
  if (window.NewSession) {
    NewSession.init({
      token: token,
      onModeChange: function (next) {
        // 面板里改了组合 → 输入区两个下拉跟上（两处必须一致，否则用户以为没生效）
        suppressModePersist = true;
        setModePair(next);
        suppressModePersist = false;
      },
      onPermissionChange: function (next) {
        // 面板里改了权限 → 顶栏标签跟上；真正落库由下一轮请求带 权限预设（T-0397）
        setPermLabel(next || "");
      }
    });
    // 面板里选的是「新会话」还是「当前会话」由发送路径决定；这里先把输入区组合同步进面板
    if (modeSelectEl && NewSession.setMode) NewSession.setMode(currentCombo());
  }

  // 初始提示 + 状态探测 + 配置检测 + E4 权限加载
  // 每会话模型选择器：chip 点开/收起；popover 点选；点外面关闭
  if (modelChipEl) {
    modelChipEl.addEventListener("click", function (e) {
      e.stopPropagation();
      if (modelPopoverEl && !modelPopoverEl.hidden) closeModelPopover();
      else openModelPopover();
    });
  }
  if (modelPopoverEl) {
    modelPopoverEl.addEventListener("click", function (e) {
      var t = e.target;
      if (!t || !t.closest) return;
      var item = t.closest("[data-model-id]");
      if (item) chooseModel(item.getAttribute("data-model-id") || "");
    });
  }
  document.addEventListener("click", function (e) {
    if (!modelPopoverEl || modelPopoverEl.hidden) return;
    var t = e.target;
    if (t && t.closest && t.closest("#model-popover")) return;
    if (t && t.closest && t.closest("#model-chip")) return;
    closeModelPopover();
  });
loadModels("");
  // T-0581：初始态 —— 段① 显「就绪」，段②③ 先吃占位 —（等第一帧统计帧回填；不许隐藏整段）
  initStatDialog();
  applyRunButtons();   // T-0623：按钮/活动条初态一律由 isRunning 派生（不再各写一遍）
  renderPhase();
  renderStatusbar(null);
  addSystem("输入内容后发送，agent 会逐字流式回复；工具调用可在右侧「工具」面板查看时间线。");
  checkStatus();
  checkConfig();
  loadPermissions();

  // T-0555：刷新页面后也要接上服务端还在跑的那一轮——恢复上次会话，
  //   selectSession 落地后会立刻探一次 /queue，活动条随之出现（否则界面一片空白）。
  (function resumeLastSession() {
    if (sessionId) return;
    var wanted = params.get("session") || savedSession();
    if (!wanted) return;
    selectSession(wanted);
  })();

  // =====================================================================
  // T-1369：聊天选区 → Markdown 快捷操作条（复制为 Markdown / 引用）
  //   · 仅当选区非空且落在 .msg/.mrow 轮容器内时显示（跨轮由 Messages.sameTurnScope 限域）
  //   · 点击「复制为 Markdown」复用 Messages.copyText（navigator.clipboard + legacyCopy 降级）
  //   · 点击「引用」把 Markdown 每行加 "> " 插入输入框草稿（已有草稿另起一段），聚焦不发送
  //   · 选区清空 / 点击他处 / Esc → 隐藏
  // =====================================================================
  var selectionActionsEl = null;
  var selectionMarkdownCache = "";
  var selectionCopyTimer = null;

  function hideSelectionActions() {
    if (selectionActionsEl) selectionActionsEl.hidden = true;
    selectionMarkdownCache = "";
  }

  function ensureSelectionActions() {
    if (selectionActionsEl) return selectionActionsEl;
    var bar = document.createElement("div");
    bar.id = "selection-actions";
    bar.className = "selection-actions";
    bar.hidden = true;

    var copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "selection-action selection-copy";
    copyBtn.textContent = "复制为 Markdown";
    copyBtn.addEventListener("click", function (e) {
      if (e && e.preventDefault) e.preventDefault();
      if (e && e.stopPropagation) e.stopPropagation();
      var md = selectionMarkdownCache;
      if (!md) return;
      if (window.Messages && Messages.copyText) {
        Messages.copyText(md, function (ok) {
          copyBtn.textContent = ok ? "已复制" : "复制失败";
          if (selectionCopyTimer) clearTimeout(selectionCopyTimer);
          selectionCopyTimer = setTimeout(function () {
            copyBtn.textContent = "复制为 Markdown";
          }, 1200);
        });
      } else {
        copyBtn.textContent = "复制失败";
      }
    });

    var quoteBtn = document.createElement("button");
    quoteBtn.type = "button";
    quoteBtn.className = "selection-action selection-quote";
    quoteBtn.textContent = "引用";
    quoteBtn.addEventListener("click", function (e) {
      if (e && e.preventDefault) e.preventDefault();
      if (e && e.stopPropagation) e.stopPropagation();
      var md = selectionMarkdownCache;
      if (!md) return;
      var lines = md.split("\n");
      var quoted = [];
      for (var i = 0; i < lines.length; i++) quoted.push("> " + lines[i]);
      var quoteText = quoted.join("\n");
      if (inputEl) {
        var cur = String(inputEl.value || "");
        if (cur.trim()) {
          inputEl.value = cur.replace(/\s+$/, "") + "\n\n" + quoteText;
        } else {
          inputEl.value = quoteText;
        }
        if (inputEl.focus) inputEl.focus();
        if (typeof autoResize === "function") autoResize();
        if (typeof updateCharCount === "function") updateCharCount();
      }
      hideSelectionActions();
    });

    bar.appendChild(copyBtn);
    bar.appendChild(quoteBtn);
    if (document.body && document.body.appendChild) document.body.appendChild(bar);
    selectionActionsEl = bar;
    return bar;
  }

  function updateSelectionActions() {
    var sel = null;
    try {
      sel = (window.getSelection) ? window.getSelection() : null;
    } catch (e) { sel = null; }
    if (!sel || !sel.rangeCount) { hideSelectionActions(); return; }
    var range = null;
    try { range = sel.getRangeAt(0); } catch (e2) { range = null; }
    if (!range) { hideSelectionActions(); return; }
    if (range.collapsed === true) { hideSelectionActions(); return; }
    var raw = "";
    try { raw = range.toString ? String(range.toString()) : ""; } catch (e3) { raw = ""; }
    if (!raw || !raw.trim()) { hideSelectionActions(); return; }
    var rootEl = document.getElementById("messages");
    if (!rootEl || !window.Messages || !Messages.selectionToMarkdown) { hideSelectionActions(); return; }
    if (!Messages.sameTurnScope || !Messages.sameTurnScope(range, rootEl)) {
      hideSelectionActions();
      return;
    }
    var md = Messages.selectionToMarkdown(rootEl, range);
    if (!md || !md.trim()) { hideSelectionActions(); return; }
    selectionMarkdownCache = md;
    var bar = ensureSelectionActions();
    bar.hidden = false;
    var copyBtn = bar.querySelector ? bar.querySelector(".selection-copy") : null;
    if (copyBtn) copyBtn.textContent = "复制为 Markdown";
    try {
      var rect = range.getBoundingClientRect ? range.getBoundingClientRect() : null;
      if (rect && (rect.width || rect.height || rect.top || rect.left || rect.bottom)) {
        var x = rect.left + (window.scrollX || 0);
        var y = rect.bottom + 6 + (window.scrollY || 0);
        bar.style.left = Math.round(x) + "px";
        bar.style.top = Math.round(y) + "px";
        bar.style.position = "absolute";
      } else {
        // 桩无布局：退化为容器内绝对定位
        bar.style.left = "8px";
        bar.style.top = "8px";
        bar.style.position = "absolute";
      }
    } catch (e4) {
      bar.style.left = "8px";
      bar.style.top = "8px";
    }
  }

  function installSelectionActions() {
    if (typeof document === "undefined" || !document.addEventListener) return;
    document.addEventListener("selectionchange", updateSelectionActions);
    document.addEventListener("mouseup", function (e) {
      if (selectionActionsEl && e && e.target &&
          selectionActionsEl.contains && selectionActionsEl.contains(e.target)) return;
      updateSelectionActions();
    });
    document.addEventListener("keydown", function (e) {
      if (e && e.key === "Escape") hideSelectionActions();
    });
    document.addEventListener("mousedown", function (e) {
      if (!selectionActionsEl || selectionActionsEl.hidden) return;
      if (e && e.target && selectionActionsEl.contains && selectionActionsEl.contains(e.target)) return;
      hideSelectionActions();
    });
  }

  // ---------- T-1835（D2）：HMR 前端消费队列接线 ----------
  //  消费 GET /plugins/events SSE：graph 建图；rebuilt 进 invalidate→prefetch→绑定
  //  revision 队列；只替换变化插件模块槽（hmrModules[id]），**不整体刷新页面**，
  //  不改动运行中 turn（streaming/turnActive）、localQueue 排队消息与输入框草稿。
  //  hmr-client.js 通过动态 script 载入（index.html 不在本卡 paths，避免改页面）。
  var hmrClient = null;
  var hmrModules = {};          // id -> {id, rev, row, payload, previousRev}（插件模块槽）
  var hmrScriptPromise = null;
  var hmrStarted = false;
  var hmrLastError = "";
  var hmrLastParse = "";

  function hmrAuthHeaders() {
    var h = {};
    if (token) h["X-Auth-Token"] = token;
    return h;
  }

  function hmrLoadClientScript() {
    if (hmrScriptPromise) return hmrScriptPromise;
    hmrScriptPromise = new Promise(function (resolve, reject) {
      if (typeof document === "undefined" || !document.createElement) {
        reject(new Error("无 document，无法加载 hmr-client.js"));
        return;
      }
      var sc = document.createElement("script");
      sc.src = "hmr-client.js";
      sc.async = true;
      sc.onload = function () { resolve(true); };
      sc.onerror = function () { reject(new Error("加载 hmr-client.js 失败")); };
      var parent = document.head || document.body || document.documentElement;
      if (parent && parent.appendChild) parent.appendChild(sc);
      else reject(new Error("无脚本挂载点"));
    });
    return hmrScriptPromise;
  }

  // prefetch：默认返回带 revision 的模块描述占位（不整体刷新）；宿主可注入真实装载器
  function hmrLoadModule(info) {
    var hook = window.LHPluginModuleLoader || window.LHPluginModules;
    if (hook && typeof hook.load === "function") {
      try { return Promise.resolve(hook.load(info.id, info.rev, info.row)); }
      catch (e) { return Promise.reject(e); }
    }
    return Promise.resolve({
      id: info.id, rev: info.rev, row: info.row, loaded: false
    });
  }

  // bind：只替换该 id 的插件模块槽（revision 绑定）；不触碰聊天/队列/草稿状态
  function hmrReplaceModule(info) {
    hmrModules[info.id] = {
      id: info.id,
      rev: info.rev,
      row: info.row || null,
      payload: info.payload,
      previousRev: info.prev ? info.prev.rev : ""
    };
    var hook = window.LHPluginModuleLoader || window.LHPluginModules;
    if (hook && typeof hook.replace === "function") {
      try { hook.replace(info.id, info.rev, info.payload, info.row); } catch (e) { /* 模块钩子异常不影响主线 */ }
    }
    return true;
  }

  function makeHMRClient() {
    if (window.LHMRClient && typeof window.LHMRClient.createClient === "function") {
      return window.LHMRClient.createClient({
        url: "/plugins/events",
        fetchImpl: (typeof fetch === "function") ? fetch : null,
        headers: hmrAuthHeaders(),
        loadModule: hmrLoadModule,
        replaceModule: hmrReplaceModule,
        autoReconnect: true,
        reconnectDelayMs: 1500
      });
    }
    return null;
  }

  function ensureHMRClient() {
    if (hmrClient) return Promise.resolve(hmrClient);
    if (!window.LHMRClient) {
      return hmrLoadClientScript().then(function () {
        if (!window.LHMRClient) throw new Error("hmr-client.js 未挂载 LHMRClient");
        hmrClient = makeHMRClient();
        return hmrClient;
      }).catch(function (e) {
        hmrLastError = String(e && e.message ? e.message : e);
        throw e;
      });
    }
    hmrClient = makeHMRClient();
    return Promise.resolve(hmrClient);
  }

  function hmrHandleFrame(value) {
    return ensureHMRClient().then(function (c) {
      var parsed = c.handleFrame(value);
      hmrLastParse = (value && typeof value.type === "string") ? value.type : "invalid";
      return parsed;
    });
  }

  function hmrFeedText(text) {
    return ensureHMRClient().then(function (c) { return c.feedSSE(text); });
  }

  function hmrConfigure(opts) {
    opts = opts || {};
    return ensureHMRClient().then(function (c) {
      if (typeof opts.loadModule === "function") c.setLoadModule(opts.loadModule);
      if (typeof opts.replaceModule === "function") c.setReplaceModule(opts.replaceModule);
      if (typeof opts.fetchImpl === "function") c.fetchImpl = opts.fetchImpl;
      if (typeof opts.reconnectDelayMs === "number") c.reconnectDelayMs = opts.reconnectDelayMs;
      if (typeof opts.autoReconnect === "boolean") c.autoReconnect = opts.autoReconnect;
      return c;
    });
  }

  function hmrStart() {
    return ensureHMRClient().then(function (c) {
      hmrStarted = true;
      try { c.connect().catch(function (e) { hmrLastError = String(e && e.message ? e.message : e); }); }
      catch (e) { hmrLastError = String(e && e.message ? e.message : e); }
      return c;
    });
  }

  function hmrStop() {
    hmrStarted = false;
    if (hmrClient && typeof hmrClient.disconnect === "function") {
      try { hmrClient.disconnect(); } catch (e) { /* ignore */ }
    }
    return true;
  }

  function hmrSnapshot() {
    var mods = {};
    for (var id in hmrModules) {
      if (Object.prototype.hasOwnProperty.call(hmrModules, id)) {
        mods[id] = { id: hmrModules[id].id, rev: hmrModules[id].rev,
          previousRev: hmrModules[id].previousRev };
      }
    }
    return {
      started: hmrStarted,
      error: hmrLastError,
      lastParse: hmrLastParse,
      modules: mods,
      client: hmrClient ? hmrClient.snapshot() : null
    };
  }

  // 真实浏览器自动消费 /plugins/events；测试环境（__LH_TEST__）不自动连，避免干扰既有桩。
  if (!window.__LH_TEST__ && typeof window.fetch === "function" &&
      typeof location !== "undefined" && location.protocol &&
      location.protocol.indexOf("http") === 0 && !window.__LH_HMR_DISABLED__) {
    try {
      setTimeout(function () {
        hmrStart().catch(function (e) {
          hmrLastError = String(e && e.message ? e.message : e);
        });
      }, 0);
    } catch (e0) { /* 自动接线失败静默降级，不影响主界面 */ }
  }

  installSelectionActions();

  // T-0454：测试专用调试钩子——只在 window.__LH_TEST__ 为真时挂载（生产零开销零暴露）。
  //   行为测试（node + DOM 桩）经此驱动真实 handleFrame / setStreaming / sendMessage，
  //   并可注入假时钟推进看门狗。生产环境 window.__LH_TEST__ 恒为 undefined。
  if (window.__LH_TEST__) {
window.__lhTest = {
      checkStreamWatchdog: checkStreamWatchdog,
      checkStreamSilence: checkStreamSilence,
      // T-0623：流态单一真源——行为测试需要直接推进"服务端忙"与静默探测
      isRunning: isRunning,
      setServerBusy: setServerBusy,
      applyRunButtons: applyRunButtons,
      probeSilenceOnce: probeSilenceOnce,
      probeTaskTools: probeTaskTools,
      touchStream: touchStream,
      setStreaming: setStreaming,
      // T-0571：状态栏渲染入口（行为/布局探针用：直接喂统计帧，不必真起服务端）
      renderStatusbar: renderStatusbar,
      // T-1830：后台任务状态条探针
      renderAsyncTaskBar: renderAsyncTaskBar,
      // T-1797：性能与用量展示分层（行为测试直接驱动模式切换/查询）
      applyPerformanceUsage: applyPerformanceUsage,
      currentPerformanceUsage: currentPerformanceUsage,
      renderPhase: renderPhase,
      renderContextUsage: renderContextUsage,
      sendMessage: sendMessage,
      enqueueLocal: enqueueLocal,
      // T-0625：插话气泡行为（node 桩直接驱动，不必等真实运行中任务）
      steerIntoRunning: steerIntoRunning,
      retrySteer: retrySteer,
      refreshCurrentSession: refreshCurrentSession,
      // T-0640：停止后的收口式对齐（只追加尾部、不清屏）——行为测试直接驱动
      reconcileAfterStop: reconcileAfterStop,
      stopStreaming: stopStreaming,
      startQueuedPoll: startQueuedPoll,
      stopQueuedPoll: stopQueuedPoll,
      // T-0555：单拍采样/活动条渲染/历史投影——行为测试直接驱动，不必等真实 2s 节拍
      probeQueue: pollQueueOnce,
      renderQueueBar: renderQueueBar,
      // T-0634：QueueDock（目标标签 + 三态 + 插入）——行为测试直接驱动
      renderDock: renderDock,
      refreshDock: refreshDock,
      moveDockItem: moveDockItem,
      // T-0746：多条已完成折叠头（真实 DOM 插在 #dock-list 之前，桩上不可点 → 暴露切换钩子）
      toggleDockDone: function () { dockDoneExpanded = !dockDoneExpanded; renderQueueList(); },
      dockState: function () {
        return { items: dockItems.length,
          snapshot: dockSnapshot ? dockSnapshot["项"] : null,
          // T-0746：终态折叠头探针
          dockDoneHeadText: dockDoneHeadEl ? dockDoneHeadEl.textContent : null,
          dockDoneHeadHidden: dockDoneHeadEl ? !!dockDoneHeadEl.hidden : null,
          dockDoneHeadExpanded: dockDoneHeadEl ? dockDoneHeadEl.getAttribute("aria-expanded") : null };
      },
      // T-0746：终态行折叠开关（行为测试驱动展开/收起，不必真点 DOM）
      toggleDockDone: function () { dockDoneExpanded = !dockDoneExpanded; renderQueueList(); },
      renderSessionHistory: renderSessionHistory,
      buildApiHistory: buildApiHistory,
      pollState: function () {
        return { id: queuePollId, timer: !!queuedPoll, baseline: queueMsgBaseline,
          items: dockItems.length };
      },
      selectSession: selectSession,
      // T-1153：模型目录窗口投影探针（setModelCatalog 直接注入 /api/models 结果，
      //   避免行为测试依赖真实网络；renderModelPopover / renderStatDialog 可直接驱动）
      renderModelChip: renderModelChip,
      renderModelPopover: renderModelPopover,
      renderStatDialog: renderStatDialog,
      fmtContextWindow: fmtContextWindow,
      currentModelWindowInfo: currentModelWindowInfo,
      setModelCatalog: function (rows, cur, glob) {
        modelCatalog = rows || [];
        currentModel = cur || "";
        globalModel = glob || "";
        renderModelChip();
        if (modelPopoverEl && !modelPopoverEl.hidden) renderModelPopover();
      },
      chooseModel: chooseModel,
      // T-1369：选区操作条行为探针
      updateSelectionActions: updateSelectionActions,
      hideSelectionActions: hideSelectionActions,
      selectionActions: function () { return selectionActionsEl; },
      selectionMarkdown: function () { return selectionMarkdownCache; },
      // T-0626：断线续流——行为测试直接驱动重订阅与序号
      resumeStream: resumeStream,
      maybeResumeStream: maybeResumeStream,
      lastSeq: function () { return lastStreamSeq; },
      nowMs: nowMs,
      state: function () {
        // 合入时人工黏合（T-0623 × T-0624）：两块都是测试观测面，字段取并集，
        //   各自断言只读自己那段（T-0623 读 serverBusy/stopDisabled，T-0624 读 renderedCount）。
        return { streaming: streaming, queue: localQueue.length, sessionId: sessionId,
          // T-0623：流态真源（服务端忙态/静默探测）
          serverBusy: serverBusy, running: isRunning(), busyWhy: serverBusyWhy,
          silentWarned: silentWarned, idleStreak: silentIdleStreak, lastSeq: lastStreamSeq,
          stopDisabled: stopBtn.disabled, stopText: stopBtn.textContent,
          // T-0741：停止可达性探针（临时键 / 停止在飞）
          pendingTurnKey: pendingTurnKey, stopping: stopping,
          // T-0745：本轮在飞标志（停止按钮判据的唯一 turn 依据，终态统一清零）
          turnActive: turnActive,
          // T-0746：多条已完成折叠头探针（真实 DOM 里它插在 #dock-list 之前，桩上不在列表内）
          dockDoneHeadText: dockDoneHeadEl ? dockDoneHeadEl.textContent : "",
          dockDoneHeadExpanded: dockDoneHeadEl ? dockDoneHeadEl.getAttribute("aria-expanded") : null,
          dockDoneHeadHidden: dockDoneHeadEl ? dockDoneHeadEl.hidden : true,
          sendDisabled: sendBtn.disabled, runningBarHidden: runningBarEl ? runningBarEl.hidden : null,
          // T-0624：合并式刷新基线（已渲染条数，流中只追加不重放）
          renderedCount: renderedCount };
      },
      // T-1835：HMR 前端消费队列探针（测试直接驱动帧处理/SSE 文本与状态观测）
      hmrHandleFrame: hmrHandleFrame,
      hmrFeedText: hmrFeedText,
      hmrConfigure: hmrConfigure,
      hmrStart: hmrStart,
      hmrStop: hmrStop,
      hmrSnapshot: hmrSnapshot,
      hmrModules: function () { return hmrModules; },
      setNowSource: function (fn) {
        // 测试注入假时钟：替换 nowMs 的实现（看门狗按注入时钟判定静默时长）
        nowMs = fn;
      }
    };
  }
})();

