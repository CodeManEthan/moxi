"""The close of a round: what it waits for, and the event that closes it.

A round closes itself. No verb closes one: after every write to a round the write path
asks `entry(state)` of the log as it then stands, and appends the event it gives. So
the write that leaves nothing waited for is the one that closes the round, and a close
that stopped short is made by the next write, whatever that write is.

`waits(state)` is the close condition, as what is still waited for. Each function in
`CONDITIONS` is one part of it and gives a line for each thing that part waits for:

- the plan is done: every step of the round's flow is done or skipped, and every stage
  of its plan is finished; a flow with a `build` step needs at least one finished stage;
- nothing is open: no build is open, no question holds the close (`holds.on_close`),
  none open or parked, no waiting item is open (`waiting_items`), and no switch is
  open (`switches.open_of`), due or not, with a stage or without one;
- every decision that is the operator's (`decisions.to_rule`: the flow has a `ratify`
  step that is not skipped, the project's `ratify` setting names its weight, and a
  finished build declared it) is ruled, and every finished build has a report that
  declares its decisions, a build report or a majors report naming its stage; unless
  the operator skipped `ratify`, the flow has no `ratify` step, or the project's
  `ratify` setting is `off`;
- every other minor decision of a finished build is settled by the lead
  (`decisions.to_settle`), read in every flow; a reject the lead settled owes its fix
  as a waiting item, which the second part reads;
- the round's done-when line, where it has one, is answered `yes`, or `wait` with its
  `until`, by its newest retro report (`done_when.round_waits`); a `wait` meets it, and
  its `until` stays shown with the round. A round whose flow has no retro step, or
  skips it, has nobody to answer, and its close does not wait on the line.

The `ratify` step is read in the third part and not as a step. Its row and that part
read the same decisions (`decisions.to_rule`); the part also waits for each finished
build's report that declares its decisions. The project's setting it reads
is passed in (`ratify`), since nothing here reads the config. A round with a `retro`
step waits for that step like any other; the step is due once the close waits for
nothing else (`waits_before_retro`, which does not read the round's done-when line, the
retro report being what answers it), and done once a retro report is recorded.

`ends(state, name)` gives, for each line of the last four parts, the command that ends
what the line names, which `moxi rounds next` prints under it for a round at no step.

Whether the round closes reads its own log alone: a question parked until another
round closes keeps this one open whether or not that round has closed. How such a
question is named in a line is another matter, since it reads as open once that round
has closed: whoever prints the lines beside its own reading of the questions passes
`on_closed`, the answer it read them with, so one question has one state in what it
prints.

A finished build reads as done in every step of its stage without a read of git, so
the close reads no git.

The closing event holds the round's numbers (`numbers.of`), counted from its log as the
close finds it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence

from . import builds as built
from . import decisions, done_when, findings, flows, folders, holds, questions, report_block
from . import stages, steps, switches, write
from . import numbers as counted
from . import settings as own
from . import waits as waiting_items
from . import state as states

#: The event that closes a round.
CLOSED = "round.closed"
#: The step whose presence in a flow means the round builds.
BUILD = "build"

#: The step that ratifies decisions, which the close reads as its third part.
RATIFY = steps.RATIFY
#: The project's `ratify` setting that puts no decision to the operator.
RATIFY_OFF = steps.RATIFY_OFF
#: The setting read when none is passed.
RATIFY_DEFAULT = "majors"
#: The command that marks an install step done.
INSTALLED = "moxi rounds installed"


Closed = Callable[[str], bool]


def _never(_name: str) -> bool:
    # A question parked until another round closes keeps this round open whether or
    # not that round has closed: it then reads as open. So no other log is read.
    return False


def _plan_done(state: states.State, on_closed: Closed, ratify: str, *,
               but: tuple[str, ...] = (),
               seen: Mapping[str | None, steps.Seen] | None = None,
               every: Sequence[steps.Step] | None = None) -> Iterator[str]:
    """The plan is done: each step of the flow is done or skipped, each stage of the
    plan is finished, and a round that builds has finished at least one. The steps in
    `but` are not read; `seen` is what was read of the open builds from git, as
    `steps.of` takes it. `every` is the round's steps as `steps.of` already read them
    with that `seen`, which are then not read again."""
    if every is None:
        # The setting is passed to the steps as their rows read it, under no stage,
        # unless the caller read the settings there already.
        read = dict(seen or {})
        read.setdefault(None, steps.Seen(ratify=ratify))
        every = steps.of(state, on_closed=on_closed, but=but, seen=read)
    for step in every:
        # The questions step waits for exactly the open questions, and the ratify
        # step for exactly what the third part names; each is named one by one there.
        if step.step not in (steps.QUESTIONS, RATIFY) and not step.settled:
            yield f"step {steps.said(step.data())}"
    finished = questions.finished_stages(state)
    planned = stages.in_plan(state)
    for stage in planned:
        if stage.id not in finished:
            yield f"stage {stage.id}, not finished"
    if builds(state) and not planned:
        yield "a finished stage: the plan holds none"


#: A line of what the close waits for, with what gives the command that ends it from
#: the round's name; None where a step of the round names the command.
_Held = tuple[str, Callable[[str], str] | None]


def _open_now(state: states.State, on_closed: Closed, ratify: str) -> Iterator[_Held]:
    for build in built.builds(state):
        if build.ended is None and not decisions.finished(state, build):
            yield f"build of {build.stage}, open", None
    for question in holds.on_close(state):
        reads = questions.current(question, state, on_closed=on_closed)
        yield (f"question {question.id}, {reads}",
               lambda name, question=question: steps.answer(name, question))
    for wait in waiting_items.open_of(state):
        yield (f"waiting item {wait.key}, open",
               lambda name, key=wait.key: waiting_items.mark_line(name, key))
    for one in switches.open_of(state):
        yield (f"switch {one.id}, open",
               (lambda name: INSTALLED) if one.kind == switches.INSTALL
               else lambda name, id_=one.id: switches.mark_line(name, id_))


def _to_ratify(state: states.State, on_closed: Closed, ratify: str) -> Iterator[_Held]:
    if decisions.not_ratified(state) is not None or ratify == RATIFY_OFF:
        return
    to_rule = {one.key for one in decisions.to_rule(state, ratify)}
    for build in decisions.finished_builds(state):
        if not _declared(state, build):
            yield (f"a report that declares the decisions of {build.stage}'s build: a "
                   f"build report, or a majors report naming {build.stage}",
                   report_line)
        for decision in decisions.of_build(state, build):
            if decision.key in to_rule:
                yield (f"decision {decision.key}, {decision.weight} and not yet ruled",
                       lambda name, key=decision.key: decisions.rule_line(name, key))


def _to_settle(state: states.State, on_closed: Closed, ratify: str) -> Iterator[_Held]:
    for decision in decisions.to_settle(state, ratify):
        yield (f"decision {decision.key}, minor, not yet settled by the lead",
               lambda name, key=decision.key: decisions.settle_line(name, key))


def _to_answer(state: states.State, on_closed: Closed, ratify: str) -> Iterator[_Held]:
    for line in done_when.round_waits(state):
        yield line, retro_line


def _nothing_open(state: states.State, on_closed: Closed, ratify: str) -> Iterator[str]:
    """Nothing is open: no build, no question that holds the close, no waiting item
    and no switch. Which questions hold it is the hold rule's to say; this names each as
    it reads now. A switch is read from the log alone, as the fold leaves it: nothing
    here reads the config."""
    return (line for line, _ends in _open_now(state, on_closed, ratify))


def _ratified(state: states.State, on_closed: Closed, ratify: str) -> Iterator[str]:
    """Every decision that is the operator's is ruled, and every finished build has a
    report that declares its decisions; or `ratify` is skipped, not in the flow, or
    off."""
    return (line for line, _ends in _to_ratify(state, on_closed, ratify))


def _settled(state: states.State, on_closed: Closed, ratify: str) -> Iterator[str]:
    """Every minor decision of a finished build that is not the operator's is settled
    by the lead, in every flow."""
    return (line for line, _ends in _to_settle(state, on_closed, ratify))


def _answered(state: states.State, on_closed: Closed, ratify: str) -> Iterator[str]:
    """The round's done-when line is answered by its retrospective, where it has one
    and a retro step to answer it."""
    return (line for line, _ends in _to_answer(state, on_closed, ratify))


def report_line(name: str) -> str:
    """The command that records a report declaring a finished build's decisions, with
    the command that prints the block such a report holds."""
    return (f"moxi rounds verdict {name} <your report>, a report with the block from: "
            f"moxi rounds next --schema {report_block.BUILD}")


def retro_line(name: str) -> str:
    """The command that records a retro report answering the round's done-when line."""
    return (f"moxi rounds verdict {name} <your report>, a report with the block from: "
            f"moxi rounds next --schema {report_block.RETRO}")


def _declared(state: states.State, build: built.Build) -> bool:
    """Whether a report recorded while `build` was its stage's declares its decisions:
    a build report of it, or a majors report whose stages name it."""
    for event in states.with_rereads(state):
        if (event.get("type") != "verdict.recorded"
                or not findings.within(state, build, event.get("n"))):
            continue
        if event.get("kind") == report_block.BUILD and event.get("stage") == build.stage:
            return True
        if (event.get("kind") == report_block.MAJORS
                and build.stage in (event.get("stages") or ())):
            return True
    return False


#: The parts of the close condition, in the order their lines are given. Each takes
#: the round's state, what answers whether another round is closed, and the project's
#: `ratify` setting, and gives a line for each thing it waits for. That answer may
#: change how a line reads, never whether the part gives one.
CONDITIONS: tuple[Callable[[states.State, Closed, str], Iterator[str]], ...] = (
    _plan_done, _nothing_open, _ratified, _settled, _answered)


def builds(state: states.State) -> bool:
    """Whether the round's flow has a `build` step."""
    return flows.has(state.steps, BUILD)


def waits(state: states.State, *, on_closed: Closed | None = None,
          ratify: str | None = None,
          seen: Mapping[str | None, steps.Seen] | None = None,
          every: Sequence[steps.Step] | None = None) -> tuple[str, ...]:
    """What the close of the round `state` is of waits for, a line each; empty when
    nothing is, which is when the round closes. It reads the state alone, unless `seen`
    gives what was read of the open builds from git (`checking.seen_of`): a caller that
    shows a round's step with that read gives it here too, so the close line reads each
    step as the step line does. Whether the round closes is decided without it: the
    close waits for every stage to be finished, and a finished stage's steps are done
    on the log. A caller that already read the round's steps with that `seen`, and with
    the `ratify` setting under no stage where the flow has a `ratify` step, gives them
    as `every`, and they are not read again.

    `on_closed` answers whether another round, by name, is closed, for how a question
    parked until one is reads in its line; left out, no round reads as closed and
    such a question is named as parked. The lines are as many either way. `ratify`
    is the project's `ratify` setting (`ratify_of`), `majors` when left out."""
    asked = _never if on_closed is None else on_closed
    setting = RATIFY_DEFAULT if ratify is None else ratify
    # Step rows, including retro's nested read, and the remaining conditions ask the
    # same history. The decision readers keep that shared computation for them.
    lines = list(_plan_done(state, asked, setting, seen=seen, every=every))
    for condition in CONDITIONS[1:]:
        lines += condition(state, asked, setting)
    return tuple(lines)


def ends(state: states.State, name: str, *, on_closed: Closed | None = None,
         ratify: str | None = None) -> dict[str, str]:
    """The command that ends each thing the close of the round `name` waits for that
    somebody put in the round, by the line `waits` gives for it with the same
    `on_closed` and `ratify`: a question's ruling, a waiting item's or a switch's mark,
    the verdict of a report that declares a build's decisions or answers the round's
    done-when line, a decision's ruling or its settling. A line of the first part, a
    step or a stage, and an open build have none here: the step that is next in the
    round names its command. It reads the state alone."""
    asked = _never if on_closed is None else on_closed
    setting = RATIFY_DEFAULT if ratify is None else ratify
    return {line: make(name)
            for part in (_open_now, _to_ratify, _to_settle, _to_answer)
            for line, make in part(state, asked, setting) if make is not None}


def waits_before_retro(state: states.State, *, ratify: str | None = None
                       ) -> tuple[str, ...]:
    """What the close of the round waits for apart from its retro step, a line each:
    the retrospective is due once this is empty. It reads the state alone, as the
    close does, so no other round reads as closed."""
    setting = RATIFY_DEFAULT if ratify is None else ratify
    lines = list(_plan_done(state, _never, setting, but=(steps.RETRO,)))
    for condition in CONDITIONS[1:]:
        if condition is not _answered:
            lines += condition(state, _never, setting)
    return tuple(lines)


def ratify_of(settings, name: str) -> str:
    """The `ratify` setting of the project the round `name` is of."""
    return str(own.round_setting(settings, folders.split(name)[0], RATIFY))


def is_due(state: states.State, *, ratify: str | None = None) -> bool:
    """Whether the round is to be closed now: it is open and its close waits for
    nothing."""
    return state.status == states.OPEN and not waits(state, ratify=ratify)


def entry(state: states.State, *, ratify: str | None = None,
          at: str | None = None) -> write.Entry | None:
    """The event that closes the round `state` is of, or None while it is not to be
    closed: it has ended, or its close waits for something. `at` is the time the event
    is appended at, which the round's time in its last step runs to."""
    if not is_due(state, ratify=ratify):
        return None
    return write.Entry(CLOSED, {"numbers": counted.of(
        state, ended_at=at, ratify=RATIFY_DEFAULT if ratify is None else ratify)})


def said(waited: tuple[str, ...] | list[str]) -> str:
    """What a close waits for, as the line `show` gives an open round."""
    if not waited:
        return "close waits for: nothing; the next write to the round closes it"
    return f"close waits for: {'; '.join(waited)}"


__all__ = ["CLOSED", "BUILD", "INSTALLED", "RATIFY", "RATIFY_OFF", "RATIFY_DEFAULT",
           "CONDITIONS", "builds", "ends", "waits", "waits_before_retro", "ratify_of",
           "is_due", "entry", "report_line", "retro_line", "said"]
