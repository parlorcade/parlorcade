// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Lists of games: the grid, its pages, the alphabet bar, search and "On this TV".
"use strict";

var COLS = 6;  // grid columns; jumps start on a row boundary so earlier pages line up
var LETTERS = ["#"].concat("abcdefghijklmnopqrstuvwxyz".split(""), ["…"]);

function openView(view, focusGrid) {
  if (state.sel) endSelect();
  state.lastContent = null;
  state.loading = false;  // one still loading was for the last view, and is ignored
  state.view = view; state.total = 0; state.start = 0; state.end = 0; state.letters = null;
  $("search").value = view.q || "";
  $("grid").innerHTML = ""; $("grid").scrollTop = 0;
  $("empty").hidden = true;
  var p = view.kind === "platform" && state.platforms.filter(function (x) { return x.id === view.id; })[0];
  $("title").textContent = view.kind === "installed" ? "On this TV" :
                           view.kind === "online" ? "Play online" :
                           view.kind === "search" ? "Results for “" + view.q + "”" :
                           view.name ? view.name + (view.q ? " · “" + view.q + "”" : "") :
                           p ? shortName(p.name) + (view.q ? " · “" + view.q + "”" : "") : "";
  $("search").hidden = $("ontv").hidden = $("select").hidden = view.kind === "installed" || view.kind === "online";
  $("count").textContent = "";
  var home = view.kind === "installed";
  if (LIB_KINDS[view.kind] && view.kind !== "search") state.libView = view;
  $("libnav").hidden = !LIB_KINDS[view.kind];
  $("content").classList.toggle("home", home);
  $("toolbar").hidden = home;
  $("content").scrollTop = 0;
  renderLetters();
  markRail();
  loadHome();
  loadPage(0, true).then(function () {
    if (focusGrid && $("grid").querySelector(".card")) focus($("grid").querySelector(".card"));
    else if (!document.activeElement || document.activeElement === document.body) {
      focus($("rail").querySelector(".sel") || $("rail").querySelector(".f"));
    }
  });
}

function romsPath(offset, letters) {
  var v = state.view;
  if (v.kind === "installed") return "/installed";
  if (v.kind === "online") return "/netplay/rooms";
  var path = "/roms?limit=" + PAGE + "&offset=" + offset;
  if (v.kind === "platform") path += "&platform_id=" + v.id;
  if (v.kind === "favorites") path += "&favorites=1";
  if (v.kind === "collection") path += "&collection_id=" + v.id;
  if (v.kind === "smart") path += "&smart_collection_id=" + v.id;
  if (v.q) path += "&q=" + encodeURIComponent(v.q);
  if (state.onTv) path += "&on_tv=1";  // the A–Z bar isn't needed for what's on one TV
  else if (letters) path += "&letters=1";
  return path;
}

// Load the page at `offset`: appended after what's shown, prepended before
// it, or (fresh) replacing it.
function loadPage(offset, fresh) {
  var v = state.view;
  if (state.loading) return state.pending;  // let callers wait for the load in flight
  state.loading = true;
  return state.pending = api(romsPath(offset, fresh && v.kind !== "installed")).then(function (res) {
    if (state.view !== v) return;
    state.total = res.total;
    if (res.letters) { state.letters = res.letters; renderLetters(); }
    var g = $("grid");
    var cards = v.kind === "installed" ? homeCards(res.items)
      : res.items.map(function (it, i) { it.idx = offset + i; return card(it); });
    if (fresh) {
      g.innerHTML = ""; g.scrollTop = 0;
      state.start = offset; state.end = offset;
    }
    if (offset < state.start) {  // prepend, keeping the view still
      var first = g.firstChild;
      var anchor = g.contains(document.activeElement) ? document.activeElement : first;
      var before = anchor ? anchor.getBoundingClientRect().top : 0;
      var frag = document.createDocumentFragment();
      cards.forEach(function (c) { frag.appendChild(c); });
      g.insertBefore(frag, first);
      if (anchor) g.scrollTop += anchor.getBoundingClientRect().top - before;
      state.start = offset;
    } else {
      cards.forEach(function (c) { g.appendChild(c); });
      state.end = offset + cards.length;
    }
    if (v.kind === "online") {
      if (res.nickname) state.nickname = res.nickname;
      state.total = res.items.length;
      var near = res.items.filter(function (x) { return x.room.lan; }).length;
      $("count").textContent = state.total + (state.total === 1 ? " open room" : " open rooms") +
        " for your games" + (near ? ", " + near + " on your home network" : "") + otherHosts(res.other);
    } else {
      var pl = v.kind === "platform" && state.platforms.filter(function (x) { return x.id === v.id; })[0];
      $("count").textContent = state.total + (state.total === 1 ? " game" : " games") +
        (state.onTv ? " on this TV" : "") +
        (pl && pl.supported === false ? " · no emulator on LG TVs yet" : "");
    }
    $("games-count").textContent = state.total + (state.total === 1 ? " GAME" : " GAMES") +
      (v.kind === "installed" && recent(res.items).length > 1 ? " · MOST RECENT FIRST" : "");
    $("empty").hidden = state.total > 0;
    if (v.kind === "installed") { state.homeLoaded = true; previewHero(v); }
    $("select-home").hidden = !state.total;
    if (v.kind !== "online") watchQueue();  // installs in progress show on their covers
    if (!state.total) {
      $("empty").textContent = v.kind === "installed"
        ? "Nothing on the TV yet. Open Library on the left, pick a system and install a game."
        : v.kind === "online"
        ? "No open rooms for games in your library right now, online or on your home network. To host one, open an installed game and choose Play online."
        : state.onTv ? "None of these are on this TV. Switch off “On this TV” to see them all."
        : "No games found.";
    }
  }).catch(function (e) { if (state.view === v) toast(e.message); })
    .then(function () { if (state.view === v) state.loading = false; });
}

function loadMore() {
  if (state.view.kind === "installed" || state.view.kind === "online" || state.end >= state.total) return Promise.resolve();
  return loadPage(state.end);
}

function loadPrev() {
  if (state.start <= 0) return Promise.resolve();
  return loadPage(Math.max(0, state.start - PAGE));
}

function renderLetters() {
  var bar = $("alpha");
  bar.innerHTML = "";
  var L = state.letters;
  bar.hidden = !L || state.total <= PAGE;
  if (bar.hidden) return;
  LETTERS.forEach(function (k) {
    if (L[k] === undefined) { bar.appendChild(el("span", "letter off", k === "#" ? "#" : k.toUpperCase())); return; }
    var b = el("button", "letter f", k === "#" ? "#" : k.toUpperCase());
    b.dataset.k = k;
    b.addEventListener("click", function () { jumpTo(k); });
    bar.appendChild(b);
  });
  markLetter(0);
}

function letterAt(idx) {
  var L = state.letters, best = null, bestOff = -1;
  if (!L) return null;
  Object.keys(L).forEach(function (k) {
    if (L[k] <= idx && L[k] > bestOff) { best = k; bestOff = L[k]; }
  });
  return best;
}

function markLetter(idx) {
  var k = letterAt(idx);
  state.curLetter = k;
  Array.prototype.forEach.call($("alpha").children, function (b) {
    b.classList.toggle("cur", b.dataset.k === k);
  });
}

function jumpTo(k, keepFocus) {
  var target = state.letters && state.letters[k];
  if (target === undefined) return;
  var showAt = function () {
    var c = Array.prototype.filter.call($("grid").children, function (x) { return x.item.idx === target; })[0];
    if (!c) return;
    markLetter(target);
    if (keepFocus) { c.scrollIntoView({ block: "start" }); return; }
    focus(c);
    c.scrollIntoView({ block: "start" });
  };
  if (target >= state.start && target < state.end) return showAt();
  loadPage(target - (target % COLS), true).then(showAt);
}

// CH+/CH- (and PageUp/PageDown) step to the previous/next letter.
function stepLetter(dir) {
  if (!state.letters || $("alpha").hidden) return;
  var here = document.activeElement && document.activeElement.item
    ? letterAt(document.activeElement.item.idx) : state.curLetter;
  var keys = LETTERS.filter(function (k) { return state.letters[k] !== undefined; });
  var i = keys.indexOf(here);
  var next = keys[Math.min(keys.length - 1, Math.max(0, (i < 0 ? 0 : i) + dir))];
  if (next) jumpTo(next);
}

// A number at the end stays with the word before it, not alone on a line.
function titleText(name) { return String(name || "").replace(/ (\S{1,4})$/, "\u00a0$1"); }

function card(it) {
  var b = el("button", "card f");
  b.item = it;
  var art = el("div", "art");
  if (it.cover) {
    var i = el("img"); i.loading = "lazy"; i.src = img(it.cover); i.alt = "";
    i.onerror = function () { art.replaceChild(el("div", "ph", it.name), i); };
    art.appendChild(i);
  } else art.appendChild(el("div", "ph", it.name));
  if (it.installed && state.view.kind !== "installed") art.appendChild(el("span", "badge", "ON TV"));
  if (it.cheevos) { var m = el("span", "trophy"); m.innerHTML = TROPHY + Number(it.cheevos); art.appendChild(m); }
  b.appendChild(art);
  b.appendChild(el("div", "t", titleText(it.name)));
  if (it.room) b.appendChild(el("div", "sys", (it.room.password ? "🔒 " : "") + (it.room.lan ? "At home · " : "") + it.room.host +
                                    (it.room.country ? " · " + it.room.country.toUpperCase() : "")));
  else if (it.platform && state.view.kind !== "platform") b.appendChild(el("div", "sys", shortName(it.platform)));
  if (state.sel && state.sel[it.id]) b.classList.add("picked");
  b.addEventListener("click", function () {
    if (state.sel) togglePick(b);
    else if (it.id) openDetail(it.id, b);
  });
  b.addEventListener("focus", function () {
    state.lastCard = b;
    markLetter(it.idx);
    if (it.idx > state.end - 18) loadMore();
    if (it.idx < state.start + COLS * 2) loadPrev();
  });
  return b;
}

// "On this TV": Library lists show only installed games. Kept on this TV.
try { state.onTv = localStorage.getItem("parlorcade-on-tv") === "1"; } catch (e) { state.onTv = false; }
function markOnTv() {
  $("ontv").classList.toggle("on", !!state.onTv);
  $("ontv").setAttribute("aria-pressed", state.onTv ? "true" : "false");
}
markOnTv();
$("ontv").addEventListener("click", function () {
  state.onTv = !state.onTv;
  try { localStorage.setItem("parlorcade-on-tv", state.onTv ? "1" : "0"); } catch (e) {}
  markOnTv();
  var v = state.view;
  openView({ kind: v.kind, id: v.id, name: v.name, q: v.q }, false);
  focus($("ontv"));
});

$("search").addEventListener("keydown", function (e) {
  if (e.keyCode === KEY.ok && $("search").value.trim()) {
    e.stopPropagation();
    var v = state.view;
    openView({ kind: v.kind === "platform" ? "platform" : "search", id: v.id, q: $("search").value.trim() }, true);
  }
});
