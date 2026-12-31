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
and `SENT` and run again never fires a second time: a pushed branch with no outcome on
record reads as a session that may be going.

No lock of the round is held while the network is used.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from contextlib import contextmanager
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
#: The most characters the text of a fire may hold.
FIRE_CHARS_MAX = 65_536
#: The file a cloud session writes last, alone in the tip commit of its branch.
REPORT_FILE = "CLOUD-REPORT.md"
#: The folder, in rounds' folder of lock files, of the builds' request locks.
LOCKS_DIR = "cloud-builds"
#: How long a try waits for the build's request lock, in seconds.
REQUEST_LOCK_S = cloud_send.REQUEST_LOCK_S
#: How often a waiting send reads the log and the branch again, in seconds.
POLL_S = 90.0
#: The sleep a waiting send waits with; a test that fakes it patches this.
_sleep = time.sleep
#: The place a timed row is counted with: the build took its place when it was placed,
#: so the send gives its row an end and is never refused for want of a place.
_HELD = 1 << 30


def result_of(state: states.State, stage: str, request: Mapping) -> dict | None:
    """What ended the cloud placing `request` of `stage`; None while it is open."""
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
    it with no report at its tip; `RESULT` where its tip is one commit that changes
    `REPORT_FILE` alone and that file holds a hand-in block (`hand_in.parse`), `data`
    giving the report's text; `UNUSABLE` where the branch does not sit on `start`. With
    `start` None only the head is read. Raises `cloud_check.ReadFailed` when git can't
    read the remote."""
    from . import hand_in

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
        if len(parents) == 1 and git.changed_paths(parents[0], head) == {REPORT_FILE}:
            text = git.text_at(head, REPORT_FILE) or ""
            if hand_in.parse(text) is not None:
                return cloud_check.Read(cloud_check.RESULT, head, (), {"report": text})
    except GitError as exc:
        raise cloud_check.ReadFailed(list(exc.argv), exc.reason) from None
    return cloud_check.Read(cloud_check.PENDING, head, (
        f"{branch} is at {head[:12]}, with no report at its tip yet",))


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
    check's `remote`, and the gates that do not hold (`unmet`)."""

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


def look(state: states.State, *, name: str, stage_id: str, settings, round_dir: Path
         ) -> Found:
    """Read the build of `stage_id` of the round `name` folded in `state` under the
    send's gates; each that does not hold is in `unmet`. Raises `NotPlaced` for a build
    with no cloud placing standing."""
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
    placing = build_place.placed_of(state, stage_id)
    if placing is None or placing.get("place") != build_place.CLOUD:
        where = ("has no placing" if placing is None
                 else f"is placed here: {placing.get('why')}")
        raise NotPlaced([Unmet(
            f"{stage_id} of {name} {where}, so it is not sent to a cloud session",
            f"place it in the cloud with its build step not marked for the queue: moxi "
            f"rounds place {name} {stage_id} --cloud --record PTR, then mark it --queued "
            "--brief F")])
    found.placing = placing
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
                    settings=self.settings, round_dir=self.round_dir), view.state

    def start_of(self, state: states.State, found: Found) -> str | None:
        """The start commit of the newest send of the placing on record, None for none."""
        made = cloud_place.sends(state, self.stage, found.placing, kind=self.kind)
        return str(made[-1][0].get("push_commit")) if made else None

    def stand(self, state: states.State, found: Found) -> cloud_place.Standing:
        """Where the placing stands by `state` and its branch, read now."""
        read = None
        if self.kind.result_of(state, self.stage, found.placing) is None:
            try:
                read = read_branch(found.worktree, remote=found.remote, branch=found.branch,
                                   start=self.start_of(state, found))
            except cloud_check.ReadFailed as exc:
                raise TryAgain(f"{found.remote} can't be read: {exc.why}",
                               f"{self.command} tries again") from None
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
        """A report is at the tip of the build's branch."""
        self.say(f"{self.name} {self.stage}: a report is at the tip of {found.branch}")
        return ANSWERED

    def run(self, *, wait: bool = False) -> str:
        """Send the build, or join what is going; with `wait`, read the log and the
        branch again every `POLL_S` until the build ends. The state it ends in."""
        tried = said = False
        while True:
            found, state = self.read()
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
    "REPORT_FILE",
    "SENDING",
    "SENT",
    "Sender",
    "TryAgain",
    "brief_path",
    "fire_text",
    "kind",
    "look",
    "own_claim",
    "read_branch",
    "request_lock",
    "result_of",
    "send",
    # keep-sorted end
]
