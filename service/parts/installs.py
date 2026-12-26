# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Installing and removing games: RomM's requests, downloads, and RetroArch's playlists."""
import json, os, time
import urllib.parse

from . import art, common, drives, emulators, firmware, removal


def write_playlist(slug, entry):
    name, core = emulators.CORES.get(slug, (None, None))
    if not name:
        print(f"  no RetroArch mapping for platform '{slug}', skipping playlist")
        return
    path = os.path.join(common.PLAYLISTS, name + ".lpl")
    try:
        with open(path) as f:
            pl = json.load(f)
    except (FileNotFoundError, ValueError):
        pl = {"version": "1.5", "default_core_path": os.path.join(common.RA, "cores", core),
              "default_core_name": "", "label_display_mode": 0, "right_thumbnail_mode": 0,
              "left_thumbnail_mode": 0, "sort_mode": 0, "items": []}
        # Missing or damaged: the system's other games go back in it too.
        for rel, g in load_tracked()["games"].items():
            p = drives.game_path(rel, g) if g["playlist"] == name else None
            if p and os.path.exists(p):
                pl["items"].append(dict(g["entry"], path=p))
    pl["items"] = [i for i in pl["items"] if i.get("path") != entry["path"]] + [entry]
    pl["items"].sort(key=lambda i: i["label"].lower())
    common.write_playlist_file(path, pl)
    print("  playlist:", path)
    if not os.path.exists(os.path.join(common.RA, "cores", core)):
        print(f"  warning: core {core} is not installed; the game won't launch until it is")


def as_in_romm(path, f):
    """Is this the file RomM means, going by the checksum it keeps? False also
    when that can't tell: RomM may have none, and an archive's is of what's inside."""
    want = f.get("md5_hash")
    return bool(want) and common.md5(path) == want.lower()


def version(f):
    """What tells one version of a file in RomM from the next: its checksum, or
    its date if RomM keeps none. None if there's neither."""
    return f.get("md5_hash") or f.get("last_modified")


def is_current(path, f, mark):
    """Is our file still the version RomM has? If there's no telling, no."""
    return version(f) is not None and mark.get("romm") == version(f) or as_in_romm(path, f)


def our_files(store):
    """{path: [marks]} of what Parlorcade put on a storage, for any server this TV was paired with."""
    out = {}
    for _, g in removal.tracked_games():
        if g.get("storage") == store:
            for f, m in g["files"].items():
                out.setdefault(f, []).append(m)
    return out


NOT_OURS = "a different file of your own is already there: {}. Move it or rename it, then try again."


def install(token, req, store):
    """Holds common.LOCK only around installed.json and the playlists, so the
    lists on the screen don't wait for a download. The app can remove a game
    meanwhile, this one included."""
    code, rom = common.api("GET", f"/api/roms/{req['rom_id']}", token=token)
    if code != 200:
        return "failed", f"rom lookup {code}"
    # platform_slug is RomM's canonical id ("genesis"); fs_slug is the library
    # folder name ("genesis-slash-megadrive"), which the TV mirrors.
    slug = rom.get("platform_slug")
    if slug not in emulators.CORES:  # sent from RomM's web page: nothing on the TV could play it
        return "failed", f"no emulator on this TV for {rom.get('platform_display_name') or slug}"
    folder = rom.get("platform_fs_slug") or slug
    # Download the request's files one by one, keeping RomM's layout under the
    # platform folder: a single-file rom sits in the platform folder, a CD game
    # in its own folder ("Crash Bandicoot/Crash Bandicoot (USA).chd"). RomM's
    # whole-rom endpoint would zip multi-file roms, which CD cores can't open.
    wanted = set(req.get("file_ids") or [])
    files = [f for f in rom.get("files", []) if not wanted or f["id"] in wanted]
    if not files:
        return "failed", "rom has no files to install"
    base = rom.get("fs_path", "").rstrip("/")
    rels = []  # where each file goes, in the games folder
    for f in files:
        sub = f["file_path"].rstrip("/")
        sub = sub[len(base):] if base and sub.startswith(base) else ""
        rels.append("/".join(common.safe_name(p) for p in [folder] + [p for p in sub.split("/") if p] + [f["file_name"]]))
    launch = launch_file(rels)
    with common.LOCK:
        before = load_tracked()["games"].get(launch)
    if before and drives.root_of(before.get("storage")):
        store = before["storage"]  # it's on this TV already, maybe on another drive than the one for new games
    root = drives.ensure_root(store)
    # A file that was there first, or took the place of ours, is the owner's:
    # never listed as ours, as what's listed gets deleted with the game, and
    # never replaced by another.
    with common.LOCK:
        known = our_files(store)
    ours, todo, theirs = {}, [], set()
    for f, rel in zip(files, rels):
        dest = common.inside(root, *rel.split("/"))
        there = os.path.lexists(dest)
        same = there and os.path.getsize(dest) == f["file_size_bytes"]
        mark = next((m for m in known.get(rel, []) if common.is_ours(dest, m)), None)
        if there and not same and not mark:
            return "failed", NOT_OURS.format(rel)
        if there and not mark and not as_in_romm(dest, f):
            same = False  # the right size, but is it the game? Download it and compare
            theirs.add(rel)
        if not same:
            todo.append((f, rel, dest + ".part"))
        elif mark and not is_current(dest, f, mark):
            todo.append((f, rel, dest + ".part"))  # RomM may have another version of the same size
        elif mark:
            ours[rel] = mark
    need, free = sum(f["file_size_bytes"] for f, _, _ in todo), drives.space(root)["free"]
    if need > free:
        return "failed", f"not enough room: it needs {need / 1e6:,.0f} MB and {free / 1e6:,.0f} MB is free"
    playlist = emulators.CORES[slug][0]
    entry = {"path": os.path.join(root, launch), "label": rom.get("name") or rom["fs_name"],
             "core_path": "DETECT", "core_name": "DETECT",
             "crc32": "00000000|crc", "db_name": playlist + ".lpl"}
    game = {"playlist": playlist, "entry": entry, "rom_id": rom.get("id"), "storage": store, "files": ours}
    # Everything is downloaded before the first file gets its real name, and
    # what's about to happen is written down first. So a CD game is on the TV
    # whole or not at all, also if the power goes (see settle_installs).
    key, marks = f"{store}:{launch}", {rel: None for _, rel, _ in todo}
    with common.LOCK:
        plan_install(key, launch, game, marks)
    done = lambda n: common.PROGRESS.update(done=common.PROGRESS["done"] + n)
    if todo:
        common.PROGRESS.update(rom_id=rom["id"], done=0, total=need)  # of all its files together
    try:
        for f, rel, part in todo:
            code, resp = common.api("GET", f"/api/roms/{f['id']}/files/content/"
                                    f"{urllib.parse.quote(f['file_name'])}", token=token, raw=True)
            if code != 200:
                return "failed", f"download {f['file_name']}: {code}"
            with common.as_retroarch():
                os.makedirs(os.path.dirname(part), exist_ok=True)
                marks[rel] = common.save_to(resp, part, free, f["file_size_bytes"], progress=done)
                if rel in theirs:
                    if not common.is_ours(common.inside(root, *rel.split("/")), marks[rel]):
                        return "failed", NOT_OURS.format(rel)
                    os.remove(part)  # the same game: used, and never listed as ours
                    del marks[rel]
                else:
                    marks[rel]["romm"] = version(f)
        try:  # before the game is listed, so it can be played as soon as it is
            emulators.ensure_core(slug)
        except Exception as e:  # Play says the core is missing
            print(f"  core failed: {e}")
        with common.LOCK:
            plan_install(key, launch, game, marks)
            finish_install(key)
    finally:
        with common.LOCK:
            undo_install(key)  # nothing to do once it's finished
    status = "done" if todo else "already_installed"
    print(f"  {status}: {launch} ({len(rels)} file(s))")
    try:
        art.sync_thumbnails(token, rom, slug)
    except Exception as e:  # art is optional; never fail an install on it
        print(f"  thumbnails failed: {e}")
    with common.LOCK:
        if launch not in load_tracked()["games"]:  # removed again already
            remove_art(game)
    firmware.sync_firmware(token, rom.get("platform_id"), slug)
    return status, None


# Which file RetroArch should open for a multi-file game.
LAUNCH_ORDER = (".m3u", ".cue", ".gdi", ".chd", ".ccd", ".iso", ".pbp", ".cdi")


def launch_file(paths):
    for ext in LAUNCH_ORDER:
        hits = sorted(p for p in paths if p.lower().endswith(ext))
        if hits:
            return hits[0]
    return sorted(paths)[0]


class ClaimError(Exception):
    def __init__(self, code, detail):
        super().__init__(f"claim failed: {code} {detail}")
        self.code = code


# --- Removal ----------------------------------------------------------------
# RomM has no "remove from device" request, so removal starts on the TV, and
# only in the app: a game's files and art are deleted, its saves are kept. What
# leaves a RetroArch playlist is put back, never deleted, as RetroArch doesn't
# say whether someone took it out. Games are tracked by the storage
# they're on and their path in its games folder, so a new drive letter doesn't
# matter, and the same path on another drive is another file.
TRACKED = os.path.join(common.BASE, "installed.json")
THUMB_KINDS = ("Named_Boxarts", "Named_Snaps")


def load_tracked(path=None):
    t = common.load_notes(path or TRACKED, common.dicts("games", "unfinished"))
    t.setdefault("games", {})
    t.setdefault("unfinished", {})
    return t


def save_tracked(t):
    common.save_notes(TRACKED, t)


# --- Installs that were cut off ---------------------------------------------
# installed.json's "unfinished" says what an install is about to do:
# {"<storage>:<launch file>": {"rel": launch file, "game": as in "games",
#  "todo": {path: its mark, or None until it's downloaded}}}.


def plan_install(key, rel, game, todo):
    t = load_tracked()
    t["unfinished"][key] = {"rel": rel, "game": game, "todo": todo}
    save_tracked(t)


def finish_install(key, after_cut=False):
    """Give a downloaded game's files their real names, and list it.
    after_cut: the power went since, so read them all again first."""
    u = load_tracked()["unfinished"][key]
    rel, game = u["rel"], u["game"]
    root, known = drives.root_of(game["storage"]), our_files(game["storage"])
    for f, mark in game["files"].items():  # there already, so not downloaded
        if not common.is_ours(os.path.join(root, f), mark, quick=True):
            raise ValueError(f"{f} was removed or changed while the rest downloaded. Try again.")
    with common.as_retroarch():
        for f, mark in u["todo"].items():
            dest = common.inside(root, *f.split("/"))
            if not os.path.lexists(dest + ".part") and common.is_ours(dest, mark, quick=True):
                continue  # it had its name already when the power went
            if os.path.lexists(dest) and not any(common.is_ours(dest, m) for m in known.get(f, [])):
                raise ValueError(NOT_OURS.format(f))
            if not common.is_ours(dest + ".part", mark, quick=not after_cut):
                raise ValueError(f"{f} wasn't saved whole")
            os.replace(dest + ".part", dest)
    game["files"].update(u["todo"])
    game["entry"]["path"] = os.path.join(root, rel)
    t = load_tracked()
    del t["unfinished"][key]
    old = t["games"].get(rel)
    # Getting a newer version of a game isn't installing it again.
    game["installed"] = old.get("installed") if old else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    t["games"][rel] = game
    save_tracked(t)  # both at once
    slug = next(s for s, (n, _) in emulators.CORES.items() if n == game["playlist"])
    write_playlist(slug, game["entry"])


def undo_install(key):
    """Delete what an install that can't be finished left: half a game would only take up room."""
    t = load_tracked()
    u = t["unfinished"].get(key)
    root = u and drives.root_of(u["game"]["storage"])
    if not root:
        return  # it's finished, or its drive is away: then this waits for it
    with common.as_retroarch():
        for f, mark in u["todo"].items():
            dest = common.inside(root, *f.split("/"))
            if os.path.lexists(dest + ".part"):
                os.remove(dest + ".part")
            if common.is_ours(dest, mark):
                os.remove(dest)
            drop_empty(os.path.realpath(root), os.path.dirname(os.path.realpath(dest)))
    del t["unfinished"][key]
    save_tracked(t)


def settle_installs():
    """Finish installs the power cut off, or undo them if they weren't all downloaded."""
    for key, u in load_tracked()["unfinished"].items():
        if not drives.root_of(u["game"]["storage"]):
            continue
        try:
            if all(u["todo"].values()):
                finish_install(key, after_cut=True)
                common.log(f"finished installing {u['rel']}, which was cut off")
        except (OSError, ValueError) as e:
            common.log(f"couldn't finish installing {u['rel']}: {e}")
        undo_install(key)


def drop_empty(root, d):
    """Drop now-empty game folders, never the platform folder itself."""
    while d.startswith(root + "/") and os.path.dirname(d) != root:
        try:
            os.rmdir(d)
        except OSError:
            break
        d = os.path.dirname(d)


def read_playlist(name):
    """A playlist's items, or None if it's missing or mid-write."""
    try:
        with open(os.path.join(common.PLAYLISTS, name + ".lpl")) as f:
            items = json.load(f).get("items")
    except (OSError, ValueError):
        return None
    return items if isinstance(items, list) else None


def check_files(game):
    """{path: its stamp} of the files that are still the ones Parlorcade
    installed. Reads all of them, so a CD game takes a while."""
    root, out = drives.root_of(game.get("storage")), {}
    for f, mark in game["files"].items() if root else ():
        p = os.path.realpath(os.path.join(root, f))
        before = common.stamp(p)
        if common.is_ours(p, mark):
            out[p] = before
    return out


def remove_game(rel, game, checked=None):
    """Delete an installed game's files, where it was installed, and its art.
    Only what Parlorcade put there: going by the contents, not the name.
    checked: from check_files, so nothing else has to wait while it reads."""
    checked = check_files(game) if checked is None else checked
    root, removed = drives.root_of(game.get("storage")), 0
    if not root:
        return
    real_root = os.path.realpath(root)
    with common.as_retroarch():
        for f, mark in game["files"].items():
            p = os.path.realpath(os.path.join(root, f))
            if not p.startswith(real_root + "/"):
                continue  # never delete outside the ROM root
            if (p in checked and checked[p] == common.stamp(p)) or common.is_ours(p, mark):
                os.remove(p)
                removed += 1
            elif os.path.lexists(p):
                common.log(f"kept {f}: it isn't the file Parlorcade installed any more")
            drop_empty(real_root, os.path.dirname(p))
    remove_art(game)
    common.log(f"removed {game['entry'].get('label') or rel}: {removed} file(s)")


def remove_art(game):
    """Delete the artwork Parlorcade added for a game that's off its playlist."""
    label = game["entry"].get("label", "")
    if label in [i.get("label") for i in (read_playlist(game["playlist"]) or [])]:
        return  # another game's too
    arts, ours = [art.thumb_path(game["playlist"], k, label) for k in THUMB_KINDS], firmware.load_added()["art"]
    with common.as_retroarch():
        for a in arts:
            p = os.path.join(art.THUMBS, a)
            if common.is_ours(p, ours.get(a)):
                os.remove(p)
    firmware.forget_added("art", arts)


def reconcile():
    """Keep the games Parlorcade installed in RetroArch's playlists. They leave
    when RetroArch saves an old copy of a list or makes it anew, or when
    someone removes them there."""
    t = load_tracked()
    changed = False
    # Take over games Parlorcade installed from another server this TV was
    # paired with; games the owner put on the TV aren't ours to list or delete.
    lists = {}
    for rel, g in removal.tracked_games():
        if rel in t["games"]:
            continue
        name, path = g["playlist"], drives.game_path(rel, g)
        if name not in lists:
            lists[name] = read_playlist(name)
        it = next((i for i in lists[name] or [] if path and i.get("path") == path), None)
        if it:
            t["games"][rel] = dict(g, entry=it, rom_id=None)
            changed = True
    if changed:
        save_tracked(t)
    slugs = {n: s for s, (n, _) in emulators.CORES.items()}
    for name in sorted({g["playlist"] for g in t["games"].values()} & set(slugs)):
        its = read_playlist(name)
        if its is None and os.path.exists(os.path.join(common.PLAYLISTS, name + ".lpl")):
            continue  # RetroArch may be writing it
        paths = [str(i.get("path", "")) for i in its or []]
        for rel, g in t["games"].items():
            path = drives.game_path(rel, g) if g["playlist"] == name else None
            if not path or not os.path.exists(path):
                continue  # not this list's, its drive isn't plugged in, or the file is gone
            # By the end of the path: RetroArch may have saved the list again with
            # the folder the drive had before it moved to another port.
            if not any(p.endswith("/" + rel) for p in paths):
                write_playlist(slugs[name], dict(g["entry"], path=path))
                common.log(f"put {g['entry'].get('label')} back in {name}")


def claim_once(st):
    """Claim pending install requests and install them. Returns how many were handled.

    A claim also keeps the device "online" in RomM for 90 s, which is what lets
    RomM offer it as an install target."""
    token, dev = st["access_token"], st["device_id"]
    # Check storage before claiming: a claimed request would have to be failed.
    drives.storage_root()
    store = drives.storage_id()
    drives.relocate_playlists()
    code, reqs = common.api("POST", f"/api/devices/{dev}/installs/claim", token=token)
    if not 200 <= code < 300:
        raise ClaimError(code, reqs)
    with common.INSTALLING:
        claim_requests(token, dev, reqs, store)
    return len(reqs)


def claim_requests(token, dev, reqs, store):
    switched = getattr(token, "server", common.SERVER) != common.SERVER
    try:
        with common.LOCK:
            settle_installs()
    except Exception as e:  # tried again at the next poll
        common.log(f"unfinished install: {e}")
    for req in reqs:
        common.log(f"install request {req['id']} rom {req['rom_id']}")
        try:
            status, reason = ("failed", "the TV was switched to another server") if switched else install(token, req, store)
        except Exception as e:  # report failure to RomM rather than leaving it taken
            status, reason = "failed", str(e)[:400]
        finally:
            common.PROGRESS.clear()
        if status == "failed":
            common.log(f"  failed: {reason}")
        if not switched:
            common.ENDED[:] = common.ENDED[-99:] + [{"id": req["id"], "rom_id": req["rom_id"], "status": status, "reason": reason}]
        common.api("PUT", f"/api/devices/{dev}/installs/{req['id']}",
                   {"status": status, "reason": reason}, token=token)
    try:
        with common.LOCK:
            reconcile()
    except Exception as e:  # never let removal bookkeeping stop installs
        common.log(f"removal check failed: {e}")


def rom_rel(t, rom):
    """Tracked path of a RomM game on the TV, or None. Fills in the rom_id of games
    that came from another server."""
    for rel, g in t["games"].items():
        if g.get("rom_id") == rom["id"]:
            return rel
    folder = common.safe_name(rom.get("platform_fs_slug") or rom.get("platform_slug") or "")
    stem = folder + "/" + common.safe_name(rom.get("fs_name") or "")
    for rel, g in t["games"].items():
        if rel == stem or rel.startswith(stem + "/"):
            g["rom_id"] = rom["id"]
            return rel
    return None


def slim_rom(r, t):
    cover = r.get("path_cover_small") or r.get("path_cover_large")
    shot = next(iter(r.get("merged_screenshots") or []), None)
    return {"id": r["id"], "name": r.get("name") or r.get("fs_name"),
            "fs_name": r.get("fs_name"), "size": r.get("fs_size_bytes"),
            "platform": r.get("platform_display_name") or r.get("platform_slug"),
            "supported": r.get("platform_slug") in emulators.CORES,
            "cover": common.SERVER + cover if cover else None,
            "shot": common.SERVER + shot if shot else None,
            "big": common.SERVER + r["path_cover_large"] if r.get("path_cover_large") and not shot else None,
            "cheevos": len((r.get("merged_ra_metadata") or {}).get("achievements") or [])
                       if r.get("ra_id") else 0,
            "installed": rom_rel(t, r) is not None}


def drop_playlist_entry(playlist, path):
    pp = os.path.join(common.PLAYLISTS, playlist + ".lpl")
    with open(pp) as f:
        pl = json.load(f)
    pl["items"] = [i for i in pl.get("items", []) if i.get("path") != path]
    common.write_playlist_file(pp, pl)
