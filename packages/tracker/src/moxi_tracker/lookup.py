"""The address lookup: which fix shows a stop, the key, the stored answers and the bounds.

A stored answer is used before the service is. A call is made only for a fix `judge`
passes, by a command that asked for an address, with the lookup on and a key given for
the provider and server in the settings. Every call is counted in the store, so the
bounds hold across runs and callers.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from . import providers, store
from .answers import Fact, Fix, Location, place_reading, replay, stale
from .reports import Place, Position, StoredReport, distance_m

KEY_COMMAND = "moxi tracker lookup key"
#: How many stops one `history --lookup` asks the service about.
HISTORY_MAX = 50

_DAY_S = 86400
# A stored answer stands in for a call for a fix this near its point, for this long.
_REUSE_M = 30
_NAMED_S = 180 * _DAY_S
_NAMELESS_S = 30 * _DAY_S
# A name is "at" only this near a fix this good.
_AT_M = 25
_AT_ACCURACY_M = 50
# A stop's fixes lie this near its newest one.
_STOP_M = 100
_CALL_GAP_S = 1.0
_FAILURE_PAUSE_S = 600
# The longest a call waits for its turn behind other callers' calls.
_WAIT_MAX_S = 5.0


class Unavailable(Exception):
    """No call may be made now. Its words say why."""


@dataclass(frozen=True)
class Key:
    provider: str
    server: str
    secret: str | None = field(repr=False)


@dataclass(frozen=True)
class Stored:
    answer_id: int
    position: Position
    accuracy_m: float
    looked_up: float
    provider: str
    found: providers.Found


def judge(fix: Fix | None, earlier: Sequence[Fix], place: Fact | None, driving: Fact | None,
          positioned: Iterable[Place], limits: Mapping, *, now: float) -> str | None:
    """Say why `fix` shows no stop at a place with no name, or None when it shows one.

    `earlier` holds the usable fixes before `fix`, oldest first.
    """
    if place is None or place.value is not Location.ELSEWHERE:
        return "the place has a name"
    if stale(place, limits["place_stale_after_s"], now=now):
        return "the place is last known"
    if driving is None or stale(driving, limits["driving_stale_after_s"], now=now):
        return "driving unknown"
    if driving.value is not False:
        return "driving"
    if fix is None:
        return "no usable fix"
    positioned = tuple(positioned)
    if place_reading(fix, positioned) is not Location.ELSEWHERE:
        return "the newest fix is not clear of a named place"
    if fix.at < place.since:
        return "no fix since this place began"
    if now - fix.at > limits["place_stale_after_s"]:
        return "the newest fix is too old"
    for other in reversed(earlier):
        if place_reading(other, positioned) is not Location.ELSEWHERE:
            break
        if distance_m(other.position, fix.position) > _STOP_M:
            return "still moving"
        if other.at <= fix.at - limits["lookup.stop_s"]:
            return None
    return "no second fix yet"


@dataclass(frozen=True)
class Stop:
    """A run of fixes that each showed a stop, all near one another: when the first of
    them was taken, and the last of them."""

    since: float
    fix: Fix


def stops(reports: Iterable[StoredReport], places: Mapping[str, Place], limits: Mapping,
          *, until: float | None = None) -> dict[float, list[Stop]]:
    """The stops of each stay elsewhere, oldest first, by the time the stay's change was
    completed."""
    positioned = tuple(place for place in places.values() if place.position is not None)
    seen: list[Fix] = []
    found: dict[float, list[Stop]] = {}

    def on_fix(fix: Fix, place: Fact | None, driving: Fact | None) -> None:
        if place is not None and judge(fix, seen, place, driving, positioned, limits,
                                       now=fix.at) is None:
            stay = found.setdefault(place.changed, [])
            if stay and distance_m(stay[-1].fix.position, fix.position) <= _STOP_M:
                stay[-1] = Stop(stay[-1].since, fix)
            else:
                stay.append(Stop(fix.at, fix))
        seen.append(fix)

    replay(reports, places, limits, until=until, on_fix=on_fix)
    return found


def read_key(conn: sqlite3.Connection | None) -> Key | None:
    row = None if conn is None else conn.execute(
        "SELECT provider, server, secret FROM lookup_key WHERE id = 1").fetchone()
    return None if row is None else Key(*row)


def keep_key(provider: str, server: str, secret: str | None, *, now: float) -> None:
    with store.changing() as conn:
        conn.execute("REPLACE INTO lookup_key (id, provider, server, secret, given) "
                     "VALUES (1, ?, ?, ?, ?)", (provider, server, secret, now))


def remove_key() -> int:
    if not store.store_path().exists():
        return 0
    with store.changing() as conn:
        return conn.execute("DELETE FROM lookup_key").rowcount


def read_answers(conn: sqlite3.Connection | None) -> list[Stored]:
    if conn is None:
        return []
    return [Stored(answer_id, Position(lat, lon), accuracy_m, looked_up, provider,
                   providers.Found(address, credit, name, relation, kind, distance))
            for (answer_id, lat, lon, accuracy_m, looked_up, provider, address, name, relation,
                 kind, distance, credit) in conn.execute(
                "SELECT id, lat, lon, accuracy_m, looked_up, provider, address, name, relation, "
                "kind, distance_m, credit FROM lookup_answers ORDER BY id")]


def fitting(answers: Iterable[Stored], fix: Fix, *, now: float | None = None) -> Stored | None:
    """The newest stored answer for a point near `fix`. With `now`, only one young enough
    to stand in for a call."""
    near = [answer for answer in answers
            if distance_m(answer.position, fix.position) <= _REUSE_M and (
                now is None or now - answer.looked_up <= (
                    _NAMED_S if answer.found.name else _NAMELESS_S))]
    return max(near, key=lambda answer: (answer.looked_up, answer.answer_id), default=None)


def _keep_answer(fix: Fix, provider: str, found: providers.Found, *, now: float) -> Stored:
    with store.changing() as conn:
        row = conn.execute(
            "INSERT INTO lookup_answers (lat, lon, accuracy_m, looked_up, provider, address, "
            "name, relation, kind, distance_m, credit) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*fix.position, fix.accuracy_m, now, provider, found.address, found.name,
             found.relation, found.kind, found.distance_m, found.credit))
    return Stored(row.lastrowid, fix.position, fix.accuracy_m, now, provider, found)


def _take_turn(daily_max: int) -> int:
    """Count one call and wait for its turn. Returns the call's row."""
    now = time.time()
    with store.changing() as conn:
        conn.execute("DELETE FROM lookup_calls WHERE at < ?", (now - _DAY_S,))
        failed, = conn.execute("SELECT MAX(at) FROM lookup_calls WHERE failed = 1").fetchone()
        if failed is not None and now - failed < _FAILURE_PAUSE_S:
            raise Unavailable("a lookup failed less than 10 minutes ago")
        count, last = conn.execute("SELECT COUNT(*), MAX(at) FROM lookup_calls").fetchone()
        if count >= daily_max:
            raise Unavailable(f"the daily limit of {daily_max} lookups is reached")
        turn = now if last is None else max(now, last + _CALL_GAP_S)
        if turn - now > _WAIT_MAX_S:
            raise Unavailable("other lookups are waiting their turn")
        row = conn.execute("INSERT INTO lookup_calls (at) VALUES (?)", (turn,))
    if turn > now:
        time.sleep(turn - now)
    return row.lastrowid


def _ask_with_bounds(key: Key, position: Position, daily_max: int) -> providers.Found:
    call_row: int | None = None

    def call(address: str, query: Mapping[str, str]) -> object:
        nonlocal call_row
        call_row = _take_turn(daily_max)
        return providers.get(address, query)

    try:
        return providers.look_up(key.provider, key.server, key.secret, position, call=call)
    except providers.Failed:
        # The provider reads each response before it can make another request.
        if call_row is not None:
            with store.changing() as conn:
                conn.execute("UPDATE lookup_calls SET failed = 1 WHERE id = ?", (call_row,))
        raise


def ask(fix: Fix, config: Mapping, *, now: float) -> tuple[Stored | None, str | None]:
    """Ask the service for the address at `fix` and keep its answer. Returns the answer,
    or None and a few words on why there is none."""
    provider = config["lookup.provider"]
    try:
        server = providers.server(provider, config["lookup.url"])
    except ValueError as exc:
        return None, str(exc)
    with store.reading() as conn:
        key = read_key(conn)
    if key is None or (key.provider, key.server) != (provider, server):
        return None, f"run {KEY_COMMAND} at your own terminal to give the lookup its key"
    try:
        found = _ask_with_bounds(key, fix.position, config["lookup.daily_max"])
    except (Unavailable, providers.Failed) as exc:
        return None, str(exc)
    return _keep_answer(fix, provider, found, now=now), None


def describe(answer: Stored, fix: Fix, *, now: float) -> dict:
    """An answer in a command's words for the fix at hand: `at` a place only when the
    fix is good and the place close, else `near` it."""
    found = answer.found
    data = {"text": found.address, "name": found.name, "word": None, "kind": found.kind,
            "looked_up": answer.looked_up, "age_s": max(0, now - answer.looked_up),
            "provider": answer.provider, "credit": found.credit}
    if found.relation == providers.SEVERAL:
        data["word"] = "several"
    if found.name is None:
        return data
    moved = distance_m(answer.position, fix.position)
    away = None if found.distance_m is None else found.distance_m + moved
    close = moved if found.relation == providers.ADDRESS else away
    at = (found.relation != providers.OTHER and fix.accuracy_m <= _AT_ACCURACY_M
          and close is not None and close <= _AT_M)
    data["word"] = "at" if at else "near"
    if not at and away is not None:
        data["distance_m"] = round(away)
    return data
