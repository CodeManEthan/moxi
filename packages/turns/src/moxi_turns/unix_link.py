"""A filesystem Unix socket on every system: a blocking client (`connect`) and a
listener (`listen`).

Python exposes Unix sockets directly on POSIX. On Windows, Codex listens on one and
turns serves a Claude session's `mod.sock` on one, but Python doesn't expose ``AF_UNIX``
there, so this module opens the Winsock handle itself and then gives the connected
handle to ``socket.socket``. A returned socket is blocking and owns its handle, which no
child process inherits, on every system.
"""

from __future__ import annotations

import errno
import os
import select
import socket
from pathlib import Path

_WINDOWS = os.name == "nt"
_AF_UNIX = 1
_SOCK_STREAM = 1
#: What Python opens its own sockets with. Without it Windows runs one blocking call at a
#: time on the handle, so a thread parked in `recv` holds up another thread's `send`.
_WSA_FLAG_OVERLAPPED = 0x01
_WSA_FLAG_NO_HANDLE_INHERIT = 0x80
_WSAEWOULDBLOCK = 10035
_WSAECONNREFUSED = 10061
_WSAEAFNOSUPPORT = 10047
_SUN_PATH_BYTES = 108


def refusal(path: str | os.PathLike,
            what: str = "the Codex app-server socket") -> str | None:
    """Why Windows cannot use `path` as Unix socket `what`, or None.

    Codex and Claude Code accept at most 107 UTF-8 bytes because the address has a
    108-byte field including its trailing null. Other systems keep their native socket's
    own check. The reason names `what`, the path, its length and the cure.
    """
    if not _WINDOWS:
        return None
    text = os.fsdecode(os.fspath(path))
    byte_len = len(os.fsencode(text))
    if byte_len < _SUN_PATH_BYTES:
        return None
    return (
        f"{what} path '{text}' is {byte_len} UTF-8 bytes, "
        f"which reaches or exceeds the {_SUN_PATH_BYTES}-byte limit; set a shorter "
        "MOXI_HOME or MOXI_TURNS_RUNTIME_DIR"
    )


def _windows_error(code: int) -> OSError:
    if _WINDOWS:
        import ctypes

        if hasattr(ctypes, "WinError"):
            return ctypes.WinError(code)
    return OSError(code, f"Winsock error {code}")


class _Winsock:
    """The Winsock calls needed before Python can own the socket handle: a client's
    open, connect and close, and a listener's bind, listen and accept."""

    def __init__(self) -> None:
        import ctypes

        self._ctypes = ctypes
        self._dll = ctypes.WinDLL("Ws2_32.dll")
        handle_type = ctypes.c_size_t
        self._invalid = handle_type(-1).value

        self._socket = self._dll.WSASocketW
        self._socket.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_ulong,
        ]
        self._socket.restype = handle_type

        self._ioctl = self._dll.ioctlsocket
        self._ioctl.argtypes = [handle_type, ctypes.c_long, ctypes.POINTER(ctypes.c_ulong)]
        self._ioctl.restype = ctypes.c_int

        self._connect = self._dll.connect
        self._connect.argtypes = [handle_type, ctypes.c_void_p, ctypes.c_int]
        self._connect.restype = ctypes.c_int

        self._bind = self._dll.bind
        self._bind.argtypes = [handle_type, ctypes.c_void_p, ctypes.c_int]
        self._bind.restype = ctypes.c_int

        self._listen = self._dll.listen
        self._listen.argtypes = [handle_type, ctypes.c_int]
        self._listen.restype = ctypes.c_int

        self._accept = self._dll.accept
        self._accept.argtypes = [handle_type, ctypes.c_void_p, ctypes.c_void_p]
        self._accept.restype = handle_type

        self._close = self._dll.closesocket
        self._close.argtypes = [handle_type]
        self._close.restype = ctypes.c_int

        self._last_error = self._dll.WSAGetLastError
        self._last_error.argtypes = []
        self._last_error.restype = ctypes.c_int

    def open(self) -> int:
        handle = self._socket(
            _AF_UNIX,
            _SOCK_STREAM,
            0,
            None,
            0,
            _WSA_FLAG_OVERLAPPED | _WSA_FLAG_NO_HANDLE_INHERIT,
        )
        if handle == self._invalid:
            raise _windows_error(self._last_error())
        return int(handle)

    def _set_nonblocking_value(self, handle: int, value: int) -> None:
        mode = self._ctypes.c_ulong(value)
        # FIONBIO, from winsock2.h.
        command = self._ctypes.c_long(0x8004667E)
        if self._ioctl(handle, command, self._ctypes.byref(mode)):
            raise _windows_error(self._last_error())

    def set_nonblocking(self, handle: int) -> None:
        self._set_nonblocking_value(handle, 1)

    def set_blocking(self, handle: int) -> None:
        self._set_nonblocking_value(handle, 0)

    def _address(self, path: bytes):
        ctypes = self._ctypes

        class SockaddrUn(ctypes.Structure):
            _fields_ = [
                ("sun_family", ctypes.c_ushort),
                ("sun_path", ctypes.c_char * _SUN_PATH_BYTES),
            ]

        address = SockaddrUn()
        address.sun_family = _AF_UNIX
        address.sun_path = path
        return address

    def connect(self, handle: int, path: bytes) -> int:
        address = self._address(path)
        ctypes = self._ctypes
        if self._connect(handle, ctypes.byref(address), ctypes.sizeof(address)) == 0:
            return 0
        return self._last_error()

    def bind_listen(self, handle: int, path: bytes, backlog: int) -> None:
        address = self._address(path)
        ctypes = self._ctypes
        if (self._bind(handle, ctypes.byref(address), ctypes.sizeof(address))
                or self._listen(handle, backlog)):
            raise _windows_error(self._last_error())

    def accept(self, handle: int) -> int:
        accepted = self._accept(handle, None, None)
        if accepted == self._invalid:
            raise _windows_error(self._last_error())
        return int(accepted)

    def close(self, handle: int) -> None:
        self._close(handle)


def _windows_api() -> _Winsock:
    return _Winsock()


def _wrap_windows_socket(handle: int) -> socket.socket:
    return socket.socket(_AF_UNIX, socket.SOCK_STREAM, 0, fileno=handle)


def _wait_for_windows_socket(sock: socket.socket, timeout_s: float):
    return select.select([], [sock], [sock], timeout_s)


def _connect_windows(path: str | os.PathLike, timeout_s: float) -> socket.socket:
    reason = refusal(path)
    if reason is not None:
        raise OSError(errno.ENAMETOOLONG, reason)
    address = os.fsencode(os.fspath(path))
    if b"\0" in address:
        raise OSError(errno.EINVAL, "a filesystem Unix socket path cannot contain a null byte")

    api = _windows_api()
    handle = api.open()
    sock = None
    try:
        api.set_nonblocking(handle)
        error = api.connect(handle, address)
        if error not in (0, _WSAEWOULDBLOCK):
            raise _windows_error(error)

        sock = _wrap_windows_socket(handle)
        handle = None
        if error == _WSAEWOULDBLOCK:
            _, writable, exceptional = _wait_for_windows_socket(sock, timeout_s)
            if not writable and not exceptional:
                raise TimeoutError(f"the Unix socket connect did not finish within {timeout_s:g} s")
            error = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if error:
                raise _windows_error(error)
        api.set_blocking(sock.fileno())
        sock.settimeout(None)
        return sock
    except BaseException:
        if sock is not None:
            sock.close()
        elif handle is not None:
            api.close(handle)
        raise


def connect(path: str | os.PathLike, timeout_s: float) -> socket.socket:
    """Open a blocking client socket to filesystem Unix socket `path`.

    The connect finishes within `timeout_s` or raises. The returned socket owns a
    non-inheritable handle. A failed connect leaves no socket or handle open.
    """
    if timeout_s < 0:
        raise ValueError("timeout_s must not be negative")
    if _WINDOWS:
        return _connect_windows(path, timeout_s)

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout_s)
        sock.connect(str(Path(path)))
        sock.settimeout(None)
        return sock
    except BaseException:
        sock.close()
        raise


def listen(path: str | os.PathLike, backlog: int = 16):
    """A socket listening at filesystem Unix socket `path`, with `accept`, `fileno` and
    `close`.

    A file already at `path` is never removed: the listen fails (on Windows with error
    10048, whether its server is alive or not). Neither the listener nor a socket it
    accepts is inherited by a child. On POSIX this is Python's own socket. On Windows the
    listener is a Winsock handle and `accept` goes through Winsock too, since Python's own
    can't read the address of a Unix socket there; what it accepts is a blocking Python
    socket.
    """
    if _WINDOWS:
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
    """A Winsock Unix socket listener, opened as a client's handle is (overlapped, not
    inherited)."""

    def __init__(self, path: str | os.PathLike, backlog: int) -> None:
        reason = refusal(path, "the Unix socket")
        if reason is not None:
            raise OSError(errno.ENAMETOOLONG, reason)
        address = os.fsencode(os.fspath(path))
        if b"\0" in address:
            raise OSError(errno.EINVAL, "a filesystem Unix socket path cannot contain a null byte")
        self._path = os.fsdecode(address)
        self._api = _windows_api()
        self._handle: int | None = self._api.open()
        try:
            self._api.bind_listen(self._handle, address, backlog)
        except BaseException:
            self.close()
            raise

    def accept(self) -> tuple[socket.socket, str]:
        sock = _wrap_windows_socket(self._api.accept(self.fileno()))
        try:
            sock.set_inheritable(False)
        except BaseException:
            sock.close()
            raise
        return sock, self._path

    def getsockname(self) -> str:
        return self._path

    def fileno(self) -> int:
        if self._handle is None:
            raise OSError(errno.EBADF, "the listener is closed")
        return self._handle

    def close(self) -> None:
        handle, self._handle = self._handle, None
        if handle is not None:
            self._api.close(handle)


def has_unix_sockets() -> bool:
    """Whether Winsock here opens a Unix socket: one is opened and closed at once.

    Only "address family not supported" (10047) answers no, as on a Windows 10 before
    version 1803; any other error says nothing about the family and answers yes. Asked on
    Windows alone: elsewhere there is no Winsock to ask, and this raises.
    """
    api = _windows_api()
    try:
        handle = api.open()
    except OSError as exc:
        return _WSAEAFNOSUPPORT not in (getattr(exc, "winerror", None), exc.errno)
    api.close(handle)
    return True


def no_server(exc: OSError) -> bool:
    """Whether `exc`, a failed connect, reads as no server at the socket path.

    On Windows only a refused connect does; any other error there means that something
    holds the path. On other systems every failed connect does.
    """
    if not _WINDOWS:
        return True
    return _WSAECONNREFUSED in (getattr(exc, "winerror", None), exc.errno)


__all__ = ["connect", "has_unix_sockets", "listen", "no_server", "refusal"]
