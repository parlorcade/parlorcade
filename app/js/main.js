// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Starting up: the first screen, coming back from a game, and games that didn't start.
"use strict";

function start() {
  api("/status").then(function (s) {
    state.status = s;
    // The app was closed during a removal: go on showing that. Anything else would end in installing it again.
    if (s.removing) { setupScreen(); return removing(); }
    // A packaged app carries its service: install or update it to match.
    if (CONF.version !== "dev" && s.version !== CONF.version && !state.installTried) return installService(true);
    chips(s);
    if (CONF.version !== "dev") watchService();
    if (s.name) $("device").textContent = s.name.toUpperCase();
    if (!s.setup_done) return showSetup();
    if (!s.server) return showSetup("server");
    if (s.paired) return s.saves ? askSaves(s.saves, start) : showMain();
    showPair(s);
  }).catch(function () {
    if (CONF.version !== "dev" && !state.installTried) return installService(false);
    $("main").hidden = true;
    $("setup").hidden = true;
    $("pair").hidden = false;
    $("pair-code").textContent = "····";
    $("pair-url").textContent = "";
    $("pair-qr").innerHTML = ""; $("pair-qr").url = "";
    $("pair-note").textContent = "The Parlorcade service isn't answering. Retrying…";
    setTimeout(start, 5000);
  });
}

function showMain() {
  if (!$("main").hidden) return;
  $("pair").hidden = true;
  $("setup").hidden = true;
  $("main").hidden = false;
  Promise.all([api("/platforms"), api("/collections").catch(function () { return []; })]).then(function (r) {
    state.platforms = r[0];
    state.collections = r[1];
    renderRail();
    openView({ kind: "installed" });
    justUnlocked();  // webOS may have closed the app while the game ran
  }).catch(function (e) { toast("Couldn't reach RomM: " + e.message); setTimeout(showMainRetry, 5000); });
}
function showMainRetry() { $("main").hidden = true; showMain(); }

// Coming back from RetroArch: refresh what's installed.
document.addEventListener("visibilitychange", function () {
  if (document.hidden) return;
  if (CONF.version !== "dev") watchService();
  if (state.view && state.view.kind === "installed" && $("detail").hidden) {
    state.focusRecent = true;  // back from a game: start on it
    openView({ kind: "installed" });
  }
  launchError();
  justUnlocked();
  watchQueue();
});

// What the last game earned: say so, and update its page if that's open.
function justUnlocked() {
  api("/just-unlocked").then(function (r) {
    var t = r.titles, n = t.length;
    if (!n) return;
    toast((n === 1 ? "Achievement" : n + " achievements") + " unlocked: " + t.slice(0, 2).join(", ") +
          (n === 3 ? ", " + t[2] : n > 3 ? " and " + (n - 2) + " more" : ""), 8000);
    var open = state.opened;
    if ($("detail").hidden || !state.detail) return;
    return api("/rom/" + state.detail.id).then(function (g) {
      if (state.opened !== open || $("detail").hidden) return;
      state.detail.achievements = g.achievements;
      renderAchStrip(g.achievements);
    });
  }).catch(function () {});
}

// A game that didn't start: say why, on its page if it's open, else in a toast.
function launchError() {
  api("/launch-error").then(function (r) {
    var e = r && r.error;
    if (!e) return;
    var msg = (e.game || "The game") + " didn’t start. " + e.why +
              (e.detail && e.detail.length ? " RetroArch said: " + e.detail.join(" · ") : "");
    if (!$("detail").hidden) $("d-msg").textContent = msg;
    else toast(msg, 12000);
  }).catch(function () {});
}

if (!window.TOO_OLD) start();  // old.js says so instead
