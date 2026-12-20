"""The turn ledger: one per endpoint, the one place idle and ran are read from.

The adapter feeds it every main-loop turn start and end with the harness's turn id, and
says which delivery a turn took (the tie, per harness). `facts()`, an only-if-idle
delivery's preconditions and every `wait_ended` read it; nothing reads a timer, a status
line or a guess from outside the session.

`turn_number` is the current session's count of main-loop turns started. A new session id
(a `/clear`, a resume into another session) starts it again at 0, so it answers "has this
session run a turn". `version` moves on every change, a new session id included, so a
delivery that checked one reading and lands at another knows the ledger moved under it.

`ended_at` is the wall-clock time (Unix seconds) the ledger recorded the end of the current
session's last main-loop turn. It is None before the first end at this session id, and a new
session id clears it. A turn closed without its end (a missed end, closed at the next
turn's start) leaves it as it was: that end has no time the ledger saw.

The ledger holds no lock of its own: the endpoint's lock guards it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Reading:
    """One read of the ledger."""

    version: int
    session_id: str | None
    turn_number: int
    turn_open: bool
    turn_id: str | None
    ended_at: float | None = None


@dataclass
class Turn:
    """One main-loop turn, open or ended."""

    turn_id: str | None
    session_id: str | None
    #: The delivery that opened the turn, or None (the person's own turn, or a turns
    #: command's turn when `command` is set).
    delivery_id: str | None = None
    #: The deliveries steered into the turn, in the order taken.
    steered: list[str] = field(default_factory=list)
    #: The session's turn number this turn took when it opened.
    turn_number: int = 0
    #: The wall-clock time (Unix seconds) the ledger opened the turn. A turn held for its
    #: tie keeps it once tied. For a carried turn it is the time of the carry, not of the
    #: turn's start.
    started_at: float = 0.0
    #: The turns command the harness ran this turn for (`compact`), or None.
    command: str | None = None
    outcome: str | None = None
    #: The turn's final text as the harness gave it at its end, or None where it gave none.
    answer: str | None = None
    #: The harness's error for this turn, or None where it gave none.
    error: str | None = None
    #: Whether the turn ended on a synthetic reply with no real model request.
    synthetic: bool = False
    #: The API error's kind for a synthetic turn, or None.
    error_kind: str | None = None
    #: The limit's stated reset for a synthetic turn (Unix seconds), or None.
    resets_at: float | None = None
    #: The ACP stop reason for this turn, or None on another transport.
    stop_reason: str | None = None
    #: The turn's events wait for a decision about which delivery, if any, it took:
    #: the ledger has it open or ended, `watch()` has not seen it yet.
    held: bool = False
    #: Whether a held turn's end has been recorded (its `TurnEnded` waits too).
    ended_held: bool = False
    #: The harness was told the turn may end (a Codex Stop answered unblocked). The turn
    #: stays open until the harness says it ended, but takes no more steers.
    ending: bool = False
    #: The turn was opened at a carry (`Endpoint.turn_carried`): a load of the harness's
    #: plugin took it over from an earlier load, and its start was never seen here.
    carried: bool = False
    #: True when the person's own prompt opened or joined this turn.
    own: bool = False
    #: The turn's visible assistant text captured at its end for asking `turn` rows, or
    #: None when none was read.
    reply_text: str | None = None
    #: The `id()`s of `turn` rows that asked for `reply_text` at this turn's end.
    reply_text_askers: frozenset[int] = field(default_factory=frozenset, repr=False)
    #: When each steer that started the run limit's seconds again did so (wall clock), by
    #: delivery id. A steer the harness does not take is removed from it.
    limit_restarts: dict[str, float] = field(default_factory=dict, repr=False)

    @property
    def limit_started_at(self) -> float | None:
        """The latest time the run limit's seconds started again in this turn, or None
        when they count from `started_at`."""
        return max(self.limit_restarts.values(), default=None)


class TurnLedger:
    def __init__(self, session_id: str | None = None):
        self.version = 0
        self.session_id = session_id
        self.earlier: list[str] = []
        self.turn_number = 0
        self.open: Turn | None = None
        self.ended_at: float | None = None

    def read(self) -> Reading:
        return Reading(self.version, self.session_id, self.turn_number, self.open is not None,
                       self.open.turn_id if self.open else None, self.ended_at)

    def new_session(self, session_id: str | None) -> bool:
        """The session's id is now `session_id`. True when it changed."""
        if not session_id or session_id == self.session_id:
            return False
        if self.session_id is None:
            # The first id this launch learns (on Claude Code the runner sends it once the
            # endpoint is up, and a turn may already have started): the same session, so
            # its count stands and any open turn joins it.
            self.session_id = session_id
            if self.open is not None and self.open.session_id is None:
                self.open.session_id = session_id
            self.version += 1
            return True
        if self.session_id not in self.earlier:
            self.earlier.append(self.session_id)
        self.session_id = session_id
        self.turn_number = 0
        self.ended_at = None
        self.version += 1
        return True

    def started(self, turn_id: str | None, delivery_id: str | None, *,
                held: bool = False, command: str | None = None,
                own: bool = False) -> tuple[Turn | None, Turn]:
        """A main-loop turn started. Returns `(previous, turn)`: `previous` is a turn left
        open without an end (a missed end), which this closes with outcome `error`.
        `held`: the turn's events wait for the tie. `command`: the turns command the
        harness runs this turn for. `own`: the person's own prompt opened the turn."""
        previous = None
        if self.open is not None:
            previous = self.open
            previous.outcome = "error"
        self.turn_number += 1
        self.open = Turn(turn_id, self.session_id, delivery_id, held=held,
                         turn_number=self.turn_number, started_at=time.time(),
                         command=command, own=own)
        self.version += 1
        return previous, self.open

    def steered_into(self, delivery_id: str) -> Turn | None:
        """A delivery was steered into the open turn. The turn, or None when none is open
        or the open one is ending."""
        if self.open is None or self.open.ending:
            return None
        self.open.steered.append(delivery_id)
        return self.open

    def ending(self) -> Turn | None:
        """The open turn may end at any moment: it stays open and takes no more steers.
        The turn, or None when none is open. The reading does not change, so `version`
        does not move."""
        if self.open is not None:
            self.open.ending = True
        return self.open

    def ended(self, outcome: str) -> Turn | None:
        """The open turn ended with `outcome`. The turn, or None when none was open."""
        turn = self.open
        if turn is None:
            return None
        turn.outcome = outcome
        self.open = None
        self.ended_at = time.time()
        self.version += 1
        return turn


__all__ = ["Reading", "Turn", "TurnLedger"]
