// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Installs in progress, whatever is on the screen: the header says how far along
// they are, covers and the game's page show it too, and a notice says when each is done.
"use strict";

var installing = {};  // install request id -> {rom_id, name}, until it's known how it ended
var told = null;      // ids of installs that ended: they've been told, or ended before the app opened
var queueRun = 0, queueTimer;
var BUSY = { pending: 1, taken: 1 };

// An install the app just asked for.
function trackInstall(req, name) {
  if (req && req.id) installing[req.id] = { rom_id: req.rom_id, name: name };
  queueRun++;  // an answer on its way doesn't know of it yet
  clearTimeout(queueTimer);
  queueTimer = setTimeout(watchQueue, 500);
}

// Often while something installs, else now and then: games can also be sent
// from RomM's web page.
function watchQueue() {
  var run = ++queueRun;
  clearTimeout(queueTimer);
  if (document.hidden || $("main").hidden) return;  // main.js and showMain start it again
  api("/queue").then(function (q) {
    if (run !== queueRun) return;
    var ended = [], ids = {}, p = q.progress || {}, busy = {}, past = {}, waiting = 0;
    q.requests.forEach(function (r) {
      ids[r.id] = 1;
      if (BUSY[r.status]) {
        installing[r.id] = { rom_id: r.rom_id, name: r.name || (installing[r.id] || {}).name || "A game" };
        busy[r.rom_id] = p.rom_id === r.rom_id && p.total ? Math.min(100, Math.floor(100 * p.done / p.total)) + "%"
                       : r.status === "taken" ? "INSTALLING" : "QUEUED";
        waiting++;
      } else {
        if (installing[r.id] || (told && !told[r.id])) {
          ended.push({ rom_id: r.rom_id, name: r.name || (installing[r.id] || {}).name || "A game", status: r.status, reason: r.reason });
        }
        delete installing[r.id];
        past[r.id] = 1;
      }
    });
    told = past;
    Object.keys(installing).forEach(function (id) { if (!ids[id]) delete installing[id]; });
    showDownload(q.requests, p, waiting);
    markQueued(busy);
    detailQueue(q.requests, p);
    if (ended.length) installsEnded(ended);
    queueTimer = setTimeout(watchQueue, waiting ? 1500 : 15000);
  }).catch(function () { if (run === queueRun) queueTimer = setTimeout(watchQueue, 3000); });
}

// The header: the game being installed, how far it is, and how many wait.
function showDownload(reqs, p, waiting) {
  var c = $("download"), now = reqs.filter(function (r) { return BUSY[r.status] && r.rom_id === p.rom_id; })[0] ||
    reqs.filter(function (r) { return r.status === "taken"; })[0] || reqs.filter(function (r) { return BUSY[r.status]; })[0];
  c.hidden = !now;
  if (!now) return;
  var pct = p.total && now.rom_id === p.rom_id ? Math.min(100, Math.floor(100 * p.done / p.total)) : null;
  c.querySelector(".dl-name").textContent = installing[now.id].name;
  c.querySelector(".dl-how").textContent = (pct === null ? (now.status === "taken" ? "installing" : "queued") : pct < 100 ? pct + "%" : "finishing") +
    (waiting > 1 ? " · " + (waiting - 1) + " more" : "");
  c.querySelector("i").style.width = (pct || 0) + "%";
}

// "QUEUED", "INSTALLING" or a percentage on the covers in the list.
function markQueued(busy) {
  Array.prototype.forEach.call($("grid").children, function (c) {
    if (!c.item || !c.item.id) return;
    var art = c.querySelector(".art"), tag = art.querySelector(".queue"), how = busy[c.item.id];
    if (how && !tag) { tag = el("span", "queue"); art.appendChild(tag); }
    if (how) tag.textContent = how;
    else if (tag) art.removeChild(tag);
  });
}

function installsEnded(ended) {
  var done = ended.filter(function (x) { return x.status === "done" || x.status === "already_installed"; });
  var failed = ended.filter(function (x) { return x.status === "failed"; });
  var open = state.detail && state.detail.id, said = [];
  if (done.length) said.push(done.length === 1 ? done[0].name + " has been installed" : done.length + " games have been installed");
  failed.forEach(function (x) {
    if (x.rom_id !== open) said.push(x.name + " didn’t install: " + (x.reason || "no reason given"));
  });
  if (said.length) toast(said.join(" · "), failed.length ? 8000 : 5000);
  if (!done.length) return;
  done.forEach(function (x) { markCard(x.rom_id, true); });
  if (state.view.kind === "installed") addToHome();
  api("/status").then(function (s) { state.status = s; chips(s); }).catch(function () {});  // the free space
}

// The new game joins the list on Home, without moving what's selected.
function addToHome() {
  var f = document.activeElement, id = f && f.item && f.item.id, v = state.view;
  loadPage(0, true).then(function () {
    if (!id || state.view !== v || layer() !== $("main")) return;
    focus(Array.prototype.filter.call($("grid").children, function (c) { return c.item && c.item.id === id; })[0]);
  });
}
