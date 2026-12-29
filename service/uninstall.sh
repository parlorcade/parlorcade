#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# Parlorcade: stop the service for good and put RetroArch back as it was, the
# way the service does by itself two minutes after the app is uninstalled.
# Games, BIOS files, emulators and settings stay; the app's own "Remove
# Parlorcade" (under This TV) can delete those too. Saves are always kept.
# Run as root.
set -eu
BASE=/var/lib/parlorcade
[ -f "$BASE/parlorcade.py" ] || { echo "Parlorcade's service isn't on this TV"; exit 0; }
: > "$BASE/disabled"  # or it would be started again
pid=$(cat "$BASE/service.lock" 2>/dev/null || true)
if [ -n "$pid" ] && grep -q parlorcade.py "/proc/$pid/cmdline" 2>/dev/null; then kill "$pid"; sleep 1; fi
python3 "$BASE/parlorcade.py" uninstall
echo ok
