# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""One scenario on the stand-in TV; run by removal-tv.sh, only in a container.

  delete       everything ticked, emulators and BIOS on the drive
  keep         nothing ticked, emulators and BIOS on the drive, RetroArch never opened
  uninstalled  the app vanishes; first briefly, as in an update, then with RetroArch open
  again        everything ticked, emulators and BIOS inside the TV, and RetroArch
               still set up by an earlier install that was deleted by hand, with
               the launcher that Parlorcade had until 2026.12.13
  new          RetroArch installed but never opened, so its folder isn't there yet
  restarted    the app vanishes and the TV restarts seconds later; removed after installing it again
  setup        setup isn't finished: RetroArch is left alone until its owner connects it
  full         nothing ticked, but no room inside the TV for what's on the drive
"""
import http.server, json, os, select, shutil, subprocess, sys, threading, time, urllib.error, urllib.request, zipfile, io

if not os.path.exists("/.dockerenv"):
    sys.exit("this changes system folders: run it through removal-tv.sh")
WHAT = sys.argv[1]
APPS = "/media/developer/apps/usr/palm/applications"
APP, RAPP = APPS + "/io.github.parlorcade.webos", APPS + "/com.retroarch.webos"
RA, BASE, HOOK = RAPP + "/.config/retroarch", "/var/lib/parlorcade", "/var/lib/webosbrew/init.d/60-parlorcade"
LOG = "/var/lib/webosbrew/parlorcade-boot.log"
JAIL, DRIVE = "/var/palm/jail/com.retroarch.webos/tmp", "/tmp/usb/sda/sda1"
calls = []


def sh(cmd):
    return subprocess.run(cmd, shell=True, check=True, capture_output=True, text=True).stdout


def put(path, text="", mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text if isinstance(text, bytes) else text.encode())
    os.chmod(path, mode)


def read(path):
    with open(path) as f:
        return f.read()


def ok(cond, text):
    if not cond:
        print(f"{WHAT}: FAILED: {text}\n--- service.log\n" + (read(BASE + "/service.log") if os.path.exists(BASE + "/service.log") else "gone"), flush=True)
        os._exit(1)


def wait(fn, text, secs=25):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return
        time.sleep(0.25)
    ok(False, "waited for: " + text)


# --- the pretend RomM: one game to install, two BIOS files (one a bundle)
z = io.BytesIO()
with zipfile.ZipFile(z, "w") as f:
    f.writestr("same_cdi/bios/cdimono1.zip", "cdi bios")
FILES = {"gba_bios.bin": b"gba bios", "cdi.zip": z.getvalue(), "own.bin": b"own bios"}
ROM = {"id": 7, "name": "Game", "fs_name": "Game.gba", "platform_slug": "gba", "platform_id": 1, "platform_display_name": "Game Boy Advance",
       "platform_fs_slug": "gba", "fs_size_bytes": 8, "files": [{"id": 70, "file_name": "Game.gba", "full_path": "roms/gba/Game.gba",
       "file_path": "roms/gba", "file_size_bytes": 8, "size": 8}]}
queue = [{"id": 1, "rom_id": 7}]


class RomM(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def any(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        p = self.path.split("?")[0]
        calls.append(self.command + " " + p)
        out, code = {}, 200
        if p.endswith("/installs/claim"):
            out = queue[:]
            queue.clear()
        elif p == "/api/roms/7":
            out = ROM
        elif p == "/api/firmware":
            out = [{"id": i, "file_name": n, "file_size_bytes": len(b)} for i, (n, b) in enumerate(FILES.items())]
        elif p.startswith("/api/firmware/"):
            out = FILES[p.rsplit("/", 1)[1]]
        elif "/content/" in p:
            out = b"rom data"
        elif self.command == "DELETE" and p == "/api/devices/dev1":
            code = 204
        body = out if isinstance(out, bytes) else json.dumps(out).encode()
        self.send_response(code)
        if code != 204:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if code != 204:
            self.wfile.write(body)
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = any


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 9000), RomM)
threading.Thread(target=srv.serve_forever, daemon=True).start()

# --- the TV
put("/lib/ld-linux.so.3")
put("/usr/bin/luna-send", '#!/bin/sh\necho "$@" >> /tmp/luna\necho \'{"returnValue":true,"running":[]}\'\n', 0o755)
put("/usr/sbin/ls-control", '#!/bin/sh\necho "$1" >> /tmp/scans\n', 0o755)
LUNA = "/var/luna-service2-dev"
put(LUNA + "/manifests.d/other.app.json", "{}")
for d in ("client-permissions", "manifests", "roles"):  # the screensaver helper of 2026.12.13 and before
    put(f"{LUNA}/{d}.d/io.github.parlorcade.saver.json", "{}")
put("/dev/testdrive")  # a memory disk under a drive's name
os.makedirs("/dev/disk/by-uuid", exist_ok=True)
os.symlink("/dev/testdrive", "/dev/disk/by-uuid/TEST")
os.makedirs(DRIVE)
sh(f"mount -t tmpfs /dev/testdrive {DRIVE}")
os.makedirs(JAIL)
sh(f"mount -t tmpfs tmpfs {JAIL}")
THEIRS = JAIL + "/usb/sdb/sdb1"  # another drive, that the owner put in the jail
os.makedirs(THEIRS)
sh(f"mount -t tmpfs tmpfs {THEIRS}")
put(THEIRS + "/theirs.txt", "theirs")
if WHAT == "full":  # the partition with RetroArch on it has less than the headroom left
    os.makedirs("/media/developer")
    sh("mount -t tmpfs -o size=20m tmpfs /media/developer")
put("/media/developer/apps/usr/palm/services/org.webosbrew.hbchannel.service/elevate-service", '#!/bin/sh\necho "$1" >> /tmp/elevated\n', 0o755)
ELF = b"\x7fELF the real RetroArch"
put(RAPP + "/retroarch", ELF, 0o755)
if WHAT == "again":
    os.rename(RAPP + "/retroarch", RAPP + "/retroarch.bin")
    put(RAPP + "/retroarch", "#!/bin/sh\n# Copyright (C) 2026 Parlorcade contributors\n", 0o755)
    put(RAPP + "/.config/parlorcade-undo", "x")
elif WHAT == "delete":  # and one that RetroArch was updated over
    put(RAPP + "/retroarch.bin", ELF + b" of before", 0o755)
    put(RAPP + "/.config/parlorcade-undo", "x")
put(RAPP + "/appinfo.json", '{"version": "1.22.2"}')
CFG = 'webdav_url = "http://nas/dav"\nquit_on_close_content = "0"\ncheevos_enable = "true"\ncheevos_username = "before"\nvideo_vsync = "true"\n'
if WHAT == "keep":
    CFG = None  # RetroArch was never opened
elif WHAT == "again":
    put(RA + "/retroarch.cfg", 'webdav_url = "http://127.0.0.1:8765/api/sync/retroarch/"\nquit_on_close_content = "2"\n'
        'cheevos_enable = "true"\ncheevos_username = "player"\ncheevos_token = "ratok"\nvideo_vsync = "true"\n')
    CFG = 'video_vsync = "true"\n'
else:
    if WHAT == "setup":  # some of the owner's settings are the ones we would choose
        CFG += 'cloud_sync_enable = "true"\ncloud_sync_driver = "webdav"\n'
    put(RA + "/retroarch.cfg", CFG)
os.makedirs(RA, exist_ok=True)
TRAP = "/etc/trap"  # a link a rogue emulator left where the service writes: root must not follow it
put(TRAP, "untouched")
if CFG:
    os.chown(RA + "/retroarch.cfg", 6266, 6266)
MINE = "/media/developer/my-cores"
if WHAT == "setup":
    os.makedirs(MINE)
    os.chmod(MINE, 0o777)
    os.symlink(MINE, RA + "/cores")
put(RA + "/cores/own_libretro.so", "RetroArch's own")
put(RA + "/system/own.bin", b"own bios")
put(RA + "/saves/Game.srm", "precious")
put(RA + "/playlists/Mine.lpl", json.dumps({"items": [{"path": "/mine/a.gba", "label": "Mine"}]}))
put(DRIVE + "/holiday.jpg", "photo")


def uninstall_app():
    os.rename(APP, APP + ".gone")  # at once: the service may be writing key.js in it
    shutil.rmtree(APP + ".gone")


def install_app():
    shutil.copytree("/src/app", APP, dirs_exist_ok=True)
    shutil.copytree("/src/service", APP + "/service", dirs_exist_ok=True)
    put(APP + "/service/VERSION", "2026.12.9\n")
    put(APP + "/service/APP_ID", "io.github.parlorcade.webos\n")
    # As lgservice/service.js does it: run.sh when install.sh says "start".
    p = subprocess.Popen(["sh", APP + "/service/install.sh"], stdout=subprocess.PIPE, text=True)
    out = ""
    for line in p.stdout:
        out += line
        if line == "start\n":
            run_service()
    ok(p.wait() == 0 and out.strip().endswith("ok 2026.12.9"), "install: " + out)


def run_service():
    r, w = os.pipe()  # like the connection to webOS's bus that lgservice/ has open
    subprocess.Popen(["sh", APP + "/service/run.sh"], start_new_session=True, pass_fds=(w,))
    os.close(w)
    ok(select.select([r], [], [], 15)[0] and os.read(r, 1) == b"", "the service to let go of what it inherited")
    os.close(r)


def as_before():
    return sorted(read(RA + "/retroarch.cfg").splitlines()) == sorted(CFG.splitlines())


def alive():
    try:
        pid = read(BASE + "/service.lock").strip()
        return "parlorcade.py" in read(f"/proc/{pid}/cmdline")
    except OSError:
        return False


def call(path, body=None):
    q = urllib.request.Request("http://127.0.0.1:8765/app" + path, data=json.dumps(body).encode() if body is not None else None,
                               headers={"X-Parlorcade-Key": read(BASE + "/app.key").strip(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(q, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


os.environ.update(PARLORCADE_POLL="2", PARLORCADE_GONE_AFTER="8")
os.makedirs(BASE)
put(BASE + "/parlorcade-saver", "python", 0o755)
put(BASE + "/config.json", json.dumps({"server": "http://127.0.0.1:9000", "setup_done": WHAT != "setup", "storage_uuid": "TEST"}))
os.makedirs(APPS + "/org.webosbrew.hbchannel")
put(BASE + "/state.json", json.dumps({"access_token": "tok", "device_id": "dev1", "server": "http://127.0.0.1:9000"}), 0o600)
put(BASE + "/cheevos.json", json.dumps({"username": "player", "token": "ratok"}), 0o600)
put(BASE + "/ha-webhook.url", "http://127.0.0.1:9000/hook")
if WHAT == "keep":  # an earlier build put a copy there
    put(HOOK, "#!/bin/sh\n", 0o755)
os.symlink(TRAP, RA + "/system/gba_bios.bin.part")
os.symlink(TRAP, RA + "/playlists/Nintendo - Game Boy Advance.lpl.tmp")
os.symlink(TRAP, RAPP + "/retroarch.tmp")
os.chmod(RAPP, 0o777)
if WHAT == "new":  # no settings folder, and no jail to say who RetroArch is
    shutil.rmtree(RAPP + "/.config")
else:
    os.chown(os.path.dirname(JAIL), 6266, 5000)
    if WHAT == "delete":  # setup made its folder before RetroArch did; webOS opened it up since
        sh(f"chown -h -R 0:0 {RAPP}/.config; chmod -R 777 {RAPP}/.config")
    else:
        sh(f"chown -h -R 6266:6266 {RAPP}/.config")
install_app()
ok(os.readlink(HOOK) == APP + "/service/60-parlorcade" and os.access(HOOK, os.X_OK), "the boot script is a link into the app")
ok(os.listdir(os.path.dirname(HOOK)) == ["60-parlorcade"], "and nothing else is with it")
sh(HOOK)
wait(lambda: "returnValue" in read(LOG), "the boot script to call the service, and say so")
ok(read("/tmp/elevated").split() == ["io.github.parlorcade.webos.service"]
   and "luna://io.github.parlorcade.webos.service/start" in read("/tmp/luna"), "ours, with root")
GAME = DRIVE + "/parlorcade/roms/gba/Game.gba"
if WHAT == "setup":
    def untouched():
        with open(RAPP + "/retroarch", "rb") as f:
            return (f.read() == ELF and read(RA + "/retroarch.cfg") == CFG and not os.path.exists(RAPP + "/retroarch.bin")
                    and not os.path.ismount("/var/palm/jail/com.retroarch.webos" + DRIVE + "/parlorcade"))
    time.sleep(8)
    ok(alive() and untouched() and queue and not [f for _, _, fs in os.walk(LUNA) for f in fs if "parlorcade" in f],
       "nothing outside the service's folder changes before RetroArch is connected")
    ok(call("/setup")[1]["retroarch"]["connected"] is False, "and the app can tell")

    def gone():
        uninstall_app()
        wait(lambda: not alive() and not os.path.lexists(HOOK), "the service to notice the app is gone", 40)
    gone()  # uninstalled without ever connecting
    ok(untouched() and os.readlink(RA + "/cores") == MINE, "what was never changed isn't put back: " + read(RA + "/retroarch.cfg"))
    install_app()
    call("/setup/retroarch", {})
    wait(lambda: not untouched() and "parlorcade" in read(RA + "/retroarch.cfg"), "RetroArch to be connected")
    wait(lambda: os.path.exists(GAME), "and games to install")
    ok(os.readlink(RA + "/cores") == MINE, "a folder the owner linked elsewhere stays that way")
    gone()  # and connected
    ok(untouched() and os.readlink(RA + "/cores") == MINE, "all as it was: " + read(RA + "/retroarch.cfg"))
    ok(read(MINE + "/own_libretro.so") == "RetroArch's own", "with what was in it")
    print("setup: ok", flush=True)
    os._exit(0)
wait(lambda: os.path.exists(RA + "/system/same_cdi/bios/cdimono1.zip") and os.path.exists(BASE + "/installed.json"), "the game to install")
if WHAT == "new":
    wait(lambda: "written for its first start" in read(BASE + "/service.log"), "RetroArch's settings, before it was opened")
    tries = f"""import os
os.setgid(5000); os.setuid(6266)
for p in ({RA + "/retroarch.cfg"!r}, {RA + "/system/gba_bios.bin"!r}):
    open(p, "a").close()
for d in ({RA!r}, {RA + "/system"!r}, {RA + "/playlists"!r}, {RA + "/cores"!r}):
    os.makedirs(d, exist_ok=True); open(d + "/x", "w").close(); os.remove(d + "/x")"""
    r = subprocess.run([sys.executable, "-c", tries], capture_output=True, text=True)
    ok(r.returncode == 0, "RetroArch can use everything made before its first start: " + r.stderr)
    ok(not [p for p, _, _ in os.walk(BASE) if p != BASE and os.stat(p).st_mode & 0o002], "the service's own folder isn't opened up")
    # The TV restarts: in developer mode webOS makes all of /media/developer writable by everyone.
    STARTER = APPS.replace("applications", "services/") + os.path.basename(APP) + ".service"
    shutil.copytree("/src/lgservice", STARTER)
    os.kill(int(read(BASE + "/service.lock")), 9)
    wait(lambda: not alive(), "the service to stop")
    sh(f"chown -R 1001:1001 {STARTER}; chmod -R 777 /media/developer")
    run_service()
    left = lambda: sh(f"find {APP} {STARTER} ! -user 0 -o -perm -002").split()
    wait(lambda: not left(), "the app's and the starter's folders to be root's alone again")
    print("new: ok", flush=True)
    os._exit(0)
wait(lambda: os.path.ismount("/var/palm/jail/com.retroarch.webos" + DRIVE + "/parlorcade"), "the drive in the jail")
ok(os.listdir("/var/palm/jail/com.retroarch.webos" + DRIVE) == ["parlorcade"], "and nothing else that's on it")
os.makedirs("/tmp/unplugged", exist_ok=True)
sh(f"mount --move {DRIVE} /tmp/unplugged")
wait(lambda: "/var/palm/jail/com.retroarch.webos" + DRIVE not in read("/proc/mounts"), "an unplugged drive to be let go")
ok(read(THEIRS + "/theirs.txt") == "theirs", "another one stays")
sh(f"mount --move /tmp/unplugged {DRIVE}")
wait(lambda: os.path.ismount("/var/palm/jail/com.retroarch.webos" + DRIVE + "/parlorcade"), "the drive to come back")
ok(os.path.exists(GAME), "the game is on the drive")
ok(read(TRAP) == "untouched", "links left where the service writes lead nowhere")
for p in (GAME, os.path.dirname(GAME), RA + "/system/gba_bios.bin", RA + "/playlists/Nintendo - Game Boy Advance.lpl"):
    ok(os.stat(p).st_uid == 6266, f"written with RetroArch's rights, not root's: {p}")
ok("cheevos_token = \"ratok\"" in read(RA + "/retroarch.cfg"), "RetroArch got its settings")
ok(os.stat(RA + "/retroarch.cfg").st_uid == 6266, "as its own file")
with open(RAPP + "/retroarch", "rb") as f:
    ok(f.read() == ELF and sorted(os.listdir(RAPP)) == [".config", "appinfo.json", "retroarch", "retroarch.tmp"], f"its program is its own: {os.listdir(RAPP)}")
ok(not os.path.exists(RAPP + "/.config/parlorcade-undo"), "nothing is left of the older launcher")
found = lambda: sorted(os.path.join(d, f) for d, _, fs in os.walk(LUNA) for f in fs if "parlorcade" in f)
ok(found() == [] and read("/tmp/scans").split() == ["scan-services"], f"the older versions' screensaver permission is gone: {found()}")
ok(not os.path.exists(BASE + "/parlorcade-saver"), "and so is the helper")
added = json.loads(read(BASE + "/added.json"))
ok(sorted(added["bios"]) == ["cdi.zip", "gba_bios.bin", "same_cdi/bios/cdimono1.zip"], f"BIOS record without own.bin: {added}")
# The game's emulator is downloaded for real; without internet, stand one in.
CORE = RA + "/cores/mgba_libretro.so"
for _ in range(60):
    if os.path.exists(CORE) or "core mgba_libretro.so:" in read(BASE + "/service.log"):
        break
    time.sleep(1)
if not os.path.exists(CORE):
    put(CORE, "core")
    code = f"import sys; sys.path.insert(0, {BASE!r}); from parts import common, firmware; firmware.note_added('cores', 'mgba_libretro.so', common.mark({CORE!r}), {CORE!r})"
    subprocess.run([sys.executable, "-c", code], check=True)
ok(list(json.loads(read(BASE + "/added.json"))["cores"]) == ["mgba_libretro.so"], "the emulator is recorded")
if WHAT != "again":
    if WHAT == "full":  # as if the TV filled up after they were moved to the drive
        for n in ("cores", "system", "thumbnails"):
            os.makedirs(f"{RA}/{n}", exist_ok=True)
            shutil.move(f"{RA}/{n}", f"{DRIVE}/parlorcade/{n}")
            os.symlink(f"{DRIVE}/parlorcade/{n}", f"{RA}/{n}")
        c = json.loads(read(BASE + "/config.json"))
        put(BASE + "/config.json", json.dumps(dict(c, tools_on_drive=True)))
    else:
        code = f"import sys; sys.path.insert(0, {BASE!r}); from parts import drives; drives.move_tools(True)"
        subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)
    ok(os.path.islink(RA + "/cores") and os.path.islink(RA + "/thumbnails")
       and os.path.exists(DRIVE + "/parlorcade/cores/mgba_libretro.so"), "tools on the drive")

if WHAT == "keep":  # an update brings the whole set of the service's files, and takes old ones away
    put(BASE + "/parts/gone.py", "raise SystemExit")
    put(BASE + "/parts/common.py", "half a file")
    install_app()
    here = sorted(f for f in os.listdir(BASE + "/parts") if f.endswith(".py"))
    ok(here == sorted(f for f in os.listdir("/src/service/parts") if f.endswith(".py")), f"exactly the new files: {here}")
    wait(alive, "the service to start again")
    ok(not os.path.exists(BASE + "/parts.new") and not os.path.exists(BASE + "/parts.old"), "running, nothing in between left")
    pid = read(BASE + "/service.lock").strip()
    put(BASE + "/.install.lock/pid", "999999")  # left by an installer the power cut off
    install_app()
    ok(read(BASE + "/service.lock").strip() == pid, "the same version again changes nothing")
    os.kill(int(pid), 15)  # the power goes halfway through an update
    wait(lambda: not alive(), "the service to stop")
    os.rename(BASE + "/parts", BASE + "/parts.old")
    run_service()
    wait(alive, "the next start to put the old files back")
    ok("unfinished update" in read(BASE + "/service.log"), "and to say so")
    time.sleep(2)
    # The service is cut off while a game is being started.
    over = "/var/palm/jail/com.retroarch.webos" + RAPP + "/retroarch"
    put(over, "RetroArch")
    put(BASE + "/start-game.sh", "#!/bin/sh\n")
    sh(f"mount --bind {BASE}/start-game.sh {over}")
    os.kill(int(read(BASE + "/service.lock")), 9)
    wait(lambda: not alive(), "the service to stop")
    run_service()
    wait(lambda: read(over) == "RetroArch", "the next start to uncover RetroArch's program")

if WHAT == "restarted":
    uninstall_app()
    wait(as_before, "RetroArch's settings to be put back at once", 4)
    os.kill(int(read(BASE + "/service.lock")), 9)  # webOS gives no warning
    sh(f"umount /var/palm/jail/com.retroarch.webos{DRIVE}/parlorcade; umount /var/palm/jail/com.retroarch.webos{DRIVE}")
    ok(not os.path.exists(HOOK), "nothing starts with the TV")
    with open(RAPP + "/retroarch", "rb") as f:
        ok(f.read() == ELF, "RetroArch opens as it always did")
    put(RA + "/retroarch.cfg", read(RA + "/retroarch.cfg").replace('video_vsync = "true"', 'video_vsync = "false"'))
    CFG = CFG.replace('video_vsync = "true"', 'video_vsync = "false"')
    install_app()  # and installed again, it can still put the settings back: the rest is as in "keep"
    wait(lambda: os.path.ismount("/var/palm/jail/com.retroarch.webos" + DRIVE + "/parlorcade"), "a reinstall to pick up again")
for p in ("client-permissions.d/%s.root.json", "api-permissions.d/%s.api.public.json", "api-permissions.d/%s.api.lunabus.query.json"):
    put(f"{LUNA}/{p % 'io.github.parlorcade.webos.service'}", "{}")  # left by the Homebrew Channel
if WHAT == "uninstalled":
    synced = RA + "/downloads/manifest.local"
    put(synced, "[]")
    sh(f"chown -R 6266:6266 {RA}/downloads")
    ours = read(RA + "/retroarch.cfg")
    uninstall_app()
    wait(as_before, "RetroArch's settings to be put back at once", 4)
    install_app()  # an update: away for a moment
    wait(lambda: sorted(read(RA + "/retroarch.cfg").splitlines()) == sorted(ours.splitlines()), "an update to keep our settings", 5)
    time.sleep(9)
    ok(alive() and os.path.exists(HOOK), "an update isn't an uninstall")
    ok(os.path.exists(synced) and not os.path.exists(BASE + "/put-back.json"), "RetroArch's record of what it synced stays")
    shutil.copy("/bin/sleep", "/tmp/retroarch")
    fake = subprocess.Popen(["/tmp/retroarch", "600"])
    uninstall_app()
    ok(os.path.islink(HOOK) and not os.path.exists(HOOK), "without the app nothing starts with the TV, at once")
    wait(as_before, "the settings to be put back with RetroArch open too", 10)
    time.sleep(9)
    ok(alive(), "the rest to wait until it's closed")
    put(RA + "/retroarch.cfg", ours)  # as RetroArch does when it closes
    os.chown(RA + "/retroarch.cfg", 6266, 6266)
    fake.kill()
    fake.wait()
    wait(as_before, "and again after RetroArch wrote ours")
else:
    s, r = call("/removal")
    ok(s == 200 and r["games"] == {"count": 1, "size": 8} and r["bios"]["count"] == 3 and r["cores"]["count"] == 1, f"what's here: {r}")
    fake = subprocess.Popen(["cp", "/bin/sleep", "/tmp/retroarch"]) and time.sleep(0.5) or subprocess.Popen(["/tmp/retroarch", "60"])
    time.sleep(0.5)
    s, r = call("/removal", {"games": True})
    ok(s == 409 and "Close RetroArch" in r["error"], f"refused with RetroArch open: {s} {r}")
    fake.kill()
    fake.wait()
    every = WHAT in ("delete", "again")
    s, r = call("/removal", {"games": every, "bios": every, "cores": every})
    ok(s == 200, f"started: {r}")
    last = {}

    def finished():
        global last
        last = call("/removal")[1]["job"]
        return last["finished"]
    wait(finished, "the removal to finish")
    if WHAT == "full":
        ok(len(last["notes"]) == 1 and "there isn't room" in last["notes"][0], f"says what stayed on the drive: {last}")
    else:
        ok(last["notes"] == [], f"no complaints: {last}")
wait(lambda: not alive() and not subprocess.run("pgrep -f parlorcade.py.serve || ps ax 2>/dev/null | grep '[p]arlorcade.py serve'",
                                               shell=True, capture_output=True).stdout, "the service to stop")

# --- what must be true afterward, however it was removed
ok(not os.path.lexists(HOOK) and not os.path.exists(LOG), "nothing starts with the TV, and no dead link or log is left")
ok(found() == [] and os.path.exists(LUNA + "/manifests.d/other.app.json"), "no permission of ours is left, other apps' are")
with open(RAPP + "/retroarch", "rb") as f:
    ok(f.read() == ELF, "RetroArch's program is its own")
ok(not os.path.exists(RAPP + "/retroarch.bin"), "and there's no other")
if CFG:
    ok(sorted(read(RA + "/retroarch.cfg").splitlines()) == sorted(CFG.splitlines()), "RetroArch's settings are as before: " + read(RA + "/retroarch.cfg"))
    ok(os.stat(RA + "/retroarch.cfg").st_uid == 6266, "and still its own file")
else:
    ok(not os.path.exists(RA + "/retroarch.cfg"), "no settings file, as before")
ok(not os.path.ismount("/var/palm/jail/com.retroarch.webos" + DRIVE + "/parlorcade"), "the drive is let go")
ok("/var/palm/jail/com.retroarch.webos" + DRIVE not in read("/proc/mounts"), "nothing of it is left")
ok(read(THEIRS + "/theirs.txt") == "theirs", "a mount that isn't ours stays")
ok(read(RA + "/saves/Game.srm") == "precious", "saves stay")
ok(read(DRIVE + "/holiday.jpg") == "photo", "other files on the drive stay")
ok(os.path.exists(RA + "/playlists/Mine.lpl"), "other playlists stay")
for n in ("cores", "system", "thumbnails"):
    there = os.path.isdir(f"{RA}/{n}") or (n == "thumbnails" and WHAT == "again")  # the game has none
    ok(there and not os.path.islink(f"{RA}/{n}"), f"{n}/ is a real folder")
home = DRIVE + "/parlorcade" if WHAT == "full" else RA
ok(os.path.exists(home + "/cores/own_libretro.so") and os.path.exists(home + "/system/own.bin"), "RetroArch's own emulator and BIOS stay")
left = sorted(os.path.relpath(os.path.join(d, f), BASE) for d, _, fs in os.walk(BASE) for f in fs)
gone = "DELETE /api/devices/dev1" in calls
if WHAT in ("delete", "again"):
    ok(not os.path.exists(DRIVE + "/parlorcade"), "nothing of ours on the drive: " + sh(f"find {DRIVE}/parlorcade || true"))
    ok(os.listdir(RA + "/cores") == ["own_libretro.so"] and os.listdir(RA + "/system") == ["own.bin"], "only RetroArch's own are left")
    ok(os.listdir(RA + "/playlists") == ["Mine.lpl"], f"our playlist is gone: {os.listdir(RA + '/playlists')}")
    ok(not os.path.exists(BASE) and gone, f"signed out, folder gone: {left}")
else:
    ok(os.path.exists(GAME), "the game stays")
    ok(os.path.exists(home + "/cores/mgba_libretro.so") and os.path.exists(home + "/system/same_cdi/bios/cdimono1.zip"), "emulators and BIOS stay")
    if WHAT == "uninstalled":
        ok("state.json" in left and not gone, "still paired, for a reinstall")
        install_app()
        wait(lambda: "webdav_url = \"http://127.0.0.1" in read(RA + "/retroarch.cfg"), "a reinstall to pick up again")
        ok(alive() and os.path.exists(HOOK), "running again")
        wait(lambda: "tools_go_back" not in read(BASE + "/config.json"), "emulators to go back to the drive")
        ok(all(os.readlink(f"{RA}/{n}") == f"{DRIVE}/parlorcade/{n}" for n in ("cores", "system", "thumbnails"))
           and os.path.exists(RA + "/cores/mgba_libretro.so") and os.path.exists(RA + "/system/own.bin"), "all of them")
    else:
        ok(left == ["added.json", "installed.json"] and gone, f"signed out, only the lists stay: {left}")
print(f"{WHAT}: ok", flush=True)
os._exit(0)
