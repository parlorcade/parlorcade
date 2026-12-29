// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Install, setup and "This TV": getting the service running on the TV, through
// Parlorcade's own service on webOS's bus (lgservice/).
"use strict";

// Luna calls from the app: to webOS, the Homebrew Channel and our own service.
var bridges = [];
function luna(uri, params) {
  return new Promise(function (ok, fail) {
    if (typeof PalmServiceBridge === "undefined") return fail(new Error("Not running on a webOS TV"));
    var b = new PalmServiceBridge();
    bridges.push(b);  // keep it alive until it answers
    b.onservicecallback = function (msg) {
      bridges.splice(bridges.indexOf(b), 1);
      var r;
      try { r = JSON.parse(msg); } catch (x) { return fail(x); }
      if (r.returnValue === false) {
        var e = new Error((r.stdoutString || "").trim().split("\n").pop() || r.errorText || "call failed");
        e.data = r;
        return fail(e);
      }
      ok(r);
    };
    b.call(uri, JSON.stringify(params || {}));
  });
}

var OURS = "luna://" + CONF.appId + ".service/";

// Our service starts without root. The Homebrew Channel gives it that, once
// after every install or update of the app.
function giveRoot() {
  return luna("luna://org.webosbrew.hbchannel.service/exec", {
    command: "/media/developer/apps/usr/palm/services/org.webosbrew.hbchannel.service/elevate-service " + CONF.appId + ".service"
  }).catch(function (e) {  // its last line says why, after the whole command
    throw new Error("needs root (Homebrew Channel): " + e.message.trim().split("\n").pop());
  });
}
function wait(ms) { return new Promise(function (ok) { setTimeout(ok, ms); }); }

// One attempt at a time gets to install. A call to webOS can't be taken back, so
// an answer that comes after a newer attempt, two minutes or the start of a
// removal must not lead to an install: that would switch the service on again.
var attempt = 0;
var installSent = Promise.resolve();  // over once the last one sent is answered
function inTime(run) {
  var mine = ++attempt;
  var current = function () { if (mine !== attempt) throw new Error("called off"); };
  return Promise.race([run(current), wait(120000).then(function () {
    if (mine === attempt) attempt++;
    throw new Error("The TV didn't answer in two minutes.");
  })]);
}
function sendInstall() {
  var call = luna(OURS + "install");
  installSent = call.catch(function () {});
  return call;
}
function installAsRoot(current) {
  current();
  return giveRoot().then(function () { return wait(1000); })  // the one without root needs a moment to end
    .then(function () { current(); return sendInstall(); });
}
function runInstaller(current) {
  return sendInstall().catch(function (e) {
    if (!e.data || !e.data.needsRoot) throw e;
    return installAsRoot(current);
  });
}
// Before a removal: nothing new is installed, and what was already sent is over.
function stopInstalling() {
  attempt++;
  return Promise.race([installSent, wait(30000).then(function () {
    throw new Error("Parlorcade is still being installed. Try again in a moment.");
  })]);
}

// The Python service runs on if webOS ends the one that looks after it. Calling
// that brings it back, so this is done whenever the app comes to the screen.
function watchService() {
  // Not next to an install or a removal: this could undo it.
  if (state.watchCall || !state.status || state.status.version !== CONF.version || state.setupStep === "removing") return;
  state.watchCall = true;
  return inTime(function (current) {
    return luna(OURS + "start").catch(function (e) {
      // This version was installed over itself: that takes root away, and the service is no older than the app.
      if (e.data && e.data.needsRoot) return installAsRoot(current);
      throw e;
    });
  }).then(function () { state.watchProblem = ""; }, function (e) {
    state.watchProblem = e.message;  // for This TV and Report this TV: games still work
  }).then(function () { state.watchCall = false; });
}

function installService(update) {
  state.installTried = true;
  setupScreen();
  setupFrame(null, update ? "Updating Parlorcade on this TV" : "Installing Parlorcade on this TV",
    [el("p", "lead", "Setting up the background service through Homebrew Channel. This takes a few seconds.")], []);
  inTime(runInstaller).then(function () {
    setTimeout(start, 1500);
  }).catch(function (e) {
    // Another install may have finished meanwhile: use the service if it's up.
    return api("/status").then(function (s) {
      if (s.version === CONF.version) return start();
      throw e;
    }, function () { throw e; });
  }).catch(function (e) {
    setupFrame(null, "Parlorcade couldn't set itself up", [
      el("p", "lead", e.message.replace(/^error: /, "")),
      el("p", "", "Parlorcade needs a rooted LG TV, with a Homebrew Channel whose settings show root status ok.")],
      [button("Try again", "primary", function () { state.installTried = false; start(); }),
       button("Report this TV", "", function () { reportWithoutService(e.message); })]);
  });
}
