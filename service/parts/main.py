# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The background service's main loop, and the commands for a terminal."""
import os, sys, threading, time

from . import (aside, common, drives, installs, launching, netplay, playing, relay, removal, retroarch, saves,
               server)


def cmd_pair():
    st = common.load_state()
    if st.get("access_token") and "--again" not in sys.argv:
        print("already paired as device", st["device_id"], "(pair --again to re-pair)")
        return
    try:
        r = server.pair_init()
        print("PAIR CODE:", r["user_code"])
        print("Approve at:", common.SERVER + r["verification_path_complete"])
        print(f"(expires in {r['expires_in']}s)", flush=True)
        t = server.pair_wait(r, common.SERVER)
    except RuntimeError as e:
        sys.exit(str(e))
    print("paired: device", t["device_id"], "scopes", ",".join(t["scopes"]))


def cmd_serve():
    import fcntl
    os.umask(0o022)
    if os.geteuid() == 0:
        os.setgroups([])  # so as_retroarch() leaves nothing of root's
    lock = open(os.path.join(common.BASE, "service.lock"), "a+")  # "w" would wipe a live pid
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("already running")
    lock.truncate(0)
    lock.write(str(os.getpid()))
    lock.flush()
    common.log(f"parlorcade {common.VERSION} service started, server {common.SERVER}, poll {common.POLL}s"
               + (" (preview: app API only)" if common.PREVIEW else ""))
    relay.lock_down()
    try:
        server.finish_learning()
    except Exception as e:  # tried again below
        common.log(f"account: {e}")
    aside.ready()  # finishes a move the TV was switched off in
    try:
        relay.publish_app_key()
    except OSError as e:
        common.log(f"app key: {e}")
    try:
        relay.start_relay()
    except OSError as e:  # the version before may be on its way out: tried again below
        common.log(f"can't listen on port {common.RELAY_PORT} yet: {e}")
    if common.PREVIEW:
        while True:
            time.sleep(5)
            try:
                relay.start_relay()
                relay.publish_app_key()
            except OSError as e:
                common.log(f"app key: {e}")
    try:
        launching.uncover()  # stopped halfway through starting a game
    except OSError as e:
        common.log(f"RetroArch's program: {e}")
    try:
        removal.old_saver()
    except OSError as e:
        common.log(f"the old screensaver helper: {e}")
    threading.Thread(target=playing.now_playing_loop, daemon=True).start()
    threading.Thread(target=saves.saves_loop, daemon=True).start()
    threading.Thread(target=removal.watch_app, daemon=True).start()
    netplay.netplay_restore()  # a netplay launch whose RetroArch exit we didn't see
    threading.Thread(target=netplay.core_names, daemon=True).start()  # warm the cache
    delay, last_err, listen_err, account_err = common.POLL, None, None, None
    while True:
        with common.WORK:
            common.rotate_log()
            try:
                if common.connected() and not playing.retroarch_started():
                    launching.own_program()
            except (OSError, RuntimeError) as e:
                common.log(f"RetroArch's program: {e}")
            try:
                retroarch.ensure_ra_settings()
            except Exception as e:
                common.log(f"RetroArch settings: {e}")
            try:
                server.learn_account()
                account_err = None
            except Exception as e:
                if str(e) != account_err:
                    common.log(f"account: {e}")
                account_err = str(e)
            st = common.load_state()
            if not common.SERVER:
                err, delay = "no RomM server set up yet (the app's first setup step)", 60
            elif not st.get("access_token"):
                err, delay = "not paired yet (the app's Pair step)", 60
            elif not common.connected():
                err, delay = ("waiting for setup to connect RetroArch" if os.path.isdir(common.app_dir())
                              else "the app is gone: updating, or uninstalled"), 60
            else:
                try:
                    installs.claim_once(st)
                    err, delay = None, common.POLL
                except drives.StorageMissing as e:
                    # Don't claim: requests stay pending in RomM until the drive is back.
                    err, delay = str(e), 30
                except installs.ClaimError as e:
                    # 401: the device was deleted in RomM; the app asks to pair again.
                    err = str(e)
                    delay = 120 if e.code in (401, 403) else min(delay * 2, 120)
                except Exception as e:  # network down, TV waking from standby, ...
                    err, delay = f"error: {e}", min(delay * 2, 120)
        if err != last_err:  # log transitions only, not every failed poll
            common.log(err or "connected")
            last_err = err
        # The jail bind is checked every 2 s so a game started right after the
        # jail appears (first RetroArch launch after boot) still finds its drive.
        until = time.monotonic() + delay
        while time.monotonic() < until:
            with common.WORK:
                try:
                    if common.connected():
                        drives.ensure_jail_mount()
                        drives.ensure_drive_tools()
                except Exception as e:
                    common.log(f"jail mount check failed: {e}")
                aside.ready()
                try:
                    relay.start_relay()
                    relay.publish_app_key()
                except OSError as e:
                    if str(e) != listen_err:
                        common.log(f"app: {e}")
                    listen_err = str(e)
                if removal.app_uninstalled() and not removal.removal_blocked():
                    removal.remove_parlorcade(ask=False)
                    return
            if common.WAKE.wait(common.TICK):
                common.WAKE.clear()
                break  # the app queued an install: claim now
