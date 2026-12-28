# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stand-ins for two Python modules that LG leaves out of webOS 8 and
http.server can't do without. Only the parts http.server uses, and only used
when the real module isn't there."""
import importlib, io, socket, sys, threading, traceback, types


def fill():
    """Call before importing http.server."""
    for name, stand_in in (("html", _html), ("socketserver", _socketserver)):
        try:
            importlib.import_module(name)
        except ImportError:
            m = types.ModuleType(name)
            m.__dict__.update(stand_in())
            sys.modules[name] = m


def _html():
    def escape(s, quote=True):
        s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return s.replace('"', "&quot;").replace("'", "&#x27;") if quote else s
    return {"escape": escape}


def _socketserver():
    return {c.__name__: c for c in (TCPServer, ThreadingMixIn, StreamRequestHandler)}


class TCPServer:
    allow_reuse_address = False
    request_queue_size = 5

    def __init__(self, address, handler):
        self.server_address, self.RequestHandlerClass = address, handler
        self._stop, self._stopped = threading.Event(), threading.Event()
        self.socket = socket.socket()
        try:
            self.server_bind()
            self.socket.listen(self.request_queue_size)
        except BaseException:
            self.server_close()
            raise

    def server_bind(self):
        if self.allow_reuse_address:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()

    def server_close(self):
        self.socket.close()

    def serve_forever(self, poll_interval=0.5):
        self._stopped.clear()
        self.socket.settimeout(poll_interval)  # how often it looks whether to stop
        try:
            while not self._stop.is_set():
                try:
                    request, address = self.socket.accept()
                except OSError:  # nobody called, or they hung up already
                    continue
                try:
                    self.process_request(request, address)
                except Exception:
                    self.handle_error(request, address)
                    self.shutdown_request(request)
        finally:
            self._stop.clear()
            self._stopped.set()

    def shutdown(self):
        self._stop.set()
        self._stopped.wait()

    def process_request(self, request, address):
        self.finish_request(request, address)
        self.shutdown_request(request)

    def finish_request(self, request, address):
        self.RequestHandlerClass(request, address, self)

    def shutdown_request(self, request):
        try:
            request.shutdown(socket.SHUT_WR)
        except OSError:  # already closed from the other side
            pass
        request.close()

    def handle_error(self, request, address):
        traceback.print_exc()


class ThreadingMixIn:
    daemon_threads = False

    def process_request(self, request, address):
        threading.Thread(target=self.process_request_thread, args=(request, address), daemon=self.daemon_threads).start()

    def process_request_thread(self, request, address):
        try:
            self.finish_request(request, address)
        except Exception:
            self.handle_error(request, address)
        finally:
            self.shutdown_request(request)


class _Writer(io.BufferedIOBase):
    """Sends all of what it's given, at once."""

    def __init__(self, sock):
        self._sock = sock

    def writable(self):
        return True

    def write(self, data):
        self._sock.sendall(data)
        return len(data)


class StreamRequestHandler:
    timeout = None

    def __init__(self, request, client_address, server):
        self.request = self.connection = request
        self.client_address, self.server = client_address, server
        self.setup()
        try:
            self.handle()
        finally:
            self.finish()

    def setup(self):
        if self.timeout is not None:
            self.connection.settimeout(self.timeout)
        self.rfile, self.wfile = self.connection.makefile("rb"), _Writer(self.connection)

    def finish(self):
        self.wfile.close()
        self.rfile.close()
