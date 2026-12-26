# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""RetroArch itself: installing it, its settings, and our launcher in front of it."""
import json, os, threading, time
import urllib.request

from . import achievements, common, netplay, playing, saves

WRAPPER_SRC = os.path.join(common.BASE, "retroarch-wrapper.sh")
CFG_BEFORE = os.path.join(common.BASE, "retroarch.cfg.before-parlorcade")
UNDO = os.path.join(common.APP, ".config", "parlorcade-undo")


def heal():
    """Put the launch wrapper back, which a RetroArch update from the Homebrew
    Channel replaces with the real program."""
    main, real = os.path.join(common.APP, "retroarch"), os.path.join(common.APP, "retroarch.bin")
    if not os.path.exists(main) or not common.connected():
        return
    try:
        with open(main, "rb") as f:
            is_elf = f.read(4) == b"\x7fELF"
        if is_elf and os.path.exists(WRAPPER_SRC):
            with open(WRAPPER_SRC, "rb") as src:
                want = src.read()
            with common.as_retroarch(common.APP):
                os.replace(main, real)
                put_wrapper(main, want)
            common.log("RetroArch was installed or updated: put the launch wrapper in place")
        elif not is_elf and os.path.exists(WRAPPER_SRC) and os.path.exists(real):
            # A newer wrapper came with a service update: put it in place.
            with open(main, "rb") as f, open(WRAPPER_SRC, "rb") as src:
                have, want = f.read(), src.read()
            if have != want:
                with common.as_retroarch(common.APP):
                    put_wrapper(main, want)
                common.log("updated the launch wrapper")
    except (OSError, RuntimeError) as e:
        common.log(f"heal wrapper failed: {e}")


def put_wrapper(main, text):
    with common.fresh(main + ".tmp", "wb") as f:
        f.write(text)
    os.chmod(main + ".tmp", 0o755)
    os.replace(main + ".tmp", main)


# RetroArch settings the service relies on:
# Cloud Sync through the loopback relay; Close Content quits RetroArch for
# games started directly ("CLI" = 2) so the app comes back; Select + Start
# (Create + Options on a PS5 pad) opens the menu. RetroArch rewrites its config
# on exit, so this only runs while RetroArch is closed.
def ra_settings_want():
    want = {"cloud_sync_enable": "true", "cloud_sync_driver": "webdav",
            "webdav_url": common.RELAY_URL,
            # The relay wants these (relay.key), so nothing else on the TV can
            # use it to reach RomM with the TV's token.
            "webdav_username": common.RELAY_USER, "webdav_password": common.secret("relay.key"),
            "cloud_sync_sync_configs": "false", "quit_on_close_content": "2",
            "input_menu_toggle_gamepad_combo": "4"}
    want.update(achievements.cheevos_want())
    return want


def cfg_value(v):
    """A value for a retroarch.cfg line (key = "value"). A quote or line break
    would end the value and let the rest set other settings, so they go."""
    return "".join(c for c in str(v) if c != '"' and ord(c) >= 32 and c != "\x7f")


def write_ra_cfg(lines):
    """Write retroarch.cfg whole. RetroArch rewrites it on exit, so it's RetroArch's file."""
    tmp = common.RA_CFG + ".parlorcade-tmp"
    with common.as_retroarch():
        with common.fresh(tmp) as f:
            f.writelines(lines)
        os.replace(tmp, common.RA_CFG)


def settings_before(want):
    """What the settings we change were before, as {key: value with its quotes}."""
    before = {}
    try:
        with open(CFG_BEFORE) as f:
            for line in f:
                k, _, v = line.partition(" = ")
                if k in want:
                    before[k] = v.strip()
    except OSError:
        pass
    if "127.0.0.1" in before.get("webdav_url", "") and "/api/sync/retroarch/" in before["webdav_url"]:
        return {}  # copied when already set up by an earlier install: RetroArch's defaults instead
    return before


def keep_undo(want):
    """Leave the launcher what it needs to put RetroArch back by itself: each
    setting, our value, and the one before ("-" for none)."""
    before = settings_before(want)
    old = {k: v if "\t" not in v else "" for k, v in before.items()}
    text = "".join(f'{k}\t"{cfg_value(v)}"\t{old.get(k) or "-"}\n' for k, v in want.items())
    if common.read_text(UNDO) == text or not os.path.isdir(os.path.dirname(UNDO)):
        return
    with common.as_retroarch():
        with common.fresh(UNDO + ".tmp") as f:
            f.write(text)
        os.chmod(UNDO + ".tmp", 0o600)  # retroarch.cfg's passwords, so no wider
        os.replace(UNDO + ".tmp", UNDO)


def ensure_ra_settings():
    if not common.connected() or playing.retroarch_started() or os.path.exists(netplay.NET_RESTORE):
        return
    want = ra_settings_want()
    put_ra_settings(want)
    keep_undo(want)


def put_ra_settings(want):
    if not os.path.exists(common.RA_CFG):  # RetroArch writes it when it first closes
        home = os.path.dirname(common.RA_CFG)
        if not os.path.exists(os.path.join(os.path.dirname(os.path.dirname(home)), "retroarch.bin")) or not os.path.isdir(home):
            return
        if not os.path.exists(UNDO) and os.path.exists(CFG_BEFORE):
            os.remove(CFG_BEFORE)  # that was another RetroArch's
        write_ra_cfg([f'{k} = "{cfg_value(v)}"\n' for k, v in want.items()])  # it fills in the rest with its defaults
        common.log("RetroArch settings: written for its first start")
        return
    with open(common.RA_CFG) as f:
        lines = f.readlines()
    before = list(lines)
    have = {l.partition(" = ")[0]: i for i, l in enumerate(lines)}
    changed = []
    for k, v in want.items():
        line = f'{k} = "{cfg_value(v)}"\n'
        if k in have:
            if lines[have[k]] != line:
                lines[have[k]] = line
                changed.append(k)
        else:
            lines.append(line)
            changed.append(k)
    if not changed:
        return
    # The launcher put RetroArch back since (see keep_undo): that copy is out of date.
    stale = not os.path.exists(UNDO) and f'webdav_username = "{common.RELAY_USER}"\n' not in before
    if stale or not os.path.exists(CFG_BEFORE):
        common.write_private(CFG_BEFORE, "".join(before))
    if "webdav_url" in changed or "cloud_sync_driver" in changed:
        saves.forget()  # it synced with somewhere else until now
    write_ra_cfg(lines)
    common.log("RetroArch settings: set " + ", ".join(changed))


def retroarch_status():
    main = os.path.join(common.APP, "retroarch")
    if not os.path.exists(main):
        return {"installed": False, "wrapper": False, "version": None, "job": dict(RA_JOB)}
    with open(main, "rb") as f:
        elf = f.read(4) == b"\x7fELF"
    try:
        with open(os.path.join(common.APP, "appinfo.json")) as f:
            version = json.load(f).get("version")
    except (OSError, ValueError):
        version = None
    return {"installed": True, "wrapper": not elf and os.path.exists(os.path.join(common.APP, "retroarch.bin")),
            "version": version, "job": dict(RA_JOB)}


# RetroArch comes from the webosbrew repository Homebrew Channel lists by
# default; Homebrew Channel's own install method downloads, checks the hash
# and installs it, as its app store would.
RA_LATEST = "https://repo.webosbrew.org/api/apps/com.retroarch.webos/releases/latest.json"
RA_JOB = {"running": False, "status": None, "progress": None, "error": None}


def hbc_install(url, sha256, app_id, job, timeout=900):
    """Install a package through Homebrew Channel, with progress in job."""
    import subprocess
    p = subprocess.Popen(
        ["luna-send", "-i", "luna://org.webosbrew.hbchannel.service/install",
         json.dumps({"ipkUrl": url, "ipkHash": sha256, "id": app_id, "subscribe": True})],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    timer = threading.Timer(timeout, p.kill)
    timer.start()
    try:
        for line in p.stdout:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("returnValue") is False:
                raise RuntimeError(r.get("errorText") or "Homebrew Channel couldn't install it")
            if r.get("statusText"):
                job["status"] = r["statusText"].rstrip(".…")
                if job["status"] != "Downloading":
                    job["progress"] = None
            if "progress" in r:
                job["progress"] = r["progress"]
            if r.get("finished"):
                return
        raise RuntimeError("Homebrew Channel stopped answering" if timer.is_alive() else "the install took too long")
    finally:
        timer.cancel()
        if p.poll() is None:
            p.kill()


def preview_retroarch():
    """Preview: walk through the install's steps without installing anything."""
    RA_JOB.update(running=True, status="Downloading", progress=0, error=None)
    for pct in range(0, 101, 20):
        RA_JOB["progress"] = pct
        time.sleep(0.6)
    for step in ("Verifying", "Installing"):
        RA_JOB.update(status=step, progress=None)
        time.sleep(1)
    RA_JOB.update(running=False, status="Preview: nothing was installed")


def install_retroarch():
    if RA_JOB["running"]:
        return
    RA_JOB.update(running=True, status="Looking up RetroArch", progress=None, error=None)
    try:
        req = urllib.request.Request(RA_LATEST, headers={"User-Agent": common.UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            m = json.load(r).get("manifest") or {}
        sha = (m.get("ipkHash") or {}).get("sha256")
        if not m.get("ipkUrl") or not sha:
            raise RuntimeError("the webosbrew listing for RetroArch has no package")
        common.log(f"installing RetroArch {m.get('version')} through Homebrew Channel")
        hbc_install(m["ipkUrl"], sha, "com.retroarch.webos", RA_JOB)
        for _ in range(30):
            if os.path.exists(os.path.join(common.APP, "retroarch")):
                break
            time.sleep(1)
        else:
            raise RuntimeError("RetroArch didn't show up after installing")
        RA_JOB["status"] = "Installed"
        common.log("RetroArch installed")
        common.WAKE.set()  # the service loop puts the launch wrapper in place
    except Exception as e:
        RA_JOB["error"] = str(e)
        common.log(f"installing RetroArch: {e}")
    finally:
        RA_JOB["running"] = False


def app_version(app_id):
    try:
        return json.loads(common.read_text(f"/media/developer/apps/usr/palm/applications/{app_id}/appinfo.json"))["version"]
    except (ValueError, KeyError):
        return None


def cfg_read(keys):
    vals = {}
    try:
        with open(common.RA_CFG) as f:
            for line in f:
                k, _, v = line.partition(" = ")
                if k in keys:
                    vals[k] = v.strip()
    except OSError:
        pass
    return vals
