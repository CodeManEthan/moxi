"""When the target moved under a build: whether its finish owes one more re-check.

A build verdict records the head its pass read, `V`, and `B0`, the merge-base of `V`
and `P`, the target as it was before the build reached it (its head while the build is
off it). `read` takes those with `T`, the tip being finished, and `P` as they read now.

- The **ignored paths** are the project's bookkeeping files (`bookkeeping`) and the
  paths a glob of its `generated_files.paths` matches. A bookkeeping file is one a
  glob of the table's `paths` matches (a legacy `drift_ignore`'s globs among them), or
  one its `version_only` names whose diff on the side being read changes nothing but
  version lines: the target's side, `B0..P`, for the meeting and shared tests; the
  build's side, `merge-base(T, P)..T`, for the meeting test; and `V..T` for rule 4. A
  path both sides changed is ignored when it is ignored on either side. No reading
  below counts one, and `ignored` names each one a reading left out. Two builds that
  change different sources of one generated output meet on that output alone, which a
  merge rebuilds, so that meeting owes no re-check; their sources still count.
- The **build's paths** are what the branch changes against the target at `T`: the
  paths that differ between `merge-base(T, P)` and `T`. A fix committed after `V` is in
  them.
- The **target's paths** are the paths that differ between `B0` and `P`.
- The **shared paths** are the paths the target changed that match a glob of
  `shared_globs`: the common lockfiles and the repo's own `shared_paths`. An ignored
  path is not one, a lockfile included: the ignore list wins. A lockfile the target
  changed only in version lines is ignored where `version_only` names it; the
  bookkeeping table's `checked_lockfiles` is the carry's and does not enter here.
- The **bookkeeping meeting** (`bookkeeping_meeting`) holds the bookkeeping files both
  sides changed: they leave the count, never the conflict check (the trial merge
  below).

A glob of either list with no `/` is matched against a path's last part, so a lockfile
in a subfolder is one too; a glob with a `/` is matched against the whole path.

The rules, in order:

1. `P` is `B0`: the target has not moved, and nothing more is read.
2. The target moved and the two sets of paths share none that is not ignored, and the
   target changed no shared path: no re-check is owed.
3. They share a path that is not ignored, or the target changed a shared path: a
   re-check is owed, read at the verify-build step's re-check tier with
   `pass = "drift"`, at a tip that holds `P`, so the target is merged into the branch
   first.
4. The target was merged into the branch after `V` (a commit of `V..T` is `P` or under
   it): `T` counts as verified without a re-check when every commit of `V..T` that is not
   `P` or under it is a merge with a parent that is, and the paths that differ between
   `V` and `T`, ignored paths left out, hold none of the build's paths and no path a
   shared glob matches. Otherwise a re-check is owed, as in rule 3.

When rule 4 accepts the merge but the target moved again after it, rule 3 still reads
the target's paths up to `P`: a change on the target that meets the build is owed a
re-check whichever rule finds it.

A verdict whose `B0` git gave none or several of, a verdict head or `B0` git no longer
holds, and a tip with no single merge-base with `P` can't be read this way, and each
owes the re-check: what isn't read isn't taken as unmoved.

**The trial merge.** In a queue project whose `drift_merge` is `"on_conflict"`, a
re-check rule 3 owes at a tip that holds no merge of the target after `V` (no commit of
`V..T` is `P` or under it) is read once more, by a trial merge of `T` and `P`
(`trial.run`; `with_trial`). In any queue project, whatever its `drift_merge`, the same
trial is read where rule 3 owes nothing and the bookkeeping meeting is not empty, at such
a tip: a bookkeeping file leaves the count, and the trial is its one conflict check
before the lander. That setting says what a counted meeting owes, and a bookkeeping
meeting is never counted. Either trial reads:

- **clean**, or **generated**, every conflicted path matched by a glob of the repo's
  `generated_files.paths` (as `is_shared` matches): no re-check is owed. The merge is
  left to the lander, whose candidate merges the target and runs CI on it.
- **conflict**, a conflicted path no such glob matches (a bookkeeping file included),
  or **not read**, git gave no answer: the re-check is owed as rule 3 says, `rule` 3,
  its `why` naming the conflicted paths.

The reading is kept on the result as `trial`. Where rule 3 owes nothing and no
bookkeeping file meets, or the tip already holds a merge of the target after `V` (rule
4's case), or the drift could not be read, no trial is read. A reader that decides the
drift gate for a finish runs the trial (`of_build` with `run_trial`) and keeps git's
answer; any other reader takes the newest kept answer for the same tip and target, and
with none reads the re-check owed, the trial's state `not read yet`. A kept answer is
classified when it is read, against `generated_files.paths` as it stands then.

A project that lands by finish reads no trial: its finish merges the branch under the
lock and refuses a merge that conflicts, which is its bookkeeping files' conflict check.

Path overlap misses a clash between files that don't overlap, such as a renamed
function; the check on the merged tree is the net for that. It is the net for an ignored
path too: a target change to one owes no re-check where git merges it cleanly, even
where it breaks the build's change to it (two `## Unreleased` headings a union merge
leaves in a CHANGELOG, say, which the repo's own check refuses), and under rule 4 a merge
of the target that changes one counts as verified for the build's reports whatever the
merge wrote there.

Nothing here writes but the trial merge, and only for the readers that decide a
finish's drift gate: its objects in the repo, which nothing reaches, and its kept row.
"""

from __future__ import annotations

import fnmatch
from collections.abc import Iterable
from dataclasses import dataclass, replace

from moxi import times

from moxi import files

from . import bookkeeping, builds, findings
from . import settings as own
from . import state as states
from .gitreads import Git

#: The lockfiles every repo shares between builds, whatever its own `shared_paths` add.
LOCKFILES = ("uv.lock", "poetry.lock", "package-lock.json", "pnpm-lock.yaml",
             "yarn.lock", "Cargo.lock", "go.sum", "Gemfile.lock")

#: What a trial merge read (`Drift.trial`): clean; every conflicted path generated; a
#: conflicted path that is not; nothing, as git gave no answer; and, for a reader that
#: only reads what is kept, no kept answer for the tip and target yet.
TRIAL_CLEAN = "clean"
TRIAL_GENERATED = "generated"
TRIAL_CONFLICT = "conflict"
TRIAL_NOT_READ = "not read"
TRIAL_NOT_READ_YET = "not read yet"

#: The rule that gave a reading.
NOT_MOVED = 1
APART = 2
OWED = 3
MERGED_IN = 4


@dataclass(frozen=True)
class Drift:
    """The drift of one build at one tip.

    `rule` is the rule that decided (1 to 4), `owed` whether a re-check is owed, and
    `why` says so in words when it is. `head`, `merge_base`, `tip` and `target_before`
    are `V`, `B0`, `T` and `P`. `moved` is the number of commits the target gained
    since `B0`, None when that could not be read. `meeting` holds the build's paths the
    target also changed and `shared` the shared paths it changed, each sorted, both
    leaving out ignored paths. `ignored` holds each path, once and sorted, that the
    ignore list took out of `meeting`, `shared` or what rule 4 reads, and
    `bookkeeping_meeting` the bookkeeping files of them both sides changed. `merged_in` says
    the target was merged into the branch after `V`; `covered` holds the commits of
    `V..T` that rule 4 accepts, none when it accepts none. `build_from` is
    `merge-base(T, P)`, the start of the build's diff. `trial` is the trial merge's
    reading where one was read (`with_trial`): `{"state", "tree", "paths", "why", "at"}`,
    `paths` the conflicted paths and `at` when git answered; None where none was. With a
    trial merge that took rule 3's re-check off, `owed` is false with `rule` still 3,
    and `why` says both; a trial read for a bookkeeping meeting alone leaves `rule` 2
    where it owes nothing and makes it 3 where it owes."""

    rule: int
    owed: bool
    head: str
    merge_base: str | None
    tip: str
    target_before: str
    moved: int | None = None
    meeting: tuple[str, ...] = ()
    shared: tuple[str, ...] = ()
    ignored: tuple[str, ...] = ()
    bookkeeping_meeting: tuple[str, ...] = ()
    merged_in: bool = False
    covered: tuple[str, ...] = ()
    build_from: str | None = None
    why: str | None = None
    trial: dict | None = None

    @property
    def ranges(self) -> dict[str, str | None]:
        """The two ranges a re-check reads: the target's change, `B0..P`, and the
        build's diff, `merge-base(T, P)..T`; None for one that could not be read."""
        return {"target": None if self.merge_base is None
                else f"{self.merge_base}..{self.target_before}",
                "build": None if self.build_from is None
                else f"{self.build_from}..{self.tip}"}

    def data(self) -> dict:
        return {"rule": self.rule, "owed": self.owed, "why": self.why,
                "head": self.head, "merge_base": self.merge_base, "tip": self.tip,
                "target_before": self.target_before, "moved": self.moved,
                "meeting": list(self.meeting), "shared": list(self.shared),
                "ignored": list(self.ignored),
                "bookkeeping_meeting": list(self.bookkeeping_meeting),
                "merged_in": self.merged_in,
                "covered": list(self.covered),
                "ranges": self.ranges,
                "trial": None if self.trial is None else dict(self.trial)}


def shared_globs(settings, repo: str) -> tuple[str, ...]:
    """The shared globs of builds in `repo`: the lockfiles, then the repo's own
    `shared_paths`. The drift gate reads them, and so does a carry, less the lockfiles
    the project's bookkeeping table lists in `checked_lockfiles`. The path of a workflow
    the repo's `ci` names is shared for a carry too, and this list does not hold it."""
    return tuple(dict.fromkeys(
        (*LOCKFILES, *own.build_setting(settings, repo, "shared_paths"))))


def is_shared(path: str, globs: Iterable[str]) -> bool:
    """Whether a glob of `globs` matches `path`, a path git names with `/`."""
    last = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path if "/" in glob else last, glob)
               for glob in globs)


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def _named(paths) -> str:
    """The first five of `paths`, then `...` where there are more."""
    paths = list(paths)
    return ", ".join(paths[:5]) + (", ..." if len(paths) > 5 else "")


def read(git: Git, *, head: str, merge_base: str | None, tip: str, target_before: str,
         globs: Iterable[str], ignore: Iterable[str] = (), listed: Iterable[str] = (),
         version_only: Iterable[str] = ()) -> Drift:
    """The drift of a build whose verdict read `head` with `merge_base` as its `B0`,
    at the tip `tip` with the target before it at `target_before`, `globs` being the
    shared globs of its repo, `ignore` the globs of the generated paths it leaves out,
    and `listed` and `version_only` its bookkeeping table's globs and version-only
    paths, read on each side (`bookkeeping.of_side`)."""
    globs, ignore = tuple(globs), tuple(ignore)
    listed, version_only = tuple(listed), tuple(version_only)
    at = {"head": head, "merge_base": merge_base, "tip": tip,
          "target_before": target_before}
    if merge_base is None:
        return Drift(OWED, owed=True, **at, why=(
            "the verdict's head had no single merge-base with the target, so what "
            "the target changed since can't be read"))
    if merge_base == target_before:
        return Drift(NOT_MOVED, owed=False, moved=0, **at)
    held = git.present([head, merge_base, tip, target_before])
    missing = [one for one in dict.fromkeys(at.values()) if one not in held]
    if missing:
        return Drift(OWED, owed=True, **at, why=(
            f"git does not hold {', '.join(one[:12] for one in missing)}, so what the "
            "target changed since the verdict can't be read"))
    moved = len(git.between(merge_base, target_before))
    bases = git.merge_bases(tip, target_before)
    if len(bases) != 1:
        return Drift(OWED, owed=True, moved=moved, **at, why=(
            f"the tip {tip[:12]} has {'no' if not bases else 'more than one'} "
            "merge-base with the target, so the build's paths can't be read"))
    build_from = bases[0]
    built = git.changed_paths(build_from, tip)
    changed = git.changed_paths(merge_base, target_before)
    both = built & changed
    on_shared = {one for one in changed if is_shared(one, globs)}
    generated = {one for one in both | on_shared if is_shared(one, ignore)}
    # A target-side bookkeeping file leaves both tests; a build-side one, the meeting.
    on_target = set(bookkeeping.of_side(git, (both | on_shared) - generated, merge_base,
                                        target_before, globs=listed,
                                        version_only=version_only))
    on_build = set(bookkeeping.of_side(git, both - generated - on_target, build_from,
                                       tip, globs=listed, version_only=version_only))
    listed_out = both & (on_target | on_build)
    ignored = set((both & generated) | listed_out
                  | (on_shared & (generated | on_target)))
    meeting = tuple(sorted(both - generated - listed_out))
    shared = tuple(sorted(on_shared - generated - on_target))
    whys = []
    if meeting or shared:
        parts = [f"{_plural(len(meeting), 'path')} the build changes"] if meeting else []
        parts += [f"{_plural(len(shared), 'shared path')}"] if shared else []
        whys.append(f"the target changed {' and '.join(parts)}")
    merged_in, covered = _merged_in(git, head=head, tip=tip, target_before=target_before,
                                    built=built, globs=globs, ignore=ignore,
                                    listed=listed, version_only=version_only,
                                    ignored=ignored, whys=whys)
    owed = bool(whys)
    rule = OWED if owed else MERGED_IN if merged_in else APART
    return Drift(rule, owed=owed, moved=moved, meeting=meeting, shared=shared,
                 ignored=tuple(sorted(ignored)),
                 bookkeeping_meeting=tuple(sorted(listed_out)),
                 merged_in=merged_in, covered=covered, build_from=build_from,
                 why="; ".join(whys) or None, **at)


def _merged_in(git: Git, *, head: str, tip: str, target_before: str,
               built: frozenset[str], globs: tuple[str, ...], ignore: tuple[str, ...],
               listed: tuple[str, ...], version_only: tuple[str, ...],
               ignored: set[str], whys: list[str]) -> tuple[bool, tuple[str, ...]]:
    """Whether the target was merged into the branch after `head`, and the commits of
    `head..tip` rule 4 accepts; adds to `whys` what keeps it from accepting them, and to
    `ignored` the paths of the build or shared it leaves out: by `ignore`, or as
    bookkeeping files on the side `head..tip`."""
    inside = git.between(head, tip)
    own_commits = git.between(head, tip, nor=[target_before])
    if len(own_commits) == len(inside):
        return False, ()
    unmerged = [one for one in own_commits if not _merges_target(git, one, target_before)]
    if unmerged:
        whys.append(f"the target was merged into the branch after the verdict, and "
                    f"{_plural(len(unmerged), 'commit')} since the verdict "
                    f"{'is' if len(unmerged) == 1 else 'are'} no merge of the target "
                    f"({', '.join(one[:12] for one in unmerged)})")
        return True, ()
    moved = git.changed_paths(head, tip)
    read_paths = {one for one in moved if one in built or is_shared(one, globs)}
    left_out = {one for one in read_paths if is_shared(one, ignore)}
    left_out |= set(bookkeeping.of_side(git, read_paths - left_out, head, tip,
                                        globs=listed, version_only=version_only))
    ignored |= left_out
    touched = sorted(read_paths - left_out)
    if touched:
        whys.append(f"the target was merged into the branch after the verdict, and "
                    f"the merge changes {_plural(len(touched), 'path')} of the build "
                    f"or shared ({', '.join(touched[:5])}"
                    + (", ..." if len(touched) > 5 else "") + ")")
        return True, ()
    return True, tuple(inside)


def _merges_target(git: Git, commit: str, target_before: str) -> bool:
    """Whether `commit` is a merge with a parent that is `target_before` or under it."""
    parents = git.parents(commit)
    return len(parents) > 1 and any(git.is_ancestor(one, target_before)
                                    for one in parents)


def newest_verdict(state: states.State, build: builds.Build,
                   step: str = findings.VERIFY_BUILD) -> states.Verdict | None:
    """The newest verdict on a report of `build` itself, not of a step of the user's
    own; with `step` such a step, the newest on a report of that step. None when none
    is recorded."""
    listed = [one for one in findings.verdicts_of(state, build)
              if findings.step_of(one) == step]
    return listed[-1] if listed else None


def of_build(state: states.State, build: builds.Build, status: builds.Status, git: Git,
             *, settings, step: str = findings.VERIFY_BUILD,
             run_trial: bool = False, ran: dict | None = None,
             from_head: str | None = None, from_base: str | None = None) -> Drift | None:
    """The drift of `build` at the head its `status` reads now, against its newest
    build verdict, or with `step` its newest verdict of that step; None when it has no
    such verdict, or no head or no target before it was read. `from_head` and
    `from_base` read from that head and merge-base instead, a lead's done-when answer's
    as well as a verdict's, and then no verdict is required. In a queue project, read
    with the trial merge (`with_trial`), for a counted meeting only where its
    `drift_merge` is `"on_conflict"`: run now with `run_trial`, else read from what is
    kept; `ran` is as `with_trial` takes it."""
    if from_head is None:
        verdict = newest_verdict(state, build, step)
        if verdict is None or not verdict.head:
            return None
        from_head = verdict.head
        from_base = verdict.merge_base
    if not from_head or status.head is None or status.target_before is None:
        return None
    listed = bookkeeping.table(settings, build.repo)
    generated = generated_globs(settings, build.repo)
    found = read(git, head=from_head, merge_base=from_base, tip=status.head,
                 target_before=status.target_before,
                 globs=shared_globs(settings, build.repo), ignore=generated,
                 listed=listed["paths"], version_only=listed["version_only"])
    if own.build_setting(settings, build.repo, "land") != own.LAND_QUEUE:
        return found
    return with_trial(found, git, repo=build.repo, generated=generated, run=run_trial,
                      ran=ran, counted=merges_on_conflict(settings, build.repo))


def merges_on_conflict(settings, repo: str) -> bool:
    """Whether `repo` is a queue project whose `drift_merge` is `"on_conflict"`."""
    return (own.build_setting(settings, repo, "land") == own.LAND_QUEUE
            and own.build_setting(settings, repo, "drift_merge")
            == own.DRIFT_MERGE_ON_CONFLICT)


def generated_globs(settings, repo: str) -> tuple[str, ...]:
    """The globs of `repo`'s `generated_files.paths`, none when it names none."""
    generated_files = own.generated_files(settings, repo)
    return () if generated_files is None else tuple(generated_files["paths"])


def with_trial(found: Drift, git: Git, *, repo: str, generated: Iterable[str],
               run: bool, ran: dict | None = None, env=None,
               counted: bool = True) -> Drift:
    """`found` read once more by a trial merge of its tip and target, at a tip that
    holds no merge of the target after the verdict's head: with `counted`, where rule 3
    owes a re-check; and where it owes none and `found.bookkeeping_meeting` is not
    empty. As it is elsewhere. With `run` the trial runs now in the repo at `git.root`
    and git's answer is kept (`trial.keep`); without it, the newest kept answer is read,
    and with none the trial reads `not read yet` and `found` is owed. A clean trial, or one
    whose every conflicted path a glob of `generated` matches, owes no re-check. `ran`,
    a dict one reading shares between its builds and reports, holds each run's answer
    by tip and target, so one reading runs a trial once for each. A trial read for a
    bookkeeping meeting alone owes the re-check under rule 3 where it does not meet it,
    its `why` naming the bookkeeping files."""
    from . import trial

    if found.build_from is None or found.merged_in:
        return found
    if found.owed:
        if not counted:
            return found
    elif found.bookkeeping_meeting:
        met = found.bookkeeping_meeting
        found = replace(found, why=(
            f"the target changed {_plural(len(met), 'bookkeeping file')} the build "
            f"changes ({_named(met)})"))
    else:
        return found
    tip, target = found.tip, found.target_before
    if run and ran is not None and (repo, tip, target) in ran:
        answer, at = ran[(repo, tip, target)]
    elif run:
        answer = trial.run(git.root, tip, target)
        try:
            row = trial.keep(repo, tip, target, answer, env=env)
        except (files.LockTimeout, OSError):
            row = None
        at = None if row is None else row["at"]
        if ran is not None:
            ran[(repo, tip, target)] = (answer, at)
    else:
        answer = trial.kept(repo, tip, target, env=env)
        if answer is None:
            return replace(found, rule=OWED, owed=True, trial={
                "state": TRIAL_NOT_READ_YET, "tree": None, "paths": [], "at": None,
                "why": "trial not read yet"},
                why=found.why if found.owed else f"{found.why}; trial not read yet")
        at = answer.get("at")
    read_now = {**_trial_of(answer, tuple(generated)), "at": at}
    met = read_now["state"] in (TRIAL_CLEAN, TRIAL_GENERATED)
    return replace(found, owed=not met, trial=read_now,
                   rule=found.rule if met else OWED,
                   why=f"{found.why}; {read_now['why']}" if found.why else read_now["why"])


def _trial_of(answer: dict, generated: tuple[str, ...]) -> dict:
    """A trial's reading from git's answer, its paths classified against `generated`."""
    paths = list(answer.get("paths") or ())
    said = {"tree": answer.get("tree"), "paths": paths}
    if answer.get("exit") == 0:
        return {"state": TRIAL_CLEAN, **said,
                "why": "trial merge clean: left to the lander"}
    if answer.get("exit") == 1 and paths and all(is_shared(one, generated)
                                                 for one in paths):
        return {"state": TRIAL_GENERATED, **said,
                "why": "trial merge: only generated files conflict"}
    if answer.get("exit") == 1:
        named = _named(paths)
        return {"state": TRIAL_CONFLICT, **said,
                "why": f"trial merge conflicts on {_plural(len(paths), 'path')}"
                       + (f" ({named})" if named else "")}
    return {"state": TRIAL_NOT_READ, **said,
            "why": f"trial merge not read: {answer.get('why') or 'git gave no answer'}"}


def line(stage: str, drift: dict, *, format_times: bool = False) -> str:
    """A build's drift in words, from its data: `target moved 4 commits under B2; 0
    paths meet` or `...; 2 paths meet: re-check owed`, with the shared and ignored
    paths changed and a merge into the branch after the count when there are any, then
    what a trial merge read (`...; trial merge clean: left to the lander (read <when>)`).
    A re-check owed with no path meeting and no shared path changed says why. The
    trial's time stays UTC ISO unless format_times."""
    if drift["rule"] == NOT_MOVED:
        return f"target has not moved under {stage}"
    if drift["moved"] is None or (drift["owed"] and drift["ranges"]["build"] is None):
        moved = ("" if drift["moved"] is None
                 else f"target moved {_plural(drift['moved'], 'commit')} under {stage}; ")
        return f"{moved}drift not read: {drift['why']}: re-check owed"
    meet = len(drift["meeting"])
    text = (f"target moved {_plural(drift['moved'], 'commit')} under {stage}; "
            f"{meet} {'path meets' if meet == 1 else 'paths meet'}")
    if drift["shared"]:
        text += f", {_plural(len(drift['shared']), 'shared path')} changed"
    if drift.get("ignored"):
        text += f", {_plural(len(drift['ignored']), 'ignored path')} changed"
    if drift["merged_in"]:
        text += ", merged into the branch"
    text += _trial_words(drift.get("trial"), format_times=format_times)
    if not drift["owed"]:
        return text
    # With no path meeting and no shared path changed, the counts don't say why.
    if not meet and not drift["shared"] and drift["why"]:
        return f"{text}: re-check owed: {drift['why']}"
    return text + ": re-check owed"


def _trial_words(trial: dict | None, *, format_times: bool = False) -> str:
    """The trial's part of a drift's line, with when git answered where it did; that
    time stays UTC ISO unless format_times."""
    if not trial:
        return ""
    words = {TRIAL_CLEAN: "trial merge clean: left to the lander",
             TRIAL_GENERATED: "trial merge: only generated files conflict",
             TRIAL_NOT_READ: "trial merge not read",
             TRIAL_NOT_READ_YET: "trial not read yet"}.get(trial["state"])
    if words is None:
        words = f"trial merge conflicts on {_plural(len(trial['paths']), 'path')}"
    if not trial.get("at"):
        return f"; {words}"
    at = times.moment(trial["at"]) if format_times else trial["at"]
    return f"; {words} (read {at})"  # noqa: MX7 -- generated notes keep UTC ISO


__all__ = ["LOCKFILES", "TRIAL_CLEAN", "TRIAL_GENERATED", "TRIAL_CONFLICT",
           "TRIAL_NOT_READ", "TRIAL_NOT_READ_YET", "NOT_MOVED", "APART", "OWED",
           "MERGED_IN", "Drift", "shared_globs", "generated_globs",
           "is_shared", "merges_on_conflict", "read", "newest_verdict", "of_build",
           "with_trial", "line"]
