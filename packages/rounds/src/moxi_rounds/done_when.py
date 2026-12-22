"""Done-when lines: what can be run or seen once a build stage, or a round, does what it
is for, who answers each line, and the answer.

**A stage's line.** Every build stage a design declares carries `done_when`, one line.
`done_when = "tests"` is the plain form, "the tests pass" (`is_tests`: the line read
with case, punctuation and the words "the", "all", "are" and "green" left out is
`tests`, `tests pass` or `tests passed`). A stage that names `touches` (the running
fleet, a real harness, an outside program) or `systems` (macOS, Windows) names a real
check there, and the freezing refuses the tests form for it (`tests_problems`). The
line, `touches` and `done_run` are recorded with the stage (`declared`). Until the
stage has a build (never commissioned, or its build dropped) a later block may change
them, and the freezing records the change (`changed`); from its commission on they
never change (`keeps_its_line`). A stage recorded with no line gains the one a later
block gives it (`gained`), which the freezing records in what it added.

**Who answers it** (`owner`):

- `RUN`, a stage that names `done_run`: code. The stage has a command step,
  `done-when` (`STEP`), whose argv is its `done_run`, a command step's placeholders
  filled (`entry`). `moxi rounds check` runs it right after the stage's check passes
  at the tip (`checking.check`), and `moxi rounds check ROUND B<n> --step done-when`
  runs it alone. Yes is exit 0 at the tip.
- `CHECK`, the tests form on a stage with neither `touches` nor `systems`: the check
  step, which finish's gate 3 holds. Nothing more is asked.
- `CHECKER`, any other line: the checker, in the build report's `[done_when]` table
  (`report_unmet`), `answer` yes, no or wait, with what it `ran` and `saw`, and `until`
  for a wait. A wait is one more waiting item of the build, `B<n>.W<k>`, its text the
  `until` line (`fields`).

Finish's gate 12 (`gate`) refuses while the line is unanswered at the tip by its owner.

**The round's line.** A round of two or more build stages has one done-when line of its
own, the block's top `done_when`, recorded with the version; the newest version that
declares one gives it (`round_line`). A later block may give another, which the
freezing records (`round_changed`), and never drops it (`keeps_round_line`). Its
retrospective answers it in the same table (`retro_unmet`), and the close waits for a
`yes` or a `wait` (`round_waits`); a `wait` meets it, and its `until` stays shown with
the round (`round_shown`). A round whose flow has no retro step, or skips it, has
nobody to answer, and its close does not wait on the line.

**What the freezing asks for** (`missing`): a `done_when` on each build stage first
declared in the version; a stage on record before, by an earlier version or at
`commission`, is not asked for one. The round's line, when the round has none on
record, the version first declares a build stage and the plan then holds two or more.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping

from . import builds, design_block, findings, flows, questions, report_block, skips
from . import state as states
from .errors import Problem, Unmet

#: The key of a done-when line, a stage's and the round's.
KEY = "done_when"
#: The step of a stage that runs its `done_run`.
STEP = "done-when"
#: The plain form of a line.
TESTS = "tests"
#: What outside its package a stage may touch.
TOUCHES = design_block.TOUCHES

#: Who answers a stage's line.
CHECK = "check"
RUN = "run"
CHECKER = "checker"

#: A checker's answers, as a report's `[done_when]` gives them.
YES = report_block.ANSWER_YES
NO = report_block.ANSWER_NO
WAIT = report_block.ANSWER_WAIT
#: The answers that meet a line.
MEETS = (YES, WAIT)

#: The keys of a freezing's `added` that record a changed line: a stage's, by stage
#: and key, and the round's.
CHANGED = "done_when_changed"
ROUND_CHANGED = "round_done_when_changed"

_LEFT_OUT = frozenset({"the", "all", "are", "green"})
_TESTS_FORMS = frozenset({"tests", "tests pass", "tests passed"})
_WORD = re.compile(r"[a-z0-9]+")


def is_tests(text: str | None) -> bool:
    """Whether a line says only that the tests pass: with case, punctuation and the
    words "the", "all", "are" and "green" left out, it reads `tests`, `tests pass` or
    `tests passed`."""
    if not isinstance(text, str):
        return False
    words = [one for one in _WORD.findall(text.lower()) if one not in _LEFT_OUT]
    return " ".join(words) in _TESTS_FORMS


def declared(stage: design_block.Stage) -> dict:
    """A build stage's line, `touches` and `done_run` as an event declares it, each
    only when the block gives it."""
    found: dict[str, object] = {}
    if stage.done_when is not None:
        found[KEY] = stage.done_when
    if stage.touches:
        found["touches"] = list(stage.touches)
    if stage.done_run:
        found["done_run"] = list(stage.done_run)
    return found


def owner(stage) -> str | None:
    """Who answers the line of `stage`, as its record gives it: `RUN`, `CHECK` or
    `CHECKER`; None for a stage with no line on record."""
    if stage is None or getattr(stage, "done_when", None) is None:
        return None
    if stage.done_run:
        return RUN
    if is_tests(stage.done_when) and not stage.touches and not stage.systems:
        return CHECK
    return CHECKER


def of_stage(state: states.State, stage_id: str | None) -> states.Stage | None:
    """The stage `stage_id` as the round's record holds it, or None."""
    return next((one for one in state.stages if one.id == stage_id), None)


def entry(stage) -> dict | None:
    """The flow entry of the stage's `done-when` command step, its argv the stage's
    `done_run`; None for a stage that names none."""
    if stage is None or not getattr(stage, "done_run", None):
        return None
    return {"step": STEP, "does": flows.COMMAND, "argv": list(stage.done_run)}


def has_step(state: states.State, stage_id: str | None) -> bool:
    """Whether the stage `stage_id` (None for no stage) has a `done-when` step: its
    record names `done_run`, or the round's flow has a step of its own of that name."""
    return ((stage_id is not None and entry(of_stage(state, stage_id)) is not None)
            or any(one.get("step") == STEP for one in state.steps))


def runs_anywhere(state: states.State) -> bool:
    """Whether some stage of the round names `done_run`."""
    return any(one.done_run for one in state.stages)


# -- the freezing ------------------------------------------------------------------------

def _recorded(state: states.State) -> dict[str, states.Stage]:
    return {one.id: one for one in state.stages}


def tests_problems(state: states.State, block: design_block.DesignBlock) -> list[Problem]:
    """A build stage that names `touches` or `systems` and says only that the tests
    pass: such a stage names a real check where it reaches."""
    problems = []
    for stage in block.stages:
        if stage.round is not None or not is_tests(stage.done_when):
            continue
        has = "touches" if stage.touches else "systems" if stage.systems else None
        if has is None:
            continue
        problems.append(Problem(
            stage.line_of(KEY),
            f"{stage.id} names `{has}` and its `{KEY}` says only that the tests pass: a "
            f"stage that reaches {', '.join(stage.touches or stage.systems)} names a "
            "real check there",
            f"say in {KEY} what is run or looked at there and what it shows, and give "
            "done_run = [...] where a command answers it"))
    return problems


def missing(state: states.State, block: design_block.DesignBlock) -> list[Problem]:
    """A build stage first declared in this version with no `done_when`; and the
    round's line, missing where the round has none on record, the version first
    declares a build stage and the plan then holds two or more."""
    recorded = _recorded(state)
    problems = []
    new = [stage for stage in block.stages
           if stage.round is None and stage.id not in recorded]
    for stage in new:
        if stage.done_when is None:
            problems.append(Problem(
                stage.line_of("id"),
                f"the build stage {stage.id} is new to the round and has no `{KEY}`: "
                "every build stage says what can be run or seen once it does what it "
                "is for",
                f'add {KEY} = "<what is run or seen, in one line>", or {KEY} = '
                f'"{TESTS}" where the tests passing is all it shows'))
    if new and block.done_when is None and round_line(state) is None:
        left = questions.left_stages(state)
        builds = {one.id for one in state.stages
                  if one.repo is not None and one.id not in left}
        builds |= {stage.id for stage in new}
        if len(builds) >= 2:
            problems.append(Problem(
                block.done_when_line or block.line,
                f"the round plans {len(builds)} build stages and its block has no "
                f"`{KEY}` at its top: a round of two or more says what can be run or "
                "seen once the whole of it is done",
                f'add {KEY} = "<one line>" at the top of the block; the retrospective '
                "answers it"))
    return problems


def _said(value) -> str:
    if not value:
        return "none"
    return repr(value) if isinstance(value, str) else str(list(value))


def has_build(state: states.State, stage_id: str) -> bool:
    """Whether the stage `stage_id` has a build: it was commissioned, and its last
    build was not dropped."""
    build = builds.current(state, stage_id)
    return build is not None and build.ended != builds.DROPPED


def _compared(state: states.State, block: design_block.DesignBlock):
    """Each recorded build stage the block declares in the same repo and branch, as
    `(stage, have, differ)`: `differ` the keys of the line, `touches` and `done_run`
    the block gives otherwise than the record, each `(key, was, now)`. A stage that
    gains a line (`gained`) has none that differ."""
    recorded = _recorded(state)
    left = questions.left_stages(state)
    for stage in block.stages:
        have = recorded.get(stage.id)
        if have is None or stage.id in left or have.round or stage.round:
            continue
        if (have.repo, have.branch) != (stage.repo, stage.branch) or gained(have, stage):
            continue
        differ = [(key, was, now) for key, was, now in (
            (KEY, have.done_when, stage.done_when),
            ("touches", tuple(have.touches), tuple(stage.touches)),
            ("done_run", have.done_run, stage.done_run))
            if was != now and (was or now)]
        yield stage, have, differ


def keeps_its_line(state: states.State,
                   block: design_block.DesignBlock) -> list[Problem]:
    """A recorded stage's line, `touches` and `done_run` never change once it has a
    build: a block that gives it others is refused, so no changed line is left unread.
    A stage with no build may change them (`changed`), but never drops its line; a
    stage recorded with no line may gain one (`gained`)."""
    problems = []
    for stage, have, differ in _compared(state, block):
        building = has_build(state, stage.id)
        for key, was, now in differ:
            if not building and (key != KEY or now is not None):
                continue
            problems.append(Problem(
                stage.line_of(key),
                f"{stage.id} is recorded with {key} {_said(was)}, and the block gives "
                f"it {_said(now)}: " + (
                    "a stage's done-when line, touches and done_run are recorded with "
                    "it and never change once it is commissioned" if building else
                    "a stage's done-when line is changed by a block that gives another, "
                    "never dropped"),
                f"give {stage.id} the {key} it is recorded with, and other work to a "
                "[[stage]] under an id the round has not used" if building else
                f"give {stage.id} the {key} it is recorded with, or the line it "
                "changes to"))
            break
    return problems


def changed(state: states.State,
            block: design_block.DesignBlock) -> dict[str, dict[str, dict]]:
    """What the block changes of the line, `touches` and `done_run` of each recorded
    stage that has no build, by stage and key, each `{"was", "now"}`: the freezing
    records it, and the stage reads the block's from then on."""
    found: dict[str, dict[str, dict]] = {}
    for stage, _have, differ in _compared(state, block):
        if not differ or has_build(state, stage.id) or stage.done_when is None:
            continue
        found[stage.id] = {key: {"was": _kept(was), "now": _kept(now)}
                           for key, was, now in differ}
    return found


def _kept(value):
    return list(value) if isinstance(value, tuple) else value


def keeps_round_line(state: states.State,
                     block: design_block.DesignBlock) -> list[Problem]:
    """A round with a line on record keeps one: a block with no `done_when` at its top
    is refused, naming the line, so it never goes away unsaid. A block that gives
    another changes it (`round_changed`)."""
    line = round_line(state)
    if line is None or block.done_when is not None:
        return []
    return [Problem(
        block.line,
        f"the round has the done-when line {line!r} on record, and the block has no "
        f"`{KEY}` at its top: a round's line is changed by a block that gives another, "
        "never dropped",
        f"put {KEY} = {json.dumps(line, ensure_ascii=False)} back at the top of the block, or give the line it "
        "changes to")]


def round_changed(state: states.State, block: design_block.DesignBlock) -> dict | None:
    """The round's line the block changes, `{"was", "now"}`: the freezing records it
    and says so. None where the round had no line, or the block keeps it."""
    line = round_line(state)
    if line is None or block.done_when is None or block.done_when == line:
        return None
    return {"was": line, "now": block.done_when}


def changed_lines(added: Mapping) -> list[str]:
    """What a freezing prints of the lines it changed, one line each."""
    lines = []
    for stage_id, keys in (added.get(CHANGED) or {}).items():
        lines += [f"changed: {stage_id} {key} {_said(one.get('was'))} to "
                  f"{_said(one.get('now'))}" for key, one in keys.items()]
    one = added.get(ROUND_CHANGED)
    if isinstance(one, dict):
        lines.append(f"changed: the round's done-when line {one.get('was')!r} to "
                     f"{one.get('now')!r}")
    return lines


def gained(have: states.Stage, stage: design_block.Stage) -> bool:
    """Whether the block gives a stage recorded with no done-when line one: the
    freezing records it, and the stage keeps it from then on."""
    return have.done_when is None and stage.done_when is not None


#: What a freezing refuses of a block's done-when lines, each `check(state, block)`.
CHECKS = (tests_problems, missing, keeps_its_line, keeps_round_line)


# -- reports -----------------------------------------------------------------------------

def _not_asked(why: str, table: str = "[done_when]") -> Unmet:
    return Unmet(f"the report answers a done-when line in {table}, and {why}: nothing "
                 "asked for an answer", f"take {table} out of the report")


def report_unmet(state: states.State, block: report_block.ReportBlock, *,
                 name: str) -> list[Unmet]:
    """What refuses a build report's `[done_when]` against the record: missing where
    the stage's line is the checker's to answer, and present where it is not."""
    if block.kind != report_block.BUILD:
        return []
    stage = of_stage(state, block.stage)
    who = owner(stage)
    if who == CHECKER and block.done_when is None:
        return [Unmet(
            f"{block.stage} has the done-when line {stage.done_when!r}, which the "
            "checker answers, and the report has no [done_when]: a report of the build "
            "answers it every time, a re-check too",
            '[done_when] with answer = "yes", "no" or "wait", ran and saw in a line '
            f"each, and until with a wait; moxi rounds brief {name} {block.stage} --role "
            "check carries the line")]
    if who != CHECKER and block.done_when is not None:
        why = {None: f"{block.stage} has no done-when line on record",
               CHECK: f"{block.stage}'s line says the tests pass, which its check "
                      "answers",
               RUN: f"{block.stage}'s line is answered by its done_run, which code "
                    "runs"}[who]
        return [_not_asked(why)]
    return []


def retro_unmet(state: states.State, block: report_block.ReportBlock, *,
                name: str) -> list[Unmet]:
    """What refuses a retro report's `[done_when]`: missing where the round has a line
    on record, present where it has none."""
    line = round_line(state)
    if line is not None and block.done_when is None:
        return [Unmet(
            f"{name} has the done-when line {line!r}, which its retrospective answers, "
            "and the report has no [done_when]",
            '[done_when] with answer = "yes", "no" or "wait", ran and saw in a line '
            "each, and until with a wait")]
    if line is None and block.done_when is not None:
        return [_not_asked(f"{name} has no done-when line on record")]
    return []


def _stored(said: report_block.DoneWhen) -> dict:
    found = {"answer": said.answer, "ran": said.ran, "saw": said.saw}
    if said.until is not None:
        found["until"] = said.until
    return found


def fields(state: states.State, block: report_block.ReportBlock, listed: list | None,
           build) -> dict:
    """What a verdict's event holds of a report's `[done_when]`: `done_when`, the
    answer; for a build report's wait, `waits` too, the report's own waiting items and
    the wait as one more, `W<k>` the next id free in the stage, or the one an earlier
    report of the build gave the same `until`. Empty for a report with no table."""
    said = block.done_when
    if said is None:
        return {}
    stored = _stored(said)
    if block.kind != report_block.BUILD or said.answer != WAIT:
        return {KEY: stored}
    wait_id = next((one.get("wait") for one in reversed(_answers(state, build))
                    if one.get("until") == said.until and one.get("wait")), None)
    listed = list(listed or ())
    if wait_id is None:
        used = findings.taken(state, block.stage) | {one["id"] for one in listed}
        number = 1
        while f"W{number}" in used:
            number += 1
        wait_id = f"W{number}"
    stored["wait"] = wait_id
    if not any(one.get("id") == wait_id for one in listed):
        listed.append({"id": wait_id, "text": said.until})
    return {KEY: stored, "waits": listed}


def _answers(state: states.State, build) -> list[dict]:
    """The answers the build reports of `build` gave, oldest first."""
    return [one.done_when for one in findings.verdicts_of(state, build)
            if findings.step_of(one) == findings.VERIFY_BUILD
            and isinstance(one.done_when, dict)]


def build_answer(state: states.State, build) -> dict | None:
    """The answer of the newest build report of `build`, None where it gives none."""
    listed = [one for one in findings.verdicts_of(state, build)
              if findings.step_of(one) == findings.VERIFY_BUILD]
    if not listed or not isinstance(listed[-1].done_when, dict):
        return None
    return listed[-1].done_when


# -- finish's gate 12 --------------------------------------------------------------------

def gate(state: states.State, stage_id: str, *, name: str, tip: str | None,
         every: Mapping) -> Unmet | None:
    """What gate 12 of `finish` finds unmet for the stage, None when its line is
    answered at the tip by its owner, or it has none, or its owner is the check (gate
    3 holds that) or a checker the flow does not ask (no `verify-build` step, or one
    skipped for the stage). `every` is what `steps.one` takes beside the step."""
    from . import builds, checking, steps

    stage = of_stage(state, stage_id)
    who = owner(stage)
    short = "none" if tip is None else tip[:12]
    line = f"{stage_id}'s done-when line ({stage.done_when!r})" if stage else ""
    if who == RUN:
        found = steps.one(state, STEP, stage_id, **every)
        if found is None or found.settled:
            return None
        run = checking.newest(state, stage_id, STEP)
        if run is None:
            said = "its done_run has no run"
        elif run.get("commit") != tip:
            said = f"its done_run ran at {str(run.get('commit'))[:12]}, not at the tip"
        elif run.get("exit_code") != 0:
            code = run.get("exit_code")
            said = (f"its done_run said no at the tip: exit "
                    f"{'none, ended at its time limit' if code is None else code}")
        else:
            said = "its done_run's newest run is not of the command it names now"
        return Unmet(f"{line} is not answered at {short}: the owner is code, and {said}",
                     f"moxi rounds check {name} {stage_id} --step {STEP}")
    if who != CHECKER:
        return None
    verifying = steps.one(state, findings.VERIFY_BUILD, stage_id, **every)
    if verifying is None or verifying.state == steps.SKIPPED:
        return None
    build = builds.current(state, stage_id)
    answer = None if build is None else build_answer(state, build)
    fix = (f"the checker answers it in [done_when] of a build report read at the tip: "
           f"moxi rounds verdict {name} <your report>")
    if answer is None:
        said = "the newest report of the build gives no answer"
    elif answer.get("answer") not in MEETS:
        said = f"the checker answered {answer.get('answer')}: {answer.get('saw')}"
    elif verifying.state != steps.DONE:
        said = "the answer was given at an older tip, and the verification does not count"
    else:
        return None
    return Unmet(f"{line} is not answered at {short}: the owner is the checker, and "
                 f"{said}",
                 fix)


# -- the round's line --------------------------------------------------------------------

def round_line(state: states.State) -> str | None:
    """The round's own done-when line, as the newest version that declares one
    declares it; None where none does."""
    for version in reversed(state.versions):
        line = version.declared.get(KEY)
        if isinstance(line, str):
            return line
    return None


def round_answer(state: states.State) -> dict | None:
    """The answer of the round's newest retro report, None where it gives none."""
    retros = [one for one in state.verdicts if one.kind == report_block.RETRO]
    if not retros or not isinstance(retros[-1].done_when, dict):
        return None
    return retros[-1].done_when


def _answerable(state: states.State) -> bool:
    """Whether someone answers the round's line: its flow has a retro step it does not
    skip."""
    return (flows.has(state.steps, report_block.RETRO)
            and not skips.is_skipped(state, report_block.RETRO))


def round_waits(state: states.State) -> Iterator[str]:
    """What the close waits for of the round's line: a `yes` or a `wait` of its
    retrospective, once one is recorded. Nothing where the round has no line, or no
    retro step to answer it; and nothing before the retro report, which its own step
    waits for."""
    line = round_line(state)
    if line is None or not _answerable(state):
        return
    if not any(one.kind == report_block.RETRO for one in state.verdicts):
        return
    answer = round_answer(state)
    if answer is None or answer.get("answer") not in MEETS:
        said = ("no answer" if answer is None
                else f"answer {answer.get('answer')}: {answer.get('saw')}")
        yield (f"the round's done-when line ({line!r}) answered yes or wait by a retro "
               f"report: the newest gives {said}")


def round_shown(state: states.State) -> dict | None:
    """The round's line as `show` gives it: the `line`, the retrospective's `answer`
    and the `until` of a wait, None where the round has no line."""
    line = round_line(state)
    if line is None:
        return None
    answer = round_answer(state) or {}
    return {"line": line, "answer": answer.get("answer"), "until": answer.get("until")}


def shown_line(shown: Mapping | None) -> str | None:
    """`round_shown` in a line: `done when: LINE`, with what answered it."""
    if shown is None:
        return None
    said = f"done when: {shown['line']}"
    if shown.get("answer") == WAIT:
        return f"{said}   waits until: {shown.get('until')}"  # noqa: MX7 -- until is a line of words
    if shown.get("answer") is not None:
        return f"{said}   answered: {shown['answer']}"
    return said


__all__ = [
    # keep-sorted start
    "CHANGED",
    "CHECK",
    "CHECKER",
    "CHECKS",
    "KEY",
    "MEETS",
    "NO",
    "ROUND_CHANGED",
    "RUN",
    "STEP",
    "TESTS",
    "TOUCHES",
    "WAIT",
    "YES",
    "build_answer",
    "changed",
    "changed_lines",
    "declared",
    "entry",
    "fields",
    "gained",
    "gate",
    "has_build",
    "has_step",
    "is_tests",
    "keeps_its_line",
    "keeps_round_line",
    "missing",
    "of_stage",
    "owner",
    "report_unmet",
    "retro_unmet",
    "round_answer",
    "round_changed",
    "round_line",
    "round_shown",
    "round_waits",
    "runs_anywhere",
    "shown_line",
    "tests_problems",
    # keep-sorted end
]
