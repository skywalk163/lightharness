/* =====================================================================
 * lightharness WebUI — E3 消息渲染组件（messages.js，零依赖）
 * ---------------------------------------------------------------------
 * 职责：五种消息的 DOM 渲染
 *  1. 用户消息：右侧，浅色气泡，带头像
 *  2. 助手消息：左侧，深色气泡，带头像 + 流式光标 + 轻量 Markdown
 *     （``` 代码块带语言标签与复制按钮、行内 `code`、**加粗**、换行）
 *  3. 工具调用：包装 ToolCard 卡片进入消息流（依赖 tool-card.js）
 *  4. 工具结果：合并进对应卡片（按 调用id 定位）
 *  5. 系统消息：居中灰字（错误态红色）
 * 另提供：会话历史回放（E2 记录：{角色, 内容}）、清空、复制文本。
 * 全局暴露 window.Messages；由 app.js 调用。
 * ===================================================================== */
(function () {
  "use strict";

  // ==== T-1799：failure-copy 内嵌副本（与 webui/failure-copy.js 的 core 逐字一致，测试比对）。
  // 静态资源白名单（src/web服务器.light）不在本卡允许路径内，故不新增 script 标签，
  // 由本文件直接提供同一实现；浏览器无需额外请求即可获得失败轮文案能力。
  var __lhFailureCopy = (function () {
/* <failure-copy-core> */
  var RULES = {
    AUTH_ERROR: { cause: "认证失败", next: "请检查 API Key 或登录凭据是否有效，然后重试。", allowDiagnostic: false },
    ACCOUNT_TOKEN_INVALID: { cause: "账号令牌已失效", next: "请重新登录或更新账号凭据后重试。", allowDiagnostic: false },
    INVALID_CREDENTIAL: { cause: "凭据无效", next: "请检查密钥或登录信息后重试。", allowDiagnostic: false },
    MISSING_CREDENTIAL: { cause: "缺少凭据", next: "请先配置模型 API Key 或登录账号后重试。", allowDiagnostic: false },
    ACCOUNT_SIGN_IN_REQUIRED: { cause: "需要重新登录", next: "请登录账号后重试。", allowDiagnostic: false },
    QUOTA: { cause: "额度不足", next: "请检查账户余额或配额后重试。", allowDiagnostic: false },
    ACCOUNT_QUOTA: { cause: "账号额度不足", next: "请检查账号额度或套餐配额后重试。", allowDiagnostic: false },
    RATE_LIMIT: { cause: "请求过于频繁", next: "请稍候片刻再重试，或降低请求频率。", allowDiagnostic: true },
    TIMEOUT: { cause: "请求超时", next: "请检查网络或服务端状态后重试。", allowDiagnostic: true },
    NETWORK_ERROR: { cause: "网络连接失败", next: "请检查网络与端点地址后重试。", allowDiagnostic: true },
    EMPTY_RESPONSE: { cause: "模型返回了空回复", next: "请重试，或更换模型后再试。", allowDiagnostic: true },
    PARAM_SCHEMA_INVALID: { cause: "请求参数不被模型接受", next: "请检查模型名与请求参数后重试。", allowDiagnostic: true },
    DRIVER_ERROR: { cause: "驱动失败", next: "模型调用未能完成；对话未中断，请检查模型配置与网络后重发，或发送「继续」。", allowDiagnostic: true },
    SAVE_ERROR: { cause: "会话保存失败", next: "请检查磁盘与会话存储后重试，本轮回复可能没有保存。", allowDiagnostic: true }
  };

  // 兼容别名（上游常见写法 → 本表规范码）；AUTH/额度类按敏感处理。
  var ALIASES = {
    "AUTH": "AUTH_ERROR",
    "UNAUTHORIZED": "AUTH_ERROR",
    "AUTH_FAILED": "AUTH_ERROR",
    "INVALID_API_KEY": "AUTH_ERROR",
    "ACCOUNT_SIGNIN_REQUIRED": "ACCOUNT_SIGN_IN_REQUIRED",
    "INSUFFICIENT_QUOTA": "QUOTA",
    "RATE_LIMITED": "RATE_LIMIT"
  };

  var SENSITIVE_CODES = {
    AUTH_ERROR: true,
    ACCOUNT_TOKEN_INVALID: true,
    INVALID_CREDENTIAL: true,
    MISSING_CREDENTIAL: true,
    ACCOUNT_SIGN_IN_REQUIRED: true,
    QUOTA: true,
    ACCOUNT_QUOTA: true
  };

  function normalizeCode(raw) {
    if (raw == null) return "";
    var s = String(raw).replace(/^\s+|\s+$/g, "").toUpperCase();
    s = s.replace(/[\s\-]+/g, "_");
    s = s.replace(/_+/g, "_");
    if (ALIASES[s]) s = ALIASES[s];
    return s;
  }

  function httpStatusOf(code) {
    var m = /^HTTP_(\d{3})$/.exec(code);
    return m ? parseInt(m[1], 10) : 0;
  }

  function isSensitiveCode(code) {
    var c = normalizeCode(code);
    if (SENSITIVE_CODES[c]) return true;
    var st = httpStatusOf(c);
    return st === 401 || st === 403 || st === 402;
  }

  function scrubSecrets(text) {
    var s = String(text == null ? "" : text);
    s = s.replace(/\bsk-[A-Za-z0-9_\-]+/g, "sk-***");
    s = s.replace(/(Bearer\s+)[A-Za-z0-9._\-]+/gi, "$1***");
    s = s.replace(/((?:api[_-]?key|access[_-]?token|auth[_-]?token|token|secret|password|authorization)\s*[:=]\s*["']?)[^\s"'&,}]+/gi, "$1***");
    return s;
  }

  function ruleFor(code) {
    var c = normalizeCode(code);
    if (isSensitiveCode(c)) {
      if (RULES[c]) return RULES[c];
      return { cause: "认证失败（HTTP " + httpStatusOf(c) + "）", next: "请检查凭据、权限或额度后重试。", allowDiagnostic: false };
    }
    var st = httpStatusOf(c);
    if (st) {
      if (st === 429) return { cause: "请求过于频繁（HTTP 429）", next: "请稍候片刻再重试。", allowDiagnostic: true };
      if (st >= 500) return { cause: "服务端错误（HTTP " + st + "）", next: "模型服务暂时不可用，请稍后重试。", allowDiagnostic: true };
      return { cause: "请求被拒绝（HTTP " + st + "）", next: "请检查端点地址、模型名与请求参数后重试。", allowDiagnostic: true };
    }
    if (RULES[c]) return RULES[c];
    return null;
  }

  function failureCopy(code, diagnostic) {
    var c = normalizeCode(code);
    var r = ruleFor(c);
    var cause, next, allowDiag;
    if (!r) {
      c = "UNKNOWN";
      cause = "内部错误";
      next = "发生未预期的问题；请重试，若持续出现请反馈。";
      allowDiag = false;
    } else {
      cause = r.cause;
      next = r.next;
      allowDiag = r.allowDiagnostic === true && !isSensitiveCode(c);
    }
    var out = { code: c, cause: cause, message: cause + "，" + next };
    if (allowDiag) {
      var d = scrubSecrets(diagnostic == null ? "" : diagnostic).replace(/^\s+|\s+$/g, "");
      if (d) out.diagnostic = d;
    }
    return out;
  }

  function inferFailureCode(source) {
    if (source == null) return "UNKNOWN";
    if (typeof source === "string") {
      var sc = normalizeCode(source);
      if (ruleFor(sc) || httpStatusOf(sc)) return sc;
      return inferFromText(source) || "UNKNOWN";
    }
    if (typeof source !== "object") return "UNKNOWN";
    var rawCode = source.code != null ? source.code
      : (source["代码"] != null ? source["代码"]
      : (source["失败码"] != null ? source["失败码"]
      : (source["失败代码"] != null ? source["失败代码"]
      : (source.failureCode != null ? source.failureCode : ""))));
    var rawType = source.type != null ? source.type : (source["类型"] != null ? source["类型"] : "");
    var text = source.message != null ? source.message
      : (source["消息"] != null ? source["消息"]
      : (source["失败原因"] != null ? source["失败原因"]
      : (source.failureReason != null ? source.failureReason : "")));
    var codeRaw = normalizeCode(rawCode);
    if (codeRaw) {
      if (ruleFor(codeRaw)) return codeRaw;
      if (httpStatusOf(codeRaw)) return codeRaw;
      return codeRaw;
    }
    var fromText = inferFromText(String(text));
    if (fromText) return fromText;
    var t = normalizeCode(rawType);
    if (t === "DRIVER_ERROR") return "DRIVER_ERROR";
    if (t === "SAVE_ERROR") return "SAVE_ERROR";
    if (t === "WEB_AUTH" || t === "AUTH" || t === "AUTH_ERROR") return "AUTH_ERROR";
    if (t === "RATE_LIMIT") return "RATE_LIMIT";
    return "UNKNOWN";
  }

  function inferFromText(raw) {
    var s = String(raw == null ? "" : raw);
    var u = s.toUpperCase();
    if (/ACCOUNT_TOKEN_INVALID/.test(u)) return "ACCOUNT_TOKEN_INVALID";
    if (/INVALID_CREDENTIAL/.test(u)) return "INVALID_CREDENTIAL";
    if (/MISSING_CREDENTIAL/.test(u)) return "MISSING_CREDENTIAL";
    if (/ACCOUNT_SIGN_IN_REQUIRED/.test(u)) return "ACCOUNT_SIGN_IN_REQUIRED";
    if (/ACCOUNT_QUOTA/.test(u)) return "ACCOUNT_QUOTA";
    if (/(^|[^A-Z_])(AUTH|AUTH_ERROR|401|403)([^0-9]|$)|认证失败|UNAUTHORIZED|INVALID_API_KEY|API KEY.*(无效|失效|错误)/i.test(s)) return "AUTH_ERROR";
    if (/(^|[^A-Z_])(QUOTA|402)([^0-9]|$)|额度不足|余额不足|INSUFFICIENT_QUOTA|QUOTA_EXCEEDED/i.test(s)) return "QUOTA";
    if (/(^|[^A-Z_])(RATE_LIMIT|429)([^0-9]|$)|速率限制|请求过于频繁|RATE LIMITED|TOO MANY REQUESTS/i.test(s)) return "RATE_LIMIT";
    if (/TIMEOUT|请求超时|超时/i.test(s)) return "TIMEOUT";
    if (/EMPTY_RESPONSE|空完成|空回复/i.test(s)) return "EMPTY_RESPONSE";
    if (/NETWORK_ERROR|网络错误|NETWORK ERROR|ECONNREFUSED|ECONNRESET|FETCH FAILED/i.test(s)) return "NETWORK_ERROR";
    if (/PARAM_SCHEMA_INVALID|参数格式|PARAM_SCHEMA/i.test(s)) return "PARAM_SCHEMA_INVALID";
    return "";
  }

  return {
    failureCopy: failureCopy,
    inferFailureCode: inferFailureCode,
    normalizeCode: normalizeCode,
    isSensitiveCode: isSensitiveCode,
    ruleFor: ruleFor,
    scrubSecrets: scrubSecrets,
    RULES: RULES,
    SENSITIVE_CODES: SENSITIVE_CODES
  };
  /* </failure-copy-core> */
  })();
  if (typeof window !== "undefined" && !window.FailureCopy) window.FailureCopy = __lhFailureCopy;

  var messagesEl = null;
  var toBottomEl = null;
  var unreadWhileUp = false; // T-0552：用户上翻期间是否又来了新内容（红点）

  function root() {
    if (!messagesEl) messagesEl = document.getElementById("messages");
    return messagesEl;
  }

  function toBottomBtn() {
    if (!toBottomEl) toBottomEl = document.getElementById("to-bottom");
    return toBottomEl;
  }

  // ---------- T-0744：回放批处理（同样内容、更少重建/重排） ----------
  // 现场症状：「每次切会话要等好几秒，消息几条就出来了，但界面会先白/卡一下」。
  // 旧路径每加一行都 ① appendChild 到活树 ② stickToBottom() —— 后者读 scrollHeight /
  //   写 scrollTop，等于**每条消息强制一次同步布局**。几百条消息就是几百次全树排版，
  //   总代价 O(n²)，长会话（长代码块 + 工具卡）尤其明显。
  // 现在：先把整段历史装进离屏 DocumentFragment（不触发布局），结束时一次插入、一次贴底。
  //   DOM 结构/类名/事件委托/ToolCard 注册表一字不动，只有「什么时候插进活树」变了。
  //   反跑（性能判据要能在优化关掉时变红）用 setHistoryBatch(false) 走回旧逐条路径。
  var batchFrag = null;        // 非空 = 正在批量回放（离屏容器）
  var batchDirty = false;      // 批量期间是否有新增（结束时统一贴底一次）
  var batchStarted = false;
  var historyBatch = true;     // 优化总开关（生产恒为 true）

  function mountEl() { return batchFrag || root(); }

  // 每次「往消息区加了一条东西」之后调：批量中只记脏，不量布局、不贴底
  function afterAppend() {
    if (batchFrag) { batchDirty = true; return; }
    stickToBottom();
  }

  function beginBatch() {
    if (batchStarted || !historyBatch) return false;
    if (typeof document.createDocumentFragment !== "function") return false;
    batchFrag = document.createDocumentFragment();
    batchDirty = false;
    batchStarted = true;
    toolGroup = null;   // T-0816：整段回放从新批次开始
    if (window.ToolCard && window.ToolCard.beginBatch) window.ToolCard.beginBatch();
    return true;
  }

  // 整段重放一律贴底（旧路径每条都贴，最终状态就是底；这里是同一个终态、只做一次）
  function endBatch() {
    if (!batchStarted) return false;
    batchStarted = false;
    var frag = batchFrag;
    batchFrag = null;
    if (frag) {
      root().appendChild(frag);
      if (batchDirty) pinToBottom();
      batchDirty = false;
    }
    if (window.ToolCard && window.ToolCard.endBatch) window.ToolCard.endBatch();
    toolGroup = null;   // T-0816：回放结束，下一张实时工具卡另起一批
    return true;
  }

  // ---------- 基础工具 ----------
  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  // 复制文本：优先 navigator.clipboard，降级 textarea + execCommand
  function copyText(text, done) {
    var cb = function () { if (done) done(true); };
    var fail = function () { if (done) done(false); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(cb, function () { legacyCopy(text) ? cb() : fail(); });
    } else {
      legacyCopy(text) ? cb() : fail();
    }
  }

  function legacyCopy(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand("copy");
      ta.remove();
      return ok;
    } catch (e) { return false; }
  }

  // ---------- 轻量 Markdown（零依赖，参考 DeepSeek/DSH 消息面）----------
  // 设计：先整体 escape（防注入），再在转义后的文本上做行内/块级置换。
  // 行内：`code`、**粗体**、*斜体*、~~删除线~~、[文本](http(s)://...)、换行。
  function inlineMarkdown(s) {
    var raw = String(s == null ? "" : s);
    // T-0744：绝大多数行既没有 Markdown 记号也没有要转义的字符——原样返回，
    //   省掉 escapeHtml + 5 条正则的整段扫描（长代码块/长正文回放时占大头）。
    //   判定口径与下面各条替换严格一致：不含 & < > " ' 就不需要转义；
    //   不含 [ ` * ~ 就不可能有链接/行内码/粗斜体/删除线。
    if (!/[&<>"'\[`*~]/.test(raw)) return raw;
    var e = escapeHtml(raw);
    // 链接：仅允许 http/https/mailto，防 javascript: 注入。转义后的 &amp; 需还原到 URL。
    e = e.replace(/\[([^\]\n]+)\]\((https?:\/\/[^)\s]+|mailto:[^)\s]+)\)/g,
      function (_, label, url) {
        var safe = url.replace(/&amp;/g, "&").replace(/"/g, "%22");
        return '<a href="' + safe + '" target="_blank" rel="noopener noreferrer">' + label + "</a>";
      });
    e = e.replace(/`([^`\n]+)`/g, "<code>$1</code>");
    e = e.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    e = e.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    e = e.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");
    return e;
  }

  // 把一段“非代码块”纯文本按行渲染为块级 HTML（标题/列表/引用/表格/段落）。
  function renderTextBlock(text) {
    var lines = String(text == null ? "" : text).split("\n");
    var out = [];
    var para = [];               // 连续普通文本行合并为一段（段内 <br>，减少 DOM 碎片）
    function flushPara() {
      if (para.length) {
        out.push('<div class="md-p">' + para.join("<br>") + "</div>");
        para = [];
      }
    }
    var i = 0;
    function isTableSep(line) {
      return /^\s*\|?[\s:\-|]+\|[\s:\-|]*$/.test(line) && line.indexOf("-") >= 0;
    }
    function tableCells(line) {
      var t = line.trim();
      if (t.charAt(0) === "|") t = t.slice(1);
      if (t.charAt(t.length - 1) === "|") t = t.slice(0, -1);
      return t.split("|").map(function (c) { return c.trim(); });
    }
    while (i < lines.length) {
      var line = lines[i];

      // 表格：表头行 + 分隔行 + 数据行
      if (line.indexOf("|") >= 0 && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        flushPara();
        var head = tableCells(line);
        // T-0848：表格外包一层 .md-table-wrap —— 超宽表格在正文里横向滚动，
        // 不再把气泡/正文容器撑出可视区（单元格长内容由 CSS 断行兜底）。
        var html = '<div class="md-table-wrap"><table class="md-table"><thead><tr>';
        for (var h = 0; h < head.length; h++) html += "<th>" + inlineMarkdown(head[h]) + "</th>";
        html += "</tr></thead><tbody>";
        i += 2;
        while (i < lines.length && lines[i].indexOf("|") >= 0 && lines[i].trim() !== "") {
          var cells = tableCells(lines[i]);
          html += "<tr>";
          for (var c = 0; c < head.length; c++) html += "<td>" + inlineMarkdown(cells[c] || "") + "</td>";
          html += "</tr>";
          i++;
        }
        html += "</tbody></table></div>";
        out.push(html);
        continue;
      }

      // 标题：# / ## / ###（最多三级，避免大字号撑破气泡）
      var hm = /^\s*(#{1,3})\s+(.*)$/.exec(line);
      if (hm) {
        flushPara();
        var lv = hm[1].length;
        out.push("<h" + lv + ' class="md-h">' + inlineMarkdown(hm[2]) + "</h" + lv + ">");
        i++;
        continue;
      }

      // 引用：> 文本
      if (/^\s*>\s?/.test(line)) {
        flushPara();
        var q = [];
        while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
          q.push(inlineMarkdown(lines[i].replace(/^\s*>\s?/, "")));
          i++;
        }
        out.push('<blockquote class="md-quote">' + q.join("<br>") + "</blockquote>");
        continue;
      }

      // 无序列表：- / * / + 开头
      if (/^\s*[-*+]\s+/.test(line)) {
        flushPara();
        var ul = ['<ul class="md-list">'];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
          ul.push("<li>" + inlineMarkdown(lines[i].replace(/^\s*[-*+]\s+/, "")) + "</li>");
          i++;
        }
        ul.push("</ul>");
        out.push(ul.join(""));
        continue;
      }

      // 有序列表：1. 开头
      if (/^\s*\d+\.\s+/.test(line)) {
        flushPara();
        var ol = ['<ol class="md-list">'];
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          ol.push("<li>" + inlineMarkdown(lines[i].replace(/^\s*\d+\.\s+/, "")) + "</li>");
          i++;
        }
        ol.push("</ol>");
        out.push(ol.join(""));
        continue;
      }

      // 空行：段落分隔（折叠连续空行）
      if (line.trim() === "") {
        flushPara();
        if (out.length && out[out.length - 1] !== '<div class="md-gap"></div>') {
          out.push('<div class="md-gap"></div>');
        }
        i++;
        continue;
      }

      // 普通文本行：先攒着，遇到块级/空行/结束时一次性合成一段
      para.push(inlineMarkdown(line));
      i++;
    }
    flushPara();

    // 收尾：去掉开头/结尾多余的段落间隔（流式输出时更干净）
    while (out.length && out[0] === '<div class="md-gap"></div>') out.shift();
    while (out.length && out[out.length - 1] === '<div class="md-gap"></div>') out.pop();
    return out.join("");
  }

  // 轻量代码高亮（零依赖，输入已是 escapeHtml 后的安全串）：
  //   字符串 → 注释 → 关键字 → 数字/内置量，着色用 span。按语言挑选关键字表。
  var HL_KEYWORDS = {
    py: "def class return if elif else for while in import from as try except finally with lambda None True False and or not pass break continue yield async await",
    js: "function var let const return if else for while class new import from export async await try catch finally throw typeof null undefined true false this of in do switch case break continue",
    ts: "function var let const return if else for while class new import from export async await try catch finally throw type interface enum null undefined true false this of in",
    java: "public private protected class interface extends implements return if else for while new import package static final void int long double String boolean true false null try catch",
    go: "func package import return if else for range var const type struct interface map chan go defer nil true false",
    sh: "if then else elif fi for while do done case esac function return export local echo cd set",
    sql: "SELECT FROM WHERE INSERT INTO UPDATE DELETE CREATE TABLE DROP ALTER JOIN ON GROUP BY ORDER LIMIT AS AND OR NOT NULL"
  };
  // T-0744：关键词正则按语言缓存。旧实现在**每一行**里 new RegExp(...)，
  //   一段 200 行的代码块就是 200 次正则编译（几百条消息 × 多段代码块 → 切会话那几秒）。
  //   同一语言的关键词表是常量，编译结果可复用；String.replace 对 /g 正则会自动复位
  //   lastIndex（规范行为），复用同一个实例不会串状态。
  var HL_KEYWORD_RE = {};
  function hlKeywordRe(key, words) {
    var re = HL_KEYWORD_RE[key];
    if (!re) {
      re = new RegExp("\\b(" + words.join("|") + ")\\b", "g");
      HL_KEYWORD_RE[key] = re;
    }
    return re;
  }

  function highlightCode(escaped, lang) {
    var key = String(lang || "").toLowerCase();
    if (key === "python") key = "py";
    if (key === "javascript") key = "js";
    if (key === "typescript") key = "ts";
    if (key === "bash" || key === "shell" || key === "zsh") key = "sh";
    var memoKey = HL_KEYWORDS[key] ? key : "js";
    var kw = HL_KEYWORDS[memoKey];
    var words = kw.split(/\s+/).filter(Boolean);
    // 逐行处理，避免跨行注释吞掉整段
    var lines = escaped.split("\n");
    for (var li = 0; li < lines.length; li++) {
      var line = lines[li];
      // 已经含 span 的片段不再二次着色：用占位符保护字符串/注释
      var slots = [];
      function hold(html) { slots.push(html); return "\u0000k" + (slots.length - 1) + "k\u0000"; }
      // 字符串（单/双/反引号，转义后引号仍为 &quot; / 实际字符）
      line = line.replace(/(&quot;[^&]*?&quot;|'[^']*?'|`[^`]*?`)/g, function (m) {
        return hold('<span class="hl-str">' + m + "</span>");
      });
      // 注释：# 或 //（行尾）——仅当不在占位符内（占位符是 \0n\0，不含 # //）
      var ci = line.search(/(#|\/\/)/);
      if (ci >= 0 && line.slice(ci).indexOf("\u0000") < 0) {
        line = line.slice(0, ci) + hold('<span class="hl-com">' + line.slice(ci) + "</span>");
      }
      // 关键字（词边界）
      if (words.length) {
        var re = hlKeywordRe(memoKey, words);
        line = line.replace(re, '<span class="hl-kw">$1</span>');
      }
      // 数字
      line = line.replace(/\b(\d+(?:\.\d+)?)\b/g, '<span class="hl-num">$1</span>');
      // 还原占位符
      line = line.replace(/\u0000k(\d+)k\u0000/g, function (_, idx) { return slots[Number(idx)]; });
      lines[li] = line;
    }
    return lines.join("\n");
  }

  // 块级：先按 ``` 切出代码块，非代码块走 renderTextBlock。
  function renderMarkdown(text) {
    var parts = String(text == null ? "" : text).split("```");
    var html = "";
    for (var i = 0; i < parts.length; i++) {
      if (i % 2 === 1) {
        var block = parts[i];
        var lang = "";
        var nl = block.indexOf("\n");
        if (nl >= 0) {
          var first = block.slice(0, nl).trim();
          if (/^[A-Za-z0-9_+\-#]{1,16}$/.test(first)) {
            lang = first;
            block = block.slice(nl + 1);
          }
        }
        html +=
          '<div class="codeblock">' +
          '<div class="codeblock-head">' +
          '<span class="codeblock-lang">' + escapeHtml(lang || "代码") + "</span>" +
          '<button type="button" class="btn btn-ghost code-copy">复制</button>' +
          "</div>" +
          "<pre><code>" + highlightCode(escapeHtml(block.replace(/\n$/, "")), lang) + "</code></pre>" +
          "</div>";
      } else {
        html += renderTextBlock(parts[i]);
      }
    }
    return html;
  }

  // ---------- 行构造 ----------
  function mkRow(cls, avatarText) {
    var row = document.createElement("div");
    row.className = "mrow " + cls;
    var av = document.createElement("div");
    av.className = "avatar " + cls;
    av.textContent = avatarText;
    row.appendChild(av);
    mountEl().appendChild(row);
    afterAppend();
    return row;
  }

  // T-0552：回底箭头。粘性阈值仍是 80px（原有行为不动），只新增「离底超过 120px 显示、
  //   不跟随时打红点」的视觉提示；绝不改成永远强制回底。
  var TO_BOTTOM_SHOW_GAP = 120;

  function nearBottom(el) {
    var max = el.scrollHeight - el.clientHeight;
    return max <= 0 || el.scrollTop > max - 80;
  }

  function updateToBottomBtn() {
    var el = root();
    var btn = toBottomBtn();
    if (!el || !btn) return;
    var gap = el.scrollHeight - el.scrollTop - el.clientHeight;
    var far = gap > TO_BOTTOM_SHOW_GAP;
    if (far) {
      btn.hidden = false;
      btn.setAttribute("aria-hidden", "false");
    } else {
      btn.hidden = true;
      btn.setAttribute("aria-hidden", "true");
    }
    // 只有真正回到底部（几像素内）才清未读；100px 处按判据隐藏按钮，但保留红点状态，
    //   等内容再长到 >120px 时红点仍能提示。
    if (gap <= 8) unreadWhileUp = false;
    var dot = btn.querySelector(".to-bottom-dot");
    if (dot) dot.hidden = !unreadWhileUp;
  }

  // 用户上翻、内容继续增长 → 只打红点，不抢用户当前阅读位置
  function markUnreadWhileUp() {
    unreadWhileUp = true;
    var btn = toBottomBtn();
    if (btn) btn.hidden = false;
    updateToBottomBtn();
  }

  function resetScrollHint() {
    unreadWhileUp = false;
    var btn = toBottomBtn();
    if (!btn) return;
    btn.hidden = true;
    btn.setAttribute("aria-hidden", "true");
    var dot = btn.querySelector(".to-bottom-dot");
    if (dot) dot.hidden = true;
  }

  function bindScrollHint() {
    var el = root();
    var btn = toBottomBtn();
    if (el && !el.dataset.toBottomBound) {
      el.dataset.toBottomBound = "1";
      el.addEventListener("scroll", updateToBottomBtn, { passive: true });
    }
    if (btn && !btn.dataset.toBottomBound) {
      btn.dataset.toBottomBound = "1";
      btn.addEventListener("click", function () {
        var cur = root();
        if (!cur) return;
        if (cur.scrollTo) cur.scrollTo({ top: cur.scrollHeight, behavior: "smooth" });
        else cur.scrollTop = cur.scrollHeight;
        unreadWhileUp = false;
        updateToBottomBtn();
      });
    }
    updateToBottomBtn();
  }

  function stickToBottom() {
    var el = root();
    if (!el) return;
    if (nearBottom(el)) el.scrollTop = el.scrollHeight;
    else markUnreadWhileUp();
    updateToBottomBtn();
  }

  // T-0744：整段重放的收口贴底——旧路径每条消息都贴一次（终态就是底），
  //   这里只贴一次；不走 nearBottom 判定（刚清屏重放时 scrollTop 还在旧位置，
  //   按「是否离底」判会把「回底」箭头和红点错误地点亮）。
  function pinToBottom() {
    var el = root();
    if (!el) return;
    el.scrollTop = el.scrollHeight;
    unreadWhileUp = false;
    updateToBottomBtn();
  }

  // 1. 用户消息（右侧）
  function addUser(text) {
    // T-1796：新用户轮开始 = detailed 模式下上一轮「平铺」工具卡转为历史按组展示
    if (flatTurnRows.length) convertFlatToGroup();
    var row = mkRow("user", "你");
    var bubble = document.createElement("div");
    bubble.className = "mbubble";
    bubble.innerHTML = inlineMarkdown(text);
    row.appendChild(bubble);
    afterAppend();
    return row;
  }

  // 1b. T-0625：插话（steer）气泡 —— 与普通 user 气泡同源，但带徽标与「未生效可重发」。
  //
  //   为什么必须是气泡而不是一行灰字：用户原话「丢信息了」。此前 steerIntoRunning 只
  //   addSystem 一行「已插入…将在下一步之前生效」，之后既没有正文落地、也没有结局，
  //   视觉上等同消息消失。现在插入即出气泡（正文看得见），徽标承载三种结局：
  //     · 已插话 · 等待下一步  —— 受理，等下一步生效
  //     · 已生效               —— 模型确实在下一步拿到了它
  //     · 未生效，请重发（红）  —— 轮末仍未消费；正文还在，可一键重发
  //   id 是幂等键：同一条插话在会话里只有一份（前端按 id 认回同一条气泡）。
  var STEER_BADGE = {
    pending: "已插话 · 等待下一步",
    applied: "已生效",
    failed: "未生效，请重发"
  };

  function findMsgRow(msgId) {
    if (!msgId) return null;
    // T-0744：批量回放期间新气泡在离屏容器里 —— 幂等查重要查同一个容器，
    //   否则同 id 的插话会在回放时画出两条（旧路径查的是活树，语义等价）。
    var el = mountEl();
    if (!el) return null;
    var kids = (el.children || []);
    for (var i = 0; i < kids.length; i++) {
      var r = kids[i];
      if (!r || !r.dataset || r.dataset.msgId !== msgId) continue;
      return r;
    }
    return null;
  }

  function findSteerRow(msgId) {
    var row = findMsgRow(msgId);
    if (row && String(row.className || "").indexOf("steer") >= 0) return row;
    return null;
  }

  // 从父节点摘掉子节点（桩的 Element.remove() 是 no-op，真实浏览器也走同一路径）
  function dropChild(parent, child) {
    if (!parent || !child) return;
    var kids = (parent.children || []);
    for (var i = 0; i < kids.length; i++) {
      if (kids[i] === child) { parent.removeChild(child); return; }
    }
  }

  // T-0811：插话成功后归一成普通 user 气泡 ——正文、位置、滚动/回放全部按普通消息走，
  //   不再挂「已插话/已生效」徽标，也不占等待区。失败态才保留徽标与「重发这条插话」。
  function applySteerAsUser(row) {
    if (!row) return null;
    var bubble = row.querySelector ? row.querySelector(".mbubble") : null;
    if (bubble) {
      dropChild(bubble, bubble.querySelector(".steer-badge"));
      dropChild(bubble, bubble.querySelector(".steer-retry"));
      bubble.style.cssText = "";
    }
    row.className = "mrow user";
    row.dataset && delete row.dataset.steerState;
    return row;
  }

  // 行类名换档：去掉旧结局类、加上新的（只改 className 字符串，不依赖 classList）
  function setSteerClass(row, st) {
    var cls = String(row.className || "mrow user steer");
    cls = cls.replace(/\s*steer-(pending|applied|failed)/g, "");
    row.className = cls + " steer-" + st;
  }

  function setSteerState(row, state, retryText) {
    if (!row) return null;
    var st = state === "applied" ? "applied" : (state === "failed" ? "failed" : "pending");
    setSteerClass(row, st);
    var badge = row.querySelector(".steer-badge");
    if (badge) {
      badge.className = "steer-badge " + st;
      badge.textContent = STEER_BADGE[st] || STEER_BADGE.pending;
      badge.style.cssText = STEER_BADGE_BASE + (STEER_BADGE_COLOR[st] || STEER_BADGE_COLOR.pending);
    }
    var btn = row.querySelector(".steer-retry");
    if (btn) {
      btn.hidden = st !== "failed";
      if (st === "failed" && retryText != null) btn.dataset.text = String(retryText);
    }
    return row;
  }

  // 插话气泡：text 正文（必须当场可见），state 见上，msgId 为幂等键。
  //   同一 id 已有气泡 → 就地改状态（不新增第二行）。
  //
  //   样式为什么内联：本卡允许改的文件不含 webui/style.css，视觉区分必须在
  //   messages.js 里自足（虚线边框 + 徽标胶囊），不依赖外部样式表改动。
  var STEER_BOX_STYLE = "border:1px dashed rgba(255,255,255,0.65);";
  var STEER_BADGE_BASE = "display:inline-block;margin-top:6px;padding:1px 8px;" +
    "border-radius:999px;font-size:11px;line-height:18px;";
  var STEER_BADGE_COLOR = {
    pending: "background:rgba(255,255,255,0.22);color:#fff;",
    applied: "background:rgba(255,255,255,0.32);color:#fff;",
    failed: "background:#b3261e;color:#fff;font-weight:600;"
  };
  var STEER_RETRY_STYLE = "display:inline-block;margin-top:6px;margin-left:6px;" +
    "padding:1px 8px;border-radius:999px;font-size:11px;line-height:18px;" +
    "border:1px solid rgba(255,255,255,0.7);background:transparent;color:#fff;cursor:pointer;";

  function addSteer(text, state, msgId) {
    var id = msgId ? String(msgId) : "";
    var existing = findSteerRow(id);
    if (existing) return setSteerState(existing, state, text);
    var row = mkRow("user steer", "你");
    if (id && row.dataset) row.dataset.msgId = id;
    var bubble = document.createElement("div");
    bubble.className = "mbubble";
    bubble.style.cssText = STEER_BOX_STYLE;
    var body = document.createElement("div");
    body.className = "steer-body";
    body.style.whiteSpace = "pre-wrap";
    body.innerHTML = inlineMarkdown(text);
    bubble.appendChild(body);
    var badge = document.createElement("span");
    badge.className = "steer-badge";
    badge.style.cssText = STEER_BADGE_BASE + STEER_BADGE_COLOR.pending;
    bubble.appendChild(badge);
    var retry = document.createElement("button");
    retry.type = "button";
    retry.className = "msg-act steer-retry";
    retry.style.cssText = STEER_RETRY_STYLE;
    retry.textContent = "重发这条插话";
    retry.hidden = true;
    if (row.dataset) retry.dataset.text = String(text == null ? "" : text);
    retry.addEventListener("click", function () {
      var t = (retry.dataset && retry.dataset.text) || "";
      if (typeof window.__retrySteer === "function") { window.__retrySteer(t); return; }
      // 兜底：没有 app.js 钩子时回填输入框（用户可手动再发）
      var input = document.getElementById("input");
      if (input) { input.value = t; input.focus(); }
    });
    bubble.appendChild(retry);
    row.appendChild(bubble);
    afterAppend();
    var 归一 = setSteerState(row, state, text);
    // T-0811：成功态不留在「插话气泡」形态，直接按普通 user 消息显示。
    if (state === "applied") return applySteerAsUser(归一);
    return 归一;
  }

  // 插话成功后调用：T-0811 起不再改徽标，而是把这条气泡归一成普通 user 消息。
  function markSteerApplied(msgId) {
    var row = findSteerRow(msgId);
    if (!row) return null;
    return applySteerAsUser(row);
  }

  // 回放/新建一条「已成功」的插话：优先复用同 id 的活气泡，否则新建后立刻归一。
  function addSteerAsUser(text, msgId) {
    var id = msgId ? String(msgId) : "";
    var existing = findMsgRow(id);
    if (existing) return applySteerAsUser(existing);
    var row = addSteer(text, "pending", id);
    return applySteerAsUser(row);
  }

  // 徽标变红「未生效，请重发」：轮末仍未消费的插话走这里（服务端已落库，状态=未生效）。
  function markSteerFailed(msgId, text) {
    var row = findSteerRow(msgId);
    if (!row) return null;
    return setSteerState(row, "failed", text);
  }

  // 2. 助手消息（左侧，初始空 + 流式光标）
  function beginAssistant() {
    // T-1796：助手正文插入 = 批次边界；detailed 平铺卡前进组，新批次后续平铺
    if (flatTurnRows.length) convertFlatToGroup();
    var row = mkRow("assistant", "L");
    var bubble = document.createElement("div");
    bubble.className = "mbubble";
    var span = document.createElement("span");
    span.className = "mtext";
    var cursor = document.createElement("span");
    cursor.className = "cursor";
    bubble.appendChild(span);
    bubble.appendChild(cursor);
    row.appendChild(bubble);
    return row;
  }

  // 用完整文本重绘助手气泡（流式期间每帧调用）
  function setAssistant(row, fullText) {
    if (!row) return;
    var span = row.querySelector(".mtext");
    if (span) span.innerHTML = renderMarkdown(fullText);
    afterAppend();
  }

  function endAssistant(row) {
    if (!row) return;
    row.classList.remove("streaming");
    var cursor = row.querySelector(".cursor");
    if (cursor) cursor.remove();
    // 空回复不残留空泡
    var span = row.querySelector(".mtext");
    if (span && !span.textContent && !row.querySelector(".codeblock")) { row.remove(); return; }
    // 操作条：复制全文 + 重新生成（回放的静态消息不显示重生成）
    if (span && !row.querySelector(".msg-actions")) {
      var actions = document.createElement("div");
      actions.className = "msg-actions";
      actions.innerHTML =
        '<button type="button" class="msg-act msg-copy" title="复制整条回复">复制</button>' +
        (row.classList.contains("static") ? "" :
         '<button type="button" class="msg-act msg-regen" title="重新生成这条回复">↻ 重新生成</button>');
      var bubble = row.querySelector(".mbubble");
      if (bubble) bubble.appendChild(actions);
    }
  }

  // 2a. T-0635：中断/受限轮的终态标注 —— 气泡尾部**一行弱化文字**。
  //
  //   为什么不是新气泡：用户主动停止不是错误，做成 error 气泡会误导（红色、像故障），
  //   且会多出一条与消息层记录数不对齐的 DOM 条目（T-0624 的条数基线会破）。
  //   为什么原因只读记录字段：停工事实由服务端落库（结果.种类 映射成 状态），
  //   前端不许按「有没有收到 DONE」猜。
  //   老会话没有 状态 字段 → 不打标注（按 completed 渲染，行为与以前完全一致）。
  var ASSIST_TAIL_LABEL = {
    interrupted: "已被用户停止",
    "max-steps": "达到步数上限",
    "max-tokens": "达到 token 上限"
  };

  function assistantTailLabel(rec) {
    if (!rec || typeof rec !== "object") return "";
    var st = String(rec["状态"] != null ? rec["状态"] : (rec.status != null ? rec.status : ""));
    if (st === "interrupted") return ASSIST_TAIL_LABEL.interrupted;
    if (st === "failed") return "";  // 失败另有错误帧/系统行，不在气泡里再贴一行
    var reason = String(rec["结束原因"] != null ? rec["结束原因"] : (rec.stopReason || ""));
    if (reason && ASSIST_TAIL_LABEL[reason]) return ASSIST_TAIL_LABEL[reason];
    return "";
  }

  function setAssistantTail(row, rec) {
    if (!row) return;
    var label = assistantTailLabel(rec);
    if (!label) return;
    var bubble = row.querySelector(".mbubble");
    if (!bubble) return;
    var tail = bubble.querySelector(".msg-tail");
    if (!tail) {
      tail = document.createElement("div");
      tail.className = "msg-tail";
      // 弱化样式内联：style.css 不在本卡允许路径，不新增全局 CSS 依赖
      tail.style.cssText = "margin-top:6px;font-size:12px;line-height:1.4;opacity:.55;";
      bubble.appendChild(tail);
    }
    tail.textContent = "· " + label;
    if (row.dataset) row.dataset.turnState = String(rec["状态"] || "");
  }

  // 2b. 思考过程行（模型推理流）。
  //   为什么需要它：模型在真正动手前常长时间只产推理（实测单步推理 ≈1.9 万字/10 分钟，
  //   正文才 1 千字）。只转发正文的话，浏览器整段时间收不到任何字节，
  //   用户看到的就是「卡住」。这里把推理实时铺开，并用 <details> 折叠细节，
  //   只留一行「思考中…（n 字）」的标题，既不刷屏也让人知道它在动。
  //
  // T-0824：**不再逐 delta 重写全文**。旧实现每块把全文重新赋给 thinkBody
  //   （textContent 累加）+ 立即 `afterAppend()`（读 scrollHeight 强制布局）。17 万字 / 1000 块实测
  //   主线程冻结 49 秒，SSE reader 被拖死，越思考越慢。现在：
  //   - delta 只进 thinkPending，50ms 合并 flush 一次；
  //   - flush 用 Text.appendData 增量追加（降级为 appendChild 文本节点），不重写全文；
  //   - summary 与贴底/布局也只在 flush 时做（≈20 次/秒）；
  //   - 超过 20000 字自动折叠一次（用户手动展开后不再强制关）。
  var thinkRow = null;      // 当前思考行的容器
  var thinkBody = null;     // 正文 <div>
  var thinkSummary = null;  // 标题 <summary>
  var thinkDetails = null;  // <details>（自动折叠/展开状态）
  var thinkChars = 0;
  var thinkPending = "";    // 尚未写进 DOM 的增量
  var thinkTimer = null;    // 50ms 合并定时器
  var thinkTextNode = null; // 优先复用同一个文本节点，appendData 增量追加
  var thinkAutoCollapsed = false;
  var THINK_FLUSH_MS = 50;
  var THINK_AUTO_COLLAPSE_CHARS = 20000;
  // T-1796：推理首行预览（compact 隐藏；standard/detailed/verbose 显示在思考行上）
  var thinkPreviewEl = null;
  var thinkPreviewBuf = "";

  function thinkSummaryText() {
    var open = thinkDetails ? thinkDetails.open : true;
    return "思考中…（" + thinkChars + " 字，" + (open ? "点击折叠" : "点击展开") + "）";
  }

  function beginThinking() {
    var row = mkRow("thinking", "…");
    var wrap = document.createElement("div");
    wrap.className = "think-wrap";
    var det = document.createElement("details");
    det.className = "think-box";
    det.open = true;
    var sum = document.createElement("summary");
    sum.className = "think-summary";
    sum.textContent = "思考中…";
    var body = document.createElement("div");
    body.className = "think-body";
    det.appendChild(sum);
    det.appendChild(body);
    det.addEventListener("toggle", function () {
      if (thinkRow && thinkSummary) thinkSummary.textContent = thinkSummaryText();
    });
    wrap.appendChild(det);
    row.appendChild(wrap);
    thinkRow = row;
    thinkBody = body;
    thinkSummary = sum;
    thinkDetails = det;
    thinkPreviewEl = mkNode("div", "think-preview", "");
    thinkPreviewEl.hidden = true;
    row.appendChild(thinkPreviewEl);
    renderedThink.push({ row: row, preview: thinkPreviewEl });
    thinkPreviewBuf = "";
    thinkChars = 0;
    thinkPending = "";
    thinkTextNode = null;
    thinkAutoCollapsed = false;
    if (thinkTimer) { clearTimeout(thinkTimer); thinkTimer = null; }
    afterAppend();
    return row;
  }

  // 把 pending 增量写进 DOM（一次 flush 只做一次布局/贴底）
  function flushThinking() {
    if (thinkTimer) { clearTimeout(thinkTimer); thinkTimer = null; }
    if (!thinkBody || !thinkPending) return;
    var text = thinkPending;
    thinkPending = "";
    if (thinkTextNode && typeof thinkTextNode.appendData === "function") {
      thinkTextNode.appendData(text);
    } else {
      thinkTextNode = document.createTextNode(text);
      thinkBody.appendChild(thinkTextNode);
    }
    if (thinkSummary) thinkSummary.textContent = thinkSummaryText();
    updateThinkPreview();
    afterAppend();
  }

  function computeThinkPreview() {
    var lines = String(thinkPreviewBuf || "").split("\n");
    for (var i = 0; i < lines.length; i++) {
      var s = lines[i].replace(/\s+/g, " ").trim();
      if (s) return s.length > 60 ? s.slice(0, 60) + "…" : s;
    }
    return "";
  }

  function updateThinkPreview() {
    if (!thinkPreviewEl) return;
    var text = computeThinkPreview();
    thinkPreviewEl.textContent = text;
    thinkPreviewEl.hidden = (currentTranscriptView() === "compact") || !text;
  }

  function scheduleThinkingFlush() {
    if (thinkTimer) return;
    thinkTimer = setTimeout(flushThinking, THINK_FLUSH_MS);
  }

  // 追加一段推理文本（流式逐块调用）：只累计，50ms 后合并写 DOM
  function appendThinking(text) {
    if (!text) return;
    if (!thinkRow) beginThinking();
    var chunk = String(text);
    thinkChars += chunk.length;
    thinkPending += chunk;
    if (thinkPreviewBuf.length < 400) thinkPreviewBuf += chunk;
    // 长思考先收起正文（只收一次）：17 万字默认展开会把每次 flush 都变成全量排版。
    //   用户手动展开后 thinkDetails.open 由用户控制，不再自动关。
    if (!thinkAutoCollapsed && thinkChars >= THINK_AUTO_COLLAPSE_CHARS) {
      thinkAutoCollapsed = true;
      if (thinkDetails) thinkDetails.open = false;
    }
    scheduleThinkingFlush();
  }

  // 思考收口：改成「已思考（n 字）」并自动折叠，把版面还给正文
  function endThinking() {
    if (!thinkRow) return;
    flushThinking();   // 尾巴必须先落 DOM，否则字数/全文对不上
    if (thinkSummary) thinkSummary.textContent = "已思考（" + thinkChars + " 字，点击展开）";
    if (thinkDetails) thinkDetails.open = false;
    updateThinkPreview();
    thinkRow.classList.remove("streaming");
    thinkRow = null;
    thinkBody = null;
    thinkSummary = null;
    thinkDetails = null;
    thinkPreviewEl = null;
    thinkPreviewBuf = "";
    thinkChars = 0;
    thinkPending = "";
    thinkTextNode = null;
    thinkAutoCollapsed = false;
  }

  // 3. 工具调用卡片行（依赖 window.ToolCard）
  //
  // T-0816：连续工具调用默认收成**一批一行**（对标 deepseek-harness 的
  //   「执行了命令并已调用工具」）。单卡仍是原来的 ToolCard，展开批次后
  //   逐张可见、各自还能再展开参数/结果。
  //   批次边界看「上一行是不是本批次容器」：任何非工具行插进来，下一张卡
  //   自动开新批。不能用 Element.closest()（DOM 桩明确返回 null），所以归属
  //   直接挂在卡片元素上（__lhGroup / __lhGroupItem）。
  var toolGroup = null;

  // =====================================================================
  // T-1796：工作步骤展示（transcriptView）四模式消费
  //   · 模式唯一来源：document.documentElement 的 data-transcript-view
  //     （settings.js applyEffective 写入；缺省/非法回落 standard）。
  //   · compact ：连续工具调用仍收进可展开组；不显示实时参数详情（卡头参数摘要）
  //               与推理首行预览；出错自动展开保留。
  //   · standard：分组折叠；卡头显示工具名+参数摘要；推理显示首行预览；出错自动展开保留。
  //   · detailed：最新/运行中轮次卡片平铺（每张一行、卡体默认折叠），历史轮次按组展示；
  //               实时详情与推理预览开启。
  //   · verbose ：不分组不折叠（组头隐藏、全部展开）；卡体默认展开，可手动点收起。
  //   · 实时与回放同一口径；applyTranscriptView 供模式切换后即时重应用到已渲染消息。
  // =====================================================================
  var TRANSCRIPT_VIEWS = ["compact", "standard", "detailed", "verbose"];
  function normalizeTranscriptView(v) {
    var s = String(v == null ? "" : v);
    return TRANSCRIPT_VIEWS.indexOf(s) >= 0 ? s : "standard";
  }
  function currentTranscriptView() {
    try {
      if (typeof document !== "undefined" && document.documentElement &&
          typeof document.documentElement.getAttribute === "function") {
        return normalizeTranscriptView(document.documentElement.getAttribute("data-transcript-view"));
      }
    } catch (e) { /* 无 DOM → standard */ }
    return "standard";
  }
  var renderedGroups = [];   // 已渲染 tool-group（模式切换重应用用）
  var flatTurnRows = [];     // detailed 实时轮次平铺条目 {row, wrap, card, item}
  var replayingHistory = false;
  var renderedThink = [];    // 已渲染思考行 {row, preview}

  function applyCardModeToEl(card, mode) {
    if (!card) return;
    var body = card.querySelector ? card.querySelector(".tool-body") : null;
    var sum = card.querySelector ? card.querySelector(".tool-summary") : null;
    var isErr = !!(card.classList && card.classList.contains("state-error"));
    if (sum) sum.hidden = (mode === "compact");
    if (body) {
      var open = (mode === "verbose") || isErr;
      body.hidden = !open;
      if (card.classList) card.classList.toggle("open", open);
    }
  }

  function applyGroupMode(group, mode) {
    if (!group) return;
    if (mode === "verbose") {
      group.head.hidden = true;
      group.box.classList.add("tv-ungrouped");
      setToolGroupOpen(group, true);
    } else {
      group.head.hidden = false;
      group.box.classList.remove("tv-ungrouped");
      var errors = 0;
      for (var i = 0; i < group.items.length; i++) {
        if (group.items[i].state === "error") errors++;
      }
      setToolGroupOpen(group, errors > 0);
    }
    for (var j = 0; j < group.items.length; j++) applyCardModeToEl(group.items[j].card, mode);
  }

  // detailed 实时平铺 → 历史/离开 detailed 时合并回组（保留原卡片 DOM 与状态）
  function convertFlatToGroup() {
    if (!flatTurnRows.length) return null;
    var entries = flatTurnRows.slice();
    var anchor = entries[0].row;
    var parent = anchor.parentNode;
    var next = anchor.nextSibling;
    flatTurnRows = [];
    var group = makeToolGroup();
    for (var i = 0; i < entries.length; i++) {
      var e = entries[i];
      dropChild(e.wrap.parentNode, e.wrap);
      group.list.appendChild(e.wrap);
      group.items.push(e.item);
      e.card.__lhGroup = group;
      e.card.__lhOpenGroup = function () { setToolGroupOpen(group, true); };
      var isErr = !!(e.card.classList && e.card.classList.contains("state-error"));
      var isDone = !!(e.card.classList && e.card.classList.contains("state-done"));
      if (isErr) e.item.state = "error";
      else if (isDone) e.item.state = "done";
      var dEl = e.card.querySelector ? e.card.querySelector(".tool-duration") : null;
      if (dEl) e.item.duration = String(dEl.textContent || "");
      dropChild(e.row.parentNode, e.row);
    }
    // 真实 DOM 语义下把组行放到原平铺位置（桩无 nextSibling/insertBefore 定位能力 → 追加即可）
    if (parent && next !== undefined && typeof parent.insertBefore === "function") {
      parent.insertBefore(group.row, next || null);
    }
    updateToolGroup(group);
    return group;
  }

  // 模式切换：落到根元素属性 + 即时重应用到已渲染的组 / 平铺卡 / 推理预览
  function applyTranscriptView(mode) {
    var m = normalizeTranscriptView(mode);
    try {
      if (typeof document !== "undefined" && document.documentElement &&
          typeof document.documentElement.setAttribute === "function") {
        document.documentElement.setAttribute("data-transcript-view", m);
      }
    } catch (e) { /* 无 DOM 环境 */ }
    if (m !== "detailed" && flatTurnRows.length) convertFlatToGroup();
    for (var i = 0; i < renderedGroups.length; i++) applyGroupMode(renderedGroups[i], m);
    for (var k = 0; k < flatTurnRows.length; k++) applyCardModeToEl(flatTurnRows[k].card, m);
    for (var t = 0; t < renderedThink.length; t++) {
      var r = renderedThink[t];
      if (r && r.preview) r.preview.hidden = (m === "compact") || !String(r.preview.textContent || "");
    }
    return m;
  }

  function lastMountedChild() {
    var el = mountEl();
    return el && el.children ? el.children[el.children.length - 1] : null;
  }

  function mkNode(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function setToolGroupOpen(group, open) {
    group.body.hidden = !open;
    group.box.classList.toggle("open", open);
    group.head.setAttribute("aria-expanded", open ? "true" : "false");
    group.chev.textContent = open ? "⌄" : "›";
  }

  function makeToolGroup() {
    var row = mkNode("div", "mrow tool tool-group-row");
    row.appendChild(mkNode("div", "avatar tool", "❯_"));

    var box = mkNode("div", "tool-group");
    var head = document.createElement("button");
    head.type = "button";
    head.className = "tool-group-head";
    head.title = "展开/收起这批工具调用";
    head.setAttribute("aria-expanded", "false");

    var chev = mkNode("span", "tool-group-chevron", "›");
    var icon = mkNode("span", "tool-group-icon", "⌘");
    var title = mkNode("span", "tool-group-title", "执行了命令并已调用工具");
    var meta = mkNode("span", "tool-group-meta", "0 条");
    var status = mkNode("span", "tool-group-status");
    var spinner = mkNode("span", "spinner");
    var glyph = mkNode("span", "state-icon ok", "✓");
    glyph.hidden = true;
    status.appendChild(spinner);
    status.appendChild(glyph);
    var duration = mkNode("span", "tool-group-duration");

    head.appendChild(chev);
    head.appendChild(icon);
    head.appendChild(title);
    head.appendChild(meta);
    head.appendChild(status);
    head.appendChild(duration);
    box.appendChild(head);

    var body = mkNode("div", "tool-group-body");
    body.hidden = true;                       // 默认只露一行
    var list = mkNode("div", "tool-group-list");
    body.appendChild(list);
    box.appendChild(body);
    row.appendChild(box);

    var group = {
      row: row, box: box, head: head, chev: chev, title: title,
      meta: meta, status: status, spinner: spinner, glyph: glyph,
      duration: duration, body: body, list: list, items: []
    };
    head.addEventListener("click", function () {
      setToolGroupOpen(group, group.body.hidden);
    });
    mountEl().appendChild(row);
    renderedGroups.push(group);
    var initMode = currentTranscriptView();
    if (initMode === "verbose") {
      // T-1796 verbose：不分组不折叠——组头隐藏、批次默认展开
      head.hidden = true;
      box.classList.add("tv-ungrouped");
      setToolGroupOpen(group, true);
    }
    afterAppend();
    return group;
  }

  function updateToolGroup(group) {
    var n = group.items.length;
    var running = 0;
    var errors = 0;
    var total = 0;
    var parsed = 0;
    for (var i = 0; i < group.items.length; i++) {
      var item = group.items[i];
      if (item.state === "running") running += 1;
      if (item.state === "error") errors += 1;
      var m = /^([\d.]+)s$/.exec(item.duration || "");
      if (m) { total += parseFloat(m[1]); parsed += 1; }
    }
    group.meta.textContent = n + " 条";
    group.spinner.hidden = running === 0;
    group.glyph.hidden = running > 0;
    group.glyph.textContent = errors ? "✗" : "✓";
    group.glyph.className = "state-icon " + (errors ? "err" : "ok");
    group.box.classList.toggle("has-error", errors > 0);
    group.duration.textContent = parsed
      ? (total >= 10 ? total.toFixed(0) : total.toFixed(1)) + "s"
      : "";
    // 失败必须看得见：即使批次是收起的，也自动摊开（单卡自己还会再展开一次）
    if (errors > 0 && group.body.hidden) setToolGroupOpen(group, true);
    // T-1796 verbose：不折叠——任何更新后都保持展开
    if (group.box.classList.contains("tv-ungrouped") && group.body.hidden) setToolGroupOpen(group, true);
  }

  function ensureToolGroup() {
    if (toolGroup && toolGroup.row === lastMountedChild()) return toolGroup;
    toolGroup = makeToolGroup();
    return toolGroup;
  }

  // T-1796 detailed：最新/运行中轮次工具卡片平铺（每张卡独立一行、卡体默认折叠）
  function addFlatToolCard(数据) {
    var row = mkNode("div", "mrow tool tool-flat-row");
    row.appendChild(mkNode("div", "avatar tool", "❯_"));
    var wrap = mkNode("div", "tool-wrap tool-flat");
    var card = window.ToolCard ? window.ToolCard.create(数据 || {}) : document.createElement("div");
    wrap.appendChild(card);
    row.appendChild(wrap);
    mountEl().appendChild(row);
    var item = { card: card, state: "running", duration: "" };
    card.__lhGroupItem = item;
    card.__lhOpenGroup = function () {};
    flatTurnRows.push({ row: row, wrap: wrap, card: card, item: item });
    applyCardModeToEl(card, "detailed");
    afterAppend();
    return card;
  }

  function addToolCard(数据) {
    var mode = currentTranscriptView();
    if (mode === "detailed" && !replayingHistory) {
      return addFlatToolCard(数据 || {});
    }
    var group = ensureToolGroup();
    var wrap = mkNode("div", "tool-wrap");
    var card = window.ToolCard ? window.ToolCard.create(数据 || {}) : document.createElement("div");
    wrap.appendChild(card);
    group.list.appendChild(wrap);

    var item = { card: card, state: "running", duration: "" };
    group.items.push(item);
    card.__lhGroup = group;
    card.__lhGroupItem = item;
    card.__lhOpenGroup = function () { setToolGroupOpen(group, true); };
    updateToolGroup(group);
    applyCardModeToEl(card, mode);

    afterAppend();
    return card;
  }

  // 4. 工具结果 → 合并进卡片；找不到对应卡片（无调用id等）时降级为系统行
  function applyToolResult(数据) {
    var callId = 数据 && 数据.调用id;
    var card = null;
    if (window.ToolCard) {
      card = callId ? window.ToolCard.findByCallId(callId) : null;
      if (!card) {
        // 结果先于调用到达（理论上不该发生）：补一张卡片再合并
        card = addToolCard(数据);
      }
      window.ToolCard.attachResult(card, 数据);
      // 并行调用时结果可能在新批次开始后才回来：按卡片上的归属回填**原批次**
      var item = card.__lhGroupItem;
      if (item) {
        var isError = !!(数据 && (数据.是否错误 || 数据.错误));
        item.state = isError ? "error" : "done";
        var dEl = card.querySelector(".tool-duration");
        item.duration = dEl ? String(dEl.textContent || "") : "";
        if (card.__lhGroup) updateToolGroup(card.__lhGroup);
      }
    }
    return card;
  }

  // 5. 系统消息（居中灰字；isError → 红色）
  function addSystem(text, isError) {
    var div = document.createElement("div");
    div.className = "sys" + (isError ? " error" : "");
    div.textContent = text;
    mountEl().appendChild(div);
    afterAppend();
    return div;
  }

  // 5a. T-1799：失败行 = 本地化「原因 + 下一步」；可展示诊断收进默认折叠的「详情」；
  //   敏感码（凭据/额度/HTTP 401/403/402）绝不渲染原始诊断。实时与历史回放共用。
  var FAILURE_DETAIL_SEQ = 0;
  function addFailure(code, diagnostic) {
    var res = __lhFailureCopy.failureCopy(code, diagnostic);
    var div = document.createElement("div");
    div.className = "sys error failure-row";
    if (div.dataset) div.dataset.failureCode = String(res.code);
    div.setAttribute("data-failure-code", String(res.code));
    var main = document.createElement("span");
    main.className = "failure-copy";
    main.textContent = res.message;
    div.appendChild(main);
    if (res.diagnostic) {
      FAILURE_DETAIL_SEQ += 1;
      var bodyId = "failure-detail-" + FAILURE_DETAIL_SEQ;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "failure-detail-toggle";
      btn.setAttribute("aria-expanded", "false");
      btn.setAttribute("aria-controls", bodyId);
      btn.textContent = "详情";
      var body = document.createElement("div");
      body.className = "failure-detail";
      body.id = bodyId;
      body.hidden = true;
      var detailText = document.createElement("span");
      detailText.className = "failure-detail-text";
      detailText.textContent = res.diagnostic;
      body.appendChild(detailText);
      btn.addEventListener("click", function () {
        var open = btn.getAttribute("aria-expanded") === "true";
        var nextOpen = !open;
        btn.setAttribute("aria-expanded", nextOpen ? "true" : "false");
        body.hidden = !nextOpen;
        btn.textContent = nextOpen ? "收起" : "详情";
      });
      div.appendChild(btn);
      div.appendChild(body);
    }
    mountEl().appendChild(div);
    afterAppend();
    return div;
  }

  // ---------- 会话历史回放（E2 记录：{角色, 内容, ...}） ----------
  function parseJsonSafe(v) {
    if (v && typeof v === "object") return v;
    try { return JSON.parse(String(v || "")); } catch (e) { return {}; }
  }
  function renderHistory(list) {
    clear();
    if (!Array.isArray(list)) return;
    // T-1796：回放的都是历史轮次（detailed 模式下按组展示，不平铺）
    replayingHistory = true;
    // T-0744：整段回放先装进离屏 DocumentFragment，最后一次性插入 + 一次贴底。
    //   逐条 appendChild + stickToBottom 的老路径（关闭本开关时原样保留）在长会话里
    //   是「每条消息一次全树同步布局」，正是切会话卡顿的主因。
    beginBatch();
    for (var i = 0; i < list.length; i++) {
      var m = list[i];
      if (!m || typeof m !== "object") continue;
      var role = m.角色 || m.role || "";
      var content = m.内容 != null ? m.内容 : (m.content != null ? m.content : "");
      if (role === "user") {
        // T-0631：插话已落消息层（状态=steered）→ 回放成插话气泡，别退化成普通 user 行；
        //   同 id 的 pending 气泡在刷新后不会再多出一条（T-0625 的两阶段口径）。
        var st = String((m.状态 != null ? m.状态 : m.status) || "");
        if (st === "steered" && window.Messages && window.Messages.addSteerAsUser) {
          // T-0811：已成功的插话按普通 user 消息回放（不挂徽标、不占等待区）。
          window.Messages.addSteerAsUser(String(content), String(m.id || m.消息id || ""));
        } else {
          addUser(String(content));
        }
      } else if (role === "tool-call") {
        // 工具调用：还原为工具卡片（旋转态）
        var payload = parseJsonSafe(content);
        if (window.Messages && window.Messages.addToolCard) {
          window.Messages.addToolCard({
            种类: "工具调用", 工具名: payload["工具名"] || "", 参数: payload["参数"] || "",
            调用id: payload["调用id"] || "", 轮次: payload["轮次"] || 0, 序号: i
          });
        }
      } else if (role === "tool-result") {
        // 工具结果：合并进对应卡片（找不到调用卡时降级为系统行，避免丢失信息）
        var rp = parseJsonSafe(content);
        var data = { 种类: "工具结果", 工具名: rp["工具名"] || "", 结果: rp["结果"] || "",
          错误: rp["错误"] || "", 是否错误: rp["是否错误"] === true,
          调用id: rp["调用id"] || "", 序号: i };
        if (window.Messages && window.Messages.applyToolResult && data["调用id"]) {
          window.Messages.applyToolResult(data);
        } else if (rp["结果"]) {
          addSystem("[工具结果" + (data["工具名"] ? " " + data["工具名"] : "") + "] " + String(rp["结果"]).slice(0, 300));
        }
      } else if (role === "assistant") {
        var row = beginAssistant();
        setAssistant(row, String(content));
        // T-0635：被停/受限的轮在气泡尾部补一行弱化标注（不新增气泡）
        setAssistantTail(row, m);
        endAssistant(row);
        // T-1799：历史回放的失败轮与实时失败行走同一 failureCopy 路径
        var replayState = String(m["状态"] != null ? m["状态"] : (m.status != null ? m.status : ""));
        if (replayState === "failed") {
          var replayReason = m["失败原因"] != null ? m["失败原因"] : (m.failureReason != null ? m.failureReason : "");
          var replayCode = m["失败码"] != null ? m["失败码"] : (m["失败代码"] != null ? m["失败代码"] : "");
          addFailure(__lhFailureCopy.inferFailureCode({ code: replayCode, type: "driver_error", message: replayReason }), replayReason);
        }
        row.classList.add("static");
      }
    }
    replayingHistory = false;
    endBatch();
  }

  // 收口/清屏共用：丢掉未 flush 的尾巴与定时器，避免旧会话的思考写进新会话
  function resetThinkingState() {
    if (thinkTimer) { clearTimeout(thinkTimer); thinkTimer = null; }
    thinkRow = null;
    thinkBody = null;
    thinkSummary = null;
    thinkDetails = null;
    thinkPreviewEl = null;
    thinkPreviewBuf = "";
    thinkChars = 0;
    thinkPending = "";
    thinkTextNode = null;
    thinkAutoCollapsed = false;
  }

  function clear() {
    var el = root();
    if (el) el.innerHTML = "";
    toolGroup = null;  // T-0816：清屏后不留上一会话的批次引用
    // T-1796：清屏同时丢掉已渲染组/平铺/思考行的重应用登记
    renderedGroups = [];
    flatTurnRows = [];
    renderedThink = [];
    replayingHistory = false;
    resetThinkingState();
    resetScrollHint(); // T-0552：新对话/切会话清掉上一会话的回底提示
    if (window.ToolCard) window.ToolCard.reset();
  }

  // ---------- 代码块复制按钮（事件委托，绑定一次） ----------
  function bindCopy() {
    var el = root();
    if (!el || el.dataset.copyBound) return;
    el.dataset.copyBound = "1";
    el.addEventListener("click", function (ev) {
      var btn = ev.target;
      if (!btn || !btn.classList) return;
      // 复制整个代码块
      if (btn.classList.contains("code-copy")) {
        var block = btn.closest(".codeblock");
        var pre = block ? block.querySelector("pre") : null;
        if (!pre) return;
        copyText(pre.textContent, function (ok) {
          var old = btn.textContent;
          btn.textContent = ok ? "已复制" : "复制失败";
          setTimeout(function () { btn.textContent = old; }, 1200);
        });
        return;
      }
      // 复制整条助手回复（纯文本，去掉操作条文字）
      if (btn.classList.contains("msg-copy")) {
        var row = btn.closest(".mrow");
        var textEl = row ? row.querySelector(".mtext") : null;
        var raw = textEl ? textEl.innerText || textEl.textContent : "";
        copyText(raw, function (ok) {
          var old = btn.textContent;
          btn.textContent = ok ? "已复制" : "复制失败";
          setTimeout(function () { btn.textContent = old; }, 1200);
        });
        return;
      }
      // 重新生成：交给 app.js 注册的回调
      if (btn.classList.contains("msg-regen")) {
        if (typeof window.__regenerateLast === "function") window.__regenerateLast();
        return;
      }
    });
  }

  // 6. 压缩提示（T-0398）：与系统行同一套渲染契约（祖先/对齐/插入点都不变），
  //    只多一个 .compaction 样式钩子，供 style.css 画成"分隔感"的提示条。
  function addCompaction(text) {
    var div = document.createElement("div");
    div.className = "sys compaction";
    div.textContent = text;
    mountEl().appendChild(div);
    afterAppend();
    return div;
  }

  bindCopy();
  bindScrollHint();

  // =====================================================================
  // T-1369：聊天选区 → Markdown（结构还原 + 作用域限同一轮）
  //   selectionToMarkdown(rootEl, range)：纯函数，输入容器根 + 浏览器 Range（或桩对象），
  //   输出 Markdown 文本（首尾 trim，内部保留段落空行）。不做任何 DOM 写入/网络调用。
  //   sameTurnScope(range, rootEl)：返回选区所在的 .mrow/.msg 轮容器（跨轮时取起始轮）。
  //   clampToTurn(range, rootEl)：按同一轮限域后返回 Markdown（等价于 selectionToMarkdown）。
  // =====================================================================
  function selChildren(node) {
    if (!node) return [];
    if (node.childNodes && typeof node.childNodes.length === "number") {
      return Array.prototype.slice.call(node.childNodes);
    }
    if (node.children && typeof node.children.length === "number") {
      return Array.prototype.slice.call(node.children);
    }
    return [];
  }

  function selIsText(node) {
    if (!node) return false;
    if (node.nodeType === 3) return true;
    if (node.nodeType === undefined || node.nodeType === null) {
      if (node.tagName == null && node.children == null && node.childNodes == null &&
          typeof node.textContent === "string") return true;
    }
    return false;
  }

  function selText(node) {
    if (node == null) return "";
    if (selIsText(node)) {
      if (node.nodeValue != null) return String(node.nodeValue);
      return String(node.textContent != null ? node.textContent : "");
    }
    // 元素优先按子节点递归拼文本：真实浏览器与 textContent 一致，
    // 也兼容简易 DOM 桩 appendChild 后 textContent 不自动聚合的情况。
    var kids = selChildren(node);
    if (kids.length > 0) {
      var out = "";
      for (var i = 0; i < kids.length; i++) out += selText(kids[i]);
      return out;
    }
    if (node.textContent != null) return String(node.textContent);
    return "";
  }

  function selTag(node) {
    return node && node.tagName ? String(node.tagName).toLowerCase() : "";
  }

  function selClassStr(node) {
    if (!node) return "";
    if (typeof node.className === "string") return node.className;
    if (node.getAttribute) {
      var ca = node.getAttribute("class");
      if (ca) return String(ca);
    }
    return "";
  }

  function selHasClass(node, cls) {
    if (!node) return false;
    if (node.classList && node.classList.contains && node.classList.contains(cls)) return true;
    var t = selClassStr(node);
    return (" " + t + " ").indexOf(" " + cls + " ") >= 0;
  }

  function selIsSkipped(node) {
    if (!node || selIsText(node)) return false;
    var skip = ["msg-act", "msg-actions", "code-copy", "msg-time", "code-head", "codeblock-head", "avatar"];
    for (var i = 0; i < skip.length; i++) {
      if (selHasClass(node, skip[i])) return true;
    }
    return false;
  }

  function selBuildSpans(rootEl) {
    var map = new Map();
    var cursor = 0;
    function walk(node) {
      if (!node) return;
      if (selIsText(node)) {
        var t = selText(node);
        map.set(node, [cursor, cursor + t.length]);
        cursor += t.length;
        return;
      }
      var start = cursor;
      var kids = selChildren(node);
      for (var i = 0; i < kids.length; i++) walk(kids[i]);
      map.set(node, [start, cursor]);
    }
    walk(rootEl);
    return { map: map, total: cursor };
  }

  function selLocatePoint(container, offset, info, rootEl) {
    if (!container) return null;
    if (info.map.has(container)) {
      var span = info.map.get(container);
      if (selIsText(container)) {
        var n = (typeof offset === "number" && !isNaN(offset)) ? offset : 0;
        if (n < 0) n = 0;
        var len = span[1] - span[0];
        if (n > len) n = len;
        return span[0] + n;
      }
      var kids = selChildren(container);
      if (typeof offset !== "number" || isNaN(offset) || offset <= 0) return span[0];
      if (offset >= kids.length) return span[1];
      var child = kids[offset];
      if (child && info.map.has(child)) return info.map.get(child)[0];
      return span[1];
    }
    // 边界容器是 rootEl 的祖先（例如 commonAncestor）：按包含关系归约到 rootEl 起止
    if (rootEl && info.map.has(rootEl)) {
      var rootSpan = info.map.get(rootEl);
      var cur = rootEl;
      var anc = false;
      while (cur && cur !== container) { cur = cur.parentNode || cur.parentElement; }
      if (cur === container) anc = true;
      if (anc) return (typeof offset === "number" && offset <= 0) ? rootSpan[0] : rootSpan[1];
    }
    return null;
  }

  function selIsAncestor(anc, node) {
    var cur = node;
    var guard = 0;
    while (cur && guard < 128) {
      if (cur === anc) return true;
      cur = cur.parentNode || cur.parentElement;
      guard++;
    }
    if (!cur && anc && node) {
      // 桩节点可能没有 parentNode：做一次深度包含搜索
      var stack = [anc];
      while (stack.length) {
        var x = stack.pop();
        if (x === node) return true;
        var ks = selChildren(x);
        for (var i = 0; i < ks.length; i++) stack.push(ks[i]);
      }
    }
    return false;
  }

  function selFindTurns(node, rootEl, out) {
    if (!node) return;
    if (!selIsText(node) && (selHasClass(node, "mrow") || selHasClass(node, "msg"))) {
      out.push(node);
      return; // 轮容器内部不再继续收集子轮
    }
    var kids = selChildren(node);
    for (var i = 0; i < kids.length; i++) selFindTurns(kids[i], rootEl, out);
  }

  function selResolveScope(rootEl, rawStart, rawEnd, info) {
    var rootSpan = info.map.get(rootEl) || [0, 0];
    if (selHasClass(rootEl, "mrow") || selHasClass(rootEl, "msg")) {
      return { scope: rootEl, start: rootSpan[0], end: rootSpan[1] };
    }
    var turns = [];
    selFindTurns(rootEl, rootEl, turns);
    for (var i = 0; i < turns.length; i++) {
      var sp = info.map.get(turns[i]);
      if (!sp) continue;
      var overlap = Math.min(rawEnd, sp[1]) - Math.max(rawStart, sp[0]);
      if (overlap > 0) {
        return { scope: turns[i], start: sp[0], end: sp[1] };
      }
    }
    // 没有轮容器（纯文本测试/非标准结构）：整根作为作用域
    return { scope: rootEl, start: rootSpan[0], end: rootSpan[1] };
  }

  function selOverlaps(node, ctx) {
    var sp = ctx.map.get(node);
    if (!sp) return false;
    return sp[1] > ctx.selStart && sp[0] < ctx.selEnd;
  }

  function selSliceText(node, ctx) {
    var sp = ctx.map.get(node);
    if (!sp) return "";
    var s = Math.max(sp[0], ctx.selStart);
    var e = Math.min(sp[1], ctx.selEnd);
    if (e <= s) return "";
    var t = selText(node);
    return t.slice(s - sp[0], e - sp[0]);
  }

  function selFindFirst(node, pred) {
    if (!node) return null;
    if (pred(node)) return node;
    var kids = selChildren(node);
    for (var i = 0; i < kids.length; i++) {
      var found = selFindFirst(kids[i], pred);
      if (found) return found;
    }
    return null;
  }

  function selRepeat(str, n) {
    var out = "";
    for (var i = 0; i < n; i++) out += str;
    return out;
  }

  function selIsBlockish(node) {
    if (!node || selIsText(node)) return false;
    if (selIsSkipped(node)) return false;
    var tag = selTag(node);
    if (/^h[1-6]$/.test(tag)) return true;
    if (tag === "pre" || tag === "ul" || tag === "ol" || tag === "blockquote" || tag === "table" || tag === "p") return true;
    var cls = ["md-p", "md-h", "codeblock", "md-table", "md-list", "md-quote"];
    for (var i = 0; i < cls.length; i++) if (selHasClass(node, cls[i])) return true;
    return false;
  }

  function selContainsBlockish(node) {
    if (!node || selIsText(node)) return false;
    if (selIsBlockish(node)) return true;
    var tag = selTag(node);
    if (tag === "strong" || tag === "em" || tag === "b" || tag === "i" || tag === "del" || tag === "s" || tag === "strike" || tag === "code" || tag === "a") {
      return false;
    }
    var kids = selChildren(node);
    for (var i = 0; i < kids.length; i++) {
      if (selContainsBlockish(kids[i])) return true;
    }
    return false;
  }

  function selFenceCode(container, codeNode) {
    var lang = "";
    var cls = selClassStr(codeNode);
    var m = /(?:^|\s)language-([A-Za-z0-9_+#.\-]+)/.exec(cls);
    if (m) lang = m[1];
    if (!lang && codeNode.getAttribute) {
      var dl = codeNode.getAttribute("data-lang");
      if (dl) lang = String(dl);
    }
    if (!lang && container && container.getAttribute) {
      var dl2 = container.getAttribute("data-lang");
      if (dl2) lang = String(dl2);
    }
    if (!lang && container) {
      var langEl = selFindFirst(container, function (n) {
        return selHasClass(n, "codeblock-lang") || selHasClass(n, "code-lang");
      });
      if (langEl) {
        var lt = selText(langEl).trim();
        if (lt && lt !== "代码") lang = lt;
      }
    }
    var code = selText(codeNode);
    if (code.charAt(code.length - 1) === "\n") code = code.slice(0, -1);
    return "```" + lang + "\n" + code + "\n```";
  }

  function selCollectRows(node, out) {
    var kids = selChildren(node);
    for (var i = 0; i < kids.length; i++) {
      var c = kids[i];
      var tag = selTag(c);
      if (tag === "tr") out.push(c);
      else if (tag === "thead" || tag === "tbody" || tag === "tfoot") selCollectRows(c, out);
    }
  }

  function selSerializeTable(node, ctx) {
    var rows = [];
    selCollectRows(node, rows);
    var outRows = [];
    var colCount = 0;
    var hasHeader = false;
    for (var r = 0; r < rows.length; r++) {
      var row = rows[r];
      if (!selOverlaps(row, ctx)) continue;
      var cells = [];
      var hasTh = false;
      var kids = selChildren(row);
      for (var i = 0; i < kids.length; i++) {
        var c = kids[i];
        var tag = selTag(c);
        if (tag !== "td" && tag !== "th") continue;
        if (tag === "th") hasTh = true;
        var txt = selSerializeInlineChildren(c, ctx).replace(/\r?\n/g, " ").trim();
        txt = txt.replace(/\|/g, "\\|");
        cells.push(txt);
      }
      if (!cells.length) continue;
      if (hasTh) hasHeader = true;
      if (cells.length > colCount) colCount = cells.length;
      outRows.push(cells);
    }
    if (!outRows.length || colCount <= 0) return "";
    var lines = [];
    for (var k = 0; k < outRows.length; k++) {
      var pad = outRows[k].slice();
      while (pad.length < colCount) pad.push("");
      lines.push("| " + pad.join(" | ") + " |");
      if (k === 0 && (hasHeader || outRows.length > 1)) {
        var sep = [];
        for (var s = 0; s < colCount; s++) sep.push("---");
        lines.push("| " + sep.join(" | ") + " |");
      }
    }
    return lines.join("\n");
  }

  function selSerializeList(node, ctx, indent) {
    var ordered = selTag(node) === "ol";
    var kids = selChildren(node);
    var lines = [];
    var idx = 1;
    for (var i = 0; i < kids.length; i++) {
      var li = kids[i];
      if (selTag(li) !== "li") continue;
      var marker = ordered ? (idx + ". ") : "- ";
      idx++;
      if (!selOverlaps(li, ctx)) continue;
      var liKids = selChildren(li);
      var inlinePart = "";
      var nested = [];
      for (var j = 0; j < liKids.length; j++) {
        var c = liKids[j];
        var ct = selTag(c);
        if (ct === "ul" || ct === "ol") {
          if (selOverlaps(c, ctx)) nested.push(selSerializeList(c, ctx, indent + 2));
        } else {
          inlinePart += selSerializeInlineNode(c, ctx);
        }
      }
      inlinePart = inlinePart.trim();
      var prefix = selRepeat(" ", indent) + marker;
      var line = prefix + inlinePart;
      if (nested.length) {
        var nestedText = nested.join("\n");
        line = line + (inlinePart ? "\n" : "") + nestedText;
      }
      lines.push(line);
    }
    return lines.join("\n");
  }

  function selAnyChildBlockish(node) {
    var kids = selChildren(node);
    for (var i = 0; i < kids.length; i++) {
      if (selContainsBlockish(kids[i])) return true;
    }
    return false;
  }

  function selSerializeQuote(node, ctx) {
    var text = "";
    if (selAnyChildBlockish(node)) {
      var blocks = [];
      var kids = selChildren(node);
      for (var k = 0; k < kids.length; k++) {
        var cbs = selCollectBlocks(kids[k], ctx, false);
        for (var j = 0; j < cbs.length; j++) if (cbs[j] !== "") blocks.push(cbs[j]);
      }
      text = blocks.join("\n\n");
    } else {
      text = selSerializeInlineChildren(node, ctx);
    }
    if (!text) return "";
    var parts = text.split("\n");
    for (var i = 0; i < parts.length; i++) parts[i] = "> " + parts[i];
    return parts.join("\n");
  }

  function selSerializeInlineChildren(node, ctx) {
    var out = "";
    var kids = selChildren(node);
    for (var i = 0; i < kids.length; i++) out += selSerializeInlineNode(kids[i], ctx);
    return out;
  }

  function selSerializeInlineNode(node, ctx) {
    if (!node) return "";
    if (selIsText(node)) return selSliceText(node, ctx);
    if (!selOverlaps(node, ctx)) return "";
    if (selIsSkipped(node)) return "";
    var tag = selTag(node);
    if (tag === "br") return "\n";
    if (selHasClass(node, "codeblock") || tag === "pre") {
      var code = selFindFirst(node, function (n) { return selTag(n) === "code"; });
      if (code && selOverlaps(code, ctx)) return selFenceCode(node, code);
      if (tag === "pre") return selFenceCode(node, node);
      return "";
    }
    var inner = selSerializeInlineChildren(node, ctx);
    if (tag === "strong" || tag === "b") return inner.trim() ? "**" + inner + "**" : "";
    if (tag === "em" || tag === "i") return inner.trim() ? "*" + inner + "*" : "";
    if (tag === "del" || tag === "s" || tag === "strike") return inner.trim() ? "~~" + inner + "~~" : "";
    if (tag === "code") {
      if (!inner) return "";
      var ticks = inner.indexOf("`") >= 0 ? "``" : "`";
      return ticks + inner + ticks;
    }
    if (tag === "a") {
      if (!inner) return "";
      var href = "";
      if (node.getAttribute) href = node.getAttribute("href") || "";
      if (!href && node.href) href = String(node.href);
      if (href) return "[" + inner + "](" + href + ")";
      return inner;
    }
    if (tag === "img") {
      var alt = node.getAttribute ? (node.getAttribute("alt") || "") : (node.alt || "");
      var src = node.getAttribute ? (node.getAttribute("src") || "") : (node.src || "");
      return "![" + alt + "](" + src + ")";
    }
    return inner;
  }

  // innerPass=true 仅用于 blockquote 内部：直接继续拆子块，避免把 node 自身再包一次
  function selCollectBlocks(node, ctx, innerPass) {
    if (!node) return [];
    if (selIsText(node)) {
      var t = selSliceText(node, ctx);
      return t ? [t] : [];
    }
    if (!selOverlaps(node, ctx)) return [];
    if (selIsSkipped(node)) return [];
    var tag = selTag(node);
    if (selHasClass(node, "codeblock")) {
      var pre = selFindFirst(node, function (n) { return selTag(n) === "pre"; });
      var code = pre ? selFindFirst(pre, function (n) { return selTag(n) === "code"; })
                     : selFindFirst(node, function (n) { return selTag(n) === "code"; });
      if (code && selOverlaps(code, ctx)) return [selFenceCode(node, code)];
      return [];
    }
    if (tag === "pre") {
      var code2 = selFindFirst(node, function (n) { return selTag(n) === "code"; });
      if (code2 && selOverlaps(code2, ctx)) return [selFenceCode(node, code2)];
      return [];
    }
    if (tag === "table" || selHasClass(node, "md-table")) {
      var tbl = selSerializeTable(node, ctx);
      return tbl ? [tbl] : [];
    }
    if (tag === "ul" || tag === "ol") {
      var lst = selSerializeList(node, ctx, 0);
      return lst ? [lst] : [];
    }
    if (tag === "blockquote" || selHasClass(node, "md-quote")) {
      var quo = selSerializeQuote(node, ctx);
      return quo ? [quo] : [];
    }
    if (/^h[1-6]$/.test(tag) || selHasClass(node, "md-h")) {
      var lvl = 1;
      if (/^h[1-6]$/.test(tag)) lvl = parseInt(tag.charAt(1), 10);
      else if (node.getAttribute) {
        var al = node.getAttribute("aria-level") || node.getAttribute("data-level");
        if (al) lvl = parseInt(al, 10) || 1;
      }
      var hInner = selSerializeInlineChildren(node, ctx).trim();
      if (!hInner) return [];
      return [selRepeat("#", lvl) + " " + hInner];
    }
    if (selHasClass(node, "md-p") || tag === "p") {
      var p = selSerializeInlineChildren(node, ctx);
      return p.trim() ? [p] : [];
    }
    if (innerPass) {
      var out = [];
      var ks = selChildren(node);
      for (var i = 0; i < ks.length; i++) {
        var cbs = selCollectBlocks(ks[i], ctx, true);
        for (var j = 0; j < cbs.length; j++) if (cbs[j] !== "") out.push(cbs[j]);
      }
      return out;
    }
    if (selContainsBlockish(node)) {
      var out2 = [];
      var kids = selChildren(node);
      for (var a = 0; a < kids.length; a++) {
        var cb = selCollectBlocks(kids[a], ctx, false);
        for (var b = 0; b < cb.length; b++) if (cb[b] !== "") out2.push(cb[b]);
      }
      return out2;
    }
    var inline = selSerializeInlineChildren(node, ctx);
    return inline.trim() ? [inline] : [];
  }

  function selectionToMarkdown(rootEl, range) {
    if (!rootEl || !range) return "";
    var info = selBuildSpans(rootEl);
    var startPos = selLocatePoint(range.startContainer, range.startOffset, info, rootEl);
    var endPos = selLocatePoint(range.endContainer, range.endOffset, info, rootEl);
    if (startPos === null || endPos === null) {
      // 无法定位（非 DOM Range 桩）：退化到纯文本，至少不丢字
      return String(range.toString ? range.toString() : "").trim();
    }
    var rawStart = startPos;
    var rawEnd = endPos;
    if (rawEnd < rawStart) { var tmp = rawStart; rawStart = rawEnd; rawEnd = tmp; }
    if (rawEnd === rawStart) return "";
    var scopeInfo = selResolveScope(rootEl, rawStart, rawEnd, info);
    var selStart = Math.max(rawStart, scopeInfo.start);
    var selEnd = Math.min(rawEnd, scopeInfo.end);
    if (selEnd <= selStart) return "";
    var ctx = { selStart: selStart, selEnd: selEnd, map: info.map };
    var blocks = selCollectBlocks(scopeInfo.scope, ctx, false);
    return blocks.join("\n\n").trim();
  }

  function selResolveRoot(range, rootEl) {
    if (rootEl) return rootEl;
    if (!range) return null;
    // 未显式传 rootEl 时：从起点容器向上找最近的轮容器，再退到 #messages
    var cur = range.startContainer || null;
    var guard = 0;
    while (cur && guard < 64) {
      if (!selIsText(cur) && (selHasClass(cur, "mrow") || selHasClass(cur, "msg"))) return cur;
      cur = cur.parentNode || cur.parentElement || null;
      guard++;
    }
    if (typeof document !== "undefined" && document.getElementById) {
      return document.getElementById("messages");
    }
    return null;
  }

  function sameTurnScope(range, rootEl) {
    rootEl = selResolveRoot(range, rootEl);
    if (!rootEl || !range) return null;
    var info = selBuildSpans(rootEl);
    var startPos = selLocatePoint(range.startContainer, range.startOffset, info, rootEl);
    var endPos = selLocatePoint(range.endContainer, range.endOffset, info, rootEl);
    if (startPos === null || endPos === null) return null;
    if (endPos < startPos) { var tmp = startPos; startPos = endPos; endPos = tmp; }
    if (selHasClass(rootEl, "mrow") || selHasClass(rootEl, "msg")) {
      if (endPos <= startPos) return rootEl;
      return rootEl;
    }
    var turns = [];
    selFindTurns(rootEl, rootEl, turns);
    for (var i = 0; i < turns.length; i++) {
      var sp = info.map.get(turns[i]);
      if (sp && Math.min(endPos, sp[1]) - Math.max(startPos, sp[0]) > 0) return turns[i];
    }
    return null;
  }

  function clampToTurn(range, rootEl) {
    rootEl = selResolveRoot(range, rootEl);
    return selectionToMarkdown(rootEl, range);
  }

  window.Messages = {
    addUser: addUser,
    // T-0625：插话气泡（正文 + 三种结局徽标 + 一键重发）
    addSteer: addSteer,
    addSteerAsUser: addSteerAsUser,
    markSteerApplied: markSteerApplied,
    markSteerFailed: markSteerFailed,
    beginAssistant: beginAssistant,
    setAssistant: setAssistant,
    endAssistant: endAssistant,
    // T-0635：中断轮终态标注（气泡尾部一行弱化文字，不新增气泡）
    assistantTailLabel: assistantTailLabel,
    setAssistantTail: setAssistantTail,
    beginThinking: beginThinking,
    appendThinking: appendThinking,
    endThinking: endThinking,
    addToolCard: addToolCard,
    applyToolResult: applyToolResult,
    // T-1796：工作步骤展示模式（读取/切换即时重应用；返回归一化后的模式）
    applyTranscriptView: applyTranscriptView,
    currentTranscriptView: currentTranscriptView,
    addSystem: addSystem,
    addFailure: addFailure,
    failureCopy: __lhFailureCopy.failureCopy,
    inferFailureCode: __lhFailureCopy.inferFailureCode,
    addCompaction: addCompaction,
    renderMarkdown: renderMarkdown,
    renderHistory: renderHistory,
    // T-1369：选区 → Markdown（结构还原 + 同一轮限域）
    selectionToMarkdown: selectionToMarkdown,
    sameTurnScope: sameTurnScope,
    clampToTurn: clampToTurn,
    // T-0744：回放批处理（app.js 的 renderSessionHistory 含 system 记录时逐条回放，
    //   也走同一套「离屏拼装 + 一次插入」；beginBatch 返回 false 表示退回老路径）。
    beginBatch: beginBatch,
    endBatch: endBatch,
    // T-0744：优化开关（性能判据的反跑用：关掉即回旧逐条 append 路径，生产恒 true）
    setHistoryBatch: function (on) { historyBatch = on !== false; },
    clearTailForRegenerate: function () {
      var el = root();
      if (!el) return;
      var rows = el.querySelectorAll(".mrow");
      // 从末尾移除助手行与其用户行（最多各一条）
      var removedAssistant = false;
      for (var i = rows.length - 1; i >= 0; i--) {
        var r = rows[i];
        if (r.classList.contains("assistant") && !removedAssistant) { r.remove(); removedAssistant = true; }
        else if (r.classList.contains("user")) { r.remove(); break; }
        else if (r.classList.contains("tool")) { r.remove(); }
      }
    },
    clear: clear,
    resetScrollHint: resetScrollHint,
    copyText: copyText,
    escapeHtml: escapeHtml
  };
})();
