"""The shared ACP v1 host and turns adapter."""

from __future__ import annotations

import argparse
import copy
import contextlib
import json
import math
import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Mapping
from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path

from moxi_turns import codex_hooks
from moxi_turns.endpoint import Endpoint, package_version
from moxi_turns.harness import CommandRequest, Delivery, Harness, Live
from moxi_turns.results import Agent, Agents, Passed, Ran, Refused, StopFacts

from . import mcp
from .chat import Chat
from .hookcmd import form_command
from .profiles import HookLaunch, HookPath, HookUnplaced, Profile, get
from .wire import AcpError, Connection, ProtocolError, Reply

OUTCOMES = {
    "cancelled": "aborted",
    "end_turn": "answer",
    "max_tokens": "error",
    "max_turn_requests": "error",
    "refusal": "refusal",
}
WORK_UPDATES = frozenset({"agent_message_chunk", "agent_thought_chunk", "plan", "tool_call"})
METADATA_UPDATES = frozenset({
    "available_commands_update",
    "config_option_update",
    "current_mode_update",
    "session_info_update",
    "usage_update",
})


#: The least a hook's ping waits for its answer, in seconds, and how much longer the
#: harness may take to run the ping itself.
HOOK_WAIT_S, HOOK_MARGIN_S = 3.0, 5.0
#: How long a prompt's own response may follow the signal that its turn is over, in
#: seconds: it says how the turn ended. After that the signal alone ends the turn.
IDLE_WAIT_S = 0.3


class _HookServer(codex_hooks.IpcHookServer):
    """The host's hook server. `PreToolUse` is judged by the guards, `SessionStart` takes
    the start context the host holds for the session it just opened, and `Stop` asks the
    stop handlers. Only this launch's agent knows the address, so every call that reaches
    it is the host's to judge, whatever session it names."""

    def answer(self, params) -> dict:
        params = params if isinstance(params, dict) else {}
        given = params.get("input")
        given = given if isinstance(given, dict) else {}
        self.harness.hook_heard = True
        event = params.get("event")
        if event not in ("SessionStart", "Stop"):
            return super().answer(params)
        reply = {}
        if given.get("session_id") == self.harness.session_id and not given.get("agent_id"):
            reply = {"context": self.harness.take_start_context()} \
                if event == "SessionStart" else {"block": self.harness.stop_hook()}
        return {"ok": True, "block": bool(reply.get("block")),
                "line": self.render(event, reply)}


def _option(given: dict) -> dict:
    """A permission option as an interaction holds it: its ACP `optionId` as `option`."""
    out = dict(given)
    if "optionId" in out:
        out["option"] = out.pop("optionId")
    return out


def _chosen_kind(record: dict, payload: dict) -> str | None:
    """The kind of what answered an interaction: the chosen permission option's
    kind, the cancelled outcome, or a question's action. Never its text or input."""
    if record.get("kind") == "permission":
        outcome = payload.get("outcome")
        if not isinstance(outcome, dict):
            return None
        if outcome.get("outcome") == "selected":
            for option in record.get("options") or []:
                if isinstance(option, dict) and option.get("option") == outcome.get("optionId"):
                    kind = option.get("kind")
                    return kind if isinstance(kind, str) else None
            return None
        result = outcome.get("outcome")
        return result if isinstance(result, str) else None
    action = payload.get("action")
    return action if isinstance(action, str) else None


class AcpHost(Harness):
    """A turns harness backed by one ACP v1 agent process."""

    mod_version = None
    transport = "acp"

    def __init__(self, profile: Profile, *, cwd: str | os.PathLike,
                 env: Mapping[str, str] | None = None, resume: str | None = None,
                 instructions: str | None = None,
                 launch: Mapping[str, object] | None = None,
                 needs_guards: bool = False, agent_args: tuple[str, ...] = (),
                 mode: str | None = None, keep_stricter: bool = False,
                 model: str | None = None):
        if mode is not None and mode not in profile.modes:
            raise ValueError(f"{profile.title} has no session mode {mode!r}")
        self.profile = profile
        self.agent_args = tuple(agent_args)
        self.mode = mode
        #: Whether a stricter mode the person set in the harness stays.
        self.keep_stricter = keep_stricter
        self.model = model
        self.hook_server: _HookServer | None = None
        self._hook_launch: HookLaunch | None = None
        #: Whether a hook of the session has reached the host.
        self.hook_heard = False
        self._hook_context: str | None = None
        #: The tool's name and the subagent of each call a hook told of, by its id.
        self._hook_calls: dict[str, tuple[str, str | None]] = {}
        #: Why the session ends once its turn does: its hooks never ran.
        self._unguarded: str | None = None
        #: Whether a private session event has arrived: from then on only these open and
        #: end the turns the agent begins by itself.
        self._signal_heard = False
        self._idle_timer: threading.Timer | None = None
        self._cancel_sent = False
        #: Whether the stop handlers have let this turn end.
        self._stop_passed = False
        #: Whether a subagent that may outlive its call was started since the last
        #: `agents-done`.
        self._background = False
        self.name = profile.name
        self.cwd = os.path.abspath(cwd)
        self.env = dict(os.environ if env is None else env)
        self.resume = resume
        self.instructions = instructions
        self.launch = dict(launch or {})
        self.pid = os.getpid()
        self.agent_pid: int | None = None
        self.agent_started: float | None = None
        self.session_id: str | None = None
        self.protocol_version: int | None = None
        self.agent_info: dict = {}
        self.agent_capabilities: dict = {}
        self.auth_methods: tuple[str, ...] = ()
        self.sign_in: str | None = None
        self.late_pieces = 0
        self._proc: subprocess.Popen | None = None
        self._conn: Connection | None = None
        self._lock = threading.RLock()
        self._pending: Future | None = None
        self._turn_id: str | None = None
        self._turn_self_started = False
        self._last_closed_at: float | None = None
        self._answer: list[str] = []
        self._first_prompt_context: str | None = None
        self._start_context: str | None = None
        self._closed = False
        self._stop_held = False
        self._replaying = False
        self._recording_replay = False
        self._chat_replay_needed = False
        self._chat_replayed = False
        self._seen_tool_calls: set[str] = set()
        self._children: dict[str, Agent] = {}
        self._own_session_ids: set[str] = set()
        self._opening_updates: list[tuple[dict, str]] | None = None
        self._sessions_resolved = profile.sessions
        self.mcp = mcp.Plan()
        self.needs_guards = needs_guards
        self.guards = None
        self.exit_warning: str | None = None
        self._interactions: dict[str, dict] = {}
        self._replies: dict[str, Reply] = {}
        self._config_options: list[dict] = []
        self._legacy_modes: dict = {}
        self._chat = Chat(self._chat_changed)
        self.can = frozenset({"agents", "deliver", "environ", "exit", "keep",
                              "only-if-idle", "stop-handler"})

    @classmethod
    def of(cls, profile: Profile):
        """A class whose static tool points reflect ``profile`` for doctor reads."""
        points = profile.hooks or {}
        pre = bool(getattr(points, "pre", False) if not isinstance(points, dict)
                   else points.get("pre"))
        after = bool(getattr(points, "after", False) if not isinstance(points, dict)
                     else points.get("after"))

        class ProfileHost(cls):
            @staticmethod
            def tool_points() -> dict[str, bool]:
                return {"pre": pre, "after": after}

        ProfileHost.__name__ = f"{profile.title.replace(' ', '')}Host"
        return ProfileHost

    def attach(self, endpoint) -> None:
        super().attach(endpoint)
        from moxi_turns.guards.run import GuardRunner

        self.guards = GuardRunner(self.name, env=endpoint.env,
                                  reads_name=self.profile.tool_name is not None,
                                  acp_match=True)
        self.guards.reload()
        if not isinstance(self.profile.hooks, HookPath):
            return
        if left := self._not_covering():
            self._say(f"{', '.join(left)} name no {self.profile.title} tool, so they judge "
                      "none of this session's calls")
        if self.profile.guard_gap is not None and self._covering() \
                and (gap := self.profile.guard_gap(self.env)):
            self._say(gap)

    @staticmethod
    def _say(text: str) -> None:
        print(f"moxi-turns-acp-host: {text}", file=sys.stderr, flush=True)

    def _not_covering(self) -> list[str]:
        """The guards that are on and name no tool of this harness."""
        loaded = self.guards.loaded if self.guards is not None else None
        return [] if loaded is None else [
            o.id for o in loaded.on if not o.guard.patterns(self.name)
            and not o.guard.patterns("acp")]

    def _covering(self) -> list[str]:
        """The guards that judge this harness's calls before they run."""
        return [] if self.guards is None else \
            [e.id for e in self.guards.entries if e.step == "call"]

    def start(self) -> str:
        """Start and initialize the agent, create or resume its session, and announce it.
        A refusal the profile knows is raised in its words."""
        try:
            return self._start()
        except TimeoutError as exc:
            raise ProtocolError(f"{self.profile.title} gave no answer in time while its "
                                "session was starting") from exc
        except Exception as exc:
            why = self.profile.refused(exc) if self.profile.refused is not None else None
            if why is None:
                raise
            raise ProtocolError(why) from exc

    def _register_hooks(self) -> tuple[str, ...]:
        """Serve this launch's hooks and return the flags that name them. Where they can't
        be placed, a launch some guard covers is refused, and any other goes on without."""
        path = self.profile.hooks
        if not isinstance(path, HookPath):
            return ()
        try:
            if sys.platform not in path.systems:
                raise HookUnplaced(f"turns' hooks are not proved on {sys.platform}")
            from moxi.paths import script

            entries = self.guards.entries if self.guards is not None else ()
            wait_s = max([HOOK_WAIT_S, *(e.deadline_ms / 1000 + 1 for e in entries)])
            name = codex_hooks.hooks_name(self.endpoint.name)
            table = codex_hooks.refuse_table([e for e in entries if e.step == "call"])
            commands = []
            for event in path.events:
                words = [str(script(codex_hooks.PING_SCRIPT)), event, "--hooks", name,
                         "--wait-s", f"{wait_s:g}"]
                if event == "PreToolUse" and table is not None:
                    words += ["--refuse-unanswered", table]
                commands.append((event, form_command(words, shell=path.shell),
                                 math.ceil(wait_s + HOOK_MARGIN_S)))
            launched = HookLaunch(self.env, str(self.endpoint.dir), tuple(commands), self.cwd)
            flags = path.place(launched)
            server = _HookServer(self, name, render=path.render)
            server.start()
        except (HookUnplaced, OSError, ValueError) as exc:
            if covering := self._covering():
                raise ValueError(
                    f"{self.profile.title} would run calls that {', '.join(covering)} "
                    f"covers without asking it: {exc}") from exc
            self._say(f"no hooks this session: {exc}")
            return ()
        self.hook_server, self._hook_launch = server, launched
        return tuple(flags)

    def _hooks_lost(self) -> str | None:
        """Why the hooks placed for this launch would no longer judge a call that a guard
        covers, or None."""
        path = self.profile.hooks
        if self._hook_launch is None or path.check is None:
            return None
        covering = self._covering()
        why = path.check(self._hook_launch) if covering else None
        return None if why is None else \
            f"{', '.join(covering)} can no longer check {self.profile.title}'s calls: {why}"

    def _start(self) -> str:
        from moxi import proc

        settings = self.endpoint._config.start()
        v2 = settings["acp.v2_harnesses"] if "acp.v2_harnesses" in settings else []
        if isinstance(v2, (list, tuple)) and self.name in v2:
            raise ValueError(f"{self.name} requests ACP v2, but this turns has only a v1 layer")
        argv = self.profile.argv(settings, self.env)
        if not argv:
            raise ValueError(f"the {self.profile.title} ACP command is empty")
        if self.profile.launch_rule is not None and (why := self.profile.launch_rule(
                {**self.launch, "session_mode": self.mode, "cwd": self.cwd,
                 "env": self.env}, None)):
            raise ValueError(why)
        if self.resume is not None and self.profile.before_resume is not None \
                and (why := self.profile.before_resume(self.resume, self.env)):
            raise ValueError(why)
        argv = (*argv, *self.agent_args, *self._register_hooks())
        process = proc.tie(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            cwd=self.cwd,
            env=self.env,
        )
        assert process.stdin is not None and process.stdout is not None
        self._proc = process
        self.agent_pid = process.pid
        identity = proc.identity(process.pid)
        self.agent_started = None if identity is None else identity.started
        self._conn = Connection(process.stdout, process.stdin, handler=self._incoming)
        self._write_agent_record()
        initialized = self._call("initialize", self._initialize_params())
        if not isinstance(initialized, dict):
            raise ProtocolError("initialize returned no object")
        selected = initialized.get("protocolVersion")
        if selected != 1:
            raise ProtocolError(f"the agent selected ACP {selected!r}; this host has v1")
        self.protocol_version = selected
        self.agent_info = initialized.get("agentInfo") \
            if isinstance(initialized.get("agentInfo"), dict) else {}
        self.agent_capabilities = initialized.get("agentCapabilities") \
            if isinstance(initialized.get("agentCapabilities"), dict) else {}
        auth = initialized.get("authMethods")
        self.auth_methods = tuple(
            str(item.get("id")) for item in auth
            if isinstance(item, dict) and item.get("id")) if isinstance(auth, list) else ()
        if self.profile.server_name and self.agent_info.get("name") != self.profile.server_name:
            raise ProtocolError(f"expected {self.profile.server_name}, got "
                                f"{self.agent_info.get('name') or 'an unnamed agent'}")
        self._write_agent_record()
        self._resolve_sessions()
        self.mcp = self._plan_mcp()
        self._write_agent_record()
        start_context = self.endpoint.ready("startup" if self.resume is None else "resume",
                                            None, announce=False)
        self._start_context = start_context
        if self.resume is not None:
            response = self._open_session(start_context, resume=True)
            self._remember_options(response)
            session_id = self.resume
        else:
            response = self._open_session(start_context, resume=False)
            self._remember_options(response)
            session_id = response.get("sessionId") if isinstance(response, dict) else None
            if not isinstance(session_id, str) or not session_id:
                raise ProtocolError("the session response has no sessionId")
        self.session_id = session_id
        self._apply_posture()
        self.endpoint.identify(session_id, ready="startup" if self.resume is None else "resume")
        self._set_capabilities()
        threading.Thread(target=self._watch_agent, name="moxi-acp-agent-wait",
                         daemon=True).start()
        return session_id

    def _initialize_params(self) -> dict:
        capabilities = {"elicitation": {"form": {}}, "plan": {}, "subagents": {}}
        if self.profile.client_meta:
            capabilities["_meta"] = dict(self.profile.client_meta)
        return {
            "protocolVersion": 1,
            "clientCapabilities": capabilities,
            "clientInfo": {"name": "moxi", "title": "Moxi", "version": package_version()},
        }

    @property
    def acp_initialize(self) -> dict | None:
        """The initialize detail a launch log records for this connection: the
        selected protocol version, the agent info's name, title and version, the
        capability names only, the auth method ids and the sign-in kind. None
        before initialize has answered. No credential or agent payload is held."""
        if self.protocol_version is None:
            return None
        info = {key: self.agent_info[key] for key in ("name", "title", "version")
                if isinstance(self.agent_info.get(key), str)}
        return {"protocolVersion": self.protocol_version, "agentInfo": info,
                "capabilities": sorted(str(name) for name in self.agent_capabilities),
                "authMethods": list(self.auth_methods), "signIn": self.sign_in}

    def _plan_mcp(self) -> mcp.Plan:
        """The paths Moxi's MCP servers take on this agent's session calls."""
        from moxi_turns.additions import acp_servers

        servers, notes = acp_servers(self.name, cwd=self.cwd, env=self.env,
                                     session_id=self.resume)
        bridge = mcp.bridge_command() if servers else None
        planned = mcp.plan(self.profile, servers, self.agent_capabilities, bridge=bridge,
                           notes=notes)
        for note in planned.notes:
            print(f"moxi-turns-acp-host: {note}", file=sys.stderr, flush=True)
        return planned

    def _resolve_sessions(self) -> None:
        caps = self.agent_capabilities
        session_caps = caps.get("sessionCapabilities") \
            if isinstance(caps.get("sessionCapabilities"), dict) else {}
        declared = self.profile.sessions

        def pick(*, value: bool | None, offered: bool) -> bool:
            return offered if value is None else value

        self._sessions_resolved = type(declared)(
            resume=pick(value=declared.resume, offered="resume" in session_caps
                        or bool(caps.get("resumeSession"))),
            load=pick(value=declared.load, offered=bool(caps.get("loadSession"))),
            close=pick(value=declared.close, offered="close" in session_caps),
            clear=declared.clear,
        )

    @property
    def _sessions(self):
        return self._sessions_resolved

    def _system_prompt_allowed(self) -> bool:
        session_caps = self.agent_capabilities.get("sessionCapabilities")
        if not isinstance(session_caps, dict):
            return False
        return session_caps.get("systemPrompt") is not None

    def _open_session(self, start_context: str | None, *, resume: bool) -> dict:
        if (lost := self._hooks_lost()) is not None:
            raise ProtocolError(lost)
        params: dict[str, object] = {"cwd": self.cwd, "mcpServers": self.mcp.servers(self.env)}
        way = self.profile.start_context
        if way == "hook":
            way = "hook" if self.hook_server is not None else "first-prompt"
        with self._lock:
            self._hook_context = start_context if way == "hook" else None
            self.hook_heard = False
        if resume:
            held = []
            if start_context and way in ("first-prompt", "session"):
                held.append(start_context)
            if self.instructions and self.profile.instructions in ("first-prompt", "session"):
                held.append(self.instructions)
            if held:
                self._first_prompt_context = "\n\n".join(held)
        if not resume:
            pieces = []
            if start_context and way == "session":
                pieces.append(start_context)
            elif start_context and way == "first-prompt":
                self._first_prompt_context = start_context
            if self.instructions and self.profile.instructions == "session":
                pieces.append(self.instructions)
            elif self.instructions and self.profile.instructions == "first-prompt":
                self._first_prompt_context = "\n\n".join(
                    p for p in (self._first_prompt_context, self.instructions) if p)
            if pieces and self._system_prompt_allowed():
                params["systemPrompt"] = {"content": "\n\n".join(pieces), "mode": "append"}
            elif pieces:
                self._first_prompt_context = "\n\n".join(
                    p for p in (self._first_prompt_context, *pieces) if p)
        meta = dict(self.profile.session_meta(self.launch))
        if meta:
            params["_meta"] = meta
        if resume:
            assert self.resume is not None
            params["sessionId"] = self.resume
            with self._lock:
                self._own_session_ids.add(self.resume)
            method = "session/resume" if self._sessions.resume else "session/load"
            if method.endswith("load") and not self._sessions.load:
                raise ValueError(f"{self.profile.title} does not offer session resume or load")
            if method.endswith("load"):
                self._chat_replay_needed = True
            self._replaying = True
            try:
                return self._call(method, params, timeout_s=self.profile.open_timeout_s)
            finally:
                self._replaying = False
        with self._lock:
            self._opening_updates = []
        try:
            response = self._call("session/new", params,
                                  timeout_s=self.profile.open_timeout_s)
        except BaseException:
            with self._lock:
                self._opening_updates = None
            raise
        session_id = response.get("sessionId") if isinstance(response, dict) else None
        with self._lock:
            if isinstance(session_id, str) and session_id:
                self._own_session_ids.add(session_id)
                self.session_id = session_id
            queued = self._opening_updates or []
            self._opening_updates = None
        for queued_update, queued_session_id in queued:
            self._update(queued_update, session_id=queued_session_id)
        return response

    def _hooks_registered(self) -> bool:
        hooks = self.profile.hooks
        if hooks is None:
            return False
        if isinstance(hooks, HookPath):
            return self.hook_server is not None
        if isinstance(hooks, dict):
            return bool(hooks.get("pre") or hooks.get("registered"))
        return bool(getattr(hooks, "pre", False)
                    or getattr(hooks, "registered", False))

    def _set_capabilities(self) -> None:
        offered = set(self.can)
        if self._sessions.clear:
            offered.add("clear")
        offered.add("interactions")
        offered.update(("cancel", "chat", "options"))
        if self.profile.self_start and (self.profile.idle_signal is None
                                        or self.profile.extensions):
            offered.add("turn-end")
        if self._hooks_registered() and self.profile.pre_tool_complete:
            offered.add("guards")
        else:
            offered.add("interaction-guards")
        self.can = frozenset(offered)
        if self.needs_guards and "guards" not in offered:
            raise ValueError("this launch needs guards at the pre-tool point, but "
                             "the session would read interaction-guards")

    def _write_agent_record(self) -> None:
        from moxi.files import atomic_write

        path = self.endpoint.dir / "agent.json"
        record = {"harness": self.name, "pid": self.agent_pid, "started": self.agent_started}
        if self.protocol_version is not None:
            record["protocol_version"] = self.protocol_version
        version = self.agent_info.get("version")
        if isinstance(version, str) and version:
            record["agent_version"] = version
        if self.profile.modes and (posture := self.posture()):
            record["posture"] = posture
        if self.mcp.carried or self.mcp.notes:
            record["mcp"] = self.mcp.paths()
            record["mcp_notes"] = list(self.mcp.notes)
        data = json.dumps(record, sort_keys=True) + "\n"
        atomic_write(path, data)

    def live(self) -> Live:
        agents = self.agents()
        live = Live.of(agents)
        if self.profile.agents:
            hidden = [a for a in agents.entries
                      if a.busy and a.kind in self.profile.agents]
            if hidden:
                live = replace(
                    live, unreported=len(hidden),
                    unreported_shells=sum(1 for a in hidden if a.kind == "shell"))
        return live

    def agents(self) -> Agents:
        with self._lock:
            entries = tuple(self._children.values())
        return Agents(entries, complete=True, at=time.time())

    def submit(self, delivery: Delivery) -> None:
        reason = self.endpoint.entering(delivery.id)
        if reason is not None:
            self.endpoint.on_refused(delivery.id, reason)
            return
        if (lost := self._hooks_lost()) is not None:
            self.endpoint.on_refused(delivery.id, "gone")
            self.endpoint.on_gone(lost)
            return
        with self._lock:
            if self._pending is not None and not self._pending.done():
                self.endpoint.on_refused(delivery.id, "busy-turn")
                return
            turn_id = uuid.uuid4().hex
            context = self.endpoint.prompt(delivery.text, delivery.by,
                                           delivery_id=delivery.id)
            self._turn_id = turn_id
            self._turn_self_started = False
            self._stop_held = False
            self._stop_passed = self._cancel_sent = False
            self._answer = []
            self.chat_delivery(delivery, "delivered")
            self._chat.change(f"delivery:{delivery.id}", turn_id=turn_id)
            self.endpoint.turn_started(turn_id, delivery.id)
            self._send_prompt(delivery.text, context)

    def chat_delivery(self, delivery: Delivery, state: str,
                      reason: str | None = None) -> None:
        """Project a delivery as soon as turns records it, including held messages."""
        item_id = f"delivery:{delivery.id}"
        fields = {"state": state, "reason": reason}
        if self._chat.change(item_id, **fields):
            return
        self._chat.add("message", item_id=item_id, role="user", text=delivery.text,
                       delivery=delivery.id, state=state, reason=reason, by=delivery.by,
                       session_id=self.session_id, turn_id=self._turn_id)

    def _send_prompt(self, text: str, context: str | None) -> None:
        blocks = [{"type": "text", "text": text}]
        if self._first_prompt_context is not None:
            blocks.append({"type": "text", "text": self._first_prompt_context})
            self._first_prompt_context = None
        if context and self.profile.prompt_context(self.sign_in) == "inline":
            blocks.append({"type": "text", "text": context})
        future = self._request("session/prompt", {"sessionId": self.session_id,
                                                   "prompt": blocks})
        self._pending = future
        future.add_done_callback(self._prompt_done)

    def _take_prompt(self, future: Future | None) -> bool:
        """Claim the end of the prompt `future` answers: False when its turn has ended
        already, and then a late response changes nothing."""
        with self._lock:
            timer, self._idle_timer = self._idle_timer, None
            if future is None or self._pending is not future:
                self._idle_timer = timer
                return False
            self._pending = None
        if timer is not None:
            timer.cancel()
        return True

    def _prompt_done(self, future: Future) -> None:
        if not self._take_prompt(future):
            return
        try:
            response = future.result()
        except BaseException as exc:  # noqa: BLE001 -- a request failure ends its turn
            self._end_prompt("error", error=str(exc))
            return
        stop_reason = response.get("stopReason") if isinstance(response, dict) else None
        self._finish_prompt(OUTCOMES.get(stop_reason, "error"), stop_reason)

    def _finish_prompt(self, outcome: str, stop_reason: object) -> None:
        """End the prompt's turn, or send the agent on where a stop handler holds it."""
        if outcome == "answer" and not self._stop_passed:
            with self._lock:
                held = self._stop_held
            facts = StopFacts(turn_id=self._turn_id, session_id=self.session_id,
                              stop_hook_active=held)
            reason = self.endpoint.on_stop(facts)
            if reason:
                with self._lock:
                    self._stop_held = True
                self.endpoint.prompt(reason, "stop", opens=False)
                self._chat.add("moxi", text=reason, event="stop-held",
                               session_id=self.session_id, turn_id=self._turn_id)
                self._send_prompt(reason, None)
                return
        self._end_prompt(outcome, error=None if outcome != "error" or stop_reason in OUTCOMES
                         else f"unknown ACP stopReason {stop_reason!r}",
                         stop_reason=stop_reason if isinstance(stop_reason, str) else None)

    def _end_prompt(self, outcome: str, *, error: str | None = None,
                    stop_reason: str | None = None) -> None:
        with self._lock:
            turn_id = self._turn_id
            answer = "".join(self._answer) or None
            unguarded = self._unguarded
            if unguarded is not None:
                outcome, error = "error", unguarded
            self._pending = None
            self._turn_id = None
            self._stop_held = False
            self._last_closed_at = time.monotonic()
        self.endpoint.turn_ended(turn_id, outcome, answer=answer, error=error,
                                 stop_reason=stop_reason)
        if unguarded is not None:
            self.endpoint.on_gone(unguarded)

    def append(self, delivery: Delivery) -> None:
        self.endpoint.on_refused(delivery.id, "unsupported")

    def fork(self, delivery: Delivery) -> None:
        self.endpoint.on_refused(delivery.id, "unsupported")

    def cancel_fork(self, delivery: Delivery) -> None:
        return

    def cancel(self) -> str:
        """Cancel immediately, outside the endpoint's ordered worker."""
        with self._lock:
            turn_id = self._turn_id
            self._cancel_sent = turn_id is not None
        if turn_id is None:
            return "refused"
        self._notify("session/cancel", {"sessionId": self.session_id})
        self._cancel_interactions()
        self._chat.add("moxi", text="interrupted by you", event="cancel",
                       session_id=self.session_id, turn_id=turn_id)
        return "sent"

    def _cancel_interactions(self) -> None:
        with self._lock:
            open_ids = [iid for iid, r in self._interactions.items()
                        if r.get("closed_at") is None]
        for interaction_id in open_ids:
            with self._lock:
                record = self._interactions.get(interaction_id)
            if record is None:
                continue
            if record["kind"] == "permission":
                self._answer_record(record, {"outcome": {"outcome": "cancelled"}},
                                    how="cancelled", by="policy")
            else:
                self._answer_record(record, {"action": "cancel"},
                                    how="cancelled", by="policy")

    def release(self, turn_id: str) -> bool:
        """End a self-started turn where no idle signal comes."""
        with self._lock:
            if not self._turn_self_started or (
                    self.profile.idle_signal is not None
                    and (self._signal_heard or not self.profile.extensions)) \
                    or turn_id != self._turn_id:
                return False
            self._turn_id = None
            self._turn_self_started = False
            self._last_closed_at = time.monotonic()
        self.endpoint.turn_ended(turn_id, "answer")
        self._chat.add("moxi", text="ended by you", event="release",
                       session_id=self.session_id, turn_id=turn_id)
        return True

    def command(self, request: CommandRequest) -> None:
        reason = self.endpoint.command_entering(request.id)
        if reason is not None:
            return
        if request.name == "clear":
            try:
                if self._sessions.close:
                    self._call("session/close", {"sessionId": self.session_id})
                self._first_prompt_context = None
                response = self._open_session(self._start_context, resume=False)
                self._remember_options(response, replace=True)
                session_id = response.get("sessionId")
                if not isinstance(session_id, str) or not session_id:
                    raise ProtocolError("session/new returned no sessionId")
                self.session_id = session_id
                self._apply_posture()
                self.endpoint.ready("clear", session_id)
                self.endpoint.command_settled(request.id, Ran(session_id))
            except Exception as exc:  # noqa: BLE001 -- a command failure is its result
                self.endpoint.command_settled(request.id, Refused(str(exc)))
        elif request.name == "exit":
            if self.profile.agents:
                self.exit_warning = ("background work may stop with this session: "
                                     "the harness does not report it")
            if self._sessions.close:
                with contextlib.suppress(Exception):
                    self._call("session/close", {"sessionId": self.session_id})
            self.endpoint.command_settled(request.id,
                                            Passed(warning=self.exit_warning))
            self.endpoint.on_gone("the ACP session exited")
        else:
            self.endpoint.command_settled(request.id, Refused("unsupported"))

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        if self._sessions.close and self.session_id and self._conn and not self._conn.closed:
            with contextlib.suppress(Exception):
                self._call("session/close", {"sessionId": self.session_id}, timeout_s=2)
        process = self._proc
        if process is not None:
            lifeline = getattr(process, "lifeline", None)
            if lifeline is not None:
                with contextlib.suppress(OSError):
                    lifeline.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._stop_hooks()
                return
        self._stop_hooks()
        if self._conn is not None:
            self._conn.close()
        if process is not None:
            with contextlib.suppress(OSError):
                (self.endpoint.dir / "agent.json").unlink()

    def _stop_hooks(self) -> None:
        if self.hook_server is not None:
            self.hook_server.stop()

    # -- hooks ------------------------------------------------------------------

    def owns_session(self, session_id: object) -> bool:
        """Whether a tool hook is this host's to judge: each one that names a session is,
        a subagent's and one left from before a clear included."""
        return isinstance(session_id, str) and bool(session_id)

    def foreign_hook(self, _event: object, _session_id: object) -> None:
        return

    def take_start_context(self) -> str | None:
        """The start context a `SessionStart` hook carries, once per session."""
        with self._lock:
            context, self._hook_context = self._hook_context, None
        return context

    def stop_hook(self) -> str | None:
        """The harness asks whether its turn may end: the reason it goes on, or None."""
        with self._lock:
            if self._turn_id is None or self._cancel_sent:
                return None
            facts = StopFacts(turn_id=self._turn_id, session_id=self.session_id,
                              stop_hook_active=self._stop_held)
        reason = self.endpoint.on_stop(facts)
        with self._lock:
            self._stop_held = bool(reason)
            self._stop_passed = not reason
        if reason:
            self.endpoint.prompt(reason, "stop", opens=False)
            self._chat.add("moxi", text=reason, event="stop-held",
                           session_id=self.session_id, turn_id=facts.turn_id)
        return reason or None

    def pre_tool(self, frame: dict) -> dict:
        """One `PreToolUse`: the call-step guards judge it before it runs."""
        from moxi_turns.guards import ToolCall
        from moxi_turns.guards.run import decide

        tool = frame.get("tool_name")
        if self.guards is None or not isinstance(tool, str) or not tool:
            return {}
        agent_id = frame.get("agent_id")
        agent_id = agent_id if isinstance(agent_id, str) and agent_id else None
        if isinstance(call_id := frame.get("tool_use_id"), str):
            with self._lock:
                self._hook_calls[call_id] = (tool, agent_id)
        given = frame.get("tool_input")
        given = given if isinstance(given, dict) else {}
        found = decide(self.guards.entries, tool, agent_id, given, step="call")
        if found.deny is not None:
            return {"deny": found.deny}
        if not found.ask:
            return {}
        answer = self.guards.ask(ToolCall(
            harness=self.name, session_id=self.session_id, agent_id=agent_id, tool=tool,
            input=given, cwd=self.cwd, env=self.env), found.ask, step="call")
        if answer.deny is not None:
            return {"deny": answer.deny}
        lines = [*answer.lines, *answer.broken]
        return {"context": "\n".join(lines)} if lines else {}

    def _check_hooks(self, kind: object) -> None:
        """End a turn whose agent works though no hook of its session was heard, where a
        guard covers its calls. A last resort: the agent doesn't wait for the cancel, so a
        call may run first. `_hooks_lost` finds the known causes before a prompt goes."""
        with self._lock:
            if self.hook_server is None or self.hook_heard or self._unguarded is not None \
                    or kind not in WORK_UPDATES or self._turn_id is None:
                return
            covering = self._covering()
            if not covering:
                return
            self._unguarded = (f"{self.profile.title} ran none of turns' hooks, so "
                               f"{', '.join(covering)} could not check its calls")
        self._chat.add("moxi", text=self._unguarded, event="unguarded",
                       session_id=self.session_id, turn_id=self._turn_id)
        self._notify("session/cancel", {"sessionId": self.session_id})

    # -- private session events -------------------------------------------------

    def _signal(self, signal: str, agent: str | None, session_id: object) -> None:
        """One private session event: the main loop's turn begins or is over, or no
        subagent is left."""
        with self._lock:
            if self._replaying or session_id != self.session_id:
                return
            self._signal_heard = True
            if agent is not None:
                if agent not in self._children:
                    self._register_child(agent, {})
                return
            turn_id, timer = self._turn_id, self._idle_timer
        if signal == "turn-start":
            if timer is not None:
                self._idle_over(turn_id)
            with self._lock:
                if self._turn_id is not None:
                    return
                turn_id = self._open_own_turn()
            self.endpoint.turn_started(turn_id)
        elif signal == "turn-end":
            self._turn_over(turn_id)
        elif signal == "agents-done":
            self._end_children()

    def _open_own_turn(self) -> str:
        """Open a turn the agent began by itself; its caller holds the lock and tells the
        endpoint."""
        self._turn_id = turn_id = uuid.uuid4().hex
        self._turn_self_started = True
        self._stop_held = self._stop_passed = self._cancel_sent = False
        self._answer = []
        return turn_id

    def _turn_over(self, turn_id: str | None) -> None:
        with self._lock:
            background = self._background
            own = self._turn_self_started
            if turn_id is None or turn_id != self._turn_id:
                return
            if not own and self._idle_timer is None and self._pending is not None:
                self._idle_timer = threading.Timer(IDLE_WAIT_S, self._idle_over, (turn_id,))
                self._idle_timer.daemon = True
                self._idle_timer.start()
        if not background:
            self._end_children()
        if own:
            self._end_prompt("aborted" if self._cancel_sent else "answer")

    def _idle_over(self, turn_id: str | None) -> None:
        """The signal alone ends the prompt's turn: its response waits on a shell that
        still runs, and is only a late one when it comes."""
        with self._lock:
            pending = self._pending if turn_id == self._turn_id else None
            aborted = self._cancel_sent
        if self._take_prompt(pending):
            self._finish_prompt("aborted" if aborted else "answer", None)

    def _end_children(self) -> None:
        with self._lock:
            self._background = False
            self._children = {name: child if child.final else
                              replace(child, state="done", final=True)
                              for name, child in self._children.items()}

    def _incoming(self, method: str, params: object) -> object:
        reader = self.profile.extensions.get(method)
        if reader is not None and isinstance(params, dict):
            if (said := reader(params)) is not None:
                self._signal(*said, params.get("sessionId"))
            return {}
        if method == "session/update" and isinstance(params, dict):
            update = params.get("update")
            if isinstance(update, dict):
                self._update(update, session_id=params.get("sessionId"))
            return {}
        if method == "session/request_permission" and isinstance(params, dict):
            return self._permission(params)
        if method == "elicitation/create" and isinstance(params, dict):
            return self._elicitation(params)
        if method in ("$/cancel_request", "request/cancelled") \
                and isinstance(params, dict):
            self._withdraw(params)
            return {}
        raise AcpError(-32601, f"method not found: {method}")

    # -- interactions -----------------------------------------------------------

    def _tool_call_of(self, params: dict) -> dict:
        call = params.get("toolCall")
        call = dict(call) if isinstance(call, dict) else {}
        with self._lock:
            seen = self._hook_calls.get(str(call.get("toolCallId")))
        if seen is not None:
            call.setdefault("name", seen[0])
        return call

    def _tool_name(self, call: dict) -> tuple[str, bool]:
        """(the name guards match, whether the profile read a harness name)."""
        if self.profile.tool_name is not None:
            try:
                name = self.profile.tool_name(call)
            except Exception:  # noqa: BLE001 -- a profile reader that fails reads no name
                name = None
            if isinstance(name, str) and name:
                return name, True
        kind = call.get("kind")
        return (kind if isinstance(kind, str) and kind else "unknown"), False

    def _open_interaction(self, kind: str, title: str, detail: dict,
                          options: list | None, schema: dict | None,
                          session_id: object, agent_id: str | None = None) -> dict:
        interaction_id = uuid.uuid4().hex
        with self._lock:
            turn_id = self._turn_id
            own = set(self._own_session_ids)
        sid = session_id if isinstance(session_id, str) else self.session_id
        record: dict = {
            "interaction": interaction_id,
            "session_id": sid,
            "agent_id": agent_id or (sid if isinstance(sid, str) and sid != self.session_id
            and sid not in own else None),
            "kind": kind,
            "title": title,
            "detail": detail,
            "turn_id": turn_id,
            "opened_at": time.time(),
            "closed_at": None,
            "how": None,
            "by": None,
        }
        if kind == "permission":
            record["options"] = options or []
        else:
            record["schema"] = schema or {}
        with self._lock:
            self._interactions[interaction_id] = record
        self.endpoint.interaction_opened(record)
        self._chat.add("interaction", item_id=f"interaction:{interaction_id}",
                       interaction=copy.deepcopy(record), state="open",
                       session_id=sid, turn_id=turn_id)
        return record

    def _close_interaction(self, record: dict, *, how: str, by: str) -> dict:
        closed = dict(record)
        closed.pop("_request", None)
        closed["closed_at"] = time.time()
        closed["how"] = how
        closed["by"] = by
        with self._lock:
            self._interactions[str(record["interaction"])] = closed
            self._replies.pop(str(record["interaction"]), None)
        self.endpoint.interaction_closed(closed)
        self._chat.change(f"interaction:{record['interaction']}", interaction=closed,
                          state="closed")
        return closed

    def _answer_record(self, record: dict, payload: dict, *, how: str,
                       by: str) -> bool:
        with self._lock:
            current = self._interactions.get(str(record["interaction"]))
            if current is None or current.get("closed_at") is not None:
                return False
            reply = self._replies.get(str(record["interaction"]))
            if reply is not None and not reply.send(payload):
                return False
            closed = dict(current)
            closed["chosen_kind"] = _chosen_kind(current, payload)
            self._close_interaction(closed, how=how, by=by)
            return True

    def answer_interaction(self, interaction: str, answer: dict, *,
                           by: str = "socket") -> bool:
        """One answer from the endpoint: the first one wins."""
        with self._lock:
            record = self._interactions.get(interaction)
            if record is None or record.get("closed_at") is not None:
                return False
            record = dict(record)
        if record["kind"] == "permission":
            option = answer.get("option")
            options = record.get("options") or []
            if not isinstance(option, str) or not any(
                    isinstance(o, dict) and o.get("option") == option
                    for o in options):
                return False
            payload = {"outcome": {"outcome": "selected", "optionId": option}}
        else:
            action = answer.get("action")
            if action not in ("accept", "decline", "cancel"):
                return False
            payload = {"action": action}
            if action == "accept":
                content = answer.get("content")
                payload["content"] = content if isinstance(content, dict) else {}
        return self._answer_record(record, payload, how="answered", by=by)

    def _withdraw(self, params: dict) -> None:
        request_id = params.get("requestId") if "requestId" in params \
            else params.get("id")
        with self._lock:
            match = None
            for record in self._interactions.values():
                if record.get("closed_at") is not None:
                    continue
                reply = self._replies.get(str(record["interaction"]))
                seen = reply.request_id if reply is not None else None
                if seen is not None and (seen == request_id
                                         or str(seen) == str(request_id)):
                    match = dict(record)
                    break
        if match is not None:
            self._close_interaction(match, how="withdrawn", by="policy")

    def _guard_answer(self, record: dict, call: dict) -> bool:
        """Judge one interaction with the guards; True when policy answered it."""
        if self.guards is None:
            return False
        from moxi_turns.guards import ToolCall
        from moxi_turns.guards.run import decide

        tool, reads_name = self._tool_name(call)
        kind = call.get("kind")
        kind = kind if isinstance(kind, str) and kind else "unknown"
        fallback_tool = None if reads_name else kind
        raw = call.get("rawInput")
        tool_input = raw if isinstance(raw, dict) else {}
        agent_id = record.get("agent_id")
        tc = ToolCall(harness=self.name, session_id=record.get("session_id"),
                      agent_id=agent_id if isinstance(agent_id, str) else None,
                      tool=tool, input=tool_input, cwd=self.cwd,
                      env=self.env)
        entries = self.guards.entries
        # The call-step entries judge the call as if at the tool call.
        call_step = decide(entries, tool, tc.agent_id, tool_input, step="call",
                           fallback_tool=fallback_tool, kind=kind)
        if call_step.ask:
            answer = self.guards.ask(tc, call_step.ask, step="call")
            if answer.deny is not None:
                call_step = type(call_step)(call_step.covering, deny=answer.deny,
                                            ask=())
        deny = call_step.deny
        allowed = False
        if deny is None:
            ask_step = decide(entries, tool, tc.agent_id, tool_input, step="ask",
                              fallback_tool=fallback_tool, kind=kind)
            if ask_step.deny is not None:
                deny = ask_step.deny
            elif ask_step.ask:
                answer = self.guards.ask(tc, ask_step.ask, step="ask",
                                         interaction=True)
                deny = answer.deny
                allowed = answer.allowed
        if deny is not None:
            return self._deny_interaction(record, deny)
        if allowed:
            return self._allow_interaction(record)
        return False

    def _deny_interaction(self, record: dict, _reason: str) -> bool:
        if record["kind"] == "question":
            return self._answer_record(record, {"action": "decline"},
                                       how="answered", by="policy")
        for option in record.get("options") or []:
            if isinstance(option, dict) and option.get("kind") == "reject_once":
                return self._answer_record(
                    record, {"outcome": {"outcome": "selected",
                                         "optionId": option.get("option")}},
                    how="answered", by="policy")
        if self.profile.reject_fallback == "cancelled":
            return self._answer_record(record,
                                       {"outcome": {"outcome": "cancelled"}},
                                       how="answered", by="policy")
        return self._answer_record(
            record, {"outcome": {"outcome": "selected",
                                 "optionId": self.profile.reject_fallback}},
            how="answered", by="policy")

    def _allow_interaction(self, record: dict) -> bool:
        if record["kind"] == "question":
            return False
        for option in record.get("options") or []:
            if isinstance(option, dict) and option.get("kind") == "allow_once":
                return self._answer_record(
                    record, {"outcome": {"outcome": "selected",
                                         "optionId": option.get("option")}},
                    how="answered", by="policy")
        return False

    def _permission(self, params: dict) -> object:
        call = self._tool_call_of(params)
        options = params.get("options")
        options = options if isinstance(options, list) else []
        detail = {"title": call.get("title"), "kind": call.get("kind"),
                  "locations": call.get("locations"),
                  "rawInput": call.get("rawInput")}
        record = self._open_interaction(
            "permission", str(call.get("title") or "permission"), detail,
            [_option(o) for o in options if isinstance(o, dict)], None,
            params.get("sessionId"), self._agent_of(call))
        reply = Reply()
        with self._lock:
            self._replies[str(record["interaction"])] = reply
        if self._guard_answer(record, call):
            return reply
        return reply

    def _elicitation(self, params: dict) -> object:
        if params.get("mode", "form") != "form":
            raise AcpError(-32601, "only form elicitation is offered")
        schema = params.get("requestedSchema")
        record = self._open_interaction(
            "question", str(params.get("message") or "question"), {},
            None, schema if isinstance(schema, dict) else {},
            params.get("sessionId"))
        reply = Reply()
        with self._lock:
            self._replies[str(record["interaction"])] = reply
        # A question is judged as the profile's question tool at the ask step.
        if self.profile.question_tool and self.guards is not None:
            from moxi_turns.guards import ToolCall
            from moxi_turns.guards.run import decide

            seen_agent = record.get("agent_id")
            agent_id = seen_agent if isinstance(seen_agent, str) else None
            tc = ToolCall(harness=self.name, session_id=record.get("session_id"),
                          agent_id=agent_id, tool=self.profile.question_tool,
                          input={}, cwd=self.cwd, env=self.env)
            ask_step = decide(self.guards.entries, self.profile.question_tool,
                              agent_id, {}, step="ask",
                              kind=self.profile.question_tool)
            deny = ask_step.deny
            if deny is None and ask_step.ask:
                deny = self.guards.ask(tc, ask_step.ask, step="ask",
                                       interaction=True).deny
            if deny is not None:
                self._answer_record(record, {"action": "decline"},
                                    how="answered", by="policy")
        return reply

    def _agent_of(self, given: dict) -> str | None:
        """The subagent an update or a call belongs to, where the profile can tell."""
        if self.profile.agent_of is not None and (agent := self.profile.agent_of(given)):
            return agent
        with self._lock:
            seen = self._hook_calls.get(str(given.get("toolCallId")))
        return None if seen is None else seen[1]

    def _register_child(self, child_id: str, update: dict) -> None:
        existing = self._children.get(child_id)
        if existing is not None and existing.final:
            return
        status = update.get("status") or update.get("state")
        final = status in ("done", "completed", "failed", "stopped", "cancelled")
        state = {"completed": "done", "cancelled": "stopped"}.get(status, status) \
            if isinstance(status, str) else "running"
        if state not in ("pending", "running", "waiting", "idle", "done", "failed", "stopped"):
            state = "running"
        title = update.get("title") or update.get("description")
        self._children[child_id] = Agent(
            child_id, "subagent", state, final=final,
            description=title if isinstance(title, str) else None)

    def _update(self, update: dict, *, session_id: object = None) -> None:
        kind = update.get("sessionUpdate")
        if not self._replaying:
            self._check_hooks(kind)
        if kind == "config_option_update":
            self._remember_options(update)
            if self.profile.modes and self.session_id is not None:
                self._write_agent_record()
        if kind == "tool_call" and self.profile.starts_background is not None \
                and not self._replaying and self.profile.starts_background(update):
            self._background = True
        queued, turn_id = self._route_update(update, session_id=session_id)
        if not queued and (not self._replaying or self._recording_replay):
            self._chat_update(update, session_id=session_id, turn_id=turn_id)
        if kind == "tool_call_update" and update.get("status") in ("completed", "failed"):
            with self._lock:
                self._hook_calls.pop(str(update.get("toolCallId")), None)

    def _route_update(self, update: dict, *, session_id: object = None,
                      ) -> tuple[bool, str | None]:
        """Route one update to turns; return whether it was queued, and its turn.

        A self-started turn opens here, before the chat item is made, so the item's
        first change already carries the turn id. An update queued while the session
        opens is projected when it is routed again.
        """
        kind = update.get("sessionUpdate")
        with self._lock:
            turn_id = self._turn_id
            if self._replaying:
                return False, turn_id
            if kind == "subagent_update":
                child = update.get("sessionId") or update.get("subagentId") \
                    or update.get("id") or session_id
                if isinstance(child, str) and child and child != self.session_id \
                        and child not in self._own_session_ids:
                    self._register_child(child, update)
                return False, turn_id
            if isinstance(session_id, str):
                if self._opening_updates is not None:
                    if session_id in self._own_session_ids:
                        return False, turn_id
                    self._opening_updates.append((update, session_id))
                    return True, turn_id
                if session_id != self.session_id:
                    if session_id in self._own_session_ids:
                        return False, turn_id
                    if self.session_id is not None or self._own_session_ids:
                        self._register_child(session_id, update)
                        return False, turn_id
            if (child := self._agent_of(update)) is not None:
                if child not in self._children:
                    self._register_child(child, {})
                return False, turn_id
            if kind == "tool_call":
                call_id = update.get("toolCallId") or update.get("id")
                if isinstance(call_id, str) and call_id:
                    if call_id in self._seen_tool_calls:
                        return False, turn_id
                    self._seen_tool_calls.add(call_id)
            open_turn = self._turn_id is not None
            since = None if self._last_closed_at is None \
                else (time.monotonic() - self._last_closed_at) * 1000
            if not open_turn and kind in WORK_UPDATES and (since is None or since > self.profile.late_grace_ms):
                if self.profile.self_start and not self._signal_heard:
                    turn_id = self._open_own_turn()
                    self.endpoint.turn_started(turn_id)
                else:
                    self.late_pieces += 1
            if kind == "agent_message_chunk" and (open_turn or self._turn_id is not None):
                content = update.get("content")
                text = content.get("text") if isinstance(content, dict) else None
                if isinstance(text, str):
                    self._answer.append(text)
            turn_id = self._turn_id
            if self._turn_self_started and self.profile.idle_signal == kind:
                self._turn_id = None
                self._turn_self_started = False
                self._last_closed_at = time.monotonic()
                self.endpoint.turn_ended(turn_id, "answer")
        return False, turn_id

    # -- chat and options -------------------------------------------------------

    def _chat_changed(self, items: list[dict], cursor: int) -> None:
        endpoint = getattr(self, "endpoint", None)
        if endpoint is not None:
            endpoint.chat_items(items, cursor)

    def _chat_update(self, update: dict, *, session_id: object = None,
                     turn_id: str | None = None) -> str | None:
        kind = update.get("sessionUpdate")
        sid = session_id if isinstance(session_id, str) else self.session_id
        agent_id = self._agent_of(update) or (
            sid if sid and sid != self.session_id else None)
        group = f"{agent_id or sid}:{turn_id}:{kind}"
        if kind == "user_message_chunk" and not self._recording_replay:
            return None
        if kind in ("agent_message_chunk", "agent_thought_chunk", "user_message_chunk"):
            content = update.get("content")
            text = content.get("text") if isinstance(content, dict) else content
            if isinstance(text, str) and text:
                return self._chat.append(
                    "thought" if kind == "agent_thought_chunk" else "message", text,
                    group=group,
                    role="user" if kind == "user_message_chunk" else
                    ("agent" if kind == "agent_message_chunk" else None),
                    session_id=sid, agent_id=agent_id, turn_id=turn_id,
                    collapsed=kind == "agent_thought_chunk")
            return None
        if kind == "plan":
            return self._chat.add("plan", plan=copy.deepcopy(update.get("entries") or
                                                               update.get("plan") or []),
                                  session_id=sid, agent_id=agent_id, turn_id=turn_id)
        if kind in ("tool_call", "tool_call_update"):
            call_id = update.get("toolCallId") or update.get("id")
            if not isinstance(call_id, str) or not call_id:
                return None
            fields = {
                "title": update.get("title"),
                "tool_kind": update.get("kind"),
                "status": update.get("status"),
                "input": copy.deepcopy(update.get("rawInput")),
                "content": copy.deepcopy(update.get("content")),
                "locations": copy.deepcopy(update.get("locations")),
                "session_id": sid,
                "agent_id": agent_id,
                "turn_id": turn_id,
            }
            fields = {key: value for key, value in fields.items() if value is not None}
            item_id = f"tool:{sid}:{call_id}"
            if not self._chat.change(item_id, **fields):
                self._chat.add("tool", item_id=item_id, tool_call=call_id, **fields)
            return item_id
        return None

    def chat(self, since: int = 0) -> dict:
        """The in-memory feed, asking a load-capable resumed agent for replay once."""
        replay = False
        with self._lock:
            if self._chat_replay_needed and not self._chat_replayed and self._chat.empty:
                self._chat_replayed = True
                replay = True
        if replay:
            params = {"cwd": self.cwd, "mcpServers": [], "sessionId": self.session_id}
            with self._lock:
                self._replaying = True
                self._recording_replay = True
            try:
                self._call("session/load", params)
            except BaseException:
                with self._lock:
                    self._chat_replayed = False
                raise
            finally:
                with self._lock:
                    self._recording_replay = False
                    self._replaying = False
        with self._lock:
            self_started = self._turn_self_started and self._turn_id is not None
        return {**self._chat.read(since), "turn_self_started": self_started}

    def _remember_options(self, source: object, *, replace: bool = False) -> None:
        if not isinstance(source, dict):
            if replace:
                with self._lock:
                    self._config_options = []
                    self._legacy_modes = {}
            return
        options = source.get("configOptions")
        modes = source.get("modes")
        with self._lock:
            if isinstance(options, list):
                self._config_options = [copy.deepcopy(one) for one in options
                                        if isinstance(one, dict)]
            elif replace:
                self._config_options = []
            if isinstance(modes, dict):
                self._legacy_modes = copy.deepcopy(modes)
            elif replace:
                self._legacy_modes = {}

    def options(self) -> list[dict]:
        with self._lock:
            rows = copy.deepcopy(self._config_options)
            modes = copy.deepcopy(self._legacy_modes)
        if modes and not any(row.get("category") == "mode" for row in rows):
            available = modes.get("availableModes")
            rows.append({"id": "mode", "name": "Mode", "category": "mode",
                         "currentValue": modes.get("currentModeId"),
                         "options": copy.deepcopy(available)
                         if isinstance(available, list) else [], "legacy": True})
        return rows

    def posture(self) -> dict[str, str]:
        """The options that say what the agent asks about, as it last gave them."""
        names = {name for wanted in self.profile.modes.values()
                 for name in self._mode_options(wanted)}
        return {str(row["id"]): row["currentValue"] for row in self.options()
                if row.get("id") in names and isinstance(row.get("currentValue"), str)}

    @staticmethod
    def _mode_options(wanted: str | Mapping[str, str]) -> dict[str, str]:
        return {"mode": wanted} if isinstance(wanted, str) else dict(wanted)

    def _apply_posture(self) -> None:
        """Set the launch's session mode and model and read them back; a session that takes
        neither fails the launch."""
        if self.mode is not None:
            wanted = self._mode_options(self.profile.modes[self.mode])
            order = [self._mode_options(one) for one in self.profile.modes.values()]
            now = self.posture()
            if not (self.keep_stricter and now in order
                    and order.index(now) > order.index(wanted)):
                for name, value in wanted.items():
                    self._set_back(name, value)
                if (now := self.posture()) != wanted:
                    raise ProtocolError(f"{self.profile.title} runs with {now}, not the "
                                        f"{self.mode} mode this launch asked for")
        current = next((row.get("currentValue") for row in self.options()
                        if row.get("id") == "model"), None)
        if (model := self.model or (current if self.profile.resend_model else None)):
            self._set_back("model", model)
        self._write_agent_record()

    def _set_back(self, name: str, value: object) -> None:
        """Set one option and read it back."""
        try:
            offered = self.option_set(name, value)
        except AcpError as exc:
            raise ProtocolError(f"{self.profile.title} would not take {name} {value!r}: "
                                f"{exc}") from exc
        now = next((row.get("currentValue") for row in self.options()
                    if row.get("id") == name), None)
        if not offered or now != value:
            raise ProtocolError(f"{self.profile.title} did not take {name} {value!r}; it "
                                f"has {now!r}")

    def option_set(self, config_id: str, value: object) -> bool:
        rows = self.options()
        option = next((row for row in rows if row.get("id") == config_id), None)
        if option is None:
            return False
        response: object = None
        if option.get("legacy"):
            self._call("session/set_mode", {"sessionId": self.session_id, "modeId": value})
        else:
            response = self._call("session/set_config_option", {
                "sessionId": self.session_id, "configId": config_id, "value": value})
        if isinstance(response, dict) and isinstance(response.get("configOptions"), list):
            self._remember_options(response)
            return True
        with self._lock:
            for row in self._config_options:
                if row.get("id") == config_id:
                    row["currentValue"] = value
            if option.get("legacy"):
                self._legacy_modes["currentModeId"] = value
        return True

    def _watch_agent(self) -> None:
        process = self._proc
        if process is None:
            return
        code = process.wait()
        with self._lock:
            ended_by_host = self._closed
        if not ended_by_host and not self.endpoint.is_gone:
            self.endpoint.on_gone(f"the ACP agent exited with status {code}")

    def _call(self, method: str, params: object = None, *, timeout_s: float = 30):
        return self._connection.call(method, params, timeout_s=timeout_s)

    def _request(self, method: str, params: object = None) -> Future:
        return self._connection.request(method, params)

    def _notify(self, method: str, params: object = None) -> None:
        self._connection.notify(method, params)

    @property
    def _connection(self) -> Connection:
        if self._conn is None:
            raise ProtocolError("the ACP agent is not connected")
        return self._conn


def launch(profile: Profile, *, cwd: str | os.PathLike, env: Mapping[str, str] | None = None,
           resume: str | None = None, instructions: str | None = None,
           launch_options: Mapping[str, object] | None = None,
           needs_guards: bool = False, agent_args: tuple[str, ...] = (),
           mode: str | None = None, keep_stricter: bool = False,
           model: str | None = None) -> tuple[AcpHost, Endpoint]:
    """Create, open and start one ACP endpoint."""
    host = AcpHost.of(profile)(profile, cwd=cwd, env=env, resume=resume,
                               instructions=instructions, launch=launch_options,
                               needs_guards=needs_guards, agent_args=agent_args, mode=mode,
                               keep_stricter=keep_stricter, model=model)
    endpoint = Endpoint(host, env=host.env)
    endpoint.prepare()
    try:
        host.start()
        endpoint.open()
    except BaseException:
        endpoint.stop("the ACP launch failed")
        raise
    return host, endpoint


def main(argv: list[str] | None = None) -> int:
    from moxi import exit as moxi_exit
    from moxi import proc as moxi_proc

    from moxi_turns.codex_host import _Life, _Stopped, _why

    parser = argparse.ArgumentParser(prog="moxi-turns-acp-host")
    parser.add_argument("--harness", required=True)
    parser.add_argument("--cwd", required=True)
    parser.add_argument("--resume")
    parser.add_argument("--instructions-file")
    parser.add_argument("--needs-guards", action="store_true")
    parser.add_argument("--agent-arg", action="append", default=[], metavar="WORD",
                        help="a word for the agent's own command line; repeatable")
    parser.add_argument("--mode", help="the session mode to set, by the launcher's name")
    parser.add_argument("--keep-stricter", action="store_true",
                        help="leave a stricter mode the person set in the harness")
    parser.add_argument("--model", help="the model to set once the session is open")
    args = parser.parse_args(argv)
    instructions = Path(args.instructions_file).read_text(encoding="utf-8") \
        if args.instructions_file else None
    life = _Life()
    life.install()
    if moxi_proc.lifeline_kind() is not None:
        moxi_proc.lifeline(on_close=life.on_lifeline)
    endpoint = None
    try:
        _host, endpoint = launch(get(args.harness), cwd=args.cwd, resume=args.resume,
                                 instructions=instructions,
                                 needs_guards=args.needs_guards,
                                 agent_args=tuple(args.agent_arg), mode=args.mode,
                                 keep_stricter=args.keep_stricter, model=args.model)
        while not endpoint.wait_closed(0.5):
            pass
    except _Stopped:
        life.armed = False
        if endpoint is None:
            print(f"moxi-turns-acp-host: the launch was stopped before the session was "
                  f"ready ({life.reason})", file=sys.stderr, flush=True)
            return moxi_exit.ERROR
        endpoint.stop(f"the ACP host was stopped ({life.reason})")
    except Exception as exc:  # noqa: BLE001 -- the launch failure is printed for its caller
        life.armed = False
        if endpoint is not None:
            endpoint.stop(f"the ACP host failed: {exc}")
        print(f"moxi-turns-acp-host: the ACP launch failed: {_why(exc)}", file=sys.stderr,
              flush=True)
        return moxi_exit.ERROR
    life.armed = False
    return moxi_exit.OK


__all__ = ["AcpHost", "launch", "main"]
