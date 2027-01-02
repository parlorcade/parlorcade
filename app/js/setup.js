// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Setup, one step at a time, and "This TV", which shows the same choices later.
"use strict";

var STEPS = [["server", "Server"], ["name", "Name"], ["pair", "Pair"], ["retroarch", "RetroArch"], ["storage", "Storage"], ["cores", "Emulators"],
             ["cheevos", "Achievements"], ["done", "Done"]];

function setupScreen() {
  $("main").hidden = true; $("pair").hidden = true; $("detail").hidden = true; $("setup").hidden = false;
}

function setupFrame(step, title, body, actions, msg) {
  var steps = $("s-steps"); steps.innerHTML = "";
  if (step) {
    var at = STEPS.map(function (x) { return x[0]; }).indexOf(step);
    STEPS.forEach(function (x, i) {
      steps.appendChild(el("span", "step" + (i < at ? " past" : i === at ? " cur" : ""), (i + 1) + "  " + x[1]));
    });
  }
  $("s-title").textContent = title;
  var b = $("s-body"); b.innerHTML = "";
  body.forEach(function (n) { b.appendChild(n); });
  var a = $("s-actions"); a.innerHTML = "";
  actions.forEach(function (n) { a.appendChild(n); });
  $("s-msg").textContent = msg || "";
  focus(b.querySelector(".f") || a.querySelector(".f"));
}

function showSetup(step) {
  $("main").hidden = true;  // closeStatus shows it again
  $("pair").hidden = true; $("detail").hidden = true; $("setup").hidden = false;
  if (step) state.setupStep = step;
  placeRail();
  api("/status").then(function (s) { state.status = s; chips(s); }).catch(function () {});
  return api("/setup").then(function (info) {
    state.setup = info;
    if (step === "status" && state.setupStep !== step) return;  // already left by the menu
    step = step || state.setupStep || "server";
    state.setupStep = step;
    ({ server: stepServer, retroarch: stepRetroarch, tools: stepTools, name: stepName, pair: stepPair, storage: stepStorage, cores: stepCores, cheevos: stepCheevos,
       done: stepDone, status: stepStatus, look: stepLook, builds: stepBuilds, report: stepReport, saves: stepSaves, conflicts: stepConflicts, remove: stepRemove })[step](info);
  }).catch(function (e) {
    setupFrame(null, "Can't reach the Parlorcade service", [el("p", "lead", e.message)],
      [button("Try again", "primary", function () { showSetup(step); })]);
  });
}

// Back: the previous step, or from "This TV" back to the library.
function setupBack() {
  var step = state.setupStep;
  if (step === "status") { closeStatus(); return true; }
  if (step === "removing") return true;  // it can't be stopped halfway
  if (step === "look" || step === "builds" || step === "report" || step === "saves" || step === "conflicts" || step === "remove") { showSetup("status"); return true; }
  if (step === "saves-delete" || step === "saves-use") { showSetup("saves"); return true; }
  if (step === "conflict") { state.conflictBack(); return true; }
  if (step === "server" && state.setup && state.setup.setup_done) { showSetup("status"); return true; }
  if (step === "retroarch" && state.raFrom === "status") { state.raFrom = null; showSetup("status"); return true; }
  if (step === "tools") { showSetup(state.toolsFrom === "status" ? "status" : "storage"); return true; }
  if (step === "cheevos" && state.cheevosFrom === "status") { state.cheevosFrom = null; showSetup("status"); return true; }
  var i = STEPS.map(function (x) { return x[0]; }).indexOf(step);
  // Back skips Pair once paired.
  if (i > 0) { showSetup(STEPS[STEPS[i - 1][0] === "pair" && state.status && state.status.paired ? i - 2 : i - 1][0]); return true; }
  return false;
}

function closeStatus() {
  state.setupStep = state.tvOption = null;
  $("setup").hidden = true;
  if ($("rail").firstChild && !(state.status && state.status.saves)) {
    $("main").hidden = false;
    placeRail();
    focus($("rail").querySelector("[data-view=tv]") || $("rail").querySelector(".f"));
  } else start();
}

function stepServer(info) {
  var input = el("input", "pw wide f");
  input.id = "s-server"; input.value = info.server || ""; input.maxLength = 200;
  input.placeholder = "romm.example.com"; input.autocomplete = "off";
  input.setAttribute("autocapitalize", "off"); input.spellcheck = false;
  var next = function (sure) {  // sure: what the owner has said yes to
    sure = sure || {};
    var typed = input.value;
    $("s-msg").textContent = "Checking " + (typed.trim() || "…") + "…";
    api("/setup", { server: typed, "switch": !!sure.sw, open: !!sure.open }).then(function (i) {
      if (i.server_note) toast(i.server_note);
      return api("/status");
    }).then(function (s) {
      state.status = s;
      chips(s);
      showSetup("name");
    }).catch(function (e) {
      if (e.data && e.data["switch"]) return confirmSwitch(e.data, function () { next({ sw: true, open: sure.open }); });
      if (e.data && e.data.open) return confirmOpen(e.data.open, function () { next({ sw: sure.sw, open: true }); });
      $("s-msg").textContent = e.message;
    });
  };
  input.addEventListener("keydown", function (e) { if (e.keyCode === KEY.ok) { e.preventDefault(); next(); } });
  setupFrame("server", "Welcome to Parlorcade. Let’s set up this TV.", [
    el("p", "lead", "Which RomM server should this TV use? Type the address you open RomM at in a browser."),
    input,
    el("p", "small", "https:// is added if you leave it out. On your home network an address like " +
      "192.168.1.20:8080 works too. Needs RomM 5.5 or newer.")
  ], [button("Next", "primary", function () { next(); })].concat(
       state.setup && state.setup.setup_done ? [button("Back", "", function () { showSetup("status"); })] : []));
  // A preset address only needs confirming: start on Next. Otherwise on the
  // field, which opens the on-screen keyboard.
  focus(input.value ? $("s-actions").firstChild : input);
}

function confirmOpen(url, go) {
  setupFrame("server", "Go on without encryption?", [
    el("p", "lead", hostOf(url) + " only answers over plain http://. Anyone on the same network could read what the TV sends, " +
      "including the token that lets it into your RomM account."),
    el("p", "small", "That can be fine on a home network you trust. Don't do it for a server on the internet: give it https:// first.")
  ], [button("Go back", "primary", function () { showSetup("server"); }), button("Use it anyway", "danger", go)]);
}

function confirmSwitch(d, go) {
  var cur = state.setup && state.setup.server;
  setupFrame("server", "Switch to " + hostOf(d["switch"]) + "?", [
    el("p", "lead", "This TV is paired with " + hostOf(cur) + ". Switching pairs it with the new server instead."),
    el("p", "small", "Games already on the TV stay on it. If it has saves, you choose what happens to them " +
      "once it's paired, before anything is sent."),
    el("p", "small", "The pairing and list of installed games for " + hostOf(cur) + " are kept aside and come back if you switch back.")
  ], [button("Keep " + hostOf(cur), "primary", function () { showSetup("server"); }),
      button("Switch server", "danger", go)]);
}

function stepName(info) {
  var input = el("input", "pw wide f");
  input.id = "s-name"; input.value = info.name; input.maxLength = 40;
  var next = function () {
    api("/setup", { name: input.value }).then(function (i) {
      $("device").textContent = i.name.toUpperCase();
      return api("/status");
    }).then(function (s) {
      state.status = s;
      if (s.paired) afterPairing(s); else showSetup("pair");
    }).catch(function (e) { $("s-msg").textContent = e.message; });
  };
  input.addEventListener("keydown", function (e) { if (e.keyCode === KEY.ok) { e.preventDefault(); next(); } });
  setupFrame("name", "Name this TV", [
    el("p", "lead", "It’s how the TV shows up in RomM’s devices and the netplay lobby."),
    input,
    el("p", "small", "RomM server: " + hostOf(info.server))
  ], [button("Next", "primary", next), button("Back", "", setupBack)]);
  // Start on Next: focusing the field opens the on-screen keyboard over it.
  focus($("s-actions").firstChild);
}

function afterPairing(s) {
  var next = function () { showSetup("retroarch"); };
  if (s.saves) askSaves(s.saves, next); else next();
}

function stepPair(info) {
  var code = el("div", "code", "····"); code.id = "s-code";
  var url = el("p", "url"); url.id = "s-url";
  var note = el("p", "small"); note.id = "s-note";
  var qr = el("div", "qr"), row = el("div", "pairing"), side = el("div", "");
  [el("p", "lead", "Scan this with your phone's camera, sign in to RomM if it asks, and approve the code. " +
    "Saves, play time and favorites are then yours."),
    code, el("p", "small", "No camera? Open this link on any phone or computer:"), url, note
  ].forEach(function (x) { side.appendChild(x); });
  row.appendChild(qr); row.appendChild(side);
  setupFrame("pair", "Pair with your RomM account", [row], [button("Back", "", function () { showSetup("name"); })]);
  var ask = function () {  // for a new code; if RomM doesn't answer, say so and keep trying
    api("/pair", {}).then(function () { setTimeout(poll, 1000); })
      .catch(function (e) { note.textContent = e.message; setTimeout(poll, 5000); });
  };
  var poll = function () {
    if (state.setupStep !== "pair" || $("setup").hidden) return;
    api("/status").then(function (s) {
      state.status = s;
      if (s.paired) return afterPairing(s);
      var p = s.pairing;
      if (p && p.error) { note.textContent = p.error; setTimeout(ask, 5000); return; }
      if (!p || (p.expires_at && p.expires_at * 1000 < Date.now())) return ask();
      code.textContent = p.user_code;
      showLink(qr, url, p.url);
      var mins = Math.max(0, Math.round((p.expires_at * 1000 - Date.now()) / 60000));
      note.textContent = "The code expires in " + mins + " min; this screen moves on by itself.";
      setTimeout(poll, 3000);
    }).catch(function () { setTimeout(poll, 5000); });
  };
  poll();
}

function stepStorage(info) {
  var st = info.storage, list = el("div", "opts");
  var choose = function (v, sure) {
    if (st.games && v !== (st.uuid || "internal") && !sure) return confirmStorage(st, function () { choose(v, true); });
    api("/setup", { storage: v }).then(function () { state.toolsFrom = null; showSetup(v === "internal" ? "cores" : "tools"); })
      .catch(function (e) { $("s-msg").textContent = e.message; });
  };
  var opt = function (title, sub, v, on) {
    var b = el("button", "opt f" + (on ? " sel" : ""));
    b.appendChild(el("strong", "", title));
    b.appendChild(el("span", "", sub));
    b.addEventListener("click", function () { choose(v); });
    list.appendChild(b);
  };
  st.drives.forEach(function (d) {
    opt("USB drive" + (d.label ? " “" + d.label + "”" : ""), gb(d.free) + " free of " + gb(d.total) + " · " + d.fs,
        d.uuid, st.uuid === d.uuid);
  });
  opt("This TV’s own storage", gb(st.internal.free) + " free. Fine for a handful of small games.", "internal", !st.uuid);
  var gone = st.uuid && !st.drives.some(function (d) { return d.uuid === st.uuid; });
  setupFrame("storage", "Where should games go?", [
    el("p", "lead", st.drives.length ? "A USB drive is best. Games stay on it, and RomM keeps the master copy."
                                     : "No USB drive is plugged in. Plug one in to use it, or use the TV’s own storage."),
    list
  ], [button("Back", "", setupBack)], gone ? "The drive chosen before isn’t plugged in." : "");
  if (st.uuid && !gone) focus(list.querySelector(".sel"));
}

// Games aren't moved to a new place, so say what that means first.
function confirmStorage(st, go) {
  var many = st.games !== 1;
  setupFrame("storage", "Keep games somewhere else?", [
    el("p", "lead", "The " + (many ? st.games + " games" : "game") + " on this TV " + (many ? "stay where they are" : "stays where it is") +
      ". New games go to the new place."),
    el("p", "small", (many ? "The old ones still open" : "The old one still opens") + " from here; one on a USB drive needs that drive plugged in. " +
      "To move a game, remove it and install it again.")
  ], [button("Keep it as it is", "primary", function () { showSetup("storage"); }), button("Change it", "danger", go)]);
}

// RetroArch runs the games. If it's missing, Homebrew Channel installs it from
// the webosbrew repository (the service drives it and reports progress).
function stepRetroarch(info) {
  var ra = info.retroarch, j = ra.job, fromStatus = state.raFrom === "status";
  var step = fromStatus ? null : "retroarch";
  var next = function () { if (fromStatus) { state.raFrom = null; showSetup("status"); } else showSetup("storage"); };
  var connect = function () {
    $("s-msg").textContent = "";
    api("/setup/retroarch", {}).then(function () { if (ra.installed) next(); else showSetup("retroarch"); })
      .catch(function (e) { $("s-msg").textContent = e.message; });
  };
  var changes = el("p", "small", "Parlorcade turns on RetroArch’s Cloud Sync with your RomM, and makes Select + Start open its menu. " +
    "Closing a game brings you back here. RetroArch’s own program isn’t changed. " +
    "Your own settings are kept and come back when you use Remove Parlorcade, under This TV.");
  if (ra.installed && !ra.connected) {
    setupFrame(step, "Connect RetroArch", [
      el("p", "lead", "RetroArch " + (ra.version || "") + " is on this TV. It runs the games. Nothing in it has been changed yet."),
      changes
    ], [button("Connect RetroArch", "primary", connect), button("Back", "", setupBack)]);
    return;
  }
  if (ra.installed) {
    setupFrame(step, "RetroArch", [
      el("p", "lead", "RetroArch " + (ra.version || "") + " is installed. It runs the games, and Parlorcade has set it up to sync saves.")
    ], [button(fromStatus ? "Done" : "Next", "primary", next), button("Back", "", setupBack)]);
    return;
  }
  if (j.running) {
    var prog = el("div", "s-progress");
    prog.innerHTML = '<div class="bar"><i></i></div><span></span>';
    setupFrame(step, "Installing RetroArch", [
      el("p", "lead", "Homebrew Channel is downloading RetroArch from the webosbrew repository and installing it."),
      prog], []);
    var tick = function () {
      if (state.setupStep !== "retroarch" || $("setup").hidden) return;
      api("/setup").then(function (i) {
        var k = i.retroarch.job;
        if (!k.running) return stepRetroarch(i);
        prog.querySelector("i").style.width = (k.progress == null ? (k.status === "Downloading" ? 5 : 100) : k.progress) + "%";
        prog.querySelector("span").textContent = (k.status || "") + (k.progress != null && k.status === "Downloading" ? "  " + k.progress + "%" : "");
        setTimeout(tick, 700);
      }).catch(function () { setTimeout(tick, 2000); });
    };
    tick();
    return;
  }
  setupFrame(step, "RetroArch", [
    el("p", "lead", "RetroArch runs the games, and it isn’t on this TV yet. Install it here: Homebrew Channel " +
      "fetches it from the webosbrew repository, about 5 MB."),
    changes,
    el("p", "small", "Or install RetroArch from the Homebrew Channel app yourself, then come back to this step.")
  ], [button("Install and connect", "primary", connect),
      button("Check again", "", function () { showSetup("retroarch"); }),
      button("Back", "", setupBack)],
    j.error ? "The install stopped: " + j.error : (j.status && j.status.indexOf("Preview") === 0 ? j.status : ""));
}

// Emulators, BIOS and artwork: inside the TV, or on the games drive next to the games.
function stepTools(info) {
  var t = info.tools, fromStatus = state.toolsFrom === "status", list = el("div", "opts");
  var after = function () { showSetup(fromStatus ? "status" : "cores"); };
  if (t.job.running) return toolsProgress(info);
  var drive = info.storage.drives.filter(function (d) { return d.uuid === info.storage.uuid; })[0];
  var here = t.where === "drive" || t.sizes.cores > 0;  // on a new TV nothing is chosen yet, so neither is marked
  var opt = function (title, sub, v, ok, why) {
    var b = el("button", "opt" + (ok ? " f" : " off") + (here && t.where === v ? " sel" : ""));
    b.appendChild(el("strong", "", title));
    b.appendChild(el("span", "", ok ? sub : why));
    if (ok) b.addEventListener("click", function () {
      if (v === t.where) return after();
      $("s-msg").textContent = "";
      api("/setup", { tools: v }).then(function (i) {
        if (i.tools.job.running) return toolsProgress(i);
        if (i.tools.job.error) return stepTools(i);  // it says why
        after();
      }).catch(function (e) { $("s-msg").textContent = e.message; });
    });
    list.appendChild(b);
  };
  opt("On the TV", mb(t.internal_free) + " free", "internal",
      t.internal_ok || (t.where === "internal" && (here || !t.drive_ok)),  // never a dead end: setup can go on with fewer emulators
      "Not enough room: " + mb(t.internal_free) + " free");
  opt("On the games drive", drive ? gb(drive.free) + " free" : "next to the games", "drive", t.drive_ok || t.where === "drive", t.drive_why || "");
  setupFrame(fromStatus ? null : "storage", "Emulators, BIOS and artwork", [
    el("p", "lead", "Where should RetroArch’s emulators, BIOS files and artwork go? The emulators take about " +
      mb(t.need.cores) + ", the BIOS files about " + mb(t.need.system) + ", and artwork about 1 MB for each game."),
    list,
    el("p", "small", "On the TV, RetroArch keeps working with the drive unplugged. On the drive, the TV’s own " +
      "space stays free, but without the drive RetroArch has no emulators. Changing it later moves the files.")
  ], [button("Back", "", setupBack)], t.job.error ? "Last move stopped: " + t.job.error : "");
  focus(list.querySelector(".opt.sel.f") || list.querySelector(".opt.f"));
}

function toolsProgress(info) {
  var j = info.tools.job, prog = el("div", "s-progress");
  prog.innerHTML = '<div class="bar"><i></i></div><span></span>';
  setupFrame(state.toolsFrom === "status" ? null : "storage", "Moving emulators, BIOS and artwork", [
    el("p", "lead", "Moving them " + (j.to === "drive" ? "onto the games drive" : "onto the TV") +
      ". Leave the drive plugged in; this takes a minute or two."), prog], []);
  var tick = function () {
    if (state.setupStep !== "tools" || $("setup").hidden) return;
    api("/setup").then(function (i) {
      var k = i.tools.job;
      if (!k.running) return k.error ? stepTools(i) : showSetup(state.toolsFrom === "status" ? "status" : "cores");
      prog.querySelector("i").style.width = Math.round(100 * k.done / Math.max(1, k.total)) + "%";
      prog.querySelector("span").textContent = k.done + " / " + k.total + "  " + (k.current || "");
      setTimeout(tick, 700);
    }).catch(function () { setTimeout(tick, 2000); });
  };
  tick();
}

// Each emulator that isn't on the TV yet, by the systems it plays, ticked unless
// it was left out before. Left out, it still comes with the first game that needs it,
// so one that games on the TV already need stays ticked.
function coreList(choices, pick, changed) {
  var list = el("div", "corelist");
  choices.forEach(function (c) {
    var b = el("button", "opt tick f"), text = el("div", "");
    text.appendChild(el("strong", "", c.systems.join(", ")));
    text.appendChild(el("span", "", coreName(c.core) +
      (c.needed ? " · needed by games on this TV" : "")));
    b.appendChild(text);
    b.show = function () {
      b.classList.toggle("sel", pick[c.core]);
      b.setAttribute("aria-pressed", String(pick[c.core]));
    };
    b.addEventListener("click", function () {
      if (c.needed) return;
      pick[c.core] = !pick[c.core]; b.show(); changed();
    });
    b.show();
    list.appendChild(b);
  });
  return list;
}

function stepCores(info) {
  var c = info.cores, ra = info.retroarch, body = [], actions = [], pick = {};
  var have = c.wanted - c.missing.length, choosing = c.choices.length && !c.job.running && ra.installed;
  c.choices.forEach(function (x) { pick[x.core] = !x.skipped; });
  var free = function () { return c.choices.filter(function (x) { return pick[x.core] && !x.needed; }).length; };
  var ticked = function () { return c.choices.filter(function (x) { return pick[x.core]; }).length; };
  if (!ra.installed) body.push(el("p", "lead", "RetroArch isn’t installed yet. Go back to the RetroArch step to install it."));
  else if (choosing) {
    body.push(el("p", "lead", (have ? plural(have, "emulator") + (have === 1 ? " is" : " are") + " installed. These aren’t yet"
                                    : "These are for the systems on your RomM server") +
      ". Untick any you don’t want: if you install a game for one later, its emulator comes with it."));
  } else {
    body.push(el("p", "big", c.wanted ? have + " of " + c.wanted + " emulators installed" : "No emulators needed yet"));
  }
  var prog = el("div", "s-progress"); prog.hidden = !c.job.running;
  prog.innerHTML = '<div class="bar"><i></i></div><span></span>';
  body.push(prog);
  var next = function () { showSetup("cheevos"); };
  if (choosing) {
    var go = button("", "primary", function () {
      var skip = c.choices.filter(function (x) { return !pick[x.core]; }).map(function (x) { return x.core; });
      api("/setup/cores", { skip: skip }).then(function () {
        if (skip.length === c.choices.length) return next();
        setTimeout(function () { showSetup("cores"); }, 500);
      }).catch(function (e) { $("s-msg").textContent = e.message; });
    });
    var all = button("", "", function () {
      var on = !free();
      c.choices.forEach(function (x) { pick[x.core] = on || !!x.needed; });
      Array.prototype.forEach.call(list.children, function (b) { b.show(); });
      changed();
    });
    var changed = function () {
      var n = ticked();
      go.textContent = n ? "Install " + plural(n, "emulator") : have ? "Next" : "Continue without emulators";
      all.textContent = free() ? "Untick all" : "Tick all";
    };
    var list = coreList(c.choices, pick, changed);
    changed();
    body.push(list);
    actions.push(go, all);
    if (c.missing.length) actions.push(button("Skip for now", "", next));
  } else {
    body.push(el("p", "small", (c.wanted ? "" : "Your RomM server has no games for systems Parlorcade can play yet. ") +
      "A system added later gets its emulator when you install its first game. " +
      "Emulators come from the same place RetroArch’s own updater uses; " +
      "BIOS files come from RomM when you install a game that needs one."));
    actions.push(button(c.missing.length ? "Skip for now" : "Next", c.missing.length ? "" : "primary", next));
  }
  actions.push(button("Back", "", setupBack));
  setupFrame("cores", "Emulators", body, actions);
  focus($("s-actions").firstChild);  // not the first emulator
  if (c.job.running) {
    var tick = function () {
      if (state.setupStep !== "cores" || $("setup").hidden) return;
      api("/setup").then(function (i) {
        var j = i.cores.job;
        if (!j.running) return showSetup("cores");
        prog.querySelector("i").style.width = Math.round(100 * j.done / Math.max(1, j.total)) + "%";
        prog.querySelector("span").textContent = j.done + " / " + j.total + "  " + (j.current || "").replace("_libretro.so", "");
        setTimeout(tick, 800);
      }).catch(function () { setTimeout(tick, 2000); });
    };
    tick();
  }
}

function stepDone(info) {
  var st = info.storage, drive = st.drives.filter(function (d) { return d.uuid === st.uuid; })[0];
  var rows = el("dl", "rows");
  var row = function (k, v) { rows.appendChild(el("dt", "", k)); rows.appendChild(el("dd", "", v)); };
  row("This TV", info.name);
  row("Games go to", drive ? "USB drive" + (drive.label ? " “" + drive.label + "”" : "") + ", " + gb(drive.free) + " free"
                           : "the TV’s own storage, " + gb(st.internal.free) + " free");
  row("Emulators", (info.cores.wanted - info.cores.missing.length) + " of " + info.cores.wanted);
  row("Achievements", info.achievements.signed_in ? "On, as " + info.achievements.username : "Off");
  row("Saves", "Sync with RomM, so they follow you to other devices");
  row("Installing", "Pick a game and press Install, or send it to this TV from RomM");
  setupFrame("done", "All set", [rows], [
    button("Start browsing", "primary", function () {
      api("/setup", { setup_done: true }).then(function () { state.setupStep = null; $("setup").hidden = true; start(); });
    }),
    button("Back", "", setupBack)
  ]);
}

// Which set of emulators: the one RetroArch's updater uses, or last night's.
function stepBuilds() {
  setupFrame(null, "Emulator builds", [el("p", "lead", "Looking up the latest builds…")], [button("Back", "", setupBack)]);
  api("/builds").then(function (b) {
    if (state.setupStep !== "builds") return;
    if (b.job.running) return buildsProgress();
    var list = el("div", "looks layouts"), failed = b.job.failed || [], set = b.sets[b.builds];
    var choose = function (v) {
      $("s-msg").textContent = "";
      api("/builds", { builds: v }).then(function (r) {
        if (r.updating) buildsProgress(); else showSetup("builds");
      }).catch(function (e) { $("s-msg").textContent = e.message; });
    };
    var opt = function (v, title, sub) {
      var s = b.sets[v], now = b.builds === v, day = s.date && s.date.split("-");
      var x = el("button", "look f" + (now ? " on" : ""));
      x.appendChild(el("strong", "", title + (now ? "  ✓" : "")));
      x.appendChild(el("span", "", sub));
      x.appendChild(el("span", "", s.error ? "Its server doesn’t answer right now." : "Newest from " +
        new Date(day[0], day[1] - 1, day[2]).toLocaleDateString("en-US", { month: "short", day: "numeric" }) + "."));
      x.addEventListener("click", function () { if (!now) choose(v); });
      list.appendChild(x);
    };
    opt("standard", "Standard", "From webosbrew, where RetroArch’s own updater gets them.");
    opt("nightly", "Nightly", "From libretro’s build server, made every night. The newest fixes, and sometimes new problems.");
    setupFrame(null, "Emulator builds", [
      el("p", "lead", "Which builds of the emulators should Parlorcade install? Changing it replaces the " +
        (b.installed ? plural(b.installed, "emulator") + " it installed here." : "ones it installs from now on.")),
      list,
      el("p", "small", "The two come from different places. Updating emulators inside RetroArch always gets webosbrew’s, " +
        "even with Nightly chosen here, and Parlorcade then leaves those alone."),
      el("p", "small", "You can change back at any time. In-game saves keep working, but a save state may not load in " +
        "the other set’s build, so Parlorcade asks before you play a game that has one. If a new build doesn’t load on this TV, the one you have stays." +
        (b.others ? " " + plural(b.others, "emulator") + " you added or updated in RetroArch won’t be changed." : ""))
    ], (set.outdated ? [button("Update " + plural(set.outdated, "emulator"), "primary", function () { choose(b.builds); })] : [])
      .concat(button("Back", "", setupBack)), failed.length ? "Didn’t install: " + failed.map(coreName).join(", ") + ". If there was an older one, it stays." : "");
    focus(list.querySelector(".on"));
  }).catch(function (e) { if (state.setupStep === "builds") $("s-msg").textContent = e.message; });
}

function coreName(so) { return so.replace("_libretro.so", "").replace(/_/g, " "); }

function buildsProgress() {
  var prog = el("div", "s-progress");
  prog.innerHTML = '<div class="bar"><i></i></div><span></span>';
  setupFrame(null, "Updating emulators", [el("p", "lead", "This goes on if you leave this screen. Wait for it before you start a game."), prog],
    [button("Back", "", setupBack)]);
  var tick = function () {
    if (state.setupStep !== "builds" || $("setup").hidden) return;
    api("/setup").then(function (i) {
      var j = i.cores.job;
      if (!j.running) return showSetup("builds");
      prog.querySelector("i").style.width = Math.round(100 * j.done / Math.max(1, j.total)) + "%";
      prog.querySelector("span").textContent = j.done + " / " + j.total + "  " + coreName(j.current || "");
      setTimeout(tick, 800);
    }).catch(function () { setTimeout(tick, 2000); });
  };
  tick();
}

// Settings on the left, each with what it's set to; help and facts on the right.
function stepStatus(info) {
  var s = state.status || {}, c = info.cores, ra = info.retroarch;
  var st = info.storage, drive = st.drives.filter(function (d) { return d.uuid === st.uuid; })[0];
  var left = el("div"), right = el("div"), page = el("div", "tv-page");
  page.appendChild(left); page.appendChild(right);
  var group = function (col, title) { col.appendChild(el("div", "rail-head", title)); };
  var option = function (col, name, value, open, bad) {
    var b = el("button", "look f");
    b.appendChild(el("strong", "", name));
    b.appendChild(el("span", bad ? "bad" : "", value));
    b.addEventListener("click", function () { state.tvOption = name; open(); });
    col.appendChild(b);
    if (state.tvOption === name) b.id = "tv-last";
  };
  group(left, "SETTINGS");
  option(left, "Achievements", info.achievements.signed_in ? "Signed in as " + info.achievements.username : "Not signed in",
    function () { state.cheevosFrom = "status"; showSetup("cheevos"); });
  option(left, "Look", lookName(LOOK) + (COLORS === "auto" ? ", its own colors" : ", " + themeName(COLORS) + " colors"),
    function () { showSetup("look"); });
  option(left, "Emulators, BIOS and artwork", (c.wanted - c.missing.length) + " of " + c.wanted + " emulators, " +
      (info.tools.where === "drive" ? "on the games drive" : "on the TV"),
    function () { state.toolsFrom = "status"; showSetup("tools"); }, c.missing.length > 0);
  option(left, "Emulator builds", c.builds === "nightly" ? "Nightly" : "Standard", function () { showSetup("builds"); });
  if (info.conflicts) option(left, "Saves that differ", plural(info.conflicts, "save") + " to choose between this TV and RomM",
    function () { showSetup("conflicts"); }, true);
  if (info.saves_aside.count) option(left, "Saves set aside", plural(info.saves_aside.count, "set") + ", " + mb(info.saves_aside.size),
    function () { showSetup("saves"); });
  option(left, "Change setup", "Server, name, where games go, and which emulators", function () { showSetup("server"); });

  group(right, "HELP");
  if (!ra.installed) option(right, "Install RetroArch", "Games need it to run",
    function () { state.raFrom = "status"; showSetup("retroarch"); }, true);
  option(right, "Report this TV", "Say how well it works here", function () { showSetup("report"); });
  option(right, "Remove Parlorcade", "Choose what goes with it", function () { showSetup("remove"); });

  group(right, "ABOUT");
  var rows = el("dl", "rows");
  var row = function (k, v, bad) { rows.appendChild(el("dt", "", k)); rows.appendChild(el("dd", bad ? "bad" : "", v)); };
  row("Name", info.name);
  row("RomM", hostOf(info.server) + (s.paired ? "" : ", not paired"), !s.paired);
  row("Games", st.uuid ? (drive ? "USB drive" + (drive.label ? " “" + drive.label + "”" : "") + ", " + gb(drive.free) + " free"
                                : "USB drive not plugged in") : "TV storage, " + gb(st.internal.free) + " free", st.uuid && !drive);
  row("RetroArch", !ra.installed ? "not installed" : ra.connected ? "set up for Parlorcade" : "not set up for Parlorcade yet", !ra.connected);
  if (state.watchProblem) row("Service", "running, but it won’t start again by itself if it stops: " + state.watchProblem, true);
  row("Version", CONF.version + (info.version === CONF.version ? "" : ", service " + info.version) + (info.preview ? " (preview)" : ""));
  right.appendChild(rows);
  setupFrame(null, "This TV", [page, el("p", "small about",
    "Parlorcade is free software (GPL-3.0), an unofficial client not affiliated with RomM.")], []);
  if ($("tv-last")) focus($("tv-last"));  // back from its page
}

// RetroAchievements: sign in once on the TV. The service swaps the password for a
// login token right away and gives RetroArch only the token.
function stepCheevos() {
  var fromStatus = state.cheevosFrom === "status";
  var step = fromStatus ? null : "cheevos";
  var next = fromStatus ? button("Done", "primary", setupBack)
                        : function (signed) { return button(signed ? "Next" : "Skip", signed ? "primary" : "", function () { showSetup("done"); }); };
  api("/achievements").then(function (c) {
    if (c.signed_in) {
      var rows = el("dl", "rows");
      var row = function (k, v) { rows.appendChild(el("dt", "", k)); rows.appendChild(el("dd", "", v)); };
      row("Signed in as", c.username);
      row("Hardcore", c.hardcore ? "On: no save states, rewind or slow motion" : "Off: save states work as usual");
      var hard = button(c.hardcore ? "Turn hardcore off" : "Turn hardcore on", "", function () {
        api("/achievements", { hardcore: !c.hardcore }).then(function () { showSetup("cheevos"); })
          .catch(function (e) { $("s-msg").textContent = e.message; });
      });
      var out = button("Sign out", "danger", function () {
        api("/achievements", { sign_out: true }).then(function () { showSetup("cheevos"); })
          .catch(function (e) { $("s-msg").textContent = e.message; });
      });
      setupFrame(step, "Achievements", [
        el("p", "lead", "RetroArch earns RetroAchievements for this account and shows each unlock on screen. " +
          "Game pages list every achievement with your progress."),
        rows
      ], [fromStatus ? next : next(true), hard, out].concat(fromStatus ? [] : [button("Back", "", setupBack)]),
        c.applied ? "" : "Takes effect the next time RetroArch starts.");
      return;
    }
    var user = el("input", "pw wide f"); user.id = "s-ra-user"; user.value = c.romm_username || "";
    user.placeholder = "RetroAchievements username"; user.autocomplete = "off";
    var pass = el("input", "pw wide f"); pass.id = "s-ra-pass"; pass.type = "password";
    pass.placeholder = "Password"; pass.autocomplete = "off";
    var signIn = function () {
      $("s-msg").textContent = "Signing in…";
      api("/achievements", { username: user.value, password: pass.value }).then(function () {
        pass.value = "";
        showSetup("cheevos");
      }).catch(function (e) { pass.value = ""; $("s-msg").textContent = e.message; });
    };
    [user, pass].forEach(function (i) {
      i.addEventListener("keydown", function (e) {
        if (e.keyCode === KEY.ok) { e.preventDefault(); if (i === user) focus(pass); else signIn(); }
      });
    });
    setupFrame(step, "Achievements", [
      el("p", "lead", "Optional. Sign in to RetroAchievements to earn achievements as you play. " +
        "The password is used once to sign in and isn’t kept on the TV."),
      user, pass,
      el("p", "small", "No account? Make one free at retroachievements.org. Without one, games play exactly the same.")
    ], [button("Sign in", "primary", signIn), fromStatus ? button("Back", "", setupBack) : next(false)]
       .concat(fromStatus ? [] : [button("Back", "", setupBack)]));
    // Start on the password when RomM already knows the username.
    if (user.value) focus(pass);
  }).catch(function (e) {
    setupFrame(step, "Achievements", [el("p", "lead", e.message)],
      [fromStatus ? next : next(false), button("Back", "", setupBack)]);
  });
}
