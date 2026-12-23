"""Whether a finish owes an install step, and when this environment carries one.

`check` reads the finishing environment's record and, for a source whose `repo` or
`root` is the build's project checkout and whose `branch` names the build's target,
runs `git diff --name-only <target_before> <landing> -- <paths>` in the checkout. A
local origin records the origin as `repo` and the checkout as `root`, so either path
names the build. A branch may be bare (`main`) or remote-qualified (`origin/main`).

No step is owed when the finish recorded no landing, there is no record, no source
names the repo and branch, or the diff is empty. A record that can't be read, or a
diff that fails, is still owed, because it can't be shown that the install does not
run the change. `check` raises only `UnfencedTest`.

`installed` reads the record of the environment it runs in. For each open install
switch of every open round whose prefix and host are this environment's, and whose
project checkout a source's repo or root names, it asks `source.carries` with that
source's repo. When the record's state is done and the landing is carried, it marks
the switch done under the round's write lock. It writes nothing unless that state is
done. `carry` is that read for one switch.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moxi import proc
from moxi import source

from . import ending, folders, gitreads, landed, places, switches, telling, write
from . import settings as own
from .errors import NoLog, Refused, RoundsError, UnfencedTest

#: `how`, when the record was not read, so the step still says what to do.
HOW_UNREAD = "update this environment once its source record can be read"
#: How much of a fault's reason the step keeps. A git dump past this adds nothing.
_WHY_LIMIT = 240


@dataclass(frozen=True)
class Outcome:
    """What `check` decided. `record` says a switch is appended with this finish.
    `why` says why none is, and is empty when one is. `what` and `how` are the
    switch's, with the finishing `prefix` and `host`, the build's `repo` and the
    `landing`."""

    record: bool
    why: str
    what: str = ""
    how: str = ""
    prefix: str = ""
    host: str = ""
    repo: str = ""
    landing: str = ""


def _one_line(text: str) -> str:
    line = " ".join(text.split())
    if len(line) <= _WHY_LIMIT:
        return line
    return line[:_WHY_LIMIT - 3] + "..."


def _same_path(first: str | os.PathLike, second: str | os.PathLike) -> bool:
    try:
        one, other = Path(first).resolve(), Path(second).resolve()
    except (OSError, RuntimeError):
        return False
    return os.path.normcase(str(one)) == os.path.normcase(str(other))


def _owed(prefix: str, host: str, repo: str, landing: str, what: str,
          how: str) -> Outcome:
    return Outcome(record=True, why="", what=what, how=how, prefix=prefix, host=host,
                   repo=repo, landing=landing)


def _fault(prefix: str, host: str, repo: str, landing: str, why: str, how: str) -> Outcome:
    reason = why or "the check failed"
    return Outcome(record=True, why=reason,
                   what=f"couldn't check the install at {prefix}: {reason}", how=how,
                   prefix=prefix, host=host, repo=repo, landing=landing)


def _matches(record: dict, root: Path, target: str) -> list[dict]:
    found = []
    for one in record["sources"]:
        branch = one.get("branch")
        if branch != target and (not isinstance(branch, str)
                                 or not branch.endswith("/" + target)):
            continue
        if _same_path(one.get("repo", ""), root) or _same_path(one.get("root", ""), root):
            found.append(one)
    return found


def _paths(sources: list[dict]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for one in sources:
        for path in one.get("paths") or ():
            if not isinstance(path, str) or not path or path in seen:
                continue
            seen.add(path)
            found.append(path)
    return found


def _diff(root: Path, before: str, landing: str, paths: list[str]) -> list[str]:
    """The paths among `paths` that `landing` changes since `before`, in the checkout
    `root`. An empty `paths` is an empty diff and runs no git. A commit that is not a
    full id, and a git that fails, raise `ValueError`."""
    if not paths:
        return []
    if not gitreads.is_id(before) or not gitreads.is_id(landing):
        raise ValueError("the landing is not a full commit id")
    argv = ["git", "-C", str(root), "diff", "--name-only", before, landing, "--", *paths]
    try:
        done = proc.run(argv, timeout_s=gitreads.GIT_TIMEOUT_S, env=gitreads.git_env(),
                        stdin_data="")
    except UnfencedTest:
        raise
    except FileNotFoundError:
        raise ValueError("git diff could not run: no git is on PATH") from None
    except OSError as exc:
        raise ValueError(f"git diff could not run: {exc}") from None
    except subprocess.TimeoutExpired:
        raise ValueError(
            f"git diff gave no answer in {gitreads.GIT_TIMEOUT_S:g} seconds") from None
    if done.returncode != 0:
        said = " ".join((done.stderr or "").split())
        detail = f": {said}" if said else ""
        raise ValueError(f"git diff exited {done.returncode}{detail}")
    return [line for line in (done.stdout or "").splitlines() if line.strip()]


def _check(repo: str, target: str, landing: str | None, target_before: str | None,
           root: Path, prefix: str, host: str) -> Outcome:
    if not landing or not target_before:
        return Outcome(record=False, why="the finish recorded no landing to check")
    try:
        record = source.read(prefix)
    except source.SourceError as exc:
        return _fault(prefix, host, repo, landing, _one_line(str(exc)), HOW_UNREAD)
    if record is None:
        return Outcome(record=False, why="the finishing environment has no source record")
    how = _one_line(str(record.get("update") or "")) or HOW_UNREAD
    matched = _matches(record, root, target)
    if not matched:
        return Outcome(record=False, why=f"no source names {repo} on {target}")
    try:
        changed = _diff(root, target_before, landing, _paths(matched))
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a diff that fails still owes the step
        return _fault(prefix, host, repo, landing, _one_line(str(exc)), how)
    if not changed:
        return Outcome(record=False, why="nothing under the recorded paths changed")
    what = f"the install at {prefix} on {host} carries {landing[:12]}"
    return _owed(prefix, host, repo, landing, what, how)


def check(repo: str, target: str, landing: str | None, target_before: str | None,
          root: Path, *, prefix: str | None = None) -> Outcome:
    """Whether finishing `repo` onto `target` at `landing` (from `target_before`) owes
    an install step. `root` is the project checkout, where the diff runs. `prefix` is
    the environment whose record is read, this process's when left out.

    Raises `UnfencedTest` and nothing else. A record or a diff that fails is an owed
    step whose `what` names the fault."""
    held = str(Path(sys.prefix if prefix is None else prefix))
    host = ""
    try:
        host = places.host()
        return _check(repo, target, landing, target_before, root, held, host)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the finish stands, and the step names the fault
        return _fault(held, host, repo, "" if landing is None else landing,
                      _one_line(str(exc)), HOW_UNREAD)


def finish_line(events, outcome: Outcome, *, done: str) -> str | None:
    """The line a finish prints for `outcome` after the write that appended `events`.
    None when that write holds no `done` event. The step's id and `what` when one was
    appended, and why there is none otherwise."""
    if not any(event.get("type") == done for event in events):
        return None
    recorded = next((event for event in events
                     if event.get("type") == "switch.recorded"
                     and event.get("kind") == "install"), None)
    if recorded is not None:
        return f"install step {recorded['id']}: {recorded['what']}"
    if outcome.record:
        return "no install step: an install step for this landing is already recorded"
    return f"no install step: {outcome.why}"


# -- closing -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Carry:
    """Whether the environment `carry` read carries an install step's landing.
    `carried` is true only when the record's state is done, this environment is the
    step's prefix and host, a source's repo or root is that project's checkout, and
    `source.carries` says that source's commit has the landing. `commit` is that
    source's commit when one was read. `why` says why it is not carried, and is
    empty when it is."""

    carried: bool
    commit: str | None
    why: str


@dataclass(frozen=True)
class Closed:
    """One install step `installed` marked done: the round `name`, the switch, its
    `stage`, the source `commit` the record was at, and the environment's `prefix`
    and `host`."""

    name: str
    switch_id: str
    stage: str | None
    commit: str
    prefix: str
    host: str


@dataclass(frozen=True)
class Close:
    """What `installed` did. `marked` is the steps it marked done. `pending` says
    why it wrote nothing, and is empty when the record's state is done. `skipped`
    is one line for each round it could not write."""

    marked: tuple[Closed, ...]
    pending: str = ""
    skipped: tuple[str, ...] = ()


def _held(prefix: str | None) -> str:
    """The environment `prefix` names, this process's when left out, as a switch
    stores it: `str(Path(...))` with no resolve."""
    return str(Path(sys.prefix if prefix is None else prefix))


def _commits(sources: list[dict]) -> str:
    found: list[str] = []
    seen: set[str] = set()
    for one in sources:
        commit = one.get("commit")
        if isinstance(commit, str) and commit and commit not in seen:
            seen.add(commit)
            found.append(commit)
    return ", ".join(found)


def _named(record: dict, checkout: Path) -> list[dict]:
    """The sources whose `repo` or `root` is the project checkout `checkout`. The
    branch is not part of the test: it chose which paths a finish diffs, and closing
    asks whether the installed commit has the landing."""
    found = []
    for one in record.get("sources") or ():
        if not isinstance(one, dict):
            continue
        if (_same_path(one.get("repo") or "", checkout)
                or _same_path(one.get("root") or "", checkout)):
            found.append(one)
    return found


def _checkout(project: str) -> Path | None:
    """The checkout the projects list names for `project`, or None when it names
    none. `UnfencedTest` propagates."""
    try:
        _key, root = folders.root(project)
    except UnfencedTest:
        raise
    except RoundsError:
        return None
    return root


def carry(switch, *, prefix: str | None = None) -> Carry:
    """Whether the environment at `prefix` (this process's when left out) carries
    `switch`'s landing.

    The switch's prefix and host must be this environment's. A source names the
    switch's project when its repo or its root is that project's checkout. On a
    local origin `source.carries` is asked with that source's `repo`, the origin
    path, not the checkout. The record's state must be done. Raises only
    `UnfencedTest`."""
    held = _held(prefix)
    host = places.host()
    landing = switch.landing or ""
    if not switch.prefix or not switch.host or not switch.repo or not landing:
        return Carry(carried=False, commit=None, why=f"{switch.id} names no install to read")
    if switch.prefix != held or switch.host != host:
        return Carry(carried=False, commit=None,
                     why=(f"{switch.id} names the install at {switch.prefix} on "
                          f"{switch.host}; this environment is {held} on {host}"))
    try:
        record = source.read(held)
    except UnfencedTest:
        raise
    except source.SourceError as exc:
        return Carry(carried=False, commit=None,
                     why=(f"{_one_line(str(exc))}, so it is not shown to carry "
                          f"{landing}"))
    if record is None:
        return Carry(carried=False, commit=None,
                     why=("this environment has no source record, so it does not "
                          f"carry {landing}"))
    checkout = _checkout(switch.repo)
    matched = _named(record, checkout) if checkout is not None else []
    commits = _commits(matched or [one for one in record.get("sources") or ()
                                   if isinstance(one, dict)])
    noted = f", at {commits}" if commits else ""
    if record.get("state") != source.DONE:
        commit = matched[0].get("commit") if matched else None
        return Carry(carried=False, commit=commit if isinstance(commit, str) else None,
                     why=(f"the source record is {record.get('state')}{noted}, so it "
                          f"does not carry {landing}"))
    if checkout is None or not matched:
        named = f"no source names {switch.repo}"
        if commits:
            named += f"; the record is at {commits}"
        return Carry(carried=False, commit=None,
                     why=f"{named}, so it does not carry {landing}")
    faults: list[tuple[str, str]] = []
    for one in matched:
        commit = one.get("commit")
        repo = one.get("repo")
        if (not isinstance(commit, str) or not commit
                or not isinstance(repo, str) or not repo):
            continue
        try:
            if source.carries(repo, landing, prefix=held):
                return Carry(carried=True, commit=commit, why="")
        except UnfencedTest:
            raise
        except source.SourceError as exc:
            return Carry(carried=False, commit=commit,
                         why=(f"{_one_line(str(exc))}, so it is not shown to carry "
                              f"{landing}"))
        except source.GitError as exc:
            faults.append((commit, _one_line(str(exc)) or "git failed"))
    if faults:
        commit, why = faults[0]
        return Carry(carried=False, commit=commit,
                     why=(f"the install at {held} on {host} is at {commit}, and it "
                          f"could not be read ({why}), so it is not shown to carry "
                          f"{landing}"))
    held_commit = matched[0].get("commit")
    return Carry(carried=False,
                 commit=held_commit if isinstance(held_commit, str) else None,
                 why=(f"the install at {held} on {host} is at {_commits(matched)}, "
                      f"which does not carry {landing}"))


def _open_rounds(settings) -> tuple[list[tuple[str, object]], list[str]]:
    """Each open round, as `(name, state)`, and a line for each project or round
    whose log could not be read."""
    homes, failed = folders.homes(settings)
    skipped = [f"{one.project}: {one.reason}" for one in failed]
    found: list[tuple[str, object]] = []
    for home in homes:
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            where = write.Where(home.project, home.rounds_dir, slug)
            try:
                looked = write.look(where)
            except UnfencedTest:
                raise
            except NoLog:
                continue
            except RoundsError as exc:
                skipped.append(f"{name}: {exc.reason}")
                continue
            if ending.how(looked.state) is not None:
                continue
            found.append((name, looked.state))
    return found, skipped


def _installed_text(marked: list[Closed]) -> str:
    """The Installed line for `marked`, steps of one install. When every step closed
    at one source commit, the line names it once for the install; when they closed at
    several, the steps are grouped by commit, each group followed by its own."""
    by_commit: dict[str, list[Closed]] = {}
    for one in marked:
        by_commit.setdefault(one.commit, []).append(one)
    prefix = marked[0].prefix
    if len(by_commit) == 1:
        return (f"Installed: {_listed(marked)}; the install at {prefix} is at "
                f"{marked[0].commit[:12]}.")
    groups = "; ".join(f"{_listed(steps)} at {commit[:12]}"
                       for commit, steps in by_commit.items())
    return f"Installed: {groups}; the install at {prefix} carries each at that commit."


def _listed(marked: list[Closed]) -> str:
    return ", ".join(
        f"{one.name}{' ' + one.stage if one.stage else ''} ({one.switch_id})"
        for one in marked)


def _tell_installed(marked: list[Closed], to: list[str], *, comms: Any) -> None:
    if not marked or not to:
        return
    parts = tuple(f"{one.name}:{one.stage or 'none'}:{one.switch_id}" for one in marked)
    landed._send(
        "the Installed line", (landed.KEY, "installed", marked[0].prefix,
                               marked[0].host, *parts), to, _installed_text(marked),
        fields={"installed": list(parts), "prefix": marked[0].prefix}, comms=comms,
        say=lambda _line: None)


def installed(*, by: str, prefix: str | None = None, settings=None,
              comms: Any = telling.LOAD, opened=None) -> Close:
    """Mark done each open install switch this environment carries, and return what
    was closed.

    Reads the record at `prefix` (this process's when left out). Writes nothing
    unless its state is done: a missing, unreadable or unfinished record closes
    nothing and `pending` says why. A switch is carried when `carry` says so. The
    mark is `switches.mark` under that round's write lock, so a switch closed
    already is written once. Raises `UnfencedTest`. One round that can't be
    written is named in `skipped` and the walk goes on. `opened` is the open rounds
    already read, each `(name, state)`; with it given, those are the rounds walked
    and an empty list walks none."""
    settings = own.load() if settings is None else settings
    held = _held(prefix)
    try:
        record = source.read(held)
    except UnfencedTest:
        raise
    except source.SourceError as exc:
        return Close(marked=(), pending=_one_line(str(exc)))
    if record is None:
        return Close(marked=(), pending="this environment has no source record")
    if record.get("state") != source.DONE:
        return Close(marked=(), pending=f"the source record is {record.get('state')}")
    if opened is None:
        rounds, skipped = _open_rounds(settings)
    else:
        rounds, skipped = list(opened), []
    marked: list[Closed] = []
    recipients: list[str] = []
    for name, state in rounds:
        try:
            for one in switches.open_of(state):
                if one.kind != switches.INSTALL:
                    continue
                found = carry(one, prefix=prefix)
                if not found.carried:
                    continue
                try:
                    written = switches.mark(name, one.id, by=by, settings=settings,
                                            carry=found, send_on=False)
                except UnfencedTest:
                    raise
                except Refused as exc:
                    skipped.append(f"{name} {one.id}: {exc.unmet[0].reason}")
                    continue
                except RoundsError as exc:
                    skipped.append(f"{name} {one.id}: {exc.reason}")
                    continue
                if written.event is None:
                    continue
                commit = written.event.get("value")
                if not isinstance(commit, str) or not commit:
                    continue
                marked.append(Closed(
                    name=name, switch_id=one.id, stage=one.stage, commit=commit,
                    prefix=one.prefix or held, host=str(written.event.get("host") or "")))
                recipients.extend(landed.names(settings, one.repo or name.partition("/")[0]))
        except UnfencedTest:
            raise
        except RoundsError as exc:
            skipped.append(f"{name}: {exc.reason}")
        except Exception as exc:  # noqa: BLE001 -- one round cannot hide the others
            skipped.append(f"{name}: {_one_line(str(exc)) or type(exc).__name__}")
    _tell_installed(marked, list(dict.fromkeys(recipients)), comms=comms)
    return Close(marked=tuple(marked), skipped=tuple(skipped))


__all__ = ["HOW_UNREAD", "Carry", "Close", "Closed", "Outcome", "carry", "check",
           "finish_line", "installed"]
