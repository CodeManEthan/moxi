"""The answers a kept row of the board was made from, recorded while it is made.

**Recording.** Inside `recording()` every answer the code asks is put on the block's
list (`Recorder`), each `(kind, key, value)` once, the first answer kept, so a file
appended during the making reads as changed at the next look. What reaches a list:

- every file opened for reading, by its absolute path, with its size and `mtime_ns`
  taken before it is opened, or None for a file that is not there (`FILE`); every folder
  listed (`os.listdir`, `os.scandir`), with its names sorted (`DIR`). One audit hook,
  set once in the process (`_watch`), records them, in whichever thread the block's
  context runs, so no reader has to;
- a folder looked for with no read (`is_dir`);
- what is read once and kept for several rows (`needs`' reads in a `reading()` block, a
  module's show): the list of its own making is kept beside it and handed to every
  block that is given it (`hand`);
- each answer that touches no file: a project's home or root by the projects list
  (`HOME`, `ROOT`), whether another round is closed (`CLOSED`), what git answered
  (`GIT`), a module's settings (`MODULE`) and which timers a key switches (`TIMERS`);
- what the gather hands a row: its open builds as they were read (`BUILDS`), its
  operator's items (`ITEMS`), what the listing gives it (`LISTED`), the board's
  columns (`COLUMNS`) and each build's workers it asked for (`WORKERS`).

A block inside another hands its list to the outer one as it ends. Outside any block
nothing is recorded and every call here costs one context look.

**Asking again.** `Asked` answers each kind as it stands now, each key once in one
gather: a row is kept while every answer of its list is the same (`Asked.holds`). Git,
the modules' settings and the timers are asked again only on a git pass, since nothing
written says they changed.

This module imports nothing of the package at its top, since the readers it records
for import it.
"""

from __future__ import annotations

import contextlib
import contextvars
import os
import sys
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

#: A file opened or looked for: its absolute path, `(size, mtime_ns)` or None.
FILE = "file"
#: A folder listed: its absolute path, its names sorted, or None.
DIR = "dir"
#: A folder looked for: its path, whether it is a folder.
IS_DIR = "is_dir"
#: A project's home: its key as asked, `(rounds_dir, lead)` or the failure's words.
HOME = "home"
#: A project's root: its key as asked, `(key, root)` or the failure's words.
ROOT = "root"
#: Whether a round is closed: its name folded to one case, a bool.
CLOSED = "closed"
#: What git answered: `(root, args, stdin)`, `(code, out)`.
GIT = "git"
#: A module's settings as `moxi config <module> show --json` printed them.
MODULE = "module"
#: The timers a key switches: `(module, key)`, the list.
TIMERS = "timers"
#: The round's open builds as the gather read them: by stage, each one's data.
BUILDS = "builds"
#: The round's operator's items as what waits gives them.
ITEMS = "items"
#: The round's counts, stalls and holds as the listing gives them.
LISTED = "listed"
#: The board's columns.
COLUMNS = "columns"
#: A build's workers and where it was started: `(round, build)`.
WORKERS = "workers"

#: The kinds asked again only on a git pass.
GIT_KINDS = frozenset({GIT, MODULE, TIMERS})
#: The kinds the gather hands a row after every row is made.
HANDED_KINDS = frozenset({ITEMS, LISTED, COLUMNS, WORKERS})

Answer = tuple[str, Any, Any]


class Recorder:
    """One block's list of answers, each `(kind, key)` once, the first answer kept.
    Threads the block's context was copied into add to it, so it is guarded."""

    def __init__(self) -> None:
        self.found: dict[tuple[str, Any], Any] = {}
        self.lock = threading.Lock()

    def add(self, kind: str, key: Any, value: Any) -> None:
        with self.lock:
            self.found.setdefault((kind, key), value)

    def extend(self, answers: Iterable[Answer]) -> None:
        with self.lock:
            for kind, key, value in answers:
                self.found.setdefault((kind, key), value)

    def answers(self) -> tuple[Answer, ...]:
        with self.lock:
            return tuple((kind, key, value) for (kind, key), value in self.found.items())


_CURRENT: contextvars.ContextVar[Recorder | None] = contextvars.ContextVar(
    "moxi_rounds_kept_rows", default=None)


def current() -> Recorder | None:
    """The innermost block's recorder here, or None outside any block."""
    return _CURRENT.get()


def record(kind: str, key: Any, value: Any) -> None:
    """Put one answer on the innermost block's list; nothing outside a block."""
    found = _CURRENT.get()
    if found is not None:
        found.add(kind, key, value)


def hand(answers: Iterable[Answer]) -> None:
    """Put the answers of something kept on the innermost block's list, as it is given
    to the code there."""
    found = _CURRENT.get()
    if found is not None:
        found.extend(answers)


@contextlib.contextmanager
def recording() -> Iterator[Recorder]:
    """Record every answer asked inside the block; its list goes to the outer block's
    too as it ends, also by an exception."""
    _watch()
    outer = _CURRENT.get()
    made = Recorder()
    token = _CURRENT.set(made)
    try:
        yield made
    finally:
        _CURRENT.reset(token)
        if outer is not None:
            outer.extend(made.answers())


def recorded(make: Callable[[], Any]) -> tuple[Any, tuple[Answer, ...]]:
    """What `make()` gives, with the answers its making used. Raises what it raises,
    and its answers still reach the outer block."""
    with recording() as made:
        value = make()
    return value, made.answers()


def stat(path: str | os.PathLike) -> tuple[int, int] | None:
    """The file's `(size, mtime_ns)`, or None when it can't be stat'ed."""
    try:
        found = os.stat(path)
    except OSError:
        return None
    return (found.st_size, found.st_mtime_ns)


def listed(path: str | os.PathLike) -> tuple[str, ...] | None:
    """The folder's names sorted, or None when it can't be listed."""
    try:
        return tuple(sorted(os.listdir(path)))
    except OSError:
        return None


def is_dir(path: str | os.PathLike) -> bool:
    """Whether `path` is a folder, recorded."""
    found = os.path.isdir(path)
    record(IS_DIR, os.path.abspath(path), found)
    return found


def file(path: str | os.PathLike) -> None:
    """Record the file `path` as it stands now, read or looked for."""
    if _CURRENT.get() is not None:
        record(FILE, os.path.abspath(path), stat(path))


# -- the audit hook ----------------------------------------------------------------------

#: The ends of files the interpreter opens to run code, which no row reads.
_CODE = (".py", ".pyc", ".pyd", ".so", ".pth", ".dll", ".dylib", ".zip")
_WRITES = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
_inside = threading.local()
_watching = False
_watch_lock = threading.Lock()


def _watch() -> None:
    """Set the audit hook, once in the process."""
    global _watching
    if _watching:
        return
    with _watch_lock:
        if not _watching:
            sys.addaudithook(_audit)
            _watching = True


def _path(given: Any) -> str | None:
    if isinstance(given, (str, bytes, os.PathLike)):
        try:
            return os.path.abspath(os.fsdecode(given))
        except (TypeError, ValueError):
            return None
    return None


def _audit(event: str, args: tuple) -> None:
    if event not in ("open", "os.listdir", "os.scandir"):
        return
    found = _CURRENT.get()
    if found is None or getattr(_inside, "busy", False):
        return
    _inside.busy = True
    try:
        if event == "open":
            given, mode, flags = (*args, None, None, None)[:3]
            path = _path(given)
            if path is None or path.endswith(_CODE):
                return
            if isinstance(mode, str) and any(one in mode for one in "wax+"):
                return
            if mode is None and isinstance(flags, int) and flags & _WRITES:
                return
            found.add(FILE, path, stat(path))
        else:
            path = _path(args[0] if args else None)
            if path is not None:
                found.add(DIR, path, listed(path))
    finally:
        _inside.busy = False


# -- asking again ------------------------------------------------------------------------

class Asked:
    """Each kind of answer as it stands now, each key asked once: the files, folders,
    homes and roots, closed rounds (`on_closed`), the open builds the gather read
    (`builds`, by round and stage) and, on a git pass (`git_pass`), git, the modules'
    settings and the timers. The handed kinds are set with `hand_over` once the gather
    has them."""

    def __init__(self, *, settings: Any, on_closed: Callable[[str], bool],
                 builds: Mapping[str, Mapping[str, Any]], git_pass: bool) -> None:
        self.settings = settings
        self.on_closed = on_closed
        self.builds = builds
        self.git_pass = git_pass
        self.memo: dict[tuple[str, Any], Any] = {}
        self.lock = threading.Lock()
        self.items: Callable[[str], Any] | None = None
        self.listed: Callable[[str], Any] | None = None
        self.columns: Any = None
        self.known: Any = None

    def hand_over(self, *, items: Callable[[str], Any], listed: Callable[[str], Any],
                  columns: Any, known: Any) -> None:
        self.items, self.listed, self.columns, self.known = items, listed, columns, known

    def holds(self, answers: Iterable[Answer], *, handed: bool = False) -> bool:
        """Whether every answer of `answers` is as it was: of the handed kinds only
        with `handed`, of the git kinds only on a git pass."""
        for kind, key, value in answers:
            if kind in HANDED_KINDS and not handed:
                continue
            if kind in GIT_KINDS and not self.git_pass:
                continue
            if self.now(kind, key) != value:
                return False
        return True

    def now(self, kind: str, key: Any) -> Any:
        """The answer of `kind` for `key` as it stands now."""
        if kind == CLOSED:
            return bool(self.on_closed(key))
        if kind == BUILDS:
            return builds_data(self.builds.get(key, {}))
        if kind == ITEMS:
            return self.items(key)
        if kind == LISTED:
            return frozen(self.listed(key))
        if kind == COLUMNS:
            return frozen(self.columns)
        if kind == WORKERS:
            name, build = key
            return (self.known.of(name, build), self.known.started_in(name, build))
        with self.lock:
            if (kind, key) in self.memo:
                return self.memo[(kind, key)]
        found = self._ask(kind, key)
        with self.lock:
            return self.memo.setdefault((kind, key), found)

    def _ask(self, kind: str, key: Any) -> Any:
        if kind == FILE:
            return stat(key)
        if kind == DIR:
            return listed(key)
        if kind == IS_DIR:
            return os.path.isdir(key)
        if kind == HOME:
            return home_answer(key, self.settings)
        if kind == ROOT:
            return root_answer(key)
        if kind == GIT:
            return git_answer(*key)
        if kind == MODULE:
            from . import switches

            return switches._show_module(key)
        if kind == TIMERS:
            from . import switches

            return switches.fenced_timers(*key)
        return object()  # a kind this module doesn't know never holds


def builds_data(by_stage: Mapping[str, Any]) -> tuple:
    """A round's open builds as a row is handed them, by stage, comparable."""
    return tuple(sorted((stage, _frozen(one.data())) for stage, one in by_stage.items()))


def frozen(value: Any) -> Any:
    """`value` with its mappings and lists made tuples, so two can be compared."""
    return _frozen(value)


def _frozen(value: Any) -> Any:
    if isinstance(value, Mapping):
        return tuple(sorted((str(key), _frozen(one)) for key, one in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_frozen(one) for one in value)
    return value


def home_answer(project: str, settings: Any) -> Any:
    """The project's home as `HOME` records it: `(rounds_dir, lead)`, or the failure's
    class and words."""
    from . import folders
    from .errors import RoundsError

    try:
        found = folders.home(project, settings)
    except RoundsError as exc:
        return (type(exc).__name__, str(exc))
    return (str(found.rounds_dir), found.lead)


def root_answer(project: str) -> Any:
    """The project's root as `ROOT` records it: `(key, root)`, or the failure's class and
    words."""
    from . import folders
    from .errors import RoundsError

    try:
        key, root = folders.root(project)
    except RoundsError as exc:
        return (type(exc).__name__, str(exc))
    return (key, str(root))


def git_answer(root: str, args: tuple[str, ...], stdin: Any) -> Any:
    """What git answers now, as `GIT` records it."""
    from . import gitreads

    found = gitreads.Git(root).answer(*args, stdin_data=stdin)
    return (found.code, found.out)


# -- a kept row --------------------------------------------------------------------------

@dataclass(frozen=True)
class Row:
    """One open round's row as the board keeps it, with no log or fold of it: the
    answers its making used; its `value` as the board shows it (`board.round_value`);
    its flow's `steps`, for the board's columns; its history cut to what the workers
    read (`claims`, `workers.READS`); its strip entries (`acts`,
    `board.strip_entries`); its `work` (`session_work.of_part`); what was read of its
    open builds (`seen`); what the name read needs of it (`facts`, `by_name.facts`)."""

    name: str
    answers: tuple[Answer, ...]
    value: Mapping
    steps: tuple
    claims: tuple
    acts: tuple
    work: Any
    seen: Mapping
    facts: Any = None


class Workers:
    """`known`'s answers, each recorded as the row asks it (`WORKERS`)."""

    def __init__(self, known: Any) -> None:
        self.known = known

    def _asked(self, name: str, build: str | None) -> None:
        record(WORKERS, (name, build),
               (self.known.of(name, build), self.known.started_in(name, build)))

    def of(self, name: str, build: str | None) -> list[dict]:
        self._asked(name, build)
        return self.known.of(name, build)

    def started_in(self, name: str, build: str | None) -> dict | None:
        self._asked(name, build)
        return self.known.started_in(name, build)


class Made:
    """A round's part made under its own recording, waiting for what the gather hands
    every row (`row`). It holds the round's fold until then."""

    def __init__(self, part: Any, recorder: Recorder, *, work: Any, acts: tuple,
                 facts: Any = None) -> None:
        self.part = part
        self.recorder = recorder
        self.work = work
        self.acts = acts
        self.facts = facts
        self.steps = tuple(part.state.steps)
        from . import workers

        self.claims = tuple(one for one in part.state.history
                            if one.get("type") in workers.READS)

    def draft(self, columns: Any, items: Any, known: Any) -> Mapping:
        """The row's value as the first rows show it before every row is read: drawn
        with the columns and workers of the rows read so far and no counts, stalls or
        holds of the listing, and recorded on no list."""
        from . import board

        token = _CURRENT.set(None)
        try:
            return board.round_value(
                self.part, columns, items, step=board.step_of(self.part), counts={},
                stalls=(), on_hold=(), known=known)
        finally:
            _CURRENT.reset(token)

    def row(self, columns: Any, items: Any, listed: Any, known: Any) -> Row:
        """The row, `board.round_value` made with what the gather hands it, each handed
        answer on its list."""
        from . import board

        counts, stalls, on_hold = listed
        token = _CURRENT.set(self.recorder)
        try:
            record(COLUMNS, None, frozen(columns))
            record(ITEMS, self.part.name, items)
            record(LISTED, self.part.name, frozen(listed))
            value = board.round_value(
                self.part, columns, items, step=board.step_of(self.part), counts=counts,
                stalls=stalls, on_hold=on_hold, known=Workers(known))
        finally:
            _CURRENT.reset(token)
        return Row(self.part.name, self.recorder.answers(), value, self.steps,
                   self.claims, self.acts, self.work, self.part.seen, self.facts)


def make(name: str, part: Callable[[Callable[[str], bool]], Any], *,
         on_closed: Callable[[str], bool], read: Mapping, config_file: str | os.PathLike,
         config_stat: tuple[int, int] | None) -> Made:
    """The round `name`'s row up to what the gather hands it, made under a recording of
    its own: its part as `part(on_closed)` makes it, with `read` the gather's reading
    of its open builds (`BUILDS`), its work, its strip entries and its facts for the name
    read (`by_name.facts`). Each question whether
    another round is closed is recorded (`CLOSED`), and the config file at the stat its
    settings were read at. Raises what making the part raises."""
    from . import board, by_name, session_work

    def asked(other: str) -> bool:
        found = bool(on_closed(other))
        record(CLOSED, str(other).casefold(), found)
        return found

    with recording() as made:
        record(FILE, os.path.abspath(config_file), config_stat)
        record(BUILDS, name, builds_data(read))
        made_part = part(asked)
        work = session_work.of_part(made_part)
        acts = tuple(board.strip_entries(made_part))
        facts = by_name.facts(made_part)
    return Made(made_part, made, work=work, acts=acts, facts=facts)


__all__ = [
    "Answer",
    "Asked",
    "BUILDS",
    "CLOSED",
    "COLUMNS",
    "DIR",
    "FILE",
    "GIT",
    "GIT_KINDS",
    "HANDED_KINDS",
    "HOME",
    "IS_DIR",
    "ITEMS",
    "LISTED",
    "MODULE",
    "Made",
    "ROOT",
    "Recorder",
    "Row",
    "TIMERS",
    "WORKERS",
    "Workers",
    "builds_data",
    "current",
    "file",
    "frozen",
    "git_answer",
    "hand",
    "home_answer",
    "is_dir",
    "listed",
    "make",
    "record",
    "recorded",
    "recording",
    "root_answer",
    "stat",
]
