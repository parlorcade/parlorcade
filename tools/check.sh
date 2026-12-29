#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# Checks run before every build and in CI: syntax of the service, scripts and
# app, a name the app declares twice, layout older TVs can't do, and the service's unit tests.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
python3 -m py_compile "$HERE/service/parlorcade.py" "$HERE"/service/parts/*.py "$HERE/service/systest.py" "$HERE/tools/make-icons.py" "$HERE/tools/make-brand.py" "$HERE/tools/build-site.py" "$HERE/tools/check-old-css.py"
for f in "$HERE"/service/*.sh "$HERE/service/60-parlorcade" "$HERE"/tools/*.sh; do sh -n "$f"; done
if command -v node >/dev/null 2>&1; then
	node "$HERE/tools/check-app.js"
	node "$HERE/tools/check-qr.js"
	node "$HERE/tests/lgservice.js"
else
	echo "node is not installed: the app's code is not checked" >&2
fi
python3 "$HERE/tools/check-old-css.py"   # older TVs
python3 -m unittest discover -s "$HERE/tests"
PARLORCADE_TEST_LEFT_OUT=1 python3 -m unittest discover -s "$HERE/tests"   # without the modules LG leaves out
SITE=$(mktemp -d)
trap 'rm -rf "$SITE"' EXIT
python3 "$HERE/tools/build-site.py" "$SITE" >/dev/null   # stops on a broken link
