# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Saves that differ on the TV and in RomM."""
import hashlib, os, tempfile, unittest
import urllib.error

from helpers import CloudSync, HOME, read, write
from parts import achievements, appapi, aside, common, conflicts, launching, netplay, playing, saves


class Conflicts(CloudSync):
    """The questions about saves that differ on the TV and in RomM, and what's done with the answers."""
    def history(self, **kinds):
        """What RomM lists: {"saves": [(file name, text, when, game's id, emulator)], "states": [...]}."""
        self.addCleanup(setattr, common, "api", common.api)
        common.api = lambda m, path, **k: (200, [
            {"file_name": n, "content_hash": x and hashlib.md5(x.encode()).hexdigest(), "updated_at": at,
             "rom_id": of[0] if of else 1, "emulator": of[1] if len(of) > 1 else "s"}
            for n, x, at, *of in kinds.get(path.split("/")[-1], [])])

    @staticmethod
    def at(rel):
        """Where this RomM keeps it: it takes no states."""
        return rel if rel.startswith("saves/") else "config/parlorcade-saves/" + rel

    def differing(self):
        """A TV set up again: no record of the last sync, and other saves in RomM."""
        ra = self.tv()
        base = tempfile.mkdtemp(dir=HOME)
        for o, k, v in ((aside, "NOTES", os.path.join(base, "saves.json")), (conflicts, "FOUND", {"files": {}, "looks": 0, "paired": None}), (conflicts, "LATER", set()),
                        (netplay, "core_names", lambda: {"x.so": ("S", "1"), "mednafen_pce_fast_libretro.so": ("Beetle PCE Fast", "1"),
                                                         "mupen64plus_next_gles3_libretro.so": ("Mupen64Plus-Next", "2")})):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        for rel, here, there in (("saves/S/Game.srm", "here", "there"), ("states/S/Game.state1", "state", "other state"),
                                 ("states/S/Game.state1.png", "pic", "other pic"), ("saves/S/Game 2.srm", "2 here", "2 there")):
            write(os.path.join(ra, rel), here)
            self.store[self.at(rel)] = there.encode()
        return ra

    def test_an_older_save_romm_still_has_makes_way_for_the_newest(self):
        ra = self.differing()
        self.with_rights()
        self.history(saves=[("Game [2026-12-26_01-58-23-123].srm", "here", "a"), ("Game [2026-12-27_01-58-23].srm", "there", "b"),
                            ("Other [2026-12-26_01-58-23-123].srm", "2 here", "c")])
        self.assertEqual(saves.send_saves(), [])  # nothing is sent over RomM's newer ones
        self.assertTrue(saves.fetch_saves("Game"))
        self.assertEqual(read(os.path.join(ra, "saves/S/Game.srm")), "there")
        self.assertEqual(read(os.path.join(ra, "saves/S/Game 2.srm")), "2 here")  # another game's doesn't count
        self.assertEqual([(q["game"], q["state"], q["slot"]) for q in conflicts.questions()], [("Game 2", False, ""), ("Game", True, "1")])
        write(os.path.join(ra, "saves/S/Game.srm"), "played on")
        self.assertEqual(saves.send_saves(), ["saves/S/Game.srm"])

    def test_only_an_older_save_of_the_same_game_makes_way(self):
        older, newest = ("Game [2026-12-26_01-58-23].srm", "here", "a"), ("Game [2026-12-27_01-58-23].srm", "there", "b")
        for of, now, asked in (((1, "s"), [(1, "s")], False),
                               ((2, "s"), [(1, "s")], True),  # the same file name on another system
                               ((1, "other"), [(1, "s")], True), ((1, "other"), [(1, "other")], True),
                               ((1, "s"), [(1, "s"), (2, "s")], True),  # RomM's newest looks the same in both
                               ((1, "s"), [(1, "s"), (2, "other")], False),  # but that one isn't at this path
                               ((1, "s"), [(None, "s")], True), ((1, "s"), [], True)):
            ra = self.differing()
            self.history(saves=[(*older, *of)] + [(*newest, *n) for n in now])
            saves.send_saves()
            self.assertEqual("saves/S/Game.srm" in conflicts.FOUND["files"], asked, (of, now))
            saves.fetch_saves("Game")
            self.assertEqual(read(os.path.join(ra, "saves/S/Game.srm")), "here" if asked else "there", (of, now))
        for listed in ([older[:2] + ("c",), newest], [older[:2] + (None,), newest],  # not older, or nobody knows
                       [older, newest, ("Game.srm", None, "c")]):  # one without a checksum could be anything
            self.differing()
            self.history(saves=listed)
            conflicts.look()
            self.assertIn("saves/S/Game.srm", conflicts.FOUND["files"], listed)

    def test_an_emulators_two_names(self):
        self.differing()
        for folder, emulator, same in (("Beetle PCE Fast", "mednafen_pce_fast", True), ("Mupen64Plus-Next", "mupen64plus_next", True),
                                       ("PCSX-ReARMed", "pcsx_rearmed", True), ("Virtual Jaguar", "Virtual Jaguar", True),
                                       ("Beetle PCE Fast", "snes9x", False), ("Snes9x", "", False), ("Snes9x", None, False)):
            self.assertEqual(conflicts.same_emulator(folder, emulator), same, (folder, emulator))

    def test_a_game_only_asks_about_its_own_saves(self):
        ra = self.differing()
        self.history()
        for rel in ("saves/S/Game.2.srm", "saves/T/Game.srm", "saves/S/s/nvram/Game/chip/mk48", "states/S/Game.state.auto", "saves/S/Game"):
            os.makedirs(os.path.dirname(os.path.join(ra, rel)), exist_ok=True)
            write(os.path.join(ra, rel), "here")
            self.store[self.at(rel)] = b"there"
        conflicts.look()
        self.assertEqual({p for p, f in conflicts.FOUND["files"].items() if conflicts.an_id(p, f) in {q["id"] for q in conflicts.questions("Game", "x.so")}},
                         {"saves/S/Game.srm", "states/S/Game.state1", "states/S/Game.state.auto", "saves/S/s/nvram/Game/chip/mk48", "saves/S/Game"})
        self.assertEqual({q["game"] for q in conflicts.questions("Game", "x.so")}, {"Game"})
        self.assertEqual(len(conflicts.questions()), 8)  # all of them are listed
        self.assertIn(("Game", "T"), {(q["game"], q["emulator"]) for q in conflicts.questions()})
        self.assertEqual(conflicts.questions("Game", "unknown.so"), [])
        self.assertEqual(conflicts.questions("S", "x.so"), [])  # a game called like its emulator

    def test_saves_that_arent_sorted_into_folders(self):
        flat = ("saves/Game.srm", "states/Game.state")
        self.addCleanup(setattr, common, "PREVIEW", common.PREVIEW)
        common.PREVIEW = False
        self.addCleanup(setattr, aside, "ready", aside.ready)
        aside.ready = lambda: True  # whose saves they are is settled
        for keep in ("tv", "romm"):
            ra = self.differing()
            self.with_rights()
            self.history(saves=[("Game [2026-12-26_01-58-23].srm", "flat here", "a"), ("Game [2026-12-27_01-58-23].srm", "flat there", "b")])
            for rel in flat:
                write(os.path.join(ra, rel), "flat here")
                self.store["config/parlorcade-saves/" + rel] = b"flat there"
            self.assertEqual(saves.send_saves(), [])
            code, out = appapi.app_route("GET", "/app/conflicts", {}, {})
            self.assertEqual((code, len(out["conflicts"])), (200, 5))  # with the ones in folders
            # No folder says which emulator it's from, so it isn't taken for an older one.
            mine = [q for q in conflicts.questions("Game", "x.so") if not q["emulator"]]
            self.assertEqual([(q["game"], q["state"]) for q in mine], [("Game", False), ("Game", True)])
            self.assertFalse([q for q in conflicts.questions("Game 2", "x.so") if not q["emulator"]])
            for q in mine:
                self.assertEqual(appapi.app_route("POST", "/app/conflicts", {}, {"id": q["id"], "keep": keep}), (200, {"ok": True}))
            want = "flat here" if keep == "tv" else "flat there"
            for rel in flat:
                self.assertEqual((read(os.path.join(ra, rel)), self.store["config/parlorcade-saves/" + rel].decode()), (want, want))
            self.assertFalse([p for p in conflicts.FOUND["files"] if p in flat])

    def test_later_is_for_this_account_and_these_saves(self):
        ra = self.differing()
        self.history()
        ask = lambda: conflicts.look() and [q for q in conflicts.questions("Game", "x.so") if not q["state"]]
        self.assertIsNone(conflicts.answer(ask()[0]["id"], "later"))
        self.assertEqual(ask(), [])
        write(os.path.join(ra, "saves/S/Game.srm"), "played on")
        self.assertEqual(len(ask()), 1)
        write(os.path.join(ra, "saves/S/Game.srm"), "here")
        self.assertEqual(ask(), [])
        self.addCleanup(setattr, common, "load_state", common.load_state)
        common.load_state = lambda: {"access_token": common.Token("other", common.SERVER)}
        self.assertEqual(conflicts.questions(), [])  # those were the other account's
        self.assertEqual(len(ask()), 1)

    def test_a_state_and_its_picture_stay_together(self):
        state, pic = "states/S/Game.state1", "states/S/Game.state1.png"
        for keep, fail in (("tv", pic), ("tv", state), ("romm", pic), ("romm", state)):
            ra = self.differing()
            self.history()
            conflicts.look()
            q = next(q for q in conflicts.questions("Game", "x.so") if q["state"])
            real, place = saves.ask_relay, saves.place

            def cut(rel):
                if rel == fail:
                    raise urllib.error.URLError("no network")
            saves.ask_relay = lambda m, rel, *a, **k: (m == "PUT" and cut(rel)) or real(m, rel, *a, **k)
            saves.place = lambda rel, *a: cut(rel) or place(rel, *a)
            try:
                with self.assertRaises(urllib.error.URLError):
                    conflicts.answer(q["id"], keep)
            finally:
                saves.ask_relay, saves.place = real, place
            saves.send_saves()
            saves.fetch_saves("Game")
            there = {p: self.store[self.at(p)] for p in (state, pic)}
            want = {state: "state", pic: "pic"} if keep == "tv" else {state: "other state", pic: "other pic"}
            self.assertEqual({p: read(os.path.join(ra, p)) for p in want}, want, (keep, fail))
            self.assertEqual({p: b.decode() for p, b in there.items()}, want, (keep, fail))
            self.assertFalse([p for p in conflicts.FOUND["files"] if p.startswith("states/")])

    def test_a_picture_goes_the_way_its_state_does(self):
        state, pic = "states/S/Game.state1", "states/S/Game.state1.png"
        for here, there, record, end in (("same", "same", "same", "other pic"), ("new", "old", "old", "pic"), ("old", "new", "old", "other pic")):
            ra = self.differing()
            self.history()
            write(os.path.join(ra, state), here)
            self.store[self.at(state)] = there.encode()
            saves.note({state: hashlib.md5(record.encode()).hexdigest()}, saves.pairing())
            saves.send_saves()
            saves.fetch_saves("Game")
            self.assertEqual(read(os.path.join(ra, pic)), end)
            self.assertEqual(self.store[self.at(pic)].decode(), end)

    def test_choosing_a_save(self):
        for keep in ("tv", "romm"):
            ra = self.differing()
            self.with_rights()
            self.history(states=[("Game.state1", "other state", "2026-12-27T01:00:00Z")])
            conflicts.look()
            save, state = conflicts.questions("Game", "x.so")
            self.assertEqual((save["romm_at"], state["romm_at"]), (None, "2026-12-27T01:00:00Z"))
            before = dict(self.store), saves.on_tv()
            self.assertIn("Which", conflicts.answer(state["id"], True))
            self.assertIn("changed", conflicts.answer("x", keep))
            self.assertEqual((dict(self.store), saves.on_tv()), before)
            self.assertIsNone(conflicts.answer(save["id"], keep))
            self.assertIsNone(conflicts.answer(state["id"], keep))
            for rel, here, there in (("saves/S/Game.srm", "here", "there"), ("states/S/Game.state1", "state", "other state"),
                                     ("states/S/Game.state1.png", "pic", "other pic")):
                kept, other = (here, there) if keep == "tv" else (there, here)
                self.assertEqual(read(os.path.join(ra, rel)), kept)
                self.assertEqual(self.store[self.at(rel)], kept.encode())
                of = {k: s["id"] for s in aside.sets() if s["replaced"] and s["name"] == "Game" for k in ("saves", "states") if s[k]}
                self.assertEqual(len(aside.sets()), 2)  # one for each choice, the picture with its state
                self.assertEqual(read(aside.folder(of[rel.split("/")[0]], rel)), other)
            self.assertEqual([q["game"] for q in conflicts.questions()], ["Game 2"])
            self.assertEqual(self.store["saves/S/Game 2.srm"], b"2 there")
            if keep == "romm":
                self.assertEqual(saves.send_saves(), [])
            write(os.path.join(ra, "saves/S/Game.srm"), "played on")  # back in step
            self.assertEqual(saves.send_saves(), ["saves/S/Game.srm"])

    GAME = ("saves/S/Game.srm",), ("states/S/Game.state1", "states/S/Game.state1.png")

    def replaced(self):
        """RomM's saves were chosen: the TV's are set aside. {kind: the set's id}, and what's where."""
        ra = self.differing()
        self.with_rights()
        self.history()
        conflicts.look()
        for q in conflicts.questions("Game", "x.so"):
            self.assertIsNone(conflicts.answer(q["id"], "romm"))
        self.addCleanup(setattr, aside, "paired_as", aside.paired_as)

        def where():
            return [[(read(os.path.join(ra, p)), self.store[self.at(p)].decode()) for p in kind] for kind in self.GAME]
        return ra, {k: s["id"] for s in aside.sets() for k in ("saves", "states") if s[k]}, where

    def test_using_a_replaced_save_after_all(self):
        ra, ids, where = self.replaced()
        for o, k, v in ((common, "PREVIEW", False), (aside, "ready", lambda: True)):  # whose saves they are is settled
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        theirs = [[("there", "there")], [("other state", "other state"), ("other pic", "other pic")]]
        ours = [[("here", "here")], [("state", "state"), ("pic", "pic")]]
        self.assertEqual(where(), theirs)
        for want in (ours, theirs, ours):  # there, back, and there again
            for s in aside.sets():
                self.assertTrue(s["usable"])
                code, out = appapi.app_route("POST", "/app/saves/use", {}, {"id": s["id"]})
                self.assertEqual((code, len(out.get("sets", []))), (200, 2), out)  # the one it took the place of is there instead
            self.assertEqual(where(), want)
            self.assertEqual((saves.send_saves(), conflicts.questions("Game", "x.so")), ([], []))
        write(os.path.join(ra, "saves/S/Game.srm"), "played on")  # in step
        self.assertEqual(saves.send_saves(), ["saves/S/Game.srm"])

    def test_the_newest_is_set_aside_for_a_replaced_save(self):
        for newer in ("tv", "romm", "gone"):
            ra, ids, where = self.replaced()
            if newer == "tv":  # not sent yet
                write(os.path.join(ra, "saves/S/Game.srm"), "newest")
            elif newer == "romm":  # not fetched yet
                self.store["saves/S/Game.srm"] = b"newest"
            else:
                os.remove(os.path.join(ra, "saves/S/Game.srm"))
                del self.store["saves/S/Game.srm"]
            self.assertIsNone(conflicts.use_again(ids["saves"]))
            self.assertEqual(where()[0], [("here", "here")])
            kept = [aside.contents(s["id"]) for s in aside.sets() if s["saves"]]
            self.assertEqual(kept, [] if newer == "gone" else [{"saves/S/Game.srm": b"newest"}])
            self.assertEqual(saves.send_saves(), [])

    def test_a_replaced_save_isnt_used_when_it_cant_be(self):
        ra, ids, where = self.replaced()
        before = where()
        use = lambda: conflicts.use_again(ids["saves"])
        self.assertIn("isn't there", conflicts.use_again("../saves"))
        running, playing.retroarch_started = playing.retroarch_started, lambda: 1.0
        self.assertIn("Close RetroArch", use())
        playing.retroarch_started = running
        me = aside.paired_as()
        aside.paired_as = lambda: dict(me, account="someone else")  # it would be sent to them
        self.assertFalse([s for s in aside.sets() if s["usable"]])
        self.assertIn("isn't there", use())
        aside.renamed(me["server"], me["account"], "someone else", "Ann")  # it was the same one all along
        self.assertTrue(all(s["usable"] for s in aside.sets()))
        write(common.RA_CFG, read(common.RA_CFG).replace('"webdav"', '"icloud"'))
        self.assertIn("doesn't sync", use())
        write(common.RA_CFG, read(common.RA_CFG).replace('"icloud"', '"webdav"'))
        self.assertEqual((where(), len(aside.sets())), (before, 2))
        write(os.path.join(ra, "saves/S/Game.srm"), "changed here")
        self.store["saves/S/Game.srm"] = b"and there"
        self.assertIn("Saves that differ", use())
        self.assertEqual((where()[0], len(aside.sets())), ([("changed here", "and there")], 2))

    def test_using_a_replaced_save_cut_off_halfway(self):
        state, pic = self.GAME[1]
        for step in (("PUT", pic), ("PUT", state), ("place", state), ("place", pic), ("sent", state)):
            ra, ids, where = self.replaced()
            real, place = saves.ask_relay, saves.place

            def cut(*at):
                if at == step:
                    raise urllib.error.URLError("no network")

            def ask(m, rel, *a, **k):
                cut(m, rel)
                out = real(m, rel, *a, **k)
                cut(m == "PUT" and "sent", rel)  # it arrived, but nobody heard
                return out
            saves.ask_relay, saves.place = ask, lambda rel, *a: cut("place", rel) or place(rel, *a)
            try:
                with self.assertRaises(urllib.error.URLError):
                    conflicts.use_again(ids["states"])
            finally:
                saves.ask_relay, saves.place = real, place
            kept = lambda: sorted(aside.contents(s["id"])[state].decode() for s in aside.sets() if s["states"])
            self.assertEqual(kept(), ["other state", "state"], step)  # both are still there
            sent = saves.send_saves()
            saves.fetch_saves("Game")
            self.assertEqual((sent, where()[1][0]), ([], ("other state",) * 2 if step[0] == "PUT" else ("state",) * 2), step)
            self.assertFalse([p for p in conflicts.FOUND["files"] if p in self.GAME[1]], step)
            self.assertIsNone(conflicts.use_again(ids["states"]), step)  # tried again
            self.assertEqual((where()[1], kept()), ([("state", "state"), ("pic", "pic")], ["other state"]), step)

    def test_a_choice_cut_off_halfway_is_finished_the_same_way(self):
        ra = self.differing()
        self.history()
        real, fail = saves.ask_relay, ["PUT"]
        self.addCleanup(setattr, saves, "ask_relay", real)

        def ask(m, *a, **k):
            if m in fail:
                raise urllib.error.URLError("no network")
            return real(m, *a, **k)
        saves.ask_relay = ask
        conflicts.look()
        with self.assertRaises(urllib.error.URLError):
            conflicts.answer(conflicts.questions("Game 2", "x.so")[0]["id"], "tv")
        fail.clear()
        self.assertEqual(saves.send_saves(), ["saves/S/Game 2.srm"])
        self.assertEqual((self.store["saves/S/Game 2.srm"], read(os.path.join(ra, "saves/S/Game 2.srm"))), (b"2 here", "2 here"))

    def test_a_save_changed_after_the_question_is_left_alone(self):
        ra = self.differing()
        self.history()
        conflicts.look()
        q = conflicts.questions("Game", "x.so")[0]
        self.store["saves/S/Game.srm"] = b"newer still"
        for keep in ("tv", "romm"):
            self.assertIn("changed meanwhile", conflicts.answer(q["id"], keep))
        self.assertEqual((self.store["saves/S/Game.srm"], read(os.path.join(ra, "saves/S/Game.srm"))), (b"newer still", "here"))
        playing.retroarch_started = lambda: 1.0
        self.assertIn("Close RetroArch", conflicts.answer(q["id"], "tv"))

    def test_the_question_comes_before_the_game(self):
        os.makedirs(self.differing() + "/cores")
        write(common.RA + "/cores/x.so", "")
        self.history()
        started = []
        for o, k, v in ((playing, "watch_return", lambda g: None), (achievements, "read_unlocks", lambda: None),
                        (launching, "start", lambda args: started.append(args) or True)):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        go = lambda name, **k: playing.launch_game(f"/roms/{name}.sfc", "/cores/x.so", **k)
        for _ in "12":  # the save, then the state
            with self.assertRaises(conflicts.Undecided) as e:
                go("Game", ask=True)
            self.assertEqual(started, [])
            self.assertIsNone(conflicts.answer(e.exception.question["id"], "later"))
        self.assertTrue(go("Game", ask=True))
        self.assertTrue(go("Unrelated", ask=True))
        self.assertTrue(go("Game 2"))  # online play doesn't ask
        self.assertEqual(len(started), 3)
        self.store["saves/S/Game.srm"] = b"yet another"  # so it's worth asking again
        with self.assertRaises(conflicts.Undecided):
            go("Game", ask=True)
        real = saves.ask_relay
        self.addCleanup(setattr, saves, "ask_relay", real)

        def away(*a, **k):
            raise urllib.error.URLError("no network")
        saves.ask_relay = away
        self.assertTrue(go("Game", ask=True))  # without RomM there's no choosing: it starts

    def test_only_what_syncs_through_us_is_compared(self):
        self.differing()
        self.history()
        conflicts.look()
        self.assertEqual(len(conflicts.questions()), 3)
        write(common.RA_CFG, read(common.RA_CFG).replace('"webdav"', '"icloud"'))
        conflicts.look()
        self.assertEqual(conflicts.questions(), [])
        self.assertFalse(os.path.exists(saves.MANIFEST))


if __name__ == "__main__":
    unittest.main()
