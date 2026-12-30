"""The guess saved for each opening of a group, and the result saved beside it.

An opening of a group (`moxi_usage.groups`) may carry, in its own row of
`usage_group_openings`:

* its `repo`, the project the group's work was made in, as the caller names it;
* a **guess**: the usual ranges as they stood when it was saved (`GroupGuess`), the
  whole and one part's, each with how many groups it came from, saved once and never
  changed;
* a **result**: what the opening was found to have used when it was saved
  (`GroupResult`), in total and by part, the runs counted and not counted, the cloud checks its caller
  named, whether it is complete and the accounts its counted runs ran on, saved once,
  after the opening closed, and never changed.

Both are kept in the internal size, the cost tracker's weighted price of the runs'
requests, so comparing them needs no rate. The size is never shown: no `as_dict` here
holds one. Rows are kept when the runs they were added from are deleted.

`save_guess` and `save_result` are the writes; saving either again returns what is on
record and changes nothing. `group_records` and `repo_records` read them. An opening
from before these columns reads with no repo, guess or result.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from . import groups, readings

#: How many groups a range needs before it is given.
NEEDED = 20

_COLUMNS = (
    "label_group, opened_at, closed_at, outcome, missing_runs, repo, guessed_at, "
    "guess_part, guess_low, guess_high, guess_builds, guess_part_low, guess_part_high, "
    "guess_part_builds, guess_landed, result_at, result_total, result_parts, "
    "result_counted, result_uncounted, result_cloud_checks, result_complete, "
    "result_accounts")


@dataclass(frozen=True, kw_only=True, slots=True)
class UsualRange:
    """One usual range: `low` to `high` in the internal size, never shown, or both None
    while it rests on fewer than `needed` groups; `builds` is how many it rests on."""

    low: float | None
    high: float | None
    builds: int
    needed: int

    @property
    def is_known(self) -> bool:
        return self.low is not None and self.high is not None

    def as_dict(self) -> dict[str, Any]:
        return {"builds": self.builds, "needed": self.needed, "is_known": self.is_known}


@dataclass(frozen=True, kw_only=True, slots=True)
class GroupGuess:
    """The usual ranges saved for an opening at `at`: the whole (`whole`) and the part
    named `part` (`part_range`), and how many landed groups of the repo were looked at
    (`landed`)."""

    at: float
    part: str
    whole: UsualRange
    part_range: UsualRange
    landed: int

    def as_dict(self) -> dict[str, Any]:
        return {"at": self.at, "part": self.part, "whole": self.whole.as_dict(),
                "part_range": self.part_range.as_dict(), "landed": self.landed}


@dataclass(frozen=True, kw_only=True, slots=True)
class GroupResult:
    """What an opening was found to have used when it was saved at `at`: `total` and
    each part's in the internal size, never shown, None where no run of it was counted;
    the runs counted and not counted, the cloud checks its caller named (`cloud_checks`,
    never in the total), whether it is complete, and the accounts its counted runs ran
    on. The total of an incomplete opening is a lower bound."""

    at: float
    total: float | None
    parts: Mapping[str, float | None] = field(default_factory=dict)
    counted_runs: int = 0
    uncounted_runs: int = 0
    cloud_checks: int = 0
    is_complete: bool = False
    accounts: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"at": self.at, "parts": sorted(self.parts),
                "counted_runs": self.counted_runs, "uncounted_runs": self.uncounted_runs,
                "cloud_checks": self.cloud_checks, "is_complete": self.is_complete,
                "accounts": list(self.accounts)}


@dataclass(frozen=True, kw_only=True, slots=True)
class GroupRecord:
    """One opening with its repo, guess and result, each None while not on record."""

    opening: groups.GroupOpening
    repo: str | None = None
    guess: GroupGuess | None = None
    result: GroupResult | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "opening": self.opening.as_dict(), "repo": self.repo,
            "guess": None if self.guess is None else self.guess.as_dict(),
            "result": None if self.result is None else self.result.as_dict()}
        unknown = [name for name in ("repo", "guess", "result") if out[name] is None]
        for name in unknown:
            del out[name]
        if unknown:
            out["unknown"] = unknown
        return out


def save_guess(group: str, opened_at: float, *, repo: str, guess: GroupGuess,
               env: Mapping[str, str] | None = None) -> GroupRecord:
    """Save `guess` as the guess of the opening of `group` at `opened_at`, made in
    `repo`, and return the record. A guess already on record is kept as it is and
    returned. Raises ValueError when there is no such opening and when it is on record
    under another repo."""
    name = groups._text(group, "group")
    opened = groups._number(opened_at, "opened_at")
    where = groups._text(repo, "repo")
    import moxi.store

    conn = readings.open_store(env)
    try:
        with moxi.store.transaction(conn):
            held = _record_at(conn, name, opened)
            _check_repo(held, name, where)
            if held.guess is not None:
                return held
            conn.execute(
                "UPDATE usage_group_openings SET repo = ?, guessed_at = ?, guess_part = ?, "
                "guess_low = ?, guess_high = ?, guess_builds = ?, guess_part_low = ?, "
                "guess_part_high = ?, guess_part_builds = ?, guess_landed = ? "
                "WHERE label_group = ? AND opened_at = ?",
                (where, float(guess.at), groups._text(guess.part, "part"),
                 guess.whole.low, guess.whole.high, guess.whole.builds,
                 guess.part_range.low, guess.part_range.high, guess.part_range.builds,
                 guess.landed, name, opened))
            return _record_at(conn, name, opened)
    finally:
        conn.close()


def save_result(group: str, *, opened_at: float | None = None, repo: str | None = None,
                cloud_checks: int = 0, now: float | None = None,
                env: Mapping[str, str] | None = None) -> GroupRecord:
    """Save what the closed opening of `group` at `opened_at` (the newest when None)
    used, as its runs stand now (`moxi_usage.points.group_sums`), with the number of
    cloud checks its caller sent that left no run record, and return the record. `repo`
    names the opening's repo where its guess did not. A result already on record is kept
    as it is and returned. Raises ValueError when the group has no such opening, when it
    is still open, and when `repo` differs from the one on record."""
    from . import points

    name = groups._text(group, "group")
    opened = None if opened_at is None else groups._number(opened_at, "opened_at")
    where = None if repo is None else groups._text(repo, "repo")
    if (isinstance(cloud_checks, bool) or not isinstance(cloud_checks, int)
            or cloud_checks < 0):
        raise ValueError("cloud_checks must be a whole number, 0 or more")
    at = time.time() if now is None else groups._number(now, "now")
    table = points._table(env)
    import moxi.store

    conn = readings.open_store(env)
    try:
        conn.row_factory = sqlite3.Row
        with moxi.store.transaction(conn):
            if opened is None:
                found = groups.openings_of(conn, name)
                if not found:
                    raise ValueError(f"group {name!r} has no opening on record")
                opened = found[-1].opened_at
            held = _record_at(conn, name, opened)
            if where is not None:
                _check_repo(held, name, where)
            if held.result is not None:
                return held
            if held.opening.is_open:
                raise ValueError(f"group {name!r} is still open")
            sums = points.group_sums(conn, held.opening, table=table)
            parts = {item.part or "": item.size.value for item in sums.parts}
            accounts = sorted({run.usage_account for run in sums.runs if run.is_counted})
            conn.execute(
                "UPDATE usage_group_openings SET repo = coalesce(repo, ?), result_at = ?, "
                "result_total = ?, result_parts = ?, result_counted = ?, "
                "result_uncounted = ?, result_cloud_checks = ?, result_complete = ?, "
                "result_accounts = ? WHERE label_group = ? AND opened_at = ?",
                (where, at, sums.whole.size.value, json.dumps(parts, sort_keys=True),
                 sums.whole.counted, sums.whole.uncounted, cloud_checks,
                 int(sums.is_complete), json.dumps(accounts), name, opened))
            return _record_at(conn, name, opened)
    finally:
        conn.close()


def group_records(group: str, *,
                  env: Mapping[str, str] | None = None) -> tuple[GroupRecord, ...]:
    """Every opening of `group` with its repo, guess and result, oldest first."""
    name = groups._text(group, "group")
    conn = readings.open_store(env)
    try:
        return _records(conn, "label_group = ?", (name,))
    finally:
        conn.close()


def repo_records(repo: str, *,
                 env: Mapping[str, str] | None = None) -> tuple[GroupRecord, ...]:
    """Every opening on record under `repo`, oldest first by when it opened."""
    where = groups._text(repo, "repo")
    conn = readings.open_store(env)
    try:
        return records_of(conn, where)
    finally:
        conn.close()


def records_of(conn: sqlite3.Connection, repo: str) -> tuple[GroupRecord, ...]:
    """Every opening under `repo` in an open readings store, oldest first."""
    return _records(conn, "repo = ?", (repo,))


def _records(conn: sqlite3.Connection, where: str,
             args: tuple[Any, ...]) -> tuple[GroupRecord, ...]:
    return tuple(_record(row) for row in conn.execute(
        f"SELECT {_COLUMNS} FROM usage_group_openings WHERE {where} "
        "ORDER BY opened_at, label_group", args))


def _record_at(conn: sqlite3.Connection, group: str, opened: float) -> GroupRecord:
    found = _records(conn, "label_group = ? AND opened_at = ?", (group, opened))
    if not found:
        raise ValueError(f"group {group!r} has no opening at that time")
    return found[0]


def _check_repo(held: GroupRecord, group: str, repo: str) -> None:
    if held.repo is not None and held.repo != repo:
        raise ValueError(f"group {group!r} is on record under another repo")


def _record(row: Any) -> GroupRecord:
    values = tuple(row)
    opening = groups.GroupOpening(group=values[0], opened_at=values[1],
                                  closed_at=values[2], outcome=values[3],
                                  missing_runs=int(values[4]))
    (repo, guessed_at, part, low, high, builds, part_low, part_high, part_builds,
     landed, result_at, total, parts, counted, uncounted, cloud, complete,
     accounts) = values[5:]
    guess = None
    if guessed_at is not None:
        guess = GroupGuess(
            at=guessed_at, part=part or "", landed=int(landed or 0),
            whole=UsualRange(low=low, high=high, builds=int(builds or 0), needed=NEEDED),
            part_range=UsualRange(low=part_low, high=part_high,
                                  builds=int(part_builds or 0), needed=NEEDED))
    result = None
    if result_at is not None:
        result = GroupResult(
            at=result_at, total=total, parts=_parts(parts),
            counted_runs=int(counted or 0), uncounted_runs=int(uncounted or 0),
            cloud_checks=int(cloud or 0), is_complete=bool(complete),
            accounts=tuple(_texts(accounts)))
    return GroupRecord(opening=opening, repo=repo, guess=guess, result=result)


def _parts(raw: str | None) -> dict[str, float | None]:
    try:
        found = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    if not isinstance(found, dict):
        return {}
    return {str(key): (float(value) if isinstance(value, (int, float))
                       and not isinstance(value, bool) and math.isfinite(value) else None)
            for key, value in found.items()}


def _texts(raw: str | None) -> list[str]:
    try:
        found = json.loads(raw) if raw else []
    except ValueError:
        return []
    return [item for item in found if isinstance(item, str)] if isinstance(found, list) else []


__all__ = [
    # keep-sorted start
    "GroupGuess",
    "GroupRecord",
    "GroupResult",
    "NEEDED",
    "UsualRange",
    "group_records",
    "records_of",
    "repo_records",
    "save_guess",
    "save_result",
    # keep-sorted end
]
