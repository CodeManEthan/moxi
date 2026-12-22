"""The wrapper's controlling terminal and its foreground check."""

from __future__ import annotations

import contextlib
import os
import sys

WINDOWS = sys.platform == "win32"


def _kernel32():
    import ctypes

    return ctypes.WinDLL("kernel32", use_last_error=True)


def console_mode(fd) -> int | None:
    """A Windows console handle's mode (`GetConsoleMode`), or None when `fd` is not a
    console."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    mode = wintypes.DWORD()
    try:
        handle = msvcrt.get_osfhandle(fd)
    except OSError:
        return None
    if not _kernel32().GetConsoleMode(wintypes.HANDLE(handle), ctypes.byref(mode)):
        return None
    return mode.value


def terminal_fd():
    """The wrapper's controlling terminal, or None when it has none."""
    for fd in (0, 1, 2):
        with contextlib.suppress(OSError):
            if os.isatty(fd):
                return fd
    with contextlib.suppress(OSError):
        return _open_device("/dev/tty", os.O_NOCTTY)
    return None


def _open_device(path: str, flags: int = 0) -> int:
    """The terminal device `path`, opened to read and write with `flags` added."""
    return os.open(path, os.O_RDWR | flags)


def in_terminal_foreground(fd) -> bool:
    """True when the wrapper's process group is the terminal's foreground group. On
    Windows, which has no process groups in a console, when `fd` is a console (a
    character device such as NUL reads as a tty there too, and is not one)."""
    if fd is None:
        return False
    if WINDOWS:
        return console_mode(fd) is not None
    try:
        return os.tcgetpgrp(fd) == os.getpgrp()
    except OSError:
        return False


__all__ = [
    "console_mode",
    "in_terminal_foreground",
    "terminal_fd",
]
