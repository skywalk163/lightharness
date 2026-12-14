// tests/settings_provider_edit_node_test.js —— T-0878 编辑卡模型来源纯断言
//
// 跑法：node tests/settings_provider_edit_node_test.js
// 重点：自定义 provider 只信自己的 模型；不得回退全局 model["模型行"]。

"use strict";

require("../webui/settings.js");

var api = globalThis.SettingsApply || {};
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

if (typeof api.提供商模型行 !== "function") {
  console.error("FAIL 缺少 SettingsApply.提供商模型行（T-0878 导出点）");
  process.exit(1);
}

var 全局 = { "模型行": [{ id: "global-a" }, { id: "global-b" }] };

var 自定义 = { provider: "my-custom", "模型": ["mock-alpha", "mock-beta"] };
var 行 = api.提供商模型行(自定义, 全局);
eq(行.length, 2, "自定义 provider 用自带 2 个模型");
eq(行[0].id, "mock-alpha", "第 1 个模型 id");
eq(行[1].id, "mock-beta", "第 2 个模型 id");

var 空自定义 = { provider: "my-custom", "模型": [] };
eq(api.提供商模型行(空自定义, 全局).length, 0, "自定义空目录不得回退全局模型");

var 内置 = { provider: "deepseek-official", "模型": [] };
var 内置行 = api.提供商模型行(内置, 全局);
eq(内置行.length, 2, "内置 deepseek-official 回退全局模型行");
eq(内置行[0].id, "global-a", "内置第 1 个模型");

var 对象模型 = { provider: "obj", "模型": [{ id: "x", name: "X" }] };
eq(api.提供商模型行(对象模型, 全局)[0].name, "X", "对象形状模型原样保留");

if (failed) {
  console.error("FAILED " + failed + " / " + (failed + passed));
  process.exit(1);
}
console.log("OK " + passed + " assertions");
