#!/bin/sh
# Download the demo games in games.tsv, each checked against its recorded git
# hash, and make the demo server's passwords. Safe to run again.
set -eu
cd "$(dirname "$0")"
mkdir -p data/library/roms data/config data/assets
[ -f .env ] || (umask 077; printf 'DB_PASSWORD=%s\nAUTH_KEY=%s\n' "$(openssl rand -hex 16)" "$(openssl rand -hex 32)" > .env)
tab=$(printf '\t')
while IFS="$tab" read -r platform file _ hash url _; do
    dest="data/library/roms/$platform/$file"
    [ -f "$dest" ] && continue
    mkdir -p "${dest%/*}"
    curl -fsSL --max-time 60 -o "$dest.part" "$url"
    if [ "$(git hash-object --no-filters "$dest.part")" != "$hash" ]; then
        rm -f "$dest.part"; echo "$file doesn't match its recorded hash" >&2; exit 1
    fi
    mv "$dest.part" "$dest"; echo "$platform/$file"
done < games.tsv
