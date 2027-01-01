#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# Run the system test on a stand-in TV: a throwaway container with the real
# launch script, in a jail like webOS's, and a pretend RetroArch. Needs Docker.
# Privileged, for the jail's mounts; nothing outside the container is touched.
#   tests/systest-tv.sh
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
for s in results button killed; do
	docker run --rm --init --privileged -v "$HERE:/src:ro" "python:${PYTHON:-3.12}-slim" python3 -B /src/tests/systest_tv.py "$s" &
	eval "p_$s=$!"
done
bad=0
for s in results button killed; do eval "wait \$p_$s" || bad=1; done
exit $bad
