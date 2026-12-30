"""`brief`: the briefs a build's workers are handed, written by rounds so that every
worker of every build reads the same process, whoever starts it.

`write(round, stage, role=...)` writes, for the open build of the stage, one brief for a
`build`, holding every slice in the slice list's order, after the stage's base brief;
one brief for a `fix`, holding every open finding of the report in order, or one per
group when a slices file splits them; or one brief for a `merge` or a `check`. It sizes
each worker's brief in the same call, as `mark ROUND B<n> --brief FILE` would
(`sizing.size`), and gives the paths in order. It never overwrites a file: a sized brief
is a record.

**A worker's brief holds, in order:**

1. The data block, `stage = "B<n>"`, as sizing reads it; a `check` brief adds
   `verify = "build"`.
2. One line in a fixed form, `Brief for round <round>, stage B<n>, role <role>; lead
   <lead>; round folder <path>.` (`FIXED_LINE`), at a line's start, the folder written
   whole. Nothing else in the brief starts that way.
3. The build's commission block as `commission` printed it, read from the round's log
   and its project's as they stood at the commission, then the build's level now where
   a mark or an answer has changed it since (`level now: LEVEL, kind KIND, rank N`), and
   each ruling changed since (`commission_block.changed`).
4. The role's paragraph (`ROLE_PARAGRAPHS`). A `fix` with no slices file says "Fix the
   findings below, in order" where a split `fix` says "the findings of your slice".
5. For a `build`, a split `fix` and a `merge`, the numbered slice list. A `build`'s
   slices are the lines of the lead's slices file, none marked as the brief's own, then
   the line naming the build's base commit, which tells a builder that goes on from a
   hand-off where to read the slices already committed. A `fix` with a slices file is
   the lead's groups of the report's open findings, each line starting with the ids of
   the findings in it; the brief's own slice is marked (`Your slice: <k> of <n>`), and
   past the first a line names the build's base commit the slices before it are
   committed on. A `fix` with no slices file has no slice list: in its place a Findings
   list, the report's open findings in the report's order, each `<id> (<severity>):
   <text>`, with no "Your slice" line. With `--goes fix` a `fix` holds only the open
   findings the checker tagged `fix` (`report_block.GOES`), in the report's order, split
   or not; one line after them names the ones left for later ("do not fix them"), and
   where the report also holds findings that go to a design change, a question or the
   lead, one more line names them with where they go ("not yours"). A `merge` is one
   slice, marked as a split `fix`'s is. A `check` has no list: in its place, what `moxi rounds next` prints for the
   stage's verification step (`next_step.stage_lines`), and an earlier report's
   findings for a re-check to restate.
6. For every role but `check`, a stop line, the same for every harness. A split `fix`
   and a `merge` carry `STOP_LINE`. A `build` carries `BUILD_STOP_LINE`: build the
   slices in order and hand off between them once the session says the context passed
   its mark, or where the next slice works in another area. A `fix` with no slices file
   carries `FIX_STOP_LINE`: fix the findings in order and hand off between them once the
   session says the context passed its mark; with `--goes fix`, `FIX_GOES_STOP_LINE`,
   which says it holds the findings sent to a fixer. None names a figure: the mark lives in
   the run's own settings. Each ends with `HAND_OFF_LINE`, which says where the hand-off
   goes and names its keys, as `moxi rounds hand-in` reads them; the `build` and `fix`
   paragraphs ask for the same block as the report's last section, `## Hand-in`, at
   every end. In the same section, the foreground line
   (`FOREGROUND_LINE`) and the commit line (`COMMIT_LINE`); a `check` brief carries
   the foreground line alone, in a section of its own.
7. The repo's lines for the role (`role_brief.<role>`, the `defaults` lines then the
   project's), then the load line of the machine the worker runs on where one is given
   (the driver's briefs carry `drive_load_line`), in a section of its own that says it
   holds over any other line above on tests and workers, then the lead's note.

**The stage's base brief**, `base-<b>-<n>.md`, is what a builder reads before its first
edit, and hands out no task: a line naming the round, the stage and the base commit; the
commission block; the text of each `--base-read` file in the round folder; and for each
`--base-read` path in the repo the ask to read it as it was at the base commit. It
carries no data block, no fixed line, no slice, no role paragraph and no stop line, so
it is not sized.

**Where they go.** A worker's brief goes to `brief-<b>-<role>-<n>.md` in the round
folder. A `fix` whose slices file splits it goes to `brief-<b>-fix-<n>-s<k>.md`. `<n>`
is the next number free for the stage and role, counting both forms of name and, for a
`build`, its base briefs; `<k>` is the slice. `out` names the file for a `merge` or
`check` brief, in the round folder. The calls for one round take turns on a lock in
rounds' folder of locks while they pick the number and write, so two never take the same
name.

**What is refused**, with nothing written: a role that is none of `ROLES`; a stage with
no open build; a `build`, `fix` or `merge` of a stage that declared slices at its
commission, whose briefs `mark` sizes one slice at a time; a `build` with no slices
file or one with no line; a `fix` with no report, one that is not a report of the
stage's build, or one with no open finding, and a slices line that names an id that is
not an open finding, names none, or names one another line names, or an open finding
no line names; `--goes` for any role but `fix`, or with any word but `fix`; with
`--goes fix`, a report with no open finding tagged `fix`, and a slices line that names
an open finding that goes elsewhere; a slices file for a `merge` or `check`; a report for a `build` or
`merge`; base reads for any role but `build`, and one that is neither a file in the
round folder nor a path at the base commit; an `out` for `build` or `fix`, or outside
the round folder, or a file already there.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import files

from . import (builds, checking, commission_block, flows, leads, levels, next_step,
               paths, places, report_block, showing, sizing, stages, steps)
from . import settings as own
from . import state as states
from .errors import BadArgument, Refused, Unmet
from .gitreads import Git

#: The roles a brief is written for.
ROLES = own.BRIEF_ROLES
#: How long one look for a `--base-read` path at the base commit gets, in seconds.
BASE_READ_TIMEOUT_S = 30.0
BUILD, FIX, MERGE, CHECK = ROLES

#: The fixed line, which a scope that reads a worker's first prompt matches.
FIXED_LINE = ("Brief for round {round}, stage {stage}, role {role}; lead {lead}; "
              "round folder {folder}.")

#: Where a hand-off goes and the keys it holds, in every stop line. Line 1 is the one
#: the queue reads; the key lines are what `moxi rounds hand-in` reads.
HAND_OFF_LINE = (
    "If your session gives you a hand-off file, the hand-off goes there; otherwise it "
    "goes in your report as its last section. Its first line is `state: done`, "
    "`state: left` or `state: blocked: <why>`; then, each on a line of its own and "
    "each optional, `left: <what the brief asks that is not done>` and `owed: <what "
    "must happen elsewhere for the work to count>`, with `none` for nothing. Give each "
    "owed run its own `owed:` line, or list them under an empty `owed:`; each is "
    "recorded and named. Prose follows after a blank line. Name no count of files: the "
    "count is read from git.")

#: The stop line a split `fix` and a `merge` brief carry.
STOP_LINE = (
    "This brief is one slice: build only it, and commit it once, when its tests pass. "
    "When your session tells you your context passed its mark, start nothing the slice "
    "doesn't need. If the slice can't be finished, commit nothing: write a short "
    "hand-off (`state: left`; what of the slice is done, what is left, where, and what "
    "is in the tree uncommitted) and end; the slice goes on in a fresh session from it. "
    + HAND_OFF_LINE)

#: The stop line a `build` brief carries. It names no figure: the mark lives in the run's
#: own settings.
BUILD_STOP_LINE = (
    "This brief holds the build's slices, in order. Build them in that order and commit "
    "each slice once, when its tests pass. After each commit, start the next slice only "
    "if your session has not told you that your context passed its mark and the next "
    "slice works in the same area (package, files, design section) as the one just done. "
    "Otherwise start no next slice. Once your session has told you, finish and commit the "
    "slice in hand if it needs nothing more than that; if it can't be finished, commit "
    "nothing of it. Then write a short hand-off (`state: left`; which slices are built "
    "and in which commits, which are left, where, and what of the one in hand is in the "
    "tree uncommitted) and end. A fresh builder goes on from it. " + HAND_OFF_LINE)

#: The stop line a `fix` brief carries when it holds every open finding. It names no
#: figure: the mark lives in the run's own settings.
FIX_STOP_LINE = (
    "This brief holds every open finding of the report, in order. Fix them in that "
    "order and commit each fix when its tests pass. After each commit, start the next "
    "finding only if your session has not told you that your context passed its mark. "
    "Once it has, start no next finding. Finish and commit the finding in hand if it "
    "needs nothing more than that; if it can't be finished, commit nothing of it. Then "
    "write a short hand-off (`state: left`; which findings are fixed and in which "
    "commits, which are left, where, and what of the one in hand is in the tree "
    "uncommitted) and end. A fresh fixer goes on from it. " + HAND_OFF_LINE)

#: The stop line a `fix` brief carries when it holds the findings the checker sent to a
#: fixer (`--goes fix`).
FIX_GOES_STOP_LINE = FIX_STOP_LINE.replace(
    "every open finding of the report, in order.",
    "every open finding of the report that the checker sent to a fixer, in order.", 1)

#: The word `--goes` takes: the findings the checker sent to a fixer.
GOES = (report_block.FIX,)

#: What the machine's load line is, before its own words.
LOAD_LINE_INTRO = ("This is the load line of the machine your job runs on, and it holds "
                   "over any other line above on which tests you run and with how many "
                   "workers:")

#: The foreground line every brief carries: a worker's session ends when its turn
#: ends, and every shell it still runs dies with it.
FOREGROUND_LINE = (
    "Run every command in the foreground and wait for its result. Give a long run a "
    "longer timeout, or split it into shorter runs; never start one in the background. "
    "If the harness moves a command to the background by itself, wait for its result "
    "before you go on. Your session ends when your turn ends, and every shell still "
    "running dies with it, so never end your turn while a shell of yours runs.")

#: The commit line a `build`, `fix` and `merge` brief adds to the foreground line.
COMMIT_LINE = "Commit what this brief has you commit before you report."

#: Each role's paragraph; `{report}` is the build report's file name.
ROLE_PARAGRAPHS = {
    BUILD: ("Build the slices below, in order, from the design's entry for this stage. "
            "Before each slice's commit, run the tests your repo's lines name and the "
            "repo's declared check. Then append a section for the slice to {report} in "
            "the round folder: its commit, what it built, the tests and the check with "
            "their results, and what the next slice must know. After the last slice, "
            "close the report with any decision the design left open, its weight, and "
            "whether it forecloses anything. End the report with a `## Hand-in` "
            "section, whether the build is done or not, written as the hand-off the "
            "stop below describes."),
    FIX: ("Fix the findings of your slice, each with a test that fails without the "
          "fix, unless the report says none is needed. A finding you judge wrong is not "
          "fixed, and the report says why. Change nothing else. Append each finding's "
          "entry to a \"Fix pass\" section of {report} in the round folder, and end "
          "{report} with a `## Hand-in` section for this pass, whether it is done or "
          "not, written as the hand-off the stop below describes."),
    MERGE: ("Run `moxi rounds merge-target` in the worktree and resolve each conflict "
            "keeping both sides' intent. Append a \"Merge\" section to {report} in the "
            "round folder."),
    CHECK: ("Read what the group and the range below name, write the report in the "
            "round folder with the data block the schema command prints, and run "
            "`moxi rounds verdict` on it."),
}

#: A slices line of a fix: the ids it opens with, then its words.
_IDS = re.compile(r"\s*((?:L[1-9][0-9]*[\s,]*)+):?\s*(.*)\Z")


@dataclass(frozen=True)
class Written:
    """What `write` wrote: the round's `name`, the stage's `base` brief (None for every
    role but `build`), each worker's brief in order (`briefs`), and its sizing
    (`sized`), in the same order."""

    name: str
    base: Path | None
    briefs: tuple[Path, ...]
    sized: tuple[sizing.Sizing, ...]


@dataclass(frozen=True)
class _Build:
    """The open build a brief is of, as read now."""

    found: showing.Shown
    stage: states.Stage
    build: builds.Build
    event: dict
    settings: object


def report_name(stage_id: str) -> str:
    """The build report's file name in the round folder: `b2-build.md` for `B2`."""
    return f"{stage_id.lower()}-build.md"


# -- reading what the brief is of --------------------------------------------------------

def _open_build(target: str, stage_id: str, settings) -> _Build:
    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round",
                          "name the round the brief is for, as <project>/<slug>")
    found = showing.show(target, settings=settings, refresh=False)
    if found.unreadable is not None:
        raise found.unreadable
    state = found.state
    stage = stages.find(state, stage_id)
    build = builds.current(state, stage_id)
    if stage is None or stages.build_of(state, stage_id) != stages.BUILDING \
            or build is None:
        from . import commissioning

        raise Refused([Unmet(f"{stage_id} of {found.name} has no open build, and a brief "
                             "is of an open build",
                             commissioning.with_kind(
                                 f"moxi rounds commission {found.name} {stage_id} "
                                 "--builder NAME",
                                 state, settings=settings, stage=stage_id))])
    return _Build(found, stage, build, checking.commission_of(state, build), settings)


def _block_lines(it: _Build) -> list[str]:
    """The commission block as `commission` printed it: read from the round's log up
    to the commission and the project's log as it stood then."""
    state = it.found.state
    upto = next(index for index, event in enumerate(state.history)
                if event["n"] == it.build.n)
    then = states.fold(state.history[:upto + 1])
    register = it.found.register
    at = it.event["at"]
    register_then = (states.State() if register is None else
                     states.fold(one for one in register.history if one["at"] <= at))

    def others_then(name: str) -> states.State | None:
        held = None if it.found.others is None else it.found.others(name)
        return None if held is None else states.fold(
            one for one in held.history if one["at"] <= at)

    event = it.event
    made = commission_block.block(
        then, register_then, name=it.found.name, stage=it.build.stage,
        repo=event["repo"], branch=event["branch"], base=event["base"],
        target=event["target"], worktree=Path(places.expand_home(event["worktree"])),
        scratch=Path(places.expand_home(event["scratch"])), settings=it.settings,
        brought=event.get("brought") or (), others=others_then,
        level=commission_block.level_of(event))
    return list(made.lines)


def block_lines(target: str, stage_id: str, *, settings=None) -> list[str]:
    """The commission block of the stage's open build as `commission` printed it.
    Raises `BadArgument` and `Refused` as `write` does for a stage with no open build."""
    settings = own.load() if settings is None else settings
    return _block_lines(_open_build(target, stage_id, settings))


def _changed_lines(it: _Build) -> list[str]:
    return [*_level_now(it),
            *(line for one in commission_block.changed(it.found.state, it.found.register,
                                                       it.build.stage,
                                                       others=it.found.others)
              for line in commission_block.lines(one.data()))]


def _level_now(it: _Build) -> list[str]:
    """The build's level now, where its newest level line gives another level, kind or
    rank than its commission recorded; nothing where it gives the same or none."""
    now = levels.recorded(it.found.state, it.build.stage)
    if now is None:
        return []
    event = it.event
    said = (now.get("level"), now.get("kind"), now.get("rank", 0))
    if said == (event.get("level"), event.get("kind"), event.get("rank", 0)):
        return []
    kind = f", kind {now['kind']}" if now.get("kind") else ""
    return [f"level now: {now.get('level')}{kind}, rank {now.get('rank', 0)}"]


def _lines_of(file: Path | str, what: str) -> list[str]:
    try:
        text = Path(file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise BadArgument(f"the {what} {file} can't be read: {exc}",
                          f"name a UTF-8 file that is there for the {what}") from None
    return [line.strip() for line in text.splitlines() if line.strip()]


def _report(file: Path | str, it: _Build) -> report_block.ReportBlock:
    # A brief only reads a report, so one written before `switches` was asked for is
    # read as a reread reads it; only a new verdict needs the key.
    found = report_block.read(file, reread=True)
    if found.kind not in (report_block.BUILD, report_block.STEP) \
            or found.stage != it.build.stage:
        said = f"of kind {found.kind}" if found.stage is None else (
            f"of {found.stage}, kind {found.kind}")
        raise Refused([Unmet(f"the report {found.file} is {said}, and a fix or re-check "
                             f"reads a report of {it.build.stage}'s build",
                             f"name a check or verification report of {it.build.stage}")])
    return found


def _open_findings(found: report_block.ReportBlock) -> list[report_block.Finding]:
    return [one for one in found.findings if one.state == report_block.OPEN]


def _finding_line(one: report_block.Finding) -> str:
    return f"{one.id} ({one.severity}): {one.text}"


def _opened(report: report_block.ReportBlock,
            it: _Build) -> list[report_block.Finding]:
    """The report's open findings, in its order. A fix with none is refused."""
    opened = _open_findings(report)
    if not opened:
        raise Refused([Unmet(f"the report {report.file} lists no open finding, and a fix "
                             "pass fixes open findings",
                             f"moxi rounds next {it.found.name}")])
    return opened


def _chosen(report: report_block.ReportBlock, it: _Build,
            goes: str | None) -> list[report_block.Finding]:
    """The report's open findings a fix holds, in its order: every one, or with `goes`
    those tagged so. A fix with none is refused."""
    opened = _opened(report, it)
    if goes is None:
        return opened
    mine = [one for one in opened if one.goes == goes]
    if not mine:
        untagged = all(one.goes == report_block.LEAD for one in opened)
        raise Refused([Unmet(
            f"the report {report.file} lists no open finding with goes = \"{goes}\", "
            "and --goes fix writes the findings the checker sent to a fixer",
            "leave --goes off: the report's findings say nowhere they go, and the "
            "brief then holds every open one" if untagged
            else f"moxi rounds next {it.found.name}")])
    return mine


def _aside(report: report_block.ReportBlock, goes: str | None) -> list[str]:
    """The lines after a fix's findings with `goes`: the open findings left for later,
    and those that go to a design change, a question or the lead, with where."""
    if goes is None:
        return []
    opened = _open_findings(report)
    later = [one.id for one in opened if one.goes == report_block.LATER]
    others = [one for one in opened
              if one.goes not in (report_block.FIX, report_block.LATER)]
    said = []
    if later:
        said.append(f"left for later by the checker: {', '.join(later)}; do not fix them")
    if others:
        said.append("not yours: " + ", ".join(f"{one.id} ({one.goes})" for one in others)
                    + "; the lead settles them")
    return said


def _fix_slices(report: report_block.ReportBlock, slices_file,
                it: _Build, goes: str | None = None
                ) -> list[tuple[str, list[report_block.Finding]]]:
    """The fix's slices: each as its line and the findings it names, in order; with
    `goes`, of the open findings tagged so."""
    opened = _chosen(report, it, goes)
    by_id = {one.id: one for one in opened}
    elsewhere = {one.id: one for one in _open_findings(report) if one.id not in by_id}
    unmet, placed, said = [], {}, []
    for number, line in enumerate(_lines_of(slices_file, "slices file"), start=1):
        match = _IDS.match(line)
        ids = [] if match is None else re.findall(r"L[1-9][0-9]*", match.group(1))
        if not ids:
            unmet.append(Unmet(f"line {number} of {slices_file} names no finding: "
                               f"{line!r}", "start each line with the ids of the findings "
                               "it groups, then what they share: <id> <id>: <words>"))
            continue
        for one in ids:
            if one in elsewhere:
                unmet.append(Unmet(f"line {number} of {slices_file} names {one}, which "
                                   f"goes {elsewhere[one].goes}, not {goes}",
                                   f"name only the findings that go {goes}: "
                                   f"{', '.join(by_id)}"))
            elif one not in by_id:
                unmet.append(Unmet(f"line {number} of {slices_file} names {one}, which is "
                                   f"not an open finding of {report.file}",
                                   f"name only its open findings: {', '.join(by_id)}"))
            elif one in placed:
                unmet.append(Unmet(f"{one} is in line {placed[one]} and line {number} of "
                                   f"{slices_file}, and a finding is in one slice",
                                   f"keep {one} in one line"))
            else:
                placed[one] = number
        said.append((line, [by_id[one] for one in ids if one in by_id]))
    left = [one for one in by_id if one not in placed]
    if left:
        unmet.append(Unmet(f"{', '.join(left)} of {report.file} "
                           f"{'is' if len(left) == 1 else 'are'} open and in no line of "
                           f"{slices_file}", "give each open finding a line"))
    if unmet:
        raise Refused(unmet)
    return said


def _base_reads(paths: Sequence[str], it: _Build) -> tuple[list[Path], list[str]]:
    """The `--base-read` paths: the files in the round folder, and the repo paths read
    at the base commit."""
    round_dir = Path(os.path.abspath(it.found.round_dir))
    worktree = Path(places.expand_home(it.event["worktree"]))
    files, repo_paths, unmet = [], [], []
    for given in paths:
        path = Path(given)
        if path.is_absolute():
            whole = Path(os.path.abspath(path))
            if whole.is_relative_to(round_dir) and whole.is_file():
                files.append(whole)
                continue
            if whole.is_relative_to(Path(os.path.abspath(worktree))):
                path = whole.relative_to(Path(os.path.abspath(worktree)))
            else:
                unmet.append(Unmet(f"--base-read {given} is neither a file in the round "
                                   f"folder {round_dir} nor in the build's worktree",
                                   "name a file of the round folder, or a path in the repo"))
                continue
        elif (whole := Path(os.path.abspath(round_dir / path))).is_file():
            if whole.is_relative_to(round_dir):
                files.append(whole)
            else:
                unmet.append(Unmet(f"--base-read {given} climbs out of the round folder "
                                   f"{round_dir}",
                                   "name a file of the round folder, or a path in the repo"))
            continue
        posix = path.as_posix()
        if not Git(worktree).holds_at(it.event["base"], posix,
                                      timeout_s=BASE_READ_TIMEOUT_S):
            unmet.append(Unmet(f"--base-read {given} is no file of the round folder and "
                               f"no path at the base commit {it.event['base'][:7]}",
                               f"git -C {worktree} ls-tree -r --name-only "
                               f"{it.event['base'][:7]}"))
            continue
        repo_paths.append(posix)
    if unmet:
        raise Refused(unmet)
    return files, repo_paths


def _check_lines(it: _Build) -> list[str]:
    """What `next` prints for the stage's verification step: `verify-build`, and each
    report step of the user's own; with neither in the flow, the check step's."""
    names = [entry["step"] for entry in it.found.state.steps
             if entry["step"] == steps.VERIFY_BUILD
             or (flows.is_user_step(entry) and entry.get("does") == flows.REPORT)]
    return next_step.stage_lines(it.found, it.build.stage, names or [steps.CHECK])


# -- where they go -----------------------------------------------------------------------

def _number(round_dir: Path, stage_id: str, role: str) -> int:
    """The next number free for the stage and role in the round folder."""
    low = stage_id.lower()
    mine = re.compile(rf"brief-{re.escape(low)}-{role}-([0-9]+)(?:-s[0-9]+)?\.md\Z")
    base = re.compile(rf"base-{re.escape(low)}-([0-9]+)\.md\Z")
    used = [0]
    for one in round_dir.iterdir() if round_dir.is_dir() else ():
        match = mine.match(one.name) or (role == BUILD and base.match(one.name))
        if match:
            used.append(int(match.group(1)))
    return max(used) + 1


def _out(out: Path | str, round_dir: Path) -> Path:
    path = Path(out)
    whole = Path(os.path.abspath(path if path.is_absolute() else round_dir / path))
    if not whole.is_relative_to(Path(os.path.abspath(round_dir))):
        raise BadArgument(f"--out {out} is outside the round folder {round_dir}, and a "
                          "brief is kept with its round",
                          "name a file in the round folder, or leave --out off")
    return whole


def _new_file(path: Path, text: str) -> None:
    """Write `text` to `path`, which must not be there: the caller holds the round's
    brief lock, so no other `write` takes the same name meanwhile."""
    if path.exists():
        raise Refused([Unmet(f"{path} is there already, and a brief is never written "
                             "over", "name another file, or leave --out off")])
    files.atomic_write(path, text, mode=0o644)


def _lock_file(name: str) -> Path:
    """The lock a round's `write` calls take turns on, in rounds' folder of locks."""
    return paths.locks_dir() / f"brief-{name.replace('/', '-')}.lock"


# -- the text ----------------------------------------------------------------------------

def _fenced(lines: Sequence[str]) -> list[str]:
    return ["```text", *lines, "```"]


def _paragraphs(lines: Sequence[str]) -> list[str]:
    said = []
    for line in lines:
        said += [line, ""]
    return said[:-1]


def _section(title: str, lines: Sequence[str]) -> list[str]:
    return [f"## {title}", "", *lines, ""]


def _brief_text(it: _Build, *, role: str, block: Sequence[str],
                changed: Sequence[str], slices: Sequence[str], k: int | None,
                mine: Sequence[str], check: Sequence[str], earlier,
                note: str | None, is_whole_fix: bool = False,
                aside: Sequence[str] = (), goes: str | None = None,
                load_line: str | None = None) -> str:
    found, stage_id = it.found, it.build.stage
    lead = leads.of(found.state, found.project_lead)
    report = report_name(stage_id)
    data = [f'stage = "{stage_id}"']
    if role == CHECK:
        data.append(f'verify = "{sizing.VERIFY_BUILD}"')
    lines = ["```toml rounds", *data, "```", "",
             FIXED_LINE.format(round=found.name, stage=stage_id, role=role,
                               lead="none" if lead is None else lead["name"],
                               folder=Path(os.path.abspath(found.round_dir))), ""]
    lines += _section("Your commission", _fenced(block))
    if changed:
        lines += _section("Changed since your commission", _fenced(changed))
    paragraph = ROLE_PARAGRAPHS[role].format(report=report)
    if is_whole_fix:
        paragraph = paragraph.replace(
            "the findings of your slice", "the findings below, in order", 1)
    lines += _section(f"Your role: {role}", [paragraph])
    if is_whole_fix:
        sent = "" if goes is None else " the checker sent to a fixer"
        said = [f"The open findings{sent}, from {earlier.file}:", "",
                *(f"{number}. {line}" for number, line in enumerate(mine, start=1))]
        for line in aside:
            said += ["", line]
        lines += _section("Findings", said)
        stop = FIX_STOP_LINE if goes is None else FIX_GOES_STOP_LINE
        lines += _section("The stop", [stop,
                                       "", f"{FOREGROUND_LINE} {COMMIT_LINE}"])
    elif role == BUILD:
        base = it.event["base"]
        said = [*(f"{number}. {line}" for number, line in enumerate(slices, start=1)),
                "", "Slices already committed on this branch since the build's base "
                    f"commit {base} are done: read `git log --stat {base}..HEAD` and "
                    f"their sections in {report} before you start."]
        lines += _section("Slices", said)
        lines += _section("The stop", [BUILD_STOP_LINE, "",
                                       f"{FOREGROUND_LINE} {COMMIT_LINE}"])
    elif role == CHECK:
        said = ["As `moxi rounds next` prints it for the step:", "", *_fenced(check)]
        if earlier is not None:
            said += ["", f"The earlier report, {earlier.file}: a re-check restates each "
                         "of its findings.", "",
                     *(f"- {_finding_line(one)} [{one.state}]" for one in earlier.findings)]
        lines += _section("What to check", said)
        lines += _section("The foreground", [FOREGROUND_LINE])
    else:
        said = [f"{number}. {line}" for number, line in enumerate(slices, start=1)]
        said += ["", f"Your slice: {k} of {len(slices)}."]
        if mine:
            said += ["", f"Your slice's findings, from {earlier.file}:", "",
                     *(f"- {line}" for line in mine)]
        for line in aside:
            said += ["", line]
        if k > 1:
            base = it.event["base"]
            said += ["", f"The slices before yours are committed on this branch since the "
                         f"build's base commit {base}: read `git log --stat {base}..HEAD` "
                         f"and their sections in {report} before you start."]
        lines += _section("Slices", said)
        lines += _section("The stop", [STOP_LINE, "", f"{FOREGROUND_LINE} {COMMIT_LINE}"])
    role_lines = own.build_setting(it.settings, it.build.repo, "role_brief")[role]
    if role_lines:
        lines += _section(f"The repo's lines for {role}", _paragraphs(role_lines))
    if load_line:
        lines += _section("The machine's load line", [
            f"{LOAD_LINE_INTRO} {load_line}"])
    if note:
        lines += _section("Lead note", [note])
    return "\n".join(lines).rstrip("\n") + "\n"


def _base_text(it: _Build, block: Sequence[str], files: Sequence[Path],
               repo_paths: Sequence[str]) -> str:
    name, stage_id, base = it.found.name, it.build.stage, it.event["base"]
    lines = [f"# Stage base: {name}, {stage_id}", "",
             f"The stage base of round {name}, stage {stage_id}, at the build's base "
             f"commit {base}. A builder reads it before its first edit; it hands out "
             "no task.", ""]
    lines += _section("The commission", _fenced(block))
    for file in files:
        text = file.read_text(encoding="utf-8").rstrip("\n")
        lines += _section(f"From {file.name}", [text])
    if repo_paths:
        lines += _section("Read at the base commit",
                          [f"- `git show {base}:{one}`" for one in repo_paths])
    return "\n".join(lines).rstrip("\n") + "\n"


# -- writing -----------------------------------------------------------------------------

def write(target: str, stage_id: str, *, role: str, by: str,
          slices: Path | str | None = None, report: Path | str | None = None,
          base_reads: Sequence[str] = (), note: str | None = None,
          out: Path | str | None = None, settings=None,
          goes: str | None = None, load_line: str | None = None) -> Written:
    """Write the briefs of `role` for the open build of `stage_id` in the round
    `target`, size each worker's brief, and give what was written. A `build` is one
    brief, and so is a `fix` with no slices file. A `fix` with `goes`, the one word
    `fix`, holds only the findings the checker sent to a fixer. `load_line`, where
    given, is the load line of the machine the worker runs on. See the module's text
    for what each holds and what is refused."""
    if role not in ROLES:
        raise BadArgument(f"{role!r} is not a role a brief is written for",
                          f"give --role as one of {', '.join(ROLES)}")
    _refuse_options(role, slices=slices, report=report, base_reads=base_reads, out=out,
                    goes=goes)
    settings = own.load() if settings is None else settings
    it = _open_build(target, stage_id, settings)
    if role != CHECK and it.stage.slices:
        have = ", ".join(str(one.get("id")) for one in it.stage.slices)
        raise Refused([Unmet(
            f"{stage_id} declared its slices at its commission ({have}), and each of "
            "their briefs names its slice", f"write each slice's brief and size it: "
                                            f"{sizing.mark_line(it.found.name, stage_id)}")])
    earlier = None if report is None else _report(report, it)
    slice_lines: list[str] = []
    findings: list[list[str]] = []
    is_whole_fix = False
    aside = [] if earlier is None else _aside(earlier, goes)
    if role == BUILD:
        slice_lines = _lines_of(slices, "slices file")
        if not slice_lines:
            raise Refused([Unmet(f"the slices file {slices} holds no line, and a "
                                 "build's brief lists its slices",
                                 "write the slices one a line, in the order they run")])
    elif role == FIX and slices is None:
        is_whole_fix = True
        findings = [[_finding_line(one) for one in _chosen(earlier, it, goes)]]
    elif role == FIX:
        grouped = _fix_slices(earlier, slices, it, goes)
        slice_lines = [line for line, _ in grouped]
        findings = [[_finding_line(one) for one in named] for _, named in grouped]
    elif role == MERGE:
        slice_lines = ["the merge"]
    files_read, repo_paths = _base_reads(base_reads, it) if base_reads else ([], [])
    block, changed = _block_lines(it), _changed_lines(it)
    check = _check_lines(it) if role == CHECK else []
    with files.lock(_lock_file(it.found.name)):
        base, briefs = _write_files(it, role=role, block=block, changed=changed,
                                    slice_lines=slice_lines, findings=findings,
                                    check=check, earlier=earlier, note=note, out=out,
                                    base_files=files_read, repo_paths=repo_paths,
                                    is_whole_fix=is_whole_fix, aside=aside, goes=goes,
                                    load_line=load_line)
    sized = tuple(sizing.size(it.found.name, stage_id, path, by=by, settings=settings)
                  for path in briefs)
    return Written(name=it.found.name, base=base, briefs=tuple(briefs), sized=sized)


def _write_files(it: _Build, *, role: str, block, changed, slice_lines, findings, check,
                 earlier, note, out, base_files, repo_paths,
                 is_whole_fix: bool = False, aside=(),
                 goes: str | None = None,
                 load_line: str | None = None) -> tuple[Path | None, list[Path]]:
    """Write the base brief, for a build, and the workers' briefs, under the next
    number free; give their paths. Every role is one file, `brief-<b>-<role>-<n>.md`, but
    a split fix, which is one file per group."""
    round_dir, stage_id = it.found.round_dir, it.build.stage
    number = _number(round_dir, stage_id, role)
    low = stage_id.lower()
    base = None
    if role == BUILD:
        base = round_dir / f"base-{low}-{number}.md"
        _new_file(base, _base_text(it, block, base_files, repo_paths))
    briefs = []
    if role == FIX and not is_whole_fix:
        for k in range(1, len(slice_lines) + 1):
            path = round_dir / f"brief-{low}-{role}-{number}-s{k}.md"
            _new_file(path, _brief_text(
                it, role=role, block=block, changed=changed, slices=slice_lines, k=k,
                mine=findings[k - 1], check=(), earlier=earlier, note=note,
                aside=aside, goes=goes, load_line=load_line))
            briefs.append(path)
    else:
        path = (round_dir / f"brief-{low}-{role}-{number}.md" if out is None
                else _out(out, round_dir))
        _new_file(path, _brief_text(
            it, role=role, block=block, changed=changed, slices=slice_lines,
            k=1 if role == MERGE else None, mine=findings[0] if is_whole_fix else (),
            check=check, earlier=earlier, note=note, is_whole_fix=is_whole_fix,
            aside=aside, goes=goes, load_line=load_line))
        briefs.append(path)
    return base, briefs


def _refuse_options(role: str, *, slices, report, base_reads, out,
                    goes: str | None = None) -> None:
    """Refuse an option the role takes no part in, and one it can't go without."""
    said = []
    if goes is not None and role != FIX:
        said.append((f"--goes is given for a {role}, and only a fix takes it",
                     "leave --goes off"))
    elif goes is not None and goes not in GOES:
        said.append((f"--goes is {goes!r}, and it takes the one word "
                     f"{report_block.FIX}: the findings the checker sent to a fixer",
                     f"give --goes {report_block.FIX}, or leave it off"))
    if slices is None and role == BUILD:
        said.append(("--slices FILE is missing, and a build's brief lists its slices",
                     "write the slices one a line, in order, and give --slices FILE"))
    if slices is not None and role in (MERGE, CHECK):
        said.append((f"--slices is given for a {role}, which is one brief",
                     "leave --slices off"))
    if report is None and role == FIX:
        said.append(("--report FILE is missing, and a fix pass fixes a report's findings",
                     "give --report FILE, the check or verification report"))
    if report is not None and role in (BUILD, MERGE):
        said.append((f"--report is given for a {role}, which reads no report",
                     "leave --report off"))
    if base_reads and role != BUILD:
        said.append((f"--base-read is given for a {role}, and only a build has a stage "
                     "base", "leave --base-read off"))
    if out is not None and role == BUILD:
        said.append(("--out is given for a build, which names its own files: its base "
                     "brief and one brief holding every slice in order",
                     "leave --out off"))
    if out is not None and role == FIX:
        said.append(("--out is given for a fix, which names its own file: one brief "
                     "holding every open finding in order, or one per group when "
                     "--slices splits them",
                     "leave --out off"))
    if said:
        raise BadArgument("; ".join(one for one, _ in said), said[0][1])


__all__ = ["ROLES", "BUILD", "FIX", "MERGE", "CHECK", "FIXED_LINE", "BUILD_STOP_LINE",
           "FIX_STOP_LINE", "FIX_GOES_STOP_LINE", "GOES", "STOP_LINE", "FOREGROUND_LINE", "COMMIT_LINE",
           "ROLE_PARAGRAPHS", "Written", "block_lines", "report_name", "write"]
