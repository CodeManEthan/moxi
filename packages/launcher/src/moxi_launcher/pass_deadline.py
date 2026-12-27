"""A wall-clock limit for a launcher pass that calls outside the process."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def exit_after(timeout_s: float, words: str, *, exit_code: int) -> Iterator[None]:
    """End the process at the deadline, even if its current call never returns.

    The watchdog writes straight to stderr so a blocked call's Python I/O locks
    cannot prevent the message. The OS releases the process's locks on exit.
    """
    finished = threading.Event()

    def expire() -> None:
        if finished.wait(timeout_s):
            return
        try:
            os.write(2, f"{words} exceeded {timeout_s:g} s\n".encode())
        finally:
            os._exit(exit_code)

    threading.Thread(target=expire, name="launcher-pass-deadline", daemon=True).start()
    try:
        yield
    finally:
        finished.set()
