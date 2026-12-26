// Screenshots of the demo TV (tv.py serve) at 1920x1080, in every look.
// node shoot.mjs OUT_FOLDER          every screen
// node shoot.mjs OUT_FOLDER --clip   the app's part of the tour, with its captions, for tour.py (also needs ffmpeg)
// (needs Google Chrome; macOS path, or set CHROME)
import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const out = process.argv[2], PORT = process.env.PORT || 9333;
if (!out) { console.error("usage: node shoot.mjs OUT_FOLDER"); process.exit(2); }
mkdirSync(out, { recursive: true });
const chrome = spawn(process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  ["--headless=new", "--remote-debugging-port=" + PORT, "--hide-scrollbars", "--window-size=1920,1080",
    "--user-data-dir=" + mkdtempSync(join(tmpdir(), "shoot-")), "about:blank"], { stdio: "ignore" });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let page;
for (let i = 0; i < 40 && !page; i++) {
  await sleep(250);
  page = await fetch(`http://127.0.0.1:${PORT}/json/list`).then(r => r.json()).then(l => l.find(p => p.type === "page")).catch(() => null);
}
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise(r => { ws.onopen = r; });
let id = 0, onFrame; const waiting = {};
ws.onmessage = m => { const d = JSON.parse(m.data); if (waiting[d.id]) waiting[d.id](d);
  else if (d.method === "Page.screencastFrame") onFrame(d.params); };
const send = (method, params = {}) => new Promise(r => { waiting[++id] = r; ws.send(JSON.stringify({ id, method, params })); });
const run = async js => {
  const r = await send("Runtime.evaluate", { expression: `(async () => { ${js} })()`, awaitPromise: true });
  if (r.result.exceptionDetails) throw new Error(js.slice(0, 80) + ": " + r.result.exceptionDetails.exception?.description);
};
await send("Emulation.setDeviceMetricsOverride", { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false });
await send("Emulation.setFocusEmulationEnabled", { enabled: true });  // or no focus ring is drawn

// Wait until a selector is there and every picture on screen has loaded.
const ready = sel => run(`for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 150));
  if (document.querySelector(${JSON.stringify(sel)}) && [...document.images].every(x => x.complete || !x.getClientRects().length)) return; }
  throw new Error("not ready: ${sel}");`);
const card = name => `[...document.querySelectorAll("#grid .card")].find(c => c.item && c.item.name === "${name}")`;
const scenes = {
  home: async () => { await run(`openView({ kind: "installed" }, false)`); await ready("#grid .card"); await ready("#hero:not([hidden])"); await run(`focus(LOOK === "console" ? ${card("uCity")} : $("resume"))`); },
  library: async () => { await run(`openView({ kind: "collection", id: state.collections.find(c => c.name === "Homebrew picks").id, name: "Homebrew picks" }, true)`); await ready("#grid .card"); await run(`focus(document.querySelectorAll("#grid .card")[8])`); },
  game: async () => { await run(`openView({ kind: "installed" }, false)`); await ready("#grid .card"); await run(`openDetail(${card("Dawn Will Come")}.item.id, ${card("Dawn Will Come")})`); await sleep(1200); },
  online: async () => { await run(`openView({ kind: "online" }, true)`); await ready("#grid .card"); },
  achievements: async () => { await run(`openView({ kind: "installed" }, false)`); await ready("#grid .card"); await run(`openDetail(${card("Annalog")}.item.id, ${card("Annalog")})`); await ready("#d-ach:not([hidden])"); await run(`$("d-ach").click()`); await sleep(400); },
  tv: async () => { await run(`showSetup("status")`); await ready("#setup .tv-page");
    await run(`[...document.querySelectorAll("#setup dd")].forEach(d => { if (d.textContent === "127.0.0.1:8099") d.textContent = "romm.example.com"; })`); },
  look: async () => { await run(`showSetup("status"); await new Promise(r => setTimeout(r, 500)); showSetup("look")`); },
  pair: async () => {
    await run(`window.realApi = window.realApi || api; window.api = p => p === "/status" ? Promise.resolve({ paired: false, pairing: { user_code: "WXYZ2345",
      url: "https://romm.example.com/pair/device?user_code=WXYZ2345", expires_at: Date.now() / 1000 + 595 } }) : realApi(p); showSetup("pair")`);
    await ready("#setup .qr svg"); },
};
// The tour's app scenes: real key presses, as from the remote, recorded as they happen.
// marks.json says when each scene starts and ends.
const KEYS = { up: 38, down: 40, left: 37, right: 39, ok: 13, back: 461 };
const press = async (keys, wait = 420) => {
  for (const k of keys.split(" ")) {
    for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, windowsVirtualKeyCode: KEYS[k], key: k === "ok" ? "Enter" : k,
      ...(k === "ok" && type === "keyDown" ? { text: "\r" } : {}) });  // a button only clicks on typed text
    await sleep(wait);
  }
};
async function clip() {
  const dir = mkdtempSync(join(tmpdir(), "clip-")), frames = [], marks = {}, mark = n => { marks[n] = Date.now() / 1000; };
  onFrame = d => {
    const f = join(dir, frames.length + ".jpg");
    writeFileSync(f, Buffer.from(d.data, "base64")); frames.push([f, d.metadata.timestamp]);
    send("Page.screencastFrameAck", { sessionId: d.sessionId });
  };
  await send("Page.navigate", { url: "http://127.0.0.1:8767/index.html" });
  await sleep(700); await ready("#grid .card"); await run(`applyLook("shelf")`);
  // The story's game isn't on the TV yet: install and play it, answered here.
  await run(`window.realApi = api; const all = (await realApi("/installed")).items, G = all.find(x => x.name === "Tobu Tobu Girl Deluxe").id;
    const other = all.filter(x => x.id !== G).sort((a, b) => a.used < b.used ? 1 : -1)[0].id;
    window.S = { id: G, inst: false, played: false, at: 0 };
    window.api = async (p, body) => {
      if (p === "/install") { S.at = Date.now(); return { id: "demo-1", rom_id: G }; }
      if (p === "/queue") {
        const f = S.at ? Math.min(1, (Date.now() - S.at - 200) / 1700) : 0; if (f === 1) S.inst = true;
        return { requests: S.at ? [{ id: "demo-1", rom_id: G, name: "Tobu Tobu Girl Deluxe", status: f < 1 ? "taken" : "done" }] : [], progress: S.at && f < 1 ? { rom_id: G, done: Math.max(0, f) * 262144, total: 262144 } : {} };
      }
      if (p === "/launch") return { ok: true };
      const r = await realApi(p, body);
      if (p === "/rom/" + G) { r.installed = S.inst; if (!S.played) { r.played = null; r.last_played = null; } }
      if (p.startsWith("/recent") && !S.played) { const o = await realApi("/recent?limit=5"); r.items = o.items.filter(x => x.id !== G).slice(0, 1); }
      if (r && r.items) r.items = p.startsWith("/installed") && !S.inst ? r.items.filter(x => x.id !== G) : r.items.map(x => x.id === G ? Object.assign({}, x, { installed: S.inst }) : x);
      return r;
    };
    openView({ kind: "installed" }, false);`);
  await ready("#hero:not([hidden])"); await sleep(1500); await run(`focus($("resume"))`); await sleep(900);
  await send("Page.startScreencast", { format: "jpeg", quality: 95, maxWidth: 1920, maxHeight: 1080 });
  mark("home"); await sleep(1000);
  // Home: the banner follows
  await run(`focus(document.querySelectorAll("#grid .card")[1])`); await sleep(1100);
  await press("right", 1100); await press("right", 1000);
  // Install, from the library
  mark("install"); await run(`openView({ kind: "collection", id: state.collections.find(c => c.name === "Homebrew picks").id, name: "Homebrew picks" }, true)`);
  await ready("#grid .card"); await run(`focus(${card("Thwaite")})`); await sleep(350); await run(`focus(${card("Tobu Tobu Girl Deluxe")})`); await sleep(550);
  await press("ok", 900); await press("ok", 100);
  for (let i = 0; i < 9; i++) { await run(`watchQueue()`); await sleep(230); }
  await run(`$("toast").hidden = true`); await sleep(500); mark("play"); await press("ok", 700); mark("game");
  // Back again: Resume shows it now
  await run(`S.played = true; $("toast").hidden = true; closeDetail(); openView({ kind: "installed" }, false)`); await ready("#hero:not([hidden])"); await sleep(700); await run(`focus($("resume"))`); await sleep(500);
  mark("saves"); await sleep(2900);
  await run(`openDetail(${card("Annalog")}.item.id, ${card("Annalog")})`); await ready("#d-ach:not([hidden])"); await sleep(300); await run(`$("d-ach").click()`); await sleep(500);
  mark("achievements"); await sleep(500); await press("down down down down", 420); await sleep(500); mark("achievements-end");
  await run(`$("ach").hidden = true; closeDetail(); openView({ kind: "online" }, true)`); await ready("#grid .card"); await sleep(700);
  mark("online"); await sleep(1100); await press("ok", 1000); await press("ok", 1000); mark("online-end");
  await run(`$("toast").hidden = true; closeDetail(); applyLook("terminal"); openView({ kind: "installed" }, false)`); await ready("#hero:not([hidden])"); await sleep(700); await run(`focus(document.querySelectorAll("#grid .card")[1])`); await sleep(600);
  mark("terminal"); await sleep(500); await press("right", 900); mark("terminal-end");
  await run(`applyLook("console"); openView({ kind: "installed" }, false)`); await ready("#grid .card"); await sleep(900); await run(`focus(document.querySelectorAll("#grid .card")[1])`); await sleep(700);
  mark("console"); await sleep(500); await press("right", 1000); mark("console-end");
  await send("Page.stopScreencast"); await run(`applyLook("shelf")`);
  const list = frames.map(([f, t], i) => `file '${f}'\nduration ${Math.max(.001, (frames[i + 1]?.[1] ?? marks["console-end"]) - t).toFixed(4)}`).join("\n");
  writeFileSync(join(dir, "list.txt"), list + `\nfile '${frames.at(-1)[0]}'\n`);
  execFileSync("ffmpeg", ["-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", join(dir, "list.txt"), "-vf", "fps=30,scale=1920:1080,format=yuv420p", "-c:v", "libx264", "-crf", "12", join(out, "app.mp4")]);
  // Captions, each a transparent picture over the bottom
  await send("Page.navigate", { url: "http://127.0.0.1:8767/index.html" }); await sleep(900);
  await send("Emulation.setDefaultBackgroundColorOverride", { color: { r: 0, g: 0, b: 0, a: 0 } });
  for (const [i, text] of CAPTIONS.entries()) {
    await run(`document.body.className = "theme-parlorcade"; document.documentElement.style.background = document.body.style.background = "transparent";
      document.body.innerHTML = '<div style="position:fixed;inset:auto 0 0 0;height:320px;background:linear-gradient(transparent,rgba(10,4,20,.9) 45%,rgb(10,4,20) 62%)"></div><div style="position:fixed;left:0;right:0;bottom:62px;text-align:center;font:700 64px Sora;letter-spacing:-.02em;color:#fff"></div>';
      document.body.lastChild.textContent = ${JSON.stringify(text)}; await document.fonts.load("700 64px Sora"); await document.fonts.ready;`);
    await sleep(150);
    writeFileSync(join(out, `cap${i}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64"));
  }
  const t0 = frames[0][1]; writeFileSync(join(out, "marks.json"), JSON.stringify(Object.fromEntries(Object.entries(marks).map(([k, v]) => [k, +(v - t0).toFixed(3)])), null, 1));
  console.log("clip", frames.length, "frames");
}
const CAPTIONS = ["Your RomM library, on your TV", "Install with one press", "Play in RetroArch", "Your saves follow you", "Earn achievements", "Play together", "Pick your look"];
try {
  if (process.argv[3] === "--clip") await clip();
  else for (const look of ["shelf", "terminal", "console"]) for (const [name, go] of Object.entries(scenes)) {
    await send("Page.navigate", { url: "http://127.0.0.1:8767/index.html" });
    await sleep(700);
    await ready("#grid .card");
    await run(`applyLook("${look}")`);
    await go();
    await sleep(700);
    const shot = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(out, `${look}-${name}.png`), Buffer.from(shot.result.data, "base64"));
    console.log(look, name);
  }
} finally { ws.close(); chrome.kill(); }
