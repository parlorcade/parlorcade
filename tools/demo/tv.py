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
from parts import achievements, appapi, common, drives, emulators, installs, main, netplay, playing, retroarch, server  # noqa: E402

common.VERSION = "2026.12.7"
server.device_identifier = lambda: "parlorcade-demo-tv"

# Installed on the pretend TV, last played first: file name, hours, days ago.
PLAYED = [("Tobu Tobu Girl Deluxe.gb", 3.2, 0.1), ("Annalog.nes", 6.4, 1), ("uCity.gbc", 9.7, 2),
          ("Dawn Will Come.gb", 1.8, 4), ("Shock Lobster.gb", 0.9, 6), ("Attack on Voxelburg.gba", 0.6, 9),
          ("Big2Small.gb", 2.1, 12), ("Thwaite.nes", 0.4, 20)]

# Made-up achievements, so those screens have something to show: title,
# description, points, badge (a drawing below), days since earned or None.
ACHIEVEMENTS = {
    "Annalog.nes": [
        ("Hello, World", "Reprogram your first machine", 5, "gear", 9), ("Going Up", "Get an elevator running", 5, "arrow", 9),
        ("Into the Ruins", "Leave the village behind", 10, "flag", 7), ("Spare Parts", "Find a new instruction", 10, "gem", 5),
        ("Safe Crossing", "Pass the crypt without a scratch", 10, "heart", 1), ("Night Watch", "Slip past every guard", 25, "star", None),
        ("Heavy Lifting", "Move a crate with the crane", 10, "arrow", None), ("Collector", "Find every keepsake", 25, "gem", None),
        ("Elegant Code", "Solve a puzzle in four lines", 25, "gear", None), ("Homecoming", "Finish the story", 50, "crown", None)],
    "Tobu Tobu Girl Deluxe.gb": [
        ("Lift-off", "Finish the first stage", 5, "arrow", 3), ("Feather Light", "Bounce ten times without landing", 10, "star", 0.1),
        ("Cat Rescuer", "Reach the top of every stage", 25, "heart", None), ("Sky High", "Finish a stage with a perfect score", 50, "crown", None)],
}
BADGES = {  # 8x8 pixels, and a color
    "gear": ("#5ad1ff", "00100100 01111110 11111111 01100110 01100110 11111111 01111110 00100100"),
    "arrow": ("#7dffa0", "00011000 00111100 01111110 11111111 00111100 00111100 00111100 00111100"),
    "flag": ("#ff7a3d", "01000000 01111100 01111111 01111111 01111100 01000000 01000000 11100000"),
    "gem": ("#c792ff", "00000000 01111110 11011011 11111111 01111110 00111100 00011000 00000000"),
    "heart": ("#ff5d8f", "00000000 01100110 11111111 11111111 11111111 01111110 00111100 00011000"),
    "star": ("#ffd23f", "00011000 00011000 11111111 01111110 00111100 01111110 01100110 11000011"),
    "crown": ("#ffd23f", "00000000 10011001 11011011 11111111 11111111 11111111 00000000 11111111")}


def draw_badges():
    os.makedirs(os.path.join(APP, "badges"), exist_ok=True)
    for name, (color, rows) in BADGES.items():
        dots = "".join(f'<rect x="{x + 2}" y="{y + 2}" width="1.02" height="1.02"/>'
                       for y, row in enumerate(rows.split()) for x, on in enumerate(row) if on == "1")
        for lock in ("", "_lock"):
            with open(os.path.join(APP, "badges", name + lock + ".svg"), "w") as f:
                f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12" width="96" height="96"><rect width="12" height="12" '
                        f'fill="{"#2a2833" if lock else "#241a3a"}"/><g fill="{"#77738a" if lock else color}">{dots}</g></svg>')


def pretend_achievements(roms):
    day = lambda d: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - d * 86400))
    page = "http://127.0.0.1:8767/badges/"

    def of_game(r, token):
        items = [{"title": t, "description": d, "points": p, "type": None, "badge": page + b + ".svg",
                  "badge_lock": page + b + "_lock.svg", "earned": None if ago is None else day(ago)}
                 for t, d, p, b, ago in ACHIEVEMENTS.get(r.get("fs_name"), [])]
        got = [i for i in items if i["earned"]]
        return {"total": len(items), "earned": len(got), "points": sum(i["points"] for i in items),
                "earned_points": sum(i["points"] for i in got), "updated": max((i["earned"] for i in got), default=None),
                "items": items} if items else None

    def recent(token, limit=12):
        out = [dict(i, id=roms[n]["id"], game=roms[n]["name"], platform=roms[n]["platform_display_name"], date=i["earned"])
               for n in ACHIEVEMENTS if n in roms for i in of_game(roms[n], token)["items"] if i["earned"]]
        return {"items": sorted(out, key=lambda i: i["date"], reverse=True)[:limit], "pending": False}
    achievements.rom_achievements, achievements.recent_unlocks = of_game, recent
    achievements.cheevos_load = lambda: {"username": "demo", "token": "demo"}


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
    pretend_achievements(roms)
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
    # Made-up rooms: the real lobby would put strangers' names in screenshots.
    netplay.nickname = lambda: "Living Room TV"
    rooms = []
    for i, (name, host, lan, ver) in enumerate((("Thwaite.nes", "Handheld", True, True),
                                                ("RHDE - Furniture Fight.nes", "sofa-two", False, True),
                                                ("Concentration Room.nes", "pixelpair", False, True))):
        r = roms.get(name)
        if r:
            rooms.append(dict(installs.slim_rom(r, {"games": games}), room={
                "id": f"demo:{i}", "host": host, "country": "", "game": r["name"], "core": "FCEUmm",
                "core_so": "fceumm_libretro.so", "lan": lan, "same_version": ver, "password": False,
                "relay": not lan, "mine": False, "retroarch": "1.22.2"}))
    netplay.netplay_rooms = lambda token: (rooms, [])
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
    draw_badges()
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
