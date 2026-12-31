"""Sending a build placed in the cloud (`build_place.place`) to a Claude cloud session:
`moxi rounds build ROUND B<n> --cloud` pushes the build's start commit, starts the
project's cloud task (`cloud_build.start`) with the build's brief in its text, and
records the send; the build is a kind of send of its own (`KIND`), so its records, its
count of places and its words are never a check's.

**The gates.** The build is commissioned and open in an open round; its newest placing
(`build_place.placed_of`) is in the cloud; its build step is marked for the queue with a
brief, which with the stage's base brief holds no more than `build_place.BRIEF_CHARS_MAX`
characters now; its worktree holds nothing uncommitted and is at the build's base; no
claim holds the build but this build's own cloud claim (`own_claim`); and cloud loads at
`build_place.CLOUD_INTERFACE`. The text of the fire, made before anything is pushed, is
no longer than `FIRE_CHARS_MAX`. A gate that fails ends the command with exit 3, and a
build placed in the cloud is placed here first (`place_here`), its place given back.
A build not placed in the cloud is refused with how to place it, and nothing is
recorded.

**The state** (`cloud_place.standing`, of `KIND`) is read from the round's log and from
the build's cloud branch (`read_branch`), as a check's request is: the request is the
cloud placing, its sends are `SENDING` and `SENT`. Nothing sent yet is `unsent`; a
session that may be going is `running`, and `dead` once `cloud_build.wait_s` has passed
since its send; a report at the tip is `answered`; a branch that does not sit on the
start commit is `unusable`; a build taken in is `done`.

**One try** (`Sender.send_once`), with the build's own request lock held
(`request_lock`, a file of the build's own, never a check's) and a ticket of the quiet
gate:

1. The state is read again; anything but `unsent` for the same placing is left alone.
2. The start commit has the base's tree and the base as its one parent, and the message
   `cloud build of <round> <stage> [skip ci]`; a send made before keeps the commit of
   its first send where the repo still has it.
3. `SENDING` is appended, under the round's lock and only while the sends on record are
   the ones step 1 read; the build's row in the project's count then gets its end,
   `wait_s` from now.
4. The start commit is pushed, never forced, to the build's cloud branch alone
   (`cloud_send.push`), with `cloud_build.push_env` set for that push.
5. The log is read once more: the placing still stands and this send is the newest on
   record. Else nothing is started, and the state is read again.
6. The cloud task is fired with `fire_text`, and `cloud_place.judge` reads its answer.
7. `SENT` is appended with the outcome, the session's link and why.

With the first send that started a session, or may have, the command records the
build's claim for a builder elsewhere (`claiming.claim` with `no_session`), with the
launcher's request id where one is stamped and the session's link (`cloud`). A
refusal that may pass, an install pending (`quiet.Blocked`) and a round's lock or a
remote that can't be read end the command with exit 75 and nothing recorded as an end; a
refusal a person must mend ends it as a failed gate. A process ended between `SENDING`
and `SENT` and run again never fires a second time: a pushed start commit with a
`SENDING` record for this placing may have a session.

**The wait** (`--wait`) reads the log and the branch again every `POLL_S`, holding no
lock and no ticket of the quiet gate meanwhile, and leaves the launcher's command count
at its first wait. A session that gave no report in `wait_s` from its send, or a branch
that does not sit on the start commit, ends the command with exit 1 (`BuildFailed`), the
build placed here and its place given back; the branch stays on the remote. An update of
the install pending ends it with 75, the session going on.

**The take-in**, with the build's request lock held and the gates read again, so the
worktree is clean at the build's base:

1. The branch is proved before anything is applied (`prove`): its tip is one commit that
   changes `REPORT_FILE` alone, on top of commits that sit one on another down to the
   start commit, none of them a merge. The report is data: no path in it is opened and
   nothing in it is run.
2. Each code commit is applied (`git cherry-pick --no-commit`) and committed by `git
   commit`, hooks on, with its author, its message less `[skip ci]`, and the line
   `rebuilding.commit_line` gives for the staged tree (`rebuilding.with_line`).
3. The tree here must equal the session's last code commit's, `REPORT_FILE` aside. A
   differing tree or a refused commit ends with exit 1 and the build placed here.
4. The report is written into the round's folder as the build's report
   (`briefing.report_name`), `TAKEN_IN` is appended and the place is given back. Any
   failure before that record restores the clean worktree to its base. A report
   whose hand-in is not `done` places the build here: what is left is built here.
5. Run with no launcher's request id stamped, by hand, the command records the hand-in
   from that report (`hand_in.hand_in`) and frees the build step of its own claim; run by
   the queue, the driver hands the job in from the same report.

**Connectors.** A report whose `connectors:` line names any (`connectors_of`) is taken
in all the same, since its code is proved, but the project's cloud then takes no build
until a person opens it (`build_place.shut`, `moxi rounds place PROJECT --cloud-open`).

**A late report.** After an end of 1 the branch stays on the remote; `take_in` takes a
report that came later in alone, for the newest placing that was sent
(`sent_placing`), refused unless the worktree is still clean at the build's base.

No lock of the round is held while the network is used or while the command waits.
"""

from __future__ import annotations

import os
import re
import stat
import time
from collections.abc import Callable, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from moxi import exit as exits
from moxi import files, modules

from . import (build_place, builds, checking, cloud_check, cloud_place, cloud_send, folders,
               paths, places, quiet, step_workers, write)
from . import settings as own
from . import state as states
from .cloud_place import (ANSWERED, DEAD, DONE, REFUSED, RUNNING, STARTED, UNCLEAR, UNSENT,
                          Answer, judge)
from .cloud_place import one_line as _line
from .errors import Locked, NoLog, NoRound, Refused, RoundsError, UnfencedTest, Unmet
from .gitreads import Git, GitError

#: The records of a build's send about to be made, and of what became of it.
SENDING = "build.sending"
SENT = "build.sent"
#: The record of a build's commits taken in from its cloud branch.
TAKEN_IN = "build.taken_in"
#: The most characters the text of a fire may hold.
FIRE_CHARS_MAX = 65_536
#: The file a cloud session writes last, alone in the tip commit of its branch.
REPORT_FILE = "CLOUD-REPORT.md"
#: Limits for the report blob and the part carried into the hand-in log.
REPORT_BYTES_MAX = 256 * 1024
OWED_BYTES_MAX = 16 * 1024
OWED_LINES_MAX = 128
#: The folder, in rounds' folder of lock files, of the builds' request locks.
LOCKS_DIR = "cloud-builds"
#: How long a try waits for the build's request lock, in seconds.
REQUEST_LOCK_S = cloud_send.REQUEST_LOCK_S
#: How long git may take over one commit of the take-in, its hooks included, in seconds.
COMMIT_TIMEOUT_S = 600.0
#: How often a waiting send reads the log and the branch again, in seconds.
POLL_S = 90.0
#: The sleep a waiting send waits with; a test that fakes it patches this.
_sleep = time.sleep
#: The place a timed row is counted with: the build took its place when it was placed,
#: so the send gives its row an end and is never refused for want of a place.
_HELD = 1 << 30


def result_of(state: states.State, stage: str, request: Mapping) -> dict | None:
    """What ended the cloud placing `request` of `stage`: its take-in (`TAKEN_IN`); None
    while it is open."""
    for one in state.history:
        if (one["type"] == TAKEN_IN and one.get("stage") == stage
                and one["n"] > request["n"] and one.get("branch") == request.get("branch")):
            return one
    return None


def _read_of_kind(worktree: Path, request: Mapping, *, remote: str,
                  within_s: float | None = None) -> cloud_check.Read:
    """What the branch of the placing `request` holds, read with no start commit: only
    whether it is there, and at which commit."""
    return read_branch(worktree, remote=remote, branch=str(request.get("branch")),
                       start=None, within_s=within_s)


def kind() -> cloud_place.SendKind:
    """A build's kind of send (`cloud_place.SendKind`): its records, its settings table,
    its count of places (`build_place.SESSIONS_DIR`), its command and its readers."""
    return cloud_place.SendKind(
        word="build", requested=build_place.PLACED, sending=SENDING, sent=SENT,
        table="cloud_build", sessions_dir=build_place.SESSIONS_DIR,
        command="moxi rounds build {name} {stage} --cloud", settings_of=own.cloud_build,
        result_of=result_of, read=_read_of_kind)


def request_lock(repo: str, name: str, stage: str, env=None) -> Path:
    """The lock a send of the build of `stage` of the round `name` holds: one file for
    each build of the project `repo`, apart from the checks' (`cloud_send.request_lock`)."""
    return paths.locks_dir(env) / LOCKS_DIR / repo / "requests" / name / f"{stage.lower()}.lock"


# -- the branch ------------------------------------------------------------------------------

def read_branch(cwd: Path, *, remote: str, branch: str, start: str | None,
                within_s: float | None = None) -> cloud_check.Read:
    """What `branch` on `remote` holds, fetched into the repo at `cwd` (the build's
    worktree, whose `FETCH_HEAD` it is): `PENDING` with no branch, at `start`, or above
    it with no report at its tip; `RESULT` where its tip changes `REPORT_FILE` and that
    file holds a `## Hand-in` section (`hand_in.parse`), `data` giving the report's text,
    the rest of the branch being proved by the take-in (`prove`); `UNUSABLE` where the
    branch does not sit on `start` or the report exceeds its limits. With `start` None
    only the head is read. Raises `cloud_check.ReadFailed` when git can't read the remote."""
    timeout_s = cloud_check.FETCH_TIMEOUT_S if within_s is None else min(
        float(cloud_check.FETCH_TIMEOUT_S), max(within_s, 1.0))
    ref = f"refs/heads/{branch}"
    code, _out = cloud_check._git(["git", "ls-remote", "--exit-code", remote, ref], cwd,
                                  ok=(0, 2), timeout_s=timeout_s)
    if code == 2:
        return cloud_check.Read(cloud_check.PENDING, why=(f"{branch} is not on {remote}",))
    cloud_check._git(["git", "fetch", "--no-tags", "--quiet", remote, ref], cwd,
                     timeout_s=timeout_s)
    head = cloud_check._git(["git", "rev-parse", "--verify", "FETCH_HEAD^{commit}"], cwd,
                            timeout_s=timeout_s)[1].strip()
    if start is None or head == start:
        return cloud_check.Read(cloud_check.PENDING, head,
                                (f"{branch} is at {head[:12]}, its start commit",))
    git = Git(cwd)
    try:
        if not git.is_ancestor(start, head):
            return cloud_check.Read(cloud_check.UNUSABLE, head, (
                f"{branch} is at {head[:12]}, which does not sit on the start commit "
                f"{start[:12]}",))
        parents = git.parents(head)
        if parents and REPORT_FILE in git.changed_paths(parents[0], head):
            report = _read_report(git, head)
            if report is not None:
                return report
    except GitError as exc:
        raise cloud_check.ReadFailed(list(exc.argv), exc.reason) from None
    return cloud_check.Read(cloud_check.PENDING, head, (
        f"{branch} is at {head[:12]}, with no report at its tip yet",))


def _read_report(git: Git, head: str) -> cloud_check.Read | None:
    """Check the blob's size before reading its text, then bound the hand-in's owed items."""
    from . import hand_in

    _, meta = git._run("cat-file", "--batch-check", stdin_data=f"{head}:{REPORT_FILE}\n")
    parts = meta.split()
    if len(parts) != 3 or parts[1] != "blob":
        return None
    if int(parts[2]) > REPORT_BYTES_MAX:
        return cloud_check.Read(cloud_check.UNUSABLE, head,
                                (f"its report exceeds {REPORT_BYTES_MAX:,} bytes",))
    try:
        text = git.text_at(head, REPORT_FILE) or ""
    except UnicodeDecodeError:
        return cloud_check.Read(cloud_check.UNUSABLE, head, ("its report is not UTF-8",))
    block = hand_in.parse(text)
    if block is None or block.where != hand_in.REPORT:
        return None
    if (len(block.owed_lines) > OWED_LINES_MAX
            or len(block.owed.encode("utf-8")) > OWED_BYTES_MAX):
        return cloud_check.Read(cloud_check.UNUSABLE, head, (
            f"its report's owed runs exceed {OWED_LINES_MAX:,} lines "
            f"or {OWED_BYTES_MAX:,} bytes",))
    return cloud_check.Read(cloud_check.RESULT, head, (), {"report": text})


# -- the proof of the branch -------------------------------------------------------------------

@dataclass(frozen=True)
class Proof:
    """What the proof of a branch found: the code `commits` to take in, oldest first, and
    `last`, the commit below the report; or `why` it is refused."""

    commits: tuple[str, ...] = ()
    last: str | None = None
    why: str | None = None


def prove(cwd: Path, *, start: str, tip: str) -> Proof:
    """Prove the branch at `tip` in the repo at `cwd` before anything of it is applied:
    `tip` is one commit that changes `REPORT_FILE` alone, on top of commits that sit one
    on another down to `start`, none of them a merge, and none of them changing
    `REPORT_FILE` beside other paths. A commit that changes `REPORT_FILE` alone below the
    tip is a note of the session's and is not taken in. Nothing in the report is read.
    Raises `GitError` where git can't read the commits."""
    git = Git(cwd)
    parents = git.parents(tip)
    if len(parents) != 1:
        return Proof(why=f"the tip {tip[:12]} has {len(parents)} parents, not one")
    if git.changed_paths(parents[0], tip) != {REPORT_FILE}:
        return Proof(why=f"the tip {tip[:12]} is not the report alone: it changes "
                         f"{', '.join(sorted(git.changed_paths(parents[0], tip))) or 'nothing'}")
    if not git.is_ancestor(start, parents[0]):
        return Proof(why=f"the branch does not sit on the start commit {start[:12]}")
    chain: list[str] = []
    commit = parents[0]
    while commit != start:
        below = git.parents(commit)
        if len(below) != 1:
            return Proof(why=(f"{commit[:12]} is a merge commit" if below else
                              f"the branch does not sit on the start commit {start[:12]}"))
        chain.append(commit)
        commit = below[0]
    commits = []
    for one in reversed(chain):
        changed = git.changed_paths(git.parents(one)[0], one)
        if changed == {REPORT_FILE}:
            continue
        if REPORT_FILE in changed:
            return Proof(why=f"the commit {one[:12]} changes {REPORT_FILE} beside its code")
        commits.append(one)
    return Proof(commits=tuple(commits), last=parents[0])


def _without_skip(message: str) -> str:
    """`message` less `cloud_check.SKIP_CI`, and less a line that held it alone."""
    lines = [line.replace(cloud_check.SKIP_CI, "").rstrip() for line in message.splitlines()]
    kept = [line for line, was in zip(lines, message.splitlines(), strict=True)
            if line or not was.strip()]
    return "\n".join(kept).strip() + "\n"


# -- the ends ----------------------------------------------------------------------------------

class GateFailed(Refused):
    """A gate of the send does not hold, or a person must mend what refused it; the
    build was placed here (exit 3)."""


class NotPlaced(Refused):
    """The build is not placed in the cloud: nothing is sent and nothing recorded."""


class BuildFailed(RoundsError):
    """The cloud build ended with nothing taken in; it was placed here (exit 1)."""

    exit_code = exits.ERROR


class TryAgain(RoundsError):
    """Nothing ended: running the command again is worth it (exit 75)."""

    exit_code = exits.TEMPFAIL


class _Moved(Exception):
    """The placing is not there to send any more, or another process sends it."""


@dataclass
class Found:
    """What the gates read of the build: the round's `name`, the `stage` and its `repo`,
    the `build`, its cloud `placing`, its `worktree`, the `brief` and its stage's base
    brief (`base_brief`, None where it has none), the project's `table` and the
    check's `remote`, the gates that do not hold (`unmet`), and the build's take-in
    (`taken`), which reads no gate, where one is on record."""

    name: str
    stage: str
    repo: str
    build: builds.Build | None = None
    placing: Mapping | None = None
    worktree: Path | None = None
    brief: Path | None = None
    base_brief: Path | None = None
    table: Mapping = field(default_factory=dict)
    remote: str = "origin"
    unmet: list[Unmet] = field(default_factory=list)
    taken: Mapping | None = None

    @property
    def branch(self) -> str:
        """The build's cloud branch, as its placing named it."""
        return str((self.placing or {}).get("branch") or "")


def own_claim(state: states.State, build: builds.Build, placing: Mapping | None) -> dict | None:
    """The build's own cloud claim: the newest `build.claimed` since `placing` that names a
    cloud session (`cloud`); None for none."""
    if placing is None:
        return None
    mine = [one for one in state.history
            if one.get("type") == "build.claimed" and one.get("stage") == build.stage
            and one.get("n", 0) > placing.get("n", 0) and one.get("cloud")]
    return mine[-1] if mine else None


def _other_claim(state: states.State, build: builds.Build, placing: Mapping | None
                 ) -> str | None:
    """Who holds a claim on `build` that is not its own cloud claim, as the driver reads
    one (`driving.holds`); None for none."""
    from . import driving

    for one in state.history:
        if (one.get("type") == "build.claimed" and one.get("stage") == build.stage
                and one.get("n", 0) > build.n and driving.holds(state, one)
                and not (placing is not None and one.get("cloud")
                         and one.get("n", 0) > placing.get("n", 0))):
            return str(one.get("actor") or "a person")
    return None


def brief_path(stored: str, round_dir: Path) -> Path:
    """The brief file a record names: from the round's folder where it is relative."""
    path = Path(places.expand_home(stored))
    return path if path.is_absolute() else round_dir / path


def sent_placing(state: states.State, build: builds.Build) -> dict | None:
    """The newest cloud placing of `build` that a send is on record for, standing or
    not: the one a late report is taken in for. None for none."""
    placings = [one for one in state.history if one["type"] == build_place.PLACED
                and one.get("stage") == build.stage and one["n"] > build.n
                and one.get("place") == build_place.CLOUD]
    for placing in reversed(placings):
        if any(one["type"] == SENDING and one.get("stage") == build.stage
               and one["n"] > placing["n"] and one.get("branch") == placing.get("branch")
               for one in state.history):
            return placing
    return None


def look(state: states.State, *, name: str, stage_id: str, settings, round_dir: Path,
         late: bool = False) -> Found:
    """Read the build of `stage_id` of the round `name` folded in `state` under the
    send's gates; each that does not hold is in `unmet`. Raises `NotPlaced` for a build
    with no cloud placing standing. With `late`, for a late report's take-in, the placing
    is the newest that was sent (`sent_placing`), standing or not, and only the worktree's
    gate is read."""
    from . import stages

    stage = stages.find(state, stage_id)
    show = f"moxi rounds show {name}"
    if stage is None or stage.repo is None:
        raise Refused([Unmet(f"{name} declares no stage {stage_id} that builds code",
                             show)])
    found = Found(name=name, stage=stage_id, repo=stage.repo,
                  table=own.cloud_build(settings, stage.repo),
                  remote=str(own.cloud_check(settings, stage.repo)["remote"]))
    build = builds.current(state, stage_id)
    if build is None or build.ended is not None or state.status != states.OPEN:
        found.unmet.append(Unmet(f"{stage_id} of {name} has no open build to send", show))
        return found
    found.build = build
    taken = [one for one in state.history if one["type"] == TAKEN_IN
             and one.get("stage") == stage_id and one["n"] > build.n]
    if taken:
        found.taken = taken[-1]
        return found
    placing = (sent_placing(state, build) if late
               else build_place.placed_of(state, stage_id))
    if late and placing is None:
        raise NotPlaced([Unmet(f"no send of {stage_id} of {name} to a cloud session is on "
                               "record, so there is nothing to take in", show)])
    if placing is None or placing.get("place") != build_place.CLOUD:
        where = ("has no placing" if placing is None
                 else f"is placed here: {placing.get('why')}")
        raise NotPlaced([Unmet(
            f"{stage_id} of {name} {where}, so it is not sent to a cloud session",
            f"place it in the cloud with its build step not marked for the queue: moxi "
            f"rounds place {name} {stage_id} --cloud --record PTR, then mark it --queued "
            "--brief F")])
    found.placing = placing
    if late:
        worktree = Path(places.expand_home(
            checking.commission_of(state, build).get("worktree") or ""))
        if not worktree.is_dir():
            found.unmet.append(Unmet(f"the worktree {worktree} of {stage_id} is not there",
                                     show))
        else:
            found.worktree = worktree
            found.unmet.extend(_clean_at_base(worktree, build, name=name))
        return found
    worker = step_workers.build_worker(state, build)
    if not worker.queued or not worker.brief:
        found.unmet.append(Unmet(f"{stage_id}'s build step is not marked for the queue "
                                 "with a brief", f"moxi rounds mark {name} {stage_id} "
                                 "--step build --queued --brief F"))
    else:
        found.brief = brief_path(worker.brief, round_dir)
        try:
            read = build_place.read_brief(found.brief)
        except OSError as exc:
            found.unmet.append(Unmet(f"the brief {found.brief} can't be read: "
                                     f"{exc.strerror or exc}", show))
        else:
            if read.chars > build_place.BRIEF_CHARS_MAX:
                found.unmet.append(Unmet(
                    f"its brief and its base brief hold {read.chars:,} characters, more "
                    f"than {build_place.BRIEF_CHARS_MAX:,}", "build it here"))
            base = build_place.base_brief(found.brief)
            found.base_brief = base if base is not None and base.is_file() else None
    commissioned = checking.commission_of(state, build)
    worktree = Path(places.expand_home(commissioned.get("worktree") or ""))
    if not commissioned.get("worktree") or not worktree.is_dir():
        found.unmet.append(Unmet(f"the worktree {worktree} of {stage_id} is not there",
                                 show))
    else:
        found.worktree = worktree
        found.unmet.extend(_clean_at_base(worktree, build, name=name))
    who = _other_claim(state, build, placing)
    if who is not None:
        found.unmet.append(Unmet(f"{who} claimed {stage_id}'s build, and a claimed build "
                                 "is not sent to the cloud", show))
    cloud = modules.load("cloud", interface=build_place.CLOUD_INTERFACE)
    if not cloud.ok:
        found.unmet.append(Unmet(
            f"cloud, which starts a cloud session, can't be used here "
            f"({cloud.reason or cloud.state})", "moxi install cloud, or update it"))
    return found


def _clean_at_base(worktree: Path, build: builds.Build, *, name: str) -> list[Unmet]:
    """Whether the worktree holds nothing uncommitted and is at the build's base."""
    git = Git(worktree)
    try:
        head = git._commit("HEAD")
        changes = git.has_changes()
    except GitError as exc:
        return [Unmet(f"git can't read the worktree {worktree}: {exc.reason}",
                      f"moxi rounds show {name}")]
    unmet = []
    if changes:
        unmet.append(Unmet(f"the worktree {worktree} holds changes not committed, and a "
                           "build is sent only from a clean worktree",
                           "commit them elsewhere or take them away"))
    if head != build.base:
        unmet.append(Unmet(f"the worktree {worktree} is at {str(head)[:12]}, not at the "
                           f"build's base {build.base[:12]}, so the build was begun here",
                           f"build it here: moxi rounds place {name} {build.stage} --here "
                           "--record PTR"))
    return unmet


def fire_text(*, name: str, stage: str, base: str, start: str, branch: str,
              base_brief: str, brief: str) -> str:
    """The text the cloud task is fired with: five lines, a blank line, then the stage's
    base brief and its build brief as they are."""
    head = "\n".join((f"round: {name}", f"stage: {stage}", f"base: {base}",
                      f"start: {start}", f"branch: {branch}"))
    return f"{head}\n\n{base_brief}{brief}"


# -- the send ----------------------------------------------------------------------------------

class Sender:
    """The send of the build of `stage` of the round `target`, run by `by`. `say` is told
    each line the command prints; `fire` stands in for the cloud module's `fire` where a
    test gives one."""

    def __init__(self, target: str, stage: str, *, by: str, settings=None, env=None,
                 say: Callable[[str], None] | None = None,
                 wait_s: float = write.WAIT_S) -> None:
        if not isinstance(target, str) or "/" not in target:
            from .errors import BadArgument

            raise BadArgument(f"{target!r} is not a round",
                              "name the round as <project>/<slug>: build ROUND B<n> --cloud")
        project, slug = folders.split(target)
        self.settings = own.load() if settings is None else settings
        home = folders.home(project, self.settings)
        self.name, self.stage, self.by, self.env = f"{home.project}/{slug}", stage, by, env
        self.where = write.Where(home.project, home.rounds_dir, slug)
        self.round_dir = home.round_dir(slug)
        self.say = say or (lambda _line: None)
        self.lock_wait_s = wait_s
        self.kind = kind()
        self.clock = cloud_send.Clock()
        self.stamp = quiet.record_stamp()
        self.command = self.kind.command_of(self.name, stage)
        #: The launcher's command count of this queued run, left at the first wait.
        self.count = None
        #: Whether this takes a late report in alone (`take_in_late`).
        self.late = False

    # -- what is read ------------------------------------------------------------------

    def read(self) -> tuple[Found, states.State]:
        """The build under the gates, read from the log under the round's lock."""
        try:
            view = write.look(self.where, wait_s=self.lock_wait_s, env=self.env)
        except NoLog:
            raise NoRound(self.name) from None
        except Locked as exc:
            raise TryAgain(f"the round's lock is held: {exc.reason}",
                           f"{self.command} tries again") from None
        return look(view.state, name=self.name, stage_id=self.stage,
                    settings=self.settings, round_dir=self.round_dir,
                    late=self.late), view.state

    def start_of(self, state: states.State, found: Found) -> str | None:
        """The start commit of the newest send of the placing on record, None for none."""
        made = cloud_place.sends(state, self.stage, found.placing, kind=self.kind)
        return str(made[-1][0].get("push_commit")) if made else None

    def stand(self, state: states.State, found: Found) -> cloud_place.Standing:
        """Where the placing stands by `state` and its branch, read now."""
        read = None
        if self.kind.result_of(state, self.stage, found.placing) is None:
            start = self.start_of(state, found)
            try:
                read = read_branch(found.worktree, remote=found.remote, branch=found.branch,
                                   start=start)
            except cloud_check.ReadFailed as exc:
                raise TryAgain(f"{found.remote} can't be read: {exc.why}",
                               f"{self.command} tries again") from None
            if start is None and read.head is not None:
                # The branch may have appeared after the log read. Recheck both
                # under the request lock before treating it as someone else's.
                return cloud_place.Standing(UNSENT, request=found.placing, read=read)
        return cloud_place.standing(state, self.stage, found.placing, read,
                                    wait_s=float(found.table["wait_s"]),
                                    passed_s=self.clock.passed_s, kind=self.kind)

    # -- the ends --------------------------------------------------------------------------

    def place_here(self, found: Found, why: str) -> None:
        """Place the build here, for `why`, and give its cloud place back; never raises
        but for the test fence and the round's lock."""
        fields = {"stage": self.stage, "place": build_place.HERE, "why": why, "line": None,
                  "brief": None, "week": None, "branch": None,
                  "at_once": int(found.table.get("at_once") or 0), "here_marked": None}

        def event(view, _result):
            standing = build_place.placed_of(view.state, self.stage)
            if standing is None or standing.get("n") != (found.placing or {}).get("n"):
                return None
            return write.Entry(build_place.PLACED, fields)

        if found.placing is not None:
            write.record(self.where, by=self.by, event=event, wait_s=self.lock_wait_s,
                         env=self.env)
        if found.branch:
            build_place.count(found.repo, self.env).remove(found.branch)

    def refuse(self, found: Found, unmet: list[Unmet]) -> GateFailed:
        """Place the build here for the first of `unmet` and give the refusal to raise."""
        self.place_here(found, f"a gate of its send did not hold: {unmet[0].reason}")
        return GateFailed(unmet)

    # -- one try ---------------------------------------------------------------------------

    @contextmanager
    def _request_held(self, repo: str):
        lock_path = request_lock(repo, self.name, self.stage, self.env)
        held = files.lock(lock_path, timeout_s=REQUEST_LOCK_S)
        try:
            held.__enter__()
        except files.LockTimeout as exc:
            raise TryAgain(f"another process sends {self.stage}: {lock_path} is held by "
                           f"{exc.holder}", f"{self.command} tries again") from None
        try:
            yield
        finally:
            held.__exit__(None, None, None)

    def _start_commit(self, state: states.State, found: Found) -> str:
        """The commit a send pushes: that of its first send where the repo still has it,
        else a new one with the base's tree and the base as its parent."""
        git = Git(found.worktree)
        for sending, _sent in cloud_place.sends(state, self.stage, found.placing,
                                                 kind=self.kind):
            commit = str(sending.get("push_commit"))
            if git._commit(commit) == commit:
                return commit
        base = found.build.base
        argv = ["git", "commit-tree", f"{base}^{{tree}}", "-p", base, "-m",
                f"cloud build of {self.name} {self.stage} {cloud_check.SKIP_CI}"]
        try:
            return cloud_check._git(argv, found.worktree)[1].strip()
        except cloud_check.ReadFailed as exc:
            raise self.refuse(found, [Unmet(f"the start commit could not be made, so "
                                            f"nothing was pushed: {exc.why}",
                                            f"fix what git says, then {self.command}")]
                              ) from None

    def _text(self, found: Found, start: str) -> str:
        """The text of the fire, refused as a gate where it is over `FIRE_CHARS_MAX`."""
        try:
            brief = found.brief.read_text(encoding="utf-8")
            base = ("" if found.base_brief is None
                    else found.base_brief.read_text(encoding="utf-8"))
        except OSError as exc:
            raise self.refuse(found, [Unmet(f"the brief can't be read: {exc}",
                                            f"moxi rounds show {self.name}")]) from None
        text = fire_text(name=self.name, stage=self.stage, base=found.build.base,
                         start=start, branch=found.branch, base_brief=base, brief=brief)
        if len(text) > FIRE_CHARS_MAX:
            raise self.refuse(found, [Unmet(
                f"the text of the fire holds {len(text):,} characters, more than "
                f"{FIRE_CHARS_MAX:,}, so nothing was pushed", "build it here")])
        return text

    def _still_mine(self, state: states.State, found: Found, made: list) -> None:
        standing = build_place.placed_of(state, self.stage)
        if standing is None or standing.get("n") != found.placing.get("n"):
            raise _Moved
        if cloud_place.sends(state, self.stage, found.placing, kind=self.kind) != made:
            raise _Moved

    def _record(self, entry: Callable[[write.View], write.Entry | None]) -> dict | None:
        try:
            written = write.record(self.where, by=self.by,
                                   event=lambda view, _result: entry(view),
                                   wait_s=self.lock_wait_s, env=self.env)
        except Locked as exc:
            raise TryAgain(f"the round's lock is held: {exc.reason}",
                           f"{self.command} tries again") from None
        return written.events[-1] if written.events else None

    def _sent(self, sending: Mapping, answer: Answer) -> None:
        fields = {key: sending[key] for key in ("stage", "branch", "base", "push_commit")}
        self._record(lambda _view: write.Entry(SENT, {
            **fields, "outcome": answer.outcome, "session": answer.session,
            "why": answer.why, "retry": answer.retry}))

    def _fire(self, api, task: str, text: str) -> Answer:
        """Fire the cloud task. Whatever goes wrong here is `unclear`: only an answer
        that says so means no session was started."""
        try:
            return judge(api.fire(task, text))
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- a start that failed may have started one
            return Answer(UNCLEAR, why=_line(f"the start failed: {exc}"))

    def send_once(self, found: Found, standing: cloud_place.Standing) -> Answer | None:
        """One try, as the module's docstring says; None where nothing was tried, the
        placing having moved or another process sending it."""
        with cloud_send.at_work(self.name, self.stage, self.stamp, self.env, kind=self.kind), \
                self._request_held(found.repo):
            found, state = self.read()
            if found.unmet:
                raise self.refuse(found, found.unmet)
            standing = self.stand(state, found)
            if standing.state != UNSENT:
                return None
            if standing.sending is None and standing.read is not None and standing.read.head:
                raise self.end(found, f"{found.branch} already exists with no send "
                                      "for this placing")
            table = found.table
            task = str(table.get("start") or "")
            if not task:
                raise self.refuse(found, [Unmet("cloud_build.start names no cloud task any "
                                                "more, so nothing was pushed",
                                                "name one, or build it here")])
            api = modules.load("cloud", interface=build_place.CLOUD_INTERFACE).api
            start = (standing.read.head if standing.read is not None and standing.read.head
                     else self._start_commit(state, found))
            text = self._text(found, start)
            before = cloud_place.sends(state, self.stage, found.placing, kind=self.kind)
            fields = {"stage": self.stage, "branch": found.branch, "base": found.build.base,
                      "push_commit": start}

            def sending_entry(view):
                self._still_mine(view.state, found, before)
                return write.Entry(SENDING, fields)

            try:
                sending = self._record(sending_entry)
            except _Moved:
                return None
            build_place.count(found.repo, self.env).add(
                found.branch, wait_s=float(table["wait_s"]), at_once=_HELD)
            try:
                if (before and before[-1][1] is None and cloud_send.remote_head(
                        found.worktree, remote=found.remote, branch=found.branch)
                        is not None):
                    return None
            except cloud_check.ReadFailed as exc:
                raise TryAgain(f"{found.remote} can't be read: {exc.why}",
                               f"{self.command} tries again") from None
            answer = None
            if standing.read is None or standing.read.head != start:
                answer = cloud_send.push(found.worktree, remote=found.remote, commit=start,
                                         branch=found.branch,
                                         push_env=dict(table.get("push_env") or {}),
                                         kind=self.kind)
            if answer is None:
                try:
                    view = write.look(self.where, wait_s=self.lock_wait_s, env=self.env)
                    self._still_mine(view.state, found, [*before, (sending, None)])
                except Locked as exc:
                    raise TryAgain(f"the start commit was pushed and no session was "
                                   f"started: the round's lock is held ({exc.reason})",
                                   f"{self.command} tries again") from None
                except _Moved:
                    return None
                # Nothing slow may come between that look and the start.
                answer = self._fire(api, task, text)
            self._sent(sending, answer)
            return answer

    # -- the command -----------------------------------------------------------------------

    def claim(self, found: Found, state: states.State, link: str | None) -> None:
        """Record the build's cloud claim where none stands since its placing."""
        from . import claiming

        if own_claim(state, found.build, found.placing) is not None:
            return
        claiming.claim(self.name, self.stage, by=self.by, no_session=True,
                       settings=self.settings, wait_s=self.lock_wait_s,
                       cloud=link or "unknown")

    def end(self, found: Found, why: str) -> BuildFailed:
        """Place the build here for `why`, its place given back, and give the failed end
        to raise; its branch stays on the remote."""
        self.place_here(found, why)
        return BuildFailed(f"{self.name} {self.stage}: {why}; the build is placed here",
                           f"its branch {found.branch} stays on {found.remote}; moxi "
                           f"rounds show {self.name}")

    def _try(self, found: Found, standing: cloud_place.Standing) -> None:
        """One try, and what its answer ends the command with where it ends it."""
        try:
            answer = self.send_once(found, standing)
        except quiet.Blocked as exc:
            raise TryAgain(f"an update of the install is pending ({exc}), so nothing was "
                           "sent", f"{self.command} tries again") from None
        if answer is not None and answer.outcome == REFUSED:
            if answer.retry:
                raise TryAgain(f"no session was started: {answer.why}",
                               f"{self.command} tries again")
            if not answer.theirs:
                raise self.refuse(found, [Unmet(f"no session was started: {answer.why}",
                                                answer.fix or "fix what cloud says")])

    def _pause(self) -> None:
        """Wait `POLL_S` with nothing held, the launcher's command count left at the
        first wait, and look at the quiet gate after it."""
        if self.count is not None and not self.count.left:
            self.count.leave(cloud_send.WAITS_ON)
        _sleep(POLL_S)
        try:
            quiet.look(self.stamp, env=self.env)
        except quiet.Blocked as exc:
            raise TryAgain(f"an update of the install is pending ({exc}); the session "
                           "goes on", f"{self.command} --wait joins it again") from None

    def answered(self, found: Found, state: states.State,
                 standing: cloud_place.Standing) -> str:
        """A report is at the tip of the build's branch: take the build in."""
        return self.take_in(found, standing)

    def _apply(self, worktree: Path, commits: tuple[str, ...]) -> tuple[list[str], str | None]:
        """Make each of `commits` again in `worktree`, as the module's docstring says: the
        commits made, and why the take-in is refused where one was."""
        from . import rebuilding

        git = Git(worktree)
        made: list[str] = []
        for one in commits:
            picked = git.answer("cherry-pick", "--no-commit", one, timeout_s=COMMIT_TIMEOUT_S)
            if picked.code != 0:
                return made, f"git could not apply {one[:12]}: {_first_said(picked)}"
            who = git._run("log", "-1", "--format=%an%x00%ae%x00%aI", one)[1].strip()
            author, email, date = (who.split("\0") + ["", "", ""])[:3]
            message = git._run("log", "-1", "--format=%B", one)[1]
            line, _none = rebuilding.commit_line(worktree)
            text = rebuilding.with_line(_without_skip(message), line)
            done = git.answer("commit", "--quiet", "--author", f"{author} <{email}>",
                              "--date", date, "-F", "-", stdin_data=text,
                              timeout_s=COMMIT_TIMEOUT_S)
            if done.code != 0:
                return made, (f"the commit of {one[:12]} was refused: "
                              f"{_first_said(done)}")
            made.append(git._run("rev-parse", "--verify", "HEAD")[1].strip())
        return made, None

    def _back_to_base(self, worktree: Path, base: str) -> None:
        """Put the worktree, found clean at `base` by the gates, back there."""
        git = Git(worktree)
        git.answer("cherry-pick", "--quit")
        git._run("reset", "--hard", "--quiet", base)

    def take_in(self, found: Found, standing: cloud_place.Standing) -> str:
        """Take the build's commits in from its branch, as section "The take-in" of the
        module's docstring says, and return `DONE`."""
        from . import acts, briefing, hand_in

        with self._request_held(found.repo):
            found, state = self.read()
            if found.unmet:
                raise self.refuse(found, found.unmet)
            standing = self.stand(state, found)
            if standing.state != ANSWERED:
                raise TryAgain("the branch changed while it was taken in",
                               f"{self.command} --wait reads it again")
            start, tip = self.start_of(state, found), standing.read.head
            worktree, base = found.worktree, found.build.base
            try:
                proof = prove(worktree, start=start, tip=tip)
            except GitError as exc:
                raise TryAgain(f"git can't read {found.branch}: {exc.reason}",
                               f"{self.command} --wait reads it again") from None
            if proof.why is not None:
                raise self.end(found, f"its take-in was refused: {proof.why}")
            text = str(standing.read.data["report"])
            report = self.round_dir / briefing.report_name(self.stage)
            block = hand_in.parse(text)
            given = connectors_of(text)
            unmet = _clean_at_base(worktree, found.build, name=self.name)
            if unmet:
                raise self.refuse(found, unmet)
            with ExitStack() as undo:
                undo.callback(self._back_to_base, worktree, base)
                made, why = self._apply(worktree, proof.commits)
                if why is None:
                    why = self._different_tree(worktree, base, proof.last)
                if why is None:
                    fields = {"stage": self.stage, "branch": found.branch, "start": start,
                              "tip": tip, "commits": made, "report": report.name,
                              "state": block.state,
                              "connectors": None if given is None else list(given)}

                    def taken_in(_view):
                        self._write_report(report, text, undo)
                        return write.Entry(TAKEN_IN, fields)

                    self._record(taken_in)
                    undo.pop_all()
            if why is not None:
                raise self.end(found, f"its take-in was refused: {why}")
            if given:
                self._shut(found, given)
            stopped = block.state != "done"
            if stopped:
                self.place_here(found, f"its cloud session stopped early (state: "
                                       f"{block.state}), so what is left is built here")
            build_place.count(found.repo, self.env).remove(found.branch)
        self.say(f"{self.name} {self.stage}: {len(made)} commits taken in from "
                 f"{found.branch}, the tree equal to the session's; report {report}")
        if acts.launch_id() is None:
            hand_in.hand_in(self.name, self.stage, report, by=self.by,
                            settings=self.settings)
            self._clear_claim()
            self.say(f"{self.name} {self.stage}: handed in, state {block.state}")
        return DONE

    def _different_tree(self, worktree: Path, base: str, last: str) -> str | None:
        git = Git(worktree)
        head = git._run("rev-parse", "--verify", "HEAD")[1].strip()
        differs = git.changed_paths(head, last) - {REPORT_FILE}
        if differs or REPORT_FILE in git.changed_paths(base, head):
            return (f"the tree taken in differs from the session's in "
                    f"{', '.join(sorted(differs)) or REPORT_FILE}")
        return None

    def _write_report(self, report: Path, text: str, undo: ExitStack) -> None:
        """Replace the report and arrange to restore it if the take-in record fails."""
        try:
            previous_info = report.stat()
            previous = report.read_bytes()
        except FileNotFoundError:
            previous = None
        files.atomic_write(report, text, mode=0o644)
        if previous is None:
            undo.callback(report.unlink, missing_ok=True)
        else:
            def restore() -> None:
                files.atomic_write(report, previous, mode=stat.S_IMODE(previous_info.st_mode))
                # The driver's hand-in uses mtime to tell whether the job wrote a report.
                os.utime(report, ns=(previous_info.st_atime_ns, previous_info.st_mtime_ns))

            undo.callback(restore)

    def _shut(self, found: Found, given: tuple[str, ...]) -> None:
        """Note that the project's cloud takes no build until a person opens it, since the
        build's session was given `given` connectors, and say why."""
        why = (f"the cloud session of {self.name} {self.stage} was given connectors: "
               f"{', '.join(given)}")
        try:
            build_place.shut(found.repo, why, env=self.env)
        except OSError as exc:
            self.say(f"{why}, and that the cloud takes no build could not be noted: {exc}")
            return
        self.say(f"{why}; the project's cloud takes no build until a person opens it: "
                 f"moxi rounds place {found.repo} --cloud-open --record PTR")

    def take_in_late(self) -> str:
        """Take in a report that came after the send's command ended: the take-in alone,
        refused unless the worktree is still clean at the build's base."""
        self.late = True
        found, state = self.read()
        if found.taken is not None:
            self.say(f"{self.name} {self.stage}: its cloud build is taken in")
            return DONE
        if found.unmet:
            raise Refused(found.unmet)
        standing = self.stand(state, found)
        if standing.state != ANSWERED:
            why = "; ".join(standing.read.why) if standing.read is not None else ""
            raise Refused([Unmet(f"no report is at the tip of {found.branch}"
                                 + (f" ({why})" if why else ""), f"{self.command} "
                                 "--take-in once the session has pushed its report")])
        return self.take_in(found, standing)

    def _clear_claim(self) -> None:
        """Free the build step of this command's own claim, as a mark with no worker by
        anyone but the driver does."""
        from . import steps

        self._record(lambda view: write.Entry(step_workers.EVENT, {
            "step": steps.BUILD, "stage": self.stage,
            "role": step_workers.role_of(view.state.steps, steps.BUILD), "worker": None,
            "queued": False, "brief": None, "brief_sha256": None, "harness": None}))

    def run(self, *, wait: bool = False) -> str:
        """Send the build, or join what is going; with `wait`, read the log and the
        branch again every `POLL_S` until the build ends. The state it ends in."""
        tried = said = False
        while True:
            found, state = self.read()
            if found.taken is not None:
                self.say(f"{self.name} {self.stage}: its cloud build is taken in")
                return DONE
            if found.unmet:
                raise self.refuse(found, found.unmet)
            standing = self.stand(state, found)
            if standing.state == UNSENT:
                if tried:
                    raise TryAgain("no session was started, and another process may be "
                                   "sending the build", f"{self.command} tries again")
                tried = True
                self._try(found, standing)
                continue
            if standing.state == DONE:
                self.say(f"{self.name} {self.stage}: its cloud build is taken in")
                return DONE
            if standing.state == ANSWERED:
                self.claim(found, state, standing.session)
                return self.answered(found, state, standing)
            if standing.state == cloud_check.UNUSABLE:
                raise self.end(found, f"its branch holds something else: "
                                      f"{'; '.join(standing.read.why)}")
            if standing.state == DEAD:
                raise self.end(found, f"its cloud session gave no report in "
                                      f"{float(found.table['wait_s']):g} s")
            self.claim(found, state, standing.session)
            if not said:
                self.say(f"{self.name} {self.stage}: sent to a cloud session"
                         + (f" ({standing.session})" if standing.session else "")
                         + f", which pushes {found.branch}")
                said = True
            if not wait:
                return RUNNING
            self._pause()


_CONNECTORS = re.compile(r"(?:[-*+]\s+)?(?:\*\*|__)?connectors(?:\*\*|__)?\s*:"
                         r"(?:\*\*|__)?\s*(?P<v>.*)\Z", re.IGNORECASE)


def connectors_of(text: str) -> tuple[str, ...] | None:
    """The connectors a report says its session was given, by its first `connectors:`
    line (under a list mark or in bold too): empty for `none`, None where the report
    has no such line. Only the line's words are read."""
    for line in text.splitlines():
        found = _CONNECTORS.match(line.strip())
        if found is None:
            continue
        value = found["v"].strip().strip("`").rstrip(".").strip()
        if value.lower() in ("", "none"):
            return ()
        return tuple(one.strip().strip("`") for one in value.split(",") if one.strip())
    return None


def _first_said(answer) -> str:
    said = (answer.err or b"").decode(errors="replace") + "\n" + (
        answer.out or b"").decode(errors="replace")
    return next((line.strip() for line in said.splitlines() if line.strip()),
                f"exit {answer.code}")


def take_in(target: str, stage: str, *, by: str, settings=None, env=None,
            say: Callable[[str], None] | None = None) -> str:
    """Take in the report of the build of `stage` of the round `target` that came after
    its send's command ended (`Sender.take_in_late`), and return `DONE`."""
    return Sender(target, stage, by=by, settings=settings, env=env, say=say).take_in_late()


def send(target: str, stage: str, *, by: str, wait: bool = False, settings=None, env=None,
         say: Callable[[str], None] | None = None) -> str:
    """Send the build of `stage` of the round `target` to a cloud session, as the module's
    docstring says, and with `wait` wait for it to end; return the state it ends in.
    Raises `GateFailed` (exit 3), `NotPlaced` (exit 3), `BuildFailed` (exit 1) and
    `TryAgain` (exit 75)."""
    from . import queue_count

    sender = Sender(target, stage, by=by, settings=settings, env=env, say=say)
    if wait:
        sender.count = queue_count.found(env, wait=True, say=say)
    return sender.run(wait=wait)


__all__ = [
    # keep-sorted start
    "BuildFailed",
    "FIRE_CHARS_MAX",
    "Found",
    "GateFailed",
    "LOCKS_DIR",
    "NotPlaced",
    "POLL_S",
    "Proof",
    "REPORT_FILE",
    "SENDING",
    "SENT",
    "Sender",
    "TAKEN_IN",
    "TryAgain",
    "brief_path",
    "connectors_of",
    "fire_text",
    "kind",
    "look",
    "own_claim",
    "prove",
    "read_branch",
    "request_lock",
    "result_of",
    "send",
    "sent_placing",
    "take_in",
    # keep-sorted end
]
