// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Playing online: joining and hosting.
"use strict";

// Home-network hosts this TV can't join, so they don't just seem missing.
function otherHosts(list) {
  if (!list || !list.length) return "";
  var h = list[0];
  return " · " + (h.why === "core" ? "No " + h.core + " emulator here for " : "No exact match in your library for ") +
    (h.game || "the game") + ", hosted by " + h.host + (list.length > 1 ? ", and " + (list.length - 1) + " more" : "");
}

function joinRoom() {
  var r = state.detail, room = state.room, pw = $("d-pass");
  $("d-msg").textContent = "";
  toast("Joining " + room.host + "…");
  api("/netplay/join", { room_id: room.id, password: pw ? pw.value : "" })
    .catch(function (e) { $("d-msg").textContent = e.message; });
}

function hostOptions() {
  var r = state.detail, a = $("d-actions");
  var code = String(1000 + Math.floor(Math.random() * 9000));
  var nick = state.nickname || (state.status && state.status.name) || "this TV";
  a.innerHTML = "";
  a.classList.remove("address");
  a.classList.add("choices");
  $("d-msg").textContent = "";
  function choice(title, line, fn) {
    var b = button("", "choice", fn);
    b.appendChild(el("strong", "", title));
    b.appendChild(el("span", "", line));
    a.appendChild(b);
  }
  // The internet choices go through libretro's relay: no router setup.
  choice("Private room", "Over the internet, with the code " + code, function () { host(code); });
  choice("Open room", "Over the internet, listed for anyone as “" + nick + "”", function () { host(""); });
  choice("Home network", "Devices in this house, like handhelds", function () { host("", true); });
  choice("Join by address", "Join a game another device is hosting", joinAddress);
  choice("Back", "", function () { renderActions(); });
  focus(a.firstChild);
}

// Join a host that isn't in the lobby: a handheld on the home network, or a
// friend who gave their address. The last address is remembered.
function joinAddress() {
  var r = state.detail, a = $("d-actions");
  a.innerHTML = "";
  a.classList.remove("choices");
  a.classList.add("address");
  var addr = el("input", "pw f"); addr.type = "text"; addr.id = "d-addr";
  addr.placeholder = "Address";
  addr.value = localStorage.getItem("parlorcade-join-address") || "";
  var pw = el("input", "pw f"); pw.type = "text"; pw.id = "d-pass"; pw.placeholder = "Password, if any";
  a.appendChild(addr);
  a.appendChild(pw);
  a.appendChild(button("Join", "primary", function () {
    var v = addr.value.trim();
    if (!v) { $("d-msg").textContent = "Type the address the other device shows."; return focus(addr); }
    $("d-msg").textContent = "";
    api("/netplay/address", { rom_id: r.id, address: v, password: pw.value }).then(function () {
      localStorage.setItem("parlorcade-join-address", v);  // only one that worked
      toast("Joining " + v + "…");
    }).catch(function (e) { $("d-msg").textContent = e.message; });
  }));
  a.appendChild(button("Back", "", hostOptions));
  $("d-msg").textContent = "Start " + r.name + " hosting on the other device first, with RetroArch's own Netplay menu. " +
    "Its address (like 10.0.0.50) is in its Wi-Fi or network settings.";
  focus(addr.value ? a.children[2] : addr);
}

function host(code, home) {
  var r = state.detail;
  toast("Hosting " + r.name + (code ? " · code " + code : home ? " on your home network" : "") + "…");
  api("/netplay/host", { rom_id: r.id, password: code, network: home ? "home" : "" }).then(function (res) {
    $("d-msg").textContent = (home
      ? "Hosting on your home network. Friends join from RetroArch's Netplay menu: LAN search, or the address " + (res.address || "of this TV") + "."
      : "Hosting as “" + res.nickname + "”" + (code ? " with code " + code : "") + ". Friends join from RetroArch's Netplay menu.") +
      " If their screen doesn't match yours, choose Restart in RetroArch here.";
  }).catch(function (e) { $("d-msg").textContent = e.message; });
}
