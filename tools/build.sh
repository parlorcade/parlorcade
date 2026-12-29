#!/bin/sh
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Build the installable package, dist/<app id>_<version>_all.ipk, with the TV
# app and the service inside, plus a Homebrew Channel repository for it
# (dist/repo: apps.json, manifest.json, the package, its icon and description).
#
#   tools/build.sh                         version from the git tag, else appinfo.json
#   VERSION=2026.12.1 tools/build.sh       a version of your own
#   REPO_URL=https://example.org/tv tools/build.sh   where dist/repo will be served
#   ROMM_SERVER=https://romm.example tools/build.sh  setup offers this server first
#   PREVIEW=1 tools/build.sh               a second app (<id>.preview) with its own
#                                          service folder and port, for trying a
#                                          build next to the installed one
#   APP_ID=org.example.parlorcade tools/build.sh     a fork's own app id
#
# Versions are year.month.release (2026.12.0, then 2026.12.1, 2027.1.0): three
# numbers without leading zeros, which is what webOS accepts.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
if [ -z "${VERSION:-}" ]; then
	VERSION=$(git -C "$HERE" describe --tags --exact-match 2>/dev/null | sed -n 's/^v//p' || true)
	[ -n "$VERSION" ] || VERSION=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$HERE/app/appinfo.json")
fi
echo "$VERSION" | grep -Eq '^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})$' ||
	{ echo "version $VERSION: needs three numbers without leading zeros, like 2026.12.0" >&2; exit 1; }
APP_ID=${APP_ID:-io.github.parlorcade.webos}
REPO_URL=${REPO_URL:-https://parlorcade.github.io/parlorcade}
if [ "${PREVIEW:-0}" = 1 ]; then
	PKG_ID=$APP_ID.preview; TITLE="Parlorcade (preview)"; PORT=8766; DIST=$HERE/dist/preview
else
	PKG_ID=$APP_ID; TITLE=Parlorcade; PORT=8765; DIST=$HERE/dist
fi

"$HERE/tools/check.sh"
command -v ares-package >/dev/null 2>&1 ||
	{ echo "ares-package is not installed (npm install -g @webos-tools/cli)" >&2; exit 1; }

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/pkg/service"
(cd "$HERE/app" && cp -R appinfo.json index.html css old.css js old.js qr.js icon.png largeIcon.png fonts "$STAGE/pkg/")
cp "$HERE/LICENSE" "$HERE/NOTICE.md" "$STAGE/pkg/"
python3 - "$STAGE/pkg" "$VERSION" "$PKG_ID" "$TITLE" "$PORT" "${PREVIEW:-0}" <<'PY'
import json, sys
d, v, app_id, title, port, preview = sys.argv[1:]
a = json.load(open(f"{d}/appinfo.json"))
a.update(version=v, id=app_id, title=title)
json.dump(a, open(f"{d}/appinfo.json", "w"), indent=2)
conf = {"version": v, "port": int(port), "preview": preview == "1", "appId": app_id}
open(f"{d}/version.js", "w").write("window.PARLORCADE_BUILD = " + json.dumps(conf) + ";\n")
PY
(cd "$HERE/service" && cp parlorcade.py systest.py retroarch-wrapper.sh 60-parlorcade run.sh install.sh uninstall.sh "$STAGE/pkg/service/" &&
	mkdir "$STAGE/pkg/service/parts" && cp parts/*.py "$STAGE/pkg/service/parts/")
# The service on webOS's own bus is a folder, and an id, of its own.
mkdir "$STAGE/lgservice"
cp "$HERE/lgservice/service.js" "$STAGE/lgservice/"
python3 - "$HERE/lgservice" "$STAGE/lgservice" "$VERSION" "$PKG_ID.service" <<'PY'
import json, sys
src, out, version, name = sys.argv[1:]
p, s = json.load(open(f"{src}/package.json")), json.load(open(f"{src}/services.json"))
p.update(name=name, version=version)
s.update(id=name)
s["services"][0]["name"] = name
json.dump(p, open(f"{out}/package.json", "w"), indent=2)
json.dump(s, open(f"{out}/services.json", "w"), indent=2)
PY
printf '%s\n' "$VERSION" > "$STAGE/pkg/service/VERSION"
printf '%s\n' "$APP_ID" > "$STAGE/pkg/service/APP_ID"   # the installed app's id, never .preview
if [ -n "${ROMM_SERVER:-}" ]; then
	python3 -c 'import json,sys; print(json.dumps({"server": sys.argv[1].rstrip("/")}))' "$ROMM_SERVER" > "$STAGE/pkg/service/defaults.json"
fi
chmod 755 "$STAGE/pkg/service/"*.sh "$STAGE/pkg/service/60-parlorcade"

mkdir -p "$DIST/repo"
rm -f "$DIST"/*.ipk "$DIST/repo"/*.ipk
ares-package -n -o "$DIST" "$STAGE/pkg" "$STAGE/lgservice" >/dev/null
IPK=$DIST/${PKG_ID}_${VERSION}_all.ipk
[ -f "$IPK" ] || { echo "ares-package made no $IPK" >&2; ls "$DIST" >&2; exit 1; }
# ares-package makes every folder writable by all and leaves everything owned by
# whoever built it. webOS keeps both when it installs the app, and some of these
# files run as root on the TV, so they're root's from the start.
python3 - "$IPK" <<'PY'
import gzip, io, sys, tarfile

def rootly(data):
    out = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(data)) as old, \
            gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as gz, \
            tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as new:
        for m in old:
            if not (m.isfile() or m.isdir()):
                sys.exit(f"{m.name}: neither a file nor a folder")
            m.uid = m.gid = 0
            m.uname = m.gname = "root"
            m.mode = 0o755 if m.isdir() or m.mode & 0o100 else 0o644
            m.pax_headers = {}
            new.addfile(m, old.extractfile(m) if m.isfile() else None)
    return out.getvalue()

ipk = open(sys.argv[1], "rb").read()
magic, at, out, seen = b"!<arch>\n", 8, b"!<arch>\n", []
if ipk[:8] != magic:
    sys.exit("not an ipk")
while at < len(ipk):  # an ar archive: a 60-byte header before each file, padded to an even length
    head, size = ipk[at:at + 60], int(ipk[at + 48:at + 58])
    data, name = ipk[at + 60:at + 60 + size], head[:16].decode().strip().rstrip("/")
    at += 60 + size + size % 2
    if name.endswith(".tar.gz"):
        data = rootly(data)
    out += head[:48] + str(len(data)).ljust(10).encode() + head[58:] + data + b"\n" * (len(data) % 2)
    seen.append(name)
if seen != ["debian-binary", "control.tar.gz", "data.tar.gz"]:
    sys.exit(f"unexpected files in the ipk: {seen}")
open(sys.argv[1], "wb").write(out)
PY
cp "$IPK" "$DIST/repo/"
cp "$HERE/app/largeIcon.png" "$DIST/repo/icon.png"
cp "$HERE/site/homebrew-channel.html" "$DIST/repo/"

TITLE=$TITLE python3 - "$DIST/repo" "$IPK" "$VERSION" "$REPO_URL" "$PKG_ID" <<'PY'
import hashlib, json, os, sys
repo, ipk, version, url, app_id = sys.argv[1:]
url = url.rstrip("/")
data = open(ipk, "rb").read()
manifest = {
    "id": app_id, "version": version, "type": "web", "title": os.environ.get("TITLE", "Parlorcade"),
    "appDescription": "Unofficial RomM client: browse your RomM library, install games to RetroArch "
                      "and keep saves in sync. Not affiliated with RomM.",
    "iconUri": f"{url}/icon.png", "sourceUrl": "https://github.com/parlorcade/parlorcade", "rootRequired": True,
    "ipkUrl": f"{url}/{os.path.basename(ipk)}",
    "ipkHash": {"sha256": hashlib.sha256(data).hexdigest()}, "ipkSize": len(data),
}
json.dump(manifest, open(f"{repo}/manifest.json", "w"), indent=2)
apps = {"paging": {"page": 1, "count": 1, "maxPage": 1, "itemsTotal": 1,
                   "prevUrl": None, "nextUrl": None},
        "packages": [{"id": app_id, "title": manifest["title"], "iconUri": manifest["iconUri"],
                      # What the Homebrew Channel shows on the app's page. It doesn't use appDescription.
                      "shortDescription": "Play the games on your own RomM server, with your saves kept in sync.",
                      "fullDescriptionUrl": f"{url}/homebrew-channel.html",
                      "manifestUrl": f"{url}/manifest.json", "manifest": manifest}]}
json.dump(apps, open(f"{repo}/apps.json", "w"), indent=2)
open(f"{ipk}.sha256", "w").write(f"{manifest['ipkHash']['sha256']}  {os.path.basename(ipk)}\n")
PY
printf 'built %s (%s bytes)\nrepository files in %s (for %s/apps.json)\n' \
	"$IPK" "$(wc -c < "$IPK" | tr -d ' ')" "$DIST/repo" "$REPO_URL"
