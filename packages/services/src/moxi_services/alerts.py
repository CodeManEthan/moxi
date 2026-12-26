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
- A pass that could not read a row's source says nothing of it: each episode keeps the
  sources its row comes from (`Episode.sources`), and an episode a pass did not see
  failing while one of its sources went unread stays as it was, neither cleared nor
  counted, and owes no line. An untold row counted once keeps its count over such a
  pass, and its next failing pass confirms it only while that pass is at most
  `CONFIRM_GAP_S` after the one that counted it.

The rows failing in a pass come from three places:

- `moxi doctor --json`, run as a child with the pass's own interpreter and bounded at
  `DOCTOR_TIMEOUT_S`: each `fail` row, of the source `doctor`. A child that exits other
  than 0 or 1, overruns the bound or prints no list of rows gives the row `moxi doctor
  run` instead, and the source `doctor` is not read in that pass.
- services' views: each timer (of any module, services' own included, a user or adopted
  row) whose verdict cause is `last-run`, as the row `services <id> last run`. Doctor
  gives such a run as `warn`, so the two never name one failure twice. The pass's own
  timer, `services/alerts`, is the one left out: its failure is the next source's row. A
  module timer's row is of the source `supervisor`, unread when the supervisor read gave
  no unit a state but `unknown`; a user's or adopted row's is of `supervisor` and
  `store`, the store unread when services' store can't be read.
- the pass's own previous run line: one whose exit is not 0, or that reads `not-started`
  or `unreadable`, gives the row `services alerts pass`, confirmed on sight. It, and
  `moxi doctor run`, are of no source: each pass reads them.

An owed line is an `Owed` entry: its section (`new`, `reminder` or `cleared`), its row,
the episode's `since` and `due` (the reminder number, 0 for a new or cleared line). The
fold leaves each episode untold; `mark_told` marks the entries the pass's send took.

A pass's owed lines go in at most one message, through comms' teller under services'
reserved send-only name to the queue owner by name, with a heads-up subject. Its key,
`("doctor", <host>, <digest>, "try-<n>")`, hashes the lines' entries, so a key differs
whenever a line is owed again and is the same only for a retry. `n` rises after a key
that ends `incomplete` or `nobody` with no send `unknown`, up to `MAX_TRIES`; past it the
lines are marked told and undelivered and the doctor record `alerts undelivered` is
written. Lines are marked told when their key reads `sent` or `trying`, or a send of it
may have posted (`unknown`). A pass sends before it writes its record, so a pass that
dies between them recomputes the same key and the teller says it was told. Without comms
or a queue owner (a comms config that doesn't read counts as none) the message is
printed, with why, and the record kept.

Each pass also records what its read of the rows shows of their approvals: a row turned
on or off outside `moxi services` since the last act on it (`acts.settle_seen`).

Each pass then applies the awake rule (`awake`) to every alert key of the last day whose
reader is not final: an alert its owner didn't read gets a copy in the connector
identity's mail and a ring of the operator's chat, and each key's reader is kept. A key
whose reader ends `nobody` writes the doctor record `alerts undelivered`.

`STATE/services/alerts.json` keeps the last pass's time, the episodes, the silent-timer
counts (`silence`), each alert of the last `KEEP_S` by its digest, each alert key's reader
and the last ring's answer. It is rebuildable: a lost or unreadable
file only starts the counts again. The whole pass holds `alerts.lock` beside it, so a pass
by hand never runs beside the timer's.

`moxi services alerts` and the timer's `moxi-services-alerts` run one pass through
`run_and_print`: a busy lock prints "another pass is running", tells nothing and exits 0;
a pass that completes exits 0 whatever rows are failing.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from types import SimpleNamespace

import moxi.config
import moxi.doctor
import moxi.units
from moxi import files, proc, times
from moxi.paths import Layout

from . import acts, awake, rows, silence, store, verdict
from .errors import ServicesError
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
#: services' reserved send-only comms name, which every alert goes under.
SENDER = "services"
#: The comms interface whose teller takes a heads-up subject.
COMMS_INTERFACE = 6
#: An alert key's first segment, and the prefix each pass retries.
KEY_HEAD = "doctor"
#: The most keys one owed set is tried under.
MAX_TRIES = 3
#: How long the record keeps an alert, in seconds.
KEEP_S = 24 * 3600.0
#: The most rows a section of a message lists.
SECTION_CAP = 12
SECTION_TITLES = {"new": "failing:", "reminder": "still failing:", "cleared": "cleared:"}
#: The doctor record of an alert given up on.
UNDELIVERED_KEY = "alerts undelivered"
#: The bound on the doctor child, in seconds.
DOCTOR_TIMEOUT_S = 300.0
#: The pass's own timer, whose run lines show a pass that crashed.
TIMER = "alerts"
#: The row a doctor child that gave no rows is told as, and its fix.
DOCTOR_ROW = ("moxi", "doctor run")
DOCTOR_FIX = "run moxi doctor by hand to see it"
#: The row a crashed previous pass is told as.
PASS_ROW = (MODULE, "alerts pass")
#: The sources a pass reads its failing rows from: the doctor child, the supervisor and
#: services' store.
DOCTOR_SOURCE, STORE_SOURCE, SUPERVISOR_SOURCE = "doctor", "store", "supervisor"
SOURCES = (DOCTOR_SOURCE, STORE_SOURCE, SUPERVISOR_SOURCE)
#: The tail of a services view's row: `<id> last run`.
LAST_RUN = " last run"


@dataclass(frozen=True)
class Failing:
    """A row failing in this pass: its module, its name, its detail and the fix to run.
    `on_sight` marks a durable fact, confirmed at its first pass. `sources` are the
    sources it comes from (`SOURCES`), every one of which a pass must read to say it is
    not failing; none for a row each pass reads."""

    module: str
    name: str
    detail: str
    fix: str | None = None
    on_sight: bool = False
    sources: tuple[str, ...] = (DOCTOR_SOURCE,)

    @property
    def row(self) -> tuple[str, str]:
        """The row's identity, `(module, name)`."""
        return (self.module, self.name)


@dataclass(frozen=True)
class Episode:
    """One row's episode as the record keeps it: `since` (its first failing pass, ISO
    8601 UTC), `streak` (failing passes in a row), `told` (when it was told, None before),
    `reminded` (the number of the last reminder told, 0 for none), `clear_streak`
    (not-failing passes in a row since it was told), the last detail and fix seen,
    `undelivered` (its last owed line was given up on after its third key), and `sources`
    (its row's sources, as `Failing.sources`)."""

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
    sources: tuple[str, ...] = (DOCTOR_SOURCE,)

    @property
    def row(self) -> tuple[str, str]:
        """The row's identity, `(module, name)`."""
        return (self.module, self.name)

    def as_dict(self) -> dict:
        """The fields, as `alerts.json` holds them."""
        return {"module": self.module, "name": self.name, "since": self.since,
                "streak": self.streak, "told": self.told, "reminded": self.reminded,
                "clear_streak": self.clear_streak, "detail": self.detail,
                "fix": self.fix, "undelivered": self.undelivered,
                "sources": list(self.sources)}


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
    the silent-timer counts, each alert by its digest (`Alert.as_dict`), each alert key's
    reader (`awake.Reader`) and the last ring's answer."""

    at: str | None = None
    episodes: dict[tuple[str, str], Episode] = field(default_factory=dict)
    silent: dict[str, silence.Count] = field(default_factory=dict)
    alerts: dict[str, dict] = field(default_factory=dict)
    readers: dict[tuple[str, ...], awake.Reader] = field(default_factory=dict)
    ring: awake.Ring | None = None

    def as_dict(self) -> dict:
        """The record as `alerts.json` holds it."""
        return {"v": VERSION, "at": self.at,
                "episodes": [self.episodes[row].as_dict() for row in sorted(self.episodes)],
                "silent": silence.as_record(self.silent),
                "alerts": {digest: self.alerts[digest] for digest in sorted(self.alerts)},
                "readers": [self.readers[key].as_dict() for key in sorted(self.readers)],
                "ring": None if self.ring is None else self.ring.as_dict()}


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


def sources_of(row: tuple[str, str]) -> tuple[str, ...]:
    """The sources of an episode whose record keeps none, worked out from its row:
    `moxi doctor run` and `services alerts pass` none; a services view's
    `services <module>/<name> last run` the supervisor, and the store too for an id under
    `services/`, whose row may be the user's; any other row the doctor's. A doctor row of
    services is named by a word or an id, never `<id> last run`, and the core doctor's
    `timer <name> last run` and `wrap <ref> last run` start with a word and a space."""
    module, name = row
    if row in (DOCTOR_ROW, PASS_ROW):
        return ()
    head = name.removesuffix(LAST_RUN)
    if module == MODULE and head != name and "/" in head and " " not in head.split("/")[0]:
        if head.startswith(f"{MODULE}/"):
            return (STORE_SOURCE, SUPERVISOR_SOURCE)
        return (SUPERVISOR_SOURCE,)
    return (DOCTOR_SOURCE,)


def _sources(entry: Mapping, row: tuple[str, str]) -> tuple[str, ...]:
    found = entry.get("sources")
    if isinstance(found, list) and all(isinstance(one, str) for one in found):
        return tuple(sorted(set(found)))
    return sources_of(row)


def _episode(entry: Mapping) -> Episode:
    told = entry.get("told")
    fix = entry.get("fix")
    row = (str(entry["module"]), str(entry["name"]))
    found = Episode(module=str(entry["module"]), name=str(entry["name"]),
                    since=str(entry["since"]), streak=int(entry.get("streak", 1)),
                    told=None if told is None else str(told),
                    reminded=int(entry.get("reminded", 0)),
                    clear_streak=int(entry.get("clear_streak", 0)),
                    detail=str(entry.get("detail", "")),
                    fix=None if fix is None else str(fix),
                    undelivered=entry.get("undelivered") is True,
                    sources=_sources(entry, row))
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
    kept = value.get("alerts") or {}
    if not isinstance(kept, dict):
        raise ValueError("alerts.json's alerts is not a table")
    found_alerts = {str(digest): dict(entry) for digest, entry in kept.items()
                    if isinstance(entry, dict) and Alert.reads(entry)}
    return Record(at=None if at is None else str(at), episodes=episodes,
                  silent=silence.from_record(value.get("silent")), alerts=found_alerts,
                  readers=awake.readers_of(value.get("readers")),
                  ring=awake.Ring.of(value.get("ring")))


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
         now: float, gap_s: float | None, read: Iterable[str] | None = None
         ) -> tuple[dict[tuple[str, str], Episode], list[Owed]]:
    """Each row's episode after this pass, and the lines owed, in section then row order.
    `gap_s` is the seconds since the last pass (None when there was none); a gap over
    `CONFIRM_GAP_S` starts an untold row's count again. `read` names the sources this pass
    read (`SOURCES`; None for every one): an episode not failing now with a source left
    unread is kept as it was, with no line, and an untold one counted once is confirmed
    by a later failing pass only within `CONFIRM_GAP_S` of the pass that counted it. An
    episode owed its cleared line stays until `mark_told` drops it."""
    at = iso(now)
    in_a_row = gap_s is not None and 0 <= gap_s <= CONFIRM_GAP_S
    was_read = set(SOURCES if read is None else read)
    after: dict[tuple[str, str], Episode] = {}
    owed: list[Owed] = []
    now_failing = {one.row: one for one in failing}
    for row, one in now_failing.items():
        prev = before.get(row)
        if prev is not None and prev.told is not None:
            episode = replace(prev, streak=prev.streak + 1, clear_streak=0,
                              detail=one.detail, fix=one.fix, sources=one.sources)
            number = due(episode, now)
            if number > episode.reminded:
                owed.append(Owed("reminder", *row, episode.since, number, one.detail,
                                 one.fix))
        else:
            if prev is not None and in_a_row and (
                    prev.streak != 1 or 0 <= now - epoch(prev.since) <= CONFIRM_GAP_S):
                episode = replace(prev, streak=prev.streak + 1, detail=one.detail,
                                  fix=one.fix, sources=one.sources)
            else:
                episode = Episode(*row, since=at, detail=one.detail, fix=one.fix,
                                  sources=one.sources)
            if one.on_sight or episode.streak >= 2:
                owed.append(Owed("new", *row, episode.since, 0, one.detail, one.fix))
        after[row] = episode
    for row, prev in before.items():
        if row in now_failing:
            continue
        if not was_read.issuperset(prev.sources):
            after[row] = prev
            continue
        if prev.told is None:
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
    reminder sets `reminded` to its number, a cleared line ends the episode. A row
    already told keeps its time. With
    `undelivered`, each is marked so (the send was given up on)."""
    after = dict(episodes)
    for line in owed:
        episode = after.get(line.row)
        if episode is None:
            continue
        if line.section == "cleared":
            del after[line.row]
        elif line.section == "new":
            after[line.row] = replace(episode, told=episode.told or iso(now),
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
    return Failing(*DOCTOR_ROW, f"{what}: {last}" if last else what, DOCTOR_FIX, sources=())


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
        return [], Failing(*DOCTOR_ROW, f"it did not start: {exc}", DOCTOR_FIX, sources=())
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
    the row `services <id> last run` with the verdict's reason and fix. The pass's own
    timer, `services/alerts`, is left out: its failed run is `PASS_ROW`, told on sight."""
    return [Failing(MODULE, f"{view.row.id}{LAST_RUN}", view.verdict.reason,
                    view.verdict.fix, sources=_view_sources(view.row))
            for view in views if view.verdict.cause == "last-run"
            and not _is_pass(view.row)]


def _view_sources(row) -> tuple[str, ...]:
    """A view's sources: the supervisor, and the store for a user's or adopted row."""
    if isinstance(row, rows.ModuleRow):
        return (SUPERVISOR_SOURCE,)
    return (STORE_SOURCE, SUPERVISOR_SOURCE)


def _is_pass(row) -> bool:
    """True for the module row of the pass's own timer."""
    return isinstance(row, rows.ModuleRow) and (row.module, row.name) == (MODULE, TIMER)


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
    return Failing(*PASS_ROW, what, f"moxi services show {MODULE}/{TIMER}", on_sight=True,
                   sources=())


def failing_set(doctor: Iterable[Mapping], doctor_failed: Failing | None,
                views: Iterable, last_pass: Sequence[Mapping]) -> list[Failing]:
    """Every row failing in this pass, once each by `(module, name)`, in row order."""
    found: dict[tuple[str, str], Failing] = {}
    extra = [one for one in (doctor_failed, pass_failed(last_pass)) if one is not None]
    for one in [*failing_rows(doctor), *failing_views(views), *extra]:
        found.setdefault(one.row, one)
    return [found[row] for row in sorted(found)]


# -- the message, the key and the tell ------------------------------------------------------

def _owed_dict(line: Owed) -> dict:
    return {"section": line.section, "module": line.module, "name": line.name,
            "since": line.since, "due": line.due, "detail": line.detail, "fix": line.fix}


def _owed_of(entry: Mapping) -> Owed:
    fix = entry.get("fix")
    return Owed(str(entry["section"]), str(entry["module"]), str(entry["name"]),
                str(entry["since"]), int(entry.get("due", 0)), str(entry.get("detail", "")),
                None if fix is None else str(fix))


@dataclass(frozen=True)
class Alert:
    """One message as the record keeps it, by its digest: its try number `n`, its host,
    its lines, its text and heads-up subject, when it was first tried, and whether it was
    given up on (`undelivered`)."""

    digest: str
    n: int
    host: str
    lines: tuple[Owed, ...]
    text: str
    heads_up: str
    first_at: str
    undelivered: bool = False

    @property
    def key(self) -> tuple[str, str, str, str]:
        """The teller key of its current try."""
        return alert_key(self.host, self.digest, self.n)

    @staticmethod
    def reads(entry: Mapping) -> bool:
        """True when a record's entry reads as an alert."""
        try:
            Alert.of("x", entry)
        except (KeyError, TypeError, ValueError):
            return False
        return True

    @staticmethod
    def of(digest: str, entry: Mapping) -> Alert:
        """The alert a record's entry holds."""
        epoch(str(entry["first_at"]))
        return Alert(digest, int(entry["n"]), str(entry["host"]),
                     tuple(_owed_of(one) for one in entry["lines"]), str(entry["text"]),
                     str(entry["heads_up"]), str(entry["first_at"]),
                     undelivered=entry.get("undelivered") is True)

    def as_dict(self) -> dict:
        """The fields, as the record's `alerts` table holds them."""
        return {"n": self.n, "host": self.host,
                "lines": [_owed_dict(one) for one in self.lines], "text": self.text,
                "heads_up": self.heads_up, "first_at": self.first_at,
                "undelivered": self.undelivered}


def digest(owed: Iterable[Owed]) -> str:
    """The hash of the owed lines' sorted entries: the same lines give the same digest,
    and each reminder's number changes it."""
    entries = sorted(line.entry for line in owed)
    return hashlib.sha256(json.dumps(entries).encode("utf-8")).hexdigest()[:16]


def alert_key(host: str, found_digest: str, n: int) -> tuple[str, str, str, str]:
    """An alert's teller key: `("doctor", <host>, <digest>, "try-<n>")`."""
    return (KEY_HEAD, host, found_digest, f"try-{n}")


def _row_line(line: Owed) -> str:
    if line.section == "cleared":
        return f"{line.module}  {line.name}: clear again"
    fix = f"  fix: {line.fix}" if line.fix else ""
    return f"{line.module}  {line.name}: {line.detail}{fix}"


def message(owed: Sequence[Owed], host: str) -> str:
    """The message for a pass's owed lines: a first line naming the machine, then each
    section with at most `SECTION_CAP` rows and a count of the rest."""
    out = [f"doctor on {host}: {len(owed)} row{'s' if len(owed) != 1 else ''}"]
    for section in SECTIONS:
        lines = [line for line in owed if line.section == section]
        if not lines:
            continue
        out.append(SECTION_TITLES[section])
        out.extend(f"  {_row_line(line)}" for line in lines[:SECTION_CAP])
        if len(lines) > SECTION_CAP:
            out.append(f"  and {len(lines) - SECTION_CAP} more; moxi doctor shows them")
    return "\n".join(out)


def heads_up(owed: Sequence[Owed], host: str) -> str:
    """The heads-up subject: `doctor on <host>: <n> rows`."""
    return message(owed, host).splitlines()[0]


def ended_undelivered(told) -> bool:
    """True when a key's record reads `incomplete` or `nobody` with no send `unknown`:
    its alert is owed again under the next try."""
    if told is None or told.state not in ("incomplete", "nobody"):
        return False
    return not any(send.state == "unknown" for send in told.sends)


def took(told) -> bool:
    """True when a key's send counts as told for its lines: `sent` or `trying` (the
    teller still owns the try), or a send that may have posted (`unknown`), which is
    never sent again."""
    if told is None:
        return False
    return told.state in ("sent", "trying") or any(
        send.state == "unknown" for send in told.sends)


def comms_api():
    """comms' API with the teller's heads-up (interface 6), or None without it."""
    from moxi import modules

    found = modules.load("comms", interface=COMMS_INTERFACE)
    api = found.api if found.ok else None
    if api is None or not all(callable(getattr(api, name, None)) for name in
                              ("queue_owner", "retry_told", "ring_chat", "tell",
                               "told_records")):
        return None
    return api


#: `run`'s default for `comms`: load comms' API.
LOAD = object()
#: The fix when comms has no queue owner.
OWNER_FIX = "moxi config set comms policy.queue_owner NAME"


@dataclass(frozen=True)
class Owner:
    """comms' queue owner as a pass reads it: its name, or empty with why and the fix."""

    name: str
    why: str = ""
    fix: str = OWNER_FIX


def queue_owner(comms) -> Owner:
    """comms' queue owner. None set, comms absent, or a config that doesn't read is no
    owner, with why: the pass prints its message and keeps its record."""
    if comms is None:
        return Owner("", "comms is not available", "moxi install comms")
    try:
        name = str(comms.queue_owner() or "")
    except moxi.config.ConfigError as exc:
        return Owner("", f"comms' config can't be read: {exc.problem}", exc.fix)
    except (OSError, LookupError, ValueError) as exc:
        return Owner("", f"comms' queue owner can't be read: {exc}")
    return Owner(name) if name else Owner("", "no queue owner is set")


class AlertsBusy(Exception):
    """Another alert pass holds the lock."""

    def __init__(self, holder: int | None):
        who = f"pid {holder}" if holder else "another process"
        super().__init__(f"another pass is running ({who})")
        self.holder = holder


@dataclass
class Passed:
    """What a pass did: the rows failing, the lines owed, each alert it told (or would
    tell) with the teller's record of it, and what it said."""

    failing: list[Failing]
    owed: list[Owed]
    told: list[tuple[Alert, object]] = field(default_factory=list)
    said: list[str] = field(default_factory=list)
    record: Record | None = None


def _last_told(comms, key) -> object | None:
    try:
        found = comms.told_records(SENDER, key=key)
    except OSError:
        return None
    return found[-1] if found else None


def _tell(comms, alert: Alert, owner: str, *, dry_run: bool, say,
          no_owner: str = "no queue owner is set") -> object | None:
    """Tell `alert` under its key; the record, or None when no send was made."""
    if comms is None or not owner:
        why = "comms is not available" if comms is None else no_owner
        say(f"would tell the queue owner, but {why}:\n{alert.text}")
        return None
    try:
        return comms.tell(MODULE, SENDER, key=alert.key, to=(owner,), text=alert.text,
                          heads_up=alert.heads_up, dry_run=dry_run)
    except (OSError, ValueError, files.LockTimeout) as exc:
        say(f"the alert was not told: {exc}")
        return SimpleNamespace(state="raised", sends=(), why=str(exc), key=alert.key)


def _write_undelivered(alerts: Iterable[Alert], *, record_fn) -> None:
    given_up = sorted((one for one in alerts if one.undelivered), key=lambda a: a.first_at)
    if not given_up:
        return
    first = given_up[0]
    rows = sorted({f"{line.module} {line.name}" for one in given_up for line in one.lines})
    record_fn(MODULE, f"a doctor alert on {first.host} first tried at "
                      f"{times.moment(first.first_at)} reached no one after "
                      f"{MAX_TRIES} tries: {', '.join(rows)}",
              key=UNDELIVERED_KEY, fix=f"moxi services alerts --dry-run, then moxi "
                                      f"doctor --clear {MODULE} \"{UNDELIVERED_KEY}\"")


def send(record: Record, owed: Sequence[Owed], episodes, *, now: float, host: str,
         comms, dry_run: bool, say, record_fn=None, clear_fn=None, owner: str | None = None,
         no_owner: str = "no queue owner is set"
         ) -> tuple[dict, dict, list[tuple[Alert, object]]]:
    """Tell this pass's owed lines, and again each kept alert whose key ended
    undelivered, under the next try's key up to `MAX_TRIES`; past it, its lines are marked
    told and undelivered and the doctor record `alerts undelivered` is written, cleared
    once a later key reaches the owner. A key the teller already holds is not told again.
    Returns the episodes with what was told marked, the alerts table, and each alert told
    with the teller's record."""
    record_fn = record_fn or moxi.doctor.record
    clear_fn = clear_fn or moxi.doctor.clear
    if owner is None:
        found = queue_owner(comms)
        owner, no_owner = found.name, found.why
    kept = {d: Alert.of(d, entry) for d, entry in record.alerts.items()
            if now - epoch(str(entry["first_at"])) <= KEEP_S}
    this = digest(owed) if owed else None
    if this is not None and this not in kept:
        kept[this] = Alert(this, 1, host, tuple(owed), message(owed, host),
                           heads_up(owed, host), iso(now))
    told_now: list[tuple[Alert, object]] = []
    given_up = []
    for found_digest in sorted(kept):
        alert = kept[found_digest]
        if alert.undelivered:
            continue
        last = _last_told(comms, alert.key) if comms is not None else None
        if last is not None and not ended_undelivered(last):
            if took(last) and found_digest == this:
                episodes = mark_told(episodes, alert.lines, now=now)
            continue
        if last is None and found_digest != this:
            continue
        if last is not None:
            if alert.n >= MAX_TRIES:
                kept[found_digest] = replace(alert, undelivered=True)
                given_up.append(kept[found_digest])
                episodes = mark_told(episodes, alert.lines, now=now, undelivered=True)
                continue
            alert = kept[found_digest] = replace(alert, n=alert.n + 1)
        told = _tell(comms, alert, owner, dry_run=dry_run, say=say, no_owner=no_owner)
        for text in (told.lines() if callable(getattr(told, "lines", None)) else ()):
            say(text)
        told_now.append((alert, told))
        if told is None or took(told):
            episodes = mark_told(episodes, alert.lines, now=now)
    if not dry_run:
        _write_undelivered(given_up, record_fn=record_fn)
        if any(awake.reached(told, owner) for _, told in told_now):
            clear_fn(MODULE, UNDELIVERED_KEY)
    return episodes, {d: kept[d].as_dict() for d in sorted(kept)}, told_now


class Listed(list):
    """The rows a pass lists, with `store_unread`: why services' store wasn't read, None
    when it was. A plain list is a listing whose store was read."""

    store_unread: str | None = None


def _all_rows() -> Listed:
    """Every row services lists: the user's (but one hidden by a services unit's name),
    then every installed module's, services' own included. A store that can't be read
    lists no user row and says why in `store_unread`."""
    found = Listed()
    own = rows.own_units()
    try:
        found += [r for r in store.read_rows() if r.name not in own]
    except ServicesError as exc:
        found.store_unread = exc.reason
    found += rows.module_rows()[0]
    return found


def supervisor_answered(reading) -> bool:
    """Whether a pass's supervisor read answered: it was not cut off (`Reading.unread`),
    and it gave at least one unit a state other than `unknown`, or had none to read. A
    failed read gives every unit it covers `unknown`."""
    if reading.unread is not None:
        return False
    states = list(reading.states.values())
    return not states or any(st is not None and st.state != "unknown" for st in states)


def read_sources(doctor_failed: Failing | None, reading, listed_rows) -> frozenset[str]:
    """The sources a pass read: the doctor's when its child gave rows, the supervisor's
    when its read answered (`supervisor_answered`), the store's when `listed_rows`
    doesn't say it went unread."""
    found = {DOCTOR_SOURCE: doctor_failed is None,
             SUPERVISOR_SOURCE: supervisor_answered(reading),
             STORE_SOURCE: getattr(listed_rows, "store_unread", None) is None}
    return frozenset(source for source, ok in found.items() if ok)


def run(*, dry_run: bool = False, now: float | None = None,
        env: Mapping[str, str] | None = None, say: Callable[[str], None] = print,
        comms=LOAD, doctor: Callable[[], tuple[list[dict], Failing | None]] = doctor_rows,
        listed: Callable[[], list] = _all_rows, host: str | None = None,
        identity: Callable[[], str] = awake.connector_identity,
        sleep: Callable[[float], None] = time.sleep) -> Passed:
    """One pass under the lock. A dry run says what it would tell and changes neither the
    record nor the doctor records; it sends nothing, copies nothing and rings nothing.
    Raises `AlertsBusy` when another pass holds the lock. `comms` stands in for comms' API
    (None: comms is absent; by default it is loaded here); `identity` gives the connector
    identity a copy goes to, and `sleep` waits out a short `too-soon` ring."""
    try:
        with files.lock(lock_path(env), timeout_s=0):
            return _pass(dry_run=dry_run, now=now, env=env, say=say,
                         comms=comms_api() if comms is LOAD else comms, doctor=doctor,
                         listed=listed, host=host or platform.node() or "this machine",
                         identity=identity, sleep=sleep)
    except files.LockTimeout as exc:
        raise AlertsBusy(exc.holder) from None


def _write_nobody(found: Sequence[awake.Reader], *, record_fn) -> None:
    if not found:
        return
    first = min(found, key=lambda reader: reader.first_at)
    record_fn(MODULE, f"a doctor alert on {first.key[1]} first tried at "
                      f"{times.moment(first.first_at)} reached no one in a day: "
                      f"{first.why}",
              key=UNDELIVERED_KEY, fix=f"moxi services alerts --dry-run, then moxi "
                                      f"doctor --clear {MODULE} \"{UNDELIVERED_KEY}\"")


def _awake(record: Record, table: Mapping[str, dict], told, *, comms, owner: str,
           now: float, dry_run: bool, say, identity, sleep) -> awake.Applied:
    """Step 8: the awake rule over every alert key not final, and the doctor record of a
    key whose reader ends `nobody`."""
    if comms is None or not owner:
        return awake.Applied(dict(record.readers), record.ring, [])
    texts = {digest: str(entry.get("text", "")) for digest, entry in record.alerts.items()}
    texts.update({digest: str(entry.get("text", "")) for digest, entry in table.items()})
    applied = awake.apply(comms, owner, readers=record.readers,
                          told_now=[(alert.key, found) for alert, found in told],
                          texts=texts, head=(KEY_HEAD,), now=now, dry_run=dry_run,
                          say=say, identity=identity, sleep=sleep, last_ring=record.ring)
    if not dry_run:
        _write_nobody(applied.nobody, record_fn=moxi.doctor.record)
    return applied


def _pass(*, dry_run, now, env, say, comms, doctor, listed, host, identity,
          sleep) -> Passed:
    if comms is not None and not dry_run:
        try:
            comms.retry_told(MODULE, prefix=(KEY_HEAD,))
        except (OSError, files.LockTimeout) as exc:
            say(f"comms' record of earlier alerts could not be read: {exc}")
    last_pass = moxi.units.last_runs(MODULE, TIMER)
    found_rows, doctor_failed = doctor()
    listed_rows = listed()
    reading = verdict.read(listed_rows)
    views = verdict.views(listed_rows, reading=reading)
    if not dry_run:
        acts.settle_seen(views)
    now = time.time() if now is None else float(now)
    try:
        record = read_record(env)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        say(f"{path(env)} doesn't read ({exc}); its counts start again")
        record = Record()
    gap = gap_s(record, now)
    silent = record.silent
    if reading.unread is None:
        timers = silence.timers(views)
        silent = silence.count(record.silent, timers, gap_s=gap)
        if not dry_run:
            silence.write_records(record.silent, silent, timers)
    failing = failing_set(found_rows, doctor_failed, views, last_pass)
    episodes, owed = fold(record.episodes, failing, now=now, gap_s=gap,
                          read=read_sources(doctor_failed, reading, listed_rows))
    found = queue_owner(comms)
    owner = found.name
    episodes, table, told = send(record, owed, episodes, now=now, host=host, comms=comms,
                                 dry_run=dry_run, say=say, owner=owner, no_owner=found.why)
    applied = _awake(record, table, told, comms=comms, owner=owner, now=now,
                     dry_run=dry_run, say=say, identity=identity, sleep=sleep)
    after = Record(at=iso(now), episodes=episodes, silent=silent, alerts=table,
                   readers=applied.readers, ring=applied.ring)
    if not dry_run:
        write_record(after, env)
    return Passed(failing, owed, told, record=after)


def _told_state(told) -> str:
    if told is None:
        return "printed"
    return str(getattr(told, "state", "unknown"))


def recent_readers(record: Record, now: float) -> list[awake.Reader]:
    """The record's readers whose key was first tried in the last `awake.OWED_S`."""
    return [record.readers[key] for key in sorted(record.readers)
            if now - epoch(record.readers[key].first_at) <= awake.OWED_S]


def as_json(passed: Passed, *, dry_run: bool, now: float) -> dict:
    """A pass's result as `--json` prints it: the rows failing, the lines owed, each
    alert told with its key and state, each alert key of the last day with its reader,
    and the last ring."""
    record = passed.record or Record()
    return {
        "dry_run": dry_run,
        "failing": [{"module": one.module, "name": one.name, "detail": one.detail,
                     "fix": one.fix} for one in passed.failing],
        "owed": [_owed_dict(line) for line in passed.owed],
        "told": [{"key": list(alert.key), "state": _told_state(told)}
                 for alert, told in passed.told],
        "readers": [reader.as_dict() for reader in recent_readers(record, now)],
        "ring": None if record.ring is None else record.ring.as_dict(),
    }


def pass_lines(passed: Passed, *, now: float) -> list[str]:
    """A pass's result as a person reads it."""
    found = [f"failing: {one.module} {one.name}: {one.detail}" for one in passed.failing]
    if not passed.failing:
        found.append("no row is failing")
    found += [f"told {' '.join(alert.key)}: {_told_state(told)}"
              for alert, told in passed.told]
    record = passed.record or Record()
    for reader in recent_readers(record, now):
        why = f" ({reader.why})" if reader.why else ""
        found.append(f"{' '.join(reader.key)}: read by {reader.reader}{why}")
    return found


def run_and_print(*, dry_run: bool, json_out: bool, prog: str, out=None) -> int:
    """One pass by hand or by the timer, printing its lines (or its JSON with
    `json_out`, its running lines then going to stderr). A busy lock prints "another
    pass is running" and exits 0, having told nothing."""
    out = sys.stdout if out is None else out

    def say(text: str) -> None:
        print(text, file=sys.stderr if json_out else out, flush=True)

    now = time.time()
    try:
        passed = run(dry_run=dry_run, now=now, say=say)
    except AlertsBusy as exc:
        if json_out:
            print(json.dumps({"busy": True, "holder": exc.holder}), file=out)
        else:
            print(f"{prog}: {exc}", file=out, flush=True)
        return 0
    if json_out:
        print(json.dumps(as_json(passed, dry_run=dry_run, now=now), indent=2), file=out)
    else:
        for text in pass_lines(passed, now=now):
            print(text, file=out)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-services-alerts`: one alert pass, as the timer runs it."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="moxi-services-alerts",
        description="Run one alert pass: tell the queue owner of doctor rows and timer "
                    "runs that start failing, remind daily, and say when they clear.")
    parser.add_argument("--dry-run", action="store_true",
                        help="print what would be told; change, send and ring nothing")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)
    return run_and_print(dry_run=args.dry_run, json_out=args.json,
                         prog="moxi-services-alerts")


__all__ = [
    "Alert",
    "AlertsBusy",
    "COMMS_INTERFACE",
    "CONFIRM_GAP_S",
    "DOCTOR_FIX",
    "DOCTOR_ROW",
    "DOCTOR_SOURCE",
    "DOCTOR_TIMEOUT_S",
    "Episode",
    "Failing",
    "KEEP_S",
    "KEY_HEAD",
    "LAST_RUN",
    "Listed",
    "LOAD",
    "MAX_TRIES",
    "OWNER_FIX",
    "Owed",
    "Owner",
    "PASS_ROW",
    "Passed",
    "REMIND_S",
    "Record",
    "SECTIONS",
    "SECTION_CAP",
    "SECTION_TITLES",
    "SENDER",
    "SOURCES",
    "STORE_SOURCE",
    "SUPERVISOR_SOURCE",
    "TIMER",
    "UNDELIVERED_KEY",
    "alert_key",
    "as_json",
    "comms_api",
    "digest",
    "doctor_argv",
    "doctor_rows",
    "due",
    "ended_undelivered",
    "epoch",
    "failing_rows",
    "failing_set",
    "failing_views",
    "fold",
    "gap_s",
    "heads_up",
    "interpreter",
    "iso",
    "lock_path",
    "main",
    "mark_told",
    "message",
    "pass_failed",
    "pass_lines",
    "path",
    "queue_owner",
    "read_record",
    "read_sources",
    "recent_readers",
    "run",
    "run_and_print",
    "send",
    "sources_of",
    "supervisor_answered",
    "took",
    "write_record",
]
