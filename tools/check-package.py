#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Look inside a built package before anyone installs it (tools/build.sh runs this):
  check-package.py PACKAGE.ipk APP_ID VERSION
Its ids and versions, that it holds exactly the files it should, and their modes."""
import io, json, os, sys, tarfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RUN = ["60-parlorcade", "install.sh", "retroarch-wrapper.sh", "run.sh", "uninstall.sh"]


def members(ipk):
    """What an .ipk (an ar archive) holds: {name: contents}."""
    out, at = {}, 8
    if ipk[:8] != b"!<arch>\n":
        raise ValueError("not a package")
    while at + 60 <= len(ipk):
        name, size = ipk[at:at + 16].decode().strip().rstrip("/"), int(ipk[at + 48:at + 58])
        out[name] = ipk[at + 60:at + 60 + size]
        at += 60 + size + size % 2
    return out


def problems(ipk, app_id, version):
    parts, out = members(ipk), []
    tar = tarfile.open(fileobj=io.BytesIO(parts["data.tar.gz"]))
    entries = {os.path.normpath(m.name): m for m in tar.getmembers()}
    files = {n: tar.extractfile(m).read() for n, m in entries.items() if m.isfile()}
    app, lg = "usr/palm/applications/" + app_id, f"usr/palm/services/{app_id}.service"
    info = f"usr/palm/packages/{app_id}/packageinfo.json"

    # Exactly what's meant to be there, so nothing for development slips in.
    want = {info} | {f"{lg}/{n}" for n in ("service.js", "package.json", "services.json")}
    want |= {f"{app}/{n}" for n in ("appinfo.json", "index.html", "old.js", "qr.js", "version.js", "icon.png",
                                    "largeIcon.png", "LICENSE", "NOTICE.md")}
    want |= {f"{app}/service/{n}" for n in RUN + ["parlorcade.py", "VERSION", "APP_ID"]}
    for src, dst in (("app/css", "css"), ("app/js", "js"), ("app/fonts", "fonts"), ("service/parts", "service/parts")):
        want |= {f"{app}/{dst}/{n}" for n in os.listdir(os.path.join(ROOT, src)) if n != "__pycache__"}
    out += [f"missing: {n}" for n in sorted(want - set(files))] + [f"shouldn't be there: {n}" for n in sorted(set(files) - want)]
    if out:
        return out

    def same(what, got, expected):
        if got != expected:
            out.append(f"{what} is {got!r}, not {expected!r}")
    load = lambda n: json.loads(files[n])
    control = tarfile.open(fileobj=io.BytesIO(parts["control.tar.gz"]))
    fields = dict(line.split(": ", 1) for m in control.getmembers() if os.path.basename(m.name) == "control"
                  for line in control.extractfile(m).read().decode().splitlines() if ": " in line)
    a, p, s, i = load(f"{app}/appinfo.json"), load(f"{lg}/package.json"), load(f"{lg}/services.json"), load(info)
    conf = json.loads(files[f"{app}/version.js"].decode().split("=", 1)[1].strip().rstrip(";"))
    for what, got in (("control's Package", fields.get("Package")), ("appinfo.json's id", a["id"]), ("version.js's appId", conf["appId"]),
                      ("packageinfo.json's app", i["app"]), ("service/APP_ID", files[f"{app}/service/APP_ID"].decode().strip())):
        same(what, got, app_id)
    for what, got in (("package.json's name", p["name"]), ("services.json's id", s["id"]),
                      ("services.json's service", s["services"][0]["name"]), ("packageinfo.json's service", i["services"][0])):
        same(what, got, app_id + ".service")
    for what, got in (("control's Version", fields.get("Version")), ("appinfo.json's version", a["version"]), ("version.js's version", conf["version"]),
                      ("package.json's version", p["version"]), ("packageinfo.json's version", i["version"]),
                      ("service/VERSION", files[f"{app}/service/VERSION"].decode().strip())):
        same(what, got, version)

    # ares-package makes the folders writable by all; service/install.sh takes that away from
    # the app's and the service's on the TV. The files must be right from the start, except
    # packageinfo.json: ares-package's own, in a folder the installer leaves alone.
    for name, m in entries.items():
        if not (m.isfile() or m.isdir()):
            out.append(f"{name} is a link or something else that isn't a file or folder")
        elif m.mode & 0o7000:
            out.append(f"{name} has special permissions: {m.mode:o}")
        elif m.isfile() and m.mode & 0o022 and name != info:
            out.append(f"{name} is writable by others: {m.mode:o}")
    out += [f"{n} can't be run" for n in RUN if entries[f"{app}/service/{n}"].mode & 0o555 != 0o555]
    return out


if __name__ == "__main__":
    with open(sys.argv[1], "rb") as f:
        bad = problems(f.read(), sys.argv[2], sys.argv[3])
    print("\n".join(bad) or "package: ok")
    sys.exit(bool(bad))
