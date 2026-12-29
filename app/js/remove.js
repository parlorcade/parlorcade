// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Remove Parlorcade: what to delete, the progress, and the end.
"use strict";

// webOS doesn't ask anything when an app is uninstalled, so what to delete is
// asked here first. The service undoes its own changes, then the app goes.

function stepRemove() {
  setupFrame(null, "Remove Parlorcade", [el("p", "lead", "Checking what’s on this TV…")], [button("Back", "primary", setupBack)]);
  api("/removal").then(function (r) {
    if (state.setupStep !== "remove") return;
    if (r.job.running) return removing();
    chooseRemoval(r, {});
  }).catch(function (e) { if (state.setupStep === "remove") $("s-msg").textContent = e.message; });
}

function chooseRemoval(r, pick) {
  var list = el("div", "opts");
  var opt = function (key, title, one, many, none) {
    var n = r[key].count, b = el("button", "opt tick" + (n ? " f" : " off") + (pick[key] ? " sel" : ""));
    b.appendChild(el("strong", "", title));
    b.appendChild(el("span", "", n ? n + " " + (n === 1 ? one : many) + ", " + mb(r[key].size) : none));
    if (n) b.addEventListener("click", function () {
      pick[key] = !pick[key];
      b.classList.toggle("sel", pick[key]);
      b.setAttribute("aria-pressed", String(!!pick[key]));
    });
    b.setAttribute("aria-pressed", String(!!pick[key]));
    list.appendChild(b);
  };
  opt("games", "Delete games", "game", "games", r.drive_away ? "the games drive isn’t plugged in" : "none on this TV");
  opt("bios", "Delete BIOS files", "file", "files", "none added by Parlorcade");
  opt("cores", "Delete emulators", "emulator", "emulators", "none added by Parlorcade");
  setupFrame(null, "Remove Parlorcade", [
    el("p", "lead", "Parlorcade stops, signs out of RomM and RetroAchievements, and puts RetroArch back as it was. " +
      "Tick anything you also want deleted."),
    list,
    el("p", "small", "Saves are always kept. So is everything on your RomM server, and any BIOS file or emulator RetroArch had before." +
      (r.drive ? " Games left on the USB drive stay there, but RetroArch can’t open them without Parlorcade." : ""))
  ], [button("Cancel", "", setupBack), button("Continue", "primary", function () { confirmRemoval(r, pick); })]);
}

function confirmRemoval(r, pick) {
  var parts = [];
  var add = function (key, one, many) { if (pick[key]) parts.push(r[key].count + " " + (r[key].count === 1 ? one : many)); };
  add("games", "game", "games"); add("bios", "BIOS file", "BIOS files"); add("cores", "emulator", "emulators");
  var last = parts.pop(), what = parts.length ? parts.join(", ") + " and " + last : last;
  setupFrame(null, "Remove Parlorcade from this TV?", [
    el("p", "lead", what ? "This also deletes " + what + " from the TV. That can’t be undone here."
                         : "Games, BIOS files and emulators stay where they are.")
  ], [button("Keep Parlorcade", "primary", setupBack), button("Remove", "danger", function () {
    state.setupStep = "removing";
    setupFrame(null, "Removing Parlorcade", [el("p", "lead", "One moment…")], []);
    stopInstalling().then(function () {
      return api("/removal", { games: !!pick.games, bios: !!pick.bios, cores: !!pick.cores });
    }).then(removing, function (e) {
      state.setupStep = "remove";
      confirmRemoval(r, pick);
      $("s-msg").textContent = e.message;
    });
  })]);
}

function removing() {
  state.setupStep = "removing";
  var prog = el("div", "s-progress"), lost = 0;
  prog.innerHTML = '<div class="bar"><i></i></div><span></span>';
  setupFrame(null, "Removing Parlorcade", [el("p", "lead", "Leave the TV on, and the games drive plugged in. This can take a few minutes."), prog], []);
  var tick = function () {
    api("/removal").then(function (r) {
      var j = r.job;
      lost = 0;
      if (j.finished) return removed(j.notes);
      prog.querySelector("i").style.width = (j.total ? Math.round(100 * j.done / j.total) : 0) + "%";
      prog.querySelector("span").textContent = (j.step || "") + (j.total ? "  " + j.done + " / " + j.total : "");
      setTimeout(tick, 500);
    }).catch(function () {
      if (++lost < 5) return setTimeout(tick, 1000);
      removed(["The service went away before saying it was done. If anything looks wrong in RetroArch, open Parlorcade again, let it set itself up, and remove it once more."]);
    });
  };
  tick();
}

function removed(notes) {
  $("chips").innerHTML = "";  // signed out
  setupFrame(null, "One step left", [
    el("p", "lead", "Parlorcade has stopped and RetroArch is back as it was. Now uninstall the app itself.")
  ].concat(notes.map(function (n) { return el("p", "lead", n); }), [
    el("p", "small", "The app’s icon can take a few moments to disappear from the launcher. If you open Parlorcade again instead of uninstalling it, it sets itself up from the start.")
  ]), [button("Uninstall the app", "primary", function () {
    $("s-msg").textContent = "Uninstalling… The icon can take a few moments to disappear.";
    luna("luna://org.webosbrew.hbchannel.service/uninstall", { id: CONF.appId }).catch(function () {
      $("s-msg").textContent = "That didn’t work from here. Open the Homebrew Channel, choose Parlorcade and uninstall it there.";
    });
  })]);
}
