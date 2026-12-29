// Copyright (C) 2026 Parlorcade contributors
// SPDX-License-Identifier: GPL-3.0-or-later
// The app's code is plain scripts that share one set of names, so:
//   - each file in app/js must parse, and start with "use strict"
//   - no two of them (qr.js included) may declare the same top-level name: the
//     second silently replaces the first (that once replaced the remote's key
//     codes with a string, and only the pointer still worked)
//   - index.html must load every one of them once, and main.js last
// And index.html must load every file in app/css once, and neither may use what
// webOS 8's browser (Chromium 94) doesn't know.
"use strict";
const fs = require("fs"), path = require("path");
const app = process.argv[2] || path.join(__dirname, "..", "app");
const bad = [], where = {};
const files = fs.readdirSync(path.join(app, "js")).sort().map((f) => "js/" + f);
// The top-level names a file declares: also the later ones of `var a = f(1, 2), b;`.
function names(src) {
  const out = [...src.matchAll(/^function ([\w$]+)/gm)].map((m) => m[1]);
  for (const m of src.matchAll(/^(?:var|let|const) /gm)) {
    let depth = 0, text = "";
    const rest = src.slice(m.index + m[0].length).replace(/\/\/ .*$|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'/gm, "0");
    for (const c of rest) {
      if ("([{".includes(c)) depth++;
      else if (")]}".includes(c)) depth--;
      else if (depth === 0 && c === ";") break;
      else if (depth === 0) text += c;
    }
    out.push(...text.split(",").map((d) => d.trim().match(/^[\w$]+/)[0]));
  }
  return out;
}
for (const f of files.concat("qr.js")) {
  const src = fs.readFileSync(path.join(app, f), "utf8");
  try { new Function(src); } catch (e) { bad.push(f + ": " + e.message); }
  if (f !== "qr.js" && !/^(\/\/.*\n)*"use strict";\n/.test(src)) bad.push(f + ': "use strict" isn\'t its first statement');
  for (const name of names(src)) (where[name] = where[name] || []).push(f);
}
for (const n of Object.keys(where)) if (where[n].length > 1) bad.push(n + " is declared twice: " + where[n].join(", "));
const loaded = [...fs.readFileSync(path.join(app, "index.html"), "utf8").matchAll(/<script src="(js\/[^"]+)">/g)].map((m) => m[1]);
if (loaded.slice().sort().join() !== files.join()) bad.push("index.html loads " + loaded.join(", ") + "\nbut app/js has " + files.join(", "));
if (loaded[loaded.length - 1] !== "js/main.js") bad.push("index.html must load js/main.js last: it starts the app");
const styles = fs.readdirSync(path.join(app, "css")).sort().map((f) => "css/" + f);
const linked = [...fs.readFileSync(path.join(app, "index.html"), "utf8").matchAll(/href="(css\/[^"]+)"/g)].map((m) => m[1]);
if (linked.slice().sort().join() !== styles.join()) bad.push("index.html must load every file in app/css, once");
const newCss = /:has\(|color-mix|@layer|@container|text-wrap|\d[sld]v[hw]\b|[;{\s](?:translate|scale|rotate):/g;
const newJs = /structuredClone|\.findLast(?:Index)?\(|\.to(?:Sorted|Reversed|Spliced)\(|Object\.groupBy/g;
for (const f of styles.concat(files)) {
  const src = fs.readFileSync(path.join(app, f), "utf8").replace(/\/\*[^]*?\*\/|^\s*\/\/.*$/gm, "");
  for (const m of src.matchAll(f.endsWith(".css") ? newCss : newJs)) bad.push(f + " uses " + m[0].trim() + ", which webOS 8 doesn't know");
}
if (bad.length) { console.error(bad.join("\n")); process.exit(1); }
