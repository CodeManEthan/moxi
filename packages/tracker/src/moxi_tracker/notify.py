"""Asks to be told once of a change: `leaves:NAME`, `arrives:NAME`, `driving` or `awake`.

A switched-on agent asks for itself, under its comms name, for at most `MAX_HOURS`. The
ask is kept in the store with the moment it was made and its last hour.

**The pass** (`run_pass`) ends and tells asks, in two steps. Ending: an open ask ends at
the first change of its kind whose own time (the `at` of the reading or word that
completed it) is after the ask was made and no later than its last hour, and that
arrived by that last hour; else when its hours run out. The end is written into the
store with the ask once, under the store's write lock, before anything is sent. Telling:
each ended ask not yet handed over is told to its agent through comms' teller, under
the tracker's reserved send-only name, keyed by the ask, so two passes side by side
tell it once. The teller tries it for `TELL_BOUND_S`. An ask whose last hour is more
than `TELL_BOUND_S` past by the time a pass could tell it (the switch was off, say, or
comms was missing) is ended all the same but told to no one. Every report that comes in
runs the pass, and so does the timer behind `notify.enabled`.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass

from moxi import exit as codes
from moxi import modules, times
from moxi import store as sqlite_store
from moxi.config import ConfigError
from moxi.paths import UnfencedTest

from . import answers, reports, settings, store

#: The longest an ask waits, in hours.
MAX_HOURS = 72
DEFAULT_HOURS = 24
#: How long an ended ask is listed by `notify list --ended`, in days.
ENDED_DAYS = 30
#: The comms interface whose teller takes `bound_s` and `retry_reserved`.
COMMS_INTERFACE = 4
KINDS = ("arrives", "awake", "driving", "leaves")
#: The fact each kind waits on.
FACT = {"arrives": "place", "awake": "asleep", "driving": "driving", "leaves": "place"}
ENABLE_COMMAND = "moxi config set tracker notify.enabled true"
#: The module and the send-only name every telling goes under.
MODULE = "tracker"
SENDER = "tracker"
#: How long the teller tries one telling, seconds.
TELL_BOUND_S = 86400
#: A change that arrived this long after its own time is told as late, seconds.
LATE_S = 300

_COMMS_NAME_ENV = "MOXI_COMMS_NAME"  # noqa: MX2 -- read the external stamp without comms
_DAY_S = 86400
_HOUR_S = 3600


class Unavailable(Exception):
    """comms can't tell anyone, so the command does nothing."""


@dataclass(frozen=True)
class Ask:
    ask_id: int
    kind: str
    place: str | None
    agent: str
    made: float
    until: float
    ended: float | None = None
    ended_by: str | None = None
    change_at: float | None = None
    change_arrived: float | None = None
    told: float | None = None

    @property
    def words(self) -> str:
        """What the ask waits for, in a few words."""
        if self.kind == "leaves":
            return f"leaves {self.place}"
        if self.kind == "arrives":
            return f"arrives at {self.place}"
        return "starts driving" if self.kind == "driving" else "wakes up"


def parse_kind(text: str) -> tuple[str, str | None]:
    """`leaves:NAME`, `arrives:NAME`, `driving` or `awake` as its kind and place."""
    kind, colon, name = text.partition(":")
    if kind in ("leaves", "arrives"):
        if not colon:
            raise ValueError(f"give the place: {kind}:NAME")
        return kind, reports.place_name(name)
    if kind in ("driving", "awake") and not colon:
        return kind, None
    raise ValueError("ask for leaves:NAME, arrives:NAME, driving or awake")


def hours(value: float) -> float:
    """An ask's hours: more than 0 and at most `MAX_HOURS`."""
    result = reports.number(value, "--within-hours", minimum=0, maximum=MAX_HOURS)
    if result <= 0:
        raise ValueError(f"--within-hours must be more than 0 and at most {MAX_HOURS}")
    return result


def agent_name() -> str:
    """The comms name a switched-on agent is told under."""
    name = os.environ.get(_COMMS_NAME_ENV, "").strip()
    if not name:
        raise ValueError("this launch has no comms name, so nothing could tell it")
    return name


def comms():
    """comms' teller, or raise `Unavailable` with what the person can do."""
    found = modules.load("comms", interface=COMMS_INTERFACE)
    if found.state == modules.ABSENT:
        raise Unavailable("comms isn't installed, so the tracker can tell no one. "
                          "Install it with moxi install comms")
    api = found.api if found.ok else None
    if api is None or not all(callable(getattr(api, name, None))
                              for name in ("retry_told", "tell", "told_records")):
        why = f" ({found.reason})" if found.reason else ""
        raise Unavailable(f"comms can't tell anyone from here{why}. Update it with "
                          "moxi install comms")
    return api


def key(ask: Ask) -> tuple[str, ...]:
    """The teller's key for one ask; the moment it was made keeps a remade store's ids apart."""
    return ("ask", str(ask.ask_id), repr(ask.made))


def ending(ask: Ask, changes: list[answers.Change], arrived: dict[int, float],
           *, now: float) -> tuple[str, float | None, float | None] | None:
    """What ends `ask` by `now`: ("change", its time, its arrival), ("hours", None, None),
    or None while it waits."""
    before: dict[str, object] = {}
    fact = FACT[ask.kind]
    for change in changes:
        previous = before.get(change.name)
        value = before[change.name] = change.fact.value
        at = change.fact.changed
        came = arrived.get(change.fact.by, at)
        if (change.name != fact or not ask.made < at <= ask.until or came > ask.until
                or not _matches(ask, previous, value)):
            continue
        return "change", at, came
    if now >= ask.until:
        return "hours", None, None
    return None


def _matches(ask: Ask, previous, value) -> bool:
    if ask.kind == "leaves":
        return previous == ask.place and value != ask.place
    if ask.kind == "arrives":
        return value == ask.place
    if ask.kind == "driving":
        return value is True
    return value is False


_PAST = {"leaves": "left {place}", "arrives": "arrived at {place}",
         "driving": "started driving", "awake": "woke up"}


def message(ask: Ask, *, now: float) -> str:
    """The one line told: only the change asked about, its time and age, or the hours."""
    past = _PAST[ask.kind].format(place=ask.place)
    if ask.ended_by == "change":
        text = (f"tracker, ask {ask.ask_id}: the person {past} at "
                f"{times.moment(ask.change_at)} ({times.duration(now - ask.change_at)} ago)")
        if ask.change_arrived - ask.change_at >= LATE_S:
            text += (f"; this arrived "
                     f"{times.duration(ask.change_arrived - ask.change_at)} later")
        return text + "."
    return (f"tracker, ask {ask.ask_id}: no report that the person {past} had arrived by "
            f"{times.moment(ask.until)}, when the ask ran out.")


def run_pass(*, now: float | None = None) -> list[Ask]:
    """End what has ended and tell what is ended and untold. Returns the asks told.

    It does nothing while `notify.enabled` is off, comms can't tell, or the store is
    absent; raises what the store or the teller raise."""
    limits = settings.current()
    if not limits["notify.enabled"] or not store.store_path().exists():
        return []
    try:
        teller = comms()
    except Unavailable:
        return []
    now = time.time() if now is None else now
    with store.changing() as conn:
        waiting = read(conn)
        if waiting:
            stored = store.read_reports(conn)
            arrived = {item.report_id: item.arrived for item in stored}
            latest = answers.replay(stored, store.read_places(conn), limits)
            for ask in waiting:
                if (end := ending(ask, latest.changes, arrived, now=now)) is not None:
                    conn.execute(
                        "UPDATE asks SET ended = ?, ended_by = ?, change_at = ?, "
                        "change_arrived = ? WHERE id = ? AND ended IS NULL",
                        (now, *end, ask.ask_id))
        untold = [Ask(*row) for row in conn.execute(
            f"SELECT {_COLUMNS} FROM asks WHERE ended IS NOT NULL AND told IS NULL "
            "AND until >= ? ORDER BY id", (now - TELL_BOUND_S,))]
    teller.retry_told(MODULE)
    for ask in untold:
        teller.tell(MODULE, SENDER, key=key(ask), to=ask.agent, text=message(ask, now=now),
                    bound_s=TELL_BOUND_S, retry_reserved=True)
        with store.changing() as conn:
            conn.execute("UPDATE asks SET told = ? WHERE id = ? AND told IS NULL",
                         (now, ask.ask_id))
    return untold


def after_report(prog: str) -> None:
    """Run the pass for a report just stored; a pass that fails leaves the report kept."""
    try:
        run_pass()
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the report is kept; the timer tries again
        print(f"{prog}: the report is kept, but asks were not checked: {exc}", file=sys.stderr)


_TOLD_WORDS = {"sent": "told", "trying": "being told", "would-send": "being told"}


def telling(teller, ask: Ask, *, now: float) -> dict:
    """How an ended ask's telling came out, from the teller's record."""
    if ask.told is None and now > ask.until + TELL_BOUND_S:
        return {"state": "too-old",
                "words": "not told: it ran out more than 24 hours before it could be told"}
    if ask.told is None:
        return {"state": "untold", "words": "not told yet"}
    found = teller.told_records(MODULE, key=key(ask))
    if not found:
        return {"state": "unknown", "words": "handed to comms, which keeps no record of it now"}
    told = found[-1]
    if told.state in _TOLD_WORDS:
        return {"state": "sent" if told.state == "sent" else "trying",
                "words": _TOLD_WORDS[told.state]}
    if told.state == "nobody":
        return {"state": "nobody", "words": f"not told: comms knows nobody named {ask.agent}"}
    send = told.sends[-1] if told.sends else None
    state = send.state if send is not None else "unsent"
    why = (send.why if send is not None else "") or told.why
    if state == "unsent":
        words = "not told within 24 hours"
    elif state == "refused":
        words = "not told: comms refused it"
    else:
        words = f"not told ({state})"
    return {"state": state, "words": words + (f": {why}" if why else "")}


def add(conn: sqlite3.Connection, kind: str, place: str | None, agent: str, *,
        made: float, within_h: float) -> Ask:
    row = conn.execute(
        "INSERT INTO asks (kind, place, agent, made, until) VALUES (?, ?, ?, ?, ?)",
        (kind, place, agent, made, made + within_h * _HOUR_S))
    return Ask(row.lastrowid, kind, place, agent, made, made + within_h * _HOUR_S)


_COLUMNS = "id, kind, place, agent, made, until, ended, ended_by, change_at, change_arrived, told"


def read(conn: sqlite3.Connection | None, *, ended: bool = False,
         now: float | None = None) -> list[Ask]:
    """The open asks, or with `ended` those ended within `ENDED_DAYS` of `now`."""
    if conn is None:
        return []
    if not ended:
        rows = conn.execute(f"SELECT {_COLUMNS} FROM asks WHERE ended IS NULL ORDER BY id")
    else:
        rows = conn.execute(f"SELECT {_COLUMNS} FROM asks WHERE ended >= ? ORDER BY id",
                            (now - ENDED_DAYS * _DAY_S,))
    return [Ask(*row) for row in rows]


def remove(conn: sqlite3.Connection, ask_id: int) -> int:
    return conn.execute("DELETE FROM asks WHERE id = ? AND ended IS NULL", (ask_id,)).rowcount


def standing(kind: str, place: str | None, value) -> str:
    """What the ask waits for, given the value as it stands."""
    if kind == "leaves":
        return (f"waits for the person to leave {place}" if value == place
                else f"waits for the next arrival at and leaving of {place}")
    if kind == "arrives":
        return (f"waits for the next arrival at {place}, after leaving it" if value == place
                else f"waits for the next arrival at {place}")
    if kind == "driving":
        return ("waits for the next start of driving, after this drive ends" if value is True
                else "waits for the next start of driving")
    return ("waits for the next waking, after the next sleep" if value is False
            else "waits for the next waking")


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-tracker-notify`: one pass, run by the timer behind `notify.enabled`."""
    prog = "moxi-tracker-notify"
    argparse.ArgumentParser(
        prog=prog, description="End the asks whose change came or whose hours ran out, "
                               "and tell each one once through comms.").parse_args(argv)
    try:
        if not settings.current()["notify.enabled"]:
            print(f"{prog}: notifications are off. Turn them on with {ENABLE_COMMAND}")
            return codes.OK
        comms()
        told = run_pass()
    except Unavailable as exc:
        print(f"{prog}: {exc}")
        return codes.OK
    except (ConfigError, OSError, sqlite3.Error, sqlite_store.StoreError) as exc:
        print(f"{prog}: {exc}", flush=True)
        return codes.ERROR
    for ask in told:
        print(f"told {ask.agent} of ask {ask.ask_id}")
    return codes.OK
