"""Codex hook flags, their per-launch trust, the host's ping server, and the hook path
over `moxi.ipc` a host that runs Claude Code headless uses, as the Codex host does on
Windows.

What each session hook raises on the endpoint and answers is one function,
``answer_hook`` (and ``answer_tool`` for a tool hook), which both servers call: the
Codex ``HookServer`` on its raw Unix socket with line frames, and ``IpcHookServer``
over ``moxi.ipc``'s whole protocol (JSON-RPC 2.0, the ``rpc.hello`` first) at
``moxi.ipc.address("turns", "<endpoint name>-hooks")``, a Unix socket on Linux and
macOS and a named pipe on Windows. The Codex host uses ``HookServer`` on Linux and
macOS and ``IpcHookServer`` on Windows (``answers_over_ipc``), and its commands carry
the address either way (``--socket ADDRESS``): the ping speaks ``moxi.ipc`` to an
address that is a pipe (``is_pipe``) and the raw socket to any other. The other hosts'
pings take the second path with ``--hooks NAME`` and make the address themselves, so no
address is on their hook commands; ``hook_command`` writes such a command in the one
form ``sh``, Git Bash and ``cmd.exe`` read alike. ``IpcHookServer`` renders each answer
in Claude Code's hook form (``render_claude``), the same block, refusal and context the
raw socket's ping prints, and the ping prints it as given. On the ``--hooks`` path a PostToolUse
command names, with ``--io-tool``, each tool some after-tool row names; for a call of
one the ping forwards the call's ``tool_input`` and ``tool_response``, or, when they
would pass ``IO_MAX_BYTES``, neither and ``tool_io_dropped`` (``fit_io``). A Codex
ping forwards neither.

The ping (``main``) forwards a hook to the host. Run with ``--guards-only`` it has no
host: it judges one tool call in its own process (``guards_ping``).

Codex's hook commands carry their address on the command line because Codex runs them
with the session's saved environment. SessionStart and UserPromptSubmit return listener text
through ``moxi_turns.hooks``. Stop uses a two-phase block: the ping flushes the block to
stdout and acknowledges that write. No hook closes a turn: Stop and Interrupt are Codex
asking or telling, and the turn ends on Codex's own word (see ``codex``). A
Stop answered unblocked marks the turn ending, so it takes no more steers.

SessionStart fires inside a thread's first turn. Codex says ``resume`` there when the
thread was reloaded before it had any turn; while the host holds the thread unturned
(``start_source``), that ``resume`` is asked of the listeners as ``startup``, and once
the answer is out the host clears the mark (``start_answered``): ``HookServer`` once it
has sent the answer, ``IpcHookServer`` once the ping says it holds it
(``RECEIVED_METHOD``), so an answer that never reached the ping leaves the mark. The
first SessionStart of a thread the host's clear opened is asked as ``clear``, whatever
Codex says, and raises no Ready, since the clear raised it (``start_raised``).
The window's own clear opens a thread without the host's instructions. Its SessionStart
gets the saved seat instructions as start context when the launcher supplied them.

A subagent's hooks run turns' commands too. Its input carries the root thread's
``session_id`` and the subagent's own ``agent_id`` (absent, not null, on the main loop),
and the ping forwards both. A UserPromptSubmit that carries an ``agent_id`` gets no
listener text and raises no ``prompt`` event: those belong to the main loop's prompts.

A main-loop prompt's origin. Codex's hook input carries none, so the host stamps one
(``place_prompt``). It matches the prompt's text against each of its own hand-ins still
out (the ``turn/start`` it has out, the delivery that opened the turn the prompt names, a
steer it is handing in). A prompt that matches one is that delivery's: it carries no
origin, as turns' own submits carry none on Claude Code, and the ``prompt`` event carries
that delivery's ``by`` and ``senders``. A prompt that matches none is typed in the window
and is ``composer`` (``PROMPT_ORIGIN``) only when no hand-in is out; while one is, it
carries no origin and no delivery, so a delivery whose text Codex changed never reads as
the person's. The host also says whether the prompt opens its turn: the first prompt
naming a turn opens it, a later one naming the same turn joins it.

The tool hooks. ``PreToolUse`` is in the launch's hook list only when the host's table
covers Codex (a guard that is on, or a stand-in of one that didn't load), with a
``matcher`` built from every such entry's Codex patterns (``matcher``), so Codex starts
the ping only for those tools; ``PostToolUse`` only when an
installed listener row names ``after-tool``, for every tool. Both lists are fixed for the
launch: a guard turned on later covers Codex calls from the next launch on, and one
turned off stops at the next ``ready``. The ping forwards the tool's name, input and
id, the call's ``cwd`` and the ``transcript_path``; the host matches each call against
its table, runs the judges in its own process, and answers in Codex's hook output form:
a refusal as ``permissionDecision: "deny"`` with the reason, text for the model as
``additionalContext``. A tool hook is answered outside the lock the other hooks share,
so parallel subagents' calls are judged together.

A guard that declared ``on_error = "deny"`` holds when the host can't answer. The
``PreToolUse`` command carries ``--refuse-unanswered``, the cover rule (patterns, ``who``,
``match``) of every entry the host hands ``refuse_table`` at launch, as base64url of its
JSON and fixed for the launch
like the matcher: a host with no window hands it the removal, no-nested-agents and
ask-step entries (``on_error = "deny"`` there) and the stand-ins too. The ping reads
both forms of that value: the base64url form, and a value starting with ``[`` read as
the JSON a host from before the upgrade wrote. A ping
that gets no answer (no host, a host fault, or its wait passed) refuses the call when one
of those rows covers it, by the rule the host matches with, and prints nothing otherwise,
so the call runs. A call or a table it can't read refuses. A deny guard turned off later
still refuses through a dead host until the next launch, which fails closed.

One judge per call. turns also places a guards-only hook in the user's own Codex config
(`codex_user`), and Codex runs it beside the host's hooks on a hosted call. The Codex host
sets `HOST_ENV` and the ACP Codex profile sets `IPC_HOST_ENV` on their app-servers, so that
hook reads the host's address and before judging asks the host (`HOLDS` on the raw socket,
`HOLDS_METHOD` over `moxi.ipc`) whether it holds the
call's thread now and whether its launch's matcher names the call's tool. It passes the call
at once only on a yes to both, since the host's own hook then judges it; on anything else
(nothing at the address, no answer within
`HOLDS_WAIT_S`, another thread, a tool the matcher doesn't name) it judges the call
itself (`host_answers`).

Trust. Each hook is trusted for the launch by its hash in ``-c hooks.state={...}``: sha256
over the canonical JSON (sorted keys, no spaces) of ``{event_name, hooks: [handler]}``,
plus ``matcher`` for a group that has one. Its key's file part is system-specific
(``key_source``), followed by ``:<event_label>:<group>:<handler>``. One ``hooks.state``
holds every key, since a second replaces the first.
"""

from __future__ import annotations

import time

# A ping's wall clock at its start, before its other imports: it rides the ping's ask, and
# the host times the hook from it to its answer.
_STARTED = time.time()
# The imports below come after the stamp on purpose.

import argparse
import base64
import contextvars
import hashlib
import json
import logging
import os
import re
import socket
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import codex_protocol, codex_shell, hooktimes, protocol
from .codex_env import HOST_ENV, IPC_HOST_ENV

log = logging.getLogger("moxi.turns.codex.hooks")

KEY_SOURCE_POSIX = "/<session-flags>/config.toml"
KEY_SOURCE_WINDOWS = "C:\\<session-flags>\\config.toml"
TRUSTED = "trusted"
DEFAULT_TIMEOUT = 600
#: The most Codex lets a turns hook run, in seconds: the timeout turns writes into each
#: hook of a session, past which Codex cuts the hook and goes on without its answer.
CODEX_HOOK_LIMIT_S = DEFAULT_TIMEOUT
INTERRUPT_TIMEOUT = 3
PING_TIMEOUT = 3.0
PRINTED = "printed"
#: The origin the host stamps on a main-loop prompt typed in the window, as Claude Code
#: stamps one typed at its terminal.
PROMPT_ORIGIN = "composer"
#: The refusal of a call a deny guard covers when the host gave no answer; it names no
#: guard, since the ping can't tell which one would have broken.
CANNOT_CHECK = "turns could not check this call"


@dataclass(frozen=True)
class HookEvent:
    event: str
    label: str
    timeout: int
    source: str | None = None


EVENTS = (
    HookEvent("SessionStart", "session_start", DEFAULT_TIMEOUT),
    HookEvent("UserPromptSubmit", "user_prompt_submit", DEFAULT_TIMEOUT),
    HookEvent("Stop", "stop", DEFAULT_TIMEOUT),
    HookEvent("Interrupt", "interrupt", INTERRUPT_TIMEOUT),
    HookEvent("PostCompact", "post_compact", DEFAULT_TIMEOUT, "compact"),
)
EVENT_NAMES = tuple(event.event for event in EVENTS)
#: How long Codex lets a tool hook run, in seconds. The ping's own wait is shorter.
TOOL_TIMEOUT = 30
#: The ping's margin over the host's own bound on a tool hook's answer, in seconds.
TOOL_MARGIN_S = 1.0
PRE_TOOL = HookEvent("PreToolUse", "pre_tool_use", TOOL_TIMEOUT)
POST_TOOL = HookEvent("PostToolUse", "post_tool_use", TOOL_TIMEOUT)
#: The tool hooks, in the launch's hook list only when something needs them.
TOOL_EVENTS = (PRE_TOOL, POST_TOOL)
TOOL_EVENT_NAMES = tuple(event.event for event in TOOL_EVENTS)
#: Every event the ping answers.
PING_EVENTS = EVENT_NAMES + TOOL_EVENT_NAMES
#: The hook-time event each tool hook's wait is recorded under.
TIMED_AS = {"PreToolUse": "guard", "PostToolUse": "after-tool"}
#: The matcher that selects every tool.
EVERY_TOOL = "*"
#: A pattern of only these characters is a plain name, which Codex matches exactly.
_PLAIN = re.compile(r"[A-Za-z0-9_]+")
#: A matcher of only these characters is an exact alternation of names.
_PLAIN_ALTERNATION = re.compile(r"[A-Za-z0-9_|]+")
#: The ping's console script.
PING_SCRIPT = "moxi-turns-ping"
#: The question the user-level guards hook asks the host: does it hold the call's thread
#: now, and does its launch's matcher name the call's tool. Answered `{"ok", "holds"}`.
HOLDS = "holds"
#: The `moxi.ipc` method that asks whether an ACP host judges one call itself.
HOLDS_METHOD = "hook.holds"
#: How long the user-level guards hook waits for the host's answer, in seconds.
HOLDS_WAIT_S = 1.0
#: The beginnings of a named pipe's address, compared without regard to case.
PIPE_PREFIXES = ("\\\\.\\pipe\\", "\\\\?\\pipe\\")
#: The characters a matcher regex escapes in a pattern's literal parts.
_REGEX_META = frozenset("\\.+*?()|[]{}^$")


class HooksUntrusted(RuntimeError):
    """The app-server did not report every launch hook as trusted."""


def hooks_socket(endpoint_dir) -> Path:
    """The hooks' socket of the endpoint in `directory`: in it, or on the short path
    when that is too long for a socket address."""
    return Path(protocol.endpoint_socket(endpoint_dir, protocol.CODEX_HOOKS_SOCK))


def answers_over_ipc() -> bool:
    """Whether the Codex host answers its hooks over `moxi.ipc` (`IpcHookServer`, at a
    named pipe) rather than on its raw socket (`HookServer`): on Windows, and there
    whether or not this Python has Unix sockets."""
    return sys.platform == "win32"


def is_pipe(address) -> bool:
    """Whether a hook address names a named pipe: it begins with ``\\\\.\\pipe\\`` or
    ``\\\\?\\pipe\\``, in any case. A socket path on Linux or macOS never does."""
    return isinstance(address, str) and \
        address[:len(PIPE_PREFIXES[0])].lower() in PIPE_PREFIXES


def key_source(*, windows: bool | None = None) -> str:
    """The synthetic session-flags file Codex keys on this system.

    Codex resolves it against ``/`` on Linux and macOS and the literal ``C:\\`` on
    Windows, whatever the system drive is.
    """
    windows = os.name == "nt" if windows is None else windows
    return KEY_SOURCE_WINDOWS if windows else KEY_SOURCE_POSIX


def command(ping: list[str], socket_path, event: HookEvent,
            wait_s: float = PING_TIMEOUT, refuse: str | None = None, *,
            shell: codex_shell.HookShell | None = None) -> str:
    argv = [*ping, "--socket", str(socket_path)]
    if refuse is not None:
        argv += ["--refuse-unanswered", refuse]
    argv += ["--wait-s", f"{wait_s:g}", event.event]
    if event.source:
        argv += ["--source", event.source]
    return codex_shell.command_line(argv, shell or codex_shell.hook_shell())


def handler(cmd: str, timeout: int) -> dict:
    return {"type": "command", "command": cmd, "timeout": timeout, "async": False}


def hook_key(label: str, group: int = 0, index: int = 0) -> str:
    return f"{key_source()}:{label}:{group}:{index}"


def trusted_hash(label: str, one: dict, matcher: str | None = None) -> str:
    """The hash Codex trusts one group's handler by: the group's `matcher` is hashed
    with it, and a group with none hashes `{event_name, hooks}` alone."""
    ident: dict = {"event_name": label, "hooks": [one]}
    if matcher is not None:
        ident["matcher"] = matcher
    blob = json.dumps(ident, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def matcher(patterns) -> str | None:
    """The `PreToolUse` matcher selecting the tools `patterns` name, or None for none.

    Codex reads a matcher three ways: `*` or empty selects every tool; one of only
    letters, digits, `_` and `|` is an exact alternation of names; anything else is a
    regex found anywhere in the name. So: `*` when any pattern is `*`; `A|B` when every
    pattern is a plain name; else one anchored regex, each pattern's literal characters
    escaped and each `*` written `.*`. The matcher only narrows what Codex asks about;
    the host still matches each call itself."""
    names = list(dict.fromkeys(p for p in patterns if isinstance(p, str) and p))
    if not names:
        return None
    if EVERY_TOOL in names:
        return EVERY_TOOL
    if all(_PLAIN.fullmatch(p) for p in names):
        return "|".join(names)
    return "^(?:" + "|".join(_glob(p) for p in names) + ")$"


def selects(match: str | None, tool: str) -> bool:
    """Whether a `PreToolUse` matcher selects `tool`, by Codex's rule (`matcher`). None
    selects nothing, and so does a regex that doesn't compile."""
    if match is None or not isinstance(tool, str):
        return False
    if match in ("", EVERY_TOOL):
        return True
    if _PLAIN_ALTERNATION.fullmatch(match):
        return tool in match.split("|")
    try:
        return re.search(match, tool) is not None
    except re.error:
        return False


def names(match: str | None, pattern: str) -> bool:
    """Whether a matcher names a guard's `pattern`: a plain name it selects, or a pattern
    with `*` that it selects whole (`*`, or the alternative `matcher` writes for it)."""
    if _PLAIN.fullmatch(pattern):
        return selects(match, pattern)
    if match in ("", EVERY_TOOL):
        return True
    if match is None or not (match.startswith("^(?:") and match.endswith(")$")):
        return False
    return _glob(pattern) in match[4:-2].split("|")


def refuse_table(entries) -> str | None:
    """The `--refuse-unanswered` value: the cover rule of each guard in `entries` (a
    host's table) that declared `on_error = "deny"`, as base64url of compact JSON, or
    None when none did. The value starts with ``W3`` and never ``-``."""
    rows = [{"calls": list(e.calls), "who": e.who,
             "match": dict(e.match) if e.match else None, "match_flags": e.match_flags}
            for e in entries if e.on_error == "deny" and e.calls]
    if not rows:
        return None
    raw = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def read_refuse_table(value: str) -> list:
    """Read the base64url table, or the JSON form a host from before an upgrade uses."""
    raw = value if value.startswith("[") else \
        base64.urlsafe_b64decode(value.encode("ascii")).decode("utf-8")
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("the refuse table is not a list")
    return rows


def refuses(table: str, data: dict) -> bool:
    """Whether an unanswered `PreToolUse` ping refuses its call: when a row of `table`
    covers it, by the host's own rule (`guards.run.Entry.covers`). A table that doesn't
    read or compile, or a call with no tool name, refuses."""
    try:
        from .guards.run import Entry

        tool = data.get("tool_name")
        if not isinstance(tool, str) or not tool:
            return True
        agent_id = data.get("agent_id")
        agent_id = agent_id if isinstance(agent_id, str) and agent_id else None
        given = data.get("tool_input")
        given = given if isinstance(given, dict) else {}
        rows = read_refuse_table(table)
        return any(Entry.of("refuse", row).covers(tool, agent_id, given) for row in rows)
    except Exception:  # noqa: BLE001 - a table it can't read fails closed
        return True


def _glob(pattern: str) -> str:
    return "".join(".*" if ch == "*" else "\\" + ch if ch in _REGEX_META else ch
                   for ch in pattern)


def _toml(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return _toml_string(value)
    if isinstance(value, list):
        return "[" + ",".join(_toml(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(
            f"{_toml_key(key)}={_toml(item)}" for key, item in value.items()
        ) + "}"
    raise TypeError(f"no TOML form for {value!r}")


def _toml_key(key: str) -> str:
    bare = key.replace("_", "").replace("-", "").isalnum()
    return key if bare else _toml_string(key, multiline=False)


def _toml_string(value: str, *, multiline: bool = True) -> str:
    """A literal TOML string when it can hold `value`, else a basic string.

    Literal strings leave backslashes, double quotes and shell metacharacters alone.
    Values with a single quote use the multiline form, unless they contain its closing
    delimiter. Keys stay on the single-line form because Codex's key syntax is one line.
    """
    if "'" not in value:
        return f"'{value}'"
    if multiline and "'''" not in value:
        return f"'''{value}'''"
    return json.dumps(value)


def session_flags(ping: list[str], socket_path, *, hold_wait_s: float = PING_TIMEOUT - 1,
                  listen_wait_s: float = PING_TIMEOUT - 1,
                  prompt_wait_s: float | None = None,
                  pre_matcher: str | None = None, guard_wait_s: float = PING_TIMEOUT - 1,
                  refuse: str | None = None,
                  after_tool: bool = False, after_wait_s: float = PING_TIMEOUT - 1,
                  shell: codex_shell.HookShell | None = None) \
        -> tuple[list[str], dict[str, str]]:
    """The launch's `-c` hook flags and the trust key and hash of each hook.

    Each ping waits its event's bound plus a second: Stop `hold_wait_s`,
    UserPromptSubmit the session's prompt bound `prompt_wait_s` (`listen_wait_s` when
    None), the other session hooks `listen_wait_s`. The waits are in the commands, so a
    session's prompt bound is baked into its flags and their trust hashes.

    `PreToolUse` is added only with a `pre_matcher` (`matcher`), its ping waiting
    `guard_wait_s` plus a margin, and carrying `refuse` (`refuse_table`) when given;
    `PostToolUse` only with `after_tool`, for every tool, its ping waiting `after_wait_s`
    plus the margin. Commands use the form of the shell Codex runs hooks through; a word
    it cannot carry stops the launch and names that word."""
    shell = shell or codex_shell.hook_shell()
    argv: list[str] = []
    keys: dict[str, str] = {}
    for event in EVENTS:
        if event.event == "Stop":
            event_wait_s = hold_wait_s + 1
        elif event.event == "Interrupt":
            event_wait_s = PING_TIMEOUT
        elif event.event == "UserPromptSubmit" and prompt_wait_s is not None:
            event_wait_s = prompt_wait_s + 1
        else:
            event_wait_s = listen_wait_s + 1
        one = handler(command(ping, socket_path, event, event_wait_s, shell=shell),
                      event.timeout)
        argv += ["-c", f"hooks.{event.event}={_toml([{'hooks': [one]}])}"]
        keys[hook_key(event.label)] = trusted_hash(event.label, one)
    tools = []
    if pre_matcher is not None:
        tools.append((PRE_TOOL, pre_matcher, guard_wait_s, refuse))
    if after_tool:
        tools.append((POST_TOOL, EVERY_TOOL, after_wait_s, None))
    for event, match, wait_s, refusing in tools:
        one = handler(command(ping, socket_path, event, _ping_wait(wait_s), refusing,
                              shell=shell),
                      event.timeout)
        argv += ["-c", f"hooks.{event.event}={_toml([{'matcher': match, 'hooks': [one]}])}"]
        keys[hook_key(event.label)] = trusted_hash(event.label, one, match)
    state = {key: {"trusted_hash": value} for key, value in keys.items()}
    argv += ["-c", f"hooks.state={_toml(state)}"]
    return argv, keys


def _ping_wait(wait_s: float) -> float:
    """A tool ping's wait: the host's bound plus the margin, in whole tenths so the
    command (and so its trust hash) is the same for the same bound."""
    return round(max(0.0, wait_s) + TOOL_MARGIN_S, 1)


def trust_problem(result, keys: dict[str, str]) -> str | None:
    listed: dict = {}
    for entry in (result or {}).get("data") or []:
        for hook in entry.get("hooks") or []:
            if hook.get("key") in keys:
                listed[hook["key"]] = hook
    for key in keys:
        hook = listed.get(key)
        if hook is None:
            return f"Codex does not list turns' hook {key}"
        if not hook.get("enabled"):
            return f"Codex lists turns' hook {key} as disabled"
        if hook.get("trustStatus") != TRUSTED:
            return (f"Codex lists turns' hook {key} as {hook.get('trustStatus')!r}, "
                    f"not trusted")
    return None


def hook_fields(data: dict, *, source: str | None = None, event: str | None = None,
                io_tools=()) -> dict:
    """What the ping forwards of a hook's input. A subagent's hook carries its
    `agent_id`; every hook its `cwd` and `transcript_path`; a tool hook the tool's name
    and id, and `PreToolUse` its input; a `PostToolUse` of a tool `io_tools` names its
    `tool_input` and `tool_response` (`io_fields`); UserPromptSubmit the prompt's text; Claude
    Code's UserPromptSubmit and Stop their `prompt_id`. A Stop's background list is
    forwarded as its types (`task_types`) and as `tasks`, each entry's `id` and `type`
    (`unknown` where it gives none). Fields forwarded once read the same again: `tasks`
    and `crons` pass through, so the `moxi.ipc` server can read the ping's fields."""
    fields: dict = {}
    for key in ("session_id", "turn_id", "prompt_id", "agent_id", "cwd",
                "transcript_path", "tool_name", "tool_use_id"):
        value = data.get(key)
        if isinstance(value, str) and value:
            fields[key] = value
    if event == "PreToolUse" and isinstance(data.get("tool_input"), dict):
        fields["tool_input"] = data["tool_input"]
    if event == "PostToolUse" and fields.get("tool_name") in io_tools:
        fields.update(io_fields(data))
    if event == "UserPromptSubmit" and isinstance(data.get("prompt"), str):
        fields["prompt"] = data["prompt"]
    value = data.get("source")
    if isinstance(value, str) and value:
        fields["source"] = value
    elif source:
        fields["source"] = source
    active = data.get("stop_hook_active")
    if isinstance(active, bool):
        fields["stop_hook_active"] = active
    tasks = data.get("background_tasks")
    if isinstance(tasks, list):
        fields["task_types"] = tuple(
            item.get("type") if isinstance(item, dict)
            and isinstance(item.get("type"), str) else "unknown" for item in tasks
        )
        fields["tasks"] = [
            {"id": item.get("id") if isinstance(item.get("id"), str) else None,
             "type": item.get("type") if isinstance(item.get("type"), str)
             else "unknown"}
            for item in tasks if isinstance(item, dict)
        ]
    elif isinstance(data.get("tasks"), list):
        # Forwarded already (the `moxi.ipc` server reads the ping's fields again).
        fields["tasks"] = [
            {"id": item.get("id") if isinstance(item.get("id"), str) else None,
             "type": item.get("type") if isinstance(item.get("type"), str)
             else "unknown"}
            for item in data["tasks"] if isinstance(item, dict)
        ]
        fields["task_types"] = tuple(item["type"] for item in fields["tasks"])
    crons = data.get("session_crons")
    if isinstance(crons, list):
        fields["crons"] = sum(
            1 for cron in crons
            if not (isinstance(cron, dict) and cron.get("recurring") is True)
        )
    elif isinstance(data.get("crons"), int) and not isinstance(data.get("crons"), bool):
        fields["crons"] = data["crons"]
    return fields


def io_fields(data: dict) -> dict:
    """A PostToolUse's `tool_input` (an object) and `tool_response` where it has them,
    and `tool_io_dropped` where it is true. Copilot calls the result `tool_result`."""
    fields: dict = {}
    if isinstance(data.get("tool_input"), dict):
        fields["tool_input"] = data["tool_input"]
    for key in ("tool_result", "tool_response"):
        if key in data:
            fields["tool_response"] = data[key]
    if data.get("tool_io_dropped") is True:
        fields["tool_io_dropped"] = True
    return fields


def fit_io(ask: dict) -> dict:
    """`ask` as the ping sends it: unchanged when it fits `IO_MAX_BYTES`, or when its
    `input` carries no tool input or result; else with neither and `tool_io_dropped`
    true, so the call is still asked about."""
    given = ask.get("input")
    if not isinstance(given, dict) or not ("tool_input" in given or "tool_response" in given):
        return ask
    try:
        size = len(json.dumps(ask, separators=(",", ":"), allow_nan=False).encode())
    except (TypeError, ValueError):
        size = IO_MAX_BYTES
    if size + IO_ENVELOPE_BYTES <= IO_MAX_BYTES:
        return ask
    kept = {k: v for k, v in given.items() if k not in IO_FIELDS}
    return {**ask, "input": {**kept, "tool_io_dropped": True}}


@dataclass(frozen=True)
class HookAnswer:
    """What a session hook answers: `reply`, the frame the server sends back, and
    `on_sent`, or None. `HookServer` calls `on_sent` once it has sent that reply;
    `IpcHookServer` marks the answer with `receipt` and calls `on_sent` when the ping says
    it holds the answer (`RECEIVED_METHOD`). A reply holding `block` is a Stop block,
    which the ping says it has printed."""

    reply: dict
    on_sent: Callable[[], None] | None = None


def answer_hook(harness, frame: dict) -> HookAnswer:
    """One session hook (SessionStart, UserPromptSubmit, Stop, Interrupt, PostCompact)
    raised on the endpoint and answered: what each event raises and answers, for every
    host whose hooks ping it, whatever its server speaks. The caller holds the host's
    one event lock around it.

    `frame` is the event and what the ping forwarded of the hook's input
    (`hook_fields`). The host is `harness`, an adapter with `session_id`, `endpoint`,
    `foreign_hook`, `stop_facts` and `stop_answered`, and any of these, each asked only
    where it has it: `session_opening(source)` (the source a SessionStart is raised
    with, or None to answer it empty, for a host that runs a process per turn and says
    which of their starts are the session's), `ready_at_load` (False when the host's
    load raised no Ready, so a start's or resume's SessionStart raises it), and Codex's
    `start_source`, `start_raised`, `start_answered`, `guards_ready`, `mcp_ready`,
    `on_compacted`, `place_prompt`, `prompt_seen` and `window_clear_instructions`."""
    event = frame.get("event")
    if event not in EVENT_NAMES:
        return HookAnswer({"ok": False, "error": f"unknown hook event {event!r}"})
    session_id = frame.get("session_id")
    if session_id != harness.session_id:
        context = getattr(harness, "window_clear_instructions", None)
        if (context and event == "SessionStart" and session_id
                and frame.get("source") == codex_protocol.SOURCE_CLEAR
                and not frame.get("agent_id")):
            return HookAnswer({"ok": True, "context": context})
        harness.foreign_hook(event, session_id)
        return HookAnswer({"ok": True})
    endpoint = harness.endpoint
    if event in ("SessionStart", "PostCompact"):
        source = frame.get("source")
        source = source if isinstance(source, str) else None
        opening = getattr(harness, "session_opening", None)
        if event == "SessionStart" and opening is not None:
            source = opening(source)
            if source is None:
                return HookAnswer({"ok": True})
        start_source = getattr(harness, "start_source", None)
        if event == "SessionStart" and start_source is not None:
            # Codex says `resume` at the first turn of a thread reloaded before it
            # had any; while the thread has had no turn, that is its start.
            source = start_source(source)
        # The accepted load raised this start's or resume's Ready, and a clear the host
        # ran raised its new thread's.
        start_raised = getattr(harness, "start_raised", None)
        loaded = event == "SessionStart" and (
            (source in ("startup", "resume") and getattr(harness, "ready_at_load", True))
            or (start_raised is not None and start_raised(source)))
        # The guards are read again at each ready; their notes join its context.
        guards_ready = getattr(harness, "guards_ready", None)
        notes = guards_ready() if guards_ready is not None else []
        context = endpoint.ready(source, harness.session_id, announce=not loaded)
        if not loaded:
            # The load, or the clear, settled the MCP servers at its own ready; this one
            # settles them again (a compaction's two readys each do, or join a settle running).
            mcp_ready = getattr(harness, "mcp_ready", None)
            if mcp_ready is not None:
                mcp_ready()
        if notes:
            from .listeners import JOIN

            context = JOIN.join([*([context] if context else []), "\n".join(notes)])
        if source == "compact":
            # A compaction the host sent took effect: its shell stop may begin.
            compacted = getattr(harness, "on_compacted", None)
            if compacted is not None:
                compacted()
        reply = {"ok": True, "context": context}
        start_answered = getattr(harness, "start_answered", None)
        if event == "SessionStart" and start_answered is not None:
            # The mark clears only once the answer is out: a send that fails leaves
            # it, as if this start had not been answered.
            return HookAnswer(reply, start_answered)
        return HookAnswer(reply)
    if event == "UserPromptSubmit":
        if frame.get("agent_id"):
            # A subagent's prompt is its task, not the main loop's prompt.
            return HookAnswer({"ok": True})
        text = frame.get("prompt")
        text = text if isinstance(text, str) else None
        # A prompt typed in the window is the person's (`composer`); one the host
        # handed in for a delivery, or one it cannot place while a hand-in of its own
        # is out, carries no origin.
        place = getattr(harness, "place_prompt", None)
        origin, delivery_id, opens = (place(frame.get("turn_id"), text)
                                      if place is not None else (None, None, None))
        seen = getattr(harness, "prompt_seen", None)
        if seen is not None:
            seen(frame.get("turn_id"), text, origin)
        return HookAnswer({"ok": True, "context": endpoint.prompt(
            text, origin, delivery_id=delivery_id, opens=opens)})
    # A hook answers what it is asked and closes no turn. Stop is the harness asking
    # whether the turn may end; the turn's end is the host's to report.
    if event == "Interrupt":
        return HookAnswer({"ok": True})
    facts = harness.stop_facts(frame)
    # The endpoint orders the report check, stop listeners and stop handler.
    reason = endpoint.on_stop(facts)
    if reason:
        return HookAnswer({"ok": True, "block": reason})
    # Unblocked: once the harness reads this answer it may complete the turn at once,
    # and a steer it takes then can be written into the turn and never answered. The
    # turn is marked ending before the answer goes out.
    harness.stop_answered(facts.turn_id)
    return HookAnswer({"ok": True})


def answer_tool(harness, frame: dict) -> dict:
    """A tool hook: the host's `pre_tool` or `post_tool` answers it. One from another
    session passes the call with nothing to add and says so (`foreign`), and a host
    without the hook passes it too. A host with `owns_session(session_id)` (OpenCode's,
    whose session tree holds its subagents' child sessions) answers for each session that
    says yes; any other host for its `session_id` alone. A host
    fault answers not-ok, which the ping takes as no answer: it refuses a call a deny
    guard covers and passes any other. Tool hooks share no lock: parallel calls are
    answered together."""
    session_id = frame.get("session_id")
    owns = getattr(harness, "owns_session", None)
    if not (owns(session_id) if owns is not None else session_id == harness.session_id):
        harness.foreign_hook(frame.get("event"), session_id)
        return {"ok": True, "foreign": True}
    name = "pre_tool" if frame.get("event") == "PreToolUse" else "post_tool"
    answer = getattr(harness, name, None)
    if answer is None:
        return {"ok": True}
    try:
        return {"ok": True, **answer(frame)}
    except Exception as exc:  # noqa: BLE001 - answered as no answer, like a dead host
        log.exception("the %s hook failed", frame.get("event"))
        return {"ok": False, "error": f"the host's {name} failed: {type(exc).__name__}"}


class HookServer:
    """One Unix socket receiving a Codex host's hook events: the five session hooks
    and, when the launch registered them, the two tool hooks."""

    def __init__(self, harness, socket_path, *, times: hooktimes.Recorder | None = None):
        self.harness = harness
        self.socket_path = Path(socket_path)
        #: The hook times the pings stamp, kept for the doctor.
        self.times = hooktimes.Recorder("codex") if times is None else times
        self.bound = False
        self._server: socket.socket | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._event_lock = threading.RLock()

    @property
    def address(self) -> str:
        """The hook address the pings are given: the socket's path."""
        return str(self.socket_path)

    def start(self) -> "HookServer":
        if self.socket_path.exists():
            verdict, error = protocol.probe(self.socket_path)
            if verdict == protocol.LIVE:
                raise RuntimeError(f"a hook server already listens on {self.socket_path}")
            if verdict != protocol.STALE:
                raise RuntimeError(f"could not prove {self.socket_path} stale: {error}")
            self.socket_path.unlink()
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.socket_path.parent, 0o700)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.socket_path))
        self.bound = True
        os.chmod(self.socket_path, 0o600)
        server.listen(8)
        server.settimeout(0.2)
        self._server = server
        self._thread = threading.Thread(
            target=self._accept_loop, daemon=True, name="turns-codex-hooks",
        )
        self._thread.start()
        self.times.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            self._server.close()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)
        if self.bound:
            self.socket_path.unlink(missing_ok=True)
            self.bound = False
        self.times.close()

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                sock, _ = self._server.accept()
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                return
            threading.Thread(target=self._serve, args=(sock,), daemon=True).start()

    def _serve(self, sock: socket.socket) -> None:
        conn = protocol.LineConn(sock)
        try:
            frame = conn.recv(PING_TIMEOUT)
            if not isinstance(frame, dict):
                return
            if frame.get("op") == HOLDS:
                conn.send({"ok": True, "holds": self._holds(frame)})
                return
            if frame.get("event") in TOOL_EVENT_NAMES:
                # Tool hooks share no lock: parallel calls are judged together.
                reply = self._tool(frame)
            else:
                with self._event_lock:
                    reply = self._dispatch(frame, conn)
            if reply is not None:
                conn.send(reply)
                self._on_timed(frame)
        except (OSError, TimeoutError, protocol.ProtocolError):
            pass
        finally:
            conn.close()

    def _dispatch(self, frame: dict, conn: protocol.LineConn) -> dict | None:
        answer = answer_hook(self.harness, frame)
        conn.send(answer.reply)
        self._on_timed(frame)
        if answer.on_sent is not None:
            answer.on_sent()
        if answer.reply.get("block"):
            # The ping still says when it has printed the block. Whether it did or not,
            # the turn's end is Codex's to report.
            try:
                conn.recv(PING_TIMEOUT)
            except (TimeoutError, protocol.ProtocolError):
                pass
        return None

    def _holds(self, frame: dict) -> bool:
        """The user-level guards hook's question (`HOLDS`): yes only when the host holds
        the call's thread now and its launch's matcher names the call's tool."""
        answers = getattr(self.harness, "answers_for", None)
        session_id, tool = frame.get("session_id"), frame.get("tool_name")
        if answers is None or not isinstance(session_id, str) or not isinstance(tool, str):
            return False
        try:
            return bool(answers(session_id, tool))
        except Exception:  # noqa: BLE001 - a host that can't say answers for nothing
            log.exception("the Codex host could not say whether it answers a call")
            return False

    def _tool(self, frame: dict) -> dict:
        return answer_tool(self.harness, frame)

    def _on_timed(self, frame: dict) -> None:
        """Record the hook's wait: from the ping's stamp to this answer. A frame with no
        stamp (an older ping) and one from another session record nothing. A tool hook's
        wait is recorded as `guard` or `after-tool`."""
        stamp = frame.get("stamp")
        if frame.get("session_id") != self.harness.session_id:
            return
        if isinstance(stamp, bool) or not isinstance(stamp, (int, float)):
            return
        event = frame.get("event")
        self.times.add(TIMED_AS.get(event, event), (time.time() - stamp) * 1000)


#: The `moxi.ipc` hook path: the name's suffix after the endpoint's own name, the
#: protocol versions its hello offers, and its methods.
HOOKS_SUFFIX = "-hooks"
HOOKS_VERSIONS = (1, 1)
HOOK_METHOD = "hook"
PRINTED_METHOD = "hook.printed"
#: The ping's word that it holds an answer marked `receipt`, so the server runs that
#: answer's `on_sent`.
RECEIVED_METHOD = "hook.received"
#: The most the ping waits for the answer to `RECEIVED_METHOD`, in seconds; it waits half
#: of what is left of its own wait when that is less.
RECEIVED_WAIT_S = 1.0
#: How many hooks the `moxi.ipc` hook server answers at once: a Stop waits on the stop
#: handler while parallel subagents' tool hooks are answered beside it.
HOOK_WORKERS = 8
#: How long the `moxi.ipc` hook server's start waits for its address to be served.
SERVE_WAIT_S = 10.0
#: The most one message carries, in bytes: `moxi.ipc`'s line cap, which is also the
#: runner's leg's (`claude_leg.MAX_BODY`). A PostToolUse ask whose tool's input and
#: result would pass it, less `IO_ENVELOPE_BYTES` for the JSON-RPC envelope, goes without
#: them.
IO_MAX_BYTES = 4 * 1024 * 1024
IO_ENVELOPE_BYTES = 256
#: The fields of a PostToolUse the ping forwards for a tool its `--io-tool` names.
IO_FIELDS = ("tool_input", "tool_response", "tool_io_dropped")
#: The characters no word of a hook command holds, so `sh`, Git Bash and `cmd.exe` read
#: each double-quoted word alike.
UNSAFE_CHARS = frozenset('"$`%!\\')


class CommandFormError(ValueError):
    """A hook command word that the one command form can't hold."""


def hooks_name(endpoint_name: str) -> str:
    """The `moxi.ipc` name of the hook server beside the endpoint named `endpoint_name`:
    its address is `moxi.ipc.address("turns", <this>)`."""
    return f"{endpoint_name}{HOOKS_SUFFIX}"


def hook_command(ping, event: HookEvent, hooks: str, wait_s: float, *,
                 io_tools=()) -> str:
    """One hook command on the `moxi.ipc` path, in the form `sh`, Git Bash and `cmd.exe`
    read alike: each word in double quotes, the ping's path with forward slashes, and
    no word holding a character of `UNSAFE_CHARS` or a control character. The words are
    the ping, the event, `--hooks` with the hook server's name, the ping's wait,
    where the event has one, `--source`, and an `--io-tool` for each of `io_tools`, the
    tools whose input and result a PostToolUse forwards. No address is on the line: the
    ping makes it. Raises `CommandFormError` naming the word that can't be written so."""
    from pathlib import PurePath

    words = [PurePath(ping).as_posix(), event.event, "--hooks", hooks,
             "--wait-s", f"{wait_s:g}"]
    if event.source:
        words += ["--source", event.source]
    for tool in io_tools:
        words += ["--io-tool", tool]
    for word in words:
        if not word or any(c in UNSAFE_CHARS or ord(c) < 32 for c in word):
            raise CommandFormError(f"{word!r} can't be written in a hook command that "
                                   "every shell reads alike")
    return " ".join(f'"{word}"' for word in words)


def render_opencode(event: str, reply: dict) -> str | None:
    """A host's tool answer in the form turns' OpenCode plugin reads, one JSON object:
    `{"deny": reason}` before a call, `{"context": text}` after one, else `{}`."""
    reason = reply.get("deny")
    if event == "PreToolUse" and isinstance(reason, str) and reason:
        return json.dumps({"deny": reason}, separators=(",", ":"))
    context = reply.get("context")
    if event == "PostToolUse" and isinstance(context, str) and context:
        return json.dumps({"context": context}, separators=(",", ":"))
    return "{}"


def render_claude(event: str, reply: dict) -> str | None:
    """A host's answer in Claude Code's hook output form: a Stop block, a `PreToolUse`
    refusal, or the text for the model as `additionalContext`; None for no output."""
    from .hooks.wire import envelope

    reason = reply.get("block")
    if isinstance(reason, str) and reason:
        return _block(event, reason)
    reason = reply.get("deny")
    if event == "PreToolUse" and isinstance(reason, str) and reason:
        return _deny(event, reason)
    context = reply.get("context")
    return envelope(event, context) if isinstance(context, str) and context else None


#: The connection whose `hook` call `IpcHookServer.answer` is answering, set for the call.
_ASKING: contextvars.ContextVar = contextvars.ContextVar("moxi_turns_hook_asking")


class IpcHookServer:
    """A host's hook server on `moxi.ipc`: JSON-RPC 2.0, one message per line, the
    `rpc.hello` first, at `moxi.ipc.address("turns", name)` (a Unix socket on Linux and
    macOS, a named pipe on Windows). Its method `hook` takes `{"event", "source",
    "input", "stamp"}`, `input` being what the ping forwards of the hook's input
    (`hook_fields`), and answers `{"ok", "line", "block"}`: the line to print in Claude
    Code's hook form (`render_claude`), or none, and whether it is a Stop block. After
    printing a block the ping calls `hook.printed`. The session hooks are answered by
    `answer_hook` under one lock, the tool hooks by `answer_tool` outside it, as the
    Codex server answers them. Claude Code names a turn by its `prompt_id`, which the
    frame carries as `turn_id`. `render` gives the line (`render_opencode` for OpenCode's
    host), and a tool hook from a session the host doesn't answer for adds `foreign`
    true and no line, so the asker judges the call itself. A Codex host on Windows
    answers its hooks here too, and its pings print the line as the raw socket's would.

    An answer with an `on_sent` (a Codex host's first `SessionStart`) also carries
    `receipt` true, and the server keeps that `on_sent` with the connection that asked.
    Once the ping holds the answer it calls `hook.received` on that connection, and the
    server runs the `on_sent` there, at most once, on a worker thread and outside the
    event lock; no other connection can run it, and it goes when its connection does.
    Every other answer carries no `receipt`. `hook.holds` answers the user-level guards
    hook's question (`HOLDS`) as `HookServer` does."""

    def __init__(self, harness, name: str, *, times: hooktimes.Recorder | None = None,
                 render: Callable[[str, dict], str | None] | None = None):
        self.harness = harness
        self.name = name
        self.render = render_claude if render is None else render
        self.address: str | None = None
        self.times = hooktimes.Recorder(harness.name) if times is None else times
        self._event_lock = threading.RLock()
        #: How many Stop blocks the pings said they printed (`hook.printed`).
        self.printed = 0
        #: The `on_sent` of each connection whose answer waits for `hook.received`.
        self._waiting: dict = {}
        self._waiting_lock = threading.Lock()
        self._loop = None
        self._server = None
        self._thread: threading.Thread | None = None

    def start(self) -> "IpcHookServer":
        """Serve the address; raises `OSError` when it can't be served."""
        import concurrent.futures

        from moxi import ipc

        self.address = ipc.address("turns", self.name)
        ready: concurrent.futures.Future = concurrent.futures.Future()
        self._thread = threading.Thread(target=self._serve, args=(ready,), daemon=True,
                                        name="turns-hooks")
        self._thread.start()
        try:
            ready.result(timeout=SERVE_WAIT_S)
        except BaseException as exc:
            self.stop()
            if isinstance(exc, OSError):
                raise
            raise OSError(f"cannot serve the hooks at {self.address}: {exc}") from exc
        self.times.start()
        return self

    def _serve(self, ready) -> None:
        import asyncio

        from moxi import aio, ipc

        async def main() -> None:
            try:
                server = await ipc.serve(self.address, self._handle,
                                         hello=ipc.Hello(HOOKS_VERSIONS),
                                         on_close=self._closed)
            except BaseException as exc:
                ready.set_exception(exc)
                return
            self._loop = asyncio.get_running_loop()
            self._server = server
            ready.set_result(None)
            await server.serve_forever()

        try:
            aio.run(main, workers=HOOK_WORKERS)
        except BaseException as exc:  # noqa: BLE001 - the thread's end, logged
            if not ready.done():
                ready.set_exception(exc)
            else:
                log.exception("the hook server's loop failed")

    def stop(self) -> None:
        loop, server = self._loop, self._server
        if loop is not None and server is not None:
            try:
                loop.call_soon_threadsafe(server.close)
            except RuntimeError:
                pass                          # the loop has closed
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=SERVE_WAIT_S)
        if self.address is not None and (thread is None or not thread.is_alive()):
            # The server let its lock go with its socket; its file goes too.
            protocol.remove_lock(self.address)
        self.times.close()

    def _closed(self, conn) -> None:
        """A connection ended: an `on_sent` still waiting on it goes with it."""
        with self._waiting_lock:
            self._waiting.pop(conn, None)

    async def _handle(self, conn, method: str, params) -> dict:
        from moxi import aio, ipc

        if method == HOOK_METHOD:
            # The offload carries the context, so `answer` knows the connection asking.
            _ASKING.set(conn)
            return await aio.offload(self.answer, params)
        if method == HOLDS_METHOD:
            params = params if isinstance(params, dict) else {}
            answers = getattr(self.harness, "answers_for", None)
            session_id, tool = params.get("session_id"), params.get("tool_name")
            holds = False
            if answers is not None and isinstance(session_id, str) \
                    and isinstance(tool, str):
                try:
                    holds = bool(answers(session_id, tool))
                except Exception:  # noqa: BLE001 -- a host fault answers for nothing
                    log.exception("the %s host could not say whether it answers a call",
                                  getattr(self.harness, "name", "hook"))
            return {"ok": True, "holds": holds}
        if method == PRINTED_METHOD:
            self.printed += 1
            return {"ok": True}
        if method == RECEIVED_METHOD:
            with self._waiting_lock:
                on_sent = self._waiting.pop(conn, None)
            if on_sent is not None:
                await aio.offload(on_sent)
            return {"ok": True}
        raise ipc.RpcError(-32601, f"no method {method!r}")

    def answer(self, params) -> dict:
        """One `hook` call answered: the event raised on the endpoint and its answer
        rendered. An answer with an `on_sent` carries `receipt` true, and its `on_sent`
        waits with the connection that asked for that connection's `hook.received`;
        called outside a connection's call it waits on none and never runs."""
        params = params if isinstance(params, dict) else {}
        event = params.get("event")
        given = params.get("input")
        given = given if isinstance(given, dict) else {}
        frame = {"event": event, **hook_fields(given, source=params.get("source")
                                               if isinstance(params.get("source"), str)
                                               else None, event=event)}
        if event == "PostToolUse":
            # The ping forwarded these only for a tool its `--io-tool` names.
            frame.update(io_fields(given))
        if "turn_id" not in frame and "prompt_id" in frame:
            frame["turn_id"] = frame["prompt_id"]
        on_sent = None
        if event in TOOL_EVENT_NAMES:
            reply = answer_tool(self.harness, frame)
        else:
            with self._event_lock:
                answered = answer_hook(self.harness, frame)
            reply, on_sent = answered.reply, answered.on_sent
        if not reply.get("ok"):
            return {"ok": False, "error": reply.get("error", "the host did not answer")}
        if reply.get("foreign"):
            return {"ok": True, "line": None, "block": False, "foreign": True}
        stamp = params.get("stamp")
        if (frame.get("session_id") == self.harness.session_id
                and not isinstance(stamp, bool) and isinstance(stamp, (int, float))):
            self.times.add(TIMED_AS.get(event, event), (time.time() - stamp) * 1000)
        result = {"ok": True, "line": self.render(event, reply),
                  "block": bool(reply.get("block"))}
        if on_sent is not None:
            conn = _ASKING.get(None)
            if conn is not None:
                with self._waiting_lock:
                    if not conn.closed:
                        self._waiting[conn] = on_sent
            result["receipt"] = True
        return result


def _unanswered(ping) -> str | None:
    """The refusal a ping prints once its hook has ended with no answer, or None: only a
    `PreToolUse` ping carrying a table, for a call that table covers."""
    if ping.answered or ping.event != "PreToolUse" or ping.refuse is None:
        return None
    if not refuses(ping.refuse, ping.data):
        return None
    form = getattr(ping, "form", None)
    return deny_antigravity(CANNOT_CHECK) if form == "antigravity" \
        else _deny(ping.event, CANNOT_CHECK)


def antigravity_input(data: dict) -> dict:
    """An Antigravity hook's input in the fields `hook_fields` reads: the session is the
    root conversation, a subagent's conversation its `agent_id`, and the tool's name, id
    and own input come from `toolCall`, with the fields the guards read added
    (`acp.antigravity.tool_input`), so the ping's own refusal reads them too."""
    from .acp.antigravity import tool_input

    out: dict = {}
    root, own = data.get("rootConversationId"), data.get("conversationId")
    session = root if isinstance(root, str) and root else own
    if isinstance(session, str) and session:
        out["session_id"] = session
        if isinstance(own, str) and own and own != session:
            out["agent_id"] = own
    call = data.get("toolCall")
    if isinstance(call, dict):
        for given, key in (("name", "tool_name"), ("id", "tool_use_id")):
            if isinstance(call.get(given), str) and call[given]:
                out[key] = call[given]
        if isinstance(call.get("args"), dict):
            out["tool_input"] = dict(tool_input(str(out.get("tool_name", "")), call["args"]))
    for given, key in (("cwd", "cwd"), ("transcriptPath", "transcript_path")):
        if isinstance(data.get(given), str) and data[given]:
            out[key] = data[given]
    return out


def deny_antigravity(reason: str) -> str:
    """A `PreToolUse` refusal as Antigravity reads it; the model reads `reason`."""
    if not isinstance(reason, str):
        raise TypeError("a refusal's reason must be a string")
    return json.dumps({"decision": "deny", "reason": reason}, separators=(",", ":"))


#: How the ping reads a harness's own hook input (`--form`).
FORMS = {"antigravity": antigravity_input}


def _left(deadline: float) -> float:
    """Seconds left until `deadline` (a `time.monotonic()` time), never below zero."""
    return max(0.0, deadline - time.monotonic())


def _hello_by(client, deadline: float) -> None:
    """`client.hello` ended by `deadline`: the client is closed then if the hello is
    still waiting, and the hello raises."""
    timer = threading.Timer(_left(deadline), client.close)
    timer.daemon = True
    timer.start()
    try:
        client.hello(HOOKS_VERSIONS)
    finally:
        timer.cancel()


class _IpcPing:
    """The ping's `moxi.ipc` path: forward the hook to the host's `IpcHookServer` and
    print the line it answers. With `--hooks NAME` it makes the address from its own
    environment; with `--socket` naming a pipe (a Codex host's on Windows) it is given
    the `address` whole, since Codex runs hooks with the session's saved environment,
    and it sends a `PreToolUse` with its `tool_input` or not at all (`fit_io` stays on the
    `--hooks` path). Connecting, the hello and the call all end by one deadline, `wait_s`
    after the body starts. An answer marked `receipt` is acknowledged with
    `hook.received` before anything is printed; that call waits at most
    `RECEIVED_WAIT_S` and half of what is left, and its failure costs nothing but a log
    line."""

    def __init__(self, name: str | None, event: str, source: str | None, wait_s: float,
                 stamp: float | None = None, io_tools=(), refuse: str | None = None,
                 form: str | None = None, *, address: str | None = None):
        self.name = name
        #: The address given on the command line (`--socket`), or None to make it.
        self.address = address
        #: The harness whose hook input form the ping reads (`FORMS`), or None for
        #: Claude Code's.
        self.form = form
        #: The deny guards' cover rule (`refuse_table`), on a `PreToolUse` ping only.
        self.refuse = refuse
        self.data: dict = {}
        self.answered = False
        self.event = event
        self.source = source
        self.wait_s = wait_s
        self.stamp = stamp
        #: The tools whose PostToolUse forwards its input and result (`--io-tool`).
        self.io_tools = frozenset(io_tools)
        self.client = None
        self.block = False

    def body(self, data: dict) -> str | None:
        from moxi import ipc

        deadline = time.monotonic() + self.wait_s
        if self.form is not None:
            data = FORMS[self.form](data)
        self.data = data
        address = self.address if self.address is not None \
            else ipc.address("turns", self.name)
        self.client = ipc.connect(address, timeout_s=min(PING_TIMEOUT, self.wait_s))
        _hello_by(self.client, deadline)
        ask = {"event": self.event, "source": self.source,
               "input": hook_fields(data, source=self.source, event=self.event,
                                    io_tools=self.io_tools)}
        if self.address is None:
            ask = fit_io(ask)
        if self.stamp is not None:
            ask["stamp"] = self.stamp
        reply = self.client.call(HOOK_METHOD, ask, timeout_s=_left(deadline))
        if not isinstance(reply, dict) or not reply.get("ok"):
            raise RuntimeError((reply or {}).get("error", "the hook host did not answer"))
        self.block = bool(reply.get("block"))
        line = reply.get("line")
        if reply.get("receipt") is True:
            self._received(deadline)
        return line if isinstance(line, str) and line else None

    def _received(self, deadline: float) -> None:
        """Tell the server this ping holds its answer (`RECEIVED_METHOD`). A failure, or
        no answer in time, is logged and the answer is printed all the same."""
        wait_s = min(RECEIVED_WAIT_S, _left(deadline) / 2)
        try:
            if wait_s <= 0:
                raise TimeoutError("no time is left to say the answer came")
            self.client.call(RECEIVED_METHOD, timeout_s=wait_s)
        except Exception as exc:  # noqa: BLE001 - the answer is printed whatever this does
            log.warning("hook %s could not say its answer came: %s", self.event, exc)

    @staticmethod
    def render(event: str, line: str) -> str:
        """The host rendered the line already."""
        return line

    unanswered = _unanswered

    def on_emitted(self, text) -> None:
        self.answered = True
        try:
            if self.block and self.client is not None:
                self.client.call(PRINTED_METHOD, timeout_s=PING_TIMEOUT)
        finally:
            self.close()

    def error(self, exc, *, where) -> None:
        log.warning("hook %s failed at %s: %s", self.event, where, exc)
        self.close()

    def close(self) -> None:
        if self.client is not None:
            client, self.client = self.client, None
            try:
                client.close()
            except Exception:  # noqa: BLE001 - the ping is ending either way
                pass


class _Ping:
    def __init__(self, path: Path, event: str, source: str | None,
                 wait_s: float, stamp: float | None = None,
                 refuse: str | None = None):
        self.path = path
        #: The deny guards' cover rule (`refuse_table`), on a `PreToolUse` ping only.
        self.refuse = refuse
        #: The hook's input, kept for the refusal of an unanswered call.
        self.data: dict = {}
        #: Whether the hook ran to its end: something printed, or silence chosen.
        self.answered = False
        self.stamp = stamp
        self.event = event
        self.source = source
        self.wait_s = wait_s
        self.conn: protocol.LineConn | None = None
        self.block = False
        self.deny = False

    def body(self, data: dict) -> str | None:
        self.data = data
        self.conn = protocol.connect(self.path, PING_TIMEOUT)
        ask = {"event": self.event, **hook_fields(data, source=self.source,
                                                  event=self.event)}
        if self.stamp is not None:
            ask["stamp"] = self.stamp
        self.conn.send(ask)
        reply = self.conn.recv(self.wait_s)
        if not isinstance(reply, dict) or not reply.get("ok"):
            raise RuntimeError((reply or {}).get("error", "the hook host did not answer"))
        reason = reply.get("block")
        if isinstance(reason, str) and reason:
            self.block = True
            return reason
        reason = reply.get("deny")
        if self.event == "PreToolUse" and isinstance(reason, str) and reason:
            self.deny = True
            return reason
        context = reply.get("context")
        return context if isinstance(context, str) and context else None

    def render(self, event: str, text: str) -> str:
        """`PreToolUse`'s output: a refusal, or text for the model."""
        if self.deny:
            return _deny(event, text)
        from .hooks.wire import envelope

        return envelope(event, text)

    def on_emitted(self, text) -> None:
        self.answered = True
        try:
            if self.block and self.conn is not None:
                self.conn.send({"op": PRINTED})
        finally:
            self.close()

    def error(self, exc, *, where) -> None:
        log.warning("Codex hook %s failed at %s: %s", self.event, where, exc)
        self.close()

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    unanswered = _unanswered


def _block(event: str, reason: str) -> str:
    return json.dumps({"decision": "block", "reason": reason}, separators=(",", ":"))


def _deny(event: str, reason: str) -> str:
    """A `PreToolUse` refusal in Codex's hook output form; the model reads `reason`."""
    if not isinstance(reason, str):
        raise TypeError("a refusal's reason must be a string")
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": event, "permissionDecision": "deny",
        "permissionDecisionReason": reason}}, separators=(",", ":"))


def host_answers(data: dict, env=None, *, wait_s: float = HOLDS_WAIT_S) -> bool:
    """Whether the host `HOST_ENV` names in `env` (`os.environ` when None) answers for
    this `PreToolUse` call: it holds the call's thread and its matcher names the call's
    tool. `HOST_ENV` names a raw socket, or a pipe (`is_pipe`), asked over `moxi.ipc`
    (`HOLDS_METHOD`) at that address; `IPC_HOST_ENV` names an ACP host's `moxi.ipc` hook
    server. Nothing at the address, no answer within `wait_s` (all steps together), or
    any other answer is no."""
    source_env = os.environ if env is None else env
    path = source_env.get(HOST_ENV)
    ipc_name = source_env.get(IPC_HOST_ENV)
    session_id, tool = data.get("session_id"), data.get("tool_name")
    if (not path and not ipc_name) or not isinstance(session_id, str) or not session_id \
            or not isinstance(tool, str) or not tool:
        return False
    deadline = time.monotonic() + wait_s
    if not path or is_pipe(path):
        from moxi import ipc

        try:
            address = path or ipc.address("turns", ipc_name, env=source_env)
            with ipc.connect(address, timeout_s=wait_s) as client:
                _hello_by(client, deadline)
                reply = client.call(HOLDS_METHOD, {"session_id": session_id,
                                                   "tool_name": tool},
                                    timeout_s=_left(deadline))
        except (OSError, ValueError, ipc.IpcError):
            return False
        return isinstance(reply, dict) and reply.get("ok") is True \
            and reply.get("holds") is True
    conn = None
    try:
        conn = protocol.connect(path, wait_s)
        conn.send({"op": HOLDS, "session_id": session_id, "tool_name": tool})
        reply = conn.recv(max(0.01, deadline - time.monotonic()))
    except (OSError, TimeoutError, protocol.ProtocolError, ValueError):
        return False
    finally:
        if conn is not None:
            conn.close()
    return isinstance(reply, dict) and reply.get("ok") is True and reply.get("holds") is True


def main(argv=None) -> int:
    """The ping: forward one hook to its host and print the answer. `--socket` names a
    Codex host's hook address: its raw socket, or, when it is a pipe (`is_pipe`), its
    `moxi.ipc` hook server (`IpcHookServer`) at that address; `--hooks` names a host's
    `moxi.ipc` hook server, whose address the ping makes itself. With `--guards-only` it
    judges the call itself, with no host (`guards_ping`); with `--harness` and no event,
    it is OpenCode's plugin's ping, which asks turns' OpenCode host first
    (`guards_ping`)."""
    words = sys.argv[1:] if argv is None else list(argv)
    if "--guards-only" in words or "--harness" in words:
        from . import guards_ping

        return guards_ping.main(words)
    parser = argparse.ArgumentParser(prog="moxi-turns-ping", allow_abbrev=False)
    parser.add_argument("event", choices=PING_EVENTS)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--socket")
    where.add_argument("--hooks", metavar="NAME")
    parser.add_argument("--source")
    parser.add_argument("--wait-s", type=float, default=PING_TIMEOUT,
                        help=argparse.SUPPRESS)
    parser.add_argument("--refuse-unanswered", help=argparse.SUPPRESS)
    parser.add_argument("--io-tool", action="append", default=[], help=argparse.SUPPRESS)
    parser.add_argument("--form", choices=sorted(FORMS), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.form is not None and args.hooks is None:
        parser.error("--form needs --hooks")
    if args.wait_s <= 0:
        parser.error("--wait-s must be greater than zero")

    from .hooks.run import emit, run

    if args.hooks is not None or is_pipe(args.socket):
        ipc_ping = _IpcPing(args.hooks, args.event, args.source, args.wait_s, _STARTED,
                            io_tools=args.io_tool, refuse=args.refuse_unanswered,
                            form=args.form, address=args.socket)
        run(args.event, ipc_ping.body, seconds=args.wait_s, on_error=ipc_ping.error,
            on_emitted=ipc_ping.on_emitted, render=ipc_ping.render)
        _refuse_unanswered(ipc_ping, emit)
        return 0

    ping = _Ping(Path(args.socket), args.event, args.source, args.wait_s, _STARTED,
                 args.refuse_unanswered)
    render = _block if args.event == "Stop" else \
        ping.render if args.event == "PreToolUse" else None
    kwargs = {"render": render} if render is not None else {}
    run(args.event, ping.body, seconds=args.wait_s, on_error=ping.error,
        on_emitted=ping.on_emitted, **kwargs)
    _refuse_unanswered(ping, emit)
    return 0


def _refuse_unanswered(ping, emit) -> None:
    """The wall is down and nothing was printed: a covered call is refused here."""
    refusal = ping.unanswered()
    if refusal is not None:
        try:
            emit(refusal)
        except OSError as exc:
            log.warning("hook %s could not print its refusal: %s", ping.event, exc)


__all__ = [
    "CommandFormError", "HOOK_METHOD", "HOOKS_SUFFIX", "HOOKS_VERSIONS", "HookAnswer",
    "IO_ENVELOPE_BYTES", "IO_FIELDS", "IO_MAX_BYTES",
    "IpcHookServer", "PRINTED_METHOD", "RECEIVED_METHOD", "RECEIVED_WAIT_S",
    "UNSAFE_CHARS", "answer_hook", "answer_tool", "answers_over_ipc",
    "antigravity_input", "deny_antigravity",
    "fit_io", "hook_command", "hooks_name", "io_fields", "render_claude",
    "render_opencode",
    "EVENTS", "EVENT_NAMES", "EVERY_TOOL", "HookEvent", "HookServer", "HooksUntrusted",
    "KEY_SOURCE_POSIX", "KEY_SOURCE_WINDOWS", "PING_EVENTS", "POST_TOOL", "PRE_TOOL",
    "TOOL_EVENTS", "TOOL_EVENT_NAMES",
    "CANNOT_CHECK", "FORMS", "HOLDS", "HOLDS_METHOD", "HOLDS_WAIT_S", "HOST_ENV",
    "IPC_HOST_ENV", "PING_SCRIPT", "TRUSTED",
    "command", "handler", "hook_fields", "hook_key", "hooks_socket", "host_answers",
    "key_source", "main", "matcher", "names", "read_refuse_table", "refuse_table",
    "refuses", "selects", "session_flags",
    "trust_problem", "trusted_hash",
]
