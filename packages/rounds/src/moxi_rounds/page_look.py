"""The page look: whether a build's reviewer owes a look at its changed pages, opened in
a browser, before the build may finish.

**Which build owes it.** One whose commission recorded render settings
(`render_step.recorded`) with `enabled` true and `config_keys`, whose round's flow has
`render` and `verify-build`, neither skipped for its stage, and whose pages no pictures
are taken of here (`pictures_here`). A build commissioned before `config_keys` was
recorded owes none, however it stands; so does one whose flow has no reviewer.

**Can pictures be had here now?** `pictures_here` answers, from the `command_set` the
commission recorded, as the render step decides whom it judges
(`render_step.out_of_scope`), so the two never disagree. With it a judge reads the
pictures of the pages and the reviewer owes no look; without it the reviewer answers
for every file the recorded `render.paths` match.

**The rule.** At a head `H` a look is owed when a commit since `S` changes such a file,
each commit read by the paths it changes itself, as the render step reads one
(`render_step.own_change`), or, on a stage that names pages (`render_pages`), by every
commit since `S`. `S` is the later on the first-parent line of the last look and the
last render verdict that read a set (`last_reading`), so what a judge has read is not
looked at again: a page counts as seen only where somebody saw it. A render report counts
there only where it names the set its judge read (`set`); one that names none read no
pictures as far as rounds can tell, so it is passed over and the newest one before it
that names a set counts; a run read with no judge (`render_step.is_read_set`, while no
render finding is open) counts as the render step counts it. The last look is the head
of the build's newest report that lists a `[[look]]` (on a stage that names pages, one
under each name), else the build's base. Where the last look is not on the line to `H`
(the branch was rewritten), the commits can't be read and a look is owed.

**What answers it.** A build report that lists a `[[look]]` for each page opened; on a
stage that names pages, one under each name, word for word (`missing`). `verdict`
refuses a publishable report with none where one is owed at its `head`, and the
`verify-build` row is not done while one is owed at the tip (`checking.seen_of` keeps
this reading as `steps.Seen.look`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from . import builds, drift, findings, flows, render_step, skips, stages
from . import state as states
from .gitreads import Git

#: How many changed files the look's sentence names before it counts the rest.
NAMED_FILES = 5


@dataclass(frozen=True)
class Owed:
    """What the page look reads of a build at `head`: `owed`, whether a look is owed
    there, and `why`, in words, why it is or is not; `since`, `S`, the commit the
    commits are read from (None for a build the rule is not read for); `commits`, the
    commits since `S` that owe it, newest first; `paths`, the page files they change,
    sorted; `pages`, the names of the stage's pages, each of which needs a look under
    its own name; `stage` and `repo`, the build's."""

    owed: bool
    why: str
    since: str | None = None
    head: str | None = None
    commits: tuple[str, ...] = ()
    paths: tuple[str, ...] = ()
    pages: tuple[str, ...] = ()
    stage: str = ""
    repo: str = ""


def pictures_here(render: Mapping) -> bool:
    """Whether pictures can be had of the pages of a build whose commission recorded
    the render settings `render`: whether the project set a `render.command` then."""
    return bool(render.get("command_set"))


def out_of_scope(state: states.State, build: builds.Build) -> str | None:
    """Why `build` owes no page look whatever it changes, or None where the rule is
    read for it."""
    render = render_step.recorded(state, build)
    if render is None:
        return "commissioned with no render settings"
    if not render.get("enabled"):
        return "render.enabled was false at commission"
    if "config_keys" not in render:
        return "commissioned before the page look was recorded"
    for step in (render_step.RENDER, findings.VERIFY_BUILD):
        if not flows.has(state.steps, step):
            return f"the flow has no {step} step"
        if skips.is_skipped(state, step, build.stage):
            return f"{step} is skipped for {build.stage}"
    if pictures_here(render):
        return "a judge reads the pictures of its pages"
    return None


def last_look(state: states.State, build: builds.Build) -> states.Verdict | None:
    """The newest verdict on a report of `build` itself that lists a look, and on a
    stage that names pages a look under each name; None with none."""
    stage = stages.find(state, build.stage)
    pages = set(stage.render_pages) if stage is not None else set()
    listed = [one for one in findings.verdicts_of(state, build)
              if findings.step_of(one) == findings.VERIFY_BUILD and one.looks
              and one.head and pages <= {look["page"] for look in one.looks}]
    return listed[-1] if listed else None


def last_reading(state: states.State, build: builds.Build) -> tuple[int, str] | None:
    """The last render verdict of `build` that read a set, as `(its line, the commit it
    read)`: the newer of the newest render report's verdict that names its set's mark
    and the newest run read with no judge (`render_step.is_read_set`) while no render
    finding was open. None with neither. Unlike `render_step.last_verdict`, a render
    report that names no set is passed over here."""
    found = []
    named = [one for one in findings.verdicts_of(state, build)
             if findings.step_of(one) == render_step.RENDER and one.set_mark is not None
             and one.n is not None and one.head]
    if named:
        found.append((named[-1].n, str(named[-1].head)))
    for event in reversed(render_step.runs(state, build)):
        if (render_step.is_read_set(event)
                and not render_step.open_findings(state, build, before=event["n"])):
            found.append((event["n"], str(event["tip"])))
            break
    return max(found, default=None)


def _on_line(git: Git, since: str, head: str) -> bool:
    """Whether git holds both commits and `since` is `head` or an ancestor of it."""
    return (set(git.present([since, head])) == {since, head}
            and git.is_ancestor(since, head))


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def owed(state: states.State, build: builds.Build, git: Git, *,
         head: str | None) -> Owed:
    """The page look of `build` at `head`, read from git (`git`, the repo's). Raises
    `GitError` where git can't be read."""
    out = out_of_scope(state, build)
    shown = {"stage": build.stage, "repo": build.repo, "head": head}
    if out is not None:
        return Owed(owed=False, why=f"no page look owed: {out}", **shown)
    render = render_step.recorded(state, build) or {}
    globs = tuple(str(one) for one in render.get("paths") or ())
    stage = stages.find(state, build.stage)
    pages = tuple(stage.render_pages) if stage is not None else ()
    looked = last_look(state, build)
    since = build.base if looked is None else str(looked.head)
    if head is None:
        return Owed(owed=True, why=f"{build.stage} has no tip to read", since=since,
                    pages=pages, **shown)
    if not _on_line(git, since, head):
        return Owed(owed=True, pages=pages, since=since, **shown,
                    why=f"the last look at {since[:12]} is not on {build.stage}'s line "  # noqa: MX7 -- since is a commit
                        f"to {head[:12]}, so the commits since it can't be read")
    judged = last_reading(state, build)
    if (judged is not None and judged[1] != since and _on_line(git, since, judged[1])
            and _on_line(git, judged[1], head)):
        since = judged[1]
    target = git.branch(build.target)
    commits = () if since == head else tuple(git.between(since, head, first_parent=True))
    owing: list[str] = []
    changed: set[str] = set()
    for commit in commits:
        found = render_step.own_change(git, commit, target=target)
        hits = (set() if found is None
                else {path for path in found if drift.is_shared(path, globs)})
        if found is None or hits or pages:
            owing.append(commit)
            changed |= hits
    if not owing:
        why = (f"no page look owed: the last look read {head[:12]}" if since == head
               else f"no page look owed: no commit since {since[:12]} changes a page "  # noqa: MX7 -- since is a commit
                    "file")
        return Owed(owed=False, why=why, since=since, pages=pages, **shown)
    found_paths = tuple(sorted(changed))
    return Owed(owed=True, since=since, commits=tuple(owing), paths=found_paths,
                pages=pages, **shown,
                why=f"{_plural(len(owing), 'commit')} since {since[:12]} "  # noqa: MX7 -- since is a commit
                    + (f"change page files ({_files(found_paths)})" if found_paths
                       else f"on a stage that names its pages ({', '.join(pages)})"
                       if pages else "can't be read by the paths they change"))


def _files(paths: tuple[str, ...]) -> str:
    """`paths` in words, the first `NAMED_FILES` by name and the rest counted."""
    named = ", ".join(paths[:NAMED_FILES])
    rest = len(paths) - NAMED_FILES
    return named if rest <= 0 else f"{named} and {rest} more"


def missing(owed_: Owed, looked: Iterable[str]) -> tuple[str, ...]:
    """What a report with looks at the pages `looked` leaves owed of `owed_`: the
    stage's page names with no look under them, word for word; on a stage that names
    none, `("",)` where it lists no look at all. Empty where nothing is owed or the
    looks answer it."""
    if not owed_.owed:
        return ()
    pages = set(looked)
    if owed_.pages:
        return tuple(one for one in owed_.pages if one not in pages)
    return () if pages else ("",)


def said(owed_: Owed, *, left: Iterable[str] = ()) -> str:
    """What the page look `owed_` asks of the build's reviewer, in words: what changed,
    what to open and what to write; `left`, the stage's page names that still need a
    look."""
    head = (owed_.head or "")[:12] or "the tip"
    if owed_.paths:
        what = f"{owed_.stage} changes page files ({_files(owed_.paths)})"
    elif owed_.pages:
        what = f"{owed_.stage} names its pages ({', '.join(owed_.pages)})"
    else:
        what = f"{owed_.stage} owes a page look ({owed_.why})"
    text = (f"{what}, and {owed_.repo} has no way yet to take their pictures, so its "
            f"reviewer looks: open each changed page in a browser at {head} and add a "
            "[[look]] for it to the report, page = the page you opened, saw = what you "
            "saw")
    names = [one for one in left if one]
    if owed_.pages:
        text += (f"; the stage names its pages, so page is each name word for word, and "
                 f"these still need one: {', '.join(names or owed_.pages)}")
    else:
        text += ("; where a changed file draws no page, page is the file, and saw says "
                 "so")
    return text


__all__ = ["NAMED_FILES", "Owed", "last_look", "last_reading", "missing", "out_of_scope",
           "owed", "pictures_here", "said"]
