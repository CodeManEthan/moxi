"""The reader of a wait: whether what a put-off item waits for has come.

A wait is something a record already says, or a date, and each is read from a log, never
from a sentence:

    <project>/<slug>:B<n>             the stage is finished; it can never be once it left
                                      the plan or its round ended without it
    installed:<project>/<slug>:B<n>   finished, and each install step its landing left is
                                      done, or this environment's own source record
                                      carries the landing (`install_steps.carry`)
    round:<project>/<slug>            the round closed; never, once it was dropped
    <project>/<slug>:N<n>             the switch's turn-on step is done
    <project>/<slug>:Q<n>             the round's question is ruled, following moves
    <project>:P<n>                    the project's question is ruled, following moves
    a date                            that moment has passed; it is never past reach

A date is given as `2027-01-15` (the day's start), `2027-01-15T09:00`, both in local
time, or as `3d` or `12h` from now; `parse` keeps it as a UTC stamp. Inside an item's own
round a stage may be named alone (`B3`, `installed:B3`), and `parse` names its round.

`read` gives one of four answers, with the reason: `COME`, `WAITING`, `NEVER`, or
`UNREAD` when the round isn't found or its log can't be read. A gate may take that as
waiting, since someone runs into it; nobody looks at an item, so the look makes a day of
it due. A stage whose build was dropped while it stays in the plan reads waiting, since
it can be commissioned again, and the answer names the line of each dropped build. The
rounds are read through `needs.look` and `needs.round_state`, so inside a
`needs.reading()` block a log is read once while it is unchanged.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from moxi import times

from . import builds, folders, log, needs, questions, switches
from . import state as states
from .errors import BadArgument, NoLog, RoundsError, UnfencedTest

#: The four answers.
COME = "come"
WAITING = "waiting"
NEVER = "never"
UNREAD = "unread"

#: The kinds of wait.
STAGE = "stage"
INSTALLED = "installed"
ROUND = "round"
DATE = "date"
QUESTION = "question"
SWITCH = "switch"

#: The prefixes a wait is written with.
INSTALLED_PREFIX = "installed:"
ROUND_PREFIX = "round:"

_STAGE_ALONE = re.compile(r"B[1-9][0-9]*")
_ROUND = re.compile(r"[^\s/:]+/[a-z0-9-]+")
_PROJECT = re.compile(r"[^\s/:]+")
_SPAN = re.compile(r"([1-9][0-9]*)([dh])")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DAY_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2})?")
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_SPAN_S = {"d": 86400, "h": 3600}

#: What a wait code can't read is refused with.
CANT_READ = ("code can't read that: put it in the item's words, and give in --until "
             "the date to ask again (2027-01-15, 3d)")
#: The forms a wait takes, for a refusal.
FORMS = ("a build (<project>/<slug>:B<n>, or B<n> in the item's round), "
         "installed:<project>/<slug>:B<n>, round:<project>/<slug>, a switch "
         "(<project>/<slug>:N<n>), a question (<project>/<slug>:Q<n> or "
         "<project>:P<n>), or a date "
         "(2027-01-15, 2027-01-15T09:00, 3d, 12h)")


@dataclass(frozen=True)
class Reach:
    """How the wait `wait` reads now: `answer` (one of the four) and `reason` in words.
    `log` is the round's log it was read from, None for a date; `kept` says whether a
    `WAITING` answer holds while that log is unchanged (not so for `installed:`, which
    an install may change with no log written). `dropped` lists the line of each
    dropped build of a waited-for stage still in its plan. `carried` says that an
    `installed:` wait came only because this environment carries its open install
    steps, which another machine can't see. `missing` says the named record isn't in
    its log. `other_logs` holds the paths and stamps of any logs a moved question
    led to, read before their contents."""

    wait: str
    answer: str
    reason: str
    log: Path | None = None
    kept: bool = False
    dropped: tuple[int, ...] = ()
    carried: bool = False
    missing: bool = False
    other_logs: tuple[tuple[Path, needs.Stamp | None], ...] = ()


def kind_of(wait: str) -> str:
    """The kind of a wait as `parse` keeps it. Raises `ValueError` for one it does not
    keep."""
    if wait.startswith(INSTALLED_PREFIX) and needs.is_need(wait[len(INSTALLED_PREFIX):]):
        return INSTALLED
    if wait.startswith(ROUND_PREFIX) and _ROUND.fullmatch(wait[len(ROUND_PREFIX):]):
        return ROUND
    if needs.is_need(wait):
        return STAGE
    name, _, record = wait.rpartition(":")
    if _ROUND.fullmatch(name):
        if switches.ID.fullmatch(record):
            return SWITCH
        if questions.ROUND_ID.fullmatch(record):
            return QUESTION
    if _PROJECT.fullmatch(name) and questions.PROJECT_ID.fullmatch(record):
        return QUESTION
    if _UTC.fullmatch(wait):
        return DATE
    raise ValueError(f"{wait!r} is not a wait")


def parse(text: str, *, round_name: str | None = None, now_s: float | None = None) -> str:
    """The wait `text` as an item keeps it: a stage named in full, a date as a UTC
    stamp. A stage named alone is of `round_name`. Raises `BadArgument` for one code
    can't read, with what to write instead."""
    given = text.strip() if isinstance(text, str) else ""
    for prefix in (INSTALLED_PREFIX, ""):
        if not given.startswith(prefix):
            continue
        rest = given[len(prefix):]
        if _STAGE_ALONE.fullmatch(rest):
            if round_name is None:
                raise BadArgument(f"--until {text!r} names a stage of no round",
                                  f"name the stage with its round: {prefix}"
                                  f"<project>/<slug>:{rest}")
            return f"{prefix}{round_name}:{rest}"
        if needs.is_need(rest):
            return f"{prefix}{rest}"
    if given.startswith(ROUND_PREFIX) and _ROUND.fullmatch(given[len(ROUND_PREFIX):]):
        return given
    try:
        if kind_of(given) in (QUESTION, SWITCH):
            return given
    except ValueError:
        pass
    now_s = time.time() if now_s is None else now_s
    span = _SPAN.fullmatch(given)
    if span or _UTC.fullmatch(given) or _DAY.fullmatch(given) or _DAY_TIME.fullmatch(given):
        try:
            if _UTC.fullmatch(given):
                datetime.fromisoformat(given)
                return given
            if span:
                when_s = now_s + int(span[1]) * _SPAN_S[span[2]]
            else:
                local = given if "T" in given else f"{given}T00:00"
                when_s = times.read_local(local, now=now_s)
            moment = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=when_s)
            return moment.isoformat(timespec="seconds").replace("+00:00", "Z")  # noqa: MX7 -- a stored UTC stamp
        except (OSError, OverflowError, ValueError):
            raise BadArgument(f"--until {text!r} is not a day", CANT_READ) from None
    raise BadArgument(f"--until {text!r}: {CANT_READ}", f"give it as {FORMS}")


def said(wait: str) -> str:
    """A kept wait in words, a date as the local time it names."""
    try:
        kind = kind_of(wait)
    except ValueError:
        return wait
    if kind == DATE:
        return times.moment(wait)
    return wait


def round_of(wait: str) -> str | None:
    """The round a kept wait reads, None for a date."""
    try:
        kind = kind_of(wait)
    except ValueError:
        return None
    if kind == DATE:
        return None
    if kind == ROUND:
        return wait[len(ROUND_PREFIX):]
    if kind in (QUESTION, SWITCH):
        name = wait.rpartition(":")[0]
        return name if "/" in name else None
    stage_wait = wait[len(INSTALLED_PREFIX):] if kind == INSTALLED else wait
    return needs.split(stage_wait)[0]


def _subject_log(name: str, settings) -> Path:
    if "/" in name:
        return needs.log_of(name, settings=settings)
    return log.project_log(needs.home(name, settings).rounds_dir)


def log_of(wait: str, *, settings=None) -> Path | None:
    """The log a kept wait reads first, None for a date or an unknown wait."""
    try:
        kind = kind_of(wait)
    except ValueError:
        return None
    name = round_of(wait)
    if name is None and kind == QUESTION:
        name = wait.rpartition(":")[0]
    return None if name is None else _subject_log(name, settings)


def read(wait: str, *, settings=None, now_s: float | None = None,
         prefix: str | None = None) -> Reach:
    """How the kept wait `wait` reads now. `prefix` is the environment an `installed:`
    wait asks about, this process's when left out. Raises only `UnfencedTest`."""
    try:
        kind = kind_of(wait)
    except ValueError:
        return Reach(wait, UNREAD, f"{wait!r} is no wait this version reads")
    if kind == DATE:
        now_s = time.time() if now_s is None else now_s
        at = times.read_local(wait)
        if now_s >= at:
            return Reach(wait, COME, f"{times.moment(wait)} has passed")
        return Reach(wait, WAITING, f"it waits until {times.moment(wait)}")
    if kind in (QUESTION, SWITCH):
        subject, _, record = wait.rpartition(":")
        try:
            path = _subject_log(subject, settings)
            if kind == QUESTION:
                return _question(wait, subject, record, path, settings)
            return _switch(wait, subject, record, path)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            return Reach(wait, UNREAD, f"{subject} can't be read: {exc.reason}")
    name = round_of(wait)
    try:
        path = needs.log_of(name, settings=settings)
        needed = needs.look(name, settings=settings)
    except UnfencedTest:
        raise
    except RoundsError as exc:
        return Reach(wait, UNREAD, f"{name} can't be read: {exc.reason}")
    if kind == ROUND:
        if needed.status == states.CLOSED:
            return Reach(wait, COME, f"{name} closed", log=path)
        if needed.status == states.DROPPED:
            return Reach(wait, NEVER, f"{name} was dropped", log=path)
        if needed.status == states.IDEA:
            return Reach(wait, WAITING, f"{name} is an idea, not begun", log=path,
                         kept=True)
        return Reach(wait, WAITING, f"{name} is open", log=path, kept=True)
    stage_wait = wait[len(INSTALLED_PREFIX):] if kind == INSTALLED else wait
    stage = needs.split(stage_wait)[1]
    if stage not in needed.finished:
        if needed.status == states.IDEA:
            return Reach(wait, WAITING, f"{name} is an idea, not begun", log=path,
                         kept=True)
        if stage in needed.left or stage not in needed.declared:
            return Reach(wait, NEVER, f"{stage} of {name} left its plan", log=path)
        if states.ended(needed.status):
            return Reach(wait, NEVER, f"{name} ended without {stage}", log=path)
        try:
            folded = needs.round_state(path)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            return Reach(wait, UNREAD, f"{name} can't be read: {exc.reason}")
        dropped = tuple(one.n for one in builds.builds(folded)
                        if one.stage == stage and one.ended == builds.DROPPED)
        return Reach(wait, WAITING, f"{stage} of {name} is not finished", log=path,
                     kept=True, dropped=dropped)
    if kind == STAGE:
        return Reach(wait, COME, f"{stage} of {name} finished", log=path)
    return _installed(wait, name, stage, path, prefix)


def _switch(wait: str, name: str, record: str, path: Path) -> Reach:
    folded = needs.round_state(path)
    one = switches.find(folded, record)
    if one is None:
        known = ", ".join(switch.id for switch in switches.of_round(folded))
        said = f"its switches are {known}" if known else "it has no switches"
        return Reach(wait, NEVER, f"{name} has no switch {record}; {said}",
                     log=path, missing=True)
    if one.state == switches.NOT_SWITCH:
        return Reach(wait, NEVER, f"{wait} is not a switch", log=path)
    if one.left:
        return Reach(wait, NEVER, f"{wait}'s stage {one.stage} left its plan", log=path)
    if one.answer == switches.OFF:
        return Reach(wait, NEVER, f"{wait} was ruled off", log=path)
    if one.state == switches.DONE:
        return Reach(wait, COME, f"{wait} was turned on", log=path)
    if states.ended(folded.status):
        return Reach(wait, NEVER, f"{name} ended with {record} still off", log=path)
    return Reach(wait, WAITING, f"{wait} has not been turned on", log=path, kept=True)


def _question(wait: str, name: str, record: str, path: Path, settings) -> Reach:
    first = path
    seen = set()
    other_logs = {}
    while (path, record) not in seen:
        seen.add((path, record))
        here = f"{name}:{record}"
        try:
            if "/" in name:
                folded = needs.round_state(path)
            else:
                try:
                    folded = needs.project_state(path)
                except NoLog:
                    folded = states.State()
            one = questions.find(folded, record)
            if one is None:
                if other_logs or len(seen) > 1:
                    return Reach(wait, UNREAD, f"{wait} moved to {here}, which is missing")
                known = ", ".join(question.id for question in folded.questions)
                said = f"its questions are {known}" if known else "it has no questions"
                return Reach(wait, NEVER, f"{name} has no question {record}; {said}",
                             log=first, missing=True)
            if one.state == questions.RULED:
                return Reach(wait, COME, f"{here} was ruled", log=first)
            if one.state == questions.WITHDRAWN:
                return Reach(wait, NEVER, f"{here} was withdrawn", log=first)
            if one.state != questions.MOVED:
                if "/" in name and states.ended(folded.status):
                    return Reach(wait, NEVER, f"{name} ended without ruling {record}",
                                 log=first)
                return Reach(wait, WAITING, f"{here} has not been ruled", log=first,
                             kept=True, other_logs=tuple(other_logs.items()))
            moved = one.moved_to or ""
            destination = f"{name.partition('/')[0]}:{moved}" if ":" not in moved else moved
            if kind_of(destination) != QUESTION:
                break
            name, _, record = destination.rpartition(":")
            path = _subject_log(name, settings)
            if path != first and path not in other_logs:
                other_logs[path] = needs.stamp(path)
        except RoundsError as exc:
            return Reach(wait, UNREAD, f"{here} can't be followed: {exc.reason}")
        except ValueError:
            break
    return Reach(wait, UNREAD, f"{wait}'s move can't be followed from {here}")


def _installed(wait: str, name: str, stage: str, path: Path, prefix: str | None) -> Reach:
    """An `installed:` wait whose stage finished: come once no install step of its
    landing is open, or this environment carries each open one."""
    # The install steps read the source record, which reads the switches' module: it is
    # loaded when an install is first read.
    from . import install_steps

    try:
        folded = needs.round_state(path)
    except UnfencedTest:
        raise
    except RoundsError as exc:
        return Reach(wait, UNREAD, f"{name} can't be read: {exc.reason}")
    steps = [one for one in switches.open_of(folded)
             if one.kind == switches.INSTALL and one.stage == stage]
    if not steps:
        return Reach(wait, COME, f"{stage} of {name} finished, and no install step is open",
                     log=path)
    for one in steps:
        carried = install_steps.carry(one, prefix=prefix)
        if not carried.carried:
            return Reach(wait, WAITING, f"{stage} of {name} finished, and its install step "
                         f"{one.id} is open: {carried.why}", log=path)
    return Reach(wait, COME, f"{stage} of {name} finished, and this environment carries it",
                 log=path, carried=True)


def stage_in_plan(name: str, stage: str, *, settings=None) -> tuple[bool, str]:
    """Whether the stage `stage` of the round `name` is in the round's plan, and when
    it is not, what the round has, for a refusal. Raises `RoundsError` for a round that
    can't be found or read."""
    from . import questions

    path = needs.log_of(name, settings=settings)
    folded = needs.round_state(path)
    if stage in questions.left_stages(folded):
        return False, f"{stage} of {name} left its plan; {questions.stages_said(folded)}"
    if all(one.id != stage for one in folded.stages):
        return False, f"{stage} is not a stage of {name}: {questions.stages_said(folded)}"
    return True, ""


def project_of(wait: str) -> str | None:
    """The project a kept wait reads, as written, None for a date."""
    name = round_of(wait)
    if name is None:
        project, _, record = wait.rpartition(":")
        return project if _PROJECT.fullmatch(project) and questions.PROJECT_ID.fullmatch(
            record) else None
    return folders.split(name)[0]


__all__ = ["COME", "WAITING", "NEVER", "UNREAD", "STAGE", "INSTALLED", "ROUND", "DATE",
           "INSTALLED_PREFIX", "ROUND_PREFIX", "CANT_READ", "FORMS", "Reach",
           "kind_of", "parse", "project_of", "read", "round_of", "said", "stage_in_plan"]
