# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Saves that differ here and in RomM, where RetroArch's record of the last sync
doesn't say which is newer: both changed since, or there's no record, as after
installing Parlorcade again. RetroArch leaves both alone and only says so in its log.

RomM keeps a game's older saves. If the TV's is one of those, nothing is lost by
taking the newest, so that happens by itself. For the others, and for save states,
of which RomM keeps only one, the app asks. The one not chosen stays on the TV,
with the saves set aside."""
import hashlib, os, re, time

from . import aside, common, playing, saves

# {path: {tv, romm: checksums, at: when RomM got its own}}, as of the last look
FOUND = {"files": {}, "looks": 0}
LATER = set()  # (path, RomM's checksum) the owner wants to decide later; until the service restarts
STAMP = re.compile(r" \[\d{4}-\d\d-\d\d_[\d-]+\](?=\.[^.]*$)")  # RomM adds the time to a save's name


class Undecided(Exception):
    """A game can't start before the owner has chosen a save."""
    def __init__(self, question):
        super().__init__("This game's save differs from the one in RomM. Choose which to keep.")
        self.question = question


def differing(here, synced, romm):
    """{path: (checksum here, checksum in RomM)} of what neither side can just replace."""
    return {p: (h, romm[p]) for p, h in here.items()
            if romm.get(p) and h != romm[p] and synced.get(p) not in (h, romm[p])}


def in_romm(kind, timeout):
    """RomM's saves or states as {(file name, checksum): when it got it}, the older saves too."""
    try:
        code, items = common.api("GET", f"/api/{kind}", token=common.load_state().get("access_token"), timeout=timeout)
        if code != 200:
            raise RuntimeError(f"RomM answered {code}")
        return {(STAMP.sub("", i["file_name"]), i["content_hash"]): i.get("updated_at")
                for i in items if i.get("content_hash") and i.get("file_name")}
    except Exception as e:  # noqa: BLE001 - then the owner is asked, without the dates
        common.log(f"saves: couldn't look up RomM's {kind}: {e}")
        return {}


def sort(here, synced, romm, paired, timeout=30):
    """Put an old copy on record as such, in `synced` too, so RomM's newer one
    replaces it. The rest is what the app asks about."""
    differ, files, old = differing(here, synced, romm), {}, {}
    kept = {k: in_romm(k, timeout) for k in {p.split("/")[0] for p in differ}}
    for p, (tv, there) in differ.items():
        kind, name = p.split("/")[0], os.path.basename(p)
        if kind == "saves" and (name, tv) in kept[kind]:
            old[p] = tv
        else:
            files[p] = {"tv": tv, "romm": there, "at": kept[kind].get((name, there))}
    if old:
        saves.note(old, paired)
        synced.update(old)
        common.log(f"older than RomM's, which has them too: {', '.join(sorted(old))}")
    FOUND.update(files=files, looks=FOUND["looks"] + 1)


def look():
    """Compare now. Only what RetroArch syncs through us is ours to judge."""
    paired = saves.pairing()
    if not saves.wanted(saves.settings()):
        FOUND["files"] = {}
        return paired
    here, synced = saves.here_and_synced()
    sort(here, synced, saves.romms(paired), paired)
    return paired


def an_id(path, f):
    return hashlib.sha256("\n".join((path, f["tv"], f["romm"])).encode()).hexdigest()[:16]


def questions(game=None):
    """What to ask, for one game or all. A state's picture goes with its state."""
    out = []
    for p, f in sorted(FOUND["files"].items()):
        if p.endswith(".png") or game is not None and (not saves.belongs(p, game) or (p, f["romm"]) in LATER):
            continue
        try:
            with common.as_retroarch():
                st = os.stat(os.path.join(common.RA, p))
        except OSError:
            continue
        name = os.path.basename(p)
        slot = re.search(r"\.state(\d*)$", name)
        out.append({"id": an_id(p, f), "game": re.sub(r"\.(state.*|[^.]*)$", "", name), "state": p.startswith("states/"),
                    "slot": slot.group(1) if slot else "", "size": st.st_size, "tv_at": playing.iso(st.st_mtime), "romm_at": f["at"]})
    return out


def answer(ask_id, keep):
    """keep: "tv", "romm" or "later". Returns why it can't be done, or None."""
    if keep not in ("tv", "romm", "later"):
        return "Which one?"
    if playing.retroarch_started():
        return "Close RetroArch first."
    paired = look()
    path = next((p for p, f in FOUND["files"].items() if an_id(p, f) == ask_id), None)
    if not path:
        return "One of these saves has changed meanwhile. Go back and try again."
    if keep == "later":
        LATER.add((path, FOUND["files"][path]["romm"]))
        return None
    for p in (path, path + ".png"):
        f = FOUND["files"].get(p)
        if not f:
            continue
        theirs = saves.ask_relay("GET", p, paired)
        with common.as_retroarch(), open(os.path.join(common.RA, p), "rb") as o:
            ours = o.read()
        if (hashlib.md5(ours).hexdigest(), hashlib.md5(theirs).hexdigest()) != (f["tv"], f["romm"]):
            return "One of these saves has changed meanwhile. Go back and try again."
        put_aside(p, theirs if keep == "tv" else ours)
        # On record first, so it's finished by the usual rules if it's cut off here.
        if keep == "tv":
            saves.note({p: f["romm"]}, paired)
            saves.ask_relay("PUT", p, paired, ours)
            saves.note({p: f["tv"]}, paired)
        else:
            saves.note({p: f["tv"]}, paired)
            if not saves.place(p, theirs, f["tv"], paired):
                return "One of these saves has changed meanwhile. Go back and try again."
            saves.note({p: f["romm"]}, paired)
        del FOUND["files"][p]
        common.log(f"saves: kept {'this TV' if keep == 'tv' else 'RomM'}'s {p}")
    return None


def put_aside(path, body):
    """Keep the one that wasn't chosen, in one set a day."""
    with common.LOCK:
        notes = aside.load()
        if notes["unread"] or notes["move"]:
            raise RuntimeError(notes["unread"] or "Saves are being moved. Try again in a moment.")
        name = "replaced" + time.strftime("-%Y%m%d")
        while os.path.lexists(aside.folder(name, path)):
            name += "x"
        with common.as_retroarch():
            os.makedirs(os.path.dirname(aside.folder(name, path)), exist_ok=True)
            with common.fresh(aside.folder(name, path), "wb") as f:
                f.write(body)
        notes["sets"][name] = {"server": None, "account": None, "name": None, "at": playing.iso(time.time()), "replaced": True}
        aside.store(notes)
