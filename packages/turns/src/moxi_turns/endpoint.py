"""The endpoint core: one per session turns can reach, one caller address, one turn ledger.

An endpoint is a small turns process (the Claude Code endpoint the runner spawns, or the
Codex or OpenCode host). This module is its harness-free core; an adapter
(`harness.Harness`) supplies the harness half. The core:

- makes the endpoint's directory under version 2's root,
  `RUNTIME/turns/v2/<harness>-<nonce>/` (0700), serves turns' methods at its address
  `moxi.ipc.address("turns", "<harness>-<nonce>")` on `moxi.ipc.serve`, and writes
  `hello.json` once it listens. The key is the launch's nonce, not the session id, so a
  `/clear` keeps the endpoint and `hello.json` follows the id;
- answers the socket protocol (`contracts/socket-protocol.md`) through `rpc.Rpc`:
  `session`, `facts`, `agents`, `deliver`, `steer`, `fork`, `fork.continue`, `wait`,
  `ack`, `command`, `watch`, `stops.handle` and `stops.answer`;
- keeps the turn ledger the adapter feeds, ties deliveries to turns, holds a
  delivery made while a turn runs until that turn ends, and answers `wait` from the
  ledger alone, or from the kept ends for a `ref` it holds no delivery for;
- writes the end of a delivery asked with `keep` to turns' state folder as it settles
  (`kept.py`), and removes it only on the asker's `ack` of its `ref`;
- hands every delivery and command to the harness on one ordered worker (below);
- checks a session command's consent and its idle snapshot;
- checks a reporting child's report, asks the `stop` listeners and then asks the
  session's stop handler at each Stop, all bounded by the stop wait;
- asks the registered listeners at `ready` and `prompt` and passes back what they
  answer, and tells them of `turn`, `gone` and `usage`;
- asks the `after-tool` rows after a tool call (`after_tool`) and keeps each row's floor
  (`floors`), which it reads at each `ready` and after each call of the row's listener,
  and hands the harness each time one changes (`Harness.floors_changed`, when the
  adapter has it). While hidden wake items wait, that map also names `WAKE_FLOOR_ROW`
  at 0, so a harness that skips the main-loop trip until a floor is met still makes it;
  the row is absent once the items are taken. Every listener event carries the session's
  launch directory, `cwd`,
  which a shell `cd` does not move (`SessionEvent`).

turns decides nothing about content or timing: it delivers what it is handed, when it is
handed it, under the preconditions the caller names.

`open()` opens the endpoint; `stop()` (or the adapter's `on_gone()`) ends it. The core's
caller-side methods (`session`, `facts`, `agents`, `deliver`, `steer`, `wait`, `command`)
take plain values, so a test can drive the core without the wire.

The address is served by an asyncio loop on a thread of its own (`moxi.aio.run`). The
core's lock is a thread lock; the loop takes it only for steps that never wait on the
harness, and every notification leaves through `Connection.notify_threadsafe`, called
under that lock, so each watch gets its notifications in the order the ledger saw them.

The rule: no handler on the loop waits on the harness or on a blocking write.

- `deliver` and `steer` run on the loop. Under the lock each records the delivery, takes
  the checks the ledger alone decides (`busy-turn`, `stale-turn`, `idle`, `loading`), and
  puts the hand-off on the worker in the same locked step, then answers. A check that
  needs the harness (a draft, a live subagent) is part of the delivery's settled value,
  made by the adapter where the delivery takes effect.
- The worker is one thread per endpoint (an endpoint serves one session). It runs the
  adapter's `submit`, `append` and `command` one at a time, in the order the endpoint
  recorded them, so hand-offs reach the harness in that order. It skips a hand-off whose
  delivery or command settled while it waited, and passes a skipped steer to the
  adapter's `on_expired`. A hand-off may block the worker (a line write the runner does not
  read, a request the harness is slow to answer); callers still see every delivery and
  command settle, by `PENDING_TTL_S` at the latest, and each one queued behind it
  settles the same way, so nothing reaches the harness after its caller was told `lost`
  or `failed`. Only the hand-off already under way may still reach the harness late: its
  caller read `lost`, the harness may run the text anyway, and the harness's late word
  about it is ignored. That duplicate is the accepted cost of the bound.
- Reads a caller asks for (`facts`, `agents`, and `command`'s idle check) hand nothing to
  the harness and run beside the worker, on reader threads of their own (one per kind of
  read, never the threads open waits use). Each answers within the harness's live bound
  (`Harness.live_wait_s`): past it the live part reads unreadable (`draft` true, `agents`
  null, `box` null, an incomplete list), which refuses and never passes, and the facts'
  `live_error` says `timeout`; a live read that failed says `failed`. A read still out is joined,
  not started again, so a stalled harness ties up one thread per kind, not one per call.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import itertools
import json
import logging
import os
import secrets
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from moxi import config as moxi_config
from moxi import modules
from moxi.paths import Layout

from . import code as turns_code
from . import config as turns_config
from . import held_copy as turns_held_copy
from . import invocations as turns_invocations
from . import kept as turns_kept
from . import listeners as turns_listeners
from . import old_code as turns_old_code
from . import one_home as turns_one_home
from . import report as turns_report
from . import run_limit as turns_run_limit
from . import tool_list as turns_tool_list
from .fork_context import FORK_OF_ENV
from . import protocol
from . import relaunch_ask
from .harness import SHELL_STOP_S, CommandRequest, Delivery, Harness, Live
from .ledger import Reading, Turn, TurnLedger
from .results import HOLDS, Fired, answerable
from .results import (COMMANDS, DELIVERY_REFUSALS, FAILED_TIMEOUT, LOST_DENIED, LOST_GONE,
                      LOST_UNKNOWN, OUTCOMES, SHELL_UNLISTED, Agents, DeliveryRef, Ended, Facts, Failed, Gone,
                      LeftShell, Lost, OpenTurn, Passed, Ran, Ready, REFUSED_GONE, Refused,
                      ReplyText, ReplyTool,
                      InteractionClosed, InteractionOpened,
                      SessionEvent, Shells, Started, StopFacts, TurnEnded, TurnStarted,
                      TurnSteered, from_wire)

log = logging.getLogger("moxi.turns.endpoint")

#: One session command accepted per this many seconds.
COMMAND_RATE_S = 60.0
#: How long a `command` waits for the harness to settle it, unless the caller says.
COMMAND_WAIT_S = 30.0
#: How many settled deliveries an endpoint remembers for a late `wait`. A delivery asked
#: with `keep` is not among them: it stays until its `ref` is acked.
SETTLED_KEPT = 256
#: How long a delivery or command handed to the adapter may stay unsettled. Past it the
#: endpoint settles it (a delivery `Lost`, a command `Failed`) and frees its slot, so an
#: adapter that drops one cannot block the endpoint for its life.
PENDING_TTL_S = 300.0
#: How long past a command's moment of effect the endpoint waits for the adapter's report
#: of its shell stop: the stop's own bound (`SHELL_STOP_S`) and this margin. Past it the
#: command settles `ran` with shells turns cannot vouch for.
SHELL_REPORT_MARGIN_S = 5.0
#: The reason an expired delivery or command settles with, and `entering` returns.
EXPIRED = "expired"
#: The refusals of a steer asked with `deliver_if_refused` that hand its text to
#: `deliver`: no turn runs to take it.
_STEER_FALLBACK = ("idle", "loading")
#: How long `open()` waits for the address to be served, and `stop()` for its loop to end.
OPEN_WAIT_S = 10.0
#: How long the endpoint's stop waits for the calls answering on a thread (`wait`,
#: `command`) to answer before it closes the server. They answer at once then, since
#: every delivery and command has settled.
ANSWER_WAIT_S = 1.0
#: How long a reporting child's endpoint goes on asking, at its start, whether its
#: parent's endpoint can count its life bound again, and telling it that a steer started
#: the run limit again, while no answer comes; and how often it asks.
RENEW_FOR_S = 5.0
RENEW_STEP_S = 0.5
#: How often a `hold_wait` looks whether its holds were released while it waits.
HOLD_STEP_S = 0.2
#: What a reporting child's Stop keeps of `stop_handler.wait_ms` after its wait for an
#: awaited steer when `report.await_wait_ms` gives it no wait of its own, so its answer
#: still reaches the harness inside the bound.
AWAIT_MARGIN_S = 0.5
#: How much longer than the session's Stop bound (`Endpoint.stop_bound_s`) each layer
#: that carries a Stop to the endpoint waits for its answer.
STOP_MARGIN_S = 1.0
#: The `session` answer's keys `hello.json` leaves out: they can change at any ready, and
#: the file is written again only when the session id changes.
NOT_IN_HELLO = ("guards", "window")
#: How often a reporting child's wait for its awaited steer reads the run limit again:
#: the limit signals nothing, so the wait ends within this of it.
AWAIT_STEP_S = 0.5
#: The after-tool floor row sent at 0 while hidden wake items wait, and left out once
#: they are taken. Not a listener row: an ask that names it asks no listener.
WAKE_FLOOR_ROW = "turns.wake"
#: The after-tool floor row sent at 0 while the old-code line is owed (`old_code`), and
#: left out once it is given. Not a listener row: an ask that names it asks no listener.
OLD_CODE_FLOOR_ROW = "turns.old-code"
#: The bound on the first start text of an endpoint's life on Windows, where that first
#: ask loads the listeners' code: a first start after an install took over 4 s there.
#: A `listen.wait_ms` the user set stands instead (`first_ready_wait_s`).
FIRST_READY_WAIT_WINDOWS_S = 6.0
#: How long past this endpoint's own bound a harness still waits for an after-tool
#: or prompt answer. Past that the answer is not shown, so wake items are not taken
#: for it.
RUNNER_ASK_MARGIN_S = 1.0
#: The ends of an invocation that leave no report placed, each told to the session in
#: one line unless a hold open on it attaches its own.
LOST_ENDS = ("failed", "undeliverable", "child-gone", "capped", "no-word", "launch-failed")

#: A delivery's states: held behind a turn or the load gate; handed to `submit` and not
#: yet tied; a steer handed to `append` and not yet confirmed; a fork handed to `fork`
#: and not yet started; taken into a turn (or a fork started); settled.
_QUEUED, _INFLIGHT, _STEERING, _FORKING = "queued", "in-flight", "steering", "forking"
_STARTED, _DONE = "started", "done"


def new_nonce() -> str:
    """A new launch's nonce, the key in its endpoint's name (`protocol.endpoint_name`)."""
    return secrets.token_hex(6)


def first_ready_wait_s(settings: moxi_config.Settings) -> float:
    """The bound on the first start text of an endpoint's life, in seconds: on Windows
    `FIRST_READY_WAIT_WINDOWS_S` while `listen.wait_ms` is its default, else
    `listen.wait_ms`, whether the user set it longer or shorter."""
    listen_s = max(0, int(settings["listen.wait_ms"])) / 1000
    if sys.platform == "win32" and settings.source("listen.wait_ms") == moxi_config.DEFAULT:
        return FIRST_READY_WAIT_WINDOWS_S
    return listen_s


def package_version() -> str:
    try:
        from importlib.metadata import version

        return version("moxi-turns")
    except Exception:  # noqa: BLE001
        return "0+unknown"


@dataclass
class _Stream:
    """The open main-loop turn's reply stream (`Endpoint.reply_text`)."""

    turn_id: str
    #: The answer's text streamed so far.
    text: str = ""
    #: Whether the turn still waits for its tie; its events are held until it doesn't.
    waiting: bool = False
    #: The reply events held for the tie, in order.
    held: list[Any] = field(default_factory=list)


@dataclass(frozen=True)
class Watched:
    """A watch's subscription (`Endpoint.watch`): the facts as of it, whether it gets
    the reply stream, and the open turn's text streamed before it, if any."""

    facts: Facts
    streams: bool = False
    reply: ReplyText | None = None


@dataclass
class Handed:
    """One delivery as the endpoint keeps it."""

    spec: Delivery
    state: str
    version_seen: int | None = None
    turn: Turn | None = None
    started: Started | Refused | Lost | None = None
    ended: Ended | Refused | Lost | None = None
    #: When it went in flight (monotonic), for the expiry.
    handed_at: float | None = None
    expired: bool = False
    #: The caller's `ref`, echoed in every value of the delivery.
    ref: str | None = None
    #: The refusal the endpoint decided from its own record before it handed the
    #: delivery on, which the `deliver` or `steer` answer carries.
    early: Refused | None = None
    #: Asked with `keep`: its end is written to the kept ends when it settles, and it
    #: stays out of the settled deliveries the endpoint drops, until its `ref` is acked.
    keep: bool = False
    #: A held steer whose own turn ended before any request carried its text
    #: (`on_steer_held`): it has opened its one further turn.
    missed: bool = False
    #: The invocation a reporting child's later brief carries (`deliver` with
    #: `invocation`): the child's report duty moves to it when its turn starts.
    invocation: str | None = None
    #: A steer asked with `deliver_if_refused`: refused `idle` or `loading`, its text is
    #: handed to `deliver` once.
    deliver_if_refused: bool = False
    #: For a steer asked with `restart_limit`, whether it started the run limit's seconds
    #: again when it was admitted; None for any other delivery.
    limit_restarted: bool | None = None

    @property
    def agent(self) -> str | None:
        """A fork's agent id: its round's own (`fork.continue`), else the one its start
        named; None for any other delivery, and for a fork not started yet."""
        if self.spec.agent_id is not None:
            return self.spec.agent_id
        return self.started.agent_id if isinstance(self.started, Started) else None

    @property
    def id(self) -> str:
        return self.spec.id

    def stamp(self, value):
        """`value` naming this delivery and its `ref`."""
        return replace(value, delivery=self.id, ref=self.ref)

    def value(self, until: str):
        """The delivery's value until `started` or `ended`, or None while it is open."""
        value = self.started if until == "started" else self.ended
        return None if value is None else self.stamp(value)


class _Worker:
    """The session's one ordered worker: a thread that runs hand-offs one at a time, in
    the order they were put. Its thread starts at the first hand-off."""

    def __init__(self, name: str):
        self._name = name
        self._jobs: deque[Callable[[], None]] = deque()
        self._cond = threading.Condition()
        self._closed = False
        self._thread: threading.Thread | None = None

    def put(self, job: Callable[[], None]) -> None:
        with self._cond:
            if self._closed:
                return
            self._jobs.append(job)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True,
                                                name=self._name)
                self._thread.start()
            self._cond.notify()

    def close(self) -> None:
        """Run nothing more: the hand-offs still queued are dropped."""
        with self._cond:
            self._closed = True
            self._jobs.clear()
            self._cond.notify()

    def _run(self) -> None:
        while True:
            with self._cond:
                while not self._jobs and not self._closed:
                    self._cond.wait()
                if self._closed:
                    return
                job = self._jobs.popleft()
            try:
                job()
            except Exception:  # noqa: BLE001 - one hand-off never ends the worker
                log.exception("a hand-off to the harness failed")


class _Joined:
    """One kind of live read: at most one out at a time, on a thread of its own. A caller
    that asks while a read is out joins it, so a stalled harness ties up one thread."""

    def __init__(self, name: str, read: Callable[[], Any]):
        self._name = name
        self._read = read
        self._lock = threading.Lock()
        self._future: concurrent.futures.Future | None = None

    def future(self) -> concurrent.futures.Future:
        """The read out now, or a new one."""
        with self._lock:
            future = self._future
            if future is None or future.done():
                future = self._future = concurrent.futures.Future()
                threading.Thread(target=self._run, args=(future,), daemon=True,
                                 name=self._name).start()
            return future

    def _run(self, future: concurrent.futures.Future) -> None:
        try:
            future.set_result(self._read())
        except Exception as exc:  # noqa: BLE001 - kept as the read's outcome
            future.set_result(_Failed(exc))
        except BaseException as exc:  # noqa: BLE001 - handed to the reader
            future.set_exception(exc)

    def wait(self, timeout: float) -> Any:
        """The read's result, or None when it is not done within `timeout` or failed."""
        return self.read(timeout)[0]

    async def wait_async(self, timeout: float) -> Any:
        """`wait` on the loop: never blocks it."""
        return (await self.read_async(timeout))[0]

    def read(self, timeout: float) -> tuple[Any, str | None]:
        """The read's result and None; or None and why there is none (`LIVE_ERRORS`):
        `timeout` when it is not done within `timeout` or raised `TimeoutError`, `failed`
        when it raised anything else or gave None."""
        try:
            value = self.future().result(timeout=max(0.0, timeout))
        except concurrent.futures.TimeoutError:
            return None, "timeout"
        except Exception:  # noqa: BLE001 - unreadable
            return None, "failed"
        return _outcome(value)

    async def read_async(self, timeout: float) -> tuple[Any, str | None]:
        """`read` on the loop: never blocks it."""
        future = asyncio.wrap_future(self.future())
        done, _ = await asyncio.wait({future}, timeout=max(0.0, timeout))
        if not done or future.cancelled():
            return None, "timeout"
        if future.exception() is not None:
            return None, "failed"
        return _outcome(future.result())


@dataclass(frozen=True)
class _Failed:
    """A `_Joined` read that raised `exc`."""

    exc: Exception


def _outcome(value: Any) -> tuple[Any, str | None]:
    """A finished read's result and why it gave none: a read that raised `TimeoutError`
    is `timeout`, one that raised anything else or gave None is `failed`."""
    if isinstance(value, _Failed):
        return None, "timeout" if isinstance(value.exc, TimeoutError) else "failed"
    return value, None if value is not None else "failed"


@dataclass
class _Command:
    request: CommandRequest
    version_seen: int
    result: Ran | Failed | Refused | Passed | None = None
    handed_at: float = field(default_factory=time.monotonic)
    expired: bool = False
    #: The worker handed it to the adapter.
    handed: bool = False
    #: When it took effect (`command_took_effect`, or a compaction's Ready). From here
    #: `PENDING_TTL_S` no longer counts; the shell stop's own bound does.
    effect_at: float | None = None
    #: A compaction's Ready came.
    ready: bool = False
    #: The adapter said it ran (`command_ran`), with what it gave: the new session's id
    #: and, with `stop_shells`, the stop's report.
    ran: bool = False
    new_session_id: str | None = None
    shells: Shells | None = None


@dataclass(frozen=True)
class AnswerLoan:
    """What a prompt answer took on loan until the runner fetches it or gives it back:
    hidden wake items, and whether the old-code line."""

    wake: list[tuple[str, str, str]] | None
    old_code: bool


@dataclass
class _Holder:
    """The session's stop handler: a connection, and the asks it has not answered."""

    conn: Any
    asks: dict[int, list] = field(default_factory=dict)


class Endpoint:
    """The core of one endpoint.

    Given no registry, it loads the installed listeners, and refuses to start
    (`moxi_turns.one_home.OtherHome`) when the session's environment puts Moxi's places elsewhere than this
    process's own."""

    def __init__(self, harness: Harness, *, env: Mapping[str, str] | None = None,
                 registry: turns_listeners.Registry | None = None,
                 session_id: str | None = None,
                 plugin_file: os.PathLike[str] | str | None = None):
        self.harness = harness
        #: The session's environment: the endpoint inherits it, and listeners get it.
        self.env: dict[str, str] = dict(os.environ if env is None else env)
        #: Whether the files already held by this process still match its install.
        self._code = turns_code.Held(harness.name, self.env, plugin_file=plugin_file)
        #: The line this process may owe its main agent once that code is old.
        self._old_code = turns_old_code.Line(turns_old_code.read_line(self.env, harness.pid))
        #: Whether the line is lent to a prompt answer `detach_wake_loan` hands on.
        self._old_code_loan = False
        self.layout = Layout(turns_config.MODULE)
        entries = None
        if registry is None:
            # The installed listeners run in this process and read its own environment.
            entries = modules.extensions(turns_listeners.GROUP)
            turns_one_home.refuse_other_home(entries, self.env)
        self._config = turns_config.reader(self.env)
        settings = self._config.start()          # a ConfigError here refuses the start
        #: How long a Stop waits for the stop handler's answer.
        self.stop_wait_s = max(0, int(settings[turns_config.STOP_WAIT])) / 1000
        self.listen_wait_s = max(0, int(settings["listen.wait_ms"])) / 1000
        #: The bound on the first start text of this endpoint's life, for a harness that
        #: asks it apart (`ready(wait_s=...)`).
        self.first_ready_wait_s = first_ready_wait_s(settings)
        #: The bound on one tool call's after-tool rows together, and on a floor read.
        self.after_tool_wait_s = max(0, int(settings["after_tool.wait_ms"])) / 1000
        #: The most an invocation stays in flight (`invocations`).
        self.flight_s = float(max(0, int(settings[turns_config.FLIGHT])))
        #: The bound on an unsettled delivery or command (`PENDING_TTL_S`).
        self.pending_ttl_s = PENDING_TTL_S
        self.registry = registry if registry is not None \
            else turns_listeners.load(entries, env=self.env)
        #: The session's prompt bound: `listen.wait_ms`, or a longer bound a `prompt` row
        #: asks for this session (its `wait_ms` option). Decided once, from the
        #: session's environment, so the harness's hook waits it too.
        self.prompt_wait_s = turns_listeners.prompt_wait_ms(
            self.registry, self.env, int(self.listen_wait_s * 1000)) / 1000
        rows = turns_listeners.after_rows(self.registry)
        #: Each after-tool row's floor, by row id.
        self.floors = turns_listeners.Floors(rows, self.after_tool_wait_s,
                                             send=self._floors_changed)
        self._after_tool = turns_listeners.AfterTool(rows, self.after_tool_wait_s,
                                                     after=self.floors.after_call)
        #: The tools some after-tool row names (its `tools` option), sorted: the harness
        #: forwards the input and result of these calls alone.
        self.after_tool_io = self._after_tool.io_tools
        self.nonce = new_nonce()
        self.version = package_version()
        self.started_at = time.time()
        #: The endpoint's name, its directory under version 2's root, and its address.
        self.name = protocol.endpoint_name(harness.name, self.nonce)
        self.dir = protocol.v2_root(self.layout.runtime_dir(self.env)) / self.name
        self.hello_path = self.dir / protocol.HELLO
        self.address = protocol.address(self.name)

        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self.ledger = TurnLedger(session_id or getattr(harness, "session_id", None))
        self._last_own_prompt_at: float | None = None
        self._ids = itertools.count(1)
        self._deliveries: dict[str, Handed] = {}
        self._settled: deque[str] = deque()
        self._queue: deque[str] = deque()
        self._inflight: str | None = None
        self._commands: dict[str, _Command] = {}
        self._command_inflight: str | None = None
        self._command_accepted_at: float | None = None
        #: The connections that watch, each a `moxi.ipc.Connection`.
        self._watchers: list[Any] = []
        #: The watchers that asked for the reply stream, a part of `_watchers`.
        self._streamers: list[Any] = []
        #: The open main-loop turn's stream: what was streamed of its answer so far, and
        #: the reply events held while the turn waits for its tie (`reply_text`).
        self._stream: _Stream | None = None
        #: The streams of turns that ended while they waited for their tie, by turn id:
        #: their held events go out when the tie is decided (`_decide`).
        self._ended_streams: dict[str, _Stream] = {}
        #: The last `Ready` raised, with the time it was raised.
        self._ready: Ready | None = None
        #: Turns whose events wait for the tie, oldest first.
        self._held: list[Turn] = []
        #: The last main-loop turn whose `TurnEnded` went out, which a held steer that
        #: needs no turn of its own ends with (`on_steer_carried`).
        self._last_closed: Turn | None = None
        #: Whether the prompt that is opening the next main-loop turn is the person's own.
        self._pending_own: bool = False
        self._attached = False
        #: The hold on `protocol.life_lock` this endpoint keeps from `prepare()` until its
        #: directory is gone.
        self._life: contextlib.ExitStack | None = None
        self._holder: _Holder | None = None
        #: The session's interactions by id, open and closed.
        self._interactions: dict[str, dict[str, Any]] = {}
        self._asks = itertools.count(1)
        self._gone: str | None = None
        self._closed = threading.Event()
        self._stopping = threading.Event()
        #: The loop that serves the address, its server and its thread, once open.
        self._loop: Any = None
        self._server: Any = None
        self._rpc: Any = None
        self._closing: Any = None
        self._serving: threading.Thread | None = None
        #: The one ordered worker every hand-off to the harness runs on.
        self._worker = _Worker("turns-endpoint-worker")
        #: The live reads a caller asks for, each bounded and joined while out.
        self._live_read = _Joined("turns-live-read", self._live)
        self._agents_read = _Joined("turns-agents-read", self._agents_now)
        #: The invocations of the children this session fired, one end each.
        #: The prompts' open holds, by invocation id (`_hold`).
        self._holds: dict[str, _Hold] = {}
        #: The invocations whose lost end a hold told in its own line before the end
        #: reached `_invocation_ended`, which then tells no line of its own.
        self._hold_told: set[str] = set()
        #: The holds a `prompt` asked with `hold_later` registered and left open, by the
        #: hold's id, until `hold_wait` ends them or `hold_release` lets them go.
        self._later: dict[str, LaterHold] = {}
        #: Each registered invocation's `Fired`, by id: how its report is delivered.
        self._fired_meta: dict[str, Fired] = {}
        #: Late reports kept for the session's next prompt, in arrival order.
        self._late_reports: list[str] = []
        #: Findings and reports waiting for a main-loop tool result or one wake turn.
        self._wake_items: list[tuple[str, str, str]] = []
        #: True while hidden wake items wait. `gate_floors` reads it without this lock;
        #: only a keep or a take writes it, and each is followed by a send.
        self._wake_waiting = False
        #: A keep or a take changed whether items wait; `_flush_wake_floor` sends then.
        self._wake_floor_due = False
        #: Serializes floor sends so the last one re-reads the latest map.
        self._floor_send = threading.Lock()
        #: Wake items taken for a prompt answer the runner has not accepted yet.
        self._wake_loan: list[tuple[str, str, str]] | None = None
        #: The one queued `Message from <child>` delivery, while one exists.
        self._wake_delivery: str | None = None
        #: A child fork's report refusals by agent, and each retry round's round before it.
        self._fork_tries: dict[str, int] = {}
        self._fork_chain: dict[str, str] = {}
        self._fork_reason: dict[str, str] = {}
        #: Retry deliveries held until the adapter says the rejected round's completion
        #: hook returned, by that rejected round's delivery id.
        self._fork_retries: dict[str, str] = {}
        #: Fork deliveries whose invocations ended before or after their agent id arrived.
        self._cancelled_forks: set[str] = set()
        #: The invocations a child fork's checked answer ended, whose outcome row that
        #: check writes with its tries (`_check_fork_answer`), until the end is told.
        self._fork_rows: set[str] = set()
        self.invocations = turns_invocations.Invocations(
            flight_s=self.flight_s, on_end=self._invocation_ended,
            on_copy_end=self._place_held_copy, session=lambda: self.ledger.session_id)
        #: The report this session owes as a child, or None (`report`). A stamp turns
        #: cannot read is logged and owes nothing, so a broken launch is told loudly
        #: and never stops the session.
        self.reporter: turns_report.Reporter | None = None
        #: A duty line or fork note a late ready could not give, for the next prompt's
        #: context.
        self._note_at_prompt: str | None = None
        try:
            duty = turns_report.read_duty(self.env)
        except turns_report.DutyError as exc:
            log.error("this session's report duty cannot be read: %s", exc)
            duty = None
        if duty is not None:
            limit = turns_run_limit.read_stamp(self.env.get(turns_run_limit.RUN_LIMIT_ENV))
            self.reporter = turns_report.Reporter(
                duty, cwd=getattr(harness, "cwd", None) or os.getcwd(),
                session=lambda: self.ledger.session_id, env=self.env,
                keep=self._keep_report, limit_s=limit.seconds if limit else 0,
                wake=self._wake_waiters)
        #: How long a reporting child's Stop may wait for its awaited steer, past
        #: `stop_handler.wait_ms`: `report.await_wait_ms` for a duty that names
        #: `await_by` on a harness that can steer, within the run limit's seconds and the
        #: harness's `stop_ceiling_s`; 0 for every other session, whose Stop waits only
        #: within `stop_wait_s`.
        self.await_s = self._await_bound(
            max(0, int(settings[turns_config.AWAIT_WAIT])) / 1000)
        #: The session's Stop bound: the most the endpoint takes to answer a Stop. Each
        #: harness layer that carries the Stop waits `STOP_MARGIN_S` past it.
        self.stop_bound_s = self.stop_wait_s + self.await_s
        #: Whether the parent's endpoint can count this child's life bound again. False
        #: until it is known, and no steer starts the run limit again while it is.
        self.parent_renews_life = False
        #: The invocations whose parent is being told that the time limit started again,
        #: one thread each, with whether it owes the parent another word.
        self._renewing: dict[str, bool] = {}
        #: The turn the run limit's line was steered into (`at_limit` `as-is`).
        self._limit_told: Turn | None = None
        #: A test's hook: when set, `await answer_hook(method, handed)` runs after a
        #: `deliver` or `steer` is recorded and before its answer is written, so a test
        #: can hold the answer past a caller's read bound. Never set outside tests.
        self.answer_hook: Callable[[str, Handed], Any] | None = None

    # -- life --------------------------------------------------------------------------

    def prepare(self) -> "Endpoint":
        """Attach the adapter, take `protocol.life_lock`, and make the endpoint's
        directory (0700), without opening the address. An adapter that needs the
        directory before callers may find the endpoint (the Claude half's `mod.sock`)
        calls this first; `open()` calls it too. Safe to repeat.

        On Windows version 2's root and the directory are made by `moxi.files.private_dir`,
        with an access list that names this user alone, and a root that is a link or a
        junction is refused (`protocol.private_real_dir`) before anything is made in it."""
        from moxi import files

        if not self._attached:
            self.harness.attach(self)
            self._attached = True
        self.layout.runtime_dir(self.env, create=True)
        root = self.dir.parent
        if sys.platform == "win32":
            protocol.private_real_dir(root)
        else:
            root.mkdir(mode=0o700, exist_ok=True)
            with contextlib.suppress(OSError):
                os.chmod(root, 0o700)
        if self._life is None:
            # Held before the directory exists, so a directory whose lock is free is one
            # an ended endpoint left (`protocol.sweep_unopened`).
            life = contextlib.ExitStack()
            life.enter_context(files.lock(protocol.life_lock(self.dir), timeout_s=0))
            self._life = life
        if sys.platform == "win32":
            files.private_dir(self.dir)
        else:
            self.dir.mkdir(mode=0o700, exist_ok=True)
            os.chmod(self.dir, 0o700)
        return self

    def open(self) -> "Endpoint":
        """Make the directory, serve the address, write `hello.json`, start answering.
        Raises `OSError` when the address cannot be served."""
        self.prepare()
        ready: concurrent.futures.Future = concurrent.futures.Future()
        thread = threading.Thread(target=self._serve, args=(ready,), daemon=True,
                                  name="turns-endpoint-loop")
        self._serving = thread
        thread.start()
        try:
            ready.result(timeout=OPEN_WAIT_S)
        except BaseException as exc:
            self._close_server()
            self._remove_files()
            if isinstance(exc, OSError):
                raise
            raise OSError(f"cannot serve {self.address}: {exc}") from exc
        # hello.json is written once the address is served, so a finder that reads it
        # reaches a server that answers, or a dead one `moxi.ipc.sweep` may clear.
        self._write_hello()
        threading.Thread(target=self._expiry_loop, daemon=True,
                         name="turns-endpoint-expiry").start()
        if self._may_restart_limit():
            threading.Thread(target=self._learn_parent, daemon=True,
                             name="turns-endpoint-parent").start()
        try:
            turns_held_copy.remove_old(self.env)
        except Exception:  # noqa: BLE001 - a sweep that fails never stops an open
            log.exception("removing old held copies failed")
        relaunch_ask.remove_old(self.layout.state_dir(self.env))
        log.info("endpoint %s for %s pid %s at %s", self.nonce, self.harness.name,
                 self.harness.pid, self.address)
        return self

    def _serve(self, ready: concurrent.futures.Future) -> None:
        """The serving thread: an asyncio loop that serves the address until `stop()`
        closes the server."""
        from moxi import aio, ipc

        from . import rpc

        handler = self._rpc = rpc.Rpc(self)

        async def main() -> None:
            import asyncio

            try:
                server = await ipc.serve(self.address, handler,
                                         hello=ipc.Hello(protocol.VERSIONS,
                                                         self.capabilities),
                                         on_close=handler.on_closed)
            except BaseException as exc:
                ready.set_exception(exc)
                return
            self._loop = asyncio.get_running_loop()
            self._server = server
            ready.set_result(None)
            await server.serve_forever()

        try:
            aio.run(main)
        except BaseException as exc:  # noqa: BLE001 - the thread's end, logged
            if not ready.done():
                ready.set_exception(exc)
            else:
                log.exception("the endpoint's loop failed")

    def _call_soon(self, fn: Callable[..., Any], *args: Any) -> None:
        """Run `fn(*args)` on the serving loop, after what is already queued there."""
        loop = self._loop
        if loop is None:
            return
        with contextlib.suppress(RuntimeError):      # the loop has closed
            loop.call_soon_threadsafe(fn, *args)

    def _close_server(self) -> bool:
        """Close the server (its connections end once their queued frames are written,
        its socket and then its lock go) and wait for the loop's thread. True when the
        thread has ended."""
        if self._server is not None:
            self._call_soon(self._close_when_answered)
        thread = self._serving
        if thread is None:
            return True
        if thread is not threading.current_thread():
            thread.join(timeout=OPEN_WAIT_S)
        return not thread.is_alive()

    def _close_when_answered(self) -> None:
        """On the loop: close the server once the calls answering on a thread have
        answered, at most `ANSWER_WAIT_S` from now, so a `wait` out when the endpoint ends
        reads the endpoint's reason rather than a closed connection."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + ANSWER_WAIT_S

        async def close() -> None:
            while (self._rpc is not None and self._rpc.answering
                   and loop.time() < deadline):
                await asyncio.sleep(0.01)
            self._server.close()

        self._closing = loop.create_task(close())

    def stop(self, reason: str = "the endpoint stopped") -> None:
        """End the endpoint: every open delivery answers `Lost`, watchers get
        `session.gone`, the listeners are told `gone`, the server closes and the
        directory is removed. Safe to repeat.

        A report this session holds for its parent is settled first (`Reporter.gone`),
        before the watchers hear `session.gone`: the parent's watch then finds the
        invocation already ended, or in flight with its report on its way."""
        if self.reporter is not None and self._gone is None:
            self.reporter.gone(reason)
        with self._lock:
            if self._gone is not None:
                return
            # A held turn's window fails with the endpoint (the tie's third end):
            # its events go out as the person's before `session.gone`.
            for turn in list(self._held):
                self._decide(turn, None)
            self._stopping.set()
            lost = Lost(reason)
            # A fork is gone with its session: its reason says so, as a fork's own does.
            fork_lost = Lost(f"{LOST_GONE}: {reason}")
            for d in list(self._deliveries.values()):
                if d.state != _DONE:
                    end = fork_lost if d.spec.kind == "fork" else lost
                    self._settle(d, started=end if d.started is None else None,
                                 ended=end)
            # Marked gone once every open delivery has settled and its kept end is
            # written: a caller the `gone` error reaches finds the kept ends complete.
            self._gone = reason
            for c in self._commands.values():
                if c.result is None:
                    self._settle_command(c, Failed(reason))
            self._command_inflight = None
            self._queue.clear()
            self._inflight = None
            self._worker.close()
            self._emit(Gone(reason))
            watchers, self._watchers = self._watchers, []
            for conn in watchers:
                self._call_soon(conn.close)      # after its session.gone
            holder, self._holder = self._holder, None
            if holder is not None:
                for slot in holder.asks.values():
                    slot[0].set()
            self._cond.notify_all()
        for invocation in self.invocations.close(reason):
            turns_held_copy.remove(invocation, self.env)
        self._ask(self._event("gone", reason=reason), wait=True)
        self._after_tool.close()
        closed = self._close_server()
        with contextlib.suppress(Exception):
            self.harness.close()
        self._remove_files()
        if closed:
            protocol.remove_lock(self.address)
        self._end_life()
        self._code.close()
        self._closed.set()
        log.info("endpoint %s ended: %s", self.nonce, reason)

    def settle_report(self, reason: str, *, timeout_s: float) -> bool:
        """The harness says its session ends, where no signal will come to end this
        endpoint first (Claude Code's session-end hook on Windows): a report this session
        holds is settled as `stop` settles it (`Reporter.gone`), waiting up to
        `timeout_s` for a settling another thread already runs. The endpoint goes on
        serving. True when nothing is left being settled."""
        reporter = self.reporter
        if reporter is None or self._gone is not None:
            return True
        reporter.gone(reason)
        return reporter.wait_settled(timeout_s)

    def wait_closed(self, timeout: float | None = None) -> bool:
        return self._closed.wait(timeout)

    @property
    def is_gone(self) -> bool:
        """True once the endpoint is ending: every method then answers the `gone`
        error."""
        return self._gone is not None

    @property
    def gone_reason(self) -> str | None:
        return self._gone

    @property
    def capabilities(self) -> tuple[str, ...]:
        """What the session offers, as the hello answers it: the adapter's `can`, in the
        contract's order."""
        from .rpc import capabilities

        return capabilities(self.harness.can)

    def session(self) -> dict[str, Any]:
        """The `session` method's answer. `pid` is the harness process, the root of the
        session's tree; `endpoint_pid` is this process, which serves the endpoint.
        `cache_source`, `agent_model` and `cache_store` are the host's report on its prompt
        cache (the OpenCode host's all three, the Codex host's the first), each only when
        it has one: `cache_store` names the kind of store the session is kept in.
        `agent_version` is the version the agent itself reported, on an ACP host whose
        agent reported one.
        `after_tool_dropped`, once there is one, counts per after-tool row the calls of a
        tool it names whose input and result would not fit a message. `window` and
        `guards` are the harness's `has_window` and `held_guards`, each only when known."""
        code = self.refresh_code()
        with self._lock:
            answer = {
                "harness": self.harness.name,
                "pid": self.harness.pid,
                "endpoint_pid": os.getpid(),
                "session_id": self.ledger.session_id,
                "earlier": list(self.ledger.earlier),
                "cwd": self.harness.cwd,
                "nonce": self.nonce,
                "started": self.started_at,
                "endpoint_version": self.version,
                "mod_version": self.harness.mod_version,
                "code": code,
            }
            transport = getattr(self.harness, "transport", None)
            if transport:
                answer["transport"] = transport
            trouble = getattr(self.harness, "trouble", None)
            if trouble:
                answer["trouble"] = trouble
            for key in ("agent_model", "agent_version", "cache_source", "cache_store"):
                value = getattr(self.harness, key, None)
                if value is not None:
                    answer[key] = value
        window = self.harness.has_window()
        if window is not None:
            answer["window"] = window
        held = self.harness.held_guards()
        if held is not None:
            answer["guards"] = list(held)
        dropped = self._after_tool.dropped()
        if dropped:
            answer["after_tool_dropped"] = dropped
        return answer

    def refresh_code(self) -> dict:
        """Look at held code, at most once a second, with `asked` and `asks` added, and
        send the floor map when the old-code line's row came or went. Never raises."""
        reading = self._look_code()
        with self._lock:
            reading["asked"] = list(self._old_code.asked)
            reading["asks"] = self._old_code.held
            changed = self._old_code.owed() != self._old_code.floor
        if changed:
            self._send_floors()
        return reading

    def _look_code(self) -> dict:
        """The held-code reading, kept by the old-code line. Never raises or waits."""
        try:
            reading = self._code.look()
        except Exception as exc:  # noqa: BLE001 -- held-code trouble cannot stop turns
            reading = {"state": "unknown", "packages": [], "since": None,
                       "why": f"the held-code reading failed: {exc}"}
        with self._lock:
            self._old_code.saw(reading)
        return reading

    def _write_hello(self) -> None:
        hello = {"address": self.address, "protocol": protocol.VERSION, **self.session()}
        for key in NOT_IN_HELLO:
            hello.pop(key, None)
        data = json.dumps(hello, indent=1, sort_keys=True) + "\n"
        tmp = self.dir / protocol.HELLO_TMP
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
        os.replace(tmp, self.hello_path)

    def _remove_files(self) -> None:
        for name in protocol.ENDPOINT_FILES:
            with contextlib.suppress(OSError):
                (self.dir / name).unlink()
        with contextlib.suppress(OSError):
            self.dir.rmdir()

    def _end_life(self) -> None:
        """Let `protocol.life_lock` go. Its file goes with it once the directory is
        gone; a directory left in place keeps it, so a finder's `sweep_unopened` can
        clear the directory."""
        life, self._life = self._life, None
        if life is None:
            return
        gone = not os.path.lexists(self.dir)
        life.close()
        if gone and sys.platform == "win32":
            protocol.remove_free_lock(str(protocol.life_lock(self.dir)))
        elif gone:
            with contextlib.suppress(OSError):
                protocol.life_lock(self.dir).unlink()

    # -- the adapter's side ------------------------------------------------------------

    def identify(self, session_id: str | None, *, ready: str | None = None) -> None:
        """Update the launch's session id. With `ready`, also raise ``Ready`` with that
        source, and ask no listener: a host's accepted load.

        A host can learn its id before the harness fires SessionStart. Addressing must
        follow that id at once, while listener context still belongs to the later hook.
        """
        with self._lock:
            if self._gone is not None:
                return
            self._learn_session(session_id)
            if self.ledger.open is None:
                self._pending_own = False
            if ready is not None:
                self._emit(Ready(ready, self.ledger.session_id, time.time()))
                self._command_ready(ready)

    def load_changed(self, *, release: bool = True) -> None:
        """Publish changed load health and release delivery queued at the load gate."""
        self._rewrite_hello()
        if release:
            self._pump()

    def ready(self, source: str | None, session_id: str | None, *,
              announce: bool = True, late: bool = False,
              wait_s: float | None = None) -> str | None:
        """A session started, resumed, was cleared or compacted. Returns the listeners'
        added context for the event. `announce=False` asks the listeners without raising
        ``Ready``, for an event whose ``Ready`` the host already raised. `late=True` says
        the answer reaches no one (the harness's start passed before it was asked): a
        reporting child's duty line, or a fork's note, then goes with the next prompt's
        context.

        A Claude Code fork's start (`listeners.is_claude_fork`) asks no start entry; its
        context is one note (`fork_note`), which carries the duty line's text, and a
        candidate report is then answered with a one-word close.

        `wait_s` bounds the listeners' asks in place of `listen_wait_s`: a harness gives
        `first_ready_wait_s` for the first start text of the endpoint's life.

        The `ready` event carries the adapter's `record_path` as it stands when the event
        is asked (None for an adapter that has none)."""
        with self._lock:
            if self._gone is not None:
                return None
            self._learn_session(session_id)
            if self.ledger.open is None:
                self._pending_own = False
            if announce:
                self._emit(Ready(source, self.ledger.session_id, time.time()))
                self._command_ready(source)
            event = self._event(
                "ready", source=source,
                record_path=getattr(self.harness, "record_path", None),
                acp_initialize=getattr(self.harness, "acp_initialize", None))
        # The floors are read beside the listeners' asks, and any change is handed over
        # before this returns, so it reaches the harness before the ready's context.
        refresh = None
        if self.floors.has_floor:
            refresh = threading.Thread(target=self.floors.refresh, args=(event,),
                                       name="turns-floors", daemon=True)
            refresh.start()
        context = self._ask(event, wait_s=wait_s)
        if refresh is not None:
            refresh.join(self.after_tool_wait_s + 1.0)
        owes = self.reporter is not None and self.reporter.owes
        if owes:
            # The grant is claimed at the session's start, before its first turn.
            threading.Thread(target=self.reporter.claim, daemon=True,
                             name="turns-report-claim").start()
        line = None
        if turns_listeners.is_claude_fork(event):
            line = fork_note(event.session_id, self.env,
                             self.reporter.duty if owes else None)
            if self.reporter is not None:
                self.reporter.end_in_one_word()
        elif owes:
            line = turns_report.duty_line(self.reporter.duty)
        if line is not None:
            if late:
                with self._lock:
                    self._note_at_prompt = line
            else:
                context = line if not context else f"{line}{turns_listeners.JOIN}{context}"
        return context

    def prompt(self, text: str | None = None, origin: str | None = None, *,
               delivery_id: str | None = None, opens: bool | None = None,
               api: str | None = None, hold_later: bool = False,
               answer_loan: bool = False, passed_on: bool = True,
               submitted_at: float | None = None, submitted_session_id: str | None = None):
        """A prompt entered (UserPromptSubmit), with its text and its origin's kind where
        the harness gives them. Returns the listeners' added context, with each hold a
        fired child opened ended and its lines in it.

        With `hold_later` it returns a pair, the context and a `LaterHold` or None: the
        fired children are registered with their holds open, nothing waits, and the
        holds stay open by the `LaterHold`'s id until `hold_wait` ends them or
        `hold_release` lets them go (a hold never asked for is let go at the session's
        prompt bound counted from this answer). A context that opens a hold always holds
        text: when no listener added any, one line naming the held children.
        `api` is the request API of the session's model where the harness names it,
        carried on the event.

        The event's `own` is true when the origin is on `prompt.own_origins`, read now.
        `delivery_id` is the delivery the adapter handed in as this prompt, whose `by` and
        `senders` the event carries as `delivery_by` and `delivery_senders` (None for a
        prompt turns did not hand in). A wake prompt includes its hidden items only while
        this call is still inside `prompt_wait_s` plus `RUNNER_ASK_MARGIN_S`; past that
        they stay queued. The event's `text` is the delivery's text as sent, for a
        delivery as for a steer: the harness's prompt may report the text as the
        harness holds it, and the listeners read what was sent. `opens` is true when the prompt opens a turn, false
        when it joins one already running; the adapter says where it knows, else it is
        true when no main-loop turn is open now.

        Once this process's code is old, an owed old-code line (`old_code`) goes last in
        the answer while it is inside the same wait. It counts as given when the answer
        returns, or, with `answer_loan`, stays lent until the caller fetches the loan
        (`detach_wake_loan`) and accepts it or puts it back. A caller that does not pass
        the answer on (`passed_on` false) takes no line."""
        if self._gone is not None:
            return (None, None) if hold_later else None
        is_own = self._own(origin)
        with self._lock:
            d = self._deliveries.get(delivery_id) if delivery_id is not None else None
            session_id = self.ledger.session_id
            if (is_own and delivery_id is None and session_id is not None
                    and submitted_session_id in (None, session_id)):
                self._end_relaunch_ask(session_id, submitted_at)
            if opens is None:
                opens = self.ledger.open is None
            if self.ledger.open is not None:
                if is_own:
                    self.ledger.open.own = True
            else:
                self._pending_own = is_own
        by, senders = (None, None) if d is None else (d.spec.by, d.spec.senders)
        if d is not None:
            text = d.spec.text
        if d is not None:
            self._move_duty(d)
        recent = self._recent_turns()
        event = self._event("prompt", text=text, origin=origin, own=is_own,
                            delivery_by=by, delivery_senders=senders, opens=opens,
                            recent_turns=recent, api=api)
        started = time.monotonic()
        context, fired = turns_listeners.ask_prompt(self.registry, event,
                                                    self.prompt_wait_s,
                                                    after=self.floors.after_call)
        with self._lock:
            late, self._late_reports = self._late_reports, []
            duty, self._note_at_prompt = self._note_at_prompt, None
        base = [t for t in (duty, context, *late) if t]
        if hold_later:
            holding, fired_at = self._hold_register(fired) if fired else ([], 0.0)
            later = self._keep_later(holding, fired_at) if holding else None
            wake = self._finish_wake_prompt(started, delivery_id)
            parts = [t for t in (*base, wake) if t]
            if later is not None and not parts:
                parts = [later.line()]
            line = self._finish_old_code_prompt(started, answer_loan=answer_loan,
                                                passed_on=passed_on)
            return turns_listeners.JOIN.join([*parts, *([line] if line else [])]) \
                or None, later
        if not fired:
            wake = self._finish_wake_prompt(started, delivery_id)
            line = self._finish_old_code_prompt(started, answer_loan=answer_loan,
                                                passed_on=passed_on)
            return turns_listeners.JOIN.join(
                [*base, *([wake] if wake else []), *([line] if line else [])]) or None
        lines = self._hold(fired, started)
        wake = self._finish_wake_prompt(started, delivery_id)
        line = self._finish_old_code_prompt(started, answer_loan=answer_loan,
                                            passed_on=passed_on)
        return turns_listeners.JOIN.join(
            [*base, *([wake] if wake else []), *lines, *([line] if line else [])]) or None

    def _recent_turns(self) -> tuple | None:
        """The session's recent turns for this prompt, when a `prompt` row asks for
        them: the most any row wants, read live from the harness; None when no row
        asks, or the harness gives none."""
        try:
            wanted = turns_listeners.recent_turns_wanted(self.registry, self.env)
        except Exception:  # noqa: BLE001 - a row's fault costs its own context
            log.warning("recent_turns: a row's ask failed", exc_info=True)
            return None
        if not wanted:
            return None
        read = getattr(self.harness, "recent_turns", None)
        if read is None:
            return ()
        try:
            turns = read(wanted)
        except Exception:  # noqa: BLE001 - unreadable turns give none
            log.warning("recent_turns: the harness gave none", exc_info=True)
            return ()
        return tuple(turns or ())

    def _reply_text(self) -> str | None:
        """The main loop's visible assistant text in the current turn so far, read live
        from the harness; None when the harness gives none or its read fails."""
        read = getattr(self.harness, "reply_text", None)
        if read is None:
            return None
        try:
            text = read()
        except Exception:  # noqa: BLE001 - unreadable reply text gives none
            log.warning("reply_text: the harness gave none", exc_info=True)
            return None
        return text if isinstance(text, str) and text else None

    def _after_tool_reply_text_askers(self, rows: list[str] | None) -> frozenset[str]:
        """The ids of the asked after-tool rows that want `reply_text` for this session."""
        wanted = None if rows is None else {i for i in rows if isinstance(i, str)}
        return frozenset(
            rid for rid, ls in self._after_tool.rows.items()
            if (wanted is None or rid in wanted)
            and turns_listeners.wants_reply_text(ls, self.env)
        )

    def _turn_reply_text_askers(self) -> frozenset[int]:
        """The `id()`s of the `turn` rows that want `reply_text` for this session."""
        return frozenset(
            id(ls) for ls in self.registry.naming("turn")
            if turns_listeners.wants_reply_text(ls, self.env)
        )

    def _hold(self, fired: list[Fired], started: float) -> list[str]:
        """Register each fired child's invocation, keep the prompt until each hold has
        ended, and return what each hold attaches: an accepted report under
        `Report from NAME:`, or at most one line naming how its invocation ended. Every
        wait runs inside the session's prompt bound, which began at `started`. The two
        halves, `_hold_register` and `_hold_wait`, run one after the other here."""
        holding, fired_at = self._hold_register(fired)
        return self._hold_wait(holding, fired_at, started)

    def _hold_register(self, fired: list[Fired]) -> tuple[list[Fired], float]:
        """The first half of a hold: register each fired child's invocation and open the
        hold of each that asked for one. Returns the holding children and the moment they
        were registered, which their caps count from."""
        fired_at = time.monotonic()
        holding: list[Fired] = []
        for f in fired:
            try:
                turns_invocations.check_id(f.invocation)
                if f.hold not in HOLDS:
                    raise ValueError(f"hold {f.hold!r} is not one of {', '.join(HOLDS)}")
            except ValueError as exc:
                log.warning("a Fired answer for %r is not read: %s", f.child, exc)
                continue
            launch_s = f.launch_s if f.launch_s is not None else f.wait_s
            early = None
            if f.hold != "none":
                # Open before the registration, so an end that comes at once finds the
                # hold open and is told by the hold's line alone.
                with self._lock:
                    if f.invocation not in self._holds \
                            and self.invocations.get(f.invocation) is None:
                        early = self._holds[f.invocation] = _Hold(f.child)
            if not self.invocations.register(f.invocation, f.child, launch_s=launch_s,
                                             life_s=f.life_s, lifetime=f.lifetime):
                if early is not None:
                    with self._lock:
                        if self._holds.get(f.invocation) is early:
                            del self._holds[f.invocation]
                continue
            with self._lock:
                self._fired_meta[f.invocation] = f
                if f.hold != "none" and early is None:
                    self._holds[f.invocation] = _Hold(f.child)
            if f.hold != "none":
                holding.append(f)
        return holding, fired_at

    def _hold_wait(self, holding: list[Fired], fired_at: float, started: float, *,
                   released: threading.Event | None = None) -> list[str]:
        """The second half of a hold: wait on each open hold, each cap counted from
        `fired_at` and every wait inside the session's prompt bound, which began at
        `started`, and return the lines the holds attach. Once `released` is set the
        holds still open close with no line and no end of their invocations, so a later
        report goes by its `late_report`."""
        bound = started + self.prompt_wait_s
        lines = []
        for f in holding:
            if released is None or not released.is_set():
                self._wait_hold(f, fired_at, bound, released)
            # The hold closes, and decides its line, in one step under the lock
            # `_invocation_ended` reads it under, so a lost end is told once: by the
            # hold's line, or by the lost line when the hold closed before the end, or
            # closed with no line after the end.
            with self._lock:
                hold = self._holds.pop(f.invocation, None) or _Hold(f.child)
                hold.open = False
                quiet = released is not None and released.is_set() and hold.text is None
                inv = self.invocations.get(f.invocation)
                end = inv.end if inv is not None else None
                line = None if quiet else _hold_line(f, inv if end else None, hold)
                if line and end in LOST_ENDS and not hold.end_seen:
                    self._hold_told.add(f.invocation)
                lost = self._lost_untold(f.invocation, hold) if quiet else None
            if quiet:
                log.info("hold.released session=%s invocation=%s child=%s",
                         self.ledger.session_id, f.invocation, f.child)
                if lost is not None:
                    self._tell_lost(**lost)
                continue
            log.info("hold.ended session=%s invocation=%s child=%s how=%s",
                     self.ledger.session_id, f.invocation, f.child, end or "waited")
            if line:
                lines.append(line)
        return lines

    def _wait_hold(self, f: Fired, fired_at: float, bound: float,
                   released: threading.Event | None) -> None:
        """Wait on one open hold until its invocation ends, its cap or the bound passes,
        or `released` is set. An `until-report` hold whose cap passed ends its invocation
        `capped`, unless the hold was released meanwhile."""
        if f.hold == "until-report":
            cap_at = fired_at + max(0.0, f.wait_s)
            if cap_at > bound - self.flight_s:
                cap_at = bound - self.flight_s
                log.info("hold %s: its cap of %g s is cut to the session's prompt bound",
                         f.invocation, f.wait_s)
            state = self._wait_invocation(f.invocation, cap_at - time.monotonic(), released)
            if released is not None and released.is_set():
                return
            if state["state"] not in (turns_invocations.ENDED, turns_invocations.UNKNOWN):
                taken = self.invocations.ended(
                    f.invocation, "capped", f"no report within {f.wait_s:g} s", by="hold")
                if not taken["taken"]:      # in flight: its report decides the end
                    self._wait_invocation(f.invocation, bound - time.monotonic(), released)
        else:
            until = min(fired_at + max(0.0, f.wait_s), bound)
            self._wait_invocation(f.invocation, until - time.monotonic(), released)

    def _wait_invocation(self, invocation: str, timeout: float,
                         released: threading.Event | None) -> dict:
        """`invocations.wait` for at most `timeout` seconds, in short steps when
        `released` may cut it short."""
        if released is None:
            return self.invocations.wait(invocation, max(0.0, timeout))
        end_at = time.monotonic() + max(0.0, timeout)
        while True:
            left = end_at - time.monotonic()
            state = self.invocations.wait(invocation, max(0.0, min(left, HOLD_STEP_S)))
            if state["state"] in (turns_invocations.ENDED, turns_invocations.UNKNOWN) \
                    or released.is_set() or left <= HOLD_STEP_S:
                return state

    def _keep_later(self, holding: list[Fired], fired_at: float) -> LaterHold:
        """Keep the open holds of a `hold_later` prompt by a new id, and let them go at
        the session's prompt bound from now when no `hold_wait` asks for them."""
        later = LaterHold(secrets.token_hex(8), tuple(f.child for f in holding),
                          max(max(0.0, f.wait_s) for f in holding), holding, fired_at)
        timer = threading.Timer(self.prompt_wait_s, self.hold_release,
                                args=(later.id, "never-asked"))
        timer.daemon = True
        later.timer = timer
        with self._lock:
            self._later[later.id] = later
        timer.start()
        return later

    def hold_wait(self, hold_id: str) -> list[str]:
        """Wait on the holds a `hold_later` prompt left open under `hold_id`, inside the
        session's prompt bound counted from now, and return the lines they attach (an
        accepted report under `Report from NAME:`, or a line naming how an invocation
        ended). An id no open hold has (released, waited on already, or never made)
        returns no line."""
        with self._lock:
            later = self._later.get(hold_id)
            if later is None or later.asked:
                return []
            later.asked = True
        if later.timer is not None:
            later.timer.cancel()
        try:
            return self._hold_wait(later.holding, later.fired_at, time.monotonic(),
                                   released=later.released)
        finally:
            with self._lock:
                self._later.pop(hold_id, None)

    def hold_release(self, hold_id: str, reason: str) -> bool:
        """Let go of the holds open under `hold_id` without waiting: each closes with no
        line and no end of its invocation, so a later report goes by its `late_report`.
        A `hold_wait` running on them returns at once. Released before any `hold_wait`
        asked, a hold that holds a placed report hands it in as a delivery of its own
        (`Report from NAME:` and its text), steered into the running turn or a turn of
        its own when none runs, since no prompt will carry it (`_steer_else_deliver`).
        Returns False when no hold is open under the id."""
        lost = []
        placed: list[tuple[str, str]] = []
        with self._lock:
            later = self._later.get(hold_id)
            if later is None or later.released.is_set():
                return False
            later.released.set()
            asked = later.asked
            if not asked:
                self._later.pop(hold_id, None)
                for f in later.holding:
                    hold = self._holds.pop(f.invocation, None)
                    if hold is None:
                        continue
                    hold.open = False
                    inv = self.invocations.get(f.invocation)
                    if hold.text is not None and inv is not None \
                            and inv.end in ("passed", "unchecked"):
                        if self._gone is None:
                            placed.append((f.invocation, f"Report from {f.child}:\n{hold.text}"))
                        continue
                    told = self._lost_untold(f.invocation, hold)
                    if told is not None:
                        lost.append(told)
        if later.timer is not None:
            later.timer.cancel()
        log.info("hold.release session=%s hold=%s children=%s reason=%s",
                 self.ledger.session_id, hold_id, ",".join(later.children), reason)
        for invocation, line in placed:
            how, d = self._steer_else_deliver(line, by="turns")
            log.info("report.release-placed session=%s invocation=%s how=%s delivery=%s",
                     self.ledger.session_id, invocation, how, d.id)
        for told in lost:
            self._tell_lost(**told)
        return True

    def _lost_untold(self, invocation: str, hold: _Hold) -> dict | None:
        """Under the endpoint lock, as `hold` closes with no line: the lost line's
        arguments for `_tell_lost` when `_invocation_ended` saw the hold open and left
        its lost end to the hold's line, which now never comes; else None."""
        if not hold.end_seen or self._gone is not None:
            return None
        inv = self.invocations.get(invocation)
        if inv is None or inv.end not in LOST_ENDS:
            return None
        return {"inv": inv, "meta": self._fired_meta.get(invocation)}

    def register_child(self, invocation: str, child: str, *, hold: str = "none",
                       wait_s: float = 0.0, launch_s: float | None = None,
                       life_s: float | None = None,
                       lifetime: str = "until-report", delivery: str = "while-running",
                       late_report: str = "at-once", keep_open: bool = False,
                       lost_notice: str = "") -> dict:
        """Register one invocation a caller fired outside a prompt (an agent firing a
        child itself): the same registration a `Fired` answer gets, with no hold. With
        `keep_open`, a child that lives until its report and still owes one (an
        invocation `open` or `in-flight`) gets nothing registered and nothing ended:
        the answer is `{state: "owed", invocation}` with that invocation's id.
        `lost_notice`, when set, is the line the session is told in place of turns' own
        when the invocation ends with no report placed."""
        turns_invocations.check_id(invocation)
        if hold not in HOLDS:
            raise ValueError(f"hold {hold!r} is not one of {', '.join(HOLDS)}")
        if not isinstance(lost_notice, str):
            raise ValueError("lost_notice is a string")
        fired = Fired(invocation, child, hold=hold, wait_s=wait_s, launch_s=launch_s,
                      life_s=life_s, lifetime=lifetime, delivery=delivery,
                      late_report=late_report, lost_notice=lost_notice)
        taken = self.invocations.register(
            invocation, child,
            launch_s=launch_s if launch_s is not None else max(wait_s, 30.0),
            life_s=life_s, lifetime=lifetime, keep_open=keep_open)
        if isinstance(taken, str):
            return {"state": turns_invocations.OWED, "invocation": taken}
        if taken:
            with self._lock:
                self._fired_meta[invocation] = fired
        return self.invocations.state(invocation)

    def place_report(self, invocation: str, text: str, *, kind: str,
                     report_kind: str = "report",
                     ref: str | None = None, by: str | None = None,
                     senders: tuple[str, ...] = ()) -> Handed | None:
        """A hand-in carrying a child's report for `invocation` (`deliver` or `steer`
        with `report`). In flight with its hold open: the text goes into the held prompt
        under `Report from NAME:` and the invocation ends `passed`. In flight with no
        hold open: `while-running` hands it in as its own way; a late `with-prompt`
        report goes where its `late_report` says (`at-once` as `while-running`,
        `next-prompt` kept for the next prompt, `wake` hidden until a tool result or its
        short wake line, `log` logged only). Ended or unknown: logged, and goes nowhere.
        A hand-in the endpoint takes is settled at once.

        The invocation's end and the report's placement are one step under the
        endpoint's lock, which a hold takes to end: a hold that runs out meanwhile sees
        the report placed and the invocation `passed`, or neither. An end that came
        first (the flight bound) leaves the report going nowhere."""
        if report_kind not in ("report", "finding"):
            raise ValueError("report_kind is report or finding")
        with self._publishing_wake_floor():
            with self._lock:
                if self._gone is not None:
                    return None
                state = self.invocations.state(invocation)["state"]
                hold = self._holds.get(invocation)
                meta = self._fired_meta.get(invocation)
                if report_kind == "finding":
                    valid = state in (turns_invocations.OPEN, turns_invocations.IN_FLIGHT)
                    if valid and meta is not None and meta.delivery == "with-prompt":
                        if meta.late_report == "wake":
                            self._keep_wake_item(meta.child, report_kind, text)
                        elif meta.late_report == "next-prompt":
                            self._late_reports.append(f"Finding from {meta.child}:\n{text}")
                        elif meta.late_report == "log":
                            log.info("finding.late-logged session=%s invocation=%s child=%s "
                                     "(%d characters)", self.ledger.session_id, invocation,
                                     meta.child, len(text))
                        else:
                            return None
                    elif valid:
                        return None
                    d = self._new(kind, text, ref, by=by, senders=tuple(senders))
                    self._settle(d, started=Started(None), ended=Ended(None, "answer"))
                    if not valid:
                        log.info("finding.nowhere session=%s invocation=%s: it is %s; its "
                                 "text goes nowhere (%d characters)", self.ledger.session_id,
                                 invocation, state, len(text))
                    return d
                passed = False
                if state == turns_invocations.IN_FLIGHT:
                    passed = self.invocations.ended(
                        invocation, "passed", "placed with the prompt"
                        if hold is not None and hold.open else "handed in", by="endpoint",
                        tell=False)["taken"]
                    if not passed:
                        state = self.invocations.state(invocation)["state"]
                into_hold = (passed and hold is not None and hold.open)
                late = (passed and not into_hold
                        and meta is not None and meta.delivery == "with-prompt"
                        and meta.late_report in ("next-prompt", "log", "wake"))
                d = None
                if into_hold or not passed or late:
                    if into_hold:
                        hold.text = text
                    elif late and meta is not None and meta.late_report == "next-prompt":
                        self._late_reports.append(f"Report from {meta.child}:\n{text}")
                        log.info("report.late-kept session=%s invocation=%s child=%s",
                                 self.ledger.session_id, invocation, meta.child)
                    elif late and meta is not None and meta.late_report == "wake":
                        self._keep_wake_item(meta.child, report_kind, text)
                    elif late:
                        log.info("report.late-logged session=%s invocation=%s child=%s "
                                 "(%d characters)", self.ledger.session_id, invocation,
                                 meta.child if meta else "?", len(text))
                    d = self._new(kind, text, ref, by=by, senders=tuple(senders))
                    self._settle(d, started=Started(None), ended=Ended(None, "answer"))
        if passed:
            self.invocations.tell_end(invocation)
        else:
            log.info("report.nowhere session=%s invocation=%s: it is %s; its text goes "
                     "nowhere (%d characters)", self.ledger.session_id, invocation, state,
                     len(text))
        return d

    def _keep_wake_item(self, child: str, kind: str, text: str) -> None:
        """Under the endpoint lock, keep one hidden item and queue its wake when idle."""
        if not self._wake_items:
            self._wake_floor_due = True
        self._wake_items.append((child, kind, text))
        self._wake_waiting = True
        turn = self.ledger.open
        if turn is None:
            self._queue_wake()

    def _take_wake_items(self) -> str | None:
        """Under the endpoint lock, take every hidden wake item as added context."""
        items, self._wake_items = self._wake_items, []
        if not items:
            return None
        self._wake_waiting = False
        self._wake_floor_due = True
        return turns_listeners.JOIN.join(
            f"{'Finding' if kind == 'finding' else 'Report'} from {child}:\n{text}"
            for child, kind, text in items)

    def _answer_on_time(self, started: float, bound_s: float) -> bool:
        """Whether a harness still waiting since `started` can show this answer."""
        return time.monotonic() - started <= bound_s + RUNNER_ASK_MARGIN_S

    def _finish_wake_prompt(self, started: float, delivery_id: str | None) -> str | None:
        """Take a wake prompt's hidden items when the harness can still show them.

        The delivery is cleared either way: this prompt was that wake. Past the
        harness's wait the items stay queued. Taken items are held as `_wake_loan`
        until the runner accepts the answer or abandons it."""
        with self._lock:
            is_wake = delivery_id is not None and delivery_id == self._wake_delivery
            items = list(self._wake_items)
            wake = (self._take_wake_items()
                    if is_wake and self._answer_on_time(started, self.prompt_wait_s)
                    else None)
            if is_wake:
                self._wake_delivery = None
            if wake is not None:
                self._wake_loan = items
        self._flush_wake_floor()
        return wake

    def _finish_wake_tool(self, started: float) -> str | None:
        """Take hidden items for a main-loop tool result the harness can still show."""
        with self._lock:
            if not self._answer_on_time(started, self.after_tool_wait_s):
                return None
            wake = self._take_wake_items()
        self._flush_wake_floor()
        return wake

    def _finish_old_code_prompt(self, started: float, *, answer_loan: bool,
                                passed_on: bool) -> str | None:
        """Take the owed old-code line for a prompt answer the harness can still show:
        counted as given now, or lent with `answer_loan`. The answer's last step."""
        if not passed_on or not self._old_code.held:
            return None
        self._look_code()
        with self._lock:
            if not self._answer_on_time(started, self.prompt_wait_s):
                return None
            line = self._old_code.take()
            if line is not None:
                if answer_loan:
                    self._old_code_loan = True
                else:
                    self._old_code.given()
        if line is not None:
            self._send_floors()
        return line

    def _finish_old_code_tool(self, started: float) -> str | None:
        """Give the owed old-code line with a main-loop tool result the harness is still
        waiting for. The runner sends nothing back for one, so it counts as given now."""
        if not self._old_code.held:
            return None
        self._look_code()
        with self._lock:
            if not self._answer_on_time(started, self.after_tool_wait_s):
                return None
            line = self._old_code.take()
            if line is not None:
                self._old_code.given()
        if line is not None:
            self._send_floors()
        return line

    def detach_wake_loan(self) -> AnswerLoan | None:
        """What the last prompt answer took with `answer_loan` and was not yet accepted
        or put back: its wake items and whether the old-code line."""
        with self._lock:
            loan = AnswerLoan(self._wake_loan, self._old_code_loan)
            self._wake_loan = None
            self._old_code_loan = False
        return loan if loan.wake or loan.old_code else None

    def accept_wake_loan(self, loan: AnswerLoan | None) -> None:
        """The runner fetched the answer that carried `loan`: its old-code line counts as
        given. Its wake items were taken already."""
        if loan is None or not loan.old_code:
            return
        with self._lock:
            self._old_code.given()

    def restore_wake_loan(self, loan: AnswerLoan | None) -> None:
        """Put `loan` back: its wake items at the front of the hidden queue, its old-code
        line owed again. A runner that abandoned the answer that carried them, or an
        answer that failed, calls this."""
        if loan is None:
            return
        with self._lock:
            if loan.wake:
                was_empty = not self._wake_items
                self._wake_items = list(loan.wake) + self._wake_items
                self._wake_waiting = True
                if was_empty:
                    self._wake_floor_due = True
            if loan.old_code:
                self._old_code.back()
        self._flush_wake_floor()
        if loan.old_code:
            self._send_floors()

    def _queue_wake(self) -> None:
        """Under the endpoint lock, queue the one visible wake line when needed."""
        if not self._wake_items or self._wake_delivery is not None:
            return
        child = self._wake_items[0][0]
        d = self._new("deliver", f"Message from {child}", by=turns_config.MODULE)
        self._wake_delivery = d.id
        self._admit(d)

    def _own(self, origin: str | None) -> bool:
        """Whether a prompt of `origin` is the person's own: the origin is on
        `prompt.own_origins`. A prompt with no origin never is."""
        if origin is None:
            return False
        try:
            listed = self._config.use(turns_config.OWN_ORIGINS)
        except Exception as exc:  # noqa: BLE001 - a config that reads nothing counts none
            log.warning("prompt.own_origins does not read (%s); the prompt is not own", exc)
            return False
        return origin in {o for o in listed or () if isinstance(o, str)}

    def after_tool(self, tool: str, *, tool_use_id: str | None = None,
                   agent_id: str | None = None, is_error: bool | None = None,
                   point: str = "after", rows: list[str] | None = None,
                   record_path: str | None = None, tool_input: dict | None = None,
                   tool_response: Any = None, tool_io_dropped: bool = False) -> str | None:
        """A tool call ran (`point` `after`), or is about to where the harness has no
        after-tool point (`pre`). Asks the after-tool rows `rows` names (every one when
        None), bounded together by `after_tool.wait_ms`; returns their texts joined, which
        the model reads after the tool. Floors are the harness's to apply: this asks
        what it is given. Hidden wake items ride a main-loop call only while it is still
        inside `after_tool.wait_ms` plus `RUNNER_ASK_MARGIN_S`; past that they stay
        queued. An owed old-code line rides such a call last, by the same test, and
        never an agent's. `record_path` is the file the call's agent writes its records
        to, when the harness knows it per call; else the harness's `record_path`.
        `tool_input` and `tool_response` are the call's input and the tool's result, for
        a tool in `after_tool_io`, or `tool_io_dropped` when they would not fit a
        message; they reach only the rows naming the tool."""
        if self._gone is not None:
            return None
        started = time.monotonic()
        if not self._after_tool.rows:
            if agent_id:
                return None
            wake = self._finish_wake_tool(started)
            line = self._finish_old_code_tool(started)
            return turns_listeners.JOIN.join(t for t in (wake, line) if t) or None
        if record_path is None:
            record_path = getattr(self.harness, "record_path", None)
        main = not agent_id
        if main:
            with self._lock:
                own: bool | None = (bool(self.ledger.open.own)
                                    if self.ledger.open is not None else False)
            askers = self._after_tool_reply_text_askers(rows)
            reply_text = self._reply_text() if askers else None
        else:
            own = None
            askers = frozenset()
            reply_text = None
        named = tool in self.after_tool_io
        event = self._event(turns_listeners.AFTER_TOOL, agent_id=agent_id or None,
                            tool=tool, tool_use_id=tool_use_id, is_error=is_error,
                            point=point, record_path=record_path, own=own,
                            reply_text=reply_text,
                            tool_input=tool_input if named and not tool_io_dropped
                            and isinstance(tool_input, dict) else None,
                            tool_response=tool_response if named and not tool_io_dropped
                            else None,
                            tool_io_dropped=True if named and tool_io_dropped else None)
        heard = self._after_tool.ask(event, rows, reply_text_rows=askers)
        wake = None if agent_id else self._finish_wake_tool(started)
        line = None if agent_id else self._finish_old_code_tool(started)
        return turns_listeners.JOIN.join(t for t in (wake, heard, line) if t) or None

    def load(self) -> None:
        """The adapter learned the session's id for the first time in this process: the
        `load` rows are told, with that id, and not waited for. The adapter raises it
        once per endpoint process."""
        if self._gone is not None:
            return
        self._ask(self._event("load"))

    def usage(self, reading: dict[str, Any]) -> None:
        """A usage reading from the harness, as given: the `usage` rows are told, with the
        time it arrived, and not waited for."""
        if self._gone is not None:
            return
        self._ask(self._event("usage", usage=reading, received_at=time.time()))

    def codex_limits(self, payload: dict[str, Any], *, kind: str,
                     received_at: float | None = None) -> None:
        """A Codex rate-limits reading, as given: `read` (the host asked) or `updated`
        (Codex pushed it). The `codex_limits` rows are told, and not waited for."""
        if self._gone is not None:
            return
        self._ask(self._event("codex_limits", payload=payload, kind=kind,
                              received_at=time.time() if received_at is None
                              else received_at))

    def _ask(self, event: SessionEvent, *, wait: bool = False,
             reply_text_listeners: frozenset[int] | None = None,
             wait_s: float | None = None) -> str | None:
        return turns_listeners.ask(self.registry, event,
                                   self.listen_wait_s if wait_s is None else wait_s,
                                   wait=wait,
                                   after=self.floors.after_call,
                                   reply_text_listeners=reply_text_listeners)

    def gate_floors(self) -> dict[str, int]:
        """Each after-tool row's floor, plus `WAKE_FLOOR_ROW` at 0 while hidden items wait
        and `OLD_CODE_FLOOR_ROW` at 0 while the old-code line is owed.

        A harness that skips the main-loop after-tool trip until some row's floor is
        met still makes the trip then. Each row is absent once its context is taken.
        `Floors.values` stays the listener rows alone."""
        self._look_code()
        with self._lock:
            owed = self._old_code.owed()
            self._old_code.floor = owed
        out = self.floors.values()
        if self._wake_waiting:
            out[WAKE_FLOOR_ROW] = 0
        if owed:
            out[OLD_CODE_FLOOR_ROW] = 0
        return out

    def _send_floors(self) -> None:
        """Hand the harness the gate map. Re-reads it under `_floor_send`, so the last
        sender sees the latest listener floors and whether wake items wait."""
        tell = getattr(self.harness, "floors_changed", None)
        if tell is None:
            return
        with self._floor_send:
            try:
                tell(self.gate_floors())
            except Exception:  # noqa: BLE001 - a send's fault costs the line
                log.exception("the floors could not be sent")

    def _flush_wake_floor(self) -> None:
        """Send the floor map when a keep or a take changed whether items are waiting.

        Outside the endpoint lock: a floors line is not written under it."""
        with self._lock:
            due = self._wake_floor_due
            self._wake_floor_due = False
        if due:
            self._send_floors()

    @contextlib.contextmanager
    def _publishing_wake_floor(self):
        """Flush a wake-floor change once the caller's endpoint lock is released."""
        try:
            yield
        finally:
            self._flush_wake_floor()

    def _floors_changed(self, _values: dict[str, int]) -> None:
        """A listener floor changed. The snapshot is ignored: the send re-reads."""
        self._send_floors()

    def turn_started(self, turn_id: str | None, delivery_id: str | None = None, *,
                     held: bool = False, command: str | None = None,
                     prompted: bool | None = None) -> None:
        """A main-loop turn started. `delivery_id` is the adapter's tie: the
        delivery that took this turn, or None for the person's own turn.

        `held`: which delivery took the turn is decided only after it started (Claude
        Code's tie). The ledger opens the turn now, so `facts()` and a
        start's re-check see it, but its `TurnStarted` (and its `TurnEnded`, if it ends
        first) wait for `turn_tied` or `turn_released`.

        `command`: the turns command the harness runs this turn for (`compact`, on a
        harness that runs a compaction as a turn); such a turn opens with no delivery.

        `prompted`: whether the prompt that opened this turn is one whose `prompt` the
        harness asked, where the harness can tell (None where it can't). A pending own
        mark belongs to the prompt that set it and is spent here: a turn the harness says
        no asked prompt opened (`prompted=False`, as after a prompt another hook blocked,
        then a turn a background task's notice opened) is never own."""
        if held:
            with self._lock:
                if self._gone is not None:
                    return
                own = self._pending_own and prompted is not False
                self._pending_own = False
                previous, turn = self.ledger.started(turn_id, None, held=True, own=own)
                if previous is not None:
                    log.warning("turn %s started while turn %s was open; that one ends as "
                                "error", turn_id, previous.turn_id)
                    self._turn_closed(previous)
                self._held.append(turn)
                self._cond.notify_all()
            return
        with self._lock:
            if self._gone is not None:
                return
            d = self._deliveries.get(delivery_id) if delivery_id else None
            if delivery_id and (d is None or d.state not in (_QUEUED, _INFLIGHT)):
                log.warning("turn %s names delivery %s, which is not waiting to start; "
                            "it counts as the person's turn", turn_id, delivery_id)
                delivery_id, d = None, None
            if command is not None:
                delivery_id, d = None, None
            own = (self._pending_own and prompted is not False and delivery_id is None
                   and command is None)
            self._pending_own = False
            previous, turn = self.ledger.started(turn_id, delivery_id, command=command,
                                                 own=own)
            if previous is not None:
                log.warning("turn %s started while turn %s was open; that one ends as "
                            "error", turn_id, previous.turn_id)
                self._turn_closed(previous)
            if d is not None:
                d.state = _STARTED
                d.turn = turn
                d.started = Started(turn_id)
                if self._inflight == d.id:
                    self._inflight = None
                with contextlib.suppress(ValueError):
                    self._queue.remove(d.id)
            self._emit(self._turn_started(turn))
            self._cond.notify_all()
        if d is not None:
            self._move_duty(d)

    def turn_ended(self, turn_id: str | None, outcome: str, *,
                   answer: str | None = None, error: str | None = None,
                   reply_text: str | None = None,
                   stop_reason: str | None = None,
                   synthetic: bool = False, error_kind: str | None = None,
                   resets_at: float | None = None) -> None:
        """The open main-loop turn ended with `outcome` (one of `results.OUTCOMES`).
        `answer` is the turn's final text where the harness gives it, `reply_text` its
        full visible assistant text where the harness already holds it, and `error` its
        one-line error where it gives one. `stop_reason` is the ACP reason where that
        transport gives one. Every delivery the turn took ends with it."""
        if outcome not in OUTCOMES:
            log.warning("turn %s ended with outcome %r, not one of %s; it counts as "
                        "error", turn_id, outcome, ", ".join(OUTCOMES))
            outcome = "error"
        if self._gone is not None:
            return
        turn_askers = self._turn_reply_text_askers()
        resolved_reply = reply_text if isinstance(reply_text, str) and reply_text else None
        if turn_askers and resolved_reply is None:
            resolved_reply = self._reply_text()
            if resolved_reply is None and isinstance(answer, str) and answer:
                resolved_reply = answer
        with self._lock:
            if self._gone is not None:
                return
            stream, self._stream = self._stream, None   # its stream ends with it
            turn = self.ledger.ended(outcome)
            if turn is None:
                # Its start went to another load of the harness's plugin, or the endpoint
                # ended a carried turn first: the end still reaches every watcher.
                log.warning("turn %s ended while no turn was open; it ends with no "
                            "deliveries", turn_id)
                self._emit(TurnEnded(turn_id, self.ledger.session_id, self.ledger.turn_number,
                                     outcome, (), None, error, None, synthetic, error_kind,
                                     resets_at))
                return
            turn.answer = answer
            turn.error = error
            turn.stop_reason = stop_reason
            turn.synthetic = synthetic
            turn.error_kind = error_kind
            turn.resets_at = resets_at
            turn.reply_text = resolved_reply
            turn.reply_text_askers = turn_askers
            if turn.held and stream is not None and stream.turn_id == turn.turn_id:
                self._ended_streams[stream.turn_id] = stream   # out at the tie
            if turn_id is not None and turn.turn_id is not None and turn_id != turn.turn_id:
                log.warning("turn %s ended while the ledger held turn %s open; the open "
                            "one ends", turn_id, turn.turn_id)
            self._turn_closed(turn)
            self._cond.notify_all()
        self._pump()

    def turn_carried(self, turn_id: str) -> bool:
        """A main-loop turn a load of the harness's plugin took over from an earlier load
        (on Claude Code, a runner loaded again while the turn ran) is open. With no turn
        open, the ledger opens it with no delivery, marked `carried`, and its `TurnStarted`
        goes out; with one open, nothing changes. True when it opened the turn."""
        with self._lock:
            if self._gone is not None or self.ledger.open is not None:
                return False
            _, turn = self.ledger.started(turn_id, None)
            turn.carried = True
            self._emit(self._turn_started(turn))
            self._cond.notify_all()
        return True

    def end_carried(self, turn_id: str | None, why: str) -> bool:
        """End the open turn as `error` when it is a carried turn (`turn_carried`) and,
        when `turn_id` is given, the turn of that id; any other open turn stays. `why` goes
        in the log line. True when it ended the turn."""
        with self._lock:
            turn = self.ledger.open
            if (self._gone is not None or turn is None or not turn.carried
                    or (turn_id is not None and turn.turn_id != turn_id)):
                return False
            log.warning("the carried turn %s ends as error: %s", turn.turn_id, why)
            self.ledger.ended("error")
            self._turn_closed(turn)
            self._cond.notify_all()
        self._pump()
        return True

    def turn_ending(self, turn_id: str | None) -> None:
        """The harness was told the open turn may end (on Codex, an unblocked Stop
        answer). The turn stays open until `turn_ended`, so `turn_open` holds and an
        only-if-idle delivery is still refused, but it takes no more steers: a `steer`
        reads `idle`, and a plain `deliver` waits and starts a new turn after it. Codex can
        write a text it takes in that gap into the turn and complete the turn without
        answering it."""
        with self._lock:
            turn = self.ledger.open
            if self._gone is not None or turn is None:
                return
            if turn_id is not None and turn.turn_id is not None and turn_id != turn.turn_id:
                log.warning("turn %s is ending while the ledger holds turn %s open; the "
                            "open one takes steers still", turn_id, turn.turn_id)
                return
            self.ledger.ending()

    def turn_tied(self, turn_id: str | None, delivery_id: str) -> bool:
        """The held turn `turn_id` took `delivery_id` (the tie decided): its events go out
        in order, naming the delivery, and the delivery reads `Started` (and `Ended`, if
        the turn has ended). True when the tie took; False when there was no such held
        turn or the delivery was no longer waiting to start, and then the turn, if held,
        is released as the person's."""
        with self._lock:
            turn = self._held_turn(turn_id)
            if turn is None:
                log.warning("tie of delivery %s to turn %s: no such held turn",
                            delivery_id, turn_id)
                return False
            d = self._deliveries.get(delivery_id)
            if d is None or d.state not in (_QUEUED, _INFLIGHT):
                log.warning("tie of turn %s to delivery %s, which is not waiting to "
                            "start; the turn counts as the person's", turn_id, delivery_id)
                d = None
            self._decide(turn, d)
        if d is not None:
            self._move_duty(d)
        self._pump()
        return d is not None

    def turn_released(self, turn_id: str | None) -> None:
        """The held turn `turn_id` took no delivery: its events go out as the person's."""
        with self._lock:
            turn = self._held_turn(turn_id)
            if turn is not None:
                self._decide(turn, None)

    def lost(self, delivery_id: str, reason: str) -> None:
        """The adapter cannot say which turn, if any, took a delivery it was handed (on
        Claude Code a submit's window closed with no turn tied; on Codex a request Codex
        was sent, a `turn/start` or `turn/steer`, that the host could not tie to a turn:
        no answer came, or no turn it had not already reported was in progress; the
        reason starts `untied`; a steer Codex did not answer). It answers `Lost` and frees
        its slot."""
        with self._lock:
            d = self._deliveries.get(delivery_id)
            if d is None or d.state == _DONE:
                return
            if d.id == self._wake_delivery:
                self._wake_delivery = None
            self._unsteer(d)
            lost = Lost(reason)
            for handed in self._fork_report_chain(d):
                self._settle(handed, started=lost if handed.started is None else None,
                             ended=lost)
            if self._inflight == d.id:
                self._inflight = None
            with contextlib.suppress(ValueError):
                self._queue.remove(d.id)
            ended_id = self._end_lost_fork_invocation(d, reason)
            self._chat_delivery(d, "failed", reason)
        if ended_id is not None:
            self.invocations.tell_end(ended_id)
        self._pump()

    def is_waiting(self, delivery_id: str) -> bool:
        """Whether a delivery handed to the adapter still waits to start (not tied,
        refused, lost or expired)."""
        with self._lock:
            d = self._deliveries.get(delivery_id)
            return d is not None and d.state in (_QUEUED, _INFLIGHT) and not d.expired

    def delivery_text(self, delivery_id: str) -> str | None:
        """The text of a delivery the endpoint still keeps, or None."""
        with self._lock:
            d = self._deliveries.get(delivery_id)
            return None if d is None else d.spec.text

    def learn_session(self, session_id: str | None) -> bool:
        """The adapter learned the session's id (on Claude Code the runner sends it on
        every load). True when it changed; `hello.json` follows it."""
        with self._lock:
            return self._gone is None and self._learn_session(session_id)

    def _learn_session(self, session_id: str | None) -> bool:
        """Under the lock, move to a new id and end the previous id's relaunch request."""
        old = self.ledger.session_id
        if not self.ledger.new_session(session_id):
            return False
        if old is not None:
            relaunch_ask.end(self.layout.state_dir(self.env), old)
            self._last_own_prompt_at = None
        self._rewrite_hello()
        return True

    def _end_relaunch_ask(self, session_id: str, submitted_at: float | None) -> None:
        """Under the lock, a late report of an earlier prompt leaves a newer ask alone."""
        at = time.time() if submitted_at is None else submitted_at
        last = self._last_own_prompt_at
        self._last_own_prompt_at = at if last is None else max(last, at)
        state_dir = self.layout.state_dir(self.env)
        asked_at = relaunch_ask.standing(state_dir, session_id)
        if asked_at is not None and asked_at <= at:
            relaunch_ask.end(state_dir, session_id)

    def relaunch_asked_at(self, session_id: str) -> float | None:
        """Read the standing request for the endpoint's current session id."""
        with self._lock:
            if self._gone is not None or session_id != self.ledger.session_id:
                return None
            return relaunch_ask.standing(self.layout.state_dir(self.env), session_id)

    def request_relaunch(self, session_id: str, *, asked_at: float,
                         prompt_agent: bool) -> str | None:
        """Record the Claude runner's request. Return a reason if it was not taken."""
        with self._lock:
            if self._gone is not None or session_id != self.ledger.session_id:
                return "the session changed or ended"
            last = self._last_own_prompt_at
            if last is not None and last >= asked_at:
                return "you sent a line of your own after the command"
            state_dir = self.layout.state_dir(self.env)
            standing = relaunch_ask.standing(state_dir, session_id)
            if standing is not None and standing > asked_at:
                return "a newer request is already standing"
            try:
                relaunch_ask.record(state_dir, session_id, at=asked_at)
            except OSError as exc:
                log.warning("the relaunch request could not be kept: %s", exc)
                return "turns could not keep the request on disk"
            should_prompt = prompt_agent and not any(
                d.spec.by == turns_config.MODULE and d.spec.text == relaunch_ask.PROMPT
                and d.state in (_QUEUED, _INFLIGHT, _STEERING)
                for d in self._deliveries.values())
        if should_prompt:
            self._steer_else_deliver(relaunch_ask.PROMPT, by=turns_config.MODULE)
        return None

    def entering(self, delivery_id: str) -> str | None:
        """A delivery is about to take effect: an only-if-idle one is re-checked against
        the ledger version its answer saw (`busy-turn`, `stale-turn`). A reason refuses it
        (the delivery answers `Refused`); None lets it in. Any other delivery passes
        untouched."""
        with self._lock:
            d = self._deliveries.get(delivery_id)
            if d is not None and d.expired:
                return EXPIRED
            if d is None or d.state != _INFLIGHT:
                return "gone" if self._gone is not None else None
            if d.id == self._wake_delivery and not self._wake_items:
                self._wake_delivery = None
                self._refuse(d, "dropped")
                reason = "dropped"
            elif not d.spec.only_if_idle:
                return None
            else:
                reason = _moved(self.ledger.read(), d.version_seen)
                if reason is not None:
                    self._refuse(d, reason)
        if reason is not None:
            self._pump()
        return reason

    def on_refused(self, delivery_id: str, reason: str) -> None:
        """The adapter refused a delivery it was handed (a failed check where it took
        effect, a steer the harness had no turn for, a harness that would not take the
        text). The text never ran. A reason the contract does not name for a delivery
        (an adapter's own word, such as `gone` for a hand-off that failed) reads
        `unsupported`: the harness turned it down after the endpoint offered it.

        A steer asked with `deliver_if_refused` and refused `idle` or `loading` hands its
        text to `deliver` once, after the lock is released (`_fall_back`)."""
        if reason not in DELIVERY_REFUSALS and reason != EXPIRED:
            log.info("delivery %s refused by the adapter (%s); it reads unsupported",
                     delivery_id, reason)
            reason = "unsupported"
        with self._lock:
            d = self._deliveries.get(delivery_id)
            if d is None or d.state == _DONE:
                return
            if d.id == self._wake_delivery:
                self._wake_delivery = None
            self._unsteer(d)
            refused = Refused(reason)
            chain = self._fork_report_chain(d)
            self._refuse(chain[0], reason)
            for handed in chain[1:]:
                self._settle(handed,
                             started=refused if handed.started is None else None,
                             ended=refused)
            ended_id = self._end_lost_fork_invocation(d, reason)
            self._chat_delivery(d, "failed", reason)
            fall_back = d.spec.kind == "steer" and d.deliver_if_refused
        if ended_id is not None:
            self.invocations.tell_end(ended_id)
        if fall_back:
            self._fall_back(d, reason)
        self._pump()

    def on_steered(self, delivery_id: str) -> None:
        """The harness took a steer into the running turn (Claude: `$.session.append`
        resolved without a deny; Codex: `turn/steer` answered). The delivery reads
        `Started` on the turn it was recorded against, the turn lists it, and watchers get
        `turn.steered`. A steer that started the run limit again is told to the parent
        again from here (`_renew_at_parent`). A word on a steer that has settled meanwhile
        (expired, the endpoint ending) changes nothing."""
        with self._lock:
            d = self._deliveries.get(delivery_id)
            if d is None or d.state != _STEERING or d.turn is None:
                log.info("steer %s confirmed after it settled; it changes nothing",
                         delivery_id)
                return
            turn = d.turn
            d.state = _STARTED
            d.started = Started(turn.turn_id)
            if self.reporter is not None:
                self.reporter.confirmed(d.id)
            if turn is self.ledger.open or turn in self._held:
                turn.steered.append(d.id)
                if not turn.held:
                    self._emit(self._turn_steered(turn, d.id))
            else:
                # The harness reported the turn's end before its word on the steer: the
                # text went into a turn whose `turn.ended` has gone out without it.
                log.warning("steer %s confirmed after its turn %s ended; it ends with "
                            "that turn", d.id, turn.turn_id)
                self._settle(d, ended=Ended(turn.turn_id, turn.outcome or "error",
                                            answer=turn.answer))
            self._cond.notify_all()
            self._chat_delivery(d, "steered")
        self._renew_at_parent(d)

    def on_steer_held(self, delivery_id: str) -> None:
        """The harness took a steer, but the turn it went into ended before any request
        carried it, and the harness holds the text for the session's next request (Claude
        Code's plugin note). The steer leaves that turn, whose `turn.ended` then does not
        name it, and waits to open a turn of its own, ahead of every queued delivery: it
        goes to the adapter's `submit` once no turn runs and none is in flight, and the
        turn it opens names it, its end settling the steer; where another turn's request
        carried the text first, the adapter says so instead (`on_steer_carried`).

        The word may come for the turn the steer opened: that turn ended too before any
        request carried the text (a compaction inside its first request dropped what the
        harness held). The steer leaves it the same way, that turn's `turn.ended` not
        naming it, and opens one more turn, once: a second such word changes nothing, and
        the steer ends with its turn. A word on a steer that has settled, or on a delivery
        that is no steer, changes nothing."""
        with self._lock:
            d = self._deliveries.get(delivery_id)
            if (self._gone is not None or d is None or d.spec.kind != "steer"
                    or d.state not in (_STEERING, _STARTED) or d.expired):
                log.info("steer %s reported held after it settled; it changes nothing",
                         delivery_id)
                return
            turn = d.turn
            if turn is not None and turn.delivery_id == d.id:
                if d.missed:
                    log.warning("steer %s was missed again by turn %s, which it opened; "
                                "it ends with that turn", d.id, turn.turn_id)
                    return
                d.missed = True
                turn.delivery_id = None
                log.warning("steer %s was missed by turn %s, which it opened; it opens "
                            "one more turn", d.id, turn.turn_id)
            elif turn is not None and d.id in turn.steered:
                turn.steered.remove(d.id)
            log.info("steer %s was held at the end of turn %s; it opens a turn of its own",
                     d.id, turn.turn_id if turn is not None else None)
            self._drop_restart(d)
            d.turn = None
            d.state = _QUEUED
            d.handed_at = None
            self._queue.appendleft(d.id)
            self._cond.notify_all()
            self._chat_delivery(d, "held")
        self._renew_at_parent(d)        # its own turn has the whole limit from its start
        self._pump()

    def on_steer_carried(self, delivery_id: str) -> bool:
        """A held steer handed to `submit` needs no turn of its own: a request of another
        turn carried the text the harness held (the person's prompt went first, or a
        delivery handed before the steer was reported held), and the adapter submitted
        nothing. With a main-loop turn open, the one whose requests carry the text, the
        steer joins it as a steer: it reads `Started` on it, watchers get `turn.steered`,
        and it ends with that turn. With none open it ends with the last turn that ended,
        the one that carried it, whose `turn.ended` has gone out without it. False,
        changing nothing, for a delivery that is no steer waiting to start, or when no
        turn has ended yet."""
        with self._lock:
            d = self._deliveries.get(delivery_id)
            turn = self.ledger.open
            if (self._gone is not None or d is None or d.spec.kind != "steer"
                    or d.state not in (_QUEUED, _INFLIGHT)
                    or (turn is None and self._last_closed is None)):
                return False
            if self._inflight == d.id:
                self._inflight = None
            with contextlib.suppress(ValueError):
                self._queue.remove(d.id)
            if self.reporter is not None:
                self.reporter.confirmed(d.id)
            if turn is not None:
                log.info("steer %s needs no turn of its own: turn %s carries it", d.id,
                         turn.turn_id)
                d.state = _STARTED
                d.turn = turn
                d.started = Started(turn.turn_id)
                turn.steered.append(d.id)
                if not turn.held:
                    self._emit(self._turn_steered(turn, d.id))
            else:
                last = self._last_closed
                log.info("steer %s needs no turn of its own: turn %s carried it", d.id,
                         last.turn_id)
                self._settle(d, ended=Ended(last.turn_id, last.outcome or "error",
                                            answer=last.answer))
            self._cond.notify_all()
            self._chat_delivery(d, "steered")
        self._pump()
        return True

    def on_stop(self, facts: StopFacts) -> str | None:
        """A Stop of the main loop: a reporting child's check first (`report`), the
        `stop` listeners, then the stop handler. A string holds the turn open with that
        text as the reason; None (no handler, no answer in time) lets it end. Each step
        waits what is left of `stop_handler.wait_ms`, counted from the end of the report
        check's own wait when it has one (`await_s`), so all stay inside the session's
        Stop bound (`stop_bound_s`), which the harness waits past. A second try
        (`stop_hook_active`) still tells the listeners but ignores their answers, so a
        listener holds a Stop once; the report check and the handler act on it as on
        any Stop."""
        started = time.monotonic()
        if self.reporter is not None and self._gone is None:
            refused, started = self._report_stop(started)
            if refused:
                return refused
        left_s = max(0.0, self.stop_wait_s - (time.monotonic() - started))
        listener_wait_s = min(self.listen_wait_s, left_s)
        listener_reason = turns_listeners.ask(
            self.registry,
            self._event("stop", turn_id=facts.turn_id),
            listener_wait_s,
            after=self.floors.after_call,
        )
        if listener_reason and facts.stop_hook_active is not True:
            return listener_reason
        with self._lock:
            holder = self._holder
            if holder is None or self._gone is not None:
                return None
            ask_id = next(self._asks)
            slot: list = [threading.Event(), None]
            holder.asks[ask_id] = slot
            holder.conn.notify_threadsafe(protocol.STOP_ASKED,
                                          {"ask": ask_id, "facts": facts.to_wire()})
        slot[0].wait(max(0.0, self.stop_wait_s - (time.monotonic() - started)))
        with self._lock:
            # An answer counts only while its ask is open: once it is taken off here,
            # `stop_answer` reads the ask as unknown and answers `taken: false`.
            holder.asks.pop(ask_id, None)
            answered, answer = slot[0].is_set(), slot[1]
        if not answered:
            log.info("the stop handler did not answer Stop %s within %d ms; the turn ends",
                     ask_id, int(self.stop_wait_s * 1000))
            return None
        return answer if isinstance(answer, str) and answer else None

    def _report_stop(self, started: float) -> tuple[str | None, float]:
        """A reporting child's check at a Stop: a refusal's reason or None, and the time
        the rest of the Stop counts `stop_handler.wait_ms` from.

        The Stop takes the candidate's verdict (`Reporter.judge`): the check ran when the
        report was handed in, and while it still runs the Stop waits for it. A Stop whose
        only refusal would be `AWAITING` (`Reporter.waits_for_reply`) waits for the
        awaited steer, never past the run limit's seconds. Both waits end at one deadline:
        `await_s` from the Stop's start, or when that is 0 within the Stop's own wait. Any
        steer the fork has not seen ends the reply's wait at once. Nothing is held while
        it waits: the condition's wait releases the lock `steer` admits under, and a
        landing verdict or a newer report wakes it, so the candidate decided is the
        current one. After a wait of its own (`await_s` above 0) the rest of the Stop
        counts from the wait's end. The decision is taken under the lock `steer` admits
        under, and one that lets the Stop through marks the open turn ending there, so no
        steer is admitted after it; the parent is told outside the lock."""
        reporter = self.reporter
        deadline = started + (self.await_s if self.await_s > 0 else
                              max(0.0, self.stop_wait_s - AWAIT_MARGIN_S))
        with self._lock:
            judged = reporter.judge()
            while (self._gone is None and time.monotonic() < deadline
                   and (reporter.checking(judged)
                        or (not self._past_limit() and reporter.waits_for_reply(judged)))):
                self._cond.wait(min(AWAIT_STEP_S, max(0.0, deadline - time.monotonic())))
                judged = reporter.judge()
        if self.await_s > 0:
            started = time.monotonic()
        with self._lock:
            judged = reporter.judge()
            reason, act = reporter.decide(judged, past_limit=self._past_limit(),
                                          can_search=not self._limit_reached())
            if act is not None:
                self.ledger.ending()
        if act is not None:
            act()
        return reason, started

    def _await_bound(self, await_s: float) -> float:
        """This session's wait for an awaited steer at its Stop, past `stop_wait_s`, from
        `report.await_wait_ms` in seconds: 0 unless the duty names `await_by` and the
        harness can steer; capped at the run limit's seconds, and so that the Stop bound
        plus `STOP_MARGIN_S` stays within the harness's `stop_ceiling_s`."""
        reporter = self.reporter
        if (reporter is None or reporter.duty.await_by is None
                or "steer" not in self.harness.can):
            return 0.0
        if reporter.limit_s:
            await_s = min(await_s, float(reporter.limit_s))
        ceiling_s = getattr(self.harness, "stop_ceiling_s", None)
        if ceiling_s is not None:
            await_s = min(await_s, ceiling_s - STOP_MARGIN_S - self.stop_wait_s)
        return max(0.0, await_s)

    def _wake_waiters(self) -> None:
        """Wake what waits on the endpoint's condition: a Stop waiting on its report's
        verdict reads the current one."""
        with self._lock:
            self._cond.notify_all()

    def _settle_report(self, invocation: str) -> None:
        """On a thread of its own, after a turn ended with a candidate its Stop never
        decided: wait for its verdict, with no bound of its own (the launcher ends the
        child, and `gone` then settles it), and decide it once (`Reporter.settle_held`)."""
        reporter = self.reporter
        if reporter is None:
            return
        reporter.wait_verdict()
        with self._lock:
            if self._gone is not None:
                return
            act = reporter.settle_held(turns_report.TURN_ENDED_FIRST, invocation=invocation)
        if act is not None:
            log.info("report.settled session=%s invocation=%s: its turn ended before its "
                     "Stop answered", self.ledger.session_id, invocation)
            act()

    def _past_limit(self) -> bool:
        """Under the lock: whether the open turn of a reporting child with a seconds run
        limit has run past it, counted from the turn's start or its latest restart."""
        turn = self.ledger.open
        limit_s = self.reporter.limit_s if self.reporter is not None else 0
        if not limit_s or turn is None or not turn.started_at:
            return False
        return time.time() - (turn.limit_started_at or turn.started_at) >= limit_s

    def _limit_reached(self) -> bool:
        """Under the lock: whether the run limit refuses the open turn's tools by now: past
        its seconds, or with its calls spent."""
        turn = self.ledger.open
        return self._past_limit() or (turn is not None and turns_run_limit.calls_spent(
            self.ledger.session_id, turn.started_at, self.env))

    def hold_report(self, text: str) -> str:
        """The reporting child handed in `text`: its reporter keeps it as the candidate
        and answers (`Reporter.hold`). Raises `report.NoReportOwed` or `ValueError`."""
        with self._lock:
            can_search = not self._limit_reached()
        return self.reporter.hold(text, can_search=can_search)

    def _may_restart_limit(self) -> bool:
        """Whether a steer can start this session's run limit again, as far as the session
        itself goes: a child session that reports to its parent, with a seconds limit, on a
        harness whose guards read the restart."""
        reporter = self.reporter
        return bool(reporter is not None and reporter.limit_s
                    and reporter.duty.target == "parent" and self.harness.guards_read_restarts)

    def _learn_parent(self) -> None:
        """On a thread of its own, from the endpoint's start: learn whether the parent's
        endpoint can count this child's life bound again (`parent_renews_life`). No answer
        within `RENEW_FOR_S`, or an endpoint too old for the call, leaves it False."""
        answer = self._until_answered(self.reporter.parent_renews_life)
        self.parent_renews_life = answer is True
        if answer is not True:
            log.info("run-limit.no-restarts session=%s parent=%s: %s; a steer will not start "
                     "the run limit again", self.ledger.session_id, self.reporter.duty.parent,
                     "its endpoint did not answer" if answer is None
                     else "its turns is too old to move the life bound")

    def _renew_at_parent(self, d: Handed) -> None:
        """Outside the lock, when steer `d` was admitted, when the harness took it and when
        it was held for a turn of its own: if it started the run limit again, tell the
        parent, so the child's life bound there counts again too. The admission tells it at
        once because a harness may take the steer only after a tool call that outlasts the
        old bound. A steer then not taken leaves the bound later than it need be; the
        child's own limit still ends it.

        One thread tells for an invocation, one word at a time (`_tell_renewals`); asked
        while it runs, it sends one more word after the one in flight."""
        reporter = self.reporter
        if not d.limit_restarted or reporter is None or not reporter.owes:
            return
        invocation = reporter.duty.invocation
        with self._lock:
            running = invocation in self._renewing
            self._renewing[invocation] = True
        if not running:
            threading.Thread(target=self._tell_renewals, args=(invocation,), daemon=True,
                             name="turns-endpoint-renew").start()

    def _tell_renewals(self, invocation: str) -> None:
        """On a thread of its own: tell the parent that the time limit of `invocation`
        started again, and again for as long as a newer word came meanwhile."""
        reporter = self.reporter
        while True:
            with self._lock:
                if not self._renewing[invocation]:
                    del self._renewing[invocation]
                    return
                self._renewing[invocation] = False
            answer = self._until_answered(lambda: reporter.renew_life(invocation))
            with self._lock:
                newer = self._renewing[invocation]
            if answer is None:
                if not newer:
                    log.warning("run-limit.parent-untold session=%s invocation=%s: the parent "
                                "was not told that the time limit started again; its older "
                                "life bound stands", self.ledger.session_id, invocation)
            elif answer.get("taken") is not True and reporter.owes:
                self._log_not_renewed(invocation, answer)

    def _log_not_renewed(self, invocation: str, answer: Mapping[str, Any]) -> None:
        """The parent's `answer` moved no life bound while the child still owes a report:
        the invocation had ended, or it is open with no bound to move or one just passed."""
        if answer.get("end") is not None:
            log.warning("run-limit.parent-ended session=%s invocation=%s: the invocation had "
                        "ended %s before the parent was told that the time limit started "
                        "again", self.ledger.session_id, invocation, answer.get("end"))
        else:
            log.info("run-limit.parent-not-renewed session=%s invocation=%s: the parent holds "
                     "it %s and moved no life bound when told that the time limit started "
                     "again", self.ledger.session_id, invocation, answer.get("state"))

    def _until_answered(self, ask: Callable[[], Any]) -> Any:
        """`ask()` again every `RENEW_STEP_S` while it answers None, for `RENEW_FOR_S` at
        most and while the endpoint serves; its answer, or None."""
        deadline = time.monotonic() + RENEW_FOR_S
        while True:
            answer = ask()
            if answer is not None or time.monotonic() >= deadline \
                    or self._stopping.wait(RENEW_STEP_S):
                return answer

    def _restart_limit(self, d: Handed, turn: Turn) -> None:
        """Under the lock: steer `d`, asked with `restart_limit` and admitted into `turn`,
        starts the run limit's seconds again, and its text gains the line that says so
        (left out once the turn's calls are spent, when time alone admits none). Only in a
        session that may restart it (`_may_restart_limit`), still owes its report, and
        whose parent can move its own bound; anywhere else nothing moves."""
        reporter = self.reporter
        d.limit_restarted = (self._may_restart_limit() and reporter.owes
                             and self.parent_renews_life)
        if not d.limit_restarted:
            return
        turn.limit_restarts[d.id] = time.time()
        if not turns_run_limit.calls_spent(self.ledger.session_id, turn.started_at, self.env):
            line = turns_report.LIMIT_RESTARTED_LINE.format(seconds=reporter.limit_s)
            d.spec = replace(d.spec, text=f"{d.spec.text}\n\n{line}")
        log.info("run-limit.restarted session=%s steer=%s turn=%s", self.ledger.session_id,
                 d.id, turn.turn_id)

    def _drop_restart(self, d: Handed) -> None:
        """Under the lock: the turn steer `d` was recorded against did not take it, so the
        turn's run limit no longer counts from it: the latest restart still standing
        counts, else the turn's start. Another turn's restarts are left as they are. A
        steer asked with `restart_limit` is no longer a prompt to the report's check
        either, whether or not it restarted the limit."""
        if self.reporter is not None and d.limit_restarted is not None:
            self.reporter.prompt_not_taken(d.id)
        if d.turn is not None:
            d.turn.limit_restarts.pop(d.id, None)

    def _steer_limit_line(self) -> None:
        """Steer `report.LIMIT_LINE` into a reporting child's open turn once it passes its
        run limit, once a turn, under `at_limit` `as-is`."""
        reporter = self.reporter
        if reporter is None or reporter.duty.at_limit != "as-is" or not reporter.limit_s:
            return
        with self._lock:
            turn = self.ledger.open
            if (self._gone is not None or turn is None or turn.ending or turn.held
                    or turn is self._limit_told or not reporter.owes
                    or not self._past_limit()):
                return
            self._limit_told = turn
        d = self.steer(turns_report.LIMIT_LINE, by=turns_config.MODULE, own=True)
        if d.early is not None:
            with self._lock:
                if self._limit_told is turn:
                    self._limit_told = None     # refused: the next tick tries again

    def command_entering(self, request_id: str) -> str | None:
        """A session command is about to take effect: the re-check. A reason
        refuses it."""
        with self._lock:
            c = self._commands.get(request_id)
            if c is not None and c.expired:
                return EXPIRED
            if c is None or c.result is not None:
                return "gone" if self._gone is not None else None
            reason = _moved(self.ledger.read(), c.version_seen)
            if reason is not None:
                self._settle_command(c, Refused(reason))
            return reason

    def command_settled(self, request_id: str, result: Ran | Failed | Refused) -> None:
        """A command the adapter was handed ran, failed or was refused."""
        with self._lock:
            c = self._commands.get(request_id)
            if c is not None and c.result is None:
                self._settle_command(c, result)

    def command_took_effect(self, request_id: str) -> bool:
        """The command took effect (a `clear`'s call returned without a withdrawal; a
        compaction's Ready, which the core marks itself). With `stop_shells` the adapter
        stops the shells from here: `PENDING_TTL_S` no longer counts, and the stop has
        `SHELL_STOP_S` and a margin to report. False when the command has already
        settled (its bound passed first): the adapter then stops nothing."""
        with self._lock:
            c = self._commands.get(request_id)
            if c is None or c.result is not None:
                return False
            if c.effect_at is None:
                c.effect_at = time.monotonic()
            return True

    def command_ran(self, request_id: str, *, new_session_id: str | None = None,
                    shells: Shells | None = None) -> None:
        """The adapter's word that the command ran: for `clear` the new session's id, and
        with `stop_shells` the stop's report. A `clear` or `exit` settles `ran` here. A
        compaction settles at the later of this and its Ready, since the session, not the
        call's return, confirms it; without `stop_shells` its Ready alone settles it. With
        `stop_shells`, `include_shells` None reads as a list turns cannot vouch for."""
        with self._lock:
            c = self._commands.get(request_id)
            if c is None or c.result is not None:
                return
            c.ran = True
            c.new_session_id = new_session_id
            if c.request.stop_shells:
                c.shells = shells if shells is not None else _unvouched()
            self._settle_if_ran(c)

    def on_gone(self, reason: str = "the session ended") -> None:
        """The session ended."""
        self.stop(reason)

    # -- ACP chat and interactions --------------------------------------------------

    def chat_items(self, items: list[dict[str, Any]], cursor: int) -> None:
        """Tell watchers which in-memory ACP chat items changed."""
        from .results import ChatItems

        with self._lock:
            self._emit(ChatItems(tuple(dict(item) for item in items), cursor))

    def chat(self, since: int = 0) -> dict[str, Any]:
        """Read an ACP host's in-memory chat after ``since``."""
        read = getattr(self.harness, "chat", None)
        return read(since) if read is not None else {"items": [], "cursor": 0, "more": False}

    def options(self) -> list[dict[str, Any]]:
        read = getattr(self.harness, "options", None)
        return read() if read is not None else []

    def option_set(self, config_id: str, value: Any) -> bool:
        write = getattr(self.harness, "option_set", None)
        return bool(write is not None and write(config_id, value))

    def cancel(self) -> str:
        cancel = getattr(self.harness, "cancel", None)
        return str(cancel()) if cancel is not None else "refused"

    def turn_end(self, turn_id: str) -> bool:
        release = getattr(self.harness, "release", None)
        return bool(release is not None and release(turn_id))

    def interaction_opened(self, record: dict[str, Any]) -> None:
        """Record one opened interaction and tell watchers. The listeners are told by
        `interaction_waits`, once policy has judged it."""
        with self._lock:
            self._interactions[str(record["interaction"])] = dict(record)
            self._emit(InteractionOpened(dict(record)))

    def interaction_waits(self, interaction: str) -> None:
        """Policy has judged this interaction: tell the listeners if it is still open."""
        with self._lock:
            record = self._interactions.get(interaction)
            if record is None or record.get("closed_at") is not None:
                return
            event = self._event("interaction", interaction=dict(record))
        self._ask(event)

    def interaction_closed(self, record: dict[str, Any], *, tell: bool = True) -> None:
        """Record one closed interaction and tell watchers, and with `tell` the
        listeners."""
        with self._lock:
            self._interactions[str(record["interaction"])] = dict(record)
            self._emit(InteractionClosed(dict(record)))
            if not tell:
                return
            event = self._event("interaction", interaction=dict(record))
        self._ask(event)

    def interactions(self) -> list[dict[str, Any]]:
        """The open interactions, in the order they opened."""
        with self._lock:
            return [dict(r) for r in self._interactions.values()
                    if r.get("closed_at") is None]

    def interaction_count(self) -> int:
        """The open interactions Moxi can answer: each with options or a schema."""
        with self._lock:
            return sum(1 for r in self._interactions.values()
                       if r.get("closed_at") is None and answerable(r))

    def answer_interaction(self, interaction: str, answer: dict[str, Any]) -> bool:
        """Answer one open interaction through the harness; True when taken. The
        author is `socket`: this path is the socket's, never a caller's field."""
        with self._lock:
            record = self._interactions.get(interaction)
            if record is None or record.get("closed_at") is not None:
                return False
        handler = getattr(self.harness, "answer_interaction", None)
        if handler is None:
            return False
        return bool(handler(interaction, answer, by="socket"))

    # -- the caller's side -------------------------------------------------------------

    def facts(self) -> Facts:
        """The ledger, the live facts, the ledger again: one observation, `stale` when the
        ledger moved between. The live read is bounded by the harness's live bound; past
        it the live part reads unreadable, and `live_error` says why."""
        first = self.reading()
        live, why = self._live_read.read(self.harness.live_wait_s)
        return self.facts_from(first, live, live_error=why)

    async def facts_async(self) -> Facts:
        """`facts` on the loop: the live read awaited within its bound, never blocking."""
        first = self.reading()
        live, why = await self.live_read_async()
        return self.facts_from(first, live, live_error=why)

    def reading(self) -> Reading:
        with self._lock:
            return self.ledger.read()

    def turn_started_at(self) -> float | None:
        """The open turn's wall-clock start, or None while no turn is open."""
        with self._lock:
            turn = self.ledger.open
            return turn.started_at if turn is not None else None

    def limit_started_at(self) -> float | None:
        """When the run limit's seconds last started again in the open turn, or None when
        nothing restarted them or no turn is open."""
        with self._lock:
            turn = self.ledger.open
            return turn.limit_started_at if turn is not None else None

    async def live_async(self) -> Live | None:
        """`read_live` on the loop, never blocking it."""
        return await self._live_read.wait_async(self.harness.live_wait_s)

    async def live_read_async(self) -> tuple[Live | None, str | None]:
        """`live_async` with why the live facts did not read (`LIVE_ERRORS`), None when
        they did."""
        return await self._live_read.read_async(self.harness.live_wait_s)

    def read_live(self) -> Live | None:
        """The live facts within the harness's live bound, or None (unreadable)."""
        return self._live_read.wait(self.harness.live_wait_s)

    def facts_from(self, first: Reading, live: Live | None, *,
                   live_error: str | None = None) -> Facts:
        with self._lock:
            return self._facts(first, live, live_error=live_error)

    def _facts(self, first: Reading, live: Live | None, *,
               live_error: str | None = None) -> Facts:
        """Under the lock: the facts from a first reading taken before the live read, and
        the ledger as it is now. `live_error` is why `live` is None; without one a None
        `live` reads `failed`."""
        second = self.ledger.read()
        return Facts(session_id=second.session_id, turn_number=second.turn_number,
                     turn_open=second.turn_open, turn=self._open_turn(),
                     agents=live.agents if live else None,
                     draft=live.draft if live else True,
                     at=time.time(), stale=first.version != second.version,
                     ready=self._ready, ended_at=second.ended_at,
                     box=live.box if live else None,
                     live_error=None if live else (live_error or "failed"),
                     interactions=self.interaction_count()
                     if "interactions" in self.harness.can
                     and getattr(self.harness, "answer_interaction", None) is not None
                     else None)

    def agents(self) -> Agents:
        """The session's subagents as the harness records them, within the harness's live
        bound; past it, or unreadable, the list is not complete, which counts as busy."""
        agents = self._agents_read.wait(self.harness.live_wait_s)
        return agents if agents is not None else Agents((), complete=False, at=time.time())

    async def agents_async(self) -> Agents:
        """`agents` on the loop, never blocking it."""
        agents = await self._agents_read.wait_async(self.harness.live_wait_s)
        return agents if agents is not None else Agents((), complete=False, at=time.time())

    def _agents_now(self) -> Agents:
        """The adapter's list, read from the harness on this call. One that fails, or
        answers something other than a list, is not complete: unknown, which counts as
        busy and never as an empty list."""
        try:
            agents = self.harness.agents()
        except Exception as exc:  # noqa: BLE001 - an unreadable list is unknown
            log.warning("reading the subagents failed: %s", exc)
            return Agents((), complete=False, at=time.time())
        if not isinstance(agents, Agents):
            log.warning("the adapter's subagent list is not a list: %r", agents)
            return Agents((), complete=False, at=time.time())
        return agents

    def watch(self, conn, first: Reading, live: Live | None, *,
              live_error: str | None = None, stream: bool = False) -> Watched | None:
        """A watch's second half, on the loop: under one hold of the lock, the facts as of
        now and `conn` among the watchers, so every notification after these facts reaches
        it and none before them does. None when the endpoint is ending.

        With `stream`, on a session that offers `reply-stream`, `conn` also gets the
        reply stream, and the answer carries the open turn's text streamed so far, so
        nothing streamed falls between the two. The first streaming watch turns the
        harness's stream on (`stream_changed`): the harness streams only from then, so
        what the turn wrote before it is in neither."""
        with self._lock:
            if self._gone is not None or conn.closed:
                return None
            facts = self._facts(first, live, live_error=live_error)
            self._watchers.append(conn)
            streams = stream and "reply-stream" in self.harness.can
            reply = None
            if streams:
                self._streamers.append(conn)
                if len(self._streamers) == 1:
                    self._call_stream_wanted()
                held = self._stream
                if held is not None and held.text and not held.waiting:
                    reply = ReplyText(held.turn_id, self.ledger.session_id, held.text)
            return Watched(facts, streams=streams, reply=reply)

    def reply_text(self, turn_id: str | None, text: str) -> None:
        """More of the running main-loop turn's answer, as the harness streams it: kept
        as the turn's text so far and told to every watch that asked for the stream. A
        step of a turn that is not the open one is dropped. While the open turn waits
        for its tie (its `turn.started` has not gone out), what comes is held and goes
        out after it, in order."""
        if not isinstance(text, str) or not text:
            return
        with self._lock:
            stream = self._stream_of(turn_id)
            if stream is None:
                return
            stream.text += text
            self._stream_out(stream, ReplyText(stream.turn_id, self.ledger.session_id,
                                               text))

    def reply_tool(self, turn_id: str | None, tool: str) -> None:
        """The running main-loop turn started a call of `tool`: told to every watch that
        asked for the stream, by the tool's name alone, as `reply_text` tells text."""
        if not isinstance(tool, str) or not tool:
            return
        with self._lock:
            stream = self._stream_of(turn_id)
            if stream is None:
                return
            self._stream_out(stream, ReplyTool(stream.turn_id, self.ledger.session_id,
                                               tool))

    def _stream_of(self, turn_id: str | None) -> _Stream | None:
        """Under the lock: the open turn's stream, made at its first step; None when
        `turn_id` is not the open main-loop turn."""
        turn = self.ledger.open
        if turn is None or turn_id is None or turn.turn_id != turn_id:
            return None
        stream = self._stream
        if stream is None or stream.turn_id != turn_id:
            stream = self._stream = _Stream(turn_id)
        stream.waiting = turn.held
        return stream

    def _stream_out(self, stream: _Stream, event) -> None:
        """Under the lock: `event` to every streaming watch, after what was held for the
        turn's tie; held itself while the tie is still owed. With no `event`, what was
        held alone."""
        if event is not None:
            stream.held.append(event)
        if stream.waiting:
            return
        events, stream.held = stream.held, []
        for one in events:
            method, params = one.METHOD, one.to_params()
            for conn in self._streamers:
                conn.notify_threadsafe(method, params)

    def open_turn_id(self) -> str | None:
        """The open main-loop turn's id, or None when none is open."""
        with self._lock:
            turn = self.ledger.open
            return turn.turn_id if turn is not None else None

    @property
    def streaming(self) -> bool:
        """Whether a watch wants the reply stream now."""
        with self._lock:
            return bool(self._streamers)

    def _call_stream_wanted(self) -> None:
        """Tell the harness that `streaming` changed (its `stream_changed`), on a thread
        of its own: the harness writes to its runner, which may block, and it reads
        `streaming` as it writes, so the last word it sends is the state then."""
        changed = getattr(self.harness, "stream_changed", None)
        if changed is not None:
            threading.Thread(target=changed, daemon=True,
                             name="moxi-turns-stream-wanted").start()

    def handle_stops(self, conn) -> bool | None:
        """Make `conn` the session's stop handler. False when another connection is;
        None when the endpoint is ending."""
        with self._lock:
            if self._gone is not None:
                return None
            if self._holder is not None and self._holder.conn is not conn:
                return False
            if self._holder is None:
                self._holder = _Holder(conn)
            return True

    def stop_answer(self, ask: int, reason: str | None) -> bool:
        """The stop handler's answer to Stop `ask`. True when it was taken; False for an
        ask that is unknown or no longer open (its wait passed and the turn ended)."""
        with self._lock:
            holder = self._holder
            slot = holder.asks.get(ask) if holder is not None else None
            if slot is None or slot[0].is_set():
                return False
            slot[1] = reason
            slot[0].set()
            return True

    def drop_connection(self, conn) -> None:
        """A connection closed: it no longer watches, and no longer handles stops."""
        with self._lock:
            with contextlib.suppress(ValueError):
                self._watchers.remove(conn)
            if conn in self._streamers:
                self._streamers.remove(conn)
                if not self._streamers:
                    self._stream = None     # the runner posts no more of it
                    self._call_stream_wanted()
            holder = self._holder
            if holder is not None and holder.conn is conn:
                self._holder = None
                for slot in holder.asks.values():
                    slot[0].set()

    def _steer_else_deliver(self, text: str, *, by: str | None) -> tuple[str, Handed]:
        """Outside every lock: deliver `text`, something turns places or tells as a
        delivery of its own, once. Steered into the running turn, or handed in as a turn
        of its own when the steer is refused because none runs (`idle`, `loading`), by the
        endpoint here or later by the adapter (`on_refused`). `steer` reads whether a turn
        runs under its own hold of the lock, so nothing is read first. A harness that
        cannot steer gets `deliver`. Answers the first act (`steer` or `deliver`) and its
        delivery."""
        if "steer" not in self.harness.can:
            return "deliver", self.deliver(text, by=by)
        d = self.steer(text, by=by, deliver_if_refused=True)
        if d.early is not None:
            self._fall_back(d, d.early.reason)
        return "steer", d

    def _fall_back(self, d: Handed, reason: str) -> None:
        """Outside every lock: steer `d`, asked with `deliver_if_refused`, was refused
        for `reason`. Refused `idle` or `loading`, its text and `by` go to `deliver`, the
        new delivery a record of its own; `gone` hands in nothing, the endpoint ending;
        any other reason loses the text, logged as an error."""
        if self._gone is not None:
            return
        if reason in _STEER_FALLBACK:
            handed = self.deliver(d.spec.text, by=d.spec.by)
            log.info("steer.fell-back session=%s steer=%s delivery=%s reason=%s",
                     self.ledger.session_id, d.id, handed.id, reason)
        elif reason != "gone":
            log.error("steer.hand-in-lost session=%s steer=%s reason=%s: its text is not "
                      "handed in (%d characters)", self.ledger.session_id, d.id, reason,
                      len(d.spec.text))

    def deliver(self, text: str, *, ref: str | None = None, only_if_idle: bool = False,
                if_turn_number: int | None = None, refuse_draft: bool = False,
                refuse_agents: bool = False, by: str | None = None,
                senders: tuple[str, ...] = (), keep: bool = False,
                invocation: str | None = None) -> Handed:
        """A new turn now if the session is idle, else when the running turn ends; held at
        a load gate until a load is accepted.

        `invocation`: a later brief of a reporting child that lives with its parent,
        carrying its firing's invocation id. The duty line goes ahead of `text`, and the
        child's report duty moves to the invocation when the turn the delivery opens
        starts (`_move_duty`). Raises `ValueError` when this session owes no report.

        `only_if_idle`: a new turn only if none is open, and only if the caller's other
        preconditions hold. The answer takes the checks the ledger alone decides:
        `busy-turn` when a turn is open or a delivery is in flight or held, `stale-turn`
        when `if_turn_number` differs from the ledger's, `loading` with no accepted load.
        `refuse_draft` and `refuse_agents` need the harness's live read, which the adapter
        makes where the delivery takes effect, so their refusal is the settled value.
        `by` (the module that asked) and `senders` (the names the text speaks for) ride
        on the `prompt` event the delivery raises. `keep` (with a `ref`): its end is kept
        until the `ref` is acked (`ack`); raises `kept.RefKept`, recording nothing,
        while a kept end of this session still holds the `ref`.

        Never waits on the harness: the delivery is recorded and its hand-off put on the
        worker under one hold of the lock (`early` holds a refusal decided here)."""
        if invocation is not None:
            turns_invocations.check_id(invocation)
            if self.reporter is None:
                raise ValueError("invocation is a reporting child's later brief, and this "
                                 "session owes no report")
            text = f"{turns_report.duty_line(self.reporter.duty)}\n\n{text}"
        with self._lock:
            d = self._new("deliver", text, ref, keep=keep, only_if_idle=only_if_idle,
                          refuse_draft=refuse_draft, refuse_agents=refuse_agents, by=by,
                          senders=tuple(senders))
            d.invocation = invocation
            if not only_if_idle:
                self._admit(d)
                self._chat_delivery(d, "queued")
                return d
            reason = self._unable("only-if-idle")
            reading = self.ledger.read()
            if reason is None:
                reason = self._busy_refusal(reading, if_turn_number)
            if reason is not None:
                self._refuse(d, reason, early=True)
                self._chat_delivery(d, "failed", reason)
                return d
            d.version_seen = reading.version
            self._hand_submit(d)
            self._chat_delivery(d, "queued")
            return d

    def steer(self, text: str, *, ref: str | None = None, by: str | None = None,
              senders: tuple[str, ...] = (), own: bool = False,
              deliver_if_refused: bool = False, restart_limit: bool = False) -> Handed:
        """The text into the running turn: `idle` when none runs (or the open one is
        ending), `loading` with no accepted load. Never waits on the harness: the steer is
        recorded against the open turn and its `append` put on the worker under one hold
        of the lock. It reads `Started`, and watchers get `turn.steered`, once the adapter
        confirms the harness took it (`steered`); the harness's refusal settles it
        `refused` `idle`. It becomes a turn of its own only when the harness reports it
        held at its turn's end (`on_steer_held`). `by` and `senders` are as `deliver`'s.

        In a child that owes a report, a steer from another session (any but turns' own,
        `own`) is refused `idle` too once the turn has run past its run limit's seconds,
        and one admitted is told to the report's check (`Reporter.steered_in`).

        `restart_limit`: the caller says the text is a prompt the person typed, so the
        child's run limit counts its seconds again from here, once this admits the steer.
        `limit_restarted` on the answer says whether it did (`_restart_limit`: a child
        session reporting to its parent; ignored anywhere else). The call count stays the
        turn's. A steer the harness then does not take brings the earlier start back.
        Whether or not the limit restarted, the child's next report is answered, and a
        Stop that quotes the steer says, to search for it first (`Reporter.steered_in`).

        `deliver_if_refused`, kept on the steer's record: refused `idle` or `loading` by
        the adapter, the steer's text and `by` go to `deliver` once (`on_refused`). A
        refusal decided here is the caller's to fall back on (`_steer_else_deliver`)."""
        with self._lock:
            d = self._new("steer", text, ref, by=by, senders=tuple(senders))
            d.deliver_if_refused = deliver_if_refused
            d.limit_restarted = False if restart_limit else None
            reason = self._unable("steer")
            turn = self.ledger.open
            if reason is None and (turn is None or turn.ending):
                reason = "idle"
            watched = not own and self.reporter is not None and self.reporter.owes
            if reason is None and watched and self._past_limit():
                reason = "idle"
            if reason is not None:
                self._refuse(d, reason, early=True)
                self._chat_delivery(d, "failed", reason)
                return d
            if watched:
                self.reporter.steered_in(d.id, text, by, from_person=restart_limit)
                self._cond.notify_all()
            if restart_limit:
                self._restart_limit(d, turn)
            d.state = _STEERING
            d.turn = turn
            d.handed_at = time.monotonic()
            try:
                self.harness.steering(d.id)
            except Exception:  # noqa: BLE001 - the adapter's own state; logged
                log.exception("the adapter failed to note steer %s", d.id)
            self._worker.put(self._handoff(d, self.harness.append))
            self._chat_delivery(d, "queued")
        self._renew_at_parent(d)
        return d

    def fork(self, text: str, *, by: str, ref: str | None = None, keep: bool = False,
             round_timeout_s: float | None = None, name: str | None = None,
             fresh: bool = False, report: object | None = None,
             tools: tuple[str, ...] = (), model: str | None = None) -> Handed:
        """Start a fork of the session's main loop with `text` as its task, or a fresh
        subagent (`fresh`) that starts with no context. The fork runs beside the main
        loop's turns and holds no slot: it is handed on at once, whatever turn runs.
        `name` labels it in the agent list. `report`, a child fork's check, makes the
        endpoint check each round's answer before it is returned (see `fork_ended`).
        `started` names the fork (`Started.agent_id`) once the harness has started it;
        `ended` carries its answer, or the fork's `Lost` (`denied`, `gone`).
        `unsupported` in the answer when the session cannot fork. `keep` as `deliver`'s.
        `round_timeout_s`: how long the adapter waits for the task round's answer before
        the fork reads `Lost` `gone`; None for the adapter's default. Never waits on the
        harness, as `deliver`."""
        with self._lock:
            d = self._new("fork", text, ref, keep=keep, by=by,
                          round_timeout_s=round_timeout_s, name=name, fresh=fresh,
                          report=report, tools=tuple(tools or ()),
                          model=model if fresh else None)
            if isinstance(report, Mapping):
                inv_id = str(report.get("invocation") or "")
                if inv_id and self.invocations.state(inv_id).get("end") is not None:
                    self._cancelled_forks.add(d.id)
            reason = self._unable("fork")
            if reason is not None:
                self._refuse(d, reason, early=True)
                return d
            d.state = _FORKING
            d.handed_at = time.monotonic()
            self._worker.put(self._handoff(d, self.harness.fork))
            return d

    def fork_continue(self, of: str, text: str, *, ref: str | None = None,
                      keep: bool = False, round_timeout_s: float | None = None) -> Handed:
        """Give the fork that delivery `of` (its `fork` or an earlier round) started its
        next round, with `text`. The fork must have answered: `of` ended with an answer
        and no later round of the fork is still open. A new delivery, a `fork` naming the
        fork's agent id, asked by the fork's own asker; its values are a fork's. `Lost`
        at once, `gone`, when `of` names no fork this endpoint still knows, one that never
        started, or one whose round was lost; `denied` while a round of the fork is still
        open. `unsupported` in the answer when the session cannot fork. `keep` and
        `round_timeout_s` as `fork`'s, for this round."""
        with self._lock:
            prior = self._deliveries.get(of)
            fork = prior if prior is not None and prior.spec.kind == "fork" else None
            agent_id = fork.agent if fork is not None else None
            d = self._new("fork", text, ref, keep=keep,
                          by=fork.spec.by if fork is not None else None, agent_id=agent_id,
                          round_timeout_s=round_timeout_s,
                          tools=fork.spec.tools if fork is not None else ())
            reason = self._unable("fork")
            if reason is not None:
                self._refuse(d, reason, early=True)
                return d
            problem = self._not_continuable(of, fork, d)
            if problem is not None:
                lost = Lost(problem)
                self._settle(d, started=lost, ended=lost)
                return d
            d.state = _FORKING
            d.handed_at = time.monotonic()
            self._worker.put(self._handoff(d, self.harness.fork))
            return d

    def _not_continuable(self, of: str, fork: Handed | None, d: Handed) -> str | None:
        """Under the lock: why the fork `of` names can't take a round now, or None."""
        if fork is None:
            return f"{LOST_GONE}: no fork delivery {of} on this endpoint"
        if fork.agent is None:
            return f"{LOST_GONE}: the fork of {of} never started"
        if not isinstance(fork.ended, Ended):
            if fork.ended is None:
                return f"{LOST_DENIED}: the fork's round {of} has not ended"
            return f"{LOST_GONE}: the fork's round {of} did not end with an answer"
        for other in self._deliveries.values():
            if (other is not d and other.spec.kind == "fork" and other.state != _DONE
                    and other.agent == fork.agent):
                return f"{LOST_DENIED}: the fork's round {other.id} has not ended"
        return None

    def fork_started(self, delivery_id: str, agent_id: str) -> None:
        """The harness started the fork `delivery_id` asked for, as `agent_id`."""
        with self._lock:
            d = self._deliveries.get(delivery_id)
            if d is None or d.state != _FORKING:
                log.info("fork %s started as %s after it settled; ignored", delivery_id,
                         agent_id)
                return
            d.state = _STARTED
            self._settle(d, started=Started(None, agent_id=agent_id))
            self._register_fork_tools(d, agent_id)
            if delivery_id in self._cancelled_forks:
                self._hand_fork_cancel(d)

    def fork_ended(self, delivery_id: str, answer: str | None, *,
                   outcome: str = "answer", defer_retry: bool = False) -> str:
        """The fork `delivery_id` asked for answered its task: `answer` is its final text,
        None when it had none. A child fork (its delivery carries a report check) is
        checked here, before its answer is returned: a refusal goes back as the next
        round's text while tries remain; an accepted answer is placed by its invocation
        and only then is the round let end. Returns the decision for an adapter that
        gates that end: `accepted`, `nothing-found`, `retry`, `failed` or `retired`.
        With `defer_retry`, a retry is handed to the adapter only after
        `fork_released(delivery_id)`."""
        if outcome not in OUTCOMES:
            outcome = "error"
        rows: list[dict[str, Any]] = []
        try:
            return self._fork_ended(delivery_id, answer, outcome, rows,
                                    defer_retry=defer_retry)
        finally:
            for row in rows:                    # outside the lock, whatever was decided
                turns_report.record(row, env=self.env)

    def _fork_ended(self, delivery_id: str, answer: str | None, outcome: str,
                    rows: list[dict[str, Any]], *, defer_retry: bool) -> str:
        """`fork_ended`'s decision, the outcome rows it owes added to `rows`. A report
        the check placed as a delivery of its own is handed in once the lock is released
        (`_steer_else_deliver`), before the rounds are settled."""
        settled: list[Handed] = []
        final_answer = answer
        handed: str | None = None
        with self._publishing_wake_floor():
            with self._lock:
                d = self._deliveries.get(delivery_id)
                if d is None or d.spec.kind != "fork" or d.state == _DONE:
                    return "retired"
                spec = d.spec.report
                if not isinstance(spec, Mapping):
                    self._settle(d, started=Started(None) if d.started is None else None,
                                 ended=Ended(None, outcome, answer=answer))
                    return "accepted"
                verdict, handed = self._check_fork_answer(d, answer, rows)
                if verdict == "retry":
                    agent = d.agent
                    retry = self._new("fork", self._fork_retry_text(d), d.ref, keep=d.keep,
                                      by=d.spec.by, agent_id=agent,
                                      round_timeout_s=d.spec.round_timeout_s,
                                      name=d.spec.name, fresh=d.spec.fresh, report=spec,
                                      tools=d.spec.tools, model=d.spec.model)
                    retry.state = _FORKING
                    retry.handed_at = time.monotonic()
                    self._fork_chain[retry.id] = delivery_id
                    if defer_retry:
                        self._fork_retries[delivery_id] = retry.id
                    else:
                        self._worker.put(self._handoff(retry, self.harness.fork))
                    return verdict
                # Accepted or finally failed: settle this round and every round it retried.
                chain = [d]
                seen = delivery_id
                while seen in self._fork_chain:
                    seen = self._fork_chain.pop(seen)
                    earlier = self._deliveries.get(seen)
                    if earlier is not None:
                        chain.append(earlier)
                settled = chain
                if verdict in ("failed", "retired"):
                    final_answer = None
        if handed is not None:
            self._steer_else_deliver(handed, by="turns")
        for round_ in settled:
            with self._lock:
                if round_.state != _DONE:
                    self._settle(round_,
                                 started=Started(None) if round_.started is None else None,
                                 ended=Ended(None, outcome if verdict != "failed" else "error",
                                             answer=final_answer))
        return verdict

    def fork_released(self, delivery_id: str) -> None:
        """The adapter returned the checked round's completion hook. Hand its held retry
        over now. Safe to repeat, including after the endpoint or invocation ended."""
        with self._lock:
            retry_id = self._fork_retries.pop(delivery_id, None)
            retry = self._deliveries.get(retry_id) if retry_id is not None else None
            if retry is None or retry.state != _FORKING or self._gone is not None:
                return
            self._worker.put(self._handoff(retry, self.harness.fork))

    # -- a child fork's report check ---------------------------------------------------

    def _check_fork_answer(self, d: Handed, answer: str | None,
                           rows: list[dict[str, Any]]) -> tuple[str, str | None]:
        """Under the lock: check a child fork round's answer. Return the adapter's
        decision and the text to hand in as a delivery of its own once the lock is
        released (or None), placing an accepted report by its invocation first. The
        outcome row of an end the table took, or of a report that came after the end, is
        added to `rows`, which the caller writes once the lock is released; an end the
        table did not take adds none, since the end it holds has its row."""
        spec = dict(d.spec.report)  # type: ignore[arg-type]
        invocation = str(spec.get("invocation") or "")
        child = str(spec.get("child") or d.spec.name or "child")
        duty = turns_report.Duty(
            child=child, parent=str(self.ledger.session_id or ""), invocation=invocation,
            fields=tuple(str(f) for f in spec.get("fields") or ()),
            references=tuple(str(r) for r in spec.get("references") or ()),
            tries=int(spec.get("tries") or 1),
            nothing_found=str(spec.get("nothing_found") or ""),
            deliver_nothing_found=bool(spec.get("deliver_nothing_found")))
        verdict = turns_report.check(answer, duty, str(spec.get("cwd") or self.harness.cwd
                                                       or ""), turns_report.kinds())
        key = d.agent or d.id
        if verdict.verdict == "refused":
            self._fork_reason[key] = verdict.reason or "it did not pass"
            self._fork_tries[key] = self._fork_tries.get(key, 0) + 1
            if self._fork_tries[key] <= duty.tries:
                log.info("report.refused session=%s invocation=%s try=%d: %s",
                         self.ledger.session_id, invocation, self._fork_tries[key],
                         verdict.reason)
                return "retry", None
            log.warning("report.failed session=%s invocation=%s: %s",
                        self.ledger.session_id, invocation, verdict.reason)
            self._fork_rows.add(invocation)
            if self.invocations.ended(invocation, "failed", verdict.reason,
                                      by="endpoint")["taken"]:
                rows.append({"parent": self.ledger.session_id, "child": child,
                             "invocation": invocation, "outcome": "failed",
                             "tries": self._fork_tries[key], "reason": verdict.reason,
                             "by": "endpoint"})
            else:
                self._fork_rows.discard(invocation)
            return "failed", None
        if verdict.verdict == "nothing-found" and not duty.deliver_nothing_found:
            self._fork_rows.add(invocation)
            if self.invocations.ended(invocation, "nothing-found", None,
                                      by="endpoint")["taken"]:
                rows.append({"parent": self.ledger.session_id, "child": child,
                             "invocation": invocation, "outcome": "nothing-found",
                             "tries": self._fork_tries.get(key, 0) + 1, "by": "endpoint"})
            else:
                self._fork_rows.discard(invocation)
            return "nothing-found", None
        placed, handed = self._place_child_report(invocation, answer or "", child)
        if not placed:
            rows.append({"parent": self.ledger.session_id, "child": child,
                         "invocation": invocation, "outcome": "late",
                         "tries": self._fork_tries.get(key, 0) + 1, "by": "endpoint"})
            return "retired", None
        rows.append({"parent": self.ledger.session_id, "child": child,
                     "invocation": invocation,
                     "outcome": "nothing-found" if verdict.verdict == "nothing-found"
                     else "passed",
                     "tries": self._fork_tries.get(key, 0) + 1, "by": "endpoint"})
        return ("nothing-found" if verdict.verdict == "nothing-found" else "accepted",
                handed)

    def _fork_retry_text(self, d: Handed) -> str:
        reason = self._fork_reason.get(d.agent or d.id, "it did not pass")
        return (f"Your previous answer was refused by the report check: {reason}. "
                "Answer again with a report that passes it.")

    def _place_child_report(self, invocation: str, text: str,
                            child: str) -> tuple[bool, str | None]:
        """Under the lock: end a subagent child's invocation `passed` and place its
        accepted report where `_placement` says: into its open hold, kept for the next
        prompt, hidden for a wake or logged. Answers whether the end was taken, and the
        text the caller hands in as a delivery of its own once the lock is released
        (`_steer_else_deliver`), or None."""
        taken = self.invocations.ended(
            invocation, "passed", "the subagent's report was placed", by="endpoint")
        if not taken["taken"]:
            log.info("report.nowhere session=%s invocation=%s child=%s: the invocation "
                     "is %s; its text goes nowhere (%d characters)",
                     self.ledger.session_id, invocation, child, taken["state"], len(text))
            return False, None
        return True, self._place_where_registered(invocation, child, text)

    def _placement(self, invocation: str) -> str:
        """Under the endpoint lock: where a report for `invocation` handed in with its
        invocation ended goes, in `place_report`'s order: `hold` (a hold open on it),
        for a `with-prompt` registration its `late_report` (`next-prompt`, `wake`, `log`),
        and `own` for every other registration (`while-running`, `with-prompt` with
        `at-once`, or none kept), where the report is handed in as a delivery of its own."""
        hold = self._holds.get(invocation)
        if hold is not None and hold.open:
            return "hold"
        meta = self._fired_meta.get(invocation)
        if meta is not None and meta.delivery == "with-prompt" \
                and meta.late_report in ("next-prompt", "wake", "log"):
            return meta.late_report
        return "own"

    def _place_where_registered(self, invocation: str, child: str,
                                text: str) -> str | None:
        """Under the endpoint lock: place `text`, a report of `child`'s whose invocation
        ends with it, where `_placement` says. Answers the text to hand in as a delivery
        of its own (`Report from NAME:` and `text`) once the lock is released, or None."""
        way = self._placement(invocation)
        if way == "hold":
            self._holds[invocation].text = text
        elif way == "next-prompt":
            self._late_reports.append(f"Report from {child}:\n{text}")
            log.info("report.late-kept session=%s invocation=%s child=%s",
                     self.ledger.session_id, invocation, child)
        elif way == "wake":
            self._keep_wake_item(child, "report", text)
        elif way == "log":
            log.info("report.late-logged session=%s invocation=%s child=%s "
                     "(%d characters)", self.ledger.session_id, invocation, child,
                     len(text))
        else:
            return f"Report from {child}:\n{text}"
        return None

    def _place_held_copy(self, invocation: str, end: str, reason: str | None,
                         by: str | None) -> dict[str, Any]:
        """`Invocations`' copy-end step: an end that may place the invocation's held copy
        (`child-gone`, `unchecked` or `capped` reaching it `open`, `undeliverable` in
        flight). The copy is read outside every lock; then, under the endpoint's lock, the
        one `place_report` takes, the end decided is taken (`ended(..., settling=True)`)
        and, when taken, the copy placed where the registration sends a report; after the
        lock a copy whose placement is a delivery of its own is handed in, the end is told
        and the copy removed. Answers as `Invocations.ended` does. Once the end is taken it
        is told whatever raises after it (logged), and the answer stands.

        With a copy, an `open` invocation ends `unchecked`, the copy headed by
        `report.unchecked_line` (one whose verdict found nothing, for a duty that does not
        deliver that, places nothing and ends `nothing-found`); an in-flight one ends
        `passed`, its Stop having accepted it: placed as it is when its check passed it,
        headed by the cut line the Stop wrote into it when it was accepted as it is at the
        time limit, and otherwise headed by the unchecked line. With none, the end is
        taken as it came, except a child's `unchecked`, which ends `failed`."""
        copy = turns_held_copy.read(invocation, self.env)
        decided, why, text = self._copy_decision(copy, end, reason, by)
        handed = None
        answer: dict[str, Any] | None = None
        try:
            with self._publishing_wake_floor():
                with self._lock:
                    inv = self.invocations.get(invocation)
                    if text is not None and inv is not None \
                            and self._placement(invocation) == "log":
                        why = f"{why}; logged only (late_report log)"
                    answer = self.invocations.ended(invocation, decided, why, by=by,
                                                    tell=False, settling=True, sent=end)
                    if answer["taken"] and text is not None and inv is not None:
                        handed = self._place_where_registered(invocation, inv.child, text)
                        log.info("report.copy-placed session=%s invocation=%s child=%s "
                                 "end=%s how=%s", self.ledger.session_id, invocation,
                                 inv.child, decided, "own" if handed is not None
                                 else self._placement(invocation))
            if handed is not None:
                self._steer_else_deliver(handed, by="turns")
        except Exception:
            if answer is None or not answer["taken"]:
                raise
            log.exception("report.copy-place-failed session=%s invocation=%s: the end %s "
                          "stands", self.ledger.session_id, invocation, decided)
        finally:
            if answer is not None and answer["taken"]:
                self.invocations.tell_end(invocation)
            elif answer is not None and answer["state"] == turns_invocations.ENDED:
                turns_held_copy.remove(invocation, self.env)
        return answer  # set: a raise before the end is taken leaves above

    @staticmethod
    def _copy_decision(copy: dict[str, Any] | None, end: str, reason: str | None,
                       by: str | None) -> tuple[str, str | None, str | None]:
        """The end a copy end takes, its reason, and the text to place (None for none)."""
        if copy is None:
            if end == "unchecked":
                return "failed", turns_report.COPY_MISSING, None
            return end, reason, None
        child, body = str(copy.get("child") or "?"), str(copy["text"])
        if end == "undeliverable":
            placed = f"placed from the held copy: {reason}"
            cut = copy.get("cut_line")
            if isinstance(cut, str) and cut:
                return "passed", placed, f"{cut}\n{body}"
            if copy.get("verdict") in ("passed", "nothing-found"):
                return "passed", placed, body
            found = turns_report.verdict_text(copy.get("verdict"), copy.get("reason"))
            unsettled = f"{found}; it was not delivered: {reason}"
            return ("passed", placed,
                    f"{turns_report.unchecked_line(child, unsettled)}\n{body}")
        if copy.get("verdict") == "nothing-found" and not copy.get("deliver_nothing_found"):
            return "nothing-found", None, None
        if end == "unchecked" and reason:
            unsettled = reason                  # the child's: its verdict and why
        else:
            found = turns_report.verdict_text(copy.get("verdict"), copy.get("reason"))
            unsettled = f"{found}; {_unsettled_why(end, by, reason)}"
        return ("unchecked", unsettled,
                f"{turns_report.unchecked_line(child, unsettled)}\n{body}")

    def _fork_report_chain(self, d: Handed) -> list[Handed]:
        """Under the endpoint lock, `d` and the report rounds it retries, newest first."""
        if d.spec.kind != "fork" or not isinstance(d.spec.report, Mapping):
            return [d]
        chain = [d]
        seen = d.id
        while seen in self._fork_chain:
            seen = self._fork_chain.pop(seen)
            earlier = self._deliveries.get(seen)
            if earlier is not None:
                chain.append(earlier)
        return chain

    def _end_lost_fork_invocation(self, d: Handed, reason: str) -> str | None:
        """Under the endpoint lock, end the invocation whose checked round was lost. The
        id of an end taken, which the caller tells once the lock is released
        (`Invocations.tell_end`), or None."""
        if d.spec.kind != "fork" or not isinstance(d.spec.report, Mapping):
            return None
        invocation = str(d.spec.report.get("invocation") or "")
        if invocation and self.invocations.ended(invocation, "failed", reason,
                                                 by="endpoint", tell=False)["taken"]:
            return invocation
        return None

    def _cancel_fork(self, delivery_id: str) -> None:
        """End a checked fork whose invocation has ended, now or when its id arrives."""
        with self._lock:
            d = self._deliveries.get(delivery_id)
            if d is None or d.spec.kind != "fork" or d.state == _DONE:
                return
            self._cancelled_forks.add(delivery_id)
            if d.agent is not None:
                self._hand_fork_cancel(d)

    def _hand_fork_cancel(self, d: Handed) -> None:
        """Under the endpoint lock, hand one fork cancellation to the adapter."""
        if d.agent is None:
            return
        self._cancelled_forks.discard(d.id)
        delivery = replace(d.spec, agent_id=d.agent)
        self._worker.put(lambda: self.harness.cancel_fork(delivery))

    def wait(self, delivery_id: str, until: str, timeout: float | None):
        """`Started | Refused | Lost` (until "started") or `Ended | Refused | Lost`
        (until "ended"), or None when `timeout` passes first."""
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with self._cond:
            while True:
                d = self._deliveries.get(delivery_id)
                if d is None:
                    return Lost(f"{LOST_UNKNOWN}: it was not made at this endpoint, or "
                                "it settled long ago", delivery_id)
                result = d.value(until)
                if result is not None:
                    return result
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return None
                self._cond.wait(remaining)

    def wait_ref(self, ref: str, until: str, timeout: float | None):
        """`wait` for the newest delivery carrying `ref`: `(delivery id, value)`, the
        value None when `timeout` passes first. With none in this endpoint's record, the
        newest kept end of this session carrying `ref` (an earlier endpoint's of the
        same session among them), read from the kept ends. With neither, `(None, Lost)`
        with a reason starting `unknown delivery`."""
        with self._lock:
            newest = next((d for d in reversed(self._deliveries.values())
                           if d.ref == ref), None)
            if newest is None:
                record = turns_kept.find(ref, session_ids=self.session_ids(),
                                         endpoint=self.name, env=self.env)
                if record is not None:
                    return record.get("delivery"), from_wire(record[until])
        if newest is None:
            return None, Lost(f"{LOST_UNKNOWN}: no delivery at this endpoint carries this "
                              "ref", None, ref)
        return newest.id, self.wait(newest.id, until, timeout)

    def session_ids(self) -> tuple[str, ...]:
        """The ids this endpoint's session has had, the current one first, copied under
        the lock: a command grant bound to any of them is this session's."""
        with self._lock:
            current = self.ledger.session_id
            return ((current,) if current else ()) + tuple(self.ledger.earlier)

    def command(self, name: str, *, if_turn_number: int | None = None,
                timeout: float | None = COMMAND_WAIT_S,
                stop_shells: bool = False) -> Ran | Failed | Refused:
        """Run `/clear`, `/exit` or a compaction: consented, one in flight, one accepted
        per 60 s, from an idle snapshot with no open turn, no live subagent and no draft.
        Consent is turns' `commands.allow` or the launch's grant, a bound grant only while
        it names an id this session has had (`session_ids`).
        `stop_shells` (with `clear` or `compact`, on an adapter that offers `stop-shells`)
        stops the session's background shells once the command has taken effect, as one
        step with it: one consent, one slot, one count toward the rate, and the shells
        left out of the agent check. The snapshot's live read is bounded (`read_live`);
        the command is recorded and its hand-off put on the worker under one hold of the
        lock, after any hand-off recorded before it, and this call waits for its
        settle."""
        if name not in COMMANDS:
            return Refused("unsupported")
        reason = self._unable(name)
        if reason is None and stop_shells:
            reason = "unsupported" if name == "exit" else self._unable("stop-shells")
        if reason is None:
            allow = turns_config.allowed(self._config.use("commands.allow"), self.env,
                                         self.session_ids())
            if name not in allow:
                reason = "not-allowed"
        if reason is None:
            reason = self._command_slot_refusal()
        if reason is None:
            first, live, second = self._snapshot()
            with self._lock:
                reason = self._idle_refusal(first, second, if_turn_number)
                if reason is None and (live is None or live.draft):
                    reason = "draft"         # an unreadable box holds
                if reason is None and _busy(live, include_shells=not stop_shells):
                    reason = "busy-agents"   # an unreadable list counts as busy
                if reason is None:
                    reason = self._command_slot_refusal()
                if reason is None:
                    request = CommandRequest(f"{self.nonce}-c{next(self._ids)}", name,
                                             stop_shells)
                    c = self._commands[request.id] = _Command(request, second.version)
                    self._command_inflight = request.id
                    self._command_accepted_at = time.monotonic()
                    self._worker.put(self._command_handoff(c))
        if reason is not None:
            return Refused(reason)
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with self._cond:
            while c.result is None:
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return Failed(FAILED_TIMEOUT)
                self._cond.wait(remaining)
            return c.result

    # -- internals ---------------------------------------------------------------------

    def _chat_delivery(self, d: Handed, state: str, reason: str | None = None) -> None:
        """Project a delivery for an ACP host without making chat part of the core."""
        project = getattr(self.harness, "chat_delivery", None)
        if project is not None and d.spec.kind in ("deliver", "steer"):
            project(d.spec, state, reason)

    def _new(self, kind: str, text: str, ref: str | None = None, *, keep: bool = False,
             **checks) -> Handed:
        """Under the lock: record a new delivery. `keep` needs a `ref`, and one no kept
        end of this session holds (`kept.RefKept`)."""
        if keep and ref is None:
            raise ValueError("keep needs a ref: an end is kept and acked by its ref")
        if keep and self._ref_kept(ref):
            raise turns_kept.RefKept(f"the ref {ref!r} still holds a kept end that is not acked: ack "
                          "it first, or give this delivery a ref of its own")
        d = Handed(Delivery(f"{self.nonce}-{next(self._ids)}", text, kind, ref=ref,
                            **checks), _QUEUED, ref=ref, keep=keep)
        self._deliveries[d.id] = d
        return d

    def _ref_kept(self, ref: str) -> bool:
        """Under the lock: whether a kept end of this session still holds `ref`: a
        delivery asked with `keep` in this endpoint's record, open or settled and not
        acked, or a kept end in the state folder, an earlier endpoint's among them."""
        if any(d.keep and d.ref == ref for d in self._deliveries.values()):
            return True
        return turns_kept.find(ref, session_ids=self.session_ids(), endpoint=self.name,
                               env=self.env) is not None

    def _unable(self, capability: str) -> str | None:
        if self._gone is not None:
            return "gone"
        if capability not in self.harness.can:
            return "unsupported"
        if capability in ("only-if-idle", "steer") and self.harness.loading():
            return "loading"
        return None

    def _idle_refusal(self, first: Reading, second: Reading,
                      if_turn_number: int | None) -> str | None:
        """The ledger half of a command's idle snapshot, under the lock."""
        if self._gone is not None:
            return "gone"
        if first.version != second.version:
            return "stale-turn"
        return self._busy_refusal(second, if_turn_number)

    def _busy_refusal(self, reading: Reading, if_turn_number: int | None) -> str | None:
        """Under the lock: `busy-turn` when a turn is open or a delivery is in flight or
        held (a turn about to open), `stale-turn` when `if_turn_number` is given and
        differs from the ledger's."""
        if self._gone is not None:
            return "gone"
        if reading.turn_open or self._inflight or self._queue:
            return "busy-turn"
        if if_turn_number is not None and if_turn_number != reading.turn_number:
            return "stale-turn"
        return None

    def _command_slot_refusal(self) -> str | None:
        with self._lock:
            if self._command_inflight is not None:
                return "in-flight"
            if (self._command_accepted_at is not None
                    and time.monotonic() - self._command_accepted_at < COMMAND_RATE_S):
                return "rate"
            return None

    def _live(self) -> Live:
        """The harness's live facts. A failure is logged and raised: the reader takes it
        as unreadable, which refuses and never passes."""
        try:
            return self.harness.live()
        except Exception as exc:
            log.warning("reading the live facts failed: %s", exc)
            raise

    def _snapshot(self) -> tuple[Reading, Live | None, Reading]:
        """The ledger, the live facts (bounded), the ledger again: one observation, or two
        readings that differ."""
        first = self.reading()
        live = self.read_live()
        return first, live, self.reading()

    def _admit(self, d: Handed) -> None:
        """A plain deliver, under the lock: refused, held behind the running turn, the one
        in flight or the load gate, or put in flight now."""
        if self._gone is None and "deliver" in self.harness.can and self.harness.loading():
            self._queue.append(d.id)
            return
        reason = self._unable("deliver")
        if reason is not None:
            self._refuse(d, reason, early=True)
            return
        if self.ledger.read().turn_open or self._inflight or self._queue:
            self._queue.append(d.id)
            return
        self._hand_submit(d)

    def _hand_submit(self, d: Handed) -> None:
        """Under the lock: `d` takes the in-flight slot and its `submit` goes on the
        worker."""
        d.state = _INFLIGHT
        d.handed_at = time.monotonic()
        self._inflight = d.id
        self._worker.put(self._handoff(d, self.harness.submit))

    def _handoff(self, d: Handed, call: Callable[[Delivery], None]) -> Callable[[], None]:
        """The worker's job for delivery `d`: hand it to the adapter unless it settled
        while it waited. A skipped steer goes to the adapter's `on_expired`, so it lets go of
        it (on Codex, a held `turn/completed`)."""

        def run() -> None:
            with self._lock:
                skip = d.state not in (_INFLIGHT, _STEERING, _FORKING) or d.expired
                gone = self._gone is not None
            if skip:
                log.info("delivery %s settled before its hand-off; skipped", d.id)
                if d.spec.kind == "steer" and not gone:
                    self._tell_expired([d.id])
                return
            try:
                call(d.spec)
            except Exception as exc:  # noqa: BLE001
                log.warning("the adapter could not take delivery %s: %s", d.id, exc)
                self.on_refused(d.id, "unsupported")

        return run

    def _command_handoff(self, c: _Command) -> Callable[[], None]:
        """The worker's job for command `c`: hand it to the adapter unless it settled
        (expired) while it waited."""

        def run() -> None:
            with self._lock:
                skip = c.result is not None
                c.handed = not skip
            if skip:
                log.info("/%s (%s) settled before its hand-off; skipped",
                         c.request.name, c.request.id)
                return
            try:
                self.harness.command(c.request)
            except Exception as exc:  # noqa: BLE001
                log.warning("the adapter failed to run /%s: %s", c.request.name, exc)
                with self._lock:
                    if c.result is None:
                        self._settle_command(c, Failed(f"the adapter failed: {exc}"))

        return run

    def _tell_expired(self, delivery_ids: list[str]) -> None:
        for delivery_id in delivery_ids:
            try:
                self.harness.on_expired(delivery_id)
            except Exception:  # noqa: BLE001 - the delivery has settled either way
                log.exception("the adapter failed at the expiry of %s", delivery_id)

    def _expiry_loop(self) -> None:
        while not self._stopping.wait(min(1.0, max(0.01, self.pending_ttl_s / 4))):
            self._expire(time.monotonic())
            try:
                self._steer_limit_line()
            except Exception:  # noqa: BLE001 - logged; the next tick tries again
                log.exception("steering the run limit's line failed")

    def _expire(self, now: float) -> None:
        """Settle every delivery or command the adapter has held unsettled past
        `pending_ttl_s` (the submit in flight, each steer not yet confirmed, the command),
        and free its slot. A late word from the adapter about it is ignored, and its
        `entering` answers `on_expired`. The adapter's `on_expired` runs on a thread of its own:
        an adapter stuck in a hand-off never holds up this sweep."""
        ttl = self.pending_ttl_s
        freed: list[str] = []
        with self._lock:
            if self._gone is not None:
                return
            d = self._deliveries.get(self._inflight) if self._inflight else None
            if (d is not None and d.state == _INFLIGHT and d.handed_at is not None
                    and now - d.handed_at >= ttl):
                log.warning("the harness neither started nor refused delivery %s within "
                            "%d s; it answers lost", d.id, int(ttl))
                self._expire_delivery(d, "neither started nor refused it")
                self._inflight = None
                freed.append(d.id)
            for d in list(self._deliveries.values()):
                if (d.state == _STEERING and d.handed_at is not None
                        and now - d.handed_at >= ttl):
                    log.warning("the harness neither took nor refused steer %s within "
                                "%d s; it answers lost", d.id, int(ttl))
                    self._expire_delivery(d, "neither took nor refused it")
                    freed.append(d.id)
            c = self._commands.get(self._command_inflight) if self._command_inflight else None
            if c is not None and c.result is None and c.effect_at is not None:
                # Past its moment of effect the command ran: a stop that never reported
                # leaves shells turns cannot vouch for, and never turns `ran` into a
                # failure.
                if now - c.effect_at >= SHELL_STOP_S + SHELL_REPORT_MARGIN_S:
                    log.warning("/%s (%s) took effect but its shell stop did not report "
                                "within %g s; it answers ran with the shells unvouched",
                                c.request.name, c.request.id,
                                SHELL_STOP_S + SHELL_REPORT_MARGIN_S)
                    self._settle_command(c, Ran(
                        self._ran_session_id(c),
                        c.shells if c.shells is not None else _unvouched()))
            elif c is not None and c.result is None and now - c.handed_at >= ttl:
                log.warning("the harness did not settle /%s (%s) within %d s; it answers "
                            "failed", c.request.name, c.request.id, int(ttl))
                c.expired = True
                self._settle_command(c, Failed(f"{EXPIRED}: the harness did not settle it "
                                               f"within {ttl:g} s"))
        if freed:
            self._pump()
            threading.Thread(target=self._tell_expired, args=(freed,), daemon=True,
                             name="turns-endpoint-expired").start()

    def _expire_delivery(self, d: Handed, what: str) -> None:
        """Under the lock: `d` reads `Lost` `expired`."""
        d.expired = True
        lost = Lost(f"{EXPIRED}: the harness {what} within {self.pending_ttl_s:g} s")
        self._drop_restart(d)
        d.turn = None
        self._settle(d, started=lost, ended=lost)

    def _pump(self) -> None:
        """Put the next held delivery in flight, once no turn runs, none is in flight and
        a load is accepted."""
        with self._lock:
            if (self._gone is not None or self._inflight or not self._queue
                    or self.harness.loading() or self.ledger.read().turn_open):
                return
            self._hand_submit(self._deliveries[self._queue.popleft()])

    def _unsteer(self, d: Handed) -> None:
        """Under the lock: a steer settling without the harness taking it leaves the turn
        it was recorded against, and no longer restarts its run limit."""
        self._drop_restart(d)
        if d.turn is not None and d.id in d.turn.steered:
            d.turn.steered.remove(d.id)
            d.started = None
        if d.state == _STEERING:
            d.turn = None

    def _refuse(self, d: Handed, reason: str, *, early: bool = False) -> None:
        """Settle `d` refused. `early`: the endpoint decided it from its own record
        before handing the delivery on, so the `deliver` or `steer` answer carries it."""
        refused = Refused(reason)
        if early and d.started is None:
            d.early = refused
        self._settle(d, started=refused if d.started is None else None, ended=refused)
        if self._inflight == d.id:
            self._inflight = None
        with contextlib.suppress(ValueError):
            self._queue.remove(d.id)

    def _register_fork_tools(self, d: Handed, agent_id: str) -> None:
        """Under the lock: key a fork and its optional tool list on the guard runner."""
        guards = getattr(self.harness, "guards", None)
        setter = getattr(guards, "set_fork_list", None)
        if setter is None:
            return
        from . import tool_list as turns_tool_list

        spec = d.spec.report if isinstance(d.spec.report, Mapping) else {}
        start_dir = str(spec.get("cwd") or getattr(self.harness, "cwd", "") or "")
        stamp_value = turns_tool_list.stamp(d.spec.tools, start_dir or None) \
            if d.spec.tools else ""
        setter(agent_id, stamp_value)

    def _clear_fork_tools(self, d: Handed) -> None:
        agent = d.agent
        if not agent:
            return
        self._clear_fork_tools_for_agent(agent)

    def _clear_fork_tools_for_agent(self, agent_id: str) -> None:
        guards = getattr(self.harness, "guards", None)
        clearer = getattr(guards, "clear_fork_list", None)
        if clearer is not None:
            clearer(agent_id)

    def fork_agent_ended(self, agent_id: str) -> None:
        """The agent `agent_id`'s own round has ended: drop its fork tool list."""
        with self._lock:
            self._clear_fork_tools_for_agent(agent_id)

    def _settle(self, d: Handed, *, started=None, ended=None) -> None:
        if started is not None:
            d.started = started
        if ended is not None:
            d.ended = ended
            # A lost fork's agent may still be running (its round lapsed, or a
            # cancel's stop failed), so its list holds until its own round ends.
            if d.spec.kind == "fork" and not isinstance(ended, Lost):
                self._clear_fork_tools(d)
        if d.ended is not None and d.state != _DONE:
            d.state = _DONE
            # A kept end stays in the record, out of the settled ones, until acked.
            if not (d.keep and self._write_kept(d)):
                self._remember_settled(d)
        self._cond.notify_all()

    def _remember_settled(self, d: Handed) -> None:
        """Under the lock: `d` joins the settled deliveries kept for a late `wait`."""
        d.keep = False
        self._settled.append(d.id)
        while len(self._settled) > SETTLED_KEPT:
            self._deliveries.pop(self._settled.popleft(), None)

    def _write_kept(self, d: Handed) -> bool:
        """Under the lock: write the kept end of `d`, which has just settled. A request
        the endpoint answered `gone` was never taken, so nothing is kept for it. False
        when nothing was written; a write that fails is logged, and the end stays in
        this endpoint's record until acked."""
        if isinstance(d.early, Refused) and d.early.reason == REFUSED_GONE:
            return False
        ended = d.value("ended")
        started = d.value("started") or ended
        record = turns_kept.entry(
            endpoint=self.name, session_ids=self.session_ids(), delivery=d.id,
            ref=d.ref, kind=d.spec.kind, by=d.spec.by, started=started.to_wire(),
            ended=ended.to_wire())
        try:
            turns_kept.write(record, self.env)
        except OSError:
            log.exception("the kept end of %s (ref %r) was not written", d.id, d.ref)
        return True

    def _keep_report(self, end: str, reason: str | None, text: str | None) -> None:
        """A caller's invocation ended at this child's endpoint, which keeps it: write
        its kept end, under the invocation's id. Raises `OSError`."""
        duty = self.reporter.duty
        record = turns_kept.report_entry(
            endpoint=self.name, session_ids=self.session_ids(), invocation=duty.invocation,
            end=end, reason=reason, text=text, child=duty.child)
        with self._lock:
            turns_kept.write(record, self.env)
        log.info("invocation.ended session=%s invocation=%s child=%s end=%s by=child "
                 "kept=caller reason=%s", self.ledger.session_id, duty.invocation,
                 duty.child, end, reason)

    def ack(self, ref: str) -> bool:
        """The asker is done with the kept end of `ref`: remove it, from this
        endpoint's record and from the kept ends of this session, earlier endpoints'
        included. A delivery carrying `ref` that has not settled yet is left as it is:
        its end is kept when it settles. True when a kept end was removed."""
        with self._lock:
            removed = False
            for d in list(self._deliveries.values()):
                if d.ref == ref and d.keep and d.state == _DONE:
                    self._remember_settled(d)
                    removed = True
            try:
                removed = turns_kept.remove(ref, session_ids=self.session_ids(),
                                            endpoint=self.name, env=self.env) or removed
            except OSError:
                log.exception("the kept ends of ref %r were not removed", ref)
                raise
            return removed

    def _settle_command(self, c: _Command, result) -> None:
        c.result = result
        if self._command_inflight == c.request.id:
            self._command_inflight = None
        self._cond.notify_all()
        try:
            self.harness.on_command_settled(c.request, result)
        except Exception:  # noqa: BLE001 - the command has settled either way
            log.exception("the adapter failed at the settle of /%s (%s)", c.request.name,
                          c.request.id)

    def _command_ready(self, source: str | None) -> None:
        """Under the lock: a Ready was raised. A compaction handed to the adapter took
        effect at the next Ready with source `compact`."""
        if source != "compact" or self._command_inflight is None:
            return
        c = self._commands.get(self._command_inflight)
        if c is None or c.result is not None or c.request.name != "compact" or not c.handed:
            return
        c.ready = True
        if c.effect_at is None:
            c.effect_at = time.monotonic()
        self._settle_if_ran(c)

    def _settle_if_ran(self, c: _Command) -> None:
        """Under the lock: settle `c` `ran` once all it waits for has come. A compaction
        needs its Ready, and with `stop_shells` the stop's report too; a `clear` or
        `exit` needs the adapter's word."""
        if c.result is not None:
            return
        if c.request.name == "compact":
            if not c.ready or (c.request.stop_shells and not c.ran):
                return
        elif not c.ran:
            return
        self._settle_command(c, Ran(self._ran_session_id(c), c.shells))

    def _ran_session_id(self, c: _Command) -> str | None:
        """The `new_session_id` a `ran` carries: a `clear`'s new id, else None."""
        if c.request.name != "clear":
            return None
        return c.new_session_id or self.ledger.session_id

    def _move_duty(self, d: Handed) -> None:
        """Outside the lock: the turn `d` opens starts, so a later brief's invocation
        becomes the one this child owes its report for (`Reporter.move`). The prompt the
        delivery raises and the turn's start both ask; the second changes nothing."""
        if d.invocation is None or self.reporter is None:
            return
        try:
            self.reporter.move(d.invocation)
        except Exception:  # noqa: BLE001 - logged; the duty stays where it was
            log.exception("moving the report duty to invocation %s failed", d.invocation)

    def _held_turn(self, turn_id: str | None) -> Turn | None:
        for turn in self._held:
            if turn.turn_id == turn_id:
                return turn
        return None

    def _decide(self, turn: Turn, d: Handed | None) -> None:
        """Under the lock: a held turn's tie is decided. Raise its held events in order,
        naming `d` (or none: the person's turn), and settle `d` from them."""
        with contextlib.suppress(ValueError):
            self._held.remove(turn)
        turn.held = False
        if d is not None:
            turn.delivery_id = d.id
            d.state = _STARTED
            d.turn = turn
            d.started = Started(turn.turn_id)
            if self._inflight == d.id:
                self._inflight = None
            with contextlib.suppress(ValueError):
                self._queue.remove(d.id)
        self._emit(self._turn_started(turn))
        for steered in turn.steered:         # taken while the turn was held
            self._emit(self._turn_steered(turn, steered))
        self._release_stream(turn)
        if turn.ended_held:
            self._turn_closed(turn)
        self._cond.notify_all()

    def _release_stream(self, turn: Turn) -> None:
        """Under the lock: the reply events held while `turn` waited for its tie go out
        to the streaming watches, after its `TurnStarted` and before its `TurnEnded`."""
        stream = self._ended_streams.pop(turn.turn_id, None) if turn.turn_id else None
        if stream is None and self._stream is not None and self._stream.turn_id == turn.turn_id:
            stream = self._stream
        if stream is None:
            return
        stream.waiting = False
        self._stream_out(stream, None)

    def _turn_closed(self, turn: Turn) -> None:
        if turn.held:
            turn.ended_held = True   # its TurnEnded waits with its TurnStarted
            return
        outcome = turn.outcome or "error"
        ended = Ended(turn.turn_id, outcome, answer=turn.answer, error=turn.error,
                      synthetic=turn.synthetic, error_kind=turn.error_kind,
                      resets_at=turn.resets_at)
        for delivery_id in [turn.delivery_id, *turn.steered]:
            d = self._deliveries.get(delivery_id) if delivery_id else None
            if d is not None and d.state != _DONE:
                self._settle(d, ended=ended)
        self._last_closed = turn
        self._emit(TurnEnded(turn.turn_id, turn.session_id, turn.turn_number, outcome,
                             self._turn_deliveries(turn), turn.command, turn.error,
                             turn.stop_reason, turn.synthetic, turn.error_kind,
                             turn.resets_at))
        reply = turn.reply_text if turn.reply_text_askers else None
        reporter = self.reporter
        # Read before the settling below starts, so a report held at the turn's end reads
        # held whatever the settling does next.
        held = reporter.report_held() if reporter is not None else None
        if (reporter is not None and not self._stopping.is_set()
                and reporter.has_candidate_open()):
            threading.Thread(target=self._settle_report, args=(reporter.duty.invocation,),
                             daemon=True, name="turns-report-settle").start()
        self._ask(self._event("turn", turn_id=turn.turn_id, outcome=outcome,
                              own=turn.own, reply_text=reply, report_held=held),
                  reply_text_listeners=turn.reply_text_askers)
        self._queue_wake()

    def _turn_started(self, turn: Turn) -> TurnStarted:
        return TurnStarted(turn.turn_id, turn.session_id, turn.turn_number,
                           self._turn_deliveries(turn)[:1] if turn.delivery_id else (),
                           turn.command)

    def _turn_steered(self, turn: Turn, delivery_id: str) -> TurnSteered:
        return TurnSteered(turn.turn_id, turn.session_id, self._delivery_ref(delivery_id))

    def _turn_deliveries(self, turn: Turn) -> tuple[DeliveryRef, ...]:
        """Every delivery `turn` took, the opening one first, then each steered one in
        the order taken."""
        out = []
        if turn.delivery_id:
            out.append(self._delivery_ref(turn.delivery_id, "opened"))
        out.extend(self._delivery_ref(i, "steered") for i in turn.steered)
        return tuple(out)

    def _delivery_ref(self, delivery_id: str, how: str | None = None) -> DeliveryRef:
        d = self._deliveries.get(delivery_id)
        return DeliveryRef(delivery_id, d.ref if d is not None else None, how)

    def _open_turn(self) -> OpenTurn | None:
        """Under the lock: the open turn as its `turn.started` named it, or None (no turn
        open, or one held for its tie, whose `turn.started` has not gone out)."""
        turn = self.ledger.open
        if turn is None or turn.held:
            return None
        opening = self._delivery_ref(turn.delivery_id) if turn.delivery_id else None
        return OpenTurn(turn.turn_id, opening, turn.command, turn.started_at)

    def _emit(self, event) -> None:
        """Under the lock: send a notification to every watch, in ledger order."""
        if isinstance(event, Ready):
            self._ready = event
        method, params = event.METHOD, event.to_params()
        for conn in self._watchers:
            conn.notify_threadsafe(method, params)

    def _event(self, name: str, **extra):
        return SessionEvent(event=name, harness=self.harness.name,
                            session_id=self.ledger.session_id, env=self.env,
                            cwd=getattr(self.harness, "cwd", None) or None, **extra)

    def _invocation_ended(self, inv: turns_invocations.Invocation) -> None:
        """An invocation ended: its outcome row is written when it is the parent's
        (`_writes_row`), its held copy is removed, the session's listeners are told, and
        what waits wakes. An end that leaves no report placed (`LOST_ENDS`) with no hold
        open on it, and none that closed and told it already (`_hold_told`), is told to
        the session in one line (`_lost_line`): steered into the running turn, or handed
        in as a turn of its own when none runs. A hold open on it tells it instead: in its
        own line, or in that one line when it is let go with none (`_lost_untold`)."""
        with self._lock:
            self._cond.notify_all()
            gone = self._gone is not None
            hold = self._holds.get(inv.id)
            held = hold is not None and hold.open
            if held:
                hold.end_seen = True        # the hold's own line tells this end
            if inv.id in self._hold_told:   # the hold closed and told it already
                self._hold_told.discard(inv.id)
                held = True
            meta = self._fired_meta.get(inv.id)
            fork_row = inv.id in self._fork_rows
            self._fork_rows.discard(inv.id)
        copy = turns_held_copy.read(inv.id, self.env) \
            if not fork_row and self._writes_row(inv) else None
        turns_held_copy.remove(inv.id, self.env)
        if not fork_row and self._writes_row(inv):
            self._record_end(inv, copy)
        if gone:
            return
        if inv.end in LOST_ENDS and not held:
            self._tell_lost(inv, meta)
        reported = ("passed", "nothing-found", "failed", "undeliverable", "unchecked")
        if inv.launch is not None and inv.end not in reported:
            self._cancel_fork(inv.launch)
        elif inv.end not in reported:
            with self._lock:
                by_inv = [d.id for d in self._deliveries.values()
                          if d.spec.kind == "fork" and d.state != _DONE
                          and isinstance(d.spec.report, Mapping)
                          and str(d.spec.report.get("invocation") or "") == inv.id]
            for delivery_id in by_inv:
                self._cancel_fork(delivery_id)
        self._ask(self._event("invocation", invocation=inv.id, child=inv.child,
                              end=inv.end, reason=inv.reason))

    def _tell_lost(self, inv: turns_invocations.Invocation, meta: Fired | None) -> None:
        """Outside every lock: tell the session `inv`'s lost end in its one line, steered
        into the running turn or handed in as a turn of its own (`_steer_else_deliver`)."""
        line = _lost_line(inv, meta.lost_notice if meta is not None else "")
        how, d = self._steer_else_deliver(line, by="turns")
        log.info("report.lost-told session=%s invocation=%s end=%s how=%s delivery=%s",
                 self.ledger.session_id, inv.id, inv.end, how, d.id)

    @staticmethod
    def _writes_row(inv: turns_invocations.Invocation) -> bool:
        """Whether the parent writes `inv`'s outcome row: for every end its table took
        but a `passed` taken at a hand-in, which the child writes after its post, and an
        end the child sent and the table took as sent (`report.CHILD_ROW_ENDS`), which
        the child writes. A `passed` decided from another end is a held copy's, the
        parent's."""
        if inv.end == "passed":
            return inv.sent != "passed"
        return not (inv.by == turns_report.BY_CHILD and inv.sent == inv.end
                    and inv.end in turns_report.CHILD_ROW_ENDS)

    def _record_end(self, inv: turns_invocations.Invocation,
                    copy: Mapping[str, Any] | None) -> None:
        """Write the parent's outcome row for `inv`, outside every lock: who sent the
        end (`by`), the child's session when `launched` named it, and the `check_ms` of
        its held copy `copy` when its check finished."""
        check_ms = copy.get("check_ms") if copy is not None else None
        turns_report.record({"at": time.time(), "parent": self.ledger.session_id,
                             "child": inv.child, "target": "parent",
                             "session": inv.child_session, "invocation": inv.id,
                             "outcome": inv.end, "tries": None, "reason": inv.reason,
                             "by": inv.by, "check_ms": check_ms}, env=self.env)

    def _rewrite_hello(self) -> None:
        if self._server is None or self._gone is not None:
            return                  # not open yet (open() writes it), or ending
        try:
            self._write_hello()
        except OSError as exc:
            log.warning("rewriting %s failed: %s", self.hello_path, exc)


def fork_note(fork: str | None, env: Mapping[str, str],
              duty: turns_report.Duty | None) -> str:
    """A Claude Code fork's start note: the parent its launch stamped (`FORK_OF_ENV`,
    left out when unstamped), the fork's own session id `fork` to use, `moxi` by its bare
    name, the shell forms its tool list admits (`tool_list.admitted_forms`), and, when
    `duty` is owed, the report duty's text (`report.duty_text`), in one pair of
    brackets."""
    parent = (env.get(FORK_OF_ENV) or "").strip()
    head = f"fork of session {parent}. " if parent else ""
    if not (env.get(turns_tool_list.TOOLS_ENV) or "").strip():
        forms = "not narrowed by a Moxi tool list"
    else:
        the_stamp = turns_tool_list.read_stamp(env.get(turns_tool_list.TOOLS_ENV))
        forms = "none" if the_stamp is None else \
            turns_tool_list.admitted_forms(the_stamp.entries)
    me = (f"This fork is session {fork}; use {fork}, not an earlier session id or "
          "identity in the inherited conversation." if fork else
          "This is a fork; use no earlier session id or identity in the inherited "
          "conversation.")
    parts = [f"{head}{me} Run moxi by its bare name. Allowed shell forms: {forms}."]
    if duty is not None:
        parts.append(turns_report.duty_text(duty))
    return "[turns: " + " ".join(parts) + "]"


@dataclass
class _Hold:
    """One prompt's hold on one invocation."""

    child: str
    #: The accepted report placed into it.
    text: str | None = None
    open: bool = True
    #: `_invocation_ended` saw it open, so the hold tells the end: in its line, or in
    #: the lost line when it is let go with none.
    end_seen: bool = False


@dataclass
class LaterHold:
    """The holds one `hold_later` prompt left open: `id`, what `hold_wait` and
    `hold_release` name them by; `children`, the held children's names; and `cap_s`, the
    longest of their caps, in seconds."""

    id: str
    children: tuple[str, ...]
    cap_s: float
    holding: list[Fired] = field(repr=False, default_factory=list)
    fired_at: float = 0.0
    asked: bool = False
    released: threading.Event = field(repr=False, default_factory=threading.Event)
    timer: threading.Timer | None = field(repr=False, default=None)

    def line(self) -> str:
        """The context line of an answer that opens these holds and has no other text."""
        names = ", ".join(self.children)
        return f"[turns: waiting for a report from {names}, up to {self.cap_s:g} s]"

    def to_leg(self) -> dict[str, Any]:
        """The hold as the leg names it to a runner: its id, children and cap."""
        return {"id": self.id, "children": list(self.children), "cap_s": self.cap_s}


def _unsettled_why(end: str, by: str | None, reason: str | None) -> str:
    """Why a held copy placed for `end` had no Stop decision."""
    if end == "capped":
        return turns_report.HOLD_CAP_PASSED if by == "hold" \
            else turns_report.LIFE_BOUND_PASSED
    if end == "child-gone":
        return turns_report.SESSION_ENDED
    return reason or turns_report.SESSION_ENDED


def _lost_line(inv: turns_invocations.Invocation, notice: str) -> str:
    """The one line an end that left no report placed is told in: `notice` and the end,
    when the registration set one; otherwise turns' own."""
    if notice:
        return f"{notice} ({inv.end}: {inv.reason})" if inv.reason \
            else f"{notice} ({inv.end})"
    if inv.end == "failed":
        return f"[child {inv.child} failed to report: {inv.reason}]"
    why = f": {inv.reason}" if inv.reason else ""
    return f"[child {inv.child}'s report did not arrive ({inv.end}){why}]"


def _hold_line(f: Fired, inv, hold: _Hold) -> str | None:
    """What a hold attaches to its prompt as it ends."""
    if inv is None or inv.end is None:
        return None                          # a timed hold that ran out: nothing yet
    if inv.end in ("passed", "unchecked") and hold.text:
        return f"Report from {f.child}:\n{hold.text}"
    if inv.end == "passed":
        return None
    if inv.end in ("nothing-found", "declined"):
        return None
    if inv.end == "capped":
        return f"[child {f.child} did not report within {f.wait_s:g} s]"
    if inv.end == "failed":
        return f"[child {f.child} failed to report: {inv.reason}]"
    if inv.end == "undeliverable":
        return f"[child {f.child} reported and the report was not delivered: {inv.reason}]"
    return f"[child {f.child} {inv.end}: {inv.reason}]" if inv.reason \
        else f"[child {f.child} {inv.end}]"


def _busy(live: Live | None, *, include_shells: bool = True) -> bool:
    """A subagent pending, running or waiting, or a list that could not be read: unknown
    counts as busy, never as 0. With `include_shells` False the background shells the adapter
    counts among `agents` are left out, as a command with `stop_shells` reads it."""
    return live is None or live.busy(include_shells=include_shells)


def _unvouched() -> Shells:
    """A shell stop turns cannot vouch for: nothing named, the unnamed entry left."""
    return Shells((), (LeftShell(None, SHELL_UNLISTED),), complete=False)


def _moved(reading: Reading, version_seen: int | None) -> str | None:
    """Where a start or command takes effect: a turn opened, or the ledger moved, since
    the snapshot it passed."""
    if reading.turn_open:
        return "busy-turn"
    if reading.version != version_seen:
        return "stale-turn"
    return None


__all__ = ["COMMAND_RATE_S", "COMMAND_WAIT_S", "SETTLED_KEPT", "PENDING_TTL_S",
           "SHELL_REPORT_MARGIN_S", "HOLD_STEP_S", "LOST_ENDS", "RUNNER_ASK_MARGIN_S",
           "OLD_CODE_FLOOR_ROW", "WAKE_FLOOR_ROW", "AnswerLoan", "Endpoint",
           "Handed", "LaterHold", "fork_note", "package_version"]
