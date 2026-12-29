# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Saves to and from RomM around a game: newer ones first, changed ones after.

RetroArch syncs when it starts, and when it returns to its own menu after a
game. It doesn't when it quits, however it's closed, so a save would reach RomM
only with the next game on this TV. This does the plain part of what it would
have done, by the same rules (tasks/task_cloudsync.c): send files that changed
here since the last sync and didn't change in RomM, or that are new. A change
on both sides is left alone, for conflicts.py to settle.

And it loads a game's save before its sync has brought the newer one, as we
start it with the game. It would then write the old one back when it closes, and
that would be sent. So the newer ones are fetched before it starts."""
import base64, hashlib, json, os, re, time
import urllib.error, urllib.parse, urllib.request

from . import aside, common, conflicts, playing, relay

MANIFEST = os.path.join(common.RA, "downloads", "manifest.local")  # RetroArch's record of the last sync
KINDS = {"saves": "savefile_directory", "states": "savestate_directory"}
RETRY = 60
FETCH_MAX = 10  # seconds a game's start may wait for newer saves
EXTENSION = re.compile(r"\.(state\d*(\.auto)?|[^.]*)$")


def title(name):
    """A save's file name without its extension: mostly the game's."""
    return EXTENSION.sub("", name)


def settings():
    """retroarch.cfg as {key: value}."""
    return {k: v.strip().strip('"') for k, _, v in
            (l.partition(" = ") for l in common.read_text(common.RA_CFG).splitlines())}


def wanted(cfg):
    """Does RetroArch sync saves by itself, through our relay, from its own folders?"""
    return (cfg.get("cloud_sync_enable") == "true" and cfg.get("cloud_sync_driver") == "webdav"
            and cfg.get("webdav_url", "").rstrip("/") == common.RELAY_URL.rstrip("/")
            and cfg.get("webdav_username") == common.RELAY_USER
            and cfg.get("cloud_sync_sync_mode", "0") == "0" and cfg.get("cloud_sync_sync_saves", "true") == "true"
            and all(cfg.get(k, "default") in ("default", f":/.config/retroarch/{d}") for d, k in KINDS.items())
            and cfg.get("core_assets_directory", "default") in ("default", ":/.config/retroarch/downloads"))


def by_path(entries):
    """A manifest as {path: checksum}; a deleted file's is empty."""
    return {e["path"]: e.get("hash") or "" for e in entries}


def on_tv():
    """{"saves/Snes9x/Game.srm": its contents' checksum}, for every save and state."""
    out = {}
    for kind in KINDS:
        for d, _, names in os.walk(os.path.join(common.RA, kind)):
            for n in names:
                p = os.path.join(d, n)
                if n != ".DS_Store" and os.path.isfile(p) and not os.path.islink(p):
                    out[os.path.relpath(p, common.RA)] = common.md5(p)
    return out


def here_and_synced():
    """{path: checksum} of what's on the TV, and of RetroArch's record of the last sync."""
    with common.as_retroarch():
        try:
            with open(MANIFEST) as f:
                return on_tv(), by_path(json.load(f))
        except FileNotFoundError:
            return on_tv(), {}


def romms(paired, timeout=90):
    """{path: checksum} of what RomM has."""
    return by_path(json.loads(ask_relay("GET", relay.MANIFEST, paired, timeout=timeout)))


def to_send(here, synced, romm):
    """The files that only changed here, from {path: checksum} of each side: RomM
    still has what was last synced, or neither knows the file. Not one that was
    deleted in RomM."""
    return sorted(p for p, h in here.items() if h != romm.get(p) and romm.get(p) == synced.get(p) and romm.get(p) != "")


class Switched(Exception):
    pass


def pairing():
    return relay.pairing(common.load_state().get("access_token"))


def ask_relay(method, rel, paired, body=None, timeout=90):
    """The same request RetroArch would make, so it's handled the same. The
    relay refuses it if the TV has another pairing by now than `paired`."""
    key = base64.b64encode(f"{common.RELAY_USER}:{common.secret('relay.key')}".encode()).decode()
    req = urllib.request.Request(f"http://127.0.0.1:{common.RELAY_PORT}{relay.RELAY_PREFIX}/{urllib.parse.quote(rel)}",
                                 data=body, method=method,
                                 headers={"Authorization": "Basic " + key, relay.PAIRING_HEADER: paired})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        e.close()  # only its code is used
        if e.code == 421:
            raise Switched("the RomM server was changed") from e
        raise


def belongs(path, game):
    return f"/{game}." in path or f"/{game}/" in path


def to_fetch(here, synced, romm, game):
    """The files that only changed in RomM, or are new there. `game`'s first: the
    others matter too, as some emulators name saves after something else."""
    return sorted((p for p, h in romm.items() if h and h != here.get(p) and here.get(p) == synced.get(p)
                   and p.split("/")[0] in KINDS and os.path.normpath(p) == p), key=lambda p: (not belongs(p, game), p))


def fetch_saves(game):
    """Bring saves that are newer in RomM, before `game` is started. If RomM
    can't be reached or is slow, the game starts with what's here. True if they
    were at least compared, and so conflicts.FOUND is up to date."""
    looks = conflicts.FOUND["looks"]
    try:
        _fetch_saves(game, time.monotonic() + FETCH_MAX)
    except Exception as e:  # noqa: BLE001 - never in the way of playing
        common.log(f"saves: couldn't look for newer ones before the game: {e}")
    return conflicts.FOUND["looks"] != looks


def _fetch_saves(game, until):
    paired = pairing()
    if not common.connected() or not paired or playing.retroarch_started() or not wanted(settings()):
        return

    def left():
        if time.monotonic() >= until:
            raise TimeoutError("RomM took too long")
        return max(until - time.monotonic(), 1)
    romm = romms(paired, left())
    here, synced = here_and_synced()
    conflicts.sort(here, synced, romm, paired, left())
    got = []
    try:
        for rel in to_fetch(here, synced, romm, game):
            body = ask_relay("GET", rel, paired, timeout=left())
            if hashlib.md5(body).hexdigest() != romm[rel]:
                continue  # changed again meanwhile, or cut short
            if not place(rel, body, here.get(rel), paired):
                continue
            got.append(rel)
            note({rel: romm[rel]}, paired)
    finally:
        if got:
            common.log(f"newer in RomM, fetched before the game: {', '.join(got)}")


def place(rel, body, was, paired):
    """Write a save from RomM over the one here, if that's still `was`."""
    p = os.path.join(common.RA, rel)
    with common.LOCK:
        if pairing() != paired:
            raise Switched("the RomM server was changed")
        with common.as_retroarch():
            if (common.md5(p) if os.path.lexists(p) else None) != was:
                return False
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with common.fresh(p + ".parlorcade-tmp", "wb") as f:
                f.write(body)
            os.replace(p + ".parlorcade-tmp", p)
    return True


def note(same, paired):
    """Add files that are now the same here and in RomM to RetroArch's record.
    Without this, the next change to one would look like a change on both sides.
    Not while RetroArch is open, which writes the record itself."""
    if not same or playing.retroarch_started():
        return
    with common.LOCK:  # the server can't be switched meanwhile
        if pairing() != paired:
            raise Switched("the RomM server was changed")
        add_to_record(same)


def add_to_record(same):
    with common.as_retroarch():
        try:
            with open(MANIFEST) as f:
                record = by_path(json.load(f))
        except FileNotFoundError:
            record = {}
        record.update(same)
        os.makedirs(os.path.dirname(MANIFEST), exist_ok=True)  # not there before RetroArch's first start
        with common.fresh(MANIFEST + ".tmp") as f:
            json.dump([{"path": p, "hash": h} for p, h in sorted(record.items())], f, indent=2)
        os.replace(MANIFEST + ".tmp", MANIFEST)


def forget():
    """Drop RetroArch's record of the last sync, which was with another server or
    account. By that record, a different save there would be a newer one and
    replace the TV's. Without it, RetroArch sends what isn't there yet, and
    leaves both alone where they differ, and the app asks (conflicts.py)."""
    conflicts.FOUND["files"] = {}
    if not os.path.lexists(MANIFEST):  # never synced, or RetroArch isn't installed
        return
    with common.as_retroarch():
        try:
            os.remove(MANIFEST)
        except FileNotFoundError:
            pass


def send_saves():
    """Send what changed here. Returns the paths sent; stops if RetroArch is
    opened, or if the TV is moved to another RomM server."""
    paired = pairing()
    if not common.connected() or not paired or not wanted(settings()):
        return []
    if not aside.ready():
        raise Switched("these are another account's, and wait for an answer in the app")
    here, synced = here_and_synced()
    if all(synced.get(p) == h for p, h in here.items()):
        return []
    romm = romms(paired)
    conflicts.sort(here, synced, romm, paired)
    # The same on both sides, but not in the record: a save was sent, and then
    # the record couldn't be written, or RetroArch was opened.
    note({p: h for p, h in here.items() if romm.get(p) == h != synced.get(p)}, paired)
    sent = []
    for rel in to_send(here, synced, romm):
        if playing.retroarch_started():
            break  # it syncs as it starts
        with common.as_retroarch(), open(os.path.join(common.RA, rel), "rb") as f:
            body = f.read()
        try:
            ask_relay("PUT", rel, paired, body)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403) or e.code >= 500:
                raise
            common.log(f"saves: RomM didn't take {rel} ({e.code})")  # the others can still go
            continue
        sent.append(rel)
        note({rel: hashlib.md5(body).hexdigest()}, paired)
    if sent:
        common.log(f"sent to RomM after the game: {', '.join(sent)}")
    return sent


def saves_loop():
    """After RetroArch closes, and once when the service starts, as the TV may
    have been switched off during a game. Tried again until it works."""
    due, after, last = True, 0, None
    while True:
        try:
            if playing.retroarch_started():
                due, after = True, 0
            elif due and time.monotonic() >= after:
                send_saves()
                due, last = False, None
        except Exception as e:  # no network yet, RomM away, ...
            after = time.monotonic() + RETRY
            if str(e) != last:
                common.log(f"saves: {e}; trying again")
            last = str(e)
        time.sleep(2)
