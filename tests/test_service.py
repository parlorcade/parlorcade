# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit tests for the service's guards and file handling. Standard library
only, like the service; no TV needed:  python3 -m unittest discover -s tests"""
import builtins, contextlib, copy, hashlib, importlib.util, io, json, os, re, shutil, socket, stat, struct, subprocess, sys, tempfile, threading, time, types, unittest, zlib
import urllib.request, urllib.error, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.join(HERE, "..", "service")


def read(path):
    with open(path) as f:
        return f.read()


def load(path):
    return json.loads(read(path))


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# PARLORCADE_TEST_LEFT_OUT=1: run everything without the modules LG leaves out
# of its Python, on webOS 8 (the first two) and on webOS 9 and 10 (filecmp).
if os.environ.get("PARLORCADE_TEST_LEFT_OUT") == "1":
    for name in ("html", "socketserver", "filecmp"):
        sys.modules[name] = None

HOME = tempfile.mkdtemp(prefix="parlorcade-test-")
APPS = tempfile.mkdtemp(prefix="parlorcade-app-")
PORT = free_port()
os.environ.update(PARLORCADE_HOME=HOME, PARLORCADE_APP_DIR=APPS, PARLORCADE_PREVIEW="1",
                  PARLORCADE_RELAY_PORT=str(PORT), PARLORCADE_GAMES=os.path.join(HOME, "roms"))
sys.path.insert(0, SERVICE)
from parts import (achievements, appapi, aside, common, conflicts, drives, emulators, firmware, installs, launching, leftout, netplay, playing, relay,
                   removal, retroarch, saves, server, setup)  # noqa: E402
leftout.fill()  # some tests have a server of their own
common.log = lambda msg: None  # keep test output quiet
installs.print = lambda *a: None


class Names(unittest.TestCase):
    def test_safe_name(self):
        self.assertEqual(common.safe_name("Zelda: A Link"), "Zelda_ A Link")
        self.assertEqual(common.safe_name("a/b\\c"), "a_b_c")
        self.assertEqual(common.safe_name("tab\there"), "tab_here")
        for bad in ("", ".", "..", " . "):
            self.assertEqual(common.safe_name(bad), "_")
        self.assertEqual(common.safe_name("Game (USA)."), "Game (USA)")

    def test_inside(self):
        root = tempfile.mkdtemp(dir=HOME)
        self.assertEqual(common.inside(root, "snes", "a.sfc"), os.path.join(root, "snes", "a.sfc"))
        with self.assertRaises(ValueError):
            common.inside(root, "..", "x")
        with self.assertRaises(ValueError):
            common.inside(root, "/etc/passwd")
        os.symlink("/", os.path.join(root, "out"))
        with self.assertRaises(ValueError):
            common.inside(root, "out", "etc")

    def test_cfg_value(self):
        self.assertEqual(retroarch.cfg_value('a"\nb = "c'), "ab = c")
        self.assertEqual(retroarch.cfg_value("plain"), "plain")

    def test_server_key(self):
        self.assertRegex(server.server_key("https://romm.example:8443/"), r"^romm\.example_8443_-[0-9a-f]{10}$")
        urls = ["https://a.b", "http://a.b", "https://a.b:80", "https://a.b/80", "https://" + "x" * 90 + ".b", "https://" + "x" * 90 + ".c"]
        self.assertEqual(len({server.server_key(u) for u in urls}), len(urls))


class LeftOut(unittest.TestCase):
    def test_same_content(self):
        d = tempfile.mkdtemp(dir=HOME)
        for n, t in (("a", "x" * 9), ("b", "x" * 9), ("c", "x" * 8 + "y"), ("d", "x")):
            write(os.path.join(d, n), t)
        self.assertEqual([drives.same_content(os.path.join(d, "a"), os.path.join(d, n)) for n in "bcd"], [True, False, False])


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


class Parts(unittest.TestCase):
    """The service's files call each other by name, which Python only checks
    when it gets there. So check every one of those calls."""
    folder = os.path.join(SERVICE, "parts")
    names = sorted(f[:-3] for f in os.listdir(folder) if f.endswith(".py") and f != "__init__.py")

    def test_every_call_between_parts_exists(self):
        import ast, importlib
        for file in [os.path.join(self.folder, n + ".py") for n in self.names] + [
                os.path.join(SERVICE, "parlorcade.py"), os.path.join(HERE, "..", "tools", "systest.py")]:
            tree = ast.parse(read(file))
            imported = {a.name for n in tree.body if isinstance(n, ast.ImportFrom) for a in n.names}
            for n in ast.walk(tree):
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in self.names:
                    where = f"{os.path.basename(file)}:{n.lineno}"
                    self.assertIn(n.value.id, imported, where)
                    self.assertTrue(hasattr(importlib.import_module("parts." + n.value.id), n.attr), f"{where} {n.attr}")

    def test_each_starts_on_its_own(self):
        import subprocess
        runs = [subprocess.Popen([sys.executable, "-B", "-c", f"import parts.{n}"], cwd=SERVICE, stderr=subprocess.PIPE)
                for n in self.names]
        for n, r in zip(self.names, runs):
            self.assertEqual((n, r.communicate()[1]), (n, b""))

    def test_commands(self):
        import subprocess
        r = subprocess.run([sys.executable, "-B", os.path.join(SERVICE, "parlorcade.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("parlorcade.py serve", r.stderr)


class OlderVersions(unittest.TestCase):
    def test_the_screensaver_helper_goes(self):
        kept = removal.LUNA_DIR
        self.addCleanup(setattr, removal, "LUNA_DIR", kept)
        with tempfile.TemporaryDirectory() as d:
            removal.LUNA_DIR = d
            ours = [f"{d}/{n}.d/io.github.parlorcade.saver.json" for n in ("roles", "manifests", "client-permissions")]
            for p in ours + [d + "/roles.d/other.json", common.BASE + "/parlorcade-saver"]:
                os.makedirs(os.path.dirname(p), exist_ok=True)
                write(p, "{}")
            for _ in range(2):  # the second time there's nothing to do
                removal.old_saver()
                self.assertFalse(any(map(os.path.exists, ours + [common.BASE + "/parlorcade-saver"])))
            self.assertTrue(os.path.exists(d + "/roles.d/other.json"))

    def test_started_without_a_path(self):
        import subprocess  # as at boot: Python can't tell where it is
        code = f"import sys, os; sys.executable = ''; sys.path.insert(0, {SERVICE!r}); from parts import common; print(common.python_exe())"
        r = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, cwd=HOME)
        if sys.platform == "linux":
            self.assertTrue(os.path.isfile(r.stdout.strip()), r.stdout + r.stderr)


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


class Report(unittest.TestCase):
    def test_cpu(self):
        info = "processor : 0\nCPU part\t: 0xd0b\nprocessor : 1\nCPU part\t: 0xd0b\n"
        self.assertEqual(setup.cpu_text(info, "0-3\n"), "4x Cortex-A76")  # two switched off
        self.assertEqual(setup.cpu_text("CPU part : 0xabc", "0"), "1x ARM part 0xabc")
        self.assertEqual(setup.cpu_text("", ""), "unknown CPU")

    def test_system_names(self):
        for playlist, name in (("Commodore - 64", "Commodore 64"), ("Commodore - 128", "Commodore 128"), ("Atari - 2600", "Atari 2600"),
                               ("Nintendo - Game Boy", "Game Boy"), ("Nintendo - Nintendo 64", "Nintendo 64"),
                               ("Sega - Mega Drive - Genesis", "Genesis"), ("DOS", "DOS")):
            self.assertEqual(setup.system_name(playlist), name)
        every = {v[0] for v in emulators.CORES.values()}  # no two systems by the same name
        self.assertEqual(len({setup.system_name(p) for p in every}), len(every))


class Address(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(netplay.parse_address("192.0.2.50"), ("192.0.2.50", 55435))
        self.assertEqual(netplay.parse_address(" 192.0.2.50:55436 "), ("192.0.2.50", 55436))
        self.assertEqual(netplay.parse_address("handheld.lan"), ("handheld.lan", 55435))
        for bad in ("", "-L/tmp/x.so", "192.0.2.50:0", "192.0.2.50:99999", "a b", "192.0.2.50:x", "[::1]:55435"):
            self.assertIsNone(netplay.parse_address(bad), bad)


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


class Files(unittest.TestCase):
    def test_write_private(self):
        p = os.path.join(HOME, "secret.json")
        common.write_private(p, "one")
        common.write_private(p, "two")
        self.assertEqual(read(p), "two")
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
        self.assertFalse(os.path.exists(p + ".tmp"))

    def test_secret(self):
        a = common.secret("test.key")
        self.assertGreaterEqual(len(a), 32)
        self.assertEqual(common.secret("test.key"), a)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(HOME, "test.key")).st_mode), 0o600)

    def test_download_ceiling(self):
        import io

        def answer(body, says=None):
            r = io.BytesIO(body)
            r.headers = {} if says is None else {"Content-Length": str(says)}
            return r
        p = os.path.join(HOME, "download")
        self.assertEqual(common.save_to(answer(b"x" * 10, 10), p, 10)["size"], 10)
        os.remove(p)
        # What the server says, or RomM's list does, can't raise the ceiling.
        for r, size in ((answer(b"x" * 11, 11), None), (answer(b"x" * 11), 11), (answer(b"x" * 11), None),
                        (answer(b"x" * 5, 1 << 40), None), (answer(b"x" * 11, 5), None)):
            with self.assertRaises(ValueError):
                common.save_to(r, p, 10, size)
            self.assertFalse(os.path.exists(p))

    def test_a_tv_goes_by_its_network_address(self):
        old = server.open if hasattr(server, "open") else open
        try:
            for opened, name in ((lambda p: __import__("io").StringIO("aa:bb\n"), "aabb"), (None, socket.gethostname())):
                def fake(p):
                    if not opened:
                        raise OSError(2, p)
                    return opened(p)
                server.open = fake
                self.assertEqual(server.device_identifier(), "webos-" + name)
        finally:
            server.open = old

    def test_why_retroarch_didnt_open(self):
        self.assertEqual(playing.didnt_open(), "RetroArch didn't open.")
        self.assertIn("Restart the TV", playing.didnt_open(os.path.join(HOME, "test.key")))
        self.assertIn("Restart the TV", playing.didnt_open(os.path.join(HOME, "gone")))

    def test_publish_app_key(self):
        relay.publish_app_key()
        js = read(os.path.join(APPS, "key.js"))
        self.assertEqual(js, "window.PARLORCADE_KEY = " + json.dumps(common.secret("app.key")) + ";\n")


class Storage(unittest.TestCase):
    """Games, emulators and BIOS files, each on the storage it was put on."""
    KEEP = [(common, n) for n in ("PLAYLISTS", "LAST_ROOTS", "BASE", "ROMS", "RA", "api", "load_config", "save_config")] + \
           [(drives, n) for n in ("storage_mount", "space")] + [(playing, "HISTORY"), (playing, "retroarch_started"),
            (installs, "TRACKED"), (firmware, "ADDED"), (firmware, "SYSTEM")]
    NES = emulators.CORES["nes"][0]

    def setUp(self):
        self.saved = [(m, n, getattr(m, n)) for m, n in self.KEEP]
        self.tmp = common.BASE = tempfile.mkdtemp(dir=HOME)
        common.RA = os.path.join(self.tmp, "ra")
        common.PLAYLISTS = os.path.join(common.RA, "playlists")
        playing.HISTORY = os.path.join(common.PLAYLISTS, "builtin", "content_history.lpl")
        common.LAST_ROOTS = os.path.join(self.tmp, "storage.json")
        installs.TRACKED = os.path.join(self.tmp, "installed.json")
        firmware.ADDED, firmware.SYSTEM = os.path.join(self.tmp, "added.json"), os.path.join(common.RA, "system")
        self.cfg, self.mounts = {}, {}
        common.load_config = lambda: dict(self.cfg)
        common.save_config = lambda c: (self.cfg.clear(), self.cfg.update(c))
        drives.storage_mount = lambda u=None: self.mounts.get(u or self.cfg.get("storage_uuid"))
        playing.retroarch_started = lambda: None
        self.root = common.ROMS = os.path.join(self.tmp, "parlorcade", "roms")
        self.lpl = os.path.join(common.PLAYLISTS, self.NES + ".lpl")
        os.makedirs(os.path.join(self.root, "nes"))
        os.makedirs(os.path.dirname(playing.HISTORY))

    def tearDown(self):
        for m, n, v in self.saved:
            setattr(m, n, v)

    def usb(self, uuid):
        self.mounts[uuid] = os.path.join(self.tmp, "usb-" + uuid)
        os.makedirs(self.mounts[uuid], exist_ok=True)
        return self.mounts[uuid]

    def file(self, *path, text="rom"):
        p = os.path.join(*path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        write(p, text)
        return p

    def track(self, store, entry, rel, files):
        t = installs.load_tracked()
        t["games"][rel] = {"playlist": self.NES, "entry": entry, "rom_id": None, "storage": store,
                           "files": files}
        installs.save_tracked(t)

    def add(self, name):
        path = self.file(self.root, "nes", name)
        entry = {"path": path, "label": name[:-4]}
        self.track("internal", entry, "nes/" + name, {"nes/" + name: common.mark(path)})
        installs.write_playlist("nes", entry)
        return path

    def labels(self):
        return [i["label"] for i in load(self.lpl)["items"]]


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
            firmware.note_added(kind, "f.bin", common.mark(f))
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
                firmware.note_added(kind, n, common.mark(self.file(top, n, text=n * 9)))
            write(os.path.join(top, "b"), "another")
            write(os.path.join(top, "c"), "C" * 9)
            os.utime(os.path.join(top, "c"), (1, 1))
            removal.delete_added(kind)
            self.assertEqual(sorted(os.listdir(top)), ["b", "c"])
        firmware.note_added("bios", "b", {"size": 9, "mtime": 1, "sha256": ""})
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
            firmware.note_added("art", rel, common.mark(self.file(art.THUMBS, rel)))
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


class Docs(unittest.TestCase):
    def test_systems_list_matches_the_app(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "docs", "tested-tvs.md"), encoding="utf-8") as f:
            text = f.read()
        rows = text.split("| Maker | Systems |\n| --- | --- |\n")[1].split("\n\n")[0].splitlines()
        listed = [n for r in rows for n in r.strip("| ").split(" | ")[1].split(", ")]
        self.assertEqual(len(listed), len(emulators.CORES))
        self.assertIn(f"an emulator for {len(emulators.CORES)} of RomM's systems, {len({c for _, c in emulators.CORES.values()})} emulators in all", text)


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


class Notes(unittest.TestCase):
    """What the service keeps for itself and can't make again: never replaced
    because it couldn't be read, and copied before a damaged one is."""
    def setUp(self):
        d = self.dir = tempfile.mkdtemp(dir=HOME)
        # module, name, how it's read, one with something in it, how it's changed, is a damaged one worth a copy?
        self.files = [
            (common, "CONFIG", common.load_config, {"server": "x"}, lambda: common.save_config(dict(common.load_config(), name="TV")), True),
            (common, "STATE", common.load_state, {"access_token": "t", "server": "https://one.example"}, None, False),
            (common, "LAST_ROOTS", None, {"U": "/x"}, drives.relocate_playlists, True),
            (installs, "TRACKED", installs.load_tracked, {"games": {"a": {"rom_id": 1}}, "unfinished": {}},
             lambda: installs.save_tracked(installs.load_tracked()), True),
            (firmware, "ADDED", firmware.load_added, {"cores": {"a": [1]}, "bios": {}, "art": {}}, lambda: firmware.note_added("bios", "b", [2]), True),
            (playing, "PLAY", playing.load_play, {"current": None, "pending": [], "totals": {"1": {"ms": 5}}},
             lambda: playing.play_tick(1, 1000, "x"), True),
            (achievements, "CHEEVOS", achievements.cheevos_load, {"username": "u", "token": "t"}, None, False),
            (achievements, "SIGNINS", achievements.signins, {"move": "1", "of": {"a": {"token": "t"}}}, lambda: achievements.drop_signin("a"), False),
            (achievements, "FRESH", achievements.fresh_load, {"log": 5, "unlocks": [{"user": "u", "game": 1, "ra_id": 2}]},
             lambda: achievements.fresh_save(achievements.fresh_load()), True),
            (aside, "NOTES", aside.load, {"owner": None, "sets": {}, "move": None},
             lambda: aside.renamed("s", "a", "b", "c"), True)]
        for o, k, v in ([(m, n, os.path.join(d, n)) for m, n, *_ in self.files]
                        + [(common, "BASE", d), (common, "SERVER", "https://one.example"), (drives, "root_of", lambda s: "/new")]):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)

    def test_unreadable_is_an_error_and_stays(self):
        for mod, name, get, good, change, _ in self.files:
            path = getattr(mod, name)
            write(path, json.dumps(good))
            if get:
                self.assertEqual({k: v for k, v in get().items() if k in good}, good, name)

            def unreadable(p, *a, path=path, real=open, **k):
                if p == path:
                    raise OSError(5, "I/O error")
                return real(p, *a, **k)
            real, builtins.open = open, unreadable
            try:
                for f in (get, change):
                    if f and (f, name) != (get, "NOTES"):  # this one says so in what it gives back
                        with self.assertRaises((OSError, RuntimeError), msg=name):
                            f()
            finally:
                builtins.open = real
            self.assertEqual(load(path), good, name)
            os.remove(path)

    def test_damaged_is_copied_and_said_once(self):
        said, log = [], common.log
        self.addCleanup(setattr, common, "log", log)
        common.log = said.append
        for mod, name, get, good, change, keep in self.files:
            path = getattr(mod, name)
            for bad in ("", json.dumps(good)[:-3], "[1]"):
                write(path, bad)
                del said[:]
                for f in (get, get, change):
                    if f:
                        f()
                self.assertEqual(len(said), 1, (name, bad, said))
                self.assertEqual(os.path.exists(path + ".damaged"), bool(keep and bad), (name, bad))
                if keep and bad:
                    self.assertEqual((read(path + ".damaged"), os.stat(path + ".damaged").st_mode & 0o777), (bad, 0o600))
                    os.remove(path + ".damaged")
            os.remove(path)

    def test_a_copy_that_fails_is_tried_again(self):
        said, log, write_private = [], common.log, common.write_private
        self.addCleanup(setattr, common, "log", log)
        self.addCleanup(setattr, common, "write_private", write_private)
        common.log = said.append

        def full(*a):
            raise OSError(28, "No space left on device")
        write(playing.PLAY, "{")
        common.write_private = full
        for _ in "12":
            playing.history()
        self.assertEqual(len(said), 1, said)
        self.assertIn("couldn't be kept: [Errno 28] No space left", said[0])
        self.assertFalse(os.path.exists(playing.PLAY + ".damaged"))
        common.write_private = write_private
        for _ in "12":
            playing.history()
        self.assertEqual((len(said), read(playing.PLAY + ".damaged")), (2, "{"), said)
        self.assertIn("the old one is PLAY.damaged", said[1])

    def test_the_wrong_kind_of_contents_is_damage(self):
        for path, get, bad in ((installs.TRACKED, installs.load_tracked, ({"games": []}, {"games": {"a": 1}}, {"unfinished": 5})),
                               (firmware.ADDED, firmware.load_added, ({"cores": []}, {"art": None})),
                               (achievements.FRESH, achievements.fresh_load, ({"log": 1}, {"log": "x", "unlocks": []}, {"log": 1, "unlocks": [{}]})),
                               (achievements.SIGNINS, achievements.signins, ({"of": []}, {"of": {"a": "t"}}))):
            for b in bad:
                write(path, json.dumps(b))
                self.assertFalse(any(v for v in get().values()), (path, b))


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


_relay_up = []


def relay_up():
    """Start the service's HTTP side once for every test class that needs it."""
    if not _relay_up:
        relay.start_relay()
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", PORT), 0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        _relay_up.append(True)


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


class Stash(unittest.TestCase):
    """Cloud Sync saves RomM won't take as a game's save are kept in its
    config/ file store and listed back at their own paths."""
    @classmethod
    def setUpClass(cls):
        import http.server
        store = cls.store = {}
        P = "/api/sync/retroarch/"

        class FakeRomM(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body=b""):
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_PUT(self):
                rel = urllib.parse.unquote(self.path)[len(P):]
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                parts = rel.split("/")
                game_save = parts[0] == "saves" and len(parts) == 3 and parts[2].startswith("Game")
                if not (rel.startswith("config/") or game_save):
                    return self.reply(409)  # what RomM says to a save it can't place
                store[rel] = body
                self.reply(201)

            def do_GET(self):
                rel = urllib.parse.unquote(self.path)[len(P):]
                if rel == "manifest.server":
                    return self.reply(200, json.dumps([{"path": k, "hash": hashlib.md5(v).hexdigest()} for k, v in store.items()]).encode())
                self.reply(200, store[rel]) if rel in store else self.reply(404)

            def do_DELETE(self):
                rel = urllib.parse.unquote(self.path)[len(P):]
                self.reply(204) if store.pop(rel, None) is not None else self.reply(404)

        cls.romm = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeRomM)
        threading.Thread(target=cls.romm.serve_forever, daemon=True).start()
        cls.server, common.SERVER = common.SERVER, f"http://127.0.0.1:{cls.romm.server_port}"
        cls.state, common.load_state = common.load_state, lambda: {"access_token": common.Token("t", common.SERVER)}
        relay_up()

    @classmethod
    def tearDownClass(cls):
        common.SERVER, common.load_state = cls.server, cls.state
        cls.romm.shutdown()
        cls.romm.server_close()

    def call(self, method, rel, body=None):
        import base64
        auth = base64.b64encode(f"parlorcade:{common.secret('relay.key')}".encode()).decode()
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/sync/retroarch/" + urllib.parse.quote(rel),
                                     data=body, method=method, headers={"Authorization": "Basic " + auth})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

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

    def tv(self, running=lambda: None):
        """A RetroArch with these saves, that last synced what RomM has now."""
        ra = tempfile.mkdtemp(dir=HOME)
        self.store.clear()
        for d in ("saves/S", "saves/PCSX-ReARMed", "states/S", "downloads"):
            os.makedirs(os.path.join(ra, d))
        write(os.path.join(ra, "retroarch.cfg"), 'cloud_sync_enable = "true"\ncloud_sync_driver = "webdav"\n'
              f'webdav_url = "{common.RELAY_URL}"\n'
              'webdav_username = "parlorcade"\nsavefile_directory = ":/.config/retroarch/saves"\n')
        for o, k, v in ((common, "RA", ra), (common, "RA_CFG", os.path.join(ra, "retroarch.cfg")),
                        (saves, "MANIFEST", os.path.join(ra, "downloads", "manifest.local")),
                        (common, "connected", lambda: True), (playing, "retroarch_started", running)):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        return ra

    def with_rights(self):
        """As on a TV, where the pairing can't be read with RetroArch's rights."""
        rights, state = common.as_retroarch, common.load_state
        limited = []

        @contextlib.contextmanager
        def as_retroarch(folder=None):
            limited.append(1)
            try:
                with rights(folder):
                    yield
            finally:
                limited.pop()

        def load_state():
            if limited:
                raise PermissionError("state.json")
            return state()
        for k, v in (("as_retroarch", as_retroarch), ("load_state", load_state)):
            self.addCleanup(setattr, common, k, getattr(common, k))
            setattr(common, k, v)

    def synced(self, ra, rel, text):
        self.store[rel] = text.encode()
        write(os.path.join(ra, rel), text)
        saves.note({rel: hashlib.md5(text.encode()).hexdigest()}, saves.pairing())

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
        for k, v in (("CFG_BEFORE", os.path.join(common.BASE, "before")),):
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

    def test_the_record_stays_when_the_first_server_is_set(self):
        self.tv()
        base = tempfile.mkdtemp(dir=HOME)
        for k, v in (("BASE", base), ("CONFIG", os.path.join(base, "config.json")), ("SERVER", ""), ("PREVIEW", False)):
            self.addCleanup(setattr, common, k, getattr(common, k))
            setattr(common, k, v)
        write(saves.MANIFEST, "[]")
        server.switch_server("https://one.example")
        self.assertTrue(os.path.exists(saves.MANIFEST))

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

    def test_romms_own_copy_wins_in_the_manifest(self):
        data = json.dumps([{"path": "config/parlorcade-saves/saves/S/Game.srm", "hash": "old"},
                           {"path": "saves/S/Game.srm", "hash": "new"}]).encode()
        self.assertEqual(json.loads(relay.unstash_manifest(data)), [{"path": "saves/S/Game.srm", "hash": "new"}])


class SystemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("systest", os.path.join(HERE, "..", "tools", "systest.py"))
        cls.st = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.st)

    def png(self, rows, chans=3):
        w = len(rows[0][1]) // chans
        part = lambda k, d: struct.pack(">I", len(d)) + k + d + b"crc!"
        return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, len(rows), 8, 2, 0, 0, 0))
                + part(b"IDAT", zlib.compress(b"".join(bytes([f]) + r for f, r in rows))) + part(b"IEND", b""))

    def test_blank_picture(self):
        z = bytes(12)
        blank = self.st.png_blank
        self.assertTrue(blank(self.png([(0, z)] * 3)))                                   # black
        self.assertTrue(blank(self.png([(0, b"\x10\x20\x30" * 4)] * 3)))                 # one color, unfiltered
        self.assertTrue(blank(self.png([(1, b"\x10\x20\x30" + z[3:]), (2, z), (4, z)])))  # and filtered
        self.assertFalse(blank(self.png([(0, z), (0, z[:-1] + b"\x01"), (0, z)])))
        self.assertFalse(blank(self.png([(0, z), (0, b"\x09" * 12)])))                    # two bands
        self.assertFalse(blank(self.png([(1, z), (2, z[:-1] + b"\x05")])))
        self.assertIsNone(blank(b"not a picture"))
        self.assertIsNone(blank(self.png([(0, z)])[:40]))

    def test_speed(self):
        v = self.st.verdict
        self.assertEqual(v(30.4, 1800, 60, True, False, None)[:2], ("ok", 99))
        self.assertEqual(v(40, 1800, 60, True, False, None)[:2], ("slow", 75))
        self.assertEqual(v(36, 1800, 50, True, False, None)[:2], ("ok", 100))  # a 50 Hz game
        self.assertEqual(v(30, 1800, 60, True, True, None)[0], "check")
        self.assertEqual(v(None, 1800, 60, True, False, None)[0], "check")
        self.assertEqual(v(3, 1800, 60, False, None, "No BIOS"), ("failed", None, "No BIOS"))
        self.assertEqual(self.st.target_fps(59.73), 60)
        self.assertEqual(self.st.target_fps(50.0), 50)
        log = "Geometry: 1x1, Aspect: 1.3, FPS: 60.10, x\nGeometry: 1x1, Aspect: 1.3, FPS: 50.00, x"
        self.assertEqual(self.st.log_fps(log), 50)

    def test_pretend_gamepad(self):
        for slug in ("nes", "arcade"):
            plan = self.st.play_plan(slug, 60)
            self.assertEqual(plan, self.st.play_plan(slug, 60))  # the same every time
            what = [p[1] for p in plan]
            self.assertTrue(set(what) <= set(self.st.Pad.KEYS) | set(self.st.Pad.WAYS))
            self.assertNotIn("guide", what)                      # that leaves the game
            self.assertEqual(what.count("picture"), 5)
            self.assertEqual("select" in what, slug == "arcade")
            self.assertTrue(all(0 < t < 60 for t, _, _ in plan))
        self.assertEqual(self.st.read_steps("start-w3-right2"), [("start", 0.15), ("w", 3), ("right", 2)])
        self.assertIsNone(self.st.read_steps("start-guide"))
        plan = self.st.play_plan("nes", 60, self.st.read_steps("select-w3-start"))
        self.assertEqual([p[1] for p in plan[:2]], ["select", "start"])
        self.assertNotIn("start", [p[1] for p in plan[2:]])

    def test_gamepad_lets_go(self):
        pad = self.st.Pad.__new__(self.st.Pad)  # without a /dev/uinput
        pad.plan, pad.held, sent = [], [], []
        pad.send = lambda what, on: sent.append((what, on))
        pad.begin([(1, "a", 0.2), (1, "right", 5)])
        for t in (0.5, 1, 1.1, 1.3):
            pad.tick(t)
        self.assertEqual(sent, [("a", True), ("right", True), ("a", False)])
        pad.let_go()
        self.assertEqual(sent[-1], ("right", False))
        self.assertEqual((pad.plan, pad.held), ([], []))

    def test_screen_rate(self):
        self.assertEqual([self.st.at_60(h) for h in (60.0, 59.9, 120.0, None, 50.0, 100.0, 24.0, 0)],
                         [True, True, True, True, False, False, False, False])

    def test_one_game_per_system(self):
        g = lambda name, playlist: {"playlist": playlist, "entry": {"path": "/x/" + name, "label": name}}
        games = {"nes/b": g("b", "NES"), "nes/a": g("a", "NES"), "gb/c": g("c", "GB")}
        cores = {"nes": ("NES", "n.so"), "fds": ("NES", "n.so"), "gb": ("GB", "g.so"), "n64": ("N64", "m.so")}
        tests, without = self.st.choose(games, cores)
        self.assertEqual([(t["slug"], t["game"]) for t in tests], [("nes", "a"), ("gb", "c")])
        self.assertEqual(without, ["n64"])
        self.assertEqual([t["slug"] for t in self.st.choose(games, cores, ["gb"])[0]], ["gb"])

    def test_not_counted_as_playing(self):
        old = playing.retroarch_proc
        try:
            playing.retroarch_proc = lambda: (time.time(), ["retroarch", "--max-frames=1800", "-L", "x.so", "/roms/a.nes"], 1)
            self.assertIsNone(playing.playing_rom())
        finally:
            playing.retroarch_proc = old


if __name__ == "__main__":
    unittest.main()
