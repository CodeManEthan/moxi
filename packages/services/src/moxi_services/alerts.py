"""The alert pass: a 15-minute pass that tells the queue owner when a doctor row or a
timer's run starts failing, reminds once a day while it keeps failing, and says when it
clears.

A row is `(module, name)`. Each pass folds the rows failing now into the record's
episodes:

- A row is confirmed when it is failing in two passes in a row at most `CONFIRM_GAP_S`
  apart; a pass after a longer gap (a sleep) starts its count again. A row seen as a
  durable fact (`Failing.on_sight`) is confirmed at once.
- A confirmed row is told once per episode, whatever its detail says while it keeps
  failing.
- While a told row keeps failing, a reminder is owed each `REMIND_S` after it was told;
  the k-th is reminder number k.
- A told row that reads not failing (or is gone) in two passes in a row ends its episode
  with one cleared line; failing again inside that window keeps the same episode. A row
  that stops failing before it was told is dropped with no line.

The rows failing in a pass come from three places:

- `moxi doctor --json`, run as a child with the pass's own interpreter and bounded at
  `DOCTOR_TIMEOUT_S`: each `fail` row. A child that exits other than 0 or 1, overruns the
  bound or prints no list of rows gives the row `moxi doctor run` instead.
- services' views: each timer (of any module, a user or adopted row) whose verdict cause
  is `last-run`, as the row `services <id> last run`. Doctor gives such a run as `warn`,
  so the two never name one failure twice.
- the pass's own previous run line: one whose exit is not 0, or that reads `not-started`
  or `unreadable`, gives the row `services alerts pass`, confirmed on sight.

An owed line is an `Owed` entry: its section (`new`, `reminder` or `cleared`), its row,
the episode's `since` and `due` (the reminder number, 0 for a new or cleared line). The
fold leaves each episode untold; `mark_told` marks the entries the pass's send took.

`STATE/services/alerts.json` keeps the last pass's time, the episodes, the silent-timer
counts (`silence`) and each digest's try number. It is rebuildable: a lost or unreadable
file only starts the counts again. The whole pass holds `alerts.lock` beside it, so a pass
by hand never runs beside the timer's.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from moxi import files, proc, times
from moxi.paths import Layout

from . import silence
from .rows import MODULE

FILE = "alerts.json"
LOCK = "alerts.lock"
VERSION = 1
#: Two failing passes at most this many seconds apart confirm a row (twice the period).
CONFIRM_GAP_S = 30 * 60.0
#: A told row still failing is owed a reminder each this many seconds.
REMIND_S = 24 * 3600.0
#: The order of a message's sections.
SECTIONS = ("new", "reminder", "cleared")
#: The bound on the doctor child, in seconds.
DOCTOR_TIMEOUT_S = 300.0
#: The pass's own timer, whose run lines show a pass that crashed.
TIMER = "alerts"
#: The row a doctor child that gave no rows is told as, and its fix.
DOCTOR_ROW = ("moxi", "doctor run")
DOCTOR_FIX = "run moxi doctor by hand to see it"
#: The row a crashed previous pass is told as.
PASS_ROW = (MODULE, "alerts pass")


@dataclass(frozen=True)
class Failing:
    """A row failing in this pass: its module, its name, its detail and the fix to run.
    `on_sight` marks a durable fact, confirmed at its first pass."""

    module: str
    name: str
    detail: str
    fix: str | None = None
    on_sight: bool = False

    @property
    def row(self) -> tuple[str, str]:
        """The row's identity, `(module, name)`."""
        return (self.module, self.name)


@dataclass(frozen=True)
class Episode:
    """One row's episode as the record keeps it: `since` (its first failing pass, ISO
    8601 UTC), `streak` (failing passes in a row), `told` (when it was told, None before),
    `reminded` (the number of the last reminder told, 0 for none), `clear_streak`
    (not-failing passes in a row since it was told), the last detail and fix seen, and
    `undelivered` (its last owed line was given up on after its third key)."""

    module: str
    name: str
    since: str
    streak: int = 1
    told: str | None = None
    reminded: int = 0
    clear_streak: int = 0
    detail: str = ""
    fix: str | None = None
    undelivered: bool = False

    @property
    def row(self) -> tuple[str, str]:
        """The row's identity, `(module, name)`."""
        return (self.module, self.name)

    def as_dict(self) -> dict:
        """The fields, as `alerts.json` holds them."""
        return {"module": self.module, "name": self.name, "since": self.since,
                "streak": self.streak, "told": self.told, "reminded": self.reminded,
                "clear_streak": self.clear_streak, "detail": self.detail,
                "fix": self.fix, "undelivered": self.undelivered}


@dataclass(frozen=True)
class Owed:
    """One line a pass owes: its section, its row, the episode's `since` and `due` (the
    reminder number, 0 for a new or cleared line), with the row's detail and fix."""

    section: str
    module: str
    name: str
    since: str
    due: int = 0
    detail: str = ""
    fix: str | None = None

    @property
    def row(self) -> tuple[str, str]:
        """The row's identity, `(module, name)`."""
        return (self.module, self.name)

    @property
    def entry(self) -> tuple[str, str, str, str, int]:
        """What identifies the line in a key's digest."""
        return (self.section, self.module, self.name, self.since, self.due)


@dataclass(frozen=True)
class Record:
    """`alerts.json`: the last pass's time (None before the first), each row's episode,
    the silent-timer counts, and each digest's try number."""

    at: str | None = None
    episodes: dict[tuple[str, str], Episode] = field(default_factory=dict)
    silent: dict[str, silence.Count] = field(default_factory=dict)
    tries: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        """The record as `alerts.json` holds it."""
        return {"v": VERSION, "at": self.at,
                "episodes": [self.episodes[row].as_dict() for row in sorted(self.episodes)],
                "silent": silence.as_record(self.silent),
                "tries": {digest: self.tries[digest] for digest in sorted(self.tries)}}


def path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/services/alerts.json`."""
    return Layout(MODULE).state_dir(env) / FILE


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    """The lock a pass holds, beside the record."""
    return Layout(MODULE).state_dir(env) / LOCK


def iso(epoch: float) -> str:
    """Epoch seconds as ISO 8601 UTC, to the second, as the record stores a time."""
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds").replace(
        "+00:00", "Z")


def epoch(text: str) -> float:
    """An ISO 8601 time as epoch seconds."""
    return datetime.fromisoformat(text).timestamp()


def _episode(entry: Mapping) -> Episode:
    told = entry.get("told")
    fix = entry.get("fix")
    found = Episode(module=str(entry["module"]), name=str(entry["name"]),
                    since=str(entry["since"]), streak=int(entry.get("streak", 1)),
                    told=None if told is None else str(told),
                    reminded=int(entry.get("reminded", 0)),
                    clear_streak=int(entry.get("clear_streak", 0)),
                    detail=str(entry.get("detail", "")),
                    fix=None if fix is None else str(fix),
                    undelivered=entry.get("undelivered") is True)
    epoch(found.since)
    if found.told is not None:
        epoch(found.told)
    return found


def read_record(env: Mapping[str, str] | None = None) -> Record:
    """The record; an empty one when the file is absent. Raises `ValueError` (or
    `KeyError`, `TypeError`, `OSError`) for a file that doesn't read as this version's
    record."""
    try:
        raw = path(env).read_text(encoding="utf-8")
    except FileNotFoundError:
        return Record()
    value = json.loads(raw)
    if not isinstance(value, dict) or value.get("v") != VERSION or not isinstance(
            value.get("episodes"), list):
        raise ValueError("alerts.json has a shape this services can't read")
    at = value.get("at")
    if at is not None:
        epoch(str(at))
    episodes = {}
    for entry in value["episodes"]:
        found = _episode(entry)
        episodes[found.row] = found
    tries = {str(digest): int(n) for digest, n in (value.get("tries") or {}).items()}
    return Record(at=None if at is None else str(at), episodes=episodes,
                  silent=silence.from_record(value.get("silent")), tries=tries)


def write_record(record: Record, env: Mapping[str, str] | None = None) -> None:
    """Write the record whole, atomically."""
    files.atomic_write(path(env), json.dumps(record.as_dict(), indent=2) + "\n")


def gap_s(record: Record, now: float) -> float | None:
    """The seconds since the record's last pass; None before a first pass."""
    return None if record.at is None else now - epoch(record.at)


def due(episode: Episode, now: float) -> int:
    """The number of the newest reminder a told episode has come to by `now`: k once k
    times `REMIND_S` have passed since it was told; 0 for an untold one."""
    if episode.told is None:
        return 0
    return max(0, int((now - epoch(episode.told)) // REMIND_S))


def fold(before: Mapping[tuple[str, str], Episode], failing: Iterable[Failing], *,
         now: float, gap_s: float | None) -> tuple[dict[tuple[str, str], Episode],
                                                   list[Owed]]:
    """Each row's episode after this pass, and the lines owed, in section then row order.
    `gap_s` is the seconds since the last pass (None when there was none); a gap over
    `CONFIRM_GAP_S` starts an untold row's count again. An episode owed its cleared line
    stays until `mark_told` drops it."""
    at = iso(now)
    in_a_row = gap_s is not None and 0 <= gap_s <= CONFIRM_GAP_S
    after: dict[tuple[str, str], Episode] = {}
    owed: list[Owed] = []
    now_failing = {one.row: one for one in failing}
    for row, one in now_failing.items():
        prev = before.get(row)
        if prev is not None and prev.told is not None:
            episode = replace(prev, streak=prev.streak + 1, clear_streak=0,
                              detail=one.detail, fix=one.fix)
            number = due(episode, now)
            if number > episode.reminded:
                owed.append(Owed("reminder", *row, episode.since, number, one.detail,
                                 one.fix))
        else:
            if prev is not None and in_a_row:
                episode = replace(prev, streak=prev.streak + 1, detail=one.detail,
                                  fix=one.fix)
            else:
                episode = Episode(*row, since=at, detail=one.detail, fix=one.fix)
            if one.on_sight or episode.streak >= 2:
                owed.append(Owed("new", *row, episode.since, 0, one.detail, one.fix))
        after[row] = episode
    for row, prev in before.items():
        if row in now_failing or prev.told is None:
            continue
        episode = replace(prev, streak=0, clear_streak=prev.clear_streak + 1)
        if episode.clear_streak >= 2:
            owed.append(Owed("cleared", *row, episode.since, 0, prev.detail, prev.fix))
        after[row] = episode
    owed.sort(key=lambda line: (SECTIONS.index(line.section), line.row))
    return after, owed


def mark_told(episodes: Mapping[tuple[str, str], Episode], owed: Iterable[Owed], *,
              now: float, undelivered: bool = False) -> dict[tuple[str, str], Episode]:
    """The episodes with the lines `owed` marked told at `now`: a new line sets `told`, a
    reminder sets `reminded` to its number, a cleared line ends the episode. With
    `undelivered`, each is marked so (the send was given up on)."""
    after = dict(episodes)
    for line in owed:
        episode = after.get(line.row)
        if episode is None:
            continue
        if line.section == "cleared":
            del after[line.row]
        elif line.section == "new":
            after[line.row] = replace(episode, told=iso(now), reminded=0,
                                      undelivered=undelivered)
        else:
            after[line.row] = replace(episode, reminded=max(episode.reminded, line.due),
                                      undelivered=undelivered)
    return after


# -- the failing set ----------------------------------------------------------------------

def interpreter(executable: str | None = None) -> str:
    """The interpreter the doctor child runs with: the pass's own, apart from a Windows
    `pythonw.exe`, which gives a child no output to read, for the `python.exe` beside it
    when there is one."""
    found = executable or sys.executable
    head, tail = os.path.split(found)
    if tail.lower().startswith("pythonw"):
        console = os.path.join(head, "python" + tail[len("pythonw"):])
        if os.path.exists(console):
            return console
    return found


def doctor_argv(executable: str | None = None) -> list[str]:
    """The doctor child's command line."""
    return [interpreter(executable), "-I", "-m", "moxi", "doctor", "--json"]


def _last_line(text: object) -> str:
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    lines = [one.strip() for one in str(text or "").splitlines() if one.strip()]
    return lines[-1] if lines else ""


def _doctor_failed(what: str, stderr: object) -> Failing:
    last = _last_line(stderr)
    return Failing(*DOCTOR_ROW, f"{what}: {last}" if last else what, DOCTOR_FIX)


def doctor_rows(*, timeout_s: float = DOCTOR_TIMEOUT_S,
                run: Callable[..., subprocess.CompletedProcess] = proc.run,
                argv: Sequence[str] | None = None
                ) -> tuple[list[dict], Failing | None]:
    """Run `moxi doctor --json` as a child bounded at `timeout_s`, and give its rows. A
    child that exits other than 0 or 1, overruns the bound, can't start, or prints
    anything but a list of rows gives no rows and the failing row `moxi doctor run`."""
    try:
        done = run(list(argv or doctor_argv()), timeout_s=timeout_s, end_tree=True)
    except subprocess.TimeoutExpired as exc:
        return [], _doctor_failed(f"no answer in {timeout_s:g} s", exc.stderr)
    except OSError as exc:
        return [], Failing(*DOCTOR_ROW, f"it did not start: {exc}", DOCTOR_FIX)
    if done.returncode not in (0, 1):
        return [], _doctor_failed(f"exit {done.returncode}", done.stderr)
    out = done.stdout.decode("utf-8", "replace") if isinstance(done.stdout, bytes) else done.stdout
    try:
        rows = json.loads(out or "")
    except ValueError:
        rows = None
    if not isinstance(rows, list) or not all(
            isinstance(row, dict) and isinstance(row.get("module"), str)
            and isinstance(row.get("name"), str) and isinstance(row.get("state"), str)
            for row in rows):
        return [], _doctor_failed(f"exit {done.returncode} with no list of rows",
                                  done.stderr)
    return rows, None


def failing_rows(rows: Iterable[Mapping]) -> list[Failing]:
    """The doctor rows that read `fail`, as failing rows; `warn` and `off` are never told."""
    out = []
    for row in rows:
        if row.get("state") != "fail":
            continue
        fix = row.get("fix")
        out.append(Failing(row["module"], row["name"], str(row.get("detail") or ""),
                           None if fix is None else str(fix)))
    return out


def failing_views(views: Iterable) -> list[Failing]:
    """Each services view whose timer's newest run failed (verdict cause `last-run`), as
    the row `services <id> last run` with the verdict's reason and fix."""
    return [Failing(MODULE, f"{view.row.id} last run", view.verdict.reason,
                    view.verdict.fix)
            for view in views if view.verdict.cause == "last-run"]


def pass_failed(lines: Sequence[Mapping]) -> Failing | None:
    """The row `services alerts pass` when the pass's previous run line (the last of
    `lines`) shows it did not complete: an exit other than 0, `not-started` or
    `unreadable`. A completed pass and a busy lock both exit 0."""
    if not lines:
        return None
    line = lines[-1]
    result, code = line.get("result"), line.get("exit")
    if result in ("not-started", "unreadable"):
        what = f"its last run read {result}"
    elif result == "ran" and code != 0:
        what = f"its last run exited {code}"
    else:
        return None
    at = line.get("at")
    if isinstance(at, str):
        what += f" at {times.moment(at)}"
    return Failing(*PASS_ROW, what, f"moxi services show {MODULE}/{TIMER}", on_sight=True)


def failing_set(doctor: Iterable[Mapping], doctor_failed: Failing | None,
                views: Iterable, last_pass: Sequence[Mapping]) -> list[Failing]:
    """Every row failing in this pass, once each by `(module, name)`, in row order."""
    found: dict[tuple[str, str], Failing] = {}
    extra = [one for one in (doctor_failed, pass_failed(last_pass)) if one is not None]
    for one in [*failing_rows(doctor), *failing_views(views), *extra]:
        found.setdefault(one.row, one)
    return [found[row] for row in sorted(found)]


__all__ = ["CONFIRM_GAP_S", "REMIND_S", "SECTIONS", "Episode", "Failing", "Owed",
           "DOCTOR_FIX", "DOCTOR_ROW", "DOCTOR_TIMEOUT_S", "PASS_ROW", "Record", "TIMER",
           "doctor_argv", "doctor_rows", "due", "epoch", "failing_rows", "failing_set",
           "failing_views", "fold", "gap_s", "interpreter", "iso", "lock_path",
           "mark_told", "pass_failed", "path", "read_record", "write_record"]
