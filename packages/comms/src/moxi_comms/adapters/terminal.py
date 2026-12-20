"""The terminal a wrapper's window borrows and the children a wrapper spawns, shared by the
wrappers.

A window is a CLI's own full-screen interface, run as the wrapper's child in the
wrapper's terminal. The wrapper gives the window the terminal's foreground, takes it
back when the window ends, and puts the screen back the way a person expects it.

On Windows a console has no process groups or foreground to hand over: the window is a
plain child in the wrapper's console, its input and output the console's own
(`CONIN$`, `CONOUT$`), and the console's modes are saved and restored with
`GetConsoleMode` and `SetConsoleMode` in place of the terminal's.
"""

from __future__ import annotations

import contextlib
import logging
import os
import signal
import sys

log = logging.getLogger("comms.terminal")

#: Written after every window end: enter the alternate screen, leave it, show the
#: cursor. A window ended by a signal gives the terminal mode back but leaves the
#: terminal on the alternate screen; a window that quit cleanly has already left it,
#: and a bare leave would then move the cursor back over its last lines. Entering
#: first makes the leave land on the alternate screen in both cases.
ENTER_ALT_SCREEN = b"\x1b[?1049h"
LEAVE_ALT_SCREEN = b"\x1b[?1049l"
SHOW_CURSOR = b"\x1b[?25h"
RESTORE_SCREEN = ENTER_ALT_SCREEN + LEAVE_ALT_SCREEN + SHOW_CURSOR

#: The signals a window wrapper ignores in every phase, so Ctrl-Z never suspends it
#: and it can take the terminal's foreground back from a background group. Windows has
#: no job control, so there the tuple is empty.
JOB_CONTROL_SIGNALS = tuple(getattr(signal, name) for name in ("SIGTSTP", "SIGTTIN", "SIGTTOU")
                            if hasattr(signal, name))


#: How long a child (a CLI server, a window) gets after SIGTERM before SIGKILL.
TERM_GRACE = 5.0

WINDOWS = sys.platform == "win32"
#: The event a Windows console sends its processes when its window is closed
#: (wincon.h). The system ends them five seconds later, or as soon as the handler
#: returns.
CTRL_CLOSE_EVENT = 2
#: The output mode bit that makes a Windows console read escape sequences.
ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004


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


def set_console_mode(fd, mode: int) -> None:
    """`SetConsoleMode` on a Windows console handle; OSError when it fails."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    if not _kernel32().SetConsoleMode(wintypes.HANDLE(msvcrt.get_osfhandle(fd)),
                                      wintypes.DWORD(mode)):
        raise ctypes.WinError(ctypes.get_last_error())


def on_console_close(closed):
    """Windows: call `closed()` when the console's window is closed, on the thread the
    system starts for it; it must be done inside the system's five seconds, and the
    process ends when it returns. The handler stays registered, and kept, for the
    process's life: the system may call it on its own thread up to the process's last
    instant. Every other console event goes on to the next handler (Ctrl-C to Python's
    SIGINT). Returns the handler."""
    import ctypes
    from ctypes import wintypes

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
    def handler(event):
        if event != CTRL_CLOSE_EVENT:
            return False
        try:
            closed()
        except BaseException:  # noqa: BLE001 - nothing may escape into the system's thread
            log.exception("the console-close handler failed")
        return True

    if not _kernel32().SetConsoleCtrlHandler(handler, wintypes.BOOL(1)):
        raise ctypes.WinError(ctypes.get_last_error())
    _CONSOLE_HANDLERS.append(handler)
    return handler


#: Every console handler registered, kept so none is freed while the system may call it.
_CONSOLE_HANDLERS: list = []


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
    """The terminal or console device `path` (`/dev/tty`, `CONIN$`, `CONOUT$`), opened to
    read and write with `flags` added. A device is not a file `moxi.files` writes."""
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


class Terminal:
    """The terminal the window borrows: its foreground group and its mode. On Windows
    the console's input and output, and their modes."""

    #: Where a failure to take the terminal back is said; a wrapper sets its own.
    log = log

    def __init__(self, fd):
        self.fd = fd
        self.saved = None
        self.hung_up = False
        self._console = None

    def streams(self) -> tuple:
        """The window's stdin, stdout and stderr: the terminal itself, or on Windows the
        console's input and output, whatever the wrapper's own streams are."""
        if not WINDOWS:
            return self.fd, self.fd, self.fd
        conin, conout = self.console()
        return conin, conout, conout

    def console(self) -> tuple:
        """Windows: the console's input and output (`CONIN$`, `CONOUT$`), opened once."""
        if self._console is None:
            conin = _open_device("CONIN$")
            try:
                conout = _open_device("CONOUT$")
            except OSError:
                os.close(conin)
                raise
            self._console = (conin, conout)
        return self._console

    def save(self) -> None:
        if WINDOWS:
            try:
                conin, conout = self.console()
            except OSError:
                self.saved = None
                return
            self.saved = (console_mode(conin), console_mode(conout))
            return
        import termios  # POSIX only; the module's other names import on any system

        try:
            self.saved = termios.tcgetattr(self.fd)
        except termios.error:
            self.saved = None

    def give(self, pgid: int) -> None:
        if WINDOWS:
            return
        with contextlib.suppress(OSError):
            os.tcsetpgrp(self.fd, pgid)

    def take_back(self) -> None:
        """Foreground and mode back to the wrapper, then the main screen and a visible
        cursor. Skipped on a terminal that has hung up."""
        if self.hung_up:
            return
        if WINDOWS:
            self._take_back_console()
            return
        import termios

        try:
            os.tcsetpgrp(self.fd, os.getpgrp())
            if self.saved is not None:
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)
            os.write(self.fd, RESTORE_SCREEN)
        except (OSError, termios.error) as exc:
            self.log.warning("could not take the terminal back: %s", exc)

    def _take_back_console(self) -> None:
        """The screen put back while the console reads escape sequences, whatever mode
        the window left it in, then the modes saved before the window opened."""
        try:
            conin, conout = self.console()
            in_mode, out_mode = self.saved or (None, None)
            now = out_mode if out_mode is not None else console_mode(conout) or 0
            set_console_mode(conout, now | ENABLE_VIRTUAL_TERMINAL_PROCESSING)
            os.write(conout, RESTORE_SCREEN)
            if out_mode is not None:
                set_console_mode(conout, out_mode)
            if in_mode is not None:
                set_console_mode(conin, in_mode)
        except OSError as exc:
            self.log.warning("could not take the console back: %s", exc)


__all__ = [
    "CTRL_CLOSE_EVENT",
    "ENABLE_VIRTUAL_TERMINAL_PROCESSING",
    "ENTER_ALT_SCREEN",
    "JOB_CONTROL_SIGNALS",
    "LEAVE_ALT_SCREEN",
    "RESTORE_SCREEN",
    "SHOW_CURSOR",
    "TERM_GRACE",
    "Terminal",
    "WINDOWS",
    "console_mode",
    "in_terminal_foreground",
    "on_console_close",
    "set_console_mode",
    "terminal_fd",
]
