# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Save states, and which set of emulators made them: standard or nightly.

A state is a copy of the emulator's memory, so another build may not load it,
and nothing in the file says which build it was. So the ones that are here are
noted just before their emulator is replaced by one from the other set, and the
app asks when a game with such a state in any slot is started, once for each
state. Builds within a set aren't told apart. A state from another device is
taken for one of the set in use."""
import json, os, re

from . import common, emulators, playing, saves

NOTES = os.path.join(common.BASE, "state-builds.json")  # {path: [checksum, set, core file]}, and True at the end once the owner has answered


class OtherBuild(Exception):
    """A game can't start before the owner has chosen a build of its emulator."""
    def __init__(self, question):
        super().__init__("This game's save state was made with another build of its emulator.")
        self.question = question


def load():
    return common.load_notes(NOTES, lambda d: all(isinstance(v, list) and len(v) in (3, 4) for v in d.values()), keep=False)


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


def slots(game, core, notes):
    """{path: (slot, when)} of the game's states, where this core's noted ones are."""
    out = {}
    with common.as_retroarch():
        for d in {os.path.dirname(p) for p, v in notes.items() if v[2] == core}:
            top = os.path.join(common.RA, d)
            for n in os.listdir(top) if os.path.isdir(top) else ():
                slot = re.search(r"\.state(\d*|\.auto)$", n)
                if slot and saves.title(n) == game:
                    out[f"{d}/{n}"] = (slot.group(1).strip(".") or "0", os.stat(os.path.join(top, n)).st_mtime)
    return out


def others(game, core, notes):
    """The game's states that are from the set that's not in use, and all of them."""
    now, here = emulators.set_of(core), slots(game, core, notes)
    return [p for p in here if p in notes and notes[p][1] != now and checksum(p) == notes[p][0]], here


def question(game, core):
    """What to ask before this game starts in this core file, or None."""
    notes = load()
    other, here = others(game, core, notes)
    if all(len(notes[p]) > 3 for p in other):
        return None
    shown = lambda paths: [{"slot": here[p][0], "at": playing.iso(here[p][1])} for p in sorted(paths, key=lambda p: -here[p][1])]
    return {"game": game, "core": core, "made": notes[other[0]][1], "now": emulators.set_of(core),
            "states": shown(other), "rest": shown(set(here) - set(other))}


def answered(game, core):
    """Don't ask about these states again."""
    notes = load()
    for p in others(game, core, notes)[0]:
        notes[p] = notes[p][:3] + [True]
    common.write_private(NOTES, json.dumps(notes, indent=1))
