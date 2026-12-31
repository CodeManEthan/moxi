"""Launch a Codex session behind a turns endpoint.

``launch`` owns one app-server, one thread, its hook server, and an optional Codex
window. The app-server link reconnects and resumes the same thread after a connection
or child failure. Calls into the endpoint settle every submitted delivery and every
steer.

A turn is open in the ledger from its start until Codex says it is over:
``turn/completed``; a ``thread/status/changed`` to a non-active status with no
``turn/completed`` within ``TURN_COMPLETED_GRACE``; a load whose answer shows it gone; or
a dead app-server. No hook closes a turn, and neither does a turn or status notification
that names another thread (a spawned subagent's, on the same connection). A delivery reads ``Refused`` only when Codex
did not take its text (the request was never sent, or Codex answered it with an error);
once the request went out it reads ``Started`` on a turn the host has just learned of,
or ``Lost("untied: ...")`` at once.

A fresh thread. Codex writes no rollout for a thread until something enters its
history, and ``thread/resume`` refuses a thread with none. So right after
``thread/start`` the host injects one developer item (``thread/inject_items``), which
writes the rollout and is not a turn: no model call is made, and the window opens on an
empty transcript. The load is accepted, and raises Ready ``startup``, once Codex takes
the item. A Codex without ``thread/inject_items`` is refused for good, with no retry and
no turn sent in its place.

A forked thread. A launch given ``fork`` makes its first load a ``thread/fork`` of that
thread: Codex copies the thread's history into a new thread, live parent or not, and the
new thread is the session. It is loaded as a resumed thread is, its turn list read and no
item injected, since the copied history is its rollout. Its id names the session from
the fork's answer on, so a later load resumes it.

Unturned threads. A thread is unturned until its first turn has run. The mark is set
when the inject is accepted, or on a resumed load whose turn list is empty. It is
cleared when the hook server has answered the thread's first ``SessionStart`` since the
load, or when that first turn ends, whichever the host sees first; ``turn/started``
never clears it. While it is set, a resumed load raises Ready ``startup``, and the hook
server reads a ``SessionStart`` ``resume`` as ``startup``: Codex says ``resume`` at the
first turn of a thread reloaded before any turn, and the listeners would otherwise never
be asked with ``startup`` for that session.

Subagents. The host lists Codex's collab subagents from the ``collabAgentToolCall``
items it sees, rebuilt from the thread's history at each resumed load. A spawn that comes
as a ``subAgentActivity`` item (Codex's ``multi_agent_v2``) carries no state turns can
follow, so from the first one, live or in the history, the list is not complete for the
thread's life: the agent count reads unknown, and every check that waits for no busy
subagent (``refuse_agents``, ``clear``, ``compact``) refuses, even with none running.

Steers. The endpoint records a steer and answers its caller at once; ``append`` runs on
the endpoint's ordered worker, so steers reach ``turn/steer`` one at a time in the order
recorded. ``steering`` (called as the steer is recorded) puts its id in ``_steering``, and
a ``turn/completed`` that comes while any id is there is held until that steer settles:
the hold starts at record, not when the worker reaches the steer, so a steer recorded
while the turn ran is either taken into that turn or refused ``idle``, and ``turn.ended``
lists it when taken. ``turn/steer`` answered reports ``steered``; "no active turn" reports
``refused`` ``idle``; no answer within the app-server client's bound reports ``lost``. A
steer the endpoint settles meanwhile (its own bound) goes to ``on_expired``, which drops it
from ``_steering`` and runs the completions it held. Its ``turn/steer``, if already sent,
may still be taken by Codex: the caller read ``lost``, and Codex's late answer changes
nothing.

Cache source. ``cache_source`` is the ``sessions`` folder of the Codex home the
app-server's environment names, where Codex writes the thread's rollout.

The window. Codex has no call that reads what is typed in its window, so with a window
the live facts say no draft and an unread box. What promises not to land on a draft is
refused ``draft`` there instead: a delivery with ``refuse_draft``, and ``clear``.

Clear. ``command`` runs ``clear`` on the endpoint's worker, by a new thread on the same
app-server connection: ``thread/start`` with the launch's own options and
``sessionStartSource`` ``clear``, ``verify``, and the opening item. Only when Codex has
taken that item does the host move: the session id, the rollout, the generation's thread
and fresh subagent, terminal, usage and prompt records change under one hold of the lock,
and one ``Ready(clear)`` follows. Any failure before that, the connection's end included,
leaves the host on the old thread. MCP startup notices that name a thread the host does
not hold yet are kept while a clear runs, and the new thread's are handed to the settle
the clear starts. With ``stop_shells`` the old thread's terminals are stopped after the
move; then the host unsubscribes from the old thread. The first ``SessionStart`` of the
new thread is asked of the listeners as ``clear`` (``start_source``), so its first turn
carries the start text of a cleared session.

Compaction. ``command`` runs ``compact`` on the endpoint's worker: with ``stop_shells`` it
first lists the background terminals (a method-not-found refuses ``unsupported``; any
other failure leaves a list turns cannot vouch for), then re-checks the ledger and the
live facts, and sends ``thread/compact/start``. Codex runs the compaction as a turn of its
own, which the host reports with ``command`` ``compact``. Its ``PostCompact`` hook raises
``Ready(compact)``, which settles the command in the core; with ``stop_shells`` the host
then terminates the terminals it lists at that moment, lists them again, and reports
what it stopped (``command_ran``), all within ``SHELL_STOP_S``.

Guards and after-tool. The host loads the guards that are on at its attach and at each
``ready`` (a ``GuardRunner`` for ``codex``, watched only when the host has a window), and
writes the record of what is configured on (``guards.seen``). Its table holds the loaded
entries and the stand-ins of the guards that are on but didn't load (only the stand-ins,
by the record, when turns' config didn't read). It registers ``PreToolUse`` for the launch
only when that table covers Codex, with a matcher built from its Codex patterns
(``codex_hooks``), so the hook exists even when nothing loaded. At each ``PreToolUse``
ping it matches the call against its table (``guards.run.decide``): a data-only guard or a
stand-in refuses at once, judge guards are judged in this process, and the answer goes
back in Codex's hook output form. The host sets ``codex_hooks.HOST_ENV`` on its
app-server, naming its hook address (its socket, or its pipe on Windows), so the guards
hook turns places in the user's Codex
config asks it (``answers_for``) whether it holds the call's thread and its matcher names
the call's tool, and leaves those calls to it. The command also carries the cover rule of each entry
that refuses when the host doesn't answer (``codex_hooks``): with no window, the removal,
no-nested-agents and ask-step entries (at ``on_error = "deny"`` there), the stand-ins and
every guard that declared ``on_error = "deny"``; with a window, only the guards that
declared it, while the table still holds the stand-ins. The call's ``cwd`` is the
hook input's when absolute, else the launch directory. ``PostToolUse`` is registered only
when an installed listener row names ``after-tool``. The main loop's calls reach a row
only while its floor lets them: the main thread's context is
``tokenUsage.last.totalTokens`` of its last ``thread/tokenUsage/updated``, and a row is
skipped only while that reading is below the row's floor; with no reading yet no row is
skipped. A subagent's call always reaches every row. ``record_path`` is the thread's
rollout (``thread.path`` in the load answer, else the hook's ``transcript_path``) on the
main loop, and the subagent's own ``transcript_path`` in a subagent.

Terminal shells. The host starts Codex with its live terminal as Codex's own config and
the launch's options leave it. In a session the launcher stamped, with a shell-command
guard on, the guard runner's plain-shell check (``guards.plain_shell``) refuses a call that
opens a plain shell, through the host's hook as through any other.

Limits and MCP servers. After each accepted load the host reads the account's rate limits
(``account/rateLimits/read``) once, and Codex pushes ``account/rateLimits/updated`` with
token counts; each reading goes to the ``codex_limits`` rows unparsed, and
``usage.codex_limits`` reads one on request. At each ``ready`` (the load's, and a
compaction's two) and on ``mcp.reload`` the host settles the MCP servers its thread
config names, reloading them once when one reads ``failed`` (``codex_mcp``).

Sound. Each load reads ``model/list``, which says for each model what it takes
(``inputModalities``), and the model the load answer names. The session offers ``sound``
while that model takes ``audio``; ``model/rerouted`` and ``thread/settings/updated`` name a
new model, and a clear's answer its new thread's. A Codex without ``model/list`` takes no
sound. A delivery with a sound file is judged again when it is handed over, by the model
then, and goes in as a ``localAudio`` item with the file's path after the text.

The ending form: once a Stop is answered unblocked, Codex may complete the turn
at any moment, and a steer it takes in that gap can be written into the turn and never
answered. So the turn is marked ending: it stays open, but no ``turn/steer`` for it goes
out after the Stop answer, and a steer reads ``idle``. A ``turn/steer`` already on its
way when the hold answers is let finish first, so it reaches Codex inside the hook.
"""

from __future__ import annotations

import atexit
import contextlib
import logging
import os
import random
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from moxi import doctor as moxi_doctor
from moxi import harnesses
from moxi.paths import script

from . import client as turns_client
from . import codex_hooks
from .codex_appserver import LIMITS_READ, LIMITS_READ_S, LIMITS_UPDATED
from .codex_env import CODEX_WINDOW_CLEAR_FILE_ENV
from .codex_mcp import STARTUP_STATUS, McpSettle, rendered
from . import codex_protocol as proto
from . import protocol
from .doctor import MODULE
from .endpoint import Endpoint
from .guards import MAX_WAIT_KEY, MAX_WAIT_MS, ON_KEY, Prompt, ToolCall
from .guards.run import GuardRunner, decide
from .guards.seen import STAND_IN_PREFIX
from .harness import SHELL_STOP_S, CommandRequest, Delivery, Harness, Live
from .results import (SHELL_UNLISTED, Agent, Agents, Failed, LeftShell, Refused,
                      Shells, StopFacts, check_sound)

log = logging.getLogger("moxi.turns.codex")

BINARY = "codex"
STEER_ATTEMPTS = 5
#: The most `model/list` pages a load reads; models past them take no sound.
MODEL_LIST_PAGES = 20
TURN_STARTED_WAIT = 10.0
#: How long the ledger keeps a turn open after Codex reports the thread no longer active
#: without a ``turn/completed`` for it (an Interrupt whose completion was lost).
TURN_COMPLETED_GRACE = 5.0
#: How long an unblocked Stop answer waits for a ``turn/steer`` already sent to be
#: answered, so that Codex takes it before the answer (inside the hook).
STEER_DRAIN_WAIT = 1.0
#: The reason of a delivery Codex was sent and the host could not tie to a turn.
UNTIED = "untied: Codex took the text into a turn the host could not tie it to"
RECONNECT_WAIT = 0.5
BACKOFF_MAX = 30.0
BACKOFF_FACTOR = 2.0
BACKOFF_JITTER = 0.2
VERIFY_WAIT = 30.0
#: How long one ``thread/backgroundTerminals/list`` may take, in seconds.
TERMINALS_WAIT = 2.0
#: How long a clear waits for ``thread/unsubscribe`` of the old thread, in seconds.
UNSUBSCRIBE_WAIT = 2.0
#: The most output bytes kept for one running terminal.
TAIL_MAX_BYTES = 4096
#: The most running terminal buffers kept for one session.
SHELLS_LIVE_MAX = 64
#: The developer item a fresh thread is opened with. It stays in the thread's
#: model-visible history for every later turn, so it is a plain statement, not an
#: instruction. Codex refuses an empty item list.
READY_ITEM = "This thread was opened by Moxi's turns host."
#: The trouble line of a load refused because Codex cannot inject the item.
INJECT_MISSING = ("this Codex has no thread/inject_items; Codex 0.153.0 has it. "
                  "Update Codex, then launch again.")
OWNED_OPTIONS = frozenset({
    "cwd", "developerInstructions", "threadId", "excludeTurns", "approvalPolicy",
})
#: The sandbox modes a thread may ask for, and the policy type a load answer reports
#: for each.
SANDBOX_POLICY_TYPES = {"read-only": "readOnly", "workspace-write": "workspaceWrite",
                        "danger-full-access": "dangerFullAccess"}


def verify_options(options: Mapping, answer: Mapping | None, cwd) -> str | None:
    """Why a load's answer does not report the sandbox `options` asked for, or None.

    `options` are the thread parameters the load sent, `answer` is the `thread/start`
    or `thread/resume` result, and `cwd` the thread's working directory. Only a
    top-level `sandbox` is checked: its policy type, and for `workspace-write` the
    network access and writable roots under `config["sandbox_workspace_write"]`. A
    `permissions` profile, or an answer that reports no sandbox, is not checked. The
    app-server leaves the working directory out of the writable roots, since
    workspace-write grants it, so the answer's cwd and `cwd` both count as granted.
    """
    mode = options.get("sandbox")
    reported = (answer or {}).get("sandbox")
    if not mode or not isinstance(reported, Mapping):
        return None
    want = SANDBOX_POLICY_TYPES.get(mode)
    if want and reported.get("type") != want:
        return f"sandbox is {reported.get('type')!r}, not {want!r}"
    if want != "workspaceWrite":
        return None
    settings = (options.get("config") or {}).get("sandbox_workspace_write") or {}
    if bool(reported.get("networkAccess")) != bool(settings.get("network_access")):
        return (f"network access is {'on' if reported.get('networkAccess') else 'off'}, "
                f"not {'on' if settings.get('network_access') else 'off'}")
    have = {os.path.realpath(str(root)) for root in reported.get("writableRoots") or []}
    for granted in ((answer or {}).get("cwd"), cwd):
        if granted:
            have.add(os.path.realpath(str(granted)))
    missing = [str(root) for root in settings.get("writable_roots") or []
               if os.path.realpath(str(root)) not in have]
    if missing:
        return f"writable roots lack {', '.join(missing)}"
    return None


def _backoff_delays(rng=random):
    delay = RECONNECT_WAIT
    while True:
        yield min(delay, BACKOFF_MAX) * (1 + rng.uniform(-BACKOFF_JITTER, BACKOFF_JITTER))
        delay = min(delay * BACKOFF_FACTOR, BACKOFF_MAX)


def _turn_error(value) -> str | None:
    """One line from Codex's turn error, including its machine reason when distinct."""
    if not isinstance(value, dict):
        return None
    message = " ".join(str(value.get("message") or "").split())
    info = value.get("codexErrorInfo") or value.get("codex_error_info")
    if isinstance(info, dict):
        info = info.get("type") or info.get("code") or info.get("reason")
    reason = " ".join(str(info or "").split())
    if reason and reason.casefold() not in message.casefold():
        return f"{message} ({reason})" if message else reason
    return message or reason or None


class Generation:
    """One app-server connection, from connect until close or replacement."""

    def __init__(self, number: int):
        self.number = number
        self.thread_id: str | None = None
        self.ready = threading.Event()
        self.ended = threading.Event()


class _VerifyFailed(RuntimeError):
    pass


@dataclass
class _LiveShellBuffer:
    process_id: str
    item_id: str
    tail: bytes = b""
    tail_cut: bool = False
    tail_at: float | None = None
    aligned: bool = True


class CodexTooOld(RuntimeError):
    """This Codex lacks a call the host needs to open a thread. The load is refused for
    good: no retry, and no turn is sent in the call's place."""


class _TurnEnding(RuntimeError):
    """The steer's turn had its Stop answered unblocked: the text is not sent."""


@dataclass
class _Compaction:
    """A ``compact`` the host sent, until its Ready."""

    request: CommandRequest
    #: The terminals listed before the send, or None when the list could not be read.
    listed: list[str] | None
    sent_at: float
    #: The turn Codex ran the compaction as, once reported.
    turn_id: str | None = None


class CodexHarness(Harness):
    name = "codex"
    can = frozenset({"deliver", "only-if-idle", "steer", "stop-handler", "clear",
                     "compact", "agents", "shells", "stop-shells", "guards", "after-tool", "usage",
                     "reply-text",
                     "mcp-token", "environ", "keep"})
    mod_version = None
    #: Codex cuts a hook at the timeout turns writes into it and goes on without it.
    stop_ceiling_s = float(codex_hooks.CODEX_HOOK_LIMIT_S)

    @staticmethod
    def tool_points() -> dict[str, bool]:
        """Codex's `PreToolUse` and `PostToolUse` command hooks."""
        return {"pre": True, "after": True}

    def __init__(self, cwd, *, instructions: str | None = None, env=None,
                 window: bool = True, options=None, verify=None,
                 binary: str | None = None, ping=None, client_factory=None,
                 app_server_factory=None, window_factory=None,
                 verify_wait: float = VERIFY_WAIT, backoff_factory=None,
                 resume: str | None = None, guards: GuardRunner | None = None,
                 fork: str | None = None):
        if options is not None and not isinstance(options, Mapping):
            raise TypeError("options must be a mapping")
        if resume is not None and (not isinstance(resume, str) or not resume.strip()):
            raise ValueError("resume names a Codex thread id")
        if fork is not None and (not isinstance(fork, str) or not fork.strip()):
            raise ValueError("fork names a Codex thread id")
        if resume is not None and fork is not None:
            raise ValueError("a launch resumes a thread or forks one, not both")
        conflicts = OWNED_OPTIONS.intersection(options or ())
        if conflicts:
            names = ", ".join(sorted(conflicts))
            raise ValueError(f"Codex options name keys turns owns: {names}")
        self.cwd = str(Path(cwd).resolve())
        self.instructions = instructions
        self.options = dict(options or {})
        if verify is None and self.options.get("sandbox"):
            # The default check reads the very options each load sends.
            sent, where = self.options, self.cwd
            verify = lambda answer: verify_options(sent, answer, where)  # noqa: E731
        self.verify = verify
        self.verify_wait = verify_wait
        self.env = dict(os.environ)
        if env is not None:
            self.env.update({str(key): str(value) for key, value in env.items()})
        self.window_requested = window
        clear_file = self.env.pop(CODEX_WINDOW_CLEAR_FILE_ENV, None)
        self.window_clear_instructions: str | None = None
        if window and instructions and clear_file:
            try:
                self.window_clear_instructions = Path(clear_file).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                log.warning("the window clear instructions can't be read: %s", exc)
        #: The folder Codex writes this session's rollout under; None when nothing places
        #: the Codex home.
        self.cache_source = _sessions_root(self.env)
        #: The Codex program the app-server and the window run: found at `attach` by
        #: `codex.program` (`codex_appserver.program`) when None.
        self.binary = binary
        self.ping = ping
        self._client_factory = client_factory
        self._app_server_factory = app_server_factory
        self._window_factory = window_factory
        self._backoff_factory = backoff_factory or _backoff_delays
        #: The guard runner; made at `attach` with the endpoint's environment when None.
        self.guards = guards
        #: `guards.max_wait_ms` at the launch, once read: the `PreToolUse` ping waits this
        #: long (and a margin), so a later `ready` never raises a guard's bound past it.
        self._guard_wait_ms: int | None = None
        #: The `PreToolUse` matcher built at attach; None when the launch has no such hook.
        self.pre_matcher: str | None = None
        #: The thread's rollout, from the load answer; None until a load names one.
        self.record_path: str | None = None
        #: The main thread's last token reading, `(thread id, tokens)`.
        self._usage: tuple[str, int] | None = None
        #: The current main turn's prompts, `(turn id, prompts)`, for guards that want them.
        self._prompts: tuple[str | None, tuple[Prompt, ...]] = (None, ())
        #: The last rate-limits reading the host saw, `(payload, received_at, kind)`.
        self._limits: tuple[dict, float, str] | None = None
        #: The settle of the MCP servers the thread config names, at each ready and on
        #: `mcp.reload`.
        self.mcp = McpSettle(rendered(self.options), self._app_call,
                             lambda: self.session_id)

        self.pid = os.getpid()
        #: The thread: None until a fresh thread is started; a resume names it from
        #: the start, so the first load is a `thread/resume`.
        self.session_id: str | None = resume
        #: The thread a fork launch copies: the first load forks it with `thread/fork`,
        #: and the new thread's id then names the session, so every later load resumes
        #: it. None once forked, and for any other launch.
        self._fork: str | None = fork
        self.active_turn_id: str | None = None
        self.thread_active = False
        self.ws = None
        self.app_server = None
        self.hook_server: codex_hooks.HookServer | codex_hooks.IpcHookServer | None = None
        #: The hook address the commands, `HOST_ENV` and the hook server share: the
        #: socket's path, or the pipe's address on Windows. None before `attach`.
        self.hook_address: str | None = None
        self.window_session = None
        self.generation: Generation | None = None
        self.app_socket: Path | None = None
        self.trouble: str | None = None

        self._lock = threading.RLock()
        self._connect_lock = threading.Lock()
        self._stop = threading.Event()
        self._started = threading.Event()
        self._started_turn: str | None = None
        self._pending_delivery: str | None = None
        self._pending_answered = False   # the waiting delivery's turn/start has answered
        self._reported_turns: set[str] = set()
        self._settled_turns: set[str] = set()
        self._steering: set[str] = set()
        #: The main thread's last completed agent message, `(turn id, text)`.
        self._last_message: tuple[str | None, str | None] = (None, None)
        #: The last main turn a UserPromptSubmit named: a later prompt naming it joined it.
        self._prompted_turn: str | None = None
        #: The last main turn reported and the delivery whose ``turn/start`` opened it,
        #: `(turn id, delivery id)`, set under the same hold that frees the waiting slot;
        #: None when no delivery opened it.
        self._opened: tuple[str, str] | None = None
        #: The hand-ins a UserPromptSubmit has already been placed on: each is placed once.
        self._placed: set[str] = set()
        self._ending: str | None = None    # the turn whose Stop was answered unblocked
        self._steers_out = 0               # turn/steer requests sent and not yet answered
        self._steers_idle = threading.Condition(self._lock)
        self._pending_completions: list[dict] = []
        self._grace: tuple[str, threading.Timer] | None = None   # the status backstop
        self._foreign_threads: set[str | None] = set()
        self._generation_number = 0
        self._supervisor: threading.Thread | None = None
        self._accepted = threading.Event()
        self._unwritten = False      # a fresh thread's rollout is not written yet
        #: The thread has had no turn yet (see "Unturned threads" above).
        self._unturned = False
        #: The thread the host's last clear opened, whose `Ready(clear)` the host raised.
        self._cleared: str | None = None
        #: While a clear runs: the MCP startup notices that name a thread other than the
        #: session's, since the new thread's can come before its id is known. Else None.
        self._start_notices: list[dict] | None = None
        self._compacting: _Compaction | None = None
        #: The session's collab subagents by thread id, `(state, final, parent_id)`: the
        #: host's record of Codex's own notices, kept from the item stream and rebuilt from
        #: the thread's history at each resumed load.
        self._collab: dict[str, tuple[str, bool | None, str | None]] = {}
        #: Whether that record holds every subagent: False once a resumed load could not
        #: read the history, until one can.
        self._collab_whole = True
        #: Set for the thread's life once a spawn came as an item turns cannot read
        #: (``subAgentActivity``), live or in the history: the record is then never whole.
        self._unreadable_spawns = False
        #: Subagents spawned from a subagent's own thread, whose last live notice was not
        #: final when a resumed load rebuilt the record: the session's history does not
        #: hold them, so the record keeps them as they stood and is not whole until a live
        #: notice names each again.
        self._unconfirmed: set[str] = set()
        #: Running command buffers by process id, in start order, and the item-to-process
        #: join learned from starts or terminal lists.
        self._live_shells: dict[str, _LiveShellBuffer] = {}
        self._shell_items: dict[str, str] = {}
        self._dropped_shell_items: set[str] = set()
        self._shells_complete = True
        self._shells_session_id: str | None = None
        #: True after a reconnect whose terminal seed could not be read, until a
        #: whole terminal list reconciles the buffers the gap left unreconciled.
        self._shells_needs_reconcile = False
        #: The process ids whose buffers or joins predate that gap: the only ones
        #: that reconcile may drop, since a start seen since is the host's own.
        self._shells_in_doubt: set[str] = set()
        #: Whether each model takes sound, from the last load's `model/list`, and the
        #: thread's model as its load answer or a later notice named it. `sound` is in
        #: the instance's `can` while that model takes sound.
        self._hears: dict[str, bool] = {}
        self._model: str | None = None

    def attach(self, endpoint) -> None:
        super().attach(endpoint)
        self.app_socket = Path(protocol.endpoint_socket(endpoint.dir,
                                                        protocol.CODEX_APP_SOCK))
        over_ipc = codex_hooks.answers_over_ipc()
        # One address for the commands, `HOST_ENV` and the server: a pipe's on Windows.
        self.hook_address = (
            protocol.address(codex_hooks.hooks_name(endpoint.name)) if over_ipc
            else str(codex_hooks.hooks_socket(endpoint.dir)))
        ping = self.ping
        if ping is None:
            ping = [str(script("moxi-turns-ping"))]
        if self.guards is None:
            # Someone attends a host with a window; nobody watches one without.
            self.guards = GuardRunner(self.name, env=endpoint.env,
                                      settings=self._guard_settings,
                                      watched=self.window_requested)
        self.guards.reload()
        self.guards.record_facts()
        if self._guard_wait_ms is None:
            # turns' config did not read (or a runner was handed in): the default bound.
            self._guard_wait_ms = MAX_WAIT_MS
        # The table holds the loaded entries and the stand-ins, so a launch whose guards
        # or config didn't load still has a hook for what the guards that are on cover.
        pre_matcher = codex_hooks.matcher(
            p for e in self.guards.entries for p in e.calls)
        refuse = [e for e in self.guards.entries
                  if not self.guards.watched or not e.id.startswith(STAND_IN_PREFIX)]
        self.pre_matcher = pre_matcher
        flags, self.hook_keys = codex_hooks.session_flags(
            list(ping), self.hook_address, hold_wait_s=endpoint.stop_bound_s,
            listen_wait_s=endpoint.listen_wait_s, prompt_wait_s=endpoint.prompt_wait_s,
            pre_matcher=pre_matcher, guard_wait_s=self._guard_wait_ms / 1000,
            refuse=codex_hooks.refuse_table(refuse),
            after_tool=bool(endpoint.floors.rows), after_wait_s=endpoint.after_tool_wait_s,
        )

        from .codex_appserver import AppServer, listen_argv, native_program, program

        if self.binary is None:
            # A set codex.program that isn't there refuses the launch here.
            self.binary = program(self.env) or BINARY
        else:
            self.binary = native_program(self.binary)
        argv = listen_argv(self.app_socket, self.binary, flags)
        factory = self._app_server_factory or AppServer
        # Every hook Codex runs for this session reads the app-server's environment, so
        # the user-level guards hook finds this host's hook address there.
        app_env = {**self.env, codex_hooks.HOST_ENV: self.hook_address}
        app_env.pop(codex_hooks.IPC_HOST_ENV, None)
        self.app_server = factory(
            self.app_socket, env=app_env, cwd=self.cwd, argv=argv,
        )
        self.hook_server = (
            codex_hooks.IpcHookServer(self, codex_hooks.hooks_name(endpoint.name))
            if over_ipc else codex_hooks.HookServer(self, self.hook_address))

    def answers_for(self, session_id: str, tool: str) -> bool:
        """Whether this host's own `PreToolUse` hook judges a call: it holds `session_id`
        now (a load of it was accepted, after `hooks/list` listed every hook of the
        host's as trusted, and its connection hasn't ended) and the matcher it built at
        attach names `tool`."""
        with self._lock:
            generation = self.generation
            held = (generation is not None and generation.ready.is_set()
                    and not generation.ended.is_set()
                    and generation.thread_id == session_id == self.session_id)
        return held and codex_hooks.selects(self.pre_matcher, tool)

    def _guard_settings(self) -> tuple[list[str], int]:
        """`guards.run` and `guards.max_wait_ms` now, the wait held to the launch's value,
        since the ping's wait is fixed for the launch. Raises `ConfigError`."""
        from . import config as turns_config

        settings = turns_config.load(self.endpoint.env)
        wait = int(settings[MAX_WAIT_KEY])
        if self._guard_wait_ms is None:
            self._guard_wait_ms = wait
        return list(settings[ON_KEY]), min(wait, self._guard_wait_ms)

    def guards_ready(self) -> list[str]:
        """A `ready`: read the guards again. Returns the start-context lines for guards
        on the list that did not load, each said once."""
        if self.guards is None:
            return []
        self.guards.reload()
        self.guards.record_facts()
        return self.guards.take_notes()

    def prompt_seen(self, turn_id, text: str | None, origin: str | None = None) -> None:
        """A main-loop prompt: the current main turn's prompts, for guards that want
        them. A prompt in another turn starts the list again."""
        if not isinstance(text, str):
            return
        turn_id = turn_id if isinstance(turn_id, str) else None
        with self._lock:
            held, prompts = self._prompts
            if turn_id is None or turn_id != held:
                prompts = ()
            self._prompts = (turn_id, (*prompts, Prompt(origin, text)))

    def place_prompt(self, turn_id, text: str | None) -> tuple[str | None, str | None,
                                                                 bool]:
        """`(origin, delivery, opens)` for a main-loop UserPromptSubmit, and marks the
        hand-in it places the prompt on.

        The host's hand-ins still out are the delivery whose `turn/start` it has out, the
        delivery that opened the turn the prompt names, and each steer it is handing in;
        each stays out until a prompt is placed on it. A prompt whose text equals one's
        is that delivery's and carries no origin. One that equals none is typed in the
        window (`composer`) only when no hand-in is out: while one is, the prompt could be
        it with its text changed, so it carries no origin and no delivery, and is never
        `composer`. `opens` is whether the prompt opens its turn (false: it joins a turn
        an earlier prompt named; a hook with no turn id opens)."""
        turn_id = turn_id if isinstance(turn_id, str) and turn_id else None
        with self._lock:
            opens = turn_id is None or turn_id != self._prompted_turn
            if turn_id is not None:
                self._prompted_turn = turn_id
            opened = self._opened
            live = [self._pending_delivery, opened[1] if opened else None,
                    *sorted(self._steering)]
            self._placed &= set(live)
            if opened is not None and turn_id is not None and opened[0] != turn_id:
                live[1] = None    # it opened another turn: this prompt is not its text
            out = [i for i in dict.fromkeys(live) if i is not None and i not in self._placed]
        if not out:
            return codex_hooks.PROMPT_ORIGIN, None, opens
        endpoint = self.endpoint
        placed = next((i for i in out if endpoint.delivery_text(i) == text), None)
        if placed is not None:
            with self._lock:
                self._placed.add(placed)
        return None, placed, opens

    def context_tokens(self) -> int | None:
        """The main thread's context, in tokens, from its last token reading; None
        before the first, or when the reading is of an earlier thread."""
        with self._lock:
            usage, main = self._usage, self.session_id
        if usage is None or usage[0] != main:
            return None
        return usage[1]

    def _record_path(self, frame: dict) -> str | None:
        hooked = frame.get("transcript_path")
        hooked = hooked if isinstance(hooked, str) and hooked else None
        if frame.get("agent_id"):
            # A subagent writes its own rollout, which its hook names.
            return hooked
        return self.record_path or hooked

    def _call_cwd(self, frame: dict) -> str:
        """The directory a call runs in: the hook input's `cwd` when it is absolute,
        else the launch directory."""
        cwd = frame.get("cwd")
        return cwd if isinstance(cwd, str) and os.path.isabs(cwd) else self.cwd

    def pre_tool(self, frame: dict) -> dict:
        """A `PreToolUse` ping: match the call, run the judges, answer `deny`, or the
        lines for the model as `context`."""
        tool = frame.get("tool_name")
        if self.guards is None or not isinstance(tool, str) or not tool:
            return {}
        agent_id = _text(frame.get("agent_id"))
        given = frame.get("tool_input")
        given = dict(given) if isinstance(given, dict) else {}
        decision = decide(self.guards.entries, tool, agent_id, given)
        if decision.deny is not None:
            from . import run_limit

            if decision.deny == run_limit.NO_GUARD:
                run_limit.mark_refused(self.name, self.session_id, env=self.endpoint.env)
            return {"deny": decision.deny}
        if not decision.ask:
            return {}
        with self._lock:
            prompts = self._prompts[1]
        call = ToolCall(self.name, self.session_id, agent_id, tool,
                        _text(frame.get("tool_use_id")), given, self._call_cwd(frame),
                        self._record_path(frame), self.endpoint.env, prompts)
        answer = self.guards.ask(call, decision.ask)
        if answer.deny is not None:
            return {"deny": answer.deny}
        lines = [*answer.lines, *answer.broken]
        return {"context": "\n".join(lines)} if lines else {}

    def post_tool(self, frame: dict) -> dict:
        """A `PostToolUse` ping: ask the after-tool rows the floors let through and
        answer their text as `context`."""
        tool = frame.get("tool_name")
        if not isinstance(tool, str) or not tool:
            return {}
        agent_id = _text(frame.get("agent_id"))
        rows = None
        if agent_id is None:
            context = self.context_tokens()
            if context is not None:
                rows = [rid for rid, floor in self.endpoint.floors.values().items()
                        if context >= floor]
        text = self.endpoint.after_tool(
            tool, tool_use_id=_text(frame.get("tool_use_id")), agent_id=agent_id,
            point="after", rows=rows, record_path=self._record_path(frame))
        return {"context": text} if text else {}

    def start(self) -> None:
        self.hook_server.start()
        try:
            self._connect()
        except codex_hooks.HooksUntrusted:
            self.close()
            raise
        except CodexTooOld as exc:
            self._load_failed(exc)
            self.close()
            raise
        except Exception as exc:  # the first failed load follows the retry road
            self._load_failed(exc)
        self._supervisor = threading.Thread(
            target=self._supervise, daemon=True, name="turns-codex-supervisor",
        )
        self._supervisor.start()
        if self.window_requested:
            from .codex_window import WindowSession

            factory = self._window_factory or WindowSession
            self.window_session = factory(
                self, binary=self.binary, cwd=self.cwd, env=self.env,
            ).start()
            while not self._accepted.wait(0.05):
                if self.endpoint.is_gone:
                    raise RuntimeError(self.trouble or "the Codex thread did not load")

    def loading(self) -> bool:
        ws = self.ws
        return ws is None or not ws.connected or self._unwritten

    def _set_trouble(self, reason: str | None, *, release: bool = True) -> None:
        self.trouble = reason
        if hasattr(self, "endpoint"):
            self.endpoint.load_changed(release=release)

    @staticmethod
    def _failure_reason(exc: BaseException) -> str:
        text = str(exc).strip()
        return text or type(exc).__name__

    def _load_failed(self, exc: BaseException) -> None:
        reason = self._failure_reason(exc)
        self._set_trouble(reason)
        log.warning("Codex app-server load failed: %s", reason)

    def _verify_answer(self, answer: dict) -> str | None:
        if self.verify is None:
            return None
        done = threading.Event()
        outcome: list = []

        def call_verify():
            try:
                outcome.append((True, self.verify(answer)))
            except BaseException as exc:  # caller code is contained as a failed load
                outcome.append((False, exc, exc.__traceback__))
            finally:
                done.set()

        threading.Thread(target=call_verify, daemon=True,
                         name="turns-codex-verify").start()
        if not done.wait(self.verify_wait):
            raise _VerifyFailed(
                f"Codex load verification did not finish within {self.verify_wait:g} s"
            )
        if not outcome[0][0]:
            exc, tb = outcome[0][1], outcome[0][2]
            log.error("Codex load verification raised", exc_info=(type(exc), exc, tb))
            raise _VerifyFailed(f"Codex load verification raised: {exc}") from exc
        reason = outcome[0][1]
        if reason is None or reason == "":
            return None
        if not isinstance(reason, str):
            # verify is typed str | None; any other answer fails closed.
            raise _VerifyFailed(
                f"Codex load verification returned {type(reason).__name__}, not a reason"
            )
        return reason

    def _connect(self) -> None:
        try:
            from .codex_ws import AppServerClient, AppServerOffline
        except ModuleNotFoundError as exc:
            if exc.name != "websockets":
                raise
            raise RuntimeError(
                "the Codex host needs websockets; run "
                "`moxi install turns --with codex`"
            ) from None

        with self._connect_lock:
            ws = None
            generation = None
            spawned = False
            published = False
            if self._stop.is_set():
                raise AppServerOffline("the Codex host is stopping")
            try:
                old_ws = self.ws
                old_generation = self.generation
                with self._lock:
                    self.ws = None
                if old_generation is not None:
                    old_generation.ended.set()
                if old_ws is not None:
                    old_ws.close()
                if not self.app_server.alive:
                    self._settle_dead_turn()
                    if self._stop.is_set():
                        raise AppServerOffline("the Codex host is stopping")
                    self.app_server.start()
                    spawned = True
                    if not self.app_server.wait_for_socket():
                        raise AppServerOffline(
                            f"the app-server did not open {self.app_socket} "
                            f"(exit {self.app_server.returncode})"
                        )
                self._generation_number += 1
                generation = Generation(self._generation_number)
                holder: dict = {}
                pending_notifications: list[tuple] = []

                def on_notification(method, params, rid=None):
                    if not published:
                        pending_notifications.append((method, params, rid))
                    else:
                        self._on_notification(method, params, rid)

                def on_close():
                    generation.ended.set()
                    with self._lock:
                        if self.ws is holder.get("ws"):
                            self.ws = None
                    if published:
                        self.endpoint.load_changed()

                factory = self._client_factory or (
                    lambda **kwargs: AppServerClient(self.app_socket, **kwargs)
                )
                ws = factory(on_notification=on_notification, on_close=on_close)
                holder["ws"] = ws
                ws.connect()
                ws.initialize()
                problem = codex_hooks.trust_problem(
                    ws.call("hooks/list", {"cwds": [self.cwd]}), self.hook_keys
                )
                if problem:
                    raise codex_hooks.HooksUntrusted(problem)

                starting = self.session_id is None
                if starting and self._fork is not None:
                    # A fork's thread has the copied history, so it is loaded as a
                    # resumed one. Its id names the session at once: a load that fails
                    # after this resumes it, and the parent is never forked twice.
                    result = ws.call("thread/fork", proto.fork_params(
                        self._fork, self.cwd, self.instructions, self.options,
                    ))
                    thread_id = (result.get("thread") or {}).get("id")
                    if not thread_id:
                        raise AppServerOffline("thread/fork returned no thread id")
                    with self._lock:
                        self.session_id, self._fork = thread_id, None
                    starting = False
                elif starting:
                    result = ws.call("thread/start", proto.start_thread_params(
                        self.cwd, self.instructions, self.options,
                    ))
                    thread_id = (result.get("thread") or {}).get("id")
                    if not thread_id:
                        raise AppServerOffline("thread/start returned no thread id")
                else:
                    thread_id = self.session_id
                    result = ws.call("thread/resume", proto.resume_params(
                        thread_id, self.instructions, self.options,
                    ))
                self._shell_session(thread_id)
                hears = self._read_models(ws)
                warning = self._verify_answer(result)
                if warning and not starting:
                    raise _VerifyFailed(warning)
                if warning:
                    log.warning("thread/start reports different settings: %s", warning)

                thread = result.get("thread") or {}
                path = thread.get("path")
                # A fresh thread has spawned nothing yet; a resumed one may have, before
                # this connection or this host saw its items.
                collab, whole, unreadable = ({}, True, False) if starting \
                    else self._read_collab(ws, thread_id)
                if not starting:
                    try:
                        terminals = self._terminal_entries(ws, thread_id)
                        self._reconcile_terminal_entries(terminals)
                    except Exception as exc:  # noqa: BLE001 - a later read can retry
                        self._mark_shell_buffers_cut()
                        log.warning("the running terminals could not seed live tails: %s",
                                    exc)
                active = False if starting else proto.thread_is_active(thread)
                turn_id = None
                unturned = False
                if not starting:
                    # The newest turn is enough to tell whether there was one; an active
                    # thread is listed whole, to find the turn it runs.
                    turns = ws.call("thread/turns/list", {"threadId": thread_id}
                                    if active else {"threadId": thread_id, "limit": 1})
                    unturned = proto.no_turns(turns)
                    if active:
                        turn_id = proto.active_turn_id(turns)
                if self._stop.is_set():
                    raise AppServerOffline("the Codex host is stopping")

                with self._lock:
                    old_turn = self.active_turn_id
                    self.ws = ws
                    self.generation = generation
                    self.session_id = thread_id
                    if isinstance(path, str) and path:
                        self.record_path = path
                    self.thread_active = active
                    self.active_turn_id = turn_id
                    if not starting:
                        self._carry_nested(collab)
                    self._collab, self._collab_whole = collab, whole
                    # Sticky: a history that no longer shows the item does not clear it.
                    self._unreadable_spawns = self._unreadable_spawns or unreadable
                    if active:
                        # The load shows Codex running: a status backstop timer set
                        # before the reconnect no longer speaks for it.
                        self._cancel_grace()
                    generation.thread_id = thread_id
                    self._hears = hears
                    self._follow_model(proto.load_model(result))
                    published = True
                    self._unwritten = starting
                    self._unturned = unturned
                self.endpoint.identify(thread_id)
                self._set_trouble(warning, release=False)
                for notification in pending_notifications:
                    self._on_notification(*notification)
                if starting:
                    # Every fresh thread gets the item, window or not: until something
                    # enters its history it has no rollout, and `thread/resume` refuses
                    # it. The inject belongs to the load: a refusal fails it, and a
                    # windowed launch waits until it is accepted.
                    self._inject_ready_item(ws, thread_id)
                    with self._lock:
                        self._unturned = True
                generation.ready.set()
                self._unwritten = False
                # Only an accepted load raises Ready, so it follows the inject: a refused
                # inject fails the load and raises none. A thread with no turn yet is a
                # start, however it was loaded.
                self.endpoint.identify(
                    thread_id, ready="startup" if starting or unturned else "resume")
                self._accepted.set()
                self._on_loaded(ws)
                if old_turn and old_turn != turn_id:
                    if turn_id:
                        # The load shows another running turn. Reporting it ends the old
                        # one as `error` in the endpoint, with no idle moment between in
                        # which a delivery held at the gate would start a new turn.
                        with self._lock:
                            self._settled_turns.add(old_turn)
                    else:
                        self.settle_turn(old_turn, "error")
                if turn_id and turn_id not in self._reported_turns:
                    # A list naming an in-progress turn the host has not reported: it
                    # ties a delivery whose turn/start Codex answered and whose
                    # turn/started was lost with the connection.
                    self._report_started(turn_id, None, claim=True, answered_only=True)
                self.endpoint.load_changed()
            except BaseException as exc:
                if self._unwritten:
                    # A refused inject leaves a thread with no rollout, which
                    # `thread/resume` refuses for good. Forget it, so the retry starts a
                    # new thread, as after any failed start; its accepted load
                    # names the new id to the endpoint and in its Ready.
                    with self._lock:
                        if self.session_id == thread_id:
                            self.session_id = None
                self._unwritten = False
                if generation is not None:
                    generation.ended.set()
                if ws is not None:
                    # A failed load closes its connection, published or not:
                    # a refused inject fails the load after publication.
                    with self._lock:
                        if self.ws is ws:
                            self.ws = None
                    ws.close()
                if isinstance(exc, _VerifyFailed):
                    self.app_server.stop()
                    self._settle_dead_turn()
                if self._stop.is_set() and spawned:
                    self.app_server.stop()
                raise

    def _read_models(self, ws) -> dict[str, bool]:
        """Whether each model takes sound, from `model/list`. A Codex that has no
        `model/list`, or answers it in a shape turns can't read, takes no sound and
        loads as before."""
        hears: dict[str, bool] = {}
        cursor = None
        try:
            for _ in range(MODEL_LIST_PAGES):
                page, cursor = proto.model_page(
                    ws.call("model/list", proto.models_params(cursor)))
                hears.update(page)
                if cursor is None:
                    break
        except proto.AppServerOffline:
            raise
        except Exception as exc:  # noqa: BLE001 - no list is a Codex that takes no sound
            log.info("the Codex models could not be listed; the session takes no "
                     "sound: %s", exc)
            return {}
        return hears

    def _follow_model(self, model: str | None) -> None:
        """Under the lock: the thread's model is `model` from here (None: unknown), and
        `sound` is offered while it takes sound."""
        self._model = model
        hears = bool(model) and self._hears.get(model, False)
        self.can = type(self).can | {"sound"} if hears else type(self).can

    def _sound_refusal(self, sound: str) -> str | None:
        """Why a delivery's sound file can't go in now: `no-sound` when the thread's model
        takes none, `sound-gone` when the file no longer passes its check."""
        if "sound" not in self.can:
            return "no-sound"
        try:
            check_sound(sound)
        except ValueError:
            return "sound-gone"
        return None

    def _inject_ready_item(self, ws, thread_id: str) -> None:
        """Write a fresh thread's rollout with `READY_ITEM`. A Codex without the call
        raises `CodexTooOld`: no turn is sent in its place."""
        try:
            ws.call("thread/inject_items", proto.inject_params(thread_id, READY_ITEM))
        except proto.CodexError as exc:
            if proto.method_missing(exc):
                raise CodexTooOld(INJECT_MISSING) from exc
            raise

    def _supervise(self) -> None:
        delays = self._backoff_factory()
        wait_before_attempt = self.trouble is not None
        while not self._stop.is_set():
            ws = self.ws
            if self.app_server.alive and ws is not None and ws.connected:
                self._stop.wait(RECONNECT_WAIT)
                continue
            if wait_before_attempt and self._stop.wait(next(delays)):
                return
            try:
                self._connect()
                delays = self._backoff_factory()
                wait_before_attempt = False
            except (codex_hooks.HooksUntrusted, CodexTooOld) as exc:
                # Neither mends on a retry.
                self._load_failed(exc)
                self.endpoint.on_gone(self.trouble)
                return
            except Exception as exc:  # retry until the host itself is stopped
                self._load_failed(exc)
                wait_before_attempt = True

    def _settle_dead_turn(self) -> None:
        if not self.app_server.alive and self.active_turn_id:
            self.settle_turn(self.active_turn_id, "error")

    def live(self) -> Live:
        """The count derived from `agents()`'s list, read the same way. A terminal list
        that fails leaves the count unknown, never 0; the subagents alone stay known for a
        command with `stop_shells`, which leaves the terminals out."""
        subagents, whole, shells = self._read_agents()
        busy = sum(1 for a in subagents if a.busy) if whole else None
        if busy is None or shells is None:
            return Live(None, draft=False, without_shells=busy)
        return Live(busy + len(shells), draft=False, shells=len(shells))

    def shells(self) -> dict:
        """The running commands' buffered output on this thread, from memory only."""
        with self._lock:
            entries = []
            for buffer in self._live_shells.values():
                if buffer.tail_at is None:
                    tail = None
                else:
                    visible = buffer.tail if buffer.aligned else b""
                    tail = visible.decode("utf-8", errors="replace")
                entries.append({"id": buffer.process_id, "tail": tail,
                                "tail_cut": buffer.tail_cut,
                                "tail_at": buffer.tail_at})
            complete = self._shells_complete
        return {"entries": entries, "complete": complete, "at": time.time()}

    def agents(self) -> Agents:
        """The collab subagents as the host recorded Codex's notices, and the background
        terminals as `shell`, read from Codex now. Not complete while the app-server is not
        connected, when a resumed load could not read the history, or when the terminals
        could not be listed; and never again once the thread spawned a subagent as a
        ``subAgentActivity`` item (seen live or in the history), whose state turns cannot
        read. The entries it can read still list."""
        subagents, whole, shells = self._read_agents()
        return Agents(tuple(subagents) + tuple(shells or ()),
                      whole and shells is not None, time.time())

    def _read_agents(self) -> tuple[list[Agent], bool, list[Agent] | None]:
        """The subagents, whether they are all of them, and the terminals (None: they
        could not be listed)."""
        with self._lock:
            ws, thread_id = self.ws, self.session_id
            whole = (self._collab_whole and not self._unreadable_spawns
                     and not self._unconfirmed
                     and ws is not None and bool(thread_id))
            subagents = [Agent(agent_id, "subagent", state, final, None, parent)
                         for agent_id, (state, final, parent) in self._collab.items()]
        try:
            shells = [Agent(pid, "shell", "running", final=False)
                      for pid in self._terminals(ws, thread_id)]
        except Exception as exc:  # noqa: BLE001 - an unread list is unknown, never empty
            log.info("the background terminals could not be listed: %s", exc)
            shells = None
        return subagents, whole, shells

    def _read_collab(self, ws, thread_id: str
                     ) -> tuple[dict[str, tuple[str, bool | None, str | None]], bool, bool]:
        """The collab record rebuilt from the thread's history (`thread/read`), True, and
        whether the history holds a spawn turns cannot read; on any failure the record as
        it stands, False, and False (the flag already set stays set)."""
        try:
            items = proto.thread_items(ws.call("thread/read", proto.read_params(thread_id)))
        except Exception as exc:  # noqa: BLE001 - the record is then not whole
            log.warning("the thread's history could not be read (%s); its subagent list "
                        "is not complete", exc)
            with self._lock:
                return dict(self._collab), False, False
        record: dict[str, tuple[str, bool | None, str | None]] = {}
        unreadable = False
        for item in items:
            _apply_collab(record, item, thread_id)
            unreadable = unreadable or _unreadable_spawn(item)
        if unreadable:
            log.warning("the thread's history holds a subAgentActivity spawn; its subagent "
                        "list is not complete for the thread's life")
        return record, True, unreadable

    def _carry_nested(self, collab: dict) -> None:
        """Keep in a rebuilt record the subagents the host tracked from a subagent's own
        thread. The rebuild reads only the session's thread, which never names them; one
        whose last notice was not final may still run, so it stays unconfirmed. Called
        under the lock."""
        carried = {agent_id: entry for agent_id, entry in self._collab.items()
                   if entry[2] is not None and agent_id not in collab}
        collab.update(carried)
        self._unconfirmed = {agent_id for agent_id, entry in carried.items()
                             if entry[1] is not True}

    def _note_message(self, params: dict) -> None:
        """A completed agent message of the session's own thread: the latest is its
        turn's answer so far, which a delivery the turn took ends with."""
        item = params.get("item")
        if not isinstance(item, dict) or item.get("type") != proto.AGENT_MESSAGE_ITEM:
            return
        text, turn_id = item.get("text"), params.get("turnId")
        if not isinstance(text, str) or not isinstance(turn_id, str):
            return
        with self._lock:
            thread = params.get("threadId")
            if isinstance(thread, str) and thread != self.session_id:
                return
            self._last_message = (turn_id, text)

    def _track_collab(self, params: dict) -> None:
        """An item's start or end: a collab tool call's notices update the record. Items
        of the session's thread count, and those of a subagent's own thread (its spawns)."""
        item = params.get("item")
        if not isinstance(item, dict) or item.get("type") not in (
                proto.COLLAB_ITEM, proto.SUBAGENT_ACTIVITY_ITEM):
            return
        thread = params.get("threadId")
        with self._lock:
            main = self.session_id
            if isinstance(thread, str) and thread != main and thread not in self._collab:
                return
            if _unreadable_spawn(item):
                if not self._unreadable_spawns:
                    log.warning("a subagent spawned as a subAgentActivity item; the "
                                "subagent list is not complete for the thread's life")
                self._unreadable_spawns = True
                return
            _apply_collab(self._collab, item, main)
            self._unconfirmed.difference_update(
                agent_id for agent_id, status, _ in proto.collab_notices(item)
                if status is not None)

    def submit(self, delivery: Delivery) -> None:
        threading.Thread(
            target=self._submit, args=(delivery,), daemon=True,
            name="turns-codex-submit",
        ).start()

    def _submit(self, delivery: Delivery) -> None:
        reason = self.endpoint.entering(delivery.id)
        if reason is None and (delivery.refuse_agents or delivery.refuse_draft):
            live = self.live()
            if delivery.refuse_agents and live.busy():   # an unknown count is busy
                reason = "busy-agents"
            elif delivery.refuse_draft and (live.draft or self.window_requested):
                # What is typed in a Codex window can't be read, so it may be a draft.
                reason = "draft"
        if reason is None and delivery.sound is not None:
            # Judged by the model at this moment: it can have changed while the
            # delivery waited for the running turn.
            reason = self._sound_refusal(delivery.sound)
        if reason is not None:
            self.endpoint.on_refused(delivery.id, reason)
            return
        try:
            turn_id = self._start_turn(delivery.text, delivery.id, delivery.sound)
        except proto.NoReply as exc:
            # The request went out and Codex may have taken it: not a refusal.
            if not self._drop_pending(delivery.id):
                # A turn/started claimed it before the answer was lost: Codex named the
                # turn that took the text, so the delivery stays on it.
                log.warning("Codex did not answer delivery %s: %s; its turn/started "
                            "already tied it", delivery.id, exc)
                return
            log.warning("Codex did not answer delivery %s: %s; it reads lost",
                        delivery.id, exc)
            self.endpoint.lost(delivery.id, _no_reply(exc))
            return
        except Exception as exc:
            # Never sent, or Codex answered it with an error.
            self._drop_pending(delivery.id)
            log.warning("Codex refused delivery %s: %s", delivery.id, exc)
            self.endpoint.on_refused(delivery.id, "unsupported")
            return
        if turn_id is None:
            log.warning("Codex took delivery %s's turn/start but named no turn the host "
                        "could tie it to; it reads lost", delivery.id)
            self.endpoint.lost(delivery.id, UNTIED)

    def _drop_pending(self, delivery_id: str) -> bool:
        """Free the waiting slot if `delivery_id` still holds it. False when a reported
        turn has already claimed the delivery."""
        with self._lock:
            if self._pending_delivery == delivery_id:
                self._pending_delivery = None
                return True
            return False

    def steering(self, delivery_id: str) -> None:
        """A steer is being recorded, under the endpoint's lock: from here a
        ``turn/completed`` waits for it. No harness call, and the host never calls the
        endpoint while it holds its own lock, so the two locks cannot deadlock."""
        with self._lock:
            self._steering.add(delivery_id)

    def append(self, delivery: Delivery) -> None:
        """On the endpoint's worker: ``turn/steer`` the text into the running turn and
        report what Codex said. Blocks the worker until Codex answers, at most the
        app-server client's request bound."""
        with self._lock:
            self._steering.add(delivery.id)
        try:
            self._inject(delivery.text)
        except (proto.NoActiveTurn, _TurnEnding):
            # Codex has no turn to steer, or its turn is ending: the text never went out.
            self.endpoint.on_refused(delivery.id, "idle")
        except proto.NoReply as exc:
            log.warning("Codex did not answer steer %s: %s; it reads lost",
                        delivery.id, exc)
            self.endpoint.lost(delivery.id, _no_reply(exc))
        except Exception as exc:
            log.warning("Codex could not steer delivery %s: %s", delivery.id, exc)
            self.endpoint.on_refused(delivery.id, "unsupported")
        else:
            self.endpoint.on_steered(delivery.id)
        finally:
            self._release(delivery.id)

    def on_expired(self, delivery_id: str) -> None:
        """The endpoint settled a steer without the host's word (its bound), or its worker
        skipped one that had settled: stop holding ``turn/completed`` for it."""
        self._release(delivery_id)

    def _release(self, delivery_id: str) -> None:
        """Drop a steer from ``_steering``; once none is left, report the completions held
        for it."""
        with self._lock:
            self._steering.discard(delivery_id)
            pending = self._pending_completions if not self._steering else []
            if pending:
                self._pending_completions = []
        for params in pending:
            self._turn_completed(params)

    def command(self, request: CommandRequest) -> None:
        """On the endpoint's worker: ``compact`` through ``thread/compact/start``, or
        ``clear`` through ``thread/start``. Blocks the worker until Codex answers the send
        (a clear, until the host has moved), so a hand-off recorded after the command goes
        out after it. ``exit`` is not offered."""
        if request.name not in ("clear", "compact"):
            self.endpoint.command_settled(request.id, Failed("unsupported"))
            return
        with self._lock:
            thread_id, ws = self.session_id, self.ws
        if ws is None or not thread_id or self.loading():
            self.endpoint.command_settled(request.id, Refused("loading"))
            return
        listed = None
        if request.stop_shells:
            # Nothing is stopped yet. A Codex without the list call turns the stop down;
            # a list that fails otherwise is reported once the command has run.
            try:
                listed = self._terminals(ws, thread_id)
            except Exception as exc:  # noqa: BLE001 - every failure is reported
                if proto.method_missing(exc):
                    log.warning("Codex has no background terminal list (%s); /%s "
                                "with stop_shells refuses unsupported", exc, request.name)
                    self.endpoint.command_settled(request.id, Refused("unsupported"))
                    return
                log.warning("the background terminals could not be listed before "
                            "/%s (%s); none will be stopped", request.name, exc)
        # The re-check, just before the send: the ledger, the turn Codex runs, and the
        # live facts (a stop_shells command leaves the terminals out).
        if self.endpoint.command_entering(request.id) is not None:
            return
        if request.name == "clear" and self.window_requested:
            # The window can't be read, so it may hold a draft, and it would stay on the
            # old thread.
            self.endpoint.command_settled(request.id, Refused("draft"))
            return
        with self._lock:
            running = self.active_turn_id is not None
        if running:
            self.endpoint.command_settled(request.id, Refused("busy-turn"))
            return
        if self.live().busy(include_shells=not request.stop_shells):
            self.endpoint.command_settled(request.id, Refused("busy-agents"))
            return
        if request.name == "clear":
            self._clear(request, ws, thread_id, listed)
            return
        compaction = _Compaction(request, listed, time.monotonic())
        with self._lock:
            self._compacting = compaction
        try:
            ws.call("thread/compact/start", proto.compact_params(thread_id))
        except proto.NoReply as exc:
            # The request went out and Codex may be compacting: its Ready settles the
            # command, or the core's bound does.
            log.warning("Codex did not answer /compact %s: %s", request.id, exc)
        except Exception as exc:  # noqa: BLE001 - the command settles on every road
            with self._lock:
                if self._compacting is compaction:
                    self._compacting = None
            if proto.method_missing(exc):
                result = Refused("unsupported")
            elif isinstance(exc, proto.CodexError):
                result = Failed(f"Codex refused the compaction: {exc}")
            elif isinstance(exc, proto.AppServerOffline):
                result = Refused("loading")     # never sent
            else:
                result = Failed(f"the compaction could not be sent: "
                                f"{self._failure_reason(exc)}")
            log.warning("/compact %s did not run: %s", request.id, exc)
            self.endpoint.command_settled(request.id, result)

    def _clear(self, request: CommandRequest, ws, old: str,
               listed: list[str] | None) -> None:
        """Open a new thread and move the session to it, once Codex has taken its first
        item. Any failure before the move settles the command and leaves the session on
        `old`; neither thread is then sent anything more."""
        with self._lock:
            generation = self.generation
            self._start_notices = []
        try:
            new, path, model = self._open_cleared(ws)
            with self._lock:
                if (self.ws is not ws or self.generation is not generation
                        or generation is None or generation.ended.is_set()):
                    raise proto.NoReply("the app-server connection ended during the clear")
                if self.active_turn_id is not None:
                    result = Refused("busy-turn")     # a turn began on the old thread
                else:
                    result = None
                    self._move(generation, new, path)
                    self._follow_model(model)
                    notices, self._start_notices = self._start_notices, None
        except Exception as exc:  # noqa: BLE001 - the command settles on every road
            if isinstance(exc, proto.AppServerOffline) and not isinstance(exc, proto.NoReply):
                result = Refused("loading")     # never sent
            else:
                result = Failed(f"the new thread could not be opened: "
                                f"{self._failure_reason(exc)}")
        if result is not None:
            with self._lock:
                self._start_notices = None
            log.warning("/clear %s did not run: %s; the session stays on thread %s",
                        request.id, result.reason, old)
            self.endpoint.command_settled(request.id, result)
            return
        for params in notices:
            if params.get("threadId") == new:
                self.mcp.on_notified(params)
        self.endpoint.identify(new, ready="clear")
        self._set_trouble(None, release=False)
        # `ready()` would join a settle still running for the old thread; `reload()`
        # queues one behind it, and waits, so it has a thread of its own.
        threading.Thread(target=self.mcp.reload, daemon=True,
                         name="turns-codex-clear-mcp").start()
        threading.Thread(target=self._leave_thread, args=(request, ws, old, new, listed),
                         daemon=True, name="turns-codex-leave-thread").start()

    def _open_cleared(self, ws) -> tuple[str, str | None, str | None]:
        """A new thread with its opening item taken: its id, its rollout's path and the
        model its answer names."""
        answer = ws.call("thread/start", proto.start_thread_params(
            self.cwd, self.instructions, self.options, source=proto.SOURCE_CLEAR))
        thread = answer.get("thread") or {}
        thread_id = thread.get("id")
        if not thread_id:
            raise RuntimeError("thread/start returned no thread id")
        problem = self._verify_answer(answer)
        if problem:
            raise _VerifyFailed(problem)
        try:
            self._inject_ready_item(ws, thread_id)
        except proto.NoReply:
            raise
        except proto.AppServerOffline as exc:
            # The thread was opened, so this is no clear that was never sent.
            raise proto.NoReply(str(exc)) from exc
        return thread_id, _text(thread.get("path")), proto.load_model(answer)

    def _move(self, generation: Generation, thread_id: str, path: str | None) -> None:
        """Under the lock: the session is on `thread_id` from here, a thread with no turn
        yet and nothing of the old one's."""
        self.session_id = generation.thread_id = self._cleared = thread_id
        self.record_path = path
        self._unturned = True
        self.thread_active = False
        self._cancel_grace()
        self._shell_session(thread_id)
        self._collab, self._collab_whole = {}, True
        self._unreadable_spawns = False
        self._unconfirmed = set()
        self._usage = None
        self._prompts = (None, ())
        self._prompted_turn = self._opened = None
        self._placed.clear()
        self._last_message = (None, None)

    def _leave_thread(self, request: CommandRequest, ws, old: str, new: str,
                      listed: list[str] | None) -> None:
        """After a clear's move: stop the old thread's terminals when asked, drop its
        notices, and report the command ran."""
        deadline = time.monotonic() + SHELL_STOP_S
        shells = None
        if not self.endpoint.command_took_effect(request.id):
            log.info("/clear %s settled before its move; no terminal is stopped",
                     request.id)
        elif request.stop_shells:
            shells = self._try_stop_terminals(listed, deadline, old)
        try:
            ws.call("thread/unsubscribe", proto.unsubscribe_params(old),
                    timeout=UNSUBSCRIBE_WAIT)
        except Exception as exc:  # noqa: BLE001 - its notices are passed over anyway
            log.info("the old thread %s could not be unsubscribed: %s", old, exc)
        self.endpoint.command_ran(request.id, new_session_id=new, shells=shells)

    def on_compacted(self) -> None:
        """A Ready with source ``compact`` was raised (the core settles a plain
        compaction there). The compaction the host sent has taken effect: with
        ``stop_shells`` the stop begins, on a thread of its own, so the hook that raised
        the Ready is answered at once."""
        with self._lock:
            compaction, self._compacting = self._compacting, None
        if compaction is None or not compaction.request.stop_shells:
            return
        threading.Thread(target=self._stop_shells, args=(compaction,), daemon=True,
                         name="turns-codex-stop-shells").start()

    def _stop_shells(self, compaction: _Compaction) -> None:
        request = compaction.request
        deadline = time.monotonic() + SHELL_STOP_S
        if not self.endpoint.command_took_effect(request.id):
            log.info("/compact %s settled before its Ready; no terminal is stopped",
                     request.id)
            return
        with self._lock:
            thread_id = self.session_id
        self.endpoint.command_ran(request.id, shells=self._try_stop_terminals(
            compaction.listed, deadline, thread_id))

    def _try_stop_terminals(self, listed: list[str] | None, deadline: float,
                            thread_id: str | None) -> Shells | None:
        """`_stop_terminals`, with None for a stop that failed: it is then reported as one
        turns cannot vouch for."""
        try:
            return self._stop_terminals(listed, deadline, thread_id)
        except Exception:  # noqa: BLE001
            log.exception("stopping the background terminals failed")
            return None

    def _terminal_entries(self, ws, thread_id: str | None,
                          deadline: float | None = None) -> list[tuple[str, str | None]]:
        """The whole background terminal list as process and item ids. Raises on any
        failure: a partial or unreadable list is never read as complete."""
        if ws is None or not thread_id:
            raise proto.AppServerOffline("the Codex app-server is not connected")
        read_deadline = time.monotonic() + TERMINALS_WAIT
        if deadline is not None:
            read_deadline = min(read_deadline, deadline)
        entries = []
        cursor = None
        seen = set()
        while True:
            timeout = read_deadline - time.monotonic()
            if timeout <= 0:
                raise proto.NoReply("no time was left to list the background terminals")
            result = ws.call("thread/backgroundTerminals/list",
                             proto.terminals_params(thread_id, cursor), timeout=timeout)
            page = proto.terminal_entries(result)
            _ids, cursor = proto.terminal_page(result)
            entries.extend(page)
            if cursor is None:
                with self._lock:
                    kept = thread_id == self._shells_session_id
                    needs_reconcile = self._shells_needs_reconcile
                if not kept:
                    return entries      # another thread's: the records are not its own
                if needs_reconcile:
                    self._reconcile_terminal_entries(entries, clear_kept=False)
                else:
                    self._remember_terminal_entries(entries)
                return entries
            if cursor in seen:
                raise ValueError("the background terminal list repeated its next cursor")
            seen.add(cursor)

    def _terminals(self, ws, thread_id: str | None,
                   deadline: float | None = None) -> list[str]:
        """The whole background terminal list's process ids."""
        return [process_id for process_id, _item_id
                in self._terminal_entries(ws, thread_id, deadline)]

    def _shell_session(self, thread_id: str) -> None:
        """Keep buffers across a reconnect of one thread, and clear them for another."""
        with self._lock:
            if self._shells_session_id == thread_id:
                return
            self._live_shells.clear()
            self._shell_items.clear()
            self._dropped_shell_items.clear()
            self._shells_complete = True
            self._shells_needs_reconcile = False
            self._shells_in_doubt.clear()
            self._shells_session_id = thread_id

    def _remember_terminal_entries(
            self, entries: list[tuple[str, str | None]]) -> None:
        with self._lock:
            for process_id, item_id in entries:
                if item_id:
                    self._shell_items[item_id] = process_id

    def _mark_shell_buffers_cut(self) -> None:
        """Mark every live buffer cut at a connection gap whose terminals are
        unknown, and leave the buffers for the next whole terminal list to
        reconcile."""
        with self._lock:
            for buffer in self._live_shells.values():
                buffer.tail = b""
                buffer.tail_cut = True
                buffer.tail_at = None
                buffer.aligned = False
            self._shells_in_doubt |= set(self._live_shells)
            self._shells_in_doubt |= set(self._shell_items.values())
            self._shells_needs_reconcile = True

    def _reconcile_terminal_entries(
            self, entries: list[tuple[str, str | None]], *,
            clear_kept: bool = True) -> None:
        """Re-seed live terminal joins and buffers after a connection gap. A
        kept buffer restarts at the next whole line after the gap, unless its
        tail already restarts there and only its membership is in doubt. Then
        only a buffer or join from before the gap is dropped when the list
        leaves it out: one started since may be newer than the list."""
        with self._lock:
            listed = {process_id: item_id for process_id, item_id in entries}
            old_items = dict(self._shell_items)
            in_doubt = None if clear_kept else self._shells_in_doubt

            def doubted(process_id: str) -> bool:
                return in_doubt is None or process_id in in_doubt

            for process_id in list(self._live_shells):
                buffer = self._live_shells[process_id]
                if process_id not in listed:
                    if not doubted(process_id):
                        continue
                    self._live_shells.pop(process_id)
                    continue
                item_id = listed[process_id]
                if item_id:
                    buffer.item_id = item_id
                if clear_kept:
                    buffer.tail = b""
                    buffer.tail_cut = True
                    buffer.tail_at = None
                    buffer.aligned = False
            self._shell_items = {
                item_id: process_id for process_id, item_id in entries if item_id
            }
            for item_id, process_id in old_items.items():
                if not doubted(process_id):
                    self._shell_items.setdefault(item_id, process_id)
            for process_id, buffer in self._live_shells.items():
                self._shell_items.setdefault(buffer.item_id, process_id)
            self._dropped_shell_items = {
                item_id for item_id in self._dropped_shell_items
                if old_items.get(item_id) in listed or item_id in self._shell_items
            }
            self._shells_needs_reconcile = False
            self._shells_in_doubt = set()

    def _new_shell_buffer(self, process_id: str, item_id: str, *, cut: bool) -> None:
        old = self._live_shells.pop(process_id, None)
        if old is not None:
            self._shell_items.pop(old.item_id, None)
        if SHELLS_LIVE_MAX <= 0:
            self._dropped_shell_items.add(item_id)
            self._shells_complete = False
            return
        while len(self._live_shells) >= SHELLS_LIVE_MAX:
            old_process = next(iter(self._live_shells))
            dropped = self._live_shells.pop(old_process)
            self._shell_items.pop(dropped.item_id, None)
            self._dropped_shell_items.add(dropped.item_id)
            self._shells_complete = False
        self._live_shells[process_id] = _LiveShellBuffer(
            process_id, item_id, tail_cut=cut, aligned=not cut)

    def _append_shell_delta(self, buffer: _LiveShellBuffer, delta: str) -> None:
        buffer.tail += delta.encode("utf-8")
        buffer.tail_at = time.time()
        if not buffer.aligned:
            newline = buffer.tail.find(b"\n")
            if newline >= 0:
                buffer.tail = buffer.tail[newline + 1:]
                buffer.aligned = True
            elif len(buffer.tail) > TAIL_MAX_BYTES:
                buffer.tail = buffer.tail[-TAIL_MAX_BYTES:]
            return
        if len(buffer.tail) <= TAIL_MAX_BYTES:
            return
        buffer.tail_cut = True
        buffer.tail = buffer.tail[-TAIL_MAX_BYTES:]
        newline = buffer.tail.find(b"\n")
        if newline >= 0:
            buffer.tail = buffer.tail[newline + 1:]
        else:
            buffer.aligned = False

    def _track_shell(self, method: str, params: dict) -> None:
        thread_id = params.get("threadId")
        with self._lock:
            if thread_id not in (None, self.session_id):
                return
            if method == "item/commandExecution/outputDelta":
                item_id, text = params.get("itemId"), params.get("delta")
                if not isinstance(item_id, str) or not isinstance(text, str):
                    return
                process_id = self._shell_items.get(item_id)
                if process_id is None or item_id in self._dropped_shell_items:
                    return
                buffer = self._live_shells.get(process_id)
                if buffer is None:
                    self._new_shell_buffer(process_id, item_id, cut=True)
                    buffer = self._live_shells.get(process_id)
                if buffer is not None:
                    self._append_shell_delta(buffer, text)
                return
            item = params.get("item")
            if not isinstance(item, dict) or item.get("type") != "commandExecution":
                return
            item_id, process_id = item.get("id"), item.get("processId")
            if not isinstance(item_id, str):
                return
            if method == "item/started":
                if not isinstance(process_id, (str, int)) or isinstance(process_id, bool):
                    return
                process_id = str(process_id)
                self._shells_in_doubt.discard(process_id)
                self._dropped_shell_items.discard(item_id)
                self._shell_items[item_id] = process_id
                self._new_shell_buffer(process_id, item_id, cut=False)
                return
            process_id = self._shell_items.pop(item_id, process_id)
            self._dropped_shell_items.discard(item_id)
            if isinstance(process_id, (str, int)) and not isinstance(process_id, bool):
                self._live_shells.pop(str(process_id), None)

    def _stop_terminals(self, listed: list[str] | None, deadline: float,
                        thread_id: str | None) -> Shells:
        """Terminate each background terminal of `thread_id` and read what is left, by
        `deadline`."""
        if listed is None:
            # No list before the command: nothing is stopped, and the report says so.
            return Shells((), (LeftShell(None, SHELL_UNLISTED),), complete=False)
        with self._lock:
            ws = self.ws
        complete = True
        try:
            # Read as the stop begins, after the command took effect.
            ids = self._terminals(ws, thread_id, deadline)
        except Exception as exc:  # noqa: BLE001
            log.warning("the background terminals could not be listed as the stop "
                        "began (%s); the list from before the command is used", exc)
            ids, complete = list(listed), False
        terminated: dict[str, bool] = {}
        why: dict[str, str] = {}
        for process_id in ids:
            if process_id in why:
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0 or ws is None:
                why[process_id] = ("timeout" if remaining <= 0
                                   else "the Codex app-server is not connected")
                continue
            try:
                result = ws.call("thread/backgroundTerminals/terminate",
                                 proto.terminate_params(thread_id, process_id),
                                 timeout=remaining)
            except Exception as exc:  # noqa: BLE001 - each entry reports its own words
                if proto.method_missing(exc):
                    for rest in ids:
                        if rest not in terminated:
                            why.setdefault(rest, "unsupported")
                    break
                why[process_id] = ("timeout" if isinstance(exc, proto.NoReply)
                                   and time.monotonic() >= deadline
                                   else self._failure_reason(exc))
                continue
            terminated[process_id] = (isinstance(result, dict)
                                      and result.get("terminated") is True)
        try:
            still: set[str] | None = set(self._terminals(ws, thread_id, deadline))
            list_error = None
        except Exception as exc:  # noqa: BLE001
            still = None
            list_error = ("timeout" if time.monotonic() >= deadline
                          else self._failure_reason(exc))
            log.warning("the background terminals could not be listed after the stop: "
                        "%s", list_error)
        stopped: list[str] = []
        left: list[LeftShell] = []
        for process_id in ids:
            if still is None:
                # No second list: Codex's own answer decides.
                if terminated.get(process_id):
                    stopped.append(process_id)
                else:
                    left.append(LeftShell(process_id, why.get(process_id) or list_error))
            elif process_id in still:
                left.append(LeftShell(process_id, why.get(process_id) or (
                    "still listed after terminate" if terminated.get(process_id)
                    else "Codex did not terminate it")))
            elif terminated.get(process_id):
                stopped.append(process_id)
            # Otherwise it ended by itself: in neither list.
        for process_id in sorted((still or set()) - set(ids)):
            left.append(LeftShell(process_id, "started during the stop"))
        if not complete:
            left.append(LeftShell(None, SHELL_UNLISTED))
        return Shells(tuple(stopped), tuple(left), complete)

    def _inject(self, text: str) -> str | None:
        with self._lock:
            thread_id, expected, ws = self.session_id, self.active_turn_id, self.ws
        if not thread_id or ws is None:
            raise RuntimeError("the Codex app-server is not connected")
        for _ in range(STEER_ATTEMPTS):
            with self._lock:
                if expected is not None and expected == self._ending:
                    # Its Stop was answered: Codex may already be completing it.
                    raise _TurnEnding(expected)
                self._steers_out += 1
            try:
                result = ws.call("turn/steer", proto.steer_params(thread_id, expected, text))
            except proto.ActiveTurnMismatch as exc:
                expected = exc.found
                with self._lock:
                    self.active_turn_id = expected
                continue
            finally:
                with self._lock:
                    self._steers_out -= 1
                    self._steers_idle.notify_all()
            turn_id = result.get("turnId")
            with self._lock:
                self.active_turn_id = turn_id
            return turn_id
        log.warning("gave up steering thread %s after %d attempts", thread_id,
                    STEER_ATTEMPTS)
        raise RuntimeError(
            f"the active Codex turn changed through {STEER_ATTEMPTS} steer attempts"
        )

    def _start_turn(self, text: str, delivery_id: str,
                    sound: str | None = None) -> str | None:
        with self._lock:
            thread_id, ws = self.session_id, self.ws
            self._pending_delivery = delivery_id
            self._pending_answered = False
            self._started_turn = None
            self._started.clear()
        if not thread_id or ws is None:
            raise RuntimeError("the Codex app-server is not connected")
        # A raise here leaves the request unsent (AppServerOffline), unanswered (NoReply)
        # or answered with an error (CodexError); the caller reads which.
        result = ws.call("turn/start", proto.start_params(thread_id, text, sound))
        with self._lock:
            if self._pending_delivery == delivery_id:
                self._pending_answered = True
        claimed = (result.get("turn") or {}).get("id")
        if self._started.wait(TURN_STARTED_WAIT):
            with self._lock:
                turn_id = self._started_turn
                # A delivery counts as started only once a report claimed it. A turn a
                # reconnect's load reported before turn/start answered wakes the wait
                # without a claim; the list below decides that case.
                tied = self._pending_delivery != delivery_id
            if tied:
                if claimed and claimed != turn_id:
                    log.warning("turn/start returned phantom id %s; the live turn is %s",
                                claimed, turn_id)
                return turn_id
        # turn/start answered and no turn/started came: Codex took the text, perhaps into
        # a turn that was still running (it answers such a start with a phantom id). Only
        # a list naming an in-progress turn the host has not reported can tie it.
        try:
            turns = ws.call("thread/turns/list", {"threadId": thread_id})
        except Exception as exc:
            log.warning("listing turns for delivery %s failed after Codex took its "
                        "text: %s", delivery_id, exc)
            turns = None
        turn_id = proto.active_turn_id(turns)
        if turn_id and self._report_started(turn_id, delivery_id):
            return turn_id
        with self._lock:
            if self._pending_delivery == delivery_id:
                # Untied. The list named no turn, or one already reported: reporting
                # it again would close it as `error` in the endpoint. Since only Codex
                # ends a turn, the second happens only when the ledger closed a turn
                # Codex still runs (the status backstop misfiring); either way the
                # caller reads lost.
                self._pending_delivery = None
                return None
            # A turn/started came after the wait and tied the delivery.
            return self._started_turn

    def _report_started(self, turn_id: str, delivery_id: str | None = None, *,
                        claim: bool = False, answered_only: bool = False) -> bool:
        """Report a turn Codex started, tied to `delivery_id` while that delivery is
        still the one waiting (or, with `claim`, to whichever is; with `answered_only`
        too, only once its turn/start has answered, since before that the text may not
        have gone out). A turn no delivery took while a compaction the host sent waits
        for its Ready is that compaction's. False when the turn was already reported, and
        then nothing is said: a second `turn_started` for it would close it as
        `error`."""
        with self._lock:
            if turn_id in self._reported_turns:
                return False
            self._reported_turns.add(turn_id)
            self._cancel_grace()
            self.active_turn_id = turn_id
            self.thread_active = True
            if claim:
                delivery_id = self._pending_delivery
                if answered_only and not self._pending_answered:
                    delivery_id = None
            if delivery_id is not None and self._pending_delivery != delivery_id:
                delivery_id = None   # settled meanwhile: the turn counts as the person's
            if delivery_id is not None:
                self._pending_delivery = None
            # The tie is the host's own, made before the lock is let go: a prompt that
            # lands before the endpoint opens the turn still finds the delivery out.
            self._opened = (turn_id, delivery_id) if delivery_id is not None else None
            command = None
            compaction = self._compacting
            if (delivery_id is None and compaction is not None
                    and compaction.turn_id is None
                    and time.monotonic() - compaction.sent_at
                    < getattr(self.endpoint, "pending_ttl_s", 300.0)):
                compaction.turn_id, command = turn_id, "compact"
            self._started_turn = turn_id
            self._started.set()
        if command is None:
            self.endpoint.turn_started(turn_id, delivery_id)
        else:
            self.endpoint.turn_started(turn_id, command=command)
        return True

    def _other_thread(self, method: str, params) -> bool:
        """Whether a turn or status notification names a thread other than the
        session's: a spawned subagent's own thread, whose turns run on the same
        connection and are never the session's turns. One that names no thread counts
        as the session's."""
        thread = params.get("threadId") if isinstance(params, dict) else None
        with self._lock:
            main = self.session_id
        if not isinstance(thread, str) or main is None or thread == main:
            return False
        self.foreign_hook(method, thread)
        return True

    def _on_notification(self, method: str, params: dict, rid=None) -> None:
        if (method in ("turn/started", "turn/completed", "thread/status/changed")
                and self._other_thread(method, params)):
            return
        if method == "turn/started":
            turn = params.get("turn") or {}
            turn_id = turn.get("id")
            if not turn_id:
                return
            self._report_started(turn_id, claim=True)
        elif method == "turn/completed":
            self._on_completed(params)
        elif method in ("item/started", "item/completed"):
            self._track_shell(method, params)
            self._track_collab(params)
            if method == "item/completed":
                self._note_message(params)
        elif method == "item/commandExecution/outputDelta":
            self._track_shell(method, params)
        elif method == "thread/tokenUsage/updated":
            self._token_usage(params)
        elif method in proto.MODEL_NOTICES:
            model = proto.notice_model(method, params)
            with self._lock:
                if model and params.get("threadId") in (None, self.session_id):
                    self._follow_model(model)
        elif method == LIMITS_UPDATED:
            if isinstance(params, dict):
                self._limits_seen(params, "updated")
        elif method == STARTUP_STATUS:
            if not isinstance(params, dict):
                return
            with self._lock:
                held = params.get("threadId") in (None, self.session_id)
                if not held and self._start_notices is not None:
                    self._start_notices.append(params)
            if held:
                self.mcp.on_notified(params)
        elif method == "thread/status/changed":
            active = (params.get("status") or {}).get("type") == "active"
            with self._lock:
                self.thread_active = active
                if active:
                    self._cancel_grace()
                elif (self.active_turn_id is not None and self._grace is None
                        and self.active_turn_id not in self._settled_turns):
                    # Codex says the thread is idle while the ledger holds a turn open.
                    # Its turn/completed normally follows; if none comes within the
                    # grace, the turn ends `error` (the status backstop).
                    turn_id = self.active_turn_id
                    timer = threading.Timer(TURN_COMPLETED_GRACE, self._grace_expired,
                                            args=(turn_id,))
                    timer.daemon = True
                    timer.name = "turns-codex-grace"
                    self._grace = (turn_id, timer)
                    timer.start()
        elif rid is not None:
            log.warning("unanswered app-server request %s; approvals are disabled", method)

    def _on_loaded(self, ws) -> None:
        """An accepted load, which raised its `ready`: read the account's rate limits
        once, and settle the MCP servers, each on a thread of its own, so the load waits
        for neither."""
        threading.Thread(target=self._read_limits_at_load, args=(ws,), daemon=True,
                         name="turns-codex-limits").start()
        self.mcp.ready()

    def mcp_ready(self) -> None:
        """A `ready` a hook raised (a compaction's `PostCompact`, and its `SessionStart`
        at the next turn): settle the MCP servers, or join the settle that runs."""
        self.mcp.ready()

    def mcp_reload(self) -> dict:
        """`mcp.reload`: settle the MCP servers and answer `{reloaded, servers}`."""
        return self.mcp.reload()

    def _app_call(self, method: str, params, timeout: float):
        """One request on the current app-server connection."""
        with self._lock:
            ws = self.ws
        if ws is None:
            raise proto.AppServerOffline("the Codex app-server is not connected")
        return ws.call(method, params, timeout=timeout)

    def _read_limits_at_load(self, ws) -> None:
        try:
            payload = ws.call(LIMITS_READ, None, timeout=LIMITS_READ_S)
        except Exception as exc:  # noqa: BLE001 - a reading is information; none is logged
            log.info("the Codex rate limits could not be read after the load: %s", exc)
            return
        if isinstance(payload, dict):
            self._limits_seen(payload, "read")

    def _limits_seen(self, payload: dict, kind: str, *, tell: bool = True) -> float:
        """Keep a rate-limits reading as the last one seen, and hand it to the
        `codex_limits` rows unparsed (unless `tell` is false). Returns its time."""
        at = time.time()
        with self._lock:
            self._limits = (payload, at, kind)
        if tell:
            self.endpoint.codex_limits(payload, kind=kind, received_at=at)
        return at

    def codex_limits(self, *, cached: bool = False) -> dict:
        """`usage.codex_limits`: `{payload, received_at}` from `account/rateLimits/read`
        now, or `{payload: null, received_at: null, reason}` when it could not be read.
        With `cached`, the last reading the host saw (`{payload, received_at, kind}`, each
        null before the first) and no request. A reading asked for here is kept as the
        last one seen but not handed to the rows, which are told of the load's reading
        and of Codex's pushes."""
        if cached:
            with self._lock:
                last = self._limits
            payload, at, kind = last if last is not None else (None, None, None)
            return {"payload": payload, "received_at": at, "kind": kind}
        with self._lock:
            ws = self.ws
        try:
            if ws is None:
                raise proto.AppServerOffline("the Codex app-server is not connected")
            payload = ws.call(LIMITS_READ, None, timeout=LIMITS_READ_S)
            if not isinstance(payload, dict):
                raise proto.AppServerOffline(f"{LIMITS_READ} answered {payload!r}")
        except Exception as exc:  # noqa: BLE001 - the caller reads the reason
            reason = self._failure_reason(exc)
            log.info("the Codex rate limits could not be read: %s", reason)
            return {"payload": None, "received_at": None, "reason": reason}
        return {"payload": payload,
                "received_at": self._limits_seen(payload, "read", tell=False)}

    def _token_usage(self, params) -> None:
        """Keep the main thread's last context reading, `tokenUsage.last.totalTokens`;
        another thread's (a subagent's) is not the main loop's context."""
        if not isinstance(params, dict):
            return
        usage = params.get("tokenUsage")
        last = usage.get("last") if isinstance(usage, dict) else None
        total = last.get("totalTokens") if isinstance(last, dict) else None
        if isinstance(total, bool) or not isinstance(total, int):
            return
        thread = params.get("threadId")
        with self._lock:
            if not isinstance(thread, str) or thread != self.session_id:
                return
            self._usage = (thread, total)

    def _on_completed(self, params: dict) -> None:
        """A turn's end, by Codex's word: held while a steer recorded by the endpoint
        is unsettled, so that steer is taken into the turn (or refused) before the end is
        reported, and ``turn.ended`` lists it."""
        with self._lock:
            if self._steering:
                self._pending_completions.append(params)
                return
        self._turn_completed(params)

    def _cancel_grace(self) -> None:
        """Under the lock: stop the status backstop's timer, if one runs."""
        if self._grace is not None:
            self._grace[1].cancel()
            self._grace = None

    def _grace_expired(self, turn_id: str) -> None:
        with self._lock:
            if self._grace is None or self._grace[0] != turn_id:
                return
            self._grace = None
            if self.active_turn_id != turn_id or turn_id in self._settled_turns:
                return
        log.warning("Codex went idle without completing turn %s within %g s; it ends "
                    "as error", turn_id, TURN_COMPLETED_GRACE)
        # Should Codex resume the turn after all, the ledger is closed while it runs:
        # a delivery made then is absorbed into it, meets the reported-turn guard in
        # `_start_turn` and reads lost. A duplicate at worst.
        self._on_completed({"turn": {"id": turn_id, "status": "failed"}})

    def _turn_completed(self, params: dict) -> None:
        turn = params.get("turn") or {}
        status = turn.get("status")
        outcome = {"completed": "answer", "interrupted": "aborted",
                   "failed": "error"}.get(status, "refusal")
        self.settle_turn(turn.get("id"), outcome, error=_turn_error(turn.get("error")))

    def stop_answered(self, turn_id: str | None) -> None:
        """The hold did not block the Stop of `turn_id`, and its answer is about to go
        out: Codex may complete the turn at any moment after it. Mark the turn ending
        here and in the ledger, so no steer for it goes out from now on, and let a
        ``turn/steer`` already sent be answered first, so it reaches Codex before the
        Stop answer does. The turn stays open until Codex ends it."""
        with self._lock:
            turn = turn_id or self.active_turn_id
            if (turn is None or turn != self.active_turn_id
                    or turn in self._settled_turns):
                return
            self._ending = turn
        self.endpoint.turn_ending(turn)
        with self._lock:
            if not self._steers_idle.wait_for(lambda: self._steers_out == 0,
                                              STEER_DRAIN_WAIT):
                log.warning("a turn/steer for turn %s was not answered within %g s of its "
                            "Stop; the Stop is answered anyway", turn, STEER_DRAIN_WAIT)

    def settle_turn(self, turn_id: str | None, outcome: str, *,
                    error: str | None = None) -> None:
        with self._lock:
            actual = turn_id or self.active_turn_id
            if actual is None or actual in self._settled_turns:
                return
            self._settled_turns.add(actual)
            self._unturned = False   # a turn has run
            if self._grace is not None and self._grace[0] == actual:
                self._cancel_grace()
            if self.active_turn_id == actual:
                self.active_turn_id = None
            if self._ending == actual:
                self._ending = None
            self.thread_active = False
            said, text = self._last_message
            # An empty agent message is no answer (None), as on Claude Code.
            answer = text if said == actual and text else None
        self.endpoint.turn_ended(actual, outcome, answer=answer, error=error)

    def stop_facts(self, frame: dict) -> StopFacts:
        task_types = frame.get("task_types")
        crons = frame.get("crons")
        if task_types is None:
            ws, thread_id = self.ws, self.session_id
            try:
                result = ws.call(
                    "thread/backgroundTerminals/list", {"threadId": thread_id},
                    timeout=2.0,
                )
                data = result.get("data") if isinstance(result, dict) else None
                if isinstance(data, list):
                    task_types = tuple("background-terminal" for _ in data)
            except Exception:
                task_types = None
        return StopFacts(
            turn_id=frame.get("turn_id") if isinstance(frame.get("turn_id"), str) else None,
            session_id=self.session_id,
            stop_hook_active=frame.get("stop_hook_active")
            if isinstance(frame.get("stop_hook_active"), bool) else None,
            task_types=tuple(task_types) if isinstance(task_types, (list, tuple)) else None,
            crons=crons if isinstance(crons, int) else 0,
        )

    def start_source(self, source: str | None) -> str | None:
        """A main-thread `SessionStart`'s source as the listeners are asked with it. While
        the thread is unturned, one the host's clear opened reads `clear` whatever Codex
        says, and on any other a `resume` reads `startup`."""
        with self._lock:
            if self._unturned and self._cleared == self.session_id is not None:
                return "clear"
            return "startup" if source == "resume" and self._unturned else source

    def start_raised(self, source: str | None) -> bool:
        """Whether the host already raised the Ready of a `SessionStart` asked as `source`:
        a `clear` of the thread its own clear opened."""
        with self._lock:
            return source == "clear" and self._cleared == self.session_id is not None

    def start_answered(self) -> None:
        """The hook server answered the thread's first `SessionStart` since the load: the
        thread is no longer unturned."""
        with self._lock:
            self._unturned = False

    def foreign_hook(self, event: str, session_id) -> None:
        with self._lock:
            if session_id in self._foreign_threads:
                return
            self._foreign_threads.add(session_id)
        log.info("ignoring %s from another Codex thread %r (logged once per thread)",
                 event, session_id)

    def window_closed(self, status: int | None) -> None:
        self.endpoint.on_gone(f"the Codex window closed with status {status or 0}")

    def window_failed(self, reason: str) -> None:
        self._set_trouble(reason)
        self.endpoint.on_gone(reason)

    def generation_answers(self, generation: Generation, timeout: float) -> bool:
        ws = self.ws
        if (generation is not self.generation or generation.ended.is_set()
                or ws is None or not generation.thread_id):
            return False
        try:
            ws.call("thread/turns/list", {"threadId": generation.thread_id, "limit": 1},
                    timeout=timeout)
            return True
        except Exception:
            return False

    def drop_generation(self, generation: Generation) -> None:
        generation.ended.set()
        ws = self.ws
        if generation is self.generation and ws is not None:
            ws.close()

    def give_up_reason(self) -> str:
        if self.trouble:
            return self.trouble
        generation = self.generation
        if generation is None:
            return "the host never connected to its Codex app-server"
        if generation.thread_id and not generation.ready.is_set():
            return (f"Codex did not take the opening item into the fresh thread "
                    f"{generation.thread_id}, so its window could not attach")
        return "the Codex app-server connection never became ready"

    def close(self) -> None:
        if self._stop.is_set():
            return
        self._stop.set()
        with self._lock:
            self._cancel_grace()
        self.mcp.close()
        with self._connect_lock:
            generation = self.generation
            if generation is not None:
                generation.ended.set()
            if self.window_session is not None:
                self.window_session.stop()
            if self.ws is not None:
                self.ws.close()
                self.ws = None
            if self.hook_server is not None:
                self.hook_server.stop()
            if self.app_server is not None:
                self.app_server.stop()
            if self.guards is not None:
                self.guards.close()
            with contextlib.suppress(OSError):
                self.endpoint.dir.rmdir()
        if (self._supervisor is not None
                and self._supervisor is not threading.current_thread()):
            self._supervisor.join(timeout=2.0)


def _sessions_root(env: Mapping[str, str]) -> str | None:
    """Where Codex writes its rollouts under `env`: the Codex home's `sessions` folder."""
    try:
        home = harnesses.own_dir("codex", env)
    except LookupError:
        return None     # no home variable, and nothing places the home
    return str(home / "sessions") if home is not None else None


def _text(value) -> str | None:
    """`value` when it is a non-empty string, else None."""
    return value if isinstance(value, str) and value else None


def _apply_collab(record: dict, item, main: str | None) -> None:
    """Apply a collab item's notices to `record`, in order. An agent's latest status is
    its state; one named with no status yet is pending, with no notice to call final.
    Its parent is the thread that first named it, when that is not the session's own."""
    for agent_id, status, sender in proto.collab_notices(item):
        if agent_id == main:
            continue
        prev = record.get(agent_id)
        if status is not None:
            state, final = proto.collab_state(status)
        elif prev is not None:
            state, final = prev[0], prev[1]
        else:
            state, final = "pending", None
        parent = prev[2] if prev is not None else (
            sender if sender and sender != main else None)
        record[agent_id] = (state, final, parent)


def _unreadable_spawn(item) -> bool:
    """A ``subAgentActivity`` item: Codex's ``multi_agent_v2`` spawn, whose subagent's
    state turns cannot follow."""
    return isinstance(item, dict) and item.get("type") == proto.SUBAGENT_ACTIVITY_ITEM


def _no_reply(exc: BaseException) -> str:
    return f"untied: Codex was sent the text and did not answer ({exc})"


_HOSTS: list[tuple[Endpoint, CodexHarness]] = []
_HOSTS_LOCK = threading.Lock()


def launch(cwd, *, instructions: str | None = None, env=None,
           window: bool = True, options=None, verify=None, additions=None,
           resume: str | None = None, fork: str | None = None):
    """Launch a hosted Codex thread and return its live turns ``Session``.

    ``options`` are the thread parameters each load sends: top-level ``sandbox`` or
    ``permissions`` and ``model``, and a nested ``config`` of Codex config overrides.
    ``additions`` is the launch's ``LaunchAdditions`` for ``codex``; without it the host
    asks ``launch_additions`` once itself, and with it asks nothing. Its variables go
    over ``env`` and its options under ``options``. A key turns owns in either is refused
    with ``ValueError``. ``resume`` names a thread to resume instead of starting one;
    ``fork`` names a thread to fork with ``thread/fork`` instead, and the session is the
    new thread, which every later load resumes. A launch names one or neither.

    ``verify(answer) -> str | None`` checks each load's answer; a reason fails a resume
    (the app-server is stopped and the load retried) and is logged for a new thread.
    Without it, options that name a ``sandbox`` are checked by ``verify_options``.

    The host runs inside the calling process until that process ends. The entry
    ``moxi-turns-codex-host`` runs it as a process of its own; ``launch_args`` turns
    that entry's flags into this call's keywords.
    """
    return _launch(cwd, instructions=instructions, env=env, window=window,
                   options=options, verify=verify, additions=additions,
                   resume=resume, fork=fork)[0]


def _launch(cwd, *, instructions=None, env=None, window=True, options=None, verify=None,
            additions=None, resume=None, fork=None, opened: list | None = None):
    """`launch`, returning the endpoint beside the session, for the host entry.

    With `opened`, the endpoint is appended to it as soon as it is open. A stop asked
    (an exception that is not an ``Exception``) after the first load was accepted then
    leaves the endpoint up: the session is ready and other processes may hold it, so the
    caller ends it as it ends any stop. An endpoint that ended after that point and before
    the session was found (its window closed) is returned with None for the session, as
    a session that ended. Without `opened`, or before that point, the endpoint is stopped
    as a failed launch."""
    from .additions import for_host

    path = Path(cwd).resolve()
    if not path.is_dir():
        raise FileNotFoundError(f"Codex working directory does not exist: {path}")
    env, options = for_host("codex", additions, cwd=path, env=env, options=options)
    harness = CodexHarness(path, instructions=instructions, env=env, window=window,
                           options=options, verify=verify, resume=resume, fork=fork)
    endpoint = Endpoint(harness, env=harness.env).open()
    if opened is not None:
        opened.append(endpoint)
    try:
        harness.start()
        session = (turns_client.find(session_id=harness.session_id)
                   if harness.session_id else
                   turns_client.find(harness_pid=harness.pid))
        if session is None:
            if opened is not None and harness._accepted.is_set() and endpoint.is_gone:
                # The session was ready and has ended since (its window closed while
                # the launch was finishing): an ordinary end, read off the endpoint.
                return None, endpoint
            raise RuntimeError("the Codex endpoint opened but could not be found")
    except BaseException as exc:
        if (opened is not None and harness._accepted.is_set()
                and not isinstance(exc, Exception)):
            raise
        endpoint.stop("the Codex launch failed")
        raise
    with _HOSTS_LOCK:
        _HOSTS.append((endpoint, harness))
    return session, endpoint


def launch_args(argv) -> dict:
    """The keywords of `launch` (``cwd``, ``options``, ``instructions``, ``resume``,
    ``fork``, ``window``) from the flags of ``moxi-turns-codex-host``. A bad flag raises
    ``moxi_turns.codex_host.UsageError``, a ``ValueError``."""
    from .codex_host import launch_args as parse

    return parse(argv)


def rows() -> list[moxi_doctor.Row]:
    """The Codex rows. The host is optional: a missing extra or binary is `off`; a
    missing extra needs `turns[codex]`; a system that can't run the host
    (`codex_host_refusal`: on Windows, no Unix sockets, a socket path too long or a Codex
    too old) adds a `Codex host` row, `off`, with the reason; a
    missing hook command in an installed turns is a fault, and so is a `codex.program`
    that names no program here. With Codex not installed (`codex_user.installed`) the hook
    command row reads `off` in the words of the hook's row. Last, the guards hook in the
    user's Codex config (`codex_user.row`), which asks Codex whether it trusts the hook,
    then the run of the hook's command through Codex's hook shell
    (`codex_user.run_row`), then turns' terminal-shell line, while a file on turns' record
    still holds it (`codex_user.switch_row`)."""
    from .codex_host import EXTRA_IMPORT, codex_extra_installed, codex_host_refusal

    installed = codex_extra_installed()
    output = [moxi_doctor.Row(
        MODULE, "Codex extra", "ok" if installed else "off",
        f"{EXTRA_IMPORT} is installed" if installed else "the Codex host is not installed",
        None if installed else "moxi install turns --with codex",
        needs=None if installed else "turns[codex]")]
    refusal = codex_host_refusal()
    if refusal is not None:
        output.append(moxi_doctor.Row(MODULE, "Codex host", "off",
                                      f"the Codex host can't start here: {refusal}"))
    from moxi.config import ConfigError

    from .codex_appserver import ProgramMissing, program

    try:
        binary = program()
    except ConfigError as exc:
        output.append(moxi_doctor.Row(
            MODULE, "Codex binary", "fail", str(exc).strip() or type(exc).__name__,
            exc.fix,
            problem="Turns could not read its settings, so it cannot find the Codex "
            "program"))
    except ProgramMissing as exc:
        detail = str(exc).strip() or type(exc).__name__
        words = None
        if "no known native" in detail:
            problem = "Turns knows no Codex program for this machine's processor"
        elif "native Codex executable is missing" in detail:
            problem = "Codex was installed with npm, but the program it should start is missing"
            words = "Install Codex again with npm"
        else:
            problem = "Turns cannot find the Codex program its settings name"
            words = "Correct codex.program in turns' settings, or clear it to use the codex on PATH"
        output.append(moxi_doctor.Row(MODULE, "Codex binary", "fail", detail,
                                      problem=problem, fix_words=words))
    except Exception as exc:  # noqa: BLE001 - the row names why the program wasn't found
        output.append(moxi_doctor.Row(
            MODULE, "Codex binary", "fail", str(exc).strip() or type(exc).__name__,
            problem="Turns could not find the Codex program"))
    else:
        output.append(moxi_doctor.Row(MODULE, "Codex binary", "ok" if binary else "off",
                                      binary or "codex is not on PATH"))
    from . import codex_user

    if not codex_user.installed():
        output.append(moxi_doctor.Row(MODULE, "Codex hook command", "off",
                                      f"{codex_user.NOT_INSTALLED}, so turns places no "
                                      "hook for it"))
    else:
        try:
            ping = script("moxi-turns-ping")
        except FileNotFoundError as exc:
            output.append(moxi_doctor.Row(
                MODULE, "Codex hook command", "fail", str(exc),
                problem="The program that checks Codex calls for turns is missing from "
                "this install",
                fix_words="Reinstall the moxi-turns package with the tool that installed "
                "Moxi; moxi install turns only runs its setup again"))
        else:
            output.append(moxi_doctor.Row(MODULE, "Codex hook command", "ok", str(ping)))
    output.append(codex_user.row())
    output.append(codex_user.run_row())
    shells = codex_user.switch_row()
    if shells is not None:
        output.append(shells)
    return output


def _close_hosts() -> None:
    with _HOSTS_LOCK:
        hosts = list(_HOSTS)
        _HOSTS.clear()
    for endpoint, _ in hosts:
        endpoint.stop("the launching process ended")


atexit.register(_close_hosts)

__all__ = ["OWNED_OPTIONS", "SANDBOX_POLICY_TYPES", "launch", "launch_args",
           "verify_options"]
