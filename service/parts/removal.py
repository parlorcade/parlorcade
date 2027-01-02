# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Remove Parlorcade, and noticing that the app was uninstalled."""
import json, os, sys, time

from . import (aside, common, drives, emulators, firmware, installs, launching, netplay, playing,
               retroarch, server)

# From the app (This TV > Remove Parlorcade), which asks what else to delete,
# or by itself when the app has been uninstalled for a while. Both stop the
# service for good, take its boot hook out and put RetroArch back as it was.
# webOS runs nothing of ours during an uninstall, so nobody was asked then:
# that way deletes no files and keeps our own settings for a reinstall.
# RetroArch's settings go back first, within a second or so, as nothing of ours
# runs any more once the TV restarts. Its program is never changed.

BOOT_HOOK = "/var/lib/webosbrew/init.d/60-parlorcade"  # a link into the app's folder
BOOT_LOG = "/var/lib/webosbrew/parlorcade-boot.log"
LUNA_DIR = "/var/luna-service2-dev"  # where webOS looks for installed apps' permissions
GONE_AFTER = int(os.environ.get("PARLORCADE_GONE_AFTER", "10"))  # seconds. An update swaps the folder in one go (webOS 11)
REMOVE_JOB = {"running": False, "finished": False, "step": None, "done": 0, "total": 0, "notes": []}
_removal = {"seen": False, "gone": None, "early": False}


def tracked_files():
    """installed.json of this server and of ones the TV was paired with before."""
    d = os.path.join(common.BASE, "servers")
    old = [os.path.join(d, n, "installed.json") for n in sorted(os.listdir(d))] if os.path.isdir(d) else []
    return [p for p in [installs.TRACKED] + old if os.path.isfile(p)]


def tracked_games():
    """[(path in the games folder, game)] over every tracked_files() list."""
    out = []
    for p in tracked_files():
        try:
            with open(p) as f:
                out += list((json.load(f).get("games") or {}).items())
        except (OSError, ValueError, AttributeError):
            pass
    return out


def game_files(g, quick=False):
    """The files of a game that Parlorcade put on the TV and are there now."""
    root = drives.root_of(g.get("storage"))
    if not root:
        return set()
    return {p for p, m in ((os.path.join(root, f), m) for f, m in g["files"].items()) if common.is_ours(p, m, quick)}


def added_paths(kind, quick=False):
    """Files from added.json that are still there, checked to be inside the folder."""
    base, out = os.path.join(common.RA, "cores") if kind == "cores" else firmware.SYSTEM, []
    for n, m in sorted(firmware.load_added()[kind].items()):
        try:
            p = common.inside(base, *n.split("/"))
        except ValueError:
            continue
        if common.is_ours(p, m, quick):
            out.append(p)
    return out


def total_size(paths):
    n = 0
    for p in paths:
        try:
            n += os.path.getsize(p)
        except OSError:
            pass
    return n


def removal_info():
    cfg = common.load_config()
    games, files, away = 0, set(), False
    for _, g in tracked_games():
        here = game_files(g, quick=True) - files
        games += bool(here)
        files |= here
        away = away or not drives.root_of(g.get("storage"))
    out = {"games": {"count": games, "size": total_size(files)},
           "drive": bool(drives.used_drives(cfg)), "drive_away": away,
           "tools_on_drive": bool(cfg.get("tools_on_drive")), "job": dict(REMOVE_JOB)}
    for kind in ("bios", "cores"):
        paths = added_paths(kind, quick=True)
        out[kind] = {"count": len(paths), "size": total_size(paths)}
    return out


def removal_blocked():
    """Why it can't start now, or None."""
    if REMOVE_JOB["running"]:
        return "Already removing Parlorcade."
    if emulators.CORE_JOB["running"] or drives.TOOLS_JOB["running"] or retroarch.RA_JOB["running"] or common.PROGRESS:
        return "Something is still being installed or moved. Wait for it to finish, then try again."
    if playing.retroarch_started():
        return "Close RetroArch first."
    return None


def prune(top, keep_top=False):
    """Take away empty folders under top, and top itself. Never a file."""
    for d, _, _ in os.walk(top, topdown=False):
        if d == top and keep_top:
            continue
        try:
            os.rmdir(d)
        except OSError:
            pass


def delete_games():
    for key in list(installs.load_tracked()["unfinished"]):
        installs.undo_install(key)
    games = tracked_games()
    REMOVE_JOB.update(done=0, total=len(games))
    gone = {drives.game_path(rel, g) for rel, g in games}
    lists = [os.path.join(d, f) for d in (common.PLAYLISTS, os.path.dirname(playing.HISTORY)) if os.path.isdir(d)
             for f in os.listdir(d) if f.endswith(".lpl")]
    for path in lists:
        try:
            with open(path) as f:
                pl = json.load(f)
            left = [i for i in pl["items"] if i.get("path") not in gone]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if len(left) == len(pl["items"]):
            continue
        if not left:
            os.remove(path)
            continue
        pl["items"] = left
        common.write_playlist_file(path, pl)
    for rel, g in games:
        installs.remove_game(rel, g)
        REMOVE_JOB["done"] += 1
    for store in ["internal"] + drives.used_drives():
        r = drives.root_of(store)
        if not r:
            continue
        with common.as_retroarch():
            prune(r)
        try:
            os.rmdir(os.path.dirname(r))  # the parlorcade folder, unless emulators are in it too
        except OSError:
            pass
    for path in tracked_files():  # what's left is on a drive that isn't here
        t = installs.load_tracked(path)
        t["games"] = {k: g for k, g in t["games"].items() if not drives.root_of(g.get("storage")) or game_files(g)}
        common.save_notes(path, t)


def delete_added(kind):
    paths = added_paths(kind)
    REMOVE_JOB.update(done=0, total=len(paths))
    with common.as_retroarch():
        for p in paths:
            os.remove(p)
            REMOVE_JOB["done"] += 1
    base = os.path.join(common.RA, "cores") if kind == "cores" else firmware.SYSTEM
    for d in {os.path.dirname(p) for p in paths}:  # folders these were in, once empty
        while d.startswith(os.path.realpath(base) + "/") or d.startswith(base + "/"):
            try:
                os.rmdir(d)
            except OSError:
                break
            d = os.path.dirname(d)
    with firmware.ADDED_LOCK:
        a = firmware.load_added()
        a[kind] = {}
        common.write_private(firmware.ADDED, json.dumps(a, indent=1))


def tools_home():
    """RetroArch only reaches the games drive with Parlorcade's help, so its
    emulators, BIOS files and artwork come back inside the TV if they fit."""
    cfg = common.load_config()
    if not os.path.isdir(common.RA):
        return
    if cfg.get("tools_on_drive"):
        mnt = drives.storage_mount()
        size = sum(drives.dir_size(os.path.join(common.RA, n)) for n in drives.TOOLS_DIRS)
        if mnt and size + drives.TOOLS_HEADROOM <= drives.internal_free()["free"]:
            drives.move_tools(False)
            if drives.TOOLS_JOB["error"]:
                raise RuntimeError(drives.TOOLS_JOB["error"])
            base = drives.tools_base(mnt)
            with common.as_retroarch():
                for n in drives.TOOLS_DIRS:
                    prune(os.path.join(base, n))
            try:
                os.rmdir(base)
            except OSError:
                pass
        elif size or not mnt:
            REMOVE_JOB["notes"].append("RetroArch's emulators, BIOS files and artwork are still on the USB drive, in the parlorcade "
                                       "folder: " + ("there isn't room for them inside the TV." if mnt else
                                                     "it wasn't plugged in.") + " RetroArch can download emulators again itself.")
    for n in drives.TOOLS_DIRS:
        link = os.path.join(common.RA, n)
        if drives.our_link(link):
            with common.as_retroarch():
                os.remove(link)
                os.makedirs(link, exist_ok=True)


def undo_ra_settings():
    """Undo ensure_ra_settings: settings that still have our value go back to
    what they were, or out if RetroArch had none. Ones changed since stay.
    Doing it twice does no harm. True if that changed the file."""
    want = retroarch.ra_settings_want()
    have = retroarch.cfg_read(set(want))
    if have.get("webdav_username") != f'"{common.RELAY_USER}"' and not os.path.exists(retroarch.CFG_BEFORE):
        return False  # no settings, or never changed by us
    if not os.path.exists(common.RA_CFG):
        return False
    before = retroarch.settings_before(want)
    # RetroArch may swap the token for a newer one: signed in as ours is ours.
    signed_in = "cheevos_username" in want and have.get("cheevos_username") == f'"{want["cheevos_username"]}"'
    undo = {k for k, v in want.items() if have.get(k) == f'"{retroarch.cfg_value(v)}"' or (signed_in and k.startswith("cheevos_"))}
    with open(common.RA_CFG) as f:
        lines = f.readlines()
    out = []
    for line in lines:
        k = line.partition(" = ")[0]
        if k not in undo:
            out.append(line)
        elif k in before:
            out.append(f"{k} = {before[k]}\n")
    if out == lines:
        return False
    if any(line.strip() for line in out):
        retroarch.write_ra_cfg(out)
    else:
        os.remove(common.RA_CFG)  # RetroArch was never opened
    return True


def restore_ra_settings():
    with retroarch.CFG_LOCK:
        netplay._net_started["at"] = 0
        netplay.netplay_restore()
        undo_ra_settings()
        for p in (retroarch.CFG_BEFORE, retroarch.PUT_BACK):  # a reinstall takes a fresh one
            if os.path.exists(p):
                os.remove(p)


def settings_at_once():
    """Put RetroArch's settings back as soon as the app is gone. The rest waits
    until it's sure that this isn't an update, but webOS can restart at any
    time, without telling anyone, and then nothing of ours runs again."""
    with retroarch.CFG_LOCK:
        if not app_gone():
            if _removal["early"]:
                _removal["early"] = False
                retroarch.ensure_ra_settings()  # it was an update
            return
        if REMOVE_JOB["running"] or REMOVE_JOB["finished"] or not common.took_over():
            return
        # RetroArch writes its settings when it closes, ours included, and then
        # they're put back again. Until then this counts if the TV restarts.
        # Not while it may be writing them.
        if playing.retroarch_started() and (_removal["early"] or not os.path.exists(common.RA_CFG)
                                            or time.time() - os.path.getmtime(common.RA_CFG) < 5):
            return
        _removal["early"] = True
        if undo_ra_settings():
            common.write_private(retroarch.PUT_BACK, json.dumps(retroarch.cfg_mark()))
            common.log("the app is gone: put RetroArch's settings back")


def watch_app():
    said = None
    while True:
        try:
            settings_at_once()
            said = None
        except Exception as e:
            if str(e) != said:
                common.log(f"RetroArch settings: {e}")
            said = str(e)
        time.sleep(1)


def tidy_retroarch():
    launching.uncover()
    launching.own_program()
    with common.as_retroarch(common.APP):
        for p in (common.RA_LOG, netplay.NET_CFG):
            if os.path.exists(p):
                os.remove(p)


def old_saver():
    """Up to 2026.12.13 a helper answered webOS's screensaver during games, with
    a program and a permission of its own. RetroArch does that itself now
    (launching.py), so take them away."""
    import subprocess
    n = "io.github.parlorcade.saver.json"
    gone = [p for p in (os.path.join(LUNA_DIR, d, n) for d in ("manifests.d", "client-permissions.d", "roles.d"))
            if os.path.exists(p)]
    for p in gone + [os.path.join(common.BASE, "parlorcade-saver")]:
        if os.path.exists(p):
            os.remove(p)
    for how in ("scan-services", "scan-volatile-dirs") if gone else ():  # have webOS read its permissions again
        try:
            if subprocess.run(["ls-control", how], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=20).returncode == 0:
                break
        except (OSError, subprocess.TimeoutExpired):
            pass


def unbind_jail():
    for target in sorted(drives.our_mounts()["ours"], reverse=True):  # what's inside another first
        drives.let_go(target)


def remove_boot_hook():
    for p in (BOOT_HOOK, BOOT_LOG):
        if os.path.lexists(p):  # the link leads nowhere once the app is gone
            os.remove(p)


def remove_permissions():
    """The files the Homebrew Channel added to give lgservice/ root. webOS
    can leave them behind: updating the app makes it forget about them."""
    name = os.path.basename(common.app_dir()) + ".service"
    for d in ("/var/luna-service2-dev", "/var/luna-service2"):
        for p in (f"client-permissions.d/{name}.root.json", f"api-permissions.d/{name}.api.public.json",
                  f"api-permissions.d/{name}.api.lunabus.query.json"):
            if os.path.isfile(os.path.join(d, p)):
                os.remove(os.path.join(d, p))


def wipe_base():
    """Delete the service's folder. If games, emulators or BIOS files stay, so
    do the lists of them, for a later install to pick up."""
    import shutil
    keep = set()
    for p in tracked_files():
        if installs.load_tracked(p)["games"]:
            keep.add(p)
    if any(firmware.load_added().values()):
        keep.add(firmware.ADDED)
    if aside.sets():  # they stay, like every save
        keep.add(aside.NOTES)
    for d, dirs, files in os.walk(common.BASE, topdown=False):
        for f in files:
            if os.path.join(d, f) not in keep:
                os.remove(os.path.join(d, f))
        try:
            os.rmdir(d)
        except OSError:
            pass


def remove_parlorcade(games=False, bios=False, cores=False, ask=True):
    """The whole removal. ask: the owner chose this in the app, so sign out and
    delete the settings too; otherwise the app was just uninstalled. A step
    that fails is noted and the rest still happens, so the service always ends up off."""
    def step(text, fn, *args):
        REMOVE_JOB.update(step=text, done=0, total=0)
        try:
            fn(*args)
        except Exception as e:
            common.log(f"removal: {text}: {e}")
            REMOVE_JOB["notes"].append(f"{text} didn't finish: {e}")
    REMOVE_JOB.update(running=True, finished=False, notes=[])
    common.log("removing Parlorcade" + ("" if ask else ": the app was uninstalled")
               + "".join(f", deleting {n}" for n, on in (("games", games), ("BIOS files", bios), ("emulators", cores)) if on))
    if games:
        step("Deleting games", delete_games)
    if bios:
        step("Deleting BIOS files", delete_added, "bios")
    if cores:
        step("Deleting emulators", delete_added, "cores")
    if common.took_over():
        # The quick part first: the TV can be restarted at any time.
        step("Restoring RetroArch's settings", restore_ra_settings)
        step("Tidying up RetroArch's folder", tidy_retroarch)
        on_drive = common.load_config().get("tools_on_drive")
        step("Moving emulators, BIOS files and artwork back", tools_home)
        cfg = common.load_config()
        if on_drive and not ask and not cfg.get("tools_on_drive"):
            common.save_config(dict(cfg, tools_go_back=True))  # when the app is installed again
        step("Letting go of the USB drive", unbind_jail)
    step("Tidying up after older versions", old_saver)
    if ask:
        step("Signing out of RomM", server.unpair)
    step("Stopping Parlorcade", remove_boot_hook)
    step("Taking back root", remove_permissions)
    if ask:  # app.key and relay.key go last: the app still asks how it went
        for n in ("state.json", "cheevos.json", "signins.json", "ha-webhook.url"):
            if os.path.exists(os.path.join(common.BASE, n)):
                os.remove(os.path.join(common.BASE, n))
    REMOVE_JOB.update(step=None, finished=True)
    common.log("Parlorcade is removed" + ("" if ask else "; settings, games, emulators and BIOS files stay"))


def removal_thread(**choices):
    with common.WORK, common.LOCK:  # the main loop and installs never run again
        remove_parlorcade(**choices)
        for _ in range(60):  # until the app has shown the result
            if _removal["seen"]:
                break
            time.sleep(0.5)
        time.sleep(1)
        try:
            wipe_base()
        finally:
            os._exit(0)


def app_gone():
    """Is the app's folder missing? The folder that holds every app must be
    there, or the TV is still starting."""
    d = common.app_dir()
    return not os.path.isdir(d) and os.path.isdir(os.path.dirname(d))


def app_uninstalled():
    """True once the app has been gone for GONE_AFTER seconds."""
    if not app_gone():
        _removal["gone"] = None
        return False
    if _removal["gone"] is None:
        _removal["gone"] = time.monotonic()
    return time.monotonic() - _removal["gone"] >= GONE_AFTER


def cmd_uninstall():
    """uninstall.sh: the same as uninstalling the app, at once."""
    if playing.retroarch_started():
        sys.exit("close RetroArch first")
    remove_parlorcade(ask=False)
    for n in REMOVE_JOB["notes"]:
        print(n)


def pretend_removal():
    REMOVE_JOB.update(running=True, finished=False, notes=[])
    for text in ("Deleting games", "Restoring RetroArch's settings", "Stopping Parlorcade"):
        REMOVE_JOB.update(step=text, done=0, total=0)
        time.sleep(0.8)
    REMOVE_JOB.update(running=False, step=None, finished=True)
