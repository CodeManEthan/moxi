"""What is done next in a round: the step it is at, who does it, at which tier, what
they read, the command that completes it and what it waits for.

`read(name)` reads the round's log and its project's, and git for each open build (its
state, its tip and its worktree, for the steps a build's state decides), and writes
nothing, the index included, but the kept answer of a trial merge a build's drift asks
for, which it runs as finish would (`drift.with_trial`). Nothing here decides a step's state or which pass is
asked for: the state is what `steps` gives, and the pass what `brake` gives. This
module only says them.

What is read is one dict (`read`), printed as lines (`as_text`) or as JSON
(`as_json`); the lines are made from the dict and hold nothing it lacks.

- `groups`: one for the step the round is at, then one for each stage of the plan
  whose own first step that is not done is another step, and one for a stage's `fix`
  step while it is ready or waiting (its check or verification, the stage's first
  step, waits on it), then one for each other
  step of the round's own (under no stage) that is ready. A group holds the step, its
  stage and state, `by`, `tier` and `model`, `reads`, `write`, `then` (each a command
  that completes the step; the commission step may add a second line naming the
  configured kinds, which is not a command), `waits` (each with the command that meets
  it; the lines leave out the one `instead` already says, and say `waits: nothing` only for a built
  step that is not waiting), and for the
  step that verifies the design the `pass` asked for, `why`, the two frozen `files` a
  re-check compares, and `instead`, what is done in place of a pass.
- `ci`, `claim` and `owes`: in the `check` group of a build whose repo declares `ci`, its newest
  read of CI and what each form of the gate still owes at the tip. In the
  `verify-build` group and in the groups for a round's own steps (`design`,
  `verify-design`, `retro`), `claim` is the command its worker runs first, naming the
  step's role from the round's flow, so the round records who works it, and `owes`
  says why the build's verification does not count at its
  tip, with the range a re-check reads, and once a report of the build is on record
  the group's tier is the one a re-check is held to. While the target's move owes the
  build a re-check, the group of the step whose report owes it, the build's
  verification or a report step of the user's own, names the re-check's `pass` and
  `why`, and its `ranges`, the target's change and the build's diff, which it reads.
- the `fix` group's `then` is the command that writes the fixer's brief from the
  newest build verdict's report, `moxi rounds brief ROUND B<n> --role fix --report R
  --goes fix`, R a path that works from any folder (`fix_step.brief_line`); for a
  stage that declared its slices at its commission, the mark that sizes a brief.
- `briefs`: in the build, check and verification groups of a stage with an open
  build, the `moxi rounds brief` commands that write the briefs of the step's workers
  (`briefing`), printed beside the step's own.
- `changed`: in the group of a stage with an open build, each ruling recorded since
  the build's block was printed that reaches the stage (`commission_block.changed`),
  so a correction reaches a build already commissioned.
- `checklist`: what a group is told of the round's checklist marks
  (`checklist.told`), only when the round has marks or a project it is weighed against
  has a checklist: in the design group every item to mark, in the design's
  verification the marks, their skills and every item to check them against, and in a
  build's steps the marks and their skills; where a round with no design step builds in
  a project it marked none of, `unweighed`, a table `{project, items}`. `brief`: in a verifying group (the design's
  verification, a build's, a report step of the user's own) each `verifier_brief` line
  of its projects (`checklist.verifier_lines`); in the design's verification, where the
  version its pass reads declares `[[exists]]` rows, rounds' own line on the search of
  the code first (`exists.search_line`), on a full pass and a re-check alike. That group is the verifier's brief, as
  the commission block is a builder's: the lead puts it first.
- `search`: in the design group, the `moxi rounds search` command of the round's
  project, which the drafter runs for the design's subject and declares in the block's
  `[[search]]`, every hit given a trace row or a place in `passed`. It is printed at
  every design step, whether or not the trace check holds the round to the search.
- `stepped`: in the design group of a round its opening stepped up for its checklist
  marks, the flow it was opened with (`was`) and the marks (`marked`).
- `switch`: in the design group, the command that records a switch the design finds
  (`moxi rounds switch`). After the groups of the steps, one group for each due
  obligation the lead owes and each mark of an install question answered off, its
  step `switch N<n>`, its switch details and the mark command in `then`; the
  stall-notice clock reads it as any other group.
- `on_hold`: in the group of a parked stage (`parked.of`), whose mark parks it, the
  mark's pointer, who made it and when. Nothing in the group waits for it. `release`
  beside it is the mark that releases the stage: `--level LEVEL --reason TEXT` where its
  build's level parks it, `--release --record PTR` where a mark does.
- `level`: in each group of a stage whose open build is not plain (`levels.is_plain`),
  its `level`, `kind`, `rank`, `old_urgent` and the words `levels.words` gives (`said`),
  printed below the group's head; left out where the build's level parks the stage,
  since the `parked:` line names it.
- `jobs`: in each group of a stage with an open build, when the launcher's queue was
  read (`queue_read`, one read from the commission of the round's oldest open build),
  the open queue jobs tied to the stage that carry the group's step, and those that
  ended `failed` since the build was commissioned; for `verify-build` also the jobs
  of the built-in step `fix`. Each is `{"job", "state", "step", "ended", "requeued"}`,
  printed as `queue: job X running` or `queue: job X failed at <time>`. `requeued` is
  None, or for a job the queue re-queued, where the launcher says so, its counted
  re-queues and when it may run again (`{"count", "at"}`), printed as `queue: job X
  waiting: re-queued (2), runs at <time>`, `re-queued (2), due, waiting for room` once
  that time has passed, and `re-queued` with no time. A job of the group's own step is
  no wait of it: the launcher's pull takes out a waiting job whose step `queue_work`
  no longer lists. An open `fix` job is a wait of `verify-build`, whose group then
  reads `waiting` with the job's `moxi launcher queue show` as its fix: no re-check
  starts while a fixer works. Where the queue was wanted and not read, `queue_unread`
  says why, once for the whole output (`queue: not read (...)`), and no group has
  `jobs`. A round with no open build asks the launcher nothing.
- A stage whose `check` waits while its `verify-build` reads ready gets a group for
  each: the re-check of a fix is shown, and `queue_work` gives it, while the check
  still waits on the open findings.
- `numbers`: in the `retro` group, the round's numbers as they stand now, counted from
  its log as its ending will count them, for the retrospective to read.
- `close`: for an open round, `waits`, what its close waits for (`closing.waits`),
  and `ends`, beside each of them the command that ends it, None for a step, a stage
  or an open build, whose own group names its command (`closing.ends`). It is printed
  for a round at no step, where nothing else says why it is still open: each thing
  waited for on a line of its own, with its command under it.
- `warnings`: what the lead should know beside the steps: a ruling that holds a stage
  until the design has a row for it is said here as well as in that stage's wait, and
  a plan of `MANY_BUILDS` or more stages that are builds is pointed at child rounds,
  which refuses nothing, and an open build's slices that have no sized brief are named
  with the mark that sizes one, to run before the brief is handed out. An open build
  that changes web files in a project that set no `render.command` at its commission is
  named too: no agent looks at its pages.

A step with no row in `steps.ROWS` is printed as not built in this version, with the
holds on its stage. **A later step's lines** are a row of `LINES`: the step's name ->
a function `(found, step) -> dict` that gives the group's `reads`, `write` and `then`,
and any key of its own; the head of the group and its waits are filled in for it. A
command step of the user's own has its lines from `_command`. The render step's
lines (`_render`) hold the judge's `criteria` (`RENDER_CRITERIA`), its report, what it
reads of the newest set (the pictures `render_step.looked_at` gives, each beside its
base picture, or the whole set where it has no compare), and the project's
`render.brief` lines as `brief`; its `then` says what comes next while the step is owed
(`render_step.move`): the judge's verdict on a set that waits for it, with the commit
it was shot at as the report's head where the tip moved on since, after the line that
names its failed base half and the command that tries it again where it has one; a fix
first when the last render verdict read the tip or the set that serves it; or the verb,
which for an open finding an older report marked `before` shoots both halves at the same
tip for the judge to settle it. Before the verb come the driver's row 7 lines
(`driving.pictures_said`): the machine to run it on where the build's worktree was made
on another, and a picture job that ended `failed` or `removed`, or a mark that was
refused, at the tip, each with the same command.

A tier's model is what the `models` setting names for the tier, as `model_of` gives
it from `model_tiers.models_of`, the same reader that places a report's model in a
tier: the one name where the tier is written as one model, has one harness or every
harness names the same model, else every harness with its model in the order the setting writes them, since
nothing recorded says which harness the step runs under. A tier the setting does not
name is printed alone. This holds wherever a tier is printed: a step's own, and the
tier a re-check is held to.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone

from moxi import times

from . import (answer_block, brake, builds, checking, checklist, ci, closing,
               commission_block, decisions, drift, exists, finish_gates, fix_step, flows, hand_in, holds,
               later, leads, levels, log, model_tiers, notices, parked, places, questions, queue_file, queue_read,
               queue_view, render_step, rendering, report_block, showing, sizing, skips,
               stages, steps, switches, tracing, versions, waits as waiting_items)
from . import numbers as counted
from . import settings as own
from . import state as states
from .errors import BadArgument

#: Who does a step that takes no `by`: the questions and the ratifying are the
#: operator's.
OPERATOR = "operator"
_OPERATOR_STEPS = (steps.QUESTIONS, "ratify")

#: The kinds of block whose empty text `schema` prints: the reports', and a prepared
#: answer's.
ANSWER = answer_block.KIND
SCHEMAS = (*report_block.KINDS, ANSWER)

#: The kinds of warning.
DESIGN_MOVED = "design-changed"
BELOW_TIER = model_tiers.BELOW_TIER
STALE_ROW = "stale-row"
HOLDS_STAGE = "holds-stage"
PROJECT_LOG_UNREADABLE = "project-log-unreadable"
MANY_STAGES = "many-stages"
UNSIZED = "unsized-slice"
RENDER_UNJUDGED = "render-unjudged"

#: How many stages that are builds a round plans before `next` points at child rounds.
MANY_BUILDS = 5


# -- the schema --------------------------------------------------------------------------

def schema(kind: str) -> str:
    """The empty data block of `kind`, one of `SCHEMAS`. Raises `BadArgument` for a
    word that is no kind."""
    if kind == ANSWER:
        return answer_block.empty()
    if kind not in report_block.KINDS:
        raise BadArgument(f"{kind!r} is no kind of block",
                          f"name one of {', '.join(SCHEMAS)}")
    return report_block.empty(kind)


# -- the model of a tier -----------------------------------------------------------------

def model_of(models, tier: str | None) -> str | None:
    """What the table `models` names for `tier`, as it is printed beside the tier:
    the one model's name when the tier has one harness or each harness names the same
    model, else `harness: model` for every harness, in the order the table writes
    them. None when the table names no model for the tier."""
    each = model_tiers.models_of(models, tier)
    if len({name for _harness, name in each}) <= 1:
        return each[0][1] if each else None
    return ", ".join(f"{harness}: {name}" for harness, name in each)


# -- each step's lines -------------------------------------------------------------------

def _named(step: steps.Step) -> list[str]:
    reads = (step.entry or {}).get("reads") or ()
    return [str(line) for line in ([reads] if isinstance(reads, str) else reads)]


def _settings(found: showing.Shown):
    return own.load() if found.settings is None else found.settings


def _repo_of(found: showing.Shown, step: steps.Step) -> str | None:
    """The repo of the build of `step`'s stage: its build's, else the plan's."""
    if step.stage is None:
        return None
    build = builds.current(found.state, step.stage)
    if build is not None:
        return build.repo
    planned = stages.find(found.state, step.stage)
    return None if planned is None else planned.repo


def _checklist_of(found: showing.Shown, step: steps.Step, kind: str, *,
          verifies: bool = False) -> dict:
    """The checklist a group of `kind` is told (`checklist.told`), and with `verifies`
    the `verifier_brief` lines of its projects as `brief`; each only when there is
    something to tell."""
    settings = _settings(found)
    repo = None if kind != checklist.BUILDING else _repo_of(found, step)
    said = {}
    marks = checklist.told(found.state, found.project, settings, kind=kind, repo=repo)
    if marks is not None:
        said["checklist"] = marks
    if verifies:
        lines = checklist.verifier_lines(found.state, found.project, settings, kind=kind,
                                         repo=repo)
        if lines:
            said["brief"] = lines
    return said


def _stepped(state) -> dict | None:
    """The step up the round's opening made for its checklist marks: the flow it was
    opened with (`was`) and the marks (`marked`); None when it made none."""
    event = next((one for one in state.history if one["type"] == "flow.changed"
                  and isinstance(one.get("marked"), list)), None)
    return None if event is None else {"was": event.get("was"),
                                       "marked": list(event["marked"])}


def _step_claim(found: showing.Shown, step: steps.Step) -> dict:
    """The `claim` command for a round's own step, naming its role from the flow."""
    role = (step.entry or {}).get("by")
    if isinstance(role, str) and role:
        return {"claim": f"moxi rounds claim {found.name} --step {step.step} --role {role}"}
    return {"claim": f"moxi rounds claim {found.name} --step {step.step}"}


def switch_command(name: str) -> str:
    """The command that records a switch of the round `name`."""
    return (f"moxi rounds switch {name} (--key MODULE:KEY | --what TEXT) --how TEXT "
            f"--needs {switches.LEAD}|{switches.OPERATOR} [--stage B<n>]")


def _design(found: showing.Shown, step: steps.Step) -> dict:
    said = {"reads": _named(step),
            "write": f"{versions.DESIGN_FILE} in {found.round_dir}",
            "search": f"moxi rounds search {found.project} WORDS... [--tags LIST]",
            "then": [f"moxi rounds fold {found.name}"],
            "switch": switch_command(found.name),
            **_step_claim(found, step),
            **_checklist_of(found, step, checklist.DRAFTING)}
    stepped = _stepped(found.state)
    if stepped is not None:
        said["stepped"] = stepped
    return said


def _verify_design(found: showing.Shown, step: steps.Step) -> dict:
    asked = step.asked
    said = {"pass": asked.pass_, "why": asked.why, "version": asked.version,
            "since": asked.since, "instead": list(asked.instead), "tier": asked.tier}
    if asked.pass_ is None or asked.instead:
        return said
    pair = brake.files(found.round_dir, asked)
    if pair is None:
        reads = [str(versions.file(found.round_dir, asked.version))]
    else:
        said["files"] = [str(one) for one in pair]
        reads = [f"the diff from {pair[0]} to {pair[1]}, and the sections that "
                 "depend on it"]
    told = _checklist_of(found, step, checklist.CHECKING, verifies=True)
    searched = exists.search_line(found.state, asked)
    if searched is not None:
        told["brief"] = [searched, *told.get("brief", ())]
    return {**said, "reads": reads + _named(step),
            "write": (f"a report in {found.round_dir} with the block from: moxi rounds "
                      f"next --schema {report_block.DESIGN}"),
            "then": [f"moxi rounds verdict {found.name} <your report>"],
            **_step_claim(found, step), **told}


def _docket(found: showing.Shown, step: steps.Step) -> dict:
    asked = {one.id: one for one in found.state.questions}
    return {"export": f"moxi rounds list {found.name} --questions --view docket",
            "then": [steps.answer(found.name, asked[question_id])
                     for question_id in step.questions]}


def _commission(found: showing.Shown, step: steps.Step) -> dict:
    if step.stage is None and flows.has(found.state.steps, steps.VERIFIES):
        # The design declares the stage; nothing is commissioned until it does.
        return {}
    from . import commissioning

    settings = found.settings if found.settings is not None else own.load()
    state = found.state if found.state is not None else states.State()
    if step.stage is not None:
        told = commissioning.printed_kind(state, settings=settings, stage=step.stage)
        command = (f"moxi rounds commission {found.name} {step.stage} "
                   f"--builder NAME {told.words}")
    else:
        told = commissioning.printed_kind(state, settings=settings)
        command = (f"moxi rounds commission {found.name} --repo KEY --branch NAME "
                   f"--builder NAME {told.words} [--slice ID=TEXT --minutes N]...")
    then = [command]
    if told.kinds:
        then.append(told.kinds)
    return {"then": then}


def _build(found: showing.Shown, step: steps.Step) -> dict:
    build = builds.current(found.state, step.stage)
    told = _checklist_of(found, step, checklist.BUILDING)
    if build is None or build.ended is not None:
        return {"reads": _named(step), **told}
    commissioned = checking.commission_of(found.state, build)
    worktree = places.expand_home(commissioned.get("worktree"))
    return {"reads": _named(step),
            "write": f"the work, committed on {build.branch} in {worktree}",
            "briefs": [_brief_command(found, step, "build --slices FILE"),
                       _brief_command(found, step, "merge")], **told}


def _brief_command(found: showing.Shown, step: steps.Step, role: str) -> str:
    """The command that writes a brief of `role`, with its options, for the stage."""
    return f"moxi rounds brief {found.name} {step.stage} --role {role}"


def _is_open(found: showing.Shown, step: steps.Step) -> bool:
    build = builds.current(found.state, step.stage)
    return build is not None and build.ended is None


def _check(found: showing.Shown, step: steps.Step) -> dict:
    said = {"reads": _named(step),
            "then": [f"moxi rounds check {found.name} {step.stage}, or moxi rounds check "
                     "in the build's worktree"]}
    build = builds.current(found.state, step.stage)
    if _is_open(found, step):
        said["briefs"] = [_brief_command(found, step, "check")]
    settings = own.load() if found.settings is None else found.settings
    if (build is not None and checking.by_cloud(settings, build.repo)
            and own.cloud_check(settings, build.repo)["start"]):
        said["then"] = [f"moxi rounds check {found.name} {step.stage} --wait, or moxi rounds "
                        "check --wait in the build's worktree: it sends the check to a "
                        "cloud session, waits and records the result; with --local, in "
                        "place of --wait, it runs the scoped check here"]
        return said
    if build is not None and checking.by_cloud(settings, build.repo):
        said["then"] = [f"{said['then'][0]}: it asks a cloud session for the check, or "
                        "reads its result; with --local it runs the scoped check here"]
        return said
    if build is not None and checking.queued(settings, build.repo):
        said["then"] = [f"{said['then'][0]}: it runs the scoped local check, pushes "
                        "nothing and reads no CI, or with --full the full check"]
        return said
    if build is None or ci.declared(settings, build.repo) is None:
        return said
    newest = ci.newest(found.state, step.stage)
    said["ci"] = None if newest is None else {
        key: newest.get(key) for key in ("commit", "reading", "workflows")}
    said["then"] = [f"{said['then'][0]}: it reads CI, or with --full runs the full check"]
    return said


def _verify_build(found: showing.Shown, step: steps.Step) -> dict:
    """A build's verification: the diff of its branch, the report's block, and the
    tier of a re-check once a report of the build is on record."""
    build = builds.current(found.state, step.stage)
    said = {"reads": _named(step),
            "write": (f"a report in {found.round_dir} with the block from: moxi rounds "
                      f"next --schema {report_block.BUILD}"),
            "then": [f"moxi rounds verdict {found.name} <your report>"],
            **_checklist_of(found, step, checklist.BUILDING, verifies=True)}
    if build is None or build.ended is not None:
        return said
    said["briefs"] = [_brief_command(found, step, "check [--report FILE]"),
                      _brief_command(found, step, "fix --report FILE [--slices FILE]")]
    role = (step.entry or {}).get("by")
    if isinstance(role, str) and role:
        said["claim"] = f"moxi rounds claim {found.name} {step.stage} --role {role}"
    said["reads"] = [f"the diff {build.base[:7]}..{build.branch}", *said["reads"]]
    if drift.newest_verdict(found.state, build) is not None:
        said["tier"] = model_tiers.held_to(found.state.steps, steps.VERIFY_BUILD,
                                           report_block.RECHECK)
    return said


def _command(found: showing.Shown, step: steps.Step) -> dict:
    """The lines of a command step of the user's own."""
    name = step.step
    return {"reads": _named(step),
            "then": [f"moxi rounds check {found.name} {step.stage} --step {name}, or "
                     f"moxi rounds check --step {name} in the build's worktree"]}


def _report(found: showing.Shown, step: steps.Step) -> dict:
    """The lines of a report step of the user's own: the diff of the build's branch,
    the report's block, with the step's name, and the verdict."""
    build = builds.current(found.state, step.stage)
    said = {"reads": _named(step),
            "write": (f"a report in {found.round_dir} with the block from: moxi rounds "
                      f"next --schema {report_block.STEP}, its step {step.step!r}"),
            "then": [f"moxi rounds verdict {found.name} <your report>"],
            **_checklist_of(found, step, checklist.BUILDING, verifies=True)}
    if build is not None and build.ended is None:
        said["reads"] = [f"the diff {build.base[:7]}..{build.branch}", *said["reads"]]
    return said


def _finish(found: showing.Shown, step: steps.Step) -> dict:
    """A build's finish: the command that runs it, by name or in the build's worktree.
    In a queue project the command joins the queue, and the group holds the member's
    place as the queue file reads now (`queue`), while it is in the queue."""
    said = {"then": [f"moxi rounds finish {found.name} {step.stage}, or moxi rounds "
                     "finish in the build's worktree"]}
    build = builds.current(found.state, step.stage)
    settings = own.load() if found.settings is None else found.settings
    if build is None or not checking.queued(settings, build.repo):
        return said
    said["then"] = [f"{said['then'][0]}: it joins {build.repo}'s queue, and the lander "
                    "merges it"]
    queue = queue_file.read(build.repo)
    member = queue.member(found.name, step.stage)
    if member is not None and member.state == queue_file.HELD:
        said["held"] = {
            "reason": member.reason or "comparison did not prove the failure new",
            "retry": f"moxi rounds finish {found.name} {step.stage}",
            "leave": f"moxi rounds finish {found.name} {step.stage} --leave"}
        return said
    if member is not None and member.waiting:
        said["queue"] = {"repo": build.repo, "position": queue.position(found.name,
                                                                        step.stage),
                         "batch": member.batch if member.state == queue_file.IN_BATCH
                         else None, "paused": queue.paused,
                         "lead": leads.of(found.state, found.project_lead) is not None,
                         "red": queue_view.spell_line(queue)}
    return said


def _retro(found: showing.Shown, step: steps.Step) -> dict:
    """The round's retrospective: the numbers as they stand, which the round's ending
    will hold, the note and the reports, the report's block, and the verdict."""
    settings = own.load() if found.settings is None else found.settings
    return {**_retro_uncounted(found, step),
            "numbers": counted.of(found.state, now=log.stamp(),
                                  ratify=closing.ratify_of(settings, found.name))}


def _retro_uncounted(found: showing.Shown, step: steps.Step) -> dict:
    """The retrospective's lines without its numbers, which take a count of the whole
    log."""
    return {"reads": ["the numbers below", str(found.round_dir / rendering.NOTE_FILE),
                      f"the reports in {found.round_dir}", *_named(step)],
            "write": (f"a report in {found.round_dir} with the block from: moxi rounds "
                      f"next --schema {report_block.RETRO}"),
            "then": [f"moxi rounds verdict {found.name} <your report>"],
            **_step_claim(found, step)}


#: What the render judge fails, allows and how it weighs a defect: rounds' own bar, the
#: same for every project, ahead of the project's `render.brief` lines.
RENDER_CRITERIA = (
    "fail, one finding per defect, naming page, route, width, band state, theme and "
    "file: text cut by the layout (mid-glyph, at a column's edge, or an ellipsis that "
    "leaves too little to read); a control (button, link, input, tab, toggle) partly "
    "hidden, cut or off screen; overlap (text over text, a control over text or another "
    "control, neither an overlay); content past the right edge, or below a container "
    "that doesn't scroll to it; broken layout (a column squeezed to a sliver, rows out "
    "of line, a component not drawn, a large blank where content belongs, raw "
    "placeholder or error text); unreadable contrast; a page that differs after the "
    "band is hidden and shown again, or a defect seen at only one band state",
    "allow: a deliberate overlay (an open dropdown, menu, popover, dialog, toast, "
    "tooltip, a sticky header over scrolled content); a container that scrolls by "
    "design and shows it; an ellipsis on long free text whose meaning survives; "
    "anything below the tiles of a cut page",
    "severity: blocker for a cut or hidden control, or text a reader needs that can't "
    "be read; major for overlap, broken layout and content off screen; minor for a "
    "defect a reader works past, a changed module shot on empty data, and a page named "
    "that could not be shot (the index's missing); list what the index's clipped holds "
    "too",
    "each finding carries page, the page's own name, and picture, the file of the "
    "picture it was seen in, as compare.json names it, or the picture's id there where "
    "that file is a tile of more than one picture; a fault the base picture of the "
    "same key shows too is old: in the report that raises it give it before = true, "
    "base = that base picture's file, state no-action and a [[wait]] naming it; a fault "
    "the build made worse, or one on a picture with no base picture, is the build's own",
    "each open finding carries goes: fix for a code fix a fixer makes, design for a "
    "change to the design, question for the operator, later for after the build (never "
    "on a blocker or a major)",
)


def _set_read(run: Mapping, found: showing.Shown, build) -> list[str]:
    """What the judge reads of the set a `render.ran` took: with a compare, only the
    pictures that differ from the base, are new or are gone, each beside its base
    picture, and every picture of the page of each open render finding
    (`render_step.looked_at`); with none, the whole set."""
    shots_dir = places.expand_home(str(run.get("folder")))
    base = run.get(render_step.SHOT_AT) == render_step.AT_BASE
    at = " at the build's merge base" if base else ""
    whole = (f"the set{at} in {shots_dir}: {shots_dir}/{render_step.INDEX_FILE} and the "
             "images it names")
    looked = None if base else render_step.looked_at(found.state, build, run)
    compared = None if base else render_step.compare_of(run)
    left = [str(one) for one in (compared or {}).get(render_step.UNSEEN) or ()]
    if looked is None:
        return [whole, *(f"the compare can't settle the set alone: {one}" for one in left)]
    if not looked:
        return [f"the set in {shots_dir}: every picture is the same as at the build's "
                "merge base and no render finding is open, so no picture is looked at"]
    said = [f"the set in {shots_dir}: only the pictures below, of the "
            f"{len(looked)} that {shots_dir}/{render_step.COMPARE_FILE} reads differs, "
            "new or gone or that show the page of an open render finding; each base "
            f"picture is in {shots_dir}/{render_step.BASE_DIR}"]
    for one in looked:
        files = ", ".join(one.get("files") or ()) or "none at the tip"
        bases = ", ".join(one.get("base_files") or ()) or "none at the base"
        said.append(f"{one['page']} ({one['data']}, {one['width']} px, band "
                    f"{one['band']}, {one['theme']}; id {one.get('id')}): "
                    f"{one['compare']}: {files}; base: {bases}")
    return said


def _render(found: showing.Shown, step: steps.Step) -> dict:
    """The render step: the verb, the judge's report and the criteria, the newest set,
    the project's `render.brief` lines, and the tier of a re-check once a render
    verdict is on record. `group` fills `then` from what the step owes."""
    build = builds.current(found.state, step.stage)
    said = {"reads": _named(step),
            "write": (f"{found.round_dir}/render-{step.stage}.md with the block from: "
                      f"moxi rounds next --schema {report_block.STEP}, its step "
                      f"{render_step.RENDER!r}"),
            "then": [f"moxi rounds render {found.name} {step.stage}, or moxi rounds "
                     "render in the build's worktree"],
            "criteria": list(RENDER_CRITERIA)}
    if build is None or build.ended is not None:
        return said
    role = (step.entry or {}).get("by")
    if isinstance(role, str) and role:
        said["claim"] = f"moxi rounds claim {found.name} {step.stage} --role {role}"
    newest = [one for one in (render_step.newest_set(found.state, build),
                              render_step.newest_set(found.state, build,
                                                     at=render_step.AT_BASE))
              if one is not None]
    said["reads"] = [*(line for one in newest for line in _set_read(one, found, build)),
                     *said["reads"]]
    lines = own.render_settings(_settings(found), build.repo).get("brief") or ()
    if lines:
        said["brief"] = [str(line) for line in lines]
    if drift.newest_verdict(found.state, build, render_step.RENDER) is not None:
        said["tier"] = model_tiers.held_to(found.state.steps, render_step.RENDER,
                                           report_block.RECHECK)
    return said


def _failed_half(run: Mapping, half: Mapping, name: str, stage: str) -> str:
    """The line naming the run at line `run`'s whose base half `half` took no set: the
    tip's set is judged with every fault as the build's own, and the command that tries
    the base again."""
    code = half.get("exit_code")
    problems = "; ".join(map(str, half.get("problems") or ()))
    why = (problems if code is None and problems
           else "it did not end within render.timeout_s" if code is None
           else f"exit {code}" if code != 0
           else f"its index failed a check: {'; '.join(map(str, half.get('problems')))}"
           if half.get("problems") else "it wrote no index the judge can read")
    output = places.expand_home(str(half.get("output")))
    return (f"the base half of the run at line {run['n']} took no set at "
            f"{str(half.get('head'))[:12]} ({why}, see {output}), so the set at the tip "
            "is judged with every fault as the build's own; to try the base again: "
            f"moxi rounds render {name} {stage}")


def _render_then(group: dict, found: showing.Shown, step: steps.Step, seen) -> None:
    """`then` of an owed render step, from what comes next (`render_step.move`): the
    judge's verdict on a set that waits for it, the run at the base, a fix first, or
    the verb."""
    build = builds.current(found.state, step.stage)
    read = (seen or {}).get(step.stage)
    owed = None if read is None else read.render
    if (build is not None and build.ended is None and (owed is None or read.tip is None)
            and _elsewhere(found, build)):
        from . import driving  # driving reads next, so it is loaded here

        # Git here can't read the build's branch, but its worktree is known to be on
        # another machine: name that machine and the command.
        group["then"] = driving.pictures_said(found.state, build, None, found.name)
        return
    if build is None or build.ended is not None or owed is None or not owed.owed:
        return
    name, stage = found.name, step.stage
    run = f"moxi rounds render {name} {stage}, or moxi rounds render in the build's worktree"
    tip = read.tip or read.head
    move = render_step.move(found.state, build, owed, tip)
    if move.what == render_step.JUDGE:
        newest = render_step.newest_set(found.state, build)
        if (move.run.get(render_step.SHOT_AT) == render_step.AT_TIP
                and newest is not None and newest is not move.run):
            shown = set(_set_read(newest, found, build))
            group["reads"] = [*_set_read(move.run, found, build),
                              *(line for line in group.get("reads") or ()
                                if line not in shown)]
        shots_dir = places.expand_home(str(move.run.get("folder")))
        shot = str(move.run.get("tip"))
        head = "," if shot == tip else f" with head {shot}, the commit it was shot at,"
        group["then"] = [f"the judge reads the set in {shots_dir} and writes "
                         f"render-{stage}.md{head} then: moxi rounds verdict {name} "
                         f"{found.round_dir}/render-{stage}.md"]
        failed = render_step.failed_base(move.run)
        if failed is not None:
            group["then"].insert(0, _failed_half(move.run, failed, name, stage))
    elif move.what == render_step.FIX:
        group["then"] = [f"commit a fix of {', '.join(move.fix)} first: the last render "
                         f"verdict read {str(tip)[:12]}, so a set there shows the same "
                         f"pages (a minor or note: moxi rounds mark {name} <finding> "
                         "--fixed --commit SHA --no-behaviour-change); then: " + run]
    elif move.before:
        group["then"] = [f"{run}: it shoots both halves at the tip, so the judge's "
                         f"re-check settles {', '.join(move.before)}, marked before by an "
                         "older report, from the base picture of each one's own key"]
    else:
        group["then"] = [run]
    if move.what == render_step.RUN:
        from . import driving  # driving reads next, so it is loaded here

        group["then"] = [*driving.pictures_said(found.state, build, tip, name),
                         *group["then"]]


def _fix(found: showing.Shown, step: steps.Step) -> dict:
    """The fix step: the command that writes the fixer's brief from the newest build
    verdict's report, with the findings it sends to a fixer (`fix_step`); for a stage
    that declared its slices at its commission, whose fix brief is written by hand,
    the mark that sizes it."""
    said: dict = {"reads": _named(step), "then": []}
    build = builds.current(found.state, step.stage)
    verdict = None if build is None else drift.newest_verdict(found.state, build)
    if (build is None or build.ended is not None or verdict is None
            or verdict.verdict != report_block.FOLD_FIRST or not verdict.report):
        return said
    planned = stages.find(found.state, step.stage)
    if planned is not None and planned.slices:
        said["then"] = [f"write the fix's brief of each slice and size it: "
                        f"{sizing.mark_line(found.name, step.stage)}"]
        return said
    report = fix_step.report_path(verdict, found.round_dir)
    said["then"] = [fix_step.brief_line(found.name, step.stage, report)]
    return said


#: Each step's own lines: the step's name -> what gives the group's `reads`, `write`
#: and `then`, and any key of its own.
LINES: dict[str, Callable[[showing.Shown, steps.Step], dict]] = {
    steps.DESIGN: _design, steps.VERIFIES: _verify_design, steps.QUESTIONS: _docket,
    steps.COMMISSION: _commission, steps.BUILD: _build, steps.CHECK: _check,
    steps.VERIFY_BUILD: _verify_build, steps.FIX: _fix, render_step.RENDER: _render,
    steps.FINISH: _finish, steps.RETRO: _retro}


def _waits(step: steps.Step) -> list[dict]:
    return [{"reason": one.reason, "fix": one.fix} for one in step.waits]


def _causes(found: showing.Shown, step: steps.Step, seen) -> list[dict]:
    """The typed records that actively cause `step`.

    Identities come from the same folds that produced the step: question holds and
    finish gates, the ready ratification set, and the close's recorded waiting items.
    Rendered wait text is deliberately not used to recover ownership.
    """
    causes: list[dict] = []
    internal = len(step.waits)
    question_ids = list(step.questions)
    if step.stage is not None:
        held = holds.on_stage(found.state, step.stage, on_closed=found.on_closed)
        active_holds = ()
        if step.step == steps.COMMISSION:
            active_holds = held
        elif step.step == steps.FINISH:
            build = builds.current(found.state, step.stage)
            if build is None:
                active_holds = held
            elif len(step.waits) >= len(step.gates):
                active_holds = held[:step.gates.count(finish_gates.QUESTIONS)]
        question_ids.extend(str(question.id) for question in active_holds)
        internal -= len(active_holds)
    for question_id in dict.fromkeys(question_ids):
        question = questions.find(found.state, question_id)
        newest = max((int(event.get("n", 0)) for event in found.state.history
                      if event.get("id") == question_id
                      and str(event.get("type", "")).startswith("question.")), default=0)
        causes.append({"kind": "question", "id": question_id,
                       "state": (None if question is None else
                                 questions.current(question, found.state)),
                       "event": newest})
    if step.step == steps.RATIFY and step.state == steps.READY:
        ratify = (seen or {}).get(None)
        setting = getattr(ratify, "ratify", "majors")
        ready = decisions.to_rule(found.state, setting)
        for decision in ready:
            causes.append({"kind": "decision", "id": decision.key,
                           "state": getattr(decision, "state", None),
                           "raised": decision.raised,
                           "ruled": getattr(decision, "ruled", None),
                           "ratify": setting})
        internal -= len(ready)
    if step.step == steps.RETRO and step.state == steps.NOT_DUE:
        ratify = (seen or {}).get(None)
        setting = getattr(ratify, "ratify", closing.RATIFY_DEFAULT)
        open_waits = tuple(one for one in waiting_items.open_of(found.state)
                           if ".W" in one.key)
        close_waits = closing.waits_before_retro(found.state, ratify=setting)
        for wait in open_waits:
            causes.append({"kind": "wait", "id": wait.key, "state": wait.state,
                           "raised": wait.raised, "set_by": wait.set_by})
        if len(close_waits) > len(open_waits):
            internal += 1
    causes.extend({"kind": "internal", "slot": slot}
                  for slot in range(max(0, internal)))
    return causes


def _told(group: dict) -> dict | None:
    """The wait of a group that its `pass` and `instead` already say line by line:
    what the brake says to do in place of a pass. None where it has none."""
    if not group.get("instead"):
        return None
    return {"reason": group["why"], "fix": "; ".join(group["instead"])}


def _drift_pass(group: dict, step: steps.Step, seen) -> None:
    """Make the re-check of a step whose newest report owes one for drift the drift
    form: its pass, why, and both ranges it reads, the target's change and the build's
    diff, whichever step's row asks for the re-check."""
    if step.settled or step.stage is None:
        return
    now = (seen or {}).get(step.stage)
    if now is None:
        return
    if step.step == steps.VERIFY_BUILD:
        moved, pass_ = now.drift, report_block.DRIFT
    else:
        moved = ((now.reported or {}).get(step.step) or (None, None))[1]
        pass_ = report_block.RECHECK
    if moved is None or not getattr(moved, "owed", False):
        return
    ranges = moved.ranges
    group.update({"pass": pass_, "why": moved.why or "the target moved under the build",
                  "version": None, "instead": [], "ranges": ranges})
    group["reads"] = [*(f"{side} {span}" for side, span in
                        (("the target's change", ranges["target"]),
                         ("the build's diff", ranges["build"])) if span),
                      *group["reads"]]


def _hand_in(group: dict, found: showing.Shown, step: steps.Step, seen) -> None:
    """Give a build's verification the newest hand-in of its build (`hand_in`), with
    `at_tip`, whether it was counted at the branch's tip as read now, and the design's
    declared count (`declared`). With none at the tip, the by-hand `hand-in` command
    goes first in `then`."""
    # Imported here: a brief prints these lines, and briefing imports this module.
    from .briefing import report_name

    build = builds.current(found.state, step.stage)
    if step.settled or build is None or build.ended is not None:
        return
    record = hand_in.newest(found.state, step.stage)
    now = (seen or {}).get(step.stage)
    tip = None if now is None else getattr(now, "tip", None)
    at_tip = record is not None and tip is not None and record.get("tip") == tip
    group["hand_in"] = {"record": record, "at_tip": at_tip,
                        "declared": hand_in.declared_files(found.state, step.stage)}
    if not at_tip:
        group["then"] = [f"moxi rounds hand-in {found.name} {step.stage} "
                         f"{report_name(step.stage)}: no hand-in is on record at "
                         "the build's tip", *group["then"]]


def group(found: showing.Shown, step: steps.Step, models, seen=None, *,
          fill: bool = True, count_numbers: bool = True) -> dict:
    """The group of `step`: its head, its waits and, with `fill`, the step's own lines
    (`LINES`, or a step of the user's own), which `then` and `reads` are made of. With
    `fill` false the lines are left empty and nothing of them is read: a reader that
    wants one step's lines asks for that step alone. With `count_numbers` false the
    retrospective's lines leave out its `numbers`, a count of the whole log. `models`
    is the `models` setting and `seen` what `checking.seen_of` read."""
    entry = step.entry or {}
    group = {"step": step.step, "stage": step.stage, "state": step.state,
             "built": step.state != steps.NOT_BUILT,
             "by": OPERATOR if step.step in _OPERATOR_STEPS else entry.get("by"),
             "tier": entry.get("model"), "model": None, "reads": [], "write": None,
             "then": [], "questions": list(step.questions), "waits": _waits(step)}
    group["causes"] = _causes(found, step, seen)
    if step.owes:
        group["owes"] = list(step.owes)
    # A step of the user's own may share a name with one of `LINES` (`fix`).
    is_own = step.entry is not None and flows.is_user_step(step.entry)
    lines = None if is_own else LINES.get(step.step)
    if lines is None and is_own:
        lines = {flows.COMMAND: _command, flows.REPORT: _report}.get(
            step.entry.get("does"))
    if lines is _retro and not count_numbers:
        lines = _retro_uncounted
    if fill and group["built"] and lines is not None:
        group.update(lines(found, step))
        if step.step == steps.VERIFY_BUILD or lines is _report:
            _drift_pass(group, step, seen)
        if step.step == steps.VERIFY_BUILD:
            _hand_in(group, found, step, seen)
        if lines is _render:
            _render_then(group, found, step, seen)
    group["model"] = model_of(models, group["tier"])
    if (step.stage is not None
            and stages.build_of(found.state, step.stage) == stages.BUILDING):
        group["changed"] = [one.data() for one in commission_block.changed(
            found.state, found.register, step.stage, others=found.others)]
    return group


def groups(found: showing.Shown, every: Sequence[steps.Step], models, seen=None, *,
           fill: bool = True) -> list[dict]:
    """The groups of the round `found`, from `every`, its steps as `steps.of` read them
    with `seen`: one for the step it is at, then one for each stage of the plan whose
    own first step not settled is another step, and one for a stage's `fix` step while
    it is ready or waiting, then one for each other step of the round's own that is
    ready. With `fill` false no step's lines are read (see `group`), so `then` and
    `reads` are empty."""
    at = None
    if found.state.status == states.OPEN:
        at = next((step for step in every if not step.settled), None)
    if at is None:
        return []
    found_groups = [group(found, at, models, seen, fill=fill)]
    for stage in stages.in_plan(found.state):
        first = next((step for step in every
                      if step.stage == stage.id and not step.settled), None)
        if first is not None and (first.step, first.stage) != (at.step, at.stage):
            found_groups.append(group(found, first, models, seen, fill=fill))
        # The fix step that is ready or waits on the lead gets its group too: the
        # stage's first step not settled is then its check or its verification, which
        # wait on it.
        fixing = _fixing(every, stage.id)
        if fixing is not None and fixing not in (at, first):
            found_groups.append(group(found, fixing, models, seen, fill=fill))
    # A step of the round's own that is ready gets its group too, though a stage's
    # step comes before it in the flow: ratifying can go on while a stage builds.
    for step in every:
        if (step.stage is None and step.state == steps.READY
                and (step.step, step.stage) != (at.step, at.stage)):
            found_groups.append(group(found, step, models, seen, fill=fill))
    return found_groups


def _fixing(every: Sequence[steps.Step], stage: str) -> steps.Step | None:
    """The built-in `fix` step of `stage` while it is ready or waiting, else None."""
    return next((one for one in every
                 if one.step == steps.FIX and one.stage == stage
                 and one.state in (steps.READY, steps.WAITING)
                 and not (one.entry is not None and flows.is_user_step(one.entry))),
                None)


def switch_group(name: str, one: switches.Switch,
                 owed: switches.Obligation | None = None, *, by: str | None = None) -> dict:
    """The group of `one`'s due obligation (`owed`; the lead's step, read from the log
    alone, when not given). An answered-off install question says to mark it and
    carries no `how`; a step carries the `how` of the way it turns, or none."""
    owed = (switches.Obligation(switches.LEAD, switches.STEP_OWED,
                                switches.step_how(one))
            if owed is None else owed)
    detail = ({"id": one.id, "line": one.line(), "mark": switches.OFF}
              if owed.what == switches.MARK_OWED else
              {"id": one.id, "line": one.line(), "how": owed.how, "turns": one.step})
    if one.kind == switches.INSTALL:
        detail.update(kind=one.kind, prefix=one.prefix, host=one.host,
                      stage=one.stage, recorded_at=one.at, recorded_n=one.raised)
    then = ("moxi rounds installed" if one.kind == switches.INSTALL
            else switches.mark_line(name, one.id))
    return {"step": f"switch {one.id}", "stage": one.stage, "state": steps.READY,
            "built": True, "by": owed.by if by is None else by,
            "tier": None, "model": None,
            "reads": [], "write": None, "then": [then],
            "questions": [], "waits": [], "causes": [],
            "switch": detail}


def switch_steps(state: states.State, *,
                 core: switches.Core | None = None) -> tuple[tuple[switches.Switch,
                                                                  switches.Obligation], ...]:
    """The due switch obligations `next` names, the lead's, each with what the lead
    owes (`switches.obligation`). A step the operator owes whatever its key reads
    (`switches.operator_owned`) is passed over before its key is read; the lists and
    the Landed line carry it. The others' keys are read once per module."""
    found = []
    with switches.one_show_per_module():
        for one in switches.steps_of(state):
            if switches.operator_owned(one, core):
                continue
            owed = switches.obligation(one, core)
            if owed is not None and owed.by in (switches.LEAD, switches.DIRECTOR):
                found.append((one, owed))
    return tuple(found)


def lead_steps(state: states.State, *,
               core: switches.Core | None = None) -> tuple[switches.Switch, ...]:
    """The switches of `switch_steps`: the due steps the lead owes."""
    return tuple(one for one, owed in switch_steps(state, core=core)
                 if owed.by == switches.LEAD)


def _switch_by(found: showing.Shown, owed: switches.Obligation, settings) -> str:
    """The agent name `next` gives a director-owned install step."""
    if owed.by != switches.DIRECTOR:
        return owed.by
    director = own.build_setting(settings, found.project, "director")
    lead = leads.of(found.state, found.project_lead)
    return director or (lead or {}).get("name") or switches.DIRECTOR


def _groups(found: showing.Shown, models, seen, settings=None) -> list[dict]:
    settings = own.load() if settings is None else settings
    every = steps.of(found.state, name=found.name, on_closed=found.on_closed,
                     register=found.register, seen=seen)
    found_groups = groups(found, every, models, seen)
    _recheck_groups(found, every, found_groups, models, seen)
    found_groups += _pictures_groups(found, found_groups, models, seen, settings)
    for one in found_groups:
        hold = (None if one["stage"] is None
                else parked.of(found.state, found.register, one["stage"]))
        facts = None if one["stage"] is None else levels.of_build(found.state, one["stage"])
        by_level = hold is not None and hold.whose == parked.LEVEL
        if not levels.plain_facts(facts) and not by_level:
            one["level"] = {key: facts[key] for key in ("level", "kind", "rank",
                                                         "old_urgent")}
            one["level"]["said"] = levels.words(facts["level"], facts["kind"],
                                                facts["rank"],
                                                old_urgent=facts["old_urgent"])
        if hold is not None:
            one["on_hold"] = hold.data()
            one["release"] = (f"moxi rounds mark {found.name} {one['stage']} "
                              + ("--level LEVEL --reason TEXT" if by_level
                                 else "--release --record PTR"))
    if found.state.status == states.OPEN:
        found_groups += [switch_group(found.name, one, owed,
                                      by=_switch_by(found, owed, settings))
                         for one, owed in switch_steps(found.state)]
    return found_groups


def _pictures_groups(found: showing.Shown, made: Sequence[dict], models, seen,
                     settings) -> list[dict]:
    """The render step's group of each open build whose pictures the driver's row 7
    starts and that `made` does not list, where they can't be started by themselves
    (`driving.pictures_said`: the worktree is on another machine, or the job at the tip
    was refused or failed), so the command and the machine are named."""
    from . import driving  # driving reads next, so it is loaded here

    listed = {one["stage"] for one in made if one["step"] == render_step.RENDER}
    added = []
    for build in builds.builds(found.state):
        if (build.ended is not None or build.stage in listed
                or not driving.starts_pictures(settings, build.repo)):
            continue
        step = steps.one(found.state, render_step.RENDER, build.stage, name=found.name,
                         on_closed=found.on_closed, register=found.register, seen=seen)
        here = places.made_here(checking.commission_of(found.state, build),
                                unrecorded_is_here=True)
        if step is None or step.state == steps.DONE or (here and step.state != steps.READY):
            continue
        read = (seen or {}).get(build.stage)
        tip = None if read is None else (read.tip or read.head)
        unread = read is None or read.render is None or read.tip is None
        if not (unread and not here) and driving.pictures_due(found.state, build,
                                                              seen or {}) is not None:
            continue
        if driving.pictures_said(found.state, build, tip, found.name):
            added.append(group(found, step, models, seen))
    return added


def _elsewhere(found: showing.Shown, build) -> bool:
    """Whether `build`'s worktree is recorded as made on another machine."""
    return not places.made_here(checking.commission_of(found.state, build),
                                unrecorded_is_here=True)


def _recheck_groups(found: showing.Shown, every: Sequence[steps.Step], made: list[dict],
                    models, seen) -> None:
    """Put in `made`, after a stage's other groups, a group for its `verify-build` that
    reads ready while its `check` waits: `groups` gives a stage its first step not
    settled alone, so a re-check that is ready after a fix commit would go unseen while
    the check waits on the findings."""
    for stage in stages.in_plan(found.state):
        by_step = {one.step: one for one in every if one.stage == stage.id}
        check, verify = by_step.get(steps.CHECK), by_step.get(steps.VERIFY_BUILD)
        if (check is None or verify is None or check.state != steps.WAITING
                or verify.state != steps.READY):
            continue
        places_of = [n for n, one in enumerate(made) if one["stage"] == stage.id]
        if not places_of or any(made[n]["step"] == steps.VERIFY_BUILD for n in places_of):
            continue
        made.insert(places_of[-1] + 1, group(found, verify, models, seen))


# -- the launcher's queue ----------------------------------------------------------------

def _open_builds(state: states.State) -> dict:
    """Each stage's open build in an open round, by stage."""
    if state.status != states.OPEN:
        return {}
    return {one.stage: one for one in builds.builds(state)
            if one.ended is None and builds.current(state, one.stage) == one}


def _job_steps(step: str, state: states.State) -> tuple[str, ...]:
    """The steps whose jobs a group of `step` lists: its own, and for `verify-build` the
    built-in `fix` that comes before its re-check, where the round's flow has it: a step
    of the user's own called `fix` is no fixer's (`fix_step.in_flow`)."""
    if step == steps.VERIFY_BUILD and fix_step.in_flow(state.steps):
        return (step, steps.FIX)
    return (step,)


def _queue_jobs(found: showing.Shown, made: list[dict],
                jobs_read: queue_read.Read | None = None, *,
                own: bool = False) -> str | None:
    """Put `jobs` on each group in `made` of a stage with an open build, and with `own`
    on each group of a round's own step, from one read of the launcher's queue
    (`jobs_read`, read here from the commission of the round's oldest open build when
    left out); make `verify-build` wait while a `fix` job of its stage is open. Gives
    why the queue was not read where a read was wanted, else None. A round with no open
    build, and no own step asked about, asks the launcher nothing."""
    opened = _open_builds(found.state)
    owns = own and any(one["stage"] is None and not _is_switch(one) for one in made)
    if not opened and not owns:
        return None
    if jobs_read is None:
        since = min((str(checking.commission_of(found.state, one).get("at") or "")
                     for one in opened.values()), default="")
        jobs_read = queue_read.read(since or log.stamp())
    if not jobs_read.ok:
        return jobs_read.reason
    for one in made:
        step, stage = str(one["step"]), one["stage"]
        if _is_switch(one):
            continue
        if stage is None:
            if own:
                one["jobs"] = [queue_read.entry(job) for job in jobs_read.jobs
                               if queue_read.field(job, "step") == step
                               and queue_read.is_open(job)
                               and queue_read.tied(job, name=found.name, stage=None,
                                                   step=step, places=(found.round_dir,))]
            continue
        build = opened.get(stage)
        if build is None:
            continue
        commissioned = checking.commission_of(found.state, build)
        worktree = commissioned.get("worktree")
        place = ((places.expand_home(worktree),)
                 if isinstance(worktree, str) and worktree else ())
        one["jobs"] = [
            queue_read.entry(job) for job in jobs_read.jobs
            if queue_read.field(job, "step") in _job_steps(step, found.state)
            and queue_read.tied(job, name=found.name, stage=stage, places=place)
            and (queue_read.is_open(job)
                 or (queue_read.field(job, "state") == queue_read.FAILED
                     and queue_read.ended_after(job, commissioned.get("at"))))]
        if step == steps.VERIFY_BUILD:
            _fix_waits(one)
    return None


def _is_switch(one: dict) -> bool:
    return str(one["step"]).startswith("switch ")


def _fix_waits(one: dict) -> None:
    """Make the `verify-build` group `one` wait for each open `fix` job in its `jobs`,
    with an internal cause, so the wait is never taken for the operator's."""
    internal = sum(1 for cause in one["causes"] if cause.get("kind") == "internal")
    for job in one["jobs"]:
        if job["step"] != steps.FIX or job["state"] in queue_read.ENDED:
            continue
        one["waits"].append({
            "reason": f"job {job['job']} fixes {one['stage']} ({job['state']}): no "
                      "re-check starts while a fixer works",
            "fix": f"moxi launcher queue show {job['job']}"})
        one["causes"].append({"kind": "internal", "slot": internal})
        internal += 1
        one["state"] = steps.WAITING


def _job_line(group: dict, job: dict, now: datetime | None = None) -> str:
    """A job of a group's `jobs` as a line: its state word, or when it failed."""
    step = "" if job["step"] == group["step"] else f" ({job['step']})"
    if job["state"] == queue_read.FAILED and job["ended"]:
        return f"queue: job {job['job']}{step} failed at {times.moment(job['ended'])}"
    return f"queue: job {job['job']}{step} {_job_state(job, now)}"


def _job_state(job: dict, now: datetime | None = None) -> str:
    """An open job's state as `next` says it: the state word, and for a job the queue
    re-queued, its count and when it runs again: `waiting: re-queued (2), runs at
    <time>`, `... due, waiting for room` once `now` is past that time, and `re-queued`
    alone where neither a count nor a time is known."""
    requeued = job.get("requeued")
    if not requeued:
        return job["state"]
    words = "re-queued" + (f" ({requeued['count']})" if requeued.get("count") else "")
    at = requeued.get("at")
    if at:
        now = now or datetime.now(timezone.utc)
        words += (", due, waiting for room" if queue_read.due(at, now)
                  else f", runs at {times.moment(at)}")
    return f"{job['state']}: {words}"


# -- the warnings ------------------------------------------------------------------------

def _warning(what: str, text: str, fix: str | None = None) -> dict:
    return {"what": what, "text": text, "fix": fix}


def _warnings(found: showing.Shown, seen=None) -> list[dict]:
    state, name = found.state, found.name
    fold = f"moxi rounds fold {name}"
    warnings = []
    if versions.current(state) is not None:
        moved = versions.unchanged(state, found.round_dir, name)
        if moved is not None:
            warnings.append(_warning(DESIGN_MOVED, moved.reason, moved.fix))
    read = versions.design_verdicts(state)
    if read and BELOW_TIER in read[-1].flags:
        last = read[-1]
        warnings.append(_warning(
            BELOW_TIER, f"the newest report of the design, of v{last.design}, says "
                        f"{last.model} wrote it, a model below the tier its pass is "
                        "held to"))
    if found.register is None:
        warnings.append(_warning(
            PROJECT_LOG_UNREADABLE,
            "the project's log cannot be read, so its standing rulings and the "
            f"round's trace cannot be checked: {found.register_unreadable.reason}"))
    for one in tracing.stale(state, found.register, others=found.others):
        warnings.append(_warning(
            STALE_ROW, "the design's row cites a ruling that stands no longer: "
                       f"{tracing.stale_line(tracing.stale_data(one))}",
            f"give {versions.DESIGN_FILE} the row of the ruling that stands, then "
            f"{fold}"))
    planned = [stage.id for stage in stages.in_plan(state) if stage.round is None]
    if len(planned) >= MANY_BUILDS:
        warnings.append(_warning(
            MANY_STAGES, f"{name} plans {len(planned)} stages that are builds "
                         f"({', '.join(planned)}); a part of the work that stands on "
                         "its own can be a child round, run as a round of its own",
            f"plan it in {versions.DESIGN_FILE} as a [[stage]] with round = "
            "\"<project>/<slug>\", then " + fold))
    for stage in stages.in_plan(state):
        if stages.build_of(state, stage.id) is not None:
            continue
        for one in tracing.holding(state, stage.id, found.register):
            warnings.append(_warning(
                HOLDS_STAGE, f"{one.id} holds {stage.id} until a version of the "
                             f"design has a row for it: {one.text}",
                f"give {versions.DESIGN_FILE} a row for {one.id}, then {fold}"))
    for build in builds.builds(state):
        left = [] if build.ended is not None else sizing.unsized(state, build)
        if left == [sizing.ONE_SLICE]:
            warnings.append(_warning(
                UNSIZED, f"{build.stage} declares no slices, and its one slice has no "
                         "sized brief: size the brief before a worker gets it",
                sizing.mark_line(name, build.stage)))
        elif left:
            warnings.append(_warning(
                UNSIZED, f"{build.stage}'s slice{'' if len(left) == 1 else 's'} "
                         f"{', '.join(left)} {'has' if len(left) == 1 else 'have'} no "
                         "sized brief: size each brief before a worker gets it",
                sizing.mark_line(name, build.stage)))
    warnings += _unjudged(found, seen)
    return warnings


def _unjudged(found: showing.Shown, seen) -> list[dict]:
    """A warning for each open build that changes web files, as its recorded
    `render.paths` match them, in a project that set no `render.command` at its
    commission: no agent looks at its pages. A round whose flow has no `render` step
    gets none: nobody is asked to look."""
    said = []
    if not flows.has(found.state.steps, render_step.RENDER):
        return said
    for stage, read in (seen or {}).items():
        owed = getattr(read, "render", None)
        build = builds.current(found.state, stage)
        if owed is None or not owed.touches or build is None or build.ended is not None:
            continue
        recorded = render_step.recorded(found.state, build)
        if (recorded is None or not recorded.get("enabled")
                or recorded.get("command_set")):
            continue
        said.append(_warning(
            RENDER_UNJUDGED, f"{stage} changes web files and {build.repo} sets no "
                             "render.command, so no agent looks at its pages",
            f"set projects.{build.repo}.render.command (the rounds README's \"The render "
            "index\"); builds commissioned after it are judged"))
    return said


# -- the reading -------------------------------------------------------------------------

def read(name: str, *, settings=None, run_trial: bool = True,
         jobs_read: queue_read.Read | None = None, seen: dict | None = None) -> dict:
    """What is next in the round `name`, `<project>/<slug>`, as data. `settings` is
    what `settings.load()` gives, read now when left out. Nothing is written but the
    kept answer of each trial merge a build's drift asks for, which this reader runs as
    finish would (`checking.seen_of` with `run_trial`). With `run_trial` false no
    trial runs and nothing at all is written: the drift reads the kept answer only.
    `jobs_read` is the launcher's queue as `queue_read.read` gave it, read here once
    when the round has an open build and it is left out; a caller that asks of several
    rounds reads it once. `seen` is what `checking.seen_of` read of the round's open
    builds, read here when left out.

    Raises `BadArgument` for no name and for a project's key, and what
    `showing.show` raises for a round that can't be found. A log that can't be read
    raises nothing: the round is given as unreadable."""
    if not isinstance(name, str) or not name.strip():
        raise BadArgument("nothing says which round's next step to print",
                          "name a round: moxi rounds next <project>/<slug>")
    if "/" not in name:
        raise BadArgument(f"{name} is a project, and a step is of one round",
                          f"name a round, <project>/<slug>; moxi rounds list {name} "
                          "lists the project's")
    settings = own.load() if settings is None else settings
    found = showing.show(name, settings=settings, refresh=False)
    said = {"round": found.name, "folder": str(found.round_dir), "notice": found.notice}
    if found.unreadable is not None:
        error = found.unreadable
        return {**said, "unreadable": {"file": str(error.file), "line": error.line,
                                       "problem": error.problem, "reason": error.reason,
                                       "fix": error.fix}}
    if seen is None:
        seen = checking.seen_of(found.state, found.name, settings=settings,
                                run_trial=run_trial)
    made = _groups(found, settings["models"], seen, settings)
    unread = _queue_jobs(found, made, jobs_read)
    due, waiting = later.for_next(found.name, found.register, settings=settings)
    return {**said, "status": found.state.status, "flow": found.state.flow,
            "groups": made,
            **({} if unread is None else {"queue_unread": unread}),
            "close": (None if found.state.status != states.OPEN
                      else _close(found, settings, seen)),
            "warnings": _warnings(found, seen),
            "stalls": notices.stalled_rows(found.name, settings=settings),
            "later": due, "later_waiting": waiting}


def groups_of(found: showing.Shown, *, settings,
              read: Mapping[str, object] | None = None,
              run_trial: bool = True) -> list[dict]:
    """The `groups` `read` gives for the round `found`, a readable round as
    `showing.show` gave it, and nothing else of what `read` gives. `read` is the
    round's open builds by stage as `open_builds` read them, read here when left out
    (`checking.seen_of`); a caller that asks of several rounds reads each repo's once."""
    seen = checking.seen_of(found.state, found.name, settings=settings, read=read,
                            run_trial=run_trial)
    return _groups(found, settings["models"], seen, settings)


# -- one line of what is next ------------------------------------------------------------

#: Who `next_line` says must act: nobody, since a queue job carries the step or the
#: stage is finished; the operator; or the round's lead.
NEEDS_NONE = "none"
NEEDS_OPERATOR = OPERATOR
NEEDS_LEAD = "lead"
NEEDS = (NEEDS_NONE, NEEDS_OPERATOR, NEEDS_LEAD)


def _chosen(made: Sequence[dict]) -> dict | None:
    """The group `next_line` says, of one stage's groups (or the round's own steps'):
    the first that is ready, else the first with an open job of its own step in its
    `jobs`, else the first with any open job there (a `verify-build` that waits for a
    `fix` job lists it, and so does the stage's `fix` group while it has one), else the
    first. None for no group."""
    for one in made:
        if one["state"] == steps.READY:
            return one
    for of_its_step in (True, False):
        for one in made:
            if any(job["state"] not in queue_read.ENDED
                   and (job["step"] == one["step"] or not of_its_step)
                   for job in one.get("jobs", ())):
                return one
    return made[0] if made else None


def next_line(name: str, stage: str | None = None, *, settings=None,
              jobs_read: queue_read.Read | None = None) -> dict:
    """One line of what is next for `stage` of the round `name`, or with `stage` None
    for the round's own step it is at, made from `next`'s group of it (`_chosen`), and
    who must act. Gives `{"line", "step", "state", "needs", "driver"}`: `line` one line
    such as `next: B3 verify-build ready: job x-1 running`, `step` and `state` the
    group's (None where no step is said), `needs` one of `NEEDS`, and `driver` whether
    the driver queued the step at the build's tip and no job carries it yet. Where an
    end at that tip spent the driver's key, the line says so and how to free it.

    `needs` is `none` only where an open queue job carries the step (one that waits
    behind another counts), the driver queued it (`driver` true), or the stage is
    finished with no switch due; `operator` for
    a step `notices.operator_wait` gives the operator, a group of the operator's, or a
    finished stage's switch the operator owes (`switches.owed_by`); `lead` for the rest,
    a queue that can't be read included. A round that ended, and a stage out of the
    plan, need the lead. An unread queue is said at the line's end. Reads the queue once
    (or uses `jobs_read`, a read of it the caller made for several rounds) and git as
    `next` does, runs no trial merge and writes nothing.

    Raises `BadArgument` or `BadName` for invalid arguments, and `UnknownProject`,
    `NoFolder`, `NoRound` or `Unreadable` for a round that can't be read."""
    if not isinstance(name, str) or not name.strip():
        raise BadArgument("nothing says which round to read",
                          "name a round as <project>/<slug>")
    if stage is not None and (not isinstance(stage, str)
                              or not questions.STAGE.fullmatch(stage)):
        raise BadArgument(f"{stage!r} is not a stage's id", "name the stage as B<n>")
    settings = own.load() if settings is None else settings
    found = showing.show(name, settings=settings, refresh=False)
    if found.unreadable is not None:
        raise found.unreadable
    state = found.state
    said = {"line": "", "step": None, "state": None, "needs": NEEDS_LEAD, "driver": False}
    if state.status != states.OPEN:
        return {**said, "line": "next: the round is closed"}
    if stage is not None:
        where = stages.state_of(state, stage)
        if where != stages.PLANNED:
            words = "left the plan" if where == stages.LEFT else "is not in the plan"
            return {**said, "line": f"next: {stage} {words}"}
        if stages.build_of(state, stage) == stages.FINISHED:
            return {**said, **_finished_line(state, stage)}
    seen = checking.seen_of(state, found.name, settings=settings, run_trial=False)
    made = _groups(found, settings["models"], seen, settings)
    unread = _queue_jobs(found, made, jobs_read, own=stage is None)
    one = _chosen([group for group in made
                  if group["stage"] == stage and not _is_switch(group)])
    label = "" if stage is None else f"{stage} "
    if one is None:
        words = "has no open step" if stage else "no step of the round's own is open"
        return {**said, "line": _one_line(f"next: {label}{words}")}
    jobs = one.get("jobs", ())
    carried = [job for job in jobs if job["step"] == one["step"]
               and job["state"] not in queue_read.ENDED]
    driven = None if carried else _driver_of(state, seen, stage, one["step"])
    if carried or (driven or {}).get("driver"):
        needs = NEEDS_NONE
    elif one.get("by") == OPERATOR or notices.operator_wait(one, state):
        needs = NEEDS_OPERATOR
    else:
        needs = NEEDS_LEAD
    told = []
    if carried:
        told.append(f"job {carried[0]['job']} {_job_state(carried[0])}")
    elif (driven or {}).get("spent"):
        told.append(f"{driven['spent']}; the driver queues no second job at one tip: "
                    f"commit, or moxi rounds mark {found.name} {stage} --step "
                    f"{one['step']} --worker none")
    elif (driven or {}).get("driver"):
        told.append("the driver queued it")
    elif one["state"] == steps.WAITING:
        reason = next((wait["reason"] for wait in one["waits"] if wait.get("reason")),
                      one.get("why"))
        if reason:
            told.append(str(reason))
    failed = [job for job in jobs if job["step"] == one["step"]
              and job["state"] == queue_read.FAILED and job["ended"]]
    if failed and not carried:
        last = failed[-1]
        told.append(f"job {last['job']} failed at {times.moment(last['ended'])}")
    if unread is not None and (stage is None or stage in _open_builds(state)):
        told.append(f"queue not read ({unread})")
    head = f"next: {label}{one['step']} {one['state']}"
    return {**said, "line": _one_line(head + (": " + "; ".join(told) if told else "")),
            "step": one["step"], "state": one["state"], "needs": needs,
            "driver": bool((driven or {}).get("driver"))}


def _driver_of(state: states.State, seen, stage: str | None, step: str) -> dict | None:
    """What the driver's records say of `step` of `stage` at the tip `seen` reads:
    `driving.queued_line`'s answer, None for the round's own step."""
    if stage is None:
        return None
    from . import driving  # driving reads next, so it is loaded here

    tip = getattr(seen.get(stage), "tip", None)
    return driving.queued_line(state, stage, step, tip)


def _finished_line(state: states.State, stage: str) -> dict:
    """`next_line` of a finished stage: the first due switch of its own, owed by the
    operator or else the lead (`switches.owed_by`), or nothing left to do."""
    for one in switches.steps_of(state, stage):
        owner = switches.owed_by(one)
        if owner is None:
            continue
        who = (NEEDS_OPERATOR if owner in (switches.OPERATOR, switches.ANSWER_OWED)
               else NEEDS_LEAD)
        return {"line": _one_line(f"next: {stage} finished: switch {one.id} is owed by "
                                  f"the {who}: {one.line()}"),
                "step": f"switch {one.id}", "state": steps.READY, "needs": who}
    return {"line": f"next: {stage} finished", "needs": NEEDS_NONE}


def _one_line(text: str) -> str:
    """`text` as one line: line breaks and runs of spaces folded to one space."""
    return " ".join(str(text).split())


# -- as lines ----------------------------------------------------------------------------

def _head(said: dict, group: dict) -> str:
    parts = [f"round {said['round']}", f"flow {said['flow']}"]
    if group["stage"] is not None:
        parts.append(f"stage {group['stage']}")
    parts.append(f"step {group['step']}")
    if not group["built"]:
        return "   ".join([*parts, "not built in this version"])
    who = []
    if group["by"] is not None:
        who.append(f"by {group['by']}")
    if group["tier"] is not None:
        model = "" if group["model"] is None else f" ({group['model']})"
        who.append(f"tier {group['tier']}{model}")
    if who:
        parts.append(", ".join(who))
    return "   ".join(parts)


def _pass_line(group: dict) -> str:
    if group["pass"] is None:
        return f"pass:  none: {group['why']}"
    if group["version"] is None:
        return f"pass:  {group['pass']}: {group['why']}"
    return f"pass:  {group['pass']} of v{group['version']}: {group['why']}"


def _queue_line(place: dict) -> str:
    """A member's place in its queue, as the queue file reads now."""
    said = [f"position {place['position']} in {place['repo']}'s queue"]
    if place.get("batch") is not None:
        said.append(f"in batch {place['batch']}, CI pending")
    if place.get("paused") is not None:
        said.append(f"queue paused: {place['paused']}")
    if place.get("red"):
        said.append(place["red"])
    if place.get("lead") is False:
        said.append("the round has no lead: the lander tells the builder when it can "
                    "receive, else the director")
    return "; ".join(said)


#: The kind of checklist lines each step's group prints; any other step's are a build's.
_CHECKLIST_KIND = {steps.DESIGN: checklist.DRAFTING, steps.VERIFIES: checklist.CHECKING}


def _group_lines(said: dict, group: dict) -> list[str]:
    lines = [_head(said, group)]
    if group.get("level") is not None:
        lines.append(f"level: {group['level']['said']}")
    if group.get("on_hold") is not None:
        lines.append(f"{parked.WORDS}: {parked.said(group['on_hold'])}")
    if group.get("release") is not None:
        lines.append(f"release: {group['release']}")
    if group.get("stepped") is not None:
        lines.append(f"stepped up: from {group['stepped']['was']} at its opening, by the "
                     f"checklist marks {', '.join(group['stepped']['marked'])}")
    lines += [line for one in group.get("changed", ())
              for line in commission_block.lines(one)]
    if group["built"]:
        if group.get("held") is not None:
            held = group["held"]
            lines.append(f"held: {held['reason']}; other builds keep landing")
            lines.append(f"do:    retry it: {held['retry']}")
            lines.append(f"do:    leave it: {held['leave']}")
        if "pass" in group:
            lines.append(_pass_line(group))
            lines += [f"do:    {line}" for line in group["instead"]]
        if group["questions"]:
            lines.append(f"questions: {', '.join(group['questions'])}")
        if group.get("export") is not None:
            lines.append(f"export: {group['export']}")
        if group.get("claim") is not None:
            lines.append(f"claim: {group['claim']}, first")
        if group.get("switch") is not None:
            one = group["switch"]
            if isinstance(one, str):
                lines.append("switch: a setting the work adds that is off by default, "
                             f"or a step it needs after landing: {one}")
            elif "mark" in one:
                lines.append(f"switch: {one['id']} {one['line']}, answered "
                             f"{one['mark']}; mark it")
            else:
                lines.append(f"switch: {one['id']} {one['line']}, a step that turns it "
                             f"{one['turns']}")
                if one["how"]:
                    lines.append(f"how:   {one['how']}")
        if group["write"] is not None or group["reads"]:
            lines.append(f"reads: {'; '.join(group['reads']) or 'nothing named'}")
        if group["write"] is not None:
            lines.append(f"write: {group['write']}")
        if group.get("search") is not None:
            lines.append(f"search: run {group['search']} with words and tags for the "
                         "design's subject; declare each search in [[search]], at least "
                         "one with words; give every hit a [[trace]] row or a place in "
                         "passed")
        if group.get("hand_in") is not None:
            lines += _hand_in_lines(group["hand_in"])
        lines += [f"then:  {line}" for line in group["then"]]
        lines += [f"briefs: {line}" for line in group.get("briefs", ())]
        if "checklist" in group:
            lines += checklist.lines(group["checklist"], _CHECKLIST_KIND.get(
                group["step"], checklist.BUILDING))
        lines += [f"criteria: {line}" for line in group.get("criteria", ())]
        lines += [f"brief: {line}" for line in group.get("brief", ())]
        if "ci" in group:
            read = group["ci"]
            lines.append("ci:    no read on record" if read is None
                         else f"ci:    {showing.ci_line(read)}")
            for one in (read or {}).get("workflows") or ():
                url = "" if one.get("url") is None else f"   {one['url']}"
                lines.append(f"         {one['path']}: {one['reading']}{url}")
        if group.get("queue") is not None:
            lines.append(f"queue: {_queue_line(group['queue'])}")
        lines += [_job_line(group, one) for one in group.get("jobs", ())]
        lines += [f"owes:  {line}" for line in group.get("owes", ())]
        if "numbers" in group:
            lines += ["numbers:", *(f"  {line}" for line in
                                    counted.lines(group["numbers"]))]
    told = _told(group)
    for wait in group["waits"]:
        if wait != told:
            lines += [f"waits: {wait['reason']}", f"  fix: {wait['fix']}"]
    # Only a step known to wait for nothing says so: a step that waits has said what
    # for above, and what a step that is not built waits for is not known.
    if not group["waits"] and group["built"] and group["state"] != steps.WAITING:
        lines.append("waits: nothing")
    return lines


def _hand_in_lines(said: dict) -> list[str]:
    record = said["record"]
    if record is None:
        return ["hand-in: none on record"]
    where = "" if said["at_tip"] else " (not at the tip)"
    owed = hand_in.owed_lines(record)
    return [f"hand-in: {hand_in.line(record, said['declared'])}{where}",
            *(f"  owed: {one}" for one in (owed if len(owed) > 1 else ()))]


def stage_lines(found: showing.Shown, stage: str, names: Sequence[str]) -> list[str]:
    """The lines `next` prints for each step of `stage` named in `names`, in the flow's
    order, as the step stands now, whether or not the round is at it. They leave out
    the brief commands, which are the lead's to run, not the reader's."""
    settings = own.load() if found.settings is None else found.settings
    seen = checking.seen_of(found.state, found.name, settings=settings)
    every = steps.of(found.state, name=found.name, on_closed=found.on_closed,
                     register=found.register, seen=seen)
    said = {"round": found.name, "flow": found.state.flow}
    lines = []
    for step in every:
        if step.stage == stage and step.step in names:
            one = group(found, step, settings["models"], seen)
            one.pop("briefs", None)
            said_in = one.get("hand_in")
            if said_in is not None:
                one["then"] = [line for line in one["then"]
                               if not line.startswith("moxi rounds hand-in ")]
            lines += _group_lines(said, one)
            left = ((said_in or {}).get("record") or {}).get("left")
            if left:
                lines.append(f"the builder says it left: {left}; judge whether the "
                             "build is whole")
    return lines


def _close(found: showing.Shown, settings, seen) -> dict:
    """What the close of the open round waits for, and beside each line the command
    that ends it, None where a step's own group names it."""
    ratify = closing.ratify_of(settings, found.name)
    waited = list(closing.waits(found.state, on_closed=found.on_closed, ratify=ratify,
                                seen=seen))
    commands = closing.ends(found.state, found.name, on_closed=found.on_closed,
                            ratify=ratify)
    return {"waits": waited, "ends": [commands.get(line) for line in waited]}


def _close_lines(close: Mapping) -> list[str]:
    """The close of a round at no step: one line for each thing it waits for, the
    command that ends it under it."""
    waited = list(close["waits"])
    if not waited:
        return [closing.said(waited)]
    lines = []
    for line, command in zip(waited, close.get("ends") or [None] * len(waited)):
        lines.append(closing.said([line]))
        if command is not None:
            lines.append(f"  fix: {command}")
    return lines


def as_text(said: dict) -> str:
    """What `read` gave, as lines, ending in a line break."""
    if "unreadable" in said:
        lines = [f"round {said['round']}   unreadable", f"folder: {said['folder']}",
                 said["unreadable"]["reason"]]
        if said["unreadable"]["fix"]:
            lines.append(f"  fix: {said['unreadable']['fix']}")
    elif not said["groups"]:
        if said["status"] == states.OPEN:
            rest = "step none: every step of the flow is done or skipped"
        else:
            rest = f"step none: the round is {said['status']}"
        lines = [f"round {said['round']}   flow {said['flow']}   {rest}"]
        if said["close"] is not None:
            # Nothing is left to do at a step, so what keeps the round open is said.
            lines += _close_lines(said["close"])
    else:
        lines = []
        for group in said["groups"]:
            lines += [*([""] if lines else []), *_group_lines(said, group)]
    if said.get("queue_unread") is not None:
        lines.append(f"queue: not read ({said['queue_unread']})")
    for warning in said.get("warnings", ()):
        lines.append(f"warning: {warning['text']}")
        if warning["fix"] is not None:
            lines.append(f"  fix: {warning['fix']}")
    for stall in said.get("stalls", ()):
        delivery = ", ".join(
            f"{one.get('to') or 'nobody'} {one.get('delivery')}"
            for one in stall.get("delivery") or ()) or "delivery pending"
        lines.append(f"stalled: {stall.get('scope')} step {stall.get('step')} since "
                     f"{times.moment(stall.get('since'))}; {delivery}")
    if said.get("later_waiting"):
        lines.append(f"later: {said['later_waiting']} waiting")
    for due in said.get("later", ()):
        lines.append(due["line"])
    if said["notice"] is not None:
        lines.append(said["notice"])
    return "\n".join(lines) + "\n"


def as_json(said: dict) -> str:
    """What `read` gave, as JSON text, ending in a line break."""
    return json.dumps(said, indent=2, ensure_ascii=False) + "\n"


__all__ = ["ANSWER", "SCHEMAS", "LINES", "OPERATOR", "schema", "model_of", "group",
           "groups", "groups_of", "lead_steps", "next_line", "read", "stage_lines",
           "switch_command",
           "switch_group", "switch_steps",
           "as_text", "as_json", "DESIGN_MOVED", "BELOW_TIER", "STALE_ROW",
           "HOLDS_STAGE", "PROJECT_LOG_UNREADABLE", "RENDER_CRITERIA", "RENDER_UNJUDGED"]
