# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Saves that differ here and in RomM, where RetroArch's record of the last sync
doesn't say which is newer: both changed since, or there's no record, as after
installing Parlorcade again. RetroArch leaves both alone and only says so in its log.

RomM keeps a game's older saves. If the TV's is one of those, of the same game and
emulator, nothing is lost by taking the newest, so that happens by itself. For the others, and for save states,
of which RomM keeps only one, the app asks. The one not chosen stays on the TV,
with the saves set aside."""
import hashlib, os, re

from . import aside, common, netplay, playing, saves

# {path: {tv, romm: checksums, at: when RomM got its own}}, as of the last look
FOUND = {"files": {}, "looks": 0, "paired": None}
LATER = set()  # (pairing, question) the owner wants to decide later, until either save changes or the service restarts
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
    """RomM's list of saves or states, the older saves too."""
    try:
        code, items = common.api("GET", f"/api/{kind}", token=common.load_state().get("access_token"), timeout=timeout)
        if code != 200:
            raise RuntimeError(f"RomM answered {code}")
        return [dict(i, name=STAMP.sub("", i.get("file_name") or "")) for i in items]
    except Exception as e:  # noqa: BLE001 - then the owner is asked, without the dates
        common.log(f"saves: couldn't look up RomM's {kind}: {e}")
        return []


def cores():
    """{core file: the name its folder of saves has}."""
    try:
        return {f: n[0] for f, n in netplay.core_names().items()}
    except Exception as e:  # noqa: BLE001 - then there's more to ask
        common.log(f"saves: couldn't read the emulators' names: {e}")
        return {}


def same_emulator(folder, emulator):
    """RetroArch names the folder after the core's own name ("Beetle PCE Fast"),
    RomM mostly after its file (mednafen_pce_fast)."""
    def plain(s):
        return re.sub(r"[^a-z0-9]", "", s.lower())
    want = plain(emulator or "")
    return bool(want) and (want == plain(folder) or any(
        n == folder and plain(f.replace("_libretro.so", "")).startswith(want) for f, n in cores().items()))


def current(path, there, items):
    """RomM's entry for the save it has at this path, or None if more than one
    game could be meant: a blank save looks the same in many."""
    named = [i for i in items if i["name"] == os.path.basename(path) and i.get("content_hash") in (there, None)
             and same_emulator(os.path.dirname(path).partition("/")[2].split("/")[0], i.get("emulator"))]
    if not named or any(not i.get("content_hash") or not i.get("rom_id") for i in named) or len({i["rom_id"] for i in named}) > 1:
        return None
    return max(named, key=lambda i: i.get("updated_at") or "")


def replaced_by(now, tv, items):
    """Is the TV's an older save of the same game, by the same emulator, as `now`?"""
    return any(i.get("content_hash") == tv and i["name"] == now["name"] and i.get("rom_id") == now["rom_id"]
               and i.get("emulator") == now["emulator"] and i.get("updated_at") and i["updated_at"] < (now.get("updated_at") or "")
               for i in items)


def picture(path, here, synced, romm):
    """A state's picture that differs when there's nothing to ask about its state:
    what to put on record, so that it goes the way its state does."""
    state = path[:-len(".png")]
    sent = here.get(state) != romm.get(state) and romm.get(state) == synced.get(state)
    return romm[path] if sent else here[path]


def sort(here, synced, romm, paired, timeout=30):
    """Put an old copy on record as such, in `synced` too, so RomM's newer one
    replaces it. The rest is what the app asks about."""
    differ, files, old, pictures = differing(here, synced, romm), {}, {}, {}
    lists = {k: in_romm(k, timeout) for k in {p.split("/")[0] for p in differ}}
    for p, (tv, there) in differ.items():
        items = lists[p.split("/")[0]]
        now = current(p, there, items)
        if p.endswith(".png") and p[:-len(".png")] not in differ:
            pictures[p] = picture(p, here, synced, romm)
        elif p.startswith("saves/") and now and replaced_by(now, tv, items):
            old[p] = tv
        else:
            files[p] = {"tv": tv, "romm": there, "at": now and now.get("updated_at")}
    if old or pictures:
        saves.note({**old, **pictures}, paired)
        synced.update({**old, **pictures})
    if old:
        common.log(f"older than RomM's, which has them too: {', '.join(sorted(old))}")
    FOUND.update(files=files, paired=paired, looks=FOUND["looks"] + 1)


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


def questions(game=None, core=None):
    """What to ask: all, or for one game about to be started with this core file.
    A state's picture goes with its state."""
    paired, out = saves.pairing(), []
    folder = cores().get(core) if game is not None and FOUND["files"] else None
    for p, f in sorted(FOUND["files"].items()) if FOUND["paired"] == paired else ():
        *folders, name = p.split("/")[1:]
        emulator = folders[0] if folders else ""  # none if RetroArch is set not to sort saves into folders
        title = saves.title(name)
        if p.endswith(".png") or game is not None and (
                emulator not in (folder, "") or title != game and game not in folders[1:] or (paired, an_id(p, f)) in LATER):
            continue
        try:
            with common.as_retroarch():
                st = os.stat(os.path.join(common.RA, p))
        except OSError:
            continue
        slot = re.search(r"\.state(\d*)$", name)
        out.append({"id": an_id(p, f), "game": game or title, "emulator": emulator, "state": p.startswith("states/"),
                    "slot": slot.group(1) if slot else "", "size": st.st_size, "tv_at": playing.iso(st.st_mtime), "romm_at": f["at"]})
    return out


CHANGED = "One of these saves has changed meanwhile. Go back and try again."


def answer(ask_id, keep):
    """keep: "tv", "romm" or "later". Returns why it can't be done, or None."""
    if keep not in ("tv", "romm", "later"):
        return "Which one?"
    if playing.retroarch_started():
        return "Close RetroArch first."
    paired = look()
    path = next((p for p, f in FOUND["files"].items() if an_id(p, f) == ask_id), None)
    if not path:
        return CHANGED
    if keep == "later":
        LATER.add((paired, ask_id))
        return None
    # A state's picture goes with it. Nothing changes before both are here in full.
    both = {p: FOUND["files"][p] for p in (path, path + ".png") if p in FOUND["files"]}
    theirs = {p: saves.ask_relay("GET", p, paired) for p in both}
    ours = {}
    for p, f in both.items():
        with common.as_retroarch(), open(os.path.join(common.RA, p), "rb") as o:
            ours[p] = o.read()
        if (hashlib.md5(ours[p]).hexdigest(), hashlib.md5(theirs[p]).hexdigest()) != (f["tv"], f["romm"]):
            return CHANGED
    aside.add_replaced(theirs if keep == "tv" else ours)
    # On record first, and at once: if it's cut off here, the usual rules finish it.
    saves.note({p: f["romm" if keep == "tv" else "tv"] for p, f in both.items()}, paired)
    for p, f in both.items():
        if keep == "tv":
            saves.ask_relay("PUT", p, paired, ours[p])
        elif not saves.place(p, theirs[p], f["tv"], paired):
            return CHANGED
        saves.note({p: f[keep]}, paired)
        FOUND["files"].pop(p, None)
        common.log(f"saves: kept {'this TV' if keep == 'tv' else 'RomM'}'s {p}")
    return None


def use_again(set_id):
    """Swap a replaced save with the one in use now, here and in RomM. Returns
    why it can't be done, or None."""
    refused = "Close RetroArch first." if playing.retroarch_started() else aside.held()
    if refused:
        return refused
    if not any(s["id"] == set_id and s["usable"] for s in aside.sets()):
        return "That save isn't there any more."
    if not saves.wanted(saves.settings()):
        return "RetroArch doesn't sync its saves with RomM through Parlorcade."
    again, paired = aside.contents(set_id), saves.pairing()
    here, synced = saves.here_and_synced()
    romm = saves.romms(paired)
    sort(here, synced, romm, paired)
    if any(p in FOUND["files"] for p in again):
        return "The save in use now differs from RomM's. Choose which one to keep under Saves that differ first."
    # The one in use is RomM's if that's newer: the TV would get it before the next game.
    newer, now = saves.to_fetch(here, synced, romm, ""), {}
    for p in again:
        if p in newer:
            now[p] = saves.ask_relay("GET", p, paired)
        elif p in here:
            with common.as_retroarch(), open(os.path.join(common.RA, p), "rb") as f:
                now[p] = f.read()
        if p in now and hashlib.md5(now[p]).hexdigest() != (romm if p in newer else here)[p]:
            return CHANGED
    if any(again[p] != body for p, body in now.items()):
        aside.add_replaced(now)
    # RomM first: if it's cut off after that, the TV fetches it like any newer save.
    # A state goes last, so its picture is there already.
    sums = {p: hashlib.md5(body).hexdigest() for p, body in again.items()}
    for p in sorted(again, reverse=True):
        if romm.get(p) != sums[p]:
            saves.ask_relay("PUT", p, paired, again[p])
    if playing.retroarch_started():
        return "RetroArch was opened meanwhile. Close it and try again."
    saves.note({p: here[p] for p in again if p in here}, paired)
    for p, body in again.items():
        if not saves.place(p, body, here.get(p), paired):
            return CHANGED
    saves.note(sums, paired)
    refused = aside.delete([set_id])  # it's in use, here and in RomM
    common.log(f"saves: using a replaced one again: {', '.join(sorted(again))}")
    return refused
