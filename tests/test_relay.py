# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The HTTP side: who may ask, the app's pages, and the files passed on to RomM."""
import copy, json, os, socket, tempfile, threading, time, unittest
import urllib.request, urllib.error

from helpers import CloudSync, HOME, PORT, relay_up
from parts import achievements, appapi, aside, common, drives, installs, netplay, playing, relay


class Relay(unittest.TestCase):
    def test_paths(self):
        ok = ("/api/sync/retroarch", "/api/sync/retroarch/saves/snes/a.srm",
              "/api/sync/retroarch/states/x%20y.state")
        bad = ("/api/roms", "/api/sync/retroarchX", "/api/sync/retroarch/../roms",
               "/api/sync/retroarch/%2e%2e/roms", "/api/sync/retroarch/./a",
               "/api/sync/retroarch/a\\b", "/api/sync/retroarch/%5c")
        for p in ok:
            self.assertTrue(relay.relay_path_ok(p), p)
        for p in bad:
            self.assertFalse(relay.relay_path_ok(p), p)


class Pages(unittest.TestCase):
    """The app's pages through their real handlers, with only RomM made up."""
    ROM = {"id": 7, "name": "Game", "fs_name": "G.nes", "platform_slug": "nes", "platform_display_name": "NES", "summary": "About",
           "first_release_date": 662688000000, "metadatum": {"genres": ["Platform"]}, "path_cover_large": "/c.png",
           "merged_screenshots": ["/s.png"], "rom_user": {"last_played": "2026-12-01"}, "youtube_video_id": "x", "files": [],
           "ra_id": 5, "merged_ra_metadata": {"achievements": [{"ra_id": 1, "title": "First", "points": 5, "display_order": 1}]}}

    def setUp(self):
        d = tempfile.mkdtemp(dir=HOME)
        # Locks of its own: a page that never lets go of one mustn't stop the other tests.
        for o, k, v in ((common, "BASE", d), (common, "CONFIG", d + "/config.json"), (common, "STATE", d + "/state.json"),
                        (common, "SERVER", "https://one.example"), (common, "LOCK", threading.RLock()), (common, "api", self.api),
                        (installs, "TRACKED", d + "/installed.json"), (playing, "PLAY", d + "/play.json"),
                        (playing, "PLAY_LOCK", threading.Lock()), (achievements, "FRESH_LOCK", threading.Lock()),
                        (achievements, "CHEEVOS", d + "/cheevos.json"), (achievements, "FRESH", d + "/unlocks.json"),
                        (achievements, "RA_INDEX", d + "/ra-index.json"), (aside, "NOTES", d + "/saves.json"),
                        (common, "RA", d + "/retroarch"), (common, "ROMS", d + "/roms"), (netplay, "lobby_rooms", lambda: []),
                        (netplay, "lan_rooms", lambda *a: []), (drives, "usb_drives", lambda: []), (common, "luna", lambda *a, **k: {})):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        for folder in (common.RA, common.ROMS):
            os.mkdir(folder)
        common.save_state({"access_token": "t", "device_id": "d", "server": "https://one.example"})
        common.save_notes(playing.PLAY, {"current": None, "pending": [], "totals": {"7": {"ms": 60000, "count": 2, "last": 5}}})

    def api(self, method, path, *a, **k):
        return 200, copy.deepcopy(self.ROM) if path.startswith("/api/roms/7") else [] if path.endswith("/installs") else {}

    def get(self, path, query=None):
        """What the page gives, or a failure if it never answers."""
        got = []

        def ask():
            try:
                got.append(appapi.app_route("GET", path, query or {}, None))
            except Exception as e:
                got.append((500, {"error": repr(e)}))
        t = threading.Thread(target=ask, daemon=True)
        t.start()
        t.join(10)
        self.assertTrue(got, f"{path} never answered")
        for lock in (playing.PLAY_LOCK, achievements.FRESH_LOCK):
            self.assertFalse(lock.locked(), path)
        return got[0]

    def test_a_games_page(self):
        code, page = self.get("/app/rom/7")
        self.assertEqual(code, 200, page)
        self.assertEqual({k: page[k] for k in ("summary", "year", "genres", "platform", "cover", "screenshots", "supported", "last_played", "trailer")},
                         {"summary": "About", "year": 1991, "genres": ["Platform"], "platform": "NES", "cover": "https://one.example/c.png",
                          "screenshots": ["https://one.example/s.png"], "supported": True, "last_played": "2026-12-01", "trailer": True})
        self.assertEqual(page["played"], {"ms": 60000, "count": 2, "last": 5})
        self.assertIn("signed_in", page["achievements"])
        os.remove(playing.PLAY)
        os.mkdir(playing.PLAY)  # can't be read: only the play time is missing
        code, page = self.get("/app/rom/7")
        self.assertEqual((code, page["played"], page["summary"]), (200, None, "About"))

    def test_every_page_answers_and_lets_go(self):
        pages = [p for (m, p), (_, _, _) in appapi.ROUTES.items() if m == "GET"]
        self.assertIn("/app/rom/<id>", pages)
        for p in pages:
            code, out = self.get(p.replace("<id>", "7"), {"limit": "10", "offset": "0"})
            self.assertEqual(code, 200, (p, out))


class Access(unittest.TestCase):
    """The service's HTTP side: only the app (with its key) and only when
    addressed to the loopback name."""
    @classmethod
    def setUpClass(cls):
        relay_up()
        cls.key = common.secret("app.key")

    def get(self, path, headers=None):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            with e:
                return e.code

    def test_app_needs_its_key(self):
        self.assertEqual(self.get("/app/status"), 403)
        self.assertEqual(self.get("/app/status", {"X-Parlorcade-Key": "wrong"}), 403)
        self.assertEqual(self.get("/app/status", {"X-Parlorcade-Key": self.key}), 200)

    def test_other_origins_are_refused(self):
        self.assertEqual(self.get("/app/status", {"X-Parlorcade-Key": self.key, "Origin": "null"}), 200)
        self.assertEqual(self.get("/app/status", {"X-Parlorcade-Key": self.key,
                                                  "Origin": "https://evil.example"}), 403)

    def test_rebound_host_is_refused(self):
        self.assertEqual(self.get("/app/status", {"X-Parlorcade-Key": self.key,
                                                  "Host": f"evil.example:{PORT}"}), 403)

    def test_relay_needs_its_password(self):
        self.assertEqual(self.get("/api/sync/retroarch/"), 401)
        self.assertEqual(self.get("/api/sync/retroarch/../../api/roms"), 404)

    def raw(self, text):
        with socket.create_connection(("127.0.0.1", PORT), 5) as s:
            s.sendall(text.encode())
            return s.recv(100).split(b"\r\n")[0]

    def test_large_bodies_are_not_taken_in(self):
        host = f"Host: 127.0.0.1:{PORT}\r\n"
        for headers in ("Content-Length: 99999999999\r\n", "Content-Length: -5\r\n", "Transfer-Encoding: chunked\r\n"):
            body = "\r\nfffffff0\r\n" if "chunked" in headers else "\r\n"
            self.assertIn(b" 413 ", self.raw(f"POST /app/status HTTP/1.1\r\n{host}{headers}{body}"))
            self.assertIn(b" 401 ", self.raw(f"PUT /api/sync/retroarch/saves/a/b.srm HTTP/1.1\r\n{host}{headers}{body}"))

    def test_too_many_connections(self):
        idle = [socket.create_connection(("127.0.0.1", PORT), 5) for _ in range(relay.CONNECTIONS + 5)]
        try:
            idle[-1].settimeout(5)
            self.assertEqual(idle[-1].recv(1), b"")  # turned away
        finally:
            for s in idle:
                s.close()
        for _ in range(50):
            try:
                return self.assertEqual(self.get("/app/status"), 403)
            except OSError:
                time.sleep(0.1)
        self.fail("no room again after they left")


class Stash(CloudSync):
    """Cloud Sync saves RomM won't take as a game's save are kept in its
    config/ file store and listed back at their own paths."""
    def test_paths(self):
        self.assertEqual(relay.stash_path("/api/sync/retroarch/saves/FinalBurn%20Neo/fbneo/samsho.fs"),
                         ("/api/sync/retroarch/config/parlorcade-saves/saves/FinalBurn%20Neo/fbneo/samsho.fs", True))
        self.assertEqual(relay.stash_path("/api/sync/retroarch/saves/PCSX-ReARMed/pcsx-card2.mcd")[1], False)
        self.assertIsNone(relay.stash_path("/api/sync/retroarch/manifest.server"))
        self.assertIsNone(relay.stash_path("/api/sync/retroarch/config/retroarch.cfg"))

    def test_a_game_save_goes_to_romm_as_before(self):
        self.assertEqual(self.call("PUT", "saves/Snes9x/Game A.srm", b"a")[0], 201)
        self.assertIn("saves/Snes9x/Game A.srm", self.store)

    def test_refused_saves_round_trip(self):
        for rel in ("saves/PCSX-ReARMed/pcsx-card2.mcd", "saves/FinalBurn Neo/fbneo/samsho.fs"):
            self.assertEqual(self.call("PUT", rel, b"x")[0], 201, rel)
            self.assertIn("config/parlorcade-saves/" + rel, self.store)
            self.assertEqual(self.call("GET", rel), (200, b"x"))
        paths = [e["path"] for e in json.loads(self.call("GET", "manifest.server")[1])]
        self.assertIn("saves/FinalBurn Neo/fbneo/samsho.fs", paths)
        self.assertFalse(any(p.startswith("config/parlorcade-saves/") for p in paths))
        self.assertEqual(self.call("DELETE", "saves/PCSX-ReARMed/pcsx-card2.mcd")[0], 204)
        self.assertNotIn("config/parlorcade-saves/saves/PCSX-ReARMed/pcsx-card2.mcd", self.store)

    def test_romms_own_copy_wins_in_the_manifest(self):
        data = json.dumps([{"path": "config/parlorcade-saves/saves/S/Game.srm", "hash": "old"},
                           {"path": "saves/S/Game.srm", "hash": "new"}]).encode()
        self.assertEqual(json.loads(relay.unstash_manifest(data)), [{"path": "saves/S/Game.srm", "hash": "new"}])


if __name__ == "__main__":
    unittest.main()
