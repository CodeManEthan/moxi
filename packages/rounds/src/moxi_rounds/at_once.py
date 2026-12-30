"""Reads that wait on a process, run several at a time beside the call that needs them.

`each(calls)` runs every call, at most `AT_MOST` at once, each in a thread of its own,
and gives what each gave or raised in the order the calls were given, so a caller reads
the answers, and meets their errors, as it would one after another. Each call runs in a
copy of the caller's context, so the caller's `needs.reading()` block and its listing's
module shows (`switches.one_show_per_module`) are handed over; what the threads write
into them is guarded there. With `after`, the calls it names start only once its event
is set; until then each free thread takes the first other call not yet taken.
`Beside(call)` runs one call in a thread of its own, in a copy of the caller's context,
while the caller goes on. The threads are daemon threads and the call waits for them
itself: no pool outlives a call, and none holds a process that is ending.
"""

from __future__ import annotations

import contextvars
import threading
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

from .errors import UnfencedTest

T = TypeVar("T")

#: The most calls that run at once.
AT_MOST = 8


@dataclass(frozen=True)
class Outcome(Generic[T]):
    """What one call gave (`value`) or raised (`error`)."""

    value: T | None = None
    error: BaseException | None = None

    def get(self) -> T:
        """The call's value, or what it raised, raised again here."""
        if self.error is not None:
            raise self.error
        return self.value


def each(calls: Sequence[Callable[[], T]], *, at_most: int | None = None,
         after: tuple[threading.Event, Collection[int]] | None = None) -> list[Outcome[T]]:
    """Run every call of `calls`, at most `at_most` at once (`AT_MOST` when left out),
    and give each one's outcome in the order given. One call runs in the caller's
    thread. With `after` (an event and the indexes of the calls that wait for it), those
    calls start only once the event is set, and the others are taken first meanwhile."""
    at_most = AT_MOST if at_most is None else at_most
    contexts = [contextvars.copy_context() for _ in calls]
    found: list[Outcome[T] | None] = [None] * len(calls)
    event, held = after if after is not None else (None, ())
    held = frozenset(held)
    if len(calls) <= 1 or at_most <= 1:
        order = [index for index in range(len(calls)) if index not in held]
        order += [index for index in range(len(calls)) if index in held]
        for index in order:
            if index in held and event is not None:
                event.wait()
            found[index] = _run(contexts[index], calls[index])
        return found
    left = list(range(len(calls)))
    lock = threading.Lock()

    def take() -> int | None:
        """The next call to run, waiting for `event` while only its calls are left."""
        while True:
            with lock:
                if not left:
                    return None
                ready = event is None or event.is_set()
                for at, index in enumerate(left):
                    if ready or index not in held:
                        return left.pop(at)
            event.wait()

    def work() -> None:
        while True:
            index = take()
            if index is None:
                return
            found[index] = _run(contexts[index], calls[index])

    workers = [threading.Thread(target=work, name="rounds read", daemon=True)
               for _ in range(min(at_most, len(calls)))]
    for one in workers:
        one.start()
    for one in workers:
        one.join()
    return found


class Beside(Generic[T]):
    """One call run in a daemon thread of its own, in a copy of the caller's context,
    beside what the caller does meanwhile: `done` is set once it has given or raised,
    and `get` waits for it."""

    def __init__(self, call: Callable[[], T], *, name: str = "rounds read") -> None:
        self.done = threading.Event()
        self._outcome: Outcome[T] | None = None
        context = contextvars.copy_context()

        def run() -> None:
            try:
                self._outcome = _run(context, call)
            finally:
                self.done.set()

        threading.Thread(target=run, name=name, daemon=True).start()

    def get(self) -> T:
        """What the call gave, waited for; what it raised, raised again here."""
        self.done.wait()
        return self._outcome.get()


def _run(context: contextvars.Context, call: Callable[[], T]) -> Outcome[T]:
    """What `call` gave or raised, run in `context`. The test fence's refusal is carried
    to the caller like any other error, which raises it there."""
    try:
        try:
            return Outcome(value=context.run(call))
        except UnfencedTest:
            raise
        except BaseException as exc:  # noqa: BLE001 - raised again by the caller, in order
            return Outcome(error=exc)
    except UnfencedTest as exc:
        return Outcome(error=exc)


__all__ = ["AT_MOST", "Beside", "Outcome", "each"]
