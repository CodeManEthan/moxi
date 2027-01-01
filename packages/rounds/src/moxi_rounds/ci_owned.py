"""The branch Moxi owns on a project's repo on GitHub, for one build: written down, then
made, moved only from a commit on record, and removed only as the record names it. It
pushes only what the project's own builds made, only to the repo the person's yes names
(`ci_yes`), only under one address and as the account that yes names, and it changes or
removes nothing else. Every doubt ends in no write, with words that say what differed
and what to do.

**The records** are the round's own events of one type, `BRANCH` (`owned.branch`), each
with the `stage`, the `act`, the branch `name`, the `commit`, the entry the yes was read
from (`entry`, as the person writes it) and, where there is one, the commit the branch was
at before (`was`) or what git or a hook said (`said`). The acts: `named` (the name and the
commit about to be pushed, written before the push), `pushed` (the push was made),
`not pushed` (it was refused or gave no answer), and at the build's end `removed`,
`absent`, `left alone` and `left` (a removal that failed and is owed). A reader that
knows none of this reads them as any event it doesn't know: the log is read whatever
types it holds. No reader of the `ci` table's records (`ci.read`, `check.ran`) meets
one.

**Before a push** (`push`), in order:

1. The yes is read again (`ci_yes.read`). One that has ended, or couldn't be read,
   stops the push.
2. git is asked which addresses `git push origin` would reach with origin's push
   addresses emptied and set to the one address (`address`), as the push sets them; any
   other answer stops it, naming the setting that rewrites it, or the git too old to
   empty the list (`OLDEST_GIT`).
3. The repo is asked what it has (`git ls-remote`, at the one address). The head of the
   build's target there must be in the tip, or GitHub is ahead and nothing goes out.
4. Every commit the push would add must be one of three: this build's own (in the tip
   and neither in the target here nor in another open build's branch); one a build
   that landed here had sent there under this same entry, by a push recorded as made;
   or the merge a finish recorded for such a landing, when its files are that build's
   tip's. Anything else stops the push, counted.
5. The branch is named and written down with the commit before it is made. The name is
   `moxi/<branch>-<6 characters>`, the last part at random, kept for the build once on
   record. It is made only where nothing has the name, and moved only from a commit the
   record names, by `--force-with-lease` naming that commit. A branch there at any
   other commit is left alone and named. After a crash, a branch there at a commit the
   record names is the build's, and one at the tip was pushed.
6. The push goes through `origin` by name, so the repo's own hooks see it, with its push
   addresses emptied and set to the one address for that command alone, the sign-in
   `gh`'s for github.com, no tags and no submodules whatever git's settings say. A
   refusal is quoted and recorded as no push made.

**At the build's end** (`remove`): the branch the record names, at a commit it names, is
deleted through the hooks, with the yes it was made under read again first. One moved,
or under a yes that has since ended, is left alone and named; one gone is `absent`. A
delete that fails, or a yes that couldn't be read, is `left`: owed. `owed` lists every
owed one of an ended build, and `remove_owed` tries one again from its records alone,
recording nothing; `drop --leftovers --refs --remove` does that through
`ci_refs.account`, only where `sweep.armed` and `sweep.refs_armed` both let it. Nothing
here works from a prefix: only from the records.
"""

from __future__ import annotations

import secrets
import string
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from moxi import git as core_git

from . import builds, checking, ci_yes, folders, gitreads, log, write
from . import state as states
from .errors import NoLog, RoundsError, SharedFolder, Unmet, Unreadable

#: The type of every record of an owned branch.
BRANCH = "owned.branch"

#: The acts a record says.
NAMED = "named"
PUSHED = "pushed"
NOT_PUSHED = "not pushed"
REMOVED = "removed"
ABSENT = "absent"
LEFT_ALONE = "left alone"
LEFT = "left"

#: What every owned branch's name starts with.
PREFIX = "moxi/"
#: How many characters at random end a name.
TAG_CHARS = 6
#: The oldest git whose empty `remote.origin.pushurl` empties origin's push addresses.
OLDEST_GIT = "2.46.0"
#: How long each git call that reaches the remote may take.
TIMEOUT_S = checking.PUSH_TIMEOUT_S

#: What a push stopped at, as `Outcome.stop` says it.
YES_ENDED = "yes ended"
YES_UNREAD = "yes unread"
ADDRESS = "address"
UNREAD = "unread"
AHEAD = "ahead"
FOREIGN = "foreign"
TAKEN = "taken"
REFUSED = "refused"

_TAG_LETTERS = string.ascii_lowercase + string.digits
_NAME_TRIES = 5


def address(entry: ci_yes.Entry) -> str:
    """The one address a push under the yes `entry` goes to, and the repo is read at."""
    return entry.url


def _credential() -> tuple[str, ...]:
    """The `-c` settings that make git sign in to github.com as `gh` does, and only so."""
    key = "credential.https://github.com.helper"
    return ("-c", f"{key}=", "-c", f"{key}=!gh auth git-credential")


def _pinned(url: str) -> tuple[str, ...]:
    """The `-c` settings that give origin the one push address `url` for one command."""
    return ("-c", "remote.origin.pushurl=", "-c", f"remote.origin.pushurl={url}")


#: The `-c` settings and options that keep tags and submodules out of a push.
_NO_TAGS = ("-c", "push.followTags=false", "-c", "push.recurseSubmodules=no",
            "-c", "submodule.recurse=false")


@dataclass(frozen=True)
class Outcome:
    """What a push or a removal came to: `ok`, the branch `name` and `commit`, `stop`
    (what it stopped at, None when it didn't), the `act` recorded last, and its `words`."""

    ok: bool
    words: str
    name: str | None = None
    commit: str | None = None
    stop: str | None = None
    act: str | None = None


def _stopped(stop: str, words: str, **more) -> Outcome:
    return Outcome(ok=False, words=words, stop=stop, **more)


# -- the records -------------------------------------------------------------------------

@dataclass(frozen=True)
class Owned:
    """What the records of one build say of its branch: the `name`, the `entry` it was
    made under, every commit named for it (`named`), those pushed as made (`pushed`),
    and the `last` record."""

    name: str
    entry: str
    named: tuple[str, ...]
    pushed: tuple[str, ...]
    last: Mapping

    @property
    def is_owed(self) -> bool:
        """Whether the branch may still be there for its removal to do."""
        return self.last.get("act") in (NAMED, PUSHED, NOT_PUSHED, LEFT)


def records(state: states.State, build: builds.Build) -> list[Mapping]:
    """The build's own records of its branch, oldest first: from its commission up to
    the next commission of the stage."""
    later = [one.n for one in builds.builds(state) if one.stage == build.stage
             and one.n > build.n]
    end = min(later, default=None)
    return [event for event in state.history
            if event["type"] == BRANCH and event.get("stage") == build.stage
            and event["n"] > build.n and (end is None or event["n"] < end)]


def owned(state: states.State, build: builds.Build) -> Owned | None:
    """What the build's records say of its branch, or None where none names one."""
    found = [one for one in records(state, build)
             if isinstance(one.get("name"), str) and isinstance(one.get("entry"), str)]
    if not found:
        return None
    last = found[-1]
    same = [one for one in found if one["name"] == last["name"]]
    named = tuple(dict.fromkeys(one["commit"] for one in same
                                if gitreads.is_id(one.get("commit"))))
    pushed = tuple(dict.fromkeys(one["commit"] for one in same
                                 if one.get("act") == PUSHED and gitreads.is_id(one.get("commit"))))
    return Owned(last["name"], last["entry"], named, pushed, last)


def _fields(stage: str, act: str, name: str, commit: str | None, entry: ci_yes.Entry | str,
            **more) -> dict:
    text = entry if isinstance(entry, str) else entry.text()
    fields = {"stage": stage, "act": act, "name": name, "commit": commit, "entry": text}
    fields.update({key: value for key, value in more.items() if value is not None})
    return fields


def _record(where: write.Where, build: builds.Build, fields: Mapping, *, by: str,
            current_only: bool = True) -> None:
    """Append one record; with `current_only`, while the build is still the stage's
    last one."""

    def same_build(view: write.View) -> Unmet | None:
        now = builds.current(view.state, build.stage)
        if current_only and (now is None or now.n != build.n):
            return Unmet(f"{build.stage} was commissioned again, so nothing is recorded",
                         "check the new build")
        return None

    write.record(where, by=by, gates=[same_build],
                 event=lambda _view, _result: write.Entry(BRANCH, dict(fields)))


# -- reading git ---------------------------------------------------------------------------

def _git(root: Path, *args: str) -> core_git.Answer:
    return gitreads.remote(root, *args, timeout_s=TIMEOUT_S)


def _lines(answer: core_git.Answer) -> list[str]:
    return [line.strip() for line in answer.out.decode("utf-8", "replace").splitlines()
            if line.strip()]


def _rewrites(root: Path) -> list[str]:
    """Each `url.*.insteadOf` and `url.*.pushInsteadOf` setting git has for the repo."""
    answer = gitreads.Git(root).answer("config", "--get-regexp",
                                       r"^url\..*\.(push)?insteadof$")
    return _lines(answer) if answer.ok else []


def _check_address(root: Path, url: str) -> Outcome | None:
    """None when `git push origin`, with the push addresses the push sets, reaches `url`
    alone; else the outcome that stops the push."""
    answer = gitreads.Git(root).answer(*_pinned(url), "remote", "get-url", "--push",
                                       "--all", "origin", timeout_s=TIMEOUT_S)
    if not answer.ok:
        return _stopped(UNREAD, f"git couldn't say where the push would go: "
                                f"{gitreads.failure(answer)}. Nothing was pushed.")
    reached = answer.out.decode("utf-8", "replace").splitlines()
    if reached == [url]:
        return None
    if len(reached) > 1:
        return _stopped(ADDRESS, (
            f"This git doesn't empty origin's push addresses for one command, so the push "
            f"would reach {', '.join(one or '(empty)' for one in reached)} and not "
            f"{url} alone. Git {OLDEST_GIT} or later does: update git, then check again. "
            "Nothing was pushed."))
    rewrites = _rewrites(root)
    named = (f" The setting {'; '.join(rewrites)} rewrites it: take it out, or make it "
             "leave that address alone, then check again." if rewrites else
             " Set origin so that it reaches that address alone, then check again.")
    return _stopped(ADDRESS, f"git would push to {reached[0] if reached else 'nothing'} "
                             f"and not {url}.{named} Nothing was pushed.")


def _remote_refs(root: Path, url: str) -> dict[str, str] | str:
    """Every ref the repo at `url` has, with its commit; or what git said when it
    couldn't list them."""
    answer = _git(root, *_credential(), "ls-remote", url)
    if not answer.ok:
        return gitreads.told(answer, "ls-remote") or f"git ls-remote exited {answer.code}"
    found = {}
    for line in _lines(answer):
        parts = line.split()
        if len(parts) == 2 and gitreads.is_id(parts[0]):
            found[parts[1]] = parts[0]
    return found


def _have(root: Path, commits: Iterable[str]) -> list[str]:
    """Those of `commits` that are commits here."""
    asked = list(dict.fromkeys(commits))
    if not asked:
        return []
    answer = gitreads.Git(root).answer("cat-file", "--batch-check=%(objectname) %(objecttype)",
                                       stdin_data="\n".join(asked) + "\n")
    if not answer.ok:
        return []
    return [line.split()[0] for line in _lines(answer) if line.endswith(" commit")]


def _rev_list(root: Path, *args: str) -> list[str] | None:
    answer = gitreads.Git(root).answer("rev-list", *args, "--")
    return _lines(answer) if answer.ok else None


def _is_in(root: Path, commit: str, tip: str) -> bool:
    return gitreads.Git(root).answer("merge-base", "--is-ancestor", commit, tip).ok


def _tree(root: Path, commit: str) -> str | None:
    answer = gitreads.Git(root).answer("rev-parse", f"{commit}^{{tree}}")
    return _lines(answer)[0] if answer.ok and _lines(answer) else None


def _head(root: Path, branch: str) -> str | None:
    answer = gitreads.Git(root).answer("rev-parse", "--verify", "--quiet",
                                       f"refs/heads/{branch}^{{commit}}")
    return _lines(answer)[0] if answer.ok and _lines(answer) else None


# -- what the project's builds did -------------------------------------------------------

@dataclass
class _Project:
    """What every round of a project says, for the three kinds: each landed build's
    commits pushed as made under an entry (`sent`, by entry), its recorded landings
    (`landings`, by entry, with the tips pushed), and the branch of every open build
    (`open_branches`); `unreadable`, why any log couldn't be read."""

    sent: dict[str, list[str]] = field(default_factory=dict)
    landings: dict[str, list[builds.Landing]] = field(default_factory=dict)
    open_branches: dict[str, str] = field(default_factory=dict)
    unreadable: list[str] = field(default_factory=list)


def _project(repo: str, settings) -> _Project:
    found = _Project()
    homes, unresolved = folders.homes(settings)
    found.unreadable.extend(exc.reason for exc in unresolved if isinstance(exc, SharedFolder))
    for home in homes:
        for slug in folders.slugs(home.rounds_dir):
            try:
                state = states.fold(log.read_round(log.round_log(home.round_dir(slug))))
            except NoLog:
                continue
            except (Unreadable, OSError) as exc:
                found.unreadable.append(f"the log of {home.project}/{slug} can't be read: "
                                        f"{getattr(exc, 'reason', exc)}")
                continue
            for build in builds.builds(state):
                if build.repo != repo:
                    continue
                if build.ended is None:
                    found.open_branches[build.branch] = f"{home.project}/{slug} {build.stage}"
                mine = owned(state, build)
                if mine is None or not build.landings or not mine.pushed:
                    continue
                found.sent.setdefault(mine.entry, []).extend(mine.pushed)
                found.landings.setdefault(mine.entry, []).extend(
                    one for one in build.landings if one.tip in mine.pushed)
    return found


# -- the push ----------------------------------------------------------------------------

def _new_name(branch: str, taken: Mapping[str, str]) -> str | None:
    for _ in range(_NAME_TRIES):
        tag = "".join(secrets.choice(_TAG_LETTERS) for _ in range(TAG_CHARS))
        name = f"{PREFIX}{branch}-{tag}"
        if f"refs/heads/{name}" not in taken:
            return name
    return None


def _kinds(root: Path, build: builds.Build, entry: ci_yes.Entry, tip: str,
           have: list[str], project: _Project) -> Outcome | None:
    """None when every commit the push would add is one of the three kinds; else the
    outcome that stops it, with the others counted."""
    new = _rev_list(root, tip, *(f"^{one}" for one in have))
    if new is None:
        return _stopped(UNREAD, "git couldn't list the commits the push would add. "
                                "Nothing was pushed.")
    if not new:
        return None
    target_here = _head(root, build.target)
    others = [head for branch, _name in project.open_branches.items()
              if branch != build.branch and (head := _head(root, branch)) is not None]
    excluded = [*(f"^{one}" for one in have), *(f"^{one}" for one in others)]
    if target_here is not None:
        excluded.append(f"^{target_here}")
    own = _rev_list(root, tip, *excluded)
    sent_tips = _have(root, project.sent.get(entry.text(), []))
    sent = (_rev_list(root, *sent_tips, *(f"^{one}" for one in have))
            if sent_tips else [])
    if own is None or sent is None:
        return _stopped(UNREAD, "git couldn't list the commits the push would add. "
                                "Nothing was pushed.")
    merges = {one.landing for one in project.landings.get(entry.text(), [])
              if not one.fast_forward and _tree(root, one.landing) is not None
              and _tree(root, one.landing) == _tree(root, one.tip)}
    allowed = set(own) | set(sent) | merges
    foreign = [one for one in new if one not in allowed]
    if not foreign:
        return None
    on_target = ([one for one in foreign if _is_in(root, one, target_here)]
                 if target_here is not None else [])
    if on_target:
        count = len(on_target)
        return _stopped(FOREIGN, (
            f"{build.target} has {count} commit{'s' if count != 1 else ''} that GitHub "
            f"doesn't have and that no build sent there. Push {build.target} first. "
            "Nothing was pushed."))
    count = len(foreign)
    return _stopped(FOREIGN, (
        f"{build.branch} holds {count} commit{'s' if count != 1 else ''} that GitHub "
        "doesn't have and that are neither this build's own nor sent there by a build "
        "that landed, such as another open build's. Take them out of the build, or land "
        "that build first. Nothing was pushed."))


def _yes(entry: ci_yes.Entry, root: Path) -> Outcome | None:
    answer = ci_yes.read(entry, root=root)
    if isinstance(answer, ci_yes.Ended):
        return _stopped(YES_ENDED, answer.words())
    if isinstance(answer, ci_yes.Unread):
        return _stopped(YES_UNREAD, answer.words())
    return None


def _build(where: write.Where, stage: str) -> tuple[states.State, builds.Build]:
    view = write.look(where)
    build = builds.current(view.state, stage)
    if build is None or build.ended is not None:
        raise RoundsError(f"{stage} has no open build", "commission it first")
    return view.state, build


def push(where: write.Where, stage: str, entry: ci_yes.Entry, *, settings,
         by: str) -> Outcome:
    """Push the tip of the open build of `stage` in the round `where` to the branch it
    owns on the repo the yes `entry` names, as the module docstring says. Returns what
    it came to; writes nothing to GitHub where it stops."""
    state, build = _build(where, stage)
    _key, root = folders.root(build.repo)
    tip = _head(root, build.branch)
    if tip is None:
        raise RoundsError(f"{build.branch} is not a branch here", "commit the build first")
    url = address(entry)
    stop = _yes(entry, root) or _check_address(root, url)
    if stop is not None:
        return stop
    there = _remote_refs(root, url)
    if isinstance(there, str):
        return _stopped(UNREAD, f"github.com/{entry.slug} couldn't be read: {there}. "
                                "Nothing was pushed, and it is tried again.")
    target = there.get(f"refs/heads/{build.target}")
    if target is not None and (not _have(root, [target]) or not _is_in(root, target, tip)):
        return _stopped(AHEAD, (f"{build.target} on GitHub is ahead. Pull it, merge it into "
                                "the build and check again. Nothing was pushed."))
    project = _project(build.repo, settings)
    if project.unreadable:
        return _stopped(UNREAD, f"{project.unreadable[0]}, so Moxi can't tell which "
                                "commits its builds sent. Nothing was pushed.")
    stop = _kinds(root, build, entry, tip, _have(root, there.values()), project)
    if stop is not None:
        return stop
    mine = owned(state, build)
    if mine is not None and mine.entry != entry.text():
        mine = None
    if mine is None:
        name = _new_name(build.branch, there)
        if name is None:
            return _stopped(TAKEN, f"every name Moxi tried for {build.branch} is taken on "
                                   "GitHub. Nothing was pushed.")
        was = None
    else:
        name = mine.name
        was = there.get(f"refs/heads/{name}")
        if was is not None and was not in mine.named:
            return _stopped(TAKEN, (
                f"github.com/{entry.slug} has {name} at {was[:12]}, which Moxi didn't put "
                "there, so it is left alone. Nothing was pushed."), name=name)
        if was == tip:
            if tip not in mine.pushed:
                _record(where, build, _fields(stage, PUSHED, name, tip, entry), by=by)
            return Outcome(ok=True, name=name, commit=tip, act=PUSHED,
                           words=f"{name} on github.com/{entry.slug} is at the tip already.")
    _record(where, build, _fields(stage, NAMED, name, tip, entry, was=was), by=by)
    stop = _yes(entry, root)
    if stop is not None:
        _record(where, build, _fields(stage, NOT_PUSHED, name, tip, entry,
                                      said=stop.words), by=by)
        return stop
    lease = f"--force-with-lease=refs/heads/{name}:{was or ''}"
    answer = gitreads.entered(root, _git(
        root, *_pinned(url), *_credential(), *_NO_TAGS, "push", "--porcelain",
        "--no-follow-tags", "--recurse-submodules=no", lease, "origin",
        f"{tip}:refs/heads/{name}"))
    if answer.ok:
        _record(where, build, _fields(stage, PUSHED, name, tip, entry), by=by)
        return Outcome(ok=True, name=name, commit=tip, act=PUSHED,
                       words=f"Pushed {build.branch} to {name} on github.com/{entry.slug}.")
    said = _said(answer, "push")
    _record(where, build, _fields(stage, NOT_PUSHED, name, tip, entry, said=said), by=by)
    return _stopped(REFUSED, f"The push to {name} was refused, and no push is recorded as "
                             f"made: {said}", name=name, commit=tip, act=NOT_PUSHED)


def _said(answer: core_git.Answer, verb: str) -> str:
    said = gitreads.told(answer, verb) or f"git {verb} exited {answer.code}"
    return checking.refusal_line(checking.repo_line_first(said)) or said


# -- the removal -------------------------------------------------------------------------

#: The words that name the later removal of a branch left owed.
REMOVE_LATER = "moxi rounds drop --leftovers --refs --remove tries it again"


def _removal(build: builds.Build, mine: Owned) -> Outcome:
    """Delete the branch `mine` names, held a commit it names, through the repo's hooks,
    with the yes read again first; record nothing."""
    try:
        entry = ci_yes.parse(mine.entry)
        _key, root = folders.root(build.repo)
    except ci_yes.BadEntry as exc:
        return Outcome(ok=False, name=mine.name, act=LEFT_ALONE,
                       words=f"{mine.name} is left alone: {exc.why}")
    except RoundsError as exc:
        return _owed_outcome(mine, exc.reason)
    answer = ci_yes.read(entry, root=root)
    if isinstance(answer, ci_yes.Ended):
        return Outcome(ok=False, name=mine.name, act=LEFT_ALONE, words=(
            f"{mine.name} on github.com/{entry.slug} is left there, since the repo or "
            f"account is no longer the one on record ({'; '.join(answer.differences)}): "
            "remove it yourself if it is yours to remove"))
    if isinstance(answer, ci_yes.Unread):
        return _owed_outcome(mine, "; ".join(answer.failures))
    url = address(entry)
    stop = _check_address(root, url)
    if stop is not None:
        return _owed_outcome(mine, stop.words)
    there = _remote_refs(root, url)
    if isinstance(there, str):
        return _owed_outcome(mine, f"github.com/{entry.slug} couldn't be read: {there}")
    held = there.get(f"refs/heads/{mine.name}")
    if held is None:
        return Outcome(ok=True, name=mine.name, act=ABSENT,
                       words=f"{mine.name} is gone from github.com/{entry.slug} already")
    if held not in mine.named:
        return Outcome(ok=False, name=mine.name, commit=held, act=LEFT_ALONE, words=(
            f"{mine.name} on github.com/{entry.slug} is at {held[:12]}, which Moxi didn't "
            "put there, so it is left alone: remove it yourself if it is yours to "
            "remove"))
    done = gitreads.entered(root, _git(
        root, *_pinned(url), *_credential(), *_NO_TAGS, "push", "--porcelain",
        f"--force-with-lease=refs/heads/{mine.name}:{held}", "origin",
        f":refs/heads/{mine.name}"))
    if not done.ok:
        return _owed_outcome(mine, _said(done, "push"), commit=held)
    return Outcome(ok=True, name=mine.name, commit=held, act=REMOVED,
                   words=f"Removed {mine.name} from github.com/{entry.slug}")


def _owed_outcome(mine: Owned, why: str, *, commit: str | None = None) -> Outcome:
    return Outcome(ok=False, name=mine.name, commit=commit, act=LEFT, words=(
        f"{mine.name} couldn't be removed, and its removal is owed: {why}; "
        f"{REMOVE_LATER}"))


def remove(where: write.Where, stage: str, *, by: str) -> Outcome | None:
    """At the end of `stage`'s last build in the round `where`, finished or dropped:
    remove the branch its records name, as the module docstring says, and record what
    became of it. None where no record names one still there."""
    view = write.look(where)
    build = builds.current(view.state, stage)
    mine = None if build is None else owned(view.state, build)
    if build is None or mine is None or not mine.is_owed:
        return None
    done = _removal(build, mine)
    _record(where, build, _fields(build.stage, done.act, mine.name, done.commit, mine.entry,
                                  said=None if done.ok else done.words),
            by=by, current_only=False)
    return done


@dataclass(frozen=True)
class OwedBranch:
    """An owned branch of an ended build whose removal the records don't say is done:
    the project `repo`, the round (`round_name`), the build, and what its records say
    (`owned`)."""

    repo: str
    round_name: str
    build: builds.Build
    owned: Owned


def owed(settings) -> tuple[list[OwedBranch], list[str]]:
    """Every owned branch of an ended build whose records don't say it was removed, gone
    or left alone, from every round's log; and why each log that couldn't be read
    couldn't."""
    found, unread = [], []
    homes, _unresolved = folders.homes(settings)
    for home in homes:
        for slug in folders.slugs(home.rounds_dir):
            try:
                state = states.fold(log.read_round(log.round_log(home.round_dir(slug))))
            except NoLog:
                continue
            except (Unreadable, OSError) as exc:
                unread.append(f"the log of {home.project}/{slug} can't be read: "
                              f"{getattr(exc, 'reason', exc)}")
                continue
            for build in builds.builds(state):
                mine = owned(state, build)
                if build.ended is not None and mine is not None and mine.is_owed:
                    found.append(OwedBranch(build.repo, f"{home.project}/{slug}", build,
                                            mine))
    return found, unread


def remove_owed(one: OwedBranch) -> Outcome:
    """Try the owed removal of `one` again, from its records alone, and record nothing:
    the sweep changes no round's records."""
    return _removal(one.build, one.owned)


__all__ = ["BRANCH", "NAMED", "PUSHED", "NOT_PUSHED", "REMOVED", "ABSENT", "LEFT_ALONE",
           "LEFT", "PREFIX", "TAG_CHARS", "OLDEST_GIT", "TIMEOUT_S", "YES_ENDED",
           "YES_UNREAD", "ADDRESS", "UNREAD", "AHEAD", "FOREIGN", "TAKEN", "REFUSED",
           "REMOVE_LATER", "address", "Outcome", "Owned", "records", "owned", "push",
           "remove", "OwedBranch", "owed", "remove_owed"]
