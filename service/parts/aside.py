# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Whose saves are on the TV, and the ones set aside for other accounts.

RetroArch has one set of saves. While it belongs to another account than the
one this TV is paired with, nothing syncs, and the app asks what to do: set it
aside and start fresh, or keep it, and so send it to the new account. A set
that was put aside comes back when its account is paired again, with
RetroArch's record of the last sync: by it, a save that has changed only in
RomM since is a newer one, and not a conflict. The RetroAchievements sign-in
is put aside and comes back too, or one person would earn for another.

Setting aside is a move within RetroArch's folder, so it takes no room and
can't run out of it. What is about to move is written down first (`move`), and
finished the next time if the TV goes off halfway.

The save that wasn't chosen where two differed is a set too (conflicts.py),
marked `replaced`. It doesn't come back with an account; `of` says whose it is."""
import json, os, re, shutil, time

from . import achievements, common, playing, relay, saves

NOTES = os.path.join(common.BASE, "saves.json")
RECORD = "manifest.local"  # in a set: saves.MANIFEST as it was


def folder(*names):
    return os.path.join(common.RA, "parlorcade-saves", *names)


def an_owner(o):
    return isinstance(o, dict) and all(isinstance(o.get(k, 0), (str, type(None))) for k in ("server", "account", "name"))


def a_move(m):
    return (isinstance(m, dict) and {"to", "back", "record", "owner", "signin"} <= set(m) and an_owner(m["owner"])
            and all(isinstance(m[k], (str, type(None))) for k in ("to", "back"))
            and (m["signin"] is None or isinstance(m["signin"], list) and len(m["signin"]) == 3))


def load():
    """owner: whose saves RetroArch has, or None if nobody was paired yet. sets:
    {folder name: its owner, and when it was set aside}. move: one that has
    begun. An owner is {server, account, name}; if the notes are damaged, one
    without any of them, who is never the paired account. unread: why they
    can't be read at all."""
    unknown = {"owner": {"server": None, "account": None, "name": None}, "sets": {}, "move": None, "unread": None}
    try:
        n = common.load_notes(NOTES, lambda n: (n["owner"] is None or an_owner(n["owner"])) and (n["move"] is None or a_move(n["move"]))
                              and all(an_owner(s) and isinstance(s.get("at", ""), str) for s in n["sets"].values()), damaged=unknown)
    except OSError as e:
        return dict(unknown, unread=f"can't read {NOTES}: {e.strerror}")
    return dict(n, unread=None) if n else dict(unknown, owner=None)


def store(notes):
    common.write_private(NOTES, json.dumps({k: notes[k] for k in ("owner", "sets", "move")}, indent=1))


def paired_as():
    """The account this TV is paired with, or None. Also None while the saves
    are still under its old name (server.finish_learning)."""
    st = common.load_state()
    if not st.get("access_token") or st.get("was") and (load()["owner"] or {}).get("account") == st["was"]:
        return None
    return {"server": st.get("server"), "account": common.owner(st), "name": st.get("account_name")}


def same(a, b):
    return bool(a and b) and (a["server"], a["account"]) == (b["server"], b["account"])


def key(who):
    return f"{who['server']} {who['account']}"


def settled():
    """Are RetroArch's saves the paired account's? Until then, none may sync."""
    if common.PREVIEW:
        return True
    notes = load()
    return not notes["move"] and not notes["unread"] and same(notes["owner"], paired_as())


def tally(base):
    """How many saves and save states are in base/saves and base/states, and their size."""
    out = {"saves": 0, "states": 0, "size": 0}
    for kind in saves.KINDS:
        for d, _, names in os.walk(os.path.join(base, kind)):
            for n in names:
                p = os.path.join(d, n)
                if n == ".DS_Store" or os.path.islink(p):
                    continue
                try:
                    out["size"] += os.path.getsize(p)
                except OSError:
                    continue
                out[kind] += not n.endswith(".png")  # a state's picture isn't one more
    return out


def any_saves():
    t = tally(common.RA)
    return bool(t["saves"] or t["states"])


def sets(notes=None):
    """The sets put aside, newest first. usable: a replaced save of the paired account's."""
    notes, me = notes or load(), paired_as()
    try:
        names = [n for n in os.listdir(folder()) if os.path.isdir(folder(n)) and not os.path.islink(folder(n))]
    except OSError:
        return []
    out = []
    for n in names:
        of = notes["sets"].get(n) or {}
        out.append(dict(tally(folder(n)), id=n, name=of.get("name"), server=of.get("server"),
                        account=of.get("account"), at=of.get("at") or "", replaced=of.get("replaced") is True,
                        usable=of.get("replaced") is True and bool(me) and of.get("of") == [me["server"], me["account"]]))
    return sorted(out, key=lambda s: (s["at"], s["id"]), reverse=True)


def set_of(who, notes):
    """The set to give back to this account: the last one put aside for it."""
    return next((s for s in sets(notes) if s["account"] and same(s, who)), None)


def contents(n):
    """{path: contents} of a set."""
    out = {}
    with common.as_retroarch():
        for kind in saves.KINDS:
            for d, _, names in os.walk(folder(n, kind)):
                for p in (os.path.join(d, x) for x in names):
                    if os.path.isfile(p) and not os.path.islink(p):
                        with open(p, "rb") as f:
                            out[os.path.relpath(p, folder(n))] = f.read()
    return out


def add_replaced(files):
    """Keep a save that something else takes the place of, {path: contents}, as
    a set of its own. Not twice, if it was cut off and is tried again: by then
    a state may have the other one's picture."""
    def bare(c):
        return {p: body for p, body in c.items() if not p.endswith(".png")}
    title = saves.title(os.path.basename(min(files)))
    with common.LOCK:
        notes, me = load(), paired_as()
        if notes["unread"] or notes["move"]:
            raise RuntimeError(notes["unread"] or "Saves are being moved. Try again in a moment.")
        if any(s["usable"] and bare(contents(s["id"])) == bare(files) for s in sets(notes)):
            return
        name = "replaced" + time.strftime("-%Y%m%d-%H%M%S")
        while os.path.lexists(folder(name)):
            name += "x"
        for p, body in files.items():
            with common.as_retroarch():
                os.makedirs(os.path.dirname(folder(name, p)), exist_ok=True)
                with common.fresh(folder(name, p), "wb") as f:
                    f.write(body)
        notes["sets"][name] = {"server": None, "account": None, "name": title, "at": playing.iso(time.time()), "replaced": True,
                               "of": me and [me["server"], me["account"]]}
        store(notes)


def question():
    """What the app has to ask before anything syncs, or None."""
    me = paired_as()
    if not me or not common.took_over() or settled():
        return None
    notes = load()
    if notes["move"] or notes["unread"] or not notes["owner"] or not any_saves():
        return None  # settle() sees to these by itself
    back = set_of(me, notes)
    return dict(tally(common.RA), id=relay.pairing(common.load_state()["access_token"]),
                unknown=not notes["owner"]["account"], owner=notes["owner"]["name"], owner_server=notes["owner"]["server"], server=me["server"], name=me["name"],
                achievements=achievements.signin_now().get("username"),
                back=back and {k: back[k] for k in ("saves", "states", "size")})


def held():
    """Why the app may not start a game now, or None: RetroArch's folders could
    be half one account's saves, or none of the paired one's."""
    if common.PREVIEW or not common.took_over() or ready():
        return None
    notes = load()
    if notes["unread"]:
        return f"Parlorcade {notes['unread']}. That file says whose saves are on this TV. Restart the TV and try again."
    if notes["move"]:
        return ("Close RetroArch first: saves are still being moved." if playing.retroarch_started() else
                "Saves are still being moved, and it doesn't finish" + (f" ({_said['error']})" if _said["error"] else "")
                + ". Restart the TV. If it stays like this, look under Saves in the troubleshooting guide.")
    if question():
        return "Whose saves are on this TV? Close Parlorcade and open it again to answer that first."
    return None


def answer(ask_id, keep):
    """The app's answer. Returns why it can't be done now, or None."""
    with common.LOCK:
        q = question()
        if not q:
            return None  # answered already
        if q["id"] != ask_id:
            return "The TV was paired with another account meanwhile. Try again."
        if playing.retroarch_started():
            return "Close RetroArch first."
        if not keep and any(os.path.islink(os.path.join(common.RA, k)) for k in saves.KINDS):
            return ("RetroArch's saves folder is a link to somewhere else, so Parlorcade can't set it aside. "
                    "Move the saves yourself, or keep them here.")
        begin(load(), paired_as(), away=not keep)
    return None


def begin(notes, me, away):
    """Make the TV's saves `me`'s. away: put what's there aside, and bring back what was put aside for them."""
    to = back = None
    if away:
        old = notes["owner"]
        if any_saves():
            to = re.sub(r"[^A-Za-z0-9-]+", "_", old["name"] or "unknown")[:30] + time.strftime("-%Y%m%d-%H%M%S")
            while os.path.lexists(folder(to)):
                to += "x"
            notes["sets"][to] = dict(old, at=playing.iso(time.time()))
        back = (set_of(me, notes) or {}).get("id")
    record = bool(back) and os.path.exists(folder(back, RECORD))
    notes["move"] = {"to": to, "back": back, "record": record, "owner": me,
                     "signin": [str(time.time_ns()), key(notes["owner"]), key(me)] if away else None}
    store(notes)
    finish(notes)


def finish(notes):
    """Do what notes["move"] says, or the rest of it. First everything goes
    away, then the other set comes back: a folder that's already in `to` was moved before."""
    m = notes["move"]
    if not (m["record"] and not os.path.exists(folder(m["back"], RECORD))):  # else the one there is back already
        if m["to"]:
            put_record_aside(m["to"])
        saves.forget()
    if m["to"] or m["back"]:
        with common.as_retroarch():
            for kind in saves.KINDS if m["to"] else ():
                here, there = os.path.join(common.RA, kind), folder(m["to"], kind)
                if os.path.lexists(there):
                    continue
                os.makedirs(os.path.dirname(there), exist_ok=True)
                if os.path.isdir(here):
                    os.rename(here, there)
                else:
                    os.mkdir(there)
            for kind in saves.KINDS:
                here, there = os.path.join(common.RA, kind), folder(m["back"] or "", kind)
                if m["back"] and os.path.isdir(there):
                    if os.path.isdir(here):
                        clear_empty(here)
                    if not os.path.lexists(here):  # else something was saved meanwhile: both stay
                        os.rename(there, here)
                os.makedirs(here, exist_ok=True)
            if m["back"]:
                if os.path.exists(folder(m["back"], RECORD)) and not any(os.path.isdir(folder(m["back"], k)) for k in saves.KINDS):
                    os.makedirs(os.path.dirname(saves.MANIFEST), exist_ok=True)
                    os.replace(folder(m["back"], RECORD), saves.MANIFEST)  # last: it's only true with all of them back
                clear_empty(folder(m["back"]))
        if m["back"] and not os.path.lexists(folder(m["back"])):
            notes["sets"].pop(m["back"], None)
    if m["signin"]:
        achievements.switch_signin(*m["signin"])
    notes.update(owner=m["owner"], move=None)
    store(notes)
    if m["signin"]:
        achievements.drop_signin(m["signin"][2])  # it's in use now
    common.log("saves: " + ("the ones on the TV were set aside" if m["to"] else "there were none on the TV" if m["signin"] else "the ones on the TV stay")
               + (", and this account's are back" if m["back"] else ""))


def put_record_aside(to):
    with common.as_retroarch():
        os.makedirs(folder(to), exist_ok=True)
        if os.path.isfile(saves.MANIFEST) and not os.path.lexists(folder(to, RECORD)):
            os.rename(saves.MANIFEST, folder(to, RECORD))


def forget_unowned():
    """Another account or server is coming. If it's not known whose saves these
    are, drop the record of the last sync now; else it goes where they go."""
    if not load()["owner"]:
        saves.forget()


def clear_empty(top):
    """Take away folders without a file in them, top included."""
    for d, _, _ in os.walk(top, topdown=False):
        try:
            os.rmdir(d)
        except OSError:
            pass


def delete(ids):
    """Delete these sets for good. Returns why not, or None."""
    with common.LOCK:
        notes = load()
        if notes["unread"]:
            return notes["unread"]
        if notes["move"]:
            return "Saves are being moved. Try again in a moment."
        have = {s["id"] for s in sets(notes)}
        for n in ids:
            if n in have:  # and so a name in our folder, not a path
                with common.as_retroarch():
                    shutil.rmtree(folder(n))
                was = notes["sets"].pop(n, None)
                store(notes)
                if was and not any(same(was, s) for s in notes["sets"].values()):
                    achievements.drop_signin(key(was))
                common.log(f"saves: deleted the set {n}")
        with common.as_retroarch():
            try:
                os.rmdir(folder())
            except OSError:
                pass
    return None


def settle():
    """What needs no answer, every few seconds: finish a move, note whose saves
    these are the first time, and take over a TV without any."""
    if common.PREVIEW or settled() or not common.took_over():
        return
    with common.LOCK:
        notes, me = load(), paired_as()
        if notes["unread"]:
            raise RuntimeError(notes["unread"])  # it may be readable the next time
        if notes["move"]:
            if not playing.retroarch_started():
                finish(notes)
        elif me and not notes["owner"]:
            notes["owner"] = me
            store(notes)
        elif me and not same(notes["owner"], me) and not playing.retroarch_started() and not any_saves():
            begin(notes, me, away=True)


_said = {"error": None}


def ready():
    """May saves sync now? Settles what needs no answer first."""
    try:
        settle()
        _said["error"] = None
        return settled()
    except Exception as e:  # tried again each time: nothing syncs until it worked
        if str(e) != _said["error"]:
            common.log(f"saves: {e}")
        _said["error"] = str(e)
        return False


def renamed(server, old, new, name):
    """RomM has now said which account a pairing is for: it isn't another one."""
    with common.LOCK:
        notes = load()
        if notes["unread"]:
            raise RuntimeError(notes["unread"])
        for who in [notes["owner"], (notes["move"] or {}).get("owner")] + list(notes["sets"].values()):
            if who and (who["server"], who["account"]) == (server, old):
                who.update(account=new, name=name)
        for s in notes["sets"].values():
            if s.get("of") == [server, old]:
                s["of"] = [server, new]
        store(notes)
        achievements.rename_signin(f"{server} {old}", f"{server} {new}")
