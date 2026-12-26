// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// The remote and gamepad: moving the focus, and Back.
"use strict";

// Spatial: move to the nearest focusable in the pressed direction, within the
// open layer (detail panel, pairing screen or main screen).

function focus(e) {
  if (!e) return;
  if ($("libnav").contains(e)) return focusInLib(e);
  e.focus();
  if (e === $("resume")) $("content").scrollTop = 0;  // the whole banner, not just the card
  else if (e.scrollIntoView) e.scrollIntoView({ block: "nearest" });
}

// The Library's long list moves a row at a time, with the next row in view and
// clear of the header and Console's dock (its padding). Left to itself the
// browser jumps half a screen whenever the focus passes the edge.
function focusInLib(e) {
  var list = $("libnav"), all = list.querySelectorAll(".f"), css = getComputedStyle(list);
  e.focus({ preventScroll: true });
  var box = list.getBoundingClientRect(), r = e.getBoundingClientRect(), next = r.height + 8;
  var above = r.top - next - (box.top + parseFloat(css.paddingTop));
  var below = r.bottom + next - (box.bottom - parseFloat(css.paddingBottom));
  if (e === all[0]) list.scrollTop = 0;  // with its heading
  else if (e === all[all.length - 1]) list.scrollTop = list.scrollHeight;
  else if (above < 0) list.scrollTop += above;
  else if (below > 0) list.scrollTop += below;
}

function layer() {
  if (!$("ach").hidden) return $("ach");
  if (!$("detail").hidden) return $("detail");
  if (!$("setup").hidden) return $("setup");
  if (!$("pair").hidden) return $("pair");
  return $("main");
}

function visible(e) {
  return e.offsetParent !== null && !e.hidden;
}

// Terminal has a sidebar, Shelf tabs on top and Console a dock at the bottom: all "rail".
function column(e) {
  return $("rail").contains(e) ? "rail" : $("libnav").contains(e) ? "lib" : $("alpha").contains(e) ? "alpha" : "content";
}

function openEntry(list) {
  return $(list).querySelector(".sel") || $(list).querySelector(".f");
}

function move(dir) {
  var cur = document.activeElement;
  if (state.sel && $("selbar").contains(cur)) return moveInBar(cur, dir);
  var all = Array.prototype.filter.call(layer().querySelectorAll(".f"), visible);
  if (!all.length) return;
  if (all.indexOf(cur) < 0) return focus(all[0]);
  // Up from the top row after a letter jump: load the games before it first.
  if (dir === "up" && cur.item && state.start > 0 && cur.item.idx - state.start < COLS) {
    var was = state.start;
    loadPrev().then(function () { if (state.start < was) move("up"); });
    return;
  }
  focus(dir === "up" || dir === "down" ? upOrDown(cur, dir, all) : sideways(cur, dir, all));
}

// The select bar sits outside the main screen: Left/Right along it, Up back
// to the game you were on.
function moveInBar(cur, dir) {
  var btns = Array.prototype.slice.call($("sel-actions").querySelectorAll(".btn")), i = btns.indexOf(cur);
  if (dir === "left") focus(btns[i - 1]);
  else if (dir === "right") focus(btns[i + 1]);
  else if (dir === "up") focus($("grid").contains(state.lastCard) ? state.lastCard : $("grid").querySelector(".card"));
}

function sideways(cur, dir, all) {
  var best = nearest(cur, dir, all), from = column(cur), into = best && column(best);
  // Left into the Library column or the sidebar lands on the open view's entry,
  // not whichever row happens to be level.
  if (dir === "left" && (from === "content" || from === "lib")) {
    if (into === "lib") return $("libnav").querySelector(".sel") || best;
    if (into === "rail") return $("rail").querySelector(".sel") || best;
  }
  return best;
}

function upOrDown(cur, dir, all) {
  var down = dir === "down", from = column(cur), best;
  // Shelf's banner is as wide as the screen, but its focus shows at the left.
  if (down && cur.id === "resume" && LOOK === "shelf") {
    best = $("unlocks").hidden ? $("grid").querySelector(".card") : $("unlock-row").firstChild;
    if (best) return best;
  }
  // Stay in the current column while there's more of it.
  var same = all.filter(function (e) { return column(e) === from; });
  if (same.length < 2) same = all;
  var game = function (e) { return e.item || e.id === "az"; };
  if (game(cur)) best = nearest(cur, dir, same.filter(game));  // before the search box
  best = best || nearest(cur, dir, same);
  // Into the games lands in their first row. A short one ends to the left of
  // the focus, and a game in the row below it would be nearer.
  if (down && best && game(best) && !game(cur)) best = firstRow(cur, same) || best;
  // Selecting: Down past the last row (or onto Console's dock) reaches the bar.
  if (down && state.sel && from === "content" && (!best || column(best) === "rail")) return openEntry("sel-actions");
  if (best) return best;
  // Up from the top of the emulator list goes to its buttons, not past every row.
  if (!down && cur.parentNode.className === "corelist") return $("s-actions").firstChild;
  // Off the end of a column, Shelf's tabs and Console's dock are next. Not by
  // position: once the page scrolls, the top row can sit under the tabs.
  if (LOOK === "terminal") return null;
  var toTabs = dir === (LOOK === "shelf" ? "up" : "down");
  if (from !== "rail") return toTabs ? openEntry("rail") : null;
  if (toTabs) return null;
  if (all.indexOf(state.lastContent) >= 0) return state.lastContent;  // where you were before
  if (down && all.indexOf($("resume")) >= 0) return $("resume");  // so wide that a card below counts as nearer
  return nearest(cur, dir, all.filter(function (e) { return column(e) !== "rail"; }));
}

// The nearest game in the first row below.
function firstRow(cur, all) {
  var top = function (e) { return e.getBoundingClientRect().top; };
  var bottom = cur.getBoundingClientRect().bottom - 1;
  var below = all.filter(function (e) { return e.item && top(e) >= bottom; });
  var first = Math.min.apply(null, below.map(top));
  return nearest(cur, "down", below.filter(function (e) { return top(e) < first + 2; }));
}

// The closest one that way, where being out of line counts 2.5 times as much.
function nearest(cur, dir, all) {
  var a = cur.getBoundingClientRect(), best = null, bestScore = Infinity;
  all.forEach(function (e) {
    if (e === cur) return;
    var b = e.getBoundingClientRect();
    var gap = { left: a.left - b.right, right: b.left - a.right, up: a.top - b.bottom, down: b.top - a.bottom }[dir];
    if (gap < -1) return;  // not wholly past this one
    var dx = Math.abs(b.left + b.width / 2 - a.left - a.width / 2), dy = Math.abs(b.top + b.height / 2 - a.top - a.height / 2);
    var score = dir === "left" || dir === "right" ? dx + dy * 2.5 : dy + dx * 2.5;
    if (score < bestScore) { bestScore = score; best = e; }
  });
  return best;
}

document.addEventListener("keydown", function (e) {
  var k = e.keyCode;
  var typing = document.activeElement && document.activeElement.tagName === "INPUT";
  if (typing && (k === KEY.left || k === KEY.right)) {
    // Left and Right move the cursor in a text box, and leave it once the
    // cursor is at that end (Left from the Library's search reaches "On this TV").
    var a = document.activeElement, at = a.selectionStart, end = a.value.length;
    if (at === null || (k === KEY.left ? at > 0 || a.selectionEnd > 0 : at < end)) return;
  }
  if (k === KEY.left) move("left");
  else if (k === KEY.right) move("right");
  else if (k === KEY.up) move("up");
  else if (k === KEY.down) move("down");
  else if ((k === 33 || k === 34) && !$("main").hidden && $("detail").hidden) stepLetter(k === 33 ? -1 : 1);
  else if (k === KEY.back || k === 27 || (k === 8 && !typing)) {
    if (!$("ach").hidden) closeAch();
    else if (!$("detail").hidden) closeDetail();
    else if (state.sel && !$("selbar").contains(document.activeElement)) focus($("sel-actions").querySelector(".btn"));
    else if (state.sel) endSelect();  // Back from the bar: done selecting
    else if (!$("setup").hidden) { if (!setupBack()) return; }
    else if ($("main").hidden) return;
    else if (!$("libnav").hidden && !$("libnav").contains(document.activeElement) &&
             !$("rail").contains(document.activeElement)) focus(openEntry("libnav"));
    else if (!$("rail").contains(document.activeElement)) focus(openEntry("rail"));
    else return; // at the sidebar: let webOS handle Back
  } else return;
  e.preventDefault();
});
