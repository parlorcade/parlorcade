// Screenshots of the demo TV (tv.py serve) at 1920x1080, in every look.
// node shoot.mjs OUT_FOLDER              every screen
// node shoot.mjs OUT_FOLDER --captions   the tour's captions, for tour.py
// (needs Google Chrome; macOS path, or set CHROME)
import { spawn } from "node:child_process";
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
let id = 0; const waiting = {};
ws.onmessage = m => { const d = JSON.parse(m.data); if (waiting[d.id]) waiting[d.id](d); };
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
// The tour's captions, each a transparent picture over the bottom.
async function captions() {
  await send("Page.navigate", { url: "http://127.0.0.1:8767/index.html" }); await sleep(900);
  await send("Emulation.setDefaultBackgroundColorOverride", { color: { r: 0, g: 0, b: 0, a: 0 } });
  for (const [i, text] of CAPTIONS.entries()) {
    await run(`document.body.className = "theme-parlorcade"; document.documentElement.style.background = document.body.style.background = "transparent";
      document.body.innerHTML = '<div style="position:fixed;inset:auto 0 0 0;height:320px;background:linear-gradient(transparent,rgba(10,4,20,.9) 45%,rgb(10,4,20) 62%)"></div><div style="position:fixed;left:0;right:0;bottom:62px;text-align:center;font:700 64px Sora;letter-spacing:-.02em;color:#fff"></div>';
      document.body.lastChild.textContent = ${JSON.stringify(text)}; await document.fonts.load("700 64px Sora"); await document.fonts.ready;`);
    await sleep(150);
    writeFileSync(join(out, `cap${i}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64"));
  }
}
const CAPTIONS = ["Your RomM library, on your TV", "Scan a code to connect", "Install with one press", "Play in RetroArch", "Your saves follow you", "Earn achievements", "Play together", "Pick your look"];
try {
  if (process.argv[3] === "--captions") await captions();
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
