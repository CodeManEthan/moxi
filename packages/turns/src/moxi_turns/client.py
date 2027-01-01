"""The caller's side: finding a session's endpoint and speaking turns' socket protocol to it.

A caller names a session by what it already knows (the harness session id, or a process
id), and turns resolves that to a live endpoint by connecting to it, not by trusting a
file. The wire is `moxi.ipc` (JSON-RPC 2.0, one message per line); every connection
offers versions 2 to 2 in `rpc.hello` and then asks `session` before any other line.

Connections. `moxi.ipc` serves one connection's requests one at a time, in order, so a
method that can block without a bound gets a connection of its own. A `Session` keeps
two shared connections, each opened on first use and closed with the `Session` (its
`close()`, or its collection):

- the first carries the calls whose answer never waits on the harness: `session`,
  `deliver`, `steer`, `fork`, `fork.continue`, `ack`, `environ`, and the look-up by `ref`
  of a hand-in whose answer never came; `shells` uses it too;
- the second carries `facts` and `agents`, which wait on the harness's live read for up
  to its live bound, so a `deliver` never queues behind one.

Every other `wait`, and each `command`, `watch` and `handle_stops`, opens a connection of
its own and closes it when done. Before a call writes on a shared connection it checks
the connection is still open, and opens a new one first if not, so a request is never
lost to a connection that had already closed.

Read bounds. A short call (`session`, `deliver`, `steer`, `environ`, the look-up,
`stops.answer`)
waits `READ_S` for its answer. `facts`, `agents` and `watch`'s first answer wait
`LIVE_READ_S`, which is longer than any harness's live bound (1 s on Claude, 2 s on Codex
and OpenCode), so a slow live read answers with its live part unreadable instead of
running past the caller's bound. `connect` and the hello wait `CONNECT_S`.

When an answer does not come. The library reports a refusal only when it received one,
or when it never wrote the request:

- Never written (nothing serves the address, or the connection failed during its
  `rpc.hello` or `session`): `deliver`, `steer`, `fork`, `fork_continue` and `command`
  read `Refused("gone")`; `wait` reads `Lost` `unanswered`; `session`, `facts` and `agents`
  raise `TurnsError`.
- The endpoint answered the `gone` error: `Refused("gone")` on `deliver`, `steer`, `fork`,
  `fork_continue` and `command`, `Lost` on `wait`, `TurnsError` on the reads.
- Written and not answered (the bound passed, or the connection closed): the outcome is
  unknown. `deliver`, `steer`, `fork` and `fork_continue` give a `Delivery` whose `id` is
  None; its waits first look the delivery up by its `ref` on the connection the request
  went on (the endpoint serves that connection in order, so the answer follows the
  request's), or, when that connection has closed, on a new one. `command` reads
  `Failed("unanswered")`, and the command may still run. `wait` raises `TimeoutError`, as
  when the endpoint answers `pending`. The reads raise `TurnsError`; asking again is safe.

A call whose bound passed leaves its connection open: `moxi.ipc` drops the late answer.

Kept ends. A delivery asked with `keep` has its end kept in turns' state folder until its
asker acks its `ref` (`kept.py`). A wait whose endpoint no longer serves, or answers
`gone`, reads that end from the state folder before it reads `Lost`, and `ack` on such an
endpoint removes the end there. `wait_ref` and `ack` at module level do the same for a
caller that names the session by its id and holds no `Delivery`.
"""

from __future__ import annotations

import concurrent.futures
import logging
import math
import threading
import time
import weakref
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from moxi import ipc
from moxi.paths import Layout

from . import kept as turns_kept
from . import protocol
from .procs import DEFAULT as DEFAULT_PROC, ProcView
from .results import (COMMAND_WAIT_S, COMMANDS, ERROR_CAPABILITY, ERROR_GONE, FAILED_UNANSWERED,
                      LOST_UNANSWERED, LOST_UNKNOWN, MCP_SETTLE_S, REFUSED_GONE, STOP_SHELLS_WAIT_S, Agents, Ended,
                      Facts, Failed, Gone, Lost, Passed, Ran, Refused, ReplyText, Started,
                      StopFacts,
                      check_ref, from_notification, from_wire)
from .results import PutIn, Shown

log = logging.getLogger("moxi.turns.client")

#: How long a connect, and the hello after it, may take, in seconds.
CONNECT_S = 2.0
#: The library's read bound for a short call, in seconds: `session`, `deliver`, `steer`,
#: the look-up by `ref`, `stops.answer`. None of these waits on the harness.
READ_S = 2.0
#: The read bound for `facts`, `agents` and `watch`'s first answer, in seconds. Each
#: waits on the harness's live read for at most its live bound (1 s on Claude, 2 s on
#: Codex and OpenCode), so this is set well past the longest.
LIVE_READ_S = 5.0
#: The read bound for `mcp.reload`, in seconds: above twice the host's settle deadline,
#: since a call that comes while a settle is past its first read waits for it and then
#: runs one of its own.
MCP_RELOAD_S = 2 * MCP_SETTLE_S + READ_S
#: How long a gate-passed `exit` may take to end the harness process before it reads
#: `Failed("not-exited")`.
EXIT_BOUND_S = 5.0
#: The reason of a gate-passed `exit` whose harness process still runs after the bound
#: (a reload's SIGTERM met it, or the exit was held).
NOT_EXITED = "not-exited"
#: How many endpoints `sessions()` probes at once. Each probe is bounded by `CONNECT_S`
#: and `READ_S`, so the endpoints that never answer cost a call about one bound for
#: each this many of them.
_PROBE_WORKERS = 8

#: `moxi.ipc`'s hello codes.
_HELLO_REFUSED = -32001


#: Why a request failed (`TurnsError.why`): no connection could be made, none came in
#: its time, the connection closed before the answer, the endpoint is ending, it speaks
#: another protocol version, it refused the request with an error, or it answered
#: something turns cannot read.
WHYS = ("unreachable", "timeout", "closed", "gone", "version", "refused", "unreadable")


#: What `moxi.ipc`'s client says of a line past its cap, which it raises as a plain
#: `IpcError`: the only way to tell it from a connection that closed.
_LINE_TOO_LONG = "line longer than"


def _why_lost(exc: BaseException) -> str:
    """Why a connection failed with `exc`: `timeout` when its time ran out, `unreadable`
    when the endpoint sent a line that is not JSON-RPC or one past the line cap, else
    `closed`."""
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ipc.NotRpc) or (type(exc) is ipc.IpcError
                                       and _LINE_TOO_LONG in str(exc)):
        return "unreadable"
    return "closed"


class TurnsError(Exception):
    """An endpoint that cannot be reached, refused a request with an error, or answered
    something turns cannot read. `code` and `data` are the JSON-RPC error's, when the
    endpoint answered with one. `why` is which of `WHYS` it was, or None where turns
    cannot say."""

    def __init__(self, message: str, *, code: int | None = None, data: Any = None,
                 why: str | None = None):
        super().__init__(message)
        self.code = code
        self.data = data
        self.why = why


class VersionError(TurnsError):
    """The endpoint speaks a turns protocol version this library does not. `client` and
    `server` are the two version ranges, `(lo, hi)`; the message says which side to
    upgrade."""

    def __init__(self, message: str, *, client: tuple[int, int],
                 server: tuple[int, int] | None):
        super().__init__(message, code=_HELLO_REFUSED,
                         data={"client": list(client),
                               "server": None if server is None else list(server)},
                         why="version")
        self.client = client
        self.server = server


def _version_error(address: str, data: Any) -> VersionError:
    ours = protocol.VERSIONS
    server = None
    if isinstance(data, dict):
        found = data.get("server")
        if (isinstance(found, list) and len(found) == 2
                and all(isinstance(v, int) for v in found)):
            server = (found[0], found[1])
    if server is None:
        return VersionError(f"the endpoint at {address} refused turns protocol "
                            f"{ours[0]} to {ours[1]} and did not say what it speaks",
                            client=ours, server=None)
    if server[1] < ours[0]:
        fix = "restart the session, or reload its plugins, so its endpoint is upgraded"
    else:
        fix = "upgrade moxi-turns in this program"
    return VersionError(f"the endpoint at {address} speaks turns protocol {server[0]} to "
                        f"{server[1]}; this library speaks {ours[0]} to {ours[1]}; {fix}",
                        client=ours, server=server)


def _v1_error(endpoint_dir: Path) -> VersionError:
    ours = protocol.VERSIONS
    return VersionError(f"this session's endpoint ({endpoint_dir}) speaks turns protocol 1; "
                        f"this library speaks {ours[0]} to {ours[1]}; reload the "
                        f"session's plugins or restart it", client=ours, server=(1, 1))


def _rpc_error(exc: ipc.RpcError, address: str, method: str) -> TurnsError:
    """The `TurnsError` for an error the endpoint answered."""
    if exc.code == _HELLO_REFUSED:
        return _version_error(address, exc.data)
    if exc.code == ERROR_GONE:
        return TurnsError(f"the endpoint at {address} is ending: {exc.message}",
                          code=exc.code, data=exc.data, why="gone")
    return TurnsError(f"the endpoint at {address} refused {method}: {exc}",
                      code=exc.code, data=exc.data, why="refused")


class _NotWritten(Exception):
    """A request that never went out: no connection could be made, or the connection
    failed during its hello or its `session`. `error` is the `TurnsError` for the reads;
    `cause` is what failed; `connect` is True when the connect itself failed."""

    def __init__(self, error: TurnsError, cause: BaseException, *, connect: bool):
        super().__init__(str(error))
        self.error = error
        self.cause = cause
        self.connect = connect

    @property
    def not_serving(self) -> bool:
        return isinstance(self.cause, ipc.NotServing)


class _Unanswered(Exception):
    """A request written, or handed to the connection to write, with no answer: its bound
    passed or the connection closed. `client` is the connection it went on."""

    def __init__(self, cause: BaseException, client: ipc.Client):
        super().__init__(str(cause))
        self.cause = cause
        self.client = client


def _is_open(client: ipc.Client) -> bool:
    """Whether `client` can still carry a call: it has not closed or failed."""
    return not client.closed


def runtime_dir() -> Path:
    """turns' runtime directory, `RUNTIME/turns/`. Version 2's endpoints keep their
    directories under its `v2/`."""
    return Layout("turns").runtime_dir()


def _connect(address: str) -> tuple[ipc.Client, ipc.Agreed, dict[str, Any]]:
    """A new connection to `address`, past its `rpc.hello` and `session`: the client, what
    the hello agreed and the session answer. Raises `_NotWritten`."""
    try:
        client = ipc.connect(address, timeout_s=CONNECT_S)
    except (ipc.IpcError, OSError) as exc:
        raise _NotWritten(TurnsError(f"the endpoint at {address} cannot be reached: "
                                     f"{exc}", why="timeout" if isinstance(exc, TimeoutError)
                                     else "unreachable"), exc, connect=True) from None
    try:
        agreed = client.hello(protocol.VERSIONS)
        info = client.call("session", timeout_s=READ_S)
    except ipc.RpcError as exc:
        client.close()
        raise _NotWritten(_rpc_error(exc, address, "the hello"), exc, connect=False) from None
    except ipc.NotRpc as exc:
        client.close()
        raise _NotWritten(TurnsError(f"the endpoint at {address} does not speak "
                                     f"JSON-RPC: {exc}", why="unreadable"), exc,
                          connect=False) from None
    except (ipc.IpcError, OSError) as exc:
        client.close()
        raise _NotWritten(TurnsError(f"the endpoint at {address} did not finish its "
                                     f"hello: {exc}", why=_why_lost(exc)), exc,
                          connect=False) from None
    if not isinstance(info, dict):
        client.close()
        error = TurnsError(f"the endpoint at {address} answered session with {info!r}",
                           why="unreadable")
        raise _NotWritten(error, error, connect=False)
    return client, agreed, info


class _Link:
    """One of a `Session`'s two shared connections: opened on first use, opened again
    when the last one has closed, closed with the `Session`."""

    def __init__(self, session: Session):
        self._session = weakref.ref(session)
        self._lock = threading.Lock()
        self._client: ipc.Client | None = None
        self._closed = False

    def get(self) -> ipc.Client:
        """The connection, open. Raises `_NotWritten` when none can be made."""
        with self._lock:
            if self._closed:
                error = TurnsError("this Session is closed", why="closed")
                raise _NotWritten(error, error, connect=False)
            client = self._client
            if client is not None and _is_open(client):
                return client
            self._client = None
            if client is not None:
                client.close()
            session = self._session()
            if session is None:
                error = TurnsError("this Session is closed", why="closed")
                raise _NotWritten(error, error, connect=False)
            self._client = session._open()
            return self._client

    def close(self) -> None:
        with self._lock:
            self._closed = True
            client, self._client = self._client, None
        if client is not None:
            client.close()


def _close_links(links: tuple[_Link, ...]) -> None:
    for link in links:
        link.close()


def _call(client: ipc.Client, method: str, params: Any, timeout: float | None) -> Any:
    """`client.call`, with a failure after the request was handed to the connection
    raised as `_Unanswered`. An error the endpoint answered is raised as given."""
    try:
        return client.call(method, params, timeout_s=timeout)
    except ipc.RpcError:
        raise
    except (ipc.IpcError, OSError) as exc:
        raise _Unanswered(exc, client) from None


def _plus(timeout: float | None, extra: float) -> float | None:
    return None if timeout is None else timeout + extra


def _ms(timeout: float | None) -> int | None:
    return None if timeout is None else max(0, int(timeout * 1000))


class Session:
    """One live endpoint, as `find`, `sessions` or `wait_ready` found it.

    `info` is the last `session` answer: `harness`, `pid` (the harness process, the
    root of the session's process tree), `endpoint_pid` (the process serving the
    endpoint), `session_id`, `earlier`, `cwd`, `nonce`, `started`, `endpoint_version`,
    `mod_version`, optional `transport`, `trouble` when the endpoint has some,
    `cache_source` (where the harness keeps its sessions: OpenCode's database, Codex's
    `sessions` folder) and `agent_model` (`{"agent": name, "model": "provider/model" or
    None}`, the agent a prompt that names none runs on) when the host reports them (the
    OpenCode host both, the Codex host the first), `after_tool_dropped` once an
    after-tool row has had a call's input and result dropped, and `window` and `guards`
    when the endpoint knows them (`window` and `guards` below).
    `refresh()` asks again.
    `capabilities` is what the session offers, as its hello answered. Close it with
    `close()`, or use it as a context manager; collecting it closes it too.
    """

    def __init__(self, address: str, info: dict[str, Any] | None = None, *,
                 endpoint_dir: Path | None = None):
        self.address = address
        self.dir = endpoint_dir
        self._info: dict[str, Any] = dict(info or {})
        self._capabilities: frozenset[str] | None = None
        self._short = _Link(self)
        self._reads = _Link(self)
        self._finalizer = weakref.finalize(self, _close_links, (self._short, self._reads))

    def __repr__(self) -> str:
        return (f"Session(harness={self.harness!r}, pid={self.pid}, "
                f"session_id={self.session_id!r})")

    def __enter__(self) -> Session:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the shared connections. A later call on this `Session` raises
        `TurnsError` or reads as never written."""
        self._finalizer()

    # -- what the endpoint said ----------------------------------------------------------

    @property
    def info(self) -> dict[str, Any]:
        return dict(self._info)

    @property
    def harness(self) -> str:
        return self._info.get("harness", "")

    @property
    def pid(self) -> int | None:
        return self._info.get("pid")

    @property
    def endpoint_pid(self) -> int | None:
        return self._info.get("endpoint_pid")

    @property
    def transport(self) -> str | None:
        return self._info.get("transport")

    @property
    def session_id(self) -> str | None:
        return self._info.get("session_id")

    @property
    def cache_source(self) -> str | None:
        """Where the harness keeps its sessions, as its host read it: OpenCode's session
        database, or the `sessions` folder of the Codex home. None when the host reports
        none."""
        return self._info.get("cache_source")

    @property
    def agent_model(self) -> dict | None:
        """The agent a prompt that names none runs on, and its model, as the host read
        them; None when it did not."""
        value = self._info.get("agent_model")
        return dict(value) if isinstance(value, dict) else None

    @property
    def window(self) -> bool | None:
        """Whether the session has a window: True only when Claude Code itself said a
        person is at the prompt, False when it said nobody is (a `claude -p` run, the
        SDK) and for turns' headless Claude host, None when turns can't tell (any other
        harness, an endpoint that doesn't answer it, no ready yet, or a word that was no
        boolean). None is "can't tell": a caller counts it as no window. From the last
        `session` answer; `refresh()` asks again."""
        value = self._info.get("window")
        return value if isinstance(value, bool) else None

    @property
    def guards(self) -> frozenset[str] | None:
        """The ids of the guards the session runs now: the table it read at its last
        start, clear or compaction, so a guard switched on since is not among them until
        the next. None when that is not known (any harness but Claude Code's own endpoint,
        an endpoint that doesn't answer it, or no table handed over yet); an empty set
        when the table is empty. From the last `session` answer; `refresh()` asks
        again."""
        value = self._info.get("guards")
        if not isinstance(value, list) or not all(isinstance(g, str) for g in value):
            return None
        return frozenset(value)

    @property
    def capabilities(self) -> frozenset[str]:
        """What the session offers. Known from the first connection's hello; asking
        before any connection opens the first shared one. Raises `TurnsError` when the
        endpoint cannot be reached then."""
        if self._capabilities is None:
            try:
                self._short.get()
            except _NotWritten as exc:
                raise exc.error from None
        return self._capabilities or frozenset()

    def _open(self) -> ipc.Client:
        """A new connection past its hello and `session`; what they said is kept."""
        client, agreed, info = _connect(self.address)
        self._info = info
        self._capabilities = frozenset(agreed.capabilities)
        return client

    # -- reads --------------------------------------------------------------------------

    def _read(self, link: _Link, method: str, timeout: float, params: Any = None) -> Any:
        try:
            return _call(link.get(), method, params, timeout)
        except _NotWritten as exc:
            raise exc.error from None
        except _Unanswered as exc:
            raise TurnsError(f"the endpoint at {self.address} did not answer {method}: "
                             f"{exc.cause}", why=_why_lost(exc.cause)) from None
        except ipc.RpcError as exc:
            raise _rpc_error(exc, self.address, method) from None

    def _value(self, raw: Any, method: str, kind: type) -> Any:
        try:
            value = from_wire(raw)
        except ValueError as exc:
            raise TurnsError(f"the endpoint at {self.address} answered {method} with "
                             f"something turns cannot read: {exc}",
                             why="unreadable") from None
        if not isinstance(value, kind):
            raise TurnsError(f"the endpoint at {self.address} answered {method} with a "
                             f"{type(value).__name__}", why="unreadable")
        return value

    def refresh(self) -> dict[str, Any]:
        """Ask the endpoint for its `session` answer now (the session id follows a
        `/clear`). Raises `TurnsError`."""
        info = self._read(self._short, "session", READ_S)
        if not isinstance(info, dict):
            raise TurnsError(f"the endpoint at {self.address} answered session with "
                             f"{info!r}")
        self._info = info
        return self.info

    def facts(self) -> Facts:
        """One observation of the session. Raises `TurnsError`."""
        return self._value(self._read(self._reads, "facts", LIVE_READ_S), "facts", Facts)

    def relaunch_ask(self, session_id: str) -> float | None:
        """The epoch seconds of the person's standing relaunch request, or None.

        Names the session explicitly because an endpoint can move to another id.
        An unreachable or older endpoint raises `TurnsError`.
        """
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id is a non-empty string")
        answer = self._read(self._short, "relaunch.ask", READ_S, {"session_id": session_id})
        if isinstance(answer, dict) and "asked_at" in answer:
            at = answer["asked_at"]
            if at is None:
                return None
            if type(at) in (int, float) and 0 < at < math.inf:
                return float(at)
        raise TurnsError(f"the endpoint at {self.address} answered relaunch.ask "
                         "with something turns cannot read", why="unreadable")

    def agents(self) -> Agents:
        """The session's subagents as the harness records them. Raises `TurnsError`."""
        return self._value(self._read(self._reads, "agents", LIVE_READ_S), "agents",
                           Agents)

    def interactions(self) -> list[dict[str, Any]]:
        """The session's open permission prompts and questions."""
        answer = self._read(self._short, "interactions", READ_S, {})
        rows = answer.get("interactions") if isinstance(answer, dict) else None
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise TurnsError(f"the endpoint at {self.address} answered interactions "
                             "with something turns cannot read")
        return [dict(row) for row in rows]

    def answer_interaction(self, interaction: str, answer: dict[str, Any]) -> bool:
        """Answer one interaction; false when another answer won or it is closed."""
        if not isinstance(interaction, str) or not interaction:
            raise ValueError("interaction is a non-empty string")
        if not isinstance(answer, dict):
            raise TypeError("answer is an object")
        raw = self._read(self._short, "interaction.answer", READ_S,
                         {"interaction": interaction, **answer})
        if not isinstance(raw, dict) or not isinstance(raw.get("taken"), bool):
            raise TurnsError(f"the endpoint at {self.address} answered "
                             "interaction.answer with something turns cannot read")
        return raw["taken"]

    def chat(self, since: int = 0) -> dict[str, Any]:
        """Changed in-memory chat items after ``since``, and the cursor to read on from.

        ``more`` is true when the host had more than one answer carries: ``cursor`` is
        then the last carried item's, and a read from it goes on. A host from before
        ``more`` answers without it, which reads as false."""
        if isinstance(since, bool) or not isinstance(since, int) or since < 0:
            raise ValueError("since is a non-negative integer")
        answer = self._read(self._short, "chat", READ_S, {"since": since})
        items = answer.get("items") if isinstance(answer, dict) else None
        cursor = answer.get("cursor") if isinstance(answer, dict) else None
        if (not isinstance(items, list) or not all(isinstance(item, dict) for item in items)
                or isinstance(cursor, bool) or not isinstance(cursor, int)):
            raise TurnsError(f"the endpoint at {self.address} answered chat with "
                             "something turns cannot read")
        return {"items": [dict(item) for item in items], "cursor": cursor,
                "more": answer.get("more") is True,
                "turn_self_started": answer.get("turn_self_started") is True}

    def options(self) -> list[dict[str, Any]]:
        """The agent's mode, model and thought-level pickers, as it gave them."""
        answer = self._read(self._short, "options", READ_S, {})
        rows = answer.get("options") if isinstance(answer, dict) else None
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise TurnsError(f"the endpoint at {self.address} answered options with "
                             "something turns cannot read")
        return [dict(row) for row in rows]

    def option_set(self, config_id: str, value: Any) -> bool:
        """Set one offered option; false when it is no longer offered."""
        if not isinstance(config_id, str) or not config_id:
            raise ValueError("config_id is a non-empty string")
        answer = self._read(self._short, "options.set", READ_S,
                            {"config_id": config_id, "value": value})
        if not isinstance(answer, dict) or not isinstance(answer.get("taken"), bool):
            raise TurnsError(f"the endpoint at {self.address} answered options.set with "
                             "something turns cannot read")
        return answer["taken"]

    def cancel(self) -> str:
        """Cancel the running turn and no other, at once: ``sent``, or ``refused`` when
        no turn runs (one that ended first included). The turn ends ``aborted``, its
        deliveries with it. Raises `TurnsError`: the ``capability`` error on a session
        without ``cancel`` (on Claude Code, one whose runner is older)."""
        answer = self._read(self._short, "cancel", READ_S, {})
        result = answer.get("result") if isinstance(answer, dict) else None
        if result not in ("sent", "refused"):
            raise TurnsError(f"the endpoint at {self.address} answered cancel with "
                             "something turns cannot read")
        return result

    def turn_end(self, turn_id: str) -> bool:
        """Release one self-started turn Moxi cannot observe ending."""
        if not isinstance(turn_id, str) or not turn_id:
            raise ValueError("turn_id is a non-empty string")
        answer = self._read(self._short, "turn.end", READ_S, {"turn_id": turn_id})
        if not isinstance(answer, dict) or not isinstance(answer.get("taken"), bool):
            raise TurnsError(f"the endpoint at {self.address} answered turn.end with "
                             "something turns cannot read")
        return answer["taken"]

    def shells(self) -> dict[str, Any]:
        """A Codex host's running terminal tails from memory: `{entries, complete, at}`.
        Each entry is `{id, tail, tail_cut, tail_at}`. Raises `TurnsError`, including the
        `capability` error on a session without `shells`."""
        answer = self._read(self._short, "shells", READ_S, {})
        entries = answer.get("entries") if isinstance(answer, dict) else None
        complete = answer.get("complete") if isinstance(answer, dict) else None
        at = answer.get("at") if isinstance(answer, dict) else None
        if (not isinstance(entries, list) or not isinstance(complete, bool)
                or isinstance(at, bool) or not isinstance(at, (int, float))):
            raise TurnsError(f"the endpoint at {self.address} answered shells with "
                             "something turns cannot read")
        for entry in entries:
            if (not isinstance(entry, dict)
                    or set(entry) != {"id", "tail", "tail_cut", "tail_at"}
                    or not isinstance(entry.get("id"), str)
                    or not isinstance(entry.get("tail"), (str, type(None)))
                    or not isinstance(entry.get("tail_cut"), bool)
                    or isinstance(entry.get("tail_at"), bool)
                    or not isinstance(entry.get("tail_at"), (int, float, type(None)))):
                raise TurnsError(f"the endpoint at {self.address} answered shells with "
                                 "something turns cannot read")
        return {"entries": [dict(entry) for entry in entries], "complete": complete,
                "at": at}

    def put_in(self, text: str | None = None, *, ref: str | None = None,
               sender: str | None = None) -> PutIn:
        """Put `text` into the conversation a terminal host's tool shows, by the tool's
        own way in, under the caller's `ref` (at most 256 bytes as UTF-8). `taken`, or
        `refused` with its code and reason. With no text (and no ref) nothing goes in:
        `can`, or `refused` with the reason, and from interface 14 `sessions`, how many
        sessions the terminal holds open (None from an older host). `sender` names who the text is from, kept
        with the ref. Nothing is held and nothing runs out; `shown(ref)` says what became
        of it. Raises `TurnsError`: the `capability` error on a session without
        `put-in`."""
        if (text is None) != (ref is None):
            raise ValueError("put_in takes a text with its ref, or neither")
        params: dict[str, Any] = {}
        if text is not None:
            _check_text(text)
            params.update(text=text, ref=check_ref(ref))
        if sender is not None:
            if not isinstance(sender, str) or not sender:
                raise ValueError("sender is a non-empty string")
            params["sender"] = sender
        return self._value(self._read(self._short, "put_in", READ_S, params), "put_in",
                           PutIn)

    def shown(self, ref: str) -> Shown:
        """Whether the text put in under `ref` showed in the tool's conversation:
        `shown`, `refused` with its code and reason, `not-yet`, or `never-had-it` (the
        host then refuses `ref` for good). Raises `TurnsError`: the `capability` error on
        a session without `put-in`."""
        if check_ref(ref) is None:
            raise ValueError("ref is the put-in text's ref, a string")
        return self._value(self._read(self._short, "shown", READ_S, {"ref": ref}),
                           "shown", Shown)

    def env(self, names: Iterable[str]) -> dict[str, str | None]:
        """The values of the named variables in the session's own environment, None for
        one that is unset, read from the session's endpoint: on Claude Code the
        environment the session started with, on the Codex and OpenCode hosts the
        launch's. At most `ENV_MAX_NAMES` names, each `[A-Za-z_][A-Za-z0-9_]*`.
        Raises `TurnsError`: code -32602 for names the endpoint refuses, the
        `capability` error on a session without `environ`."""
        if isinstance(names, str):
            raise TypeError("names is an iterable of variable names, not one string")
        asked = list(names)
        raw = self._read(self._short, "environ", READ_S, {"names": asked})
        values = raw.get("values") if isinstance(raw, dict) else None
        if not isinstance(values, dict) or set(values) != set(asked) or not all(
                v is None or isinstance(v, str) for v in values.values()):
            # The answer is not echoed: it may hold a secret's value.
            raise TurnsError(f"the endpoint at {self.address} answered environ with "
                             "something turns cannot read")
        return dict(values)

    # -- invocations ------------------------------------------------------------------

    def report_accepted(self, invocation: str) -> dict[str, Any]:
        """Announce an accepted report for `invocation` to this session, the one that
        fired it. Answers `{state, end}`: `state` `in-flight` when the report may be
        posted, `ended` with the end it already had, or `unknown`. Raises `TurnsError`."""
        return self._invocation_call("report.accepted", {"invocation": invocation})

    def report_ended(self, invocation: str, end: str, reason: str | None = None, *,
                     by: str | None = None) -> dict[str, Any]:
        """Tell this session an end of `invocation`. Answers `{taken, state, end}`:
        `taken` true when this end is its end. Raises `TurnsError`."""
        return self._invocation_call("report.ended", {
            "invocation": invocation, "end": end, "reason": reason, "by": by})

    def launched(self, invocation: str, launch: str | None, *,
                 session_id: str | None = None) -> dict[str, Any]:
        """Tell this session the child of `invocation` was launched: its launch id and,
        when known, its session id, which this session's endpoint then watches.
        Answers `{taken, state, end}`. Raises `TurnsError`."""
        return self._invocation_call("launched", {
            "invocation": invocation, "launch": launch, "session_id": session_id})

    def renew_life(self, invocation: str, *, check_only: bool = False) -> dict[str, Any]:
        """Tell this session, the one that fired `invocation`, that the child's time limit
        started again: the life bound of the open, launched invocation counts its whole
        length again from now. Answers `{taken, state, end}`; `taken` false when there was
        no bound to move (in flight, ended, unknown, not launched, no bound). With
        `check_only` nothing moves: the answer alone says the endpoint takes this call.
        Raises `TurnsError`, with code -32601 from an endpoint older than the call."""
        params: dict[str, Any] = {"invocation": invocation}
        if check_only:
            params["check_only"] = True
        return self._invocation_call("invocation.renew_life", params)

    def register_invocation(self, invocation: str, child: str, *, hold: str = "none",
                            wait_s: float = 0.0, launch_s: float | None = None,
                            life_s: float | None = None,
                            lifetime: str = "until-report",
                            delivery: str = "while-running",
                            late_report: str = "at-once",
                            keep_open: bool = False,
                            lost_notice: str = "") -> dict[str, Any]:
        """Register `invocation` for `child` in this session, as a `Fired` answer does,
        for a firing made outside a prompt. Answers `{state, end}`. With `keep_open`, for
        a child that lives until its report, an invocation of the same child still
        `open` or `in-flight` is kept: nothing is registered or ended, and the answer is
        `{state: "owed", invocation}` with that invocation's id. `lost_notice`, when set,
        is the line this session is told in place of turns' own when the invocation ends
        with no report placed. Raises `TurnsError`."""
        params: dict[str, Any] = {
            "invocation": invocation, "child": child, "hold": hold, "wait_s": wait_s,
            "launch_s": launch_s, "life_s": life_s, "lifetime": lifetime,
            "delivery": delivery,
            "late_report": late_report}
        if keep_open:
            params["keep_open"] = True
        if lost_notice:
            params["lost_notice"] = lost_notice
        return self._invocation_call("invocation.register", params)

    def invocation(self, invocation: str) -> dict[str, Any]:
        """Read `invocation`'s state in this session, writing nothing. Answers `{state,
        end}`: `state` `open`, `in-flight`, `ended` (with its end) or `unknown`. Raises
        `TurnsError`."""
        return self._invocation_call("invocation", {"invocation": invocation})

    def report(self, text: str | None, *, finding: bool = False,
               topic: str | None = None, topics: str | None = None,
               done: bool = False) -> dict[str, Any]:
        """Hand this session's report to its endpoint, which keeps it for the check at
        the session's Stop. Answers `{held, reason, invocation}`: `held` true with
        `reason` the held answer (`report.HELD`, or `report.HELD_ONE_WORD` in a Claude
        Code fork; for the first report after a steer with `restart_limit`,
        `report.HELD_AFTER_PROMPT` or its one-word form), or, with `finding`, the sent
        answer; false with a refusal. A finding
        is unchecked and changes no candidate, tries or invocation state; it names its
        `topic` when the duty groups findings by topic. With no `text`, `topics` names
        the duty's topics (names separated by commas), and `topic` with `done` sends
        that topic's done line. Raises `TurnsError`."""
        if not isinstance(finding, bool) or not isinstance(done, bool):
            raise ValueError("finding and done are true or false")
        params: dict[str, Any] = {"finding": finding}
        if text is not None:
            params["text"] = text
        for key, value in (("topic", topic), ("topics", topics)):
            if value is not None:
                params[key] = value
        if done:
            params["done"] = True
        raw = self._read(self._short, "report", READ_S, params)
        if not isinstance(raw, dict) or not isinstance(raw.get("held"), bool):
            raise TurnsError(f"the endpoint at {self.address} answered report with "
                             f"{raw!r}", why="unreadable")
        return raw

    def _invocation_call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        raw = self._read(self._short, method, READ_S, params)
        if not isinstance(raw, dict) or not isinstance(raw.get("state"), str):
            raise TurnsError(f"the endpoint at {self.address} answered {method} with "
                             f"{raw!r}", why="unreadable")
        return raw

    def codex_limits(self, *, cached: bool = False,
                     timeout_s: float = READ_S) -> dict[str, Any]:
        """A Codex host's `usage.codex_limits`: `{payload, received_at}` read from its
        app-server now (`payload` null and a `reason` when it could not be), or with
        `cached` the last reading the host saw, `{payload, received_at, kind}`, each null
        before the first. Most callers want `moxi_turns.codex_rate_limits()`. Raises
        `TurnsError`: the `capability` error on a session without it."""
        params = {"cached": True} if cached else {}
        answer = self._read(self._short, "usage.codex_limits", timeout_s, params)
        if not isinstance(answer, dict) or not isinstance(answer.get("payload"),
                                                          (dict, type(None))):
            raise TurnsError(f"the endpoint at {self.address} answered "
                             f"usage.codex_limits with something turns cannot read")
        return answer

    def mcp_reload(self, *, timeout_s: float = MCP_RELOAD_S) -> dict[str, Any]:
        """A Codex host's `mcp.reload`: settle the MCP servers its launch rendered,
        reloading them once when one reads `failed`. Answers `{reloaded, servers}`,
        `servers` mapping each rendered server to the status it last read (null: never
        read, or unavailable). The host answers within its settle deadline, or twice
        that when the call waits behind a settle already past its first read, so the
        default `timeout_s` is above both. Raises `TurnsError`: the `capability` error on a
        session without `mcp-token`, or no answer within `timeout_s`."""
        answer = self._read(self._short, "mcp.reload", timeout_s, {})
        if (not isinstance(answer, dict) or not isinstance(answer.get("reloaded"), bool)
                or not isinstance(answer.get("servers"), dict)):
            raise TurnsError(f"the endpoint at {self.address} answered mcp.reload with "
                             f"{answer!r}")
        return answer

    # -- deliveries ---------------------------------------------------------------------

    def deliver(self, text: str, *, only_if_idle: bool = False,
                if_turn_number: int | None = None, refuse_draft: bool = False,
                refuse_agents: bool = False, ref: str | None = None,
                by: str | None = None, senders: Iterable[str] = (),
                keep: bool = False, report: str | None = None,
                report_kind: str = "report", invocation: str | None = None) -> Delivery:
        """Hand `text` to the session as the next input. `report` is the invocation id of
        a child's accepted report this text carries: the endpoint places it by that id
        (into the prompt holding for it) and may settle the delivery at once.
        `report_kind` is `report` or `finding` when `report` is set.
        `invocation`, on a reporting child that lives with its parent, is the invocation
        id of a later brief this text is: the endpoint puts the child's duty line ahead
        of it, and the duty moves to that invocation when its turn starts; a session
        that owes no report refuses it (invalid params). With `only_if_idle` it starts a
        turn only when none is open, and `if_turn_number`, `refuse_draft` and
        `refuse_agents` add their checks; without it those are a `ValueError`. `ref` is
        the caller's own name for the delivery (at most 256 bytes as UTF-8), echoed on
        its values and the turn notifications. `by` is the asking module's name and
        `senders` the names the text speaks for; the session's `prompt` listeners read
        them on the prompt the delivery raises (`delivery_by`, `delivery_senders`).
        `keep` (with a `ref`; the session must offer `keep`): turns keeps the delivery's
        end until `ack(ref)`, and its waits read that end even once the endpoint has
        ended. One `ref` holds one kept end: while a kept end of the session still holds
        `ref`, a `keep` under it raises `TurnsError` (invalid params) and nothing is
        handed in."""
        _check_text(text)
        ref = check_ref(ref)
        asker = _asker(by, senders)
        if not only_if_idle and (if_turn_number is not None or refuse_draft
                                 or refuse_agents):
            raise ValueError("if_turn_number, refuse_draft and refuse_agents are valid "
                             "only with only_if_idle=True")
        params: dict[str, Any] = {"text": text, **asker, **_kept_params(ref, keep=keep)}
        if only_if_idle:
            params.update(only_if_idle=True, if_turn_number=if_turn_number,
                          refuse_draft=refuse_draft, refuse_agents=refuse_agents)
        if report is not None:
            params["report"] = report
            params["report_kind"] = report_kind
        if invocation is not None:
            params["invocation"] = invocation
        return self._hand("deliver", params, ref, keep=keep)

    def steer(self, text: str, *, ref: str | None = None, by: str | None = None,
              senders: Iterable[str] = (), report: str | None = None,
              report_kind: str = "report", restart_limit: bool = False) -> Delivery:
        """Hand `text` into the turn now running. A session with no turn running refuses
        it `idle`. `by`, `senders` and `report` are as `deliver`'s. `restart_limit` says
        `text` is a prompt the person typed: a child session that still owes its parent a
        report has its run limit's whole seconds again from this steer, and reads one line
        saying so. The delivery's `limit_restarted` says whether they started again. It is
        for a child launched as a session of its own; in any other session, with no
        seconds limit, or where an endpoint is too old for it, the text goes in and
        nothing restarts. The answer to that child's next report asks it to search for the
        prompt first, whether or not the limit restarted."""
        _check_text(text)
        ref = check_ref(ref)
        params: dict[str, Any] = {"text": text, **_asker(by, senders)}
        if ref is not None:
            params["ref"] = ref
        if report is not None:
            params["report"] = report
            params["report_kind"] = report_kind
        if restart_limit:
            params["restart_limit"] = True
        return self._hand("steer", params, ref)

    def fork(self, text: str, *, by: str, ref: str | None = None, keep: bool = False,
             round_timeout_s: float | None = None, name: str | None = None,
             fresh: bool = False, report: dict | None = None,
             tools: tuple[str, ...] | list[str] | None = None,
             model: str | None = None) -> Delivery:
        """Start a fork of the session's main loop with `text` as its task, or a fresh
        subagent (`fresh`) with no context. `by` is the asking module's name. `name`
        labels the agent in the session's agent list. `report`, a child fork's check
        (a mapping with `invocation`, `fields`, `references`, `tries`, `nothing_found`,
        `deliver_nothing_found`, `cwd`), makes the endpoint check each round's answer
        before it is returned. The fork runs beside the main loop's turns, whatever turn
        runs. `wait_started` reads `Started` with the fork's `agent_id`; `wait_ended`
        reads `Ended` with the fork's answer, or `Lost` with a reason starting `denied`
        (the harness refused the fork) or `gone` (it went away with no answer). `keep` as
        `deliver`'s. `round_timeout_s`: how long the harness's half waits for the task's
        answer before the fork reads `Lost` `gone`; None for its default (120 s on Claude
        Code). An endpoint older than these options ignores them and keeps its defaults.
        Raises `TurnsError` with the `capability` code on a session that cannot fork."""
        _check_text(text)
        ref = check_ref(ref)
        if not isinstance(by, str) or not by:
            raise ValueError("by is the asking module's name, a non-empty string")
        params: dict[str, Any] = {"text": text, "by": by, **_kept_params(ref, keep=keep),
                                  **_round_params(round_timeout_s)}
        if name is not None:
            params["name"] = name
        if fresh:
            params["fresh"] = True
        if report is not None:
            params["report"] = report
        if tools:
            params["tools"] = list(tools)
        if model:
            params["model"] = model
        return self._hand("fork", params, ref, keep=keep)

    def fork_continue(self, delivery: str, text: str, *, ref: str | None = None,
                      keep: bool = False, round_timeout_s: float | None = None) -> Delivery:
        """Give the fork that `delivery` (its `fork`'s id or an earlier round's) started its
        next round, with `text` as the round's task. The fork must have answered: a new
        delivery whose `wait_started` reads `Started` with the fork's `agent_id` once the
        round went in, and `wait_ended` reads `Ended` with the round's answer. It reads
        `Lost` with a reason starting `gone` when the endpoint knows no such fork, the
        fork never started or its round was lost, or the fork went away with no answer,
        and `denied` while a round of the fork is still open. Its asker is the fork's.
        `keep` as `deliver`'s, and `round_timeout_s` as `fork`'s, for this round. Raises
        `TurnsError` with the `capability` code on a session that cannot fork."""
        if not isinstance(delivery, str) or not delivery:
            raise ValueError("delivery is the fork's delivery id, a non-empty string")
        _check_text(text)
        ref = check_ref(ref)
        params: dict[str, Any] = {"delivery": delivery, "text": text,
                                  **_kept_params(ref, keep=keep),
                                  **_round_params(round_timeout_s)}
        return self._hand("fork.continue", params, ref, keep=keep)

    def _hand(self, method: str, params: dict[str, Any], ref: str | None, *,
              keep: bool = False) -> Delivery:
        try:
            client = self._short.get()
            # An endpoint that does not offer `keep` would ignore it and keep nothing.
            if keep and "keep" not in (self._capabilities or ()):
                raise _lacks("keep")
            answer = _call(client, method, params, READ_S)
        except _NotWritten as exc:
            log.info("%s was never written: %s", method, exc.error)
            return Delivery(self, None, ref, known=Refused(REFUSED_GONE))
        except _Unanswered as exc:
            log.info("%s was written and not answered: %s; its outcome is unknown", method,
                     exc.cause)
            return Delivery(self, None, ref, via=exc.client)
        except ipc.RpcError as exc:
            if exc.code == ERROR_GONE:
                return Delivery(self, None, ref, known=Refused(REFUSED_GONE))
            raise _rpc_error(exc, self.address, method) from None
        if not isinstance(answer, dict) or not isinstance(answer.get("delivery"), str):
            raise TurnsError(f"the endpoint at {self.address} answered {method} with "
                             f"{answer!r}")
        known = None
        if answer.get("result") is not None:
            known = self._value(answer["result"], method, (Refused, Lost, Started, Ended))
        return Delivery(self, answer["delivery"], answer.get("ref", ref), known=known,
                        limit_restarted=answer.get("limit_restarted") is True)

    def ack(self, ref: str) -> bool:
        """Done with the kept end of `ref` (a delivery asked with `keep`): turns removes
        it, the session's earlier endpoints' included. True when one was removed; an
        ack of a ref with no kept end does nothing, so a second ack is harmless. Ack
        only once the delivery has settled: one still open when acked is kept when it
        settles. For an endpoint that is gone, the library removes the end from turns'
        state folder itself. Raises `TurnsError` when the endpoint got the ack and did
        not answer; asking again is safe."""
        ref = check_ref(ref)
        if ref is None:
            raise ValueError("ref is the kept delivery's ref, a string")
        try:
            client = self._short.get()
            if "keep" not in (self._capabilities or ()):
                # An endpoint older than `keep` kept nothing; the state folder may hold
                # an earlier endpoint's end of this session.
                return self._remove_kept(ref)
            answer = _call(client, "ack", {"ref": ref}, READ_S)
        except _NotWritten as exc:
            if exc.not_serving:
                return self._remove_kept(ref)
            raise exc.error from None
        except _Unanswered as exc:
            raise TurnsError(f"the endpoint at {self.address} did not answer ack: "
                             f"{exc.cause}") from None
        except ipc.RpcError as exc:
            if exc.code == ERROR_GONE:
                return self._remove_kept(ref)
            raise _rpc_error(exc, self.address, "ack") from None
        return bool(isinstance(answer, dict) and answer.get("removed"))

    def _who(self) -> dict[str, Any]:
        """The kept ends' names for this session: its ids and its endpoint's name."""
        ids = (self.session_id, *(self._info.get("earlier") or ()))
        harness, nonce = self._info.get("harness"), self._info.get("nonce")
        endpoint = (protocol.endpoint_name(harness, nonce)
                    if isinstance(harness, str) and isinstance(nonce, str) else None)
        return {"session_ids": tuple(i for i in ids if isinstance(i, str)),
                "endpoint": endpoint}

    def _remove_kept(self, ref: str) -> bool:
        return turns_kept.remove(ref, **self._who())

    def _kept(self, ref: str | None, until: str, delivery: str | None = None):
        """The kept end of `ref` in turns' state folder as a value, or None: for a wait
        whose endpoint is gone. With `delivery`, only that delivery's."""
        if ref is None:
            return None
        record = turns_kept.find(ref, **self._who())
        if record is None or (delivery is not None and record.get("delivery") != delivery):
            return None
        return _kept_value(record, until)

    # -- commands -----------------------------------------------------------------------

    def command(self, name: str, *, if_turn_number: int | None = None,
                timeout_s: float | None = None,
                stop_shells: bool = False) -> Ran | Refused | Failed:
        """Run `clear`, `exit` or `compact`; `timeout_s` bounds this call's wait for the
        harness to settle it (None: 30 s for `clear` and `exit`, 330 s for `compact`,
        plus 10 s with `stop_shells`). A call that stops waiting first reads `Failed`,
        and the command may still run.

        `stop_shells` (with `clear` or `compact` only) stops the session's background
        shells once the command has taken effect; `Ran.shells` reports them.

        `exit` reads `Ran` only once the harness process is gone: when the harness's
        gate passes it the endpoint answers `passed`, and this watches the process
        `pid` names (its identity taken before the request, so a reused pid cannot stand
        in for it) and answers `Ran` once it has ended, or `Failed("not-exited")` when
        it still runs after `EXIT_BOUND_S`. That `Ran` keeps the exit's `warning`, if
        any."""
        if name not in COMMANDS:
            raise ValueError("a command is one of " + ", ".join(COMMANDS))
        if stop_shells and name == "exit":
            raise ValueError("stop_shells is valid with clear and compact only")
        if timeout_s is None:
            timeout_s = COMMAND_WAIT_S[name] + (STOP_SHELLS_WAIT_S if stop_shells else 0)
        params: dict[str, Any] = {"name": name, "if_turn_number": if_turn_number,
                                  "timeout_ms": _ms(timeout_s)}
        if stop_shells:
            params["stop_shells"] = True
        proc_id, watched = None, False
        if name == "exit" and isinstance(self.pid, int) and self.pid > 0:
            from moxi import proc

            proc_id, watched = proc.identity(self.pid), True
        try:
            client, _, _ = _connect(self.address)
        except _NotWritten as exc:
            log.info("command %s was never written: %s", name, exc.error)
            return Refused(REFUSED_GONE)
        try:
            answer = _call(client, "command", params, timeout_s + READ_S)
        except _Unanswered as exc:
            log.info("command %s was written and not answered: %s; it may still run",
                     name, exc.cause)
            return Failed(FAILED_UNANSWERED)
        except ipc.RpcError as exc:
            if exc.code == ERROR_GONE:
                return Refused(REFUSED_GONE)
            raise _rpc_error(exc, self.address, "command") from None
        finally:
            client.close()
        if not isinstance(answer, dict):
            raise TurnsError(f"the endpoint at {self.address} answered command with "
                             f"{answer!r}")
        result = self._value(answer.get("result"), "command", (Ran, Refused, Failed, Passed))
        if not isinstance(result, Passed):
            return result
        if watched and _exited(proc_id, EXIT_BOUND_S):
            return Ran(None, warning=result.warning)
        return Failed(NOT_EXITED)

    # -- watching and the stop handler --------------------------------------------------

    def watch(self, *, stream: bool = False) -> Watch:
        """Watch the session: `.facts` as of the subscription, then iterate every
        `Ready`, `TurnStarted`, `TurnSteered` and `TurnEnded` as it happens, and one
        `Gone` at the end. No event falls between the facts and the first one. Raises
        `TurnsError` when the watch cannot start.

        With `stream`, on a session that offers `reply-stream`, the watch also gets
        `ReplyText` as the main loop's answer is written and `ReplyTool` as a tool
        starts, and `.reply` holds the open turn's text streamed so far. The harness streams
        only while a watch asks for it, so a first such watch that comes mid-turn misses
        what the turn wrote before it, and `.reply` is None. On a session without it
        (an older endpoint or runner) the watch goes on as without `stream`, and
        `.streams` is False and says so."""
        try:
            client, agreed, _ = _connect(self.address)
        except _NotWritten as exc:
            raise exc.error from None
        can_stream = stream and "reply-stream" in agreed.capabilities
        if stream and not can_stream:
            log.info("the session at %s does not offer reply-stream; the watch goes on "
                     "without the reply's text", self.address)
        try:
            answer = _call(client, "watch", {"stream": True} if can_stream else None,
                           LIVE_READ_S)
            if not isinstance(answer, dict):
                raise TurnsError(f"the endpoint at {self.address} answered watch with "
                                 f"{answer!r}", why="unreadable")
            facts = self._value(answer.get("facts"), "watch", Facts)
            streams = can_stream and answer.get("stream") is True
            reply = _reply_so_far(answer.get("reply")) if streams else None
        except _Unanswered as exc:
            client.close()
            raise TurnsError(f"the endpoint at {self.address} did not answer watch: "
                             f"{exc.cause}", why=_why_lost(exc.cause)) from None
        except ipc.RpcError as exc:
            client.close()
            raise _rpc_error(exc, self.address, "watch") from None
        except BaseException:
            client.close()
            raise
        return Watch(client, facts, streams=streams, reply=reply)

    def handle_stops(self, on_stop: Callable[[StopFacts], str | None]) -> StopHandler:
        """Become the session's one stop handler: `on_stop` is asked at each Stop of the
        main loop, and a non-empty string it returns holds the turn open with that text
        as the reason. Raises `TurnsError` when the endpoint cannot be reached, does not
        offer `stop-handler`, or another connection already handles its stops (`code`
        1003)."""
        try:
            client, _, _ = _connect(self.address)
        except _NotWritten as exc:
            raise exc.error from None
        try:
            _call(client, "stops.handle", None, READ_S)
        except _Unanswered as exc:
            client.close()
            raise TurnsError(f"the endpoint at {self.address} did not answer "
                             f"stops.handle: {exc.cause}") from None
        except ipc.RpcError as exc:
            client.close()
            raise _rpc_error(exc, self.address, "stops.handle") from None
        return StopHandler(client, on_stop)


def _round_params(round_timeout_s: float | None) -> dict[str, Any]:
    """The `round_timeout_ms` param of a fork or a round, when its asker set one."""
    if round_timeout_s is None:
        return {}
    if (isinstance(round_timeout_s, bool) or not isinstance(round_timeout_s, (int, float))
            or not math.isfinite(round_timeout_s) or round_timeout_s <= 0):
        raise ValueError("round_timeout_s is a number of seconds above 0, or None")
    return {"round_timeout_ms": max(1, round(round_timeout_s * 1000))}


def _kept_params(ref: str | None, *, keep: bool) -> dict[str, Any]:
    """The `ref` and `keep` params of a hand-in. `keep` needs a `ref`."""
    if keep and ref is None:
        raise ValueError("keep needs a ref: a kept end is read and acked by its ref")
    params: dict[str, Any] = {} if ref is None else {"ref": ref}
    if keep:
        params["keep"] = True
    return params


def _lacks(capability: str) -> TurnsError:
    return TurnsError(f"this session does not offer {capability}", code=ERROR_CAPABILITY,
                      data={"capability": capability})


def _kept_value(record: dict[str, Any], until: str):
    """A kept end's value until `started` or `ended`, or None when it does not read."""
    try:
        value = from_wire(record.get(until))
    except ValueError:
        return None
    return value if isinstance(value, (Started, Ended, Refused, Lost)) else None


def _check_text(text: Any) -> None:
    if not isinstance(text, str) or not text:
        raise ValueError("text is a non-empty string")


def _asker(by: str | None, senders: Iterable[str]) -> dict[str, Any]:
    """A delivery's `by` and `senders` params, each left out when not given. Raises
    `ValueError` on an empty or non-string name."""
    params: dict[str, Any] = {}
    if by is not None:
        if not isinstance(by, str) or not by:
            raise ValueError("by is a non-empty string")
        params["by"] = by
    if isinstance(senders, str):
        raise ValueError("senders is a list of names, not one string")
    names = list(senders)
    if not all(isinstance(n, str) and n for n in names):
        raise ValueError("senders are non-empty strings")
    if names:
        params["senders"] = names
    return params


def _exited(proc_id: Any, bound: float) -> bool:
    """True once the process `proc_id` names has ended, polled through `moxi.proc` for
    up to `bound` seconds. A process already gone when its identity was taken (None)
    has ended."""
    if proc_id is None:
        return True
    from moxi import proc

    deadline = time.monotonic() + bound
    while proc.alive(proc_id):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


class Delivery:
    """One text handed to turns.

    `id` is the id turns minted. It is None when the endpoint could not be reached (both
    waits then read `Refused("gone")`) and when the hand-in was written and its answer
    never came: the outcome is unknown, and the first wait looks the delivery up by its
    `ref` and sets `id` when the endpoint has it. `ref` is the caller's ref.
    `limit_restarted` is True when a steer asked with `restart_limit` started the child's
    run limit again as it was admitted; False for every other delivery, and when the
    answer never came.
    """

    def __init__(self, session: Session, delivery_id: str | None, ref: str | None = None,
                 *, known: Any = None, via: ipc.Client | None = None,
                 limit_restarted: bool = False):
        self.limit_restarted = limit_restarted
        self.session = session
        self.id = delivery_id
        self.ref = ref
        self._known = known
        self._via = via
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return f"Delivery({self.id!r}, ref={self.ref!r})"

    def wait_started(self, timeout_s: float | None) -> Started | Refused | Lost:
        """The delivery's start: `Started`, or why it did not start. Raises
        `TimeoutError` when `timeout_s` passes first; a later wait asks again."""
        return self._wait("started", timeout_s)

    def wait_ended(self, timeout_s: float | None) -> Ended | Refused | Lost:
        """The end of the turn that took the delivery: `Ended`, or why there is none.
        Raises `TimeoutError` when `timeout_s` passes first."""
        return self._wait("ended", timeout_s)

    def _wait(self, until: str, timeout: float | None):
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._lock:
            if self._known is not None:
                return self._known
            if self.id is None:
                value = self._resolve(until, deadline)
                if value is not None:
                    return value
        return self._wait_id(until, deadline)

    def _left(self, deadline: float | None) -> float | None:
        return None if deadline is None else max(deadline - time.monotonic(), 0.0)

    def _timed_out(self, until: str, deadline: float | None) -> TimeoutError:
        what = self.id if self.id is not None else f"with ref {self.ref!r}"
        return TimeoutError(
            f"delivery {what} has not {until} in the time given")  # noqa: MX7 -- until is a word

    def _resolve(self, until: str, deadline: float | None):
        """Look an unanswered hand-in up by its `ref`. Sets `id` when the endpoint has the
        delivery, and returns its value when settled, None when it is still pending (the
        wait then goes on by id). Settles the delivery as `known` when there is nothing to
        wait for. Raises `TimeoutError` when the deadline passes with the outcome still
        unknown, and at once with no deadline when a connection cannot be made."""
        if self.ref is None:
            self._known = Lost(LOST_UNANSWERED)
            return self._known
        params = {"ref": self.ref, "until": until, "timeout_ms": 0}
        client = self._via
        while True:
            if client is None or not _is_open(client):
                # The connection the request went on has closed: the endpoint has
                # recorded the delivery or never will, so a new one may ask.
                try:
                    client = self.session._short.get()
                except _NotWritten as exc:
                    if exc.not_serving:
                        kept = self.session._kept(self.ref, until)
                        if kept is not None:
                            self.id = kept.delivery
                            return kept
                        self._known = Lost(LOST_UNANSWERED, ref=self.ref)
                        return self._known
                    # With no deadline a wait that cannot connect would ask again
                    # forever; it hands the caller a TimeoutError to decide on instead.
                    if deadline is None or time.monotonic() >= deadline:
                        raise self._timed_out(until, deadline) from None
                    time.sleep(0.05)
                    continue
                self._via = client
            left = self._left(deadline)
            try:
                answer = _call(client, "wait", params,
                               READ_S if left is None else min(READ_S, max(left, 0.05)))
            except _Unanswered:
                if deadline is not None and time.monotonic() >= deadline:
                    raise self._timed_out(until, deadline) from None
                continue
            except ipc.RpcError as exc:
                if exc.code == ERROR_GONE:
                    kept = self.session._kept(self.ref, until)
                    if kept is not None:
                        self.id = kept.delivery
                        return kept
                    self._known = Lost(f"{REFUSED_GONE}: {exc.message}", ref=self.ref)
                    return self._known
                raise _rpc_error(exc, self.session.address, "wait") from None
            if not isinstance(answer, dict):
                raise TurnsError(f"the endpoint at {self.session.address} answered wait "
                                 f"with {answer!r}")
            found = answer.get("delivery")
            if isinstance(found, str):
                self.id = found
                self._via = None
            if answer.get("pending"):
                if self.id is None:
                    raise TurnsError(f"the endpoint at {self.session.address} answered a "
                                     f"look-up by ref pending with no delivery")
                return None
            value = self.session._value(answer.get("result"), "wait",
                                        (Started, Ended, Refused, Lost))
            if self.id is None:
                # No delivery carries the ref: the request never reached the record.
                self._known = value
            return value

    def _wait_id(self, until: str, deadline: float | None):
        """Wait by id on a connection of its own. A connection that closes while the
        endpoint lives is replaced once. `Lost` `unanswered` only when nothing listens at
        the address; any other connect that fails is tried again until the deadline, then
        raises `TimeoutError` (at once with no deadline), as `_resolve` does."""
        reconnected = False
        while True:
            try:
                client, _, _ = _connect(self.session.address)
            except _NotWritten as exc:
                if exc.not_serving:
                    kept = self.session._kept(self.ref, until, self.id)
                    return kept if kept is not None else Lost(
                        LOST_UNANSWERED, delivery=self.id, ref=self.ref)
                # The endpoint listens but did not get through the hello or `session`:
                # that says nothing of a delivery an earlier call recorded. An endpoint
                # that is ending stops listening soon, and the next connect says so.
                if deadline is None or time.monotonic() >= deadline:
                    raise self._timed_out(until, deadline) from None
                time.sleep(0.05)
                continue
            left = self._left(deadline)
            try:
                answer = _call(client, "wait", {"delivery": self.id, "until": until,
                                                "timeout_ms": _ms(left)},
                               _plus(left, READ_S))
            except _Unanswered as exc:
                if isinstance(exc.cause, ipc.Timeout) or reconnected:
                    raise self._timed_out(until, deadline) from None
                reconnected = True
                continue
            except ipc.RpcError as exc:
                if exc.code == ERROR_GONE:
                    kept = self.session._kept(self.ref, until, self.id)
                    return kept if kept is not None else Lost(
                        f"{REFUSED_GONE}: {exc.message}", delivery=self.id, ref=self.ref)
                raise _rpc_error(exc, self.session.address, "wait") from None
            finally:
                client.close()
            if not isinstance(answer, dict):
                raise TurnsError(f"the endpoint at {self.session.address} answered wait "
                                 f"with {answer!r}")
            if answer.get("pending"):
                raise self._timed_out(until, deadline)
            return self.session._value(answer.get("result"), "wait",
                                       (Started, Ended, Refused, Lost))


def _reply_so_far(raw: Any) -> ReplyText | None:
    """A watch answer's `reply`: the open turn's streamed text so far, or None."""
    if not isinstance(raw, dict):
        return None
    try:
        reply = from_notification(ReplyText.METHOD, raw)
    except ValueError:
        return None
    return reply if isinstance(reply.text, str) else None


class Watch:
    """A session watched: `facts` as of the subscription, then iterate the events. The
    iteration ends after one `Gone`: the endpoint's own `session.gone`, or one this
    makes when the connection ends without it. `close()` stops watching.

    `streams` says whether the watch gets the reply stream (`ReplyText`, `ReplyTool`);
    `reply` is the open turn's text as streamed before the subscription, or None. The
    stream starts when the first watch asks for it: text written before that isn't
    given, in neither `reply` nor an event, and `TurnEnded` carries no text. The stream
    carries the whole turn's text, while a delivery's `Ended.answer` holds only the text
    after its last tool call; text before and after a tool call joins with no space, so
    a reader puts the break at the `ReplyTool`. The last tenth of a second of a
    cancelled turn's text can be missing from the stream."""

    def __init__(self, client: ipc.Client, facts: Facts, *, streams: bool = False,
                 reply: ReplyText | None = None):
        self.facts = facts
        self.streams = streams
        self.reply = reply
        self._client = client
        self._closed = False

    def __iter__(self) -> Iterator:
        try:
            for method, params in self._client.notifications():
                try:
                    event = from_notification(method, params)
                except ValueError as exc:
                    log.info("a watch skipped a notification it cannot read: %s", exc)
                    continue
                yield event
                if isinstance(event, Gone):
                    return
            if not self._closed:
                yield Gone("the endpoint went away")
        finally:
            self._client.close()

    def __enter__(self) -> Watch:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._closed = True
        self._client.close()


class StopHandler:
    """The session's stop handler. `close()` gives the slot up."""

    def __init__(self, client: ipc.Client, on_stop: Callable[[StopFacts], str | None]):
        self._client = client
        self._on_stop = on_stop
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="turns-stop-handler")
        self._thread.start()

    @property
    def closed(self) -> bool:
        return self._closed.is_set()

    def _run(self) -> None:
        try:
            for method, params in self._client.notifications():
                if method != protocol.STOP_ASKED or not isinstance(params, dict):
                    continue
                self._answer(params.get("ask"), params.get("facts"))
        finally:
            self._closed.set()
            self._client.close()

    def _answer(self, ask: Any, raw: Any) -> None:
        try:
            facts = from_wire(raw)
            reason = self._on_stop(facts)
        except Exception as exc:  # noqa: BLE001 - a broken handler lets the turn end
            log.warning("on_stop raised %s: %s; the turn ends", type(exc).__name__, exc)
            reason = None
        if not isinstance(reason, str) or not reason:
            reason = None
        try:
            answer = self._client.call("stops.answer", {"ask": ask, "reason": reason},
                                       timeout_s=READ_S)
        except ipc.RpcError as exc:
            log.warning("the endpoint refused the answer to Stop %s: %s", ask, exc)
            return
        except (ipc.IpcError, OSError) as exc:
            log.warning("the answer to Stop %s went unanswered (%s): whether it was taken "
                        "is unknown", ask, exc)
            return
        if isinstance(answer, dict) and answer.get("taken") is False:
            log.info("the answer to Stop %s came too late: the turn ended", ask)

    def close(self) -> None:
        self._client.close()
        if threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)


# -- finding ------------------------------------------------------------------------------


def _candidates() -> list[tuple[Path, dict[str, Any], int]]:
    """Every endpoint directory with a readable `hello.json`, newest first: version 2's
    under `v2/`, and version 1's directly under the runtime directory, each with its
    version. A version 2 directory with no readable `hello.json` is an endpoint
    starting, or one that ended before it opened, which `protocol.sweep_unopened`
    clears. On Windows a life lock file left with no directory goes too
    (`protocol.sweep_lone_locks`)."""
    root = runtime_dir()
    protocol.sweep_lone_locks(root)
    found = []
    for endpoint_dir in protocol.v2_endpoint_dirs(root):
        hello = protocol.read_hello(endpoint_dir)
        if hello is not None:
            found.append((endpoint_dir, hello, 2))
        elif protocol.sweep_unopened(endpoint_dir) != protocol.SWEPT_LIVE:
            log.info("swept the unopened endpoint directory %s", endpoint_dir)
    for endpoint_dir in protocol.v1_endpoint_dirs(root):
        hello = protocol.read_hello(endpoint_dir)
        if hello is not None:
            found.append((endpoint_dir, hello, 1))

    def started(item) -> float:
        value = item[1].get("started")
        return value if isinstance(value, (int, float)) else 0

    found.sort(key=started, reverse=True)
    return found


def _probe(endpoint_dir: Path, hello: dict[str, Any]) -> Session | None:
    """The version 2 endpoint in `directory` as a `Session`, when a connection to its
    address passes the hello and `session`. When the connect fails, the directory is
    cleared on the word of its life lock or of `moxi.ipc.sweep` (`protocol.sweep`). Raises `VersionError` when the endpoint refuses
    this library's versions."""
    address = hello.get("address")
    if not isinstance(address, str) or not address:
        return None
    try:
        client, agreed, info = _connect(address)
    except _NotWritten as exc:
        if isinstance(exc.error, VersionError):
            raise exc.error from None
        if exc.connect:
            verdict = protocol.sweep(endpoint_dir, address)
            if verdict != protocol.SWEPT_LIVE:
                log.info("swept the dead endpoint directory %s", endpoint_dir)
        return None
    client.close()
    session = Session(address, info, endpoint_dir=endpoint_dir)
    session._capabilities = frozenset(agreed.capabilities)
    return session


def _names(info: dict[str, Any], session_id: str) -> bool:
    return (info.get("session_id") == session_id
            or session_id in (info.get("earlier") or ()))


def _probe_listed(endpoint_dir: Path, hello: dict[str, Any]) -> Session | None:
    """`_probe`, with an endpoint that refuses this library's versions logged and left
    out."""
    try:
        return _probe(endpoint_dir, hello)
    except VersionError as exc:
        log.info("%s", exc)
        return None


def _close_found(future: concurrent.futures.Future) -> None:
    if not future.cancelled() and future.exception() is None:
        session = future.result()
        if session is not None:
            session.close()


def sessions() -> list[Session]:
    """Every live version 2 endpoint, newest first. Dead ones are swept; version 1
    directories are left alone and not listed.

    The endpoints are probed at the same time, up to `_PROBE_WORKERS` at once, so up
    to that many that accept a connection and never answer their hello hold the call
    for one bound together; each further `_PROBE_WORKERS` of them adds a bound. Every
    probe has ended, and its connection closed, when this returns. A probe that raised
    raises here once all have ended, the newest endpoint's first, and the sessions found
    are closed. An interrupt leaves the probes under way to end within their bounds,
    closing what they find."""
    wanted = [(endpoint_dir, hello) for endpoint_dir, hello, version in _candidates()
              if version == 2]
    if not wanted:
        return []
    pool = concurrent.futures.ThreadPoolExecutor(
        max_workers=min(_PROBE_WORKERS, len(wanted)), thread_name_prefix="turns-probe")
    futures: list[concurrent.futures.Future] = []
    try:
        for endpoint_dir, hello in wanted:
            futures.append(pool.submit(_probe_listed, endpoint_dir, hello))
        concurrent.futures.wait(futures)
    except BaseException:
        # Interrupted: drop the probes not yet begun, and close each session found,
        # now or when its probe ends.
        pool.shutdown(wait=False, cancel_futures=True)
        for future in futures:
            future.add_done_callback(_close_found)
        raise
    pool.shutdown(wait=True)
    out: list[Session] = []
    failure: BaseException | None = None
    for future in futures:
        try:
            session = future.result()
        except BaseException as exc:  # noqa: BLE001 - raised below, in the endpoints' order
            failure = failure or exc
            continue
        if session is not None:
            out.append(session)
    if failure is not None:
        for session in out:
            session.close()
        raise failure
    return out


def _distance_below(ancestor_pid: int, pid: int, proc: ProcView) -> int | None:
    """The positive number of parent steps from `pid` to `ancestor_pid`, or None."""
    for distance, ancestor in enumerate(proc.ancestry(pid)):
        if ancestor == ancestor_pid:
            return distance or None
    return None


def find(*, session_id: str | None = None, pid: int | None = None,
         harness_pid: int | None = None, descendant_of_pid: int | None = None,
         proc: ProcView | None = None) -> Session | None:
    """The live endpoint of a session, or None.

    `session_id` matches an endpoint's current session id, or else an earlier id of the
    same launch. `pid` matches the harness process or any process under it: the walk goes
    up from `pid`, and the nearest harness process met wins. `harness_pid` matches only
    the endpoint whose harness process is that pid, without walking its ancestors.
    `descendant_of_pid` matches a harness below that process, at any depth, nearest
    first; it never matches the process itself, an ancestor or a sibling. Give exactly
    one lookup. The match counts only when the endpoint answers and its answer still
    names it. A live version 1 endpoint that is the best match raises `VersionError`.
    """
    if sum(value is not None for value in (
            session_id, pid, harness_pid, descendant_of_pid)) != 1:
        raise TypeError("find() takes exactly one of session_id=, pid=, harness_pid= or "
                        "descendant_of_pid=")
    candidates = _candidates()
    proc_view = proc or DEFAULT_PROC
    if session_id is not None:
        current = [c for c in candidates if c[1].get("session_id") == session_id]
        earlier = [c for c in candidates
                   if session_id in (c[1].get("earlier") or ()) and c not in current]
        order = current + earlier
    elif harness_pid is not None:
        order = [c for c in candidates if c[1].get("pid") == harness_pid]
    elif descendant_of_pid is not None:
        below = []
        for position, candidate in enumerate(candidates):
            candidate_pid = candidate[1].get("pid")
            distance = (_distance_below(descendant_of_pid, candidate_pid, proc_view)
                        if isinstance(candidate_pid, int) else None)
            if distance is not None:
                below.append((distance, position, candidate))
        order = [candidate for _, _, candidate in sorted(below)]
    else:
        by_pid: dict[int, list] = {}
        for c in candidates:
            if isinstance(c[1].get("pid"), int):
                by_pid.setdefault(c[1]["pid"], []).append(c)
        order = []
        for ancestor in proc_view.ancestry(pid):
            order.extend(by_pid.get(ancestor, ()))
    for endpoint_dir, hello, version in order:
        if version == 1:
            answer = protocol.v1_hello(endpoint_dir)
            if answer is None:
                continue
            if session_id is not None and not _names(answer, session_id):
                continue
            if harness_pid is not None and answer.get("pid") != harness_pid:
                continue
            answer_pid = answer.get("pid")
            if (descendant_of_pid is not None
                    and (not isinstance(answer_pid, int)
                         or _distance_below(descendant_of_pid, answer_pid,
                                            proc_view) is None)):
                continue
            raise _v1_error(endpoint_dir)
        session = _probe(endpoint_dir, hello)
        if session is None:
            continue
        if session_id is not None and not _names(session._info, session_id):
            session.close()
            continue
        if harness_pid is not None and session.pid != harness_pid:
            session.close()
            continue
        if (descendant_of_pid is not None
                and _distance_below(descendant_of_pid, session.pid, proc_view) is None):
            session.close()
            continue
        return session
    return None


def wait_ready(*, session_id: str | None = None, pid: int | None = None,
               harness_pid: int | None = None, descendant_of_pid: int | None = None,
               timeout_s: float,
               proc: ProcView | None = None) -> Session:
    """The `Session` once an endpoint names the session and its `facts().ready` is set:
    the session started, resumed, was cleared or compacted. Polls `find` every 100 ms,
    backing off to 1 s, and reads `ready` from the facts, so a Ready raised before this
    looked is not missed. Raises `TimeoutError` when `timeout_s` passes first, and
    `VersionError` as `find` does. The lookup arguments have the same meaning and
    exactly-one rule as `find`."""
    if sum(value is not None for value in (
            session_id, pid, harness_pid, descendant_of_pid)) != 1:
        raise TypeError("wait_ready() takes exactly one of session_id=, pid=, "
                        "harness_pid= or descendant_of_pid=")
    deadline = time.monotonic() + timeout_s
    delay = 0.1
    while True:
        session = find(session_id=session_id, pid=pid, harness_pid=harness_pid,
                       descendant_of_pid=descendant_of_pid, proc=proc)
        if session is not None:
            try:
                facts = session.facts()
                if facts.ready is not None and facts.session_id is not None:
                    session._info["session_id"] = facts.session_id
                    return session
            except TurnsError as exc:
                log.debug("wait_ready read no facts yet: %s", exc)
            session.close()
        left = deadline - time.monotonic()
        if left <= 0:
            if session_id is not None:
                who = f"session {session_id}"
            elif harness_pid is not None:
                who = f"harness pid {harness_pid}"
            elif descendant_of_pid is not None:
                who = f"a harness below pid {descendant_of_pid}"
            else:
                who = f"pid {pid}"
            raise TimeoutError(f"no ready endpoint for {who} in {timeout_s} s")
        time.sleep(min(delay, left))
        delay = min(delay * 2, 1.0)


def wait_ref(ref: str, *, session_id: str, until: str = "ended",
             timeout_s: float | None = None) -> Started | Ended | Refused | Lost:
    """The value of the newest delivery to session `session_id` carrying `ref`, for a
    caller that holds no `Delivery` for it (a process that took over another's work).
    With a live endpoint it waits as `Delivery.wait_started` or `wait_ended` would; with
    none, it reads the kept end turns holds for `ref`. With no delivery carrying `ref` and
    no kept end of it, `Lost` with a reason starting `unknown delivery`. Raises
    `TimeoutError` as the `Delivery` waits do, and `VersionError` as `find` does."""
    ref = check_ref(ref)
    if ref is None:
        raise ValueError("ref is the delivery's ref, a string")
    if until not in ("started", "ended"):
        raise ValueError('until is "started" or "ended"')
    session = find(session_id=session_id)
    if session is None:
        record = turns_kept.find(ref, session_ids=(session_id,))
        value = None if record is None else _kept_value(record, until)
        if value is not None:
            return value
        return Lost(f"{LOST_UNKNOWN}: no live endpoint of session {session_id}, and no "
                    "kept end carries this ref", ref=ref)
    with session:
        return Delivery(session, None, ref)._wait(until, timeout_s)


def ack(ref: str, *, session_id: str) -> bool:
    """`Session.ack(ref)` on session `session_id`'s live endpoint, or, with none, on
    turns' state folder: the kept end of `ref` is removed. True when one was removed."""
    ref = check_ref(ref)
    if ref is None:
        raise ValueError("ref is the kept delivery's ref, a string")
    session = find(session_id=session_id)
    if session is None:
        return turns_kept.remove(ref, session_ids=(session_id,))
    with session:
        return session.ack(ref)


def kept_report(invocation: str, *, session_id: str) -> dict[str, Any] | None:
    """The kept end of an invocation that session `session_id`, a child reporting to its
    caller, kept for its caller: `{end, reason, text, child, settled_at}`, `text` the
    accepted report for `passed` and None otherwise. None while it keeps none: the child
    is still running, or ended keeping nothing. It is read from turns' state folder,
    where the child writes it before its stop passes, so it reads the same after the
    session has ended. `ack(invocation, session_id=...)` removes it."""
    from .invocations import check_id

    return turns_kept.report_end(check_id(invocation), session_ids=(session_id,))


__all__ = ["CONNECT_S", "READ_S", "LIVE_READ_S", "MCP_RELOAD_S", "EXIT_BOUND_S",
           "NOT_EXITED", "WHYS", "TurnsError", "VersionError", "Session", "Delivery", "Watch", "StopHandler",
           "runtime_dir", "sessions", "find", "wait_ready", "wait_ref", "ack", "kept_report"]
