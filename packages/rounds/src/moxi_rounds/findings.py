"""The findings of a build: what the reports of its verification found, and the state
each is in now.

A finding is a record of one build, keyed `B<n>.L<n>` outside the report that raised it:
its severity, its state, its text, and the step whose report raised it (`verify-build`
for a report of the build). `of_build(state, build)` gives each finding of a build in the
order raised, as the reports recorded for it leave it.

**The newest report decides.** A report of a build lists every finding the build holds as
open, in some state, so a report can't drop one by leaving it out. The newest report that
lists a finding sets its state, its severity and its text. So a finding is `fixed` because
a report that may speak for it said so, not because of where it sits on a page.

- `open`: not fixed at the head the report read.
- `fixed`: fixed.
- `no-action`: the checker judged it needs none.

**Where an open finding goes** is set the same way: the newest report that lists it
gives its `goes` (`report_block.GOES`). An open finding whose record has none, as a
report recorded before the key was asked for has, goes to the lead (`report_block.LEAD`);
a finding that is not open goes nowhere.

**The lead's mark.** The lead may mark a `minor` or `note` finding fixed without a
re-check, naming every commit of the fix (`fixes.fix`). A mark sets the finding's state
as a report would, and the newest of the reports and marks that speak of a finding
decides. The commits a mark names are the build's lead-marked commits.

**When verification counts at a tip** (`why_not_counted`). The build's verification
counts at tip `T` when its newest build verdict is `publishable`, read at head `V`, and
every commit in `V..T` is named by a lead's mark of the build or is part of a merge of
the target into the branch that the drift rule accepts (`drift`). Otherwise a re-check
at `T` is owed. The commits half is `since_uncovered`, which a lead's done-when answer
reads the same way.

**A build's own.** A build is one commission and the records written for its stage while
it was open. A stage commissioned again after a drop is a new build, and the dropped
build's findings are not its findings. Their ids stay taken all the same: a new finding,
waiting item or decision takes an id no earlier report of the stage used (`taken`), so an
old id never names a new thing.

Nothing here reads a file, the config or git.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from . import builds, report_block
from . import state as states

#: The step a report of a build is for, and the step its open findings hold.
VERIFY_BUILD = "verify-build"
FINISH = "finish"

#: Where an open finding the checker left for later goes.
LATER = report_block.LATER

#: The event of the lead's mark of a finding.
MARKED = "finding.marked"

#: The lists of a report's event whose ids are taken for the stage.
_LISTS = ("findings", "waits", "decisions")


@dataclass(frozen=True)
class Finding:
    """One finding of a build as the reports leave it: its `stage` and `id`, the
    `severity`, `state` and `text` the newest report listing it gave, the `step` whose
    report raised it, and `raised` and `set_by`, the lines of the report that raised it
    and of the newest that listed it. `goes` is where an open finding goes, as the
    newest report that listed it said, `report_block.LEAD` where it said nothing; None
    for a finding that is not open."""

    stage: str
    id: str
    severity: str
    state: str
    text: str
    step: str
    raised: int
    set_by: int
    goes: str | None = None

    @property
    def key(self) -> str:
        """Its id outside the report: `B<n>.L<n>`."""
        return f"{self.stage}.{self.id}"

    @property
    def open(self) -> bool:
        return self.state == report_block.OPEN

    def data(self) -> dict:
        return {"id": self.key, "severity": self.severity, "state": self.state,
                "text": self.text, "step": self.step, "raised": self.raised,
                "set_by": self.set_by, "goes": self.goes}


def within(state: states.State, build: builds.Build, n: int | None) -> bool:
    """Whether the line `n` was written while `build` was its stage's build: after its
    commission and before its stage's next one."""
    ends = [one.n for one in builds.builds(state)
            if one.stage == build.stage and one.n > build.n]
    until = min(ends, default=None)
    return n is not None and n > build.n and (until is None or n < until)


def verdicts_of(state: states.State, build: builds.Build) -> tuple[states.Verdict, ...]:
    """The verdicts recorded for `build`, oldest first: those of its stage after its
    commission and before its stage's next one."""
    return tuple(one for one in state.verdicts
                 if one.stage == build.stage and within(state, build, one.n))


def marks_of(state: states.State, build: builds.Build) -> tuple[dict, ...]:
    """The lead's marks of findings of `build`, oldest first, as their events hold
    them."""
    prefix = f"{build.stage}."
    return tuple(event for event in state.history
                 if event.get("type") == MARKED and within(state, build, event.get("n"))
                 and str(event.get("id") or "").startswith(prefix))


def step_of(verdict: states.Verdict) -> str:
    """The step a report of a build is for: `verify-build` for a report of the build
    itself, the step's name for a report of a step of the user's own."""
    if verdict.kind == report_block.BUILD:
        return VERIFY_BUILD
    return str(verdict.step if verdict.kind == report_block.STEP else verdict.kind)


def of_build(state: states.State, build: builds.Build, *,
             before: int | None = None) -> tuple[Finding, ...]:
    """Each finding of `build`, in the order raised, as its newest listing or the
    lead's newest mark left it; with `before`, as the log left them at that line, from
    the reports and marks written above it."""
    found: dict[str, Finding] = {}
    marks = {event["n"]: event for event in marks_of(state, build)
             if before is None or event["n"] < before}
    said = sorted([(one.n, one) for one in verdicts_of(state, build)
                   if before is None or (one.n is not None and one.n < before)]
                  + list(marks.items()), key=lambda pair: pair[0])
    for n, what in said:
        if n in marks:
            id_ = str(what["id"]).split(".", 1)[1]
            was = found.get(id_)
            if was is not None:
                marked = str(what.get("state"))
                found[id_] = replace(was, state=marked, set_by=n, goes=(
                    was.goes if marked == report_block.OPEN else None))
            continue
        for one in what.findings:
            id_ = one.get("id")
            if not isinstance(id_, str):
                continue
            was = found.get(id_)
            found[id_] = Finding(
                stage=build.stage, id=id_, severity=str(one.get("severity")),
                state=str(one.get("state")), text=str(one.get("text")),
                step=step_of(what) if was is None else was.step,
                raised=what.n if was is None else was.raised, set_by=what.n,
                goes=_goes(one))
    return tuple(found.values())


def _goes(listed: dict) -> str | None:
    """Where a finding as a verdict's event lists it goes: its `goes` while it is open,
    the lead's where the event gives none; None once it is not open."""
    if listed.get("state") != report_block.OPEN:
        return None
    goes = listed.get("goes")
    return goes if isinstance(goes, str) and goes else report_block.LEAD


def marked_commits(state: states.State, build: builds.Build) -> frozenset[str]:
    """Every commit a lead's mark of a finding of `build` named."""
    return frozenset(one for event in marks_of(state, build)
                     for one in (event.get("commits") or ()) if isinstance(one, str))


def since_uncovered(state: states.State, build: builds.Build, *, tip: str | None,
                    head: str | None, since: tuple[str, ...] | None,
                    covered: Iterable[str] = (),
                    whose: str = "the verdict",
                    owed: str = "a re-check") -> str | None:
    """Why the commits from `head` to `tip` are not covered, or None when they are.

    They are covered when every one of `since` (as git gave them, from `head` to `tip`)
    is a commit a lead's mark of `build` named or one of `covered`, the commits a merge
    of the target into the branch brought that the drift rule accepts. `whose` names
    what was given at `head`, and `owed` what the tip needs in its place. `since` None
    means git could not give them. A lead's done-when answer counts by this same
    reading."""
    if tip is None:
        return f"{build.stage} has no tip to read"
    if since is None:
        return (f"the commits from {str(head)[:7]} to {tip[:7]} can't be read "
                f"from git: {owed} at the tip is owed")
    known = marked_commits(state, build) | frozenset(covered)
    left = [one for one in since if one not in known]
    if not left:
        return None
    return (f"{len(left)} commit{'' if len(left) == 1 else 's'} since {whose} at "
            f"{str(head)[:7]} {'is' if len(left) == 1 else 'are'} neither named by "
            f"a lead's mark nor a merge of the target the drift rule accepts: {owed} "
            f"at {tip[:7]} is owed, reading {head}..{tip}")


def why_not_counted(state: states.State, build: builds.Build, *, tip: str | None,
                    since: tuple[str, ...] | None, covered: Iterable[str] = (),
                    step: str = VERIFY_BUILD) -> str | None:
    """Why the verification of `build` does not count at `tip`, or None when it does;
    with `step` a report step of the user's own, why that step is not done there.

    It counts when the newest verdict on a report of `step` for the build is
    `publishable` and every commit from the head it read to `tip` is covered
    (`since_uncovered`). Each step is read on its own reports only."""
    listed = [one for one in verdicts_of(state, build) if step_of(one) == step]
    of = build.stage if step == VERIFY_BUILD else f"the step {step} of {build.stage}"
    if not listed:
        return f"no report of {of} is recorded"
    newest = listed[-1]
    if newest.verdict != report_block.PUBLISHABLE:
        return (f"the newest report of {of}, at {str(newest.head)[:7]}, is "
                f"{newest.verdict}: a re-check is owed")
    return since_uncovered(state, build, tip=tip, head=newest.head, since=since,
                           covered=covered)


def of_stage(state: states.State, stage: str) -> tuple[Finding, ...]:
    """Each finding of the stage's last build; none when it was never commissioned."""
    build = builds.current(state, stage)
    return () if build is None else of_build(state, build)


def taken(state: states.State, stage: str) -> frozenset[str]:
    """Every finding, waiting item and decision id a report of any build of `stage`
    used, a dropped build's included, and the id of a wait the lead's done-when answer
    recorded."""
    used = set()
    for event in states.with_rereads(state):
        if event.get("type") == "done_when.answered" and event.get("stage") == stage:
            wait = event.get("wait")
            if isinstance(wait, str):
                used.add(wait)
            continue
        if event.get("type") != "verdict.recorded":
            continue
        for name in _LISTS:
            listed = event.get(name)
            # A majors report covers several stages, and gives each decision its own.
            used.update(one["id"] for one in (listed if isinstance(listed, list) else ())
                        if isinstance(one, dict) and isinstance(one.get("id"), str)
                        and (one.get("stage") or event.get("stage")) == stage)
    return frozenset(used)


__all__ = ["VERIFY_BUILD", "FINISH", "LATER", "MARKED", "Finding", "within", "verdicts_of",
           "marks_of", "step_of", "of_build", "of_stage", "marked_commits",
           "since_uncovered", "why_not_counted", "taken"]
