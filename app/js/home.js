// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Home: the last game played, the latest achievements, and the games on the TV.
"use strict";

// Home: a Resume card for the last game played (RetroArch's history) and the
// latest achievement unlocks beside it; the games on the TV follow below.
function loadHome() {
  var v = state.view;
  $("hero").hidden = true; $("games-head").hidden = v.kind !== "installed";
  state.resume = null; state.heroItem = null; state.recentDone = false; state.homeLoaded = false; state.heroWant = null;
  if (v.kind !== "installed") return;
  loadUnlocks(v, true);
  api("/recent?limit=1").then(function (res) {
    var it = res.items[0];
    if (state.view !== v) return;
    if (!it || !it.id) { state.recentDone = true; previewHero(v); return; }
    return api("/rom/" + it.id).then(function (r) {
      if (state.view !== v) return;
      state.recentDone = true;
      state.resume = r;
      drawResume();
      if (state.focusRecent) { state.focusRecent = false; focus($("resume")); }
      var on = document.activeElement;  // already on a game while this loaded
      if (on && on.item && on.item.id && $("grid").contains(on)) heroShow(on.item);
    });
  }).catch(function () { if (state.view === v) { state.recentDone = true; previewHero(v); } });
}

// The banner with the last game played.
function drawResume() {
  var r = state.resume;
  state.heroItem = null;
  heroPics(r.screenshots && r.screenshots[0], r.big || r.cover);
  $("r-eyebrow").textContent = "RESUME · " + shortName(r.platform || "").toUpperCase();
  $("r-name").textContent = titleText(r.name);
  var meta = [];
  var played = playedText(r);
  if (played) meta.push(played);
  if (r.achievements) meta.push(r.achievements.earned + " of " + r.achievements.total + " achievements");
  $("r-meta").textContent = meta.join("  ·  ");
  $("hero").hidden = false;
}

// A wide screenshot. Without one, the box art: blurred across the banner, and
// sharp in front of it.
function heroPics(shot, cover) {
  $("resume").classList.toggle("no-shot", !shot);
  [[$("r-shot"), shot || cover], [$("r-cover"), cover || shot]].forEach(function (p) {
    var src = img(p[1]);
    if (src && p[0].getAttribute("src") !== src) p[0].src = src;
    p[0].hidden = !src;
  });
}

// The banner follows the focus: the game selected below, or the last one played.
function heroShow(it) {
  var want = state.heroWant = it, last = state.resume && it.id === state.resume.id;
  if (last && !state.heroItem) return;
  var draw = function () {
    if (state.heroWant !== want) return;  // moved on, or drawn already
    state.heroWant = null;
    if (last) drawResume(); else heroGame(it);
  };
  if (LOOK === "console" || last || !it.shot) return draw();
  // The name and the picture change together: wait for the picture, not for long.
  var pic = new Image();
  pic.onload = draw;
  pic.onerror = function () { it.shot = null; draw(); };
  pic.src = img(it.shot);
  setTimeout(draw, 800);
}

// The games on the TV: a row of the last played or installed, then the rest from
// A to Z, or Z to A (kept on this TV) with the button between the two.
var RECENT = { shelf: 8, terminal: 6, console: 8 };  // a row of each layout
try { state.zToA = localStorage.getItem("parlorcade-z-a") === "1"; } catch (e) { state.zToA = false; }

function recent(items) {
  return items.filter(function (x) { return x.used; })
    .sort(function (a, b) { return a.used < b.used ? 1 : a.used > b.used ? -1 : 0; }).slice(0, RECENT[LOOK]);
}

// Another layout has another number of games in a row.
function redrawHome() {
  if (!state.view || state.view.kind !== "installed" || !state.homeItems) return;
  var g = $("grid");
  g.innerHTML = "";
  homeCards(state.homeItems).forEach(function (c) { g.appendChild(c); });
  watchQueue();
}

function homeCards(items) {  // items: by name, as the service sends them
  state.homeItems = items;
  var first = recent(items);
  var rest = items.filter(function (x) { return first.indexOf(x) < 0; });
  if (state.zToA) rest.reverse();
  var out = first.concat(rest).map(function (it, i) { it.idx = i; return card(it); });
  if (rest.length) out.splice(first.length, 0, azRow());
  return out;
}

function azRow() {
  var row = el("div", "az-row"), b = el("button", "f pill");
  b.id = "az";
  b.addEventListener("click", flipAz);
  row.appendChild(b);
  row.appendChild(el("i"));
  markAz(b);
  return row;
}

function markAz(b) {
  b.innerHTML = '<svg viewBox="0 0 24 24"><path d="M8 4v16M4 16l4 4 4-4M16 20V4M12 8l4-4 4 4"/></svg>';
  b.appendChild(el("span", "", state.zToA ? "Z–A" : "A–Z"));
  b.setAttribute("aria-label", state.zToA ? "Sorted from Z to A. Press for A to Z" : "Sorted from A to Z. Press for Z to A");
}

function flipAz() {
  var g = $("grid"), all = Array.prototype.slice.call(g.children), at = all.indexOf($("az").parentNode);
  state.zToA = !state.zToA;
  try { localStorage.setItem("parlorcade-z-a", state.zToA ? "1" : "0"); } catch (e) {}
  all.slice(at + 1).reverse().forEach(function (c, i) { c.item.idx = at + i; g.appendChild(c); });
  markAz($("az"));
  if (LOOK === "console") spotAz();
}

function spotAz() { spotlight(state.zToA ? "Z to A" : "A to Z", "Press OK for " + (state.zToA ? "A to Z" : "Z to A"), null); }

// With nothing to resume (a new TV, say), the banner shows a game anyway: the
// first one on the TV, then whichever game on Home has the focus. With no games
// on the TV yet, one from the library: a favorite if there are any, else a
// game with art from a random system.
function previewHero(v) {
  if (state.view !== v || state.resume || state.heroItem || !state.recentDone) return;
  var c = $("grid").querySelector(".card");
  if (c && c.item && c.item.id) { heroGame(c.item); return; }
  if (!state.homeLoaded) return;  // the grid's own load calls again
  var path, favs = (state.collections || []).filter(function (x) { return x.kind === "favorites" && x.roms; })[0];
  if (favs) path = "/roms?limit=30&offset=0&favorites=1";
  else {
    var ps = (state.platforms || []).filter(function (x) { return x.roms && x.supported !== false; });
    if (!ps.length) return;
    path = "/roms?limit=30&offset=0&platform_id=" + ps[Math.floor(Math.random() * ps.length)].id;
  }
  api(path).then(function (res) {
    var pick = res.items.filter(function (x) { return x.cover; });
    if (!pick.length) pick = res.items;
    if (state.view === v && !state.resume && !state.heroItem && pick.length)
      heroGame(pick[Math.floor(Math.random() * pick.length)]);
  }).catch(function () {});
}

function heroGame(it) {
  state.heroItem = it;
  var art = it.cover ? img(it.cover) : "";
  heroPics(it.shot, it.big || it.cover);
  $("r-eyebrow").textContent = (it.installed ? "PLAY" : "FROM YOUR LIBRARY") +
    (it.platform ? " · " + shortName(it.platform).toUpperCase() : "");
  $("r-name").textContent = titleText(it.name);
  $("r-meta").textContent = "";
  $("hero").hidden = false;
  if (!$("content").contains(document.activeElement))  // Console's name and backdrop, before any focus
    spotlight(it.name, [it.platform && shortName(it.platform), it.installed ? "On this TV" : ""].filter(Boolean).join("  ·  "),
              art || null);
}

$("resume").addEventListener("click", function () {
  var r = state.heroItem || state.resume;
  if (!r || !r.id) return;
  if (state.heroItem && !r.installed) { openDetail(r.id, $("resume")); return; }
  toast("Starting " + r.name + "…");
  api("/launch", { rom_id: r.id }).catch(function (e) { toast(e.message); });
});

// Console look: the focused game's art fills the background, and its name sits
// under the row of tiles.
function spotlight(name, meta, art) {
  $("spot-name").textContent = name || "";
  $("spot-meta").textContent = meta || "";
  if (LOOK !== "console") return;
  var a = $("ambient");
  if (art) { if (a.getAttribute("src") !== art) a.src = art; a.hidden = false; } else a.hidden = true;
}
$("content").addEventListener("focusin", function (e) {
  var t = e.target, r = state.resume;
  state.lastContent = t;
  if (t.id === "resume" && r && !state.heroItem) {
    spotlight(r.name, [shortName(r.platform || ""), r.year, "Last played"].filter(Boolean).join("  ·  "),
              img((r.screenshots && r.screenshots[0]) || r.cover));
  } else if (t.id === "resume" && state.heroItem) {
    var h = state.heroItem;
    spotlight(h.name, [h.platform && shortName(h.platform), h.installed ? "On this TV" : ""].filter(Boolean).join("  ·  "),
              h.cover ? img(h.cover) : null);
  } else if (t.id === "az") {
    spotAz();
  } else if (t.item) {
    var it = t.item;
    spotlight(it.name, [it.platform && shortName(it.platform), it.installed ? "On this TV" : ""].filter(Boolean).join("  ·  "),
              it.cover ? img(it.cover) : null);
    // Console's tile changes with the name beside it; a whole banner waits
    // until the focus rests.
    if ((r || state.heroItem) && it.id && state.view && state.view.kind === "installed") {
      clearTimeout(state.heroTimer);
      if (LOOK === "console") heroShow(it);
      else state.heroTimer = setTimeout(function () { if (document.activeElement === t) heroShow(it); }, 250);
    }
  }
});

// Recently unlocked achievements (the paired RomM account's), beside Resume.
// The first time, the service is still learning which games they belong to, so
// it answers "pending" and the panel fills in on a second try.
function loadUnlocks(v, first) {
  var box = $("unlocks"), row = $("unlock-row");
  api("/unlocks?limit=3").then(function (res) {
    if (state.view !== v) return;
    if (row.contains(document.activeElement)) return;  // don't pull the list from under the focus
    row.innerHTML = "";
    res.items.forEach(function (u) {
      var b = el("button", "unlock f");
      var i = el("img"); i.alt = ""; i.loading = "lazy"; i.src = img(u.badge);
      b.appendChild(i);
      var t = el("div", "u-text");
      t.appendChild(el("strong", "", u.title || ""));
      t.appendChild(el("span", "", u.game + "  ·  " + u.points + " pts"));
      b.appendChild(t);
      b.addEventListener("click", function () { openDetail(u.id, b); });
      row.appendChild(b);
    });
    box.hidden = !res.items.length;
    if (res.pending && first) setTimeout(function () { if (state.view === v) loadUnlocks(v, false); }, 15000);
  }).catch(function () { box.hidden = true; });
}
