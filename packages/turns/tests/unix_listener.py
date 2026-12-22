"""A listening filesystem Unix socket for tests, on every system.

Python gives one on POSIX. On Windows it has no `AF_UNIX`, so the listener is made through
Winsock, as Codex's own is, and the sockets it accepts are plain Python sockets.
"""

from __future__ import annotations

import os
import socket

from moxi_turns import unix_link


def listen(path, backlog: int = 16):
    """A socket listening at `path`, with `accept`, `fileno` and `close`. Pass it to
    `websockets.sync.server.unix_serve` as `sock` to serve a WebSocket there."""
    if os.name == "nt":
        return _WindowsListener(path, backlog)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        listener.bind(str(path))
        listener.listen(backlog)
    except BaseException:
        listener.close()
        raise
    return listener


class _WindowsListener:
    #: websockets names a listener by its family, and knows no Unix one on Windows.
    family = socket.AF_INET

    def __init__(self, path, backlog: int) -> None:
        import ctypes

        class SockaddrUn(ctypes.Structure):
            _fields_ = [("sun_family", ctypes.c_ushort), ("sun_path", ctypes.c_char * 108)]

        handle_type = ctypes.c_size_t
        self._winsock = ctypes.WinDLL("Ws2_32.dll")
        self._winsock.bind.argtypes = [handle_type, ctypes.c_void_p, ctypes.c_int]
        self._winsock.listen.argtypes = [handle_type, ctypes.c_int]
        self._winsock.accept.argtypes = [handle_type, ctypes.c_void_p, ctypes.c_void_p]
        self._winsock.accept.restype = handle_type
        self._invalid = handle_type(-1).value
        self._error = lambda: ctypes.WinError(self._winsock.WSAGetLastError())
        self._path = str(path)
        self._api = unix_link._Winsock()
        self._handle = self._api.open()
        address = SockaddrUn(1, os.fsencode(path))
        if (self._winsock.bind(self._handle, ctypes.byref(address), ctypes.sizeof(address))
                or self._winsock.listen(self._handle, backlog)):
            error = self._error()
            self.close()
            raise error

    def accept(self):
        handle = self._winsock.accept(self.fileno(), None, None)
        if handle == self._invalid:
            raise self._error()
        return socket.socket(1, socket.SOCK_STREAM, 0, fileno=handle), self.getsockname()

    def getsockname(self):
        return self._path, 0

    def fileno(self) -> int:
        if self._handle is None:
            raise OSError("the listener is closed")
        return self._handle

    def close(self) -> None:
        handle, self._handle = self._handle, None
        if handle is not None:
            self._api.close(handle)
