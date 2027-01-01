# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Where games, emulators, BIOS files and artwork go: the USB drive or the TV, and making
the drive visible to RetroArch."""
import json, os, re, shutil, threading, time

from . import common, firmware, installs, playing


class StorageMissing(Exception):
    pass


def same_content(a, b):
    """filecmp.cmp(a, b, shallow=False), which webOS 9 and 10 leave out of their Python."""
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, "rb") as f, open(b, "rb") as g:
        while True:
            x = f.read(1 << 20)
            if x != g.read(1 << 20):
                return False
            if not x:
                return True


# The folder on a games drive.
DRIVE_DIR = "parlorcade/roms"


def storage_id(cfg=None):
    """Where new games go: a drive's filesystem UUID, or "internal"."""
    return (common.load_config() if cfg is None else cfg).get("storage_uuid") or "internal"


def root_of(store):
    """The games folder of a storage, or None while that drive isn't plugged
    in. Every installed game keeps the storage it's on, so a game is only ever
    looked for, and deleted, where it was put."""
    if store == "internal":
        return common.ROMS
    mnt = storage_mount(store)
    return os.path.join(mnt, DRIVE_DIR) if mnt else None


def storage_root():
    """Where new games go now. Raises StorageMissing when a drive is chosen but
    not mounted, so nothing is written to the small internal partition by mistake."""
    root = root_of(storage_id())
    if not root:
        raise StorageMissing(f"storage drive {storage_id()} is not mounted")
    return root


def ensure_root(store):
    """root_of(store), with its top folder there and RetroArch's."""
    root = root_of(store)
    common.shared_folder(os.path.dirname(root))
    return root


def storage_mount(uuid=None):
    """Host mountpoint of a drive (the chosen one if none is named), e.g.
    /tmp/usb/sda/sda1, or None. Looked up by UUID on every call because webOS
    mounts drives as /tmp/usb/sdX/sdXN, and the letter depends on plug order."""
    uuid = uuid or common.load_config().get("storage_uuid")
    link = f"/dev/disk/by-uuid/{uuid}"
    if not uuid or not os.path.exists(link):
        return None
    dev = os.path.realpath(link)
    with open("/proc/mounts") as f:
        for line in f:
            src, mnt = line.split()[:2]
            if src == dev and mnt.startswith("/tmp/usb/"):
                return mnt.replace("\\040", " ")
    return None


def choose_storage(cfg, uuid):
    """Put new games on a drive, or inside the TV (None). Drives used before
    are remembered: the games on them stay playable while they're plugged in."""
    old = cfg.pop("storage_uuid", None)
    if uuid != old:
        cfg.pop("tools_go_back", None)  # that was about the other drive
    before = [u for u in cfg.pop("drives_before", []) + [old] if u and u != uuid]
    if before:
        cfg["drives_before"] = sorted(set(before))
    if uuid:
        cfg["storage_uuid"] = uuid


def used_drives(cfg=None):
    cfg = common.load_config() if cfg is None else cfg
    return [u for u in [cfg.get("storage_uuid")] + cfg.get("drives_before", []) if u]


JAIL = common.RA_JAIL


# The mounts made here, so no one else's is ever taken away:
# {"boot": boot id, "ours": {target: mount}}. None outlives a restart of the TV.
MOUNTS = os.path.join(common.BASE, "mounts.json")


def mounts():
    """[("number folder source", where)], the last one on top. The kernel gives
    a number out again once it's free, so by itself it doesn't say whose it is,
    and adds //deleted to a folder that's gone from the drive."""
    with open("/proc/self/mountinfo") as f:
        rows = [(l.split(), l.partition(" - ")[2].split()) for l in f]
    return [(f"{a[0]} {a[3].replace('//deleted', '')} {b[1]}", a[4].replace("\\040", " ")) for a, b in rows]


def seen_at(path):
    """The number of the mount a path leads into. One that's hidden under a
    later mount is still in the kernel's list, but nothing leads there."""
    try:
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        return re.search(r"^mnt_id:\s*(\d+)", common.read_text(f"/proc/self/fdinfo/{fd}"), re.M).group(1)
    finally:
        os.close(fd)


def mount_id(target):
    n = seen_at(target)
    return next((m for m, where in mounts() if where == target and m.split()[0] == n), None)


def is_ours(target, mount):
    noted = our_mounts()["ours"].get(target)
    if mount and noted == mount.split()[0]:  # 2026.12.7 and older noted the number alone, and the TV may not have restarted since
        return mount.split()[1:] == ["/", "parlorcade"] or mount.split()[1] == "/" + DRIVE_DIR.split("/")[0]
    return mount is not None and noted == mount


def plugged_in(mnt):
    """A drive is mounted there. If the jail's /tmp/usb is the TV's own, which a
    boot script can see to, our small disk for the jail is there as well, and
    what's left once the drive is gone."""
    try:
        return os.path.ismount(mnt) and not (is_ours(JAIL + mnt, mount_id(JAIL + mnt))
                                             and os.stat(mnt).st_dev == os.stat(JAIL + mnt).st_dev)
    except OSError:
        return False


def our_mounts():
    kept, boot = common.load_notes(MOUNTS, lambda d: isinstance(d["ours"], dict), keep=False), common.read_text("/proc/sys/kernel/random/boot_id").strip()
    return {"boot": boot, "ours": kept.get("ours", {}) if kept.get("boot") == boot else {}}


def let_go(target):
    """Take our mount away from there. False if what's there, or in it, isn't ours: it stays."""
    kept, there = our_mounts(), mount_id(target)
    ours = is_ours(target, there)
    if ours and any(where.startswith(target + "/") for _, where in mounts()):
        return False  # that would go too
    if ours:
        mount_cmd("umount", "-l", target)
    if kept["ours"].pop(target, None):
        common.save_notes(MOUNTS, kept)
    return ours or there is None


JAIL_LOCK = threading.RLock()  # the main loop and a game being started both do this


def ensure_jail_mount():
    """Make the games drives visible inside RetroArch's jail at the same path as on the host.

    The jail's /tmp is the TV's own, but without what's mounted in it, so a
    drive's folder is there and empty. webOS can add USB drives (mountusbdir in
    /etc/jail_*.conf), and has that switched off on the TVs tried. The jail's
    /tmp lives in the host's mount namespace, so a bind mount from here shows up
    in the running jail at once."""
    with JAIL_LOCK:
        if not os.path.ismount(JAIL + "/tmp"):
            return  # jail not set up yet; checked again on the next tick
        for target in sorted(our_mounts()["ours"], reverse=True):  # what's inside another first
            mnt, ours = target[len(JAIL):], "/" + DRIVE_DIR.split("/")[0]
            if mnt.endswith(ours):
                mnt = mnt[:-len(ours)]
            if not plugged_in(mnt):  # unplugged: holding on to it may be why it comes back under another letter
                try:
                    let_go(target)
                except OSError:
                    pass  # tried again on the next tick
        for mnt in [m for m in _jail_retry if not os.path.ismount(m)]:
            del _jail_retry[mnt]  # unplugged: what went wrong may be over when it's back
        for uuid in used_drives():
            mnt = storage_mount(uuid)
            if mnt:
                bind_in_jail(mnt)


def bind_in_jail(mnt):
    """Only the parlorcade folder: what else is on the drive is none of
    RetroArch's business. It goes in a small read-only disk of its own at the
    drive's place, as a folder for it can't be made on the TV's /tmp: that would
    be in webOS's way when the drive is unplugged."""
    target, folder = JAIL + mnt, tools_base(mnt)
    inside = JAIL + folder

    def there():
        """Does it show the drive's own filesystem? Deciding by what's in it would
        bind a new drive again on every tick until the TV runs out of mounts."""
        try:
            return os.stat(inside).st_dev == os.stat(mnt).st_dev
        except OSError:
            return False
    if there():  # whoever saw to that
        return
    if time.monotonic() < _jail_retry.get(mnt, 0) or os.path.islink(folder) or not os.path.isdir(folder):
        return  # no games on it yet, or a link, which could lead anywhere on the TV
    plugged = mount_id(mnt)
    try:
        # A leftover of ours from a drive that was unplugged (the letter came back for another)?
        if not (let_go(inside) and let_go(target)):
            raise OSError("something else is mounted there")
        # What runs in the jail can write to its /tmp: a link there must not make
        # this mount the drive over a folder of the TV's own.
        real = os.path.realpath(JAIL) + mnt
        if os.path.realpath(target) == real:
            os.makedirs(target, exist_ok=True)
        if os.path.realpath(target) != real:
            raise OSError("something put a link in RetroArch's /tmp")
        mount_ours(target, "-t", "tmpfs", "-o", "size=64k,mode=755,nosuid,nodev", "parlorcade")
        os.mkdir(inside, 0o755)
        mount_ours(inside, "--bind", folder)
        mount_cmd("mount", "-o", "remount,ro,size=64k,mode=755,nosuid,nodev", target)
        if not there():  # the folder was swapped for a link just now
            raise OSError("that isn't on the drive")
        _jail_retry.pop(mnt, None)
        common.log(f"bound {folder} into RetroArch's jail")
    except OSError as e:
        gone = mount_id(mnt) != plugged  # asked before letting go: it can be back right after
        for t in (inside, target):
            try:
                let_go(t)
            except OSError:
                pass  # it's still in our list
        if gone:
            return common.log(f"{mnt} was unplugged while it was being bound")  # and tried on the next tick if it's back
        if mnt not in _jail_retry:  # once, not every minute
            common.log(f"not binding {folder} (trying again every minute): {e}")
        _jail_retry[mnt] = time.monotonic() + 60  # don't hammer a failing mount


def mount_cmd(*cmd):
    import subprocess
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if r.returncode:
        raise OSError(r.stderr.strip() or f"{cmd[0]} failed")


def mount_ours(target, *how):
    mount_cmd("mount", *how, target)
    kept = our_mounts()
    kept["ours"][target] = mount_id(target)
    common.save_notes(MOUNTS, kept)


_jail_retry = {}  # drive -> when to try it again: one that fails mustn't hold up another

# Emulators (cores), BIOS and artwork normally live in RetroArch's own folder on
# the TV. When games go to a drive, setup also offers to keep these on the drive
# ("tools_on_drive") and leaves the choice to the user. Some TVs have under
# 100 MB free; the cores alone are ~121 MB, and artwork adds about 1 MB for
# every game. On the drive, cores/, system/ and thumbnails/ in
# RetroArch's folder are symlinks to folders of the same name in parlorcade/ on
# the drive. Every path in this script keeps using RetroArch's folder, and
# inside the jail the link resolves through the same bind mount that makes the
# ROMs visible (ensure_jail_mount), so RetroArch needs no settings change. Only
# a drive mounted without noexec can hold them.
TOOLS_DIRS = ("cores", "system", "thumbnails")
TOOLS_HEADROOM = 64 * 1024 * 1024    # left free inside the TV after the tools
TOOLS_ESTIMATE = {"cores": 125 * 1024 * 1024, "system": 65 * 1024 * 1024, "thumbnails": 0}  # before anything is installed
TOOLS_JOB = {"running": False, "to": None, "done": 0, "total": 0, "current": None, "error": None}


def tools_base(mnt):
    return os.path.join(mnt, DRIVE_DIR.split("/")[0])


def our_link(link):
    """Does this folder of RetroArch's lead to the games drive because we moved
    it there? One the owner linked somewhere else is theirs."""
    return os.path.islink(link) and os.readlink(link).endswith("/" + os.path.join(tools_base(""), os.path.basename(link)))


def dir_size(path):
    total = 0
    for root, _, files in os.walk(path):  # follows the top-level link, not ones inside
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


def tools_info(cfg=None):
    """Where emulators, BIOS and artwork are, how big they are, and where they could go."""
    cfg = cfg or common.load_config()
    sizes = {n: dir_size(os.path.join(common.RA, n)) for n in TOOLS_DIRS}
    need = {n: max(sizes[n], TOOLS_ESTIMATE[n]) for n in TOOLS_DIRS}
    on_drive = bool(cfg.get("tools_on_drive"))
    size = sum(need.values())
    free_in = internal_free()["free"] + (0 if on_drive else sum(sizes.values()))
    drive = next((d for d in usb_drives() if d["uuid"] == cfg.get("storage_uuid")), None)
    why = None
    if not cfg.get("storage_uuid"):
        why = "Games are on the TV, so emulators stay there too."
    elif not drive:
        why = "The games drive isn't plugged in."
    elif not drive["runs_code"]:
        why = f"This drive ({drive['fs']}) is mounted so programs can't run from it."
    elif drive["free"] + (sum(sizes.values()) if on_drive else 0) < size:
        why = "There isn't enough room on the drive."
    room_in = free_in >= size + TOOLS_HEADROOM
    return {"where": "drive" if on_drive else "internal", "sizes": sizes, "need": need,
            "internal_free": internal_free()["free"], "internal_ok": room_in,
            "drive_ok": why is None, "drive_why": why,
            "job": dict(TOOLS_JOB)}


def ensure_drive_tools(cfg=None):
    """Keep RetroArch's links to TOOLS_DIRS pointing at the drive
    (tools_on_drive only) when its mount letter changes. Moving files between
    the TV and the drive is move_tools's job, so this leaves that alone."""
    if TOOLS_JOB["running"]:
        return
    cfg = cfg or common.load_config()
    links = {n: os.path.join(common.RA, n) for n in TOOLS_DIRS}
    if not cfg.get("tools_on_drive"):
        if cfg.get("tools_go_back") and storage_mount() and not playing.retroarch_started():
            threading.Thread(target=tools_go_back, daemon=True).start()
            return
        for name, link in links.items():  # back to internal with the drive gone: real (empty) folders
            if our_link(link) and not os.path.exists(link):
                with common.as_retroarch():
                    os.remove(link)
                    os.makedirs(link, exist_ok=True)
                common.log(f"RetroArch's {name}/ is internal again (empty: the drive was gone)")
        return
    mnt = storage_mount()
    if not mnt:
        return  # links dangle until the drive is back, like the ROMs
    base = tools_base(mnt)
    if any(os.path.isdir(l + MOVED) or (os.path.isdir(l) and not os.path.islink(l) and os.listdir(l)) for l in links.values()):
        # Files on the TV that belong on the drive, or a move the power cut off.
        if time.monotonic() >= _tools_retry[0]:
            _tools_retry[0] = time.monotonic() + 60  # don't hammer a full drive
            move_tools(True)
        return
    for name, link in links.items():
        target = os.path.join(base, name)
        if os.path.islink(link) and (os.readlink(link) == target or not our_link(link)):
            continue
        common.shared_folder(base)
        with common.as_retroarch():
            if os.path.islink(link):
                os.remove(link)
            elif os.path.isdir(link):
                os.rmdir(link)
            os.makedirs(target, exist_ok=True)
            os.symlink(target, link)
        common.log(f"RetroArch's {name}/ now on the drive: {target}")


def tools_go_back():
    """Uninstalling the app brought emulators, BIOS and artwork inside the TV
    (removal.tools_home). It's installed again, so they go back to the drive."""
    if not _going_back.acquire(blocking=False):
        return  # the main loop asks every 2 s
    try:
        why = tools_info()["drive_why"]
        if why:
            common.log(f"emulators, BIOS and artwork stay inside the TV: {why}")
        else:
            move_tools(True)
        cfg = common.load_config()
        if storage_mount() and cfg.pop("tools_go_back", None):  # pulled out halfway: again once it's back
            common.save_config(cfg)
    finally:
        _going_back.release()


def tools_moving():
    """Why a game can't start now, or None: its emulator is changing places."""
    return "Emulators are being moved. Try again in a minute." if TOOLS_JOB["running"] else None


_tools_retry, _going_back = [0.0], threading.Lock()
MOVED, COPY = ".moved", ".copy"  # a folder that's on the drive now; one being filled inside the TV


def files_in(top):
    """Paths of the files in a folder, relative to it."""
    return [os.path.relpath(os.path.join(d, f), top) for d, _, fs in os.walk(top) for f in fs]


def copy_over(src, dst, ours, done):
    """Copy what's in src and not in `done` yet into dst. A different file
    that's already there under the same name is kept as <name>.old, unless it's
    one Parlorcade added (`ours`: {path: common.mark()}). Nothing is deleted from src."""
    for rel in sorted(files_in(src)):
        if rel in done:
            continue
        TOOLS_JOB["current"] = rel.split("/")[0]
        a, b = os.path.join(src, rel), os.path.join(dst, rel)
        if not os.path.exists(a):  # a link to nothing
            done.add(rel)
            continue
        os.makedirs(os.path.dirname(b), exist_ok=True)
        if not (os.path.isfile(b) and same_content(a, b)):
            if os.path.lexists(b + ".part"):
                os.remove(b + ".part")
            shutil.copyfile(a, b + ".part")
            if os.path.getsize(b + ".part") != os.path.getsize(a):
                raise OSError(f"{rel} wasn't copied whole")
            if os.path.lexists(b) and not common.is_ours(b, ours.get(rel)):
                n, old = 1, b + ".old"
                while os.path.lexists(old):
                    n, old = n + 1, f"{b}.old{n}"
                os.rename(b, old)
                common.log(f"kept the {rel} that was already there as {os.path.basename(old)}")
            os.replace(b + ".part", b)
        done.add(rel)
        TOOLS_JOB["done"] += 1


def move_tools(to_drive):
    """Move emulators, BIOS and artwork between RetroArch's folder and the drive, with
    progress in TOOLS_JOB. Sets tools_on_drive to match when done.

    Everything is copied first, then RetroArch's folder and the link to the
    drive change places, and only then is the old copy deleted. So a drive
    that's pulled out or a power cut leaves RetroArch with what it had."""
    if TOOLS_JOB["running"]:
        return
    TOOLS_JOB.update(running=True, to="drive" if to_drive else "internal", done=0, total=0,
                     current=None, error=None)
    try:
        mnt = storage_mount()
        if not mnt:
            raise RuntimeError("the drive isn't plugged in")
        for name in TOOLS_DIRS:
            link = os.path.join(common.RA, name)
            if os.path.islink(link) and not our_link(link):
                raise RuntimeError(f"RetroArch's {name} folder is a link of your own, to {os.readlink(link)}. It stays as it is.")
        base, added = tools_base(mnt), firmware.load_added()
        common.shared_folder(base)
        ours = {"cores": added["cores"], "system": added["bios"], "thumbnails": added["art"]}
        plan = []  # (name, the link in RetroArch's folder, the folder to empty, the folder to fill, done)
        with common.as_retroarch():
            for name in TOOLS_DIRS:
                link, drive = os.path.join(common.RA, name), os.path.join(base, name)
                os.makedirs(drive, exist_ok=True)
                if to_drive:
                    src = link if os.path.isdir(link) and not os.path.islink(link) else link + MOVED
                    plan.append((name, link, src if os.path.isdir(src) else None, drive, set()))
                elif os.path.islink(link):
                    if not os.path.isdir(link):
                        raise RuntimeError("the emulators' folder on the drive is missing")
                    shutil.rmtree(link + COPY, ignore_errors=True)  # from a move that was cut off
                    os.makedirs(link + COPY)
                    plan.append((name, link, os.path.realpath(link), link + COPY, set()))
            TOOLS_JOB["total"] = sum(len(files_in(p[2])) for p in plan if p[2])
            for name, _, src, dst, done in plan:
                if src:
                    copy_over(src, dst, ours[name], done)
        cfg = common.load_config()
        if to_drive:
            cfg["tools_on_drive"] = True
            common.save_config(cfg)
        with common.as_retroarch():
            for name, link, src, dst, done in plan:
                if to_drive:
                    if src == link:
                        shutil.rmtree(link + MOVED, ignore_errors=True)
                        os.rename(link, link + MOVED)
                        src = link + MOVED
                    if os.path.islink(link):
                        os.remove(link)
                    os.symlink(dst, link)
                else:
                    os.remove(link)
                    os.rename(dst, link)
                    dst = link
                if src:
                    copy_over(src, dst, ours[name], done)  # anything added while copying
                    for rel in done:
                        os.remove(os.path.join(src, rel))
                    for d, _, _ in os.walk(src, topdown=False):
                        if not os.listdir(d):
                            os.rmdir(d)
                    if src.endswith(MOVED) and os.path.isdir(src):  # links to other folders, say
                        os.rename(src, f"{link}.old{int(time.time())}")
        if not to_drive:
            cfg = common.load_config()
            cfg.pop("tools_on_drive", None)
            common.save_config(cfg)
        common.log(f"emulators, BIOS and artwork moved to the {'drive' if to_drive else 'TV'} "
                   f"({TOOLS_JOB['done']} files)")
    except Exception as e:
        TOOLS_JOB["error"] = str(e)
        common.log(f"moving emulators, BIOS and artwork: {e}")
    finally:
        TOOLS_JOB.update(running=False, current=None)


def game_path(rel, game):
    """Where an installed game's file is now, or None while its drive isn't there."""
    root = root_of(game.get("storage"))
    return os.path.join(root, rel) if root else None


def relocate_playlists():
    """Rewrite playlist paths when a drive with games came back under another letter."""
    games = installs.load_tracked()["games"]
    roots = {s: root_of(s) for s in {g.get("storage") for g in games.values()} | {storage_id()} if s}
    last = common.load_notes(common.LAST_ROOTS)
    moved = {last[s]: r for s, r in roots.items() if r and last.get(s) not in (None, r)}
    now = dict(last, **{s: r for s, r in roots.items() if r})
    if now == last:
        return
    if moved and os.path.isdir(common.PLAYLISTS):
        names = [n for n in os.listdir(common.PLAYLISTS) if n.endswith(".lpl")]
        if os.path.isfile(playing.HISTORY):  # so Resume still finds the last game
            names.append(os.path.relpath(playing.HISTORY, common.PLAYLISTS))
        for name in names:
            path = os.path.join(common.PLAYLISTS, name)
            try:
                with open(path) as f:
                    pl = json.load(f)
            except ValueError:
                continue
            n = 0
            for item in pl.get("items", []):
                new = relocated(item.get("path", ""), games, moved)
                # RetroArch's history names the emulator where it was on the drive.
                m = re.match(r"/tmp/usb/[^/]+/[^/]+/" + tools_base("") + "/cores/([^/]+)$", item.get("core_path") or "")
                core = os.path.join(common.RA, "cores", m[1]) if m else item.get("core_path")
                if (new, core) != (item.get("path", ""), item.get("core_path")):
                    item["path"], n = new, n + 1
                    if m:
                        item["core_path"] = core
            if n:
                common.write_playlist_file(path, pl)
                common.log(f"relocated {n} entries in {name}")
    common.save_notes(common.LAST_ROOTS, now)


def relocated(p, games, moved):
    """A playlist path with the drive's folder of today. Two drives may have
    swapped letters, so a game Parlorcade installed goes by the drive it's on."""
    m = re.match(r"/tmp/usb/[^/]+/[^/]+/" + DRIVE_DIR + "/(.+)", p)
    g = games.get(m[1]) if m else None
    if g and g.get("storage") != "internal":
        return game_path(m[1], g) or p
    for old, new in moved.items():
        if p.startswith(old + "/"):
            return new + p[len(old):]
    return p


def usb_drives():
    """Mounted USB filesystems: uuid, label, mount, size, free."""
    by_dev = {}
    for kind in ("by-uuid", "by-label"):
        d = f"/dev/disk/{kind}"
        if os.path.isdir(d):
            for n in os.listdir(d):
                by_dev.setdefault(os.path.realpath(os.path.join(d, n)), {})[kind] = n
    out = []
    with open("/proc/mounts") as f:
        for line in f:
            src, mnt, fs, opts = line.split()[:4]
            if not mnt.startswith("/tmp/usb/"):
                continue
            mnt = mnt.replace("\\040", " ")
            ids = by_dev.get(src, {})
            if not ids.get("by-uuid"):
                continue
            try:
                v = os.statvfs(mnt)
            except OSError:
                continue
            out.append({"uuid": ids["by-uuid"], "label": ids.get("by-label", "").replace("\\x20", " "),
                        "mount": mnt, "fs": fs, "total": v.f_blocks * v.f_frsize,
                        "free": v.f_bavail * v.f_frsize,
                        # emulators can only load from a drive mounted without noexec
                        "runs_code": "noexec" not in opts.split(",")})
    return out


def space(path):
    """{total, free} bytes where path is, or will be: a new drive has no parlorcade/ yet."""
    while not os.path.isdir(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    v = os.statvfs(path)
    return {"total": v.f_blocks * v.f_frsize, "free": v.f_bavail * v.f_frsize}


def internal_free():
    return space("/media/developer" if os.path.isdir("/media/developer") else common.BASE)
