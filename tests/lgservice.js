// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// lgservice/service.js with a pretend bus, installer and Python service.
"use strict";
var assert = require("assert"), fs = require("fs"), os = require("os"), path = require("path"), Module = require("module");

var T = fs.mkdtempSync(path.join(os.tmpdir(), "lgservice-"));
var FILES = path.join(T, "apps/io.github.parlorcade.webos/service"), BASE = path.join(T, "base");
fs.mkdirSync(FILES, { recursive: true });
fs.mkdirSync(BASE);
Object.assign(process.env, { PARLORCADE_APPS: path.join(T, "apps"), PARLORCADE_BASE: BASE, PARLORCADE_SECOND: "20" });

function write(name, text) { fs.writeFileSync(path.join(FILES, name), "#!/bin/sh\n" + text); }
function runs() { try { return fs.readFileSync(path.join(T, "runs"), "utf8").trim().split("\n"); } catch (e) { return []; } }
function wait(ms) { return new Promise(function (ok) { setTimeout(ok, ms); }); }
function until(what, fn) {
  var end = Date.now() + 8000;
  return (function again() {
    if (fn()) return Promise.resolve();
    if (Date.now() > end) throw new Error("waited for: " + what);
    return wait(20).then(again);
  })();
}

var methods = {}, uid = 0, exits = 0, realExit = process.exit;
process.getuid = function () { return uid; };
function Service(id) { assert.strictEqual(id, "io.github.parlorcade.webos.service"); }
Service.prototype = {
  activityManager: { create: function () {} },
  register: function (name, fn) { methods[name] = fn; }
};
var load = Module._load;
Module._load = function (name) { return name === "webos-service" ? Service : load.apply(this, arguments); };
console.log = function () {};
function call(name, sender) {
  return new Promise(function (ok) {
    methods[name]({ payload: { command: "touch " + T + "/pwned" }, sender: sender === undefined ? "io.github.parlorcade.webos" : sender, respond: ok });
  });
}
function kill() { process.kill(Number(runs().pop())); }

write("run.sh", "echo $$ >> " + T + "/runs\nenv > " + T + "/env\nexec sleep 60\n");
process.env.LD_PRELOAD_TEST = "x";

// It was ended while the Python service ran on, which it didn't start itself.
async function again() {
  var cp = require("child_process"), old = cp.spawn("sleep", ["60"]), gone = false, read = fs.readFileSync;
  old.on("exit", function () { gone = true; });
  fs.readFileSync = function (name) {  // /proc, also where there is none
    if (name !== "/proc/" + old.pid + "/cmdline") return read.apply(fs, arguments);
    if (gone) throw new Error("no such process");
    return "python3 parlorcade.py serve";
  };
  fs.writeFileSync(BASE + "/service.lock", String(old.pid));
  fs.writeFileSync(BASE + "/parlorcade.py", "");
  fs.writeFileSync(BASE + "/disabled", "");
  require("../lgservice/service.js");
  await call("about");
  await wait(300);
  fs.unlinkSync(BASE + "/disabled");
  await wait(300);
  assert.deepStrictEqual(runs(), [], "one is running already");
  old.kill();
  await until("the service again", function () { return runs().length === 1; });
  // Switched off, a new one leaves it off.
  fs.writeFileSync(BASE + "/disabled", "");
  kill();
  await wait(1300);
  assert.strictEqual(runs().length, 1);
  fs.rmSync(T, { recursive: true });
}

if (process.argv[2] === "again") {
  again().then(function () { process.exit(0); }, function (e) { console.error(e); process.exit(1); });
} else (async function () {
  require("../lgservice/service.js");
  assert.deepStrictEqual(Object.keys(methods).sort(), ["about", "install", "start"]);

  // Without root it says so, and ends to be started again.
  uid = 1000;
  process.exit = function () { exits++; };
  for (var name of ["install", "start"]) {
    var r = await call(name);
    assert.ok(r.returnValue === false && r.needsRoot === true, name);
  }
  assert.strictEqual((await call("about")).root, false);
  await until("two exits", function () { return exits === 2; });
  process.exit = realExit;
  uid = 0;

  // Nothing installed yet: nothing starts.
  assert.deepStrictEqual(await call("start"), { returnValue: true, started: false });

  // What the installer says is what the app hears.
  write("install.sh", "echo 'error: this TV is too old'\nexit 1\n");
  assert.deepStrictEqual(await call("install"), { returnValue: false, errorText: "error: this TV is too old" });
  write("install.sh", "exit 0\n");
  assert.strictEqual((await call("install")).errorText, "the installer said nothing");
  await wait(150);
  assert.deepStrictEqual(runs(), [], "a failed install starts nothing");

  // Only Parlorcade's own app can have it installed, or switched back on.
  write("install.sh", "touch " + T + "/installed\necho ok 1\n");
  for (var other of ["org.example.app", "io.github.parlorcade.webos.preview", ""]) {
    assert.ok(/only Parlorcade's own app/.test((await call("install", other)).errorText), other);
  }
  assert.ok(!fs.existsSync(T + "/installed"));

  // Two calls at once: one installer, one service, started when it says so.
  write("install.sh", "echo i >> " + T + "/installs\necho start\nsleep 0.3\ntouch " + BASE + "/parlorcade.py\necho ok 1\n");
  var both = await Promise.all([call("install"), call("install")]);
  both.forEach(function (b) { assert.deepStrictEqual(b, { returnValue: true, message: "ok 1" }); });
  assert.strictEqual(fs.readFileSync(T + "/installs", "utf8"), "i\n");
  await until("the service", function () { return runs().length === 1; });
  assert.ok(!/LD_PRELOAD/.test(fs.readFileSync(T + "/env", "utf8")), "with clean surroundings");

  // It's started again when it ends, a little later each time, and never twice.
  await call("start");
  await wait(300);
  assert.strictEqual(runs().length, 1, "it's running already");
  kill();
  var at = Date.now();
  await until("a second start", function () { return runs().length === 2; });
  assert.ok(Date.now() - at >= 180, "not at once");
  kill();
  at = Date.now();
  await until("a third start", function () { return runs().length === 3; });
  assert.ok(Date.now() - at >= 380, "and then later still");

  // Switched off (uninstall.sh), it stays off, also when the TV starts.
  fs.writeFileSync(BASE + "/disabled", "");
  kill();
  await wait(1300);
  assert.strictEqual((await call("start")).started, false);
  await wait(200);
  assert.strictEqual(runs().length, 3);
  // Once the app is gone, it goes too: webOS 8 leaves it running.
  exits = 0;
  process.exit = function () { exits++; };
  fs.unlinkSync(FILES + "/run.sh");
  await until("it to end", function () { return exits > 0; });
  process.exit = realExit;
  assert.ok(!fs.existsSync(T + "/pwned"), "what a caller sends is never run");
  fs.rmSync(T, { recursive: true });
  require("child_process").execFileSync(process.execPath, [__filename, "again"], { stdio: "inherit" });
  process.stdout.write("lgservice: ok\n");
  process.exit(0);
})().catch(function (e) { console.error(e); process.exit(1); });
