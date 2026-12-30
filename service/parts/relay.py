# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The service's one HTTP server on the TV's own address: the app's requests, and
RetroArch's Cloud Sync passed on to RomM."""
import hashlib, json, os, re, stat, sys
import urllib.error, urllib.parse, urllib.request

from . import appapi, aside, common, drives, leftout


def app_origin_ok(origin):
    if origin in (None, "null", "file://"):
        return True
    return bool(re.match(r"^http://(localhost|127\.0\.0\.1)(:\d+)?$", origin))


RELAY_PREFIX = "/api/sync/retroarch"
# Who may talk to the service. Everything on the TV can reach 127.0.0.1, its
# web browser included, so: requests must be addressed to 127.0.0.1 or
# localhost (a page that rebinds its own name to 127.0.0.1 still sends its
# name), the TV app must send app.key in KEY_HEADER (a page can't read it; it
# reaches the app as key.js in the app's folder, see publish_app_key), and
# RetroArch must sign in to the relay with relay.key. The app's own origin is
# "null" or "file://"; localhost pages are for development.
KEY_HEADER = "X-Parlorcade-Key"
PAIRING_HEADER = "X-Parlorcade-Pairing"
APP_BODY_MAX = 1 << 20  # the app sends a few hundred bytes
SYNC_BODY_MAX = 128 << 20  # RetroArch's largest save states are a few tens of MB; they're held in memory
IDLE = 60  # seconds a connection may sit without a word
CONNECTIONS = 32
OK_HOSTS = {f"127.0.0.1:{common.RELAY_PORT}", f"localhost:{common.RELAY_PORT}"}


def publish_app_key():
    """Put app.key where the TV app loads it (key.js). Installing or updating
    the app replaces its folder, so this is checked every few seconds."""
    d = common.app_dir()
    if not os.path.isdir(d) or os.path.islink(d):
        return
    js = "window.PARLORCADE_KEY = " + json.dumps(common.secret("app.key")) + ";\n"
    path = os.path.join(d, "key.js")
    try:
        with open(path) as f:
            if f.read() == js:
                return
    except OSError:
        pass
    common.write_private(path, js, 0o644)


PRIVATE = ("state.json", "cheevos.json", "signins.json", "ha-webhook.url", "app.key",
           "relay.key", "retroarch.cfg.before-parlorcade")
PRIVATE_DIRS = ("servers",)


def lock_down():
    """Permissions the service can rely on, whatever older versions or copies
    left: its folder and files writable by root only, secrets and folders
    holding them root-only, and the app's own folder and its starter's owned by
    root and not writable by others, since what's in them runs as root.
    install.sh does that too, but in developer mode webOS makes everything
    under /media/developer writable by all each time the TV starts."""
    if os.geteuid() != 0:
        return
    def tighten(path, private):
        st = os.lstat(path)
        if stat.S_ISLNK(st.st_mode):
            return
        mode = stat.S_IMODE(st.st_mode)
        want = (mode & 0o700) if private else (mode & ~0o022)
        if st.st_uid != 0 or st.st_gid != 0:
            os.chown(path, 0, 0)
        if want != mode:
            os.chmod(path, want)
    try:
        tighten(common.BASE, True)  # nothing but root needs to look inside
        for n in os.listdir(common.BASE):
            p = os.path.join(common.BASE, n)
            private = n in PRIVATE or n in PRIVATE_DIRS or n.endswith((".tmp", ".damaged"))
            if os.path.isdir(p) and not os.path.islink(p):
                if private:
                    for r, ds, fs in os.walk(p):
                        for x in [r] + [os.path.join(r, f) for f in fs]:
                            tighten(x, True)
                continue  # parts/: install.sh sets those
            tighten(p, private)
        for d in (common.app_dir(), common.starter_dir()):
            if os.path.isdir(d) and not os.path.islink(d):
                for r, ds, fs in os.walk(d):
                    for x in [r] + [os.path.join(r, f) for f in fs]:
                        tighten(x, False)
    except OSError as e:
        common.log(f"permissions: {e}")


def pairing(token):
    """Tells one pairing from the next: another server, or another account there."""
    return hashlib.sha256(f"{token.server}\n{token}".encode()).hexdigest() if token else ""


def relay_path_ok(path):
    """A Cloud Sync path: under RELAY_PREFIX, with no . or .. steps (also
    when percent-encoded) that would let it reach other RomM endpoints."""
    p = urllib.parse.unquote(urllib.parse.urlsplit(path).path)
    if not (p == RELAY_PREFIX or p.startswith(RELAY_PREFIX + "/")) or "\\" in p:
        return False
    return not any(seg in (".", "..") for seg in p.split("/"))


# RomM keeps a save only as saves/<core>/<game>.<ext>, matched to a game in the
# library by name, and answers 409 to anything else: memory cards shared by all
# games (pcsx-card2.mcd), and cores that save in folders of their own (FBNeo's
# saves/FinalBurn Neo/fbneo/samsho.fs, MAME-style nvram/<game>/...). RomM also
# keeps opaque per-user files under config/, so the relay puts those saves
# there, under STASH, and lists them back at their own paths in the manifest
# RetroArch diffs against. They sync between TVs, but RomM doesn't show them
# as a game's saves.
STASH = "config/parlorcade-saves/"
MANIFEST = "manifest.server"


def relay_rel(path):
    """A relay request's path below RELAY_PREFIX, decoded: "saves/Snes9x/x.srm"."""
    return urllib.parse.unquote(urllib.parse.urlsplit(path).path)[len(RELAY_PREFIX):].strip("/")


def stash_path(path):
    """The RomM path a save or state is kept at when RomM can't take it as one,
    as (path, deep): deep when RomM never could (more than <core>/<file>), so
    there's no point asking it first. None for anything else."""
    rel = relay_rel(path)
    parts = rel.split("/")
    if parts[0] not in ("saves", "states") or len(parts) < 2:
        return None
    return RELAY_PREFIX + "/" + urllib.parse.quote(STASH + rel), len(parts) > 3


def unstash_manifest(data):
    """RomM's manifest with stashed saves listed at their own paths again."""
    try:
        entries = json.loads(data)
    except ValueError:
        return data
    if not isinstance(entries, list):
        return data
    real = {e.get("path") for e in entries if isinstance(e, dict)
            and not str(e.get("path", "")).startswith(STASH)}
    out = []
    for e in entries:
        p = str(e.get("path", "")) if isinstance(e, dict) else ""
        if p.startswith(STASH):
            p = p[len(STASH):]
            if p in real:
                continue  # RomM has it as a game's save now; that one wins
            e = dict(e, path=p)
        out.append(e)
    out.sort(key=lambda e: str(e.get("path", "")) if isinstance(e, dict) else "")
    return json.dumps(out).encode()


RELAY_HEADERS = ("Content-Type", "Depth", "Destination", "Overwrite", "If", "If-Match",
                 "If-None-Match", "If-Modified-Since", "Range", "Lock-Token", "Timeout")
RELAY_BACK = ("Content-Type", "ETag", "Last-Modified", "DAV", "Allow", "Location",
              "Content-Range", "Accept-Ranges", "Lock-Token", "WWW-Authenticate")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # pass redirects back to RetroArch
        return None


_relay_opener = urllib.request.build_opener(_NoRedirect)


_serving = []


def start_relay():
    """Listen for the app and RetroArch, once. OSError while something else has the port."""
    leftout.fill()
    import http.server, threading
    if _serving:
        return
    local = f"http://127.0.0.1:{common.RELAY_PORT}"

    class Relay(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        timeout = IDLE

        def _body(self, limit):
            """The request's body, or None if there is none. ValueError past the limit."""
            if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
                out = bytearray()
                while True:
                    n = int(self.rfile.readline(100).split(b";")[0].strip() or b"0", 16)
                    if n < 0 or len(out) + n > limit:
                        raise ValueError("too large")
                    if n == 0:
                        self.rfile.readline(1000)
                        return bytes(out)
                    out += self.rfile.read(n)
                    self.rfile.readline(100)
            n = int(self.headers.get("Content-Length") or 0)
            if n < 0 or n > limit:
                raise ValueError("too large")
            return self.rfile.read(n) if n else None

        def _refuse(self, code, headers=()):
            """An answer to a request that isn't let in, without taking in a large body first."""
            try:
                self._body(APP_BODY_MAX)
            except ValueError:
                self.close_connection = True
            self._send(code, headers, b"")

        def _send(self, code, headers, body, server=""):
            """body: bytes, or an answer from RomM to pass on as it comes in."""
            size = len(body) if isinstance(body, bytes) else body.headers.get("Content-Length")
            if size is None:  # RomM didn't say how much is coming
                body = body.read(SYNC_BODY_MAX)
                size = len(body)
            self.send_response(code)
            for k, v in headers:
                self.send_header(k, v.replace(server, local) if k == "Location" and server else v)
            self.send_header("Content-Length", str(size))
            self.end_headers()
            if self.command == "HEAD":
                return
            if isinstance(body, bytes):
                self.wfile.write(body)
                return
            left = int(size)
            while left > 0 and (chunk := body.read(min(left, 1 << 18))):
                self.wfile.write(chunk)
                left -= len(chunk)
            if left:  # cut off: RetroArch must not take this for the whole file
                self.close_connection = True

        def _app(self, body):
            import hmac
            origin = self.headers.get("Origin")
            if not app_origin_ok(origin):
                return self._send(403, [], b"")
            cors = [("Access-Control-Allow-Origin", origin or "*"),
                    ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
                    ("Access-Control-Allow-Headers", "Content-Type, " + KEY_HEADER),
                    ("Access-Control-Max-Age", "600"),
                    ("Cache-Control", "no-store")]
            if self.command == "OPTIONS":  # preflight: carries no key by design
                return self._send(204, cors, b"")
            if not hmac.compare_digest(self.headers.get(KEY_HEADER, ""), common.secret("app.key")):
                return self._send(403, cors + [("Content-Type", "application/json")],
                                  b'{"error": "app key", "key": true}')
            u = urllib.parse.urlsplit(self.path)
            query = dict(urllib.parse.parse_qsl(u.query))
            try:
                data = json.loads(body) if body else {}
                code, out = appapi.app_route(self.command, u.path, query, data)
            except drives.StorageMissing as e:
                code, out = 503, {"error": str(e)}
            except Exception as e:
                common.log(f"app {self.command} {u.path}: {e}")
                code, out = 500, {"error": str(e)}
            self._send(code, cors + [("Content-Type", "application/json")],
                       json.dumps(out).encode())

        def _relay(self):
            import base64, hmac
            if self.headers.get("Host", "") not in OK_HOSTS:
                return self._refuse(403)
            if self.path.startswith("/app/"):
                try:
                    body = self._body(APP_BODY_MAX)
                except ValueError:
                    self.close_connection = True
                    return self._send(413, [], b"")
                return self._app(body)
            if not relay_path_ok(self.path):
                return self._refuse(404)
            want = "Basic " + base64.b64encode(f"{common.RELAY_USER}:{common.secret('relay.key')}".encode()).decode()
            if not hmac.compare_digest(self.headers.get("Authorization", ""), want):
                return self._refuse(401, [("WWW-Authenticate", 'Basic realm="Parlorcade"')])
            token = common.load_state().get("access_token")
            if not token or not aside.ready():
                return self._refuse(503)
            if self.headers.get(PAIRING_HEADER, pairing(token)) != pairing(token):
                return self._refuse(421)  # meant for the server this TV used before (saves.py)
            try:
                body = self._body(SYNC_BODY_MAX)
            except ValueError:
                common.log(f"relay {self.command} {relay_rel(self.path)}: too large to sync")
                self.close_connection = True
                return self._send(413, [], b"")
            stash = stash_path(self.path) if self.command in ("PUT", "GET", "HEAD", "DELETE") else None
            try:
                stashed = bool(stash and stash[1])
                resp = self._forward(stash[0] if stashed else self.path, body, token)
                if stash and not stashed and resp.status == (409 if self.command == "PUT" else 404):
                    stashed = True
                    resp.close()
                    resp = self._forward(stash[0], body, token)
            except Exception as e:
                common.log(f"relay {self.command} {self.path}: {e}")
                return self._send(502, [], b"")
            with resp:
                code, data = resp.status, resp
                if stashed and self.command == "PUT" and code < 300:
                    common.log(f"cloud sync: kept {relay_rel(self.path)} in RomM's file store "
                               "(RomM can't file it as a game's save)")
                if self.command == "GET" and code == 200 and relay_rel(self.path) == MANIFEST:
                    data = unstash_manifest(resp.read())
                if code >= 400 and code not in (404, 409, 412):
                    common.log(f"relay {self.command} {urllib.parse.unquote(self.path)}: {code}")
                self._send(code, [(k, resp.headers[k]) for k in RELAY_BACK if resp.headers.get(k)], data, token.server)

        def _forward(self, path, body, token):
            """Send this request on to RomM at `path`: its answer, still to be read."""
            req = urllib.request.Request(token.server + path, data=body, method=self.command)
            req.add_header("Authorization", "Bearer " + token)
            req.add_header("User-Agent", common.UA)
            for h in RELAY_HEADERS:
                v = self.headers.get(h)
                if v is not None:
                    req.add_header(h, v.replace(local, token.server) if h == "Destination" else v)
            try:
                return _relay_opener.open(req, timeout=60)
            except urllib.error.HTTPError as e:
                return e

        do_GET = do_HEAD = do_PUT = do_POST = do_DELETE = do_OPTIONS = _relay
        do_PROPFIND = do_PROPPATCH = do_MKCOL = do_MOVE = do_COPY = _relay
        do_LOCK = do_UNLOCK = _relay

    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = True
        room = threading.BoundedSemaphore(CONNECTIONS)

        def process_request(self, request, client_address):
            if not self.room.acquire(blocking=False):  # nothing on a TV needs this many
                return self.shutdown_request(request)
            super().process_request(request, client_address)

        def handle_error(self, request, client_address):
            # The app or RetroArch closed while an answer was on its way.
            if not isinstance(sys.exc_info()[1], ConnectionError):
                super().handle_error(request, client_address)

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                self.room.release()

    srv = Server(("127.0.0.1", common.RELAY_PORT), Relay)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _serving.append(srv)
    common.log(f"cloud sync relay on {local}{RELAY_PREFIX}/")
