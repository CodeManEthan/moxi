"""The Pi endpoint: the endpoint core with Pi's half (`PiHarness`), on the Claude leg.

Pi's hooks are TypeScript extensions, so turns ships one, `pi-extension/moxi-turns.ts`,
which runs inside the Pi process as a second runner on the leg in `claude_leg`: it spawns
`moxi-turns-endpoint --harness pi` (the command `MOXI_TURNS_ENDPOINT` names), reads the
endpoint's lines on its stdout and posts to its `mod.sock`. The leg's code is imported
here, not copied; `claude_leg` documents what Pi's runner does differently. What is Claude
Code's own stays in Claude's adapter: the gate and its window nonce, the plugin-note
checks of held steers, and the subagent route's fork lines.

The tie rule: each submit has one window, opened when the endpoint hands the extension its
`submit` line and closed once, at the first of: the `turn.start` of the run the submit
started (the extension ties it, by the first `input` with source `extension` and the
submit's text), the extension's `submit.close` (`drop` with a delivery refusal, `fail`,
`carried` for a held steer whose text a request carried already), the core's expiry, or
the endpoint's own end. The endpoint hands the next submit only once the window has
closed. A `turn.start` with no delivery, or another one's, is the person's turn.

A steer is `pi.sendMessage(..., {deliverAs: "steer"})`: `Started` at its
`append.done`, refused `idle` at `append.failed`, and held (`append.held`, the core's
`on_steer_held`) when the run it went into was aborted before a request carried it. Pi
keeps no held text, so the held steer's submit carries its own text, and the extension
first looks for it among the session's entries.

The prompt's hold: a `prompt` ask is answered at once with `hold_later`. When a fired
child holds the prompt, the answer names the hold (`hold`: its id, the held children,
the cap) beside a context that is never empty, and the extension asks `/ask/hold` at the
`message_start` of that context message, once Pi has written the session's file, or lets
the hold go (`/report/hold-release`) on an abort or when the run has no file.

A prompt's origin is Pi's input source with one change, made here (`ORIGINS`): a prompt
the person typed, which Pi's TUI and print mode (`pi -p`) both give the source
`interactive`, goes to turns as `composer`, as Claude Code and Codex stamp a typed
prompt, so it counts as the person's own. `rpc` (a program's prompt) and `extension`
(the extension's own submit) pass as they are.

The record path is the file Pi writes the session to, `session_file` on the `session`
report and on each `ready`; the `ready` event carries it.

Session commands: `clear` settles `ran` at the new session's `ready` of source `clear`
(with `stop_shells`, at its `command.done`, whose report names no shell, since Pi has
none); `exit` settles `passed` at its `command.done`; `compact` settles at the later of
its `command.done` and its `ready` of source `compact`, the core's rule for every harness.
"""

from __future__ import annotations

import contextlib
import itertools
import logging
import os
import shutil
import signal
import sys
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from moxi import doctor as moxi_doctor

from . import claude_leg as leg
from . import listeners as turns_listeners
from .claude_endpoint import (Life, _opt_bool, _opt_str, _outcome, _stop_facts,
                              after_tool_ask, guard_ask, load_table, mod_sock_path,
                              refused_of)
from .guards import seen as guards_seen
from .guards.run import GuardRunner
from .harness import CommandRequest, Delivery, Harness, Live
from .results import (Agents, BOX_STATES, COMMAND_REFUSALS, DELIVERY_REFUSALS, LOST_UNTIED,
                      Failed, Passed, Ran, Refused, Shells)

log = logging.getLogger("moxi.turns.pi")

#: The harness's name in turns, the core's harness table and the leg's `hello`.
NAME = "pi"
#: The extension's folder in the package, and its file.
EXTENSION_DIR = "pi-extension"
EXTENSION_FILE = "moxi-turns.ts"
#: The settings file beside a placed extension: `{"endpoint": [argv...], "guards_seen":
#: path, "hook_results": dir}`, the endpoint command (used when `MOXI_TURNS_ENDPOINT` is
#: unset), the guard-table record's path and the Pi hook-results directory. The
#: extension's `SETTINGS_FILE` names the same file.
SETTINGS_FILE = "moxi-turns-pi.json"
#: How long `live()` waits for the extension's `/live` answer.
LIVE_WAIT_S = 1.0
#: How many ordered report answers are replayed when the extension lost an HTTP response.
REPORT_REPLIES_KEPT = 128
#: The reasons the extension lets a hold go with.
RELEASE_REASONS = ("aborted", "no-file")
#: A doctor row's module.
MODULE = "turns"
#: Why Pi's endpoint can't start off Windows, where this Python has no Unix socket server:
#: the `failed` line's reason, which the extension shows in Pi.
NO_LEG_SERVER = ("turns reaches Pi's extension on a Unix socket, which this Python has no "
                 "server for")
#: Why the endpoint refuses on Windows, whatever the leg serves there: Pi's extension runs
#: in Node, which can't open that kind of socket there.
NO_LEG_WINDOWS = ("turns reaches Pi's extension on a Unix socket, which Node can't open "
                  "on Windows")
#: Pi's input sources that reach turns as another origin: a typed prompt (Pi's TUI, and
#: print mode's prompt, which Pi also calls `interactive`) is `composer`, the origin
#: Claude Code and Codex stamp on one. Any other source passes as it is.
ORIGINS = {"interactive": "composer"}


def extension_path() -> Path:
    """The extension file the package ships."""
    return Path(__file__).resolve().parent / EXTENSION_DIR / EXTENSION_FILE


def pi_leg_available() -> bool:
    """Whether turns can serve a Pi run's endpoint here: not on Windows, where Node can't
    open the leg's `mod.sock`, and elsewhere where this Python has a Unix socket server for
    it (`claude_leg.serves`). Where not, the endpoint refuses at start, so a launcher asks
    this before a launch that would run unguarded without it."""
    return sys.platform != "win32" and leg.serves()


@dataclass
class _Window:
    """One submit's window."""

    delivery: str
    spec: Delivery


class PiHarness(Harness):
    """Pi's half of an endpoint: the extension's leg under the endpoint core."""

    name = NAME
    can = frozenset({"deliver", "only-if-idle", "steer", "stop-handler", "clear", "exit",
                     "compact", "agents", "stop-shells", "guards", "after-tool", "usage",
                     "reply-text",
                     "environ", "keep"})
    live_wait_s = LIVE_WAIT_S
    guards_read_restarts = True

    @staticmethod
    def tool_points() -> dict[str, bool]:
        """The extension's `tool_call` (guards) and `tool_result` (after-tool)."""
        return {"pre": True, "after": True}

    def __init__(self, out: BinaryIO, *, pid: int | None = None, cwd: str | None = None,
                 on_end=None, guards: GuardRunner | None = None,
                 seen_path: str | os.PathLike | None = None, watched: bool = True):
        self.pid = os.getppid() if pid is None else pid
        self.cwd = os.getcwd() if cwd is None else cwd
        #: The guard runner; made at `attach` with the endpoint's environment when None.
        self.guards = guards
        #: False in a session nobody attends (Pi's print and JSON modes).
        self.watched = watched
        self.seen_path = None if seen_path is None else Path(seen_path)
        #: The file Pi writes the session to, once the extension names it.
        self.record_path: str | None = None
        self.mod_version: str | None = None
        self._lines = leg.LineWriter(out, on_broken=on_end)
        self._lock = threading.RLock()
        self._window: _Window | None = None
        self._pending: list[Delivery] = []
        self._last_seq = 0
        self._report_replies: OrderedDict[int, dict[str, Any]] = OrderedDict()
        self._asks = itertools.count(1)
        self._live: dict[int, list] = {}
        self._commands: dict[str, CommandRequest] = {}
        #: A `clear` handed to the extension and not yet past its `ready`.
        self._clear_sent: str | None = None
        #: A `clear` with `stop_shells` past its `ready`: its id and the new session's id.
        self._clear_effect: tuple[str, str | None] | None = None
        self.session_known = threading.Event()
        self._loaded = False
        self.server: leg.LegServer | None = None

    # -- the leg ------------------------------------------------------------------------

    @property
    def broken(self) -> bool:
        return self._lines.broken

    def attach(self, endpoint) -> None:
        super().attach(endpoint)
        if self.guards is None:
            self.guards = GuardRunner(self.name, env=endpoint.env, watched=self.watched)
        if self.seen_path is None:
            self.seen_path = guards_seen.record_path(endpoint.env)
        if self.guards.seen_path is None:
            self.guards.seen_path = self.seen_path

    def serve(self, path: str) -> None:
        """Listen on `mod.sock` at `path`. Raises `OSError` on Windows (`NO_LEG_WINDOWS`)
        and where this Python has no Unix socket server (`NO_LEG_SERVER`)."""
        if sys.platform == "win32":
            raise OSError(NO_LEG_WINDOWS)
        if not leg.serves():
            raise OSError(NO_LEG_SERVER)
        self.server = leg.LegServer(path, self.handle).start()
        os.chmod(path, 0o600)

    def first_line(self) -> bool:
        ep = self.endpoint
        table, health = load_table(self.guards)
        return self._lines.write({
            "op": leg.LINE_HELLO, "leg": leg.LEG, "harness": NAME,
            "mod_sock": str(self.server.path),
            "stop_wait_ms": int(ep.stop_bound_s * 1000),
            "listen_wait_ms": int(ep.listen_wait_s * 1000),
            "prompt_wait_ms": int(round(ep.prompt_wait_s * 1000)),
            "endpoint_version": ep.version, "pid": os.getpid(), "guards": table,
            "after_tool_wait_ms": int(ep.after_tool_wait_s * 1000),
            "floors": ep.gate_floors(), "after_tool_io": list(ep.after_tool_io),
            **health})

    def handle(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        ep = self.endpoint
        ep.refresh_code()
        if path == leg.PATH_REPORT:
            return self.report(body)
        if path == leg.PATH_LIVE:
            self._live_answer(body)
            return {}
        if path == leg.PATH_STOP:
            return {"reason": ep.on_stop(_stop_facts(body))}
        if path == leg.PATH_CONTEXT:
            return self._context(body)
        if path == leg.PATH_HOLD:
            return {"lines": ep.hold_wait(_hold_id(body))}
        if path == leg.PATH_HOLD_RELEASE:
            reason = _opt_str(body, "reason")
            if reason not in RELEASE_REASONS:
                raise leg.BadRequest(f'"reason" must be one of {", ".join(RELEASE_REASONS)}')
            return {"released": ep.hold_release(_hold_id(body), reason)}
        if path == leg.PATH_GUARD:
            tc, ids, step = guard_ask(body, session_id=ep.ledger.session_id,
                                      record_path=self.record_path, env=ep.env,
                                      launch_cwd=self.cwd,
                                      turn_started_at=ep.turn_started_at(),
                                      limit_start=ep.limit_started_at, harness=NAME)
            return self.guards.ask(tc, ids, step, refused=refused_of(body, step)).to_leg()
        if path == leg.PATH_AFTER_TOOL:
            return {"context": after_tool_ask(ep, body)}
        if path == leg.PATH_USAGE:
            usage = body.get("usage")
            if not isinstance(usage, dict):
                raise leg.BadRequest('needs "usage", an object')
            ep.usage(usage)
            return {}
        raise leg.BadRequest(f"{path} is not served by Pi's endpoint")

    def close(self) -> None:
        if self.guards is not None:
            self.guards.close()
        if self.server is not None:
            with contextlib.suppress(OSError):
                self.server.close()
            with contextlib.suppress(OSError):
                os.unlink(self.server.path)

    # -- the core calls these -----------------------------------------------------------

    def live(self) -> Live:
        """Pi lists no subagents; the extension reads the editor as the prompt box."""
        answer = self._ask_runner(leg.LINE_LIVE, "the live facts")
        draft = answer.get("draft")
        if not isinstance(draft, bool):
            raise OSError(f"the extension's live answer is malformed: {answer!r}")
        box = answer.get("box")
        return Live(agents=0, draft=draft, box=box if box in BOX_STATES else None)

    def agents(self) -> Agents:
        """Pi has no subagents: the list is empty and complete."""
        return Agents((), complete=True, at=time.time())

    def floors_changed(self, values: dict[str, int]) -> None:
        """The core read a floor that changed: the extension gets the whole map."""
        self._lines.write({"op": leg.LINE_FLOORS, "rows": values})

    def submit(self, delivery: Delivery) -> None:
        with self._lock:
            self._pending.append(delivery)
        self._hand_next()

    def on_expired(self, delivery_id: str) -> None:
        with self._lock:
            w = self._window
            if w is not None and w.delivery == delivery_id:
                log.warning("window of %s expired; it closes", delivery_id)
                self._close(leg.END_FAIL, "expired: the submit never settled")
        self._hand_next()

    def append(self, delivery: Delivery) -> None:
        if not self._lines.write({"op": leg.LINE_APPEND, "delivery": delivery.id,
                                  "text": delivery.text}):
            raise OSError("the extension's line is closed")

    def command(self, request: CommandRequest) -> None:
        reason = self.endpoint.command_entering(request.id)
        if reason is not None:
            self.endpoint.command_settled(request.id, Refused(reason))
            return
        with self._lock:
            self._commands[request.id] = request
            if request.name == "clear":
                self._clear_sent = request.id
        if not self._lines.write({"op": leg.LINE_COMMAND, "request": request.id,
                                  "name": request.name,
                                  "stop_shells": request.stop_shells}):
            with self._lock:
                self._commands.pop(request.id, None)
                if self._clear_sent == request.id:
                    self._clear_sent = None
            raise OSError("the extension's line is closed")

    # -- the window ---------------------------------------------------------------------

    def _hand_next(self) -> None:
        """Hand the extension the next pending submit once no window is open. A delivery
        the core settled meanwhile is skipped, and one `entering` refuses is refused."""
        while True:
            with self._lock:
                if self._window is not None or not self._pending:
                    return
                d = self._pending.pop(0)
                if not self.endpoint.is_waiting(d.id):
                    continue
                reason = self.endpoint.entering(d.id)
                if reason is not None:
                    self.endpoint.on_refused(d.id, reason)
                    continue
                w = self._window = _Window(d.id, d)
            line = {"op": leg.LINE_SUBMIT, "delivery": d.id,
                    "kind": "start" if d.only_if_idle else "deliver", "text": d.text}
            if d.only_if_idle and d.refuse_draft:
                line["refuse_draft"] = True
            if d.kind == "steer":
                line["steer"] = True
            if self._lines.write(line):
                return
            with self._lock:
                if self._window is not w:
                    return
                self._close(leg.END_FAIL, "the extension's line is closed")

    def _close(self, end: str, reason: str | None) -> None:
        """Under the lock: the open window closes by `end` with no turn tied to it."""
        w, self._window = self._window, None
        if w is None:
            return
        ep = self.endpoint
        if end == leg.END_DROP:
            ep.on_refused(w.delivery, reason if reason in DELIVERY_REFUSALS else "dropped")
            log.info("submit %s dropped: %s", w.delivery, reason)
        elif end == leg.END_CARRIED:
            if not ep.on_steer_carried(w.delivery):
                ep.lost(w.delivery, f"{LOST_UNTIED}: the extension submitted nothing, "
                                    "and no turn carried the delivery")
        elif end == leg.END_RESOLVE:
            ep.lost(w.delivery, f"{LOST_UNTIED}: the submit resolved with no run tied to it")
        else:
            ep.lost(w.delivery, f"{LOST_UNTIED}: the submit failed"
                                + (f": {reason}" if reason else ""))

    # -- reports ------------------------------------------------------------------------

    def report(self, body: dict[str, Any]) -> dict[str, Any]:
        kind = body.get("kind")
        if kind not in leg.REPORTS:
            raise leg.BadRequest(f"unknown report kind {kind!r}")
        seq = body.get("seq")
        with self._lock:
            if isinstance(seq, int) and not isinstance(seq, bool):
                if seq <= self._last_seq:
                    return dict(self._report_replies.get(seq, {}))
                if seq > self._last_seq + 1 and self._window is not None:
                    log.warning("reports %d to %d from the extension were lost; the open "
                                "submit window fails", self._last_seq + 1, seq - 1)
                    self._close(leg.END_FAIL, "a report from the extension was lost")
                self._last_seq = seq
            answer = self._apply(kind, body) or {}
            if isinstance(seq, int) and not isinstance(seq, bool):
                self._report_replies[seq] = answer
                while len(self._report_replies) > REPORT_REPLIES_KEPT:
                    self._report_replies.popitem(last=False)
        self._hand_next()
        return dict(answer)

    def _apply(self, kind: str, body: dict[str, Any]) -> dict[str, Any] | None:
        ep = self.endpoint
        if kind == leg.R_SESSION:
            version = body.get("mod_version")
            if isinstance(version, str):
                self.mod_version = version
            session_file = _opt_str(body, "session_file")
            if session_file is not None:
                self.record_path = session_file
            self._learn(_opt_str(body, "session_id"))
        elif kind == leg.R_TURN_START:
            turn_id, delivery = _opt_str(body, "turn_id"), _opt_str(body, "delivery")
            prompted = _opt_bool(body, "prompted")
            w = self._window
            if w is not None and delivery is not None and w.delivery == delivery:
                self._window = None
                ep.turn_started(turn_id, delivery, prompted=prompted)
            else:
                ep.turn_started(turn_id, prompted=prompted)
        elif kind == leg.R_TURN_COMPLETE:
            answer = body.get("answer")
            ep.turn_ended(_opt_str(body, "turn_id"), _outcome(body),
                          answer=answer if isinstance(answer, str) and answer else None)
        elif kind == leg.R_SUBMIT_CLOSE:
            delivery, end = body.get("delivery"), body.get("end")
            if end not in leg.ENDS:
                raise leg.BadRequest(f"unknown submit end {end!r}")
            if self._window is None or self._window.delivery != delivery:
                log.info("submit %s settled (%s) after its window closed; it changes "
                         "nothing", delivery, end)
                return None
            self._close(end, _opt_str(body, "reason"))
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
        else:
            log.info("report %s is not one Pi's extension sends; it changes nothing", kind)
        return None

    def _learn(self, session_id: str | None) -> None:
        if not session_id:
            return
        self.endpoint.learn_session(session_id)
        self.session_known.set()
        with self._lock:
            first, self._loaded = not self._loaded, True
        if first:
            self.endpoint.load()

    def _command_done(self, body: dict[str, Any]) -> None:
        request_id, state = body.get("request"), body.get("state")
        with self._lock:
            request = (self._commands.pop(request_id, None)
                       if isinstance(request_id, str) else None)
            effect, self._clear_effect = self._clear_effect, None
            if effect is not None and request is not None and effect[0] != request.id:
                self._clear_effect, effect = effect, None
            if request is not None and self._clear_sent == request.id:
                self._clear_sent = None
        if request is None:
            return
        ep = self.endpoint
        reason = _opt_str(body, "reason") or state or "unknown"
        if state == "ran":
            # Pi has no background shells: a stop names none and leaves none.
            shells = Shells((), (), complete=True) if request.stop_shells else None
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
        else:
            ep.command_settled(request.id, Failed(reason))

    def _clear_ran(self, new_session_id: str | None) -> None:
        """The `ready` of a `clear` the extension ran: a plain one settles `ran` here; one
        with `stop_shells` has taken effect, and settles at its `command.done`."""
        with self._lock:
            request_id, self._clear_sent = self._clear_sent, None
            request = self._commands.get(request_id) if request_id is not None else None
            if request is not None and request.stop_shells:
                self._clear_effect = (request.id, new_session_id)
        if request is None:
            return
        if request.stop_shells:
            self.endpoint.command_took_effect(request.id)
        else:
            with self._lock:
                self._commands.pop(request.id, None)
            self.endpoint.command_settled(request.id, Ran(new_session_id))

    # -- asks ---------------------------------------------------------------------------

    def _ask_runner(self, op: str, what: str) -> dict:
        ask = next(self._asks)
        slot: list = [threading.Event(), None]
        with self._lock:
            self._live[ask] = slot
        try:
            if not self._lines.write({"op": op, "ask": ask}):
                raise OSError("the extension's line is closed")
            if not slot[0].wait(LIVE_WAIT_S):
                raise TimeoutError(f"the extension did not answer {what} within "
                                   f"{LIVE_WAIT_S} s")
        finally:
            with self._lock:
                self._live.pop(ask, None)
        answer = slot[1] or {}
        if answer.get("error") is not None:
            raise OSError(f"the extension could not read {what}: {answer['error']}")
        return answer

    def _live_answer(self, body: dict[str, Any]) -> None:
        with self._lock:
            slot = self._live.get(body.get("ask"))
        if slot is not None:
            slot[1] = body
            slot[0].set()

    def _context(self, body: dict[str, Any]) -> dict[str, Any]:
        """`/ask/context`: a `ready` (the session's start, resume, clear or compaction)
        or a `prompt`, answered in this one request; a prompt's fired holds stay open."""
        ep = self.endpoint
        event = body.get("event")
        session_id = _opt_str(body, "session_id")
        if event == "ready":
            source = _opt_str(body, "source")
            session_file = _opt_str(body, "session_file")
            if session_file is not None:
                self.record_path = session_file
            self._learn(session_id)
            table, health = load_table(self.guards)
            self._lines.write({"op": leg.LINE_GUARDS, "table": table, **health})
            if source == "clear":
                self._clear_ran(session_id)
            context = ep.ready(source, session_id)
            notes = self.guards.take_notes()
            if notes:
                context = turns_listeners.JOIN.join([*([context] if context else []),
                                                     "\n".join(notes)])
            return {"context": context}
        if event == "prompt":
            text, opens = body.get("text"), body.get("opens")
            origin = prompt_origin(_opt_str(body, "origin"))
            context, later = ep.prompt(
                text if isinstance(text, str) else None, origin,
                delivery_id=self._prompt_delivery(_opt_str(body, "delivery")),
                opens=opens if isinstance(opens, bool) else None,
                api=_opt_str(body, "api"), hold_later=True)
            answer: dict[str, Any] = {"context": context}
            if later is not None:
                answer["hold"] = later.to_leg()
            return answer
        raise leg.BadRequest(f"unknown context event {event!r}")

    def _prompt_delivery(self, delivery: str | None) -> str | None:
        """The delivery a prompt is: the open window's, when the extension names it."""
        if delivery is None:
            return None
        with self._lock:
            w = self._window
            return delivery if w is not None and w.delivery == delivery else None


def prompt_origin(source: str | None) -> str | None:
    """The turns origin of a prompt of this Pi input source (`ORIGINS`)."""
    return ORIGINS.get(source, source) if source is not None else None


def _hold_id(body: dict[str, Any]) -> str:
    hold = _opt_str(body, "hold")
    if hold is None:
        raise leg.BadRequest('needs "hold", the hold\'s id')
    return hold


# -- the doctor --------------------------------------------------------------------------


def rows() -> list[moxi_doctor.Row]:
    """Pi's doctor rows: the extension file the package ships, and whether `pi` is on
    PATH (`off` when it isn't: Pi is optional)."""
    path = extension_path()
    if path.is_file():
        extension = moxi_doctor.Row(MODULE, "Pi extension", "ok", f"ships at {path}")
    else:
        extension = moxi_doctor.Row(
            MODULE, "Pi extension", "fail", f"missing from the package: {path}",
            problem="The Pi extension file is missing from this install of turns",
            fix_words="Reinstall the moxi-turns package with the tool that installed "
            "Moxi; moxi install turns only runs its setup again")
    out = [extension]
    found = shutil.which("pi")
    out.append(moxi_doctor.Row(MODULE, "Pi", "ok" if found else "off",
                               f"pi is at {found}" if found else "pi is not on PATH"))
    return out


# -- the process ------------------------------------------------------------------------


def run(*, headless: bool = False,
        plugin_file: os.PathLike[str] | str | None = None) -> int:
    """`moxi-turns-endpoint --harness pi`: Pi's endpoint, spawned by Pi's extension, never
    typed by a person. With `headless` its guards run nobody watching; `plugin_file` is
    the extension file Pi loaded, as the extension names it. It ends on its
    SIGTERM, an EPIPE on its stdout, or a change of parent."""
    leg_out = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                        format="moxi-turns-endpoint[%(process)d] %(levelname)s %(message)s")
    life = Life()
    for name in ("SIGINT", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_IGN)
    signal.signal(signal.SIGTERM, lambda *_: life.end("SIGTERM: Pi ended the endpoint"))
    ppid = os.getppid()
    harness = PiHarness(leg_out, pid=ppid, on_end=life.end, watched=not headless)
    from moxi.config import ConfigError

    from .endpoint import Endpoint
    try:
        ep = Endpoint(harness, plugin_file=plugin_file)
    except ConfigError as exc:
        log.error("turns' config cannot be read; no endpoint: %s", exc)
        leg.LineWriter(leg_out).write({"op": leg.LINE_FAILED, "leg": leg.LEG,
                                       "error": str(exc)})
        return 2
    ep.prepare()
    sock: str | None = None
    try:
        sock = mod_sock_path(ep)
        harness.serve(sock)
    except OSError as exc:
        # The reason names the socket's path, so the extension's notice of it does.
        why = f"cannot listen on {sock or 'mod.sock'}: {exc}"
        log.error("%s", why)
        leg.LineWriter(leg_out).write({"op": leg.LINE_FAILED, "leg": leg.LEG, "error": why})
        ep.stop(why)
        return 2
    life.watch_parent(ppid)
    harness.first_line()
    life.wait(harness.session_known)
    if not life.ended.is_set():
        try:
            ep.open()
        except OSError as exc:
            life.end(f"cannot open the endpoint socket: {exc}")
    life.wait()
    ep.stop(life.reason or "the endpoint ended")
    return 0


__all__ = ["NAME", "EXTENSION_DIR", "EXTENSION_FILE", "LIVE_WAIT_S", "RELEASE_REASONS",
           "NO_LEG_SERVER", "NO_LEG_WINDOWS", "SETTINGS_FILE", "PiHarness", "extension_path", "pi_leg_available",
           "rows", "run"]
