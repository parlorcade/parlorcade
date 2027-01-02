// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Whose saves are on the TV: the question after another account is paired, the sets put aside, and
// saves that differ from RomM's.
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

function setName(s) { return s.replaced ? "Replaced: " + s.name : s.name ? s.name + (s.server ? " on " + hostOf(s.server) : "") : s.at ? "Unknown account" : s.id; }
function setsSize(sets) { return sets.reduce(function (n, s) { return n + s.size; }, 0); }

function showSets(sets, pick) {
  if (!sets.length) {
    return setupFrame(null, "Saves set aside", [el("p", "lead", "There are none on this TV.")], [button("Back", "primary", setupBack)]);
  }
  var list = el("div", "corelist"), some = function () { return sets.filter(function (s) { return pick[s.id]; }); };
  var go = button("", "danger", function () { var p = some(); confirmDelete(sets, p.length ? p : sets, pick); });
  var use = button("Use this one instead", "", function () { confirmUse(sets, some()[0], pick); });
  var label = function () {
    var p = some();
    use.hidden = !(p.length === 1 && p[0].usable);
    go.textContent = p.length ? "Delete " + p.length + " selected, " + mb(setsSize(p)) : "Delete all, " + mb(setsSize(sets));
  };
  sets.forEach(function (s) {
    var b = el("button", "opt tick f" + (pick[s.id] ? " sel" : "")), text = el("div");
    text.appendChild(el("strong", "", setName(s)));
    text.appendChild(el("span", "", countSaves(s) + ", " + mb(s.size) + (s.at ? ", " + (s.replaced ? when(s.at) : new Date(s.at).toLocaleDateString()) : "")));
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
    el("p", "lead", "From accounts this TV was paired with before, or replaced when you chose another save. They take up " + mb(setsSize(sets)) + " and don’t sync. " +
      "The last set of an account comes back when it’s paired again and you choose to start fresh." +
      (sets.some(function (s) { return s.usable; }) ? " Select a replaced one to use it again." : "")),
    list
  ], [button("Back", "primary", setupBack), use, go]);
}

function confirmUse(all, s, pick) {
  state.setupStep = "saves-use";
  var busy = false, what = s.states ? "save state" : "save", back = function () { state.setupStep = "saves"; showSets(all, pick); };
  setupFrame(null, "Use this " + what + " instead?", [
    el("p", "lead", s.name + ": the " + what + " replaced on " + when(s.at) + " is used again, on this TV and in RomM."),
    el("p", "small", "The one in use now is set aside in its place, so you can switch back.")
  ], [button("Use it", "primary", function () {
    if (busy) return;
    busy = true;
    $("s-msg").textContent = "One moment…";
    api("/saves/use", { id: s.id }).then(function (r) {
      if (state.setupStep !== "saves-use") return;
      state.setupStep = "saves";
      showSets(r.sets, {});
      toast("The other " + what + " is in use now");
    }).catch(function (e) { busy = false; if (state.setupStep === "saves-use") $("s-msg").textContent = e.message; });
  }), button("Back", "", back)]);
}

function confirmDelete(all, sets, pick) {
  state.setupStep = "saves-delete";
  var total = { saves: 0, states: 0 };
  sets.forEach(function (s) { total.saves += s.saves; total.states += s.states; });
  setupFrame(null, "Delete " + (sets.length > 1 ? sets.length + " sets of saves" : sets[0].name && !sets[0].replaced ? "the saves of " + setName(sets[0]) : "this set of saves") + "?", [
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

// Start a game. If its save differs from RomM's, ask which to keep first, and
// if it has save states from another build of its emulator, which build to use.
function startGame(r, failed) {
  toast("Starting " + r.name + "…");
  api("/launch", { rom_id: r.id }).catch(function (e) {
    if (!(e.data && (e.data.conflict || e.data.build))) return failed(e.message);
    var from = document.activeElement, onPage = !$("detail").hidden;
    $("toast").hidden = true;
    var done = function (chosen) {
      state.setupStep = null;
      $("setup").hidden = true;
      $("main").hidden = false;
      $("detail").hidden = !onPage;
      placeRail();
      focus(from === document.body ? $("resume") : from);
      if (chosen) startGame(r, failed);  // it may have another one
    };
    if (e.data.conflict) askConflict(e.data.conflict, true, done); else askBuild(e.data.build, done);
  });
}

// done(true) once chosen, done(false) on Back.
function askBuild(q, done) {
  setupScreen();
  state.setupStep = "conflict";
  state.conflictBack = function () { done(false); };
  placeRail();
  var set = { standard: "Standard", nightly: "Nightly" }, made = set[q.made], now = set[q.now], name = coreName(q.core);
  var slot = function (s) { return s.slot === "auto" ? "the automatic one" : "slot " + s.slot; };
  var those = function (list) { return list.map(slot).join(", ").replace(/, ([^,]*)$/, " and $1"); };
  var one = q.states.length === 1;
  var play = function () { return api("/builds/state", { core: q.core, game: q.game }); };
  var list = el("div", "looks"), busy = false;
  var say = function (text) { if (state.setupStep === "conflict") $("s-msg").textContent = text; };
  var option = function (title, text, start) {
    var b = el("button", "look f");
    b.appendChild(el("strong", "", title));
    b.appendChild(el("span", "", text));
    b.addEventListener("click", function () {
      if (busy) return;
      busy = true;
      say("One moment…");
      start().then(function () { if (state.setupStep === "conflict") done(true); })
        .catch(function (e) { busy = false; say(e.message); });
    });
    list.appendChild(b);
  };
  var finished = function () {
    return api("/setup").then(function (i) {
      if (i.cores.job.running) return new Promise(function (ok) { setTimeout(ok, 700); }).then(finished);
      if (i.cores.job.failed.length) throw new Error("Couldn’t get the " + made + " build. Nothing was changed.");
    });
  };
  option("Go back to " + made, "Downloads the " + made + " build of " + name + ", where " + those(q.states) + " should load." +
    (q.rest.length ? " But " + those(q.rest) + " may not." : "") + " Your other emulators stay as they are.",
    function () { return api("/builds/state", { core: q.core, to: q.made }).then(finished).then(play); });
  option("Play with " + now, those(q.states).replace(/^./, function (c) { return c.toUpperCase(); }) + " may not load. Saves you made inside the game work either way.", play);
  setupFrame(null, "Which build do you want to play with?", [
    el("p", "lead", (one ? "A save state" : "Some save states") + " for " + q.game + (one ? " was" : " were") + " made with the " + made + " build of " + name + ", and this TV now has the " + now + " one: " +
      q.states.map(function (s) { return slot(s) + " (" + when(s.at) + ")"; }).join(", ") + "."),
    list,
    el("p", "small", "To move on to " + now + " without losing your place: go back to " + made + ", load " + (one ? "the state" : "a state") + ", and save inside the game. " +
      "Then update the emulator under This TV → Emulator builds.")
  ], []);
}

function when(at) {
  return at ? new Date(at).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
}
function conflictName(q) { return q.state ? "save state" + (q.slot && q.slot !== "0" ? " " + q.slot : "") : "save"; }

// starting: on the way into the game. done(true) once chosen, done(false) on Back.
function askConflict(q, starting, done) {
  setupScreen();
  state.setupStep = "conflict";
  state.conflictBack = function () { done(false); };
  placeRail();
  var list = el("div", "looks"), what = conflictName(q), busy = false;
  var option = function (title, text, keep) {
    var b = el("button", "look f");
    b.appendChild(el("strong", "", title));
    b.appendChild(el("span", "", text));
    b.addEventListener("click", function () {
      if (busy) return;
      busy = true;
      $("s-msg").textContent = keep === "later" ? "" : "One moment…";
      api("/conflicts", { id: q.id, keep: keep }).then(function () { if (state.setupStep === "conflict") done(true); })
        .catch(function (e) { busy = false; if (state.setupStep === "conflict") $("s-msg").textContent = e.message; });
    });
    list.appendChild(b);
  };
  option("This TV’s", "Written " + when(q.tv_at) + ", " + mb(q.size) + ". It’s sent to RomM.", "tv");
  option("RomM’s", (q.romm_at ? "Sent there " + when(q.romm_at) + ". " : "") + "It’s downloaded to this TV.", "romm");
  if (starting) option("Decide later", "Start with this TV’s. It doesn’t sync until you choose.", "later");
  setupFrame(null, "Which " + what + " do you want to keep?", [
    el("p", "lead", q.game + (q.emulator ? " (" + q.emulator + ")" : "") + " has a different " + what + " on this TV than in RomM, and Parlorcade can’t tell which one is newer."),
    list,
    el("p", "small", "The other one stays on this TV, under This TV → Saves set aside. A save’s time changes whenever its game is closed, even if you didn’t save.")
  ], starting ? [] : [button("Back", "primary", setupBack)]);
}

function stepConflicts() {
  setupFrame(null, "Saves that differ", [el("p", "lead", "Looking…")], [button("Back", "primary", setupBack)]);
  api("/conflicts").then(function (r) {
    if (state.setupStep !== "conflicts") return;
    if (!r.conflicts.length) {
      return setupFrame(null, "Saves that differ", [el("p", "lead", "There are none.")], [button("Back", "primary", setupBack)]);
    }
    var list = el("div", "looks");
    r.conflicts.forEach(function (q) {
      var b = el("button", "look f");
      b.appendChild(el("strong", "", q.game));
      b.appendChild(el("span", "", (q.state ? "Save state" + conflictName(q).slice(10) : "Save") + (q.emulator ? " in " + q.emulator : "") + ", here from " + when(q.tv_at) + (q.romm_at ? ", in RomM from " + when(q.romm_at) : "")));
      b.addEventListener("click", function () { askConflict(q, false, function () { showSetup("conflicts"); }); });
      list.appendChild(b);
    });
    setupFrame(null, "Saves that differ", [
      el("p", "lead", "These are different on this TV and in RomM, and don’t sync until you choose which to keep."), list
    ], [button("Back", "primary", setupBack)]);
  }).catch(function (e) { if (state.setupStep === "conflicts") $("s-msg").textContent = e.message; });
}
