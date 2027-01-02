# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""What every part uses: paths and settings, the log, secrets, safe file names,
the request to RomM, and the locks.

The parts call each other by file name (`drives.storage_root()`), so it's
always clear where something lives. This one uses none of the others."""
import contextlib, hashlib, json, os, stat, sys, threading, time
import urllib.error, urllib.parse, urllib.request

DEFAULT_NAME = "LG TV"  # when webOS doesn't say what the TV is called
MIN_ROMM = (5, 5)       # device pairing, remote installs and the sync API
# The service's own folder: root-only, outside /media/developer (which LG's
# developer layout leaves writable by every user).
BASE = os.environ.get("PARLORCADE_HOME", "/var/lib/parlorcade")

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # parlorcade.py's folder
SCRIPT = os.path.join(HERE, "parlorcade.py")


def _build_file(name, default):
    """VERSION and APP_ID, written by the package build next to the script
    (install.sh copies them along with it)."""
    try:
        with open(os.path.join(HERE, name)) as f:
            return f.read().strip() or default
    except OSError:
        return default


VERSION = _build_file("VERSION", "dev")
APP_ID = os.environ.get("PARLORCADE_APP_ID") or _build_file("APP_ID", "io.github.parlorcade.webos")
UA = f"parlorcade/{VERSION}"
# Preview: serve only the app API (setup screens), for testing next to a live
# service. No claiming, no healing, no RetroArch changes, no downloads.
PREVIEW = os.environ.get("PARLORCADE_PREVIEW") == "1"
STATE = os.path.join(BASE, "state.json")


def write_private(path, text, mode=0o600):
    """Write a secret file: created 0600 (never briefly world-readable), then
    swapped in whole. Never through a link someone left in its place."""
    tmp = path + ".tmp"
    try:
        os.remove(tmp)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
        if mode != 0o600:
            os.fchmod(fd, mode)
        f.flush()
        os.fsync(fd)  # or a power cut could leave the new name on an empty file
    os.replace(tmp, path)


_damaged = {}  # path -> what was found there and how copying it went, so each is said once


def load_notes(path, ok=lambda d: True, keep=True, damaged=None):
    """A JSON object the service keeps for itself, for whatever can't be made
    again. {} if there's none yet. If it can't be read, that's an error: what's
    saved next would replace it. If it's damaged, or not `ok`, it's copied to
    <name>.damaged (keep=False: not worth it) and `damaged` returned, or {}."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return {}
    try:
        d = json.loads(raw)
        if isinstance(d, dict) and ok(d):
            return d
    except (ValueError, TypeError, AttributeError, KeyError):
        pass
    name, before = os.path.relpath(path, BASE), _damaged.get(path)
    if before not in ((raw, ""), (raw, f"; the old one is {name}.damaged")):  # a copy that failed is tried again
        how = ""
        if keep and raw:
            try:
                write_private(path + ".damaged", raw.decode("utf-8", "replace"))
                how = f"; the old one is {name}.damaged"
            except OSError as e:
                how = f"; the old one couldn't be kept: {e}"
        _damaged[path] = raw, how
        if before != (raw, how):
            log(f"{name} was damaged and starts anew{how}")
    return {} if damaged is None else damaged


def save_notes(path, d):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_private(path, json.dumps(d, indent=1))


def dicts(*names):
    """For load_notes: these, where present, are objects of objects."""
    return lambda d: all(isinstance(v, dict) for n in names for v in [d.get(n, {}), *d.get(n, {}).values()])


def secret(name):
    """A random secret kept in BASE/<name> (0600), made on first use: app.key for
    the TV app, relay.key for RetroArch's Cloud Sync."""
    import secrets
    path = os.path.join(BASE, name)
    try:
        with open(path) as f:
            v = f.read().strip()
        if len(v) >= 32:
            return v
    except OSError:
        pass
    v = secrets.token_urlsafe(32)
    os.makedirs(BASE, exist_ok=True)
    write_private(path, v)
    return v


# Games kept on the TV itself (no drive chosen): RetroArch's jail must read
# them, so they live under /media/developer, apart from the service.
ROMS = os.environ.get("PARLORCADE_GAMES", "/media/developer/parlorcade/roms")
RA = "/media/developer/apps/usr/palm/applications/com.retroarch.webos/.config/retroarch"
PLAYLISTS = os.path.join(RA, "playlists")
SCOPES = ["me.read", "roms.read", "platforms.read", "assets.read", "assets.write",
          "devices.read", "devices.write", "firmware.read", "collections.read",
          "roms.user.write"]  # now-playing heartbeats (and play sessions)
LOCK = threading.RLock()     # installs, removal and the app API share installed.json; every list waits for it, so be brief
INSTALLING = threading.RLock()  # held through a whole install, downloads too: the server can't be switched. Take it before LOCK
WAKE = threading.Event()     # set by the app to claim a just-queued install at once
PROGRESS = {}                # current download, for the app: rom_id, done, total
ENDED = []                   # the last installs and how they went, for the app: RomM only lists the unfinished ones

CONFIG = os.path.join(BASE, "config.json")
LAST_ROOTS = os.path.join(BASE, "storage.json")  # storage -> the games folder it had last


def load_config():
    return load_notes(CONFIG)


def save_config(cfg):
    save_notes(CONFIG, cfg)


def took_over():
    """Has the owner let Parlorcade set RetroArch up? If not, nothing in it is
    ours to undo, even where it looks like something we would have done."""
    cfg = load_config()
    return bool(cfg.get("retroarch_connected") or cfg.get("setup_done"))


def connected():
    """May the service change RetroArch? Not before its owner said so in setup,
    and not while the app is gone: it may be uninstalled."""
    return took_over() and os.path.isdir(app_dir())


def preset_server():
    """config.json's server; else ROMM_URL's, for the demo (tools/demo/tv.py)."""
    cfg = load_config()
    if not cfg.get("server"):
        url = os.environ.get("ROMM_URL")
        if url and not PREVIEW:
            cfg["server"] = url.rstrip("/")
            save_config(cfg)
        return (url or "").rstrip("/")
    return cfg["server"].rstrip("/")


# The RomM server and this TV's name come from config.json, set up in the app.
SERVER = preset_server()
_SYSTEM_NAME = []


def system_name():
    """The name the TV has in webOS settings (General > Devices > TV Name)."""
    if not _SYSTEM_NAME:
        name = None
        try:
            import subprocess
            out = subprocess.run(
                ["luna-send", "-n", "1", "luna://com.webos.settingsservice/getSystemSettings",
                 '{"category":"network","keys":["deviceName"]}'],
                capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout
            name = json.loads(out).get("settings", {}).get("deviceName")
        except Exception:
            pass
        _SYSTEM_NAME.append(" ".join(str(name or "").split())[:40] or DEFAULT_NAME)
    return _SYSTEM_NAME[0]


@contextlib.contextmanager
def as_retroarch(folder=None):
    """Work on files with RetroArch's rights instead of root's, for this thread.

    Its folder, the games and the drive are open to other programs on the TV,
    emulators included. As root, a link one of them left where the service is
    about to write would send the write anywhere on the TV; this way it gets
    nobody further than RetroArch itself. New files are RetroArch's own, so it
    can change them. The service's own folder can't be read in here.

    Until RetroArch is first opened nobody knows which user it will get. Files
    made before then belong to no one and are open to all, as webOS makes
    everything in an app's folder anyway each time the TV starts.

    folder: stay root if RetroArch can't write there, as then nor can they."""
    if os.geteuid() != 0:  # tests, and the demo
        yield
        return
    owner = retroarch_owner()
    want_uid, want_gid = owner or (NOBODY, os.stat(APP).st_gid)
    make_ra_folder(owner)
    if folder:
        f = os.stat(folder)
        if not (f.st_mode & 0o002 or (f.st_mode & 0o020 and f.st_gid == want_gid) or f.st_uid == want_uid):
            yield
            return
    import ctypes
    libc = ctypes.CDLL(None)
    # The mask is the whole service's, but what it keeps private is written by
    # write_private, which gives the mode itself.
    mask = None if owner else os.umask(0)
    gid, uid = libc.setfsgid(want_gid), libc.setfsuid(want_uid)  # each gives back the one before
    try:
        if libc.setfsuid(-1) != want_uid:
            raise RuntimeError("can't take on RetroArch's rights")
        yield
    finally:
        libc.setfsuid(uid)
        libc.setfsgid(gid)
        if mask is not None:
            os.umask(mask)


NOBODY = 65534
RA_JAIL = "/var/palm/jail/com.retroarch.webos"


def retroarch_owner():
    """(user, group) RetroArch runs as, or None if it was never opened. webOS
    gives its jail to that user, in a folder only root can change. RetroArch's
    own folder says it too, unless something else made that first."""
    if not os.path.isdir(APP):
        raise RuntimeError("RetroArch isn't installed yet: open Parlorcade to set it up")
    for path in (RA_JAIL, RA):
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if st.st_uid not in (0, NOBODY):
            return st.st_uid, os.stat(APP).st_gid if path == RA_JAIL else st.st_gid
    return None


def make_ra_folder(owner):
    """RetroArch makes its settings folder when it's first opened; setup needs it before."""
    if os.path.isdir(RA):
        return
    at = os.open(APP, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for name in os.path.relpath(RA, APP).split(os.sep):
            try:
                os.mkdir(name, dir_fd=at)
                made = True
            except FileExistsError:
                made = False
            up, at = at, os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=at)  # a link there: refused
            os.close(up)
            if made:
                os.fchmod(at, 0o755 if owner else 0o777)
                if owner:
                    os.fchown(at, *owner)
    finally:
        os.close(at)


def shared_folder(path):
    """Make a folder for RetroArch where only root may (the top of a drive)."""
    if os.path.isdir(path):
        return
    os.mkdir(path, 0o755)
    try:
        owner = retroarch_owner()
        if owner:
            os.chown(path, *owner, follow_symlinks=False)
        else:
            os.chmod(path, 0o777)
    except (OSError, RuntimeError):
        pass  # exFAT and NTFS have no owners


def fresh(path, mode="w"):
    """Open a new file for writing, in place of whatever has its name."""
    if os.path.lexists(path):
        os.remove(path)
    return open(path, mode.replace("w", "x"))


def write_playlist_file(path, pl):
    """Replace a RetroArch playlist whole, so a power cut can't leave half of one.
    It keeps its date: a newer history means RetroArch opened a game (playing_rom)."""
    tmp = path + ".tmp"
    at = os.stat(path).st_mtime_ns if os.path.exists(path) else None
    with as_retroarch():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with fresh(tmp) as f:
            json.dump(pl, f, indent=2)
        if at is not None:
            os.utime(tmp, ns=(at, at))
        os.replace(tmp, path)


def save_to(resp, path, limit, size=None, progress=None):
    """Save an answer to path a piece at a time, and give back its mark().
    Raises, and leaves nothing behind, unless it's `size` bytes long (or what
    the server said it sends). Never more than `limit`, whatever either says."""
    if size is None and str(resp.headers.get("Content-Length") or "").isdigit():
        size = int(resp.headers["Content-Length"])
    if size is not None and size > limit:
        raise ValueError(f"it's too large: {size / 1e6:,.0f} MB, and at most {limit / 1e6:,.0f} MB is allowed")
    done, sha = 0, hashlib.sha256()
    try:
        with fresh(path, "wb") as out:
            while chunk := resp.read(1 << 20):
                done += len(chunk)
                if done > (limit if size is None else size):
                    raise ValueError("it's larger than it should be")
                out.write(chunk)
                sha.update(chunk)
                if progress:
                    progress(len(chunk))
            out.flush()
            os.fsync(out.fileno())  # really on the drive before anything counts on it
        if size is not None and done != size:
            raise ValueError("it was cut off")
        return mark(path, sha.hexdigest())
    except BaseException:
        if os.path.lexists(path):
            os.remove(path)
        raise


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def mark(path, sha=None):
    """What a file Parlorcade put on the TV is known by later, besides its name."""
    return {"size": os.path.getsize(path), "sha256": sha or sha256_of(path)}


def which_mark(path, m, quick=False):
    """The mark the file at path has: m, or m["was"], that of the one it
    replaces (see firmware.note_added). None if it's neither."""
    try:
        st = os.lstat(path)
        fit = [x for x in (m, m.get("was")) if x and x["size"] == st.st_size] if m and stat.S_ISREG(st.st_mode) else []
        if quick and len(fit) == 1:
            return fit[0]
        sha = fit and sha256_of(path)
        return next((x for x in fit if x["sha256"] == sha), None)
    except OSError:
        return None


def is_ours(path, m, quick=False):
    """Is the file at path still the one with mark m? If not, someone put
    another in its place, and that one is theirs: not to be deleted or replaced.

    quick: go by the size, without reading it all. Only for a list on the
    screen or a note of what's there, never before deleting or replacing."""
    return which_mark(path, m, quick) is not None


def stamp(path):
    """Changes whenever the file does; None if it isn't there."""
    try:
        st = os.lstat(path)
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns
    except OSError:
        return None


def safe_name(name):
    """One path component from a name the server sent. NTFS (and exFAT) reject
    <>:"\\|?*, and RomM file names can contain them; "/" would leave the folder,
    and "", "." or ".." would mean another folder, so they become "_"."""
    n = "".join("_" if c in '<>:"\\|?*/' or ord(c) < 32 else c for c in name).rstrip(" .")
    return n if n not in ("", ".", "..") else "_"


def inside(root, *parts):
    """os.path.join(root, *parts), refused unless it stays inside root (after
    following links). Guards every file written from server data."""
    p = os.path.join(root, *parts)
    real_root = os.path.realpath(root)
    if not os.path.realpath(p).startswith(real_root + os.sep):
        raise ValueError(f"refusing a path outside {root}: {p}")
    return p


class Token(str):
    """A device token that knows the server it's for. Work that began before
    the TV was switched to another server ends with the server it began with,
    and no server is ever sent another's token."""
    def __new__(cls, value, server):
        t = super().__new__(cls, value)
        t.server = server
        return t


def load_state():
    """This TV's pairing with the server in use, or {}."""
    server = SERVER
    s = load_notes(STATE, keep=False)
    if not s.get("access_token") or s.get("server") != server:
        return {}
    return dict(s, access_token=Token(s["access_token"], server))


def owner(state):
    """Whose pairing this is, to keep what belongs to one RomM account from
    another. If RomM didn't say, each pairing counts as an account of its own."""
    return state.get("account") or f"device {state.get('device_id')}"


def save_state(s):
    save_notes(STATE, s)


def origin(url):
    u = urllib.parse.urlsplit(url)
    return u.scheme, u.hostname, u.port or {"https": 443, "http": 80}.get(u.scheme)


class _SameServer(urllib.request.HTTPRedirectHandler):
    """Python sends the token along to wherever a redirect points, so only
    follow one to the same server. Any other is an answer like 404 is."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if origin(newurl) != origin(req.full_url):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SameServer)
REFUSED = {"token": None}  # the token RomM last said it doesn't know


def signed_out():
    """RomM no longer takes this TV's token: the device was deleted there, say."""
    t = load_state().get("access_token")
    return bool(t) and t == REFUSED["token"]


def api(method, path, body=None, token=None, raw=False, server=None, timeout=30):
    server = server or getattr(token, "server", None) or SERVER
    if not server:
        raise RuntimeError("no RomM server set up yet: choose one in the app")
    req = urllib.request.Request(server + path, method=method)
    # Cloudflare (error 1010) blocks the default Python-urllib User-Agent.
    req.add_header("User-Agent", UA)
    if body is not None:
        req.data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        resp = _opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if token and e.code == 401:
            REFUSED["token"] = str(token)
        with e:
            return e.code, e.read(1 << 20).decode(errors="replace")
    if token and token == REFUSED["token"]:
        REFUSED["token"] = None
    if raw:
        return resp.status, resp
    with resp:
        data = resp.read()
    return resp.status, (json.loads(data) if data else None)


APP = "/media/developer/apps/usr/palm/applications/com.retroarch.webos"
POLL = int(os.environ.get("PARLORCADE_POLL", "15"))   # under RomM's 90 s presence TTL
TICK = 2
LOG = os.path.join(BASE, "service.log")
LOG_MAX = 1 << 20


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def md5(path):
    """A file's checksum, read in pieces: save states and games can be large."""
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path):
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def rotate_log():
    try:
        if os.path.getsize(LOG) > LOG_MAX:
            os.replace(LOG, LOG + ".1")
            fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
            os.dup2(fd, 1)
            os.dup2(fd, 2)
            os.close(fd)
    except OSError:
        pass


ROM_CACHE = {}  # rom id -> RomM rom, for the On this TV view


def cache_rom(r, token):
    """Keep a RomM record, unless the TV was switched to another server since it was asked for."""
    if getattr(token, "server", SERVER) == SERVER:
        ROM_CACHE[r["id"]] = r


RA_LOG = os.path.join(os.path.dirname(RA), "parlorcade-retroarch.log")  # of the game started last (playing.launch_game)


def python_exe():
    """The Python this runs on. sys.executable is empty when the TV starts the
    service at boot, without a PATH."""
    try:
        return os.readlink("/proc/self/exe")
    except OSError:
        return os.path.realpath(sys.executable)


RETROARCH_APP = "com.retroarch.webos"


def luna(uri, payload):
    import subprocess
    r = subprocess.run(["luna-send", "-n", "1", uri, json.dumps(payload)],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {}


RA_CFG = os.path.join(RA, "retroarch.cfg")
WORK = threading.RLock()  # held by the main loop's work, and by a removal for good

# RetroArch's Cloud Sync (WebDAV) can only send a username and password, and
# RomM's Basic auth wants the account password. This loopback-only relay adds
# the device token instead, so no password lives on the TV. RetroArch's
# webdav_url points at http://127.0.0.1:RELAY_PORT/api/sync/retroarch/; paths
# and PROPFIND hrefs pass through unchanged.
RELAY_PORT = int(os.environ.get("PARLORCADE_RELAY_PORT", "8765"))
RELAY_USER = "parlorcade"
RELAY_URL = f"http://127.0.0.1:{RELAY_PORT}/api/sync/retroarch/"


def app_dir():
    return os.environ.get("PARLORCADE_APP_DIR") or os.path.join(
        "/media/developer/apps/usr/palm/applications", APP_ID)


def starter_dir():
    """Where webOS puts lgservice/ when it installs the app."""
    d = app_dir()
    return os.path.join(os.path.dirname(os.path.dirname(d)), "services", os.path.basename(d) + ".service")
