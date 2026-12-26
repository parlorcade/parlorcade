// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Whose saves are on the TV: the question after another account is paired, and the sets put aside.
"use strict";

function countSaves(t) {
  var parts = [];
  if (t.saves || !t.states) parts.push(plural(t.saves, "save"));
  if (t.states) parts.push(plural(t.states, "save state"));
  return parts.join(" and ");
}

// Asked before anything syncs. next: where to go once it's answered.
function askSaves(q, next) {
  setupScreen();
  state.setupStep = "owner";
  placeRail();
  var from = (q.owner || "the account it was paired with before") + (q.owner_server !== q.server ? " on " + hostOf(q.owner_server) : "");
  var me = q.name || "this account", list = el("div", "looks");
  var option = function (title, text, keep) {
    var b = el("button", "look f");
    b.appendChild(el("strong", "", title));
    b.appendChild(el("span", "", text));
    b.addEventListener("click", function () {
      $("s-msg").textContent = "";
      api("/saves/owner", { id: q.id, keep: keep }).then(function () { state.setupStep = null; next(); })
        .catch(function (e) { $("s-msg").textContent = e.message; });
    });
    list.appendChild(b);
  };
  option(q.unknown ? "They’re someone else’s" : "Start fresh", "They’re set aside on this TV" + (q.achievements ? ", with the RetroAchievements sign-in of " + q.achievements : "") +
    (q.unknown ? ". " : ", and come back when that account is paired again. ") +
    (q.back ? "The " + countSaves(q.back) + " set aside for " + me + " come back now." : ""), false);
  option("Keep them here", "They stay in use, and are sent to " + me + " where RomM has none yet." +
    (q.achievements ? " RetroAchievements stays signed in as " + q.achievements + "." : ""), true);
  setupFrame(null, q.unknown ? "Whose saves are on this TV?" : "This TV has saves from another account", [
    el("p", "lead", q.unknown ? "Parlorcade’s note of that is damaged. There are " + countSaves(q) + " (" + mb(q.size) + ") here, and the TV is paired " +
      (q.name ? "as " + me : "with RomM") + ". If they’re yours, keep them here." : "It’s now paired " + (q.name ? "as " + me : "with another one") + ", but its " + countSaves(q) + " (" + mb(q.size) + ") are from " + from + "."),
    list,
    el("p", "small", "Nothing syncs until you choose. Nothing is deleted either way.")
  ], []);
}

function stepSaves() {
  setupFrame(null, "Saves set aside", [el("p", "lead", "Looking…")], [button("Back", "primary", setupBack)]);
  api("/saves").then(function (r) { if (state.setupStep === "saves") showSets(r.sets, {}); })
    .catch(function (e) { if (state.setupStep === "saves") $("s-msg").textContent = e.message; });
}

function setName(s) { return s.name ? s.name + (s.server ? " on " + hostOf(s.server) : "") : s.at ? "Unknown account" : s.id; }
function setsSize(sets) { return sets.reduce(function (n, s) { return n + s.size; }, 0); }

function showSets(sets, pick) {
  if (!sets.length) {
    return setupFrame(null, "Saves set aside", [el("p", "lead", "There are none on this TV.")], [button("Back", "primary", setupBack)]);
  }
  var list = el("div", "corelist"), some = function () { return sets.filter(function (s) { return pick[s.id]; }); };
  var go = button("", "danger", function () { var p = some(); confirmDelete(sets, p.length ? p : sets, pick); });
  var label = function () {
    var p = some();
    go.textContent = p.length ? "Delete " + p.length + " selected, " + mb(setsSize(p)) : "Delete all, " + mb(setsSize(sets));
  };
  sets.forEach(function (s) {
    var b = el("button", "opt tick f" + (pick[s.id] ? " sel" : "")), text = el("div");
    text.appendChild(el("strong", "", setName(s)));
    text.appendChild(el("span", "", countSaves(s) + ", " + mb(s.size) + (s.at ? ", " + new Date(s.at).toLocaleDateString() : "")));
    b.appendChild(text);
    b.setAttribute("aria-pressed", String(!!pick[s.id]));
    b.addEventListener("click", function () {
      pick[s.id] = !pick[s.id];
      b.classList.toggle("sel", pick[s.id]);
      b.setAttribute("aria-pressed", String(pick[s.id]));
      label();
    });
    list.appendChild(b);
  });
  label();
  setupFrame(null, "Saves set aside", [
    el("p", "lead", "From accounts this TV was paired with before. They take up " + mb(setsSize(sets)) + " and don’t sync. " +
      "The last set of an account comes back when it’s paired again and you choose to start fresh."),
    list
  ], [button("Back", "primary", setupBack), go]);
}

function confirmDelete(all, sets, pick) {
  state.setupStep = "saves-delete";
  var total = { saves: 0, states: 0 };
  sets.forEach(function (s) { total.saves += s.saves; total.states += s.states; });
  setupFrame(null, "Delete " + (sets.length > 1 ? sets.length + " sets of saves" : sets[0].name ? "the saves of " + setName(sets[0]) : "this set of saves") + "?", [
    el("p", "lead", "This deletes " + countSaves(total) + " (" + mb(setsSize(sets)) + ") from the TV. Any that never reached RomM are gone for good."),
    el("p", "small", "What’s in RomM stays there, and so do the saves in use on this TV.")
  ], [button("Keep them", "primary", function () { state.setupStep = "saves"; showSets(all, pick); }), button("Delete", "danger", function () {
    $("s-msg").textContent = "Deleting…";
    api("/saves/delete", { ids: sets.map(function (s) { return s.id; }) }).then(function (r) {
      state.setupStep = "saves";
      showSets(r.sets, {});
    }).catch(function (e) { $("s-msg").textContent = e.message; });
  })]);
}
