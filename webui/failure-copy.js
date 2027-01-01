/* =====================================================================
 * lightharness WebUI — 失败轮文案模块（failure-copy.js，零依赖）
 * ---------------------------------------------------------------------
 * 对齐 dsh-v0.4.1-alpha.1 `failure-copy.ts`（提交 43d08a3062 / f7301f5c6c）：
 *   - 按稳定失败码给出「原因 + 下一步」本地化文案；
 *   - 提供方/运行时诊断仅在规则允许且非空时作为可选 diagnostic 返回，
 *     默认折叠展示；
 *   - 凭据/额度类失败码绝不回显原始诊断文本；
 *   - 未知/缺省码 → 内部错误；HTTP_<status> 按状态码归并。
 *
 * lightharness 实测会产生的失败码（只读检索 src/客户端.light、src/代理.light
 * 与 webui/app.js 错误帧路径）：
 *   - 客户端.light:161  EMPTY_RESPONSE（模型返回空完成）
 *   - 客户端.light:361  TIMEOUT（请求超时）
 *   - 客户端.light:363  AUTH_ERROR（401 / Unauthorized → 认证失败）
 *   - 客户端.light:364  RATE_LIMIT（429 / rate → 速率限制）
 *   - 客户端.light:366  NETWORK_ERROR（网络错误）
 *   - 客户端.light:34   <wire finish_reason 大写>（非 stop/tool_calls/length）
 *   - 代理.light:1594   PARAM_SCHEMA_INVALID
 *   - web服务器.light:6234/6241/6279 错误帧 type：driver_error / save_error
 *   另与本系列上游口径对齐保留凭据/额度类别名（AUTH、ACCOUNT_TOKEN_INVALID、
 *   INVALID_CREDENTIAL、MISSING_CREDENTIAL、ACCOUNT_SIGN_IN_REQUIRED、QUOTA、
 *   ACCOUNT_QUOTA），统一按敏感码处理、不回显诊断。
 *
 * 本文件既可 node require（CommonJS），也可直接挂 window.FailureCopy。
 * 注意：webui/messages.js 内嵌了同一 core 副本（两者以
 * failure-copy-core 标记包围，测试逐字比对）；原因是静态路由白名单
 * （src/web服务器.light）不在 T-1799 允许路径内，尚未放行新文件，
 * 内嵌副本保证浏览器端无需额外脚本即可生效。
 * ===================================================================== */
(function (root, factory) {
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.FailureCopy = api;
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this),
function () {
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
});
