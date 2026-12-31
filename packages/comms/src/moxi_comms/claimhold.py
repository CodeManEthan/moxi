"""The claim holder every adapter carries, its claim socket, and its ops.

Every adapter process is its session's claim holder: the Claude shim, moxi-comms-codex and
moxi-comms-opencode. It holds at most one CLAIM (a comms identity it may register). It writes
what it holds to its claim file (`claimfile`) before it answers anything, and serves a
local claim socket whose path it stamps into everything it spawns as
`MOXI_COMMS_CLAIM_SOCKET`.

**The token rule.** A claim file records which identity and state the adapter holds, but
never its posting token. While the claim is bound, the live token stays only in the
holder's memory and is handed only to a send inside that session. Every transition away
from bound clears it.

**Who may call each op.** What a process may send as is answered only inside the
session that holds it (`claim`); what the session holds is answered to any local caller
and can never be sent as (`state`). The session's mail as its holder knows it is
answered to any local caller too (`mail`): the replies it owes and the last refusal the
daemon gave it, with message ids, authors and times, never a body or the token. A
headless session's adapter also answers `end` to any local caller: it ends the session,
as `moxi comms exit-session` asks. An adapter whose claim is not headless refuses it.
A joined session's adapter (`adapters.joined`) answers `leave` to a caller inside its
session: it lets the name go, removes its files and ends. Any other adapter refuses it.
There is no other op.

The sender's verdict is here too (`sender_verdict`): who a send from this process would go
out as, or why it would be refused, from the claim socket and the stamps beside it. `moxi
comms send`, `reply`, `remove` and `whoami` (`whoami`) all take it, so whoami answers what
the send would do. With the operator's stamp inside a session whose holder answers for
this process, the stamp is ignored and the verdict is the session's name
(`STAMP_IGNORED`); a holder that can't answer proves nothing, and neither does the read
of a session whose adapter is gone (`dead_adapter_answer`).
"""

from __future__ import annotations

import itertools
import logging
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from moxi import ipc

from . import claimfile, wire
from .constants import CLAIM_SOCKET_ENV, GLOBAL_ENV, NAME_ENV, SCOPE_ENV
from .claimfile import BOUND, HOLDS, OFFLINE, STANDBY, WAITING
from .client import (DaemonClient, DaemonError, DaemonOffline, DaemonTimeout, LauncherRequest,
                     own_work_dir)
from .membership import DEFAULT_PROC, SELF, TREE, ProcView, Root, root_of, sessions_of

log = logging.getLogger("comms.claim")


class ClaimUnreachable(OSError):
    """Nothing answers at a claim socket: its adapter is gone, or never served there."""


class MethodUnknown(ClaimUnreachable):
    """The claim socket answered that it has no such method: its adapter was started by a
    comms older than the method."""


class AdapterMismatch(Exception):
    """The claim socket's adapter doesn't speak this comms' wire: a comms 0.2 adapter
    (its answer isn't JSON-RPC), or one whose wire version this comms doesn't share. Its
    text says so, and that relaunching the session is the cure."""


#: What a send inside a session launched before the upgrade says, whose adapter still
#: speaks comms 0.2's claim socket.
OLD_ADAPTER = ("this session's comms adapter is from comms 0.2 and speaks the old wire; "
               "relaunch the session. Nothing was sent.")

#: The claim socket's methods, beside the hello: `claim` answers only inside the session,
#: `state` and `mail` any local caller, `end` any local caller of a headless
#: session's adapter, and `leave` only a caller inside a joined session.
CLAIM_OPS = ("claim",)
STATE_OPS = ("state",)
MAIL_OPS = ("mail",)
END_OPS = ("end",)
LEAVE_OPS = ("leave",)
OPS = CLAIM_OPS + STATE_OPS + MAIL_OPS + END_OPS + LEAVE_OPS

#: The threads one claim socket's methods run on.
WORKERS = 4

#: The fields a current claim file may carry. Rebuilding at compatibility boundaries
#: drops fields written by older releases without teaching live code their names.
#: A headless launch's claim carries `headless` (true) and `exit`, its exit rule as its
#: `--exit` values. `directors` is the whole list the session runs with, and
#: `policy_directors` the part of it only the box's `[policy] directors` gave.
CLAIM_KEYS = ("name", "scope", "global", "qualified", "tier", "directors",
              "policy_directors", "headless", "exit")

#: The refusal any caller outside the socket's own session gets for `claim`.
NOT_INSIDE = ("this process is not inside the session that holds this socket's identity")
#: The refusal `end` gets from an adapter whose claim is not headless.
NOT_HEADLESS = "not a headless session"
#: The refusal `leave` gets from an adapter whose claim is not a joined session's.
NOT_JOINED = "not a joined session"


# --------------------------------------------------------------------------- lines

def send_line(record: dict | None) -> str | None:
    """Why a process inside this session cannot send, or None when it holds a claim
    that names an identity (`claimfile.held_identity`). The same line `moxi comms whoami`
    prints. A claim with no name holds no comms identity, in every state."""
    if record is None:
        return "this session holds no comms identity"
    state = record.get("state")
    if claimfile.held_identity(record):
        return None
    if state == WAITING:
        claim = record.get("claim") or {}
        name = claim.get('qualified') or 'this name'
        why = record.get("waiting_why")
        if why == "":
            return f"{name} is not bound to comms yet"
        if isinstance(why, str):
            return f"comms refused {name}: {why}"
        return f"{name} is held by another session"
    if record.get("lost"):
        return f"{record['lost']} is held by another session"
    return "this session holds no comms identity"


def _current_claim(claim: dict) -> dict:
    """Copy only fields understood by this release."""
    return {key: claim[key] for key in CLAIM_KEYS if key in claim}


# --------------------------------------------------------------------------- holder

class ClaimHolder:
    """One adapter's claim and file, and the ops on them. The adapter reports what its
    binding is (`bound`, `went_offline`, `name_refused`, `note_session`); the holder
    writes it to the claim file and answers the socket from it."""

    def __init__(self, *, kind: str, key: str, socket_path, lock=None, roots=(),
                 keying: str = "session", proc=None, launch_session=None):
        self.kind = kind
        self.key = key
        self.socket_path = Path(socket_path)
        self.lock = lock or threading.RLock()
        self.proc: ProcView = proc or DEFAULT_PROC
        self.keying = keying
        self.roots: list = list(roots)
        # the record
        self.state = OFFLINE
        self.claim: dict | None = None
        self.hold = 0
        self.launch_session = launch_session
        #: The port's running harness session: its id; "" when the holder knows it
        #: runs none; None while it is not known (a port that has not noted one yet). A record with no key at
        #: all, or null, reads as not known.
        self.running_session: str | None = None
        self.lost: str | None = None
        self.ever_held = False
        #: Why a `waiting` claim waits, when it is not that another session holds its
        #: name (`send_line`): "" while it has been neither bound nor refused, else the
        #: daemon's words for a refusal that names no holder. None (null, or no key):
        #: another session holds the name. Only a `ClaimServer` sets it.
        self.waiting_why: str | None = None
        #: The live binding's posting credential. It is deliberately outside `claim`
        #: and `record()`, so neither the claim file nor a state answer can carry it.
        self.token: str | None = None
        #: The last refusal the daemon gave this holder's adapter, as `mail` answers it:
        #: {"words", "at"} (epoch seconds), or None. Kept in memory only.
        self.last_refusal: dict | None = None
        #: What `mail` answers as `owed`: called under `lock`, it returns the replies
        #: the adapter owes (`owed.Ledger.owed_rows`). None: this holder's adapter keeps
        #: no ledger, and `owed` is null.
        self.owed_reader = None
        #: One register in flight: the launch's, or the supervisor's.
        self.register_lock = threading.Lock()
        #: What `end` runs on a headless claim: the adapter's end of its session, called
        #: on a thread of its own. None answers `end` as on a claim that is not headless.
        self.on_end = None
        #: What `leave` runs on a joined claim: the adapter lets the name go, removes its
        #: files and ends, on a thread of its own. None answers `leave` with `NOT_JOINED`.
        self.on_leave = None
        self._host: wire.Host | None = None
        self._stop = threading.Event()
        self._file_removal_claimed = False
        self._file_removal_done = threading.Event()
        #: A joined session's claim (`adapters.joined`): `joined` true, and `pending`
        #: until the handler that started the adapter has taken its word `bound`.
        #: `joined_with` is what a new adapter for it needs that a launch keeps in the
        #: environment. A launched session's claim carries none of the three.
        self.joined = False
        self.pending = False
        self.joined_with: dict | None = None
        #: Closed with its file removed (`close()`): `save` writes nothing from then on,
        #: so a late event (a harness's reader thread running `went_offline` after its
        #: `stop()`) cannot put back the file. A shim's `close(remove_file=False)` keeps
        #: its file, and its writes.
        self._removed = False

    # ------------------------------------------------------------------ the record
    def record(self) -> dict:
        return {"kind": self.kind, "key": self.key, "keying": self.keying,
                "socket": str(self.socket_path), "state": self.state,
                "claim": self.claim, "hold": self.hold,
                "roots": [r.as_dict() for r in self.roots],
                "launch_session": self.launch_session,
                "running_session": self.running_session,
                "lost": self.lost,
                "ever_held": self.ever_held, "waiting_why": self.waiting_why,
                **self._joined_fields()}

    def _joined_fields(self) -> dict:
        """A joined claim's own fields; none for a launched session's."""
        if not self.joined:
            return {}
        return {"joined": True, "pending": self.pending,
                "joined_with": dict(self.joined_with or {})}

    def start_joined(self, joined_with: dict) -> None:
        """Mark this holder's claim joined and pending, with what a new adapter needs
        (`joined_with`). It is written with the claim, at the next `save`."""
        with self.lock:
            self.joined = True
            self.pending = True
            self.joined_with = dict(joined_with)

    def mark_joined(self) -> None:
        """The handler took this joined adapter's word `bound`: the claim stops being
        pending, and only now is the session joined. A save that raises leaves it pending
        and raises."""
        with self.lock:
            if self.joined and self.pending:
                self.pending = False
                try:
                    self.save()
                except BaseException:
                    self.pending = True
                    raise

    def save(self) -> None:
        with self.lock:
            if self._removed:
                return
            claimfile.write(self.key, self.record())

    def load(self, record: dict) -> None:
        """Come up in a recorded state (a respawned shim inside its session). A state
        this holder does not know (an old file's `passing`) comes up `standby`."""
        state = record.get("state")
        claim = record.get("claim")
        self.claim = _current_claim(claim) if isinstance(claim, dict) and claim else None
        self.hold = int(record.get("hold") or 0)
        self.running_session = record.get("running_session")
        self.lost = record.get("lost")
        self.ever_held = bool(record.get("ever_held"))
        self.token = None
        if record.get("launch_session"):
            self.launch_session = record["launch_session"]
        if record.get("joined") is True:
            self.joined = True
            self.pending = bool(record.get("pending"))
            with_ = record.get("joined_with")
            self.joined_with = dict(with_) if isinstance(with_, dict) else {}
        # A held claim comes back offline: its connection went with the old process.
        self.state = OFFLINE if state in HOLDS else (state if state in claimfile.STATES
                                                    else STANDBY)

    def start_launch(self, claim: dict) -> None:
        """A launch with no file of its own: `offline` with the launch claim."""
        with self.lock:
            self.claim = dict(claim)
            self.state = OFFLINE
            self.hold = 1
            self.save()

    # ------------------------------------------------------------------ adapter events
    @property
    def holds(self) -> bool:
        return self.state in HOLDS and self.claim is not None

    def may_register(self) -> bool:
        """Whether the adapter's supervisor may register now: an offline or waiting
        claim."""
        return self.claim is not None and self.state in (OFFLINE, WAITING)

    def register_claim(self) -> dict:
        """The claim for the adapter's next register."""
        with self.lock:
            return dict(self.claim or {})

    def bound(self, resp: dict) -> None:
        """A register of the claim was accepted."""
        with self.lock:
            if self.claim is None:
                return
            ident = resp.get("identity") or {}
            claim = dict(self.claim)
            claim.update(qualified=ident.get("qualified", claim.get("qualified")),
                         tier=ident.get("tier"),
                         name=ident.get("name", claim.get("name")),
                         scope=ident.get("scope", claim.get("scope")))
            self.claim = _current_claim(claim)
            self.state = BOUND
            self.token = resp.get("token")
            if self.lost == self.claim.get("qualified"):
                self.lost = None           # a name lost and bound again; another stays said
            self.ever_held = True
            self.save()

    def went_offline(self) -> None:
        with self.lock:
            self.token = None
            if self.state == BOUND:
                self.state = OFFLINE
                self.save()

    def name_refused(self, holder: str | None = None) -> None:
        """A register refused because a different connection holds the name. A claim
        this adapter has held leaves it (`standby` with `lost`); a launch claim never
        held keeps waiting."""
        with self.lock:
            self.token = None
            if self.claim is None:
                return
            if not self.ever_held:
                self.state = WAITING
                self.save()
                return
            self.lost = holder or self.claim.get("qualified")
            self.claim = None
            self.state = STANDBY
            self.save()

    def note_refusal(self, words: str, at: float | None = None) -> None:
        """The daemon refused this adapter, in `words`, at `at` (default now): what
        `mail` answers as `last_refusal` until the next one."""
        with self.lock:
            self.last_refusal = {"words": str(words),
                                 "at": time.time() if at is None else float(at)}

    def note_session(self, session_id: str | None) -> None:
        """The port's running harness session."""
        with self.lock:
            if session_id != self.running_session:
                self.running_session = session_id
                self.save()

    def hold_mark(self) -> tuple | None:
        """(qualified, hold) for an injection made now, or None with no claim."""
        with self.lock:
            if not self.holds:
                return None
            return self.claim.get("qualified"), self.hold

    def may_advance(self, mark) -> bool:
        """A cursor moves only for the name its digest was injected under, in the
        same hold, while the adapter still holds it."""
        with self.lock:
            return (mark is not None and self.holds
                    and (self.claim.get("qualified"), self.hold) == tuple(mark))

    # ------------------------------------------------------------------ reads
    def claim_answer(self) -> dict:
        with self.lock:
            claim = dict(self.claim) if self.claim else None
            answer = {"ok": True, "state": self.state, "claim": claim,
                      "hold": self.hold, "launch_session": self.launch_session,
                      "kind": self.kind, "key": self.key,
                      "line": send_line(self.record())}
            if self.state == BOUND and self.token is not None:
                answer["token"] = self.token
            return answer

    def state_answer(self) -> dict:
        with self.lock:
            return {"ok": True, "state": self.state, "kind": self.kind,
                    "key": self.key,
                    "claim": (self.claim or {}).get("qualified") if self.holds else None,
                    "claim_name": (self.claim or {}).get("qualified"),
                    "lost": self.lost}

    def mail_answer(self) -> dict:
        """`mail`: the replies this session owes (`owed`, a list of {message_id, author,
        delivered_at, why}, or null when the adapter keeps no ledger) and the last
        refusal it was given (`last_refusal`, {words, at}, or null). Ids, names and times
        only: no message body, and never the token."""
        with self.lock:
            reader = self.owed_reader
            owed = None
            if reader is not None:
                owed = [{"message_id": str(row["message_id"]),
                         "author": row.get("author"),
                         "delivered_at": row.get("delivered_at"),
                         "why": row.get("why")} for row in reader()]
            refusal = dict(self.last_refusal) if self.last_refusal else None
            return {"ok": True, "kind": self.kind, "key": self.key, "owed": owed,
                    "last_refusal": refusal}

    def end_answer(self) -> dict:
        """`end`: a headless session's adapter answers `ending` and ends its session on a
        thread of its own; any other refuses with `NOT_HEADLESS`."""
        with self.lock:
            headless = bool((self.claim or {}).get("headless"))
            on_end = self.on_end
        if not headless or on_end is None:
            return {"ok": False, "error": NOT_HEADLESS, "not_headless": True}
        threading.Thread(target=on_end, daemon=True, name="comms-claim-end").start()
        return {"ok": True, "ending": True}

    def leave_answer(self) -> dict:
        """`leave`: a joined session's adapter answers `leaving` and lets its name go on
        a thread of its own; any other refuses with `NOT_JOINED`."""
        with self.lock:
            on_leave = self.on_leave if self.joined and not self.pending else None
        if on_leave is None:
            return {"ok": False, "error": NOT_JOINED, "not_joined": True}
        threading.Thread(target=on_leave, daemon=True, name="comms-claim-leave").start()
        return {"ok": True, "leaving": True}

    # ------------------------------------------------------------------ membership
    def caller_sessions(self, pid) -> list:
        if pid is None:
            return []
        records = claimfile.live_records(self.proc)
        # This holder's own file is live by construction while it serves.
        if not any(k == self.key for k, _r in records):
            records.append((self.key, self.record()))
        return sessions_of(pid, claimfile.membership_table(records), self.proc)

    # ------------------------------------------------------------------ the socket
    def listen(self) -> None:
        """Serve the claim socket, JSON-RPC 2.0 through `moxi.ipc`, on a loop of its own
        thread (harness adapters, the shim, ClaimServer). Raises
        `moxi.ipc.AlreadyServing` when another live holder serves the path."""
        host = wire.Host(str(self.socket_path), self._call, lambda conn: None,
                         capabilities=(), workers=WORKERS, name="comms-claim")
        host.start()
        host.open()
        self._host = host

    def close(self, *, remove_file: bool = True) -> None:
        # Set under the lock every write takes: one that took it first has written
        # before the file is removed, and one after it writes nothing.
        removal_owner = False
        wait_for_removal = False
        with self.lock:
            self._stop.set()
            self._removed = self._removed or remove_file
            self.token = None
            if remove_file:
                if self._file_removal_claimed:
                    wait_for_removal = True
                else:
                    self._file_removal_claimed = True
                    removal_owner = True
        if wait_for_removal:
            self._file_removal_done.wait()
            return
        try:
            host, self._host = self._host, None
            if host is not None:
                host.close()
                # The socket's lock file is this process's alone (its name carries the
                # holder's key), so it goes with the socket.
                Path(ipc_lock_path(str(self.socket_path))).unlink(missing_ok=True)
        finally:
            if removal_owner:
                try:
                    claimfile.remove(self.key)
                finally:
                    self._file_removal_done.set()

    def _call(self, conn, method: str, params: object):
        return self.dispatch(method, conn.peer.pid)

    def dispatch(self, method: str, pid=None) -> dict:
        """One method from a caller whose pid is `pid` (None when it can't be read):
        its answer. `claim` answers only a caller inside this holder's session; any other
        caller gets `ok` false with `not_inside`."""
        if method not in OPS:
            raise ipc.RpcError(wire.METHOD_NOT_FOUND,
                               f"method not found: {method}; the claim socket answers "
                               + ", ".join(OPS))
        try:
            if method == "state":
                return self.state_answer()
            if method == "mail":
                return self.mail_answer()
            if method == "end":
                return self.end_answer()
            if self.key not in self.caller_sessions(pid):
                return {"ok": False, "error": NOT_INSIDE, "not_inside": True}
            if method == "leave":
                return self.leave_answer()
            return self.claim_answer()
        except Exception as exc:                                   # noqa: BLE001
            log.exception("claim method %s failed", method)
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def is_given_refusal(exc) -> bool:
    """Whether a daemon error is a refusal the daemon gave: it answered with a code that
    is neither "try again" nor its own internal error. A timeout is no refusal: the
    daemon said nothing."""
    return (isinstance(exc, DaemonError) and not isinstance(exc, DaemonTimeout)
            and exc.code is not None and not exc.try_again
            and exc.code != wire.INTERNAL_ERROR)


def ipc_lock_path(address: str) -> str:
    """The lock file `moxi.ipc.serve` holds while it serves `address`
    (`moxi.ipc.lock_path`): beside a Unix socket, and for a Windows pipe in comms'
    runtime directory, since a pipe has no directory of its own."""
    from moxi import ipc

    return ipc.lock_path(address)


# --------------------------------------------------------------------------- client

def call(path, method: str, timeout: float = 15.0) -> dict:
    """Ask the claim socket at `path` `method`, after a hello: its answer.

    Raises `ClaimUnreachable` when nothing answers there (its `MethodUnknown` when the
    socket has no such method), and `AdapterMismatch` when the adapter there doesn't
    speak this comms' wire (a comms 0.2 adapter, or another wire version)."""
    try:
        client = ipc.connect(str(path), timeout_s=timeout)
    except (ipc.IpcError, OSError) as exc:
        raise ClaimUnreachable(f"no claim socket answers at {path}: {exc}") from None
    try:
        client.hello(wire.VERSIONS)
        answer = client.call(method, {}, timeout_s=timeout)
    except ipc.NotRpc:
        raise AdapterMismatch(OLD_ADAPTER) from None
    except ipc.RpcError as exc:
        if exc.code == wire.VERSION_REFUSED:
            raise AdapterMismatch(_version_text(exc.data)) from None
        if exc.code == wire.METHOD_NOT_FOUND:
            raise MethodUnknown(f"the claim socket at {path} has no method {method}: "
                                f"{exc.message}") from None
        raise ClaimUnreachable(f"the claim socket at {path} refused {method}: "
                               f"{exc.message}") from None
    except (ipc.IpcError, OSError) as exc:
        raise ClaimUnreachable(f"the claim socket at {path} did not answer: {exc}") from None
    finally:
        client.close()
    return answer if isinstance(answer, dict) else {}


def _version_text(data) -> str:
    """The claim socket's version refusal, in the words a send says."""
    theirs = data.get("server") if isinstance(data, dict) else None
    ours = f"{wire.VERSIONS[0]}-{wire.VERSIONS[1]}"
    if isinstance(theirs, list) and len(theirs) == 2:
        return (f"this session's comms adapter speaks comms wire {theirs[0]}-{theirs[1]} "
                f"and this comms speaks {ours}; relaunch the session. Nothing was sent.")
    return (f"this session's comms adapter refused this comms' wire {ours}; relaunch the "
            "session. Nothing was sent.")


def socket_from_env(env=None) -> Path | None:
    """The claim socket `env` (else this process) names, or None when it names none.

    A path that is not one of this comms' claim sockets raises `paths.OutsideRuntime`
    (`checked_socket`), naming the variable and the directory: a socket stamped by
    another copy of comms, or by hand, is never asked who this process is. The
    directory is this process's own; a stamp cannot move it.
    """
    value = (env if env is not None else os.environ).get(CLAIM_SOCKET_ENV)
    return checked_socket(value) if value else None


def checked_socket(path, env=None) -> Path:
    """`path` when it is one of this comms' claim sockets, else raise
    `paths.OutsideRuntime` naming `MOXI_COMMS_CLAIM_SOCKET` and the directory.

    One of comms' own is a path inside RUNTIME/comms (`env`'s, else this process's), a
    Windows pipe named for this process's (`paths.own_pipe`), or
    a short path the core gave a holder whose path there was too long
    (`paths.claim_socket`): in the core's short socket directory, and recorded as its
    socket by the holder's claim file in RUNTIME/comms. A short path no claim file of
    this comms records is another program's, and is refused.
    """
    from .paths import OutsideRuntime, refuse_outside_runtime, runtime_dir, short_socket_dir

    try:
        return refuse_outside_runtime(path, CLAIM_SOCKET_ENV, env)
    except OutsideRuntime:
        short = short_socket_dir()
        if (short is not None
                and os.path.realpath(Path(path).parent) == os.path.realpath(short)
                and record_at(path, env) is not None):
            return Path(path)
        root = runtime_dir(env)
        raise OutsideRuntime(
            f"{CLAIM_SOCKET_ENV} names {path}, which is outside comms' runtime directory "
            f"{root} and is no claim socket of this comms; comms uses only its own "
            f"sockets. Start the session from `moxi comms` or unset "
            f"{CLAIM_SOCKET_ENV}.") from None


def record_at(path, env=None) -> tuple | None:
    """(key, record) of the claim file in RUNTIME/comms that records `path` as its
    socket, or None when none does."""
    want = str(path)
    for key, record in claimfile.all_records(env):
        if record.get("socket") == want:
            return key, record
    return None


def remove_socket(path) -> None:
    """Remove the claim socket at `path` and its lock file once no holder serves it:
    what a holder that ended without closing left behind. A live holder's are left. On
    Windows `moxi.ipc.sweep` removes a free lock file itself; on Linux and macOS the lock
    beside the socket is removed here."""
    if ipc.sweep(str(path)) != "live" and sys.platform != "win32":
        Path(ipc_lock_path(str(path))).unlink(missing_ok=True)


# --------------------------------------------------------------------------- the verdict

#: Who a send from a process goes out as (`Verdict.lane`): an agent through its
#: session's claim, the operator's lane, or nobody (the send is refused).
LANE_AGENT, LANE_OPERATOR, LANE_NONE = "agent", "operator", "none"

#: How a refused send ends (`Refused.end`): refused, failed (an adapter that speaks
#: another wire), or offline (a claim with no live adapter connection).
END_REFUSED, END_FAILED, END_OFFLINE = "refused", "failed", "offline"


@dataclass(frozen=True)
class Refused:
    """Why a send from this process would post nothing: a stable `code`, the send's
    `text` (it says that nothing was sent) and how it ends (`END_REFUSED`, `END_FAILED`
    or `END_OFFLINE`)."""

    code: str
    text: str
    end: str = END_REFUSED

    @property
    def exit_code(self) -> int:
        from moxi import exit as moxi_exit

        return {END_FAILED: moxi_exit.ERROR,
                END_OFFLINE: moxi_exit.TEMPFAIL}.get(self.end, moxi_exit.REFUSED)


#: A process that carries the operator's stamp inside a session whose claim holder
#: doesn't answer for it with an identity.
OPERATOR_IN_SESSION = ("comms cannot tell who this process is: it carries the operator's "
                       "own stamp inside an agent's session — nothing was sent. The "
                       "operator's lane is its own terminal.")
#: The operator's stamp beside an agent's name variable, with no claim socket.
OPERATOR_AND_CLAIM = ("comms cannot tell who this process is: it carries the operator's "
                      "own stamp and an agent's claim at the same time — nothing was "
                      "sent. A claimed session is never the operator, and comms will not "
                      "choose between them on your behalf. The operator's lane is its own "
                      "terminal. (Both stamps are named in this process's comms log.)")
#: No claim socket, no stamp and no operator's lane.
NO_IDENTITY = ("comms has no identity for this process: nothing was sent. A session "
               "sends as its identity through its own claim socket, which its comms "
               "adapter gives it at launch, and this process has none. Launching is the "
               "operator's; ask them.")
#: A stamp naming an identity a live session holds, from outside that session.
NOT_IN_SESSION = ("this process is not inside the session that holds {stamped} — "
                  "nothing was sent. A session sends as its identity through its own "
                  "claim socket.")
#: A stamp no live session holds, with no claim socket.
NO_CLAIM_SOCKET = ("this process has no comms claim socket, so it sends under no "
                   "identity — nothing was sent. Its launch stamp names {stamped}, but a "
                   "stamp is not a live session holding a name: a session sends as its "
                   "identity through its own claim socket.")
#: A claim socket whose adapter is gone, with no live claim file this process is inside.
ADAPTER_GONE = ("this session's comms adapter is gone and it holds no comms identity — "
                "nothing was sent.")
#: What a send that went out says when the operator's stamp in its shell was ignored:
#: the claim holder answered for the process with an identity. `{verb}` is `Sent` or
#: `Withdrawn`.
STAMP_IGNORED = ("{verb} as {name}: this shell is inside {name}'s session, so the "
                 "operator's stamp in it doesn't count.")
#: The same, as `moxi comms whoami` says it.
STAMP_IGNORED_WHOAMI = ("this shell is inside {name}'s session, so the operator's stamp "
                        "in it doesn't count.")


@dataclass(frozen=True)
class Verdict:
    """What a send from one process would go out as, by the checks a send makes before
    it reads a recipient: `lane` (`LANE_AGENT`, `LANE_OPERATOR`, `LANE_NONE`), and for
    `LANE_NONE` the `refused` the send says. An agent's `answer` is its claim holder's
    (the claim, its state and, while bound, its credential), from the socket at `path`;
    `held` is why that claim can't post now (`token_refusal`), or None. The operator's
    lane carries `user_id`; its credential is read where the send reads it. `stamp_ignored`
    says the operator's stamp is in the environment and the claim holder answered for
    this process with an identity, so the stamp doesn't count."""

    lane: str
    refused: Refused | None = None
    path: Path | None = None
    answer: dict | None = field(default=None, repr=False)
    held: Refused | None = None
    user_id: str | None = None
    stamp_ignored: bool = False

    @property
    def qualified(self) -> str | None:
        return ((self.answer or {}).get("claim") or {}).get("qualified")

    @property
    def refusal(self) -> Refused | None:
        """Why a send would post nothing, the claim's state and credential included."""
        return self.refused or self.held


def inside_a_session() -> bool:
    """Is this process inside a live comms session by the membership rule?"""
    live = claimfile.live_records()
    return bool(live) and bool(sessions_of(os.getpid(), claimfile.membership_table(live)))


def claim_sender(path, *, timeout=None, proc=None) -> tuple[dict | None, Refused | None]:
    """This session's claim as its holder answers it at `path`, or, for an adapter that
    is gone, its claim file read for a process inside its session: `(answer, None)`, or
    `(None, the refusal)` when it leaves no identity to send as."""
    try:
        answer = call(path, "claim") if timeout is None else call(path, "claim",
                                                                  timeout=timeout)
    except AdapterMismatch as exc:
        return None, Refused("adapter-mismatch", str(exc), END_FAILED)
    except ClaimUnreachable:
        answer = dead_adapter_answer(path, proc=proc)
        if answer is None:
            return None, Refused("adapter-gone", ADAPTER_GONE)
    claim = answer.get("claim") or {}
    refusal = answer.get("error") if not answer.get("ok") else answer.get("line")
    if refusal and not claim.get("qualified"):
        return None, Refused("claim-refused", f"{refusal} — nothing was sent.")
    return answer, None


def token_refusal(qualified: str, answer: dict) -> Refused | None:
    """Why the claim in `answer` can't post now: its adapter is gone or offline, it is
    not bound, or it handed no credential. None when it can."""
    if answer.get("dead_adapter"):
        return Refused("offline",
                       f"{qualified} is offline: this session's comms adapter is gone, so "
                       "it holds no posting credential — nothing was sent. Relaunch the "
                       "session.", END_OFFLINE)
    state = answer.get("state")
    if state == OFFLINE:
        return Refused("offline",
                       f"{qualified} is offline: this session's comms adapter is not "
                       "connected to the daemon, so it holds no posting credential — "
                       "nothing was sent. The adapter reconnects on its own; send again "
                       "once `moxi comms whoami` shows bound.", END_OFFLINE)
    if state != BOUND:
        refusal = answer.get("line") or f"{qualified} is held by another session"
        return Refused("claim-refused", f"{refusal} — nothing was sent.")
    token = answer.get("token")
    if not isinstance(token, str) or not token:
        return Refused("claim-credential",
                       f"{qualified} is bound, but this session's adapter handed comms no "
                       "posting credential — nothing was sent. Relaunch the session; if a "
                       "module holds this name, update it.")
    return None


def _proves(answer: dict | None) -> bool:
    """Did the claim holder itself answer for this process with an identity? A dead
    adapter's claim file is no answer from a holder."""
    return bool(answer and answer.get("ok") and not answer.get("dead_adapter")
                and (answer.get("claim") or {}).get("qualified"))


def sender_verdict(env=None, *, timeout=None, proc=None) -> Verdict:
    """Who a send from this process goes out as, by the one check `moxi comms send`,
    `reply`, `remove` and `whoami` make.

    With a claim socket, the claim holder is asked first. When the environment also
    carries the operator's stamp (`MOXI_COMMS_OPERATOR`), only the holder's own answer
    for this process with an identity decides: the process is that agent and the stamp
    is ignored (`stamp_ignored`). A holder that doesn't answer, is gone, or says this
    process isn't in its session leaves it unproven, and the send is refused. Without a
    socket, the operator's stamp is the operator's lane, refused beside a name variable
    and inside a live session; a process with neither sends under no identity."""
    from .constants import OPERATOR_ENV
    from .paths import OutsideRuntime
    from .sender import OperatorRefused, operator_from_env

    env = env if env is not None else os.environ
    try:
        path = socket_from_env(env)
    except OutsideRuntime as exc:
        return Verdict(LANE_NONE, Refused("outside-runtime", f"{exc} Nothing was sent."))
    stamped = bool((env.get(OPERATOR_ENV) or "").strip())
    if path:
        answer, refused = claim_sender(path, timeout=timeout, proc=proc)
        if stamped and not _proves(answer):
            return Verdict(LANE_NONE, Refused("operator-in-session", OPERATOR_IN_SESSION),
                           path=path)
        if refused is not None:
            return Verdict(LANE_NONE, refused, path=path)
        claim = answer.get("claim") or {}
        return Verdict(LANE_AGENT, path=path, answer=answer,
                       held=token_refusal(claim["qualified"], answer),
                       stamp_ignored=stamped)
    try:
        operator_id = operator_from_env(env)
    except OperatorRefused:
        return Verdict(LANE_NONE, Refused("operator-and-claim", OPERATOR_AND_CLAIM))
    if operator_id is not None:
        if inside_a_session():
            # The operator's lane is a terminal outside every session: a process the
            # membership rule places inside a live session is refused it, even when it
            # carries no agent's claim. That keeps a session from taking the operator's
            # lane by mistake. It is no wall against a process of this user outside
            # every session, which can read the operator's credential just as a send
            # does.
            return Verdict(LANE_NONE, Refused("operator-in-session", OPERATOR_IN_SESSION))
        return Verdict(LANE_OPERATOR, user_id=operator_id)
    # Only a live session holding a name sends under it, so a process with no claim
    # socket, outside the operator's lane, sends under no identity. The launch stamp is
    # read only to NAME, in the refusal, the identity it claims.
    name = _stamped_identity(env)
    if name is None:
        return Verdict(LANE_NONE, Refused("no-identity", NO_IDENTITY))
    if any(claimfile.names_identity(r, name) for _k, r in claimfile.live_records()):
        return Verdict(LANE_NONE, Refused("not-in-session",
                                          NOT_IN_SESSION.format(stamped=name)))
    return Verdict(LANE_NONE, Refused("no-claim-socket", NO_CLAIM_SOCKET.format(stamped=name)))


def _stamped_identity(env) -> str | None:
    """The qualified identity a launch stamp claims, for a refusal to name, or None when
    there is no stamp. A malformed stamp still names its identity."""
    from .scoping import GLOBAL, qualify
    from .sender import MalformedStamp, sender_from_env

    try:
        sender = sender_from_env(env, None)
    except MalformedStamp:
        name = env.get(NAME_ENV)
        scope = GLOBAL if env.get(GLOBAL_ENV) else (env.get(SCOPE_ENV) or GLOBAL)
        return qualify(name, scope)
    return sender.qualified if sender is not None else None


def unsent(text: str) -> str:
    """A send's refusal without its words that nothing was sent, as `whoami` says it."""
    for tail in (" — nothing was sent.", " Nothing was sent."):
        if text.endswith(tail):
            return text[:-len(tail)]
    return (text.replace(" — nothing was sent", "")
            .replace(": nothing was sent.", "."))


# --------------------------------------------------------------------------- whoami

def whoami(env=None, say=print, proc=None, credential=None) -> int:
    """`moxi comms whoami`: whether a send from this process would go out, by the check
    a send makes (`sender_verdict`), and as whom. It sends nothing and prints no
    credential.

    A claim that can send: `<qualified> (<state>)`, then `session <id>` when the claim
    records its launch session, then one line when the operator's stamp here is
    ignored; exit `OK`. One that can't: the same first line (or the line a send refuses
    with, when the claim names no identity), `session <id>`, then the reason a send
    gives, and a send's exit code. The operator's terminal: `operator`, then, when
    `credential()` answers a `Refused`, its reason; exit `OK` or that refusal's code.
    Anything else: the reason a send gives, and its exit code."""
    from moxi import exit as moxi_exit

    verdict = sender_verdict(env, proc=proc)
    if verdict.lane == LANE_OPERATOR:
        say(OPERATOR_LINE)
        refused = credential() if credential is not None else None
        if refused is not None:
            say(unsent(refused.text))
            return refused.exit_code
        return moxi_exit.OK
    if verdict.lane == LANE_NONE:
        if verdict.refused.code == "no-identity":
            say(NO_SOCKET_LINE)
        say(unsent(verdict.refused.text))
        return verdict.refused.exit_code
    answer = verdict.answer
    line = answer.get("line")
    head = line if line is not None else f"{verdict.qualified} ({answer.get('state')})"
    say(head)
    if answer.get("launch_session"):
        say(f"session {answer['launch_session']}")
    if verdict.stamp_ignored:
        say(STAMP_IGNORED_WHOAMI.format(name=verdict.qualified))
    if verdict.held is None:
        return moxi_exit.OK
    reason = unsent(verdict.held.text)
    if reason != head:
        say(reason)
    return verdict.held.exit_code


#: What `whoami` says in the operator's own terminal.
OPERATOR_LINE = "operator"
#: What `whoami` says first for a process with no claim socket and no stamp at all.
NO_SOCKET_LINE = ("this process has no claim socket: it is inside no comms session and "
                  "holds no comms identity")


def dead_adapter_answer(path, proc=None, pid=None) -> dict | None:
    """The claim file of a session whose adapter is gone, read for a caller inside that
    session: an answer shaped like `claim`'s, or None when there is no live file whose
    session the caller is inside."""
    proc = proc or DEFAULT_PROC
    pid = os.getpid() if pid is None else pid
    records = claimfile.all_records()
    mine = [(k, r) for k, r in records if r.get("socket") == str(path)]
    if not mine:
        return None
    key, record = mine[0]
    if not claimfile.tree_root_alive(record, proc):
        return None
    live = [(k, r) for k, r in records if claimfile.is_live(r, proc)]
    if key not in sessions_of(pid, claimfile.membership_table(live), proc):
        return None
    state = record.get("state")
    claim = record.get("claim") if claimfile.held_identity(record) else None
    return {"ok": True, "state": OFFLINE if claim else state, "claim": claim,
            "launch_session": record.get("launch_session"), "kind": record.get("kind"),
            "key": key, "line": send_line(record) if not claim else None,
            "dead_adapter": True}


# --------------------------------------------------------------------------- ClaimServer

_GATE = ("import os,sys\n"
         "fd=int(sys.argv[1]); os.read(fd,1); os.close(fd)\n"
         "os.execvp(sys.argv[2], sys.argv[2:])\n")

#: Windows' `CREATE_SUSPENDED`: the child's first thread waits until it is resumed.
_CREATE_SUSPENDED = 0x00000004


def _resume(proc: subprocess.Popen) -> None:
    """Let `proc`, started suspended, run. One that can't be resumed would never run, so
    it is ended and the failure raised."""
    import psutil

    try:
        psutil.Process(proc.pid).resume()
    except BaseException:
        proc.kill()
        proc.wait()
        raise


#: Numbers each `ClaimServer`'s socket in this process.
_SERVER_SOCKETS = itertools.count(1)


class ClaimServer:
    """A claim socket for a binding held by a module's own process (its own loop). Its
    roots are the holder, reach `self`, and any child roots the
    holder adds for this binding. It answers `claim` inside its session and `state` to
    any local caller.

    The holder reports what its binding is (`set_bound`, `set_offline`, `set_waiting`),
    or gives the server its own daemon arm (`arm=True`): it registers at `start`, goes
    `offline` and registers again across a daemon restart, holds nothing after a
    refusal (logged once), and closes the binding at `stop`.
    """

    def __init__(self, name: str, scope: str, *, kind: str,
                 directors=(), socket_path=None, arm: bool = False, daemon_socket=None,
                 proc=None, global_: bool = False, backoff=None, policy_directors=()):
        from .paths import claim_socket
        from .scoping import GLOBAL, qualify

        self.proc = proc or DEFAULT_PROC
        me = os.getpid()
        start = self.proc.start_time(me) or "0"
        global_ = global_ or scope == GLOBAL
        self.claim = {"name": name, "scope": GLOBAL if global_ else scope,
                      "global": global_, "qualified": qualify(name, GLOBAL if global_
                                                              else scope),
                      "tier": None, "directors": list(directors),
                      "policy_directors": list(policy_directors)}
        key = f"srv-{me}-{start}-{self.claim['qualified']}"
        # Numbered per server: two servers for one name in one process (one waiting on
        # the other) each serve a socket of their own.
        path = socket_path or claim_socket(f"{key}-{next(_SERVER_SOCKETS)}")
        self.holder = ClaimHolder(kind=kind, key=key, socket_path=path, proc=self.proc,
                                  keying="server", roots=[Root(me, start, SELF)])
        self.holder.claim = dict(self.claim)
        self.holder.state = WAITING
        self.holder.waiting_why = ""            # not bound yet, and nothing refused it
        self.arm = arm
        #: This process's working folder, which an armed server's `register` names.
        self.work_dir = own_work_dir()
        #: The launch this process belongs to, which an armed server's `register` names.
        self.launcher_request = LauncherRequest()
        self.daemon_socket = daemon_socket
        self.kind = kind
        self._client: DaemonClient | None = None
        self._stop = threading.Event()
        self._backoff = backoff
        self.refusal: str | None = None
        self._children: dict = {}

    @property
    def socket_path(self) -> Path:
        return self.holder.socket_path

    def env(self) -> dict:
        return {CLAIM_SOCKET_ENV: str(self.socket_path)}

    # holder-reported state. Each is a no-op once `stop()` has run: the file went with
    # the socket, and a late report would write it back as a dead `srv-` file.
    def set_bound(self, tier=None, *, token) -> None:
        with self.holder.lock:
            if self._stop.is_set():
                return
            self.holder.claim.update(tier=tier)
            self.holder.state = BOUND
            self.holder.token = token
            self.holder.ever_held = True
            self.holder.save()

    def set_offline(self) -> None:
        with self.holder.lock:
            if self._stop.is_set():
                return
            self.holder.token = None
            self.holder.state = OFFLINE if self.holder.ever_held else WAITING
            self.holder.save()

    def set_waiting(self, refusal: str | None = None) -> None:
        """The claim holds nothing. `refusal`: the daemon's words when it refused the
        register for a reason other than another session holding the name, which the
        send verb then says; without them it says the name is held elsewhere."""
        with self.holder.lock:
            if self._stop.is_set():
                return
            self.holder.token = None
            self.holder.state = WAITING
            self.holder.waiting_why = refusal
            self.holder.save()

    # roots. After `stop()` neither writes, as the reports above: a `spawn` racing a
    # service's stop gets no root, so its child meets no socket and its send fails.
    def add_root(self, pid: int, reach: str = TREE) -> Root | None:
        root = root_of(pid, reach, self.proc)
        if root is None:
            return None
        with self.holder.lock:
            if self._stop.is_set():
                return None
            self.holder.roots.append(root)
            self.holder.save()
        return root

    def drop_root(self, pid: int) -> None:
        with self.holder.lock:
            if self._stop.is_set():
                return
            self.holder.roots = [r for r in self.holder.roots
                                 if not (r.pid == pid and r.reach == TREE)]
            self.holder.save()

    def spawn(self, argv, *, env=None, **popen) -> subprocess.Popen:
        """Start a child that is a `tree` root of this binding, written to the claim
        file before the child's program runs, and dropped at its exit. The child's
        environment carries this binding's claim socket. The process returned is the
        program itself: its pid, its exit code, and `terminate` ends it.

        On POSIX a gate process takes the child's pid, waits until the root is written
        and execs the program. On Windows, which has no exec, the program starts
        suspended and is resumed once the root is written (a failed write still lets it
        run, as on POSIX)."""
        child_env = dict(env if env is not None else os.environ)
        child_env[CLAIM_SOCKET_ENV] = str(self.socket_path)
        if sys.platform == "win32":
            flags = popen.pop("creationflags", 0) | _CREATE_SUSPENDED
            proc = subprocess.Popen(list(argv), env=child_env, creationflags=flags,
                                    **popen)
            try:
                self.add_root(proc.pid, TREE)
            finally:
                _resume(proc)
        else:
            r, w = os.pipe()
            try:
                proc = subprocess.Popen([sys.executable, "-P", "-c", _GATE, str(r), *argv],
                                        env=child_env, pass_fds=(r,), **popen)
            finally:
                os.close(r)
            try:
                self.add_root(proc.pid, TREE)
            finally:
                os.write(w, b"x")
                os.close(w)

        def reap():
            proc.wait()
            self.drop_root(proc.pid)
        threading.Thread(target=reap, daemon=True).start()
        return proc

    # lifecycle
    def start(self) -> "ClaimServer":
        self.holder.save()
        self.holder.listen()
        if self.arm:
            self._register_once()
            threading.Thread(target=self._supervise, daemon=True).start()
        return self

    def stop(self) -> None:
        # Set under the holder's lock: a report that takes the lock after this sees the
        # stop, and one that took it first has written before the file is removed.
        with self.holder.lock:
            self._stop.set()
            self.holder.token = None
            client = self._client
        if client is not None:
            client.close()
        self.holder.close()

    def _register_once(self) -> bool:
        c = self.holder.claim
        client = DaemonClient(self.daemon_socket, on_close=self._on_close)
        try:
            client.connect()
            resp = self._register(client, c)
        except (DaemonOffline, DaemonTimeout):
            client.close()
            self.set_offline()
            return False
        except DaemonError as exc:
            client.close()
            if is_given_refusal(exc):
                self.holder.note_refusal(str(exc))
            if self.refusal != str(exc):
                log.warning("the daemon refused %s: %s", c["qualified"], exc)
            self.refusal = str(exc)
            held = (exc.data.get("holder") or {}).get("qualified") == c["qualified"]
            self.set_waiting(None if held else self.refusal)
            return False
        # The arm reads `bound` only while the connection its register was answered on
        # is open, and a drop at any point after the answer sends it back to register.
        # The reader thread marks the client closed BEFORE it runs `_on_close`, and
        # `_on_close` takes this lock, so the check and `set_bound` under it make the
        # ordering total: either the close landed first and this declines the bind, or
        # `_on_close` runs after it and reads the binding offline. Unchecked, a close
        # between the answer and `set_bound` was overwritten with `bound` and the
        # supervisor slept on a binding the daemon no longer held (the Claude shim's
        # `_connect_once` guards it the same way).
        with self.holder.lock:
            if self._stop.is_set():
                # A bind must not outlive `stop()`, as the Claude shim declines it: the
                # daemon would hold it until the process exits.
                client.close()
                return False
            if not client.connected:
                client.close()
                self.set_offline()
                return False
            self._client = client
            self.refusal = None
            self.set_bound((resp.get("identity") or {}).get("tier"),
                           token=resp["token"])
        return True

    def _register(self, client, c) -> dict:
        return client.bind(name=c["name"], scope=c["scope"],
                           global_=c.get("global", False), project=c["scope"],
                           adapter=self.kind, work_dir=self.work_dir,
                           launch=self.launcher_request.value())

    def _on_close(self) -> None:
        if not self._stop.is_set():
            self.set_offline()

    def _supervise(self) -> None:
        from .client import backoff_delays
        delays = self._backoff or backoff_delays()
        while not self._stop.is_set():
            if self.holder.state in HOLDS and self.holder.state == BOUND:
                self._stop.wait(0.2)
                continue
            if self._register_once():
                delays = self._backoff or backoff_delays()
                continue
            self._stop.wait(next(delays))


__all__ = ["AdapterMismatch",
           "CLAIM_OPS",
           "CLAIM_SOCKET_ENV",
           "ClaimUnreachable",
           "END_FAILED",
           "END_OFFLINE",
           "END_OPS",
           "END_REFUSED",
           "LANE_AGENT",
           "LANE_NONE",
           "LANE_OPERATOR",
           "LEAVE_OPS",
           "MAIL_OPS",
           "MethodUnknown",
           "Refused",
           "STAMP_IGNORED",
           "STAMP_VARS",
           "Verdict",
           "claim_overlay",
           "ClaimHolder",
           "ClaimServer",
           "NOT_HEADLESS",
           "NOT_INSIDE",
           "NOT_JOINED",
           "OLD_ADAPTER",
           "OPS",
           "STATE_OPS",
           "call",
           "checked_socket",
           "claim_sender",
           "dead_adapter_answer",
           "inside_a_session",
           "is_given_refusal",
           "record_at",
           "remove_socket",
           "send_line",
           "sender_verdict",
           "socket_from_env",
           "token_refusal",
           "unsent",
           "whoami"]


STAMP_VARS = (NAME_ENV, SCOPE_ENV, GLOBAL_ENV)


def claim_overlay(env) -> dict:
    """`env` as a reader of the launch stamp should see it: with a claim socket, the
    stamp's identity variables are replaced by what this session's claim holds now (or
    removed when it holds nothing, or the caller is not inside it), so `whois`,
    `explain`, `cache` and the roster hook read the claim, never a stale stamp. With no
    socket, `env` unchanged. A socket outside comms' runtime directory is asked
    nothing, and the stamp is removed: this session holds nothing comms can read."""
    from .paths import OutsideRuntime

    if not env.get(CLAIM_SOCKET_ENV):
        return env
    out = {k: v for k, v in env.items() if k not in STAMP_VARS}
    try:
        path = socket_from_env(env)
    except OutsideRuntime as exc:
        log.warning("%s", exc)
        return out
    try:
        answer = call(path, "claim", timeout=5.0)
    except AdapterMismatch:
        return out
    except ClaimUnreachable:
        answer = dead_adapter_answer(path)
    if not answer or not answer.get("ok") or answer.get("line") is not None:
        return out
    claim = answer.get("claim") or {}
    if not claim.get("name"):
        return out
    out[NAME_ENV] = claim["name"]
    if claim.get("global"):
        out[GLOBAL_ENV] = "1"
    out[SCOPE_ENV] = claim.get("scope") or ""
    return out
