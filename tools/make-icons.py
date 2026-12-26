#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw the Parlorcade launcher icons: a pixel P in magenta with a cyan offset
shadow, scanlines and a yellow sparkle, on a rounded plum tile. Stdlib only.

The art is laid out on a 120-unit square (the same layout as MARK_SVG in
app/js/menu.js) and drawn at each size with 4x4 supersampling, so the tile's
corners are smooth while the P keeps its hard pixel edges.
"""
import os, sys, zlib

BG = (0x1a, 0x0b, 0x2e)
MAGENTA, CYAN, YELLOW = (0xff, 0x3e, 0xa5), (0x2d, 0xe2, 0xe6), (0xff, 0xd2, 0x3f)

# The P on a 7x10 grid: (x, y, w, h) in grid cells.
P = [(0, 0, 6, 1), (0, 1, 2, 9), (5, 1, 2, 3), (2, 4, 4, 1)]
CELL = 8

def rects():
    """Shapes in paint order, in 120-unit space: (x0, y0, x1, y1, color)."""
    out = []
    for ox, oy, col in ((40, 27, CYAN), (34, 21, MAGENTA)):
        for x, y, w, h in P:
            out.append((ox + x * CELL, oy + y * CELL, ox + (x + w) * CELL, oy + (y + h) * CELL, col))
    for y in (31, 47, 63, 79, 95):
        out.append((30, y, 100, y + 1.6, BG))
    out += [(90, 16, 94, 28, YELLOW), (86, 20, 98, 24, YELLOW)]
    return out


def inside_tile(x, y, r=26.0):
    cx, cy = min(max(x, r), 120 - r), min(max(y, r), 120 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def icon(size, ss=4):
    shapes, k = rects(), 120.0 / size
    rows = []
    for py in range(size):
        row = bytearray(b"\x00")
        for px in range(size):
            acc, cover = [0, 0, 0], 0
            for sy in range(ss):
                for sx in range(ss):
                    x, y = (px + (sx + .5) / ss) * k, (py + (sy + .5) / ss) * k
                    if not inside_tile(x, y):
                        continue
                    c = BG
                    for x0, y0, x1, y1, col in shapes:
                        if x0 <= x < x1 and y0 <= y < y1:
                            c = col
                    acc = [a + b for a, b in zip(acc, c)]
                    cover += 1
            if cover:
                row += bytes(round(a / cover) for a in acc) + bytes((round(255 * cover / ss / ss),))
            else:
                row += b"\0\0\0\0"
        rows.append(bytes(row))

    def chunk(t, b):
        return len(b).to_bytes(4, "big") + t + b + zlib.crc32(t + b).to_bytes(4, "big")
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", size.to_bytes(4, "big") * 2 + b"\x08\x06\0\0\0")
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sizes = (("icon.png", 80), ("largeIcon.png", 130))
if len(sys.argv) > 1:  # make-icons.py OUT.png SIZE: one extra size, e.g. for a listing
    sizes = ((os.path.abspath(sys.argv[1]), int(sys.argv[2])),)
for name, size in sizes:
    with open(os.path.join(here, name), "wb") as f:
        f.write(icon(size))
