# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The service as a whole: its files, notes, addresses and limits. Standard
library only, like the service; no TV needed:  tools/check.sh"""
import builtins, json, os, socket, stat, sys, tempfile, unittest

from helpers import APPS, HERE, HOME, load, read, SERVICE, write
from parts import (achievements, aside, common, drives, emulators, firmware, installs, playing, relay, removal, retroarch, server,
                   setup)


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


class Docs(unittest.TestCase):
    def test_systems_list_matches_the_app(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "docs", "tested-tvs.md"), encoding="utf-8") as f:
            text = f.read()
        rows = text.split("| Maker | Systems |\n| --- | --- |\n")[1].split("\n\n")[0].splitlines()
        listed = [n for r in rows for n in r.strip("| ").split(" | ")[1].split(", ")]
        self.assertEqual(len(listed), len(emulators.CORES))
        self.assertIn(f"an emulator for {len(emulators.CORES)} of RomM's systems, {len({c for _, c in emulators.CORES.values()})} emulators in all", text)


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
            (firmware, "ADDED", firmware.load_added, {"cores": {"a": [1]}, "bios": {}, "art": {}}, lambda: firmware.note_added("bios", "b", {"size": 2}, "/nowhere"), True),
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


if __name__ == "__main__":
    unittest.main()
