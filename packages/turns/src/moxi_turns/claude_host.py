"""`moxi-turns-claude-host`: a headless Claude Code session as a process of its own.

    moxi-turns-claude-host --cwd DIR --session-id U [--claude BIN] -- <claude flags>

An internal entry, spawned and never typed: comms' Claude wrapper execs it once it has
bound its name and forked its adapter. The host serves a turns endpoint whose harness is
`claude` and whose pid is the host's own, so `turns.find(pid=<host>)` finds it. It
offers `deliver`, `only-if-idle`, `steer`, `stop-handler`, `exit`, `agents`,
`after-tool`, `usage` and `reply-text`; no `clear` and no `compact`.

The run. A delivered turn runs in a `claude -p --input-format stream-json
--output-format stream-json --verbose --replay-user-messages` run on the session, in
`--cwd`, started with `moxi.proc.spawn(procs.with_stdin(<fifo>, argv),
lifeline="watch")`. Its stdin is a named pipe in the endpoint's folder; the host writes
each turn's text there as one stream-json user message with a `uuid` of its own, so no
part of a turn's text is ever on a command line. Every such message carries
`text_not_typed`, so the text is read as plain text, and a text whose first character,
after white space and a byte order mark, is `/` is written after a line of the host's
own (`Message from <by>:`, or `Message:`, with `by` cleaned and cut at 64 characters)
and a blank line, which keeps it plain if that field is ever dropped. The delivery's
own text is not changed in the endpoint's record. At each turn's end the host looks
for its messages' rows in Claude Code's transcript, by the uuids it sent: a row
without the mark the field leaves warns once a session, in the host's log and the
session's trouble line, and each reading is recorded in turns' state folder for
`moxi doctor turns`; no row, or a transcript that can't be read, says nothing, and
no message is ever held or dropped for this. The first run's session words are
`--session-id U` for a new session, `--resume U` for a continued one (the passthrough
held `--resume U`), or `--session-id U --resume R --fork-session` for a fork of R (the
passthrough held `--resume R --fork-session`); every later run's are `--resume U`. The
host owns the run's one `--settings`: a file in the endpoint's folder holding its hooks,
merged after the user's own into a passthrough `--settings` file's or JSON's settings,
which is read and never changed. The host copies each stream line to its stdout.

At most one run lives. A delivery made while it lives goes onto its stdin with
`priority: "later"`, so Claude Code runs it as its next turn, after a turn of its own it
may have begun; a steer goes on with `priority: "next"` and joins the open turn; nothing
is written with `"now"`. At most one message of the host's waits in Claude Code's queue
at a time, a steer written while a delivery waits behind a turn of Claude Code's own the
one exception (it joins that turn, and the delivery runs after it). A new run starts only
when none lives.

Turns. Claude Code writes a `command_lifecycle` line for each message (`queued`,
`started`, `completed`, `cancelled`), opens each turn with one `system/init` line and
closes it with one `result`. A turn opens at its `init`, tied to the delivery whose
`started` came since the last `result`, or as Claude Code's own turn when none did. A
`started` while a turn is open is a message joining it (a steer). A turn ends at the
first of its `result` and the main loop's Stop answered with no block; after such a Stop
the host waits up to 2 s for the result, then ends the turn as `answer`. Results are
matched to turns by the uuids they name (`user_message_uuids`), not by order; a result
that names none is the open turn's when that turn took no message of the host's (a turn
Claude Code started), else the latest ended turn's that took none. A result for a turn
that has ended adds its usage and changes nothing else. A steer whose turn's result
comes before its `started` is reported held: Claude Code runs it as a turn of its own.
A turn's outcome is its result's: `answer` for a `success` that is not `is_error`, else
`error` with a one-line error (`result_error`): the rate limit the run's stream last
refused, the API status, and the result's text. A tool call that failed inside the turn
changes neither. A `rate_limit_event` whose status lets the request through
(`LIMIT_ALLOWED`) refuses nothing (`refused_limit`).

The run's end. At each turn's end the host stops every background shell the run lists
(`stop_task` on stdin), a subagent's own included; the run stays while it lists a
subagent, a monitor or an entry of unknown kind. The list comes from the latest main-loop
Stop's `background_tasks`; the stream's `background_tasks_changed` drops an id it no
longer lists and adds a new one as unknown. The run ends at a turn's end or a list
change that leaves no subagent, monitor or unknown entry, while no turn is open and no
message of the host's waits; or once no turn has run in it for an hour, whatever it
holds. A subagent or monitor that drops from the list between turns reports with a turn
of its own just after, so the run waits up to `REPORT_WAIT_S` for that turn. The end is decided under the lock `submit` takes, and a delivery after it starts
the next run once the old run's `claude` has exited. Ending a run closes its lifeline:
the core's watch ends `claude` and every descendant it has seen. A run that exits by
itself, or whose stdin can't be written, with a message of the host's not yet started
hands it to the next run, which starts with `--resume`. An only-if-idle delivery that a
turn of Claude Code's own overtakes is withdrawn with `cancel_async_message`: withdrawn,
it reads refused `busy-turn`; too late, it runs as written.

Events. The host's settings name SessionStart, UserPromptSubmit and Stop hooks, and
PostToolUse for every tool only when an installed listener row names `after-tool`. Each
is the ping on the `moxi.ipc` hook path (`codex_hooks.IpcHookServer`). The PostToolUse
command names the tools some after-tool row names (`--io-tool`), and for a call of one
the ping forwards Claude Code's `tool_input` and `tool_response`, which reach only the
rows naming it (`Endpoint.after_tool`). The first run's
SessionStart raises `load` and `ready` with its source, a later run's `resume` is
answered empty, and a compaction's raises `ready("compact")`. The host raises `turn` at
each turn's end, `usage` once per run (the stream's rate-limit windows as `rateLimits`,
`utilization` read as a fraction, with the last result's `usage` and `modelUsage`), and
`gone` as it ends. The host registers no tool or permission hook: turns' Claude runner,
which every run loads, judges the guards. Each run's environment names the host's pid
(`CLAUDE_HOST_ENV`), so the endpoint the runner spawns for the run serves the guards alone
(`claude_endpoint.GuardsOnly`): no caller finds it and it raises no listener event, holds
no Stop and keeps no report duty. The host's endpoint is the session's one endpoint.

Refusals, exit 2 before anything starts: a passthrough word the host owns (`-p`,
`--print`, `--input-format`, `--output-format`, `--session-id`, `--bg`,
`--background`); a resume it can't name (`-c`, `--continue`, `--from-pr`, `--teleport`,
`--resume` or `-r` without a UUID, `--resume X` without `--fork-session` where X is not
the session, `--fork-session` without `--resume`); what breaks a later run
(`--no-session-persistence`, `-w`, `--worktree`, `--tmux`); what turns hooks or plugins
off (`--bare`, `--safe-mode`, a passthrough `--settings` that is no JSON object or sets
`disableAllHooks` or `allowManagedHooksOnly`, sets `CLAUDE_CODE_SIMPLE` or
`CLAUDE_CODE_SAFE_MODE` in its `env`, or turns a `moxi-turns@` plugin off), and a host
environment that sets either variable to anything but empty, `0` or `false`.

Checks, exit 1 before the first run: a Claude Code older than `MIN_CLAUDE` (the first
seen to write `command_lifecycle` and take `priority` and `cancel_async_message`); a
turns whose Claude endpoint has no guards-only mode for a host's run; a passthrough
`--plugin-dir` that loads another `moxi-turns` runner (with none, the host adds its own
runner's and gate's); a ping path the command form can't write. And at a run's first `init`: when the host's
own SessionStart hook has not called, hooks are off in this session's settings, and when
the run has written no `command_lifecycle` line for a message of the host's, this Claude
Code can't be driven: the run ends, its turn reads `error`, and the host exits 1.

Its end. SIGTERM, SIGINT, SIGHUP (CTRL_BREAK on Windows), turns' `exit` command and its
lifeline closing each stop the host: a live run is ended, a turn in flight reads
`aborted`, the endpoint closes, and the host exits 0 once the run has exited, waited
for up to `END_WAIT_S`, its FIFO and the endpoint's folder removed with it. Its log goes
to stderr.

Windows is not served yet: `procs.with_stdin` ends in `os.execv`, which there starts a
new process rather than keeping the pid the run's Job Object holds, and turns' endpoint
has no named-pipe server there. The host exits 1 at start on Windows, saying so.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from moxi import files

from . import protocol
from .harness import CommandRequest, Delivery, Harness
from .results import Agent, Agents, Ran, StopFacts

PROG = "moxi-turns-claude-host"
#: The oldest Claude Code the host drives: the first seen to write `command_lifecycle`
#: lines and take a message's `priority` and `cancel_async_message`.
MIN_CLAUDE = (2, 1, 332)
#: How long the host waits for a turn's `result` after its Stop ended it, in seconds.
RESULT_WAIT_S = 2.0
#: How long a run lives with no turn in it, whatever it holds, in seconds.
HOLD_S = 3600.0
#: How often the host looks at a held run's hour, in seconds.
TICK_S = 5.0
#: How long a run waits for the turn a finished subagent or monitor reports with, from
#: the stream line that drops it from the list, in seconds.
REPORT_WAIT_S = 10.0
#: How long the host's end waits for its ending run to exit before it removes the run's
#: FIFO and the endpoint's folder, in seconds: the lifeline's SIGKILL comes after
#: `moxi.proc.KILL_GRACE`.
END_WAIT_S = 12.0
#: How long the host waits for a run's stdin to be opened, in seconds.
OPEN_WAIT_S = 30.0
#: How long `claude --version` may take, in seconds.
VERSION_WAIT_S = 30.0
#: The settings file the host writes in its endpoint's folder, which the endpoint
#: removes with the folder's other files at its end.
SETTINGS_FILE = protocol.CLAUDE_SETTINGS
#: The file in turns' state folder that holds the last transcript check's reading,
#: which `moxi doctor turns` shows.
FIELD_RECORD = "claude-field.json"
#: The run's flags the host always passes.
RUN_FLAGS = ("-p", "--input-format", "stream-json", "--output-format", "stream-json",
             "--verbose", "--replay-user-messages")
#: Claude Code's variables that turn hooks or plugins off, as `--bare` and `--safe-mode`.
SIMPLE_ENV = "CLAUDE_CODE_SIMPLE"
SAFE_MODE_ENV = "CLAUDE_CODE_SAFE_MODE"
_OFF_VALUES = ("", "0", "false")

#: Passthrough words the host refuses, and why.
OWNED = ("-p", "--print", "--input-format", "--output-format", "--session-id", "--bg",
         "--background")
UNNAMED_RESUMES = ("-c", "--continue", "--from-pr", "--teleport")
BREAKS_LATER = ("--no-session-persistence", "-w", "--worktree", "--tmux")
HOOKS_OFF = ("--bare", "--safe-mode")
_REFUSED = {
    **{word: "the host owns it" for word in OWNED},
    **{word: "it resumes a session the host can't name" for word in UNNAMED_RESUMES},
    **{word: "a later run of the session would fail or run elsewhere"
       for word in BREAKS_LATER},
    **{word: "it turns hooks or plugins off" for word in HOOKS_OFF},
}
#: The background entries that hold a run past its answer; any other kind is a shell.
HOLDING_KINDS = ("subagent", "monitor", "unknown")
#: The runner's plugin name, which a passthrough `--plugin-dir` may load.
RUNNER_PLUGIN = "moxi-turns"
HOOKS_OFF_LINE = ("hooks are off in this session's settings; a headless Claude session "
                  "would run unguarded")
NO_LIFECYCLE_LINE = ("this Claude Code wrote no command_lifecycle line for a message; a "
                     "headless Claude session can't tell its turns apart")
UNGUARDED_LINE = ("this turns' Claude runner does not guard a run nobody attends; a "
                  "headless Claude session would run unguarded")
#: The variable each run's environment sets to the host's pid, so the endpoint turns'
#: runner spawns in the run serves the guards alone (`claude_endpoint.hosted`).
CLAUDE_HOST_ENV = "MOXI_TURNS_CLAUDE_HOST"
WINDOWS_LINE = ("a headless Claude session needs turns' Windows port: a run's stdin "
                "there, and the endpoint's named-pipe server")

log = logging.getLogger("moxi.turns.claude.host")


class UsageError(ValueError):
    """A flag, setting or variable the host refuses: exit 2, before anything starts."""


class StartError(RuntimeError):
    """The host can't start, or a run showed it can't go on: exit 1."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        raise UsageError(message)


@dataclass
class Plan:
    """What the host's flags say: the session, its first run's and later runs' session
    words, the passthrough with those words and `--settings` taken out, the settings to
    merge, and the passthrough's plugin folders."""

    cwd: str
    session_id: str
    claude: str
    first_words: list[str]
    later_words: list[str]
    passthrough: list[str]
    settings: dict | None = None
    plugin_dirs: list[str] = field(default_factory=list)


def _is_uuid(value: str | None) -> bool:
    if not value:
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def parse(argv, env=None) -> Plan:
    """The host's `Plan` from its argv. Raises `UsageError` for every refusal of the
    module's docstring; reads a passthrough `--settings` file."""
    argv = list(argv)
    env = os.environ if env is None else env
    if "--" in argv:
        at = argv.index("--")
        own, rest = argv[:at], argv[at + 1:]
    else:
        own, rest = argv, []
    parser = _Parser(prog=PROG, allow_abbrev=False,
                     description="Run a headless Claude Code session as a process of "
                                 "its own.")
    parser.add_argument("--cwd", required=True)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--claude", default="claude")
    args = parser.parse_args(own)
    if not Path(args.cwd).is_dir():
        raise UsageError(f"--cwd {args.cwd} is not a directory")
    if not _is_uuid(args.session_id):
        raise UsageError(f"--session-id {args.session_id!r} is not a UUID")
    for name in (SIMPLE_ENV, SAFE_MODE_ENV):
        if _turned_on(env.get(name)):
            raise UsageError(f"{name} is set: it turns hooks or plugins off")

    words: list[str] = []
    settings: list[str] = []
    plugin_dirs: list[str] = []
    resume: str | None = None
    fork = False
    i = 0
    while i < len(rest):
        word = rest[i]
        name, eq, value = word.partition("=") if word.startswith("--") else (word, "", "")
        i += 1
        if name in _REFUSED:
            raise UsageError(f"{name} is refused: {_REFUSED[name]}")
        if name in ("-r", "--resume", "--settings", "--plugin-dir"):
            if not eq:
                if i < len(rest) and not rest[i].startswith("-"):
                    value = rest[i]
                    i += 1
                else:
                    value = None
            if name in ("-r", "--resume"):
                if not _is_uuid(value):
                    raise UsageError(f"{name} names no session id the host can resume")
                resume = value
                continue
            if value is None:
                raise UsageError(f"{name} needs a value")
            if name == "--settings":
                settings.append(value)
                continue
            plugin_dirs.append(value)
            words += ["--plugin-dir", value]
            continue
        if name == "--fork-session":
            fork = True
            continue
        words.append(word)
    if fork and resume is None:
        raise UsageError("--fork-session without --resume forks nothing")
    if resume is not None and not fork and resume != args.session_id:
        raise UsageError(f"--resume {resume} continues another session than "
                         f"--session-id {args.session_id}")
    if resume is not None and fork:
        first = ["--session-id", args.session_id, "--resume", resume, "--fork-session"]
    elif resume is not None:
        first = ["--resume", args.session_id]
    else:
        first = ["--session-id", args.session_id]
    merged = None
    for value in settings:
        merged = _read_settings(value)
    return Plan(str(Path(args.cwd).resolve()), args.session_id, args.claude, first,
                ["--resume", args.session_id], words, merged, plugin_dirs)


def claude_host_refusal(argv, *, env=None) -> str | None:
    """Why `moxi-turns-claude-host` would refuse `argv` (its flags, `--` and the
    passthrough) with exit 2 in the environment `env` (None: this process's), or None
    when it would take them. A launch that is about to exec the host asks first, so a
    refused flag ends the launch before anything starts."""
    try:
        parse(argv, env)
    except UsageError as exc:
        return str(exc)
    return None


def _turned_on(value) -> bool:
    return value is not None and str(value).strip().lower() not in _OFF_VALUES


def _read_settings(value: str) -> dict:
    """A passthrough `--settings` (a file, or JSON when it starts with `{`) read and
    checked; raises `UsageError` when it is no JSON object or turns hooks off."""
    try:
        text = value if value.lstrip().startswith("{") else \
            Path(value).read_text(encoding="utf-8")
        data = json.loads(text)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise UsageError(f"--settings {value!r} can't be read as JSON: {exc}") from None
    if not isinstance(data, dict):
        raise UsageError(f"--settings {value!r} is not a JSON object")
    for key in ("disableAllHooks", "allowManagedHooksOnly"):
        if data.get(key) is True:
            raise UsageError(f"--settings sets {key}: it turns hooks off")
    given_env = data.get("env")
    if isinstance(given_env, dict):
        for name in (SIMPLE_ENV, SAFE_MODE_ENV):
            if _turned_on(given_env.get(name)):
                raise UsageError(f"--settings sets {name}: it turns hooks or plugins off")
    plugins = data.get("enabledPlugins")
    if isinstance(plugins, dict):
        for key, on in plugins.items():
            if str(key).startswith(f"{RUNNER_PLUGIN}@") and on is False:
                raise UsageError(f"--settings turns {key} off")
    return data


def claude_version(text: str) -> tuple[int, int, int] | None:
    """The first `X.Y.Z` in `claude --version`'s output, or None."""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(part) for part in match.groups()) if match else None


def check_claude(plan: Plan, env) -> None:
    """Raises `StartError` when `plan.claude` is missing or older than `MIN_CLAUDE`."""
    from moxi import proc as moxi_proc

    try:
        done = moxi_proc.run([plan.claude, "--version"], timeout_s=VERSION_WAIT_S,
                             env=env, cwd=plan.cwd, stdin_data="")
    except (OSError, subprocess.SubprocessError) as exc:
        raise StartError(f"{plan.claude} can't be run: {exc}") from None
    version = claude_version(done.stdout or "")
    if version is None or version < MIN_CLAUDE:
        floor = ".".join(str(part) for part in MIN_CLAUDE)
        raise StartError(f"this Claude Code ({(done.stdout or '').strip() or 'unknown'}) "
                         f"is older than {floor}, the first that reports its turns' "
                         "messages; a headless Claude session needs it")


def runner_guards_only() -> bool:
    """Whether this turns' Claude endpoint serves a host's run the guards alone: it has
    `GuardsOnly` and the check that picks it (`hosted`)."""
    from . import claude_endpoint

    return hasattr(claude_endpoint, "GuardsOnly") and callable(
        getattr(claude_endpoint, "hosted", None))


def _loads_runner(plugin_dir: Path) -> bool:
    for candidate in (plugin_dir, *(child for child in _children(plugin_dir))):
        manifest = candidate / ".claude-plugin" / "plugin.json"
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("name") == RUNNER_PLUGIN:
            return True
    return False


def _children(plugin_dir: Path):
    try:
        return [child for child in plugin_dir.iterdir() if child.is_dir()]
    except OSError:
        return []


def guard_check(plan: Plan) -> list[str]:
    """The plugin folders the host adds: its runner's and gate's when no passthrough
    `--plugin-dir` loads a `moxi-turns` runner, else none. Raises `StartError` when the
    runner has no guards-only mode, or a passthrough folder loads another runner."""
    if not runner_guards_only():
        raise StartError(UNGUARDED_LINE)
    from .claude_setup import claude_plugin_dirs

    runner, gate = claude_plugin_dirs()
    loads = [Path(d) for d in plan.plugin_dirs if _loads_runner(Path(d))]
    for plugin_dir in loads:
        if plugin_dir.resolve() != Path(runner).resolve():
            raise StartError(f"--plugin-dir {plugin_dir} loads another moxi-turns runner than "
                             f"this turns' ({runner})")
    return [] if loads else ["--plugin-dir", str(runner), "--plugin-dir", str(gate)]


#: The `rate_limit_event` statuses that let the request through; any other refuses it.
LIMIT_ALLOWED = frozenset({"allowed", "allowed_warning"})


def refused_limit(info) -> str | None:
    """What a stream `rate_limit_event`'s `rate_limit_info` refused, as words that name
    the rate limit, or None when its status lets the request through (`LIMIT_ALLOWED`)
    or it gives none."""
    status = info.get("status") if isinstance(info, dict) else None
    if not isinstance(status, str) or not status or status in LIMIT_ALLOWED:
        return None
    kind = info.get("rateLimitType")
    return f"rate limit {status}" + (f" ({kind})" if isinstance(kind, str) and kind else "")


def result_error(line: dict, refused: str | None = None) -> str:
    """One line for a `result` that did not end `answer`: `refused` (the run's last
    refusing rate limit, `refused_limit`), the API status, and the result's text, its
    `errors` or its subtype."""
    parts = [refused] if refused else []
    status = line.get("api_error_status")
    if isinstance(status, int) and not isinstance(status, bool):
        parts.append(f"API status {status}")
    text = line.get("result")
    errors = [e for e in line.get("errors") or () if isinstance(e, str) and e.strip()]
    if isinstance(text, str) and text.strip():
        parts.append(text)
    elif errors:
        parts.append("; ".join(errors))
    else:
        parts.append(str(line.get("subtype") or "error"))
    return " ".join(": ".join(parts).split())[:1000]


def rate_limits(info) -> list[dict]:
    """A stream `rate_limit_event`'s windows as usage's `rateLimits` entries: `kind`,
    `percentUsed` (Claude Code's `utilization`, a fraction, as a percent) and
    `resetsAt`."""
    windows = info.get("unifiedWindows") if isinstance(info, dict) else None
    out = []
    for kind, window in (windows or {}).items():
        if not isinstance(window, dict):
            continue
        used = window.get("utilization")
        entry = {"kind": kind, "resetsAt": window.get("resetsAt")}
        if isinstance(used, (int, float)) and not isinstance(used, bool):
            entry["percentUsed"] = used * 100
        out.append(entry)
    return out


def transcript_mark(paths, uuids) -> str:
    """What Claude Code's transcript says for the messages `uuids`: `marked` when a
    message's row holds the mark, `unmarked` when its row is there without it, `none`
    when no row is there, and `unreadable` when a transcript file can't be read."""
    unreadable = False
    for path in paths:
        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            unreadable = True
            continue
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("uuid") in uuids:
                return "marked" if row.get("textNotTyped") is True else "unmarked"
    return "unreadable" if unreadable else "none"


def _field_record_path(env=None) -> Path:
    from moxi.paths import Layout

    from . import config as turns_config

    return Layout(turns_config.MODULE).state_dir(env) / FIELD_RECORD


def read_field_record(env=None) -> dict | None:
    """The last transcript check's record (`version`, `marked`, `at`), or None when
    there is none or it can't be read."""
    try:
        data = json.loads(_field_record_path(env).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_field_record(version: str | None, *, marked: bool, env) -> None:
    record = {"version": version, "marked": marked, "at": time.time()}
    try:
        files.atomic_write(_field_record_path(env),
                           json.dumps(record, sort_keys=True) + "\n")
    except OSError as exc:
        log.warning("the transcript check's record could not be written: %s", exc)


# -- the runs ----------------------------------------------------------------------------

def _clean_by(by: str | None) -> str:
    """A sender name for a message's first line: every control character and line
    break left out, cut at 64 characters."""
    return "".join(ch for ch in (by or "")
                   if unicodedata.category(ch) not in ("Cc", "Zl", "Zp"))[:64]


def _written_text(text: str, by: str | None) -> str:
    """The text as the host writes it: a text whose first character, after white
    space and a byte order mark, is `/` gets a line of the host's own and a blank
    line before it, so it reads as plain text; every other text is written as sent."""
    at = 0
    while at < len(text) and (text[at].isspace() or text[at] == "\ufeff"):
        at += 1
    if at < len(text) and text[at] == "/":
        name = _clean_by(by)
        return f"Message from {name}:\n\n{text}" if name else f"Message:\n\n{text}"
    return text


@dataclass
class _Msg:
    """A message the host wrote onto a run's stdin."""

    uuid: str
    delivery_id: str
    kind: str                 # "deliver" or "steer"
    text: str
    by: str | None = None
    only_if_idle: bool = False
    run: "_Run | None" = None
    started: bool = False
    #: The turn the message's `started` put it in.
    turn: str | None = None
    #: A cancel_async_message is out for it.
    withdrawing: bool = False


@dataclass
class _Turn:
    id: str
    delivery_id: str | None
    #: The uuids of the host's messages the turn took in.
    uuids: set = field(default_factory=set)
    prompt_id: str | None = None
    has_result: bool = False
    #: Visible text blocks of main-loop assistant messages in this turn, in order.
    reply_parts: list[str] = field(default_factory=list)


class _Run:
    """One `claude -p` run: its process under the watch, its stdin's write end and the
    thread reading its stream."""

    def __init__(self, number: int):
        self.number = number
        self.proc = None
        self.fifo: Path | None = None
        self.fd: int | None = None
        self.write_lock = threading.Lock()
        self.session_started = False
        self.lifecycle_seen = False
        self.inits = 0
        self.exited = threading.Event()
        self.ended_by_host = False
        self.windows: list[dict] = []
        #: The rate limit the stream's last `rate_limit_event` refused, or None.
        self.refused_limit: str | None = None
        self.result_usage: dict | None = None

    def write(self, line: dict) -> None:
        data = (json.dumps(line, separators=(",", ":")) + "\n").encode("utf-8")
        with self.write_lock:
            if self.fd is None:
                raise BrokenPipeError("the run's stdin is closed")
            view = memoryview(data)
            while view:
                view = view[os.write(self.fd, view):]

    def close_stdin(self) -> None:
        with self.write_lock:
            fd, self.fd = self.fd, None
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)

    @property
    def is_live(self) -> bool:
        return self.proc is not None and not self.exited.is_set() and not self.ended_by_host


class ClaudeHostHarness(Harness):
    """The harness half of a headless Claude Code session: one live run at a time, its
    turns read from its stream, its events from its hooks."""

    name = "claude"
    can = frozenset({"deliver", "only-if-idle", "steer", "stop-handler", "exit",
                     "agents", "after-tool", "usage", "reply-text"})
    mod_version = None
    #: The first run's SessionStart raises the session's Ready (`answer_hook`).
    ready_at_load = False

    @staticmethod
    def tool_points() -> dict[str, bool]:
        """Claude Code's PostToolUse command hook; no pre-tool point of the host's."""
        return {"pre": False, "after": True}

    def __init__(self, plan: Plan, *, env=None, ping=None, extra_words=(),
                 clock=time.monotonic, hold_s: float = HOLD_S, tick_s: float = TICK_S,
                 out=None, on_fatal=None, on_exit=None):
        self.plan = plan
        self.env = dict(os.environ if env is None else env)
        self.session_id = plan.session_id
        self.cwd = plan.cwd
        self.pid = os.getpid()
        self.ping = ping
        self.extra_words = list(extra_words)
        self.clock = clock
        self.hold_s = hold_s
        self.tick_s = tick_s
        self.out = out
        #: Called with the reason when a run shows the host can't go on (exit 1).
        self.on_fatal = on_fatal
        #: Called when turns' `exit` command ran.
        self.on_exit = on_exit
        self.fatal: str | None = None
        #: The session's trouble line, shown in its session answer; the transcript
        #: check sets it when it warns.
        self.trouble: str | None = None
        self._field_done = False
        self._field_version: str | None = None
        self.settings_path: Path | None = None
        self._settings: dict = {}
        self.hook_server = None
        self._lock = threading.RLock()
        self._submit_lock = threading.RLock()
        self._run: _Run | None = None
        self._ending: _Run | None = None
        self._runs = 0
        self._loaded = False
        self._msgs: dict[str, _Msg] = {}
        self._started: list[str] = []
        self._turn: _Turn | None = None
        self._ended: deque[_Turn] = deque(maxlen=32)
        self._turns = 0
        self._tasks: dict[str, str] = {}
        #: When a report a dropped subagent or monitor owes stops holding the run.
        self._report_by: float | None = None
        self._last_end = clock()
        self._prompts: set[str] = set()
        self._context_tokens: int | None = None
        self._requests = 0
        self._closing = threading.Event()
        self._ticker: threading.Thread | None = None

    # -- life ------------------------------------------------------------------------

    def attach(self, endpoint) -> None:
        super().attach(endpoint)
        from . import codex_hooks

        ping = self.ping
        if ping is None:
            from moxi.paths import script

            ping = script("moxi-turns-ping")
        hooks = codex_hooks.hooks_name(endpoint.name)
        events = [
            ("SessionStart", endpoint.listen_wait_s + 1),
            ("UserPromptSubmit", endpoint.prompt_wait_s + 1),
            ("Stop", endpoint.stop_bound_s + 1),
        ]
        if endpoint.floors.rows:
            events.append(("PostToolUse", round(endpoint.after_tool_wait_s
                                                + codex_hooks.TOOL_MARGIN_S, 1)))
        table: dict[str, list] = {}
        for event, wait_s in events:
            command = codex_hooks.hook_command(
                ping, codex_hooks.HookEvent(event, event, 0), hooks, wait_s,
                io_tools=endpoint.after_tool_io if event == "PostToolUse" else ())
            group = {"hooks": [{"type": "command", "command": command,
                                "timeout": int(wait_s + 5 + 0.999)}]}
            if event == "PostToolUse":
                group["matcher"] = codex_hooks.EVERY_TOOL
            table[event] = [group]
        settings = dict(self.plan.settings or {})
        given = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
        merged = {key: list(value) if isinstance(value, list) else value
                  for key, value in given.items()}
        for event, groups in table.items():
            before = merged.get(event)
            merged[event] = [*(before if isinstance(before, list) else []), *groups]
        settings["hooks"] = merged
        self._settings = settings
        self.settings_path = Path(endpoint.dir) / SETTINGS_FILE
        self.hook_server = codex_hooks.IpcHookServer(self, hooks)

    def start(self) -> None:
        """Write the runs' settings file in the endpoint's folder, which the endpoint
        has made by now, serve the hooks and start the hour's ticker."""
        files.atomic_write(self.settings_path, json.dumps(self._settings, indent=1),
                           mode=0o600)
        self.hook_server.start()
        self._ticker = threading.Thread(target=self._tick, daemon=True,
                                        name="turns-claude-host-hour")
        self._ticker.start()

    def close(self) -> None:
        self._closing.set()
        self.end_run("the host is ending", aborted=True)
        if self.hook_server is not None:
            self.hook_server.stop()
        self._clear_ended_run()

    def _clear_ended_run(self) -> None:
        """Once the ending run has exited, waited for up to `END_WAIT_S`, remove its
        stdin's FIFO and the endpoint's folder it kept in place. A run that outlives the
        wait leaves the folder to the next find's sweep."""
        with self._lock:
            run = self._ending
        if run is None or run.proc is None or run.fifo is None:
            return
        try:
            run.proc.wait(timeout=END_WAIT_S)
        except subprocess.TimeoutExpired:
            log.warning("run %s outlived the host's end by %ss: its folder %s is left "
                        "to the next find", run.number, END_WAIT_S, run.fifo.parent)
            return
        with contextlib.suppress(OSError):
            run.fifo.unlink()
        with contextlib.suppress(OSError):
            run.fifo.parent.rmdir()

    # -- the endpoint's calls ----------------------------------------------------------

    def agents(self) -> Agents:
        """The run's background work: a subagent as `subagent`, a shell, a monitor and an
        entry of unknown kind as `shell`, turns' kind for a background command. Complete
        when no entry's kind is unknown."""
        with self._lock:
            tasks = dict(self._tasks)
        entries = tuple(Agent(task_id, "subagent" if kind == "subagent" else "shell",
                              "running", final=False, description=kind)
                        for task_id, kind in tasks.items())
        return Agents(entries, complete="unknown" not in tasks.values(), at=time.time())

    def reply_text(self) -> str | None:
        """The main loop's visible assistant text in the open turn so far, from the
        stream's assistant lines; None when no turn is open or none has arrived."""
        with self._lock:
            turn = self._turn
            parts = tuple(turn.reply_parts) if turn is not None else ()
        return "\n\n".join(parts) if parts else None

    def submit(self, delivery: Delivery) -> None:
        reason = self.endpoint.entering(delivery.id)
        if reason is None and delivery.refuse_agents and self.live().busy():
            reason = "busy-agents"
        if reason is not None:
            self.endpoint.on_refused(delivery.id, reason)
            return
        with self._submit_lock:
            if delivery.kind == "steer":
                with self._lock:
                    held = next((m for m in self._msgs.values()
                                 if m.delivery_id == delivery.id), None)
                    if held is not None and held.run is not None and (
                            held.started or held.run.is_live):
                        # A held steer Claude Code keeps in its queue: its turn ties it
                        # at its `started`, and nothing more is written.
                        return
            # Whatever its kind, what `submit` writes opens a turn: a held steer here is
            # a delivery of its own.
            msg = _Msg(str(uuid.uuid4()), delivery.id, "deliver", delivery.text,
                       by=delivery.by, only_if_idle=delivery.only_if_idle)
            self._write_in_a_run(msg)

    def append(self, delivery: Delivery) -> None:
        with self._lock:
            run = self._run if self._run is not None and self._run.is_live else None
            open_turn = self._turn is not None
        if run is None or not open_turn:
            self.endpoint.on_refused(delivery.id, "idle")
            return
        msg = _Msg(str(uuid.uuid4()), delivery.id, "steer", delivery.text,
                   by=delivery.by, run=run)
        with self._lock:
            self._msgs[msg.uuid] = msg
        try:
            run.write(self._message(msg, "next"))
        except OSError as exc:
            log.warning("steer %s could not be written: %s", delivery.id, exc)
            with self._lock:
                self._msgs.pop(msg.uuid, None)
            self.endpoint.on_refused(delivery.id, "idle")

    def command(self, request: CommandRequest) -> None:
        from .results import Refused

        if request.name != "exit":
            self.endpoint.command_settled(request.id, Refused("unsupported"))
            return
        if self.endpoint.command_entering(request.id) is not None:
            return
        self.endpoint.command_ran(request.id)
        if self.on_exit is not None:
            self.on_exit()

    # -- the hooks (`codex_hooks.answer_hook`) -----------------------------------------

    def session_opening(self, source: str | None) -> str | None:
        """A SessionStart: the run's start is marked; the first run's raises `load` and
        its source, a compaction `compact`, and a later run's start nothing."""
        with self._lock:
            run = self._run
            if run is not None:
                run.session_started = True
            first = not self._loaded
            self._loaded = True
        if source == "compact":
            return source
        if first:
            self.endpoint.load()
            return source or "startup"
        return None

    def place_prompt(self, prompt_id, text):
        """A main-loop prompt: whether it opens its turn (a new `prompt_id`) and the
        delivery whose text it is, among the host's messages not yet ended."""
        with self._lock:
            opens = prompt_id not in self._prompts
            if prompt_id:
                self._prompts.add(prompt_id)
            if opens and self._turn is not None:
                self._turn.prompt_id = prompt_id
            for msg in self._msgs.values():
                if text is not None and text in (msg.text,
                                                 _written_text(msg.text, msg.by)):
                    return None, msg.delivery_id, opens
        return None, None, opens

    def stop_facts(self, frame: dict) -> StopFacts:
        tasks = frame.get("tasks")
        with self._lock:
            if isinstance(tasks, list):
                self._tasks = {
                    t["id"]: (t.get("type") if t.get("type") in ("shell", "monitor",
                                                                 "subagent")
                              else "unknown")
                    for t in tasks if isinstance(t, dict) and isinstance(t.get("id"), str)
                }
            turn_id = self._turn.id if self._turn is not None else None
        log.info("Stop: background %s", sorted(self._tasks.items()))
        return StopFacts(turn_id=turn_id, session_id=self.session_id,
                         stop_hook_active=frame.get("stop_hook_active")
                         if isinstance(frame.get("stop_hook_active"), bool) else None,
                         task_types=tuple(frame.get("task_types") or ()) or None,
                         crons=frame.get("crons") if isinstance(frame.get("crons"), int)
                         else 0)

    def stop_answered(self, turn_id: str | None) -> None:
        """The main loop's Stop was answered with no block: the turn ends at its result,
        or as `answer` once `RESULT_WAIT_S` passes without one."""
        if turn_id is None:
            return
        timer = threading.Timer(RESULT_WAIT_S, self._stop_ended, args=(turn_id,))
        timer.daemon = True
        timer.start()

    def foreign_hook(self, event: str, session_id) -> None:
        log.info("ignoring %s from another session %r", event, session_id)

    def context_tokens(self) -> int | None:
        with self._lock:
            return self._context_tokens

    def post_tool(self, frame: dict) -> dict:
        """A PostToolUse: the after-tool rows the floors let through, their text as
        context. While hidden wake items wait, `Endpoint.gate_floors` names
        `WAKE_FLOOR_ROW` at 0, so this trip is made even when every listener row is
        above the context. For a tool some row names, the frame carries the call's
        `tool_input` and `tool_response` as Claude Code gave them, or `tool_io_dropped`."""
        tool = frame.get("tool_name")
        if not isinstance(tool, str) or not tool:
            return {}
        agent_id = frame.get("agent_id") if isinstance(frame.get("agent_id"), str) else None
        rows = None
        if agent_id is None:
            context = self.context_tokens()
            if context is not None:
                rows = [rid for rid, floor in self.endpoint.gate_floors().items()
                        if context >= floor]
                if not rows:
                    return {}
        tool_input = frame.get("tool_input")
        text = self.endpoint.after_tool(
            tool, tool_use_id=frame.get("tool_use_id"), agent_id=agent_id, point="after",
            rows=rows, record_path=frame.get("transcript_path"),
            tool_input=tool_input if isinstance(tool_input, dict) else None,
            tool_response=frame.get("tool_response"),
            tool_io_dropped=frame.get("tool_io_dropped") is True)
        return {"context": text} if text else {}

    # -- writing -----------------------------------------------------------------------

    def _message(self, msg: _Msg, priority: str) -> dict:
        return {"type": "user", "uuid": msg.uuid, "session_id": "",
                "parent_tool_use_id": None, "priority": priority,
                "text_not_typed": True,
                "message": {"role": "user",
                            "content": _written_text(msg.text, msg.by)}}

    def _write_in_a_run(self, msg: _Msg) -> None:
        """Under the submit lock: write `msg` onto the live run, or start a run with it.
        A write that fails leaves it to the run's exit, which hands it to the next."""
        for _ in range(3):
            with self._lock:
                run = self._run if self._run is not None and self._run.is_live else None
            if run is None:
                run = self._start_run()
                if run is None:
                    self.endpoint.on_refused(msg.delivery_id, "unsupported")
                    return
            with self._lock:
                if not run.is_live:
                    continue
                msg.run = run
                msg.started = False
                self._msgs[msg.uuid] = msg
            try:
                run.write(self._message(msg, "later"))
            except OSError as exc:
                log.warning("delivery %s could not be written to run %s: %s; the next "
                            "run takes it", msg.delivery_id, run.number, exc)
            return
        log.error("no run lived long enough to take delivery %s", msg.delivery_id)
        self.endpoint.on_refused(msg.delivery_id, "unsupported")

    def _start_run(self) -> _Run | None:
        """Under the submit lock: start the next run once the last has exited."""
        from moxi import proc as moxi_proc

        from . import procs

        ending = self._ending
        if ending is not None and ending.proc is not None:
            with contextlib.suppress(Exception):
                ending.proc.wait(timeout=moxi_proc.KILL_GRACE + 10)
            ending.exited.wait(5)
        with self._lock:
            if self._closing.is_set() or self.fatal:
                return None
            self._runs += 1
            run = _Run(self._runs)
            words = self.plan.first_words if run.number == 1 else self.plan.later_words
            self._run = run
        argv = [self.plan.claude, *RUN_FLAGS, *words, "--settings", str(self.settings_path),
                *self.extra_words, *self.plan.passthrough]
        run.fifo = Path(self.endpoint.dir) / f"run-{run.number}.in"
        with contextlib.suppress(FileNotFoundError):
            run.fifo.unlink()
        try:
            os.mkfifo(run.fifo, 0o600)
            env = {**self.env, CLAUDE_HOST_ENV: str(os.getpid())}
            run.proc = moxi_proc.spawn(procs.with_stdin(run.fifo, argv, env),
                                       lifeline="watch", env=env, cwd=self.cwd,
                                       stdout=subprocess.PIPE)
            run.fd = self._open_stdin(run)
        except (OSError, RuntimeError) as exc:
            log.error("run %s could not start: %s", run.number, exc)
            with self._lock:
                if self._run is run:
                    self._run = None
            if run.proc is not None:
                run.ended_by_host = True
                with contextlib.suppress(Exception):
                    run.proc.lifeline.close()
            run.exited.set()
            return None
        log.info("run %s started: pid %s, %s", run.number, run.proc.pid, " ".join(words))
        threading.Thread(target=self._read, args=(run,), daemon=True,
                         name=f"turns-claude-run-{run.number}").start()
        return run

    def _open_stdin(self, run: _Run) -> int:
        """The run's stdin's write end, once the run has opened the pipe: a blocking
        write after, so a run that ends breaks it."""
        import fcntl

        deadline = time.monotonic() + OPEN_WAIT_S
        while True:
            try:
                fd = os.open(run.fifo, os.O_WRONLY | os.O_NONBLOCK)
            except OSError as exc:
                if run.proc.poll() is not None or time.monotonic() > deadline:
                    raise OSError(f"the run never opened its stdin: {exc}") from None
                time.sleep(0.01)
                continue
            flags = fcntl.fcntl(fd, fcntl.F_GETFL)
            fcntl.fcntl(fd, fcntl.F_SETFL, flags & ~os.O_NONBLOCK)
            return fd

    def _control(self, run: _Run, request: dict) -> str:
        with self._lock:
            self._requests += 1
            request_id = f"host-{self._requests}"
        with contextlib.suppress(OSError):
            run.write({"type": "control_request", "request_id": request_id,
                       "request": request})
        return request_id

    # -- the stream --------------------------------------------------------------------

    def _read(self, run: _Run) -> None:
        stream = run.proc.stdout
        out = self.out if self.out is not None else getattr(sys.stdout, "buffer", None)
        try:
            for raw in stream:
                if out is not None:
                    with contextlib.suppress(OSError, ValueError):
                        out.write(raw)
                        out.flush()
                try:
                    line = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(line, dict):
                    try:
                        self._on_line(run, line)
                    except Exception:  # noqa: BLE001 - one bad line ends no run
                        log.exception("run %s: a stream line failed", run.number)
        finally:
            code = None
            with contextlib.suppress(Exception):
                code = run.proc.wait()
            self._on_exit(run, code)

    def _on_line(self, run: _Run, line: dict) -> None:
        version = line.get("claude_code_version")
        if isinstance(version, str) and version:
            self._field_version = version
        kind, subtype = line.get("type"), line.get("subtype")
        if kind == "command_lifecycle":
            self._on_lifecycle(run, line)
        elif kind == "system" and subtype == "init":
            self._on_init(run)
        elif kind == "result":
            self._on_result(run, line)
        elif kind == "rate_limit_event":
            run.windows = rate_limits(line.get("rate_limit_info"))
            run.refused_limit = refused_limit(line.get("rate_limit_info"))
        elif kind == "system" and subtype == "background_tasks_changed":
            self._on_tasks_changed(run, line.get("tasks"))
        elif kind == "control_response":
            self._on_control_response(line.get("response"))
        elif kind == "assistant" and line.get("parent_tool_use_id") is None:
            message = line.get("message") or {}
            text = _assistant_text(message)
            usage = message.get("usage")
            total = (sum(v for k, v in usage.items()
                         if k in ("input_tokens", "cache_creation_input_tokens",
                                  "cache_read_input_tokens")
                         and isinstance(v, int))
                     if isinstance(usage, dict) else None)
            if text or total is not None:
                with self._lock:
                    if total is not None:
                        self._context_tokens = total
                    if text and self._turn is not None:
                        self._turn.reply_parts.append(text)

    def _on_lifecycle(self, run: _Run, line: dict) -> None:
        run.lifecycle_seen = True
        if line.get("state") != "started":
            return
        with self._lock:
            msg = self._msgs.get(line.get("command_uuid"))
            if msg is None or msg.started:
                return
            msg.started = True
            if self._turn is None or msg.kind != "steer":
                # A delivery is written `later`: its start means the open turn is over,
                # whatever its result says, and it opens the next one.
                self._started.append(msg.uuid)
                return
            held = msg.turn == ""
            msg.turn = self._turn.id
            self._turn.uuids.add(msg.uuid)
            steered = msg.delivery_id
        if held:
            # A steer reported held that a turn of Claude Code's own took in: it needs
            # no turn of its own.
            self.endpoint.on_steer_carried(steered)
        else:
            self.endpoint.on_steered(steered)

    def _on_init(self, run: _Run) -> None:
        run.inits += 1
        failed = None
        if run.inits == 1:
            with self._lock:
                wrote = [m for m in self._msgs.values() if m.run is run]
                if not run.session_started:
                    failed = HOOKS_OFF_LINE
                elif wrote and not run.lifecycle_seen:
                    failed = NO_LIFECYCLE_LINE
                if failed is not None:
                    # The turn opening is the one the host wrote for: it reads error.
                    for msg in wrote:
                        if not msg.started:
                            msg.started = True
                            self._started.append(msg.uuid)
        with self._lock:
            self._report_by = None
            before = self._turn
        if before is not None:
            # The last turn's result has not come: a new turn means it is over. Its
            # result, when it comes, is matched to it as a late one.
            log.info("turn %s opened before turn %s's result", self._turns + 1, before.id)
            self._end_turn(run, before, "answer", None, has_result=False)
        withdraw = []
        with self._lock:
            self._turns += 1
            turn = _Turn(f"r{run.number}t{self._turns}", None)
            for msg_uuid in self._started:
                msg = self._msgs.get(msg_uuid)
                if msg is None:
                    continue
                msg.turn = turn.id
                turn.uuids.add(msg_uuid)
                if turn.delivery_id is None:
                    turn.delivery_id = msg.delivery_id
            self._started = []
            self._turn = turn
            for msg in self._msgs.values() if failed is None else ():
                if (msg.run is run and msg.only_if_idle and not msg.started
                        and not msg.withdrawing):
                    msg.withdrawing = True
                    withdraw.append(msg)
        self.endpoint.turn_started(turn.id, turn.delivery_id)
        if failed is not None:
            self._fail(run, failed)
            return
        for msg in withdraw:
            log.info("only-if-idle delivery %s was overtaken by turn %s; withdrawing it",
                     msg.delivery_id, turn.id)
            self._control(run, {"subtype": "cancel_async_message",
                                "message_uuid": msg.uuid})

    def _on_result(self, run: _Run, line: dict) -> None:
        uuids = line.get("user_message_uuids")
        if not isinstance(uuids, list):
            one = line.get("user_message_uuid")
            uuids = [one] if isinstance(one, str) else []
        named = {u for u in uuids if isinstance(u, str)}
        run.result_usage = {k: line.get(k) for k in ("usage", "modelUsage")
                            if line.get(k) is not None}
        with self._lock:
            turn = self._turn
            mine = turn is not None and ((named & turn.uuids)
                                         or (not named and not turn.uuids))
            if not mine:
                late = next((t for t in reversed(self._ended)
                             if (named & t.uuids) or (not named and not t.uuids
                                                      and not t.has_result)), None)
                if late is not None:
                    late.has_result = True
                    log.info("result for turn %s came after its end; usage only", late.id)
                else:
                    log.info("a result names no turn the host knows (%s)", sorted(named))
                return
        ok = line.get("subtype") == "success" and line.get("is_error") is False
        answer = line.get("result") if isinstance(line.get("result"), str) else None
        error = None if ok else result_error(line, run.refused_limit)
        self._end_turn(run, turn, "answer" if ok else "error", answer, has_result=True,
                       error=error)

    def _stop_ended(self, turn_id: str) -> None:
        with self._lock:
            turn = self._turn
            run = self._run
            if turn is None or turn.id != turn_id:
                return
        log.info("turn %s ended at its Stop; no result in %.0f s", turn_id, RESULT_WAIT_S)
        self._end_turn(run, turn, "answer", None, has_result=False)

    def _end_turn(self, run: _Run | None, turn: _Turn, outcome: str, answer: str | None,
                  *, has_result: bool, error: str | None = None) -> None:
        held = []
        with self._lock:
            if self._turn is not turn:
                return
            self._turn = None
            turn.has_result = has_result
            self._ended.append(turn)
            self._last_end = self.clock()
            for msg in list(self._msgs.values()):
                if msg.turn == turn.id:
                    del self._msgs[msg.uuid]
                elif (msg.kind == "steer" and not msg.started and msg.run is run
                      and msg.turn is None):
                    # Written into this turn, never taken in: Claude Code runs it next.
                    held.append(msg.delivery_id)
                    msg.turn = ""
            shells = [t for t, kind in self._tasks.items() if kind == "shell"]
            parts = tuple(turn.reply_parts)
        reply_text = ("\n\n".join(parts) if parts
                      else (answer if isinstance(answer, str) and answer else None))
        self.endpoint.turn_ended(turn.id, outcome, answer=answer, error=error,
                                 reply_text=reply_text)
        self._check_field(turn)
        for delivery_id in held:
            self.endpoint.on_steer_held(delivery_id)
        if run is not None and run.is_live and shells:
            log.info("turn %s ended: stopping shells %s", turn.id, shells)
            for task_id in shells:
                self._control(run, {"subtype": "stop_task", "task_id": task_id})
        self._maybe_end_run(run)

    def _check_field(self, turn: _Turn) -> None:
        """At a turn's end, look for its messages' rows in Claude Code's transcript.
        A row without the mark warns once a session, in the log and in the session's
        trouble line, and the reading is recorded for the doctor; a row with it is
        recorded too. No row, or a transcript that can't be read, says nothing either
        way and is looked for again at the next turn's end. No message is ever held
        or dropped for this."""
        if self._field_done or not turn.uuids:
            return
        try:
            from .claude_endpoint import find_record

            mark = transcript_mark(find_record(self.session_id, self.env), turn.uuids)
        except Exception:  # noqa: BLE001 - the check never costs a turn its end
            log.exception("the transcript check failed")
            return
        if mark == "marked":
            self._field_done = True
            _write_field_record(self._field_version, marked=True, env=self.env)
        elif mark == "unmarked":
            self._field_done = True
            _write_field_record(self._field_version, marked=False, env=self.env)
            seen = (f"Claude Code {self._field_version}" if self._field_version
                    else "this Claude Code")
            line = (f"{seen} left no mark in its transcript for a message this "
                    "host sent")
            log.warning("%s", line)
            self.trouble = line
            endpoint = getattr(self, "endpoint", None)
            if endpoint is not None:
                endpoint.load_changed(release=False)

    def _on_tasks_changed(self, run: _Run, tasks) -> None:
        if not isinstance(tasks, list):
            return
        listed = {t.get("task_id") for t in tasks if isinstance(t, dict)}
        with self._lock:
            dropped = [tid for tid, kind in self._tasks.items()
                       if tid not in listed and kind in HOLDING_KINDS]
            self._tasks = {tid: self._tasks.get(tid, "unknown")
                           for tid in listed if isinstance(tid, str)}
            if dropped and self._turn is None:
                # A subagent or monitor that ends reports with a turn of its own, which
                # Claude Code opens just after this line: the run waits for it.
                self._report_by = self.clock() + REPORT_WAIT_S
        self._maybe_end_run(run)

    def _on_control_response(self, response) -> None:
        inner = response.get("response") if isinstance(response, dict) else None
        if not isinstance(inner, dict) or "cancelled" not in inner:
            return
        with self._lock:
            msg = self._msgs.get(inner.get("message_uuid"))
            if msg is None:
                return
            msg.withdrawing = False
            if inner.get("cancelled") is not True:
                return
            del self._msgs[msg.uuid]
            run = msg.run
        self.endpoint.on_refused(msg.delivery_id, "busy-turn")
        self._maybe_end_run(run)

    # -- the run's end -----------------------------------------------------------------

    def _holds(self, run: _Run) -> str | None:
        """Under the lock: why `run` stays, or None when it may end now."""
        if self._turn is not None:
            return "a turn is open"
        # This includes a steer reported held at the preceding result: its `started`
        # belongs to the turn Claude Code opens for it next and can follow that result.
        # A message whose `started` came and whose turn has not opened yet waits too.
        if self._started or any(m.run is run and not m.started
                                for m in self._msgs.values()):
            return "a message waits"
        if self.clock() - self._last_end >= self.hold_s:
            return None
        if self._report_by is not None and self.clock() < self._report_by:
            return "a report is due"
        if any(kind in HOLDING_KINDS for kind in self._tasks.values()):
            return "background work runs"
        return None

    def _maybe_end_run(self, run: _Run | None) -> None:
        if run is None:
            return
        with self._submit_lock:
            with self._lock:
                if self._run is not run or not run.is_live or self._holds(run):
                    return
            self.end_run(f"run {run.number} holds nothing more")

    def _tick(self) -> None:
        while not self._closing.wait(self.tick_s):
            self._tick_once()

    def _tick_once(self) -> None:
        """One look at the live run: past the hour with nothing waiting to open a turn,
        it ends; a report that never came lets it end as usual."""
        with self._submit_lock:
            with self._lock:
                run = self._run
                live = run is not None and run.is_live and self._turn is None
                # A message written and not yet started opens a turn next, which the
                # hour must not cut off.
                over = (live and self.clock() - self._last_end >= self.hold_s
                        and self._holds(run) is None)
                unreported = (live and self._report_by is not None
                              and self.clock() >= self._report_by)
                if unreported:
                    self._report_by = None
            if over:
                self.end_run(f"run {run.number} had no turn for an hour")
        if unreported and not over:
            self._maybe_end_run(run)

    def end_run(self, why: str, *, aborted: bool = False) -> None:
        """End the live run by closing its lifeline. A turn open in it reads `aborted`
        when `aborted`."""
        with self._submit_lock:
            with self._lock:
                run = self._run
                if run is None or run.ended_by_host:
                    return
                run.ended_by_host = True
                self._ending = run
                self._run = None
                turn = self._turn
        log.info("ending run %s: %s", run.number, why)
        if turn is not None and aborted:
            self._end_turn(run, turn, "aborted", None, has_result=False)
        if run.proc is not None:
            with contextlib.suppress(Exception):
                run.proc.lifeline.close()

    def _fail(self, run: _Run, reason: str) -> None:
        log.error("run %s: %s", run.number, reason)
        self.fatal = reason
        with self._lock:
            turn = self._turn
        if turn is not None:
            self._end_turn(run, turn, "error", None, has_result=False)
        self.end_run(reason)
        if self.on_fatal is not None:
            self.on_fatal(reason)

    def _on_exit(self, run: _Run, code) -> None:
        run.close_stdin()
        if run.fifo is not None:
            with contextlib.suppress(OSError):
                run.fifo.unlink()
        log.info("run %s exited with %s", run.number, code)
        carried: list[_Msg] = []
        with self._lock:
            if self._run is run:
                self._run = None
            turn = self._turn
            untaken = set(self._started)
            self._started = []
            self._tasks = {}
            self._report_by = None
            for msg in list(self._msgs.values()):
                if msg.run is not run:
                    continue
                if not msg.started or msg.uuid in untaken:
                    # Never started, or started with no turn opened for it.
                    carried.append(msg)
                else:
                    del self._msgs[msg.uuid]
            # The run reads ended only once its state is cleared, so a reader
            # that sees it ended never reads its live state.
            run.exited.set()
        if turn is not None:
            self._end_turn(run, turn, "aborted" if run.ended_by_host else "error", None,
                           has_result=False)
        if run.windows or run.result_usage:
            reading = {"rateLimits": run.windows, **(run.result_usage or {})}
            self.endpoint.usage(reading)
        if not carried or self._closing.is_set() or self.fatal:
            for msg in carried:
                with self._lock:
                    self._msgs.pop(msg.uuid, None)
                self.endpoint.lost(msg.delivery_id, "gone: the run ended before it")
            return
        threading.Thread(target=self._carry, args=(carried,), daemon=True,
                         name="turns-claude-carry").start()

    def _carry(self, carried: list[_Msg]) -> None:
        """Messages a run ended before taking in: a delivery goes to the next run, a
        steer is reported held, so it opens a turn of its own."""
        for msg in carried:
            with self._lock:
                self._msgs.pop(msg.uuid, None)
            if msg.kind == "steer":
                # One reported held already (`turn` "") waits for `submit`, which
                # writes it again into the next run.
                if msg.turn != "":
                    self.endpoint.on_steer_held(msg.delivery_id)
                continue
            if not self.endpoint.is_waiting(msg.delivery_id):
                continue
            log.info("delivery %s goes to the next run", msg.delivery_id)
            with self._submit_lock:
                self._write_in_a_run(_Msg(msg.uuid, msg.delivery_id, msg.kind, msg.text,
                                          by=msg.by, only_if_idle=msg.only_if_idle))


# -- the process ---------------------------------------------------------------------------

class _Stopped(BaseException):
    """A signal, the lifeline, turns' `exit` or a fatal run asked the host to end."""


class _Life:
    def __init__(self):
        self.reason: str | None = None
        self.armed = True

    def install(self) -> None:
        for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGBREAK"):
            number = getattr(signal, name, None)
            if number is not None:
                signal.signal(number, self._on_signal)

    def _on_signal(self, signum, _frame) -> None:
        if self.reason is None:
            self.reason = signal.Signals(signum).name
        if self.armed:
            self.armed = False
            raise _Stopped(self.reason)

    def ask(self, reason: str) -> None:
        """End the host from any thread."""
        import _thread

        if self.reason is None:
            self.reason = reason
        _thread.interrupt_main(signal.SIGTERM)


def _assistant_text(message: object) -> str:
    """The visible text of an assistant stream message, its text blocks joined."""
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(
        str(block.get("text") or "") for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    )


def main(argv: list[str] | None = None) -> int:
    """`moxi-turns-claude-host`. See the module's docstring."""
    from moxi import exit as moxi_exit
    from moxi import proc as moxi_proc

    from . import codex_hooks
    from .endpoint import Endpoint

    try:
        plan = parse(sys.argv[1:] if argv is None else argv)
    except UsageError as exc:
        print(f"{PROG}: {exc}", file=sys.stderr, flush=True)
        return moxi_exit.USAGE
    logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                        format=f"{PROG}[%(process)d] %(asctime)s %(levelname)s "
                               "%(name)s %(message)s")
    if sys.platform == "win32":
        print(f"{PROG}: {WINDOWS_LINE}", file=sys.stderr, flush=True)
        return moxi_exit.ERROR
    life = _Life()
    life.install()
    if moxi_proc.lifeline_kind() == "fd":
        moxi_proc.lifeline(on_close=lambda: life.ask("its lifeline closed"))
    endpoint = None
    try:
        check_claude(plan, os.environ)
        extra = guard_check(plan)
        harness = ClaudeHostHarness(plan, extra_words=extra,
                                    on_fatal=lambda why: life.ask(why),
                                    on_exit=lambda: life.ask("turns' exit command"))
        endpoint = Endpoint(harness, env=harness.env, session_id=plan.session_id)
        # The runs' settings file and the hook server come before `open()` writes
        # hello.json: a delivery taken the moment a finder sees the host starts a run.
        endpoint.prepare()
        harness.start()
        endpoint.open()
        log.info("hosting Claude session %s", plan.session_id)
        while not endpoint.wait_closed(0.5):
            pass
    except _Stopped:
        life.armed = False
        if endpoint is not None:
            # A turn in flight reads aborted before the endpoint's end settles the rest.
            endpoint.harness.end_run("the host is ending", aborted=True)
            endpoint.stop(f"the Claude host was stopped ({life.reason})")
        if endpoint is not None and endpoint.harness.fatal:
            print(f"{PROG}: {endpoint.harness.fatal}", file=sys.stderr, flush=True)
            return moxi_exit.ERROR
        return moxi_exit.OK
    except (StartError, codex_hooks.CommandFormError, OSError) as exc:
        life.armed = False
        if endpoint is not None:
            endpoint.stop(f"the Claude host failed: {exc}")
        print(f"{PROG}: {exc}", file=sys.stderr, flush=True)
        return moxi_exit.ERROR
    life.armed = False
    return moxi_exit.OK


__all__ = ["CLAUDE_HOST_ENV", "ClaudeHostHarness", "HOLD_S", "MIN_CLAUDE", "PROG", "Plan",
           "RESULT_WAIT_S", "StartError", "UsageError", "check_claude", "claude_version", "guard_check",
           "main", "parse", "rate_limits", "read_field_record", "refused_limit", "result_error",
           "runner_guards_only", "transcript_mark"]


if __name__ == "__main__":
    sys.exit(main())
