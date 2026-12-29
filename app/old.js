// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// webOS 7 and older: say so instead of a broken page. Asks what the browser can
// do, not which version it is: `aspect-ratio` came with webOS 8's.
window.TOO_OLD = !(window.CSS && CSS.supports && CSS.supports("aspect-ratio", "1"));
if (window.TOO_OLD) {
  document.addEventListener("DOMContentLoaded", function () {
    document.body.innerHTML = '<div style="padding:300px 200px;font:36px/1.5 sans-serif;color:#fff;background:#140a24;height:1080px;box-sizing:border-box">' +
      '<b style="font-size:56px">This TV is too old for Parlorcade</b><br><br>' +
      'Parlorcade needs webOS 8 (also called webOS 23) or newer.<br>You can uninstall it in the Homebrew Channel.</div>';
  });
}
