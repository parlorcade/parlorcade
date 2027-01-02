# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Starting games, noticing when they end and why, what's being played, play time and trailers."""
import json, os, re, signal, threading, time
import urllib.parse, urllib.request

from . import achievements, common, conflicts, installs, launching, netplay, saves, states


def retroarch_started():
    """Epoch start time of the running RetroArch, or None."""
    p = retroarch_proc()
    return p and p[0]


def retroarch_proc():
    """(start time, argv, process id) of the running RetroArch, or None."""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/stat") as f:
                stat = f.read()
        except OSError:
            continue
        if "(retroarch)" not in stat and "(retroarch.bin)" not in stat:  # .bin: opened under an older Parlorcade
            continue
        ticks = int(stat.rsplit(")", 1)[1].split()[19])
        with open("/proc/stat") as f:
            btime = next(int(l.split()[1]) for l in f if l.startswith("btime"))
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = f.read().decode("utf-8", "replace").split("\0")
        except OSError:
            argv = []
        if argv[:2] == ["/bin/sh", launching.PROGRAM]:
            continue  # not RetroArch yet: the script that's about to run it
        return btime + ticks / os.sysconf("SC_CLK_TCK"), [a for a in argv if a], int(pid)
    return None


def loaded_core(pid):
    """File name of the emulator RetroArch has open, or None while it's only showing its menu."""
    m = re.search(r"/([^/\n]+_libretro\.so)$", common.read_text(f"/proc/{pid}/maps"), re.M)
    return m and m[1]


# ---- Now playing ---------------------------------------------------------
# While a game runs, tell RomM every 30 s (its activity entries expire after
# 90 s), and clear the entry when the game ends, so RomM and anything reading
# /api/activity (Home Assistant) can show what the TV is playing.

BEAT = 30


def playing_rom():
    """RomM id of the game RetroArch is running, or None."""
    p = retroarch_proc()
    if not p:
        return None
    started, argv, pid = p
    if any(a.startswith("--max-frames=") for a in argv):
        return None  # a system test (tools/systest.py), not someone playing
    # Opened by itself, it gets webOS's launch parameters there: {"@system_native_app": true, ...}
    content = argv[-1] if len(argv) > 1 and argv[-1].startswith("/") and not argv[-1].endswith(".so") else None
    # Loaded from RetroArch's own menu after it started: history has it first.
    # When it was first there already, RetroArch leaves the file as it is.
    top = (recent_items() or [{}])[0]
    try:
        opened = os.path.getmtime(HISTORY) >= started
    except OSError:
        opened = False
    if opened or (not content and os.path.basename(top.get("core_path") or "-") == loaded_core(pid)):
        content = top.get("path") or content
    if not content:
        return None
    with common.LOCK:
        games = installs.load_tracked()["games"]
    for rel, g in games.items():
        if g["entry"].get("path") == content or content.endswith("/" + rel):
            return g.get("rom_id")
    return None


HA_URL = os.path.join(common.BASE, "ha-webhook.url")
HA_EVERY = 300  # resend so HA recovers from a restart or a missed stop


def ha_notify(rom, token, started):
    """Tell a Home Assistant webhook what's playing (rom None: nothing)."""
    try:
        with open(HA_URL) as f:
            url = f.read().strip()
    except OSError:
        return
    body = {"playing": False}
    if rom:
        r = common.ROM_CACHE.get(rom)
        if r is None:
            code, r = common.api("GET", f"/api/roms/{rom}", token=token)
            if code != 200:
                return
            common.cache_rom(r, token)
        cover = r.get("path_cover_large") or r.get("path_cover_small")
        body = {"playing": True, "rom_id": rom, "title": r.get("name") or r.get("fs_name"),
                "platform": r.get("platform_display_name") or r.get("platform_slug"),
                "cover": common.SERVER + cover if cover else None,
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started))}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": common.UA})
    urllib.request.urlopen(req, timeout=10).close()


# ---- Play time -------------------------------------------------------------
# Sessions go to RomM's /api/play-sessions (which also sets "last played");
# play.json keeps the running session (so a service restart mid-game is one
# session), uploads still to send, and per-game totals for the app. A session
# keeps the account it was started under and is only ever sent to that one; the
# totals are the TV's, whoever played.

PLAY = os.path.join(common.BASE, "play.json")
MIN_SESSION = 15  # seconds; shorter launches are mistakes, not play
PLAY_LOCK = threading.Lock()


def load_play():
    def ok(p):
        cur, pending = p.get("current"), p.get("pending", [])
        return ((cur is None or {"rom_id", "start", "seen"} <= set(cur)) and isinstance(pending, list)
                and all(isinstance(s, dict) for s in pending) and common.dicts("totals")(p))
    p = common.load_notes(PLAY, ok)
    p.setdefault("current", None)
    p.setdefault("pending", [])
    p.setdefault("totals", {})
    return p


def save_play(p):
    common.save_notes(PLAY, p)


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def history():
    """To show. Without it, everything else on the page still works. Takes
    PLAY_LOCK itself, so never call it with that held: it would wait forever."""
    try:
        with PLAY_LOCK:
            return load_play()
    except OSError:
        return {"current": None, "pending": [], "totals": {}}


def last_used(game, p):
    """When a game on this TV was last played (p: history()), or installed if
    that was later; "" if neither is known. These dates sort as text."""
    rid, cur = game.get("rom_id"), p["current"]
    if cur and rid and cur["rom_id"] == rid:
        return iso(cur["seen"])
    return max((p["totals"].get(str(rid)) or {}).get("last") or "", game.get("installed") or "")


def play_tick(rom, now, owner):
    """Track the running session, begun under the account `owner`; close it when the game stops or changes.
    Returns the session start (epoch) of the game running now, or None."""
    with PLAY_LOCK:
        p = load_play()
        cur, dirty = p["current"], False
        if cur and (cur["rom_id"] != rom or now - cur["seen"] > 120):
            # Ended (or the service was down for a while: end it when last seen).
            end = cur["seen"] if cur["rom_id"] == rom or now - cur["seen"] > 120 else now
            end = max(end, cur["seen"])
            if end - cur["start"] >= MIN_SESSION:
                p["pending"].append({"owner": cur.get("owner"), "rom_id": cur["rom_id"], "start_time": iso(cur["start"]),
                                     "end_time": iso(end),
                                     "duration_ms": int((end - cur["start"]) * 1000)})
                tot = p["totals"].setdefault(str(cur["rom_id"]), {"ms": 0, "count": 0})
                tot["ms"] += int((end - cur["start"]) * 1000)
                tot["count"] += 1
                tot["last"] = iso(end)
                secs = int(end - cur["start"])
                common.log(f"played rom {cur['rom_id']} for {secs // 60} min {secs % 60} s")
            cur, dirty = None, True
        if rom and not cur:
            cur, dirty = {"owner": owner, "rom_id": rom, "start": now, "seen": now}, True
        elif cur and now - cur["seen"] >= 60:  # don't write every 5 s
            cur["seen"], dirty = now, True
        if dirty:
            p["current"] = cur
            save_play(p)
        return cur["start"] if cur else None


def renamed(old, new):
    """RomM said which account a pairing is for. The caller holds PLAY_LOCK."""
    p = load_play()
    for s in p["pending"] + [p["current"] or {}]:
        if s.get("owner") == old:
            s["owner"] = new
    save_play(p)


def play_upload(token, dev, owner):
    """Send this account's sessions. Another's wait until it's paired again."""
    with PLAY_LOCK:
        pending = [s for s in load_play()["pending"] if s.get("owner") == owner][:100]
    if not pending:
        return
    code, r = common.api("POST", "/api/play-sessions",
                         {"device_id": dev, "sessions": [{k: v for k, v in s.items() if k != "owner"} for s in pending]},
                         token=token)
    if not 200 <= code < 300:
        raise RuntimeError(f"play sessions: {code} {r}")
    with PLAY_LOCK:
        p = load_play()
        p["pending"] = [s for s in p["pending"] if s not in pending]  # not a count: another server's list may be in by now
        save_play(p)


def now_playing_loop():
    """Every 5 s: what's playing? Tell HA on a change (and every HA_EVERY s),
    and RomM every BEAT s while a game runs."""
    last = started = None
    beat_at = ha_at = up_at = 0
    ha_ok, ha_err, up_err, tick_err, current = None, None, None, None, None
    while True:
        try:
            st = common.load_state()
            tok, dev = st.get("access_token"), st.get("device_id")
            rom = playing_rom() if tok else None
            now = time.time()
            if rom != last:
                last, ha_at, beat_at = rom, 0, 0
            try:
                started, tick_err = play_tick(rom, now, common.owner(st)) or now, None
            except OSError as e:
                if str(e) != tick_err:
                    common.log(f"play time: {e}")
                started, tick_err = now, str(e)
            if now - ha_at > (HA_EVERY if ha_ok == rom else 30):
                ha_at = now
                try:
                    ha_notify(rom, tok, started)
                    ha_ok, ha_err = rom, None
                except Exception as e:
                    ha_ok = "failed"
                    if str(e) != ha_err:
                        common.log(f"home assistant: {e}")
                    ha_err = str(e)
            if tok and "roms.user.write" in (st.get("scopes") or []):
                if now - up_at > 60 or (up_err is None and rom is None and now - up_at > 5):
                    up_at = now
                    try:
                        play_upload(tok, dev, common.owner(st))
                        up_err = None
                    except Exception as e:
                        if str(e) != up_err:
                            common.log(f"play time: {e}")
                        up_err = str(e)
                if rom and now - beat_at > BEAT:
                    beat_at = now
                    code, r = common.api("POST", "/api/activity/heartbeat",
                                         {"rom_id": rom, "device_id": dev}, token=tok)
                    if rom != current and 200 <= code < 300:
                        common.log(f"now playing: {r.get('rom_name')} ({r.get('platform_name')})")
                    current = rom if 200 <= code < 300 else None
                elif not rom and current:
                    common.api("DELETE", "/api/activity/heartbeat?" +
                               urllib.parse.urlencode({"device_id": dev}), token=tok)
                    common.log("now playing: nothing")
                    current = None
        except Exception as e:  # never let this take the service down
            common.log(f"now playing: {e}")
        time.sleep(5)


def launch_game(path, core, net=None, ask=False):
    """net: more arguments for RetroArch. ask: raise conflicts.Undecided or
    states.OtherBuild if the owner has to choose something first."""
    game = os.path.splitext(os.path.basename(path))[0]
    # webOS only brings a RetroArch that's open to the front, so ask it to quit
    # first (SIGTERM lets it write save RAM), then start it on the game.
    for _ in range(10):
        if not retroarch_started():
            break
        try:
            os.kill(retroarch_proc()[2], signal.SIGTERM)
        except (ProcessLookupError, TypeError):  # it just closed
            pass
        time.sleep(0.5)
    if not retroarch_started():
        achievements.read_unlocks()  # the last game's, before its log is replaced
        if saves.fetch_saves(game) and ask and (q := conflicts.questions(game, os.path.basename(core))):
            raise conflicts.Undecided(q[0])
        if ask and (q := states.question(game, os.path.basename(core))):
            raise states.OtherBuild(q)
    core = os.path.join(common.RA, "cores", os.path.basename(core))
    if not os.path.isfile(core):
        raise RuntimeError("The emulator for this game isn't on the TV.")
    with common.as_retroarch():
        if os.path.exists(common.RA_LOG):  # its own log of this launch says why a game didn't start
            os.remove(common.RA_LOG)
    if not launching.start((net or []) + ["-v", "--log-file=" + common.RA_LOG, "-L", core, path]):
        netplay._net_started["at"] = 0
        netplay.netplay_restore()
        raise RuntimeError(didnt_open())
    LAUNCH_ERROR["error"] = None
    watch_return(game)
    return True


_return_watch = threading.Lock()
LAUNCH_ERROR = {"error": None}  # why the last game didn't start, until the app has shown it
QUICK_EXIT = 60  # seconds; a game that ends sooner with errors in the log didn't start


def launch_problem(ran, game):
    """Why a game that ended after `ran` seconds didn't start, from RetroArch's
    log of the launch, in words for the TV; None if it looks like it played."""
    if ran > QUICK_EXIT:
        return None
    try:
        with open(common.RA_LOG, errors="replace") as f:
            lines = f.read().splitlines()[-2000:]
    except OSError:
        lines = []
    if any("Content ran for a total of" in l for l in lines):
        return None  # the game loaded and ran; RetroArch only says this after it did
    noise = ("OPTIONAL", "GET_VARIABLE", "[webdav]", "[CloudSync]", "haptic")  # harmless
    bad = [l.strip() for l in lines if ("ERROR" in l or "NOT FOUND" in l.upper()
           or "required files are missing" in l.lower()) and not any(n in l for n in noise)]
    if not bad and ran > 10:
        return None  # a short game, quit on purpose
    text = " ".join(bad).lower()
    if any(k in text for k in ("not found", "bios", "firmware", "required files", "system file")):
        why = "A BIOS file the emulator needs is missing. Add it to RomM's firmware for this system."
    elif "failed to open libretro core" in text or "dlopen" in text:
        why = "The emulator itself couldn't be loaded."
    elif "content" in text:
        why = "The emulator couldn't open the game's files."
    elif bad:
        why = "The emulator stopped with an error."
    else:
        why = "The emulator closed right away without saying why. It may have crashed."
    detail = []
    for l in bad[-3:]:
        l = re.sub(r"^\[[^\]]*\]\s*(\[[^\]]*\]\s*)?", "", l)  # drop "[libretro ERROR] [Core]"
        detail.append(l[:200])
    return {"game": game, "why": why, "detail": detail, "at": int(time.time())}


def didnt_open(null="/dev/null"):
    """webOS opens no app of this kind, on any launch, while /dev/null is an
    ordinary file. It makes the real one again each time the TV starts."""
    if os.path.isfile(null) or not os.path.exists(null):
        return "webOS can't open RetroArch right now: something on the TV replaced /dev/null. Restart the TV to fix it."
    return "RetroArch didn't open."


def watch_return(game=None):
    """Reopen Parlorcade when a game started from it ends.

    webOS shows the home screen when RetroArch exits. The service checks
    every 0.3 s and reopens the app, but only if nothing else took the
    foreground (RetroArch closed in the background behind YouTube, say)."""
    if not _return_watch.acquire(blocking=False):
        return  # already watching this RetroArch

    mine = netplay._net_started["at"]

    def run():
        try:
            deadline = time.time() + 30
            while not retroarch_started():  # wait for it to come up
                if time.time() > deadline:
                    netplay.netplay_restore()
                    LAUNCH_ERROR["error"] = {"game": game, "why": didnt_open(), "detail": [],
                                             "at": int(time.time())}
                    return
                time.sleep(0.3)
            t0, rom = time.time(), playing_rom()
            while retroarch_started():
                time.sleep(0.3)
            if netplay._net_started["at"] == mine:  # not closed for another online game
                netplay._net_started["at"] = 0
            netplay.netplay_restore()
            achievements.read_unlocks(rom)
            if game:
                problem = launch_problem(time.time() - t0, game)
                if problem:
                    LAUNCH_ERROR["error"] = problem
                    common.log(f"{game} didn't start: {problem['why']} {' | '.join(problem['detail'])}")
            fg = common.luna("luna://com.webos.applicationManager/getForegroundAppInfo", {}).get("appId", "")
            if fg and fg not in ("com.webos.app.home", "com.webos.app.homeboard",
                                 "com.webos.app.launcher", "com.retroarch.webos"):
                common.log(f"game ended; {fg} is in front, not reopening the app")
                return
            common.luna("luna://com.webos.applicationManager/launch", {"id": common.APP_ID})
            common.log("game ended; reopened Parlorcade")
        except Exception as e:
            common.log(f"return watch failed: {e}")
        finally:
            _return_watch.release()
    threading.Thread(target=run, daemon=True).start()


# ---- Trailers ----------------------------------------------------------------
# RomM has a YouTube id per game (IGDB). The TV's YouTube app plays it; when
# that app is closed (not just sent to the background with Home), reopen Parlorcade.

YOUTUBE_APP = "youtube.leanback.v4"  # LG's store and Homebrew Channel's YouTube AdFree both use it
_trailer_watch = threading.Lock()


def app_running(app_id):
    r = common.luna("luna://com.webos.applicationManager/running", {})
    return any(a.get("id") == app_id for a in r.get("running", []))


def play_trailer(video_id):
    r = common.luna("luna://com.webos.applicationManager/launch",
                    {"id": YOUTUBE_APP, "params": {"contentTarget": f"v={video_id}"}})
    if not r.get("returnValue"):
        there = common.luna("luna://com.webos.applicationManager/getAppInfo", {"id": YOUTUBE_APP})
        if there.get("returnValue") is False:
            return "Trailers play in the YouTube app, which isn't on this TV. Install it from LG's app store or Homebrew Channel, then try again."
        common.log(f"YouTube didn't open: {r.get('errorText') or 'no answer'}")
        return "The YouTube app didn't open. Try again, or open it from the TV's home screen first."
    if not _trailer_watch.acquire(blocking=False):
        return

    def run():
        try:
            deadline = time.time() + 20
            while not app_running(YOUTUBE_APP):
                if time.time() > deadline:
                    return
                time.sleep(0.5)
            while app_running(YOUTUBE_APP):
                time.sleep(1)
            fg = common.luna("luna://com.webos.applicationManager/getForegroundAppInfo", {}).get("appId", "")
            if fg in ("", "com.webos.app.home", "com.webos.app.homeboard", "com.webos.app.launcher"):
                common.luna("luna://com.webos.applicationManager/launch", {"id": common.APP_ID})
                common.log("trailer closed; reopened Parlorcade")
        except Exception as e:
            common.log(f"trailer watch failed: {e}")
        finally:
            _trailer_watch.release()
    threading.Thread(target=run, daemon=True).start()


HISTORY = os.path.join(common.PLAYLISTS, "builtin", "content_history.lpl")


def recent_items():
    """RetroArch's history playlist, most recent first."""
    try:
        with open(HISTORY) as f:
            return json.load(f).get("items", [])
    except (OSError, ValueError):
        return []


def recent_paths():
    return [i.get("path", "") for i in recent_items()]
