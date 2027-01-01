"""The write path: the one way a verb changes a round or a project.

`record(where, by=..., event=..., gates=..., act=...)` runs the same steps for every
writing verb:

1. take the lock, then read the round's log, the project's log and the verb's own facts;
2. fold each log to its state;
3. evaluate every gate, and refuse with every unmet one (`Refused`), having written
   nothing;
4. do the verb's act outside the log, when it has one;
5. append the verb's events, close the round when nothing is left for it to wait
   for, call the after-append callbacks, and release the lock;
6. rebuild the generated files under their own render locks.

**The locks.** A round's lock file is `locks/rounds/<project>/<slug>.lock` and a project
log's is `locks/projects/<project>.lock`, both in rounds' state directory and never in a
rounds folder, so a lock file is never backed up or pushed with the logs. The two kinds
are in folders of their own because a project's key may hold dots: whatever the keys are,
no project's lock file is another project's folder of round locks, or inside one. A log
is never its own lock file. A verb on a round takes the round's lock; one that also writes the project's
log (`with_project=True`) takes the project's second, always in that order, so two verbs
can't each hold one and wait for the other. A verb on a project alone takes only the
project's. A lock that is still held after `wait_s` seconds stops the verb with `Locked`,
which names the holder's pid.

**Short and long acts.** An act that is short (freezing a file, adding a worktree) runs
at step 4 with the lock held. A long one (`long_act=True`: a command that may run for
minutes) must not keep every other verb off the round, so the lock is released after
step 3, the act runs with no lock held, and then the lock is taken again, the logs are
read again and the events appended. `event` is given what that second read found, since
other verbs may have written meanwhile; what it appends is a fact about the act (this
ran, with this result), which is true whatever else was written.

**After the append.** A round closes itself, here: once a verb's events are appended
to a round, the log as it then stands is asked whether its close waits for anything,
and when it does not the closing event is appended too (`Written.closed`). That is
asked after every write to a round, so a close that stopped short is made by the next
one. Then the callbacks in `ON_APPEND` (or `on_append`) run, followed by `after_append`,
with the lock still held.
With the module's callbacks, the generated files are rebuilt after the lock is
released; passing `on_append` replaces that render as well as the callbacks. A close,
callback or render that raises does not undo the events, which are on disk by then:
the rest still runs for an ordinary exception, and `Written.failed` names it for the
verb to report. Whatever such a step keeps is rebuilt by the next verb's write.

**Watching.** `with watching() as writes:` collects the `Written` of every write made
inside it, in order. Whatever runs a verb for a person uses it to say what a write did
beyond the verb's own lines: that it closed the round.

**An idea.** A round that is an idea (`state.IDEA`) takes only the writes that belong to
an idea, by event type: `ON_IDEA`. The gate runs with the verb's own gates, before its
act, from the types the verb says it writes (`writes`); a verb with an act that says
nothing of its types is refused there, so no act runs on an idea for a write that would
then be refused. The entries themselves are held to `ON_IDEA` too before they are
appended. A question on an idea is refused with words of its own (`IDEA_QUESTION`),
every other write with the command that gives the go. A verb that opens a round is left
to its own gate, which names the go.

A verb stopped between its act and its append is simply run again, so an act must be safe
to repeat or leave something a rerun finds.
"""

from __future__ import annotations

import contextvars
import dataclasses
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from moxi import files

from . import events as event_types
from . import index, log, paths, state
from .errors import Locked, NoLog, Refused, RoundsError, UnfencedTest, Unmet

#: How long a verb waits for a lock before it refuses, in seconds.
WAIT_S = 30.0

#: The round's log, as the log an `Entry` goes to.
ROUND = "round"
#: The project's log, as the log an `Entry` goes to.
PROJECT = "project"

#: The event types a write may append to a round that is an idea: its notes, a put-off,
#: its go and what the go writes beside it, a ruling and its tags, its lead, its
#: finished line and its drop.
ON_IDEA = frozenset({
    # keep-sorted start
    "finished.line",
    "go.tried",
    "idea.later",
    "idea.noted",
    "idea.taken_in",
    "lead.changed",
    "round.dropped",
    "round.started",
    "ruling.recorded",
    "ruling.tagged",
    # keep-sorted end
})
#: The event type of an idea's go: what a write appends after it is held to no idea's
#: set.
GO = "round.started"
#: The event type of a question, refused on an idea with words of its own.
IDEA_QUESTION = "question.asked"

#: The folder of the locks folder that holds each project's folder of round locks.
ROUND_LOCKS_DIR = "rounds"
#: The folder of the locks folder that holds each project log's lock file.
PROJECT_LOCKS_DIR = "projects"
#: The folder of the locks folder that holds each round's render lock file.
ROUND_RENDER_LOCKS_DIR = "round-renders"
#: The folder of the locks folder that holds each project's render lock file.
PROJECT_RENDER_LOCKS_DIR = "project-renders"


def round_lock(project: str, slug: str, env=None) -> Path:
    """The lock file of the round `<project>/<slug>`, in rounds' state directory."""
    return paths.locks_dir(env) / ROUND_LOCKS_DIR / project / f"{slug}.lock"


def project_lock(project: str, env=None) -> Path:
    """The lock file of the project's log, in rounds' state directory."""
    return paths.locks_dir(env) / PROJECT_LOCKS_DIR / f"{project}.lock"


def round_render_lock(project: str, slug: str, env=None) -> Path:
    """The render lock file of the round `<project>/<slug>`."""
    return paths.locks_dir(env) / ROUND_RENDER_LOCKS_DIR / project / f"{slug}.lock"


def project_render_lock(project: str, env=None) -> Path:
    """The render lock file of the project's generated files."""
    return paths.locks_dir(env) / PROJECT_RENDER_LOCKS_DIR / f"{project}.lock"


@dataclass(frozen=True)
class Where:
    """What a verb writes to: the round `<project>/<slug>`, or with no `slug` the project
    alone. `rounds_dir` is the project's rounds folder."""

    project: str
    rounds_dir: Path
    slug: str | None = None

    @property
    def round_log(self) -> Path | None:
        """The round's log, or None for a project alone."""
        return None if self.slug is None else log.round_log(Path(self.rounds_dir) / self.slug)

    @property
    def project_log(self) -> Path:
        """The project's log."""
        return log.project_log(self.rounds_dir)


@dataclass(frozen=True)
class Entry:
    """One event a verb appends: its type, its fields, and the log it goes to (`ROUND` or
    `PROJECT`). `at` is the event's own time, for an event that holds something counted
    up to it; left out, the write's. An append error raises unless `on_error` handles it.
    An error skips the remaining consecutive entries with that same handler."""

    type: str
    fields: Mapping[str, object]
    log: str = ROUND
    at: str | None = None
    on_error: Callable[[Entry, Exception], None] | None = None


@dataclass(frozen=True)
class View:
    """What a verb read under the lock: each log's events and the state they fold to, and
    `facts`, whatever the verb's own `facts` callable returned (None without one). A
    project alone has no round events; a project with no log yet has no project events."""

    where: Where
    events: list[dict]
    state: state.State
    project_events: list[dict]
    project_state: state.State
    facts: object = None


@dataclass(frozen=True)
class Written:
    """What a write did. `events` are the verb's events appended, in order, as written;
    `result` is what the act returned; `view` is what was read before the append.
    `closed` is the event that closed the round, when this write did. `round_events`
    and `project_events` are each whole log after it, a closing event included.
    `failed` pairs the close, each after-append callback or the render that raised with
    what it raised."""

    where: Where
    view: View
    events: tuple[dict, ...]
    round_events: tuple[dict, ...]
    project_events: tuple[dict, ...]
    result: object = None
    failed: tuple[tuple[Callable, Exception], ...] = ()
    closed: dict | None = None


Gate = Callable[[View], "Unmet | Iterable[Unmet] | None"]

_WATCHED: contextvars.ContextVar[list[Written] | None] = contextvars.ContextVar(
    "moxi_rounds_watched_writes", default=None)


@contextmanager
def watching() -> Iterator[list[Written]]:
    """Collect every write made inside the block: the list given gains each one's
    `Written` as it is made, in order."""
    writes: list[Written] = []
    token = _WATCHED.set(writes)
    try:
        yield writes
    finally:
        _WATCHED.reset(token)


def _render(written: Written, wait_s: float, env) -> None:
    """Write the generated files of the logs the write touched."""
    # Imported here: what renders a log reads it as the verbs do, and they import
    # this module.
    from . import rendering

    rendering.on_append(written, wait_s=wait_s, env=env)


def _close(where: Where, round_events: Sequence[dict], *, by: str,
           at: str | None) -> dict | None:
    """Close the round whose log now holds `round_events`, when its close waits for
    nothing more, and return the closing event; None when the round stays as it is,
    and for a write on a project alone."""
    # Imported here: what says a round's steps reads what the verbs record, and
    # they import this module.
    from . import closing

    from moxi.config import ConfigError

    from . import settings as own

    if where.slug is None:
        return None
    try:
        ratify = own.round_setting(own.load(), where.project, closing.RATIFY)
    except ConfigError:
        # Whether its decisions are to be ruled can't be read, so the round stays
        # open; the next write closes it once the config reads.
        return None
    # One time for the event and for its numbers, whose last stretch ends at it.
    when = log.stamp() if at is None else at
    entry = closing.entry(state.fold(round_events), ratify=str(ratify), at=when)
    if entry is None:
        return None
    return log.append(where.round_log, entry.type, entry.fields, by=by, at=when)


#: The callbacks every write calls inside the lock after its append, in order, each
#: with the `Written`. A module that keeps something derived from the logs adds its
#: function here. The generated files are rebuilt after the lock is released.
ON_APPEND: tuple[Callable[[Written], None], ...] = (index.on_append,)


def record(where: Where, *, by: str,
           event: Callable[[View, object], Entry | Iterable[Entry] | None],
           gates: Sequence[Gate] = (),
           act: Callable[[View], object] | None = None,
           facts: Callable[[Where], object] | None = None,
           long_act: bool = False, with_project: bool = False, opens: bool = False,
           wait_s: float = WAIT_S, at: str | None = None,
           on_append: Sequence[Callable[[Written], None]] | None = None,
           after_append: Callable[[Written], None] | None = None,
           render_wait_s: float | None = None,
           writes: Iterable[str] | None = None,
           env=None) -> Written:
    """Run one verb's write on `where` and return what it wrote.

    - `gates`: each is called with the `View` and returns None when it holds, or the
      `Unmet` (or several) when it does not. All are evaluated; any unmet raises
      `Refused` with every one, before the act and with nothing written.
    - `act`: the verb's work outside the log, called with the `View`. What it returns is
      handed to `event`. If it raises, nothing is appended.
    - `event`: called with the `View` and the act's result; returns the `Entry` or
      entries to append, or None for none. With `long_act` the `View` is the one read
      after the act, and `event` may raise `Refused` to append nothing.
    - `facts`: read under the lock with the logs, for what a verb needs from outside
      them (git, say); the result is `View.facts`. With `long_act` it is read again.
    - `long_act`: the act runs with no lock held (see the module docstring).
    - `with_project`: the verb also writes the project's log, so its lock is taken too.
    - `opens`: the verb makes the round, so a round's log that does not exist reads as
      no events. Without it a missing round's log raises `NoLog`.
    - `wait_s`: how long to wait for each lock before `Locked`.
    - `at`: the events' time, as `log.stamp` writes one; now when left out.
    - `on_append`: the after-append callbacks, in place of `ON_APPEND` and the render.
    - `after_append`: an additional callback, run with the lock still held.
    - `render_wait_s`: how long the generated files wait for their render lock; the
      module's `WAIT_S` when left out, read when this call starts.
    - `writes`: the event types the verb may append, which the gate for a round that is
      an idea reads before the act; None says nothing of them.

    An unreadable log raises `Unreadable` at the read, before any gate.
    """
    if long_act and act is None:
        raise ValueError("a long act needs the act")
    callbacks = ON_APPEND if on_append is None else tuple(on_append)
    if after_append is not None:
        callbacks = (*callbacks, after_append)
    render = on_append is None
    if render_wait_s is None:
        render_wait_s = WAIT_S

    def hold():
        return _hold(where, with_project=with_project, wait_s=wait_s, env=env)

    def append(view: View, result: object) -> Written:
        entries = _entries(event(view, result), where, with_project=with_project)
        if not opens:
            unmet = _on_idea(view, _before_the_go(entries))
            if unmet:
                raise Refused(unmet)
        return _append(view, entries, result, by=by, at=at, callbacks=callbacks)

    def finish(written: Written) -> Written:
        if render:
            try:
                _render(written, render_wait_s, env)
            except UnfencedTest:
                raise
            except Exception as exc:  # the append stands; the next write renders it
                written = dataclasses.replace(
                    written, failed=(*written.failed, (_render, exc)))
        watched = _WATCHED.get()
        if watched is not None:
            watched.append(written)
        return written

    with hold():
        view = _read(where, facts, opens=opens)
        unmet = _unmet(gates, view)
        if not opens:
            unmet += _on_idea(view, writes, has_act=act is not None)
        if unmet:
            raise Refused(unmet)
        if not long_act:
            written = append(view, None if act is None else act(view))
        else:
            written = None
    if written is not None:
        return finish(written)
    result = act(view)
    with hold():
        written = append(_read(where, facts, opens=opens), result)
    return finish(written)


def look(where: Where, *, facts: Callable[[Where], object] | None = None,
         wait_s: float = WAIT_S, env=None) -> View:
    """Read `where` under its lock, as a write's first step reads it, and append
    nothing. A verb whose long act is made of several writes, each taking the lock for
    itself, reads the logs between them with this. Raises `Locked`, `NoLog` and
    `Unreadable` as `record` does."""
    with _hold(where, with_project=False, wait_s=wait_s, env=env):
        return _read(where, facts, opens=False)


# -- the locks ---------------------------------------------------------------------------

@contextmanager
def _hold(where: Where, *, with_project: bool, wait_s: float, env) -> Iterator[None]:
    """Hold the locks a write on `where` needs: the round's, then the project's."""
    with ExitStack() as held:
        if where.slug is not None:
            held.enter_context(_lock(round_lock(where.project, where.slug, env), wait_s))
        if with_project or where.slug is None:
            held.enter_context(_lock(project_lock(where.project, env), wait_s))
        yield


@contextmanager
def _lock(path: Path, wait_s: float) -> Iterator[None]:
    held = files.lock(path, timeout_s=wait_s)
    try:
        held.__enter__()
    except files.LockTimeout as exc:
        raise Locked(path, exc.holder, wait_s) from None
    try:
        yield
    finally:
        held.__exit__(None, None, None)


class _RenderLocked(Locked):
    """A render lock that timed out after the record was already appended."""

    def __init__(self, file: Path, holder: int | None, waited_s: float):
        self.file = Path(file)
        self.holder = holder
        self.waited_s = waited_s
        who = f"pid {holder}" if holder else "another render"
        RoundsError.__init__(
            self,
            f"{self.file} was still locked by {who} after {waited_s:g} seconds, so "
            "the generated files were not rebuilt this time",
            "the next write rebuilds them",
        )


_RENDER_GATES: dict[Path, threading.Lock] = {}
_RENDER_GATES_LOCK = threading.Lock()


@contextmanager
def _render_lock(path: Path, wait_s: float) -> Iterator[None]:
    """Queue this process's threads, then hold the render file lock within one wait."""
    path = Path(path)
    started = time.monotonic()
    deadline = started + wait_s
    with _RENDER_GATES_LOCK:
        gate = _RENDER_GATES.setdefault(path, threading.Lock())
    # a timed acquire can return a little before its timeout on Windows
    while not gate.acquire(timeout=max(0.0, deadline - time.monotonic())):
        if time.monotonic() >= deadline:
            raise _RenderLocked(path, None, wait_s)
    try:
        left_s = max(0.0, deadline - time.monotonic())
        held = files.lock(path, timeout_s=left_s)
        try:
            held.__enter__()
        except files.LockTimeout as exc:
            raise _RenderLocked(path, exc.holder, wait_s) from None
        try:
            yield
        finally:
            held.__exit__(None, None, None)
    finally:
        gate.release()


# -- read, gate, append ------------------------------------------------------------------

def _read(where: Where, facts: Callable[[Where], object] | None, *, opens: bool) -> View:
    if where.slug is None:
        round_events = []
    else:
        try:
            # The verb that opens a round reads whatever is there, and its own gate
            # refuses a folder that holds a log; every other verb reads a round.
            read = log.read if opens else log.read_round
            round_events = read(where.round_log)
        except NoLog:
            if not opens:
                raise
            round_events = []
    try:
        project_events = log.read(where.project_log)
    except NoLog:
        # A project has no log until something is first recorded on it.
        project_events = []
    return View(where=where, events=round_events, state=state.fold(round_events),
                project_events=project_events, project_state=state.fold(project_events),
                facts=None if facts is None else facts(where))


def _unmet(gates: Sequence[Gate], view: View) -> list[Unmet]:
    """Every unmet condition of every gate: no gate is skipped because an earlier one
    failed, so one refusal lists all there is to fix."""
    unmet: list[Unmet] = []
    for gate in gates:
        found = gate(view)
        if found is None:
            continue
        for one in (found,) if isinstance(found, Unmet) else tuple(found):
            if not isinstance(one, Unmet):
                raise TypeError(f"a gate returns Unmet conditions, not {one!r}")
            unmet.append(one)
    return unmet


def _on_idea(view: View, types: Iterable[str] | None, *,
             has_act: bool = False) -> list[Unmet]:
    """Why a write of the event types `types` can't go on the round `view` read, when
    it is an idea; nothing for a round that is none. With `types` None, a write with an
    act is refused, since its act would run before its types are known."""
    if view.state.status != state.IDEA or view.where.slug is None:
        return []
    name = f"{view.where.project}/{view.where.slug}"
    if types is None:
        if not has_act:
            return []
        wanted = {None}
    else:
        wanted = set(types)
    unmet = []
    if IDEA_QUESTION in wanted:
        unmet.append(Unmet(f"{name} is an idea, and a question on it would stand where "
                           "nobody reads it: put it in the idea's next thing to settle, "
                           "or say go first",
                           f"moxi rounds idea {name} --said TEXT --next TEXT"))
    if wanted - ON_IDEA - {IDEA_QUESTION}:
        unmet.append(Unmet(f"{name} is an idea, and this write waits for its go: say go "
                           f"first: moxi rounds go {name}",
                           f"moxi rounds go {name} --said TEXT"))
    return unmet


def _before_the_go(entries: Iterable[Entry]) -> list[str]:
    """The types of the round's entries a write appends before its go, `round.started`:
    the ones an idea's gate holds. What follows the go is written on a round."""
    types = []
    for entry in entries:
        if entry.log != ROUND:
            continue
        types.append(entry.type)
        if entry.type == GO:
            break
    return types


def _entries(found: Entry | Iterable[Entry] | None, where: Where, *,
             with_project: bool) -> list[Entry]:
    """The verb's entries as a list, each checked before any is written: once the first
    is appended a later bad one could not take it back."""
    if found is None:
        entries = []
    elif isinstance(found, Entry):
        entries = [found]
    else:
        entries = list(found)
    for entry in entries:
        if not isinstance(entry, Entry):
            raise TypeError(f"a verb appends Entry values, not {entry!r}")
        if entry.log == ROUND:
            if where.slug is None:
                raise ValueError("a write on a project alone has no round's log to "
                                 "append to")
        elif entry.log == PROJECT:
            if where.slug is not None and not with_project:
                raise ValueError("an event for the project's log needs with_project=True, "
                                 "which takes that log's lock")
        else:
            raise ValueError(f"{entry.log!r} is not a log; use ROUND or PROJECT")
        event_types.check(entry.type, entry.fields)
    return entries


def _append(view: View, entries: list[Entry], result: object, *, by: str,
            at: str | None, callbacks: Sequence[Callable[[Written], None]]) -> Written:
    where = view.where
    appended = []
    after = {ROUND: list(view.events), PROJECT: list(view.project_events)}
    for on_error, group in groupby(entries, key=lambda entry: entry.on_error):
        for entry in group:
            path = where.round_log if entry.log == ROUND else where.project_log
            try:
                written = log.append(path, entry.type, entry.fields, by=by,
                                     at=at if entry.at is None else entry.at)
            except UnfencedTest:
                raise
            except Exception as exc:
                if on_error is None:
                    raise
                on_error(entry, exc)
                break
            appended.append(written)
            after[entry.log].append(written)
    failed = []
    closed = None
    try:
        closed = _close(where, after[ROUND], by=by, at=at)
    except UnfencedTest:
        raise
    except Exception as exc:  # the verb's events are on disk; the next write closes
        failed.append((_close, exc))
    if closed is not None:
        after[ROUND].append(closed)
    done = Written(where=where, view=view, events=tuple(appended),
                   round_events=tuple(after[ROUND]), project_events=tuple(after[PROJECT]),
                   result=result, closed=closed)
    for callback in callbacks:
        try:
            callback(done)
        except UnfencedTest:
            raise
        except Exception as exc:  # the events are on disk; nothing here undoes them
            failed.append((callback, exc))
    done = dataclasses.replace(done, failed=tuple(failed)) if failed else done
    return done


__all__ = ["ON_IDEA", "GO", "IDEA_QUESTION", "WAIT_S", "ROUND", "PROJECT", "ROUND_LOCKS_DIR", "PROJECT_LOCKS_DIR",
           "ROUND_RENDER_LOCKS_DIR", "PROJECT_RENDER_LOCKS_DIR", "ON_APPEND",
           "round_lock", "project_lock", "round_render_lock", "project_render_lock",
           "Where", "Entry", "View", "Written", "Gate", "record", "look", "watching"]
