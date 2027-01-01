"""The page's bounded pool for paths that may stop answering."""

from __future__ import annotations

import asyncio
import contextvars
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import Any

WAIT_S = 10.0
KEEP_S = 60.0
_WORKERS = 4
_KEPT_MAX = 32


class Slow(Exception):
    """The read is still waiting for a worker or for a path to answer."""


@dataclass
class _Read:
    work: Callable[[Callable[[str], None]], Any]
    root: str
    context: contextvars.Context = field(default_factory=contextvars.copy_context)
    future: Future = field(default_factory=Future)
    waiting: int = 0
    started: bool = False
    late: bool = False

    def at(self, root: str) -> None:
        self.root = root


class Pool:
    """Join identical reads and keep late answers. Waiting takes no server thread."""

    def __init__(self, *, wait_s: float = WAIT_S) -> None:
        self.wait_s = wait_s
        self._ready = threading.Condition()
        self._reads: dict[tuple, _Read] = {}
        self._pending: OrderedDict[tuple, _Read] = OrderedDict()
        self._kept: OrderedDict[tuple, tuple[float, Future]] = OrderedDict()
        self._workers = 0
        self._busy = 0

    async def read(self, key: tuple, root: str, work: Callable, *,
                   deadline: float) -> Any:
        with self._ready:
            now = time.monotonic()
            while self._kept and next(iter(self._kept.values()))[0] <= now:
                self._kept.popitem(last=False)
            kept = self._kept.get(key)
            if kept is not None:
                return kept[1].result()
            if now >= deadline:
                raise Slow(root)
            ask = self._reads.get(key)
            if ask is None:
                ask = self._reads[key] = self._pending[key] = _Read(work, root)
                if self._workers < min(_WORKERS, self._busy + len(self._pending)):
                    self._workers += 1
                    threading.Thread(target=self._run, name="moxi-sessions-older",
                                     daemon=True).start()
                self._ready.notify()
            ask.waiting += 1
        wrapped = asyncio.wrap_future(ask.future)
        wrapped.add_done_callback(_receive)
        try:
            done, _ = await asyncio.wait([wrapped], timeout=max(0, deadline - time.monotonic()))
            if done:
                return wrapped.result()
            with self._ready:
                if ask.future.done():
                    return ask.future.result()
                ask.late = True
                raise Slow(ask.root)
        finally:
            with self._ready:
                ask.waiting -= 1
                if not ask.waiting and not ask.started:
                    self._pending.pop(key)
                    del self._reads[key]
                    ask.future.cancel()

    def _run(self) -> None:
        while True:
            with self._ready:
                self._ready.wait_for(lambda: bool(self._pending))
                key, ask = self._pending.popitem(last=False)
                ask.started = True
                self._busy += 1
            try:
                result = ask.context.run(ask.work, ask.at)
            except BaseException as exc:
                self._finish(key, ask, error=exc)
            else:
                self._finish(key, ask, result=result)

    def _finish(self, key: tuple, ask: _Read, *, result: Any = None,
                error: BaseException | None = None) -> None:
        with self._ready:
            if error is None:
                ask.future.set_result(result)
            else:
                ask.future.set_exception(error)
            if ask.late:
                self._kept[key] = (time.monotonic() + KEEP_S, ask.future)
                if len(self._kept) > _KEPT_MAX:
                    self._kept.popitem(last=False)
            del self._reads[key]
            self._busy -= 1


def _receive(future: asyncio.Future) -> None:
    # A late exception belongs to the kept read even when its original loop is gone.
    if not future.cancelled():
        future.exception()


shared = Pool()
