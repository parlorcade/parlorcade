# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Online play: the lobby, the home network, hosting and joining."""
import json, os, re, struct, sys, time
import urllib.parse, urllib.request

from . import aside, common, drives, emulators, installs, playing, retroarch, server

# RomM's /api/netplay rooms belong to its in-browser player, so TV netplay uses
# RetroArch's own netplay and the public libretro lobby. Rooms are matched to
# the RomM library by content CRC (/api/roms/by-hash), the same check
# RetroArch makes. Netplay settings go in an --appendconfig file; RetroArch may
# save them into retroarch.cfg on exit, so the old values are put back after.

LOBBY = "http://lobby.libretro.com/list/"
NET_CFG = os.path.join(common.RA, "parlorcade-netplay.cfg")
NET_RESTORE = os.path.join(common.BASE, "netplay-restore.json")
CORE_NAMES = os.path.join(common.BASE, "core_names.json")
# RetroArch brings newer copies of these than the TV has, and some emulators need them.
RA_LIBS = [os.path.join(common.APP, "lib", n) for n in ("libatomic.so.1", "libstdc++.so.6")]
NET_KEYS = ("netplay_nickname", "netplay_password", "netplay_use_mitm_server",
            "netplay_mitm_server", "netplay_custom_mitm_server", "netplay_public_announce", "cheevos_enable")
RELAY = "nyc"  # libretro relay region
RELAY_FALLBACK = "us-east1.relay.retroarch.com|55435"


def relay_address():
    """The relay as "host|port". RetroArch on the TV can't do this lookup
    itself ("Failed to get tunnel information", then direct mode, which isn't
    reachable from outside), so the service does it and names the relay."""
    try:
        req = urllib.request.Request(f"http://lobby.libretro.com/tunnel?name={RELAY}",
                                     headers={"User-Agent": common.UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            kv = dict(l.split("=", 1) for l in r.read().decode().split() if "=" in l)
        if kv.get("status") == "OK":
            return f"{kv['tunnel_addr']}|{kv['tunnel_port']}"
    except Exception as e:
        common.log(f"netplay: relay lookup failed ({e}); using {RELAY_FALLBACK}")
    return RELAY_FALLBACK


_lobby = {"at": 0, "rooms": []}
_net_started = {"at": 0}  # a netplay launch in progress: don't restore under it
_crc_cache = {}


def nickname():
    return server.tv_name()


def core_names():
    """{core .so: (library name, version)} for installed cores, cached by mtime.
    Read in a child process: loading 30 cores into the service would bloat it."""
    import glob, subprocess
    cores = sorted(glob.glob(os.path.join(common.RA, "cores", "*_libretro.so")))
    key = [[os.path.basename(c), int(os.path.getmtime(c))] for c in cores + [p for p in RA_LIBS if os.path.exists(p)]]
    try:
        with open(CORE_NAMES) as f:
            cached = json.load(f)
        if cached.get("key") == key:
            return {k: tuple(v) for k, v in cached["names"].items()}
    except (OSError, ValueError):
        pass
    names = {}
    for c in cores:
        so = os.path.basename(c)
        r = subprocess.run([common.python_exe(), common.SCRIPT, "corename", c],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        try:
            names[so] = tuple(json.loads(r.stdout))
        except ValueError:
            common.log(f"netplay: no name from {so}: {(r.stderr.strip().splitlines() or ['no reason given'])[-1]}")
    with open(CORE_NAMES, "w") as f:
        json.dump({"key": key, "names": names}, f)
    return names


def core_loads(path):
    """Does webOS load this emulator? That needs every library it was built for."""
    import subprocess
    try:
        r = subprocess.run([common.python_exe(), common.SCRIPT, "corename", path],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
        return len(json.loads(r.stdout)) == 2
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


NOBODY = 65534


def drop_root():
    """Become a user with no rights, for good."""
    if os.geteuid() == 0:
        os.setgroups([])
        os.setgid(NOBODY)
        os.setuid(NOBODY)


def cmd_corename():
    """Print an emulator's name and version. Loading it runs its code, which
    RetroArch only does in its sandbox, so never as root."""
    import ctypes

    class SystemInfo(ctypes.Structure):
        _fields_ = [("library_name", ctypes.c_char_p), ("library_version", ctypes.c_char_p),
                    ("valid_extensions", ctypes.c_char_p), ("need_fullpath", ctypes.c_bool),
                    ("block_extract", ctypes.c_bool)]
    si = SystemInfo()
    drop_root()  # before RetroArch's libraries too: any user on the TV can write to their folder
    for lib in RA_LIBS:
        if os.path.exists(lib):
            ctypes.CDLL(lib, mode=ctypes.RTLD_GLOBAL)  # the emulator then uses these, not the TV's
    ctypes.CDLL(sys.argv[2]).retro_get_system_info(ctypes.byref(si))
    print(json.dumps([si.library_name.decode(), si.library_version.decode()]))


def lobby_rooms():
    if time.time() - _lobby["at"] > 15:
        req = urllib.request.Request(LOBBY, headers={"User-Agent": common.UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            _lobby["rooms"] = [x["fields"] for x in json.load(r)]
        _lobby["at"] = time.time()
    return _lobby["rooms"]


def rom_by_crc(crc, token):
    hit = _crc_cache.get(crc)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    code, r = common.api("GET", "/api/roms/by-hash?" + urllib.parse.urlencode({"crc_hash": crc}),
                         token=token)
    rom = r if code == 200 and isinstance(r, dict) and r.get("id") else None
    _crc_cache[crc] = (time.time(), rom)
    if rom:
        common.cache_rom(rom, token)
    return rom


# RetroArch's LAN discovery (netplay_frontend.c): broadcast "RANQ", and every
# RetroArch hosting on the network answers with one fixed-size packet.
LAN_PACKET = struct.Struct("!4sIiI32s32s32s32s32s256s256s")


def lan_room(data, ip):
    """A LAN host's answer in the shape of a lobby room, or None."""
    if len(data) != LAN_PACKET.size:
        return None
    magic, crc, port, pw, *text = LAN_PACKET.unpack(data)
    if magic != b"RANS" or not 0 < port < 65536:
        return None
    nick, _, core, core_ver, ra_ver, content, _ = (
        "".join(c for c in t.split(b"\0")[0].decode("utf-8", "replace") if c.isprintable())
        for t in text)
    return {"id": f"lan:{ip}:{port}", "lan": True, "ip": ip, "port": port,
            # RetroArch's default name says nothing; the address does.
            "username": nick, "label": nick if nick not in ("", "Anonymous") else ip,
            "core_name": core, "core_version": core_ver, "retroarch_version": ra_ver,
            "game_name": content, "game_crc": f"{crc:08X}", "has_password": bool(pw & 1)}


def lan_rooms(wait=1.2):
    """RetroArch hosts on the home network. Asks twice: Wi-Fi drops broadcasts."""
    import socket
    me, found = local_ip(), {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind((me, 0))
        end, asks = time.monotonic() + wait, [0, wait / 3]
        start = time.monotonic()
        while time.monotonic() < end:
            if asks and time.monotonic() - start >= asks[0]:
                asks.pop(0)
                s.sendto(b"RANQ", ("255.255.255.255", NET_PORT))
            s.settimeout(0.1)
            try:
                data, (ip, _) = s.recvfrom(2048)
            except socket.timeout:
                continue
            room = lan_room(data, ip)
            if room and ip != me and len(found) < 50:
                found[room["id"]] = room
    except OSError as e:
        common.log(f"netplay: LAN search failed ({e})")
    finally:
        s.close()
    return list(found.values())


def without_doubles(lobby, lan):
    """A LAN host that also announced itself is in the lobby too, under the
    house's public address, which often can't be reached from inside it."""
    def key(r):
        return tuple(str(r.get(k) or "").upper() for k in
                     ("username", "game_crc", "core_name", "core_version", "retroarch_version", "port"))
    mine = {key(r) for r in lan}
    return [r for r in lobby if key(r) not in mine]


def netplay_rooms(token):
    """(games to join, home-network hosts that can't be joined and why)."""
    from concurrent.futures import ThreadPoolExecutor
    names = core_names()
    by_name = {}
    for so, (name, ver) in names.items():
        by_name.setdefault(name, (so, ver))
    with ThreadPoolExecutor(6) as pool:
        search = pool.submit(lan_rooms)
        try:
            lobby = lobby_rooms()
        except Exception as e:  # no internet: the home network still works
            lobby = []
            if not search.result():
                raise
            common.log(f"netplay: lobby: {e}")
        lan = search.result()
        rooms = [r for r in without_doubles(lobby, lan)
                 if r.get("core_name") in by_name and r.get("game_crc") not in ("", "00000000")
                 and r.get("connectable", True) and r.get("username") != nickname()]  # not our own
        rooms = lan + rooms
        roms = list(pool.map(lambda r: rom_by_crc(r["game_crc"].upper(), token)
                             if r["game_crc"] != "00000000" else None, rooms))
    with common.LOCK:
        t = installs.load_tracked()
    out, other = [], []
    for room, rom in zip(rooms, roms):
        lan_host = bool(room.get("lan"))
        if not rom or room["core_name"] not in by_name:
            if lan_host:  # say why, or a host in the same room just seems missing
                other.append({"host": room["label"], "game": room["game_name"],
                              "why": "core" if rom else "game", "core": room["core_name"]})
            continue
        so, ver = by_name[room["core_name"]]
        item = installs.slim_rom(rom, t)
        item.update(room={
            "id": room["id"], "host": room.get("label") or room.get("username") or "Anonymous",
            "country": room.get("country") or "", "game": room.get("game_name"),
            "core": room["core_name"], "core_so": so, "lan": lan_host,
            "same_version": (room.get("core_version") or "") == ver,
            "password": bool(room.get("has_password")), "relay": room.get("host_method") == 3,
            "mine": (room.get("username") or "") == nickname(),
            "retroarch": room.get("retroarch_version")})
        if lan_host:
            item["room"]["raw"] = {"ip": room["ip"], "port": room["port"], "game_crc": room["game_crc"]}
        out.append(item)
    out.sort(key=lambda x: (not x["room"]["lan"], not x["installed"], x["name"].lower()))
    return out, other


def netplay_restore():
    """Put retroarch.cfg's netplay settings back as they were before a netplay
    launch. Only while RetroArch is closed (it rewrites the file on exit)."""
    try:
        with open(NET_RESTORE) as f:
            old = json.load(f)
    except (OSError, ValueError):
        return
    # Switching games ends the old RetroArch while the new one starts; that
    # exit must not take away the settings the new launch just wrote.
    if playing.retroarch_started() or time.time() - _net_started["at"] < 30:
        return
    with open(common.RA_CFG) as f:
        lines = f.readlines()
    seen = set()
    for i, line in enumerate(lines):
        k = line.partition(" = ")[0]
        if k in NET_KEYS:
            seen.add(k)
            if k in old:
                lines[i] = f"{k} = {old[k]}\n"
            else:
                lines[i] = ""
    retroarch.write_ra_cfg(lines)
    os.remove(NET_RESTORE)
    try:
        os.remove(NET_CFG)
    except OSError:
        pass
    common.log("netplay: settings restored")


def local_ip():
    """The TV's address on the home network (no packet is sent)."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


NET_PORT = 55435  # RetroArch's netplay port


def parse_address(text):
    """"10.0.0.50", "10.0.0.50:55435" or "handheld.lan" -> (host, port), or
    None. The host goes to RetroArch's -C, so only name characters."""
    text = (text or "").strip()
    host, sep, port = text.rpartition(":") if text.count(":") == 1 else (text, "", "")
    if not sep:
        host, port = text, str(NET_PORT)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host) or not port.isdigit():
        return None
    port = int(port)
    return (host, port) if 0 < port < 65536 else None


def netplay_launch(rom_id, token, mode, room=None, password="", home=False, address=None):
    held = aside.held() or drives.tools_moving()
    if held:
        raise RuntimeError(held)
    with common.LOCK:
        t = installs.load_tracked()
    rel = next((k for k, g in t["games"].items() if g.get("rom_id") == rom_id), None)
    if not rel:
        raise RuntimeError("install the game first")
    g = t["games"][rel]
    rom = common.ROM_CACHE.get(rom_id) or {"name": g["entry"].get("label")}
    path = drives.game_path(rel, g)
    if not path:
        raise drives.StorageMissing("The USB drive this game is on isn't plugged in.")
    slug = next((sl for sl, (n, _) in emulators.CORES.items() if n == g["playlist"]), None)
    core = room["core_so"] if room else (emulators.CORES[slug][1] if slug else None)
    if not core:
        raise RuntimeError("no core for this system")
    settings = {"netplay_nickname": nickname(), "netplay_password": password}
    if mode == "host" and home:
        # Home network: RetroArch listens on the TV itself, so devices on the
        # same network find it with a LAN search or join by address. Not
        # announced: nobody outside can reach it anyway.
        settings.update(netplay_use_mitm_server="false", netplay_public_announce="false")
    elif mode == "host":
        # Through libretro's relay: no port forwarding, and listed in the lobby.
        settings.update(netplay_use_mitm_server="true", netplay_mitm_server="custom",
                        netplay_custom_mitm_server=relay_address(),
                        netplay_public_announce="true")
    else:
        # RetroArch 1.22.2 crashes as a guest when its game state, which has
        # the achievements in it, isn't the same size as the host's. Fixed in
        # its source, not in a release yet (netplay_process_savestate1).
        settings["cheevos_enable"] = "false"
    _net_started["at"] = time.time()
    if not os.path.exists(NET_RESTORE):  # keep the first snapshot if one is pending
        with open(NET_RESTORE, "w") as f:
            json.dump(retroarch.cfg_read(NET_KEYS), f)
    with common.as_retroarch(), common.fresh(NET_CFG) as f:
        for k, v in settings.items():
            f.write(f'{k} = "{retroarch.cfg_value(v)}"\n')
    net = ["--appendconfig=" + NET_CFG]
    if mode == "host":
        net.append("-H")
    if mode == "join" and address:
        net += ["-C", address[0], f"--port={address[1]}"]
    elif mode == "join":
        r = room["raw"]
        if r.get("host_method") == 3 and r.get("mitm_session"):
            net += ["-C", str(r["mitm_ip"]), f"--port={r['mitm_port']}", f"--mitm-session={r['mitm_session']}"]
        else:
            net += ["-C", str(r["ip"]), f"--port={r['port']}"]
    common.log(f"netplay: {mode} {rom.get('name')}" + (f" with {room['host']}" if room else "")
               + (f" at {address[0]}:{address[1]}" if address else "")
               + (" on the home network" if home else ""))
    return playing.launch_game(path, core, net)
