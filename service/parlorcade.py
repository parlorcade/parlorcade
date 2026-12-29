#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Parlorcade service: pair a rooted LG webOS TV with RomM as a device,
claim install requests, download ROMs, and write RetroArch playlists.

Stdlib only (the TV has python3 but no pip). Usage on the TV:
  parlorcade.py pair            start device pairing, print the code, wait for approval
  parlorcade.py uninstall       stop starting with the TV and put RetroArch back (see uninstall.sh)
  parlorcade.py serve           background service: claim every 15 s, keep launches working,
                             Cloud Sync relay and the TV app's API on 127.0.0.1:8765
"""
import os, sys

if sys.argv[1:] == ["serve"]:
    # lgservice/ starts this, and its connection to webOS's bus comes along. Kept
    # open, webOS would think that service still runs once it's gone.
    os.closerange(3, 1024)

from parts import main, netplay, removal, screensaver  # noqa: E402

# The code is in parts/, by subject. The TV runs this file, and it's also how
# the service starts its two helpers (corename and the screensaver ones).
COMMANDS = {
    "pair": main.cmd_pair, "serve": main.cmd_serve,
    "corename": netplay.cmd_corename, "uninstall": removal.cmd_uninstall,
    "screensaver": screensaver.cmd_screensaver,
    "screensaver-check": lambda: screensaver.cmd_screensaver(check=True)}

if __name__ == "__main__":
    COMMANDS.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
