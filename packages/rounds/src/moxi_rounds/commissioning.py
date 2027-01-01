"""`commission`: the round's act of authorizing one build of a stage.

`commission(name, stage, builder=...)` builds a stage the plan holds.
`commission(name, repo=..., branch=..., builder=...)`, in a flow that does not verify
its design, declares the stage as it commissions it: under the lowest `B<n>` the round
has not used, with no `after`, and with the slices, the render pages and the target
systems given. Either runs the write path.
Under the round's lock it reads the round, its project's log and git, and refuses,
having made nothing, while any of these does not hold:

- the round has not ended, and its flow has a `build` step;
- the stage is one of the plan's, not one that left it, and stands for a build rather
  than a child round; a stage declared here is in a flow that does not verify its
  design, and the repo has no stage of the plan without an open or finished build,
  which is commissioned by its id instead;
- the stage's `commission` step waits for nothing (`steps`), read for a stage declared
  here as if it were declared, and has no build that is open or finished; where the
  flow has a design step, `design.md` holds the bytes its last version was frozen from;
  a question whose `blocks` is every stage holds a stage the moment it is declared, so
  while one is open nothing is declared, and the refusal names the operator's ways
  past it;
- no open build of any round is on the repo's branch already;
- the repo has a commit: one with none is refused with the command that makes its
  first, an empty one (`first_commit_line`), whether or not `into` is set;
- the target can be read: the repo's `into` setting, else the branch checked out at
  the project's root, which must not be a detached head or an open build's branch;
  the target branch is in the repo, and its head is the build's **base**;
- the branch is a name git takes; it is not there yet, or, with `existing`, it is
  there, and, read as a build cut at the base now, it overlaps no other open build of
  the repo and target (a range strictly inside or around another build's is taken, and
  the finish gate orders the two; equal ranges overlap) and it did not come onto the
  target by another build's recorded landing;
- nothing is at the worktree's place but the worktree of this commission's own stopped
  run (below);
- each entry of the repo's `private_files` is a file at the project's root, is not held
  by the tree of the commit the worktree checks out (the base, else the branch's tip),
  and is read as ignored by git at the root (`private_files.unmet`).
- a stage that names `systems` (a design's, or one declared with them here) has a
  repo that can be read for them: it declares a `ci` table whose `systems` names each
  target system, and `gh` is on PATH (`system_check.unreadable`); each refusal names
  the table and keys to add, or gh to install and log in to.

Then it makes, in this order: the **build id** (16 random hex digits); the branch, cut
from the base, and its worktree, in one git call, at `<worktree_dir>/<repo>/<branch>`;
the worktree's marker, in the worktree's own git folder; a copy of each private file in
the worktree, once git there reads every one as ignored (`private_files.bring`); the
scratch folder, `<cache dir>/scratch/<repo>/<branch>/<build id>`, with a create that
fails on a folder already there, and its marker first in it. Then it appends
`build.commissioned` with both folders, each under the home folder written `~/<rest>`
(`places.contract_home`), the build id, this machine's host name, each private file
copied (`brought`) and the repo's render settings as they stand (`render`: each of
`RECORDED_RENDER` as `settings.render_settings` reads it, `command_set`, whether the
project's render table gives a command, and `config_keys`, the keys that table sets,
sorted), after the `stage.declared` of a stage declared
here. A config edit after the commission does not change what the build recorded. A branch is
percent-encoded in both paths (`places.encode`). Where turns finds a session above the
command (`acts.caller`), the event also records it as `started_in`, `{harness, session,
act, sole}` as a claim records its own (`claiming`), the verb prints the act's line
last, and the act's settler is started as a claim's is.

**A rerun after a stop.** A run stopped before its append left folders and no event. A
rerun adopts the worktree at the place only when its marker names this round, stage,
repo and branch and a build id no `build.commissioned` of the round records: its own
stopped run. It keeps that id, and makes the scratch folder under it when it is missing,
and copies each private file not copied yet, keeping one already there only when it is a
regular file with the source's bytes. Its base is the merge base of the branch's tip and
the target, the commit the stopped run cut the branch from: a build's base never moves,
even when the target did between the runs. Any other folder at either place is refused,
naming it: one with no marker (a stop between its create and its marker), and a worktree
whose marker names a recorded build. rounds never adopts or removes a folder it can't
tell it made; the user looks at it, removes it, and runs `commission` again. A stage
declared here is declared in the same append as its build, so a rerun of the same
command declares the same id and adopts its own stopped run's worktree.

**Small fixes.** The rule goes by the project the build is in, whichever project's
round commissions it. In a round opened while that project's `small_fixes` setting was
`grouped`, the build is refused while the setting is still `grouped`, the flow the round
follows has no design step and its opening carried neither `broken` nor `asked`, unless
the round is a group's and this is its one stage in its own project, also again after its
build was dropped (`small_fixes.commission_unmet`). The refusal gives the `fix add`
command to use instead, and both ways past the list. A commission of a group's round
holds the project's lock as well as the round's, as a claim of fixes does, so a claim
comes wholly before it or wholly after it; a dropped group's stage commissioned again
when every fix it held then is in another group is refused, with nothing to build.

**A kind at the self-start.** A commission the self-start asks for with no kind chooses
one under the lock (`start_kinds.choose`): the start kind a lead set ahead, else the
round's kind, else the round setting `start_kind`, passing over each that can't be given,
and with none it goes in with no kind. The rule on a kind at another level than the
round's (`other_level_unmet`) is not run for a chosen kind, and `wait` reads as `below`.

**A stage on hold** (`on_hold`) is commissioned like any other, and the commission
releases it: a hold of its own by the log's order, and its project's by `project_hold`,
the pointer of that hold, which the event then carries. A commission the self-start asks
for (`self_start`) releases nothing: it is refused for a stage on hold
(`SelfStartHeld`), read under the round's and the project's locks, and where the
project's log can't be read (`SelfStartProjectUnreadable`).

**Again after a drop.** A dropped build counts for nothing: its stage is commissioned
again under the same id, with `existing` on the branch the drop kept or on a fresh
branch once that one is deleted. Its worktree, if kept, is refused until it is gone.

**Its usage.** Once the write is done and the lock let go, usage is told of the new
build (`build_usage.after_write`): the repo's usual ranges as they stand are saved as its
guess. A usage that is missing or fails saves no guess and leaves the commission as it is.
"""

from __future__ import annotations

import os
import shlex
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import (acts, build_usage, builds, by_branch, claiming, commission_block,
               design_block, ending, finished, fix_step, folders, freezing, index,
               kind_guards, level_asks, levels, log, on_hold, open_builds, paths, places,
               pointers, private_files, sizing, skips, small_fixes, stages,
               start_kinds, stepping, steps, telling, tracing, versions, write)
from . import settings as own
from . import state as states
from .errors import BadArgument, Refused, RoundsError, Unmet, Unreadable
from .gitreads import Git, GitError

#: The step a flow has when it builds anything.
BUILD = "build"
#: The render settings `build.commissioned` records, beside `command_set`. What a picture
#: run needs of its machine (`memory_mib`, `workers`) is none of them: each run reads it
#: from the settings as they stand.
RECORDED_RENDER = ("enabled", "paths", "widths", "dark_widths", "pages", "max_pages")


@dataclass(frozen=True)
class Commissioned:
    """A build as `commission` made it: the round's `name`, the `stage`, its `repo`
    (the key as the projects list stores it), `branch`, `base` and `target`, its
    `worktree` and `scratch` folders, its `build` id, the `host` that made them, its
    `builder` and the go pointer `record`. `adopted` is true when the worktree was
    left by a stopped run of this commission. `event` is the event written; `block`
    is the commission block, read from the logs as they stood under the lock;
    `oversized` lists each slice this commission declared over the project's
    `slice_minutes`, as `{"stage", "slice", "minutes"}`, and `slice_minutes` is that
    limit as read now; `over_cap` names the stage when the frozen version it comes from
    declares it over the project's `stage_files` or `stage_packages`, or with no count
    while one is set, as `freezing.over_cap` gives it, and `caps` are those caps as read
    now; `failed` pairs each after-append callback that raised with what
    it raised; `brought` is each private file copied into the worktree, as the event
    records it. `caller` is the session the commission ran in, as `acts.caller` found
    it, and `act` the act's id, None when it found none."""

    name: str
    stage: str
    repo: str
    branch: str
    base: str
    target: str
    worktree: Path
    scratch: Path
    build: str
    host: str
    builder: str
    record: str | None
    adopted: bool
    event: dict
    block: commission_block.Block | None = None
    oversized: tuple[dict, ...] = ()
    slice_minutes: int | None = None
    over_cap: tuple[dict, ...] = ()
    caps: dict | None = None
    failed: tuple[tuple[Callable, Exception], ...] = ()
    brought: tuple[dict, ...] = ()
    caller: acts.Caller = acts.NO_SESSION
    act: str | None = None
    #: The `build.level` line a commission with a kind wrote, None without a kind.
    level: dict | None = None
    #: The level question this commission put (`asked` true) or named, None for none.
    question: str | None = None
    asked: bool = False
    #: How the level was reached, in words, None when the kind's level was given as is.
    why: str | None = None
    #: The lines printed below the block about the build's level.
    notes: tuple[str, ...] = ()

    @property
    def act_line(self) -> str | None:
        """The act's line, the last the verb prints, or None when the commission found
        no session and records no act."""
        if self.act is None:
            return None
        return acts.act_line(f"commissioned {self.stage} of {self.name}", self.act)


class SelfStartHeld(Refused):
    """A self-start commission refused by the stage's standing hold."""

    def __init__(self, unmet: Iterable[Unmet], *, hold: on_hold.Hold):
        self.hold = hold
        super().__init__(unmet)


class SelfStartProjectUnreadable(Refused):
    """A self-start commission refused because its project's log could not be read."""

    def __init__(self, unreadable: Unreadable):
        self.unreadable = unreadable
        super().__init__([Unmet(
            f"the project's log could not be read: {unreadable.reason}",
            unreadable.fix or "repair the project's log, then run the self-start again")])


@dataclass
class _Look:
    """What one reading of the round, under the lock, found: every unmet condition,
    and for a commission that may go ahead what it is made from."""

    unmet: list[Unmet] = field(default_factory=list)
    stage: str | None = None
    root: Path | None = None
    repo: str | None = None
    branch: str | None = None
    target: str | None = None
    base: str | None = None
    worktree: Path | None = None
    adopt: str | None = None
    #: Whether a folder at either place was refused.
    unmet_place: bool = False
    #: The stage this commission declares, in the form that declares one.
    declared: states.Stage | None = None
    #: The repo's private files, copied into the worktree.
    private: tuple[str, ...] = ()


@dataclass(frozen=True)
class Declaring:
    """What `commission` with no stage declares: the `repo` and `branch` of the build,
    its `slices`, each `{"id", "what", "minutes"}`, its `render_pages` and its
    `systems`."""

    repo: str
    branch: str
    slices: tuple[dict, ...] = ()
    render_pages: tuple[str, ...] = ()
    systems: tuple[str, ...] = ()


#: The word a printed commission line uses where it cannot name the round's kind.
KIND_WORD = "KIND"
#: The word a printed line uses for what a kind that names it unblocks.
UNBLOCKS_WORD = "REF"


@dataclass(frozen=True)
class PrintedKind:
    """The kind words a printed `moxi rounds commission` line carries.

    `words` is `--kind NAME`, plus `--unblocks REF` when that kind names what it
    unblocks, or `--kind KIND` when the round's kind can't be named. `kinds` is the
    sentence naming the configured kinds, set only beside `KIND`."""

    words: str
    kinds: str | None = None


def suggested_kind(state: states.State, *, settings,
                   kinds: dict[str, kind_guards.Kind]) -> kind_guards.Kind | None:
    """The configured round kind, when it still has a level and its ruling guard holds."""
    given = level_asks.round_kind(
        state, configured=levels.configured(settings), kinds=kinds)
    if given is None or given.level is None:
        return None
    known = kinds.get(given.kind)
    if known is not None and kind_guards.ruled(known, name=given.kind, state=state) is not None:
        return None
    return known


def printed_kind(state, *, settings, stage: str | None = None,
                 repo: str | None = None, env=None) -> PrintedKind:
    """The kind words for a commission of `stage` (or of a stage declared in `repo`).

    Names the round's kind when that kind is configured, still has a level, and the
    guards that can be read from the stage pass: `needs_ruling`, and `needs_target_red`
    when the stage's repo, or `repo`, is known. A kind that names what it unblocks is
    named with `--unblocks REF`. Anything else is `--kind KIND`, and, where kinds are
    configured, the sentence that lists them."""
    kinds = _configured_kinds(settings)
    if kinds is None:
        return PrintedKind(f"--kind {KIND_WORD}")
    known = suggested_kind(state, settings=settings, kinds=kinds)
    if known is None:
        return _placeholder(kinds)
    if repo is None and stage is not None:
        repo = next((one.repo for one in state.stages
                     if one.id == stage and one.repo), None)
    if known.needs_target_red and (
            repo is None or kind_guards.target_red(
                known, repo, settings=settings, env=env) is not None):
        return _placeholder(kinds)
    words = f"--kind {_token(known.name)}"
    if known.names_unblocked:
        words = f"{words} --unblocks {UNBLOCKS_WORD}"
    return PrintedKind(words)


def with_kind(command: str, state, *, settings, stage: str | None = None,
              repo: str | None = None, env=None) -> str:
    """`command` followed by the kind words `printed_kind` gives, the finished line's
    option while the typed command would refuse without it (`finished.typed_option`),
    and the kinds sentence on the same line when there is one."""
    told = printed_kind(state, settings=settings, stage=stage, repo=repo, env=env)
    return _beside(command, replace(told, words=f"{told.words}"
                                    f"{finished.typed_option(state)}"))


def _configured_kinds(settings) -> dict[str, kind_guards.Kind] | None:
    # Settings from a load has no .get; a test's partial dict may have no kinds key.
    try:
        table = settings["kinds"]
    except (KeyError, TypeError):
        return None
    if not hasattr(table, "items") or not table:
        return None
    return kind_guards.configured(settings)


def _kinds_sentence(kinds: dict[str, kind_guards.Kind]) -> str:
    listed = ", ".join(
        f"{kind.name} ({kind.level})" + (f": {kind.doc}" if kind.doc else "")
        for kind in kinds.values())
    return f"the kinds are: {listed}"


def _placeholder(kinds: dict[str, kind_guards.Kind]) -> PrintedKind:
    return PrintedKind(f"--kind {KIND_WORD}", _kinds_sentence(kinds))


def _beside(command: str, told: PrintedKind) -> str:
    line = f"{command} {told.words}"
    if told.kinds:
        return f"{line}; {told.kinds}"
    return line


def _token(name: str) -> str:
    quoted = shlex.quote(name)
    return name if quoted == name else quoted


def other_level_unmet(kind: str, known: kind_guards.Kind,
                      given: level_asks.RoundKind | None, reason: str | None,
                      again: str) -> Unmet | None:
    """The unmet condition of a kind at another level than the round's, with no reason;
    its fix is `again` with `--reason TEXT`.

    The round's own kind needs none, and so does a kind at the round's level, a round
    with no kind or no level, and a reason already given."""
    if (given is None or given.level is None or given.kind == kind
            or known.level == given.level
            or (reason is not None and str(reason).strip())):
        return None
    return Unmet(
        f"kind {kind} gives {known.level}, and the round's kind {given.kind} goes in "
        f"at {given.level}: a kind at another level needs --reason TEXT",
        f"{again} --reason TEXT")


def commission(name: str, stage_id: str | None = None, *, builder: str, by: str,
               repo: str | None = None, branch: str | None = None,
               slices: Sequence[tuple[str, str, int]] = (),
               render_pages: Sequence[str] = (), systems: Sequence[str] = (),
               record: str | None = None, existing: bool = False, settings=None, wait_s: float = write.WAIT_S,
               at: str | None = None, env=None,
               caller_: acts.Caller | None = None,
               self_start: bool = False, kind: str | None = None, rank=None,
               unblocks: str | None = None, reason: str | None = None,
               finished_line: str | None = None, comms=telling.LOAD) -> Commissioned:
    """Commission the stage `stage_id` of the round `name`, `<project>/<slug>`; or, with
    no stage, declare one as it is commissioned.

    - `repo` and `branch`: with no stage, the project the build is in, by key, and its
      branch; `slices`: with no stage, each worker's piece of it as `(id, what,
      minutes)`; `render_pages`: with no stage, the pages its build's shots always take
      in, each `<module>[:<route>]`; `systems`: with no stage, the systems its fix
      targets, each of `settings.SYSTEMS`. All five are refused with a stage.
    - `builder`: who builds it; `by`: who commissions it, the event's actor.
    - `record`: the pointer to the operator's go, when there was one.
    - `existing`: build on a branch that is already there, in place of cutting one.
    - `settings`: rounds' settings as `settings.load()` gives them, read now when left
      out; `wait_s`: how long to wait for the round's lock; `at`: the event's time.
    - `caller_`: stands in for the session turns finds above this command
      (`acts.caller`). Where it finds one, the event records it as `started_in`, with a
      new act id.
    - `self_start`: the self-start commissions it, which the event records, so that a
      later pass can finish a start that was cut off. A stage on hold then refuses the
      commission, which otherwise releases it. With no `kind`, the kind is chosen in the
      gate that places the level, from the log as it reads under the lock
      (`start_kinds.choose`), and the build then goes in as with that kind given, at the
      kind's own rank, with the start kind's `reason` recorded as the commission's; the
      event records where the kind came from (`kind_from`) and each kind passed over
      (`passed_over`). A kind that can't be given leaves the build with no kind. A level
      that asks reads `wait` as `below` here, so the self-start is never refused for its
      kind.
    - `kind`: the build's kind, a configured one; with None the build has no kind and
      no level on record, as before kinds. `rank` (from -99 to 99, else the kind's),
      `unblocks` (what a kind that names it unblocks) and `reason` (the lead's, in
      words) go only with a kind. `reason` is demanded when the kind's level differs
      from the level the round's kind goes in at, and recorded whenever it is given;
      the round's own kind needs none. The kind's guards run once the
      stage is found and may be commissioned (`kind_guards.refusals`), and the build goes
      in at the level `level_asks.kind_placed` gives, written in `build.commissioned`
      and in a `build.level` line after it in the same append. A level that asks puts its
      question, or names the open one; under `unanswered` `wait` the commission makes
      nothing, writes the question alone where none is open, and is refused naming it.
    - `finished_line`: the round's finished line, one sentence or `quiet`
      (`finished.problem`), recorded with the build. Without it a round's first
      commission records the design's `finished_line`, or that the sentence is
      missing, and goes ahead: only the typed command refuses for want of one
      (`finished.typed_unmet`). A commission that records it missing asks the
      round's lead and the queue keeper for it once (`finished.ask`), through `comms`,
      comms' API (`telling.LOAD` loads it, None sends nothing).

    Raises `BadArgument` for a builder with no name, for a stage given with a repo,
    branch, slices, render pages or systems, for no stage without both a repo and a
    branch, for a slice that can't be one, for a render page that is not
    `<module>[:<route>]` or is given twice, and for a system that is none of
    `settings.SYSTEMS` or is given twice, `BadName`, `UnknownProject`,
    `NoFolder` or `NoRound` for a round that can't be found, `Refused` with every
    condition that does not hold (with `self_start`, `SelfStartHeld` for a stage on hold
    and `SelfStartProjectUnreadable` for a project's log that can't be read), and
    `RoundsError` when git or the file system fails to make a folder. A refusal makes
    nothing and writes nothing. A slice declared
    here over the project's `slice_minutes` is recorded as given, and named in
    `Commissioned.oversized`, as a freezing names one. A stage the design declared over
    the project's stage caps is commissioned all the same, and named in
    `Commissioned.over_cap`."""
    if not isinstance(builder, str) or not builder.strip():
        raise BadArgument("the build has no builder", "name who builds it: --builder NAME")
    if kind is None:
        alone = [flag for flag, value in (("--rank", rank), ("--unblocks", unblocks),
                                          ("--reason", reason)) if value is not None]
        if alone:
            raise BadArgument(f"{', '.join(alone)} goes with a kind, and no --kind is given",
                              "give it with --kind KIND")
    elif not isinstance(kind, str) or not kind.strip():
        raise BadArgument("the kind given is blank", "give --kind KIND, a configured kind")
    if finished_line is not None:
        finished_line = finished.checked(finished_line, f"give {finished.OPTION} TEXT, "
                                         f"one line of at most {finished.MOST} "
                                         f"characters, or {finished.QUIET}")
    settings = own.load() if settings is None else settings
    declaring = _declaring(name, stage_id, repo=repo, branch=branch, slices=slices,
                           render_pages=render_pages, systems=systems, settings=settings)
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    round_dir = home.round_dir(slug)
    if declaring is None:
        again = f"moxi rounds commission {name} {stage_id} --builder {builder}"
    else:
        again = shlex.join([
            "moxi", "rounds", "commission", name, "--repo", declaring.repo, "--branch",
            declaring.branch, "--builder", builder,
            *(word for one in declaring.slices
              for word in ("--slice", f"{one['id']}={one['what']}", "--minutes",
                           str(one["minutes"]))),
            *(word for page in declaring.render_pages
              for word in ("--render-page", page)),
            *(word for system in declaring.systems for word in ("--system", system))])
    if existing:
        again += " --existing"
    if finished_line is not None:
        again += f" {finished.OPTION} {shlex.quote(finished_line)}"
    for flag, value in (("--kind", kind), ("--rank", rank), ("--unblocks", unblocks),
                        ("--reason", reason)):
        if value is not None:
            again += f" {flag} {shlex.quote(str(value))}"
    caller_ = acts.caller() if caller_ is None else caller_
    act = acts.new_act() if caller_.has_session else None
    looked: dict[int, _Look] = {}
    blocked: on_hold.Hold | None = None
    kind_noted = False

    def note_kind(view) -> None:
        # The retry command names a kind once the round is read: the round's kind
        # where its guards pass, else KIND. A kind the caller gave is already on it.
        nonlocal again, kind_noted
        if kind_noted:
            return
        kind_noted = True
        if kind is not None:
            return
        again += " " + printed_kind(
            view.state, settings=settings, stage=stage_id,
            repo=None if declaring is None else declaring.repo, env=env).words

    def look(view) -> _Look:
        # One look for one reading of the log: each gate and the act speak of it.
        note_kind(view)
        if id(view) not in looked:
            looked[id(view)] = _look(view, name=name, round_dir=round_dir, stage_id=stage_id,
                                     declaring=declaring, builder=builder, by=by,
                                     existing=existing, settings=settings, again=again,
                                     env=env, kind=kind)
        return looked[id(view)]

    def ready(view):
        return look(view).unmet

    def self_start_clear(view):
        # Read here, under the locks the write holds, so no hold is marked in between.
        nonlocal blocked
        if not self_start:
            return None
        found = look(view)
        if found.stage is None:
            return None
        blocked = on_hold.of(view.state, view.project_state, found.stage)
        if blocked is None:
            return None
        return Unmet(
            f"{found.stage} is {on_hold.WORDS}: {on_hold.said(blocked.data())}",
            f"moxi rounds mark {name} {found.stage} --release --record PTR")

    def has_a_pointer(view):
        note_kind(view)
        if record is None:
            return None
        return pointers.unmet(record, f"{again} --record PTR",
                              names="where the operator gave the go")

    def has_a_fix_left(view):
        # Read under the project's lock, so no claim takes the last fix in between.
        if not a_groups:
            return None
        return _no_fix_left(view, home, name)

    def not_a_small_fix(view):
        stage = stages.find(view.state, stage_id) if declaring is None else declaring
        return small_fixes.commission_unmet(
            view.state, name=name, project=home.project, settings=settings,
            stage_id=stage_id,
            repo=look(view).repo or (None if stage is None else stage.repo))

    level: dict = {}
    chosen: dict = {}

    def placing(view):
        # The kind's guards and its level, once the stage is found and may be
        # commissioned; under `wait`, the question it puts instead of the build. A
        # self-start given no kind chooses one here, from the log as it reads under
        # the lock.
        level.clear()
        chosen.clear()
        found = look(view)
        if found.unmet or found.stage is None:
            return None
        state = (view.state if found.declared is None
                 else stages.with_stage(view.state, found.declared))
        use_kind, use_unblocks, use_reason = kind, unblocks, reason
        if kind is None and self_start:
            picked = start_kinds.choose(state, found.stage, name=name, project=home.project,
                                        settings=settings, env=env)
            chosen.update(picked=picked)
            use_kind, use_unblocks, use_reason = picked.kind, picked.unblocks, picked.reason
        if use_kind is None:
            return None
        kinds = kind_guards.configured(settings)
        known = kinds.get(use_kind)
        if chosen:
            # The choice ran the kind's guards; no lead is there to give a reason.
            unmet = []
        else:
            unmet = kind_guards.refusals(kind, name=name, state=state, stage=found.stage,
                                         unblocks=unblocks, rank_value=rank,
                                         settings=settings, env=env)
            if known is not None:
                given = level_asks.round_kind(
                    state, configured=levels.configured(settings), kinds=kinds)
                other = other_level_unmet(kind, known, given, reason, again)
                if other is not None:
                    unmet.append(other)
        if unmet:
            return unmet
        configured = levels.configured(settings)
        base = {"stage": found.stage, "kind": use_kind, "by": by}
        for key, value in (("unblocks", use_unblocks), ("reason", use_reason)):
            if value is not None:
                base[key] = value
        placed = level_asks.kind_placed(
            state, found.stage, kind=known, configured=configured, kinds=kinds,
            rank=int(str(rank).strip()) if rank is not None else known.rank, base=base,
            reason=use_reason, settings=settings, env=env, wait_reads_below=self_start)
        waits = placed.fields is None
        question, put = None, None
        if placed.asked is not None:
            question = level_asks.open_question(view.state, placed.asked.name)
        if question is None and placed.asked is not None:
            origin = record
            if origin is None and not (waits and found.declared is not None):
                origin = pointers.build_origin(found.stage, found.base)
            if origin is None:
                return Unmet(f"kind {use_kind} gives {placed.asked.name}, which waits for the "
                             "operator's answer, and a stage declared here is not "
                             "declared while it waits, so the question needs a pointer",
                             f"{again} --record PTR")
            put = level_asks.question_entry(
                view.state, name=name,
                stage=None if waits and found.declared is not None else found.stage,
                level=placed.asked, configured=configured, kind=use_kind, origin=origin,
                by=by, at=at)
        if waits and question is not None:
            return Unmet(f"kind {use_kind} gives {placed.asked.name}, which waits for the "
                         f"operator's answer to {question.id}, so nothing is "
                         "commissioned yet", f"after a yes to {question.id}: {again}")
        line = None if waits else dict(placed.fields)
        asked = (question.id if question is not None
                 else put.fields["id"] if put is not None
                 else None if line is None else line.get("asked"))
        if line is not None and asked is not None:
            line["asked"] = asked
        level.update(line=line, put=put, asked=asked, why=placed.why, kind=use_kind)
        return None

    def make(view) -> tuple[str, Path, bool]:
        if level and level["line"] is None:
            return None
        found = look(view)
        build_id = found.adopt or places.new_build_id()
        names = {"round": name, "stage": found.stage, "repo": found.repo,
                 "branch": found.branch}
        if found.adopt is None:
            _add_worktree(found, existing=existing)
            git_dir = places.worktree_git_dir(found.worktree)
            if git_dir is None:
                raise RoundsError(f"git made no worktree at {found.worktree}",
                                  f"look at {found.worktree}, remove it, then: {again}")
            _mark(git_dir / places.WORKTREE_MARKER, places.marker(build_id, **names),
                  again)
        brought = private_files.bring(
            found.root, found.worktree, found.private, branch=found.branch,
            is_new_branch=not existing, again=again)
        scratch = places.scratch_place(found.repo, found.branch, build_id, env)
        if not (found.adopt is not None and _is_own_scratch(scratch, build_id, names)):
            _make_scratch(scratch, places.marker(build_id, **names), again)
        return build_id, scratch, found.adopt is not None, brought

    def event(view, result) -> list[write.Entry]:
        if result is None:
            # Under `wait`: the question alone, and the commission refused after it.
            return [level["put"]]
        found = look(view)
        build_id, scratch, _adopted, brought = result
        entries = [] if not level or level["put"] is None else [level["put"]]
        if found.declared is not None:
            stage = found.declared
            declared = {
                "id": stage.id, "repo": stage.repo, "branch": stage.branch, "after": [],
                "slices": [dict(one) for one in stage.slices]}
            if stage.render_pages:
                declared["render_pages"] = list(stage.render_pages)
            if stage.systems:
                declared["systems"] = list(stage.systems)
            entries.append(write.Entry("stage.declared", declared))
        fields = {"stage": found.stage, "repo": found.repo, "branch": found.branch,
                  "base": found.base, "target": found.target,
                  "worktree": places.contract_home(found.worktree),
                  "scratch": places.contract_home(scratch),
                  "builder": builder, "host": places.host(), "build": build_id,
                  "render": _recorded_render(settings, found.repo)}
        if record is not None:
            fields["record"] = record
        if brought:
            fields["brought"] = brought
        started = claiming.started_in(caller_, act) if act is not None else None
        if started is not None:
            fields["started_in"] = started
        if self_start:
            fields["self_start"] = True
        hold = on_hold.of(view.state, view.project_state, found.stage)
        if hold is not None and hold.whose == on_hold.PROJECT:
            fields["project_hold"] = hold.record
        picked = chosen.get("picked")
        told = finished.at_commission(view.state, given=finished_line, by=by,
                                      self_start=self_start)
        if not level:
            if picked is not None and picked.passed_over:
                fields["passed_over"] = [dict(one) for one in picked.passed_over]
            return [*entries, write.Entry("build.commissioned", fields), *told]
        line = {**level["line"], "build": build_id}
        fields["kind"] = level["kind"]
        for key in ("level", "as_set", "rank", "unblocks", "reason"):
            if line.get(key) is not None:
                fields[key] = line[key]
        if picked is not None:
            fields["kind_from"] = picked.came_from
            if picked.passed_over:
                fields["passed_over"] = [dict(one) for one in picked.passed_over]
        return [*entries, write.Entry("build.commissioned", fields),
                write.Entry(levels.LEVEL, line), *told]

    where = write.Where(home.project, home.rounds_dir, slug)
    a_groups = _is_a_groups(where)
    try:
        written = write.record(
            where, by=by,
            gates=[ending.takes_new_work(name, "a new build"), ready, has_a_pointer,
                   self_start_clear, not_a_small_fix, has_a_fix_left, placing],
            act=make, event=event, with_project=self_start or a_groups, wait_s=wait_s,
            at=at)
    except Refused as exc:
        if blocked is not None:
            raise SelfStartHeld(exc.unmet, hold=blocked) from None
        raise
    except Unreadable as exc:
        if self_start and exc.file == where.project_log:
            raise SelfStartProjectUnreadable(exc) from None
        raise
    if written.result is None:
        asked = level["put"].fields["id"]
        raise Refused([Unmet(
            f"kind {level['kind']} gives a level that waits for the operator's answer: asked the "
            f"operator as {asked}, and nothing is commissioned yet",
            f"after a yes to {asked}: {again}")])
    one = next(event for event in written.events if event["type"] == "build.commissioned")
    if any(event["type"] == finished.EVENT and event.get("missing")
           for event in written.events):
        # It went ahead without a sentence: its lead and the queue keeper are asked once.
        finished.ask(name, by=by, settings=settings, comms=comms)
    build_usage.after_write(name, written.events, written.round_events)
    if act is not None:
        acts.start_settler(name=name, stage=one["stage"], build=one["build"], act=act,
                           verb="commission", caller_=caller_)
    # The state the block is read from is the log as it stood under the lock with
    # this verb's own events: a stage declared here is in it.
    after = states.fold([*written.view.events, *written.events])
    worktree = Path(places.expand_home(one["worktree"]))
    scratch = Path(places.expand_home(one["scratch"]))
    made = commission_block.block(
        after, written.view.project_state, name=name, stage=one["stage"],
        repo=one["repo"], branch=one["branch"], base=one["base"], target=one["target"],
        worktree=worktree, scratch=scratch, settings=settings,
        brought=one.get("brought") or (), level=commission_block.level_of(one),
        others=tracing.rounds_of(home.project, home.rounds_dir))
    limit = own.round_setting(settings, home.project, sizing.LIMIT)
    declared = [event for event in written.events if event["type"] == "stage.declared"]
    caps = freezing.stage_caps(settings, home.project)
    return Commissioned(
        name=name, stage=one["stage"], repo=one["repo"], branch=one["branch"],
        base=one["base"], target=one["target"], worktree=worktree,
        scratch=scratch, build=one["build"], host=one["host"],
        builder=builder, record=record, adopted=written.result[2], event=one,
        block=made, oversized=freezing.oversized({"stage": declared}, limit),
        slice_minutes=limit,
        over_cap=freezing.over_cap({"stage": _as_frozen(after, one["stage"])}, caps),
        caps=caps, failed=written.failed,
        brought=tuple(one.get("brought") or ()), caller=caller_, act=act,
        level=level.get("line") and {**level["line"], "build": one["build"]},
        question=level.get("asked"), asked=bool(level.get("put")), why=level.get("why"),
        notes=() if self_start else _notes(after, name=name, stage=one["stage"],
                                            kind=kind, level=level, settings=settings))


def _is_a_groups(where: write.Where) -> bool:
    """Whether the round at `where` was opened by a small fixes' group, read from its
    opening, which never changes; False for a log that can't be read, which the write
    then refuses."""
    try:
        events = log.read(where.round_log)
    except RoundsError:
        return False
    opened = small_fixes.opened_event(states.fold(events))
    return opened is not None and isinstance(opened.get(small_fixes.OPENED_GROUP), list)


def _no_fix_left(view, home: folders.Home, name: str) -> Unmet | None:
    """What refuses the commission of the group's round `name` whose build was dropped
    when every fix it held then is in another group now, read from the project's log as
    `view` holds it; None otherwise."""
    listed = small_fixes.fold(view.project_events,
                              lambda round_name: small_fixes.outcome(home, round_name))
    claim = next((one for one in reversed(listed.claims) if one.round_name == name), None)
    if claim is None or claim.outcome != small_fixes.DROPPED:
        return None
    if any(one.dropped_from == name for one in listed.fixes):
        return None
    return Unmet("every small fix of this group is in another group now, so it has nothing "
                 "to build", f"moxi rounds drop {name} --by lead --record PTR")


def _notes(state: states.State, *, name: str, stage: str, kind: str | None,
           level: dict, settings) -> tuple[str, ...]:
    """What is printed below the block about the build's level: the question put or
    named, in `mark`'s words, or how an agreed level was reached; with no kind in a
    round that has one, the round's kind and the command that gives it."""
    if kind is None:
        given = level_asks.round_kind(state, configured=levels.configured(settings),
                                      kinds=kind_guards.configured(settings))
        if given is None:
            return ()
        level_words = "" if given.level is None else f" ({given.level})"
        return (f"the round's kind is {given.kind}{level_words}, and this build has no kind: "
                f"moxi rounds mark {name} {stage} --kind {given.kind} --reason TEXT",)
    line = level.get("line") or {}
    if level.get("asked") is not None:
        put = "asked the operator as" if level.get("put") else "the operator's question is open:"
        return (f"{put} {level['asked']}; {level.get('why')}",)
    if line.get("agreed") is not None and level.get("why"):
        return (f"agreed: {line['agreed']}; {level['why']}",)
    return ()


def _recorded_render(settings, repo: str) -> dict:
    """The render settings a commission of a build in the project `repo` records: each
    of `RECORDED_RENDER` as the project reads it now, `command_set`, whether its render
    table gives a command, and `config_keys`, the names of the keys that table sets,
    sorted (empty where the project has no render table)."""
    found = own.render_settings(settings, repo)
    table = own.project_table(settings, repo).get(own.RENDER_KEY)
    return {**{key: found[key] for key in RECORDED_RENDER},
            "command_set": own.has_render_command(settings, repo),
            "config_keys": sorted(str(key) for key in table)
            if isinstance(table, Mapping) else []}


def _as_frozen(state: states.State, stage_id: str) -> list[dict]:
    """The stage as the newest frozen version that declares it gave it, as a one-entry
    list, or empty for a stage no version declares: one a commission declared has no
    count."""
    stage = stages.find(state, stage_id)
    if stage is None or stage.version is None:
        return []
    for version in reversed(state.versions):
        for entry in version.declared.get(states.STAGE) or ():
            if isinstance(entry, dict) and entry.get("id") == stage_id:
                return [entry]
    return []


# -- what is read under the lock ---------------------------------------------------------

def _declaring(name: str, stage_id: str | None, *, repo: str | None, branch: str | None,
               slices: Sequence[tuple[str, str, int]],
               render_pages: Sequence[str] = (),
               systems: Sequence[str] = (), settings) -> Declaring | None:
    """What the form with no stage declares, or None for the form that names one.
    Raises `BadArgument` for a mix of the two forms, a slice that can't be one, a
    render page that is no page's name or is given twice, and a system that is none a
    stage may target or is given twice."""
    if stage_id is not None:
        if repo is not None or branch is not None or slices or render_pages or systems:
            told = printed_kind(states.State(), settings=settings)
            fix = (f"moxi rounds commission {name} {stage_id} --builder NAME "
                   f"{told.words}, or leave the stage out to declare one")
            if told.kinds:
                fix = f"{fix}; {told.kinds}"
            raise BadArgument(
                f"{stage_id} is a stage of the plan, and --repo, --branch, --slice, "
                "--render-page and --system declare a stage of their own", fix)
        return None
    if not repo or not branch:
        told = printed_kind(states.State(), settings=settings)
        left = (f"moxi rounds commission {name} --repo KEY --branch NAME --builder "
                f"NAME {told.words}")
        right = f"moxi rounds commission {name} B<n> --builder NAME {told.words}"
        fix = f"{left}, or name a stage of the plan: {right}"
        if told.kinds:
            fix = f"{fix}; {told.kinds}"
        raise BadArgument(
            "no stage is named, so the stage is declared here, and that needs both "
            "the repo and the branch", fix)
    found: list[dict] = []
    for slice_id, what, minutes in slices:
        if not isinstance(slice_id, str) or not design_block.SLICE_ID.fullmatch(slice_id):
            raise BadArgument(f"{slice_id!r} is no slice id: letters, digits, '.', '_' "
                              "and '-', starting with a letter or digit",
                              "--slice ID=TEXT, as --slice 1a=the log")
        if any(one["id"] == slice_id for one in found):
            raise BadArgument(f"the slice {slice_id} is given twice",
                              "give each slice once, under an id of its own")
        if not isinstance(what, str) or not what.strip() or "\n" in what:
            raise BadArgument(f"the slice {slice_id} says nothing it builds",
                              f"--slice {slice_id}=TEXT, one line")
        if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 1:
            raise BadArgument(f"the slice {slice_id} is given {minutes!r} minutes, and "
                              "a slice is given a whole number of minutes, 1 or more",
                              f"--slice {slice_id}=TEXT --minutes N")
        found.append({"id": slice_id, "what": what.strip(), "minutes": minutes})
    pages: list[str] = []
    for page in render_pages:
        problem = own.page_problem(page)
        if problem is not None:
            raise BadArgument(f"the render page {problem}",
                              f"--render-page PAGE, each {own.PAGE_FORM}, as "
                              "--render-page rounds")
        if page in pages:
            raise BadArgument(f"the render page {page} is given twice",
                              "give each page once")
        pages.append(page)
    targets: list[str] = []
    for system in systems:
        problem = own.system_problem(system)
        if problem is not None:
            raise BadArgument(f"the system {problem}",
                              f"--system SYSTEM, each {' or '.join(own.SYSTEMS)}, as "
                              f"--system {own.SYSTEMS[0]}")
        if system in targets:
            raise BadArgument(f"the system {system} is given twice",
                              "give each system once")
        targets.append(system)
    return Declaring(repo=repo, branch=branch, slices=tuple(found),
                     render_pages=tuple(pages), systems=tuple(targets))


def _look(view, *, name: str, round_dir: Path, stage_id: str | None,
          declaring: Declaring | None, builder: str, by: str, existing: bool,
          settings, again: str, env, kind: str | None = None) -> _Look:
    found = _Look()
    state = view.state
    show = f"moxi rounds show {name}"
    if not stepping.has_step(state, BUILD):
        flow = stepping.current(state).name
        found.unmet.append(Unmet(
            f"the flow {flow} of {name} has no {BUILD} step, so nothing in it is "
            "built; a flow that has one is the lead's to move it to",
            f"moxi rounds mark {name} --flow NAME"))
        return found
    if declaring is not None:
        stage = _to_declare(found, state, name=name, declaring=declaring,
                            builder=builder, by=by, settings=settings)
        if stage is None:
            return found
        found.declared = stage
        state = stages.with_stage(state, stage)
        stage_id = stage.id
    stage = stages.find(state, stage_id)
    found.stage = stage_id
    if stage is None:
        found.unmet.append(Unmet(f"{stage_id} is not a stage of {name}", show))
        return found
    if stages.state_of(state, stage_id) == stages.LEFT:
        found.unmet.append(Unmet(
            f"{stage_id} left the plan of {name}, and a stage that left does not come "
            "back: the same work planned again takes a new id", show))
        return found
    if stage.round is not None:
        found.unmet.append(Unmet(
            f"{stage_id} stands for the round {stage.round}, which is run as a round "
            "of its own and has no build", f"moxi rounds next {stage.round}"))
        return found
    step = steps.one(state, steps.COMMISSION, stage_id, name=name,
                     register=view.project_state)
    if step is not None and step.state == steps.DONE:
        started = next((event for event in reversed(state.history)
                        if event["type"] == "build.commissioned"
                        and event.get("stage") == stage_id), {})
        found.unmet.append(Unmet(
            f"{stage_id} has a build that is open or finished, and a stage is built by "
            "one build at a time",
            f"moxi rounds mark {name} {stage_id} --kind {shlex.quote(kind)} --reason TEXT"
            if kind is not None and started.get("self_start") else show))
        return found
    if step is not None:
        waits = list(step.waits)
        if found.declared is not None:
            # A question holds a stage the moment it is declared, and nothing records a
            # skip of a stage that is not declared: say the operator's ways past it.
            held = set(steps.held_by(state, stage_id, name=name))
            waits = [one for one in waits if one not in held]
            waits += steps.held_unbuilt(state, stage_id, name=name)
        found.unmet += waits
    if (stepping.has_step(state, steps.DESIGN)
            and not skips.is_skipped(state, steps.DESIGN)
            and versions.current(state) is not None):
        moved = versions.unchanged(state, round_dir, name)
        if moved is not None:
            found.unmet.append(moved)
    found.unmet += _git(found, view, name=name, stage=stage, existing=existing,
                        settings=settings, again=again, env=env)
    if stage.systems and found.repo is not None:
        from . import system_check

        found.unmet += [Unmet(reason, fix) for reason, fix in system_check.unreadable(
            settings, found.repo, stage.systems)]
    return found


def _to_declare(found: _Look, state: states.State, *, name: str,
                declaring: Declaring, builder: str, by: str,
                settings) -> states.Stage | None:
    """The stage the form with no stage declares, or None with what refuses it in
    `found`."""
    if stepping.has_step(state, stages.VERIFIES):
        found.unmet.append(Unmet(
            f"the flow {state.flow} of {name} verifies its design, so each of its "
            "stages is declared in the design and commissioned by its id",
            f"give {versions.DESIGN_FILE} a [[stage]] for it, then moxi rounds fold "
            f"{name}"))
        return None
    try:
        repo, _root = folders.root(declaring.repo)
    except RoundsError as exc:
        found.unmet.append(Unmet(exc.reason, exc.fix or "moxi projects list"))
        return None
    unbuilt = stages.unbuilt_in(state, repo)
    if unbuilt is not None:
        found.unmet.append(Unmet(
            f"{unbuilt.id} is a stage of {name} in {repo} with no open or finished "
            "build, and a declared stage is commissioned by its id: a second stage "
            "would be the same work twice",
            with_kind(f"moxi rounds commission {name} {unbuilt.id} --builder {builder}",
                      state, settings=settings, stage=unbuilt.id)))
        return None
    return states.Stage(id=stages.next_id(state), repo=repo, branch=declaring.branch,
                        round=None, after=(), slices=declaring.slices, why=None,
                        version=None, actor=by, at="",
                        render_pages=declaring.render_pages, systems=declaring.systems)


def _git(found: _Look, view, *, name: str, stage, existing: bool, settings, again: str,
         env) -> list[Unmet]:
    """What git and the folders say of the build: its target and base, its branch, and
    what is at the worktree's place. Fills `found` as it goes."""
    try:
        repo, root = folders.root(stage.repo)
    except RoundsError as exc:
        return [Unmet(exc.reason, exc.fix or "moxi projects list")]
    found.repo, found.root, found.branch = repo, root, stage.branch
    git = Git(root)
    try:
        return _read_git(found, git, view, name=name, stage=stage, existing=existing,
                         settings=settings, again=again, env=env)
    except GitError as exc:
        return [Unmet(exc.reason, exc.fix or again)]


def _read_git(found: _Look, git: Git, view, *, name: str, stage, existing: bool,
              settings, again: str, env) -> list[Unmet]:
    unmet: list[Unmet] = []
    repo, branch = found.repo, found.branch
    config = paths.LAYOUT.config_file(env)
    set_into = f"set into in [projects.{repo}] of {config} to the branch builds land on"
    if not git.is_branch_name(branch):
        return [Unmet(f"{branch!r}, the branch of {stage.id}, is not a name git takes "
                      "for a branch; different work is a new stage",
                      f"moxi rounds show {name}")]
    holders, _unread = by_branch.open_on(repo, branch, settings=settings)
    if holders:
        holder = holders[0]
        return [Unmet(f"the branch {branch} of {repo} is the branch of the open build "
                      f"{holder.stage} of {holder.round}, and a repo's branch has one "
                      "open build at a time: that build is finished or dropped from "
                      "its own round first", f"moxi rounds show {holder.round}")]
    open_now: open_builds.OpenBuilds | None = None

    def opened() -> open_builds.OpenBuilds:
        nonlocal open_now
        if open_now is None:
            open_now = open_builds.read(repo, settings=settings)
        return open_now

    if not git.has_commit():
        # Read before the target: with no commit no branch exists, whether `into`
        # names one or the root's own unborn branch is read, so setting it mends
        # nothing.
        return [Unmet(f"the repo of {repo} at {found.root} has no commit, so there is "
                      "nothing to cut a build's branch from",
                      first_commit_line(found.root))]
    target = own.build_setting(settings, repo, "into")
    if target is None:
        checked = git.checked_out()
        if checked is None:
            return [Unmet(f"{repo} sets no into, and its root {found.root} has a "
                          "detached head, so nothing says which branch builds land on",
                          set_into)]
        holder = next((one for one in opened().builds
                       if one.build.branch == checked), None)
        if holder is not None:
            return [Unmet(f"{repo} sets no into, and its root has {checked} checked "
                          f"out, the branch of the open build {holder.build.stage} of "
                          f"{holder.round}, which is no target", set_into)]
        target = checked
    base = git.branch(target)
    if base is None:
        return [Unmet(f"the target branch {target} of {repo} is not in the repo",
                      set_into)]
    found.target, found.base = target, base
    found.worktree = places.worktree_place(settings, repo, branch, env)
    unmet += _at_the_place(found, view, name=name, stage=stage, again=again, env=env)
    tip = git.branch(branch)
    if found.adopt is not None:
        moved = _adopted_base(found, git, tip, again=again)
        if moved is not None:
            return [*unmet, moved]
    if found.adopt is None and not found.unmet_place:
        if tip is not None and not existing:
            unmet.append(Unmet(
                f"the branch {branch} is in {repo} already; a build cuts its own branch "
                "from the target, or takes one that is there with --existing",
                f"{again} --existing"))
        if tip is None and existing:
            unmet.append(Unmet(f"--existing names the branch {branch}, which is not in "
                               f"{repo}", again.replace(" --existing", "")))
    if existing and tip is not None:
        unmet += _shares(found, git, name=name, stage=stage, opened=opened,
                         settings=settings, again=again)
    found.private = tuple(private_files.listed(settings, repo))
    checks_out = tip if (found.adopt is not None or existing) else found.base
    if found.private and checks_out is not None:
        unmet += private_files.unmet(git, found.private, checks_out, repo=repo,
                                     again=again)
    return unmet


def first_commit_line(root: str | os.PathLike) -> str:
    """The command that makes the first commit of the repo at `root`, an empty one, the
    folder quoted for the shell of the platform."""
    return f'git -C {fix_step.quoted(str(root))} commit --allow-empty -m "First commit"'


def _at_the_place(found: _Look, view, *, name: str, stage, again: str,
                  env) -> list[Unmet]:
    """What is at the worktree's place: nothing; the worktree of this commission's own
    stopped run, which is adopted (`found.adopt`); or a folder that is refused."""
    place = found.worktree
    if not os.path.lexists(place):
        return []
    fix = f"look at {place}, remove it if nothing in it is wanted, then: {again}"
    marker = places.worktree_marker(place)
    recorded = {event.get("build") for event in view.state.history
                if event["type"] == "build.commissioned"}
    if marker is None:
        found.unmet_place = True
        return [Unmet(f"{place} is there and holds no marker of a build: rounds never "
                      "takes or removes a folder it can't tell it made", fix)]
    if (marker.names(round=name, stage=stage.id, repo=found.repo, branch=found.branch)
            and marker.build not in recorded):
        found.adopt = marker.build
        scratch = places.scratch_place(found.repo, found.branch, marker.build, env)
        names = {"round": name, "stage": stage.id, "repo": found.repo,
                 "branch": found.branch}
        if os.path.lexists(scratch) and not _is_own_scratch(scratch, marker.build, names):
            found.unmet_place = True
            return [Unmet(f"{scratch} is there and holds no marker of this build: "
                          "rounds never takes or removes a folder it can't tell it "
                          "made", f"look at {scratch}, remove it if nothing in it is "
                                  f"wanted, then: {again}")]
        return []
    found.unmet_place = True
    if marker.build in recorded:
        return [Unmet(f"{place} holds the worktree of the build {marker.build} of "
                      f"{marker.round} {marker.stage}, which is on record; it was kept "
                      "when that build ended, and the place is used again only once "
                      "it is gone", fix)]
    return [Unmet(f"{place} holds a worktree marked for the build {marker.build} of "
                  f"{marker.round} {marker.stage}, which is not this commission's own "
                  "stopped run", fix)]


def _adopted_base(found: _Look, git: Git, tip: str | None, *, again: str) -> Unmet | None:
    """Set the base of an adopted rerun to the merge base of its branch's tip and the
    target, the commit the stopped run cut the branch from. The target's head now
    would move the base when the target moved between the runs. Returns the unmet
    condition when there is no single such commit."""
    fix = f"look at {found.worktree}, remove it and its branch, then: {again}"
    if tip is None:
        return Unmet(f"the worktree at {found.worktree} was left by a stopped run of "
                     f"this commission, and its branch {found.branch} is gone", fix)
    bases = git.merge_bases(tip, found.base)
    if len(bases) != 1:
        said = "no commit" if not bases else f"{len(bases)} merge bases"
        return Unmet(f"the branch {found.branch}, left by a stopped run of this "
                     f"commission, has {said} in common with the target "
                     f"{found.target}, so the commit it was cut from can't be read", fix)
    found.base = bases[0]
    return None


def _shares(found: _Look, git: Git, *, name: str, stage, opened, settings,
            again: str) -> list[Unmet]:
    """The unmet condition of a branch taken with `--existing`, read as a build cut at
    the base now: one that overlaps another open build of the repo and target, or that
    holds nothing of its own because another build's landing on record brought it onto
    the target. A branch strictly inside or around another build's is taken: the
    finish gate orders the two."""
    candidate = builds.Build(stage=stage.id, repo=found.repo, branch=found.branch,
                             base=found.base, target=found.target, n=0)
    homes, _unresolved = folders.homes(settings)
    landed = index.landings(homes, repo=found.repo, target=found.target)
    status = builds.read(candidate, git, landings=[one.landing for one in landed])
    if status.state == builds.EMPTY and not status.has_own_commits:
        return _landed_already(found, git, status, landed, name=name, again=again)
    if status.state not in builds.RANGED:
        return []
    statuses = {(one.round, one.build.stage): one.status for one in opened().builds
                if one.status is not None and one.build.target == found.target}
    key = (name, stage.id)
    statuses[key] = status
    shared = [other for other, how in builds.sharing(git, statuses)[key]
              if how == builds.OVERLAPS]
    if not shared:
        return []
    said = ", ".join(f"{other} {other_stage}" for other, other_stage in shared)
    return [Unmet(f"the branch {found.branch} overlaps the open build of {said}: they "
                  "share commits and neither range holds the other whole, so neither "
                  "could finish; a build's branch holds no other build's work but a "
                  "stack inside or around it",
                  f"cut the work onto a branch of its own, or end that build first: "
                  f"moxi rounds show {shared[0][0]}")]


def _landed_already(found: _Look, git: Git, status: builds.Status, landed, *, name: str,
                    again: str) -> list[Unmet]:
    """The unmet condition of a branch taken with `--existing` that reads empty with
    nothing of its own, when a landing on record brought its head onto the target: the
    build it would make could never finish. None when no landing did."""
    head = status.head
    under = [one for one in landed if head is not None
             and git.is_ancestor(head, one.landing.landing)
             and not git.is_ancestor(head, one.landing.target_before)]
    if not under:
        return []
    by = under[0]
    return [Unmet(f"the branch {found.branch} came onto {found.target} by the finish of "
                  f"{by.round} {by.landing.stage}, at {by.landing.landing[:12]}: a build "
                  "of it would hold nothing of its own and could not finish",
                  f"drop the round, as its work is on the target: moxi rounds drop {name} "
                  "--by lead --record PTR; or, for work still to do, delete the branch, "
                  f"whose commits {found.target} holds, then cut one of its own: git -C "
                  f"{found.root} branch -d {found.branch}, then "
                  f"{again.replace(' --existing', '')}")]


# -- the act ------------------------------------------------------------------------------

def _add_worktree(found: _Look, *, existing: bool) -> None:
    """Cut the branch from the base and add its worktree, in one git call; with
    `existing`, add the worktree on the branch that is there."""
    found.worktree.parent.mkdir(parents=True, exist_ok=True)
    tail = [found.branch] if existing else ["-b", found.branch, found.base]
    Git(found.root)._run("worktree", "add", "--quiet", str(found.worktree), *tail)


def _mark(path: Path, marker: places.Marker, again: str) -> None:
    try:
        places.write_marker(path, marker)
    except OSError as exc:
        raise RoundsError(f"the marker {path} can't be written: {exc}",
                          f"look at the folder, remove it, then: {again}") from None


def _make_scratch(place: Path, marker: places.Marker, again: str) -> None:
    """Make the scratch folder `place` with a create that fails on one already there,
    and write its marker in it before anything else."""
    try:
        place.parent.mkdir(parents=True, exist_ok=True)
        os.mkdir(place)
    except FileExistsError:
        raise RoundsError(f"{place} is there already, and a build's scratch folder is "
                          "made new", f"look at {place}, remove it, then: {again}") from None
    except OSError as exc:
        raise RoundsError(f"the scratch folder {place} can't be made: {exc}",
                          f"make {place.parent} one that can be written to, then: "
                          f"{again}") from None
    _mark(place / places.SCRATCH_MARKER, marker, again)


def _restore_scratch(commissioned: dict, place: Path, *, name: str, stage: str,
                     repo: str, branch: str, again: str) -> str:
    """Recreate a recorded scratch folder that is wholly absent, through the same
    maker as `commission`, and return the line that tells the worker what happened.
    Leave an unrecorded path, an existing non-folder and an invalid build record for
    the caller to refuse."""
    build_id = commissioned.get("build")
    if (not commissioned.get("scratch") or place.is_dir() or os.path.lexists(place)
            or not places.is_build_id(build_id)):
        return ""
    _make_scratch(
        place,
        places.marker(build_id, round=name, stage=stage, repo=repo, branch=branch),
        again,
    )
    return (f"the scratch folder {place} of {stage} was missing; made it again, empty. "
            f"{places.SCRATCH_RULE}")


def _is_own_scratch(place: Path, build_id: str, names: dict) -> bool:
    """Whether `place` is a scratch folder whose marker names this build."""
    marker = places.read_marker(place / places.SCRATCH_MARKER)
    return (not place.is_symlink() and place.is_dir() and marker is not None
            and marker.build == build_id and marker.names(**names))


__all__ = ["BUILD", "Commissioned", "RECORDED_RENDER", "SelfStartHeld",
           "SelfStartProjectUnreadable", "commission", "first_commit_line",
           "other_level_unmet"]
