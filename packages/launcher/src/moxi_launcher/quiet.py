"""The quiet read: whether a launched session may be acted on now, and if not, why.

Every act on a launched session (a relaunch, an exit, a clear or compact) takes this one
read before it acts, from turns and slots only. A keep-warm nudge reads its own signals
instead (`keepwarm`): it goes exactly while subagents work or holds are open. Each thing
that holds the act is a word, and the words come in this order:

| word | read | holds when |
|---|---|---|
| `turn` | `facts().turn_open` | a turn is open |
| `subagents` | `agents()`: `subagent` or `teammate` entries not final, in `pending`, `running`, `waiting` or `unknown` | any, or the list is incomplete |
| `draft` | `facts().draft`, `facts().unread_box` | a draft is in the prompt box or the host reports a window it cannot read |
| `person` | slot: `pane_use` (copy mode, or an attached client active within `person_s`); every target: a turn no delivery opened, begun or ended within `person_s` | either |
| `unreadable` | any read failed, or `facts().stale` | always |

**The `subagents` words name each live entry**: its description (else its id), kind and
state, and, where turns' stale judgment read one (`last_write_at`), how long ago it last
wrote and when it would read stale (that time plus turns' `STALE_AFTER_S`). Where the
caller says whether keep-warm is on for the session (`keep_warm`), they then say that
keep-warm should have kept the session warm, or that keep-warm is off for it. What to do
(not to message the session or end its shells, since either wakes it) is the act's to say,
in its next step. A list turns could not judge (`Agents`' `judged` false: its endpoint
offers the judgment but knows no transcript to judge by) holds with words that say so,
and never with the keep-warm line: keep-warm read the same unjudged list. Its hold carries
the case `unjudged`; a list not read whole carries `incomplete`.

**What turns judged stale passes.** An entry turns' judgment read stale is listed `idle`
with `last_write_at` set (only a judged `waiting` entry carries one), so it is not live
work and holds nothing. `passed_stale` names those entries, for an act to record which
ones it went past.

**A `shell` entry never counts as live work** in this read, whichever harness reports
it: background shells stop at Claude's exit dialog, or with a clear or compact's stop.
Exit-session reads them itself after this read (`exits.background_shells`), and holds
for them until the session has been idle an hour; park's exit doesn't read them.

**The pane's own output never holds.** `pane_use` also gives the pane's activity, which
any output moves: Claude Code redrawing its spinner and status line, or its exit dialog
drawing itself. It says nothing of a person, so the read takes no account of it.

A caller may leave out the client's activity (`count_activity=False`): park does, since
the person who parks is the one at the panes. Copy mode still holds then, and so does a
turn no delivery opened.

An act the person asked for (`person_asked=True`, or a read judged again by `asked`: a
self relaunch while turns gives its session the person's standing ask) leaves out both
signs of a person: a client's activity and a turn no delivery opened. Copy mode still
holds, as does every other word.

**A turn no delivery opened holds as a person's, whatever way it came.** turns marks such
a turn with `opening` and `command` both None, in `facts().turn` and as a `turn.started`
with no deliveries and no command. That covers a turn typed in the terminal and one sent
by Remote Control, and also a harness wake (a subagent's or shell's completion notice),
which turns does not tell apart; so the words say "a turn no delivery opened", never that
a person was seen.

**Its window counts from the turn's end**, so a person has `person_s` to read the answer
however long the turn ran; while the turn is open, from its start (`facts.turn.started_at`).
A one-off read sees only the open turn. A `Watch` also keeps the time of the latest such
turn from its events (they carry no time, so the time each arrived): its start, then its
end, for the turn open when the watch began too. Where the facts show that turn ended
before its event came, or it ended before the watch began (the caller names it,
`person_turn_number`), its end is `facts.ended_at`, read while the turn number is still that
turn's.

While `turn_open` is true and `turn` is None, turns has not yet tied the turn to its
opener: `turn` holds anyway, and the watch learns whose turn it was from its
`turn.started`.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from moxi import times

from . import slots

log = logging.getLogger("moxi.launcher.quiet")

#: The words, in the order a reading lists them.
WORDS = ("turn", "subagents", "draft", "person", "unreadable")
#: The agent kinds that count as live work; a `shell` never does.
LIVE_KINDS = ("subagent", "teammate")
#: The agent states that count as live work while the agent's notice is not final.
LIVE_STATES = ("pending", "running", "waiting", "unknown")
#: How recent a person's sign must be to hold, in seconds, unless the caller says.
PERSON_S = 120.0
#: Stands for a value `judge` looks up itself.
LOOK: Any = object()
#: The `subagents` hold's cases (`Hold.case`): the list was not read whole, or turns could
#: not judge its `waiting` subagents.
INCOMPLETE, UNJUDGED = "incomplete", "unjudged"
#: The `draft` hold's case when the host knows the box could not be read.
UNREAD_BOX = "unread-box"
#: Why an act went past an entry (`passed_detail`).
PASSED_WHY = "judged stale by turns"


@dataclass(frozen=True)
class Hold:
    """One thing that holds the act: its `word` and the words for a person. `case` tells
    apart holds of one word that call for different next steps (`INCOMPLETE`,
    `UNJUDGED`), else None."""

    word: str
    detail: str
    case: str | None = None

    def __str__(self) -> str:
        return f"{self.word}: {self.detail}"


@dataclass(frozen=True)
class Reading:
    """One quiet read: what was read, and what holds.

    `facts`, `agents` and `pane` are turns' and slots' answers (None where the read
    failed, or for `pane` where there is no slot); `failures` maps each read that failed
    (`facts`, `agents`, `pane`) to its error's words. `person_turn_at` is the end of the
    latest turn no delivery opened that the read knew of, or its start while it is open.
    `at` is the time of the read.
    """

    holds: tuple[Hold, ...]
    facts: Any | None
    agents: Any | None
    pane: Any | None
    failures: Mapping[str, str] = field(default_factory=dict)
    person_turn_at: float | None = None
    at: float = 0.0

    @property
    def quiet(self) -> bool:
        """Whether nothing holds."""
        return not self.holds

    @property
    def first(self) -> Hold | None:
        """The first thing that holds, in `WORDS` order, or None."""
        return self.holds[0] if self.holds else None

    @property
    def words(self) -> tuple[str, ...]:
        return tuple(hold.word for hold in self.holds)

    @property
    def turn_number(self) -> int | None:
        """The turn number the facts read, or None when they were not read."""
        return getattr(self.facts, "turn_number", None)

    def hold(self, word: str) -> Hold | None:
        return next((h for h in self.holds if h.word == word), None)

    @property
    def passed_stale(self) -> list[Any]:
        """The entries turns judged stale in the agents read (`passed_stale`)."""
        return [] if self.agents is None else passed_stale(self.agents)


def person_turn(turn: Any | None) -> bool:
    """Whether an open turn (`facts().turn`, an `OpenTurn`) is one no delivery opened."""
    return (turn is not None and getattr(turn, "opening", None) is None
            and getattr(turn, "command", None) is None)


def person_started(event: Any) -> bool:
    """Whether a `turn.started` event is a turn no delivery opened: no deliveries and no
    command."""
    return not getattr(event, "deliveries", ()) and getattr(event, "command", None) is None


def person_turn_ended(facts: Any | None, number: int | None) -> float | None:
    """When turn `number`, one no delivery opened, ended: the facts' `ended_at` while that
    turn is their latest and no turn is open. None otherwise, and where turns saw no end."""
    if (facts is None or number is None or facts.turn_open
            or getattr(facts, "turn_number", None) != number):
        return None
    return getattr(facts, "ended_at", None)


def live_agents(agents: Any) -> list[Any]:
    """The entries of turns' `Agents` that count as live work."""
    return [a for a in agents.entries if a.kind in LIVE_KINDS and a.final is not True
            and a.state in LIVE_STATES]


def judged(agents: Any) -> bool:
    """Whether turns judged the list's `waiting` subagents: False only when turns says it
    could not (`Agents.judged`); a turns that predates the mark reads True."""
    return getattr(agents, "judged", True) is not False


def unjudged_waiting(live: Sequence[Any]) -> list[Any]:
    """The `waiting` subagents in `live` that turns' judgment did not read: no write read
    and not a fork (a fork is never judged)."""
    return [a for a in live if _unjudged(a)]


def passed_stale(agents: Any) -> list[Any]:
    """The subagent entries turns' judgment read stale: `idle`, not final, with
    `last_write_at` set."""
    return [a for a in agents.entries if a.kind == "subagent" and a.state == "idle"
            and a.final is not True and _last_write(a) is not None]


def passed_detail(entry: Any) -> dict[str, Any]:
    """What a run records of an entry it went past as stale (`passed_stale`)."""
    return {"id": entry.id, "description": getattr(entry, "description", None),
            "last_write_at": _utc(float(entry.last_write_at)), "why": PASSED_WHY}


# -- reading ----------------------------------------------------------------------------


def read(session: Any, *, slot: str | int | None = None, slots_api: Any | None = None,
         person_s: float = PERSON_S, person_turn_at: float | None = None,
         person_turn_number: int | None = None,
         clock: Callable[[], float] = time.time, count_activity: bool = True,
         keep_warm: bool | None = None) -> Reading:
    """Take the whole quiet read of `session` (turns' `Session`) now.

    `slot` is the launch's slot, whose run pane `pane_use` reads (`slots_api` stands in
    for slots' API; with slots not installed the pane read fails and holds `unreadable`).
    `person_turn_at` is the time of the latest turn no delivery opened that the caller's
    watch saw, and `person_turn_number` its number, whose end the facts may give
    (`person_turn_ended`). With `count_activity` false a client's activity holds nothing. `keep_warm`
    says whether keep-warm is on for the session, for the `subagents` words (None: not
    said). A read that fails holds `unreadable`; it never raises.
    """
    failures: dict[str, str] = {}
    facts = _try(failures, "facts", session.facts)
    agents = _try(failures, "agents", session.agents)
    pane = _pane(failures, slot, slots_api)
    person_turn_at = _latest(person_turn_at, person_turn_ended(facts, person_turn_number))
    return judge(facts, agents, pane, failures=failures, person_turn_at=person_turn_at,
                 now=clock(), person_s=person_s, count_activity=count_activity,
                 keep_warm=keep_warm)


def reread_person(last: Reading, *, slot: str | int | None = None,
                  slots_api: Any | None = None, person_s: float = PERSON_S,
                  person_turn_at: float | None = None,
                  clock: Callable[[], float] = time.time) -> Reading:
    """`last` with only the person's signs read again: `pane_use` and the person window,
    the two holds that change with no turns event. The facts and agents are `last`'s."""
    failures = {k: v for k, v in last.failures.items() if k != "pane"}
    pane = _pane(failures, slot, slots_api)
    latest = _latest(last.person_turn_at, person_turn_at)
    return judge(last.facts, last.agents, pane, failures=failures, person_turn_at=latest,
                 now=clock(), person_s=person_s)


def judge(facts: Any | None, agents: Any | None, pane: Any | None, *,
          failures: Mapping[str, str] | None = None, person_turn_at: float | None = None,
          now: float, person_s: float = PERSON_S, count_activity: bool = True,
          person_asked: bool = False, keep_warm: bool | None = None,
          stale_after_s: Any = LOOK) -> Reading:
    """What holds, from what was read: the words in `WORDS` order, each with its words for
    a person. With `count_activity` false a client's activity does not hold; copy mode
    still does. With `person_asked` true neither a client's activity nor a turn no
    delivery opened holds; copy mode still does. `keep_warm` and `stale_after_s` (turns' `STALE_AFTER_S`, looked up when
    not given; None: not known) are for the `subagents` words (`agents_words`)."""
    failures = dict(failures or {})
    holds: list[Hold] = []
    if facts is not None and facts.turn_open:
        if facts.turn is None:
            holds.append(Hold("turn", f"turn {facts.turn_number} is open, not yet tied to "
                                      "what opened it"))
        else:
            holds.append(Hold("turn", f"turn {facts.turn_number} is open"))
    if agents is not None:
        if not agents.complete:
            holds.append(Hold("subagents", "the agent list could not be read whole",
                              INCOMPLETE))
        elif live := live_agents(agents):
            unjudged = not judged(agents) and any(_unjudged(a) for a in live)
            holds.append(Hold("subagents", agents_words(
                live, now=now, keep_warm=keep_warm, stale_after_s=stale_after_s,
                judged=not unjudged), UNJUDGED if unjudged else None))
    if facts is not None and facts.draft:
        holds.append(Hold("draft", "a draft is in the prompt box"))
    elif unread_box := getattr(facts, "unread_box", None):
        holds.append(Hold("draft", unread_box, UNREAD_BOX))
    is_open = facts is not None and person_turn(facts.turn)
    if is_open:
        person_turn_at = _latest(person_turn_at, facts.turn.started_at)
    if person := _person(pane, person_turn_at, now, person_s, is_open=is_open,
                         count_activity=count_activity, person_asked=person_asked):
        holds.append(Hold("person", person))
    if facts is not None and facts.stale:
        failures.setdefault("facts", "the facts moved while they were read (stale)")
    if failures:
        holds.append(Hold("unreadable", "; ".join(f"{k}: {v}" for k, v in failures.items())))
    return Reading(tuple(holds), facts, agents, pane, failures, person_turn_at, now)


def asked(reading: Reading, *, person_s: float = PERSON_S) -> Reading:
    """`reading` judged again, from what it read and at its time, for an act the person
    asked for (`judge`'s `person_asked`): no sign of a person holds it but copy mode."""
    return judge(reading.facts, reading.agents, reading.pane, failures=reading.failures,
                 person_turn_at=reading.person_turn_at, now=reading.at, person_s=person_s,
                 person_asked=True)


def agents_words(live: Sequence[Any], *, now: float, keep_warm: bool | None = None,
                 stale_after_s: Any = LOOK, judged: bool = True) -> str:
    """The `subagents` words for the live entries `live`: how many, then each by its
    description (else its id), kind and state, with the age of its last write and the
    time it would read stale where turns' judgment read a write; then what `keep_warm`
    says (None: nothing).
    `stale_after_s` is turns' `STALE_AFTER_S`, looked up when not given; None leaves the
    stale time out. With `judged` false (turns could not judge the list's `waiting`
    subagents) the words say so, and say nothing of keep-warm."""
    if stale_after_s is LOOK:
        stale_after_s = (turns_stale_after_s()
                         if any(_last_write(a) is not None for a in live) else None)
    named = "; ".join(_entry_words(a, now, stale_after_s) for a in live)
    if not judged:
        waiting = len(unjudged_waiting(live))
        return (f"{len(live)} listed as working: {named}. turns could not judge whether "
                f"the {waiting} waiting subagent{'s' if waiting != 1 else ''} "
                f"{'are' if waiting != 1 else 'is'} stale (its endpoint knows no "
                "transcript for the session), so they count as working, and trying again "
                "won't change that")
    said = f"{len(live)} still working: {named}"
    if keep_warm is True:
        said += "; keep-warm should have kept the session warm"
    elif keep_warm is False:
        said += "; keep-warm is off for this session, so nothing kept it warm"
    return said


def _entry_words(entry: Any, now: float, stale_after_s: float | None) -> str:
    name = getattr(entry, "description", None) or getattr(entry, "id", None) or "(unnamed)"
    said = f'"{name}" ({entry.kind}, {entry.state}'
    wrote = _last_write(entry)
    if wrote is not None:
        said += f", last wrote {_span(now - wrote)} ago"
        if stale_after_s is not None:
            said += f", reads stale at {_shown(wrote + float(stale_after_s))}"
    return said + ")"


def _unjudged(entry: Any) -> bool:
    """A `waiting` subagent with no write read: one turns' judgment did not read."""
    return (entry.kind == "subagent" and entry.state == "waiting"
            and not getattr(entry, "is_fork", False) and _last_write(entry) is None)


def _last_write(entry: Any) -> float | None:
    wrote = getattr(entry, "last_write_at", None)
    if isinstance(wrote, bool) or not isinstance(wrote, (int, float)):
        return None
    return float(wrote)


def turns_stale_after_s() -> float | None:
    """turns' `STALE_AFTER_S`, or None when turns can't be loaded or doesn't export it."""
    from . import first

    try:
        found = getattr(first.turns_api(quiet=True), "STALE_AFTER_S", None)
    except Exception:  # noqa: BLE001  (a turns that can't be read leaves the time out)
        return None
    return float(found) if isinstance(found, (int, float)) else None


def _span(seconds: float) -> str:
    """An age in words: seconds under two minutes, minutes under two hours, else hours
    and minutes."""
    seconds = max(0, int(seconds))
    if seconds < 120:
        return f"{seconds} s"
    if seconds < 7200:
        return f"{seconds // 60} min"
    return f"{seconds // 3600} h {seconds % 3600 // 60} min"


def _utc(at: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime(at))


def _shown(at: float) -> str:
    return times.moment(at, show_seconds=True)


def _person(pane: Any | None, turn_at: float | None, now: float, person_s: float, *,
            is_open: bool = False, count_activity: bool = True,
            person_asked: bool = False) -> str | None:
    if pane is not None and getattr(pane, "pane_id", None) is not None:
        if pane.pane_in_mode:
            return "the pane is in copy mode"
        if person_asked:
            return None
        if (count_activity and pane.client_activity is not None
                and now - pane.client_activity < person_s):
            return f"a client was active {_ago(now, pane.client_activity)} ago"
    if not person_asked and turn_at is not None and now - turn_at < person_s:
        return (f"a turn no delivery opened {'started' if is_open else 'ended'} "
                f"{_ago(now, turn_at)} ago")
    return None


def _ago(now: float, then: float) -> str:
    return f"{max(0, int(now - then))} s"


def _latest(a: float | None, b: float | None) -> float | None:
    return b if a is None else a if b is None else max(a, b)


def _try(failures: dict[str, str], name: str, call: Callable[[], Any]) -> Any | None:
    try:
        return call()
    except Exception as exc:
        failures[name] = _words(exc)
        return None


def _pane(failures: dict[str, str], slot: str | int | None, slots_api: Any | None) -> Any:
    if slot is None:
        return None
    api = slots_api if slots_api is not None else slots.api()
    if api is None:
        failures["pane"] = "slots is not installed"
        return None
    return _try(failures, "pane", lambda: api.pane_use(slot))


def _words(error: BaseException) -> str:
    return str(error) or type(error).__name__


# -- watching ---------------------------------------------------------------------------


class Watch:
    """A session watched for the quiet read.

    Opens turns' `watch()` on the session and reads its events on a thread of its own, so
    a caller can re-read the pane between events (turns' iteration blocks with no bound).
    It keeps the latest turn number, the latest turn it saw end (`ended_number`), the latest
    turn no delivery opened (its number, `person_turn_number`, and its time,
    `person_turn_at`: its end, or its start while it is open),
    and `gone` (the reason, once the session or the watch ended). `wait(seen, timeout)`
    blocks until an event past the count `seen` arrives, or the timeout. Raises turns'
    error when the watch can't start. Close it, or use it as a context manager.

    `person_turn_number` names a turn the caller counts as one no delivery opened, which may
    have ended before the watch began, and `person_turn_at` the time of one an earlier watch saw.
    """

    def __init__(self, session: Any, *, clock: Callable[[], float] = time.time,
                 person_turn_number: int | None = None,
                 person_turn_at: float | None = None):
        self.session = session
        self._clock = clock
        self._watch = session.watch()
        facts = self._watch.facts
        self.facts = facts
        self.turn_number: int | None = getattr(facts, "turn_number", None)
        self.person_turn_number = person_turn_number
        self.person_turn_at = _latest(person_turn_at,
                                      person_turn_ended(facts, person_turn_number))
        #: Whether the turn `person_turn_number` names is open, as far as the watch saw.
        self._person_open = person_turn(getattr(facts, "turn", None))
        if self._person_open:
            self.person_turn_number = self.turn_number
            self.person_turn_at = _latest(self.person_turn_at, facts.turn.started_at)
        #: The number of the latest turn the watch saw end, else None.
        self.ended_number: int | None = None
        self.gone: str | None = None
        self.events = 0
        self._changed = threading.Condition()
        self._thread = threading.Thread(target=self._run, name="launcher-quiet-watch",
                                        daemon=True)
        self._thread.start()

    def __enter__(self) -> Watch:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _run(self) -> None:
        try:
            for event in self._watch:
                self._take(event)
        except Exception as exc:
            log.info("the quiet read's watch ended: %s", exc)
            with self._changed:
                self.gone = self.gone or f"the watch broke: {_words(exc)}"
                self.events += 1
                self._changed.notify_all()
            return
        with self._changed:
            self.gone = self.gone or "the watch ended"
            self._changed.notify_all()

    def _take(self, event: Any) -> None:
        kind = type(event).__name__
        with self._changed:
            if kind == "TurnStarted":
                self.turn_number = event.turn_number
                self._person_open = person_started(event)
                if self._person_open:
                    self.person_turn_number = event.turn_number
                    self.person_turn_at = self._clock()
            elif kind == "TurnEnded":
                self.turn_number = self.ended_number = event.turn_number
                if self._person_open or event.turn_number == self.person_turn_number:
                    self._person_open = False
                    self.person_turn_at = self._clock()
            elif kind == "Gone":
                self.gone = getattr(event, "reason", None) or "gone"
            self.events += 1
            self._changed.notify_all()

    def person_seen(self) -> float | None:
        """The time of the latest turn no delivery opened, for the watch that comes after
        this one: now for a turn this watch never saw end."""
        with self._changed:
            return self._clock() if self._person_open else self.person_turn_at

    def wait(self, seen: int, timeout: float | None) -> int:
        """Block until more than `seen` events have arrived, the watch ended, or `timeout`
        seconds passed; return the count of events now."""
        with self._changed:
            self._changed.wait_for(lambda: self.events > seen or self.gone is not None,
                                   timeout)
            return self.events

    def read(self, *, slot: str | int | None = None, slots_api: Any | None = None,
             person_s: float = PERSON_S) -> Reading:
        """The whole quiet read now, with the person turn this watch saw."""
        return read(self.session, slot=slot, slots_api=slots_api, person_s=person_s,
                    person_turn_at=self.person_turn_at,
                    person_turn_number=self.person_turn_number, clock=self._clock)

    def reread_person(self, last: Reading, *, slot: str | int | None = None,
                      slots_api: Any | None = None, person_s: float = PERSON_S) -> Reading:
        """`last` with the pane and the person window read again (`reread_person`)."""
        return reread_person(last, slot=slot, slots_api=slots_api, person_s=person_s,
                             person_turn_at=self.person_turn_at, clock=self._clock)

    def close(self) -> None:
        self._watch.close()
        self._thread.join(timeout=2)


__all__ = ["INCOMPLETE", "LIVE_KINDS", "LIVE_STATES", "LOOK", "PASSED_WHY", "PERSON_S",
           "UNJUDGED",
           "UNREAD_BOX",
           "WORDS", "Hold", "Reading", "Watch", "agents_words", "asked", "judge",
           "judged", "live_agents", "passed_detail", "passed_stale", "person_started",
           "person_turn", "person_turn_ended", "read", "reread_person", "turns_stale_after_s",
           "unjudged_waiting"]
