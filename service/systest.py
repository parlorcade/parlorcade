#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Try one game of every system on this TV: does it start, does it run at full
speed, does it show a picture? Run as root on the TV; tools/test-systems.sh
does that from a computer and fetches the results.

    systest.py --list             what would be tested
    systest.py                    every system with a game on this TV
    systest.py nes n64 --secs 60  only these, for longer
    systest.py --play             a pretend gamepad presses buttons, with pictures on the way
    systest.py nes --steps select-select-start-w3-a   the same, for a game whose
                                  menus need these buttons first (w3 waits 3 seconds)

It takes over the screen. Any button on a remote, keyboard or gamepad stops it.
The games run muted with settings of their own: no saves, play time,
achievements, Cloud Sync or Home Assistant, and RetroArch's files are put back
afterward. A pass means "starts and runs at full speed" for half a minute of
mostly title screens, or of whatever --play got to: see its pictures. How a
system plays is for a person to say."""
import argparse, glob, json, os, random, re, shutil, signal, struct, sys, time, zlib

sys.path.insert(0, os.environ.get("PARLORCADE_HOME", "/var/lib/parlorcade"))
from parts import common, emulators, installs, playing, setup  # noqa: E402

CONFIG = os.path.dirname(common.RA)                      # RetroArch's .config
CFG = os.path.join(common.RA, "parlorcade-test.cfg")     # the one path the launcher accepts
OUT = os.path.join(CONFIG, "parlorcade-test")        # RetroArch writes here while testing
SHOT = os.path.join(OUT, "shot.png")
KEEP = os.path.join(common.BASE, "systest-before")       # RetroArch's files from before; root only
RESULTS = os.path.join(common.BASE, "systest-results")
GUARD = ("retroarch.cfg", "config", "playlists")     # put back if a test changes them
WATCH = ("saves", "states")                          # must not change at all
LOADING = 90      # seconds a game gets to load
FULL_SPEED = 95   # percent; starting and stopping blur the measurement by 2 or 3


class Stopped(Exception):
    pass


# ---- What to test ------------------------------------------------------------

def choose(games, cores, wanted=()):
    """One installed game per system: (tests, slugs without one). `games` is
    installed.json's, `cores` is emulators.CORES. Systems that share a playlist share
    a test; the smallest name wins, so every run picks the same game."""
    by_list = {}
    for rel, g in sorted(games.items()):
        by_list.setdefault(g.get("playlist"), (rel, g))
    tests, without, done = [], [], set()
    for slug, (playlist, core) in cores.items():
        if (wanted and slug not in wanted) or playlist in done:
            continue
        if playlist not in by_list:
            without.append(slug)
            continue
        done.add(playlist)
        rel, g = by_list[playlist]
        tests.append({"slug": slug, "system": playlist, "core": core, "path": g["entry"]["path"],
                      "game": g["entry"].get("label") or os.path.basename(rel)})
    return tests, without


# ---- Reading the results -----------------------------------------------------

def log_fps(text):
    """The frame rate the emulator last asked for, from RetroArch's log."""
    found = re.findall(r"Geometry: .*?FPS: ([\d.]+)", text)
    return float(found[-1]) if found else None


def target_fps(fps):
    """RetroArch stretches games within 5% of the screen's 60 Hz to match it."""
    return 60.0 if not fps or abs(fps - 60) / 60 <= 0.05 else fps


def png_blank(data):
    """True if a PNG is one flat color, None if it can't be read."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    try:
        at, body, w, h, chans = 8, b"", 0, 0, 0
        while at < len(data):
            size, kind = struct.unpack(">I4s", data[at:at + 8])
            part = data[at + 8:at + 8 + size]
            if kind == b"IHDR":
                w, h, depth, color = struct.unpack(">IIBB", part[:10])
                chans = {0: 1, 2: 3, 6: 4}[color]
                if depth != 8:
                    return None
            elif kind == b"IDAT":
                body += part
            at += 12 + size
        raw, step = zlib.decompress(body), w * chans + 1
        if not h or len(raw) < step * h:
            return None
    except (KeyError, struct.error, zlib.error):
        return None
    prev = None
    for y in range(h):
        kind, row = raw[y * step], raw[y * step + 1:(y + 1) * step]
        # Every filter turns a flat picture into zeros after the first pixel,
        # except "none", which leaves the color itself.
        flat = row == row[:chans] * w if kind == 0 else not any(row[chans:])
        if not flat or (kind == 0 and prev is not None and row[:chans] != prev):
            return False
        if kind == 0:
            prev = row[:chans]
        elif y and any(row[:chans]) and kind in (2, 4):
            return False
    return True


def verdict(ran, frames, fps, shot, blank, why):
    """(result, speed in percent or None, note). `ran` is the seconds from the
    first frame to the end; None if the log didn't show when that was."""
    if not shot:
        return "failed", None, why or "It closed before the test was over."
    speed = round(100 * frames / fps / ran) if ran else None
    if blank:
        return "check", speed, "It ran, but the picture at the end was one flat color."
    if speed is None:
        return "check", None, "It ran, but the speed couldn't be measured."
    if speed < FULL_SPEED:
        return "slow", speed, ""
    return "ok", min(speed, 100), ""


# ---- RetroArch's files -------------------------------------------------------

def files_under(top):
    if os.path.isfile(top):
        yield top
    for d, _, names in os.walk(top):
        for n in names:
            yield os.path.join(d, n)


def fingerprint(names):
    out = {}
    for name in names:
        for p in files_under(os.path.join(common.RA, name)):
            s = os.lstat(p)
            out[os.path.relpath(p, common.RA)] = (s.st_size, s.st_mtime_ns)
    return out


def keep_files():
    tmp = KEEP + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, 0o700)
    for name in GUARD:
        for p in files_under(os.path.join(common.RA, name)):
            if os.path.islink(p):
                continue
            to = os.path.join(tmp, os.path.relpath(p, common.RA))
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy2(p, to)
            s = os.stat(p)
            os.chown(to, s.st_uid, s.st_gid)
    os.rename(tmp, KEEP)  # only a complete copy is ever put back


def put_back():
    """Undo what testing changed in RetroArch's files. Also finishes the job
    of a run that was cut short: KEEP only exists while there's a need."""
    fixed = []
    if os.path.isdir(KEEP):
        kept = {os.path.relpath(p, KEEP) for p in files_under(KEEP)}
        for rel in sorted(kept):
            was, now = os.path.join(KEEP, rel), os.path.join(common.RA, rel)
            try:
                with open(was, "rb") as a, open(now, "rb") as b:
                    if a.read() == b.read():
                        continue
            except OSError:
                pass
            s = os.stat(was)
            os.makedirs(os.path.dirname(now), exist_ok=True)
            shutil.copy2(was, now + ".parlorcade-tmp")
            os.chown(now + ".parlorcade-tmp", s.st_uid, s.st_gid)
            os.replace(now + ".parlorcade-tmp", now)
            fixed.append(rel)
        for name in GUARD[1:]:
            for p in list(files_under(os.path.join(common.RA, name))):
                rel = os.path.relpath(p, common.RA)
                if rel not in kept and not os.path.islink(p):
                    os.remove(p)
                    fixed.append(rel)
        shutil.rmtree(KEEP)
    if os.path.lexists(CFG):
        os.remove(CFG)
    if os.path.isdir(OUT) and not os.path.islink(OUT):
        shutil.rmtree(OUT)
    return fixed


def write_settings(hz, play=False):
    if os.path.lexists(OUT):
        os.remove(OUT) if os.path.islink(OUT) else shutil.rmtree(OUT)
    os.mkdir(OUT)
    os.chmod(OUT, 0o777)  # RetroArch runs as a user of its own
    off = ("config_save_on_exit", "cloud_sync_enable", "cheevos_enable", "history_list_enable",
           "content_runtime_log", "content_runtime_log_aggregate", "savestate_auto_save",
           "savestate_auto_load", "discord_allow", "savefiles_in_content_dir", "savestates_in_content_dir")
    folders = ("savefile_directory", "savestate_directory", "runtime_log_directory", "screenshot_directory")
    if os.path.lexists(CFG):
        os.remove(CFG)
    with open(CFG, "w") as f:
        f.write('audio_mute_enable = "true"\n')
        f.writelines(f'{k} = "false"\n' for k in off)
        if not at_60(hz):  # a slow screen would hold every game back: pace by sound
            f.write('video_vsync = "false"\n')
        f.writelines(f'{k} = "{OUT}"\n' for k in folders)
        if play:  # the pretend gamepad is player 1, and its right stick's click takes a picture
            f.write(f'input_player1_reserved_device = "{Pad.VENDOR:04x}:{Pad.PRODUCT:04x} {Pad.NAME}"\n'
                    'input_player1_device_reservation_type = "2"\n'
                    'input_screenshot_btn = "8"\ninput_enable_hotkey_btn = "nul"\n'
                    'input_menu_toggle_gamepad_combo = "0"\ninput_quit_gamepad_combo = "0"\n'
                    'video_gpu_screenshot = "false"\nnotification_show_screenshot = "false"\n')
    os.chmod(CFG, 0o644)


# ---- Watching the TV ---------------------------------------------------------

class Buttons:
    """Any key press on anything connected to the TV, remotes included."""
    SIZE = struct.calcsize("llHHi")

    def __init__(self, folder="/dev/input"):
        self.fds = {}
        for p in glob.glob(os.path.join(folder, "event*")):
            try:
                self.fds[p] = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                pass

    def pressed(self):
        hit = None
        for p, fd in list(self.fds.items()):
            while True:
                try:
                    data = os.read(fd, self.SIZE * 64)
                except BlockingIOError:
                    break
                except OSError:  # unplugged
                    os.close(self.fds.pop(p))
                    break
                if not data:
                    break
                for i in range(0, len(data) - self.SIZE + 1, self.SIZE):
                    _, _, kind, _, value = struct.unpack_from("llHHi", data, i)
                    if kind == 1 and value == 1:
                        hit = os.path.basename(p)
        return hit


class Pad:
    """A pretend gamepad, made with the kernel's uinput. RetroArch can't tell it
    from a real one, so nothing needs opening up. It goes by the ids of the pad
    every program knows the buttons of."""
    VENDOR, PRODUCT, NAME = 0x045e, 0x028e, "Microsoft X-Box 360 pad"
    KEYS = {"a": 0x130, "b": 0x131, "x": 0x133, "y": 0x134, "l": 0x136, "r": 0x137, "select": 0x13a,
            "start": 0x13b, "guide": 0x13c, "l3": 0x13d, "picture": 0x13e}  # guide is never pressed
    WAYS = {"left": (0, -1), "right": (0, 1), "up": (1, -1), "down": (1, 1)}

    def __init__(self, path="/dev/uinput"):
        import fcntl
        self.plan, self.held = [], []
        self.fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        for kind in (1, 3):                      # keys, axes
            fcntl.ioctl(self.fd, 0x40045564, kind)
        for k in self.KEYS.values():
            fcntl.ioctl(self.fd, 0x40045565, k)
        low, high = [0] * 64, [0] * 64
        for axis in (0, 1, 2, 3, 4, 5, 16, 17):  # sticks, triggers, d-pad
            fcntl.ioctl(self.fd, 0x40045567, axis)
            low[axis], high[axis] = (0, 255) if axis in (2, 5) else (-1, 1) if axis > 5 else (-32768, 32767)
        os.write(self.fd, struct.pack("80s4HI256i", self.NAME.encode(), 3, self.VENDOR, self.PRODUCT, 0x110, 0,
                                      *high, *low, *[0] * 128))
        fcntl.ioctl(self.fd, 0x5501)

    def send(self, what, on):
        if what in self.KEYS:
            events = [(1, self.KEYS[what], int(on))]
        else:  # the d-pad and the left stick together: some systems only know one
            axis, way = self.WAYS[what]
            events = [(3, 16 + axis, way * on), (3, axis, way * on * 32767)]
        os.write(self.fd, b"".join(struct.pack("llHHi", 0, 0, *e) for e in events + [(0, 0, 0)]))

    def begin(self, plan):
        self.let_go()
        self.plan = sorted(plan)

    def tick(self, t):
        """Do what the plan says for `t` seconds into the game."""
        for until, what in [h for h in self.held if h[0] <= t]:
            self.send(what, False)
            self.held.remove((until, what))
        while self.plan and self.plan[0][0] <= t:
            _, what, secs = self.plan.pop(0)
            if what not in [w for _, w in self.held]:
                self.send(what, True)
                self.held.append((t + secs, what))

    def let_go(self):
        self.plan = []
        for _, what in self.held:
            self.send(what, False)
        self.held = []

    def close(self):
        self.let_go()
        os.close(self.fd)  # which also takes the gamepad away


COINS = ("arcade", "neogeoaes", "neogeomvs")  # Select puts a coin in


def read_steps(text):
    """"start-w3-right2" -> [("start", 0.15), ("w", 3), ("right", 2)], or None."""
    out = []
    for word in text.split("-"):
        m = re.fullmatch(r"(w|a|b|x|y|l|r|select|start|left|right|up|down)(\d{0,3})", word)
        if not m:
            return None
        out.append((m[1], int(m[2]) if m[2] else 1 if m[1] == "w" else 0.15))
    return out


def play_plan(slug, secs, steps=None):
    """What to press when: [(seconds, button, how long)]. Through the menus
    first (by `steps` if there are any), then moving about, mostly to the
    right, and no more Start, which pauses most games. The same every time."""
    rnd, plan, t = random.Random(slug), [], 2.0
    menus = secs * 0.4
    n = 0
    for what, long in steps or ():
        if what != "w":
            plan.append((t, what, long))
            long += 0.5
        t += long
    while t < menus and not steps:
        if slug in COINS and n % 6 == 0:
            plan.append((t, "select", 0.15))
            t += 0.8
        plan.append((t, ("start", "a", "b")[n % 3], 0.15))
        t += 1.1
        n += 1
    while t < secs - 1:
        long = rnd.uniform(0.8, 2.2)
        plan.append((t, rnd.choice(("right", "right", "right", "left", "up", "down")), long))
        for k in range(int(long / 0.45)):
            plan.append((t + 0.1 + k * 0.45, rnd.choice("aabbxy"), rnd.choice((0.1, 0.3))))
        t += long + 0.1
    return [p for p in plan if p[0] < secs - 1] + [(secs * p, "picture", 0.1) for p in (0.25, 0.5, 0.65, 0.8, 0.93)]


def front():
    return common.luna("luna://com.webos.applicationManager/getForegroundAppInfo", {}).get("appId", "")


def screen_hz(secs=2):
    """How often the screen really refreshes, counted; None if it can't be.
    A TV can be stuck at 50 while telling apps it does 60. This waits for each
    refresh: the TV's own count stands still while the picture does."""
    import fcntl
    form = "iIll"  # drm_wait_vblank: type (1 = relative), sequence, seconds, microseconds
    ask = 3 << 30 | struct.calcsize(form) << 16 | 0x64 << 8 | 0x3a
    try:
        fd = os.open("/dev/dri/card0", os.O_RDWR)
        try:
            began, seen = time.monotonic(), []
            while time.monotonic() - began < secs:
                b = bytearray(struct.pack(form, 1, 1, 0, 0))
                fcntl.ioctl(fd, ask, b)
                _, n, s, us = struct.unpack(form, b)
                seen.append((n, s + us / 1e6))
        finally:
            os.close(fd)
    except OSError:
        return None
    (n, at), (last, end) = seen[0], seen[-1]
    return round((last - n) / (end - at), 1) if end > at else None


def at_60(hz):
    return hz is None or abs(hz / 60 - round(hz / 60)) < 0.02 and hz > 58


def screen_on():
    return common.luna("luna://com.webos.service.tvpower/power/getPowerState", {}).get("state") in ("Active", "Screen Saver")


def ra_pid(known=None):
    """RetroArch's process id; with `known`, only whether that one still runs."""
    for pid in [str(known)] if known else filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/stat") as f:
                text = f.read()
                if "(retroarch.bin)" in text and text.rsplit(")", 1)[1].split()[0] != "Z":  # not one that has ended
                    return int(pid)
        except OSError:
            pass
    return None


def usage(pid):
    """(CPU seconds used, most memory used in MB) of a process."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            t = f.read().rsplit(")", 1)[1].split()
        with open(f"/proc/{pid}/status") as f:
            peak = re.search(r"VmHWM:\s+(\d+)", f.read())
        return (int(t[11]) + int(t[12])) / os.sysconf("SC_CLK_TCK"), int(peak[1]) // 1024 if peak else 0
    except (OSError, IndexError):
        return None


def close_retroarch():
    for sig, wait in ((signal.SIGTERM, 8), (signal.SIGKILL, 3)):
        end = time.monotonic() + wait
        pid = ra_pid()
        if not pid:
            return
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            return
        while ra_pid() and time.monotonic() < end:
            time.sleep(0.2)


# ---- One system --------------------------------------------------------------

def run(test, secs, buttons, pad=None, steps=None):
    for p in [SHOT, common.RA_LOG] + glob.glob(os.path.join(OUT, "*.png")):
        if os.path.exists(p):
            os.remove(p)
    frames = secs * 60
    for _ in range(16):  # webOS ignores a launch while the last one is still closing
        if front() != common.RETROARCH_APP:
            break
        time.sleep(0.5)
    params = {"rom": test["path"], "core": test["core"], "cfg": CFG, "test": str(frames)}
    r = common.luna("luna://com.webos.applicationManager/launch", {"id": common.RETROARCH_APP, "params": params})
    asked = time.monotonic()
    if not r.get("returnValue"):
        return {"result": "failed", "note": "webOS didn't open RetroArch."}
    pid = began = done = cpu0 = None
    seen = away = 0
    peak = last = looked = 0
    timed_out = False
    while True:
        now = time.monotonic()
        hit = buttons.pressed()
        if hit:
            raise Stopped(f"a button was pressed ({hit})")
        if not pid:
            pid = ra_pid()
            if not pid and now - asked > 20:
                if os.path.exists(common.RA_LOG):
                    break  # it came and went between two looks; its log says why
                return {"result": "failed", "note": "RetroArch didn't start."}
        elif not ra_pid(pid):
            break
        if pid and not began:
            try:
                with open(common.RA_LOG, errors="replace") as f:
                    text = f.read()
            except OSError:
                text = ""
            if re.search(r"\[Audio\] Started|Failed to initialize audio", text):
                began = now
                cpu0 = usage(pid)
                if pad:
                    pad.begin(play_plan(test["slug"], secs, steps))
        if pad and began and not done:
            pad.tick(now - began)
        if began and not done and os.path.exists(SHOT):
            done = now  # the last frame; closing takes a few seconds more
        u = pid and not done and usage(pid)
        if u:
            last, peak = u[0], max(peak, u[1])
        if now - looked > 1.5:
            looked = now
            on = front()
            seen = seen or on == common.RETROARCH_APP
            away = away + 1 if seen and on != common.RETROARCH_APP and pid and os.path.exists(f"/proc/{pid}") else 0
            if away >= 2:
                raise Stopped(f"another app was opened ({on or 'none'})")
        if now - (began or asked) > (secs * 4 if began else LOADING + secs * 4):
            timed_out = True
            close_retroarch()
            break
        time.sleep(0.05)
    end = time.monotonic()
    if pad:
        pad.let_go()
    on_the_way = sorted((p for p in glob.glob(os.path.join(OUT, "*.png")) if p != SHOT), key=os.path.getmtime)
    for n, p in enumerate(on_the_way, 1):
        shutil.copyfile(p, os.path.join(RESULTS, f"{test['slug']}-{n}.png"))
    try:
        with open(common.RA_LOG, errors="replace") as f:
            text = f.read()
    except OSError:
        text = ""
    fps = target_fps(log_fps(text))
    ran = (done or end) - began if began else None
    if ran is not None and ran < 1:  # the log only reached the disk at the end
        ran = None
    shot = os.path.exists(SHOT) and os.path.getsize(SHOT) > 0
    blank = None
    if shot:
        with open(SHOT, "rb") as f:
            data = f.read()
        blank = png_blank(data)
        with open(os.path.join(RESULTS, test["slug"] + ".png"), "wb") as f:
            f.write(data)
    why = None
    if not shot:
        p = playing.launch_problem(0, test["game"])
        why = "It was still not done after four times as long as it should take." if timed_out else p and p["why"]
        with open(os.path.join(RESULTS, test["slug"] + ".log"), "w") as f:
            f.write(text[-20000:])
    result, speed, note = verdict(ran, frames, fps, shot, blank, why)
    out = {"result": result, "speed": speed, "note": note, "fps": fps, "memory_mb": peak}
    if pad:
        out["pictures"] = len(on_the_way)
    if ran:
        out["loaded_in"] = round(began - asked, 1)
        out["ran"], out["closed_in"] = round(ran, 1), round(end - (done or end), 1)
        out["cpu_percent"] = round(100 * (last - (cpu0[0] if cpu0 else 0)) / ran)  # 100 is one whole core
    return out


WORDS = {"ok": "full speed", "slow": "too slow", "failed": "failed", "check": "look at it"}


def main():
    a = argparse.ArgumentParser(description="Try one game of every system on this TV.")
    a.add_argument("systems", nargs="*", help="RomM's short names, like nes or n64; none means all")
    a.add_argument("--secs", type=int, default=30, help="seconds per game (default 30)")
    a.add_argument("--play", action="store_true", help="press buttons with a pretend gamepad")
    a.add_argument("--steps", type=read_steps, help="play one system, pressing these first: start-w3-a-right2")
    a.add_argument("--list", action="store_true", help="only show what would be tested")
    o = a.parse_args()
    if not 5 <= o.secs <= 600:
        sys.exit("--secs must be 5 to 600")
    if "--steps" in " ".join(sys.argv[1:]):
        if not o.steps or len(o.systems) != 1:
            sys.exit("--steps needs one system, and buttons like start-select-a-right2-w3")
        o.play = True
    unknown = [s for s in o.systems if s not in emulators.CORES]
    if unknown:
        sys.exit("unknown system: " + ", ".join(unknown))
    tests, without = choose(installs.load_tracked()["games"], emulators.CORES, o.systems)
    if o.list:
        for t in tests:
            print(f"{t['slug']:<14} {t['game']}")
        served = set() if o.systems else emulators.server_slugs(common.load_state().get("access_token"))
        print(f"\n{len(tests)} to test, about {max(1, round(len(tests) * (o.secs + 12) / 60))} min.")
        print("On your RomM, but no game on this TV: " + (", ".join(s for s in without if not served or s in served) or "none"))
        return
    if not tests:
        sys.exit("None of these systems has a game on this TV.")
    if ra_pid():
        sys.exit("RetroArch is open. Close it first.")
    if not screen_on():
        sys.exit("The TV's screen is off. Turn it on first.")
    with open(os.path.join(common.APP, "retroarch"), errors="replace") as f:
        if "parlorcade-test.cfg" not in f.read():
            sys.exit("RetroArch's launcher is older than this test. Update Parlorcade's service first.")

    def stop(*_):
        raise Stopped("the test was told to stop")
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, stop)
    put_back()  # after a run that lost power
    shutil.rmtree(RESULTS, ignore_errors=True)
    os.makedirs(RESULTS, 0o700)
    before, was_front = fingerprint(WATCH), front()
    common.luna("luna://com.webos.notification/createToast",
                {"message": "Parlorcade is testing your systems. Press any button to stop."})
    results, stopped, hz, pad = [], None, screen_hz(), None
    if not at_60(hz):
        print(f"This TV's screen refreshes {hz:g} times a second, not 60, so most games will play slow on it. "
              "Turning the TV off and on may fix that. The speeds below are what the TV could do.")
    try:
        keep_files()
        write_settings(hz, o.play)
        buttons = Buttons()  # before the pretend gamepad, whose presses mustn't stop the test
        if o.play:
            pad = Pad()
            time.sleep(1)
        for n, t in enumerate(tests, 1):
            print(f"[{n}/{len(tests)}] {t['system']}: {t['game']} ... ", end="", flush=True)
            r = run(t, o.secs, buttons, pad, o.steps)
            results.append({**t, **r})
            print(WORDS[r["result"]] + (f" ({r['speed']}%)" if r.get("speed") else "") + (f": {r['note']}" if r.get("note") else ""), flush=True)
    except Stopped as e:
        stopped = str(e)
    finally:
        for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(s, signal.SIG_IGN)  # finish tidying up
        close_retroarch()
        if pad:
            pad.close()
        fixed = put_back()
        after = fingerprint(WATCH)
        touched = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        report = setup.tv_report()
        with open(os.path.join(RESULTS, "results.json"), "w") as f:
            json.dump({"tv": report, "screen_hz": hz, "secs": o.secs, "played": o.play, "stopped": stopped, "restored": fixed,
                       "saves_changed": touched, "results": results}, f, indent=1)
    if not stopped and was_front and was_front != common.RETROARCH_APP:
        common.luna("luna://com.webos.applicationManager/launch", {"id": was_front})
    if stopped:
        print(f"\nStopped: {stopped}.")
    print(f"RetroArch's files: {'put back ' + str(len(fixed)) if fixed else 'unchanged'}. Saves: {'CHANGED ' + ', '.join(touched) if touched else 'untouched'}.")
    sys.exit(2 if stopped else 0)


if __name__ == "__main__":
    main()
