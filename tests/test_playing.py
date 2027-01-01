# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Starting a game, and what's known while it runs."""
import json, os, re, subprocess, tempfile, time, unittest

from helpers import HOME, load, read, write
from parts import achievements, appapi, common, drives, installs, launching, netplay, playing


class Lan(unittest.TestCase):
    def packet(self, magic=b"RANS", nick=b"Anonymous", port=55435, pw=0):
        return netplay.LAN_PACKET.pack(magic, 0x85A79D9C, port, pw, nick, b"unix", b"FCEUmm", b"(SVN)",
                                  b"1.22.2", b"Super Mario Bros. 3 (USA)", b"N/A")

    def test_host(self):
        self.assertEqual(netplay.LAN_PACKET.size, 688)
        r = netplay.lan_room(self.packet(pw=1), "192.0.2.67")
        self.assertEqual((r["id"], r["label"], r["game_crc"], r["core_name"], r["has_password"]),
                         ("lan:192.0.2.67:55435", "192.0.2.67", "85A79D9C", "FCEUmm", True))
        self.assertEqual(netplay.lan_room(self.packet(nick=b"Pocket"), "192.0.2.67")["label"], "Pocket")

    def test_not_a_host(self):
        self.assertIsNone(netplay.lan_room(b"RANQ", "192.0.2.67"))
        self.assertIsNone(netplay.lan_room(self.packet(magic=b"XXXX"), "192.0.2.67"))
        self.assertIsNone(netplay.lan_room(self.packet(port=0), "192.0.2.67"))

    def test_doubles(self):
        lan = netplay.lan_room(self.packet(), "192.0.2.67")
        same = dict(lan, id=7, ip="203.0.113.9", game_crc="85a79d9c")
        other = dict(same, id=8, username="Someone")
        self.assertEqual(netplay.without_doubles([same, other], [lan]), [other])


class Trailer(unittest.TestCase):
    def test_says_what_is_missing(self):
        luna, api, state, preview = common.luna, common.api, common.load_state, common.PREVIEW
        common.PREVIEW = False
        common.api = lambda *a, **k: (200, {"id": 7, "youtube_video_id": "abc"})
        common.load_state = lambda: {"access_token": "t", "device_id": "d"}
        answers = {}
        common.luna = lambda uri, payload: answers[uri.rsplit("/", 1)[1]]
        try:
            for launch, info, said in (({"returnValue": False, "errorText": "not exist"}, {"returnValue": False}, "isn't on this TV"),
                                       ({"returnValue": False, "errorText": "busy"}, {"returnValue": True}, "didn't open"),
                                       ({}, {}, "didn't open")):  # no answer isn't "not installed"
                answers.update(launch=launch, getAppInfo=info)
                code, got = appapi.app_route("POST", "/app/trailer", {}, {"rom_id": 7})
                self.assertEqual(code, 502)
                self.assertIn(said, got["error"])
        finally:
            common.luna, common.api, common.load_state, common.PREVIEW = luna, api, state, preview


class Launching(unittest.TestCase):
    """RetroArch is opened on a game by a script that's only over its program for that one launch."""
    def setUp(self):
        self.app = os.path.join(tempfile.mkdtemp(dir=HOME), "it's $HOME")
        os.makedirs(self.app + "/.config")
        self.calls, self.over = [], False
        for o, k, v in ((common, "APP", self.app), (launching, "PROGRAM", self.app + "/retroarch"), (launching, "SCRIPT", self.app + "/start-game.sh"),
                        (launching, "OPENS_WITHIN", 0.2), (launching, "ready_jail", lambda: self.calls.append("jail")),
                        (launching, "ours_over", lambda: self.over), (launching, "script_runs", lambda: self.over),
                        (drives, "mount_cmd", self.mount), (common, "luna", self.luna)):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        self.answer = {"returnValue": True}

    def mount(self, *cmd):
        self.over = cmd[0] == "mount"
        self.calls.append(cmd[0])

    def luna(self, uri, body):
        self.calls.append(uri.rsplit("/", 1)[1])
        return self.answer if uri.endswith("/launch") else {}

    def program(self, text):
        write(launching.PROGRAM, text)
        os.chmod(launching.PROGRAM, 0o755)

    def test_the_script(self):
        args = ["-L", "/c/x.so", """/roms/It's a "game" $(rm -rf x) `y` & more; 100% \\.nes"""]
        self.program(launching.script(args))  # as it is while the mount is there
        p = subprocess.Popen(["/bin/sh", launching.PROGRAM, '{"nid":"com.retroarch.webos"}'], stdout=subprocess.PIPE, text=True)
        time.sleep(0.4)
        self.assertIsNone(p.poll())  # it waits
        real = launching.PROGRAM + ".new"
        write(real, '#!/bin/sh\nprintf "%s\\n" "$0" "$@"\n')
        os.chmod(real, 0o755)
        os.replace(real, launching.PROGRAM)
        self.assertEqual(p.communicate(timeout=5)[0].splitlines(), [launching.PROGRAM] + args)

    def test_the_script_outwaits_the_service(self):
        launching.OPENS_WITHIN = 30
        tries = re.search(r'"\$n" -lt (\d+)', launching.script([]))[1]
        self.assertGreater(int(tries) * 0.1, launching.OPENS_WITHIN)

    def test_the_mount_is_only_there_for_the_launch(self):
        self.program("\x7fELF")
        self.assertTrue(launching.start(["x"]))
        self.assertEqual(self.calls, ["jail", "running", "mount", "launch", "umount"])
        self.answer = {}
        self.assertFalse(launching.start(["x"]))
        self.answer = {"returnValue": True}
        launching.script_runs = lambda: False
        self.assertFalse(launching.start(["x"]))
        self.assertEqual((self.over, self.calls[-1], read(launching.PROGRAM)), (False, "umount", "\x7fELF"))
        common.luna = lambda *a: (_ for _ in ()).throw(OSError("bus"))
        self.over = True  # left by a service that was cut off
        with self.assertRaises(OSError):
            launching.start(["x"])
        self.assertFalse(self.over)

    def test_the_launcher_of_before(self):
        kept = launching.PROGRAM + ".bin"
        undo, log = (self.app + "/.config/" + n for n in ("parlorcade-undo", "parlorcade-launch.log"))
        for now, sign, after in (("#!/bin/sh\n# Copyright (C) 2026 Parlorcade contributors\n", undo, "\x7fELF old"),
                                 ("\x7fELF new", undo, "\x7fELF new"),  # RetroArch was updated
                                 ("\x7fELF new", log, "\x7fELF new"),
                                 ("\x7fELF new", None, None),           # someone else's copy
                                 (None, None, "\x7fELF old"),           # the power went between two steps
                                 ("#!/bin/sh\n# someone else's\n", undo, None)):
            for p in (kept, launching.PROGRAM):
                if os.path.exists(p):
                    os.remove(p)
            write(kept, "\x7fELF old")
            for p in (undo, log):
                if os.path.exists(p):
                    os.remove(p)
            if sign:
                write(sign, "")
            if now:
                self.program(now)
            launching.own_program()
            self.assertEqual((read(launching.PROGRAM), os.path.exists(kept)), (after or now, after is None))
            self.assertEqual(any(map(os.path.exists, (undo, log))), bool(sign and after is None))


class NowPlaying(unittest.TestCase):
    """Which game RetroArch is running, however it was started."""
    def setUp(self):
        d = tempfile.mkdtemp(dir=HOME)
        self.argv, self.maps, self.started = [], "", 1000
        for o, k, v in ((playing, "HISTORY", d + "/history.lpl"), (installs, "TRACKED", d + "/installed.json"),
                        (playing, "retroarch_proc", lambda: (self.started, ["/x/retroarch"] + self.argv, 5)),
                        (common, "read_text", lambda p: self.maps if p == "/proc/5/maps" else "")):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        game = lambda n: {"rom_id": n, "playlist": "NES", "entry": {"path": f"/usb/{n}.nes"}}
        installs.save_tracked({"games": {f"nes/{n}.nes": game(n) for n in (1, 2)}, "unfinished": {}})
        self.history(900, 1, 2)

    def history(self, at, *roms):
        write(playing.HISTORY, json.dumps({"items": [{"path": f"/usb/{n}.nes", "core_path": "/ra/cores/a_libretro.so"} for n in roms]}))
        os.utime(playing.HISTORY, (at, at))

    def core(self, name):
        self.maps = f"b6f0-b6f1 r-xp 00000000 08:01 12  /lib/libc.so.6\nb500-b600 r-xp 00000000 08:01 34  /tmp/usb/sda/sda1/parlorcade/cores/{name}\n"

    def test_started_from_parlorcade(self):
        self.argv = ["-L", "/ra/cores/a_libretro.so", "/usb/2.nes"]
        self.core("a_libretro.so")
        self.assertEqual(playing.playing_rom(), 2)
        common.write_playlist_file(playing.HISTORY, load(playing.HISTORY))  # corrected after a replug: that's no new game
        self.assertEqual((playing.playing_rom(), os.path.getmtime(playing.HISTORY)), (2, 900))
        self.history(1100, 1, 2)  # and then another one from RetroArch's menu
        self.assertEqual(playing.playing_rom(), 1)

    def test_started_from_retroarch(self):
        self.argv = ['{"@system_native_app":true,"nid":"com.retroarch.webos"}']  # what webOS passes
        self.assertIsNone(playing.playing_rom())  # its menu
        self.core("a_libretro.so")  # the last game again: the history stays as it was
        self.assertEqual(playing.playing_rom(), 1)
        self.core("b_libretro.so")  # another emulator, with nothing known yet
        self.assertIsNone(playing.playing_rom())
        self.history(1100, 2, 1)
        self.assertEqual(playing.playing_rom(), 2)
        os.remove(playing.HISTORY)
        self.assertIsNone(playing.playing_rom())


class FreshUnlocks(unittest.TestCase):
    """What a game earned shows before RomM knows, and only for the right account."""
    LOG = ("[INFO] [RCHEEVOS] Zoe logged in successfully\n"
           "[INFO] [RCHEEVOS] Identified game: 228 \"Super Mario World\" (cdd3)\n"
           "[INFO] [RCHEEVOS] You have 0 of 89 achievements unlocked\n"
           "[INFO] [RCHEEVOS] Awarding achievement 341: Unleash The Dragon\n"
           "[INFO] [RCHEEVOS] Achievement 341 awarded, new score: 321\n"
           "[INFO] [RCHEEVOS] Awarding achievement 342: Giddy Up!\n")

    def setUp(self):
        tmp = tempfile.mkdtemp(dir=HOME)
        self.saved = (common.RA_LOG, achievements.FRESH, achievements.RA_INDEX, achievements.romm_me)
        common.RA_LOG = os.path.join(tmp, "ra.log")
        achievements.FRESH, achievements.RA_INDEX = os.path.join(tmp, "unlocks.json"), os.path.join(tmp, "index.json")
        self.me = {"ra_username": "zoe", "ra_progression": {"results": [
            {"rom_ra_id": 228, "earned_achievements": [{"ra_id": 300, "date": "2026-01-01 10:00:00"}]}]}}
        achievements.romm_me = lambda token: self.me
        achievements.NEWS["titles"] = []

    def tearDown(self):
        common.RA_LOG, achievements.FRESH, achievements.RA_INDEX, achievements.romm_me = self.saved
        achievements.NEWS["titles"] = []

    def news(self):
        return appapi.just_unlocked(None)[1]["titles"]

    def test_shown_until_romm_has_them(self):
        write(common.RA_LOG, self.LOG)
        achievements.read_unlocks(7)
        self.assertEqual(self.news(), ["Unleash The Dragon", "Giddy Up!"])
        self.assertEqual(self.news(), [])  # said once
        achievements.read_unlocks(7)
        self.assertEqual(self.news(), [])  # the same log isn't read again
        self.assertEqual(achievements.ra_index_load()["map"], {"228": 7})
        self.assertEqual(set(achievements.progress("t")[228]), {300, 341, 342})
        rom = {"ra_id": 228, "merged_ra_metadata": {"achievements": [
            {"ra_id": i, "title": str(i), "points": 5} for i in (300, 341, 342, 343)]}}
        self.assertEqual(achievements.rom_achievements(rom, "t")["earned"], 3)
        # RomM catches up with one: its time counts, and the TV's record goes.
        self.me["ra_progression"]["results"][0]["earned_achievements"].append({"ra_id": 341, "date": "2026-01-02 09:00:00"})
        self.assertEqual(achievements.progress("t")[228][341], "2026-01-02 09:00:00")
        self.assertEqual([u["ra_id"] for u in achievements.fresh_load()["unlocks"]], [342])

    def test_another_account_in_romm(self):
        write(common.RA_LOG, self.LOG)
        achievements.read_unlocks(7)
        self.me["ra_username"] = "someone-else"
        self.assertEqual(set(achievements.progress("t")[228]), {300})
        self.assertEqual(len(achievements.fresh_load()["unlocks"]), 2)  # kept, in case that changes

    def test_nothing_earned_or_no_log(self):
        achievements.read_unlocks(7)
        write(common.RA_LOG, "[INFO] [RCHEEVOS] Zoe logged in successfully\n[INFO] fine\n")
        achievements.read_unlocks(7)
        self.assertEqual(self.news(), [])

    def test_a_damaged_record_is_started_over(self):
        write(common.RA_LOG, self.LOG)
        write(achievements.FRESH, "[]")
        self.assertEqual(set(achievements.progress("t")[228]), {300})
        achievements.read_unlocks(7)
        self.assertEqual(len(self.news()), 2)


class LaunchProblem(unittest.TestCase):
    def setUp(self):
        self.log, common.RA_LOG = common.RA_LOG, os.path.join(tempfile.mkdtemp(dir=HOME), "ra.log")

    def tearDown(self):
        common.RA_LOG = self.log

    def test_missing_bios(self):
        write(common.RA_LOG, "[INFO] starting\n[libretro ERROR] cdimono1.zip NOT FOUND (tried in same_cdi cdimono1)\n"
                         "[ERROR] [Content] Failed to load content.\n")
        p = playing.launch_problem(2, "Alice")
        self.assertIn("BIOS", p["why"])
        self.assertEqual(p["detail"][0], "cdimono1.zip NOT FOUND (tried in same_cdi cdimono1)")

    def test_crash_without_words(self):
        write(common.RA_LOG, "[INFO] starting\n")
        self.assertIn("crashed", playing.launch_problem(3, "X")["why"])

    def test_ignores_optional_files_once_it_ran(self):
        write(common.RA_LOG, "OPTIONAL vmpega.rom NOT FOUND (tried in cdimono1)\n"
                         "[ERROR] [Environ] GET_VARIABLE: same_cdi_nobuffer - Invalid value.\n"
                         "[INFO] [Runtime] Content ran for a total of: 00 hours, 00 minutes, 21 seconds.\n")
        self.assertIsNone(playing.launch_problem(21, "Alice"))
        write(common.RA_LOG, "OPTIONAL vmpega.rom NOT FOUND (tried in cdimono1)\n")
        self.assertNotIn("BIOS", playing.launch_problem(3, "Alice")["why"])

    def test_played_a_while(self):
        write(common.RA_LOG, "[ERROR] some harmless error\n")
        self.assertIsNone(playing.launch_problem(600, "X"))
        write(common.RA_LOG, "[INFO] fine\n")
        self.assertIsNone(playing.launch_problem(30, "X"))


if __name__ == "__main__":
    unittest.main()
