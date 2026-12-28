// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// A game's own page: install, play, remove.
"use strict";

// "Played 3 h 12 min, last 2 days ago": time on this TV, last play anywhere.
// Without a full minute on this TV: "Last played 2 days ago".
function playedText(r) {
  var out = [];
  var m = Math.round((r.played && r.played.ms || 0) / 60000);
  if (m) {
    out.push("Played " + (m < 60 ? m + " min" : Math.floor(m / 60) + " h " + (m % 60) + " min"));
  }
  var last = r.last_played || (r.played && r.played.last);
  if (last) {
    var days = Math.floor((Date.now() - Date.parse(last)) / 86400000);
    out.push((m ? "last " : "Last played ") + (days <= 0 ? "today" : days === 1 ? "yesterday" : days + " days ago"));
  }
  return out.join(", ");
}

function openDetail(id, from) {
  state.lastFocus = from;
  state.room = from && from.item && from.item.room || null;
  $("detail").hidden = false;
  // What the list knows already, until the service answers with the rest.
  var known = from && from.item || (from === $("resume") && (state.heroItem || state.resume)) || {};
  $("d-name").textContent = known.name || "";
  $("d-platform").textContent = known.platform || "";
  detailCover(known.cover);
  ["d-meta", "d-summary", "d-msg"].forEach(function (k) { $(k).textContent = ""; });
  $("d-actions").innerHTML = ""; $("d-shots").innerHTML = "";
  $("d-progress").hidden = true;
  $("d-ach").hidden = true; $("d-ach").innerHTML = ""; $("d-shots").hidden = false;
  var open = state.opened = {};  // closed, or another game opened, before the answer came: drop it
  api("/rom/" + id).then(function (r) {
    if (state.opened !== open) return;
    state.detail = r;
    if (r.cover && r.cover !== known.cover) {  // the large one takes over once it's there
      var pic = new Image();
      pic.onload = function () { if (state.opened === open) detailCover(r.cover); };
      pic.src = img(r.cover);
    }
    $("d-platform").textContent = r.platform || "";
    $("d-name").textContent = r.name;
    var meta = [];
    if (r.year) meta.push(r.year);
    if (r.genres && r.genres.length) meta.push(r.genres.slice(0, 3).join(", "));
    if (r.size) meta.push(mb(r.size));
    var played = playedText(r);
    if (played) meta.push(played);
    $("d-meta").textContent = meta.join("  ·  ");
    $("d-summary").textContent = r.summary || "";
    (r.screenshots || []).forEach(function (s) {
      var i = el("img");  // unseen until it's loaded, but its place is kept
      i.onload = function () { i.className = "in"; };
      i.src = img(s);
      $("d-shots").appendChild(i);
    });
    renderAchStrip(r.achievements);
    renderActions();
    watchQueue();
  }).catch(function (e) { if (state.opened === open) $("d-msg").textContent = e.message; });
}

function detailCover(url) {
  if (url) $("d-cover").src = img(url);
  else $("d-cover").removeAttribute("src");
}

function renderActions(busy) {
  var r = state.detail, a = $("d-actions");
  a.innerHTML = "";
  a.classList.remove("choices", "address");
  if (!r) return;
  if (!r.supported) {
    $("d-msg").textContent = "Parlorcade has no emulator for " + (r.platform || "this system") +
      " on LG TVs yet, so this game can’t be installed or played here.";
  } else if (r.installed && state.room) {
    var room = state.room;
    if (room.password) {
      var pw = el("input", "pw f"); pw.type = "text"; pw.id = "d-pass"; pw.placeholder = "Room password";
      a.appendChild(pw);
    }
    a.appendChild(button("Join " + room.host, "primary", joinRoom));
    a.appendChild(button("Play alone", "", play));
    $("d-msg").textContent = room.same_version ? "" : room.lan
      ? "If the screens don't match once you've joined, choose Restart in RetroArch on " + room.host + "." :
      room.host + " uses a different " + room.core + " version, so joining may not work.";
  } else if (r.installed) {
    a.appendChild(button("Play", "primary", play));
    a.appendChild(button("Play online", "", hostOptions));
    a.appendChild(button("Remove from TV", "danger", removeGame));
    if (!r.core_ok) $("d-msg").textContent = "Its RetroArch core isn't installed, so it won't start yet.";
  } else if (!busy) {
    a.appendChild(button("Install to TV", "primary", install));
    if (state.room) $("d-msg").textContent = "Install it first, then you can join " + state.room.host + ".";
  }
  if (r.trailer) a.appendChild(button("Trailer", "", trailer));
  a.appendChild(button("Back", "", closeDetail));
  focus(a.firstChild);
}

function trailer() {
  var r = state.detail;
  $("d-msg").textContent = "";
  toast("Opening the " + r.name + " trailer…");
  api("/trailer", { rom_id: r.id }).catch(function (e) {
    $("toast").hidden = true;
    if (state.detail === r) $("d-msg").textContent = e.message; else toast(e.message, 8000);
  });
}

function closeDetail() {
  $("ach").hidden = true;
  $("detail").hidden = true;
  state.detail = state.opened = null;
  if (state.lastFocus && document.body.contains(state.lastFocus)) focus(state.lastFocus);
  else focus($("grid").querySelector(".card") || $("rail").querySelector(".f"));
}

function install() {
  var r = state.detail;
  $("d-msg").textContent = "";
  api("/install", { rom_id: r.id }).then(function (req) {
    trackInstall(req, r.name);
    if (state.detail !== r) return;
    renderActions(true);
    showProgress("Waiting for the TV service…", 0);
  }).catch(function (e) { if (state.detail === r) $("d-msg").textContent = e.message; else toast(e.message); });
}

function showProgress(text, frac) {
  $("d-progress").hidden = false;
  $("d-progress").querySelector("i").style.width = Math.round(frac * 100) + "%";
  $("d-progress").querySelector("span").textContent = text;
}

// The open game's own install, if it has one (from watchQueue).
function detailQueue(reqs, p) {
  var r = state.detail;
  if (!r) return;
  var mine = reqs.filter(function (x) { return x.rom_id === r.id; }).pop();
  if (mine && BUSY[mine.status]) {
    if (p.rom_id === r.id && p.total) {
      showProgress(p.done < p.total ? "Downloading " + mb(p.done) + " of " + mb(p.total) : "Finishing…", p.done / p.total);
    } else showProgress(mine.status === "pending" ? "Queued…" : "Installing…", 0.02);
    if (!r.installed && $("d-actions").querySelector(".primary")) renderActions(true);
  } else if (!$("d-progress").hidden) {
    $("d-progress").hidden = true;
    if (mine && mine.status === "failed") $("d-msg").textContent = "Install failed: " + (mine.reason || "unknown");
    refreshDetail(r.id);
  }
}

function refreshDetail(id) {
  api("/rom/" + id).then(function (r) {
    if (!state.detail || state.detail.id !== id) return;
    state.detail = r;
    renderActions();
    markCard(id, r.installed);
  });
}

function markCard(id, installed) {
  Array.prototype.forEach.call($("grid").children, function (c) {
    if (!c.item || c.item.id !== id) return;
    c.item.installed = installed;
    var art = c.querySelector(".art"), b = art.querySelector(".badge");
    if (installed && !b && state.view.kind !== "installed") art.appendChild(el("span", "badge", "ON TV"));
    if (!installed && b) art.removeChild(b);
  });
  api("/platforms").then(function (p) { state.platforms = p; renderRail(); markRail(); });
}

function play() {
  var r = state.detail;
  $("d-msg").textContent = "";
  toast("Starting " + r.name + "…");
  api("/launch", { rom_id: r.id }).catch(function (e) { $("d-msg").textContent = e.message; });
}

function removeGame() {
  var r = state.detail, a = $("d-actions");
  a.innerHTML = "";
  $("d-msg").textContent = "Remove " + r.name + " from the TV? Saves are kept, and you can install it again any time.";
  a.appendChild(button("Remove", "primary", function () {
    a.innerHTML = "";
    $("d-msg").textContent = "Removing " + r.name + "… A large game takes a while, as its files are checked first.";
    api("/remove", { rom_id: r.id }).then(function () {
      toast(r.name + " removed from the TV");
      if (state.detail !== r) {  // moved on meanwhile
        if (state.view.kind === "installed" && !state.detail) openView({ kind: "installed" });
        return markCard(r.id, false);
      }
      $("d-msg").textContent = "";
      if (state.view.kind === "installed") {
        closeDetail();
        openView({ kind: "installed" });
        api("/platforms").then(function (p) { state.platforms = p; renderRail(); markRail(); });
        return;
      }
      refreshDetail(r.id);
    }).catch(function (e) {
      if (state.detail !== r) return toast("Couldn't remove " + r.name + ": " + e.message);
      renderActions();
      $("d-msg").textContent = e.message;
    });
  }));
  a.appendChild(button("Keep it", "", function () { $("d-msg").textContent = ""; renderActions(); }));
  focus(a.lastChild);
}
