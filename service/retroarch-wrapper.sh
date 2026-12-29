#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
D=$(dirname "$0")
LOG="$D/.config/parlorcade-launch.log"
J="$1"
get() { printf '%s' "$J" | sed -n "s/.*\"$1\":\"\([^\"]*\)\".*/\1/p"; }
ROM=$(get rom)
CORE=$(get core)

# Parlorcade was uninstalled without its own "Remove Parlorcade", and the TV
# restarted before its service could put RetroArch back. Nothing of
# Parlorcade's runs then, so that's done here, the next time RetroArch is
# opened: its settings, its folders and its own program, and this file is gone.
# The service keeps the list (parts/retroarch.py, keep_undo): setting, our
# value, the value before or "-". A setting changed since stays.
# If any step fails, the rest waits: the list and this file stay, and it's
# tried again the next time. Every step can be done twice.
put_back() {
	C="$D/.config/retroarch"
	N="$C/retroarch.cfg.undo"
	if [ -f "$C/retroarch.cfg" ]; then
		# awk says how many lines it wrote, as a full disk can cut them short.
		n=$(awk -F '\t' '
			FNR == 1 { n++ }
			n == 1 { ours[$1] = $2; old[$1] = $3; next }
			{ i = index($0, " = "); k = substr($0, 1, i - 1); v = substr($0, i + 3) }
			n == 2 { if (k == "cheevos_username" && (k in ours) && v == ours[k]) signed = 1; next }
			!(k in ours) || !(v == ours[k] || (signed && k ~ /^cheevos_/)) { print > out; kept++; next }
			old[k] != "-" { print k " = " old[k] > out; kept++ }
			END { print kept + 0 }
		' "$U" "$C/retroarch.cfg" out="$N" "$C/retroarch.cfg") || return 1
		if [ "$n" = 0 ]; then rm -f "$N" "$C/retroarch.cfg" || return 1
		else
			[ "$(wc -l < "$N")" -eq "$n" ] || return 1
			mv -f "$N" "$C/retroarch.cfg" || return 1
		fi
	fi
	# Folders kept on the USB drive, which RetroArch can't see by itself. If it
	# can, the TV hasn't restarted yet: the service moves them back, or this does
	# the rest another time. A link of the owner's own leads elsewhere, and stays.
	for n in cores system thumbnails; do
		case "$(readlink "$C/$n")" in
		*/parlorcade/"$n")
			[ -d "$C/$n" ] && return 1
			rm -f "$C/$n" || return 1
			;;
		esac
		[ -e "$C/$n" ] || [ -L "$C/$n" ] || mkdir "$C/$n" || return 1
	done
	mv -f "$D/retroarch.bin" "$D/retroarch" || return 1
	rm -f "$U" "$LOG" "$D/.config/parlorcade-retroarch.log" "$C/parlorcade-netplay.cfg"
}
U="$D/.config/parlorcade-undo"
# Only when it's certain: the Homebrew Channel shows up in the same folder, so
# other apps can be seen from here, and Parlorcade doesn't.
if [ -z "$ROM" ] && [ -f "$U" ] && [ -d "$D/../org.webosbrew.hbchannel" ] && [ ! -d "$D/../io.github.parlorcade.webos" ]; then
	put_back && exec "$D/retroarch" "$@"
	exec "$D/retroarch.bin" "$@"
fi

printf '=== %s rom=%s core=%s\n' "$(date)" "$ROM" "$CORE" >> "$LOG" 2>&1
if [ -n "$ROM" ]; then
	n=0
	while [ ! -f "$ROM" ] && [ "$n" -lt 8 ]; do sleep 1; n=$((n + 1)); done
	if [ -f "$ROM" ]; then
		# Only a core from RetroArch's own cores folder, by name: any app on the
		# TV can launch RetroArch with these parameters.
		case "$CORE" in
		*/* | *..* | "") CORE= ;;
		*_libretro.so) CORE="$D/.config/retroarch/cores/$CORE" ;;
		*) CORE= ;;
		esac
		if [ -n "$CORE" ] && [ -f "$CORE" ]; then
			NET=$(get net)
			CFG=$(get cfg)
			set --
			# Only the service's netplay settings file, never another path.
			[ "$CFG" = "$D/.config/retroarch/parlorcade-netplay.cfg" ] && [ -f "$CFG" ] && set -- "--appendconfig=$CFG"
			# A system test (tools/systest.py): only while its settings file is there, for
			# a number of frames, with a picture at the end.
			T=$(get test)
			case "$T" in "" | *[!0-9]*) T= ;; esac
			[ "$CFG" = "$D/.config/retroarch/parlorcade-test.cfg" ] && [ -f "$CFG" ] && [ -n "$T" ] &&
				set -- "--appendconfig=$CFG" "--max-frames=$T" --max-frames-ss "--max-frames-ss-path=$D/.config/parlorcade-test/shot.png"
			case "$NET" in
			host) set -- "$@" -H ;;
			join)
				set -- "$@" -C "$(get net_host)" "--port=$(get net_port)"
				S=$(get net_session)
				[ -n "$S" ] && set -- "$@" "--mitm-session=$S"
				;;
			esac
			printf 'netplay=%s args=%s\n' "$NET" "$*" >> "$LOG"
			# RetroArch's own log of this launch, so the service can say why a
			# game that didn't start failed (a missing BIOS file, say).
			RLOG="$D/.config/parlorcade-retroarch.log"
			rm -f "$RLOG"
			exec "$D/retroarch.bin" "$@" -v "--log-file=$RLOG" -L "$CORE" "$ROM"
		fi
		printf 'core not found: %s\n' "$CORE" >> "$LOG"
	else
		printf 'rom not visible in jail after %ss: %s\n' "$n" "$ROM" >> "$LOG"
	fi
fi
exec "$D/retroarch.bin" "$@"
