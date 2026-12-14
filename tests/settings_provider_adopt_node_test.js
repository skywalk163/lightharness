// tests/settings_provider_adopt_node_test.js —— T-0875「添加所选」载荷纯断言
//
// 跑法：node tests/settings_provider_adopt_node_test.js
//
// settings.js 是零依赖 IIFE；无 DOM 时只挂 globalThis.SettingsApply，不会发请求。
// 这里直接 require 它，驱动导出的 组装提供商载荷()，钉死「勾选几个就提交几个」。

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

if (typeof api.组装提供商载荷 !== "function") {
  console.error("FAIL 缺少 SettingsApply.组装提供商载荷（T-0875 导出点）");
  process.exit(1);
}

var 表单 = {
  route: "my-route",
  base: "http://127.0.0.1:9/v1",
  key: "sk-unit-secret",
  display: "我的模型",
  api: "openai-completions",
  设当前: false
};

var 载荷 = api.组装提供商载荷(表单, ["model-a", "model-b"]);

eq(载荷.provider, "my-route", "provider 取表单 route");
eq(载荷.baseURL, "http://127.0.0.1:9/v1", "baseURL 原样");
eq(载荷.api, "openai-completions", "api 协议原样");
eq(载荷.apiKey, "sk-unit-secret", "apiKey 只进请求载荷");
eq(载荷["显示名"], "我的模型", "显示名原样");
eq(载荷.models.length, 2, "勾选 2 个就提交 2 个");
eq(载荷.models[0], "model-a", "第 1 个模型");
eq(载荷.models[1], "model-b", "第 2 个模型");
eq(载荷["设为当前"], false, "默认不切换当前模型");

var 键 = Object.keys(载荷).sort().join(",");
eq(键, "api,apiKey,baseURL,models,provider,显示名,设为当前", "载荷字段集合固定");

var 切换 = api.组装提供商载荷({ route: "r2", base: "http://x/v1", key: "", display: "", api: "", 设当前: "真" }, []);
eq(切换["设为当前"], true, "字符串「真」也识别为勾选");
eq(切换.models.length, 0, "无模型时 models 为空数组");

// 不修改入参：调用两次结果互不串
eq(表单.route, "my-route", "组装不修改表单快照");

// 模型页：新加的自定义行必须来自 D 线目录，而不是只含内置行的「模型.提供商行」
var 目录 = { "提供商行": [
  { provider: "deepseek-official", "显示名": "DeepSeek" },
  { provider: "my-custom", "显示名": "T0875 测试供应商" }
] };
var 旧模型 = { "提供商行": [{ provider: "deepseek-official", "显示名": "DeepSeek" }] };
var 行 = api.模型页提供商行(旧模型, 目录);
eq(行.length, 2, "目录优先：自定义行不被旧模型清单挡掉");
eq(行[1].provider, "my-custom", "自定义 provider 出现在模型页");
eq(api.模型页提供商行(旧模型, null).length, 1, "无目录时回退旧清单");
eq(api.模型页提供商行(null, null).length, 0, "两者都空不抛错");

if (failed) {
  console.error("FAILED " + failed + " / " + (failed + passed));
  process.exit(1);
}
console.log("OK " + passed + " assertions");
