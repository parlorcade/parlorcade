#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# Parlorcade: install or update the background service from this app package.
# The TV app runs this as root through the Homebrew Channel
# (luna://org.webosbrew.hbchannel.service/exec) when its service is missing or
# older than the app. Safe to run again: only changed files are replaced.
# Prints one line, "ok <version>" or "error: <why>".
set -eu
SRC=$(cd "$(dirname "$0")" && pwd)
# Root-only, outside /media/developer (writable by every user on the TV).
BASE=/var/lib/parlorcade
INIT=/var/lib/webosbrew/init.d/60-parlorcade
# A preview build (app id ending in .preview) gets its own folder and port and
# no boot script, so it can run next to the real service without touching it.
case "$SRC" in
*.preview/service) PREVIEW=1; PORT=8766; BASE=/var/lib/parlorcade-preview ;;
*) PREVIEW=0; PORT=8765 ;;
esac

[ "$(id -u)" = 0 ] || { echo "error: needs root (Homebrew Channel)"; exit 1; }
# RetroArch for webOS and its emulators are 32-bit ARM programs (webosbrew
# builds no others), so the TV must be ARM and able to run them: a 64-bit
# kernel is fine as long as the 32-bit loader is there.
case "$(uname -m)" in
arm* | aarch64) ;;
*) echo "error: this TV's processor ($(uname -m)) isn't ARM; RetroArch for webOS only runs on ARM"; exit 1 ;;
esac
[ -e /lib/ld-linux.so.3 ] || [ -e /lib/ld-linux-armhf.so.3 ] ||
	{ echo "error: this TV can't run 32-bit ARM programs, which RetroArch for webOS is"; exit 1; }
# webOS 7 has Python 3.8. webOS 5 and 6 have an older one, which can't read the service.
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null ||
	{ echo "error: this TV's webOS is too old. Parlorcade needs webOS 7 (also called webOS 22) or newer, which has Python 3.8"; exit 1; }
python3 -c 'import ssl, zlib, ctypes' 2>/dev/null || { echo "error: python3 is missing ssl/zlib"; exit 1; }

# The app unpacks owned by the build machine's user with world-writable
# folders; this copies the service out of it as root, so first make it root's.
APPDIR=$(dirname "$SRC")
chown -R 0:0 "$APPDIR" 2>/dev/null || true
chmod -R go-w "$APPDIR" 2>/dev/null || true

mkdir -p "$BASE" /var/lib/webosbrew/init.d
chmod 700 "$BASE"
for f in state.json cheevos.json ha-webhook.url app.key relay.key retroarch.cfg.before-parlorcade; do
	[ -f "$BASE/$f" ] && chmod 600 "$BASE/$f"
done
[ -d "$BASE/servers" ] && chmod -R go-rwx "$BASE/servers"
# One installer at a time (the app can start a second while the first runs).
# The lock says whose it is: it's only taken over once that installer is gone.
LOCK=$BASE/.install.lock
n=0
until mkdir "$LOCK" 2>/dev/null; do
	n=$((n + 1))
	owner=$(cat "$LOCK/pid" 2>/dev/null || true)
	if [ -n "$owner" ]; then
		grep -q install.sh "/proc/$owner/cmdline" 2>/dev/null || { rm -rf "$LOCK"; continue; }
	elif [ "$n" -gt 20 ]; then rm -rf "$LOCK"; continue; fi  # cut off before it could say
	[ "$n" -gt 240 ] && { echo "error: another install is still running"; exit 1; }
	sleep 0.5
done
trap 'rm -rf "$LOCK"' EXIT
echo $$ > "$LOCK/pid"
changed=0
put() {
	cmp -s "$1" "$2" 2>/dev/null && return 0
	cp "$1" "$2.new$$" && chmod "$3" "$2.new$$" && mv "$2.new$$" "$2"
	changed=1
}
# The service's code goes in as one set: a full copy beside the old one, then
# swapped, so it never runs half old and half new. The boot script puts the old
# set back if the power went between the two moves.
same_parts() {
	for f in "$SRC"/parts/*.py; do cmp -s "$f" "$BASE/parts/${f##*/}" 2>/dev/null || return 1; done
	for f in "$BASE"/parts/*.py; do [ -e "$SRC/parts/${f##*/}" ] || return 1; done
}
if ! same_parts; then
	rm -rf "$BASE/parts.new"
	mkdir "$BASE/parts.new"
	cp "$SRC"/parts/*.py "$BASE/parts.new/"
	chmod 755 "$BASE/parts.new"
	chmod 644 "$BASE"/parts.new/*.py
	sync
	if [ -d "$BASE/parts" ]; then rm -rf "$BASE/parts.old"; mv "$BASE/parts" "$BASE/parts.old"; fi
	mv "$BASE/parts.new" "$BASE/parts"
	rm -rf "$BASE/parts.old"
	changed=1
fi
put "$SRC/parlorcade.py" "$BASE/parlorcade.py" 755
put "$SRC/retroarch-wrapper.sh" "$BASE/retroarch-wrapper.sh" 644
put "$SRC/VERSION" "$BASE/VERSION" 644
put "$SRC/APP_ID" "$BASE/APP_ID" 644
# A build's preset RomM server (build.sh ROMM_SERVER=...), offered in setup.
if [ -f "$SRC/defaults.json" ]; then put "$SRC/defaults.json" "$BASE/defaults.json" 644
else rm -f "$BASE/defaults.json"; fi
if [ "$PREVIEW" = 1 ]; then
	# The preview pairs as a device of its own, and never claims, installs or changes RetroArch.
	cat > "$BASE/start" <<START
#!/bin/sh
cd "$BASE"
PARLORCADE_HOME=$BASE PARLORCADE_PREVIEW=1 PARLORCADE_RELAY_PORT=$PORT nohup nice -n 10 python3 -u "$BASE/parlorcade.py" serve >> "$BASE/service.log" 2>&1 </dev/null &
START
	chmod 755 "$BASE/start"
	INIT=$BASE/start
else
	# A link into the app's folder, not a copy: uninstalling the app must be
	# enough to stop anything starting with the TV (webosbrew's publishing rules).
	chmod 755 "$SRC/60-parlorcade"
	if [ "$(readlink "$INIT" 2>/dev/null)" != "$SRC/60-parlorcade" ]; then
		ln -s "$SRC/60-parlorcade" "$INIT.new$$"
		mv -f "$INIT.new$$" "$INIT"
	fi
fi
[ -f "$BASE/config.json" ] || printf '{}\n' > "$BASE/config.json"
rm -f "$BASE/disabled"
# The RetroArch launch wrapper and settings are put in place by the service
# itself (and again after RetroArch updates), so RetroArch can come later.

pid=$(cat "$BASE/service.lock" 2>/dev/null || true)
running=0
[ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && grep -q parlorcade.py "/proc/$pid/cmdline" && running=1
if [ "$changed" = 1 ] || [ "$running" = 0 ]; then
	[ "$running" = 1 ] && kill "$pid" && sleep 1
	"$INIT"
	n=0
	while [ "$n" -lt 20 ]; do
		pid=$(cat "$BASE/service.lock" 2>/dev/null || true)
		[ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && break
		sleep 0.5; n=$((n + 1))
	done
fi
pid=$(cat "$BASE/service.lock" 2>/dev/null || true)
if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
	echo "error: service didn't start: $(tail -n 1 "$BASE/service.log" 2>/dev/null)"
	exit 1
fi
# Running isn't enough: the app must get an answer, from this version.
python3 - "$BASE" "$PORT" <<'PY' || { echo "error: the service doesn't answer: $(tail -n 1 "$BASE/service.log" 2>/dev/null)"; exit 1; }
import json, sys, time, urllib.request
base, port = sys.argv[1:]
want = open(base + "/VERSION").read().strip()
ask = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for _ in range(40):
    try:
        key = open(base + "/app.key").read().strip()
        r = ask.open(urllib.request.Request("http://127.0.0.1:" + port + "/app/status", headers={"X-Parlorcade-Key": key}), timeout=15)
        if json.load(r).get("version") == want:
            sys.exit(0)
    except (OSError, ValueError):
        pass
    time.sleep(0.5)
sys.exit(1)
PY
echo "ok $(cat "$BASE/VERSION")"
