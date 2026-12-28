#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the demo makes up: achievements (these free games don't necessarily have
any), play times, and online rooms (the real lobby would put strangers' names
in the pictures). tv.py uses it. On a virtual TV, run the service
through it:

  madeup.py /var/lib/parlorcade     the TV's own service, with these on top
"""
import base64, os, sys, time

# As (title, description, points, badge (a drawing below), days since earned or None.
ACHIEVEMENTS = {
    "Annalog.nes": [
        ("Hello, World", "Reprogram your first machine", 5, "gear", 9), ("Going Up", "Get an elevator running", 5, "arrow", 9),
        ("Into the Ruins", "Leave the village behind", 10, "flag", 7), ("Spare Parts", "Find a new instruction", 10, "gem", 5),
        ("Safe Crossing", "Pass the crypt without a scratch", 10, "heart", 1), ("Night Watch", "Slip past every guard", 25, "star", None),
        ("Heavy Lifting", "Move a crate with the crane", 10, "arrow", None), ("Collector", "Find every keepsake", 25, "gem", None),
        ("Elegant Code", "Solve a puzzle in four lines", 25, "gear", None), ("Homecoming", "Finish the story", 50, "crown", None)],
    "uCity.gbc": [
        ("Groundbreaking", "Found your first city", 5, "flag", 3), ("Bright Lights", "Power every block", 10, "star", 2),
        ("Rush Hour", "Connect the town by train", 25, "arrow", None), ("Metropolis", "Grow into a metropolis", 50, "crown", None)],
}
BADGES = {  # 8x8 pixels, and a color
    "gear": ("#5ad1ff", "00100100 01111110 11111111 01100110 01100110 11111111 01111110 00100100"),
    "arrow": ("#7dffa0", "00011000 00111100 01111110 11111111 00111100 00111100 00111100 00111100"),
    "flag": ("#ff7a3d", "01000000 01111100 01111111 01111111 01111100 01000000 01000000 11100000"),
    "gem": ("#c792ff", "00000000 01111110 11011011 11111111 01111110 00111100 00011000 00000000"),
    "heart": ("#ff5d8f", "00000000 01100110 11111111 11111111 11111111 01111110 00111100 00011000"),
    "star": ("#ffd23f", "00011000 00011000 11111111 01111110 00111100 01111110 01100110 11000011"),
    "crown": ("#ffd23f", "00000000 10011001 11011011 11111111 11111111 11111111 00000000 11111111")}



# Hours played, and days since.
PLAYED = {"Annalog.nes": (6.4, 1), "uCity.gbc": (9.7, 2), "Dawn Will Come.gb": (1.8, 4), "Shock Lobster.gb": (0.9, 6),
          "Attack on Voxelburg.gba": (0.6, 9), "Big2Small.gb": (2.1, 12), "Thwaite.nes": (0.4, 20)}
ROOMS = [("Thwaite.nes", "Handheld", True), ("RHDE - Furniture Fight.nes", "sofa-two", False),
         ("Concentration Room.nes", "pixelpair", False)]


def badge(name, locked):
    color, rows = BADGES[name]
    dots = "".join(f'<rect x="{x + 2}" y="{y + 2}" width="1.02" height="1.02"/>'
                   for y, row in enumerate(rows.split()) for x, on in enumerate(row) if on == "1")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12" width="96" height="96"><rect width="12" height="12" '
           f'fill="{"#2a2833" if locked else "#241a3a"}"/><g fill="{"#77738a" if locked else color}">{dots}</g></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def achievements(roms):
    from parts import achievements as real
    day = lambda d: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - d * 86400))

    def of_game(r, token):
        items = [{"title": t, "description": d, "points": p, "type": None, "badge": badge(b, False),
                  "badge_lock": badge(b, True), "earned": None if ago is None else day(ago)}
                 for t, d, p, b, ago in ACHIEVEMENTS.get(r.get("fs_name"), [])]
        got = [i for i in items if i["earned"]]
        return {"total": len(items), "earned": len(got), "points": sum(i["points"] for i in items),
                "earned_points": sum(i["points"] for i in got), "updated": max((i["earned"] for i in got), default=None),
                "items": items} if items else None

    def recent(token, limit=12):
        out = [dict(i, id=roms[n]["id"], game=roms[n]["name"], platform=roms[n]["platform_display_name"], date=i["earned"])
               for n in ACHIEVEMENTS if n in roms for i in of_game(roms[n], token)["items"] if i["earned"]]
        return {"items": sorted(out, key=lambda i: i["date"], reverse=True)[:limit], "pending": False}
    real.rom_achievements, real.recent_unlocks = of_game, recent
    # Shown as signed in. RetroArch must never get this: it would try to sign in for real.
    real.cheevos_load = lambda: {"username": "demo", "token": "demo"}
    real.cheevos_want = lambda: {"cheevos_enable": "false", "cheevos_username": "", "cheevos_token": "", "cheevos_password": ""}


def rooms(roms):
    from parts import installs, netplay
    netplay.nickname = lambda: "Living Room TV"

    def made_up(token):
        return [dict(installs.slim_rom(roms[name], installs.load_tracked()), room={
            "id": f"demo:{i}", "host": host, "country": "", "game": roms[name]["name"], "core": "FCEUmm",
            "core_so": "fceumm_libretro.so", "lan": lan, "same_version": True, "password": False,
            "relay": not lan, "mine": False, "retroarch": "1.22.2"})
            for i, (name, host, lan) in enumerate(ROOMS) if name in roms], []
    netplay.netplay_rooms = made_up


def on_the_tv():
    """Run the TV's own service with all of the above. The virtual TV only."""
    from parts import common, installs, main, playing
    code, res = common.api("GET", "/api/roms?limit=100", token=common.load_state().get("access_token"))
    if code != 200 or {r["fs_name"] for r in res["items"]} - DEMO_GAMES:
        sys.exit("this isn't paired with the demo server")
    roms = {r["fs_name"]: r for r in res["items"]}
    achievements(roms)
    rooms(roms)
    play = playing.load_play()
    for name, (hours, days) in PLAYED.items():
        play["totals"][str(roms[name]["id"])] = {"ms": int(hours * 3600000), "count": max(1, round(hours * 1.5)),
                                                 "last": playing.iso(time.time() - days * 86400)}
    playing.save_play(play)
    tracked = installs.load_tracked()
    for game in tracked["games"].values():
        game["installed"] = playing.iso(time.time() - 30 * 86400)  # before it was played
    installs.save_tracked(tracked)
    main.cmd_serve()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "games.tsv")) as f:
        DEMO_GAMES = {line.split("\t")[1] for line in f}
    sys.path.insert(0, sys.argv[1])
    on_the_tv()
