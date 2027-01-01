# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Opening RetroArch on a game, without changing its program."""
import os, shlex, threading, time

from . import common, drives

# webOS hands an app its launch details as one piece of JSON, and RetroArch
# drops that, so webOS can open RetroArch but not say which game. Running it
# with the game as an argument does work, but webOS then doesn't know it's
# open: choosing RetroArch on the home screen would start a second one.
#
# So webOS opens RetroArch as always, and for that one launch a small script
# lies over its program, inside RetroArch's jail: a bind mount, so nothing in
# RetroArch's folder changes, and a restart of the TV clears it whatever
# happens. Once webOS has started the script, the mount is taken away. The
# script waits for that, and runs RetroArch's own program with the game. It
# waits longer than the service looks for it, so a slow TV only takes longer.

PROGRAM = os.path.join(common.APP, "retroarch")
OVER = common.RA_JAIL + PROGRAM  # the same file, as RetroArch's jail shows it
SCRIPT = os.path.join(common.BASE, "start-game.sh")
MARK = "# Parlorcade: open one game (service/parts/launching.py)"
OPENS_WITHIN = 30  # seconds
LOCK = threading.RLock()


# RetroArch has to run from its own path: webOS only lets it sign up from there.
# That's how choosing it on the home screen brings the game back, and how it
# keeps the screensaver off: webOS doesn't count gamepad buttons, and asks.
# RetroArch says no for as long as it's open, paused or not. Don't set
# SDL_VIDEO_ALLOW_SCREENSAVER to change that: 1.22.2 then never answers, and
# webOS takes that for a fault.
def script(args):
    return f"""#!/bin/sh
{MARK}
R={shlex.quote(PROGRAM)}
n=0
while {{ read -r a; read -r a; }} < "$R"; [ "$a" = {shlex.quote(MARK)} ]; do
	[ "$n" -lt {int(OPENS_WITHIN + 10) * 10} ] || exit 1
	sleep 0.1; n=$((n + 1))
done
exec "$R" {shlex.join(args)}
"""


def ready_jail():
    """webOS makes RetroArch's jail when it's first opened after the TV starts,
    and again after an update. Have it made now, so there's something to mount
    in, and the USB drive is there from the start."""
    import subprocess

    def there():
        try:
            return os.path.samefile(OVER, PROGRAM)
        except OSError:
            return False
    jail = ["jailer", "-t", "native_devmode", "-i", common.RETROARCH_APP, "-p", common.APP]
    for cmd in ([jail[0], "-S"] + jail[1:], jail + ["/bin/true"]):
        if there():
            break
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        if r.returncode:
            common.log(f"RetroArch's jail: {(r.stderr or r.stdout).strip()[-300:] or r.returncode}")
    if not there():
        raise RuntimeError("webOS couldn't get RetroArch ready. Open RetroArch from the TV's home screen once, then try again.")
    drives.ensure_jail_mount()


def ours_over():
    """Is our script over RetroArch's program?"""
    return any(where == OVER and m.split()[1].endswith("/" + os.path.basename(SCRIPT)) for m, where in drives.mounts())


def uncover():
    while ours_over():
        drives.mount_cmd("umount", "-l", OVER)


def script_runs():
    """Has webOS started the script? Its command line is the shell's, then the
    program it was started as."""
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if common.read_text(f"/proc/{pid}/cmdline").split("\0")[:2] == ["/bin/sh", PROGRAM]:
            return True
    return False


def start(args):
    """Have webOS open RetroArch with these arguments. False if it won't."""
    with LOCK:
        own_program()
        uncover()  # one left behind would look like a missing jail
        ready_jail()
        for _ in range(20):  # webOS ignores a launch while the last one is still closing
            if not any(a.get("id") == common.RETROARCH_APP
                       for a in common.luna("luna://com.webos.applicationManager/running", {}).get("running", [])):
                break
            time.sleep(0.25)
        with common.fresh(SCRIPT) as f:
            f.write(script(args))
        os.chmod(SCRIPT, 0o755)  # RetroArch's user runs it; the folder is still root's alone
        drives.mount_cmd("mount", "--bind", SCRIPT, OVER)
        try:
            if not common.luna("luna://com.webos.applicationManager/launch", {"id": common.RETROARCH_APP}).get("returnValue"):
                return False
            end = time.monotonic() + OPENS_WITHIN
            while not script_runs():
                if time.monotonic() > end:
                    common.log(f"webOS didn't start RetroArch within {OPENS_WITHIN} seconds")
                    return False
                time.sleep(0.05)
        finally:
            uncover()
        return True


def own_program():
    """Up to 2026.12.13 a launcher of ours took the place of RetroArch's
    program, which was kept as retroarch.bin. Put it back. Only while
    RetroArch is closed."""
    real = os.path.join(common.APP, "retroarch.bin")
    left = [os.path.join(common.APP, ".config", n) for n in ("parlorcade-undo", "parlorcade-launch.log")]
    with LOCK:
        if not os.path.exists(real):
            return
        now = b"Parlorcade"
        if os.path.exists(PROGRAM):
            with open(PROGRAM, "rb") as f:
                now = f.read(200)
        updated = now.startswith(b"\x7fELF")  # RetroArch was, and brought its own along
        if not updated and b"Parlorcade" not in now:
            return  # someone else's launcher
        if updated and not any(map(os.path.exists, left)):
            return  # every version that kept one left these too, so it isn't ours to delete
        with common.as_retroarch(common.APP):
            if updated:
                os.remove(real)
            else:
                os.replace(real, PROGRAM)
            for p in left:
                if os.path.exists(p):
                    os.remove(p)
        common.log("RetroArch has its own program back; games are started without changing it now")
