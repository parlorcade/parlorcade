# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Which emulator (libretro core) plays which RomM system, and downloading them."""
import json, os, re, time, zlib
import urllib.request

from . import common, conflicts, firmware, installs, netplay, states

# RomM platform slug -> (RetroArch playlist name, libretro core file).
# Playlist names are RetroArch's database names, so its thumbnail updater
# matches them. Where the cores come from is in BUILDS.
CORES = {
    "nes": ("Nintendo - Nintendo Entertainment System", "fceumm_libretro.so"),
    "fds": ("Nintendo - Family Computer Disk System", "fceumm_libretro.so"),
    "snes": ("Nintendo - Super Nintendo Entertainment System", "snes9x_libretro.so"),
    "gb": ("Nintendo - Game Boy", "gambatte_libretro.so"),
    "gbc": ("Nintendo - Game Boy Color", "gambatte_libretro.so"),
    "gba": ("Nintendo - Game Boy Advance", "mgba_libretro.so"),
    "n64": ("Nintendo - Nintendo 64", "mupen64plus_next_gles3_libretro.so"),
    "nds": ("Nintendo - Nintendo DS", "melonds_libretro.so"),
    "virtualboy": ("Nintendo - Virtual Boy", "mednafen_vb_libretro.so"),
    "genesis": ("Sega - Mega Drive - Genesis", "genesis_plus_gx_libretro.so"),
    "sms": ("Sega - Master System - Mark III", "genesis_plus_gx_libretro.so"),
    "gamegear": ("Sega - Game Gear", "genesis_plus_gx_libretro.so"),
    "segacd": ("Sega - Mega-CD - Sega CD", "genesis_plus_gx_libretro.so"),
    "sega32": ("Sega - 32X", "picodrive_libretro.so"),
    "saturn": ("Sega - Saturn", "yabasanshiro_libretro.so"),
    "psx": ("Sony - PlayStation", "pcsx_rearmed_libretro.so"),
    "arcade": ("FBNeo - Arcade Games", "fbneo_libretro.so"),
    "atari2600": ("Atari - 2600", "stella_libretro.so"),
    "atari5200": ("Atari - 5200", "a5200_libretro.so"),
    "atari7800": ("Atari - 7800", "prosystem_libretro.so"),
    "jaguar": ("Atari - Jaguar", "virtualjaguar_libretro.so"),
    "lynx": ("Atari - Lynx", "handy_libretro.so"),
    "colecovision": ("Coleco - ColecoVision", "gearcoleco_libretro.so"),
    "c64": ("Commodore - 64", "vice_x64_libretro.so"),
    "amiga": ("Commodore - Amiga", "puae_libretro.so"),
    "acpc": ("Amstrad - CPC", "cap32_libretro.so"),
    "zxs": ("Sinclair - ZX Spectrum", "fuse_libretro.so"),
    "dos": ("DOS", "dosbox_pure_libretro.so"),
    "3do": ("The 3DO Company - 3DO", "opera_libretro.so"),
    "tg16": ("NEC - PC Engine - TurboGrafx 16", "mednafen_pce_fast_libretro.so"),
    "turbografx-cd": ("NEC - PC Engine CD - TurboGrafx-CD", "mednafen_pce_fast_libretro.so"),
    "supergrafx": ("NEC - PC Engine SuperGrafx", "mednafen_supergrafx_libretro.so"),
    "pc-fx": ("NEC - PC-FX", "mednafen_pcfx_libretro.so"),
    "neo-geo-pocket": ("SNK - Neo Geo Pocket", "mednafen_ngp_libretro.so"),
    "neo-geo-pocket-color": ("SNK - Neo Geo Pocket Color", "mednafen_ngp_libretro.so"),
    "wonderswan": ("Bandai - WonderSwan", "mednafen_wswan_libretro.so"),
    "wonderswan-color": ("Bandai - WonderSwan Color", "mednafen_wswan_libretro.so"),
    # Every other RomM system with a core on the mirror that runs on a 32-bit
    # ARM TV. Not all are tested; see
    # docs/tested-tvs.md. Systems sharing a playlist must share its core.
    "famicom": ("Nintendo - Nintendo Entertainment System", "fceumm_libretro.so"),
    "sfam": ("Nintendo - Super Nintendo Entertainment System", "snes9x_libretro.so"),
    "satellaview": ("Nintendo - Satellaview", "snes9x_libretro.so"),
    "sufami-turbo": ("Nintendo - Sufami Turbo", "snes9x_libretro.so"),
    "pokemon-mini": ("Nintendo - Pokemon Mini", "pokemini_libretro.so"),
    "g-and-w": ("Handheld Electronic Game", "gw_libretro.so"),
    "psp": ("Sony - PlayStation Portable", "ppsspp_libretro.so"),
    "dc": ("Sega - Dreamcast", "flycast_libretro.so"),
    "sg1000": ("Sega - SG-1000", "genesis_plus_gx_libretro.so"),
    "sega-pico": ("Sega - PICO", "picodrive_libretro.so"),
    "fbneo": ("FBNeo - Arcade Games", "fbneo_libretro.so"),
    "fba": ("FBNeo - Arcade Games", "fbneo_libretro.so"),
    "neogeoaes": ("SNK - Neo Geo", "fbneo_libretro.so"),
    "neogeomvs": ("SNK - Neo Geo", "fbneo_libretro.so"),
    "neo-geo-cd": ("SNK - Neo Geo CD", "neocd_libretro.so"),
    "mame": ("MAME 2003-Plus", "mame2003_plus_libretro.so"),
    "atari800": ("Atari - 8-bit", "atari800_libretro.so"),
    "atari8bit": ("Atari - 8-bit", "atari800_libretro.so"),
    "atari-xegs": ("Atari - 8-bit", "atari800_libretro.so"),
    "atari-st": ("Atari - ST", "hatari_libretro.so"),
    "intellivision": ("Mattel - Intellivision", "freeintv_libretro.so"),
    "odyssey-2": ("Magnavox - Odyssey2", "o2em_libretro.so"),
    "videopac-g7400": ("Philips - Videopac+", "o2em_libretro.so"),
    "vectrex": ("GCE - Vectrex", "vecx_libretro.so"),
    "fairchild-channel-f": ("Fairchild - Channel F", "freechaf_libretro.so"),
    "arcadia-2001": ("Emerson - Arcadia 2001", "amiarcadia_libretro.so"),
    "supervision": ("Watara - Supervision", "potator_libretro.so"),
    "mega-duck-slash-cougar-boy": ("Welback - Mega Duck", "sameduck_libretro.so"),
    "philips-cd-i": ("Philips - CD-i", "same_cdi_libretro.so"),
    "msx": ("Microsoft - MSX", "fmsx_libretro.so"),
    "msx2": ("Microsoft - MSX2", "fmsx_libretro.so"),
    "msx2plus": ("Microsoft - MSX2", "fmsx_libretro.so"),
    "c128": ("Commodore - 128", "vice_x128_libretro.so"),
    "vic-20": ("Commodore - VIC-20", "vice_xvic_libretro.so"),
    "cpet": ("Commodore - PET", "vice_xpet_libretro.so"),
    "c-plus-4": ("Commodore - Plus-4", "vice_xplus4_libretro.so"),
    "c16": ("Commodore - Plus-4", "vice_xplus4_libretro.so"),
    "amiga-cd32": ("Commodore - CD32", "puae_libretro.so"),
    "commodore-cdtv": ("Commodore - CDTV", "puae_libretro.so"),
    "appleii": ("Apple - II", "applewin_libretro.so"),
    "mac": ("Apple - Macintosh", "minivmac_libretro.so"),
    "zx81": ("Sinclair - ZX 81", "81_libretro.so"),
    "sharp-x68000": ("Sharp - X68000", "px68k_libretro.so"),
    "x1": ("Sharp - X1", "x1_libretro.so"),
    "pc-9800-series": ("NEC - PC-98", "np2kai_libretro.so"),
    "pc-8800-series": ("NEC - PC-8001 - PC-8801", "quasi88_libretro.so"),
    "thomson-mo5": ("Thomson - MOTO", "theodore_libretro.so"),
    "thomson-to": ("Thomson - MOTO", "theodore_libretro.so"),
    "bbcmicro": ("Acorn - BBC Micro", "b2_libretro.so"),
    "enterprise": ("Enterprise - 128", "ep128emu_core_libretro.so"),
    "doom": ("DOOM", "prboom_libretro.so"),
    "tic-80": ("TIC-80", "tic80_libretro.so"),
    "uzebox": ("Uzebox", "uzem_libretro.so"),
    "arduboy": ("Arduboy Inc - Arduboy", "arduous_libretro.so"),
}

# The two sets of emulators for 32-bit webOS. Standard is the one RetroArch's own
# updater uses: nightly builds too, but picked now and then. Neither keeps older ones.
BUILDS = {"standard": "https://retroarch-cores.webosbrew.org/armv7a/",
          "nightly": "https://buildbot.libretro.com/nightly/webos/armv7a/latest/"}
BUILD_NOTES = os.path.join(common.BASE, "cores.json")  # {core: which build of it is here}
CORE_MAX = 256 << 20  # bytes; the largest is about a tenth of this
CORE_JOB = {"running": False, "done": 0, "total": 0, "current": None, "failed": []}

SERVER_SLUGS = {"at": 0.0, "slugs": set(), "names": {}}


def server_slugs(token):
    """The RomM systems on the server that have games, asked at most once a minute."""
    if token and time.time() - SERVER_SLUGS["at"] > 60:
        SERVER_SLUGS["at"] = time.time()
        try:
            code, plats = common.api("GET", "/api/platforms", token=token)
        except Exception:
            code, plats = 0, None
        if code == 200 and isinstance(plats, list):
            have = [p for p in plats if p.get("rom_count")]
            SERVER_SLUGS.update(slugs={p.get("slug") for p in have},
                                names={p.get("slug"): p.get("custom_name") or p.get("name") for p in have})
    return SERVER_SLUGS["slugs"]


def core_choices(token=None):
    """[{"core", "systems", "needed", "skipped"}]: cores for the systems the server has
    games for, and for games already on the TV, with those systems' names. Not
    every core Parlorcade knows, which most libraries don't need. needed: a game on
    the TV plays in it. skipped: left out in setup, and still not here or needed."""
    slugs, names = server_slugs(token), SERVER_SLUGS["names"]
    with common.LOCK:
        on_tv = {g.get("playlist") for g in installs.load_tracked()["games"].values()}
    skip, have = set(common.load_config().get("cores_skipped") or []), set(installed_cores())
    systems, needed = {}, set()
    for slug, (playlist, core) in CORES.items():
        if slug in slugs:
            systems.setdefault(core, set()).add(names.get(slug) or playlist.replace(" - ", " "))
        if playlist in on_tv:
            needed.add(core)
            if core not in systems:
                systems[core] = {playlist.replace(" - ", " ")}
    out = [{"core": c, "systems": sorted(s, key=str.lower), "needed": c in needed,
            "skipped": c in skip - have - needed} for c, s in systems.items()]
    return sorted(out, key=lambda c: c["systems"][0].lower())


def wanted_cores(token=None):
    """The cores to have on the TV: core_choices without the skipped ones."""
    return sorted(c["core"] for c in core_choices(token) if not c["skipped"])


def skip_cores(names):
    """Remember which cores the owner left out. ensure_core still fetches one
    with the first game that needs it."""
    known = {c for _, c in CORES.values()}
    cfg = common.load_config()
    cfg["cores_skipped"] = sorted(known & {n for n in names if isinstance(n, str)})
    common.save_config(cfg)


def ensure_core(slug):
    """Fetch a system's core the first time one of its games is installed, so
    systems added to the server later work without going back to setup."""
    core = CORES.get(slug, (None, None))[1]
    if not core or common.PREVIEW:
        return
    path = os.path.join(common.RA, "cores", core)
    for _ in range(600):  # another core download may be running; wait for it
        if not CORE_JOB["running"]:
            break
        time.sleep(1)
    if not os.path.exists(path) and not CORE_JOB["running"]:
        install_cores([core])


def installed_cores():
    d = os.path.join(common.RA, "cores")
    return sorted(f for f in os.listdir(d) if f.endswith("_libretro.so")) if os.path.isdir(d) else []


def builds():
    """Which set of emulators the owner chose."""
    b = common.load_config().get("core_builds")
    return b if b in BUILDS else "standard"


_lists = {}  # set -> (when asked, its list)


def build_list(which):
    """{core: [date, checksum]} of a set. The checksum is the zip's in one set
    and the emulator's in the other, so it only tells whether there's a newer one."""
    at, known = _lists.get(which, (0, None))
    if known and time.monotonic() - at < 600:
        return known
    req = urllib.request.Request(BUILDS[which] + ".index-extended", headers={"User-Agent": common.UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        text = r.read(1 << 20).decode("utf-8", "replace")
    known = {so: [day, crc] for day, crc, so in
             re.findall(r"^(\d{4}-\d\d-\d\d) ([0-9a-f]{8}) (\w+_libretro\.so)\.zip$", text, re.M)}
    if not known:
        raise ValueError("its list of emulators is empty")
    _lists[which] = (time.monotonic(), known)
    return known


def build_notes():
    return common.load_notes(BUILD_NOTES, keep=False)


def set_of(so):
    """The set an emulator on the TV is from. RetroArch's updater, which may have replaced it, gets standard ones."""
    path = os.path.join(common.RA, "cores", so)
    ours = common.is_ours(path, firmware.load_added()["cores"].get(so), quick=True)
    return build_notes().get(so, ["standard"])[0] if ours else "standard"


def outdated(which):
    """The emulators on the TV that aren't a set's latest. Ones that didn't
    come from Parlorcade aren't ours to replace."""
    latest, notes, added, out = build_list(which), build_notes(), firmware.load_added()["cores"], []
    for so in installed_cores():
        path = os.path.join(common.RA, "cores", so)
        if so not in latest or not common.is_ours(path, added.get(so), quick=True):
            continue
        have = notes.get(so)
        if not have and which == "standard":  # from before there were notes: as new as the day it was downloaded
            old = time.strftime("%Y-%m-%d", time.gmtime(os.path.getmtime(path))) < latest[so][0]
        else:
            old = have != [which] + latest[so]
        if old:
            out.append(so)
    return out


def builds_info():
    added, here = firmware.load_added()["cores"], installed_cores()
    ours = [so for so in here if common.is_ours(os.path.join(common.RA, "cores", so), added.get(so), quick=True)]
    out = {"builds": builds(), "installed": len(ours), "others": len(here) - len(ours), "job": dict(CORE_JOB), "sets": {}}
    for which in BUILDS:
        try:
            out["sets"][which] = {"date": max(day for day, _ in build_list(which).values()), "outdated": len(outdated(which))}
        except (OSError, ValueError) as e:
            common.log(f"emulators, {which}: {e}")
            out["sets"][which] = {"error": True}
    return out


def same_file(path, crc):
    """Is this emulator the one with that checksum? Most don't change from one night to the next."""
    n = 0
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                n = zlib.crc32(block, n)
    except OSError:
        return False
    return f"{n:08x}" == crc


def install_cores(names, which=None):
    """Download emulators from the chosen set (or this one), also over older ones of ours."""
    import shutil, zipfile
    which = which or builds()
    CORE_JOB.update(running=True, done=0, total=len(names), current=None, failed=[])
    try:
        folders = {} if common.PREVIEW or all(set_of(so) == which for so in names) else conflicts.cores()
        for so in names:
            CORE_JOB["current"] = so
            try:
                dst = os.path.join(common.RA, "cores", so)
                try:
                    latest = build_list(which).get(so)
                except (OSError, ValueError):
                    latest = None  # it only says how new the file is
                if common.PREVIEW:
                    time.sleep(0.4)  # pretend
                elif not (latest and same_file(dst, latest[1])):
                    req = urllib.request.Request(BUILDS[which] + so + ".zip", headers={"User-Agent": common.UA})
                    with urllib.request.urlopen(req, timeout=120) as r:
                        if not r.geturl().startswith("https://"):  # these are programs
                            raise ValueError("sent on to an address without encryption")
                        try:
                            with common.as_retroarch():
                                os.makedirs(os.path.dirname(dst), exist_ok=True)
                                common.save_to(r, dst + ".zip", CORE_MAX)
                                with zipfile.ZipFile(dst + ".zip") as z:
                                    if z.getinfo(so).file_size > CORE_MAX:
                                        raise ValueError("it's larger than any emulator")
                                    with z.open(so) as src, common.fresh(dst + ".part", "wb") as out:
                                        shutil.copyfileobj(src, out, 1 << 20)  # checks the zip's checksum too
                                with open(dst + ".part", "rb") as f:
                                    if f.read(4) != b"\x7fELF":
                                        raise ValueError("it isn't a program")
                                mark = common.mark(dst + ".part")
                            if os.path.lexists(dst) and not common.is_ours(dst, firmware.load_added()["cores"].get(so)):
                                raise ValueError("one that isn't Parlorcade's is there already, so that one stays")
                            if os.path.lexists(dst) and not netplay.core_loads(dst + ".part") and netplay.core_loads(dst):
                                raise ValueError("the new one doesn't load on this TV, so the one that was there stays")
                            if so in folders and os.path.lexists(dst) and set_of(so) != which and not common.is_ours(dst, mark):
                                states.note(so, folders[so], set_of(so))
                            firmware.note_added("cores", so, mark)
                            with common.as_retroarch():
                                os.replace(dst + ".part", dst)
                        finally:
                            with common.as_retroarch():
                                for p in (dst + ".zip", dst + ".part"):
                                    if os.path.lexists(p):
                                        os.remove(p)
                if latest and not common.PREVIEW:
                    common.write_private(BUILD_NOTES, json.dumps(dict(build_notes(), **{so: [which] + latest})))
            except Exception as e:
                CORE_JOB["failed"].append(so)
                common.log(f"core {so}: {e}")
            CORE_JOB["done"] += 1
        common.log(f"cores: installed {CORE_JOB['done'] - len(CORE_JOB['failed'])} of {len(names)}"
                   + (", nightly builds" if which == "nightly" else ""))
    finally:
        CORE_JOB.update(running=False, current=None)
