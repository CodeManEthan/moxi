"""Take the loopback listener passed by systemd or launchd."""

import errno
import os
import socket
import sys

from moxi.units import is_listener

ADDRESS = "127.0.0.1"
_FIRST_FD = 3
_LISTEN_PID_ENV = "LISTEN_PID"
_LISTEN_FDS_ENV = "LISTEN_FDS"
_LISTEN_FDNAMES_ENV = "LISTEN_FDNAMES"
_USES_LAUNCHD = sys.platform == "darwin"


def inherited() -> socket.socket | None:
    """Take ownership of the passed listener, or return None for a direct bind."""
    fd = _systemd_fd()
    if fd is None and _USES_LAUNCHD:
        fd = _launchd_fd()
    if fd is None:
        return None
    try:
        listener = socket.socket(fileno=fd)
    except OSError:
        os.close(fd)
        raise
    try:
        if (listener.family != socket.AF_INET or listener.type != socket.SOCK_STREAM
                or listener.getsockname()[0] != ADDRESS or not is_listener(listener)):
            raise OSError(f"the supervisor's socket must listen on {ADDRESS} over TCP")
        listener.set_inheritable(False)  # noqa: FBT003 -- socket API has no keyword parameter
        listener.setblocking(False)  # noqa: FBT003 -- socket API has no keyword parameter
    except OSError:
        listener.close()
        raise
    return listener


def _systemd_fd() -> int | None:
    pid = os.environ.pop(_LISTEN_PID_ENV, None)
    count = os.environ.pop(_LISTEN_FDS_ENV, None)
    os.environ.pop(_LISTEN_FDNAMES_ENV, None)
    if pid != str(os.getpid()) or count == "0":
        return None
    if count != "1":
        raise OSError("systemd must pass exactly one socket for the door")
    return _FIRST_FD


def _launchd_fd() -> int | None:
    import ctypes

    libc = ctypes.CDLL(None)
    call = libc.launch_activate_socket
    call.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.POINTER(ctypes.c_int)),
                     ctypes.POINTER(ctypes.c_size_t)]
    call.restype = ctypes.c_int
    found = ctypes.POINTER(ctypes.c_int)()
    count = ctypes.c_size_t()
    code = call(b"Listeners", ctypes.byref(found), ctypes.byref(count))
    if code in (errno.ESRCH, errno.ENOENT):
        return None
    if code:
        raise OSError(code, f"launchd's Listeners socket: {os.strerror(code)}")
    try:
        if count.value != 1:
            for i in range(count.value):
                os.close(found[i])
            raise OSError("launchd must pass exactly one socket for the door")
        return found[0]
    finally:
        libc.free.argtypes = [ctypes.c_void_p]
        libc.free(ctypes.cast(found, ctypes.c_void_p))
