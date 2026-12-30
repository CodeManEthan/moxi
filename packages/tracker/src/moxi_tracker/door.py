"""The door: a loopback listener that takes reports in under a key and gives nothing out.

One route, a POST to `/` of one report or a list of up to `REPORTS_MAX`. The key is
checked before anything else is read, as a bearer header or the password of Basic
sign-in. What the door answers, each with an empty body except the first:

    200 `[]`   a call it admits; the reports are stored under the key's name
    400        a body that is no report, or a list that is too long
    401        no valid key, within the budget all such calls share
    404, 405   a valid key on another path, or with another method
    411, 413   a valid key with no body length, or a body over `BODY_MAX_BYTES`
    429        past a budget, with `Retry-After`; a call without a valid key is not read
    429        all connection slots are full, before the door reads a key
    500        the store could not take the reports

Each key has a budget of its own, and the shared keyless budget cannot keep a valid key
out. Nothing goes by a caller's address: behind a tunnel every
call comes from the loopback address. The door reads the keys from the store again at
most once every `KEYS_FRESH_S`, so a key added or removed counts within that time, and a
removed key stores nothing from the moment it is removed. Refusals are counted by key
and for calls without one, and written to the store every `FLUSH_S` and at the end.

`main` is the daemon `moxi-tracker-door`, which runs only while `door.enabled` is on.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import signal
import socket
import sqlite3
import sys
import threading
import time
from collections import Counter, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from moxi import exit as codes
from moxi.config import ConfigError
from moxi.store import StoreError

from . import keys, listen, notify, reports, settings, store

BODY_MAX_BYTES = 256 * 1024
CONNECTIONS_MAX = 32
REPORTS_MAX = 500
SERVER_NAME = "moxi-tracker"
#: The accept loop can send this without waiting for a free connection slot.
_BUSY_RESPONSE = (f"HTTP/1.1 429 Too Many Requests\r\nServer: {SERVER_NAME}\r\n"
                  "Retry-After: 1\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").encode("ascii")
#: Calls a minute one key is admitted for, and calls a minute answered 401.
KEY_CALLS_MAX = 120
NO_KEY_CALLS_MAX = 30
WINDOW_S = 60.0
KEYS_FRESH_S = 1.0
FLUSH_S = 5.0
#: Seconds a connection may stay silent before the door closes it.
IDLE_S = 10.0
#: Seconds a closing door waits for an ask pass still running.
PASS_WAIT_S = 10.0


class Budget:
    """Calls in the last `WINDOW_S`, at most `calls_max`, for one key or for no key."""

    def __init__(self, calls_max: int):
        self._calls: deque[float] = deque()
        self._calls_max = calls_max

    def take(self, now: float) -> float:
        """Count the call and answer 0, or leave it out and answer the seconds to wait."""
        while self._calls and now - self._calls[0] >= WINDOW_S:
            self._calls.popleft()
        if len(self._calls) < self._calls_max:
            self._calls.append(now)
            return 0.0
        return self._calls[0] + WINDOW_S - now


class Door(ThreadingHTTPServer):
    """The listener and what it remembers between calls."""

    daemon_threads = True
    # A second door on the port is refused on every system.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, port: int, *, listener: socket.socket | None = None,
                 keys_fresh_s: float = KEYS_FRESH_S, clock=time.monotonic):
        self.clock = clock
        self._connections = threading.BoundedSemaphore(CONNECTIONS_MAX)
        self._lock = threading.Lock()
        self._keys_fresh_s = keys_fresh_s
        self._hashes: dict[str, str] = {}
        self._read_at: float | None = None
        self._budgets: dict[str, Budget] = {}
        self._no_key = Budget(NO_KEY_CALLS_MAX)
        self._refused: Counter[str] = Counter()
        self._pass_wanted = False
        self._passer: threading.Thread | None = None
        super().__init__((listen.ADDRESS, port), _Handler, bind_and_activate=listener is None)
        if listener is not None:
            self.socket.close()
            self.socket = listener
            self.server_address = listener.getsockname()
            self.server_name, self.server_port = self.server_address

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def process_request(self, request, client_address):
        if not self._connections.acquire(blocking=False):
            try:
                request.settimeout(0)
                request.sendall(_BUSY_RESPONSE)
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._connections.release()

    def handle_error(self, request, client_address):
        # A caller that hangs up or goes silent is no fault of the door's.
        if not isinstance(sys.exception(), OSError):
            super().handle_error(request, client_address)

    @property
    def port(self) -> int:
        return self.server_address[1]

    def admit(self, key: str | None) -> tuple[str | None, str | None, float]:
        """Place a call by its key: the key's name and hash, and the seconds to wait if
        the call is past its budget. No name means no valid key."""
        now = self.clock()
        key_hash = None if key is None else keys.digest(key)
        with self._lock:
            if self._read_at is None or now - self._read_at >= self._keys_fresh_s:
                try:
                    with store.reading() as conn:
                        self._hashes = keys.read_hashes(conn)
                    self._read_at = now
                except (OSError, sqlite3.Error, StoreError):
                    pass
            name = self._hashes.get(key_hash) if key_hash else None
            if name is None:
                return None, None, self._no_key.take(now)
            budget = self._budgets.setdefault(name, Budget(KEY_CALLS_MAX))
            for gone in self._budgets.keys() - set(self._hashes.values()):
                del self._budgets[gone]
            return name, key_hash, budget.take(now)

    def refuse(self, name: str | None) -> None:
        with self._lock:
            self._refused[keys.NO_KEY if name is None else name] += 1

    def write_refusals(self) -> None:
        """Move the counts into the store. A failed write keeps them for the next one."""
        with self._lock:
            counts, self._refused = self._refused, Counter()
        if not counts:
            return
        try:
            with store.changing() as conn:
                keys.add_refusals(conn, counts)
        except (OSError, sqlite3.Error, StoreError):
            with self._lock:
                self._refused.update(counts)

    def take_in(self, raw: object, key_hash: str) -> bool:
        """Store one report or a list of them. A key removed meanwhile stores nothing."""
        values = raw if isinstance(raw, list) else [raw]
        if len(values) > REPORTS_MAX:
            raise ValueError("too many reports in one call")
        parsed = [report for value in values
                  if (report := reports.parse_report(value)) is not None]
        added = store.add_reports(parsed, sender="", arrived=time.time(), key_hash=key_hash,
                                  keep_days=settings.current()["keep_days"])
        if added:
            self.want_pass()
        return added is not None

    def want_pass(self) -> None:
        """Have the ask pass run after the answer, on a thread of its own, so a pass that
        waits on comms holds up no answer and no report. Reports that come while a pass
        runs are checked by one more pass after it."""
        with self._lock:
            self._pass_wanted = True
            if self._passer is None:
                self._passer = threading.Thread(target=self._run_passes, daemon=True)
                self._passer.start()

    def _run_passes(self) -> None:
        while True:
            with self._lock:
                if not self._pass_wanted:
                    self._passer = None
                    return
                self._pass_wanted = False
            notify.after_report("moxi-tracker-door")

    def server_close(self):
        super().server_close()
        with self._lock:
            passer = self._passer
        if passer is not None:
            passer.join(PASS_WAIT_S)


def _sent_key(header: str | None) -> str | None:
    scheme, _, value = (header or "").strip().partition(" ")
    value = value.strip()
    if scheme.lower() == "bearer":
        return value or None
    if scheme.lower() == "basic":
        try:
            _, colon, password = base64.b64decode(value, validate=True).decode("utf-8").partition(":")
        except (binascii.Error, UnicodeDecodeError):
            return None
        return password if colon and password else None
    return None


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = SERVER_NAME
    sys_version = ""
    timeout = IDLE_S
    server: Door

    def log_message(self, format, *args):  # noqa: A002 -- the base class names the parameter
        pass

    def send_error(self, code, message=None, explain=None):
        # The base class answers a request it can't parse through here; it gets no page.
        self._answer(code)

    def _answer(self, status: int, body: bytes = b"", *, wait_s: float = 0,
                unread: bool = True) -> None:
        if unread:
            self.close_connection = True
        self.send_response(status)
        if status == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="tracker"')
        if wait_s:
            self.send_header("Retry-After", str(max(1, math.ceil(wait_s))))
        if body:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _refuse(self, name: str | None, status: int, **how) -> None:
        self.server.refuse(name)
        self._answer(status, **how)

    def _call(self) -> None:
        door = self.server
        name, key_hash, wait_s = door.admit(_sent_key(self.headers.get("Authorization")))
        if wait_s:
            return self._refuse(name, 429, wait_s=wait_s)
        if name is None:
            return self._refuse(None, 401)
        if self.path.partition("?")[0] != "/":
            return self._refuse(name, 404)
        if self.command != "POST":
            return self._refuse(name, 405)
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._refuse(name, 411)
        if not 0 <= length <= BODY_MAX_BYTES:
            return self._refuse(name, 413)
        try:
            body = self.rfile.read(length)
        except OSError:
            body = b""
        if len(body) != length:
            return self._refuse(name, 400)
        try:
            stored = door.take_in(json.loads(body), key_hash)
        except (ValueError, RecursionError):
            return self._refuse(name, 400, unread=False)
        except (ConfigError, OSError, sqlite3.Error, StoreError):
            return self._refuse(name, 500, unread=False)
        if not stored:
            return self._refuse(None, 401, unread=False)
        self._answer(200, b"[]", unread=False)

    do_DELETE = do_GET = do_HEAD = do_OPTIONS = do_PATCH = do_POST = do_PUT = _call  # noqa: N815 -- http.server's handler names


def serve(door: Door, stop: threading.Event) -> None:
    """Serve until `stop` is set, writing the refusal counts as it goes and at the end."""
    thread = threading.Thread(target=door.serve_forever, daemon=True)
    thread.start()
    try:
        while not stop.wait(FLUSH_S):
            door.write_refusals()
    finally:
        door.shutdown()
        thread.join()
        door.server_close()
        door.write_refusals()


def main() -> int:
    prog = "moxi-tracker-door"
    try:
        config = settings.current()
        if not config["door.enabled"]:
            print(f"{prog}: the door is off. Turn it on with "
                  "moxi config set tracker door.enabled true", file=sys.stderr)
            return codes.REFUSED
        door = Door(config["door.port"], listener=listen.inherited())
    except (ConfigError, OSError) as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return codes.ERROR
    stop = threading.Event()
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: stop.set())
    serve(door, stop)
    return codes.OK
