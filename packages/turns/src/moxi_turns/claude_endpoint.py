"""The Claude Code endpoint: the endpoint core with the Claude half (`ClaudeHarness`).

`moxi-turns-endpoint` runs this. The runner plugin spawns it at `session.start` with the
absolute path `MOXI_TURNS_ENDPOINT` names in the session's environment, else the one
`endpoint.json` names; it lives for the session and inherits the session's environment.
It speaks to its runner over the leg in `claude_leg` and to every caller over the
endpoint socket (`contracts/socket-protocol.md`).

The tie rule: each plugin submit has one window, opened when the endpoint hands
the runner its `submit` line and closed exactly once, at the first end it accepts: the
runner's `submit.close` report (`resolve`, `drop`, `fail`, or `carried` for a held steer),
the runner's `submit.bound`
report while the prompt is not admitted, a report the runner could not deliver, the
core's expiry, or the endpoint's own end. Inside the window the endpoint holds the events
of the last main-loop turn whose `turn.start` was reported there; a later `turn.start`
releases the held one as the person's. At the close:

- resolve: the delivery is tied to the held turn; with none held it reads `Lost`
  (`untied: …`);
- drop: a held turn is released; the delivery reads `Refused` with the reason the
  endpoint recorded, else the plugins' own code from the runner's report (`gone`,
  `unsupported`), else `dropped` for another plugin's drop;
- fail: a held turn is released; the delivery reads `Lost` (`untied: …`);
- carried: a held turn is released; the held steer, which the runner did not submit, goes
  to the core's `on_steer_carried`, and reads `Lost` (`untied: …`) where that takes it
  nowhere.

The endpoint hands the next submit only once the window has closed. The ledger opens and
closes turns on the reports at once; only the events and the delivery's answers wait.

The entry rule: a runner prompt enters only as the prompt of the window now open,
admitted once by the endpoint. Every other runner prompt is dropped at entry, logged, and
never runs. The endpoint mints a random window nonce (128 bits) at each hand-over, the
runner puts it on the prompt's first line, and the gate asks `/gate/entry` with it for
every runner prompt. The endpoint admits the prompt only if the nonce names the open
window and that window has admitted nothing; for a start it re-checks there. Admission
and the bound's fail are both decided here, under one lock, in the order the gate's ask
and the runner's report arrive, so no window is both admitted and failed by the bound.

An admitted window's liveness bound: from admission the 5 s
bound no longer fails it. It closes at its submit's settle, by a report the runner could
not deliver, at the endpoint's end, or at the core's expiry, `PENDING_TTL_S` (300 s) from
the hand-over, when the delivery reads `Lost('expired: …')` and the window closes and frees
the slot. A settings hook that hangs, a modal opened between the gate's pass and the
entry, or a Claude Code fault can hold an admitted window that long; nothing is lost, and
a caller that will not wait that long frees itself with its own `wait_*` timeout.

The endpoint's life, a rule: it ends on its own SIGTERM, an EPIPE on its stdout, or
a change of parent, and never on a `session.end` hook. On Windows, where none of those
comes, it ends when the Claude Code process `--claude-pid` names ends (with no live one
named, its own parent), watched through `moxi.proc.Handle`, and when a blank line it
writes each `BLANK_LINE_S` fails: nobody reads its stdout any more. There a session-end
hook's `/report/session-end` settles a report the session holds, and the endpoint goes
on; it sweeps turns' runtime directory once after it starts. It takes its session id from the
runner on every load, and opens its caller socket (answers `hello`) once it has the id.
The first id it learns raises the `load` listener event, once per endpoint process: at
the runner's `session` line, or, when that line carries no id, just before the next
SessionStart's `ready`.

Lines and the adapter's lock: `submit`, `append`, `fork` and `command` come from the endpoint's
ordered worker, and each writes a line through `LineWriter.write`, which blocks while the
runner's pipe is full. No line is written while the adapter's lock is held, so a write
the runner does not read holds the worker and nothing else: the reports, the gate's asks
and the core's expiry still take the lock and settle what they must. A submit line the
window's close (on a leg thread) hands over is written the same way. A line already
being written when its delivery settles `lost` (the core's expiry) may still reach the
runner once it reads again, and its prompt may run; that is the accepted cost of the
bound, and the gate drops it unless its window is the open one.

Guards: the endpoint loads the guards that are on at its first line and at each `ready`,
and hands the runner Claude's table, in the first line and in a `guards` line before the
`ready`'s context answer. Each carries `guards_ok`, whether turns' config read, and
`stand_in`, the facts whose stand-ins the runner applies (`guards.seen.stand_in`). The
runner matches each tool call against it in its own process and asks `/ask/guard` only
for calls judge guards cover; the endpoint runs those
judges (`moxi_turns.guards.run`). A guard on the list that did not load is named once in
a `ready`'s start context. Each table handed over also writes the record of the last table
(`moxi_turns.guards.seen`), the three facts of what is configured on, which the runner
reads to refuse what those guards could refuse before a table comes; a record that can't
be written costs one log line, never the line.

Window: each `ready` carries Claude Code's `isInteractive` as the runner got it
(`is_interactive`), and the `session` answer's `window` is that value when it is true or
false; any other value, or none, leaves `window` out, and so does an endpoint that has had
no `ready` yet. It is never taken from `--headless`. The answer's `guards` names the ids
of the table last written to the runner (`held_guards`), never a table loaded for the
answer.

Headless: in a session nobody attends (Claude Code's `isInteractive` false), the runner
runs the endpoint with `--headless`. It is the full endpoint, with its caller socket, its
listeners, its Stop and a reporting child's check, whose guards run nobody watching
(`GuardRunner`'s `watched` false: question mode left out, the three guards' entries at
`on_error = "deny"`). `--guards-only`, the flag an older runner passes for such a session,
runs it the same way.

A host's run: `moxi-turns-claude-host` serves a headless session's endpoint itself and
names its pid in each run's environment (`CLAUDE_HOST_ENV`). A headless endpoint whose
Claude Code is that host's child (`hosted`) serves the guards alone (`GuardsOnly`): it
loads the guards that are on once, nobody watching, sends the table on its first line
with `guards_ok` and `stand_in`, writes the record, and answers `/ask/guard` on its
`mod.sock`. It opens no caller socket, so no caller finds it; its context, Stop and
after-tool answers add nothing, and it raises no listener event, keeps no usage and
submits nothing. The host's endpoint is the session's one endpoint. A Claude Code a
host's run starts in turn is not the host's child, so its endpoint is the full one.

After-tool and usage: the hello carries each after-tool row's floor, and a `floors` line
follows each change. While hidden wake items wait the map also names `WAKE_FLOOR_ROW`
at 0, and omits it once they are taken; while the old-code line is owed it names
`OLD_CODE_FLOOR_ROW` at 0, and omits it once the line is given. The runner asks
`/ask/after-tool` after a call ran, naming the rows the floors let through on the main loop (every row for an agent's
call), and the endpoint asks those rows (`Endpoint.after_tool`), with the call's
`record_path` (below).
The hello's `after_tool_io` names the tools some row names; for a call of one the ask
carries the call's input and the tool's result, which reach only the rows naming it.
It posts `/report/usage` with each
`session.measure` that moved the context or the rate limits and at each main turn's end;
the endpoint hands the reading to the `usage` rows. A prompt's ask carries its text, its
origin's kind and `opens` (no main-loop turn was open in the runner), which go on the
`prompt` event. A prompt with no origin asked while a window's prompt is admitted is that
window's delivery, whose `by` and `senders` the event carries.

Cancel: a runner whose `session` report names `cancel` makes the session offer it.
`cancel()` hands the runner the open main-loop turn's id (a `cancel` line), and the runner
ends that turn alone through Claude Code's `$.turn.abort`; a turn that ended first is
refused. The turn ends `aborted` with its own `turn.complete`, so its deliveries read
`Ended` `aborted`, never an empty answer, and the session takes the next prompt as usual.

The reply stream: a runner whose `session` report names `reply-stream` (`runner_can`)
makes the session offer it. While a watch wants it the runner is told so (a `stream`
line, `stream_changed`), and it posts `/report/step` with the main loop's answer text as
the model writes it and each tool call's start; the endpoint tells the streaming watches.
An older runner names nothing, and the session offers no stream.

A steer reads `Started`, and its turn names it, once the runner reports `append.done`
(`$.session.append` resolved without a deny); `append.failed` refuses it `idle`. A steer
the runner reports `append.held` (its turn ended before any request carried the note, and
Claude Code holds the note for the next request) goes to the core's `on_steer_held`: it
leaves its turn and opens one of its own. Its submit line carries `HELD_PROMPT` in place
of its text, since Claude Code sends the held note beside that prompt, so the model reads
the note once; the core hands the prompt listeners the steer's text as the prompt's. The
line carries the steer's text as `note`, and the runner reads where the note stands before
it submits: when another request carried it first, it submits nothing and closes the window
`carried`; when the note is gone (a /clear or a compaction dropped it), it submits the
steer's text in place of `HELD_PROMPT`. When it submitted `HELD_PROMPT` and no request of
the turn that followed carried the note, it reports `append.held` for the steer again
ahead of that turn's end, and the core opens one more turn for it, once
(`on_steer_held`); that submit carries `note` too, so the runner reads again where the
note stands.

A fork goes to the runner on a `fork` line, a fork's further round (`fork.continue`) on
a `fork.continue` line, and an ended invocation on a `fork.cancel` line naming the
fork's agent id; none holds a
window. It reads `Started`, with
the fork's agent id, at the runner's `fork.started`; `Ended`, with the answer of the
fork's task round, at `fork.done`; and `Lost` at `fork.lost`, its reason starting
`denied` or `gone` (one starting with neither is read as `gone`). The runner bounds the
fork's warm-up and its round (`claude_leg`, the `fork` line), the round by the asker's
`round_timeout_s` when it set one, so an open fork always settles; the endpoint's own end
settles one still open `gone`.

Session commands: the runner runs `/clear`, `/exit` and `/compact` through
`$.command.run`, and the gate re-checks each (`/gate/command`). `exit` settles `passed` at
the gate's pass. A plain `clear` settles `ran` at the new session's SessionStart. A
`compact` settles `ran` at its SessionStart with source `compact` (the core's rule for
every harness). With `stop_shells` the runner stops the session's background shells and
Monitors after the command has taken effect, and both settle only at its `command.done`,
which carries the stop's report: a `clear`'s SessionStart records the new id and marks the
moment of effect, and settles nothing.

The command record: the endpoint writes a `taken` line for each command it takes, before
its line goes to the runner, and a `settled` line with the result when the command
settles, however it settles (`moxi_turns.commandlog`, `commands/<session id>.jsonl` under
turns' state directory). A command with a `taken` line and no `settled` line never
settled; one that settled before its hand-off (it expired in the core's queue) has a
`settled` line alone, marked `"taken": false`. A record that can't be written costs one log line, never the command.

The record path: the file Claude Code writes the session's records to, which the stale
judgment (`claude_stale`) reads beside and after-tool rows get. Each `ready` names it (the
hook input's `transcript_path`). A runner loaded again in a running session (a plugin
reload, which raises no SessionStart) keeps the last ready's path in its session record,
in its plugin state, and sends it on its `session` report, and the endpoint takes it
from there. An endpoint that still has none when its agent list holds a `waiting`
subagent (its runner never kept the path) looks for the session's record by its id once
per session id: `<Claude Code's folder>/projects/<any>/<session id>.jsonl`, the folder
`moxi.paths.claude_home` places. It takes the file only when exactly one matches; with
none or several it logs once, and the list comes back with `judged` False.

The carry: a runner loaded again while a main-loop turn ran names that turn on its
`session` report (`turn_id`, from its session record). When the ledger has no turn open,
the endpoint opens it there, marked carried (`Endpoint.turn_carried`), before it learns
the session id, so no caller reads the session idle in between. A carried turn is taken
as unconfirmed, and ends at the first of:

1. its `turn.complete`, with its outcome;
2. a main-loop `turn.start` (the ledger closes the open turn `error`);
3. the runner's `turn.uncarried` naming it, as `error`;
4. the transcript's last `user` or `assistant` record ending the turn (an assistant record
   whose `stop_reason` is `end_turn`, `claude_stale.ends_turn`) once neither the runner nor
   the transcript has moved for `CARRY_SETTLE_S`, as `error`: the turn completed while no
   runner was loaded to clear it. A turn a Stop hook keeps going can end here early;
5. the bound: `CARRY_QUIET_S` with no report or ask from the runner and no change to the
   transcript's modification time since the last read, as `error`. With no record path,
   the runner's traffic alone.

Every look reads the monotonic clock and compares the modification time with the last
one read, never with the clock, so a stepped wall clock or a coarse filesystem time
cannot end a live turn. A thread looks every `CARRY_TICK_S` while a carried turn is open.
A turn ended early settles its digest unhandled, so it goes again, and the turn's own
`turn.complete` still reaches every watcher as a turn end with no deliveries.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import logging
import os
import secrets
import select
import signal
import sys
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO

from moxi import modules, paths, proc

from . import claude_leg as leg
from . import claude_stale
from . import commandlog
from . import listeners as turns_listeners
from . import typed_commands
from .guards import ToolCall
from .guards import seen as guards_seen
from .guards.run import GuardRunner, prompts_of
from .harness import CommandRequest, Delivery, Harness, Live
from .results import (Agent, Agents, BOX_STATES, COMMAND_REFUSALS, LOST_DENIED, LOST_GONE, LOST_UNTIED, OUTCOMES, SHELL_UNLISTED, Failed,
                      LeftShell, Passed, Ran, Refused, Shells, StopFacts)

if TYPE_CHECKING:
    from .endpoint import AnswerLoan

log = logging.getLogger("moxi.turns.claude")

#: How long a carried turn may go with no report or ask from the runner and no write to
#: the transcript before the endpoint ends it (the carry, above).
CARRY_QUIET_S = 600.0
#: How long the runner and the transcript must both be still before a transcript whose last
#: record ends the turn ends a carried turn (the carry, above).
CARRY_SETTLE_S = 5.0
#: How often the endpoint looks at a carried turn while one is open.
CARRY_TICK_S = 1.0
#: How long `cancel()` waits for the runner's `cancel.done`, below the library's read
#: bound for `cancel`. Past it the cancel reads `sent`: the line went to the runner.
CANCEL_WAIT_S = 1.5
#: How long `live()` waits for the runner's `/live` answer. Past it the live facts are
#: unreadable: a start that asked for the draft or subagent refusal refuses, and a
#: command refuses `draft` (an unreadable box holds).
LIVE_WAIT_S = 1.0
#: How often the endpoint looks at its parent when no pidfd can watch it.
PARENT_POLL_S = 0.5
#: On Windows, how often the endpoint writes a blank line to learn that its reader is gone.
BLANK_LINE_S = 1.0
#: The longest `/report/session-end` waits for a report's settling: under Claude Code's
#: 30 second cap on one mod HTTP request.
SESSION_END_WAIT_S = 20.0
#: How many closed windows the endpoint remembers, to name a late entry's delivery.
CLOSED_KEPT = 64
#: How many ordered report answers are replayed when the runner lost an HTTP response.
REPORT_REPLIES_KEPT = 128
#: One long context ask waits this many milliseconds per HTTP request. Claude Code caps
#: one mod HTTP request at 30 seconds, so the runner polls before that cap.
CONTEXT_WAIT_MS = 20_000
#: The longest a Stop can take on the runner's path: the runner asks `/ask/stop` in one
#: mod HTTP request under the same 30 second cap, so the Stop bound and the runner's 1 s
#: margin stay 4 s under it.
STOP_CEILING_S = 25.0
#: The prompt of the turn a held steer opens. Claude Code sends the held note with the
#: session's next request, beside this prompt, so the prompt does not repeat its text.
HELD_PROMPT = ("A note came in as your last turn ended, after its last request, so it "
               "comes with this prompt. Read it and act on it.")


@dataclass
class _Window:
    """One plugin submit's window."""

    delivery: str
    #: The leg's word for the submit: `start` for an only-if-idle delivery, else
    #: `deliver`.
    kind: str
    #: The window nonce: random, 128 bits, minted at the hand-over.
    nonce: str = field(default_factory=lambda: secrets.token_hex(16))
    #: The endpoint admitted the window's prompt (`/gate/entry` passed it). From here the
    #: runner's bound no longer fails the window.
    admitted: bool = False
    opened_at: float = field(default_factory=time.monotonic)
    #: The turn held in the window: the last main-loop `turn.start` reported in it.
    held: str | None = None
    held_set: bool = False
    #: The delivery, for the window's submit line.
    spec: Delivery | None = None


@dataclass
class _Carry:
    """The carried turn the endpoint watches (the carry, in the module's doc)."""

    turn_id: str
    #: The monotonic time the runner or the transcript last moved.
    moved_at: float
    #: The transcript's modification time at the last read, or None when unread.
    mtime: float | None = None
    #: Whether the transcript's last record was read at `mtime`.
    judged: bool = False


@dataclass
class _ContextTask:
    """One context ask running once while the runner polls for its answer."""

    done: threading.Event = field(default_factory=threading.Event)
    context: str | None = None
    error: Exception | None = None
    #: What the prompt answer took (wake items, the old-code line), until the runner
    #: fetches it or abandons it.
    loan: AnswerLoan | None = None


class ClaudeHarness(Harness):
    """The Claude half of an endpoint: the runner's leg under the endpoint core."""

    name = "claude"
    can = frozenset({"deliver", "only-if-idle", "steer", "stop-handler", "clear", "exit",
                     "compact", "agents", "stop-shells", "guards", "after-tool", "usage",
                     "reply-text", "interactions",
                     "environ", "fork", "keep", "stale-agents"})
    #: What a runner adds to `can` when its `session` report names it (`leg.RUNNER_CAN`):
    #: an older runner does none of it, so a session it runs doesn't offer it.
    runner_can = frozenset(leg.RUNNER_CAN)
    live_wait_s = LIVE_WAIT_S
    stop_ceiling_s = STOP_CEILING_S
    guards_read_restarts = True

    @staticmethod
    def tool_points() -> dict[str, bool]:
        """The runner's `tool.call` hook: guards before `next`, after-tool after it."""
        return {"pre": True, "after": True}

    def __init__(self, out: BinaryIO, *, pid: int | None = None, cwd: str | None = None,
                 on_end=None, guards: GuardRunner | None = None,
                 seen_path: str | os.PathLike | None = None, watched: bool = True,
                 command_log: commandlog.CommandLog | None = None):
        self.pid = os.getppid() if pid is None else pid
        self.cwd = os.getcwd() if cwd is None else cwd
        #: The guard runner; made at `attach` with the endpoint's environment when None.
        self.guards = guards
        #: False in a session nobody attends: the runner `attach` makes leaves question
        #: mode out and refuses where the three guards can't check.
        self.watched = watched
        #: Where each table handed over is recorded; set at `attach` from the endpoint's
        #: environment when None.
        self.seen_path = None if seen_path is None else Path(seen_path)
        #: The command record's writer; made at `attach` from the endpoint's environment
        #: when None.
        self.command_log = command_log
        #: The file Claude writes the session's records to, once the runner names it or
        #: the lookup by session id finds it (the record path, in the module's doc).
        self.record_path: str | None = None
        #: The session id the lookup last looked for, so it looks once per id.
        self._looked_for: str | None = None
        self.mod_version: str | None = None
        #: The cancels the runner was handed and has not settled, by request id: the
        #: event its `cancel.done` sets, and its state then.
        self._cancels: dict[str, list] = {}
        #: Whether the runner was last told that a watch wants the reply stream.
        self._stream_told = False
        self._stream_lock = threading.Lock()
        self._lines = leg.LineWriter(out, on_broken=on_end)
        self._lock = threading.RLock()
        self._window: _Window | None = None
        self._pending: list[Delivery] = []
        self._last_seq = 0
        self._report_replies: OrderedDict[int, dict[str, Any]] = OrderedDict()
        #: The open permission prompts and questions, by the runner's ask id, as the
        #: endpoint recorded them (the asks, `_take_asks`).
        self._open_asks: dict[str, dict[str, Any]] = {}
        self._asks = itertools.count(1)
        self._live_lock = threading.Lock()
        self._live: dict[int, list] = {}
        self._context_ids = itertools.count(1)
        self._context_tasks: dict[int, _ContextTask] = {}
        self._typed = typed_commands.Runs({})
        self._typed_process: proc.ProcId | None = None
        self._commands: dict[str, CommandRequest] = {}
        self._clear_passed: str | None = None
        #: A `clear` with `stop_shells` past its SessionStart: its request id and the new
        #: session's id, which its `command.done` settles with.
        self._clear_effect: tuple[str, str | None] | None = None
        #: Delivery ids the gate refused, for a `drop` close.
        self._gate_refused: set[str] = set()
        #: Closed windows by nonce: (delivery, how it closed), to name a late entry.
        self._closed: OrderedDict[str, tuple[str, str]] = OrderedDict()
        #: The fork deliveries handed to the runner and not yet settled by a report.
        self._forks: set[str] = set()
        self.session_known = threading.Event()
        #: The monotonic clock the carry reads.
        self.clock = time.monotonic
        #: How often the carry's thread looks (`CARRY_TICK_S`).
        self.carry_tick_s = CARRY_TICK_S
        self._carry: _Carry | None = None
        self._ticker: threading.Thread | None = None
        self._closing = threading.Event()
        #: Set once this process raised `load`.
        self._loaded = False
        #: What the last `ready` said of a person at the prompt (`has_window`): its
        #: `is_interactive` when that is true or false, else None.
        self._interactive: bool | None = None
        #: Set once a `ready` that is not late was asked: only the first is bounded by
        #: `first_ready_wait_s` (the first line's `first_ready_wait_ms`).
        self._first_ready_asked = False
        #: The ids of the table last handed to the runner (`held_guards`), from the first
        #: line or a `guards` line, whichever went out later; None before any did.
        self._handed: tuple[str, ...] | None = None
        self.server: leg.LegServer | None = None

    # -- the leg ------------------------------------------------------------------------

    @property
    def broken(self) -> bool:
        return self._lines.broken

    def attach(self, endpoint) -> None:
        super().attach(endpoint)
        commands = typed_commands.load()
        if commands:
            self._typed_process = proc.identity(self.pid)
            self._typed = typed_commands.Runs(commands)
        if self.guards is None:
            self.guards = GuardRunner(self.name, env=endpoint.env, watched=self.watched)
        if self.seen_path is None:
            self.seen_path = guards_seen.record_path(endpoint.env)
        if self.guards.seen_path is None:
            self.guards.seen_path = self.seen_path
        if self.command_log is None:
            self.command_log = commandlog.CommandLog(commandlog.store_dir(endpoint.env))

    def serve(self, path: str) -> None:
        """Listen on `mod.sock` at `path`."""
        self.server = leg.LegServer(path, self.handle).start()
        os.chmod(path, 0o600)

    def first_line(self) -> bool:
        ep = self.endpoint
        table, health = load_table(self.guards)
        try:
            moxi_command = str(paths.script("moxi")) if modules.present("launcher") else None
        except FileNotFoundError:
            moxi_command = None
        commands = [
            {"name": name, "description": command.description, "argument_hint": command.argument_hint}
            for name, command in self._typed.commands.items()
        ]
        written = self._lines.write({
            "op": leg.LINE_HELLO, "leg": leg.LEG, "mod_sock": str(self.server.path),
            "stop_wait_ms": int(ep.stop_bound_s * 1000),
            "listen_wait_ms": int(ep.listen_wait_s * 1000),
            "first_ready_wait_ms": int(ep.first_ready_wait_s * 1000),
            "prompt_wait_ms": int(round(ep.prompt_wait_s * 1000)),
            "endpoint_version": ep.version, "pid": os.getpid(), "moxi_command": moxi_command,
            "stop_after_clear": leg.STOP_AFTER_CLEAR, "guards": table,
            "after_tool_wait_ms": int(ep.after_tool_wait_s * 1000),
            "floors": ep.gate_floors(), "after_tool_io": list(ep.after_tool_io),
            "typed_commands": commands,
            **health})
        if written:
            self._handed = table_ids(table)
        return written

    def handle(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        if path == leg.PATH_TYPED_COMMAND:
            return self._typed_command(body)
        self.endpoint.refresh_code()
        carry = self._carry                     # a runner report or ask moves its turn
        if carry is not None and path not in (
                leg.PATH_LIVE, leg.PATH_AGENTS, leg.PATH_RECENT):
            carry.moved_at = self.clock()
        if path == leg.PATH_REPORT:
            return self.report(body)
        if path in (leg.PATH_LIVE, leg.PATH_AGENTS, leg.PATH_RECENT, leg.PATH_REPLY):
            self._live_answer(body)
            return {}
        if path == leg.PATH_STOP:
            # The endpoint orders the report check, stop listeners and stop handler.
            return {"reason": self.endpoint.on_stop(_stop_facts(body))}
        if path == leg.PATH_CONTEXT:
            if "wait_ms" in body or "ask" in body:
                return self._context_answer(body)
            return {"context": self._context(body)}
        if path == leg.PATH_GUARD:
            return self._guard(body)
        if path == leg.PATH_AFTER_TOOL:
            return {"context": self._after_tool(body)}
        if path == leg.PATH_USAGE:
            usage = body.get("usage")
            if not isinstance(usage, dict):
                raise leg.BadRequest('needs "usage", an object')
            self.endpoint.usage(usage)
            return {}
        if path == leg.PATH_STEP:
            turn_id, text, tool = (_opt_str(body, "turn_id"), _opt_str(body, "text"),
                                   _opt_str(body, "tool"))
            if text is not None:
                self.endpoint.reply_text(turn_id, text)
            elif tool is not None:
                self.endpoint.reply_tool(turn_id, tool)
            else:
                raise leg.BadRequest('a step needs "text" or "tool", a string')
            return {}
        if path == leg.PATH_GATE_ENTRY:
            return self._gate_entry(body)
        if path == leg.PATH_GATE_COMMAND:
            return self._gate_command(body)
        if path == leg.PATH_RUN_LIMIT_REFUSED:
            run_limit_refused(body, session_id=self.endpoint.ledger.session_id,
                              env=self.endpoint.env)
            return {}
        if path == leg.PATH_SESSION_END:
            why = _opt_str(body, "reason") or "unknown"
            return {"settled": self.endpoint.settle_report(
                f"Claude Code's session ended ({why})", timeout_s=SESSION_END_WAIT_S)}
        if path == leg.PATH_PREVIOUS:
            return previous_programs()
        raise leg.BadRequest(f"no such path {path!r}")

    def _typed_command(self, body: dict[str, Any]) -> dict[str, Any]:
        if "request" in body:
            request = body["request"]
            if isinstance(request, bool) or not isinstance(request, int):
                raise leg.BadRequest('a typed command poll needs "request", a whole number')
            return self._typed.poll(request)
        name = _opt_str(body, "name")
        args = body.get("args")
        if name is None or name not in self._typed.commands or not isinstance(args, str):
            raise leg.BadRequest("a typed command needs a registered name and argument text")
        if body.get("origin") != "composer":
            raise leg.BadRequest("a typed command needs the terminal composer")
        session_id = self.endpoint.ledger.session_id
        process = self._typed_process
        if not session_id or body.get("session_id") != session_id or process is None:
            raise leg.BadRequest("a typed command needs the current Claude Code session")
        call = typed_commands.Call(args, session_id, process.pid, process.started,
                                   _opt_str(body, "cwd") or self.cwd, dict(self.endpoint.env))
        return {"request": self._typed.start(name, call)}

    def blank_line(self) -> bool:
        return self._lines.write_blank()

    def close(self) -> None:
        self._closing.set()
        if self.guards is not None:
            self.guards.close()
        if self.server is not None:
            try:
                self.server.close()
            except OSError:
                pass
            # A socket outside the endpoint's directory goes with the server; one inside
            # goes with the directory.
            with contextlib.suppress(OSError):
                os.unlink(self.server.path)

    # -- the core calls these -----------------------------------------------------------

    def has_window(self) -> bool | None:
        """Whether a person is at the prompt, as Claude Code said at the session's start
        and the runner passed on at the last `ready`: True or False, else None (no
        `ready` yet, or one that carried no boolean). Never read from `--headless`."""
        return self._interactive

    def held_guards(self) -> tuple[str, ...] | None:
        """The ids of the table the runner holds: the one this endpoint last wrote to it.
        Nothing is loaded or read for this."""
        return self._handed

    def live(self) -> Live:
        answer = self._ask_runner(leg.LINE_LIVE, "the live facts")
        agents, draft = answer.get("agents"), answer.get("draft")
        # `agents` null: the runner could not list the subagents. Unknown, which counts
        # as busy and never reads as 0. A list is the runner's entries, counted judged; an
        # integer is an older runner's own count, read unjudged.
        if (isinstance(agents, bool)
                or not (agents is None or isinstance(agents, (int, list)))
                or not isinstance(draft, bool)):
            raise OSError(f"the runner's live answer is malformed: {answer!r}")
        if isinstance(agents, list):
            agents = self._judged(agents).busy()
        # `box`: `draft` or `empty` when the runner read the box, null when it could not.
        # An older runner sends none, and its box reads as not read.
        box = answer.get("box")
        return Live(agents=agents, draft=draft, box=box if box in BOX_STATES else None)

    def agents(self) -> Agents:
        """The runner's `$.agent.list()`, read on this call; the states are mapped and the
        `waiting` subagents judged here (`claude_stale`). A list the runner could not
        read, or that came back malformed, is not complete."""
        answer = self._ask_runner(leg.LINE_AGENTS, "agents")
        return self._judged(answer.get("entries"))

    def recent_turns(self, count: int) -> tuple:
        """The session's last `count` turns from the runner's messages, each a
        `(prompt, answer)` pair, oldest first; none when it gives none."""
        answer = self._ask_runner(leg.LINE_RECENT, "recent turns", count=int(count))
        turns = answer.get("turns")
        if not isinstance(turns, list):
            return ()
        return tuple((str(t[0]), str(t[1])) for t in turns
                     if isinstance(t, (list, tuple)) and len(t) >= 2)

    def reply_text(self) -> str | None:
        """The main loop's visible assistant text in the current turn so far, from the
        runner's messages; None when there is none."""
        answer = self._ask_runner(leg.LINE_REPLY, "reply text")
        text = answer.get("text")
        return text if isinstance(text, str) and text else None

    def _busy_agents(self, agents: Any) -> bool:
        """What the gate read of the subagents keeps the session busy: its entries, judged,
        hold one pending, running or waiting, or could not be read whole; an older gate's
        count is above 0; or the gate could not read the list."""
        if isinstance(agents, list):
            count = self._judged(agents).busy()
            return count is None or count > 0
        return isinstance(agents, bool) or not isinstance(agents, int) or agents > 0

    def _judged(self, entries: Any) -> Agents:
        """The runner's or the gate's unmapped entries, mapped and judged. With no record
        path, the lookup by session id runs first (once per id); with none found, the list
        comes back `judged` False."""
        listed = agents_from_runner(entries, time.time())
        record_path = self.record_path
        judged = claude_stale.judge(listed, record_path)
        if judged.judged or record_path is not None:
            return judged
        found = self._look_up_record()
        return judged if found is None else claude_stale.judge(listed, found)

    def _look_up_record(self) -> str | None:
        """The session's record found by its id under Claude Code's folder, taken as the
        record path when exactly one file matches; None when the lookup ran for this id
        already, found none or several, or there is no id yet. Logs what it found once."""
        session_id = self.endpoint.ledger.session_id
        with self._lock:
            if not session_id or self._looked_for == session_id:
                return None
            self._looked_for = session_id
        found = find_record(session_id, self.endpoint.env)
        if len(found) != 1:
            log.warning("the runner named no transcript for session %s and %d records "
                        "under Claude Code's folder match its id; its waiting subagents "
                        "are not judged", session_id, len(found))
            return None
        with self._lock:
            if self.record_path is None:
                self.record_path = str(found[0])
            record_path = self.record_path
        log.info("the runner named no transcript for session %s; its record was found by "
                 "its id at %s", session_id, record_path)
        return record_path

    def floors_changed(self, values: dict[str, int]) -> None:
        """The core read a floor that changed: the runner gets the whole map."""
        self._lines.write({"op": leg.LINE_FLOORS, "rows": values})

    def _ask_runner(self, op: str, what: str, **extra: Any) -> dict:
        """Send the runner a line that asks for a live read and wait `LIVE_WAIT_S` for its
        answer. Raises when the line is closed, the answer is late or it names an error."""
        ask = next(self._asks)
        slot: list = [threading.Event(), None]
        with self._live_lock:
            self._live[ask] = slot
        try:
            if not self._lines.write({"op": op, "ask": ask, **extra}):
                raise OSError("the runner's line is closed")
            if not slot[0].wait(LIVE_WAIT_S):
                raise TimeoutError(f"the runner did not answer {what} within {LIVE_WAIT_S} s")
        finally:
            with self._live_lock:
                self._live.pop(ask, None)
        answer = slot[1] or {}
        if answer.get("error") is not None:
            raise OSError(f"the runner could not read {what}: {answer['error']}")
        return answer

    def submit(self, delivery: Delivery) -> None:
        with self._lock:
            self._pending.append(delivery)
        self._hand_next()

    def on_expired(self, delivery_id: str) -> None:
        """The core expired the delivery (`PENDING_TTL_S`): its window closes now, admitted
        or not, so it holds no turn and no later submit (the liveness bound, above)."""
        with self._lock:
            w = self._window
            if w is not None and w.delivery == delivery_id:
                log.warning("window of %s (%s) expired; it closes", delivery_id,
                            "admitted" if w.admitted else "not admitted")
                self._close(leg.END_FAIL, "expired: the submit never settled")
        self._hand_next()

    def append(self, delivery: Delivery) -> None:
        if not self._lines.write({"op": leg.LINE_APPEND, "delivery": delivery.id,
                                  "text": delivery.text}):
            raise OSError("the runner's line is closed")

    def fork(self, delivery: Delivery) -> None:
        """The runner spawns the fork, or gives a fork that answered its next round
        (`delivery.agent_id`), and reports the delivery's start and end (`fork.*`)."""
        with self._lock:
            self._forks.add(delivery.id)
        if delivery.agent_id is None:
            line = {"op": leg.LINE_FORK, "delivery": delivery.id, "text": delivery.text}
        else:
            line = {"op": leg.LINE_FORK_CONTINUE, "delivery": delivery.id,
                    "agent_id": delivery.agent_id, "text": delivery.text}
        if delivery.name:
            line["name"] = delivery.name
        if delivery.fresh:
            line["fresh"] = True
        if delivery.report is not None:
            line["drop_notice"] = True
        if delivery.tools:
            line["tool_list"] = list(delivery.tools)
        if delivery.model:
            line["model"] = delivery.model
        if delivery.round_timeout_s is not None:
            line["round_timeout_ms"] = max(1, round(delivery.round_timeout_s * 1000))
        if not self._lines.write(line):
            with self._lock:
                self._forks.discard(delivery.id)
            raise OSError("the runner's line is closed")

    def cancel_fork(self, delivery: Delivery) -> None:
        """Tell the runner to stop a fork whose invocation ended."""
        if delivery.agent_id is None:
            return
        if not self._lines.write({"op": leg.LINE_FORK_CANCEL,
                                  "delivery": delivery.id,
                                  "agent_id": delivery.agent_id}):
            raise OSError("the runner's line is closed")

    def cancel(self) -> str:
        """End the running main-loop turn and no other: `sent` once the runner aborted
        it, or when its word did not come within `CANCEL_WAIT_S` (the line went to it);
        `refused` when no turn is open, or the runner found that turn no longer running.
        The turn ends with its own `turn.complete`, `aborted`."""
        turn_id = self.endpoint.open_turn_id()
        if turn_id is None:
            return "refused"
        request = secrets.token_hex(8)
        slot: list = [threading.Event(), None]
        with self._lock:
            self._cancels[request] = slot
        try:
            if not self._lines.write({"op": leg.LINE_CANCEL, "request": request,
                                      "turn_id": turn_id}):
                return "refused"
            slot[0].wait(CANCEL_WAIT_S)
        finally:
            with self._lock:
                self._cancels.pop(request, None)
        return "refused" if slot[1] == "refused" else "sent"

    def stream_changed(self) -> None:
        """Tell the runner whether a watch wants the reply stream, when that changed
        since it was last told. Read and written under one lock, so the last line says
        the state as it is now."""
        with self._stream_lock:
            on = self.endpoint.streaming
            if on == self._stream_told or "reply-stream" not in self.can:
                return
            if self._lines.write({"op": leg.LINE_STREAM, "on": on}):
                self._stream_told = on

    def command(self, request: CommandRequest) -> None:
        with self._lock:
            self._commands[request.id] = request
        if self.command_log is not None:
            self.command_log.taken(request, self.endpoint.ledger.session_id)
        if not self._lines.write({"op": leg.LINE_COMMAND, "request": request.id,
                                  "name": request.name,
                                  "stop_shells": request.stop_shells}):
            raise OSError("the runner's line is closed")

    def on_command_settled(self, request: CommandRequest, result) -> None:
        if self.command_log is not None:
            self.command_log.settled(request, result, self.endpoint.ledger.session_id)

    # -- the window ---------------------------------------------------------------------

    def _hand_next(self) -> None:
        """Hand the runner the next pending submit, once no window is open. A delivery
        the core settled meanwhile (refused, expired) is skipped. The window opens under
        the lock; its line is written after the lock is let go."""
        while True:
            with self._lock:
                w = self._open_next()
                if w is None:
                    return
                d = w.spec
            line = {"op": leg.LINE_SUBMIT, "delivery": d.id, "kind": w.kind,
                    "text": HELD_PROMPT if d.kind == "steer" else d.text, "nonce": w.nonce}
            if d.kind == "steer":
                line["note"] = d.text
            if self._lines.write(line):
                return
            with self._lock:
                if self._window is not w:
                    return
                self._close(leg.END_FAIL, "the runner's line is closed")

    def _open_next(self) -> _Window | None:
        """Under the lock: open the window of the next pending submit still waiting, or
        None (a window is open, or nothing waits)."""
        while self._window is None and self._pending:
            d = self._pending.pop(0)
            if not self.endpoint.is_waiting(d.id):
                continue
            # The window counts as open from here, a few ms before the runner's call.
            w = self._window = _Window(d.id, "start" if d.only_if_idle else "deliver")
            w.spec = d
            return w
        return None

    def _close(self, end: str, reason: str | None) -> None:
        """Under the lock: the open window closes by `end`."""
        w, self._window = self._window, None
        if w is None:
            return
        self._closed[w.nonce] = (w.delivery, end)
        while len(self._closed) > CLOSED_KEPT:
            self._closed.popitem(last=False)
        ep = self.endpoint
        if end == leg.END_RESOLVE:
            if w.held_set:
                ep.turn_tied(w.held, w.delivery)
            else:
                ep.lost(w.delivery, f"{LOST_UNTIED}: the submit resolved with no turn "
                                    "started in its window")
        else:
            if w.held_set:
                ep.turn_released(w.held)
            if end == leg.END_DROP:
                # The reason the endpoint recorded stands; else the plugins' own code
                # (the gate's `gone`, the runner's `unsupported`); else another plugin's
                # drop, `dropped`.
                refused_by_gate = w.delivery in self._gate_refused
                if not refused_by_gate:
                    ep.on_refused(w.delivery, reason if reason in leg.GATE_CODES
                               else "dropped")
                log.info("submit %s dropped%s: %s", w.delivery,
                         " by the gate" if refused_by_gate else "", reason)
            elif end == leg.END_CARRIED:
                if not ep.on_steer_carried(w.delivery):
                    ep.lost(w.delivery, f"{LOST_UNTIED}: the runner submitted nothing, "
                                        "and no turn carried the delivery")
            else:
                ep.lost(w.delivery, f"{LOST_UNTIED}: the submit failed"
                                    + (f": {reason}" if reason else ""))
        self._gate_refused.discard(w.delivery)

    # -- reports ------------------------------------------------------------------------

    def report(self, body: dict[str, Any]) -> dict[str, Any]:
        kind = body.get("kind")
        if kind not in leg.REPORTS and kind != leg.R_RELAUNCH_ASKED:
            raise leg.BadRequest(f"unknown report kind {kind!r}")
        seq = body.get("seq")
        with self._lock:
            if isinstance(seq, int) and not isinstance(seq, bool):
                if seq <= self._last_seq:
                    return dict(self._report_replies.get(seq, {}))
                if seq > self._last_seq + 1 and self._window is not None:
                    log.warning("reports %d to %d from the runner were lost; the open "
                                "submit window fails", self._last_seq + 1, seq - 1)
                    self._close(leg.END_FAIL, "a report from the runner was lost")
                if seq > self._last_seq + 1:
                    # A lost `asks` may have changed the set; the runner sends it again.
                    self._take_asks([])
                self._last_seq = seq
            answer = self._apply(kind, body) or {}
            if isinstance(seq, int) and not isinstance(seq, bool):
                self._report_replies[seq] = answer
                self._report_replies.move_to_end(seq)
                while len(self._report_replies) > REPORT_REPLIES_KEPT:
                    self._report_replies.popitem(last=False)
        self._hand_next()                       # a report may have closed the window
        return dict(answer)

    def _apply(self, kind: str, body: dict[str, Any]) -> dict[str, Any] | None:
        ep = self.endpoint
        if kind == leg.R_SESSION:
            version = body.get("mod_version")
            if isinstance(version, str):
                self.mod_version = version
            runner_can = body.get("can")
            if isinstance(runner_can, list):
                self.can = type(self).can | (self.runner_can & set(runner_can))
            # Each load of the runner starts with its stream off: one loaded again is
            # told afresh whether a watch wants it.
            with self._stream_lock:
                self._stream_told = False
            threading.Thread(target=self.stream_changed, daemon=True,
                             name="moxi-turns-stream-told").start()
            # A runner loaded again in a running session sends the path its last ready
            # named; one never loaded again, or an older one, sends none.
            record_path = _opt_str(body, "transcript_path")
            if record_path is not None:
                self.record_path = record_path
            turn_id = _opt_str(body, "turn_id")
            if turn_id is not None and ep.turn_carried(turn_id):
                log.info("the runner carried turn %s across its reload; it is open", turn_id)
                self._carry = _Carry(turn_id, self.clock(), _mtime(self.record_path))
                if self._ticker is None:
                    self._ticker = threading.Thread(target=self._carry_loop, daemon=True,
                                                    name="moxi-turns-carry")
                    self._ticker.start()
            self._learn(_opt_str(body, "session_id"))
        elif kind == leg.R_TURN_START:
            turn_id = _opt_str(body, "turn_id")
            prompted = _opt_bool(body, "prompted")
            w = self._window
            if w is None:
                ep.turn_started(turn_id, prompted=prompted)
                return
            if w.held_set:
                ep.turn_released(w.held)   # only the last can be the delivery's
            ep.turn_started(turn_id, held=True, prompted=prompted)
            w.held, w.held_set = turn_id, True
        elif kind == leg.R_TURN_COMPLETE:
            # A turn with no final text ends with no answer (None), as on Codex.
            answer = body.get("answer")
            ep.turn_ended(_opt_str(body, "turn_id"), _outcome(body),
                          answer=answer if isinstance(answer, str) and answer else None,
                          error=_opt_str(body, "error"),
                          synthetic=_opt_bool(body, "synthetic") or False,
                          error_kind=_opt_str(body, "error_kind"),
                          resets_at=_resets_at(body))
        elif kind == leg.R_TURN_UNCARRIED:
            turn_id = _opt_str(body, "turn_id")
            if turn_id is None or not ep.end_carried(
                    turn_id, "the runner's session record no longer holds it"):
                log.info("turn.uncarried for %s, which is not the open carried turn; it "
                         "changes nothing", turn_id)
        elif kind == leg.R_SUBMIT_CLOSE:
            delivery, end = body.get("delivery"), body.get("end")
            if end not in leg.ENDS:
                raise leg.BadRequest(f"unknown submit end {end!r}")
            if self._window is None or self._window.delivery != delivery:
                log.info("submit %s settled (%s) after its window closed; it changes "
                         "nothing", delivery, end)
                return
            self._close(end, _opt_str(body, "reason"))
        elif kind == leg.R_SUBMIT_BOUND:
            delivery, w = body.get("delivery"), self._window
            if w is None or w.delivery != delivery:
                log.info("the bound of submit %s came after its window closed; it changes "
                         "nothing", delivery)
            elif w.admitted:
                log.info("the bound of submit %s came after its prompt was admitted; the "
                         "window waits for the settle", delivery)
            else:
                self._close(leg.END_FAIL, _opt_str(body, "reason") or "the runner's bound")
        elif kind == leg.R_APPEND_DONE:
            delivery = body.get("delivery")
            if isinstance(delivery, str):
                ep.on_steered(delivery)
        elif kind == leg.R_APPEND_FAILED:
            delivery = body.get("delivery")
            if isinstance(delivery, str):
                ep.on_refused(delivery, "idle")
        elif kind == leg.R_APPEND_HELD:
            delivery = body.get("delivery")
            if isinstance(delivery, str):
                ep.on_steer_held(delivery)
        elif kind == leg.R_COMMAND_DONE:
            self._command_done(body)
        elif kind == leg.R_CANCEL_DONE:
            slot = self._cancels.get(_opt_str(body, "request") or "")
            state = body.get("state")
            if slot is not None and state in leg.CANCEL_STATES:
                slot[1] = state
                slot[0].set()
            if state == "refused":
                log.info("the runner refused a cancel: %s", _opt_str(body, "reason"))
        elif kind in (leg.R_FORK_STARTED, leg.R_FORK_DONE, leg.R_FORK_RELEASED,
                      leg.R_FORK_LOST):
            return self._fork_report(kind, body)
        elif kind == leg.R_ASKS:
            asks = body.get("asks")
            if not isinstance(asks, list):
                raise leg.BadRequest("an asks report needs its list of asks")
            self._take_asks(asks)
        elif kind == leg.R_RELAUNCH_ASKED:
            session_id = _opt_str(body, "session_id")
            asked_at = _epoch_seconds(body.get("asked_at"))
            expires_at = _epoch_seconds(body.get("expires_at"))
            prompt_agent = body.get("prompt_agent")
            if (not session_id or asked_at is None or expires_at is None
                    or not isinstance(prompt_agent, bool) or body.get("origin") != "composer"):
                raise leg.BadRequest("a relaunch request needs a terminal origin, session id, "
                                     "times and prompt choice")
            if not asked_at <= time.time() < expires_at:
                return {"taken": False, "reason": "the command's wait ran out"}
            reason = ep.request_relaunch(session_id, asked_at=asked_at,
                                         prompt_agent=prompt_agent)
            return {"taken": reason is None, "reason": reason}

    def _take_asks(self, asks: list[Any]) -> None:
        """Under the lock: the runner's whole set of open asks. Each new id opens an
        interaction and each one gone closes, `how` `closed` and `by` null, since Claude
        Code doesn't say who answered. No listener is told of either: an ask here is
        answered in its own window. A record has no options and no schema, so Moxi can't
        answer it."""
        ep = self.endpoint
        now: dict[str, dict[str, Any]] = {}
        for one in asks:
            record = ask_record(one, ep.ledger.session_id)
            if record is not None and record["interaction"] not in now:
                now[record["interaction"]] = record
        for interaction, record in list(self._open_asks.items()):
            if interaction not in now:
                del self._open_asks[interaction]
                ep.interaction_closed({**record, "closed_at": time.time(), "how": "closed",
                                       "by": None}, tell=False)
        for interaction, record in now.items():
            if interaction not in self._open_asks:
                self._open_asks[interaction] = record
                ep.interaction_opened(record)

    def _fork_report(self, kind: str, body: dict[str, Any]) -> dict[str, Any]:
        """Under the lock: a `fork.*` report settles the fork delivery it names."""
        ep, delivery = self.endpoint, body.get("delivery")
        if kind == leg.R_FORK_RELEASED:
            if isinstance(delivery, str):
                ep.fork_released(delivery)
            return {}
        if not isinstance(delivery, str) or delivery not in self._forks:
            if kind == leg.R_FORK_LOST:
                agent_id = body.get("agent_id")
                if isinstance(agent_id, str) and agent_id:
                    ep.fork_agent_ended(agent_id)
                    return {}
            log.info("%s for %r, which is no open fork; it changes nothing", kind, delivery)
            return ({"fork": {"delivery": delivery, "decision": "retired"}}
                    if kind == leg.R_FORK_DONE else {})
        if kind == leg.R_FORK_STARTED:
            agent_id = body.get("agent_id")
            if not isinstance(agent_id, str) or not agent_id:
                raise leg.BadRequest('fork.started needs "agent_id", a non-empty string')
            ep.fork_started(delivery, agent_id)
            return {}
        self._forks.discard(delivery)
        if kind == leg.R_FORK_DONE:
            answer = body.get("answer")
            decision = ep.fork_ended(
                delivery, answer if isinstance(answer, str) and answer else None,
                outcome=_outcome(body), defer_retry=True)
            return {"fork": {"delivery": delivery, "decision": decision}}
        reason = _opt_str(body, "reason") or "the runner gave no reason"
        if not reason.startswith((LOST_DENIED, LOST_GONE)):
            reason = f"{LOST_GONE}: {reason}"
        ep.lost(delivery, reason)
        return {}

    def carry_tick(self) -> None:
        """One look at the carried turn: end it when the transcript shows it ended or the
        bound passed (the carry, in the module's doc)."""
        with self._lock:
            carry = self._carry
            if carry is None:
                return
            turn = self.endpoint.ledger.open
            if turn is None or not turn.carried or turn.turn_id != carry.turn_id:
                self._carry = None
                return
            now, path = self.clock(), self.record_path
            mtime = _mtime(path)
            if mtime != carry.mtime:
                carry.mtime, carry.moved_at, carry.judged = mtime, now, False
            quiet = now - carry.moved_at
            why = None
            if quiet >= CARRY_QUIET_S:
                why = (f"no word from the runner and no write to the transcript in "
                       f"{int(CARRY_QUIET_S)} s")
            elif path is not None and quiet >= CARRY_SETTLE_S and not carry.judged:
                carry.judged = True
                if claude_stale.ends_turn(path):
                    why = "the transcript's last record ends the turn"
            if why is None:
                return
            self._carry = None
            self.endpoint.end_carried(carry.turn_id, why)
        self._hand_next()

    def _carry_loop(self) -> None:
        while not self._closing.wait(self.carry_tick_s):
            try:
                self.carry_tick()
            except Exception:  # noqa: BLE001 - one failed look leaves the next
                log.exception("the look at the carried turn failed")
            with self._lock:
                if self._carry is None:
                    self._ticker = None
                    return

    def _learn(self, session_id: str | None) -> None:
        if not session_id:
            return
        if self.endpoint.learn_session(session_id):
            with self._lock:
                self._take_asks([])     # the old id's asks are no longer anyone's
        self.session_known.set()
        with self._lock:
            first, self._loaded = not self._loaded, True
        if first:
            self.endpoint.load()

    # -- asks ---------------------------------------------------------------------------

    def _live_answer(self, body: dict[str, Any]) -> None:
        with self._live_lock:
            slot = self._live.get(body.get("ask"))
        if slot is not None:
            slot[1] = body
            slot[0].set()

    def _context(self, body: dict[str, Any]) -> str | None:
        event = body.get("event")
        session_id = _opt_str(body, "session_id")
        if event == "ready":
            interactive = body.get("is_interactive")
            self._interactive = interactive if isinstance(interactive, bool) else None
            source = _opt_str(body, "source")
            record_path = _opt_str(body, "transcript_path")
            if record_path is not None:
                self.record_path = record_path
            self._learn(session_id)
            # The new table reaches the runner before the session's first call can.
            table, health = load_table(self.guards)
            if self._lines.write({"op": leg.LINE_GUARDS, "table": table, **health}):
                self._handed = table_ids(table)
            if source == "clear":
                self._clear_ran(session_id)
            late = body.get("late") is True
            with self._lock:
                first = not late and not self._first_ready_asked
                if first:
                    self._first_ready_asked = True
            context = self.endpoint.ready(
                source, session_id, late=late,
                wait_s=self.endpoint.first_ready_wait_s if first else None)
            notes = self.guards.take_notes()
            if notes:
                context = turns_listeners.JOIN.join([*([context] if context else []),
                                                     "\n".join(notes)])
            return context
        if event == "prompt":
            text = body.get("text")
            origin = _opt_str(body, "origin")
            opens = body.get("opens")
            return self.endpoint.prompt(text if isinstance(text, str) else None, origin,
                                        delivery_id=self._prompt_delivery(origin),
                                        opens=opens if isinstance(opens, bool) else None,
                                        answer_loan=True,
                                        submitted_at=_epoch_seconds(body.get("submitted_at")),
                                        submitted_session_id=session_id)
        raise leg.BadRequest(f"unknown context event {event!r}")

    def _context_answer(self, body: dict[str, Any]) -> dict[str, Any]:
        """Start one context ask or poll it, without holding one HTTP request too long."""
        ask = body.get("ask")
        if "cancel" in body:
            if body.get("cancel") is not True:
                raise leg.BadRequest('a context cancellation needs "cancel": true')
            if isinstance(ask, bool) or not isinstance(ask, int):
                raise leg.BadRequest('a context cancellation needs "ask", a whole number')
            with self._lock:
                task = self._context_tasks.pop(ask, None)
                loan = None if task is None else task.loan
                if task is not None:
                    task.loan = None
            if loan:
                self.endpoint.restore_wake_loan(loan)
            return {"cancelled": task is not None}
        if ask is None:
            ask = next(self._context_ids)
            task = _ContextTask()
            with self._lock:
                self._context_tasks[ask] = task

            abandon_ms = body.get("abandon_ms")
            if isinstance(abandon_ms, bool) or (abandon_ms is not None
                                                and (not isinstance(abandon_ms, int)
                                                     or abandon_ms < 0)):
                with self._lock:
                    self._context_tasks.pop(ask, None)
                raise leg.BadRequest('a context ask needs "abandon_ms", a non-negative '
                                     'whole number')

            if abandon_ms is not None:
                def abandon() -> None:
                    with self._lock:
                        if self._context_tasks.get(ask) is not task:
                            return
                        self._context_tasks.pop(ask, None)
                        loan = task.loan
                        task.loan = None
                    self.endpoint.restore_wake_loan(loan)

                timer = threading.Timer(abandon_ms / 1000, abandon)
                timer.daemon = True
                timer.start()

            def answer() -> None:
                try:
                    task.context = self._context(body)
                except Exception as exc:  # noqa: BLE001 -- returned on the polling request
                    task.error = exc
                finally:
                    task.loan = self.endpoint.detach_wake_loan()
                    with self._lock:
                        abandoned = self._context_tasks.get(ask) is not task
                        if abandoned:
                            loan = task.loan
                            task.loan = None
                        else:
                            loan = None
                    if loan:
                        self.endpoint.restore_wake_loan(loan)
                    task.done.set()

            threading.Thread(target=answer, daemon=True,
                             name=f"turns-context-{ask}").start()
        elif isinstance(ask, bool) or not isinstance(ask, int):
            raise leg.BadRequest('a context poll needs "ask", a whole number')
        else:
            with self._lock:
                task = self._context_tasks.get(ask)
            if task is None:
                raise leg.BadRequest(f"unknown context ask {ask}")
        wait_ms = body.get("wait_ms", 0)
        if isinstance(wait_ms, bool) or not isinstance(wait_ms, int) or wait_ms < 0:
            raise leg.BadRequest('a context ask needs "wait_ms", a non-negative whole number')
        task.done.wait(min(wait_ms, CONTEXT_WAIT_MS) / 1000)
        if not task.done.is_set():
            return {"ask": ask, "pending": True}
        with self._lock:
            self._context_tasks.pop(ask, None)
            loan = task.loan
            task.loan = None
        if task.error is not None:
            self.endpoint.restore_wake_loan(loan)
            raise task.error
        self.endpoint.accept_wake_loan(loan)
        return {"context": task.context}

    def _prompt_delivery(self, origin: str | None) -> str | None:
        """The delivery a prompt with `origin` is: the open window's, once the gate
        admitted its prompt, for a prompt with no origin (the runner's own submits reach
        the ask with none). A prompt with an origin is never a delivery."""
        if origin is not None:
            return None
        with self._lock:
            w = self._window
            return w.delivery if w is not None and w.admitted else None

    def _guard(self, body: dict[str, Any]) -> dict[str, Any]:
        """`/ask/guard`: judge one tool call, or at `step` `ask` one permission ask, by the
        guards the runner names. Holds this request's thread until the largest named
        deadline at most."""
        ep = self.endpoint
        tc, ids, step = guard_ask(body, session_id=ep.ledger.session_id,
                                  record_path=self.record_path, env=ep.env,
                                  launch_cwd=self.cwd,
                                  turn_started_at=ep.turn_started_at(),
                                  limit_start=ep.limit_started_at)
        return self.guards.ask(tc, ids, step).to_leg()

    def _after_tool(self, body: dict[str, Any]) -> str | None:
        """`/ask/after-tool`: ask the rows the runner names about one call that ran.
        Holds this request's thread for `after_tool.wait_ms` at most."""
        return after_tool_ask(self.endpoint, body)

    def _gate_entry(self, body: dict[str, Any]) -> dict[str, Any]:
        """The gate asks for a runner prompt as it enters. Under the lock
        that applies the runner's reports, so the ask and the bound's report are decided
        in the order they arrive. The answer is recorded before it is sent."""
        nonce = body.get("nonce")
        if not isinstance(nonce, str) or not nonce:
            raise leg.BadRequest('needs "nonce"')
        ep = self.endpoint
        busy = self._busy_agents(body.get("agents"))   # judged outside the lock
        with self._lock:
            w = self._window
            if w is None or w.nonce != nonce or w.admitted:
                if w is not None and w.nonce == nonce:
                    what = f"window of {w.delivery} admitted already"
                elif nonce in self._closed:
                    delivery, end = self._closed[nonce]
                    what = f"window of {delivery} closed by {end}; its answer stands"
                else:
                    what = "a nonce this endpoint never minted (an earlier endpoint's?)"
                log.warning("late entry: a runner prompt for a %s; dropped", what)
                return _drop(leg.LATE, None)
            reason = ep.entering(w.delivery)
            if reason is None and not ep.is_waiting(w.delivery):
                reason = "gone"           # the core settled it meanwhile
            spec = w.spec
            if reason is None and spec is not None and spec.only_if_idle:
                if spec.refuse_draft and body.get("draft") is not False:
                    reason = "draft"      # a draft, or a box the gate could not read
                elif spec.refuse_agents and busy:
                    reason = "busy-agents"
                if reason is not None:
                    ep.on_refused(w.delivery, reason)
            if reason is not None:
                self._gate_refused.add(w.delivery)
                log.info("entry of %s refused: %s", w.delivery, reason)
                return _drop(reason, w.kind)
            w.admitted = True
            log.info("entry of %s admitted", w.delivery)
        return {"verdict": "pass"}

    def _gate_command(self, body: dict[str, Any]) -> dict[str, Any]:
        request_id = body.get("request")
        ep = self.endpoint
        busy = self._busy_agents(body.get("agents"))
        with self._lock:
            request = self._commands.get(request_id) if isinstance(request_id, str) else None
        if request is None:
            reason = "unknown"
        else:
            reason = ep.command_entering(request.id)
            if reason is None:
                if body.get("draft") is not False:
                    reason = "draft"
                elif busy:
                    reason = "busy-agents"
                if reason is not None:
                    ep.command_settled(request.id, Refused(reason))
        if reason is not None:
            return {"verdict": "drop", "reason": reason,
                    "text": f"moxi-turns-gate: /{request.name if request else '?'} was "
                            f"refused ({reason})"}
        # The decision is recorded before the gate passes it.
        # A compaction settles at its Ready, the core's rule.
        if request.name == "exit":
            ep.command_settled(request.id, Passed())
        elif request.name == "clear":
            with self._lock:
                self._clear_passed = request.id
        return {"verdict": "pass"}

    def _clear_ran(self, new_session_id: str | None) -> None:
        """The SessionStart of a `clear` the gate passed: a plain one settles `ran` here;
        one with `stop_shells` has taken effect, and settles at its `command.done`."""
        with self._lock:
            request_id, self._clear_passed = self._clear_passed, None
            request = self._commands.get(request_id) if request_id is not None else None
            if request is not None and request.stop_shells:
                self._clear_effect = (request.id, new_session_id)
        if request_id is None:
            return
        if request is not None and request.stop_shells:
            self.endpoint.command_took_effect(request_id)
        else:
            self.endpoint.command_settled(request_id, Ran(new_session_id))

    def _command_done(self, body: dict[str, Any]) -> None:
        request_id, state = body.get("request"), body.get("state")
        with self._lock:
            request = self._commands.pop(request_id, None) if isinstance(request_id,
                                                                        str) else None
        if request is None:
            return
        reason = _opt_str(body, "reason") or state or "unknown"
        ep = self.endpoint
        with self._lock:
            effect, self._clear_effect = self._clear_effect, None
            if effect is not None and effect[0] != request.id:
                self._clear_effect, effect = effect, None
            if self._clear_passed == request.id:
                self._clear_passed = None
        if state == "ran":
            shells = _shells(body.get("shells")) if request.stop_shells else None
            if request.name == "clear":
                new_id = _opt_str(body, "new_session_id") or (effect[1] if effect else None)
                self._learn(new_id)
                new_id = new_id or ep.ledger.session_id
                if request.stop_shells:
                    ep.command_ran(request.id, new_session_id=new_id, shells=shells)
                else:
                    ep.command_settled(request.id, Ran(new_id))
            elif request.name == "compact":
                ep.command_ran(request.id, shells=shells)
            else:
                ep.command_settled(request.id, Passed())
        elif state == "refused" and reason in COMMAND_REFUSALS:
            ep.command_settled(request.id, Refused(reason))
        elif state == "refused":
            # The plugins' own word (the gate's `gone`: it could not reach this endpoint
            # in time) is no refusal the contract names: the command did not run.
            ep.command_settled(request.id, Failed(f"the gate withdrew it: {reason}"))
        else:
            ep.command_settled(request.id, Failed(reason))


def load_table(guards: GuardRunner) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load `guards`' table again and record its facts (`guards.seen`): what is configured
    on. Returns the table in the leg's form and the fields that ride with it: `guards_ok`,
    whether turns' config read, and `stand_in`, the facts whose stand-ins apply. A table
    made while turns' config didn't read is not recorded: nothing says what the list
    holds, and the record before it stands. Never raises for the record."""
    table = guards.reload()
    guards.record_facts()
    return table, {"guards_ok": guards.config_ok, "stand_in": list(guards.stand_in)}


def table_ids(table: list[dict[str, Any]]) -> tuple[str, ...]:
    """The ids of a table in the leg's form, in its order."""
    return tuple(entry["id"] for entry in table if isinstance(entry.get("id"), str))


def run_limit_refused(body: dict[str, Any], *, session_id: str | None,
                      env: Mapping[str, str] | None) -> None:
    """A `/run-limit/refused` from the runner: mark the session (`session_id`, else the
    body's) as refused for its run limit (`run_limit.mark_refused`). Raises `BadRequest`
    for a body naming no session when the endpoint knows none."""
    from . import run_limit

    session = session_id or _opt_str(body, "session_id")
    if session is None:
        raise leg.BadRequest('needs "session_id", a string')
    run_limit.mark_refused("claude", session, env=env)


def after_tool_ask(endpoint, body: dict[str, Any]) -> str | None:
    """An `/ask/after-tool` body asked of `endpoint`'s rows (`Endpoint.after_tool`): the
    rows' joined text, or None. Raises `leg.BadRequest` for a body that is not an ask."""
    call, rows = body.get("call"), body.get("rows")
    if not isinstance(call, dict) or not isinstance(call.get("tool"), str) \
            or not call["tool"]:
        raise leg.BadRequest('needs "call" with a "tool"')
    if rows is not None and (not isinstance(rows, list)
                             or not all(isinstance(i, str) for i in rows)):
        raise leg.BadRequest('"rows" must be a list of row ids')
    is_error = call.get("is_error")
    tool_input = call.get("tool_input")
    return endpoint.after_tool(
        call["tool"], tool_use_id=_opt_str(call, "tool_use_id"),
        agent_id=_opt_str(call, "agentId"),
        is_error=is_error if isinstance(is_error, bool) else None, rows=rows,
        tool_input=tool_input if isinstance(tool_input, dict) else None,
        tool_response=call.get("tool_response"),
        tool_io_dropped=call.get("tool_io_dropped") is True)


def guard_ask(body: dict[str, Any], *, session_id: str | None, record_path: str | None,
              env: dict[str, str], launch_cwd: str,
              turn_started_at: float | None = None,
              limit_start: Callable[[], float | None] | None = None,
              harness: str = "claude") -> tuple[ToolCall, list[str], str]:
    """An `/ask/guard` body as `harness`'s call to judge, the guard ids named, and the
    step. The call's `transcript_path` is its record path, else `record_path`. The call
    runs in its `cwd` when that is an absolute path, else in `launch_cwd`: a shell `cd`
    moves the first and never the second. `limit_start` reads when the run limit's seconds
    last started again (`ToolCall.limit_start`). Raises `leg.BadRequest` for a body that is not
    an ask."""
    call, ids = body.get("call"), body.get("guards")
    if not isinstance(call, dict) or not isinstance(call.get("tool"), str) \
            or not call["tool"]:
        raise leg.BadRequest('needs "call" with a "tool"')
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise leg.BadRequest('needs "guards", a list of guard ids')
    given = call.get("input")
    if given is not None and not isinstance(given, dict):
        raise leg.BadRequest('"input" must be an object')
    step = body.get("step", "call")
    if step not in ("call", "ask"):
        raise leg.BadRequest('"step" must be "call" or "ask"')
    record_path = _opt_str(call, "transcript_path") or record_path
    mode = _opt_str(call, "permission_mode") if step == "ask" else None
    cwd = _opt_str(call, "cwd")
    tc = ToolCall(harness, session_id, _opt_str(call, "agentId"), call["tool"],
                  _opt_str(call, "tool_use_id"), dict(given or {}),
                  cwd if cwd is not None and os.path.isabs(cwd) else launch_cwd,
                  record_path, env, prompts_of(call.get("prompts")), mode,
                  turn_started_at,
                  limit_started_at=limit_start() if limit_start is not None else None,
                  limit_start=limit_start)
    return tc, ids, step


def _drop(reason: str, kind: str | None) -> dict[str, Any]:
    """A `/gate/entry` drop: the reason, and the one line the person sees, which the runner
    reads the reason back from."""
    what = {"start": "the start was refused", "deliver": "the delivery was refused"}.get(
        kind or "", "a late prompt was dropped")
    return {"verdict": "drop", "reason": reason, "text": f"moxi-turns-gate: {what} ({reason})"}


def _shells(value: Any) -> Shells:
    """The runner's report of a shell stop. One turns cannot read is a list it cannot
    vouch for: nothing named, the unnamed entry left."""
    unnamed = LeftShell(None, SHELL_UNLISTED)
    try:
        if not isinstance(value, dict):
            raise ValueError("not an object")
        stopped, left, complete = value.get("stopped"), value.get("left"), value.get("complete")
        if not isinstance(complete, bool):
            raise ValueError("complete is not a bool")
        if not isinstance(stopped, list) or not all(isinstance(i, str) for i in stopped):
            raise ValueError("stopped is not a list of ids")
        if not isinstance(left, list):
            raise ValueError("left is not a list")
        entries = []
        for e in left:
            if (not isinstance(e, dict) or not isinstance(e.get("why"), str)
                    or not (e.get("id") is None or isinstance(e.get("id"), str))):
                raise ValueError(f"a left entry is malformed: {e!r}")
            entries.append(LeftShell(e.get("id"), e["why"]))
    except ValueError as exc:
        log.warning("the runner's shell report cannot be read (%s): %r", exc, value)
        return Shells((), (unnamed,), complete=False)
    if not complete and unnamed not in entries:
        entries.append(unnamed)
    return Shells(tuple(stopped), tuple(entries), complete)


#: Claude Code's agent statuses (`AgentStatus`) as turns' states.
CLAUDE_STATES = {"pending": "pending", "running": "running", "waiting": "waiting",
                 "idle": "idle", "completed": "done", "failed": "failed",
                 "killed": "stopped"}
#: The statuses that are a final notice.
CLAUDE_FINAL = frozenset({"completed", "failed", "killed"})
#: The agent type Claude Code lists a fork of the main loop as.
FORK_TYPE = "fork"


def agents_from_runner(entries: Any, at: float) -> Agents:
    """The runner's unmapped `$.agent.list()` entries as `Agents`. Null is a list the runner
    could not read; an entry with no id makes the list not complete, never shorter. A
    status turns does not know reads `unknown`, with no notice to call final. An entry of
    type `fork` is a fork of the main loop (`Agent.is_fork`)."""
    if not isinstance(entries, list):
        return Agents((), complete=False, at=at)
    out: list[Agent] = []
    complete = True
    for raw in entries:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) \
                or not raw["id"]:
            complete = False
            continue
        status = raw.get("status")
        state = CLAUDE_STATES.get(status, "unknown") if isinstance(status, str) else "unknown"
        final = (status in CLAUDE_FINAL) if state != "unknown" else None
        teammate = isinstance(raw.get("teammateId"), str) or raw.get("type") == "teammate"
        out.append(Agent(raw["id"], "teammate" if teammate else "subagent", state, final,
                         _opt_str(raw, "description"), _opt_str(raw, "parentId"),
                         is_fork=raw.get("type") == FORK_TYPE))
    return Agents(tuple(out), complete, at)


#: The kinds of an ask the runner reports.
ASK_KINDS = ("permission", "question")
#: The longest an ask's title or input text runs, in characters, as the runner cuts them.
ASK_TEXT_MAX_CHARS = 8000


def ask_record(one: Any, session_id: str | None) -> dict[str, Any] | None:
    """The interaction record of one ask of an `asks` report, or None for one that isn't
    one. The shape is an ACP interaction's, with no options and no schema."""
    if not isinstance(one, dict):
        return None
    interaction, kind, title = one.get("ask"), one.get("kind"), one.get("title")
    if not isinstance(interaction, str) or not interaction or kind not in ASK_KINDS:
        return None
    detail = one.get("detail") if isinstance(one.get("detail"), dict) else {}
    raw = detail.get("rawInput")
    if isinstance(raw, str):
        raw = raw[:ASK_TEXT_MAX_CHARS]
    elif raw is not None and len(json.dumps(raw, default=str)) > ASK_TEXT_MAX_CHARS:
        raw = json.dumps(raw, default=str)[:ASK_TEXT_MAX_CHARS]
    opened_at = one.get("opened_at")
    return {
        "interaction": f"claude:{interaction}",
        "session_id": session_id,
        "agent_id": _opt_str(one, "agent_id"),
        "kind": kind,
        "title": title[:ASK_TEXT_MAX_CHARS] if isinstance(title, str) and title else str(kind),
        "detail": {"kind": _opt_str(detail, "kind"), "rawInput": raw},
        "options": [],
        "schema": None,
        "turn_id": None,
        "opened_at": float(opened_at) if isinstance(opened_at, (int, float))
        and not isinstance(opened_at, bool) else time.time(),
        "closed_at": None,
        "how": None,
        "by": None,
    }


def find_record(session_id: str, env: Mapping[str, str] | None = None) -> list[Path]:
    """Every file `<Claude Code's folder>/projects/<folder>/<session_id>.jsonl`, the folder
    `moxi.paths.claude_home` places from `env`. Empty when the folder can't be placed or
    read, or the id could name a path of its own."""
    name = f"{session_id}.jsonl"
    if Path(name).name != name or name.startswith("."):
        return []
    try:
        projects_dir = paths.claude_home(env) / "projects"
        project_dirs = sorted(projects_dir.iterdir())
    except (LookupError, OSError):
        return []
    found: list[Path] = []
    for project_dir in project_dirs:
        candidate = project_dir / name
        try:
            if candidate.is_file():
                found.append(candidate)
        except OSError:
            continue
    return found


def _mtime(path: str | None) -> float | None:
    """The modification time of the file at `path`, or None with no path or no file."""
    if path is None:
        return None
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


#: The modules `/previous` reads through, as `/ask/previous` names them.
PREVIOUS_MODULES = ("launcher", "memory", "sessions")


def previous_programs() -> dict[str, Any]:
    """`/ask/previous`'s answer: the absolute Moxi command when the sessions module is
    installed, else None, and whether each of `PREVIOUS_MODULES` is installed. It runs
    nothing."""
    answer: dict[str, Any] = {name: modules.present(name) for name in PREVIOUS_MODULES}
    try:
        answer["moxi_command"] = str(paths.script("moxi")) if answer["sessions"] else None
    except FileNotFoundError:
        answer["moxi_command"] = None
    return answer


def _opt_str(body: dict[str, Any], key: str) -> str | None:
    value = body.get(key)
    return value if isinstance(value, str) and value else None


def _opt_bool(body: dict[str, Any], key: str) -> bool | None:
    value = body.get(key)
    return value if isinstance(value, bool) else None


def _epoch_seconds(value: object) -> float | None:
    if type(value) in (int, float) and 0 < value < float("inf"):
        return float(value)
    return None


def _outcome(body: dict[str, Any]) -> str:
    if body.get("is_aborted") is True:
        return "aborted"
    reason = body.get("reason")
    return reason if reason in OUTCOMES else "error"


def _resets_at(body: dict[str, Any]) -> float | None:
    """A report's `resets_at`: ISO 8601 or Unix seconds, as Unix seconds."""
    value = body.get("resets_at")
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and value:
        try:
            from datetime import datetime

            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _stop_facts(body: dict[str, Any]) -> StopFacts:
    tasks = body.get("task_types")
    crons = body.get("crons")
    active = body.get("stop_hook_active")
    return StopFacts(
        turn_id=_opt_str(body, "turn_id"), session_id=_opt_str(body, "session_id"),
        stop_hook_active=active if isinstance(active, bool) else None,
        task_types=tuple(t for t in tasks if isinstance(t, str))
        if isinstance(tasks, list) else None,
        crons=crons if isinstance(crons, int) and not isinstance(crons, bool) else None)


# -- a host's run ------------------------------------------------------------------------


def hosted(env: Mapping[str, str], ppid: int) -> bool:
    """Whether the Claude Code at `ppid` is a run of the host `env` names
    (`CLAUDE_HOST_ENV`): its parent is that host's pid. A Claude Code a run starts in turn
    reads False, as does a stamp that is not a pid."""
    from moxi import proc as moxi_proc

    from .claude_host import CLAUDE_HOST_ENV

    stamp = env.get(CLAUDE_HOST_ENV, "")
    if not stamp.isdecimal() or int(stamp) <= 0:
        return False
    return moxi_proc.parent(ppid) == int(stamp)


class GuardsOnly:
    """The endpoint of a host's run: the guards' half alone.

    It loads the guards that are on once, at its first line, with nobody watching, and
    answers `/ask/guard` on `mod.sock`. A `/report` is answered in sequence order and
    records the session id from `session` and the open main turn's id and start time from
    `turn.start` and `turn.complete`, which the guards' calls carry. A context, Stop or
    after-tool ask is answered with nothing to add, and a usage report or the runner's
    `/live`, `/agents` and `/recent` answers are taken and dropped; the gate's paths are
    refused. With no `guards` given it makes its runner with `watched` false."""

    name = ClaudeHarness.name

    def __init__(self, out: BinaryIO, *, env: dict[str, str] | None = None,
                 cwd: str | None = None, guards: GuardRunner | None = None,
                 seen_path: str | os.PathLike | None = None, on_end=None):
        self.env: dict[str, str] = dict(os.environ if env is None else env)
        self.cwd = os.getcwd() if cwd is None else cwd
        self.guards = guards if guards is not None \
            else GuardRunner(self.name, env=self.env, watched=False)
        if seen_path is not None:
            self.guards.seen_path = Path(seen_path)
        elif self.guards.seen_path is None:
            self.guards.seen_path = guards_seen.record_path(self.env)
        #: The session's id, once a `session` report names it.
        self.session_id: str | None = None
        #: The open main turn's id, while one was reported.
        self.turn_id: str | None = None
        #: The wall-clock start of the open main turn, while one was reported.
        self.turn_started_at: float | None = None
        self._lock = threading.Lock()
        self._last_seq = 0
        self.server: leg.LegServer | None = None
        #: The directory `mod.sock` was made in by `make_dir`, removed at `close`.
        self.endpoint_dir: Path | None = None
        #: On Windows, the hold on the directory's `protocol.life_lock`, from `make_dir`
        #: until `close` has removed the directory.
        self._life: contextlib.ExitStack | None = None
        self._lines = leg.LineWriter(out, on_broken=on_end)

    def make_dir(self) -> Path:
        """Make a directory of its own (0700) under version 2's root, named as an
        endpoint's: it holds no `hello.json`, so no caller finds it. On Windows both are
        made as `Endpoint.prepare` makes them, its life lock held first."""
        from moxi.paths import Layout

        from . import config as turns_config
        from . import protocol

        root = protocol.v2_root(Layout(turns_config.MODULE).runtime_dir(self.env,
                                                                        create=True))
        endpoint_dir = root / protocol.endpoint_name(self.name, secrets.token_hex(6))
        if sys.platform == "win32":
            from moxi import files

            protocol.private_real_dir(root)
            life = contextlib.ExitStack()
            life.enter_context(files.lock(protocol.life_lock(endpoint_dir), timeout_s=0))
            self._life = life
            files.private_dir(endpoint_dir)
            self.endpoint_dir = endpoint_dir
            return endpoint_dir
        root.mkdir(mode=0o700, exist_ok=True)
        with contextlib.suppress(OSError):
            os.chmod(root, 0o700)
        endpoint_dir.mkdir(mode=0o700)
        os.chmod(endpoint_dir, 0o700)
        self.endpoint_dir = endpoint_dir
        return endpoint_dir

    def serve(self, path: str) -> None:
        """Listen on `mod.sock` at `path`."""
        self.server = leg.LegServer(path, self.handle).start()
        os.chmod(path, 0o600)

    def first_line(self) -> bool:
        from .endpoint import package_version

        table, health = load_table(self.guards)
        return self._lines.write({
            "op": leg.LINE_HELLO, "leg": leg.LEG, "mod_sock": str(self.server.path),
            "endpoint_version": package_version(), "pid": os.getpid(), "guards": table,
            **health})

    def handle(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        if path == leg.PATH_GUARD:
            with self._lock:
                session_id = self.session_id
                turn_started_at = self.turn_started_at
            tc, ids, step = guard_ask(body, session_id=session_id, record_path=None,
                                      env=self.env, launch_cwd=self.cwd,
                                      turn_started_at=turn_started_at)
            return self.guards.ask(tc, ids, step).to_leg()
        if path == leg.PATH_REPORT:
            self._report(body)
            return {}
        if path == leg.PATH_RUN_LIMIT_REFUSED:
            with self._lock:
                session_id = self.session_id
            run_limit_refused(body, session_id=session_id, env=self.env)
            return {}
        if path in (leg.PATH_CONTEXT, leg.PATH_AFTER_TOOL):
            return {"context": None}
        if path == leg.PATH_STOP:
            return {"reason": None}
        if path in (leg.PATH_USAGE, leg.PATH_LIVE, leg.PATH_AGENTS, leg.PATH_RECENT,
                    leg.PATH_STEP):
            return {}
        if path == leg.PATH_SESSION_END:
            return {"settled": True}
        raise leg.BadRequest(f"{path} is not served by a host's run's endpoint")

    def blank_line(self) -> bool:
        return self._lines.write_blank()

    def _report(self, body: dict[str, Any]) -> None:
        kind = body.get("kind")
        seq = body.get("seq")
        with self._lock:
            if isinstance(seq, int) and not isinstance(seq, bool):
                if seq <= self._last_seq:
                    return
                self._last_seq = seq
            if kind == leg.R_SESSION:
                self.session_id = _opt_str(body, "session_id") or self.session_id
            elif kind == leg.R_TURN_START:
                turn_id = _opt_str(body, "turn_id")
                if turn_id is None or turn_id != self.turn_id \
                        or self.turn_started_at is None:
                    self.turn_id = turn_id
                    self.turn_started_at = time.time()
            elif kind == leg.R_TURN_COMPLETE:
                turn_id = _opt_str(body, "turn_id")
                if turn_id is None or self.turn_id is None or turn_id == self.turn_id:
                    self.turn_id = None
                    self.turn_started_at = None

    def close(self) -> None:
        self.guards.close()
        if self.server is not None:
            with contextlib.suppress(OSError):
                self.server.close()
            with contextlib.suppress(OSError):
                os.unlink(self.server.path)
        from . import protocol

        if self.endpoint_dir is not None:
            protocol.remove_endpoint_dir(self.endpoint_dir)
        life, self._life = self._life, None
        if life is not None:
            life.close()
            if self.endpoint_dir is not None and not os.path.lexists(self.endpoint_dir):
                protocol.remove_free_lock(str(protocol.life_lock(self.endpoint_dir)))


# -- the process ------------------------------------------------------------------------


class Life:
    """What ends the endpoint: its SIGTERM, an EPIPE on its stdout, a change of parent;
    on Windows, the end of the Claude Code process and a blank line nobody reads."""

    def __init__(self):
        self.ended = threading.Event()
        self.reason: str | None = None
        self._lock = threading.Lock()

    def end(self, reason: str) -> None:
        with self._lock:
            if self.reason is None:
                self.reason = reason
        self.ended.set()

    def wait(self, *events: threading.Event) -> None:
        """Until the end, or one of `events` is set. Wakes often, so a signal's handler
        runs promptly on the main thread."""
        while not self.ended.is_set() and not any(e.is_set() for e in events):
            self.ended.wait(0.2)

    def watch_parent(self, ppid: int) -> threading.Thread:
        thread = threading.Thread(target=self._watch_parent, args=(ppid,), daemon=True,
                                  name="turns-claude-parent")
        thread.start()
        return thread

    def _watch_parent(self, ppid: int) -> None:
        fd = None
        try:
            fd = os.pidfd_open(ppid)
        except (AttributeError, OSError):
            fd = None
        poller = None
        if fd is not None:
            poller = select.poll()
            poller.register(fd, select.POLLIN)
        try:
            while not self.ended.is_set():
                if os.getppid() != ppid:
                    self.end(f"the endpoint's parent {ppid} is gone (now {os.getppid()})")
                    return
                if poller is not None:
                    if poller.poll(int(PARENT_POLL_S * 1000)):
                        self.end(f"the endpoint's parent {ppid} ended")
                        return
                else:
                    time.sleep(PARENT_POLL_S)
        finally:
            if fd is not None:
                os.close(fd)


    def watch_process(self, handle) -> threading.Thread:
        """End when the process `handle` (a `moxi.proc.Handle`) holds ends."""
        thread = threading.Thread(target=self._watch_process, args=(handle,), daemon=True,
                                  name="turns-claude-process")
        thread.start()
        return thread

    def _watch_process(self, handle) -> None:
        try:
            while not self.ended.is_set():
                if handle.wait(PARENT_POLL_S):
                    self.end(f"Claude Code's process {handle.pid} ended")
                    return
        finally:
            handle.close()

    def write_blanks(self, harness) -> threading.Thread:
        """Write a blank line through `harness` each `BLANK_LINE_S` until the end; one
        that fails ends the endpoint, through the writer's `on_broken`."""
        def beat() -> None:
            while not self.ended.wait(BLANK_LINE_S):
                if not harness.blank_line():
                    return

        thread = threading.Thread(target=beat, daemon=True, name="turns-claude-blank")
        thread.start()
        return thread


def session_process(claude_pid: int | None) -> tuple[int, Any]:
    """The session's process: Claude Code's, `claude_pid`, while a process of that pid
    runs, else the endpoint's parent, logged. On Windows also a `moxi.proc.Handle` on it,
    taken with its start time so a reused pid never stands in (None where none can be
    taken); elsewhere None, since the parent watch reads a change of parent."""
    from moxi import proc as moxi_proc

    windows = sys.platform == "win32"
    for pid in (claude_pid, os.getppid()):
        if pid is None:
            if windows:
                log.info("no --claude-pid: the endpoint's parent stands for Claude Code")
            continue
        if not windows:
            return pid, None
        try:
            found = moxi_proc.identity(pid)
            if found is None:
                raise ProcessLookupError(f"no process {pid}")
            return pid, moxi_proc.Handle.open(pid, found)
        except OSError as exc:
            log.warning("cannot watch process %s (%s)%s", pid, exc,
                        "; the endpoint's parent stands for Claude Code"
                        if pid == claude_pid else "")
    return os.getppid(), None


def _sweep_once() -> None:
    """Sweep turns' runtime directory once, as a finder does, off the main thread:
    `/exit` on Windows leaves a directory every time, and a user may run no finder."""
    def sweep() -> None:
        from . import client

        try:
            for found in client.sessions():
                found.close()
        except Exception:  # noqa: BLE001 - a sweep that fails never stops the endpoint
            log.exception("the endpoint's sweep at its start failed")

    threading.Thread(target=sweep, daemon=True, name="turns-claude-sweep").start()


def _watch(life: Life, harness, ppid: int, handle) -> None:
    """Start what ends the endpoint besides its signal: the parent watch, and on Windows
    the session process's handle and the blank lines."""
    if sys.platform != "win32":
        life.watch_parent(ppid)
        return
    if handle is not None:
        life.watch_process(handle)
    life.write_blanks(harness)


def mod_sock_path(ep) -> str:
    """Where endpoint `ep` listens for its runner: `mod.sock` in its directory, or, when
    that path is too long for a socket address (a long `MOXI_HOME` or runtime directory),
    `moxi.paths.socket_path`'s path for the name `<endpoint name>-mod`, which falls back to
    a short hashed path as the endpoint's own address does."""
    from . import protocol

    return protocol.endpoint_socket(ep.dir, protocol.MOD_SOCK)


def serve_private(harness, sock: str) -> None:
    """Have `harness` listen on `mod.sock` at `sock`. On Windows the socket's own access
    list is then read back (`moxi.files.is_private`): one that grants anyone but this
    user raises `PermissionError`, and the harness's close ends the server."""
    from moxi import files

    harness.serve(sock)
    if sys.platform == "win32" and not files.is_private(sock):
        raise PermissionError(f"{sock} grants access to others than this user")


def main(argv: list[str] | None = None) -> int:
    """`moxi-turns-endpoint`: spawned by the runner, never typed by a person. With
    `--headless` its guards run nobody watching, and in a host's run (`hosted`) it runs
    as `GuardsOnly`. With `--harness pi` it is Pi's endpoint (`pi_endpoint.run`), spawned
    by Pi's extension. `--plugin-file` names the runner or extension file the harness
    loaded, which the held-code reading compares."""
    import argparse

    parser = argparse.ArgumentParser(prog="moxi-turns-endpoint", allow_abbrev=False)
    parser.add_argument("--headless", action="store_true",
                        help="a session nobody attends: guards run nobody watching")
    parser.add_argument("--guards-only", action="store_true", dest="headless",
                        help=argparse.SUPPRESS)
    parser.add_argument("--harness", choices=("claude", "pi"), default="claude",
                        help="the harness whose runner spawned the endpoint")
    parser.add_argument("--plugin-file", help=argparse.SUPPRESS)
    parser.add_argument("--claude-pid", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.harness == "pi":
        from . import pi_endpoint

        return pi_endpoint.run(headless=args.headless, plugin_file=args.plugin_file)
    # The leg owns the real stdout. Anything else that prints (a listener, a library)
    # goes to stderr, so it can never break a line the runner reads.
    leg_out = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                        format="moxi-turns-endpoint[%(process)d] %(levelname)s %(message)s")
    life = Life()
    # Only the three ends count: a terminal's interrupt or hangup is not one. A signal
    # the system lacks (Windows has no SIGHUP) is skipped by name, so a start there
    # reaches its `failed` line.
    for name in ("SIGINT", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_IGN)
    signal.signal(signal.SIGTERM, lambda *_: life.end("SIGTERM: Claude Code ended the "
                                                      "endpoint"))
    ppid = os.getppid()
    pid, handle = session_process(args.claude_pid)
    if args.headless and hosted(os.environ, pid):
        return _guards_only(leg_out, life, ppid, handle)
    harness = ClaudeHarness(leg_out, pid=pid, on_end=life.end, watched=not args.headless)

    from moxi.config import ConfigError

    from .endpoint import Endpoint

    try:
        ep = Endpoint(harness, plugin_file=args.plugin_file)
    except ConfigError as exc:
        log.error("turns' config cannot be read; no endpoint: %s", exc)
        leg.LineWriter(leg_out).write({"op": leg.LINE_FAILED, "leg": leg.LEG,
                                       "error": str(exc)})
        return 2
    from moxi import files

    try:
        ep.prepare()
    except (OSError, files.LockTimeout) as exc:
        log.error("cannot make the endpoint's directory %s: %s", ep.dir, exc)
        leg.LineWriter(leg_out).write({"op": leg.LINE_FAILED, "leg": leg.LEG,
                                       "error": f"the endpoint's directory: {exc}"})
        ep.stop(f"the endpoint's directory: {exc}")
        return 2
    sock: str | None = None
    try:
        sock = mod_sock_path(ep)
        serve_private(harness, sock)
    except OSError as exc:
        log.error("cannot listen on %s: %s", sock or "mod.sock", exc)
        leg.LineWriter(leg_out).write({"op": leg.LINE_FAILED, "leg": leg.LEG,
                                       "error": f"mod.sock: {exc}"})
        ep.stop(f"mod.sock: {exc}")
        return 2
    _watch(life, harness, ppid, handle)
    harness.first_line()
    if sys.platform == "win32":
        _sweep_once()
    # Callers find the endpoint only once it has its session id.
    life.wait(harness.session_known)
    if not life.ended.is_set():
        try:
            ep.open()
        except OSError as exc:
            life.end(f"cannot open the endpoint socket: {exc}")
    life.wait()
    ep.stop(life.reason or "the endpoint ended")
    return 0


def _guards_only(leg_out: BinaryIO, life: Life, ppid: int, handle) -> int:
    """A host's run's endpoint's life: its first line, `/ask/guard`, then its end."""
    from moxi import files

    harness = GuardsOnly(leg_out, on_end=life.end)
    sock: str | None = None
    try:
        from . import protocol

        sock = protocol.endpoint_socket(harness.make_dir(), protocol.MOD_SOCK)
        serve_private(harness, sock)
    except (OSError, files.LockTimeout) as exc:
        log.error("cannot listen on %s: %s", sock or "mod.sock", exc)
        leg.LineWriter(leg_out).write({"op": leg.LINE_FAILED, "leg": leg.LEG,
                                       "error": f"mod.sock: {exc}"})
        harness.close()
        return 2
    _watch(life, harness, ppid, handle)
    harness.first_line()
    if sys.platform == "win32":
        _sweep_once()
    life.wait()
    harness.close()
    log.info("a host's run's endpoint ended: %s", life.reason or "the endpoint ended")
    return 0


if __name__ == "__main__":
    sys.exit(main())
