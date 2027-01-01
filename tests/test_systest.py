# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/systest.py, which tries every system on a TV."""
import importlib.util, os, struct, time, unittest, zlib

from helpers import HERE
from parts import playing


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
