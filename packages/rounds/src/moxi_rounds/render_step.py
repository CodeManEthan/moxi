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
paths it changes against its first parent, so a merge of the target into the branch is
read as the change it brings. Where git does not hold `A`, or `A` is neither `T` nor an
ancestor of it, the commits can't be read and the step is owed.

`owed` reads this from git into an `Owed`, which `checking.seen_of` keeps as
`steps.Seen.render`; `logged` gives the log-only reading `numbers` counts time by.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from . import builds, drift, findings, stages
from . import settings as own
from . import state as states
from .gitreads import Git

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
    missing = {str(one.get("page")) if isinstance(one, Mapping) else str(one)
               for one in event.get("missing") or ()}
    return page not in missing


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

    def owes(commit: str) -> bool:
        # A commit's own change, against its first parent; a root commit has none to
        # read against, so it owes.
        if commit not in changed:
            parents = git.parents(commit)
            changed[commit] = (git.changed_paths(parents[0], commit) if parents
                               else None)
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


__all__ = [
    # keep-sorted start
    "AT_BASE",
    "AT_TIP",
    "Owed",
    "RAN",
    "RENDER",
    "SHOT_AT",
    "is_base_set",
    "is_empty_set",
    "last_verdict",
    "logged",
    "open_findings",
    "out_of_scope",
    "owed",
    "recorded",
    "runs",
    # keep-sorted end
]
