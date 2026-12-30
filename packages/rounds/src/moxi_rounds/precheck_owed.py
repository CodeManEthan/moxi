"""`check --if-due`: run a build's owed pre-check parts, one after another, before its
check, and leave what must wait for the build's verification until that counts.

`run_owed` is what `checking.check` calls first under `if_due`, for the repo's own check:

1. A run recorded at the tip, or a finished build, means nothing runs (the check's
   `NotRun`), read before every part too.
2. Where the project's check table sets `wait_for_verdict` and the stage's `verify-build`
   step does not read done at the tip, only the owed parts that
   `precheck_before_verdict`'s globs name run, and then it stops with exit code 0
   (`Stopped`): the other parts and the check wait. `early` does that whatever the
   verdict reads, and never goes on to the check.
3. Otherwise every owed part runs, and the check goes on as it would by itself.

**What is owed** is the project's to say: its gate command (`precheck`), run as the
check's own gate runs it, prints a JSON object whose `owed` lists the parts, each an id or
an object with `part`. A gate that lists none has its parts run as `moxi rounds precheck`
runs them, the first one owed each time, until it passes; none of those is early. The gate
is asked again once the list is used up, and after a part that was cut, which the project
splits. A build checked elsewhere plans its early parts here with `--early`. A build the
pre-check is skipped for or doesn't apply to, and a project with no gate, owe nothing.

**One part, one place.** Each part takes a ticket, waits its turn, holds one place of the
machine's check line for its run (`part_place`), and lets it go before the next ticket is
taken, so a run never waits for a place while it holds one. The run keeps its standing
across its parts (`_Standing`): its first ticket's place in line and the highest priority
any of its tickets had, which the check's own ticket takes too.

**The quiet gate.** A part is a run as the check is (`checking`): it looks at the gate
before it asks for a place and at each poll of a wait, holds the gate's ticket from its
place until its result is on record, and gives it back with the place, so an update of the
install that comes between two parts waits for neither. A part `moxi rounds precheck`
leaves running detached holds no ticket once that command has ended.

**A part that runs on detached** keeps its place: the part is read every `WAIT_EVERY_S`
until it ends, or the check table's `timeout_s` is up. A part that can't run because one
rounds started earlier at this tip still runs is waited on the same way. Once a part is
known to be owed, and the run waits in line at all, another rounds command that holds the
round's lock ends nothing: the place is let go and the part tried again after
`LOCKED_WAIT_S`, at most `MOST_RUNS` times. Until then a round that stays locked raises
`Locked`, as it does for a check with no pre-check. One call runs at most `MOST_RUNS`
parts.
"""

from __future__ import annotations

import dataclasses
import fnmatch
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from . import (builds, check_line, checking, findings, flows, folders, places, prechecking,
               quiet, write)
from . import settings as own
from . import state as states
from .errors import Locked, Refused, RoundsError, Unmet

#: The most parts one call runs, parts cut and tries of a locked round included.
MOST_RUNS = 60
#: How long to wait before a part is tried again while the round's lock is held.
LOCKED_WAIT_S = 60.0
#: How often a part that runs on detached is read.
WAIT_EVERY_S = 30.0
#: The clock and the sleep of those waits. A test that fakes them patches these.
_monotonic = time.monotonic
_sleep = time.sleep


@dataclass(frozen=True)
class Stopped:
    """What `check` with `if_due` gives when it ends at the pre-check, the check not run:
    the round's `name`, the `stage`, the tip (`commit`), the `lines` that say why, and
    the `exit_code`: 0 when what is left waits for a verdict, 1 for a part that failed
    or never ended, 2 for one that couldn't run."""

    name: str
    stage: str
    commit: str | None
    exit_code: int
    lines: tuple[str, ...]


@dataclass
class _Standing:
    """Where a run stands in the check line across its tickets: the number its first
    ticket had (`line_n`), and the highest priority any of them had and who gave it."""

    priority: int = 0
    priority_by: str | None = None
    line_n: int | None = None

    def poll(self, ticket: Path) -> None:
        """Read the priority the waiting ticket has now."""
        found = check_line.ticket_at(ticket)
        if found is not None:
            self.read(found.fields)

    def read(self, record: Mapping) -> None:
        """Take what a ticket or a let-go place's record says."""
        priority = record.get("priority")
        if isinstance(priority, int) and priority > self.priority:
            self.priority, self.priority_by = priority, record.get("priority_by")
        if self.line_n is None and isinstance(record.get("line_n"), int):
            self.line_n = record["line_n"]

    def fields(self) -> dict:
        """What the run's next ticket names of it."""
        found: dict = {} if self.line_n is None else {"line_n": self.line_n}
        if self.priority > 0:
            found.update(priority=self.priority, priority_by=self.priority_by)
        return found


@contextmanager
def part_place(held, *, build: builds.Build, worktree: Path, part: str | None, settings,
               standing: Mapping | None = None) -> Iterator[check_line.Taken]:
    """Hold one place of the machine's check line for one part of the pre-check of
    `build`, as `held` (a `checking._Held`) takes one: the ticket and the holder record
    carry step `precheck` and the `part`, declare the part's workers (the check table's
    `precheck_workers`) and the memory a run beside others must declare
    (`checking.declared_mib`), and take `standing` (`_Standing.fields`). The quiet gate's
    ticket `held` takes with the place is given back once the place is let go."""
    table = own.build_setting(settings, build.repo, "check")
    mine = dataclasses.replace(
        held, step=check_line.PRECHECK_STEP, on_held=None,
        standing={**(standing or {}), **({} if part is None else {"part": part})})
    look = checking._Look(unmet=[], build=build, worktree=worktree)
    try:
        with checking._check_lock(mine, look,
                                  memory_mib=checking.declared_mib(settings, table),
                                  workers=own.precheck_workers(table)) as taken:
            yield taken
    finally:
        checking._place_gone(held)


@quiet.restarts
def one_part(name: str, stage: str, *, by: str, part: str | None = None, settings=None,
             wait_s: float = write.WAIT_S, env=None,
             say: Callable[[str], None] | None = None) -> prechecking.Ran:
    """`prechecking.precheck` for one part, under one place of the machine's check line
    taken for it and let go when the call returns: a part it leaves running detached
    holds none. What would be refused, and a build checked elsewhere, waits for no
    place; inside a place this process's caller already holds it takes no second. A
    parked build's part is refused as its check is, inside such a place too
    (`checking._LevelWatch.refuse`); the ticket carries the build's level.

    Where an update of the install is pending or was made, before the place is asked for,
    at a poll of its wait or as it is given, it lets go of all it holds, waits until the
    update is through and starts this process again (`quiet.restarts`)."""
    gate = quiet.Gate("precheck", round_name=name, stage=stage, env=env)
    settings = own.load() if settings is None else settings

    def run(place=None) -> prechecking.Ran:
        return prechecking.precheck(name, stage, by=by, part=part, settings=settings,
                                    wait_s=wait_s, env=env, place=place)

    project, slug = folders.split(name)
    home = folders.home(project, settings)
    full = gate.round_name = f"{home.project}/{slug}"
    again = f"moxi rounds precheck {full} {stage}"
    view = write.look(write.Where(home.project, home.rounds_dir, slug), wait_s=wait_s,
                      env=env)
    build = builds.current(view.state, stage)
    if build is None or checking.checked_elsewhere(settings, build.repo):
        return run()
    found = prechecking._look(view, name=full, stage=stage, settings=settings, again=again)
    if found.unmet:
        return _with_line(run(), found.scratch_line)
    watch = checking._LevelWatch(write.Where(home.project, home.rounds_dir, slug), full,
                                 stage, settings, wait_s=wait_s, env=env, say=say)
    watch.refuse(view.state)
    if check_line.inside(checking.lock_file(env), env=env):
        with gate.at_work():
            return _with_line(run(), found.scratch_line)
    held = checking._Held(say=say, again=again, env=env, name=full,
                          limits=checking.LockLimits(settings), quiet_gate=gate,
                          level=watch)
    with part_place(held, build=build, worktree=found.worktree, part=part,
                    settings=settings, standing={check_line.LAST_TICKET: True}) as place:
        return _with_line(run(place), found.scratch_line)


def _with_line(ran: prechecking.Ran, line: str) -> prechecking.Ran:
    """`ran` with `line`, when there is one, ahead of the part's own lines."""
    return dataclasses.replace(ran, lines=(line, *ran.lines)) if line else ran


def run_owed(name: str, stage: str, *, by: str, where: write.Where, held, settings,
             look: Callable, early: bool = False, first: bool = False,
             check_in_line: bool = True,
             wait_s: float = write.WAIT_S, at: str | None = None, env=None
             ) -> tuple[Stopped | None, dict]:
    """Run the owed parts of the pre-check of the build of `stage` that may run now: why
    the check does not follow (`Stopped`), None when it does, and the standing in line
    the check's ticket takes. `look(view)` reads the build as the check does, less the
    findings that wait on the lead; `held` is how the check takes its place. `early`
    and `first` are the verb's. `check_in_line` says whether the check, when it follows,
    takes a ticket of this machine's line, which a raise made during the last part then
    reaches. Raises what the check raises: `_AlreadyChecked` when a
    run is recorded at the tip, and `Refused` for what stands in the way."""
    run = _Run(name=name, stage=stage, by=by, where=where, held=held, settings=settings,
               look=look, wait_s=wait_s, at=at, env=env, early=early,
               check_in_line=check_in_line)
    if first:
        run.standing.priority = check_line.above_all(checking.lock_file(env))
        run.standing.priority_by = by
    return run.owed_parts(), run.standing.fields()


@dataclass
class _Run:
    """One call of `run_owed`: its arguments, its standing in line, the tip it reads,
    how many tries it made (`tries`) and parts it saw pass (`passed`), and whether a part
    is known to be owed (`owes`)."""

    name: str
    stage: str
    by: str
    where: write.Where
    held: object
    settings: object
    look: Callable
    wait_s: float
    at: str | None
    env: object
    early: bool
    check_in_line: bool = True
    standing: _Standing = field(default_factory=_Standing)
    tip: str | None = None
    tries: int = 0
    passed: int = 0
    owes: bool = False

    def say(self, line: str) -> None:
        if self.held.say is not None:
            self.held.say(line)

    def stopped(self, code: int, *lines: str) -> Stopped:
        return Stopped(self.name, self.stage, self.tip, code, lines)

    def owed_parts(self) -> Stopped | None:
        if not self.early and self._is_elsewhere():
            return None
        state, build, found = self._read()
        table = self._table_of(build)
        holds = table.get("wait_for_verdict") is True
        counts = not holds or self._counts(state)
        where = f"{self.name} {self.stage} at {(self.tip or 'no tip')[:12]}"
        if self.early and not holds:
            return self.stopped(0, f"{where}: no part runs early: the project's check "
                                   "table does not set wait_for_verdict")
        only = None
        if self.early or not counts:
            only = tuple(table.get("precheck_before_verdict") or ())
        else:
            waits = checking.finding_waits(state, build, name=self.name)
            if waits:
                raise Refused(waits)
        if found is not None:
            stopped = self._run_all(found, only)
            if stopped is not None:
                return stopped
        if only is None:
            return None
        parts = f"{self.passed} early part{'' if self.passed == 1 else 's'} passed"
        if self.early and not self.passed:
            parts += " (none owed)"
        rest = ("the other parts and the check wait for a publishable verdict at this tip"
                if not counts else
                "the other parts and the check are for a run without --early")
        return self.stopped(0, f"{where}: {parts}; {rest}")

    def _is_elsewhere(self) -> bool:
        """Whether the build is checked by CI or in a cloud session and its check waits
        for no verdict: the check then goes on as it does with nothing read here."""
        build = builds.current(write.look(self.where, wait_s=self.wait_s,
                                          env=self.env).state, self.stage)
        return (build is not None and checking.checked_elsewhere(self.settings, build.repo)
                and self._table_of(build).get("wait_for_verdict") is not True)

    def _table_of(self, build: builds.Build) -> Mapping:
        table = own.build_setting(self.settings, build.repo, "check")
        return table if isinstance(table, Mapping) else {}

    def _read(self) -> tuple[states.State, builds.Build, object]:
        """The round's state, the stage's open build and, for an early run or a check
        here, what the check's look reads of it. The tip is kept, and one that moved
        since the last read refuses."""
        state, build, found, tip = self._looked()
        already = checking._checked_already(state, self.stage, checking.CHECK,
                                            name=self.name, tip=tip,
                                            settings=self.settings)
        if already is not None:
            raise checking._AlreadyChecked(already)
        if found.unmet:
            raise Refused(found.unmet)
        if self.tip is not None and tip != self.tip:
            raise Refused([Unmet(
                f"the tip of {build.branch} moved from {self.tip[:12]} to "
                f"{(tip or 'nothing')[:12]} while its pre-check ran, and a new tip gets a "
                "run of its own", self.held.again)])
        self.tip = tip
        return state, build, None if found.build is None else found

    def _looked(self) -> tuple:
        view = write.look(self.where, wait_s=self.wait_s, env=self.env)
        build = builds.current(view.state, self.stage)
        if (build is None or build.ended is not None or view.state.status != states.OPEN
                or not checking.checked_elsewhere(self.settings, build.repo)
                or (self.early and self._table_of(build).get("wait_for_verdict") is True)):
            found = self.look(view)
            if found.scratch_line:
                self.say(found.scratch_line)
            return view.state, build, found, found.tip
        worktree = places.expand_home(
            checking.commission_of(view.state, build).get("worktree") or "")
        try:
            tip = checking.read_tip(Path(worktree), build.branch).tip
        except (RoundsError, OSError):
            tip = None
        return view.state, build, checking._Look(unmet=[]), tip

    def _counts(self, state: states.State) -> bool:
        """Whether the build's verification counts at the tip: its step reads done or
        skipped, or the flow has none."""
        from . import steps

        if not flows.has(state.steps, findings.VERIFY_BUILD):
            return True
        seen = checking.seen_of(state, self.name, settings=self.settings,
                                tips=None if self.tip is None else {self.stage: self.tip})
        found = steps.one(state, findings.VERIFY_BUILD, self.stage, name=self.name,
                          seen=seen)
        return found is None or found.settled

    def _patiently(self, act: Callable):
        """What `act()` gives, tried again after `LOCKED_WAIT_S` while another rounds
        command holds the round's lock, where a part is owed and the run waits (`owes`,
        `held.wait`); else the lock is raised. `act` holds no place once it has raised.
        The quiet gate is looked at after each such wait."""
        while True:
            try:
                return act()
            except Locked as exc:
                if not (self.owes and self.held.wait):
                    raise
                self.tries += 1
                if self.tries >= MOST_RUNS:
                    raise
                self.say(f"{exc.reason}; trying again in {LOCKED_WAIT_S:g} s")
                _sleep(LOCKED_WAIT_S)
                checking._look_at_gate(self.held)

    # -- the parts ---------------------------------------------------------------------

    def _owed(self, only: tuple[str, ...] | None, *, none_left: bool) -> list[str | None]:
        """The parts to run now, from the project's gate: those `only`'s globs name, or
        every one for None; `[None]` for a gate that lists none, whose parts run by the
        first one owed. Raises `Refused` with the gate's words when it can't be read, or
        when it still refuses though the pre-check said nothing is owed (`none_left`)."""
        _state, build, found = self._read()
        if found is None or found.gate is None or found.gate.field is not None:
            return []
        said = checking._gate_said(found, env=self.env)
        refused = checking._gate_answer(
            said.code, said.stdout, said.stderr, tip=found.tip, repo=build.repo,
            name=self.name, stage=self.stage)
        if refused is None:
            return []
        answer = prechecking.last_object(said.stdout) or {}
        listed = answer.get("owed")
        if said.code != 1 or answer.get("passed") is not False or none_left or listed == []:
            raise Refused([refused])
        parts = ([one.get("part") if isinstance(one, Mapping) else one for one in listed]
                 if isinstance(listed, list) else [None])
        if not all(isinstance(one, str) and one for one in parts):
            return [] if only is not None else [None]
        if only is None:
            return parts
        return [one for one in parts
                if any(fnmatch.fnmatchcase(one, glob) for glob in only)]

    def _run_all(self, found, only: tuple[str, ...] | None) -> Stopped | None:
        todo: list[str | None] = []
        none_left = False
        while True:
            if not todo:
                todo = self._patiently(lambda: self._owed(only, none_left=none_left))
                if not todo:
                    return None
                self.owes = True
            if self.tries >= MOST_RUNS:
                return self.stopped(1, f"{self.name} {self.stage} at {self.tip[:12]}: "
                                       f"still owed after {MOST_RUNS} runs")
            self.tries += 1
            part = todo.pop(0)
            # A part that turns out cut is split and followed by more; until its end
            # says so, the last one known counts as the last.
            last = not todo and (only is not None or not self.check_in_line)
            ran = self._patiently(lambda: self._one(part, found, last=last))
            if isinstance(ran, Stopped):
                return ran
            none_left = ran.part is None and ran.exit_code == prechecking.PASSED
            if ran.exit_code == prechecking.PASSED:
                self.passed += ran.part is not None
                if ran.part != part:
                    todo = []
            elif ran.exit_code == prechecking.FAILED and ran.entry.get("cut"):
                todo = []
            else:
                return self._ended(ran)

    def _ended(self, ran: prechecking.Ran) -> Stopped:
        """The end a part that failed, or couldn't run, makes."""
        if ran.exit_code == prechecking.NOT_RUN:
            why = f": {ran.said}" if ran.said else ""
            return self.stopped(prechecking.NOT_RUN, *ran.lines,
                                f"{self.name} {self.stage} at {self.tip[:12]}: the "
                                f"pre-check part could not run{why}",
                                f"output: {ran.output}")
        return self.stopped(prechecking.FAILED, *ran.lines,
                            f"{self.name} {self.stage} at {self.tip[:12]}: the pre-check "
                            f"part {ran.part} failed, so the check did not run",
                            f"output: {ran.output}")

    def _one(self, part: str | None, found, *, last: bool) -> prechecking.Ran | Stopped:
        """Run one part in one place of the line, to its end. `last` says no ticket of the
        run follows it, as none does in a run that does not wait."""
        standing = self.standing.fields()
        if last or not self.held.wait:
            standing[check_line.LAST_TICKET] = True
        word = part or "the first part owed"
        held = dataclasses.replace(self.held, on_poll=self.standing.poll)
        taken = None
        try:
            with part_place(held, build=found.build, worktree=found.worktree, part=part,
                            settings=self.settings,
                            standing=standing) as taken:
                self.say(f"{word}: holds check lock {taken.k}")
                self._read()
                ran = self._precheck(part=part, place=taken)
                if ran.exit_code == prechecking.DETACHED or (
                        ran.exit_code == prechecking.NOT_RUN and self._runs_on(found)):
                    ran = self._wait_on(ran.part or "the part started earlier", found)
                return ran
        finally:
            if taken is not None:
                self.standing.read(taken.left)
                self.say(f"{word}: let check lock {taken.k} go")

    def _precheck(self, **how) -> prechecking.Ran:
        return prechecking.precheck(self.name, self.stage, by=self.by,
                                    settings=self.settings, wait_s=self.wait_s, at=self.at,
                                    env=self.env, early=self.early, **how)

    def _runs_on(self, found) -> bool:
        """Whether the round's log holds a part rounds started at this tip with no
        result."""
        state = write.look(self.where, wait_s=self.wait_s, env=self.env).state
        return prechecking.runs_on(state, found.build, tip=found.tip,
                                   merge_base=found.merge_base)

    def _wait_on(self, part: str, found) -> prechecking.Ran | Stopped:
        """Read the part that runs on detached until it ends, at most the check's limit."""
        limit_s = float(self._table_of(found.build).get("timeout_s")
                        or checking.DEFAULT_TIMEOUT_S)
        started = _monotonic()
        self.say(f"{part}: runs on detached; read every {WAIT_EVERY_S:g} s")
        while True:
            try:
                ran = self._precheck(wait=True)
                if ran.exit_code != prechecking.DETACHED:
                    return ran
            except Locked as exc:
                self.say(f"{part}: {exc.reason}; read again in {WAIT_EVERY_S:g} s")
            if _monotonic() - started >= limit_s:
                return self.stopped(1, f"{self.name} {self.stage} at {self.tip[:12]}: the "
                                       f"pre-check part {part} still runs detached after "
                                       f"{limit_s:g} s, so the check did not run")
            _sleep(WAIT_EVERY_S)


__all__ = ["MOST_RUNS", "LOCKED_WAIT_S", "WAIT_EVERY_S", "Stopped", "part_place", "one_part",
           "run_owed"]
