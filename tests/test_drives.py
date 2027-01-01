# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Drives, what moves between them, and RetroArch's view of them."""
import json, os, tempfile, threading, time, types, unittest

from helpers import HOME, load, read, Storage, write
from parts import common, drives, installs, playing, removal


class Drives(Storage):
    def playlist(self, path, *roms):
        self.file(path, text=json.dumps({"items": [{"path": r, "label": "Game"} for r in roms]}))

    def test_relocate_playlists(self):
        self.cfg["storage_uuid"], self.mounts["A"] = "A", "/tmp/usb/sda/sda1"
        drives.relocate_playlists()
        old = "/tmp/usb/sda/sda1/parlorcade/roms/snes/a.sfc"
        for p in (self.lpl, playing.HISTORY):
            self.playlist(p, old)
        self.mounts["A"] = "/tmp/usb/sdb/sdb1"
        drives.relocate_playlists()
        for p in (self.lpl, playing.HISTORY):
            self.assertEqual(load(p)["items"][0]["path"], old.replace("sda/sda1", "sdb/sdb1"))

    def test_the_emulator_in_the_history_is_found_again(self):
        self.cfg["storage_uuid"], self.mounts["A"] = "A", "/tmp/usb/sda/sda1"
        drives.relocate_playlists()
        game, other = "/tmp/usb/sda/sda1/parlorcade/roms/snes/a.sfc", "/tmp/usb/sda/sda1/mine/cores/b_libretro.so"
        self.playlist(playing.HISTORY, game, game, game, game)
        pl = load(playing.HISTORY)
        for i, core in zip(pl["items"], ("/tmp/usb/sda/sda1/parlorcade/cores/a_libretro.so", "/tmp/usb/sdc/sdc1/parlorcade/cores/a_libretro.so", other, None)):
            i["core_path"] = core
        write(playing.HISTORY, json.dumps(pl))
        self.mounts["A"] = "/tmp/usb/sdb/sdb1"
        drives.relocate_playlists()
        here = os.path.join(common.RA, "cores", "a_libretro.so")
        self.assertEqual([i["core_path"] for i in load(playing.HISTORY)["items"]], [here, here, other, None])

    def test_two_drives_swap_letters(self):
        at = lambda d, n: f"/tmp/usb/{d}/{d}1/parlorcade/roms/nes/{n}.nes"
        self.cfg.update(storage_uuid="A", drives_before=["B"])
        self.mounts.update(A="/tmp/usb/sda/sda1", B="/tmp/usb/sdb/sdb1")
        for u, n in (("A", "a"), ("B", "b")):
            self.track(u, {"path": "", "label": n}, f"nes/{n}.nes", {})
        drives.relocate_playlists()
        self.playlist(self.lpl, at("sda", "a"), at("sdb", "b"))
        self.mounts.update(A="/tmp/usb/sdb/sdb1", B="/tmp/usb/sda/sda1")
        drives.relocate_playlists()
        self.assertEqual([i["path"] for i in load(self.lpl)["items"]], [at("sdb", "a"), at("sda", "b")])

    def test_choosing_another_place_moves_nothing(self):
        a = self.add("A.nes")
        self.usb("U")
        theirs = self.file(self.mounts["U"], "parlorcade", "roms", "nes", "A.nes", text="the owner's own")
        drives.relocate_playlists()
        drives.choose_storage(self.cfg, "U")
        drives.relocate_playlists()
        self.assertEqual(load(self.lpl)["items"][0]["path"], a)
        installs.remove_game("nes/A.nes", installs.load_tracked()["games"]["nes/A.nes"])
        self.assertEqual((os.path.exists(a), read(theirs)), (False, "the owner's own"))

    def test_drives_used_before(self):
        for u in ("A", "B", None, "A"):
            drives.choose_storage(self.cfg, u)
        self.assertEqual((self.cfg["storage_uuid"], self.cfg["drives_before"], drives.used_drives()), ("A", ["B"], ["A", "B"]))

    def tools(self):
        self.cfg["storage_uuid"] = "U"
        self.drv = os.path.join(self.usb("U"), "parlorcade")
        self.file(common.RA, "cores", "a_libretro.so", text="tv")
        self.file(common.RA, "system", "dc", "tv.bin", text="tv")
        self.file(common.RA, "thumbnails", self.NES, "Named_Boxarts", "A.png", text="art")

    def test_artwork_joins_what_is_on_the_drive_already(self):
        self.tools()
        drives.move_tools(True)
        art, at = os.path.join(common.RA, "thumbnails"), os.path.join(self.NES, "Named_Boxarts", "A.png")
        self.assertEqual((os.path.islink(art), drives.files_in(os.path.join(self.drv, "thumbnails"))), (True, [at]))
        # As set up before artwork was part of it: in RetroArch's own folder.
        os.remove(art)
        os.rename(os.path.join(self.drv, "thumbnails"), art)
        drives._tools_retry[0] = 0
        drives.ensure_drive_tools()
        self.assertIsNone(drives.TOOLS_JOB["error"])
        self.assertEqual((os.path.islink(art), read(os.path.join(self.drv, "thumbnails", at)), read(os.path.join(art, at))), (True, "art", "art"))
        self.assertEqual(read(os.path.join(common.RA, "cores", "a_libretro.so")), "tv")

    def test_no_artwork_when_space_runs_out(self):
        from parts import art
        old = art.THUMBS, art.to_png
        self.addCleanup(lambda: (setattr(art, "THUMBS", old[0]), setattr(art, "to_png", old[1])))
        art.THUMBS, art.to_png = os.path.join(common.RA, "thumbnails"), lambda data: b"png"
        import io
        common.api = lambda *a, **k: (200, io.BytesIO(b"jpg"))
        rom = {"name": "G", "path_cover_large": "/c.jpg", "merged_screenshots": ["/s.jpg"]}
        for free, n in ((drives.TOOLS_HEADROOM - 1, 0), (drives.TOOLS_HEADROOM, 2)):
            drives.space = lambda p: {"total": 1, "free": free}
            art.sync_thumbnails("t", rom, "nes")
            self.assertEqual(len(drives.files_in(art.THUMBS)), n)

    def test_moving_keeps_what_was_on_the_drive(self):
        self.tools()
        mine = self.file(self.drv, "system", "dc", "mine.bin", text="mine")
        self.file(self.drv, "system", "dc", "tv.bin", text="mine too")
        drives.move_tools(True)
        self.assertIsNone(drives.TOOLS_JOB["error"])
        self.assertEqual((read(mine), read(os.path.join(common.RA, "system", "dc", "tv.bin"))), ("mine", "tv"))
        self.assertEqual(read(os.path.join(self.drv, "system", "dc", "tv.bin.old")), "mine too")
        self.assertEqual(sorted(os.listdir(common.RA)), ["cores", "playlists", "system", "thumbnails"])
        self.assertTrue(self.cfg["tools_on_drive"] and os.path.islink(os.path.join(common.RA, "cores")))
        drives.move_tools(False)
        self.assertIsNone(drives.TOOLS_JOB["error"])
        self.assertFalse(os.path.islink(os.path.join(common.RA, "system")) or "tools_on_drive" in self.cfg)
        self.assertEqual(sorted(drives.files_in(os.path.join(common.RA, "system"))), ["dc/mine.bin", "dc/tv.bin", "dc/tv.bin.old"])
        self.assertEqual(drives.files_in(self.drv), [])

    def go_back(self):
        """What the main loop does, with its thread finished."""
        before = set(threading.enumerate())
        drives.ensure_drive_tools()
        for t in set(threading.enumerate()) - before:
            t.join()

    def test_a_reinstall_puts_tools_back_on_the_drive(self):
        self.tools()
        cores = os.path.join(common.RA, "cores")
        self.cfg["tools_go_back"] = True
        drive = self.mounts.pop("U")
        self.go_back()  # not plugged in yet
        self.assertTrue(self.cfg["tools_go_back"] and not os.path.islink(cores))
        self.mounts["U"] = drive
        playing.retroarch_started = lambda: 1
        self.go_back()
        self.assertFalse(os.path.islink(cores))
        playing.retroarch_started = lambda: None
        info, drives.tools_info = drives.tools_info, lambda: {"drive_why": None}
        real = drives.shutil.copyfile

        def pulled_out(a, b):
            self.assertTrue(drives.tools_moving())
            drives.tools_go_back()  # asked again meanwhile: nothing happens
            self.assertTrue(self.cfg["tools_go_back"])
            self.mounts.pop("U")
            raise OSError("the drive was pulled out")
        try:
            drives.shutil.copyfile = pulled_out
            self.go_back()
            self.assertTrue(self.cfg["tools_go_back"] and read(os.path.join(cores, "a_libretro.so")) == "tv")
            drives.shutil.copyfile, self.mounts["U"] = real, drive
            self.go_back()
        finally:
            drives.shutil.copyfile, drives.tools_info = real, info
        self.assertTrue(os.path.islink(cores) and self.cfg["tools_on_drive"])
        self.assertNotIn("tools_go_back", self.cfg)
        self.assertIsNone(drives.tools_moving())
        self.assertEqual(read(os.path.join(cores, "a_libretro.so")), "tv")

    def test_tools_stay_when_the_drive_cannot_take_them(self):
        self.tools()
        self.cfg["tools_go_back"] = True
        info, drives.tools_info = drives.tools_info, lambda: {"drive_why": "There isn't enough room on the drive."}
        try:
            self.go_back()
        finally:
            drives.tools_info = info
        self.assertFalse(os.path.islink(os.path.join(common.RA, "cores")) or "tools_go_back" in self.cfg)

    def test_a_move_cut_off_at_any_file(self):
        real = drives.shutil.copyfile
        for to_drive in (True, False):
            for stop in range(2):
                self.tearDown()
                self.setUp()
                self.tools()
                if not to_drive:
                    drives.move_tools(True)
                left = [stop]

                def copy(a, b):
                    if not left[0]:
                        write(b, "ha")
                        raise OSError("the drive was pulled out")
                    left[0] -= 1
                    return real(a, b)
                drives.shutil.copyfile = copy
                try:
                    drives.move_tools(to_drive)
                finally:
                    drives.shutil.copyfile = real
                self.assertIn("pulled out", drives.TOOLS_JOB["error"])
                self.assertEqual(os.path.islink(os.path.join(common.RA, "cores")), not to_drive)
                for again in (False, True):  # still whole, and the same move works the next time
                    if again:
                        drives.move_tools(to_drive)
                        self.assertIsNone(drives.TOOLS_JOB["error"])
                    self.assertEqual(read(os.path.join(common.RA, "cores", "a_libretro.so")), "tv")
                    self.assertEqual(read(os.path.join(common.RA, "system", "dc", "tv.bin")), "tv")
                self.assertEqual(os.path.islink(os.path.join(common.RA, "cores")), to_drive)

    def test_the_power_goes_between_the_folder_and_the_link(self):
        self.tools()
        real = drives.os.symlink

        def cut(*a):
            raise OSError("power cut")
        drives.os.symlink = cut
        try:
            drives.move_tools(True)
        finally:
            drives.os.symlink = real
        drives._tools_retry[0] = 0
        drives.ensure_drive_tools()
        self.assertEqual(read(os.path.join(common.RA, "cores", "a_libretro.so")), "tv")
        self.assertEqual(read(os.path.join(common.RA, "system", "dc", "tv.bin")), "tv")
        self.assertEqual(sorted(os.listdir(common.RA)), ["cores", "playlists", "system", "thumbnails"])


class JailMount(unittest.TestCase):
    """RetroArch's jail sees the drive's parlorcade folder through a bind mount:
    one, never a pile, and only our own is ever taken away."""
    def setUp(self):
        import subprocess
        self.tmp = tempfile.mkdtemp(dir=HOME)
        self.mnt, self.jail = os.path.join(self.tmp, "usb"), os.path.join(self.tmp, "jail")
        self.target, self.folder = self.jail + self.mnt, self.mnt + "/parlorcade"
        self.inside = self.target + "/parlorcade"
        self.calls, self.stacks, self.drive, self.n, self.fails_at = [], {self.target: [], self.inside: []}, 1, 100, None
        self.plugged, self.unplug_at = True, None
        os.makedirs(self.folder)
        os.makedirs(self.target)
        real_stat = os.stat

        def fake_stat(p, *a, **k):
            """Which filesystem is on the drive, and on the folder in the jail."""
            top = lambda t: self.stacks[t][-1][1] if self.stacks[t] else None
            if p == self.inside:
                dev = top(self.inside) or top(self.target)
                if dev is None:
                    raise FileNotFoundError(p)
                return types.SimpleNamespace(st_dev=dev)
            return types.SimpleNamespace(st_dev=self.drive) if p == self.mnt else real_stat(p, *a, **k)

        def run(cmd, **k):
            what = "umount" if cmd[0] == "umount" else "ro" if "remount" in cmd[-2] else "bind" if "--bind" in cmd else "disk"
            self.calls.append(what)
            if what == self.unplug_at:
                self.plugged, self.drive = False, 5  # its folder is the TV's own now
            if what == self.fails_at or what == "bind" and not self.plugged:
                return subprocess.CompletedProcess(cmd, 1, "", "no")
            if what == "umount":
                self.stacks[cmd[-1]].pop()
                if cmd[-1] == self.target:
                    os.rmdir(self.inside)
            elif what != "ro":
                self.mount(cmd[-1], self.drive if what == "bind" else 77)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        for o, k, v in ((drives, "JAIL", self.jail), (drives, "MOUNTS", self.tmp + "/mounts.json"), (drives, "storage_mount", lambda c=None: self.mnt if self.plugged else None),
                        (drives, "mounts", lambda: [("1 / /dev/sda1", self.mnt)] * self.plugged
                         + [(f"{n} {'/ parlorcade' if dev == 77 else '/ /dev/sdb1' if dev == 9 else '/parlorcade /dev/sda1'}", t)
                            for t in (self.target, self.inside) for n, dev in self.stacks[t]]),
                        (drives, "seen_at", lambda p: ("1" if p == self.mnt else self.stacks[p][-1][0]) if self.stacks.get(p) or p == self.mnt and self.plugged else None),
                        (common, "load_config", lambda: {"storage_uuid": "U"}), (common, "read_text", lambda p: "boot 1\n"),
                        (os.path, "ismount", lambda p: p == self.jail + "/tmp" or p == self.mnt and self.plugged), (os, "stat", fake_stat), (subprocess, "run", run)):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        self.addCleanup(drives._jail_retry.clear)

    def mount(self, where, dev):
        self.n += 1
        self.stacks[where].append((str(self.n), dev))

    def tick(self, times=1):
        for _ in range(times):
            drives._jail_retry.clear()
            drives.ensure_jail_mount()

    def left(self):
        return len(self.stacks[self.target]), len(self.stacks[self.inside])

    def test_binds_the_folder_once(self):
        self.tick(5)
        self.assertEqual((self.calls, self.left()), (["disk", "bind", "ro"], (1, 1)))
        removal.unbind_jail()
        self.assertEqual((self.left(), drives.our_mounts()["ours"]), ((0, 0), {}))

    def test_not_before_theres_a_folder_nor_through_a_link(self):
        os.rmdir(self.folder)
        self.tick()
        os.symlink("/etc", self.folder)
        self.tick()
        self.assertEqual(self.calls, [])

    def test_a_link_in_the_jail_is_not_followed(self):
        elsewhere = os.path.join(self.tmp, "etc")
        os.makedirs(elsewhere)
        os.rmdir(self.target)
        os.symlink(elsewhere, self.target)
        self.tick()
        self.assertEqual((self.calls, os.listdir(elsewhere)), ([], []))

    def test_replaces_our_own_stale_bind(self):
        self.tick()
        self.drive = 2  # unplugged, and another drive got its letter
        self.tick(2)
        self.assertEqual((self.left(), self.stacks[self.inside][0][1]), ((1, 1), 2))

    def test_lets_go_of_an_unplugged_drive(self):
        self.tick()
        self.plugged = False
        self.fails_at = "umount"
        self.tick()
        self.assertEqual(self.left(), (1, 1))  # tried again on the next tick
        self.fails_at = None
        self.tick()
        self.assertEqual((self.left(), drives.our_mounts()["ours"]), ((0, 0), {}))
        self.mount(self.target, 9)  # someone else's stays
        self.tick()
        self.assertEqual(self.left(), (1, 0))
        self.stacks[self.target].clear()
        self.plugged = True
        self.tick()
        self.assertEqual(self.left(), (1, 1))

    def test_unplugged_while_its_being_bound(self):
        for self.unplug_at in ("disk", "ro"):
            drives.ensure_jail_mount()
            self.assertEqual((self.left(), drives._jail_retry), ((0, 0), {}), self.unplug_at)
            self.unplug_at, self.plugged, self.drive = None, True, 1
            drives.ensure_jail_mount()  # back already: no waiting a minute
            self.assertEqual(self.left(), (1, 1))
            removal.unbind_jail()

    def test_waits_a_minute_after_a_failure_unless_its_replugged(self):
        self.fails_at = "bind"
        drives.ensure_jail_mount()
        drives.ensure_jail_mount()
        self.assertEqual(self.calls.count("bind"), 1)
        self.fails_at, self.plugged = None, False
        drives.ensure_jail_mount()
        self.plugged = True
        drives.ensure_jail_mount()
        self.assertEqual(self.left(), (1, 1))

    def test_a_drive_that_fails_doesnt_hold_up_another(self):
        drives._jail_retry["/tmp/usb/sdz/sdz1"] = time.monotonic() + 60
        ismount = os.path.ismount
        os.path.ismount = lambda p: p == "/tmp/usb/sdz/sdz1" or ismount(p)
        drives.ensure_jail_mount()
        self.assertEqual(self.left(), (1, 1))

    def test_a_step_that_fails_leaves_nothing(self):
        for self.fails_at in ("disk", "bind", "ro"):
            self.tick(2)
            self.assertEqual((self.left(), drives.our_mounts()["ours"]), ((0, 0), {}), self.fails_at)

    def test_a_drive_thats_there_already_is_left_alone(self):
        self.mount(self.target, 1)  # webOS did it, or the owner
        self.tick()
        removal.unbind_jail()
        self.assertEqual((self.calls, self.left()), ([], (1, 0)))

    def test_someone_elses_mount_is_left_alone(self):
        self.mount(self.target, 9)  # another filesystem, in the drive's place
        self.tick(3)
        removal.unbind_jail()
        self.assertEqual((self.calls, self.left()), ([], (1, 0)))
        self.stacks[self.target].clear()  # theirs is gone, so ours goes there
        self.tick()
        self.mount(self.inside, 1)  # and then someone mounts on top of ours
        removal.unbind_jail()
        self.assertEqual(self.left(), (1, 2))

    def test_a_mount_over_ours_hides_it(self):
        self.tick()
        seen = drives.seen_at
        drives.seen_at = lambda p: "9" if p.startswith(self.jail) else seen(p)  # a boot script mounted all of /tmp/usb
        removal.unbind_jail()
        self.assertEqual((self.calls.count("umount"), drives.our_mounts()["ours"]), (0, {}))

    def test_a_number_the_kernel_gave_out_again(self):
        self.tick()
        n = self.stacks[self.target][0][0]
        self.stacks[self.inside].clear()
        self.stacks[self.target][:] = [(n, 9)]  # ours is gone, and a boot script's got its number
        for noted in (None, {self.target: n}):  # as noted now, and by 2026.12.7
            if noted:
                common.save_notes(drives.MOUNTS, {"boot": "boot 1", "ours": noted})
            removal.unbind_jail()
            self.assertEqual((self.calls.count("umount"), self.left()), (0, (1, 0)))

    def test_our_mounts_from_before_an_update(self):
        self.tick()
        kept = drives.our_mounts()
        common.save_notes(drives.MOUNTS, dict(kept, ours={t: m.split()[0] for t, m in kept["ours"].items()}))
        removal.unbind_jail()  # noted by number alone
        self.assertEqual(self.left(), (0, 0))

    def test_our_disk_is_not_a_drive(self):
        self.tick()
        self.assertTrue(drives.plugged_in(self.mnt))
        stat = os.stat  # the drive is gone, and our disk is there too, as /tmp/usb is one and the same
        os.stat = lambda p, *a, **k: types.SimpleNamespace(st_dev=77) if p in (self.mnt, self.target) else stat(p, *a, **k)
        self.assertFalse(drives.plugged_in(self.mnt))

    def test_a_mount_from_before_a_restart_isnt_ours(self):
        self.tick()
        common.read_text = lambda p: "boot 2\n"
        removal.unbind_jail()  # the same number, another start of the TV
        self.assertEqual(self.left(), (1, 1))


if __name__ == "__main__":
    unittest.main()
