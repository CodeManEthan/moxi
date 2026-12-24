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
  runs it alone. Yes is exit 0 at the tip. Where that step is skipped, the lead answers.
- `CHECK`, the tests form on a stage with neither `touches` nor `systems`: the check
  step, which finish's gate 3 holds while the step is there. Where it is skipped, or
  the repo declares no check, the lead answers.
- `CHECKER`, any other line: the checker, in the build report's `[done_when]` table
  (`report_unmet`), `answer` yes, no or wait, with what it `ran` and `saw`, and `until`
  for a wait. A wait is one more waiting item of the build, `B<n>.W<k>`, its text the
  `until` line (`fields`). Where the flow has no `verify-build` step, or it is skipped
  for the stage, the lead answers.

The lead's answer is `moxi rounds mark ROUND B<n> --done-when yes|wait` (`answer`): one
`done_when.answered` event. It counts at the tip it was given at, and after it by the
rule a verification counts by (`findings.since_uncovered`). A skip takes away who
answers, never the question. An answer given before the skip stands while the step,
read with the skip left out, is done.

Finish's gate 12 (`gate`) refuses a landing whose line nobody answered.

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
from dataclasses import dataclass

from . import builds, design_block, findings, flows, questions, report_block, skips
from . import state as states
from .errors import BadArgument, NoLog, NoRound, Problem, Refused, RoundsError, Unmet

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
#: The event of the lead's answer, where the owner's step is skipped or absent.
ANSWERED = "done_when.answered"

_STAGE = re.compile(r"B[1-9][0-9]*")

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
    the wait as one more, its id from `wait_id`. Empty for a report with no table."""
    said = block.done_when
    if said is None:
        return {}
    stored = _stored(said)
    if block.kind != report_block.BUILD or said.answer != WAIT or build is None:
        return {KEY: stored}
    listed = list(listed or ())
    given = wait_id(state, build, said.until, listed)
    stored["wait"] = given
    if not any(one.get("id") == given for one in listed):
        listed.append({"id": given, "text": said.until})
    return {KEY: stored, "waits": listed}


def _earlier(state: states.State, build) -> list[dict]:
    """The answers of `build`, oldest first: a build report's `[done_when]` and the
    lead's marks."""
    found = []
    for one in findings.verdicts_of(state, build):
        if (findings.step_of(one) == findings.VERIFY_BUILD
                and isinstance(one.done_when, dict)):
            found.append((one.n or 0, one.done_when))
    for event in state.history:
        if (event.get("type") == ANSWERED and event.get("stage") == build.stage
                and findings.within(state, build, event.get("n"))):
            found.append((event.get("n") or 0, event))
    found.sort(key=lambda pair: pair[0])
    return [one for _n, one in found]


def wait_id(state: states.State, build, until: str, listed) -> str:
    """The waiting-item id of a done-when `until` of `build`: the one an earlier answer
    of the build gave the same `until`, else the next `W<k>` free in the stage.
    `listed` is the ids the report in hand already uses."""
    for one in reversed(_earlier(state, build)):
        if one.get("until") == until and one.get("wait"):
            return str(one["wait"])
    used = findings.taken(state, build.stage) | {
        one["id"] for one in (listed or ())
        if isinstance(one, dict) and isinstance(one.get("id"), str)}
    number = 1
    while f"W{number}" in used:
        number += 1
    return f"W{number}"


def lead_answer(state: states.State, build) -> dict | None:
    """The lead's newest answer for `build`, as its event; None where none was given."""
    if build is None:
        return None
    found = [one for one in _earlier(state, build) if one.get("type") == ANSWERED]
    return found[-1] if found else None


def build_answer(state: states.State, build) -> dict | None:
    """The answer of the newest build report of `build`, None where it gives none."""
    listed = [one for one in findings.verdicts_of(state, build)
              if findings.step_of(one) == findings.VERIFY_BUILD]
    if not listed or not isinstance(listed[-1].done_when, dict):
        return None
    return listed[-1].done_when


# -- finish's gate 12 --------------------------------------------------------------------

def _owner_fix(who: str, name: str, stage_id: str) -> str:
    """The command that has the owner of `who` answer the line of `stage_id`."""
    if who == RUN:
        return f"moxi rounds check {name} {stage_id} --step {STEP}"
    if who == CHECK:
        return f"moxi rounds check {name} {stage_id}"
    return f"moxi rounds verdict {name} <your report>"


def _lead_fix(name: str, stage_id: str) -> str:
    return (f"moxi rounds mark {name} {stage_id} --done-when yes --ran TEXT --saw TEXT "
            "--record PTR")


def gate(state: states.State, stage_id: str, *, name: str, tip: str | None,
         every: Mapping) -> Unmet | None:
    """What gate 12 of `finish` finds unmet for the stage, None when its line is
    answered at the tip, or it has none.

    Where the owner's step is there and not skipped, that owner answers: code, the
    check (gate 3 holds the tests form) or the checker. Where the step is skipped or
    absent, an answer given before the skip stands while the step, skip left out, reads
    done; otherwise the lead answers, and a landing with no answer is refused. `every`
    is what `steps.one` takes beside the step."""
    from . import builds, steps

    stage = of_stage(state, stage_id)
    who = owner(stage)
    if who is None:
        return None
    short = "none" if tip is None else tip[:12]
    line = f"{stage_id}'s done-when line ({stage.done_when!r})"
    step_name = {RUN: STEP, CHECK: "check", CHECKER: findings.VERIFY_BUILD}[who]
    found = steps.one(state, step_name, stage_id, **every)
    if found is not None and found.state != steps.SKIPPED:
        if who == CHECK:
            return None
        if who == RUN:
            return _by_code(state, stage_id, name=name, tip=tip, line=line, short=short,
                            every=every)
        return _by_checker(state, stage_id, name=name, line=line, short=short, every=every)
    bare = steps.one(state, step_name, stage_id, ignore_skip=True, **every)
    if (bare is not None and bare.state == steps.DONE
            and _bare_meets(state, stage_id, who)):
        return None
    build = builds.current(state, stage_id)
    said = "no answer is recorded" if build is None else _lead_said(
        state, build, tip=tip, every=every)
    if said is None:
        return None
    return Unmet(f"{line} is not answered at {short}: the owner is the lead, since "
                 f"{_because(who, found, stage)}, and {said}",
                 _lead_fix(name, stage_id))


def _by_code(state: states.State, stage_id: str, *, name: str, tip: str | None,
             line: str, short: str, every: Mapping) -> Unmet | None:
    """What a `done_run` whose step is there and not skipped leaves unmet."""
    from . import checking, steps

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
                 _owner_fix(RUN, name, stage_id))


def _by_checker(state: states.State, stage_id: str, *, name: str, line: str,
                short: str, every: Mapping) -> Unmet | None:
    """What a checker's line whose step is there and not skipped leaves unmet."""
    from . import builds, steps

    verifying = steps.one(state, findings.VERIFY_BUILD, stage_id, **every)
    if verifying is None or verifying.state == steps.SKIPPED:
        return None
    build = builds.current(state, stage_id)
    answer = None if build is None else build_answer(state, build)
    fix = (f"the checker answers it in [done_when] of a build report read at the tip: "
           f"{_owner_fix(CHECKER, name, stage_id)}")
    if answer is None:
        said = "the newest report of the build gives no answer"
    elif answer.get("answer") not in MEETS:
        said = f"the checker answered {answer.get('answer')}: {answer.get('saw')}"
    elif verifying.state != steps.DONE:
        said = "the answer was given at an older tip, and the verification does not count"
    else:
        return None
    return Unmet(f"{line} is not answered at {short}: the owner is the checker, and "
                 f"{said}", fix)


def _bare_meets(state: states.State, stage_id: str, who: str) -> bool:
    """Whether a step that reads done with its skip left out answered the line: a check
    or a `done_run` that passed there, or a verification that counts there with a yes
    or a wait."""
    if who != CHECKER:
        return True
    build = builds.current(state, stage_id)
    answer = None if build is None else build_answer(state, build)
    return answer is not None and answer.get("answer") in MEETS


def _because(who: str, found, stage) -> str:
    """Why the lead owns the line: the owner's step is skipped, or the stage has none."""
    skipped = found is not None and found.state == "skipped"
    if who == CHECKER:
        return (f"the verification of {stage.id} is skipped" if skipped
                else "the flow has no verify-build step")
    if who == CHECK:
        return (f"the check of {stage.id} is skipped" if skipped
                else f"{stage.repo} declares no check")
    return (f"the done-when step of {stage.id} is skipped" if skipped
            else "the flow has no done-when step")


def _lead_said(state: states.State, build, *, tip: str | None,
               every: Mapping) -> str | None:
    """Why the lead's newest answer does not count at `tip`, None when it does, and
    `no answer is recorded` where none was given."""
    answer = lead_answer(state, build)
    if answer is None:
        return "no answer is recorded"
    if answer.get("answer") not in MEETS:
        return f"the lead answered {answer.get('answer')}"
    head = answer.get("head")
    if isinstance(head, str) and tip is not None and head == tip:
        return None
    seen = (every.get("seen") or {}).get(build.stage)
    pair = None if seen is None else seen.answered
    if pair is None:
        since, covered = None, ()
    else:
        since, covered = pair
    return findings.since_uncovered(state, build, tip=tip, head=head, since=since,
                                    covered=covered, whose="the lead's answer",
                                    owed="a new answer of the lead's")


# -- the lead's answer -------------------------------------------------------------------

@dataclass(frozen=True)
class Answered:
    """A stage after the lead's answer: the round's `name`, the `stage`, the `answer`
    (`yes` or `wait`), the `head` it was given at, and the `event` written. `failed`
    pairs each after-append callback that raised with what it raised."""

    name: str
    stage: str
    answer: str
    head: str
    event: dict
    failed: tuple = ()


def answer(target: str, stage: str, given: str, *, ran: str | None, saw: str | None,
           record: str | None, until: str | None = None, by: str, settings=None,
           wait_s: float | None = None, at: str | None = None) -> Answered:
    """Record the lead's answer to the done-when line of `stage` of the round `target`.

    `given` is `yes` or `wait`. A `wait` names `until`. Raises `BadArgument` for `no`,
    a missing `--ran`, `--saw` or `--record`, a wait without `--until`, or `--until`
    with a yes; `UnknownProject`, `NoFolder` or `NoRound` for a round that can't be
    found; and `Refused` where the stage has no line or no open build, the round has
    ended, the owner's step is there and not skipped, or `by` is the build's own
    builder. A refusal leaves the log as it was."""
    from . import ending, folders, open_builds, pointers, step_workers, write
    from . import settings as own
    from .gitreads import Git

    if wait_s is None:
        wait_s = write.WAIT_S
    if given == NO:
        raise BadArgument(
            "a done-when answer of no is not recorded: a build whose line isn't met "
            "isn't ready", "fix the build, or have the operator drop it")
    if given not in (YES, WAIT):
        raise BadArgument(f"{given!r} is not a done-when answer",
                          'give --done-when yes, or --done-when wait with --until')
    blank = [flag for flag, text in (("--ran", ran), ("--saw", saw), ("--record", record))
             if text is None or not str(text).strip()]
    if blank:
        raise BadArgument(
            f"a done-when answer needs {', '.join(blank)}",
            f"moxi rounds mark {target} {stage} --done-when {given} --ran TEXT "
            "--saw TEXT --record PTR")
    if given == WAIT and (until is None or not str(until).strip()):
        raise BadArgument("a wait names what it waits for, in --until",
                          "pass --until TEXT, one line")
    if given == YES and until is not None:
        raise BadArgument("--until goes with --done-when wait", "leave --until out")
    if _STAGE.fullmatch(stage or "") is None:
        raise BadArgument(f"{stage!r} is not a stage",
                          "name the stage, B<n>")
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    shown = f"moxi rounds show {name}"
    again = _lead_fix(name, stage)

    def open_build(state: states.State):
        build = builds.current(state, stage)
        return None if build is None or build.ended is not None else build

    def held(view):
        recorded = of_stage(view.state, stage)
        if owner(recorded) is None:
            return Unmet(f"{stage} has no done-when line on record", shown)
        if open_build(view.state) is None:
            build = builds.current(view.state, stage)
            how = ("was never commissioned" if build is None
                   else f"has no open build: its last one is {build.ended}")
            return Unmet(f"{stage} of {name} {how}, so there is no build to answer",
                         shown)
        return None

    def step_gone(view):
        recorded = of_stage(view.state, stage)
        who = owner(recorded)
        if who is None or open_build(view.state) is None:
            return None
        from . import checking, steps

        step_name = {RUN: STEP, CHECK: "check", CHECKER: findings.VERIFY_BUILD}[who]
        # With no seen, a check step reads as present. A repo that declares no check
        # has none, which is what lets the lead answer a tests line.
        seen = None
        if who == CHECK:
            words = checking.declared(settings, recorded.repo)
            seen = {stage: steps.Seen(
                check=None if words is None else tuple(words))}
        found = steps.one(view.state, step_name, stage, name=name, seen=seen)
        if found is None or found.state == steps.SKIPPED:
            return None
        words = {RUN: "code", CHECK: "the check", CHECKER: "the checker"}[who]
        return Unmet(
            f"{stage}'s done-when line is answered by its owner, {words}, and the "
            f"{step_name} step is there and not skipped: the lead answers only where "
            "that step is skipped or absent",
            _owner_fix(who, name, stage))

    def not_the_builder(view):
        build = open_build(view.state)
        if build is None:
            return None
        builder = step_workers.build_worker(view.state, build).builder
        if by != builder:
            return None
        return Unmet(
            f"the mark is by {by}, who built {stage}: the lead answers a done-when "
            "line, never the build's own builder",
            f"{again} --as NAME")

    def has_a_pointer(view):
        return pointers.unmet(record, again, names="where the lead gave the answer")

    def marked(view, result):
        build = open_build(view.state)
        head, merge_base = _tip(name, build, settings, git_of=Git,
                                of_round=open_builds.of_round)
        fields = {"stage": stage, "answer": given, "ran": ran, "saw": saw,
                  "record": record, "head": head, "merge_base": merge_base}
        if given == WAIT:
            fields["until"] = until
            fields["wait"] = wait_id(view.state, build, until, ())
        return write.Entry(ANSWERED, fields)

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a mark"), held, step_gone,
                   not_the_builder, has_a_pointer],
            event=marked, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    event = written.events[0]
    return Answered(name=name, stage=stage, answer=given, head=event["head"],
                    event=event, failed=written.failed)


def _tip(name: str, build, settings, *, git_of, of_round) -> tuple[str, str | None]:
    """The build's tip, read now, and its merge-base with the target as a verdict's
    is; refused where git cannot give a tip."""
    from . import folders

    shown = f"moxi rounds show {name}"
    try:
        _key, root = folders.root(build.repo)
        git = git_of(root)
        now = of_round(name, [build.repo], settings=settings).get(build.stage)
        if now is None or now.build.n != build.n or now.status is None:
            why = (now.problem.reason if now is not None and now.problem is not None
                   else "its state can't be read")
            raise Refused([Unmet(f"{build.stage} can't be read from git: {why}", shown)])
        tip = git.branch(build.branch)
        head = tip if tip is not None else now.status.head
        if head is None:
            raise Refused([Unmet(
                f"{build.stage} has no head to read: its branch {build.branch} is gone "
                "and git holds no commit of it", shown)])
        before = now.status.target_before
        bases = () if before is None else git.merge_bases(head, before)
        return head, bases[0] if len(bases) == 1 else None
    except Refused:
        raise
    except RoundsError as exc:
        raise Refused([Unmet(exc.reason, exc.fix or shown)]) from None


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
    "ANSWERED",
    "Answered",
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
    "answer",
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
    "lead_answer",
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
    "wait_id",
    # keep-sorted end
]
