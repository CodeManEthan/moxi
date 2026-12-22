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

One call reads a needed round's log once while it is unchanged. Inside `reading()`,
`read` keeps what each needed round's log said beside the log's stamp (its size,
modification time and file id), and a later need of the same round in the block reads
it from there while the stamp holds; a log that changed is read and folded again, so a
need reads what it reads outside the block. Each entry of rounds (a verb, a call of the
read API, the notice timer's pass, a page gather) opens one block. Nothing is kept past
the block, and a thread the call starts reads as outside it. Inside a block each
project's home is also resolved once, so a walk that asks after many needs does not
look the project up again for every read.
"""

from __future__ import annotations

import contextvars
import os
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import ending, folders, log, questions, write
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, NoRound, RoundsError, Unmet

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
    its plan, and its `status`."""

    finished: frozenset[str]
    left: frozenset[str]
    status: str


#: The reads of the innermost `reading()` block: each log's path to its stamp and what
#: it said. None outside any block.
_READS: contextvars.ContextVar[dict[Path, tuple[tuple[int, int, int], Needed]] | None] = (
    contextvars.ContextVar("moxi_rounds_need_reads", default=None))

#: The homes of the innermost `reading()` block, by project and the settings object
#: they were resolved with (kept beside the home so its id stays its own): each
#: project's home is resolved once in a block. None outside any block.
_HOMES: contextvars.ContextVar[
    dict[tuple[str, int], tuple[object, folders.Home]] | None] = (
    contextvars.ContextVar("moxi_rounds_need_homes", default=None))


@contextmanager
def reading() -> Iterator[None]:
    """Read each needed round's log once inside the block while it is unchanged, and
    resolve each project's home once there. A block inside another shares the outer
    one's reads and homes; when the outermost ends, they go."""
    if _READS.get() is not None:
        yield
        return
    token = _READS.set({})
    homes_token = _HOMES.set({})
    try:
        yield
    finally:
        _READS.reset(token)
        _HOMES.reset(homes_token)


def _home(project: str, settings) -> folders.Home:
    """The home of `project` under `settings`, from the block's homes inside
    `reading()`, else resolved now. A home that can't be resolved is not kept."""
    kept = _HOMES.get()
    if kept is None:
        return folders.home(project, settings)
    key = (project, id(settings))
    had = kept.get(key)
    if had is not None and had[0] is settings:
        return had[1]
    found = folders.home(project, settings)
    kept[key] = (settings, found)
    return found


def _needed(path: Path) -> Needed:
    """What the round log `path` says a need reads, from the block's reads while the
    log's stamp holds, else read and folded. Raises as `log.read_round` does; a log
    that can't be read is not kept."""
    kept = _READS.get()
    stamp = None
    if kept is not None:
        try:
            found = os.stat(path)
        except OSError:
            pass
        else:
            stamp = (found.st_size, found.st_mtime_ns, found.st_ino)
            had = kept.get(path)
            if had is not None and had[0] == stamp:
                return had[1]
    state = states.fold(log.read_round(path))
    needed = Needed(finished=questions.finished_stages(state),
                    left=questions.left_stages(state), status=state.status)
    if kept is not None and stamp is not None:
        # The stamp is the one taken before the read, so a log appended between the
        # two reads as changed next time and is read again.
        kept[path] = (stamp, needed)
    return needed


def read(need: str, *, settings=None) -> str:
    """How the need `need` reads now, from its round's log: `FINISHED` once the log
    records the stage finished; `GONE` when the stage left the round's plan, or the
    round ended without finishing it; else `WAITING`, a round that can't be found or
    read included. Inside `reading()` an unchanged log is read once."""
    name, stage = split(need)
    try:
        project, slug = folders.split(name)
        home = _home(project, settings)
        needed = _needed(log.round_log(home.round_dir(slug)))
    except RoundsError:
        return WAITING
    if stage in needed.finished:
        return FINISHED
    if stage in needed.left or needed.status != states.OPEN:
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
           "add", "is_need", "parse", "read", "reading", "split", "unmet", "waits"]
