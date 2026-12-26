#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Is this tag fit to release? Prints the version's notes from CHANGELOG.md.
#
#   tools/check-release.sh v2026.12.1 > notes.md
#
# Fails unless the tag is a version, its commit is on main (or on a release/
# branch), and CHANGELOG.md lists that version with nothing left under
# "Unreleased". The Release workflow runs it before it builds anything.
set -eu
fail() { echo "check-release: $*" >&2; exit 1; }

TAG=${1:?usage: check-release.sh TAG}
V=${TAG#v}
echo "$TAG" | grep -Eq '^v20[0-9]{2}\.([1-9]|1[0-2])\.(0|[1-9][0-9]{0,3})$' ||
	fail "$TAG isn't a version like v2026.12.1 (year.month.release)"

COMMIT=$(git rev-parse --verify --quiet "refs/tags/$TAG^{commit}") || fail "there is no tag $TAG"
git branch -r --contains "$COMMIT" --format='%(refname:lstrip=3)' | grep -Eq '^(main|release/.+)$' ||
	fail "$TAG isn't on main or a release/ branch"

section() {
	git show "$COMMIT:CHANGELOG.md" |
		awk -v v="$1" '/^## / { on = ($2 == v); next } on' | sed '/./,$!d'
}
section Unreleased | grep -q . && fail "CHANGELOG.md still has lines under Unreleased; move them under $V"
section "$V" | grep -q . || fail "CHANGELOG.md has nothing under ## $V"
section "$V"
