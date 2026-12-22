"""Sending a queue project's check to a cloud session (`cloud_check.start` set): one
waiting `moxi rounds check` pushes the tip's code, starts the project's cloud task on it,
waits for the result and records it. `cloud_check` holds the request, the read of a
result and its judgment.

**What is on record.** A send is written before it can matter: `check.sending`
(`SENDING`) before the push, and `check.sent` (`SENT`) after the start, with its
`outcome`: `started`, `unclear` (a session may have started) or `refused` (none did).
Both name their request by its `branch`. One request starts at most one session, so a
send that started one, or may have, is never made again for that request.

**A request's state** (`standing`) is read from the round's log, then from its branch, the
first of these that fits:

- `done`: its result is on record;
- `answered`: the branch holds a usable result, whoever pushed it and however late;
- `unusable`: the branch holds something that is neither the tip's code nor a usable
  result;
- `running`: a session may be going. A send started one or may have; or the newest send has
  no outcome and the branch is there; or the branch is there at a commit no send of this
  request pushed, so someone else sent it. And less than `cloud_check.wait_s` has passed
  since that send, or since the request where someone else sent it;
- `dead`: the same, with `wait_s` passed;
- `unsent`: anything else. Nothing was sent, the newest send was refused, or it has no
  outcome and no branch, where nothing was started, since the push comes first.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from . import builds, check_line, cloud_check
from . import state as states

#: The record of a send about to be made, and of what became of it.
SENDING = "check.sending"
SENT = "check.sent"
#: What became of a send: a session started, one may have, or none did.
STARTED = "started"
UNCLEAR = "unclear"
REFUSED = "refused"
#: The states of a request.
NONE = "none"
DONE = "done"
ANSWERED = "answered"
RUNNING = "running"
DEAD = "dead"
UNSENT = "unsent"
#: The clocks a check reads; a test that fakes them patches these.
_monotonic = time.monotonic
_now = time.time


# -- a request's state ---------------------------------------------------------------------

@dataclass(frozen=True)
class Standing:
    """Where a request stands: its `state`, the `request`, what `ended` it (`done`), what
    its branch held (`read`, None when it wasn't read), its newest send (`sending`) and the
    record of what became of it (`sent`), and for `running` and `dead` the record its time
    counts from (`since`) and how long that was ago (`passed_s`)."""

    state: str
    request: Mapping | None = None
    ended: Mapping | None = None
    read: cloud_check.Read | None = None
    sending: Mapping | None = None
    sent: Mapping | None = None
    since: Mapping | None = None
    passed_s: float = 0.0

    @property
    def session(self) -> str | None:
        """The link of the session its newest send started, or None."""
        link = None if self.sent is None else self.sent.get("session")
        return link if isinstance(link, str) and link else None


class Clock:
    """How long ago a record was made, for one process: by the wall clock when the record
    is first asked about, a time ahead of now counting as now, and on the monotonic clock
    from there, so a clock set while the process waits changes nothing."""

    def __init__(self) -> None:
        self._seen: dict[int, tuple[float, float]] = {}

    def passed_s(self, event: Mapping) -> float:
        """The seconds since `event`, a record of the round's log."""
        n = event["n"]
        if n not in self._seen:
            at_s = check_line.seconds(event.get("at"))
            passed_s = 0.0 if at_s is None else max(0.0, _now() - at_s)
            self._seen[n] = (passed_s, _monotonic())
        passed_s, joined_s = self._seen[n]
        return passed_s + (_monotonic() - joined_s)


def sends(state: states.State, stage: str, request: Mapping) -> list[tuple[dict, dict | None]]:
    """Every send of `request` on record, oldest first: each `check.sending` with the
    `check.sent` that says what became of it, None while nothing does."""
    build = builds.current(state, stage)
    if build is None:
        return []
    found: list[tuple[dict, dict | None]] = []
    for event in state.history:
        if (event["n"] <= max(build.n, request["n"]) or event.get("stage") != stage
                or event.get("branch") != request.get("branch")):
            continue
        if event["type"] == SENDING:
            found.append((event, None))
        elif event["type"] == SENT and found and found[-1][1] is None:
            found[-1] = (found[-1][0], event)
    return found


def refused_since(state: states.State, stage: str, request: Mapping) -> dict | None:
    """The first of the refusals in a row that the sends of `request` end with, or None
    when its newest send was not refused."""
    first = None
    for _sending, sent in reversed(sends(state, stage, request)):
        if sent is None or sent.get("outcome") != REFUSED:
            break
        first = sent
    return first


def standing(state: states.State, stage: str, request: Mapping | None,
             read: cloud_check.Read | None, *, wait_s: float,
             passed_s: Callable[[Mapping], float]) -> Standing:
    """The state of `request` by the log folded in `state` and what its branch held
    (`read`), as the module's docstring says; `passed_s` gives the seconds since a record
    and `wait_s` is how long a session is waited for. With no request it is `none`. A
    request that is done needs no `read`."""
    if request is None:
        return Standing(NONE)
    ended = cloud_check.result_of(state, stage, request)
    made = sends(state, stage, request)
    sending, sent = made[-1] if made else (None, None)
    base = {"request": request, "read": read, "sending": sending, "sent": sent}
    if ended is not None:
        return Standing(DONE, ended=ended, **base)
    if read is None:
        raise ValueError("a request with no result on record needs its branch read")
    if read.state == cloud_check.RESULT:
        return Standing(ANSWERED, **base)
    if read.state == cloud_check.UNUSABLE:
        return Standing(cloud_check.UNUSABLE, **base)
    # A send that started a session, or may have, whatever came after it on record.
    going = [one for one, end in made if end is not None and end.get("outcome") != REFUSED]
    if going:
        since = going[-1]
    elif read.head is None:
        return Standing(UNSENT, **base)
    elif read.head not in {one.get("push_commit") for one, _end in made}:
        since = request
    elif sent is not None:
        return Standing(UNSENT, **base)
    else:
        since = sending
    passed = passed_s(since)
    return Standing(RUNNING if passed < wait_s else DEAD, since=since, passed_s=passed,
                    **base)


__all__ = ["ANSWERED", "Clock", "DEAD", "DONE", "NONE", "REFUSED", "RUNNING", "SENDING",
           "SENT", "STARTED", "Standing", "UNCLEAR", "UNSENT", "refused_since", "sends",
           "standing"]
