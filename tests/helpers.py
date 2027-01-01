# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the unit tests share: a home folder and a port of their own for the
service, and two stand-ins to build on. Import this before the service's
parts, which read where they live as they start."""
import contextlib, hashlib, json, os, socket, sys, tempfile, threading, time, unittest
import urllib.request, urllib.error, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.join(HERE, "..", "service")


def read(path):
    with open(path) as f:
        return f.read()


def load(path):
    return json.loads(read(path))


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# PARLORCADE_TEST_LEFT_OUT=1: run everything without the modules LG leaves out
# of its Python, on webOS 8 (the first two) and on webOS 9 and 10 (filecmp).
if os.environ.get("PARLORCADE_TEST_LEFT_OUT") == "1":
    for name in ("html", "socketserver", "filecmp"):
        sys.modules[name] = None

HOME = tempfile.mkdtemp(prefix="parlorcade-test-")
APPS = tempfile.mkdtemp(prefix="parlorcade-app-")
PORT = free_port()
os.environ.update(PARLORCADE_HOME=HOME, PARLORCADE_APP_DIR=APPS, PARLORCADE_PREVIEW="1",
                  PARLORCADE_RELAY_PORT=str(PORT), PARLORCADE_GAMES=os.path.join(HOME, "roms"))
sys.path.insert(0, SERVICE)
from parts import common, drives, emulators, firmware, installs, leftout, playing, relay, saves  # noqa: E402
leftout.fill()  # some tests have a server of their own
common.log = lambda msg: None  # keep test output quiet
installs.print = lambda *a: None


_relay_up = []


def relay_up():
    """Start the service's HTTP side once for every test class that needs it."""
    if not _relay_up:
        relay.start_relay()
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", PORT), 0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        _relay_up.append(True)


class Storage(unittest.TestCase):
    """Games, emulators and BIOS files, each on the storage it was put on."""
    KEEP = [(common, n) for n in ("PLAYLISTS", "LAST_ROOTS", "BASE", "ROMS", "RA", "api", "load_config", "save_config")] + \
           [(drives, n) for n in ("storage_mount", "space")] + [(playing, "HISTORY"), (playing, "retroarch_started"),
            (installs, "TRACKED"), (firmware, "ADDED"), (firmware, "SYSTEM")]
    NES = emulators.CORES["nes"][0]

    def setUp(self):
        self.saved = [(m, n, getattr(m, n)) for m, n in self.KEEP]
        self.tmp = common.BASE = tempfile.mkdtemp(dir=HOME)
        common.RA = os.path.join(self.tmp, "ra")
        common.PLAYLISTS = os.path.join(common.RA, "playlists")
        playing.HISTORY = os.path.join(common.PLAYLISTS, "builtin", "content_history.lpl")
        common.LAST_ROOTS = os.path.join(self.tmp, "storage.json")
        installs.TRACKED = os.path.join(self.tmp, "installed.json")
        firmware.ADDED, firmware.SYSTEM = os.path.join(self.tmp, "added.json"), os.path.join(common.RA, "system")
        self.cfg, self.mounts = {}, {}
        common.load_config = lambda: dict(self.cfg)
        common.save_config = lambda c: (self.cfg.clear(), self.cfg.update(c))
        drives.storage_mount = lambda u=None: self.mounts.get(u or self.cfg.get("storage_uuid"))
        playing.retroarch_started = lambda: None
        self.root = common.ROMS = os.path.join(self.tmp, "parlorcade", "roms")
        self.lpl = os.path.join(common.PLAYLISTS, self.NES + ".lpl")
        os.makedirs(os.path.join(self.root, "nes"))
        os.makedirs(os.path.dirname(playing.HISTORY))

    def tearDown(self):
        for m, n, v in self.saved:
            setattr(m, n, v)

    def usb(self, uuid):
        self.mounts[uuid] = os.path.join(self.tmp, "usb-" + uuid)
        os.makedirs(self.mounts[uuid], exist_ok=True)
        return self.mounts[uuid]

    def file(self, *path, text="rom"):
        p = os.path.join(*path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        write(p, text)
        return p

    def track(self, store, entry, rel, files):
        t = installs.load_tracked()
        t["games"][rel] = {"playlist": self.NES, "entry": entry, "rom_id": None, "storage": store,
                           "files": files}
        installs.save_tracked(t)

    def add(self, name):
        path = self.file(self.root, "nes", name)
        entry = {"path": path, "label": name[:-4]}
        self.track("internal", entry, "nes/" + name, {"nes/" + name: common.mark(path)})
        installs.write_playlist("nes", entry)
        return path

    def labels(self):
        return [i["label"] for i in load(self.lpl)["items"]]


class CloudSync(unittest.TestCase):
    """A TV whose RetroArch syncs its saves with a pretend RomM, through the service."""
    @classmethod
    def setUpClass(cls):
        import http.server
        store = cls.store = {}
        P = "/api/sync/retroarch/"

        class FakeRomM(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body=b""):
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_PUT(self):
                rel = urllib.parse.unquote(self.path)[len(P):]
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                parts = rel.split("/")
                game_save = parts[0] == "saves" and len(parts) == 3 and parts[2].startswith("Game")
                if not (rel.startswith("config/") or game_save):
                    return self.reply(409)  # what RomM says to a save it can't place
                store[rel] = body
                self.reply(201)

            def do_GET(self):
                rel = urllib.parse.unquote(self.path)[len(P):]
                if rel == "manifest.server":
                    return self.reply(200, json.dumps([{"path": k, "hash": hashlib.md5(v).hexdigest()} for k, v in store.items()]).encode())
                self.reply(200, store[rel]) if rel in store else self.reply(404)

            def do_DELETE(self):
                rel = urllib.parse.unquote(self.path)[len(P):]
                self.reply(204) if store.pop(rel, None) is not None else self.reply(404)

        cls.romm = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeRomM)
        threading.Thread(target=cls.romm.serve_forever, daemon=True).start()
        cls.server, common.SERVER = common.SERVER, f"http://127.0.0.1:{cls.romm.server_port}"
        cls.state, common.load_state = common.load_state, lambda: {"access_token": common.Token("t", common.SERVER)}
        relay_up()

    @classmethod
    def tearDownClass(cls):
        common.SERVER, common.load_state = cls.server, cls.state
        cls.romm.shutdown()
        cls.romm.server_close()

    def call(self, method, rel, body=None):
        import base64
        auth = base64.b64encode(f"parlorcade:{common.secret('relay.key')}".encode()).decode()
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/sync/retroarch/" + urllib.parse.quote(rel),
                                     data=body, method=method, headers={"Authorization": "Basic " + auth})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def tv(self, running=lambda: None):
        """A RetroArch with these saves, that last synced what RomM has now."""
        ra = tempfile.mkdtemp(dir=HOME)
        self.store.clear()
        for d in ("saves/S", "saves/PCSX-ReARMed", "states/S", "downloads"):
            os.makedirs(os.path.join(ra, d))
        write(os.path.join(ra, "retroarch.cfg"), 'cloud_sync_enable = "true"\ncloud_sync_driver = "webdav"\n'
              f'webdav_url = "{common.RELAY_URL}"\n'
              'webdav_username = "parlorcade"\nsavefile_directory = ":/.config/retroarch/saves"\n')
        for o, k, v in ((common, "RA", ra), (common, "RA_CFG", os.path.join(ra, "retroarch.cfg")),
                        (saves, "MANIFEST", os.path.join(ra, "downloads", "manifest.local")),
                        (common, "connected", lambda: True), (playing, "retroarch_started", running)):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        return ra

    def with_rights(self):
        """As on a TV, where the pairing can't be read with RetroArch's rights."""
        rights, state = common.as_retroarch, common.load_state
        limited = []

        @contextlib.contextmanager
        def as_retroarch(folder=None):
            limited.append(1)
            try:
                with rights(folder):
                    yield
            finally:
                limited.pop()

        def load_state():
            if limited:
                raise PermissionError("state.json")
            return state()
        for k, v in (("as_retroarch", as_retroarch), ("load_state", load_state)):
            self.addCleanup(setattr, common, k, getattr(common, k))
            setattr(common, k, v)

    def synced(self, ra, rel, text):
        self.store[rel] = text.encode()
        write(os.path.join(ra, rel), text)
        saves.note({rel: hashlib.md5(text.encode()).hexdigest()}, saves.pairing())
