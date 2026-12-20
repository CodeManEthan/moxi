"""The word a session's adapter gives its wrapper before the harness starts.

A wrapper forks the session's adapter and waits on a pipe for one word: `BOUND` once
the bind has been answered and the claim socket listens, or why the bind failed. Only
`BOUND` starts the harness. Any other word ends the launch there, before the harness
starts, with the exit code `EXIT_OF` gives it: a name the daemon refuses (held,
reserved, retired) is `REFUSED`, and the wrapper prints the daemon's words.

The word is its first character; any text after it is the reason.

A word that doesn't come in the wrapper's wait ends the launch too: the wrapper prints
why, closes its end of the pipe and exits `TEMPFAIL`, and its harness never starts. The
adapter then has nobody to give `BOUND` to: `say` reports the word undelivered, and the
adapter lets go of the name it bound and ends, before it delivers anything.
"""

from __future__ import annotations

import os
import select
import sys
import threading
import time

from moxi import exit as moxi_exit

#: How long a wrapper waits for the word before it says, once, that it is waiting.
NOTICE_AFTER = 2.0

BOUND, OFFLINE, REFUSED, TRY_AGAIN, FAILED = "B", "O", "R", "T", "E"
#: A respawned adapter's word when another new adapter already serves its session
#: (`respawn`): it ends at once, and the other one binds.
STARTING = "S"
#: The wrapper's exit code for each word but `BOUND`.
EXIT_OF = {OFFLINE: moxi_exit.TEMPFAIL, REFUSED: moxi_exit.REFUSED,
           TRY_AGAIN: moxi_exit.TEMPFAIL, FAILED: moxi_exit.ERROR}


def word_for(error: BaseException) -> str:
    """The adapter's word for a start that raised `error`."""
    from ..client import DaemonError, DaemonOffline, VersionMismatch

    if isinstance(error, VersionMismatch):
        return FAILED
    if isinstance(error, DaemonOffline):
        return OFFLINE
    if isinstance(error, DaemonError):
        if error.refused:
            return REFUSED
        if error.try_again:
            return TRY_AGAIN
    return FAILED


def exit_of(word: str) -> int:
    """The wrapper's exit code for a launch that ended on `word`."""
    return EXIT_OF.get(word, moxi_exit.ERROR)


def teller(fd: int):
    """`say(code, reason="")` for the adapter's end of the pipe `fd`: the first call
    writes the word and closes the pipe, and any later call says nothing. `say` returns
    whether its word was delivered: False when the wrapper's end is gone (it gave up
    waiting, or ended), or when the word was said already."""
    said = []

    def say(code: str, reason: str = "") -> bool:
        if said:
            return False
        said.append(code)
        delivered = True
        try:
            os.write(fd, (code + reason).encode("utf-8")[:4096])
        except OSError:
            delivered = False
        try:
            os.close(fd)
        except OSError:
            pass
        return delivered

    return say


def await_word(fd: int, timeout: float, *, notice=None, notice_after=None):
    """The adapter's word, `(code, reason)`, once it has written it; `(FAILED, "")` when
    it ended without one; None when `timeout` passed first. With `notice`, a word that
    hasn't come after `notice_after` seconds calls `notice()` once, and the wait goes on
    to `timeout` in all. `notice_after` is `NOTICE_AFTER` unless given.

    The pipe is read on a thread of its own and waited on with the deadline, the same on
    every system (Windows' `select` takes only sockets). The thread never reads before
    the pipe has something to give, and it gives up at the deadline, so a word that
    comes later is left in the pipe: once the caller closes its end, the adapter's
    `say` finds it undelivered."""
    if notice_after is None:
        notice_after = NOTICE_AFTER
    deadline = time.monotonic() + max(0.0, timeout)
    found = []
    done = threading.Event()

    def read() -> None:
        try:
            found.append(_read_word(fd, deadline))
        finally:
            done.set()

    threading.Thread(target=read, name="moxi-comms-word", daemon=True).start()
    if notice is not None and notice_after < timeout:
        if not done.wait(notice_after):
            notice()
    done.wait(max(0.0, deadline - time.monotonic()) + _READ_SLACK_S)
    return found[0] if found else None


#: How long past the deadline the caller waits for the reading thread to hand over what
#: it read: it checks the pipe at least this often, so it is never later than this.
_READ_SLACK_S = 0.25
#: How often Windows' pipe check looks again (`PeekNamedPipe` doesn't block).
_PEEK_EVERY_S = 0.01


def _read_word(fd: int, deadline: float):
    """The word read from `fd` once it is readable, or None when `deadline` came first."""
    if not _readable(fd, deadline):
        return None
    chunks = []
    while True:
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        chunks.append(chunk)
        if chunks[0][:1] == BOUND.encode():
            break
    text = b"".join(chunks).decode("utf-8", "replace")
    if not text:
        return (FAILED, "")
    return (text[0], text[1:])


def _readable(fd: int, deadline: float) -> bool:
    """Whether `fd` has bytes or its end of input before `deadline`."""
    if sys.platform != "win32":
        ready, _, _ = select.select([fd], [], [], max(0.0, deadline - time.monotonic()))
        return bool(ready)
    while True:                                                     # pragma: no cover
        if _pipe_has_input(fd):
            return True
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        time.sleep(min(_PEEK_EVERY_S, left))


def _pipe_has_input(fd: int) -> bool:                               # pragma: no cover
    """Windows: whether the pipe `fd` has bytes, or its writer is gone (a read then
    gives its end at once). Anything but a pipe reads as having input: a read on it
    says what it holds."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                     wintypes.LPVOID, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    peek.restype = wintypes.BOOL
    avail = wintypes.DWORD(0)
    try:
        handle = msvcrt.get_osfhandle(fd)
    except OSError:
        return True
    if not peek(handle, None, 0, None, ctypes.byref(avail), None):
        return True
    return avail.value > 0


__all__ = ["BOUND", "OFFLINE", "REFUSED", "STARTING", "TRY_AGAIN", "FAILED", "EXIT_OF",
           "NOTICE_AFTER",
           "await_word", "exit_of", "teller", "word_for"]
