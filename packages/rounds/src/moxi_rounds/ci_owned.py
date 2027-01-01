"""Push and remove a build's branch on its project's GitHub repo.

Every write uses one approved address and the named GitHub login. The push goes through
origin so the repo's hooks see it. Git's own ref status and destination confirm the
write. No tags or submodules go with it.

The commit filter starts with what the remote already has. Each additional commit
must be on the build's first-parent line since its recorded base, out of reach of the
local target and other builds, or covered by a landed build. A landing covers the
ancestry of its confirmed pushes under this entry and a recorded merge with the same
tree as the pushed tip.

Each owned branch event records the build's commission line, the branch name, the
entry and the commit. A reservation (`NAMED`) is distinct from an attempt (`BEGAN`)
and a confirmed write (`PUSHED`). A matching remote ref can settle an unanswered
attempt. Git's first up-to-date reply leaves the other writer's branch alone. An
explicit refusal (`NOT_PUSHED`) leaves no unanswered attempt. A per-stage lock covers
a push or removal across its round-log writes.

Removal checks each name and the commits backed by its records. It uses a lease
against the listed commit and rereads approval at the write. A moved branch or an
ended approval is left alone. An unread answer or failed delete stays owed.
`drop --leftovers --refs --remove` retries owed removals from the records where both
sweep switches allow it. The owned branch log is separate from the CI table.
"""

from __future__ import annotations

import secrets
import string
from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import files
from moxi import git as core_git

from . import builds, checking, ci, ci_github, ci_yes, folders, gh_auth, gitreads, log, write
from . import state as states
from .errors import NoLog, RoundsError, SharedFolder, Unmet, Unreadable

#: The type of every record of an owned branch.
BRANCH = "owned.branch"

#: The acts a record says.
NAMED = "named"
BEGAN = "began"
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
BUSY = "busy"

_TAG_LETTERS = string.ascii_lowercase + string.digits
_NAME_TRIES = 5


def address(entry: ci_yes.Entry) -> str:
    """The one address a push under the yes `entry` goes to, and the repo is read at."""
    return entry.url


def _credential(url: str) -> tuple[str, ...]:
    """Give GitHub the token in the child environment through Git's helper protocol."""
    key = f"credential.https://{ci_github.HOST}.helper"
    helper = ('!f() { if test "$1" = get; then '
              'printf \'username=x-access-token\\npassword=%s\\n\' '
              f'"${{{gh_auth.GH_TOKEN_ENV}}}"; fi; }}; f')
    return ("-c", "credential.helper=", "-c", f"{key}=", "-c", f"{key}={helper}",
            "-c", "credential.interactive=false",
            "-c", "http.extraHeader=", "-c", f"http.{url}.extraHeader=")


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
    the most recent unanswered push (`began`), and the `last` record."""

    name: str
    entry: str
    named: tuple[str, ...]
    pushed: tuple[str, ...]
    last: Mapping
    began: str | None = None

    @property
    def is_owed(self) -> bool:
        """Whether the branch may still be there for its removal to do."""
        return (bool(self.pushed or self.began)
                and self.last.get("act") not in (REMOVED, ABSENT, LEFT_ALONE))

    def holds(self, commit: str) -> bool:
        """Whether Git made a push here, or a push here began and has no answer."""
        return commit in self.pushed or commit == self.began


def records(state: states.State, build: builds.Build) -> list[Mapping]:
    """The build's branch records, oldest first, keyed by its commission line.

    Records without that field belong to the commission in effect when written.
    """
    later = [one.n for one in builds.builds(state) if one.stage == build.stage
             and one.n > build.n]
    end = min(later, default=None)
    return [event for event in state.history
            if event["type"] == BRANCH and event.get("stage") == build.stage
            and event["n"] > build.n
            and (event.get("build") == build.n if "build" in event
                 else end is None or event["n"] < end)]


def owned(state: states.State, build: builds.Build) -> Owned | None:
    """The build's newest branch name on record, or None where no name is recorded."""
    return next(reversed(_branches(state, build)), None)


def _branches(state: states.State, build: builds.Build) -> list[Owned]:
    by_name: dict[str, list[Mapping]] = {}
    for one in records(state, build):
        if isinstance(one.get("name"), str) and isinstance(one.get("entry"), str):
            by_name.setdefault(one["name"], []).append(one)
    found = []
    for name, same in by_name.items():
        last = same[-1]
        named = tuple(dict.fromkeys(one["commit"] for one in same
                                    if one.get("act") in (NAMED, BEGAN, PUSHED, NOT_PUSHED)
                                    and gitreads.is_id(one.get("commit"))))
        pushed = tuple(dict.fromkeys(one["commit"] for one in same
                                     if one.get("act") == PUSHED
                                     and gitreads.is_id(one.get("commit"))))
        attempt = next((one for one in reversed(same)
                        if one.get("act") in (BEGAN, PUSHED, NOT_PUSHED)), {})
        commit = attempt.get("commit")
        began = commit if attempt.get("act") == BEGAN and gitreads.is_id(commit) else None
        found.append(Owned(name, last["entry"], named, pushed, last, began))
    return found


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
        if current_only:
            if now is None or now.n != build.n:
                return Unmet(f"{build.stage} was commissioned again, so nothing is recorded",
                             "check the new build")
            if now.ended is not None:
                return Unmet(f"{build.stage} has ended, so no push was started",
                             "check an open build")
        return None

    # Keep the durable start marker next to the Git call, without waiting on a render.
    on_append = write.ON_APPEND if fields["act"] == BEGAN else None
    write.record(where, by=by, gates=[same_build], on_append=on_append,
                 event=lambda _view, _result: write.Entry(BRANCH, {**fields, "build": build.n}))


@contextmanager
def _branch_lock(where: write.Where, stage: str):
    """Keep one push or removal at a time in this stage, across its round-log writes."""
    round_lock = write.round_lock(where.project, where.slug)
    held = files.lock(round_lock.with_suffix(f".{stage}.owned.lock"), timeout_s=0)
    try:
        held.__enter__()
    except (files.LockTimeout, RuntimeError):
        yield False
        return
    try:
        yield True
    finally:
        held.__exit__(None, None, None)


# -- reading git ---------------------------------------------------------------------------

def _git(root: Path, *args: str, token: str) -> core_git.Answer:
    answer = gitreads.remote(root, *args, timeout_s=TIMEOUT_S,
                             extra_env={gh_auth.GH_TOKEN_ENV: token})
    # Hooks can print to either stream. Neither stream may carry the sign-in to the log.
    secret = token.encode()
    return replace(answer, out=answer.out.replace(secret, b"[redacted]"),
                   err=answer.err.replace(secret, b"[redacted]"))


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


def _remote_refs(root: Path, url: str, *, token: str) -> dict[str, str] | str:
    """Every ref the repo at `url` has, with its commit; or what git said when it
    couldn't list them."""
    answer = _git(root, *_credential(url), "ls-remote", url, token=token)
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
    (`open_branches`), recorded peer commits and reserved branch names."""

    sent: dict[str, list[str]] = field(default_factory=dict)
    landings: dict[str, list[builds.Landing]] = field(default_factory=dict)
    open_branches: dict[str, str] = field(default_factory=dict)
    peer_commits: set[str] = field(default_factory=set)
    names: set[str] = field(default_factory=set)
    unreadable: list[str] = field(default_factory=list)


def _project(where: write.Where, current: builds.Build, settings) -> _Project:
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
            same_round = log.round_log(home.round_dir(slug)) == where.round_log
            commissions = builds.builds(state)
            latest = {build.stage: build.n for build in commissions}
            for build in commissions:
                if build.repo != current.repo:
                    continue
                names = _branches(state, build)
                found.names.update(mine.name for mine in names)
                if same_round and build.n == current.n:
                    continue
                is_open = build.ended is None and latest[build.stage] == build.n
                if is_open:
                    found.open_branches[build.branch] = f"{home.project}/{slug} {build.stage}"
                if build.ended is None or build.ended == builds.FINISHED or build.landings:
                    found.peer_commits.update(build.commits())
                    found.peer_commits.update(commit for mine in names for commit in mine.named)
                    for one in build.landings:
                        found.peer_commits.update((one.landing, one.tip))
                if build.landings:
                    for mine in names:
                        if mine.pushed:
                            found.sent.setdefault(mine.entry, []).extend(mine.pushed)
                            found.landings.setdefault(mine.entry, []).extend(
                                one for one in build.landings if one.tip in mine.pushed)
    return found


# -- the push ----------------------------------------------------------------------------

def _new_name(branch: str, taken: set[str]) -> str | None:
    for _ in range(_NAME_TRIES):
        tag = "".join(secrets.choice(_TAG_LETTERS) for _ in range(TAG_CHARS))
        name = f"{PREFIX}{branch}-{tag}"
        if name not in taken:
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
    target_here = _head(root, build.target)
    if target_here is None:
        return _stopped(UNREAD, f"git couldn't read the local target {build.target}. "
                                "Nothing was pushed.")
    others = []
    for branch, label in project.open_branches.items():
        head = _head(root, branch)
        if head is None:
            return _stopped(UNREAD, f"git couldn't read the branch {branch} of {label}. "
                                    "Nothing was pushed.")
        others.append(head)
    if not new:
        return None
    if not gitreads.is_id(build.base) or not _have(root, [build.base]):
        return _stopped(UNREAD, f"git couldn't read the base of {build.branch} on record. "
                                "Nothing was pushed.")
    if not _is_in(root, build.base, tip):
        return _stopped(FOREIGN, f"{build.branch} does not contain its recorded base "
                                 f"{build.base[:12]}. Restore the build's base in its "
                                 "history and check again. Nothing was pushed.")
    excluded = dict.fromkeys([build.base, target_here, *others, *have,
                              *_have(root, sorted(project.peer_commits))])
    own = _rev_list(root, "--first-parent", tip, *(f"^{one}" for one in excluded))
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
    on_target = [one for one in foreign if _is_in(root, one, target_here)]
    words = []
    if on_target:
        count = len(on_target)
        words.append(
            f"{build.target} has {count} commit{'s' if count != 1 else ''} that GitHub "
            f"doesn't have and that no build sent there. Push {build.target} first.")
    off_target = [one for one in foreign if one not in on_target]
    if off_target:
        count = len(off_target)
        refs = gitreads.Git(root).answer("name-rev", "--name-only", "--refs=refs/heads/*",
                                        *off_target)
        names = _lines(refs) if refs.ok else []
        if len(names) != count:
            names = [""] * count
        named = ", ".join(f"{commit[:12]} ({name})" if name and name != "undefined"
                          else commit[:12]
                          for commit, name in zip(off_target, names, strict=True))
        words.append(
            f"{build.branch} holds {count} commit{'s' if count != 1 else ''} that GitHub "
            f"doesn't have and that this build cannot send: {named}. Take them out of "
            "the build, publish them to the approved repo, or land their build first.")
    return _stopped(FOREIGN, " ".join([*words, "Nothing was pushed."]))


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


def _sign_in(root: Path, entry: ci_yes.Entry) -> str | Outcome:
    """Supply the token for the approved login only after checking whose it is."""
    try:
        with gh_auth.group():
            token = ci_github.read_token(entry.login, cwd=root)
            login = ci_github.read_account(cwd=root, token=token)
    except ci.ReadFailed:
        return _stopped(YES_UNREAD, f"gh couldn't supply a verified sign-in for "
                                    f"{entry.login} on github.com. Nothing was written.")
    if login != entry.login:
        return _stopped(YES_UNREAD, f"gh supplied a sign-in for {login} on github.com "
                                    f"instead of {entry.login}. Nothing was written.")
    return token


def _write_access(root: Path, entry: ci_yes.Entry, url: str) -> str | Outcome:
    stop = _yes(entry, root)
    if stop is not None:
        return stop
    token = _sign_in(root, entry)
    if isinstance(token, Outcome):
        return token
    return _check_address(root, url) or token


def _send(root: Path, url: str, ref: str, commit: str | None, was: str | None, *,
          token: str) -> core_git.Answer:
    return gitreads.entered(root, _git(
        root, *_pinned(url), *_credential(url), *_NO_TAGS, "push", "--porcelain",
        "--no-follow-tags", "--recurse-submodules=no",
        f"--force-with-lease={ref}:{was or ''}", "origin", f"{commit or ''}:{ref}",
        token=token))


def _push_status(answer: core_git.Answer, url: str, ref: str) -> str | Outcome | None:
    """Git's status for the ref, or a stop if Git reports a different destination."""
    lines = answer.text.splitlines()
    reached = [line.removeprefix("To ") for line in lines if line.startswith("To ")]
    if reached and reached != [url]:
        return _stopped(ADDRESS, f"Git reported a push to {', '.join(reached)} instead of "
                                 f"the approved address {url}. Check the actual destination "
                                 "and the Git URL settings. No push was recorded as made.")
    statuses = [parts for line in lines if len(parts := line.split("\t")) == 3
                and parts[1].partition(":")[2] == ref]
    if not reached or len(statuses) != 1:
        return None
    flag, _, summary = statuses[0]
    if flag == "!" and summary.startswith("[remote failure]"):
        return "remote failure"
    return flag


def _wrong_project(entry: ci_yes.Entry, build: builds.Build) -> str:
    return f"The yes for {entry.key} does not cover the build's project {build.repo}."


def push(where: write.Where, stage: str, entry: ci_yes.Entry, *, settings,
         by: str) -> Outcome:
    """Push the open build to its owned branch under the approved entry."""
    with _branch_lock(where, stage) as held:
        if not held:
            return _stopped(BUSY, f"A branch write for {stage} is in progress. Try again.")
        return _push(where, stage, entry, settings=settings, by=by)


def _push(where: write.Where, stage: str, entry: ci_yes.Entry, *, settings,
          by: str) -> Outcome:
    state, build = _build(where, stage)
    if not entry.is_for(build.repo):
        return _stopped(YES_ENDED, _wrong_project(entry, build))
    _key, root = folders.root(build.repo)
    tip = _head(root, build.branch)
    if tip is None:
        raise RoundsError(f"{build.branch} is not a branch here", "commit the build first")
    url = address(entry)
    token = _write_access(root, entry, url)
    if isinstance(token, Outcome):
        return token
    there = _remote_refs(root, url, token=token)
    if isinstance(there, str):
        return _stopped(UNREAD, f"github.com/{entry.slug} couldn't be read: {there}. "
                                "Nothing was pushed, and it is tried again.")
    target = there.get(f"refs/heads/{build.target}")
    if target is not None and (not _have(root, [target]) or not _is_in(root, target, tip)):
        return _stopped(AHEAD, (f"{build.target} on GitHub is ahead. Pull it, merge it into "
                                "the build and check again. Nothing was pushed."))
    project = _project(where, build, settings)
    if project.unreadable:
        return _stopped(UNREAD, f"{project.unreadable[0]}, so Moxi can't tell which "
                                "commits its builds sent. Nothing was pushed.")
    stop = _kinds(root, build, entry, tip, _have(root, there.values()), project)
    if stop is not None:
        return stop

    mine = owned(state, build)
    if mine is not None and (mine.entry != entry.text()
                             or mine.last.get("act") in (LEFT_ALONE, REMOVED, ABSENT)):
        mine = None
    taken = project.names | {ref.removeprefix("refs/heads/") for ref in there}
    left_alone = []
    if mine is not None:
        was = there.get(f"refs/heads/{mine.name}")
        if was is not None and not mine.holds(was):
            words = _left_alone(entry, mine.name, was)
            if was not in mine.named:
                return _stopped(TAKEN, f"{words} Nothing was pushed.", name=mine.name)
            _record(where, build, _fields(stage, LEFT_ALONE, mine.name, was, entry,
                                          said=words), by=by)
            left_alone.append(words)
            taken.add(mine.name)
        else:
            if was is not None and was == mine.began:
                _record(where, build, _fields(stage, PUSHED, mine.name, was, entry), by=by)
            if was == tip:
                return Outcome(ok=True, name=mine.name, commit=tip, act=PUSHED,
                               words=f"{mine.name} on github.com/{entry.slug} is at the tip already.")
            done = _push_tip(where, build, entry, root, url, mine.name, tip, was, by=by)
            if done.act != LEFT_ALONE:
                return done
            left_alone.append(done.words)
            taken.add(mine.name)

    for _ in range(_NAME_TRIES):
        name = _new_name(build.branch, taken)
        if name is None:
            break
        done = _push_tip(where, build, entry, root, url, name, tip, None, by=by)
        if done.act != LEFT_ALONE:
            return replace(done, words=" ".join([*left_alone, done.words]))
        taken.add(name)
        left_alone.append(done.words)
    return _stopped(TAKEN, " ".join([*left_alone, f"every name Moxi tried for "
                                   f"{build.branch} is taken on GitHub. Nothing was pushed."]))


def _left_alone(entry: ci_yes.Entry, name: str, commit: str) -> str:
    return (f"github.com/{entry.slug} has {name} at {commit[:12]}, which Moxi didn't put "
            "there, so it is left alone.")


def _push_tip(where: write.Where, build: builds.Build, entry: ci_yes.Entry, root: Path,
              url: str, name: str, tip: str, was: str | None, *, by: str) -> Outcome:
    def note(act: str, *, said: str | None = None, current_only: bool = False) -> None:
        _record(where, build, _fields(build.stage, act, name, tip, entry, was=was, said=said),
                by=by, current_only=current_only)

    note(NAMED, current_only=True)
    token = _write_access(root, entry, url)
    if isinstance(token, Outcome):
        note(NOT_PUSHED, said=token.words)
        return token
    note(BEGAN, current_only=True)
    ref = f"refs/heads/{name}"
    answer = _send(root, url, ref, tip, was, token=token)
    status = _push_status(answer, url, ref)
    if isinstance(status, Outcome):
        note(NOT_PUSHED, said=status.words)
        return status
    if status in ("*", " ", "+"):
        note(PUSHED)
        return Outcome(ok=True, name=name, commit=tip, act=PUSHED,
                       words=f"Pushed {build.branch} to {name} on github.com/{entry.slug}.")
    if status == "=":
        words = _left_alone(entry, name, tip)
        note(LEFT_ALONE, said=words)
        return _stopped(TAKEN, words, name=name, commit=tip, act=LEFT_ALONE)
    said = _said(answer, "push")
    if status == "!" or (status != "remote failure" and answer.answered and not answer.ok):
        note(NOT_PUSHED, said=said)
        return _stopped(REFUSED, f"The push to {name} was refused, and no push is recorded as "
                                 f"made: {said}", name=name, commit=tip, act=NOT_PUSHED)
    if answer.state == core_git.NOT_RUN:
        note(NOT_PUSHED, said=said)
        return _stopped(UNREAD, f"Git couldn't start the push to {name}: {said}",
                        name=name, commit=tip, act=NOT_PUSHED)
    return _stopped(UNREAD, f"Git gave no ref status for the push to {name}: {said}. "
                            "The next check looks for the branch.", name=name,
                    commit=tip, act=BEGAN)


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
    except ci_yes.BadEntry as exc:
        return Outcome(ok=False, name=mine.name, act=LEFT_ALONE,
                       words=f"{mine.name} is left alone: {exc.why}")
    if not entry.is_for(build.repo):
        return _left_removal(mine, entry, _wrong_project(entry, build))
    try:
        _key, root = folders.root(build.repo)
    except RoundsError as exc:
        return _owed_outcome(mine, exc.reason)
    url = address(entry)
    token = _write_access(root, entry, url)
    if isinstance(token, Outcome):
        return _removal_stop(mine, entry, token)
    there = _remote_refs(root, url, token=token)
    if isinstance(there, str):
        return _owed_outcome(mine, f"github.com/{entry.slug} couldn't be read: {there}")
    held = there.get(f"refs/heads/{mine.name}")
    if held is None:
        return Outcome(ok=True, name=mine.name, act=ABSENT,
                       words=f"{mine.name} is gone from github.com/{entry.slug} already")
    if not mine.holds(held):
        return Outcome(ok=False, name=mine.name, commit=held, act=LEFT_ALONE, words=(
            f"{mine.name} on github.com/{entry.slug} is at {held[:12]}, which Moxi didn't "
            "put there, so it is left alone: remove it yourself if it is yours to "
            "remove"))
    token = _write_access(root, entry, url)
    if isinstance(token, Outcome):
        return _removal_stop(mine, entry, token)
    ref = f"refs/heads/{mine.name}"
    done = _send(root, url, ref, None, held, token=token)
    status = _push_status(done, url, ref)
    if isinstance(status, Outcome):
        return _owed_outcome(mine, status.words, commit=held)
    if status != "-":
        return _owed_outcome(mine, _said(done, "push"), commit=held)
    return Outcome(ok=True, name=mine.name, commit=held, act=REMOVED,
                   words=f"Removed {mine.name} from github.com/{entry.slug}")


def _left_removal(mine: Owned, entry: ci_yes.Entry, words: str) -> Outcome:
    return Outcome(ok=False, name=mine.name, act=LEFT_ALONE, words=(
        f"{mine.name} on github.com/{entry.slug} is left there, since the repo or account "
        f"is no longer the one on record. {words} Remove it yourself if it is yours to remove."))


def _removal_stop(mine: Owned, entry: ci_yes.Entry, stop: Outcome) -> Outcome:
    if stop.stop == YES_ENDED:
        return _left_removal(mine, entry, stop.words)
    return _owed_outcome(mine, stop.words)


def _owed_outcome(mine: Owned, why: str, *, commit: str | None = None) -> Outcome:
    return Outcome(ok=False, name=mine.name, commit=commit, act=LEFT, words=(
        f"{mine.name} couldn't be removed, and its removal is owed: {why}; "
        f"{REMOVE_LATER}"))


def remove(where: write.Where, stage: str, *, by: str) -> Outcome | None:
    """At the end of `stage`'s last build in the round `where`, finished or dropped:
    remove each owed branch and record what became of it. The result names the first
    failure if any and says what happened to each branch. None where nothing is owed."""
    with _branch_lock(where, stage) as held:
        if not held:
            return _stopped(BUSY, f"A branch write for {stage} is in progress. {REMOVE_LATER}.",
                            act=LEFT)
        view = write.look(where)
        build = builds.current(view.state, stage)
        results = []
        if build is not None:
            for mine in _branches(view.state, build):
                if mine.is_owed:
                    done = _removal(build, mine)
                    _record(where, build, _fields(stage, done.act, mine.name, done.commit,
                                                  mine.entry, said=None if done.ok else done.words),
                            by=by, current_only=False)
                    results.append(done)
        if not results:
            return None
        result = next((one for one in results if not one.ok), results[-1])
        return replace(result, words="\n".join(one.words for one in results))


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
                if build.ended is not None:
                    found.extend(OwedBranch(build.repo, f"{home.project}/{slug}", build, mine)
                                 for mine in _branches(state, build) if mine.is_owed)
    return found, unread


def remove_owed(one: OwedBranch) -> Outcome:
    """Try the owed removal of `one` again, from its records alone, and record nothing:
    the sweep changes no round's records."""
    return _removal(one.build, one.owned)


__all__ = [
    "ABSENT",
    "ADDRESS",
    "AHEAD",
    "BEGAN",
    "BRANCH",
    "BUSY",
    "FOREIGN",
    "LEFT",
    "LEFT_ALONE",
    "NAMED",
    "NOT_PUSHED",
    "OLDEST_GIT",
    "Outcome",
    "OwedBranch",
    "Owned",
    "PREFIX",
    "PUSHED",
    "REFUSED",
    "REMOVED",
    "REMOVE_LATER",
    "TAG_CHARS",
    "TAKEN",
    "TIMEOUT_S",
    "UNREAD",
    "YES_ENDED",
    "YES_UNREAD",
    "address",
    "owed",
    "owned",
    "push",
    "records",
    "remove",
    "remove_owed",
]
