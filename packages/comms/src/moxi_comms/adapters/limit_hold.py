"""The limit hold: while a session's model fails, comms hands it no mail.

An adapter arms the hold from a turn's end that says the model made no request (a turn
ended synthetic: a usage limit, an overloaded API), and its own rule for when that is.
While the hold stands, the adapter hands in nothing, plain mail or mail sent to steer
alike: the mail waits in its queue, and its rows wait at the daemon. The hold ends:

    a turn ends answer       the hold and its episode end; the steps start again
    its deadline passes      the hold clears and the adapter makes one probe (one
                             digest, or one release point); the episode stays open,
                             and the next arming takes the next step

The deadline is the stated reset, when the turn's end gives one in the future;
otherwise a step that starts at `FIRST_S` and doubles to `MAX_S`. An episode runs from
its first arming to the turn that ends `answer`; its notice goes once, to the session's
directors, else to the queue owner, and never carries a message's text.

`LimitHold` holds the hold's state and its notice. The adapter calls it under its own
lock, and says itself when the deadline may end the hold (no turn open, and its own
guards).
"""

from __future__ import annotations

import threading
import time

from .. import teller

#: The first backoff step of a limit hold with no stated reset, in seconds.
FIRST_S = 60.0
#: The longest backoff step of a limit hold with no stated reset, in seconds.
MAX_S = 1800.0
#: What the notice says of the turn that armed the hold, unless the adapter says more.
NO_REQUEST = "with no model request"


def moment(epoch: float) -> str:
    """A wall time as the operator reads it."""
    from moxi import times

    return times.moment(epoch)


class LimitHold:
    """One session's limit hold.

    `clock` is the monotonic clock the deadline is read on, and `wall` the wall clock a
    stated reset is compared with. `first_s` and `max_s` are the backoff's bounds.
    `name()` and `directors()` are read when the notice goes: the session's name, and
    who is told. `on_change(standing)` is called when the hold is set or cleared. `log`
    is the adapter's logger, which writes the hold's lines."""

    def __init__(self, *, log, name, directors, clock=time.monotonic, wall=time.time,
                 first_s: float = FIRST_S, max_s: float = MAX_S, on_change=None):
        self.log = log
        self._name = name
        self._directors = directors
        self._clock = clock
        self._wall = wall
        self.first_s = first_s
        self.max_s = max_s
        self._on_change = on_change or (lambda standing: None)
        #: The deadline on `clock`, the kind and words of the turn's end that armed
        #: it, the episode's start (wall seconds), the next backoff step and whether
        #: the episode's notice was told. The episode stays open after its deadline
        #: passes.
        self.deadline: float | None = None
        self.kind: str | None = None
        self.words: str | None = None
        self.started: float | None = None
        self.step: float = first_s
        self.notified = False
        self.resets_at: float | None = None
        #: What the notice says of the turn that armed it.
        self.why = NO_REQUEST
        #: The turn the standing hold was armed for, so the same turn's second report
        #: does not arm it again.
        self.armed_turn_id: str | None = None

    @property
    def standing(self) -> bool:
        """Whether the hold stands (no mail is handed in)."""
        return self.deadline is not None

    def passed(self) -> bool:
        """Whether the standing hold's deadline has passed."""
        return self.deadline is not None and self._clock() >= self.deadline

    def arm(self, *, error_kind, error, resets_at, turn_id=None,
            tells: bool, why: str = NO_REQUEST) -> None:
        """Arm the hold. A stated reset in the future is the deadline; a past one
        counts as none stated, as does none, and takes the backoff step. One turn arms
        it once: a turn whose end is reported twice, in either order, by its id. `tells`
        says whether mail waits behind the hold, so the episode's notice goes now; `why`
        is what the notice says of the turn's end."""
        if (self.deadline is not None and self.started is not None
                and turn_id == self.armed_turn_id):
            return
        self.armed_turn_id = turn_id
        now_wall = self._wall()
        if self.started is None:
            self.started = now_wall
            self.step = self.first_s
            self.notified = False
        self.kind = error_kind
        self.words = error
        self.why = why
        self.resets_at = resets_at if resets_at and resets_at > now_wall else None
        if self.resets_at is not None:
            self.deadline = self._clock() + (self.resets_at - now_wall)
        else:
            step = min(max(self.step, 0.0), self.max_s)
            self.deadline = self._clock() + step
            self.step = min(step * 2 if step else self.first_s, self.max_s)
        self._on_change(standing=True)
        self.log.info("limit hold for %s: kind %s, %s", self._name(), error_kind, error)
        if tells:
            self.notify()

    def end_episode(self) -> None:
        """A turn ended `answer`: the hold and its episode end."""
        self.deadline = None
        self.started = None
        self.resets_at = None
        self.armed_turn_id = None
        self.step = self.first_s
        self.notified = False
        self._on_change(standing=False)

    def clear(self) -> None:
        """The deadline passed and the adapter makes its probe: the hold clears, and the
        episode stays open."""
        self.deadline = None
        self.armed_turn_id = None
        self._on_change(standing=False)

    def notify(self) -> None:
        """Tell the session's directors (else the queue owner) once per episode, on a
        short worker thread. Never carries a message's text."""
        if self.notified or self.started is None:
            return
        self.notified = True
        name = self._name() or "the session"
        kind = self.kind or "an API error"
        words = f": {self.words}" if self.words else ""
        if self.resets_at is not None:
            when = f"it resets at {moment(self.resets_at)}"
        else:
            deadline_wall = self._wall() + max(self.deadline - self._clock(), 0.0) \
                if self.deadline is not None else self._wall()
            when = (f"no reset stated; it tries again at {moment(deadline_wall)}, "
                    f"backing off to every {self.max_s / 60:g} min")
        text = (f"comms holds mail for {name}: its turn ended on {kind}{words} "  # noqa: MX7 -- `when` is already a times.moment reading
                f"{self.why}, and {when}. A successful request ends the hold sooner.")  # noqa: MX7 -- `when` is already a times.moment reading
        self.log.info("%s", text)
        directors = tuple(self._directors() or ())
        key = ("limit-hold", str(name), str(int(self.started)))
        log = self.log

        def tell() -> None:
            try:
                if directors:
                    teller.tell("comms", "comms-notices", key, directors, text)
                else:
                    teller.tell("comms", "comms-notices", key, None, text,
                                to_queue_owner=True)
            except Exception:  # noqa: BLE001
                log.exception("telling the limit hold for %s failed", name)

        threading.Thread(target=tell, daemon=True, name="comms-limit-hold").start()


__all__ = ["FIRST_S", "LimitHold", "MAX_S", "NO_REQUEST", "moment"]
