"""Synchronous WebSocket JSON-RPC client for one Codex app-server socket."""

from __future__ import annotations

import errno
import itertools
import json
import logging
import os
import threading
import time

from websockets.sync.client import unix_connect

from . import codex_protocol as proto
from . import unix_link

log = logging.getLogger("moxi.turns.codex.ws")

CLIENT_NAME = "moxi-turns"
_WINDOWS = os.name == "nt"


class _WindowsSocket:
    """Blocking socket operations built over nonblocking Windows AF_UNIX calls.

    A blocking Winsock AF_UNIX receive prevents a send on another thread. websockets
    has one receive thread, so its socket operations poll without parking in Winsock.
    """

    def __init__(self, sock) -> None:
        self._sock = sock
        self._timeout_s: float | None = None
        self._activity = threading.Event()
        self._request_sent = threading.Event()
        self._sock.settimeout(0.0)

    def settimeout(self, timeout_s: float | None) -> None:
        if timeout_s is not None and timeout_s < 0:
            raise ValueError("Timeout value out of range")
        self._timeout_s = timeout_s

    def gettimeout(self) -> float | None:
        return self._timeout_s

    def _wait(self, started: float) -> None:
        timeout_s = self._timeout_s
        if timeout_s is None:
            wait_s = 0.01
        else:
            remaining_s = timeout_s - (time.monotonic() - started)
            if remaining_s <= 0:
                raise TimeoutError("timed out")
            wait_s = min(remaining_s, 0.01)
        self._activity.wait(wait_s)
        self._activity.clear()

    @staticmethod
    def _would_block(exc: OSError) -> bool:
        return (
            exc.errno in {errno.EAGAIN, errno.EWOULDBLOCK, 10035}
            or getattr(exc, "winerror", None) == 10035
        )

    def recv(self, *args, **kwargs):
        self._request_sent.wait()
        started = time.monotonic()
        while True:
            try:
                return self._sock.recv(*args, **kwargs)
            except OSError as exc:
                if not self._would_block(exc):
                    raise
            self._wait(started)

    def sendall(self, data, *args, **kwargs):
        started = time.monotonic()
        try:
            view = memoryview(data)
            while view:
                try:
                    sent = self._sock.send(view, *args, **kwargs)
                except OSError as exc:
                    if not self._would_block(exc):
                        raise
                else:
                    if sent == 0:
                        raise OSError("socket connection broken")
                    view = view[sent:]
                    self._activity.set()
                    continue
                self._wait(started)
        finally:
            self._request_sent.set()

    def close(self) -> None:
        self._request_sent.set()
        self._activity.set()
        self._sock.close()

    def __getattr__(self, name):
        return getattr(self._sock, name)


def _own_version() -> str:
    """turns' installed version, which the app-server is told as the client's."""
    try:
        from importlib.metadata import version

        return version("moxi-turns")
    except Exception:  # noqa: BLE001
        return "0+unknown"


CLIENT_VERSION = _own_version()


AppServerOffline = proto.AppServerOffline
NoReply = proto.NoReply


class AppServerClient:
    """One app-server connection. Requests block; notifications call back."""

    def __init__(self, socket_path, *, on_notification=None, on_close=None,
                 timeout: float = 30.0, client_name: str = CLIENT_NAME,
                 client_version: str = CLIENT_VERSION):
        self.socket_path = str(socket_path)
        self.on_notification = on_notification
        self.on_close = on_close
        self.timeout = timeout
        self.client_name = client_name
        self.client_version = client_version
        self._conn = None
        self._ids = itertools.count(1)
        self._pending: dict = {}
        self._cv = threading.Condition()
        self._reader: threading.Thread | None = None
        self._closed = True

    def connect(self, open_timeout: float = 15.0) -> "AppServerClient":
        sock = None
        try:
            sock = unix_link.connect(self.socket_path, timeout_s=open_timeout)
            # A preconnected socket bypasses websockets' opening timeout setup. Keep
            # the HTTP upgrade's send and receive bounded too, then remove the
            # timeout while preserving the blocking operations the loop expects.
            connection_sock = _WindowsSocket(sock) if _WINDOWS else sock
            connection_sock.settimeout(open_timeout)
            self._conn = unix_connect(
                sock=connection_sock, uri="ws://localhost/", proxy=None,
                open_timeout=open_timeout,
                compression=None, max_size=None, legacy=True,
            )
            connection_sock.settimeout(None)
        except Exception as exc:  # websockets exposes several connection failures
            if sock is not None:
                sock.close()
            raise AppServerOffline(
                f"Codex app-server unreachable at {self.socket_path}: {exc}"
            ) from exc
        self._closed = False
        self._reader = threading.Thread(
            target=self._read_loop, daemon=True, name="turns-codex-ws",
        )
        self._reader.start()
        return self

    def initialize(self) -> dict:
        result = self.call(
            "initialize", proto.initialize_params(self.client_name, self.client_version)
        )
        self.notify("initialized")
        return result

    def close(self) -> None:
        self._closed = True
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        with self._cv:
            self._cv.notify_all()

    @property
    def connected(self) -> bool:
        return self._conn is not None and not self._closed

    def _read_loop(self) -> None:
        conn = self._conn
        try:
            for raw in conn:
                if isinstance(raw, bytes):
                    raw = raw.decode()
                # Only "\n" ends a frame. str.splitlines() also splits on U+0085,
                # U+2028, U+2029 and \x1c to \x1e, which Codex leaves raw inside a
                # JSON string, and so cut and dropped such a frame.
                for line in raw.split("\n"):
                    if line.strip():
                        self._dispatch(line)
        except Exception:
            pass
        finally:
            self._closed = True
            with self._cv:
                self._cv.notify_all()
            if self.on_close:
                self.on_close()

    def _dispatch(self, line: str) -> None:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            log.warning("app-server sent a non-JSON frame (%d bytes)", len(line))
            return
        if "id" in message and ("result" in message or "error" in message):
            with self._cv:
                self._pending[message["id"]] = message
                self._cv.notify_all()
            return
        method = message.get("method")
        if method and self.on_notification:
            try:
                self.on_notification(method, message.get("params") or {},
                                     message.get("id"))
            except Exception:
                log.exception("notification handler failed for %s", method)

    def call(self, method: str, params=None, timeout: float | None = None) -> dict:
        if not self.connected:
            raise AppServerOffline(f"Codex app-server not connected: {self.socket_path}")
        rid = next(self._ids)
        try:
            self._conn.send(json.dumps(proto.request(rid, method, params)))
        except Exception as exc:
            self._closed = True
            raise AppServerOffline(f"Codex app-server send failed: {exc}") from exc
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        with self._cv:
            while rid not in self._pending:
                # From here the request is out: a raise is NoReply, since Codex may
                # have acted on it. Before the send it is AppServerOffline.
                if self._closed:
                    raise NoReply("Codex app-server closed the connection")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._pending.pop(rid, None)
                    raise NoReply(f"Codex app-server timed out on {method}")
                self._cv.wait(remaining)
            message = self._pending.pop(rid)
        if "error" in message:
            raise proto.classify_error(message["error"] or {})
        return message.get("result") or {}

    def notify(self, method: str, params=None) -> None:
        if not self.connected:
            return
        try:
            self._conn.send(json.dumps(proto.notification(method, params)))
        except Exception:
            self._closed = True


__all__ = ["AppServerClient", "AppServerOffline", "NoReply", "CLIENT_NAME",
           "CLIENT_VERSION"]
