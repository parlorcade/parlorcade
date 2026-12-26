# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Answering webOS's screensaver while a game is played, and the permission that takes."""
import json, os, re, struct, sys, time

from . import common, netplay, playing

# webOS doesn't count gamepad buttons pressed in RetroArch as activity, so its
# screensaver would start over a game once its delay runs out. It asks
# registered clients first, and one "no" keeps it off. The answer only counts
# from the connection that registered: luna-send opens a new one per call, so
# its answers are accepted and then ignored. Hence a helper that speaks to
# webOS's bus library itself, in its own process (a fault in native code can't
# take the service down) and only while a game runs.
#
# A paused game should let the screensaver start, but most games pause
# themselves, which nothing outside them can tell. So the helper watches the
# gamepads: nothing pressed for IDLE seconds and the answer is yes.
#
# RetroArch can refuse the screensaver too, but not under Parlorcade: webOS's
# permission for it names its program file, and our launcher has taken that
# name (the real one is retroarch.bin), so webOS turns it away. Don't "fix" that
# permission: RetroArch 1.22.2 then says no for as long as a game is open,
# paused or not, and its no beats the helper's yes. (Tried on webOS 11.)

TVPOWER = "luna://com.webos.service.tvpower/power/"
SAVER_CLIENT = "parlorcade"

# webOS only lets a program on its bus if a role file names that program. Some
# TVs come with one for their Python, others don't, and one for all of Python
# would let every script on. So the helper runs from its own copy of Python's
# small starter program, and the role names only that copy, only for the
# screensaver's service, with the functions webOS calls public.
SAVER_EXE = os.path.join(common.BASE, "parlorcade-saver")
SAVER_NAMES = ("io.github.parlorcade.saver", "io.github.parlorcade.saver.check")
LUNA_DIR = "/var/luna-service2-dev"  # where webOS looks for installed apps' permissions


def saver_files():
    """The permission: {path: content}."""
    n = SAVER_NAMES[0]
    role, client = (os.path.join(LUNA_DIR, d, n + ".json") for d in ("roles.d", "client-permissions.d"))
    return {role: {"exeName": SAVER_EXE, "type": "regular", "allowedNames": list(SAVER_NAMES),
                   "permissions": [{"service": s, "outbound": ["com.webos.service.tvpower"]} for s in SAVER_NAMES]},
            client: {s: ["public"] for s in SAVER_NAMES},
            os.path.join(LUNA_DIR, "manifests.d", n + ".json"):  # last: it points at the other two
                {"id": n, "version": "1.0.0", "roleFiles": [role], "clientPermissionFiles": [client]}}


def rescan_permissions():
    """Have webOS read the permission files again: all of them, since its
    quicker scan skips ones it has seen before, changed or not."""
    import subprocess
    for how in ("scan-services", "scan-volatile-dirs"):
        try:
            if subprocess.run(["ls-control", how], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=20).returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass


def grant_saver():
    """Put the helper's program and permission in place, if they aren't yet
    (a webOS update can bring another Python)."""
    with open(common.python_exe(), "rb") as f:
        python = f.read()
    try:
        with open(SAVER_EXE, "rb") as f:
            same = f.read() == python
    except OSError:
        same = False
    if not same:
        with open(SAVER_EXE + ".tmp", "wb") as f:
            f.write(python)
        os.chmod(SAVER_EXE + ".tmp", 0o755)
        os.replace(SAVER_EXE + ".tmp", SAVER_EXE)
    if not os.path.isdir(LUNA_DIR):
        return
    changed = False
    for path, want in saver_files().items():
        text = json.dumps(want, indent=1) + "\n"
        if common.read_text(path) == text:
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w") as f:
            f.write(text)
        os.chmod(path + ".tmp", 0o644)
        os.replace(path + ".tmp", path)
        changed = True
    if changed:
        rescan_permissions()
        time.sleep(1)  # the bus takes it in on its own time
        common.log("screensaver: permission set up")


def revoke_saver():
    gone = [p for p in reversed(list(saver_files())) if os.path.exists(p)]
    for p in gone:
        os.remove(p)
    if os.path.exists(SAVER_EXE):
        os.remove(SAVER_EXE)
    if gone:
        rescan_permissions()


def run_saver(command):
    """Run the helper: from its own program, else as plain Python, which does
    on TVs whose webOS allows that. The last run's result."""
    import subprocess
    for exe in (SAVER_EXE, common.python_exe()):
        if not os.path.exists(exe):
            continue
        r = subprocess.run([exe, "-u", common.SCRIPT, command],
                           stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if r.returncode == 0:
            break
    return r


def saver_works():
    """Whether webOS lets the helper answer for the screensaver, by trying."""
    try:
        return run_saver("screensaver-check").returncode == 0
    except Exception:
        return False


IDLE = int(os.environ.get("PARLORCADE_IDLE", "300"))
EV_KEY, EV_ABS, KEY_A = 1, 3, 30
BTN_PADS = (0x120, 0x130)  # the first button of a joystick, and of a gamepad


class Pads:
    """When a gamepad was last used. Opened alongside RetroArch, never grabbed."""

    def __init__(self, devices="/proc/bus/input/devices", folder="/dev/input", now=time.monotonic):
        self.devices, self.folder, self.now = devices, folder, now
        self.open, self.last, self.seen = {}, now(), False

    def scan(self):
        """Open gamepads that appeared; connecting one counts as using it."""
        try:
            with open(self.devices) as f:
                here = pads_in(f.read())
        except OSError:
            return
        for gone in set(self.open) - set(here):
            os.close(self.open.pop(gone)[0])
        for ev in here:
            if ev not in self.open:
                try:
                    fd = os.open(os.path.join(self.folder, ev), os.O_RDONLY | os.O_NONBLOCK)
                except OSError:
                    continue
                self.open[ev] = (fd, {})
                self.last, self.seen = self.now(), True

    def read(self):
        """Take in what was pressed; True if anything was."""
        size, used = struct.calcsize("llHHi"), False
        for ev, (fd, rest) in list(self.open.items()):
            while True:
                try:
                    data = os.read(fd, size * 64)
                except BlockingIOError:
                    break
                except OSError:  # unplugged
                    os.close(self.open.pop(ev)[0])
                    break
                if not data:
                    break
                for i in range(0, len(data) - size + 1, size):
                    _, _, kind, code, value = struct.unpack_from("llHHi", data, i)
                    used = stirred(kind, code, value, rest, lambda c: axis_span(fd, c)) or used
        if used:
            self.last = self.now()
        return used

    def idle(self):
        return self.seen and self.now() - self.last >= IDLE


def pads_in(text, bits=struct.calcsize("l") * 8):
    """The event devices in /proc/bus/input/devices that are gamepads. The TV's
    own remotes claim to be joysticks too, but webOS watches those itself."""
    out = []
    for block in text.split("\n\n"):
        name = re.search(r'^N: Name="(.*)"', block, re.M)
        ev = re.search(r"^H: Handlers=.*\b(event\d+)", block, re.M)
        keys = re.search(r"^B: KEY=(.+)", block, re.M)
        if not (name and ev and keys) or name[1].startswith(("LGE ", "LG ")):
            continue
        have = sum(int(w, 16) << (i * bits) for i, w in enumerate(reversed(keys[1].split())))
        if any(have >> b & 1 for b in BTN_PADS) and not have >> KEY_A & 1:
            out.append(ev[1])
    return out


def axis_span(fd, code):
    """How far an axis can move, from the driver (EVIOCGABS)."""
    import fcntl
    try:
        _, low, high = struct.unpack_from("3i", fcntl.ioctl(fd, 0x80184540 + code, bytes(24)))
        return max(high - low, 1)
    except OSError:
        return 65535


def stirred(kind, code, value, rest, span):
    """Did someone do this, or is it a stick that never sits quite still?
    rest keeps each axis's range and the place it last really moved to."""
    if kind == EV_KEY:
        return value == 1
    if kind != EV_ABS or code >= 0x28:  # touch and motion
        return False
    if code in (0x10, 0x11):  # the d-pad
        return value != 0
    if code not in rest:
        rest[code] = [span(code), value]
    elif abs(value - rest[code][1]) * 5 > rest[code][0]:
        rest[code][1] = value
        return True
    return False


def saver_reply(payload, foreground, idle=lambda: False):
    """The answer to one message on the subscription, or None if it isn't a
    request. foreground() gives the id of the app on screen."""
    try:
        m = json.loads(payload)
    except ValueError:
        return None
    if not isinstance(m, dict) or not m.get("timestamp"):
        return None
    return {"clientName": SAVER_CLIENT, "timestamp": m["timestamp"],
            "ack": foreground() != common.RETROARCH_APP or idle()}


def cmd_screensaver(check=False):
    """Answer webOS's screensaver requests until RetroArch closes. check: only
    see whether webOS accepts the registration."""
    import ctypes as C
    import signal

    class LSError(C.Structure):
        _fields_ = [("code", C.c_int), ("message", C.c_char_p), ("rest", C.c_void_p * 16)]
    ptr, err = C.c_void_p, C.POINTER(LSError)
    callback = C.CFUNCTYPE(C.c_bool, ptr, ptr, ptr)
    C.CDLL(None).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG: end with the service
    ls, glib = C.CDLL("libluna-service2.so.3"), C.CDLL("libglib-2.0.so.0")
    for fn, args, res in (
            (ls.LSErrorInit, [err], C.c_bool),
            (ls.LSRegister, [C.c_char_p, C.POINTER(ptr), err], C.c_bool),
            (ls.LSGmainContextAttach, [ptr, ptr, err], C.c_bool),
            (ls.LSCall, [ptr, C.c_char_p, C.c_char_p, callback, ptr, ptr, err], C.c_bool),
            (ls.LSMessageGetPayload, [ptr], C.c_char_p),
            (glib.g_main_context_new, [], ptr),
            (glib.g_main_context_iteration, [ptr, C.c_int], C.c_int)):
        fn.argtypes, fn.restype = args, res
    e, bus, said, accepted = LSError(), ptr(), [], []
    own = os.path.realpath("/proc/self/exe") == os.path.realpath(SAVER_EXE)
    name = SAVER_NAMES[bool(check)].encode() if own else None
    pads, slept = Pads(), []

    def on_screen():
        return common.luna("luna://com.webos.applicationManager/getForegroundAppInfo", {}).get("appId", "")
    ls.LSErrorInit(C.byref(e))

    def need(ok, what):
        if not ok:
            raise RuntimeError(f"{what}: {(e.message or b'').decode('utf-8', 'replace')}")

    def call(method, body, cb):
        need(ls.LSCall(bus, (TVPOWER + method).encode(), json.dumps(body).encode(), cb,
                       None, None, C.byref(e)), method)

    def payload(msg):
        return (ls.LSMessageGetPayload(msg) or b"").decode("utf-8", "replace")

    @callback
    def answered(_, msg, __):
        if '"returnValue": false' in payload(msg):
            common.log(f"screensaver: webOS refused the answer: {payload(msg)}")
        return True

    @callback
    def asked(_, msg, __):
        try:
            first = json.loads(payload(msg))
            if "timestamp" not in first:  # webOS's answer to registering
                accepted.append(first.get("returnValue") is True)
                if not accepted[-1] and not check:
                    common.log(f"screensaver: webOS refused the helper: {payload(msg)}")
                return True
            if check:
                return True
            front = []
            ans = saver_reply(payload(msg), lambda: front.append(on_screen()) or front[0],
                              lambda: pads.idle() and not os.path.exists(netplay.NET_RESTORE))  # online, others may be playing
            if ans:
                if ans["ack"] and front == [common.RETROARCH_APP]:
                    slept[:] = [1]
                    common.log("screensaver: allowed, no gamepad has been touched for a while")
                call("responseScreenSaverRequest", ans, answered)
                if not ans["ack"] and not said:
                    said.append(1)  # once a game is enough
                    common.log("screensaver: refused, a game is on screen")
        except Exception as ex:
            common.log(f"screensaver: {ex}")
        return True

    need(ls.LSRegister(name, C.byref(bus), C.byref(e)), "LSRegister")
    ctx = glib.g_main_context_new()
    need(ls.LSGmainContextAttach(bus, ctx, C.byref(e)), "LSGmainContextAttach")
    call("registerScreenSaverRequest", {"subscribe": True, "clientName": SAVER_CLIENT}, asked)
    if check:
        end = time.monotonic() + 3
        while not accepted and time.monotonic() < end:
            glib.g_main_context_iteration(ctx, 0)
            time.sleep(0.02)
        sys.exit(0 if accepted and accepted[0] else 1)
    look = 0
    while True:
        while glib.g_main_context_iteration(ctx, 0):
            pass
        if pads.read() and slept:
            slept.clear()
            front = on_screen()
            common.log(f"screensaver: gamepad used, {front or 'nothing'} on screen")
            if front in ("", common.RETROARCH_APP) or "screensaver" in front.lower():
                common.luna("luna://com.webos.applicationManager/launch", {"id": common.RETROARCH_APP})
        if time.monotonic() > look:
            if not playing.retroarch_started():
                return
            pads.scan()
            look = time.monotonic() + 2
        time.sleep(0.2)  # webOS waits 3 s for the answer


def screensaver_loop():
    failed = False
    while not common.connected():  # setup hasn't got that far
        time.sleep(5)
    try:
        grant_saver()
    except OSError as e:
        common.log(f"screensaver: permission not set up: {e}")
    while True:
        try:
            if playing.retroarch_started():
                r = run_saver("screensaver")
                if r.returncode and not failed:  # once, not every 5 s of a game
                    common.log(f"screensaver: helper failed: {(r.stderr.strip().splitlines() or [r.returncode])[-1]}")
                failed = bool(r.returncode)
        except Exception as e:  # never let this take the service down
            common.log(f"screensaver: {e}")
        time.sleep(5)
