"""The state of each step of a round: the one place that says whether a step is done.

A round follows the steps its log recorded. `of(state)` gives each of them in order with
its state, `one(state, step, stage)` a single one, and `current(state)` the step the
round is at: the first that is neither done nor skipped. Everything that needs to know
whether a step is done asks here, so what refuses a verb and what explains the refusal
are the same answer, and a skip that lets one of them past lets all of them past.

**The states.** A step is `NOT_DUE` (nothing asks for it yet), `WAITING` (it can't be
done until what its `waits` name is met; each names what is waited for and the command
that meets it), `READY` (it can be done now), `DONE` or `SKIPPED`. A step whose row is
not in `ROWS` reads `NOT_BUILT` unless it is skipped: nothing is known of it, and
nothing reads it as done.

**The order.** The steps a flow lists, in its order, with the ones it has without
listing them put beside the step each comes with: the questions step after the step that
verifies the design, `commission` before `build`, `check` after it, `render` after
`check`, `fix` after `verify-build`, and `ratify` after `finish`. A step a flow has
without listing it carries its default entry where it has one (`flows.entry_of`):
`render`'s and `fix`'s say who does it and at which tiers. A step done once for each
build is given once for each stage of the plan, in
the order the stages were declared; with no stage in the plan it is given once, for no
stage.

**The rows.** `ROWS` maps a step to the function that says its state. A row is given the
round's state and an `Asked` (the round's name for the commands it prints, the stage
for a step of one stage, and how to tell whether another round is closed) and returns a
`Step`. A step is added by adding its row; nothing else changes.

**A skip.** A skip that stands is read here, before any row and whether or not the step
has one: the step reads `SKIPPED`, so a row never asks about its own skip and a step
whose row is not built is passed like any other. The questions step is the one
exception: a skip of it for a stage lets the stage past the questions it lists and no
other, so its row says when the stage reads as skipped.

- `design`: done once a version is frozen; ready until then.
- `verify-design`: done while the design's standing at
  its current version is one that counts as verified and that version passes the
  check of its trace rows (`tracing.outcome`: one frozen where the check was not asked
  for passes, one whose event holds no result does not). It waits for a frozen
  version, for that version to pass the check, and for whatever must happen before a
  pass can read the design. `Step.asked` says which pass is asked for.
- the questions step: ready while a question of the round reads as open, with the
  questions in `Step.questions`; done when none does. While a version is frozen that
  does not pass the check of its trace rows, it waits for one that does where it
  would be ready. Asked of one stage, it reads the questions that hold that stage:
  skipped where a skip for the stage stands and nothing holds it.
- `commission` of a stage: done once the stage has a build that is open or finished.
  Until then it waits for a frozen design where the flow has a design step, a
  verified one where it verifies the design (each step skipped counts as done), no
  question holding the stage, every stage in its `after` finished, every build of
  another round in its `needs` finished (`needs.waits`), where the trace
  check was asked for a row for every ruling that applies to the stage, and, in a
  flow that does not verify its design, no other stage of its repo with a build that
  is open or finished. Of a stage that stands for a child round it is not built.
  Asked with no stage (the plan holds none), it waits in a flow that verifies its
  design for the design to declare one; in any other flow it is the form that
  declares the stage as it commissions it, and waits for a frozen design where the
  flow has a design step and for no question that would hold the stage
  (`held_unbuilt`). Each wait says where it comes from in its `kind`, one of
  `WAIT_KINDS`, and what it waits on in its `subject`, so no reader parses its words.

- `build` of a stage: not due until the stage has a build that is open or finished;
  then ready until the build has work, which is when git reads it `building` or
  `merged`, and done from then on, and once the build is finished. It is read from
  what `Asked.seen` says of the stage's build.
- `check` of a stage: done with no open finding once the newest run of the repo's check
  at the build's tip that ran to its end passed, on this machine with the project's own
  command as it is now, on a lane or in the cloud, by either `check_by` of those two
  (`checking.passes`), or, where the repo declares `ci`, once CI's form of the gate is
  met there apart from the target (`ci.why_not`), in a queue project checked by CI (`Seen.check_by`), once the
  newest check by CI passed at the tip under the build workflows named now
  (`ci.build_why_not`), and once the build is finished. In a queue project checked in a
  cloud session `Step.owes` says what the cloud's check still owes
  (`cloud_check.why_not`), one that didn't run to its end included, or that a later run
  elsewhere at the tip was red. For a stage that names `systems`, each of these also
  needs the newest read of its target systems at the tip to cover each one, each met
  (`system_check.owed`), whatever `Seen.check_by` is; until then `Step.owes` names
  each system's problem and the read that meets it. A report that leaves a finding
  open after a run makes the check wait for its settlement. Where neither check form is
  met in a repo with `ci`, `Step.owes` says what each still owes. In a project that names
  its check places, `Step.owes` names instead each place that cut the check at the tip and
  why, and what goes on, or that every place that fits is used up. Until then it waits for
  the build to have work and for its worktree to be clean. It is read from what
  `Asked.seen` says of the stage's build; where that is not given the step waits on a
  read of git. A stage whose repo declares no check has no `check` step, where
  `Asked.seen` says so.

- `verify-build` of a stage: done once the build's verification counts at its tip
  (`findings.why_not_counted`): its newest build verdict is `publishable` and every
  commit since the head it read is named by a lead's mark or brought by a merge of
  the target the drift rule accepts; and once the build is finished. Until then it
  waits for the build to have work, and `Step.owes` says why a re-check is owed, with
  the range to read. While a fix of its newest `fold-first` verdict is owed (the `fix`
  step reads ready or waiting), it waits for that fix, of kind `OWES_FIX`: no re-check
  is asked for at the tip the verdict judged. A skip of `fix` for the stage lets it
  past. It is read from what `Asked.seen` says of the stage's build.

- `fix` of a stage, in a flow that has `verify-build` and no step of the user's own of
  that name (`fix_step`): not due until the stage has a build with a build verdict;
  done once that verdict is `publishable`, once the tip moved past the head it read,
  once the build is finished, and where `verify-build` is skipped for the stage. While
  the verdict is `fold-first` at the tip it is ready when at least one of its open
  findings goes `fix` and every one goes `fix` or `later`; else it waits on the lead,
  in one wait: `FIX_UNSETTLED` naming each finding that goes to a design change, a
  question or the lead, `FIX_LATER_ONLY` where all go `later`, and `FIX_NOTHING_OPEN`
  where none is open. It is read from what `Asked.seen` says of the stage's build.

- `render` of a stage: done once the build is finished, and while the owed rule
  (`render_step`) reads it not owed at the tip (`Seen.render`; a build commissioned
  with no render settings, with `render.enabled` false or with no `render.command` is
  never owed it). While owed it waits, as `check` does, for the build to have work and
  for its worktree to be clean, and for the project's `render.command` while that is
  not set now; else it is ready, and `Step.owes` says why. It is read from what
  `Asked.seen` says of the stage's build, and waits on a read of git where that holds
  no `render`.

**What git says.** The `build`, `check`, `render`, `verify-build` and `finish` rows, and a
step's of the user's own, read a stage's open build as the caller read it from git (`Asked.seen`,
which `checking.seen_of` gives). Every reader of a step passes it. A caller that read nothing of git gets such a step as `WAITING`
on that read, with `Step.unread` set, and is to read git before it says the step: the
index keeps the step the log alone gives, and marks it so (`at`).

- a command step of the user's own, of a stage: done once the newest run recorded
  under its name passed at the build's tip with the argv of its entry in the round's
  recorded flow, its placeholders filled for the build there, and once the build is
  finished. Where the caller read no placeholders, as a count from the log alone
  does, the newest run's own argv stands for the filled one (`Seen.commands`). Until
  then it waits, as `check` does, for the build to have work and for its worktree to
  be clean. A run of one step is never read for another. It is read from what `Asked.seen` says of the stage's build.
  (`command_row` gives its row; `row_of` finds it for a step the flow lists.)
- `done-when` of a stage that names `done_run`: a command step as above, its argv the
  stage's `done_run` from the stage's record (`checking.stage_entry`), given after
  `check` (or `build`) though the flow does not list it, and only for such a stage.
  Where the flow has a command step of its own of that name, a stage that names
  `done_run` runs its `done_run` under it, and any other stage the flow's argv.
- a report step of the user's own, of a stage: done once its newest report for the
  build is `publishable` and counts at the tip by `verify-build`'s rule, read on this
  step's reports alone (`Seen.reported`), and once the build is finished. Until then
  it waits for the build to have work, and `Step.owes` says why a report is owed.
  (`report_row` gives its row.)

- `finish` of a stage: not due until the stage has a build that is open or finished,
  though it carries the holds on its stage from the start; done once the build is
  finished. Until then it waits for every gate of `finish_gates.unmet` that does not
  hold at the build's tip, each named with its number and the command that meets it
  (`Step.gates`), and for what keeps `finish` from running a command action
  (`finish_actions.blocked`); it is ready once none is left. It is read from what
  `Asked.seen` says of the stage's build.

- `ratify`, of the round: ready while a decision that is the operator's is not ruled
  (`decisions.to_rule`: of a finished build, its weight named by the project's `ratify`
  setting), each named with the command that rules it; done once none is left and
  every stage of the plan is finished, and not due before then.
  The project's `ratify` setting of `off` makes it done where it would be ready. The
  setting is read from what `Asked.seen` holds under no stage, the round's own; where
  that is not given and a decision would make the step ready, it waits on a read of
  the settings, as a step read from git waits on a read of git.
- `retro`, of the round: done once a retro report is recorded. Ready once the close
  waits for nothing else (`closing.waits_before_retro`), and not due before then. The
  `ratify` setting that close reads is read as the `ratify` row reads it; where it is
  not given and it would decide whether the step is due, the step waits on that read.

**A hold.** `held_by(state, stage)` gives what the questions that hold a stage make it
wait for. A stage's `commission` and `finish` carry these as their `waits` even where
their rows are not built, so a round whose flow has no questions step still shows the hold, on
the stage it stops.

Nothing here reads a file, the config or git: a round's state, with its project's
for the standing rulings, and what the caller read of each open build (`Seen`), is the
whole input.
Whether `design.md` still has the bytes that were frozen is not a step's state; a verb
that needs the design as it was verified asks `versions.unchanged` beside this.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import (brake, builds, checking, corrections, decisions, done_when, findings,
               finish_actions, finish_gates, fix_step, flows, holds, needs, page_look,
               queue_log, questions, render_step, skips, stages, tracing, versions)
from . import ci as ci_reads
from . import settings as own
from . import state as states
from .errors import Unmet

if TYPE_CHECKING:
    from . import check_places, system_check

NOT_DUE = "not-due"
WAITING = "waiting"
READY = "ready"
DONE = "done"
SKIPPED = "skipped"
#: The five states a step has.
STATES = (NOT_DUE, WAITING, READY, DONE, SKIPPED)
#: What a step reads as while no row says its state. It is none of the five, and is
#: never read as done.
NOT_BUILT = "not-built"
#: The states that let a round past a step.
SETTLED = (DONE, SKIPPED)

DESIGN = "design"
VERIFIES = "verify-design"
QUESTIONS = skips.QUESTIONS
#: The steps of a stage that a question holding the stage stops.
HELD = ("commission", "finish")

#: Where a step a flow has without listing it goes: `(the step, before or after, the
#: step it comes with)`.
_BEFORE, _AFTER = "before", "after"
_UNLISTED = ((QUESTIONS, _AFTER, VERIFIES), ("commission", _BEFORE, "build"),
             ("check", _AFTER, "build"), ("render", _AFTER, "check"),
             ("fix", _AFTER, "verify-build"), ("ratify", _AFTER, "finish"))


@dataclass(frozen=True)
class Seen:
    """What the caller read of a stage's open build now, from git and the settings:
    `state`, the build's state as git reads it; `tip`, its branch's tip; `clean`,
    whether its worktree is on this machine with the build's branch checked out and
    nothing uncommitted; `check`, the argv the repo's check gives now at `head`, None
    when the repo declares no check; `full_check`, in a queue project, the argv its
    `check.command` gives now at `head`, which meets the check step too, else None;
    `declared`, the words as written of each command whose pass here meets the check now
    (`checking.declared_now`), None where the settings were not read;
    `values`, what the placeholders of a command read
    for the build at `head` (`checking.values`); `commands`, for each command step of
    the user's own, the argv that stands for its entry's filled one where `values` was
    not read, as `numbers.logged` gives the newest run's own; `ci`, what CI's form of
    the check gate compares at `head` where the repo declares `ci` (`ci.Now`), in a queue
    project only where it is checked by CI, else None; `check_by`, `local`, or `ci` in a
    queue project whose builds are checked by CI (`checking.by_ci`), `cloud` in one
    whose builds are checked in a cloud session (`checking.by_cloud`);
    `head`, the tip, or the build's head where its branch is gone; `since`, the commits
    from the head its newest build verdict read to `head`, None with no such verdict or
    when git does not hold that head; `drift`, the build's drift against that verdict
    (`drift.Drift`), None with none; `reported`, for each report step of the user's
    own, its `(since, drift)` read the same way against that step's newest verdict;
    `target_before`, `P`, the target before the build reached it (its head while the
    build is off it); `holds_target`, whether `P` is the tip or an ancestor of it, None
    when that could not be read; `tree`, the worktree as `finish` reads it: None where
    it no longer exists, else `clean`, `changed` (a tracked change or an untracked path)
    or `elsewhere` (made on another machine); `check_on` and `land`, the repo's settings
    of those names; `has_merge_target`, whether the repo has `moxi rounds merge-target`
    (`settings.has_merge_target`);
    `actions`, the repo's finish actions, each with its `id`; `shares`, a `builds.Share`
    for each build it shares commits with; `ratify`, the project's
    setting of that name; `design`, what `commission` refuses on while `design.md`
    holds other bytes than its current version was frozen from (`versions.unchanged`),
    None when it holds the same or that was not read; `private`, each private file of
    the repo some commit finish would bring holds (`private_files.held`);
    `first_commit_at`, when the build's first commit past its base was committed;
    `head_at`, when `head` was; and `check_from_at`, when the first commit after the
    newest check run at an older tip was committed, each as the log writes a time and
    None where git did not give it (`checking.first_commit_at`); `problem`, what kept
    the build from being read, in which case nothing else is known; `render`, what the
    render step's owed rule reads of the build at `head` (`render_step.Owed`), None where
    the round's flow has no such step or it was not read; `look`, what the page look
    reads of the build at `head` (`page_look.Owed`), None where it was not read;
    `systems`, what the gate of a
    stage's target systems reads of the repo's settings now (`system_check.Now`), None
    where it was not read; `places_left`, what the check has left at `head` of the places
    its project names, once one of them cut it there and no whole check there counts
    (`check_places.places_left`), else None; `answered`, the commits since the lead's
    done-when answer and the ones a merge of the target covered, `(since, covered)`,
    None where the build has no such answer, and `since` None where git could not give
    the commits. What was read for
    the round's own steps is kept under no stage (`None`),
    with `ratify` and `design` alone filled, so it is there with no build open."""

    state: str | None = None
    tip: str | None = None
    clean: bool = False
    check: tuple[str, ...] | None = None
    full_check: tuple[str, ...] | None = None
    declared: tuple[tuple[str, ...], ...] | None = None
    values: Mapping[str, str] | None = None
    commands: Mapping[str, tuple[str, ...]] | None = None
    ci: ci_reads.Now | None = None
    check_by: str = own.CHECK_BY_LOCAL
    head: str | None = None
    since: tuple[str, ...] | None = None
    drift: object = None
    reported: Mapping[str, tuple] | None = None
    target_before: str | None = None
    holds_target: bool | None = None
    tree: str | None = None
    check_on: str = "merged"
    land: str = "finish"
    has_merge_target: bool = False
    actions: tuple[Mapping, ...] = ()
    shares: tuple[builds.Share, ...] = ()
    ratify: str = "majors"
    design: Unmet | None = None
    private: tuple = ()
    first_commit_at: str | None = None
    head_at: str | None = None
    check_from_at: str | None = None
    problem: Unmet | None = None
    render: render_step.Owed | None = None
    look: page_look.Owed | None = None
    systems: system_check.Now | None = None
    places_left: check_places.PlacesLeft | None = None
    answered: tuple[tuple[str, ...] | None, tuple[str, ...]] | None = None


@dataclass(frozen=True)
class Asked:
    """What a row is asked about: `name`, the round's name, for the commands it
    prints; `stage`, for a step of one stage; `on_closed`, which answers whether a round,
    by name, is closed, for a question parked until one is (`questions.is_closed` when
    None); `register`, the state of the project's log, for the standing rulings a
    stage's trace rows owe (with None, only the round's own rulings are read);
    `seen`, what was read of each stage's open build, by stage (None: nothing was)."""

    name: str = "ROUND"
    stage: str | None = None
    on_closed: Callable[[str], bool] | None = None
    register: states.State | None = None
    seen: Mapping[str, Seen] | None = None


@dataclass(frozen=True)
class Step:
    """One step of a round and its state.

    - `step`: its name; `stage`: the stage, for a step of one stage.
    - `state`: one of `STATES`, or `NOT_BUILT`.
    - `waits`: for a step that waits, each thing waited for with the command that
      meets it. A step of a stage whose row is not built carries the holds on its
      stage here, whatever else it would wait for.
    - `questions`: for the questions step, the ids of the questions that make it due.
    - `asked`: for the step that verifies the design, which pass is asked for.
    - `entry`: the step's entry in the flow, which says who does it, at which tier
      and what they read; for a step the flow has without listing it, its default
      entry (`flows.entry_of`), else None.
    - `unread`: its state is read from git, which the caller did not read, so the
      state given is no answer.
    - `owes`: for a gate that more than one thing meets, what each still owes, in
      words: the `check` of a repo that declares `ci`.
    - `gates`: for `finish`, the numbers of the gates in `waits`, one for each.
    """

    step: str
    state: str
    stage: str | None = None
    waits: tuple[Unmet, ...] = ()
    questions: tuple[str, ...] = ()
    asked: brake.Asked | None = None
    entry: Mapping | None = None
    unread: bool = False
    owes: tuple[str, ...] = ()
    gates: tuple[int, ...] = ()

    @property
    def settled(self) -> bool:
        """Whether the round is past this step: it is done or skipped."""
        return self.state in SETTLED

    def data(self) -> dict:
        """The step as data: its name, stage and state, and what it waits for."""
        return {"step": self.step, "stage": self.stage, "state": self.state,
                "waits": [{"reason": one.reason, "fix": one.fix} for one in self.waits],
                "questions": list(self.questions)}


Row = Callable[[states.State, Asked], Step]


# -- the rows ----------------------------------------------------------------------------

def _design(state: states.State, about: Asked) -> Step:
    return Step(DESIGN, READY if versions.current(state) is None else DONE)


def _verify_design(state: states.State, about: Asked) -> Step:
    asked = brake.asked(state, name=about.name)
    fold = f"moxi rounds fold {about.name}"
    version = versions.current(state)
    if version is None:
        return Step(VERIFIES, WAITING, asked=asked, waits=(
            Unmet("no version of the design is frozen", fold),))
    traced = tracing.unmet(version, fold=fold)
    if versions.standing(state).word in versions.VERIFIED and traced is None:
        return Step(VERIFIES, DONE, asked=asked)
    waits = [] if traced is None else [traced]
    if asked is not None and asked.instead:
        # No pass can read the design until this is done.
        waits.append(Unmet(asked.why, "; ".join(asked.instead)))
    return Step(VERIFIES, WAITING if waits else READY, waits=tuple(waits), asked=asked)


def _docket(state: states.State, about: Asked) -> Step:
    version = versions.current(state)
    wait = (None if version is None else
            tracing.unmet(version, fold=f"moxi rounds fold {about.name}"))
    traced = () if wait is None else (wait,)
    if about.stage is not None:
        holding = holds.on_stage(state, about.stage, on_closed=about.on_closed)
        if holding:
            return Step(QUESTIONS, WAITING if traced else READY, stage=about.stage,
                        waits=traced, questions=tuple(one.id for one in holding))
        skipped = skips.is_skipped(state, QUESTIONS, about.stage)
        return Step(QUESTIONS, SKIPPED if skipped else DONE, stage=about.stage)
    asked = tuple(
        one.id for one in state.questions
        if questions.current(one, state, on_closed=about.on_closed) == questions.OPEN)
    if not asked:
        return Step(QUESTIONS, DONE)
    return Step(QUESTIONS, WAITING if traced else READY, waits=traced, questions=asked)


COMMISSION = "commission"

#: Where a wait of a stage's `commission` comes from, its `Unmet.kind`: another build in
#: the repo of a flow that does not verify its design (`REPO`, the other stage its
#: subject), no version frozen (`FROZEN`), the design changed since its freeze
#: (`MOVED`), the design not verified (`VERIFIED`), a question that holds the stage
#: (`QUESTION`, the question its subject), a stage of its `after` not finished
#: (`AFTER`, that stage its subject), a need not finished or never to be finished
#: (`needs.WAIT_KIND`, `needs.GONE_KIND`, the need its subject), and a ruling that holds
#: it until the design has a row for it (`TRACE`, the ruling its subject).
REPO, FROZEN, MOVED, VERIFIED = "repo", "frozen", "moved", "verified"
QUESTION, AFTER, TRACE = "question", "after", "trace"
WAIT_KINDS = (REPO, FROZEN, MOVED, VERIFIED, QUESTION, AFTER, needs.WAIT_KIND,
              needs.GONE_KIND, TRACE)


def _commission(state: states.State, about: Asked) -> Step:
    if about.stage is None:
        return _declaring(state, about)
    stage = stages.find(state, about.stage)
    if stage is None or stage.round is not None:
        # A stage that stands for a child round has no build: it is not built here.
        return Step(COMMISSION, NOT_BUILT, stage=about.stage,
                    waits=() if stage is None else held_by(
                        state, stage.id, name=about.name, on_closed=about.on_closed))
    if stages.build_of(state, stage.id) is not None:
        return Step(COMMISSION, DONE, stage=stage.id)
    name = about.name
    waits: list[Unmet] = []
    if not flows.has(state.steps, VERIFIES) and stage.repo is not None:
        other = stages.built_in(state, stage.repo, besides=stage.id)
        if other is not None:
            waits.append(Unmet(
                f"{other.id} has a build in {stage.repo} that is open or finished, and "
                f"the flow {state.flow} does not verify its design: such a round builds "
                "one stage in a repo",
                f"move the round up to a flow that has a {VERIFIES} step: moxi rounds "
                f"mark {name} --flow NAME", kind=REPO, subject=other.id))
    if not is_settled(state, DESIGN, on_closed=about.on_closed):
        waits.append(Unmet("no version of the design is frozen",
                           f"moxi rounds fold {name}", kind=FROZEN))
    waits += _design_moved(about)
    if not is_settled(state, VERIFIES, on_closed=about.on_closed):
        word = versions.standing(state).word
        waits.append(Unmet(f"the design is not verified: it stands at {word}",
                           f"moxi rounds next {name}", kind=VERIFIED))
    waits += held_by(state, stage.id, name=name, on_closed=about.on_closed)
    waits += [Unmet(f"{stage.id} waits for {other}, which is not finished",
                    f"moxi rounds next {name}", kind=AFTER, subject=other)
              for other in stages.waits_for(state, stage.id)]
    waits += needs.waits(state, stage.id, name=name)
    fold = f"moxi rounds fold {name}"
    waits += [Unmet(f"{one.id} holds {stage.id} until a version of the design has a "
                    f"row for it: {one.text}",
                    f"give {versions.DESIGN_FILE} a row for {one.id}, then {fold}",
                    kind=TRACE, subject=one.id)
              for one in tracing.holding(state, stage.id, about.register)]
    return Step(COMMISSION, WAITING if waits else READY, stage=stage.id,
                waits=tuple(waits))


def _design_moved(about: Asked) -> tuple[Unmet, ...]:
    """What `commission` refuses on while the design file changed since its freeze, as
    the reader read it under no stage, of kind `MOVED`; nothing where that was not
    read."""
    seen = (about.seen or {}).get(None)
    if seen is None or seen.design is None:
        return ()
    return (dataclasses.replace(seen.design, kind=MOVED),)


def _declaring(state: states.State, about: Asked) -> Step:
    """`commission` with no stage: the round's plan holds none. In a flow that does
    not verify its design, `commission` declares the stage as it commissions it, and
    the step waits for what that stage would: a frozen design where the flow has a
    design step, and no question that would hold it. In a flow that verifies its
    design, the design declares each stage and nothing can be commissioned until a
    version does."""
    name = about.name
    fold = f"moxi rounds fold {name}"
    if flows.has(state.steps, VERIFIES):
        return Step(COMMISSION, WAITING, waits=(
            Unmet("no stage is planned: in a flow that verifies its design, the "
                  "design declares each stage it builds",
                  f"give {versions.DESIGN_FILE} a [[stage]], then {fold}"),))
    waits: list[Unmet] = []
    if not is_settled(state, DESIGN, on_closed=about.on_closed):
        waits.append(Unmet("no version of the design is frozen", fold, kind=FROZEN))
    waits += _design_moved(about)
    waits += held_unbuilt(state, stages.next_id(state), name=name, on_closed=about.on_closed)
    return Step(COMMISSION, WAITING if waits else READY, waits=tuple(waits))


BUILD = "build"


def _not_read(step: str, stage: str, what: str, name: str) -> Step:
    return Step(step, WAITING, stage=stage, unread=True, waits=(Unmet(
        f"{what} is read from git, which was not read here", f"moxi rounds next {name}"),))


def _build(state: states.State, about: Asked) -> Step:
    stage = about.stage
    planned = None if stage is None else stages.find(state, stage)
    if planned is not None and planned.round is not None:
        # A stage that stands for a child round has no build: it is not built here.
        return Step(BUILD, NOT_BUILT, stage=stage)
    built = None if stage is None else stages.build_of(state, stage)
    if built is None:
        return Step(BUILD, NOT_DUE, stage=stage)
    if built == stages.FINISHED:
        return Step(BUILD, DONE, stage=stage)
    seen = (about.seen or {}).get(stage)
    if seen is None:
        return _not_read(BUILD, stage, f"whether {stage} has work", about.name)
    if seen.problem is not None:
        return Step(BUILD, WAITING, stage=stage, waits=(seen.problem,))
    return Step(BUILD, DONE if seen.state in checking.WITH_WORK else READY, stage=stage)


CHECK = checking.CHECK


def _check(state: states.State, about: Asked) -> Step:
    stage = about.stage
    built = None if stage is None else stages.build_of(state, stage)
    if built is None:
        return Step(CHECK, NOT_DUE, stage=stage)
    if built == stages.FINISHED:
        return Step(CHECK, DONE, stage=stage)
    seen = (about.seen or {}).get(stage)
    if seen is None:
        return _not_read(CHECK, stage, f"whether {stage}'s check passed at its tip",
                         about.name)
    if seen.problem is not None:
        return Step(CHECK, WAITING, stage=stage, waits=(seen.problem,))
    build = builds.current(state, stage)
    finding_waits = (() if build is None else
                     checking.finding_waits(state, build, name=about.name))
    if finding_waits:
        return Step(CHECK, WAITING, stage=stage, waits=finding_waits)
    # Read at the head: the tip, or the build's head once its branch is gone, which is
    # where a finish reads it.
    # In a queue project a pass of the full check meets it too.
    if checking.met(state, stage, seen):
        return _checked(state, stage, seen, about.name)
    # A queue member the lander landed is met by its candidate's records at the tip.
    if (seen.land == own.LAND_QUEUE and seen.head is not None
            and ci_reads.candidate_why_not(
                state, stage, tip=seen.head,
                has_local=seen.ci is not None and seen.ci.local is not None) is None):
        return _checked(state, stage, seen, about.name)
    owes: tuple[str, ...] = ()
    if seen.check_by == own.CHECK_BY_CLOUD and seen.head is not None:
        from . import cloud_check

        in_cloud = cloud_check.why_not(state, stage, tip=seen.head)
        if in_cloud is None:
            return _checked(state, stage, seen, about.name)
        owes = (f"in the cloud: {in_cloud}",)
        decides = checking.deciding(state, stage, tip=seen.head)
        if decides is not None and decides.get("by") != checking.BY_CLOUD:
            here = checking.why_not(state, stage, CHECK, tip=seen.head,
                                    argv=seen.check or (), declared=seen.declared)
            owes = (*(() if here is None else (here,)), *owes)
    elif seen.check_by == own.CHECK_BY_CI and seen.ci is not None and seen.head is not None:
        by_ci = ci_reads.build_why_not(state, stage, tip=seen.head, now=seen.ci)
        if by_ci is None:
            return _checked(state, stage, seen, about.name)
        owes = (f"by CI: {by_ci}",)
    elif seen.ci is not None and seen.head is not None and seen.check is not None:
        by_ci = ci_reads.why_not(state, stage, tip=seen.head, now=seen.ci)
        if by_ci is None:
            return _checked(state, stage, seen, about.name)
        full = checking.why_not(state, stage, CHECK, tip=seen.head, argv=seen.check,
                                declared=seen.declared)
        owes = (f"by the full check: {full}", f"by CI: {by_ci}")
    if seen.places_left is not None:
        owes = (f"{seen.places_left.why}; "
                f"{seen.places_left.way_on('moxi rounds check')}",)
    waits = _before_a_run(stage, seen, "check")
    return Step(CHECK, WAITING if waits else READY, stage=stage, waits=waits, owes=owes)


def _checked(state: states.State, stage: str, seen: Seen, name: str) -> Step:
    """The check step of a stage whose check is met at the head: done, unless the stage
    names `systems` and their read at the head is not met (`system_check.owed`), when
    it owes that read. Where the settings were not read (`seen.systems` None, as in
    `numbers.logged`), the log alone decides."""
    planned = stages.find(state, stage)
    if planned is None or not planned.systems or seen.head is None:
        return Step(CHECK, DONE, stage=stage)
    from . import system_check

    owes = system_check.owed(state, stage, tip=seen.head, systems=planned.systems,
                             now=seen.systems, name=name)
    if not owes:
        return Step(CHECK, DONE, stage=stage)
    waits = _before_a_run(stage, seen, "check")
    return Step(CHECK, WAITING if waits else READY, stage=stage, waits=waits, owes=owes)


VERIFY_BUILD = findings.VERIFY_BUILD


def _verify_build(state: states.State, about: Asked) -> Step:
    stage = about.stage
    built = None if stage is None else stages.build_of(state, stage)
    if built is None:
        return Step(VERIFY_BUILD, NOT_DUE, stage=stage)
    if built == stages.FINISHED:
        return Step(VERIFY_BUILD, DONE, stage=stage)
    seen = (about.seen or {}).get(stage)
    if seen is None:
        return _not_read(VERIFY_BUILD, stage, f"whether {stage}'s verification counts "
                         "at its tip", about.name)
    if seen.problem is not None:
        return Step(VERIFY_BUILD, WAITING, stage=stage, waits=(seen.problem,))
    build = builds.current(state, stage)
    covered = () if seen.drift is None else seen.drift.covered
    why = findings.why_not_counted(state, build, tip=seen.head, since=seen.since,
                                   covered=covered)
    # A page look owed at the tip keeps the row from done, as a report that does not
    # count does: a report with the look is what answers both.
    looking = None if seen.look is None or not seen.look.owed else page_look.said(seen.look)
    if why is None and looking is None:
        return Step(VERIFY_BUILD, DONE, stage=stage)
    owes = tuple(one for one in (why, looking) if one is not None)
    fixing = _fix_owed(state, build, seen, about)
    if fixing is not None:
        return Step(VERIFY_BUILD, WAITING, stage=stage, waits=(fixing,), owes=owes)
    waits = ()
    if seen.state not in checking.WITH_WORK:
        waits = (Unmet(f"{stage} has no work to verify: it reads {seen.state}",
                       "commit the build's work on its branch"),)
    return Step(VERIFY_BUILD, WAITING if waits else READY, stage=stage, waits=waits,
                owes=owes)


FIX = fix_step.FIX

#: The kind of `verify-build`'s wait while a fix is owed, and the kinds of the `fix`
#: step's wait on the lead: findings that go to a design change, a question or the lead
#: (`FIX_UNSETTLED`), findings that all go later (`FIX_LATER_ONLY`), and none open
#: (`FIX_NOTHING_OPEN`).
OWES_FIX = "fix"
FIX_UNSETTLED = "unsettled"
FIX_LATER_ONLY = "later-only"
FIX_NOTHING_OPEN = "nothing-open"


def _fix_owed(state: states.State, build, seen: Seen, about: Asked) -> Unmet | None:
    """What `verify-build` waits for while the `fix` step of its stage reads ready or
    waiting: a fix of the newest `fold-first` verdict at the tip it read. None where
    the flow has no such step, it is skipped for the stage, or no fix is owed."""
    stage = about.stage
    if (build is None or not fix_step.in_flow(state.steps)
            or skips.is_skipped(state, FIX, stage)):
        return None
    found = fix_step.read(state, build, seen.head)
    if not found.owed:
        return None
    judged = str(found.verdict.head)[:7]
    return Unmet(f"the report that read {judged} sent {stage} back, and its fix is "
                 "owed before a re-check: no re-check is asked for at the tip it judged",
                 f"moxi rounds next {about.name}", kind=OWES_FIX,
                 subject=stage)


def _fix(state: states.State, about: Asked) -> Step:
    stage = about.stage
    built = None if stage is None else stages.build_of(state, stage)
    if built is None:
        return Step(FIX, NOT_DUE, stage=stage)
    if built == stages.FINISHED or skips.is_skipped(state, VERIFY_BUILD, stage):
        return Step(FIX, DONE, stage=stage)
    seen = (about.seen or {}).get(stage)
    if seen is None:
        return _not_read(FIX, stage, f"whether {stage} owes a fix at its tip",
                         about.name)
    if seen.problem is not None:
        return Step(FIX, WAITING, stage=stage, waits=(seen.problem,))
    build = builds.current(state, stage)
    found = fix_step.read(state, build, seen.head)
    if found.verdict is None:
        return Step(FIX, NOT_DUE, stage=stage)
    if not found.owed:
        return Step(FIX, DONE, stage=stage)
    judged = str(found.verdict.head)[:7]
    lead = f"moxi rounds next {about.name}"
    wait = None
    if found.others:
        wait = Unmet(f"the report that read {judged} sent {stage} back with findings the "
                     f"lead settles before the fix: {fix_step.goes_line(found.others)}; "
                     "the fixer's one brief waits until the whole report is settled", lead,
                     kind=FIX_UNSETTLED, subject=stage)
    elif not found.opened:
        wait = Unmet(f"the report that read {judged} sent {stage} back with no open "
                     "finding: the lead's to settle", lead, kind=FIX_NOTHING_OPEN,
                     subject=stage)
    elif not found.fixes:
        wait = Unmet(f"the report that read {judged} sent {stage} back with findings "
                     f"left for later only ({', '.join(one.id for one in found.later)}): "
                     "the lead's to settle", lead, kind=FIX_LATER_ONLY, subject=stage)
    if wait is not None:
        return Step(FIX, WAITING, stage=stage, waits=(wait,))
    return Step(FIX, READY, stage=stage)


def _before_a_run(stage: str, seen: Seen, what: str) -> tuple[Unmet, ...]:
    """What a run at a build's tip waits for, as the verb that runs it checks before it
    runs: work on the branch and a clean worktree. A row that read ready where the verb
    refuses would tell the user to run what is then refused."""
    waits = []
    if seen.state not in checking.WITH_WORK:
        waits.append(Unmet(f"{stage} has no work to {what}: it reads {seen.state}",
                           "commit the build's work on its branch"))
    if not seen.clean:
        waits.append(Unmet(f"the worktree of {stage} is not clean on its branch here",
                           "commit or put away what is not committed, in the build's "
                           "worktree on the machine that made it"))
    return tuple(waits)


RENDER = render_step.RENDER


def _render(state: states.State, about: Asked) -> Step:
    stage = about.stage
    built = None if stage is None else stages.build_of(state, stage)
    if built is None:
        return Step(RENDER, NOT_DUE, stage=stage)
    if built == stages.FINISHED:
        return Step(RENDER, DONE, stage=stage)
    seen = (about.seen or {}).get(stage)
    if seen is not None and seen.problem is not None:
        return Step(RENDER, WAITING, stage=stage, waits=(seen.problem,))
    if seen is None or seen.render is None:
        return _not_read(RENDER, stage,
                         f"whether {stage} owes the render step at its tip", about.name)
    owed = seen.render
    if not owed.owed:
        return Step(RENDER, DONE, stage=stage)
    waits = list(_before_a_run(stage, seen, "render"))
    if not owed.command:
        build = builds.current(state, stage)
        key = "<key>" if build is None else build.repo
        waits.append(Unmet(
            f"{stage} owes the render step and projects.{key}.render.command is not "
            "set, so no set can be taken",
            f"set projects.{key}.render.command again, or the operator's skip: moxi "
            f"rounds rule {about.name} {skips.item(RENDER, stage)} --record PTR"))
    return Step(RENDER, WAITING if waits else READY, stage=stage, waits=tuple(waits),
                owes=(owed.why,))


FINISH = findings.FINISH


def _finish(state: states.State, about: Asked) -> Step:
    stage = about.stage
    planned = None if stage is None else stages.find(state, stage)
    built = None if stage is None else stages.build_of(state, stage)
    if planned is not None and planned.round is not None:
        # A stage that stands for a child round has no build: it is not built here.
        return Step(FINISH, NOT_BUILT, stage=stage, waits=held_by(
            state, stage, name=about.name, on_closed=about.on_closed))
    if built is None:
        return Step(FINISH, NOT_DUE, stage=stage, waits=() if stage is None else held_by(
            state, stage, name=about.name, on_closed=about.on_closed))
    if built == stages.FINISHED:
        return Step(FINISH, DONE, stage=stage)
    seen = (about.seen or {}).get(stage)
    if seen is None:
        return _not_read(FINISH, stage, f"whether the gates of {stage}'s finish hold",
                         about.name)
    if seen.problem is not None:
        return Step(FINISH, WAITING, stage=stage, waits=(seen.problem,))
    found = finish_gates.unmet(state, stage, seen=seen, name=about.name,
                               on_closed=about.on_closed, register=about.register)
    waits = [one.unmet for one in found]
    build = builds.current(state, stage)
    tip = seen.tip or seen.head
    if seen.land == own.LAND_QUEUE and build is not None:
        return _queued_finish(stage, build, seen, found, waits, about.name,
                              queue_log.standing(state, stage))
    if build is not None and tip is not None:
        # The verb refuses these before it runs anything, so the row waits for them.
        waits += finish_actions.blocked(state, build, tip, seen.actions,
                                        name=about.name, worktree_gone=seen.tree is None)
    return Step(FINISH, WAITING if waits else READY, stage=stage, waits=tuple(waits),
                gates=tuple(one.number for one in found))


def _queued_finish(stage: str, build, seen, found, waits: list, name: str,
                   standing) -> Step:
    """The finish of a build in a queue project: it waits on the lander while the build
    is queued at its branch's tip; else it is the step that joins the queue, and what
    became of an earlier join is owed in words."""
    gates = tuple(one.number for one in found)
    tip = seen.tip or seen.head
    if standing is not None and standing.queued and standing.tip == tip:
        return Step(FINISH, WAITING, stage=stage, gates=gates, waits=(Unmet(
            f"{standing.line()}; {build.repo}'s lander merges it",
            f"moxi rounds queue --repo {build.repo}"),))
    owes: tuple[str, ...] = ()
    if standing is not None and standing.queued:
        owes = (f"{standing.line()}, and the branch moved to {str(tip)[:12]} since: the "
                "lander leaves it out; check and finish again to join at the tip",)
    elif standing is not None and standing.last != queue_log.LANDED:
        owes = (standing.line(),)
    return Step(FINISH, WAITING if waits else READY, stage=stage, waits=tuple(waits),
                gates=gates, owes=owes)



RATIFY = "ratify"
#: The project's `ratify` setting that puts no decision to the operator.
RATIFY_OFF = "off"


def _ratify(state: states.State, about: Asked) -> Step:
    # The decisions that may be the operator's: open, of a finished build. Which are is
    # read under the project's setting (`decisions.to_rule`). Both readings share the
    # decisions kept for this history.
    candidates = tuple(one for one in decisions.reached(state)
                       if one.state == decisions.OPEN)
    seen = (about.seen or {}).get(None)
    if candidates and seen is None:
        return Step(RATIFY, WAITING, unread=True, waits=(Unmet(
            "whether the project's ratify setting puts these decisions to the operator "
            "is read from the settings, which were not read here",
            f"moxi rounds next {about.name}"),))
    if seen is not None and seen.ratify == RATIFY_OFF and any(
            one.major for one in candidates):
        return Step(RATIFY, DONE)
    to_rule = () if not candidates else decisions.to_rule(state, seen.ratify)
    if not to_rule:
        planned = stages.in_plan(state)
        finished = questions.finished_stages(state)
        done = bool(planned) and all(stage.id in finished for stage in planned)
        return Step(RATIFY, DONE if done else NOT_DUE)
    return Step(RATIFY, READY, waits=tuple(
        Unmet(f"decision {one.key}, {one.weight} and not yet ruled: {one.text}",
              decisions.rule_line(about.name, one.key)) for one in to_rule))

RETRO = "retro"


def _retro(state: states.State, about: Asked) -> Step:
    if any(one.kind == RETRO for one in state.verdicts):
        return Step(RETRO, DONE)
    # Imported here: the close reads every step, this one among them. This row reads the
    # close with retro left out; its decision reads share the outer close's kept result.
    from . import closing

    seen = (about.seen or {}).get(None)
    ratify = closing.RATIFY_DEFAULT if seen is None else seen.ratify
    if not closing.waits_before_retro(state, ratify=ratify):
        return Step(RETRO, READY)
    if seen is None and not closing.waits_before_retro(state, ratify=RATIFY_OFF):
        return Step(RETRO, WAITING, unread=True, waits=(Unmet(
            "whether the project's ratify setting puts the round's decisions to the "
            "operator before its retrospective is read from the settings, which were "
            "not read here", f"moxi rounds next {about.name}"),))
    return Step(RETRO, NOT_DUE)


def report_row(step: str) -> Row:
    """The row of the report step `step` of the user's own: done at the tip when its
    own newest report is publishable and counts there by the rule the build's
    verification counts by, read on this step's reports alone."""

    def row(state: states.State, about: Asked) -> Step:
        stage = about.stage
        built = None if stage is None else stages.build_of(state, stage)
        if built is None:
            return Step(step, NOT_DUE, stage=stage)
        if built == stages.FINISHED:
            return Step(step, DONE, stage=stage)
        seen = (about.seen or {}).get(stage)
        if seen is None:
            return _not_read(step, stage, f"whether {stage}'s report of {step} counts "
                             "at its tip", about.name)
        if seen.problem is not None:
            return Step(step, WAITING, stage=stage, waits=(seen.problem,))
        build = builds.current(state, stage)
        since, moved = (seen.reported or {}).get(step, (None, None))
        covered = () if moved is None else moved.covered
        why = findings.why_not_counted(state, build, tip=seen.head, since=since,
                                       covered=covered, step=step)
        if why is None:
            return Step(step, DONE, stage=stage)
        waits = ()
        if seen.state not in checking.WITH_WORK:
            waits = (Unmet(f"{stage} has no work for {step} to read: it reads "
                           f"{seen.state}", "commit the build's work on its branch"),)
        return Step(step, WAITING if waits else READY, stage=stage, waits=waits,
                    owes=(why,))

    return row


def _command_argv(step: str, entry: Mapping | None,
                  seen: Seen) -> Sequence[str] | None:
    """The argv a run of the command step `step`, whose flow entry is `entry`, must have
    had to count: the entry's, filled with `seen.values`; where those were not read,
    the one `seen.commands` holds for the step. None when neither is known."""
    if entry is None:
        return None
    if seen.values is not None:
        return checking.fill(entry["argv"], seen.values)
    return (seen.commands or {}).get(step)


def command_row(step: str) -> Row:
    """The row of the command step `step` of the user's own."""

    def row(state: states.State, about: Asked) -> Step:
        stage = about.stage
        built = None if stage is None else stages.build_of(state, stage)
        if built is None:
            return Step(step, NOT_DUE, stage=stage)
        if built == stages.FINISHED:
            return Step(step, DONE, stage=stage)
        seen = (about.seen or {}).get(stage)
        if seen is None:
            return _not_read(step, stage, f"whether {stage}'s run of {step} passed at its "
                             "tip", about.name)
        if seen.problem is not None:
            return Step(step, WAITING, stage=stage, waits=(seen.problem,))
        argv = _command_argv(step, checking.stage_entry(state, step, stage), seen)
        if (argv is not None and seen.head is not None
                and checking.passes(state, stage, step, tip=seen.head, argv=argv)):
            return Step(step, DONE, stage=stage)
        waits = _before_a_run(stage, seen, f"run {step} on")
        return Step(step, WAITING if waits else READY, stage=stage, waits=waits)

    return row


#: The function that says each step's state. A step with no row reads `NOT_BUILT`,
#: and a skipped step is read before its row is asked. A step of the user's own has
#: no row here: `row_of` gives it its own.
ROWS: dict[str, Row] = {DESIGN: _design, VERIFIES: _verify_design, QUESTIONS: _docket,
                        COMMISSION: _commission, BUILD: _build, CHECK: _check,
                        RENDER: _render, VERIFY_BUILD: _verify_build, FIX: _fix,
                        FINISH: _finish, RATIFY: _ratify, RETRO: _retro}


def row_of(step: str, entry: Mapping | None) -> Row | None:
    """The row of the step `step`, whose entry in the flow is `entry`: its row in
    `ROWS`, the command or the report row for a step of the user's own, else None. A
    step of the user's own is told apart before `ROWS` is asked, as one may be called
    `fix`."""
    if entry is not None and flows.is_user_step(entry):
        if entry.get("does") == flows.COMMAND:
            return command_row(step)
        if entry.get("does") == flows.REPORT:
            return report_row(step)
        return None
    return ROWS.get(step)


# -- a hold on a stage -------------------------------------------------------------------

def answer(name: str, question: states.Question) -> str:
    """The command that records the operator's answer to `question` of the round
    `name`: the operator chooses a key where the question offers options, and says a
    sentence where it offers none. Everything that prints the command for a question asks
    here, so the line is one that runs once its placeholders are filled."""
    how = "--chose K" if question.options else corrections.TEXT_AND_SAID.lstrip()
    return f"moxi rounds rule {name} {question.id} {how} --record PTR"


def held_by(state: states.State, stage: str, *, name: str = "ROUND",
            on_closed: Callable[[str], bool] | None = None) -> tuple[Unmet, ...]:
    """What the questions that hold the stage `stage` make it wait for, in the order
    they were asked: each names the question and the command that records the
    operator's answer, of kind `QUESTION` with the question its subject. Empty when
    nothing holds the stage."""
    return tuple(
        Unmet(f"{one.id} holds {stage}: {one.text}", answer(name, one), kind=QUESTION,
              subject=one.id)
        for one in holds.on_stage(state, stage, on_closed=on_closed))


def held_unbuilt(state: states.State, stage: str, *, name: str = "ROUND",
                 on_closed: Callable[[str], bool] | None = None) -> tuple[Unmet, ...]:
    """What the questions that would hold the stage `stage`, not declared yet, make a
    `commission` that declares it wait for: a question whose `blocks` is every stage
    holds a stage the moment it is declared, so nothing is declared while one is
    open. Each names the operator's ways past it, of kind `QUESTION` with the question
    its subject."""
    found = []
    for one in holds.on_stage(state, stage, on_closed=on_closed):
        said = ("holds every stage" if one.blocks == questions.ALL
                else f"names {stage}")
        found.append(Unmet(
            f"{one.id} {said}, so it holds {stage} the moment commission declares it: "
            f"{one.text}",
            f"the operator rules it ({answer(name, one)}), withdraws or parks it "
            f"(moxi rounds rule {name} withdraw:{one.id} --record PTR, or "
            f"park:{one.id} --until WHAT), or narrows it (moxi rounds rule {name} "
            f"narrow:{one.id}=LIST|none --record PTR)", kind=QUESTION, subject=one.id))
    return tuple(found)


# -- the steps of a round ----------------------------------------------------------------

def order(steps) -> tuple[tuple[str, Mapping | None], ...]:
    """The steps a flow whose entries are `steps` has, in order, each with its entry:
    the listed ones as listed, and the ones it has without listing them beside the
    step each comes with."""
    found: list[tuple[str, Mapping | None]] = [
        (str(entry.get("step")), entry) for entry in steps]
    for step, side, beside in _UNLISTED:
        names = [name for name, _entry in found]
        if step in names or beside not in names or not flows.has(steps, step):
            continue
        found.insert(names.index(beside) + (side == _AFTER),
                     (step, flows.entry_of(steps, step)))
    return tuple(found)


def _ordered(state: states.State) -> tuple[tuple[str, Mapping | None], ...]:
    """The steps of the round's flow in order (`order`), with the `done-when` step
    after `check` (or `build`) where a stage names `done_run` and the flow has no step
    of that name: it is no step of the flow, and no worker is given it."""
    found = list(order(state.steps))
    names = [name for name, _entry in found]
    if done_when.STEP in names or not done_when.runs_anywhere(state):
        return tuple(found)
    beside = CHECK if CHECK in names else "build"
    if beside in names:
        found.insert(names.index(beside) + 1, (done_when.STEP, None))
    return tuple(found)


def _is_of_a_stage(step: str) -> bool:
    # A step of the user's own is done for each build, like the stage steps.
    return flows.STEPS.get(step, flows.STAGE) == flows.STAGE


def _read(state: states.State, step: str, entry: Mapping | None, about: Asked, *,
          ignore_skip: bool = False) -> Step:
    if step == done_when.STEP and about.stage is not None:
        entry = checking.stage_entry(state, step, about.stage) or entry
    # The questions step's own row reads its skip: such a skip lets a stage past the
    # questions it lists, and the stage is held again by one asked afterwards.
    # `ignore_skip` reads the row as if the skip were not there, so a done-when line
    # can see an answer given before the skip.
    if (not ignore_skip and step != QUESTIONS
            and skips.is_skipped(state, step, about.stage)):
        return Step(step, SKIPPED, stage=about.stage, entry=entry)
    row = row_of(step, entry)
    if row is not None:
        return dataclasses.replace(row(state, about), entry=entry)
    waits = ()
    if step in HELD and about.stage is not None:
        waits = held_by(state, about.stage, name=about.name, on_closed=about.on_closed)
    return Step(step, NOT_BUILT, stage=about.stage, waits=waits, entry=entry)


def _has(step: str, stage: str | None, seen: Mapping[str, Seen] | None,
         state: states.State) -> bool:
    """Whether the stage has the step: a stage whose repo, as read, declares no check
    has no `check` step, and only a stage that names `done_run`, or a round whose flow
    has a step of its own of that name, has a `done-when` step."""
    if step == done_when.STEP:
        return done_when.has_step(state, stage)
    if step != CHECK or stage is None or seen is None or stage not in seen:
        return True
    found = seen[stage]
    return found.problem is not None or found.check is not None


def _each(state: states.State, name: str, on_closed: Callable[[str], bool] | None,
          register: states.State | None,
          seen: Mapping[str, Seen] | None, but: Collection[str] = ()) -> Iterator[Step]:
    planned = [stage.id for stage in stages.in_plan(state)]
    for step, entry in _ordered(state):
        if step in but:
            continue
        of_stages = planned if _is_of_a_stage(step) and planned else [None]
        for stage in of_stages:
            if _has(step, stage, seen, state):
                yield _read(state, step, entry, Asked(name, stage, on_closed, register, seen))


def of(state: states.State, *, name: str = "ROUND",
       on_closed: Callable[[str], bool] | None = None,
       register: states.State | None = None,
       seen: Mapping[str, Seen] | None = None,
       but: Collection[str] = ()) -> tuple[Step, ...]:
    """Every step of the round `state` is of, in order, each with its state. `name`
    is the round's name, for the commands a wait prints, `on_closed` answers whether
    a round, by name, is closed (`questions.is_closed` when left out), `register`
    is the state of the project's log and `seen` what was read of each open build
    (see `Asked`). The steps named in `but` are left out, and their rows not asked."""
    return tuple(_each(state, name, on_closed, register, seen, but))


def one(state: states.State, step: str, stage: str | None = None, *,
        name: str = "ROUND", on_closed: Callable[[str], bool] | None = None,
        register: states.State | None = None,
        seen: Mapping[str, Seen] | None = None,
        ignore_skip: bool = False) -> Step | None:
    """The step `step` of the round, for the stage `stage` when it is a step of one
    stage; None when the round's flow has no such step, or the stage has none. The
    questions step asked of a stage reads the questions that hold that stage. With
    `ignore_skip`, a skip of the step is left out and the row is read."""
    if not _has(step, stage, seen, state):
        return None
    for found, entry in _ordered(state):
        if found == step:
            return _read(state, step, entry,
                         Asked(name, stage, on_closed, register, seen),
                         ignore_skip=ignore_skip)
    return None


def is_settled(state: states.State, step: str, stage: str | None = None, *,
               on_closed: Callable[[str], bool] | None = None) -> bool:
    """Whether nothing waits on the step any longer: it is done or skipped, or the
    round's flow has no such step."""
    found = one(state, step, stage, on_closed=on_closed)
    return found is None or found.settled


def current(state: states.State, *, name: str = "ROUND",
            on_closed: Callable[[str], bool] | None = None,
            register: states.State | None = None,
            seen: Mapping[str, Seen] | None = None) -> Step | None:
    """The step the round is at: the first, in order, that is neither done nor
    skipped. None when every step is, and for a round that has ended."""
    if state.status != states.OPEN:
        return None
    return next((step for step in _each(state, name, on_closed, register, seen)
                 if not step.settled), None)


# -- what the index keeps ----------------------------------------------------------------

def _never(_name: str) -> bool:
    return False


def at(state: states.State):
    """The step the round is at, as one `(id, body)` for the index: the step, its
    stage and its state, or nothing for a round at no step.

    Git is not read here. Where the step is one whose state git says, the body has
    `git` true: whoever lists the row reads the step again, with git read.

    Only the round's own log is read, so a question parked until another round
    closes is read as parked. The body then names those rounds in `until`: once one
    of them is closed, whoever lists the row reads the step from the log again."""
    found = current(state, on_closed=_never)
    until = sorted({one.until[len(questions.UNTIL_ROUND):] for one in state.questions
                    if one.state == questions.PARKED
                    and (one.until or "").startswith(questions.UNTIL_ROUND)})
    if found is None and not (until and state.status == states.OPEN):
        return
    body = {"step": None, "stage": None, "state": None}
    if found is not None:
        body = {"step": found.step, "stage": found.stage, "state": found.state}
        if found.unread:
            body["git"] = True
    if until:
        body["until"] = until
    yield "step", body


def said(step: Mapping | None) -> str:
    """A step as data, in words: `verify-design, waiting` or `commission of B2,
    not-built`; `none` for a round at no step."""
    if step is None or step.get("step") is None:
        return "none"
    stage = "" if step.get("stage") is None else f" of {step['stage']}"
    return f"{step['step']}{stage}, {step['state']}"


__all__ = ["NOT_DUE", "WAITING", "READY", "DONE", "SKIPPED", "STATES", "NOT_BUILT",
           "SETTLED", "HELD", "COMMISSION", "REPO", "FROZEN", "MOVED", "VERIFIED",
           "QUESTION", "AFTER", "TRACE", "WAIT_KINDS", "BUILD", "CHECK", "RENDER", "FINISH",
           "FIX", "OWES_FIX", "FIX_UNSETTLED", "FIX_LATER_ONLY", "FIX_NOTHING_OPEN",
           "RATIFY",
           "RATIFY_OFF", "RETRO", "Seen", "Asked",
           "Step", "Row",
           "ROWS", "report_row", "command_row", "row_of", "answer",
           "held_by", "held_unbuilt", "order", "of", "one", "is_settled", "current", "at",
           "said"]
