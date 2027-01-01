# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sending saves to RomM, and fetching newer ones."""
import io, os, shutil, tempfile, unittest
import urllib.error

from helpers import CloudSync, HOME, load, read, write
from parts import achievements, aside, common, drives, emulators, installs, launching, netplay, playing, relay, saves, server


class Sync(CloudSync):
    """New saves are sent after a game, and fetched before one."""
    def test_a_save_is_sent_when_retroarch_has_closed(self):
        ra = self.tv()
        self.with_rights()
        self.synced(ra, "saves/S/Game.srm", "old")
        self.assertEqual(saves.send_saves(), [])
        write(os.path.join(ra, "saves/S/Game.srm"), "new")
        write(os.path.join(ra, "saves/S/Game 2.srm"), "first")
        write(os.path.join(ra, "saves/PCSX-ReARMed/pcsx-card2.mcd"), "card")
        self.assertEqual(saves.send_saves(), ["saves/PCSX-ReARMed/pcsx-card2.mcd", "saves/S/Game 2.srm", "saves/S/Game.srm"])
        self.assertEqual((self.store["saves/S/Game.srm"], self.store["saves/S/Game 2.srm"]), (b"new", b"first"))
        self.assertEqual(self.store["config/parlorcade-saves/saves/PCSX-ReARMed/pcsx-card2.mcd"], b"card")
        # RetroArch's record knows, so another device's next save is no conflict.
        self.assertEqual(saves.by_path(load(saves.MANIFEST)), saves.on_tv())
        self.assertEqual(saves.send_saves(), [])
        write(os.path.join(ra, "saves/S/Game.srm"), "newer")
        self.assertEqual(saves.send_saves(), ["saves/S/Game.srm"])

    def test_saves_are_fetched_before_the_first_game_ever(self):
        ra = self.tv()
        shutil.rmtree(os.path.join(ra, "downloads"))  # RetroArch makes it when it first runs
        self.store.update({"saves/S/Game.srm": b"a", "saves/S/Other.srm": b"b"})
        saves.fetch_saves("Game")
        self.assertEqual(len(saves.on_tv()), 2)
        self.assertEqual(saves.by_path(load(saves.MANIFEST)), saves.on_tv())

    def test_newer_saves_are_fetched_before_a_game(self):
        ra = self.tv()
        self.with_rights()
        for n in ("Game", "Game 2", "Changed here", "Both", "Deleted here", "Deleted there"):
            self.synced(ra, f"saves/S/{n}.srm", "old")
        for n in ("Changed here", "Both"):
            write(os.path.join(ra, f"saves/S/{n}.srm"), "here")
        os.remove(os.path.join(ra, "saves/S/Deleted here.srm"))
        del self.store["saves/S/Deleted there.srm"]
        there = {f"saves/S/{n}.srm": b"newer" for n in ("Game", "Game 2", "Both")}
        there.update({"states/New/Game.state": b"first", "config/retroarch.cfg": b"not a save", "saves/../../x.srm": b"outside"})
        self.store.update(there)
        os.symlink("Game 2.srm", os.path.join(ra, "saves/S/Link.srm"))
        self.store["saves/S/Link.srm"] = b"through a link"
        asked, real = [], saves.ask_relay
        self.addCleanup(setattr, saves, "ask_relay", real)
        saves.ask_relay = lambda m, rel, *a, **k: asked.append(rel) or real(m, rel, *a, **k)
        saves.fetch_saves("Game 2")
        self.assertEqual(asked[1], "saves/S/Game 2.srm")  # the one about to be played goes first
        have = {n: read(os.path.join(ra, f"saves/S/{n}.srm")) for n in ("Game", "Game 2", "Changed here", "Both", "Deleted there")}
        self.assertEqual(have, {"Game": "newer", "Game 2": "newer", "Changed here": "here", "Both": "here", "Deleted there": "old"})
        self.assertEqual(read(os.path.join(ra, "states/New/Game.state")), "first")
        self.assertFalse(os.path.exists(os.path.join(ra, "saves/S/Deleted here.srm")) or os.path.exists(os.path.join(ra, "config")))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(ra), "x.srm")))
        # On record, so what the game writes next is a change here, and is sent.
        write(os.path.join(ra, "saves/S/Game.srm"), "played on")
        self.assertIn("saves/S/Game.srm", saves.send_saves())
        self.assertEqual((self.store["saves/S/Game.srm"], self.store["saves/S/Both.srm"]), (b"played on", b"newer"))

    def test_a_game_starts_without_romm(self):
        ra = self.tv()
        self.synced(ra, "saves/S/Game.srm", "old")
        self.store["saves/S/Game.srm"] = b"newer"
        real = saves.ask_relay
        self.addCleanup(setattr, saves, "ask_relay", real)

        def away(*a, **k):
            raise urllib.error.URLError("no network")
        saves.ask_relay = away
        saves.fetch_saves("Game")
        saves.ask_relay = lambda m, rel, *a, **k: real(m, rel, *a, **k) if rel == relay.MANIFEST else b"cut sh"
        saves.fetch_saves("Game")
        saves.ask_relay = real
        self.addCleanup(setattr, saves, "FETCH_MAX", saves.FETCH_MAX)
        saves.FETCH_MAX = 0
        saves.fetch_saves("Game")
        saves.FETCH_MAX = 10
        self.addCleanup(setattr, playing, "retroarch_started", playing.retroarch_started)
        playing.retroarch_started = lambda: 1.0
        saves.fetch_saves("Game")
        self.assertEqual(read(os.path.join(ra, "saves/S/Game.srm")), "old")

    def test_the_fetch_comes_before_the_start(self):
        order = []
        for o, k, v in ((saves, "fetch_saves", order.append), (playing, "retroarch_started", lambda: None),
                        (playing, "watch_return", lambda g: None), (achievements, "read_unlocks", lambda: None)):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        ra = tempfile.mkdtemp(dir=HOME)
        for o, k, v in ((common, "RA", ra), (common, "RA_LOG", ra + "/log"), (launching, "start", order.append)):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        with self.assertRaisesRegex(RuntimeError, "emulator"):
            playing.launch_game("/roms/Game (USA).sfc", "../x.so")
        os.mkdir(ra + "/cores")
        write(ra + "/cores/x.so", "")
        write(ra + "/log", "the last game's")
        order.clear()
        with self.assertRaisesRegex(RuntimeError, "didn't open"):  # append() gives back None
            playing.launch_game("/roms/Game (USA).sfc", "x.so", ["-H"])
        self.assertEqual(order, ["Game (USA)", ["-H", "-v", f"--log-file={ra}/log", "-L", ra + "/cores/x.so", "/roms/Game (USA).sfc"]])
        self.assertFalse(os.path.exists(ra + "/log"))
        launching.start = lambda args: True
        self.assertTrue(playing.launch_game("/roms/Game (USA).sfc", "x.so"))

    def test_achievements_are_off_only_while_joined(self):
        import time
        ra = tempfile.mkdtemp(dir=HOME)
        running = []
        for o, k, v in ((common, "RA", ra), (common, "RA_CFG", ra + "/retroarch.cfg"), (netplay, "NET_CFG", ra + "/net.cfg"),
                        (netplay, "NET_RESTORE", ra + "/restore.json"), (netplay, "relay_address", lambda: "relay|1"),
                        (netplay, "_net_started", {"at": 0}), (aside, "held", lambda: None), (drives, "tools_moving", lambda: None),
                        (drives, "game_path", lambda rel, g: "/roms/Game.sfc"), (server, "tv_name", lambda: "TV"),
                        (installs, "load_tracked", lambda: {"games": {"g": {"rom_id": 1, "playlist": emulators.CORES["snes"][0], "entry": {"label": "Game"}}}}),
                        (playing, "launch_game", lambda *a: True), (playing, "playing_rom", lambda: None),
                        (playing, "retroarch_started", lambda: running.pop(0) if running else None),
                        (achievements, "read_unlocks", lambda rom: None), (common, "luna", lambda *a: {})):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        mine = 'cheevos_enable = "true"\nnetplay_nickname = "me"\n'
        write(common.RA_CFG, mine)
        netplay.netplay_launch(1, "t", "host")
        self.assertNotIn("cheevos", read(netplay.NET_CFG))
        netplay.netplay_launch(1, "t", "join", address=("10.0.0.50", 55435))
        self.assertIn('cheevos_enable = "false"\n', read(netplay.NET_CFG))
        theirs = mine.replace("true", "false")
        write(common.RA_CFG, theirs)  # RetroArch saves what it was given when it closes

        def ended():
            running[:] = [1.0, 1.0]
            playing.watch_return()
            self.assertTrue(playing._return_watch.acquire(timeout=10))
            playing._return_watch.release()
        slept = time.sleep
        self.addCleanup(setattr, time, "sleep", slept)
        time.sleep = lambda s: netplay._net_started.update(at=netplay._net_started["at"] + 1)  # another one is starting
        ended()
        self.assertEqual(read(common.RA_CFG), theirs)
        time.sleep = lambda s: None
        ended()  # seconds after it started
        self.assertEqual(read(common.RA_CFG), mine)
        self.assertFalse(os.path.exists(netplay.NET_RESTORE) or os.path.exists(netplay.NET_CFG))

    def test_a_save_that_also_changed_elsewhere_is_left_to_retroarch(self):
        ra = self.tv()
        self.synced(ra, "saves/S/Game.srm", "old")
        self.synced(ra, "saves/S/Game 2.srm", "old")
        record = read(saves.MANIFEST)
        write(os.path.join(ra, "saves/S/Game.srm"), "here")
        self.store["saves/S/Game.srm"] = b"handheld"
        self.store["saves/S/Game 2.srm"] = b"handheld"  # only there: RetroArch fetches it
        os.symlink(__file__, os.path.join(ra, "saves/S/Game link.srm"))
        self.assertEqual(saves.send_saves(), [])
        self.assertEqual((self.store["saves/S/Game.srm"], read(saves.MANIFEST)), (b"handheld", record))
        self.assertEqual(saves.to_send({"a": "1"}, {"a": ""}, {"a": ""}), [])  # deleted in RomM

    def test_saves_are_left_alone_while_retroarch_runs_or_syncs_elsewhere(self):
        ra = self.tv(running=lambda: 1.0)
        write(os.path.join(ra, "saves/S/Game.srm"), "new")
        self.assertEqual((saves.send_saves(), self.store), ([], {}))
        playing.retroarch_started = lambda: None
        cfg = read(common.RA_CFG)
        for change in ((common.RELAY_URL, "https://dav.example.com/"), (common.RELAY_URL, ""), ('"webdav"', '"icloud"'), ('"parlorcade"', '"me"'), (':/.config/retroarch/saves', '/tmp/mine'),
                       ('cloud_sync_enable = "true"', 'cloud_sync_enable = "true"\ncloud_sync_sync_mode = "1"')):
            write(common.RA_CFG, cfg.replace(*change))
            self.assertEqual((saves.send_saves(), self.store), ([], {}), change)
        write(common.RA_CFG, cfg)
        self.assertEqual(saves.send_saves(), ["saves/S/Game.srm"])

    def test_one_refused_save_doesnt_hold_up_the_others(self):
        ra = self.tv()
        write(os.path.join(ra, "saves/S/Game.srm"), "a")
        write(os.path.join(ra, "saves/S/Game 2.srm"), "b")
        real, code = saves.ask_relay, [413]
        self.addCleanup(setattr, saves, "ask_relay", real)

        def ask(method, rel, *rest, **k):
            if rel.endswith("Game 2.srm"):
                e = urllib.error.HTTPError(rel, code[0], "no", {}, io.BytesIO())
                e.close()  # as ask_relay does
                raise e
            return real(method, rel, *rest, **k)
        saves.ask_relay = ask
        code[0] = 502
        with self.assertRaises(urllib.error.HTTPError):
            saves.send_saves()  # RomM is away: tried again later
        code[0] = 413
        self.assertEqual(saves.send_saves(), ["saves/S/Game.srm"])

    def test_a_record_that_couldnt_be_written_is_put_right(self):
        ra = self.tv()
        self.synced(ra, "saves/S/Game.srm", "old")
        save = os.path.join(ra, "saves/S/Game.srm")
        real = saves.note
        self.addCleanup(setattr, saves, "note", real)

        def full(same, paired):
            if same:
                raise OSError("No space left on device")
        write(save, "new")
        saves.note = full
        with self.assertRaises(OSError):
            saves.send_saves()
        self.assertEqual(self.store["saves/S/Game.srm"], b"new")  # it did arrive
        saves.note = real
        self.assertEqual(saves.send_saves(), [])  # nothing to send, but now it's on record
        self.assertEqual(saves.by_path(load(saves.MANIFEST)), saves.on_tv())
        write(save, "newer")
        self.assertEqual(saves.send_saves(), ["saves/S/Game.srm"])

    def test_a_save_sent_as_retroarch_opens_is_put_on_record_later(self):
        ra = self.tv()
        self.synced(ra, "saves/S/Game.srm", "old")
        record, real = read(saves.MANIFEST), saves.ask_relay
        self.addCleanup(setattr, saves, "ask_relay", real)

        def ask(method, *rest, **k):
            if method == "PUT":
                playing.retroarch_started = lambda: 1.0
            return real(method, *rest, **k)
        write(os.path.join(ra, "saves/S/Game.srm"), "new")
        saves.ask_relay = ask
        self.assertEqual(saves.send_saves(), ["saves/S/Game.srm"])
        self.assertEqual(read(saves.MANIFEST), record)  # RetroArch's to write while it's open
        playing.retroarch_started, saves.ask_relay = lambda: None, real
        self.assertEqual(saves.send_saves(), [])
        self.assertEqual(saves.by_path(load(saves.MANIFEST)), saves.on_tv())

    def test_saves_dont_follow_to_another_server(self):
        ra = self.tv()
        self.synced(ra, "saves/S/Game.srm", "old")
        record, real, state = read(saves.MANIFEST), saves.ask_relay, common.load_state
        self.addCleanup(setattr, saves, "ask_relay", real)
        self.addCleanup(setattr, common, "load_state", state)
        write(os.path.join(ra, "saves/S/Game.srm"), "new")

        def switch(before, method):
            def ask(m, *rest, **k):
                if m == method and before:
                    common.load_state = lambda: {"access_token": common.Token("other", common.SERVER)}
                out = real(m, *rest, **k)
                if m == method:
                    common.load_state = lambda: {"access_token": common.Token("other", common.SERVER)}
                return out
            return ask
        for before, method, there in ((True, "GET", b"old"), (False, "GET", b"old"), (True, "PUT", b"old"), (False, "PUT", b"new")):
            common.load_state, saves.ask_relay = state, switch(before, method)
            with self.assertRaises(saves.Switched, msg=(before, method)):
                saves.send_saves()
            self.assertEqual((self.store["saves/S/Game.srm"], read(saves.MANIFEST)), (there, record), (before, method))

    def test_another_servers_saves_dont_replace_the_tvs(self):
        ra = self.tv()
        for n in ("Same", "Differs", "Only here"):
            self.synced(ra, f"saves/S/{n}.srm", "tv")
        saves_before = saves.on_tv()
        base = tempfile.mkdtemp(dir=HOME)
        for k, v in (("BASE", base), ("CONFIG", os.path.join(base, "config.json")), ("SERVER", common.SERVER), ("PREVIEW", False)):
            self.addCleanup(setattr, common, k, getattr(common, k))
            setattr(common, k, v)
        self.addCleanup(setattr, aside, "NOTES", aside.NOTES)
        aside.NOTES = os.path.join(base, "saves.json")
        common.save_config({"retroarch_connected": True})
        self.assertTrue(aside.ready())
        server.switch_server("https://two.example")
        self.assertEqual(saves.on_tv(), saves_before)
        self.addCleanup(setattr, common, "load_state", common.load_state)
        common.load_state = lambda: {"access_token": common.Token("other", common.SERVER), "account": "9 x"}
        common.SERVER = f"http://127.0.0.1:{self.romm.server_port}"  # the new one, with saves of its own
        self.store["saves/S/Differs.srm"] = b"theirs"
        del self.store["saves/S/Only here.srm"]
        with self.assertRaises(saves.Switched):  # not before the owner says so
            saves.send_saves()
        self.assertIsNone(aside.answer(aside.question()["id"], keep=True))
        self.assertFalse(os.path.exists(saves.MANIFEST))
        self.assertEqual(saves.send_saves(), ["saves/S/Only here.srm"])
        self.assertEqual(self.store["saves/S/Differs.srm"], b"theirs")
        self.assertEqual(saves.on_tv(), saves_before)
        # Not on record, so to RetroArch it's a change on both sides: it leaves both.
        self.assertNotIn("saves/S/Differs.srm", saves.by_path(load(saves.MANIFEST)))
        self.assertIn("saves/S/Same.srm", saves.by_path(load(saves.MANIFEST)))


if __name__ == "__main__":
    unittest.main()
