// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Install, setup and "This TV": getting the service running on the TV, through the
// Homebrew Channel.
"use strict";

// Luna calls from the app. Homebrew Channel's service is public, and its
// exec method runs a command as root: that's how the app installs its service.
var bridges = [];
function luna(uri, params) {
  return new Promise(function (ok, fail) {
    if (typeof PalmServiceBridge === "undefined") return fail(new Error("Not running on a webOS TV"));
    var b = new PalmServiceBridge();
    bridges.push(b);  // keep it alive until it answers
    b.onservicecallback = function (msg) {
      bridges.splice(bridges.indexOf(b), 1);
      var r;
      try { r = JSON.parse(msg); } catch (e) { return fail(e); }
      if (r.returnValue === false) {
        return fail(new Error(((r.stdoutString || "").trim().split("\n").pop()) || r.errorText || "call failed"));
      }
      ok(r);
    };
    b.call(uri, JSON.stringify(params || {}));
  });
}

function installService(update) {
  state.installTried = true;
  setupScreen();
  setupFrame(null, update ? "Updating Parlorcade on this TV" : "Installing Parlorcade on this TV",
    [el("p", "lead", "Setting up the background service through Homebrew Channel. This takes a few seconds.")], []);
  var sh = "/media/developer/apps/usr/palm/applications/" + CONF.appId + "/service/install.sh";
  luna("luna://org.webosbrew.hbchannel.service/exec", { command: "sh " + sh }).then(function (r) {
    var out = (r.stdoutString || "").trim().split("\n").pop();
    if (out.indexOf("ok") !== 0) throw new Error(out || (r.stderrString || "").trim() || "the installer said nothing");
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
