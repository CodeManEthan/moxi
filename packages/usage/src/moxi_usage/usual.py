"""The guess saved for each opening of a group, and the result saved beside it.

An opening of a group (`moxi_usage.groups`) may carry, in its own row of
`usage_group_openings`:

* its `repo`, the project the group's work was made in, as the caller names it;
* a **guess**: the usual ranges as they stood when it was saved (`GroupGuess`), the
  whole and one part's, each with how many groups it came from, saved once, while the
  opening is still open, and never changed;
* a **result**: what the opening was found to have used when it was saved
  (`GroupResult`), in total and by part, the runs counted and not counted, the cloud checks its caller
  named, whether it is complete and the accounts its counted runs ran on, saved once,
  after the opening closed, and never changed.

Both are kept in the internal size, the cost tracker's weighted price of the runs'
requests, so comparing them needs no rate. The size is never shown: no `as_dict` here
holds one. Rows are kept when the runs they were added from are deleted.

`save_guess` and `save_result` are the writes; saving either again returns what is on
record and changes nothing. A guess is made while the build is still open: a first
guess on an opening that has closed is refused. `group_records` and `repo_records` read them. An opening
from before these columns reads with no repo, guess or result.

**One part** is a set of label names (`parts`), one or more, as the caller names them:
blanks around a name are trimmed, a repeat is dropped and the order means nothing. Its
size in an opening is the sum of the sizes saved under those names, 0 where it had none
of them; usage reads no meaning into a label. Results stay by raw label.

**The usual ranges** of a repo (`usual_ranges`) are made from its own openings alone:
those closed as finished whose saved result is complete, the newest `NEWEST` by their
close. From `NEEDED` on, each range runs from the first to the last cut of
`statistics.quantiles(sizes, n=CUTS)`: the whole over each opening's total, and the
part's over each one's size of that part. With fewer
both ends are None: there is no rough guess. The ends stay in the size; whoever shows
them rounds them outward. `landed` counts the finished openings of the repo from the
oldest one used on (every one while none is used), so the ranges read "from 40 of the
last 93 landed". `guess_group` opens a group and saves its repo's ranges as they stand
as its guess.

**Held or not** (`held`): only a complete result with a saved guess whose range is known
is judged, by size alone: `INSIDE` its whole range, both ends included, `ABOVE` or
`BELOW` it. An incomplete result's total is a lower bound: it reads `ABOVE` when that is
already over the range's high end, else `NOT_KNOWN`. A result with no saved guess reads
`NO_GUESS`, one whose guess had no range `NO_RANGE`, a dropped opening `DROPPED`, and
an opening with no result yet `NO_RESULT`.

**Figures** (`week_figures`, `range_figures`) turn sizes into points of an account's
week, as if the whole of it ran there, at the typical rate of that account's weekly
window (`moxi_usage.points.week_rates`): one per account the runs ran on whose weekly
window has a rate. A range's ends are rounded outward to a tenth of a point. Where the
rate is not steady the figure has no values and says why.

**The record** (`usage_record`) of a repo lists its closed openings, each with its
guess, its result and how it held, and above them the share that held: of the newest
`NEWEST` judged, by their close, how many were `INSIDE`. It says how many landed
(finished) openings from the oldest of those on were left out, as incomplete (with how
many of them were already `ABOVE`) or with no guess or no range.

These are the numbers rounds' usual building time uses (`NEWEST`, `NEEDED`, `CUTS`, in
`moxi_rounds.usual_time`); the two are kept the same so the two ranges read alike.
"""

from __future__ import annotations

import json
import math
import sqlite3
import statistics
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from . import groups, readings

#: How many of a repo's newest complete openings its ranges are made from.
NEWEST = 40
#: How many complete openings a range needs before it is given.
NEEDED = 20
#: The cuts the sizes are split into; a range runs from the first to the last.
CUTS = 10

#: How an opening's result stands against its guess (the module doc gives the rule).
INSIDE, ABOVE, BELOW = "inside", "above", "below"
NOT_KNOWN, NO_GUESS, NO_RANGE = "not known", "no guess", "no range"
DROPPED, NO_RESULT = "dropped", "no result"
HELD_STATES = (INSIDE, ABOVE, BELOW, NOT_KNOWN, NO_GUESS, NO_RANGE, DROPPED, NO_RESULT)

_COLUMNS = (
    "label_group, opened_at, closed_at, outcome, missing_runs, repo, guessed_at, "
    "guess_parts, guess_low, guess_high, guess_builds, guess_part_low, guess_part_high, "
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
    made of the label names `parts`, sorted (`part_range`), and how many landed groups
    of the repo were looked at (`landed`)."""

    at: float
    parts: tuple[str, ...]
    whole: UsualRange
    part_range: UsualRange
    landed: int

    def as_dict(self) -> dict[str, Any]:
        return {"at": self.at, "parts": list(self.parts), "whole": self.whole.as_dict(),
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


@dataclass(frozen=True, kw_only=True, slots=True)
class UsualRanges:
    """A repo's usual ranges as they stand: the whole and the part made of the label
    names `parts`, sorted, what
    they rest on: `landed`, the finished openings looked at, of which `incomplete` were
    left out as incomplete or with no result; how many of those used had a cloud check
    their caller named (`cloud_checked`), and the accounts their counted runs ran on."""

    repo: str
    parts: tuple[str, ...]
    whole: UsualRange
    part_range: UsualRange
    landed: int
    incomplete: int
    cloud_checked: int
    accounts: tuple[str, ...] = ()

    def as_guess(self, at: float) -> GroupGuess:
        return GroupGuess(at=at, parts=self.parts, whole=self.whole,
                          part_range=self.part_range, landed=self.landed)

    def as_dict(self) -> dict[str, Any]:
        return {"repo": self.repo, "parts": list(self.parts), "whole": self.whole.as_dict(),
                "part_range": self.part_range.as_dict(), "landed": self.landed,
                "incomplete": self.incomplete, "cloud_checked": self.cloud_checked,
                "accounts": list(self.accounts)}


@dataclass(frozen=True, kw_only=True, slots=True)
class Held:
    """How one opening's result stands against its guess: `state`, one of
    `HELD_STATES`; `is_judged` for a complete result judged against a known range."""

    state: str
    is_judged: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {"state": self.state, "is_judged": self.is_judged}


def held(record: GroupRecord) -> Held:
    """How `record`'s result stands against its guess (the module doc gives the rule)."""
    result, guess = record.result, record.guess
    if record.opening.outcome == groups.DROPPED:
        return Held(state=DROPPED)
    if result is None:
        return Held(state=NO_RESULT)
    if guess is None:
        return Held(state=NO_GUESS)
    low, high = guess.whole.low, guess.whole.high
    if low is None or high is None:
        return Held(state=NO_RANGE)
    total = result.total
    if not result.is_complete or total is None:
        above = total is not None and total > high
        return Held(state=ABOVE if above else NOT_KNOWN)
    state = ABOVE if total > high else BELOW if total < low else INSIDE
    return Held(state=state, is_judged=True)


@dataclass(frozen=True, kw_only=True, slots=True)
class WeekFigure:
    """Sizes in points of one account's week, as if all of it ran there: a range's
    ends, `low` rounded down and `high` up to a tenth, and what was `used`, each None
    when not known; all None with `reason` where the account's rate is not steady."""

    usage_account: str
    account_name: str
    low: float | None = None
    high: float | None = None
    used: float | None = None
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"usage_account": self.usage_account,
                               "account_name": self.account_name, "low": self.low,
                               "high": self.high, "used": self.used,
                               "reason": self.reason}
        unknown = [name for name in ("low", "high", "used") if out[name] is None]
        for name in unknown:
            del out[name]
        if unknown:
            out["unknown"] = unknown
        return out


def week_figures(record: GroupRecord,
                 rates: Mapping[str, Any]) -> tuple[WeekFigure, ...]:
    """`record`'s guessed range and result in points of the week of each account its
    counted runs ran on that has a weekly rate in `rates`
    (`moxi_usage.points.week_rates`)."""
    if record.result is None:
        return ()
    whole = None if record.guess is None else record.guess.whole
    return _figures(record.result.accounts, rates, whole, record.result.total)


def range_figures(ranges: UsualRanges,
                  rates: Mapping[str, Any]) -> tuple[WeekFigure, ...]:
    """`ranges`' whole range in points of the week of each account its openings ran
    on that has a weekly rate in `rates`."""
    return _figures(ranges.accounts, rates, ranges.whole, None)


def _figures(accounts: tuple[str, ...], rates: Mapping[str, Any],
             whole: UsualRange | None, used: float | None) -> tuple[WeekFigure, ...]:
    out = []
    for account in accounts:
        rate = rates.get(account)
        if rate is None:
            continue
        common = {"usage_account": account, "account_name": rate.account_name}
        per = rate.typical
        if per is None:
            out.append(WeekFigure(reason=rate.reason, **common))
            continue
        low = high = None
        if whole is not None and whole.low is not None and whole.high is not None:
            low, high = _tenth(whole.low * per, math.floor), _tenth(whole.high * per,
                                                                     math.ceil)
        out.append(WeekFigure(low=low, high=high,
                              used=None if used is None else used * per, **common))
    return tuple(out)


def _tenth(value: float, rounding: Any) -> float:
    """`value` rounded to a tenth by `rounding` (`math.floor` or `math.ceil`), with
    the float error of the scaling taken out first."""
    return rounding(round(value * 10, 6)) / 10


@dataclass(frozen=True, kw_only=True, slots=True)
class RecordEntry:
    """One closed opening of a repo's record: its record, how it held and its figures."""

    record: GroupRecord
    held: Held
    figures: tuple[WeekFigure, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {**self.record.as_dict(), "held": self.held.as_dict(),
                "figures": [item.as_dict() for item in self.figures]}


@dataclass(frozen=True, kw_only=True, slots=True)
class UsageRecord:
    """A repo's record of guesses against results: each closed opening (`entries`,
    oldest first), and over the newest `NEWEST` judged how many were inside (`share`,
    None while none is judged); `incomplete`, `incomplete_above` and `no_guess` count
    the landed openings left out from the oldest of those judged on."""

    repo: str
    entries: tuple[RecordEntry, ...]
    judged: int
    inside: int
    incomplete: int
    incomplete_above: int
    no_guess: int

    @property
    def share(self) -> float | None:
        return self.inside / self.judged if self.judged else None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "repo": self.repo, "judged": self.judged, "inside": self.inside,
            "share": self.share,
            "left_out": {"incomplete": self.incomplete,
                         "incomplete_above": self.incomplete_above,
                         "no_guess": self.no_guess},
            "builds": [item.as_dict() for item in self.entries]}
        if out["share"] is None:
            del out["share"]
            out["unknown"] = ["share"]
        return out


def usage_record(repo: str, *, now: float | None = None,
                 env: Mapping[str, str] | None = None) -> UsageRecord:
    """The record of `repo`'s guesses against its results (the module doc gives the
    rule), each with its figures in points of each account's week. Reads the stores as
    they stand."""
    from . import points

    where = groups._text(repo, "repo")
    found = [item for item in repo_records(where, env=env)
             if item.opening.closed_at is not None]
    found.sort(key=lambda item: item.opening.closed_at or 0.0)
    rates = points.week_rates(now=now, env=env) if found else {}
    entries = tuple(RecordEntry(record=item, held=held(item),
                                figures=week_figures(item, rates)) for item in found)
    judged = [item for item in entries if item.held.is_judged][-NEWEST:]
    since = (judged[0].record.opening.closed_at or 0.0) if judged else None
    left = [item for item in entries
            if item.record.opening.outcome == groups.FINISHED and not item.held.is_judged
            and (since is None or (item.record.opening.closed_at or 0.0) >= since)]
    incomplete = [item for item in left
                  if item.held.state in (NOT_KNOWN, ABOVE, NO_RESULT)
                  or (item.record.result is not None
                      and not item.record.result.is_complete)]
    return UsageRecord(
        repo=where, entries=entries, judged=len(judged),
        inside=sum(item.held.state == INSIDE for item in judged),
        incomplete=len(incomplete),
        incomplete_above=sum(item.held.state == ABOVE for item in incomplete),
        no_guess=len(left) - len(incomplete))


def part_names(parts: str | Iterable[str]) -> tuple[str, ...]:
    """The label names `parts` (one text, or several) make one part of, sorted: each
    trimmed, a repeat dropped. Raises ValueError when there is none or one is not
    non-empty text."""
    found = (parts,) if isinstance(parts, str) else tuple(parts)
    names = tuple(sorted({groups._text(item, "part") for item in found}))
    if not names:
        raise ValueError("parts must name at least one part")
    return names


def usual_ranges(repo: str, *, parts: str | Iterable[str],
                 env: Mapping[str, str] | None = None) -> UsualRanges:
    """The usual ranges of `repo` as they stand, the whole and that of the part made of
    the label names `parts` (the module doc gives the rule)."""
    where = groups._text(repo, "repo")
    names = part_names(parts)
    conn = readings.open_store(env)
    try:
        return ranges_of(records_of(conn, where), repo=where, parts=names)
    finally:
        conn.close()


def ranges_of(records: tuple[GroupRecord, ...] | list[GroupRecord], *, repo: str,
              parts: str | Iterable[str]) -> UsualRanges:
    """The usual ranges `records` (one repo's) give, the whole and that of the part made
    of the label names `parts`."""
    names = part_names(parts)
    landed = sorted((item for item in records
                     if item.opening.outcome == groups.FINISHED
                     and item.opening.closed_at is not None),
                    key=lambda item: item.opening.closed_at or 0.0)
    complete = [item for item in landed
                if item.result is not None and item.result.is_complete
                and item.result.total is not None]
    used = complete[-NEWEST:]
    if used:
        oldest = used[0].opening.closed_at or 0.0
        landed = [item for item in landed if (item.opening.closed_at or 0.0) >= oldest]
    totals = [item.result.total or 0.0 for item in used if item.result is not None]
    sizes = [sum(item.result.parts.get(name) or 0.0 for name in names)
             for item in used if item.result is not None]
    accounts = sorted({account for item in used if item.result is not None
                       for account in item.result.accounts})
    return UsualRanges(
        repo=repo, parts=names, whole=_range(totals), part_range=_range(sizes),
        landed=len(landed), incomplete=len(landed) - len(used),
        cloud_checked=sum(bool(item.result and item.result.cloud_checks) for item in used),
        accounts=tuple(accounts))


def _range(sizes: list[float]) -> UsualRange:
    low = high = None
    if len(sizes) >= NEEDED:
        cuts = statistics.quantiles(sizes, n=CUTS)
        low, high = max(0.0, cuts[0]), cuts[-1]
    return UsualRange(low=low, high=high, builds=len(sizes), needed=NEEDED)


def guess_group(group: str, repo: str, *, opened_at: float,
                parts: str | Iterable[str], now: float | None = None,
                env: Mapping[str, str] | None = None) -> GroupRecord:
    """Open `group` at `opened_at` (`moxi_usage.groups.open_group`) and save the usual
    ranges of `repo` as they stand, the whole and that of the part made of the label
    names `parts`, as its guess, and return the record. A guess already on record is
    kept as it is. Raises ValueError as `open_group`, `usual_ranges` and `save_guess`
    do, so when the opening at `opened_at` has closed with no guess."""
    at = time.time() if now is None else groups._number(now, "now")
    groups.open_group(group, opened_at, env=env)
    ranges = usual_ranges(repo, parts=parts, env=env)
    return save_guess(group, opened_at, repo=repo, guess=ranges.as_guess(at), env=env)


def save_guess(group: str, opened_at: float, *, repo: str, guess: GroupGuess,
               env: Mapping[str, str] | None = None) -> GroupRecord:
    """Save `guess` as the guess of the opening of `group` at `opened_at`, made in
    `repo`, and return the record. A guess already on record is kept as it is and
    returned, closed or not. Raises ValueError when there is no such opening, when it
    is on record under another repo, when it has closed with no guess, and when
    `guess.parts` names no part."""
    name = groups._text(group, "group")
    opened = groups._number(opened_at, "opened_at")
    where = groups._text(repo, "repo")
    names = part_names(guess.parts)
    import moxi.store

    conn = readings.open_store(env)
    try:
        with moxi.store.transaction(conn):
            held = _record_at(conn, name, opened)
            _check_repo(held, name, where)
            if held.guess is not None:
                return held
            if not held.opening.is_open:
                raise ValueError(f"group {name!r} has closed: a guess is made while it "
                                 "is open")
            conn.execute(
                "UPDATE usage_group_openings SET repo = ?, guessed_at = ?, guess_parts = ?, "
                "guess_low = ?, guess_high = ?, guess_builds = ?, guess_part_low = ?, "
                "guess_part_high = ?, guess_part_builds = ?, guess_landed = ? "
                "WHERE label_group = ? AND opened_at = ?",
                (where, float(guess.at), json.dumps(list(names)),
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
    (repo, guessed_at, names, low, high, builds, part_low, part_high, part_builds,
     landed, result_at, total, parts, counted, uncounted, cloud, complete,
     accounts) = values[5:]
    guess = None
    if guessed_at is not None:
        guess = GroupGuess(
            at=guessed_at, parts=tuple(_texts(names)), landed=int(landed or 0),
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
    "ABOVE",
    "BELOW",
    "CUTS",
    "DROPPED",
    "GroupGuess",
    "GroupRecord",
    "GroupResult",
    "HELD_STATES",
    "Held",
    "INSIDE",
    "NEEDED",
    "NEWEST",
    "NOT_KNOWN",
    "NO_GUESS",
    "NO_RANGE",
    "NO_RESULT",
    "RecordEntry",
    "UsageRecord",
    "UsualRange",
    "UsualRanges",
    "WeekFigure",
    "group_records",
    "guess_group",
    "held",
    "part_names",
    "range_figures",
    "ranges_of",
    "records_of",
    "repo_records",
    "save_guess",
    "save_result",
    "usage_record",
    "usual_ranges",
    "week_figures",
    # keep-sorted end
]
