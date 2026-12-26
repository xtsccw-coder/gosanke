// 只用 Node 自带模块运行原版工作台脚本。记录移走、切换标签和搜索回车均不发真实请求。
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const nodes = new Map(), handlers = {}, timers = [], requests = [];
const document = {
  hidden: false,
  documentElement: {dataset: {}},
  addEventListener(event, fn) { handlers[event] = fn; },
  querySelectorAll: () => [],
  querySelector(selector) {
    if (!selector.startsWith("#") && selector !== "main") return null;
    if (["#homeList", "#updatePanel", "#topics a"].includes(selector)) return null;
    if (!nodes.has(selector)) nodes.set(selector, {
      dataset: {}, hidden: true, classList: {remove() {}, contains: () => false},
      setAttribute() {}, addEventListener() {}, close() {}, replaceChildren() { this.innerHTML = ""; },
    });
    return nodes.get(selector);
  },
};
const context = {
  document, URLSearchParams, location: {hash: "#topic=example"}, navigator: {language: "zh-CN"},
  localStorage: {getItem: () => null}, matchMedia: () => ({matches: false, addEventListener() {}}),
  AbortSignal: {timeout() {}}, addEventListener() {}, setInterval: fn => timers.push(fn),
  setTimeout() {}, clearTimeout() {},
  async fetch(url) {
    if (url === "/api/v1/updates") return {ok: true, json: async () => ({})};
    requests.push(url);
    if (url === "/api/topics") return {ok: true, json: async () => ({topics: [], stamp: "first"})};
    if (url === "/api/topics?stamp=first") return {ok: true, json: async () => ({unchanged: true})};
    return {ok: false, status: 404, json: async () => ({error: "记录已移走"})};
  },
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../gosanke/static/app.js"), "utf8"), context);

const flush = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  await flush();
  const detail = "/api/topic?name=example&stamp=";
  assert.deepEqual(requests, ["/api/topics", detail]);
  assert.match(nodes.get("#view").innerHTML, /找不到这场讨论/);
  assert.equal(nodes.get("#conn").innerHTML, "");
  document.hidden = true;
  handlers.visibilitychange();
  for (const tick of timers) await tick();
  await flush();
  assert.equal(requests.length, 2, "后台不应刷新记录");
  document.hidden = false;
  handlers.visibilitychange();
  await flush();
  assert.deepEqual(requests.slice(2), ["/api/topics?stamp=first", detail]);
  assert.equal(context.location.hash, "#topic=example");
  for (const isComposing of [true, false]) {
    let prevented = false;
    handlers.keydown({target: {id: "q"}, key: "Enter", isComposing, preventDefault() { prevented = true; }});
    assert.equal(prevented, !isComposing, "搜索回车不应改写草稿，也不能打断输入法选字");
  }
  console.log("WORKBENCH_OK");
})().catch(error => { console.error(error); process.exitCode = 1; });
