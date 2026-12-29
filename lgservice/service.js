// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Parlorcade's service on webOS's own service bus. It installs, starts and looks
// after the Python service, which does the work (service/ in the repository).
//
//   install   copy the Python service into place and start it (only for the TV app)
//   start     start it, unless it was switched off (the boot script calls this)
//   about     what this TV is, for a report when the install fails
//
// Any app on the TV can call these, so none takes a parameter or runs anything
// but the files that came with Parlorcade. install also switches Parlorcade back
// on, so it only answers Parlorcade's own app. install and start need root,
// which the Homebrew Channel gives this service (its elevate-service).
"use strict";

var cp = require("child_process"), fs = require("fs"), path = require("path");

var ID = require("./package.json").name;            // <app id>.service
var APP = ID.replace(/\.service$/, "");
var FILES = path.join(process.env.PARLORCADE_APPS || "/media/developer/apps/usr/palm/applications", APP, "service");
var BASE = process.env.PARLORCADE_BASE || (/\.preview\.service$/.test(ID) ? "/var/lib/parlorcade-preview" : "/var/lib/parlorcade");
var SECOND = Number(process.env.PARLORCADE_SECOND) || 1000;  // shorter in the tests
// Not this service's own surroundings: webOS preloads a library of its own into it.
var ENV = { PATH: "/usr/sbin:/usr/bin:/sbin:/bin", HOME: "/home/root", LANG: "C.UTF-8" };

var python = null;      // the one started here
var started = 0;        // when
var pause = 5;          // seconds before starting it again
var next = 0;           // not before this time
var watching = false;   // it's meant to be running
var waiting = null;     // who asked for the install that's under way

function log(text) { console.log(new Date().toISOString() + " " + text); }

function isRoot() { return process.getuid() === 0; }

// Removed, or switched off by uninstall.sh.
function isOff() {
  return !fs.existsSync(path.join(BASE, "parlorcade.py")) || fs.existsSync(path.join(BASE, "disabled"));
}

// One may be running that this service didn't start: before an update, webOS
// ends this service but not that.
function isRunning() {
  if (python) return true;
  try {
    var pid = fs.readFileSync(path.join(BASE, "service.lock"), "utf8").trim();
    return /^\d+$/.test(pid) && fs.readFileSync("/proc/" + pid + "/cmdline", "utf8").indexOf("parlorcade.py") >= 0;
  } catch (e) { return false; }
}

// In a session of its own, so it outlives this service: when the app is
// uninstalled, webOS ends this one at once, and the Python one puts RetroArch back.
function startPython() {
  var child = cp.spawn("/bin/sh", [path.join(FILES, "run.sh")], { detached: true, stdio: "ignore", env: ENV });
  python = child;
  started = Date.now();
  function ended(why) {
    if (python !== child) return;
    python = null;
    pause = Date.now() - started > 60 * SECOND ? 5 : Math.min(pause * 2, 300);
    next = Date.now() + pause * SECOND;
    log("the service ended (" + why + ")");
  }
  child.on("error", function (e) { ended(e.message); });
  child.on("exit", function (code, signal) { ended(signal || code); });
  child.unref();
}

function look() {
  if (waiting) return;
  // The app was uninstalled. Some webOS versions leave this running then.
  if (!isRunning() && !fs.existsSync(path.join(FILES, "run.sh"))) process.exit(0);
  if (isOff()) { watching = false; return; }
  // This service was ended and started again, and the Python one ran on.
  if (!watching && isRoot() && isRunning()) watch();
  if (!watching) return;
  if (!isRunning() && Date.now() >= next) startPython();
}

function watch() {
  watching = true;
  pause = 5;
  next = 0;
}

// done(ok, the installer's last line). install.sh says "start" once the files are in place.
function install(done) {
  if (waiting) { waiting.push(done); return; }
  waiting = [done];
  var out = "", asked = false, over = false;
  var sh = cp.spawn("/bin/sh", [path.join(FILES, "install.sh")], { stdio: ["ignore", "pipe", "pipe"], env: ENV });
  function finish(problem) {
    if (over) return;
    over = true;
    var all = waiting, line = out.trim().split("\n").pop();
    var ok = !problem && line.indexOf("ok ") === 0;
    waiting = null;
    if (ok) watch();
    all.forEach(function (tell) { tell(ok, ok ? line : problem || line || "the installer said nothing"); });
  }
  function heard(data) {
    out += data;
    if (asked || !/^start$/m.test(out)) return;
    asked = true;
    if (!python) startPython();
    else python.once("exit", startPython);  // the old one is on its way out
  }
  sh.stdout.on("data", heard);
  sh.stderr.on("data", function (data) { log("install: " + data); });
  sh.on("error", function (e) { finish(e.message); });
  sh.on("close", function () { finish(); });
}

function about(done) {
  cp.execFile("/bin/sh", ["-c", "grep -m1 'CPU part' /proc/cpuinfo; uname -rm; grep MemTotal /proc/meminfo; python3 -V 2>&1 || echo no python3"],
    { env: ENV, timeout: 10 * SECOND }, function (e, out) { done(String(out || "")); });
}

function serve(Service) {
  var service = new Service(ID);
  service.activityManager.create("parlorcade", function () {});  // or webOS ends it when nobody calls

  function asRoot(name, run) {
    service.register(name, function (message) {
      if (isRoot()) return run(message);
      // Without root it can only say so. It ends, to be started again with it.
      message.respond({ returnValue: false, needsRoot: true, errorText: "needs root (Homebrew Channel)" });
      setTimeout(function () { process.exit(0); }, 300);
    });
  }
  asRoot("install", function (message) {
    // webOS says who calls, not the caller.
    if (message.sender !== APP) {
      return message.respond({ returnValue: false, errorText: "only Parlorcade's own app can call this, not " + (message.sender || "an unnamed caller") });
    }
    install(function (ok, line) {
      message.respond(ok ? { returnValue: true, message: line } : { returnValue: false, errorText: line });
    });
  });
  asRoot("start", function (message) {
    var off = isOff();
    if (!off) { watch(); look(); }
    message.respond({ returnValue: true, started: !off });
  });
  service.register("about", function (message) {
    about(function (text) { message.respond({ returnValue: true, root: isRoot(), text: text }); });
  });
  setInterval(look, 5 * SECOND);  // also what keeps Node running
}

serve(require("webos-service"));
