"""Make a person-only change as the person, or with their approval of the exact change."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict, dataclass

from moxi import exit as codes
from moxi import modules, terminal
from moxi.paths import UnfencedTest
from moxi.store import StoreError

from . import store
from .access import Caller

_PROGRAM = ("moxi", "tracker")
_MODULE = "tracker"
_LAUNCHER_INTERFACE = 12


class Withheld(Exception):
    def __init__(self, message: str, *, code: int = codes.REFUSED):
        super().__init__(message)
        self.exit_code = code


def change_digest(words: tuple[str, ...], rows: list) -> str:
    """Bind an approval to this store, the command's words and the rows it would change."""
    payload = json.dumps((str(store.store_path().resolve()), words, rows))
    return "tracker:" + hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class Removal:
    words: tuple[str, ...]
    name: str | None = None
    report_id: int | None = None
    before: float | None = None
    sender: str | None = None
    since: float | None = None
    lookup_id: int | None = None
    is_lookup: bool = False
    creates_store = False

    def subject(self, count: int) -> str:
        if self.name is not None:
            return "place" if count == 1 else "places"
        if self.is_lookup:
            return "stored address" if count == 1 else "stored addresses"
        return "report" if count == 1 else "reports"

    def _lookup_selector(self) -> tuple[str, tuple]:
        return ("", ()) if self.lookup_id is None else ("WHERE id = ?", (self.lookup_id,))

    def _report_selector(self) -> tuple[str, tuple]:
        if self.report_id is not None:
            return "WHERE id = ?", (self.report_id,)
        if self.before is not None:
            return "WHERE at < ?", (self.before,)
        if self.sender is not None:
            if self.since is not None:
                return "WHERE sender = ? AND arrived >= ?", (self.sender, self.since)  # noqa: MX7 -- SQLite bindings
            return "WHERE sender = ?", (self.sender,)
        return "", ()

    def rows(self, conn: sqlite3.Connection | None) -> list:
        if conn is None:
            return []
        if self.name is not None:
            place = store.read_places(conn).get(self.name)
            return [] if place is None else [asdict(place)]
        if self.is_lookup:
            where, parameters = self._lookup_selector()
            return conn.execute(
                "SELECT id, lat, lon, looked_up, address, name FROM lookup_answers "
                f"{where} ORDER BY id", parameters).fetchall()
        where, parameters = self._report_selector()
        return conn.execute(f"SELECT id, at, arrived, sender, fields FROM reports {where} ORDER BY id",
                            parameters).fetchall()

    def apply(self, conn: sqlite3.Connection) -> int:
        if self.name is not None:
            return store.remove_place(conn, self.name)
        if self.is_lookup:
            where, parameters = self._lookup_selector()
            return conn.execute(f"DELETE FROM lookup_answers {where}", parameters).rowcount
        where, parameters = self._report_selector()
        return conn.execute(f"DELETE FROM reports {where}", parameters).rowcount

    def act(self, rows: list) -> str:
        return f"remove {len(rows)} Tracker {self.subject(len(rows))}"

    def digest(self, rows: list) -> str:
        return change_digest(self.words, rows)


def _call(fn, *args):
    try:
        return fn(*args)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- an unusable approval must refuse the change
        raise Withheld("the launcher could not handle approval. "
                       + " ".join(str(exc).splitlines())) from None


def _ask(api, change, rows: list, command: tuple[str, ...]) -> None:
    words = terminal.pasted_line(command)
    act = change.act(rows)
    question = f"{act[0].upper()}{act[1:]}? {words}"
    asked = _call(api.ask_approval, _MODULE, question, change.digest(rows), command)
    if asked.outcome == "no-door" or not asked.id:
        if asked.state == "untold" and asked.id and not any(
                "another call is sending" in line for line in asked.lines):
            _call(api.end_approval, _MODULE, asked.id, "Tracker approval could not reach you")
        raise Withheld(f"the launcher could not ask for approval. Run at your own terminal: {words}")
    end = command.index("--") if "--" in command else len(command)
    again = terminal.pasted_line((*command[:end], "--request", asked.id, *command[end:]))
    followed = (f"remove {len(rows)} {change.subject(len(rows))}"
                if isinstance(change, Removal) and change.is_lookup else act)
    raise Withheld(f"request {asked.id} asks for approval to {followed}. After a yes, run {again}",
                   code=codes.TEMPFAIL)


def run(change, caller: Caller, request: str | None) -> int:
    """Apply a change that has `words`, `rows`, `act`, `apply`, `digest` and `creates_store`."""
    command = (*_PROGRAM, *change.words)
    if caller is Caller.PERSON_SIDE:
        raise Withheld("run at your own terminal: " + terminal.pasted_line(command))
    if caller is Caller.PERSON:
        if not change.creates_store and not store.store_path().exists():
            return 0
        with store.changing() as conn:
            return change.apply(conn)
    try:
        found = modules.load("launcher", interface=_LAUNCHER_INTERFACE)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- fall back to the person's command
        found = None
    api = found.api if found is not None and found.ok else None
    if api is None or not all(callable(getattr(api, name, None)) for name in (
            "ask_approval", "end_approval", "free_approval", "use_approval")):
        raise Withheld("launcher approval is unavailable. Run at your own terminal: "
                       + terminal.pasted_line(command))

    if request is None:
        with store.reading() as conn:
            rows = change.rows(conn)
        if not rows:
            return 0
        _ask(api, change, rows, command)

    if not change.creates_store and not store.store_path().exists():
        raise Withheld("the Tracker store is gone. Ask again for the change you want")
    used = False
    try:
        with store.changing() as conn:
            result = _call(api.use_approval, _MODULE, request, change.digest(change.rows(conn)))
            if result.outcome != "used":
                stopped = result.stopped or result.state
                if stopped in ("asked", "untold"):
                    raise Withheld("the approval request is waiting for an answer", code=codes.TEMPFAIL)
                if stopped == "other-digest":
                    raise Withheld("the command or its matching rows changed. Ask again")
                raise Withheld(f"the launcher did not approve this change ({stopped})")
            used = True
            return change.apply(conn)
    except (OSError, sqlite3.Error, StoreError):
        if used:
            _call(api.free_approval, _MODULE, request)
        raise
