// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later AND MIT
// A QR code encoder for the pairing link and the TV report: bytes, versions 1
// to 10 at error correction M (213 bytes) and up to 20 at L (858 bytes).
// qrMatrix(text) gives rows of booleans, or null if the text is too long;
// qrSvg(text) an <svg> with its white margin.
//
// Much of it follows Project Nayuki's QR Code generator library
// (https://www.nayuki.io/page/qr-code-generator-library), whose notice is:
//
// Copyright (c) Project Nayuki. (MIT License)
//
// Permission is hereby granted, free of charge, to any person obtaining a copy of
// this software and associated documentation files (the "Software"), to deal in
// the Software without restriction, including without limitation the rights to
// use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
// the Software, and to permit persons to whom the Software is furnished to do so,
// subject to the following conditions:
// - The above copyright notice and this permission notice shall be included in
// all copies or substantial portions of the Software.
// - The Software is provided "as is", without warranty of any kind, express or
// implied, including but not limited to the warranties of merchantability,
// fitness for a particular purpose and noninfringement. In no event shall the
// authors or copyright holders be liable for any claim, damages or other
// liability, whether in an action of contract, tort or otherwise, arising from,
// out of or in connection with the Software or the use or other dealings in the
// Software.
"use strict";

// Per version: check bytes in each block, and blocks. Level L only for texts
// too long for a version 10 code at level M.
var QR_LEVELS = {
  M: { bits: 0, check: [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26], blocks: [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5] },
  L: { bits: 1, check: [0, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28],
    blocks: [0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8] } };
var QR_MASKS = [
  function (r, c) { return (r + c) % 2 === 0; },
  function (r) { return r % 2 === 0; },
  function (r, c) { return c % 3 === 0; },
  function (r, c) { return (r + c) % 3 === 0; },
  function (r, c) { return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0; },
  function (r, c) { return r * c % 2 + r * c % 3 === 0; },
  function (r, c) { return (r * c % 2 + r * c % 3) % 2 === 0; },
  function (r, c) { return ((r + c) % 2 + r * c % 3) % 2 === 0; }];

function qrMul(a, b) {  // in GF(256), modulo x^8 + x^4 + x^3 + x^2 + 1
  var z = 0;
  for (var i = 7; i >= 0; i--) z = (z << 1) ^ ((z >> 7) * 0x11d) ^ ((b >> i & 1) * a);
  return z;
}

function qrCheck(data, n) {  // Reed-Solomon check bytes
  var gen = [], root = 1, i, j;
  for (i = 0; i < n; i++) gen.push(i === n - 1 ? 1 : 0);
  for (i = 0; i < n; i++) {
    for (j = 0; j < n; j++) gen[j] = qrMul(gen[j], root) ^ (j + 1 < n ? gen[j + 1] : 0);
    root = qrMul(root, 2);
  }
  var rem = gen.map(function () { return 0; });
  data.forEach(function (b) {
    var f = b ^ rem.shift();
    rem.push(0);
    for (j = 0; j < n; j++) rem[j] ^= qrMul(gen[j], f);
  });
  return rem;
}

function qrAlign(v) {  // where the small squares go, both ways
  if (v === 1) return [];
  var n = Math.floor(v / 7) + 2, step = Math.floor((v * 8 + n * 3 + 5) / (n * 4 - 4)) * 2, at = [6];
  for (var p = v * 4 + 10; at.length < n; p -= step) at.splice(1, 0, p);
  return at;
}

function qrRoom(v) {  // bytes in a code, data and check together
  var bits = (16 * v + 128) * v + 64;
  if (v >= 2) { var n = Math.floor(v / 7) + 2; bits -= (25 * n - 10) * n - 55; }
  if (v >= 7) bits -= 36;
  return Math.floor(bits / 8);
}

function qrBytes(text) {  // version, level and its interleaved bytes, or null
  var data = unescape(encodeURIComponent(text)).split("").map(function (c) { return c.charCodeAt(0); });
  var v, room, level, i;
  var fits = function (name) {
    level = QR_LEVELS[name];
    for (v = 1; v < level.check.length; v++) {
      room = qrRoom(v) - level.check[v] * level.blocks[v];
      if (data.length + (v < 10 ? 2 : 3) <= room) return true;
    }
  };
  if (!fits("M") && !fits("L")) return null;
  var check = level.check[v], count = level.blocks[v], short = Math.floor(room / count), longer = room % count;
  var bits = "";
  var put = function (value, n) { for (var k = n - 1; k >= 0; k--) bits += value >> k & 1; };
  put(4, 4);
  put(data.length, v < 10 ? 8 : 16);
  data.forEach(function (b) { put(b, 8); });
  put(0, Math.min(4, room * 8 - bits.length));
  while (bits.length % 8) bits += "0";
  var all = bits.match(/.{8}/g).map(function (b) { return parseInt(b, 2); });
  for (i = 0; all.length < room; i++) all.push(i % 2 ? 0x11 : 0xec);
  var blocks = [], at = 0;
  for (i = 0; i < count; i++) {
    var len = short + (i < count - longer ? 0 : 1);
    blocks.push(all.slice(at, at += len));
  }
  var checks = blocks.map(function (b) { return qrCheck(b, check); }), out = [];
  for (i = 0; i <= short; i++) blocks.forEach(function (b) { if (i < b.length) out.push(b[i]); });
  for (i = 0; i < check; i++) checks.forEach(function (c) { out.push(c[i]); });
  return { version: v, level: level.bits, bytes: out };
}

function qrPenalty(m) {
  var n = m.length, p = 0, dark = 0, r, c;
  var line = function (get) {
    var s = "", run = 0;
    for (var k = 0; k < n; k++) s += get(k) ? "1" : "0";
    (s.match(/0+|1+/g) || []).forEach(function (x) { run = x.length; if (run >= 5) p += run - 2; });
    for (k = 0; k + 11 <= n; k++) {
      var w = s.substr(k, 11);
      if (w === "10111010000" || w === "00001011101") p += 40;
    }
  };
  for (r = 0; r < n; r++) {
    line(function (k) { return m[r][k]; });
    line(function (k) { return m[k][r]; });
    for (c = 0; c < n; c++) {
      if (m[r][c]) dark++;
      if (r && c && m[r][c] === m[r - 1][c] && m[r][c] === m[r][c - 1] && m[r][c] === m[r - 1][c - 1]) p += 3;
    }
  }
  return p + Math.floor(Math.abs(dark * 20 - n * n * 10) / (n * n)) * 10;
}

function qrMatrix(text) {
  var code = qrBytes(text);
  if (!code) return null;
  var v = code.version, n = v * 4 + 17, base = [], fixed = [], r, c, i;
  for (r = 0; r < n; r++) { base.push([]); fixed.push([]); for (c = 0; c < n; c++) { base[r].push(false); fixed[r].push(false); } }
  var set = function (m, y, x, on) { m[y][x] = !!on; fixed[y][x] = true; };
  for (i = 0; i < n; i++) { set(base, 6, i, i % 2 === 0); set(base, i, 6, i % 2 === 0); }
  [[3, 3], [3, n - 4], [n - 4, 3]].forEach(function (f) {  // corner squares and their margin
    for (var y = -4; y <= 4; y++) for (var x = -4; x <= 4; x++) {
      var d = Math.max(Math.abs(y), Math.abs(x)), a = f[0] + y, b = f[1] + x;
      if (a >= 0 && a < n && b >= 0 && b < n) set(base, a, b, d !== 2 && d !== 4);
    }
  });
  var al = qrAlign(v), last = al.length - 1;
  al.forEach(function (y, yi) {
    al.forEach(function (x, xi) {
      if (!yi && !xi || !yi && xi === last || yi === last && !xi) return;  // the corners
      for (var a = -2; a <= 2; a++) for (var b = -2; b <= 2; b++) set(base, y + a, x + b, Math.max(Math.abs(a), Math.abs(b)) !== 1);
    });
  });
  if (v >= 7) {
    var rem = v;
    for (i = 0; i < 12; i++) rem = rem << 1 ^ (rem >> 11) * 0x1f25;
    var vb = v << 12 | rem;
    for (i = 0; i < 18; i++) {
      set(base, Math.floor(i / 3), n - 11 + i % 3, vb >> i & 1);
      set(base, n - 11 + i % 3, Math.floor(i / 3), vb >> i & 1);
    }
  }
  var format = function (m, mask) {
    var what = code.level << 3 | mask, f = what;
    for (var k = 0; k < 10; k++) f = f << 1 ^ (f >> 9) * 0x537;
    f = (what << 10 | f) ^ 0x5412;
    for (k = 0; k < 15; k++) {
      var on = f >> k & 1;
      if (k < 6) set(m, k, 8, on); else if (k < 8) set(m, k + 1, 8, on);
      else if (k === 8) set(m, 8, 7, on); else set(m, 8, 14 - k, on);
      if (k < 8) set(m, 8, n - 1 - k, on); else set(m, n - 15 + k, 8, on);
    }
    set(m, n - 8, 8, true);
  };
  format(base, 0);  // reserves its place
  var bit = 0, total = code.bytes.length * 8;
  for (var right = n - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (i = 0; i < n; i++) for (var j = 0; j < 2; j++) {
      c = right - j;
      r = (right + 1 & 2) === 0 ? n - 1 - i : i;
      if (!fixed[r][c] && bit < total) { base[r][c] = !!(code.bytes[bit >> 3] >> 7 - (bit & 7) & 1); bit++; }
    }
  }
  var free = fixed.map(function (row) { return row.slice(); }), best = null, least = Infinity;
  QR_MASKS.forEach(function (mask, k) {
    var m = base.map(function (row, y) { return row.map(function (on, x) { return free[y][x] ? on : on !== mask(y, x); }); });
    format(m, k);
    var p = qrPenalty(m);
    if (p < least) { least = p; best = m; }
  });
  return best;
}

function qrSvg(text, label) {
  var m = qrMatrix(text);
  if (!m) return "";
  var d = "", n = m.length + 8;
  m.forEach(function (row, y) { row.forEach(function (on, x) { if (on) d += "M" + (x + 4) + " " + (y + 4) + "h1v1h-1z"; }); });
  return '<svg viewBox="0 0 ' + n + " " + n + '" shape-rendering="crispEdges" role="img" aria-label="' + (label || "QR code") + '">' +
    '<path fill="#fff" d="M0 0h' + n + "v" + n + 'H0z"/><path fill="#000" d="' + d + '"/></svg>';
}

if (typeof module !== "undefined") module.exports = { qrMatrix: qrMatrix, qrSvg: qrSvg };
