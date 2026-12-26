// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// The menu (Home, Library, Online, This TV) and the Library's list of systems.
"use strict";

function chips(s) {
  var c = $("chips"); c.innerHTML = "";
  if (s.preview) c.appendChild(el("span", "chip bad", "Preview"));
  var a = el("span", "chip " + (s.paired ? "ok" : "bad"), s.paired ? "RomM connected" : "Not paired");
  c.appendChild(a);
  if (s.storage) {
    c.appendChild(el("span", "chip " + (s.storage.ok ? "ok" : "bad"),
      s.storage.ok ? gb(s.storage.free) + " free" : "USB drive missing"));
  }
}

// The sidebar: icons with a short label, for the four places in the app.
var ICONS = {
  installed: '<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  library: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  online: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  tv: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8"/>'
};
var LIB_KINDS = { platform: 1, favorites: 1, collection: 1, smart: 1, search: 1 };

// The mark: a pixel P with an offset shadow, scanlines and a sparkle, in the
// theme's --mark, --mark-shadow and --warn (see .mark in css/menu.css).
var P_RECTS = '<rect x="0" y="0" width="6" height="1"/><rect x="0" y="1" width="2" height="9"/>' +
  '<rect x="5" y="1" width="2" height="3"/><rect x="2" y="4" width="4" height="1"/>';
var MARK_SVG = '<svg viewBox="0 0 120 120" aria-hidden="true">' +
  '<g class="m-sh" transform="translate(40,27) scale(8)">' + P_RECTS + '</g>' +
  '<g class="m-fg" transform="translate(34,21) scale(8)">' + P_RECTS + '</g>' +
  '<g class="m-sl"><rect x="34" y="31" width="56" height="1.6"/><rect x="34" y="47" width="62" height="1.6"/>' +
  '<rect x="34" y="63" width="54" height="1.6"/><rect x="34" y="79" width="22" height="1.6"/>' +
  '<rect x="34" y="95" width="22" height="1.6"/></g>' +
  '<g class="m-sp"><rect x="90" y="16" width="4" height="12"/><rect x="86" y="20" width="12" height="4"/></g></svg>';
function markEl() { var m = el("div", "mark"); m.innerHTML = MARK_SVG; return m; }
Array.prototype.forEach.call(document.querySelectorAll(".brand .mark"), function (m) { m.innerHTML = MARK_SVG; });

function renderRail() {
  var r = $("rail"), had = document.activeElement;  // drawn again when an install ends: keep the place
  var list = r.contains(had) ? r : $("libnav").contains(had) ? $("libnav") : null;
  r.innerHTML = "";
  r.appendChild(markEl());
  [["installed", "Home"], ["library", "Library"], ["online", "Online"], ["tv", "This TV"]].forEach(function (x) {
    var b = el("button", "side f");
    b.dataset.view = x[0];
    b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">' + ICONS[x[0]] + "</svg>";
    b.appendChild(el("span", "", x[1]));
    b.addEventListener("click", function () {
      if (x[0] !== "tv" && !$("setup").hidden) { closeStatus(); focus(b); }
      if (x[0] === "installed") openView({ kind: "installed" });
      else if (x[0] === "online") openView({ kind: "online" }, true);
      else if (x[0] === "tv") showSetup("status");
      else openLibrary();
    });
    r.appendChild(b);
  });
  var at = $("libnav").scrollTop;
  renderLib();
  $("libnav").scrollTop = at;
  if (list) Array.prototype.forEach.call(list.querySelectorAll(".f"), function (b) {
    if (b.dataset.view === had.dataset.view && b.dataset.id === had.dataset.id) b.focus({ preventScroll: true });
  });
}

// The Library column: collections and every system.
function renderLib() {
  var r = $("libnav"); r.innerHTML = "";
  if (state.collections.length) r.appendChild(el("div", "rail-head", "COLLECTIONS"));
  state.collections.forEach(function (c) {
    var b = railButton((c.kind === "favorites" ? "★ " : "") + c.name, String(Number(c.roms) || 0));
    b.dataset.view = c.kind;
    if (c.id) b.dataset.id = c.id;
    b.coll = c;
    r.appendChild(b);
  });
  var head = function (t) { r.appendChild(el("div", "rail-head", t)); };
  head("SYSTEMS");
  var off = false;
  state.platforms.forEach(function (p) {
    if (p.supported === false && !off) { off = true; head("NO EMULATOR YET"); }  // listed last
    var n = (p.installed ? "<b>" + Number(p.installed) + "</b> / " : "") + (Number(p.roms) || 0);
    var b = railButton(shortName(p.name), n);
    if (p.supported === false) b.classList.add("off");
    b.dataset.view = "platform";
    b.dataset.id = p.id;
    r.appendChild(b);
  });
}

// Library: back to the last library view, else the first system with games on the TV.
function openLibrary() {
  var v = state.libView;
  if (!v) {
    var p = state.platforms.filter(function (x) { return x.installed; })[0] ||
            state.platforms.filter(function (x) { return x.supported !== false; })[0] || state.platforms[0];
    v = p ? { kind: "platform", id: p.id } : { kind: "favorites", name: "Favorites" };
  }
  openView({ kind: v.kind, id: v.id, name: v.name }, false);
  setTimeout(function () { focus($("libnav").querySelector(".sel") || $("libnav").querySelector(".f")); }, 0);
}

// RomM's names are long for a rail read from the sofa.
var SHORT = { "Sega Mega Drive/Genesis": "Genesis", "Super Nintendo Entertainment System": "Super Nintendo",
  "Nintendo Entertainment System": "NES", "3DO Interactive Multiplayer": "3DO",
  "Family Computer Disk System": "Famicom Disk System", "TurboGrafx-16/PC Engine": "TurboGrafx-16",
  "TurboGrafx CD/PC Engine CD": "TurboGrafx-CD", "PC Engine SuperGrafx": "SuperGrafx",
  "Atari Jaguar": "Jaguar", "Atari Lynx": "Lynx" };
function shortName(n) { return SHORT[n] || n; }

function railButton(name, count) {
  var b = el("button", "plat f");
  b.appendChild(el("span", "", name));
  var n = el("span", "n"); n.innerHTML = count;  // built from numbers only (renderLib)
  b.appendChild(n);
  b.addEventListener("click", function () {
    if (b.coll) openView({ kind: b.coll.kind, id: b.coll.id, name: b.coll.name }, true);
    else openView({ kind: "platform", id: +b.dataset.id }, true);
  });
  return b;
}

// The menu shows on This TV too, which is a page of setup: it moves there and back.
function placeRail() {
  var onTv = state.setupStep === "status" && !$("setup").hidden;
  if (onTv) $("setup").appendChild($("rail"));
  else $("main").insertBefore($("rail"), $("libnav"));
  markRail();
}

function markRail() {
  var v = state.setupStep === "status" ? { kind: "tv" } : state.view, lib = v && LIB_KINDS[v.kind];
  Array.prototype.forEach.call($("rail").querySelectorAll(".side"), function (b) {
    b.classList.toggle("sel", !!(v && (b.dataset.view === v.kind || (lib && b.dataset.view === "library"))));
  });
  Array.prototype.forEach.call($("libnav").children, function (b) {
    var on = v && b.dataset.view === v.kind && (v.kind === "favorites" || +b.dataset.id === v.id);
    b.classList.toggle("sel", !!on);
  });
}
