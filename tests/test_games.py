# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Installing and removing games, emulators and BIOS files."""
import hashlib, json, os, re, tempfile, threading, time, unittest
import urllib.request

from helpers import HOME, load, read, Storage, write
from parts import appapi, common, conflicts, drives, emulators, firmware, installs, playing, states


class Emulators(unittest.TestCase):
    def test_only_over_https(self):
        import io, zipfile
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("x_libretro.so", b"\x7fELF core")
        asked, old = [], (common.RA, firmware.ADDED, urllib.request.urlopen, common.PREVIEW)
        with tempfile.TemporaryDirectory() as d:
            common.RA, firmware.ADDED, common.PREVIEW = d, d + "/added.json", False
            try:
                for end, installed in (("http://elsewhere/x", False), ("https://elsewhere/x", True)):
                    def urlopen(req, timeout=0):
                        asked.append(req.full_url)
                        r = io.BytesIO(z.getvalue())
                        r.geturl, r.headers = lambda: end, {}
                        return r
                    urllib.request.urlopen = urlopen
                    emulators.install_cores(["x_libretro.so"])
                    self.assertEqual(os.path.exists(d + "/cores/x_libretro.so"), installed)
            finally:
                common.RA, firmware.ADDED, urllib.request.urlopen, common.PREVIEW = old
        self.assertTrue(all(u.startswith("https://") for u in asked))


class Builds(unittest.TestCase):
    """Switching between the two sets of emulators."""
    def setUp(self):
        import io, zipfile, zlib
        d = tempfile.mkdtemp(dir=HOME)
        self.cores, self.asked, self.bad = d + "/cores", [], set()
        self.has = {"standard": {"a": b"\x7fELF a1", "b": b"\x7fELF b1"}, "nightly": {"a": b"\x7fELF a2", "b": b"\x7fELF b1"}}
        self.day = {"standard": "2026-12-27", "nightly": "2027-01-01"}

        def zipped(so, data):
            z = io.BytesIO()
            with zipfile.ZipFile(z, "w") as f:
                f.writestr(zipfile.ZipInfo(so), data)
            return z.getvalue()

        def urlopen(req, timeout=0):
            url = req.full_url
            which = next(w for w, u in emulators.BUILDS.items() if url.startswith(u))
            name = url[len(emulators.BUILDS[which]):]
            if name == ".index-extended":  # one lists the zips' checksums, the other the emulators'
                out = "".join(f"{self.day[which]} {zlib.crc32(zipped(c + '_libretro.so', data) if which == 'standard' else data):08x} {c}_libretro.so.zip\n"
                              for c, data in self.has[which].items()).encode()
            else:
                self.asked.append((which, name[0]))
                out = zipped(name[:-4], self.has[which][name[0]])
            r = io.BytesIO(out)
            r.geturl, r.headers = lambda: url, {}
            return r
        for o, k, v in ((common, "RA", d), (common, "PREVIEW", False), (common, "CONFIG", d + "/config.json"),
                        (firmware, "ADDED", d + "/added.json"),
                        (emulators, "_lists", {}), (urllib.request, "urlopen", urlopen), (playing, "retroarch_started", lambda: None),
                        (emulators.netplay, "core_loads", lambda p: read(p) not in self.bad)):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        emulators.install_cores(["a_libretro.so", "b_libretro.so"])
        self.asked.clear()

    def choose(self, which):
        code, r = appapi.app_route("POST", "/app/builds", {}, {"builds": which})
        for _ in range(500):
            if not emulators.CORE_JOB["running"]:
                break
            time.sleep(0.01)
        return code, r.get("updating"), [read(f"{self.cores}/{c}_libretro.so")[-2:] for c in "ab"]

    def test_there_and_back(self):
        self.assertEqual(emulators.outdated("standard"), [])
        self.assertEqual(self.choose("nightly"), (200, 2, ["a2", "b1"]))
        self.assertEqual(self.asked, [("nightly", "a")])  # b is the same in both
        self.assertEqual(self.choose("nightly")[1], 0)
        self.has["nightly"]["b"] = b"\x7fELF b2"
        emulators._lists.clear()
        self.assertEqual(emulators.builds_info()["sets"]["nightly"], {"date": "2027-01-01", "outdated": 1})
        self.assertEqual(self.choose("nightly"), (200, 1, ["a2", "b2"]))
        self.assertEqual(self.choose("standard"), (200, 2, ["a1", "b1"]))
        self.assertEqual(emulators.builds(), "standard")

    def test_save_states(self):
        a = "a_libretro.so"
        self.addCleanup(setattr, conflicts, "cores", conflicts.cores)
        conflicts.cores = lambda: {a: "Core A", "b_libretro.so": "Core B"}
        self.addCleanup(setattr, states, "NOTES", states.NOTES)
        states.NOTES = common.RA + "/state-builds.json"
        d = common.RA + "/states/Core A/"
        os.makedirs(d)
        os.makedirs(common.RA + "/states/Core B")
        for n, at in (("Game.state", 10), ("Game.state.png", 99), ("Game.state1", 5), ("Other.state.auto", 10)):
            write(d + n, "standard " + n)
            os.utime(d + n, (at, at))
        write(common.RA + "/states/Core B/Game.state", "b")

        def ask(game="Game", core=a):
            q = states.question(game, core)
            return q and (q["made"], q["now"], [s["slot"] for s in q["states"]], [s["slot"] for s in q["rest"]])
        post = lambda **body: appapi.app_route("POST", "/app/builds/state", {}, body)[0]
        self.assertIsNone(ask())
        self.choose("nightly")
        self.assertEqual(ask(), ("standard", "nightly", ["0", "1"], []))
        self.assertEqual(ask("Other"), ("standard", "nightly", ["auto"], []))
        self.assertIsNone(ask("Gam"))
        self.assertIsNone(ask("Game", "b_libretro.so"))  # the same in both sets, so nothing changed
        # A newer one from this build doesn't hide the others, and one that's overwritten is this build's.
        write(d + "Game.state2", "nightly")
        write(d + "Game.state1", "nightly too")
        self.assertEqual((ask()[2], sorted(ask()[3])), (["0"], ["1", "2"]))
        # Answered: not again for that state, also after other states are made.
        self.assertEqual(post(core=a, game="Game"), 200)
        self.assertIsNone(ask())
        self.assertIsNotNone(ask("Other"))
        write(d + "Game.state3", "nightly")
        self.assertIsNone(ask())
        # Going back for one emulator leaves the choice as it was. Now the nightly ones are the others.
        self.assertEqual(post(core=a, to="standard"), 200)
        for _ in range(500):
            if not emulators.CORE_JOB["running"]:
                break
            time.sleep(0.01)
        self.assertEqual((emulators.builds(), emulators.set_of(a), emulators.outdated("nightly")), ("nightly", "standard", [a]))
        self.assertEqual((sorted(ask()[2]), ask()[3]), (["1", "2", "3"], ["0"]))
        post(core=a, game="Game")
        self.assertIsNone(ask())
        write(d + "Game.state1", "standard again")
        self.assertIsNone(ask())
        self.choose("nightly")
        self.assertEqual((ask()[2], sorted(ask()[3])), (["1", "0"], ["2", "3"]))  # slot 1 is a new one to ask about
        self.assertEqual([post(core="../x", to="standard"), post(core=a, to="elsewhere")], [400, 400])

    def test_one_that_doesnt_load_changes_nothing(self):
        self.bad.add("\x7fELF a2")
        self.assertEqual(self.choose("nightly")[2], ["a1", "b1"])
        self.assertEqual(emulators.CORE_JOB["failed"], ["a_libretro.so"])
        self.assertEqual(emulators.outdated("nightly"), ["a_libretro.so"])
        self.assertEqual(sorted(os.listdir(self.cores)), ["a_libretro.so", "b_libretro.so"])

    def test_replacing_fails(self):
        real, so = os.replace, "a_libretro.so"

        def fails(a, b):
            if b.endswith("/" + so):
                raise OSError("no space left")
            real(a, b)
        self.addCleanup(setattr, os, "replace", real)
        for _ in range(2):  # also when it goes wrong again
            os.replace = fails
            self.assertEqual(self.choose("nightly")[2][0], "a1")
            os.replace = real
            self.assertEqual((emulators.CORE_JOB["failed"], emulators.set_of(so)), ([so], "standard"))
            self.assertEqual(emulators.builds_info()["others"], 0)  # the old one is still Parlorcade's
            self.assertEqual(emulators.outdated("nightly"), [so])
        self.assertEqual(self.choose("nightly"), (200, 1, ["a2", "b1"]))
        self.assertEqual((emulators.set_of(so), emulators.outdated("nightly")), ("nightly", []))

    def test_without_the_list(self):
        real = emulators.build_list

        def no_list(which):
            raise OSError("no answer")
        self.addCleanup(setattr, emulators, "build_list", real)
        emulators.build_list = no_list
        emulators.install_cores(["a_libretro.so"], "nightly")
        emulators.build_list = real
        self.assertEqual((read(self.cores + "/a_libretro.so")[-2:], emulators.set_of("a_libretro.so")), ("a2", "nightly"))
        self.assertIn("a_libretro.so", emulators.outdated("nightly"))  # it can't tell how new that one is

    def test_the_owners_emulators_stay(self):
        write(self.cores + "/a_libretro.so", "\x7fELF mine")
        self.assertEqual(self.choose("nightly"), (200, 1, ["ne", "b1"]))
        i = emulators.builds_info()
        self.assertEqual((i["installed"], i["others"]), (1, 1))

    def test_from_before_there_were_notes(self):
        a = firmware.load_added()
        for m in a["cores"].values():
            del m["build"]
        write(firmware.ADDED, json.dumps(a))
        self.assertEqual([len(emulators.outdated(w)) for w in emulators.BUILDS], [2, 2])  # it can't tell, so it offers them
        self.assertEqual(self.choose("standard"), (200, 2, ["a1", "b1"]))
        self.assertEqual(emulators.outdated("standard"), [])

    def test_refused(self):
        self.assertEqual(self.choose("https://elsewhere/")[0], 400)
        playing.retroarch_started = lambda: 1
        self.assertEqual(self.choose("nightly")[0], 409)
        playing.retroarch_started = lambda: None

        def down(*a, **k):
            raise OSError("down")
        urllib.request.urlopen = down
        emulators._lists.clear()
        self.assertEqual(self.choose("nightly"), (502, None, ["a1", "b1"]))
        self.assertEqual(emulators.builds(), "standard")
        self.assertEqual(emulators.builds_info()["sets"]["nightly"], {"error": True})


class Games(Storage):
    """The list of games on the TV, and what happens to their files."""
    def test_a_lost_playlist_never_costs_games(self):
        for damage in (os.remove, lambda p: write(p, '{"items": [{"pa')):
            a, b = self.add("A.nes"), self.add("B.nes")
            damage(self.lpl)
            c = self.add("C.nes")
            for _ in range(3):
                installs.reconcile()
            self.assertEqual(self.labels(), ["A", "B", "C"])
            self.assertTrue(all(os.path.exists(p) for p in (a, b, c)))

    def test_an_emptied_or_remade_list_deletes_nothing(self):
        for left in ([], [{"path": "/elsewhere/X.nes", "label": "X"}]):
            paths = [self.add(n + ".nes") for n in "ABCD"]
            write(self.lpl, json.dumps({"items": left}))
            for _ in range(3):
                installs.reconcile()
            self.assertTrue(all(os.path.exists(p) for p in paths))
            self.assertEqual(self.labels()[:4], list("ABCD"))

    def test_a_list_from_before_the_drive_moved(self):
        a = self.add("A.nes")
        write(self.lpl, json.dumps({"items": [{"path": "/tmp/usb/sdz/sdz1/parlorcade/roms/nes/A.nes", "label": "A"}]}))
        for _ in range(3):
            installs.reconcile()
        self.assertTrue(os.path.exists(a))

    def test_a_drive_that_is_away(self):
        self.add("A.nes")
        t = installs.load_tracked()
        t["games"]["nes/A.nes"]["storage"] = "AWAY"
        installs.save_tracked(t)
        write(self.lpl, '{"items": []}')
        for _ in range(3):
            installs.reconcile()
        self.assertIn("nes/A.nes", installs.load_tracked()["games"])

    def test_the_owners_games_are_left_alone(self):
        mine, theirs = self.file(self.root, "nes", "Mine.nes"), self.file(self.root, "nes", "Before.nes")
        write(self.lpl, json.dumps({"items": [{"path": mine, "label": "Mine"}, {"path": theirs, "label": "Before"}]}))
        self.file(self.tmp, "servers", "old.example", "installed.json", text=json.dumps({"games": {"nes/Before.nes": {
            "playlist": self.NES, "entry": {"path": theirs, "label": "Before"}, "files": {"nes/Before.nes": common.mark(theirs)}, "storage": "internal"}}}))
        installs.reconcile()
        self.assertEqual(list(installs.load_tracked()["games"]), ["nes/Before.nes"])

    def install(self, *bodies, size=100, names=("G.nes",), sub="", md5=None, date="2026-01-01"):
        """Install a game of these files; each body is its pieces, then a cut."""
        bodies = list(bodies)

        class Answer:
            headers = {}

            def __init__(self, body):
                self.body = body

            def read(self, n):
                if not self.body:
                    raise OSError(28, "No space left on device")
                return self.body.pop(0)
        rom = {"id": 1, "platform_slug": "nes", "platform_fs_slug": "nes", "fs_path": "nes", "name": "G",
               "files": [{"id": i, "file_path": "nes" + sub, "file_name": n, "file_size_bytes": size, "md5_hash": md5, "last_modified": date} for i, n in enumerate(names)]}
        common.api = lambda m, p, **k: (200, Answer(list(bodies.pop(0)))) if k.get("raw") else (200, rom)
        return installs.install("t", {"rom_id": 1}, drives.storage_id())

    def test_the_emulator_is_there_before_the_game_is_listed(self):
        real, listed = emulators.ensure_core, []
        emulators.ensure_core = lambda slug: listed.append((slug, list(installs.load_tracked()["games"])))
        try:
            self.assertEqual(self.install([b"x" * 100, b""])[0], "done")
            self.assertEqual(listed, [("nes", [])])
            self.assertEqual(len(installs.load_tracked()["games"]), 1)
        finally:
            emulators.ensure_core = real

    def test_a_cut_off_download_leaves_nothing(self):
        with self.assertRaises(ValueError):
            self.install([b"x" * 50, b""])
        with self.assertRaises(OSError):
            self.install([b"x" * 50])
        self.assertEqual(os.listdir(os.path.join(self.root, "nes")), [])
        self.assertFalse(os.path.exists(self.lpl))

    def test_a_cd_game_is_whole_or_not_there(self):
        disc = {"names": ("G.cue", "G.bin"), "sub": "/G"}
        with self.assertRaises(OSError):
            self.install([b"x" * 100, b""], [b"x" * 50], **disc)
        self.assertEqual(os.listdir(os.path.join(self.root, "nes")), [])
        self.assertEqual(self.install([b"x" * 100, b""], [b"x" * 100, b""], **disc)[0], "done")
        g = installs.load_tracked()["games"]["nes/G/G.cue"]
        self.assertEqual((sorted(g["files"]), g["storage"]), (["nes/G/G.bin", "nes/G/G.cue"], "internal"))
        installs.remove_game("nes/G/G.cue", g)
        self.assertEqual(os.listdir(os.path.join(self.root, "nes")), [])

    def test_the_owners_own_copy(self):
        mine = self.file(self.root, "nes", "G.nes", text="m" * 100)
        status, why = self.install([b"x" * 100, b""])  # the right size, but another file
        self.assertEqual((status, read(mine), installs.load_tracked()["games"]), ("failed", "m" * 100, {}))
        self.assertIn("nes/G.nes", why)
        self.assertEqual(self.install([b"m" * 100, b""])[0], "done")  # RomM keeps no checksum: compared by downloading it
        self.assertEqual(os.listdir(os.path.dirname(mine)), ["G.nes"])
        installs.remove_game("nes/G.nes", installs.load_tracked()["games"]["nes/G.nes"])
        self.assertEqual(read(mine), "m" * 100)
        os.remove(installs.TRACKED)
        self.assertEqual(self.install(md5=hashlib.md5(b"m" * 100).hexdigest().upper())[0], "already_installed")
        installs.remove_game("nes/G.nes", installs.load_tracked()["games"]["nes/G.nes"])
        self.assertEqual(read(mine), "m" * 100)  # used, but never deleted
        os.remove(installs.TRACKED)
        write(mine, "another")
        status, why = self.install([b"x" * 100, b""])
        self.assertEqual((status, read(mine)), ("failed", "another"))
        self.assertIn("nes/G.nes", why)

    def test_a_new_version_replaces_our_own(self):
        self.install([b"x" * 100, b""])
        self.assertEqual(self.install([b"y" * 90, b""], size=90)[0], "done")
        self.assertEqual(read(os.path.join(self.root, "nes", "G.nes")), "y" * 90)

    def test_a_new_version_keeps_the_install_date(self):
        date = lambda: installs.load_tracked()["games"]["nes/G.nes"].get("installed")
        self.install([b"a" * 100, b""])
        self.assertRegex(date(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        for before in ("2026-01-02T03:04:05Z", None):  # None: installed before the date was kept
            t = installs.load_tracked()
            t["games"]["nes/G.nes"]["installed"] = before
            installs.save_tracked(t)
            self.assertEqual(self.install([b"b" * 120, b""], size=120)[0], "done")
            self.assertEqual(date(), before)
            self.install([b"a" * 100, b""])

    def test_a_new_version_of_the_same_size(self):
        md5 = lambda b: hashlib.md5(b).hexdigest()
        p = os.path.join(self.root, "nes", "G.nes")
        self.assertEqual(self.install([b"x" * 100, b""], md5=md5(b"x" * 100))[0], "done")
        self.assertEqual(self.install(md5=md5(b"x" * 100))[0], "already_installed")
        self.assertEqual((self.install([b"y" * 100, b""], md5=md5(b"y" * 100))[0], read(p)), ("done", "y" * 100))
        installs.remove_game("nes/G.nes", installs.load_tracked()["games"]["nes/G.nes"])
        self.assertFalse(os.path.exists(p))  # still ours
        # An archive's checksum in RomM is of what's inside: remembered instead.
        self.assertEqual(self.install([b"z" * 100, b""], md5="of the inside")[0], "done")
        self.assertEqual(self.install(md5="of the inside")[0], "already_installed")
        self.assertEqual(self.install([b"w" * 100, b""], md5="of another")[0], "done")
        self.assertEqual(read(p), "w" * 100)
        # Without a checksum, by its date.
        self.assertEqual(self.install([b"u" * 100, b""], date="2026-02-02")[0], "done")
        self.assertEqual(self.install(date="2026-02-02")[0], "already_installed")
        self.assertEqual((self.install([b"v" * 100, b""], date="2026-03-03")[0], read(p)), ("done", "v" * 100))

    def test_the_owners_file_in_place_of_ours(self):
        for text in ("m" * 100, "longer" * 30):  # of the same size, and not
            self.install([b"x" * 100, b""])
            p = os.path.join(self.root, "nes", "G.nes")
            write(p, text)
            os.utime(p, (1, 1))
            self.assertEqual(self.install([b"x" * 100, b""])[0], "failed")  # neither replaced by an install
            installs.remove_game("nes/G.nes", installs.load_tracked()["games"]["nes/G.nes"])
            self.assertEqual(read(p), text)  # nor deleted with the game
            os.remove(p)

    def test_the_same_size_and_date_is_not_enough(self):
        self.install([b"x" * 100, b""])
        p = os.path.join(self.root, "nes", "G.nes")
        st, g = os.stat(p), installs.load_tracked()["games"]["nes/G.nes"]
        checked = installs.check_files(g)
        time.sleep(0.05)  # Linux's file times move in steps of a few milliseconds
        write(p, "m" * 100)
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual((common.is_ours(p, g["files"]["nes/G.nes"], quick=True), common.is_ours(p, g["files"]["nes/G.nes"])), (True, False))
        installs.remove_game("nes/G.nes", g)
        self.assertEqual(read(p), "m" * 100)
        installs.remove_game("nes/G.nes", g, checked)  # swapped between the check and the delete
        self.assertEqual(read(p), "m" * 100)
        self.assertEqual(self.install([b"y" * 90, b""], size=90)[0], "failed")  # nor replaced
        for kind, top in (("bios", firmware.SYSTEM), ("cores", os.path.join(common.RA, "cores"))):
            f = self.file(top, "f.bin", text="ours")
            firmware.note_added(kind, "f.bin", common.mark(f), f)
            st = os.stat(f)
            write(f, "mine")
            os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
            from parts import removal
            removal.delete_added(kind)
            self.assertEqual(read(f), "mine")

    def test_a_large_delete_doesnt_hold_up_the_lists(self):
        a, free, real = self.add("A.nes"), [], common.sha256_of
        t = installs.load_tracked()
        t["games"]["nes/A.nes"]["rom_id"] = 7
        installs.save_tracked(t)

        def slow(path):  # can another thread have the lock while a file is read?
            def other():
                free.append(common.LOCK.acquire(timeout=1))
                if free[-1]:
                    common.LOCK.release()
            th = threading.Thread(target=other)
            th.start()
            th.join()
            return real(path)
        for m, n, v in ((common, "sha256_of", slow), (common, "PREVIEW", False), (common, "load_state", lambda: {"access_token": "t"})):
            self.addCleanup(setattr, m, n, getattr(m, n))
            setattr(m, n, v)
        self.assertEqual(appapi.app_route("POST", "/app/remove", {}, {"rom_id": 7})[0], 200)
        self.assertEqual((free, os.path.exists(a)), ([True], False))

    def test_only_our_own_artwork_goes_with_a_game(self):
        import io
        from parts import art
        for n, v in (("THUMBS", os.path.join(common.RA, "thumbnails")), ("to_png", lambda data: b"ours")):
            self.addCleanup(setattr, art, n, getattr(art, n))
            setattr(art, n, v)
        drives.space = lambda p: {"total": 1 << 40, "free": 1 << 40}
        rom = {"name": "A", "path_cover_large": "/c.jpg", "merged_screenshots": ["/s.jpg"]}
        d = os.path.join(art.THUMBS, self.NES)
        cover, snap = os.path.join(d, "Named_Boxarts", "A.png"), os.path.join(d, "Named_Snaps", "A.png")

        def add_and_remove(change=lambda: None):
            self.add("A.nes")
            common.api = lambda *a, **k: (200, io.BytesIO(b"jpg"))
            art.sync_thumbnails("t", rom, "nes")
            change()
            installs.drop_playlist_entry(self.NES, os.path.join(self.root, "nes", "A.nes"))
            installs.remove_game("nes/A.nes", installs.load_tracked()["games"]["nes/A.nes"])
            self.assertEqual(firmware.load_added()["art"], {})
            return [os.path.exists(p) and read(p) for p in (cover, snap)]
        self.assertEqual(add_and_remove(), [False, False])
        self.assertEqual(add_and_remove(lambda: write(cover, "mine")), ["mine", False])  # replaced since
        self.assertEqual(add_and_remove(), ["mine", False])                              # there first

    def test_ours_is_known_by_its_contents_when_dates_shift(self):
        self.install([b"x" * 100, b""])
        p = os.path.join(self.root, "nes", "G.nes")
        os.utime(p, (1, 1))
        installs.remove_game("nes/G.nes", installs.load_tracked()["games"]["nes/G.nes"])
        self.assertFalse(os.path.exists(p))

    DISC = {"names": ("G.cue", "G.bin", "H.bin"), "sub": "/G"}
    BODIES = [b"x" * 100, b""], [b"y" * 100, b""], [b"z" * 100, b""]

    def cut_at(self, n, error):
        """Let n files get their real names, then stop."""
        real, left = os.replace, [n]

        def replace(a, b):
            if a.endswith(".part"):
                if not left[0]:
                    raise error
                left[0] -= 1
            real(a, b)
        installs.os = type("Os", (), dict(vars(os), replace=staticmethod(replace)))
        self.addCleanup(setattr, installs, "os", os)

    def files(self):
        return sorted(os.path.basename(f) for f in drives.files_in(self.root))

    def test_a_rename_that_fails_leaves_nothing(self):
        for n in range(3):
            self.cut_at(n, OSError(5, "I/O error"))
            with self.assertRaises(OSError):
                self.install(*self.BODIES, **self.DISC)
            installs.os = os
            t = installs.load_tracked()
            self.assertEqual((self.files(), t["games"], t["unfinished"]), ([], {}, {}))
        self.assertEqual(self.install(*self.BODIES, **self.DISC)[0], "done")
        self.assertEqual((self.files(), self.labels()), (["G.bin", "G.cue", "H.bin"], ["G"]))

    def power_cut(self, n, *bodies):
        """The power goes after n files got their names: nothing cleans up."""
        undo, installs.undo_install = installs.undo_install, lambda key: None
        self.cut_at(n, KeyboardInterrupt())
        try:
            with self.assertRaises((KeyboardInterrupt, OSError)):
                self.install(*bodies, **self.DISC)
        finally:
            installs.undo_install, installs.os = undo, os

    def test_a_power_cut_between_renames(self):
        for n in range(3):
            self.power_cut(n, *self.BODIES)
            self.assertEqual(installs.load_tracked()["games"], {})
            installs.settle_installs()
            t = installs.load_tracked()
            g = t["games"].pop("nes/G/G.cue")
            self.assertEqual((self.files(), self.labels(), t["games"], t["unfinished"]), (["G.bin", "G.cue", "H.bin"], ["G"], {}, {}))
            self.assertEqual(self.install(**self.DISC)[0], "already_installed")
            installs.remove_game("nes/G/G.cue", g)  # all of it is ours
            self.assertEqual(self.files(), [])
            os.remove(installs.TRACKED)

    def test_a_power_cut_while_downloading(self):
        self.power_cut(0, self.BODIES[0], [b"y" * 50])
        self.assertEqual(self.files(), ["G.cue.part"])
        installs.settle_installs()
        self.assertEqual((self.files(), installs.load_tracked()["unfinished"]), ([], {}))

    def test_a_power_cut_with_the_owners_file_there_since(self):
        self.power_cut(1, *self.BODIES)
        mine = self.file(self.root, "nes", "G", "H.bin", text="mine")
        installs.settle_installs()
        self.assertEqual((self.files(), read(mine), installs.load_tracked()["games"]), (["H.bin"], "mine", {}))

    def test_an_unfinished_install_waits_for_its_drive(self):
        self.usb("U")
        drives.choose_storage(self.cfg, "U")
        self.power_cut(1, *self.BODIES)
        mnt = self.mounts.pop("U")
        installs.settle_installs()
        self.assertEqual(len(installs.load_tracked()["unfinished"]), 1)
        self.mounts["U"] = mnt
        installs.settle_installs()
        self.assertEqual(list(installs.load_tracked()["games"]), ["nes/G/G.cue"])

    def test_what_leaves_a_playlist_comes_back(self):
        for n in "ABC":
            self.add(n + ".nes")
        for gone in ("A", "AB", "ABC"):  # one, two with another left, all
            items = [i for i in load(self.lpl)["items"] if i["label"] not in gone]
            write(self.lpl, json.dumps({"items": items}))
            for _ in range(3):
                installs.reconcile()
            self.assertEqual((self.labels(), self.files()), (["A", "B", "C"], ["A.nes", "B.nes", "C.nes"]))
        os.remove(self.lpl)  # the whole list
        installs.reconcile()
        self.assertEqual(self.labels(), ["A", "B", "C"])

    def test_a_game_removed_in_the_app_stays_away(self):
        a, _ = self.add("A.nes"), self.add("B.nes")
        t = installs.load_tracked()
        t["games"]["nes/A.nes"]["rom_id"] = 7
        installs.save_tracked(t)
        for n, v in (("PREVIEW", False), ("load_state", lambda: {"access_token": "t"})):  # a paired TV
            self.addCleanup(setattr, common, n, getattr(common, n))
            setattr(common, n, v)
        self.assertEqual(appapi.app_route("POST", "/app/remove", {}, {"rom_id": 7})[0], 200)
        os.remove(os.path.join(self.root, "nes", "B.nes"))  # and a file that's gone isn't listed again
        write(self.lpl, '{"items": []}')
        installs.reconcile()
        self.assertEqual((os.path.exists(a), self.labels()), (False, []))

    def test_a_bios_file_or_emulator_replaced_since(self):
        from parts import removal
        for kind, top in (("bios", firmware.SYSTEM), ("cores", os.path.join(common.RA, "cores"))):
            for n in ("a", "b", "c"):
                firmware.note_added(kind, n, common.mark(self.file(top, n, text=n * 9)), os.path.join(top, n))
            write(os.path.join(top, "b"), "another")
            write(os.path.join(top, "c"), "C" * 9)
            os.utime(os.path.join(top, "c"), (1, 1))
            removal.delete_added(kind)
            self.assertEqual(sorted(os.listdir(top)), ["b", "c"])
        firmware.note_added("bios", "b", {"size": 9, "mtime": 1, "sha256": ""}, os.path.join(firmware.SYSTEM, "b"))
        self.assertTrue(firmware.theirs("b"))

    def test_moving_keeps_what_is_ours(self):
        a, b = self.file(self.tmp, "from", "x.bin", text="new"), self.file(self.tmp, "to", "x.bin", text="old")
        ours = {"x.bin": common.mark(b)}
        write(b, "the owner's")
        drives.copy_over(os.path.dirname(a), os.path.dirname(b), ours, set())
        self.assertEqual((read(b), read(b + ".old")), ("new", "the owner's"))

    def test_a_download_doesnt_hold_up_the_lists(self):
        free, real = [], common.save_to

        def slow(*a, **k):  # what another thread can do while a file downloads
            def other():
                free.append(common.LOCK.acquire(timeout=1))
                if free[-1]:
                    common.LOCK.release()
                free.append(common.INSTALLING.acquire(timeout=.1))  # switching servers waits
                if free[-1]:
                    common.INSTALLING.release()
            th = threading.Thread(target=other)
            th.start()
            th.join()
            return real(*a, **k)
        self.addCleanup(setattr, common, "save_to", real)
        common.save_to = slow
        self.install([b"x" * 100, b""])  # sets up what RomM answers
        rom, bodies = common.api("GET", "/api/roms/1")[1], [[b"y" * 90, b""]]
        rom["files"][0]["file_size_bytes"] = 90
        answer = common.api

        def api(m, p, body=None, **k):
            if p.endswith("/claim"):
                return 200, [{"id": 5, "rom_id": 1}]
            if k.get("raw"):
                r = type("A", (), {"headers": {}, "read": lambda s, n: bodies[0].pop(0)})()
                return 200, r
            return (200, None) if m == "PUT" else answer(m, p, **k)
        common.api, free[:] = api, []
        installs.claim_once({"access_token": "t", "device_id": "d"})
        self.assertEqual(free, [True, False])
        self.assertEqual(read(os.path.join(self.root, "nes", "G.nes")), "y" * 90)

    def test_the_app_hears_how_an_install_went(self):
        """RomM's list drops an install once it has ended."""
        for m, n, v in ((common, "load_state", lambda: {"access_token": "t", "device_id": "d"}), (common, "ENDED", []), (common, "ROM_CACHE", {1: {"id": 1, "name": "G"}})):
            self.addCleanup(setattr, m, n, getattr(m, n))
            setattr(m, n, v)
        queue = lambda: appapi.app_route("GET", "/app/queue", {}, None)
        listed = [{"id": 5, "rom_id": 1, "status": "taken"}]
        common.api = lambda m, p, body=None, **k: (200, listed if p.endswith("/installs") else {"items": []}) if m == "GET" else (200, None)
        self.assertEqual(queue()[1]["requests"], [{"id": 5, "rom_id": 1, "status": "taken", "reason": None, "name": "G"}])
        real = installs.install
        self.addCleanup(setattr, installs, "install", real)
        installs.install = lambda *a: ("failed", "no room")
        installs.claim_requests("t", "d", [{"id": 5, "rom_id": 1}], "internal")
        for listed in (listed, []):  # RomM may not have heard yet
            self.assertEqual(queue()[1]["requests"], [{"id": 5, "rom_id": 1, "status": "failed", "reason": "no room", "name": "G"}])
        common.api = lambda *a, **k: (0, "timed out")
        self.assertEqual(queue()[0], 502)  # an empty queue would look like everything had finished

    def test_progress_is_for_the_whole_game(self):
        seen, real = [], common.save_to

        def save_to(*a, **k):
            seen.append((common.PROGRESS["done"], common.PROGRESS["total"]))
            return real(*a, **k)
        self.addCleanup(setattr, common, "save_to", real)
        self.addCleanup(common.PROGRESS.clear)
        common.save_to = save_to
        self.install(*self.BODIES, **self.DISC)
        self.assertEqual((seen[0][0], common.PROGRESS["done"], {t for _, t in seen}), (0, seen[0][1], {seen[0][1]}))
        self.assertGreater(seen[1][0], 0)

    def test_removed_while_the_rest_downloads(self):
        self.install(*self.BODIES, **self.DISC)
        os.remove(os.path.join(self.root, "nes", "G", "H.bin"))
        real = common.save_to

        def save_to(*a, **k):  # the app removes the game now
            t = installs.load_tracked()
            installs.drop_playlist_entry(self.NES, os.path.join(self.root, "nes", "G", "G.cue"))
            installs.remove_game("nes/G/G.cue", t["games"].pop("nes/G/G.cue"))
            installs.save_tracked(t)
            os.makedirs(os.path.join(self.root, "nes", "G"), exist_ok=True)
            return real(*a, **k)
        self.addCleanup(setattr, common, "save_to", real)
        common.save_to = save_to
        with self.assertRaisesRegex(ValueError, "while the rest downloaded"):
            self.install(self.BODIES[2], **self.DISC)
        t = installs.load_tracked()
        self.assertEqual((self.files(), t["games"], t["unfinished"]), ([], {}, {}))
        common.save_to = real
        self.assertEqual(self.install(*self.BODIES, **self.DISC)[0], "done")

    def test_removed_while_its_artwork_arrives(self):
        from parts import art
        old = art.THUMBS, art.sync_thumbnails
        self.addCleanup(lambda: (setattr(art, "THUMBS", old[0]), setattr(art, "sync_thumbnails", old[1])))
        art.THUMBS = os.path.join(common.RA, "thumbnails")
        rel = art.thumb_path(self.NES, "Named_Boxarts", "G")

        def sync(*a):
            t = installs.load_tracked()
            installs.drop_playlist_entry(self.NES, os.path.join(self.root, "nes", "G.nes"))
            installs.remove_game("nes/G.nes", t["games"].pop("nes/G.nes"))
            installs.save_tracked(t)
            firmware.note_added("art", rel, common.mark(self.file(art.THUMBS, rel)), os.path.join(art.THUMBS, rel))
        art.sync_thumbnails = sync
        self.install([b"x" * 100, b""])
        self.assertEqual((drives.files_in(art.THUMBS), firmware.load_added()["art"]), ([], {}))

    def test_installed_again_where_it_is(self):
        md5 = hashlib.md5(b"x" * 100).hexdigest()
        self.install([b"x" * 100, b""], md5=md5)
        self.usb("U")
        drives.choose_storage(self.cfg, "U")
        self.assertEqual(self.install(md5=md5)[0], "already_installed")
        self.assertEqual(installs.load_tracked()["games"]["nes/G.nes"]["storage"], "internal")

    def test_no_room(self):
        drives.space = lambda p: {"total": 10, "free": 10}
        status, why = self.install([b"x"], size=5000000)
        self.assertEqual((status, why), ("failed", "not enough room: it needs 5 MB and 0 MB is free"))

    def test_switched_away_while_asking(self):
        answers = []
        common.api = lambda m, p, body=None, **k: (answers.append(body), (200, None))[1]
        installs.claim_requests(common.Token("t", "https://before.example"), "d", [{"id": 1, "rom_id": 1}], "internal")
        self.assertEqual(answers, [{"status": "failed", "reason": "the TV was switched to another server"}])


class Cores(unittest.TestCase):
    def setUp(self):
        self.api, self.tracked = common.api, installs.load_tracked
        emulators.SERVER_SLUGS.update(at=0.0, slugs=set())

    def tearDown(self):
        common.api, installs.load_tracked = self.api, self.tracked

    def test_shared_playlists_share_a_core(self):
        cores = {}
        for name, core in emulators.CORES.values():
            self.assertEqual(cores.setdefault(name, core), core, name)

    def test_only_the_servers_systems(self):
        plats = [{"slug": "snes", "rom_count": 3}, {"slug": "n64", "rom_count": 0},
                 {"slug": "ps3", "rom_count": 9}]
        common.api = lambda *a, **k: (200, plats)
        installs.load_tracked = lambda: {"games": {"x": {"playlist": emulators.CORES["gba"][0]}}}
        # SNES has games, N64 has none, PS3 has no core; GBA is already on the TV.
        self.assertEqual(emulators.wanted_cores("t"), ["mgba_libretro.so", "snes9x_libretro.so"])

    def test_left_out_in_setup(self):
        plats = [{"slug": "snes", "rom_count": 3, "name": "Super Nintendo"}, {"slug": "genesis", "rom_count": 1, "name": "Genesis"},
                 {"slug": "sms", "rom_count": 1, "name": "sms", "custom_name": "Master System"}]
        common.api = lambda *a, **k: (200, plats)
        installs.load_tracked = lambda: {"games": {"x": {"playlist": emulators.CORES["gba"][0]}}}
        emulators.server_slugs("t")  # kept for a minute
        real, ra, started = emulators.install_cores, common.RA, []
        emulators.install_cores, common.RA = started.append, tempfile.mkdtemp(dir=HOME)
        had = common.load_config()
        try:
            left_out = ["snes9x_libretro.so", "mgba_libretro.so", "../evil.so", 7]
            self.assertEqual(appapi.app_route("POST", "/app/setup/cores", {}, {"skip": left_out})[0], 200)
            for _ in range(100):
                if started:
                    break
                time.sleep(0.01)
            # A game on the TV needs mGBA, so that one can't be left out.
            self.assertEqual(started, [["genesis_plus_gx_libretro.so", "mgba_libretro.so"]])
            self.assertEqual(common.load_config()["cores_skipped"], ["mgba_libretro.so", "snes9x_libretro.so"])
            cores = {c["core"]: c for c in emulators.core_choices("t")}
            self.assertEqual(cores["genesis_plus_gx_libretro.so"], {"core": "genesis_plus_gx_libretro.so",
                             "systems": ["Genesis", "Master System"], "needed": False, "skipped": False})
            self.assertTrue(cores["mgba_libretro.so"]["needed"])
            self.assertTrue(cores["snes9x_libretro.so"]["skipped"])
            self.assertEqual(emulators.wanted_cores("t"), started[0])
            # Its first game brings it anyway, and then it counts like the others.
            preview, common.PREVIEW = common.PREVIEW, False
            try:
                emulators.ensure_core("snes")
            finally:
                common.PREVIEW = preview
            self.assertEqual(started[1:], [["snes9x_libretro.so"]])
            os.makedirs(os.path.join(common.RA, "cores"))
            open(os.path.join(common.RA, "cores", "snes9x_libretro.so"), "w").close()
            self.assertIn("snes9x_libretro.so", emulators.wanted_cores("t"))
        finally:
            emulators.install_cores, common.RA = real, ra
            common.save_config(had)

    def test_server_unreachable(self):
        def down(*a, **k):
            raise OSError("down")
        common.api = down
        installs.load_tracked = lambda: {"games": {}}
        self.assertEqual(emulators.wanted_cores("t"), [])

    def test_no_install_without_a_core(self):
        common.api = lambda *a, **k: (200, {"platform_slug": "ps3", "platform_display_name": "PlayStation 3"})
        status, why = installs.install("t", {"rom_id": 1}, tempfile.mkdtemp(dir=HOME))
        self.assertEqual(status, "failed")
        self.assertIn("PlayStation 3", why)


class OnTv(unittest.TestCase):
    def setUp(self):
        self.api, self.tracked = common.api, installs.load_tracked
        common.ROM_CACHE.clear()

    def tearDown(self):
        common.api, installs.load_tracked = self.api, self.tracked
        common.ROM_CACHE.clear()

    def test_keeps_romms_order_and_pages(self):
        calls = []

        def api(method, path, token=None, **k):
            calls.append(path)
            if "with_rom_id_index" in path:
                self.assertIn("platform_ids=4", path)  # the view's own filter still applies
                return 200, {"items": [], "rom_id_index": [5, 3, 9, 1, 7]}
            ids = [int(x) for x in re.findall(r"rom_ids=(\d+)", path)]
            return 200, {"items": [{"id": i, "name": f"g{i}"} for i in ids]}
        common.api = api
        installs.load_tracked = lambda: {"games": {"a": {"rom_id": 1}, "b": {"rom_id": 9},
                                             "c": {"rom_id": 7}, "d": {}}}
        q = {"limit": 2, "offset": 0, "order_by": "name", "order_dir": "asc", "platform_ids": 4}
        out = appapi.roms_on_tv(q, "t")
        self.assertEqual(out["total"], 3)
        self.assertEqual([i["id"] for i in out["items"]], [9, 1])
        out = appapi.roms_on_tv(dict(q, offset=2), "t")
        self.assertEqual([i["id"] for i in out["items"]], [7])

    def test_installed_asks_for_many_at_once(self):
        calls, state = [], common.load_state

        def api(method, path, token=None, **k):
            calls.append(path)
            ids = [int(x) for x in re.findall(r"rom_ids=(\d+)", path)] or [int(path.rsplit("/", 1)[1])]
            if ids == [7]:
                return 200, {"id": 7, "name": "g7"}
            return 200, {"items": [{"id": i, "name": f"g{i}"} for i in ids if i != 7]}  # the list leaves 7 out
        common.api = api
        common.load_state = lambda: {"access_token": "t", "device_id": "d"}
        installs.load_tracked = lambda: {"games": {f"gb/{i}.gb": {
            "rom_id": i, "playlist": "Nintendo - Game Boy", "entry": {"path": f"/r/gb/{i}.gb", "label": str(i)}}
            for i in range(1, 121)}}
        try:
            code, got = appapi.app_route("GET", "/app/installed", {}, None)
        finally:
            common.load_state = state
        self.assertEqual((code, got["total"], len({x["id"] for x in got["items"]})), (200, 120, 120))
        self.assertEqual(len(calls), 4)  # 50, 50 and 20 at once, then the one RomM left out

    def test_home_gets_names_in_order_and_dates(self):
        names = {1: "The Legend of Zelda", 2: "asteroids", 3: "Metroid", 4: "Tetris", 5: "Contra", 6: "Pong"}
        day = "2026-12-{}T10:00:00Z".format
        added = {2: day(20), 4: day(24), 5: day(10)}  # the rest: from before the date was kept
        played = {1: {"last": day(22)}, 5: {"last": day(21)}}
        state, play = common.load_state, playing.load_play
        common.api = lambda m, path, **k: (200, {"items": [
            dict({"id": int(i), "name": names[int(i)]}, **({"name_sort_key": "legend of zelda"} if i == "1" else {})) for i in re.findall(r"rom_ids=(\d+)", path)]})
        common.load_state = lambda: {"access_token": "t", "device_id": "d"}
        reads = []
        playing.load_play = lambda: reads.append(1) or {"current": now, "pending": [], "totals": {str(i): p for i, p in played.items()}}
        installs.load_tracked = lambda: {"games": {f"{i}.gb": dict(
            {"rom_id": i, "playlist": f"System {i}", "entry": {"path": f"/r/{i}.gb", "label": n}},
            **({"installed": added[i]} if i in added else {})) for i, n in names.items()}}
        try:
            for now, pong in ((None, ""), ({"rom_id": 6, "start": 1798300000, "seen": 1798300060}, playing.iso(1798300060))):
                got = appapi.app_route("GET", "/app/installed", {}, None)[1]["items"]
                self.assertEqual([x["id"] for x in got], [2, 5, 1, 3, 6, 4])
                self.assertEqual([x["used"] for x in got], [day(20), day(21), day(22), "", pong, day(24)])
            self.assertEqual(len(reads), 2)  # once per answer, not per game
        finally:
            common.load_state, playing.load_play = state, play

    def test_nothing_installed(self):
        installs.load_tracked = lambda: {"games": {}}
        common.api = lambda *a, **k: self.fail("no need to ask RomM")
        self.assertEqual(appapi.roms_on_tv({"limit": 60, "offset": 0}, "t")["total"], 0)


class Bios(unittest.TestCase):
    def setUp(self):
        self.system, firmware.SYSTEM = firmware.SYSTEM, tempfile.mkdtemp(dir=HOME)

    def tearDown(self):
        firmware.SYSTEM = self.system

    def zip(self, names):
        import zipfile
        path = os.path.join(firmware.SYSTEM, "bundle.zip")
        with zipfile.ZipFile(path, "w") as z:
            for n in names:
                z.writestr(n, b"bios")
        return path

    def test_unpacks_folders(self):
        n = firmware.unpack_bundle(self.zip(["same_cdi/bios/cdimono1.zip", "__MACOSX/._x"]))
        self.assertEqual(n, 1)
        self.assertEqual(read(os.path.join(firmware.SYSTEM, "same_cdi", "bios", "cdimono1.zip")), "bios")
        self.assertEqual(firmware.unpack_bundle(os.path.join(firmware.SYSTEM, "bundle.zip")), 0)  # already there

    def test_the_owners_own_bios(self):
        import io
        added, firmware.ADDED = firmware.ADDED, os.path.join(firmware.SYSTEM, "added.json")
        api, mine = common.api, os.path.join(firmware.SYSTEM, "a.bin")

        class Answer(io.BytesIO):
            headers = {}
        try:
            write(mine, "mine")
            names = {"a.bin": 3, "b.bin": 3, "cut.bin": 9}
            common.api = lambda m, p, **k: (200, Answer(b"new")) if k.get("raw") else (200, [
                {"id": n, "file_name": n, "file_size_bytes": s} for n, s in names.items()])
            firmware.sync_firmware("t", 77, "psx")
            self.assertEqual((read(mine), read(os.path.join(firmware.SYSTEM, "b.bin"))), ("mine", "new"))
            self.assertFalse([n for n in os.listdir(firmware.SYSTEM) if n.startswith("cut")])
            names["b.bin"] = 4  # RomM has a newer one of ours
            common.api = lambda m, p, **k: (200, Answer(b"next")) if k.get("raw") else (200, [
                {"id": n, "file_name": n, "file_size_bytes": s} for n, s in names.items()])
            firmware.sync_firmware("t", 77, "psx", force=True)
            self.assertEqual(read(os.path.join(firmware.SYSTEM, "b.bin")), "next")
        finally:
            firmware.ADDED, common.api = added, api

    def test_leaves_bios_sets(self):
        self.assertEqual(firmware.unpack_bundle(self.zip(["sp-s2.sp1", "000-lo.lo"])), 0)
        self.assertFalse(os.path.exists(os.path.join(firmware.SYSTEM, "sp-s2.sp1")))

    def test_refuses_escapes(self):
        firmware.unpack_bundle(self.zip(["a/../../../escape"]))  # ".." becomes "_": stays inside
        self.assertFalse(os.path.exists(os.path.join(HOME, "escape")))
        self.assertTrue(os.path.exists(os.path.join(firmware.SYSTEM, "a", "_", "_", "_", "escape")))


if __name__ == "__main__":
    unittest.main()
