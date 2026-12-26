"""The commission block: what a builder reads first, and what the lead is told beside it.

`block(...)` gives the block of one build as `commission` made it, read from the round
and its project's log as they stood under the commission's lock. It holds only what the
builder needs: the round, stage and flow; the repo, branch, base and target; for a
build commissioned with a kind, its level, kind and rank in one line, and at a level that
never runs, how it is released, and for a build the self-start commissioned, where its kind
came from and what was passed over, in `start_kinds.words` (`_level_lines`, read from the
event by `level_of`); the two folders, the scratch folder said to be for logs and probes only; each private file
copied into the worktree, with what an edit of it does and how to let it go; the
commands the builder runs, `claim` first so the build records who works on it,
`moxi rounds merge-target` among them in a repo with `generated_files`, with a line
saying when, and `moxi rounds precheck` among them where the pre-check's gate applies
to the build (`_gated`), with a line saying it runs before the check; the one way a
question reaches the operator (through the lead); the switch verb, for a setting the
build adds that is off by default (`_switch_line`); who finishes and what must be true
first; for a stage that names `systems`, each target system with the test machine the
fix is proved on and the lead's push of the tip's proof ref before finish
(`_systems_line`); the stage's done-when line, with its `done_run` where it names one
(`_done_when_line`); what the build step reads; the rulings
the build follows, each with the operator's words kept with it and the question or
decision it answers; the stage's slices; the operator's skips that reach it; the round's
checklist marks and the skills they name, with the items of a repo the round could not
weigh (`checklist.told`); and the brief lines, `defaults.brief`'s for every build, then
the repo's own `brief` lines.

**The rulings a build follows** are the ones `tracing.given` gives for the stage, each
as it stands now. In a flow with a design step they are exactly the ones its rows cite
for the stage: a cited ruling that was replaced is given as the one in its place,
marked with the id the row cites, and one that was taken back is left out. A cited
ruling of another round is read in that round's log, given under its full id, with
the operator's words and what it answers read there. With no
design step, or a skipped one, they are the round's own rulings that say what is built and name every stage or this
one. Nothing else from the register is in the block.

**The target systems line** names, for each system, the first test machine of that
system the machines record holds and reaches over ssh, read as the block is printed
(`settings.target_machine`); with machines not installed, its record unreadable or no
such machine, the line leaves the machine out. It ends with the lead's push of the
checked tip, before finish, to its proof ref: the repo's `ci.full_ref` prefix, then
`<B12>-<branch>`, `<B12>` the first 12 hex digits of the tip's merge-base with the
target (`system_check.proof_ref`), and says that `moxi rounds check` prints the
commands; a repo whose `ci` names no `full_ref`, or that declares no `ci`, gets no push
clause.

**What the lead is told** after the block, by the same call that commissioned the
build, is each standing ruling that stands, names the stage's repo in its scope and is
cited by no row, for the lead to check. It is not a gate.

**What changed since the block.** `changed(...)` gives, for a stage with an open build,
each ruling recorded after the block was printed that is among the rulings the build
follows (`tracing.follows`, the same definition the block reads), one that replaces
such a ruling, and one that takes such a ruling back, each with the operator's words
kept with it and what it answers: in the round's log, the register, and the log of
each other round a row cites. `next` prints them with the stage, so a correction reaches a build already commissioned. With a design step, a
ruling no row cites is told once a version's row cites it.
"""

from __future__ import annotations

import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from . import (answering, builds, checklist, corrections, flows, places, rebuilding,
               render_step, ruling, skips, stages, start_kinds, tracing)
from . import settings as own
from . import state as states

#: The steps the block speaks of.
BUILD = "build"
CHECK = "check"
VERIFY_BUILD = "verify-build"
FINISH = "finish"

#: The verb that runs and records a part of a build's pre-check.
PRECHECK = "moxi rounds precheck"

#: Who runs a builder's commands, as a flow's step entries name the role.
BUILDER = "builder"

_NUMBERS = {1: "one", 2: "two", 3: "three", 4: "four"}
_STANDING = "S"


@dataclass(frozen=True)
class Block:
    """A build's commission block: its `lines`, the rulings it `gives`, and the
    standing rulings in the repo's scope no row cites (`uncited`)."""

    lines: tuple[str, ...]
    gives: tuple[tracing.Given, ...]
    uncited: tuple[states.Ruling, ...]

    def lead_lines(self) -> list[str]:
        """What is printed to the lead after the block."""
        return [f"not cited, check: {one.id} {_text(one)}" for one in self.uncited]


def _text(one: states.Ruling) -> str:
    return one.text if one.text is not None else (one.rules or "")


def _entry(state: states.State, step: str) -> Mapping:
    return next((one for one in state.steps if one.get("step") == step), None) or {}


def _reads(entry: Mapping) -> list[str]:
    reads = entry.get("reads") or ()
    return [str(line) for line in ([reads] if isinstance(reads, str) else reads)]


def _merge_target_does(settings, repo: str) -> str:
    """What `merge-target` does in the project `repo` beyond git's merge."""
    does = []
    if own.generated_files(settings, repo) is not None:
        does.append("rebuilds the generated files a merge leaves conflicted")
    if own.settled_files(settings, repo) is not None:
        does.append("runs the repo's own commands over the files it settles in a merge")
    return " and ".join(does)


def _commands(state: states.State, settings, repo: str, *, gated: bool) -> list[str]:
    """The commands a builder runs, from the worktree: `claim` first and `next` always,
    `precheck` where the pre-check's gate applies to the build (`gated`), `check` where
    the repo declares one, `merge-target` where it has one (`settings.has_merge_target`), and
    `finish` where the flow's finish is the builder's."""
    said = ["moxi rounds claim (first)", "moxi rounds next"]
    if gated:
        said.append(PRECHECK)
    if own.build_setting(settings, repo, "check") is not None:
        said.append("moxi rounds check")
    if own.has_merge_target(settings, repo):
        said.append(rebuilding.MERGE_TARGET)
    if _entry(state, FINISH).get("by") == BUILDER:
        said.append("moxi rounds finish")
    return said


def _gated(settings, repo: str, base: str) -> bool:
    """Whether the pre-check's gate applies to a build of `repo` cut from `base`: the
    repo's check table names `precheck`, its builds are not checked by CI or in a cloud
    session (`checking.checked_elsewhere`), and the base holds the commit its `precheck_from` names, where
    it names one. A repo or a commit git can't read counts as gated: the check then
    says why it refuses."""
    from . import checking, folders, prechecking
    from .errors import RoundsError
    from .gitreads import Git

    table = own.build_setting(settings, repo, "check")
    if (not isinstance(table, Mapping) or not isinstance(table.get("precheck"), str)
            or checking.checked_elsewhere(settings, repo)):
        return False
    since = table.get("precheck_from")
    if since is None:
        return True
    try:
        _key, root = folders.root(repo)
        return prechecking.applies(Git(root), since, base)
    except RoundsError:
        return True


def _finish_line(state: states.State, settings, *, repo: str, stage: str,
                 target: str) -> list[str]:
    """Who finishes and what must be true first, as two facts."""
    did, merged = [], False
    for action in own.build_setting(settings, repo, "finish"):
        kind = action.get("do")
        if kind == "merge":
            merged = True
            did.append(f"merge into {target}")
        elif kind == "push":
            did.append(f"push {target if merged else 'the branch'} to "
                       f"{action.get('remote')}")
        else:
            did.append(f"run {action.get('id')}")
    who = _entry(state, FINISH).get("by")
    first = []
    verifies = (flows.has(state.steps, VERIFY_BUILD)
                and not skips.is_skipped(state, VERIFY_BUILD, stage))
    if verifies:
        checker = _entry(state, VERIFY_BUILD).get("by")
        first.append("its verification is recorded publishable"
                     + ("" if checker is None else f" by the {checker}"))
    if _judged(state, stage):
        first.append("the render step is done at the tip")
    if (own.build_setting(settings, repo, "check") is not None
            and not skips.is_skipped(state, CHECK, stage)):
        first.append("the check passes at the tip")
    head = f"finish: {', then '.join(did) or 'nothing to do'}"
    if who is not None:
        head += f", by {who}"
    head += f", after {' and '.join(first)}." if first else ", once the build has work."
    lines = [head]
    if verifies:
        lines.append("        You do not record a verdict or mark a finding.")
    return lines


def _done_when_line(stage: states.Stage | None) -> list[str]:
    """The stage's done-when line, with the command that answers it where it names
    `done_run`; nothing for a stage with no line."""
    if stage is None or stage.done_when is None:
        return []
    line = f"done when: {stage.done_when}"
    if stage.done_run:
        line += (f"   (moxi rounds check runs {shlex.join(stage.done_run)} once the "
                 "check passes at the tip)")
    return [line]


def _systems_line(stage: states.Stage | None, settings, repo: str,
                  branch: str) -> list[str]:
    """The line for a stage that names `systems`: each system, with the test machine the
    machines record gives it, where it gives one, and, where the repo's `ci` names a
    `full_ref`, the lead's push of the checked tip to its proof ref, that template's
    prefix then `<B12>-<branch>`, before finish; nothing for a stage that names none."""
    from . import ci

    if stage is None or not stage.systems:
        return []
    parts = []
    for system in stage.systems:
        machine = own.target_machine(system)
        where = "" if machine is None else f" on {machine}"
        parts.append(f"{system}: prove the fix{where} with moxi remote run")
    declared = ci.declared(settings, repo)
    if declared is not None and declared.full_ref is not None:
        parts.append(f"before finish your lead pushes your checked tip to "
                     f"{ci.ref_for(declared.full_ref, f'<B12>-{branch}')}, <B12> its "
                     "merge-base's first 12 hex digits; moxi rounds check prints the "
                     "commands")
    return [f"target systems: {'; '.join(parts)}"]


def _judged(state: states.State, stage: str) -> bool:
    """Whether the build of `stage` may owe the render step: the flow has it, the
    operator did not skip it, and the build's commission recorded render settings the
    owed rule is read for."""
    build = builds.current(state, stage)
    return (build is not None and flows.has(state.steps, render_step.RENDER)
            and not skips.is_skipped(state, render_step.RENDER, stage)
            and render_step.out_of_scope(render_step.recorded(state, build)) is None)


def _ruling_lines(one: tracing.Given, held: states.State) -> list[str]:
    """One ruling the build follows: its id, sentence and pointer, then the operator's
    words kept with it and what it answers, read from `held`, the state of the log that
    holds it."""
    named = one.ruling.id if one.replaces is None else (
        f"{one.ruling.id} replaces {one.replaces}")
    pointer = "" if one.ruling.record is None else f" ({one.ruling.record})"
    return [f"  {named}  {_text(one.ruling)}{pointer}",
            *_under(answering.lines(one.ruling.said, answering.of(one.ruling, held),
                                    said_from=one.ruling.said_from))]


def _under(said: Sequence[str]) -> list[str]:
    """Lines printed under a ruling's, indented, a line break in one kept inside it."""
    return [f"      {line}".replace("\n", "\n        ") for line in said]


def _held(one: states.Ruling, state: states.State,
          register: states.State | None) -> states.State | None:
    """The state of the log that holds `one`: the round's for a ruling of its own, the
    register's for a standing one."""
    return register if (one.id or "").startswith(_STANDING) else state


def _slices(stage: states.Stage) -> str:
    parts = []
    for one in stage.slices:
        minutes = one.get("minutes")
        part = f"{one.get('id')} {one.get('what')}".strip()
        parts.append(part if minutes is None else f"{part} ({minutes} min)")
    return "; ".join(parts) or "none"


def _skipped(state: states.State, stage: str) -> str:
    found = [f"{skips.said(one.step, one.stage)} ({one.id})" for one in skips.live(state)
             if one.stage in (None, stage)]
    return "; ".join(found) or "none"


def _uncited(state: states.State, register: states.State, stage: states.Stage,
             gives: Sequence[tracing.Given]) -> tuple[states.Ruling, ...]:
    """The standing rulings that stand, say what is built, name the stage's repo in
    their scope, and are neither cited by a row nor given in a cited one's place."""
    cited = {one["id"] for one in tracing.rows(state)}
    cited |= {one.ruling.id for one in gives}
    return tuple(one for one in corrections.live(register.rulings)
                 if one.kind == ruling.SUBSTANCE and one.id not in cited
                 and any(part.get("repo") == stage.repo for part in one.scope))


def block(state: states.State, register: states.State, *, name: str, stage: str,
          repo: str, branch: str, base: str, target: str, worktree: Path,
          scratch: Path, settings, brought: Sequence[Mapping] = (),
          others: tracing.Rounds | None = None,
          level: Mapping | None = None) -> Block:
    """The commission block of the build of `stage` in the round `name`, read from
    `state`, the round's state, and `register`, its project's, as they stood when the
    build was commissioned, and the other rounds a row cites through `others`. The
    other arguments are the build's, as recorded; `brought` is the event's private
    files copied into the worktree; `level` is what `level_of` reads from the build's
    commission, None for a build with no kind that the self-start did not pass a kind
    over for."""
    planned = stages.find(state, stage)
    gives = tracing.given(state, register, stage, others=others)
    project = name.partition("/")[0]
    commands = _commands(state, settings, repo, gated=_gated(settings, repo, base))
    lines = [
        f"round {name}   stage {stage}   flow {state.flow}",
        f"repo {repo}   branch {branch}   base {base[:7]}   target {target}",
        *_level_lines(level, name=name, stage=stage),
        f"worktree {worktree}",
        f"scratch  {scratch}",
        f"         (logs and probes only: {places.SCRATCH_RULE})",
        *(_brought_line(one) for one in brought),
        f"you run {_NUMBERS.get(len(commands), len(commands))} commands, from the "
        f"worktree: {', '.join(commands)}",
        *([f"{rebuilding.MERGE_TARGET}: to bring {target} into the branch; it "
           f"{_merge_target_does(settings, repo)}"]
          if rebuilding.MERGE_TARGET in commands else []),
        *([f"before moxi rounds check, run {PRECHECK} {name} {stage} until it says "
           "nothing is owed"] if PRECHECK in commands else []),
        "a question for the operator: tell your lead",
        _switch_line(name, stage),
        *_finish_line(state, settings, repo=repo, stage=stage, target=target),
        *_systems_line(planned, settings, repo, branch),
        *_done_when_line(planned),
        f"reads: {'; '.join(_reads(_entry(state, BUILD))) or 'nothing named'}",
        "rulings this build follows:" + ("" if gives else " none"),
        *(line for one in gives
          for line in _ruling_lines(one, one.held if one.held is not None
                                    else _held(one.ruling, state, register))),
        f"slices: {'none' if planned is None else _slices(planned)}",
        f"skipped by the operator: {_skipped(state, stage)}",
        *_checklist_lines(state, settings, project=project, repo=repo),
        *(str(line) for line in own.build_setting(settings, repo, "brief")),
    ]
    uncited = (() if planned is None or planned.repo is None
               else _uncited(state, register, planned, gives))
    return Block(lines=tuple(lines), gives=gives, uncited=uncited)


def level_of(event: Mapping) -> dict | None:
    """What the block says of a build's level, read from its `build.commissioned`: the
    `kind`, `level`, `rank` and `as_set` a commission with a kind recorded, and for one
    of the self-start's the `kind_from` and `passed_over` it recorded, with its
    `builder`; None for a build with neither, whose block is what it was before kinds."""
    said = {}
    if event.get("kind") is not None:
        said = {key: event.get(key) for key in ("kind", "level", "rank", "as_set")}
    for key in ("kind_from", "passed_over"):
        if event.get(key):
            said[key] = event[key]
    if (said.get("kind_from") or said.get("passed_over")) and event.get("builder"):
        said["builder"] = event["builder"]
    return said or None


def _level_lines(level: Mapping | None, *, name: str, stage: str) -> list[str]:
    """The build's level, kind and rank as its commission recorded them, at a level that
    never runs how it is released, and for a build of the self-start's the words of its
    kind (`start_kinds.words`); nothing for a build with no kind and nothing passed
    over. The self-start commissions to the round's lead when no builder was given
    ahead, and a builder never changes its own build's level, so for a build of the
    self-start's the release and the words' mark say who runs them (`start_kinds.mark`)."""
    if level is None:
        return []
    said = []
    builder = level.get("builder")
    if level.get("kind") is not None:
        said.append(f"level: {level.get('level')}, kind {level.get('kind')}, "
                    f"rank {level.get('rank', 0)}")
        if (level.get("as_set") or {}).get("runs") == "never":
            release = (f": moxi rounds mark {name} {stage} --kind KIND --reason TEXT"
                       if builder is None else start_kinds.mark(name, stage, builder=builder))
            said.append("parked: nothing launches and the lander takes nothing of it "
                        f"until a lead releases it{release}")
    words = start_kinds.words(name, stage, kind=level.get("kind"),
                              came_from=level.get("kind_from"),
                              passed_over=level.get("passed_over") or (), builder=builder)
    if words is not None:
        said.append(words)
    return said


def _switch_line(name: str, stage: str) -> str:
    """The line that has the builder record a switch when the build adds one."""
    return ("a setting you add that is off by default, or a step the work needs after "
            "landing before it runs as built, is a switch: record it when you add it, "
            f"moxi rounds switch {name} (--key MODULE:KEY | --what TEXT) --how TEXT "
            f"--needs lead|operator --stage {stage}")


def _checklist_lines(state: states.State, settings, *, project: str,
                     repo: str) -> list[str]:
    """The round's checklist marks and their skills, as a build is told them, and the
    items of a repo the round could not weigh; nothing when there is nothing to tell."""
    said = checklist.told(state, project, settings, kind=checklist.BUILDING, repo=repo)
    return [] if said is None else checklist.lines(said, checklist.BUILDING)


def _brought_line(one: Mapping) -> str:
    return (f"brought in, not in the repo: {one.get('path')}, a copy of "
            f"{one.get('from')}: an edit stays here and keeps the worktree when the "
            "build ends; restore the file from its source, or delete it, then end the "
            "build")


# -- what changed since a block ----------------------------------------------------------

@dataclass(frozen=True)
class Change:
    """A ruling recorded after a build's block that reaches its stage: its `ruling`,
    the id it `replaces` or `revokes` (each None when it does neither), the sentence of
    the ruling it takes back, `was`, when it takes one back, and what it `answers`, as
    `answering.of` gives it."""

    ruling: states.Ruling
    replaces: str | None = None
    revokes: str | None = None
    was: str | None = None
    answers: dict | None = None

    def data(self) -> dict:
        return {"id": self.ruling.id, "text": self.ruling.text,
                "record": self.ruling.record, "replaces": self.replaces,
                "revokes": self.revokes, "was": self.was, "said": self.ruling.said,
                "said_from": self.ruling.said_from, "answers": self.answers}


def lines(change: Mapping) -> list[str]:
    """A change in words, as `next` prints it to the build: its line, then the
    operator's words kept with the ruling and what it answers."""
    if change["revokes"] is not None:
        was = "" if change["was"] is None else f": {change['was']}"
        head = (f"changed since your block: {change['id']} takes back "
                f"{change['revokes']}{was}")
    else:
        named = change["id"] if change["replaces"] is None else (
            f"{change['id']} replaces {change['replaces']}")
        head = f"changed since your block: {named}: {change['text']}"
    return [head, *_under(answering.lines(change.get("said"), change.get("answers"),
                                          said_from=change.get("said_from")))]


def _commissioned(state: states.State, stage: str) -> dict | None:
    """The event of the stage's open build, or None when it has none."""
    if stages.build_of(state, stage) != stages.BUILDING:
        return None
    return next((event for event in reversed(state.history)
                 if event["type"] == "build.commissioned" and event.get("stage") == stage),
                None)


def changed(state: states.State, register: states.State | None, stage: str, *,
            others: tracing.Rounds | None = None) -> tuple[Change, ...]:
    """What changed for the open build of `stage` since its block was printed: each
    ruling recorded after its commission, in the round's log, the register or another
    round a row cites, that is among the rulings the build follows, replaces one that
    is, or takes one back, as `tracing.follows` reads them now. Empty for a
    stage with no open build. `register` is the project's state; with None only the
    round's rulings are read. `others` reads the other rounds; with None theirs are
    not."""
    event = _commissioned(state, stage)
    if event is None:
        return ()
    later = {one["id"] for one in state.history
             if one["type"] == "ruling.recorded" and one["n"] > event["n"]}
    # The register's times are of another log: a ruling of the same second as the
    # commission may have come after it, so it is told rather than left out.
    found = [(one, state) for one in state.rulings if one.id in later]
    if register is not None:
        found += [(one, register) for one in register.rulings
                  if one.id is not None and one.at >= event["at"]]
    # Another round's times are of its own log too, so the same holds.
    found += [(one, held) for one, held in tracing.other_rulings(state, others)
              if one.at >= event["at"]]

    def follows(one: states.Ruling) -> bool:
        return tracing.follows(state, register, one, stage, others=others)

    def find(ruling_id: str) -> states.Ruling | None:
        return tracing.find(state, register, ruling_id, others=others)

    said = []
    for one, held in sorted(found, key=lambda pair: pair[0].at):
        if one.revokes is not None:
            back = find(one.revokes)
            if back is not None and follows(back):
                said.append(Change(one, revokes=back.id, was=back.text,
                                   answers=answering.of(one, held)))
            continue
        if one.kind != ruling.SUBSTANCE:
            continue
        earlier = None if one.supersedes is None else find(one.supersedes)
        if earlier is not None and (follows(earlier) or follows(one)):
            said.append(Change(one, replaces=earlier.id,
                               answers=answering.of(one, held)))
        elif earlier is None and follows(one):
            said.append(Change(one, answers=answering.of(one, held)))
    return tuple(said)


__all__ = ["BUILD", "CHECK", "VERIFY_BUILD", "FINISH", "PRECHECK", "BUILDER", "Block",
           "block", "Change", "changed", "level_of", "lines"]
