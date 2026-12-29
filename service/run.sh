#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# Run Parlorcade's Python service. lgservice/service.js starts this and keeps it running.
set -eu
BASE=/var/lib/parlorcade
cd "$BASE"
exec >> "$BASE/service.log" 2>&1 </dev/null
# An update was cut off between taking the old code away and putting the new in.
if [ ! -d "$BASE/parts" ] && [ -d "$BASE/parts.old" ]; then
	mv "$BASE/parts.old" "$BASE/parts"
	echo "$(date '+%F %T') put back the code from before an unfinished update"
fi
# It holds a lock, and exits on its own when it's already running.
exec nice -n 10 python3 -u "$BASE/parlorcade.py" serve
