"""A wrapper run on a pseudo-terminal, for the window suites."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time

from moxi_dev.testing import PROC_WAIT_S

IDENTITY = "pilot@proj-a"
ENTER = b"\x1b[?1049h"
LEAVE = b"\x1b[?1049l"
SHOW = b"\x1b[?25h"
RESTORE = ENTER + LEAVE + SHOW


class PtyWrapper:
    """One `moxi-comms-codex --window` process on its own pty, as a terminal would run it."""

    def __init__(self, argv, env):
        import fcntl  # POSIX only, as ptys are; the kit's other names import on any system
        import termios

        master, slave = os.openpty()
        self.fd = master
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "moxi_comms.adapters.codex", *argv], env=env,
            stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(slave)
        self.started = time.monotonic()
        self.out = bytearray()
        self._lock = threading.Lock()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        while True:
            try:
                chunk = os.read(self.fd, 4096)
            except OSError:
                return
            if not chunk:
                return
            with self._lock:
                self.out.extend(chunk)

    @property
    def output(self) -> bytes:
        with self._lock:
            return bytes(self.out)

    def text(self) -> str:
        return self.output.decode(errors="replace")

    def wait(self, timeout: float = 20.0):
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None

    def signal(self, sig) -> None:
        self.proc.send_signal(sig)

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=PROC_WAIT_S)
        self._reader.join(timeout=2)
        try:
            os.close(self.fd)
        except OSError:
            pass


def alive(pid) -> bool:
    """True while `pid` runs and is no zombie, on every system (macOS has no /proc)."""
    import psutil

    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False
