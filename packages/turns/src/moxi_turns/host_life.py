"""How a process host is asked to end, shared by every host that runs one."""

from __future__ import annotations

import _thread
import queue
import signal
import threading
import time
import weakref

_RETRY_S = 0.05


class _Stopped(BaseException):
    """An ask to end a host, raised in its main thread."""


class _Life:
    """Keeps the first reason a host was asked to end, and raises `_Stopped` for it in
    the main thread. Python drops an exception raised in a weak reference's callback or
    a finalizer, so a raise that was dropped is made again. One still on its way up is
    not: the launch it passes through may be cleaning up.

    On Linux and macOS an ask ends a wait the main thread is blocked in. Windows can't
    interrupt such a wait, so there the ask is heard once that one wait is over."""

    def __init__(self):
        self.reason: str | None = None
        self._ended = False
        #: The last `_Stopped` raised. It is gone once nothing carries it any more.
        self._raised: weakref.ref[_Stopped] | None = None
        #: Wakes the retry thread. A signal handler may put to a SimpleQueue at any
        #: moment; an Event's lock could already be held by the code it interrupts.
        self._wake: queue.SimpleQueue[None] = queue.SimpleQueue()
        self._retry_thread: threading.Thread | None = None

    def install(self) -> None:
        # The thread first: from the first handler on, a dropped raise is made again.
        if self._retry_thread is None:
            self._retry_thread = threading.Thread(
                target=self._retry, daemon=True, name="turns-host-stop"
            )
            self._retry_thread.start()
        for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGBREAK"):
            number = getattr(signal, name, None)
            if number is not None:
                signal.signal(number, self._on_signal)

    def _on_signal(self, signum, _frame) -> None:
        if self.reason is None:
            self.reason = signal.Signals(signum).name
        self._wake.put(None)
        if not self._ended and not self._on_its_way():
            # No name may hold it here: this frame is in its traceback, and the two
            # would keep each other after Python dropped it.
            raise self._stop()

    def _stop(self) -> _Stopped:
        stop = _Stopped(self.reason)
        self._raised = weakref.ref(stop)
        return stop

    def _on_its_way(self) -> bool:
        return self._raised is not None and self._raised() is not None

    def _retry(self) -> None:
        self._wake.get()
        while not self._ended:
            time.sleep(_RETRY_S)
            if not self._ended and not self._on_its_way():
                self._signal_main()

    @staticmethod
    def _signal_main() -> None:
        """Run the handler in the main thread. A real signal also wakes a lock wait or a
        read there; `interrupt_main`, all that Windows has, only marks one as pending."""
        if hasattr(signal, "pthread_kill"):
            signal.pthread_kill(threading.main_thread().ident, signal.SIGTERM)
        else:
            _thread.interrupt_main(signal.SIGTERM)

    def ask(self, reason: str) -> None:
        """Ask the host to end, from any thread."""
        if self.reason is None:
            self.reason = reason
        self._wake.put(None)
        if not self._ended:
            self._signal_main()

    def on_lifeline(self) -> None:
        """Ask the host to end because its lifeline closed."""
        self.ask("its lifeline closed")

    def disarm(self) -> None:
        """The host has begun to end: no later ask raises."""
        self._ended = True
        self._wake.put(None)
        if self._retry_thread is not None and self._retry_thread.is_alive():
            self._retry_thread.join()
