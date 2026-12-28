#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Presses buttons on a virtual LG TV, on time. Runs inside the VM.

  keys.py DOWN w1.2 ENTER     press Down, wait 1.2 seconds, press OK
  keys.py +PA w0.5 -PA        hold a button of the virtual Xbox pad

Remote: UP DOWN LEFT RIGHT ENTER BACK, and for RetroArch LOAD SAVE (a state) ESC.
Pad: PA PB PX PY PSTART PSELECT PUP PDOWN PLEFT PRIGHT.
"""
import re, struct, sys, time

REMOTE = {"UP": 103, "DOWN": 108, "LEFT": 105, "RIGHT": 106, "ENTER": 28, "BACK": 412, "ESC": 1, "LOAD": 62, "SAVE": 60}
PAD = {"PA": 304, "PB": 305, "PX": 307, "PY": 308, "PSTART": 315, "PSELECT": 314}
HAT = {"PLEFT": (16, -1), "PRIGHT": (16, 1), "PUP": (17, -1), "PDOWN": (17, 1)}  # axis, direction


def device(name):
    with open("/proc/bus/input/devices") as f:
        found = re.search(r'Name="[^"]*' + re.escape(name) + r'[^"]*".*?Handlers=[^\n]*?(event\d+)', f.read(), re.S)
    return open("/dev/input/" + found.group(1), "wb", 0) if found else None


def main(steps):
    remote, pad, due = device("LGE RCU"), device("360"), time.time()

    def button(name, down):
        if name in HAT:
            axis, way = HAT[name]
            event = (3, axis, way if down else 0)
        else:
            event = (1, PAD.get(name) or REMOTE[name], int(down))
        for e in (event, (0, 0, 0)):
            (pad if name in PAD or name in HAT else remote).write(struct.pack("llHHi", 0, 0, *e))

    for step in steps:
        if step[0] == "w":
            pauses = [float(step[1:])]
        elif step[0] in "+-":
            button(step[1:], step[0] == "+")
            pauses = []
        else:
            button(step, True)
            pauses = [.06, .04]
        for i, pause in enumerate(pauses):
            due += pause  # from the start, so late steps don't add up
            time.sleep(max(0, due - time.time()))
            if len(pauses) == 2 and i == 0:
                button(step, False)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
