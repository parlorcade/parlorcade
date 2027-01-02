# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the TV app can ask for (/app/...). Each answer is (status, payload)."""
import collections, os, re, threading, time
import urllib.parse

from . import (achievements, aside, common, conflicts, drives, emulators, firmware, installs, netplay, playing,
               removal, retroarch, server, setup, states)


# query and body: what came with the request. token and device: this TV's pairing.
Ask = collections.namedtuple("Ask", "query body token device")
NO_DRIVE = "The USB drive this game is on isn't plugged in."
ROUTES = {}  # (method, path) -> (function, does it need a paired TV?, does a preview allow it?)


def route(method, path, paired=True, preview=False):
    def add(f):
        ROUTES[method, path] = f, paired, preview or method == "GET"
        return f
    return add


def app_route(method, path, query, body):
    """(status, payload) for an /app request."""
    st = common.load_state()
    ask = Ask(query, body, st.get("access_token"), st.get("device_id"))
    one = re.match(r"^/app/rom/(\d+)$", path)
    if one:
        path, ask = "/app/rom/<id>", ask._replace(query=dict(query, id=one[1]))
    f, paired, preview = ROUTES.get((method, path), (None, True, method == "GET"))
    if common.PREVIEW and not preview:
        return 403, {"error": "Preview: installing, playing and other changes are switched off"}
    if paired and not ask.token:
        return 401, {"error": "not paired"}
    return f(ask) if f else (404, {"error": "unknown"})


def launched(ok, **more):
    return (200, dict(more, ok=True)) if ok else (502, {"error": "launch failed"})


def fold_letters(index):
    """RomM's char_index (first character -> offset in name order) as
    "#" (digits and symbols), "a".."z" and "…" (everything non-Latin)."""
    out = {}
    for ch, off in index.items():
        c = ch.lower()
        key = c if "a" <= c <= "z" else "#" if ord(c) < 128 else "…"
        out[key] = min(off, out.get(key, off))
    return out


def cache_roms(ids, token):
    """Have RomM's records of these games at hand, asking for many at a time."""
    need = [i for i in dict.fromkeys(ids) if i and i not in common.ROM_CACHE]
    for n in range(0, len(need), 50):  # RomM caps how many ids one request names
        code, got = common.api("GET", "/api/roms?" + urllib.parse.urlencode({"rom_ids": need[n:n + 50]}, doseq=True),
                               token=token)
        for r in (got.get("items", []) if code == 200 else []):
            common.cache_rom(r, token)


def installed_item(rel, g, token):
    """An installed game as an app card, resolved to its RomM record."""
    rid = g.get("rom_id")
    r = common.ROM_CACHE.get(rid) if rid else None
    if r is None and rid:
        code, r = common.api("GET", f"/api/roms/{rid}", token=token)
        if code != 200:
            r = None
    if r is None:  # came from another server (installs.reconcile): find it by name
        label = g["entry"].get("label", "")
        q = urllib.parse.urlencode({"search_term": label, "limit": 50})
        code, res = common.api("GET", f"/api/roms?{q}", token=token)
        base = rel.split("/")
        r = next((x for x in (res.get("items", []) if code == 200 else [])
                  if x.get("fs_name") in (base[-1], base[1] if len(base) > 2 else None)), None)
    if r is None:
        return {"id": None, "name": g["entry"].get("label") or rel, "cover": None,
                "installed": True}
    common.cache_rom(r, token)
    if not g.get("rom_id"):
        with common.LOCK:
            t = installs.load_tracked()
            if rel in t["games"] and not t["games"][rel].get("rom_id"):
                t["games"][rel]["rom_id"] = r["id"]
                installs.save_tracked(t)
    return dict(installs.slim_rom(r, {"games": {rel: {"rom_id": r["id"]}}}), playlist=g["playlist"],
                sort=r.get("name_sort_key"))  # as in the Library: "The Legend of Zelda" is under L


def roms_on_tv(q, token):
    """A Library list (RomM /api/roms query `q`) cut down to the games installed
    on this TV, in RomM's order. RomM sends the ids of every game the list
    matches; the TV keeps its own and loads only the page asked for."""
    with common.LOCK:
        t = installs.load_tracked()
    have = {g.get("rom_id") for g in t["games"].values() if g.get("rom_id")}
    if not have:
        return {"items": [], "total": 0, "offset": q["offset"]}
    full = dict(q, limit=1, offset=0, with_rom_id_index="true")
    code, res = common.api("GET", "/api/roms?" + urllib.parse.urlencode(full), token=token)
    if code != 200:
        raise RuntimeError(f"RomM roms: {code}")
    ids = [i for i in res.get("rom_id_index") or [] if i in have]
    page = ids[q["offset"]:q["offset"] + q["limit"]]
    cache_roms(page, token)
    items = [installs.slim_rom(common.ROM_CACHE[i], t) for i in page if i in common.ROM_CACHE]
    return {"items": items, "total": len(ids), "offset": q["offset"]}


# --- This TV: setup, status, removal

@route("GET", "/app/report", paired=False)
def report(ask):
    return 200, setup.tv_report()


@route("GET", "/app/status", paired=False)
def status(ask):
    out = {"paired": bool(ask.token and common.SERVER) and not common.signed_out(),
           "signed_out": common.signed_out(), "server": common.SERVER or None, "pairing": None, "storage": None,
           "version": common.VERSION, "name": server.tv_name(), "preview": common.PREVIEW,
           "setup_done": bool(common.load_config().get("setup_done")),
           "removing": removal.REMOVE_JOB["running"]}
    if out["paired"]:
        out["saves"] = aside.question()  # whose are they? asked before anything syncs
    if server.PAIRING.get("user_code"):
        out["pairing"] = {k: server.PAIRING.get(k) for k in ("user_code", "url", "expires_at", "error")}
    try:
        out["storage"] = dict(drives.space(drives.storage_root()), ok=True)
    except drives.StorageMissing as e:
        out["storage"] = {"ok": False, "error": str(e)}
    return 200, out


@route("POST", "/app/pair", paired=False, preview=True)
def pair(ask):
    server.pair_start()
    return 200, {"ok": True}


@route("POST", "/app/saves/owner")
def saves_owner(ask):
    refused = aside.answer(str(ask.body.get("id")), ask.body.get("keep") is True)
    return (409, {"error": refused}) if refused else (200, {"ok": True})


@route("GET", "/app/saves", paired=False)
def saves_aside(ask):
    return 200, {"sets": aside.sets()}


@route("POST", "/app/saves/delete", paired=False)
def saves_delete(ask):
    ids = ask.body.get("ids")
    if not isinstance(ids, list) or not ids:
        return 400, {"error": "Which saves?"}
    refused = aside.delete([str(i) for i in ids])
    return (409, {"error": refused}) if refused else (200, {"sets": aside.sets()})


@route("POST", "/app/saves/use")
def saves_use(ask):
    refused = conflicts.use_again(str(ask.body.get("id")))
    return (409, {"error": refused}) if refused else (200, {"sets": aside.sets()})


@route("GET", "/app/conflicts")
def saves_differing(ask):
    conflicts.look()
    return 200, {"conflicts": conflicts.questions()}


@route("POST", "/app/conflicts")
def saves_chosen(ask):
    refused = conflicts.answer(str(ask.body.get("id")), ask.body.get("keep"))
    return (409, {"error": refused}) if refused else (200, {"ok": True})


@route("GET", "/app/setup", paired=False)
def get_setup(ask):
    return 200, setup.setup_info()


@route("POST", "/app/setup", paired=False, preview=True)
def change_setup(ask):
    body, cfg, note = ask.body, common.load_config(), None
    if "name" in body:
        cfg["name"] = " ".join(str(body["name"]).split())[:40]
        if not cfg["name"]:
            return 400, {"error": "the TV needs a name"}
    if "server" in body:
        refused, note = change_server(ask)
        if refused:
            return refused
        cfg = common.load_config()
    if "storage" in body:  # a drive's uuid, or "internal"
        refused = change_storage(cfg, None if body["storage"] == "internal" else body["storage"])
        if refused:
            return refused
    if "setup_done" in body:
        cfg["setup_done"] = bool(body["setup_done"])
    common.save_config(cfg)
    if "tools" in body:  # emulators, BIOS and artwork: "drive" or "internal"
        if cfg.pop("tools_go_back", None):  # the owner chose now
            common.save_config(cfg)
        refused = change_tools(cfg, body["tools"] == "drive")
        if refused:
            return refused
    if not common.PREVIEW:
        drives.ensure_drive_tools()  # the links follow the drive's mount letter
    out = setup.setup_info()
    if "server" in body:
        out["server_note"] = note
    return 200, out


def change_server(ask):
    """(why not, or None; what to know about the new server, or None)"""
    url, srv, err = server.check_server(ask.body["server"])
    if err:
        return (400, {"error": err}), None
    if url != common.SERVER and ask.token and not ask.body.get("switch"):
        return (409, {"error": "This TV is paired with " + common.SERVER + ". Switching pairs it with the new server.",
                      "switch": url}), None
    if srv["open"] and url != common.SERVER and ask.body.get("open") is not True:
        return (409, {"error": "That address isn't encrypted.", "open": url}), None
    server.switch_server(url)
    return None, None if srv["installs"] else ("Installs to devices are switched off on this server, "
                                               "so games can't be sent to the TV until an admin turns them on.")


def change_storage(cfg, want):
    """Where new games go: a drive's uuid, or None for inside the TV. Returns why not, if so."""
    if want and not any(d["uuid"] == want for d in drives.usb_drives()):
        return 400, {"error": "that drive isn't plugged in"}
    if want != cfg.get("storage_uuid") and cfg.get("tools_on_drive"):
        return 409, {"error": "Emulators, BIOS and artwork are on the games drive. Move them to the TV first "
                              "(This TV → Emulators, BIOS and artwork), then change where games go."}
    drives.choose_storage(cfg, want)


def change_tools(cfg, to_drive):
    """Start moving emulators, BIOS and artwork. Returns why not, if so."""
    t = drives.tools_info(cfg)
    if drives.TOOLS_JOB["running"]:
        return 409, {"error": "Already moving emulators, BIOS and artwork."}
    if to_drive == (t["where"] == "drive"):
        return None
    if to_drive and not t["drive_ok"]:
        return 400, {"error": t["drive_why"]}
    if not to_drive and not t["internal_ok"]:
        need = sum(t["need"].values()) + drives.TOOLS_HEADROOM
        return 400, {"error": f"There isn't room inside the TV: they need about "
                              f"{need // 2**20} MB and {t['internal_free'] // 2**20} MB is free."}
    if common.PREVIEW:  # no files move: just record the choice
        if to_drive:
            cfg["tools_on_drive"] = True
        else:
            cfg.pop("tools_on_drive", None)
        common.save_config(cfg)
        return None
    if playing.app_running("com.retroarch.webos"):
        return 409, {"error": "Close RetroArch first: it has the emulators open."}
    threading.Thread(target=drives.move_tools, args=(to_drive,), daemon=True).start()
    time.sleep(0.2)  # so the answer already shows the job


@route("POST", "/app/setup/retroarch", paired=False, preview=True)
def connect_retroarch(ask):
    """The owner's go-ahead to change RetroArch."""
    cfg = common.load_config()
    cfg["retroarch_connected"] = True
    common.save_config(cfg)
    common.WAKE.set()
    if not retroarch.RA_JOB["running"] and not retroarch.retroarch_status()["installed"]:
        job = retroarch.preview_retroarch if common.PREVIEW else retroarch.install_retroarch
        threading.Thread(target=job, daemon=True).start()
        time.sleep(0.2)
    return 200, retroarch.retroarch_status()


@route("POST", "/app/setup/cores", paired=False, preview=True)
def install_emulators(ask):
    if not emulators.CORE_JOB["running"]:
        if isinstance(ask.body.get("skip"), list):
            emulators.skip_cores(ask.body["skip"])
        have = set(emulators.installed_cores())
        todo = [c for c in emulators.wanted_cores(ask.token) if c not in have]
        if todo:
            threading.Thread(target=emulators.install_cores, args=(todo,), daemon=True).start()
    return 200, {"ok": True}


@route("GET", "/app/builds", paired=False)
def get_builds(ask):
    return 200, emulators.builds_info()


@route("POST", "/app/builds", paired=False, preview=True)
def change_builds(ask):
    """Choose a set of emulators, and bring the ones on the TV up to its latest."""
    which = ask.body.get("builds")
    if which not in emulators.BUILDS:
        return 400, {"error": "There's no such set of emulators"}
    if emulators.CORE_JOB["running"] or drives.TOOLS_JOB["running"]:
        return 409, {"error": "Emulators are still being installed or moved. Wait for that to finish."}
    if playing.retroarch_started():
        return 409, {"error": "Close RetroArch first: it has an emulator open."}
    cfg = common.load_config()
    if cfg.get("tools_on_drive") and not drives.storage_mount() and not common.PREVIEW:
        return 409, {"error": "Plug in the games drive first: the emulators are on it."}
    try:
        todo = emulators.outdated(which)
    except (OSError, ValueError) as e:
        common.log(f"emulators, {which}: {e}")
        return 502, {"error": "Can't reach the server with those emulators. Nothing was changed."}
    common.save_config(dict(cfg, core_builds=which))
    if todo:
        emulators.CORE_JOB.update(running=True, done=0, total=len(todo), current=None, failed=[])
        threading.Thread(target=emulators.install_cores, args=(todo,), daemon=True).start()
    return 200, {"ok": True, "updating": len(todo)}


@route("POST", "/app/builds/state", paired=False)
def choose_build(ask):
    """Before a game with states from the other set: bring that one emulator
    back from there (to: its set). Without to: play with the one that's here."""
    to, core = ask.body.get("to"), ask.body.get("core")
    if to is None:
        states.answered(str(ask.body.get("game")), str(core))
        return 200, {"ok": True}
    if to not in emulators.BUILDS or core not in emulators.installed_cores():
        return 400, {"error": "There's no such emulator"}
    if emulators.CORE_JOB["running"] or drives.TOOLS_JOB["running"]:
        return 409, {"error": "Emulators are still being installed or moved. Wait for that to finish."}
    if playing.retroarch_started():
        return 409, {"error": "Close RetroArch first: it has an emulator open."}
    emulators.CORE_JOB.update(running=True, done=0, total=1, current=core, failed=[])
    threading.Thread(target=emulators.install_cores, args=([core], to), daemon=True).start()
    return 200, {"ok": True}


@route("GET", "/app/removal", paired=False)
def get_removal(ask):
    if not (removal.REMOVE_JOB["running"] or removal.REMOVE_JOB["finished"]):
        return 200, removal.removal_info()
    job = dict(removal.REMOVE_JOB)
    removal._removal["seen"] = job["finished"]
    if common.PREVIEW and job["finished"]:
        removal.REMOVE_JOB["finished"] = False  # nothing was removed: it can be tried again
    return 200, {"job": job}


@route("POST", "/app/removal", paired=False, preview=True)
def start_removal(ask):
    why = removal.removal_blocked()
    if why:
        return 409, {"error": why}
    if common.PREVIEW:
        threading.Thread(target=removal.pretend_removal, daemon=True).start()
    else:
        removal.REMOVE_JOB["running"] = True
        threading.Thread(target=removal.removal_thread, daemon=True, kwargs={
            k: ask.body.get(k) is True for k in ("games", "bios", "cores")}).start()
    time.sleep(0.2)
    return 200, {"job": dict(removal.REMOVE_JOB)}


# --- RetroAchievements

@route("GET", "/app/achievements", paired=False)
def get_achievements(ask):
    return 200, achievements.cheevos_info(ask.token)


@route("POST", "/app/achievements", paired=False, preview=True)
def change_achievements(ask):
    body, c = ask.body, achievements.cheevos_load()
    if body.get("sign_out"):
        achievements.cheevos_save({"signed_out": True})
        common.log("RetroAchievements: signed out")
    elif "password" in body:
        user = str(body.get("username") or "").strip()
        if not user or not body["password"]:
            return 400, {"error": "Enter your RetroAchievements username and password"}
        ok, res = achievements.ra_login(user, password=str(body["password"]))
        if not ok:
            return 400, {"error": res}
        achievements.cheevos_save({"username": res["username"], "token": res["token"],
                                   "hardcore": bool(c.get("hardcore"))})
        common.log(f"RetroAchievements: signed in as {res['username']}")
    elif "hardcore" in body and c.get("token"):
        c["hardcore"] = bool(body["hardcore"])
        achievements.cheevos_save(c)
    if not common.PREVIEW:
        retroarch.ensure_ra_settings()
    return 200, achievements.cheevos_info(ask.token)


@route("GET", "/app/unlocks")
def unlocks(ask):
    return 200, achievements.recent_unlocks(ask.token, min(int(ask.query.get("limit", 12)), 30))


# --- The lists: Home and the Library

@route("GET", "/app/platforms")
def platforms(ask):
    code, plats = common.api("GET", "/api/platforms", token=ask.token)
    if code != 200:
        return 502, {"error": f"RomM platforms: {code}"}
    counts = collections.Counter(g["playlist"] for g in installs.load_tracked()["games"].values())
    out = []
    for p in plats:
        if not p.get("rom_count"):
            continue
        # Systems with no core are listed too, marked, so their games
        # don't just seem missing from the TV.
        name, core = emulators.CORES.get(p["slug"], (None, None))
        out.append({"id": p["id"], "name": p.get("custom_name") or p["name"],
                    "slug": p["slug"], "fs_slug": p["fs_slug"], "roms": p["rom_count"],
                    "supported": bool(core), "installed": counts[name],
                    "core_ok": bool(core) and os.path.exists(os.path.join(common.RA, "cores", core))})
    out.sort(key=lambda p: (not p["supported"], -p["installed"], p["name"].lower()))
    return 200, out


@route("GET", "/app/collections")
def list_collections(ask):
    out = []
    code, fav = common.api("GET", "/api/roms?favorite=true&limit=1", token=ask.token)
    if code == 200 and fav.get("total"):
        out.append({"kind": "favorites", "name": "Favorites", "roms": fav["total"]})
    for kind, path in (("collection", "/api/collections"), ("smart", "/api/collections/smart")):
        code, got = common.api("GET", path, token=ask.token)
        for c in (got if code == 200 and isinstance(got, list) else []):
            if c.get("rom_count") and not (kind == "collection" and c.get("is_favorite")):
                out.append({"kind": kind, "id": c["id"], "name": c["name"], "roms": c["rom_count"]})
    return 200, out


@route("GET", "/app/roms")
def roms(ask):
    query = ask.query
    q = {"limit": min(int(query.get("limit", 60)), 200), "offset": int(query.get("offset", 0)),
         "order_by": "name", "order_dir": "asc"}
    if query.get("platform_id"):
        q["platform_ids"] = int(query["platform_id"])
    if query.get("q"):
        q["search_term"] = query["q"]
    if query.get("favorites"):
        q["favorite"] = "true"
    for k in ("collection_id", "smart_collection_id"):
        if query.get(k):
            q[k] = int(query[k])
    if query.get("on_tv"):
        return 200, roms_on_tv(q, ask.token)
    if query.get("letters"):
        q["with_char_index"] = "true"
    code, res = common.api("GET", "/api/roms?" + urllib.parse.urlencode(q), token=ask.token)
    if code != 200:
        return 502, {"error": f"RomM roms: {code}"}
    with common.LOCK:
        t = installs.load_tracked()
        items = [installs.slim_rom(r, t) for r in res.get("items", [])]
        installs.save_tracked(t)
    out = {"items": items, "total": res.get("total", len(items)), "offset": q["offset"]}
    if query.get("letters"):
        out["letters"] = fold_letters(res.get("char_index") or {})
    return 200, out


@route("GET", "/app/installed")
def installed(ask):
    with common.LOCK:
        games = list(installs.load_tracked()["games"].items())
    cache_roms([g.get("rom_id") for _, g in games], ask.token)
    # By name; Home puts the few with the latest dates first.
    played = playing.history()
    out = [dict(installed_item(rel, g, ask.token), used=playing.last_used(g, played)) for rel, g in games]
    out.sort(key=lambda x: x.pop("sort", None) or (x["name"] or "").lower())
    return 200, {"items": out, "total": len(out)}


@route("GET", "/app/recent")
def recent(ask):
    limit = int(ask.query.get("limit", 12))
    with common.LOCK:
        games = installs.load_tracked()["games"]
    by_path = {g["entry"].get("path", ""): rel for rel, g in games.items()}
    rels = []
    for p in playing.recent_paths():
        rel = by_path.get(p) or next((r for r in games if p.endswith("/" + r)), None)
        if rel and rel not in rels:
            rels.append(rel)
            if len(rels) >= limit:
                break
    cache_roms([games[rel].get("rom_id") for rel in rels], ask.token)
    out = [installed_item(rel, games[rel], ask.token) for rel in rels]
    return 200, {"items": out, "total": len(out)}


# --- One game: its page, install, play, remove

@route("GET", "/app/rom/<id>")
def rom_page(ask):
    code, r = common.api("GET", f"/api/roms/{ask.query['id']}", token=ask.token)
    if code != 200:
        return code if code == 404 else 502, {"error": f"RomM rom: {code}"}
    with common.LOCK:
        t = installs.load_tracked()
        out = installs.slim_rom(r, t)
        installs.save_tracked(t)
    meta = r.get("metadatum") or {}
    date = r.get("first_release_date") or meta.get("first_release_date")
    year = time.gmtime(date / 1000).tm_year if isinstance(date, (int, float)) and date > 0 else None
    cover = r.get("path_cover_large") or r.get("path_cover_small")
    core = emulators.CORES.get(r.get("platform_slug"), ("", ""))[1]
    played = playing.history()["totals"].get(str(r["id"]))
    earned = achievements.rom_achievements(r, ask.token)
    if earned:
        earned["signed_in"] = bool(achievements.cheevos_load().get("token"))
    out.update(summary=r.get("summary"), year=year, genres=meta.get("genres") or [],
               platform=r.get("platform_display_name") or r.get("platform_slug"),
               cover=common.SERVER + cover if cover else None,
               screenshots=[common.SERVER + x for x in (r.get("merged_screenshots") or [])[:4]],
               core_ok=os.path.exists(os.path.join(common.RA, "cores", core or "-")),
               supported=r.get("platform_slug") in emulators.CORES,
               played=played,  # {ms, count, last} on this TV, or None
               last_played=(r.get("rom_user") or {}).get("last_played"),  # anywhere
               trailer=bool(r.get("youtube_video_id")), achievements=earned)
    return 200, out


@route("POST", "/app/trailer")
def trailer(ask):
    code, r = common.api("GET", f"/api/roms/{int(ask.body['rom_id'])}", token=ask.token)
    vid = r.get("youtube_video_id") if code == 200 else None
    if not vid:
        return 404, {"error": "RomM has no trailer for this game"}
    problem = playing.play_trailer(vid)
    return (502, {"error": problem}) if problem else (200, {"ok": True})


@route("POST", "/app/install")
def install(ask):
    code, r = common.api("POST", f"/api/devices/{ask.device}/installs", {"rom_id": int(ask.body["rom_id"])},
                         token=ask.token)
    if not 200 <= code < 300:
        return 502, {"error": f"RomM install: {code} {r}"}
    common.WAKE.set()
    return 200, r


@route("GET", "/app/queue")
def queue(ask):
    code, reqs = common.api("GET", f"/api/devices/{ask.device}/installs", token=ask.token)
    if code != 200 or not isinstance(reqs, list):  # not an empty queue: the app would take everything for finished
        return 502, {"error": f"RomM: {code}"}
    ended = list(common.ENDED)
    ids = {q["id"] for q in ended}
    reqs = ended + [q for q in reqs if q.get("id") not in ids]
    cache_roms([q.get("rom_id") for q in reqs], ask.token)
    name = lambda r: r and (r.get("name") or r.get("fs_name"))
    return 200, {"requests": [dict({k: q.get(k) for k in ("id", "rom_id", "status", "reason")},
                                   name=name(common.ROM_CACHE.get(q.get("rom_id")))) for q in reqs],
                 "progress": dict(common.PROGRESS)}


def find_game(t, rom_id):
    """(its key in the list t, the game, where it is or None), or None if it isn't installed."""
    for rel, g in t["games"].items():
        if g.get("rom_id") == rom_id:
            return rel, g, drives.game_path(rel, g)


@route("POST", "/app/remove")
def remove(ask):
    rom_id = int(ask.body["rom_id"])
    with common.LOCK:
        games = installs.load_tracked()["games"]
    # Read first: the lists on the screen wait for the lock.
    checked = next((installs.check_files(g) for g in games.values() if g.get("rom_id") == rom_id), None)
    with common.LOCK:
        t = installs.load_tracked()
        found = find_game(t, rom_id)
        if not found:
            return 404, {"error": "not installed"}
        rel, g, where = found
        if not where and g.get("storage") == drives.storage_id():
            raise drives.StorageMissing(NO_DRIVE)
        try:  # from the list only, if it's on a drive used before that's gone
            installs.drop_playlist_entry(g["playlist"], where or g["entry"].get("path"))
        except (OSError, ValueError):
            pass
        installs.remove_game(rel, g, checked)
        del t["games"][rel]
        installs.save_tracked(t)
    return 200, {"ok": True}


@route("POST", "/app/launch")
def launch(ask):
    rom_id = int(ask.body["rom_id"])
    held = aside.held() or drives.tools_moving()
    if held:
        return 409, {"error": held}
    with common.LOCK:
        found = find_game(installs.load_tracked(), rom_id)
    if not found:
        return 404, {"error": "not installed"}
    _, g, where = found
    if not where:
        raise drives.StorageMissing(NO_DRIVE)
    slug = next((sl for sl, (n, _) in emulators.CORES.items() if n == g["playlist"]), None)
    if not slug:
        return 400, {"error": "no core for this playlist"}
    try:  # BIOS files added to RomM since the game was installed
        r = common.ROM_CACHE.get(rom_id)
        if r is None:
            code, r = common.api("GET", f"/api/roms/{rom_id}", token=ask.token)
            r = r if code == 200 else None
        if r:
            firmware.sync_firmware(ask.token, r.get("platform_id"), slug, force=True)
    except Exception as e:
        common.log(f"BIOS check before launch failed: {e}")
    try:
        ok = playing.launch_game(where, emulators.CORES[slug][1], ask=True)
    except conflicts.Undecided as e:
        return 409, {"error": str(e), "conflict": e.question}
    except states.OtherBuild as e:
        return 409, {"error": str(e), "build": e.question}
    return (200 if ok else 500), {"ok": ok}


@route("GET", "/app/just-unlocked", paired=False)
def just_unlocked(ask):
    titles, achievements.NEWS["titles"] = achievements.NEWS["titles"], []  # shown once
    return 200, {"titles": titles}


@route("GET", "/app/launch-error", paired=False)
def launch_error(ask):
    err, playing.LAUNCH_ERROR["error"] = playing.LAUNCH_ERROR["error"], None  # shown once
    return 200, {"error": err}


# --- Playing online

@route("GET", "/app/netplay/rooms")
def online_rooms(ask):
    items, other = netplay.netplay_rooms(ask.token)
    return 200, {"items": items, "other": other, "nickname": netplay.nickname()}


@route("POST", "/app/netplay/host")
def host_online(ask):
    home = ask.body.get("network") == "home"
    ok = netplay.netplay_launch(int(ask.body["rom_id"]), ask.token, "host",
                                password=str(ask.body.get("password") or ""), home=home)
    return launched(ok, nickname=netplay.nickname(), **({"address": netplay.local_ip()} if home else {}))


@route("POST", "/app/netplay/address")
def join_address(ask):
    addr = netplay.parse_address(str(ask.body.get("address") or ""))
    if not addr:
        return 400, {"error": "That isn't an address. Use the numbers the other device shows, like 10.0.0.50."}
    return launched(netplay.netplay_launch(int(ask.body["rom_id"]), ask.token, "join",
                                           password=str(ask.body.get("password") or ""), address=addr))


@route("POST", "/app/netplay/join")
def join_room(ask):
    rid, password = ask.body["room_id"], str(ask.body.get("password") or "")
    find = lambda: next((x for x in netplay.netplay_rooms(ask.token)[0] if x["room"]["id"] == rid), None)
    if str(rid).startswith("lan:"):
        # Search again rather than trust the app: the host may have closed.
        item = find()
        if item is None:
            return 404, {"error": "That game isn't being hosted any more."}
        return launched(netplay.netplay_launch(item["id"], ask.token, "join", item["room"], password))
    rid = int(rid)
    listed = lambda: next((r for r in netplay.lobby_rooms() if r["id"] == rid), None)
    raw = listed()
    if raw is None:
        netplay._lobby["at"] = 0  # ask the lobby again
        raw = listed()
    if raw is None:
        return 404, {"error": "that room has closed"}
    item = find()
    if item is None:
        return 404, {"error": "no matching game or core on this TV"}
    rom = netplay.rom_by_crc(raw["game_crc"].upper(), ask.token)
    return launched(netplay.netplay_launch(rom["id"], ask.token, "join", dict(item["room"], raw=raw), password))
