"""Reads that wait on a process, run several at a time beside the call that needs them.

`each(calls)` runs every call, at most `AT_MOST` at once, each in a thread of its own,
and gives what each gave or raised in the order the calls were given, so a caller reads
the answers, and meets their errors, as it would one after another. Each call runs in a
copy of the caller's context, so the caller's `needs.reading()` block and its listing's
module shows (`switches.one_show_per_module`) are handed over; what the threads write
into them is guarded there. The threads are daemon threads and the call waits for them
itself: no pool outlives a call, and none holds a process that is ending.
"""

from __future__ import annotations

import contextvars
import threading
from collections.abc import Callable, Sequence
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


def each(calls: Sequence[Callable[[], T]], *,
         at_most: int | None = None) -> list[Outcome[T]]:
    """Run every call of `calls`, at most `at_most` at once (`AT_MOST` when left out),
    and give each one's outcome in the order given. One call runs in the caller's
    thread."""
    at_most = AT_MOST if at_most is None else at_most
    contexts = [contextvars.copy_context() for _ in calls]
    found: list[Outcome[T] | None] = [None] * len(calls)
    if len(calls) <= 1 or at_most <= 1:
        for index, call in enumerate(calls):
            found[index] = _run(contexts[index], call)
        return found
    left = iter(range(len(calls)))
    lock = threading.Lock()

    def work() -> None:
        while True:
            with lock:
                index = next(left, None)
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


__all__ = ["AT_MOST", "Outcome", "each"]
