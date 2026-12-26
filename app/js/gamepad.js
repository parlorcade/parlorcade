// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// A controller's shortcuts: L1/R1 for the next section, L2/R2 for the next letter.
"use strict";

// webOS turns the d-pad, A and B into the remote's keys (remote.js). The other
// buttons only show up here, and have to be looked at: there's no event for them.
// Nor can this wait for "gamepadconnected": in an app that was just opened, webOS
// doesn't send it until something has asked for the controllers.
// Not Select (8): webOS opens LG's game screen on it, whatever app is in front.
var PAD = { 4: "l1", 5: "r1", 6: "l2", 7: "r2" };  // in the browser's "standard" layout
var padDown = {}, padFrom = 0;

function readPads() {
  if (document.hidden) return;
  var pads = navigator.getGamepads();
  // Not under the TV's own menus, nor what's still held on the way back from a game.
  var listen = document.hasFocus() && Date.now() > padFrom;
  for (var i = 0; i < pads.length; i++) {
    if (!pads[i] || pads[i].mapping !== "standard") continue;
    for (var n in PAD) {
      var b = pads[i].buttons[n], down = !!b && b.pressed, was = padDown[i + ":" + n];
      padDown[i + ":" + n] = down;
      if (down && !was && listen) padPressed(PAD[n]);
    }
  }
}

function padPressed(name) {
  if (name === "l1" || name === "r1") return stepSection(name === "l1" ? -1 : 1);
  if (!$("main").hidden && layer() === $("main")) stepLetter(name === "l2" ? -1 : 1);
}

// Home, Library, Online, This TV, and round again. Not from a game's page,
// during setup, or with games picked.
function stepSection(dir) {
  var tv = !$("setup").hidden && state.setupStep === "status";
  if (state.sel || (!tv && ($("main").hidden || layer() !== $("main")))) return;
  if (tv) closeStatus();
  var tabs = Array.prototype.slice.call($("rail").querySelectorAll(".side"));
  var at = tv ? tabs.length - 1 : tabs.indexOf($("rail").querySelector(".sel"));
  var next = tabs[(at + dir + tabs.length) % tabs.length];
  if (!next) return;
  focus(next);
  next.click();
}

if (navigator.getGamepads) setInterval(readPads, 50);
document.addEventListener("visibilitychange", function () { padFrom = Date.now() + 500; });
