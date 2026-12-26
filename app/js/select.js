// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Select: installing or removing several games at once.
"use strict";

// Select (Library toolbar, or Home's "On this TV" row) turns OK into a tick.
// The bar at the bottom installs the ticked games that aren't on the TV and
// removes the ones that are, through the same calls as a game's own page.

state.sel = null;  // rom id -> item, while selecting
function startSelect() {
  state.sel = {};
  document.body.classList.add("selecting");
  $("selbar").hidden = false;
  renderSel();
  focus($("grid").querySelector(".card"));
}
function endSelect() {
  var had = document.activeElement && $("selbar").contains(document.activeElement);
  state.sel = null;
  document.body.classList.remove("selecting");
  $("selbar").hidden = true;
  Array.prototype.forEach.call($("grid").querySelectorAll(".card.picked"), function (c) { c.classList.remove("picked"); });
  if (had) focus($("grid").querySelector(".card") || $("rail").querySelector(".sel"));
}
function togglePick(b) {
  var it = b.item;
  if (!it || !it.id) return;
  if (state.sel[it.id]) delete state.sel[it.id]; else state.sel[it.id] = it;
  b.classList.toggle("picked", !!state.sel[it.id]);
  renderSel();
}
function sizeOf(xs) { return xs.reduce(function (n, x) { return n + (Number(x.size) || 0); }, 0); }
function plural(n, one) { return n + " " + one + (n === 1 ? "" : "s"); }
function renderSel(msg) {
  var all = Object.keys(state.sel).map(function (k) { return state.sel[k]; });
  var add = all.filter(function (x) { return !x.installed && x.supported !== false; });
  var del = all.filter(function (x) { return x.installed; });
  $("sel-text").textContent = msg || (all.length ? all.length + " selected · " + mb(sizeOf(all)) : "Press OK on games to pick them, Back for these buttons");
  var a = $("sel-actions");
  a.innerHTML = "";
  if (add.length) a.appendChild(button("Install " + add.length, "primary", function () { installPicked(add); }));
  if (del.length) a.appendChild(button("Remove " + del.length + " from TV", "danger", function () { confirmRemove(del); }));
  a.appendChild(button("Select all", "", selectAll));
  a.appendChild(button("Done", "", endSelect));
}
function barMessage(msg) {
  renderSel(msg);
  focus($("sel-actions").querySelector(".btn:last-child"));
}
function installPicked(add) {
  var need = sizeOf(add), st = state.status && state.status.storage;
  if (st && st.ok && need > st.free) return barMessage("These need " + mb(need) + ", and the TV has " + mb(st.free) + " free.");
  var i = 0;
  $("sel-text").textContent = "Adding to the queue…";
  (function next() {
    if (i >= add.length) {
      toast("Installing " + plural(add.length, "game") + "…");
      endSelect();
      return watchQueue();
    }
    var it = add[i++];
    api("/install", { rom_id: it.id }).then(function (req) { trackInstall(req, it.name); next(); })
      .catch(function (e) { toast(e.message); endSelect(); watchQueue(); });
  })();
}
function confirmRemove(del) {
  $("sel-text").textContent = "Remove " + plural(del.length, "game") + " (" + mb(sizeOf(del)) + ") from this TV? Your saves are kept.";
  var a = $("sel-actions");
  a.innerHTML = "";
  a.appendChild(button("Remove", "danger", function () { removePicked(del); }));
  a.appendChild(button("Keep them", "", function () { barMessage(); }));
  focus(a.lastChild);
}
function removePicked(del) {
  var i = 0, failed = 0, v = state.view;
  $("sel-text").textContent = "Removing…";
  $("sel-actions").innerHTML = "";
  (function next() {
    if (i < del.length) return api("/remove", { rom_id: del[i++].id }).catch(function () { failed++; }).then(next);
    toast(plural(del.length - failed, "game") + " removed from the TV" + (failed ? ", " + failed + " failed" : ""));
    endSelect();
    openView({ kind: v.kind, id: v.id, name: v.name, q: v.q }, true);
    api("/platforms").then(function (p) { state.platforms = p; renderRail(); markRail(); });
  })();
}
// Every game in the list, not just the ones loaded so far; big systems are too
// many to pick at once.
function selectAll() {
  var v = state.view, total = state.total;
  if (total > 500) return barMessage("That's " + total + " games, too many at once. Switch on “On this TV” or search first.");
  var offsets = [];
  for (var o = 0; o < total; o += 200) offsets.push(o);
  if (v.kind === "installed") offsets = [0];
  $("sel-text").textContent = "Selecting…";
  Promise.all(offsets.map(function (o) {
    return api(romsPath(o).replace("limit=" + PAGE, "limit=200"));
  })).then(function (pages) {
    if (state.view !== v || !state.sel) return;
    pages.forEach(function (res) { res.items.forEach(function (it) { if (it.id) state.sel[it.id] = it; }); });
    Array.prototype.forEach.call($("grid").children, function (c) {
      if (c.item && state.sel[c.item.id]) c.classList.add("picked");
    });
    renderSel();
    focus($("sel-actions").firstChild);
  }).catch(function (e) { barMessage(e.message); });
}
$("select").addEventListener("click", startSelect);
$("select-home").addEventListener("click", startSelect);
