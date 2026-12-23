"""A queued check's place in the launcher's command count while it waits for the check
lock.

The launcher's run queue counts each running command job against `queue.commands_max`.
A check whose job is such a run (the launcher stamps the run's request id on its
process, in the variable its API names `QUEUE_RUN_ENV`) tells the queue, through
launcher interface 8, when it starts to wait for the check lock (`leave_count`), when it
can start its run (`rejoin_count`) and when its wait ended, however it ended
(`end_count_wait`). The launcher decides whether the job goes out of the count while it
waits, by its own caps; rounds only asks and prints the words each answer gives.

A check that waits on a cloud session (`cloud_send`, `cloud_check`) leaves the count at its
first wait with words of its own (`leave`) and never rejoins it, since it runs nothing
heavy here.

`found` gives a `Count` when the launcher loads at interface 8, the stamp is set and
the check waits for the lock; otherwise None, and the check asks nothing. A `Count`
says an answer's words only when they aren't empty, so with the launcher's caps at 0 a
check prints what it would print without one.
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Callable, Mapping

#: The launcher interface that holds the three calls.
LAUNCHER_INTERFACE = 8
#: What a check waits on, in the launcher's words for a run wait.
WAITS_ON = "the check lock"
#: How often a check holding its place asks again to rejoin the count.
REJOIN_POLL_S = 2.0
#: How many times `leave` asks while the launch log is busy, and the pause between.
LEAVE_TRIES = 3
BUSY_RETRY_S = 2.5
#: How long `end` asks while the launch log is busy.
END_TRY_S = 5.0

# The outcomes interface 8 answers that this module reads.
_OUT = "out"
_COUNTED = "counted"
_WAIT = "wait"
_BUSY = "busy"

_sleep = time.sleep
_monotonic = time.monotonic


def found(env: Mapping[str, str] | None = None, *, wait: bool = True,
          say: Callable[[str], None] | None = None, launcher=None) -> Count | None:
    """The `Count` of this process's queued run, read from `env` (this process's
    environment when None): None when the check doesn't `wait`, the launcher is not
    installed or doesn't offer interface 8, or the stamp is unset. `launcher` stands
    for the launcher's API when given."""
    if not wait:
        return None
    api = _launcher() if launcher is None else launcher
    if api is None:
        return None
    name = getattr(api, "QUEUE_RUN_ENV", None)
    if not isinstance(name, str) or not name:
        return None
    request_id = (os.environ if env is None else env).get(name, "").strip()
    if not request_id:
        return None
    return Count(api, request_id, env=env, say=say)


def _launcher():
    from moxi import modules

    if not modules.available("launcher"):
        return None
    loaded = modules.load("launcher", interface=LAUNCHER_INTERFACE)
    return loaded.api if loaded.ok else None


class Count:
    """One check's asks of the launcher's command count, as the process `check_line.me`
    names. `asked` is whether the job may hold a mark of this process's: true from a
    `leave` the launcher marked until a granted rejoin or `end`."""

    def __init__(self, api, request_id: str, *, env: Mapping[str, str] | None = None,
                 say: Callable[[str], None] | None = None) -> None:
        from . import check_line

        self.api = api
        self.request_id = request_id
        self.env = env
        self.say = say or (lambda _line: None)
        me = check_line.me()
        self.pid: int = me["pid"]
        self.created: float | None = me["created"]
        self.asked = False
        #: Whether the check left the count and has not come back, marked or not.
        self.left = False
        self._declined: set[str] = set()

    def leave(self, waits_on: str = WAITS_ON) -> None:
        """Tell the queue this check waits on `waits_on`. A busy launch log is
        asked `LEAVE_TRIES` times, `BUSY_RETRY_S` apart; after that the check waits in
        the count with no mark."""
        self.left = True
        for n in range(LEAVE_TRIES):
            answer = self._ask(self.api.leave_count, waits_on=waits_on)
            if answer.outcome != _BUSY:
                break
            if n + 1 < LEAVE_TRIES:
                _sleep(BUSY_RETRY_S)
        self.asked = answer.outcome in (_OUT, _COUNTED)
        self._say(answer)

    def rejoin(self, look: Callable[[], None] | None = None) -> None:
        """With the check's place held, ask to rejoin the count every `REJOIN_POLL_S`
        until the queue lets it, saying the first refusal's words once. Asks nothing
        when no `leave` marked the job. `look` is called after each pause; what it raises
        ends the asking, and the caller lets the place go and calls `end`."""
        self.left = False
        said = False
        while self.asked:
            answer = self._ask(self.api.rejoin_count, holding=True)
            if answer.outcome not in (_WAIT, _BUSY):
                self.asked = False
                self._say(answer)
                return
            if answer.outcome == _WAIT and not said:
                self._say(answer)
                said = True
            _sleep(REJOIN_POLL_S)
            if look is not None:
                look()

    def rejoin_for_lane(self, lane: str, reconnect_s: float) -> bool:
        """Whether the run may take the place `lane` offers it: asked once, not holding
        a place, so a refusal leaves no claim on the count. On a refusal it says once
        for the lane that the lane is asked again in `reconnect_s`."""
        if not self.asked:
            return True
        answer = self._ask(self.api.rejoin_count, holding=False)
        if answer.outcome in (_WAIT, _BUSY):
            if lane not in self._declined:
                self._declined.add(lane)
                self.say(f"lane {lane} placed it, but the queue's command count is full; "
                         f"the lane is asked again in {reconnect_s:g} s")
            return False
        self.asked = self.left = False
        self._say(answer)
        return True

    def end(self) -> None:
        """Tell the queue the check's wait ended, however it ended. A busy launch log is
        asked for `END_TRY_S`; after that the tick removes the mark once this process
        is gone."""
        if not self.asked:
            return
        deadline = _monotonic() + END_TRY_S
        while True:
            answer = self._ask(self.api.end_count_wait)
            if answer.outcome != _BUSY or _monotonic() >= deadline:
                break
            _sleep(BUSY_RETRY_S)
        self.asked = False

    def _ask(self, call, **options):
        try:
            return call(self.request_id, pid=self.pid, created=self.created,
                        env=self.env, **options)
        except (OSError, sqlite3.Error):
            # A launch log that can't be read never ends a check.
            return _Busy()

    def _say(self, answer) -> None:
        words = getattr(answer, "words", "")
        if words:
            self.say(words)


class _Busy:
    """The answer of a call whose launch log raised: read as a busy one."""

    outcome = _BUSY
    words = ""


__all__ = ["BUSY_RETRY_S", "Count", "END_TRY_S", "LAUNCHER_INTERFACE", "LEAVE_TRIES",
           "REJOIN_POLL_S", "WAITS_ON", "found"]
