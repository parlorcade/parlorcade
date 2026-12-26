#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw the project's brand images into docs/brand/ (stdlib only):

  avatar.png   512x512  the mark on a square plum field, for GitHub avatars
               (GitHub rounds or circles it, so the art keeps clear of the edge)
  social.png  1280x640  the mark, the PARLORCADE wordmark and a tagline, for
               the repository's social preview

The mark is the same pixel P as the app's icons (tools/make-icons.py); the
lettering is a 5x7 pixel font in the same colors.
"""
import os, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
BG = (0x1a, 0x0b, 0x2e)
MAGENTA, CYAN, YELLOW, TEXT = (0xff, 0x3e, 0xa5), (0x2d, 0xe2, 0xe6), (0xff, 0xd2, 0x3f), (0xf3, 0xe9, 0xff)
P = [(0, 0, 6, 1), (0, 1, 2, 9), (5, 1, 2, 3), (2, 4, 4, 1)]   # as in make-icons.py

FONT = {
    "A": ".###.|#...#|#...#|#####|#...#|#...#|#...#", "B": "####.|#...#|#...#|####.|#...#|#...#|####.",
    "C": ".####|#....|#....|#....|#....|#....|.####", "D": "####.|#...#|#...#|#...#|#...#|#...#|####.",
    "E": "#####|#....|#....|####.|#....|#....|#####", "G": ".####|#....|#....|#..##|#...#|#...#|.####",
    "L": "#....|#....|#....|#....|#....|#....|#####", "M": "#...#|##.##|#.#.#|#.#.#|#...#|#...#|#...#",
    "N": "#...#|##..#|#.#.#|#..##|#...#|#...#|#...#", "O": ".###.|#...#|#...#|#...#|#...#|#...#|.###.",
    "P": "####.|#...#|#...#|####.|#....|#....|#....", "R": "####.|#...#|#...#|####.|#.#..|#..#.|#...#",
    "T": "#####|..#..|..#..|..#..|..#..|..#..|..#..", "U": "#...#|#...#|#...#|#...#|#...#|#...#|.###.",
    "V": "#...#|#...#|#...#|#...#|#...#|.#.#.|..#..", "Y": "#...#|#...#|.#.#.|..#..|..#..|..#..|..#..",
    " ": ".....|.....|.....|.....|.....|.....|.....",
}


class Canvas:
    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.px = [bytearray(bytes(bg) * w) for _ in range(h)]

    def fill(self, x0, y0, x1, y1, col):
        x0, y0, x1, y1 = (max(0, round(v)) for v in (x0, y0, x1, y1))
        for y in range(y0, min(y1, self.h)):
            row = self.px[y]
            for x in range(x0, min(x1, self.w)):
                row[x * 3:x * 3 + 3] = bytes(col)

    def png(self):
        raw = b"".join(b"\0" + bytes(r) for r in self.px)
        def chunk(t, b):
            return len(b).to_bytes(4, "big") + t + b + zlib.crc32(t + b).to_bytes(4, "big")
        return (b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", self.w.to_bytes(4, "big") + self.h.to_bytes(4, "big") + b"\x08\x02\0\0\0")
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def mark(c, left, top, size):
    """The pixel P with its shadow, scanlines and sparkle, in a size-wide square
    laid out on make-icons.py's 120-unit grid."""
    u = size / 120.0
    for ox, oy, col in ((40, 27, CYAN), (34, 21, MAGENTA)):
        for x, y, w, h in P:
            c.fill(left + (ox + x * 8) * u, top + (oy + y * 8) * u,
                   left + (ox + (x + w) * 8) * u, top + (oy + (y + h) * 8) * u, col)
    for y in (31, 47, 63, 79, 95):
        c.fill(left + 30 * u, top + y * u, left + 100 * u, top + (y + 1.6) * u, BG)
    c.fill(left + 90 * u, top + 16 * u, left + 94 * u, top + 28 * u, YELLOW)
    c.fill(left + 86 * u, top + 20 * u, left + 98 * u, top + 24 * u, YELLOW)


def text(c, s, left, top, cell, col, shadow=None):
    """Pixel lettering, one cell per font pixel; returns the width drawn."""
    for layer, dx, color in ((1, cell * 0.5, shadow), (0, 0, col)):
        if color is None:
            continue
        x = left + dx
        for ch in s:
            for gy, line in enumerate(FONT[ch].split("|")):
                for gx, on in enumerate(line):
                    if on == "#":
                        c.fill(x + gx * cell, top + dx + gy * cell, x + (gx + 1) * cell, top + dx + (gy + 1) * cell, color)
            x += 6 * cell
    return len(s) * 6 * cell - cell


def text_width(s, cell):
    return len(s) * 6 * cell - cell


def main():
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "brand")
    os.makedirs(out, exist_ok=True)

    a = Canvas(512, 512, BG)
    mark(a, 45, 43, 384)   # the art sits right of and below its grid's center; clear of a circular crop
    with open(os.path.join(out, "avatar.png"), "wb") as f:
        f.write(a.png())

    s = Canvas(1280, 640, BG)
    mark(s, 70, 150, 340)
    word, tag = "PARLORCADE", "ROMM ON YOUR LG TV"
    left = 430
    text(s, word, left, 236, 13, MAGENTA, CYAN)
    text(s, tag, left + 3, 380, 6, TEXT)
    with open(os.path.join(out, "social.png"), "wb") as f:
        f.write(s.png())


if __name__ == "__main__":
    main()
