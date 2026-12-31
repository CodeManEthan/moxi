"""A `claude` session nobody launched joins comms: the late adapter and its handler.

The handler runs in the session's turns endpoint, a child of `claude`, and calls `join`
with the pid and start time of `claude` and the session id. comms starts the adapter as
a process of its own (`start_adapter`), which

  1. takes the adapter's lock, then a handle on `claude`, and checks its start time, so a
     reused pid can't stand in for it;
  2. binds the name, writes its claim file (pending) and serves its claim socket;
  3. gives its word back to the handler (`post_word`). Only a `bound` the handler has
     taken is a join: the adapter then clears the claim's `pending`. Any other word, or
     none in time, or a mark it can't save, and the adapter lets the name go, removes
     its files and ends. What the handler answers for a taken `bound` is decided by the
     adapter's lock and the claim, never by how long it waited.

It is the Claude adapter a launch gets (`claude_adapter.serve`), with `claude` as its
root; only how it is started differs. It finds the endpoint by `claude`'s pid as any
adapter does.

**Its key** is `joined-<pid>-<start>` (`claimfile.joined_key`), so one `claude` has one
key and a second join meets the first. **Its claim** carries `joined`, `pending` and
`joined_with`: everything a new adapter needs that a launch keeps in the environment
(`JOINED_WITH`). None of it is secret: a joined session has no tool token, and the
posting token is never written. **Its environment** is the handler's, scrubbed of every
comms variable as a launch does it (`session.stamped_env`).

**Two locks keep one adapter to one join.**

    the adapter's lock    `respawn-<key>.lock` (`respawn.lock_path`), held by the joined
                          adapter for its whole life, taken before it touches the claim
                          file, the claim socket or its session folder and given up after
                          it has let all three go. One that finds it held touches
                          nothing, says `word.STARTING` and ends
    the handler's lock    `joined-<key>.lock` (`handler_lock_path`), held by the handler
                          from before it looks for a claim until it has answered; a
                          second join waits for it inside its own `WORD_WAIT_S`

The core's file lock (`moxi.files.lock`) raises when another thread of the same process
holds the file, so threads of one process queue for a lock file first (`key_lock`).

**The word's way back.** The core's detached start gives no pipe, so the handler serves
a `moxi.ipc` address with a random name, made for this one join (`WordPost`), and hands
it to the adapter as an argument. The handler takes one word or, at `WORD_WAIT_S`, none,
and closes. The same on all three systems. A respawn uses the same way, but there the
claim is already joined, and a word nobody takes changes nothing.

**Each system.** Linux and macOS: the started process forks the adapter and leaves, as
a respawn does, so the adapter is nobody's child. Windows: the adapter is started
detached with the core's detached start (`moxi.proc.spawn`) and watches `claude` by its
handle; there is no wrapper, and `respawn.WRAPPER_REPLACES` holds only for claims that
aren't joined.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import secrets
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("comms.claude.joined")

#: How long a join waits for its adapter's word, its wait for the handler's lock counted.
WORD_WAIT_S = 15.0
#: How long the adapter waits for the handler to answer its word.
POST_WAIT_S = 5.0
#: How long past its wait a join that took the word `bound` waits for the claim to be
#: marked joined while the adapter holds its lock, and how often it looks. Past it the
#: join answers that it is still at work, never that it failed.
MARK_WAIT_S = 30.0
MARK_POLL_S = 0.02
#: The method the handler's one-use address answers.
WORD_METHOD = "word"
#: The fields of a joined claim's `joined_with`, in its order.
JOINED_WITH = ("project", "steered_by", "lead", "comms", "work_dir", "config_dir",
               "start_text_off", "request_id")
#: Claude Code's config folder.
CONFIG_DIR_ENV = "CLAUDE_CONFIG_DIR"

#: What `join` and `leave` answer, `Answer.state`.
JOINED = "joined"
ALREADY = "already"
OTHER_NAME = "other-name"
AT_WORK = "at-work"
REFUSED = "refused"
OFFLINE = "offline"
NO_ANSWER = "no-answer"
FAILED = "failed"
ENDED = "ended"
LEFT = "left"
NOT_JOINED = "not-joined"

#: The handler's lock: this, then the claim key, then `.lock`.
HANDLER_LOCK_PREFIX = "joined-"

_queues_lock = threading.Lock()
#: One thread lock per lock file this process takes through `key_lock`.
_queues: dict[str, threading.Lock] = {}


def handler_lock_path(key: str, env=None) -> Path:
    """The lock the handler of a join or a leave of the session keyed `key` holds."""
    from ..claimfile import claim_dir

    return claim_dir(env) / f"{HANDLER_LOCK_PREFIX}{key}.lock"


@contextlib.contextmanager
def key_lock(path, *, timeout_s: float | None = None):
    """Hold the lock file `path` (`moxi.files.lock`), after this process's other threads
    that take it here: they queue on a thread lock of their own first. Raises
    `moxi.files.LockTimeout` when `timeout_s` runs out, the queue's wait counted in it."""
    import time

    from moxi import files

    key = str(Path(path).absolute())
    with _queues_lock:
        queue = _queues.setdefault(key, threading.Lock())
    started = time.monotonic()
    if not queue.acquire(timeout=-1 if timeout_s is None else max(0.0, timeout_s)):
        raise files.LockTimeout(Path(path), os.getpid())
    try:
        left = None if timeout_s is None else max(0.0, timeout_s - (time.monotonic()
                                                                    - started))
        with files.lock(path, timeout_s=left):
            yield
    finally:
        queue.release()




@dataclass(frozen=True)
class Answer:
    """What a join or a leave answers: its `state` (`JOINED`, `ALREADY`, ...), the name
    the session is on comms as (`qualified`) when it is, and the reason in words."""

    state: str
    qualified: str | None = None
    reason: str = ""


# --------------------------------------------------------------------------- the word

class WordPost:
    """The handler's one-use address for its adapter's word: a `moxi.ipc` address with
    a random name, which takes one word until `deadline` (a `time.monotonic` time) and
    then none. `wait` answers the word taken, `(code, reason)`, or None, and closes."""

    def __init__(self, deadline: float, env=None):
        from moxi import ipc

        from ..release import MODULE

        self.address = ipc.address(MODULE, f"word-{secrets.token_hex(8)}", env)
        self.deadline = deadline
        self._lock = threading.Lock()
        self._took = threading.Event()
        #: Set once the connection that gave the word has closed: its answer is out.
        self._answered = threading.Event()
        self._word_conn = None
        self._word: tuple | None = None
        self._closed = False
        self._host = None

    def open(self) -> WordPost:
        from .. import wire

        host = wire.Host(self.address, self._call, self._on_closed, capabilities=(),
                         workers=2, name="comms-word")
        host.start()
        host.open()
        self._host = host
        return self

    def _call(self, conn, method: str, params: object):
        from moxi import ipc

        from .. import wire

        if method != WORD_METHOD:
            raise ipc.RpcError(wire.METHOD_NOT_FOUND, f"method not found: {method}")
        params = params if isinstance(params, dict) else {}
        with self._lock:
            if self._closed or self._word is not None:
                return {"taken": False}
            self._word = (str(params.get("code") or ""), str(params.get("reason") or ""))
            self._word_conn = conn
            self._took.set()
            return {"taken": True}

    def _on_closed(self, conn) -> None:
        with self._lock:
            if conn is self._word_conn:
                self._answered.set()

    def wait(self) -> tuple | None:
        """The word, once taken, or None at the deadline; the address is closed once
        the adapter has the answer that its word was taken (its connection closed), or
        after `POST_WAIT_S`."""
        if self._took.wait(max(0.0, self.deadline - time.monotonic())):
            self._answered.wait(POST_WAIT_S)
        return self.close()

    def close(self) -> tuple | None:
        with self._lock:
            self._closed = True
            word = self._word
        host, self._host = self._host, None
        if host is not None:
            host.close()
        return word


def post_word(address: str, code: str, reason: str = "", *,
              timeout_s: float = POST_WAIT_S) -> bool:
    """Give the word `code` (`adapters.word`) with `reason` at the handler's `address`:
    whether the handler took it. An address that can't be reached takes nothing."""
    from moxi import ipc

    from .. import wire

    try:
        client = ipc.connect(address, timeout_s=timeout_s)
    except (ipc.IpcError, OSError):
        return False
    try:
        client.hello(wire.VERSIONS)
        answer = client.call(WORD_METHOD, {"code": code, "reason": reason[:4096]},
                             timeout_s=timeout_s)
    except (ipc.IpcError, OSError):
        return False
    finally:
        client.close()
    return isinstance(answer, dict) and answer.get("taken") is True


def word_teller(address: str | None, *, on_taken=None):
    """`say(code, reason="")` for a joined adapter: the first call posts its word at
    `address` and answers whether it was taken; any later call says nothing and answers
    False. `on_taken()` runs once a `bound` was taken, before `say` answers."""
    from .word import BOUND

    said = []

    def say(code: str, reason: str = "") -> bool:
        if said:
            return False
        said.append(code)
        if address is None:
            return False
        taken = post_word(address, code, reason)
        if taken and code == BOUND and on_taken is not None:
            try:
                on_taken()
            except Exception:                                 # noqa: BLE001
                # Its claim stays pending, which no leave takes: the adapter ends as a
                # join whose word went untaken does, and the handler answers failed.
                log.exception("marking this session joined failed; letting the name go")
                return False
        return taken

    return say


# --------------------------------------------------------------------------- the claim

def joined_with_of(env, *, project=None, steered_by=None, lead=None, comms=None,
                   work_dir=None) -> dict:
    """What a new adapter of the session needs that a launch keeps in the environment:
    the fields `JOINED_WITH`, the last three read from the session's `env`. The
    launcher's request id is "" when it names none, and None when the launcher can't be
    loaded to say."""
    from ..client import launcher_request

    return {"project": project, "steered_by": steered_by, "lead": lead, "comms": comms,
            "work_dir": work_dir, "config_dir": env.get(CONFIG_DIR_ENV) or None,
            "start_text_off": env.get(start_text_off_env() or "") or None,
            "request_id": launcher_request(env)}


def start_text_off_env() -> str | None:
    """turns' variable that leaves start texts out, or None beside a turns too old to
    name it."""
    import moxi_turns

    variable = getattr(moxi_turns, "START_TEXT_OFF_ENV", None)
    return variable if isinstance(variable, str) and variable else None


def request_env() -> str | None:
    """The launcher's request variable, or None when the launcher can't be loaded."""
    from moxi import modules

    found = modules.load("launcher", interface=10)
    if found.state != modules.PRESENT or found.api is None:
        return None
    variable = getattr(found.api, "REQUEST_ENV", None)
    return variable if isinstance(variable, str) and variable else None


def session_for(key: str, claim: dict, joined_with: dict, session_id=None):
    """The `Session` of the joined session keyed `key`: its claim's name, both director
    lists, and who may steer it, its lead and its comms command from `joined_with`. A
    joined session is always global."""
    from .session import Session

    session = Session(key, name=claim.get("name"), global_=True,
                      project=joined_with.get("project"),
                      directors=claim.get("directors") or (),
                      policy_directors=claim.get("policy_directors") or (),
                      steered_by=joined_with.get("steered_by"),
                      lead=joined_with.get("lead"), comms=joined_with.get("comms"))
    session.stated_id = session_id
    return session


def adapter_env(session, joined_with: dict, base) -> dict:
    """A joined adapter's environment: `base` scrubbed of every comms variable and
    stamped with the session's identity and claim socket (`Session.env`), with Claude
    Code's config folder, turns' start-text variable and the launcher's request variable
    set or removed as `joined_with` says. Nothing else of `base` is judged."""
    env = session.env(base)
    for variable, value in ((CONFIG_DIR_ENV, joined_with.get("config_dir")),
                            (start_text_off_env(), joined_with.get("start_text_off")),
                            (request_env(), joined_with.get("request_id"))):
        if variable is None:
            continue
        if value:
            env[variable] = value
        else:
            env.pop(variable, None)
    return env


def respawn_env(record: dict, base=None) -> dict:
    """The environment a new adapter of the joined claim `record` starts with: the
    daemon's own (`base`, this process's when None), scrubbed, and what the claim says.
    The environment of `claude` is never read."""
    joined_with = record.get("joined_with") or {}
    session = session_for(record.get("key") or "", record.get("claim") or {},
                          joined_with)
    return adapter_env(session, joined_with, os.environ if base is None else base)


# --------------------------------------------------------------------------- the handler

def join(name: str, *, harness_pid: int, harness_start: str, session_id=None,
         env=None, directors=(), policy_directors=(), project=None, steered_by=None,
         lead=None, comms=None, work_dir=None, wait_s: float = WORD_WAIT_S,
         start=None) -> Answer:
    """Join the running `claude` (`harness_pid`, started at `harness_start`) to comms as
    the global `name`, from its turns endpoint, whose environment is `env`. Waits at most
    `wait_s` in all. `start(spec, env)` starts the adapter (`start_adapter`)."""
    from moxi import files

    from .. import claimfile
    from ..membership import DEFAULT_PROC
    from ..scoping import GLOBAL, qualify

    env = dict(os.environ if env is None else env)
    start = start or start_adapter
    deadline = time.monotonic() + wait_s
    if DEFAULT_PROC.start_time(harness_pid) != harness_start:
        return Answer(ENDED, reason="its claude process has ended")
    key = claimfile.joined_key(harness_pid, harness_start)
    qualified = qualify(name, GLOBAL)
    try:
        with key_lock(handler_lock_path(key), timeout_s=_left(deadline)):
            record = claimfile.read(key)
            if claimfile.is_joined(record):
                held = (record.get("claim") or {}).get("qualified")
                return Answer(ALREADY if held == qualified else OTHER_NAME, held)
            if files.lock_held(_adapter_lock(key)):
                return Answer(AT_WORK, reason="an earlier join is still at work")
            if claimfile.is_pending(record):
                _remove_pending(key)
            joined_with = joined_with_of(env, project=project, steered_by=steered_by,
                                         lead=lead, comms=comms, work_dir=work_dir)
            claim = {"name": name, "directors": list(directors),
                     "policy_directors": list(policy_directors)}
            session = session_for(key, claim, joined_with, session_id)
            post = WordPost(deadline).open()
            try:
                spec = {"key": key, "pid": harness_pid, "start": harness_start,
                        "word": post.address, "session_id": session_id,
                        "claim": claim, "joined_with": joined_with}
                start(spec, adapter_env(session, joined_with, env))
            except OSError as exc:
                post.close()
                return Answer(FAILED, reason=f"its adapter could not be started: {exc}")
            answer = _answer_of(post.wait(), qualified)
            if answer.state == JOINED:
                return _settled(key, qualified, deadline + MARK_WAIT_S)
            return answer
    except files.LockTimeout:
        return Answer(AT_WORK, reason="an earlier join is still at work")


def leave(*, harness_pid: int, harness_start: str, wait_s: float = WORD_WAIT_S) -> Answer:
    """Take the running `claude` (`harness_pid`, started at `harness_start`) off comms,
    from its turns endpoint. The handler's lock is held until the adapter has let go of
    its own, so a join typed right after starts clean. When the adapter is already gone,
    the handler takes the adapter's lock and removes the claim file itself, so no
    respawn brings the name back."""
    from moxi import files

    from .. import claimfile
    from ..claimhold import ClaimUnreachable, call, remove_socket

    deadline = time.monotonic() + wait_s
    key = claimfile.joined_key(harness_pid, harness_start)
    try:
        with key_lock(handler_lock_path(key), timeout_s=_left(deadline)):
            record = claimfile.read(key)
            if not claimfile.is_joined(record):
                return Answer(NOT_JOINED, reason="this session is not on comms")
            held = (record.get("claim") or {}).get("qualified")
            try:
                said = call(record["socket"], "leave", timeout=max(0.1, _left(deadline)))
            except ClaimUnreachable:
                said = None
            if said is not None and not said.get("ok"):
                return Answer(FAILED, held, str(said.get("error") or ""))
            with key_lock(_adapter_lock(key), timeout_s=_left(deadline)):
                if said is None and claimfile.is_joined(claimfile.read(key)):
                    claimfile.remove(key)
                    remove_socket(record["socket"])
            return Answer(LEFT, held)
    except files.LockTimeout:
        return Answer(AT_WORK, reason="an earlier /comms is still at work")


def respawn_joined(key: str, record: dict, *, wait_s: float, stopped_at: str | None,
                   start=None):
    """The daemon's new adapter for the joined claim `record` keyed `key`, whose adapter
    is gone while `claude` runs: started from the claim file and the daemon's own
    scrubbed environment (`respawn_env`), on all three systems. Waits at most `wait_s`
    for its word over a one-use address, and answers it, `(code, reason)`, or None. A
    word nobody takes changes nothing: the claim is already joined. Raises
    `respawn.CannotRespawn` when its `claude` has ended."""
    from .respawn import CannotRespawn, claude_root

    root = claude_root(record)
    if root is None:
        raise CannotRespawn("its claude process could not be found")
    post = WordPost(time.monotonic() + wait_s).open()
    spec = {"key": key, "pid": root.pid, "start": root.start, "word": post.address,
            "respawn": stopped_at or "-"}
    try:
        (start or start_adapter)(spec, respawn_env(record))
    except OSError as exc:
        post.close()
        raise CannotRespawn(f"a new adapter could not be started: {exc}") from exc
    return post.wait()


def _settled(key: str, qualified: str, until: float) -> Answer:
    """What a join whose adapter's `bound` was taken answers, decided by the adapter's
    lock and its claim, never by how long the join waited. The claim marked joined:
    `JOINED`. Pending while the adapter holds its lock: the join is not over, and it
    waits. Pending, or gone, once the lock is free: the adapter ended first, so
    `FAILED`, and the pending claim is removed. An adapter that still holds its lock at
    `until` (a `time.monotonic` time) is still at work (`AT_WORK`); a join after it finds
    what is true."""
    from moxi import files

    from .. import claimfile

    lock = _adapter_lock(key)
    while not claimfile.is_joined(claimfile.read(key)):
        if not files.lock_held(lock):
            # The adapter has let go of everything, or died: its claim is final now.
            if claimfile.is_joined(claimfile.read(key)):
                break
            _remove_pending(key)
            return Answer(FAILED, reason="its adapter ended before it was joined")
        if time.monotonic() >= until:
            return Answer(AT_WORK, reason="its adapter is still at work; join again to "
                                          "see whether it joined")
        time.sleep(MARK_POLL_S)
    return Answer(JOINED, qualified)


def _left(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


def _adapter_lock(key: str) -> Path:
    from .respawn import lock_path

    return lock_path(key)


def _remove_pending(key: str) -> None:
    """Remove the pending claim keyed `key`, whose adapter's lock nobody holds."""
    from moxi import files

    from .. import claimfile
    from ..claimhold import remove_socket

    try:
        with key_lock(_adapter_lock(key), timeout_s=0):
            record = claimfile.read(key)
            if claimfile.is_pending(record):
                claimfile.remove(key)
                if record.get("socket"):
                    remove_socket(record["socket"])
    except files.LockTimeout:
        pass


def _answer_of(word, qualified: str) -> Answer:
    """What a join answers for its adapter's word (`adapters.word`), or None."""
    from . import word as word_mod

    if word is None:
        return Answer(NO_ANSWER, reason="comms did not answer in time; nothing was "
                                        "changed")
    code, reason = word
    if code == word_mod.BOUND:
        return Answer(JOINED, qualified)
    states = {word_mod.REFUSED: REFUSED, word_mod.OFFLINE: OFFLINE,
              word_mod.STARTING: AT_WORK, word_mod.TRY_AGAIN: OFFLINE}
    return Answer(states.get(code, FAILED), reason=reason)


# --------------------------------------------------------------------------- the start

def adapter_argv(spec: dict) -> list[str]:
    """The adapter's command line: this interpreter, isolated, this module and `spec`
    as JSON."""
    return [sys.executable, "-I", "-m", __name__, json.dumps(spec, sort_keys=True)]


def start_adapter(spec: dict, env: dict) -> int:
    """Start the joined adapter for `spec` detached, with `env`, in comms' runtime
    directory (the core's detached start, `moxi.proc.spawn`). Answers its pid."""
    from moxi import files
    from moxi import proc as moxi_proc

    from ..claimfile import claim_dir

    where = claim_dir(env)
    files.private_dir(where)
    return moxi_proc.spawn(adapter_argv(spec), env=env, cwd=str(where), detached=True)


def main(argv=None) -> int:                               # pragma: no cover - started
    """`python -I -m moxi_comms.adapters.joined <spec>`: the joined adapter. On Linux and
    macOS it forks first and the started process leaves. It takes the adapter's lock,
    then a handle on `claude` whose start time it checks, and serves the session as a
    launch's adapter does, giving its word at the spec's address. A spec with
    `respawn` (the old adapter's stop) is a new adapter the daemon started for a lost
    one: its claim is read from the claim file."""
    spec = json.loads((argv if argv is not None else sys.argv[1:])[0])
    if sys.platform != "win32" and os.fork() != 0:
        return 0
    return serve_spec(spec)


def serve_spec(spec: dict) -> int:                        # pragma: no cover - started
    """The joined adapter's life, from its spec (`main`)."""
    from moxi import files
    from moxi import proc as moxi_proc

    from ..membership import DEFAULT_PROC
    from .respawn import lock_path, note_writer
    from .session import _adapter_process
    from .word import FAILED, STARTING

    key, pid, start = spec["key"], int(spec["pid"]), spec["start"]
    respawned = spec.get("respawn") is not None
    holder = []
    say = word_teller(spec.get("word"),
                      on_taken=lambda: holder and holder[0].claims.mark_joined())
    with contextlib.ExitStack() as held:
        try:
            held.enter_context(key_lock(lock_path(key), timeout_s=0))
        except files.LockTimeout:
            say(STARTING)
            return 0
        found = moxi_proc.identity(pid)
        try:
            if found is None:
                raise ProcessLookupError(pid)
            handle = held.enter_context(moxi_proc.Handle.open(pid, found))
        except ProcessLookupError:
            say(FAILED, "its claude process has ended")
            return 1
        except OSError as exc:
            say(FAILED, f"claude could not be watched: {exc}")
            return 1
        if DEFAULT_PROC.start_time(pid) != start:
            say(FAILED, "its claude process has ended")
            return 1
        env = dict(os.environ)
        if respawned:
            from .. import claimfile

            record = claimfile.read(key) or {}
            if not claimfile.is_joined(record):
                say(FAILED, "its claim is not a joined session's")
                return 1
            claim, joined_with = record.get("claim") or {}, record.get("joined_with") or {}
            session_id = record.get("running_session")
        else:
            claim, joined_with = spec["claim"], spec["joined_with"]
            session_id = spec.get("session_id")
        session = session_for(key, claim, joined_with, session_id)
        session.write()
        on_word = (note_writer(key, session.dir, spec["respawn"]) if respawned
                   else None)

        def tell(code: str, reason: str = "") -> bool:
            return say(code, reason)

        leave = threading.Event()

        def shim_made(shim) -> None:
            holder.append(shim)
            shim.claims.on_leave = leave.set

        return _adapter_process(session, env, pid, handle, -1, respawned=respawned,
                                on_word=on_word, tell=tell, joined_with=joined_with,
                                on_shim=shim_made, leave=leave)


__all__ = [
    "ALREADY",
    "AT_WORK",
    "Answer",
    "CONFIG_DIR_ENV",
    "ENDED",
    "FAILED",
    "HANDLER_LOCK_PREFIX",
    "JOINED",
    "JOINED_WITH",
    "LEFT",
    "MARK_POLL_S",
    "MARK_WAIT_S",
    "NOT_JOINED",
    "NO_ANSWER",
    "OFFLINE",
    "OTHER_NAME",
    "POST_WAIT_S",
    "REFUSED",
    "WORD_METHOD",
    "WORD_WAIT_S",
    "WordPost",
    "adapter_argv",
    "adapter_env",
    "handler_lock_path",
    "join",
    "joined_with_of",
    "key_lock",
    "leave",
    "main",
    "post_word",
    "request_env",
    "respawn_env",
    "respawn_joined",
    "serve_spec",
    "session_for",
    "start_adapter",
    "start_text_off_env",
    "word_teller",
]


if __name__ == "__main__":                                 # pragma: no cover
    raise SystemExit(main())
