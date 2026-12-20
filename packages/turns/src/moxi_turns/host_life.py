"""Stop delivery shared by the process hosts."""

from __future__ import annotations

import _thread
import signal
import threading
import time

_RETRY_S = 0.05


class _Stopped(BaseException):
    """An ask to end a host, delivered in its main thread."""


class _Life:
    """Keep the first stop ask and deliver it until the host starts ending."""

    def __init__(self):
        self.reason: str | None = None
        self.armed = True
        self._asked = False
        self._ended = False
        self._retry_thread: threading.Thread | None = None

    def install(self) -> None:
        for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGBREAK"):
            number = getattr(signal, name, None)
            if number is not None:
                signal.signal(number, self._on_signal)
        if self._retry_thread is None:
            self._retry_thread = threading.Thread(
                target=self._retry, daemon=True, name="turns-host-stop"
            )
            self._retry_thread.start()

    def _on_signal(self, signum, _frame) -> None:
        if self.reason is None:
            self.reason = signal.Signals(signum).name
        self._asked = True
        if self._ended:
            self.armed = False
            return
        if self.armed:
            self.armed = False
            raise _Stopped(self.reason)

    def _retry(self) -> None:
        while not self._ended:
            time.sleep(_RETRY_S)
            if self._asked and not self._ended:
                self.armed = True
                _thread.interrupt_main(signal.SIGTERM)

    def ask(self, reason: str) -> None:
        """Ask the host to end from any thread."""
        if self.reason is None:
            self.reason = reason
        if self._ended:
            return
        self._asked = True
        _thread.interrupt_main(signal.SIGTERM)

    def on_lifeline(self) -> None:
        """Ask the host to end when its lifeline closes."""
        self.ask("its lifeline closed")

    def disarm(self) -> None:
        """Acknowledge the ask before the host cleans up."""
        self.armed = False
        self._ended = True
        thread = self._retry_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(_RETRY_S * 2)

