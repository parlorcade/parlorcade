// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Looks and colors: the layouts, the color themes, and the screen to pick them.
"use strict";

// Looks: three styles for the same app, picked under This TV → Look and kept
// on this TV. The first is the default.
var LOOKS = [
  ["shelf", "Shelf", "Tabs across the top, a large banner for the game you played last."],
  ["terminal", "Terminal", "Monospace type, an icon sidebar, Resume beside your latest unlocks."],
  ["console", "Console", "Square tiles in a row, the focused game behind them, a dock at the bottom."]
];
var LOOK = LOOKS[0][0];
function lookName(k) { return (LOOKS.filter(function (l) { return l[0] === k; })[0] || LOOKS[0])[1]; }
function applyLook(k) {
  if (!LOOKS.some(function (l) { return l[0] === k; })) k = LOOKS[0][0];
  LOOK = k;
  LOOKS.forEach(function (l) { document.body.classList.toggle("look-" + l[0], l[0] === k); });
  try { localStorage.setItem("parlorcade-look", k); } catch (e) {}
  if (k !== "console") $("ambient").hidden = true;
  applyColors(storedColors(k));
}

// Colors: a theme (body.theme-*, in css/colors.css) on top of any look. Each look
// remembers its own (localStorage parlorcade-colours-<look>); "auto"
// is the look's own colors (LOOK_THEME).
var THEMES = [
  ["parlorcade", "Parlorcade", ["#140a24", "#ff3ea5", "#2de2e6", "#ffd23f"]],
  ["green", "Phosphor green", ["#070a08", "#39ff5c", "#7dffa0", "#e6efe8"]],
  ["amber", "Amber", ["#0d0904", "#ffb000", "#ffc04d", "#ffe2b0"]],
  ["sunset", "Sunset", ["#1b0f1f", "#ff7a3d", "#ff3e8a", "#ffd23f"]],
  ["midnight", "Midnight", ["#0d1220", "#7fd3ff", "#3ddc84", "#eef2fb"]],
  ["graphite", "Graphite", ["#0b0d10", "#3ddc84", "#b8bec6", "#f2f4f6"]],
  ["pocket", "Pocket", ["#0f1f0f", "#9bbc0f", "#306230", "#e0f8d0"]]
];
// Each layout's own colors: three different families, so switching layout
// visibly changes the feel until someone picks colors of their own.
var LOOK_THEME = { terminal: "green", shelf: "parlorcade", console: "midnight" };
var COLORS = "auto";
function themeName(k) {
  if (k === "auto") return "Match the look (" + themeName(LOOK_THEME[LOOK]) + ")";
  return (THEMES.filter(function (t) { return t[0] === k; })[0] || THEMES[1])[1];
}
function applyColors(k) {
  if (k !== "auto" && !THEMES.some(function (t) { return t[0] === k; })) k = "auto";
  COLORS = k;
  var on = k === "auto" ? LOOK_THEME[LOOK] : k;
  THEMES.forEach(function (t) { document.body.classList.toggle("theme-" + t[0], t[0] === on); });
  try { localStorage.setItem("parlorcade-colours-" + LOOK, k); } catch (e) {}
}
function storedColors(look) {
  try { return localStorage.getItem("parlorcade-colours-" + look) || "auto"; } catch (e) { return "auto"; }
}

// body.scrolled: the content has moved up under the header (see header::before).
$("content").addEventListener("scroll", function () {
  document.body.classList.toggle("scrolled", $("content").scrollTop > 8);
});
// The Library's list of systems scrolls by itself, so it fades the same way.
$("libnav").addEventListener("scroll", function () {
  document.body.classList.toggle("lib-scrolled", $("libnav").scrollTop > 8);
});
try { applyLook(localStorage.getItem("parlorcade-look")); } catch (e) { applyLook(); }

// Look: the layout (LOOKS) and the colors (THEMES) on one screen. Any colors
// go with any layout. A pick applies at once and the screen redraws around it,
// keeping focus on what was picked.
function stepLook(keep) {
  var layouts = el("div", "looks layouts");
  LOOKS.forEach(function (l) {
    var b = el("button", "look f" + (l[0] === LOOK ? " on" : ""));
    b.dataset.pick = "look-" + l[0];
    b.appendChild(el("strong", "", l[1] + (l[0] === LOOK ? "  ✓" : "")));
    b.appendChild(el("span", "", l[2]));
    b.addEventListener("click", function () { applyLook(l[0]); redrawHome(); stepLook(b.dataset.pick); });
    layouts.appendChild(b);
  });
  var own = (THEMES.filter(function (x) { return x[0] === LOOK_THEME[LOOK]; })[0] || THEMES[1]);
  var themes = el("div", "looks themes");
  [["auto", "Layout’s own", own[2]]].concat(THEMES).forEach(function (t) {
    var b = el("button", "look theme f" + (t[0] === COLORS ? " on" : ""));
    b.dataset.pick = "colors-" + t[0];
    var sw = el("span", "swatches");
    t[2].forEach(function (c) { var i = el("i"); i.style.background = c; sw.appendChild(i); });
    b.appendChild(sw);
    b.appendChild(el("strong", "", t[1] + (t[0] === COLORS ? "  ✓" : "")));
    b.addEventListener("click", function () { applyColors(t[0]); stepLook(b.dataset.pick); });
    themes.appendChild(b);
  });
  setupFrame(null, "Look", [
    el("p", "eyebrow", "Layout"), layouts,
    el("p", "eyebrow", "Colors"), themes,
    el("p", "small", "Each layout keeps its own colors. Changes apply right away; each TV keeps its own.")
  ], [button("Done", "primary", function () { showSetup("status"); })]);
  // showSetup passes its setup info in; only a string is a pick to keep.
  if (typeof keep !== "string") keep = "look-" + LOOK;
  focus($("s-body").querySelector('[data-pick="' + keep + '"]'));
}
