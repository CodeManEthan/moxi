"""A session's invocations: one id per firing of a child, and the one end each gets.

A module that starts a child session for a session (a launcher firing a child preset at a
prompt) mints an id for that firing and registers it with the session's endpoint, the
parent's. Everything about the firing carries the id afterwards: the child's report duty,
its announcement, its post, the hold on the prompt and every end. Nothing is matched by
sender or by time.

An invocation is `open` from its registration, `in-flight` from the endpoint's answer to
`report.accepted` until its report is placed or its flight fails, and then ended, with
one end of `ENDS`. Ends reach the endpoint one at a time, from another process
(`report.ended`) or from the endpoint itself (its bounds, a newer firing, a hold's cap),
and the first that reaches an `open` invocation is its end. Once in flight only `passed`
or `undeliverable` ends it; every other end that reaches it, an end for an invocation
already ended, and an end for an id the endpoint does not hold are logged and change
nothing.

The endpoint's own ends:

- `undeliverable` at the flight bound (turns' `report.flight_s`), when no hand-in placed
  the report in time;
- `no-word` at the launch bound the registration names, when neither `launched`, nor
  `report.accepted`, nor an end came in time;
- `superseded`, for an earlier `open` invocation of the same child, when a newer firing
  of a child that lives until its report is registered without `keep_open` (with it, the
  registration finds the earlier invocation `owed`, registers nothing and ends nothing);
- `child-gone`, once `launched` names the child's session: the endpoint finds the child's
  endpoint and watches it, and its `gone` ends the invocation.

A child sends `unchecked` when its report was handed in but no Stop settled it (its turn
or its session ended first, or its check never finished by the time its Stop could refuse
no longer): the report is in the invocation's held copy (`held_copy`).

An end that may place that copy (`COPY_ENDS` reaching an `open` invocation, and
`undeliverable` reaching one in flight) is not taken where it arises when the endpoint
gives `on_copy_end`: `ended` hands it there and answers what it answers, whoever sent it
(the watch, `report.ended`, the life bound or the flight bound). The endpoint decides the
end in one step of its own and takes it with `ended(..., settling=True)`. The timer marks
such an invocation `ending`, so its later passes skip it, and calls `ended` for it once its
lock is released. An `on_copy_end` that raises still ends the invocation: `failed`, with
the error as its reason.

Each end is logged for the session (`invocation.ended`, with the id, the end, the reason,
who sent it and whether it went in flight) and handed to the endpoint's `on_end`, which
tells the session's listeners an `invocation` event. When the endpoint itself ends, every
invocation still open or in flight is logged as `parent-gone` and no event goes out: the
session's `gone` says it.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .results import Gone

log = logging.getLogger("moxi.turns.invocations")

#: Every end an invocation may have.
ENDS = ("passed", "nothing-found", "failed", "undeliverable", "unchecked", "declined",
        "launch-failed", "child-gone", "capped", "superseded", "no-word")
#: The ends that may end an invocation in flight.
FLIGHT_ENDS = ("passed", "undeliverable")
#: The ends that may place an `open` invocation's held copy; `undeliverable` may place an
#: in-flight one's.
COPY_ENDS = ("child-gone", "unchecked", "capped")
#: The states.
OPEN, IN_FLIGHT, ENDED = "open", "in-flight", "ended"
#: The state of an id the endpoint does not hold, as an answer gives it.
UNKNOWN = "unknown"
#: What the log records for an invocation open or in flight when its endpoint ends.
PARENT_GONE = "parent-gone"
#: The lifetime whose newer firing supersedes an earlier open invocation of its child.
UNTIL_REPORT = "until-report"
#: The answer's state for a registration with `keep_open` that found an invocation of the
#: same child still owing its report (`open` or `in-flight`): nothing was registered.
OWED = "owed"
#: The longest invocation id, in characters.
ID_MAX = 128
#: A finished invocation is kept this long, so a late end or a late acceptance is still
#: answered with the end it had; past it the id reads unknown.
KEEP_ENDED_S = 3600.0
#: How often the watch looks for the child's endpoint before it is found, at most.
FIND_EVERY_S = 1.0


@dataclass
class Invocation:
    """One firing, as the endpoint keeps it."""

    id: str
    child: str
    lifetime: str
    #: The `time.monotonic()` time by which some word must come, else `no-word`.
    launch_by: float
    launch_s: float
    #: The open life bound, counted from `launched` and again from each `renew_life`;
    #: None for no bound.
    life_s: float | None = None
    life_by: float | None = None
    #: True once `renew_life` counted the life bound again.
    renewed: bool = False
    state: str = OPEN
    end: str | None = None
    reason: str | None = None
    by: str | None = None
    #: The end as its sender sent it: `end`, unless the endpoint's copy-end step took
    #: another in its place (`ended(..., settling=True, sent=...)`).
    sent: str | None = None
    #: True once it went in flight, whatever it ended with.
    flew: bool = False
    #: The `time.monotonic()` time its flight fails at, while in flight.
    flight_by: float | None = None
    #: True once `launched`, `report.accepted` or an end came.
    word: bool = False
    #: True while the timer has handed its bound's end to `on_copy_end`.
    ending: bool = False
    launch: str | None = None
    child_session: str | None = None
    ended_at: float | None = None

    def answer(self) -> dict[str, Any]:
        """The invocation's state as the wire gives it."""
        return {"state": self.state, "end": self.end}


def check_id(value: Any) -> str:
    """`value` when it is an invocation id: a string of 1 to `ID_MAX` characters with no
    white space. Raises `ValueError`."""
    if not isinstance(value, str) or not value or len(value) > ID_MAX \
            or any(ch.isspace() for ch in value):
        raise ValueError(f"an invocation id is a string of 1 to {ID_MAX} characters with "
                         "no white space")
    return value


class Invocations:
    """The invocations of one session, kept by its endpoint.

    `session()` names the session for the log. `on_end(invocation)` is called once per
    end, outside any lock. `on_copy_end(invocation, end, reason, by)`, when given, takes
    every end that may place the invocation's held copy (`may_place_copy`), outside this
    lock, and answers as `ended` does. `find(session_id)` returns a turns `Session` for the
    child's endpoint, or None (tests pass their own); the default is `client.find`.
    """

    def __init__(self, *, flight_s: float, on_end: Callable[[Invocation], None],
                 on_copy_end: Callable[[str, str, str | None, str | None],
                                       dict[str, Any]] | None = None,
                 session: Callable[[], str | None] = lambda: None,
                 find: Callable[[str], Any] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.flight_s = max(0.0, float(flight_s))
        self._on_end = on_end
        self._on_copy_end = on_copy_end
        self._session = session
        self._find = find
        self._clock = clock
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._held: dict[str, Invocation] = {}
        #: The open watches on children, by invocation id.
        self._watches: dict[str, Any] = {}
        self._timer: threading.Thread | None = None
        self._closed = False

    # -- reads ---------------------------------------------------------------------------

    def get(self, invocation: str) -> Invocation | None:
        with self._lock:
            return self._held.get(invocation)

    def state(self, invocation: str) -> dict[str, Any]:
        with self._lock:
            inv = self._held.get(invocation)
            return inv.answer() if inv is not None else {"state": UNKNOWN, "end": None}

    # -- the calls -----------------------------------------------------------------------

    def register(self, invocation: str, child: str, *, launch_s: float,
                 life_s: float | None = None,
                 lifetime: str = UNTIL_REPORT, keep_open: bool = False) -> bool | str:
        """Register a firing. Under `until-report` an earlier `open` invocation of the
        same child ends `superseded`; one in flight is left to its flight. With
        `keep_open`, under `until-report`, while an invocation of the same child is
        `open` or `in-flight` nothing is registered and nothing ends: the answer is that
        invocation's id, the newest such. True once registered; False, logged, for an id
        already held or an endpoint that has ended."""
        check_id(invocation)
        ended: list[Invocation] = []
        with self._lock:
            if self._closed:
                log.info("invocation.refused session=%s invocation=%s: the endpoint ended",
                         self._session(), invocation)
                return False
            if invocation in self._held:
                log.info("invocation.duplicate session=%s invocation=%s: registered "
                         "twice; the second changes nothing", self._session(), invocation)
                return False
            now = self._clock()
            if keep_open and lifetime == UNTIL_REPORT:
                owed = [held for held in self._held.values()
                        if held.child == child and held.state in (OPEN, IN_FLIGHT)]
                if owed:
                    log.info("invocation.owed session=%s invocation=%s child=%s owed=%s: "
                             "kept open; nothing registered", self._session(),
                             invocation, child, owed[-1].id)
                    return owed[-1].id
            if lifetime == UNTIL_REPORT:
                for earlier in self._held.values():
                    if earlier.child == child and earlier.state == OPEN:
                        self._end(earlier, "superseded", f"a newer firing {invocation}",
                                  "endpoint")
                        ended.append(earlier)
            life = None if life_s is None else max(0.0, float(life_s))
            self._held[invocation] = Invocation(
                invocation, child, lifetime, launch_by=now + max(0.0, launch_s),
                launch_s=max(0.0, launch_s), life_s=life)
            log.info("invocation.registered session=%s invocation=%s child=%s "
                     "launch_s=%s", self._session(), invocation, child, launch_s)
            self._start_timer()
            self._cond.notify_all()
        self._tell(ended)
        return True

    def accepted(self, invocation: str) -> dict[str, Any]:
        """`report.accepted`: an `open` invocation goes in flight and answers
        `in-flight`; one in flight answers it again; one ended answers its end; an id not
        held answers `unknown`, logged."""
        with self._lock:
            inv = self._held.get(invocation)
            if inv is None:
                log.info("invocation.unknown session=%s invocation=%s: report.accepted "
                         "for an id not held", self._session(), invocation)
                return {"state": UNKNOWN, "end": None}
            inv.word = True
            if inv.state == OPEN:
                inv.state = IN_FLIGHT
                inv.flew = True
                inv.flight_by = self._clock() + self.flight_s
                log.info("invocation.in-flight session=%s invocation=%s child=%s",
                         self._session(), invocation, inv.child)
                self._cond.notify_all()
            elif inv.state == ENDED:
                log.info("invocation.late session=%s invocation=%s: report.accepted after "
                         "its end %s", self._session(), invocation, inv.end)
            return inv.answer()

    def ended(self, invocation: str, end: str, reason: str | None = None, *,
              by: str | None = None, tell: bool = True,
              settling: bool = False, sent: str | None = None) -> dict[str, Any]:
        """An end reaching the endpoint. Answers `{taken, state, end}`: `taken` true when
        this end is the invocation's end. With `tell` false an end taken is not handed to
        `on_end` here: the caller decides it inside a step of its own (under its own
        lock) and calls `tell_end` once that step is done. An end that may place the held
        copy goes to `on_copy_end`, which tells it itself, unless `settling` is true: the
        end `on_copy_end` decided, taken here, `sent` naming the end it was decided from.
        Raises `ValueError` for an end not in `ENDS`."""
        if end not in ENDS:
            raise ValueError(f"{end!r} is not an end; use {', '.join(ENDS)}")
        if not settling and self._on_copy_end is not None \
                and self.may_place_copy(invocation, end):
            return self._copy_end(invocation, end, reason, by)
        with self._lock:
            inv = self._held.get(invocation)
            if inv is None:
                log.info("invocation.unknown session=%s invocation=%s end=%s by=%s: an "
                         "end for an id not held", self._session(), invocation, end, by)
                return {"taken": False, "state": UNKNOWN, "end": None}
            inv.word = True
            if inv.state == ENDED or (inv.state == IN_FLIGHT and end not in FLIGHT_ENDS):
                log.info("invocation.duplicate session=%s invocation=%s end=%s by=%s "
                         "reason=%s: it is %s%s; this changes nothing", self._session(),
                         invocation, end, by, reason, inv.state,
                         f" ({inv.end})" if inv.end else "")
                return {"taken": False, **inv.answer()}
            self._end(inv, end, reason, by, sent=sent)
        if tell:
            self._tell([inv])
        return {"taken": True, **inv.answer()}

    def may_place_copy(self, invocation: str, end: str) -> bool:
        """Whether `end` reaching `invocation` now may place its held copy: one of
        `COPY_ENDS` for an `open` invocation, `undeliverable` for one in flight."""
        with self._lock:
            inv = self._held.get(invocation)
            if inv is None or self._closed:
                return False
            return (inv.state == OPEN and end in COPY_ENDS) \
                or (inv.state == IN_FLIGHT and end == "undeliverable")

    def _copy_end(self, invocation: str, end: str, reason: str | None,
                  by: str | None) -> dict[str, Any]:
        """Hand an end that may place the held copy to `on_copy_end`. One that raises
        still ends the invocation, `failed` with the error as its reason."""
        try:
            return self._on_copy_end(invocation, end, reason, by)
        except Exception as exc:                    # a fault there never keeps it open
            log.exception("invocation.copy-end-failed session=%s invocation=%s end=%s",
                          self._session(), invocation, end)
            failed = f"placing its held copy failed: {exc}"
            with self._lock:
                inv = self._held.get(invocation)
                if inv is None or inv.state == ENDED:
                    return {"taken": False, "state": UNKNOWN if inv is None else inv.state,
                            "end": None if inv is None else inv.end}
                self._end(inv, "failed", failed, "endpoint")
            self._tell([inv])
            return {"taken": True, **inv.answer()}

    def tell_end(self, invocation: str) -> None:
        """Hand an end taken with `tell` false to `on_end`, outside this lock."""
        with self._lock:
            inv = self._held.get(invocation)
            if inv is None or inv.state != ENDED:
                return
        self._tell([inv])

    def launched(self, invocation: str, launch: str | None, *,
                 session_id: str | None = None) -> dict[str, Any]:
        """`launched`: the child's launch has its id. Records it and, with the child's
        session id, watches the child's endpoint. Answers `{taken, state, end}`; `taken`
        false, logged, for an id not held, an invocation already ended (whose launcher
        then ends what it launched) or a second `launched`."""
        start_watch = False
        with self._lock:
            inv = self._held.get(invocation)
            if inv is None:
                log.info("invocation.unknown session=%s invocation=%s: launched for an id "
                         "not held", self._session(), invocation)
                return {"taken": False, "state": UNKNOWN, "end": None}
            inv.word = True
            if inv.state == ENDED or inv.launch is not None or inv.child_session is not None:
                log.info("invocation.duplicate session=%s invocation=%s launch=%s: "
                         "launched when it is %s%s; this changes nothing",
                         self._session(), invocation, launch, inv.state,
                         " and already launched" if inv.state != ENDED else "")
                return {"taken": False, **inv.answer()}
            inv.launch = launch
            inv.child_session = session_id
            self._count_life(inv)
            log.info("invocation.launched session=%s invocation=%s launch=%s child_session"
                     "=%s", self._session(), invocation, launch, session_id)
            start_watch = session_id is not None
            self._cond.notify_all()
        if start_watch:
            threading.Thread(target=self._watch, args=(inv, session_id), daemon=True,
                             name="turns-invocation-watch").start()
        return {"taken": True, **inv.answer()}

    def renew_life(self, invocation: str, *, check_only: bool = False) -> dict[str, Any]:
        """`invocation.renew_life`: the child's time limit started again, so the life bound
        of its `open`, launched invocation counts its whole length again from now. Answers
        `{taken, state, end}`; `taken` false, changing nothing, for an invocation in
        flight, ended, unknown, not launched yet or with no life bound, and for one whose
        bound has just passed. With `check_only` it changes nothing whatever it finds: a
        child asks it so to learn that this endpoint takes the call."""
        with self._lock:
            inv = self._held.get(invocation)
            if inv is None:
                return {"taken": False, "state": UNKNOWN, "end": None}
            if check_only or inv.state != OPEN or inv.ending or inv.life_by is None:
                return {"taken": False, **inv.answer()}
            self._count_life(inv)
            inv.renewed = True
            log.info("invocation.life-renewed session=%s invocation=%s life_s=%g",
                     self._session(), invocation, inv.life_s)
            self._cond.notify_all()
            return {"taken": True, **inv.answer()}

    def _count_life(self, inv: Invocation) -> None:
        """Under the lock: the life bound of `inv`, when it has one, counts from now."""
        if inv.life_s is not None:
            inv.life_by = self._clock() + inv.life_s

    def close(self, reason: str | None = None) -> list[str]:
        """The endpoint ends: every invocation open or in flight is logged
        `parent-gone`, the watches close and the timer stops. No `on_end` is called.
        Answers the ids it logged `parent-gone`; none once closed."""
        gone: list[str] = []
        with self._lock:
            if self._closed:
                return gone
            self._closed = True
            for inv in self._held.values():
                if inv.state != ENDED:
                    gone.append(inv.id)
                    inv.state, inv.end, inv.by = ENDED, PARENT_GONE, "endpoint"
                    inv.reason = reason
                    inv.ended_at = self._clock()
                    self._log_end(inv)
            watches, self._watches = list(self._watches.values()), {}
            self._cond.notify_all()
        for watch in watches:
            _close(watch)
        return gone

    def wait(self, invocation: str, timeout: float | None) -> dict[str, Any]:
        """Wait until the invocation is ended or `timeout` passes; its state then."""
        deadline = None if timeout is None else self._clock() + timeout
        with self._lock:
            while True:
                inv = self._held.get(invocation)
                if inv is None or inv.state == ENDED or self._closed:
                    break
                left = None if deadline is None else deadline - self._clock()
                if left is not None and left <= 0:
                    break
                self._cond.wait(left)
            return inv.answer() if inv is not None else {"state": UNKNOWN, "end": None}

    # -- inside --------------------------------------------------------------------------

    def _end(self, inv: Invocation, end: str, reason: str | None, by: str | None, *,
             sent: str | None = None) -> None:
        """Under the lock: give `inv` its one end, decided from `sent` when another end
        was sent."""
        inv.state, inv.end, inv.reason, inv.by = ENDED, end, reason, by
        inv.sent = sent or end
        inv.flight_by = None
        inv.ending = False
        inv.ended_at = self._clock()
        self._log_end(inv)
        watch = self._watches.pop(inv.id, None)
        if watch is not None:
            threading.Thread(target=_close, args=(watch,), daemon=True,
                             name="turns-invocation-unwatch").start()
        self._cond.notify_all()

    def _log_end(self, inv: Invocation) -> None:
        log.info("invocation.ended session=%s invocation=%s child=%s end=%s by=%s "
                 "in_flight=%s reason=%s", self._session(), inv.id, inv.child, inv.end,
                 inv.by, inv.flew, inv.reason)

    def _tell(self, ended: list[Invocation]) -> None:
        for inv in ended:
            try:
                self._on_end(inv)
            except Exception:                       # a fault there never loses an end
                log.exception("telling the end of invocation %s failed", inv.id)

    def _start_timer(self) -> None:
        """Under the lock: the one thread that ends invocations at their bounds."""
        if self._timer is None:
            self._timer = threading.Thread(target=self._run_timer, daemon=True,
                                           name="turns-invocations")
            self._timer.start()

    def _run_timer(self) -> None:
        while True:
            ended: list[Invocation] = []
            # Bound ends that may place the held copy, handed on once the lock is released.
            copying: list[tuple[Invocation, str, str]] = []
            with self._lock:
                if self._closed:
                    return
                now = self._clock()
                nearest = None
                for inv in list(self._held.values()):
                    if inv.ending:
                        continue
                    if inv.state == IN_FLIGHT and inv.flight_by is not None:
                        if now >= inv.flight_by:
                            self._bound_end(inv, "undeliverable", "no hand-in within the "
                                            f"flight bound of {self.flight_s:g} s", ended,
                                            copying)
                            continue
                        nearest = _soonest(nearest, inv.flight_by)
                    elif inv.state == OPEN and not inv.word:
                        if now >= inv.launch_by:
                            self._end(inv, "no-word", "no word within the launch bound of "
                                      f"{inv.launch_s:g} s", "endpoint")
                            ended.append(inv)
                            continue
                        nearest = _soonest(nearest, inv.launch_by)
                    elif inv.state == OPEN and inv.life_by is not None:
                        if now >= inv.life_by:
                            since = ("counted again when its time limit started again"
                                     if inv.renewed else "from launch")
                            self._bound_end(inv, "capped", "the life bound of "
                                            f"{inv.life_s:g} s {since} passed", ended,
                                            copying)
                            continue
                        nearest = _soonest(nearest, inv.life_by)
                    elif inv.state == ENDED and inv.ended_at is not None:
                        if now - inv.ended_at > KEEP_ENDED_S:
                            del self._held[inv.id]
                        else:
                            nearest = _soonest(nearest, inv.ended_at + KEEP_ENDED_S)
                if not ended and not copying:
                    self._cond.wait(None if nearest is None else max(0.0, nearest - now))
            self._tell(ended)
            for inv, end, reason in copying:
                try:
                    self.ended(inv.id, end, reason, by="endpoint")
                finally:
                    with self._lock:
                        inv.ending = False      # not ended: its bounds count again

    def _bound_end(self, inv: Invocation, end: str, reason: str,
                   ended: list[Invocation],
                   copying: list[tuple[Invocation, str, str]]) -> None:
        """Under the lock: the timer's end at a bound, taken now, or marked `ending` and
        left for `on_copy_end` when the endpoint gives one."""
        if self._on_copy_end is None:
            self._end(inv, end, reason, "endpoint")
            ended.append(inv)
            return
        inv.ending = True
        copying.append((inv, end, reason))

    def _watch(self, inv: Invocation, session_id: str) -> None:
        """Find the child's endpoint and watch it; its `gone` ends the invocation
        `child-gone`. Looks for it within the invocation's launch bound from now."""
        find = self._find
        if find is None:
            from .client import find as client_find

            def find(sid: str):
                return client_find(session_id=sid)
        deadline = self._clock() + inv.launch_s
        session = None
        delay = 0.1
        while session is None:
            with self._lock:
                if inv.state == ENDED or self._closed:
                    return
            try:
                session = find(session_id)
            except Exception as exc:                # a finder fault is a miss, logged
                log.info("invocation %s: finding child session %s failed: %s", inv.id,
                         session_id, exc)
            if session is not None:
                break
            left = deadline - self._clock()
            if left <= 0:
                self.ended(inv.id, "child-gone", f"the child's endpoint (session "
                           f"{session_id}) never came up", by="endpoint")
                return
            time.sleep(min(delay, left))
            delay = min(delay * 2, FIND_EVERY_S)
        try:
            watch = session.watch()
        except Exception as exc:
            _close(session)
            self.ended(inv.id, "child-gone", f"the child's endpoint could not be watched: "
                       f"{exc}", by="endpoint")
            return
        finally:
            _close(session)
        with self._lock:
            if inv.state == ENDED or self._closed:
                _close(watch)
                return
            self._watches[inv.id] = watch
        reason = "the child's endpoint went away"
        try:
            for event in watch:
                if isinstance(event, Gone):
                    reason = getattr(event, "reason", None) or reason
                    break
        except Exception as exc:
            reason = f"the child's endpoint was lost: {exc}"
        with self._lock:
            mine = self._watches.pop(inv.id, None) is watch
        if mine:
            self.ended(inv.id, "child-gone", reason, by="endpoint")


def _soonest(a: float | None, b: float) -> float:
    return b if a is None else min(a, b)


def _close(thing: Any) -> None:
    try:
        thing.close()
    except Exception as exc:
        log.debug("closing %r failed: %s", thing, exc)


__all__ = ["COPY_ENDS", "ENDS", "FLIGHT_ENDS", "OPEN", "IN_FLIGHT", "ENDED", "UNKNOWN",
           "OWED", "PARENT_GONE", "UNTIL_REPORT", "ID_MAX", "Invocation", "Invocations", "check_id"]
