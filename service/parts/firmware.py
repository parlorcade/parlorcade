# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""BIOS files from RomM, and the list of files Parlorcade added to RetroArch."""
import json, os, threading, time
import urllib.parse

from . import common, drives, emulators

# What the service put in RetroArch's folder that wasn't there before, so
# removing Parlorcade, or a game, can delete those and nothing else:
# {"cores": {file: common.mark()}, "bios": {path in system/: common.mark()},
#  "art": {path in thumbnails/: common.mark()}}.
ADDED = os.path.join(common.BASE, "added.json")
ADDED_LOCK = threading.Lock()


def load_added():
    kinds = ("cores", "bios", "art")
    a = common.load_notes(ADDED, lambda d: all(isinstance(d.get(k, {}), dict) for k in kinds))
    return {k: a.get(k, {}) for k in kinds}


def note_added(kind, name, mark, path):
    """Call just before a new file gets its real name, path. If that fails or the
    power goes, the one it would have replaced is still known as ours by "was",
    and a file someone else puts there later fits neither."""
    with ADDED_LOCK:
        a = load_added()
        here = common.which_mark(path, a[kind].get(name))
        mark = {k: v for k, v in mark.items() if k != "was"}
        if here and here["sha256"] != mark["sha256"]:
            mark["was"] = {k: v for k, v in here.items() if k != "was"}
        a[kind][name] = mark
        common.write_private(ADDED, json.dumps(a, indent=1))


def forget_added(kind, names):
    with ADDED_LOCK:
        a = load_added()
        if any([a[kind].pop(n, None) for n in names]):
            common.write_private(ADDED, json.dumps(a, indent=1))


_theirs = set()


def theirs(name):
    """Is this BIOS file, which is there already, the owner's? Then it stays as it is."""
    if common.is_ours(os.path.join(SYSTEM, name), load_added()["bios"].get(name)):
        return False
    if name not in _theirs:
        _theirs.add(name)
        common.log(f"BIOS: RomM has another {name}; keeping the one that was already on the TV")
    return True


# Bundles a RomM library may keep per system that no core reads by that name.
FIRMWARE_SKIP = {"psx.zip", "sega.zip", "gb.zip", "gba.zip", "snes.zip", "nes.zip", "msx.zip",
                 "pce.zip", "saturn.zip", "atari7800.zip", "amiga-bios.zip", "nds.zip",
                 "nds-bios.zip", "odyssey2.zip", "cd32-bios.zip", "rom.db"}
SYSTEM = os.path.join(common.RA, "system")
BIOS_MAX = 512 << 20
_firmware_done = {}  # platform id -> when its BIOS files were last checked


def unpack_bundle(path):
    """Unpack a BIOS zip that holds folders (RomM's CD-i BIOS holds
    same_cdi/bios/cdimono1.zip) into the system folder, where the emulator
    looks. A zip of plain files is a BIOS set the emulator opens itself
    (neogeo.zip) and is left as it is. Returns the number of files written."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            files = [i for i in z.infolist() if not i.is_dir()
                     and not any(p.startswith("._") or p == "__MACOSX" for p in i.filename.split("/"))]
            if not files or not all("/" in i.filename.strip("/") for i in files):
                return 0
            size = sum(i.file_size for i in files)
            if size > BIOS_MAX or size > drives.space(SYSTEM)["free"]:
                common.log(f"BIOS {os.path.basename(path)}: not unpacked, it needs {size >> 20} MB")
                return 0
            n = 0
            for i in files:
                rel = [common.safe_name(p) for p in i.filename.split("/") if p]
                dest = common.inside(SYSTEM, *rel)
                if os.path.exists(dest) and (os.path.getsize(dest) == i.file_size or theirs("/".join(rel))):
                    continue
                with common.as_retroarch():
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with z.open(i) as src, common.fresh(dest + ".part", "wb") as out:
                        while chunk := src.read(1 << 20):
                            out.write(chunk)
                    mark = common.mark(dest + ".part")
                note_added("bios", "/".join(rel), mark, dest)
                with common.as_retroarch():
                    os.replace(dest + ".part", dest)
                n += 1
            if n:
                common.log(f"BIOS: unpacked {n} file(s) from {os.path.basename(path)}")
            return n
    except (zipfile.BadZipFile, OSError, ValueError) as e:
        common.log(f"BIOS {os.path.basename(path)}: can't unpack: {e}")
        return 0


def sync_firmware(token, platform_id, slug, force=False):
    """Copy a platform's BIOS files from RomM into RetroArch's system folder.

    Files go to system/ by the names RomM stores, which are the names the cores
    look for (scph5501.bin, bios_CD_U.bin, syscard3.pce, ...). Arcade BIOS sets
    (neogeo.zip, pgm.zip, ...) go to system/fbneo/, where FBNeo looks. Mac
    AppleDouble files ("._*") and per-platform bundle zips are skipped. Existing
    files of the right size are kept, and so is any the owner put there. Zips holding folders are unpacked too (unpack_bundle).
    force: check again even if this platform was checked lately (at launch, so
    a BIOS added to RomM after the game was installed is picked up)."""
    if platform_id is None or (not force and time.time() - _firmware_done.get(platform_id, 0) < 3600):
        return
    code, fw = common.api("GET", f"/api/firmware?platform_id={platform_id}", token=token)
    if code != 200:
        print(f"  firmware list failed: {code}")
        return
    sub = "fbneo" if emulators.CORES.get(slug, ("", ""))[1] == "fbneo_libretro.so" else ""  # where FBNeo looks
    copied, failed = 0, []
    missing = sorted({f["file_name"] for f in fw if f.get("missing_from_fs")
                      and not f["file_name"].startswith("._")
                      and f["file_name"] not in FIRMWARE_SKIP
                      and not os.path.exists(os.path.join(SYSTEM, sub, common.safe_name(f["file_name"])))})
    for f in fw:
        name = f["file_name"]
        if name.startswith("._") or name in FIRMWARE_SKIP or f.get("missing_from_fs"):
            continue
        d = os.path.join(SYSTEM, sub)
        rel = os.path.join(sub, common.safe_name(name))
        try:
            dest = common.inside(d, common.safe_name(name))
        except ValueError as e:
            common.log(f"BIOS {name!r} skipped: {e}")
            failed.append(name)
            continue
        if os.path.exists(dest) and os.path.getsize(dest) == f["file_size_bytes"]:
            if dest.endswith(".zip"):
                unpack_bundle(dest)
            continue
        if os.path.exists(dest) and theirs(rel):
            continue
        code, resp = common.api("GET", f"/api/firmware/{f['id']}/content/{urllib.parse.quote(name)}",
                                token=token, raw=True)
        if code != 200:
            failed.append(name)  # RomM keeps stale duplicate records; another may succeed
            continue
        try:
            with common.as_retroarch():
                os.makedirs(d, exist_ok=True)
                mark = common.save_to(resp, dest + ".part", BIOS_MAX, f["file_size_bytes"])
            note_added("bios", rel, mark, dest)
            with common.as_retroarch():
                os.replace(dest + ".part", dest)
        except (OSError, ValueError) as e:
            common.log(f"BIOS {name}: {e}")
            failed.append(name)
            continue
        copied += 1
        if dest.endswith(".zip"):
            unpack_bundle(dest)
    failed = sorted(n for n in set(failed) if not os.path.exists(os.path.join(SYSTEM, sub, n)))
    if copied:
        print(f"  firmware: {copied} file(s) for {slug} into {os.path.join(SYSTEM, sub)}")
    if failed:
        print(f"  firmware: download failed for {slug}: {', '.join(failed)}")
    if missing:
        print(f"  firmware: missing on the RomM server for {slug}: {', '.join(missing)}")
    _firmware_done[platform_id] = time.time()
