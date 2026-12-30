"""The render step's owed rule: whether a build owes a look at its pages at its tip.

**Who it applies to.** A build whose commission recorded render settings (the
`render` field of its `build.commissioned`) with `enabled` true and `command_set` true.
Any other build owes nothing, and `why` says which: it was commissioned with no render
settings, `render.enabled` was false then, or the project set no `render.command` then.
A config edit after the commission changes none of this.

**The rule.** At the tip `T` the step is owed exactly when (1) the build has an open
render finding (`findings.of_build`, a finding a `render` report raised whose state is
open), or (2) a commit since `A`, the last render verdict, changes a path the recorded
`render.paths` match (`drift.is_shared`'s glob rule), or the build's stage names pages
(`render_pages`), which makes every commit since `A` owe it. Nothing else owes it.

`A` is the newer by log line of the head the newest render verdict read
(`drift.newest_verdict` of the step `render`) and the tip of the newest empty set: a
`render.ran` of the build with `shot_at = "tip"`, exit 0, no page, no missing page and no
problem, recorded while no render finding was open. With neither it is the build's base.
The commits since `A` are those of `git rev-list --first-parent A..T`, each read by the
paths it changes against its first parent. A merge of the target into the branch (a
merge with a parent past the first that is the target's head or under it) is read by
the paths it changes against its first parent that also differ from that parent, the
target's side: a clean merge of the target changes none, and a path whose conflict
the merge resolved, or that both sides changed, is changed. Where git does not hold `A`, or `A` is neither `T` nor an
ancestor of it, the commits can't be read and the step is owed.

`owed` reads this from git into an `Owed`, which `checking.seen_of` keeps as
`steps.Seen.render`; `logged` gives the log-only reading `numbers` counts time by.

**The verb** (`render`, `moxi rounds render`) runs the project's
`projects.<key>.render.command` at the build's tip in its worktree, through the write
path, with the round's lock held only to read and to append:

1. Under the lock, each refusing with nothing run: the build of the stage is open; the
   rule owes the step at the tip (open render findings never refuse it); the project
   sets `render.command`; the worktree was made on this machine, is there, has the
   build's branch checked out and holds nothing uncommitted; its recorded scratch folder
   is there or, when absent, is recreated empty with its marker; the build has work (it
   reads `building` or `merged`); no commit from the tip not on the target's head holds a
   private file of the repo. The tip `T` is read then.
2. With the round's lock released, the machine's check lock is taken, as a check takes
   it; only once it is held is the set's folder emptied (at the base, its `base` folder,
   and the base's worktree made), so a run refused for a busy lock changes nothing on
   disk. The run declares the project's `render.memory_mib` and `render.workers` to the
   line, so it may start beside running checks by the line's own rules
   (`check_line.decide`); with no `memory_mib` it runs only alone. Both are the live
   settings' whatever the commission recorded, since they say what a run needs of this
   machine. Its peaks are kept under its own step, so with `check_lock.by_package` its
   need comes from them or from what it declares, never from a check's. With the core's
   `memory_cap.checks` on, a run that declares `memory_mib` runs under a cap of that size
   (`checking.check_cap`), planned before the place is asked for; one that declares none
   runs under no cap of its own.
   The command runs in the worktree with its output in `render-<n>.log` in the
   scratch folder, under `render.timeout_s`. Its words are split with no shell and
   filled from the table's own `{memory_mib}` and `{workers}` (`command_of`) and from
   `checking.PLACEHOLDERS` and `RENDER_PLACEHOLDERS` (`fill`): `{root}` is
   the folder it runs in, `{shots}` the set's folder, `{widths}`, `{dark_widths}` and
   `{pages}` comma-joined, `{max_pages}` the sample's cap, `{since}` `A`, and
   `{shot_at}` `tip`.
3. Under the lock again: the tip must still be `T` and the worktree clean, or nothing
   is recorded. The index is read (`index_problems`); a valid one is copied into the
   round's folder as `shots-B<n>-<head, 12 hex>.json` with the set's folder under
   `folder`; and `render.ran` is appended (`shot_at`, the argv, `T`, the exit code,
   the folder, the page count, the missing pages, and the index's problems).

A run that exits non-zero, or whose index is missing or fails a check, takes no set.
A set that lists no page and no missing page, taken while no render finding is open,
is an empty set: the last render verdict at its tip. The pages asked for by name
(`asked`) are the stage's `render_pages`, the recorded `render.pages` and the page each
open render finding names.

**At the base** (`at_base`): the pages of the open render findings marked `before`
are shot at the build's merge base with its target (the build's base where git gives
no single one), in a detached worktree made in the scratch folder for the run and
removed after it, into the set's `base` folder, `{root}` the detached worktree,
`{tip}` and `{since}` the merge base and `{shot_at}` `base`; the base index is checked
as any
and copied as `shots-B<n>-<head, 12 hex>-base.json`, and `render.ran` says `shot_at =
"base"`. A page whose test the base lacks is shot by the tip's test file over the base's
product code (`_lay_tip_tests`): for each page shot at the base, the test the tip's set
(the `index.json` of its tip set, `version` 1 and `at` `tip`) names for it, as a pytest
node id from its package's folder (`tests/test_x.py::test_y`), is found in the tip's tree
under the folder of one of that index's runs' packages; where the base lacks that file,
or the file lacks the test's function or class, the tip's file is written over the
detached worktree before the command runs, and each file so laid is said. A file whose
place in the detached worktree is a link, or whose folder there leads out of it by a link,
is not laid, and is said so: the base run goes on without it.

**The sets** live in the store `shots`, `<rounds data>/shots/<project>/<slug>/B<n>/<head,
12 hex>/` (`set_dir`). After each run the build keeps its two newest sets by their
`render.ran` lines and the folder just written, and the rest of its folders go.
`remove_sets` removes a build's whole folder when the build ends (finish and drop).
A folder that can't be removed is named with why and stays.

**The base pictures** (`asking_base`): an open render finding marked `before` asks for
them until its page is answered at the base by a run recorded after the first report
that marked it `before`. A clean run (exit 0, a valid index, `made_set`) that shot the
page (`is_base_set`) answers it once a render report lists the finding after that run;
one that names the page missing answers it at once, and the finding is new. A failed run
(a non-zero exit, a time-out or an invalid index) answers nothing.

**What comes next** at an owed step (`move`), for `next` to say, first that holds: a set
waits for the judge (the newest run at `T` took a set the judge reads and the newest
render verdict did not read `T`, or a set at the base of the page of a finding that
asks for base pictures is newer than the newest render verdict); the base pictures are
to be taken (an open finding asks for them), with a fix only for the open findings that
do not ask, and the base run that failed, when the newest since they were marked did; a fix is to be committed first (only open findings owe the
step and the newest render verdict read `T`, so shooting `T` again shows the same
pages); else the verb is to run.

**The owed item** (`owed_item`, `owed_question`): in a round whose flow has a `render`
step, a build whose commission recorded
render settings with `enabled` true and `command_set` false is judged by no one, so the
first such build under a repo key to finish with web files opens one question on the
project's list, `P<n>`, about `render.command:<key>`. Its web files are the paths the
recorded `render.paths` match among `git.changed_paths(B, T)`, `T` the finished tip and
`B` the one merge base of `T` and the `target_before` of the finish's merge action (the
build's base with no such action, no `target_before`, or no single merge base); the
target's head now is never read. A git read that fails opens nothing and says why.
`finishing` reads this before its write and appends the question in the write of
`finish.done`, before it, under the project's lock; once the project's log holds a
question about the key, in any state, no later build opens another.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from moxi import names

from . import builds, drift, findings, flows, folders, paths, places, pointers, questions
from . import stages
from . import settings as own
from . import state as states
from .errors import BadArgument, Refused, RoundsError, Unmet
from .gitreads import Git, GitError

#: The step's name.
RENDER = "render"
#: The event a run of the render command records.
RAN = "render.ran"
#: The field of a `render.ran` that says where its set was shot (`at` is the log's own
#: time of the line): the build's tip, or the base its pre-existing defects are read
#: against.
SHOT_AT = "shot_at"
AT_TIP = "tip"
AT_BASE = "base"
#: The render command's own placeholders, filled for it alone beside
#: `checking.PLACEHOLDERS`: the set's folder, the widths and dark widths, the pages
#: asked for by name, the cap of the shared-kit sample, `A`, the commit of the last
#: render verdict (the build's base with none), and where the set is shot (`tip` or
#: `base`), which the index gives as its `at`.
RENDER_PLACEHOLDERS = ("shots", "widths", "dark_widths", "pages", "max_pages", "since",
                       "shot_at")
#: The store of the sets, a folder of rounds' data directory.
SHOTS = "shots"
#: The set's index, the contract between a project's command and the judge.
INDEX_FILE = "index.json"
INDEX_VERSION = 1
#: The folder of a set that holds its base shots.
BASE_DIR = "base"
#: How many sets of an open build are kept.
KEPT_SETS = 2
#: The words each field of the index takes.
DATA_WORDS = ("fixture", "empty")
WHY_WORDS = ("changed", "shared", "named", "stage", "finding")
BAND_WORDS = ("shown", "hidden", "again")
THEME_WORDS = ("light", "dark")
#: The most tiles a shot's `files` holds.
MAX_TILES = 3
#: A run's output file in the build's scratch folder.
OUTPUT = "render-{n}.log"
#: The detached worktree a base run makes in the build's scratch folder.
BASE_WORKTREE = "render-base"


@dataclass(frozen=True)
class Owed:
    """What the owed rule reads of a build now: `owed`, whether the render step is
    owed at its tip, and `why`, in words, why it is or is not; `since`, `A`, the commit
    of the last render verdict, else the build's base (None for a build the rule is not
    read for); `commits`, the commits since `A` that owe it, newest first; `open`, the
    keys of its open render findings; `command`, whether the project's
    `render.command` is set now; and `touches`, the paths the recorded `render.paths`
    match among those the commits since the base change, read as the rule reads a
    commit."""

    owed: bool
    why: str
    since: str | None = None
    commits: tuple[str, ...] = ()
    open: tuple[str, ...] = ()
    command: bool = False
    touches: tuple[str, ...] = ()


def recorded(state: states.State, build: builds.Build) -> Mapping | None:
    """The render settings `build`'s commission recorded, or None where it recorded
    none."""
    found = next((event for event in state.history if event["n"] == build.n), {})
    render = found.get(RENDER)
    return render if isinstance(render, Mapping) else None


def out_of_scope(settings: Mapping | None) -> str | None:
    """Why a build whose commission recorded the render settings `settings` owes no
    render step whatever it changes, or None when the rule is read for it."""
    if settings is None:
        return "commissioned with no render settings"
    if not settings.get("enabled"):
        return "render.enabled was false at commission"
    if not settings.get("command_set"):
        return "the project set no render.command at commission"
    return None


def open_findings(state: states.State, build: builds.Build, *,
                  before: int | None = None) -> tuple[str, ...]:
    """The keys of `build`'s open render findings; with `before`, of those open at that
    line of the log."""
    return tuple(one.key for one in findings.of_build(state, build, before=before)
                 if one.step == RENDER and one.open)


def runs(state: states.State, build: builds.Build) -> tuple[dict, ...]:
    """Every `render.ran` of `build`, oldest first."""
    return tuple(event for event in state.history
                 if event.get("type") == RAN and event.get("stage") == build.stage
                 and findings.within(state, build, event.get("n")))


def is_empty_set(event: Mapping) -> bool:
    """Whether the `render.ran` `event` is an empty set at the tip: exit 0, a valid
    index that lists no page and no missing page."""
    return (event.get(SHOT_AT) == AT_TIP and event.get("exit_code") == 0
            and event.get("pages") == 0 and not event.get("missing")
            and not event.get("problems") and bool(event.get("tip")))


def is_base_set(event: Mapping, page: str | None) -> bool:
    """Whether the `render.ran` `event` is a set shot at the build's base that holds
    `page`: exit 0, an index with no problem that lists pages, and `page` not among its
    missing ones (each a page's name, or a mapping with its `page`). A run that took no
    set, or that could not shoot the page, shows nothing of the page at the base."""
    if page is None or not (event.get(SHOT_AT) == AT_BASE
                            and event.get("exit_code") == 0
                            and not event.get("problems") and event.get("pages")):
        return False
    return page not in _missing_pages(event)


def _missing_pages(event: Mapping) -> frozenset[str]:
    """The pages the `render.ran` `event`'s index names missing, each a page's name or
    a mapping with its `page`."""
    return frozenset(str(one.get("page")) if isinstance(one, Mapping) else str(one)
                     for one in event.get("missing") or ())


def last_verdict(state: states.State, build: builds.Build) -> tuple[int, str] | None:
    """The last render verdict of `build`, as `(its line, the commit it read)`: the
    newer of the newest render report's verdict and the newest empty set recorded
    while no render finding was open. None with neither."""
    found = []
    verdict = drift.newest_verdict(state, build, RENDER)
    if verdict is not None and verdict.n is not None and verdict.head:
        found.append((verdict.n, str(verdict.head)))
    for event in reversed(runs(state, build)):
        if is_empty_set(event) and not open_findings(state, build, before=event["n"]):
            found.append((event["n"], str(event["tip"])))
            break
    return max(found, default=None)


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def owed(state: states.State, build: builds.Build, git: Git, *, head: str | None,
         settings) -> Owed:
    """The owed rule for `build` at `head`, its tip, read from git (`git`, the repo's)
    and `settings`, the settings as read now. Raises `GitError` where git can't be
    read."""
    render = recorded(state, build)
    command = own.has_render_command(settings, build.repo)
    out = out_of_scope(render)
    if render is None or not render.get("enabled"):
        return Owed(owed=False, why=str(out), command=command)
    globs = tuple(str(one) for one in render.get("paths") or ())
    changed: dict[str, frozenset[str] | None] = {}

    target = git.branch(build.target)

    def own_change(commit: str) -> frozenset[str] | None:
        # A commit's own change, against its first parent; a root commit has none to
        # read against, so it owes. A merge of the target changes only the paths
        # where its tree differs from the target's side as well.
        parents = git.parents(commit)
        if not parents:
            return None
        found = git.changed_paths(parents[0], commit)
        theirs = [one for one in parents[1:]
                  if target is not None and git.is_ancestor(one, target)]
        for one in theirs:
            found &= git.changed_paths(one, commit)
        return found

    def owes(commit: str) -> bool:
        if commit not in changed:
            changed[commit] = own_change(commit)
        found = changed[commit]
        return found is None or any(drift.is_shared(path, globs) for path in found)

    touches: tuple[str, ...] = ()
    if head is not None and _readable(git, build.base, head):
        line = git.between(build.base, head, first_parent=True)
        touches = tuple(sorted({path for commit in line if owes(commit)
                                for path in changed[commit] or ()
                                if drift.is_shared(path, globs)}))
    if out is not None:
        return Owed(owed=False, why=out, command=command, touches=touches)
    last = last_verdict(state, build)
    since = build.base if last is None else last[1]
    opened = open_findings(state, build)
    said = [] if not opened else [
        f"{_plural(len(opened), 'render finding')} open: {', '.join(opened)}"]

    def answer(*, owed_: bool, commits: tuple[str, ...] = ()) -> Owed:
        return Owed(owed=owed_, why="; ".join(said), since=since, commits=commits,
                    open=opened, command=command, touches=touches)

    if head is None:
        said.append(f"{build.stage} has no tip to read")
        return answer(owed_=True)
    if since != head and not _readable(git, since, head):
        said.append(f"{since[:12]} is not on {build.stage}'s line to {head[:12]}, so the "  # noqa: MX7 -- since is a commit
                    "commits since the last render verdict can't be read")
        return answer(owed_=True)
    commits = () if since == head else tuple(git.between(since, head, first_parent=True))
    stage = stages.find(state, build.stage)
    pages = tuple(stage.render_pages) if stage is not None else ()
    owing = commits if pages else tuple(one for one in commits if owes(one))
    if owing:
        what = (f"{build.stage} names pages ({', '.join(pages)})" if pages
                else "each changes a path render.paths matches")
        said.append(f"{_plural(len(owing), 'commit')} since {since[:12]}: {what}")  # noqa: MX7 -- since is a commit
    elif not said:
        said.append(f"the last render verdict read {head[:12]}" if since == head
                    else f"no commit since {since[:12]} changes a path render.paths "  # noqa: MX7 -- since is a commit
                    "matches")
    return answer(owed_=bool(owing or opened), commits=owing)


def _readable(git: Git, since: str, head: str) -> bool:
    """Whether git holds both commits and `since` is `head` or an ancestor of it."""
    return (set(git.present([since, head])) == {since, head}
            and git.is_ancestor(since, head))


def logged(state: states.State, build: builds.Build) -> Owed:
    """The owed rule as the log alone reads it, for counting time with no read of git:
    owed while a render finding is open, or while the newest `render.ran` at the tip
    that holds pages is newer than the newest render verdict. The command reads as set,
    so the row waits on nothing the log can't say."""
    out = out_of_scope(recorded(state, build))
    if out is not None:
        return Owed(owed=False, why=out, command=True)
    opened = open_findings(state, build)
    if opened:
        return Owed(owed=True, why=f"{_plural(len(opened), 'render finding')} open: "
                    f"{', '.join(opened)}", open=opened, command=True)
    shot = [event for event in runs(state, build)
            if event.get(SHOT_AT) == AT_TIP and event.get("pages")]
    verdict = drift.newest_verdict(state, build, RENDER)
    if shot and (verdict is None or verdict.n is None or shot[-1]["n"] > verdict.n):
        tip = str(shot[-1].get("tip"))[:12]
        return Owed(owed=True, why=f"the set at {tip} waits for its judge", command=True)
    return Owed(owed=False, command=True,
                why="no set waits for its judge and no render finding is open")


# -- what comes next ------------------------------------------------------------------

#: What comes next at an owed render step: the judge reads a set, the base pictures are
#: taken, a fix is committed first, or the verb runs.
JUDGE, BASE_RUN, FIX, RUN = "judge", "base", "fix", "run"


@dataclass(frozen=True)
class Move:
    """What comes next at a build's owed render step (`what`, one of `JUDGE`,
    `BASE_RUN`, `FIX` and `RUN`): for `JUDGE` the `render.ran` whose set the judge
    reads; for `BASE_RUN` the keys of the open findings marked `before` that still ask
    for pictures of the base (`before`, `asking_base`), of those a fix is for (`fix`),
    and the base run that failed since they were marked, when the newest one did
    (`failed`); for `FIX` the keys of the open findings (`fix`)."""

    what: str
    run: Mapping | None = None
    before: tuple[str, ...] = ()
    fix: tuple[str, ...] = ()
    failed: Mapping | None = None


def newest_set(state: states.State, build: builds.Build, *,
               at: str = AT_TIP) -> Mapping | None:
    """The newest `render.ran` of `build` shot `at` the tip or the base that took a
    set, or None."""
    return next((event for event in reversed(runs(state, build))
                 if event.get(SHOT_AT) == at and made_set(event)), None)


def move(state: states.State, build: builds.Build, owed_: Owed,
         tip: str | None) -> Move:
    """What comes next at `build`'s render step, owed as `owed_` reads it at `tip`
    (the module's docstring says the order)."""
    verdict = drift.newest_verdict(state, build, RENDER)
    verdict_n = -1 if verdict is None or verdict.n is None else verdict.n
    read_tip = verdict is not None and tip is not None and verdict.head == tip
    every = runs(state, build)
    at_tip = next((event for event in reversed(every)
                   if event.get(SHOT_AT) == AT_TIP and event.get("tip") == tip), None)
    if (at_tip is not None and made_set(at_tip) and not read_tip
            and not (is_empty_set(at_tip)
                     and not open_findings(state, build, before=at_tip["n"]))):
        return Move(JUDGE, run=at_tip)
    asking = _asking(state, build)
    at_base = next((event for event in reversed(every)
                    if event["n"] > verdict_n
                    and any(is_base_set(event, one.page) for one in asking)), None)
    if at_base is not None:
        return Move(JUDGE, run=at_base)
    if asking:
        before = tuple(one.key for one in asking)
        since = min((one.marked for one in asking if one.marked is not None), default=None)
        last = next((event for event in reversed(every)
                     if event.get(SHOT_AT) == AT_BASE), None)
        failed = (last if last is not None and since is not None and last["n"] > since
                  and not made_set(last) else None)
        return Move(BASE_RUN, before=before, failed=failed,
                    fix=tuple(one for one in owed_.open if one not in before))
    if owed_.open and not owed_.commits and read_tip:
        return Move(FIX, fix=owed_.open)
    return Move(RUN)


# -- the pages a run asks for ----------------------------------------------------------

def _listed(state: states.State, build: builds.Build) -> dict[str, tuple[str | None, bool]]:
    """Each render finding's id with the page its reports name (the newest that names
    one) and whether a report listing it marked it `before`, as the verdict events keep
    them."""
    found: dict[str, tuple[str | None, bool]] = {}
    for verdict in findings.verdicts_of(state, build):
        for entry in verdict.findings:
            id_ = entry.get("id")
            if not isinstance(id_, str):
                continue
            page, before = found.get(id_, (None, False))
            named = entry.get("page")
            found[id_] = (named if isinstance(named, str) and named else page,
                          before or entry.get("before") is True)
    return found


def finding_pages(state: states.State, build: builds.Build, *,
                  before: bool = False) -> tuple[str, ...]:
    """The pages `build`'s open render findings name, each once, in the order raised;
    with `before`, of those marked `before` alone."""
    listed = _listed(state, build)
    pages = []
    for one in findings.of_build(state, build):
        if one.step != RENDER or not one.open:
            continue
        page, marked = listed.get(one.id, (None, False))
        if page is not None and (marked or not before):
            pages.append(page)
    return tuple(dict.fromkeys(pages))


@dataclass(frozen=True)
class _Asking:
    """An open render finding marked `before` that asks for base pictures: its key, the
    page it names and the line of the first report that marked it `before`."""

    key: str
    page: str | None
    marked: int | None


def _asking(state: states.State, build: builds.Build) -> tuple[_Asking, ...]:
    """`build`'s open render findings marked `before` whose page no base run has
    answered (the module's docstring says how one does)."""
    listed = _listed(state, build)
    bases = [event for event in runs(state, build)
             if event.get(SHOT_AT) == AT_BASE and made_set(event)]
    reports = [verdict for verdict in findings.verdicts_of(state, build)
               if findings.step_of(verdict) == RENDER and verdict.n is not None]
    asking = []
    for one in findings.of_build(state, build):
        page, before = listed.get(one.id, (None, False))
        if not (one.step == RENDER and one.open and before):
            continue
        marked = next((verdict.n for verdict in reports
                       if any(entry.get("id") == one.id and entry.get("before") is True
                              for entry in verdict.findings)), None)
        if marked is None or not any(
                _answers(event, page, one.id, reports) for event in bases
                if event["n"] > marked):
            asking.append(_Asking(one.key, page, marked))
    return tuple(asking)


def _answers(event: Mapping, page: str | None, id_: str, reports) -> bool:
    """Whether the clean base run `event` answers the page `page` of the finding `id_`:
    it names the page missing, or it shot the page and a render report among `reports`
    listed the finding after it."""
    if page is not None and page in _missing_pages(event):
        return True
    return is_base_set(event, page) and any(
        verdict.n > event["n"] and any(entry.get("id") == id_ for entry in verdict.findings)
        for verdict in reports)


def asking_base(state: states.State, build: builds.Build) -> tuple[str, ...]:
    """The keys of `build`'s open render findings marked `before` that still ask for
    pictures of the base (the module's docstring says until when)."""
    return tuple(one.key for one in _asking(state, build))


def asked(state: states.State, build: builds.Build, render: Mapping | None) -> tuple[str, ...]:
    """The pages a run at the tip asks for by name, each once: the stage's
    `render_pages`, the recorded `render.pages`, then the page each open render finding
    names."""
    stage = stages.find(state, build.stage)
    named = [*(stage.render_pages if stage is not None else ()),
             *((render or {}).get("pages") or ()), *finding_pages(state, build)]
    return tuple(dict.fromkeys(str(one) for one in named))


# -- the owed item ----------------------------------------------------------------------

#: What the question a finish opens for a repo key with no render command is about,
#: before the key: `render.command:<key>`.
ABOUT = "render.command:"
#: The address of the render index's contract, the rounds README's heading `The render
#: index` in Moxi's public repository; the owed question's one reference.
CONTRACT = (f"https://github.com/{names.repo(paths.MODULE)}/blob/main/packages/rounds/"
            "README.md#the-render-index")
#: The most web files the owed question names; the commit holds the rest.
NAMED_FILES = 20
#: What the owed question says of its pages when nothing names them.
NO_PAGES = ("not named: with no render command nothing ties a file to its page, and the "
            "stage names no render_pages")


@dataclass(frozen=True)
class OwedItem:
    """What a finish of `build` at `tip` reads for the owed item before its write: the
    repo `key` it asks for, the web `files` the build brings, and `problem`, why they
    could not be read (then no question is opened)."""

    build: builds.Build
    tip: str
    key: str
    files: tuple[str, ...] = ()
    problem: str | None = None


def owed_item(state: states.State, build: builds.Build, git: Git, *, tip: str,
              target_before: str | None) -> OwedItem | None:
    """The owed item of `build` finished at `tip`, `target_before` being that of the
    finish's merge action in state `ok` or `found` (None with no such action). None
    when the round's flow has no `render` step (`flows.has`), or the build's commission
    recorded no render settings, `enabled` false or a render command: no question is
    asked for it."""
    if not flows.has(state.steps, RENDER):
        return None
    render = recorded(state, build)
    if render is None or not render.get("enabled") or render.get("command_set"):
        return None
    globs = tuple(str(one) for one in render.get("paths") or ())
    try:
        bases = () if target_before is None else git.merge_bases(tip, target_before)
        base = bases[0] if len(bases) == 1 else build.base
        found = git.changed_paths(base, tip)
    except GitError as exc:
        return OwedItem(build, tip, build.repo, problem=exc.reason)
    files = tuple(sorted(path for path in found if drift.is_shared(path, globs)))
    return OwedItem(build, tip, build.repo, files=files)


def asking_for(project_state: states.State, key: str) -> states.Question | None:
    """The question of the project's log about `key`'s render command, in any state,
    or None."""
    return next((one for one in project_state.questions if one.about == ABOUT + key),
                None)


def owed_question(state: states.State, project_state: states.State, item: OwedItem, *,
                  name: str, by: str, at: str) -> dict | None:
    """The fields of the `question.asked` that opens the owed item on the project's
    log as `project_state` reads it, numbered there; None when the item has no web
    files or the log holds a question about its key, whatever its state. `state` is
    the round's, for the stage's `render_pages`; `name` is the round's."""
    if not item.files or asking_for(project_state, item.key) is not None:
        return None
    build, key = item.build, item.key
    shown = list(item.files[:NAMED_FILES])
    more = len(item.files) - len(shown)
    files = ", ".join(shown) + ("" if more <= 0 else f" and {more} more")
    stage = stages.find(state, build.stage)
    named = [*(stage.render_pages if stage is not None else ()),
             *((recorded(state, build) or {}).get("pages") or ())]
    pages = ", ".join(dict.fromkeys(str(one) for one in named)) or NO_PAGES
    text = (f"{key} sets no render.command, so no agent looked at the pages of {name} "
            f"{build.stage}, finished at {item.tip[:12]}, which changed {files} (pages: "
            f"{pages}); should {key} get a render command that writes the index.json "
            f"contract ({CONTRACT}), or should its render judge be turned off?")
    return {"id": questions.next_id("P", project_state), "text": text,
            "from": pointers.build_origin(build.stage, item.tip),
            "blocks": questions.stored(questions.NONE), "state": questions.OPEN,
            "asked_by": by, "asked_at": at,
            "options": {"command": f"Write {key} a shot command that writes the "
                                   f"index.json contract and set projects.{key}.render."
                                   "command",
                        "off": f"Set projects.{key}.render.enabled = false, so its "
                               "builds are not judged and warn no more"},
            "see": [CONTRACT], "about": ABOUT + key}


def owed_said(item: OwedItem | None, *, project: str, asked: Mapping | None,
              project_state: states.State) -> str | None:
    """What a finish says of its owed item: the question it `asked`, the one already
    asking for the key on the project's log as `project_state` read it, why the files
    could not be read, or None for nothing to say."""
    if item is None:
        return None
    if item.problem is not None:
        return f"the owed item could not be read: {item.problem}"
    if asked is not None:
        return f"opened {project}:{asked['id']}"
    found = None if not item.files else asking_for(project_state, item.key)
    if found is None:
        return None
    return f"{project}:{found.id} already asks for a render command for {item.key}"


# -- the store -------------------------------------------------------------------------

def store_dir(env=None) -> Path:
    """The store of the sets, DATA/rounds/shots."""
    return paths.data_dir(env) / SHOTS


def build_dir(project: str, slug: str, stage: str, env=None) -> Path:
    """The folder of every set of the build of `stage` in the round `project/slug`."""
    return store_dir(env) / project / slug / stage


def set_dir(project: str, slug: str, stage: str, head: str, env=None) -> Path:
    """The folder of the build's set at `head`: `<build's folder>/<head, 12 hex>`."""
    return build_dir(project, slug, stage, env) / head[:12]


def copy_name(stage: str, head: str, *, base: bool = False) -> str:
    """The name of a set's index copy in the round's folder."""
    return f"shots-{stage}-{head[:12]}{'-base' if base else ''}.json"


def command_of(settings, repo: str) -> list[str] | None:
    """The words of the project `repo`'s `render.command`, `{memory_mib}` and `{workers}`
    filled from the same table as a check's are (`settings.fill_figures`); None when it
    sets none."""
    table = own.project_table(settings, repo).get(own.RENDER_KEY)
    words = table.get("command") if isinstance(table, Mapping) else None
    if not isinstance(words, list) or not words:
        return None
    return own.fill_figures(words, table)


def fill(words: Sequence[str], values: Mapping[str, str]) -> list[str]:
    """`words` with each placeholder of `checking.PLACEHOLDERS` and
    `RENDER_PLACEHOLDERS` replaced by its value in `values`. Text in braces that is no
    placeholder, or one `values` lacks, is kept."""
    from . import checking

    return checking.fill(words, values, also=RENDER_PLACEHOLDERS)


def _remove(place: Path, store: Path):
    """Remove `place`, a folder under `store`: `(removed, kept)`, each a tuple, the
    folder in one of them, or in neither when it is not there."""
    from . import removal

    if not place.exists():
        return (), ()
    try:
        under = place.resolve().is_relative_to(store.resolve()) and (
            place.resolve() != store.resolve())
    except OSError as exc:
        under, why = False, f"it can't be read: {exc}"
    else:
        why = f"it is not under the shots store {store}"
    if not under:
        return (), (removal.Kept(place, "removal", why, kind=SHOTS),)
    try:
        shutil.rmtree(place)
    except OSError as exc:
        return (), (removal.Kept(place, "removal", f"it could not be removed: {exc}",
                                 kind=SHOTS),)
    return (place,), ()


def remove_sets(project: str, slug: str, stage: str, *, env=None):
    """Remove every set of the build of `stage` in the round `project/slug`, its whole
    folder in the store, once the build has ended: `(removed, kept)`, the folder removed,
    or the folder kept as a `removal.Kept` with why. Nothing is done when there is no
    such folder."""
    return _remove(build_dir(project, slug, stage, env), store_dir(env))


def made_set(event: Mapping) -> bool:
    """Whether the `render.ran` `event` took a set: exit 0 and an index with no
    problem."""
    return (event.get("exit_code") == 0 and not event.get("problems")
            and event.get("pages") is not None)


def _prune(state: states.State, build: builds.Build, here: Path, *, env=None):
    """Keep the build's two newest sets at the tip, by their `render.ran` lines, and
    `here`, the folder just written; remove the rest of the build's folders."""
    where = here.parent
    newest: list[Path] = []
    for event in reversed(runs(state, build)):
        if event.get(SHOT_AT) == AT_TIP and made_set(event) and event.get("folder"):
            place = Path(places.expand_home(str(event["folder"]))).resolve()
            if place not in newest:
                newest.append(place)
    kept = {here.resolve(), *newest[:KEPT_SETS]}
    removed, left = [], []
    try:
        there = [one for one in where.iterdir() if one.is_dir()]
    except OSError:
        return (), ()
    for one in sorted(there):
        if one.resolve() in kept:
            continue
        gone, stays = _remove(one, store_dir(env))
        removed += gone
        left += stays
    return tuple(removed), tuple(left)


# -- the index -------------------------------------------------------------------------

@dataclass(frozen=True)
class Expected:
    """What a run's index must say: the `round` and `stage`, the commit it ran at
    (`head`), `since`, where it was shot (`at`), the widths it was asked for and the
    pages asked for by name."""

    round: str
    stage: str
    head: str
    since: str
    at: str
    widths: tuple[int, ...]
    dark_widths: tuple[int, ...]
    pages: tuple[str, ...]


def _file_problem(shots_dir: Path, name: object) -> str | None:
    if not isinstance(name, str) or not name:
        return f"names a file that is {name!r}, not a file's name"
    path = PurePosixPath(name)
    if (path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name):
        return f"names {name}, which is not a relative path in the set's folder"
    if not name.endswith(".png"):
        return f"names {name}, which does not end .png"
    if not (shots_dir / name).is_file():
        return f"names {name}, which is not in the set's folder"
    return None


def _word(where: str, key: str, value: object, words: Sequence[str]) -> str | None:
    if value not in words:
        return f"{where} has the {key} {value!r}, which is not one of {', '.join(words)}"
    return None


def _shot_problems(shots_dir: Path, where: str, shot: object, expected: Expected,
                   *, clipped: bool = False) -> list[str]:
    if not isinstance(shot, Mapping):
        return [f"{where} is not an object"]
    said = []
    width = shot.get("width")
    if width not in (*expected.widths, *expected.dark_widths) or isinstance(width, bool):
        said.append(f"{where} has the width {width!r}, which is in neither widths nor "
                    "dark_widths")
    said += [one for one in (_word(where, "band", shot.get("band"), BAND_WORDS),
                             _word(where, "theme", shot.get("theme"), THEME_WORDS))
             if one is not None]
    if clipped:
        return said
    has_files, has_same = "files" in shot, "same_as" in shot
    if has_files == has_same:
        said.append(f"{where} has {'both files and same_as' if has_files else 'neither files nor same_as'}")
    elif has_files:
        files = shot.get("files")
        if not isinstance(files, list) or not 1 <= len(files) <= MAX_TILES:
            said.append(f"{where} has files that are not a list of 1 to {MAX_TILES} names")
        else:
            said += [f"{where} {one}" for one in (_file_problem(shots_dir, name)
                                                  for name in files) if one is not None]
    else:
        problem = _file_problem(shots_dir, shot.get("same_as"))
        if problem is not None:
            said.append(f"{where}'s same_as {problem}")
    return said


def index_problems(shots_dir: Path, expected: Expected) -> tuple[dict | None, list[str]]:
    """Read the index in the set's folder `shots_dir` and check it against `expected`:
    the index as read (None when it is not a JSON object) and what is wrong with it,
    empty for a valid one. Keys the checks don't name are kept and not read."""
    path = shots_dir / INDEX_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, [f"the command wrote no {INDEX_FILE} in {shots_dir}"]
    except (OSError, UnicodeDecodeError) as exc:
        return None, [f"{path} can't be read: {exc}"]
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, [f"{INDEX_FILE} is not JSON: {exc}"]
    if not isinstance(data, dict):
        return None, [f"{INDEX_FILE} is not a JSON object"]
    if data.get("version") != INDEX_VERSION or isinstance(data.get("version"), bool):
        return data, [f"{INDEX_FILE} is version {data.get('version')!r}, not "
                      f"{INDEX_VERSION}"]
    said = [f"its {key} is {data.get(key)!r}, not {getattr(expected, key)!r}"
            for key in ("round", "stage", "head", "since", "at")
            if data.get(key) != getattr(expected, key)]
    pages = data.get("pages")
    if not isinstance(pages, list):
        said.append("its pages is not a list")
        pages = []
    missing = data.get("missing", [])
    if not isinstance(missing, list):
        said.append("its missing is not a list")
        missing = []
    names: list[str] = []
    stems: list[str] = []
    for k, page in enumerate(pages, 1):
        where = f"page {k}"
        if not isinstance(page, Mapping):
            said.append(f"{where} is not an object")
            continue
        name, stem = page.get("page"), page.get("stem")
        if not isinstance(name, str) or not name:
            said.append(f"{where} has no page name")
        else:
            where = f"the page {name}"
            if name in names:
                said.append(f"the page {name} is listed twice")
            names.append(name)
        if not isinstance(stem, str) or not stem:
            said.append(f"{where} has no stem")
        elif stem in stems:
            said.append(f"the stem {stem} is listed twice")
        else:
            stems.append(stem)
        said += [one for one in (_word(where, "data", page.get("data"), DATA_WORDS),
                                 _word(where, "why", page.get("why"), WHY_WORDS))
                 if one is not None]
        shots = page.get("shots", [])
        if not isinstance(shots, list):
            said.append(f"{where} has shots that are not a list")
            shots = []
        for n, shot in enumerate(shots, 1):
            said += _shot_problems(shots_dir, f"{where}'s shot {n}", shot, expected)
        clipped = page.get("clipped", [])
        if not isinstance(clipped, list):
            said.append(f"{where} has clipped that is not a list")
            clipped = []
        for n, one in enumerate(clipped, 1):
            said += _shot_problems(shots_dir, f"{where}'s clipped read {n}", one, expected,
                                   clipped=True)
    gone = []
    for k, one in enumerate(missing, 1):
        if not isinstance(one, Mapping) or not isinstance(one.get("page"), str):
            said.append(f"missing entry {k} names no page")
            continue
        if one["page"] in gone or one["page"] in names:
            said.append(f"the page {one['page']} is listed twice")
        gone.append(one["page"])
    said += [f"the page {page} was asked for and is in neither pages nor missing"
             for page in expected.pages if page not in names and page not in gone]
    return data, said


# -- the verb --------------------------------------------------------------------------

@dataclass(frozen=True)
class Rendered:
    """What a run of the render command did: the round `name` and `stage`, where it
    was shot (`shot_at`), the build's tip `tip` and the commit it ran at (`head`, the
    merge base for a base run), the argv, its exit code (None when ended at its time
    limit), duration and output file, the set's folder `shots_dir`, the `copy` of its index in
    the round's folder (None with no set), the `pages` its index lists (None with no
    set), its `missing` and the index's `problems`, whether it is an `empty` set, the
    folders it `removed` and those it `kept` though they were to go, the `event`
    written, the after-append callbacks that `failed`, and its memory cap's figure and
    end (`cap`, as `checking.cap_fields` gives them; empty for a run with no cap)."""

    name: str
    stage: str
    shot_at: str
    tip: str
    head: str
    argv: tuple[str, ...]
    exit_code: int | None
    duration_s: float
    output: Path
    shots_dir: Path
    copy: Path | None
    pages: int | None
    missing: tuple = ()
    problems: tuple[str, ...] = ()
    empty: bool = False
    removed: tuple[Path, ...] = ()
    kept: tuple = ()
    event: dict = field(default_factory=dict)
    failed: tuple = ()
    cap: Mapping = field(default_factory=dict)

    @property
    def has_set(self) -> bool:
        """Whether the run took a set: exit 0 and a valid index."""
        return self.exit_code == 0 and not self.problems and self.pages is not None


@dataclass
class _Look:
    unmet: list
    build: builds.Build | None = None
    worktree: Path | None = None
    scratch: Path | None = None
    root: Path | None = None
    tip: str | None = None
    base: str | None = None
    words: list[str] | None = None
    render: Mapping | None = None
    since: str | None = None
    pages: tuple[str, ...] = ()
    scratch_line: str = ""


def _look(view, *, name: str, stage: str, at_base: bool, settings) -> _Look:
    """What step 1 reads under the round's lock, and every condition that does not
    hold."""
    from . import checking, open_builds, private_files, skips

    found = _Look(unmet=[])
    state = view.state
    show = f"moxi rounds show {name}"
    build = builds.current(state, stage)
    if build is None or build.ended is not None or state.status != states.OPEN:
        how = ("was never commissioned" if build is None
               else f"has no open build: its last one is {build.ended}"
               if build.ended is not None else "is in a round that has ended")
        found.unmet.append(Unmet(f"{stage} of {name} {how}, so there is nothing to shoot",
                                 show))
        return found
    found.build = build
    found.render = recorded(state, build)
    found.words = command_of(settings, build.repo)
    if found.words is None:
        found.unmet.append(Unmet(
            f"projects.{build.repo}.render.command is not set, so no set can be taken",
            f"set projects.{build.repo}.render.command in "
            f"{paths.LAYOUT.config_file()}, or the operator's skip: moxi rounds rule "
            f"{name} {skips.item(RENDER, stage)} --record PTR"))
    commissioned = checking.commission_of(state, build)
    worktree = Path(places.expand_home(commissioned.get("worktree") or ""))
    scratch = Path(places.expand_home(commissioned.get("scratch") or ""))
    if not places.made_here(commissioned, unrecorded_is_here=True):
        found.unmet.append(Unmet(
            f"the worktree of {stage} was made on {commissioned.get('host')}, and the "
            "render command runs in it there",
            f"run moxi rounds render on {commissioned.get('host')}"))
        return found
    if not commissioned.get("worktree") or not worktree.is_dir():
        found.unmet.append(Unmet(f"the worktree {worktree} of {stage} is not there", show))
        return found
    from . import commissioning

    found.scratch_line = commissioning._restore_scratch(
        commissioned, scratch, name=name, stage=stage, repo=build.repo,
        branch=build.branch, again=f"moxi rounds render {name} {stage}")
    if not commissioned.get("scratch") or not scratch.is_dir():
        found.unmet.append(Unmet(
            f"the scratch folder {scratch} of {stage}, where a run's output goes, is not "
            "there", show))
    found.worktree, found.scratch = worktree, scratch
    try:
        _key, root = folders.root(build.repo)
    except RoundsError as exc:
        found.unmet.append(Unmet(exc.reason, exc.fix or "moxi projects list"))
        return found
    found.root = Path(root)
    git = Git(root)
    try:
        here = Git(worktree)
        checked = here.checked_out()
        if checked != build.branch:
            found.unmet.append(Unmet(
                f"the worktree {worktree} has {checked or 'a detached head'} checked out, "
                f"not {build.branch}, the branch of {stage}",
                f"git -C {worktree} switch {build.branch}"))
        if here.has_changes():
            found.unmet.append(Unmet(
                f"the worktree {worktree} holds changes not committed, and a set is shot "
                "of a commit", "commit them, or put them away, then run it again"))
        tip = git.branch(build.branch)
        if tip is None:
            found.unmet.append(Unmet(f"the branch {build.branch} of {stage} is not in "
                                     f"{build.repo}", show))
            return found
        found.tip = tip
        read = open_builds.of_round(name, [build.repo], settings=settings).get(stage)
        if read is None or read.problem is not None or read.status is None:
            why = ("its state can't be read" if read is None or read.problem is None
                   else read.problem.reason)
            found.unmet.append(Unmet(f"whether {stage} has work is not known: {why}",
                                     show))
        elif read.status.state not in checking.WITH_WORK:
            found.unmet.append(Unmet(
                f"{stage} has no work to shoot: it reads {read.status.state} "
                f"({read.status.why})", f"commit the work on {build.branch}, then run it"))
        target_head = git.branch(build.target)
        held = private_files.private_paths(settings, build.repo,
                                           commissioned.get("brought"))
        if held and target_head is not None:
            held = private_files.held(git, held, tip, target_head)
            if held:
                reason, fix = private_files.words(held, repo=build.repo,
                                                  target=build.target, round_name=name)
                found.unmet.append(Unmet(reason, fix))
        is_owed = owed(state, build, git, head=tip, settings=settings)
        bases = () if target_head is None else git.merge_bases(tip, target_head)
    except GitError as exc:
        found.unmet.append(Unmet(exc.reason, exc.fix or show))
        return found
    if not is_owed.owed:
        found.unmet.append(Unmet(
            f"{stage} owes no render step at {tip[:12]}: {is_owed.why}", show))
        return found
    found.since = is_owed.since or build.base
    if at_base:
        found.base = bases[0] if len(bases) == 1 else build.base
        found.pages = finding_pages(state, build, before=True)
        if not found.pages:
            found.unmet.append(Unmet(
                f"no open render finding of {stage} is marked before = true, so no page "
                "is shot at its base", f"moxi rounds render {name} {stage}"))
    else:
        found.pages = asked(state, build, found.render)
    return found


def _output_file(scratch: Path) -> Path:
    """The run's output file in the scratch folder: `render-<n>.log`, `n` one above
    the highest there."""
    pattern = re.compile(r"render-([0-9]+)\.log")
    taken = [int(match.group(1)) for one in scratch.iterdir()
             if (match := pattern.fullmatch(one.name))]
    return scratch / OUTPUT.format(n=max(taken, default=0) + 1)


def _widths(found: _Look, key: str, settings) -> tuple[int, ...]:
    given = (found.render or {}).get(key)
    if not isinstance(given, list):
        given = own.render_settings(settings, found.build.repo)[key]
    return tuple(int(one) for one in given)


def _clear_set(shots_dir: Path, *, at_base: bool) -> None:
    """Empty the set's folder `shots_dir` for a run, making it where it is not there:
    the base's folder whole, or the tip's all but its base folder."""
    if shots_dir.exists():
        if at_base:
            shutil.rmtree(shots_dir)
        else:
            for one in shots_dir.iterdir():
                if one.name == BASE_DIR:
                    continue
                if one.is_dir():
                    shutil.rmtree(one)
                else:
                    one.unlink()
    shots_dir.mkdir(parents=True, exist_ok=True)


#: A test's or its class's name in a pytest node id: what follows `::`, its parameters cut.
_NODE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _holds(text: str, names: Sequence[str]) -> bool:
    """Whether the test file's `text` holds a `def` or `class` of each of `names`."""
    for name in names:
        bare = _NODE_NAME.match(name)
        if bare is None or re.search(rf"^[ \t]*(?:async[ \t]+)?(?:def|class)[ \t]+"
                                     rf"{re.escape(bare.group(0))}\b", text,
                                     re.MULTILINE) is None:
            return False
    return True


def _inside(place: Path, target: Path) -> bool:
    """Whether a file written at `target` stays in the folder `place`: `target` is no
    link, and its parent folder, links followed, lies under `place`'s own."""
    if target.is_symlink():
        return False
    try:
        return target.parent.resolve().is_relative_to(place.resolve())
    except (OSError, RuntimeError):
        return False


def _lay_tip_tests(root: Path, place: Path, *, tip: str, base: str, tip_index: Path,
                   pages: Sequence[str]) -> tuple[list[str], list[str]]:
    """Write into the detached worktree `place`, checked out at `base` from the repo at
    `root`, each test file of `tip` that the tip's set's index `tip_index` names for one
    of `pages` and that the base lacks, or holds without the test (the module's
    docstring says how one is found). A file so replaced is the tip's whole, so the
    base's other tests in it are then the tip's versions too. A file whose place in
    the worktree is a link, or whose folder there leads out of `place` by a link, is
    not written. The repo paths written and those refused, each in order; nothing
    where the index can't be read or is not a tip's."""
    laid: list[str] = []
    refused: list[str] = []
    try:
        index = json.loads(tip_index.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return laid, refused
    if not isinstance(index, dict) or index.get("version") != INDEX_VERSION \
            or index.get("at") != AT_TIP:
        return laid, refused
    packages = [str(run["package"]) for run in index.get("runs") or ()
                if isinstance(run, Mapping) and isinstance(run.get("package"), str)
                and run["package"] and "/" not in run["package"]]
    tests = {record["page"]: record["test"] for record in index.get("pages") or ()
             if isinstance(record, Mapping) and isinstance(record.get("page"), str)
             and isinstance(record.get("test"), str)}
    git = Git(root)
    listed: list[str] | None = None
    for page in pages:
        file_part, *test_names = str(tests.get(page) or "").split("::")
        parts = file_part.split("/")
        if not test_names or not file_part.endswith(".py") or any(
                part in ("", ".", "..") for part in parts):
            continue
        if listed is None:
            try:
                listed = git._run("ls-tree", "-r", "--name-only", "-z", tip)[1].split("\0")
            except GitError:
                return laid, refused
        found = [path for path in listed for package in dict.fromkeys(packages)
                 if path == f"{package}/{file_part}"
                 or path.endswith(f"/{package}/{file_part}")]
        if len(found) != 1 or found[0] in laid or found[0] in refused:
            continue
        path = found[0]
        answer = git.answer("cat-file", "blob", f"{base}:{path}")
        if answer.code == 0 and _holds(answer.out.decode("utf-8", "replace"), test_names):
            continue
        try:
            data = git._bytes("cat-file", "blob", f"{tip}:{path}")
        except GitError:
            continue
        target = place.joinpath(*PurePosixPath(path).parts)
        if not _inside(place, target):
            refused.append(path)
            continue
        from moxi import files

        files.atomic_write(target, data, mode=0o644)
        laid.append(path)
    return laid, refused


def _drop_worktree(root: Path, place: Path) -> None:
    """Remove the detached worktree at `place` of the repo at `root`, whatever is in
    it."""
    try:
        Git(root)._run("worktree", "remove", "--force", str(place))
    except GitError:
        shutil.rmtree(place, ignore_errors=True)
        try:
            Git(root)._run("worktree", "prune")
        except GitError:
            pass


def render(name: str, stage: str, *, by: str, at_base: bool = False,
           max_pages: int | None = None, settings=None, wait: bool = True,
           say: Callable[[str], None] | None = None, wait_s: float | None = None,
           at: str | None = None, env=None) -> Rendered:
    """Run the project's render command for the build of `stage` in the round `name`
    at its tip, and record the run (the module's docstring says how); with `at_base`,
    shoot the pages of its open `before` findings at its merge base instead.
    `max_pages` is the sample's cap for this run, in place of the recorded one.
    `wait` says whether to wait for a place of the machine's check lock while none can be
    taken, and `say` gets the waiting lines and, at the base, the line naming the tip's
    test files laid over it.

    Raises `BadArgument` for no stage or a cap below 0; what `folders.home` raises for
    a round that can't be found; and `Refused` with every condition that does not hold
    before the run, and with what changed during it, in which case nothing is
    recorded."""
    from . import check_line, checking, write

    if not isinstance(stage, str) or not stage.strip():
        raise BadArgument("no stage is named, so no build is known to shoot",
                          f"moxi rounds render {name} B<n>")
    if max_pages is not None and (isinstance(max_pages, bool) or max_pages < 0):
        raise BadArgument(f"{max_pages!r} is no cap of pages",
                          "give --max-pages a whole number, 0 or more")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    where = write.Where(home.project, home.rounds_dir, slug)
    again = f"moxi rounds render {name} {stage}" + (" --at base" if at_base else "")
    shot_at = AT_BASE if at_base else AT_TIP
    first: list[_Look] = []

    def gate(view):
        found = _look(view, name=name, stage=stage, at_base=at_base, settings=settings)
        first.append(found)
        return found.unmet

    def act(_view):
        found = first[0]
        if found.scratch_line and say is not None:
            say(found.scratch_line)
        build = found.build
        head = found.base if at_base else found.tip
        tip_dir = set_dir(home.project, slug, stage, found.tip, env)
        shots_dir = tip_dir / BASE_DIR if at_base else tip_dir
        cwd = found.scratch / BASE_WORKTREE if at_base else found.worktree
        recorded_render = found.render or {}
        cap = max_pages if max_pages is not None else recorded_render.get(
            "max_pages", own.render_settings(settings, build.repo)["max_pages"])
        values = {**checking.values(name, build, root=cwd, tip=head),
                  "shots": str(shots_dir),
                  "widths": ",".join(str(one) for one in _widths(found, "widths", settings)),
                  "dark_widths": ",".join(str(one) for one in
                                          _widths(found, "dark_widths", settings)),
                  "pages": ",".join(found.pages), "max_pages": str(cap),
                  "since": head if at_base else found.since, "shot_at": shot_at}
        argv = fill(found.words, values)
        live = own.render_settings(settings, build.repo)
        timeout_s = float(live["timeout_s"])
        memory_mib = own.memory_mib(live)
        fix = f"fix projects.{build.repo}.render.command, then {again}"
        try:
            plan = None if memory_mib is None else checking.check_cap(memory_mib, env=env)
        except OSError as exc:
            raise RoundsError(f"the command {shlex.join(argv)} could not be started in "
                              f"{found.worktree}: {exc}", fix) from None
        fields = {**check_line.me(), "round": name, "stage": stage, "step": RENDER,
                  "repo": build.repo}
        added = False
        try:
            with check_line.slot(checking.lock_file(env), fields, memory_mib=memory_mib,
                                 workers=own.workers(live), root=found.worktree,
                                 limits=checking.LockLimits(settings), wait=wait,
                                 say=say, available=check_line.available_mib) as taken:
                _clear_set(shots_dir, at_base=at_base)
                if at_base:
                    if cwd.exists():
                        _drop_worktree(found.root, cwd)
                    added = True
                    try:
                        Git(found.root)._run("worktree", "add", "--quiet", "--detach",
                                             str(cwd), str(head))
                    except GitError as exc:
                        raise RoundsError(f"the base {head[:12]} could not be checked out "
                                          f"in {cwd}: {exc.reason}", again) from None
                    laid, refused = _lay_tip_tests(
                        found.root, cwd, tip=found.tip, base=head,
                        tip_index=tip_dir / INDEX_FILE, pages=found.pages)
                    if laid and say is not None:
                        say(f"the base {head[:12]} takes the tip's {', '.join(laid)}, which "
                            "it lacks, to shoot its pages")
                    if refused and say is not None:
                        say(f"the base {head[:12]} does not take the tip's "
                            f"{', '.join(refused)}: its place there is a link or leads out "
                            "of the base's tree, so its pages are shot without it")
                output = _output_file(found.scratch)
                code, duration_s = checking.run_held(
                    taken, argv, cwd=cwd, output=output, timeout_s=timeout_s,
                    fix=fix, cap=plan)
        except check_line.NotFree as exc:
            raise Refused([Unmet(exc.words, f"run it again once those are done: {again}")]
                          ) from None
        finally:
            if added:
                _drop_worktree(found.root, cwd)
        return (argv, code, duration_s, output, shots_dir, head,
                checking.cap_fields(plan, code, output))

    def event(view, result):
        found = first[0]
        argv, code, duration_s, output, shots_dir, head, cap = result
        try:
            now = checking.read_tip(found.worktree, found.build.branch)
        except GitError as exc:
            raise Refused([Unmet(f"the worktree {found.worktree} can't be read after the "
                                 f"run, so nothing is recorded: {exc.reason}", again)]
                          ) from None
        moved = []
        if now.tip != found.tip:
            moved.append(Unmet(
                f"the tip of {found.build.branch} moved from {found.tip[:12]} to "
                f"{(now.tip or 'nothing')[:12]} while the render command ran, so nothing "
                "is recorded: the commit that was shot is not known", again))
        if not now.clean:
            moved.append(Unmet(
                f"the worktree {found.worktree} changed while the render command ran, so "
                "nothing is recorded: what was shot is not the commit",
                f"commit or put away the changes, then {again}"))
        if moved:
            raise Refused(moved)
        pages = None
        missing: list = []
        problems: list[str] = []
        copy = None
        if code == 0:
            expected = Expected(round=name, stage=stage, head=head,
                                since=head if at_base else found.since, at=shot_at,
                                widths=_widths(found, "widths", settings),
                                dark_widths=_widths(found, "dark_widths", settings),
                                pages=found.pages)
            data, problems = index_problems(shots_dir, expected)
            if data is not None and not problems:
                pages = len(data.get("pages") or ())
                missing = [dict(one) for one in data.get("missing") or ()]
                copy = home.round_dir(slug) / copy_name(stage, found.tip, base=at_base)
                from moxi import files

                files.atomic_write(copy, json.dumps(
                    {**data, "folder": places.contract_home(shots_dir)}, indent=2) + "\n",
                    mode=0o644)
        empty = (not at_base and pages == 0 and not missing
                 and not open_findings(view.state, found.build))
        done.append((copy, empty, duration_s, output, cap))
        return write.Entry(RAN, {
            "stage": stage, SHOT_AT: shot_at, "argv": checking.recorded_argv(argv),
            "tip": found.tip, "exit_code": code, "folder": places.contract_home(shots_dir),
            "pages": pages, "missing": missing, "problems": problems})

    done: list = []
    written = write.record(where, by=by, gates=[gate], act=act, event=event,
                           long_act=True, at=at, env=env,
                           **({} if wait_s is None else {"wait_s": wait_s}))
    found = first[0]
    one = written.events[-1]
    copy, empty, duration_s, output, cap = done[-1]
    shots_dir = Path(places.expand_home(str(one["folder"])))
    removed, kept = (), ()
    if not at_base:
        removed, kept = _prune(states.fold(list(written.round_events)), found.build,
                               shots_dir, env=env)
    return Rendered(name=name, stage=stage, shot_at=shot_at, tip=found.tip,
                    head=found.base if at_base else found.tip,
                    argv=tuple(one["argv"]), exit_code=one["exit_code"],
                    duration_s=duration_s, output=output, shots_dir=shots_dir, copy=copy,
                    pages=one["pages"], missing=tuple(one["missing"] or ()),
                    problems=tuple(one["problems"] or ()), empty=empty, removed=removed,
                    kept=kept, event=one, failed=written.failed, cap=cap)


__all__ = [
    # keep-sorted start
    "ABOUT",
    "AT_BASE",
    "AT_TIP",
    "BAND_WORDS",
    "BASE_DIR",
    "BASE_RUN",
    "BASE_WORKTREE",
    "CONTRACT",
    "DATA_WORDS",
    "Expected",
    "FIX",
    "INDEX_FILE",
    "INDEX_VERSION",
    "JUDGE",
    "KEPT_SETS",
    "MAX_TILES",
    "Move",
    "NAMED_FILES",
    "NO_PAGES",
    "OUTPUT",
    "Owed",
    "OwedItem",
    "RAN",
    "RENDER",
    "RENDER_PLACEHOLDERS",
    "RUN",
    "Rendered",
    "SHOTS",
    "SHOT_AT",
    "THEME_WORDS",
    "WHY_WORDS",
    "asked",
    "asking_base",
    "asking_for",
    "build_dir",
    "command_of",
    "copy_name",
    "fill",
    "finding_pages",
    "index_problems",
    "is_base_set",
    "is_empty_set",
    "last_verdict",
    "logged",
    "made_set",
    "move",
    "newest_set",
    "open_findings",
    "out_of_scope",
    "owed",
    "owed_item",
    "owed_question",
    "owed_said",
    "recorded",
    "remove_sets",
    "render",
    "runs",
    "set_dir",
    "store_dir",
    # keep-sorted end
]
