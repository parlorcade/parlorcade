#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# Install and remove Parlorcade on a stand-in TV: a throwaway container with a
# TV's folders, a USB drive, a pretend RomM and RetroArch. Needs Docker on an
# ARM computer (the installer refuses others). Privileged, for the drive's
# mounts; nothing outside the container is touched.
#   tests/removal-tv.sh
#   PYTHON=3.8 tests/removal-tv.sh     with the Python of webOS 7 and 8
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
for s in delete keep uninstalled restarted setup full again new; do
	docker run --rm --privileged -v "$HERE:/src:ro" "python:${PYTHON:-3.12}-slim" python3 /src/tests/removal_tv.py "$s" &
	eval "p_$s=$!"
done
bad=0
for s in delete keep uninstalled restarted setup full again new; do eval "wait \$p_$s" || bad=1; done
exit $bad
