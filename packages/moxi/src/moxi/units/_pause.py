"""The pause records the gate reads: put, end and read a timer's pause entries.

A timer's pause record is `STATE/moxi/pauses/<module>-<name>.json`, named by the record
name in its gate's `--record` (`moxi.run.pause_path`, which also holds the record's
shape). While any entry stands, the gate skips the timer's runs; past an entry's `until`
it runs again with nobody acting. A pause turns nothing off and touches no unit, switch
or approval.

    put_pause(module, name, until=, by=, why=, replacing=None)
                                  add an entry; give back the entries `replacing` removed
    end_pauses(module, name, match)
                                  remove the entries `match` takes; give them back
    end_all_pauses(module, name, force=False)
                                  remove every entry; `force` empties a record that can't
                                  be read
    pauses(module, name)          the entries, read without removing any
    pause_records()               each record that holds an entry or can't be read
    pause_of(module, name, at=None)
                                  how a timer's pause reads for status (`Pause`, or None)
    has_run_out(entry, at=None)   whether an entry's `until` is past

Every write goes through `moxi.files.update`, under the record's own lock and in one
step, so a gate beside it reads the old list or the new one. Each list is checked with
`moxi.run.pause_entries` before it is written. An emptied record stays as a file with an
empty list, so nothing is deleted under a gate on Windows. A removed entry is always
given back to the caller, one whose `until` is past included, so the caller can tell of
it first. A record that can't be read raises `PauseUnreadable`; only
`end_all_pauses(..., force=True)` writes over it.

`by` is who made an entry, a table of short strings (a comms name, a session id, a
harness, the operator) that the core stores and shows and decides nothing from. Status
shows its `name` when it has one, else its values joined by spaces.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .. import files, paths, run, times
from ._types import Pause

#: A pause record's suffix in `STATE/moxi/pauses/`.
SUFFIX = ".json"


class PauseUnreadable(Exception):
    """A pause record that can't be read: `path` is its file, `text` says why."""

    def __init__(self, path: str, text: str):
        super().__init__(text)
        self.path = path
        self.text = text


@dataclass(frozen=True)
class PauseRecord:
    """One timer's pause record as `pause_records` found it. `entries` is None when it
    can't be read, with `problem` saying why; else every entry, run out or not."""

    module: str
    name: str
    path: str
    entries: tuple[dict, ...] | None
    problem: str = ""


def _check(module: str, name: str) -> None:
    try:
        run._record(f"{module}/{name}")
    except run.UsageError as exc:
        raise ValueError(str(exc)) from None


def pauses(module: str, name: str) -> list[dict]:
    """The entries of `<module>/<name>`'s pause record, run out or not, removing none:
    the empty list when there is no record. Raises `PauseUnreadable`."""
    _check(module, name)
    entries, why = run.read_pause(module, name)
    if entries is None:
        raise PauseUnreadable(str(run.pause_path(module, name)), why)
    return entries


def has_run_out(entry: Mapping, at: float | None = None) -> bool:
    """Whether `entry`'s `until` is past at `at` (now when None). A kept entry never runs
    out."""
    until = entry["until"]
    return until is not None and until <= (time.time() if at is None else at)


def put_pause(module: str, name: str, *, until: float | None, by: Mapping[str, str],
              why: str, replacing: Callable[[dict], bool] | None = None,
              at: float | None = None) -> list[dict]:
    """Add one entry to `<module>/<name>`'s pause record: `until` (seconds since 1970,
    None for a kept one), `by`, `why`, and `at` (now when None). First it removes each
    entry `replacing` takes, and gives those back, run out or not. Raises
    `PauseUnreadable` for a record that can't be read, and `ValueError` for an entry
    the gate couldn't read."""
    entry = {"until": until, "by": dict(by), "at": time.time() if at is None else at,
             "why": why}
    run.pause_entries(json.dumps({"entries": [entry]}))
    removed: list[dict] = []

    def change(entries: list[dict]) -> list[dict]:
        kept = []
        for old in entries:
            (removed if replacing is not None and replacing(old) else kept).append(old)
        return [*kept, entry]

    _change(module, name, change)
    return removed


def end_pauses(module: str, name: str, match: Callable[[dict], bool]) -> list[dict]:
    """Remove each entry of `<module>/<name>`'s pause record that `match` takes, and give
    them back, run out or not. No record removes nothing. Raises `PauseUnreadable`."""
    removed: list[dict] = []

    def change(entries: list[dict]) -> list[dict]:
        kept = []
        for old in entries:
            (removed if match(old) else kept).append(old)
        return kept

    _change(module, name, change, create=False)
    return removed


def end_all_pauses(module: str, name: str, *, force: bool = False) -> list[dict]:
    """Remove every entry of `<module>/<name>`'s pause record and give them back. A
    record that can't be read raises `PauseUnreadable`, unless `force`: then it is
    written as an empty list and nothing is given back."""
    removed: list[dict] = []

    def change(entries: list[dict]) -> list[dict]:
        removed.extend(entries)
        return []

    _change(module, name, change, create=False, force=force)
    return removed


def _change(module: str, name: str, change: Callable[[list[dict]], list[dict]], *,
            create: bool = True, force: bool = False) -> None:
    _check(module, name)
    path = run.pause_path(module, name)
    if not create and not path.exists():
        return

    def step(data: bytes | None) -> bytes:
        entries: list[dict] = []
        if data is not None:
            try:
                entries = run.pause_entries(data)
            except ValueError as exc:
                if not force:
                    raise PauseUnreadable(str(path), f"{path} is not a pause record "
                                                     f"({exc})") from None
        new = change(entries)
        text = json.dumps({"entries": new}, indent=1) + "\n"
        run.pause_entries(text)
        return text.encode("utf-8")

    try:
        files.update(path, step)
    except OSError as exc:
        raise PauseUnreadable(str(path), f"{path} cannot be read or written ({exc})") from exc


def pause_records() -> list[PauseRecord]:
    """Each pause record that holds an entry, run out or not, or can't be read, sorted
    by file name. A file whose name is not `<module>-<name>.json` is passed over."""
    pauses_dir = paths.core().state_dir() / run.PAUSES_DIR
    try:
        found = sorted(pauses_dir.iterdir())
    except FileNotFoundError:
        return []
    out = []
    for path in found:
        if path.suffix != SUFFIX or path.name.startswith("."):
            continue
        module, hyphen, name = path.name[:-len(SUFFIX)].partition("-")
        try:
            _check(module, name)
        except ValueError:
            continue
        entries, why = run.read_pause(module, name)
        if entries is None:
            out.append(PauseRecord(module, name, str(path), None, why))
        elif entries:
            out.append(PauseRecord(module, name, str(path), tuple(entries)))
    return out


def pause_of(module: str, name: str, at: float | None = None) -> Pause | None:
    """How `<module>/<name>`'s pause reads at `at` (now when None): None while no entry
    stands; else a `Pause` whose `text` says each standing entry, joined by `; `:
    `paused until <time> by NAME` or `kept off by NAME: WHY`. Its `level` is `off` while
    only timed entries stand, `warn` with a kept one, and `fail` for a record that can't
    be read."""
    path = str(run.pause_path(module, name))
    entries, why = run.read_pause(module, name)
    if entries is None:
        return Pause("fail", f"its pause record can't be read: {why}", path)
    now = time.time() if at is None else at
    standing = [entry for entry in entries if not has_run_out(entry, now)]
    if not standing:
        return None
    words = []
    for entry in standing:
        who = _who(entry["by"])
        if entry["until"] is None:
            words.append(f"kept off by {who}: {entry['why']}")
        else:
            words.append(f"paused until {times.near(entry['until'], now=now)} by {who}")
    level = "warn" if any(entry["until"] is None for entry in standing) else "off"
    return Pause(level, "; ".join(words), path, tuple(standing))


def _who(by: Mapping[str, str]) -> str:
    return by.get("name") or " ".join(v for v in by.values() if v) or "nobody named"


__all__ = ["PauseRecord", "PauseUnreadable", "end_all_pauses", "end_pauses",
           "has_run_out", "pause_of", "pause_records", "pauses", "put_pause"]
