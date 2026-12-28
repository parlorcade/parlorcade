#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Joins the tour, docs/screenshots/tour.mp4, from its recordings, with captions
and fades. It ends on the frame it starts with, so it can repeat. Needs ffmpeg.

  tour.py FOLDER OUT.mp4

FOLDER holds the recordings of the demo TV (record.py) and two pictures, all
1280x720, and the captions ("shoot.mjs FOLDER --captions"). SCENES says what is
in each; when you record them again, set its times to match.
"""
import os, subprocess, sys

FADE, DIP = 0.3, 0.5  # seconds between scenes; around the game, through black

SCENES = [  # recording, from, to (seconds), caption
    ("home.mkv", 1.8, 6.6, 0),            # along the games on Home
    ("pair.mkv", 2.9, 5.7, 1),            # a name for the TV, then the QR code
    ("paired.png", 0, 1.6, 1),            # the next step of setup, connected
    ("install.mkv", 1.6, 7.8, 2),         # Library, a game's page, Install
    ("play.mkv", 13.4, 20.0, 3),          # the game
    ("play.mkv", 23.9, 25.8, 4),          # quit: Home, with Resume
    ("romm.jpg", 0, 2.8, 4),              # that game's save in RomM
    ("achievements.mkv", 7.0, 12.2, 5),
    ("online.mkv", 2.7, 7.2, 6),
    ("look.mkv", 2.2, 4.3, 7),            # choosing Terminal
    ("terminal.mkv", 4.4, 6.9, 7),
    ("console.mkv", 2.2, 5.0, 7),
]


def filters(cuts):
    """ffmpeg's filter graph: every scene with its caption, then the fades."""
    out, lengths = [], [end - start for _, start, end, _ in cuts]
    for i, (name, start, end, caption) in enumerate(cuts):
        show = "" if i == 0 or cuts[i - 1][3] == caption or i == len(cuts) - 1 else ",fade=in:st=0.15:d=0.35:alpha=1"
        if caption == 3:  # out of the way of the game
            show += ",fade=out:st=2.6:d=0.4:alpha=1"
        out += [f"[{2 * i}:v]trim={start:.3f}:{end:.3f},setpts=PTS-STARTPTS,fps=30,settb=1/30,setsar=1,format=yuv420p[v{i}]",
                f"[{2 * i + 1}:v]scale=1280:720,format=rgba,fps=30,setpts=PTS-STARTPTS,trim=0:{end - start:.3f}{show}[c{i}]",
                f"[v{i}][c{i}]overlay=eof_action=pass,format=yuv420p,settb=1/30[s{i}]"]
    last, length = "s0", lengths[0]
    for i in range(1, len(cuts)):
        game = 3 in (cuts[i][3], cuts[i - 1][3])
        fade = DIP if game else FADE
        out.append(f"[{last}][s{i}]xfade=transition={'fadeblack' if game else 'fade'}:duration={fade}:offset={length - fade:.3f}[x{i}]")
        last, length = f"x{i}", length + lengths[i] - fade
    # The last scene is the first one's start: skip that much at the front, and it repeats without a jump.
    return ";".join(out + [f"[{last}]trim={FADE},setpts=PTS-STARTPTS[tour]"])


def main(folder, out):
    first, start, _, caption = SCENES[0]
    cuts = SCENES + [(first, start, start + FADE + 0.05, caption)]
    inputs = []
    for name, _, _, caption in cuts:
        still = [] if name.endswith(".mkv") else ["-loop", "1", "-framerate", "30", "-t", "8"]
        inputs += [*still, "-i", os.path.join(folder, name), "-loop", "1", "-t", "8", "-i", os.path.join(folder, f"cap{caption}.png")]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", filters(cuts), "-map", "[tour]", "-r", "30", "-c:v", "libx264",
                    "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], check=True)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
