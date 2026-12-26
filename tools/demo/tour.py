#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Joins the tour, docs/screenshots/tour.mp4, from its recordings, with captions
and fades. It ends on the frame it starts with, so it can repeat. Needs ffmpeg.

  tour.py FOLDER OUT.mp4

FOLDER holds what "shoot.mjs FOLDER --clip" writes (app.mp4, marks.json and the
captions) and two more recordings, both 1920x1080 at 30 frames a second:
  play.mp4  6 seconds of the game being played
  romm.mp4  3.2 seconds or more of that game's saves in RomM
"""
import json, os, subprocess, sys

FADE, DIP = 0.3, 0.5  # seconds between scenes; around the game, through black


def scenes(m):
    """(recording, from, to, caption) in order."""
    return [("app", 0, m["install"] + 0.15, 0), ("app", m["install"] + 0.3, m["game"], 1), ("play", 0, 6, 2),
            ("app", m["saves"], m["saves"] + 2.2, 3), ("romm", 0.3, 3.2, 3), ("app", m["achievements"], m["achievements-end"], 4),
            ("app", m["online"], m["online-end"], 5), ("app", m["terminal"], m["terminal-end"], 6),
            ("app", m["console"], m["console-end"], 6), ("app", 0, FADE + 0.05, 0)]


def filters(cuts):
    """ffmpeg's filter graph: every scene with its caption, then the fades."""
    out, lengths = [], [end - start for _, start, end, _ in cuts]
    for i, (_, start, end, caption) in enumerate(cuts):
        show = "" if i == 0 or cuts[i - 1][3] == caption or i == len(cuts) - 1 else ",fade=in:st=0.15:d=0.35:alpha=1"
        if caption == 2:  # out of the way of the game
            show += ",fade=out:st=2.6:d=0.4:alpha=1"
        out += [f"[{2 * i}:v]trim={start:.3f}:{end:.3f},setpts=PTS-STARTPTS,fps=30,settb=1/30,format=yuv420p[v{i}]",
                f"[{2 * i + 1}:v]format=rgba,fps=30,setpts=PTS-STARTPTS,trim=0:{end - start:.3f}{show}[c{i}]",
                f"[v{i}][c{i}]overlay=eof_action=pass,format=yuv420p,settb=1/30[s{i}]"]
    last, length = "s0", lengths[0]
    for i in range(1, len(cuts)):
        game = "play" in (cuts[i][0], cuts[i - 1][0])
        fade = DIP if game else FADE
        out.append(f"[{last}][s{i}]xfade=transition={'fadeblack' if game else 'fade'}:duration={fade}:offset={length - fade:.3f}[x{i}]")
        last, length = f"x{i}", length + lengths[i] - fade
    # The last scene is the first one's start: skip that much at the front, and it repeats without a jump.
    return ";".join(out + [f"[{last}]trim={FADE},setpts=PTS-STARTPTS[tour]"])


def main(folder, out):
    with open(os.path.join(folder, "marks.json")) as f:
        cuts = scenes(json.load(f))
    inputs = []
    for recording, _, _, caption in cuts:
        inputs += ["-i", os.path.join(folder, recording + ".mp4"), "-loop", "1", "-t", "8", "-i", os.path.join(folder, f"cap{caption}.png")]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", filters(cuts), "-map", "[tour]", "-r", "30", "-c:v", "libx264",
                    "-crf", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], check=True)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
