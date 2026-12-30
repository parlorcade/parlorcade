// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// app/js/service.js and main.js with a pretend bus: the app asks for the
// service to be looked after whenever it comes to the screen, also after a failure.
"use strict";
const assert = require("assert"), fs = require("fs"), path = require("path"), vm = require("vm");

const NO_ROOT = { returnValue: false, needsRoot: true, errorText: "needs root (Homebrew Channel)" };
const YES = { returnValue: true };
const calls = [], shown = [];
let bridge;  // the last call's, to answer late
let answer = {};  // method: what the bus says, or null for no answer
function Bridge() {}
Bridge.prototype.call = function (uri) {
  const name = uri.split("/").pop();
  calls.push(name);
  bridge = this;
  const a = Array.isArray(answer[name]) ? answer[name].shift() : answer[name];
  if (a) setImmediate(() => this.onservicecallback(JSON.stringify(a)));
};
let timers = [];
const state = { status: { version: "1.0.0" } };
const box = {
  state, CONF: { version: "1.0.0", appId: "app" }, PalmServiceBridge: Bridge, console,
  setTimeout: (fn, ms) => { if (ms > 20000) timers.push(fn); else setImmediate(fn); },
  document: { hidden: false, addEventListener: (name, fn) => { shown.push(fn); } }, window: { addEventListener() {} },
  api: () => new Promise((ok) => { if (box.status) ok(box.status); }), launchError() {}, watchQueue() {}, $: () => ({ hidden: true })
};
vm.createContext(box);
for (const f of ["service.js", "main.js"]) vm.runInContext(fs.readFileSync(path.join(__dirname, "../app/js", f), "utf8"), box, { filename: f });
const start = box.start;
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

  // An answer after the two minutes, or once a removal has started, installs nothing.
  assert.strictEqual(await toScreen({ start: null, exec: YES, install: YES }), "start");
  let old = bridge;
  timers.forEach((fn) => fn());
  await settle();
  old.onservicecallback(JSON.stringify(NO_ROOT));
  await settle();
  assert.strictEqual(calls.join(" "), "start", "too late");
  for (const [when, last] of [["start", "start"], ["exec", "start exec"]]) {
    assert.strictEqual(await toScreen({ start: when === "start" ? null : NO_ROOT, exec: null, install: YES }), last);
    old = bridge;
    let stopped = false;
    box.stopInstalling().then(() => { stopped = true; });
    await settle();
    assert.ok(stopped, "nothing to wait for");
    old.onservicecallback(JSON.stringify(when === "start" ? NO_ROOT : YES));
    await settle();
    assert.strictEqual(calls.join(" "), last, "called off");
    assert.strictEqual(state.watchCall, false);
  }

  // An install that was already sent: the removal waits for its end.
  assert.strictEqual(await toScreen({ start: NO_ROOT, exec: YES, install: null }), "start exec install");
  old = bridge;
  let over = false, gaveUp = "";
  box.stopInstalling().then(() => { over = true; }, (e) => { gaveUp = e.message; });
  await settle();
  assert.ok(!over && !gaveUp);
  old.onservicecallback(JSON.stringify(YES));
  await settle();
  assert.ok(over);
  await toScreen({ start: NO_ROOT, exec: YES, install: null });
  old = bridge; timers = [];
  box.stopInstalling().catch((e) => { gaveUp = e.message; });
  timers.forEach((fn) => fn());
  await settle();
  assert.ok(/still being installed/.test(gaveUp), "or says it can't be removed yet");
  old.onservicecallback(JSON.stringify(YES));
  await settle();

  // Not next to an update or a removal, nor before the service has answered.
  state.setupStep = "removing";
  assert.strictEqual(await toScreen({ start: NO_ROOT }), "");
  state.setupStep = null; state.status = { version: "0.9.0" };
  assert.strictEqual(await toScreen({ start: NO_ROOT }), "");
  state.status = null;
  assert.strictEqual(await toScreen({ start: NO_ROOT }), "");

  // Opened while a removal goes on (webOS closed the app meanwhile): back to that, and nothing is installed.
  let screens = [];
  calls.length = 0;
  Object.assign(box, { setupScreen: () => screens.push("setup"), removing: () => screens.push("removing"),
    installService: () => screens.push("install"), showPair: () => screens.push("pair"), status: { version: "0.9.0", paired: false, removing: true } });
  start();
  await settle();
  assert.deepStrictEqual([screens, calls], [["setup", "removing"], []]);
  console.log("watch-service: ok");
})().catch((e) => { console.error(e); process.exit(1); });
