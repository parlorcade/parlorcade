// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Pairing with RomM: the screen with the code.
"use strict";

// The pairing link as a QR code and in full: RomM's page needs the code on the end.
function showLink(qr, text, url) {
  if (qr.url === url) return;  // polled every few seconds
  qr.url = url;
  qr.innerHTML = qrSvg(url, "QR code of the pairing link");
  text.textContent = url.replace(/^https:\/\//, "");  // http:// has to be typed
}

function showPair(s) {
  $("main").hidden = true;
  $("setup").hidden = true;
  $("pair").hidden = false;
  var p = s.pairing;
  if (!p || p.error || (p.expires_at && p.expires_at * 1000 < Date.now())) {
    if (p && p.error) {
      $("pair-note").textContent = p.error;
      $("pair-qr").innerHTML = ""; $("pair-qr").url = "";
      $("pair-retry").hidden = false;
      focus($("pair-retry"));
      return;
    }
    api("/pair", {}).then(function () { setTimeout(start, 1000); })
      .catch(function (e) { $("pair-note").textContent = e.message; setTimeout(start, 5000); });
    return;
  }
  $("pair-retry").hidden = true;
  $("pair-code").textContent = p.user_code;
  showLink($("pair-qr"), $("pair-url"), p.url);
  var mins = Math.max(0, Math.round((p.expires_at * 1000 - Date.now()) / 60000));
  $("pair-lead").textContent = s.signed_out ? "RomM signed this TV out. Your games and saves are still here: approve the code to pair it again."
    : "Scan this with your phone and approve the code";
  $("pair-note").textContent = "Code expires in " + mins + " min. This screen moves on by itself once approved.";
  setTimeout(start, 3000);
}

$("pair-retry").addEventListener("click", function () {
  $("pair-retry").hidden = true;
  api("/pair", {}).then(function () { setTimeout(start, 1000); })
    .catch(function (e) { $("pair-note").textContent = e.message; setTimeout(start, 5000); });
});
