"""`merge-target`: merge a build's target into its branch, in the build's worktree,
rebuilding the generated files the merge left conflicted and settling the files the
project's own commands settle in a merge.

`merge_target(name, stage)` acts on the worktree `commission` made for the open build of
the stage (its marker names the build), wherever it is called from, in a project with
`generated_files` or `settled_files`. It writes nothing in the round's log; check, drift
and finish read the branch from git as for any merge.

**It refuses**, doing nothing, when: no such open build is found; the build's worktree
is gone, was made on another machine, holds no marker naming the build, or has another
branch checked out; the repo has neither `generated_files` nor `settled_files`; the
target is no local branch; a rebase, cherry-pick or revert is under way there, or a
merge of something other than the target's head or a commit under it; with no merge of
the target under way, the worktree holds any change, tracked or untracked and not
ignored; with one under way, a path outside `paths` is unmerged, or a change outside
`paths` is not staged (in a project with no `generated_files`, any change not staged);
or a process of an earlier rebuild there still runs after it was
asked to end (`rebuilding.end_leftovers`).

**A fresh run** (no merge under way) reads the target's head from its local branch. When
the branch already holds it, nothing is done. Otherwise it runs `git merge --no-ff
--no-edit -m "Merge branch '<target>' into <branch>" <head>` under
`finishing.MERGE_TIMEOUT_S`:

- clean: git commits it, running a merge's hooks. Where both sides changed a path of
  `settled_files.paths` (`rebuilding.to_settle`) the merge is stopped before its commit,
  the project's commands settle those files, and `rebuilding.rebuild` commits it;
- a conflict on generated paths alone: the rebuild (`rebuilding.rebuild`), the merged
  files settled in it too where the merge owes them, with that message, the commit
  carrying the `Commit-Check:` line the repo module gives;
- a conflict on a source: git's conflict is left as git left it, not aborted, and the
  unmerged sources and generated paths are named. The builder resolves and stages the
  sources, then runs it again;
- stopped with nothing unmerged (a hook refused the merge): aborted, so the worktree is
  as it was, with git's output.

**A continuing run** (the target's merge under way, the refusals passed) always runs the
rebuild, where the repo has `generated_files`, and settles the files the merge
owes, with the same message, whether or not a generated path is unmerged: the sources
were resolved by hand, so the outputs git merged may not match them. When the merge
under way is of an older commit of the target (the target moved on after it began), that
commit is what is merged: the result names it and the target's head, and does not count
as the branch holding the target; the next run merges the rest.

**A failed rebuild**, or a command of `settled_files` that fails (`Merged.unsettled`),
commits nothing and changes nothing of the builder's: before the rebuild, what the merge
left is saved (`rebuilding.snapshot`: every index entry, a conflicted path's three
stages among them, the working-tree bytes of each path that differs from the index, and
the untracked files), and after a failure it is put back (`rebuilding.restore`), even
where a hook refused after the rebuild was staged. The merge stays under way with the
builder's staged resolution and the generated paths as git's merge left them, so running
it again starts from the same state. The ways on are to fix the sources and run it
again, or `git merge --abort`. A command that committed or ended the merge
(`Merged.moved_from`) is the one failure not put back, since the saved index would be laid
over another commit: the worktree stays as the command left it, and the failure names
the commit the branch was at and `git reset --hard` to it as the way back.

Its git reads and staging follow `rebuilding` (`-z`, literal pathspecs on stdin, commands
found on `PATH` with no shell), so it runs the same on every system.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import builds, checking, folders, places, rebuilding, write
from . import settings as own
from . import state as states
from .errors import Refused, RoundsError, Unmet
from .gitreads import Git

#: How a run ended: the branch already held the target, a clean merge (`rebuilt` then
#: names what the commands of `settled_files` changed), a rebuilt merge,
#: a source conflict left for the builder, a failed rebuild put back, or a merge that
#: stopped with no conflict (a hook refused it), aborted.
ALREADY, MERGED, REBUILT, CONFLICT, FAILED, STOPPED = (
    "already", "merged", "rebuilt", "conflict", "failed", "stopped")


@dataclass(frozen=True)
class Merged:
    """What `merge_target` did: `outcome`, one of the outcomes above; `worktree`;
    `target` and its head `head`; `merged_commit`, the target's commit this run merged or
    tried to (`head`, or an older one a continuing run found under way); `commit`, the
    branch's head after it; `rebuilt`, the
    paths a rebuild staged; `sources` and `generated_paths`, the unmerged paths a conflict
    left; `failure` and `output`, why a rebuild or a merge failed and the failing step's
    output; `no_line`, why a rebuilt merge carries no `Commit-Check:` line; `unsettled`,
    whether the failure is of a command of `settled_files`; `moved_from`, the commit the
    branch was at when a command committed or ended the merge, which is then not put
    back."""

    outcome: str
    worktree: Path
    target: str
    head: str
    commit: str | None = None
    rebuilt: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    generated_paths: tuple[str, ...] = ()
    failure: str | None = None
    output: str = ""
    no_line: str | None = None
    merged_commit: str | None = None
    unsettled: bool = False
    moved_from: str | None = None

    @property
    def target_moved(self) -> bool:
        """Whether the target moved on past the commit this run merged."""
        return self.merged_commit is not None and self.merged_commit != self.head

    @property
    def holds_target(self) -> bool:
        return self.outcome in (ALREADY, MERGED, REBUILT) and not self.target_moved


def _again(name: str, stage: str) -> str:
    return f"moxi rounds merge-target {name} {stage}"


def _build(name: str, stage: str, settings) -> tuple[builds.Build, dict]:
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    view = write.look(write.Where(home.project, home.rounds_dir, slug))
    state = view.state
    build = builds.current(state, stage)
    show = f"moxi rounds show {name}"
    if build is None or build.ended is not None or state.status != states.OPEN:
        how = ("was never commissioned" if build is None
               else f"has no open build: its last one is {build.ended}"
               if build.ended is not None else "is in a round that has ended")
        raise Refused([Unmet(f"{stage} of {name} {how}, so there is no branch to merge "
                             "the target into", show)])
    return build, checking.commission_of(state, build)


def _worktree(build: builds.Build, commissioned: dict, *, name: str, stage: str) -> Path:
    """The build's worktree, refused unless it is there, on this machine, marked as the
    build's, and has the build's branch checked out."""
    show = f"moxi rounds show {name}"
    worktree = Path(places.expand_home(commissioned.get("worktree") or ""))
    if not places.made_here(commissioned, unrecorded_is_here=True):
        raise Refused([Unmet(f"the worktree of {stage} was made on "
                             f"{commissioned.get('host')}",
                             f"run moxi rounds merge-target on {commissioned.get('host')}")])
    if not commissioned.get("worktree") or not worktree.is_dir():
        raise Refused([Unmet(f"the worktree {worktree} of {stage} is not there", show)])
    marker = places.worktree_marker(worktree)
    if marker is None or not marker.names(round=name, stage=stage, repo=build.repo,
                                          branch=build.branch):
        raise Refused([Unmet(f"the folder {worktree} holds no marker naming {stage} of "
                             f"{name}, so rounds can't tell it made it for the build",
                             show)])
    branch = Git(worktree).checked_out()
    if branch != build.branch:
        raise Refused([Unmet(
            f"the worktree {worktree} has {branch or 'a detached head'} checked out, not "
            f"the build's branch {build.branch}",
            f"git switch {build.branch} in {worktree}, then {_again(name, stage)}")])
    return worktree


def _under_way(git: Git, git_dir: Path) -> str | None:
    """The act other than a merge under way in the checkout, if any."""
    if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists():
        return "a rebase"
    for head, what in (("CHERRY_PICK_HEAD", "a cherry-pick"), ("REVERT_HEAD", "a revert")):
        if git._run("rev-parse", "--verify", "--quiet", head, ok=(0, 1))[0] == 0:
            return what
    return None


def _merge_head(git: Git) -> str | None:
    code, out = git._run("rev-parse", "--verify", "--quiet", "MERGE_HEAD", ok=(0, 1))
    return out.strip() if code == 0 else None


def merge_target(name: str, stage: str, *, settings=None) -> Merged:
    """Merge the target of `stage`'s open build in round `name` into its branch, in the
    build's worktree, rebuilding the generated files a merge left conflicted, as this
    module's docstring says. Raises `Refused` with every condition it is refused on."""
    settings = own.load() if settings is None else settings
    project, slug = folders.split(name)
    name = f"{folders.home(project, settings).project}/{slug}"
    build, commissioned = _build(name, stage, settings)
    generated_files = own.generated_files(settings, build.repo)
    settled_files = own.settled_files(settings, build.repo)
    if generated_files is None and settled_files is None:
        raise Refused([Unmet(
            f"the repo {build.repo} names no generated_files and no settled_files, so "
            "there is nothing for rounds to rebuild or settle in a merge",
            f"git merge --no-ff {build.target} in the build's worktree")])
    worktree = _worktree(build, commissioned, name=name, stage=stage)
    try:
        _key, root = folders.root(build.repo)
    except RoundsError as exc:
        raise Refused([Unmet(exc.reason, exc.fix or "moxi projects list")]) from None
    head = Git(root).branch(build.target)
    if head is None:
        raise Refused([Unmet(f"the target {build.target} is no local branch of "
                             f"{build.repo}", f"moxi rounds show {name}")])
    git = Git(worktree)
    again = _again(name, stage)
    other = _under_way(git, rebuilding.git_dir(worktree))
    if other is not None:
        raise Refused([Unmet(f"{other} is under way in {worktree}",
                             f"finish or abort it there, then {again}")])
    merging = _merge_head(git)
    if merging is not None and not git.is_ancestor(merging, head):
        raise Refused([Unmet(
            f"a merge of {merging[:12]} is under way in {worktree}, and that is not "
            f"{build.target}'s head {head[:12]} or a commit under it",
            f"git merge --abort in {worktree}, then {again}")])
    globs = [] if generated_files is None else generated_files["paths"]
    if merging is None and git.has_changes():
        raise Refused([Unmet(f"the worktree {worktree} holds a change not committed: a "
                             "tracked change or an untracked path",
                             f"commit or put away what is not committed, then {again}")])
    if merging is not None:
        unmet = []
        sources = [one for one in rebuilding.unmerged(git)
                   if not rebuilding.is_generated(one, globs)]
        if sources:
            unmet.append(Unmet(f"the merge leaves sources unmerged: {', '.join(sources)}",
                               f"resolve them and git add them, then {again}"))
        loose = [one for one in rebuilding.changed(git)
                 if not rebuilding.is_generated(one, globs) and one not in sources]
        if loose:
            what = ("a change is not staged" if generated_files is None
                    else "a change outside generated_files.paths is not staged")
            unmet.append(Unmet(f"{what}: {', '.join(loose)}",
                               f"git add what resolves the merge and put the rest away, "
                               f"then {again}"))
        if unmet:
            raise Refused(unmet)
    left = rebuilding.end_leftovers(worktree)
    if left:
        raise Refused([Unmet(rebuilding.leftovers_line(left),
                             f"end that process, then {again}")])
    message = f"Merge branch '{build.target}' into {build.branch}"
    if merging is None:
        tip = git.branch(build.branch)
        if tip is not None and git.is_ancestor(head, tip):
            return Merged(ALREADY, worktree, build.target, head, commit=tip,
                          merged_commit=head)
        from .finishing import MergeGit

        settles = None if tip is None else rebuilding.to_settle(
            git, settled_files, target=head, tip=tip)
        there = MergeGit(worktree)
        code, output = (there.merge(head, message) if settles is None
                        else there.start_merge(head))
        if code == 0 and settles is not None:
            return _conclude(worktree, build, head, None, settles, message, took=head,
                             outcome=MERGED)
        if code == 0:
            return Merged(MERGED, worktree, build.target, head,
                          commit=git.branch(build.branch), merged_commit=head)
        stopped = rebuilding.unmerged(git) if _merge_head(git) is not None else []
        if not stopped:
            # Stopped with nothing unmerged (a hook refused it): taken back whole, so
            # the worktree is as it was.
            if _merge_head(git) is not None:
                git._run("merge", "--abort")
            first = next((line.strip() for line in output.splitlines() if line.strip()),
                         f"git merge exited {code}")
            return Merged(STOPPED, worktree, build.target, head, failure=first,
                          output=output, merged_commit=head)
        sources = tuple(one for one in stopped if not rebuilding.is_generated(one, globs))
        if sources:
            return Merged(CONFLICT, worktree, build.target, head, sources=sources,
                          generated_paths=tuple(one for one in stopped
                                                if one not in sources),
                          merged_commit=head)
    took = head if merging is None else merging
    tip = git.branch(build.branch)
    settles = None if tip is None else rebuilding.to_settle(
        git, settled_files, target=took, tip=tip)
    return _conclude(worktree, build, head, generated_files, settles, message, took=took,
                     outcome=MERGED if generated_files is None else REBUILT)


def _conclude(worktree: Path, build: builds.Build, head: str, generated_files: dict | None,
              settles: dict | None, message: str, *, took: str, outcome: str) -> Merged:
    """Rebuild, settle and commit the merge of the target's commit `took` under way in
    `worktree`, `outcome` when it goes through; a failure puts back what the merge left."""
    saved = rebuilding.snapshot(worktree)
    done = rebuilding.rebuild(worktree, generated_files, message, settled_files=settles)
    if done.ok:
        return Merged(outcome, worktree, build.target, head, commit=done.commit,
                      rebuilt=done.staged, no_line=done.no_line, merged_commit=took)
    if done.moved_from is None:
        rebuilding.restore(worktree, saved)
    return Merged(FAILED, worktree, build.target, head, generated_paths=done.generated_paths,
                  failure=done.failure, output=done.output, no_line=done.no_line,
                  merged_commit=took, unsettled=done.unsettled, moved_from=done.moved_from)


__all__ = ["ALREADY", "MERGED", "REBUILT", "CONFLICT", "FAILED", "STOPPED", "Merged",
           "merge_target"]
