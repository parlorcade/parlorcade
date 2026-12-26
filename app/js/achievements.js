// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// A game's achievements.
"use strict";

var TROPHY = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h12v2h3v3a4 4 0 0 1-4 4h-.3A5 5 0 0 1 13 15v3h3v3H8v-3h3v-3a5 5 0 0 1-3.7-3H7a4 4 0 0 1-4-4V5h3V3zm12 4v3a2 2 0 0 0 1-2V7h-1zM5 7v1a2 2 0 0 0 1 2V7H5z"/></svg>';

function achHead(a) {
  return a.earned + " / " + a.total + "  ·  " + a.earned_points + " / " + a.points + " points";
}

function achBar(a) {
  var bar = el("div", "bar"), i = el("i");
  i.style.width = Math.round(100 * a.earned / Math.max(1, a.total)) + "%";
  bar.appendChild(i);
  return bar;
}

function badgeImg(x) {
  var i = el("img"); i.alt = ""; i.loading = "lazy";
  i.src = img(x.earned ? x.badge : x.badge_lock || x.badge);
  if (!x.earned) i.className = "locked";
  return i;
}

// A strip on the game page: progress plus the first badges, earned ones first.
// It replaces the screenshots, and OK opens the full list.
function renderAchStrip(a) {
  var box = $("d-ach");
  if (!a) return;
  $("d-shots").hidden = true;
  box.innerHTML = "";
  var head = el("div", "ach-head");
  head.innerHTML = TROPHY;
  head.appendChild(el("span", "", "ACHIEVEMENTS"));
  head.appendChild(el("b", "", achHead(a)));
  box.appendChild(head);
  box.appendChild(achBar(a));
  var row = el("div", "ach-badges");
  a.items.filter(function (x) { return x.earned; }).concat(a.items.filter(function (x) { return !x.earned; }))
    .slice(0, 11).forEach(function (x) { row.appendChild(badgeImg(x)); });
  box.appendChild(row);
  box.hidden = false;
  box.onclick = function () { openAch(a); };
}

function openAch(a) {
  var r = state.detail, list = $("ach-list");
  $("ach-name").textContent = r ? r.name : "";
  $("ach-sum").textContent = achHead(a);
  var bar = $("ach-bar"); bar.innerHTML = ""; bar.appendChild(achBar(a).firstChild);
  $("ach-note").textContent = (a.signed_in ? "" : "Sign in on This TV → Achievements to earn these. ") +
    "Progress is your RomM account’s" + (a.updated ? ", last unlock " + a.updated.slice(0, 10) : "") + ".";
  list.innerHTML = "";
  a.items.forEach(function (x) {
    var b = el("button", "ach-row f" + (x.earned ? " got" : ""));
    b.appendChild(badgeImg(x));
    var t = el("div", "ach-text");
    t.appendChild(el("strong", "", x.title || ""));
    t.appendChild(el("span", "", x.description || ""));
    b.appendChild(t);
    b.appendChild(el("em", "", (x.earned ? x.earned.slice(0, 10) + "  ·  " : "") + x.points + " pts"));
    list.appendChild(b);
  });
  $("ach").hidden = false;
  list.scrollTop = 0;
  focus(list.firstChild);
}

function closeAch() {
  $("ach").hidden = true;
  focus($("d-ach"));
}
