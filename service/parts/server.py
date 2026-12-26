# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The RomM server: checking its address, switching to another, and pairing the TV with it."""
import hashlib, json, os, re, socket, threading, time
import urllib.error, urllib.request

from . import achievements, aside, common, emulators, firmware, netplay, playing, removal, saves


def tv_name():
    return common.load_config().get("name") or os.environ.get("PARLORCADE_NAME") or common.system_name()


def romm_version(v):
    """(major, minor) of a RomM version string, None for dev builds."""
    m = re.match(r"v?(\d+)\.(\d+)", str(v or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def check_server(raw):
    """(url, info, error) for an address typed on the TV: adds https:// (or
    http:// when nothing answers there), follows redirects, and checks the
    heartbeat is RomM's and new enough. A certificate the TV doesn't trust is
    an error, never a reason to go without. info["open"] says the address
    isn't encrypted, which the owner is asked about before it's used."""
    raw = " ".join(str(raw or "").split()).rstrip("/")
    if not raw:
        return None, None, "Type your RomM server's address."
    raw = re.sub(r"/(api|pair|login)(/.*)?$", "", raw)
    typed = bool(re.match(r"^https?://", raw, re.I))
    tries = [raw] if typed else ["https://" + raw, "http://" + raw]
    err = None
    for base in tries:
        shown = base if typed else raw  # name what was typed, not the last scheme tried
        req = urllib.request.Request(base + "/api/heartbeat", headers={"User-Agent": common.UA})
        try:
            resp = urllib.request.urlopen(req, timeout=10)
            final = resp.geturl()
            body = json.loads(resp.read(1 << 20) or b"null")
        except urllib.error.HTTPError as e:
            err = err or f"{shown} answered {e.code}: it doesn't look like a RomM server."
            continue
        except urllib.error.URLError as e:
            r = str(getattr(e, "reason", e))
            if "CERTIFICATE" in r.upper():
                err = err or (f"The TV doesn't trust {shown}'s certificate. Use one from a public "
                              "authority (Let's Encrypt works), or type an http:// address on your home network.")
                break
            elif "SSL" in r.upper():
                err = err or f"{shown} doesn't answer over https. Try http://{re.sub(r'^https?://', '', raw)}"
            else:
                err = err or f"Couldn't reach {shown}. Check the address, and that the TV is on a network that can reach it."
            continue
        except (ValueError, OSError) as e:
            err = err or f"{shown} answered, but not like a RomM server."
            continue
        system = body.get("SYSTEM") if isinstance(body, dict) else None
        if not isinstance(system, dict) or "VERSION" not in system:
            err = err or f"{shown} answered, but it isn't a RomM server."
            continue
        url = final[: -len("/api/heartbeat")] if final.endswith("/api/heartbeat") else base
        ver = romm_version(system["VERSION"])
        if ver and ver < common.MIN_ROMM:
            return None, None, (f"That's RomM {system['VERSION']}. This app needs RomM "
                                f"{common.MIN_ROMM[0]}.{common.MIN_ROMM[1]} or newer for device pairing.")
        info = {"version": system["VERSION"], "open": not url.lower().startswith("https://"),
                "installs": bool((body.get("DEVICE_INSTALL") or {}).get("ENABLED", True))}
        return url.rstrip("/"), info, None
    return None, None, err


# What belongs to one server: kept per server, so switching back restores it.
SERVER_FILES = ("state.json", "installed.json", "ra-index.json", "play.json")


def server_key(url):
    """A folder name for a server: readable, and different for every address."""
    name = re.sub(r"[^A-Za-z0-9.-]+", "_", re.sub(r"^https?://", "", url or "none"))[:60]
    return name + "-" + hashlib.sha256((url or "").encode()).hexdigest()[:10]


def switch_server(url):
    """Point the service at another RomM: put this server's pairing, installed
    list, play time and achievement index aside, bring back the new one's if it had any.
    Games on the drive and saves stay where they are."""
    if url == common.SERVER:
        return
    with common.INSTALLING, common.LOCK, playing.PLAY_LOCK:
        # Only once RetroArch is connected: until then the record isn't ours.
        if common.SERVER and common.took_over() and not common.PREVIEW:
            aside.forget_unowned()  # first: if it can't, nothing has been switched
        old = os.path.join(common.BASE, "servers", server_key(common.SERVER))
        new = os.path.join(common.BASE, "servers", server_key(url))
        os.makedirs(old, exist_ok=True)
        for name in SERVER_FILES:
            src = os.path.join(common.BASE, name)
            if os.path.exists(src):
                os.replace(src, os.path.join(old, name))
            back = os.path.join(new, name)
            if os.path.exists(back):
                os.replace(back, src)
        cfg = common.load_config()
        cfg["server"] = url
        common.save_config(cfg)
        common.SERVER = url
        PAIRING.clear()
        common.ROM_CACHE.clear()
        common.ENDED.clear()
        achievements.RA_GAMES.clear()
        emulators.SERVER_SLUGS.update(at=0.0, slugs=set())
        firmware._firmware_done.clear()
        netplay._crc_cache.clear()
    common.log(f"server is now {url}")


def device_identifier():
    # Stable per-TV id: the primary MAC address.
    name = socket.gethostname()
    for iface in ("wlan0", "eth0"):
        try:
            with open(f"/sys/class/net/{iface}/address") as f:
                name = f.read().strip().replace(":", "")
                break
        except OSError:
            pass
    # A preview is a device of its own, next to the real app's.
    return "webos-" + name + ("-preview" if common.PREVIEW else "")


def pair_init(server=None):
    code, r = common.api("POST", "/api/auth/device/init", {
        "client_device_identifier": device_identifier(),
        "name": tv_name() + (" (preview)" if common.PREVIEW else ""),
        "client": "parlorcade",
        "platform": "webos",
        "client_version": common.VERSION,
        "requested_scopes": common.SCOPES,
    }, server=server)
    if not 200 <= code < 300:
        raise RuntimeError(f"init failed: {code} {r}")
    return r


def account_of(token):
    """(which account a token is for, its name). The first is None if RomM doesn't
    say both its number and when it was made: a server that's set up anew counts
    from 1 again."""
    try:
        code, me = common.api("GET", "/api/users/me", token=token)
    except (OSError, ValueError):
        return None, None
    if code != 200 or not isinstance(me, dict):
        return None, None
    number, made, name = me.get("id"), me.get("created_at"), me.get("username")
    known = type(number) is int and isinstance(made, str) and made.strip()
    return f"{number} {made}" if known else None, name[:60] if isinstance(name, str) else None


_learn = {"at": 0.0}


def learn_account():
    """RomM may not have said which account a pairing is for, or an older
    version of this didn't ask: ask now and then, or pairing the same account
    again would look like another one."""
    finish_learning()
    st = common.load_state()
    if common.PREVIEW or not st.get("access_token") or st.get("account") or time.monotonic() < _learn["at"]:
        return
    _learn["at"] = time.monotonic() + 600
    account, name = account_of(st["access_token"])
    if not account:
        return
    with common.LOCK, playing.PLAY_LOCK:
        now = common.load_state()
        if now.get("access_token") != st["access_token"]:
            return  # paired anew meanwhile
        common.save_state(dict(now, account=account, account_name=name, was=common.owner(now)))
    finish_learning()


def finish_learning():
    """Rename what's kept under the pairing's name to its account's. `was` stays
    in state.json until all of it is, so this can be cut short and done again."""
    with common.LOCK, playing.PLAY_LOCK:
        st = common.load_state()
        if not st.get("was"):
            return
        aside.renamed(st["server"], st["was"], st["account"], st.get("account_name"))
        playing.renamed(st["was"], st["account"])
        common.save_state({k: v for k, v in st.items() if k != "was"})


def save_pairing(state):
    """Store a new pairing. Unless it's surely the account this TV had before,
    RetroArch's record of the last sync mustn't be used with it: a different save
    there would replace the TV's. Without RetroArch connected, it isn't ours."""
    finish_learning()  # by the pairing that goes
    same = state["account"] and state["account"] == common.load_state().get("account")
    if not same and common.took_over() and not common.PREVIEW:
        aside.forget_unowned()  # if it can't, the TV isn't paired
    common.save_state(state)


def pair_wait(r, server, wanted=lambda: True):
    """Poll until the code is approved; store the token. Raises on expiry or
    denial, and when it isn't wanted any more (another server, a newer code)."""
    deadline = time.time() + r["expires_in"]
    interval = max(int(r.get("interval", 5)), 2)
    while time.time() < deadline:
        time.sleep(interval)
        if not wanted():
            raise RuntimeError("pairing was given up")
        code, t = common.api("POST", "/api/auth/device/token", {"device_code": r["device_code"]}, server=server)
        if 200 <= code < 300:
            token = common.Token(t["access_token"], server)
            account, name = account_of(token)
            try:
                with common.LOCK:
                    if not wanted() or common.SERVER != server:  # approved just as the TV was switched away
                        raise RuntimeError("pairing was given up")
                    save_pairing({"access_token": t["access_token"], "device_id": t["device_id"], "account": account,
                                  "account_name": name, "scopes": t["scopes"], "expires_at": t["expires_at"], "server": server})
            except Exception:  # don't leave a device behind
                common.api("DELETE", f"/api/devices/{t['device_id']}", token=token)
                raise
            # RomM only sends installs to devices that declare this capability.
            if not common.PREVIEW:
                common.api("PUT", f"/api/devices/{t['device_id']}",
                           {"capabilities": {"remote_install": True}}, token=token)
            common.WAKE.set()
            return t
        detail = str(t)
        if "slow_down" in detail:
            interval += 5
        elif "pending" not in detail and "authorization" not in detail:
            raise RuntimeError(f"pairing stopped: {code} {detail}")
    raise RuntimeError("pairing code expired")


PAIRING = {}  # the pairing under way, for the app: user_code, url, expires_at, error; id tells it from others
_pair_lock = threading.Lock()


def pair_start():
    with _pair_lock:
        if common.load_state().get("access_token") and not common.signed_out():
            return
        if PAIRING.get("user_code") and time.time() < PAIRING["expires_at"] and not PAIRING.get("error"):
            return
        server, me = common.SERVER, object()
        r = pair_init(server)
        PAIRING.clear()
        PAIRING.update(id=me, user_code=r["user_code"], url=server + r["verification_path_complete"],
                       expires_at=time.time() + r["expires_in"])

    def wait():
        mine = lambda: PAIRING.get("id") is me
        try:
            t = pair_wait(r, server, mine)
            common.log(f"paired from the app: device {t['device_id']}")
            if mine():
                PAIRING.clear()
        except Exception as e:
            if mine():
                PAIRING["error"] = str(e)
    threading.Thread(target=wait, daemon=True).start()


def pairings():
    """This TV's pairing with the server in use, and with ones it was switched away from."""
    d, out = os.path.join(common.BASE, "servers"), {}
    for p in [common.STATE] + ([os.path.join(d, n, "state.json") for n in sorted(os.listdir(d))] if os.path.isdir(d) else []):
        try:
            with open(p) as f:
                s = json.load(f)
        except (OSError, ValueError):
            continue
        if s.get("access_token") and s.get("device_id") and s.get("server"):
            out[s["server"]] = s
    return list(out.values())


def unpair():
    """Take this TV out of the devices of every RomM it's paired with, which
    also ends its tokens there. RomM keeps the play history and saves."""
    for st in pairings():
        try:
            code, _ = common.api("DELETE", f"/api/devices/{st['device_id']}",
                                 token=common.Token(st["access_token"], st["server"]))
        except Exception as e:  # server unreachable
            code = e
        if code not in (200, 204, 401, 404):
            host = re.sub(r"^https?://", "", st["server"])
            common.log(f"removal: RomM at {host} didn't remove the device: {code}")
            removal.REMOVE_JOB["notes"].append(f"RomM at {host} couldn't be told, so this TV is still in its list of devices. Delete it there.")
