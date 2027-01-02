"""Needs: the builds of other rounds a stage waits for.

A stage's `after` names stages of its own round. Its `needs` name builds of other
rounds, each as `<project>/<slug>:B<n>`. A need is met once that round's log records
the stage finished (`finish.done`). A need is read wherever `after` is: the
`commission` step waits on each one not met, so `next` names it, `commission` refuses
while one is unmet (its reason starts `needs-unfinished`), and the self-start waits.

A stage gains needs from its design's block (`needs = [...]` in a `[[stage]]`) or from
`mark ROUND B<n> --needs LIST`, which anyone may make: it only adds. Only the operator
takes one off, by the ruling `unafter:B<n>=<project>/<slug>:B<m>`. A block that leaves
a need out takes nothing off.

A need whose stage left its round's plan, or whose round ended without finishing it,
can never be met: it reads `GONE`, and the self-start tells the round's lead once.

`read` takes a round that can't be found or read as waiting, which a gate may: someone
runs into it. `look` is the same read of one round for a reader that has to know: it
gives what the log says, the stages it declared and its status among them, and raises
when the round can't be found or its log read. The put-off list's reader of a wait
(`reaching.py`) reads through it.

One call reads a needed round's log once while it is unchanged. Inside `reading()`,
`read` keeps what each needed round's log said beside the log's stamp (its size,
modification time and file id), and a later need of the same round in the block reads
it from there while the stamp holds; a log that changed is read and folded again, so a
need reads what it reads outside the block. Each entry of rounds (a verb, a call of the
read API, the notice timer's pass, a page gather) opens one block. Nothing is kept past
the block, also when it raises, but what a need and a citation read, when the caller
hands in its `Kept` (the page's board does); and a thread the call starts reads as
outside the block unless it is handed it (`handed`). Inside a block each project's home
is also resolved once, so a walk that asks after many needs does not look the project up
again for every read.

The block keeps more than needs, each under the stamp taken before its file was read,
so a file that changed is read again: the fold of each round's log a reader asks for
through `round_state` (a need, a ruling of another round a trace row cites, whether a
round is closed, a round shown), the fold of each project's own log (`project_state`),
shared by every round of the project, and the index's summary of each log
(`kept_summary`). A fold takes several times its log's size, so a walk that goes through
many rounds whole lets go of each one's once done with it (`let_go`); what a need or a
citation reads of that round (`cited`) stays. A read that fails is not kept. What the block gives is shared by its
readers, and none of them changes it. Several threads handed one block read each file
once between them: one reads it while the others wait for what it read.
"""

from __future__ import annotations

import contextvars
import os
import re
import threading
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import ending, folders, kept_rows, log, questions, write
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, NoRound, RoundsError, Unmet

if TYPE_CHECKING:
    from . import answering

#: A need: the round, `<project>/<slug>`, and the stage of it, `B<n>`.
NEED = re.compile(r"(?P<name>[^\s/:]+/[a-z0-9-]+):(?P<stage>B[1-9][0-9]*)")

#: What starts the reason `commission` refuses with while a need is not met.
UNFINISHED = "needs-unfinished"

#: How a need reads: met, not met yet, or never to be met.
FINISHED = "finished"
WAITING = "waiting"
GONE = "gone"

#: The kind of a `commission` wait on a need not met yet, and on one never to be met.
WAIT_KIND = "need"
GONE_KIND = "need-gone"

#: Answers how the need `<project>/<slug>:B<n>` reads, one of the three above.
Reader = Callable[[str], str]


def is_need(text: object) -> bool:
    """Whether `text` names a need, `<project>/<slug>:B<n>`."""
    return isinstance(text, str) and NEED.fullmatch(text) is not None


def parse(text: str) -> tuple[str, ...]:
    """The needs of `moxi/x:B1,moxi/y:B2`, in the order given. Raises `BadArgument`
    for an empty list, an entry that is no need, or one named twice."""
    found = tuple(part.strip() for part in (text or "").split(","))
    wrong = [one for one in found if not is_need(one)]
    if wrong or len(set(found)) != len(found):
        problem = (f"{wrong[0]!r} is not a build of a round" if wrong
                   else "a build is named twice")
        raise BadArgument(f"--needs {text!r} can't be read: {problem}",
                          "name each build as <project>/<slug>:B<n>, separated by "
                          "commas")
    return found


def split(need: str) -> tuple[str, str]:
    """The round and the stage a need names."""
    found = NEED.fullmatch(need)
    if found is None:
        raise ValueError(f"{need!r} is not a need")
    return found["name"], found["stage"]


@dataclass(frozen=True)
class Needed:
    """What a need reads of its round: the stages it `finished`, the stages that `left`
    its plan, its `status`, and the stages it ever `declared`."""

    finished: frozenset[str]
    left: frozenset[str]
    status: str
    declared: frozenset[str] = frozenset()


Stamp = tuple[int, int, int]


@dataclass
class Kept:
    """What a need (`needed`) and a citation (`cited`) read of other rounds, kept from one
    `reading()` block to the next by a caller that opens many: a few facts of each round
    and no fold, each under its log's path with the stamp of the log it was read from and
    the answers its read used, so a log that changed is read again. Used by one block at
    a time."""

    needed: dict[Path, tuple[Stamp, Needed, tuple]] = field(default_factory=dict)
    cited: dict[Path, tuple[Stamp, answering.Cited, tuple]] = field(default_factory=dict)

    def keep_only(self, paths: Collection[str]) -> None:
        """Let go of every log that is not one of `paths`, once no reader names it."""
        for table in (self.needed, self.cited):
            for path in [path for path in table if str(path) not in paths]:
                del table[path]


@dataclass
class _Block:
    """What one `reading()` block keeps, each entry by its key with the stamp of the file
    it was read from and the answers its read used (`kept_rows.recorded`): `needed`,
    what each needed round's log said; `cited`, what a citation reads of each cited
    round; `folds`, each log's fold; `summaries`, the index's summary of each log. `lock` guards the dicts, and each
    key's own lock (`locks`) is held while that key is read, so one thread reads it."""

    needed: dict[Path, tuple[Stamp, Needed, tuple]] = field(default_factory=dict)
    cited: dict[Path, tuple[Stamp, answering.Cited, tuple]] = field(default_factory=dict)
    folds: dict[tuple[str, Path], tuple[Stamp, states.State, tuple]] = field(
        default_factory=dict)
    summaries: dict[tuple, tuple[Stamp, Any, tuple]] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)
    locks: dict[object, threading.Lock] = field(default_factory=dict)

    def key_lock(self, key: object) -> threading.Lock:
        with self.lock:
            return self.locks.setdefault(key, threading.Lock())


#: The reads of the innermost `reading()` block. None outside any block.
_READS: contextvars.ContextVar[_Block | None] = (
    contextvars.ContextVar("moxi_rounds_need_reads", default=None))

#: The homes of the innermost `reading()` block, by project and the settings object
#: they were resolved with (kept beside the home so its id stays its own): each
#: project's home is resolved once in a block. None outside any block.
_HOMES: contextvars.ContextVar[
    dict[tuple[str, int], tuple[object, folders.Home]] | None] = (
    contextvars.ContextVar("moxi_rounds_need_homes", default=None))


#: Guards the writes of the threads a block was handed to into its homes.
_homes_lock = threading.Lock()


@contextmanager
def reading(kept: Kept | None = None) -> Iterator[None]:
    """Read each needed round's log once inside the block while it is unchanged, and
    resolve each project's home once there; keep there too the folds and summaries the
    module's text names. A block inside another shares the outer one's reads and homes;
    when the outermost ends, also by an exception, they go. With `kept`, what needs and
    citations read is taken from it and stays in it past the outermost block."""
    if _READS.get() is not None:
        yield
        return
    block, homes = _Block(), {}
    if kept is not None:
        block.needed, block.cited = kept.needed, kept.cited
    token = _READS.set(block)
    homes_token = _HOMES.set(homes)
    try:
        yield
    finally:
        _READS.reset(token)
        _HOMES.reset(homes_token)
        # A context copied inside the block may outlive it: what it read goes now.
        with block.lock:
            block.needed, block.cited = {}, {}  # `kept` has its own still
            block.folds.clear()
            block.summaries.clear()
            block.locks.clear()
        with _homes_lock:
            homes.clear()


def _home(project: str, settings) -> folders.Home:
    """The home of `project` under `settings`, from the block's homes inside
    `reading()`, else resolved now. A home that can't be resolved is not kept. A kept
    home is recorded as the projects list gave it (`kept_rows.HOME`)."""
    kept = _HOMES.get()
    if kept is None:
        return folders.home(project, settings)
    key = (project, id(settings))
    had = kept.get(key)
    if had is not None and had[0] is settings:
        kept_rows.record(kept_rows.HOME, project, (str(had[1].rounds_dir), had[1].lead))
        return had[1]
    found = folders.home(project, settings)
    with _homes_lock:
        kept[key] = (settings, found)
    return found


def home(project: str, settings) -> folders.Home:
    """The home of `project` under `settings`: inside `reading()` resolved once per
    project and kept to the block's end, else resolved now."""
    return _home(project, settings)


#: The stamp of a file that is not there.
_ABSENT: Stamp = (-1, -1, -1)


def stamp(path: Path) -> Stamp | None:
    """The file's size, modification time and id; `_ABSENT` when there is no file, and
    None when it can't be stat'ed."""
    try:
        found = os.stat(path)
    except FileNotFoundError:
        return _ABSENT
    except OSError:
        return None
    return (found.st_size, found.st_mtime_ns, found.st_ino)


def _once(block: _Block, table: dict, key, path: Path, make: Callable[[], Any], *,
          keeps: Callable[[Any], bool] = lambda _made: True):
    """What `make()` reads of the file `path`, from `table` of the block while the
    file's stamp is the one it was read at, else read now and kept there when `keeps`
    says so. The stamp is the one taken before the read, so a file appended between the
    two reads as changed next time and is read again. A read that raises is not kept.
    The answers the read used (`kept_rows.recorded`) are kept beside it and handed to
    every block a kept read is given to (`kept_rows.hand`)."""
    with block.key_lock((id(table), key)):
        current = stamp(path)
        with block.lock:
            had = table.get(key)
        if had is not None and current is not None and had[0] == current:
            kept_rows.hand(had[2])
            return had[1]
        made, answers = kept_rows.recorded(make)
        if current is not None and keeps(made):
            with block.lock:
                table[key] = (current, made, answers)
        return made


def in_block() -> bool:
    """Whether a `reading()` block is open here."""
    return _READS.get() is not None


def round_state(path: Path) -> states.State:
    """The fold of the round's log `path`: inside `reading()` the block's while the
    log is unchanged, else read and folded now. Raises as `log.read_round` does. The
    state may be shared: a reader changes nothing of it."""
    block = _READS.get()
    if block is None:
        return states.fold(log.read_round(path))
    return _once(block, block.folds, ("round", Path(path)), Path(path),
                 lambda: states.fold(log.read_round(path)))


def project_state(path: Path) -> states.State:
    """The fold of the project's own log `path`: inside `reading()` the block's while the
    log is unchanged, shared by every round of the project, else read and folded now.
    Raises as `log.read` does. The state may be shared: a reader changes nothing of
    it."""
    block = _READS.get()
    if block is None:
        return states.fold(log.read(path))
    return _once(block, block.folds, ("project", Path(path)), Path(path),
                 lambda: states.fold(log.read(path)))


def cited(path: Path) -> answering.Cited:
    """What a round that cites rulings of the round whose log is `path` reads of it:
    inside `reading()` the block's while the log is unchanged, also once the fold was let
    go (`let_go`), else read and folded now. Raises as `log.read_round` does."""
    # The answering module reads through the write path, which reaches this one: it is
    # loaded when a citation is first read.
    from . import answering

    block = _READS.get()
    if block is None:
        return answering.cited(round_state(path))
    return _once(block, block.cited, Path(path), Path(path),
                 lambda: answering.cited(round_state(path)))


def let_go(path: Path) -> None:
    """Let go of the fold the block keeps of the round's log `path`, once the walk that
    goes through that round whole is done with it, so the walk doesn't hold every round
    at once. What a need and a citation read of the round is taken from the fold first
    and stays; whoever asks for the fold itself later reads the log again. Nothing
    outside a block, or when the block keeps no fold of it."""
    block, key = _READS.get(), ("round", Path(path))
    if block is None or key not in block.folds:
        return
    try:
        _needed(Path(path))
        cited(path)
    except RoundsError:  # written since and not readable now: its next reader says so
        pass
    with block.lock:
        block.folds.pop(key, None)


def kept_summary(key: tuple, path: Path, read: Callable[[], Any]):
    """The index's summary `read()` gives of the log `path`, kept under `key`: inside
    `reading()` the block's while the log is unchanged, else read now. A summary of a log
    that can't be read is not kept."""
    block = _READS.get()
    if block is None:
        return read()
    return _once(block, block.summaries, key, Path(path), read,
                 keeps=lambda made: getattr(made, "unreadable", None) is None)


def handed(call: Callable[[], Any]) -> Callable[[], Any]:
    """`call`, to run in another thread with this thread's context, the `reading()`
    block and its homes included."""
    context = contextvars.copy_context()
    return lambda: context.run(call)


def _needed(path: Path) -> Needed:
    """What the round log `path` says a need reads, from the block's reads while the
    log's stamp holds, else read and folded. Raises as `log.read_round` does; a log
    that can't be read is not kept."""
    block = _READS.get()

    def made() -> Needed:
        state = round_state(path)
        return Needed(finished=questions.finished_stages(state),
                      left=questions.left_stages(state), status=state.status,
                      declared=frozenset(one.id for one in state.stages))

    if block is None:
        return made()
    return _once(block, block.needed, Path(path), Path(path), made)


def log_of(name: str, *, settings=None) -> Path:
    """The log of the round `name`, `<project>/<slug>`, its project's home resolved as
    `home` does. Raises `BadName` and what `folders.home` raises."""
    project, slug = folders.split(name)
    return log.round_log(_home(project, settings).round_dir(slug))


def look(name: str, *, settings=None) -> Needed:
    """What the log of the round `name` says, as a need reads it: inside `reading()` an
    unchanged log is read once. Raises `RoundsError` for a round that can't be found,
    `NoLog` for one with no log, and `Unreadable` for a log that can't be read."""
    return _needed(log_of(name, settings=settings))


def read(need: str, *, settings=None) -> str:
    """How the need `need` reads now, from its round's log: `FINISHED` once the log
    records the stage finished; `GONE` when the stage left the round's plan, or the
    round ended without finishing it; else `WAITING`, a round that can't be found or
    read included. Inside `reading()` an unchanged log is read once."""
    name, stage = split(need)
    try:
        needed = look(name, settings=settings)
    except RoundsError:
        return WAITING
    if stage in needed.finished:
        return FINISHED
    if needed.status == states.IDEA:
        return WAITING
    if stage in needed.left or states.ended(needed.status):
        return GONE
    return WAITING


def unmet(state: states.State, stage_id: str, *,
          reader: Reader | None = None) -> tuple[tuple[str, str], ...]:
    """Each need of the stage `stage_id` that is not met, with how it reads (`WAITING`
    or `GONE`), in the order the stage lists them; `()` for an id the round never
    declared. `reader` answers how a need reads (`read` when left out)."""
    stage = next((one for one in state.stages if one.id == stage_id), None)
    if stage is None:
        return ()
    reader = read if reader is None else reader
    found = []
    for need in stage.needs:
        now = reader(need)
        if now != FINISHED:
            found.append((need, now))
    return tuple(found)


def waits(state: states.State, stage_id: str, *, name: str,
          reader: Reader | None = None) -> tuple[Unmet, ...]:
    """What the stage's unmet needs make its `commission` wait for, each named with the
    command that shows the build it needs, of kind `GONE_KIND` for a need that reads
    `GONE` and `WAIT_KIND` for the rest, the need its subject."""
    found = []
    for need, now in unmet(state, stage_id, reader=reader):
        other, stage = split(need)
        said = ("which left its round's plan or whose round ended, so it will not "
                "finish; the operator takes the need off" if now == GONE
                else "which is not finished")
        fix = (f"moxi rounds rule {name} {questions.UNAFTER}{stage_id}={need} "
               "--record PTR" if now == GONE else f"moxi rounds show {other}")
        found.append(Unmet(f"{UNFINISHED}: {stage_id} needs {other} {stage}, {said}",
                           fix, kind=GONE_KIND if now == GONE else WAIT_KIND,
                           subject=need))
    return tuple(found)


@dataclass(frozen=True)
class Needing:
    """A stage after a mark that made it need more builds: the `name` of its round, the
    `stage` as the log now has it, the needs `added`, and the `event` written. `failed`
    pairs each after-append callback that raised with what it raised."""

    name: str
    stage: states.Stage
    added: tuple[str, ...]
    event: dict
    failed: tuple = ()


def add(target: str, stage_id: str, text: str, *, by: str, settings=None,
        wait_s: float = write.WAIT_S, at: str | None = None) -> Needing:
    """Make the stage `stage_id` of the round `target` need the builds `text`,
    `moxi/x:B1,moxi/y:B2`, beside the ones it needs already. Anyone may: it only adds.

    Raises `BadName` or `BadArgument` for a value that can't be used, `UnknownProject`,
    `NoFolder` or `NoRound` for a round that can't be found, and `Refused` when the
    round has ended, the stage is no recorded stage of the round, a need names the
    round itself, or the stage needs every one named already. A refusal leaves the log
    as it was."""
    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round",
                          "name the round the stage is in, as <project>/<slug>")
    if not questions.STAGE.fullmatch(stage_id or ""):
        raise BadArgument(f"{stage_id!r} is not a stage's id",
                          "name the stage as B<n>: mark ROUND B<n> --needs LIST")
    wanted = parse(text)
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    show = f"moxi rounds show {name}"

    def is_a_stage(view):
        if any(one.id == stage_id for one in view.state.stages):
            return None
        return Unmet(f"{stage_id} is not a stage of {name}: "
                     f"{questions.stages_said(view.state)}", show)

    def is_another_round(view):
        own_ = [one for one in wanted if split(one)[0] == name]
        if not own_:
            return None
        return Unmet(f"{own_[0]} is a stage of {name} itself, which a stage waits for "
                     "with after", f"moxi rounds mark {name} {stage_id} --after "
                     f"{split(own_[0])[1]}")

    def adds_something(view):
        stage = next((one for one in view.state.stages if one.id == stage_id), None)
        if stage is None or any(one not in stage.needs for one in wanted):
            return None
        return Unmet(f"{stage_id} needs {', '.join(wanted)} already, so there is "
                     "nothing to add", show)

    def changed(view, _result):
        have = next(one for one in view.state.stages if one.id == stage_id).needs
        return write.Entry("stage.changed", {
            "id": stage_id, "needs": [one for one in wanted if one not in have]})

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a mark"), is_a_stage, is_another_round,
                   adds_something],
            event=changed, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    event = written.events[0]
    after = states.fold(written.round_events)
    stage = next(one for one in after.stages if one.id == stage_id)
    return Needing(name=name, stage=stage, added=tuple(event["needs"]), event=event,
                   failed=written.failed)


__all__ = ["NEED", "UNFINISHED", "FINISHED", "WAITING", "GONE", "WAIT_KIND", "GONE_KIND",
           "Needed", "Needing", "Reader",
           "add", "cited", "handed", "home", "in_block", "is_need", "kept_summary", "let_go",
           "log_of", "look", "parse", "project_state",
           "read", "reading", "round_state", "split", "unmet", "waits"]
