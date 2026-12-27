"""Sending a check to a lane: the near side of a lane's session.

A lane is a machine of the machines record a check can be sent to, as rounds' settings
give it (`settings.lane`: the record's `machine`, its `host`, `moxi` and
`connect_timeout_s`, and the lane's `shared_lock`). `send` opens one ssh session to
`<moxi> rounds serve` there (`serving`, the far side) and holds its stdin as the far run's
lifeline; every part of the exchange is a frame (`frames`). In order:

1. **The session** (`session_argv`): machines builds it (`api.ssh_argv`), as it builds
   every session to a machine: the machine's `ssh` words as given, then `-T`,
   `BatchMode=yes`, `ConnectTimeout` from `connect_timeout_s`, and `ControlMaster=no`
   with `ControlPath=none`, so the session opens its own connection and every option
   acts on it; rounds adds `ServerAliveInterval=15` and `ServerAliveCountMax=4` after
   them; then the host and the one far word, `<moxi> rounds serve`. No word of the
   request goes on ssh's command line. It starts through `moxi.proc.spawn` with the
   stdin lifeline.
2. **The request** (`request_of`), which names what the run is (its pick, the pick's
   folder and its test workers) and no figure of this machine's, so the far side admits
   it by its own; then the far lock's answer: its waiting lines go to
   `say`, each led by `lane <name>:`; `frames.BUSY` raises `Busy`; a refusal, or the
   session's end before an answer, raises `Unreachable`, telling a far side that could
   not be reached, a `serve` that is missing and one that failed to start apart, with
   the last lines ssh wrote to stderr. Why ssh itself could not start or reach the
   machine is machines' to read (`api.unreached`), its fix naming the `moxi machines`
   command that changes the record; what fails in `serve` there is rounds' own. Asked not to wait, the answer must come within
   `connect_timeout_s` plus `ANSWER_WAIT_S`, else the lane is `Unreachable`.
3. **The send**, once the far side holds the place the run will use: the far side's
   refs, then the bundle of the build's branch and the target's head less what the far
   side holds (`bundle_of`, empty when it lacks nothing), then each brought private file
   the worktree holds now (its path, its `sha256` as read here, its bytes), then
   `frames.FILES_END`. stdin then stays open, unused.
4. **The run**: `frames.NOT_READY` (a brought file, a preflight line or the far tree
   failed) raises `NotReady`; `frames.STARTED`, which says the preflight lines passed
   (kept for the doctor, `preflight_passes`), then the command's output, kept in
   memory and written whole to the output file (`files.atomic_write`) every
   `LOG_EVERY_S` while output not yet written waits, whether more arrives or not, at
   each waiting line and at the end, so the file trails the output received by up to
   that long; then the result.

**How it ends.** After the result, stdin is closed and ssh is waited for. An interrupt
(`KeyboardInterrupt`) closes stdin, which ends the far run by the far side's own end,
waits for ssh up to `checking.GRACE_S` plus `END_WAIT_S`, then asks it to end (SIGTERM),
so it closes its connection and the far side's session goes at once, and kills it only
when it is still there after machines' `SSH_END_GRACE_S` (`_end_grace_s`); a second
interrupt asks it to end the same way at once, and is raised. Once the far side has answered with a place, a session that
ends with no result raises `Lost`, and so does one with no result by the time limit plus
`checking.GRACE_S` plus `BACKSTOP_S` after the command started: the run may have started
there, so it is never sent anywhere else. `Busy`, `Unreachable` and `NotReady` mean
nothing ran.

**The doctor's probe** (`probe`): the same session with the far word `<moxi> rounds
serve --probe`; the request names each project's preflight lines for the lane, then a
payload of every byte value, then stdin closes. The far side answers what it read and
what it has (`serving.probe`); nothing is taken or kept there. A probe still open when
this process exits is ended with it (`_Probes`).

Automatic selection uses `PollSession`, request version 2. It sends the request once,
then one `TRY` at a time. A `BUSY` answer keeps no far ticket or lock; a later `TRY`
reads admission again. Only `PLACED` proceeds to refs and a bundle. Ordinary sends and
probes stay on version 1.
"""

from __future__ import annotations

import atexit
import collections
import hashlib
import json
import queue
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from moxi import files, proc

from . import check_line, checking, frames, preflight_passes, serving, write
from .errors import RoundsError
from .gitreads import Git

#: How long, beyond `connect_timeout_s`, a session asked not to wait may take to give
#: the far lock's answer, in seconds: the far Moxi's start and its lock's read.
ANSWER_WAIT_S = 60.0
#: How often the output file is written again while output arrives, in seconds.
LOG_EVERY_S = 2.0
#: How long past the time limit and `checking.GRACE_S` a started run may go with no
#: result before the session is ended, in seconds.
BACKSTOP_S = 60.0
#: How long past `checking.GRACE_S` an interrupted session's ssh is waited for, in
#: seconds, before it is asked to end.
END_WAIT_S = 15.0
#: How long ssh, asked to end, may take to end by itself before it is killed, in seconds,
#: where the machines at hand names no figure: one that offers no `GRACE_INTERFACE`.
END_GRACE_S = 3.0
#: The machines interface that names `SSH_END_GRACE_S`. rounds still loads machines at
#: `settings.MACHINES_INTERFACE`, so an older machines keeps its lanes.
GRACE_INTERFACE = 2
#: How long an unreachable session gets to report the status it reaches after its input
#: closes, even where its caller was polling and asked for no prior wait; and, once ssh
#: has exited, how long its stderr gets to be read to its end.
_EXIT_WAIT_S = 1.0
#: How many of the last lines ssh wrote to stderr a refusal gives.
STDERR_LINES = 20
#: How long the bundle may take to make, in seconds.
BUNDLE_TIMEOUT_S = 600.0
#: The exit code of an ssh client that could not reach its host.
SSH_FAILED = 255
#: The exit code of a far shell that found no such command.
NOT_FOUND = 127
#: The doctor's probe payload: every byte value once.
PROBE_PAYLOAD = bytes(range(256))


class LaneError(RoundsError):
    """A lane's run that did not give a result: `reason` and `fix`, and the `lane`'s
    name."""

    def __init__(self, lane: str, reason: str, fix: str | None = None):
        super().__init__(reason, fix)
        self.lane = lane


class Unreachable(LaneError):
    """The lane could not be asked: ssh, the host or its `serve` failed before the far
    lock answered. Nothing ran."""


class Busy(LaneError):
    """The far lock, or the lane's shared lock, could not be taken now, and the run
    asked not to wait. Nothing was sent."""


class NotReady(LaneError):
    """The far side held a place but could not start the run: a brought file, a
    preflight line or its tree failed. Nothing ran."""


class Lost(LaneError):
    """The session ended with no result after the far side held a place: the run may
    have started there. `cut` is the reason in the record of a project that names its
    check places, which keeps such a run."""

    def __init__(self, lane: str, reason: str, fix: str | None = None, *,
                 cut: str | None = None):
        super().__init__(lane, reason, fix)
        self.cut = reason if cut is None else cut


@dataclass(frozen=True)
class LaneRan:
    """A lane's run as the far side gave its result: the `exit_code` (None when ended at
    its time limit), the `duration_s`, the far machine's name (`host`), the place of its
    check lock it held (`check_lock`) and the `output` file written here."""

    exit_code: int | None
    duration_s: float
    host: str
    check_lock: int | None
    output: Path
    cap_mib: int | None = None
    cap_end: str | None = None


#: The ssh options a lane's session adds to machines' own: a session that stops
#: answering mid-run ends within a minute.
SESSION_OPTIONS = ("ServerAliveInterval=15", "ServerAliveCountMax=4")


def session_argv(lane: Mapping) -> list[str]:
    """The words that open a lane's session: machines' words for a session to the lane's
    `machine` (`api.ssh_argv`), with `SESSION_OPTIONS`, running the one far word `<moxi>
    rounds serve`."""
    return _machines().ssh_argv(lane["machine"], f"{lane['moxi']} rounds serve",
                                options=SESSION_OPTIONS)


def _machines():
    """machines' API: a lane exists only while machines is installed
    (`settings.lane`)."""
    from . import settings

    api = settings.machines_api()
    if api is None:
        raise RoundsError("machines isn't installed, so no lane is used",
                          "moxi install machines")
    return api


def _end_grace_s() -> float:
    """How long ssh, asked to end, may take to end by itself before it is killed, in
    seconds: machines' `SSH_END_GRACE_S` where the machines at hand offers
    `GRACE_INTERFACE`, else `END_GRACE_S`."""
    from moxi import modules

    from . import settings

    found = modules.load(settings.MACHINES, interface=settings.MACHINES_INTERFACE)
    if found.ok and found.api is not None and GRACE_INTERFACE in found.interfaces:
        return float(found.api.SSH_END_GRACE_S)
    return END_GRACE_S


def request_of(*, name: str, stage: str, step: str, repo: str, branch: str, tip: str,
               into: str, into_head: str | None, argv: Sequence[str], timeout_s: float,
               memory_mib: int | None, preflight: Iterable[str], wait: bool,
               shared_lock: str | None, poll: bool = False,
               pick: Sequence[str] | None = None, pick_dir: str | None = None,
               workers: int | None = None) -> dict:
    """The request a near side sends, for the build `stage` of the round `name`. What
    the run is goes with it, each None when it has none: the packages its `pick` names,
    the folder template that places each in the run's root (`pick_dir`, sent as
    `pick_folder`), and the test
    `workers` it uses. The far side admits it by its own machine's figures."""
    return {"version": frames.POLL_VERSION if poll else frames.VERSION,
            **({"poll": True} if poll else {}),
            write.ROUND: name, "stage": stage, "step": step,
            "repo": repo, "branch": branch, "tip": tip, "into": into,
            "into_head": into_head, "argv": [str(word) for word in argv],
            "timeout_s": timeout_s, "memory_mib": memory_mib,
            "preflight": [str(line) for line in preflight], "wait": wait,
            "from_host": serving.host_name(), "shared_lock": shared_lock,
            "pick": None if pick is None else [str(one) for one in pick],
            "pick_folder": None if pick is None else pick_dir,
            "workers": workers}


def bundle_of(worktree: Path, branch: str, into: str | None, held: Iterable[str]) -> bytes:
    """A git bundle of the branch `branch` and, when given and another, the target's
    branch `into`, less every commit of `held` this repository has; `b""` when the far
    side lacks nothing. Raises `RoundsError` with git's words when it fails."""
    refs = [f"refs/heads/{branch}"]
    if into is not None and into != branch:
        refs.append(f"refs/heads/{into}")
    git = Git(worktree)
    wanted = [*refs, *[f"^{one}" for one in git.present(list(held))]]
    answer = git.answer("bundle", "create", "--quiet", "-", *wanted,
                        timeout_s=BUNDLE_TIMEOUT_S)
    if answer.ok:
        return answer.out
    if answer.answered:
        # git makes no bundle that holds nothing, and says so only in words.
        lacks = git.answer("rev-list", "-n", "1", *wanted, "--")
        if lacks.ok and not lacks.out.strip():
            return b""
    said = (answer.err.decode("utf-8", "replace").strip() if answer.answered else "") \
        or answer.said
    raise RoundsError(f"the bundle for the lane could not be made: {said}")


def brought_files(worktree: Path, brought: object) -> list[tuple[dict, bytes]]:
    """Each brought private file the worktree holds now, as a regular file: its path
    and `sha256` as read here, and its bytes. One it no longer holds is left out."""
    found = []
    for entry in brought if isinstance(brought, list) else ():
        if not isinstance(entry, Mapping) or not isinstance(entry.get("path"), str) \
                or not entry["path"]:
            continue
        path = worktree / entry["path"]
        if not path.is_file() or path.is_symlink():
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        found.append(({"path": entry["path"], "sha256": hashlib.sha256(data).hexdigest()},
                      data))
    return found


# -- the session -------------------------------------------------------------------------

class _Late(Exception):
    """No frame came by the deadline."""


class _Session:
    """ssh, started with its stdin as the lifeline: frames read by one thread into a
    queue, the last lines of its stderr kept by another."""

    def __init__(self, argv: list[str]):
        self.popen = proc.spawn(argv, lifeline="stdin", stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        self.frames: queue.Queue = queue.Queue()
        self.err: collections.deque = collections.deque(maxlen=STDERR_LINES)
        self.writer = frames.Writer(self._write)
        self.threads = [threading.Thread(target=self._read_out, daemon=True,
                                         name="rounds-lane-out"),
                        threading.Thread(target=self._read_err, daemon=True,
                                         name="rounds-lane-err")]
        for thread in self.threads:
            thread.start()

    def _write(self, data: bytes) -> None:
        self.popen.stdin.write(data)
        self.popen.stdin.flush()

    def _read_out(self) -> None:
        reader = frames.Reader(self.popen.stdout.read)
        try:
            while True:
                found = reader.frame()
                self.frames.put(found)
                if found is None:
                    return
        except (frames.FrameError, OSError, ValueError) as exc:
            self.frames.put(exc)

    def _read_err(self) -> None:
        for line in iter(self.popen.stderr.readline, b""):
            self.err.append(line.decode(errors="replace").rstrip())

    def next(self, deadline: float | None,
             tick: Callable[[], float | None] | None = None):
        """The next frame, `(kind, payload)`; None at the session's end. Raises `_Late`
        when none came by `deadline` (a `time.monotonic` time), and `frames.FrameError`
        for a frame that can't be read. While it waits, `tick` is called (`_Log.tick`):
        it does what is due and gives the `time.monotonic` time it is next due, or None,
        and the wait wakes for it then."""
        while True:
            wait_s = 0.5 if deadline is None else min(0.5, deadline - time.monotonic())
            if wait_s <= 0:
                raise _Late()
            due = tick() if tick is not None else None
            if due is not None:
                wait_s = max(0.0, min(wait_s, due - time.monotonic()))
            try:
                found = self.frames.get(timeout=wait_s)
            except queue.Empty:
                continue
            if isinstance(found, Exception):
                raise frames.FrameError(str(found))
            return found

    def send(self, kind: str, payload: bytes = b"") -> bool:
        """Write a frame; False when the session's stdin is gone."""
        try:
            self.writer.send(kind, payload)
        except (OSError, ValueError):
            return False
        return True

    def close_stdin(self) -> None:
        try:
            self.popen.stdin.close()
        except (OSError, ValueError):
            pass

    def end(self, wait_s: float) -> int | None:
        """Close stdin and wait up to `wait_s` for ssh to end, then stop it (`_stop`);
        its exit code. A second interrupt during the wait stops it the same way at once
        and is raised."""
        self.close_stdin()
        try:
            self.popen.wait(timeout=wait_s)
        except subprocess.TimeoutExpired:
            self._stop()
        except KeyboardInterrupt:
            self._stop()
            raise
        code = self.popen.wait()
        for thread in self.threads:
            thread.join(timeout=5)
        return code

    def _stop(self) -> None:
        """Ask ssh to end (`terminate`, SIGTERM), so it tells the far side it is leaving
        and the session there goes at once, and kill it only when it is still there after
        `_end_grace_s`. An interrupt during that wait kills it at once and is raised. On
        Windows the two are the same call."""
        self.popen.terminate()
        try:
            self.popen.wait(timeout=_end_grace_s())
        except subprocess.TimeoutExpired:
            self.popen.kill()
        except KeyboardInterrupt:
            self.popen.kill()
            self.popen.wait()
            raise
        self.popen.wait()

    def close_now(self) -> None:
        """Close the lifeline without waiting for ssh or its readers (`wait_ended`)."""
        self.close_stdin()
        ending = threading.Thread(target=self.end, args=(END_WAIT_S,), daemon=True,
                                  name="rounds-lane-end")
        ending.start()
        _ending[:] = [*(one for one in _ending if one.is_alive()), ending]

    def left_output(self) -> bytes:
        """The output frames read but not taken yet, as one piece."""
        found = bytearray()
        while True:
            try:
                one = self.frames.get_nowait()
            except queue.Empty:
                return bytes(found)
            if isinstance(one, tuple) and one[0] == frames.OUT:
                found += one[1]

    def stderr_words(self, wait_s: float = 0.0) -> str:
        """The last lines ssh wrote to stderr, as one line. Waits up to `wait_s` for the
        thread reading it to reach its end; with 0, gives what is read so far."""
        self.threads[1].join(timeout=wait_s)
        return " | ".join(line for line in self.err if line.strip())


#: The threads that end the sessions closed without waiting (`_Session.close_now`).
_ending: list[threading.Thread] = []


def wait_ended() -> None:
    """Wait until each session closed without waiting has ended, its ssh killed once it had
    `END_WAIT_S` for that. A process about to start itself again asks, so that no session
    of its own stands in a lane's line beside the fresh one's."""
    while _ending:
        _ending.pop().join()


class _Log:
    """The output received, kept in memory and written whole to `path` when `write` is
    called, and by `tick` once output not yet written has waited `LOG_EVERY_S` since
    the last write, so the file trails the output received by up to that long, quiet
    stretches included."""

    def __init__(self, path: Path):
        self.path = path
        self.data = bytearray()
        self.written_at = time.monotonic()
        self.written_len = 0
        self.active = False

    def activate(self) -> None:
        """Allocate the file after final admission and bundle construction."""
        if not self.active:
            self.active = True
            self.write()

    def add(self, chunk: bytes) -> None:
        self.data += chunk
        self.tick()

    def tick(self) -> float | None:
        """Write the file when output waits and `LOG_EVERY_S` has passed since the last
        write; the `time.monotonic` time it is next due, or None when nothing waits."""
        if not self.active or len(self.data) == self.written_len:
            return None
        due = self.written_at + LOG_EVERY_S
        if time.monotonic() < due:
            return due
        self.write()
        return None

    def write(self) -> None:
        if not self.active:
            return
        files.atomic_write(self.path, bytes(self.data))
        self.written_at = time.monotonic()
        self.written_len = len(self.data)


def _message(payload: bytes) -> dict:
    found = frames.as_json(payload)
    return found if isinstance(found, dict) else {}


def send(lane_name: str, lane: Mapping, request: Mapping, *, worktree: Path,
         output: Path, brought: object = (),
         say: Callable[[str], None] | None = None,
         on_poll: Callable[[], None] | None = None,
         on_place: Callable[[], None] | None = None) -> LaneRan:
    """Run `request` on the lane `lane_name`, as rounds' settings give it
    (`settings.lane`), by the steps above: send the build's
    commits from `worktree` and its brought private files (`brought`, the commission's
    entries), write the command's output to `output`, and give the result. `on_poll` is
    called while the far side's locks are waited for, at least every half second, and
    `on_place` once they are had, before the build is sent; what either raises ends the
    session, with nothing run. Raises
    `Busy`, `Unreachable` or `NotReady` when nothing ran, `Lost` when the run may have
    started and no result came, and `RoundsError` when the far side could not start the
    command."""
    say = say or (lambda _line: None)
    host = str(lane["host"])
    try:
        session = _Session(session_argv(lane))
    except OSError as exc:
        raise _no_client(lane_name, lane, exc) from None
    log = _Log(output)
    ended = False
    try:
        found = _Exchange(session, lane_name, lane, request, log, say, on_poll=on_poll,
                          on_place=on_place).run(worktree=worktree, brought=brought)
        session.end(checking.GRACE_S + END_WAIT_S)
        ended = True
        return LaneRan(exit_code=found.get("exit_code"),
                       duration_s=float(found.get("duration_s") or 0.0),
                       host=str(found.get("host") or host),
                       check_lock=found.get("check_lock"), output=output,
                       cap_mib=found.get("cap_mib"), cap_end=found.get("cap_end"))
    finally:
        try:
            if not ended:
                session.end(checking.GRACE_S + END_WAIT_S)
        finally:
            # Output read before the session ended but not taken (an interrupt) is kept.
            log.data += session.left_output()
            log.write()


def _no_client(lane_name: str, lane: Mapping, exc: OSError) -> Unreachable:
    found = _machines().unreached(lane["machine"], error=exc)
    return Unreachable(lane_name, f"lane {lane_name}: {found.reason}", found.fix)


def _unreachable(session: _Session, lane_name: str, lane: Mapping, why: str, *,
                 wait_s: float = 5.0) -> Unreachable:
    """Why the far side gave no answer, told from how the session ended: ssh could not
    reach the host, `serve` is missing there, or it failed to start, with the last lines
    ssh wrote to stderr."""
    # No more protocol can follow once a session is unreachable. Closing its input lets
    # an ssh client that has already closed output finish instead of waiting on our open
    # pipe, which otherwise hides its exit status until this wait expires on Windows.
    session.close_stdin()
    try:
        code = session.popen.wait(timeout=max(wait_s, _EXIT_WAIT_S))
    except subprocess.TimeoutExpired:
        code = None
        err = session.stderr_words()
    else:
        err = session.stderr_words(wait_s=_EXIT_WAIT_S)
    host, moxi = str(lane["host"]), lane["moxi"]
    fix = serving.fix_line(host)
    if code == SSH_FAILED:
        found = _machines().unreached(lane["machine"], stderr=err or why)
        return Unreachable(lane_name, f"lane {lane_name}: {found.reason}", found.fix)
    if code == NOT_FOUND or "not found" in err or "not recognized" in err:
        return Unreachable(lane_name, f"lane {lane_name}: {moxi} rounds serve is missing "
                           f"on {host}: {err or why}",
                           f"install Moxi on {host}, or moxi machines set "
                           f"{lane['machine'].name} --moxi <the command that runs it there>")
    tail = f": {err}" if err else ""
    return Unreachable(lane_name, f"lane {lane_name}: {moxi} rounds serve failed to start "
                       f"on {host} ({why}, exit {code}){tail}", fix)


class _Exchange:
    def __init__(self, session: _Session, lane_name: str, lane: Mapping,
                 request: Mapping, log: _Log, say: Callable[[str], None], *,
                 on_poll: Callable[[], None] | None = None,
                 on_place: Callable[[], None] | None = None):
        self.on_poll = on_poll
        self.on_place = on_place
        self.session = session
        self.name = lane_name
        self.lane = lane
        self.host = str(lane["host"])
        self.request = dict(request)
        self.log = log
        self.say = say

    def said(self, line: str) -> None:
        self.say(f"lane {self.name}: {line}")
        self.log.write()

    def unreachable(self, why: str) -> Unreachable:
        """Why the far lock gave no answer, told from how the session ended."""
        return _unreachable(self.session, self.name, self.lane, why)

    def run(self, *, worktree: Path, brought: object) -> dict:
        answer_by = (None if self.request.get("wait") else time.monotonic()
                     + float(self.lane["connect_timeout_s"]) + ANSWER_WAIT_S)
        if not self.session.send(frames.REQUEST, _json(self.request)):
            raise self.unreachable("the session ended before the request was sent")
        placed = self.answer(answer_by)
        # The far side's shared lock is waited for up to here.
        refs = self.refs(answer_by, placed)
        self.on_poll = None
        if self.on_place is not None:
            self.on_place()
        self.send_build(worktree, brought, refs)
        return self.result()

    def tick(self) -> float | None:
        if self.on_poll is not None:
            self.on_poll()
        return self.log.tick()

    def frame(self, deadline: float | None, *, before: str):
        try:
            return self.session.next(deadline, self.tick)
        except _Late:
            raise _LateFor(before) from None

    def answer(self, deadline: float | None) -> dict:
        """The far lock's answer: its place, or `Busy`, or `Unreachable`."""
        while True:
            try:
                found = self.frame(deadline, before="the far lock answered")
            except _LateFor:
                self.session.end(0)
                raise Unreachable(self.name, f"lane {self.name}: {self.host} gave no "
                                  "answer from its check lock within "
                                  f"{deadline_words(self.lane)}",
                                  f"check that ssh {self.host} works here, then run the "
                                  "check again") from None
            except frames.FrameError as exc:
                raise self.unreachable(f"its answer can't be read: {exc}") from None
            if found is None:
                raise self.unreachable("the session ended before the far lock answered")
            kind, payload = found
            value = _message(payload) if kind != frames.OUT else {}
            if kind == frames.WAIT:
                self.said(str(value.get("line")))
            elif kind == frames.BUSY:
                raise Busy(self.name, f"lane {self.name} ({self.host}) is busy: "
                           f"{value.get('reason')}")
            elif kind == frames.REFUSED:
                raise Unreachable(self.name, f"lane {self.name}: {self.host} refused the "
                                  f"run: {value.get('reason')}",
                                  value.get("fix") or serving.fix_line(self.host))
            elif kind == frames.PLACED:
                return value
            else:
                raise self.unreachable(f"a {kind} frame came before the far lock's "
                                       "answer")

    def lost(self, why: str) -> Lost:
        what = f"lane {self.name} ({self.host}) was lost mid-run"
        return Lost(self.name, f"{what}, so nothing is recorded: {why}",
                    "run the check again; it may have run there", cut=f"{what}: {why}")

    def refs(self, deadline: float | None, placed: dict) -> list[str]:
        """The commits the far side holds; its shared lock's answer comes first."""
        while True:
            try:
                found = self.frame(deadline, before="its refs")
            except _LateFor:
                raise self.lost("no refs came from the far side in time") from None
            except frames.FrameError as exc:
                raise self.lost(f"its frames can't be read: {exc}") from None
            if found is None:
                raise self.lost("the session ended before the far side sent its refs")
            kind, payload = found
            value = _message(payload)
            if kind == frames.WAIT:
                self.said(str(value.get("line")))
            elif kind == frames.BUSY:
                raise Busy(self.name, f"lane {self.name} ({self.host}) is busy: "
                           f"{value.get('reason')}")
            elif kind in (frames.REFUSED, frames.NOT_READY):
                raise self.not_ready(value)
            elif kind == frames.REFS:
                refs = value.get("refs")
                return [str(one) for one in refs] if isinstance(refs, list) else []
            else:
                raise self.lost(f"a {kind} frame came where the refs were due")

    def not_ready(self, value: Mapping) -> NotReady:
        preflight_passes.failed(self.name, self.host, str(self.request.get("repo")))
        reason = str(value.get("reason"))
        tail = value.get("tail")
        if tail:
            reason += "; its output ended:\n" + str(tail)
        self.log.add((reason + "\n").encode())
        self.log.write()
        return NotReady(self.name, f"lane {self.name} ({self.host}) is not ready, so the "
                        f"check did not run there: {reason}",
                        value.get("fix") or f"fix the lane's preflight or {self.host}, "
                        "then run the check again")

    def send_build(self, worktree: Path, brought: object, refs: list[str]) -> None:
        request = self.request
        into = request.get("into") if request.get("into_head") else None
        try:
            data = bundle_of(worktree, request["branch"], into, refs)
        except RoundsError:
            self.session.end(checking.GRACE_S + END_WAIT_S)
            raise
        self.log.activate()
        # A send that fails means the session ended; the next read says how.
        if not self.session.send(frames.BUNDLE, data):
            return
        for meta, file_data in brought_files(worktree, brought):
            if not self.session.send(frames.FILE, frames.file_payload(meta, file_data)):
                return
        self.session.send(frames.FILES_END)

    def result(self, preparation_by: float | None = None) -> dict:
        deadline = preparation_by
        started = False
        while True:
            try:
                found = self.frame(deadline, before="its result")
            except _LateFor:
                self.session.end(checking.GRACE_S + END_WAIT_S)
                if not started:
                    raise self.lost("no started or no-run answer came after the bundle "
                                    "within the lane preparation bound") from None
                raise self.lost(
                    f"no result came within {float(self.request['timeout_s']):g} s and "
                    f"{checking.GRACE_S + BACKSTOP_S:g} s more after the command "
                    "started") from None
            except frames.FrameError as exc:
                raise self.lost(f"its frames can't be read: {exc}") from None
            if found is None:
                raise self.lost(self.ended_words())
            kind, payload = found
            if kind == frames.OUT:
                self.log.add(payload)
                continue
            value = _message(payload)
            if kind == frames.WAIT:
                self.said(str(value.get("line")))
            elif kind == frames.NOT_READY:
                raise self.not_ready(value)
            elif kind == frames.REFUSED:
                if not started:
                    raise self.not_ready(value)
                raise RoundsError(f"lane {self.name} ({self.host}): "
                                  f"{value.get('reason')}", value.get("fix"))
            elif kind == frames.STARTED:
                started = True
                deadline = (time.monotonic() + float(self.request["timeout_s"])
                            + checking.GRACE_S + BACKSTOP_S)
                if self.request.get("preflight"):
                    preflight_passes.passed(self.name, self.host, str(self.request["repo"]),
                                            self.request["preflight"])
            elif kind == frames.RESULT:
                return value
            else:
                raise self.lost(f"a {kind} frame came during the run")

    def ended_words(self) -> str:
        try:
            self.session.popen.wait(timeout=_EXIT_WAIT_S)
        except subprocess.TimeoutExpired:
            err = self.session.stderr_words()
        else:
            err = self.session.stderr_words(wait_s=_EXIT_WAIT_S)
        return "the session ended with no result" + (f": {err}" if err else "")


class PollSession:
    """One reusable version-2 polling session. `ask` sends at most one unanswered
    `TRY`; `read` never waits past the caller's local tick and returns `busy` or
    `placed`. `finish` sends the build only after placement."""

    def __init__(self, lane_name: str, lane: Mapping, request: Mapping,
                 *, say: Callable[[str], None] | None = None):
        self.name = lane_name
        self.lane = lane
        self.request = {**request, "version": frames.POLL_VERSION, "poll": True,
                        "wait": False}
        self.say = say or (lambda _line: None)
        self.answer_by: float | None = None
        self.placed: dict | None = None
        self._closed = False
        try:
            self.session = _Session(session_argv(lane))
        except OSError as exc:
            raise _no_client(lane_name, lane, exc) from None
        if not self.session.send(frames.REQUEST, _json(self.request)):
            raise _unreachable(self.session, lane_name, lane,
                               "the session ended before the polling request was sent",
                               wait_s=0.0)

    def ask(self, now: float | None = None) -> None:
        """Send one `TRY` when none is unanswered."""
        if self.answer_by is not None or self.placed is not None:
            return
        now = time.monotonic() if now is None else now
        if not self.session.send(frames.TRY):
            raise _unreachable(self.session, self.name, self.lane,
                               "the session ended before its try was sent", wait_s=0.0)
        self.answer_by = now + float(self.lane["connect_timeout_s"]) + ANSWER_WAIT_S

    @property
    def no_answer(self) -> str:
        """What `read` says of a lane that gave no polling answer in its time."""
        return (f"lane {self.name}: {self.lane['host']} gave no answer from its check lock "
                f"within {deadline_words(self.lane)}")

    def read(self, until: float) -> tuple[str, object] | None:
        """Read one polling answer without waiting past `until`. None means no frame
        was due by then."""
        if self.answer_by is None:
            return None
        deadline = min(until, self.answer_by)
        try:
            found = self.session.next(deadline)
        except _Late:
            if time.monotonic() < self.answer_by:
                return None
            self.close()
            raise Unreachable(
                self.name, self.no_answer,
                f"check that ssh {self.lane['host']} works here, then run the check "
                "again") from None
        except frames.FrameError as exc:
            raise _unreachable(self.session, self.name, self.lane,
                               f"its polling answer can't be read: {exc}",
                               wait_s=0.0) from None
        if found is None:
            raise _unreachable(self.session, self.name, self.lane,
                               "the session ended before its polling answer",
                               wait_s=0.0)
        kind, payload = found
        value = _message(payload)
        if kind == frames.WAIT:
            self.say(f"lane {self.name}: {value.get('line')}")
            return None
        if kind == frames.BUSY:
            self.answer_by = None
            return "busy", str(value.get("reason"))
        if kind == frames.REFUSED:
            self.answer_by = None
            raise Unreachable(
                self.name, f"lane {self.name}: {self.lane['host']} refused polling: "
                f"{value.get('reason')}", value.get("fix") or
                serving.fix_line(str(self.lane["host"])))
        if kind == frames.PLACED:
            self.placed = value
            return "placed", value
        raise _unreachable(self.session, self.name, self.lane,
                           f"a {kind} frame came where a polling answer was due",
                           wait_s=0.0)

    def finish(self, *, worktree: Path, output: Path, brought: object = ()) -> LaneRan:
        """Send and run after `PLACED`; the lane result."""
        if self.placed is None or self.answer_by is None:
            raise ValueError("the polling session has no placed run")
        log = _Log(output)
        exchange = _Exchange(self.session, self.name, self.lane, self.request, log,
                             self.say)
        ended = False
        try:
            refs = exchange.refs(self.answer_by, self.placed)
            exchange.send_build(worktree, brought, refs)
            preparation_by = (time.monotonic() + check_line.QUIET_S
                              + serving.PREFLIGHT_TIMEOUT_S
                              * len(self.request.get("preflight") or ()))
            result = exchange.result(preparation_by)
            self.session.end(checking.GRACE_S + END_WAIT_S)
            ended = True
            return LaneRan(exit_code=result.get("exit_code"),
                           duration_s=float(result.get("duration_s") or 0.0),
                           host=str(result.get("host") or self.lane["host"]),
                           check_lock=result.get("check_lock"), output=output,
                           cap_mib=result.get("cap_mib"), cap_end=result.get("cap_end"))
        finally:
            if not ended:
                self.session.end(checking.GRACE_S + END_WAIT_S)
            log.data += self.session.left_output()
            log.write()

    def close(self) -> None:
        """Close the lifeline and stop the session without delaying the local tick."""
        if not getattr(self, "_closed", False):
            self._closed = True
            self.session.close_now()


# -- the doctor's probe ------------------------------------------------------------------

class _Probes:
    """The sessions of the probes under way. The doctor asks its lanes in threads its own
    end doesn't wait for, so this process ends the ones still open as it exits."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open: set[_Session] = set()
        self._over = False
        atexit.register(self.end_all)

    def start(self, argv: list[str]) -> _Session:
        """A session for a probe; `RuntimeError` once this process is exiting."""
        with self._lock:
            if self._over:
                raise RuntimeError("no probe starts while the process ends")
            session = _Session(argv)
            self._open.add(session)
            return session

    def ended(self, session: _Session) -> None:
        with self._lock:
            self._open.discard(session)

    def end_all(self) -> None:
        """Ask every open session's ssh to end at once, and kill each one still there
        after `_end_grace_s` for them all together or when the wait is interrupted."""
        with self._lock:
            self._over = True
            left = [session.popen for session in self._open]
        try:
            for popen in left:
                with suppress(OSError):
                    popen.terminate()
            until = time.monotonic() + (_end_grace_s() if left else 0.0)
            for popen in left:
                with suppress(subprocess.TimeoutExpired):
                    popen.wait(timeout=max(0.0, until - time.monotonic()))
        finally:
            for popen in left:
                with suppress(OSError):
                    if popen.poll() is None:
                        popen.kill()


_probes = _Probes()


def probe_argv(lane: Mapping) -> list[str]:
    """The words that open the doctor's probe of a lane: the session's (`session_argv`),
    with the far word `<moxi> rounds serve --probe`."""
    words = session_argv(lane)
    return [*words[:-1], f"{words[-1]} --probe"]


def probe(lane_name: str, lane: Mapping, preflight: Mapping[str, Sequence[str]]) -> dict:
    """The doctor's round trip to the lane `lane_name` (`lane`, as `settings.lane` gives
    it): the request (the version and `preflight`, each project's lines by key),
    then `PROBE_PAYLOAD`, then stdin's end; the far side's answer (`frames.PROBED`'s
    fields). Raises `Unreachable` when ssh, the host or `serve --probe` there failed,
    when the far side refused the probe (its reason and fix), and when no answer came
    within `connect_timeout_s`, `ANSWER_WAIT_S`, `serving.PROBE_EOF_WAIT_S` and
    `serving.PREFLIGHT_TIMEOUT_S` for each preflight line."""
    host = str(lane["host"])
    lines = {str(key): [str(one) for one in value] for key, value in preflight.items()}
    wait_s = (float(lane["connect_timeout_s"]) + ANSWER_WAIT_S + serving.PROBE_EOF_WAIT_S
              + serving.PREFLIGHT_TIMEOUT_S * sum(len(one) for one in lines.values()))
    try:
        session = _probes.start(probe_argv(lane))
    except OSError as exc:
        raise _no_client(lane_name, lane, exc) from None
    deadline = time.monotonic() + wait_s
    try:
        # A send that fails means the session ended; the read says how.
        if session.send(frames.REQUEST, _json({"version": frames.VERSION,
                                               "preflight": lines})):
            session.send(frames.PROBE, PROBE_PAYLOAD)
        session.close_stdin()
        while True:
            try:
                found = session.next(deadline)
            except _Late:
                session.end(0)
                raise Unreachable(lane_name, f"lane {lane_name}: {host} gave no answer to "
                                  f"the probe within {wait_s:g} s",
                                  f"check that ssh {host} works here, then run the doctor "
                                  "again") from None
            except frames.FrameError as exc:
                raise _unreachable(session, lane_name, lane,
                                   f"its answer can't be read: {exc}") from None
            if found is None:
                raise _unreachable(session, lane_name, lane,
                                   "the session ended before the probe's answer")
            kind, payload = found
            if kind == frames.PROBED:
                return _message(payload)
            if kind == frames.REFUSED:
                value = _message(payload)
                raise Unreachable(lane_name, f"lane {lane_name}: {host} refused the probe: "
                                  f"{value.get('reason')}",
                                  value.get("fix") or serving.fix_line(host))
            raise _unreachable(session, lane_name, lane,
                               f"a {kind} frame came where the probe's answer was due")
    finally:
        session.end(END_WAIT_S)
        _probes.ended(session)


class _LateFor(Exception):
    def __init__(self, before: str):
        super().__init__(before)
        self.before = before


def deadline_words(lane: Mapping) -> str:
    return f"{float(lane['connect_timeout_s']) + ANSWER_WAIT_S:g} s"


def _json(value) -> bytes:
    return json.dumps(value).encode("utf-8")


__all__ = ["ANSWER_WAIT_S", "LOG_EVERY_S", "BACKSTOP_S", "END_WAIT_S", "STDERR_LINES",
           "BUNDLE_TIMEOUT_S", "SSH_FAILED", "NOT_FOUND", "LaneError", "Unreachable",
           "Busy", "NotReady", "Lost", "LaneRan", "SESSION_OPTIONS", "session_argv", "request_of",
           "bundle_of", "brought_files", "send", "PollSession", "PROBE_PAYLOAD",
           "probe_argv", "probe", "wait_ended"]
