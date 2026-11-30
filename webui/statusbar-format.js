// statusbar-format.js —— 状态栏读数的唯一格式化入口（T-0581）
//
// 为什么单独一个文件：这些规则以前散在 app.js 里（fmtStatusNum / formatCost），
// 只能靠"看截图"验；抽出来之后 node 能直接 require 跑断言（tests/statusbar_format_node_test.js），
// 浏览器侧仍旧是一段无依赖的老式脚本，和 app.js 同级加载。
//
// 约定：所有函数对"测不到"一律返回 "—"（U+2014），绝不返回 0 或空串 ——
// 0 是真实读数，null 是缺数据，两者在界面上必须能区分。
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;          // node：给 statusbar_format_node_test.js 用
  }
  if (root) {
    root.LHStatusFormat = api;     // 浏览器：app.js 从这里取
  }
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this), function () {
  "use strict";

  var DASH = "\u2014";

  function toNum(v) {
    if (v === null || v === undefined || v === "") return null;
    var n = (typeof v === "number") ? v : Number(v);
    if (!isFinite(n)) return null;
    return n;
  }

  // 去掉 "12.0" 这种没有信息量的尾巴
  function trimZero(s) {
    return s.replace(/\.0$/, "");
  }

  // 千分位整数：283100 -> 283,100；缺值 -> —
  function fmtExact(v) {
    var n = toNum(v);
    if (n === null) return DASH;
    var neg = n < 0;
    var s = String(Math.round(Math.abs(n)));
    var out = "";
    for (var i = 0; i < s.length; i++) {
      var fromEnd = s.length - i;
      out += s.charAt(i);
      if (fromEnd > 1 && (fromEnd - 1) % 3 === 0) out += ",";
    }
    return (neg ? "-" : "") + out;
  }

  // 压缩读数：<1000 取整、<1e6 一位小数 k、>=1e6 一位小数 M；缺值 -> —
  function fmtTokens(v) {
    var n = toNum(v);
    if (n === null) return DASH;
    if (n < 0) n = 0;
    if (n >= 1e6) return trimZero((n / 1e6).toFixed(1)) + "M";
    if (n >= 1e3) return trimZero((n / 1e3).toFixed(1)) + "k";
    return String(Math.round(n));
  }

  // 输出速度：一位小数 + " tok/s"；缺值/非正 -> —（0 tok/s 不是"很快"，是"测不到"）
  function fmtTps(v) {
    var n = toNum(v);
    if (n === null || n <= 0) return DASH;
    return n.toFixed(1) + " tok/s";
  }

  // 时长：<10s 一位小数、<60s 取整秒、>=60s 分+秒（秒两位补零）；缺值/负数 -> —
  function fmtDuration(sec) {
    var n = toNum(sec);
    if (n === null || n < 0) return DASH;
    if (n < 10) return trimZero(n.toFixed(1)) + "秒";
    if (n < 60) return String(Math.round(n)) + "秒";
    var whole = Math.round(n);
    var m = Math.floor(whole / 60);
    var s = whole % 60;
    return m + "分" + (s < 10 ? "0" + s : String(s)) + "秒";
  }

  // 花费：四位小数 + $ 前缀（单价表是 $/1M tokens，符号不许换）；缺值 -> —
  function fmtCost(usd) {
    var n = toNum(usd);
    if (n === null) return DASH;
    if (n < 0) n = 0;
    return "$" + n.toFixed(4);
  }

  // 缓存命中率：整数 %；0<x<1 时保留一位（否则 0.4% 会显示成 0%，等于撒谎）；缺值 -> —
  function fmtHit(v) {
    var n = toNum(v);
    if (n === null) return DASH;
    if (n < 0) n = 0;
    if (n > 0 && n < 1) return n.toFixed(1) + "%";
    return String(Math.round(n)) + "%";
  }

  return {
    DASH: DASH,
    fmtExact: fmtExact,
    fmtTokens: fmtTokens,
    fmtTps: fmtTps,
    fmtDuration: fmtDuration,
    fmtCost: fmtCost,
    fmtHit: fmtHit
  };
});
