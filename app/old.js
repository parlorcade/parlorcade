// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// Older TVs. Asks what the browser can do, not which version it is.
//   no `aspect-ratio` (before webOS 23): old.css lays things out the older way
//   no `display: grid` (webOS 4 and older): too old; say so instead of a mess.
//     webOS 5 to 7 are too old for the service, and install.sh says so
(function () {
  var can = function (p, v) { return !!(window.CSS && CSS.supports && CSS.supports(p, v)); };
  window.TOO_OLD = !can("display", "grid");
  if (window.TOO_OLD) {
    document.addEventListener("DOMContentLoaded", function () {
      document.body.innerHTML = '<div style="padding:300px 200px;font:36px/1.5 sans-serif;color:#fff;background:#140a24;height:1080px;box-sizing:border-box">' +
        '<b style="font-size:56px">This TV is too old for Parlorcade</b><br><br>Its web browser can\u2019t show the app. ' +
        'Parlorcade needs webOS 8 (also called webOS 23) or newer.<br>You can uninstall it in the Homebrew Channel.</div>';
    });
  } else if (!can("aspect-ratio", "1")) {
    var l = document.createElement("link");
    l.rel = "stylesheet"; l.href = "old.css";
    document.head.appendChild(l);
    // Moving the focus can nudge the whole page sideways here (webOS 5).
    document.addEventListener("scroll", function (e) {
      if (e.target === document || e.target === document.body) document.body.scrollLeft = document.documentElement.scrollLeft = 0;
    }, true);
    // Console's row of games doesn't follow the focus sideways here (webOS 6).
    document.addEventListener("focus", function (e) {
      var g = document.getElementById("grid"), c = e.target;
      if (!g || c.parentNode !== g || getComputedStyle(g).display !== "flex") return;
      setTimeout(function () {
        var a = g.getBoundingClientRect(), b = c.getBoundingClientRect();
        if (b.left < a.left + 18) g.scrollLeft -= a.left + 18 - b.left;
        else if (b.right > a.right - 18) g.scrollLeft += b.right - a.right + 18;
      }, 0);
    }, true);
  }
})();
