"""Sending a queue project's check to a cloud session (`cloud_check.start` set): one
waiting `moxi rounds check` pushes the tip's code, starts the project's cloud task on it,
waits for the result and records it. `cloud_check` holds the request, the read of a
result and its judgment.

**What is on record.** A send is written before it can matter: `check.sending`
(`SENDING`) before the push, and `check.sent` (`SENT`) after the start, with its
`outcome`: `started`, `unclear` (a session may have started) or `refused` (none did).
Both name their request by its `branch`. One request starts at most one session, so a
send that started one, or may have, is never made again for that request.

**A request's state** (`standing`) is read from the round's log, then from its branch, the
first of these that fits:

- `done`: its result is on record;
- `answered`: the branch holds a usable result, whoever pushed it and however late;
- `unusable`: the branch holds something that is neither the tip's code nor a usable
  result;
- `running`: a session may be going. A send started one or may have; or the newest send has
  no outcome and the branch is there; or the branch is there at a commit no send of this
  request pushed, so someone else sent it. And less than `cloud_check.wait_s` has passed
  since that send, or since the request where someone else sent it;
- `dead`: the same, with `wait_s` passed;
- `unsent`: anything else. Nothing was sent, the newest send was refused, or it has no
  outcome and no branch, where nothing was started, since the push comes first.

**A try** (`send_once`), with the request's lock held (`request_lock`):

1. The state is read again. A request that is no longer the newest at the tip, or is
   anything but `unsent`, is left alone.
2. The commit to push has the tip's tree and the tip as its one parent, and a message no CI
   runs on; a request sent before keeps the commit of its first send.
3. The session is counted (`Sessions`), and `check.sending` appended.
4. The commit is pushed to the request's branch, never forced, with `cloud_check.push_env`
   set for that push alone. A branch already there at that commit is not pushed again.
   After a push git ended with a failure the remote says what it holds: that commit, so
   the push arrived; another commit, so someone else sent it and nothing is started; or no
   branch, so the push is made once more, and its second failure is a refusal by git or a
   hook. A push cut at `checking.PUSH_TIMEOUT_S`, or a remote that gives no answer, is
   worth trying again.
5. The cloud module starts the task `cloud_check.start` names, with the round, the stage,
   the tip, the base and the branch as its text, and `judge` reads its answer.
6. `check.sent` is appended with the outcome, and a refused session is counted no more.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from moxi import files, modules, proc
from moxi.config import ConfigError

from . import builds, check_line, checking, cloud_check, folders, gitreads, paths, write
from . import settings as own
from . import state as states
from .errors import Locked, Refused, Unmet
from .gitreads import Git

#: The record of a send about to be made, and of what became of it.
SENDING = "check.sending"
SENT = "check.sent"
#: What became of a send: a session started, one may have, or none did.
STARTED = "started"
UNCLEAR = "unclear"
REFUSED = "refused"
#: The states of a request.
NONE = "none"
DONE = "done"
ANSWERED = "answered"
RUNNING = "running"
DEAD = "dead"
UNSENT = "unsent"
#: The cloud interface whose fire says what kind of answer it got.
CLOUD_INTERFACE = 3
#: The folder, in rounds' folder of lock files, of each project's locks for its sends; and
#: the folder, in rounds' state folder, of each project's count of its sessions.
LOCKS_DIR = "cloud-sends"
SESSIONS_DIR = "cloud-sessions"
#: How long a try waits for the request's lock, in seconds.
REQUEST_LOCK_S = 5.0
#: How often what became of a send is written again while the round's lock is held.
SENT_TRIES = 10
#: The HTTP statuses that say to try again later.
LATER = (429, 503)
#: The most characters of git's words, or of a start's, a record keeps.
SAID_CHARS = 300
#: The clocks a check reads; a test that fakes them patches these.
_monotonic = time.monotonic
_now = time.time


# -- a request's state ---------------------------------------------------------------------

@dataclass(frozen=True)
class Standing:
    """Where a request stands: its `state`, the `request`, what `ended` it (`done`), what
    its branch held (`read`, None when it wasn't read), its newest send (`sending`) and the
    record of what became of it (`sent`), and for `running` and `dead` the record its time
    counts from (`since`) and how long that was ago (`passed_s`)."""

    state: str
    request: Mapping | None = None
    ended: Mapping | None = None
    read: cloud_check.Read | None = None
    sending: Mapping | None = None
    sent: Mapping | None = None
    since: Mapping | None = None
    passed_s: float = 0.0

    @property
    def session(self) -> str | None:
        """The link of the session its newest send started, or None."""
        link = None if self.sent is None else self.sent.get("session")
        return link if isinstance(link, str) and link else None


class Clock:
    """How long ago a record was made, for one process: by the wall clock when the record
    is first asked about, a time ahead of now counting as now, and on the monotonic clock
    from there, so a clock set while the process waits changes nothing."""

    def __init__(self) -> None:
        self._seen: dict[int, tuple[float, float]] = {}

    def passed_s(self, event: Mapping) -> float:
        """The seconds since `event`, a record of the round's log."""
        n = event["n"]
        if n not in self._seen:
            at_s = check_line.seconds(event.get("at"))
            passed_s = 0.0 if at_s is None else max(0.0, _now() - at_s)
            self._seen[n] = (passed_s, _monotonic())
        passed_s, joined_s = self._seen[n]
        return passed_s + (_monotonic() - joined_s)


def sends(state: states.State, stage: str, request: Mapping) -> list[tuple[dict, dict | None]]:
    """Every send of `request` on record, oldest first: each `check.sending` with the
    `check.sent` that says what became of it, None while nothing does."""
    build = builds.current(state, stage)
    if build is None:
        return []
    found: list[tuple[dict, dict | None]] = []
    for event in state.history:
        if (event["n"] <= max(build.n, request["n"]) or event.get("stage") != stage
                or event.get("branch") != request.get("branch")):
            continue
        if event["type"] == SENDING:
            found.append((event, None))
        elif event["type"] == SENT and found and found[-1][1] is None:
            found[-1] = (found[-1][0], event)
    return found


def refused_since(state: states.State, stage: str, request: Mapping) -> dict | None:
    """The first of the refusals in a row that the sends of `request` end with, or None
    when its newest send was not refused."""
    first = None
    for _sending, sent in reversed(sends(state, stage, request)):
        if sent is None or sent.get("outcome") != REFUSED:
            break
        first = sent
    return first


def standing(state: states.State, stage: str, request: Mapping | None,
             read: cloud_check.Read | None, *, wait_s: float,
             passed_s: Callable[[Mapping], float]) -> Standing:
    """The state of `request` by the log folded in `state` and what its branch held
    (`read`), as the module's docstring says; `passed_s` gives the seconds since a record
    and `wait_s` is how long a session is waited for. With no request it is `none`. A
    request that is done needs no `read`."""
    if request is None:
        return Standing(NONE)
    ended = cloud_check.result_of(state, stage, request)
    made = sends(state, stage, request)
    sending, sent = made[-1] if made else (None, None)
    base = {"request": request, "read": read, "sending": sending, "sent": sent}
    if ended is not None:
        return Standing(DONE, ended=ended, **base)
    if read is None:
        raise ValueError("a request with no result on record needs its branch read")
    if read.state == cloud_check.RESULT:
        return Standing(ANSWERED, **base)
    if read.state == cloud_check.UNUSABLE:
        return Standing(cloud_check.UNUSABLE, **base)
    # A send that started a session, or may have, whatever came after it on record.
    going = [one for one, end in made if end is not None and end.get("outcome") != REFUSED]
    if going:
        since = going[-1]
    elif read.head is None:
        return Standing(UNSENT, **base)
    elif read.head not in {one.get("push_commit") for one, _end in made}:
        since = request
    elif sent is not None:
        return Standing(UNSENT, **base)
    else:
        since = sending
    passed = passed_s(since)
    return Standing(RUNNING if passed < wait_s else DEAD, since=since, passed_s=passed,
                    **base)


# -- the count of sessions -------------------------------------------------------------------

def sessions_file(repo: str, env=None) -> Path:
    """The file that counts the cloud sessions this machine started for the project
    `repo`: `STATE/rounds/cloud-sessions/<project>.json`."""
    return paths.state_dir(env) / SESSIONS_DIR / f"{repo}.json"


class Sessions:
    """The cloud sessions of the project `repo` this machine has going, one row for each
    branch: when it was counted and when its wait ends, in seconds since the epoch. A row
    past that time counts for nothing. A file that can't be read counts none: it is only
    the bound, and nothing else is decided by it."""

    def __init__(self, repo: str, env=None) -> None:
        self.file = sessions_file(repo, env)

    @staticmethod
    def _rows(raw: bytes | None) -> dict[str, float]:
        try:
            rows = json.loads(raw or b"{}")
        except ValueError:
            return {}
        now_s = _now()
        return {branch: float(until_s) for branch, until_s in
                (rows.items() if isinstance(rows, dict) else ())
                if isinstance(until_s, int | float) and until_s > now_s}

    def others(self, branch: str) -> int:
        """How many sessions are going, that of `branch` left out."""
        try:
            raw = self.file.read_bytes()
        except OSError:
            return 0
        return len(set(self._rows(raw)) - {branch})

    def add(self, branch: str, *, wait_s: float, at_once: int) -> bool:
        """Count the session of `branch` for `wait_s` seconds, unless `at_once` others are
        going; whether it is counted now. A branch has one row at most."""
        added = False

        def change(raw: bytes | None) -> bytes:
            nonlocal added
            rows = self._rows(raw)
            rows.pop(branch, None)
            added = len(rows) < at_once
            if added:
                rows[branch] = _now() + wait_s
            return json.dumps(rows).encode()

        files.update(self.file, change)
        return added

    def remove(self, branch: str) -> None:
        """Count the session of `branch` no more."""
        if not self.file.exists():
            return

        def change(raw: bytes | None) -> bytes:
            rows = self._rows(raw)
            rows.pop(branch, None)
            return json.dumps(rows).encode()

        files.update(self.file, change)


# -- one try ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Answer:
    """What a try ended with: the `outcome` for the record, the `session`'s link, and `why`
    in a line. Of a refusal, `later` says it is worth trying again by itself, after
    `retry_after_s` where the service said so, and `fix` what a person must do where it is
    not; `theirs` that someone else's commit was on the branch."""

    outcome: str
    session: str | None = None
    why: str | None = None
    later: bool = False
    retry_after_s: int | None = None
    fix: str | None = None
    theirs: bool = False


def _line(text: object) -> str:
    """`text` as one line a record can hold: a character UTF-8 can't is written `?`."""
    said = " ".join(str(text or "").encode("utf-8", "replace").decode("utf-8").split())
    return said if len(said) <= SAID_CHARS else said[:SAID_CHARS].rstrip() + "..."


def judge(started) -> Answer:
    """What a start's answer (`moxi_cloud.api.Started`) means. Only one that says no
    session was started is a refusal; whatever isn't known is `unclear`."""
    why = _line(started.refused) or None
    if started.ok and started.session:
        return Answer(STARTED, session=_line(started.session))
    if started.ready is False:
        return Answer(REFUSED, why=why, fix="fix what cloud says")
    if started.sent is False:
        return Answer(REFUSED, why=why, later=True)
    status = started.status
    if status in LATER:
        return Answer(REFUSED, why=why, later=True, retry_after_s=started.retry_after_s)
    if isinstance(status, int) and 300 <= status < 500:
        return Answer(REFUSED, why=why, fix="fix the cloud task, its URL or its token as "
                      "the answer says")
    return Answer(UNCLEAR, why=why or "the service gave no answer that names a session")


def remote_head(cwd: Path, *, remote: str, branch: str) -> str | None:
    """The commit `branch` is at on `remote`, None when it isn't there. Raises
    `cloud_check.ReadFailed` when the remote gives no answer."""
    ref = f"refs/heads/{branch}"
    said = cloud_check._git(["git", "ls-remote", remote, ref], cwd)[1]
    return next((parts[0] for parts in map(str.split, said.splitlines())
                 if len(parts) == 2 and parts[1] == ref), None)


def push(cwd: Path, *, remote: str, commit: str, branch: str,
         push_env: Mapping[str, str]) -> Answer | None:
    """Push `commit` to `branch` on `remote` from the repo at `cwd`, never forced and
    through the repo's hooks, `push_env` set for the push alone. None when the remote's
    branch is at `commit`, else the refusal."""
    argv = ["git", "push", remote, f"{commit}:refs/heads/{branch}"]
    said = ""
    for _n in range(2):
        try:
            done = proc.run(argv, timeout_s=checking.PUSH_TIMEOUT_S,
                            env={**gitreads.git_env(), **push_env}, cwd=cwd, stdin_data="")
        except subprocess.TimeoutExpired:
            return Answer(REFUSED, why=f"{shlex.join(argv)} ran past "
                          f"{checking.PUSH_TIMEOUT_S:g} s", later=True)
        except OSError as exc:
            return Answer(REFUSED, why=_line(f"{shlex.join(argv)} could not run: {exc}"),
                          fix="install git, or put it on PATH")
        if done.returncode == 0:
            return None
        said = _line(done.stderr) or f"exit {done.returncode}"
        try:
            head = remote_head(cwd, remote=remote, branch=branch)
        except cloud_check.ReadFailed as exc:
            return Answer(REFUSED, why=_line(f"the push never reached {remote}: {exc.why}"),
                          later=True)
        if head == commit:
            return None
        if head is not None:
            return Answer(REFUSED, why=f"{branch} is on {remote} at {head[:12]}, which "
                          "someone else pushed", theirs=True)
    return Answer(REFUSED, why=_line(f"git or a hook refused the push: {said}"),
                  fix="fix what git or the hook says (cloud_check.push_env sets a variable "
                      "a hook asks for)")


def request_lock(repo: str, name: str, stage: str, env=None) -> Path:
    """The lock a send of the build's request holds, one file for each build of the project
    `repo`: only its newest request is ever sent."""
    return (paths.locks_dir(env) / LOCKS_DIR / repo / "requests" / name
            / f"{stage.lower()}.lock")


class _Moved(Exception):
    """The request a waiting check was about to send is not there to send any more: a newer
    one is, or it is sent, answered or done."""


class _Full(Exception):
    """As many of the project's sessions are going as it may have at once."""


class Checked:
    """A check of one build in the cloud that sends it: the build's round `name` and
    `stage`, and what its steps share. The tip and merge-base it first reads are the ones
    it checks to its end."""

    def __init__(self, name: str, stage: str, *, by: str, settings, home: folders.Home,
                 slug: str, wait_s: float = write.WAIT_S, at: str | None = None, env=None,
                 say: Callable[[str], None] | None = None) -> None:
        self.name, self.stage, self.by = name, stage, by
        self.settings, self.env, self.at = settings, env, at
        self.lock_wait_s = wait_s
        self.where = write.Where(home.project, home.rounds_dir, slug)
        self.say = say or (lambda _line: None)
        self.command = f"moxi rounds check {name} {stage}"
        self.clock = Clock()
        self.look = None
        self._unread: str | None = None

    # -- what is read ------------------------------------------------------------------

    @property
    def repo(self) -> str:
        """The key of the project the build is in."""
        return self.look.build.repo

    def table(self) -> dict:
        """The project's `cloud_check` as rounds' config file gives it now; as last read
        while the file can't be."""
        file = getattr(self.settings, "file", None)
        if file is not None:
            try:
                self.settings = own.load(path=file)
                self._unread = None
            except ConfigError as exc:
                if str(exc) != self._unread:
                    self.say(f"{exc}; going on with the settings read before")
                self._unread = str(exc)
        return own.cloud_check(self.settings, self.repo)

    def read_build(self, view) -> None:
        """Read the build under the gates every check of it has, and keep it. Raises
        `Refused` with each that does not hold, and when the tip or the merge-base is no
        longer the one this check first read."""
        look = checking.look_build(view, name=self.name, stage=self.stage,
                                   settings=self.settings, again=self.command)
        if look.unmet:
            raise Refused(look.unmet)
        if self.look is not None and (look.tip, look.merge_base) != (
                self.look.tip, self.look.merge_base):
            raise Refused([Unmet(
                f"the build moved from {self.look.tip[:12]} (base "
                f"{self.look.merge_base[:12]}) to {look.tip[:12]} (base "
                f"{look.merge_base[:12]}) while its check was in the cloud, so nothing is "
                "recorded", f"{self.command} --wait checks it as it is now")])
        self.look = look

    def newest(self, state: states.State) -> dict | None:
        """The newest request at this check's tip and merge-base."""
        return cloud_check.asked_at(state, self.stage, tip=self.look.tip,
                                    base=self.look.merge_base)

    def see(self) -> tuple[Standing, states.State]:
        """Where the newest request stands now, and the round's state it was read from:
        the log under the round's lock, then the request's branch with no lock held."""
        view = write.look(self.where, wait_s=self.lock_wait_s, env=self.env)
        self.read_build(view)
        return self.stand(view.state, self.newest(view.state)), view.state

    def stand(self, state: states.State, request: Mapping | None) -> Standing:
        """Where `request` stands by `state` and its branch, read now."""
        table = self.table()
        read = None
        if request is not None and cloud_check.result_of(state, self.stage, request) is None:
            read = cloud_check.read_result(
                self.look.worktree, remote=str(table["remote"]),
                branch=str(request["branch"]), tip=self.look.tip, base=self.look.merge_base)
        return standing(state, self.stage, request, read, wait_s=float(table["wait_s"]),
                        passed_s=self.clock.passed_s)

    def cloud(self):
        """The cloud module's API. Raises `Refused` where it is missing or gives no answer
        a send can be judged by."""
        found = modules.load("cloud", interface=CLOUD_INTERFACE)
        if found.ok:
            return found.api
        raise Refused([Unmet(
            f"cloud_check.start has rounds start the check's session through the cloud "
            f"module, which it can't use here ({found.reason or found.state}), so nothing "
            "was pushed", f"moxi install cloud, or update it, then {self.command} --wait")])

    # -- one try -----------------------------------------------------------------------

    @contextmanager
    def _request_held(self) -> Iterator[None]:
        lock_path = request_lock(self.repo, self.name, self.stage, self.env)
        held = files.lock(lock_path, timeout_s=REQUEST_LOCK_S)
        try:
            held.__enter__()
        except files.LockTimeout as exc:
            raise Locked(lock_path, exc.holder, REQUEST_LOCK_S) from None
        try:
            yield
        finally:
            held.__exit__(None, None, None)

    def _commit(self, state: states.State, request: Mapping) -> str:
        """The commit a send of `request` pushes: that of its first send where the repo
        still has it, else a new one with the tip's tree."""
        git = Git(self.look.worktree)
        tip = self.look.tip
        for sending, _sent in sends(state, self.stage, request):
            commit = str(sending.get("push_commit"))
            if cloud_check._git(["git", "cat-file", "-e", f"{commit}^{{commit}}"],
                                self.look.worktree, ok=(0, 1, 128))[0] == 0:
                return commit
        argv = ["git", "commit-tree", git.tree(tip), "-p", tip, "-m",
                f"cloud check of {tip} {cloud_check.SKIP_CI}"]
        try:
            return cloud_check._git(argv, self.look.worktree)[1].strip()
        except cloud_check.ReadFailed as exc:
            raise Refused([Unmet(f"the commit to push could not be made, so nothing was "
                                 f"pushed: {exc.why}",
                                 f"fix what git says, then {self.command} --wait")]) from None

    def _record_sending(self, request: Mapping, sent_before: int, commit: str) -> dict:
        """Append the `check.sending` of `request` and return it; `_Moved` where it is no
        longer the newest, or a send or a result of it came since."""
        fields = {"stage": self.stage, "commit": self.look.tip,
                  "merge_base": self.look.merge_base, "branch": request["branch"],
                  "push_commit": commit}

        def gate(view):
            self.read_build(view)

        def event(view, _result):
            newest = self.newest(view.state)
            if (newest is None or newest["n"] != request["n"]
                    or cloud_check.result_of(view.state, self.stage, newest) is not None
                    or len(sends(view.state, self.stage, newest)) != sent_before):
                raise _Moved
            return write.Entry(SENDING, fields)

        return write.record(self.where, by=self.by, gates=[gate], event=event,
                            wait_s=self.lock_wait_s, at=self.at, env=self.env).events[0]

    def _record_sent(self, sending: Mapping, answer: Answer) -> None:
        """Append what became of the send `sending`. No gate holds it back, and a round's
        lock that is held is waited for again and again: what was started must be said."""
        fields = {key: sending[key] for key in ("stage", "commit", "merge_base", "branch",
                                                "push_commit")}
        entry = write.Entry(SENT, {**fields, "outcome": answer.outcome,
                                   "session": answer.session, "why": answer.why})
        for n in range(SENT_TRIES):
            try:
                write.record(self.where, by=self.by, event=lambda _view, _result: entry,
                             wait_s=self.lock_wait_s, at=self.at, env=self.env)
                return
            except Locked as exc:
                self.say(f"{exc.reason}; what became of the send is not on record yet"
                         + (f" (session {answer.session})" if answer.session else ""))
                if n + 1 == SENT_TRIES:
                    raise

    def _start(self, api, task: str, branch: str) -> Answer:
        """Start the cloud task `task` on `branch`. Whatever goes wrong here is `unclear`:
        only an answer that says so means that no session was started."""
        text = "\n".join((f"round: {self.name}", f"stage: {self.stage}",
                          f"tip: {self.look.tip}", f"base: {self.look.merge_base}",
                          f"branch: {branch}"))
        try:
            return judge(api.fire(task, text))
        except Exception as exc:
            return Answer(UNCLEAR, why=_line(f"the start failed: {exc}"))

    def send_once(self, request: Mapping) -> Answer:
        """Make one try to send `request`, as the module's docstring says, and return what
        became of it. Raises `_Moved` where it is not there to send, and `_Full` where the
        project has as many sessions going as it may."""
        with self._request_held():
            found, state = self.see()
            if found.state != UNSENT or found.request["n"] != request["n"]:
                raise _Moved
            table = self.table()
            task, remote = str(table["start"]), str(table["remote"])
            if not task:
                raise Refused([Unmet("cloud_check.start names no cloud task any more, so "
                                     "nothing was pushed", "name one, or have the project's "
                                     "own lane run the check")])
            api = self.cloud()
            # A branch that is there is at a commit of this request's own, or it would not
            # read as unsent.
            commit = found.read.head or self._commit(state, request)
            branch = str(request["branch"])
            counted = Sessions(self.repo, self.env)
            if not counted.add(branch, wait_s=float(table["wait_s"]),
                               at_once=int(table["at_once"])):
                raise _Full
            # Until the start is asked for, whatever ends this try leaves nothing going.
            going = False
            try:
                sending = self._record_sending(
                    request, len(sends(state, self.stage, request)), commit)
                answer = (None if found.read.head == commit else
                          push(self.look.worktree, remote=remote, commit=commit,
                               branch=branch, push_env=table["push_env"]))
                if answer is None:
                    going = True
                    answer = self._start(api, task, branch)
                    going = answer.outcome != REFUSED
                self._record_sent(sending, answer)
            finally:
                if not going:
                    counted.remove(branch)
            return answer


__all__ = ["ANSWERED", "Answer", "Checked", "CLOUD_INTERFACE", "Clock", "DEAD", "DONE",
           "NONE", "REFUSED", "RUNNING", "SENDING", "SENT", "STARTED", "Sessions",
           "Standing", "UNCLEAR", "UNSENT", "judge", "push", "refused_since",
           "remote_head", "request_lock", "sends", "sessions_file", "standing"]
