# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""What setup and This TV show, and the report on a TV."""
import os, re

from . import (achievements, aside, common, conflicts, drives, emulators, installs, playing, retroarch,
               server)


def setup_info():
    cfg = common.load_config()
    have = set(emulators.installed_cores())
    choices = emulators.core_choices(common.load_state().get("access_token"))
    want = [c["core"] for c in choices if not c["skipped"]]
    kept = aside.sets()
    return {
        "saves_aside": {"count": len(kept), "size": sum(s["size"] for s in kept)},
        "conflicts": len(conflicts.questions()) if common.took_over() else 0,
        "version": common.VERSION, "preview": common.PREVIEW, "server": common.SERVER or None, "name": server.tv_name(),
        "setup_done": bool(cfg.get("setup_done")),
        "storage": {"uuid": cfg.get("storage_uuid"), "drives": drives.usb_drives(),
                    "internal": drives.internal_free(), "tools_on_drive": bool(cfg.get("tools_on_drive")),
                    "games": len(installs.load_tracked()["games"])},
        "tools": drives.tools_info(cfg),
        "cores": {"wanted": len(want), "missing": [c for c in want if c not in have],
                  "choices": [c for c in choices if c["core"] not in have],  # what setup offers
                  "builds": emulators.builds(), "job": dict(emulators.CORE_JOB)},
        "retroarch": dict(retroarch.retroarch_status(), connected=common.took_over()),
        "achievements": {"signed_in": bool(achievements.cheevos_load().get("token")),
                         "username": achievements.cheevos_load().get("username")},
    }


# ---- Report ------------------------------------------------------------------
# What a "Tested TV" issue needs: the TV's model, chip and versions, and which
# parts of Parlorcade work on it. Shown on the TV in full, and sent by nobody
# but its owner (the app makes a QR code of a filled-in form). So: no names,
# addresses, accounts or games in here.

ARM_PARTS = {"0xd03": "Cortex-A53", "0xd04": "Cortex-A35", "0xd05": "Cortex-A55", "0xd07": "Cortex-A57",
             "0xd08": "Cortex-A72", "0xd09": "Cortex-A73", "0xd0a": "Cortex-A75", "0xd0b": "Cortex-A76",
             "0xc07": "Cortex-A7", "0xc09": "Cortex-A9", "0xc0d": "Cortex-A17", "0xc0f": "Cortex-A15"}


def cpu_text(cpuinfo, possible):
    """"4x Cortex-A76" from /proc/cpuinfo and /sys/.../cpu/possible ("0-3"):
    cpuinfo leaves out cores that are switched off at the moment."""
    parts = sorted(set(re.findall(r"^CPU part\s*:\s*(\S+)", cpuinfo, re.M)))
    names = " + ".join(ARM_PARTS.get(p, "ARM part " + p) for p in parts) or "unknown CPU"
    n = sum(int(b or a) - int(a) + 1 for a, b in re.findall(r"(\d+)(?:-(\d+))?", possible))
    return f"{n}x {names}" if n else names


def tv_report():
    import platform
    tv = common.luna("luna://com.webos.service.tv.systemproperty/getSystemInfo",
                     {"keys": ["modelName", "sdkVersion", "firmwareVersion", "boardType"]})
    mem = re.search(r"^MemTotal:\s*(\d+)", common.read_text("/proc/meminfo"), re.M)
    chip = [str(tv.get("boardType") or "unknown chip").split("_")[0],
            cpu_text(common.read_text("/proc/cpuinfo"), common.read_text("/sys/devices/system/cpu/possible"))]
    if mem:
        chip.append(f"{int(mem.group(1)) / 1e6:.1f} GB memory")
    chip.append(f"{platform.machine()} kernel {'.'.join(platform.release().split('.')[:2])}")
    romm = None
    if common.SERVER:
        try:
            code, hb = common.api("GET", "/api/heartbeat")
            romm = (hb.get("SYSTEM") or {}).get("VERSION") if code == 200 else None
        except Exception:
            pass  # reported as not answering
    ra, info = retroarch.retroarch_status(), setup_info()
    vers = [f"Parlorcade {common.VERSION}", f"RetroArch {ra['version']}" if ra["version"] else "no RetroArch",
            f"RomM {romm}" if romm else "RomM not answering",
            f"Homebrew Channel {retroarch.app_version('org.webosbrew.hbchannel') or 'unknown'}",
            f"Python {platform.python_version()}"]
    with common.LOCK:
        games = installs.load_tracked()["games"]
    where = "in the TV"
    if info["storage"]["uuid"]:
        mnt = drives.storage_mount()
        fs = next((l.split()[2] for l in common.read_text("/proc/mounts").splitlines()
                   if mnt and l.split()[1] == mnt), None)
        where = f"on a USB drive ({fs})" if fs else "on a USB drive that isn't plugged in"
    wanted, missing = info["cores"]["wanted"], len(info["cores"]["missing"])
    checks = [["Paired", bool(common.load_state().get("access_token"))],
              ["Starts with the TV", os.access("/var/lib/webosbrew/init.d/60-parlorcade", os.X_OK)],
              ["RetroArch set up", ra["installed"] and common.connected()],
              ["Emulators", f"{wanted - missing} of {wanted}" + (", nightly" if info["cores"]["builds"] == "nightly" else ""), not missing],
              ["Games", f"{len(games)} {where}", "isn't plugged" not in where]]
    totals = playing.history()["totals"]
    played = sorted({g["playlist"] for g in games.values()
                     if totals.get(str(g.get("rom_id")), {}).get("ms", 0) >= 60000})
    return {"tv": str(tv.get("modelName") or "unknown").split(".")[0],
            "system": f"webOS {tv.get('sdkVersion') or 'unknown'}, firmware {tv.get('firmwareVersion') or 'unknown'}",
            "chip": ", ".join(chip), "versions": ", ".join(vers),
            "checks": [[c[0], ("yes" if c[1] else "no") if isinstance(c[1], bool) else c[1], bool(c[-1])]
                       for c in checks],
            "played": ", ".join(system_name(p) for p in played)[:160]}


def system_name(playlist):
    """"Nintendo - Game Boy" is "Game Boy", but "64" needs its maker: "Commodore 64"."""
    maker, name = playlist.split(" - ")[0], playlist.split(" - ")[-1]
    return f"{maker} {name}" if len(name) <= 5 and maker != name else name
