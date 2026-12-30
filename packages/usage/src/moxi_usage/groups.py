"""Groups of runs: the label a run's observation carries, and each opening of a group.

A label is two short texts another module gives usage, which usage stores and never
interprets: `group`, the piece of work a run was made for, and `part`, what the run did
in it. The launcher's `begin_job` may give one at a run's start, and `label_run` gives
one later to a run that has none, by the run's id. A run with no label has neither.

A group can be opened more than once. An opening runs from `opened_at` to `closed_at`,
the end left out, and stays open while it has no `closed_at`; a group has at most one
open opening, and no two of its openings overlap. A labelled run belongs to the opening
of its group that was open when the run started, and to none when none was.

`open_group` records an opening and `close_group` ends it, as `FINISHED` or `DROPPED`,
with the number of runs the closer knows were made for the group and usage has no
record of (`missing_runs`). `close_group` with an `opened_at` no opening has records
the whole opening at once, for work that was never opened here. Repeating either call
with the same facts changes nothing.

While an opening is open, the ended runs that belong to it are kept past
`points.history_days` (`moxi_usage.jobs.prune_store`). The sums over an opening's runs
are `moxi_usage.points.group_usage_points`.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple

from . import readings

#: How an opening closed: its work was finished, or given up.
FINISHED, DROPPED = "finished", "dropped"
OUTCOMES = (FINISHED, DROPPED)

_COLUMNS = "label_group, opened_at, closed_at, outcome, missing_runs"


class RunLabel(NamedTuple):
    """The label one run holds: its group and its part in it."""

    group: str
    part: str


@dataclass(frozen=True, kw_only=True, slots=True)
class GroupOpening:
    """One opening of a group. `closed_at` and `outcome` are None while it is open;
    `missing_runs` counts the runs its closer knew of that usage has no record of."""

    group: str
    opened_at: float
    closed_at: float | None = None
    outcome: str | None = None
    missing_runs: int = 0

    @property
    def is_open(self) -> bool:
        return self.closed_at is None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"group": self.group, "opened_at": self.opened_at,
                               "closed_at": self.closed_at, "outcome": self.outcome,
                               "missing_runs": self.missing_runs}
        unknown = [name for name in ("closed_at", "outcome") if out[name] is None]
        for name in unknown:
            del out[name]
        if unknown:
            out["unknown"] = unknown
        return out


def run_label(group: str | None, part: str | None) -> RunLabel | None:
    """The label `group` and `part` make, each stripped, or None when both are None.
    Raises ValueError for one without the other and for a text that is empty."""
    if group is None and part is None:
        return None
    if group is None or part is None:
        raise ValueError("a label needs both its group and its part")
    return RunLabel(_text(group, "group"), _text(part, "part"))


def label_run(run_id: str, group: str, part: str, *,
              env: Mapping[str, str] | None = None) -> RunLabel | None:
    """Give the run `run_id` its label when it has none, and return the label it holds
    afterwards: the one given, or the one it already had, which is left as it is. None
    when usage has no record of the run."""
    ident = _text(run_id, "run_id")
    label = run_label(group, part)
    if label is None:
        raise ValueError("a label needs both its group and its part")
    import moxi.store

    conn = readings.open_store(env)
    try:
        with moxi.store.transaction(conn):
            conn.execute(
                "UPDATE usage_jobs SET label_group = ?, label_part = ? "
                "WHERE run_id = ? AND label_group IS NULL", (*label, ident))
            row = conn.execute(
                "SELECT label_group, label_part FROM usage_jobs WHERE run_id = ?",
                (ident,)).fetchone()
        return None if row is None else RunLabel(row[0], row[1])
    finally:
        conn.close()


def open_group(group: str, opened_at: float, *,
               env: Mapping[str, str] | None = None) -> GroupOpening:
    """Record that `group` opened at `opened_at` and return the opening. An opening
    already on record at that time is returned as it stands. Raises ValueError when
    another opening of the group is open or closed after `opened_at`."""
    name = _text(group, "group")
    opened = _number(opened_at, "opened_at")
    import moxi.store

    conn = readings.open_store(env)
    try:
        with moxi.store.transaction(conn):
            held = _opening_at(conn, name, opened)
            if held is not None:
                return held
            _refuse_overlap(conn, name, opened, None)
            conn.execute(
                "INSERT INTO usage_group_openings (label_group, opened_at) VALUES (?, ?)",
                (name, opened))
        return GroupOpening(group=name, opened_at=opened)
    finally:
        conn.close()


def close_group(group: str, closed_at: float, *, opened_at: float | None = None,
                outcome: str = FINISHED, missing_runs: int = 0,
                env: Mapping[str, str] | None = None) -> GroupOpening:
    """Close an opening of `group` at `closed_at` and return it.

    With no `opened_at`, a close already on record with the same facts takes priority
    over the group's open opening. With one it is the opening on record at that time,
    or, when there is none, a whole opening from `opened_at` to `closed_at` recorded
    now. `outcome` is `FINISHED` or `DROPPED`; `missing_runs` is
    the number of runs made for the group that usage has no record of. Closing a closed
    opening again with the same facts changes nothing. Raises ValueError when there is
    no opening to close, when the facts differ from a close on record, when `closed_at`
    is before the opening's start, and when a new opening would overlap another."""
    name = _text(group, "group")
    closed = _number(closed_at, "closed_at")
    opened = None if opened_at is None else _number(opened_at, "opened_at")
    if outcome not in OUTCOMES:
        raise ValueError(f"outcome must be one of {', '.join(OUTCOMES)}")
    if isinstance(missing_runs, bool) or not isinstance(missing_runs, int) or missing_runs < 0:
        raise ValueError("missing_runs must be a whole number, 0 or more")
    import moxi.store

    conn = readings.open_store(env)
    try:
        with moxi.store.transaction(conn):
            if opened is None:
                replay = _one(conn, "label_group = ? AND closed_at = ? AND outcome = ? "
                              "AND missing_runs = ?", (name, closed, outcome, missing_runs))
                if replay is not None:
                    return replay
                held = _one(conn, "label_group = ? AND closed_at IS NULL", (name,))
                if held is None:
                    held = _one(conn, "label_group = ? AND closed_at = ?", (name, closed))
                if held is None:
                    raise ValueError(f"group {name!r} has no open opening")
            else:
                held = _opening_at(conn, name, opened)
            closing = GroupOpening(
                group=name, opened_at=opened if held is None else held.opened_at,
                closed_at=closed, outcome=outcome, missing_runs=missing_runs)
            if closing.closed_at < closing.opened_at:
                raise ValueError("closed_at must not be before opened_at")
            if held is None:
                _refuse_overlap(conn, name, closing.opened_at, closed)
                conn.execute(
                    f"INSERT INTO usage_group_openings ({_COLUMNS}) VALUES (?, ?, ?, ?, ?)",
                    (name, closing.opened_at, closed, outcome, missing_runs))
            elif held.is_open:
                conn.execute(
                    "UPDATE usage_group_openings SET closed_at = ?, outcome = ?, "
                    "missing_runs = ? WHERE label_group = ? AND opened_at = ?",
                    (closed, outcome, missing_runs, name, held.opened_at))
            elif held != closing:
                raise ValueError(
                    f"group {name!r} already has that opening closed with other facts")
        return closing
    finally:
        conn.close()


def group_openings(group: str, *,
                   env: Mapping[str, str] | None = None) -> tuple[GroupOpening, ...]:
    """Every opening of `group` on record, oldest first."""
    name = _text(group, "group")
    conn = readings.open_store(env)
    try:
        return openings_of(conn, name)
    finally:
        conn.close()


def openings_of(conn: sqlite3.Connection, group: str) -> tuple[GroupOpening, ...]:
    """Every opening of `group` in an open readings store, oldest first."""
    return tuple(_opening(row) for row in conn.execute(
        f"SELECT {_COLUMNS} FROM usage_group_openings WHERE label_group = ? "
        "ORDER BY opened_at", (group,)))


def _expired_runs_key(group: str, opened_at: float) -> str:
    """The readings metadata key that counts expired runs for one opening."""
    return f"group_expired_runs:{group}:{float(opened_at).hex()}"


def _opening(row: Any) -> GroupOpening:
    return GroupOpening(group=row[0], opened_at=row[1], closed_at=row[2], outcome=row[3],
                        missing_runs=int(row[4]))


def _one(conn: sqlite3.Connection, where: str, args: tuple[Any, ...]) -> GroupOpening | None:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM usage_group_openings WHERE {where} "
        "ORDER BY opened_at DESC LIMIT 1", args).fetchone()
    return None if row is None else _opening(row)


def _opening_at(conn: sqlite3.Connection, group: str, opened: float) -> GroupOpening | None:
    return _one(conn, "label_group = ? AND opened_at = ?", (group, opened))


def _refuse_overlap(conn: sqlite3.Connection, group: str, opened: float,
                    closed: float | None) -> None:
    """Raise ValueError when an opening of `group` on record overlaps one from `opened`
    to `closed`, or with no end when `closed` is None."""
    where = "label_group = ? AND (closed_at IS NULL OR closed_at > ?)"
    args = [group, opened]
    if closed is not None:
        where += " AND opened_at < ?"
        args.append(closed)
    if _one(conn, where, tuple(args)) is not None:
        raise ValueError(f"group {group!r} already has an opening that overlaps this one")


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    return value.strip()


def _number(value: Any, name: str) -> float:
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(float(value))):
        raise ValueError(f"{name} must be a finite epoch number")
    return float(value)


__all__ = [
    # keep-sorted start
    "DROPPED",
    "FINISHED",
    "GroupOpening",
    "OUTCOMES",
    "RunLabel",
    "close_group",
    "group_openings",
    "label_run",
    "open_group",
    "openings_of",
    "run_label",
    # keep-sorted end
]
