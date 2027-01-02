# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Save states, and which set of emulators made them: standard or nightly.

A state is a copy of the emulator's memory, so another build may not load it,
and nothing in the file says which build it was. So the ones that are here are
noted just before their emulator is replaced by one from the other set, and the
app asks when a game with such a state is started. Builds within a set aren't
told apart. A state from another device is taken for one of the set in use."""
import json, os

from . import common, emulators, saves

NOTES = os.path.join(common.BASE, "state-builds.json")  # {path: [checksum, set, core file]}
ANYWAY = set()  # (path, checksum, set in use) the owner plays with all the same, until the service restarts


class OtherBuild(Exception):
    """A game can't start before the owner has chosen a build of its emulator."""
    def __init__(self, question):
        super().__init__("This game's save state was made with another build of its emulator.")
        self.question = question


def load():
    return common.load_notes(NOTES, lambda d: all(isinstance(v, list) and len(v) == 3 for v in d.values()), keep=False)


def checksum(path):
    try:
        with common.as_retroarch():
            return common.md5(os.path.join(common.RA, path))
    except OSError:
        return None


def note(core, folder, which):
    """The states in the emulator's folder are from this set, unless they're
    still the ones that were noted as another's."""
    notes, top = load(), os.path.join(common.RA, "states", folder)
    with common.as_retroarch():
        here = [os.path.relpath(os.path.join(d, n), common.RA) for d, _, names in os.walk(top)
                for n in names if ".state" in n and not n.endswith(".png")]
    for p in here:
        now = checksum(p)
        if now and notes.get(p, [None])[0] != now:
            notes[p] = [now, which, core]
    notes = {p: v for p, v in notes.items() if v[2] != core or p in here}
    common.write_private(NOTES, json.dumps(notes, indent=1))


def question(game, core):
    """What to ask before this game starts in this core file, or None. Its
    newest state decides: older ones may be from before the last switch."""
    notes = {p: v for p, v in load().items() if v[2] == core and saves.title(os.path.basename(p)) == game}
    if not notes:
        return None
    newest, when = None, 0
    folders = {os.path.dirname(p) for p in notes}
    with common.as_retroarch():
        for d in folders:
            top = os.path.join(common.RA, d)
            for n in os.listdir(top) if os.path.isdir(top) else ():
                p = os.path.join(d, n)
                if ".state" in n and not n.endswith(".png") and saves.title(n) == game:
                    at = os.stat(os.path.join(common.RA, p)).st_mtime
                    if at >= when:
                        newest, when = p, at
    if newest not in notes:
        return None
    (was, made, _), now = notes[newest], emulators.set_of(core)
    if made == now or (newest, was, now) in ANYWAY or checksum(newest) != was:
        return None
    return {"game": game, "core": core, "made": made, "now": now, "state": newest}


def play_anyway(q):
    """Don't ask about this state again for now."""
    path, now = str(q.get("state")), emulators.set_of(str(q.get("core")))
    if path in (notes := load()):
        ANYWAY.add((path, notes[path][0], now))
