// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// The start of the app: which build this is, the calls to the service, and small helpers
// every other part uses.
"use strict";

// version.js (written by tools/build.sh) says which build this is; a copy run
// straight from app/ has none.
var CONF = window.PARLORCADE_BUILD || { version: "dev", port: 8765, preview: false, appId: "io.github.parlorcade.webos" };
var API = "http://127.0.0.1:" + CONF.port + "/app";
var PAGE = 60;
var KEY = { left: 37, up: 38, right: 39, down: 40, ok: 13, back: 461 };

var $ = function (id) { return document.getElementById(id); };
var state = { platforms: [], collections: [], view: null, items: [], total: 0, loading: false,
              detail: null, lastFocus: null };

// The service only answers the app: it sends key.js's key (the service writes
// key.js into the app's folder; web pages on the TV can't read it).
var APP_KEY = window.PARLORCADE_KEY || "";  // not KEY: that is the remote's key codes
// A fresh install or update has no key.js until the service writes it (within
// seconds): reload to pick it up, a few times at most.
function keyReload() {
  var n = 0;
  try { n = +sessionStorage.getItem("key-reloads") || 0; sessionStorage.setItem("key-reloads", n + 1); } catch (e) {}
  if (n < 3) setTimeout(function () { location.reload(); }, 3000);
}
function api(path, body) {
  var headers = { "X-Parlorcade-Key": APP_KEY };
  var opt = { headers: headers };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    opt.method = "POST"; opt.body = JSON.stringify(body);
  }
  return fetch(API + path, opt).then(function (r) {
    return r.json().then(function (j) {
      if (r.status === 403 && j.key) keyReload();
      else if (r.ok) try { sessionStorage.removeItem("key-reloads"); } catch (e) {}
      if (!r.ok) { var e = new Error(j.key ? "Starting up, one moment…" : j.error || ("HTTP " + r.status)); e.data = j; throw e; }
      return j;
    });
  });
}

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function gb(n) { return n >= 1e12 ? (n / 1e12).toFixed(1) + " TB" : (n / 1e9).toFixed(n >= 1e11 ? 0 : 1) + " GB"; }
function mb(n) { return n >= 1e9 ? gb(n) : n < 1e6 ? Math.max(1, Math.round(n / 1e3)) + " KB" : (n / 1e6).toFixed(n >= 1e8 ? 0 : 1) + " MB"; }
function img(url) { try { return url ? encodeURI(decodeURI(url)) : ""; } catch (e) { return url; } }  // a stray % in a name

var toastTimer;
function toast(msg, ms) {
  var t = $("toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(function () { t.hidden = true; }, ms || 3500);
}

function hostOf(url) { return (url || "").replace(/^https?:\/\//, "").replace(/\/.*$/, ""); }

function button(text, cls, fn) {
  var b = el("button", "btn f " + cls, text);
  b.addEventListener("click", fn);
  return b;
}
