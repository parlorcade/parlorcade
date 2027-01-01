# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The inside of tests/systest-tv.sh; only runs in its container."""
import json, os, shutil, signal, struct, subprocess, sys, time

if not os.path.exists("/.dockerenv"):
    sys.exit("run tests/systest-tv.sh instead")
WHAT = sys.argv[1]
BASE, APP = "/var/lib/parlorcade", "/media/developer/apps/usr/palm/applications/com.retroarch.webos"
JAIL = "/var/palm/jail/com.retroarch.webos"
RA, ROMS = APP + "/.config/retroarch", "/roms"


def write(p, text, mode=0o644):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    os.chmod(p, mode)


def read(p):
    with open(p) as f:
        return f.read()


def ok(cond, what):
    print(f"{WHAT}: {'ok' if cond else 'FAILED'}  {what}", flush=True)
    if not cond:
        sys.exit(1)


os.makedirs(BASE)
for f in ("service/parlorcade.py", "tools/systest.py"):
    shutil.copy("/src/" + f, BASE)
shutil.copytree("/src/service/parts", BASE + "/parts")
os.makedirs(RA + "/cores")
write(RA + "/retroarch.cfg", 'cloud_sync_enable = "true"\n', 0o666)
os.chown(RA + "/retroarch.cfg", 6266, 6266)
write(RA + "/config/FCEUmm/FCEUmm.opt", "mine\n")
write(RA + "/playlists/builtin/content_history.lpl", "{}")
write(RA + "/saves/a.srm", "save")
GAMES = {"nes": "it's a \"good\" $(game) & more", "n64": "slow", "gb": "black", "psx": "nobios"}
sys.path.insert(0, BASE)
from parts import emulators, playing
games = {}
GAMES_AT = {slug: f"{ROMS}/{slug}/{name}.rom" for slug, name in GAMES.items()}
for slug, name in GAMES.items():
    playlist, core = emulators.CORES[slug]
    write(f"{RA}/cores/{core}", "core")
    write(f"{ROMS}/{slug}/{name}.rom", "rom")
    games[f"{slug}/{name}.rom"] = {"playlist": playlist, "rom_id": 1, "files": {},
                                   "entry": {"path": f"{ROMS}/{slug}/{name}.rom", "label": name}}
write(BASE + "/installed.json", json.dumps({"games": games}))
# A pretend RetroArch: writes the log, runs for as long as the game's name says.
write(APP + "/retroarch", '''#!/usr/local/bin/python3
import os, re, struct, sys, time, zlib
a = dict(x[2:].split("=", 1) for x in sys.argv if x.startswith("--") and "=" in x)
game, D = sys.argv[-1], os.path.dirname(sys.argv[0])
log = open(a["log-file"], "w", buffering=1)
open("/tmp/args", "a").write(repr(sys.argv) + "\\n")
cfg = dict(re.findall(r'(\\S+) = "(.*)"', open(a["appendconfig"]).read()))
open("/tmp/cfg", "w").write(repr(cfg))
if "nobios" in game:
    log.write("[ERROR] [Core] BIOS file not found\\n"); sys.exit(1)
time.sleep(1)
log.write("[INFO] [Core] Geometry: 256x224, Aspect: 1.306, FPS: 60.10, Sample rate: 48000.00 Hz.\\n[INFO] [Audio] Started synchronous audio driver.\\n")
time.sleep(int(a["max-frames"]) / 60 * (1.5 if "slow" in game else 1))
row = lambda y: b"\\0" + (bytes(30) if "black" in game else bytes([y] * 15 + [9] * 15))
part = lambda k, d: struct.pack(">I", len(d)) + k + d + b"crc!"
open(a["max-frames-ss-path"], "wb").write(b"\\x89PNG\\r\\n\\x1a\\n" + part(b"IHDR", struct.pack(">IIBBBBB", 10, 5, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(b"".join(map(row, range(5))))) + part(b"IEND", b""))
# Leave a mess, as a real one might.
R = D + "/.config/retroarch/"
open(R + "retroarch.cfg", "w").write('cloud_sync_enable = "false"\\n')
os.makedirs(R + "config/New", exist_ok=True); open(R + "config/New/New.opt", "w").write("x")
open(os.path.join(cfg["savefile_directory"], "a.srm"), "w").write("test save")
log.write("[INFO] [Runtime] Content ran for a total of: 1\\n")
''', 0o755)
write("/usr/local/bin/luna-send", '''#!/usr/local/bin/python3
import json, os, subprocess, sys
uri, body = sys.argv[3], json.loads(sys.argv[4])
running = any(b"(retroarch)" in open(f"/proc/{p}/stat", "rb").read() for p in os.listdir("/proc") if p.isdigit() and os.path.exists(f"/proc/{p}/stat"))
out = {"returnValue": True}
if uri.endswith("getForegroundAppInfo"):
    out["appId"] = "com.retroarch.webos" if running else "live.tv"
elif uri.endswith("getPowerState"):
    out["state"] = "Active Standby" if os.path.exists("/tmp/off") else "Active"
elif uri.endswith("/launch"):
    open("/tmp/launched", "a").write(body["id"] + "\\n")
    if body["id"] == "com.retroarch.webos":
        subprocess.Popen(["chroot", "%s", "%s/retroarch", json.dumps({"nid": body["id"]})], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(json.dumps(out))
''' % (JAIL, APP), 0o755)
write("/usr/local/bin/jailer", f'#!/bin/sh\necho "$@" >> /tmp/jailer\nmkdir -p {JAIL}\nmount --rbind / {JAIL}\n', 0o755)  # the whole TV, but its own view of it
PROGRAM = read(APP + "/retroarch")
os.makedirs("/dev/input", exist_ok=True)
os.mkfifo("/dev/input/event7")
hold = os.open("/dev/input/event7", os.O_RDWR)


def start(*args):
    return subprocess.Popen([sys.executable, "-B", BASE + "/systest.py", "--secs", "5", *args],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def started():
    for _ in range(100):
        if playing.retroarch_started():
            return True
        time.sleep(0.1)


def untouched():
    ok(read(RA + "/retroarch.cfg") == 'cloud_sync_enable = "true"\n' and os.stat(RA + "/retroarch.cfg").st_uid == 6266, "RetroArch's settings are as before, still its own")
    ok(not os.path.exists(RA + "/config/New/New.opt") and read(RA + "/config/FCEUmm/FCEUmm.opt") == "mine\n", "so are the emulators' options")
    ok(read(RA + "/saves/a.srm") == "save", "so are the saves")
    ok(not any(os.path.exists(p) for p in (BASE + "/systest-before", RA + "/parlorcade-test.cfg", APP + "/.config/parlorcade-test")), "nothing is left behind")
    ok(not playing.retroarch_started(), "RetroArch is closed")
    ok(PROGRAM == read(APP + "/retroarch") == read(JAIL + APP + "/retroarch") and not os.path.exists(APP + "/retroarch.bin")
       and "start-game.sh" not in read("/proc/self/mountinfo"), "its program was never changed, and nothing lies over it")


if WHAT == "results":
    write("/tmp/off", "")
    p = start(); out = p.communicate()[0]
    ok(p.returncode == 1 and "screen is off" in out and not os.path.exists("/tmp/launched"), "refuses while the screen is off")
    os.remove("/tmp/off")
    p = start()
    ok(started() and playing.playing_rom() is None, "a test doesn't count as playing")
    out = p.communicate()[0]
    print(out)
    ok(p.returncode == 0, "finishes")
    d = json.load(open(BASE + "/systest-results/results.json"))
    r = {x["slug"]: x for x in d["results"]}
    ok(r["nes"]["result"] == "ok" and r["nes"]["speed"] >= 95, "a good game: full speed")
    ok(r["n64"]["result"] == "slow" and 60 <= r["n64"]["speed"] <= 72, "a slow one: about 67%")
    ok(r["gb"]["result"] == "check" and "color" in r["gb"]["note"], "a black screen is noticed")
    ok(r["psx"]["result"] == "failed" and "BIOS" in r["psx"]["note"], "a missing BIOS is named")
    ok(d["saves_changed"] == [] and sorted(os.listdir(BASE + "/systest-results")) == ["gb.png", "n64.png", "nes.png", "psx.log", "results.json"], "results are complete")
    ok("'cheevos_enable': 'false'" in read("/tmp/cfg") and "'audio_mute_enable': 'true'" in read("/tmp/cfg"), "muted, without achievements")
    ok(read("/tmp/launched").splitlines()[-1] == "live.tv", "what was on screen is back")
    untouched()
    argv = next(a for a in map(eval, read("/tmp/args").splitlines()) if "/nes/" in a[-1])
    ok(argv[0] == APP + "/retroarch" and argv[-1] == GAMES_AT["nes"] and "--max-frames=300" in argv, f"RetroArch ran under its own name, with the game: {argv}")
    ok(len(read("/tmp/jailer").splitlines()) == 1, "its jail is only made when there is none")
elif WHAT == "button":
    p = start()
    ok(started(), "a game starts")
    time.sleep(2)
    os.write(hold, struct.pack("llHHi", 0, 0, 1, 28, 1))
    out = p.communicate(timeout=15)[0]
    ok(p.returncode == 2 and "a button was pressed" in out, "a button stops it")
    ok(read("/tmp/launched").splitlines()[-1] == "com.retroarch.webos", "and leaves the screen to whoever pressed it")
    untouched()
elif WHAT == "killed":
    p = start("nes", "gb")
    ok(started(), "a game starts")
    for _ in range(200):
        if os.path.exists(RA + "/config/New/New.opt"):
            break
        time.sleep(0.1)
    p.send_signal(signal.SIGKILL); p.wait()
    ok(os.path.exists(BASE + "/systest-before"), "cut short, with RetroArch's files changed")
    time.sleep(2)  # the next game may have been on its way already
    while playing.retroarch_started():
        time.sleep(0.2)
    if "start-game.sh" not in read("/proc/self/mountinfo"):  # as if it was cut short while opening RetroArch
        subprocess.run(["mount", "--bind", BASE + "/start-game.sh", JAIL + APP + "/retroarch"], check=True)
    p = start("psx"); p.communicate()
    untouched()
