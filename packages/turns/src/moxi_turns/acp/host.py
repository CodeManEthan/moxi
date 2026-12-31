"""The shared ACP v1 host and turns adapter."""

from __future__ import annotations

import argparse
import base64
import copy
import contextlib
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import Future, wait as wait_for
from dataclasses import replace
from pathlib import Path

from moxi_turns import codex_hooks, protocol
from moxi_turns.endpoint import Endpoint, package_version
from moxi_turns.harness import CommandRequest, Delivery, Harness, Live
from moxi_turns.host_life import _Life, _Stopped
from moxi_turns.results import (SOUND_TYPE, Agent, Agents, Failed, Passed, Ran, Refused,
                                StopFacts, check_sound)

from . import mcp
from .chat import READ_BYTES, Chat, has_run
from .hookcmd import form_command
from .profiles import (GuardReach, HookLaunch, HookPath, HookUnplaced, ProcessConfig,
                       ProcessLaunch, Profile, get)
from .wire import AcpError, Connection, ProtocolError, Reply

try:
    from moxi import mentions
except ImportError:  # A released core from before the reading of `@` names.
    mentions = None

OUTCOMES = {
    "cancelled": "aborted",
    "end_turn": "answer",
    "max_tokens": "error",
    "max_turn_requests": "error",
    "refusal": "refusal",
}
WORK_UPDATES = frozenset({"agent_message_chunk", "agent_thought_chunk", "plan", "tool_call"})
#: ACP's error code for a call that needs a sign-in first.
AUTH_REQUIRED = -32000
#: How long an agent that failed `initialize` gets to end, to tell one that stopped at its
#: start from a program that speaks something else.
START_END_WAIT_S = 2
#: The updates that show the agent acted on the open prompt. A new usage reading does too.
ANSWER_UPDATES = WORK_UPDATES | {"subagent_update", "tool_call_update"}
#: What a sender reads of a prompt that ended with nothing from the agent.
NO_ANSWER = "the agent gave no answer to it"
#: Who a delivery is from when a person typed it: the Sessions page.
PAGE = "page"
#: How long a step of the start waits where the profile sets no deadline, and the least a
#: session open gets, in seconds.
STEP_WAIT_S = 30.0
#: How long the start is quiet before it says what it waits for, in seconds.
WAITING_AFTER_S = 5.0
#: How often the start looks again for a plugin's mark that may come late, in seconds.
PLUGIN_MARK_POLL_S = 0.05
METADATA_UPDATES = frozenset({
    "available_commands_update",
    "config_option_update",
    "current_mode_update",
    "session_info_update",
    "usage_update",
})
#: The option categories a launch sets, in the order they are set: a model decides the
#: thought levels it offers.
OPTION_ORDER = ("model", "thought_level", "mode")
#: How long a compaction sent as a prompt may take, in seconds.
COMPACT_S = 600.0
#: How old an agent's log file gets before a later launch removes it, in days.
LOG_KEEP_DAYS = 14


#: The waits before a prompt refused as busy is sent again, in seconds.
BUSY_WAITS = (2.0, 4.0, 8.0, 16.0)
#: The least a hook's ping waits for its answer, in seconds, and how much longer the
#: harness may take to run the ping itself.
HOOK_WAIT_S, HOOK_MARGIN_S = 3.0, 5.0
#: How long a prompt response may follow a private turn-end signal.
IDLE_WAIT_S = 0.3
#: The fields of a tool call a permission request may leave to the call's own updates.
CALL_FIELDS = ("name", "title", "kind", "rawInput", "locations")
#: The most of a retried request's failure message a retry line shows.
RETRY_MESSAGE_CHARS = 200
#: How many settled subagents' calls the host keeps each one's subagent for.
SETTLED_CALLS_KEPT = 1_000


class _GuardHooksLost(RuntimeError):
    """A covering guard lost the hook path that lets it judge calls."""


def _timed_out(method: str, timeout_s: float) -> str:
    """Why a call the agent never answered ended, for a person."""
    return f"ACP {method} timed out after {timeout_s:g} s"


def _system_name(system: str) -> str:
    """A `sys.platform` value in words for a person."""
    return {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}.get(system, system)


class _HookServer(codex_hooks.IpcHookServer):
    """The host's hook server: calls are judged by the guards, session start takes the
    held context, and a stop hook asks whether the turn may end."""

    def answer(self, params) -> dict:
        params = params if isinstance(params, dict) else {}
        given = params.get("input")
        sid = given.get("session_id") if isinstance(given, dict) else None
        mine = sid is not None and sid == self.harness.session_id
        if self.harness.owns_session(sid):
            self.harness.hook_from(sid)
        event = params.get("event")
        if event not in ("SessionStart", "Stop"):
            return super().answer(params)
        reply = {}
        if mine and not given.get("agent_id"):
            reply = {"context": self.harness.take_start_context()} \
                if event == "SessionStart" else {"block": self.harness.stop_hook()}
        path = self.harness.profile.hooks
        render = path.render if isinstance(path, HookPath) and path.render is not None \
            else codex_hooks.render_claude
        return {"ok": True, "block": bool(reply.get("block")),
                "line": render(event, reply)}


def _starts_with_slash(text: str) -> bool:
    """Whether `text` starts with `/` once white space and byte order marks are past: what
    a harness can read as one of the person's commands."""
    first = next((c for c in text if not c.isspace() and c != "\ufeff"), "")
    return first == "/"


def _takes_audio(capabilities) -> bool:
    """Whether an agent's `agentCapabilities` say its prompts may hold `audio` blocks."""
    prompt = capabilities.get("promptCapabilities") if isinstance(capabilities, dict) \
        else None
    return isinstance(prompt, dict) and prompt.get("audio") is True


def _as_plain_text(text: str, by: str | None) -> str:
    """`text` under a line of the host's own, so that it can't be read as a command."""
    name = "".join(c for c in by or ""
                   if unicodedata.category(c) not in ("Cc", "Zl", "Zp")).strip()
    return f"Message from {name}:\n\n{text}" if name else f"Message:\n\n{text}"


def _prompt_texts(text: str, by: str | None, context: Iterable[str], *,
                  plain: Callable[[str], str] | None = None) -> list[str]:
    """The texts of one prompt: what was sent, then Moxi's own `context`. An agent may read
    them joined with nothing between, so the first that isn't blank goes in as plain text
    where it starts with a slash, unless a person typed it on the page, and each one after
    it starts after a blank line. What was sent is never changed at its end. `plain`, where
    given, rewrites each text but one typed on the page before the slash is looked for, and
    the line put above it."""
    keep = plain or (lambda one: one)
    texts = [text if by == PAGE else keep(text), *(keep(one) for one in context)]
    first = next((at for at, one in enumerate(texts) if one.replace("\ufeff", "").strip()), None)
    if first is None:
        return texts
    if _starts_with_slash(texts[first]) and (first > 0 or by != PAGE):
        texts[first] = keep(_as_plain_text(texts[first], by if first == 0 else None))
    return texts[:first + 1] + [f"\n\n{one}" for one in texts[first + 1:]]


def _counted(usage: object) -> bool:
    """Whether a usage reading holds any number above zero."""
    if isinstance(usage, Mapping):
        return any(_counted(one) for one in usage.values())
    return isinstance(usage, (int, float)) and not isinstance(usage, bool) and usage > 0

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
                 off_posture: bool = False, model: str | None = None):
        if mode is not None and mode not in profile.modes:
            raise ValueError(f"{profile.title} has no session mode {mode!r}")
        self.profile = profile
        self.agent_args = tuple(agent_args)
        self._launch_argv: tuple[str, ...] = ()
        self.mode = mode
        #: Whether a stricter mode the person set in the harness stays.
        self.keep_stricter = keep_stricter
        self.model = model
        #: The server turns' hooks or plugin ask, once one is started.
        self.hook_server: codex_hooks.IpcHookServer | None = None
        #: The name of its address.
        self.hooks: str | None = None
        #: Whether a hook of this launch has reached the host.
        self.hook_heard = False
        self._hook_launch: HookLaunch | None = None
        self._hook_ping: Path | None = None
        self._hook_snapshot: bytes | None = None
        self._hook_matcher: str | None = None
        #: The sessions this launch's own hook was heard from, and those of them, with the
        #: host's own, that a clear left behind.
        self._hooked_sessions: set[str] = set()
        self._hook_context: str | None = None
        #: Why the session ends once its turn does: its hooks never ran.
        self._unguarded: str | None = None
        self._calls: dict[str, dict] = {}
        self._hook_calls: dict[str, tuple[str, str | None]] = {}
        #: The title of each running call's first update, by call id.
        self._call_titles: dict[str, str] = {}
        #: What the open prompt sent, for a busy agent to be sent again.
        self._blocks: list[dict] = []
        self._retry: threading.Timer | None = None
        self._idle_timer: threading.Timer | None = None
        self._signal_heard = False
        self._cancel_sent = False
        #: The turn the agent began whose Cancel the chat said its work outlives.
        self._spared_turn: str | None = None
        self._stop_passed = False
        #: The current turn's prompts with their origins, for a guard that reads them.
        self._prompts: list[tuple[str | None, str]] = []
        self._background = False
        self._busy_tries = 0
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
        self._delivery_id: str | None = None
        self._turn_activity = False
        #: The last usage the agent gave: it gives it again after a prompt it dropped.
        self._usage: dict | None = None
        self._turn_self_started = False
        self._last_closed_at: float | None = None
        self._answer: list[str] = []
        self._first_prompt_context: str | None = None
        self._start_context: str | None = None
        self._closed = False
        self._started = False
        self._stop_held = False
        self._replaying = False
        self._recording_replay = False
        self._chat_replay_needed = False
        self._chat_replayed = False
        self._seen_tool_calls: set[str] = set()
        self._children: dict[str, Agent] = {}
        #: The subagents a profile's child mark showed, and the calls it gave each, by call
        #: id, until they end; a call settled while open moves to the settled ones, the
        #: longest settled first, until it is told of again.
        self._marked_children: set[str] = set()
        self._child_calls: dict[str, str] = {}
        self._settled_calls: dict[str, str] = {}
        #: The open prompt's retry lines, by chat item id.
        self._retry_lines: dict[str, dict] = {}
        self._own_session_ids: set[str] = set()
        self._opening_updates: list[tuple[dict, str]] | None = None
        self._sessions_resolved = profile.sessions
        self.mcp = mcp.Plan()
        self.process_config = ProcessConfig()
        self._pre_tool_complete = profile.pre_tool_complete
        self.needs_guards = needs_guards
        self.off_posture = off_posture
        self.guards = None
        self.exit_warning: str | None = None
        self._interactions: dict[str, dict] = {}
        self._replies: dict[str, Reply] = {}
        self._profile_answers: dict[str, object] = {}
        self._config_options: list[dict] = []
        self._legacy_modes: dict = {}
        #: The value each option category is kept at, over loads and clears: the model on
        #: every profile, the launch's or the person's last pick in the chat, and every
        #: category where the profile keeps options.
        self._wanted: dict[str, str] = {
            category: str(self.launch[category]) for category in OPTION_ORDER
            if self.launch.get(category)} if profile.keeps_options else {}
        if model:
            self._wanted.setdefault("model", str(model))
        if profile.default_mode is not None:
            self._wanted.setdefault("mode", profile.default_mode)
        #: Each option the harness's answer to a set read back at a new value: the value
        #: before, the value set, and the first turn that began after the set (None until
        #: one begins). An update after the answer that still names the one before is
        #: late, and doesn't undo the set, until that turn ends (`_remember_options`).
        self._answered: dict[str, tuple[object, object, str | None]] = {}
        #: Steers sent into the open turn, in order, until that turn's prompt returns.
        self._steers: list[Delivery] = []
        #: Each sent steer's request, by delivery id, until the turn it opens adopts it.
        self._steer_requests: dict[str, Future] = {}
        #: The id of the turn the next held steer is about to open.
        self._next_turn: str | None = None
        #: What the agent did for each steer whose turn isn't open yet, by delivery id: the
        #: steers it acted on, and its answer's text so far.
        self._steer_acted: set[str] = set()
        self._steer_answers: dict[str, list[str]] = {}
        self._compacting = False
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
                                  reads_name=self.profile.reads_name,
                                  acp_match=True)
        self.guards.reload()
        self.hooks = codex_hooks.hooks_name(endpoint.name)
        self._say_uncovered()

    def _say_uncovered(self) -> None:
        """Name the guards that are on and judge none, or not all, of this session's calls."""
        if isinstance(self.profile.hooks, HookPath) and (left := self._not_covering()):
            print(f"moxi-turns-acp-host: {', '.join(left)} name no {self.profile.title} "
                  "tool, so they judge none of this session's calls", file=sys.stderr,
                  flush=True)
        if by_kind := self._judging_asks_alone():
            print(f"moxi-turns-acp-host: {', '.join(by_kind)} name only ACP kinds of call, "
                  f"and {self.profile.title}'s hook gives no kind, so they judge a call only "
                  f"when {self.profile.title} asks about it", file=sys.stderr, flush=True)
        if no_tool := self._judging_no_hooked_kind():
            print(f"moxi-turns-acp-host: {', '.join(no_tool)} name only ACP kinds of call "
                  f"that no tool at {self.profile.title}'s hook has, so they judge a call "
                  f"only when {self.profile.title} asks about it", file=sys.stderr,
                  flush=True)

    def _judging_no_hooked_kind(self) -> list[str]:
        """The call-step guards that name only ACP kinds, where the harness's hook knows
        its tools by kind and has none of theirs."""
        if self.guards is None or not isinstance(self.profile.hooks, HookPath) \
                or not self.profile.kind_tools:
            return []
        return [e.id for e in self.guards.entries if e.step == "call" and e.by_kind
                and not self._hook_entry(e).calls]

    def _not_covering(self) -> list[str]:
        """The guards that are on and name no tool of this harness."""
        loaded = self.guards.loaded if self.guards is not None else None
        return [] if loaded is None else [
            o.id for o in loaded.on if not o.guard.patterns(self.name)
            and not o.guard.patterns("acp")]

    def _judging_asks_alone(self) -> list[str]:
        """The guards that are on and match by ACP kind alone, where the harness's hook
        gives no kind: only its permission requests reach them."""
        loaded = self.guards.loaded if self.guards is not None else None
        if loaded is None or not isinstance(self.profile.hooks, HookPath) \
                or self.profile.tool_kind is not None:
            return []
        return [o.id for o in loaded.on if not o.guard.patterns(self.name)
                and o.guard.patterns("acp")]

    def start(self) -> str:
        """Start and initialize the agent, create or resume its session, and announce it.
        A refusal the profile knows is raised in its words."""
        try:
            return self._start()
        except Exception as exc:
            if isinstance(exc, TimeoutError) and not str(exc):
                raise ProtocolError(f"{self.profile.title} gave no answer in time while its "
                                    "session was starting") from exc
            why = self._why_refused(exc)
            if why is None:
                raise
            raise ProtocolError(why) from exc

    def _why_refused(self, exc: Exception) -> str | None:
        if self.profile.refused is not None and (why := self.profile.refused(exc)):
            return why
        if self._proc is None or not self.profile.exit_codes or isinstance(exc, AcpError):
            return None
        try:
            code = self._proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            return None
        return self._ended(code) if code in self.profile.exit_codes else None

    def _ended(self, code: int) -> str:
        why = self.profile.exit_codes.get(code)
        return f"the ACP agent exited with status {code}" + (f": {why}" if why else "")

    @property
    def agent_version(self) -> str | None:
        """The version the agent's own `initialize` answer reports (`agentInfo.version`),
        for the endpoint's `session` answer; None when it reported none."""
        version = self.agent_info.get("version")
        return version if isinstance(version, str) and version else None

    def held_guards(self) -> tuple[str, ...] | None:
        """The ids of the guards this session runs, for a harness that runs turns' own hook:
        known only once that hook was heard from the session open now, and on the version
        its guard tool list was read from, since a tool a later version adds may reach no
        guard; None otherwise. A profile with no `guard_list_tested` has its version
        unchecked: its guards are given on any version."""
        if self.guards is None or not isinstance(self.profile.hooks, HookPath):
            return None
        with self._lock:
            heard = self.hook_heard and self._unguarded is None
        read_from = self.profile.guard_list_tested
        if not heard or (read_from is not None
                         and self.agent_info.get("version") != read_from):
            return None
        return tuple(dict.fromkeys(entry.id for entry in self.guards.entries))

    def _covering(self) -> list[str]:
        """The guards that judge this harness's calls before they run."""
        return [] if self.guards is None else \
            [e.id for e in self.guards.entries if e.step == "call"]

    def _serve_plugin(self, agent_env: dict[str, str]) -> None:
        """Serve the guard table the agent's plugin asks, where the launch needs one, and
        name its address in `agent_env`."""
        if self.process_config.plugin_contact is None:
            return
        assert self.hooks is not None
        server = codex_hooks.IpcHookServer(self, self.hooks,
                                           render=codex_hooks.render_opencode)
        try:
            server.start()
        except OSError as exc:
            reason = self.process_config.plugin_failure or "the plugin is required"
            raise ValueError(f"{reason}; turns could not serve its guard table: {exc}") \
                from exc
        self.hook_server = server
        from moxi_turns.opencode_plugin import HOST_ENV

        agent_env[HOST_ENV] = self.hooks

    def _register_hooks(self, agent_env: Mapping[str, str]) -> tuple[str, ...]:
        """Serve this launch's hooks and return the flags that name them. Where they can't
        be placed, a launch some guard covers is refused, and any other goes on without."""
        path = self.profile.hooks
        if not isinstance(path, HookPath):
            return ()
        self._remove_hooks()
        try:
            if sys.platform not in path.systems:
                raise HookUnplaced(f"turns' hooks are not proved on {_system_name(sys.platform)}")
            from moxi.paths import script

            entries = self.guards.entries if self.guards is not None else ()
            wait_s = max([HOOK_WAIT_S, *(e.deadline_ms / 1000 + 1 for e in entries)])
            name = self.hooks
            assert name is not None
            judged = [self._hook_entry(e) for e in entries if e.step == "call"]
            table = codex_hooks.refuse_table(judged)
            pre_matcher = codex_hooks.matcher(
                pattern for entry in judged for pattern in entry.calls)
            ping = script(codex_hooks.PING_SCRIPT)
            commands = []
            for event in path.events:
                words = [str(ping), event, "--hooks", name,
                         "--wait-s", f"{wait_s:g}"]
                if event == "PreToolUse" and table is not None:
                    words += ["--refuse-unanswered", table]
                if event == "PostToolUse":
                    for tool in self.endpoint.after_tool_io:
                        words += ["--io-tool", tool]
                commands.append((event, form_command(words, shell=path.shell),
                                 math.ceil(wait_s + HOOK_MARGIN_S)))
            launch = HookLaunch(agent_env, str(self.endpoint.dir), tuple(commands),
                                cwd=self.cwd, hooks_name=name, pre_matcher=pre_matcher)
            flags = path.place(launch)
            snapshot = path.snapshot(launch) if path.snapshot is not None else None
            server = _HookServer(self, name, render=path.render)
            server.start()
        except (HookUnplaced, OSError, ValueError) as exc:
            if covering := self._covering():
                raise ValueError(
                    f"{self.profile.title} would run calls that {', '.join(covering)} "
                    f"covers without asking it: {exc}") from exc
            print(f"moxi-turns-acp-host: no hooks this session: {exc}", file=sys.stderr,
                  flush=True)
            return ()
        self.hook_server = server
        self._hook_launch = launch
        self._hook_ping = ping
        self._hook_snapshot = snapshot
        self._hook_matcher = pre_matcher
        return tuple(flags)

    def _cli_env(self, settings: Mapping[str, object]) -> dict[str, str]:
        """The agent environment after an adapter's own-or-bundled CLI choice."""
        env = dict(self.env)
        choice = self.profile.own_cli
        if choice is None:
            return env
        variable, command = choice
        bundled = settings["acp.bundled_cli"] if "acp.bundled_cli" in settings else []
        if isinstance(bundled, (list, tuple)) and self.name in bundled:
            env.pop(variable, None)
            return env
        found = shutil.which(command, path=env.get("PATH"))
        if found is None:
            raise ValueError(
                f"{self.profile.title} over ACP defaults to your own {command}, but it is "
                f"not on PATH; install {command}, or add {self.name!r} to turns' "
                "acp.bundled_cli setting")
        own = self.profile.own_cli_program
        env[variable] = found if own is None else own(found)
        return env

    def _guard_hook_reason(self, detail: str) -> str | None:
        """Why losing a hook path is fatal where a guard covers this harness."""
        covering = self._covering()
        if not covering:
            return None
        return (f"{self.profile.title} would run calls that {', '.join(covering)} covers "
                f"without asking it: {detail}")

    def _check_hook_file(self) -> None:
        """Check that a file-backed hook path still holds exactly what was placed."""
        path = self.profile.hooks
        launch = self._hook_launch
        if not isinstance(path, HookPath) or launch is None:
            return
        if path.check is not None:
            try:
                detail = path.check(launch)
            except (HookUnplaced, OSError, ValueError) as exc:
                detail = str(exc)
            if detail is not None and (reason := self._guard_hook_reason(detail)) is not None:
                raise _GuardHooksLost(reason)
        if path.snapshot is None:
            return
        try:
            found = path.snapshot(launch)
            detail = None if found == self._hook_snapshot else \
                "turns' managed hook file changed after it was placed"
        except (HookUnplaced, OSError, ValueError) as exc:
            detail = str(exc)
        if detail is not None and (reason := self._guard_hook_reason(detail)) is not None:
            raise _GuardHooksLost(reason)

    def _check_hook_ping(self) -> None:
        """Check that the exact ping named in this session's hook file can still run."""
        ping = self._hook_ping
        if ping is None or (ping.is_file() and os.access(ping, os.X_OK)):
            return
        detail = f"turns' hook ping ({ping}) is no longer installed"
        if (reason := self._guard_hook_reason(detail)) is not None:
            raise _GuardHooksLost(reason)

    def _start(self) -> str:
        from moxi import proc

        settings = self.endpoint._config.start()
        v2 = settings["acp.v2_harnesses"] if "acp.v2_harnesses" in settings else []
        if isinstance(v2, (list, tuple)) and self.name in v2:
            raise ValueError(f"{self.name} requests ACP v2, but this turns has only a v1 layer")
        self._refuse_unproved_no_ask()
        command = self.profile.argv(settings, self.env)
        if not command:
            raise ValueError(f"the {self.profile.title} ACP command is empty")
        if self.instructions and self.profile.instructions == "none":
            raise ValueError(f"{self.profile.title} takes no instructions from Moxi, so a "
                             "launch that brings some is refused")
        if self.profile.launch_rule is not None and (why := self.profile.launch_rule(
                {**self.launch, "session_mode": self.mode, "cwd": self.cwd,
                 "env": self.env}, None)):
            raise ValueError(why)
        if self.resume is not None and self.profile.before_resume is not None \
                and (why := self.profile.before_resume(self.resume, self.env)):
            raise ValueError(why)
        self._check_session_files()
        self._say_guard_reach()
        for note in self.profile.launch_notes:
            print(f"moxi-turns-acp-host: {note}", file=sys.stderr, flush=True)
        argv = (*command, *self.agent_args, *self._own_flags())
        self._launch_argv = argv
        servers, notes = self._mcp_servers()
        if (why := self._guard_gaps(self._wanted.get("mode"), argv, servers)) is not None:
            raise ValueError(why)
        if self.profile.guard_gap is not None and self._covering() \
                and (gap := self.profile.guard_gap(self.env, argv)):
            print(f"moxi-turns-acp-host: {gap}", file=sys.stderr, flush=True)
        agent_env = self._configure(argv, servers, self._cli_env(settings), command=command)
        self._serve_plugin(agent_env)
        argv = (*argv, *self._register_hooks(agent_env))
        process = proc.tie(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            cwd=self.cwd,
            env=agent_env,
        )
        assert process.stdin is not None and process.stdout is not None
        self._proc = process
        self.agent_pid = process.pid
        identity = proc.identity(process.pid)
        self.agent_started = None if identity is None else identity.started
        self._conn = Connection(process.stdout, process.stdin, handler=self._incoming)
        self._write_agent_record()
        try:
            initialized = self._call("initialize", self._initialize_params()) \
                if self.profile.is_agent is not None else \
                self._start_call("initialize", self._initialize_params(),
                                 self._start_left_s())
        except (AcpError, ProtocolError) as exc:
            if self.profile.is_agent is None:
                raise
            raise ProtocolError(f"{self._no_answer(argv, process)} ({exc})") from exc
        if not isinstance(initialized, dict):
            raise ProtocolError("initialize returned no object")
        selected = initialized.get("protocolVersion")
        if selected != 1:
            raise ProtocolError(f"the agent selected ACP {selected!r}; this host has v1")
        self.protocol_version = selected
        self.agent_info = initialized.get("agentInfo") \
            if isinstance(initialized.get("agentInfo"), dict) else {}
        self._take_agent_fields()
        self.agent_capabilities = initialized.get("agentCapabilities") \
            if isinstance(initialized.get("agentCapabilities"), dict) else {}
        auth = initialized.get("authMethods")
        self.auth_methods = tuple(
            str(item.get("id")) for item in auth
            if isinstance(item, dict) and item.get("id")) if isinstance(auth, list) else ()
        self._warn_guard_list_version()
        if self.profile.is_agent is not None and not self.profile.is_agent(initialized):
            raise ProtocolError(self._wrong_agent(argv))
        if self.profile.server_name and self.agent_info.get("name") != self.profile.server_name:
            raise ProtocolError(f"expected {self.profile.server_name}, got "
                                f"{self.agent_info.get('name') or 'an unnamed agent'}")
        check = self.process_config.initialize_check
        if check is not None and (why := check(self.agent_info)) is not None:
            raise ValueError(why)
        mark_due = self._confirm_plugin()
        self._write_agent_record()
        self._resolve_sessions()
        self.mcp = self._plan_mcp(servers, notes)
        self._write_agent_record()
        start_context = self.endpoint.ready("startup" if self.resume is None else "resume",
                                            None, announce=False)
        self._start_context = start_context
        response = self._open_session(start_context, resume=self.resume is not None)
        self._remember_options(response)
        if self.resume is not None:
            session_id = self.resume
        else:
            session_id = response.get("sessionId") if isinstance(response, dict) else None
            if not isinstance(session_id, str) or not session_id:
                raise ProtocolError("the session response has no sessionId")
        self.session_id = session_id
        if mark_due:
            self._await_plugin()
        self._apply_options(strict=True)
        self._apply_posture()
        self._write_agent_record()
        self._started = True
        self.endpoint.identify(session_id, ready="startup" if self.resume is None else "resume")
        self._set_capabilities()
        threading.Thread(target=self._watch_agent, name="moxi-acp-agent-wait",
                         daemon=True).start()
        return session_id

    def _own_flags(self) -> tuple[str, ...]:
        """The flags this launch adds to the agent's command: its log file, and each extra
        folder."""
        flags: list[str] = []
        if self.profile.log_flag is not None:
            flags += [self.profile.log_flag, str(self._log_file())]
        given = self.launch.get("add_dir")
        extra_dirs = given if isinstance(given, (list, tuple)) else ()
        if extra_dirs and self.profile.add_dir_flag is None:
            raise ValueError(f"{self.profile.title} takes no extra folders")
        for one in extra_dirs:
            flags += [str(self.profile.add_dir_flag), str(one)]
        return tuple(flags)

    def _log_file(self) -> Path:
        """This launch's agent log, in turns' state folder. Logs of the same harness there
        older than `LOG_KEEP_DAYS` are removed."""
        from moxi.paths import Layout

        logs_dir = Layout("turns").state_dir(self.env) / "acp-logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        oldest = time.time() - LOG_KEEP_DAYS * 86400
        for old in logs_dir.glob(f"{self.name}-*.log"):
            with contextlib.suppress(OSError):
                if old.stat().st_mtime < oldest:
                    old.unlink()
        return logs_dir / f"{self.name}-{self.endpoint.name}.log"

    def _guard_gaps(self, mode: str | None, argv: tuple[str, ...] | None = None,
                    servers: Mapping[str, object] | None = None) -> str | None:
        """Why the profile refuses this launch, or a session in `mode`, before a call."""
        if self.profile.guard_check is None:
            return None
        launch = ProcessLaunch(argv=argv or self._launch_argv, cwd=self.cwd, env=self.env,
                               servers=servers or {}, mode=mode,
                               guards=self.guards.entries if self.guards is not None else ())
        return self.profile.guard_check(launch)

    def _warn_guard_list_version(self) -> None:
        """Say when the running agent is not the version its guard tool list came from."""
        read_from = self.profile.guard_list_tested
        running = self.agent_info.get("version")
        if read_from is None or not isinstance(running, str) or running == read_from:
            return
        print(f"moxi-turns-acp-host: {self.profile.title}'s guard tool list was read from "
              f"{read_from}, but this agent reports {running}; a tool added later may not "
              "be listed", file=sys.stderr, flush=True)

    def _wrong_agent(self, argv: tuple[str, ...]) -> str:
        return (f"{argv[0]} did not answer as {self.profile.title} does; another program "
                f"may have that name: name {self.profile.title}'s own command for "
                f"{self.name} in turns' acp.commands")

    def _no_answer(self, argv: tuple[str, ...], process: subprocess.Popen) -> str:
        """Why `initialize` failed: the program ended first, or it is another one."""
        try:
            code = process.wait(timeout=START_END_WAIT_S)
        except subprocess.TimeoutExpired:
            return self._wrong_agent(argv)
        return (f"{argv[0]} ended with status {code} before it answered; what it printed is "
                f"in this launch's log, above this line. If it is not {self.profile.title}, "
                f"name {self.profile.title}'s own command for {self.name} in turns' "
                "acp.commands")

    def _check_session_files(self) -> None:
        """Refuse to open a session where the files the harness reads as it opens one take
        it off the default posture, unless the launch allows that, or keep calls from a
        guard that is on."""
        check = self.profile.off_posture
        reason = None if check is None or self.off_posture else check(self.cwd, self.env)
        if reason:
            raise ValueError(f"{self.profile.title} can't be shown to ask permission as it "
                             f"does by default: {reason}; change that file, or launch with "
                             "--off-posture to allow it")
        reach = self._guard_reach()
        if reach is not None and reach.refuse is not None:
            raise ValueError(reach.refuse)

    def _guard_reach(self) -> GuardReach | None:
        loaded = self.guards.loaded if self.guards is not None else None
        if self.profile.guard_reach is None or loaded is None:
            return None
        return self.profile.guard_reach(loaded.on, self.cwd, self.env)

    def _say_guard_reach(self) -> None:
        reach = self._guard_reach()
        if reach is not None and reach.said is not None:
            print(f"moxi-turns-acp-host: {reach.said}", file=sys.stderr, flush=True)

    def _start_left_s(self) -> float:
        """What is left of the profile's start deadline, or one step's wait without one."""
        deadline = self.process_config.start_deadline
        return STEP_WAIT_S if deadline is None else max(0.05, deadline - time.monotonic())

    def _start_call(self, method: str, params: object, timeout_s: float) -> object:
        """One call of the start. It says what the profile says it waits for once the call
        has taken `WAITING_AFTER_S`, and gives the profile's reason past `timeout_s`."""
        future = self._request(method, params)
        waiting = self.process_config.start_waiting
        ends = time.monotonic() + timeout_s
        if waiting is not None and timeout_s > WAITING_AFTER_S:
            if wait_for([future], timeout=WAITING_AFTER_S).not_done:
                print(waiting, file=sys.stderr, flush=True)
        if wait_for([future], timeout=max(0.0, ends - time.monotonic())).not_done:
            raise TimeoutError(self.process_config.start_timeout_failure
                               or self._unanswered_call(method, timeout_s))
        try:
            return future.result()
        except AcpError as exc:
            if exc.code == AUTH_REQUIRED and self.profile.sign_in_with is not None:
                raise ValueError(self._signed_out()) from exc
            raise

    def _confirm_plugin(self) -> bool:
        """Read and remove the per-launch mark turns' OpenCode plugin wrote at load. True
        when it isn't there yet and the profile lets it come after `initialize`
        (`Profile.plugin_mark_late`), so the start goes on looking (`_await_plugin`). There
        a file that is empty or holds only the value's beginning isn't there yet: the plugin
        is still writing it."""
        contact = self.process_config.plugin_contact
        if contact is None:
            return False
        path, wanted = contact
        try:
            got = path.read_text(encoding="utf-8")
        except OSError:
            if self.profile.plugin_mark_late:
                return True
            got = None
        if self.profile.plugin_mark_late and got != wanted and wanted.startswith(got):
            return True
        with contextlib.suppress(OSError):
            path.unlink()
        if got != wanted:
            raise ValueError(self.process_config.plugin_failure
                             or "turns' OpenCode plugin did not load")
        return False

    def _await_plugin(self) -> None:
        """Look for the plugin's mark until the start's deadline, with the session open and
        not yet announced, and refuse the launch when it doesn't come."""
        ends = time.monotonic() + self._start_left_s()
        while self._confirm_plugin():
            if time.monotonic() >= ends:
                with contextlib.suppress(OSError):
                    self.process_config.plugin_contact[0].unlink()
                raise ValueError(self.process_config.plugin_failure
                                 or "turns' OpenCode plugin did not load")
            time.sleep(PLUGIN_MARK_POLL_S)

    def _initialize_params(self) -> dict:
        capabilities = {"elicitation": {"form": {}}, "plan": {}, "subagents": {}}
        if self.profile.client_meta:
            capabilities["_meta"] = dict(self.profile.client_meta)
        return {
            "protocolVersion": 1,
            "clientCapabilities": capabilities,
            "clientInfo": {"name": "moxi", "title": "Moxi", "version": package_version()},
            **({"_meta": dict(self.profile.initialize_meta)} if self.profile.initialize_meta
               else {}),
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

    def _mcp_servers(self) -> tuple[dict, tuple[str, ...]]:
        """Moxi's MCP servers for this launch, and the notes for what is left out."""
        from moxi_turns.additions import acp_servers

        return acp_servers(self.name, cwd=self.cwd, env=self.env, session_id=self.resume)

    def _configure(self, argv: tuple[str, ...], servers: Mapping,
                   base_env: Mapping[str, str] | None = None, *,
                   command: tuple[str, ...] = ()) -> dict[str, str]:
        """The agent's environment, with the profile's process config in it."""
        base_env = self.env if base_env is None else dict(base_env)
        if self.profile.process_config is None:
            return {**base_env, **self.profile.spawn_env}
        path = None
        if self.instructions and self.profile.instructions == "process-config":
            from moxi.files import atomic_write

            path = self.endpoint.dir / protocol.INSTRUCTIONS
            atomic_write(path, self.instructions)
        self.process_config = made = self.profile.process_config(ProcessLaunch(
            argv=argv, cwd=self.cwd, env=base_env, instructions=path,
            runtime_dir=self.endpoint.dir, command=command, servers=servers,
            guards=self.guards.entries if self.guards is not None else ()))
        if made.unforced:
            detail = "; ".join(f"{tool} ({why})"
                               for tool, why in sorted(made.unforced.items()))
            how = "unguarded" if made.plugin_contact is None \
                else "judged only by turns' plugin"
            print(f"moxi-turns-acp-host: {how} in this launch: {detail}",
                  file=sys.stderr, flush=True)
        if made.guard_warning:
            print(f"moxi-turns-acp-host: {made.guard_warning}", file=sys.stderr, flush=True)
        if made.pre_tool_complete is not None:
            self._pre_tool_complete = made.pre_tool_complete
        env = {name: value for name, value in base_env.items() if name not in made.unset}
        return {**env, **self.profile.spawn_env, **made.env}

    def _plan_mcp(self, servers: dict, notes: tuple[str, ...]) -> mcp.Plan:
        """The paths Moxi's MCP servers take on this agent's session calls."""
        bridge = mcp.bridge_command() if servers else None
        planned = mcp.plan(self.profile, servers, self.agent_capabilities, bridge=bridge,
                           notes=notes)
        if planned.carried and self.profile.mcp_note is not None \
                and (said := self.profile.mcp_note(self.agent_args)):
            planned = mcp.Plan(planned.carried, (*planned.notes, said))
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
        self._check_hook_file()
        params: dict[str, object] = {"cwd": self.cwd, "mcpServers": self.mcp.servers(self.env)}
        way = self.profile.start_context
        if way == "hook":
            way = "hook" if self._hook_launch is not None else "first-prompt"
        with self._lock:
            self._hook_context = start_context if way == "hook" else None
        if resume:
            held = []
            if start_context and way in ("first-prompt", "session"):
                held.append(start_context)
            if self.instructions and self.profile.instructions in ("first-prompt", "session"):
                held.append(self.instructions)
            if held:
                self._first_prompt_context = "\n\n".join(held)
        rules = self._session_rules(start_context, resume=resume)
        if not resume and rules is None:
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
                text = "\n\n".join(pieces)
                content: object = ([{"type": "text", "text": text}]
                                   if self.profile.system_prompt_blocks else text)
                params["systemPrompt"] = {"content": content, "mode": "append"}
            elif pieces:
                self._first_prompt_context = "\n\n".join(
                    p for p in (self._first_prompt_context, *pieces) if p)
        meta = dict(self.profile.session_meta(self.launch))
        meta.update(self._opening_meta(rules))
        if meta:
            params["_meta"] = meta
        self._say_meta_rules(start_context, rules)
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
                response = self._open_call(method, params)
            finally:
                self._replaying = False
            self._check_hook_file()
            return response
        with self._lock:
            self._opening_updates = []
        try:
            response = self._open_call("session/new", params)
        except BaseException:
            with self._lock:
                self._opening_updates = None
            raise
        self._check_hook_file()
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

    def _open_call(self, method: str, params: dict):
        """Open a session: within the start's own limit, or as any other call once the
        first session is up."""
        wait_s = STEP_WAIT_S if self.profile.open_timeout_s is None \
            else self.profile.open_timeout_s
        if self._started:
            return self._call(method, params, timeout_s=wait_s)
        return self._start_call(method, params, max(wait_s, self._start_left_s()))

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
                                        or self.profile.signals):
            offered.add("turn-end")
        if self.profile.steer is not None or self.profile.steer_prompt:
            offered.add("steer")
        if self.profile.compact_prompt is not None:
            offered.add("compact")
        if _takes_audio(self.agent_capabilities):
            offered.add("sound")
        if self.profile.stop_shell is not None and self._sessions.clear:
            offered.add("stop-shells")
        if self._hooks_registered() and self._pre_tool_complete:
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
            if set(posture) == {"mode"}:
                record["mode"] = posture["mode"]
        if self.mcp.carried or self.mcp.notes:
            record["mcp"] = self.mcp.paths()
            record["mcp_notes"] = list(self.mcp.notes)
        if self.process_config.unforced:
            key = "unguarded" if self.process_config.plugin_contact is None \
                else "plugin_judged"
            record[key] = dict(self.process_config.unforced)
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
            merged = dict(self._children)
        complete = True
        for method, reader in self.profile.agent_lists.items():
            try:
                answer = self._call(method, {"sessionId": self.session_id},
                                    timeout_s=self.live_wait_s)
                for entry in reader(answer):
                    if isinstance(entry, Agent):
                        merged[entry.id] = entry
            except Exception:  # noqa: BLE001 -- a partial live list is incomplete
                complete = False
        return Agents(tuple(merged.values()), complete=complete, at=time.time())

    def submit(self, delivery: Delivery) -> None:
        reason = self.endpoint.entering(delivery.id)
        audio = None
        if reason is None and delivery.sound is not None:
            audio, reason = self._audio_block(delivery.sound)
        if reason is not None:
            self.on_expired(delivery.id)
            self.endpoint.on_refused(delivery.id, reason)
            return
        with self._lock:
            if self._retry is not None or (
                    self._pending is not None and not self._pending.done()):
                self.endpoint.on_refused(delivery.id, "busy-turn")
                return
            sent = self._steer_requests.pop(delivery.id, None)
            turn_id = (self._next_turn if sent is not None else None) or uuid.uuid4().hex
            # The agent never sees an answer to a held steer, which it already has, nor
            # one its profile sends no context for: neither may count as given.
            context = self.endpoint.prompt(
                delivery.text, delivery.by, delivery_id=delivery.id,
                passed_on=sent is None
                and self.profile.prompt_context(self.sign_in) == "inline")
            self._turn_id = turn_id
            self._start_guard_turn(turn_id)
            self._delivery_id = delivery.id
            self._turn_activity = False
            self._turn_self_started = False
            self._stop_held = False
            self._prompts = [(delivery.by, delivery.text)]
            self._stop_passed = self._cancel_sent = False
            self._answer = []
            if sent is not None:
                self._answer = self._steer_answers.pop(delivery.id, [])
                self._turn_activity = delivery.id in self._steer_acted
                self._steer_acted.discard(delivery.id)
                self._next_turn = None
            self.chat_delivery(delivery, "delivered")
            self._chat.change(f"delivery:{delivery.id}", turn_id=turn_id)
            self.endpoint.turn_started(turn_id, delivery.id)
            if sent is None:
                self._send_prompt(delivery.text, context, by=delivery.by, audio=audio)
                return
            # A held steer: the agent has its text, and its own request is this turn's.
            self._pending = sent
        sent.add_done_callback(self._prompt_done)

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

    def _audio_block(self, sound: str) -> tuple[dict | None, str | None]:
        """The prompt's `audio` block for the sound file at `sound`, read now, or the
        reason it can't go in: `no-sound` when the agent takes none, `sound-gone` when the
        file no longer passes its check or can't be read. The content goes into the
        prompt alone, never into a log or an error."""
        if "sound" not in self.can:
            return None, "no-sound"
        try:
            data = check_sound(sound).read_bytes()
        except (OSError, ValueError):
            return None, "sound-gone"
        return {"type": "audio", "mimeType": SOUND_TYPE,
                "data": base64.b64encode(data).decode("ascii")}, None

    def _send_prompt(self, text: str, context: str | None, *, by: str | None = None,
                     audio: dict | None = None) -> None:
        more = [] if self._first_prompt_context is None else [self._first_prompt_context]
        if context and self.profile.prompt_context(self.sign_in) == "inline":
            more.append(context)
        self._first_prompt_context = None
        if more and by == PAGE and _starts_with_slash(text):
            # An agent reads a prompt's texts joined, so Moxi's would become part of the
            # command the person typed, or its arguments. It goes with the next prompt.
            self._first_prompt_context = "\n\n".join(more)
            more = []
        self._blocks = [{"type": "text", "text": one}
                        for one in _prompt_texts(text, by, more, plain=self._plain)]
        if audio is not None:
            self._blocks.append(audio)
        self._busy_tries = 0
        self._send_blocks()

    def _plain(self, text: str) -> str:
        """`text` with each file of the session's folder that the harness would attach for
        an `@` before its name written plain, by the profile's reading (`mentions`). A name
        the folder can't be asked about counts as a file."""
        if mentions is None or self.profile.mentions is None:
            return text
        from moxi import paths

        try:
            home = os.fspath(paths.home(self.env))
        except LookupError:
            home = None
        on_disk = mentions.on_disk(self.cwd, home=home)

        def lookup(path: str) -> str | None:
            try:
                return on_disk(path)
            except Exception:  # noqa: BLE001 -- a name it can't look up goes plain
                return "file"

        return mentions.plain(text, self.profile.mentions, lookup)

    def _send_blocks(self) -> None:
        """Send the open prompt, as it was first put together. A session whose guards can't
        judge its calls takes no prompt: the turn ends with the reason."""
        with self._lock:
            unguarded = self._unguarded
        if unguarded is not None:
            self._end_prompt("error", error=unguarded)
            return
        try:
            self._check_hook_file()
            self._check_hook_ping()
        except _GuardHooksLost as exc:
            with self._lock:
                self._unguarded = str(exc)
                turn_id = self._turn_id
            self._chat.add("moxi", text=str(exc), event="unguarded",
                           session_id=self.session_id, turn_id=turn_id)
            self._end_prompt("error", error=str(exc))
            return
        future = self._request("session/prompt", {"sessionId": self.session_id,
                                                   "prompt": self._blocks})
        self._pending = future
        future.add_done_callback(self._prompt_done)

    def _retry_busy(self) -> None:
        """Send a prompt the agent refused as busy again after the next wait, its turn
        still open; after the last wait, refuse its delivery and end the turn."""
        with self._lock:
            if self._closed or self._turn_id is None:
                waits = None
            elif self._busy_tries < len(BUSY_WAITS):
                waits = BUSY_WAITS[self._busy_tries]
                self._busy_tries += 1
                self._retry = threading.Timer(waits, self._prompt_again)
                self._retry.daemon = True
                self._retry.start()
                return
            else:
                waits = 0.0
            delivery_id = self._delivery_id
        if waits is None:
            self._end_prompt("aborted")
            return
        why = f"{self.profile.title} stayed busy after compaction"
        if delivery_id is not None:
            self.endpoint.on_refused(delivery_id, "busy-turn")
        self._end_prompt("error", error=why)

    def _prompt_again(self) -> None:
        with self._lock:
            if self._retry is None:
                return
            self._retry = None
            self._send_blocks()

    def _stop_retry(self) -> bool:
        """End a wait to send a busy prompt again; whether one was running."""
        with self._lock:
            retry, self._retry = self._retry, None
        if retry is None:
            return False
        retry.cancel()
        return True

    def _prompt_done(self, future: Future) -> None:
        if not self._take_prompt(future):
            return
        self._settle_marks()
        with self._lock:
            steers, self._steers = self._steers, []
            # With a steer's request open, the agent's work goes on under it: no stop.
            goes_on = bool(self._steer_requests)
            if goes_on:
                self._next_turn = uuid.uuid4().hex
        for delivery in reversed(steers):
            self.endpoint.on_steer_held(delivery.id)
        try:
            response = future.result()
        except BaseException as exc:  # noqa: BLE001 -- a request failure ends its turn
            if self.profile.is_busy is not None and self.profile.is_busy(exc):
                self._retry_busy()
                return
            self._end_prompt("error", error=str(exc))
            return
        stop_reason = response.get("stopReason") if isinstance(response, dict) else None
        outcome = OUTCOMES.get(stop_reason, "error")
        with self._lock:
            unguarded = self._unguarded is not None
        # A turn ended as unguarded has that reason: it isn't an answer, nor unanswered.
        if outcome == "answer" and not goes_on and not unguarded and not self._stop_passed:
            with self._lock:
                # A prompt the agent ran answers with its usage, if only of no tokens.
                unanswered = None if self._turn_activity or "usage" in response \
                    else self._delivery_id
                self._delivery_id = None
            if unanswered is not None:
                self.endpoint.lost(unanswered, NO_ANSWER)
            if self._stop_holds():
                return
        self._end_prompt(outcome, error=None if stop_reason in OUTCOMES
                         else f"unknown ACP stopReason {stop_reason!r}",
                         stop_reason=stop_reason if isinstance(stop_reason, str) else None,
                         agents_continue=goes_on)

    def _take_prompt(self, future: Future | None) -> bool:
        """Claim the end of one prompt; a late response changes nothing."""
        with self._lock:
            timer, self._idle_timer = self._idle_timer, None
            if future is None or self._pending is not future:
                self._idle_timer = timer
                return False
            self._pending = None
        if timer is not None:
            timer.cancel()
        return True

    def _stop_holds(self) -> bool:
        """Ask the session's stop handler whether the open turn may end. Where it gives a
        reason, the agent is sent on with it and the turn goes on."""
        with self._lock:
            held = self._stop_held
        reason = self.endpoint.on_stop(StopFacts(
            turn_id=self._turn_id, session_id=self.session_id, stop_hook_active=held))
        if not reason:
            return False
        with self._lock:
            self._stop_held = True
            self._prompts.append(("stop", reason))
        self.endpoint.prompt(reason, "stop", opens=False, passed_on=False)
        self._chat.add("moxi", text=reason, event="stop-held",
                       session_id=self.session_id, turn_id=self._turn_id)
        self._send_prompt(reason, None)
        return True

    def _idle_over(self, turn_id: str | None) -> None:
        """End a prompt after Copilot says its turn is idle and its response stays late."""
        with self._lock:
            pending = self._pending if turn_id == self._turn_id else None
            aborted = self._cancel_sent
            asks = not aborted and self._unguarded is None and not self._stop_passed
        if not self._take_prompt(pending):
            return
        if asks:
            with self._lock:
                self._delivery_id = None
            if self._stop_holds():
                return
        self._end_prompt("aborted" if aborted else "answer")

    def _end_prompt(self, outcome: str, *, error: str | None = None,
                    stop_reason: str | None = None,
                    agents_continue: bool = False) -> None:
        with self._lock:
            timer, self._idle_timer = self._idle_timer, None
            turn_id = self._turn_id
            answer = "".join(self._answer) or None
            unguarded = self._unguarded
            if unguarded is not None:
                outcome, error = "error", unguarded
            self._pending = None
            self._turn_id = None
            self._delivery_id = None
            self._turn_activity = False
            self._turn_self_started = False
            self._prompts = []
            self._stop_held = False
            self._stop_passed = self._cancel_sent = False
            self._last_closed_at = time.monotonic()
            self._end_guard_turn(turn_id)
            if self.profile.call_agent is not None and not agents_continue:
                # The harness reports no subagent's end: none outlives its turn's prompt.
                for child_id, child in self._children.items():
                    if not child.final:
                        self._children[child_id] = replace(child, state="done", final=True)
        if timer is not None:
            timer.cancel()
        self.endpoint.turn_ended(turn_id, outcome, answer=answer, error=error,
                                 stop_reason=stop_reason)
        if unguarded is not None:
            self.endpoint.on_gone(unguarded)

    def append(self, delivery: Delivery) -> None:
        """Steer the open turn: by the profile's private call where it has one, else as a
        plain prompt where the harness takes one mid-turn (`steer_prompt`). Such a turn ends
        at its own prompt's return, and the steer is reported held there."""
        steer = self.profile.steer
        if steer is not None:
            if self.session_id is None:
                self.endpoint.on_refused(delivery.id, "unsupported")
                return
            try:
                text = _prompt_texts(delivery.text, delivery.by, (),
                                     plain=self._plain)[0]
                method, params = steer(self.session_id, text)
                self._call(method, params)
            except Exception:  # noqa: BLE001 -- the harness declined or lost the steer
                self.endpoint.on_refused(delivery.id, "unsupported")
            else:
                self.endpoint.on_steered(delivery.id)
            return
        refused = None if self.profile.steer_prompt else "unsupported"
        with self._lock:
            if refused is None and (self._turn_id is None or self._pending is None
                                    or self._pending.done()):
                refused = "idle"
            if refused is None:
                try:
                    blocks = [{"type": "text", "text": one}
                              for one in _prompt_texts(delivery.text, delivery.by, (),
                                                       plain=self._plain)]
                    sent = self._request("session/prompt", {
                        "sessionId": self.session_id,
                        "prompt": blocks})
                except ProtocolError:
                    refused = "unsupported"
                else:
                    self._steer_requests[delivery.id] = sent
                    self._steers.append(delivery)
                    self._prompts.append((delivery.by, delivery.text))
        if refused is not None:
            self.endpoint.on_refused(delivery.id, refused)

    def on_expired(self, delivery_id: str) -> None:
        """The endpoint settled a steer without this host's word: no turn adopts its
        request."""
        with self._lock:
            self._steers = [one for one in self._steers if one.id != delivery_id]
            if self._steer_requests.pop(delivery_id, None) is not None \
                    and not self._steer_requests:
                self._next_turn = None
            self._steer_acted.discard(delivery_id)
            self._steer_answers.pop(delivery_id, None)

    def fork(self, delivery: Delivery) -> None:
        self.endpoint.on_refused(delivery.id, "unsupported")

    def cancel_fork(self, delivery: Delivery) -> None:
        return

    def cancel(self) -> str:
        """Cancel immediately, outside the endpoint's ordered worker. On a turn the agent
        began, where the profile's Cancel can't stop it (`cancel_spares_own_work`), the
        chat says once in that turn that the agent's work may go on and that Release ends
        the turn."""
        with self._lock:
            turn_id = self._turn_id or self._next_turn
            self._cancel_sent = turn_id is not None
            spared = turn_id is not None and turn_id == self._turn_id \
                and self._turn_self_started and self.profile.cancel_spares_own_work \
                and self._spared_turn != turn_id
            if spared:
                self._spared_turn = turn_id
        if turn_id is None:
            return "refused"
        self._notify("session/cancel", {"sessionId": self.session_id})
        self._cancel_interactions()
        self._chat.add("moxi", text="interrupted by you", event="cancel",
                       session_id=self.session_id, turn_id=turn_id)
        if spared:
            self._chat.add("moxi", text=f"{self.profile.title}'s own work may go on after "
                                        "Cancel; Release ends this turn",
                           event="goes-on", session_id=self.session_id, turn_id=turn_id)
        if self._stop_retry():
            self._end_prompt("aborted")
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
                encoder = self._profile_answers.get(interaction_id)
                payload = encoder("cancel", {}) if callable(encoder) else {"action": "cancel"}
                self._answer_record(record, payload,
                                    how="cancelled", by="policy")

    def release(self, turn_id: str) -> bool:
        """End a self-started turn for a profile with no idle signal."""
        with self._lock:
            if not self._turn_self_started or self.profile.idle_signal is not None \
                    or turn_id != self._turn_id:
                return False
            self._turn_id = None
            self._turn_self_started = False
            self._last_closed_at = time.monotonic()
            self._end_guard_turn(turn_id)
        self._settle_marks()
        self.endpoint.turn_ended(turn_id, "answer")
        self._chat.add("moxi", text="ended by you", event="release",
                       session_id=self.session_id, turn_id=turn_id)
        return True

    def command(self, request: CommandRequest) -> None:
        reason = self.endpoint.command_entering(request.id)
        if reason is not None:
            return
        if request.name == "clear" and request.stop_shells:
            self._clear_stopping_shells(request)
        elif request.name == "clear":
            held = self._open_profile_questions()
            try:
                self._check_session_files()
                if self._sessions.close:
                    self._call("session/close", {"sessionId": self.session_id})
                self._first_prompt_context = None
                with self._lock:
                    self.hook_heard = False
                response = self._open_session(self._start_context, resume=False)
                self._remember_options(response, replace=True)
                session_id = response.get("sessionId")
                if not isinstance(session_id, str) or not session_id:
                    raise ProtocolError("session/new returned no sessionId")
                with self._lock:
                    self.session_id = session_id
                    self.hook_heard = session_id in self._hooked_sessions
                    # The session left is closed, and nothing more is told of its work.
                    self._children.clear()
                self._set_after_clear()
                self._write_agent_record()
                self._close_profile_questions(held)
                self.endpoint.ready("clear", session_id)
                self.endpoint.command_settled(request.id, Ran(session_id))
            except _GuardHooksLost as exc:
                self.endpoint.command_settled(request.id, Refused(str(exc)))
                self.endpoint.on_gone(str(exc))
            except Exception as exc:  # noqa: BLE001 -- a command failure is its result
                self.endpoint.command_settled(request.id, Refused(str(exc)))
        elif request.name == "compact" and self.profile.compact_prompt is not None:
            self._compact(request, self.profile.compact_prompt)
        elif request.name == "exit":
            if self.profile.agents:
                self.exit_warning = ("background work may stop with this session: "
                                     "the harness does not report it")
            self._close_profile_questions()
            if self._sessions.close:
                with contextlib.suppress(Exception):
                    self._call("session/close", {"sessionId": self.session_id})
            self.endpoint.command_settled(request.id,
                                            Passed(warning=self.exit_warning))
            self.endpoint.on_gone("the ACP session exited")
        else:
            self.endpoint.command_settled(request.id, Refused("unsupported"))

    def _set_after_clear(self) -> None:
        """Set the options and the posture of the session a `clear` opened."""
        self._apply_options(strict=False)
        if not self.profile.keeps_options:
            # Where options are kept, the mode the person picked is set already.
            self._apply_posture()

    def _compact(self, request: CommandRequest, text: str) -> None:
        """Compact by the harness's own prompt. Blocks the endpoint's worker until it is
        done, so a delivery recorded after the command goes out after it."""
        failed = None
        self._compacting = True
        try:
            answer = self._call("session/prompt", {
                "sessionId": self.session_id, "prompt": [{"type": "text", "text": text}]},
                timeout_s=COMPACT_S)
            stop_reason = answer.get("stopReason") if isinstance(answer, dict) else None
            if stop_reason != "end_turn":
                failed = f"the compaction ended with {stop_reason!r}"
        except TimeoutError:
            failed = f"the compaction did not end in {COMPACT_S:g} s"
        except Exception as exc:  # noqa: BLE001 -- a command failure is its result
            failed = str(exc)
        finally:
            with self._lock:
                self._compacting = False
                self._last_closed_at = time.monotonic()
        if failed is not None:
            self.endpoint.command_settled(request.id, Failed(failed))
            return
        self.endpoint.ready("compact", self.session_id)
        self.endpoint.command_ran(request.id)

    # -- what a profile sets as a session opens, its questions, and stopping shells ------

    def _refuse_unproved_no_ask(self) -> None:
        """Refuse `--needs-guards` with a mode in which the harness asks nobody
        (`no_ask_modes`) where tests haven't shown its guards still see every call with its
        prompts off (`prompts_off_proved`), before any session opens."""
        if not self.needs_guards or self.mode not in self.profile.no_ask_modes \
                or self.profile.prompts_off_proved:
            return
        why = self.profile.prompts_off_gap or ("tests haven't shown its guards still see "
                                               "every call with its prompts off")
        raise ValueError(f"{self.profile.title} won't run in the {self.mode} mode with "
                         f"--needs-guards: {why}")

    def _session_rules(self, start_context: str | None, *, resume: bool) -> str | None:
        """The text a session the host opens takes in its `_meta` under the profile's
        `rules_meta_key`: the start context, then the instructions, joined as a first prompt
        joins them. A reopened session takes only those the profile puts in `meta`. None
        where the profile takes none, or where the text is empty."""
        if self.profile.rules_meta_key is None:
            return None
        ways = ("meta",) if resume else ("first-prompt", "meta", "session")
        pieces = [one for one, way in ((start_context, self.profile.start_context),
                                       (self.instructions, self.profile.instructions))
                  if one and way in ways]
        return "\n\n".join(pieces) or None

    def _say_meta_rules(self, start_context: str | None, rules: str | None) -> None:
        """One line on what went under the profile's `rules_meta_key` by `meta`: what was
        sent and its length, since the agent never says whether it read it."""
        sent = [name for name, one, way in (
            ("start context", start_context, self.profile.start_context),
            ("instructions", self.instructions, self.profile.instructions))
            if one and way == "meta"]
        key = self.profile.rules_meta_key
        if rules is None or not sent or key is None:
            return
        path = ".".join((key,) if isinstance(key, str) else key)
        print(f"moxi-turns-acp-host: sent Moxi's {' and '.join(sent)} to "
              f"{self.profile.title} in _meta.{path}, {len(rules)} characters; "
              f"{self.profile.title} doesn't say whether it reads them",
              file=sys.stderr, flush=True)

    def _opening_meta(self, rules: str | None) -> dict[str, object]:
        """What the host adds to the `_meta` of a session it opens: the `rules`, under the
        profile's `rules_meta_key`, and the launch's mode where the profile sets it there
        (`modes_at_open`). A mode's field is only ever sent true, and the default mode
        sends none."""
        meta: dict[str, object] = {}
        key = self.profile.rules_meta_key
        if rules is not None and key is not None:
            outer, *inner = (key,) if isinstance(key, str) else key
            value: object = rules
            for one in reversed(inner):
                value = {one: value}
            meta[outer] = value
        if self.profile.modes_at_open and self.mode is not None:
            name = self.profile.modes.get(self.mode)
            if isinstance(name, str) and name:
                meta[name] = True
        return meta

    def _open_profile_questions(self) -> list[str]:
        """The open questions a profile opened (`profile_question`), by interaction id."""
        with self._lock:
            return [interaction for interaction, record in self._interactions.items()
                    if record.get("closed_at") is None
                    and interaction in self._profile_answers]

    def _close_profile_questions(self, interactions: Iterable[str] | None = None) -> None:
        """Close the open profile questions named (every one when None) as a cancel closes
        an open interaction, with the profile's own answer to a cancel: a clear or an exit
        leaves no one to answer them."""
        named = self._open_profile_questions() if interactions is None else interactions
        for interaction in list(named):
            with self._lock:
                record = self._interactions.get(interaction)
                encoder = self._profile_answers.get(interaction)
            if record is not None and callable(encoder):
                self._answer_record(record, encoder("cancel", {}), how="cancelled",
                                    by="policy")

    def _listed_shells(self) -> list[str] | None:
        """The ids of the session's background shells that still run, from the profile's
        live lists; None where a list could not be read, which is never read as empty."""
        shells: list[str] = []
        for method, reader in self.profile.agent_lists.items():
            try:
                answer = self._call(method, {"sessionId": self.session_id},
                                    timeout_s=self.live_wait_s)
                entries = list(reader(answer))
            except Exception:  # noqa: BLE001 -- a list not read whole is not vouched for
                return None
            shells += [entry.id for entry in entries if isinstance(entry, Agent)
                       and entry.kind == "shell" and not entry.final]
        return shells

    def _stop_one_shell(self, session_id: str, shell: str, deadline: float) -> str | None:
        """Stop one background shell of `session_id` through the profile's call: None once
        it is stopped or gone, else why it is left."""
        assert self.profile.stop_shell is not None
        build, read = self.profile.stop_shell
        left_s = deadline - time.monotonic()
        if left_s <= 0:
            return "timeout"
        method, params = build(session_id, shell)
        try:
            answer = self._call(method, params, timeout_s=left_s)
        except TimeoutError:
            return "timeout"
        except Exception as exc:  # noqa: BLE001 -- a stop that failed leaves the shell
            return str(exc) or type(exc).__name__
        return read(answer)

    def _clear_stopping_shells(self, request: CommandRequest) -> None:
        """A `clear` with `stop_shells`: the session's shells are listed, the new session
        opens, and once the clear has taken effect each listed shell of the session left
        that still runs is stopped (`SHELL_STOP_S` in all) and that session closed at once;
        the command then runs with the stop's report. Where a list can't be read, the clear is
        refused `busy-agents`, since closing the session would end work nobody listed.
        Where it is refused or the new session doesn't open, nothing is stopped and the old
        session goes on. Subagents are not stopped."""
        from moxi_turns import harness
        from moxi_turns.results import LeftShell, Shells

        if self.profile.stop_shell is None:
            self.endpoint.command_settled(request.id, Refused("unsupported"))
            return
        held = self._open_profile_questions()
        old, kept = self.session_id, self._first_prompt_context
        try:
            self._check_session_files()
            listed = self._listed_shells()
            if listed is None:
                print("moxi-turns-acp-host: the clear is refused: the list of the session's "
                      "background work couldn't be read, so nothing was stopped or cleared",
                      file=sys.stderr, flush=True)
                self.endpoint.command_settled(request.id, Refused("busy-agents"))
                return
            self._first_prompt_context = None
            response = self._open_session(self._start_context, resume=False)
            self._remember_options(response, replace=True)
            session_id = response.get("sessionId")
            if not isinstance(session_id, str) or not session_id:
                raise ProtocolError("session/new returned no sessionId")
            with self._lock:
                self.session_id = session_id
                self.hook_heard = session_id in self._hooked_sessions
                # Nothing more is told of the left session's work.
                self._children.clear()
            self._set_after_clear()
            self._write_agent_record()
        except _GuardHooksLost as exc:
            self.endpoint.command_settled(request.id, Refused(str(exc)))
            self.endpoint.on_gone(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 -- a command failure is its result
            with self._lock:
                if self.session_id == old:
                    self._first_prompt_context = kept
            self.endpoint.command_settled(request.id, Refused(str(exc)))
            return
        self.endpoint.ready("clear", session_id)
        stopped: list[str] = []
        left: list[LeftShell] = []
        if self.endpoint.command_took_effect(request.id) and old is not None:
            deadline = time.monotonic() + harness.SHELL_STOP_S
            for shell in listed:
                why = self._stop_one_shell(old, shell, deadline)
                if why is None:
                    stopped.append(shell)
                else:
                    left.append(LeftShell(shell, why))
        if self._sessions.close and old is not None:
            with contextlib.suppress(Exception):
                self._call("session/close", {"sessionId": old})
        self._close_profile_questions(held)
        self.endpoint.command_ran(request.id, new_session_id=session_id, shells=Shells(
            tuple(stopped), tuple(left), complete=True))

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        if self._stop_retry():
            self._end_prompt("aborted")
        if self._sessions.close and self.session_id and self._conn and not self._conn.closed:
            with contextlib.suppress(Exception):
                self._call("session/close", {"sessionId": self.session_id}, timeout_s=2)
        process = self._proc
        try:
            if process is not None:
                self._end_agent(process)
        finally:
            self._stop_hooks()
            self._remove_hooks()
        if self._conn is not None:
            self._conn.close()
        if self.guards is not None:
            self.guards.close()
        if self.process_config.plugin_contact is not None:
            with contextlib.suppress(OSError):
                self.process_config.plugin_contact[0].unlink()
        if process is not None:
            with contextlib.suppress(OSError):
                (self.endpoint.dir / "agent.json").unlink()

    def _end_agent(self, process: subprocess.Popen) -> None:
        """End the agent: close its input, then end its whole process tree where it
        outlives that."""
        lifeline = getattr(process, "lifeline", None)
        if lifeline is not None:
            with contextlib.suppress(OSError):
                lifeline.close()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            from moxi import proc

            identity = proc.identity(process.pid)
            if identity is not None:
                proc.end_tree(identity, grace_s=2)
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=2)

    def _stop_hooks(self) -> None:
        if self.hook_server is not None:
            self.hook_server.stop()

    def _remove_hooks(self) -> None:
        """Take away what the last launch's hook path placed, where it says how."""
        path, launch = self.profile.hooks, self._hook_launch
        if isinstance(path, HookPath) and path.remove is not None and launch is not None:
            try:
                path.remove(launch)
            except OSError as exc:
                print(f"moxi-turns-acp-host: turns' hooks were not removed: {exc}",
                      file=sys.stderr, flush=True)

    # -- hooks ------------------------------------------------------------------

    def owns_session(self, session_id: object) -> bool:
        """Whether this host judges a call of `session_id`. A harness that runs turns' own
        hooks names the session it opened in each, so only those this process opened count,
        one replaced by clear included. Every session that reaches a plugin's private
        address counts: the agent process holds only its own sessions, and reports a
        subagent's to no one. What the agent's own shells start inherits the address and is
        judged here too."""
        if not isinstance(session_id, str) or not session_id:
            return False
        if not isinstance(self.profile.hooks, HookPath):
            return True
        if self.profile.hooks_all_sessions:
            return True
        with self._lock:
            return session_id in self._own_session_ids

    def hook_from(self, session_id: str) -> None:
        """This launch's own hook ran for `session_id`. One of another session, left by a
        clear or begun by the harness itself, says nothing of the session open now."""
        with self._lock:
            self._hooked_sessions.add(session_id)
            if session_id == self.session_id:
                self.hook_heard = True

    def answers_for(self, session_id: str, tool: str) -> bool:
        """Whether this process's hook judges a call, so that turns' user-level Codex hook
        can leave it: only for a session that hook was heard from, and a tool its matcher
        selects. A Codex started from a shell of this session inherits the host's name and
        runs none of its hooks, so its sessions are never heard here. A session of this
        host's not heard yet is judged by both.
        """
        return self._hooks_registered() and session_id in self._hooked_sessions \
            and codex_hooks.selects(self._hook_matcher, tool)

    def _hook_entry(self, entry):
        """A call-step guard's entry as the hook's matcher and refusals read it: one that
        names only ACP kinds gets the names this harness's hook gives tools of them."""
        if not entry.by_kind or not self.profile.kind_tools:
            return entry
        return replace(entry, calls=tuple(
            tool for kind, tools in self.profile.kind_tools.items()
            if entry.names("", kind) for tool in tools))

    def foreign_hook(self, _event: object, _session_id: object) -> None:
        """Nothing to do for a hook of a session that isn't this host's (`owns_session`)."""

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
            self.endpoint.prompt(reason, "stop", opens=False, passed_on=False)
            self._chat.add("moxi", text=reason, event="stop-held",
                           session_id=self.session_id, turn_id=facts.turn_id)
        return reason or None

    def pre_tool(self, frame: dict) -> dict:
        """One call before it runs, from turns' hook or plugin: this host's call-step
        guards judge it."""
        from moxi_turns.guards import Prompt, ToolCall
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
        given = dict(given) if isinstance(given, dict) else {}
        if isinstance(self.profile.hooks, HookPath) and self.profile.tool_input is not None:
            # A plugin gives the tool's own input, judged as it is.
            given = dict(self.profile.tool_input(tool, given))
        path, launch = self.profile.hooks, self._hook_launch
        if isinstance(path, HookPath) and path.protects is not None and launch is not None \
                and (why := path.protects(launch, tool, given)) is not None:
            return {"deny": why}
        kind = None if self.profile.tool_kind is None else self.profile.tool_kind(tool)
        found = decide(self.guards.entries, tool, agent_id, given, step="call", kind=kind)
        if found.deny is not None:
            from moxi_turns import run_limit

            if found.deny == run_limit.NO_GUARD:
                run_limit.mark_refused(self.name, self.session_id, env=self.endpoint.env)
            return {"deny": found.deny}
        if not found.ask:
            return {}
        cwd = frame.get("cwd")
        with self._lock:
            prompts = tuple(Prompt(by, text) for by, text in self._prompts)
        call = ToolCall(
            harness=self.name, session_id=self.session_id, agent_id=agent_id, tool=tool,
            tool_use_id=frame.get("tool_use_id") or None, input=given,
            cwd=cwd if isinstance(cwd, str) and os.path.isabs(cwd) else self.cwd,
            env=self.endpoint.env, prompts=prompts)
        answer = self.guards.ask(call, found.ask, step="call")
        if answer.deny is not None:
            return {"deny": answer.deny}
        lines = [*answer.lines, *answer.broken]
        return {"context": "\n".join(lines)} if lines else {}

    def post_tool(self, frame: dict) -> dict:
        """One call after it ran: tell the endpoint's after-tool listeners."""
        tool = frame.get("tool_name")
        if not isinstance(tool, str) or not tool:
            return {}
        given = frame.get("tool_input")
        result = frame.get("tool_response")
        agent_id = frame.get("agent_id")
        failed = {"is_error": frame["is_error"]} \
            if isinstance(frame.get("is_error"), bool) else {}
        text = self.endpoint.after_tool(
            tool,
            tool_use_id=frame.get("tool_use_id") or None,
            agent_id=agent_id if isinstance(agent_id, str) and agent_id else None,
            tool_input=dict(given) if isinstance(given, dict) else None,
            tool_response=result,
            tool_io_dropped=frame.get("tool_io_dropped") is True,
            **failed,
        )
        return {"context": text} if text else {}

    def _signal(self, signal: str, agent: str | None, session_id: object) -> None:
        """One private session event: the main loop's turn begins or is over, a subagent
        works, or no subagent is left."""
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
                # The prompt's turn was over and only its response is late.
                self._idle_over(turn_id)
            with self._lock:
                if self._turn_id is not None:
                    return
                self._turn_id = turn_id = uuid.uuid4().hex
                self._start_guard_turn(turn_id)
                self._turn_self_started = True
                self._stop_held = self._stop_passed = self._cancel_sent = False
                self._answer = []
                self._prompts = []
            self.endpoint.turn_started(turn_id)
        elif signal == "turn-end":
            self._main_loop_idle(turn_id)
        elif signal == "agents-done":
            self._end_children()

    def _main_loop_idle(self, turn_id: str | None) -> None:
        """The agent says its main loop is idle: end a turn it began by itself now, and a
        prompt's once its response has had `IDLE_WAIT_S` to come."""
        with self._lock:
            if turn_id is None or turn_id != self._turn_id:
                return
            own, background = self._turn_self_started, self._background
            aborted = self._cancel_sent
            if not own and self._idle_timer is None and self._pending is not None:
                self._idle_timer = threading.Timer(IDLE_WAIT_S, self._idle_over, (turn_id,))
                self._idle_timer.daemon = True
                self._idle_timer.start()
        if not background:
            self._end_children()
        if own:
            self._end_prompt("aborted" if aborted else "answer")

    def _end_children(self) -> None:
        """No subagent is left working."""
        with self._lock:
            self._background = False
            self._children = {name: child if child.final else
                              replace(child, state="done", final=True)
                              for name, child in self._children.items()}

    def client_hook(self, event: str, frame: dict) -> dict:
        """Run a profile-owned client hook, failing closed for a covered pre-call."""
        if event == "post_tool_use":
            return self.post_tool(frame)
        if event != "pre_tool_use":
            return {}
        try:
            return self.pre_tool(frame)
        except Exception as exc:  # noqa: BLE001 -- a covered call must not run
            if self._client_hook_covered(frame):
                return {"deny": f"turns could not check this call ({exc})"}
            return {}

    def _client_hook_covered(self, frame: dict) -> bool:
        if self.guards is None:
            return False
        tool = frame.get("tool_name")
        if not isinstance(tool, str) or not tool:
            return False
        agent_id = frame.get("agent_id") or None
        given = frame.get("tool_input")
        given = given if isinstance(given, dict) else {}
        kind = None if self.profile.tool_kind is None else self.profile.tool_kind(tool)
        try:
            return any(entry.step == "call" and entry.covers(tool, agent_id, given, kind=kind)
                       for entry in self.guards.entries)
        except Exception:
            return any(entry.step == "call" for entry in self.guards.entries)

    def _check_hooks(self, kind: object) -> None:
        """End a turn whose agent works though no hook of the launch was ever heard, where
        a guard covers its calls: nothing would judge them."""
        with self._lock:
            if self._hook_launch is None or self.hook_heard or self._unguarded is not None \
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

    def _incoming(self, method: str, params: object) -> object:
        reader = self.profile.signals.get(method)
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
        extension = self.profile.extensions.get(method)
        if extension is not None and isinstance(params, dict):
            return extension(self, params)
        if self.profile.idle_method is not None and method == self.profile.idle_method \
                and isinstance(params, dict):
            self._idle_notice(params)
            return {}
        if method in ("$/cancel_request", "request/cancelled") \
                and isinstance(params, dict):
            self._withdraw(params)
            return {}
        raise AcpError(-32601, f"method not found: {method}")

    def _idle_notice(self, params: dict) -> None:
        """End a turn the agent began, on the profile's own notification of its end. A
        subagent's comes under its own session id and ends nothing here."""
        update = params.get("update")
        if not isinstance(update, dict) \
                or update.get("sessionUpdate") != self.profile.idle_signal:
            return
        with self._lock:
            if not self._turn_self_started or params.get("sessionId") != self.session_id:
                return
            turn_id = self._turn_id
            answer = "".join(self._answer) or None
            self._turn_id = None
            self._turn_self_started = False
            self._last_closed_at = time.monotonic()
            self._end_guard_turn(turn_id)
        stop_reason = update.get("stop_reason")
        self.endpoint.turn_ended(turn_id, OUTCOMES.get(stop_reason, "answer"), answer=answer,
                                 stop_reason=stop_reason if isinstance(stop_reason, str)
                                 else None)

    # -- interactions -----------------------------------------------------------

    def _tool_call_of(self, params: dict) -> dict:
        call = params.get("toolCall")
        call = call if isinstance(call, dict) else {}
        if self.profile.names_call_by_title:
            # Its request says all it can but the tool's name. A field it leaves out is
            # not the call's: another ask about the same call must not read as the call's.
            return dict(call)
        with self._lock:
            known = dict(self._calls.get(str(call.get("toolCallId")), {}))
            hook = self._hook_calls.get(str(call.get("toolCallId")))
        merged = {**known, **{k: v for k, v in call.items() if v is not None}}
        if hook is not None:
            merged.setdefault("name", hook[0])
        return merged

    def _call_agent(self, call: Mapping[str, object]) -> str | None:
        """The subagent the profile reads a call as belonging to."""
        return None if self.profile.call_agent is None else self.profile.call_agent(call)

    def _tool_name(self, call: dict) -> tuple[str, bool]:
        """(the name guards match, whether the profile read a harness name)."""
        if self.profile.tool_name is not None:
            try:
                name = self.profile.tool_name(call)
            except Exception:  # noqa: BLE001 -- a profile reader that fails reads no name
                name = None
            if isinstance(name, str) and name:
                return name, True
        if (child_name := self._child_tool_name(call)) is not None:
            return child_name, True
        if self.profile.names_call_by_title:
            name = self._call_titles.get(str(call.get("toolCallId")))
            if name is not None:
                return name, True
        kind = call.get("kind")
        return (kind if isinstance(kind, str) and kind else "unknown"), False

    def _open_interaction(self, kind: str, title: str, detail: dict,
                          options: list | None, schema: dict | None,
                          session_id: object, agent_id: str | None = None) -> dict:
        """Open and record one request. Its `session_id` is this host's live session,
        whichever id the harness sent, and a child's id it sent is its `agent_id`, so the
        page and a guard reach the session that can answer it. A request of a session a
        clear replaced keeps that session's id: it is not answered into the new one."""
        interaction_id = uuid.uuid4().hex
        with self._lock:
            turn_id = self._turn_id or self._next_turn
            own = set(self._own_session_ids)
            live = self.session_id
        sent = session_id if isinstance(session_id, str) else live
        left = sent is not None and sent != live and sent in own
        child = sent if sent is not None and sent != live and sent not in own else None
        sid = sent if left or live is None else live
        record: dict = {
            "interaction": interaction_id,
            "session_id": sid,
            "agent_id": agent_id or child,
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
            if turn_id is not None:
                self._note_activity()
        self.endpoint.interaction_opened(record)
        self._chat.add("interaction", item_id=f"interaction:{interaction_id}",
                       interaction=copy.deepcopy(record), state="open",
                       session_id=sid, turn_id=turn_id)
        return record

    def profile_question(self, *, title: str, detail: dict, schema: dict,
                         session_id: object, answer, judged: bool = True) -> Reply:
        """Open a profile's private question with its own answer encoder. With `judged`
        False no guard judges it: it waits for an answer."""
        record = self._open_interaction("question", title, detail, None, schema, session_id)
        reply = Reply()
        interaction = str(record["interaction"])
        with self._lock:
            self._replies[interaction] = reply
            self._profile_answers[interaction] = answer
        if judged:
            self._judge_question(record)
        else:
            self.endpoint.interaction_waits(interaction)
        return reply

    def _close_interaction(self, record: dict, *, how: str, by: str) -> dict:
        closed = dict(record)
        closed.pop("_request", None)
        closed["closed_at"] = time.time()
        closed["how"] = how
        closed["by"] = by
        with self._lock:
            self._interactions[str(record["interaction"])] = closed
            self._replies.pop(str(record["interaction"]), None)
            self._profile_answers.pop(str(record["interaction"]), None)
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
            encoder = self._profile_answers.get(interaction)
            if callable(encoder):
                content = answer.get("content")
                payload = encoder(action, content if isinstance(content, dict) else {})
            else:
                payload = {"action": action}
                if action == "accept":
                    content = answer.get("content")
                    payload["content"] = content if isinstance(content, dict) else {}
                with self._lock:
                    idle = self._turn_id is None
                if self.profile.idle_question_prompt and idle and action == "accept":
                    text = json.dumps(payload["content"], ensure_ascii=False,
                                      separators=(",", ":"))
                    if not self._answer_record(record, {"action": "cancel"},
                                               how="answered", by=by):
                        return False
                    self.endpoint.deliver(text, by=by)
                    return True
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
        if reads_name and self.profile.tool_input is not None:
            tool_input = dict(self.profile.tool_input(tool, tool_input))
        agent_id = record.get("agent_id")
        tc = ToolCall(harness=self.name, session_id=record.get("session_id"),
                      agent_id=agent_id if isinstance(agent_id, str) else None,
                      tool=tool, input=tool_input, cwd=self.cwd,
                      env=self.env)
        entries = self.guards.entries
        # The call-step entries judge the call as if at the tool call.
        call_step = decide(entries, tool, tc.agent_id, tool_input, step="call",
                           fallback_tool=fallback_tool, kind=kind)
        breaks = ()
        if call_step.ask:
            answer = self.guards.ask(tc, call_step.ask, step="call")
            breaks = answer.breaks
            if answer.deny is not None:
                call_step = type(call_step)(call_step.covering, deny=answer.deny,
                                            ask=())
        deny = call_step.deny
        # A subagent's request, one from a session this host did not open among them, is
        # answered for the person only where the profile's stricter rule holds and every
        # guard judged it.
        child = tc.agent_id is not None
        if deny is None and reads_name and not (child and breaks) \
                and self.profile.policy_allows is not None \
                and self.profile.policy_allows(self.process_config, tool, kind,
                                               subagent=child):
            # The person's config allows this call: no ask-step guard judges it.
            return self._allow_interaction(record)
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
            encoder = self._profile_answers.get(str(record["interaction"]))
            payload = encoder("decline", {}) if callable(encoder) else {"action": "decline"}
            return self._answer_record(record, payload,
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
        self._note_child(call)
        record = self._open_interaction(
            "permission", str(call.get("title") or "permission"), detail,
            [_option(o) for o in options if isinstance(o, dict)], None,
            params.get("sessionId"), self._agent_of(call) or self._call_agent(call))
        reply = Reply()
        with self._lock:
            self._replies[str(record["interaction"])] = reply
        self._guard_answer(record, call)
        self.endpoint.interaction_waits(str(record["interaction"]))
        return reply

    def _elicitation(self, params: dict) -> object:
        if params.get("mode", "form") != "form":
            raise AcpError(-32601, "only form elicitation is offered")
        schema = params.get("requestedSchema")
        agent_id = self._question_child(params) or self._agent_of(params) \
            or self._call_agent(params)
        placed = None if agent_id is not None else self._question_by_title(params)
        record = self._open_interaction(
            "question", str(params.get("message") or "question"), {},
            None, schema if isinstance(schema, dict) else {},
            params.get("sessionId"), agent_id or placed)
        reply = Reply()
        with self._lock:
            self._replies[str(record["interaction"])] = reply
        # Its place is only where it is shown: it is judged as the main agent's.
        self._judge_question(record if placed is None else {**record, "agent_id": None})
        return reply

    def _judge_question(self, record: dict) -> None:
        """Judge a standard or private question at the ask step, and first at the call step
        where no hook judged the call before it."""
        if self.profile.question_tool and self.guards is not None:
            from moxi_turns.guards import Prompt, ToolCall
            from moxi_turns.guards.run import decide

            with self._lock:
                prompts = tuple(Prompt(by, text) for by, text in self._prompts)
            seen_agent = record.get("agent_id")
            agent_id = seen_agent if isinstance(seen_agent, str) else None
            tc = ToolCall(harness=self.name, session_id=record.get("session_id"),
                          agent_id=agent_id, tool=self.profile.question_tool,
                          input={}, cwd=self.cwd, env=self.env, prompts=prompts)
            deny = None
            for step in ("ask",) if self._hooks_registered() else ("call", "ask"):
                found = decide(self.guards.entries, self.profile.question_tool,
                               agent_id, {}, step=step,
                               kind=self.profile.question_tool)
                deny = found.deny
                if deny is None and found.ask:
                    deny = self.guards.ask(tc, found.ask, step=step,
                                           interaction=step == "ask").deny
                if deny is not None:
                    break
            if deny is not None:
                self._deny_interaction(record, deny)
        self.endpoint.interaction_waits(str(record["interaction"]))

    def record_agent(self, entry: Agent) -> None:
        """Keep a profile notification's latest subagent or task record. A later notice
        that leaves out the description or the parent keeps the ones already known."""
        with self._lock:
            old = self._children.get(entry.id)
            if old is None:
                self._children[entry.id] = entry
            elif old.final is not True:
                self._children[entry.id] = replace(
                    entry, description=entry.description or old.description,
                    parent_id=entry.parent_id or old.parent_id)

    def left_session(self, session_id: object) -> bool:
        """Whether `session_id` is a session of this host's that a clear has replaced."""
        with self._lock:
            return session_id != self.session_id and session_id in self._own_session_ids

    def withdraw_profile_question(self, key: object) -> None:
        """Close the open private question whose detail carries ``toolCallId``."""
        with self._lock:
            found = next((dict(record) for record in self._interactions.values()
                          if record.get("closed_at") is None
                          and (record.get("detail") or {}).get("toolCallId") == key), None)
        if found is not None:
            self._close_interaction(found, how="withdrawn", by="policy")

    def _agent_of(self, given: Mapping[str, object]) -> str | None:
        """The subagent an update or call belongs to, where the profile can tell: by its
        own mark, else by the one its call was given before."""
        if self.profile.agent_of is not None and (agent := self.profile.agent_of(given)) \
                and not self._own_child(agent):
            return agent
        with self._lock:
            seen = self._hook_calls.get(str(given.get("toolCallId")))
            if seen is not None and seen[1] is not None:
                return seen[1]
            return self._linked_child(given.get("toolCallId"))

    def _linked_child(self, call_id: object) -> str | None:
        """The listed subagent a child mark gave the call `call_id`, open or settled, or
        None. Holds the lock."""
        if not isinstance(call_id, str):
            return None
        child = self._child_calls.get(call_id) or self._settled_calls.get(call_id)
        return child if child in self._children else None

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
        title = title if isinstance(title, str) else None
        parent = None if existing is None else existing.parent_id
        if parent is not None:
            # The harness's own notice named this child: a title here is one of its calls'.
            title = existing.description or title
        self._children[child_id] = Agent(
            child_id, "subagent", state, final=final, description=title, parent_id=parent)

    def _update(self, update: dict, *, session_id: object = None) -> None:
        kind = update.get("sessionUpdate")
        if self.profile.is_noise is not None and self.profile.is_noise(update):
            return
        if not self._replaying:
            self._check_hooks(kind)
        if kind == "config_option_update":
            self._remember_options(update, late=True)
            if self.profile.modes and self.session_id is not None:
                self._write_agent_record()
        if kind == "tool_call" and self.profile.starts_background is not None \
                and not self._replaying and self.profile.starts_background(update):
            self._background = True
        self._note_started_child(update)
        if kind in ("tool_call", "tool_call_update"):
            self._remember_call(update)
        queued, turn_id = self._route_update(update, session_id=session_id)
        if not queued and (not self._replaying or self._recording_replay):
            self._chat_update(update, session_id=session_id, turn_id=turn_id)
        self._note_retry(update, session_id)

    def _remember_call(self, update: dict) -> None:
        """Keep what a call's updates say of it until it ends, for a permission request
        that names the call by its id alone, and the title of its first update, which is
        the tool's name where the profile says so."""
        call_id = update.get("toolCallId")
        if not isinstance(call_id, str):
            return
        with self._lock:
            if update.get("status") in ("completed", "failed"):
                self._calls.pop(call_id, None)
                self._call_titles.pop(call_id, None)
                return
            self._calls.setdefault(call_id, {}).update(
                {k: update[k] for k in CALL_FIELDS if update.get(k) is not None})
            title = update.get("title")
            if update.get("sessionUpdate") == "tool_call" and isinstance(title, str) and title:
                self._call_titles.setdefault(call_id, title)

    def _note_answer(self, update: dict, kind: object) -> None:
        """Note that the agent acted on the open prompt, where `update` shows it. Holds
        the lock."""
        acted = kind in ANSWER_UPDATES
        if kind == "usage_update":
            usage = {key: value for key, value in update.items()
                     if key not in ("_meta", "sessionUpdate", "size")}
            acted = usage != self._usage and _counted(usage)
            self._usage = usage
        if acted and not self._replaying:
            self._note_activity()

    def _note_activity(self) -> None:
        """Credit what the agent just did to the prompt it works on. Holds the lock."""
        steer = self._working_steer()
        if steer is not None:
            self._steer_acted.add(steer)
        elif self._turn_id is not None:
            self._turn_activity = True

    def _working_steer(self) -> str | None:
        """The steer, its turn not open yet, that the agent works on now, or None while it
        works on the open turn's own prompt. The agent answers each prompt before it goes on
        to the next, so it is the first steer whose request is still open; a late piece that
        comes after the last one's answer is that one's. A turn whose prompt has returned
        (`_pending` None or done) is only ending: no new work is its own. Holds the lock."""
        if self._turn_id is not None and self._pending is not None \
                and not self._pending.done():
            return None
        for delivery_id, sent in self._steer_requests.items():
            if not sent.done():
                return delivery_id
        return next(reversed(self._steer_requests), None) if self._turn_id is None else None

    def _route_update(self, update: dict, *, session_id: object = None,
                      ) -> tuple[bool, str | None]:
        """Route one update to turns; return whether it was queued, and its turn.

        A self-started turn opens here, before the chat item is made, so the item's
        first change already carries the turn id. An update queued while the session
        opens is projected when it is routed again.
        """
        kind = update.get("sessionUpdate")
        with self._lock:
            turn_id = self._turn_id or self._next_turn
            self._note_answer(update, kind)
            if self._replaying or self._compacting:
                return False, turn_id
            if kind == "subagent_update":
                child = update.get("sessionId") or update.get("subagentId") \
                    or update.get("id") or session_id
                if isinstance(child, str) and child and child != self.session_id \
                        and child not in self._own_session_ids:
                    self._register_child(child, update)
                return False, turn_id
            self._note_child(update)
            if (child := self._agent_of(update)) is not None:
                if child not in self._children:
                    self._register_child(child, {})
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
            if kind == "tool_call":
                call_id = update.get("toolCallId") or update.get("id")
                child = self._call_agent(update)
                if child is not None and child not in self._children:
                    self._register_child(child, {})
                if isinstance(call_id, str) and call_id:
                    if call_id in self._seen_tool_calls:
                        return False, turn_id
                    self._seen_tool_calls.add(call_id)
            open_turn = self._turn_id is not None
            since = None if self._last_closed_at is None \
                else (time.monotonic() - self._last_closed_at) * 1000
            steer = self._working_steer()
            if steer is not None:
                # Work of a held steer whose turn isn't open yet.
                content = update.get("content")
                text = content.get("text") if isinstance(content, dict) else None
                if kind == "agent_message_chunk" and isinstance(text, str):
                    self._steer_answers.setdefault(steer, []).append(text)
                return False, turn_id
            if not open_turn and kind in WORK_UPDATES and (since is None or since > self.profile.late_grace_ms):
                if self.profile.self_start:
                    turn_id = uuid.uuid4().hex
                    self._turn_id = turn_id
                    self._start_guard_turn(turn_id)
                    self._turn_self_started = True
                    self._answer = []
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
                self._end_guard_turn(turn_id)
                self.endpoint.turn_ended(turn_id, "answer")
        return False, turn_id

    # -- a profile's child and retry marks ---------------------------------------

    def _own_child(self, agent: str) -> bool:
        """Whether a child mark names one of this host's own sessions, which is no child."""
        with self._lock:
            return self.profile.child_of is not None and (
                agent == self.session_id or agent in self._own_session_ids)

    def _note_child(self, given: Mapping[str, object]) -> None:
        """List the subagent a profile's child mark on an update or a tool call names:
        `running` while a prompt runs, else `unknown`. The title and the parent it was
        first given stay; a call's title is never its description."""
        if self.profile.child_of is None:
            return
        found = self.profile.child_of(given)
        if found is None:
            return
        child, title, parent = found
        with self._lock:
            if self._replaying or self._own_child(child):
                return
            if parent == self.session_id or parent in self._own_session_ids:
                parent = None
            old = self._children.get(child)
            running = self._turn_id is not None
            self._marked_children.add(child)
            self._children[child] = Agent(
                child, "subagent", "running" if running else "unknown",
                final=False if running else None,
                description=(old.description if old else None) or title,
                parent_id=(old.parent_id if old else None) or parent)
            call_id = given.get("toolCallId")
            if isinstance(call_id, str) and call_id \
                    and given.get("sessionUpdate") in ("tool_call", "tool_call_update"):
                self._settled_calls.pop(call_id, None)
                if given.get("status") in ("completed", "failed"):
                    self._child_calls.pop(call_id, None)
                else:
                    self._child_calls[call_id] = child

    def _child_tool_name(self, call: Mapping[str, object]) -> str | None:
        """The tool's own name for a call a child mark gives a subagent: the standard
        `name` of its request or of its updates, else its first update's title without the
        subagent's own title before it. None for any other call."""
        if self.profile.child_of is None:
            return None
        call_id = str(call.get("toolCallId"))
        with self._lock:
            child = self._agent_of(call)
            if child is None:
                return None
            named = (call.get("name"), self._calls.get(call_id, {}).get("name"))
            title = self._call_titles.get(call_id)
            entry = self._children.get(child)
        name = next((one for one in named if isinstance(one, str) and one), None)
        if name is not None or title is None:
            return name
        prefix = f"{entry.description}: " if entry is not None and entry.description else None
        return title[len(prefix):] if prefix and title.startswith(prefix) \
            and len(title) > len(prefix) else title

    def _question_child(self, params: Mapping[str, object]) -> str | None:
        """The subagent a question comes from: the one a child mark gave the open or
        settled call its `toolCallId` names, or None."""
        with self._lock:
            return self._linked_child(params.get("toolCallId"))

    def _note_started_child(self, update: Mapping[str, object]) -> None:
        """List the subagent a main agent's call starts, where the profile reads one from
        the call: `running` while a turn is open, else `unknown`, as from a child mark. One
        already listed keeps its title and parent. Read before a call that ends is
        forgotten (`_remember_call`), since its last update names neither the tool nor the
        title."""
        reader = self.profile.child_started
        call_id = update.get("toolCallId")
        if reader is None or not isinstance(call_id, str) \
                or update.get("sessionUpdate") not in ("tool_call", "tool_call_update") \
                or self._agent_of(update) is not None:
            return
        with self._lock:
            if self._replaying:
                return
            call = {**self._calls.get(call_id, {}),
                    **{k: v for k, v in update.items() if v is not None}}
        found = reader(call)
        if found is None:
            return
        child, title = found
        with self._lock:
            if child == self.session_id or child in self._own_session_ids:
                return
            old = self._children.get(child)
            running = self._turn_id is not None
            self._marked_children.add(child)
            self._children[child] = Agent(
                child, "subagent", "running" if running else "unknown",
                final=False if running else None,
                description=(old.description if old else None) or title,
                parent_id=old.parent_id if old else None)

    def _question_by_title(self, params: Mapping[str, object]) -> str | None:
        """The subagent a question that names no call is shown under, where the profile
        says subagents are told of only during their prompt: the one listed subagent whose
        whole title is the text before a `: ` of its message. None where no listed subagent,
        or more than one, fits."""
        message = params.get("message")
        if not self.profile.children_told_in_prompt \
                or params.get("toolCallId") is not None or not isinstance(message, str) \
                or params.get("sessionId") not in (None, self.session_id):
            return None
        before = {message[:at] for at in range(len(message)) if message.startswith(": ", at)}
        with self._lock:
            fits = [child.id for child in self._children.values()
                    if child.kind == "subagent" and child.description in before]
        return fits[0] if len(fits) == 1 else None

    def _retry_text(self, state: str, attempt: int, message: str) -> str:
        first = next((line.strip() for line in message.splitlines() if line.strip()), "")
        what = {"retrying": "is retrying a failed request (attempt {n})",
                "retried": "retried a failed request (attempt {n})",
                "ended": "was retrying a failed request (attempt {n}) when the turn ended",
                }[state].format(n=attempt)
        return f"{self.profile.title} {what}: {first[:RETRY_MESSAGE_CHARS]}"

    def _note_retry(self, update: Mapping[str, object], session_id: object) -> None:
        """Show what a profile's retry mark says while a prompt runs: one line per retried
        request, of the main agent or a subagent, that a higher attempt changes back to
        `retrying` and the mark's end makes `retried`."""
        if self.profile.retry_of is None:
            return
        said = self.profile.retry_of(update)
        if said != "over" and not isinstance(said, tuple):
            return
        with self._lock:
            turn_id = self._turn_id
            if self._replaying or turn_id is None \
                    or (isinstance(session_id, str) and session_id != self.session_id):
                return
            agent = self._agent_of(update)
            last_id = next((item_id for item_id, line in reversed(self._retry_lines.items())
                            if line["agent"] == agent), None)
            last = None if last_id is None else self._retry_lines[last_id]
            if not isinstance(said, tuple):
                if last is None or last["state"] != "retrying":
                    return
                last["state"] = "retried"
                new = False
            elif last is not None and said[0] > last["attempt"]:
                last.update(attempt=said[0], message=said[1], state="retrying")
                new = False
            else:
                last_id = f"retry:{uuid.uuid4().hex}"
                last = self._retry_lines[last_id] = {
                    "agent": agent, "attempt": said[0], "message": said[1],
                    "state": "retrying"}
                new = True
            line = dict(last)
        text = self._retry_text(line["state"], line["attempt"], line["message"])
        if new:
            self._chat.add("moxi", item_id=last_id, text=text, event="retry",
                           state=line["state"], session_id=self.session_id,
                           agent_id=agent, turn_id=turn_id)
        else:
            self._chat.change(last_id, text=text, state=line["state"])

    def _settle_marks(self) -> None:
        """At a prompt's response nothing more is told of the subagents a child mark
        showed: each still running reads `unknown`, as one that may still run. A retry
        line still open ends with the turn."""
        with self._lock:
            for child in self._marked_children & self._children.keys():
                entry = self._children[child]
                if entry.state == "running":
                    self._children[child] = replace(entry, state="unknown", final=None)
            lines, self._retry_lines = self._retry_lines, {}
        for item_id, line in lines.items():
            if line["state"] == "retrying":
                self._chat.change(item_id, state="ended", text=self._retry_text(
                    "ended", line["attempt"], line["message"]))
        self._settle_child_calls()

    def _settle_child_calls(self) -> None:
        """Where the profile says a subagent is told of only during its prompt, each call
        of a subagent still open is settled with it: its chat item reads `unknown`, which
        says neither that it finished nor that it runs. A later update for the call changes
        the item again. The call stays the subagent's for a later request that names it
        with no mark of its own, for the last `SETTLED_CALLS_KEPT` settled. A call of the
        main agent's own is left as it is."""
        if not self.profile.children_told_in_prompt:
            return
        with self._lock:
            calls, self._child_calls = self._child_calls, {}
            self._settled_calls.update(calls)
            for call_id in list(self._settled_calls)[:-SETTLED_CALLS_KEPT]:
                del self._settled_calls[call_id]
            sid = self.session_id
        for call_id in calls:
            self._chat.change(f"tool:{sid}:{call_id}", status="unknown")

    def _take_agent_fields(self) -> None:
        """Set, once, the profile's fields that differ for the agent `initialize` reported
        (`Profile.agent_fields`), before the host offers its capabilities."""
        rule = self.profile.agent_fields
        changed = {} if rule is None else rule(self.agent_info)
        if changed:
            self.profile = replace(self.profile, **changed)

    # -- chat and options -------------------------------------------------------

    def _chat_changed(self, items: list[dict], cursor: int) -> None:
        endpoint = getattr(self, "endpoint", None)
        if endpoint is not None:
            endpoint.chat_items(items, cursor)

    def _chat_update(self, update: dict, *, session_id: object = None,
                     turn_id: str | None = None) -> str | None:
        kind = update.get("sessionUpdate")
        sid = session_id if isinstance(session_id, str) else self.session_id
        agent_id = self._agent_of(update) or (sid if sid and sid != self.session_id
                                              else self._call_agent(update))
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
            if "content" in fields:
                # An agent may write the call's input as its content before the call runs,
                # and leave it there after.
                fields["content_ran"] = has_run(
                    fields.get("status") or self._chat.value(item_id, "status"))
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
                self._remember_options(self._call("session/load", params))
                self._apply_options(strict=False)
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
        return {**self._chat.read(since, most_bytes=READ_BYTES),
                "turn_self_started": self_started}

    def _remember_options(self, source: object, *, replace: bool = False,
                          late: bool = False) -> None:
        """Keep the options `source` gives. In an update (`late`), an option the answer to
        a set read back at a new value keeps it while the update still names the value
        before: the harness can send that update after its answer (Muse does), late enough
        to fall inside the turn a launch's brief opens. The guard holds back
        that news of the set, not the harness's own later word, so it ends at the first
        of: an update naming another value, a new set of the option, a clear or load
        (`replace`), an answer or load for any call (not `late`) whose options name
        another value than the one set, and the end of the first turn that began after
        the set (`_end_guard_turn`). An update naming the value before is taken after that.
        A harness that goes back to it by itself within that first turn is shown one turn
        late at the earliest, at its next update."""
        if not isinstance(source, dict):
            if replace:
                with self._lock:
                    self._config_options = []
                    self._legacy_modes = {}
                    self._answered = {}
            return
        options = source.get("configOptions")
        modes = source.get("modes")
        with self._lock:
            if replace:
                self._answered = {}
            if isinstance(options, list):
                self._config_options = [copy.deepcopy(one) for one in options
                                        if isinstance(one, dict)]
                if not late:
                    # The harness's answer to a call is what counts.
                    now = {row.get("id"): row.get("currentValue")
                           for row in self._config_options}
                    self._answered = {config_id: guard
                                      for config_id, guard in self._answered.items()
                                      if now.get(config_id, guard[1]) == guard[1]}
                for row in self._config_options if late else ():
                    before, after, _turn = self._answered.get(row.get("id"),
                                                              (None, None, None))
                    if after is None:
                        continue
                    if row.get("currentValue") == before:
                        row["currentValue"] = after
                    else:
                        self._answered.pop(row.get("id"), None)
            elif replace:
                self._config_options = []
            if isinstance(modes, dict):
                self._legacy_modes = copy.deepcopy(modes)
            elif replace:
                self._legacy_modes = {}

    def _start_guard_turn(self, turn_id: str) -> None:
        """A turn began, under the lock: a guard set before it, with no turn of its own
        yet, ends with this one (`_remember_options`)."""
        for config_id, (before, after, turn) in list(self._answered.items()):
            if turn is None:
                self._answered[config_id] = (before, after, turn_id)

    def _end_guard_turn(self, turn_id: str | None) -> None:
        """A turn ended, under the lock: each guard whose first turn after its set this
        was ends, since the harness has answered a whole prompt since."""
        if turn_id is not None:
            self._answered = {config_id: guard
                              for config_id, guard in self._answered.items()
                              if guard[2] != turn_id}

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

    def _apply_options(self, *, strict: bool) -> None:
        """Set each option category this session keeps, after a call that opened or loaded
        it, the model first, since a model decides what else is offered. A value the agent
        doesn't offer, and a model it doesn't read back in its answer to the set, raise
        when `strict`, before any prompt; otherwise the chat says so in one line and the
        agent's own value stays. The offered list decides, but for a profile that sets an
        unlisted model (`sets_unlisted_model`), where the read-back alone does."""
        for category in OPTION_ORDER:
            value = self._wanted.get(category)
            if value is None:
                continue
            option = next((one for one in self.options()
                           if one.get("category") == category), {})
            offered = [str(one.get("value", one.get("id")))
                       for one in option.get("options") or [] if isinstance(one, dict)]
            if category == "model" and not option:
                problem = f"{self.profile.title} offers no choice of model here"
            elif value in offered or (category == "model"
                                      and self.profile.sets_unlisted_model):
                if category != "model":
                    self._set_option(option, value)
                    continue
                if (problem := self._set_model(option, value, strict=strict)) is None:
                    continue
            else:
                problem = (f"{self.profile.title} doesn't offer the "
                           f"{category.replace('_', ' ')} {value!r} here"
                           + (f"; it offers {', '.join(offered)}" if offered else ""))
            if strict:
                # The launch's model may come from `[defaults]`, which the host can't
                # tell from a typed one.
                raise ValueError(f"{problem}; type --model, or --leave-out model"
                                 if category == "model" else problem)
            self._chat.add("moxi", text=problem, event="option",
                           session_id=self.session_id, turn_id=None)

    def _set_model(self, option: dict, value: str, *, strict: bool) -> str | None:
        """Set the model to `value` and read it back from the harness's answer to the set:
        what is wrong, or None. The answer counts, not an update after it. An answer that
        gave no options proves nothing, since the host wrote the value itself: a launch
        refuses it, a pick after the start trusts it."""
        try:
            read = self._set_option(option, value)
        except AcpError as exc:
            return f"{self.profile.title} would not take the model {value!r}: {exc}"
        if not read:
            return (f"{self.profile.title} did not read the model {value!r} back after "
                    "setting it, so Moxi can't tell it was taken") if strict else None
        now = next((row.get("currentValue") for row in self.options()
                    if row.get("id") == option.get("id")), None)
        if now == value:
            return None
        return f"{self.profile.title} did not take the model {value!r}; it has {now!r}"


    @staticmethod
    def _mode_options(wanted: str | Mapping[str, str]) -> dict[str, str]:
        return {"mode": wanted} if isinstance(wanted, str) else dict(wanted)

    def posture(self) -> dict[str, str]:
        """The options that say what the agent asks about, as it last gave them; none
        where the modes are set as a session opens (`modes_at_open`), which reads none."""
        if self.profile.modes_at_open:
            return {}
        names = {name for wanted in self.profile.modes.values()
                 for name in self._mode_options(wanted)}
        return {str(row["id"]): row["currentValue"] for row in self.options()
                if row.get("id") in names and isinstance(row.get("currentValue"), str)}

    def _apply_posture(self) -> None:
        """Set the launch's session posture and read it back. A mode set as the session
        opens (`modes_at_open`) is neither set nor read here. The model goes before it,
        with the options (`_apply_options`); a profile that sets the model again after a
        session opens (`resend_model`) sets the one in force here when none is wanted."""
        if self.mode is not None and not self.profile.modes_at_open:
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
        if self.profile.resend_model and "model" not in self._wanted and current:
            self._set_back("model", current)
        self._write_agent_record()

    def _set_back(self, name: str, value: object) -> None:
        """Set one option and read it back."""
        try:
            offered = self._put_option(name, value, pick=False)
        except AcpError as exc:
            raise ProtocolError(f"{self.profile.title} would not take {name} {value!r}: "
                                f"{exc}") from exc
        now = next((row.get("currentValue") for row in self.options()
                    if row.get("id") == name), None)
        if name == "mode" and offered and now != value:
            raise ProtocolError(f"{self.profile.title} runs in mode {now!r}, not the "
                                f"{value!r} this launch asked for")
        if not offered or now != value:
            raise ProtocolError(f"{self.profile.title} did not take {name} {value!r}; it "
                                f"has {now!r}")

    def option_set(self, config_id: str, value: object) -> bool:
        """Set one option, a person's pick in the chat. A model is kept over later loads
        and clears on every profile, in place of the launch's; every other category where
        the profile says the harness drops it (`keeps_options`). A mode in which a guard
        that is on would miss calls is refused, and the chat says why."""
        return self._put_option(config_id, value, pick=True)

    def _put_option(self, config_id: str, value: object, *, pick: bool) -> bool:
        """Set one option (`option_set`); the model is kept only for a person's `pick`."""
        rows = self.options()
        option = next((row for row in rows if row.get("id") == config_id), None)
        if option is None:
            return False
        category = option.get("category")
        missed = self._guard_gaps(str(value)) if category == "mode" else None
        if missed is not None:
            self._chat.add("moxi", text=missed, event="option",
                           session_id=self.session_id, turn_id=self._turn_id)
            return False
        read = self._set_option(option, value)
        taken = not read or next((row.get("currentValue") for row in self.options()
                                  if row.get("id") == config_id), None) == value
        if taken and isinstance(category, str) and category in OPTION_ORDER \
                and (self.profile.keeps_options or (pick and category == "model")):
            self._wanted[category] = str(value)
        return True

    def _set_option(self, option: dict, value: object) -> bool:
        """Set one option. True when the harness's answer gave the options, so they read
        it back; False when it gave none, and the host wrote the value itself, which
        proves nothing of what the harness runs."""
        config_id = option.get("id")
        before = option.get("currentValue")
        response: object = None
        if option.get("legacy"):
            self._call("session/set_mode", {"sessionId": self.session_id, "modeId": value})
        else:
            response = self._call("session/set_config_option", {
                "sessionId": self.session_id, "configId": config_id, "value": value})
        if isinstance(response, dict) and isinstance(response.get("configOptions"), list):
            self._remember_options(response)
            with self._lock:
                now = next((row.get("currentValue") for row in self._config_options
                            if row.get("id") == config_id), None)
                if isinstance(config_id, str) and now == value and before != value:
                    self._answered[config_id] = (before, value, None)
                elif isinstance(config_id, str):
                    self._answered.pop(config_id, None)
            return True
        with self._lock:
            for row in self._config_options:
                if row.get("id") == config_id:
                    row["currentValue"] = value
            if option.get("legacy"):
                self._legacy_modes["currentModeId"] = value
        return False

    def _watch_agent(self) -> None:
        process = self._proc
        if process is None:
            return
        code = process.wait()
        with self._lock:
            ended_by_host = self._closed
        if not ended_by_host and not self.endpoint.is_gone:
            self.endpoint.on_gone(self._ended(code))

    def _unanswered_call(self, method: str, timeout_s: float) -> str:
        """What a call that got no answer in time says, at a start and after it."""
        if self.profile.is_agent is None:
            return _timed_out(method, timeout_s)
        return f"{self.profile.title} did not answer {method} within {timeout_s:g} s"

    def _call(self, method: str, params: object = None, *, timeout_s: float = 30):
        try:
            return self._connection.call(method, params, timeout_s=timeout_s)
        except TimeoutError as exc:
            raise TimeoutError(self._unanswered_call(method, timeout_s)) from exc
        except AcpError as exc:
            if exc.code == AUTH_REQUIRED and self.profile.sign_in_with is not None:
                raise ValueError(self._signed_out()) from exc
            raise

    def _signed_out(self) -> str:
        """Why the agent wants a sign-in: it did not take the API key it has, or it has
        neither a key nor a sign-in."""
        title, names = self.profile.title, self.profile.key_env
        given = next((name for name in names if self.env.get(name)), None)
        if given is not None:
            return (f"{title} did not accept the API key in {given}: check that key, or "
                    f"{self.profile.sign_in_with}")
        key = f", or set {names[0]}" if names else ""
        return f"{title} is not signed in: {self.profile.sign_in_with}{key}"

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
           off_posture: bool = False,
           model: str | None = None) -> tuple[AcpHost, Endpoint]:
    """Create, open and start one ACP endpoint."""
    host = AcpHost.of(profile)(profile, cwd=cwd, env=env, resume=resume,
                               instructions=instructions, launch=launch_options,
                               needs_guards=needs_guards, agent_args=agent_args, mode=mode,
                               keep_stricter=keep_stricter, off_posture=off_posture,
                               model=model)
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

    from moxi_turns.codex_host import _why

    parser = argparse.ArgumentParser(prog="moxi-turns-acp-host")
    parser.add_argument("--harness", required=True)
    parser.add_argument("--cwd", required=True)
    parser.add_argument("--resume")
    parser.add_argument("--instructions-file")
    parser.add_argument("--needs-guards", action="store_true")
    parser.add_argument("--off-posture", action="store_true")
    parser.add_argument("--effort")
    parser.add_argument("--add-dir", action="append", default=[])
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
    endpoint = None
    try:
        life.install()
        if moxi_proc.lifeline_kind() is not None:
            moxi_proc.lifeline(on_close=life.on_lifeline)
        _host, endpoint = launch(get(args.harness), cwd=args.cwd, resume=args.resume,
                                 instructions=instructions,
                                 launch_options={"add_dir": args.add_dir,
                                                 "mode": args.mode, "model": args.model,
                                                 "thought_level": args.effort},
                                 needs_guards=args.needs_guards,
                                 agent_args=tuple(args.agent_arg), mode=args.mode,
                                 keep_stricter=args.keep_stricter,
                                 off_posture=args.off_posture, model=args.model)
        while not endpoint.wait_closed(0.5):
            pass
    except _Stopped:
        life.disarm()
        if endpoint is None:
            print(f"moxi-turns-acp-host: the launch was stopped before the session was "
                  f"ready ({life.reason})", file=sys.stderr, flush=True)
            return moxi_exit.ERROR
        endpoint.stop(f"the ACP host was stopped ({life.reason})")
    except Exception as exc:  # noqa: BLE001 -- the launch failure is printed for its caller
        life.disarm()
        reason = _why(exc)
        if endpoint is not None:
            endpoint.stop(f"the ACP host failed: {reason}")
        print(f"moxi-turns-acp-host: the ACP launch failed: {reason}", file=sys.stderr,
              flush=True)
        return moxi_exit.ERROR
    life.disarm()
    return moxi_exit.OK


__all__ = ["AcpHost", "launch", "main"]
