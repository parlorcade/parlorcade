// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// app/js/service.js and main.js with a pretend bus: the app asks for the
// service to be looked after whenever it comes to the screen, also after a failure.
"use strict";
const assert = require("assert"), fs = require("fs"), path = require("path"), vm = require("vm");

const NO_ROOT = { returnValue: false, needsRoot: true, errorText: "needs root (Homebrew Channel)" };
const YES = { returnValue: true };
const calls = [], shown = [];
let answer = {};  // method: what the bus says, or null for no answer
function Bridge() {}
Bridge.prototype.call = function (uri) {
  const name = uri.split("/").pop();
  calls.push(name);
  const a = Array.isArray(answer[name]) ? answer[name].shift() : answer[name];
  if (a) setImmediate(() => this.onservicecallback(JSON.stringify(a)));
};
let timers = [];
const state = { status: { version: "1.0.0" } };
const box = {
  state, CONF: { version: "1.0.0", appId: "app" }, PalmServiceBridge: Bridge, console,
  setTimeout: (fn, ms) => { if (ms > 60000) timers.push(fn); else setImmediate(fn); },
  document: { hidden: false, addEventListener: (name, fn) => { shown.push(fn); } }, window: { addEventListener() {} },
  api: () => new Promise(() => {}), launchError() {}, watchQueue() {}, $: () => ({ hidden: true })
};
vm.createContext(box);
for (const f of ["service.js", "main.js"]) vm.runInContext(fs.readFileSync(path.join(__dirname, "../app/js", f), "utf8"), box, { filename: f });
box.justUnlocked = box.start = function () {};

const settle = async () => { for (let i = 0; i < 40; i++) await new Promise(setImmediate); };
async function toScreen(answers) {
  answer = answers; calls.length = 0; timers = [];
  shown.forEach((fn) => fn());
  await settle();
  return calls.join(" ");
}

(async function () {
  assert.strictEqual(await toScreen({ start: { returnValue: false, errorText: "no such service" } }), "start");
  assert.strictEqual(state.watchProblem, "no such service", "a failure is kept");

  assert.strictEqual(await toScreen({ start: NO_ROOT, exec: { returnValue: false, errorText: "denied" } }), "start exec");
  assert.ok(/needs root.*denied/.test(state.watchProblem), state.watchProblem);

  assert.strictEqual(await toScreen({ start: NO_ROOT, exec: YES, install: { returnValue: false, errorText: "disk full" } }), "start exec install");
  assert.strictEqual(state.watchProblem, "disk full");

  assert.strictEqual(await toScreen({ start: NO_ROOT, exec: YES, install: YES }), "start exec install", "tried again");
  assert.strictEqual(state.watchProblem, "", "and over once it works");
  assert.strictEqual(await toScreen({ start: YES }), "start", "also after it worked: it may have ended since");

  // One at a time, and no answer isn't the end of it.
  assert.strictEqual(await toScreen({ start: null }), "start");
  const late = timers;
  assert.strictEqual(await toScreen({ start: YES }), "", "one is under way");
  late.forEach((fn) => fn());
  await settle();
  assert.ok(/two minutes/.test(state.watchProblem));
  assert.strictEqual(await toScreen({ start: YES }), "start");

  // Not next to an update or a removal, nor before the service has answered.
  state.setupStep = "removing";
  assert.strictEqual(await toScreen({ start: NO_ROOT }), "");
  state.setupStep = null; state.status = { version: "0.9.0" };
  assert.strictEqual(await toScreen({ start: NO_ROOT }), "");
  state.status = null;
  assert.strictEqual(await toScreen({ start: NO_ROOT }), "");
  console.log("watch-service: ok");
})().catch((e) => { console.error(e); process.exit(1); });
