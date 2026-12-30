"""Asks to be told once of a change: `leaves:NAME`, `arrives:NAME`, `driving` or `awake`.

A switched-on agent asks for itself, under its comms name, for at most `MAX_HOURS`. The
ask is kept in the store with the moment it was made and its last hour.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass

from moxi import modules

from . import reports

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
