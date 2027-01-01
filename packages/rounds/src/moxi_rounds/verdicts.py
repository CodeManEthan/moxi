"""Recording a report's verdict: `verdict`, run by whoever wrote the report.

`record("<project>/<slug>", report, actor=...)` reads the data block of the report file
and appends one event, `verdict.recorded`. That event is the whole of the verdict: it
holds the kind of report, what the pass was, the verdict's word, the version of the
design the pass read, the model and the author the report names, the report's file
and the SHA-256 of its bytes, every finding of its block, and what the verdict takes
out of the record. Recorded inside a launch, it also carries the launch's request id
(`launch`, read as a claim reads it with `acts.launch_id`). The report's file is read
and never written. A report that is one of the files rounds writes in the round's
folder itself, `round-note.md` or `retro.md`, is refused, with another name to give
it: the next write to the round writes over that file.

A report of a design, of a build, of a step of the user's own, of a round's major
decisions or a retrospective is recorded here.

**A retro report** (`kind = "retro"`) is the round's written retrospective: it carries
no verdict word and no lists, only the answer to the round's done-when line where
the round has one (`done_when.retro_unmet`), and its event holds who wrote it, the
model, and the report's path and hash. It is refused in a flow with no `retro` step, which gets the
numbers only. Recorded, it makes the round's `retro` step done, and the round closes
on it once nothing else is waited for.

**A step report** (`kind = "step"`) is for a report step of the user's own that the
round's flow has, or for its `render` step (`checking.verdict_steps`), and reads one
build as a report of the build does, by the same rules of head and author, and is
recorded under its step's name. Its findings are findings of the build, each kept with
the step that raised it. It lists every open finding its own step's reports raised and
no finding any other report raised: it sets its own step's findings only. A report of
the build lists and sets every open finding, a step's included, except a render
finding's state: only a report that read the pictures sets that, so a report of the
build lists a render finding in the state the render reports and the lead's marks left
it, and is refused for any other.

**A render report** is the judge's step report on the pictures of a build's pages.
Each of its findings names its `page`, and its verdict event keeps each finding's `page`
and `before` (`report_block`). A finding the judge marks `before = true`, the page
having had the defect before the build, in the report that raised it or in the one that
sets it, names its `picture` in the set the report read and the `base` picture the
set's compare gives for that picture's key (`render_step.base_problem` says what
refuses it): the key is read from the picture, never from `base`. Set `no-action`, as
the judge does in the report that raises it, it needs a `[[wait]]` whose text names the
finding's id: the defect then waits on the operator as that waiting item, and the build
finishes. A finding a report of the older form raised marked `before` is set
`no-action` without being marked again only once a set of its page shot at the build's
base (a `render.ran` with `shot_at = "base"`, exit 0, no problem, some pages and not
the finding's among its missing ones) is recorded since it was raised. A defect the
base picture does not show, on a page with no base picture, or in a set whose base half
failed, is the build's own, and the report keeps it open. A render report may name the
`set` its judge read by its mark (`render_step.set_mark`); a mark that no `render.ran` of
the build recorded is refused, and its verdict event keeps the mark as `set`. Once it
is recorded, the verb says what the verdict counts for (`render_step.mark_said`): the
set of its mark alone, that a newer set waits for a judge, or that it names no set.

**Where a finding goes.** The event of a build or step report keeps each open
finding's `goes`, the checker's word for who takes it next (`report_block`); a finding
that is not open has none. The newest report that lists a finding decides where it
goes, as it decides its state (`findings`).

**A majors report** declares the decisions no build report will carry, each with its
stage, and names in `stages` the builds it covers, so it can say a build has none. Each
stage it names has a build, and its author built none of the stages it names: a
builder of another stage of the round may write it.

**A report of a build** reads one build, the stage's open one, at a head that is the
tip of its branch or an ancestor of it. The verdict is recorded against the head it
read, even when the branch moved since: whether later commits are covered is the
finish's question, so a fix committed before the verdict is recorded does not make the
report unrecordable. The event holds that head and its merge-base with the target as
it was before the build reached it (the target's head while the build is off it),
None when git gives none or several: a reading of the build. A report by the build's
builder is refused; the name is the report's own word, so this catches a mistake, not
bad faith. The report lists every finding the build holds as open, in some state, and
a finding new to the build takes an id no earlier report of the stage used
(`findings`). Each waiting item the report lists is an open waiting item of the round
from the moment it is recorded, and takes an id no earlier report of the stage used;
a later report of the same build may list an item again with the sentence on record,
and it is the same item (`waits`). The report answers the stage's done-when line in
`[done_when]` where the checker is its owner, and only there (`done_when.report_unmet`);
a `wait` is recorded as one more waiting item, `W<k>` the next id free in the stage,
or the one an earlier answer of the build, a report's or the lead's, gave the same
`until` (`done_when.fields`).
Each decision it lists is a record of the round in a question's basic form, and stays on it: a decision listed again keeps its sentence and
may be as heavy or heavier, never lighter (`decisions`). A report whose model the
`models` setting places in a weaker tier than the `verify-build` step names for its
pass is recorded with `model_tiers.BELOW_TIER`.

**A build report's switches.** A report of a build says `switches = "listed"` with its
rows or `switches = "none"` (`report_block`), and a row with a new id becomes a switch
of the stage once the verdict is recorded (`switches`). The verdict refuses the report,
whatever its word, when a switch on record for the stage is not restated by its id; a
row's id is another stage's switch, or one with another key; a row with a new id names
the key of another stage's open switch; a row says `needs = "lead"` for a key the core
keeps for the operator (`switches.is_fenced`); or the scan of the build's settings
(`switch_scan`) finds a key left off by default that no row names and no other stage's
open switch names. A row that changes the `how` of a switch on record is recorded, and
the result names each such switch with the text it held (`Recorded.hows`).
The scan compares `head` with its merge-base, or with the target's head when git gives
none or several; a module's `settings.toml` the core's reader refuses at `head` is
named in the refusal with the reader's words.

**A build report's page look.** Where a look at the build's pages is owed at the head
a publishable build report read (`page_look.owed`), the report is refused until it
lists a `[[look]]` for a page it opened, and on a stage that names pages one under each
name; the refusal says what changed, what to open and what to write. A `fold-first`
report is taken without one. The event keeps the report's looks (`looks`).

**Against the version it read.** A report names the frozen version its pass read, and
its verdict is recorded for that version, whether or not a later one was frozen since
and whatever the design's file holds now. So nothing that happens during a pass makes
its report unrecordable. A version that was never frozen is refused.

**Once.** A report whose bytes were recorded already is refused: it says nothing new.
The same file with other content, or a copy of it that was edited, is a new report.

**What a publishable verdict applies.** What a version's block took away waits with
that version. A verdict that finds the version publishable takes out of the record
what of it still stands: a question still asked is withdrawn, a hold loses the
stages the block took off it, a stage with no build leaves the plan, a stage waits
for fewer. A stage whose build is open or finished stays, and the verdict names it.
Only the stages the version took off a hold leave it, so a stage the hold gained
since stays held. Where a later version is the current one, the verdict applies only
what that version's block still makes: a question or a stage it declares again, a
wait it has again and a hold it widened again are left, and the verdict names each
with the reason. A verdict
that sends the design back applies nothing: the pass that objects to a removal is not
the thing that grants it.

**The trace check.** A design report is refused on a version the check of its trace
rows did not run on, and a publishable one on a version that fails it; a fold-first
report on a version that fails it is recorded (`tracing.outcome`). A version frozen
where the check was not asked for refuses nothing.

**What exists.** A design report of a full pass over a version that declares
`[[exists]]` rows says `exists = "searched"`, and is refused without it
(`exists.report_unmet`); a re-check, or a version with none, may say it or not. The
event keeps the word, and each finding's `missed`.

**Noted, not refused.** One full pass reads a design. A report of a full pass
recorded after another one is recorded all the same, with the flag
`brake.EXTRA_FULL_PASS`. A report whose model the `models` setting places in a weaker
tier than the step names for its pass is recorded with `model_tiers.BELOW_TIER`.

The standing of a design, which its verdicts give, is `versions.standing`.

**The quiet gate.** `record` announces itself to the quiet gate before recording
(`quiet.enter`, with the install's record read at the process's start). On a live
pending or a changed record it removes its ticket, waits until the update clears
(`quiet.wait_clear`) and starts again fresh (`quiet.restart`: `exec` on POSIX, a
child on Windows). Started nested under a live ticket (`quiet.TICKET_ENV`) it
writes no ticket and does not wait.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import times

from . import (acts, brake, builds, checking, decisions, done_when, ending, exists,
               findings, finish_gates, flows,
               folders, model_tiers, open_builds, page_look, places, questions, quiet,
               render_step,
               report_block, stages, stepping, switch_scan, switches, tracing, versions,
               waits, write)
from . import settings as own
from . import state as states
from .errors import BadBlock, NoLog, NoRound, Problem, Refused, RoundsError, Unmet
from .gitreads import Git

#: The step a round's flow must have for a pass to verify its design.
VERIFIES = stages.VERIFIES


@dataclass(frozen=True)
class Recorded:
    """A verdict as it was recorded: the round's `name`, the `verdict` as the log now
    holds it, the design's `standing` after it, and the `event` written. `failed`
    pairs each after-append callback that raised with what it raised."""

    name: str
    verdict: states.Verdict
    standing: versions.Standing
    event: dict
    failed: tuple[tuple[Callable, Exception], ...] = ()
    #: For a report of a build: each finding of the build after it, and what the
    #: build's finish still waits for, a line each.
    findings: tuple[findings.Finding, ...] = ()
    waits: tuple[str, ...] = ()
    #: For a report of a build: the waiting items it declared, open from now on.
    opened: tuple[waits.Wait, ...] = ()
    #: For a report of a build or of majors: each decision it lists, as the record
    #: now holds it.
    decisions: tuple[decisions.Decision, ...] = ()
    #: Of those not yet ruled, by key, the line said under each: whether it is the
    #: operator's to rule and the command that records the operator's ruling
    #: (`decisions.open_line`).
    open_as: Mapping[str, str] = field(default_factory=dict)
    #: For a report of a build: each switch on record whose `how` one of its rows
    #: changed, with the text it held before (`switches.hows_changed`).
    hows: tuple[switches.HowChange, ...] = ()
    #: For a render report: what it says of the set it names (`render_step.mark_said`).
    set_said: str | None = None


@dataclass
class _Read:
    """The report as the verb read it under the lock: its `block`, or the `error`
    that stopped the reading."""

    block: report_block.ReportBlock | None = None
    error: BadBlock | None = None
    #: Of the report's switch rows that say `needs = "lead"`, each key the core keeps
    #: for the operator, with the timers it switches.
    fenced: Mapping[str, list[str]] = field(default_factory=dict)


def applies(state: states.State, n: int, *, name: str = "the round"
            ) -> tuple[tuple[states.Pending, ...], tuple[tuple[states.Pending, str], ...]]:
    """What a verdict that finds version `n` publishable takes out of the record as it
    is now, and what it leaves, each with the reason: of what the version took away
    and still stands, everything but what the current version's block put back and a
    stage that can't leave the plan."""
    applied, left = [], []
    stands = {(one.what, one.id): one for one in versions.outstanding(state, n)}
    finished = questions.finished_stages(state) - questions.left_stages(state)
    for taken in versions.pending_removals(state, n):
        one = stands.get((taken.what, taken.id))
        if one is None:
            if taken.what == states.STAGE and taken.id in finished:
                # Its removal changes nothing any more, and the verdict says why it
                # stays, as it does of a stage with an open build.
                left.append((taken, stages.cannot_leave(state, taken.id, name=name)))
            continue
        kept, back, why = _still_made(state, one, n)
        if back is not None:
            left.append((back, why))
        if kept is None:
            continue
        why = (stages.cannot_leave(state, kept.id, name=name)
               if kept.what == states.STAGE else None)
        if why is None:
            applied.append(kept)
        else:
            left.append((kept, why))
    return tuple(applied), tuple(left)


def _still_made(state: states.State, one: states.Pending, n: int
                ) -> tuple[states.Pending | None, states.Pending | None, str]:
    """`one`, which version `n` took away, as the part of it the current version's
    block still makes, the part that block put back, and why that part is left. The
    pass read version `n`: what the design has declared again since is not what it
    found publishable."""
    now = versions.current(state)
    if now is None or now.n == n:
        return one, None, ""
    said = {kind: {entry.get("id"): entry for entry in now.declared.get(kind) or ()}
            for kind in (states.QUESTION, states.STAGE)}
    since = f"version {now.n} of the design"
    stays = f"a pass that read version {n} does not take out what the design says now"
    if one.what == states.QUESTION:
        if one.id in said[states.QUESTION]:
            return None, one, f"{since} asks {one.id} again, and {stays}"  # noqa: MX7 -- since is a version
    elif one.what == states.STAGE:
        if one.id in said[states.STAGE]:
            return None, one, f"{since} plans {one.id} again, and {stays}"  # noqa: MX7 -- since is a version
    elif one.what == states.AFTER:
        waits = (said[states.STAGE].get(one.id) or {}).get("after") or ()
        back = tuple(stage for stage in one.gone if stage in waits)
        if back:
            rest = tuple(stage for stage in one.gone if stage not in waits)
            return (replace(one, gone=rest) if rest else None, replace(one, gone=back),
                    f"{since} has {one.id} wait for {', '.join(back)} again, and "  # noqa: MX7 -- since is a version
                    f"{stays}")
    else:
        asked = said[states.QUESTION].get(one.id)
        then = next((entry for entry in
                     versions.declarations(state, n).get(states.QUESTION) or ()
                     if entry.get("id") == one.id), None)
        if asked is not None and then is not None and not questions.holds_every(
                _hold(then), _hold(asked)):
            return None, one, (f"{since} has {one.id} hold up more than version {n} "  # noqa: MX7 -- since is a version
                               f"did, and {stays}")
    return one, None, ""


def _hold(entry: dict) -> str | tuple[str, ...]:
    """What a block's entry for a question says it holds up."""
    blocks = entry.get("blocks", questions.ALL)
    return blocks if isinstance(blocks, str) else tuple(blocks)


def _entry(one: states.Pending) -> dict:
    entry: dict[str, object] = {"what": one.what, "id": one.id}
    if one.gone:
        entry["gone"] = list(one.gone)
    if one.blocks is not None:
        entry["blocks"] = questions.stored(one.blocks)
    return entry


def path(report: Path, round_dir: Path) -> str:
    """The report's file as the log names it: from the round's folder when it is in
    it, so the record reads the same wherever the folder is, else the whole path, under
    the home folder as `places.contract_home` writes it."""
    whole = Path(os.path.abspath(report))
    try:
        return whole.relative_to(Path(os.path.abspath(round_dir))).as_posix()
    except ValueError:
        return places.contract_home(whole)


def _generated_unmet(report: Path, round_dir: Path) -> Unmet | None:
    """Why a report at `report` can't be recorded when it is a file rounds itself
    writes in the round's folder `round_dir` (its note, or its numbers once it has
    ended), which the next write to the round would write over; else None."""
    from . import rendering

    shown = path(report, round_dir)
    if shown.casefold() not in (rendering.NOTE_FILE, rendering.RETRO_FILE):
        return None
    stem = Path(shown).stem
    return Unmet(f"{shown} in the round's folder is a file rounds writes itself, and "
                 "writes again whole after a write to the round (the numbers when it "
                 "ends), so a report there would be lost",
                 f"give the report another name, such as {stem}-report.md, and record "
                 "that")


def _again(state: states.State, block: report_block.ReportBlock,
           shown: str) -> list[Unmet]:
    """The refusal of a report whose bytes were recorded already: it says nothing new."""
    again = next((one for one in state.verdicts if one.sha256 == block.sha256), None)
    if again is None:
        return []
    return [Unmet(f"a report with these bytes was recorded already, at {times.moment(again.at)} by "
                  f"{again.actor} as {again.report}: its verdict is in the record and "
                  "is not recorded twice", shown)]


def _of_build(state: states.State, block: report_block.ReportBlock, *, name: str,
              settings, report: str,
              fenced: Mapping[str, list[str]] | None = None) -> dict:
    """The fields of the verdict on a report of a build, or of a step of the user's own
    for a build, read from git now; refused with every unmet rule when it can't be
    recorded."""
    shown = f"moxi rounds show {name}"
    stage = block.stage
    build = builds.current(state, stage)
    if build is None or build.ended is not None:
        how = ("was never commissioned" if build is None
               else f"has no open build: its last one is {build.ended}")
        raise Refused([Unmet(f"{stage} of {name} {how}, so there is no build for the "
                             "report to have read", shown)])
    unmet = []
    # A report of a step of the user's own speaks for its own step: it lists the
    # findings that step's reports raised, and only those.
    step = block.step if block.kind == report_block.STEP else findings.VERIFY_BUILD
    if step != findings.VERIFY_BUILD and step not in checking.verdict_steps(state):
        flow = stepping.current(state).name
        unmet.append(Unmet(
            f"the report is for the step {step}, and the flow {flow} of {name} has no "
            f'step {step} with does = "{flows.REPORT}": nothing would read its verdict',
            f"give step the name of a report step of the flow ({shown})"))
    from . import step_workers

    builder = step_workers.build_worker(state, build).builder
    if block.by == builder:
        unmet.append(Unmet(
            f"the report is by {block.by}, who built {stage}: a builder's own report "
            "does not verify the build", "have a checker who did not build it read "
            "the build and write the report"))
    held = findings.of_build(state, build)
    listed = {one.id for one in block.findings}
    for one in held:
        if one.open and one.id not in listed and (
                step == findings.VERIFY_BUILD or one.step == step):
            unmet.append(Unmet(
                f"the finding {one.key} is open on {stage}'s record and the report "
                "does not list it: a report can't drop a finding by leaving it out",
                f'list {one.id} with the state it has at the head the pass read: '
                f'"{report_block.OPEN}", "{report_block.FIXED}" or '
                f'"{report_block.NO_ACTION}"'))
        elif one.id in listed and step != findings.VERIFY_BUILD and one.step != step:
            unmet.append(Unmet(
                f"the finding {one.key} was raised by a report of {one.step}, and this "
                f"report of the step {step} lists it: a step's report sets only the "
                "findings its own step raised", f"leave {one.id} out; a report of "
                f"{one.step}, or the build's verification, sets its state"))
    unmet += _render_states(block, held, step=step)
    if step == report_block.RENDER:
        unmet += _before_unmet(state, build, block, held, name=name)
        unmet += _set_unmet(state, build, block, name=name)
    own_ids = {one.id for one in held}
    used = findings.taken(state, stage) - own_ids
    for one in block.findings:
        if one.id in used:
            unmet.append(Unmet(
                f"the finding {one.id} is new to {stage}'s build, and an earlier report "
                f"of {stage} used the id {one.id}: an old id never names a new finding",
                "give it an id no report of the stage used"))
    # A report restates its lists in full, so an item an earlier report of this build
    # declared may be listed again; its id then names that item and no other.
    declared = {one.id: one for one in waits.of_build(state, build)}
    # A lead's done-when wait has no report. A later report that lists it back keeps
    # the id, and one that gives that id a new sentence is refused.
    for one in waits.of_round(state):
        if (one.stage == stage and one.report is None and one.raised
                and findings.within(state, build, one.raised)):
            declared.setdefault(one.id, one)
    for one in block.waits:
        was = declared.get(one.id)
        if was is not None:
            if was.text != one.text:
                unmet.append(Unmet(
                    f"the waiting item {was.key} is on record as {was.text!r}, from "
                    f"{was.report}, and the report lists {one.id} as {one.text!r}: an "
                    "id names one item, and a new item takes a new id",
                    f"list {one.id} with the sentence on record, or give the new item "
                    "an id no report of the stage used"))
            continue
        if one.id in used:
            unmet.append(Unmet(
                f"the waiting item {one.id} is new, and an earlier report of {stage} "
                f"used the id {one.id}: an old id never names a new waiting item, and "
                "one on record stays open until it is marked done",
                f"give it an id no report of the stage used; a waiting item on record "
                f"is marked done with {waits.mark_line(name, f'{stage}.{one.id}')}"))
    unmet += _decisions_unmet(state, [(stage, one) for one in block.decisions])
    unmet += done_when.report_unmet(state, block, name=name)
    if block.kind == report_block.BUILD:
        unmet += _switches_unmet(state, block, fenced=fenced or {})
    unmet += _again(state, block, shown)
    merge_base = None
    try:
        _key, root = folders.root(build.repo)
        git = Git(root)
        now = open_builds.of_round(name, [build.repo], settings=settings).get(stage)
        if now is None or now.build.n != build.n or now.status is None:
            why = (now.problem.reason if now is not None and now.problem is not None
                   else "its state can't be read")
            unmet.append(Unmet(f"{stage} can't be read from git: {why}", shown))
        else:
            tip = git.branch(build.branch)
            reads = tip if tip is not None else now.status.head
            if reads is None:
                unmet.append(Unmet(
                    f"{stage} has no head to read: its branch {build.branch} is gone "
                    "and git holds no commit of it", shown))
            elif not git.present([block.head]):
                unmet.append(Unmet(
                    f"the report read {block.head[:12]}, which {build.repo} does not "
                    "hold", "give head the whole hash of the commit the pass read"))
            elif block.head != reads and not git.is_ancestor(block.head, reads):
                where = (f"the tip of {build.branch}, {reads[:12]}" if tip is not None
                         else f"{stage}'s head {reads[:12]}")
                unmet.append(Unmet(
                    f"the report read {block.head[:12]}, which is neither {where} nor "
                    "an ancestor of it: it is not a commit of the build",
                    "give head the commit of the build the pass read"))
            else:
                # The target before the build reached it: its head while the build is
                # off it, else what it was just before the merge.
                bases = git.merge_bases(block.head, now.status.target_before)
                merge_base = bases[0] if len(bases) == 1 else None
                if block.kind == report_block.BUILD:
                    unmet += _look_unmet(state, build, block, git, name=name)
                    unmet += _scan_unmet(switch_scan.scan(
                        git, block.head, merge_base or now.status.target_before), block,
                        others=_others_open(state, stage))
    except RoundsError as exc:
        unmet.append(Unmet(exc.reason, exc.fix or shown))
    if unmet:
        raise Refused(unmet)
    fields: dict[str, object] = {"kind": block.kind}
    if step != findings.VERIFY_BUILD:
        fields["step"] = step
    fields |= {
        "pass": block.pass_, "verdict": block.verdict,
        "stage": stage, "head": block.head, "merge_base": merge_base,
        "model": block.model, "by": block.by,
        "report": report, "sha256": block.sha256}
    if block.set_mark is not None:
        fields["set"] = block.set_mark
    fields |= lists(block)
    fields |= done_when.fields(state, block, fields.get("waits"), build)
    noted = model_tiers.flags(settings["models"], state.steps, step,
                              pass_=block.pass_, model=block.model)
    if noted:
        fields["flags"] = noted
    return fields


def _look_unmet(state: states.State, build, block: report_block.ReportBlock, git: Git,
                *, name: str) -> list[Unmet]:
    """What refuses a publishable build report for want of a page look: a look owed at
    its `head` (`page_look.owed`) that its `[[look]]` rows leave unanswered. A
    `fold-first` report is taken without one."""
    if block.verdict != report_block.PUBLISHABLE:
        return []
    owed = page_look.owed(state, build, git, head=block.head)
    left = page_look.missing(owed, (one.page for one in block.looks))
    if not left:
        return []
    return [Unmet(page_look.said(owed, left=left),
                  f"add the [[look]] rows to the report and record it again: moxi rounds "
                  f"verdict {name} <your report>")]


def _set_unmet(state: states.State, build, block: report_block.ReportBlock, *,
               name: str) -> list[Unmet]:
    """What refuses a render report's `set`: a mark that no `render.ran` of the build
    recorded."""
    if block.set_mark is None or any(
            event.get(render_step.MARK) == block.set_mark
            for event in render_step.runs(state, build)):
        return []
    return [Unmet(
        f"the report names the set {block.set_mark}, and no set of {block.stage} on "
        "record has that mark", f"give set the mark moxi rounds next {name} gives for the "
        "set the judge read, or take set out")]


def _switches_unmet(state: states.State, block: report_block.ReportBlock, *,
                    fenced: Mapping[str, list[str]]) -> list[Unmet]:
    """What refuses a build report's switches against the record: a switch of its stage
    it does not restate by its id, a row whose id is another stage's switch or one with
    another key, a row with a new id and the key of another stage's open switch, and a
    row that says `needs = "lead"` for a key the core keeps for the operator."""
    stage = block.stage
    held = {one.id: one for one in switches.of_round(state)}
    others = _others_open(state, stage)
    listed = {one.id for one in block.switch_rows}
    unmet = []
    for one in held.values():
        if one.stage == stage and not one.left and one.id not in listed:
            unmet.append(Unmet(
                f"the switch {one.id} ({one.line()}) is on record for {stage} and the "
                "report does not restate it: a report lists every switch of its stage",
                f'add a [[switch]] with id = "{one.id}"; needs = "none" with what '
                "saying why, when the build has no such thing"))
    for row in block.switch_rows:
        was = held.get(row.id)
        if was is not None and was.stage is not None and was.stage != stage:
            unmet.append(Unmet(
                f"the switch row {row.id} names the switch {row.id} of {was.stage}, and "
                f"the report reads {stage}",
                "give the row an id no switch of the round has, or leave it out"))
        elif was is not None and was.key != row.key:
            unmet.append(Unmet(
                f"the switch row {row.id} names {row.key or 'no key'}, and the switch "
                f"{row.id} on record is {was.line()}",
                "give the row the switch's key, or an id no switch of the round has"))
        elif was is None and row.key in others:
            other = others[row.key]
            unmet.append(Unmet(
                f"the switch row {row.id} names {row.key}, which the open switch "
                f"{other.id} of {other.stage} names: a key has one open switch, and a "
                "report restates only its own stage's",
                f"leave the row out; {other.stage}'s report restates {other.id}"))
        timers = fenced.get(row.key or "")
        if row.needs == switches.LEAD and timers:
            unmet.append(Unmet(
                f"the switch row {row.id} says needs = \"lead\" for {row.key}, which "
                f"switches the timer {', '.join(timers)}: only the operator turns it on",
                f'give it needs = "{switches.OPERATOR}"'))
    return unmet


def _others_open(state: states.State, stage: str | None) -> dict[str, switches.Switch]:
    """The open switches of stages other than `stage`, by key: a report of `stage` may
    neither name one by its id nor by its key."""
    return {one.key: one for one in switches.of_round(state)
            if one.key is not None and one.is_open and one.stage is not None
            and one.stage != stage}


def _scan_unmet(scanned: switch_scan.Scanned, block: report_block.ReportBlock, *,
                others: Mapping[str, switches.Switch] | None = None) -> list[Unmet]:
    """What refuses a build report the scan of its settings finds wanting: a key left
    off by default that no row names and no other stage's open switch names, and a
    module's settings the core's reader refuses at the head the report read."""
    named = {one.key for one in block.switch_rows if one.key is not None}
    named |= set(others or {})
    unmet = []
    for off in scanned.off:
        if off.key in named:
            continue
        how = "adds" if off.new else "turns the default of"
        unmet.append(Unmet(
            f"the build {how} {off.key} off by default ({off.default!r}, in {off.file}), "
            "and no [[switch]] row names it",
            f'add a [[switch]] with key = "{off.key}", its how and needs; or needs = '
            '"none" with what saying why its default is the state it is meant to run '
            "in"))
    for one in scanned.unreadable:
        if one.commit == block.head:
            unmet.append(Unmet(
                f"the scan of the build's settings can't read {one.file}: {one.said}",
                "correct the file, or check the build at a head where it reads"))
    return unmet


def _render_states(block: report_block.ReportBlock, held, *,
                   step: str) -> list[Unmet]:
    """What refuses a report of the build that lists a render finding of the build in a
    state other than the one on record: only a report that read the pictures sets a
    picture's finding."""
    if step != findings.VERIFY_BUILD:
        return []
    rendered = {one.id: one for one in held if one.step == report_block.RENDER}
    unmet = []
    for one in block.findings:
        was = rendered.get(one.id)
        if was is not None and one.state != was.state:
            unmet.append(Unmet(
                f"the finding {was.key} was raised by a report of {report_block.RENDER} "
                f"and is {was.state} on record, and the report of the build lists it "
                f"{one.state}: only a report that read the pictures sets a render "
                "finding's state",
                f'list {one.id} as "{was.state}"; a {report_block.RENDER} report, or '
                "the lead's mark of a minor or a note, sets its state"))
    return unmet


def _before_unmet(state: states.State, build: builds.Build,
                  block: report_block.ReportBlock, held, *, name: str) -> list[Unmet]:
    """What refuses a render report's finding marked `before = true`, or one set
    `no-action` that the report that raised it marked so: `before = true` holds only
    where `base` is the base picture the compare of the set at the report's head gives
    for the key of the finding's own `picture` (`render_step.base_problem`), or, for a
    finding raised marked `before` and not marked so again, where a run that took a set
    of its page at the build's base, as a run of its own or as its base half
    (`render_step.is_base_set`), is recorded since it was raised; and a finding set
    `no-action` so needs a `[[wait]]` of the report whose text names its id."""
    raised = {one.id: one.raised for one in held}
    raised_before = _raised_before(state, build, raised)
    pictured = _raised_before(state, build, raised, pictured=True)
    ran = render_step.runs(state, build)
    unmet = []
    for one in block.findings:
        if not (one.before or (one.id in raised_before
                               and one.state == report_block.NO_ACTION)):
            continue
        key = f"{build.stage}.{one.id}"
        marked = ("is marked before = true" if one.before
                  else "was raised marked before = true")
        if one.before:
            problem = render_step.base_problem(state, build, head=block.head,
                                               page=one.page, picture=one.picture,
                                               base=one.base)
            if problem is not None:
                unmet.append(Unmet(
                    f"the render finding {key} is marked before = true, and {problem}: "
                    "a fault is old only where the base picture of the same key shows "
                    "it, never taken on a guess",
                    f"give picture = the file of its picture and base = the base file "
                    f"{render_step.COMPARE_FILE} gives for it, or take before out: the "
                    "fault is the build's own"))
        else:
            since = raised.get(one.id)
            if since is None or not any(event["n"] > since
                                        and render_step.is_base_set(event, one.page)
                                        for event in ran):
                unmet.append(Unmet(
                    f'the render finding {key} {marked} and set "{report_block.NO_ACTION}", '
                    "and no set of its page shot at the build's base is recorded since it "
                    "was raised: that the page had the defect is shown by a picture of the "
                    "base, never taken on a guess",
                    _before_way(name, build.stage, pictured=one.id in pictured)))
        if one.state == report_block.NO_ACTION and not any(
                _names(wait.text, one.id) for wait in block.waits):
            unmet.append(Unmet(
                f"the render finding {key} {marked} and set "
                f'"{report_block.NO_ACTION}", and no [[wait]] of the report names '
                f"{one.id}: the defect the page already had waits on the operator as "
                "a waiting item",
                f"add a [[wait]] whose text names the page, the defect and {one.id}"))
    return unmet


def _raised_before(state: states.State, build: builds.Build,
                   raised: dict[str, int], *, pictured: bool = False) -> frozenset[str]:
    """The ids among `raised` (each finding's id and the line of the report that raised
    it) whose raising report marked them `before = true`, as its verdict event keeps
    them; with `pictured`, only those it marked so with their `picture`."""
    by_line = {one.n: one for one in findings.verdicts_of(state, build)}
    found = set()
    for id_, n in raised.items():
        verdict = by_line.get(n)
        if verdict is not None and any(
                entry.get("id") == id_ and entry.get("before") is True
                and (not pictured or entry.get("picture"))
                for entry in verdict.findings):
            found.add(id_)
    return frozenset(found)


def _before_way(name: str, stage: str, *, pictured: bool) -> str:
    """The way past the refusal of a finding raised marked `before` and set `no-action`
    unmarked, with no base set of its page since: one raised with its picture is marked
    again with the picture and base of the compare of the set at the report's head (a
    run of the verb shoots nothing while that set serves the tip); one an older report
    raised with no picture is shot again by the verb, whose base half then shows the
    page, since the set that serves the tip has no compare."""
    if pictured:
        return (f"leave it open, or list it again with before = true, its picture and the "
                f"base file {render_step.COMPARE_FILE} of the set at the report's head "
                "gives for it")
    return (f"leave it open; or run moxi rounds render {name} {stage}, which shoots its "
            "page at the tip and at the base, and list it again once the run is recorded")


def _names(text: str, id_: str) -> bool:
    """Whether `text` names the id `id_` as a word of its own, alone or after its stage
    and a dot, and not as the start of a longer number."""
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(id_)}(?![0-9])", text) is not None


def _traced(state: states.State, block: report_block.ReportBlock, *,
            name: str) -> Unmet | None:
    """What the check of the trace rows of the version a design report read refuses
    of it: every report where the check did not run on that version, a publishable
    one where it fails. None where it refuses nothing."""
    version = versions.find(state, block.design)
    found = tracing.outcome(version)
    fold = f"moxi rounds fold {name}"
    if found == tracing.NOT_RUN:
        return Unmet(f"{tracing.said(version)}; no report of v{version.n} is recorded, "
                     "since a check that did not run found nothing on the design",
                     f"freeze the design again and verify the new version: {fold}")
    if found == tracing.FAILS and block.verdict == report_block.PUBLISHABLE:
        return Unmet(f"{tracing.said(version)}: a publishable report of a design is "
                     "recorded only on a version that passes the check; a fold-first "
                     "one is recorded",
                     f"give {versions.DESIGN_FILE} the rows, then {fold}")
    return None


def lists(block: report_block.ReportBlock) -> dict[str, list[dict]]:
    """The findings, waiting items, decisions, switches and looks of a report's block as
    its verdict's event holds them, each list its kind carries; a design or build
    report's findings even when it has none, and its waiting items, decisions, switches
    and looks only when it lists some."""
    said: dict[str, list[dict]] = {}
    if block.kind != report_block.MAJORS:
        said["findings"] = [_finding(one) for one in block.findings]
    if block.waits:
        said["waits"] = [{"id": one.id, "text": one.text} for one in block.waits]
    if block.decisions:
        said["decisions"] = [_decision(one) for one in block.decisions]
    if block.switch_rows:
        said["switches"] = [{"id": one.id, "key": one.key or "", "what": one.what or "",
                             "how": one.how, "needs": one.needs,
                             **({} if one.pick is None else {"pick": one.pick})}
                            for one in block.switch_rows]
    if block.looks:
        said["looks"] = [{"page": one.page, "saw": one.saw} for one in block.looks]
    return said


def _finding(one: report_block.Finding) -> dict:
    """A finding of a report's block as its verdict's event holds it: a render
    report's with its `page`, its `picture` and `base` where it names them, and
    `before` when it is true; an open one of a build or
    step report with where it `goes`."""
    entry: dict[str, object] = {"id": one.id, "severity": one.severity,
                                "state": one.state, "text": one.text}
    if one.goes is not None:
        entry["goes"] = one.goes
    if one.page is not None:
        entry["page"] = one.page
    if one.picture is not None:
        entry["picture"] = one.picture
    if one.before:
        entry["before"] = True
    if one.base is not None:
        entry["base"] = one.base
    if one.missed is not None:
        entry["missed"] = one.missed
    return entry


def _decision(one: report_block.Decision) -> dict:
    """A decision of a report's block as its verdict's event holds it."""
    entry = {"id": one.id, "weight": one.weight, "forecloses": one.forecloses,
             "text": one.text}
    if one.stage is not None:
        entry["stage"] = one.stage
    return entry


def _decisions_unmet(state: states.State,
                     declared: list[tuple[str, report_block.Decision]]) -> list[Unmet]:
    """What refuses the decisions a report declares, each with its stage: one on record
    listed with another sentence or lighter, and a new one under an id an earlier
    report of its stage used."""
    unmet = []
    for stage, one in declared:
        key = f"{stage}.{one.id}"
        held = decisions.find(state, key)
        if held is not None and held.text != one.text:
            # An id names one decision: the operator rules the sentence on record, so a
            # new sentence under the same id would be ruled as the old one.
            unmet.append(Unmet(
                f"the decision {key} is on record as {held.text!r}, from {held.origin}, "
                f"and the report lists {one.id} as {one.text!r}: an id names one "
                "decision, and a new decision takes a new id",
                f"list {one.id} with the sentence on record, or give the new decision "
                "an id no report of the stage used"))
        elif held is not None:
            lighter = decisions.lighter(one.weight, forecloses=one.forecloses, than=held)
            if lighter:
                unmet.append(Unmet(
                    f"the decision {key} is on record as {held.weight}"
                    f"{', foreclosing' if held.forecloses else ''}, and the report "
                    f"lists it lighter: {' and '.join(lighter)}. A report can't "
                    "remove or lower a decision",
                    f"list {one.id} with weight {held.weight!r} and forecloses "
                    f"{str(held.forecloses).lower()}, or heavier, or leave it out: "
                    "it stays on record either way"))
        elif one.id in findings.taken(state, stage):
            unmet.append(Unmet(
                f"the decision {one.id} is new to {stage}, and an earlier report of "
                f"{stage} used the id {one.id}: an old id never names a new decision",
                "give it an id no report of the stage used"))
    return unmet


def _of_majors(state: states.State, block: report_block.ReportBlock, *, name: str,
               report: str) -> dict:
    """The fields of the verdict on a majors report: the decisions no build report
    carries, of the builds it names. Refused with every unmet rule when it can't be
    recorded."""
    shown = f"moxi rounds show {name}"
    unmet = []
    builders = {}
    from . import step_workers

    for stage in block.stages:
        build = builds.current(state, stage)
        if build is None:
            unmet.append(Unmet(f"{stage} of {name} was never commissioned, so it has "
                               "no build whose decisions the report could declare",
                               shown))
            continue
        for one in builds.builds(state):
            if one.stage == stage:
                builders[step_workers.build_worker(state, one).builder] = stage
    if block.by in builders:
        unmet.append(Unmet(
            f"the report is by {block.by}, who built {builders[block.by]}: a majors "
            "report is written by a checker who built none of the stages it names",
            f"have a checker who built none of {', '.join(block.stages)} write it"))
    unmet += _decisions_unmet(state, [(one.stage, one) for one in block.decisions])
    unmet += _again(state, block, shown)
    if unmet:
        raise Refused(unmet)
    return {"kind": block.kind, "model": block.model, "by": block.by,
            "report": report, "sha256": block.sha256, "stages": list(block.stages),
            "decisions": [_decision(one) for one in block.decisions]}


def _of_retro(state: states.State, block: report_block.ReportBlock, *, name: str,
              settings, report: str) -> dict:
    """The fields of the verdict on a retro report: who wrote it, with which model,
    and the report's path and hash. Refused in a flow with no retro step, and for a
    report recorded already."""
    shown = f"moxi rounds show {name}"
    unmet = []
    if not stepping.has_step(state, report_block.RETRO):
        flow = stepping.current(state).name
        unmet.append(Unmet(
            f"the flow {flow} of {name} has no {report_block.RETRO} step, so no "
            "retrospective is recorded on it: the round gets its numbers only; a flow "
            "that has one is the lead's to move it to",
            f"moxi rounds mark {name} --flow NAME"))
    unmet += done_when.retro_unmet(state, block, name=name)
    unmet += _again(state, block, shown)
    if unmet:
        raise Refused(unmet)
    fields: dict[str, object] = {"kind": block.kind, "model": block.model,
                                 "by": block.by, "report": report,
                                 "sha256": block.sha256,
                                 **done_when.fields(state, block, None, None)}
    # One pass writes a retrospective, so it is held to the step's own tier.
    noted = model_tiers.flags(settings["models"], state.steps, report_block.RETRO,
                              pass_=report_block.FULL, model=block.model)
    if noted:
        fields["flags"] = noted
    return fields


def _fenced(block: report_block.ReportBlock) -> dict[str, list[str]]:
    """Of the block's switch rows that say `needs = "lead"`, each key the core keeps
    for the operator, with the timers it switches (`switches.is_fenced`)."""
    fenced = {}
    for row in block.switch_rows:
        if row.needs != switches.LEAD or row.key is None:
            continue
        module, _colon, key = row.key.partition(":")
        timers = switches.CORE.timers(module, key)
        if timers:
            fenced[row.key] = list(timers)
    return fenced


def _passes_a_design(report: Path | str) -> bool:
    """Whether the report reads as a design's verdict that finds it publishable, the
    one kind of verdict that takes stages out of the plan. A report that can't be read
    is left to the verb's own refusal."""
    try:
        block = report_block.read(Path(report))
    except (BadBlock, OSError, ValueError):
        return False
    return (block.kind == report_block.DESIGN
            and block.verdict == report_block.PUBLISHABLE)


def record(name: str, report: Path | str, *, by: str, settings=None,
           wait_s: float = write.WAIT_S, at: str | None = None) -> Recorded:
    """Record a report's verdict under the quiet gate (see `_record_gated`).

    Captures the install's record at start, announces before recording, and on a
    live pending or a changed record removes its ticket, waits for the update to
    clear and starts again fresh (`quiet.restart`: `exec` on POSIX, a child on
    Windows, whose code this raises as `quiet.Restarted`). A verdict started
    nested under a live ticket (`quiet.TICKET_ENV`) writes no ticket and does
    not wait."""
    start_stamp = quiet.record_stamp()
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    full_name = f"{home.project}/{slug}"
    try:
        ticket = quiet.enter("verdict", start_stamp, round_name=full_name)
    except quiet.Blocked:
        quiet.wait_clear()
        raise quiet.Restarted(quiet.restart()) from None
    try:
        with quiet.passing(ticket):
            return _record_gated(name, report, by=by, settings=settings,
                                 wait_s=wait_s, at=at)
    finally:
        if ticket is not None:
            quiet.remove(ticket.path)


def _record_gated(name: str, report: Path | str, *, by: str, settings=None,
                  wait_s: float = write.WAIT_S, at: str | None = None) -> Recorded:
    """Record the verdict of the report file `report` on the round `name`,
    `<project>/<slug>`.

    - `by`: who records it, the event's actor.
    - `settings`: rounds' settings as `settings.load()` gives them, read now when left
      out.
    - `wait_s`: how long to wait for the round's lock; `at`: the event's time.

    Raises `BadName` for a name that can't be used, `UnknownProject`, `NoFolder` or
    `NoRound` for a round that can't be found, `BadBlock` when the report's block
    can't be read or names a version of the design that was never frozen, and
    `Refused` when the round has ended, the round's flow has no step that verifies
    its design (a design report) or no retro step (a retro report), the report is
    the round's `round-note.md` or `retro.md`, which rounds writes over, a report with
    these bytes was recorded already, or a report of a build breaks a rule above. A
    refusal
    leaves the log as it was.
    """
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    round_dir = home.round_dir(slug)
    report = Path(report)
    shown = f"moxi rounds show {name}"

    def read(where) -> _Read:
        try:
            block = report_block.read(report)
        except BadBlock as exc:
            return _Read(error=exc)
        return _Read(block=block, fenced=_fenced(block))

    launch = acts.launch_id()

    def recorded(view, result):
        entry = _recorded(view, result)
        if launch is not None:
            entry = replace(entry, fields={**entry.fields, "launch": launch})
        return entry

    def _recorded(view, result):
        if view.facts.error is not None:
            raise view.facts.error
        generated = _generated_unmet(report, round_dir)
        if generated is not None:
            raise Refused([generated])
        block = view.facts.block
        state = view.state
        if block.kind in (report_block.BUILD, report_block.STEP):
            return write.Entry("verdict.recorded", _of_build(
                state, block, name=name, settings=settings,
                report=path(report, round_dir), fenced=view.facts.fenced))
        if block.kind == report_block.MAJORS:
            return write.Entry("verdict.recorded", _of_majors(
                state, block, name=name, report=path(report, round_dir)))
        if block.kind == report_block.RETRO:
            return write.Entry("verdict.recorded", _of_retro(
                state, block, name=name, settings=settings,
                report=path(report, round_dir)))
        unmet = []
        if not stepping.has_step(state, VERIFIES):
            flow = stepping.current(state).name
            unmet.append(Unmet(
                f"the flow {flow} of {name} has no {VERIFIES} step, so no pass "
                "verifies its design; a flow that has one is the lead's to move it to",
                f"moxi rounds mark {name} --flow NAME"))
        if versions.find(state, block.design) is None:
            have = versions.current(state)
            frozen = ("no version of the design was frozen" if have is None else
                      f"the versions frozen are 1 to {have.n}" if have.n > 1 else
                      "the one version frozen is 1")
            raise BadBlock(block.file, report_block.WHAT, [Problem(
                block.line_of("design"),
                f"the report read version {block.design} of the design of {name}, "
                f"which was never frozen: {frozen}",
                "give design the number of the frozen version the pass read")])
        unmet += _again(state, block, shown)
        traced = _traced(state, block, name=name)
        if traced is not None:
            unmet.append(traced)
        unmet += exists.report_unmet(state, block, name=name)
        if unmet:
            raise Refused(unmet)
        fields: dict[str, object] = {
            "kind": block.kind, "pass": block.pass_, "verdict": block.verdict,
            "design": block.design, "model": block.model, "by": block.by,
            "report": path(report, round_dir), "sha256": block.sha256,
            **lists(block)}
        if block.exists is not None:
            fields[exists.KEY] = block.exists
        if block.verdict == report_block.PUBLISHABLE:
            applied, left = applies(state, block.design, name=name)
            fields["applied"] = [_entry(one) for one in applied]
            fields["not_applied"] = [{**_entry(one), "why": why} for one, why in left]
        noted = brake.flags(state, block.pass_) + model_tiers.flags(
            settings["models"], state.steps, VERIFIES, pass_=block.pass_,
            model=block.model)
        if noted:
            fields["flags"] = noted
        return write.Entry("verdict.recorded", fields)

    if _passes_a_design(report):
        # A design's verdict may take a stage out of the plan and so leave the round
        # ready: the project's first use of finished lines is taken first, so the round
        # is not filed with those that were ready before it.
        from . import finished
        finished.first_use_by_act(home, slug, by=by, wait_s=wait_s)
    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a report's verdict")],
            event=recorded, facts=read, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    after = states.fold(written.round_events)
    one = after.verdicts[-1]
    held, finish, opened, hows, set_said = (), (), (), (), None
    if one.kind in (report_block.BUILD, report_block.STEP):
        build = builds.current(after, one.stage)
        if build is not None:
            set_said = render_step.mark_said(after, build, one)
        held = findings.of_stage(after, one.stage)
        finish = finish_waits(after, one.stage, name=name, settings=settings)
        opened = tuple(wait for wait in waits.of_round(after) if wait.raised == one.n)
        hows = switches.hows_changed(after, one.n)
    declared = tuple(decision for decision in decisions.of_round(after)
                     if decision.key in {f"{stage}.{entry['id']}" for stage, entry in
                                         decisions.listed(written.events[0])})
    why = decisions.why_not(after, str(own.round_setting(settings, home.project,
                                                         "ratify")))
    open_as = {decision.key: decisions.open_line(name, decision.key,
                                                 weight=decision.weight,
                                                 why=why[decision.key], ended=False)
               for decision in declared if decision.key in why}
    return Recorded(name=name, verdict=one, standing=versions.standing(after),
                    event=written.events[0], failed=written.failed, findings=held,
                    waits=finish, opened=opened, decisions=declared, open_as=open_as,
                    hows=hows, set_said=set_said)


def finish_waits(state: states.State, stage: str, *, name: str,
                 settings) -> tuple[str, ...]:
    """What the finish of `stage` still waits for, a line each: every gate of
    `finish_gates` that does not hold at the build's tip, with its number, or what
    kept the build from being read. Empty once every gate holds. Reads git, running
    the trial merge a build's drift asks for as finish would (`checking.seen_of` with
    `run_trial`)."""
    from . import steps

    seen = checking.seen_of(state, name, settings=settings, run_trial=True)
    found = steps.one(state, findings.FINISH, stage, name=name, seen=seen)
    if found is None or found.settled:
        return ()
    if not found.gates:
        return tuple(one.reason for one in found.waits)
    return tuple(f"gate {number}, {finish_gates.GATES[number]}: {one.reason}"
                 for number, one in zip(found.gates, found.waits))


__all__ = ["VERIFIES", "Recorded", "applies", "finish_waits", "lists", "path", "record"]
