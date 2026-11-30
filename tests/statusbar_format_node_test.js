// tests/statusbar_format_node_test.js —— 状态栏数字格式的纯 node 断言（T-0581）
//
// 为什么不用框架：lightharness 的前端测试一直是"零依赖 + 能直接用 node 跑"，
// 这里沿用同一套风格（也方便在 FreeBSD 的 hive worker 上跑，不需要 npm install）。
//
// 跑法：node tests/statusbar_format_node_test.js

"use strict";

var fmt = require("../webui/statusbar-format.js");

var failed = 0;
var passed = 0;

function eq(actual, expected, label) {
  if (String(actual) === String(expected)) {
    passed++;
  } else {
    failed++;
    console.error("FAIL " + label + ": expected " + JSON.stringify(expected) +
      ", got " + JSON.stringify(actual));
  }
}

// ---- 压缩读数 ----
eq(fmt.fmtTokens(0), "0", "0 个 token");
eq(fmt.fmtTokens(999), "999", "<1000 取整");
eq(fmt.fmtTokens(1000), "1k", "1000 -> 1k（去掉 .0）");
eq(fmt.fmtTokens(12345), "12.3k", "五位数按 k 一位小数");
eq(fmt.fmtTokens(1000000), "1M", "1e6 -> 1M");
eq(fmt.fmtTokens(9277914), "9.3M", "千万级按 M");
eq(fmt.fmtTokens(null), "—", "缺值显 — 而不是 0");
eq(fmt.fmtTokens(undefined), "—", "undefined 显 —");
eq(fmt.fmtTokens(""), "—", "空串显 —");
eq(fmt.fmtTokens(-5), "0", "负数归 0（不显示 -5）");

// ---- 输出速度 ----
eq(fmt.fmtTps(166.24), "166.2 tok/s", "一位小数 + 单位");
eq(fmt.fmtTps(8), "8.0 tok/s", "整数也补一位");
eq(fmt.fmtTps(0), "—", "0 视为测不到");
eq(fmt.fmtTps(null), "—", "缺值显 —");
eq(fmt.fmtTps("12.5"), "12.5 tok/s", "字符串数字也吃");

// ---- 时长 ----
eq(fmt.fmtDuration(0.4), "0.4秒", "<10s 一位小数");
eq(fmt.fmtDuration(8), "8秒", "整数秒不带 .0");
eq(fmt.fmtDuration(45.2), "45秒", "<60s 取整秒");
eq(fmt.fmtDuration(60), "1分00秒", "整分钟补 00 秒");
eq(fmt.fmtDuration(1100), "18分20秒", "18 分 20 秒");
eq(fmt.fmtDuration(500.5), "8分21秒", "500.5s -> 8分21秒（四舍五入）");
eq(fmt.fmtDuration(null), "—", "缺值显 —");
eq(fmt.fmtDuration(-1), "—", "负时长显 —");

// ---- 花费 ----
eq(fmt.fmtCost(0.029146), "$0.0291", "四位小数");
eq(fmt.fmtCost(0), "$0.0000", "0 也要有货币符号与小数位");
eq(fmt.fmtCost(null), "—", "缺值显 —");

// ---- 缓存命中率 ----
eq(fmt.fmtHit(8), "8%", "整数百分比");
eq(fmt.fmtHit(8.4), "8%", "四舍五入");
eq(fmt.fmtHit(0), "0%", "0 是真实读数，不是缺值");
eq(fmt.fmtHit(0.4), "0.4%", "小于 1% 保留一位，别显示成 0%");
eq(fmt.fmtHit(null), "—", "缺值显 —");

// ---- 精确数（弹层标题行） ----
eq(fmt.fmtExact(283100), "283,100", "千分位");
eq(fmt.fmtExact(999), "999", "三位不加逗号");
eq(fmt.fmtExact(1234567), "1,234,567", "多位千分位");
eq(fmt.fmtExact(null), "—", "缺值显 —");

// ---- 常量 ----
eq(fmt.DASH, "\u2014", "占位符是 U+2014");

console.log("statusbar-format: " + passed + " passed, " + failed + " failed");
if (failed > 0) process.exit(1);
