// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// app/qr.js must keep producing codes that a phone read when they were recorded
// here (one small, one over the size where codes carry their version).
"use strict";
const crypto = require("crypto");
const { qrMatrix } = require("../app/qr.js");
const link = "https://romm.example/pair/device?user_code=ABCDEFGH";
const known = [[link, "33 c9cea39496454353"], [link + "&x=" + "y".repeat(90), "49 f24cf80defac4e04"]];
for (const [text, want] of known) {
  const m = qrMatrix(text);
  const got = m.length + " " + crypto.createHash("sha256").update(m.map((r) => r.map(Number).join("")).join("\n")).digest("hex").slice(0, 16);
  if (got !== want) { console.error("qr.js: " + text.length + " characters gave " + got + ", expected " + want); process.exitCode = 1; }
}
if (qrMatrix("x".repeat(859)) !== null) { console.error("qr.js: too long a text should give null"); process.exitCode = 1; }
