#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""A pretend TV for the demo server: the real service, with stand-ins for what
only a TV has (USB drive, RetroArch, emulators), and the demo's games already
installed and played. For screenshots and trying the app in a browser.

  tv.py pair     pair with the demo RomM (approve the link it prints)
  tv.py serve    then open http://127.0.0.1:8767/ in a 1920x1080 window

Everything it writes is in data/tv, which git ignores.
"""
import http.server, json, os, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
DATA = os.path.join(HERE, "data", "tv")
APP = os.path.join(DATA, "app")
os.makedirs(os.path.join(DATA, "games"), exist_ok=True)
os.environ.update(PARLORCADE_HOME=DATA, PARLORCADE_PREVIEW="1", PARLORCADE_APP_DIR=APP, PARLORCADE_RELAY_PORT="8766",
                  PARLORCADE_NAME="Living Room TV", PARLORCADE_GAMES=os.path.join(DATA, "games"))
os.environ.setdefault("ROMM_URL", "http://127.0.0.1:8099")
sys.path.insert(0, os.path.join(ROOT, "service"))
sys.dont_write_bytecode = True
import madeup  # noqa: E402
from parts import appapi, common, drives, emulators, installs, main, netplay, playing, retroarch, server  # noqa: E402

common.VERSION = "2026.12.10"
server.device_identifier = lambda: "parlorcade-demo-tv"

# Installed on the pretend TV, last played first: file name, hours, days ago.
PLAYED = [("Tobu Tobu Girl Deluxe.gb", 3.2, 0.1)] + [(name, *when) for name, when in madeup.PLAYED.items()]


def pretend():
    v = os.statvfs(DATA)  # the header reads the real disk, so the drive does too
    drive = {"uuid": "DEMO-DRIVE", "label": "GAMES", "mount": "/tmp/usb/sda/sda1", "fs": "exfat",
             "total": v.f_blocks * v.f_frsize, "free": v.f_bavail * v.f_frsize, "runs_code": True}
    drives.usb_drives = lambda: [drive]
    drives.storage_mount = lambda cfg=None: drive["mount"]
    drives.internal_free = lambda: {"total": 5 * 10 ** 9, "free": 1200 * 10 ** 6}
    retroarch.retroarch_status = lambda: {"installed": True, "wrapper": True, "version": "1.22.2", "job": dict(retroarch.RA_JOB)}
    playing.retroarch_started = lambda: None
    route = appapi.app_route

    def no_badge(method, path, query, body):  # the app marks preview mode in its header
        if method == "POST" and path in ("/app/netplay/host", "/app/netplay/join"):
            return 200, {"ok": True, "nickname": netplay.nickname(), "address": "192.168.1.40"}
        code, r = route(method, path, query, body)
        if isinstance(r, dict):
            r.pop("preview", None)
        return code, r
    appapi.app_route = no_badge
    common.RA = os.path.join(DATA, "retroarch")  # empty files stand in for the emulators
    os.makedirs(os.path.join(common.RA, "cores"), exist_ok=True)
    for _, core in emulators.CORES.values():
        open(os.path.join(common.RA, "cores", core), "a").close()
    cfg = common.load_config()
    cfg.update(setup_done=True, storage_uuid=drive["uuid"])
    with open(os.path.join(DATA, "config.json"), "w") as f:
        json.dump(cfg, f)
    token = common.load_state().get("access_token")
    if not token:
        return
    code, res = common.api("GET", "/api/roms?limit=100", token=token)
    if code != 200:
        sys.exit(f"RomM answered {code}: pair again with tv.py pair")
    roms = {r["fs_name"]: r for r in res["items"]}
    madeup.achievements(roms)
    games, totals, order, now = {}, {}, [], time.time()
    for name, hours, days in PLAYED:
        r = roms.get(name)
        if not r:
            continue
        rel = r["platform_slug"] + "/" + name
        path = os.path.join(drive["mount"], rel)
        games[rel] = {"playlist": emulators.CORES[r["platform_slug"]][0], "entry": {"path": path, "label": r["name"]},
                      "rom_id": r["id"], "files": {rel: common.mark(path)} if os.path.isfile(path) else {}, "storage": drive["uuid"]}
        totals[str(r["id"])] = {"ms": int(hours * 3600000), "count": max(1, round(hours * 1.5)),
                                "last": playing.iso(now - days * 86400)}
        order.append(path)
    playing.recent_paths = lambda: order
    madeup.rooms(roms)
    installs.save_tracked({"games": games})
    playing.save_play({"pending": [], "totals": totals})


def app_files():
    """The app, set to this service's port, served as a page."""
    os.makedirs(APP, exist_ok=True)
    src = os.path.join(ROOT, "app")
    for n in os.listdir(src):
        link = os.path.join(APP, n)
        if n not in ("version.js", "key.js") and not os.path.lexists(link):
            os.symlink(os.path.join(src, n), link)
    with open(os.path.join(APP, "version.js"), "w") as f:
        f.write('window.PARLORCADE_BUILD = { version: "%s", port: 8766, preview: false, appId: "demo" };\n' % common.VERSION)

    class Page(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a):
            super().__init__(*a, directory=APP)

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, *a):
            pass
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", 8767), Page).serve_forever, daemon=True).start()


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "pair":
        main.cmd_pair()
    elif what == "serve":
        pretend()
        app_files()
        main.cmd_serve()
    else:
        sys.exit(__doc__)
