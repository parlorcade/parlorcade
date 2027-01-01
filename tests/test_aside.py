# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The saves set aside for other accounts."""
import builtins, json, os, shutil, tempfile, unittest
import urllib.request, urllib.error

from helpers import HOME, PORT, read, relay_up, write
from parts import achievements, appapi, aside, common, netplay, playing, retroarch, saves, server


class SetAside(unittest.TestCase):
    """The TV's saves when another account is paired: nothing is lost, and nothing syncs until it's settled."""
    ANN = {"server": "https://one.example", "account": "1 a", "account_name": "Ann / 1", "access_token": "ta", "device_id": 1}
    BOB = dict(ANN, account="2 b", account_name="bob", access_token="tb", device_id=2)

    def setUp(self):
        base, self.ra = tempfile.mkdtemp(dir=HOME), tempfile.mkdtemp(dir=HOME)
        self.running = None
        for o, k, v in ((common, "BASE", base), (common, "CONFIG", os.path.join(base, "config.json")), (common, "RA", self.ra),
                        (common, "STATE", os.path.join(base, "state.json")), (common, "SERVER", "https://one.example"),
                        (common, "PREVIEW", False), (aside, "NOTES", os.path.join(base, "saves.json")),
                        (playing, "PLAY", os.path.join(base, "play.json")), (playing, "retroarch_started", lambda: self.running),
                        (achievements, "CHEEVOS", os.path.join(base, "cheevos.json")),
                        (achievements, "SIGNINS", os.path.join(base, "signins.json")),
                        (common, "RA_CFG", os.path.join(self.ra, "retroarch.cfg")),
                        (retroarch, "CFG_BEFORE", os.path.join(base, "retroarch.cfg.before-parlorcade")),
                        (saves, "MANIFEST", os.path.join(self.ra, "downloads", "manifest.local"))):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        common.save_config({"retroarch_connected": True})
        for d in ("saves/S", "states/S", "downloads"):
            os.makedirs(os.path.join(self.ra, d))

    def put(self, **files):
        for n, text in files.items():
            for kind, end in (("saves", ".srm"), ("states", ".state")):
                os.makedirs(os.path.join(self.ra, kind, "S"), exist_ok=True)
                write(os.path.join(self.ra, kind, "S", n + end), text)

    def tv(self):
        """What RetroArch has, by game."""
        have = {}
        for kind in ("saves", "states"):
            for d, _, names in os.walk(os.path.join(self.ra, kind)):
                for n in names:
                    have.setdefault(n.split(".")[0], set()).add(kind + read(os.path.join(d, n)))
        return have

    def as_(self, who):
        common.save_state(who)
        return aside.ready()

    def answer(self, keep):
        return aside.answer(aside.question()["id"], keep)

    def both(self, **files):
        return {n: {"saves" + t, "states" + t} for n, t in files.items()}

    def test_there_and_back(self):
        self.put(Mario="ann")
        self.assertTrue(self.as_(self.ANN))  # the first account: hers without a question
        self.assertIsNone(aside.question())
        self.assertFalse(self.as_(self.BOB))
        q = aside.question()
        self.assertEqual((q["owner"], q["name"], q["saves"], q["states"], q["size"], q["back"]), ("Ann / 1", "bob", 1, 1, 6, None))
        write(saves.MANIFEST, "ann")
        self.assertIsNone(self.answer(keep=False))
        self.assertTrue(aside.ready() and aside.question() is None)
        self.assertFalse(os.path.exists(saves.MANIFEST))
        self.assertEqual(self.tv(), {})
        self.assertTrue(os.path.isdir(os.path.join(self.ra, "saves")) and os.path.isdir(os.path.join(self.ra, "states")))
        self.assertEqual([(s["name"], s["saves"], s["states"], s["size"]) for s in aside.sets()], [("Ann / 1", 1, 1, 6)])
        self.put(Mario="bob", Zelda="bob")
        write(saves.MANIFEST, "bob")
        self.assertFalse(self.as_(self.ANN))
        self.assertEqual(aside.question()["back"], {"saves": 1, "states": 1, "size": 6})
        self.assertIsNone(self.answer(keep=False))
        self.assertEqual(self.tv(), self.both(Mario="ann"))
        self.assertEqual([s["name"] for s in aside.sets()], ["bob"])
        self.assertEqual(read(saves.MANIFEST), "ann")  # RetroArch's record of the last sync goes with the saves
        self.assertEqual(read(aside.folder(aside.sets()[0]["id"], aside.RECORD)), "bob")
        self.assertTrue(aside.ready())

    def test_kept(self):
        self.put(Mario="ann")
        self.as_(self.ANN)
        self.as_(self.BOB)
        write(saves.MANIFEST, "[]")
        self.assertIsNone(self.answer(keep=True))
        self.assertTrue(aside.ready())
        self.assertEqual((self.tv(), aside.sets(), os.path.exists(saves.MANIFEST)), (self.both(Mario="ann"), [], False))

    def signed_in(self):
        """Who earns achievements, by the app and by RetroArch's settings."""
        cfg = retroarch.cfg_read({"cheevos_username", "cheevos_token"})
        app = achievements.cheevos_load()
        self.assertEqual((app.get("username") or "", app.get("token") or ""),
                         tuple(cfg.get(k, "").strip('"') for k in ("cheevos_username", "cheevos_token")))
        return app.get("username")

    def test_achievements_go_with_the_account(self):
        write(common.RA_CFG, 'cheevos_enable = "true"\ncheevos_username = "AnnRA"\ncheevos_token = "t1"\n'
                             'cheevos_hardcore_mode_enable = "true"\n')  # signed in in RetroArch itself
        self.put(Mario="ann")
        self.as_(self.ANN)
        self.as_(self.BOB)
        self.assertEqual(aside.question()["achievements"], "AnnRA")
        self.answer(keep=False)
        self.assertIsNone(self.signed_in())
        self.assertEqual(os.stat(achievements.SIGNINS).st_mode & 0o777, 0o600)
        achievements.cheevos_save({"username": "BobRA", "token": "t2", "hardcore": False})
        self.assertTrue(self.as_(self.ANN))  # bob has no saves: no question, but a switch
        self.assertEqual((self.signed_in(), achievements.cheevos_load()["hardcore"]), ("AnnRA", True))
        self.assertEqual(list(achievements.signins()["of"]), ["https://one.example 2 b"])
        self.as_(self.BOB)
        self.answer(keep=False)
        self.assertEqual(self.signed_in(), "BobRA")
        self.assertIsNone(aside.delete([aside.sets()[0]["id"]]))  # and the sign-in goes with the last set
        self.assertEqual(achievements.signins()["of"], {})
        self.put(Zelda="bob")
        self.as_(self.ANN)
        self.answer(keep=True)  # the same person: still signed in
        self.assertEqual(self.signed_in(), "BobRA")

    def test_signed_out_stays_signed_out(self):
        self.put(Mario="ann")
        achievements.cheevos_save({"signed_out": True})
        self.as_(self.ANN)
        self.as_(self.BOB)
        self.assertIsNone(aside.question()["achievements"])
        self.answer(keep=False)
        self.as_(self.ANN)
        self.assertIsNone(self.signed_in())

    def test_a_tv_without_saves_asks_nothing(self):
        self.put(Mario="ann")
        self.as_(self.ANN)
        self.as_(self.BOB)
        self.answer(keep=False)
        self.assertTrue(self.as_(self.ANN))  # bob has none here, and hers come back
        self.assertEqual((self.tv(), aside.sets()), (self.both(Mario="ann"), []))

    def test_the_same_account_on_another_server_is_another(self):
        self.put(Mario="ann")
        self.as_(self.ANN)
        common.SERVER = "https://two.example"
        self.assertFalse(self.as_(dict(self.ANN, server=common.SERVER)))
        self.assertTrue(aside.question())

    def test_not_while_retroarch_runs(self):
        self.put(Mario="ann")
        self.as_(self.ANN)
        self.as_(self.BOB)
        self.running = 1.0
        self.assertEqual(self.answer(keep=False), "Close RetroArch first.")
        self.assertEqual((self.tv(), aside.ready()), (self.both(Mario="ann"), False))

    def test_an_answer_for_someone_else(self):
        self.put(Mario="ann")
        self.as_(self.ANN)
        self.as_(self.BOB)
        q = aside.question()
        self.as_(dict(self.BOB, account="3 c", access_token="tc"))
        self.assertIn("another account", aside.answer(q["id"], False))
        self.assertEqual(self.tv(), self.both(Mario="ann"))
        self.assertEqual(aside.question()["owner"], "Ann / 1")  # still hers: bob never answered

    def test_switched_off_at_any_moment(self):
        """Stop at each change to the disk in turn, start again, and end up the same."""
        ops = {"rename": os.rename, "mkdir": os.mkdir, "rmdir": os.rmdir, "replace": os.replace, "remove": os.remove}

        class Off(BaseException):
            pass
        for keep in (False, True):
            for n in range(200):
                for d in ("saves", "states", "downloads", "parlorcade-saves"):
                    shutil.rmtree(os.path.join(self.ra, d), ignore_errors=True)
                os.makedirs(os.path.join(self.ra, "downloads"))
                for p in (aside.NOTES, achievements.SIGNINS, common.RA_CFG):
                    if os.path.exists(p):
                        os.remove(p)
                achievements.cheevos_save({"username": "AnnRA", "token": "t1"})
                write(common.RA_CFG, "")
                self.put(Mario="ann")
                self.as_(self.ANN)
                self.as_(self.BOB)
                write(saves.MANIFEST, "ann")
                self.answer(keep=False)
                achievements.cheevos_save({"username": "BobRA", "token": "t2"})
                self.put(Mario="bob", Zelda="bob")
                self.as_(self.ANN)
                write(saves.MANIFEST, "bob")
                q, left = aside.question()["id"], [n]

                def patched(real):
                    def op(*a, **k):
                        if not left[0]:
                            raise Off
                        left[0] -= 1
                        return real(*a, **k)
                    return op
                for k, f in ops.items():
                    setattr(os, k, patched(f))
                try:
                    aside.answer(q, keep)
                    done = True
                except Off:
                    done = False
                finally:
                    for k, f in ops.items():
                        setattr(os, k, f)
                if not aside.ready():  # not begun yet: asked again
                    self.assertEqual(self.tv(), self.both(Mario="bob", Zelda="bob"), n)
                    self.assertIsNone(self.answer(keep))
                self.assertTrue(aside.ready())
                self.assertEqual(os.path.exists(saves.MANIFEST) and read(saves.MANIFEST), False if keep else "ann", n)
                self.assertEqual(achievements.cheevos_load()["username"], "BobRA" if keep else "AnnRA", n)
                retroarch.ensure_ra_settings()
                self.signed_in()
                kept = {c["username"] for c in achievements.signins()["of"].values()}
                self.assertIn("AnnRA" if keep else "BobRA", kept, n)
                if done:  # else a copy of the one in use may be left, until the next switch
                    self.assertEqual(len(kept), 1)
                record = aside.folder(aside.sets()[0]["id"], aside.RECORD)
                self.assertEqual(read(record), "ann" if keep else "bob", n)
                self.assertEqual(self.tv(), self.both(Mario="bob", Zelda="bob") if keep else self.both(Mario="ann"), n)
                self.assertEqual([(s["name"], s["saves"], s["states"]) for s in aside.sets()],
                                 [("Ann / 1", 1, 1)] if keep else [("bob", 2, 2)], n)
                if done:
                    break
            self.assertGreater(n, 3)
            self.assertTrue(done)

    def test_saved_while_a_move_was_unfinished(self):
        self.put(Mario="ann")
        self.as_(self.ANN)
        self.as_(self.BOB)
        self.answer(keep=False)
        self.put(Zelda="bob")
        self.as_(self.ANN)
        real = os.rename

        def stop(a, b):
            if "parlorcade-saves" in a:
                raise OSError("I/O error")
            real(a, b)
        os.rename = stop
        try:
            with self.assertRaises(OSError):
                self.answer(keep=False)
        finally:
            os.rename = real
        self.put(Tetris="new")  # RetroArch was opened before it could finish
        self.assertTrue(aside.ready())
        self.assertEqual(self.tv(), self.both(Tetris="new"))
        self.assertEqual(sorted((s["name"], s["saves"], s["states"]) for s in aside.sets()), [("Ann / 1", 1, 1), ("bob", 1, 1)])

    def test_a_linked_folder_isnt_moved(self):
        self.as_(self.ANN)
        elsewhere = tempfile.mkdtemp(dir=HOME)
        shutil.rmtree(os.path.join(self.ra, "saves"))
        os.symlink(elsewhere, os.path.join(self.ra, "saves"))
        write(os.path.join(elsewhere, "Mario.srm"), "ann")
        self.as_(self.BOB)
        self.assertIn("link", self.answer(keep=False))
        self.assertIsNone(self.answer(keep=True))
        self.assertEqual(read(os.path.join(elsewhere, "Mario.srm")), "ann")

    def test_delete(self):
        for n, who in enumerate((self.ANN, self.BOB, self.ANN, self.BOB)):
            self.put(**{f"G{n}": "x"})
            self.as_(who)
            if aside.question():
                aside.answer(aside.question()["id"], keep=n == 2)
            if n == 2:
                self.put(More="x")
        have = [s["id"] for s in aside.sets()]
        self.assertGreater(len(have), 1)
        outside = os.path.join(self.ra, "keep")
        os.makedirs(outside)
        os.symlink(outside, aside.folder("link"))
        for bad in ("../keep", "..", ".", "", "/", outside, "link", "nothing"):
            self.assertEqual(appapi.app_route("POST", "/app/saves/delete", {}, {"ids": [bad]})[0], 200)
        self.assertEqual((os.path.isdir(outside), [s["id"] for s in aside.sets()]), (True, have))
        for none in ({}, {"ids": []}, {"ids": "x"}):
            self.assertEqual(appapi.app_route("POST", "/app/saves/delete", {}, none)[0], 400)
        os.remove(aside.folder("link"))
        before = self.tv()
        code, left = appapi.app_route("POST", "/app/saves/delete", {}, {"ids": have[:1]})
        self.assertEqual((code, [s["id"] for s in left["sets"]]), (200, have[1:]))
        self.assertEqual(appapi.app_route("POST", "/app/saves/delete", {}, {"ids": have[1:]})[1]["sets"], [])
        self.assertFalse(os.path.exists(aside.folder()))
        self.assertEqual((self.tv(), aside.load()["sets"]), (before, {}))

    def test_an_account_named_later(self):
        self.put(Mario="ann")
        self.as_(dict(self.ANN, account=None, account_name=None))
        playing.play_tick(1, 1000, common.owner(common.load_state()))
        playing.play_tick(None, 1060, "x")
        real, server._learn["at"] = common.api, 0.0
        self.addCleanup(server._learn.update, at=0.0)
        common.api = lambda *a, **k: (200, {"id": 1, "created_at": "a", "username": "Ann / 1"})
        try:
            server.learn_account()
        finally:
            common.api = real
        self.assertTrue(aside.settled())
        self.assertEqual([s["owner"] for s in playing.history()["pending"]], ["1 a"])
        self.assertTrue(self.as_(self.ANN))  # paired again: the same account, so no question

    def test_damaged_notes_dont_give_saves_away(self):
        owner = {"server": "https://one.example", "account": "1 a", "name": "Ann / 1"}
        good = {"owner": owner, "sets": {}, "move": None}
        move = {"to": "x", "back": None, "record": False, "owner": owner, "signin": None}
        for bad in ("", "{", "null", "[]", "{}", json.dumps(dict(good, owner="Ann")), json.dumps(dict(good, owner={})),
                    json.dumps(dict(good, sets=[])), json.dumps(dict(good, sets={"x": 1})), json.dumps(dict(good, sets={"x": dict(owner, at=5)})),
                    json.dumps(dict(good, move="x")), json.dumps(dict(good, move=dict(move, owner=None))), json.dumps(dict(good, move=dict(move, to=5))),
                    json.dumps(dict(good, move={"to": "x"})), b"\xff\xfe"):
            shutil.rmtree(aside.folder(), ignore_errors=True)
            self.put(Mario="ann")
            with open(aside.NOTES, "wb") as f:
                f.write(bad if isinstance(bad, bytes) else bad.encode())
            self.assertFalse(self.as_(self.BOB), bad)
            q = aside.question()
            self.assertEqual((q["unknown"], q["owner"], q["saves"], q["back"]), (True, None, 1, None), bad)
            self.assertIn("Whose saves", aside.held())
            self.assertIsNone(self.answer(keep=False))
            self.assertEqual((self.tv(), [(s["name"], s["saves"]) for s in aside.sets()]), ({}, [(None, 1)]))
            self.assertTrue(aside.ready() and aside.held() is None)
        write(aside.NOTES, "")
        self.put(Mario="ann")
        self.assertFalse(self.as_(self.ANN))
        self.assertIsNone(self.answer(keep=True))
        self.assertEqual((aside.load()["owner"]["name"], self.tv()), ("Ann / 1", self.both(Mario="ann")))
        for n in (good, dict(good, move=move), dict(good, owner=None), dict(good, sets={"x": dict(owner, at="2026")})):
            write(aside.NOTES, json.dumps(n))
            self.assertEqual({k: aside.load()[k] for k in n}, n)

    def test_unreadable_notes_stop_the_sync(self):
        self.put(Mario="ann")
        self.as_(self.ANN)
        notes = read(aside.NOTES)
        os.remove(aside.NOTES)
        os.mkdir(aside.NOTES)  # reading it is an error, whoever runs the test
        for who in (self.ANN, self.BOB):
            self.assertFalse(self.as_(who))
            self.assertIsNone(aside.question())
            self.assertIn("can't read", aside.held())
            self.assertIn("can't read", aside.delete(["x"]))
        os.rmdir(aside.NOTES)
        write(aside.NOTES, notes)
        self.assertTrue(self.as_(self.ANN) and aside.held() is None)

    def test_no_game_starts_during_a_move(self):
        started = []
        for o, k, v in ((playing, "launch_game", lambda *a: started.append(a) or True), (appapi, "find_game", lambda t, r: ("x", {"playlist": "p"}, "/x"))):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        launch = lambda: appapi.app_route("POST", "/app/launch", {}, {"rom_id": 1})
        self.put(Mario="ann")
        self.as_(self.ANN)
        self.assertEqual(launch(), (400, {"error": "no core for this playlist"}))  # it got past the check
        self.as_(self.BOB)
        self.assertEqual(launch()[0], 409)  # not before the answer
        real = os.rename

        def stop(a, b):
            raise OSError("I/O error")
        os.rename = stop
        try:
            with self.assertRaises(OSError):
                self.answer(keep=False)
            self.assertIsNone(aside.question())
            self.assertEqual(launch()[0], 409)
            self.assertIn("I/O error", launch()[1]["error"])
            with self.assertRaisesRegex(RuntimeError, "still being moved"):
                netplay.netplay_launch(1, "t", "host")
            self.running = 1.0
            self.assertIn("Close RetroArch", launch()[1]["error"])
            self.running = None
        finally:
            os.rename = real
        self.assertEqual(launch()[0], 400)  # finished on the way
        self.assertTrue(aside.settled())
        self.assertEqual(started, [])

    def test_naming_an_account_can_be_cut_short(self):
        real, api = os.replace, common.api
        self.addCleanup(setattr, common, "api", api)
        self.addCleanup(server._learn.update, at=0.0)
        common.api = lambda *a, **k: (200, {"id": 1, "created_at": "a", "username": "Ann / 1"})
        for n in range(20):
            for p in (aside.NOTES, playing.PLAY):
                if os.path.exists(p):
                    os.remove(p)
            self.put(Mario="ann")
            self.as_(dict(self.ANN, account=None, account_name=None))
            playing.play_tick(1, 1000, common.owner(common.load_state()))
            playing.play_tick(None, 1060, "x")
            left, server._learn["at"] = [n], 0.0

            def stop(a, b):
                if not left[0]:
                    raise OSError("off")
                left[0] -= 1
                real(a, b)
            os.replace = stop
            try:
                server.learn_account()
                done = True
            except OSError:
                done = False
            finally:
                os.replace = real
            self.assertIsNone(aside.question())  # never a question about her own saves
            server._learn["at"] = 0.0
            server.learn_account()
            self.assertTrue(aside.ready())
            self.assertEqual([s["owner"] for s in playing.load_play()["pending"]], ["1 a"], n)
            self.assertNotIn("was", common.load_state())
            self.assertTrue(self.as_(self.ANN))
            if done:
                break
        self.assertGreater(n, 2)

    def test_play_history_that_cant_be_read_isnt_replaced(self):
        api = common.api
        self.addCleanup(setattr, common, "api", api)
        self.addCleanup(server._learn.update, at=0.0)
        common.api = lambda *a, **k: (200, {"id": 1, "created_at": "a", "username": "Ann / 1"})
        self.put(Mario="ann")
        self.as_(dict(self.ANN, account=None, account_name=None))
        playing.play_tick(1, 1000, common.owner(common.load_state()))
        playing.play_tick(None, 1060, "x")
        kept = playing.PLAY + ".kept"
        os.rename(playing.PLAY, kept)
        os.mkdir(playing.PLAY)  # reading it is an error, whoever runs the test
        server._learn["at"] = 0.0
        for _ in "12":
            with self.assertRaises(OSError):
                server.learn_account()
            with self.assertRaises(OSError):
                playing.play_tick(2, 2000, "1 a")
        self.assertEqual(playing.history()["pending"], [])  # the pages still open
        self.assertTrue(aside.ready())  # and saves aren't held up by it
        os.rmdir(playing.PLAY)
        os.rename(kept, playing.PLAY)
        server.learn_account()
        self.assertEqual([(s["owner"], s["rom_id"]) for s in playing.history()["pending"]], [("1 a", 1)])
        self.assertEqual(playing.history()["totals"]["1"]["count"], 1)
        self.assertNotIn("was", common.load_state())

    def test_damaged_play_history_is_kept_aside(self):
        for bad in ("", "{", "[]", "null", '{"current": 5}', '{"current": {"rom_id": 1}}', '{"pending": {}}', '{"pending": [1]}', '{"totals": []}',
                    '{"totals": {"1": 2}}'):
            write(playing.PLAY, bad)
            playing.play_tick(1, 1000, "1 a")
            self.assertEqual(playing.history()["current"]["rom_id"], 1, bad)
            if bad:
                self.assertEqual(read(playing.PLAY + ".damaged"), bad)
        os.remove(playing.PLAY + ".damaged")
        for good in ("{}", '{"current": null, "pending": [{"rom_id": 1}], "totals": {"1": {"ms": 5}}}'):
            write(playing.PLAY, good)
            playing.history()
            self.assertFalse(os.path.exists(playing.PLAY + ".damaged"), good)

    def test_put_aside_sign_ins_that_cant_be_read_arent_replaced(self):
        achievements.cheevos_save({"username": "AnnRA", "token": "t1"})
        self.put(Mario="ann")
        self.as_(self.ANN)
        self.as_(self.BOB)
        write(achievements.SIGNINS, json.dumps({"move": "1", "of": {"https://one.example 3 c": {"username": "CyRA", "token": "t3"}}}))

        def unreadable(path, *a, real=open, **k):
            if path == achievements.SIGNINS:
                raise OSError("I/O error")
            return real(path, *a, **k)
        real, builtins.open = open, unreadable
        try:
            with self.assertRaises(OSError):
                self.answer(keep=False)
            self.assertEqual((aside.ready(), achievements.cheevos_load()["username"]), (False, "AnnRA"))
        finally:
            builtins.open = real
        self.assertTrue(aside.ready())
        self.assertEqual({c["username"] for c in achievements.signins()["of"].values()}, {"AnnRA", "CyRA"})

    def test_nothing_before_retroarch_is_connected(self):
        common.save_config({})
        self.put(Mario="own")
        self.as_(self.ANN)
        self.as_(self.BOB)
        self.assertEqual((aside.question(), os.path.exists(aside.NOTES)), (None, False))

    def test_status_asks_and_the_relay_waits(self):
        self.put(Mario="ann")
        self.as_(self.ANN)
        self.assertIsNone(appapi.app_route("GET", "/app/status", {}, {})[1]["saves"])
        self.as_(self.BOB)
        q = appapi.app_route("GET", "/app/status", {}, {})[1]["saves"]
        self.assertNotIn("tb", json.dumps(q))
        relay_up()
        import base64
        auth = base64.b64encode(f"parlorcade:{common.secret('relay.key')}".encode()).decode()
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/sync/retroarch/manifest.server", headers={"Authorization": "Basic " + auth})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 503)
        e.exception.close()
        self.assertEqual(appapi.app_route("POST", "/app/saves/owner", {}, {"id": q["id"], "keep": "yes"})[0], 200)
        self.assertEqual(self.tv(), {})  # only a clear yes keeps them


if __name__ == "__main__":
    unittest.main()
