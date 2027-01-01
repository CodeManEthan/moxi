"""Small real servers on this computer for the checks of an agent's own server: each
listens where a test says and answers as one kind of server does. None reaches past this
computer."""

from __future__ import annotations

import socket
import threading
from contextlib import contextmanager

#: A TLS alert, handshake failure: what a server that speaks only TLS answers a plain hello
#: with when it has no certificate for it.
TLS_ALERT = b"\x15\x03\x03\x00\x02\x02\x28"

#: The text the server that refuses the name answers with, tags and all.
VITE_SAID = ('<html><body><h1>Blocked request.</h1>\x07 This host ("{host}") is not '
             'allowed.\nTo allow this host, add "{host}" to `server.allowedHosts` in '
             'vite.config.js.</body></html>')


def _host(request: bytes) -> str:
    for line in request.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"host":
            return value.strip().decode("latin-1")
    return ""


def _local(host: str) -> bool:
    name = host.rsplit(":", 1)[0] if not host.startswith("[") else host
    return name in ("127.0.0.1", "localhost", "[::1]")


def _reply(status: int, body: str) -> bytes:
    data = body.encode()
    return (f"HTTP/1.1 {status} X\r\nContent-Type: text/html\r\nContent-Length: {len(data)}"
            f"\r\nConnection: close\r\n\r\n").encode() + data


def answer(kind: str, request: bytes) -> bytes | None:
    """What a server of `kind` sends for `request`; None to close with nothing."""
    host = _host(request)
    if kind == "any":
        return _reply(200, "<p>hello</p>")
    if kind == "vite":
        if _local(host):
            return _reply(200, "<p>hello</p>")
        return _reply(403, VITE_SAID.format(host=host.rsplit(":", 1)[0]))
    if kind == "drop":
        return _reply(200, "<p>hello</p>") if _local(host) else None
    if kind == "401":
        return _reply(401, "sign in")
    if kind == "404-403":
        return _reply(404, "no page") if _local(host) else _reply(403, "forbidden")
    if kind == "tls":
        return TLS_ALERT
    if kind == "not-http":
        return b"220 a database says hello\r\n"
    raise ValueError(kind)


class Server:
    """A server of `kind` on each of `binds`, `(address, family)`, all on one port."""

    def __init__(self, kind: str, binds, port: int = 0):
        self.kind = kind
        self.socks: list[socket.socket] = []
        self.stop = threading.Event()
        self.held: list[socket.socket] = []
        for address, family in binds:
            sock = socket.socket(family, socket.SOCK_STREAM)
            if family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.bind((address, port))
            port = sock.getsockname()[1]
            sock.listen(16)
            sock.settimeout(0.2)
            self.socks.append(sock)
        self.port = port
        self.threads = [threading.Thread(target=self._loop, args=(s,), daemon=True)
                        for s in self.socks]
        for thread in self.threads:
            thread.start()

    def _loop(self, sock: socket.socket) -> None:
        while not self.stop.is_set():
            try:
                conn, _ = sock.accept()
            except (TimeoutError, OSError):
                continue
            threading.Thread(target=self._one, args=(conn,), daemon=True).start()

    def _one(self, conn: socket.socket) -> None:
        if self.kind == "silent":
            self.held.append(conn)
            return
        conn.settimeout(5)
        try:
            data = b""
            while b"\r\n\r\n" not in data and len(data) < 65536:
                got = conn.recv(4096)
                if not got:
                    break
                data += got
                if data[:1] == b"\x16":
                    break
            out = answer(self.kind, data)
            if out:
                conn.sendall(out)
        except OSError:
            pass
        finally:
            conn.close()

    def close(self) -> None:
        self.stop.set()
        for thread in self.threads:
            thread.join(5)
        for sock in [*self.socks, *self.held]:
            sock.close()


@contextmanager
def serving(kind: str, *binds):
    """A server of `kind`, on 127.0.0.1 when no bind is given."""
    server = Server(kind, binds or [("127.0.0.1", socket.AF_INET)])
    try:
        yield server
    finally:
        server.close()


def free_port() -> int:
    """A port nothing listens on at 127.0.0.1 now."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
