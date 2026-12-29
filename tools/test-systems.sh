#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# Try one game of every system on a TV and fetch the results:
#   tools/test-systems.sh <ssh host> [--list] [--secs N] [system...]
# It takes over the TV's screen; any button on a remote stops it. Results and
# pictures land in test-results/<host>/, which git ignores: they show your games.
set -eu
[ $# -ge 1 ] || { sed -n '4,7s/^# \{0,1\}//p' "$0"; exit 1; }
HOST=$1; shift
for a in "$@"; do case $a in *[!A-Za-z0-9-]*) echo "not an option or system: $a" >&2; exit 1 ;; esac; done
# The test isn't in the package. It uses the service's code on the TV, so that must be of this version.
T=/var/lib/parlorcade/systest.py
code=0
ssh "$HOST" "cat > $T" < "$(dirname "$0")/systest.py"
ssh "$HOST" "python3 -B $T $*; c=\$?; rm -f $T; exit \$c" || code=$?
case " $* " in *" --list "*) exit $code ;; esac
[ $code = 0 ] || [ $code = 2 ] || exit $code
OUT=$(cd "$(dirname "$0")/.." && pwd)/test-results/$HOST
mkdir -p "$OUT"
ssh "$HOST" "tar -C /var/lib/parlorcade/systest-results -cf - . && rm -rf /var/lib/parlorcade/systest-results" | tar -C "$OUT" -xf -
python3 - "$OUT/results.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
words = {"ok": "yes", "slow": "too slow", "failed": "no", "check": "look at it"}
print("\n| System | Game | Full speed | Processor | Memory | Note |\n|---|---|---|---|---|---|")
for r in d["results"]:
    speed = f" ({r['speed']}%)" if r.get("speed") else ""
    cpu = f"{r['cpu_percent']}% of a core" if "cpu_percent" in r else ""
    print(f"| {r['system']} | {r['game']} | {words[r['result']]}{speed} | {cpu} | {r.get('memory_mb', '')} MB | {r['note']} |")
PY
echo; echo "Pictures: $OUT"
exit $code
