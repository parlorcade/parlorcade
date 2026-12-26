// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Report this TV: a filled-in GitHub form as a QR code.
"use strict";

// The details a "Tested TV" issue needs, as a QR code of a filled-in GitHub
// form. The TV sends nothing: what's on screen is everything in the code.
// Opening it on a phone hands it to GitHub, and submitting the form publishes it.

var REPORT_FORM = "https://github.com/parlorcade/parlorcade/issues/new?template=tested-tv.yml";

function reportUrl(r) {
  var q = { title: "Tested TV: " + r.tv, tv: r.tv, system: r.system, chip: r.chip, versions: r.versions,
    checks: r.checks.map(function (c) { return c[0] + ": " + c[1]; }).join("; "), played: r.played, problem: r.problem };
  return REPORT_FORM + Object.keys(q).filter(function (k) { return q[k]; }).map(function (k) {
    return "&" + k + "=" + encodeURIComponent(q[k]).replace(/%20/g, "+").replace(/%2C/g, ",").replace(/%3A/g, ":").replace(/%3B/g, ";");
  }).join("");
}

function showReport(r, back) {
  var rows = el("dl", "rows"), qr = el("div", "qr big"), row = el("div", "pairing report"), side = el("div", "");
  var add = function (k, v, bad) { if (v) { rows.appendChild(el("dt", "", k)); rows.appendChild(el("dd", bad ? "bad" : "", v)); } };
  add("TV", r.tv);
  add("System", r.system);
  add("Chip", r.chip);
  add("Versions", r.versions);
  add("Working", r.checks.filter(function (c) { return c[1] === "yes"; }).map(function (c) { return c[0]; }).join(", "));
  r.checks.forEach(function (c) { if (c[1] !== "yes") add(c[0], c[1], !c[2]); });
  add("Played", r.played);
  add("Problem", r.problem, true);
  // Too much for a QR code (a long error, say): shorten the long parts, then leave them out.
  var code = qrSvg(reportUrl(r), "QR code of a filled-in report"), less = [200, 0];
  while (!code && less.length) {
    var q = {}, n = less.shift();
    for (var k in r) q[k] = r[k];
    q.problem = (r.problem || "").slice(0, n); q.played = (r.played || "").slice(0, n);
    code = qrSvg(reportUrl(q), "QR code of a filled-in report");
  }
  qr.innerHTML = code; qr.hidden = !code;
  side.appendChild(el("p", "small", code ? "Scan this to open a filled-in form on GitHub, then add how games play. " +
    "Everything in it is shown here. GitHub gets it when you open the form, and it’s public once you submit it."
    : "Copy these lines into a report at " + REPORT_FORM.replace(/^https:\/\//, "").replace(/\/issues.*/, "/issues") + "."));
  side.appendChild(rows);
  row.appendChild(qr); row.appendChild(side);
  setupFrame(null, "Report this TV", [row], [button("Back", "primary", back)]);
}

function stepReport() {
  setupFrame(null, "Report this TV", [el("p", "lead", "Checking this TV…")], [button("Back", "primary", setupBack)]);
  api("/report").then(function (r) { if (state.setupStep === "report") showReport(r, setupBack); })
    .catch(function (e) { if (state.setupStep === "report") $("s-msg").textContent = e.message; });
}

// Without the service (it couldn't be installed, which is worth reporting):
// what the app can find out by itself.
function reportWithoutService(problem) {
  var back = function () { state.installTried = false; start(); };
  var quiet = function (e) { return {}; };
  var sh = "grep -m1 'CPU part' /proc/cpuinfo; uname -rm; grep MemTotal /proc/meminfo; python3 -V 2>&1 || echo no python3";
  Promise.all([
    luna("luna://com.webos.service.tv.systemproperty/getSystemInfo",
      { keys: ["modelName", "sdkVersion", "firmwareVersion", "boardType"] }).catch(quiet),
    luna("luna://org.webosbrew.hbchannel.service/exec", { command: sh }).catch(quiet)
  ]).then(function (got) {
    var tv = got[0], root = typeof got[1].stdoutString === "string";
    var lines = (got[1].stdoutString || "").trim().replace(/[ \t]+/g, " ").split("\n").join(", ");
    showReport({ tv: (tv.modelName || "unknown").split(".")[0],
      system: "webOS " + (tv.sdkVersion || "unknown") + ", firmware " + (tv.firmwareVersion || "unknown"),
      chip: (tv.boardType || "unknown chip").split("_")[0] + (lines ? ", " + lines : ""),
      versions: "Parlorcade " + CONF.version,
      checks: [["Root through Homebrew Channel", root ? "yes" : "no", root], ["Service installed", "no", false]],
      played: "", problem: problem.slice(0, 160) }, back);
  });
}
