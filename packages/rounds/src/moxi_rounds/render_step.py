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
(`drift.newest_verdict` of the step `render`) and the tip of the newest set read with no
judge (`is_read_set`), recorded while no render finding was open: an empty set (a
`render.ran` of the build with `shot_at = "tip"`, exit 0, no page, no missing page and no
problem) or an equal one (a set whose compare reads every picture `same`). With neither
it is the build's base.
The commits since `A` are those of `git rev-list --first-parent A..T`, each read by the
paths it changes against its first parent. A merge of the target into the branch (a
merge with a parent past the first that is the target's head or under it) is read by
the paths it changes against its first parent that also differ from that parent, the
target's side: a clean merge of the target changes none, and a path whose conflict
the merge resolved, or that both sides changed, is changed. Where git does not hold `A`, or `A` is neither `T` nor an
ancestor of it, the commits can't be read and the step is owed.

`owed` reads this from git into an `Owed`, which `checking.seen_of` keeps as
`steps.Seen.render`; `logged` gives the log-only reading `numbers` counts time by.

**Which set serves the tip.** A set belongs to the commit `S` it was shot at. The newest
set of the build at the tip serves the tip `T` (`Owed.serves`, asked through `serving`,
the one question `next` and the verb ask) where `S` is `T`, or an ancestor of it from
which no commit of `git rev-list --first-parent S..T` owes pictures by the rule above:
a repair that touches no page file keeps the set, judged or not, and the judge's report
names `S` as its `head`. While a set serves the tip the verb shoots nothing, also while
its judge is still to come, unless the set's base half failed (`failed_base`), which a
run tries again.

**Which set a verdict counts for.** A render report's block may name the `set` its
judge read by its mark, as `next` gives it; `verdicts` refuses a mark no `render.ran`
of the build recorded. A verdict that names a mark counts for a set of that mark alone
(`counts_for`): where a later run at the same tip took a set with another mark before
the verdict landed, the verdict is recorded and leaves that set waiting for its judge,
and `mark_said` says so; a later run that took an equal set, with the same mark, is
judged by it. A verdict whose report names no set counts as its line and head say.

**The verb** (`render`, `moxi rounds render`) runs the project's
`projects.<key>.render.command` twice, at the build's tip `S` and at its merge base `M`,
both in the build's kept worktree, and compares the two halves, through the write path,
with the round's lock held only to read and to append:

1. Under the lock, each refusing with nothing run: the build of the stage is open; the
   rule owes the step at the tip (open render findings never refuse it); the project
   sets `render.command`; the worktree was made on this machine and is there; its
   recorded scratch folder is there or, when absent, is recreated empty with its
   marker; the build has work (it reads `building` or `merged`); no commit from the tip
   not on the target's head holds a private file of the repo. The tip `S`, the head of
   the build's branch, and `M`, the merge base of `S` and the target's head (the
   build's base where git gives no single one), are read then. The build's own worktree
   is not read further: it may hold uncommitted work, and nothing of it is shot.
2. With the round's lock released, the machine's check lock is taken, as a check takes
   it; only once it is held is the set's folder emptied and the kept worktree moved, so
   a run refused for a busy lock changes nothing on disk. The run declares the
   project's `render.memory_mib` and `render.workers` to the line, so it may start
   beside running checks by the line's own rules (`check_line.decide`); with no
   `memory_mib` it runs only alone. Both are the live settings' whatever the
   commission recorded, since they say what a run needs of this machine, and they cover
   one half at a time, since the halves run one after the other. Its peaks are kept
   under its own step, so with `check_lock.by_package` its need comes from them or from
   what it declares, never from a check's. With the core's `memory_cap.checks` on, a run
   that declares `memory_mib` runs under a cap of that size (`checking.check_cap`),
   planned before the place is asked for; one that declares none runs under no cap of
   its own.
   The run holds the build's render lock (`lock_path`) from before its gate to after its
   set is recorded and pruned, so one build runs one at a time; once its place is held
   it reads the gate again, with the round's lock, and refuses where it no longer holds.
   The kept worktree, `WORKTREE` in the scratch folder, is a detached worktree of the
   repo, moved to each half's commit and cleaned of everything git does not track
   (`check_out`); one that is gone is made again, a stale registration pruned. The
   scratch folder (`scratch_place`) and the
   worktree in it (`worktree_problem`) are proven the build's before either is moved or
   removed; a folder that fails the proof is kept and named. The tip half runs there at
   `S` into the set's staging folder, `<S, 12 hex>.new`; then, where it took a set that lists pages, the base half is readied
   (`prepare_base`, the one place that does so) and runs there at `M` into the set's
   `base` folder, asked for the pages the tip's index lists. If the base lacks a test
   named in that index, `prepare_base` lays the tip's whole test file over the checkout
   before the command runs (`_lay_tip_tests`). This covers a missing file or a missing
   test function or class in the file. The index gives a pytest node id relative to
   a run's package. The run names the files it lays and those it refuses because the
   destination is a link or leads out of the worktree. Each half's output goes to
   a `render-<n>.log` of its own in the scratch folder, under `render.timeout_s`. Its
   words are split with no shell and filled from the table's own `{memory_mib}` and
   `{workers}` (`command_of`) and from `checking.PLACEHOLDERS` and
   `RENDER_PLACEHOLDERS` (`fill`): `{root}` is the kept worktree, `{tip}` the half's
   commit (`S`, or `M` at the base), `{shots}` the half's folder, `{widths}`,
   `{dark_widths}` and `{pages}` comma-joined, `{max_pages}` the sample's cap, `{since}`
   `A` at the tip and `M` at the base, and `{shot_at}` `tip` or `base`. A half whose
   index is valid gets its `HALF_FILE`, naming `S` and `M`; the compare reads a half
   only with those two commits (`half_problem`), so a half of another run is never
   compared. With both halves taken, `compare` reads each picture by the bytes of its
   tiles, keyed by page, data, width, band and theme, and what either half leaves
   `unseen`, into `COMPARE_FILE` in the set's folder. A base half whose checkout or
   command can't start is a failed base half, the reason its problem; the tip's set
   stands.
3. Under the lock again: the build must still be open, and `S` still on the build's
   branch line, the head of the branch or an ancestor of it, whatever was committed
   meanwhile; else nothing is recorded, and it says so. A set that was taken is put at
   its folder (`_publish`), the set there before it kept until then. The tip's valid
   index is copied into the round's folder
   as `shots-B<n>-<S, 12 hex>.json` with the set's folder under `folder`, the base's as
   `shots-B<n>-<S, 12 hex>-base.json` and the compare as
   `shots-B<n>-<S, 12 hex>-compare.json`; and `render.ran` is appended (`shot_at`
   `tip`, the argv, `S`, the exit code, the folder, the page count, the missing pages
   and the index's problems, all of the tip half; `merge_base`, `M`; `base_half`, what
   the base half did, None where it was not run; `compare`, how many pictures read
   each of `COMPARE_WORDS`, None with no compare; and `mark`, the set's mark
   (`set_mark`), made from its index and its tiles' bytes, None with no set). A base half that failed leaves the
   tip's set standing, with no compare.

A run whose tip half exits non-zero, or whose index is missing or fails a check, takes
no set and shoots no base.
A set that lists no page and no missing page, taken while no render finding is open,
is an empty set: the last render verdict at its tip. The pages asked for by name
(`asked`) are the stage's `render_pages`, the recorded `render.pages` and the page each
open render finding names.

**The sets** live in the store `shots`, `<rounds data>/shots/<project>/<slug>/B<n>/<head,
12 hex>/` (`set_dir`). After each run the build keeps its two newest sets by their
`render.ran` lines and the folder just written, and the rest of its folders go.
`remove_sets` removes a build's whole folder when the build ends (finish and drop), and
`remove_worktree` its kept worktree, before its scratch folder goes, each only while no
run holds the build's render lock.
A folder that can't be removed is named with why and stays.

**Old faults** (`base_problem`): a finding the judge marks `before = true` names its
picture, the id of a picture of the set at the report's head or a file that is a tile of
exactly one of them, and `base`, a file of the base half; it holds only where the set
has a compare (`compare_of`), the picture is of the finding's page, and `base` is a tile of the base picture the compare gives for
that picture's key. The key is read from the picture, never from `base`. A page with no
base picture, or a set with no compare, has its faults as the build's own.

**What the older forms read.** A set taken before the compare was made has none and is
read whole. **A page was seen at the base** where a recorded run took it there, as a
run of its own or as the base half of one (`is_base_set`, with the demands of a set:
exit 0, no problem, pages listed, the page not among its missing ones); a half that took
no set shows nothing. A `render.ran` with `shot_at = "base"`, which runs no longer make,
counts as before. Either answers the page of a finding an older report marked `before`
with no picture (`_old_before`): a clean one that shot the page answers it once a render
report lists the finding after it, one that names the page missing answers it at once.
While such a finding is open and the set that serves the tip has no compare, the verb
runs once more at the same tip, both halves, and the judge settles it from them.

**What comes next** at an owed step (`move`), for `next` to say, first that holds: a set
waits for the judge (the set that serves the tip is neither read with no judge nor read
by the newest render verdict, or a run that saw at the base the page of an older
form's `before` finding is newer than the newest render verdict); the verb is to
run for such a finding while the set that serves the tip has no compare; a fix is to
be committed first (only open findings owe the step and the newest render
verdict read the tip or the set that serves it, so shooting again shows the same
pages); else the verb is to run. The judge reads of the set (`looked_at`) only the
pictures its compare reads `differs`, `new` or `gone`, each with its base picture, and
every picture of the page of each open render finding; a set with no compare is read
whole.

**The owed item** (`owed_item`, `owed_question`): in a round whose flow has a `render`
step, a build whose commission recorded
render settings with `enabled` true and `command_set` false has no pictures taken of
its pages (its reviewer looks at them, `page_look`), so the first such build under a repo key to finish with web files opens one question on the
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

import contextlib
import dataclasses
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from moxi import names, owned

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
#: The field of a `render.ran` that holds its set's mark (`set_mark`).
MARK = "mark"
#: The field of a `render.ran` that says where its set was shot (`at` is the log's own
#: time of the line): the build's tip, the only one a run records now; `base` is an older
#: run's, at the base alone.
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
#: The detached worktree both halves of a run are shot in, in the build's scratch
#: folder: kept between the runs of one build and moved to each half's commit.
WORKTREE = "render-worktree"
#: The file each half writes in its folder: the two commits of the run it was shot in
#: (`tip`, `merge_base`) and where it was shot (`shot_at`).
HALF_FILE = "half.json"
#: The compare of a set's two halves, in the tip's folder, the contract the judge reads.
COMPARE_FILE = "compare.json"
COMPARE_VERSION = 1
#: What the compare says of a picture: its tiles' bytes are the same at both halves, they
#: differ, the base has no picture of its key, or only the base has one.
SAME, DIFFERS, NEW, GONE = "same", "differs", "new", "gone"
COMPARE_WORDS = (SAME, DIFFERS, NEW, GONE)
#: The count, beside `COMPARE_WORDS`, of what neither half's pictures show or what an
#: index reports that only a reader sees: a page asked for and not shot, a page with no
#: shot, a width or dark width a page lacks, or a page's `clipped` reads. A compare that
#: names one is never equal; its list is the compare's `unseen`.
UNSEEN = "unseen"
#: What a picture's key is made of, in its order.
KEY_FIELDS = ("page", "data", "width", "band", "theme")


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
    serves: Mapping | None = None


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


def is_equal_set(event: Mapping) -> bool:
    """Whether the `render.ran` `event` is an equal set: a set at the tip whose compare
    with its base reads every picture `same` and names nothing `UNSEEN`."""
    counts = event.get("compare")
    return (event.get(SHOT_AT) == AT_TIP and made_set(event) and bool(event.get("tip"))
            and isinstance(counts, Mapping) and counts.get(SAME, 0) > 0
            and all(counts.get(word, 0) == 0 for word in (DIFFERS, NEW, GONE, UNSEEN)))


def is_read_set(event: Mapping) -> bool:
    """Whether the `render.ran` `event` counts as read with no judge while no render
    finding is open: an empty set or an equal one."""
    return is_empty_set(event) or is_equal_set(event)


def failed_base(event: Mapping) -> Mapping | None:
    """The base half of the `render.ran` `event` where it was run and took no set, else
    None."""
    half = event.get("base_half")
    if not isinstance(half, Mapping):
        return None
    took = (half.get("exit_code") == 0 and not half.get("problems")
            and half.get("pages") is not None)
    return None if took else half


def _at_base(event: Mapping) -> Mapping | None:
    """What the `render.ran` `event` shot at the build's base: the event itself where it
    is an older run at the base alone, its `base_half` where the run holds one, else
    None. Either took a set only as `made_set` reads it."""
    if event.get(SHOT_AT) == AT_BASE:
        return event
    half = event.get("base_half")
    return half if isinstance(half, Mapping) else None


def is_base_set(event: Mapping, page: str | None) -> bool:
    """Whether the `render.ran` `event` took a set at the build's base that holds
    `page`, as a run of its own or as its base half (`_at_base`): exit 0, an index with
    no problem that lists pages, and `page` not among its missing ones (each a page's
    name, or a mapping with its `page`). A run or a half that took no set, or that could
    not shoot the page, shows nothing of the page at the base."""
    seen = _at_base(event)
    if page is None or seen is None or not (made_set(seen) and seen.get("pages")):
        return False
    return page not in _missing_pages(seen)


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
        if is_read_set(event) and not open_findings(state, build, before=event["n"]):
            found.append((event["n"], str(event["tip"])))
            break
    return max(found, default=None)


def is_judged(state: states.State, build: builds.Build, event: Mapping, *,
              tip: str | None) -> bool:
    """Whether the set the `render.ran` `event` took counts as read at the tip `tip`:
    read with no judge (`is_read_set`) while no render finding was open at its line, or
    read by the newest render verdict, which is newer than the set and names its commit
    or `tip`, and counts for the set (`counts_for`). The finish gate (through `owed`)
    and `move` both read a set by this."""
    if is_read_set(event) and not open_findings(state, build, before=event["n"]):
        return True
    verdict = drift.newest_verdict(state, build, RENDER)
    return (verdict is not None and verdict.n is not None and verdict.n > event["n"]
            and verdict.head is not None and verdict.head in (tip, event.get("tip"))
            and counts_for(verdict, event))


def counts_for(verdict: states.Verdict, event: Mapping) -> bool:
    """Whether the render verdict `verdict` may count for the set the `render.ran`
    `event` took: one whose report names a set's mark counts for a set of that mark
    alone; one that names none counts as its line and head say."""
    return verdict.set_mark is None or verdict.set_mark == event.get(MARK)


def set_mark(shots_dir: Path, index: Mapping) -> str | None:
    """The mark of the set in `shots_dir` whose valid index is `index`, made from its
    content alone: the first 16 hex digits of the SHA-256 of the index as JSON with
    sorted keys, then the name and SHA-256 of each tile its pictures name, in name
    order. Two sets have one mark only where the index and every tile are the same.
    None where a tile can't be read."""
    digest = hashlib.sha256(json.dumps(index, sort_keys=True, separators=(",", ":"),
                                       ensure_ascii=False).encode("utf-8"))
    for name in sorted({one for tiles in _pictures(index).values() for one in tiles}):
        try:
            data = (shots_dir / name).read_bytes()
        except OSError:
            return None
        digest.update(f"\n{name} {hashlib.sha256(data).hexdigest()}".encode())
    return digest.hexdigest()[:16]


def mark_said(state: states.State, build: builds.Build,
              verdict: states.Verdict) -> str | None:
    """What a render verdict `verdict` of `build`, just recorded, says of its set: the
    mark it names; that a newer set waits for a judge, where the newest set of the
    build has another mark, so the verdict leaves the step as it was; or that it names
    no set. None for a verdict of another step."""
    if verdict.step != RENDER:
        return None
    if verdict.set_mark is None:
        return ("the report names no set: it counts for the set that serves its head, "
                "as a report with no set always did")
    newest = newest_set(state, build)
    if newest is None or newest.get(MARK) == verdict.set_mark:
        return f"it counts for the set {verdict.set_mark}"
    other = newest.get(MARK) or "with no mark"
    return (f"it counts for the set {verdict.set_mark} alone: a newer set, {other}, at "
            f"{str(newest.get('tip'))[:12]}, waits for a judge, so the step is not "
            "closed by it")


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

    def owes(commit: str) -> bool:
        if commit not in changed:
            changed[commit] = own_change(git, commit, target=target)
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
    stage = stages.find(state, build.stage)
    pages = tuple(stage.render_pages) if stage is not None else ()
    serves = None if head is None else _serving(
        state, build, git, head=head, owes=(lambda _commit: True) if pages else owes)

    def answer(*, owed_: bool, commits: tuple[str, ...] = ()) -> Owed:
        return Owed(owed=owed_, why="; ".join(said), since=since, commits=commits,
                    open=opened, command=command, touches=touches, serves=serves)

    if head is None:
        said.append(f"{build.stage} has no tip to read")
        return answer(owed_=True)
    if since != head and not _readable(git, since, head):
        said.append(f"{since[:12]} is not on {build.stage}'s line to {head[:12]}, so the "  # noqa: MX7 -- since is a commit
                    "commits since the last render verdict can't be read")
        return answer(owed_=True)
    commits = () if since == head else tuple(git.between(since, head, first_parent=True))
    owing = commits if pages else tuple(one for one in commits if owes(one))
    if owing:
        what = (f"{build.stage} names pages ({', '.join(pages)})" if pages
                else "each changes a path render.paths matches")
        said.append(f"{_plural(len(owing), 'commit')} since {since[:12]}: {what}")  # noqa: MX7 -- since is a commit
        if serves is not None and serves.get("tip") != head:
            said.append(f"the set at {str(serves['tip'])[:12]} serves {head[:12]}: no "
                        "commit since it owes pictures")
    elif not said:
        said.append(f"the last render verdict read {head[:12]}" if since == head
                    else f"no commit since {since[:12]} changes a path render.paths "  # noqa: MX7 -- since is a commit
                    "matches")
    waiting = serves is not None and not is_judged(state, build, serves, tip=head)
    if waiting:
        said.append(f"the set at {str(serves.get('tip'))[:12]} serves {head[:12]} and "
                    "waits for its judge")
    return answer(owed_=bool(owing or opened or waiting), commits=owing)


def own_change(git: Git, commit: str, *, target: str | None) -> frozenset[str] | None:
    """The paths `commit` itself changes, as the owed rule reads a commit: against its
    first parent; a merge of the target (a parent past the first that is `target`, the
    target's head, or under it) changes only the paths where its tree differs from the
    target's side as well. None for a root commit, which has nothing to be read against,
    so it owes."""
    parents = git.parents(commit)
    if not parents:
        return None
    found = git.changed_paths(parents[0], commit)
    theirs = [one for one in parents[1:]
              if target is not None and git.is_ancestor(one, target)]
    for one in theirs:
        found &= git.changed_paths(one, commit)
    return found


def _serving(state: states.State, build: builds.Build, git: Git, *, head: str,
             owes: Callable[[str], bool]) -> Mapping | None:
    """The newest `render.ran` of `build` that took a set at a tip `S` that serves
    `head`: `S` is `head`, or an ancestor of it from which no commit of
    `git rev-list --first-parent S..head` owes pictures (`owes`). A set whose `S` is
    not on the line to `head` (a rewrite took it away) is passed over for an older one;
    a newer set on the line that does not serve `head` ends the search: an older one
    never serves past it."""
    for event in reversed(runs(state, build)):
        if not (event.get(SHOT_AT) == AT_TIP and made_set(event) and event.get("tip")):
            continue
        shot = str(event["tip"])
        if shot == head:
            return event
        if not _readable(git, shot, head):
            continue
        if any(owes(one) for one in git.between(shot, head, first_parent=True)):
            return None
        return event
    return None


def serving(owed_: Owed) -> Mapping | None:
    """The one question `next`, the verb and the driver ask of a build's render step:
    the `render.ran` whose set serves the tip the owed rule `owed_` read, or None. While
    one does, nothing is shot, whether or not its judge has read it, unless its base
    half failed (`failed_base`), which the verb tries again."""
    return owed_.serves


def _readable(git: Git, since: str, head: str) -> bool:
    """Whether git holds both commits and `since` is `head` or an ancestor of it."""
    return (set(git.present([since, head])) == {since, head}
            and git.is_ancestor(since, head))


def logged(state: states.State, build: builds.Build) -> Owed:
    """The owed rule as the log alone reads it, for counting time with no read of git:
    owed while a render finding is open, or while the newest `render.ran` at the tip
    that holds pages is not an equal set, and is newer than the newest render verdict
    or of another mark than the one it names (`counts_for`).
    The command reads as set, so the row waits on nothing the log can't say."""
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
    if shot and not is_equal_set(shot[-1]) and (
            verdict is None or verdict.n is None or shot[-1]["n"] > verdict.n
            or not counts_for(verdict, shot[-1])):
        tip = str(shot[-1].get("tip"))[:12]
        return Owed(owed=True, why=f"the set at {tip} waits for its judge", command=True)
    return Owed(owed=False, command=True,
                why="no set waits for its judge and no render finding is open")


# -- what comes next ------------------------------------------------------------------

#: What comes next at an owed render step: the judge reads a set, a fix is committed
#: first, or the verb runs.
JUDGE, FIX, RUN = "judge", "fix", "run"


@dataclass(frozen=True)
class Move:
    """What comes next at a build's owed render step (`what`, one of `JUDGE`, `FIX` and
    `RUN`): for `JUDGE` the `render.ran` whose set the judge reads; for `FIX` the keys of
    the open findings (`fix`); for `RUN`, the keys of the open findings an older report
    marked `before` whose set has no compare (`before`), which a run of both halves at
    the same tip settles."""

    what: str
    run: Mapping | None = None
    before: tuple[str, ...] = ()
    fix: tuple[str, ...] = ()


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
    serves = serving(owed_)
    read_tip = verdict is not None and tip is not None and (
        verdict.head == tip if serves is None
        else verdict_n > serves["n"] and verdict.head in (tip, serves.get("tip"))
        and counts_for(verdict, serves))
    every = runs(state, build)
    if serves is not None and not is_judged(state, build, serves, tip=tip):
        return Move(JUDGE, run=serves)
    old = _old_before(state, build)
    at_base = next((event for event in reversed(every)
                    if event["n"] > verdict_n
                    and any(is_base_set(event, one.page) for one in old)), None)
    if at_base is not None:
        return Move(JUDGE, run=at_base)
    if old and (serves is None or serves.get("compare") is None):
        return Move(RUN, before=tuple(one.key for one in old))
    if owed_.open and read_tip and (not owed_.commits or serves is not None):
        return Move(FIX, fix=owed_.open)
    return Move(RUN)


def looked_at(state: states.State, build: builds.Build,
              event: Mapping) -> tuple[dict, ...] | None:
    """The pictures the judge reads of the set the `render.ran` `event` took, from the
    compare in its folder: each that reads `differs`, `new` or `gone`, and every picture
    of the page of each open render finding, in the compare's order. None where the set
    has no compare (one taken before the compare was made, or whose base half failed):
    the judge reads the whole set; so does a compare that names something `UNSEEN`."""
    compared = compare_of(event)
    if compared is None or compared.get(UNSEEN):
        return None
    pages = set(finding_pages(state, build))
    return tuple(dict(one) for one in compared.get("pictures") or ()
                 if isinstance(one, Mapping)
                 and (one.get("compare") != SAME or one.get("page") in pages))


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


def finding_pages(state: states.State, build: builds.Build) -> tuple[str, ...]:
    """The pages `build`'s open render findings name, each once, in the order raised."""
    listed = _listed(state, build)
    pages = []
    for one in findings.of_build(state, build):
        if one.step != RENDER or not one.open:
            continue
        page, _marked = listed.get(one.id, (None, False))
        if page is not None:
            pages.append(page)
    return tuple(dict.fromkeys(pages))


@dataclass(frozen=True)
class _Old:
    """An open render finding a report of the older form marked `before`, naming no
    picture, that no base run has answered: its key, the page it names and the line of
    the first report that marked it `before`."""

    key: str
    page: str | None
    marked: int | None


def _old_before(state: states.State, build: builds.Build) -> tuple[_Old, ...]:
    """`build`'s open render findings a report of the older form marked `before`, with
    no picture, whose page no base run has answered (the module's docstring says how
    one does)."""
    listed = _listed(state, build)
    bases = [event for event in runs(state, build)
             if (seen := _at_base(event)) is not None and made_set(seen)]
    reports = [verdict for verdict in findings.verdicts_of(state, build)
               if findings.step_of(verdict) == RENDER and verdict.n is not None]
    asking = []
    for one in findings.of_build(state, build):
        page, before = listed.get(one.id, (None, False))
        if not (one.step == RENDER and one.open and before):
            continue
        marked = next((verdict.n for verdict in reports
                       if any(entry.get("id") == one.id and entry.get("before") is True
                              and not entry.get("picture")
                              for entry in verdict.findings)), None)
        if marked is not None and not any(
                _answers(event, page, one.id, reports) for event in bases
                if event["n"] > marked):
            asking.append(_Old(one.key, page, marked))
    return tuple(asking)


def _answers(event: Mapping, page: str | None, id_: str, reports) -> bool:
    """Whether the clean base run `event` answers the page `page` of the finding `id_`:
    it names the page missing, or it shot the page and a render report among `reports`
    listed the finding after it."""
    seen = _at_base(event)
    if page is not None and seen is not None and page in _missing_pages(seen):
        return True
    return is_base_set(event, page) and any(
        verdict.n > event["n"] and any(entry.get("id") == id_ for entry in verdict.findings)
        for verdict in reports)


def asked(state: states.State, build: builds.Build, render: Mapping | None) -> tuple[str, ...]:
    """The pages a run at the tip asks for by name, each once: the stage's
    `render_pages`, the recorded `render.pages`, then the page each open render finding
    names."""
    stage = stages.find(state, build.stage)
    named = [*(stage.render_pages if stage is not None else ()),
             *((render or {}).get("pages") or ()), *finding_pages(state, build)]
    return tuple(dict.fromkeys(str(one) for one in named))


def set_at(state: states.State, build: builds.Build, head: str) -> Mapping | None:
    """The newest `render.ran` of `build` that took a set at the tip `head`, or None."""
    return next((event for event in reversed(runs(state, build))
                 if event.get(SHOT_AT) == AT_TIP and made_set(event)
                 and event.get("tip") == head), None)


def base_problem(state: states.State, build: builds.Build, *, head: str,
                 page: str | None, picture: str | None, base: str | None) -> str | None:
    """Why a render finding of the page `page`, seen in the picture `picture` of the set
    at `head`, may not be marked `before = true` with the base picture `base`, or None
    where it may: the set at `head` has a compare (`compare_of`), `picture` is the `id`
    of one of its pictures or a tile of exactly one of them, of `page`, and `base` is a
    tile of the base picture the compare gives for that picture's key. The key is read
    from `picture`, never from `base`; a file that is a tile of more than one picture
    (a `same_as` shares it) names no key, and the picture's id is asked for."""
    if not picture:
        return "it names no picture, so the key of its base picture can't be read"
    event = set_at(state, build, head)
    if event is None:
        return f"no set at {head[:12]} is on record, the head the report read"
    compared = compare_of(event)
    if compared is None:
        return (f"the set at {head[:12]} has no {COMPARE_FILE}, so its pages have no base "
                "picture and their faults are the build's own")
    every = [one for one in compared.get("pictures") or () if isinstance(one, Mapping)]
    matched = [one for one in every if one.get("id") == picture] or [
        one for one in every if picture in (one.get("files") or ())]
    if len(matched) > 1:
        return (f"its picture {picture} is a tile of {len(matched)} pictures of the set at "
                f"{head[:12]} ({', '.join(str(one.get('id')) for one in matched)}), so "
                "it names no one key: give the picture's id as compare.json names it")
    found = matched[0] if matched else None
    if found is None:
        return f"its picture {picture} is not in the set at {head[:12]}"
    key = ", ".join(f"{field} {found.get(field)}" for field in KEY_FIELDS)
    if page is not None and found.get("page") != page:
        return f"its picture {picture} is of the page {found.get('page')}, not {page}"
    bases = [str(one) for one in found.get("base_files") or ()]
    if not bases:
        return (f"its picture {picture} ({key}) reads {found.get('compare')}: the base has "
                "no picture of its key, so its faults are the build's own")
    if base not in bases:
        return (f"its base {base!r} is not the base picture of {picture} ({key}), which "
                f"is {', '.join(bases)}")
    return None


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
    text = (f"{key} sets no render.command, so no pictures were taken of the pages of "
            f"{name} {build.stage}, finished at {item.tip[:12]}, which changed {files} "
            f"(pages: {pages}); should {key} get a render command that writes the index.json "
            f"contract ({CONTRACT}), or should its render judge be turned off?")
    return {"id": questions.next_id("P", project_state), "text": text,
            "from": pointers.build_origin(build.stage, item.tip),
            "blocks": questions.stored(questions.NONE), "state": questions.OPEN,
            "asked_by": by, "asked_at": at,
            "options": {"command": f"Write {key} a shot command that writes the "
                                   f"index.json contract and set projects.{key}.render."
                                   "command",
                        "off": f"Set projects.{key}.render.enabled = false, so nobody "
                               "looks at its builds' pages, in pictures or in a "
                               "browser"},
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


def compare_name(stage: str, head: str) -> str:
    """The name of a set's compare copy in the round's folder."""
    return f"shots-{stage}-{head[:12]}-compare.json"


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
    such folder. The build's render lock (`lock_path`) is taken first: while a render of
    the build holds it, the folder stays."""
    from moxi import files

    from . import removal

    place = build_dir(project, slug, stage, env)
    if not place.exists():
        return (), ()
    try:
        with files.lock(lock_path(project, slug, stage, env), timeout_s=0):
            return _remove(place, store_dir(env))
    except files.LockTimeout as exc:
        return (), (removal.Kept(place, "removal", f"a render of the build runs ({exc}), "
                                 "so its sets stay", kind=SHOTS),)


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


# -- the compare -----------------------------------------------------------------------

def write_half(shots_dir: Path, *, shot_at: str, tip: str, merge_base: str) -> None:
    """Write the half file of the half shot at `shot_at`, the tip or the base, into its
    folder `shots_dir`: the run's two commits."""
    from moxi import files

    files.atomic_write(shots_dir / HALF_FILE, json.dumps(
        {SHOT_AT: shot_at, "tip": tip, "merge_base": merge_base}, indent=2) + "\n",
        mode=0o644)


def half_problem(shots_dir: Path, *, shot_at: str, tip: str,
                 merge_base: str) -> str | None:
    """Why the half in `shots_dir` is not the half shot at `shot_at`, the tip or the
    base, of the run at `tip` and `merge_base`, or None when it is: a half counts only
    with the same two commits."""
    path = shots_dir / HALF_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return f"the half in {shots_dir} has no {HALF_FILE} that can be read: {exc}"
    wanted = {SHOT_AT: shot_at, "tip": tip, "merge_base": merge_base}
    if not isinstance(data, dict) or any(data.get(key) != value
                                         for key, value in wanted.items()):
        got = data if isinstance(data, dict) else {}
        return (f"the half in {shots_dir} was shot at {str(got.get(SHOT_AT))} with the "
                f"tip {str(got.get('tip'))[:12]} and the merge base "
                f"{str(got.get('merge_base'))[:12]}, not at {shot_at} with {tip[:12]} and "  # noqa: MX7 -- shot_at is tip or base, not a time
                f"{merge_base[:12]}")
    return None


def _pictures(index: Mapping) -> dict[tuple, tuple[str, ...]]:
    """Each picture of the valid index `index` by its key (`KEY_FIELDS`, then how many
    of that key came before it on the page), with the names of its tiles: a shot's
    `files`, or for a `same_as` every tile of the shot whose `files` hold the file it
    names (that one file where no shot holds it)."""
    shots = [shot for page in index.get("pages") or () for shot in page.get("shots") or ()]
    tiles_of: dict[str, tuple[str, ...]] = {}
    for shot in shots:
        if "files" in shot:
            tiles = tuple(str(one) for one in shot.get("files") or ())
            for one in tiles:
                tiles_of.setdefault(one, tiles)
    found: dict[tuple, tuple[str, ...]] = {}
    for page in index.get("pages") or ():
        seen: dict[tuple, int] = {}
        for shot in page.get("shots") or ():
            key = (page.get("page"), page.get("data"), shot.get("width"),
                   shot.get("band"), shot.get("theme"))
            count = seen.get(key, 0)
            seen[key] = count + 1
            if "files" in shot:
                tiles = tuple(str(one) for one in shot.get("files") or ())
            else:
                named = str(shot.get("same_as"))
                tiles = tiles_of.get(named, (named,))
            found[(*key, count)] = tiles
    return found


def picture_id(key: Sequence) -> str:
    """The id of the picture of `key` (`KEY_FIELDS`, then its count), as the compare
    names it: the fields joined by `|`, the count last where it is above 0."""
    words = [str(one) for one in key[:len(KEY_FIELDS)]]
    return "|".join([*words, str(key[-1])] if key[-1] else words)


def unseen(index: Mapping, *, shot_at: str, widths: Sequence[int],
           dark_widths: Sequence[int]) -> list[str]:
    """What the valid index `index`, of the half shot at `shot_at`, leaves unseen or
    reports for a reader alone: each page asked for that it names missing, each page
    with no shot, each width of `widths` a page has no light shot at and each of
    `dark_widths` it has no dark shot at, and each page whose `clipped` reads cut
    text."""
    said = [f"the page {one.get('page')} was asked for and not shot at the {shot_at}: "  # noqa: MX7 -- shot_at is tip or base, not a time
            f"{one.get('why')}" for one in index.get("missing") or ()
            if isinstance(one, Mapping)]
    for page in index.get("pages") or ():
        name, shots = page.get("page"), page.get("shots") or ()
        if not shots:
            said.append(f"the page {name} has no shot at the {shot_at}")  # noqa: MX7 -- shot_at is tip or base, not a time
            continue
        for theme, wanted in (("light", widths), ("dark", dark_widths)):
            have = {shot.get("width") for shot in shots if shot.get("theme") == theme}
            said += [f"the page {name} has no {theme} shot at {width} px at the {shot_at}"  # noqa: MX7 -- shot_at is tip or base, not a time
                     for width in wanted if width not in have]
        clipped = page.get("clipped") or ()
        if clipped:
            said.append(f"the page {name} has {_plural(len(clipped), 'clipped read')} "
                        f"at the {shot_at}")  # noqa: MX7 -- shot_at is tip or base, not a time
    return said


def _bytes_of(shots_dir: Path, tiles: Sequence[str]) -> tuple[bytes, ...] | None:
    """The bytes of each tile in `shots_dir`, or None when one can't be read."""
    try:
        return tuple((shots_dir / one).read_bytes() for one in tiles)
    except OSError:
        return None


def compare(tip_dir: Path, tip_index: Mapping, base_dir: Path, base_index: Mapping, *,
            name: str, stage: str, tip: str, merge_base: str,
            widths: Sequence[int] = (), dark_widths: Sequence[int] = ()) -> dict:
    """The compare of the set's two halves, each a valid index (`tip_index`,
    `base_index`) in its folder: each picture by its key, with its `id`
    (`picture_id`), `same` where every tile's bytes are the same at both halves, else
    `differs`, `new` where only the tip has its key and `gone` where only the base has
    it, with its tiles (`files`) and the base's (`base_files`, each a path in the tip's
    folder); what either half leaves `unseen` (`unseen`, read with the run's `widths`
    and `dark_widths`); and how many of each word and of `UNSEEN` (`counts`). Nothing
    but the bytes is compared."""
    tips, bases = _pictures(tip_index), _pictures(base_index)
    where = base_dir.relative_to(tip_dir).as_posix()
    pictures = []
    for key in [*tips, *(one for one in bases if one not in tips)]:
        files, base_files = tips.get(key), bases.get(key)
        if files is None:
            said = GONE
        elif base_files is None:
            said = NEW
        else:
            mine, theirs = _bytes_of(tip_dir, files), _bytes_of(base_dir, base_files)
            said = SAME if mine is not None and mine == theirs else DIFFERS
        picture = {"id": picture_id(key),
                   **dict(zip(KEY_FIELDS, key[:len(KEY_FIELDS)], strict=True))}
        if key[-1]:
            picture["again"] = key[-1]
        picture["compare"] = said
        if files is not None:
            picture["files"] = list(files)
        if base_files is not None:
            picture["base_files"] = [f"{where}/{one}" for one in base_files]
        pictures.append(picture)
    left = [*unseen(tip_index, shot_at=AT_TIP, widths=widths, dark_widths=dark_widths),
            *unseen(base_index, shot_at=AT_BASE, widths=widths, dark_widths=dark_widths)]
    counts = {word: sum(1 for one in pictures if one["compare"] == word)
              for word in COMPARE_WORDS}
    counts[UNSEEN] = len(left)
    return {"version": COMPARE_VERSION, "round": name, "stage": stage, "tip": tip,
            "merge_base": merge_base, "counts": counts, "pictures": pictures,
            UNSEEN: left}


def compare_of(event: Mapping) -> dict | None:
    """The compare the `render.ran` `event` points to: read from its folder where the
    event records a compare and a base half that took a set at its `merge_base`, and the
    compare names the event's `tip` and `merge_base`; else None."""
    half = event.get("base_half")
    if (event.get("compare") is None or not isinstance(half, Mapping)
            or failed_base(event) is not None
            or half.get("head") != event.get("merge_base")):
        return None
    compared = read_compare(Path(places.expand_home(str(event.get("folder")))))
    if compared is None or any(compared.get(key) != event.get(key)
                               for key in ("tip", "merge_base")):
        return None
    return compared


def read_compare(shots_dir: Path) -> dict | None:
    """The compare in the set's folder `shots_dir`, or None where there is none that can
    be read (a set taken before the compare was made has none)."""
    try:
        data = json.loads((shots_dir / COMPARE_FILE).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != COMPARE_VERSION:
        return None
    return data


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
    end (`cap`, as `checking.cap_fields` gives them; empty for a run with no cap); and
    of a run of both halves, the merge base (`merge_base`), what the base half did
    (`base_half`, as `render.ran` keeps it; None where it was not run), how many
    pictures read each word of the compare (`compare`, None with no compare) and the
    compare's copy in the round's folder (`compare_copy`). The tip half's argv, exit
    code, duration, output and cap are the run's own."""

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
    merge_base: str | None = None
    base_half: Mapping | None = None
    compare: Mapping | None = None
    compare_copy: Path | None = None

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
    commissioned: Mapping | None = None


def _look(view, *, name: str, stage: str, settings) -> _Look:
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
    found.commissioned = commissioned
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
    served = serving(is_owed)
    if (served is not None and failed_base(served) is None
            and not (served.get("compare") is None and _old_before(state, build))):
        shot = str(served.get("tip"))
        how = ("" if shot == tip else
               f", and no commit since {shot[:12]} owes pictures")  # noqa: MX7 -- shot is a commit
        found.unmet.append(Unmet(
            f"the set of {stage} at {shot[:12]} serves its tip {tip[:12]}{how}, so "
            "nothing is shot: its judge reads it, or has read it", f"moxi rounds next {name}"))
        return found
    found.since = is_owed.since or build.base
    found.base = bases[0] if len(bases) == 1 else build.base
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


def _clear_set(shots_dir: Path) -> None:
    """Empty the set's folder `shots_dir` for a run, making it where it is not there."""
    if shots_dir.exists():
        shutil.rmtree(shots_dir)
    shots_dir.mkdir(parents=True, exist_ok=True)


class NotReady(RoundsError):
    """The kept worktree can't be readied for a half: a folder fails the proof that it
    is this build's, and is kept as it is, or the commit can't be checked out or leaves
    something git does not track behind. `reason` names the path and why."""

    def __init__(self, reason: str):
        super().__init__(reason, "look at the path it names, then run it again")


def scratch_place(name: str, commissioned: Mapping, *, settings, env=None) -> Path | None:
    """The build's scratch folder, below its real root, proven its own by the removal
    rule's A checks (`removal`: made on this machine, at the place rounds builds, every
    folder down to it a real one, its marker naming the build); None where it is not
    there. Raises `NotReady` with the check it fails."""
    from . import removal

    found = removal._owned(name, commissioned, removal.SCRATCH, settings=settings, env=env)
    if found is None:
        return None
    if isinstance(found, removal.Kept):
        raise NotReady(f"the scratch folder {found.place} is not proven this build's "
                       f"({found.check}: {found.why}), so nothing in it is checked out or "
                       "removed")
    return found[0]


def worktree_problem(root: Path, place: Path) -> str | None:
    """Why the folder at `place` is not proven the kept worktree of the repo at `root`,
    or None when it is: a real folder, not a link, holding a `.git` file that names a
    folder directly under the repo's `worktrees` folder, and listed by git in the
    repo's root as a detached worktree there."""
    from . import removal

    try:
        found = os.lstat(place)
    except OSError as exc:
        return f"{place} can't be read: {exc.strerror}"
    if stat.S_ISLNK(found.st_mode) or owned.is_reparse_point(found):
        return f"{place} is a link, not the folder rounds made"
    if not stat.S_ISDIR(found.st_mode):
        return f"{place} is not a folder"
    try:
        if not stat.S_ISREG(os.lstat(place / ".git").st_mode):
            return f"the .git of {place} is not a regular file"
    except OSError:
        return f"{place} holds no .git file of a worktree"
    git_dir = places.worktree_git_dir(place)
    try:
        common = Git(root)._run("rev-parse", "--git-common-dir")[1].strip()
        listed = removal._listed(root, place)
    except GitError as exc:
        return f"git in the repo's root can't read {place}: {exc.reason}"
    if git_dir is None or not removal._same(git_dir.parent, (root / common) / "worktrees"):
        return f"the .git file of {place} names no worktree folder of the repo at {root}"
    if listed is None:
        return f"git in the repo at {root} lists no worktree at {place}"
    if "detached" not in listed:
        return (f"the worktree at {place} is on {listed.get('branch')}, not detached as "
                "the render step makes it")
    return None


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
    it, once `worktree_problem` has proven it. Raises `NotReady` when git can't remove
    it; nothing else removes it."""
    try:
        Git(root)._run("worktree", "remove", "--force", str(place))
    except GitError as exc:
        raise NotReady(f"the kept worktree {place} could not be removed: "
                       f"{exc.reason}") from None


def _left_over(place: Path) -> list[str]:
    """Each path git does not track that the worktree at `place` holds, ignored ones
    included, and each change to a tracked one. Raises `GitError` when git can't read
    it."""
    out = Git(place)._bytes("status", "--porcelain=v1", "-z", "--ignored=matching",
                            "--untracked-files=all")
    return [one.decode("utf-8", "replace")[3:] for one in out.split(b"\0")
            if len(one) > 3 and one[2:3] == b" "]


def check_out(root: Path, place: Path, commit: str) -> None:
    """Put the kept worktree at `place`, of the repo at `root`, at `commit`, detached,
    holding nothing but the commit: moved there, every tracked file as the commit has
    it, then cleaned of everything git does not track, ignored files and nested
    repositories included (`git clean -ffdx`), and read again; or made again, a stale
    registration pruned, where it is gone or can't be moved. A folder at `place` that
    fails the proof (`worktree_problem`) is never moved or removed. Raises `NotReady`
    naming the path when the folder fails the proof, can't be made or moved, or still
    holds a path after the clean (a file held open, say): nothing is shot on what is
    left."""
    if os.path.lexists(place):
        problem = worktree_problem(root, place)
        if problem is not None:
            raise NotReady(f"{problem}, so it is kept as it is and nothing is shot there")
        try:
            Git(place)._run("checkout", "--quiet", "--force", "--detach", commit)
        except GitError:
            _drop_worktree(root, place)
    if not os.path.lexists(place):
        try:
            Git(root)._run("worktree", "prune")
            Git(root)._run("worktree", "add", "--quiet", "--detach", str(place), commit)
        except GitError as exc:
            raise NotReady(f"{commit[:12]} could not be checked out in {place}: "
                           f"{exc.reason}") from None
    try:
        Git(place)._run("clean", "--quiet", "-ffdx")
        left = _left_over(place)
    except GitError as exc:
        raise NotReady(f"the kept worktree {place} could not be cleaned: "
                       f"{exc.reason}") from None
    if left:
        more = "" if len(left) <= 10 else f" and {len(left) - 10} more"
        raise NotReady(f"the kept worktree {place} still holds {', '.join(left[:10])}"
                       f"{more} after git clean -ffdx, so nothing is shot on what is "
                       "left")


def prepare_base(root: Path, place: Path, merge_base: str, *, tip: str,
                 tip_index: Path, pages: Sequence[str],
                 say: Callable[[str], None] | None = None) -> None:
    """Check out and clean the base half, then lay and name the tip's missing tests."""
    check_out(root, place, merge_base)
    laid, refused = _lay_tip_tests(root, place, tip=tip, base=merge_base,
                                   tip_index=tip_index, pages=pages)
    if laid and say is not None:
        say(f"the base {merge_base[:12]} takes the tip's {', '.join(laid)}, which "
            "it lacks, to shoot its pages")
    if refused and say is not None:
        say(f"the base {merge_base[:12]} does not take the tip's "
            f"{', '.join(refused)}: its place there is a link or leads out "
            "of the base's tree, so its pages are shot without it")


def remove_worktree(root: Path, scratch: Path, *, lock: Path | None = None) -> str | None:
    """Remove the kept worktree of a build whose scratch folder, proven the build's
    (`scratch_place`), is `scratch`, of the repo at `root`, where it is there: once the
    build has ended. With `lock`, the build's render lock (`lock_path`), nothing is
    removed while a render of the build holds it. Gives why the worktree is kept (it
    fails the proof, `worktree_problem`, git can't remove it, or a render holds the
    lock), or None."""
    from moxi import files

    place = scratch / WORKTREE
    if not os.path.lexists(place):
        return None
    try:
        with (files.lock(lock, timeout_s=0) if lock is not None
              else contextlib.nullcontext()):
            problem = worktree_problem(root, place)
            if problem is not None:
                return problem
            _drop_worktree(root, place)
    except files.LockTimeout as exc:
        return f"a render of the build runs ({exc}), so its kept worktree {place} stays"
    except NotReady as exc:
        return exc.reason
    return None


def lock_path(project: str, slug: str, stage: str, env=None) -> Path:
    """The build's render lock, beside its folder in the store: a run holds it from
    before its gate to after its set is published and pruned, and finish and drop take
    it before they remove the build's sets or its kept worktree."""
    return store_dir(env) / project / slug / f"{stage}.lock"


def _publish(staged: Path, place: Path) -> None:
    """Put the set shot into `staged` at its folder `place`, where the set it replaces
    stays until this one is complete: the old folder is moved aside, the new one moved
    into its place, then the old one removed. Raises `OSError` where a move fails, with
    the old folder put back where it can be. Each move is `moxi.files.replace`, tried
    again for a moment on Windows while another process holds a file open."""
    from moxi import files

    aside = place.with_name(place.name + ".old")
    if aside.exists():
        shutil.rmtree(aside)
    had = place.exists()
    if had:
        files.replace(place, aside)
    try:
        files.replace(staged, place)
    except OSError:
        if had and not place.exists():
            files.replace(aside, place)
        raise
    if had:
        shutil.rmtree(aside, ignore_errors=True)


@dataclass(frozen=True)
class _Half:
    """One half's run: where it was shot (`at`), its commit, argv, exit code, duration,
    output file, folder, its index as read (None with no set) and the index's problems,
    and its memory cap's fields."""

    at: str
    head: str
    argv: list[str]
    exit_code: int | None
    duration_s: float
    output: Path
    shots_dir: Path
    index: dict | None
    problems: list[str]
    cap: Mapping

    @property
    def has_set(self) -> bool:
        return self.exit_code == 0 and not self.problems and self.index is not None


def _half_record(half: _Half | None) -> dict | None:
    """What `render.ran` keeps of the base half: None where it was not run."""
    if half is None:
        return None
    from . import checking

    return {"head": half.head, "argv": checking.recorded_argv(half.argv),
            "exit_code": half.exit_code, "folder": places.contract_home(half.shots_dir),
            "pages": None if not half.has_set else len(half.index.get("pages") or ()),
            "missing": [] if not half.has_set else [
                dict(one) for one in half.index.get("missing") or ()],
            "problems": list(half.problems), "output": places.contract_home(half.output)}


def render(name: str, stage: str, *, by: str,
           max_pages: int | None = None, settings=None, wait: bool = True,
           say: Callable[[str], None] | None = None, wait_s: float | None = None,
           at: str | None = None, env=None) -> Rendered:
    """Run the project's render command for the build of `stage` in the round `name`
    at its tip and at its merge base, compare the two halves, and record the run (the
    module's docstring says how).
    `max_pages` is the sample's cap for this run, in place of the recorded one.
    `wait` says whether to wait for a place of the machine's check lock while none can be
     taken, and `say` gets the waiting lines and the test files the base half lays or
     refuses.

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
    again = f"moxi rounds render {name} {stage}"
    shot_at = AT_TIP
    first: list[_Look] = []

    def gate(view):
        found = _look(view, name=name, stage=stage, settings=settings)
        first.append(found)
        return found.unmet

    staged: list[Path] = []

    def act(_view):
        found = first[0]
        if found.scratch_line and say is not None:
            say(found.scratch_line)
        build = found.build
        recorded_render = found.render or {}
        cap = max_pages if max_pages is not None else recorded_render.get(
            "max_pages", own.render_settings(settings, build.repo)["max_pages"])
        widths = _widths(found, "widths", settings)
        dark_widths = _widths(found, "dark_widths", settings)
        live = own.render_settings(settings, build.repo)
        timeout_s = float(live["timeout_s"])
        memory_mib = own.memory_mib(live)
        fix = f"fix projects.{build.repo}.render.command, then {again}"
        try:
            plan = None if memory_mib is None else checking.check_cap(memory_mib, env=env)
        except OSError as exc:
            raise RoundsError(f"the render command of {build.repo} could not be started: "
                              f"{exc}", fix) from None
        fields = {**check_line.me(), "round": name, "stage": stage, "step": RENDER,
                  "repo": build.repo}

        def shoot_half(taken, cwd: Path, half_at: str, head: str, shots_dir: Path,
                       argv: list[str], pages: Sequence[str], since: str) -> _Half:
            output = _output_file(found.scratch)
            try:
                code, duration_s = checking.run_held(
                    taken, argv, cwd=cwd, output=output, timeout_s=timeout_s, fix=fix,
                    cap=plan)
            except RoundsError as exc:
                if half_at == AT_TIP:
                    raise
                from moxi import files

                files.atomic_write(output, f"{exc.reason}\n")
                return _Half(half_at, head, argv, None, 0.0, output, shots_dir, None,
                             [exc.reason], {})
            index, problems = None, []
            if code == 0:
                expected = Expected(round=name, stage=stage, head=head, since=since,
                                    at=half_at, widths=widths, dark_widths=dark_widths,
                                    pages=tuple(pages))
                index, problems = index_problems(shots_dir, expected)
                if index is not None and not problems:
                    write_half(shots_dir, shot_at=half_at, tip=found.tip,
                               merge_base=found.base)
            return _Half(half_at, head, argv, code, duration_s, output, shots_dir,
                         index, problems, checking.cap_fields(plan, code, output))

        try:
            with check_line.slot(checking.lock_file(env), fields, memory_mib=memory_mib,
                                 workers=own.workers(live), root=found.worktree,
                                 limits=checking.LockLimits(settings), wait=wait,
                                 say=say, available=check_line.available_mib) as taken:
                # What the gate read may have changed while the place was waited for.
                found = _look(write.look(where, env=env), name=name, stage=stage,
                              settings=settings)
                if found.unmet:
                    raise Refused(found.unmet)
                first[0] = found
                try:
                    scratch = scratch_place(name, found.commissioned or {},
                                            settings=settings, env=env)
                except NotReady as exc:
                    raise RoundsError(exc.reason, exc.fix) from None
                if scratch is None:
                    raise RoundsError(f"the scratch folder {found.scratch} of {stage} is "
                                      "not there", again)
                cwd = scratch / WORKTREE
                tip_dir = set_dir(home.project, slug, stage, found.tip, env)
                shots = tip_dir.with_name(tip_dir.name + ".new")
                staged.append(shots)

                def argv_of(half_at: str, head: str, shots_dir: Path,
                            pages: Sequence[str], since: str) -> list[str]:
                    values = {**checking.values(name, build, root=cwd, tip=head),
                              "shots": str(shots_dir),
                              "widths": ",".join(map(str, widths)),
                              "dark_widths": ",".join(map(str, dark_widths)),
                              "pages": ",".join(pages), "max_pages": str(cap),
                              "since": since, "shot_at": half_at}
                    return fill(found.words, values)

                _clear_set(shots)
                try:
                    check_out(found.root, cwd, found.tip)
                except NotReady as exc:
                    raise RoundsError(f"the tip {found.tip[:12]} was not shot: "
                                      f"{exc.reason}", again) from None
                tip_half = shoot_half(taken, cwd, AT_TIP, found.tip, shots,
                                      argv_of(AT_TIP, found.tip, shots, found.pages,
                                              found.since),
                                      found.pages, found.since)
                listed = tuple(str(one.get("page")) for one in
                               (tip_half.index or {}).get("pages") or ())
                if not (tip_half.has_set and listed):
                    return tip_half, None, None
                base_dir = shots / BASE_DIR
                base_dir.mkdir()
                base_argv = argv_of(AT_BASE, found.base, base_dir, listed, found.base)
                try:
                    prepare_base(found.root, cwd, found.base, tip=found.tip,
                                 tip_index=shots / INDEX_FILE, pages=listed, say=say)
                except RoundsError as exc:
                    from moxi import files

                    output = _output_file(found.scratch)
                    why = f"the base {found.base[:12]} was not shot: {exc.reason}"
                    files.atomic_write(output, why + "\n")
                    return tip_half, _Half(AT_BASE, found.base, base_argv, None, 0.0,
                                           output, base_dir, None, [why], {}), None
                base_half = shoot_half(taken, cwd, AT_BASE, found.base, base_dir,
                                       base_argv, listed, found.base)
                compared = None
                if base_half.has_set:
                    problem = (half_problem(shots, shot_at=AT_TIP, tip=found.tip,
                                            merge_base=found.base)
                               or half_problem(base_dir, shot_at=AT_BASE, tip=found.tip,
                                               merge_base=found.base))
                    if problem is None:
                        compared = compare(shots, tip_half.index, base_dir,
                                           base_half.index, name=name, stage=stage,
                                           tip=found.tip, merge_base=found.base,
                                           widths=widths, dark_widths=dark_widths)
                        from moxi import files

                        files.atomic_write(shots / COMPARE_FILE,
                                           json.dumps(compared, indent=2) + "\n",
                                           mode=0o644)
                    else:
                        base_half = _Half(AT_BASE, found.base, base_half.argv,
                                          base_half.exit_code, base_half.duration_s,
                                          base_half.output, base_dir, None, [problem],
                                          base_half.cap)
                return tip_half, base_half, compared
        except check_line.NotFree as exc:
            raise Refused([Unmet(exc.words, f"run it again once those are done: {again}")]
                          ) from None

    def event(view, result):
        found = first[0]
        half, base_half, compared = result
        now_build = builds.current(view.state, stage)
        if (now_build is None or now_build.n != found.build.n
                or now_build.ended is not None):
            raise Refused([Unmet(
                f"{stage} of {name} ended while the render command ran, so nothing is "
                "recorded", f"moxi rounds show {name}")])
        git = Git(found.root)
        try:
            now = git.branch(found.build.branch)
            on_line = now is not None and (now == found.tip
                                           or git.is_ancestor(found.tip, now))
        except GitError as exc:
            raise Refused([Unmet(f"the branch {found.build.branch} can't be read after "
                                 f"the run, so nothing is recorded: {exc.reason}", again)]
                          ) from None
        if not on_line:
            raise Refused([Unmet(
                f"the branch {found.build.branch} was rewritten while the render command "
                f"ran: {found.tip[:12]}, the commit that was shot, is no longer on its "
                f"line to {(now or 'nothing')[:12]}, so nothing is recorded", again)])
        from moxi import files

        place = set_dir(home.project, slug, stage, found.tip, env)
        if half.has_set:
            try:
                _publish(half.shots_dir, place)
            except OSError as exc:
                raise Refused([Unmet(f"the set shot in {half.shots_dir} could not be put "
                                     f"at {place}, so nothing is recorded: {exc}", again)]
                              ) from None
        half = dataclasses.replace(half, shots_dir=place)
        if base_half is not None:
            base_half = dataclasses.replace(base_half, shots_dir=place / BASE_DIR)
        pages = None
        missing: list = []
        copy = None
        round_dir = home.round_dir(slug)
        if half.has_set:
            pages = len(half.index.get("pages") or ())
            missing = [dict(one) for one in half.index.get("missing") or ()]
            copy = round_dir / copy_name(stage, found.tip)
            files.atomic_write(copy, json.dumps(
                {**half.index, "folder": places.contract_home(half.shots_dir)},
                indent=2) + "\n", mode=0o644)
        if base_half is not None and base_half.has_set:
            files.atomic_write(round_dir / copy_name(stage, found.tip, base=True),
                               json.dumps({**base_half.index,
                                           "folder": places.contract_home(
                                               base_half.shots_dir)}, indent=2) + "\n",
                               mode=0o644)
        compare_copy = None
        if compared is not None:
            compare_copy = round_dir / compare_name(stage, found.tip)
            files.atomic_write(compare_copy, json.dumps(
                {**compared, "folder": places.contract_home(half.shots_dir)},
                indent=2) + "\n", mode=0o644)
        empty = (pages == 0 and not missing
                 and not open_findings(view.state, found.build))
        done.append((copy, empty, half, base_half, compared, compare_copy))
        fields = {"stage": stage, SHOT_AT: shot_at,
                  "argv": checking.recorded_argv(half.argv), "tip": found.tip,
                  "exit_code": half.exit_code,
                  "folder": places.contract_home(half.shots_dir), "pages": pages,
                  "missing": missing, "problems": list(half.problems)}
        fields |= {"merge_base": found.base, "base_half": _half_record(base_half),
                   "compare": None if compared is None else dict(compared["counts"]),
                   MARK: set_mark(half.shots_dir, half.index) if half.has_set else None}
        return write.Entry(RAN, fields)

    from moxi import files

    done: list = []
    lock = lock_path(home.project, slug, stage, env)
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with files.lock(lock, timeout_s=0):
            try:
                written = write.record(where, by=by, gates=[gate], act=act, event=event,
                                       long_act=True, at=at, env=env,
                                       **({} if wait_s is None else {"wait_s": wait_s}))
                found = first[0]
                one = written.events[-1]
                copy, empty, half, base_half, compared, compare_copy = done[-1]
                shots_dir = Path(places.expand_home(str(one["folder"])))
                removed, kept = _prune(states.fold(list(written.round_events)),
                                       found.build, shots_dir, env=env)
            finally:
                for one_staged in staged:
                    if one_staged.exists():
                        shutil.rmtree(one_staged, ignore_errors=True)
    except files.LockTimeout as exc:
        raise Refused([Unmet(f"another render of {stage} of {name} runs ({exc}), so "
                             "nothing is shot", f"wait for it to end, then: {again}")]
                      ) from None
    return Rendered(name=name, stage=stage, shot_at=shot_at, tip=found.tip,
                    head=found.tip,
                    argv=tuple(one["argv"]), exit_code=one["exit_code"],
                    duration_s=half.duration_s, output=half.output, shots_dir=shots_dir,
                    copy=copy, pages=one["pages"], missing=tuple(one["missing"] or ()),
                    problems=tuple(one["problems"] or ()), empty=empty, removed=removed,
                    kept=kept, event=one, failed=written.failed, cap=half.cap,
                    merge_base=found.base, base_half=one.get("base_half"),
                    compare=None if compared is None else dict(compared["counts"]),
                    compare_copy=compare_copy)


__all__ = [
    # keep-sorted start
    "ABOUT",
    "AT_BASE",
    "AT_TIP",
    "BAND_WORDS",
    "BASE_DIR",
    "COMPARE_FILE",
    "COMPARE_VERSION",
    "COMPARE_WORDS",
    "CONTRACT",
    "DATA_WORDS",
    "DIFFERS",
    "Expected",
    "FIX",
    "GONE",
    "HALF_FILE",
    "INDEX_FILE",
    "INDEX_VERSION",
    "JUDGE",
    "KEPT_SETS",
    "KEY_FIELDS",
    "MARK",
    "MAX_TILES",
    "Move",
    "NAMED_FILES",
    "NEW",
    "NO_PAGES",
    "NotReady",
    "OUTPUT",
    "Owed",
    "OwedItem",
    "RAN",
    "RENDER",
    "RENDER_PLACEHOLDERS",
    "RUN",
    "Rendered",
    "SAME",
    "SHOTS",
    "SHOT_AT",
    "THEME_WORDS",
    "UNSEEN",
    "WHY_WORDS",
    "WORKTREE",
    "asked",
    "asking_for",
    "base_problem",
    "build_dir",
    "check_out",
    "command_of",
    "compare",
    "compare_name",
    "compare_of",
    "copy_name",
    "counts_for",
    "failed_base",
    "fill",
    "finding_pages",
    "half_problem",
    "index_problems",
    "is_base_set",
    "is_empty_set",
    "is_equal_set",
    "is_judged",
    "is_read_set",
    "last_verdict",
    "lock_path",
    "logged",
    "looked_at",
    "made_set",
    "mark_said",
    "move",
    "newest_set",
    "open_findings",
    "out_of_scope",
    "owed",
    "owed_item",
    "owed_question",
    "owed_said",
    "own_change",
    "picture_id",
    "prepare_base",
    "read_compare",
    "recorded",
    "remove_sets",
    "remove_worktree",
    "render",
    "runs",
    "scratch_place",
    "serving",
    "set_at",
    "set_dir",
    "set_mark",
    "store_dir",
    "unseen",
    "worktree_problem",
    "write_half",
    # keep-sorted end
]
