# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""RetroAchievements: signing in, and the achievements RomM knows about."""
import json, os, re, threading, time
import urllib.error, urllib.parse, urllib.request

from . import common, retroarch

# Signing in happens in the app: the service sends the username and password to
# RetroAchievements once and keeps only the login token (cheevos.json, 0600),
# which it hands to RetroArch. The password is never written anywhere. RomM
# supplies the achievement lists, badges and the paired account's progress.

CHEEVOS = os.path.join(common.BASE, "cheevos.json")
RA_LOGIN = "https://retroachievements.org/dorequest.php"


def cheevos_load():
    return common.load_notes(CHEEVOS, keep=False)


def cheevos_save(c):
    common.write_private(CHEEVOS, json.dumps(c))


def cheevos_want():
    """RetroArch's achievement settings, or {} to leave them to RetroArch."""
    c = cheevos_load()
    if c.get("token"):
        return {"cheevos_enable": "true", "cheevos_username": c["username"],
                "cheevos_token": c["token"], "cheevos_password": "",
                "cheevos_hardcore_mode_enable": "true" if c.get("hardcore") else "false"}
    if c.get("signed_out"):
        return {"cheevos_enable": "false", "cheevos_username": "", "cheevos_token": "",
                "cheevos_password": ""}
    return {}


def ra_login(username, password=None, token=None):
    """(True, {username, token}) or (False, message), from RetroAchievements."""
    form = {"r": "login2", "u": username}
    if token:
        form["t"] = token
    else:
        form["p"] = password
    req = urllib.request.Request(RA_LOGIN, data=urllib.parse.urlencode(form).encode(),
                                 headers={"User-Agent": common.UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            r = json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            with e:
                r = json.loads(e.read() or b"{}")
        except ValueError:
            return False, f"RetroAchievements answered {e.code}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, f"Can't reach RetroAchievements ({getattr(e, 'reason', e)})"
    if r.get("Success") and r.get("Token"):
        return True, {"username": r.get("User") or username, "token": r["Token"]}
    return False, r.get("Error") or "RetroAchievements refused the sign-in"


ME_CACHE = {"token": None, "at": 0, "me": {}}  # one pairing's, and never shown to another


def romm_me(token, max_age=60):
    """The paired RomM user (with its RetroAchievements progress), cached briefly."""
    kept = dict(ME_CACHE)
    if kept["token"] != token or time.time() - kept["at"] > max_age:
        try:
            code, me = common.api("GET", "/api/users/me", token=token)
        except (urllib.error.URLError, OSError):
            code, me = 0, None
        if code == 200 and isinstance(me, dict):
            ME_CACHE.update(token=token, at=time.time(), me=me)
            return me
    return kept["me"] if kept["token"] == token else {}


# The sign-ins of other RomM accounts this TV was paired with, put aside when
# their saves were: {"move": the last switch, "of": {account: cheevos.json}}.
SIGNINS = os.path.join(common.BASE, "signins.json")


def signins():
    kept = common.load_notes(SIGNINS, common.dicts("of"), keep=False)
    return {"move": kept.get("move"), "of": kept.get("of", {})}


def signin_now():
    """What to put aside: the app's sign-in, or one made in RetroArch itself."""
    c = cheevos_load()
    if c:
        return c
    have = {k: v.strip('"') for k, v in retroarch.cfg_read({"cheevos_username", "cheevos_token", "cheevos_hardcore_mode_enable"}).items()}
    if have.get("cheevos_username") and have.get("cheevos_token"):
        return {"username": have["cheevos_username"], "token": have["cheevos_token"],
                "hardcore": have.get("cheevos_hardcore_mode_enable") == "true"}
    return {}


def switch_signin(move, old, new):
    """Put account `old`'s sign-in aside and bring back `new`'s, or be signed
    out. Doing the same move again, after it was cut short, changes nothing."""
    kept = signins()
    if kept["move"] != move:
        now = signin_now()
        kept["of"].pop(old, None)
        if now.get("token"):
            kept["of"][old] = now
        kept["move"] = move
        common.write_private(SIGNINS, json.dumps(kept))
    cheevos_save(kept["of"].get(new) or {"signed_out": True})
    NEWS["titles"] = []
    retroarch.ensure_ra_settings()


def drop_signin(who):
    kept = signins()
    if kept["of"].pop(who, None):
        common.write_private(SIGNINS, json.dumps(kept))


def rename_signin(old, new):
    kept = signins()
    if old in kept["of"]:
        kept["of"][new] = kept["of"].pop(old)
        common.write_private(SIGNINS, json.dumps(kept))


def cheevos_info(token):
    c = cheevos_load()
    want = cheevos_want()
    have = retroarch.cfg_read(set(want)) if want else {}
    applied = all(have.get(k) == f'"{v}"' for k, v in want.items())
    return {"signed_in": bool(c.get("token")), "username": c.get("username"),
            "hardcore": bool(c.get("hardcore")),
            "applied": applied,  # False until RetroArch has been closed once
            "romm_username": (romm_me(token).get("ra_username") if token else None)}


# RomM asks RetroAchievements for new unlocks only now and then (by default,
# when someone presses the button). RetroArch's log of a game names each one as
# it's earned, so those are kept here until RomM has them too.
FRESH = os.path.join(common.BASE, "unlocks.json")  # {"log": the last one read, "unlocks": [...]}
FRESH_MAX = 200
FRESH_LOCK = threading.Lock()
NEWS = {"titles": []}  # what the last game earned, until the app has shown it


def fresh_load():
    kept = common.load_notes(FRESH, lambda d: isinstance(d["log"], int) and all({"user", "game", "ra_id"} <= set(u) for u in d["unlocks"]))
    return {"log": kept.get("log", 0), "unlocks": kept.get("unlocks", [])}


def fresh_save(kept):
    common.write_private(FRESH, json.dumps(kept))


def read_unlocks(rom_id=None):
    """Keep what was earned in the game that just ended, from RetroArch's log of
    it. Each log is read once. rom_id is that game in RomM, if known."""
    try:
        _read_unlocks(rom_id)
    except Exception as e:  # noqa: BLE001 - never in the way of starting or leaving a game
        common.log(f"reading unlocks failed: {e}")


def _read_unlocks(rom_id):
    user, game, games, earned = None, None, set(), []
    try:
        ended = os.stat(common.RA_LOG)
        with FRESH_LOCK:
            if fresh_load()["log"] == ended.st_mtime_ns:
                return
        with open(common.RA_LOG, errors="replace") as f:
            for line in f:
                m = re.search(r"\[RCHEEVOS\] (?:(\S+) logged in successfully|Identified game: (\d+) "
                              r"|Awarding achievement (\d+): (.*))", line)
                if not m:
                    continue
                if m[1]:
                    user = m[1]
                elif m[2]:
                    game = int(m[2])
                    games.add(game)
                elif game and user:
                    earned.append({"user": user, "game": game, "ra_id": int(m[3]), "title": m[4].strip()[:200],
                                   "date": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ended.st_mtime))})
    except OSError:
        return  # no log: nothing was played
    with FRESH_LOCK:
        kept = fresh_load()
        have = {(u["user"], u["ra_id"]) for u in kept["unlocks"]}
        new = [u for u in earned if (u["user"], u["ra_id"]) not in have]
        fresh_save({"log": ended.st_mtime_ns, "unlocks": (kept["unlocks"] + new)[-FRESH_MAX:]})
    if not new:
        return
    if rom_id and len(games) == 1:  # saves looking for the game in RomM
        idx = ra_index_load()
        idx["map"].setdefault(str(game), rom_id)
        ra_index_save(idx)
    NEWS["titles"] = NEWS["titles"] + [u["title"] for u in new]
    common.log("achievements unlocked: " + ", ".join(u["title"] for u in new))


def progress(token):
    """{RetroAchievements game id: {achievement id: when it was earned}} for the
    paired account: what RomM knows, and what was earned here since."""
    me = romm_me(token)
    out = {}
    for p in (me.get("ra_progression") or {}).get("results") or []:
        out[p.get("rom_ra_id")] = {e.get("ra_id"): e.get("date") or "" for e in p.get("earned_achievements") or []}
    with FRESH_LOCK:
        try:
            kept = fresh_load()
        except OSError:  # RomM's are still worth showing
            kept = {"unlocks": []}
        # RomM may follow another RetroAchievements account than this TV, or none.
        account = (me.get("ra_username") or cheevos_load().get("username") or "").lower()
        mine = [u for u in kept["unlocks"] if u["user"].lower() == account]
        known = [u for u in mine if u["ra_id"] in out.get(u["game"], {})]
        if known:
            fresh_save(dict(kept, unlocks=[u for u in kept["unlocks"] if u not in known]))
    for u in mine:
        out.setdefault(u["game"], {}).setdefault(u["ra_id"], u["date"])
    return out


# RomM's progress names each game only by its RetroAchievements id, and its game
# list can't be filtered by one, so the service learns ra id -> RomM game by paging
# through the games that have achievements (in the background, stopping once the
# wanted ones are found) and keeps what it saw in ra-index.json.
RA_INDEX = os.path.join(common.BASE, "ra-index.json")
RA_SCAN = {"running": False}
RA_GAMES = {}  # RomM game id -> {name, platform, cover, by ra id: achievement}


def ra_index_load():
    try:
        with open(RA_INDEX) as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {"map": {}, "scanned_to": 0, "complete": False}


def ra_index_save(idx):
    tmp = RA_INDEX + ".tmp"
    with open(tmp, "w") as f:
        json.dump(idx, f)
    os.replace(tmp, RA_INDEX)


def ra_index_scan(token, wanted):
    try:
        idx = ra_index_load()
        wanted = {str(w) for w in wanted} - set(idx["map"])
        offset = idx.get("scanned_to", 0)
        while wanted and not idx.get("complete"):
            q = urllib.parse.urlencode({"has_ra": "true", "order_by": "id", "order_dir": "asc",
                                        "limit": 100, "offset": offset})
            code, res = common.api("GET", "/api/roms?" + q, token=token)
            if code != 200 or not isinstance(res, dict):
                break
            items = res.get("items") or []
            for r in items:
                if r.get("ra_id"):
                    idx["map"].setdefault(str(r["ra_id"]), r["id"])
                    wanted.discard(str(r["ra_id"]))
            offset += len(items)
            idx["scanned_to"] = offset
            if not items or offset >= (res.get("total") or 0):
                idx["complete"] = True
            ra_index_save(idx)
        common.log(f"RetroAchievements index: {len(idx['map'])} games, scanned {offset}"
                   + (" (complete)" if idx.get("complete") else ""))
    except Exception as e:  # noqa: BLE001 - background helper, keep the service up
        common.log(f"RetroAchievements index failed: {e}")
    finally:
        RA_SCAN["running"] = False


def ra_game(rom_id, token):
    g = RA_GAMES.get(rom_id)
    if g is None:
        code, r = common.api("GET", f"/api/roms/{rom_id}", token=token)
        if code != 200:
            return None
        cover = r.get("path_cover_small") or r.get("path_cover_large")
        g = {"id": rom_id, "name": r.get("name") or r.get("fs_name"),
             "platform": r.get("platform_display_name") or r.get("platform_slug"),
             "cover": common.SERVER + cover if cover else None,
             "ach": {a.get("ra_id"): a for a in (r.get("merged_ra_metadata") or {}).get("achievements") or []}}
        RA_GAMES[rom_id] = g
    return g


def recent_unlocks(token, limit=12):
    """The paired account's latest unlocks across games, newest first."""
    allev = sorted(((date, game, ach) for game, earned in progress(token).items()
                    for ach, date in earned.items()), reverse=True)
    ev, per = [], {}
    for x in allev:  # at most 3 per game, so one long session doesn't fill the row
        if per.get(x[1], 0) < 3:
            per[x[1]] = per.get(x[1], 0) + 1
            ev.append(x)
            if len(ev) >= limit:
                break
    idx = ra_index_load()
    missing = {g for _, g, _ in ev if str(g) not in idx["map"]}
    pending = bool(missing) and not idx.get("complete")
    if pending and not RA_SCAN["running"]:
        RA_SCAN["running"] = True
        threading.Thread(target=ra_index_scan, args=(token, missing), daemon=True).start()
    out = []
    for date, game, ach in ev:
        rom_id = idx["map"].get(str(game))
        g = ra_game(rom_id, token) if rom_id else None
        a = g and g["ach"].get(ach)
        if not a:
            continue
        out.append({"id": g["id"], "game": g["name"], "platform": g["platform"], "date": date,
                    "title": a.get("title"), "description": a.get("description"),
                    "points": a.get("points") or 0,
                    "badge": common.SERVER + a["badge_path"] if a.get("badge_path") else a.get("badge_url")})
    return {"items": out, "pending": pending}


def rom_achievements(r, token):
    """Achievements for a RomM game with this account's progress, or None."""
    meta = r.get("merged_ra_metadata") or {}
    items = meta.get("achievements") or []
    if not r.get("ra_id") or not items:
        return None
    earned = progress(token).get(r["ra_id"], {})
    badge = lambda path, url: common.SERVER + path if path else url
    out = []
    for a in sorted(items, key=lambda a: (a.get("display_order") or 0, a.get("ra_id") or 0)):
        out.append({"title": a.get("title"), "description": a.get("description"),
                    "points": a.get("points") or 0, "type": a.get("type"),
                    "badge": badge(a.get("badge_path"), a.get("badge_url")),
                    "badge_lock": badge(a.get("badge_path_lock"), a.get("badge_url_lock")),
                    "earned": earned.get(a.get("ra_id"))})
    got = [a for a in out if a["earned"]]
    return {"total": len(out), "earned": len(got),
            "points": sum(a["points"] for a in out), "earned_points": sum(a["points"] for a in got),
            "updated": max(earned.values(), default=None), "items": out}
