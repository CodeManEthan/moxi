"""What Audio keeps between runs: the two mutes, the quiet hours, and the one sound that
plays now.

The person's mute and an agent's are two marks, each with its own end (`until`, None for
none). An agent's mute never changes the person's mark, and a later agent's mute keeps
the later end of the two, so it can't shorten one. Sound is silent while either holds.
Only `unmute` clears them, and the command lets the person alone run it.

One sound at a time on this account: the speaker that plays holds the lock file
`playing.lock` in the state directory for as long as it is open, and writes who plays
what beside it in `playing.json`. The system frees the lock when that program ends,
however it ends, so a record whose lock nobody holds is no sound.

Times are read from the clock `clock()` returns, which `moxi_audio.testing` replaces.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from moxi import files, paths, times

MODULE = "audio"
STATE_FILE = "state.json"
PLAYING_FILE = "playing.json"
PLAYING_LOCK = "playing.lock"

#: The mutes' marks, the person's first.
MARKS = ("person", "agent")

_QUIET = re.compile(r"(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})", re.ASCII)


class Clock(Protocol):
    """Wall time and a steady clock, in seconds, and a sleep."""

    def time(self) -> float: ...

    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class SystemClock:
    """The computer's own clock."""

    def time(self) -> float:
        return time.time()

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


_clock: list[Clock] = []


def clock() -> Clock:
    """The clock audio reads: the computer's, or the one a test put in its place."""
    return _clock[-1] if _clock else SystemClock()


def use_clock(replacement: Clock | None) -> None:
    """Read `replacement` from now on; None goes back to the computer's clock."""
    _clock.clear()
    if replacement is not None:
        _clock.append(replacement)


@dataclass(frozen=True)
class Mute:
    """One mark: who set it, when, and until when (None: until somebody unmutes)."""

    by: Literal["person", "agent"]
    at: float
    until: float | None

    def holds(self, now: float) -> bool:
        return self.until is None or now < self.until


@dataclass(frozen=True)
class Playing:
    """The sound that plays now: who plays it (the caller's own word), what, the
    program's pid and when it began."""

    by: str
    what: str
    pid: int
    at: float


@dataclass(frozen=True)
class Status:
    """Both mutes that hold now (None where one doesn't), whether quiet hours hold, the
    quiet hours as set, and what plays now (None for nothing)."""

    person_mute: Mute | None
    agent_mute: Mute | None
    quiet: bool
    quiet_between: str
    playing: Playing | None

    @property
    def mutes(self) -> tuple[Mute, ...]:
        return tuple(mark for mark in (self.person_mute, self.agent_mute) if mark)


def state_dir() -> Path:
    return paths.Layout(MODULE).state_dir()


def _state_path() -> Path:
    return state_dir() / STATE_FILE


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _mark(data: dict, by: str) -> Mute | None:
    found = data.get(f"{by}_mute")
    if not isinstance(found, dict):
        return None
    at, until = found.get("at"), found.get("until")
    if not isinstance(at, (int, float)) or not (until is None or isinstance(until, (int, float))):
        return None
    return Mute(by, float(at), None if until is None else float(until))  # type: ignore[arg-type]


def mutes(now: float | None = None) -> tuple[Mute, ...]:
    """The marks that hold at `now` (default: the clock's time), the person's first."""
    now = clock().time() if now is None else now
    data = _read(_state_path())
    return tuple(mark for by in MARKS if (mark := _mark(data, by)) and mark.holds(now))


def mute(*, by: Literal["person", "agent"], for_minutes: int | None = None) -> Mute:
    """Set `by`'s mark, for `for_minutes` from now or without an end, and return the mark
    that holds for `by` afterwards. The person's mark is the person's new word; an agent's
    keeps the later end of the old mark and the new one. The other mark is left as it
    is."""
    if by not in MARKS:
        raise ValueError(f"a mute is the person's or an agent's, not {by!r}")
    now = clock().time()
    until = None if for_minutes is None else now + for_minutes * 60
    kept: list[Mute] = []

    def change(old: bytes | None) -> bytes:
        data = _decoded(old)
        new = Mute(by, now, until)
        before = _mark(data, by)
        if by == "agent" and before is not None and before.holds(now):
            if before.until is None or (until is not None and before.until > until):
                new = before
        data[f"{by}_mute"] = {"at": new.at, "until": new.until}
        kept.append(new)
        return _encoded(data)

    files.update(_state_path(), change)
    return kept[0]


def unmute() -> tuple[Mute, ...]:
    """Clear both marks and return those that held."""
    now = clock().time()
    held: list[Mute] = []

    def change(old: bytes | None) -> bytes:
        data = _decoded(old)
        held.extend(mark for by in MARKS if (mark := _mark(data, by)) and mark.holds(now))
        for by in MARKS:
            data.pop(f"{by}_mute", None)
        return _encoded(data)

    files.update(_state_path(), change)
    return tuple(held)


def _decoded(old: bytes | None) -> dict:
    if not old:
        return {}
    try:
        data = json.loads(old.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _encoded(data: dict) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")


def quiet_span(text: str) -> tuple[int, int] | None:
    """Quiet hours `HH:MM-HH:MM` as minutes of the day where they begin and end; None for
    none (empty text). An end before the beginning runs past midnight. Raises
    `ValueError` for anything else, and for a span that begins where it ends."""
    text = text.strip()
    if not text:
        return None
    found = _QUIET.fullmatch(text)
    if found is None:
        raise ValueError(f"quiet hours are HH:MM-HH:MM, such as 22:00-08:00, not {text!r}")
    begin_h, begin_m, end_h, end_m = (int(part) for part in found.groups())
    if begin_h > 23 or end_h > 23 or begin_m > 59 or end_m > 59:
        raise ValueError(f"{text!r} names no time of day")
    begin, end = begin_h * 60 + begin_m, end_h * 60 + end_m
    if begin == end:
        raise ValueError(f"quiet hours {text!r} begin where they end")
    return begin, end


def is_quiet(text: str, at: float | None = None) -> bool:
    """Whether the quiet hours `text` hold at `at` (default: the clock's time), in the
    zone Moxi shows times in. Text that names no hours holds none."""
    try:
        span = quiet_span(text)
    except ValueError:
        return False
    if span is None:
        return False
    at = clock().time() if at is None else at
    local = datetime.fromtimestamp(at, tz=times.zone())
    minute = local.hour * 60 + local.minute
    begin, end = span
    return begin <= minute < end if begin < end else minute >= begin or minute < end


def quiet_between() -> str:
    """The quiet hours as set, empty for none."""
    from . import settings

    return str(settings.current()["play.quiet_between"])


class TurnHeld(Exception):
    """This program holds the one sound's turn already, in another of its streams."""


#: The lock files whose turn a stream of this program holds now.
_claimed: set[str] = set()
_claimed_guard = threading.Lock()


@contextmanager
def claim() -> Iterator[None]:
    """Take the one sound's turn for the length of the block, at once or not at all:
    raises `files.LockTimeout` while another program plays, and `TurnHeld` while this one
    does. Any other error, such as the write guard's in a test, comes through as itself."""
    path = state_dir() / PLAYING_LOCK
    key = os.path.abspath(path)
    with _claimed_guard:
        if key in _claimed:
            raise TurnHeld(f"{path} is held by this program")
        _claimed.add(key)
    try:
        state_dir().mkdir(parents=True, exist_ok=True)
        with files.lock(path, timeout_s=0):
            yield
    finally:
        with _claimed_guard:
            _claimed.discard(key)


def write_playing(*, by: str, what: str) -> Playing:
    """Say who plays what, under a held `claim`."""
    playing = Playing(by=by, what=what, pid=os.getpid(), at=clock().time())
    files.atomic_write(state_dir() / PLAYING_FILE,
                       _encoded({"by": by, "what": what, "pid": playing.pid,
                                 "at": playing.at}))
    return playing


def clear_playing() -> None:
    """Take the record of the sound away, under the `claim` that wrote it."""
    try:
        (state_dir() / PLAYING_FILE).unlink()
    except FileNotFoundError:
        pass


def playing() -> Playing | None:
    """The sound that plays now, or None: a record whose lock nobody holds is none."""
    if not files.lock_held(state_dir() / PLAYING_LOCK):
        return None
    data = _read(state_dir() / PLAYING_FILE)
    by, what, pid, at = data.get("by"), data.get("what"), data.get("pid"), data.get("at")
    if not (isinstance(by, str) and isinstance(what, str) and isinstance(pid, int)
            and isinstance(at, (int, float))):
        return Playing(by="unknown", what="sound", pid=0, at=0.0)
    return Playing(by=by, what=what, pid=pid, at=float(at))


def status() -> Status:
    now = clock().time()
    held = {mark.by: mark for mark in mutes(now)}
    between = quiet_between()
    return Status(person_mute=held.get("person"), agent_mute=held.get("agent"),
                  quiet=is_quiet(between, now), quiet_between=between, playing=playing())
