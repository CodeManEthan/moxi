"""A listening filesystem Unix socket for tests, on every system: `unix_link.listen`, as
turns' own servers use it, shaped for websockets on Windows."""

from __future__ import annotations

import os
import socket

from moxi_turns import unix_link


def listen(path, backlog: int = 16):
    """A socket listening at `path`, with `accept`, `fileno` and `close`. Pass it to
    `websockets.sync.server.unix_serve` as `sock` to serve a WebSocket there."""
    listener = unix_link.listen(path, backlog)
    if os.name == "nt":
        return _ForWebsockets(listener)
    return listener


class _ForWebsockets:
    """`unix_link`'s Windows listener as websockets reads a listener: by its family, which
    it knows no Unix one of on Windows, and with an address pair from `accept`."""

    family = socket.AF_INET

    def __init__(self, listener) -> None:
        self._listener = listener

    def accept(self):
        sock, path = self._listener.accept()
        return sock, (path, 0)

    def getsockname(self):
        return self._listener.getsockname(), 0

    def fileno(self) -> int:
        return self._listener.fileno()

    def close(self) -> None:
        self._listener.close()
