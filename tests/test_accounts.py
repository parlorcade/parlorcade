# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pairing, and changing to another server or account."""
import json, os, shutil, tempfile, threading, time, unittest
import urllib.error

from helpers import CloudSync, HOME, read, write
from parts import achievements, appapi, common, emulators, firmware, netplay, playing, removal, retroarch, saves, server


class Address(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(netplay.parse_address("192.0.2.50"), ("192.0.2.50", 55435))
        self.assertEqual(netplay.parse_address(" 192.0.2.50:55436 "), ("192.0.2.50", 55436))
        self.assertEqual(netplay.parse_address("handheld.lan"), ("handheld.lan", 55435))
        for bad in ("", "-L/tmp/x.so", "192.0.2.50:0", "192.0.2.50:99999", "a b", "192.0.2.50:x", "[::1]:55435"):
            self.assertIsNone(netplay.parse_address(bad), bad)


class SwitchServer(unittest.TestCase):
    def test_nothing_carries_over(self):
        saved, base = (common.BASE, common.CONFIG, common.SERVER), tempfile.mkdtemp(dir=HOME)
        common.BASE, common.CONFIG, common.SERVER = base, os.path.join(base, "config.json"), "https://one.example"
        try:
            for n in server.SERVER_FILES:
                write(os.path.join(base, n), "one")
            emulators.SERVER_SLUGS.update(at=time.time(), slugs={"nes"})
            firmware._firmware_done[1] = time.time()
            netplay._crc_cache["AB"] = (time.time(), {"id": 1})
            server.switch_server("https://two.example")
            self.assertEqual([n for n in server.SERVER_FILES if os.path.exists(os.path.join(base, n))], [])
            self.assertFalse(emulators.SERVER_SLUGS["slugs"] or firmware._firmware_done or netplay._crc_cache)
            server.switch_server("https://one.example")
            self.assertEqual({read(os.path.join(base, n)) for n in server.SERVER_FILES}, {"one"})
        finally:
            common.BASE, common.CONFIG, common.SERVER = saved


class Tokens(unittest.TestCase):
    """The token goes to the server that gave it, and nowhere else."""
    def setUp(self):
        import http.server
        self.saved = [(m, n, getattr(m, n)) for m, n in ((common, "BASE"), (common, "STATE"), (common, "SERVER"), (server.time, "sleep"))]
        common.BASE = tempfile.mkdtemp(dir=HOME)
        common.STATE = os.path.join(common.BASE, "state.json")
        self.got, self.answer, self.servers = [], {}, []
        test = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def any(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                here = self.server.server_port
                test.got.append((here, self.command, self.path, self.headers.get("Authorization")))
                code, headers, body = test.answer.get(self.path, (200, {}, b"{}"))
                self.send_response(code)
                for k, v in dict(headers, **{"Content-Length": str(len(body))}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
            do_GET = do_POST = do_PUT = do_DELETE = any
        for _ in range(2):
            s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.servers.append(s)
        self.one, self.two = [f"http://127.0.0.1:{s.server_port}" for s in self.servers]
        common.SERVER = self.one

    def tearDown(self):
        for m, n, v in self.saved:
            setattr(m, n, v)
        for s in self.servers:
            s.shutdown()
            s.server_close()

    def pair(self, server):
        common.save_state({"access_token": "SECRET", "device_id": "d", "server": server})
        return common.load_state().get("access_token")

    def test_redirects(self):
        t = self.pair(self.one)
        self.answer["/out"] = (302, {"Location": self.two + "/x"}, b"")
        self.answer["/in"] = (302, {"Location": "/x"}, b"")
        self.assertEqual(common.api("GET", "/out", token=t)[0], 302)
        self.assertEqual({g[0] for g in self.got}, {self.servers[0].server_port})
        self.assertEqual(common.api("GET", "/in", token=t), (200, {}))

    def test_a_switch_halfway(self):
        t = self.pair(self.one)
        common.SERVER = self.two
        common.api("GET", "/x", token=t)
        self.assertEqual(self.got[0][0], self.servers[0].server_port)
        self.assertEqual(common.load_state(), {})  # the other server's pairing isn't this one's
        common.ROM_CACHE.pop(9, None)
        common.cache_rom({"id": 9}, t)
        self.assertNotIn(9, common.ROM_CACHE)

    def test_signed_out(self):
        t = self.pair(self.one)
        self.answer["/x"] = (401, {}, b"")
        common.api("GET", "/y", token=t)
        self.assertFalse(common.signed_out())
        common.api("GET", "/x", token=t)
        self.assertTrue(common.signed_out())
        self.assertFalse(appapi.app_route("GET", "/app/status", {}, {})[1]["paired"])
        common.api("GET", "/y", token=t)
        self.assertFalse(common.signed_out())

    def test_pairing_ends_with_the_switch(self):
        server.time.sleep = lambda s: None
        r = {"expires_in": 600, "device_code": "c"}
        self.answer["/api/auth/device/token"] = (200, {}, b'{"access_token": "NEW", "device_id": "n", "scopes": [], "expires_at": null}')
        wanted = iter([True, False])  # approved just as the TV is switched away
        with self.assertRaises(RuntimeError):
            server.pair_wait(r, self.one, lambda: next(wanted))
        self.assertEqual(self.got[-1][:3], (self.servers[0].server_port, "DELETE", "/api/devices/n"))
        self.assertFalse(os.path.exists(common.STATE))
        server.pair_wait(r, self.one)
        self.assertEqual(common.load_state()["access_token"], "NEW")

    def test_the_app_hears_of_a_removal_under_way(self):
        ask = lambda: appapi.app_route("GET", "/app/status", {}, {})[1]["removing"]
        self.assertIs(ask(), False)
        self.addCleanup(removal.REMOVE_JOB.update, dict(removal.REMOVE_JOB))
        removal.REMOVE_JOB["running"] = True
        self.assertIs(ask(), True)

    def test_removal_tells_every_server(self):
        self.pair(self.one)
        d = os.path.join(common.BASE, "servers", "two")
        os.makedirs(d)
        write(os.path.join(d, "state.json"), json.dumps({"access_token": "OLD", "device_id": "e", "server": self.two}))
        server.unpair()
        self.assertEqual({(g[0], g[2], g[3]) for g in self.got},
                         {(self.servers[0].server_port, "/api/devices/d", "Bearer SECRET"),
                          (self.servers[1].server_port, "/api/devices/e", "Bearer OLD")})

    def test_unencrypted_is_asked_about(self):
        self.answer["/api/heartbeat"] = (200, {}, b'{"SYSTEM": {"VERSION": "5.5.2"}}')
        code, out = appapi.app_route("POST", "/app/setup", {}, {"server": self.two})
        self.assertEqual((code, out["open"], common.SERVER), (409, self.two, self.one))

    def test_a_bad_certificate_is_no_reason_to_go_without(self):
        tried = []

        def refuse(req, timeout=0):
            tried.append(req.full_url)
            raise urllib.error.URLError("[SSL: CERTIFICATE_VERIFY_FAILED] self-signed")
        real, server.urllib.request.urlopen = server.urllib.request.urlopen, refuse
        try:
            self.assertIn("certificate", server.check_server("romm.example")[2])
        finally:
            server.urllib.request.urlopen = real
        self.assertEqual(tried, ["https://romm.example/api/heartbeat"])


class Accounts(unittest.TestCase):
    """What belongs to one RomM account stays with it when another is paired."""
    def setUp(self):
        for o, k, v in ((playing, "PLAY", os.path.join(tempfile.mkdtemp(dir=HOME), "play.json")), (common, "api", self.api),
                        (achievements, "ME_CACHE", {"token": None, "at": 0, "me": {}})):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        self.sent, self.up = [], True

    def api(self, method, path, body=None, token=None, **_):
        if not self.up:
            raise urllib.error.URLError("no network")
        if path == "/api/play-sessions":
            self.sent.append((token, body["device_id"], [s["rom_id"] for s in body["sessions"]]))
            self.assertEqual({k for s in body["sessions"] for k in s}, {"rom_id", "start_time", "end_time", "duration_ms"})
            return 201, {}
        return 200, {"ra_username": token}

    def play(self, rom, owner, at):
        playing.play_tick(rom, at, owner)
        playing.play_tick(None, at + 60, owner)

    def test_waiting_play_time_isnt_sent_to_another_account(self):
        self.play(1, "ann", 1000)
        self.play(2, "bob", 2000)
        playing.play_tick(3, 3000, "bob")  # and ann pairs during this one
        playing.play_tick(3, 3060, "ann")
        playing.play_tick(None, 3100, "ann")
        playing.play_upload("t-bob", 7, "bob")
        playing.play_upload("t-bob", 7, "bob")  # nothing left of his
        self.assertEqual(self.sent, [("t-bob", 7, [2, 3])])
        self.assertEqual([s["rom_id"] for s in playing.history()["pending"]], [1])
        playing.play_upload("t-ann", 8, "ann")
        self.assertEqual(self.sent[1:], [("t-ann", 8, [1])])
        self.assertEqual(playing.history()["pending"], [])
        self.assertEqual(set(playing.history()["totals"]), {"1", "2", "3"})  # the TV's, whoever played

    def test_more_than_one_request_takes(self):
        for n in range(1, 151):
            self.play(n, "ann" if n % 2 else "bob", 1000 * (n + 1))
        self.play(500, "ann", 10 ** 6)
        for _ in range(3):
            playing.play_upload("t", 7, "bob")
        self.assertEqual([len(s[2]) for s in self.sent], [75])
        for n in range(200, 330):
            self.play(n, "bob", 1000 * (n + 10 ** 4))
        playing.play_upload("t", 7, "bob")
        playing.play_upload("t", 7, "bob")
        self.assertEqual([len(s[2]) for s in self.sent], [75, 100, 30])
        self.assertEqual(len(playing.history()["pending"]), 76)

    def test_an_account_romm_doesnt_name(self):
        self.assertEqual(common.owner({"account": "1 x", "device_id": "a"}), "1 x")
        self.assertNotEqual(common.owner({"account": None, "device_id": "a"}), common.owner({"account": None, "device_id": "b"}))

    def test_one_accounts_achievements_arent_shown_to_the_next(self):
        self.assertEqual(achievements.romm_me("ann"), {"ra_username": "ann"})
        self.assertEqual(achievements.romm_me("bob"), {"ra_username": "bob"})
        self.up = False
        self.assertEqual(achievements.romm_me("bob"), {"ra_username": "bob"})
        achievements.ME_CACHE["at"] = 0  # too old, but RomM is away: still his
        self.assertEqual(achievements.romm_me("bob"), {"ra_username": "bob"})
        self.assertEqual(achievements.romm_me("ann"), {})


class Switching(CloudSync):
    """The saves, when the TV is paired with another server or account."""
    def ready_to_pair(self):
        self.in_setup({"retroarch_connected": True})
        for o, k, v in ((common, "STATE", os.path.join(common.BASE, "state.json")), (server.time, "sleep", lambda s: None),
                        (common, "load_state", type(self).__dict__["state"])):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)

    def pair_as(self, me, code=200):
        """Pair the TV with the account RomM describes as `me`. self.asked has the requests made."""
        self.asked = asked = []

        def api(method, path, body=None, token=None, **_):
            asked.append((method, path))
            if path == "/api/auth/device/token":
                return 200, {"access_token": f"t{len(asked)}", "device_id": 7, "scopes": [], "expires_at": None}
            if path == "/api/users/me":
                if isinstance(me, Exception):
                    raise me
                return code, me
            return 200, {}
        real, common.api = common.api, api
        try:
            server.pair_wait({"expires_in": 60, "device_code": "c"}, common.SERVER)
        finally:
            common.api = real

    def test_another_account_on_the_same_server(self):
        ra = self.tv()
        self.ready_to_pair()
        ann, bob = {"id": 1, "created_at": "2026-01-01"}, {"id": 2, "created_at": "2026-01-02"}
        write(os.path.join(ra, "saves/S/Game.srm"), "tv")
        for me, code, kept in ((ann, 200, False),  # nobody knows whose record it was
                               (ann, 200, True), (bob, 200, False), (bob, 200, True), (ann, 200, False),
                               (dict(ann, created_at="2026-12-01"), 200, False),  # the server was set up anew
                               *[(half, 200, False) for half in ({"id": 7}, {"id": 7, "created_at": " "}, {"created_at": "2026-01-01"},
                                                                 {"id": True, "created_at": "2026-01-01"}) for _ in "12"],
                               (bob, 500, False), (None, 200, False), (OSError("no network"), 200, False),
                               (OSError("no network"), 200, False)):  # not known twice isn't the same
            write(saves.MANIFEST, "[]")
            self.pair_as(me, code)
            self.assertEqual(os.path.exists(saves.MANIFEST), kept, (me, code))
            self.assertTrue(common.load_state()["access_token"])
            self.assertEqual(read(os.path.join(ra, "saves/S/Game.srm")), "tv")
        # Before RetroArch is connected the record isn't ours to touch.
        common.save_config({})
        write(saves.MANIFEST, "[]")
        self.pair_as(bob)
        self.assertTrue(os.path.exists(saves.MANIFEST))

    def test_no_pairing_if_the_record_cant_be_cleared(self):
        self.tv()
        self.ready_to_pair()

        def forget():
            raise OSError("read-only")
        self.addCleanup(setattr, saves, "forget", saves.forget)
        saves.forget = forget
        with self.assertRaises(OSError):
            self.pair_as({"id": 2, "created_at": "x"})
        self.assertEqual(self.asked[-1], ("DELETE", "/api/devices/7"))
        self.assertFalse(os.path.exists(common.STATE))

    def in_setup(self, cfg):
        """A TV where the first server's address was typed, and this much was done."""
        base = tempfile.mkdtemp(dir=HOME)
        for k, v in (("BASE", base), ("CONFIG", os.path.join(base, "config.json")), ("SERVER", "https://one.example"), ("PREVIEW", False)):
            self.addCleanup(setattr, common, k, getattr(common, k))
            setattr(common, k, v)
        common.save_config(cfg)

    def test_retroarch_isnt_touched_by_a_switch_before_its_connected(self):
        ra = self.tv()
        write(saves.MANIFEST, "[]")
        self.in_setup({"server": "https://one.example"})
        before = {p: read(os.path.join(d, p)) for d, _, names in os.walk(ra) for p in names}
        used = []
        rights = common.as_retroarch
        self.addCleanup(setattr, common, "as_retroarch", rights)
        common.as_retroarch = lambda *a: used.append(a) or rights(*a)
        server.switch_server("https://two.example")
        self.assertEqual((common.SERVER, used), ("https://two.example", []))
        self.assertEqual({p: read(os.path.join(d, p)) for d, _, names in os.walk(ra) for p in names}, before)

    def test_the_server_can_be_switched_without_retroarch(self):
        ra = self.tv()
        shutil.rmtree(ra)

        def as_retroarch(folder=None):
            raise FileNotFoundError(ra)  # as on a TV, where its folder's owner is looked up
        self.addCleanup(setattr, common, "as_retroarch", common.as_retroarch)
        common.as_retroarch = as_retroarch
        for cfg in ({}, {"retroarch_connected": True}):  # not installed yet, and removed since
            self.in_setup(cfg)
            server.switch_server("https://two.example")
            self.assertEqual(common.SERVER, "https://two.example")
            self.assertFalse(os.path.exists(ra))

    def test_connecting_forgets_a_sync_with_somewhere_else(self):
        self.tv()
        self.in_setup({"retroarch_connected": True})
        for k, v in (("CFG_BEFORE", os.path.join(common.BASE, "before")), ("PUT_BACK", os.path.join(common.BASE, "put-back"))):
            self.addCleanup(setattr, retroarch, k, getattr(retroarch, k))
            setattr(retroarch, k, v)
        ours = read(common.RA_CFG)
        for cfg, kept in ((ours, True), (ours.replace(common.RELAY_URL, "https://dav.example.com/"), False),
                          (ours.replace('"webdav"', '"icloud"'), False), (ours.replace('enable = "true"', 'enable = "false"'), True)):
            write(common.RA_CFG, cfg)
            write(saves.MANIFEST, "[]")
            retroarch.ensure_ra_settings()
            self.assertEqual(os.path.exists(saves.MANIFEST), kept, cfg)
            self.assertIn(common.RELAY_URL, read(common.RA_CFG))
        theirs = ours.replace(common.RELAY_URL, "https://dav.example.com/")
        write(common.RA_CFG, theirs)
        mark = retroarch.cfg_mark()  # the app was away for an update, and the settings were put back meanwhile
        for cfg, note, kept in ((theirs, mark, True), (theirs + "# RetroArch ran\n", mark, False),
                                (theirs, dict(mark, boot="an earlier start of the TV"), False)):
            write(common.RA_CFG, cfg)
            write(saves.MANIFEST, "[]")
            write(retroarch.PUT_BACK, json.dumps(note))
            retroarch.ensure_ra_settings()
            self.assertEqual(os.path.exists(saves.MANIFEST), kept, note)
            self.assertFalse(os.path.exists(retroarch.PUT_BACK))

    def test_the_record_stays_when_the_first_server_is_set(self):
        self.tv()
        base = tempfile.mkdtemp(dir=HOME)
        for k, v in (("BASE", base), ("CONFIG", os.path.join(base, "config.json")), ("SERVER", ""), ("PREVIEW", False)):
            self.addCleanup(setattr, common, k, getattr(common, k))
            setattr(common, k, v)
        write(saves.MANIFEST, "[]")
        server.switch_server("https://one.example")
        self.assertTrue(os.path.exists(saves.MANIFEST))


if __name__ == "__main__":
    unittest.main()
